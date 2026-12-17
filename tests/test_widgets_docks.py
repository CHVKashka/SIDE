"""Виджеты ввода/вывода: карточки источников, каналы вывода, консоль, мультивыбор файлов."""

import pytest

from PyQt6.QtCore import QPropertyAnimation, Qt
from PyQt6.QtGui import QColor, QKeySequence, QTextCursor
from PyQt6.QtTest import QTest

from src.engine.runtime.stormworks_api import ChannelBank
from src.i18n import t
from src.modules.input_dock import InputDock
from src.modules.log_dock import DEFAULT_ERROR_COLOR, DEFAULT_PAUSE_COLOR, LogDock
from src.modules.output_dock import MAX_CHANNEL_DELAY, OutputDock
from src.ui.input_sources import BoolSource, NumberSource
from src.ui.widgets.bool_input_widget import (
    BoolInputSettingsDialog,
    BoolInputWidget,
)
from src.ui.widgets.multi_file_select_button import MultiFileSelectButton
from src.ui.widgets.number_input_widget import (
    MAX_SLIDER_STEPS,
    NumberInputSettingsDialog,
    NumberInputWidget,
    SETTINGS_ANIMATION_MS,
    clamp,
    decimals_for,
    format_number,
)

SPECIALS = [("none", "common.not_selected"), ("all", "output.broadcast.all")]


class TestFormatNumber:
    def test_integers_and_floats(self):
        assert format_number(1) == "1"
        assert format_number(2.5) == "2.5"
        assert format_number(1 / 3) == "0.333333"
        assert format_number(-7.0) == "-7"

    def test_non_finite_do_not_crash(self):
        # Регрессия: int(NaN) ронял приложение — исключение в слоте тика
        # аварийно завершает процесс.
        assert format_number(float("nan")) == "nan"
        assert format_number(float("inf")) == "inf"
        assert format_number(float("-inf")) == "-inf"

    def test_helpers(self):
        assert clamp(5, 0, 3) == 3 and clamp(-1, 0, 3) == 0 and clamp(2, 0, 3) == 2
        assert decimals_for(1) == 0 and decimals_for(0.25) == 2 and decimals_for(0) == 0
        assert decimals_for(0.000001) == 6


