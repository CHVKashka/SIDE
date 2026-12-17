"""Минификатор Lua.

Lite-режимы (без переименования) обязаны сохранять программу точно: после
сжатия текст должен разбираться в ТУ ЖЕ цепочку токенов, что и исходник —
лексер Lua контекстно-свободен, значит и программа та же.

Hard-режим переименовывает идентификаторы, токены сравнить нельзя — для него
проверяется эквивалентность поведения: минифицированный код выполняется в том
же рантайме, что и симулятор, и должен печатать то же, что исходник.
"""

import re
from pathlib import Path

import pytest

from src.engine.runtime.lua_runtime import LuaError, LuaRuntime
from src.lua.lua_minifier import KEYWORDS, RESERVED, _significant_tokens, minify_lua

MODES = [(False, True), (False, False), (True, True), (True, False)]
MODE_IDS = ["lite", "lite-one-line", "hard", "hard-one-line"]
LITE_MODES = MODES[:2]
HARD_MODES = MODES[2:]

REPO_ROOT = Path(__file__).resolve().parent.parent


def tokens(text: str) -> list[tuple[str, str]]:
    """Цепочка токенов без номеров строк."""
    return [(kind, value) for kind, value, _line in _significant_tokens(text)]


def run(source: str) -> list[str]:
    """Что печатает скрипт при загрузке и одном тике; `LuaError` — с первым текстом ошибки."""
    out: list[str] = []
    runtime = LuaRuntime(on_print=out.append)
    runtime.execute(source)
    runtime.call_if_exists("onTick")
    return out


# ---------------------------------------------------------------------------
# Корпус валидных Lua-программ для lite-режимов.
# ---------------------------------------------------------------------------
SNIPPETS = {
    "empty": "",
    "only-comments": "-- nothing\n--[[ at all ]]\n--[==[ here ]==]",
    "comment-without-newline-at-eof": "x = 1 -- trailing",
    "bracket-line-comment": "--[note] ordinary comment, NOT a long one\nx = 1 --[x]\ny = 2\n",
    "numbers": "print(3, 42, .5, 0.5, 1e3, 0x10, 1E-2, 0x1p4, 0xA.8p0, 3., 2.5, 1e+3, 7//2)",
    "strings": r'print("a", "c\"d", "g\\", [[j]], [=[k]=], [=[ ]] ]=])' + r", 'b', 'e\'f')",
    "long-string-with-code": "local s = [[\nfunction fake() end\nif x then y = -1 end\n]]\nprint(#s)",
    "operators": "local a, b = 1, 2 print(a+b, a-b, a*b, a/b, a%b, a^b, -a, #\"ab\", a&b, a|b, a~b, a<<b, a>>b, a//b, ~a)",
    "comparisons": "local a, b = 1, 2 print(a<b, a<=b, a>b, a>=b, a==b, a~=b, a and b, a or b, not a)",
    "control-flow": (
        "function f(n)\n"
        "  local s = 0\n"
        "  for i = 1, n do s = s + i end\n"
        "  for k, v in pairs({a = 1}) do s = s + v end\n"
        "  while s > 10 do s = s - 10 end\n"
        "  repeat s = s + 1 until s >= 5\n"
        "  if s == 5 then s = 6 elseif s == 6 then s = 7 else s = 8 end\n"
        "  return s\n"
        "end\n"
        "print(f(4))\n"
    ),
    "goto-and-labels": "for i = 1, 3 do if i == 2 then goto continue end ::continue:: end print(1)",
    "nested-functions": "local function outer(a) return function(b) return function(c) return a + b + c end end end print(outer(1)(2)(3))",
    "varargs": "local function f(...) return select('#', ...), ... end print(f(1, 2, 3))",
    "tables": "local t = {1, 2, x = 3, [4] = 5, ['y'] = 6, {7, {8}}, z = function() return 9 end} print(t[1], t.x, t[4], t.y, t[6][1], t[6][2][1], t.z())",
    "method-calls": "local s = 'AbC' print(s:lower(), s:len(), ('x'):rep(2))",
    "multiple-assignment": "local a, b, c = 1, 2 c, a, b = b, c, a print(a, b, c)",
    "call-across-newline": "local f = function(x) return x end\nlocal r = f\n(1)\nprint(r, f\n(2))",
    "string-call-across-newline": 'local f = function(x) return x end\nprint(f\n"a", f\n{1})',
    "hazard-minus-minus": "local a, b, c = 5 - -3, 5- -3, 5 - - 3 print(a, b, c, - -a)",
    "hazard-concat-fraction": "local s = 'x' print(s .. .5, s .. .5 .. 'y', 3 .. 'x', 3 .. 4)",
    "hazard-concat-vararg": "local function f(...) return 'x' .. ... end print(f('y'))",
    "hazard-long-string-key": "local t = {} t[ [[k]] ] = 1 print(t[ [[k]] ])",
    "windows-line-endings": "local a = 1\r\nlocal b = 2\r\nprint(a + b)\r\n",
    "no-space-at-all": "local a,b=1,2;if a<b then print(a+b)end",
}


