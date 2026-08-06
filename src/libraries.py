"""Библиотеки — личные наборы Lua-функций, хранящиеся отдельно от проекта.

Каждая библиотека — это `.lua`-файл в папке библиотек (имя файла = название
библиотеки). Функции включённой библиотеки доступны в автонаборе редактора и
подсвечиваются зелёным в файлах проекта, а по кнопке «Применить» их
определения вставляются в текущий файл — так итоговый скрипт Stormworks
(ограниченный 8048 символами) остаётся самодостаточным, а во время
разработки можно держать функции отдельно и не экономить символы.

Модуль чистый Python (без Qt), чтобы логику можно было тестировать отдельно.
"""

import re
from pathlib import Path

from src.i18n import t

LIBRARIES_DIR = Path(__file__).resolve().parent.parent / "libraries"
LIBRARIES_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_LIBRARY_TEMPLATE = """-- Библиотека функций.
-- Функции, объявленные здесь, доступны в автонаборе и подсвечиваются зелёным
-- в файлах проекта, пока библиотека отмечена галочкой «Использовать».
-- Кнопка «Применить» вставит использованные функции в текущий файл.

function clamp(value, minimum, maximum)
    return math.max(minimum, math.min(value, maximum))
end
"""

# Маркеры вставляемого блока — по ним «Отключить» находит и удаляет функции
# конкретной библиотеки из файла.
_OPEN_MARKER = "-- >>>LIB:{name}>>>"
_CLOSE_MARKER = "-- <<<LIB:{name}<<<"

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


def _strip_comments_and_strings(text: str) -> str:
    """Текст без комментариев и с пробелами на месте строковых литералов —
    чтобы идентификаторы не находились внутри комментариев и строк."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "-" and text[i : i + 2] == "--":
            if text[i : i + 3] == "--[":
                level = 0
                k = i + 3
                while k < n and text[k] == "=":
                    level += 1
                    k += 1
                close = "]" + "=" * level + "]"
                end = text.find(close, k)
                i = n if end == -1 else end + len(close)
            else:
                nl = text.find("\n", i)
                i = n if nl == -1 else nl + 1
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
        out.append(ch)
        i += 1
    return "".join(out)


def _skip_comment(text: str, start: int) -> int:
    """Индекс за концом комментария, начинающегося на `start`."""
    if text[start : start + 3] == "--[":
        level = 0
        k = start + 3
        while k < len(text) and text[k] == "=":
            level += 1
            k += 1
        close = "]" + "=" * level + "]"
        end = text.find(close, k)
        return len(text) if end == -1 else end + len(close)
    nl = text.find("\n", start)
    return len(text) if nl == -1 else nl + 1


def parse_functions(content: str) -> dict[str, str]:
    """Имя -> полный текст определения для верхнеуровневых функций библиотеки
    (от начала строки `function ...` до закрывающего `end`), включая
    `local function`. Вложенные и анонимные функции не извлекаются."""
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
        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (content[j].isalnum() or content[j] == "_"):
                j += 1
            word = content[i:j]
            if word in _BLOCK_OPENERS:
                if word == "function" and depth == 0:
                    match = re.match(r"\s+([A-Za-z_]\w*)\s*\(", content[j:])
                    if match:
                        line_start = content.rfind("\n", 0, i) + 1
                        current = (match.group(1), line_start)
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
        i += 1
    return functions


def functions_used(text: str, functions: dict[str, str]) -> list[str]:
    """Имена функций библиотеки, встречающиеся в тексте как отдельные слова
    (вне строк и комментариев) — в порядке объявления в библиотеке."""
    stripped = _strip_comments_and_strings(text)
    return [
        name for name in functions if re.search(_IDENT_EDGE.format(name=re.escape(name)), stripped)
    ]


def _resolve_dependencies(used: list[str], functions: dict[str, str]) -> list[str]:
    """Замыкание зависимостей: добавляет функции библиотеки, которые вызываются
    уже включёнными (порядок — по объявлению в библиотеке)."""
    included = set(used)
    changed = True
    while changed:
        changed = False
        for name, body in functions.items():
            if name in included:
                continue
            body_stripped = _strip_comments_and_strings(body)
            if any(
                re.search(_IDENT_EDGE.format(name=re.escape(dep)), body_stripped) for dep in included
            ):
                included.add(name)
                changed = True
    return [name for name in functions if name in included]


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


def apply_library(text: str, name: str, functions: dict[str, str], used: list[str]) -> str:
    """Вставляет определения использованных (и зависимых) функций библиотеки
    в конец текста, оборачивая их маркерами. Старый блок той же библиотеки
    при этом заменяется. Возвращает текст без изменений, если включать нечего."""
    resolved = _resolve_dependencies(used, functions)
    text = remove_library(text, name)
    if not resolved:
        return text
    body = "\n\n".join(functions[fname].strip() for fname in resolved)
    block = f"{_open_marker(name)}\n{body}\n{_close_marker(name)}"
    return text.rstrip("\n") + "\n\n" + block + "\n"


def remove_library(text: str, name: str) -> str:
    """Убирает вставленный блок библиотеки из текста."""
    span = applied_block(text, name)
    if span is None:
        return text
    start, end = span
    before = text[:start]
    after = text[end:]
    return (before.rstrip("\n") + "\n" + after).rstrip("\n") + "\n"
