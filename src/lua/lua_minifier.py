"""Минификация Lua-кода под лимит Stormworks (8192 символа).

Чистый Python без Qt — логику можно тестировать отдельно (в том числе прогоном
полученного кода через lupa, которым пользуется симулятор).

Режимы сжатия:

* `lite` — только пробелы и комментарии; поток токенов сохраняется точно.
  С переносами (`line_breakers=True`) или в одну строку (`False`).
* `conservation` (бережный) — дополнительно переименовывает только локальные
  переменные, параметры, счётчики циклов и подписи; убирает лишние скобки по
  приоритетам Lua и ведущий ноль у дробей (`0.4` -> `.4`). Глобалы, поля
  таблиц и API остаются как есть — безопасно для композитных сетей и
  нескольких файлов.
* `hard` (сильный/агрессивный) — переименовывает и объявленные в файле
  глобальные функции/переменные (включая мультиприсваивания), а также
  выносит библиотечные глобали и их часто используемые члены
  (`math`, `output.setNumber`, `math.max`...) в короткие алиасы в начале
  чанка. Имена Stormworks-колбэков, stdlib, внешних глобалов и поля таблиц
  не переименовываются.
* Короткие имена выдаются по частоте использования (самые частые — первыми,
  `a..z`, `A..Z`, `_`, `a0..`), как в Pony IDE/luamin.
* `line_breakers=False` склеивает всё в одну строку, сохраняя перенос только
  там, где стык токенов изменил бы смысл (`f\n(1)`, строки).

Осторожность: переименование глобалей в `hard` рассчитано на итоговый
самодостаточный файл. Если тот же глобальный идентификатор используется в
другом файле композитной сети, переименование его разорвёт — для таких
случаев есть `conservation`, где глобалы не трогаются.
"""

import itertools
import re
from dataclasses import dataclass

KEYWORDS = frozenset(
    {
        "and", "break", "do", "else", "elseif", "end", "false", "for", "function",
        "goto", "if", "in", "local", "nil", "not", "or", "repeat", "return", "then",
        "true", "until", "while",
    }
)

RESERVED = KEYWORDS | frozenset(
    {
        # стандартная библиотека Lua 5.1–5.4
        "_G", "_ENV", "assert", "collectgarbage", "coroutine", "debug", "dofile",
        "error", "gcinfo", "getfenv", "getmetatable", "io", "ipairs", "load",
        "loadfile", "loadstring", "math", "module", "newproxy", "next", "os",
        "package", "pairs", "pcall", "print", "rawequal", "rawget", "rawlen",
        "rawset", "require", "select", "setfenv", "setmetatable", "string", "table",
        "tonumber", "tostring", "type", "unpack", "utf8", "xpcall",
        # библиотеки LuaJIT (Stormworks использует LuaJIT)
        "bit", "bit32", "ffi", "rawstring",
        # API Stormworks и колбэки микроконтроллера
        "input", "output", "property", "screen", "map", "async",
        "onTick", "onDraw", "onGraph", "onSpawn", "onRemove", "onDamage", "onFire",
        "onDash", "onOpened", "onClosed", "onSwitchedOn", "onSwitchedOff",
        "onColorIndexChanged", "onKeyboardInput", "httpReply", "g_savedata",
    }
)

_LONG_BRACKET = re.compile(r"\[(=*)\[")

# Глобалы, которые разрешено выносить в короткие локальные алиасы
# (`local a=math`). Это заведомо доступные на момент загрузки чанка
# read-only таблицы/функции: подмена ссылки на них коротким именем ничего не
# меняет по смыслу. Имена колбэков (`onTick`, `httpReply`) и `_G`/`_ENV` сюда
# сознательно не входят: их значение файл может объявлять сам.
ALIASABLE_GLOBALS = frozenset(
    {
        # API Stormworks
        "input", "output", "property", "screen", "map", "async",
        # стандартная библиотека (только то, что точно не переопределяется)
        "math", "string", "table", "coroutine", "bit", "bit32", "utf8", "os", "io",
        "print", "pairs", "ipairs", "next", "select", "type", "tostring", "tonumber",
        "error", "assert", "pcall", "xpcall", "rawget", "rawset", "rawequal", "unpack",
    }
)

# Токены, которые МОГУТ завершать выражение — после них стык `(`/строки на
# следующей строке опасен (Lua склеит их в вызов).
_EXPR_END = frozenset({"name", "number", "string", ")", "]", "}", "..."})

# Токены, после которых строка заведомо продолжается (перенос не является
# границей оператора).
_CONTINUE = frozenset(
    {
        "=", ",", "(", "[", "{", ";", "+", "-", "*", "/", "%", "^", "#", "~",
        "&", "|", "<", ">", "..", "...", "==", "~=", "<=", ">=", "<<", ">>", "//",
        "and", "or", "not", "function", "then", "do", "else", "elseif", "repeat",
        "in", "local", "return",
    }
)

_WORDLIKE = frozenset({"name", "number", "string"})

# Двухсимвольные начала лексем, которые могут возникнуть только на стыке двух
# токенов (внутри одного токена их уже разобрал `_significant_tokens`).
_MERGING_STARTS = frozenset({"--", "//", "~=", "..", "<<", "<=", ">>", ">=", "==", "[[", "::"})


