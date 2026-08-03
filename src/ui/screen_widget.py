from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import QWidget

BORDER_COLOR = QColor("red")


class ScreenWidget(QWidget):
    """Отрисовывает команды `screen.draw*` из engine.stormworks_api.ScreenAPI —
    симуляция экрана Stormworks-микроконтроллера (аналог превью в Pony IDE).

    Границы экрана всегда обведены красной рамкой. Масштаб настраивается
    поверх автоподгонки под размер дока — колесом с `Ctrl` (как в редакторе
    кода) или кнопками `MonitorDock`; `zoomChanged` уведомляет о новом
    значении (в процентах), чтобы внешний UI мог отразить его независимо
    от того, что вызвало изменение.
    """

    MIN_ZOOM = 0.25
    MAX_ZOOM = 8.0
    ZOOM_STEP = 0.25

    zoomChanged = pyqtSignal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._commands: list[tuple] = []
        self._screen_size = (96, 96)
        self._zoom = 1.0
        self.setMinimumSize(96, 96)
        self.setFocusPolicy(Qt.FocusPolicy.WheelFocus)

    def update_screen(self, commands: list[tuple], width: int, height: int) -> None:
        self._commands = commands
        self._screen_size = (width, height)
        self.update()

    # ---- зум ----
    def zoom_in(self) -> None:
        self._set_zoom(self._zoom + self.ZOOM_STEP)

    def zoom_out(self) -> None:
        self._set_zoom(self._zoom - self.ZOOM_STEP)

    def reset_zoom(self) -> None:
        self._set_zoom(1.0)

    def zoom_percent(self) -> int:
        return round(self._zoom * 100)

    def _set_zoom(self, value: float) -> None:
        self._zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, value))
        self.zoomChanged.emit(self.zoom_percent())
        self.update()

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_in() if event.angleDelta().y() > 0 else self.zoom_out()
            event.accept()
            return
        super().wheelEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#000000"))

        screen_w, screen_h = self._screen_size
        if screen_w <= 0 or screen_h <= 0:
            return

        base_scale = min(self.width() / screen_w, self.height() / screen_h)
        scale = base_scale * self._zoom
        offset_x = (self.width() - screen_w * scale) / 2
        offset_y = (self.height() - screen_h * scale) / 2
        painter.translate(offset_x, offset_y)
        painter.scale(scale, scale)
        painter.setClipRect(QRectF(0, 0, screen_w, screen_h))

        for command in self._commands:
            self._draw_command(painter, command)

        # Граница текущего разрешения экрана — всегда поверх содержимого,
        # толщина пера скорректирована на масштаб, чтобы оставаться тонкой линией.
        painter.setClipping(False)
        border_pen = QPen(BORDER_COLOR)
        border_pen.setWidthF(max(1.0, 1.5 / scale))
        painter.setPen(border_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(0, 0, screen_w, screen_h))

    @staticmethod
    def _draw_command(painter: QPainter, command: tuple) -> None:
        kind = command[0]

        if kind == "clear":
            color = command[1]
            painter.fillRect(painter.clipBoundingRect(), QColor(*color))
        elif kind == "text":
            _, x, y, text, color = command
            painter.setPen(QColor(*color))
            painter.drawText(QPointF(x, y), text)
        elif kind == "line":
            _, x1, y1, x2, y2, color = command
            painter.setPen(QColor(*color))
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))
        elif kind == "rect":
            _, x, y, w, h, color, filled = command
            rect = QRectF(x, y, w, h)
            if filled:
                painter.fillRect(rect, QColor(*color))
            else:
                painter.setPen(QColor(*color))
                painter.drawRect(rect)
        elif kind == "circle":
            _, x, y, radius, color, filled = command
            if filled:
                painter.setBrush(QColor(*color))
                painter.setPen(Qt.PenStyle.NoPen)
            else:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QColor(*color))
            painter.drawEllipse(QPointF(x, y), radius, radius)
            painter.setBrush(Qt.BrushStyle.NoBrush)
        elif kind == "triangle":
            _, x1, y1, x2, y2, x3, y3, color, filled = command
            polygon = QPolygonF([QPointF(x1, y1), QPointF(x2, y2), QPointF(x3, y3)])
            if filled:
                painter.setBrush(QColor(*color))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawPolygon(polygon)
                painter.setBrush(Qt.BrushStyle.NoBrush)
            else:
                painter.setPen(QColor(*color))
                painter.drawPolygon(polygon)
