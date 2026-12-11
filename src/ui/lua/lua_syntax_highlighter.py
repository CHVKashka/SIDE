import re
from dataclasses import dataclass

from PyQt6.QtCore import QRegularExpression
from PyQt6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextDocument

from src.i18n import t

LUA_KEYWORDS = (
    "and", "break", "do", "else", "elseif", "end", "false", "for",
    "function", "goto", "if", "in", "local", "nil", "not", "or",
    "repeat", "return", "then", "true", "until", "while",
)

LUA_OPERATORS = ("==", "~=", "<=", ">=", "..", "<", ">", "=", "+", "-", "*", "/", "%", "^", "#")

# Специальная словарная группа «Библиотеки» — имена функций включённых
# библиотек подсвечиваются зелёным. Это обычная редактируемая группа (её цвет
# можно поменять в настройках подсветки), только слова в ней обновляет
# MainWindow автоматически при включении/отключении библиотек.
LIBRARY_GROUP_LABEL = "Библиотеки"
LIBRARY_DEFAULT_COLOR = "#4CAF50"

# Специальная словарная группа для функций, которые в ТЕКУЩЕЙ открытой
# библиотеке на самом деле определены в ДРУГОЙ библиотеке, подключённой
# командой `include(...)` (см. `src.lua.libraries.parse_includes`). В отличие
# от группы «Библиотеки» выше (machine-wide список включённых библиотек, один
# на все файлы), эта пересчитывается MainWindow отдельно для каждой открытой
# вкладки библиотеки — см. `MainWindow._refresh_library_include_highlight`.
INCLUDED_LIBRARY_GROUP_LABEL = "Функции include"
INCLUDED_LIBRARY_DEFAULT_COLOR = "#3C00BE"

# Перевод подписей встроенных групп подсветки. Подписи хранятся в теме как
# есть (русские дефолтные или введённые пользователем), поэтому переводятся
# по точному совпадению со стартовой подписью; пользовательские имена —
# это данные пользователя, они не переводятся.
GROUP_LABEL_KEYS: dict[str, str] = {
    "Ключевые слова": "syntax.keyword",
    "Операторы": "syntax.operators",
    "Числа": "syntax.numbers",
    "Строки": "syntax.strings",
    "Вызовы функций": "syntax.function_calls",
    "Параметры функций": "syntax.parameters",
    "Дебаг функции": "syntax.debug_functions",
    "Точки входа": "syntax.entry_points",
    "Ввод": "syntax.input",
    "Вывод": "syntax.output",
    "math": "syntax.math",
    "Методы math": "syntax.math_methods",
    "Комментарии": "syntax.comments",
    LIBRARY_GROUP_LABEL: "syntax.libraries",
    INCLUDED_LIBRARY_GROUP_LABEL: "syntax.included_library_functions",
}


def translate_group_label(label: str) -> str:
    """Переводит подпись группы подсветки для показа в UI."""
    key = GROUP_LABEL_KEYS.get(label)
    return t(key) if key else label

# Находит список параметров любого объявления функции: `function name(...)`,
# `function tbl.method(...)`, `function tbl:method(...)`, `function(...)`
# (анонимная), опционально с `local` перед `function` — само слово `local`
# в паттерн включать не нужно, т.к. globalMatch ищет совпадение в любом месте строки.
PARAMETER_LIST_PATTERN = QRegularExpression(r"function\s*[\w:.]*\s*\(([^)]*)\)")
PARAMETER_IDENTIFIER_PATTERN = QRegularExpression(r"[A-Za-z_]\w*")


@dataclass(frozen=True)
class HighlightGroupDefault:
    key: str
    label: str
    color: str
    bold: bool = False
    italic: bool = False
    words: tuple[str, ...] | None = None
    word_boundary: bool = True
    pattern: str | None = None
    parameters: bool = False


