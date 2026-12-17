"""Интеграция MainWindow: открытие проекта, запуск/пауза/стоп симуляции, файлы."""

from pathlib import Path

import pytest
from PyQt6.QtWidgets import QMessageBox

from conftest import make_project_dir

PRINT_SCRIPT = """
function onTick()
    output.setNumber(1, 42)
    print("hello")
end
"""

BROKEN_SCRIPT = "function onTick() this is not lua end"


def console_text(window) -> str:
    return window.console_dock.all_text()


class TestProjectLifecycle:
    def test_open_project_loads_first_file(self, main_window, tmp_path):
        path = make_project_dir(tmp_path / "proj", files={"main.lua": PRINT_SCRIPT, "other.lua": "x = 1\n"})
        assert main_window._open_project_path(path) is True
        assert main_window.current_file_name == "main.lua"
        assert main_window.editor_dock.editor.toPlainText() == PRINT_SCRIPT
        assert main_window.project.list_file_names() == ["main.lua", "other.lua"]

    def test_open_project_without_files_seeds_default(self, main_window, tmp_path):
        # Пустая папка -> проект создаёт стартовый main.lua с шаблоном
        # (см. Project.open: «проект никогда не бывает без файлов»).
        path = make_project_dir(tmp_path / "empty", files={})
        assert main_window._open_project_path(path) is True
        assert main_window.current_file_name == "main.lua"
        assert main_window.editor_dock.editor.toPlainText().strip()

    def test_open_missing_project_keeps_previous(self, main_window, tmp_path):
        good = make_project_dir(tmp_path / "good", files={"main.lua": "x = 1\n"})
        assert main_window._open_project_path(good)
        assert main_window._open_project_path(tmp_path / "ghost", silent=True) is False
        assert main_window.project is not None and main_window.current_file_name == "main.lua"

    def test_add_file_via_dialog(self, main_window, tmp_path, dialog_stubs):
        path = make_project_dir(tmp_path / "proj")
        main_window._open_project_path(path)
        dialog_stubs.text_input = ("extra.lua", True)
        main_window._add_file_to_project()
        assert "extra.lua" in main_window.project.list_file_names()
        assert main_window.current_file_name == "extra.lua"
        assert (path / "extra.lua").is_file()

    def test_duplicate_file_is_rejected(self, main_window, tmp_path, dialog_stubs):
        path = make_project_dir(tmp_path / "proj")
        main_window._open_project_path(path)
        dialog_stubs.text_input = ("main.lua", True)
        main_window._add_file_to_project()
        assert main_window.project.list_file_names() == ["main.lua"]
        assert dialog_stubs.messages  # предупреждение показано


class TestSimulation:
    @pytest.fixture
    def window(self, main_window, tmp_path):
        path = make_project_dir(tmp_path / "sim", files={"main.lua": PRINT_SCRIPT})
        assert main_window._open_project_path(path)
        return main_window

    def test_run_writes_output_and_prints(self, window):
        assert window._network is None
        window.run_button.setChecked(True)
        assert window._network is not None
        assert window.run_button.isChecked()
        assert window.pause_button.isEnabled()
        assert window._sim_timer.isActive()

        window._simulation_tick()
        window._simulation_tick()
        # output.setNumber(1, 42): канал 1 (0-индекс 0) записан -> карточка
        assert 0 in window.output_dock._number_cards
        assert window.output_dock._number_cards[0]._output_value_label.text() == "42"
        assert "hello" in console_text(window)

    def test_stop_resets_everything(self, window):
        window.run_button.setChecked(True)
        window._simulation_tick()
        window.run_button.setChecked(False)
        assert window._network is None
        assert not window.run_button.isChecked()
        assert not window._sim_timer.isActive()
        assert not window.pause_button.isEnabled()

    def test_pause_freezes_the_timer(self, window):
        window.run_button.setChecked(True)
        window.pause_button.setChecked(True)
        assert not window._sim_timer.isActive()
        window.pause_button.setChecked(False)
        assert window._sim_timer.isActive()

    def test_broken_file_never_starts(self, window, tmp_path):
        broken = make_project_dir(tmp_path / "broken", files={"main.lua": BROKEN_SCRIPT})
        assert window._open_project_path(broken)
        window.run_button.setChecked(True)
        assert window._network is None
        assert not window.run_button.isChecked()
        assert "error" in console_text(window).lower()

    def test_close_after_simulation_is_clean(self, window, dialog_stubs):
        dialog_stubs.question_answer = QMessageBox.StandardButton.Discard
        window.run_button.setChecked(True)
        window._simulation_tick()
        window.run_button.setChecked(False)
        window.close()  # не падает и не зависает — регрессия exit-крэшей


class TestConsoleTabs:
    """Вкладки консоли: Terminal для системных сообщений, отдельные вкладки
    для запущенных lua-скриптов; вкладки живут до перезапуска."""

    def test_simulation_creates_script_console_tabs(self, main_window, tmp_path):
        path = make_project_dir(
            tmp_path / "proj", files={"main.lua": PRINT_SCRIPT, "other.lua": "x = 1\n"}
        )
        assert main_window._open_project_path(path)
        main_window.run_button.setChecked(True)
        assert main_window.console_dock.tab_names() == ["Terminal", "main.lua", "other.lua"]
        main_window.run_button.setChecked(False)
        # Вкладки сохраняются после остановки и переиспользуются при повторном запуске.
        assert main_window.console_dock.tab_names() == ["Terminal", "main.lua", "other.lua"]
        main_window.run_button.setChecked(True)
        assert main_window.console_dock.tab_names() == ["Terminal", "main.lua", "other.lua"]

    def test_script_print_goes_to_script_tab_and_system_to_terminal(self, main_window, tmp_path):
        path = make_project_dir(tmp_path / "proj", files={"main.lua": PRINT_SCRIPT})
        assert main_window._open_project_path(path)
        main_window.run_button.setChecked(True)
        main_window._simulation_tick()
        assert "hello" in main_window.console_dock.tab_text("main.lua")
        assert "hello" not in main_window.console_dock.tab_text("Terminal")
        assert "Симуляция запущена" in main_window.console_dock.tab_text("Terminal")

    def test_selected_scripts_only_get_tabs(self, main_window, tmp_path):
        path = make_project_dir(
            tmp_path / "proj", files={"main.lua": PRINT_SCRIPT, "other.lua": "x = 1\n"}
        )
        assert main_window._open_project_path(path)
        main_window.run_options_button.set_value(["main.lua"])
        main_window.run_button.setChecked(True)
        assert main_window.console_dock.tab_names() == ["Terminal", "main.lua"]

    def test_script_error_goes_to_script_tab(self, main_window, tmp_path):
        path = make_project_dir(tmp_path / "proj", files={"main.lua": BROKEN_SCRIPT})
        assert main_window._open_project_path(path)
        main_window.run_button.setChecked(True)
        assert "error" in main_window.console_dock.tab_text("main.lua").lower()

    def test_system_messages_go_to_terminal(self, main_window, tmp_path):
        path = make_project_dir(tmp_path / "proj", files={"main.lua": PRINT_SCRIPT})
        assert main_window._open_project_path(path)
        main_window.run_button.setChecked(True)
        assert "Симуляция запущена" in main_window.console_dock.tab_text("Terminal")
        main_window.run_button.setChecked(False)
        assert "Симуляция остановлена" in main_window.console_dock.tab_text("Terminal")


