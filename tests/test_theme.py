"""Темы: генерация QSS и именованные темы на диске."""

import json
import re
from pathlib import Path

import pytest

from src.ui.theme import theme_manager
from src.ui.theme.theme import DEFAULT_THEME, FONT_FIELDS, THEME_FIELDS, render_qss

REPO_ROOT = Path(__file__).resolve().parent.parent
COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


class TestDefaultTheme:
    def test_covers_every_editable_field_and_nothing_else(self):
        field_keys = {key for key, _label in THEME_FIELDS if key is not None} | {key for key, _label in FONT_FIELDS}
        assert set(DEFAULT_THEME) == field_keys

    def test_headers_are_not_fields(self):
        assert sum(1 for key, _label in THEME_FIELDS if key is None) >= 5
        assert all(key is not None for key, _label in FONT_FIELDS)

    def test_colors_are_well_formed(self):
        for key, value in DEFAULT_THEME.items():
            if key not in ("ui_font_family", "code_font_family"):
                assert COLOR.match(value), key

    def test_every_field_reaches_the_ui(self):
        # Цвет либо подставляется в QSS, либо читается кодом по имени поля
        # (например, console_pause_text — цвет строки паузы в консоли).
        qss = render_qss({})
        source = "\n".join(path.read_text(encoding="utf-8") for path in (REPO_ROOT / "src").rglob("*.py"))
        unused = [key for key, value in DEFAULT_THEME.items() if value not in qss and f'"{key}"' not in source]
        assert unused == []
        assert "console_pause_text" in source  # сам механизм «поле читается кодом» используется

    def test_no_unsubstituted_placeholders(self):
        assert "$" not in render_qss({})
        assert "$" not in render_qss({**DEFAULT_THEME, "window_bg": "#010203"})


class TestRenderQss:
    def test_partial_theme_is_completed_from_defaults(self):
        assert render_qss({}) == render_qss(DEFAULT_THEME)

    def test_overridden_value_is_used(self):
        qss = render_qss({"window_bg": "#010203", "editor_bg": "#040506"})
        assert "background: #010203;" in qss
        assert "#040506" in qss

    def test_fonts_are_quoted(self):
        qss = render_qss({"ui_font_family": "My Font", "code_font_family": "Code Font"})
        assert 'font-family: "My Font"' in qss
        assert 'font-family: "Code Font"' in qss

    def test_unknown_keys_are_ignored(self):
        assert render_qss({"unknown_key": "#FFFFFF"}) == render_qss({})

    def test_braces_of_qss_survive_substitution(self):
        # string.Template, а не str.format: фигурные скобки самого QSS не трогаются.
        assert "QMainWindow {" in render_qss({})
        assert render_qss({}) == render_qss({"window_bg": "{not"}).replace("{not", DEFAULT_THEME["window_bg"])

    def test_close_icon_points_to_a_real_file(self):
        from src.ui.app_icons import icon_url

        assert Path(icon_url("close")).is_file()
        assert "\\" not in icon_url("close")  # прямые слэши — так понимают Qt-стили
        assert icon_url("close") in render_qss({})

    def test_version_badge_and_update_button_colors(self):
        qss = render_qss({})
        assert "#versionBadge {" in qss
        assert "#updateButton {" in qss
        assert "background: #3C3F41;" in qss
        assert "background: #4897FF;" in qss


