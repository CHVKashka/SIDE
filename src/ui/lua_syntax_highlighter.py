import json
import re
from dataclasses import dataclass

from PyQt6.QtCore import QRegularExpression
from PyQt6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextDocument

from src.ui.settings import get_settings

LUA_KEYWORDS = (
    "and", "break", "do", "else", "elseif", "end", "false", "for",
    "function", "goto", "if", "in", "local", "nil", "not", "or",
    "repeat", "return", "then", "true", "until", "while",
)

LUA_OPERATORS = ("==", "~=", "<=", ">=", "..", "<", ">", "=", "+", "-", "*", "/", "%", "^", "#")

CUSTOM_GROUPS_SETTING = "LuaHighlighter/custom_groups"
CUSTOM_KEY_PREFIX = "custom_"
LUA_HIGHLIGHTER_GROUP = "LuaHighlighter"


@dataclass(frozen=True)
class HighlightCategory:
    key: str
    label: str
    default_color: str
    bold: bool = False
    italic: bool = False
    default_words: tuple[str, ...] | None = None
    word_boundary: bool = True
    default_pattern: str | None = None


# Цвета соответствуют классической теме PyCharm Darcula.
CATEGORIES: tuple[HighlightCategory, ...] = (
    HighlightCategory("keyword", "Ключевые слова", "#CC7832", default_words=LUA_KEYWORDS, word_boundary=True),
    HighlightCategory("operators", "Операторы", "#A9B7C6", default_words=LUA_OPERATORS, word_boundary=False),
    HighlightCategory("number", "Числа", "#6897BB", default_pattern=r"\b[0-9]+\.?[0-9]*\b"),
    HighlightCategory("string", "Строки", "#6A8759", default_pattern=r"\".*?\"|'.*?'"),
    HighlightCategory("call", "Вызовы функций", "#FFC66D", default_pattern=r"\b[A-Za-z_][A-Za-z0-9_]*(?=\s*\()"),
    HighlightCategory("comment", "Комментарии", "#808080", italic=True, default_pattern=r"--.*"),
)


