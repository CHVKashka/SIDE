"""Проект как папка с lua-файлами + project.json."""

import json
from pathlib import Path

import pytest
from conftest import make_project_dir

from src.project.project import (
    DEFAULT_LUA_TEMPLATE,
    METADATA_FILENAME,
    BroadcastConfig,
    InputsConfig,
    MonitorConfig,
    OutputNamesConfig,
    Project,
    ReceiveConfig,
    TouchscreenConfig,
)


@pytest.fixture
def project():
    project = Project.new_unsaved("Demo")
    project.save_file("main.lua", "-- main\n")
    return project


def saved_metadata(path):
    return json.loads((path / METADATA_FILENAME).read_text(encoding="utf-8"))


class TestFilesInMemory:
    def test_new_unsaved_project_has_no_folder(self):
        project = Project.new_unsaved("Draft")
        assert (project.name, project.path) == ("Draft", None)
        assert project.files == {"main.lua": DEFAULT_LUA_TEMPLATE}
        assert project.dirty == set()

    def test_add_file(self, project):
        assert project.add_file("extra") == "extra.lua"
        assert project.read_file("extra.lua") == DEFAULT_LUA_TEMPLATE
        assert project.add_file("with text.lua", "-- t\n") == "with text.lua"
        assert project.read_file("with text.lua") == "-- t\n"

    def test_file_names_are_normalized(self, project):
        assert project.save_file("  Pad  ", "x") == "Pad.lua"
        assert project.save_file("UPPER.LUA", "x") == "UPPER.LUA"  # регистр имени сохраняется
        assert project.read_file("Pad") == "x"
        assert "Pad.lua" in project.list_file_names()

    def test_add_existing_file_is_rejected(self, project):
        with pytest.raises(ValueError, match="main.lua"):
            project.add_file("main")

    def test_read_missing_file(self):
        with pytest.raises(KeyError, match="ghost.lua"):
            Project(name="p").read_file("ghost.lua")

    def test_remove_missing_file(self, project):
        with pytest.raises(ValueError, match="ghost.lua"):
            project.remove_file("ghost.lua")

    def test_list_file_names_are_sorted(self, project):
        project.save_file("z.lua", "")
        project.save_file("a.lua", "")
        assert project.list_file_names() == ["a.lua", "main.lua", "z.lua"]

    def test_write_file_clears_dirty_flag(self, tmp_path):
        project = Project(name="p", path=tmp_path, files={"a.lua": "x"})
        project.save_file("a.lua", "new")
        project.dirty.add("a.lua")
        project.write_file("a.lua")
        assert project.dirty == set()
        assert (tmp_path / "a.lua").read_text(encoding="utf-8") == "new"


class TestFilesOnDisk:
    def test_create_writes_metadata_and_files(self, tmp_path):
        project = Project.create(tmp_path / "Demo", "Demo")
        assert (tmp_path / "Demo" / "main.lua").read_text(encoding="utf-8") == DEFAULT_LUA_TEMPLATE
        assert saved_metadata(tmp_path / "Demo") == {
            "name": "Demo", "broadcast": {}, "receive": {}, "inputs": {}, "output_names": {},
            "touchscreen": {}, "custom_palette": [], "monitor_size": None,
        }
        assert project.path == tmp_path / "Demo"

    def test_write_file_saves_content_and_clears_dirty(self, tmp_path):
        project = Project(name="p", path=tmp_path, files={"a.lua": "old"})
        project.save_file("a.lua", "new")
        project.write_file("a.lua")
        assert (tmp_path / "a.lua").read_text(encoding="utf-8") == "new"
        assert project.dirty == set()

    def test_write_all_files(self, tmp_path):
        project = Project(name="p", path=tmp_path, files={"a.lua": "1", "b.lua": "2"})
        project.write_all_files()
        assert sorted(p.name for p in tmp_path.iterdir()) == ["a.lua", "b.lua"]

    def test_write_without_folder_is_rejected(self):
        project = Project.new_unsaved("p")
        with pytest.raises(ValueError, match="не сохранён"):
            project.write_file("main.lua")

    def test_write_creates_missing_folder(self, tmp_path):
        project = Project(name="p", path=tmp_path / "nested" / "deeper", files={"a.lua": "1"})
        project.write_file("a.lua")
        assert (tmp_path / "nested" / "deeper" / "a.lua").exists()

    def test_remove_file_deletes_it_from_disk(self, tmp_path):
        project = Project.open(make_project_dir(tmp_path / "p", files={"a.lua": "1", "b.lua": "2"}))
        project.remove_file("a.lua")
        assert not (tmp_path / "p" / "a.lua").exists()
        assert (tmp_path / "p" / "b.lua").exists()

    def test_rename_file_renames_on_disk(self, tmp_path):
        project = Project.open(make_project_dir(tmp_path / "p", files={"a.lua": "1"}))
        project.rename_file("a.lua", "b")
        assert not (tmp_path / "p" / "a.lua").exists()
        assert (tmp_path / "p" / "b.lua").read_text(encoding="utf-8") == "1"

    def test_rename_file_keeps_content_and_dirty_flag(self, project):
        project.dirty.add("old.lua")
        project.rename_file("main.lua", "old.lua")
        assert project.read_file("old.lua") == "-- main\n"
        assert "main.lua" not in project.files
        assert project.dirty == {"old.lua"}


