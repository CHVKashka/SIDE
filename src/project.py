import json
from dataclasses import dataclass, field
from pathlib import Path

EXTENSION = ".swproj"

DEFAULT_LUA_TEMPLATE = """function onTick()
end

function onDraw()
end

function httpReply(port, request, response)
end
"""


def ensure_extension(path: Path) -> Path:
    path = Path(path)
    return path if path.suffix.lower() == EXTENSION else path.with_suffix(EXTENSION)


@dataclass
class Project:
    """Проект — один JSON-файл (`.swproj`) с именем и словарём Lua-файлов.

    Изменения файлов (`add_file`/`remove_file`/`save_file`) живут в памяти,
    на диск попадают только по явному `save()` — как обычный документ.
    `path is None` — ещё не сохранённый на диск проект (например, только
    что созданный автоматически при запуске без предыдущего проекта).
    """

    name: str
    path: Path | None = None
    files: dict[str, str] = field(default_factory=dict)

    def list_file_names(self) -> list[str]:
        return sorted(self.files)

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

    def save(self, path: Path | None = None) -> None:
        target = Path(path) if path is not None else self.path
        if target is None:
            raise ValueError("У проекта ещё нет пути на диске — сначала выберите, куда сохранить")
        target = ensure_extension(target)
        data = {"name": self.name, "files": self.files}
        target.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        self.path = target

    @staticmethod
    def _normalize(filename: str) -> str:
        filename = filename.strip()
        if not filename.lower().endswith(".lua"):
            filename += ".lua"
        return filename

    @classmethod
    def create(cls, path: Path, name: str) -> "Project":
        path = ensure_extension(Path(path))
        project = cls(name=name, path=path, files={"main.lua": DEFAULT_LUA_TEMPLATE})
        project.save()
        return project

    @classmethod
    def new_unsaved(cls, name: str = "Новый проект") -> "Project":
        """Создаёт проект только в памяти — без пути на диске (пока не сохранён)."""
        return cls(name=name, path=None, files={"main.lua": DEFAULT_LUA_TEMPLATE})

    @classmethod
    def open(cls, path: Path) -> "Project":
        path = Path(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        name = data.get("name") or path.stem
        files = data.get("files") or {}
        return cls(name=name, path=path, files=dict(files))