def _slugify(label: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", label.strip().lower()).strip("_")
    return f"{CUSTOM_KEY_PREFIX}{slug or 'group'}"


def _build_word_pattern(words: list[str], boundary: bool) -> QRegularExpression:
    escaped = sorted({re.escape(word) for word in words if word.strip()}, key=len, reverse=True)
    body = "|".join(escaped)
    return QRegularExpression(rf"\b(?:{body})\b" if boundary else f"(?:{body})")


class LuaSyntaxHighlighter(QSyntaxHighlighter):
    """Подсветка синтаксиса Lua с настраиваемыми пользователем группами.

    Группы бывают двух видов:
    - словарные (`keyword`, `operators` и все пользовательские) — список
      слов/символов и цвет можно менять (`update_builtin_words` /
      `update_custom_group`); пользовательские группы можно ещё и удалять
      (`remove_custom_group`), встроенные — только редактировать;
    - по регулярному выражению (`number`, `string`, `call`, `comment`) —
      само выражение и цвет можно менять через `update_pattern_group`.

    Всё хранится в `config/settings.ini` (секция `LuaHighlighter`) и
    восстанавливается при следующем запуске. `reset_to_defaults()`
    возвращает все группы (и удаляет пользовательские) к заводским значениям.
    """

    def __init__(self, document: QTextDocument):
        super().__init__(document)
        self.settings = get_settings()

        self._formats: dict[str, QTextCharFormat] = {}
        self._labels: dict[str, str] = {}
        self._word_lists: dict[str, list[str]] = {}
        self._patterns: dict[str, QRegularExpression] = {}
        self._boundary: dict[str, bool] = {}
        self._structural_patterns: dict[str, QRegularExpression] = {}
        self._removable: set[str] = set()

        self._load_builtin_categories()
        self._load_custom_groups_into_state()
        self._rebuild_token_rules()

    def _load_builtin_categories(self) -> None:
        for category in CATEGORIES:
            color = self.settings.value(self._setting_key(category.key), category.default_color)
            self._formats[category.key] = self._make_format(color, bold=category.bold, italic=category.italic)
            self._labels[category.key] = category.label
            if category.default_words is not None:
                words = self._load_words(category.key, list(category.default_words))
                self._word_lists[category.key] = words
                self._boundary[category.key] = category.word_boundary
                self._patterns[category.key] = _build_word_pattern(words, category.word_boundary)
            elif category.default_pattern is not None:
                pattern_str = self._load_pattern(category.key, category.default_pattern)
                self._structural_patterns[category.key] = QRegularExpression(pattern_str)

    def _load_custom_groups_into_state(self) -> None:
        for group in self._load_custom_groups():
            key, label, color, words = group["key"], group["label"], group["color"], group["keywords"]
            self._formats[key] = self._make_format(color)
            self._labels[key] = label
            self._word_lists[key] = words
            self._boundary[key] = False
            self._patterns[key] = _build_word_pattern(words, False)
            self._removable.add(key)

    @staticmethod
    def _make_format(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        if bold:
            fmt.setFontWeight(QFont.Weight.Bold)
        if italic:
            fmt.setFontItalic(True)
        return fmt

    @staticmethod
    def _setting_key(key: str) -> str:
        return f"{LUA_HIGHLIGHTER_GROUP}/{key}_color"

    @staticmethod
    def _words_setting_key(key: str) -> str:
        return f"{LUA_HIGHLIGHTER_GROUP}/{key}_words"

    @staticmethod
    def _pattern_setting_key(key: str) -> str:
        return f"{LUA_HIGHLIGHTER_GROUP}/{key}_pattern"

    def is_removable(self, key: str) -> bool:
        return key in self._removable

    def is_word_group(self, key: str) -> bool:
        return key in self._word_lists

    def is_pattern_group(self, key: str) -> bool:
        return key in self._structural_patterns

    def all_categories(self) -> list[tuple[str, str]]:
        """Ключ и подпись каждой группы (встроенные, затем пользовательские) — для UI настроек."""
        return list(self._labels.items())

    def color_for(self, key: str) -> QColor:
        return self._formats[key].foreground().color()

    def words_for(self, key: str) -> list[str]:
        return list(self._word_lists.get(key, []))

    def pattern_for(self, key: str) -> str:
        return self._structural_patterns[key].pattern()

    def label_for(self, key: str) -> str:
        return self._labels[key]

    def set_color(self, key: str, color: QColor) -> None:
        self._formats[key].setForeground(color)
        if self.is_removable(key):
            self._persist_custom_groups()
        else:
            self.settings.setValue(self._setting_key(key), color.name())
        self.rehighlight()

    def update_builtin_words(self, key: str, words: list[str], color: QColor) -> None:
        """Редактирует список слов/символов и цвет встроенной словарной группы (`keyword`, `operators`)."""
        if self.is_removable(key) or key not in self._word_lists:
            raise ValueError("Эта группа не поддерживает редактирование списка слов")
        words = [word for word in words if word.strip()]
        if not words:
            raise ValueError("Нужно указать хотя бы одно ключевое слово")

        self._formats[key].setForeground(color)
        self._word_lists[key] = words
        self._patterns[key] = _build_word_pattern(words, self._boundary.get(key, True))
        self._rebuild_token_rules()

        self.settings.setValue(self._setting_key(key), color.name())
        self.settings.setValue(self._words_setting_key(key), json.dumps(words))
        self.rehighlight()

    def update_pattern_group(self, key: str, pattern: str, color: QColor) -> None:
        """Редактирует регулярное выражение и цвет группы `number`/`string`/`call`/`comment`."""
        if key not in self._structural_patterns:
            raise ValueError("Эта группа не поддерживает редактирование по регулярному выражению")
        pattern = pattern.strip()
        if not pattern:
            raise ValueError("Регулярное выражение не может быть пустым")
        regex = QRegularExpression(pattern)
        if not regex.isValid():
            raise ValueError(f"Некорректное регулярное выражение: {regex.errorString()}")

        self._formats[key].setForeground(color)
        self._structural_patterns[key] = regex
        self._rebuild_token_rules()

        self.settings.setValue(self._setting_key(key), color.name())
        self.settings.setValue(self._pattern_setting_key(key), pattern)
        self.rehighlight()

    def add_custom_group(self, label: str, keywords: list[str], color: QColor) -> str:
        keywords = [word for word in keywords if word.strip()]
        if not label.strip():
            raise ValueError("Название группы не может быть пустым")
        if not keywords:
            raise ValueError("Нужно указать хотя бы одно ключевое слово")

        key = _slugify(label)
        self._formats[key] = self._make_format(color.name())
        self._labels[key] = label.strip()
        self._word_lists[key] = keywords
        self._boundary[key] = False
        self._patterns[key] = _build_word_pattern(keywords, False)
        self._removable.add(key)
        self._rebuild_token_rules()

        self._persist_custom_groups()
        self.rehighlight()
        return key

    def update_custom_group(self, key: str, label: str, keywords: list[str], color: QColor) -> None:
        if not self.is_removable(key):
            raise ValueError("Встроенные группы нельзя переименовать")
        keywords = [word for word in keywords if word.strip()]
        if not label.strip():
            raise ValueError("Название группы не может быть пустым")
        if not keywords:
            raise ValueError("Нужно указать хотя бы одно ключевое слово")

        self._formats[key].setForeground(color)
        self._labels[key] = label.strip()
        self._word_lists[key] = keywords
        self._patterns[key] = _build_word_pattern(keywords, False)
        self._rebuild_token_rules()

        self._persist_custom_groups()
        self.rehighlight()

    def remove_custom_group(self, key: str) -> None:
        if not self.is_removable(key):
            raise ValueError("Встроенные группы нельзя удалить")

        self._formats.pop(key, None)
        self._labels.pop(key, None)
        self._word_lists.pop(key, None)
        self._patterns.pop(key, None)
        self._boundary.pop(key, None)
        self._removable.discard(key)
        self._rebuild_token_rules()

        self._persist_custom_groups()
        self.rehighlight()

    def reset_to_defaults(self) -> None:
        """Сбрасывает все группы к заводским значениям и удаляет пользовательские."""
        self.settings.beginGroup(LUA_HIGHLIGHTER_GROUP)
        self.settings.remove("")
        self.settings.endGroup()

        self._formats.clear()
        self._labels.clear()
        self._word_lists.clear()
        self._patterns.clear()
        self._boundary.clear()
        self._structural_patterns.clear()
        self._removable.clear()

        self._load_builtin_categories()
        self._rebuild_token_rules()
        self.rehighlight()

    def _rebuild_token_rules(self) -> None:
        word_rules = [(pattern, key) for key, pattern in self._patterns.items()]
        structural_rules = [(pattern, key) for key, pattern in self._structural_patterns.items() if key != "comment"]
        self._token_rules = structural_rules + word_rules

    def _load_words(self, key: str, default_words: list[str]) -> list[str]:
        raw = self.settings.value(self._words_setting_key(key), None)
        if not raw:
            return default_words
        try:
            loaded = json.loads(raw)
        except (TypeError, ValueError):
            return default_words
        return loaded if loaded else default_words

    def _load_pattern(self, key: str, default_pattern: str) -> str:
        raw = self.settings.value(self._pattern_setting_key(key), None)
        if not raw or not QRegularExpression(raw).isValid():
            return default_pattern
        return raw

    def _load_custom_groups(self) -> list[dict]:
        raw = self.settings.value(CUSTOM_GROUPS_SETTING, "")
        if not raw:
            return []
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return []

    def _persist_custom_groups(self) -> None:
        groups = [
            {
                "key": key,
                "label": self._labels[key],
                "color": self.color_for(key).name(),
                "keywords": self._word_lists[key],
            }
            for key in self._removable
        ]
        self.settings.setValue(CUSTOM_GROUPS_SETTING, json.dumps(groups))

    def highlightBlock(self, text: str) -> None:
        for pattern, key in self._token_rules:
            fmt = self._formats[key]
            match_iter = pattern.globalMatch(text)
            while match_iter.hasNext():
                match = match_iter.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), fmt)

        comment_format = self._formats["comment"]
        comment_iter = self._structural_patterns["comment"].globalMatch(text)
        while comment_iter.hasNext():
            match = comment_iter.next()
            self.setFormat(match.capturedStart(), match.capturedLength(), comment_format)
