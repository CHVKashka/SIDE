import json
import os
import shutil
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from src.i18n import t
from src.project.file_io import WRITE_RETRY_ATTEMPTS, write_text_with_retry

METADATA_FILENAME = "project.json"

DEFAULT_LUA_TEMPLATE = """function onTick()
end

function onDraw()
end

function httpReply(port, request, response)
end
"""


@dataclass
class BroadcastConfig:
    """Настройка трансляции выходов одного lua-файла в другие файлы проекта
    (композитная сеть МК). `targets` — "none" (не отправлять), "all" (во все
    остальные файлы проекта, динамически) или список конкретных имён файлов.
    `numbers`/`bools` — номера каналов (1..32), общие для всех получателей.
    `numbers_delay`/`bools_delay` — тиковая задержка трансляции (эмуляция
    задержки на выходе, до применения приёмной задержки получателя, см.
    `ReceiveConfig.numbers_delay`/`bools_delay` и `SimulatorNetwork.apply_routing`)."""

    targets: str | list[str] = "none"
    numbers: list[int] = field(default_factory=list)
    bools: list[int] = field(default_factory=list)
    numbers_delay: int = 0
    bools_delay: int = 0


@dataclass
class ReceiveConfig:
    """Настройка приёма каналов одним lua-файлом от других файлов проекта.
    `sources` — файлы, из которых принимаются данные. `numbers`/`bools` —
    словарь имя_файла-источника -> список принимаемых номеров каналов
    (раздельно на каждый источник, в отличие от `BroadcastConfig`).
    `numbers_delay`/`bools_delay` — тиковая задержка приёма (эмуляция
    задержки на входе, общая для всех источников этого файла — суммируется с
    задержкой трансляции конкретного источника при маршрутизации)."""

    sources: list[str] = field(default_factory=list)
    numbers: dict[str, list[int]] = field(default_factory=dict)
    bools: dict[str, list[int]] = field(default_factory=dict)
    numbers_delay: int = 0
    bools_delay: int = 0


@dataclass
class InputsConfig:
    """Конфигурация ручных источников ввода (`input.getNumber`/`input.getBool`)
    одного lua-файла — карточки вкладок Number/Boolean InputDock. `numbers` и
    `bools` — списки словарей в формате `InputDock.sources_state()`
    (см. `src/ui/input_sources.py`: NumberSource/BoolSource)."""

    numbers: list[dict] = field(default_factory=list)
    bools: list[dict] = field(default_factory=list)


@dataclass
class OutputNamesConfig:
    """Пользовательские имена каналов вывода (декоративная плашка слева от
    номера канала в OutputDock, см. `ChannelNameBadge`) одного lua-файла.
    `numbers`/`bools` — словарь номер_канала(строкой, 0-индекс) -> имя;
    карточки выходов эфемерны (пересоздаются в зависимости от того, что
    скрипт реально записал), поэтому имена хранятся отдельно от них, как и
    сама эта конфигурация — отдельно от `InputsConfig`."""

    numbers: dict[str, str] = field(default_factory=dict)
    bools: dict[str, str] = field(default_factory=dict)


@dataclass
class MonitorConfig:
    """Описание одного монитора проекта: стабильный id для привязки настроек
    (см. `Project.monitor_touchscreen`), отображаемое имя и размер экрана
    в пикселях."""

    id: str = ""
    name: str = ""
    width: int = 96
    height: int = 96


@dataclass
class TouchscreenConfig:
    """Настройка тачскрин-эмуляции MonitorDock одного lua-файла: клик по
    превью экрана шлёт XY в выбранные числовые каналы (см. `InputDock`
    is_channel_free/configure_touchscreen_slot). `push_channel` — булев
    канал «нажатие» (см. `InputDock.is_bool_channel_free`/
    `configure_touchscreen_push`): `true`, пока зажата кнопка мыши на
    превью. `second_*` — второе касание (ПКМ), доступно только при
    включённом основном (`enabled`)."""

    enabled: bool = False
    x_channel: int = 1
    y_channel: int = 2
    push_channel: int = 1
    second_enabled: bool = False
    second_x_channel: int = 3
    second_y_channel: int = 4
    second_push_channel: int = 2
    broadcast_screen_size: bool = False
    broadcast_x_channel: int = 5
    broadcast_y_channel: int = 6


