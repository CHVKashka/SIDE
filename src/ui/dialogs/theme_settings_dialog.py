from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QApplication,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.i18n import t
from src.ui.theme import theme_manager
from src.ui.fonts import load_bundled_fonts
from src.ui.lua.lua_syntax_highlighter import LuaSyntaxHighlighter
from src.ui.theme.theme import DEFAULT_THEME, FONT_FIELDS, THEME_FIELDS, render_qss

FALLBACK_FONT_CHOICES = ("Segoe UI", "Arial", "Consolas", "Courier New", "monospace", "sans-serif")


class ThemeSettingsDialog(QDialog):
    """Настройка внешнего вида всей программы: цвет каждого элемента темы,
    шрифт интерфейса и шрифт кода, сохранение/загрузка/удаление именованных
    тем. Изменения применяются сразу же (превью), независимо от того,
    сохранены они или нет.

    Настройки подсветки синтаксиса (см. `highlighter`) — часть той же темы:
    сохраняются/загружаются/сбрасываются вместе с цветами интерфейса.
    """

    def __init__(self, app: QApplication, highlighter: LuaSyntaxHighlighter, console_dock=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("theme_settings.title"))
        self.resize(480, 600)
        self._app = app
        self._highlighter = highlighter
        self._console_dock = console_dock
        self._theme: dict[str, str] = dict(theme_manager.load_active_theme())
        self._buttons: dict[str, QPushButton] = {}
        self._font_combos: dict[str, QComboBox] = {}

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        fields_widget = QWidget(scroll)
        fields_layout = QVBoxLayout(fields_widget)

        font_choices = sorted(set(load_bundled_fonts()) | set(FALLBACK_FONT_CHOICES))
        fields_layout.addWidget(QLabel(f"<b>{t('theme_settings.fonts')}</b>", fields_widget))
        for key, label_key in FONT_FIELDS:
            row = QHBoxLayout()
            row.addWidget(QLabel(t(label_key), fields_widget))
            combo = QComboBox(fields_widget)
            combo.setEditable(True)
            combo.addItems(font_choices)
            combo.setCurrentText(self._theme.get(key, DEFAULT_THEME[key]))
            combo.currentTextChanged.connect(lambda text, k=key: self._on_font_changed(k, text))
            self._font_combos[key] = combo
            row.addWidget(combo, stretch=1)
            fields_layout.addLayout(row)

        for key, label_key in THEME_FIELDS:
            if key is None:
                header = QLabel(f"<b>{t(label_key)}</b>", fields_widget)
                fields_layout.addWidget(header)
                continue
            row = QHBoxLayout()
            row.addWidget(QLabel(t(label_key), fields_widget))
            button = QPushButton(fields_widget)
            button.clicked.connect(lambda _checked=False, k=key: self._pick_color(k))
            self._buttons[key] = button
            self._refresh_button(key)
            row.addWidget(button)
            row.addStretch()
            fields_layout.addLayout(row)

        scroll.setWidget(fields_widget)

        self.theme_combo = QComboBox(self)
        self._reload_theme_list()
        load_button = QPushButton(t("theme_settings.load"), self)
        load_button.clicked.connect(self._load_selected)
        delete_button = QPushButton(t("theme_settings.delete"), self)
        delete_button.clicked.connect(self._delete_selected)

        saved_row = QHBoxLayout()
        saved_row.addWidget(QLabel(t("theme_settings.saved_themes"), self))
        saved_row.addWidget(self.theme_combo, stretch=1)
        saved_row.addWidget(load_button)
        saved_row.addWidget(delete_button)

        self.name_edit = QLineEdit(self)
        self.name_edit.setText(theme_manager.get_active_theme_name() or "")
        self.name_edit.setPlaceholderText(t("theme_settings.name_placeholder"))
        save_button = QPushButton(t("theme_settings.save_as"), self)
        save_button.clicked.connect(self._save_as)

        save_row = QHBoxLayout()
        save_row.addWidget(self.name_edit, stretch=1)
        save_row.addWidget(save_button)

        reset_button = QPushButton(t("theme_settings.reset_default"), self)
        reset_button.clicked.connect(self._reset_default)

        close_buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        close_buttons.rejected.connect(self.close)
        close_buttons.accepted.connect(self.close)

        outer = QVBoxLayout(self)
        outer.addWidget(scroll, stretch=1)
        outer.addLayout(saved_row)
        outer.addLayout(save_row)
        outer.addWidget(reset_button)
        outer.addWidget(close_buttons)

    def _pick_color(self, key: str) -> None:
        color = QColorDialog.getColor(QColor(self._theme.get(key, DEFAULT_THEME[key])), self, t("highlight.pick_color"))
        if color.isValid():
            self._theme[key] = color.name()
            self._refresh_button(key)
            self._apply_live()

    def _refresh_button(self, key: str) -> None:
        color = QColor(self._theme.get(key, DEFAULT_THEME[key]))
        text_color = "#000000" if color.lightness() > 128 else "#ffffff"
        button = self._buttons[key]
        button.setText(color.name())
        button.setStyleSheet(f"background-color: {color.name()}; color: {text_color};")

    def _on_font_changed(self, key: str, text: str) -> None:
        self._theme[key] = text.strip() or DEFAULT_THEME[key]
        self._apply_live()

    def _refresh_font_combo(self, key: str) -> None:
        combo = self._font_combos[key]
        combo.blockSignals(True)
        combo.setCurrentText(self._theme.get(key, DEFAULT_THEME[key]))
        combo.blockSignals(False)

    def _apply_live(self) -> None:
        self._app.setStyleSheet(render_qss(self._theme))
        if self._console_dock is not None:
            error_color = self._theme.get("console_error_text", DEFAULT_THEME["console_error_text"])
            self._console_dock.set_error_color(QColor(error_color))
            pause_color = self._theme.get("console_pause_text", DEFAULT_THEME["console_pause_text"])
            self._console_dock.set_pause_color(QColor(pause_color))

    def _reload_theme_list(self) -> None:
        self.theme_combo.clear()
        self.theme_combo.addItems(theme_manager.list_themes())

    def _save_as(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, t("theme_settings.save_title"), t("theme_settings.name_required"))
            return

        theme_to_save = dict(self._theme)
        theme_to_save["highlighter"] = self._highlighter.to_theme_dict()

        theme_manager.save_theme(name, theme_to_save)
        theme_manager.set_active_theme_name(name)
        self._reload_theme_list()
        index = self.theme_combo.findText(name)
        if index >= 0:
            self.theme_combo.setCurrentIndex(index)
        QMessageBox.information(self, t("theme_settings.save_title"), t("theme_settings.saved", name=name))

    def _load_selected(self) -> None:
        name = self.theme_combo.currentText()
        if not name:
            return

        self._theme = theme_manager.try_load_theme(name)
        theme_manager.set_active_theme_name(name)
        self.name_edit.setText(name)
        for key in self._buttons:
            self._refresh_button(key)
        for key in self._font_combos:
            self._refresh_font_combo(key)
        self._apply_live()
        self._highlighter.import_state(self._theme.get("highlighter", {}))

    def _delete_selected(self) -> None:
        name = self.theme_combo.currentText()
        if not name:
            return

        answer = QMessageBox.question(self, t("theme_settings.delete_title"), t("theme_settings.delete_question", name=name))
        if answer != QMessageBox.StandardButton.Yes:
            return

        theme_manager.delete_theme(name)
        if theme_manager.get_active_theme_name() == name:
            theme_manager.set_active_theme_name(None)
        self._reload_theme_list()

    def _reset_default(self) -> None:
        self._theme = dict(DEFAULT_THEME)
        for key in self._buttons:
            self._refresh_button(key)
        for key in self._font_combos:
            self._refresh_font_combo(key)
        self._apply_live()
        theme_manager.set_active_theme_name(None)
        self.name_edit.setText("")
        self._highlighter.reset_to_defaults()
