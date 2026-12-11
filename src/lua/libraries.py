"""Библиотеки — личные наборы Lua-функций, хранящиеся отдельно от проекта.

Каждая библиотека — это `.lua`-файл в папке библиотек (имя файла = название
библиотеки). Функции включённой (кнопка «Включить») библиотеки доступны в
автонаборе редактора, подсвечиваются зелёным в файлах проекта и вызываемы при
компиляции/запуске без физической вставки в файл — а по кнопке «Вставить» их
определения ещё и копируются в текущий файл — так итоговый скрипт Stormworks
(ограниченный 8048 символами) остаётся самодостаточным, а во время
разработки можно держать функции отдельно и не экономить символы. Одна
библиотека может пользоваться функциями другой через `include("имя")` —
см. `parse_includes`/`collect_functions_with_includes`.

Модуль чистый Python (без Qt), чтобы логику можно было тестировать отдельно.
"""

import re
from pathlib import Path

from src.i18n import t

LIBRARIES_DIR = Path(__file__).resolve().parent.parent.parent / "libraries"
LIBRARIES_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_LIBRARY_TEMPLATE = """-- Библиотека функций.
-- Функции, объявленные здесь, доступны в автонаборе и подсвечиваются зелёным
-- в файлах проекта, пока библиотека включена кнопкой «Включить» — так же она
-- становится вызываемой при компиляции и запуске без вставки в файл.
-- Кнопка «Вставить» физически скопирует использованные функции в файл.
-- include("имя_другой_библиотеки") подключает сюда функционал другой
-- библиотеки — доступно только внутри файлов библиотек.

function clamp(value, minimum, maximum)
    return math.max(minimum, math.min(value, maximum))
end
"""

# Маркеры вставляемого блока — по ним «Отключить» находит и удаляет функции
# конкретной библиотеки из файла.
_OPEN_MARKER = "-- >>>LIB:{name}>>>"
_CLOSE_MARKER = "-- <<<LIB:{name}<<<"

# Открывающий маркер ЛЮБОЙ библиотеки (имя — в группе 1) — в отличие от
# `_block_pattern`, которому нужно знать имя заранее, этот ищет все
# вставленные блоки сразу, не зная их имён. Нужен только для сопоставления
# строк ошибки с библиотекой (см. `library_regions`), не для правки текста.
_ANY_OPEN_MARKER = re.compile(r"^[ \t]*-- >>>LIB:(.+?)>>>[ \t]*$", re.MULTILINE)

# `include("имя")` — команда, доступная только внутри файла библиотеки (см.
# докстринг `parse_includes`/`Simulator._load_enabled_libraries`), подключает
# функционал ДРУГОЙ библиотеки к текущей. Кавычка — одинарная или двойная,
# должна совпадать на обоих концах (обратная ссылка \1).
_INCLUDE_PATTERN = re.compile(r"\binclude\s*\(\s*([\"'])(.*?)\1\s*\)")

# Ключевые слова, открывающие Lua-блок, завершающийся `end`/`until`.
# `then`/`for`/`while`/`elseif`/`else` намеренно НЕ считаются: `if` даёт
# ровно один блок (ветки `elseif`/`else` его не вскрывают), а блоки
# `for`/`while` открывает их `do`.
_BLOCK_OPENERS = {"if", "do", "function", "repeat"}
_BLOCK_CLOSERS = {"end", "until"}

_IDENT_EDGE = r"(?<![A-Za-z0-9_]){name}(?![A-Za-z0-9_])"


def _normalize_name(name: str) -> str:
    name = name.strip()
    if not name:
        raise ValueError(t("libraries.error_name_empty"))
    if name.lower().endswith(".lua"):
        name = name[:-4]
    name = re.sub(r"[^a-zA-Zа-яА-Я0-9_\- ]+", "_", name).strip(" _")
    if not name:
        raise ValueError(t("libraries.error_name_invalid"))
    return name


def path_for(name: str) -> Path:
    return LIBRARIES_DIR / f"{_normalize_name(name)}.lua"


def list_libraries() -> list[str]:
    return sorted(path.stem for path in LIBRARIES_DIR.glob("*.lua"))


