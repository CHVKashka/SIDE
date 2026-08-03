from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QPlainTextEdit

from src.ui.base_dock_widget import BaseDockWidget


class InputDock(BaseDockWidget):
    """Док-окно входных данных."""

    DEFAULT_AREA = Qt.DockWidgetArea.BottomDockWidgetArea

    def __init__(self, parent=None):
        super().__init__("Ввод", parent)

    def _setup_ui(self) -> None:
        self.input_view = QPlainTextEdit(self.content)
        self.input_view.setObjectName("InputDock_input")
        self.input_view.setPlaceholderText("Входные данные...")
        self.content_layout.addWidget(self.input_view)
