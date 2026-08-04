import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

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
    `numbers`/`bools` — номера каналов (1..32), общие для всех получателей."""

    targets: str | list[str] = "none"
    numbers: list[int] = field(default_factory=list)
    bools: list[int] = field(default_factory=list)


@dataclass
class ReceiveConfig:
    """Настройка приёма каналов одним lua-файлом от других файлов проекта.
    `sources` — файлы, из которых принимаются данные. `numbers`/`bools` —
    словарь имя_файла-источника -> список принимаемых номеров каналов
    (раздельно на каждый источник, в отличие от `BroadcastConfig`)."""

    sources: list[str] = field(default_factory=list)
    numbers: dict[str, list[int]] = field(default_factory=dict)
    bools: dict[str, list[int]] = field(default_factory=dict)


@dataclass
class Project:
    """Проект — папка на диске с настоящими `.lua`-файлами внутри (их можно
    открывать/редактировать и вне IDE, они читаются любым инструментом
    Stormworks). `path` указывает на эту папку, а не на отдельный файл.

    Имя проекта и настройки трансляции/приёма каналов между файлами хранятся
    отдельно, в `project.json` внутри той же папки (`save()`/`open()`) — сами
    lua-файлы этот файл не трогает, ими занимаются `write_file`/`write_all_files`.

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

    def read_file(self, filename: str) -> str:
        filename = self._normalize(filename)
        if filename not in self.files:
            raise KeyError(f"Файл «{filename}» не найден в проекте")
        return self.files[filename]

    def save_file(self, filename: str, content: str) -> str:
        """Записывает содержимое файла в память (без записи на диск). Возвращает нормализованное имя."""
        filename = self._normalize(filename)
        self.files[filename] = content
        return filename

    def write_file(self, filename: str) -> None:
        """Записывает уже сохранённое в память (`save_file`) содержимое файла на диск."""
        if self.path is None:
            raise ValueError("У проекта ещё нет папки на диске — сначала выберите, куда сохранить")
        filename = self._normalize(filename)
        self.path.mkdir(parents=True, exist_ok=True)
        (self.path / filename).write_text(self.files[filename], encoding="utf-8")
        self.dirty.discard(filename)

    def write_all_files(self) -> None:
        for filename in self.files:
            self.write_file(filename)

    def add_file(self, filename: str, content: str | None = None) -> str:
        filename = self._normalize(filename)
        if filename in self.files:
            raise ValueError(f"Файл «{filename}» уже есть в проекте")
        self.files[filename] = content if content is not None else DEFAULT_LUA_TEMPLATE
        return filename

    def remove_file(self, filename: str) -> None:
        filename = self._normalize(filename)
        if filename not in self.files:
            raise ValueError(f"Файл «{filename}» не найден в проекте")
        del self.files[filename]
        self.dirty.discard(filename)
        if self.path is not None:
            (self.path / filename).unlink(missing_ok=True)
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
            raise ValueError(f"Файл «{old_name}» не найден в проекте")
        if new_name in self.files:
            raise ValueError(f"Файл «{new_name}» уже есть в проекте")

        self.files[new_name] = self.files.pop(old_name)
        if old_name in self.dirty:
            self.dirty.discard(old_name)
            self.dirty.add(new_name)
        if self.path is not None:
            old_path = self.path / old_name
            if old_path.exists():
                old_path.rename(self.path / new_name)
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

    def save(self, path: Path | None = None) -> None:
        """Сохраняет метаданные проекта (имя, конфигурация трансляции/приёма) в
        `project.json` внутри папки проекта. Сами lua-файлы не трогает —
        см. `write_file`/`write_all_files`."""
        target = Path(path) if path is not None else self.path
        if target is None:
            raise ValueError("У проекта ещё нет папки на диске — сначала выберите, куда сохранить")
        target.mkdir(parents=True, exist_ok=True)
        data = {
            "name": self.name,
            # Нетронутые (равные дефолту) записи не пишутся — иначе любой проект
            # обрастал бы шумом в JSON просто за счёт того, что файл существует.
            "broadcast": {f: asdict(cfg) for f, cfg in self.broadcast.items() if cfg != BroadcastConfig()},
            "receive": {f: asdict(cfg) for f, cfg in self.receive.items() if cfg != ReceiveConfig()},
        }
        (target / METADATA_FILENAME).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        self.path = target

    @staticmethod
    def _normalize(filename: str) -> str:
        filename = filename.strip()
        if not filename.lower().endswith(".lua"):
            filename += ".lua"
        return filename

    @classmethod
    def create(cls, path: Path, name: str) -> "Project":
        path = Path(path)
        project = cls(name=name, path=path, files={"main.lua": DEFAULT_LUA_TEMPLATE})
        project.save()
        project.write_all_files()
        return project

    @classmethod
    def new_unsaved(cls, name: str = "Новый проект") -> "Project":
        """Создаёт проект только в памяти — без папки на диске (пока не сохранён)."""
        return cls(name=name, path=None, files={"main.lua": DEFAULT_LUA_TEMPLATE})

    @classmethod
    def open(cls, path: Path) -> "Project":
        """Открывает папку проекта: `.lua`-файлы читаются прямо из неё (можно
        открыть даже папку, никогда не тронутую этим приложением — просто
        набор lua-файлов), метаданные — из `project.json`, если он есть."""
        path = Path(path)
        if not path.is_dir():
            raise ValueError(f"«{path}» — не папка проекта")

        metadata_path = path / METADATA_FILENAME
        if metadata_path.exists():
            data = json.loads(metadata_path.read_text(encoding="utf-8"))
            name = data.get("name") or path.name
            broadcast = {f: BroadcastConfig(**d) for f, d in (data.get("broadcast") or {}).items()}
            receive = {f: ReceiveConfig(**d) for f, d in (data.get("receive") or {}).items()}
        else:
            name = path.name
            broadcast = {}
            receive = {}

        files = {lua_path.name: lua_path.read_text(encoding="utf-8") for lua_path in sorted(path.glob("*.lua"))}
        return cls(name=name, path=path, files=files, broadcast=broadcast, receive=receive)
