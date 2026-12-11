import json
from pathlib import Path

from src.ui.settings import get_settings

RECENT_PROJECTS_SETTING = "RecentProjects/paths"
MAX_RECENT = 10


def is_valid_project(path: Path) -> bool:
    """Настоящий сохранённый проект — папка с хотя бы одним `.lua`-файлом.
    Пустая или удалённая папка проектом не считается: перезапуск не должен
    «открывать из памяти» удалённые файлы."""
    return path.is_dir() and any(path.glob("*.lua"))


def get_recent_projects() -> list[Path]:
    """Список недавних проектов, самый свежий первым. Удалённые/опустевшие
    папки отфильтрованы и вычищены из настроек, чтобы не висели мёртвыми."""
    raw = get_settings().value(RECENT_PROJECTS_SETTING, "")
    if not raw:
        return []
    try:
        raw_paths = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(raw_paths, list):
        return []
    valid = [path for path in (Path(p) for p in raw_paths if isinstance(p, str)) if is_valid_project(path)]
    if len(valid) != len(raw_paths):
        get_settings().setValue(RECENT_PROJECTS_SETTING, json.dumps([str(p) for p in valid]))
    return valid


def add_recent_project(path: Path) -> None:
    path = Path(path)
    paths = [str(p) for p in get_recent_projects() if p != path]
    paths.insert(0, str(path))
    get_settings().setValue(RECENT_PROJECTS_SETTING, json.dumps(paths[:MAX_RECENT]))


def get_last_project() -> Path | None:
    recents = get_recent_projects()
    return recents[0] if recents else None
