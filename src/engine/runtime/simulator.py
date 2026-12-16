import queue
import re
import threading
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Callable

from src.engine.runtime.lua_runtime import LuaError, LuaRuntime
from src.engine.map.map_renderer import get_map_renderer
from src.engine.runtime.stormworks_api import (
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    AsyncAPI,
    ChannelBank,
    InputAPI,
    MapAPI,
    OutputAPI,
    PropertyAPI,
    ScreenAPI,
)
from src.i18n import t
from src.lua import libraries

HTTP_TIMEOUT_SECONDS = 5.0

# Максимальная суммарная (транслятор + приёмник) тиковая задержка, которую
# может запросить UI (см. MAX_CHANNEL_DELAY в output_dock.py/input_dock.py) —
# история выходов хранится на глубину, покрывающую этот предел с запасом.
MAX_DELAY_HISTORY = 601


class MultiScreenAPI:
    """Стабильный прокси Lua-глобали `screen` для нескольких мониторов.

    Сам объект прокси не меняется при смене набора мониторов (см.
    `Simulator.set_monitor_sizes`), поэтому Lua-глобаль `screen` остаётся
    тем же самым. Чтение/запись атрибутов (`width`, `height`, `commands`) и
    вызовы методов `draw*`/`setColor*`/`setMapColor*`/`getWidth`/`getHeight`/
    `clear_commands` делегируются текущему монитору — `screens[current_index]`.
    Текущий монитор переключает `Simulator.tick()` по кругу (round-robin)."""

    def __init__(self, screens: list[ScreenAPI], current_index: int = 0) -> None:
        object.__setattr__(self, "_screens", screens)
        object.__setattr__(self, "_current_index", 0)
        self.set_current_index(current_index)

    @property
    def current_index(self) -> int:
        return self._current_index

    def set_current_index(self, index: int) -> None:
        screens = self._screens
        if not screens:
            index = 0
        else:
            index = max(0, min(int(index), len(screens) - 1))
        object.__setattr__(self, "_current_index", index)

    def set_screens(self, screens: list[ScreenAPI]) -> None:
        object.__setattr__(self, "_screens", screens)
        if self._current_index >= len(screens):
            self.set_current_index(0)

    def __getattr__(self, name: str):
        screens = object.__getattribute__(self, "_screens")
        index = object.__getattribute__(self, "_current_index")
        if not screens:
            raise AttributeError(name)
        return getattr(screens[index], name)

    def __setattr__(self, name: str, value: object) -> None:
        if name.startswith("_"):
            object.__setattr__(self, name, value)
            return
        screens = object.__getattribute__(self, "_screens")
        index = object.__getattribute__(self, "_current_index")
        setattr(screens[index], name, value)