# Допустимые символы коротких имён. Как в Pony IDE (и luamin): сначала все
# однобуквенные a..z, A..Z, _, потом двухбуквенные a0..a_, b0.. и т.д.
_IDENTIFIER_FIRST = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_"
_IDENTIFIER_REST = "0123456789" + _IDENTIFIER_FIRST


def _iter_short_names():
    yield from _IDENTIFIER_FIRST
    length = 2
    while True:
        for first in _IDENTIFIER_FIRST:
            for tail in itertools.product(_IDENTIFIER_REST, repeat=length - 1):
                yield first + "".join(tail)
        length += 1


class _ShortNames:
    """Генератор коротких имён (a, b, ..., z, aa, ...), не пересекающихся с
    reserved, именами самого исходника и уже выданными.

    Имена исходника резервируются целиком: алиасы библиотек (`local a=math`)
    объявляются в самом начале чанка, и объявленная ниже `local a` затенила бы
    такой алиас для всего оставшегося кода. Проще вообще не выдавать имена,
    которые в файле встречаются."""

    def __init__(self, reserved=()):
        self._iterator = _iter_short_names()
        self._used = set(RESERVED) | set(reserved)

    def next(self) -> str:
        for name in self._iterator:
            if name not in self._used:
                self._used.add(name)
                return name


def _significant_tokens(text: str):
    """Токены без пробелов и комментариев, с номером строки: (kind, value, line).

    kind: "name" | "number" | "string" | "symbol". Многострочные строки и
    комментарии учитываются при подсчёте строк, но в комментариях токены не
    выдаются.
    """
    tokens = []
    line = 1
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in " \t\f\v":
            i += 1
            continue
        if ch == "\r":
            if i + 1 < n and text[i + 1] == "\n":
                i += 1
            line += 1
            i += 1
            continue
        if ch == "\n":
            line += 1
            i += 1
            continue
        if text.startswith("--", i):
            match = _LONG_BRACKET.match(text, i + 2)
            if match:
                level = len(match.group(1))
                close = "]" + "=" * level + "]"
                end = text.find(close, match.end())
                if end == -1:
                    end = n
                else:
                    end += len(close)
                line += text.count("\n", i, end)
                i = end
            else:
                end = text.find("\n", i)
                i = n if end == -1 else end
            continue
        if ch in "\"'":
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == ch:
                    j += 1
                    break
                j += 1
            line += text.count("\n", i, j)
            tokens.append(("string", text[i:j], line))
            i = j
            continue
        if ch == "[":
            match = _LONG_BRACKET.match(text, i)
            if match:
                level = len(match.group(1))
                close = "]" + "=" * level + "]"
                end = text.find(close, match.end())
                if end == -1:
                    end = n
                else:
                    end += len(close)
                line += text.count("\n", i, end)
                tokens.append(("string", text[i:end], line))
                i = end
                continue
        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            tokens.append(("name", text[i:j], line))
            i = j
            continue
        if ch.isdigit() or (ch == "." and i + 1 < n and text[i + 1].isdigit()):
            j = i
            if text[j] == "0" and j + 1 < n and text[j + 1] in "xX":
                j += 2
                while j < n and text[j] in "0123456789abcdefABCDEF":
                    j += 1
                if j < n and text[j] == ".":
                    j += 1
                    while j < n and text[j] in "0123456789abcdefABCDEF":
                        j += 1
                if j < n and text[j] in "pP":
                    j += 1
                    if j < n and text[j] in "+-":
                        j += 1
                    while j < n and text[j].isdigit():
                        j += 1
            else:
                while j < n and text[j].isdigit():
                    j += 1
                if j < n and text[j] == ".":
                    j += 1
                    while j < n and text[j].isdigit():
                        j += 1
                if j < n and text[j] in "eE":
                    j += 1
                    if j < n and text[j] in "+-":
                        j += 1
                    while j < n and text[j].isdigit():
                        j += 1
            tokens.append(("number", text[i:j], line))
            i = j
            continue
        matched = False
        for op in ("...", "..", "==", "~=", "<=", ">=", "::", "<<", ">>", "//"):
            if text.startswith(op, i):
                tokens.append(("symbol", op, line))
                i += len(op)
                matched = True
                break
        if matched:
            continue
        tokens.append(("symbol", ch, line))
        i += 1
    return tokens


def _need_space(prev_kind, prev_value, cur_kind, cur_value) -> bool:
    if prev_kind in _WORDLIKE and cur_kind in _WORDLIKE:
        return True
    # Lua читает лексемы жадно, слева направо, поэтому некоторые пары токенов
    # нельзя писать вплотную — склейка превращается в ДРУГИЕ токены:
    #   `- -`   → `--`   комментарий вместо двух минусов (`a - -b`);
    #   `.. .5` → `...5` многоточие вместо конкатенации с 0.5;
    #   `.. ...`→ `....` то же с vararg (`"x" .. ...`);
    #   `[ [[`  → `[[[`  длинная строка вместо индекса длинной строкой;
    #   `/ /`, `~ =`, `< <`, `= =`, `: :` … — в `//`, `~=`, `<<`, `==`, `::`.
    # Проверяется именно стык последних/первых символов: если он начинается с
    # одной из двухсимвольных лексем ниже, первая «дотягивается» до второй.
    if prev_value and cur_value and prev_value[-1] + cur_value[0] in _MERGING_STARTS:
        return True
    if prev_kind == "number" and cur_kind == "symbol" and cur_value.startswith("."):
        return True  # `1..2` — цифра забирает точку себе, нужен пробел
    return False