class TestExternalReload:
    """Автообновление файлов, изменённых внешним редактором."""

    @pytest.fixture
    def project_dir(self, tmp_path):
        path = tmp_path / "proj"
        (path / "sub").mkdir(parents=True)
        (path / "aaa.lua").write_text("-- aaa original\n", encoding="utf-8")
        (path / "sub" / "zzz.lua").write_text("-- zzz\n", encoding="utf-8")
        return path

    def test_opened_project_sets_disk_snapshot(self, main_window, project_dir):
        main_window._open_project_path(project_dir)
        assert set(main_window._disk_state) == {"aaa.lua", "sub/zzz.lua"}

    def test_external_edit_of_current_file_reloads_editor(self, main_window, project_dir):
        assert main_window._open_project_path(project_dir)
        assert main_window.current_file_name == "aaa.lua"
        (project_dir / "aaa.lua").write_text("-- aaa changed externally\n", encoding="utf-8")

        editor = main_window.editor_dock.editor
        cursor = editor.textCursor()
        cursor.setPosition(5)
        editor.setTextCursor(cursor)

        main_window._scan_external_changes()

        assert editor.toPlainText() == "-- aaa changed externally\n"
        assert editor.textCursor().position() == 5  # курсор остался на месте
        assert "изменён" in console_text(main_window)

    def test_external_edit_of_dirty_file_is_not_lost(self, main_window, project_dir):
        assert main_window._open_project_path(project_dir)
        main_window.editor_dock.editor.setPlainText("-- user is typing\n")
        (project_dir / "aaa.lua").write_text("-- external version\n", encoding="utf-8")

        main_window._scan_external_changes()

        assert main_window.editor_dock.editor.toPlainText() == "-- user is typing\n"
        assert "несохранённые" in console_text(main_window)

    def test_external_edit_of_background_tab_updates_memory(self, main_window, project_dir):
        assert main_window._open_project_path(project_dir)
        main_window._open_file("sub/zzz.lua")  # zzz теперь текущая, aaa — фоновая
        (project_dir / "aaa.lua").write_text("-- aaa changed\n", encoding="utf-8")
        main_window._scan_external_changes()
        assert main_window.project.files["aaa.lua"] == "-- aaa changed\n"
        main_window._open_file("aaa.lua")  # вкладка перечиталась из памяти
        assert main_window.editor_dock.editor.toPlainText() == "-- aaa changed\n"

    def test_external_new_file_joins_the_project(self, main_window, project_dir):
        assert main_window._open_project_path(project_dir)
        (project_dir / "new_from_disk.lua").write_text("-- new\n", encoding="utf-8")
        main_window._scan_external_changes()
        assert "new_from_disk.lua" in main_window.project.list_file_names()
        assert main_window.project.files["new_from_disk.lua"] == "-- new\n"

    def test_external_delete_removes_file_and_tab(self, main_window, project_dir):
        assert main_window._open_project_path(project_dir)
        main_window._open_file("sub/zzz.lua")
        assert "sub/zzz.lua" in main_window._open_tabs
        (project_dir / "sub" / "zzz.lua").unlink()
        main_window._scan_external_changes()
        assert "sub/zzz.lua" not in main_window.project.files
        assert "sub/zzz.lua" not in main_window._open_tabs

    def test_external_delete_of_dirty_file_keeps_tab(self, main_window, project_dir):
        assert main_window._open_project_path(project_dir)
        main_window._open_file("sub/zzz.lua")
        main_window.editor_dock.editor.setPlainText("-- unsaved\n")
        (project_dir / "sub" / "zzz.lua").unlink()
        main_window._scan_external_changes()
        assert "sub/zzz.lua" in main_window.project.files
        assert "sub/zzz.lua" in main_window._open_tabs
        assert "вкладка оставлена" in console_text(main_window)

    def test_own_save_is_not_reported_as_external(self, main_window, project_dir):
        assert main_window._open_project_path(project_dir)
        main_window.editor_dock.editor.setPlainText("-- saved from IDE\n")
        main_window._save_current_file()
        before = console_text(main_window)
        main_window._scan_external_changes()
        main_window._scan_external_changes()
        assert "изменён" not in console_text(main_window).replace(before, "")

    def test_external_new_file_in_subfolder_shows_in_tree(self, main_window, project_dir):
        assert main_window._open_project_path(project_dir)
        (project_dir / "sub" / "added_outside.lua").write_text("-- outside\n", encoding="utf-8")
        main_window._scan_external_changes()
        assert "sub/added_outside.lua" in main_window.project.list_file_names()
        tree = main_window.project_tree_dock.tree

        def walk(item):
            yield item
            for index in range(item.childCount()):
                yield from walk(item.child(index))

        sub = next(item for item in walk(tree.invisibleRootItem())
                   if item.data(0, 0x0100 + 1) == "sub")
        child_names = {sub.child(i).data(0, 0x0100) for i in range(sub.childCount())}
        assert child_names == {"sub/zzz.lua", "sub/added_outside.lua"}


class TestAddFileToFolder:
    def test_folder_prefix_reaches_the_dialog(self, main_window, tmp_path, dialog_stubs, monkeypatch):
        from PyQt6.QtWidgets import QInputDialog

        path = make_project_dir(tmp_path / "proj")
        main_window._open_project_path(path)
        captured = []
        # Как реальный пользователь: диалог префиллится «sub/deep/», к нему
        # дописано имя файла.
        monkeypatch.setattr(
            QInputDialog, "getText",
            lambda *args, text="", **kwargs: (captured.append(text) or ("sub/deep/extra.lua", True)),
        )
        main_window._add_file_to_project("sub/deep")
        assert captured == ["sub/deep/"]
        assert main_window.current_file_name == "sub/deep/extra.lua"
        assert (path / "sub" / "deep" / "extra.lua").is_file()

    def test_no_folder_means_root_prefix(self, main_window, tmp_path, dialog_stubs, monkeypatch):
        from PyQt6.QtWidgets import QInputDialog

        path = make_project_dir(tmp_path / "proj")
        main_window._open_project_path(path)
        captured = []
        monkeypatch.setattr(
            QInputDialog, "getText",
            lambda *args, text="", **kwargs: (captured.append(text) or ("root.lua", True)),
        )
        main_window._add_file_to_project()
        assert captured == [""]


class TestTreeToggleShortcut:
    def test_ctrl_b_is_bound_to_the_tree_dock(self, main_window):
        action = main_window.project_tree_dock.toggleViewAction()
        assert action.shortcut().toString() == "Ctrl+B"

    def test_ctrl_b_toggles_the_dock(self, main_window, qapp):
        main_window.show()
        qapp.processEvents()  # иначе toggleViewAction ещё не синхронизирован с видимостью
        action = main_window.project_tree_dock.toggleViewAction()
        assert action.isChecked()
        action.trigger()
        qapp.processEvents()
        assert main_window.project_tree_dock.isHidden()
        action.trigger()
        qapp.processEvents()
        assert not main_window.project_tree_dock.isHidden()


class TestDockCloseRegression:
    """Регрессия: закрытие любого дока (в т.ч. дерева проекта) не роняет
    приложение; после этого окно закрывается штатно."""

    def test_closing_every_dock_is_survivable(self, main_window, tmp_path, qapp):
        path = make_project_dir(tmp_path / "proj")
        main_window._open_project_path(path)
        for dock in list(main_window._docks):
            dock.close()
            qapp.processEvents()
        assert main_window.project_tree_dock.isHidden()

    def test_close_tree_dock_then_close_window(self, main_window, tmp_path, qapp, dialog_stubs):
        from PyQt6.QtWidgets import QMessageBox

        path = make_project_dir(tmp_path / "proj")
        main_window._open_project_path(path)
        main_window.project_tree_dock.close()
        qapp.processEvents()
        dialog_stubs.question_answer = QMessageBox.StandardButton.Discard
        main_window.close()  # не падает и не зависает
        qapp.processEvents()