def bundled_library_sources() -> dict[str, str]:
    folder = REPO_ROOT / "libraries"
    return {f"bundled:{path.name}": path.read_text(encoding="utf-8") for path in sorted(folder.glob("*.lua"))}


CORPUS = {**SNIPPETS, **bundled_library_sources()}


class TestLiteKeepsEveryToken:
    @pytest.mark.parametrize("line_breakers", [True, False], ids=["keep-breaks", "one-line"])
    @pytest.mark.parametrize("name", sorted(CORPUS))
    def test_token_stream_is_unchanged(self, name, line_breakers):
        source = CORPUS[name]
        assert tokens(minify_lua(source, hard=False, line_breakers=line_breakers)) == tokens(source), name

    @pytest.mark.parametrize("hard, line_breakers", MODES, ids=MODE_IDS)
    @pytest.mark.parametrize("name", sorted(CORPUS))
    def test_never_grows_the_text(self, name, hard, line_breakers):
        source = CORPUS[name]
        assert len(minify_lua(source, hard=hard, line_breakers=line_breakers)) <= len(source), name


    @pytest.mark.parametrize("mode, line_breakers", [("conservation", True), ("conservation", False)])
    @pytest.mark.parametrize("name", sorted(CORPUS))
    def test_conservation_never_grows_the_text(self, name, mode, line_breakers):
        source = CORPUS[name]
        assert len(minify_lua(source, mode=mode, line_breakers=line_breakers)) <= len(source), name


class TestWhitespaceAndComments:
    @pytest.mark.parametrize("line_breakers", [True, False])
    def test_empty_and_comments_only(self, line_breakers):
        assert minify_lua("", line_breakers=line_breakers) == ""
        assert minify_lua("-- a\n--[[ b ]]", line_breakers=line_breakers) == ""

    def test_lite_keeps_line_breaks(self):
        # Переносы сохраняются (кроме последнего — за ним уже нет токенов).
        assert minify_lua("local a = 1\nlocal b = 2\n") == "local a=1\nlocal b=2"

    def test_lite_single_line(self):
        assert minify_lua("local a = 1\nlocal b = 2\n", line_breakers=False) == "local a=1 local b=2"

    def test_comments_removed_and_indentation_squeezed(self):
        source = "function onTick()  -- comment\n\tlocal a = 1 --[[mid]] + 2\nend\n"
        assert minify_lua(source) == "function onTick()\nlocal a=1+2\nend"

    def test_keyword_and_identifier_need_a_space(self):
        assert minify_lua("local x = not y") == "local x=not y"
        assert minify_lua("return nil") == "return nil"

    def test_number_dot_concat_keeps_space(self):
        assert minify_lua("print(1 .. 2)") == "print(1 ..2)"