def create_library(name: str, content: str = DEFAULT_LIBRARY_TEMPLATE) -> str:
    real = _normalize_name(name)
    path = path_for(real)
    if path.exists():
        raise ValueError(t("libraries.error_exists", name=real))
    path.write_text(content, encoding="utf-8")
    return real


def read_library(name: str) -> str:
    real = _normalize_name(name)
    path = path_for(real)
    if not path.exists():
        raise ValueError(t("libraries.error_not_found", name=real))
    return path.read_text(encoding="utf-8")


def write_library(name: str, content: str) -> str:
    real = _normalize_name(name)
    path_for(real).write_text(content, encoding="utf-8")
    return real


def delete_library(name: str) -> None:
    path_for(name).unlink(missing_ok=True)


def rename_library(old_name: str, new_name: str) -> str:
    old_path = path_for(old_name)
    if not old_path.exists():
        raise ValueError(t("libraries.error_not_found", name=_normalize_name(old_name)))
    real = _normalize_name(new_name)
    new_path = path_for(real)
    if new_path.exists():
        raise ValueError(t("libraries.error_exists", name=real))
    old_path.rename(new_path)
    return real


def _long_bracket_close(text: str, open_index: int) -> str | None:
    """Закрывающая скобка длинной скобки, чья открывающая `[` стоит на
    `open_index` (`]]`, `]=]`, …), иначе None — в частности, для `--[note]`,
    где после `[` нет ни `[`, ни `=`: это обычный однострочный комментарий,
    а не начало длинного (раньше поиск несуществующего `[]` «съедал» весь
    остаток файла, и все функции ниже пропадали из автонабора/вставки)."""
    if text[open_index : open_index + 1] != "[":
        return None
    k = open_index + 1
    while k < len(text) and text[k] == "=":
        k += 1
    if text[k : k + 1] == "[":
        return "]" + "=" * (k - open_index - 1) + "]"
    return None


def _skip_long_string(text: str, start: int) -> int:
    """Индекс за концом длинной строки `[[...]]`/`[=[...]=]`, открывающая
    скобка которой стоит на `start`."""
    close = _long_bracket_close(text, start)
    end = text.find(close, start + 2)
    return len(text) if end == -1 else end + len(close)


def _strip_comments_and_strings(text: str) -> str:
    """Текст без комментариев и с пробелами на месте строковых литералов —
    чтобы идентификаторы не находились внутри комментариев и строк."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "-" and text[i : i + 2] == "--":
            i = _skip_comment(text, i)
            continue
        if ch in "\"'":
            out.append(" ")
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == ch:
                    i += 1
                    break
                i += 1
            continue
        if ch == "[" and _long_bracket_close(text, i) is not None:
            out.append(" ")  # длинная строка — такой же литерал, как "…"/'…'
            i = _skip_long_string(text, i)
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _strip_comments_only(text: str) -> str:
    """Текст без комментариев, но СО строковыми литералами как есть — в
    отличие от `_strip_comments_and_strings`, которая прячет содержимое
    строк (нужна для поиска идентификаторов вне строк), эта версия оставляет
    строки видимыми, потому что `include("имя")` — это как раз обычный вызов
    функции со строкой-аргументом, и саму эту строку прятать нельзя (см.
    `parse_includes`)."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "-" and text[i : i + 2] == "--":
            i = _skip_comment(text, i)
            continue
        if ch in "\"'":
            quote = ch
            out.append(ch)
            i += 1
            while i < n:
                out.append(text[i])
                if text[i] == "\\":
                    i += 1
                    if i < n:
                        out.append(text[i])
                        i += 1
                    continue
                if text[i] == quote:
                    i += 1
                    break
                i += 1
            continue
        if ch == "[" and _long_bracket_close(text, i) is not None:
            # Длинная строка — такой же литерал, как "…": её содержимое не
            # может быть командой include (шаблон принимает только кавычки).
            out.append(" ")
            i = _skip_long_string(text, i)
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _skip_comment(text: str, start: int) -> int:
    """Индекс за концом комментария, начинающегося на `start` (`--`)."""
    close = _long_bracket_close(text, start + 2)
    if close is not None:
        end = text.find(close, start + 3)
        return len(text) if end == -1 else end + len(close)
    nl = text.find("\n", start)
    return len(text) if nl == -1 else nl + 1


