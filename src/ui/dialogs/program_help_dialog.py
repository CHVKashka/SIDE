"""Окно «Справка → Помощь по программе»: краткое описание каждого модуля
(дока) программы — дерево проекта, библиотеки, редактор, консоль, выход,
вход, монитор, цвета, связи. Оформление один в один с «Справка → API»
(`src/ui/dialogs/api_help_dialog.py`) — те же раскрывающиеся по клику строки
из `src/ui/widgets/expandable_entry.py`, тот же поиск, та же цветовая схема.

У модулей нет ни аргументов, ни вложенных методов, ни отдельного
«возвращаемого значения» — поэтому каждая строка здесь плоская: клик по
заголовку сразу разворачивает описание модуля, без промежуточного уровня
вложенных строк (в отличие от `screen`/`string` и т.п. в API-справке).
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QSize
from PyQt6.QtWidgets import QDialog, QLineEdit, QScrollArea, QVBoxLayout, QWidget

from src.i18n import t
from src.ui.lua.api_help_data import API_HELP_COLORS
from src.ui.widgets.expandable_entry import ExpandableEntry

ICONS_DIR = Path(__file__).resolve().parent.parent.parent / "icons"

# Значок "i" в кружке — по смыслу подходит справке по модулям программы
# лучше, чем "родные для IDE" иконки API-справки (pause/print).
_MODULE_ICON = ICONS_DIR / "info_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"

# В отличие от "строчных" иконок API-справки (100x20, соотношение 5:1),
# это квадратная иконка 24x24 — если рисовать её в те же 100x20 (как в
# ExpandableEntry по умолчанию), она впишется по высоте (в 20px) и
# "утонет" в лишнем пустом поле по бокам своего же лейбла, отчего между
# ней и текстом строки визуально появляется большой зазор. Поэтому здесь
# задаём собственный, соответствующий её реальной форме размер — квадрат
# высотой с саму строку (20px, как и раньше), без лишних полей.
_MODULE_ICON_SIZE = QSize(20, 20)

# Пары ключей локали (заголовок, текст) для каждого модуля/дока программы.
PROGRAM_HELP_MODULES: tuple[tuple[str, str], ...] = (
    ("help.project_tree.title", "help.project_tree.text"),
    ("help.libraries.title", "help.libraries.text"),
    ("help.editor.title", "help.editor.text"),
    ("help.console.title", "help.console.text"),
    ("help.output.title", "help.output.text"),
    ("help.input.title", "help.input.text"),
    ("help.monitor.title", "help.monitor.text"),
    ("help.color_picker.title", "help.color_picker.text"),
    ("help.connections.title", "help.connections.text"),
)


class ProgramHelpDialog(QDialog):
    """Немодальное окно справки по модулям программы — тот же паттерн, что
    и ApiHelpDialog (поиск, сворачиваемые описания, один и тот же класс
    ExpandableEntry)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(t("program_help.title"))
        self.resize(640, 720)
        # Немодальное — как и справка по API, должна оставаться открытой,
        # пока пользователь работает в другом окне/доке.
        self.setModal(False)

        self._search = QLineEdit(self)
        self._search.setPlaceholderText(t("program_help.search_placeholder"))
        self._search.textChanged.connect(self._apply_filter)

        self._rows_container = QWidget(self)
        self._rows_layout = QVBoxLayout(self._rows_container)
        self._rows_layout.setContentsMargins(4, 4, 4, 4)
        self._rows_layout.setSpacing(1)
        self._rows_layout.addStretch(1)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setWidget(self._rows_container)

        layout = QVBoxLayout(self)
        layout.addWidget(self._search)
        layout.addWidget(scroll, 1)

        self._entries: list[tuple[str, QWidget]] = []
        for title_key, text_key in PROGRAM_HELP_MODULES:
            self._add_entry(title_key, text_key)

    def _add_entry(self, title_key: str, text_key: str) -> None:
        entry = ExpandableEntry(
            t(title_key),
            "",
            t(text_key),
            "",
            API_HELP_COLORS["without_methods"],
            API_HELP_COLORS["args"],
            indent=0,
            icon_path=_MODULE_ICON,
            parent=self._rows_container,
            icon_size=_MODULE_ICON_SIZE,
        )
        self._rows_layout.insertWidget(self._rows_layout.count() - 1, entry)
        self._entries.append((entry.search_text, entry))

    def _apply_filter(self, text: str) -> None:
        needle = text.strip().lower()
        for search_text, widget in self._entries:
            widget.setVisible(not needle or needle in search_text)
