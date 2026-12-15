"""Экран монитора: зум, координаты касаний, растеризация команд screen.draw*."""

import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt, QObject, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QMouseEvent, QWheelEvent

from src.ui.widgets.screen_widget import ScreenWidget


@pytest.fixture
def screen() -> ScreenWidget:
    widget = ScreenWidget()
    widget.resize(400, 300)
    widget.update_screen([], 96, 96)
    return widget


class TestZoom:
    def test_initial_and_bounds(self, screen):
        assert screen.zoom_percent() == 100
        for _ in range(50):
            screen.zoom_in()
        assert screen._zoom == ScreenWidget.MAX_ZOOM
        for _ in range(100):
            screen.zoom_out()
        assert screen._zoom == ScreenWidget.MIN_ZOOM
        screen.reset_zoom()
        assert screen.zoom_percent() == 100

    def test_signal_reports_percent(self, screen):
        emitted = []
        screen.zoomChanged.connect(emitted.append)
        screen.zoom_in()
        screen.zoom_out()
        screen.zoom_out()
        assert emitted == [round((1 + ScreenWidget.ZOOM_STEP) * 100), 100, round((1 - ScreenWidget.ZOOM_STEP) * 100)]

    def test_zoom_steps_are_stable(self, screen):
        percents = []
        for _ in range(3):
            screen.zoom_in()
            percents.append(screen.zoom_percent())
        assert percents == [125, 150, 175]

    def _wheel(self, screen, delta, modifiers=Qt.KeyboardModifier.NoModifier):
        event = QWheelEvent(
            QPointF(100, 100), QPointF(100, 100), QPoint(0, 0), QPoint(0, delta),
            Qt.MouseButton.NoButton, modifiers, Qt.ScrollPhase.NoScrollPhase, False,
        )
        screen.wheelEvent(event)

    def test_plain_wheel_zooms_without_ctrl(self, screen):
        self._wheel(screen, 120)
        assert screen.zoom_percent() == 125
        self._wheel(screen, -120)
        assert screen.zoom_percent() == 100
        self._wheel(screen, -120)
        assert screen.zoom_percent() == 75

    def test_wheel_without_ctrl_is_consumed(self, screen):
        accepted = []

        class Event:
            def __init__(self, delta):
                self._delta = delta
            def angleDelta(self):
                return QPoint(0, self._delta)
            def modifiers(self):
                return Qt.KeyboardModifier.NoModifier
            def accept(self):
                accepted.append(True)
        screen.wheelEvent(Event(120))
        assert accepted == [True]
        assert screen.zoom_percent() == 125


class TestTransform:
    def test_fit_scale_and_centering(self, screen):
        scale, offset_x, offset_y = screen._transform()
        assert scale == pytest.approx(min(400 / 96, 300 / 96))
        assert offset_x == pytest.approx((400 - 96 * scale) / 2)
        assert offset_y == pytest.approx((300 - 96 * scale) / 2)

    def test_zoom_scales_the_transform(self, screen):
        base_scale, _ox, _oy = screen._transform()
        screen.zoom_in()
        scale, _ox, _oy = screen._transform()
        assert scale == pytest.approx(base_scale * (1 + ScreenWidget.ZOOM_STEP))

    def test_zero_screen_size_disables_transform(self, screen):
        screen.update_screen([], 0, 0)
        assert screen._transform() is None

    def test_widget_point_maps_to_screen_pixels(self, screen):
        scale, offset_x, offset_y = screen._transform()
        point = screen._map_to_screen_point(QPointF(offset_x + 48 * scale, offset_y + 48 * scale))
        assert (point.x(), point.y()) == (48, 48)

    @pytest.mark.parametrize("dx, dy", [(-1, 0), (0, -1), (1, 0), (0, 1)])
    def test_points_outside_the_frame_are_rejected(self, screen, dx, dy):
        scale, offset_x, offset_y = screen._transform()
        just_outside = QPointF(
            offset_x - 1 if dx < 0 else offset_x + 96 * scale + 1,
            offset_y - 1 if dy < 0 else offset_y + 96 * scale + 1,
        )
        assert screen._map_to_screen_point(just_outside) is None


