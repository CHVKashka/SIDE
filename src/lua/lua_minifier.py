"""Минификация Lua-кода под лимит Stormworks (8192 символа).

Чистый Python без Qt — логику можно тестировать отдельно (в том числе прогоном
полученного кода через lupa, которым пользуется симулятор).

Режимы сжатия (комбинация двух флагов):

* `line_breakers=True`  — сохранить переносы строк (сжимается только лишнее
  внутри строк: комментарии, отступы, лишние пробелы).
* `line_breakers=False` — "в одну строку": переносы строк убираются. На месте
  границ операторов, где стык двух токенов мог бы изменить смысл (номер
  литерал за которым начинается `(` или строка), перенос сохраняется — это
  единственный способ не сломать код вроде `f\n(1)` (это вызов `f(1)`) и
  `x=1\n(y)()`.
* `hard=True`  — дополнительно переименовывает идентификаторы для максимального
  сжатия: локальные переменные/параметры/счётчики циклов, объявленные в файле
  глобальные функции и глобальные переменные (`function name(...)`,
  `name = ...`), а также поля/методы переименованных глобалей (`name.field`,
  `name:field`). Имена Stormworks-колбэков, stdlib и поля чужих/локальных
  таблиц не трогаются.
* `hard=False` — только сжатие пробелов/комментариев.

Осторожность: переименование глобалей рассчитано на итоговый самодостаточный
файл. Если тот же глобальный идентификатор используется в другом файле
композитной сети, переименование его разорвёт — поэтому reserved-список
защищает колбэки Stormworks (`onTick`, `onDraw`, `httpReply`, ...) и stdlib.
"""

import itertools
import re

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
        "input", "output", "property", "screen",
        "onTick", "onDraw", "onGraph", "onSpawn", "onRemove", "onDamage", "onFire",
        "onDash", "onOpened", "onClosed", "onSwitchedOn", "onSwitchedOff",
        "onColorIndexChanged", "onKeyboardInput", "httpReply",
    }
)

_LONG_BRACKET = re.compile(r"\[(=*)\[")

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


def _iter_short_names():
    alphabet = "abcdefghijklmnopqrstuvwxyz"
    for length in itertools.count(1):
        for combo in itertools.product(alphabet, repeat=length):
            yield "".join(combo)


class _ShortNames:
    """Генератор коротких имён (a, b, ..., z, aa, ...), не пересекающихся с
    reserved и уже выданными."""

    def __init__(self):
        self._iterator = _iter_short_names()
        self._used = set(RESERVED)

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


def _collect_global_decls(tokens) -> set[str]:
    """Имена, которые файл объявляет глобально: `function name(...)` и
    `name = ...` (без `local`, и не поле вида `t.name = ...`). Защищённые
    (reserved) имена не включаются.

    Обходит токены напрямую, а не регулярками по "склеенному" тексту:
    между соседними токенами (например `function` и именем сразу после
    него) исходные пробелы никуда не сохраняются — `_emit_tokens` сам
    решает, где нужен пробел, а не хранит его во входных токенах. Строка,
    склеенная из одних только `value` токенов подряд, поэтому превращает
    `function foo(` в `functionfoo(` без единого пробельного символа —
    регулярка с `\\s+` между `function` и именем никогда не совпадала, и
    объявленные через `function name(...)` глобальные функции ни разу не
    попадали в `decls` (сжимались только их локальные параметры/переменные
    внутри, а не само имя функции — из-за этого `hard=True` почти не сжимал
    функции с обычным стилем объявления)."""
    decls = set()
    n = len(tokens)
    for index, (kind, value, _line) in enumerate(tokens):
        if kind != "name":
            continue
        if value in KEYWORDS and value != "function":
            continue
        prev_token = tokens[index - 1] if index > 0 else None
        # `t.name = ...` / `function t.name(...)` — это поле таблицы `t`,
        # а не объявление новой глобальной "name".
        is_field = prev_token is not None and prev_token[0] == "symbol" and prev_token[1] in (".", ":")
        if value == "function":
            is_local = prev_token is not None and prev_token[0] == "name" and prev_token[1] == "local"
            name_token = tokens[index + 1] if index + 1 < n else None
            paren_token = tokens[index + 2] if index + 2 < n else None
            if (
                not is_local
                and name_token is not None
                and name_token[0] == "name"
                and paren_token is not None
                and paren_token[0] == "symbol"
                and paren_token[1] == "("
            ):
                name = name_token[1]
                if name not in RESERVED:
                    decls.add(name)
            continue
        if is_field:
            continue
        next_token = tokens[index + 1] if index + 1 < n else None
        if next_token is not None and next_token[0] == "symbol" and next_token[1] == "=":
            if value not in RESERVED:
                decls.add(value)
    return decls