class TestTokenJoining:
    """Lua читает лексемы жадно: некоторые пары токенов нельзя писать вплотную."""

    TOKENS = ["a", "b", "x1", "end_x", "3", "42", ".5", "1e3", "0x10", "3.", "2.5", '"s"', "'t'",
              "[[long]]", "[=[l]=]", "+", "-", "*", "/", "%", "^", "#", "~", "&", "|", "<<", ">>",
              "//", "..", "==", "~=", "<=", ">=", "<", ">", "=", "(", ")", "{", "}", "[", "]",
              ";", ":", ",", "::", "...", "and", "or", "not", "nil", "true", "function", "end", "do",
              "then", "else", "local", "return"]

    @pytest.mark.parametrize("line_breakers", [True, False], ids=["keep-breaks", "one-line"])
    def test_every_token_pair_relexes_into_the_same_two_tokens(self, line_breakers):
        # Полный перебор стыков: раньше так находились `- -` -> `--` (комментарий),
        # `.. .5` -> `...5`, `.. ...` -> `....`, `[ [[` -> `[[[` и еще два десятка.
        broken = []
        for first in self.TOKENS:
            for second in self.TOKENS:
                source = f"{first} {second}"
                expected = tokens(source)
                if [value for _kind, value in expected] != [first, second]:
                    continue  # сама пара с пробелом не разбирается на два токена
                if tokens(minify_lua(source, hard=False, line_breakers=line_breakers)) != expected:
                    broken.append(source)
        assert broken == []

    @pytest.mark.parametrize("source, expected", [
        ("local a = 5 - -3", "local a=5- -3"),
        ("local a = 5- -3", "local a=5- -3"),
        ("local a = 5 - - 3", "local a=5- -3"),
        ("local a=- -b", "local a=- -b"),
        ("local s = 'x' .. .5", "local s='x'.. .5"),
        ("local s = 'x' .. ... ", "local s='x'.. ..."),
        ("t[ [[k]] ]=1", "t[ [[k]]]=1"),
    ])
    def test_hazards_get_a_space(self, source, expected):
        assert minify_lua(source, line_breakers=False) == expected

    def test_newline_between_minuses_joins_safely_in_single_line_mode(self):
        assert minify_lua("local a = 5 -\n -3\n", line_breakers=False) == "local a=5- -3"

    @pytest.mark.parametrize("hard, line_breakers", MODES, ids=MODE_IDS)
    def test_hazard_still_runs_like_the_original(self, hard, line_breakers):
        source = "function onTick()\n  local a = 5 - -3\n  print(a)\nend"
        assert run(minify_lua(source, hard=hard, line_breakers=line_breakers)) == run(source) == ["8"]


class TestLexer:
    def test_tokens_carry_line_numbers(self):
        assert _significant_tokens("a\nbb\r\nccc") == [("name", "a", 1), ("name", "bb", 2), ("name", "ccc", 3)]

    def test_multiline_comment_counts_its_lines(self):
        assert _significant_tokens("--[[\n\n]] x") == [("name", "x", 3)]

    def test_multiline_string_is_one_token(self):
        # Строчный токен несёт номер строки своего ПОСЛЕДНЕГО символа.
        assert _significant_tokens("a = [[x\ny]] z")[2:] == [("string", "[[x\ny]]", 2), ("name", "z", 2)]

    def test_escaped_newline_inside_short_string(self):
        tokens_ = _significant_tokens('"a\\\nb" x')
        assert tokens_[0][1] == '"a\\\nb"' and tokens_[1][2] == 2


