"""Библиотеки Lua-функций: файлы, разбор функций, include, вставка в файл."""

import re

import pytest

from src.lua import libraries
from src.lua.libraries import parse_functions


def functions(*names: str) -> dict[str, str]:
    return {name: f"function {name}() return 1 end" for name in names}


class TestLibraryFiles:
    def test_empty_dir(self):
        assert libraries.list_libraries() == []

    def test_create_reads_and_lists(self):
        assert libraries.create_library("My Lib") == "My Lib"
        assert libraries.path_for("My Lib").name == "My Lib.lua"
        assert libraries.read_library("my lib.LUA") == libraries.DEFAULT_LIBRARY_TEMPLATE
        assert libraries.list_libraries() == ["My Lib"]

    def test_create_with_content(self):
        libraries.create_library("vectors", "-- vectors\nfunction clamp() end\n")
        assert libraries.read_library("vectors").startswith("-- vectors")

    def test_create_twice_is_rejected(self):
        libraries.create_library("dup")
        with pytest.raises(ValueError, match="dup"):
            libraries.create_library("dup.lua")

    def test_read_missing(self):
        with pytest.raises(ValueError, match="ghost"):
            libraries.read_library("ghost")

    def test_write_creates_and_overwrites(self):
        assert libraries.write_library("lib", "a") == "lib"
        assert libraries.write_library("lib.lua", "b") == "lib"
        assert libraries.read_library("lib") == "b"
        assert libraries.list_libraries() == ["lib"]

    def test_rename(self):
        libraries.create_library("old", "body")
        assert libraries.rename_library("old.lua", "New Name") == "New Name"
        assert libraries.list_libraries() == ["New Name"]
        assert libraries.read_library("New Name") == "body"

    def test_rename_missing_source(self):
        with pytest.raises(ValueError, match="ghost"):
            libraries.rename_library("ghost", "x")

    def test_rename_to_existing_name(self):
        libraries.create_library("a")
        libraries.create_library("b")
        with pytest.raises(ValueError, match="b"):
            libraries.rename_library("a", "b")
        assert libraries.list_libraries() == ["a", "b"]

    def test_delete(self):
        libraries.create_library("gone")
        libraries.delete_library("gone.lua")
        assert libraries.list_libraries() == []
        libraries.delete_library("gone")  # уже нет — не ошибка

    @pytest.mark.parametrize("name, expected", [
        ("  Padded  ", "Padded"), ("x.lua", "x"), ("X.LUA", "X"), ("a/b", "a_b"), ("a\\b", "a_b"),
        ("a/b/", "a_b"), ("a+b!", "a_b"), ("имя", "имя"), ("my-lib_2", "my-lib_2"),
    ])
    def test_name_normalization(self, name, expected):
        assert libraries._normalize_name(name) == expected

    @pytest.mark.parametrize("name", ["", "   ", ".lua", "..", "...", "/", "!!!"])
    def test_unusable_names_are_rejected(self, name):
        with pytest.raises(ValueError):
            libraries._normalize_name(name)

    def test_names_cannot_escape_the_libraries_dir(self):
        path = libraries.path_for("../../evil")
        assert path.parent == libraries.LIBRARIES_DIR
        assert path.name == "evil.lua"

    def test_bundled_libraries_parse_fully(self):
        """Штатные библиотеки проекта (только чтение): каждая функция, объявленная
        с начала строки, попадает в разбор — иначе она выпадает из автонабора и «Вставить»."""
        repo_dir = libraries.Path(libraries.__file__).resolve().parent.parent.parent / "libraries"
        bundled = sorted(repo_dir.glob("*.lua"))
        if not bundled:
            pytest.skip("в этом чекауте нет папки libraries/")
        for path in bundled:
            source = path.read_text(encoding="utf-8")
            declared = set(re.findall(r"^(?:local\s+)?function\s+([A-Za-z_]\w*)\s*\(", source, re.MULTILINE))
            assert declared, path.name
            assert declared <= set(parse_functions(source)), path.name


