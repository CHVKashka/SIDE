from collections.abc import Callable
from dataclasses import dataclass

from src.engine.runtime.simulator import Simulator
from src.project.project import BroadcastConfig, Project, ReceiveConfig


def broadcast_targets(broadcast_cfg: BroadcastConfig, filename: str) -> bool:
    """Адресован ли `filename` этой трансляцией (`targets == "all"` либо явно в списке)."""
    if broadcast_cfg.targets == "all":
        return True
    return isinstance(broadcast_cfg.targets, list) and filename in broadcast_cfg.targets


@dataclass(frozen=True)
class ChannelConnection:
    """Одна реально работающая связь источник → получатель (обе стороны
    согласны) — для визуализации графа связей файлов, см. `compute_active_connections`.

    `numbers_delay`/`bools_delay` — суммарная тиковая задержка на этой связи
    (задержка трансляции источника + задержка приёма получателя, раздельно
    для числовых и логических каналов, см. `BroadcastConfig`/`ReceiveConfig`)."""

    source: str
    target: str
    numbers: tuple[int, ...]
    bools: tuple[int, ...]
    numbers_delay: int = 0
    bools_delay: int = 0


def compute_active_connections(project: Project) -> list[ChannelConnection]:
    """Каналы, которые реально потекут при следующем запуске сети — то же
    правило согласия обеих сторон, что и в `SimulatorNetwork.apply_routing`,
    но по одной только конфигурации, без запущенных `Simulator`-ов — для
    превью/визуализации связей между файлами."""
    connections: list[ChannelConnection] = []
    for filename in project.files:
        receive_cfg = project.receive.get(filename, ReceiveConfig())
        for source_name in receive_cfg.sources:
            if source_name not in project.files:
                continue
            broadcast_cfg = project.broadcast.get(source_name, BroadcastConfig())
            if not broadcast_targets(broadcast_cfg, filename):
                continue
            numbers = tuple(sorted(set(receive_cfg.numbers.get(source_name, [])) & set(broadcast_cfg.numbers)))
            bools = tuple(sorted(set(receive_cfg.bools.get(source_name, [])) & set(broadcast_cfg.bools)))
            if not numbers and not bools:
                continue
            connections.append(
                ChannelConnection(
                    source_name,
                    filename,
                    numbers,
                    bools,
                    broadcast_cfg.numbers_delay + receive_cfg.numbers_delay,
                    broadcast_cfg.bools_delay + receive_cfg.bools_delay,
                )
            )
    return connections


