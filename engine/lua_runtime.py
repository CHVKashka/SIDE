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

    def execute(self, source: str) -> None:
        try:
            self._runtime.execute(source)
        except lupa.LuaError as error:
            raise LuaError(str(error)) from error
        except Exception as error:
            # Python-исключение из метода API (input/output/property/screen),
            # вызванного из Lua-кода — например, неверное число/тип аргументов.
            # lupa пробрасывает его как есть, а не как lupa.LuaError, поэтому
            # без этой ветки оно ушло бы необработанным из слота таймера Qt.
            raise LuaError(str(error)) from error

    def call_if_exists(self, function_name: str) -> None:
        function = self._runtime.globals()[function_name]
        if function is None:
            return
        try:
            function()
        except lupa.LuaError as error:
            raise LuaError(str(error)) from error
        except Exception as error:
            raise LuaError(str(error)) from error


def _lua_tostring(value: object) -> str:
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)