def _emit_tokens(tokens, line_breakers, transform) -> str:
    out = []
    prev_kind = None
    prev_value = None
    prev_line = 0
    for index, (kind, value, line) in enumerate(tokens):
        if prev_line and line > prev_line:
            if line_breakers:
                out.append("\n")
                prev_kind = None
                prev_value = None
            else:
                prev_k = tokens[index - 1][0]
                keep = prev_k in _EXPR_END and (value == "(" or kind == "string")
                if keep:
                    out.append("\n")
                    prev_kind = None
                    prev_value = None
        if prev_kind is not None and _need_space(prev_kind, prev_value, kind, value):
            out.append(" ")
        new_value = transform(index, kind, value, line)
        out.append(value if new_value is None else new_value)
        prev_kind = kind
        prev_value = value
        prev_line = line
    return "".join(out)


# Приоритеты операторов Lua 5.3 (как в luamin/luaparse): от низкого к высокому.
_PRECEDENCE = {
    "or": 1,
    "and": 2,
    "<": 3, ">": 3, "<=": 3, ">=": 3, "~=": 3, "==": 3,
    "|": 4,
    "~": 5,
    "&": 6,
    "<<": 7, ">>": 7,
    "..": 8,
    "+": 9, "-": 9,
    "*": 10, "/": 10, "//": 10, "%": 10,
    "^": 12,
}
_RIGHT_ASSOC = frozenset({"^", ".."})
_UNARY_PRECEDENCE = 11
_PRIMARY_PRECEDENCE = 13
_UNARY_SYMBOLS = frozenset({"-", "#", "~"})
_GROUPING_PREV_KEYWORDS = frozenset(
    {"if", "elseif", "while", "until", "return", "and", "or", "not", "then", "do", "else", "repeat", "in"}
)


def _shorten_numbers(tokens):
    """`0.4` -> `.4`: ведущий ноль перед точкой в дробной записи не нужен."""
    result = []
    for kind, value, line in tokens:
        if kind == "number" and value.startswith("0.") and len(value) > 2 and value[2].isdigit():
            value = value[1:]
        result.append((kind, value, line))
    return result


def _match_pairs(tokens):
    """Пары индексов для `()`, `[]`, `{}` (index -> index парной скобки)."""
    pairs = {}
    stack = []
    matching = {")": "(", "]": "[", "}": "{"}
    for index, (kind, value, _line) in enumerate(tokens):
        if kind != "symbol":
            continue
        if value in ("(", "[", "{"):
            stack.append((value, index))
        elif value in matching:
            if stack and stack[-1][0] == matching[value]:
                _open, open_index = stack.pop()
                pairs[open_index] = index
                pairs[index] = open_index
    return pairs


@dataclass
class _ExprInfo:
    prec: int
    kind: str
    op: str | None
    assoc: str
    base_kind: str | None


def _ends_expression(token) -> bool:
    if token is None:
        return False
    kind, value, _line = token
    if kind in ("number", "string"):
        return True
    if kind == "name":
        if value in KEYWORDS:
            return value in ("true", "false", "nil", "end")
        return True
    if kind == "symbol":
        return value in (")", "]", "}", "...")
    return False


def _is_unary_symbol(tokens, index: int) -> bool:
    if index <= 0:
        return True
    return not _ends_expression(tokens[index - 1])


