"""Настраиваемые горячие клавиши: значения по умолчанию, сохранение, привязка."""

from PyQt6.QtGui import QAction, QKeySequence, QShortcut
from PyQt6.QtWidgets import QWidget

from src.ui.settings import get_settings
from src.ui.shortcuts import SHORTCUTS_SETTING, SHORTCUT_SPECS, ShortcutManager


def test_defaults_are_vscode_like(qapp):
    manager = ShortcutManager()
    assert manager.sequence("file.save_file").toString() == QKeySequence("Ctrl+S").toString()
    assert manager.sequence("file.new_project").toString() == QKeySequence("Ctrl+N").toString()
    assert manager.sequence("editor.find").toString() == QKeySequence("Ctrl+F").toString()
    assert manager.sequence("editor.toggle_comment").toString() == QKeySequence("Ctrl+/").toString()
    assert manager.sequence("editor.duplicate_line_down").toString() == QKeySequence("Shift+Alt+Down").toString()
    assert manager.sequence("editor.delete_line").toString() == QKeySequence("Ctrl+Shift+K").toString()
    assert manager.sequence("run.start").toString() == QKeySequence("F5").toString()
    assert manager.sequence("file.add_file").isEmpty()


def test_specs_have_unique_ids_and_known_categories(qapp):
    ids = [spec.id for spec in SHORTCUT_SPECS]
    assert len(ids) == len(set(ids))
    assert {spec.category_key for spec in SHORTCUT_SPECS} == {
        "shortcuts.category.file",
        "shortcuts.category.view",
        "shortcuts.category.run",
        "shortcuts.category.editor",
    }

def test_all_spec_labels_exist_in_locales(qapp):
    from src.i18n import t

    for spec in SHORTCUT_SPECS:
        assert t(spec.label_key) != spec.label_key
        assert t(spec.category_key) != spec.category_key


def test_override_is_saved_and_loaded(qapp):
    manager = ShortcutManager()
    manager.set_sequence("file.save_file", QKeySequence("Ctrl+Alt+S"))
    assert manager.sequence("file.save_file").toString() == QKeySequence("Ctrl+Alt+S").toString()
    raw = get_settings().value(SHORTCUTS_SETTING, "")
    assert "file.save_file" in raw
    reloaded = ShortcutManager()
    assert reloaded.sequence("file.save_file").toString() == QKeySequence("Ctrl+Alt+S").toString()


def test_reset_defaults_clears_overrides(qapp):
    manager = ShortcutManager()
    manager.set_sequence("file.save_file", QKeySequence("Ctrl+Alt+S"))
    manager.reset_defaults()
    assert manager.sequence("file.save_file").toString() == QKeySequence("Ctrl+S").toString()
    assert get_settings().value(SHORTCUTS_SETTING, "") == ""


def test_setting_canonical_default_does_not_store_override(qapp):
    manager = ShortcutManager()
    manager.set_sequence("editor.duplicate_line_down", QKeySequence("Shift+Alt+Down"))
    assert get_settings().value(SHORTCUTS_SETTING, "") == ""


def test_bind_action_applies_and_updates(qapp):
    manager = ShortcutManager()
    action = QAction("save")
    manager.bind_action("file.save_file", action)
    assert action.shortcut().toString() == QKeySequence("Ctrl+S").toString()
    manager.set_sequence("file.save_file", QKeySequence("Ctrl+Alt+S"))
    assert action.shortcut().toString() == QKeySequence("Ctrl+Alt+S").toString()
    manager.set_sequence("file.save_file", QKeySequence())
    assert action.shortcut().isEmpty()


def test_bind_shortcut_applies_and_updates(qapp):
    manager = ShortcutManager()
    parent = QWidget()
    calls = []
    shortcut = manager.bind_shortcut("editor.find", parent, lambda: calls.append(True))
    assert isinstance(shortcut, QShortcut)
    assert shortcut.key().toString() == QKeySequence("Ctrl+F").toString()
    shortcut.activated.emit()
    assert calls == [True]
    manager.set_sequence("editor.find", QKeySequence("Ctrl+Shift+F"))
    assert shortcut.key().toString() == QKeySequence("Ctrl+Shift+F").toString()
    manager.set_sequence("editor.find", QKeySequence())
    assert shortcut.key().isEmpty()


def test_reset_action_only_resets_one(qapp):
    manager = ShortcutManager()
    manager.set_sequence("file.save_file", QKeySequence("Ctrl+Alt+S"))
    manager.set_sequence("file.open_project", QKeySequence("Ctrl+Alt+O"))
    manager.reset_action("file.save_file")
    assert manager.sequence("file.save_file").toString() == QKeySequence("Ctrl+S").toString()
    assert manager.sequence("file.open_project").toString() == QKeySequence("Ctrl+Alt+O").toString()