class TestParseFunctions:
    def test_global_and_local_functions_with_full_text(self):
        source = (
            "-- header\n"
            "function clamp(v, lo, hi)\n"
            "\treturn math.max(lo, math.min(v, hi))\n"
            "end\n"
            "\n"
            "local function hidden()\n"
            "\treturn 1\n"
            "end\n"
        )
        assert parse_functions(source) == {
            "clamp": "function clamp(v, lo, hi)\n\treturn math.max(lo, math.min(v, hi))\nend",
            "hidden": "local function hidden()\n\treturn 1\nend",
        }

    def test_two_functions_on_one_line(self):
        # Текст второй не включает первую — иначе «Вставить» тащил бы и её.
        source = "function a() end function b() end"
        assert parse_functions(source) == {"a": "function a() end", "b": "function b() end"}

    def test_text_starts_at_function_not_at_line_start(self):
        source = "--[note] comment\n    local limit = 10 function f() return limit end\n"
        assert parse_functions(source) == {"f": "function f() return limit end"}
        assert parse_functions("  function g() end\n") == {"g": "function g() end"}

    def test_methods_and_nested_and_anonymous_are_not_extracted(self):
        source = (
            "function t:m() end\n"
            "function obj.field() end\n"
            "if x then function inner() end end\n"
            "cb = function() end\n"
            "function top() end\n"
        )
        assert list(parse_functions(source)) == ["top"]

    def test_block_words_inside_strings_and_comments(self):
        source = (
            'function s() local q = "end" -- end\nend\n'
            "function t() --[[ end function ]] end\n"
            "function u() return 'it\\'s end' end\n"
        )
        assert list(parse_functions(source)) == ["s", "t", "u"]

    def test_elseif_does_not_break_depth(self):
        source = "function f()\n  if a then b() elseif c then d() else e() end\nend\nfunction g() end\n"
        assert list(parse_functions(source)) == ["f", "g"]

    def test_loops_do_not_break_depth(self):
        source = "function f() for i = 1, 3 do while x do repeat until y end end end\nfunction g() end\n"
        assert list(parse_functions(source)) == ["f", "g"]

    def test_long_strings_are_skipped(self):
        source = (
            "local HELP = [[\nif you press end\n]]\n"
            "local TIP = [[it's fine]]\n"
            "local DASH = [[a -- b]]\n"
            "local L1 = [=[ do ]=]\n"
            "function onTick() end\n"
            "function clamp(v) return v end\n"
        )
        assert list(parse_functions(source)) == ["onTick", "clamp"]

    def test_line_comment_starting_with_bracket(self):
        # `--[note]` — обычный однострочный комментарий, а не начало длинного:
        # раньше поиск несуществующего `[]` «съедал» весь остаток файла.
        source = "--[note] just a comment\nfunction onTick() end\nfunction clamp(v) return v end\n"
        assert list(parse_functions(source)) == ["onTick", "clamp"]

    def test_long_comment_is_skipped(self):
        source = "--[==[ function fake() end ]==]\nfunction real() end\n"
        assert list(parse_functions(source)) == ["real"]

    def test_empty(self):
        assert parse_functions("") == {}
        assert parse_functions("-- nothing here\n") == {}


class TestFunctionsUsed:
    def test_whole_words_only_in_declaration_order(self):
        library = functions("zebra", "apple", "clamp", "clamp2")
        text = "clamp2(1) clamp(2) -- apple(3)\nlocal x = 'zebra' zebra = 1\napple = 2"
        assert libraries.functions_used(text, library) == ["zebra", "apple", "clamp", "clamp2"]

    def test_longer_name_is_not_a_use_of_shorter_one(self):
        library = functions("clamp", "clamp2")
        assert libraries.functions_used("clamp2(1)", library) == ["clamp2"]

    def test_nothing_used(self):
        assert libraries.functions_used("print(1)", functions("a", "b")) == []

    def test_names_inside_long_strings_are_ignored(self):
        assert libraries.functions_used("local s = [[ apple() ]]", functions("apple")) == []


class TestParseLocalNames:
    def test_params_locals_and_loop_variables(self):
        source = (
            "local function helper(a, b)\n"
            "\tlocal x, y = 1, 2\n"
            "\tlocal z\n"
            "\tfor i, v in pairs(t) do end\n"
            "\tfor n = 1, 10 do end\n"
            "\treturn a + x + i + n\n"
            "end\n"
        )
        assert libraries.parse_local_names(source) == {"a", "b", "x", "y", "z", "i", "v", "n"}

    def test_global_function_name_is_not_a_local_name(self):
        # Имена функций покрывает parse_functions — здесь только параметры.
        assert libraries.parse_local_names("function foo(x) end") == {"x"}

    def test_comments_and_strings_are_ignored(self):
        source = "-- local commented = 1\nlocal s = 'local fake = 2'\nlocal real = 3\n"
        assert libraries.parse_local_names(source) == {"real", "s"}

    def test_empty(self):
        assert libraries.parse_local_names("") == set()


