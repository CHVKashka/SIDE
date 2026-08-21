"""Источники слов для автодополнения в редакторе кода.

Стандартная библиотека (`math`, `string`, `table`) берётся интроспекцией
настоящего `LuaRuntime` (той же песочницы, что исполняет код при запуске),
а не захардкожена — так список функций не может разойтись с тем, что
реально доступно во время выполнения.

Каждый вариант помечен категорией (`kind`) — ключевое слово, функция,
переменная или класс (Lua-таблица) — редактор рисует её как цветную
пометку рядом с именем, как в обычных IDE.
"""

from dataclasses import dataclass

from src.engine.runtime.lua_runtime import LuaRuntime
from src.engine.runtime.stormworks_api import AsyncAPI, InputAPI, MapAPI, OutputAPI, PropertyAPI, ScreenAPI
from src.ui.lua.lua_syntax_highlighter import LUA_KEYWORDS

KIND_KEYWORD = "keyword"
KIND_FUNCTION = "function"
KIND_VARIABLE = "variable"
KIND_CLASS = "class"
KIND_ENTRYPOINT = "entrypoint"

KIND_LABELS: dict[str, str] = {
    KIND_KEYWORD: "completion.kind.keyword",
    KIND_FUNCTION: "completion.kind.function",
    KIND_VARIABLE: "completion.kind.variable",
    KIND_CLASS: "completion.kind.class",
    KIND_ENTRYPOINT: "completion.kind.entrypoint",
}


@dataclass(frozen=True)
class CompletionItem:
    name: str
    kind: str


STORMWORKS_ENTRY_POINTS = ("onTick", "onDraw", "httpReply")

# Таблицы стандартной библиотеки, которые есть смысл предлагать при
# автодополнении Stormworks-скриптов (без `debug`/`coroutine`/`utf8` —
# в реальном игровом Lua их нет, даже если движок lupa их не режет).
STDLIB_TABLE_NAMES = ("math", "string", "table")

STDLIB_TOP_LEVEL = (
    "print", "pairs", "ipairs", "next", "select", "tostring", "tonumber",
    "type", "pcall", "xpcall", "error", "assert", "setmetatable", "getmetatable",
)

STORMWORKS_API_TABLES = ("input", "output", "property", "screen", "map", "async")

# Не часть стандартной Lua/Stormworks библиотеки — команда самой IDE,
# доступная только внутри файлов библиотек (см. `src.lua.libraries.
# parse_includes`/`src.engine.runtime.simulator.Simulator._on_lua_include`).
# В STATIC_COMPLETIONS попадает всегда, но CodeEditor._completion_items
# убирает её из выдачи вне файла библиотеки (см. `set_library_file_context`) —
# в обычном файле проекта её вызов всё равно упал бы как nil-глобаль.
IDE_ONLY_FUNCTIONS = ("include",)


def _public_api_methods(cls: type) -> list[str]:
    """Публичные Lua-методы класса API: camelCase-имена без подчёркиваний —
    так из выдачи исключаются внутренние Python-хелперы вроде `clear_commands`."""
    return sorted(
        name for name in vars(cls)
        if not name.startswith("_") and "_" not in name and callable(getattr(cls, name))
    )


def _stdlib_members() -> dict[str, list[str]]:
    runtime = LuaRuntime()
    members: dict[str, list[str]] = {}
    for table_name in STDLIB_TABLE_NAMES:
        table = runtime.globals()[table_name]
        if table is None:
            continue
        members[table_name] = sorted(str(key) for key in table.keys() if isinstance(key, str))
    return members


_RAW_MEMBER_COMPLETIONS: dict[str, list[str]] = {
    **_stdlib_members(),
    "input": _public_api_methods(InputAPI),
    "output": _public_api_methods(OutputAPI),
    "property": _public_api_methods(PropertyAPI),
    "screen": _public_api_methods(ScreenAPI),
    "map": _public_api_methods(MapAPI),
    "async": _public_api_methods(AsyncAPI),
}

# Члены таблиц (math.floor, screen.drawText и т.д.) — всегда функции.
MEMBER_COMPLETIONS: dict[str, list[CompletionItem]] = {
    table_name: [CompletionItem(name, KIND_FUNCTION) for name in names]
    for table_name, names in _RAW_MEMBER_COMPLETIONS.items()
}

STATIC_COMPLETIONS: tuple[CompletionItem, ...] = (
    tuple(CompletionItem(word, KIND_KEYWORD) for word in LUA_KEYWORDS)
    + tuple(CompletionItem(word, KIND_ENTRYPOINT) for word in STORMWORKS_ENTRY_POINTS)
    + tuple(CompletionItem(word, KIND_FUNCTION) for word in STDLIB_TOP_LEVEL)
    + tuple(CompletionItem(word, KIND_FUNCTION) for word in IDE_ONLY_FUNCTIONS)
    + tuple(CompletionItem(word, KIND_CLASS) for word in _RAW_MEMBER_COMPLETIONS)
)
