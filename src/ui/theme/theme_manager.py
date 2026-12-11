import json
import re
from pathlib import Path

from src.ui.settings import get_settings
from src.ui.theme.theme import DEFAULT_THEME

THEMES_DIR = Path(__file__).resolve().parent.parent.parent.parent / "themes"
THEMES_DIR.mkdir(parents=True, exist_ok=True)

ACTIVE_THEME_SETTING = "Theme/active_theme"


def _safe_filename(name: str) -> str:
    return re.sub(r"[^a-zA-Zа-яА-Я0-9_\- ]+", "_", name.strip()) or "theme"


def _path_for(name: str) -> Path:
    return THEMES_DIR / f"{_safe_filename(name)}.json"


def list_themes() -> list[str]:
    return sorted(path.stem for path in THEMES_DIR.glob("*.json"))


def save_theme(name: str, theme: dict[str, str]) -> None:
    _path_for(name).write_text(json.dumps(theme, indent=2, ensure_ascii=False), encoding="utf-8")


def load_theme(name: str) -> dict[str, str]:
    data = json.loads(_path_for(name).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"theme file must contain a JSON object: {name}")
    return {**DEFAULT_THEME, **data}


def delete_theme(name: str) -> None:
    _path_for(name).unlink(missing_ok=True)


def get_active_theme_name() -> str | None:
    return get_settings().value(ACTIVE_THEME_SETTING, None)


def set_active_theme_name(name: str | None) -> None:
    settings = get_settings()
    if name is None:
        settings.remove(ACTIVE_THEME_SETTING)
    else:
        settings.setValue(ACTIVE_THEME_SETTING, name)


def try_load_theme(name: str) -> dict[str, str]:
    """`load_theme`, но битый или нечитаемый файл темы не бросается наружу, а
    даёт заводскую тему. Файл мог дозаписаться не полностью при аварийном
    завершении или быть испорчен при правке руками; вызывающий код — это
    `main()` до создания окна и слоты кнопок диалогов темы/подсветки, где
    необработанное исключение означало бы невозможность запустить
    приложение или его аварийное завершение."""
    try:
        return load_theme(name)
    except (OSError, ValueError, TypeError):
        return dict(DEFAULT_THEME)


def load_active_theme() -> dict[str, str]:
    """Активная тема или заводская (см. `try_load_theme`). Имя активной темы
    при этом не сбрасывается — после починки файла выбор восстановится."""
    name = get_active_theme_name()
    return try_load_theme(name) if name else dict(DEFAULT_THEME)