def _load_configs(config_type, raw: object) -> dict:
    """`имя_файла -> конфиг` по словарю из `project.json`.

    Неизвестные поля (файл, сохранённый более новой версией IDE) и записи не
    того типа пропускаются, а не роняют открытие проекта: метаданные —
    необязательная надстройка над папкой с lua-файлами. При старте последний
    проект открывается автоматически прямо в конструкторе окна, поэтому
    исключение здесь (TypeError от dataclass) означало, что приложение
    вообще не запускается, пока файл не исправишь руками."""
    field_names = {f.name for f in fields(config_type)}
    if not isinstance(raw, dict):
        return {}
    return {
        filename: config_type(**{key: value for key, value in entry.items() if key in field_names})
        for filename, entry in raw.items()
        if isinstance(entry, dict)
    }


def _parse_monitor_size(raw: object) -> list[int] | None:
    """Размер экрана из `project.json`: только пара целых, иначе `None`
    (док монитора подставит свой дефолт — как у проекта без сохранённого размера)."""
    if isinstance(raw, (list, tuple)) and len(raw) == 2 and all(isinstance(v, int) for v in raw):
        return [raw[0], raw[1]]
    return None


def _parse_monitors(raw: object) -> list[MonitorConfig]:
    """Список мониторов из `project.json`. Неизвестные/некорректные записи
    пропускаются: метаданные — необязательная надстройка, они не должны
    мешать открытию проекта. `width`/`height` — положительные целые
    (bool не считается числом), `id`/`name` — строки, если заданы."""
    if not isinstance(raw, list):
        return []
    monitors: list[MonitorConfig] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        width = entry.get("width")
        height = entry.get("height")
        if not _is_positive_int(width) or not _is_positive_int(height):
            continue
        monitor_id = entry.get("id", "")
        name = entry.get("name", "")
        if not isinstance(monitor_id, str) or not isinstance(name, str):
            continue
        monitors.append(MonitorConfig(id=monitor_id, name=name, width=width, height=height))
    return monitors


def _is_positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _load_monitor_touchscreen(raw: object) -> dict[str, TouchscreenConfig]:
    """`имя_файла::id_монитора -> TouchscreenConfig` из `project.json`.
    Записи не того типа и ключи без разделителя `::` пропускаются."""
    if not isinstance(raw, dict):
        return {}
    field_names = {f.name for f in fields(TouchscreenConfig)}
    result: dict[str, TouchscreenConfig] = {}
    for key, entry in raw.items():
        if not isinstance(key, str) or not isinstance(entry, dict):
            continue
        filename, separator, monitor_id = key.partition("::")
        if not separator or not filename:
            continue
        normalized = Project._normalize(filename)
        config = TouchscreenConfig(**{name: value for name, value in entry.items() if name in field_names})
        if not config.enabled and not config.second_enabled and not config.broadcast_screen_size:
            continue
        result[f"{normalized}::{monitor_id}"] = config
    return result