class TestNamedThemes:
    def test_empty_dir(self):
        assert theme_manager.list_themes() == []

    def test_save_and_load_merges_with_defaults(self):
        theme_manager.save_theme("Night", {"window_bg": "#010203", "highlighter": {"groups": []}})
        assert theme_manager.list_themes() == ["Night"]
        loaded = theme_manager.load_theme("Night")
        assert loaded["window_bg"] == "#010203"
        assert loaded["editor_bg"] == DEFAULT_THEME["editor_bg"]  # остальное — из заводской
        assert loaded["highlighter"] == {"groups": []}

    def test_saved_file_holds_only_what_was_saved(self):
        theme_manager.save_theme("Night", {"window_bg": "#010203"})
        stored = json.loads((theme_manager.THEMES_DIR / "Night.json").read_text(encoding="utf-8"))
        assert stored == {"window_bg": "#010203"}

    def test_cyrillic_names_and_content_are_not_escaped(self):
        theme_manager.save_theme("Моя тема", {"ui_font_family": "Шрифт"})
        assert theme_manager.list_themes() == ["Моя тема"]
        assert "Шрифт" in (theme_manager.THEMES_DIR / "Моя тема.json").read_text(encoding="utf-8")

    def test_list_is_sorted(self):
        for name in ("b", "a", "C"):
            theme_manager.save_theme(name, {})
        assert theme_manager.list_themes() == ["C", "a", "b"]

    @pytest.mark.parametrize("name, filename", [
        ('Bad: name?', "Bad_ name_"), ("a/b\\c", "a_b_c"), ("  ", "theme"), ("", "theme"),
    ])
    def test_unsafe_filename_characters_are_replaced(self, name, filename):
        theme_manager.save_theme(name, {})
        assert [path.name for path in theme_manager.THEMES_DIR.iterdir()] == [filename + ".json"]

    def test_load_missing_theme_raises(self):
        with pytest.raises(OSError):
            theme_manager.load_theme("ghost")

    def test_load_theme_that_is_not_an_object_raises(self):
        (theme_manager.THEMES_DIR / "List.json").write_text("[1, 2]", encoding="utf-8")
        with pytest.raises(ValueError):
            theme_manager.load_theme("List")

    def test_delete(self):
        theme_manager.save_theme("gone", {})
        theme_manager.delete_theme("gone")
        assert theme_manager.list_themes() == []
        theme_manager.delete_theme("gone")  # уже нет — не ошибка

    def test_active_theme_name(self):
        assert theme_manager.get_active_theme_name() is None
        theme_manager.set_active_theme_name("Night")
        assert theme_manager.get_active_theme_name() == "Night"
        theme_manager.set_active_theme_name(None)
        assert theme_manager.get_active_theme_name() is None


class TestLoadActiveTheme:
    """`load_active_theme()` вызывается в main() до создания окна — исключение
    из неё означало бы, что приложение не запускается, пока файл не удалить."""

    def test_default_when_nothing_selected(self):
        assert theme_manager.load_active_theme() == DEFAULT_THEME

    def test_default_when_selected_theme_file_is_gone(self):
        theme_manager.set_active_theme_name("vanished")
        assert theme_manager.load_active_theme() == DEFAULT_THEME

    def test_selected_theme(self):
        theme_manager.save_theme("Night", {"window_bg": "#010203"})
        theme_manager.set_active_theme_name("Night")
        assert theme_manager.load_active_theme()["window_bg"] == "#010203"

    @pytest.mark.parametrize("content", [
        '{"window_bg": "#111111", ',      # оборвался при записи
        "not json at all",
        "[1, 2, 3]",                      # не объект
        "null",
        '"just a string"',
    ])
    def test_corrupt_theme_file_falls_back_to_default(self, content):
        path = theme_manager.THEMES_DIR / "Broken.json"
        path.write_text(content, encoding="utf-8")
        theme_manager.set_active_theme_name("Broken")
        assert theme_manager.load_active_theme() == DEFAULT_THEME
        assert theme_manager.get_active_theme_name() == "Broken"  # выбор не сброшен — починят и вернётся

    def test_try_load_theme_is_tolerant_too(self):
        (theme_manager.THEMES_DIR / "Broken.json").write_text("{", encoding="utf-8")
        assert theme_manager.try_load_theme("Broken") == DEFAULT_THEME
        assert theme_manager.try_load_theme("ghost") == DEFAULT_THEME


class TestShippedTheme:
    """Единственная тема в репозитории (только чтение)."""

    @pytest.fixture(scope="class")
    def theme(self):
        path = REPO_ROOT / "themes" / "PyCharm Darcula.json"
        if not path.is_file():
            pytest.skip("файл темы отсутствует")
        return json.loads(path.read_text(encoding="utf-8"))

    def test_only_known_keys(self, theme):
        assert set(theme) <= set(DEFAULT_THEME) | {"highlighter"}

    def test_colors_are_well_formed(self, theme):
        for key, value in theme.items():
            if key != "highlighter":
                assert COLOR.match(value), key

    def test_highlighter_groups_are_complete_entries(self, theme):
        groups = theme.get("highlighter", {}).get("groups", [])
        assert groups
        for group in groups:
            assert {"key", "label", "color"} <= set(group)
            assert COLOR.match(group["color"])
            assert "words" in group or "pattern" in group or group.get("kind") == "parameters"