class TestRenameAndRemoveReferences:
    """Настройки каналов, входов и тачскрина «привязаны» к имени файла."""

    def full_project(self):
        project = Project(name="p", files={"a.lua": "", "b.lua": "", "c.lua": ""})
        sender = project.get_broadcast("a.lua")
        sender.targets, sender.numbers, sender.bools, sender.numbers_delay = ["b.lua", "c.lua"], [1], [2], 4
        sender_b = project.get_broadcast("b.lua")
        sender_b.targets, sender_b.numbers_delay = ["a.lua"], 7
        receiver = project.get_receive("a.lua")
        receiver.sources, receiver.numbers, receiver.bools, receiver.bools_delay = ["b.lua"], {"b.lua": [3]}, {"b.lua": [4]}, 5
        receiver_c = project.get_receive("c.lua")
        receiver_c.sources, receiver_c.numbers = ["a.lua", "b.lua"], {"a.lua": [9], "b.lua": [8]}
        project.set_inputs("a.lua", [{"channel": 1}], [{"channel": 2}])
        project.set_output_names("a.lua", {"1": "one"}, {"2": "two"})
        project.set_touchscreen("a.lua", TouchscreenConfig(enabled=True, x_channel=6))
        return project

    def test_rename_moves_every_per_file_setting(self):
        project = self.full_project()
        project.rename_file("a.lua", "renamed.lua")
        assert project.broadcast == {
            "renamed.lua": BroadcastConfig(["b.lua", "c.lua"], [1], [2], 4, 0),
            "b.lua": BroadcastConfig(["renamed.lua"], [], [], 7, 0),  # ссылка в чужом targets обновлена
        }
        assert project.receive == {"renamed.lua": ReceiveConfig(["b.lua"], {"b.lua": [3]}, {"b.lua": [4]}, 0, 5),
                                   "c.lua": ReceiveConfig(["renamed.lua", "b.lua"], {"renamed.lua": [9], "b.lua": [8]})}
        assert set(project.inputs) == set(project.output_names) == set(project.touchscreen) == {"renamed.lua"}

    def test_rename_to_existing_name_is_rejected(self, project):
        project.add_file("extra")
        with pytest.raises(ValueError, match="extra"):
            project.rename_file("main.lua", "extra.lua")
        assert project.read_file("main.lua") == "-- main\n"

    def test_rename_missing_file_is_rejected(self, project):
        with pytest.raises(ValueError, match="ghost"):
            project.rename_file("ghost.lua", "x.lua")

    def test_rename_to_same_name_is_noop(self, project):
        assert project.rename_file("main.lua", " main ") == "main.lua"
        assert project.files == {"main.lua": "-- main\n"}

    def test_remove_scrubs_references_in_other_files(self):
        project = self.full_project()
        project.remove_file("a.lua")
        assert project.broadcast == {"b.lua": BroadcastConfig([], [], [], 7, 0)}
        assert project.receive == {"c.lua": ReceiveConfig(["b.lua"], {"b.lua": [8]})}
        assert project.inputs == {} and project.output_names == {} and project.touchscreen == {}

    def test_remove_keeps_unrelated_settings(self):
        project = self.full_project()
        project.remove_file("c.lua")
        assert project.broadcast["a.lua"].targets == ["b.lua"]
        assert project.receive["a.lua"] == ReceiveConfig(["b.lua"], {"b.lua": [3]}, {"b.lua": [4]}, 0, 5)
        assert project.inputs["a.lua"] == InputsConfig(numbers=[{"channel": 1}], bools=[{"channel": 2}])


