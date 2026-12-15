from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import QWidget

BORDER_COLOR = QColor("red")

# Выше этого количества пикселей (screen_w * screen_h) нативная растеризация
# в paintEvent (см. _paint_native_resolution) не применяется — экран такого
# разрешения в игре не встречается, а с лимитом кастомных разрешений в
# AddScreenSizeDialog (MAX_RESOLUTION_PX = 99999) наивный QImage(w, h, ...)
# на весь экран мог бы потребовать десятки терабайт памяти. При превышении
# используется старый способ отрисовки — вектором прямо на виджет со
# сглаживанием (см. _paint_vector_scaled); блочность пикселей всё равно не
# будет заметна на экране настолько высокого разрешения.
_MAX_RASTER_PIXELS = 4_000_000


class ScreenWidget(QWidget):
    """Отрисовывает команды `screen.draw*` из engine.stormworks_api.ScreenAPI —
    симуляция экрана Stormworks-микроконтроллера (аналог превью в Pony IDE).

    Границы экрана всегда обведены красной рамкой. Масштаб настраивается
    поверх автоподгонки под размер дока — просто колесом мыши над превью
    или кнопками `MonitorDock`; `zoomChanged` уведомляет о новом
    значении (в процентах), чтобы внешний UI мог отразить его независимо
    от того, что вызвало изменение.

    Содержимое рисуется в НАТИВНОМ пиксельном разрешении экрана (см.
    `_paint_native_resolution`) — команды `screen.draw*` растеризуются в
    offscreen `QImage` размером ровно `screen_w × screen_h`, без сглаживания,
    и только потом эта картинка растягивается на виджет без интерполяции
    (nearest-neighbor). Так превью выглядит как настоящий низкоразрешающий
    монитор в игре (крупные "блочные" пиксели даже у экрана 32×32), а не как
    гладкий вектор произвольного разрешения — раньше фигуры рисовались прямо
    в масштабированных координатах виджета со сглаживанием, из-за чего круг
    на экране 32×32 выглядел так же гладко, как на полноценном мониторе.
    """

    MIN_ZOOM = 0.25
    MAX_ZOOM = 8.0
    ZOOM_STEP = 0.25

    # screen.drawTextBox: выравнивание в Stormworks задаётся как -1/0/1
    # (влево-вверх/центр/вправо-вниз), а не 0/1/2 — сюрприз для тех, кто
    # ожидает "обычную" нумерацию с нуля.
    _H_ALIGN_FLAGS = {
        -1: Qt.AlignmentFlag.AlignLeft,
        0: Qt.AlignmentFlag.AlignHCenter,
        1: Qt.AlignmentFlag.AlignRight,
    }
    _V_ALIGN_FLAGS = {
        -1: Qt.AlignmentFlag.AlignTop,
        0: Qt.AlignmentFlag.AlignVCenter,
        1: Qt.AlignmentFlag.AlignBottom,
    }

    zoomChanged = pyqtSignal(int)
    touchPressed = pyqtSignal(str, float, float)
    touchReleased = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._commands: list[tuple] = []
        self._screen_size = (96, 96)
        self._zoom = 1.0
        # Смещение превью при перетаскивании за чёрное поле вокруг экрана
        # (ЛКМ вне рабочей области экрана).
        self._pan_x = 0.0
        self._pan_y = 0.0
        self._dragging = False
        self._drag_start_pos = QPointF()
        self._drag_start_pan = (0.0, 0.0)
        self.setMinimumSize(96, 96)
        self.setFocusPolicy(Qt.FocusPolicy.WheelFocus)
        # Кэш отрисованной карты: скрипт обычно рисует карту каждый тик с
        # теми же параметрами, и без кэша каждый респонт заново сэмплил бы
        # весь террейн (~40 мс) и тормозил симуляцию. Кэш сбрасывается при
        # изменении параметров карты или размера экрана.
        self._map_cache_key: tuple | None = None
        self._map_cache_image: QImage | None = None
        # terrain (DuckyMapRenderer) рендерит недостающие ячейки карты в
        # фоновом потоке и уведомляет сигналом `changed`, когда для текущего
        # кадра появился более полный растр — тогда кэш карты нужно сбросить
        # и перерисоваться, не дожидаясь смены параметров зума/позиции.
        self._map_terrain_connected: object | None = None

    def update_screen(self, commands: list[tuple], width: int, height: int) -> None:
        if (width, height) != self._screen_size:
            # Смена разрешения — возвращаем превью в центр.
            self._pan_x = 0.0
            self._pan_y = 0.0
        self._commands = commands
        self._screen_size = (width, height)
        self.update()

    # ---- зум ----
    def zoom_in(self) -> None:
        self._set_zoom(self._zoom + self.ZOOM_STEP)

    def zoom_out(self) -> None:
        self._set_zoom(self._zoom - self.ZOOM_STEP)

    def reset_zoom(self) -> None:
        self.reset_pan()
        self._set_zoom(1.0)

    def pan_offset(self) -> tuple[float, float]:
        return self._pan_x, self._pan_y

    def reset_pan(self) -> None:
        self._pan_x = 0.0
        self._pan_y = 0.0
        self.update()

    def zoom_percent(self) -> int:
        return round(self._zoom * 100)

    def _set_zoom(self, value: float) -> None:
        self._zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, value))
        self.zoomChanged.emit(self.zoom_percent())
        self.update()

    def wheelEvent(self, event) -> None:
        # Зум — просто колесом мыши (без Ctrl), прямо над превью монитора.
        delta = event.angleDelta().y()
        if delta > 0:
            self.zoom_in()
        elif delta < 0:
            self.zoom_out()
        event.accept()

    # ---- преобразование координат виджет <-> экран ----
    def _transform(self) -> tuple[float, float, float] | None:
        """`(scale, offset_x, offset_y)` для текущего размера/зума, либо
        `None`, если разрешение экрана ещё не задано."""
        screen_w, screen_h = self._screen_size
        if screen_w <= 0 or screen_h <= 0:
            return None
        base_scale = min(self.width() / screen_w, self.height() / screen_h)
        scale = base_scale * self._zoom
        offset_x = (self.width() - screen_w * scale) / 2 + self._pan_x
        offset_y = (self.height() - screen_h * scale) / 2 + self._pan_y
        return scale, offset_x, offset_y

    def _map_to_screen_point(self, pos: QPointF) -> QPointF | None:
        """Точка виджета -> пиксель экрана Stormworks, либо `None` вне рамки."""
        transform = self._transform()
        if transform is None:
            return None
        scale, offset_x, offset_y = transform
        if scale <= 0:
            return None
        x = (pos.x() - offset_x) / scale
        y = (pos.y() - offset_y) / scale
        screen_w, screen_h = self._screen_size
        if x < 0 or y < 0 or x > screen_w or y > screen_h:
            return None
        return QPointF(x, y)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            slot = "primary"
        elif event.button() == Qt.MouseButton.RightButton:
            slot = "secondary"
        else:
            super().mousePressEvent(event)
            return
        point = self._map_to_screen_point(event.position())
        if point is not None:
            self.touchPressed.emit(slot, point.x(), point.y())
        elif slot == "primary":
            # ЛКМ вне рабочей области экрана (на чёрном поле вокруг него) —
            # начинаем перетаскивать (панорамировать) превью монитора.
            self._dragging = True
            self._drag_start_pos = event.position()
            self._drag_start_pan = (self._pan_x, self._pan_y)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._dragging and event.buttons() & Qt.MouseButton.LeftButton:
            delta = event.position() - self._drag_start_pos
            self._pan_x = self._drag_start_pan[0] + delta.x()
            self._pan_y = self._drag_start_pan[1] + delta.y()
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._dragging:
                self._dragging = False
                self.unsetCursor()
            else:
                self.touchReleased.emit("primary")
        elif event.button() == Qt.MouseButton.RightButton:
            self.touchReleased.emit("secondary")
        else:
            super().mouseReleaseEvent(event)
            return
        event.accept()

    def contextMenuEvent(self, event) -> None:
        # ПКМ — второе касание тачскрина, а не системное контекстное меню.
        event.ignore()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#000000"))

        transform = self._transform()
        if transform is None:
            return
        scale, offset_x, offset_y = transform
        screen_w, screen_h = self._screen_size
        target_rect = QRectF(offset_x, offset_y, screen_w * scale, screen_h * scale)

        if screen_w * screen_h <= _MAX_RASTER_PIXELS:
            self._paint_native_resolution(painter, screen_w, screen_h, target_rect)
        else:
            self._paint_vector_scaled(painter, screen_w, screen_h, scale, offset_x, offset_y)

        # Граница текущего разрешения экрана — всегда поверх содержимого, в
        # координатах виджета (не зависит от того, каким из двух способов
        # выше отрисован сам экран).
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        border_pen = QPen(BORDER_COLOR)
        border_pen.setWidthF(1.5)
        painter.setPen(border_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(target_rect)

    def _paint_native_resolution(self, painter: QPainter, screen_w: int, screen_h: int, target_rect: QRectF) -> None:
        """Растеризует команды `screen.draw*` в offscreen `QImage` размером
        ровно `screen_w × screen_h` (один пиксель картинки = один пиксель
        монитора в игре), без сглаживания — реальный пиксель либо закрашен,
        либо нет. Готовая картинка растягивается на `target_rect` тоже без
        интерполяции (`SmoothPixmapTransform` выключен), чтобы сохранить
        крупные "блочные" пиксели вместо гладкого апскейла."""
        raster = QImage(max(1, screen_w), max(1, screen_h), QImage.Format.Format_ARGB32_Premultiplied)
        raster.fill(Qt.GlobalColor.black)
        raster_painter = QPainter(raster)
        for command in self._commands:
            self._draw_command(raster_painter, command, screen_w, screen_h)
        raster_painter.end()

        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawImage(target_rect, raster)

    def _paint_vector_scaled(
        self, painter: QPainter, screen_w: int, screen_h: int, scale: float, offset_x: float, offset_y: float
    ) -> None:
        """Запасной способ отрисовки для экранов за пределами `_MAX_RASTER_PIXELS`
        (см. константу) — прежнее поведение: команды рисуются вектором прямо
        в масштабированных координатах виджета, со сглаживанием."""
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.save()
        painter.translate(offset_x, offset_y)
        painter.scale(scale, scale)
        painter.setClipRect(QRectF(0, 0, screen_w, screen_h))
        for command in self._commands:
            self._draw_command(painter, command, screen_w, screen_h)
        painter.restore()

    def _draw_command(self, painter: QPainter, command: tuple, screen_w: int, screen_h: int) -> None:
        kind = command[0]

        if kind == "clear":
            color = command[1]
            painter.fillRect(QRectF(0, 0, screen_w, screen_h), QColor(*color))
        elif kind == "map":
            _, map_x, map_y, zoom, colors, terrain = command
            if terrain is not None:
                self._paint_map(painter, map_x, map_y, zoom, colors, terrain, screen_w, screen_h)
        elif kind == "text":
            _, x, y, text, color = command
            painter.setPen(QColor(*color))
            painter.drawText(QPointF(x, y), text)
        elif kind == "textbox":
            _, x, y, w, h, text, color, h_align, v_align = command
            painter.setPen(QColor(*color))
            rect = QRectF(x, y, w, h)
            flags = int(Qt.TextFlag.TextWordWrap)
            flags |= int(self._H_ALIGN_FLAGS.get(h_align, Qt.AlignmentFlag.AlignLeft))
            flags |= int(self._V_ALIGN_FLAGS.get(v_align, Qt.AlignmentFlag.AlignTop))
            painter.drawText(rect, flags, text)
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

    def _paint_map(
        self, painter: QPainter, map_x: float, map_y: float, zoom: float,
        colors: dict | None, terrain, width: int, height: int,
    ) -> None:
        """Рисует мировую карту на весь экран через `terrain.render_map(...)`
        (см. `engine.map_renderer.DuckyMapRenderer`).

        `width`/`height` — переданный извне размер экрана (не выводится из
        clip-прямоугольника painter'а, т.к. при растеризации в нативном
        разрешении (`_paint_native_resolution`) клип на offscreen-картинке
        не выставляется — сами границы `QImage` уже клипуют лишнее).

        Изображение кэшируется по параметрам карты и размеру экрана — обычный
        скрипт рисует карту каждый тик с теми же координатами/зумом, и без
        кэша каждая перерисовка заново собирала бы картинку из ячеек.
        `terrain.changed` (готов ещё не отрендеренный кусок карты) сбрасывает
        кэш и просит перерисоваться отдельно от смены параметров.
        """
        w, h = int(round(width)), int(round(height))
        if w <= 0 or h <= 0:
            return
        self._connect_terrain(terrain)
        key = (
            w,
            h,
            round(map_x, 3),
            round(map_y, 3),
            round(zoom, 4),
            None if colors is None else tuple(sorted(colors.items())),
        )
        if key != self._map_cache_key or self._map_cache_image is None:
            self._map_cache_image = terrain.render_map(w, h, map_x, map_y, zoom, colors)
            self._map_cache_key = key
        if self._map_cache_image is not None:
            painter.drawImage(QRectF(0, 0, width, height), self._map_cache_image)

    def _connect_terrain(self, terrain) -> None:
        if terrain is self._map_terrain_connected:
            return
        terrain.changed.connect(self._on_map_terrain_changed)
        self._map_terrain_connected = terrain

    def _on_map_terrain_changed(self) -> None:
        self._map_cache_key = None
        self.update()
