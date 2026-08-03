from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import QWidget

from engine.stormworks_api import MAP_WORLD_SCALE

BORDER_COLOR = QColor("red")

# Отрисовка карты ограничена по числу сэмплов террейна: на больших мониторах
# карта рендерится в уменьшенной сетке и растягивается без заметной потери.
MAP_MAX_SAMPLE_PIXELS = 256 * 256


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
        elif kind == "map":
            _, map_x, map_y, zoom, colors, terrain = command
            if terrain is not None:
                _paint_map(painter, map_x, map_y, zoom, colors, terrain)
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


def _paint_map(painter: QPainter, map_x: float, map_y: float, zoom: float,
               colors: dict | None, terrain) -> None:
    """Рисует мировую карту на весь экран: сэмплит террейн в мировой системе
    координат и закрашивает пиксели цветами зон (с учётом screen.setMapColor*)."""
    import math

    rect = painter.clipBoundingRect()
    w, h = int(round(rect.width())), int(round(rect.height()))
    if w <= 0 or h <= 0:
        return

    step = max(1, math.ceil((w * h / MAP_MAX_SAMPLE_PIXELS) ** 0.5))
    sw, sh = w // step, h // step
    if sw < 1 or sh < 1:
        return

    # По ширине экрана помещается zoom * MAP_WORLD_SCALE метров, вертикаль — то же
    # расстояние, сжатое в высоту экрана (как в Stormworks на нес квадратных мониторах).
    world_span = MAP_WORLD_SCALE * zoom
    half_w, half_h = w / 2, h / 2
    step_half = step / 2

    image = QImage(sw, sh, QImage.Format.Format_RGB32)
    for py in range(sh):
        world_y = map_y + (half_h - (py * step + step_half)) * world_span / h
        for px in range(sw):
            world_x = map_x + (px * step + step_half - half_w) * world_span / w
            r, g, b = terrain.color_at(world_x, world_y, colors)
            image.setPixel(px, py, (r << 16) | (g << 8) | b)

    painter.drawImage(rect, image)