class TestTouch:
    def press(self, screen, x, y, button):
        event = QMouseEvent(
            QEvent.Type.MouseButtonPress, QPointF(x, y), QPointF(x, y), button, button, Qt.KeyboardModifier.NoModifier,
        )
        screen.mousePressEvent(event)

    def test_click_inside_emits_touch(self, screen):
        scale, offset_x, offset_y = screen._transform()
        touches = []
        screen.touchPressed.connect(lambda slot, x, y: touches.append((slot, x, y)))
        self.press(screen, offset_x + 10 * scale, offset_y + 20 * scale, Qt.MouseButton.LeftButton)
        self.press(screen, offset_x + 30 * scale, offset_y + 5 * scale, Qt.MouseButton.RightButton)
        assert touches == [("primary", 10, 20), ("secondary", 30, 5)]

    def test_click_outside_does_nothing(self, screen):
        touches = []
        screen.touchPressed.connect(lambda slot, x, y: touches.append((slot, x, y)))
        self.press(screen, 0, 0, Qt.MouseButton.LeftButton)  # угол чёрного поля
        assert touches == []

    def test_release_emits_slot(self, screen):
        releases = []
        screen.touchReleased.connect(releases.append)
        event = QMouseEvent(
            QEvent.Type.MouseButtonRelease, QPointF(10, 10), QPointF(10, 10),
            Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        )
        screen.mouseReleaseEvent(event)
        assert releases == ["primary"]


class TestPan:
    def press(self, screen, x, y, button=Qt.MouseButton.LeftButton):
        event = QMouseEvent(
            QEvent.Type.MouseButtonPress, QPointF(x, y), QPointF(x, y), button, button, Qt.KeyboardModifier.NoModifier,
        )
        screen.mousePressEvent(event)

    def move(self, screen, x, y, buttons=Qt.MouseButton.LeftButton):
        event = QMouseEvent(
            QEvent.Type.MouseMove, QPointF(x, y), QPointF(x, y),
            Qt.MouseButton.NoButton, buttons, Qt.KeyboardModifier.NoModifier,
        )
        screen.mouseMoveEvent(event)

    def release(self, screen, x, y, button=Qt.MouseButton.LeftButton):
        event = QMouseEvent(
            QEvent.Type.MouseButtonRelease, QPointF(x, y), QPointF(x, y),
            button, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        )
        screen.mouseReleaseEvent(event)

    def test_drag_outside_screen_pans(self, screen):
        touches = []
        screen.touchPressed.connect(lambda *args: touches.append(args))
        self.press(screen, 0, 0)
        self.move(screen, 40, 25)
        self.release(screen, 40, 25)
        assert screen.pan_offset() == pytest.approx((40, 25))
        assert touches == []
        scale, offset_x, offset_y = screen._transform()
        assert offset_x == pytest.approx((400 - 96 * scale) / 2 + 40)
        assert offset_y == pytest.approx((300 - 96 * scale) / 2 + 25)

    def test_drag_inside_screen_does_not_pan(self, screen):
        scale, offset_x, offset_y = screen._transform()
        touches = []
        screen.touchPressed.connect(lambda *args: touches.append(args))
        self.press(screen, offset_x + 10 * scale, offset_y + 10 * scale)
        self.move(screen, offset_x + 50 * scale, offset_y + 50 * scale)
        self.release(screen, offset_x + 50 * scale, offset_y + 50 * scale)
        assert screen.pan_offset() == pytest.approx((0, 0))
        assert touches and touches[0][0] == "primary"

    def test_pan_shifts_touch_mapping(self, screen):
        self.press(screen, 0, 0)
        self.move(screen, 40, 25)
        self.release(screen, 40, 25)
        scale, offset_x, offset_y = screen._transform()
        point = screen._map_to_screen_point(QPointF(offset_x + 10 * scale, offset_y + 20 * scale))
        assert (point.x(), point.y()) == pytest.approx((10, 20))

    def test_reset_zoom_resets_pan(self, screen):
        self.press(screen, 0, 0)
        self.move(screen, 30, 20)
        self.release(screen, 30, 20)
        assert screen.pan_offset() == pytest.approx((30, 20))
        screen.reset_zoom()
        assert screen.pan_offset() == pytest.approx((0, 0))


