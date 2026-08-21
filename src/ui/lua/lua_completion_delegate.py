"""Отрисовка попапа автодополнения: цветной кружок-иконка по категории
(ключевое слово / функция / переменная / класс / точка входа) слева и
подпись категории справа от имени — как в обычных IDE.

Для членов таблицы (`obj.метод`) поверх кружка-иконки рисуется маленький
значок частоты использования — как в PyCharm: зелёная стрелка вверх у
методов, которые вызывались чаще остальных в этом же списке подсказок,
красная стрелка вниз — у тех, что вызывались реже (см. `completion_stats`
и `CodeEditor._update_completer`/`_insert_completion`)."""

from PyQt6.QtCore import QPoint, QRect, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap, QPolygon
from PyQt6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from src.i18n import t
from src.ui.lua.lua_completion import KIND_LABELS

KIND_ROLE = Qt.ItemDataRole.UserRole + 1
USAGE_ROLE = Qt.ItemDataRole.UserRole + 2

# Значения для USAGE_ROLE — см. докстринг модуля.
USAGE_FREQUENT = "frequent"
USAGE_RARE = "rare"

ICON_SIZE = 16
ROW_HEIGHT = 22
KIND_COLUMN_WIDTH = 92

_USAGE_BADGE_SIZE = 7
# Зелёный/красный — те же оттенки, что уже использует приложение для
# состояний «запущено»/«остановлено» (кнопка Run в тулбаре), чтобы значок не
# вводил в палитру новый несогласованный цвет.
_USAGE_COLORS: dict[str, str] = {
    USAGE_FREQUENT: "#499C54",
    USAGE_RARE: "#C75450",
}

# letter + цвет кружка на попапе — согласовано с палитрой LuaSyntaxHighlighter,
# чтобы автодополнение визуально не спорило с подсветкой синтаксиса.
_KIND_STYLE: dict[str, tuple[str, str]] = {
    "keyword": ("K", "#c32669"),
    "function": ("ƒ", "#ffc66d"),
    "variable": ("v", "#9cdcfe"),
    "class": ("T", "#4ec9b0"),
    "entrypoint": ("E", "#ff9800"),
}

_ICON_CACHE: dict[str, QIcon] = {}


def icon_for_kind(kind: str) -> QIcon:
    icon = _ICON_CACHE.get(kind)
    if icon is not None:
        return icon

    letter, color = _KIND_STYLE.get(kind, ("?", "#808080"))
    pixmap = QPixmap(ICON_SIZE, ICON_SIZE)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawEllipse(0, 0, ICON_SIZE, ICON_SIZE)

    font = QFont()
    font.setBold(True)
    font.setPointSize(9)
    painter.setFont(font)
    painter.setPen(QColor("#1B1E28"))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, letter)
    painter.end()

    icon = QIcon(pixmap)
    _ICON_CACHE[kind] = icon
    return icon


class CompletionItemDelegate(QStyledItemDelegate):
    """Иконка категории + имя + справа приглушённая подпись категории."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        painter.save()

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.fillRect(option.rect, option.palette.highlight() if selected else option.palette.base())

        icon_rect = QRect(
            option.rect.left() + 6,
            option.rect.top() + (option.rect.height() - ICON_SIZE) // 2,
            ICON_SIZE,
            ICON_SIZE,
        )
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if icon is not None:
            icon.paint(painter, icon_rect)

        usage = index.data(USAGE_ROLE)
        color_hex = _USAGE_COLORS.get(usage)
        if color_hex is not None:
            self._paint_usage_badge(painter, icon_rect, usage, QColor(color_hex))

        kind = index.data(KIND_ROLE)
        kind_label = t(KIND_LABELS.get(kind, ""))

        name_rect = option.rect.adjusted(icon_rect.width() + 14, 0, -KIND_COLUMN_WIDTH, 0)
        painter.setPen(option.palette.highlightedText().color() if selected else option.palette.text().color())
        painter.drawText(name_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, index.data(Qt.ItemDataRole.DisplayRole))

        kind_rect = QRect(option.rect.right() - KIND_COLUMN_WIDTH, option.rect.top(), KIND_COLUMN_WIDTH - 8, option.rect.height())
        muted = option.palette.highlightedText().color() if selected else QColor("#7A7F8C")
        painter.setPen(muted)
        painter.drawText(kind_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, kind_label)

        painter.restore()

    @staticmethod
    def _paint_usage_badge(painter: QPainter, icon_rect: QRect, usage: str, color: QColor) -> None:
        """Маленький треугольник поверх правого нижнего угла кружка-иконки:
        вершиной вверх (зелёный) для часто используемых членов таблицы,
        вершиной вниз (красный) — для используемых реже остальных в этом же
        попапе (см. `_USAGE_COLORS`/`CodeEditor._update_completer`)."""
        size = _USAGE_BADGE_SIZE
        bx = icon_rect.right() - size + 2
        by = icon_rect.bottom() - size + 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        if usage == USAGE_FREQUENT:
            points = [QPoint(bx + size // 2, by), QPoint(bx, by + size), QPoint(bx + size, by + size)]
        else:
            points = [QPoint(bx, by), QPoint(bx + size, by), QPoint(bx + size // 2, by + size)]
        painter.drawPolygon(QPolygon(points))

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        size = super().sizeHint(option, index)
        return QSize(size.width(), ROW_HEIGHT)
