"""Данные для окна «Справка → API» (src/ui/dialogs/api_help_dialog.py).

Раньше это был отдельный `API_help.json` в корне проекта — неудобно, потому что
JSON нельзя грамотно сгруппировать по структуре проекта (он был вообще не в
`src/`) и в нём нельзя было развести русский/английский текст по обычным
файлам локализации. Теперь структура (заголовки, аргументы, иконки, цвета,
группировка методов) живёт здесь как обычные Python-данные рядом с остальным
Lua/Stormworks API (`lua_completion.py`, `lua_syntax_highlighter.py`), а сам
текст описаний/возвращаемых значений — в `locales/*.json` под ключами
`api_help.entries.<key>.description` / `.returns` (`<key>` — "screen" для таблицы
целиком или "screen.drawText" для отдельного метода), подставляется через `t()`
в момент отрисовки — так справка сама переключается вместе с языком интерфейса.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Цвета заголовков строк справки (см. ApiHelpDialog._color_for): зелёный — таблица
# с методами, голубой — одиночная функция, жёлтый — точка входа (onTick/onDraw/
# httpReply), оранжевый — цвет аргументов у всех строк.
API_HELP_COLORS: dict[str, str] = {
    "with_methods": "#44B511",
    "without_methods": "#40CCEF",
    "args": "#E87704",
    "entry_point": "#F0CD20",
}


@dataclass(frozen=True)
class ApiHelpMethod:
    """Один метод таблицы (например ".byte" у string) — заголовок и сигнатура
    аргументов жёстко заданы (это имя функции Lua, не текст на естественном
    языке), а описание/returns тянутся из локали по `i18n_key`.
    """

    title: str
    args: str
    i18n_key: str


@dataclass(frozen=True)
class ApiHelpRow:
    """Одна строка верхнего уровня справки — функция (`onTick`) или таблица с
    методами (`screen`). `icon` — имя файла в `src/icons`."""

    title: str
    args: str
    icon: str
    i18n_key: str
    entry_point: bool = False
    methods: tuple[ApiHelpMethod, ...] = field(default_factory=tuple)


API_HELP_ROWS: tuple[ApiHelpRow, ...] = (
    ApiHelpRow(
        title="pause",
        args="()",
        icon="DEV_icon.svg",
        i18n_key="pause",
    ),
    ApiHelpRow(
        title="print",
        args="(text)",
        icon="DEV_icon.svg",
        i18n_key="print",
    ),
    ApiHelpRow(
        title="include",
        args="(libraryName)",
        icon="DEV_icon.svg",
        i18n_key="include",
    ),
    ApiHelpRow(
        title="ipairs",
        args="(table)",
        icon="LuaAPI_icon.svg",
        i18n_key="ipairs",
    ),
    ApiHelpRow(
        title="pairs",
        args="(table)",
        icon="LuaAPI_icon.svg",
        i18n_key="pairs",
    ),
    ApiHelpRow(
        title="next",
        args="(table [, index])",
        icon="LuaAPI_icon.svg",
        i18n_key="next",
    ),
    ApiHelpRow(
        title="tonumber",
        args="(str [, base])",
        icon="LuaAPI_icon.svg",
        i18n_key="tonumber",
    ),
    ApiHelpRow(
        title="tostring",
        args="(int)",
        icon="LuaAPI_icon.svg",
        i18n_key="tostring",
    ),
    ApiHelpRow(
        title="string",
        args="",
        icon="LuaAPI_icon.svg",
        i18n_key="string",
        methods=(
            ApiHelpMethod(title=".byte", args="(s [, i [, j]])", i18n_key="string.byte"),
            ApiHelpMethod(title=".char", args="(...)", i18n_key="string.char"),
            ApiHelpMethod(title=".dump", args="(function [, strip])", i18n_key="string.dump"),
            ApiHelpMethod(title=".find", args="(s, pattern [, init [, plain]])", i18n_key="string.find"),
            ApiHelpMethod(title=".format", args="(formatstring, ...)", i18n_key="string.format"),
            ApiHelpMethod(title=".gmatch", args="(s, pattern)", i18n_key="string.gmatch"),
            ApiHelpMethod(title=".gsub", args="(s, pattern, repl [, n])", i18n_key="string.gsub"),
            ApiHelpMethod(title=".len", args="(s)", i18n_key="string.len"),
            ApiHelpMethod(title=".lower", args="(s)", i18n_key="string.lower"),
            ApiHelpMethod(title=".match", args="(s, pattern [, init])", i18n_key="string.match"),
            ApiHelpMethod(title=".pack", args="(fmt, v1, v2, ...)", i18n_key="string.pack"),
            ApiHelpMethod(title=".packsize", args="(fmt)", i18n_key="string.packsize"),
            ApiHelpMethod(title=".rep", args="(s, n [, sep])", i18n_key="string.rep"),
            ApiHelpMethod(title=".reverse", args="(s)", i18n_key="string.reverse"),
            ApiHelpMethod(title=".sub", args="(s, i [, j])", i18n_key="string.sub"),
            ApiHelpMethod(title=".unpack", args="(fmt, s [, pos])", i18n_key="string.unpack"),
            ApiHelpMethod(title=".upper", args="(s)", i18n_key="string.upper"),
        ),
    ),
    ApiHelpRow(
        title="table",
        args="",
        icon="LuaAPI_icon.svg",
        i18n_key="table",
        methods=(
            ApiHelpMethod(title=".concat", args="(list [, sep [, i [, j]]])", i18n_key="table.concat"),
            ApiHelpMethod(title=".insert", args="(list [, pos], value)", i18n_key="table.insert"),
            ApiHelpMethod(title=".move", args="(a1, f, e, t [, a2])", i18n_key="table.move"),
            ApiHelpMethod(title=".pack", args="(...)", i18n_key="table.pack"),
            ApiHelpMethod(title=".remove", args="(list [, pos])", i18n_key="table.remove"),
            ApiHelpMethod(title=".sort", args="(list [, comp])", i18n_key="table.sort"),
            ApiHelpMethod(title=".unpack", args="(list [, i [, j]])", i18n_key="table.unpack"),
        ),
    ),
    ApiHelpRow(
        title="async",
        args="",
        icon="StormworksAPI_icon.svg",
        i18n_key="async",
        methods=(
            ApiHelpMethod(title=".httpGet", args="(port, url)", i18n_key="async.httpGet"),
        ),
    ),
    ApiHelpRow(
        title="httpReply",
        args="(port, url, response_body)",
        icon="StormworksAPI_icon.svg",
        i18n_key="httpReply",
        entry_point=True,
    ),
    ApiHelpRow(
        title="input",
        args="",
        icon="StormworksAPI_icon.svg",
        i18n_key="input",
        methods=(
            ApiHelpMethod(title=".getBool", args="(index)", i18n_key="input.getBool"),
            ApiHelpMethod(title=".getNumber", args="(index)", i18n_key="input.getNumber"),
        ),
    ),
    ApiHelpRow(
        title="map",
        args="",
        icon="StormworksAPI_icon.svg",
        i18n_key="map",
        methods=(
            ApiHelpMethod(title=".mapToScreen", args="(mapX, mapY, zoom, screenW, screenH, worldX, worldY)", i18n_key="map.mapToScreen"),
            ApiHelpMethod(title=".screenToMap", args="(mapX, mapY, zoom, screenW, screenH, pixelX, pixelY)", i18n_key="map.screenToMap"),
        ),
    ),
    ApiHelpRow(
        title="onDraw",
        args="()",
        icon="StormworksAPI_icon.svg",
        i18n_key="onDraw",
        entry_point=True,
    ),
    ApiHelpRow(
        title="onTick",
        args="()",
        icon="StormworksAPI_icon.svg",
        i18n_key="onTick",
        entry_point=True,
    ),
    ApiHelpRow(
        title="output",
        args="",
        icon="StormworksAPI_icon.svg",
        i18n_key="output",
        methods=(
            ApiHelpMethod(title=".setBool", args="(index, value)", i18n_key="output.setBool"),
            ApiHelpMethod(title=".setNumber", args="(index, value)", i18n_key="output.setNumber"),
        ),
    ),
    ApiHelpRow(
        title="property",
        args="",
        icon="StormworksAPI_icon.svg",
        i18n_key="property",
        methods=(
            ApiHelpMethod(title=".getBool", args="(label)", i18n_key="property.getBool"),
            ApiHelpMethod(title=".getNumber", args="(label)", i18n_key="property.getNumber"),
            ApiHelpMethod(title=".getText", args="(label)", i18n_key="property.getText"),
        ),
    ),
    ApiHelpRow(
        title="screen",
        args="",
        icon="StormworksAPI_icon.svg",
        i18n_key="screen",
        methods=(
            ApiHelpMethod(title=".drawCircle", args="(x, y, radius)", i18n_key="screen.drawCircle"),
            ApiHelpMethod(title=".drawCircleF", args="(x, y, radius)", i18n_key="screen.drawCircleF"),
            ApiHelpMethod(title=".drawClear", args="()", i18n_key="screen.drawClear"),
            ApiHelpMethod(title=".drawLine", args="(x1, y1, x2, y2)", i18n_key="screen.drawLine"),
            ApiHelpMethod(title=".drawMap", args="(x, y, zoom)", i18n_key="screen.drawMap"),
            ApiHelpMethod(title=".drawRect", args="(x, y, width, height)", i18n_key="screen.drawRect"),
            ApiHelpMethod(title=".drawRectF", args="(x, y, width, height)", i18n_key="screen.drawRectF"),
            ApiHelpMethod(title=".drawText", args="(x, y, text)", i18n_key="screen.drawText"),
            ApiHelpMethod(title=".drawTextBox", args="(x, y, width, height, text [, h_align, v_align])", i18n_key="screen.drawTextBox"),
            ApiHelpMethod(title=".drawTriangle", args="(x1, y1, x2, y2, x3, y3)", i18n_key="screen.drawTriangle"),
            ApiHelpMethod(title=".drawTriangleF", args="(x1, y1, x2, y2, x3, y3)", i18n_key="screen.drawTriangleF"),
            ApiHelpMethod(title=".getHeight", args="()", i18n_key="screen.getHeight"),
            ApiHelpMethod(title=".getWidth", args="()", i18n_key="screen.getWidth"),
            ApiHelpMethod(title=".setColor", args="(r, g, b [, a])", i18n_key="screen.setColor"),
            ApiHelpMethod(title=".setMapColorGrass", args="(r, g, b [, a])", i18n_key="screen.setMapColorGrass"),
            ApiHelpMethod(title=".setMapColorGravel", args="(r, g, b [, a])", i18n_key="screen.setMapColorGravel"),
            ApiHelpMethod(title=".setMapColorLand", args="(r, g, b [, a])", i18n_key="screen.setMapColorLand"),
            ApiHelpMethod(title=".setMapColorOcean", args="(r, g, b [, a])", i18n_key="screen.setMapColorOcean"),
            ApiHelpMethod(title=".setMapColorRock", args="(r, g, b [, a])", i18n_key="screen.setMapColorRock"),
            ApiHelpMethod(title=".setMapColorSand", args="(r, g, b [, a])", i18n_key="screen.setMapColorSand"),
            ApiHelpMethod(title=".setMapColorShallows", args="(r, g, b [, a])", i18n_key="screen.setMapColorShallows"),
            ApiHelpMethod(title=".setMapColorSnow", args="(r, g, b [, a])", i18n_key="screen.setMapColorSnow"),
        ),
    ),
)