class TestPaint:
    def grab_pixel(self, screen, x, y) -> QColor:
        image = screen.grab().toImage()
        return image.pixelColor(x, y)

    def test_clear_fills_the_screen(self, screen):
        screen.show()
        screen.update_screen([("clear", (255, 0, 0))], 32, 32)
        scale, offset_x, offset_y = screen._transform()
        color = self.grab_pixel(screen, int(offset_x + 16 * scale), int(offset_y + 16 * scale))
        assert (color.red(), color.green(), color.blue()) == (255, 0, 0)

    def test_huge_resolution_uses_the_vector_path(self, screen):
        # 3000x2000 > _MAX_RASTER_PIXELS: команды рисуются вектором, не QImage.
        screen.show()
        screen.update_screen([("clear", (0, 255, 0))], 3000, 2000)
        color = self.grab_pixel(screen, 200, 150)
        assert (color.red(), color.green(), color.blue()) == (0, 255, 0)

    def test_commands_do_not_crash_the_painter(self, screen):
        screen.show()
        screen.update_screen([
            ("text", 5.0, 10.0, "hi", (255, 255, 255)),
            ("textbox", 0, 0, 20, 20, "box", (255, 255, 255), 0, 0),
            ("line", 1, 1, 30, 30, (200, 200, 200)),
            ("rect", 2, 2, 10, 10, (100, 100, 100), False),
            ("rect", 2, 2, 10, 10, (100, 100, 100), True),
            ("circle", 16, 16, 5, (50, 50, 50), False),
            ("circle", 16, 16, 5, (50, 50, 50), True),
            ("triangle", 0, 0, 10, 0, 0, 10, (60, 60, 60), False),
            ("triangle", 0, 0, 10, 0, 0, 10, (60, 60, 60), True),
            ("unknown_kind", 1, 2),
        ], 96, 96)
        screen.grab()

    def test_map_command_is_cached_between_paints(self, screen):
        class StubTerrain(QObject):
            changed = pyqtSignal()

            def __init__(self):
                super().__init__()
                self.calls = 0

            def render_map(self, w, h, map_x, map_y, zoom, colors=None):
                self.calls += 1
                image = QImage(w, h, QImage.Format.Format_RGB888)
                image.fill(QColor(0, 0, 255))
                return image

        terrain = StubTerrain()
        screen.show()
        screen.update_screen([("map", 0.0, 0.0, 1.0, None, terrain)], 96, 96)
        screen.grab()
        screen.grab()  # те же параметры карты — рендер из кэша
        assert terrain.calls == 1
        screen.update_screen([("map", 5.0, 0.0, 1.0, None, terrain)], 96, 96)
        screen.grab()
        assert terrain.calls == 2

    def test_terrain_change_invalidates_cache(self, screen):
        class StubTerrain(QObject):
            changed = pyqtSignal()

            def __init__(self):
                super().__init__()
                self.calls = 0

            def render_map(self, w, h, map_x, map_y, zoom, colors=None):
                self.calls += 1
                image = QImage(w, h, QImage.Format.Format_RGB888)
                image.fill(QColor(0, 0, 255))
                return image

        terrain = StubTerrain()
        screen.show()
        screen.update_screen([("map", 0.0, 0.0, 1.0, None, terrain)], 96, 96)
        screen.grab()
        terrain.changed.emit()  # фон дорендерил кусок карты
        screen.grab()
        assert terrain.calls == 2