def _analyze_expression(tokens, start: int, end: int, pairs):
    """Проверяет, что `tokens[start:end]` — одно Lua-выражение, и возвращает
    сведения о его корневом операторе/приоритете. None — если выражение не
    распозналось (такие скобки не трогаем)."""
    i = start
    expect_operand = True
    operand_seen = False
    root_op = None
    root_prec = 0
    root_assoc = "left"
    starts_unary = False
    unary_op = None
    base_kind = None
    postfix = False
    multi_value = False

    def record_binary(op):
        nonlocal root_op, root_prec, root_assoc
        prec = _PRECEDENCE[op]
        assoc = "right" if op in _RIGHT_ASSOC else "left"
        if root_op is None or prec < root_prec:
            root_op, root_prec, root_assoc = op, prec, assoc
        elif prec == root_prec and root_assoc == "left":
            # В левоассоциативной цепочке корнем AST становится последний оператор.
            root_op, root_assoc = op, assoc

    while i < end:
        kind, value, _line = tokens[i]
        if kind == "name":
            if value in ("true", "false", "nil"):
                if not expect_operand:
                    return None
                if base_kind is None:
                    base_kind = "literal"
                operand_seen = True
                expect_operand = False
                postfix = False
                multi_value = False
            elif value == "not":
                if not expect_operand:
                    return None
                if not operand_seen and root_op is None and base_kind is None:
                    starts_unary = True
                    unary_op = value
                expect_operand = True
            elif value in ("and", "or"):
                if expect_operand:
                    return None
                record_binary(value)
                expect_operand = True
            elif value in KEYWORDS:
                return None
            else:
                if not expect_operand:
                    return None
                if base_kind is None:
                    base_kind = "name"
                operand_seen = True
                expect_operand = False
                postfix = False
                multi_value = False
            i += 1
            continue
        if kind in ("number", "string"):
            if not expect_operand:
                if kind == "string":
                    # f"строка" — вызов функции строковым литералом.
                    postfix = True
                    multi_value = True
                    i += 1
                    continue
                return None
            if base_kind is None:
                base_kind = "number" if kind == "number" else "string"
            operand_seen = True
            expect_operand = False
            postfix = False
            multi_value = False
            i += 1
            continue
        if kind != "symbol":
            return None
        if value == "...":
            if not expect_operand:
                return None
            if base_kind is None:
                base_kind = "vararg"
            operand_seen = True
            expect_operand = False
            postfix = True
            multi_value = True
            i += 1
            continue
        if value == "(":
            close = pairs.get(i)
            if close is None or close >= end:
                return None
            if expect_operand:
                if base_kind is None:
                    base_kind = "paren"
                operand_seen = True
                expect_operand = False
                postfix = False
                multi_value = False
            else:
                postfix = True
                multi_value = True
            i = close + 1
            continue
        if value == "[":
            if expect_operand:
                return None
            close = pairs.get(i)
            if close is None or close >= end:
                return None
            postfix = True
            multi_value = False
            i = close + 1
            continue
        if value == "{":
            close = pairs.get(i)
            if close is None or close >= end:
                return None
            if expect_operand:
                if base_kind is None:
                    base_kind = "table"
                operand_seen = True
                expect_operand = False
                postfix = False
                multi_value = False
            else:
                postfix = True
                multi_value = True
            i = close + 1
            continue
        if value in (")", "]", "}", ",", ";"):
            return None
        if value in (".", ":"):
            if expect_operand or i + 1 >= end or tokens[i + 1][0] != "name":
                return None
            postfix = True
            multi_value = False
            expect_operand = False
            i += 2
            continue
        if value in _UNARY_SYMBOLS and expect_operand:
            if not operand_seen and root_op is None and base_kind is None:
                starts_unary = True
                unary_op = value
            expect_operand = True
            i += 1
            continue
        if value in _PRECEDENCE:
            if expect_operand:
                return None
            record_binary(value)
            expect_operand = True
            i += 1
            continue
        return None

    if expect_operand or not operand_seen:
        return None

    if root_op is not None and starts_unary and _UNARY_PRECEDENCE < root_prec:
        # `-a^b` — корень унарный минус, хотя ^ приоритетнее.
        return _ExprInfo(_UNARY_PRECEDENCE, "unary", unary_op, "right", base_kind)
    if root_op is not None:
        kind = "logical" if root_op in ("and", "or") else "binary"
        return _ExprInfo(root_prec, kind, root_op, root_assoc, base_kind)
    if starts_unary:
        return _ExprInfo(_UNARY_PRECEDENCE, "unary", unary_op, "right", base_kind)
    if multi_value:
        kind = "vararg" if base_kind == "vararg" else "call"
        return _ExprInfo(_PRIMARY_PRECEDENCE, kind, None, "left", base_kind)
    if postfix:
        return _ExprInfo(_PRIMARY_PRECEDENCE, base_kind or "primary", None, "left", base_kind)
    return _ExprInfo(_PRIMARY_PRECEDENCE, base_kind or "primary", None, "left", base_kind)


def _is_grouping_paren(tokens, index: int) -> bool:
    if index == 0:
        return True
    kind, value, _line = tokens[index - 1]
    if kind == "symbol":
        if value in (")", "]", "}", ".", ":", "..."):
            return False
        return value in (
            "(", "[", "{", ";", ",", "=", "+", "-", "*", "/", "//", "%", "^",
            "#", "~", "&", "|", "<<", ">>", "..", "==", "~=", "<", ">", "<=", ">=",
        )
    if kind == "name":
        if value == "function":
            return False
        if value in KEYWORDS:
            return value in _GROUPING_PREV_KEYWORDS
        return False
    return False


def _postfix_starts_expression_base(token) -> bool:
    if token is None:
        return False
    kind, value, _line = token
    if kind == "string":
        return True
    return kind == "symbol" and value in (".", ":", "[", "(", "{")


def _parens_needed_for_operator(inner: _ExprInfo, parent_op: str, direction: str) -> bool:
    parent_prec = _PRECEDENCE[parent_op]
    if inner.prec < parent_prec:
        return True
    if inner.prec > parent_prec:
        return False
    # Равный приоритет: правило luamin (с учётом коммутативных `+` и `*`).
    if (
        inner.assoc != direction
        and parent_op != "+"
        and not (parent_op == "*" and inner.op in ("/", "*"))
    ):
        return True
    return False


def _parens_required(tokens, open_index: int, close_index: int, inner: _ExprInfo) -> bool:
    prev = tokens[open_index - 1] if open_index > 0 else None
    nxt = tokens[close_index + 1] if close_index + 1 < len(tokens) else None
    if prev is not None:
        pk, pv, _line = prev
        if pk == "name":
            if pv == "not":
                if inner.prec < _UNARY_PRECEDENCE:
                    return True
            elif pv in ("and", "or"):
                if _parens_needed_for_operator(inner, pv, "right"):
                    return True
        elif pk == "symbol" and pv in _PRECEDENCE:
            if pv in _UNARY_SYMBOLS and _is_unary_symbol(tokens, open_index - 1):
                if inner.prec < _UNARY_PRECEDENCE:
                    return True
            elif _parens_needed_for_operator(inner, pv, "right"):
                return True
    if nxt is not None:
        nk, nv, _line = nxt
        if nk == "name" and nv in ("and", "or"):
            if _parens_needed_for_operator(inner, nv, "left"):
                return True
        elif nk == "symbol" and nv in _PRECEDENCE:
            if _parens_needed_for_operator(inner, nv, "left"):
                return True
        elif _postfix_starts_expression_base(nxt):
            if inner.kind not in ("name", "paren", "primary") or inner.base_kind not in ("name", "paren"):
                return True
    return False