class TestParseIncludes:
    def test_quotes_order_and_duplicates(self):
        source = 'include("a")\ninclude(\'b\')\ninclude("a")\ninclude( "c" )\n'
        assert libraries.parse_includes(source) == ["a", "b", "c"]

    def test_commented_out_include_is_ignored(self):
        source = '-- include("a")\n--[[ include("b") ]]\ninclude("c")\n'
        assert libraries.parse_includes(source) == ["c"]

    def test_long_string_is_ignored(self):
        assert libraries.parse_includes('local s = [[ include("a") ]]') == []

    def test_similar_identifiers_are_not_matched(self):
        assert libraries.parse_includes("my_include('a') xinclude('b')") == []

    def test_empty_names_are_skipped(self):
        assert libraries.parse_includes('include("") include("   ")') == []


class TestCollectWithIncludes:
    def test_merges_included_libraries(self):
        libraries.write_library("base", "function base_add(a, b) end\n")
        libraries.write_library("user", 'include("base")\nfunction user_sum(x) end\n')
        assert set(libraries.collect_functions_with_includes("user")) == {"base_add", "user_sum"}

    def test_transitive(self):
        libraries.write_library("c", "function c_fn() end")
        libraries.write_library("b", 'include("c")\nfunction b_fn() end')
        libraries.write_library("a", 'include("b")\nfunction a_fn() end')
        assert set(libraries.collect_functions_with_includes("a")) == {"a_fn", "b_fn", "c_fn"}

    def test_closer_library_wins_on_name_conflict(self):
        libraries.write_library("base", "function same() return 'base' end")
        libraries.write_library("user", 'include("base")\nfunction same() return \'user\' end')
        assert "'user'" in libraries.collect_functions_with_includes("user")["same"]

    def test_missing_libraries_are_skipped(self):
        assert libraries.collect_functions_with_includes("ghost") == {}
        libraries.write_library("a", 'include("ghost")\nfunction f() end')
        assert set(libraries.collect_functions_with_includes("a")) == {"f"}

    def test_cycle_does_not_recurse_forever(self):
        libraries.write_library("a", 'include("b")\nfunction fa() end')
        libraries.write_library("b", 'include("a")\nfunction fb() end')
        assert set(libraries.collect_functions_with_includes("a")) == {"fa", "fb"}


