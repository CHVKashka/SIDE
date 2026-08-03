from PyQt6.QtCore import Qt

from src.ui.base_dock_widget import BaseDockWidget
from src.ui.screen_widget import ScreenWidget


class MonitorDock(BaseDockWidget):
    """Док-окно монитора — превью экрана Stormworks-микроконтроллера (`screen.*`)."""

    DEFAULT_AREA = Qt.DockWidgetArea.RightDockWidgetArea

    def __init__(self, parent=None):
        super().__init__("Монитор", parent)

    def _setup_ui(self) -> None:
        self.screen_widget = ScreenWidget(self.content)
        self.content_layout.addWidget(self.screen_widget)