class TestFolderHandlers:
    """Папки в браузере проекта: добавление, переименование, удаление."""

    def test_add_folder_creates_disk_dir(self, main_window, tmp_path, dialog_stubs, monkeypatch):
        from PyQt6.QtWidgets import QInputDialog

        path = make_project_dir(tmp_path / "proj")
        main_window._open_project_path(path)
        monkeypatch.setattr(
            QInputDialog, "getText",
            lambda *args, text="", **kwargs: ("lib/util", True),
        )
        main_window._add_folder_to_project()
        assert (path / "lib" / "util").is_dir()
        # папка видна в дереве (вкл. пустые — из list_folder_paths)
        tree = main_window.project_tree_dock.tree
        root = tree.topLevelItem(0)
        rows = [root.child(i).text(0) for i in range(root.childCount())]
        assert "lib" in rows

    def test_rename_folder_moves_open_tabs(self, main_window, tmp_path, dialog_stubs, monkeypatch):
        from PyQt6.QtWidgets import QInputDialog

        path = tmp_path / "proj"
        (path / "old").mkdir(parents=True)
        (path / "old" / "x.lua").write_text("-- x\n", encoding="utf-8")
        (path / "main.lua").write_text("function onTick() end\n", encoding="utf-8")
        main_window._open_project_path(path)
        main_window._open_file("old/x.lua")
        assert "old/x.lua" in main_window._open_tabs

        monkeypatch.setattr(
            QInputDialog, "getText",
            lambda *args, text="", **kwargs: ("new", True),
        )
        main_window._rename_folder_in_project("old")
        assert "new/x.lua" in main_window._open_tabs
        assert main_window.current_file_name == "new/x.lua"
        assert main_window.editor_dock.editor.toPlainText() == "-- x\n"
        assert "old/x.lua" not in main_window.project.list_file_names()

    def test_remove_folder_closes_its_tabs(self, main_window, tmp_path, dialog_stubs):
        from PyQt6.QtWidgets import QMessageBox

        path = tmp_path / "proj"
        (path / "gone").mkdir(parents=True)
        (path / "gone" / "x.lua").write_text("-- x\n", encoding="utf-8")
        (path / "main.lua").write_text("function onTick() end\n", encoding="utf-8")
        main_window._open_project_path(path)
        main_window._open_file("gone/x.lua")
        dialog_stubs.question_answer = QMessageBox.StandardButton.Yes

        main_window._remove_folder_from_project("gone")
        assert "gone/x.lua" not in main_window.project.list_file_names()
        assert "gone/x.lua" not in main_window._open_tabs
        assert not (path / "gone").exists()


class TestTabCloseButtonSide:
    """Крестик закрытия вкладки редактора — ПОСЛЕ названия файла."""

    def test_close_button_is_on_the_right_side(self):
        from PyQt6.QtWidgets import QTabBar, QTabWidget

        from src.ui.file_tabs import FileTabs

        container = QTabWidget()
        tabs = FileTabs()
        container.setTabBar(tabs)
        tabs.addTab("a.lua")
        tabs.addTab("b.lua")
        for index in range(tabs.count()):
            assert tabs.tabButton(index, QTabBar.ButtonPosition.LeftSide) is None
            assert tabs.tabButton(index, QTabBar.ButtonPosition.RightSide) is not None


class TestSaveErrors:
    """Ошибка записи project.json (OneDrive/read-only) не должна ронять
    приложение — особенно при запуске, когда размер монитора загружается
    программно и раньше вызывал project.save()."""

    def _project_dir(self, tmp_path):
        return make_project_dir(tmp_path / "proj", files={"main.lua": "x = 1\n"})

    @staticmethod
    def _deny_writes(monkeypatch, *, only: set[Path] | None = None):
        import src.ui.main_window as main_window_mod

        original = main_window_mod.write_text_with_retry
        calls: list[Path] = []

        def deny(path, text):
            calls.append(path)
            if only is None or path in only:
                raise PermissionError(13, "Permission denied", str(path))
            return original(path, text)

        monkeypatch.setattr(main_window_mod, "write_text_with_retry", deny)
        return calls

    def test_open_project_does_not_save_metadata_during_load(self, main_window, tmp_path, monkeypatch):
        path = self._project_dir(tmp_path)
        calls = self._deny_writes(monkeypatch)
        assert main_window._open_project_path(path) is True
        assert calls == []
        assert main_window._loading_project is False

    def test_monitor_size_save_failure_is_reported_not_raised(
        self, main_window, tmp_path, monkeypatch, dialog_stubs
    ):
        path = self._project_dir(tmp_path)
        assert main_window._open_project_path(path)
        self._deny_writes(monkeypatch)
        main_window._on_monitor_size_changed(192, 96)
        assert main_window.project.monitor_size == [192, 96]
        assert dialog_stubs.messages
        assert "Не удалось сохранить проект" in dialog_stubs.messages[-1]
        assert "Permission denied" in dialog_stubs.messages[-1]
        assert main_window._elevation_declined is True

    def test_monitor_size_change_saves_metadata_when_writable(self, main_window, tmp_path):
        import json

        path = self._project_dir(tmp_path)
        assert main_window._open_project_path(path)
        main_window._on_monitor_size_changed(192, 96)
        data = json.loads((path / "project.json").read_text(encoding="utf-8"))
        assert data["monitor_size"] == [192, 96]

    def test_palette_save_failure_is_reported_not_raised(
        self, main_window, tmp_path, monkeypatch, dialog_stubs
    ):
        path = self._project_dir(tmp_path)
        assert main_window._open_project_path(path)
        self._deny_writes(monkeypatch)
        main_window._on_custom_palette_changed(["#112233"])
        assert main_window.project.custom_palette == ["#112233"]
        assert dialog_stubs.messages
        assert "Не удалось сохранить проект" in dialog_stubs.messages[-1]

    def test_save_current_file_reports_metadata_write_error(
        self, main_window, tmp_path, monkeypatch, dialog_stubs
    ):
        path = self._project_dir(tmp_path)
        assert main_window._open_project_path(path)
        main_window.editor_dock.editor.setPlainText("x = 2\n")
        self._deny_writes(monkeypatch, only={path / "project.json"})
        main_window._save_current_file()
        assert (path / "main.lua").read_text(encoding="utf-8") == "x = 2\n"
        assert dialog_stubs.messages
        assert "Не удалось сохранить проект" in dialog_stubs.messages[-1]

    def test_save_project_reports_write_error(
        self, main_window, tmp_path, monkeypatch, dialog_stubs
    ):
        path = self._project_dir(tmp_path)
        assert main_window._open_project_path(path)
        self._deny_writes(monkeypatch)
        assert main_window._save_project() is False
        assert dialog_stubs.messages
        assert "Не удалось сохранить проект" in dialog_stubs.messages[-1]

    def test_save_current_file_requests_elevation_and_retries(
        self, main_window, tmp_path, monkeypatch, dialog_stubs
    ):
        import src.ui.main_window as main_window_mod
        from PyQt6.QtWidgets import QMessageBox

        path = self._project_dir(tmp_path)
        assert main_window._open_project_path(path)
        main_window.editor_dock.editor.setPlainText("x = 2\n")
        self._deny_writes(monkeypatch)
        dialog_stubs.question_answer = QMessageBox.StandardButton.Yes
        elevated_files: list[tuple[Path, str]] = []

        def fake_elevated(files, root=None):
            elevated_files.extend(files)
            for target, content in files:
                target.write_text(content, encoding="utf-8")
            return True, ""

        monkeypatch.setattr(main_window_mod, "run_elevated_write", fake_elevated)
        main_window._save_current_file()
        assert elevated_files
        assert (path / "main.lua").read_text(encoding="utf-8") == "x = 2\n"
        assert (path / "project.json").exists()
        assert main_window.project.dirty == set()
        assert dialog_stubs.messages == []

    def test_save_current_file_elevation_declined_shows_warning(
        self, main_window, tmp_path, monkeypatch, dialog_stubs
    ):
        import src.ui.main_window as main_window_mod
        from PyQt6.QtWidgets import QMessageBox

        path = self._project_dir(tmp_path)
        assert main_window._open_project_path(path)
        main_window.editor_dock.editor.setPlainText("x = 2\n")
        self._deny_writes(monkeypatch)
        dialog_stubs.question_answer = QMessageBox.StandardButton.No

        def unexpected_elevated(_files, root=None):
            raise AssertionError("elevated helper must not be called when declined")

        monkeypatch.setattr(main_window_mod, "run_elevated_write", unexpected_elevated)
        main_window._save_current_file()
        assert (path / "main.lua").read_text(encoding="utf-8") == "x = 1\n"
        assert dialog_stubs.messages
        assert "Не удалось сохранить проект" in dialog_stubs.messages[-1]

    def test_save_current_file_elevation_cancelled_shows_warning(
        self, main_window, tmp_path, monkeypatch, dialog_stubs
    ):
        import src.ui.main_window as main_window_mod
        from PyQt6.QtWidgets import QMessageBox

        path = self._project_dir(tmp_path)
        assert main_window._open_project_path(path)
        main_window.editor_dock.editor.setPlainText("x = 2\n")
        self._deny_writes(monkeypatch)
        dialog_stubs.question_answer = QMessageBox.StandardButton.Yes
        monkeypatch.setattr(
            main_window_mod,
            "run_elevated_write",
            lambda _files, root=None: (False, "Запрос прав администратора отменён."),
        )
        main_window._save_current_file()
        assert dialog_stubs.messages
        assert "отменён" in dialog_stubs.messages[-1]

    def test_rename_file_disk_error_is_reported_not_raised(
        self, main_window, tmp_path, monkeypatch, dialog_stubs
    ):
        from pathlib import Path
        from PyQt6.QtWidgets import QInputDialog

        path = self._project_dir(tmp_path)
        assert main_window._open_project_path(path)
        monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("renamed.lua", True))

        def deny(*_args, **_kwargs):
            raise PermissionError(13, "Permission denied", "locked")

        monkeypatch.setattr(Path, "rename", deny)
        main_window._rename_file_in_project("main.lua")
        assert "main.lua" in main_window.project.files
        assert dialog_stubs.messages

    def test_remove_file_disk_error_is_reported_not_raised(
        self, main_window, tmp_path, monkeypatch, dialog_stubs
    ):
        from pathlib import Path
        from PyQt6.QtWidgets import QMessageBox

        path = self._project_dir(tmp_path)
        assert main_window._open_project_path(path)
        dialog_stubs.question_answer = QMessageBox.StandardButton.Yes

        def deny(*_args, **_kwargs):
            raise PermissionError(13, "Permission denied", "locked")

        monkeypatch.setattr(Path, "unlink", deny)
        main_window._remove_file_from_project("main.lua")
        assert "main.lua" in main_window.project.files
        assert dialog_stubs.messages