HARD_PROGRAMS = {
    "locals-and-params": "local function area(width, height) return width * height end\nlocal result = area(3, 4)\nfunction onTick() print(result) end",
    "globals": "counter = 0\nfunction bump(by) counter = counter + by return counter end\nfunction onTick() bump(2) bump(3) print(counter) end",
    "shadowing": 'x = "global"\nlocal function f(x) return x end\nfunction onTick()\n  local x = "local"\n  do local x = "inner" print(x) end\n  print(x, f("param"), x == "local")\nend',
    "loops": 'function onTick()\n  local s = 0\n  for i = 1, 4 do s = s + i end\n  for k, v in pairs({a = 2, b = 3}) do s = s + v end\n  local t = {10, 20}\n  for i, v in ipairs(t) do s = s + i * v end\n  print(s)\nend',
    "recursion": "local function fact(n) if n <= 1 then return 1 end return n * fact(n - 1) end\nfunction onTick() print(fact(5)) end",
    "mutual-recursion": "local isEven, isOdd\nfunction isEven(n) if n == 0 then return true end return isOdd(n - 1) end\nfunction isOdd(n) if n == 0 then return false end return isEven(n - 1) end\nfunction onTick() print(isEven(10), isOdd(7)) end",
    "closures": "function onTick()\n  local n = 0\n  local function inc() n = n + 1 return n end\n  inc() inc()\n  print(n)\nend",
    "goto": 'function onTick()\n  for i = 1, 10 do\n    if i > 2 then goto continue end\n    ::continue::\n  end\n  print("ok")\nend',
    "repeat-until-sees-body-locals": "function onTick()\n  local i = 0\n  repeat local y = i + 1 i = y until y >= 3\n  print(i)\nend",
    "varargs": "local function f(...) return select('#', ...) end\nfunction onTick() print(f(1, 2, 3)) end",
    "anonymous-function-argument": "local function apply(f, v) return f(v) end\nfunction onTick() print(apply(function(x) return x + 1 end, 1)) end",
    "swap": "local a, b = 1, 2\nfunction onTick()\n  a, b = b, a\n  local c, d\n  c, d = a, b\n  print(a, b, c, d)\nend",
    "method-on-local-table": "local obj = {}\nfunction obj:go(x) return x * 2 end\nfunction onTick() print(obj:go(3)) end",
    "table-keys-stay": 'local t = {name = "a", age = 1}\nfunction onTick() print(t.name, t.age, t["name"]) end',
    "array-part-values": "local x = 1\nlocal y = 2\nlocal function f(v) return v * 2 end\nlocal px = {y = 3}\n"
                         "function onTick()\n  local t = {x + y, f(x), px.y, x and y, {true, x + 1}, nil, f(y)}\n"
                         "  print(t[1], t[2], t[3], t[4], t[5][2], t[7])\nend",
    "alias-of-stdlib": "local m = math\nlocal s = 'x'\nfunction onTick() print(m.floor(2.7), s:upper()) end",
    "nested-call-scopes": "local a = 1\nfunction onTick()\n  local function g(b) return b end\n  local function h(c) return g(c) end\n  print(h(a), g(5))\nend",
    "stdlib-calls": "function onTick() print(string.format('%d-%s', 5, 'x')) end",
    "global-declared-before-use": "function twice(v) return v * 2 end\nlocal r = twice(4)\nfunction onTick() print(r) end",
}


@pytest.mark.parametrize("mode, line_breakers", [("conservation", True), ("conservation", False)])
@pytest.mark.parametrize("name", sorted(HARD_PROGRAMS))
def test_conservation_same_output_as_original(name, mode, line_breakers):
    source = HARD_PROGRAMS[name]
    assert run(minify_lua(source, mode=mode, line_breakers=line_breakers)) == run(source), name


class TestHardKeepsBehaviour:
    @pytest.mark.parametrize("hard, line_breakers", HARD_MODES, ids=MODE_IDS[2:])
    @pytest.mark.parametrize("name", sorted(HARD_PROGRAMS))
    def test_same_output_as_original(self, name, hard, line_breakers):
        source = HARD_PROGRAMS[name]
        assert run(minify_lua(source, hard=hard, line_breakers=line_breakers)) == run(source), name

    def test_short_names_replace_locals_params_and_globals(self):
        minified = minify_lua(HARD_PROGRAMS["locals-and-params"], hard=True, line_breakers=False)
        assert "area" not in minified and "width" not in minified and "height" not in minified
        assert "result" not in minified and "onTick" in minified

    def test_reserved_names_are_never_renamed(self):
        source = "local v = math.floor(2.7)\nfunction onTick() print(v, input.getNumber(1)) output.setNumber(1, v) screen.setColor(1, 2, 3) end\nhttpReply = function() end"
        minified = minify_lua(source, hard=True, line_breakers=False)
        for name in ("math", "floor", "onTick", "print", "input", "getNumber", "output", "setNumber", "screen", "setColor", "httpReply"):
            assert re.search(rf"(?<![A-Za-z0-9_]){name}(?![A-Za-z0-9_])", minified), name

    def test_reserved_covers_keywords_stormworks_and_stdlib(self):
        assert KEYWORDS <= RESERVED
        assert {"onTick", "onDraw", "httpReply", "input", "output", "property", "screen", "math", "string", "table"} <= RESERVED

    def test_table_keys_and_field_names_are_kept_for_local_tables(self):
        minified = minify_lua(HARD_PROGRAMS["table-keys-stay"], hard=True, line_breakers=False)
        assert "name" in minified and "age" in minified

    def test_short_names_do_not_collide_with_each_other(self):
        source = "local aa = 1 local ab = 2 local ac = 3 local ad = 4 local ae = 5\nfunction onTick() print(aa, ab, ac, ad, ae) end"
        assert run(minify_lua(source, hard=True, line_breakers=False)) == run(source) == ["1 2 3 4 5"]

    @pytest.mark.parametrize("hard, line_breakers", MODES, ids=MODE_IDS)
    def test_bundled_libraries_still_load(self, hard, line_breakers):
        if not bundled_library_sources():
            pytest.skip("в этом чекауте нет папки libraries/")
        for name, source in bundled_library_sources().items():
            runtime = LuaRuntime()
            runtime.execute(source)
            runtime.execute(minify_lua(source, hard=hard, line_breakers=line_breakers))  # не LuaError