def parse_functions(content: str) -> dict[str, str]:
    """Имя -> полный текст определения для верхнеуровневых функций библиотеки
    (от `function` — вместе с `local`, если он есть, — до закрывающего `end`),
    включая `local function`. Вложенные и анонимные функции не извлекаются."""
    functions: dict[str, str] = {}
    current: tuple[str, int] | None = None
    depth = 0
    i, n = 0, len(content)
    while i < n:
        ch = content[i]
        if ch == "-" and content[i : i + 2] == "--":
            i = _skip_comment(content, i)
            continue
        if ch in "\"'":
            quote = ch
            i += 1
            while i < n:
                if content[i] == "\\":
                    i += 2
                    continue
                if content[i] == quote:
                    i += 1
                    break
                i += 1
            continue
        if ch == "[" and _long_bracket_close(content, i) is not None:
            i = _skip_long_string(content, i)
            continue
        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (content[j].isalnum() or content[j] == "_"):
                j += 1
            word = content[i:j]
            if word in _BLOCK_OPENERS:
                if word == "function" and depth == 0:
                    match = re.match(r"\s+([A-Za-z_]\w*)\s*\(", content[j:])
                    if match:
                        # Текст определения начинается с самого `function`, а
                        # не с начала строки: иначе для двух функций на одной
                        # строке (`function a() end function b() end`) в текст
                        # второй попадала бы первая — и вставлялась бы вместе с
                        # ней, и тянула бы её зависимости. `local` перед
                        # `function` — часть того же определения, его берём.
                        start = i
                        if re.fullmatch(r"[ \t]*local[ \t]+", content[content.rfind("\n", 0, i) + 1:i]):
                            start = content.rfind("\n", 0, i) + 1
                        current = (match.group(1), start)
                depth += 1
                i = j
                continue
            if word in _BLOCK_CLOSERS:
                depth -= 1
                if depth == 0 and current is not None:
                    name, line_start = current
                    functions[name] = content[line_start:j].strip()
                    current = None
                i = j
                continue
            # Любое другое слово (переменная, вызов функции и т.п.) нужно
            # пропустить ЦЕЛИКОМ, а не по одному символу — иначе повторное
            # посимвольное сканирование его хвоста может случайно совпасть с
            # ключевым словом (например, у "elseif" последние два символа —
            # "if", которое само по себе есть в _BLOCK_OPENERS). Без этого
            # `depth` рассинхронизируется, и все функции, объявленные в файле
            # ПОСЛЕ такого места, тихо пропадают из результата.
            i = j
            continue
        i += 1
    return functions


def functions_used(text: str, functions: dict[str, str]) -> list[str]:
    """Имена функций библиотеки, встречающиеся в тексте как отдельные слова
    (вне строк и комментариев) — в порядке объявления в библиотеке."""
    stripped = _strip_comments_and_strings(text)
    return [
        name for name in functions if re.search(_IDENT_EDGE.format(name=re.escape(name)), stripped)
    ]


_PARAMETER_LIST_PATTERN = re.compile(r"function\s*[\w:.]*\s*\(([^)]*)\)")
_PARAMETER_IDENTIFIER_PATTERN = re.compile(r"[A-Za-z_]\w*")

# `local x = ...` / `local x, y = ...` — то же самое разбиение, что и в
# CodeEditor._classify_document_identifiers (`LOCAL_DECL_PATTERN`): исключает
# `local function ...` (это настоящее объявление функции, а не переменной —
# такие имена уже покрыты `parse_functions`, отдельно исключать их тут не нужно).
_LOCAL_DECL_PATTERN = re.compile(r"\blocal\s+(?!function\b)([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)")

# `for i, v in ipairs(t) do` / `for i = 1, 10 do` — переменные цикла тоже
# локальные, хоть и без ключевого слова `local`.
_FOR_IN_PATTERN = re.compile(r"\bfor\s+([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)\s+in\b")
_FOR_NUMERIC_PATTERN = re.compile(r"\bfor\s+([A-Za-z_]\w*)\s*=")


