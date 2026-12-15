"""Интеграция MainWindow: открытие проекта, запуск/пауза/стоп симуляции, файлы."""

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
    return window.console_dock.log_view.toPlainText()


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