class TestHardRenamingOfGlobalTableFields:
    """Поля таблиц не переименовываются (как в Pony IDE): это ломало доступ
    через псевдоним/параметр/строковый ключ и литералы таблиц."""

    PROGRAMS = {
        "alias": "T = {}\nT.f = function() return 1 end\nlocal u = T\nfunction onTick() print(u.f()) end",
        "passed-to-function": "T = {}\nT.f = function() return 1 end\nlocal function call(obj) return obj.f() end\nfunction onTick() print(call(T)) end",
        "string-key": 'T = {}\nT.f = 1\nfunction onTick() print(T["f"]) end',
        "table-literal": "T = {f = function() return 1 end}\nfunction onTick() print(T.f()) end",
    }

    @pytest.mark.parametrize("name", sorted(PROGRAMS))
    def test_same_output_as_original(self, name):
        source = self.PROGRAMS[name]
        assert run(minify_lua(source, hard=True, line_breakers=False)) == run(source), name


class TestConservationAndSmartOptimizations:
    """Механизмы из Pony IDE: бережный режим, частые короткие имена,
    удаление лишних скобок по приоритетам, `.4` вместо `0.4`, алиасы
    обращений к членам API и мультиприсваивания глобалов."""

    def test_conservation_keeps_globals_and_strips_locals(self):
        source = (
            "counter = 0\n"
            "function bump(amount) counter = counter + amount return counter end\n"
            "function onTick() print(bump(2)) end\n"
        )
        minified = minify_lua(source, mode="conservation", line_breakers=False)
        assert "counter" in minified and "bump" in minified and "onTick" in minified
        assert not minified.startswith("local ")
        assert run(minified) == run(source)

    def test_global_multi_assignment_is_renamed_in_hard_mode(self):
        source = "first, second = 1, 2\nfunction onTick() print(first, second) end\n"
        minified = minify_lua(source, mode="hard", line_breakers=False)
        assert "first" not in minified and "second" not in minified
        assert run(minified) == run(source) == ["1 2"]

    def test_conservation_does_not_rename_global_multi_assignment(self):
        source = "first, second = 1, 2\nfunction onTick() print(first, second) end\n"
        minified = minify_lua(source, mode="conservation", line_breakers=False)
        assert "first" in minified and "second" in minified
        assert run(minified) == run(source) == ["1 2"]

    def test_leading_zero_fraction_is_shortened(self):
        source = "X = 0.5 + 0.25\nfunction onTick() print(X) end\n"
        minified = minify_lua(source, mode="conservation", line_breakers=False)
        assert "0.5" not in minified and "0.25" not in minified
        assert run(minified) == run(source) == ["0.75"]

    def test_redundant_parens_removed_but_required_kept(self):
        source = (
            "X, Y = 2, 3\n"
            "function onTick()\n"
            "  local ok = (X * Y) ~= 0\n"
            "  local ratio = 1 + (X / Y)\n"
            "  local triple = (X + Y) * 3\n"
            "  if (X < Y) then print(ok, ratio, triple) end\n"
            "end\n"
        )
        minified = minify_lua(source, mode="conservation", line_breakers=False)
        assert "(X*Y)" not in minified
        assert "1+X/Y" in minified
        assert "(X+Y)*3" in minified
        assert "(X<Y)" not in minified
        assert run(minified) == run(source)

    @pytest.mark.parametrize("expression", [
        "a - (b - c)",      # левоассоциативное вычитание — скобки нужны
        "a * (b % c)",      # % не коммутирует с * — нужны
        "(a ^ b) ^ c",      # ^ правоассоциативен — нужны
        "not (a == b)",     # not связывает сильнее сравнения
        "-(a * b)",         # унарный минус сильнее *
        "(a .. b):len()",   # бинарное выражение как база метода
        '("x"):rep(2)',     # строковый литерал как база метода
    ])
    def test_required_parens_stay_and_behaviour_matches(self, expression):
        source = f"function onTick() local a, b, c = 2, 3, 4 print({expression}) end"
        minified = minify_lua(source, mode="hard", line_breakers=False)
        assert run(minified) == run(source)

    def test_multi_return_call_parens_are_kept(self):
        source = (
            "local function two() return 1, 2 end\n"
            "local function count(...) return select('#', ...) end\n"
            "function onTick() print(count((two()))) end\n"
        )
        minified = minify_lua(source, mode="hard", line_breakers=False)
        assert run(minified) == run(source) == ["1"]

    def test_member_references_are_aliased_when_they_pay_off(self):
        source = (
            "local a = math.max\n"
            "local b = math.max\n"
            "local c = math.max\n"
            "function onTick() print(a(1, 2), b(3, 4), c(5, 6)) end\n"
        )
        minified = minify_lua(source, mode="hard", line_breakers=False)
        assert minified.count("math.max") == 1
        assert run(minified) == run(source) == ["2 4 6"]

    def test_unknown_mode_is_rejected(self):
        with pytest.raises(ValueError):
            minify_lua("x = 1", mode="nope")

    @pytest.mark.parametrize("mode", ["lite", "conservation", "hard"])
    def test_bundled_libraries_still_load_in_all_modes(self, mode):
        if not bundled_library_sources():
            pytest.skip("в этом чекауте нет папки libraries/")
        for source in bundled_library_sources().values():
            runtime = LuaRuntime()
            runtime.execute(source)
            runtime.execute(minify_lua(source, mode=mode, line_breakers=False))


