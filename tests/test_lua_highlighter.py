"""Подсветка синтаксиса Lua: группы, раскраска, сериализация состояния в тему."""

import json
from pathlib import Path

import pytest
from PyQt6.QtGui import QColor, QTextDocument

from src.ui.lua.lua_syntax_highlighter import (
    DEFAULT_GROUPS,
    GROUP_LABEL_KEYS,
    INCLUDED_LIBRARY_DEFAULT_COLOR,
    INCLUDED_LIBRARY_GROUP_LABEL,
    LIBRARY_DEFAULT_COLOR,
    LIBRARY_GROUP_LABEL,
    LUA_KEYWORDS,
    LuaSyntaxHighlighter,
    _slugify,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_COLORS = {group.key: group.color.lower() for group in DEFAULT_GROUPS}
DEFAULT_KEYS = [group.key for group in DEFAULT_GROUPS]


@pytest.fixture
def doc() -> QTextDocument:
    return QTextDocument()


@pytest.fixture
def hl(doc) -> LuaSyntaxHighlighter:
    return LuaSyntaxHighlighter(doc)


def color_at(doc: QTextDocument, position: int) -> str | None:
    """Цвет символа в позиции: последняя наложенная группа перекрывает ранние."""
    block = doc.findBlock(position)
    rel = position - block.position()
    color = None
    for rng in block.layout().formats():
        if rng.start <= rel < rng.start + rng.length:
            color = rng.format.foreground().color().name()
    return color


def set_text(doc: QTextDocument, hl: LuaSyntaxHighlighter, text: str) -> None:
    """Текст + синхронная переподсветка: QSyntaxHighlighter сам откладывает
    работу до очереди событий (даже processEvents не гарантирует), а тесту
    раскраска нужна сразу после установки текста."""
    doc.setPlainText(text)
    hl.rehighlight()


class TestDefaults:
    def test_default_groups_are_loaded_in_order(self, hl):
        assert [key for key, _label in hl.all_categories()] == DEFAULT_KEYS
        assert [label for _key, label in hl.all_categories()] == [g.label for g in DEFAULT_GROUPS]

    def test_group_classification(self, hl):
        assert hl.is_word_group("keyword") and not hl.is_pattern_group("keyword")
        assert hl.is_pattern_group("number") and not hl.is_word_group("number")
        assert hl.is_parameter_group("parameters")
        assert not hl.is_word_group("parameters") and not hl.is_pattern_group("parameters")

    def test_default_word_boundaries(self, hl):
        # Ключевые слова ищутся по границам слов, операторы — как символы.
        assert hl._patterns["keyword"].pattern().startswith(r"\b")
        assert not hl._patterns["operators"].pattern().startswith(r"\b")

    def test_default_content(self, hl):
        assert tuple(hl.words_for("keyword")) == tuple(sorted(LUA_KEYWORDS))
        assert hl.words_for("точки_входа") == ["onTick", "onDraw", "httpReply"]
        assert "math" in hl.words_for("math")


class TestHighlighting:
    def test_keywords_operators_numbers(self, doc, hl):
        text = "local x = 1"
        set_text(doc, hl, text)
        assert color_at(doc, 0) == DEFAULT_COLORS["keyword"]                # local
        assert color_at(doc, text.index("=")) == DEFAULT_COLORS["operators"]
        assert color_at(doc, text.rindex("1")) == DEFAULT_COLORS["number"]
        assert color_at(doc, text.index("x")) is None                      # просто переменная

    def test_word_boundary_prevents_substrings(self, doc, hl):
        set_text(doc, hl, "ifx notflag")
        for position in range(len("ifx notflag")):
            assert color_at(doc, position) is None, position

    def test_strings(self, doc, hl):
        set_text(doc, hl, 's = "hi" .. str')
        assert color_at(doc, 4) == DEFAULT_COLORS["string"]
        assert color_at(doc, 10) == DEFAULT_COLORS["operators"]  # ..
        set_text(doc, hl, "s = 'hi'")
        assert color_at(doc, 4) == DEFAULT_COLORS["string"]

    def test_comment_overrides_earlier_groups(self, doc, hl):
        set_text(doc, hl, "-- local x = 1")
        for position in range(len("-- local x = 1")):
            assert color_at(doc, position) == DEFAULT_COLORS["comment"], position

    def test_function_calls(self, doc, hl):
        set_text(doc, hl, "foo(x)")
        assert color_at(doc, 0) == DEFAULT_COLORS["call"]
        assert color_at(doc, 4) is None  # аргумент — просто переменная

    def test_debug_functions_override_calls(self, doc, hl):
        set_text(doc, hl, "print(1)")
        assert color_at(doc, 0) == DEFAULT_COLORS["дебаг_функции"]

    def test_entry_points_and_api_words(self, doc, hl):
        set_text(doc, hl, "function onTick() input.getNumber(1) output.setNumber(1, 2) end")
        assert color_at(doc, 9) == DEFAULT_COLORS["точки_входа"]
        assert color_at(doc, 19) == DEFAULT_COLORS["ввод"]      # input
        assert color_at(doc, 25) == DEFAULT_COLORS["ввод"]      # getNumber
        assert color_at(doc, 44) == DEFAULT_COLORS["вывод"]     # output
        assert color_at(doc, 51) == DEFAULT_COLORS["вывод"]     # setNumber

    def test_math_table_and_methods(self, doc, hl):
        set_text(doc, hl, "math.floor(x)")
        assert color_at(doc, 0) == DEFAULT_COLORS["math"]
        assert color_at(doc, 5) == DEFAULT_COLORS["методы_math"]

    def test_parameters_of_function_declarations(self, doc, hl):
        text = "function f(a, b)"
        set_text(doc, hl, text)
        assert color_at(doc, text.index("a")) == DEFAULT_COLORS["parameters"]
        assert color_at(doc, text.index("b")) == DEFAULT_COLORS["parameters"]
        assert color_at(doc, text.index("f(")) == DEFAULT_COLORS["call"]

    def test_multiline_documents(self, doc, hl):
        text = "local x = 1\n-- comment\ny = \"str\""
        set_text(doc, hl, text)
        assert color_at(doc, 0) == DEFAULT_COLORS["keyword"]
        assert color_at(doc, text.index("--")) == DEFAULT_COLORS["comment"]
        assert color_at(doc, text.index('"str"') + 1) == DEFAULT_COLORS["string"]


class TestLibraryGroups:
    def test_libraries_are_created_updated_and_removed(self, doc, hl):
        hl.set_library_functions(["myFunc", "other"])
        assert "библиотеки" in dict(hl.all_categories())
        assert hl.words_for("библиотеки") == ["myFunc", "other"]
        set_text(doc, hl, "myFunc()")
        assert color_at(doc, 0) == QColor(LIBRARY_DEFAULT_COLOR).name()
        set_text(doc, hl, "myFunct = 1")  # по границам слов myFunc не выделяется
        assert color_at(doc, 0) is None

        hl.set_library_functions(["only"])
        assert dict(hl.all_categories())["библиотеки"] == LIBRARY_GROUP_LABEL
        assert hl.words_for("библиотеки") == ["only"]

        hl.set_library_functions([])
        assert "библиотеки" not in dict(hl.all_categories())

    def test_library_names_in_comments_stay_comments(self, doc, hl):
        hl.set_library_functions(["myFunc"])
        set_text(doc, hl, "-- myFunc")
        assert color_at(doc, 3) == DEFAULT_COLORS["comment"]

    def test_included_library_group_is_separate(self, hl):
        hl.set_library_functions(["mine"])
        hl.set_included_library_functions(["fromInclude"])
        labels = dict(hl.all_categories())
        assert labels["библиотеки"] == LIBRARY_GROUP_LABEL
        assert labels["функции_include"] == INCLUDED_LIBRARY_GROUP_LABEL
        assert hl.words_for("функции_include") == ["fromInclude"]
        hl.set_included_library_functions([])
        assert "функции_include" not in dict(hl.all_categories())


class TestEditingGroups:
    def test_add_word_group_slugifies_and_deduplicates(self, hl):
        key = hl.add_word_group("Моя группа!", ["a", "b"], QColor("#010203"))
        assert key == "моя_группа"
        assert dict(hl.all_categories())[key] == "Моя группа!"
        assert hl.words_for(key) == ["a", "b"]
        assert hl.color_for(key).name() == "#010203"
        assert hl.add_word_group("Моя группа!", ["c"], QColor("#010203")) == "моя_группа_2"

    def test_add_word_group_requires_label_and_words(self, hl):
        with pytest.raises(ValueError):
            hl.add_word_group("  ", ["a"], QColor("#000000"))
        with pytest.raises(ValueError):
            hl.add_word_group("Имя", [], QColor("#000000"))

    def test_rename_changes_the_key(self, hl):
        new_key = hl.update_word_group("keyword", "Ключевые слова!", list(LUA_KEYWORDS), QColor("#000000"))
        assert new_key == "ключевые_слова"
        assert "keyword" not in dict(hl.all_categories())
        assert dict(hl.all_categories())[new_key] == "Ключевые слова!"
        assert hl._patterns[new_key].pattern().startswith(r"\b")  # граница слов сохранена

    def test_pattern_group_validation(self, hl):
        with pytest.raises(ValueError):
            hl.update_pattern_group("number", "Числа", "(unclosed", QColor("#000000"))

    def test_remove_group(self, hl):
        hl.remove_group("keyword")
        assert "keyword" not in dict(hl.all_categories())
        hl.remove_group("parameters")

    def test_reset_to_defaults(self, hl):
        hl.remove_group("keyword")
        hl.add_word_group("Своя", ["a"], QColor("#000000"))
        hl.reset_to_defaults()
        assert [key for key, _ in hl.all_categories()] == DEFAULT_KEYS

    def test_slugify(self):
        assert _slugify("Моя группа!") == "моя_группа"
        assert _slugify("   ") == "group"
        assert _slugify("Ввод/вывод") == "ввод_вывод"


class TestThemeState:
    """to_theme_dict/import_state: состояние — часть JSON темы."""

    def test_round_trip_preserves_groups(self, hl):
        hl.add_word_group("Своя", ["a"], QColor("#010203"))
        hl.set_library_functions(["myFunc"])
        state = hl.to_theme_dict()
        hl2 = LuaSyntaxHighlighter(QTextDocument(), state)
        assert hl2.to_theme_dict() == state

    def test_round_trip_preserves_word_boundary_bold_italic(self, doc):
        # Регрессия: раньше to_theme_dict не записывал word_boundary/bold/italic,
        # и после сохранения темы терялись границы слов у ключевых слов
        # («ifx» подсвечивал «if») и курсив у комментариев.
        state = hl_state = LuaSyntaxHighlighter(doc).to_theme_dict()
        entries = {entry["key"]: entry for entry in state["groups"]}
        assert entries["keyword"]["word_boundary"] is True
        assert entries["comment"]["italic"] is True

        loaded = LuaSyntaxHighlighter(QTextDocument(), state)
        assert loaded._patterns["keyword"].pattern().startswith(r"\b")
        assert loaded.to_theme_dict() == state

    def test_flags_of_legacy_themes_are_inherited_from_defaults(self):
        # Темы, сохранённые старой версией (без word_boundary/bold/italic),
        # включая поставляемую «PyCharm Darcula», не должны терять флаги.
        state = {"groups": [
            {"key": "keyword", "label": "Ключевые слова", "color": "#c32669", "words": list(LUA_KEYWORDS)},
            {"key": "comment", "label": "Комментарии", "color": "#808080", "pattern": "--.*"},
        ]}
        loaded = LuaSyntaxHighlighter(QTextDocument(), state)
        assert loaded._patterns["keyword"].pattern().startswith(r"\b")
        assert loaded._formats["comment"].fontItalic()

    def test_explicit_boundary_false_is_respected(self):
        state = {"groups": [{"key": "keyword", "label": "Ключевые", "color": "#c32669",
                             "words": list(LUA_KEYWORDS), "word_boundary": False}]}
        loaded = LuaSyntaxHighlighter(QTextDocument(), state)
        assert not loaded._patterns["keyword"].pattern().startswith(r"\b")

    def test_invalid_regex_falls_back_to_literal_word_group(self):
        # Регрессия: недопустимое выражение в файле темы роняло to_theme_dict
        # (KeyError) при сохранении темы.
        state = {"groups": [{"key": "bad", "label": "Плохая", "color": "#123456", "pattern": "["}]}
        loaded = LuaSyntaxHighlighter(QTextDocument(), state)
        assert loaded.is_word_group("bad") and not loaded.is_pattern_group("bad")
        assert loaded.words_for("bad") == ["["]
        exported = loaded.to_theme_dict()
        assert {entry["key"]: entry for entry in exported["groups"]}["bad"]["words"] == ["["]

    def test_whitespace_pattern_is_dropped(self):
        state = {"groups": [{"key": "empty", "label": "Пустая", "color": "#123456", "pattern": "   "}]}
        loaded = LuaSyntaxHighlighter(QTextDocument(), state)
        assert dict(loaded.all_categories())["empty"] == "Пустая"
        loaded.to_theme_dict()  # не падает

    @pytest.mark.parametrize("entry", [
        {}, {"label": "нет ключа", "color": "#000000"},
        {"key": "no-label", "color": "#000000"},   # подпись берётся из ключа
    ])
    def test_odd_entries(self, entry):
        loaded = LuaSyntaxHighlighter(QTextDocument(), {"groups": [entry]})
        if entry.get("key"):
            assert dict(loaded.all_categories())[entry["key"]]

    def test_missing_groups_means_defaults(self):
        assert LuaSyntaxHighlighter(QTextDocument(), {}).to_theme_dict() == \
            LuaSyntaxHighlighter(QTextDocument(), None).to_theme_dict()

    def test_parameters_kind_survives_round_trip(self):
        state = LuaSyntaxHighlighter(QTextDocument()).to_theme_dict()
        loaded = LuaSyntaxHighlighter(QTextDocument(), state)
        assert loaded.is_parameter_group("parameters")


class TestShippedTheme:
    """Тема из репозитория: единственный «настоящий» файл состояния."""

    @pytest.fixture(scope="class")
    def state(self):
        path = REPO_ROOT / "themes" / "PyCharm Darcula.json"
        if not path.is_file():
            pytest.skip("файл темы отсутствует")
        return json.loads(path.read_text(encoding="utf-8")).get("highlighter", {})

    def test_loads_with_defaults_flags(self, state):
        hl = LuaSyntaxHighlighter(QTextDocument(), state)
        assert [key for key, _ in hl.all_categories()]  # группы загрузились
        assert hl._patterns["keyword"].pattern().startswith(r"\b")
        assert hl._formats["comment"].fontItalic()

    def test_entries_have_known_shape(self, state):
        for group in state["groups"]:
            assert {"key", "label", "color"} <= set(group)
            assert "words" in group or "pattern" in group or group.get("kind") == "parameters"
