from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel

from src.ui.base_dock_widget import BaseDockWidget


class MonitorDock(BaseDockWidget):
    """Заглушка док-окна мониторинга (будет наполнено функционалом позже)."""

    DEFAULT_AREA = Qt.DockWidgetArea.RightDockWidgetArea

    def __init__(self, parent=None):
        super().__init__("Монитор", parent)

    def _setup_ui(self) -> None:
        label = QLabel("Монитор (заглушка)", self.content)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.content_layout.addWidget(label)
