import json
from pathlib import Path

from src.ui.settings import get_settings

RECENT_PROJECTS_SETTING = "RecentProjects/paths"
MAX_RECENT = 10


def get_recent_projects() -> list[Path]:
    """Список недавних проектов, самый свежий первым. Удалённые/недоступные файлы отфильтрованы."""
    raw = get_settings().value(RECENT_PROJECTS_SETTING, "")
    if not raw:
        return []
    try:
        raw_paths = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return [path for path in (Path(p) for p in raw_paths) if path.exists()]


def add_recent_project(path: Path) -> None:
    path = Path(path)
    paths = [str(p) for p in get_recent_projects() if p != path]
    paths.insert(0, str(path))
    get_settings().setValue(RECENT_PROJECTS_SETTING, json.dumps(paths[:MAX_RECENT]))


def get_last_project() -> Path | None:
    recents = get_recent_projects()
    return recents[0] if recents else None