class TestPerFileSettings:
    def test_getters_return_defaults_without_materializing(self):
        project = Project(name="p", files={"a.lua": ""})
        assert project.get_inputs("a.lua") == InputsConfig()
        assert project.get_output_names("a.lua") == OutputNamesConfig()
        assert project.get_touchscreen("a.lua") == TouchscreenConfig()
        assert (project.inputs, project.output_names, project.touchscreen) == ({}, {}, {})

    def test_get_broadcast_and_receive_return_the_same_entry(self):
        project = Project(name="p", files={"a.lua": ""})
        project.get_broadcast("a.lua").numbers = [3]
        assert project.get_broadcast("a").numbers == [3]  # дальнейшие правки видны без «сохранения»
        project.get_receive("a.lua").sources.append("b.lua")
        assert project.get_receive("a.lua").sources == ["b.lua"]

    def test_empty_settings_are_not_stored(self, project):
        project.set_inputs("main.lua", [], [])
        project.set_output_names("main.lua", {}, {})
        project.set_touchscreen("main.lua", TouchscreenConfig())
        assert (project.inputs, project.output_names, project.touchscreen) == ({}, {}, {})

    def test_settings_round_trip(self, project):
        project.set_inputs("main.lua", [{"channel": 1, "value": 2.5}], [{"channel": 2}])
        project.set_output_names("main.lua", {"1": "one"}, {"2": "two"})
        touch = TouchscreenConfig(enabled=True, x_channel=6, second_enabled=True, broadcast_screen_size=True)
        project.set_touchscreen("main.lua", touch)
        assert project.get_inputs("main.lua") == InputsConfig([{"channel": 1, "value": 2.5}], [{"channel": 2}])
        assert project.get_output_names("main.lua") == OutputNamesConfig({"1": "one"}, {"2": "two"})
        assert project.get_touchscreen("main.lua") == touch

    def test_partially_enabled_touchscreen_is_kept(self, project):
        project.set_touchscreen("main.lua", TouchscreenConfig(second_enabled=True))
        project.set_touchscreen("extra.lua", TouchscreenConfig(broadcast_screen_size=True))
        assert set(project.touchscreen) == {"main.lua", "extra.lua"}