class TestNumberInputWidget:
    def make(self, **attrs) -> NumberInputWidget:
        source = NumberSource(4)
        for name, value in attrs.items():
            setattr(source, name, value)
        return NumberInputWidget(source)

    def test_slider_moves_the_value(self):
        widget = self.make(minimum=0.0, maximum=100.0, step=1.0)
        widget.slider.setValue(50)
        assert widget.source.value == 50.0
        assert widget.value_label.text() == "50"

    def test_spinbox_moves_the_value(self):
        widget = self.make(minimum=0.0, maximum=10.0, step=0.5, exact=True)
        widget.spinbox.setValue(2.5)
        assert widget.source.value == 2.5

    def test_reconfigure_clamps_and_swaps_controls(self):
        widget = self.make(minimum=0.0, maximum=100.0)
        widget.source.exact = True
        widget.reconfigure()
        assert widget.slider.isHidden() or not widget.slider.isVisibleTo(widget.parent() or widget)
        assert not widget.spinbox.isHidden()
        widget.source.minimum, widget.source.maximum = 0.0, 10.0
        widget.source.value = 99.0
        widget.reconfigure()
        assert widget.source.value == 10.0  # значение зажато в новый диапазон

    def test_oscillation_locks_controls(self):
        widget = self.make(minimum=0.0, maximum=10.0)
        widget.source.oscillate = True
        widget.reconfigure()
        assert not widget.slider.isEnabled()
        widget.source.advance()
        widget.update_display()
        assert widget.value_label.text() == format_number(widget.source.value)

    def test_touch_source_cannot_be_deleted(self):
        widget = self.make()
        assert widget.delete_button.isEnabled()
        widget.source.touch_role = "touch_x"
        widget.reconfigure()
        assert not widget.delete_button.isEnabled()

    def test_buttons_emit_signals(self):
        widget = self.make()
        requests = []
        widget.deleteRequested.connect(lambda: requests.append("delete"))
        widget.delete_button.click()
        assert requests == ["delete"]

    def test_step_count_is_capped(self):
        widget = self.make(minimum=0.0, maximum=1_000_000.0, step=0.001)
        assert widget._step_count == MAX_SLIDER_STEPS

    def test_settings_button_expands_and_collapses(self, qapp):
        from PyQt6.QtWidgets import QVBoxLayout, QWidget

        widget = self.make()
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.addWidget(widget)
        container.show()
        qapp.processEvents()
        assert not widget.is_settings_expanded()
        assert widget.height() == 56
        widget.set_settings_expanded(True, animated=False)
        qapp.processEvents()
        assert widget.is_settings_expanded()
        assert widget.settings_panel.isVisible()
        assert widget.settings_panel.height() > 0
        assert widget.height() > 56
        widget.set_settings_expanded(False, animated=False)
        qapp.processEvents()
        assert not widget.is_settings_expanded()
        assert not widget.settings_panel.isVisible()
        assert widget.height() == 56

    def test_settings_button_starts_animation(self, qapp):
        widget = self.make()
        widget.show()
        qapp.processEvents()
        widget.settings_button.click()
        assert widget.is_settings_expanded()
        assert widget._settings_animation.state() == QPropertyAnimation.State.Running
        assert widget._settings_animation.duration() == SETTINGS_ANIMATION_MS
        widget._settings_animation.stop()
        widget.set_settings_expanded(False, animated=False)

    def test_inline_settings_apply_live(self, qapp):
        widget = self.make(minimum=0.0, maximum=100.0, step=1.0)
        widget.show()
        qapp.processEvents()
        widget.set_settings_expanded(True, animated=False)
        form = widget.settings_form
        changed = []
        widget.settingsChanged.connect(lambda: changed.append(True))
        form.min_spin.setValue(0.0)
        form.max_spin.setValue(10.0)
        form.step_spin.setValue(0.5)
        form.exact_check.setChecked(True)
        form.oscillate_check.setChecked(True)
        assert form.flush() is True
        assert (widget.source.minimum, widget.source.maximum, widget.source.step) == (0.0, 10.0, 0.5)
        assert widget.source.exact and widget.source.oscillate
        assert changed
        assert not widget.slider.isEnabled()
        assert not widget.spinbox.isHidden()

    def test_inline_invalid_range_rejected(self, qapp, dialog_stubs):
        widget = self.make(minimum=0.0, maximum=100.0)
        widget.show()
        qapp.processEvents()
        widget.set_settings_expanded(True, animated=False)
        form = widget.settings_form
        form.min_spin.setValue(5.0)
        form.max_spin.setValue(0.0)
        assert form.flush() is False
        assert (widget.source.minimum, widget.source.maximum) == (0.0, 100.0)
        assert dialog_stubs.messages

    def test_collapse_flushes_pending_changes(self, qapp):
        widget = self.make(minimum=0.0, maximum=100.0)
        widget.show()
        qapp.processEvents()
        widget.set_settings_expanded(True, animated=False)
        widget.settings_form.max_spin.setValue(42.0)
        widget.set_settings_expanded(False, animated=False)
        assert widget.source.maximum == 42.0
        assert not widget.is_settings_expanded()


class TestNumberInputSettingsDialog:
    def test_dialog_loads_from_source(self):
        source = NumberSource(4)
        source.minimum, source.maximum, source.step = -2.0, 8.0, 0.25
        source.exact, source.oscillate = True, True
        dialog = NumberInputSettingsDialog(source)
        assert (dialog.min_spin.value(), dialog.max_spin.value(), dialog.step_spin.value()) == (-2.0, 8.0, 0.25)
        assert dialog.exact_check.isChecked() and dialog.oscillate_check.isChecked()

    def test_accept_writes_back(self):
        source = NumberSource(4)
        dialog = NumberInputSettingsDialog(source)
        dialog.min_spin.setValue(0)
        dialog.max_spin.setValue(5)
        dialog.step_spin.setValue(0.5)
        dialog.exact_check.setChecked(True)
        dialog.accept()
        assert (source.minimum, source.maximum, source.step, source.exact) == (0.0, 5.0, 0.5, True)

    def test_reversed_range_is_rejected(self):
        # QMessageBox.warning застаблен в conftest — диалог просто не закрывается.
        source = NumberSource(4)
        dialog = NumberInputSettingsDialog(source)
        dialog.min_spin.setValue(5)
        dialog.max_spin.setValue(0)
        dialog.accept()
        assert (source.minimum, source.maximum) == (0.0, 100.0)  # не изменилось