# Стартовый набор групп — не привилегированный список, просто дефолтные
# значения. Пользователь может переименовать, изменить или удалить любую
# из них наравне со своими собственными группами.
# Перенесено из пользовательской темы "PyCharm Darcula" (доработанной
# вручную поверх исходной палитры): базовые группы + группы под Stormworks
# API (точки входа, ключевые функции, ввод/вывод, debug-функции).
DEFAULT_GROUPS: tuple[HighlightGroupDefault, ...] = (
    HighlightGroupDefault("keyword", "Ключевые слова", "#c32669", words=LUA_KEYWORDS, word_boundary=True),
    HighlightGroupDefault("operators", "Операторы", "#a9b7c6", words=LUA_OPERATORS, word_boundary=False),
    HighlightGroupDefault("number", "Числа", "#6897bb", pattern=r"\b[0-9]+\.?[0-9]*\b"),
    HighlightGroupDefault("string", "Строки", "#6a8759", pattern=r"\".*?\"|'.*?'"),
    HighlightGroupDefault("call", "Вызовы функций", "#A9B7C6", pattern=r"\b[A-Za-z_][A-Za-z0-9_]*(?=\s*\()"),
    HighlightGroupDefault("parameters", "Параметры функций", "#9876AA", parameters=True),
    HighlightGroupDefault(
        "дебаг_функции", "Дебаг функции", "#ff5500", words=("print", "include"), word_boundary=True,
    ),
    HighlightGroupDefault(
        "точки_входа", "Точки входа", "#1b6acc",
        words=("onTick", "onDraw", "httpReply"), word_boundary=True,
    ),
    HighlightGroupDefault(
        "ввод", "Ввод", "#01625f",
        words=("input", "getNumber", "getBool"), word_boundary=True,
    ),
    HighlightGroupDefault(
        "вывод", "Вывод", "#C65871",
        words=("output", "setNumber", "setBool"), word_boundary=True,
    ),
    HighlightGroupDefault("math", "math", "#005A96", words=("math",), word_boundary=True),
    HighlightGroupDefault(
        "методы_math", "Методы math", "#009696", pattern=r"(?<=\bmath\.)[A-Za-z_][A-Za-z0-9_]*",
    ),
    HighlightGroupDefault("comment", "Комментарии", "#808080", italic=True, pattern=r"--.*"),
)


def _slugify(label: str) -> str:
    slug = re.sub(r"[^\w]+", "_", label.strip().lower(), flags=re.UNICODE).strip("_")
    return slug or "group"


# Группа с тем же ключом из стартового набора — источник флагов (word_boundary/
# bold/italic) для записей темы, в которых их нет: старые темы сохранились без
# этих полей (до фикса to_theme_dict их вообще не записывали), и загрузка
# такой темы не должна молча лишать ключевые слова границ слов, а комментарии —
# курсива.
_DEFAULT_GROUP_BY_KEY: dict[str, HighlightGroupDefault] = {default.key: default for default in DEFAULT_GROUPS}


def _build_word_pattern(words: list[str], boundary: bool) -> QRegularExpression:
    escaped = sorted({re.escape(word) for word in words if word.strip()}, key=len, reverse=True)
    body = "|".join(escaped)
    return QRegularExpression(rf"\b(?:{body})\b" if boundary else f"(?:{body})")