class TestFileStatusBadges:
    def test_running_files_are_green_and_stop_returns_them_grey(self, main_window, tmp_path):
        from src.modules.project_tree_dock import STATUS_IDLE, STATUS_RUNNING

        path = make_project_dir(tmp_path / "proj", files={"main.lua": PRINT_SCRIPT})
        assert main_window._open_project_path(path)
        main_window.run_button.setChecked(True)
        assert main_window._file_statuses.get("main.lua") == STATUS_RUNNING
        main_window.run_button.setChecked(False)
        assert main_window._file_statuses.get("main.lua") is None
        item = main_window.project_tree_dock._file_items["main.lua"]
        assert item.data(0, 0x0100 + 5) == STATUS_IDLE

    def test_broken_file_is_marked_red(self, main_window, tmp_path):
        from src.modules.project_tree_dock import STATUS_ERROR

        path = make_project_dir(tmp_path / "broken", files={"main.lua": BROKEN_SCRIPT})
        assert main_window._open_project_path(path)
        main_window.run_button.setChecked(True)
        assert main_window._file_statuses.get("main.lua") == STATUS_ERROR
        item = main_window.project_tree_dock._file_items["main.lua"]
        assert item.data(0, 0x0100 + 5) == STATUS_ERROR

    def test_runtime_error_marks_file_red(self, main_window, tmp_path):
        from src.modules.project_tree_dock import STATUS_ERROR, STATUS_RUNNING

        script = "function onTick()\n    error(\"boom\")\nend\n"
        path = make_project_dir(tmp_path / "runtime", files={"main.lua": script})
        assert main_window._open_project_path(path)
        main_window.run_button.setChecked(True)
        assert main_window._file_statuses.get("main.lua") == STATUS_RUNNING
        main_window._simulation_tick()
        assert main_window._file_statuses.get("main.lua") == STATUS_ERROR
        item = main_window.project_tree_dock._file_items["main.lua"]
        assert item.data(0, 0x0100 + 5) == STATUS_ERROR

    def test_opening_another_project_resets_statuses(self, main_window, tmp_path):
        path = make_project_dir(tmp_path / "broken", files={"main.lua": BROKEN_SCRIPT})
        assert main_window._open_project_path(path)
        main_window.run_button.setChecked(True)
        assert main_window._file_statuses
        good = make_project_dir(tmp_path / "good", files={"main.lua": PRINT_SCRIPT})
        assert main_window._open_project_path(good)
        assert main_window._file_statuses == {}


class TestVersionBadgeAndUpdates:
    def test_badge_shows_current_version_and_fixed_width(self, main_window):
        from src.version import APP_VERSION

        assert main_window.version_badge.objectName() == "versionBadge"
        assert main_window.version_badge.text() == f"v{APP_VERSION}"
        assert main_window.version_badge.width() == 70
        assert main_window.version_badge.height() == 30
        assert main_window.version_update_badge.objectName() == "versionUpdateBadge"
        assert main_window.version_update_badge.isAncestorOf(main_window.version_badge)
        assert main_window.version_update_badge.isAncestorOf(main_window.update_button)

    def test_version_badge_is_left_of_tps_counter(self, main_window, qapp):
        from PyQt6.QtCore import QPoint

        main_window.show()
        qapp.processEvents()
        badge_x = main_window.version_update_badge.mapTo(main_window.toolbar, QPoint(0, 0)).x()
        speed_x = main_window.speed_badge.mapTo(main_window.toolbar, QPoint(0, 0)).x()
        assert badge_x < speed_x

    def test_update_button_hidden_initially_and_styled(self, main_window):
        from src.ui.main_window import ICON_DOWNLOAD

        assert main_window.update_button.objectName() == "updateButton"
        assert main_window.update_button.text() == "Обновить"
        assert main_window.update_button.minimumWidth() == 70
        assert main_window.update_button.height() == 30
        assert not main_window.update_button.icon().isNull()
        assert ICON_DOWNLOAD.is_file()
        assert main_window.update_button.isHidden()
        assert main_window.version_update_badge_action.isVisible() is True

    def test_available_update_replaces_badge_with_button(self, main_window):
        from src.updater import UpdateInfo

        import src.updater as updater_mod

        info = UpdateInfo("2.0.0", "v2.0.0", "https://example.com/setup.exe", "https://example.com/rel")
        main_window._on_update_checked(info)
        assert main_window._update_info is info
        assert main_window.version_update_badge_action.isVisible()
        assert not main_window.version_badge.isHidden()
        assert not main_window.update_button.isHidden()
        assert "2.0.0" in main_window.update_button.toolTip()
        assert main_window.update_button.width() >= 70

    def test_up_to_date_manual_check_informs_user(self, main_window, dialog_stubs):
        import src.updater as updater_mod

        main_window._update_check_manual = True
        main_window._on_update_checked(None)
        assert main_window.version_update_badge_action.isVisible()
        assert not main_window.version_badge.isHidden()
        assert main_window.update_button.isHidden()
        assert dialog_stubs.messages and "последняя версия" in dialog_stubs.messages[-1]
        # автоматическая проверка (manual=False) молча обновляет подсказку
        dialog_stubs.messages.clear()
        main_window._update_check_manual = False
        main_window._on_update_checked(None)
        assert dialog_stubs.messages == []
        assert main_window.update_button.isHidden()

    def test_check_failure_is_silent_on_auto_and_reported_on_manual(self, main_window, dialog_stubs):
        main_window._update_check_manual = False
        main_window._on_update_check_failed("no network")
        assert dialog_stubs.messages == []
        assert main_window._update_check_running is False
        main_window._update_check_manual = True
        main_window._on_update_check_failed("no network")
        assert dialog_stubs.messages and "no network" in dialog_stubs.messages[-1]
        assert main_window.update_button.isHidden()

    def test_start_update_check_schedules_single_shot(self, main_window):
        from src.ui.main_window import UPDATE_CHECK_DELAY_MS

        assert not hasattr(main_window, "_update_check_timer")
        main_window.start_update_check()
        timer = main_window._update_check_timer
        assert timer.isSingleShot()
        assert timer.interval() == UPDATE_CHECK_DELAY_MS
        assert timer.isActive()
        timer.stop()

    def test_check_runs_in_background_and_updates_ui(self, main_window, monkeypatch):
        import src.updater as updater_mod
        from src.updater import UpdateInfo

        info = UpdateInfo("3.0.0", "v3.0.0", "https://example.com/setup.exe", "https://example.com/rel")
        checked = []
        main_window.updateChecked.connect(checked.append)
        monkeypatch.setattr(updater_mod, "check_for_update", lambda: info)
        main_window._check_for_updates(manual=True)
        # worker — фоновый поток; ждём, пока сигнал дойдёт до UI-потока
        import time
        deadline = time.monotonic() + 5
        while not checked and time.monotonic() < deadline:
            from PyQt6.QtWidgets import QApplication
            QApplication.processEvents()
            time.sleep(0.01)
        assert checked == [info]
        assert main_window._update_check_running is False

    def test_click_without_installer_opens_release_page(self, main_window, monkeypatch):
        from PyQt6.QtGui import QDesktopServices
        from src.updater import UpdateInfo

        opened = []
        monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
        info = UpdateInfo("4.0.0", "v4.0.0", None, "https://example.com/rel")
        main_window._update_info = info
        main_window._on_update_clicked()
        assert opened == ["https://example.com/rel"]

    def test_click_with_installer_downloads_and_launches_when_done(self, main_window, monkeypatch, dialog_stubs, tmp_path):
        import src.updater as updater_mod
        from src.updater import UpdateInfo
        from PyQt6.QtWidgets import QApplication
        import time

        info = UpdateInfo("5.0.0", "v5.0.0", "https://example.com/setup.exe", "https://example.com/rel")
        main_window._update_info = info
        installer = tmp_path / "setup.exe"
        installer.write_bytes(b"x")
        launched = []
        monkeypatch.setattr(updater_mod, "download_installer", lambda _info: installer)
        monkeypatch.setattr(updater_mod, "launch_installer", lambda path: launched.append(str(path)) or True)
        main_window._on_update_clicked()
        assert main_window._update_downloading is True
        assert not main_window.update_button.isEnabled()
        deadline = time.monotonic() + 5
        while main_window._update_downloading and time.monotonic() < deadline:
            QApplication.processEvents()
            time.sleep(0.01)
        assert main_window._update_downloading is False
        assert launched == [str(installer)]
        assert main_window.update_button.isEnabled()
        assert main_window.update_button.text() == "Обновить"
        assert dialog_stubs.messages and "установщик" in dialog_stubs.messages[-1].lower()

    def test_download_failure_restores_button_and_warns(self, main_window, dialog_stubs):
        main_window._update_downloading = True
        main_window.update_button.setEnabled(False)
        main_window.update_button.setText("Загрузка…")
        main_window._on_update_download_failed("disk full")
        assert main_window._update_downloading is False
        assert main_window.update_button.isEnabled()
        assert main_window.update_button.text() == "Обновить"
        assert dialog_stubs.messages and "disk full" in dialog_stubs.messages[-1]


