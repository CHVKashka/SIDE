"""API, который видит Lua-скрипт: каналы, property, screen, map, async."""

import pytest

from src.engine.runtime import stormworks_api as api
from src.engine.runtime.stormworks_api import (
    CHANNEL_COUNT,
    AsyncAPI,
    ChannelBank,
    InputAPI,
    MapAPI,
    OutputAPI,
    PropertyAPI,
    ScreenAPI,
)


class TestChannelBank:
    def test_defaults(self):
        bank = ChannelBank()
        assert bank.size == CHANNEL_COUNT == 32
        assert bank.numbers == [0.0] * 32
        assert bank.bools == [False] * 32
        assert bank.get_number(1) == 0.0
        assert bank.get_bool(1) is False
        assert bank.written_numbers == set() and bank.written_bools == set()

    def test_set_and_get(self):
        bank = ChannelBank()
        bank.set_number(5, 3.5)
        bank.set_bool(7, True)
        assert bank.get_number(5) == 3.5
        assert bank.get_bool(7) is True
        assert bank.get_number(6) == 0.0  # соседние каналы не задеты
        assert bank.get_bool(8) is False

    @pytest.mark.parametrize("channel", [0, -1, 33, 100])
    def test_out_of_range_is_ignored(self, channel):
        bank = ChannelBank()
        bank.set_number(channel, 9)
        bank.set_bool(channel, True)
        assert bank.numbers == [0.0] * 32
        assert bank.bools == [False] * 32
        assert bank.written_numbers == set() and bank.written_bools == set()
        assert bank.get_number(channel) == 0.0
        assert bank.get_bool(channel) is False

    def test_written_sets_use_zero_based_indexes(self):
        bank = ChannelBank()
        bank.set_number(32, 1)
        bank.set_bool(1, False)  # даже запись False считается записью
        assert bank.written_numbers == {31}
        assert bank.written_bools == {0}

    def test_values_are_coerced(self):
        bank = ChannelBank()
        bank.set_number(1, 3)  # int -> float
        bank.set_number(2, "2.5")  # float() принимает и строки
        bank.set_number(2.0, 7)  # канал приводится к int
        bank.set_bool(1, 0)
        bank.set_bool(2, "x")
        assert bank.numbers[:2] == [3.0, 7.0]
        assert bank.bools[:2] == [False, True]

    def test_invalid_number_value_raises(self):
        bank = ChannelBank()
        with pytest.raises(TypeError):
            bank.set_number(1, None)
        with pytest.raises(ValueError):
            bank.set_number(1, "abc")
        assert bank.written_numbers == set()

    def test_non_boolean_bool_is_truthy(self):
        # Таблица/число в setBool не проверяется — берётся истинность (как в Lua).
        bank = ChannelBank()
        bank.set_bool(1, [1])
        bank.set_bool(2, 0.0)
        assert bank.bools[:2] == [True, False]


class TestInputOutputAPI:
    def test_round_trip(self):
        bank = ChannelBank()
        inputs, outputs = InputAPI(bank), OutputAPI(bank)
        outputs.setNumber(3, 1.25)
        outputs.setBool(4, True)
        assert inputs.getNumber(3) == 1.25
        assert inputs.getBool(4) is True

    def test_apis_share_the_bank_they_were_given(self):
        bank = ChannelBank()
        outputs = OutputAPI(bank)
        bank.set_number(1, 42)  # маршрутизация пишет прямо в банк — API это видит
        assert InputAPI(bank).getNumber(1) == 42
        assert outputs._bank is bank

    def test_set_number_treats_lua_nil_as_zero(self):
        # Lua-глобал `nil` приходит в Python как None; Stormworks записывает 0.
        bank = ChannelBank()
        outputs, inputs = OutputAPI(bank), InputAPI(bank)
        bank.set_number(1, 7)
        outputs.setNumber(1, None)
        assert inputs.getNumber(1) == 0.0
        assert 0 in bank.written_numbers


