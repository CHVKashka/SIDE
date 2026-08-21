"""Общие виджеты «раскрывающейся по клику строки справки» — вынесены из
`src/ui/dialogs/api_help_dialog.py`, чтобы то же самое оформление (иконка
по левому краю + стрелка-индикатор + цветной rich-text заголовок,
разворачивающийся клик по нему в подробное описание) переиспользовалось и
другими справочными окнами (см. `src/ui/dialogs/program_help_dialog.py`) без
дублирования кода.

Разрешение текста (i18n-ключи → готовые строки описания/returns) остаётся на
стороне каждого конкретного диалога — эти виджеты принимают уже готовые
строки и ничего не знают про `t()`/локали.
"""

from __future__ import annotations

import html
from pathlib import Path

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

# Размер по умолчанию — родной размер "строчных" иконок API-справки
# (DEV_icon.svg, LuaAPI_icon.svg, StormworksAPI_icon.svg) — 100x20
# (соотношение 5:1), рисуем как есть, без уменьшения. Иконки другой формы
# (например квадратные "_24dp_") должны передавать свой icon_size в
# ClickableHeader/ExpandableEntry — иначе квадратная иконка впишется по
# высоте в 100x20 и будет "плавать" в лишнем пустом поле по бокам, отчего
# между ней и текстом визуально появляется большой зазор.
ICON_SIZE = QSize(100, 20)

# Было 4px сверху/снизу — по +5px с каждой стороны даёт +10px к высоте
# каждой кнопки-заголовка ("вкладки"), не трогая сам шрифт/иконку.
HEADER_VERTICAL_PADDING = 9


class ClickableHeader(QWidget):
    """Заголовок строки: иконка (если есть, по левому краю) + стрелка-
    индикатор + rich-text заголовок (цветное имя + аргументы отдельным
    цветом). QPushButton не умеет rich text, а обычный QLabel не кликабелен —
    поэтому свой виджет с mousePressEvent."""

    clicked = pyqtSignal()

    def __init__(
        self,
        html_text: str,
        indent: int,
        icon_path: Path | None,
        parent: QWidget | None = None,
        icon_size: QSize = ICON_SIZE,
    ):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("ApiHelp_header")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6 + indent, HEADER_VERTICAL_PADDING, 6, HEADER_VERTICAL_PADDING)
        layout.setSpacing(6)

        if icon_path is not None and icon_path.is_file():
            icon_label = QLabel(self)
            icon_label.setPixmap(QIcon(str(icon_path)).pixmap(icon_size))
            icon_label.setFixedSize(icon_size)
            layout.addWidget(icon_label)

        self._arrow = QLabel("▸", self)
        self._arrow.setFixedWidth(12)
        layout.addWidget(self._arrow)

        self._label = QLabel(html_text, self)
        self._label.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(self._label, 1)

        self.setStyleSheet(
            "#ApiHelp_header { background: transparent; border-radius: 4px; }"
            "#ApiHelp_header:hover { background: rgba(255, 255, 255, 20); }"
        )

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt override)
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def set_expanded(self, expanded: bool) -> None:
        self._arrow.setText("▾" if expanded else "▸")


class ExpandableEntry(QWidget):
    """Одна разворачиваемая строка справки — заголовок + скрытая по
    умолчанию панель с описанием и (опционально) возвращаемым значением.
    `toggled` сообщает наружу о смене состояния — этим пользуется, например,
    группа в ApiHelpDialog, чтобы вместе с описанием таблицы показывать/
    прятать и список её методов.

    В отличие от прежней внутренней `_EntryRow` из `api_help_dialog.py`,
    принимает уже готовые строки `description`/`returns` (а не i18n-ключ) —
    это обязанность вызывающего диалога, чтобы виджет не был завязан на
    конкретную схему ключей локали (`api_help.entries.*` vs `program_help.*`
    и т.п.)."""

    toggled = pyqtSignal(bool)

    def __init__(
        self,
        title: str,
        args: str,
        description: str,
        returns: str,
        title_color: str,
        args_color: str,
        indent: int,
        returns_label: str = "",
        icon_path: Path | None = None,
        parent: QWidget | None = None,
        icon_size: QSize = ICON_SIZE,
    ):
        super().__init__(parent)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header_html = f'<span style="color:{title_color}; font-weight:600;">{html.escape(title)}</span>'
        if args:
            header_html += f' <span style="color:{args_color};">{html.escape(args)}</span>'

        self._header = ClickableHeader(header_html, indent, icon_path, self, icon_size=icon_size)
        self._header.clicked.connect(self._toggle)
        outer.addWidget(self._header)

        self._detail = QLabel(self)
        self._detail.setObjectName("ApiHelp_detail")
        self._detail.setTextFormat(Qt.TextFormat.RichText)
        self._detail.setWordWrap(True)
        self._detail.setContentsMargins(6 + indent + 18, 2, 10, 10)
        detail_html = html.escape(description).replace("\n", "<br>")
        if returns:
            detail_html += f'<br><br><b>{html.escape(returns_label)}:</b> {html.escape(returns)}'
        self._detail.setText(detail_html)
        self._detail.setVisible(False)
        outer.addWidget(self._detail)

        # Текст для поиска — заголовок, аргументы, описание и возвращаемое
        # значение этой же строки (без учёта других строк группы).
        self.search_text = " ".join((title, args, description, returns)).lower()

    def _toggle(self) -> None:
        expanded = not self._detail.isVisible()
        self._detail.setVisible(expanded)
        self._header.set_expanded(expanded)
        self.toggled.emit(expanded)