def _screen_texts(commands):
    return [command[3] for command in commands if command and command[0] == "text"]


class TestMonitorPanelAndMultiMonitor:
    def test_monitor_panel_dock_and_default_monitor(self, main_window):
        from PyQt6.QtWidgets import QWidget

        assert main_window.monitor_panel_dock is not None
        assert main_window.monitor_panel_dock.add_monitor_button is not None
        assert main_window.monitor_panel_dock.resolution_selector is not None
        assert len(main_window._monitor_docks) == 1
        assert main_window.monitor_dock is main_window._monitor_docks[0]
        rows = main_window.monitor_panel_dock.findChildren(QWidget, "MonitorPanel_row")
        assert len(rows) == 1

    def test_add_monitor_button_creates_dock_and_row(self, main_window, qapp):
        from PyQt6.QtWidgets import QWidget

        main_window.show()
        qapp.processEvents()
        main_window.monitor_panel_dock.add_monitor_button.click()
        qapp.processEvents()
        assert len(main_window._monitor_docks) == 2
        assert len(main_window.project.monitors) == 2
        assert main_window._monitor_docks[1].selected_size() == (96, 96)
        rows = main_window.monitor_panel_dock.findChildren(QWidget, "MonitorPanel_row")
        assert len(rows) == 2

    def test_monitor_settings_and_delete_buttons(self, main_window, qapp):
        from PyQt6.QtWidgets import QPushButton, QWidget

        main_window.show()
        qapp.processEvents()
        main_window._on_add_monitor_requested(64, 32)
        qapp.processEvents()
        second = main_window._monitor_docks[1]
        rows = main_window.monitor_panel_dock.findChildren(QWidget, "MonitorPanel_row")
        assert len(rows) == 2
        settings_buttons = rows[1].findChildren(QPushButton, "MonitorPanel_settings_button")
        assert settings_buttons
        settings_buttons[0].click()
        qapp.processEvents()
        assert second.slider.is_expanded()
        delete_buttons = rows[1].findChildren(QPushButton, "MonitorPanel_delete_button")
        assert delete_buttons
        delete_buttons[0].click()
        qapp.processEvents()
        assert len(main_window._monitor_docks) == 1
        assert len(main_window.project.monitors) == 1
        assert len(main_window.monitor_panel_dock.findChildren(QWidget, "MonitorPanel_row")) == 1

    def test_monitor_resolution_change_updates_project_and_panel(self, main_window, qapp):
        from PyQt6.QtWidgets import QLabel, QWidget

        main_window.show()
        qapp.processEvents()
        dock = main_window.monitor_dock
        dock.resolution_selector.set_size(64, 32)
        qapp.processEvents()
        assert (main_window.project.monitors[0].width, main_window.project.monitors[0].height) == (64, 32)
        assert main_window.project.monitor_size == [64, 32]
        rows = main_window.monitor_panel_dock.findChildren(QWidget, "MonitorPanel_row")
        labels = rows[0].findChildren(QLabel, "MonitorPanel_row_resolution")
        assert labels and "64×32" in labels[0].text()

    def test_simulation_queues_on_draw_across_monitors(self, main_window, tmp_path):
        script = (
            "local n = 0\n"
            "function onTick()\n"
            "    n = n + 1\n"
            "end\n"
            "function onDraw()\n"
            "    screen.drawText(0, 0, n .. \" \" .. screen.getWidth() .. \"x\" .. screen.getHeight())\n"
            "end\n"
        )
        path = make_project_dir(tmp_path / "multi", files={"main.lua": script})
        assert main_window._open_project_path(path)
        main_window._on_add_monitor_requested(64, 32)
        main_window.run_button.setChecked(True)
        assert main_window._network is not None
        main_window._simulation_tick()
        first, second = main_window._monitor_docks
        assert _screen_texts(first.screen_widget._commands) == ["1 96x96"]
        assert _screen_texts(second.screen_widget._commands) == []
        main_window._simulation_tick()
        assert _screen_texts(first.screen_widget._commands) == ["1 96x96"]
        assert _screen_texts(second.screen_widget._commands) == ["2 64x32"]
        main_window._simulation_tick()
        assert _screen_texts(first.screen_widget._commands) == ["3 96x96"]
        assert _screen_texts(second.screen_widget._commands) == ["2 64x32"]
        main_window.run_button.setChecked(False)

    def test_monitors_persist_in_project_metadata(self, main_window, tmp_path):
        import json

        path = make_project_dir(tmp_path / "persist", files={"main.lua": "function onTick() end\n"})
        assert main_window._open_project_path(path)
        main_window._on_add_monitor_requested(64, 32)
        data = json.loads((path / "project.json").read_text(encoding="utf-8"))
        assert [m["width"] for m in data["monitors"]] == [96, 64]
        assert [m["height"] for m in data["monitors"]] == [96, 32]
        assert data["monitor_size"] == [96, 96]
        assert main_window._open_project_path(path)
        assert len(main_window._monitor_docks) == 2
        assert main_window._monitor_docks[1].selected_size() == (64, 32)

    def test_only_current_dock_tab_bars_are_visible(self, main_window, qapp):
        from PyQt6.QtWidgets import QTabBar

        main_window.show()
        qapp.processEvents()
        main_window._on_add_monitor_requested(64, 32)
        qapp.processEvents()
        visible = [
            tab_bar
            for tab_bar in main_window.findChildren(QTabBar)
            if tab_bar.parentWidget() is main_window and tab_bar.isVisible()
        ]
        texts = [tuple(tab_bar.tabText(i) for i in range(tab_bar.count())) for tab_bar in visible]
        assert len(texts) == len(set(texts))