# Программа, где библиотечные вызовы встречаются достаточно часто, чтобы
# алиасы (`local a=input.getNumber`) окупились: у одиночных вызовов объявление
# алиаса длиннее самого обращения и добавлять его незачем.
ALIAS_PROGRAM = (
    "function onTick()\n"
    "  local a = math.floor(input.getNumber(1))\n"
    "  local b = math.floor(input.getNumber(2))\n"
    "  output.setNumber(1, a)\n"
    "  output.setNumber(2, b)\n"
    "  output.setNumber(3, a + b)\n"
    "  output.setBool(1, input.getBool(1))\n"
    "  output.setBool(2, input.getBool(2))\n"
    "  local c = math.sin(a) + math.cos(b)\n"
    "  print(c)\n"
    "end\n"
)

# Заглушки API Stormworks для проверки поведения без настоящего Simulator:
# реальные объекты input/output — Python-классы, здесь достаточно Lua-таблиц.
API_STUBS = (
    "input = {getNumber = function(c) return c * 2.5 end,"
    " getBool = function(c) return c % 2 == 1 end}\n"
    "output = {setNumber = function(c, v) print('N' .. c .. '=' .. v) end,"
    " setBool = function(c, v) print('B' .. c .. '=' .. tostring(v)) end}\n"
)


def run_with_api(source: str) -> list[str]:
    """Печатает скрипт после одной загрузки и одного тика при заглушках API."""
    out: list[str] = []
    runtime = LuaRuntime(on_print=out.append)
    runtime.execute(API_STUBS)
    runtime.execute(source)
    runtime.call_if_exists("onTick")
    return out


