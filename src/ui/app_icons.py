"""Общий доступ к иконкам приложения (SVG-файлы в `src/icons`).

Иконки Material Symbols (заливка `#e3e3e3`), подключаются в кнопки/действия
через `QIcon`, в QSS — через `icon_url` (например, для крестиков вкладок).
Для раскраски в произвольный цвет — `tinted_icon` (иконки дерева проекта:
файлы/папки/стрелки каналов).
"""

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap

ICONS_DIR = Path(__file__).resolve().parent.parent / "icons"

# Имена файлов единого формата Material Symbols.
ICON_NAMES = (
    "add",
    "arrow_downward",
    "arrow_forward_ios",
    "arrow_upward",
    "close",
    "compress",
    "delete",
    "description",
    "download",
    "folder",
    "menu",
    "pause",
    "play_arrow",
    "radio_button_checked",
    "radio_button_unchecked",
    "resume",
    "search",
    "settings",
    "stop",
)


def icon_path(name: str) -> Path:
    return ICONS_DIR / f"{name}_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"


def app_icon(name: str) -> QIcon:
    return QIcon(str(icon_path(name)))


_TINT_CACHE: dict[tuple[str, str], QIcon] = {}


def tinted_icon(name: str, hex_color: str) -> QIcon:
    """Иконка Material Symbols, перекрашенная в `hex_color`.

    SVG одноцветный (заливка #e3e3e3): рисуем пиксельную копию и заливаем
    её цветом в режиме SourceIn — цвет остаётся только там, где были
    непрозрачные пиксели исходника. Результат кэшируется: иконки дерева
    перерисовываются на каждый refresh, а на каждый тик симуляции."""
    cache_key = (name, hex_color)
    cached = _TINT_CACHE.get(cache_key)
    if cached is not None:
        return cached

    source = QPixmap(str(icon_path(name)))
    result = QPixmap(source.size())
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.drawPixmap(0, 0, source)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(result.rect(), QColor(hex_color))
    painter.end()
    icon = QIcon(result)
    _TINT_CACHE[cache_key] = icon
    return icon


def icon_url(name: str) -> str:
    """Абсолютный путь с прямыми слэшами — для `url(...)` в QSS.

    Без схемы `file://`: Qt-стили не резолвят `file:///C:/...` в QSS `url()`
    (даёт пустую картинку — так пропадал крестик закрытия вкладки), а голый
    абсолютный путь с прямыми слэшами Qt понимает штатно."""
    return icon_path(name).as_posix()
