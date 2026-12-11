"""Ручные источники ввода (модель без Qt)."""

import pytest

from src.ui.input_sources import BUTTON_TYPES, BoolSource, NumberSource


class TestNumberSource:
    def test_defaults(self):
        source = NumberSource(5)
        assert (source.channel, source.minimum, source.maximum, source.step) == (5, 0.0, 100.0, 1.0)
        assert (source.exact, source.oscillate, source.value, source.direction) == (False, False, 0.0, 1)
        assert source.name == "" and source.touch_role is None and source.widget is None

    def test_no_oscillation_by_default(self):
        source = NumberSource(1)
        source.advance()
        assert source.value == 0.0

    def test_oscillation_moves_by_step_and_turns_at_edges(self):
        source = NumberSource(1)
        source.oscillate, source.minimum, source.maximum, source.step = True, 0.0, 5.0, 2.0
        values = []
        for _ in range(5):
            source.advance()
            values.append(source.value)
        assert values == [2.0, 4.0, 5.0, 3.0, 1.0]

    def test_oscillation_starts_from_current_value(self):
        source = NumberSource(1)
        source.oscillate, source.value, source.maximum = True, 99.0, 100.0
        source.advance()
        assert (source.value, source.direction) == (100.0, -1)
        source.advance()
        assert (source.value, source.direction) == (99.0, -1)

    def test_degenerate_range_sticks_to_the_bound(self):
        source = NumberSource(1)
        source.oscillate, source.minimum, source.maximum, source.step = True, 3.0, 3.0, 1.0
        source.advance()
        assert source.value == 3.0
        source.advance()
        assert source.value == 3.0


class TestBoolSource:
    def test_defaults(self):
        source = BoolSource(7)
        assert (source.channel, source.button_type, source.hotkey) == (7, "toggle", "")
        assert (source.state, source.held, source.pulse_ticks) == (False, False, 0)
        assert source.name == "" and source.touch_role is None and source.widget is None
        assert set(BUTTON_TYPES) == {"toggle", "push", "pulse"}

    def test_toggle(self):
        source = BoolSource(1)
        for expected in (True, False, True):
            source.on_pressed()
            assert source.current_value() is expected
            source.on_released()  # отпускание ничего не меняет
            assert source.current_value() is expected

    def test_push(self):
        source = BoolSource(1)
        source.button_type = "push"
        assert source.current_value() is False
        source.on_pressed()
        assert source.current_value() is True
        assert source.current_value() is True  # держится, пока зажато
        source.on_released()
        assert source.current_value() is False

    def test_pulse_is_exactly_one_tick(self):
        source = BoolSource(1)
        source.button_type = "pulse"
        source.on_pressed()
        assert source.current_value() is True
        assert source.current_value() is False
        assert source.current_value() is False

    @pytest.mark.parametrize("button_type", BUTTON_TYPES)
    def test_visual_state_matches_the_signal(self, button_type):
        source = BoolSource(1)
        source.button_type = button_type
        assert source.is_active_visual() is False
        source.on_pressed()
        assert source.is_active_visual() is True
        assert source.current_value() is True
        source.on_released()
        expected = {"toggle": True, "push": False, "pulse": False}[button_type]
        assert source.is_active_visual() is expected
