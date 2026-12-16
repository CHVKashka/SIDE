"""Настраиваемые горячие клавиши в стиле Visual Studio Code."""

from __future__ import annotations

import json
from dataclasses import dataclass

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QKeySequence, QShortcut

from src.ui.settings import get_settings

SHORTCUTS_SETTING = "Shortcuts/bindings"


@dataclass(frozen=True)
class ShortcutSpec:
    id: str
    label_key: str
    default: str
    category_key: str


def _spec(action_id: str, default: str, category: str) -> ShortcutSpec:
    return ShortcutSpec(
        id=action_id,
        label_key="shortcuts.action." + action_id.split(".", 1)[-1].replace(".", "_"),
        default=default,
        category_key=f"shortcuts.category.{category}",
    )


SHORTCUT_SPECS: tuple[ShortcutSpec, ...] = (
    _spec("file.new_project", "Ctrl+N", "file"),
    _spec("file.open_project", "Ctrl+O", "file"),
    _spec("file.save_file", "Ctrl+S", "file"),
    _spec("file.save_project", "Ctrl+Shift+S", "file"),
    _spec("file.save_as", "Ctrl+Alt+S", "file"),
    _spec("file.add_file", "", "file"),
    _spec("file.close_tab", "Ctrl+W", "file"),
    _spec("file.next_tab", "Ctrl+Tab", "file"),
    _spec("file.prev_tab", "Ctrl+Shift+Tab", "file"),
    _spec("view.toggle_project_tree", "Ctrl+B", "view"),
    _spec("view.settings", "Ctrl+,", "view"),
    _spec("view.check_updates", "", "view"),
    _spec("view.reset_layout", "", "view"),
    _spec("run.start", "F5", "run"),
    _spec("run.stop", "Shift+F5", "run"),
    _spec("run.pause", "F6", "run"),
    _spec("editor.find", "Ctrl+F", "editor"),
    _spec("editor.find_next", "F3", "editor"),
    _spec("editor.find_prev", "Shift+F3", "editor"),
    _spec("editor.go_to_line", "Ctrl+G", "editor"),
    _spec("editor.toggle_comment", "Ctrl+/", "editor"),
    _spec("editor.move_line_up", "Alt+Up", "editor"),
    _spec("editor.move_line_down", "Alt+Down", "editor"),
    _spec("editor.duplicate_line_down", "Shift+Alt+Down", "editor"),
    _spec("editor.duplicate_line_up", "Shift+Alt+Up", "editor"),
    _spec("editor.delete_line", "Ctrl+Shift+K", "editor"),
    _spec("editor.zoom_in", "Ctrl+=", "editor"),
    _spec("editor.zoom_out", "Ctrl+-", "editor"),
    _spec("editor.zoom_reset", "Ctrl+0", "editor"),
    _spec("editor.completion", "Ctrl+Space", "editor"),
)


class ShortcutManager(QObject):
    """Хранит переопределения горячих клавиш и применяет их к QAction/QShortcut."""

    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._specs = {spec.id: spec for spec in SHORTCUT_SPECS}
        self._overrides: dict[str, str] = {}
        self._actions: dict[str, QAction] = {}
        self._shortcuts: dict[str, QShortcut] = {}
        self._load()

    def _load(self) -> None:
        raw = get_settings().value(SHORTCUTS_SETTING, "")
        if not raw:
            return
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return
        if not isinstance(parsed, dict):
            return
        self._overrides = {
            str(key): str(value)
            for key, value in parsed.items()
            if str(key) in self._specs and isinstance(value, str)
        }

    def _save(self) -> None:
        settings = get_settings()
        if self._overrides:
            settings.setValue(SHORTCUTS_SETTING, json.dumps(self._overrides, ensure_ascii=False))
        else:
            settings.remove(SHORTCUTS_SETTING)

    def specs(self) -> tuple[ShortcutSpec, ...]:
        return SHORTCUT_SPECS

    def sequence(self, action_id: str) -> QKeySequence:
        spec = self._specs.get(action_id)
        if spec is None:
            return QKeySequence()
        text = self._overrides.get(action_id, spec.default)
        return QKeySequence(text) if text else QKeySequence()

    def set_sequence(self, action_id: str, sequence: QKeySequence) -> None:
        spec = self._specs.get(action_id)
        if spec is None:
            return
        text = sequence.toString(QKeySequence.SequenceFormat.PortableText) if not sequence.isEmpty() else ""
        default_text = (
            QKeySequence(spec.default).toString(QKeySequence.SequenceFormat.PortableText)
            if spec.default
            else ""
        )
        if text == default_text:
            self._overrides.pop(action_id, None)
        else:
            self._overrides[action_id] = text
        self._save()
        self.apply()
        self.changed.emit()

    def reset_defaults(self) -> None:
        self._overrides.clear()
        self._save()
        self.apply()
        self.changed.emit()

    def reset_action(self, action_id: str) -> None:
        if action_id in self._overrides:
            self._overrides.pop(action_id, None)
            self._save()
            self.apply()
            self.changed.emit()

    def bind_action(self, action_id: str, action: QAction) -> None:
        self._actions[action_id] = action
        self._apply_one(action_id)

    def bind_shortcut(
        self,
        action_id: str,
        parent,
        callback,
        *,
        context=Qt.ShortcutContext.WidgetWithChildrenShortcut,
    ) -> QShortcut:
        shortcut = QShortcut(parent)
        shortcut.setContext(context)
        shortcut.activated.connect(callback)
        self._shortcuts[action_id] = shortcut
        self._apply_one(action_id)
        return shortcut

    def _apply_one(self, action_id: str) -> None:
        sequence = self.sequence(action_id)
        action = self._actions.get(action_id)
        if action is not None:
            action.setShortcut(sequence)
        shortcut = self._shortcuts.get(action_id)
        if shortcut is not None:
            shortcut.setKey(sequence)

    def apply(self) -> None:
        for action_id in set(self._actions) | set(self._shortcuts):
            self._apply_one(action_id)