class TestSaveAndOpen:
    def test_round_trip(self, tmp_path):
        project = Project.create(tmp_path / "Demo", "Demo")
        project.add_file("logic.lua")
        sender = project.get_broadcast("main.lua")
        sender.targets, sender.numbers, sender.bools, sender.bools_delay = "all", [1, 2], [3], 9
        receiver = project.get_receive("logic.lua")
        receiver.sources, receiver.numbers, receiver.bools, receiver.numbers_delay = ["main.lua"], {"main.lua": [2]}, {}, 4
        project.set_inputs("main.lua", [{"channel": 5, "minimum": -1}], [])
        project.set_output_names("main.lua", {}, {"7": "fire"})
        project.set_touchscreen("logic.lua", TouchscreenConfig(enabled=True))
        project.custom_palette = ["#112233", "#AABBCC"]
        project.monitor_size = [64, 32]
        project.write_all_files()  # lua-файлы и метаданные пишутся раздельно
        project.save()

        opened = Project.open(tmp_path / "Demo")
        assert opened.name == "Demo" and opened.path == tmp_path / "Demo"
        assert opened.broadcast == {"main.lua": BroadcastConfig("all", [1, 2], [3], 0, 9)}
        assert opened.receive == {"logic.lua": ReceiveConfig(["main.lua"], {"main.lua": [2]}, {}, 4, 0)}
        assert opened.get_inputs("main.lua") == InputsConfig(numbers=[{"channel": 5, "minimum": -1.0}])
        assert opened.get_output_names("main.lua") == OutputNamesConfig(bools={"7": "fire"})
        assert opened.get_touchscreen("logic.lua") == TouchscreenConfig(enabled=True)
        assert opened.custom_palette == ["#112233", "#AABBCC"]
        assert opened.monitor_size == [64, 32]
        assert opened.list_file_names() == ["logic.lua", "main.lua"]

    def test_save_omits_default_entries(self, tmp_path):
        project = Project.create(tmp_path / "Demo", "Demo")
        project.add_file("b.lua")
        project.get_broadcast("b.lua")  # потрогали, но не меняли
        project.get_receive("b.lua")
        project.save()
        metadata = saved_metadata(tmp_path / "Demo")
        assert metadata["broadcast"] == {} and metadata["receive"] == {}
        assert metadata["monitor_size"] is None and metadata["custom_palette"] == []

    def test_save_sets_the_project_path(self, tmp_path):
        project = Project.new_unsaved("Draft")
        project.save(tmp_path / "somewhere")
        assert project.path == tmp_path / "somewhere"
        assert (tmp_path / "somewhere" / METADATA_FILENAME).exists()

    def test_save_without_path_is_rejected(self):
        with pytest.raises(ValueError, match="не сохранён"):
            Project.new_unsaved("Draft").save()

    def test_open_reads_lua_files_from_folder(self, tmp_path):
        project = Project.open(make_project_dir(tmp_path / "raw", files={"b.lua": "-- b", "a.lua": "-- a"}))
        assert project.name == "raw"  # без project.json — имя папки
        assert project.files == {"a.lua": "-- a", "b.lua": "-- b"}
        assert (project.broadcast, project.receive, project.inputs) == ({}, {}, {})
        assert project.monitor_size is None

    def test_open_empty_folder_gets_a_starter_file_without_writing_it(self, tmp_path):
        folder = tmp_path / "empty"
        folder.mkdir()
        project = Project.open(folder)
        assert project.files == {"main.lua": DEFAULT_LUA_TEMPLATE}
        assert list(folder.iterdir()) == []  # на диске ничего не появлялось

    def test_open_not_a_folder(self, tmp_path):
        with pytest.raises(ValueError, match="не папка"):
            Project.open(tmp_path / "missing")
        file_path = tmp_path / "file.lua"
        file_path.write_text("x", encoding="utf-8")
        with pytest.raises(ValueError, match="не папка"):
            Project.open(file_path)

    def test_open_corrupt_metadata_is_reported_as_value_error(self, tmp_path):
        folder = make_project_dir(tmp_path / "p")
        (folder / METADATA_FILENAME).write_text("{not json", encoding="utf-8")
        with pytest.raises(ValueError):
            Project.open(folder)

    @pytest.mark.parametrize("metadata", [
        {"broadcast": {"main.lua": {"targets": "all", "numbers": [1], "future_field": 1}}},
        {"touchscreen": {"main.lua": {"new_thing": True}}},
        {"receive": []},
        {"receive": {"main.lua": "not a dict"}},
        {"broadcast": {"main.lua": {"targets": 5}}},
        {"custom_palette": "red"},
        {"monitor_size": "96x96"},
        {"monitor_size": [96]},
        {"monitor_size": [96, "x"]},
        {"monitor_size": 96},
        {"monitors": "not a list"},
        {"monitors": [{"width": 0, "height": 96}, {"width": 96, "height": "x"}, "bad"]},
        {"monitor_touchscreen": []},
        {"monitor_touchscreen": {"main.lua::m1": "not a dict", "no_separator": {"enabled": True}}},
        {"name": 7},
    ])
    def test_open_tolerates_unknown_or_mistyped_metadata(self, tmp_path, metadata):
        # Последний проект открывается автоматически при старте — «неудобный»
        # project.json не должен мешать запуску приложения.
        project = Project.open(make_project_dir(tmp_path / "p", metadata=metadata))
        assert project.files == {"main.lua": "function onTick() end\n"}
        assert isinstance(project.name, str)

    def test_open_metadata_that_is_not_an_object(self, tmp_path):
        folder = make_project_dir(tmp_path / "p")
        (folder / METADATA_FILENAME).write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")
        assert Project.open(folder).name == "p"

    def test_open_keeps_known_fields_next_to_unknown_ones(self, tmp_path):
        project = Project.open(make_project_dir(tmp_path / "p", metadata={
            "broadcast": {"main.lua": {"targets": "all", "numbers": [1, 2], "future_field": 1}},
        }))
        assert project.broadcast == {"main.lua": BroadcastConfig("all", [1, 2])}

    def test_valid_monitor_sizes_round_trip(self, tmp_path):
        for size in ([64, 32], (128, 64)):
            project = Project.open(make_project_dir(tmp_path / "p", metadata={"monitor_size": list(size)}))
            assert project.monitor_size == list(size)

    def test_default_template_declares_all_entry_points(self):
        for callback in ("onTick", "onDraw", "httpReply"):
            assert f"function {callback}(" in DEFAULT_LUA_TEMPLATE


