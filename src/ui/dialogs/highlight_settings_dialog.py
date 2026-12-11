from PyQt6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.i18n import t
from src.ui.theme import theme_manager
from src.ui.dialogs.add_highlight_group_dialog import AddHighlightGroupDialog
from src.ui.dialogs.edit_pattern_group_dialog import EditPatternGroupDialog
from src.ui.lua.lua_syntax_highlighter import LuaSyntaxHighlighter, translate_group_label

# Имя, предлагаемое для сохранения, если пользователь ещё ни разу не
# сохранял именованную тему (поле выбора темы пустое/без вариантов).
CURRENT_THEME_FALLBACK_NAME = "highlight.current_theme_fallback"


class HighlightSettingsDialog(QDialog):
    """Настройка групп подсветки синтаксиса. Все группы равноправны —
    словарные, заданные регулярным выражением и "параметры функций" можно
    менять и удалять; "Сбросить к заводским настройкам" возвращает
    стартовый набор (тоже полностью редактируемый). Сохраняется в тему,
    выбранную пользователем из выпадающего списка (можно ввести и новое имя).
    """

    def __init__(self, highlighter: LuaSyntaxHighlighter, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("highlight.settings_title"))
        self._highlighter = highlighter
        self._color_buttons: dict[str, QPushButton] = {}
        self._rows: dict[str, QWidget] = {}

        self._rows_layout = QVBoxLayout()
        for key, label in self._highlighter.all_categories():
            self._add_row(key, label)

        add_group_button = QPushButton(t("highlight.add_group"), self)
        add_group_button.clicked.connect(self._add_group)

        reset_button = QPushButton(t("highlight.reset_defaults"), self)
        reset_button.clicked.connect(self._reset_defaults)

        actions_layout = QHBoxLayout()
        actions_layout.addWidget(add_group_button)
        actions_layout.addWidget(reset_button)

        self.theme_combo = QComboBox(self)
        self.theme_combo.setEditable(True)
        self._reload_theme_combo()

        save_theme_button = QPushButton(t("highlight.save_to_theme"), self)
        save_theme_button.clicked.connect(self._save_to_theme)

        save_row = QHBoxLayout()
        save_row.addWidget(QLabel(t("highlight.theme_label"), self))
        save_row.addWidget(self.theme_combo, stretch=1)
        save_row.addWidget(save_theme_button)

        close_buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        close_buttons.rejected.connect(self.close)
        close_buttons.accepted.connect(self.close)

        outer_layout = QVBoxLayout(self)
        outer_layout.addLayout(self._rows_layout)
        outer_layout.addLayout(actions_layout)
        outer_layout.addLayout(save_row)
        outer_layout.addWidget(close_buttons)

    def _add_row(self, key: str, label: str) -> None:
        row = QWidget(self)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)

        label_widget = QLabel(translate_group_label(label), row)
        label_widget.setMinimumWidth(160)
        row_layout.addWidget(label_widget)

        color_button = QPushButton(row)
        color_button.clicked.connect(lambda _checked=False, k=key: self._pick_color(k))
        self._color_buttons[key] = color_button
        self._refresh_color_button(key)
        row_layout.addWidget(color_button)

        # У групп "параметры функций" нет списка слов/паттерна для правки —
        # только цвет (уже есть кнопка выше) и удаление.
        if self._highlighter.is_word_group(key) or self._highlighter.is_pattern_group(key):
            edit_button = QPushButton(t("highlight.edit"), row)
            edit_button.clicked.connect(lambda _checked=False, k=key: self._edit_group(k))
            row_layout.addWidget(edit_button)

        delete_button = QPushButton(t("highlight.delete"), row)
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
        color = QColorDialog.getColor(self._highlighter.color_for(key), self, t("highlight.pick_color"))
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
        dialog = AddHighlightGroupDialog(self, title=t("highlight.add_group_title"))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        key = self._highlighter.add_word_group(dialog.group_name(), dialog.keywords(), dialog.color())
        self._add_row(key, self._highlighter.label_for(key))

    def _edit_group(self, key: str) -> None:
        if self._highlighter.is_pattern_group(key):
            self._edit_pattern_group(key)
        else:
            self._edit_word_group(key)

    def _edit_word_group(self, key: str) -> None:
        dialog = AddHighlightGroupDialog(
            self,
            title=t("highlight.edit_group_title"),
            name=translate_group_label(self._highlighter.label_for(key)),
            keywords=self._highlighter.words_for(key),
            color=self._highlighter.color_for(key),
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        new_key = self._highlighter.update_word_group(key, dialog.group_name(), dialog.keywords(), dialog.color())
        self._remove_row(key)
        self._add_row(new_key, self._highlighter.label_for(new_key))

    def _edit_pattern_group(self, key: str) -> None:
        dialog = EditPatternGroupDialog(
            self,
            title=t("highlight.edit_group_title"),
            name=translate_group_label(self._highlighter.label_for(key)),
            pattern=self._highlighter.pattern_for(key),
            color=self._highlighter.color_for(key),
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        try:
            new_key = self._highlighter.update_pattern_group(
                key, dialog.group_name(), dialog.pattern(), dialog.color()
            )
        except ValueError as error:
            QMessageBox.warning(self, t("highlight.regex_error_title"), str(error))
            return

        self._remove_row(key)
        self._add_row(new_key, self._highlighter.label_for(new_key))

    def _delete_group(self, key: str) -> None:
        answer = QMessageBox.question(
            self,
            t("highlight.delete_group_title"),
            t("highlight.delete_group_question", name=translate_group_label(self._highlighter.label_for(key))),
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._highlighter.remove_group(key)
        self._remove_row(key)

    def _reset_defaults(self) -> None:
        answer = QMessageBox.question(
            self,
            t("highlight.reset_title"),
            t("highlight.reset_question"),
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._highlighter.reset_to_defaults()
        for key in list(self._rows):
            self._remove_row(key)
        for key, label in self._highlighter.all_categories():
            self._add_row(key, label)

    def _reload_theme_combo(self) -> None:
        self.theme_combo.clear()
        themes = theme_manager.list_themes()
        self.theme_combo.addItems(themes)
        active = theme_manager.get_active_theme_name()
        if active and active in themes:
            self.theme_combo.setCurrentText(active)
        elif not themes:
            self.theme_combo.setCurrentText(t(CURRENT_THEME_FALLBACK_NAME))

    def _save_to_theme(self) -> None:
        """Сохраняет текущие настройки подсветки в тему, выбранную в выпадающем
        списке (можно выбрать существующую или ввести название новой)."""
        name = self.theme_combo.currentText().strip() or t(CURRENT_THEME_FALLBACK_NAME)

        theme = theme_manager.try_load_theme(name) if name in theme_manager.list_themes() else theme_manager.load_active_theme()
        theme["highlighter"] = self._highlighter.to_theme_dict()
        theme_manager.save_theme(name, theme)
        theme_manager.set_active_theme_name(name)
        self._reload_theme_combo()
        QMessageBox.information(self, t("highlight.save_to_theme"), t("highlight.saved_to_theme", name=name))