def _strip_redundant_parens(tokens):
    """Убирает скобки, которые не нужны по приоритетам Lua (как luamin):
    `(a*b)~=0` -> `a*b~=0`, `1+(a/b)` -> `1+a/b`, `if (x) then` -> `if x then`.
    Скобки вокруг вызова/`...` не трогаются: они обрезают несколько
    возвращаемых значений в Lua."""
    tokens = list(tokens)
    changed = True
    while changed:
        changed = False
        pairs = _match_pairs(tokens)
        for index, (kind, value, _line) in enumerate(tokens):
            if kind != "symbol" or value != "(" or not _is_grouping_paren(tokens, index):
                continue
            close = pairs.get(index)
            if close is None or close <= index + 1:
                continue
            inner = _analyze_expression(tokens, index + 1, close, pairs)
            if inner is None or inner.kind in ("call", "vararg"):
                continue
            if _parens_required(tokens, index, close, inner):
                continue
            del tokens[close]
            del tokens[index]
            changed = True
            break
    return tokens


def _shorthand_keys(tokens) -> set[str]:
    """Имена-шорткаты в таблицах `{foo}` (Lua 5.3+): `{foo}` — это и ключ
    "foo", и значение переменной foo, поэтому переименовывать такие имена
    нельзя."""
    keys = set()
    depth = 0
    expect_key = False
    for index, (kind, value, _line) in enumerate(tokens):
        if kind == "symbol":
            if value == "{":
                depth += 1
                expect_key = True
            elif value == "}":
                if depth:
                    depth -= 1
            elif depth:
                if value in (",", ";"):
                    expect_key = True
                else:
                    expect_key = False
        elif kind == "name" and depth and expect_key:
            nxt = tokens[index + 1][1] if index + 1 < len(tokens) else ""
            if nxt in (",", ";", "}"):
                keys.add(value)
    return keys


def _reference_counts(tokens) -> dict[str, int]:
    """Сколько раз каждое имя встречается как ССЫЛКА — обращения к полям
    (`t.name`, `t:name`) не считаются: они не переименовываются и алиасами не
    заменяются."""
    counts: dict[str, int] = {}
    for index, (kind, value, _line) in enumerate(tokens):
        if kind != "name":
            continue
        prev = tokens[index - 1] if index else None
        if prev is not None and prev[0] == "symbol" and prev[1] in (".", ":"):
            continue
        counts[value] = counts.get(value, 0) + 1
    return counts


def _assigned_names(tokens) -> set[str]:
    """Имена, которым в файле что-то присваивают (`name = ...`, `local name`,
    `function name`, поле-ключ `{name = ...}`). Такие имена не алиасим:
    алиас запомнил бы значение на момент загрузки чанка, а файл его меняет."""
    assigned: set[str] = set()
    total = len(tokens)
    for index, (kind, value, _line) in enumerate(tokens):
        if kind != "name":
            continue
        prev = tokens[index - 1] if index else None
        if prev is not None and prev[0] == "symbol" and prev[1] in (".", ":"):
            continue
        nxt = tokens[index + 1] if index + 1 < total else None
        if nxt is not None and nxt[0] == "symbol" and nxt[1] == "=":
            assigned.add(value)
        elif prev is not None and prev[0] == "name" and prev[1] in ("local", "function"):
            assigned.add(value)
    return assigned


def _member_ref_counts(tokens) -> dict[tuple[str, str], int]:
    """Сколько раз встречается обращение `receiver.field` к библиотечной
    глобали (не обязательно вызов): `output.setNumber(1, x)` и
    `local f = math.floor` алиасятся одинаково — выражение `receiver.field`
    заменяется коротким именем."""
    counts: dict[tuple[str, str], int] = {}
    total = len(tokens)
    for index in range(total - 2):
        kind, value, _line = tokens[index]
        if kind != "name" or value not in ALIASABLE_GLOBALS:
            continue
        prev = tokens[index - 1] if index else None
        if prev is not None and prev[0] == "symbol" and prev[1] in (".", ":"):
            continue
        dot = tokens[index + 1]
        field = tokens[index + 2]
        if dot[0] != "symbol" or dot[1] != "." or field[0] != "name":
            continue
        key = (value, field[1])
        counts[key] = counts.get(key, 0) + 1
    return counts