class TestMonitors:
    """Несколько мониторов проекта и тачскрин, привязанный к монитору."""

    def test_monitors_round_trip(self, tmp_path):
        project = Project.create(tmp_path / "Demo", "Demo")
        project.monitors = [
            MonitorConfig(id="m1", name="Main", width=96, height=96),
            MonitorConfig(id="m2", name="Aux", width=64, height=32),
        ]
        project.set_monitor_touchscreen("main.lua", "m2", TouchscreenConfig(enabled=True, x_channel=7))
        project.save()

        opened = Project.open(tmp_path / "Demo")
        assert opened.monitors == [
            MonitorConfig(id="m1", name="Main", width=96, height=96),
            MonitorConfig(id="m2", name="Aux", width=64, height=32),
        ]
        assert opened.monitor_size == [96, 96]  # размер первого монитора
        assert opened.get_monitor_touchscreen("main", "m2") == TouchscreenConfig(enabled=True, x_channel=7)
        assert opened.get_monitor_touchscreen("main", "m1") == TouchscreenConfig()

    def test_legacy_monitor_size_migrates_to_single_monitor(self, tmp_path):
        project = Project.open(make_project_dir(
            tmp_path / "p", metadata={"monitor_size": [64, 32]},
        ))
        assert project.monitors == [MonitorConfig(id="monitor_1", name="", width=64, height=32)]
        assert project.monitor_size == [64, 32]

    def test_invalid_monitors_fall_back_to_legacy_size(self, tmp_path):
        metadata = {
            "monitors": [{"width": 0, "height": 96}, {"width": 64, "height": "x"}, "bad", {},
                         {"width": True, "height": 32}],
            "monitor_size": [48, 24],
        }
        project = Project.open(make_project_dir(tmp_path / "p", metadata=metadata))
        assert project.monitors == [MonitorConfig(id="monitor_1", name="", width=48, height=24)]
        assert project.monitor_size == [48, 24]

    def test_invalid_monitors_and_no_legacy_size_leave_project_without_monitors(self, tmp_path):
        project = Project.open(make_project_dir(
            tmp_path / "p", metadata={"monitors": [{"width": -1, "height": 96}], "monitor_size": [96]},
        ))
        assert project.monitors == []
        assert project.monitor_size is None

    def test_invalid_entries_among_valid_monitors_are_skipped(self, tmp_path):
        metadata = {"monitors": [
            {"width": 0, "height": 10},
            {"id": "m1", "name": "Good", "width": 80, "height": 40, "future_field": 1},
            {"id": 5, "width": 20, "height": 20},
            {"id": "m2", "width": 30, "height": 50},
        ]}
        project = Project.open(make_project_dir(tmp_path / "p", metadata=metadata))
        assert project.monitors == [
            MonitorConfig(id="m1", name="Good", width=80, height=40),
            MonitorConfig(id="m2", name="", width=30, height=50),
        ]
        assert project.monitor_size == [80, 40]

    def test_metadata_omits_monitors_when_empty(self, tmp_path):
        project = Project.create(tmp_path / "Demo", "Demo")
        metadata = saved_metadata(tmp_path / "Demo")
        assert "monitors" not in metadata
        assert "monitor_touchscreen" not in metadata
        assert project.monitors == [] and project.monitor_touchscreen == {}

    def test_metadata_includes_monitors_and_monitor_touchscreen_when_present(self, tmp_path):
        project = Project.create(tmp_path / "Demo", "Demo")
        project.monitors = [MonitorConfig(id="m1", name="N", width=96, height=96)]
        project.set_monitor_touchscreen("main.lua", "m1", TouchscreenConfig(enabled=True))
        project.save()
        metadata = saved_metadata(tmp_path / "Demo")
        assert metadata["monitors"] == [{"id": "m1", "name": "N", "width": 96, "height": 96}]
        assert metadata["monitor_touchscreen"]["main.lua::m1"]["enabled"] is True

    def test_monitor_touchscreen_getter_does_not_materialize(self):
        project = Project(name="p", files={"a.lua": ""})
        assert project.get_monitor_touchscreen("a", "m1") == TouchscreenConfig()
        assert project.monitor_touchscreen == {}

    def test_monitor_touchscreen_round_trip_and_disabled_cleanup(self, project):
        touch = TouchscreenConfig(enabled=True, x_channel=6, second_enabled=True, broadcast_screen_size=True)
        project.set_monitor_touchscreen(" main ", "m1", touch)
        assert project.monitor_touchscreen == {"main.lua::m1": touch}
        assert project.get_monitor_touchscreen("main.lua", "m1") == touch
        project.set_monitor_touchscreen("main.lua", "m1", TouchscreenConfig())
        assert "main.lua::m1" not in project.monitor_touchscreen

    def test_partially_enabled_monitor_touchscreen_is_kept(self, project):
        project.set_monitor_touchscreen("main.lua", "m1", TouchscreenConfig(second_enabled=True))
        project.set_monitor_touchscreen("main.lua", "m2", TouchscreenConfig(broadcast_screen_size=True))
        assert set(project.monitor_touchscreen) == {"main.lua::m1", "main.lua::m2"}

    def test_rename_file_moves_monitor_touchscreen(self, project):
        project.set_monitor_touchscreen("main.lua", "m1", TouchscreenConfig(enabled=True))
        project.set_monitor_touchscreen("main.lua", "m2", TouchscreenConfig(enabled=True))
        project.set_monitor_touchscreen("other.lua", "m1", TouchscreenConfig(enabled=True))
        project.add_file("other.lua")
        project.rename_file("main.lua", "renamed.lua")
        assert set(project.monitor_touchscreen) == {
            "renamed.lua::m1", "renamed.lua::m2", "other.lua::m1",
        }
        assert project.monitor_touchscreen["renamed.lua::m2"].enabled is True

    def test_remove_file_drops_only_its_monitor_touchscreen(self, project):
        project.add_file("other.lua")
        project.set_monitor_touchscreen("main.lua", "m1", TouchscreenConfig(enabled=True))
        project.set_monitor_touchscreen("other.lua", "m1", TouchscreenConfig(enabled=True))
        project.remove_file("main.lua")
        assert set(project.monitor_touchscreen) == {"other.lua::m1"}

    def test_remove_monitor_touchscreen_removes_monitor_in_all_files(self, project):
        project.add_file("other.lua")
        project.set_monitor_touchscreen("main.lua", "m1", TouchscreenConfig(enabled=True))
        project.set_monitor_touchscreen("other.lua", "m1", TouchscreenConfig(enabled=True))
        project.set_monitor_touchscreen("other.lua", "m10", TouchscreenConfig(enabled=True))
        project.remove_monitor_touchscreen("m1")
        assert set(project.monitor_touchscreen) == {"other.lua::m10"}

    def test_rename_folder_and_remove_folder_move_monitor_touchscreen(self, tmp_path):
        project = Project.new_unsaved("Demo")
        project.path = tmp_path / "p"
        project.add_file("old/x.lua", "-- x\n")
        project.write_file("old/x.lua")
        project.set_monitor_touchscreen("old/x.lua", "m1", TouchscreenConfig(enabled=True))

        project.rename_folder("old", "new")
        assert set(project.monitor_touchscreen) == {"new/x.lua::m1"}
        project.remove_folder("new")
        assert project.monitor_touchscreen == {}


