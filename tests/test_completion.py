"""Данные автодополнения Lua: статические слова, члены таблиц, статистика."""

import json

import pytest

from src.engine.runtime.stormworks_api import AsyncAPI, InputAPI, MapAPI, OutputAPI, PropertyAPI, ScreenAPI
from src.ui.lua import completion_stats
from src.ui.lua.lua_completion import (
    KIND_CLASS,
    KIND_ENTRYPOINT,
    KIND_FUNCTION,
    KIND_KEYWORD,
    KIND_LABELS,
    KIND_VARIABLE,
    MEMBER_COMPLETIONS,
    STATIC_COMPLETIONS,
    STORMWORKS_API_TABLES,
    STDLIB_TABLE_NAMES,
    STDLIB_TOP_LEVEL,
    STORMWORKS_ENTRY_POINTS,
    CompletionItem,
    _public_api_methods,
)
from src.ui.lua.lua_syntax_highlighter import LUA_KEYWORDS
from src.ui.settings import get_settings


def kinds(items) -> dict[str, str]:
    return {item.name: item.kind for item in items}


def names(items) -> list[str]:
    return [item.name for item in items]


class TestStaticCompletions:
    def test_all_lua_keywords(self):
        by_name = kinds(STATIC_COMPLETIONS)
        for word in LUA_KEYWORDS:
            assert by_name[word] == KIND_KEYWORD

    def test_stormworks_entry_points(self):
        assert set(STORMWORKS_ENTRY_POINTS) == {"onTick", "onDraw", "httpReply"}
        by_name = kinds(STATIC_COMPLETIONS)
        for word in STORMWORKS_ENTRY_POINTS:
            assert by_name[word] == KIND_ENTRYPOINT

    def test_stdlib_top_level_functions(self):
        by_name = kinds(STATIC_COMPLETIONS)
        for word in STDLIB_TOP_LEVEL:
            assert by_name[word] == KIND_FUNCTION
        assert {"print", "pairs", "tostring", "setmetatable"} <= set(by_name)

    def test_tables_are_classes(self):
        by_name = kinds(STATIC_COMPLETIONS)
        for word in (*STDLIB_TABLE_NAMES, *STORMWORKS_API_TABLES):
            assert by_name[word] == KIND_CLASS

    def test_include_is_offered_as_a_function(self):
        assert kinds(STATIC_COMPLETIONS)["include"] == KIND_FUNCTION

    def test_no_duplicates(self):
        assert len(names(STATIC_COMPLETIONS)) == len(set(names(STATIC_COMPLETIONS)))

    def test_every_kind_has_a_label(self):
        used = {item.kind for item in STATIC_COMPLETIONS}
        assert used <= set(KIND_LABELS)
        assert KIND_VARIABLE not in used  # переменные добавляет редактор из кода
        assert set(KIND_LABELS) == {"keyword", "function", "variable", "class", "entrypoint"}


class TestMemberCompletions:
    def test_covers_stdlib_and_api_tables(self):
        assert set(MEMBER_COMPLETIONS) == set(STDLIB_TABLE_NAMES) | set(STORMWORKS_API_TABLES)

    def test_every_member_is_a_sorted_function(self):
        for table, items in MEMBER_COMPLETIONS.items():
            assert all(item.kind == KIND_FUNCTION for item in items), table
            assert names(items) == sorted(set(names(items))), table

    def test_stdlib_members_are_introspected_from_the_real_runtime(self):
        # Список не захардкожен — берётся из той же песочницы, что исполняет
        # код (см. docstring модуля), поэтому floor/sqrt обязаны найтись.
        for table, expected in [
            ("math", {"floor", "sqrt", "huge", "max"}),
            ("string", {"format", "sub", "rep"}),
            ("table", {"insert", "remove", "concat"}),
        ]:
            assert expected <= set(names(MEMBER_COMPLETIONS[table])), table

    @pytest.mark.parametrize("table, cls", [
        ("input", InputAPI), ("output", OutputAPI), ("property", PropertyAPI),
        ("map", MapAPI), ("screen", ScreenAPI), ("async", AsyncAPI),
    ])
    def test_api_members_match_the_python_classes(self, table, cls):
        assert names(MEMBER_COMPLETIONS[table]) == _public_api_methods(cls)

    def test_public_api_methods_filter(self):
        methods = _public_api_methods(ScreenAPI)
        assert all(not name.startswith("_") and "_" not in name for name in methods)
        assert "clear_commands" not in methods      # внутренний хелпер Python
        assert {"drawText", "drawTriangle", "setMapColorOcean"} <= set(methods)
        assert "mapToScreen" not in methods         # это метод MapAPI

    def test_input_reads_output_writes(self):
        assert names(MEMBER_COMPLETIONS["input"]) == ["getBool", "getNumber"]
        assert names(MEMBER_COMPLETIONS["output"]) == ["setBool", "setNumber"]
        assert names(MEMBER_COMPLETIONS["property"]) == ["getBool", "getNumber", "getText"]

    def test_completion_item_is_frozen(self):
        item = CompletionItem("floor", KIND_FUNCTION)
        with pytest.raises(Exception):
            item.name = "ceil"