class TestBoolInputWidget:
    def make(self, **attrs) -> BoolInputWidget:
        source = BoolSource(3)
        for name, value in attrs.items():
            setattr(source, name, value)
        return BoolInputWidget(source)

    def test_settings_button_expands_and_collapses(self, qapp):
        from PyQt6.QtWidgets import QVBoxLayout, QWidget

        widget = self.make()
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.addWidget(widget)
        container.show()
        qapp.processEvents()
        assert not widget.is_settings_expanded()
        assert widget.height() == 56
        widget.set_settings_expanded(True, animated=False)
        qapp.processEvents()
        assert widget.is_settings_expanded()
        assert widget.settings_panel.isVisible()
        assert widget.settings_panel.height() > 0
        assert widget.height() > 56
        widget.set_settings_expanded(False, animated=False)
        qapp.processEvents()
        assert not widget.is_settings_expanded()
        assert not widget.settings_panel.isVisible()
        assert widget.height() == 56

    def test_settings_button_starts_animation(self, qapp):
        widget = self.make()
        widget.show()
        qapp.processEvents()
        widget.settings_button.click()
        assert widget.is_settings_expanded()
        assert widget._settings_animation.state() == QPropertyAnimation.State.Running
        assert widget._settings_animation.duration() == SETTINGS_ANIMATION_MS
        widget._settings_animation.stop()
        widget.set_settings_expanded(False, animated=False)

    def test_inline_settings_apply_live(self, qapp):
        widget = self.make()
        widget.show()
        qapp.processEvents()
        widget.set_settings_expanded(True, animated=False)
        form = widget.settings_form
        changed = []
        widget.settingsChanged.connect(lambda: changed.append(True))
        form.type_combo.setCurrentIndex(form.type_combo.findData("pulse"))
        form.key_edit.setKeySequence(QKeySequence("Ctrl+P"))
        assert form.flush() is True
        assert widget.source.button_type == "pulse"
        assert widget.source.hotkey == "Ctrl+P"
        assert changed
        assert "Ctrl+P" in widget.signal_button.toolTip()

    def test_clear_hotkey(self, qapp):
        widget = self.make(hotkey="Ctrl+P")
        widget.show()
        qapp.processEvents()
        widget.set_settings_expanded(True, animated=False)
        widget.settings_form.clear_button.click()
        assert widget.source.hotkey == ""


class TestBoolInputSettingsDialog:
    def test_dialog_loads_and_accepts(self):
        source = BoolSource(3)
        source.button_type = "pulse"
        source.hotkey = "Ctrl+P"
        dialog = BoolInputSettingsDialog(source)
        assert dialog.type_combo.currentData() == "pulse"
        assert dialog.key_edit.keySequence().toString(QKeySequence.SequenceFormat.PortableText) == "Ctrl+P"
        dialog.type_combo.setCurrentIndex(dialog.type_combo.findData("toggle"))
        dialog.key_edit.clear()
        dialog.accept()
        assert source.button_type == "toggle"
        assert source.hotkey == ""
class TestInputDockInlineSettings:
    def test_number_card_expands_and_marks_dirty(self, qapp):
        dock = InputDock()
        dock.show()
        qapp.processEvents()
        source = NumberSource(1)
        dock._add_number_source_widget(source)
        widget = source.widget
        edited = []
        dock.sourcesEdited.connect(lambda: edited.append(True))
        widget.set_settings_expanded(True, animated=False)
        assert widget.is_settings_expanded()
        widget.settings_form.max_spin.setValue(42.0)
        assert widget.settings_form.flush() is True
        assert source.maximum == 42.0
        assert edited
        dock.deleteLater()
        qapp.processEvents()

    def test_bool_card_settings_update_hotkey_map(self, qapp):
        dock = InputDock()
        dock.show()
        qapp.processEvents()
        source = BoolSource(2)
        dock._add_bool_source_widget(source)
        widget = source.widget
        widget.set_settings_expanded(True, animated=False)
        form = widget.settings_form
        form.type_combo.setCurrentIndex(form.type_combo.findData("pulse"))
        form.key_edit.setKeySequence(QKeySequence("Ctrl+K"))
        assert form.flush() is True
        assert source.button_type == "pulse"
        assert source.hotkey == "Ctrl+K"
        assert dock._hotkey_map.get("Ctrl+K") is source
        dock.deleteLater()
        qapp.processEvents()


