from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget


class TitleBarDragHandle(QWidget):
    """Растягивающийся участок тулбара, заменяющий собой заголовок окна:
    показывает текущий заголовок (см. MainWindow._update_window_title),
    перетаскивание окна и даблклик-разворот.

    Через QWindow.startSystemMove()/showMaximized()/showNormal() — а не
    через nativeEvent/WM_NCHITTEST (HTCAPTION даёт то же самое от Windows
    "бесплатно", но переопределение nativeEvent на связке PyQt6/Windows
    этого стенда стабильно роняло процесс через несколько секунд после
    запуска даже с пустым телом метода — см. MainWindow._maybe_start_edge_resize).
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("titleBarDragHandle")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)

        self.title_label = QLabel(self)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.title_label)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            window = self.window()
            handle = window.windowHandle()
            if handle is not None:
                handle.startSystemMove()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            window = self.window()
            if window.isMaximized():
                window.showNormal()
            else:
                window.showMaximized()
            return
        super().mouseDoubleClickEvent(event)