class TestPropertyAPI:
    def test_missing_properties_are_defaults(self):
        prop = PropertyAPI({})
        assert prop.getBool("flag") is False
        assert prop.getNumber("limit") == 0.0
        assert prop.getText("label") == ""

    def test_values(self):
        prop = PropertyAPI({"flag": True, "limit": "12.5", "label": 7, "bad": "abc", "num": 3})
        assert prop.getBool("flag") is True
        assert prop.getBool("num") is True  # любое истинное значение
        assert prop.getNumber("limit") == 12.5
        assert prop.getNumber("bad") == 0.0  # нечисловое — 0, без исключения
        assert prop.getText("label") == "7"


class TestMapAPI:
    """Координаты: мир в метрах, экран в пикселях, Y экрана растёт вниз."""

    def test_center_of_map_is_center_of_screen(self):
        x, y = MapAPI().mapToScreen(1000, -2000, 1, 96, 64, 1000, -2000)
        assert (x, y) == (48, 32)

    def test_round_trip(self):
        m = MapAPI()
        for world in ((0, 0), (1234.5, -987.25), (10000, 10000)):
            pixel = m.mapToScreen(500, 500, 0.5, 96, 64, *world)
            assert m.screenToMap(500, 500, 0.5, 96, 64, *pixel) == pytest.approx(world)

    def test_short_side_sets_scale(self):
        # По короткой стороне экрана помещается zoom_to_km(zoom) км, длинная
        # показывает во столько же раз больше мира (метров на пиксель одни).
        m = MapAPI()
        zoom = 1  # 3 км = 3000 м
        left = m.mapToScreen(0, 0, zoom, 64, 32, -3000, 0)[0]  # 64px * 3000/32 м
        top = m.mapToScreen(0, 0, zoom, 64, 32, 0, 1500)[1]  # 32px * 3000/32 м
        assert left == pytest.approx(0)
        assert top == pytest.approx(0)

    def test_world_y_grows_up_the_screen(self):
        assert MapAPI().mapToScreen(0, 0, 1, 96, 96, 0, 100)[1] < 48
        assert MapAPI().mapToScreen(0, 0, 1, 96, 96, 100, 0)[0] > 48


class TestZoom:
    @pytest.mark.parametrize("zoom, km", [(0, 0.3), (1, 3.0), (0.1, 0.57), (50, 135.3)])
    def test_calibration(self, zoom, km):
        assert api.zoom_to_km(zoom) == pytest.approx(km)

    @pytest.mark.parametrize("zoom", [-100, -1, -0.2, -10, 0.0])
    def test_degenerate_zoom_never_reaches_zero(self, zoom):
        assert api.zoom_to_km(zoom) >= 1e-3