class TestNestedFolders:
    """Проект — папка с подпапками: имена файлов — относительные пути с "/"."""

    def test_open_reads_nested_files(self, tmp_path):
        folder = make_project_dir(tmp_path / "p", files={"main.lua": "-- root\n"})
        (folder / "sub" / "deep").mkdir(parents=True)
        (folder / "sub" / "helper.lua").write_text("-- helper\n", encoding="utf-8")
        (folder / "sub" / "deep" / "inner.lua").write_text("-- inner\n", encoding="utf-8")
        project = Project.open(folder)
        assert project.list_file_names() == ["main.lua", "sub/deep/inner.lua", "sub/helper.lua"]
        assert project.read_file("sub/helper.lua") == "-- helper\n"
        assert project.read_file("sub/deep/inner.lua") == "-- inner\n"

    def test_write_file_creates_missing_folders(self, tmp_path):
        project = Project.new_unsaved("Demo")
        project.path = tmp_path / "p"
        project.save_file("sub/deep/x.lua", "return 1\n")
        project.write_file("sub/deep/x.lua")
        assert (tmp_path / "p" / "sub" / "deep" / "x.lua").read_text(encoding="utf-8") == "return 1\n"

    def test_add_and_write_nested_file(self, tmp_path):
        project = Project.new_unsaved("Demo")
        project.path = tmp_path / "p"
        assert project.add_file("lib\\util.lua") == "lib/util.lua"  # бэкслэш — тоже разделитель
        project.write_file("lib/util.lua")
        assert (tmp_path / "p" / "lib" / "util.lua").is_file()

    def test_remove_file_prunes_emptied_folders(self, tmp_path):
        project = Project.new_unsaved("Demo")
        project.path = tmp_path / "p"
        project.add_file("sub/inner/x.lua")
        project.write_file("sub/inner/x.lua")
        assert (tmp_path / "p" / "sub" / "inner").is_dir()
        project.remove_file("sub/inner/x.lua")
        assert not (tmp_path / "p" / "sub").exists()  # пустые подпапки ушли

    def test_rename_moves_between_folders_and_prunes(self, tmp_path):
        project = Project.new_unsaved("Demo")
        project.path = tmp_path / "p"
        project.add_file("old/x.lua", "-- x\n")
        project.write_file("old/x.lua")
        assert project.rename_file("old/x.lua", "new/y.lua") == "new/y.lua"
        assert (tmp_path / "p" / "new" / "y.lua").read_text(encoding="utf-8") == "-- x\n"
        assert not (tmp_path / "p" / "old").exists()

    def test_rename_keeps_routing_references(self, tmp_path):
        project = Project.new_unsaved("Demo")
        project.path = tmp_path / "p"
        project.add_file("src/a.lua")
        project.add_file("b.lua")
        project.get_broadcast("b.lua").targets = ["src/a.lua"]
        project.rename_file("src/a.lua", "moved/a.lua")
        assert project.broadcast["b.lua"].targets == ["moved/a.lua"]

    def test_metadata_keys_use_slash_paths(self, tmp_path):
        folder = make_project_dir(tmp_path / "p", files={"main.lua": "-- main\n"})
        (folder / "lib").mkdir()
        (folder / "lib" / "u.lua").write_text("-- u\n", encoding="utf-8")
        (folder / METADATA_FILENAME).write_text(json.dumps({
            "name": "N",
            "broadcast": {"lib/u.lua": {"targets": "all", "numbers": [1]}},
        }), encoding="utf-8")
        project = Project.open(folder)
        assert project.broadcast == {"lib/u.lua": BroadcastConfig("all", [1])}

    def test_open_empty_folder_with_only_subfolders_seeds_main(self, tmp_path):
        folder = make_project_dir(tmp_path / "p", files={})
        (folder / "empty_sub").mkdir()
        project = Project.open(folder)
        assert project.list_file_names() == ["main.lua"]