class _HardEmitter:
    """Применяет переименования при обходе токенов. `transform` совместим с
    `_emit_tokens`. Области видимости отслеживаются по блокам Lua (функции,
    циклы for/while, ветки if, блоки do, repeat)."""

    def __init__(self, tokens, globals_map, no_rename, names):
        self.tokens = tokens
        self.globals_map = globals_map
        self.no_rename = no_rename
        self.names = names
        self.scopes = [{}]
        self.block_kinds = []
        self.field_renames = {}
        self.pending_field = {}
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

    def _next_short(self, name):
        if name in self.no_rename:
            return name
        return self.names.next()

    def _declare(self, name) -> str:
        short = self._next_short(name)
        self.scopes[-1][name] = short
        return short

    def _schedule_field(self, receiver_orig, field_index):
        field_name = self.tokens[field_index][1]
        key = (receiver_orig, field_name)
        if key not in self.field_renames:
            self.field_renames[key] = self.names.next()
        self.pending_field[field_index] = self.field_renames[key]

    def transform(self, index, kind, value, line):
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
            if index in self.pending_field:
                return self.pending_field.pop(index)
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
            short = self._next_short(value)
            self.pending_params[value] = short
            return short
        if self.for_vars is not None:
            short = self._next_short(value)
            self.for_vars[value] = short
            return short
        if self.constructor and self.constructor[-1]:
            # Имя в начале поля таблицы — ключ только если за ним сразу идёт
            # `=` (`{key = value}`). Иначе это начало выражения-ЗНАЧЕНИЯ
            # (`{x + y}`, `{f(x)}`, `{x.y}`), и его нужно переименовывать как
            # обычную ссылку: пропущенное переименование оставляло старое имя,
            # по которому после переименования остальных вхождений оставался
            # лишь неопределённый глобал. Голый `{x}` защищён отдельно
            # (`_shorthand_keys` → `no_rename`).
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
            gshort = self.globals_map.get(value)
            if gshort is not None:
                short = gshort
                nxt = self.tokens[index + 1] if index + 1 < len(self.tokens) else None
                if nxt and nxt[0] == "symbol" and nxt[1] in (".", ":"):
                    nxt2 = self.tokens[index + 2] if index + 2 < len(self.tokens) else None
                    if nxt2 and nxt2[0] == "name":
                        self._schedule_field(value, index + 2)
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


def minify_lua(text: str, *, hard: bool = False, line_breakers: bool = True) -> str:
    """Сжимает Lua-код. `hard` включает переименование идентификаторов,
    `line_breakers=False` — склейку в одну строку."""
    tokens = _significant_tokens(text)
    if not hard:
        return _emit_tokens(tokens, line_breakers, lambda index, kind, value, line: None)

    names = _ShortNames()
    no_rename = _shorthand_keys(tokens)
    globals_map = {}
    for name in _collect_global_decls(tokens):
        if name not in no_rename:
            globals_map[name] = names.next()
    emitter = _HardEmitter(tokens, globals_map, no_rename, names)
    return _emit_tokens(tokens, line_breakers, emitter.transform)