class TestMultiFileSelectButton:
    @pytest.fixture
    def button(self):
        button = MultiFileSelectButton(SPECIALS)
        button.set_files(["a.lua", "b.lua", "c.lua"])
        return button

    def test_initial_value_is_first_special(self, button):
        assert button.value() == "none"
        assert button._special_checks["none"].isChecked()

    def test_selecting_files_accumulates(self, button):
        changed = []
        button.selectionChanged.connect(changed.append)
        button._file_checks["a.lua"].setChecked(True)
        button._file_checks["c.lua"].setChecked(True)
        assert button.value() == ["a.lua", "c.lua"]
        assert changed == [["a.lua"], ["a.lua", "c.lua"]]
        assert not button._special_checks["none"].isChecked()

    def test_unselecting_all_files_reverts_to_first_special(self, button):
        button._file_checks["a.lua"].setChecked(True)
        button._file_checks["a.lua"].setChecked(False)
        assert button.value() == "none"
        assert button._special_checks["none"].isChecked()

    def test_special_options_are_radio_like(self, button):
        button._file_checks["a.lua"].setChecked(True)
        button._special_checks["all"].setChecked(True)
        assert button.value() == "all"
        # снять выбранный спецпункт кликом нельзя — он восстанавливается
        button._special_checks["all"].setChecked(False)
        assert button.value() == "all"
        assert button._special_checks["all"].isChecked()

    def test_set_value_does_not_emit(self, button):
        changed = []
        button.selectionChanged.connect(changed.append)
        button.set_value(["a.lua"])
        assert button.value() == ["a.lua"]
        assert changed == []
        assert button._file_checks["a.lua"].isChecked()

    def test_button_text(self, button):
        button.set_files(["a.lua", "b.lua"])
        button.set_value(["a.lua", "b.lua"])
        assert button.text() == "a.lua, b.lua"
        button.set_files(["a.lua", "b.lua", "c.lua", "d.lua"])
        button.set_value(["a.lua", "b.lua", "c.lua", "d.lua"])
        assert button.text() == t("common.files_selected", count=4)
        button.set_value("all")
        assert button.text() == t("output.broadcast.all")

    def test_set_files_rebuilds_checkboxes(self, button):
        button.set_value(["a.lua"])
        button.set_files(["x.lua"])
        assert list(button._file_checks) == ["x.lua"]
        assert not button._file_checks["x.lua"].isChecked()


class TestOutputDock:
    @pytest.fixture
    def dock(self):
        return OutputDock()

    def test_cards_appear_only_for_written_channels(self, dock):
        bank = ChannelBank()
        bank.set_number(4, 5.5)   # канал 4 (1..32) -> карточка с 0-индексом 3
        bank.set_bool(1, True)
        dock.update_from_bank(bank)
        assert sorted(dock._number_cards) == [3]
        assert sorted(dock._bool_cards) == [0]
        assert dock._number_cards[3]._output_value_label.text() == "5.5"
        assert dock._bool_cards[0]._output_value_label.text() == t("output.bool_on")

    def test_values_update_in_place(self, dock):
        bank = ChannelBank()
        bank.set_bool(2, False)
        dock.update_from_bank(bank)
        card = dock._bool_cards[1]
        bank.set_bool(2, True)
        dock.update_from_bank(bank)
        assert dock._bool_cards[1] is card  # карточка не пересоздаётся
        assert card._output_value_label.text() == t("output.bool_on")

    def test_channels_removed_when_no_longer_written(self, dock):
        bank = ChannelBank()
        bank.set_number(3, 1.0)
        dock.update_from_bank(bank)
        bank.reset()
        dock.update_from_bank(bank)
        assert dock._number_cards == {} and dock._bool_cards == {}

    def test_switching_bank_rebuilds_cards(self, dock):
        bank = ChannelBank()
        bank.set_number(3, 1.0)
        dock.update_from_bank(bank)
        other = ChannelBank()
        other.set_number(6, 2.0)
        dock.update_from_bank(other)
        assert sorted(dock._number_cards) == [5]

    def test_nan_and_inf_values_do_not_crash(self, dock):
        # Регрессия: format_number на NaN из output.setNumber(1, 0/0).
        bank = ChannelBank()
        bank.set_number(2, float("nan"))
        bank.set_number(3, float("inf"))
        dock.update_from_bank(bank)
        assert dock._number_cards[1]._output_value_label.text() == "nan"
        assert dock._number_cards[2]._output_value_label.text() == "inf"

    def test_names_survive_card_recreation(self, dock):
        dock._on_name_changed(3, dock._number_names, "тяга")
        assert dock.names_state() == ({"3": "тяга"}, {})
        dock.load_names({"3": "другое"}, {"0": "флаг"})
        assert dock.names_state() == ({"3": "другое"}, {"0": "флаг"})

    def test_broadcast_state_updates_controls_without_signals(self, dock):
        emitted = []
        dock.broadcastTargetsChanged.connect(emitted.append)
        dock.numbersDelayChanged.connect(emitted.append)
        dock.boolsDelayChanged.connect(emitted.append)
        dock.set_broadcast_state(["a.lua"], [1], [2], numbers_delay=7, bools_delay=9)
        assert emitted == []
        assert dock.broadcast_select.value() == ["a.lua"]
        assert dock.digital_channels_button.isEnabled()
        assert (dock.digital_delay_spin.value(), dock.logic_delay_spin.value()) == (7, 9)
        dock.set_broadcast_state("none", [], [])
        assert not dock.digital_channels_button.isEnabled()
        assert not dock.digital_delay_spin.isEnabled()

    def test_delay_spin_range(self, dock):
        assert dock.digital_delay_spin.maximum() == MAX_CHANNEL_DELAY == 300


