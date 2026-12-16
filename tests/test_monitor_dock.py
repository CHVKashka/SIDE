"""Выбор разрешения монитора + док монитора."""

import json

import pytest

import src.ui.widgets.monitor_resolution_selector as selector_mod
from src.i18n import t
from src.modules.monitor_dock import MonitorDock
from src.ui.settings import get_settings
from src.ui.widgets.monitor_resolution_selector import (
    BLOCK_PX,
    CUSTOM_SIZES_SETTING,
    DEFAULT_PRESET,
    SIZE_PRESETS,
    VANILLA_ITEMS,
    MonitorResolutionSelector,
)


class FakeAddScreenSizeDialog:
    """Заглушка AddScreenSizeDialog: не открывает модальный цикл."""

    result = True
    blocks_value = (2, 2)
    resolution_value = (320, 200)

    def __init__(self, parent=None):
        self.parent = parent

    def exec(self):
        return type(self).result

    def blocks(self):
        return type(self).blocks_value

    def resolution_px(self):
        return type(self).resolution_value


@pytest.fixture
def fake_dialog(monkeypatch):
    monkeypatch.setattr(selector_mod, "AddScreenSizeDialog", FakeAddScreenSizeDialog)
    FakeAddScreenSizeDialog.result = True
    FakeAddScreenSizeDialog.blocks_value = (2, 2)
    FakeAddScreenSizeDialog.resolution_value = (320, 200)
    return FakeAddScreenSizeDialog


def store_custom_sizes(*sizes: tuple[int, int, int, int]) -> None:
    get_settings().setValue(CUSTOM_SIZES_SETTING, json.dumps([list(size) for size in sizes]))


class TestConstants:
    def test_constants_match_vanilla_presets(self):
        assert BLOCK_PX == 32
        assert DEFAULT_PRESET == (3, 3)
        assert CUSTOM_SIZES_SETTING == "Monitor/custom_sizes"
        assert len(SIZE_PRESETS) == 9
        assert VANILLA_ITEMS == frozenset(
            (bw, bh, bw * BLOCK_PX, bh * BLOCK_PX) for bw, bh in SIZE_PRESETS
        )


class TestSelectorPresets:
    def test_default_is_3x3_with_delete_disabled(self):
        selector = MonitorResolutionSelector()
        assert selector.selected_size() == (96, 96)
        assert selector.combo.count() == len(SIZE_PRESETS)
        assert not selector.delete_size_button.isEnabled()

    def test_set_size_selects_and_emits(self):
        selector = MonitorResolutionSelector()
        emitted = []
        selector.sizeChanged.connect(lambda w, h: emitted.append((w, h)))
        selector.set_size(64, 32)
        assert selector.selected_size() == (64, 32)
        assert emitted == [(64, 32)]
        assert not selector.delete_size_button.isEnabled()

    def test_set_size_without_emit(self):
        selector = MonitorResolutionSelector()
        emitted = []
        selector.sizeChanged.connect(lambda w, h: emitted.append((w, h)))
        selector.set_size(32, 32, emit=False)
        assert selector.selected_size() == (32, 32)
        assert emitted == []

    def test_unknown_size_falls_back_to_default(self):
        selector = MonitorResolutionSelector()
        emitted = []
        selector.sizeChanged.connect(lambda w, h: emitted.append((w, h)))
        selector.set_size(123, 45)
        assert selector.selected_size() == (DEFAULT_PRESET[0] * BLOCK_PX, DEFAULT_PRESET[1] * BLOCK_PX)
        # Пункт не изменился (уже был дефолт), но явный set_size всё равно эмитит.
        assert emitted == [(96, 96)]

    def test_load_size_none_and_known(self):
        selector = MonitorResolutionSelector()
        selector.load_size([160, 96])
        assert selector.selected_size() == (160, 96)
        selector.load_size(None)
        assert selector.selected_size() == (96, 96)

    def test_load_size_without_emit(self):
        selector = MonitorResolutionSelector()
        emitted = []
        selector.sizeChanged.connect(lambda w, h: emitted.append((w, h)))
        selector.load_size([160, 96], emit=False)
        assert selector.selected_size() == (160, 96)
        assert emitted == []

    def test_load_size_prefers_first_matching_resolution(self):
        store_custom_sizes((2, 2, 96, 96))
        selector = MonitorResolutionSelector()
        selector.load_size([96, 96])
        # Ванильный 3×3 (96×96) идёт раньше кастомного 2×2 (96×96).
        assert selector.combo.currentData() == (3, 3, 96, 96)