class TestScreenAPI:
    def test_size(self):
        screen = ScreenAPI(64, 32)
        assert (screen.getWidth(), screen.getHeight()) == (64, 32)
        screen.width, screen.height = 128, 64  # меняется «на горячую»
        assert (screen.getWidth(), screen.getHeight()) == (128, 64)

    def test_default_color_is_white(self):
        screen = ScreenAPI()
        screen.drawRectF(0, 0, 1, 1)
        assert screen.commands == [("rect", 0.0, 0.0, 1.0, 1.0, (255, 255, 255, 255), True)]

    def test_color_applies_to_commands_drawn_after_it(self):
        screen = ScreenAPI()
        screen.drawLine(0, 0, 1, 1)
        screen.setColor(10, 20, 30)
        screen.drawLine(0, 0, 1, 1)
        screen.setColor(1, 2, 3, 4)
        screen.drawLine(0, 0, 1, 1)
        assert [command[-1] for command in screen.commands] == [
            (255, 255, 255, 255), (10, 20, 30, 255), (1, 2, 3, 4),
        ]

    @pytest.mark.parametrize("values, expected", [((1.9, -2.9, 300.1, 0), (1, -2, 300, 0))])
    def test_color_components_are_truncated_to_int(self, values, expected):
        screen = ScreenAPI()
        screen.setColor(*values)
        screen.drawClear()
        assert screen.commands == [("clear", expected)]

    def test_draw_commands_record_geometry(self):
        screen = ScreenAPI()
        screen.drawText(1, 2, 3)
        screen.drawTextBox(1, 2, 30, 10, "hi", 0, 1)
        screen.drawLine(0, 0, 5, 5)
        screen.drawRect(1, 1, 2, 3)
        screen.drawRectF(1, 1, 2, 3)
        screen.drawCircle(4, 4, 2)
        screen.drawCircleF(4, 4, 2)
        screen.drawTriangle(0, 0, 1, 0, 0, 1)
        screen.drawTriangleF(0, 0, 1, 0, 0, 1)
        assert screen.commands == [
            ("text", 1.0, 2.0, "3", (255, 255, 255, 255)),
            ("textbox", 1.0, 2.0, 30.0, 10.0, "hi", (255, 255, 255, 255), 0, 1),
            ("line", 0.0, 0.0, 5.0, 5.0, (255, 255, 255, 255)),
            ("rect", 1.0, 1.0, 2.0, 3.0, (255, 255, 255, 255), False),
            ("rect", 1.0, 1.0, 2.0, 3.0, (255, 255, 255, 255), True),
            ("circle", 4.0, 4.0, 2.0, (255, 255, 255, 255), False),
            ("circle", 4.0, 4.0, 2.0, (255, 255, 255, 255), True),
            ("triangle", 0.0, 0.0, 1.0, 0.0, 0.0, 1.0, (255, 255, 255, 255), False),
            ("triangle", 0.0, 0.0, 1.0, 0.0, 0.0, 1.0, (255, 255, 255, 255), True),
        ]

    def test_text_align_defaults_and_truncation(self):
        screen = ScreenAPI()
        screen.drawTextBox(0, 0, 10, 10, "x")
        screen.drawTextBox(0, 0, 10, 10, "x", 0.7, -0.2)
        assert [command[-2:] for command in screen.commands] == [(-1, -1), (0, 0)]

    def test_clear_commands(self):
        screen = ScreenAPI()
        screen.drawClear()
        screen.clear_commands()
        assert screen.commands == []

    def test_draw_map_snapshots_colors_and_terrain(self):
        screen = ScreenAPI(map_terrain="terrain")
        screen.setMapColorOcean(1, 2, 3)
        screen.drawMap(10, 20, 3)
        first = screen.commands[0]
        screen.setMapColorLand(4, 5, 6, 7)  # после drawMap — не попадает в снятую команду
        assert first == ("map", 10.0, 20.0, 3.0, {"ocean": (1, 2, 3, 255)}, "terrain")
        screen.drawMap(0, 0, 0)
        assert screen.commands[1][4] == {"ocean": (1, 2, 3, 255), "land": (4, 5, 6, 7)}

    def test_map_colors(self):
        screen = ScreenAPI()
        setters = {
            "ocean": screen.setMapColorOcean, "shallows": screen.setMapColorShallows,
            "land": screen.setMapColorLand, "grass": screen.setMapColorGrass,
            "sand": screen.setMapColorSand, "snow": screen.setMapColorSnow,
            "rock": screen.setMapColorRock, "gravel": screen.setMapColorGravel,
        }
        assert set(setters) == set(api.MAP_COLOR_NAMES)
        for index, (name, setter) in enumerate(setters.items()):
            setter(index, index, index)
        screen.drawMap(0, 0, 1)
        assert screen.commands[0][4] == {name: (i, i, i, 255) for i, name in enumerate(setters)}

    def test_unknown_map_color_is_ignored(self):
        screen = ScreenAPI()
        screen._set_map_color("lava", 1, 1, 1)
        assert screen._map_colors == {}


class TestAsyncAPI:
    def test_httpget_forwards_typed_arguments(self):
        calls = []
        AsyncAPI(lambda *args: calls.append(args)).httpGet("8080", 42)
        assert calls == [(8080, "42")]

    def test_httpget_port_must_be_numeric(self):
        with pytest.raises(ValueError):
            AsyncAPI(lambda port, request: None).httpGet("http", "/x")
