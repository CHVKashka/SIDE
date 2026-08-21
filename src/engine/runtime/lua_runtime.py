from collections.abc import Callable

import lupa

# Stormworks выполняет скрипты в песочнице: файловой системы, ОС и
# динамической загрузки кода в реальном МК-Lua нет.
SANDBOXED_GLOBALS = ("os", "io", "package", "require", "dofile", "loadfile", "load")


class LuaError(Exception):
    """Ошибка компиляции или выполнения Lua-кода (обёртка над lupa.LuaError)."""


class LuaRuntime:
    """Тонкая обёртка над lupa.LuaRuntime: песочница под Stormworks и перехват print()."""

    def __init__(self, on_print: Callable[[str], None] | None = None):
        self._on_print = on_print or (lambda text: None)
        self._runtime = lupa.LuaRuntime(unpack_returned_tuples=True)
        self._sandbox()
        self._install_print()

    def _sandbox(self) -> None:
        g = self._runtime.globals()
        for name in SANDBOXED_GLOBALS:
            g[name] = None

    def _install_print(self) -> None:
        def lua_print(*args) -> None:
            self._on_print(" ".join(_lua_tostring(arg) for arg in args))

        self._runtime.globals()["print"] = lua_print

    def globals(self):
        return self._runtime.globals()

    def execute(self, source: str, name: str | None = None) -> None:
        """`name` — имя чанка для lupa/Lua (`[string "name"]` в тексте
        ошибки). Префикс `@` — соглашение самого Lua: чанк с именем без `@`
        считается литеральной строкой кода и оборачивается в `[string
        "..."]:LINE:`; с `@` — «это файл», и в сообщениях об ошибках
        остаётся просто `name:LINE:`, без лишней обёртки (см. `Simulator.load`,
        который передаёт сюда `@{filename}`)."""
        try:
            if name is not None:
                self._runtime.execute(source, name=name)
            else:
                self._runtime.execute(source)
        except lupa.LuaError as error:
            raise LuaError(str(error)) from error
        except Exception as error:
            # Python-исключение из метода API (input/output/property/screen),
            # вызванного из Lua-кода — например, неверное число/тип аргументов.
            # lupa пробрасывает его как есть, а не как lupa.LuaError, поэтому
            # без этой ветки оно ушло бы необработанным из слота таймера Qt.
            raise LuaError(str(error)) from error

    def call_if_exists(self, function_name: str, *args: object) -> None:
        function = self._runtime.globals()[function_name]
        if function is None:
            return
        try:
            function(*args)
        except lupa.LuaError as error:
            raise LuaError(str(error)) from error
        except Exception as error:
            raise LuaError(str(error)) from error


def _lua_tostring(value: object, _seen: frozenset = frozenset()) -> str:
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "true" if value else "false"
    if _looks_like_lua_table(value):
        return _format_lua_table(value, _seen)
    return str(value)


def _looks_like_lua_table(value: object) -> bool:
    """lupa оборачивает Lua-таблицы в объект с items()/keys()/values() —
    класс приватный и версия-зависимый (lupa.lua55._LuaTable и т.п.),
    поэтому определяем по интерфейсу, а не isinstance."""
    return (
        hasattr(value, "items")
        and hasattr(value, "keys")
        and not isinstance(value, (str, bytes, dict))
    )


def _format_lua_table(table, seen: frozenset) -> str:
    """Читаемое представление Lua-таблицы для print(): массивы как `{1, 2, 3}`,
    остальные — как `{key=value, ...}`. Защита от циклических ссылок и
    слишком глубокой вложенности."""
    table_id = id(table)
    if table_id in seen or len(seen) > 8:
        return "{...}"
    seen = seen | {table_id}

    items = list(table.items())
    array_length = len(table)
    is_array = array_length == len(items) and all(
        isinstance(key, int) and 1 <= key <= array_length for key, _ in items
    )

    if is_array:
        values = [table[index] for index in range(1, array_length + 1)]
        return "{" + ", ".join(_lua_tostring(value, seen) for value in values) + "}"

    parts = [f"{key}={_lua_tostring(value, seen)}" for key, value in items]
    return "{" + ", ".join(parts) + "}"