def _plan_names(tokens, *, no_rename, declared, local_names, global_refs,
                rename_globals: bool, use_aliases: bool):
    """Планирует короткие имена одним проходом, как Pony IDE:

    * частые идентификаторы (`local`, параметры, объявленные глобалы) получают
      самые короткие имена первыми;
    * библиотечные глобали (`math`, `input`, ...) и их члены
      (`output.setNumber`, `math.max`) выносятся в алиасы, только если
      реально экономят байты;
    * имена, которые останутся в тексте как есть (API, колбэки, внешние
      глобалы, внешние поля), резервируются, чтобы короткое имя их не затенило.
    """
    if rename_globals:
        protected = set(RESERVED) | set(no_rename) | (set(global_refs) - set(declared))
    else:
        protected = set(RESERVED) | set(no_rename) | set(global_refs) | set(declared)
    names = _ShortNames(protected)
    counts = _reference_counts(tokens)

    renameable = set(local_names)
    if rename_globals:
        renameable |= set(declared)
    renameable -= set(no_rename)

    entities: list[dict] = []
    for name in renameable:
        entities.append({"type": "rename", "name": name, "weight": max(counts.get(name, 0), 1)})

    global_candidates = []
    member_candidates = []
    if use_aliases:
        blocked = set(no_rename) | set(declared) | _assigned_names(tokens)
        member_refs = _member_ref_counts(tokens)
        for key, count in member_refs.items():
            receiver, field = key
            if receiver in blocked:
                continue
            expr = f"{receiver}.{field}"
            # Предварительная оценка по одному символу, чтобы не тратить
            # дефицитные короткие имена на невыгодные алиасы.
            if count * (len(expr) - 1) <= len(expr) + 8:
                continue
            member_candidates.append({
                "type": "member_alias", "key": key, "expr": expr,
                "weight": count, "name": expr,
            })
        adjusted = dict(counts)
        for item in member_candidates:
            receiver = item["key"][0]
            if receiver in adjusted:
                adjusted[receiver] -= item["weight"]
        for name, count in adjusted.items():
            if name not in ALIASABLE_GLOBALS or name in blocked or count <= 0:
                continue
            if count * (len(name) - 1) <= len(name) + 8:
                continue
            global_candidates.append({
                "type": "global_alias", "name": name, "weight": count,
            })
    entities.extend(global_candidates)
    entities.extend(member_candidates)
    entities.sort(key=lambda item: (-item["weight"], item["type"], item["name"]))

    for item in entities:
        item["short"] = names.next()

    rename_map = {item["name"]: item["short"] for item in entities if item["type"] == "rename"}
    global_alias: dict[str, str] = {}
    for item in global_candidates:
        name, short = item["name"], item["short"]
        if item["weight"] * (len(name) - len(short)) > len(name) + len(short) + 7:
            global_alias[name] = short
    member_alias: dict[tuple[str, str], str] = {}
    for item in member_candidates:
        expr, short = item["expr"], item["short"]
        if item["weight"] * (len(expr) - len(short)) > len(expr) + len(short) + 7:
            member_alias[item["key"]] = short

    local_map = {name: rename_map[name] for name in local_names if name in rename_map}
    if rename_globals:
        global_map = {name: rename_map[name] for name in declared if name in rename_map}
    else:
        global_map = {}
    return names, local_map, global_map, global_alias, member_alias


def _alias_preamble(global_alias, member_alias) -> str:
    """Объявления алиасов в начале чанка: `local a,b,c=math,output,output.setNumber;`.

    Синтаксис Lua — сначала список имён, потом ОДИН `=` и список значений
    (`local a=math,b=output` — ошибка разбора), поэтому имена и выражения
    печатаются двумя отдельными группами. Инициализаторы вычисляются до
    появления новых локальных имён, то есть `output.setNumber` тут — ещё
    глобальная таблица API, а не свежий алиас. Точка с запятой отделяет
    объявления от первого токена кода: в режиме «в одну строку» переноса
    строки там нет."""
    shorts: list[str] = []
    exprs: list[str] = []
    for name, short in global_alias.items():
        shorts.append(short)
        exprs.append(name)
    for (receiver, field), short in member_alias.items():
        shorts.append(short)
        exprs.append(f"{receiver}.{field}")
    if not shorts:
        return ""
    return f"local {','.join(shorts)}={','.join(exprs)};"


