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
* `hard=True` дополнительно выносит в короткие локальные алиасы библиотечные
  глобали и их часто вызываемые члены: `local a,b,c=input,output,output.setNumber`
  в начале чанка — так `output.setNumber(1, x)` превращается в `c(1,x)`.
  Само имя `output.setNumber` при этом не переименовывается (API Stormworks
  остаётся рабочим), а алиасы добавляются, только если реально экономят байты.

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


def _iter_short_names():
    alphabet = "abcdefghijklmnopqrstuvwxyz"
    for length in itertools.count(1):
        for combo in itertools.product(alphabet, repeat=length):
            yield "".join(combo)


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


def _member_call_counts(tokens) -> dict[tuple[str, str], int]:
    """Сколько раз встречается вызов вида `receiver.field(...)` для
    библиотечных глобалей: ключ — (объект, поле), значение — количество.
    Считаются только СРАЗУ вызываемые поля: `local f = math.floor` — это
    ссылка на функцию, а не вызов, и такие места алиас не трогает."""
    counts: dict[tuple[str, str], int] = {}
    total = len(tokens)
    for index in range(total - 3):
        kind, value, _line = tokens[index]
        if kind != "name" or value not in ALIASABLE_GLOBALS:
            continue
        prev = tokens[index - 1] if index else None
        if prev is not None and prev[0] == "symbol" and prev[1] in (".", ":"):
            continue
        dot = tokens[index + 1]
        field = tokens[index + 2]
        call = tokens[index + 3]
        if dot[0] != "symbol" or dot[1] != "." or field[0] != "name":
            continue
        if call[0] != "symbol" or call[1] != "(":
            continue
        key = (value, field[1])
        counts[key] = counts.get(key, 0) + 1
    return counts


def _plan_aliases(tokens, names, no_rename, declared):
    """Подбирает алиасы, которые реально экономят байты:

    * библиотечные глобали — `local a=math`;
    * их часто вызываемые члены — `local b=output.setNumber`, после чего
      `output.setNumber(1, x)` печатается как `b(1,x)`.

    Возвращает `(global_alias, member_alias)`: имя -> алиас и
    (объект, поле) -> алиас. Объявление алиаса стоит длину выражения плюс
    `local `, `=` и разделитель, поэтому фильтр — строгая окупаемость.
    """
    blocked = set(no_rename) | set(declared) | _assigned_names(tokens)
    member_calls = _member_call_counts(tokens)
    member_alias: dict[tuple[str, str], str] = {}
    for (receiver, field), count in sorted(member_calls.items()):
        if receiver in blocked:
            continue
        expr = f"{receiver}.{field}"
        # Предварительная оценка по одному символу (имена идут a,b,c,...):
        # нерабочие варианты не должны тратить дефицитные короткие имена.
        if count * (len(expr) - 1) <= len(expr) + 8:
            continue
        short = names.next()
        if count * (len(expr) - len(short)) > len(expr) + len(short) + 7:
            member_alias[(receiver, field)] = short

    counts = _reference_counts(tokens)
    # Обращения, которые станут алиасом члена, приёмник больше не упоминают —
    # иначе выгода от алиаса самого объекта (`local a=output`) завышается.
    for (receiver, _field), count in member_calls.items():
        if (receiver, _field) in member_alias and receiver in counts:
            counts[receiver] -= count
    global_alias: dict[str, str] = {}
    for name in sorted(counts, key=lambda item: (-counts[item] * len(item), item)):
        if name not in ALIASABLE_GLOBALS or name in blocked or counts[name] <= 0:
            continue
        if counts[name] * (len(name) - 1) <= len(name) + 8:
            continue
        short = names.next()
        if counts[name] * (len(name) - len(short)) > len(name) + len(short) + 7:
            global_alias[name] = short
    return global_alias, member_alias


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

    def __init__(self, tokens, globals_map, no_rename, names, alias_map=None, member_alias=None):
        self.tokens = tokens
        self.globals_map = globals_map
        self.no_rename = no_rename
        self.names = names
        # Алиасы библиотечных глобалей (`math` -> `a`) и их членов
        # (`output.setNumber` -> `b`). В отличие от `globals_map`, поля
        # алиасированных имён НЕ переименовываются — это чужой API.
        self.alias_map = alias_map or {}
        self.member_alias = member_alias or {}
        # Индексы токенов, которые при выводе выбрасываются: `.` и имя поля
        # в уже заменённом на алиас вызове `recv.field(`.
        self.drop: set[int] = set()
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

    def _member_alias_at(self, index, receiver):
        """Короткий алиас для вызова `receiver.field(...)`:
        `output.setNumber(1, x)` -> `b(1,x)`. Возвращает имя алиаса и помечает
        токены `.` и `field` на удаление; None — если этот вызов не алиасится
        (не вызов, другое поле, приёмник затенён локальной переменной)."""
        if not self.member_alias or index + 3 >= len(self.tokens):
            return None
        dot = self.tokens[index + 1]
        field = self.tokens[index + 2]
        call = self.tokens[index + 3]
        if dot[0] != "symbol" or dot[1] != "." or field[0] != "name":
            return None
        if call[0] != "symbol" or call[1] != "(":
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
            member_short = self._member_alias_at(index, value)
            if member_short is not None:
                return member_short
            gshort = self.globals_map.get(value)
            if gshort is not None:
                short = gshort
                nxt = self.tokens[index + 1] if index + 1 < len(self.tokens) else None
                if nxt and nxt[0] == "symbol" and nxt[1] in (".", ":"):
                    nxt2 = self.tokens[index + 2] if index + 2 < len(self.tokens) else None
                    if nxt2 and nxt2[0] == "name":
                        self._schedule_field(value, index + 2)
            else:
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


def minify_lua(text: str, *, hard: bool = False, line_breakers: bool = True) -> str:
    """Сжимает Lua-код. `hard` включает переименование идентификаторов,
    `line_breakers=False` — склейку в одну строку."""
    tokens = _significant_tokens(text)
    if not hard:
        return _emit_tokens(tokens, line_breakers, lambda index, kind, value, line: None)

    plain = _minify_hard(tokens, line_breakers, use_aliases=False)
    aliased = _minify_hard(tokens, line_breakers, use_aliases=True)
    # Окупаемость алиасов считается по токенам, а затенённые в файле имена
    # могут съесть часть экономии — если с алиасами текст всё же длиннее,
    # отдаём вариант без них (минификатор не должен увеличивать файл).
    return aliased if len(aliased) < len(plain) else plain


def _minify_hard(tokens, line_breakers, *, use_aliases: bool) -> str:
    """Один проход hard-режима: переименование + (опционально) алиасы."""
    source_names = {value for kind, value, _line in tokens if kind == "name"}
    names = _ShortNames(source_names)
    no_rename = _shorthand_keys(tokens)
    declared = {name for name in _collect_global_decls(tokens) if name not in no_rename}
    globals_map = {name: names.next() for name in sorted(declared)}
    alias_map: dict[str, str] = {}
    member_alias: dict[tuple[str, str], str] = {}
    if use_aliases:
        alias_map, member_alias = _plan_aliases(tokens, names, no_rename, declared)
    emitter = _HardEmitter(tokens, globals_map, no_rename, names, alias_map, member_alias)
    body = _emit_tokens(tokens, line_breakers, emitter.transform)
    return _alias_preamble(alias_map, member_alias) + body