def parse_local_names(content: str) -> set[str]:
    """Имена всех локально объявленных идентификаторов во всём тексте:
    параметры функций, `local`-переменные и переменные циклов `for`.
    Используется, чтобы не подсвечивать/предлагать как обращение к
    библиотеке имя, которое на самом деле является локальным именем —
    просто случайно совпавшим по имени с одной из функций подключённой
    библиотеки (иначе само это имя и его использования красились бы
    зелёным, как будто это вызов внешней библиотеки). Проверка текстовая,
    без анализа области видимости — если имя где-либо в файле объявлено
    локально, оно исключается из зелёного списка по всему файлу целиком."""
    stripped = _strip_comments_and_strings(content)
    names: set[str] = set()
    for match in _PARAMETER_LIST_PATTERN.finditer(stripped):
        names.update(_PARAMETER_IDENTIFIER_PATTERN.findall(match.group(1)))
    for match in _LOCAL_DECL_PATTERN.finditer(stripped):
        names.update(name.strip() for name in match.group(1).split(","))
    for match in _FOR_IN_PATTERN.finditer(stripped):
        names.update(name.strip() for name in match.group(1).split(","))
    for match in _FOR_NUMERIC_PATTERN.finditer(stripped):
        names.add(match.group(1).strip())
    return names


def _resolve_dependencies(used: list[str], functions: dict[str, str]) -> list[str]:
    """Замыкание зависимостей: добавляет функции библиотеки, которые вызываются
    уже включёнными (порядок — по объявлению в библиотеке).

    Направление проверки — по телу УЖЕ включённой функции ищем имя ЕЩЁ не
    включённой (а не наоборот): нужно узнать, кого вызывает то, что уже
    включено, а не кто вызывает то, что уже включено — иначе, например,
    `foo()`, вызывающая `bar()`, никогда не потянула бы `bar` за собой, если
    сама `bar` не ссылается на `foo` в ответ (обычный для функции-хелпера
    случай, когда зависимость односторонняя)."""
    included = set(used)
    changed = True
    while changed:
        changed = False
        for included_name in list(included):
            body_stripped = _strip_comments_and_strings(functions.get(included_name, ""))
            for name in functions:
                if name in included:
                    continue
                if re.search(_IDENT_EDGE.format(name=re.escape(name)), body_stripped):
                    included.add(name)
                    changed = True
    return [name for name in functions if name in included]


def parse_includes(content: str) -> list[str]:
    """Имена библиотек, подключённых командой `include("имя")` в тексте — в
    порядке появления, без повторов. `include` — команда только для файлов
    библиотек (см. `Simulator._load_enabled_libraries`, где `include`
    существует как Lua-глобаль исключительно во время загрузки библиотек, и
    `collect_functions_with_includes` ниже — для вставки/автонабора):
    позволяет одной библиотеке использовать функции другой, не копируя их
    руками. `_strip_comments_only` — чтобы не путать закомментированный
    `include(...)` с настоящим, но НЕ трогать сам текст в кавычках (это же и
    есть искомое имя библиотеки)."""
    stripped = _strip_comments_only(content)
    names: list[str] = []
    for match in _INCLUDE_PATTERN.finditer(stripped):
        name = match.group(2).strip()
        if name and name not in names:
            names.append(name)
    return names


def collect_functions_with_includes(name: str, _seen: set[str] | None = None) -> dict[str, str]:
    """Функции библиотеки `name` плюс — рекурсивно — функции всех библиотек,
    подключённых в её исходнике через `include(...)`, одним общим словарём
    (как если бы это была одна большая библиотека). Так обычная замкнутая
    `_resolve_dependencies` (используется и при «Вставить» в файл проекта, и
    при подсветке #3C00BE в `MainWindow._refresh_library_include_highlight`)
    прозрачно подхватывает функции из чужой библиотеки, если функция `name`
    их вызывает — без отдельной логики специально под `include`.

    Отсутствующая на диске библиотека (свою или подключённую через `include`)
    молча пропускается — так же, как в `Simulator._load_enabled_libraries`.
    `_seen` защищает от бесконечной рекурсии при циклических `include`
    (A включает B, B включает A).

    При совпадении имён функций из разных библиотек побеждает та, что ближе
    к `name` (сама `name` — в первую очередь, поверх любых `include`)."""
    seen = _seen if _seen is not None else set()
    if name in seen:
        return {}
    seen.add(name)
    try:
        source = read_library(name)
    except (OSError, ValueError):
        return {}

    merged: dict[str, str] = {}
    for included_name in parse_includes(source):
        merged.update(collect_functions_with_includes(included_name, seen))
    merged.update(parse_functions(source))
    return merged


