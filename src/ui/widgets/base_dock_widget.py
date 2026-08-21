from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QDockWidget,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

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

        # Доки должны ужиматься до компактного размера, чтобы в оконном режиме
        # можно было сузить панели и само окно. По умолчанию ширина доков
        # ограничена суммой sizeHint всех кнопок/полей строки (например, у
        # «Ввод»/«Вывод» минимум ~475–550px, из-за чего окно не сужается уже
        # ~1098px). Политика Ignored разрешает виджетам ужиматься до заданного
        # минимума; при свободном месте они по-прежнему получают sizeHint.
        self.allow_compact()

    def _setup_ui(self) -> None:
        """Точка расширения для наследников: наполнение содержимого дока."""
        raise NotImplementedError

    def allow_compact(
        self,
        button_floor: int = 70,
        field_floor: int = 80,
        dropdown_floor: int = 90,
        label_floor: int = 24,
        content_min_height: int = 40,
        root: QWidget | None = None,
    ) -> None:
        """Разрешает док-окну сжиматься до узкой полосы без поломки интерфейса.

        Затрагивает только прямых потомков `root` (строки тулбаров, вкладки,
        скроллы) — внутренности скролл-областей (карточки ввода и т.п.) не трогаются.
        По умолчанию `root` — `self.content`; наследники с вложенными контейнерами
        (например, панель `SliderWidget`, чьи виджеты — не прямые потомки `content`)
        могут вызвать метод повторно с `root=` этого контейнера, чтобы применить
        те же правила и к его содержимому.

        Виджетам задаётся нижняя граница ширины (`*_floor`) и политика `Preferred`:
        в обычном размере они сохраняют sizeHint, а при сужении дока ужимаются до
        границы. Жёстко зафиксированные размеры (min == max) не трогаются, а уже
        заданные минимумы только увеличиваются. Вкладыши/скроллы получают нижнюю
        границу высоты, чтобы док не схлопывался по вертикали.
        """
        self.setMinimumSize(0, 0)
        self.content.setMinimumSize(0, 0)

        target = root if root is not None else self.content
        for widget in target.findChildren(QWidget):
            if widget.parent() is not target:
                continue
            if widget.minimumWidth() >= widget.maximumWidth():
                # Жёстко зафиксированная ширина (setFixedWidth и т.п.) — не трогаем.
                pass
            elif isinstance(widget, QToolButton):
                if widget.menu() is not None:
                    widget.setMinimumWidth(max(widget.minimumWidth(), dropdown_floor))
                else:
                    widget.setMinimumWidth(max(widget.minimumWidth(), button_floor))
                widget.setSizePolicy(QSizePolicy.Policy.Preferred, widget.sizePolicy().verticalPolicy())
            elif isinstance(widget, QPushButton):
                widget.setMinimumWidth(max(widget.minimumWidth(), button_floor))
                widget.setSizePolicy(QSizePolicy.Policy.Preferred, widget.sizePolicy().verticalPolicy())
            elif isinstance(widget, (QComboBox, QAbstractSpinBox)):
                widget.setMinimumWidth(max(widget.minimumWidth(), field_floor))
                widget.setSizePolicy(QSizePolicy.Policy.Preferred, widget.sizePolicy().verticalPolicy())
            elif isinstance(widget, QLabel):
                widget.setMinimumWidth(max(widget.minimumWidth(), label_floor))
                widget.setSizePolicy(QSizePolicy.Policy.Preferred, widget.sizePolicy().verticalPolicy())

            if isinstance(widget, (QScrollArea, QTabWidget)):
                widget.setMinimumHeight(max(widget.minimumHeight(), content_min_height))