class TestFolders:
    """Папки проекта: создание (вкл. пустых), переименование, удаление."""

    def test_add_folder_creates_on_disk(self, tmp_path):
        project = Project.new_unsaved("Demo")
        project.path = tmp_path / "p"
        assert project.add_folder("lib/util") == "lib/util"
        assert (tmp_path / "p" / "lib" / "util").is_dir()

    def test_add_folder_rejects_duplicates_and_bad_names(self, tmp_path):
        project = Project.new_unsaved("Demo")
        project.path = tmp_path / "p"
        project.add_folder("lib")
        with pytest.raises(ValueError, match="lib"):
            project.add_folder("lib")
        for bad in ("", "  ", "../escape", "x/../y", "sub.lua"):
            with pytest.raises(ValueError):
                project.add_folder(bad)

    def test_list_folder_paths_includes_empty_and_hidden_are_skipped(self, tmp_path):
        project = Project.new_unsaved("Demo")
        project.path = tmp_path / "p"
        project.save_file("src/a.lua", "-- a\n")
        project.write_file("src/a.lua")
        (project.path / "empty").mkdir()
        (project.path / ".hidden").mkdir()
        assert project.list_folder_paths() == ["empty", "src"]

    def test_list_folder_paths_without_disk(self):
        project = Project.new_unsaved("Demo")
        assert project.list_folder_paths() == []

    def test_rename_folder_moves_disk_and_keys(self, tmp_path):
        project = Project.new_unsaved("Demo")
        project.path = tmp_path / "p"
        project.add_file("old/x.lua", "-- x\n")
        project.write_file("old/x.lua")
        project.dirty.add("old/x.lua")
        project.get_broadcast("old/x.lua").numbers = [1]
        project.inputs["old/x.lua"] = InputsConfig(numbers=[{"channel": 1}])

        assert project.rename_folder("old", "new") == "new"
        assert (tmp_path / "p" / "new" / "x.lua").is_file()
        assert not (tmp_path / "p" / "old").exists()
        assert project.list_file_names() == ["main.lua", "new/x.lua"]
        assert project.dirty == {"new/x.lua"}
        assert project.broadcast["new/x.lua"].numbers == [1]
        assert project.inputs["new/x.lua"].numbers == [{"channel": 1}]

    def test_rename_folder_remaps_routing_references(self, tmp_path):
        project = Project.new_unsaved("Demo")
        project.path = tmp_path / "p"
        project.add_file("src/a.lua")
        project.get_broadcast("main.lua").targets = ["src/a.lua"]
        project.receive["main.lua"] = ReceiveConfig(
            sources=["src/a.lua"], numbers={"src/a.lua": [1]}
        )
        project.rename_folder("src", "moved")
        assert project.broadcast["main.lua"].targets == ["moved/a.lua"]
        assert project.receive["main.lua"].sources == ["moved/a.lua"]
        assert project.receive["main.lua"].numbers == {"moved/a.lua": [1]}

    def test_remove_folder_deletes_disk_and_model(self, tmp_path):
        project = Project.new_unsaved("Demo")  # уже содержит main.lua
        project.path = tmp_path / "p"
        project.add_file("gone/x.lua", "-- x\n")
        project.write_file("gone/x.lua")
        project.broadcast["main.lua"] = BroadcastConfig(["gone/x.lua"])

        removed = project.remove_folder("gone")
        assert removed == ["gone/x.lua"]
        assert project.list_file_names() == ["main.lua"]
        assert not (tmp_path / "p" / "gone").exists()
        # ссылка на удалённый файл в чужих настройках вычищена
        assert project.broadcast["main.lua"].targets == []

    def test_remove_missing_folder_raises(self):
        project = Project.new_unsaved("Demo")
        with pytest.raises(ValueError, match="ghost"):
            project.remove_folder("ghost")

    def test_remove_folder_of_unsaved_project_removes_from_memory(self):
        project = Project.new_unsaved("Demo")
        project.add_file("mem/x.lua", "-- x\n")
        assert project.remove_folder("mem") == ["mem/x.lua"]
        assert project.list_file_names() == ["main.lua"]