class TestSettingsInFileMenu:
    def test_settings_action_in_file_menu_and_no_toolbar_button(self, main_window):
        from src.i18n import t

        texts = [action.text() for action in main_window.file_menu.actions()]
        assert t("menu.settings") in texts
        assert main_window.settings_action in main_window.file_menu.actions()
        assert not hasattr(main_window, "settings_button")
        assert not hasattr(main_window, "settings_menu")
        assert main_window.settings_action.shortcut().toString() == "Ctrl+,"

    def test_settings_action_opens_separate_dialog(self, main_window, monkeypatch):
        import src.ui.main_window as main_window_mod
        from PyQt6.QtWidgets import QApplication

        calls = []
        changelog_calls = []
        monkeypatch.setattr(main_window, "_show_changelog", lambda: changelog_calls.append(True))

        class FakeSignal:
            def __init__(self):
                self.slots = []

            def connect(self, slot):
                self.slots.append(slot)

            def emit(self, *args):
                for slot in list(self.slots):
                    slot(*args)

        class FakeSettingsDialog:
            last = None

            def __init__(self, app, highlighter, console_dock, shortcut_manager, parent):
                calls.append((app, highlighter, console_dock, shortcut_manager, parent))
                self.languageChanged = FakeSignal()
                self.checkUpdatesRequested = FakeSignal()
                self.showChangelogRequested = FakeSignal()
                self.exec_called = False
                FakeSettingsDialog.last = self

            def exec(self):
                self.exec_called = True
                return 0

        monkeypatch.setattr(main_window_mod, "SettingsDialog", FakeSettingsDialog)
        main_window.settings_action.trigger()
        assert calls
        assert calls[0][0] is QApplication.instance()
        assert calls[0][1] is main_window.editor_dock.highlighter
        assert calls[0][2] is main_window.console_dock
        assert calls[0][3] is main_window.shortcut_manager
        assert calls[0][4] is main_window
        dialog = FakeSettingsDialog.last
        assert dialog.exec_called
        updates = []
        monkeypatch.setattr(main_window, "_check_for_updates", lambda manual=False: updates.append(manual))
        dialog.checkUpdatesRequested.emit()
        assert updates == [True]
        dialog.showChangelogRequested.emit()
        assert changelog_calls == [True]
        language_calls = []
        monkeypatch.setattr(main_window_mod, "set_language", lambda code: language_calls.append(code))
        monkeypatch.setattr(main_window_mod.QMessageBox, "information", lambda *a, **k: None)
        dialog.languageChanged.emit("en")
        assert language_calls == ["en"]


class TestHotkeysIntegration:
    def test_file_shortcuts_are_bound(self, main_window):
        from PyQt6.QtGui import QKeySequence

        manager = main_window.shortcut_manager
        assert manager.sequence("file.save_file").toString() == QKeySequence("Ctrl+S").toString()
        assert main_window.save_file_action.shortcut().toString() == QKeySequence("Ctrl+S").toString()
        assert main_window.save_project_action.shortcut().toString() == QKeySequence("Ctrl+Shift+S").toString()
        assert main_window.new_project_action.shortcut().toString() == QKeySequence("Ctrl+N").toString()
        assert main_window.open_project_action.shortcut().toString() == QKeySequence("Ctrl+O").toString()
        assert main_window.close_tab_action.shortcut().toString() == QKeySequence("Ctrl+W").toString()
        assert main_window.settings_action.shortcut().toString() == QKeySequence("Ctrl+,").toString()
        assert manager.sequence("view.toggle_project_tree").toString() == QKeySequence("Ctrl+B").toString()
        assert main_window.project_tree_dock.toggleViewAction().shortcut().toString() == QKeySequence("Ctrl+B").toString()

    def test_editor_shortcuts_are_bound_and_configurable(self, main_window):
        from PyQt6.QtGui import QKeySequence, QShortcut

        manager = main_window.shortcut_manager
        assert manager.sequence("editor.find").toString() == QKeySequence("Ctrl+F").toString()
        assert manager.sequence("editor.toggle_comment").toString() == QKeySequence("Ctrl+/").toString()
        assert manager.sequence("editor.duplicate_line_down").toString() == QKeySequence("Shift+Alt+Down").toString()
        assert manager.sequence("editor.delete_line").toString() == QKeySequence("Ctrl+Shift+K").toString()
        assert manager.sequence("editor.go_to_line").toString() == QKeySequence("Ctrl+G").toString()
        new_sequence = QKeySequence("Ctrl+Alt+Slash")
        manager.set_sequence("editor.toggle_comment", new_sequence)
        shortcuts = main_window.editor_dock.editor.findChildren(QShortcut)
        keys = {shortcut.key().toString() for shortcut in shortcuts}
        assert new_sequence.toString() in keys
        assert QKeySequence("Ctrl+/").toString() not in keys
        manager.reset_defaults()
        assert manager.sequence("editor.toggle_comment").toString() == QKeySequence("Ctrl+/").toString()


class TestChangelogStartup:
    def test_show_changelog_if_needed_shows_once(self, main_window, monkeypatch):
        import src.ui.main_window as main_window_mod
        from src.ui.main_window import LAST_SEEN_VERSION_SETTING
        from src.ui.settings import get_settings
        from src.version import APP_VERSION

        calls = []

        class FakeDialog:
            def __init__(self, version, changes, parent=None):
                calls.append((version, changes, parent))

            def exec(self):
                return 0

        monkeypatch.setattr(main_window_mod, "ChangelogDialog", FakeDialog)
        assert main_window.show_changelog_if_needed() is True
        assert calls and calls[0][0] == APP_VERSION
        assert calls[0][1]
        assert get_settings().value(LAST_SEEN_VERSION_SETTING) == APP_VERSION
        assert main_window.show_changelog_if_needed() is False
        assert len(calls) == 1

    def test_show_changelog_if_needed_from_previous_version(self, main_window, monkeypatch):
        import src.ui.main_window as main_window_mod
        from src.ui.main_window import LAST_SEEN_VERSION_SETTING
        from src.ui.settings import get_settings
        from src.version import APP_VERSION

        calls = []

        class FakeDialog:
            def __init__(self, version, changes, parent=None):
                calls.append((version, changes, parent))

            def exec(self):
                return 0

        monkeypatch.setattr(main_window_mod, "ChangelogDialog", FakeDialog)
        get_settings().setValue(LAST_SEEN_VERSION_SETTING, "1.2.0")
        assert main_window.show_changelog_if_needed() is True
        assert calls and calls[0][0] == APP_VERSION
        versions = [version for version, _lines in calls[0][1]]
        assert APP_VERSION in versions

    def test_show_changelog_button_opens_dialog(self, main_window, monkeypatch):
        import src.ui.main_window as main_window_mod
        from src.version import APP_VERSION

        calls = []

        class FakeDialog:
            def __init__(self, version, changes, parent=None):
                calls.append((version, changes, parent))

            def exec(self):
                return 0

        monkeypatch.setattr(main_window_mod, "ChangelogDialog", FakeDialog)
        main_window._show_changelog()
        assert calls and calls[0][0] == APP_VERSION
        assert calls[0][1]

    def test_main_shows_changelog_after_window_show(self):
        from pathlib import Path

        source = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
        assert "window.show_changelog_if_needed()" in source
        assert source.index("window.show()") < source.index("window.show_changelog_if_needed()")
        assert source.index("window.show_changelog_if_needed()") < source.index("window.start_update_check()")