class _HardEmitter:
    """Применяет переименования при обходе токенов. `transform` совместим с
    `_emit_tokens`. Области видимости отслеживаются по блокам Lua (функции,
    циклы for/while, ветки if, блоки do, repeat)."""

    def __init__(self, tokens, globals_map, no_rename, names, alias_map=None, member_alias=None,
                 local_map=None):
        self.tokens = tokens
        self.globals_map = globals_map
        self.no_rename = no_rename
        self.names = names
        # План коротких имён для локальных объявлений (по исходному имени).
        # Если для имени плана нет — выдаём следующее свободное (например,
        # в диагностическом проходе, который только собирает имена).
        self.local_map = local_map if local_map is not None else {}
        # Алиасы библиотечных глобалей (`math` -> `a`) и их членов
        # (`output.setNumber` -> `b`).
        self.alias_map = alias_map or {}
        self.member_alias = member_alias or {}
        # индекс токена -> что выбросить: `.` и имя поля после замены
        # `receiver.field` на алиас.
        self.drop: set[int] = set()
        self.scopes = [{}]
        self.block_kinds = []
        self.declared_locals: set[str] = set()
        self.global_refs: set[str] = set()
        self.declared_globals: set[str] = set()
        self.collect_locals = False
        self.func_name_mode = False
        self.pending_local_function = False
        self.pending_params = None
        self.for_vars = None
        self.for_collected = None
        self.in_for_expr = False
        self.constructor = []
        self.skip_next = False
        self.in_label = False
        self.deferred_repeat_pop = False
        self.repeat_until_line = 0

    def _local_short(self, name):
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    def _assign_local_name(self, name):
        self.declared_locals.add(name)
        if name in self.no_rename:
            return name
        short = self.local_map.get(name)
        if short is None:
            short = self.names.next()
            self.local_map[name] = short
        return short

    def _declare(self, name) -> str:
        short = self._assign_local_name(name)
        self.scopes[-1][name] = short
        return short

    def _is_global_declaration(self, index: int) -> bool:
        """Объявляет ли токен `index` глобал: `name = ...`, `a, b = ...`,
        `function name(...)` (не поле и не локальное объявление — те сюда не
        доходят, их разбирают ветки выше)."""
        total = len(self.tokens)
        prev = self.tokens[index - 1] if index else None
        nxt = self.tokens[index + 1] if index + 1 < total else None
        if (
            prev is not None and prev[0] == "name" and prev[1] == "function"
            and nxt is not None and nxt[0] == "symbol" and nxt[1] == "("
        ):
            return True
        j = index + 1
        while j < total:
            kind, token_value, _line = self.tokens[j]
            if kind == "symbol" and token_value == "=":
                return True
            if (
                kind == "symbol" and token_value == ","
                and j + 1 < total
                and self.tokens[j + 1][0] == "name"
                and self.tokens[j + 1][1] not in KEYWORDS
            ):
                j += 2
                continue
            return False
        return False

    def _member_alias_at(self, index, receiver):
        """Короткий алиас для `receiver.field` (вызова или ссылки на
        функцию): `output.setNumber(1, x)` -> `b(1,x)`. Возвращает имя алиаса
        и помечает `.` и имя поля на удаление; None — если обращение не
        алиасится или приёмник затенён локальной переменной."""
        if not self.member_alias or index + 2 >= len(self.tokens):
            return None
        dot = self.tokens[index + 1]
        field = self.tokens[index + 2]
        if dot[0] != "symbol" or dot[1] != "." or field[0] != "name":
            return None
        alias = self.member_alias.get((receiver, field[1]))
        if alias is None:
            return None
        self.drop.add(index + 1)
        self.drop.add(index + 2)
        return alias

    def transform(self, index, kind, value, line):
        if index in self.drop:
            return ""

        if self.deferred_repeat_pop and line > self.repeat_until_line:
            if index == 0 or self.tokens[index - 1][1] not in _CONTINUE:
                if len(self.scopes) > 1:
                    self.scopes.pop()
                    self.block_kinds.pop()
                self.deferred_repeat_pop = False

        if kind != "name":
            if kind == "symbol":
                self._symbol(value)
            elif self.constructor and kind in ("number", "string"):
                self.constructor[-1] = False
            return None

        # позиция поля — после `.` или `:` (в т.ч. `t.end` — не ключевое слово)
        if index > 0 and self.tokens[index - 1][0] == "symbol" and self.tokens[index - 1][1] in (".", ":"):
            return None

        if value in KEYWORDS:
            self._keyword(index, value, line)
            return None

        if self.skip_next:
            self.skip_next = False
            return None
        if self.in_label:
            return None

        # объявления локальных имён
        if self.collect_locals:
            short = self._declare(value)
            nxt = self.tokens[index + 1] if index + 1 < len(self.tokens) else None
            if not (nxt and nxt[0] == "symbol" and nxt[1] == ","):
                self.collect_locals = False
            return short
        if self.pending_params is not None:
            short = self._assign_local_name(value)
            self.pending_params[value] = short
            return short
        if self.for_vars is not None:
            short = self._assign_local_name(value)
            self.for_vars[value] = short
            return short
        if self.constructor and self.constructor[-1]:
            # Имя в начале поля таблицы — ключ только если за ним сразу идёт
            # `=` (`{key = value}`). Иначе это начало выражения-ЗНАЧЕНИЯ
            # (`{x + y}`, `{f(x)}`, `{x.y}`), и его нужно переименовывать как
            # обычную ссылку. Голый `{x}` защищён отдельно (`no_rename`).
            nxt = self.tokens[index + 1] if index + 1 < len(self.tokens) else None
            if nxt is not None and nxt[0] == "symbol" and nxt[1] == "=":
                return None
            self.constructor[-1] = False
        if self.pending_local_function:
            self.pending_local_function = False
            return self._declare(value)

        # ссылка
        if value in self.no_rename:
            return None
        short = self._local_short(value)
        if short is None:
            self.global_refs.add(value)
            if value not in RESERVED and self._is_global_declaration(index):
                self.declared_globals.add(value)
            member_short = self._member_alias_at(index, value)
            if member_short is not None:
                if self.constructor:
                    self.constructor[-1] = False
                return member_short
            short = self.globals_map.get(value)
            if short is None:
                short = self.alias_map.get(value)
        if self.constructor:
            self.constructor[-1] = False
        return short

    def _symbol(self, value):
        if self.collect_locals and value != ",":
            self.collect_locals = False
        if value == "{":
            self.constructor.append(True)
        elif value == "}":
            if self.constructor:
                self.constructor.pop()
        elif self.constructor:
            if value in (",", ";"):
                self.constructor[-1] = True
            else:
                self.constructor[-1] = False
        if value == "::":
            self.in_label = not self.in_label
        if value == "(" and self.func_name_mode:
            self.func_name_mode = False
            self.pending_params = {}
        elif value == ")" and self.pending_params is not None:
            self.scopes.append(self.pending_params)
            self.block_kinds.append("function")
            self.pending_params = None
        if value == "=" and self.for_vars is not None:
            self.for_vars = None
            self.in_for_expr = True

    def _keyword(self, index, value, line):
        if value == "function":
            self.func_name_mode = True
        elif value == "local":
            nxt = self.tokens[index + 1] if index + 1 < len(self.tokens) else None
            if nxt and nxt[0] == "name" and nxt[1] == "function":
                self.pending_local_function = True
            else:
                self.collect_locals = True
        elif value == "for":
            self.for_collected = {}
            self.for_vars = self.for_collected
        elif value == "in":
            if self.for_vars is not None:
                self.for_vars = None
                self.in_for_expr = True
        elif value == "do":
            if self.in_for_expr and self.for_collected is not None:
                self.scopes.append(self.for_collected)
                self.block_kinds.append("for")
                self.for_collected = None
                self.in_for_expr = False
            else:
                self.scopes.append({})
                self.block_kinds.append("do")
        elif value == "then":
            self.scopes.append({})
            self.block_kinds.append("if")
        elif value in ("elseif", "else"):
            if self.scopes and self.block_kinds and self.block_kinds[-1] == "if":
                self.scopes.pop()
                self.block_kinds.pop()
                self.scopes.append({})
                self.block_kinds.append("if")
        elif value == "repeat":
            self.scopes.append({})
            self.block_kinds.append("repeat")
        elif value == "until":
            self.deferred_repeat_pop = True
            self.repeat_until_line = line
        elif value == "end":
            if self.deferred_repeat_pop:
                if len(self.scopes) > 1:
                    self.scopes.pop()
                    self.block_kinds.pop()
                self.deferred_repeat_pop = False
            if len(self.scopes) > 1:
                self.scopes.pop()
                self.block_kinds.pop()
        elif value == "goto":
            self.skip_next = True