class TestCompletionStats:
    """Счётчики выбора подсказок: machine-wide, через QSettings."""

    def test_record_and_read_back(self):
        for _ in range(3):
            completion_stats.record_usage("math", "floor")
        completion_stats.record_usage("math", "sqrt")
        assert completion_stats.usage_counts("math") == {"floor": 3, "sqrt": 1}
        assert completion_stats.usage_counts("screen") == {}

    def test_objects_are_counted_separately(self):
        # Ключ — как объект написан в коде; алиасы не объединяются.
        completion_stats.record_usage("screen", "drawText")
        completion_stats.record_usage("s", "drawText")
        assert completion_stats.usage_counts("screen") == {"drawText": 1}
        assert completion_stats.usage_counts("s") == {"drawText": 1}

    def test_empty_names_are_ignored(self):
        completion_stats.record_usage("", "floor")
        completion_stats.record_usage("math", "")
        assert completion_stats.usage_counts("") == {}
        assert completion_stats.usage_counts("math") == {}

    def test_counts_survive_reload_from_settings(self, monkeypatch):
        completion_stats.record_usage("math", "floor")
        monkeypatch.setattr(completion_stats, "_cache", None)  # как после перезапуска
        assert completion_stats.usage_counts("math") == {"floor": 1}

    def test_reset_clears_everything(self):
        completion_stats.record_usage("math", "floor")
        completion_stats.reset()
        assert completion_stats.usage_counts("math") == {}
        assert completion_stats._cache == {}
        assert get_settings().value(completion_stats.MEMBER_USAGE_SETTING, "") == ""

    def test_returned_dict_is_a_copy(self):
        completion_stats.record_usage("math", "floor")
        counts = completion_stats.usage_counts("math")
        counts["floor"] = 99
        assert completion_stats.usage_counts("math") == {"floor": 1}

    @pytest.mark.parametrize("raw", [
        "not json at all",
        "[1, 2, 3]",
        '"a string"',
        "null",
        "NaN",                                    # NaN верхнего уровня — не словарь
        json.dumps({"math": "floor"}),            # счётчики — не словарь
        json.dumps({"math": {"floor": "many"}}),  # счётчик — не число
        json.dumps({"math": {"floor": 0}}),       # ноль использований не бывает
        json.dumps({"math": {"floor": -2}}),
        json.dumps({"math": {"floor": 2.5}}),     # дробный счётчик
        json.dumps({1: {2: 3}}),                  # не-строковые ключи — ок, станут строками
    ])
    def test_garbage_in_settings_is_ignored(self, monkeypatch, raw):
        get_settings().setValue(completion_stats.MEMBER_USAGE_SETTING, raw)
        monkeypatch.setattr(completion_stats, "_cache", None)
        assert completion_stats.usage_counts("math") in ({}, {"2": 3})

    def test_nan_count_does_not_crash_the_loader(self, monkeypatch):
        # json.dumps молча пишет NaN для float("nan") — такой мусор в настройках
        # не должен ронять автонабор (регрессия: int(NaN) кидал исключение).
        raw = json.dumps({"math": {"floor": float("nan"), "sqrt": 2}})
        get_settings().setValue(completion_stats.MEMBER_USAGE_SETTING, raw)
        monkeypatch.setattr(completion_stats, "_cache", None)
        assert completion_stats.usage_counts("math") == {"sqrt": 2}

    def test_good_rows_survive_next_to_garbage(self, monkeypatch):
        raw = json.dumps({"math": {"floor": 2}, "bogus": 42})
        get_settings().setValue(completion_stats.MEMBER_USAGE_SETTING, raw)
        monkeypatch.setattr(completion_stats, "_cache", None)
        assert completion_stats.usage_counts("math") == {"floor": 2}
        assert completion_stats.usage_counts("bogus") == {}
