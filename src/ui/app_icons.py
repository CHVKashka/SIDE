"""Общий доступ к иконкам приложения (SVG-файлы в `src/icons`).

Иконки Material Symbols (заливка `#e3e3e3`), подключаются в кнопки/действия
через `QIcon`, в QSS — через `icon_url` (например, для крестиков вкладок).
"""

from pathlib import Path

from PyQt6.QtGui import QIcon

ICONS_DIR = Path(__file__).resolve().parent.parent / "icons"

# Имена файлов единого формата Material Symbols.
ICON_NAMES = (
    "add",
    "close",
    "delete",
    "menu",
    "pause",
    "play_arrow",
    "resume",
    "search",
    "settings",
    "stop",
)


def icon_path(name: str) -> Path:
    return ICONS_DIR / f"{name}_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"


def app_icon(name: str) -> QIcon:
    return QIcon(str(icon_path(name)))


def icon_url(name: str) -> str:
    """Абсолютный `file:///`-URL с прямыми слэшами — для `url(...)` в QSS."""
    return "file:///" + icon_path(name).as_posix()