class TestApplyAndRemove:
    LIB = {
        "clamp": "function clamp(v, lo, hi)\n    return math.max(lo, math.min(v, hi))\nend",
        "helper": "function helper(x)\n    return x\nend",
        "clamp2": "function clamp2(x)\n    return clamp(x, 1, 2)\nend",
    }
    FILE = "function onTick()\n    output.setNumber(1, clamp(5, 0, 3))\nend\n"

    def test_apply_puts_marked_block_at_the_top(self):
        applied = libraries.apply_library(self.FILE, "vectors", self.LIB, ["clamp"])
        assert applied == (
            "-- >>>LIB:vectors>>>\n"
            "function clamp(v, lo, hi)\n    return math.max(lo, math.min(v, hi))\nend\n"
            "-- <<<LIB:vectors<<<\n"
            "\n"
        ) + self.FILE
        assert libraries.library_regions(applied) == [(1, 5, "vectors")]

    def test_apply_pulls_dependencies(self):
        applied = libraries.apply_library(self.FILE, "vectors", self.LIB, ["clamp2"])
        block = applied.split("-- <<<LIB:vectors<<<")[0]
        assert block.count("function ") == 2  # clamp2 + clamp, но не helper
        assert "function helper" not in applied

    def test_apply_without_used_functions_changes_nothing(self):
        assert libraries.apply_library(self.FILE, "vectors", self.LIB, []) == self.FILE

    def test_apply_replaces_the_old_block_and_moves_it_to_the_top(self):
        once = libraries.apply_library(self.FILE, "vectors", self.LIB, ["clamp"])
        edited = "-- leading comment\n" + once.replace("math.min", "math.max")  # правки в блоке
        twice = libraries.apply_library(edited, "vectors", self.LIB, ["clamp"])
        assert twice.count("-- >>>LIB:vectors>>>") == 1
        assert twice.startswith("-- >>>LIB:vectors>>>\nfunction clamp")
        assert twice.splitlines()[2] == "    return math.max(lo, math.min(v, hi))"  # тело — снова из библиотеки
        assert twice.endswith("-- leading comment\n\n" + self.FILE)

    def test_remove_restores_the_original_text(self):
        applied = libraries.apply_library(self.FILE, "vectors", self.LIB, ["clamp"])
        assert libraries.remove_library(applied, "vectors") == self.FILE

    def test_remove_of_not_applied_library_changes_nothing(self):
        assert libraries.remove_library(self.FILE, "vectors") == self.FILE

    def test_remove_when_other_text_precedes_the_block(self):
        applied = libraries.apply_library(self.FILE, "vectors", self.LIB, ["clamp"])
        with_prefix = "-- header\n\n" + applied
        assert libraries.remove_library(with_prefix, "vectors") == "-- header\n\n" + self.FILE

    def test_remove_leaves_no_blank_holes(self):
        applied = libraries.apply_library(self.FILE, "vectors", self.LIB, ["clamp"])
        assert libraries.remove_library(applied + "\n\n\n", "vectors") == self.FILE

    def test_applied_block_span(self):
        applied = libraries.apply_library(self.FILE, "vectors", self.LIB, ["clamp"])
        span = libraries.applied_block(applied, "vectors")
        assert applied[span[0]:span[1]].startswith("-- >>>LIB:vectors>>>")
        assert applied[span[0]:span[1]].rstrip().endswith("-- <<<LIB:vectors<<<")
        assert libraries.applied_block(self.FILE, "vectors") is None

    def test_two_libraries(self):
        other = {"alpha": "function alpha() end"}
        text = "function onTick()\n    alpha(clamp(1, 0, 2))\nend\n"
        applied = libraries.apply_library(text, "vectors", self.LIB, ["clamp"])
        applied = libraries.apply_library(applied, "extra", other, ["alpha"])
        assert [name for _s, _e, name in libraries.library_regions(applied)] == ["extra", "vectors"]
        assert libraries.remove_library(libraries.remove_library(applied, "extra"), "vectors") == text

    def test_regions_and_line_lookup(self):
        applied = libraries.apply_library(self.FILE, "vectors", self.LIB, ["clamp"])
        regions = libraries.library_regions(applied)
        assert libraries.library_at_line(1, regions) == "vectors"
        assert libraries.library_at_line(5, regions) == "vectors"
        assert libraries.library_at_line(6, regions) is None
        assert libraries.library_at_line(7, regions) is None  # строка onTick — код пользователя
        assert libraries.library_regions(self.FILE) == []

    def test_unterminated_marker_is_ignored(self):
        text = "-- >>>LIB:vectors>>>\nfunction clamp() end\n" + self.FILE
        assert libraries.library_regions(text) == []
        assert libraries.applied_block(text, "vectors") is None

    def test_regions_do_not_depend_on_library_existing(self):
        text = "-- >>>LIB:gone>>>\nfunction x() end\n-- <<<LIB:gone<<<\n" + self.FILE
        assert libraries.library_regions(text) == [(1, 3, "gone")]


class TestResolveDependencies:
    def test_transitive_closure_in_declaration_order(self):
        library = {
            "entry": "function entry() return mid() end",
            "mid": "function mid() return leaf() end",
            "leaf": "function leaf() return 1 end",
            "unused": "function unused() return entry() end",
        }
        assert libraries._resolve_dependencies(["entry"], library) == ["entry", "mid", "leaf"]

    def test_reverse_reference_alone_does_not_pull_a_function(self):
        library = {
            "main": "function main() return 1 end",
            "reverse": "function reverse() return main() end",
        }
        assert libraries._resolve_dependencies(["main"], library) == ["main"]

    def test_names_in_comments_and_strings_of_bodies_do_not_count(self):
        library = {
            "a": "function a() -- calls b()\n  local s = 'b()'\n  return 1 end",
            "b": "function b() end",
        }
        assert libraries._resolve_dependencies(["a"], library) == ["a"]
