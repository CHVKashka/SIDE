from PyQt6.QtWidgets import (
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.ui.add_highlight_group_dialog import AddHighlightGroupDialog
from src.ui.edit_pattern_group_dialog import EditPatternGroupDialog
from src.ui.lua_syntax_highlighter import LuaSyntaxHighlighter


class HighlightSettingsDialog(QDialog):
    """Настройка групп подсветки синтаксиса: цвет для всех групп, список
    слов/символов для словарных групп (встроенных и пользовательских),
    удаление — только для пользовательских, и сброс к заводским настройкам.
    """

    def __init__(self, highlighter: LuaSyntaxHighlighter, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Настройки подсветки синтаксиса")
        self._highlighter = highlighter
        self._color_buttons: dict[str, QPushButton] = {}
        self._rows: dict[str, QWidget] = {}

        self._rows_layout = QVBoxLayout()
        for key, label in self._highlighter.all_categories():
            self._add_row(key, label)

        add_group_button = QPushButton("Добавить группу…", self)
        add_group_button.clicked.connect(self._add_group)

        reset_button = QPushButton("Сбросить к заводским настройкам…", self)
        reset_button.clicked.connect(self._reset_defaults)

        actions_layout = QHBoxLayout()
        actions_layout.addWidget(add_group_button)
        actions_layout.addWidget(reset_button)

        close_buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        close_buttons.rejected.connect(self.close)
        close_buttons.accepted.connect(self.close)

        outer_layout = QVBoxLayout(self)
        outer_layout.addLayout(self._rows_layout)
        outer_layout.addLayout(actions_layout)
        outer_layout.addWidget(close_buttons)

    def _add_row(self, key: str, label: str) -> None:
        row = QWidget(self)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)

        label_widget = QLabel(label, row)
        label_widget.setMinimumWidth(160)
        row_layout.addWidget(label_widget)

        color_button = QPushButton(row)
        color_button.clicked.connect(lambda _checked=False, k=key: self._pick_color(k))
        self._color_buttons[key] = color_button
        self._refresh_color_button(key)
        row_layout.addWidget(color_button)

        if self._highlighter.is_word_group(key) or self._highlighter.is_pattern_group(key):
            edit_button = QPushButton("Изменить…", row)
            edit_button.clicked.connect(lambda _checked=False, k=key: self._edit_group(k))
            row_layout.addWidget(edit_button)

        if self._highlighter.is_removable(key):
            delete_button = QPushButton("Удалить", row)
            delete_button.clicked.connect(lambda _checked=False, k=key: self._delete_group(k))
            row_layout.addWidget(delete_button)

        row_layout.addStretch()
        self._rows_layout.addWidget(row)
        self._rows[key] = row

    def _remove_row(self, key: str) -> None:
        row = self._rows.pop(key)
        self._rows_layout.removeWidget(row)
        row.setParent(None)
        row.deleteLater()
        self._color_buttons.pop(key, None)

    def _pick_color(self, key: str) -> None:
        color = QColorDialog.getColor(self._highlighter.color_for(key), self, "Выберите цвет")
        if color.isValid():
            self._highlighter.set_color(key, color)
            self._refresh_color_button(key)

    def _refresh_color_button(self, key: str) -> None:
        color = self._highlighter.color_for(key)
        text_color = "#000000" if color.lightness() > 128 else "#ffffff"
        button = self._color_buttons[key]
        button.setText(color.name())
        button.setStyleSheet(f"background-color: {color.name()}; color: {text_color};")

    def _add_group(self) -> None:
        dialog = AddHighlightGroupDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        key = self._highlighter.add_custom_group(dialog.group_name(), dialog.keywords(), dialog.color())
        self._add_row(key, self._highlighter.label_for(key))

    def _edit_group(self, key: str) -> None:
        if self._highlighter.is_pattern_group(key):
            self._edit_pattern_group(key)
        else:
            self._edit_word_group(key)

    def _edit_word_group(self, key: str) -> None:
        removable = self._highlighter.is_removable(key)
        dialog = AddHighlightGroupDialog(
            self,
            title="Изменить группу подсветки" if removable else f"Слова группы «{self._highlighter.label_for(key)}»",
            name=self._highlighter.label_for(key),
            keywords=self._highlighter.words_for(key),
            color=self._highlighter.color_for(key),
            name_editable=removable,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        if removable:
            self._highlighter.update_custom_group(key, dialog.group_name(), dialog.keywords(), dialog.color())
        else:
            self._highlighter.update_builtin_words(key, dialog.keywords(), dialog.color())

        self._remove_row(key)
        self._add_row(key, self._highlighter.label_for(key))

    def _edit_pattern_group(self, key: str) -> None:
        dialog = EditPatternGroupDialog(
            self,
            title=f"Регулярное выражение группы «{self._highlighter.label_for(key)}»",
            pattern=self._highlighter.pattern_for(key),
            color=self._highlighter.color_for(key),
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        try:
            self._highlighter.update_pattern_group(key, dialog.pattern(), dialog.color())
        except ValueError as error:
            QMessageBox.warning(self, "Регулярное выражение", str(error))
            return

        self._refresh_color_button(key)

    def _delete_group(self, key: str) -> None:
        answer = QMessageBox.question(
            self,
            "Удалить группу подсветки",
            f"Удалить группу «{self._highlighter.label_for(key)}»?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._highlighter.remove_custom_group(key)
        self._remove_row(key)

    def _reset_defaults(self) -> None:
        answer = QMessageBox.question(
            self,
            "Сброс настроек подсветки",
            "Сбросить все группы к заводским настройкам? Все пользовательские группы будут удалены.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._highlighter.reset_to_defaults()
        for key in list(self._rows):
            self._remove_row(key)
        for key, label in self._highlighter.all_categories():
            self._add_row(key, label)
