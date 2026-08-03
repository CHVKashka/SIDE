from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QPlainTextEdit

from src.ui.base_dock_widget import BaseDockWidget


class OutputDock(BaseDockWidget):
    """Док-окно выходных данных."""

    DEFAULT_AREA = Qt.DockWidgetArea.BottomDockWidgetArea

    def __init__(self, parent=None):
        super().__init__("Вывод", parent)

    def _setup_ui(self) -> None:
        self.output_view = QPlainTextEdit(self.content)
        self.output_view.setObjectName("OutputDock_output")
        self.output_view.setReadOnly(True)
        self.output_view.setPlaceholderText("Выходные данные...")
        self.content_layout.addWidget(self.output_view)