def _open_marker(name: str) -> str:
    return _OPEN_MARKER.format(name=name)


def _close_marker(name: str) -> str:
    return _CLOSE_MARKER.format(name=name)


def _block_pattern(name: str) -> re.Pattern:
    return re.compile(
        r"(?ms)^[ \t]*"
        + re.escape(_open_marker(name))
        + r".*?^[ \t]*"
        + re.escape(_close_marker(name))
        + r"[ \t]*$"
    )


def applied_block(text: str, name: str) -> tuple[int, int] | None:
    """(start, end) вставленного блока библиотеки в тексте или None."""
    match = _block_pattern(name).search(text)
    return match.span() if match else None


def library_regions(text: str) -> list[tuple[int, int, str]]:
    """Строчные диапазоны (1-индексация, включительно) ВСЕХ вставленных
    блоков библиотек в тексте — по маркерам `apply_library`, независимо от
    того, сколько библиотек вставлено и существуют ли они ещё на диске.

    Нужно для разметки ошибок выполнения (см. `Simulator._format_error`):
    когда Lua сообщает номер строки, по этим диапазонам можно определить,
    что строка на самом деле принадлежит вставленному коду библиотеки X, а
    не написана пользователем от руки — сама по себе строка в объединённом
    тексте выглядит совершенно обычно, без этого сопоставления её нельзя
    отличить от остального кода файла."""
    regions: list[tuple[int, int, str]] = []
    for open_match in _ANY_OPEN_MARKER.finditer(text):
        name = open_match.group(1)
        close_match = re.search(
            r"^[ \t]*" + re.escape(_close_marker(name)) + r"[ \t]*$", text[open_match.end():], re.MULTILINE
        )
        if close_match is None:
            continue
        start_line = text.count("\n", 0, open_match.start()) + 1
        end_line = text.count("\n", 0, open_match.end() + close_match.end()) + 1
        regions.append((start_line, end_line, name))
    return regions


def library_at_line(line: int, regions: list[tuple[int, int, str]]) -> str | None:
    """Имя библиотеки, которой принадлежит строка `line` (1-индексация), или
    `None`, если строка вне всех диапазонов из `library_regions`."""
    for start, end, name in regions:
        if start <= line <= end:
            return name
    return None


def apply_library(text: str, name: str, functions: dict[str, str], used: list[str]) -> str:
    """Вставляет определения использованных (и зависимых) функций библиотеки
    в НАЧАЛО текста, оборачивая их маркерами — так видно, какие библиотеки
    подключены, сразу открыв файл, не листая до конца. Старый блок той же
    библиотеки при этом заменяется (и оказывается снова наверху, даже если
    раньше он был вставлен позже других). Возвращает текст без изменений,
    если включать нечего."""
    resolved = _resolve_dependencies(used, functions)
    text = remove_library(text, name)
    if not resolved:
        return text
    body = "\n\n".join(functions[fname].strip() for fname in resolved)
    block = f"{_open_marker(name)}\n{body}\n{_close_marker(name)}"
    remainder = text.lstrip("\n")
    if not remainder:
        return block + "\n"
    return block + "\n\n" + remainder


def remove_library(text: str, name: str) -> str:
    """Убирает вставленный блок библиотеки из текста, схлопывая образовавшийся
    зазор без пустых строк — ни перед, ни после. Блок сейчас всегда в начале
    файла (см. `apply_library`), поэтому обычно `before` пуст и результат —
    просто `after` без ведущих пустых строк; ветка с обеими непустыми
    частями — на случай ручной правки текста или блока, вставленного не
    в начале (например, старым способом, до перехода на вставку в начало)."""
    span = applied_block(text, name)
    if span is None:
        return text
    start, end = span
    before = text[:start].rstrip("\n")
    after = text[end:].lstrip("\n").rstrip("\n")
    if before and after:
        return before + "\n\n" + after + "\n"
    return (before or after) + "\n"