class TestLogDock:
    @pytest.fixture
    def dock(self):
        return LogDock()

    def text_of(self, dock, line: int) -> str:
        return dock.log_view.document().findBlockByNumber(line).text()

    def test_appends_and_autoscroll(self, dock):
        dock.append_message("hello")
        dock.append_error("bad")
        dock.append_pause("paused")
        assert [self.text_of(dock, i) for i in range(3)] == ["hello", "bad", "paused"]

    def _color_at(self, dock, line: int) -> str:
        doc = dock.log_view.document()
        block = doc.findBlockByNumber(line)
        cursor = QTextCursor(doc)
        cursor.setPosition(block.position())
        return cursor.charFormat().foreground().color().name()

    def test_line_colors(self, dock):
        dock.append_message("ok")
        dock.append_error("err")
        dock.append_pause("pause")
        assert self._color_at(dock, 0).lower() == "#000000"  # обычный текст без формата
        assert self._color_at(dock, 1) == DEFAULT_ERROR_COLOR.lower()
        assert self._color_at(dock, 2) == DEFAULT_PAUSE_COLOR.lower()

    def test_color_does_not_leak_to_next_line(self, dock):
        dock.append_error("err")
        dock.append_message("plain")
        assert self._color_at(dock, 1).lower() == "#000000"

    def test_line_limit_trims_oldest(self, dock):
        dock.limit_spin.setValue(3)
        for i in range(5):
            dock.append_message(f"line{i}")
        assert dock.log_view.document().blockCount() == 3
        assert [self.text_of(dock, i) for i in range(3)] == ["line2", "line3", "line4"]

    def test_search_counts_and_navigates(self, dock):
        for word in ("one", "two", "one"):
            dock.append_message(word)
        dock.show_search()
        dock.search_edit.setText("one")
        assert len(dock._matches) == 2
        assert dock.search_count.text() == "1/2"
        dock._go_next()
        assert dock.search_count.text() == "2/2"
        dock._go_next()
        assert dock.search_count.text() == "1/2"

    def test_close_clears_search(self, dock):
        dock.append_message("one")
        dock.show_search()
        dock.search_edit.setText("one")
        dock.close_search()
        assert dock._matches == []
        assert dock.search_count.text() == "0/0"
        assert not dock.search_button.isChecked()

    def test_custom_colors(self, dock):
        dock.set_error_color(QColor("#010203"))
        dock.set_pause_color(QColor("#040506"))
        dock.append_error("x")
        assert self._color_at(dock, 0) == "#010203"

    def test_terminal_tab_is_default(self, dock):
        assert dock.tab_names() == ["Terminal"]
        assert dock.tabs.count() == 1
        assert dock.tabs.tabText(0) == "Terminal"

    def test_script_tabs_are_added_and_persist(self, dock):
        dock.ensure_tab("main.lua")
        dock.ensure_tab("other.lua")
        dock.ensure_tab("main.lua")
        assert dock.tab_names() == ["Terminal", "main.lua", "other.lua"]
        assert dock.tabs.count() == 3

    def test_script_output_goes_to_its_tab(self, dock):
        dock.append_message("system")
        dock.append_message("hello", tab="main.lua")
        dock.append_error("bad", tab="main.lua")
        assert dock.tab_text("Terminal") == "system"
        assert dock.tab_text("main.lua") == "hello\nbad"
        assert dock.tab_text("other.lua") == ""

    def test_per_tab_autoscroll_and_limit(self, dock):
        dock.ensure_tab("main.lua")
        dock.limit_spin.setValue(2)
        for i in range(4):
            dock.append_message(f"t{i}")
        assert dock.tab_text("Terminal") == "t2\nt3"
        dock.select_tab("main.lua")
        assert dock.limit_spin.value() == 100
        dock.limit_spin.setValue(3)
        for i in range(5):
            dock.append_message(f"m{i}", tab="main.lua")
        assert dock.tab_text("main.lua") == "m2\nm3\nm4"
        dock.select_tab("Terminal")
        assert dock.limit_spin.value() == 2
        assert dock.tab_text("Terminal") == "t2\nt3"

    def test_per_tab_autoscroll_state(self, dock):
        dock.ensure_tab("main.lua")
        dock.autoscroll_button.setChecked(False)
        dock.select_tab("main.lua")
        assert dock.autoscroll_button.isChecked()
        dock.autoscroll_button.setChecked(False)
        dock.select_tab("Terminal")
        assert not dock.autoscroll_button.isChecked()

    def test_per_tab_search_state(self, dock):
        dock.ensure_tab("main.lua")
        dock.append_message("one two one")
        dock.show_search()
        dock.search_edit.setText("one")
        assert len(dock._matches) == 2
        dock.select_tab("main.lua")
        assert dock.search_bar.isHidden()
        assert dock.search_edit.text() == ""
        dock.append_message("two two", tab="main.lua")
        dock.show_search()
        dock.search_edit.setText("two")
        assert len(dock._matches) == 2
        dock.select_tab("Terminal")
        assert not dock.search_bar.isHidden()
        assert dock.search_edit.text() == "one"
        assert len(dock._matches) == 2
        assert dock.search_count.text() == "1/2"

    def test_clear_button_clears_active_tab_only(self, dock):
        dock.ensure_tab("main.lua")
        dock.append_message("terminal line")
        dock.append_message("script line", tab="main.lua")
        dock.clear_button.click()
        assert dock.tab_text("Terminal") == ""
        assert dock.tab_text("main.lua") == "script line"
        dock.select_tab("main.lua")
        dock.clear_button.click()
        assert dock.tab_text("main.lua") == ""

    def test_clear_resets_search_matches(self, dock):
        dock.append_message("one two one")
        dock.show_search()
        dock.search_edit.setText("one")
        assert len(dock._matches) == 2
        dock.clear_button.click()
        assert dock._matches == []
        assert dock.search_count.text() == "0/0"


