"""Песочница Lua и перехват print()."""

import pytest

from src.engine.runtime.lua_runtime import SANDBOXED_GLOBALS, LuaError, LuaRuntime
from src.engine.runtime.stormworks_api import ChannelBank, OutputAPI


@pytest.fixture
def prints():
    out = []
    return out, LuaRuntime(on_print=out.append)


class TestSandbox:
    @pytest.mark.parametrize("name", SANDBOXED_GLOBALS)
    def test_sandboxed_globals_are_nil(self, name):
        assert LuaRuntime().globals()[name] is None

    def test_sandbox_list_covers_filesystem_and_code_loading(self):
        assert {"os", "io", "load"} <= set(SANDBOXED_GLOBALS)
        assert "require" in SANDBOXED_GLOBALS

    def test_stdlib_is_available(self):
        runtime = LuaRuntime()
        runtime.execute("assert(type(math) == 'table' and type(string) == 'table')")
        runtime.execute("assert(type(pairs) == 'function' and type(tostring) == 'function')")


class TestPrint:
    def test_args_are_joined_with_spaces(self, prints):
        out, runtime = prints
        runtime.execute('print("a", 1, nil, true)')
        assert out == ["a 1 nil true"]

    def test_arrays_and_hash_tables(self, prints):
        # Порядок ключей хеш-таблицы в items() не гарантирован — допускаем оба.
        out, runtime = prints
        runtime.execute("print({1, 2, 3}, {a=1, b='x'})")
        assert out in (["{1, 2, 3} {a=1, b=x}"], ["{1, 2, 3} {b=x, a=1}"])

    def test_nested_tables(self, prints):
        out, runtime = prints
        runtime.execute("print({{1}, {k={2}}})")
        assert out == ["{{1}, {k={2}}}"]

    def test_self_cycle(self, prints):
        out, runtime = prints
        runtime.execute("local t = {} t.self = t print(t)")
        assert out == ["{self={...}}"]

    def test_mutual_cycle(self, prints):
        out, runtime = prints
        runtime.execute("local a = {} local b = {} a.twin = b b.twin = a print(a)")
        assert out == ["{twin={twin={...}}}"]

    def test_shared_table_without_cycle_is_expanded(self, prints):
        # Одна и та же таблица в двух ветках — это не цикл: раскрывается в обеих.
        out, runtime = prints
        runtime.execute("local leaf = {} print({p = {q = leaf}, r = {s = leaf}})")
        assert out in (["{p={q={}}, r={s={}}}"], ["{r={s={}}, p={q={}}}"])

    def test_deep_nesting_is_cut(self, prints):
        out, runtime = prints
        runtime.execute("local t = {} local cur = t for i = 1, 20 do cur.next = {} cur = cur.next end print(t)")
        # Раскрыто 8 уровней, на 9-м — «...» (всего «next=» в строке девять).
        assert out == ["{next=" * 9 + "{...}" + "}" * 9]

    def test_spare_array_is_not_formatted_as_dense(self, prints):
        # {1, nil, 3}: len == 2, но элементов 3 — это не массив.
        out, runtime = prints
        runtime.execute("local t = {1, nil, 3} print(t)")
        assert out == ["{1=1, 3=3}"]

    def test_no_callback_does_not_fail(self):
        LuaRuntime().execute("print('nobody listens')")


class TestExecute:
    def test_runtime_error_is_wrapped_in_lua_error(self):
        with pytest.raises(LuaError, match=r"\[string \"<python>\"\]:1: boom"):
            LuaRuntime().execute("error('boom')")

    def test_syntax_error_is_wrapped(self):
        with pytest.raises(LuaError, match=r"error loading code: \[string \"<python>\"\]:1: <name> expected"):
            LuaRuntime().execute("function (")

    def test_chunk_name_goes_into_message(self):
        with pytest.raises(LuaError, match=r"^main\.lua:3: oops"):
            LuaRuntime().execute("\n\nerror('oops')", name="@main.lua")

    def test_python_exception_from_api_is_wrapped_too(self):
        # Ошибка типа аргумента в API (Python) приходит из Lua как TypeError, а
        # не lupa.LuaError — без обёртки она улетала бы мимо обработчика тика.
        runtime = LuaRuntime()
        runtime.globals()["output"] = OutputAPI(ChannelBank())
        with pytest.raises(LuaError, match="float"):
            runtime.execute("output.setNumber(1, nil)")

    def test_globals_persist_between_execute_calls(self):
        runtime = LuaRuntime()
        runtime.execute("answer = 42")
        assert runtime.globals()["answer"] == 42


class TestCallIfExists:
    def test_missing_function_is_noop(self):
        LuaRuntime().call_if_exists("onTick")  # ничего не объявлено — не ошибка

    def test_function_is_called_with_arguments(self):
        runtime = LuaRuntime()
        runtime.execute("function httpReply(port, request, response) received = port .. request .. response end")
        runtime.call_if_exists("httpReply", 8080, "/a", "ok")
        assert runtime.globals()["received"] == "8080/aok"

    def test_error_inside_function_is_wrapped(self):
        runtime = LuaRuntime()
        runtime.execute("function onTick() error('inside') end")
        with pytest.raises(LuaError, match="inside"):
            runtime.call_if_exists("onTick")

    def test_python_exception_inside_api_called_from_function(self):
        runtime = LuaRuntime()
        runtime.globals()["output"] = OutputAPI(ChannelBank())
        runtime.execute("function onTick() output.setNumber(1, 'x') end")
        with pytest.raises(LuaError):
            runtime.call_if_exists("onTick")