class TestHardAliases:
    """`hard=True` выносит библиотечные глобали и частые вызовы в алиасы."""

    def test_frequent_calls_are_replaced_by_aliases(self):
        minified = minify_lua(ALIAS_PROGRAM, hard=True, line_breakers=False)
        preamble, _, body = minified.partition(";")
        assert preamble.startswith("local "), minified
        # Сами имена API остаются в тексте — но только в объявлениях алиасов.
        assert "output.setNumber" in preamble
        assert "output.setNumber" not in body
        assert "input.getNumber" not in body
        assert "input.getBool" not in body

    def test_single_calls_are_not_aliased(self):
        # Один вызов в каждой функции: объявление алиаса не окупается.
        source = "function onTick() output.setNumber(1, 1) end"
        minified = minify_lua(source, hard=True, line_breakers=False)
        assert not minified.startswith("local ")
        assert "output.setNumber" in minified

    def test_aliased_program_behaves_like_the_original(self):
        assert run_with_api(minify_lua(ALIAS_PROGRAM, hard=True, line_breakers=False)) == run_with_api(ALIAS_PROGRAM)
        assert run_with_api(minify_lua(ALIAS_PROGRAM, hard=True, line_breakers=True)) == run_with_api(ALIAS_PROGRAM)

    def test_aliases_work_with_the_real_stormworks_api(self):
        """Алиас `local b=output.setNumber` — это ссылка на bound-метод
        Python-объекта API (настоящий Simulator), а не Lua-функция: проверяем,
        что такие вызовы работают и пишут в те же каналы."""
        from src.engine.runtime.simulator import Simulator

        def run_and_dump(source):
            errors: list[str] = []
            simulator = Simulator(on_error=errors.append, on_print=lambda _t: None, filename="main.lua")
            assert simulator.load(source), errors
            simulator.tick()
            numbers = dict(enumerate(simulator.output_bank.numbers, start=1))
            bools = dict(enumerate(simulator.output_bank.bools, start=1))
            return numbers, bools

        expected = run_and_dump(ALIAS_PROGRAM)
        for line_breakers in (True, False):
            minified = minify_lua(ALIAS_PROGRAM, hard=True, line_breakers=line_breakers)
            assert run_and_dump(minified) == expected, minified

    def test_shadowing_parameter_keeps_original_call(self):
        """Если приёмник — параметр (`function read(input)`), подменять его
        алиасом нельзя: внутри функции это уже не таблица API."""
        source = (
            "function read(input)\n"
            "  return input.getNumber(1)\n"
            "end\n"
            "function onTick()\n"
            "  output.setNumber(1, read(input))\n"
            "  output.setNumber(2, read(input))\n"
            "  output.setNumber(3, read(input))\n"
            "end\n"
        )
        minified = minify_lua(source, hard=True, line_breakers=False)
        # Вызов остался обращением к полю параметра (сам параметр переименован),
        # но в алиас `input.getNumber` он не превратился — иначе внутрь `read`
        # подставлялся бы метод глобальной таблицы API вместо переданной.
        assert "input.getNumber" not in minified
        assert run_with_api(minified) == run_with_api(source)

    def test_reserved_names_stay_reachable_for_the_api(self):
        """Алиасы не переименовывают API: `input`/`output`/`math` остаются в
        объявлениях алиасов, колбэк `onTick` — как есть."""
        minified = minify_lua(ALIAS_PROGRAM, hard=True, line_breakers=False)
        for name in ("input", "output", "onTick"):
            assert re.search(rf"(?<![A-Za-z0-9_]){name}(?![A-Za-z0-9_])", minified), name
        assert run_with_api(minified) == run_with_api(ALIAS_PROGRAM)

    @pytest.mark.parametrize("hard, line_breakers", HARD_MODES, ids=MODE_IDS[2:])
    def test_aliases_never_make_the_file_longer(self, hard, line_breakers):
        assert len(minify_lua(ALIAS_PROGRAM, hard=hard, line_breakers=line_breakers)) < len(ALIAS_PROGRAM)