class TestLibrariesInProjectTree:
    @pytest.fixture(autouse=True)
    def _empty_libraries(self, main_window):
        from src.lua import libraries

        for path in libraries.LIBRARIES_DIR.glob("*.lua"):
            path.unlink()

    def test_libraries_dock_removed_and_tree_has_libraries_folder(self, main_window):
        from src.i18n import t
        from src.lua import libraries

        assert not hasattr(main_window, "libraries_dock")
        assert main_window.project_tree_dock._libraries == libraries.list_libraries()
        assert main_window.project_tree_dock.tree.topLevelItemCount() == 2
        libraries_root = main_window.project_tree_dock.tree.topLevelItem(1)
        assert libraries_root.text(0) == t("project_tree.libraries")

    def test_library_create_refreshes_tree_and_opens(self, main_window, dialog_stubs):
        from src.lua import libraries

        dialog_stubs.text_input = ("my_lib", True)
        main_window._on_library_create_requested()
        assert libraries.list_libraries() == ["my_lib"]
        assert main_window.current_file_name == "my_lib"
        assert "my_lib" in main_window._library_tabs
        assert "my_lib" in main_window._open_tabs
        assert main_window.project_tree_dock._libraries == ["my_lib"]

    def test_library_rename_updates_tree_and_tabs(self, main_window, dialog_stubs):
        from src.lua import libraries

        libraries.create_library("old", "function f() end\n")
        main_window._refresh_project_tree()
        main_window._open_library("old")
        dialog_stubs.text_input = ("new", True)
        main_window._on_library_rename_requested("old")
        assert libraries.list_libraries() == ["new"]
        assert main_window.current_file_name == "new"
        assert "new" in main_window._library_tabs
        assert "new" in main_window._open_tabs
        assert main_window.project_tree_dock._libraries == ["new"]

    def test_library_delete_removes_tree_node_and_tab(self, main_window, dialog_stubs):
        from PyQt6.QtWidgets import QMessageBox
        from src.lua import libraries

        libraries.create_library("lib", "function f() end\n")
        main_window._refresh_project_tree()
        main_window._open_library("lib")
        dialog_stubs.question_answer = QMessageBox.StandardButton.Yes
        main_window._on_library_delete_requested("lib")
        assert libraries.list_libraries() == []
        assert "lib" not in main_window._open_tabs
        assert "lib" not in main_window._library_tabs
        assert main_window.project_tree_dock._libraries == []

    def test_library_open_from_tree(self, main_window):
        from src.lua import libraries

        libraries.create_library("lib", "function f() end\n")
        main_window._refresh_project_tree()
        main_window._on_library_open_requested("lib")
        assert main_window.current_file_name == "lib"
        assert "lib" in main_window._library_tabs


class TestFileMoves:
    @pytest.fixture(autouse=True)
    def _empty_libraries(self, main_window):
        from src.lua import libraries

        for path in libraries.LIBRARIES_DIR.glob("*.lua"):
            path.unlink()

    def _open_project(self, main_window, tmp_path, files=None):
        path = tmp_path / "move"
        (path / "sub").mkdir(parents=True, exist_ok=True)
        path = make_project_dir(
            path,
            files=files or {"main.lua": "function onTick() end\n", "sub/helper.lua": "-- helper\n"},
        )
        assert main_window._open_project_path(path)
        return path

    def test_move_project_file_to_folder(self, main_window, tmp_path):
        path = self._open_project(main_window, tmp_path)
        main_window._move_project_file_to_folder("main.lua", "sub")
        assert "sub/main.lua" in main_window.project.files
        assert "main.lua" not in main_window.project.files
        assert (path / "sub" / "main.lua").exists()
        assert not (path / "main.lua").exists()
        assert main_window.current_file_name == "sub/main.lua"
        assert "sub/main.lua" in main_window._open_tabs
        assert main_window.project_tree_dock._file_items.get("sub/main.lua") is not None

    def test_move_project_file_to_libraries(self, main_window, tmp_path):
        from src.lua import libraries

        path = self._open_project(main_window, tmp_path, files={"main.lua": "function onTick() end\n"})
        main_window._move_project_file_to_libraries("main.lua")
        assert libraries.list_libraries() == ["main"]
        assert libraries.read_library("main") == "function onTick() end\n"
        assert "main.lua" not in main_window.project.files
        assert not (path / "main.lua").exists()
        assert main_window.current_file_name == "main"
        assert "main" in main_window._library_tabs
        assert "main" in main_window._open_tabs
        assert main_window.project_tree_dock._libraries == ["main"]

    def test_move_library_to_project_folder(self, main_window, tmp_path):
        from src.lua import libraries

        path = self._open_project(main_window, tmp_path, files={"main.lua": "function onTick() end\n"})
        libraries.create_library("lib", "function f() end\n")
        main_window._refresh_project_tree()
        main_window._open_library("lib")
        main_window._move_library_to_project_folder("lib", "sub")
        assert "sub/lib.lua" in main_window.project.files
        assert (path / "sub" / "lib.lua").exists()
        assert libraries.list_libraries() == []
        assert main_window.current_file_name == "sub/lib.lua"
        assert "sub/lib.lua" in main_window._open_tabs
        assert "lib" not in main_window._library_tabs
        assert main_window.project_tree_dock._libraries == []

    def test_move_project_file_to_libraries_duplicate_warns(self, main_window, tmp_path, dialog_stubs):
        from src.lua import libraries

        self._open_project(main_window, tmp_path, files={"dup_lib.lua": "function onTick() end\n"})
        libraries.create_library("dup_lib", "function other() end\n")
        main_window._move_project_file_to_libraries("dup_lib.lua")
        assert dialog_stubs.messages
        assert "dup_lib.lua" in main_window.project.files
        assert libraries.read_library("dup_lib") == "function other() end\n"

    def test_move_library_to_project_duplicate_warns(self, main_window, tmp_path, dialog_stubs):
        from src.lua import libraries

        self._open_project(main_window, tmp_path, files={"dup_lib.lua": "function onTick() end\n"})
        libraries.create_library("dup_lib", "function other() end\n")
        main_window._move_library_to_project_folder("dup_lib", "")
        assert dialog_stubs.messages
        assert libraries.list_libraries() == ["dup_lib"]
        assert main_window.project.files["dup_lib.lua"] == "function onTick() end\n"

    def test_move_project_file_to_same_folder_is_noop(self, main_window, tmp_path, dialog_stubs):
        self._open_project(main_window, tmp_path)
        main_window._move_project_file_to_folder("main.lua", "")
        assert "main.lua" in main_window.project.files
        assert dialog_stubs.messages == []


