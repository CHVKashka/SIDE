from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDockWidget, QVBoxLayout, QWidget

from src.ui.settings import get_settings


class BaseDockWidget(QDockWidget):
    """Базовый класс для всех док-окон приложения.

    Наследники должны переопределить `_setup_ui`, чтобы наполнить
    `self.content` своим функционалом. Каждый док хранит свои настройки
    независимо от остальных (секция по `objectName()` в config/settings.ini).
    """

    DEFAULT_AREA = Qt.DockWidgetArea.LeftDockWidgetArea

    def __init__(self, title: str, parent: QWidget | None = None):
        super().__init__(title, parent)

        self.setObjectName(self.__class__.__name__)
        self.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
            | QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        self.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)

        self.settings = get_settings()

        self.content = QWidget(self)
        self.content.setMinimumSize(0, 0)
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(4, 4, 4, 4)
        self.setWidget(self.content)

        self._setup_ui()

    def _setup_ui(self) -> None:
        """Точка расширения для наследников: наполнение содержимого дока."""
        raise NotImplementedError