class TestConnectionsDock:
    def test_scene_rect_allows_panning_and_centers_graph(self, qapp):
        from src.modules.connections_dock import PAN_MARGIN, ConnectionsDock

        dock = ConnectionsDock()
        dock.resize(500, 300)
        dock.show()
        dock.set_graph(["a.lua", "b.lua"], [])
        qapp.processEvents()
        bounds = dock.scene.itemsBoundingRect()
        assert dock.scene.sceneRect().contains(bounds)
        assert dock.scene.sceneRect().width() >= bounds.width() + 2 * PAN_MARGIN - 1
        assert dock.view.horizontalScrollBar().maximum() > dock.view.horizontalScrollBar().minimum()
        assert dock.view.verticalScrollBar().maximum() > dock.view.verticalScrollBar().minimum()
        center = dock.view.mapToScene(dock.view.viewport().rect().center())
        # После появления скроллбаров вьюпорт чуть сдвигается — допускаем
        # небольшое расхождение, главное что граф остаётся в центре.
        assert abs(center.x() - bounds.center().x()) < 10
        assert abs(center.y() - bounds.center().y()) < 10

    def test_lmb_drag_pans_graph(self, qapp):
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtTest import QTest
        from src.modules.connections_dock import ConnectionsDock

        dock = ConnectionsDock()
        dock.resize(500, 300)
        dock.show()
        dock.set_graph(["a.lua", "b.lua"], [])
        qapp.processEvents()
        h = dock.view.horizontalScrollBar()
        v = dock.view.verticalScrollBar()
        before = (h.value(), v.value())
        QTest.mousePress(
            dock.view.viewport(), Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, QPoint(100, 100),
        )
        QTest.mouseMove(dock.view.viewport(), QPoint(150, 130))
        QTest.mouseRelease(
            dock.view.viewport(), Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, QPoint(150, 130),
        )
        qapp.processEvents()
        assert (h.value(), v.value()) != before

    def test_lmb_drag_on_node_pans_graph(self, qapp):
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtTest import QTest
        from src.modules.connections_dock import ConnectionsDock

        dock = ConnectionsDock()
        dock.resize(500, 300)
        dock.show()
        dock.set_graph(["a.lua", "b.lua"], [])
        qapp.processEvents()
        h = dock.view.horizontalScrollBar()
        v = dock.view.verticalScrollBar()
        before = (h.value(), v.value())
        node_pos = dock.view.mapFromScene(140, 0)
        QTest.mousePress(
            dock.view.viewport(), Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, node_pos,
        )
        QTest.mouseMove(dock.view.viewport(), node_pos + QPoint(40, 20))
        QTest.mouseRelease(
            dock.view.viewport(), Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, node_pos + QPoint(40, 20),
        )
        qapp.processEvents()
        assert (h.value(), v.value()) != before