class TestOpenInExplorerAndCopyPath:
    @pytest.fixture(autouse=True)
    def _empty_libraries(self, main_window):
        from src.lua import libraries

        for path in libraries.LIBRARIES_DIR.glob("*.lua"):
            path.unlink()

    def test_resolve_tree_paths(self, main_window, tmp_path):
        from src.lua import libraries

        path = make_project_dir(tmp_path / "paths", files={"main.lua": "x"})
        assert main_window._open_project_path(path)
        libraries.create_library("lib", "function f() end\n")
        assert main_window._resolve_tree_path("project_file", "main.lua") == path / "main.lua"
        assert main_window._resolve_tree_path("project_folder", "") == path
        assert main_window._resolve_tree_path("project_folder", "sub") == path / "sub"
        assert main_window._resolve_tree_path("library_file", "lib") == libraries.path_for("lib")
        assert main_window._resolve_tree_path("library_folder", "") == libraries.LIBRARIES_DIR

    def test_copy_path_sets_clipboard(self, main_window, tmp_path):
        from PyQt6.QtWidgets import QApplication
        from src.lua import libraries

        path = make_project_dir(tmp_path / "copy", files={"main.lua": "x"})
        assert main_window._open_project_path(path)
        libraries.create_library("lib", "function f() end\n")
        main_window._on_copy_path_requested("project_file", "main.lua")
        assert QApplication.clipboard().text() == str(path / "main.lua")
        main_window._on_copy_path_requested("library_file", "lib")
        assert QApplication.clipboard().text() == str(libraries.path_for("lib"))
        main_window._on_copy_path_requested("project_folder", "")
        assert QApplication.clipboard().text() == str(path)
        main_window._on_copy_path_requested("library_folder", "")
        assert QApplication.clipboard().text() == str(libraries.LIBRARIES_DIR)

    def test_open_in_explorer_launches_explorer(self, main_window, tmp_path, monkeypatch):
        import src.ui.main_window as main_window_mod
        from src.lua import libraries

        path = make_project_dir(tmp_path / "explorer", files={"main.lua": "x"})
        assert main_window._open_project_path(path)
        libraries.create_library("lib", "function f() end\n")
        calls = []
        monkeypatch.setattr(main_window_mod.os, "name", "nt")
        monkeypatch.setattr(main_window_mod.subprocess, "Popen", lambda args: calls.append(args))
        main_window._on_open_in_explorer_requested("project_file", "main.lua")
        main_window._on_open_in_explorer_requested("project_folder", "")
        main_window._on_open_in_explorer_requested("library_file", "lib")
        main_window._on_open_in_explorer_requested("library_folder", "")
        assert calls == [
            ["explorer", f"/select,{path / 'main.lua'}"],
            ["explorer", str(path)],
            ["explorer", f"/select,{libraries.path_for('lib')}"],
            ["explorer", str(libraries.LIBRARIES_DIR)],
        ]

    def test_open_in_explorer_unsaved_project_warns(self, main_window, monkeypatch, dialog_stubs):
        import src.ui.main_window as main_window_mod

        calls = []
        monkeypatch.setattr(main_window_mod.subprocess, "Popen", lambda args: calls.append(args))
        main_window._on_open_in_explorer_requested("project_file", "main.lua")
        assert calls == []
        assert main_window.project.path is None
        assert dialog_stubs.messages


class TestEditorTabCloseButtonClick:
    """Клик по крестику вкладки реально закрывает файл — в том числе с
    применённой темой: `subcontrol-position` в QSS обязан совпадать со стороной,
    куда `FileTabs.tabInserted` переносит кнопку закрытия, иначе Qt рисует
    крестик в одном месте, а нажатие ловит в другом."""

    def _close_button(self, tabs, index=0):
        from PyQt6.QtWidgets import QTabBar

        return tabs.tabButton(index, QTabBar.ButtonPosition.RightSide)

    def test_click_closes_tab_with_theme_applied(self, main_window, tmp_path):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest

        from src.ui.theme.theme import render_qss
        from src.ui.theme.theme_manager import load_active_theme

        path = make_project_dir(tmp_path / "proj", files={"main.lua": PRINT_SCRIPT, "other.lua": "x = 1\n"})
        assert main_window._open_project_path(path)
        main_window._open_file("other.lua")
        tabs = main_window.editor_dock.tabs
        # Тема ставится на сам QTabBar: правило `QTabBar::close-button` из неё
        # и есть та часть стиля, которая ломала попадание по крестику.
        tabs.setStyleSheet(render_qss(load_active_theme()))
        assert tabs.count() == 2

        button = self._close_button(tabs, 1)
        assert button is not None
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)

        assert main_window._open_tabs == ["main.lua"]
        assert tabs.count() == 1

    def test_click_closes_current_tab_and_switches_to_remaining(self, main_window, tmp_path):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest

        path = make_project_dir(tmp_path / "proj", files={"main.lua": PRINT_SCRIPT, "other.lua": "x = 1\n"})
        assert main_window._open_project_path(path)
        main_window._open_file("other.lua")
        tabs = main_window.editor_dock.tabs

        QTest.mouseClick(self._close_button(tabs, 0), Qt.MouseButton.LeftButton)

        assert main_window._open_tabs == ["other.lua"]
        assert main_window.current_file_name == "other.lua"

    def test_theme_keeps_close_button_on_the_right(self, main_window):
        from src.ui.theme.theme import render_qss
        from src.ui.theme.theme_manager import load_active_theme

        qss = render_qss(load_active_theme())
        close_rule = qss[qss.index("QTabBar::close-button"):]
        close_rule = close_rule[: close_rule.index("}")]
        # Сторона подконтрола в QSS обязана совпадать с той, куда FileTabs
        # переносит кнопку закрытия (RightSide), иначе клик не доходит.
        assert "subcontrol-position: right" in close_rule
        assert "subcontrol-position: left" not in close_rule


class TestConsoleClearOnRestart:
    """Настройка консоли «Очищать при перезапуске»: каждый новый запуск
    симуляции начинается с чистой консоли, вкладки остаются."""

    def test_restart_clears_console_by_default(self, main_window, tmp_path):
        path = make_project_dir(tmp_path / "proj", files={"main.lua": PRINT_SCRIPT})
        assert main_window._open_project_path(path)
        main_window.run_button.setChecked(True)
        main_window._simulation_tick()
        assert "hello" in main_window.console_dock.tab_text("main.lua")

        main_window.run_button.setChecked(False)
        main_window.run_button.setChecked(True)

        assert main_window.console_dock.tab_names() == ["Terminal", "main.lua"]
        assert "hello" not in main_window.console_dock.tab_text("main.lua")
        assert "Симуляция запущена" in main_window.console_dock.tab_text("Terminal")

    def test_disabled_setting_keeps_console_history(self, main_window, tmp_path):
        path = make_project_dir(tmp_path / "proj", files={"main.lua": PRINT_SCRIPT})
        assert main_window._open_project_path(path)
        main_window.console_dock.clear_on_restart_check.setChecked(False)
        main_window.run_button.setChecked(True)
        main_window._simulation_tick()
        main_window.run_button.setChecked(False)

        main_window.run_button.setChecked(True)

        assert "hello" in main_window.console_dock.tab_text("main.lua")


def long_script_over_limit() -> str:
    """Lua-скрипт длиннее CHAR_LIMIT, который при этом корректно компилируется
    (одна глобальная переменная вместо сотни локальных — у Lua есть свой лимит
    на число локальных имён, и он тут ни при чём)."""
    statements = [f"  acc = acc + {index}" for index in range(500)]
    return "function onTick()\n  acc = 0\n" + "\n".join(statements) + "\nend\n"


class TestCharacterLimitIsInformational:
    """Лимит символов Stormworks — только предупреждение: код длиннее лимита
    по-прежнему запускается (счётчик краснеет, но ничего не выключает)."""

    def test_over_limit_code_still_runs(self, main_window, tmp_path):
        from src.modules.editor_dock import CHAR_LIMIT

        source = long_script_over_limit()
        assert len(source) > CHAR_LIMIT
        path = make_project_dir(tmp_path / "proj", files={"main.lua": source})
        assert main_window._open_project_path(path)
        assert len(main_window.editor_dock.editor.toPlainText()) > CHAR_LIMIT
        assert main_window.editor_dock.char_count.property("overLimit") is True

        main_window.run_button.setChecked(True)
        main_window._simulation_tick()

        assert main_window._network is not None
        assert main_window._network.simulators["main.lua"].is_loaded is True
        assert main_window.run_button.isChecked() is True
        assert "Симуляция запущена" in main_window.console_dock.tab_text("Terminal")

    def test_counter_returns_to_normal_after_shrinking(self, main_window, tmp_path):
        from src.modules.editor_dock import CHAR_LIMIT

        path = make_project_dir(tmp_path / "proj", files={"main.lua": long_script_over_limit()})
        assert main_window._open_project_path(path)
        assert main_window.editor_dock.char_count.property("overLimit") is True
        main_window.editor_dock.editor.setPlainText("function onTick() end\n")
        assert main_window.editor_dock.char_count.property("overLimit") is False
        assert main_window.editor_dock.char_count.text() == f"22 / {CHAR_LIMIT}"
