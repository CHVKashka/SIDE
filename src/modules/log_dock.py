from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QPlainTextEdit

from src.ui.base_dock_widget import BaseDockWidget


class LogDock(BaseDockWidget):
    """Док-окно консоли/лога приложения."""

    DEFAULT_AREA = Qt.DockWidgetArea.LeftDockWidgetArea

    def __init__(self, parent=None):
        super().__init__("Консоль", parent)

    def _setup_ui(self) -> None:
        self.log_view = QPlainTextEdit(self.content)
        self.log_view.setObjectName("LogDock_console")
        self.log_view.setReadOnly(True)
        self.content_layout.addWidget(self.log_view)

    def append_message(self, message: str) -> None:
        self.log_view.appendPlainText(message)