def minify_lua(text: str, *, hard: bool = False, line_breakers: bool = True, mode: str | None = None) -> str:
    """Сжимает Lua-код.

    Режимы (`mode`): `lite` — только пробелы/комментарии (токены не меняются);
    `conservation` — плюс переименование локальных/параметров, скобки и
    `.4` (безопасно для нескольких файлов: глобалы и поля не трогаются);
    `hard` — максимальное сжатие: переименование всех объявленных имён,
    алиасы библиотек/API и т.п. `hard=True` — сокращение для `mode="hard"`.
    `line_breakers=False` — склейка в одну строку."""
    if mode is None:
        mode = "hard" if hard else "lite"
    mode = str(mode).strip().lower()
    if mode in ("hard", "aggressive"):
        mode = "hard"
    elif mode in ("conservation", "conservative", "safe"):
        mode = "conservation"
    elif mode in ("lite", "light"):
        mode = "lite"
    else:
        raise ValueError(f"unknown minify mode: {mode!r}")

    tokens = _significant_tokens(text)
    if mode == "lite":
        return _emit_tokens(tokens, line_breakers, lambda index, kind, value, line: None)

    tokens = _shorten_numbers(tokens)
    tokens = _strip_redundant_parens(tokens)
    info = _prepare_name_info(tokens)
    if mode == "conservation":
        return _minify_conservation(tokens, line_breakers, info)

    plain = _minify_hard(tokens, line_breakers, use_aliases=False, info=info)
    aliased = _minify_hard(tokens, line_breakers, use_aliases=True, info=info)
    # Окупаемость алиасов считается по токенам, а затенённые в файле имена
    # могут съесть часть экономии — если с алиасами текст всё же длиннее,
    # отдаём вариант без них (минификатор не должен увеличивать файл).
    return aliased if len(aliased) < len(plain) else plain


def _prepare_name_info(tokens):
    """Один диагностический проход эмиттера: какие имена объявляются
    локально, какие — глобально, и какие используются как глобальные
    (в т.ч. внешние/API)."""
    no_rename = _shorthand_keys(tokens)
    probe = _HardEmitter(tokens, {}, no_rename, _ShortNames())
    _emit_tokens(tokens, False, probe.transform)
    declared = {name for name in probe.declared_globals if name not in no_rename}
    return no_rename, declared, probe.declared_locals, probe.global_refs


def _minify_conservation(tokens, line_breakers: bool, info) -> str:
    """Бережный режим: переименовываются только локальные имена/параметры."""
    no_rename, declared, local_names, global_refs = info
    names, local_map, global_map, _, _ = _plan_names(
        tokens,
        no_rename=no_rename,
        declared=declared,
        local_names=local_names,
        global_refs=global_refs,
        rename_globals=False,
        use_aliases=False,
    )
    emitter = _HardEmitter(tokens, global_map, no_rename, names, local_map=local_map)
    return _emit_tokens(tokens, line_breakers, emitter.transform)


def _minify_hard(tokens, line_breakers, *, use_aliases: bool, info) -> str:
    """Один проход hard-режима: переименование + (опционально) алиасы."""
    no_rename, declared, local_names, global_refs = info
    names, local_map, global_map, alias_map, member_alias = _plan_names(
        tokens,
        no_rename=no_rename,
        declared=declared,
        local_names=local_names,
        global_refs=global_refs,
        rename_globals=True,
        use_aliases=use_aliases,
    )
    emitter = _HardEmitter(
        tokens, global_map, no_rename, names,
        alias_map=alias_map, member_alias=member_alias, local_map=local_map,
    )
    body = _emit_tokens(tokens, line_breakers, emitter.transform)
    return _alias_preamble(alias_map, member_alias) + body