class TestSelectorCustomSizes:
    def test_loads_custom_sizes_from_settings(self):
        store_custom_sizes((2, 2, 320, 200), (1, 4, 128, 512))
        selector = MonitorResolutionSelector()
        assert selector.combo.count() == len(SIZE_PRESETS) + 2
        assert selector.custom_sizes() == [(2, 2, 320, 200), (1, 4, 128, 512)]

    def test_corrupt_or_old_format_is_ignored(self):
        get_settings().setValue(CUSTOM_SIZES_SETTING, "{broken")
        assert MonitorResolutionSelector().combo.count() == len(SIZE_PRESETS)
        get_settings().setValue(CUSTOM_SIZES_SETTING, json.dumps([{"x": 1}, [320, 200], [2, 2, 0, 10]]))
        assert MonitorResolutionSelector().combo.count() == len(SIZE_PRESETS)

    def test_add_custom_size_saves_and_selects(self, qapp, fake_dialog):
        selector = MonitorResolutionSelector()
        emitted = []
        custom_events = []
        selector.sizeChanged.connect(lambda w, h: emitted.append((w, h)))
        selector.customSizesChanged.connect(lambda: custom_events.append(True))
        selector.add_size_button.click()
        assert selector.selected_size() == (320, 200)
        assert selector.custom_sizes() == [(2, 2, 320, 200)]
        assert selector.delete_size_button.isEnabled()
        assert emitted == [(320, 200)]
        assert custom_events == [True]
        stored = json.loads(get_settings().value(CUSTOM_SIZES_SETTING, "[]"))
        assert stored == [[2, 2, 320, 200]]

    def test_add_cancelled_does_nothing(self, qapp, fake_dialog):
        fake_dialog.result = False
        selector = MonitorResolutionSelector()
        custom_events = []
        selector.customSizesChanged.connect(lambda: custom_events.append(True))
        selector.add_size_button.click()
        assert selector.custom_sizes() == []
        assert custom_events == []
        assert selector.selected_size() == (96, 96)

    def test_add_duplicate_reports_and_selects_existing(self, qapp, fake_dialog, dialog_stubs):
        store_custom_sizes((2, 2, 320, 200))
        selector = MonitorResolutionSelector()
        custom_events = []
        selector.customSizesChanged.connect(lambda: custom_events.append(True))
        selector.set_size(32, 32, emit=False)
        selector.add_size_button.click()
        assert selector.selected_size() == (320, 200)
        assert dialog_stubs.messages == [t("msg.screen_size_exists")]
        assert custom_events == []
        assert selector.custom_sizes() == [(2, 2, 320, 200)]

    def test_delete_custom_size_confirmed(self, qapp, fake_dialog, dialog_stubs):
        from PyQt6.QtWidgets import QMessageBox

        store_custom_sizes((2, 2, 320, 200), (1, 4, 128, 512))
        selector = MonitorResolutionSelector()
        selector.set_size(128, 512)
        emitted = []
        custom_events = []
        selector.sizeChanged.connect(lambda w, h: emitted.append((w, h)))
        selector.customSizesChanged.connect(lambda: custom_events.append(True))
        dialog_stubs.question_answer = QMessageBox.StandardButton.Yes
        selector.delete_size_button.click()
        assert selector.selected_size() == (96, 96)
        assert selector.custom_sizes() == [(2, 2, 320, 200)]
        assert not selector.delete_size_button.isEnabled()
        assert emitted == [(96, 96)]
        assert custom_events == [True]
        stored = json.loads(get_settings().value(CUSTOM_SIZES_SETTING, "[]"))
        assert stored == [[2, 2, 320, 200]]
        assert [w for w in VANILLA_ITEMS if w[2:] == (96, 96)]

    def test_delete_custom_size_rejected(self, qapp, dialog_stubs):
        store_custom_sizes((2, 2, 320, 200))
        selector = MonitorResolutionSelector()
        selector.set_size(320, 200)
        custom_events = []
        selector.customSizesChanged.connect(lambda: custom_events.append(True))
        dialog_stubs.question_answer = dialog_stubs.question_answer  # No по умолчанию
        selector.delete_size_button.click()
        assert selector.custom_sizes() == [(2, 2, 320, 200)]
        assert selector.selected_size() == (320, 200)
        assert custom_events == []

    def test_delete_vanilla_is_noop(self, qapp, dialog_stubs):
        selector = MonitorResolutionSelector()
        custom_events = []
        selector.customSizesChanged.connect(lambda: custom_events.append(True))
        selector._on_delete_size_clicked()
        assert selector.selected_size() == (96, 96)
        assert custom_events == []

    def test_refresh_preserves_selected_pixel_size(self, qapp):
        store_custom_sizes((2, 2, 320, 200))
        selector = MonitorResolutionSelector()
        selector.set_size(320, 200)
        emitted = []
        custom_events = []
        selector.sizeChanged.connect(lambda w, h: emitted.append((w, h)))
        selector.customSizesChanged.connect(lambda: custom_events.append(True))
        store_custom_sizes((2, 2, 320, 200), (1, 4, 128, 512))
        selector.refresh_custom_sizes()
        assert selector.selected_size() == (320, 200)
        assert selector.combo.count() == len(SIZE_PRESETS) + 2
        assert emitted == []
        assert custom_events == []

    def test_refresh_falls_back_to_default_when_current_custom_removed(self, qapp):
        store_custom_sizes((2, 2, 320, 200))
        selector = MonitorResolutionSelector()
        selector.set_size(320, 200)
        emitted = []
        custom_events = []
        selector.sizeChanged.connect(lambda w, h: emitted.append((w, h)))
        selector.customSizesChanged.connect(lambda: custom_events.append(True))
        store_custom_sizes()
        selector.refresh_custom_sizes()
        assert selector.selected_size() == (96, 96)
        assert selector.custom_sizes() == []
        assert emitted == [(96, 96)]
        assert custom_events == []

    def test_refresh_with_vanilla_selected_does_not_emit(self, qapp):
        selector = MonitorResolutionSelector()
        emitted = []
        selector.sizeChanged.connect(lambda w, h: emitted.append((w, h)))
        store_custom_sizes((2, 2, 320, 200))
        selector.refresh_custom_sizes()
        assert selector.selected_size() == (96, 96)
        assert selector.custom_sizes() == [(2, 2, 320, 200)]
        assert emitted == []