class TestDiskErrorsLeaveModelUnchanged:
    """Ошибка на диске (read-only/OneDrive) не должна оставлять модель
    проекта в полуизменённом состоянии: сначала диск, потом память."""

    @staticmethod
    def _deny(*_args, **_kwargs):
        raise PermissionError(13, "Permission denied", "locked")

    def test_remove_file_disk_error_keeps_model(self, tmp_path, monkeypatch):
        from pathlib import Path

        project = Project.open(make_project_dir(tmp_path / "p", files={"a.lua": "1"}))
        monkeypatch.setattr(Path, "unlink", self._deny)
        with pytest.raises(PermissionError):
            project.remove_file("a.lua")
        assert "a.lua" in project.files
        assert (tmp_path / "p" / "a.lua").exists()

    def test_rename_file_disk_error_keeps_model(self, tmp_path, monkeypatch):
        from pathlib import Path

        project = Project.open(make_project_dir(tmp_path / "p", files={"a.lua": "1"}))
        monkeypatch.setattr(Path, "rename", self._deny)
        with pytest.raises(PermissionError):
            project.rename_file("a.lua", "b")
        assert "a.lua" in project.files and "b.lua" not in project.files
        assert (tmp_path / "p" / "a.lua").exists()

    def test_remove_folder_disk_error_keeps_model(self, tmp_path, monkeypatch):
        import shutil

        project = Project.new_unsaved("Demo")
        project.path = tmp_path / "p"
        project.add_file("gone/x.lua", "-- x\n")
        project.write_file("gone/x.lua")
        monkeypatch.setattr(shutil, "rmtree", self._deny)
        with pytest.raises(PermissionError):
            project.remove_folder("gone")
        assert "gone/x.lua" in project.files
        assert (tmp_path / "p" / "gone" / "x.lua").exists()


class TestWriteRetries:
    """Кратковременная блокировка файла (OneDrive/антивирус) снимается
    повтором записи; постоянная ошибка прав доступа пробрасывается."""

    def test_write_file_retries_transient_permission_error(self, tmp_path, monkeypatch):
        import src.project.file_io as file_io_mod

        project = Project(name="p", path=tmp_path, files={"a.lua": "new"})
        original = Path.write_text
        calls = []

        def flaky(self, data, *args, **kwargs):
            calls.append(self)
            if len(calls) < 3:
                raise PermissionError(13, "Permission denied", str(self))
            return original(self, data, *args, **kwargs)

        monkeypatch.setattr(Path, "write_text", flaky)
        monkeypatch.setattr(file_io_mod.time, "sleep", lambda _seconds: None)
        project.write_file("a.lua")
        assert len(calls) == 3
        assert (tmp_path / "a.lua").read_text(encoding="utf-8") == "new"

    def test_write_file_raises_after_retries(self, tmp_path, monkeypatch):
        import src.project.file_io as file_io_mod
        import src.project.project as project_mod

        project = Project(name="p", path=tmp_path, files={"a.lua": "new"})
        target = tmp_path / "a.lua"
        calls = []

        def always_deny(self, data, *args, **kwargs):
            calls.append(self)
            raise PermissionError(13, "Permission denied", str(self))

        monkeypatch.setattr(Path, "write_text", always_deny)
        monkeypatch.setattr(file_io_mod.time, "sleep", lambda _seconds: None)
        with pytest.raises(PermissionError):
            project.write_file("a.lua")
        assert len([path for path in calls if path == target]) == project_mod.WRITE_RETRY_ATTEMPTS

    def test_save_retries_transient_permission_error(self, tmp_path, monkeypatch):
        import src.project.file_io as file_io_mod

        project = Project(name="p", path=tmp_path, files={"a.lua": "1"})
        original = Path.write_text
        calls = []

        def flaky(self, data, *args, **kwargs):
            calls.append(self)
            if len(calls) < 2:
                raise PermissionError(13, "Permission denied", str(self))
            return original(self, data, *args, **kwargs)

        monkeypatch.setattr(Path, "write_text", flaky)
        monkeypatch.setattr(file_io_mod.time, "sleep", lambda _seconds: None)
        project.save()
        assert len(calls) == 2
        assert (tmp_path / "project.json").exists()

    def test_write_file_falls_back_to_temp_replace(self, tmp_path, monkeypatch):
        import src.project.file_io as file_io_mod

        project = Project(name="p", path=tmp_path, files={"a.lua": "new"})
        target = tmp_path / "a.lua"
        original = Path.write_text

        def deny_target(self, data, *args, **kwargs):
            if self == target:
                raise PermissionError(13, "Permission denied", str(self))
            return original(self, data, *args, **kwargs)

        monkeypatch.setattr(Path, "write_text", deny_target)
        monkeypatch.setattr(file_io_mod.time, "sleep", lambda _seconds: None)
        project.write_file("a.lua")
        assert target.read_text(encoding="utf-8") == "new"
        assert not (tmp_path / ".a.lua.tmp").exists()
