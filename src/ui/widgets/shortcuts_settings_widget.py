from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.i18n import t
from src.ui.shortcuts import ShortcutManager


class ShortcutsSettingsWidget(QWidget):
    """Список действий с полями QKeySequenceEdit для настройки горячих клавиш."""

    def __init__(self, manager: ShortcutManager, parent=None):
        super().__init__(parent)
        self._manager = manager
        self.sequence_edits: dict[str, QKeySequenceEdit] = {}
        self._rows: dict[str, QWidget] = {}
        self._category_labels: dict[str, QLabel] = {}

        self.filter_edit = QLineEdit(self)
        self.filter_edit.setPlaceholderText(t("shortcuts.filter_placeholder"))
        self.filter_edit.textChanged.connect(self._apply_filter)

        self.reset_button = QPushButton(t("shortcuts.reset"), self)
        self.reset_button.clicked.connect(self._manager.reset_defaults)

        top_row = QHBoxLayout()
        top_row.addWidget(self.filter_edit, stretch=1)
        top_row.addWidget(self.reset_button)

        container = QWidget(self)
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(0, 0, 0, 0)
        container_layout.setSpacing(4)

        current_category = None
        for spec in self._manager.specs():
            if spec.category_key != current_category:
                current_category = spec.category_key
                category_label = QLabel(f"<b>{t(spec.category_key)}</b>", container)
                category_label.setObjectName("ShortcutsSettingsWidget_category")
                container_layout.addWidget(category_label)
                self._category_labels[spec.category_key] = category_label
            row = QWidget(container)
            row.setObjectName("ShortcutsSettingsWidget_row")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            label = QLabel(t(spec.label_key), row)
            label.setMinimumWidth(240)
            row_layout.addWidget(label, stretch=1)
            edit = QKeySequenceEdit(row)
            edit.setObjectName(f"ShortcutsSettingsWidget_edit_{spec.id}")
            edit.setKeySequence(self._manager.sequence(spec.id))
            edit.keySequenceChanged.connect(
                lambda sequence, action_id=spec.id: self._on_sequence_changed(action_id, sequence)
            )
            self.sequence_edits[spec.id] = edit
            self._rows[spec.id] = row
            row_layout.addWidget(edit)
            container_layout.addWidget(row)
        container_layout.addStretch(1)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setWidget(container)

        layout = QVBoxLayout(self)
        layout.addLayout(top_row)
        layout.addWidget(scroll, stretch=1)

        self._manager.changed.connect(self._refresh)

    def _on_sequence_changed(self, action_id: str, sequence: QKeySequence) -> None:
        self._manager.set_sequence(action_id, sequence)

    def _refresh(self) -> None:
        for action_id, edit in self.sequence_edits.items():
            edit.blockSignals(True)
            edit.setKeySequence(self._manager.sequence(action_id))
            edit.blockSignals(False)

    def _apply_filter(self, text: str) -> None:
        needle = text.strip().lower()
        visible_categories: set[str] = set()
        for spec in self._manager.specs():
            row = self._rows[spec.id]
            visible = (
                not needle
                or needle in t(spec.label_key).lower()
                or needle in spec.id.lower()
            )
            row.setVisible(visible)
            if visible:
                visible_categories.add(spec.category_key)
        for category_key, label in self._category_labels.items():
            label.setVisible(category_key in visible_categories)
