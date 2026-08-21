"""Окно «Справка → API»: список функций/таблиц Lua и Stormworks API — данные
берутся из `src/ui/lua/api_help_data.py` (структура) и текущей локали
(тексты описаний/returns). Список методов таблицы (`.byte`, `.char` и т.д. у
`string`) изначально скрыт и разворачивается кликом по заголовку таблицы;
клик по самому методу отдельно разворачивает его подробное описание — так
список остаётся компактным на всех уровнях сразу.

Общее «раскрывающаяся строка» оформление (иконка слева, стрелка, цветной
заголовок) вынесено в `src/ui/widgets/expandable_entry.py` и переиспользуется
окном «Помощь по программе» (`src/ui/dialogs/program_help_dialog.py`).
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import QDialog, QLineEdit, QScrollArea, QVBoxLayout, QWidget

from src.i18n import t
from src.ui.lua.api_help_data import API_HELP_COLORS, API_HELP_ROWS, ApiHelpRow
from src.ui.widgets.expandable_entry import ExpandableEntry

ICONS_DIR = Path(__file__).resolve().parent.parent.parent / "icons"

_METHOD_INDENT = 22


class ApiHelpDialog(QDialog):
    """Немодальное окно справки по API — данные из `api_help_data.py` +
    текущей локали, с поиском, сворачиваемыми описаниями и сворачиваемым
    списком методов таблиц."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(t("api_help.title"))
        self.resize(640, 720)
        # Немодальное — справочник должен оставаться открытым, пока
        # пользователь пишет код в другом окне/доке.
        self.setModal(False)

        self._search = QLineEdit(self)
        self._search.setPlaceholderText(t("api_help.search_placeholder"))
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

        # (объединённый текст для поиска по всей группе — заголовок + все
        # методы, group_widget) — группа прячется целиком, если ничего в ней
        # не подошло под текст поиска.
        self._groups: list[tuple[str, QWidget]] = []
        for row in API_HELP_ROWS:
            self._add_group(row)

    def _add_group(self, row: ApiHelpRow) -> None:
        title_color = self._color_for(row)
        icon_path = ICONS_DIR / row.icon if row.icon else None
        returns_label = t("api_help.returns")

        group_widget = QWidget(self._rows_container)
        group_layout = QVBoxLayout(group_widget)
        group_layout.setContentsMargins(0, 0, 0, 0)
        group_layout.setSpacing(0)

        head_entry = ExpandableEntry(
            row.title,
            row.args,
            t(f"api_help.entries.{row.i18n_key}.description"),
            t(f"api_help.entries.{row.i18n_key}.returns"),
            title_color,
            API_HELP_COLORS["args"],
            indent=0,
            returns_label=returns_label,
            icon_path=icon_path,
            parent=group_widget,
        )
        group_layout.addWidget(head_entry)

        search_parts = [head_entry.search_text]

        if row.methods:
            # Список методов скрыт, пока не кликнули по заголовку таблицы —
            # раскрывается вместе с описанием самой таблицы (одно и то же
            # действие пользователя, поэтому просто подписываемся на toggled
            # заголовка вместо отдельного состояния).
            methods_container = QWidget(group_widget)
            methods_layout = QVBoxLayout(methods_container)
            methods_layout.setContentsMargins(0, 0, 0, 0)
            methods_layout.setSpacing(0)
            methods_container.setVisible(False)

            for method in row.methods:
                method_entry = ExpandableEntry(
                    method.title,
                    method.args,
                    t(f"api_help.entries.{method.i18n_key}.description"),
                    t(f"api_help.entries.{method.i18n_key}.returns"),
                    title_color,
                    API_HELP_COLORS["args"],
                    indent=_METHOD_INDENT,
                    returns_label=returns_label,
                    parent=methods_container,
                )
                methods_layout.addWidget(method_entry)
                search_parts.append(method_entry.search_text)

            group_layout.addWidget(methods_container)
            head_entry.toggled.connect(methods_container.setVisible)

        self._rows_layout.insertWidget(self._rows_layout.count() - 1, group_widget)
        self._groups.append((" ".join(search_parts), group_widget))

    @staticmethod
    def _color_for(row: ApiHelpRow) -> str:
        if row.entry_point:
            return API_HELP_COLORS["entry_point"]
        if row.methods:
            return API_HELP_COLORS["with_methods"]
        return API_HELP_COLORS["without_methods"]

    def _apply_filter(self, text: str) -> None:
        needle = text.strip().lower()
        for search_text, widget in self._groups:
            widget.setVisible(not needle or needle in search_text)