class TestEditorDockCharCounter:
    """Счётчик символов — только индикатор: он не мешает редактировать код и
    не обрезает его сверх лимита Stormworks."""

    @pytest.fixture
    def dock(self):
        from src.modules.editor_dock import EditorDock

        return EditorDock()

    def test_counter_shows_length_against_limit(self, dock):
        from src.modules.editor_dock import CHAR_LIMIT

        dock.editor.setPlainText("x = 1\n")
        assert dock.char_count.text() == f"6 / {CHAR_LIMIT}"
        assert not dock.char_count.property("overLimit")

    def test_over_limit_only_marks_the_counter_and_keeps_the_text(self, dock):
        from src.modules.editor_dock import CHAR_LIMIT

        dock.editor.setPlainText("x" * (CHAR_LIMIT + 10))
        assert dock.char_count.property("overLimit") is True
        # Текст не обрезан и редактор доступен для правки.
        assert len(dock.editor.toPlainText()) == CHAR_LIMIT + 10
        assert not dock.editor.isReadOnly()
        dock.editor.moveCursor(QTextCursor.MoveOperation.End)
        dock.editor.insertPlainText("y")
        assert len(dock.editor.toPlainText()) == CHAR_LIMIT + 11


class TestLogDockClearOnRestart:
    """Настройка консоли «Очищать при перезапуске» (по умолчанию включена)."""

    @pytest.fixture
    def dock(self):
        return LogDock()

    def test_enabled_by_default(self, dock):
        assert dock.clear_on_restart_check.isChecked() is True
        assert dock.clear_on_restart() is True

    def test_choice_is_persisted_and_restored(self, dock):
        from src.modules.log_dock import CLEAR_ON_RESTART_SETTING
        from src.ui.settings import get_settings

        dock.clear_on_restart_check.setChecked(False)
        assert str(get_settings().value(CLEAR_ON_RESTART_SETTING)).lower() in ("false", "0")
        reopened = LogDock()
        assert reopened.clear_on_restart() is False
        reopened.clear_on_restart_check.setChecked(True)
        assert LogDock().clear_on_restart() is True

    def test_clear_all_tabs_keeps_tabs_but_wipes_text(self, dock):
        dock.ensure_tab("main.lua")
        dock.append_message("terminal line")
        dock.append_message("script line", tab="main.lua")
        dock.clear_all_tabs()
        assert dock.tab_names() == ["Terminal", "main.lua"]
        assert dock.tab_text("Terminal") == ""
        assert dock.tab_text("main.lua") == ""

