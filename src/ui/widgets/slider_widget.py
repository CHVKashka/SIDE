from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, Qt, pyqtSignal
from PyQt6.QtWidgets import QPushButton, QSizePolicy, QVBoxLayout, QWidget


class SliderWidget(QWidget):
    """Контейнер «постоянный контент сверху + выезжающая снизу панель».

    Основной виджет (`set_main_widget`, например превью экрана монитора)
    занимает всё доступное место дока и не сжимается ради панели. Панель
    (`set_panel_widget`, например настройки) по умолчанию свёрнута в
    нулевую высоту — не отнимает место у контента, пока пользователь не
    откроет её кликом по ручке между контентом и панелью. Открытие/закрытие
    анимировано (`QPropertyAnimation` по `maximumHeight` панели), ручка сама
    меняет стрелку/подпись по текущему состоянию.
    """

    toggled = pyqtSignal(bool)

    ANIMATION_MS = 180
    COLLAPSED_ARROW = "▾"  # ▾
    EXPANDED_ARROW = "▴"  # ▴

    def __init__(self, handle_label: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._handle_label = handle_label
        self._panel_widget: QWidget | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self._main_layout = QVBoxLayout()
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self._main_layout, 1)

        self._handle = QPushButton(self._handle_text(False), self)
        self._handle.setCheckable(True)
        self._handle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._handle.toggled.connect(self._on_toggled)
        layout.addWidget(self._handle)

        # Высота панели ограничена maximumHeight (0 в свёрнутом состоянии) —
        # содержимое не удаляется и не пересоздаётся при сворачивании,
        # просто перестаёт занимать место в layout.
        self._panel_container = QWidget(self)
        self._panel_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._panel_container.setMaximumHeight(0)
        self._panel_layout = QVBoxLayout(self._panel_container)
        self._panel_layout.setContentsMargins(0, 4, 0, 0)
        layout.addWidget(self._panel_container)

        self._animation = QPropertyAnimation(self._panel_container, b"maximumHeight", self)
        self._animation.setDuration(self.ANIMATION_MS)
        self._animation.setEasingCurve(QEasingCurve.Type.InOutCubic)

    def set_main_widget(self, widget: QWidget) -> None:
        self._main_layout.addWidget(widget)

    def set_panel_widget(self, widget: QWidget) -> None:
        self._panel_layout.addWidget(widget)
        self._panel_widget = widget

    def is_expanded(self) -> bool:
        return self._handle.isChecked()

    def set_expanded(self, expanded: bool) -> None:
        self._handle.setChecked(expanded)

    def _handle_text(self, expanded: bool) -> str:
        arrow = self.EXPANDED_ARROW if expanded else self.COLLAPSED_ARROW
        return f"{arrow} {self._handle_label}"

    def _on_toggled(self, checked: bool) -> None:
        self._handle.setText(self._handle_text(checked))
        target_height = 0
        if checked and self._panel_widget is not None:
            target_height = self._panel_widget.sizeHint().height()

        self._animation.stop()
        self._animation.setStartValue(self._panel_container.maximumHeight())
        self._animation.setEndValue(target_height)
        self._animation.start()
        self.toggled.emit(checked)
