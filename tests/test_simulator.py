"""Симулятор микроконтроллера: загрузка, тики, задержка каналов, HTTP, библиотеки."""

import http.server
import socket
import threading
import time

import pytest
from conftest import write_library

from src.engine.runtime.simulator import MAX_DELAY_HISTORY, Simulator
from src.engine.runtime.stormworks_api import SCREEN_HEIGHT, SCREEN_WIDTH

# Simulator создаёт общий рендер карты (QThread + QImage) — нужен QApplication.
pytestmark = pytest.mark.usefixtures("qapp")

COUNTER = "counter = 0\nfunction onTick() counter = counter + 1 output.setNumber(1, counter) end\n"


def make_simulator(source="function onTick() end", *, loaded=True, **kwargs):
    """Симулятор после `load(source)` + списки ошибок и print()-ов.

    `loaded=False` — для исходников, которые заведомо не должны загрузиться."""
    errors, prints = [], []
    simulator = Simulator(on_print=prints.append, on_error=errors.append, filename="main.lua", **kwargs)
    assert simulator.load(source) is loaded, errors
    return simulator, errors, prints


def wait_for(condition, timeout=10.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "условие не выполнено за отведённое время"
        time.sleep(0.01)


class TestLoad:
    def test_top_level_code_runs_and_file_is_loaded(self):
        simulator, errors, _ = make_simulator("answer = 6 * 7")
        assert simulator.is_loaded
        assert simulator._runtime.globals()["answer"] == 42
        assert errors == []

    def test_compile_error_reports_file_and_line(self):
        simulator, errors, _ = make_simulator("function onTick()\n\tx = = 1\nend", loaded=False)
        assert simulator.is_loaded is False
        assert "main.lua:2:" in errors[0]

    def test_top_level_runtime_error(self):
        simulator, errors, _ = make_simulator("error('init failed')", loaded=False)
        assert simulator.is_loaded is False
        assert errors[0].startswith("main.lua:1: init failed")
        assert "stack traceback:" in errors[0]

    def test_load_result_is_false_on_error(self):
        errors = []
        simulator = Simulator(on_error=errors.append, filename="main.lua")
        assert simulator.load("this is not lua") is False
        assert len(errors) == 1

    def test_without_filename_error_has_no_location(self):
        errors = []
        simulator = Simulator(on_error=errors.append, filename="")
        assert simulator.load("function onTick() x = = 1 end") is False
        assert "main.lua" not in errors[0]

    def test_load_resets_run_state(self):
        simulator, _, _ = make_simulator(COUNTER)
        simulator.input_bank.set_number(1, 5)
        simulator._http_replies.put((80, "/stale", "old"))
        for _ in range(5):
            simulator.tick()
        assert simulator.output_bank.get_number(1) == 5
        assert simulator.load(COUNTER)
        assert simulator.tick_count == 0
        # Каналы — снова 0/False (ничего не «осталось» от прошлого запуска),
        # история задержки — единственный снимок «до первого тика».
        assert simulator.output_bank.numbers == [0.0] * 32
        assert simulator.input_bank.numbers == [0.0] * 32
        assert simulator.output_bank.written_numbers == set()
        assert simulator.input_bank.written_numbers == set()
        assert list(simulator._numbers_history) == [[0.0] * 32]
        assert list(simulator._bools_history) == [[False] * 32]
        assert simulator._http_replies.qsize() == 0  # ответы прошлого запуска доставлять некому
        simulator.tick()
        assert simulator.delayed_number(1, 1) == 0.0

    def test_error_in_inserted_library_block_is_annotated(self):
        source = (
            "-- >>>LIB:vectors>>>\n"
            "function clamp(v)\n"
            "\treturn v + nil\n"
            "end\n"
            "-- <<<LIB:vectors<<<\n"
            "\n"
            "function onTick()\n"
            "\tclamp(1)\n"
            "end\n"
        )
        simulator, errors, _ = make_simulator(source)
        simulator.tick()
        assert simulator.is_loaded is False
        # Пометка вставляется сразу после `файл:СТРОКА:` — и в самом сообщении,
        # и в каждой строке traceback, попавшей в блок библиотеки.
        assert errors[0].startswith("main.lua:3: [библиотека «vectors»] attempt to perform arithmetic on a nil value")
        assert "\tmain.lua:3: [библиотека «vectors»] in global 'clamp'" in errors[0]
        assert "\tmain.lua:8: in function 'onTick'" in errors[0]

    def test_error_outside_library_block_is_not_annotated(self):
        source = (
            "-- >>>LIB:vectors>>>\n"
            "function clamp(v) return v end\n"
            "-- <<<LIB:vectors<<<\n"
            "function onTick()\n"
            "\tclamp(1)\n"
            "\terror('mine')\n"
            "end\n"
        )
        simulator, errors, _ = make_simulator(source)
        simulator.tick()
        assert errors[0].startswith("main.lua:6: mine")
        assert "библиотека" not in errors[0]


class TestTick:
    def test_tick_calls_ontick_then_ondraw(self):
        simulator, errors, prints = make_simulator(
            "function onTick() print('tick') end\nfunction onDraw() print('draw') end"
        )
        for _ in range(3):
            simulator.tick()
        assert prints == ["tick", "draw"] * 3
        assert simulator.tick_count == 3
        assert errors == []

    def test_tick_without_handlers(self):
        simulator, errors, _ = make_simulator("x = 1")
        simulator.tick()
        simulator.tick()
        assert simulator.tick_count == 2 and errors == []

    def test_tick_before_load_is_noop(self):
        simulator = Simulator(filename="main.lua")
        simulator.tick()
        assert simulator.tick_count == 0 and simulator.is_loaded is False

    def test_runtime_error_stops_the_simulator(self):
        simulator, errors, _ = make_simulator(
            "function onTick()\n\tn = (n or 0) + 1\n\tif n == 2 then error('gone') end\nend"
        )
        simulator.tick()
        simulator.tick()
        assert simulator.is_loaded is False
        assert errors[0].startswith("main.lua:3: gone")
        simulator.tick()
        simulator.tick()
        assert simulator.tick_count == 1  # упавший тик не считается, дальше — no-op
        assert len(errors) == 1

    def test_error_in_ondraw_stops_the_simulator(self):
        simulator, errors, _ = make_simulator("function onDraw() error('draw') end")
        simulator.tick()
        assert simulator.is_loaded is False and errors[0].startswith("main.lua:1: draw")

    def test_error_in_python_api_called_from_lua(self):
        simulator, errors, _ = make_simulator("function onTick() output.setNumber(1, 'x') end")
        simulator.tick()
        assert simulator.is_loaded is False and "float" in errors[0]

    def test_output_set_number_with_nil_runs_and_writes_zero(self):
        simulator, errors, _ = make_simulator("function onTick() output.setNumber(1, nil) end")
        simulator.tick()
        assert errors == []
        assert simulator.is_loaded is True
        assert simulator.output_bank.get_number(1) == 0.0

    def test_screen_commands_do_not_accumulate_between_ticks(self):
        simulator, _, _ = make_simulator("function onDraw() screen.drawRectF(0, 0, 1, 1) end")
        for _ in range(4):
            simulator.tick()
        assert len(simulator.screen.commands) == 1

    def test_input_output_property(self):
        simulator, _, _ = make_simulator(
            "function onTick()\n"
            "\toutput.setNumber(1, input.getNumber(1) * 2 + property.getNumber('base'))\n"
            "\toutput.setBool(1, not input.getBool(1))\n"
            "end"
        )
        simulator.properties["base"] = 5
        simulator.input_bank.set_number(1, 10)
        simulator.input_bank.set_bool(1, True)
        simulator.tick()
        assert simulator.output_bank.get_number(1) == 25
        assert simulator.output_bank.get_bool(1) is False

    def test_screen_and_map_are_visible_from_lua(self):
        simulator = Simulator(filename="main.lua", screen_width=32, screen_height=16)
        assert simulator.load(
            "function onDraw()\n"
            "\tscreen.drawText(1, 2, tostring(screen.getWidth()) .. 'x' .. screen.getHeight())\n"
            "\tscreen.setColor(255, 0, 0)\n"
            "\tscreen.drawLine(0, 0, 1, 1)\n"
            "\tlocal x, y = map.mapToScreen(0, 0, 1, 32, 16, 0, 0)\n"
            "\tscreen.drawRectF(x, y, 1, 1)\n"
            "end"
        )
        simulator.tick()
        kinds = [command[0] for command in simulator.screen.commands]
        assert kinds == ["text", "line", "rect"]
        assert simulator.screen.commands[0][3] == "32x16"
        assert simulator.screen.commands[2][1:3] == (16.0, 8.0)

    def test_print_goes_to_the_callback(self):
        simulator, _, prints = make_simulator("print('at load')\nfunction onTick() print('in tick', 1) end")
        assert prints == ["at load"]
        simulator.tick()
        assert prints == ["at load", "in tick 1"]

    def test_nan_and_inf_outputs_are_kept_as_is(self):
        simulator, errors, _ = make_simulator(
            "function onTick() output.setNumber(1, 0/0) output.setNumber(2, 1/0) end"
        )
        simulator.tick()
        import math

        assert math.isnan(simulator.output_bank.get_number(1))
        assert math.isinf(simulator.output_bank.get_number(2))
        assert errors == []


class TestMultiMonitor:
    DRAW_SCRIPT = (
        "local n = 0\n"
        "ticks = {}\n"
        "function onTick()\n"
        "\tn = n + 1\n"
        "\tticks[#ticks + 1] = n .. '@' .. screen.getWidth() .. 'x' .. screen.getHeight()\n"
        "end\n"
        "function onDraw()\n"
        "\tscreen.drawText(0, 0, n .. '@' .. screen.getWidth() .. 'x' .. screen.getHeight())\n"
        "end\n"
    )

    def test_default_single_monitor_uses_screen_size(self):
        simulator = Simulator(filename="main.lua", screen_width=32, screen_height=16)
        assert [(screen.width, screen.height) for screen in simulator.screens] == [(32, 16)]
        assert (simulator.screen.width, simulator.screen.height) == (32, 16)
        assert (simulator.screen.getWidth(), simulator.screen.getHeight()) == (32, 16)
        simulator.screen.setColor(1, 2, 3)
        simulator.screen.drawLine(0, 0, 1, 1)
        simulator.screen.setMapColorLand(10, 20, 30)
        simulator.screen.drawMap(0, 0, 1)
        assert [command[0] for command in simulator.screen.commands] == ["line", "map"]
        simulator.screen.clear_commands()
        assert simulator.screen.commands == []

    def test_ondraw_is_queued_across_monitors_round_robin(self):
        simulator, errors, _ = make_simulator(self.DRAW_SCRIPT, monitor_sizes=[(32, 16), (64, 48)])
        assert [(screen.width, screen.height) for screen in simulator.screens] == [(32, 16), (64, 48)]
        assert simulator.screen.commands == []

        simulator.tick()  # монитор 0
        assert [command[3] for command in simulator.screens[0].commands] == ["1@32x16"]
        assert simulator.screens[1].commands == []
        assert (simulator.screen.width, simulator.screen.height) == (32, 16)

        simulator.tick()  # монитор 1
        assert [command[3] for command in simulator.screens[0].commands] == ["1@32x16"]
        assert [command[3] for command in simulator.screens[1].commands] == ["2@64x48"]
        assert (simulator.screen.width, simulator.screen.height) == (64, 48)
        assert simulator.screen.commands == simulator.screens[1].commands

        simulator.tick()  # снова монитор 0: его команды заменены, у монитора 1 остаются прежние
        assert [command[3] for command in simulator.screens[0].commands] == ["3@32x16"]
        assert [command[3] for command in simulator.screens[1].commands] == ["2@64x48"]
        assert simulator.screen.commands == simulator.screens[0].commands

        # onTick выполняется каждый тик (записанные размеры — текущего монитора).
        assert list(simulator._runtime.globals()["ticks"].values()) == [
            "1@32x16", "2@64x48", "3@32x16",
        ]
        assert (simulator.tick_count, errors) == (3, [])

    def test_set_monitor_sizes_updates_screens_and_clears_commands_on_size_change(self):
        simulator, errors, _ = make_simulator(self.DRAW_SCRIPT, monitor_sizes=[(32, 16), (64, 48)])
        for _ in range(2):
            simulator.tick()
        first, second = simulator.screens
        proxy = simulator.screen
        assert first.commands and second.commands
        assert simulator._runtime.globals()["screen"] is proxy

        # 1-й без изменений (команды сохраняются), 2-й сменил размер (команды сброшены),
        # 3-й добавлен. Текущий индекс (1) остаётся в пределах нового списка.
        simulator.set_monitor_sizes([(32, 16), (128, 64), (16, 16)])
        assert simulator.screens[0] is first and simulator.screens[1] is second
        assert len(simulator.screens) == 3
        assert [(screen.width, screen.height) for screen in simulator.screens] == [
            (32, 16), (128, 64), (16, 16),
        ]
        assert first.commands == [("text", 0.0, 0.0, "1@32x16", (255, 255, 255, 255))]
        assert second.commands == []
        assert simulator.screens[2].commands == []
        assert simulator.screen is proxy
        assert (simulator.screen.width, simulator.screen.height) == (128, 64)

        # tick_count == 2, мониторов теперь 3 → 2 % 3 == 2: рисует новый 3-й монитор.
        simulator.tick()
        assert [command[3] for command in simulator.screens[2].commands] == ["3@16x16"]
        assert simulator.screens[1].commands == []

        # Сжатие до одного монитора: 0-й сменил размер (команды сброшены), остальные удалены,
        # текущий индекс (2) вышел за границы → сброшен на 0.
        simulator.set_monitor_sizes([(32, 32)])
        assert simulator.screens == [first]
        assert (simulator.screens[0].width, simulator.screens[0].height) == (32, 32)
        assert simulator.screens[0].commands == []
        assert simulator.screen is proxy
        assert (simulator.screen.width, simulator.screen.height) == (32, 32)

        # Пустой список — один экран по умолчанию.
        simulator.set_monitor_sizes([])
        assert len(simulator.screens) == 1
        assert (simulator.screens[0].width, simulator.screens[0].height) == (SCREEN_WIDTH, SCREEN_HEIGHT)
        assert simulator.screen is proxy
        assert errors == []


class TestDelayedChannels:
    def test_history_lags_by_requested_delay(self):
        simulator, _, _ = make_simulator(COUNTER)
        # До первого тика всё нули — значение «ещё не долетело».
        assert simulator.delayed_number(1, 0) == 0.0
        assert simulator.delayed_number(1, 1) == 0.0
        simulator.tick()  # counter == 1
        simulator.tick()  # counter == 2
        simulator.tick()  # counter == 3
        assert simulator.delayed_number(1, 0) == 3
        assert simulator.delayed_number(1, 1) == 2
        assert simulator.delayed_number(1, 2) == 1
        assert simulator.delayed_number(1, 3) == 0
        assert simulator.delayed_number(1, 300) == 0  # раньше начала истории — ранний снимок

    def test_delayed_bool(self):
        simulator, _, _ = make_simulator(
            "function onTick() counter = (counter or 0) + 1 output.setBool(1, counter % 2 == 0) end"
        )
        simulator.tick()  # 1 -> false
        simulator.tick()  # 2 -> true
        assert simulator.delayed_bool(1, 0) is True
        assert simulator.delayed_bool(1, 1) is False
        assert simulator.delayed_bool(1, 2) is False

    def test_negative_delay_behaves_like_zero(self):
        simulator, _, _ = make_simulator(COUNTER)
        simulator.tick()
        assert simulator.delayed_number(1, -5) == 1

    @pytest.mark.parametrize("channel", [0, -1, 33])
    def test_out_of_range_channel(self, channel):
        simulator, _, _ = make_simulator(COUNTER)
        simulator.tick()
        assert simulator.delayed_number(channel, 0) == 0.0
        assert simulator.delayed_bool(channel, 0) is False

    def test_float_channel_is_truncated_like_in_bank(self):
        simulator, _, _ = make_simulator(COUNTER)
        simulator.tick()
        assert simulator.delayed_number(1.0, 0) == 1

    def test_history_is_bounded(self):
        simulator, _, _ = make_simulator(COUNTER)
        for _ in range(MAX_DELAY_HISTORY + 50):
            simulator.tick()
        assert len(simulator._numbers_history) == MAX_DELAY_HISTORY
        assert len(simulator._bools_history) == MAX_DELAY_HISTORY
        # Снимки: 0 (до первого тика) и 1..651; хвост в 601 — самый ранний 51-й.
        assert simulator.delayed_number(1, 0) == MAX_DELAY_HISTORY + 50
        assert simulator.delayed_number(1, MAX_DELAY_HISTORY - 1) == 51
        assert simulator.delayed_number(1, 10**6) == 51  # глубже истории — ранний снимок


class _Handler(http.server.BaseHTTPRequestHandler):
    """Отвечает `hello <путь>` — так видно, какой путь реально пришёл на сервер."""

    def do_GET(self):
        body = f"hello {self.path}".encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        pass


@pytest.fixture
def http_port():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


HTTP_SCRIPT = (
    "replies = {}\n"
    "function httpReply(port, request, response)\n"
    "\treplies[#replies + 1] = port .. ' ' .. request .. ' ' .. response\n"
    "end\n"
    "function onTick() seen_reply = #replies > 0 end\n"
)


class TestHttp:
    def test_reply_is_delivered_before_ontick_of_a_later_tick(self, http_port):
        simulator, errors, _ = make_simulator(HTTP_SCRIPT)
        simulator.async_api.httpGet(http_port, "/status?x=1")
        wait_for(lambda: simulator._http_replies.qsize() == 1)
        simulator.tick()
        replies = simulator._runtime.globals()["replies"]
        assert replies[1] == f"{http_port} /status?x=1 hello /status?x=1"
        # httpReply отработал раньше onTick этого же тика
        assert simulator._runtime.globals()["seen_reply"] is True
        assert errors == []

    def test_request_without_leading_slash_gets_one_in_url_only(self, http_port):
        simulator, _, _ = make_simulator(HTTP_SCRIPT)
        simulator.async_api.httpGet(http_port, "status")
        wait_for(lambda: simulator._http_replies.qsize() == 1)
        simulator.tick()
        assert simulator._runtime.globals()["replies"][1] == f"{http_port} status hello /status"

    def test_unreachable_server_gives_empty_body(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            dead_port = probe.getsockname()[1]
        simulator, errors, _ = make_simulator(HTTP_SCRIPT)
        simulator.async_api.httpGet(dead_port, "/x")
        wait_for(lambda: simulator._http_replies.qsize() == 1)
        simulator.tick()
        assert simulator._runtime.globals()["replies"][1] == f"{dead_port} /x "
        assert errors == []

    def test_all_replies_of_one_tick_are_delivered(self, http_port):
        simulator, _, _ = make_simulator(HTTP_SCRIPT)
        for request in ("/a", "/b", "/c"):
            simulator.async_api.httpGet(http_port, request)
        wait_for(lambda: simulator._http_replies.qsize() == 3)
        simulator.tick()
        assert len(simulator._runtime.globals()["replies"]) == 3

    def test_missing_httpreply_is_not_an_error(self, http_port):
        simulator, errors, _ = make_simulator("function onTick() end")
        simulator._http_replies.put((http_port, "/x", "body"))
        simulator.tick()
        assert simulator.tick_count == 1 and errors == []


class TestEnabledLibraries:
    def test_enabled_library_is_callable_without_being_inserted(self):
        write_library("mathx", "function double(x) return x * 2 end")
        simulator, errors, _ = make_simulator(
            "function onTick() output.setNumber(1, double(21)) end", enabled_libraries=frozenset({"mathx"})
        )
        simulator.tick()
        assert simulator.output_bank.get_number(1) == 42 and errors == []

    def test_library_runs_before_the_file_so_the_file_can_override(self):
        write_library("mathx", "answer = 'library'")
        simulator, _, prints = make_simulator("answer = 'file'\nfunction onTick() print(answer) end",
                                              enabled_libraries=frozenset({"mathx"}))
        simulator.tick()
        assert prints == ["file"]

    def test_library_missing_on_disk_is_skipped(self):
        simulator, errors, _ = make_simulator("function onTick() end", enabled_libraries=frozenset({"gone"}))
        assert simulator.is_loaded and errors == []

    def test_broken_library_fails_the_load_and_names_itself(self):
        write_library("mathx", "function broken(")
        simulator, errors, _ = make_simulator("function onTick() end", loaded=False,
                                              enabled_libraries=frozenset({"mathx"}))
        assert simulator.is_loaded is False
        assert "mathx.lua:1:" in errors[0]

    def test_no_libraries_enabled(self):
        simulator, _, _ = make_simulator("function onTick() end")
        assert simulator.is_loaded

    def test_include_connects_another_library(self):
        write_library("base", "function base_add(a, b) return a + b end")
        write_library("user", 'include("base")\nfunction user_sum(x) return base_add(x, 1) end')
        simulator, errors, _ = make_simulator(
            "function onTick() output.setNumber(1, user_sum(1)) end", enabled_libraries=frozenset({"user"})
        )
        simulator.tick()
        assert simulator.output_bank.get_number(1) == 2 and errors == []

    def test_include_is_only_available_while_libraries_load(self):
        write_library("base", "function base_add(a, b) return a + b end")
        simulator, errors, _ = make_simulator(
            "function onTick() include('base') end", enabled_libraries=frozenset({"base"})
        )
        assert simulator._runtime.globals()["include"] is None
        simulator.tick()
        assert simulator.is_loaded is False and "include" in errors[0]

    def test_include_of_missing_library_fails_the_load(self):
        write_library("user", 'include("nope")\nfunction f() end')
        simulator, errors, _ = make_simulator("function onTick() end", loaded=False,
                                              enabled_libraries=frozenset({"user"}))
        assert simulator.is_loaded is False
        assert "nope" in errors[0]

    def test_include_cycle_is_reported_instead_of_recursing_forever(self):
        write_library("a", 'include("b")\nfunction fa() end')
        write_library("b", 'include("a")\nfunction fb() end')
        simulator, errors, _ = make_simulator("function onTick() end", loaded=False,
                                              enabled_libraries=frozenset({"a"}))
        assert simulator.is_loaded is False
        assert "a → b → a" in errors[0]

    def test_libraries_load_in_sorted_name_order(self):
        # Порядок детерминирован (sorted()) — библиотека может опираться на глобаль другой.
        write_library("a_first", "order = 'a'")
        write_library("z_second", "order = order .. 'z'")
        simulator, _, prints = make_simulator(
            "function onTick() print(order) end", enabled_libraries=frozenset({"z_second", "a_first"})
        )
        simulator.tick()
        assert prints == ["az"]