@dataclass
class Project:
    """Проект — папка на диске с настоящими `.lua`-файлами внутри (их можно
    открывать/редактировать и вне IDE, они читаются любым инструментом
    Stormworks). `path` указывает на эту папку, а не на отдельный файл.

    Имя проекта, настройки трансляции/приёма каналов между файлами и
    конфигурация ручных источников ввода хранятся отдельно, в `project.json`
    внутри той же папки (`save()`/`open()`) — сами lua-файлы этот файл не
    трогает, ими занимаются `write_file`/`write_all_files`.

    `files` — содержимое файлов в памяти (может отличаться от диска, пока не
    вызван `write_file`/`write_all_files`); `dirty` — имена файлов, чьё
    содержимое в памяти разошлось с диском (для пометки "не сохранён" в
    дереве проекта). `path is None` — проект ещё нигде не сохранён на диске.
    """

    name: str
    path: Path | None = None
    files: dict[str, str] = field(default_factory=dict)
    broadcast: dict[str, BroadcastConfig] = field(default_factory=dict)
    receive: dict[str, ReceiveConfig] = field(default_factory=dict)
    inputs: dict[str, InputsConfig] = field(default_factory=dict)
    output_names: dict[str, OutputNamesConfig] = field(default_factory=dict)
    touchscreen: dict[str, TouchscreenConfig] = field(default_factory=dict)
    # Пользовательская палитра ColorPickerDock — общая для всего проекта (не
    # привязана к конкретному файлу), список HEX-строк "#RRGGBB".
    custom_palette: list[str] = field(default_factory=list)
    # Размер экрана MonitorDock в пикселях [width, height] — общий на весь
    # проект (не привязан к конкретному файлу, как и custom_palette): экран
    # микроконтроллера — свойство физического монитора в технике, а не
    # отдельного lua-скрипта. `None` — не задан явно (свежий/старый проект
    # без сохранённого размера) — MonitorDock подставляет свой дефолт.
    monitor_size: list[int] | None = None
    # Несколько мониторов проекта (id/имя/размер). `monitor_size` остаётся
    # для обратной совместимости и равен размеру первого монитора.
    monitors: list[MonitorConfig] = field(default_factory=list)
    # Настройки тачскрина по мониторам: ключ `имя_файла::id_монитора`.
    monitor_touchscreen: dict[str, TouchscreenConfig] = field(default_factory=dict)
    dirty: set[str] = field(default_factory=set)

    def list_file_names(self) -> list[str]:
        return sorted(self.files)

    def get_broadcast(self, filename: str) -> BroadcastConfig:
        """Только для UI-путей, которые реально правят настройку файла (диалоги/дропдауны):
        лениво создаёт запись и возвращает ту же мутируемую запись при повторных вызовах —
        дальнейшие изменения полей возвращённого объекта сохраняются автоматически.
        Не использовать на горячем пути тика симуляции — материализует запись даже для
        нетронутых файлов; там нужно читать `self.broadcast.get(filename, BroadcastConfig())`."""
        filename = self._normalize(filename)
        return self.broadcast.setdefault(filename, BroadcastConfig())

    def get_receive(self, filename: str) -> ReceiveConfig:
        """Аналогично `get_broadcast` — только для UI-путей."""
        filename = self._normalize(filename)
        return self.receive.setdefault(filename, ReceiveConfig())

    def get_inputs(self, filename: str) -> InputsConfig:
        """Конфигурация источников ввода файла (или пустая, если не задана)."""
        return self.inputs.get(self._normalize(filename), InputsConfig())

    def set_inputs(self, filename: str, numbers: list[dict], bools: list[dict]) -> None:
        """Сохраняет конфигурацию источников ввода файла. Пустая конфигурация
        удаляется из метаданных, чтобы не захламлять `project.json`."""
        filename = self._normalize(filename)
        if not numbers and not bools:
            self.inputs.pop(filename, None)
            return
        self.inputs[filename] = InputsConfig(numbers=numbers, bools=bools)

    def get_output_names(self, filename: str) -> OutputNamesConfig:
        """Имена каналов вывода файла (или пустые, если не заданы)."""
        return self.output_names.get(self._normalize(filename), OutputNamesConfig())

    def set_output_names(self, filename: str, numbers: dict[str, str], bools: dict[str, str]) -> None:
        """Сохраняет имена каналов вывода файла. Пустая конфигурация удаляется
        из метаданных, чтобы не захламлять `project.json`."""
        filename = self._normalize(filename)
        if not numbers and not bools:
            self.output_names.pop(filename, None)
            return
        self.output_names[filename] = OutputNamesConfig(numbers=numbers, bools=bools)

    def get_touchscreen(self, filename: str) -> TouchscreenConfig:
        """Конфигурация тачскрина файла (или дефолт, если не задана)."""
        return self.touchscreen.get(self._normalize(filename), TouchscreenConfig())

    def set_touchscreen(self, filename: str, config: TouchscreenConfig) -> None:
        """Сохраняет конфигурацию тачскрина файла. Полностью выключенная
        (оба enabled=False) конфигурация удаляется, чтобы не захламлять
        `project.json`."""
        filename = self._normalize(filename)
        if not config.enabled and not config.second_enabled and not config.broadcast_screen_size:
            self.touchscreen.pop(filename, None)
            return
        self.touchscreen[filename] = config

    def get_monitor_touchscreen(self, filename: str, monitor_id: str) -> TouchscreenConfig:
        """Конфигурация тачскрина конкретного монитора файла (или дефолт)."""
        filename = self._normalize(filename)
        return self.monitor_touchscreen.get(f"{filename}::{monitor_id}", TouchscreenConfig())

    def set_monitor_touchscreen(self, filename: str, monitor_id: str, config: TouchscreenConfig) -> None:
        """Сохраняет конфигурацию тачскрина монитора. Полностью выключенная
        конфигурация удаляется, чтобы не захламлять `project.json`."""
        filename = self._normalize(filename)
        key = f"{filename}::{monitor_id}"
        if not config.enabled and not config.second_enabled and not config.broadcast_screen_size:
            self.monitor_touchscreen.pop(key, None)
            return
        self.monitor_touchscreen[key] = config

    def remove_monitor_touchscreen(self, monitor_id: str) -> None:
        """Удаляет настройки тачскрина монитора во всех файлах проекта
        (ключи, оканчивающиеся на `::id_монитора`)."""
        suffix = f"::{monitor_id}"
        for key in [k for k in self.monitor_touchscreen if k.endswith(suffix)]:
            self.monitor_touchscreen.pop(key, None)

    @staticmethod
    def _monitor_touchscreen_file(key: str) -> str:
        """Имя файла из ключа `имя_файла::id_монитора`."""
        return key.partition("::")[0]

    def _remove_monitor_touchscreen_file(self, filename: str) -> None:
        for key in [k for k in self.monitor_touchscreen if self._monitor_touchscreen_file(k) == filename]:
            self.monitor_touchscreen.pop(key, None)

    def _remove_monitor_touchscreen_folder(self, folder: str) -> None:
        prefix = f"{folder}/"
        for key in list(self.monitor_touchscreen):
            filename = self._monitor_touchscreen_file(key)
            if filename == folder or filename.startswith(prefix):
                self.monitor_touchscreen.pop(key, None)

    def _rename_monitor_touchscreen_file(self, old_name: str, new_name: str) -> None:
        renamed: dict[str, TouchscreenConfig] = {}
        for key, cfg in self.monitor_touchscreen.items():
            filename, separator, monitor_id = key.partition("::")
            if separator and filename == old_name:
                key = f"{new_name}::{monitor_id}"
            renamed[key] = cfg
        self.monitor_touchscreen = renamed

    def _rename_monitor_touchscreen_folder(self, old: str, new: str) -> None:
        old_prefix = f"{old}/"
        renamed: dict[str, TouchscreenConfig] = {}
        for key, cfg in self.monitor_touchscreen.items():
            filename, separator, monitor_id = key.partition("::")
            if separator and (filename == old or filename.startswith(old_prefix)):
                key = f"{new}{filename[len(old):]}::{monitor_id}"
            renamed[key] = cfg
        self.monitor_touchscreen = renamed

    def read_file(self, filename: str) -> str:
        filename = self._normalize(filename)
        if filename not in self.files:
            raise KeyError(t("project.file_not_found", name=filename))
        return self.files[filename]

    def save_file(self, filename: str, content: str) -> str:
        """Записывает содержимое файла в память (без записи на диск). Возвращает нормализованное имя."""
        filename = self._normalize(filename)
        self.files[filename] = content
        return filename

    def write_file(self, filename: str) -> None:
        """Записывает уже сохранённое в память (`save_file`) содержимое файла на диск."""
        if self.path is None:
            raise ValueError(t("project.no_folder"))
        filename = self._normalize(filename)
        self.path.mkdir(parents=True, exist_ok=True)
        target = self.path / filename
        target.parent.mkdir(parents=True, exist_ok=True)  # вложенные папки: "sub/dir/x.lua"
        write_text_with_retry(target, self.files[filename])
        self.dirty.discard(filename)

    def write_all_files(self) -> None:
        for filename in self.files:
            self.write_file(filename)

    def add_file(self, filename: str, content: str | None = None) -> str:
        filename = self._normalize(filename)
        if filename in self.files:
            raise ValueError(t("project.file_exists", name=filename))
        self.files[filename] = content if content is not None else DEFAULT_LUA_TEMPLATE
        return filename

    def remove_file(self, filename: str) -> None:
        filename = self._normalize(filename)
        if filename not in self.files:
            raise ValueError(t("project.file_not_found", name=filename))
        # Сначала диск, потом память: если файл занят/папка только для чтения,
        # OSError не оставит модель проекта в полуизменённом состоянии.
        if self.path is not None:
            target = self.path / filename
            target.unlink(missing_ok=True)
            self._prune_empty_dirs(target.parent)
        del self.files[filename]
        self.dirty.discard(filename)
        self.inputs.pop(filename, None)
        self.output_names.pop(filename, None)
        self.touchscreen.pop(filename, None)
        self._remove_monitor_touchscreen_file(filename)
        self._scrub_channel_routing_references(filename)

    def rename_file(self, old_name: str, new_name: str) -> str:
        """Переименовывает файл проекта: содержимое переносится под новое имя,
        файл на диске переименовывается, а настройки трансляции/приёма каналов
        этого файла и ссылки на него в остальных файлах обновляются."""
        old_name = self._normalize(old_name)
        new_name = self._normalize(new_name)
        if old_name == new_name:
            return new_name
        if old_name not in self.files:
            raise ValueError(t("project.file_not_found", name=old_name))
        if new_name in self.files:
            raise ValueError(t("project.file_exists", name=new_name))

        # Сначала диск, потом память: при ошибке переименования на диске
        # модель проекта остаётся прежней (см. remove_file).
        if self.path is not None:
            old_path = self.path / old_name
            if old_path.exists():
                new_path = self.path / new_name
                new_path.parent.mkdir(parents=True, exist_ok=True)
                old_path.rename(new_path)
                self._prune_empty_dirs(old_path.parent)
        self.files[new_name] = self.files.pop(old_name)
        if old_name in self.dirty:
            self.dirty.discard(old_name)
            self.dirty.add(new_name)
        if old_name in self.inputs:
            self.inputs[new_name] = self.inputs.pop(old_name)
        if old_name in self.output_names:
            self.output_names[new_name] = self.output_names.pop(old_name)
        if old_name in self.touchscreen:
            self.touchscreen[new_name] = self.touchscreen.pop(old_name)
        self._rename_monitor_touchscreen_file(old_name, new_name)
        self._rename_channel_routing_references(old_name, new_name)
        return new_name

    def _scrub_channel_routing_references(self, filename: str) -> None:
        """Удаляет настройки трансляции/приёма самого удалённого файла и вычищает
        ссылки на него из настроек остальных файлов (иначе останутся висячие
        имена в чужих targets/sources после удаления)."""
        self.broadcast.pop(filename, None)
        self.receive.pop(filename, None)
        for cfg in self.broadcast.values():
            if isinstance(cfg.targets, list) and filename in cfg.targets:
                cfg.targets.remove(filename)
        for cfg in self.receive.values():
            if filename in cfg.sources:
                cfg.sources.remove(filename)
            cfg.numbers.pop(filename, None)
            cfg.bools.pop(filename, None)

    def _rename_channel_routing_references(self, old_name: str, new_name: str) -> None:
        """Переносит настройки трансляции/приёма переименованного файла на новое
        имя и заменяет ссылки на старое имя в настройках остальных файлов."""
        if old_name in self.broadcast:
            self.broadcast[new_name] = self.broadcast.pop(old_name)
        if old_name in self.receive:
            self.receive[new_name] = self.receive.pop(old_name)
        for cfg in self.broadcast.values():
            if isinstance(cfg.targets, list):
                cfg.targets = [new_name if t == old_name else t for t in cfg.targets]
        for cfg in self.receive.values():
            cfg.sources = [new_name if s == old_name else s for s in cfg.sources]
            for key in (cfg.numbers, cfg.bools):
                if old_name in key:
                    key[new_name] = key.pop(old_name)

    def metadata_json(self) -> str:
        """JSON-содержимое `project.json` (без записи на диск)."""
        data = {
            "name": self.name,
            # Нетронутые (равные дефолту) записи не пишутся — иначе любой проект
            # обрастал бы шумом в JSON просто за счёт того, что файл существует.
            "broadcast": {f: asdict(cfg) for f, cfg in self.broadcast.items() if cfg != BroadcastConfig()},
            "receive": {f: asdict(cfg) for f, cfg in self.receive.items() if cfg != ReceiveConfig()},
            "inputs": {f: asdict(cfg) for f, cfg in self.inputs.items() if cfg.numbers or cfg.bools},
            "output_names": {f: asdict(cfg) for f, cfg in self.output_names.items() if cfg.numbers or cfg.bools},
            "touchscreen": {
                f: asdict(cfg)
                for f, cfg in self.touchscreen.items()
                if cfg.enabled or cfg.second_enabled or cfg.broadcast_screen_size
            },
            "custom_palette": list(self.custom_palette),
            "monitor_size": list(self.monitor_size) if self.monitor_size else None,
        }
        if self.monitors:
            data["monitors"] = [asdict(monitor) for monitor in self.monitors]
        if self.monitor_touchscreen:
            data["monitor_touchscreen"] = {
                key: asdict(cfg) for key, cfg in self.monitor_touchscreen.items()
            }
        return json.dumps(data, ensure_ascii=False, indent=2)

    def save(self, path: Path | None = None) -> None:
        """Сохраняет метаданные проекта (имя, конфигурация трансляции/приёма) в
        `project.json` внутри папки проекта. Сами lua-файлы не трогает —
        см. `write_file`/`write_all_files`."""
        target = Path(path) if path is not None else self.path
        if target is None:
            raise ValueError(t("project.no_folder"))
        target.mkdir(parents=True, exist_ok=True)
        write_text_with_retry(target / METADATA_FILENAME, self.metadata_json())
        self.path = target

    @staticmethod
    def _normalize(filename: str) -> str:
        filename = filename.strip().replace("\\", "/")
        if not filename.lower().endswith(".lua"):
            filename += ".lua"
        return filename

    def _prune_empty_dirs(self, folder: Path) -> None:
        """Удаляет опустевшие подпапки после удаления/переименования файла,
        чтобы дерево проекта не обрастало пустыми узлами. Идёт от `folder`
        вверх до корня проекта, но не дальше него (за пределами `path`
        `relative_to` бросит ValueError — это страховка от имён с `..`)."""
        if self.path is None:
            return
        try:
            current = folder.resolve().relative_to(self.path.resolve())
        except ValueError:
            return
        current = self.path / current
        while current != self.path and current.is_dir() and not any(current.iterdir()):
            try:
                current.rmdir()
            except OSError:
                break
            current = current.parent

    # ---- папки проекта (браузер показывает и пустые) ----

    @staticmethod
    def _normalize_folder(path: str) -> str:
        """Путь папки внутри проекта: обратные слэши -> прямые, без начальных/
        конечных слэшей. В отличие от `_normalize` суффикс .lua не добавляется;
        пустое имя и путь с `..` отвергаются вызывающим кодом через ValueError."""
        normalized = path.strip().replace("\\", "/").strip("/")
        if not normalized:
            raise ValueError(t("project.folder_empty"))
        if normalized == ".." or normalized.startswith("../") or "/../" in normalized or normalized.endswith("/.."):
            raise ValueError(t("project.folder_invalid", name=normalized))
        if normalized.lower().endswith(".lua"):
            raise ValueError(t("project.folder_invalid", name=normalized))
        return normalized

    def list_folder_paths(self) -> list[str]:
        """Все папки проекта (включая пустые) как относительные пути с `/`.
        Читает диск: словарь `files` про пустые папки знать не может. Для ещё
        не сохранённого проекта (`path is None`) папок нет."""
        if self.path is None or not self.path.is_dir():
            return []
        result: set[str] = set()
        for current, dirnames, _files in os.walk(self.path):
            dirnames[:] = [name for name in dirnames if not name.startswith(".")]
            for name in dirnames:
                relative = (Path(current) / name).relative_to(self.path)
                result.add(relative.as_posix())
        return sorted(result)

    def add_folder(self, path: str) -> str:
        """Создаёт папку внутри проекта (включая недостающих родителей).
        Возвращает нормализованное имя. Ошибка, если папка/файл с таким
        именем уже существует."""
        path = self._normalize_folder(path)
        if path in self.files or path in self.list_folder_paths():
            raise ValueError(t("project.folder_exists", name=path))
        if self.path is not None:
            (self.path / path).mkdir(parents=True, exist_ok=False)
        return path

    def rename_folder(self, old: str, new: str) -> str:
        """Переименовывает папку: переносит каталог на диске, ключи файлов
        `старое/x.lua` -> `новое/x.lua` во всех настройках и `dirty`."""
        old = self._normalize_folder(old)
        new = self._normalize_folder(new)
        if old == new:
            return new
        disk_dir = self.path / old if self.path is not None else None
        folder_known = disk_dir is not None and disk_dir.is_dir()
        files_inside = [name for name in self.files if name.startswith(f"{old}/")]
        if not folder_known and not files_inside:
            raise ValueError(t("project.folder_not_found", name=old))
        if self.path is not None and (self.path / new).exists():
            raise ValueError(t("project.folder_exists", name=new))
        if self.path is not None and any(name == new or name.startswith(f"{new}/") for name in self.files):
            raise ValueError(t("project.folder_exists", name=new))

        if folder_known:
            disk_dir.rename(self.path / new)
        for name in files_inside:
            self.files[f"{new}/{name[len(old) + 1:]}"] = self.files.pop(name)
            if name in self.dirty:
                self.dirty.discard(name)
                self.dirty.add(f"{new}/{name[len(old) + 1:]}")
            for registry in (self.inputs, self.output_names, self.touchscreen):
                if name in registry:
                    registry[f"{new}/{name[len(old) + 1:]}"] = registry.pop(name)
            self._rename_monitor_touchscreen_file(name, f"{new}/{name[len(old) + 1:]}")
            self._rename_channel_routing_references(name, f"{new}/{name[len(old) + 1:]}")
        self._rename_monitor_touchscreen_folder(old, new)
        return new

    def remove_folder(self, path: str) -> list[str]:
        """Удаляет папку со всем содержимым: из модели (файлы + настройки,
        вычистка ссылок трансляции/приёма) и с диска. Возвращает имена
        удалённых файлов — вызывающий код закрывает их вкладки."""
        path = self._normalize_folder(path)
        disk_dir = self.path / path if self.path is not None else None
        files_inside = sorted(name for name in self.files if name.startswith(f"{path}/"))
        if not ((disk_dir is not None and disk_dir.is_dir()) or files_inside):
            raise ValueError(t("project.folder_not_found", name=path))
        # Сначала диск, потом память: при ошибке удаления на диске модель
        # проекта остаётся прежней (см. remove_file).
        if disk_dir is not None and disk_dir.is_dir():
            shutil.rmtree(disk_dir)
        for name in files_inside:
            del self.files[name]
            self.dirty.discard(name)
            self.inputs.pop(name, None)
            self.output_names.pop(name, None)
            self.touchscreen.pop(name, None)
            self._remove_monitor_touchscreen_file(name)
            self._scrub_channel_routing_references(name)
        self._remove_monitor_touchscreen_folder(path)
        return files_inside

    @classmethod
    def create(cls, path: Path, name: str) -> "Project":
        path = Path(path)
        project = cls(name=name, path=path, files={"main.lua": DEFAULT_LUA_TEMPLATE})
        project.save()
        project.write_all_files()
        return project

    @classmethod
    def new_unsaved(cls, name: str = None) -> "Project":
        """Создаёт проект только в памяти — без папки на диске (пока не сохранён)."""
        return cls(name=name or t("project.new_project"), path=None, files={"main.lua": DEFAULT_LUA_TEMPLATE})

    @classmethod
    def open(cls, path: Path) -> "Project":
        """Открывает папку проекта: `.lua`-файлы читаются прямо из неё, включая
        вложенные подпапки (имена файлов в проекте — относительные пути с `/`,
        например "sub/helper.lua"; можно открыть даже папку, никогда не
        тронутую этим приложением — просто набор lua-файлов), метаданные — из
        `project.json`, если он есть. В пустой папке создаётся новый `main.lua`
        (проект никогда не бывает без файлов)."""
        path = Path(path)
        if not path.is_dir():
            raise ValueError(t("project.not_folder", path=path))

        metadata_path = path / METADATA_FILENAME
        if metadata_path.exists():
            data = json.loads(metadata_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
            name = str(data.get("name") or path.name)
            broadcast = _load_configs(BroadcastConfig, data.get("broadcast"))
            receive = _load_configs(ReceiveConfig, data.get("receive"))
            inputs = _load_configs(InputsConfig, data.get("inputs"))
            output_names = _load_configs(OutputNamesConfig, data.get("output_names"))
            touchscreen = _load_configs(TouchscreenConfig, data.get("touchscreen"))
            raw_palette = data.get("custom_palette")
            custom_palette = [str(color) for color in raw_palette] if isinstance(raw_palette, list) else []
            monitors = _parse_monitors(data.get("monitors"))
            if monitors:
                monitor_size = [monitors[0].width, monitors[0].height]
            else:
                monitor_size = _parse_monitor_size(data.get("monitor_size"))
                if monitor_size is not None:
                    monitors = [MonitorConfig(
                        id="monitor_1", name="", width=monitor_size[0], height=monitor_size[1]
                    )]
            monitor_touchscreen = _load_monitor_touchscreen(data.get("monitor_touchscreen"))
        else:
            name = path.name
            broadcast = {}
            receive = {}
            inputs = {}
            output_names = {}
            touchscreen = {}
            custom_palette = []
            monitors = []
            monitor_size = None
            monitor_touchscreen = {}

        files = {
            lua_path.relative_to(path).as_posix(): lua_path.read_text(encoding="utf-8")
            for lua_path in sorted(path.rglob("*.lua"))
        }
        if not files:
            files = {"main.lua": DEFAULT_LUA_TEMPLATE}
        return cls(
            name=name,
            path=path,
            files=files,
            broadcast=broadcast,
            receive=receive,
            inputs=inputs,
            output_names=output_names,
            touchscreen=touchscreen,
            custom_palette=custom_palette,
            monitor_size=monitor_size,
            monitors=monitors,
            monitor_touchscreen=monitor_touchscreen,
        )
