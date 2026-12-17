"""Окно настроек: вкладки, язык, кнопки и вкладка горячих клавиш."""

from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import QApplication

from src.i18n import t
from src.ui.dialogs.settings_dialog import SettingsDialog


def make_dialog(main_window):
    return SettingsDialog(
        QApplication.instance(),
        main_window.editor_dock.highlighter,
        main_window.console_dock,
        main_window.shortcut_manager,
    )


def test_tabs_and_widgets_exist(main_window):
    dialog = make_dialog(main_window)
    assert dialog.tabs.count() == 4
    assert dialog.tabs.tabText(0) == t("settings.tab.general")
    assert dialog.tabs.tabText(1) == t("settings.tab.appearance")
    assert dialog.tabs.tabText(2) == t("settings.tab.highlight")
    assert dialog.tabs.tabText(3) == t("settings.tab.shortcuts")
    assert dialog.language_combo is not None
    assert dialog.theme_widget is not None
    assert dialog.highlight_widget is not None
    assert dialog.shortcuts_widget is not None
    assert dialog.check_updates_button is not None
    assert dialog.show_changelog_button is not None


def test_language_combo_emits_selected_code(main_window):
    dialog = make_dialog(main_window)
    emitted = []
    dialog.languageChanged.connect(emitted.append)
    index = dialog.language_combo.findData("en")
    assert index >= 0
    dialog.language_combo.setCurrentIndex(index)
    assert emitted == ["en"]


def test_buttons_emit_requests(main_window):
    dialog = make_dialog(main_window)
    updates = []
    changelog = []
    dialog.checkUpdatesRequested.connect(lambda: updates.append(True))
    dialog.showChangelogRequested.connect(lambda: changelog.append(True))
    dialog.check_updates_button.click()
    dialog.show_changelog_button.click()
    assert updates == [True]
    assert changelog == [True]


def test_shortcuts_widget_edits_manager(main_window):
    dialog = make_dialog(main_window)
    manager = main_window.shortcut_manager
    edit = dialog.shortcuts_widget.sequence_edits["file.save_file"]
    edit.setKeySequence(QKeySequence("Ctrl+Alt+S"))
    assert manager.sequence("file.save_file").toString() == QKeySequence("Ctrl+Alt+S").toString()
    dialog.shortcuts_widget.reset_button.click()
    assert manager.sequence("file.save_file").toString() == QKeySequence("Ctrl+S").toString()
    assert edit.keySequence().toString() == QKeySequence("Ctrl+S").toString()


def test_shortcuts_widget_filter_hides_rows(main_window):
    dialog = make_dialog(main_window)
    widget = dialog.shortcuts_widget
    widget.filter_edit.setText("save_file")
    assert not widget._rows["file.save_file"].isHidden()
    assert widget._rows["file.open_project"].isHidden()
    widget.filter_edit.setText("")
    assert not widget._rows["file.open_project"].isHidden()


def test_reset_button_uses_plain_default_wording(main_window):
    """Кнопка сброса горячих клавиш больше не упоминает VS Code."""
    dialog = make_dialog(main_window)
    assert dialog.shortcuts_widget.reset_button.text() == "Сбросить по умолчанию"


def test_reset_label_in_both_languages():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    ru = json.loads((root / "locales" / "ru.json").read_text(encoding="utf-8"))
    en = json.loads((root / "locales" / "en.json").read_text(encoding="utf-8"))
    assert ru["shortcuts.reset"] == "Сбросить по умолчанию"
    assert en["shortcuts.reset"] == "Reset to defaults"
    assert "VS Code" not in ru["shortcuts.reset"] and "VS Code" not in en["shortcuts.reset"]
