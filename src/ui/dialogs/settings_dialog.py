from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.i18n import available_languages, get_language, t
from src.ui.dialogs.highlight_settings_dialog import HighlightSettingsWidget
from src.ui.dialogs.theme_settings_dialog import ThemeSettingsWidget
from src.ui.shortcuts import ShortcutManager
from src.ui.widgets.shortcuts_settings_widget import ShortcutsSettingsWidget


class SettingsDialog(QDialog):
    """Отдельное окно настроек: язык, внешний вид, подсветка и горячие клавиши."""

    languageChanged = pyqtSignal(str)
    checkUpdatesRequested = pyqtSignal()
    showChangelogRequested = pyqtSignal()

    def __init__(
        self,
        app: QApplication,
        highlighter,
        console_dock,
        shortcut_manager: ShortcutManager,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(t("settings.title"))
        self.resize(760, 640)

        self.tabs = QTabWidget(self)

        general_tab = QWidget(self)
        general_layout = QVBoxLayout(general_tab)
        language_row = QHBoxLayout()
        language_row.addWidget(QLabel(t("settings.language_label"), general_tab))
        self.language_combo = QComboBox(general_tab)
        for language in available_languages():
            self.language_combo.addItem(language["name"], language["code"])
        current_code = get_language()
        current_index = self.language_combo.findData(current_code)
        if current_index >= 0:
            self.language_combo.setCurrentIndex(current_index)
        self.language_combo.currentIndexChanged.connect(self._on_language_changed)
        language_row.addWidget(self.language_combo, stretch=1)
        general_layout.addLayout(language_row)

        self.check_updates_button = QPushButton(t("settings.check_updates"), general_tab)
        self.check_updates_button.clicked.connect(self.checkUpdatesRequested.emit)
        general_layout.addWidget(self.check_updates_button)
        self.show_changelog_button = QPushButton(t("settings.show_changelog"), general_tab)
        self.show_changelog_button.clicked.connect(self.showChangelogRequested.emit)
        general_layout.addWidget(self.show_changelog_button)
        general_layout.addStretch(1)

        appearance_tab = QWidget(self)
        appearance_layout = QVBoxLayout(appearance_tab)
        self.theme_widget = ThemeSettingsWidget(app, highlighter, console_dock, appearance_tab)
        appearance_layout.addWidget(self.theme_widget)

        highlight_tab = QWidget(self)
        highlight_layout = QVBoxLayout(highlight_tab)
        self.highlight_widget = HighlightSettingsWidget(highlighter, highlight_tab)
        highlight_layout.addWidget(self.highlight_widget)

        shortcuts_tab = QWidget(self)
        shortcuts_layout = QVBoxLayout(shortcuts_tab)
        self.shortcuts_widget = ShortcutsSettingsWidget(shortcut_manager, shortcuts_tab)
        shortcuts_layout.addWidget(self.shortcuts_widget)

        self.tabs.addTab(general_tab, t("settings.tab.general"))
        self.tabs.addTab(appearance_tab, t("settings.tab.appearance"))
        self.tabs.addTab(highlight_tab, t("settings.tab.highlight"))
        self.tabs.addTab(shortcuts_tab, t("settings.tab.shortcuts"))

        close_buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        close_buttons.button(QDialogButtonBox.StandardButton.Close).setText(t("settings.close"))
        close_buttons.rejected.connect(self.close)
        close_buttons.accepted.connect(self.close)

        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs, stretch=1)
        layout.addWidget(close_buttons)

    def _on_language_changed(self, index: int) -> None:
        code = self.language_combo.itemData(index)
        if code:
            self.languageChanged.emit(str(code))
