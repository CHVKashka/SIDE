"""Локализация: словари полны, а t() ведёт себя предсказуемо."""

import json
import re
from pathlib import Path

import pytest

import src.i18n as i18n
from src.i18n import (
    DEFAULT_LANGUAGE,
    LANGUAGE_SETTING_KEY,
    REFERENCE_LANGUAGE,
    available_languages,
    get_language,
    load_saved_language,
    set_language,
    t,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
T_CALL = re.compile(r"""(?<![\w.])t\(\s*(["'])([^"']+)\1""")


@pytest.fixture(scope="module")
def dictionaries() -> dict[str, dict]:
    """Словари как они лежат на диске, без служебного `meta`."""
    result = {}
    for code in ("ru", "en"):
        data = json.loads((REPO_ROOT / "locales" / f"{code}.json").read_text(encoding="utf-8"))
        data.pop("meta", None)
        result[code] = data
    return result


def placeholders(text: str) -> list[str]:
    return sorted(PLACEHOLDER.findall(text))


class TestDictionaries:
    @pytest.mark.parametrize("code", ["ru", "en"])
    def test_every_value_is_a_non_empty_string(self, dictionaries, code):
        bad = {key: value for key, value in dictionaries[code].items() if not isinstance(value, str) or not value.strip()}
        assert bad == {}

    def test_languages_have_identical_key_sets(self, dictionaries):
        assert set(dictionaries["ru"]) == set(dictionaries["en"])

    def test_placeholders_match_between_languages(self, dictionaries):
        mismatched = {
            key for key in dictionaries["ru"]
            if placeholders(dictionaries["ru"][key]) != placeholders(dictionaries["en"][key])
        }
        assert mismatched == set()

    def test_available_languages_lists_both(self):
        codes = {lang["code"]: lang["name"] for lang in available_languages()}
        assert codes[REFERENCE_LANGUAGE] and codes["en"] == "English"
        for lang in available_languages():
            assert Path(lang["path"]).is_file()

    def test_reference_and_default_language_is_shipped(self, dictionaries):
        assert REFERENCE_LANGUAGE == DEFAULT_LANGUAGE == "ru"
        assert dictionaries[DEFAULT_LANGUAGE]


class TestKeysUsedByCode:
    """Ключ, забытый в словаре, показался бы пользователю сырой строкой «menu.file»."""

    def source_files(self):
        return [path for path in sorted((REPO_ROOT / "src").rglob("*.py")) + [REPO_ROOT / "main.py"]]

    @pytest.mark.parametrize("code", ["ru", "en"])
    def test_literal_keys_exist(self, dictionaries, code):
        used: dict[str, str] = {}
        for path in self.source_files():
            for match in T_CALL.finditer(path.read_text(encoding="utf-8")):
                used[match.group(2)] = path.name
        assert len(used) > 200  # сканер вообще находит вызовы t("...")
        missing = {key: used[key] for key in used if key not in dictionaries[code]}
        assert missing == {}

    @pytest.mark.parametrize("code", ["ru", "en"])
    def test_keys_from_lookup_tables_exist(self, dictionaries, code):
        from src.modules import editor_dock, input_dock, output_dock
        from src.ui.lua import lua_completion
        from src.ui.lua.lua_syntax_highlighter import GROUP_LABEL_KEYS
        from src.ui.theme.theme import FONT_FIELDS, THEME_FIELDS
        from src.ui.widgets.bool_input_widget import BUTTON_TYPE_LABELS

        indirect = set(lua_completion.KIND_LABELS.values()) | set(GROUP_LABEL_KEYS.values())
        indirect |= {label for _key, label in FONT_FIELDS} | {label for _key, label in THEME_FIELDS}
        indirect |= {key for key, _hard, _breaks in editor_dock.MINIFY_MODES}
        indirect |= set(BUTTON_TYPE_LABELS.values())
        indirect |= {label for _value, label in output_dock.BROADCAST_SPECIAL_OPTIONS}
        indirect |= {label for _value, label in input_dock.RECEIVE_SPECIAL_OPTIONS}
        indirect |= {output_dock.BOOL_ON_LABEL, output_dock.BOOL_OFF_LABEL}
        assert len(indirect) > 20
        assert {key for key in indirect if key not in dictionaries[code]} == set()

    def test_lookup_tables_are_complete(self):
        from src.ui.input_sources import BUTTON_TYPES
        from src.ui.lua.lua_completion import (
            KIND_CLASS,
            KIND_ENTRYPOINT,
            KIND_FUNCTION,
            KIND_KEYWORD,
            KIND_LABELS,
            KIND_VARIABLE,
        )
        from src.ui.widgets.bool_input_widget import BUTTON_TYPE_LABELS

        assert set(BUTTON_TYPE_LABELS) == set(BUTTON_TYPES)
        assert set(KIND_LABELS) == {KIND_KEYWORD, KIND_FUNCTION, KIND_VARIABLE, KIND_CLASS, KIND_ENTRYPOINT}


class TestTranslate:
    def test_known_key(self):
        assert t("menu.file") == "Файл"

    def test_kwargs_are_substituted(self):
        assert t("project.file_exists", name="x.lua") == "Файл «x.lua» уже существует."

    def test_values_are_converted_to_text(self):
        assert t("project.file_exists", name=7) == "Файл «7» уже существует."

    def test_unknown_placeholder_is_left_as_is(self):
        assert t("project.file_exists", other="q") == "Файл «{name}» уже существует."

    def test_missing_key_returns_the_key(self):
        assert t("no.such.key") == "no.such.key"

    def test_empty_key(self):
        assert t("") == ""

    def test_fallback_to_reference_language_when_key_is_missing(self, monkeypatch):
        monkeypatch.setitem(i18n._cache, "en", {})  # как если бы в en ключ забыли
        i18n._current_code = "en"
        assert t("menu.file") == "Файл"

    def test_fallback_to_key_when_missing_everywhere(self, monkeypatch):
        monkeypatch.setitem(i18n._cache, "en", {})
        i18n._current_code = "en"
        assert t("ghost.key") == "ghost.key"

    def test_switching_language_changes_output(self):
        set_language("en")
        assert get_language() == "en"
        assert t("menu.file") == "File"
        set_language("ru")
        assert t("menu.file") == "Файл"

    def test_builtin_group_labels_are_translated_custom_are_not(self):
        from src.ui.lua.lua_syntax_highlighter import GROUP_LABEL_KEYS, translate_group_label

        assert {"Ключевые слова", "Комментарии", "Библиотеки"} <= set(GROUP_LABEL_KEYS)
        assert GROUP_LABEL_KEYS["Ключевые слова"] == "syntax.keyword"
        set_language("en")
        assert translate_group_label("Ключевые слова") == t("syntax.keyword") != "Ключевые слова"
        assert translate_group_label("Моя собственная группа") == "Моя собственная группа"


class TestSavedLanguage:
    def test_default_when_never_saved(self):
        assert load_saved_language() == DEFAULT_LANGUAGE

    def test_saved_language_is_restored(self):
        set_language("en")
        i18n._current_code = DEFAULT_LANGUAGE
        assert load_saved_language() == "en"
        assert get_language() == "en"

    def test_unknown_saved_language_falls_back_to_default(self):
        from src.ui.settings import get_settings

        get_settings().setValue(LANGUAGE_SETTING_KEY, "xx-no-such-locale")
        assert load_saved_language() == DEFAULT_LANGUAGE

    def test_unreadable_locale_files_are_ignored(self, tmp_path, monkeypatch):
        monkeypatch.setattr(i18n, "LOCALES_DIR", tmp_path)
        monkeypatch.setattr(i18n, "_cache", {})  # не портим кэш настоящих словарей другим тестам
        assert available_languages() == []
        (tmp_path / "broken.json").write_text("{", encoding="utf-8")
        (tmp_path / "list.json").write_text("[]", encoding="utf-8")
        assert available_languages() == []
        assert load_saved_language() == DEFAULT_LANGUAGE