class Simulator:
    """Симулятор Stormworks-микроконтроллера: input/output каналы, property,
    экран и цикл onTick()/onDraw() — поверх реального Lua-рантайма (lupa).
    """

    def __init__(
        self,
        on_print: Callable[[str], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        screen_width: int = SCREEN_WIDTH,
        screen_height: int = SCREEN_HEIGHT,
        filename: str = "",
        enabled_libraries: frozenset[str] = frozenset(),
        monitor_sizes: list[tuple[int, int]] | None = None,
    ):
        self._on_error = on_error or (lambda text: None)
        # Имя файла — не только для отображения (это уже делает вызывающий
        # код, см. `SimulatorNetwork`), а для самого Lua: передаётся как имя
        # чанка в `LuaRuntime.execute`, чтобы сообщения об ошибках указывали
        # реальный файл (`filename.lua:12: ...`), а не generic `<python>`
        # (см. `load`/`_format_error`).
        self._filename = filename
        # Диапазоны строк вставленных библиотек в ПОСЛЕДНЕМ загруженном
        # исходнике — заполняется в `load()`, используется в `_format_error`,
        # чтобы отметить, что ошибка произошла внутри конкретной библиотеки,
        # а не в коде, написанном руками (см. `libraries.library_regions`).
        self._library_regions: list[tuple[int, int, str]] = []
        # Библиотеки, включённые кнопкой «Включить» в диалоге «Настройка
        # библиотек» (machine-wide список, снимок на момент запуска
        # симуляции — см. `SimulatorNetwork`/`MainWindow._start_simulation`).
        # В отличие от физически вставленного блока (кнопка «Вставить»), эти
        # функции НЕ дописываются в текст файла — вместо этого `load()`
        # подгружает исходник каждой такой библиотеки отдельным чанком до
        # основного файла, так что функция доступна в рантайме, даже если
        # разработчик ещё не вставил её текст физически (см. докстринг `load`).
        self._enabled_libraries = enabled_libraries
        # Стек имён библиотек, чьи исходники выполняются ПРЯМО СЕЙЧАС (см.
        # `_load_enabled_libraries`/`_run_library_source`) — только для
        # защиты от циклического `include` (A включает B, B включает A).
        # Пустой везде, кроме как во время самой загрузки библиотек.
        self._include_stack: list[str] = []

        self.input_bank = ChannelBank()
        self.output_bank = ChannelBank()
        self.properties: dict[str, object] = {}
        self.map_terrain = get_map_renderer()
        normalized_sizes = self._normalize_monitor_sizes(monitor_sizes, screen_width, screen_height)
        self.screens: list[ScreenAPI] = [
            ScreenAPI(width, height, map_terrain=self.map_terrain)
            for width, height in normalized_sizes
        ]
        self._current_screen_index = 0
        self.screen = MultiScreenAPI(self.screens)
        self.map = MapAPI()
        # Очередь ответов HTTP — потокобезопасна сама по себе (queue.Queue),
        # поэтому фоновые потоки `_fetch_http` могут класть в неё результат
        # без явных блокировок; `tick()` вычитывает её на каждом тике.
        self._http_replies: queue.Queue[tuple[int, str, str]] = queue.Queue()
        self.async_api = AsyncAPI(self._start_http_request)

        self._runtime = LuaRuntime(on_print=on_print)
        self._loaded = False
        self.tick_count = 0

        # История значений output_bank по тикам — для эмуляции тиковой
        # задержки трансляции/приёма (см. `delayed_number`/`delayed_bool` и
        # `SimulatorNetwork.apply_routing`). Индекс -1 — состояние на конец
        # последнего тика (эквивалентно текущему output_bank), индекс 0 —
        # состояние ДО первого тика (все каналы 0/False, как в игре до
        # первого выполнения onTick). `maxlen` ограничивает память — при
        # переполнении задержка сверх предела молча "просаживается" до
        # самого раннего доступного снимка (см. `_history_index`).
        self._numbers_history: deque[list[float]] = deque(maxlen=MAX_DELAY_HISTORY)
        self._bools_history: deque[list[bool]] = deque(maxlen=MAX_DELAY_HISTORY)

    @staticmethod
    def _normalize_monitor_sizes(
        monitor_sizes: list[tuple[int, int]] | None,
        screen_width: int,
        screen_height: int,
    ) -> list[tuple[int, int]]:
        """Явный список мониторов важнее legacy-пары `screen_width`/
        `screen_height`; пустой/отсутствующий список — один экран этого
        legacy-размера (совместимость с одиночным режимом)."""
        if monitor_sizes:
            return [(int(width), int(height)) for width, height in monitor_sizes]
        return [(int(screen_width), int(screen_height))]

    def load(self, source: str) -> bool:
        """Компилирует и выполняет скрипт (объявляет функции/глобальные переменные).

        Перед основным исходником по очереди подгружает (`_load_enabled_libraries`)
        полный текст каждой ВКЛЮЧЁННОЙ библиотеки (`self._enabled_libraries`) —
        отдельным Lua-чанком, без изменения текста самого файла. Поэтому функция
        библиотеки становится вызываемой из `onTick`/`onDraw` сразу, как только
        библиотека включена галочкой «Включить», даже если её текст ещё не
        вставлен физически кнопкой «Вставить» (см. `LibrarySettingsDialog`).
        Если такая библиотека потом всё-таки будет вставлена в файл, её функции
        просто переопределятся тем же кодом ещё раз — задваивания не видно
        и на поведение не влияет.

        Возвращает False при ошибке компиляции/выполнения верхнего уровня —
        как основного файла, так и любой из включённых библиотек.
        """
        self.tick_count = 0
        self._current_screen_index = 0
        self.screen.set_current_index(0)
        self._loaded = False
        # Новый запуск — каналы снова 0/False, карточки выходов показывают
        # только то, что записано уже в этом запуске.
        self.input_bank.reset()
        self.output_bank.reset()
        # История задержки тоже начинается заново — сброшенный output_bank
        # (всё 0/False) становится единственным снимком "до первого тика".
        self._numbers_history.clear()
        self._numbers_history.append(list(self.output_bank.numbers))
        self._bools_history.clear()
        self._bools_history.append(list(self.output_bank.bools))
        # Ответы на запросы предыдущего скрипта больше не для кого доставлять —
        # иначе httpReply мог бы прилететь свежезагруженному скрипту "из прошлого".
        while True:
            try:
                self._http_replies.get_nowait()
            except queue.Empty:
                break

        g = self._runtime.globals()
        g["input"] = InputAPI(self.input_bank)
        g["output"] = OutputAPI(self.output_bank)
        g["property"] = PropertyAPI(self.properties)
        g["screen"] = self.screen
        g["map"] = self.map
        g["async"] = self.async_api

        # Диапазоны библиотек — по ИМЕННО этому исходнику, до попытки
        # выполнения: нужны в _format_error даже если упадёт сама компиляция
        # (например, синтаксическая ошибка внутри вставленного блока).
        self._library_regions = libraries.library_regions(source)

        if not self._load_enabled_libraries():
            return False

        chunk_name = f"@{self._filename}" if self._filename else None
        try:
            self._runtime.execute(source, name=chunk_name)
        except LuaError as error:
            self._on_error(self._format_error(str(error)))
            return False

        self._loaded = True
        return True

    def _load_enabled_libraries(self) -> bool:
        """Выполняет полный исходник каждой включённой библиотеки отдельным
        чанком (имя чанка — `@{имя}.lua`, поэтому ошибка внутри самой
        библиотеки уже сама по себе укажет правильный файл и строку, без
        дополнительной разметки — см. `_format_error`). Библиотека, удалённая
        с диска после того, как её включили галочкой, молча пропускается —
        это не должно ронять запуск всего файла. Возвращает False (и уже
        сообщает об ошибке через `_on_error`), если исходник одной из
        библиотек не скомпилировался.

        Пока выполняются исходники библиотек (и только пока), Lua-глобаль
        `include(имя)` существует и по-настоящему подключает функционал
        ДРУГОЙ библиотеки — см. `_on_lua_include`/`_run_library_source`.
        Сразу после (в `finally`) глобаль убирается перед выполнением
        основного файла — так `include` физически недоступна нигде, кроме
        файлов библиотек, что бы ни говорилось в самом Lua-коде."""
        g = self._runtime.globals()
        self._include_stack.clear()
        g["include"] = self._on_lua_include
        try:
            for library_name in sorted(self._enabled_libraries):
                try:
                    library_source = libraries.read_library(library_name)
                except (OSError, ValueError):
                    continue
                try:
                    self._run_library_source(library_name, library_source)
                except LuaError as error:
                    self._on_error(self._format_error(str(error)))
                    return False
        finally:
            g["include"] = None
        return True

    def _run_library_source(self, library_name: str, source: str) -> None:
        """Выполняет исходник ОДНОЙ библиотеки как отдельный Lua-чанк (имя —
        `@{library_name}.lua`, см. `_load_enabled_libraries`). `_include_stack`
        — по нему обнаруживается циклический `include` (A включает B, B
        включает A): без этой проверки такой цикл ушёл бы в бесконечную
        рекурсию вместо понятной ошибки."""
        if library_name in self._include_stack:
            chain = " → ".join([*self._include_stack, library_name])
            raise LuaError(t("libraries.error_include_cycle", chain=chain))
        self._include_stack.append(library_name)
        try:
            self._runtime.execute(source, name=f"@{library_name}.lua")
        finally:
            self._include_stack.pop()

    def _on_lua_include(self, name: object) -> None:
        """Реализация Lua-команды `include("имя")` — вызывается ИЗ Lua, пока
        выполняется исходник библиотеки (см. `_load_enabled_libraries`).
        Подключает функционал другой библиотеки к текущей по-настоящему:
        рекурсивно выполняет её исходник в ТЕХ ЖЕ globals, так что её функции
        сразу становятся вызываемыми — тот же принцип, что и у самого
        включения библиотеки кнопкой «Включить», только на уровне
        библиотека→библиотека, а не MainWindow→Simulator."""
        included_name = str(name)
        try:
            included_source = libraries.read_library(included_name)
        except (OSError, ValueError) as error:
            raise LuaError(str(error)) from error
        self._run_library_source(included_name, included_source)

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def set_monitor_sizes(self, sizes: list[tuple[int, int]]) -> None:
        """Обновляет набор мониторов «на горячую», без пересоздания
        `Simulator`: существующие `ScreenAPI` переиспользуются по индексу
        (им же принадлежит Lua-глобаль `screen` через прокси). При изменении
        размера монитора его накопленные команды сбрасываются; новый/лишний
        монитор добавляется/удаляется. Пустой список — один экран
        `SCREEN_WIDTH`×`SCREEN_HEIGHT` (как и в конструкторе). Если текущий
        индекс после удаления мониторов вышел за границы — сбрасывается на 0."""
        normalized = self._normalize_monitor_sizes(sizes, SCREEN_WIDTH, SCREEN_HEIGHT)
        updated: list[ScreenAPI] = []
        for index, (width, height) in enumerate(normalized):
            if index < len(self.screens):
                screen = self.screens[index]
                if (screen.width, screen.height) != (width, height):
                    screen.width = width
                    screen.height = height
                    screen.clear_commands()
            else:
                screen = ScreenAPI(width, height, map_terrain=self.map_terrain)
            updated.append(screen)
        self.screens = updated
        if self._current_screen_index >= len(self.screens):
            self._current_screen_index = 0
        self.screen.set_screens(self.screens)
        self.screen.set_current_index(self._current_screen_index)

    def tick(self) -> None:
        """Один тик симуляции: выбирает текущий монитор по кругу
        (`tick_count % len(screens)`), очищает команды ТОЛЬКО этого монитора,
        доставляет накопившиеся HTTP-ответы (если есть), затем вызывает
        onTick(), затем onDraw() (если объявлены). onTick выполняется каждый
        тик, onDraw — один раз за тик для текущего монитора; остальные мониторы
        сохраняют свои последние команды до своего следующего draw-тика."""
        if not self._loaded:
            return

        current_index = self.tick_count % len(self.screens)
        self._current_screen_index = current_index
        self.screen.set_current_index(current_index)
        self.screens[current_index].clear_commands()
        try:
            self._deliver_http_replies()
            self._runtime.call_if_exists("onTick")
            self._runtime.call_if_exists("onDraw")
        except LuaError as error:
            self._loaded = False
            self._on_error(self._format_error(str(error)))
            return

        self.tick_count += 1
        self._numbers_history.append(list(self.output_bank.numbers))
        self._bools_history.append(list(self.output_bank.bools))

    def _format_error(self, message: str) -> str:
        """Размечает сообщение об ошибке (обычно это уже готовый
        многострочный `stack traceback:` от lupa/Lua — он приходит "бесплатно",
        см. `LuaError`) пометками о библиотеках: каждое вхождение
        `{filename}:LINE:` дополняется `[библиотека «X»]`, если эта строка
        попадает в один из диапазонов `self._library_regions` — иначе
        строка выглядела бы как код файла, хотя на самом деле её туда
        вставила кнопка «Применить» (см. `libraries.apply_library`), и без
        пометки совершенно непонятно, что она вообще из библиотеки."""
        if not self._filename or not self._library_regions:
            return message

        pattern = re.compile(re.escape(self._filename) + r":(\d+):")

        def annotate(match: re.Match) -> str:
            library_name = libraries.library_at_line(int(match.group(1)), self._library_regions)
            if library_name is None:
                return match.group(0)
            return match.group(0) + " " + t("console.error_in_library", name=library_name)

        return pattern.sub(annotate, message)

    def delayed_number(self, channel: int, delay: int) -> float:
        """Значение числового выходного канала `delay` тиков назад (0 — то же,
        что `output_bank.get_number(channel)` прямо сейчас). Пока история
        короче запрошенной задержки — отдаёт самый ранний снимок (до первого
        тика все каналы 0.0, как и должно быть, если значение ещё не успело
        "долететь")."""
        index = int(channel) - 1
        if not (0 <= index < self.output_bank.size):
            return 0.0
        snapshot = self._numbers_history[self._history_index(delay, self._numbers_history)]
        return snapshot[index]

    def delayed_bool(self, channel: int, delay: int) -> bool:
        """Аналогично `delayed_number`, но для логического канала."""
        index = int(channel) - 1
        if not (0 <= index < self.output_bank.size):
            return False
        snapshot = self._bools_history[self._history_index(delay, self._bools_history)]
        return snapshot[index]

    @staticmethod
    def _history_index(delay: int, history: "deque") -> int:
        return max(0, len(history) - 1 - max(0, int(delay)))

    def _start_http_request(self, port: int, request: str) -> None:
        """Callback для `AsyncAPI.httpGet` — запускает запрос в фоновом потоке,
        как настоящий async.httpGet: не блокирует тик, ответ прилетит позже
        через `httpReply` (см. `_deliver_http_replies`)."""
        thread = threading.Thread(target=self._fetch_http, args=(port, request), daemon=True)
        thread.start()

    def _fetch_http(self, port: int, request: str) -> None:
        """Выполняется в фоновом потоке. В игре скрипт МК может обращаться
        только к серверу на localhost — поэтому `request` (например,
        "/status?x=1") всегда собирается в URL на 127.0.0.1:port.
        Сетевая/HTTP-ошибка не бросается наружу — httpReply в игре получает
        пустое тело ответа, если сервер недоступен/не ответил, и здесь так же."""
        path = request if request.startswith("/") else f"/{request}"
        url = f"http://127.0.0.1:{port}{path}"
        try:
            with urllib.request.urlopen(url, timeout=HTTP_TIMEOUT_SECONDS) as response:
                body = response.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, OSError, ValueError):
            body = ""
        self._http_replies.put((port, request, body))

    def _deliver_http_replies(self) -> None:
        """Вызывает глобальный `httpReply(port, request, response)` для каждого
        ответа, накопившегося в очереди с прошлого тика. Может бросить
        LuaError — вызывающий `tick()` уже оборачивает это в try/except."""
        while True:
            try:
                port, request, response = self._http_replies.get_nowait()
            except queue.Empty:
                break
            self._runtime.call_if_exists("httpReply", port, request, response)
