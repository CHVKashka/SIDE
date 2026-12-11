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
