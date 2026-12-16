"""Панель мониторов: верхняя панель добавления, список строк, сигналы."""

import json

import pytest
from PyQt6.QtWidgets import QLabel, QPushButton

import src.ui.widgets.monitor_resolution_selector as selector_mod
from src.i18n import t
from src.modules.monitor_panel_dock import MonitorPanelDock
from src.ui.settings import get_settings
from src.ui.widgets.monitor_resolution_selector import CUSTOM_SIZES_SETTING, MonitorResolutionSelector


class FakeAddScreenSizeDialog:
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


class TestMonitorPanelDockTopbar:
    def test_title_and_widgets(self, qapp):
        dock = MonitorPanelDock()
        assert dock.windowTitle() == t("dock.monitor_panel.title")
        assert dock.add_monitor_button.objectName() == "MonitorPanel_add_monitor_button"
        assert dock.add_monitor_button.text() == t("monitor_panel.add_monitor")
        assert isinstance(dock.resolution_selector, MonitorResolutionSelector)
        labels = [label.text() for label in dock.findChildren(QLabel)]
        assert t("monitor_panel.resolution_label") in labels
        dock.deleteLater()

    def test_add_button_emits_selected_size(self, qapp):
        dock = MonitorPanelDock()
        emitted = []
        dock.addMonitorRequested.connect(lambda w, h: emitted.append((w, h)))
        dock.add_monitor_button.click()
        assert emitted == [(96, 96)]
        dock.resolution_selector.set_size(160, 96, emit=False)
        dock.add_monitor_button.click()
        assert emitted == [(96, 96), (160, 96)]
        dock.deleteLater()

    def test_custom_sizes_changed_forwarded(self, qapp, fake_dialog):
        dock = MonitorPanelDock()
        events = []
        dock.customSizesChanged.connect(lambda: events.append(True))
        dock.resolution_selector.set_size(32, 32, emit=False)
        dock.resolution_selector.add_size_button.click()
        assert events == [True]
        assert dock.resolution_selector.selected_size() == (320, 200)
        dock.deleteLater()


class TestMonitorPanelDockList:
    def test_empty_initially(self, qapp):
        dock = MonitorPanelDock()
        assert dock._rows == []
        dock.deleteLater()

    def test_set_monitors_builds_rows(self, qapp):
        dock = MonitorPanelDock()
        dock.set_monitors([("left", "Left", 96, 96), ("right", "Right", 192, 96)])
        assert len(dock._rows) == 2
        first, second = dock._rows
        assert first.objectName() == "MonitorPanel_row"
        assert first._name_label.objectName() == "MonitorPanel_row_name"
        assert first._name_label.text() == "Left"
        assert first._resolution_label.objectName() == "MonitorPanel_row_resolution"
        assert first._resolution_label.text() == "96×96"
        assert second._name_label.text() == "Right"
        assert second._resolution_label.text() == "192×96"
        assert first._settings_button.objectName() == "MonitorPanel_settings_button"
        assert first._settings_button.toolTip() == t("monitor_panel.settings_tooltip")
        assert first._delete_button.objectName() == "MonitorPanel_delete_button"
        assert first._delete_button.toolTip() == t("monitor_panel.delete_tooltip")
        dock.deleteLater()

    def test_set_monitors_replaces_previous_rows(self, qapp):
        dock = MonitorPanelDock()
        dock.set_monitors([("left", "Left", 96, 96), ("right", "Right", 192, 96)])
        dock.set_monitors([("only", "Only", 64, 32)])
        assert len(dock._rows) == 1
        assert dock._rows[0]._monitor_id == "only"
        assert dock._rows[0]._name_label.text() == "Only"
        assert dock._rows[0]._resolution_label.text() == "64×32"
        # Растягивающийся спейсер остался последним элементом layout.
        layout = dock._rows_layout
        assert layout.count() == 2
        dock.deleteLater()

    def test_set_monitors_empty_clears(self, qapp):
        dock = MonitorPanelDock()
        dock.set_monitors([("left", "Left", 96, 96)])
        dock.set_monitors([])
        assert dock._rows == []
        assert dock._rows_layout.count() == 1
        dock.deleteLater()

    def test_row_buttons_emit_monitor_signals(self, qapp):
        dock = MonitorPanelDock()
        dock.set_monitors([("left", "Left", 96, 96), ("right", "Right", 192, 96)])
        settings_events = []
        delete_events = []
        dock.monitorSettingsRequested.connect(settings_events.append)
        dock.monitorDeleteRequested.connect(delete_events.append)
        dock._rows[0]._settings_button.click()
        dock._rows[1]._settings_button.click()
        dock._rows[1]._delete_button.click()
        assert settings_events == ["left", "right"]
        assert delete_events == ["right"]
        dock.deleteLater()

    def test_row_buttons_use_signals_not_shared_state(self, qapp):
        # Кнопки строк должны эмитить id своей строки, а не общего/последнего.
        dock = MonitorPanelDock()
        dock.set_monitors([("a", "A", 32, 32), ("b", "B", 64, 64), ("c", "C", 96, 96)])
        delete_events = []
        dock.monitorDeleteRequested.connect(delete_events.append)
        for row in dock._rows:
            row._delete_button.click()
        assert delete_events == ["a", "b", "c"]
        dock.deleteLater()


class TestMonitorPanelDockRefresh:
    def test_refresh_resolutions_reads_settings(self, qapp):
        dock = MonitorPanelDock()
        get_settings().setValue(CUSTOM_SIZES_SETTING, json.dumps([[2, 2, 320, 200]]))
        dock.refresh_resolutions()
        assert dock.resolution_selector.custom_sizes() == [(2, 2, 320, 200)]
        dock.deleteLater()

    def test_refresh_resolutions_does_not_emit_custom_sizes_changed(self, qapp):
        dock = MonitorPanelDock()
        events = []
        dock.customSizesChanged.connect(lambda: events.append(True))
        get_settings().setValue(CUSTOM_SIZES_SETTING, json.dumps([[2, 2, 320, 200]]))
        dock.refresh_resolutions()
        assert events == []
        dock.deleteLater()