class TestMonitorDock:
    def test_default_title_and_initial_size(self, qapp):
        dock = MonitorDock()
        assert dock.windowTitle() == t("dock.monitor.title")
        assert dock.selected_size() == (96, 96)
        assert dock.objectName() == "MonitorDock"
        dock.deleteLater()

    def test_named_monitor_sets_title_and_object_name(self, qapp):
        dock = MonitorDock(monitor_id="left", name="Left screen", width=96, height=64)
        assert dock.monitor_id == "left"
        assert dock.monitor_name == "Left screen"
        assert dock.windowTitle() == "Left screen"
        assert dock.objectName() == "MonitorDock_left"
        assert dock.selected_size() == (96, 64)
        dock.deleteLater()

    def test_constructor_applies_initial_size_and_selects_preset(self, qapp):
        dock = MonitorDock(width=160, height=96)
        assert dock.selected_size() == (160, 96)
        assert dock.size_combo.currentData() == (5, 3, 160, 96)
        assert dock.monitor_size_state() == [160, 96]
        dock.deleteLater()

    def test_unknown_initial_size_falls_back_to_default(self, qapp):
        dock = MonitorDock(width=123, height=45)
        assert dock.selected_size() == (96, 96)
        dock.deleteLater()

    def test_aliases_point_at_selector_widgets(self, qapp):
        dock = MonitorDock()
        assert dock.size_combo is dock.resolution_selector.combo
        assert dock.add_size_button is dock.resolution_selector.add_size_button
        assert dock.delete_size_button is dock.resolution_selector.delete_size_button
        dock.deleteLater()

    def test_initial_size_changed_emitted_once(self, qapp):
        dock = MonitorDock()
        emitted = []
        dock.sizeChanged.connect(lambda w, h: emitted.append((w, h)))
        dock.load_monitor_size([96, 64])
        assert emitted == [(96, 64)]
        dock.deleteLater()

    def test_size_changed_on_user_selection(self, qapp):
        dock = MonitorDock()
        emitted = []
        dock.sizeChanged.connect(lambda w, h: emitted.append((w, h)))
        dock.resolution_selector.set_size(160, 96)
        assert emitted == [(160, 96)]
        dock.deleteLater()

    def test_load_monitor_size_round_trips_and_falls_back(self, qapp):
        dock = MonitorDock()
        dock.load_monitor_size([256, 192])
        assert dock.selected_size() == (256, 192)
        assert dock.monitor_size_state() == [256, 192]
        dock.load_monitor_size(None)
        assert dock.selected_size() == (96, 96)
        dock.load_monitor_size([5, 5])
        assert dock.selected_size() == (96, 96)
        dock.deleteLater()

    def test_show_settings_expands_slider(self, qapp):
        dock = MonitorDock()
        assert not dock.slider.is_expanded()
        dock.show_settings()
        assert dock.slider.is_expanded()
        dock.deleteLater()

    def test_refresh_resolutions_picks_up_external_changes(self, qapp):
        dock = MonitorDock()
        store_custom_sizes((2, 2, 320, 200))
        emitted = []
        dock.sizeChanged.connect(lambda w, h: emitted.append((w, h)))
        dock.refresh_resolutions()
        assert dock.resolution_selector.custom_sizes() == [(2, 2, 320, 200)]
        assert emitted == []
        dock.deleteLater()

    def test_custom_sizes_changed_forwarded(self, qapp, fake_dialog):
        dock = MonitorDock()
        events = []
        dock.customSizesChanged.connect(lambda: events.append(True))
        dock.add_size_button.click()
        assert events == [True]
        assert dock.selected_size() == (320, 200)
        dock.deleteLater()