class LuaSyntaxHighlighter(QSyntaxHighlighter):
    """Подсветка синтаксиса Lua: произвольный набор равноправных групп.

    Группа — словарная (список слов/символов, `is_word_group`), заданная
    регулярным выражением (`is_pattern_group`), либо особая группа
    "параметры функций" (`is_parameter_group`) — она находит имена
    переменных в списке параметров объявления функции
    (`function name(a, b)`), а не просто по regex на весь текст. Никаких
    "неудаляемых" встроенных групп нет: любую можно переименовать (кроме
    параметров функций — там нечего переименовывать по словам/паттерну,
    только цвет) и удалить через `update_word_group`/`update_pattern_group`/
    `remove_group`. `DEFAULT_GROUPS` — просто стартовый набор, к которому
    возвращает `reset_to_defaults()`.

    Порядок применения групп при подсветке = порядок их определения (важно
    для перекрывающихся совпадений — например, чтобы комментарии
    перекрывали подсветку внутри себя, если группа "Комментарии" идёт
    последней).

    Состояние — часть темы оформления (`to_theme_dict`/`import_state`),
    сохраняется через `HighlightSettingsDialog` в JSON темы.
    """

    def __init__(self, document: QTextDocument, initial_state: dict | None = None):
        super().__init__(document)

        self._formats: dict[str, QTextCharFormat] = {}
        self._labels: dict[str, str] = {}
        self._word_lists: dict[str, list[str]] = {}
        self._patterns: dict[str, QRegularExpression] = {}
        self._boundary: dict[str, bool] = {}
        self._regex_groups: dict[str, QRegularExpression] = {}
        self._parameter_groups: set[str] = set()

        self.import_state(initial_state or {})

    @staticmethod
    def _make_format(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        if bold:
            fmt.setFontWeight(QFont.Weight.Bold)
        if italic:
            fmt.setFontItalic(True)
        return fmt

    def is_word_group(self, key: str) -> bool:
        return key in self._word_lists

    def is_pattern_group(self, key: str) -> bool:
        return key in self._regex_groups

    def is_parameter_group(self, key: str) -> bool:
        return key in self._parameter_groups

    def all_categories(self) -> list[tuple[str, str]]:
        """Ключ и подпись каждой группы, в порядке определения — для UI настроек."""
        return list(self._labels.items())

    def color_for(self, key: str) -> QColor:
        return self._formats[key].foreground().color()

    def words_for(self, key: str) -> list[str]:
        return list(self._word_lists.get(key, []))

    def pattern_for(self, key: str) -> str:
        return self._regex_groups[key].pattern()

    def label_for(self, key: str) -> str:
        return self._labels[key]

    def _unique_key(self, label: str, exclude: str | None = None) -> str:
        base = _slugify(label)
        existing = set(self._labels) - ({exclude} if exclude else set())
        key = base
        suffix = 2
        while key in existing:
            key = f"{base}_{suffix}"
            suffix += 1
        return key

    def set_color(self, key: str, color: QColor) -> None:
        self._formats[key].setForeground(color)
        self.rehighlight()

    def add_word_group(self, label: str, words: list[str], color: QColor) -> str:
        """Добавляет новую словарную группу по списку ключевых слов/символов."""
        words = [word for word in words if word.strip()]
        if not label.strip():
            raise ValueError(t("highlight.group.name_required"))
        if not words:
            raise ValueError(t("highlight.group.keywords_required"))

        key = self._unique_key(label)
        self._formats[key] = self._make_format(color.name())
        self._labels[key] = label.strip()
        self._word_lists[key] = words
        self._boundary[key] = False
        self._patterns[key] = _build_word_pattern(words, False)
        self._rebuild_token_rules()
        self.rehighlight()
        return key

    def update_word_group(self, key: str, label: str, words: list[str], color: QColor) -> str:
        """Переименовывает/правит словарную группу. Возвращает (возможно новый) ключ."""
        words = [word for word in words if word.strip()]
        if not label.strip():
            raise ValueError(t("highlight.group.name_required"))
        if not words:
            raise ValueError(t("highlight.group.keywords_required"))

        new_label = label.strip()
        new_key = key if new_label == self._labels[key] else self._unique_key(new_label, exclude=key)
        boundary = self._boundary.get(key, False)
        if new_key != key:
            self._remove_key(key)

        self._formats[new_key] = self._make_format(color.name())
        self._labels[new_key] = new_label
        self._word_lists[new_key] = words
        self._boundary[new_key] = boundary
        self._patterns[new_key] = _build_word_pattern(words, boundary)
        self._rebuild_token_rules()
        self.rehighlight()
        return new_key

    def update_pattern_group(self, key: str, label: str, pattern: str, color: QColor) -> str:
        """Переименовывает/правит группу по регулярному выражению. Возвращает (возможно новый) ключ."""
        pattern = pattern.strip()
        if not label.strip():
            raise ValueError(t("highlight.group.name_required"))
        if not pattern:
            raise ValueError(t("highlight.group.pattern_required"))
        regex = QRegularExpression(pattern)
        if not regex.isValid():
            raise ValueError(t("highlight.group.pattern_invalid_detail", error=regex.errorString()))

        new_label = label.strip()
        new_key = key if new_label == self._labels[key] else self._unique_key(new_label, exclude=key)
        if new_key != key:
            self._remove_key(key)

        self._formats[new_key] = self._make_format(color.name())
        self._labels[new_key] = new_label
        self._regex_groups[new_key] = regex
        self._rebuild_token_rules()
        self.rehighlight()
        return new_key

    def remove_group(self, key: str) -> None:
        self._remove_key(key)
        self._rebuild_token_rules()
        self.rehighlight()

    def _remove_key(self, key: str) -> None:
        self._formats.pop(key, None)
        self._labels.pop(key, None)
        self._word_lists.pop(key, None)
        self._patterns.pop(key, None)
        self._boundary.pop(key, None)
        self._regex_groups.pop(key, None)
        self._parameter_groups.discard(key)

    def reset_to_defaults(self) -> None:
        """Возвращает набор групп к стартовым значениям `DEFAULT_GROUPS`."""
        self.import_state({})

    # ---- специальная группа «Библиотеки» ----
    def set_library_functions(self, words: list[str]) -> None:
        """Обновляет группу «Библиотеки» списком имён функций включённых
        библиотек. Пустой список убирает группу (иначе пустой word-pattern
        совпадал бы везде и ломал подсветку)."""
        words = sorted({word for word in words if word.strip()})
        key = self._find_library_group_key()

        if not words:
            if key is not None:
                self.remove_group(key)
            return

        if key is None:
            key = self._unique_key(LIBRARY_GROUP_LABEL)
            self._formats[key] = self._make_format(LIBRARY_DEFAULT_COLOR)
            self._labels[key] = LIBRARY_GROUP_LABEL
            self._word_lists[key] = words
            self._boundary[key] = True
            self._patterns[key] = _build_word_pattern(words, True)
            self._insert_before_comment(key)
            self._rebuild_token_rules()
        else:
            self._word_lists[key] = words
            self._boundary[key] = True
            self._patterns[key] = _build_word_pattern(words, True)
            self._rebuild_token_rules()
        self.rehighlight()

    def _find_library_group_key(self) -> str | None:
        for key, label in self._labels.items():
            if key == "библиотеки" or label == LIBRARY_GROUP_LABEL:
                return key
        return None

    # ---- специальная группа «Функции include» ----
    def set_included_library_functions(self, words: list[str]) -> None:
        """Аналог `set_library_functions`, но для функций, которые в текущем
        открытом файле библиотеки на самом деле подключены из ДРУГОЙ
        библиотеки через `include(...)` — красятся отдельным цветом
        (#3C00BE по умолчанию), чтобы отличать «своё» от «взятого через
        include» прямо в тексте. Пересчитывается MainWindow при каждом
        переключении вкладки/правке текста библиотеки, а не machine-wide,
        как «Библиотеки» — см. `MainWindow._refresh_library_include_highlight`."""
        words = sorted({word for word in words if word.strip()})
        key = self._find_included_library_group_key()

        if not words:
            if key is not None:
                self.remove_group(key)
            return

        if key is None:
            key = self._unique_key(INCLUDED_LIBRARY_GROUP_LABEL)
            self._formats[key] = self._make_format(INCLUDED_LIBRARY_DEFAULT_COLOR)
            self._labels[key] = INCLUDED_LIBRARY_GROUP_LABEL
            self._word_lists[key] = words
            self._boundary[key] = True
            self._patterns[key] = _build_word_pattern(words, True)
            self._insert_before_comment(key)
            self._rebuild_token_rules()
        else:
            self._word_lists[key] = words
            self._boundary[key] = True
            self._patterns[key] = _build_word_pattern(words, True)
            self._rebuild_token_rules()
        self.rehighlight()

    def _find_included_library_group_key(self) -> str | None:
        for key, label in self._labels.items():
            if key == "функции_include" or label == INCLUDED_LIBRARY_GROUP_LABEL:
                return key
        return None

    def _insert_before_comment(self, key: str) -> None:
        """Переставляет группу прямо перед группой комментариев, чтобы
        комментарии перекрывали её подсветку (иначе имена функций в
        комментариях тоже зеленели бы)."""
        items = [(k, label) for k, label in self._labels.items() if k != key]
        position = len(items)
        for index, (k, _label) in enumerate(items):
            if k == "comment" or _label == "Комментарии":
                position = index
                break
        items.insert(position, (key, self._labels[key]))
        self._labels = dict(items)

    def to_theme_dict(self) -> dict:
        """Сериализует текущий набор групп для сохранения в JSON темы."""
        groups = []
        for key, label in self._labels.items():
            fmt = self._formats[key]
            entry: dict = {"key": key, "label": label, "color": self.color_for(key).name()}
            if fmt.fontWeight() == QFont.Weight.Bold:
                entry["bold"] = True
            if fmt.fontItalic():
                entry["italic"] = True
            if key in self._parameter_groups:
                entry["kind"] = "parameters"
            elif key in self._word_lists:
                entry["words"] = list(self._word_lists[key])
                entry["word_boundary"] = self._boundary.get(key, False)
            elif key in self._regex_groups:
                entry["pattern"] = self._regex_groups[key].pattern()
            groups.append(entry)
        return {"groups": groups}

    def import_state(self, state: dict) -> None:
        """Загружает набор групп из словаря темы (см. `to_theme_dict`).

        Пустой/отсутствующий `"groups"` равносилен полному сбросу к `DEFAULT_GROUPS`.
        """
        self._formats.clear()
        self._labels.clear()
        self._word_lists.clear()
        self._patterns.clear()
        self._boundary.clear()
        self._regex_groups.clear()
        self._parameter_groups.clear()

        groups = state.get("groups") or [
            {
                "key": default.key,
                "label": default.label,
                "color": default.color,
                "words": list(default.words) if default.words is not None else None,
                "pattern": default.pattern,
                "kind": "parameters" if default.parameters else None,
                "bold": default.bold,
                "italic": default.italic,
                "word_boundary": default.word_boundary,
            }
            for default in DEFAULT_GROUPS
        ]

        for group in groups:
            key = group.get("key")
            if not key:
                continue
            default = _DEFAULT_GROUP_BY_KEY.get(key)
            label = group.get("label") or key
            color = group.get("color") or "#FFFFFF"
            self._formats[key] = self._make_format(
                color,
                bold=group.get("bold", default.bold if default else False),
                italic=group.get("italic", default.italic if default else False),
            )
            self._labels[key] = label

            if group.get("kind") == "parameters":
                self._parameter_groups.add(key)
                continue

            words = group.get("words")
            pattern = group.get("pattern")
            if words:
                boundary = group.get("word_boundary", default.word_boundary if default else False)
                self._word_lists[key] = list(words)
                self._boundary[key] = boundary
                self._patterns[key] = _build_word_pattern(words, boundary)
            elif pattern:
                regex = QRegularExpression(pattern)
                if regex.isValid():
                    self._regex_groups[key] = regex
                elif pattern.strip():
                    # Недопустимое выражение (файл правили руками, или его
                    # сохранила версия Qt с другим PCRE) — не ронять загрузку
                    # темы: группа становится обычной словарной с одним
                    # «словом» (литеральный поиск этого текста). Раньше она
                    # попадала только в `_patterns`, из-за чего `to_theme_dict`
                    # падал с KeyError на кнопке «Сохранить в тему», а в
                    # настройках у группы не было кнопки правки.
                    self._word_lists[key] = [pattern]
                    self._boundary[key] = False
                    self._patterns[key] = _build_word_pattern([pattern], False)

        self._rebuild_token_rules()
        self.rehighlight()

    def _rebuild_token_rules(self) -> None:
        """Один общий список правил в порядке определения групп — так более
        поздние группы (например, "Комментарии" в конце списка по умолчанию)
        перекрывают более ранние на пересекающихся диапазонах символов.
        Группы "параметры функций" в этот список не входят — у них особая
        логика поиска (см. `_highlight_parameters`)."""
        rules = []
        for key in self._labels:
            if key in self._parameter_groups:
                continue
            if key in self._patterns:
                rules.append((self._patterns[key], key))
            elif key in self._regex_groups:
                rules.append((self._regex_groups[key], key))
        self._token_rules = rules

    def _highlight_parameters(self, text: str) -> None:
        for key in self._parameter_groups:
            fmt = self._formats[key]
            list_iter = PARAMETER_LIST_PATTERN.globalMatch(text)
            while list_iter.hasNext():
                list_match = list_iter.next()
                params_start = list_match.capturedStart(1)
                params_text = list_match.captured(1)
                if params_start < 0 or not params_text:
                    continue
                id_iter = PARAMETER_IDENTIFIER_PATTERN.globalMatch(params_text)
                while id_iter.hasNext():
                    id_match = id_iter.next()
                    self.setFormat(params_start + id_match.capturedStart(), id_match.capturedLength(), fmt)

    def highlightBlock(self, text: str) -> None:
        for pattern, key in self._token_rules:
            fmt = self._formats[key]
            match_iter = pattern.globalMatch(text)
            while match_iter.hasNext():
                match = match_iter.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), fmt)

        self._highlight_parameters(text)
