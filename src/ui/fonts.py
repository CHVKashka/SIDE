from pathlib import Path

from PyQt6.QtGui import QFontDatabase

FONTS_DIR = Path(__file__).resolve().parent.parent / "fonts"

DEFAULT_UI_FONT_FAMILY = "Roboto"
DEFAULT_CODE_FONT_FAMILY = "JetBrains Mono"

_loaded_families: list[str] | None = None


def load_bundled_fonts() -> list[str]:
    """Регистрирует шрифты из `src/fonts` в реестре приложения (нужен уже
    созданный QApplication) — как только зарегистрированы, их семейства
    доступны в любом QFont/QSS без установки в систему. Идемпотентно:
    повторные вызовы просто возвращают тот же список без перезагрузки.

    Roboto и Science Gothic поставляются переменными шрифтами (один-два
    файла на всё семейство весов/ширин) — загружаем только их, не
    статические инстансы в `static/` (иначе Qt зарегистрирует десятки
    отдельных "семейств" вроде "Roboto Condensed Black"). Space Mono —
    4 обычных статических файла (regular/bold/italic/bold italic) прямо в
    корне папки шрифта, Qt сводит их в одно семейство с этими начертаниями.

    JetBrains Mono устроен иначе, чем остальные три: сами файлы лежат на
    уровень глубже (`JetBrains_Mono/fonts/ttf/`, не в корне папки шрифта), и
    там же вперемешку 16 файлов — 8 обычных начертаний (Thin..ExtraBold,
    включая Regular/Bold/Italic/BoldItalic) и те же 8 в варианте "NL" (без
    лигатур), который зарегистрировался бы как отдельное семейство
    "JetBrains Mono NL". Берём явно только 4 базовых начертания
    (regular/bold/italic/bold italic) без "NL" и без промежуточных весов —
    ровно тот же принцип, что и для Space Mono.
    """
    global _loaded_families
    if _loaded_families is not None:
        return _loaded_families

    font_files: list[Path] = []

    roboto_dir = FONTS_DIR / "Roboto"
    font_files.extend(sorted(roboto_dir.glob("*VariableFont*.ttf")))

    science_gothic_dir = FONTS_DIR / "Science_Gothic"
    font_files.extend(sorted(science_gothic_dir.glob("*VariableFont*.ttf")))

    space_mono_dir = FONTS_DIR / "Space_Mono"
    font_files.extend(sorted(space_mono_dir.glob("*.ttf")))

    jetbrains_mono_dir = FONTS_DIR / "JetBrains_Mono" / "fonts" / "ttf"
    font_files.extend(
        jetbrains_mono_dir / f"JetBrainsMono-{style}.ttf"
        for style in ("Regular", "Bold", "Italic", "BoldItalic")
    )

    families: list[str] = []
    for font_path in font_files:
        font_id = QFontDatabase.addApplicationFont(str(font_path))
        if font_id == -1:
            continue
        for family in QFontDatabase.applicationFontFamilies(font_id):
            if family not in families:
                families.append(family)

    _loaded_families = families
    return families