class SimulatorNetwork:
    """Сеть из `Simulator`-ов — по одному на каждый lua-файл проекта — с
    маршрутизацией каналов между ними (композитная трансляция/приём, как
    composite read/write блоки в игре).

    Канал реально перетекает из файла-источника в файл-получатель только при
    согласии обеих сторон: у источника он должен быть в списке транслируемых
    каналов, а получатель адресован (`targets == "all"` либо явно в списке) —
    и одновременно получатель должен слушать именно этот файл и канал в своей
    `ReceiveConfig`. Маршрутизация каждый тик применяется ДО вызова `tick()`
    у кого-либо — то есть использует выходы источников по состоянию на конец
    ПРЕДЫДУЩЕГО тика. Это снимает вопрос порядка выполнения и циклов между
    файлами (A→B→A): не нужен топологический обход, просто "сначала
    разнести значения, потом тикнуть всех".

    Дополнительная тиковая задержка (эмуляция задержки между блоками/МК в
    игре) настраивается раздельно на трансляции (`BroadcastConfig.numbers_delay`
    /`bools_delay`) и на приёме (`ReceiveConfig.numbers_delay`/`bools_delay`);
    итоговая задержка канала — их сумма (см. `Simulator.delayed_number`/
    `delayed_bool`, читающие историю выходов источника на нужную глубину).
    При задержке 0 (по умолчанию) поведение не отличается от использования
    текущего `output_bank` напрямую."""

    def __init__(
        self,
        on_print: Callable[[str, str], None],
        on_error: Callable[[str, str], None],
        screen_width: int,
        screen_height: int,
        enabled_libraries: frozenset[str] = frozenset(),
    ):
        self._on_print = on_print
        self._on_error = on_error
        self._screen_width = screen_width
        self._screen_height = screen_height
        # Снимок machine-wide списка включённых библиотек на момент запуска
        # сети (см. `MainWindow._start_simulation`) — прокидывается в каждый
        # `Simulator`, чтобы функции включённых библиотек были доступны в
        # рантайме без физической вставки в текст файла (см. `Simulator.load`).
        self._enabled_libraries = enabled_libraries
        self.simulators: dict[str, Simulator] = {}

    def load(self, sources: dict[str, str]) -> None:
        """Компилирует и запускает каждый файл в своём `Simulator`. Ошибка
        компиляции одного файла не мешает остальным — такой файл просто
        остаётся "выключенным" (`Simulator.is_loaded == False`, `tick()`
        становится для него no-op навсегда, как и в одиночном режиме)."""
        self.simulators.clear()
        for filename, source in sources.items():
            simulator = Simulator(
                on_print=lambda text, f=filename: self._on_print(f, text),
                on_error=lambda text, f=filename: self._on_error(f, text),
                screen_width=self._screen_width,
                screen_height=self._screen_height,
                filename=filename,
                enabled_libraries=self._enabled_libraries,
            )
            simulator.load(source)
            self.simulators[filename] = simulator

    def set_screen_size(self, width: int, height: int) -> None:
        """Меняет размер экрана «на горячую» — у уже запущенных `Simulator`
        (без пересоздания сети/перезапуска скриптов), см. `MainWindow.
        _on_monitor_size_changed`. `ScreenAPI.width`/`.height` — обычные
        изменяемые атрибуты без закэшированного производного состояния
        (см. `engine.runtime.stormworks_api.ScreenAPI`), поэтому это
        безопасно посреди работающей сети: следующий же тик увидит новые
        значения через `screen.getWidth()`/`getHeight()`. Также запоминает
        новый размер для следующего `load()` (например, после Stop/Run)."""
        self._screen_width = width
        self._screen_height = height
        for simulator in self.simulators.values():
            simulator.screen.width = width
            simulator.screen.height = height

    def apply_routing(self, project: Project) -> None:
        """Разносит значения по подключённым каналам от источников к
        получателям, используя выходы источников по состоянию на конец
        предыдущего тика (со сдвигом на суммарную задержку трансляции+приёма,
        см. `Simulator.delayed_number`/`delayed_bool`). Читает конфигурацию
        немутирующе (`dict.get` с дефолтом) — не материализует записи для
        нетронутых файлов."""
        for filename, simulator in self.simulators.items():
            receive_cfg = project.receive.get(filename, ReceiveConfig())
            for source_name in receive_cfg.sources:
                source_simulator = self.simulators.get(source_name)
                if source_simulator is None:
                    continue
                broadcast_cfg = project.broadcast.get(source_name, BroadcastConfig())
                if not broadcast_targets(broadcast_cfg, filename):
                    continue
                numbers_delay = broadcast_cfg.numbers_delay + receive_cfg.numbers_delay
                for channel in receive_cfg.numbers.get(source_name, []):
                    if channel in broadcast_cfg.numbers:
                        simulator.input_bank.set_number(
                            channel, source_simulator.delayed_number(channel, numbers_delay)
                        )
                bools_delay = broadcast_cfg.bools_delay + receive_cfg.bools_delay
                for channel in receive_cfg.bools.get(source_name, []):
                    if channel in broadcast_cfg.bools:
                        simulator.input_bank.set_bool(
                            channel, source_simulator.delayed_bool(channel, bools_delay)
                        )

    def tick_all(self) -> None:
        for simulator in self.simulators.values():
            simulator.tick()
