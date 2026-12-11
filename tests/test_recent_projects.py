"""Список недавних проектов (хранится в настройках приложения)."""

import json
from pathlib import Path

import pytest
from conftest import make_project_dir

from src.project import recent_projects
from src.project.recent_projects import (
    MAX_RECENT,
    RECENT_PROJECTS_SETTING,
    add_recent_project,
    get_last_project,
    get_recent_projects,
    is_valid_project,
)
from src.ui.settings import get_settings


class TestIsValidProject:
    def test_folder_with_lua_file(self, tmp_path):
        assert is_valid_project(make_project_dir(tmp_path / "p")) is True

    def test_empty_or_missing_folder_is_not_a_project(self, tmp_path):
        (tmp_path / "empty").mkdir()
        assert is_valid_project(tmp_path / "empty") is False
        assert is_valid_project(tmp_path / "missing") is False

    def test_folder_with_other_files_only(self, tmp_path):
        (tmp_path / "notes").mkdir()
        (tmp_path / "notes" / "readme.txt").write_text("x", encoding="utf-8")
        assert is_valid_project(tmp_path / "notes") is False


class TestRecentProjects:
    def test_empty_by_default(self):
        assert get_recent_projects() == []
        assert get_last_project() is None

    def test_newest_first(self, tmp_path):
        paths = [make_project_dir(tmp_path / name) for name in ("a", "b", "c")]
        for path in paths:
            add_recent_project(path)
        assert get_recent_projects() == paths[::-1]

    def test_readding_moves_to_front_without_duplicates(self, tmp_path):
        paths = [make_project_dir(tmp_path / name) for name in ("a", "b")]
        for path in paths:
            add_recent_project(path)
        add_recent_project(paths[0])
        assert get_recent_projects() == [paths[0], paths[1]]

    def test_accepts_str_paths(self, tmp_path):
        path = make_project_dir(tmp_path / "p")
        add_recent_project(str(path))
        assert get_recent_projects() == [path]
        assert get_last_project() == path

    def test_capped_at_max_recent(self, tmp_path):
        for index in range(MAX_RECENT + 3):
            add_recent_project(make_project_dir(tmp_path / f"p{index}"))
        recents = get_recent_projects()
        assert len(recents) == MAX_RECENT
        assert recents[0] == tmp_path / f"p{MAX_RECENT + 2}"  # самый свежий не вытеснен

    def test_removed_folders_are_filtered_out_and_forgotten(self, tmp_path):
        kept = make_project_dir(tmp_path / "kept")
        gone = make_project_dir(tmp_path / "gone")
        for path in (kept, gone):
            add_recent_project(path)
        for lua in gone.glob("*.lua"):
            lua.unlink()
        assert get_recent_projects() == [kept]
        assert get_recent_projects() == [Path(p) for p in _stored()]  # вычищено из настроек

    def test_last_project(self, tmp_path):
        first = make_project_dir(tmp_path / "first")
        second = make_project_dir(tmp_path / "second")
        add_recent_project(first)
        add_recent_project(second)
        assert get_last_project() == second

    def test_names_with_commas_and_non_ascii_survive(self, tmp_path):
        path = make_project_dir(tmp_path / "проект, с запятой")
        add_recent_project(path)
        assert get_recent_projects() == [path]


def _stored() -> list:
    """Сырой список, как он лежит в настройках."""
    return json.loads(get_settings().value(RECENT_PROJECTS_SETTING, ""))


class TestGarbageInSettings:
    """Настройки мог испортить ручной редактор или другая версия приложения —
    при старте читается `get_last_project()`, исключение там не даёт открыть окно."""

    @pytest.mark.parametrize("raw", ["42", "null", "true", "[1, 2]", "[null]", "[[1]]", "[{}]", "{}", '"str"', "not json"])
    def test_unusable_values_do_not_raise(self, raw):
        get_settings().setValue(RECENT_PROJECTS_SETTING, raw)
        assert get_recent_projects() == []
        assert get_last_project() is None

    def test_non_string_entries_are_dropped(self, tmp_path):
        good = make_project_dir(tmp_path / "good")
        get_settings().setValue(RECENT_PROJECTS_SETTING, json.dumps([str(good), 7, None]))
        assert get_recent_projects() == [good]

    def test_setting_key_matches_module_constant(self):
        assert RECENT_PROJECTS_SETTING == "RecentProjects/paths"
        assert recent_projects.MAX_RECENT == MAX_RECENT
