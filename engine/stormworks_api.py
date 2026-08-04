CHANNEL_COUNT = 32
SCREEN_WIDTH = 96
SCREEN_HEIGHT = 96

# Параметры карты из официальной справки Stormworks: screen.drawMap(x, y, zoom),
# zoom от 0.1 (100 м по ширине экрана) до 50 (50 км).
MAP_ZOOM_MIN = 0.1
MAP_ZOOM_MAX = 50.0
MAP_WORLD_SCALE = 1000.0  # zoom 1.0 показывает 1 км по ширине экрана

# Имена цветов карты, переопределяемых screen.setMapColor*.
MAP_COLOR_NAMES = ("ocean", "shallows", "land", "grass", "sand", "snow", "rock", "gravel")


class ChannelBank:
    """Хранилище булевых и числовых каналов (1..32, как в Stormworks).

    `written_numbers`/`written_bools` — каналы, в которые реально записывали
    в текущем запуске (`set_number`/`set_bool`). Нужны для отображения
    выходов: карточка канала появляется, только когда его записали.
    """

    def __init__(self, size: int = CHANNEL_COUNT):
        self.size = size
        self.bools: list[bool] = [False] * size
        self.numbers: list[float] = [0.0] * size
        self.written_numbers: set[int] = set()
        self.written_bools: set[int] = set()

    def get_bool(self, channel: int) -> bool:
        index = int(channel) - 1
        return self.bools[index] if 0 <= index < self.size else False

    def set_bool(self, channel: int, value: object) -> None:
        index = int(channel) - 1
        if 0 <= index < self.size:
            self.bools[index] = bool(value)
            self.written_bools.add(index)

    def get_number(self, channel: int) -> float:
        index = int(channel) - 1
        return self.numbers[index] if 0 <= index < self.size else 0.0

    def set_number(self, channel: int, value: object) -> None:
        index = int(channel) - 1
        if 0 <= index < self.size:
            self.numbers[index] = float(value)
            self.written_numbers.add(index)


class InputAPI:
    """Lua-таблица `input` — только чтение, как в реальном Stormworks API."""

    def __init__(self, bank: ChannelBank):
        self._bank = bank

    def getBool(self, channel: int) -> bool:
        return self._bank.get_bool(channel)

    def getNumber(self, channel: int) -> float:
        return self._bank.get_number(channel)


class OutputAPI:
    """Lua-таблица `output` — только запись, как в реальном Stormworks API."""

    def __init__(self, bank: ChannelBank):
        self._bank = bank

    def setBool(self, channel: int, value: object) -> None:
        self._bank.set_bool(channel, value)

    def setNumber(self, channel: int, value: object) -> None:
        self._bank.set_number(channel, value)


class PropertyAPI:
    """Lua-таблица `property` — пользовательские свойства микроконтроллера."""

    def __init__(self, properties: dict[str, object]):
        self._properties = properties

    def getBool(self, name: str) -> bool:
        return bool(self._properties.get(name, False))

    def getNumber(self, name: str) -> float:
        try:
            return float(self._properties.get(name, 0))
        except (TypeError, ValueError):
            return 0.0

    def getText(self, name: str) -> str:
        return str(self._properties.get(name, ""))


class MapAPI:
    """Lua-таблица `map` — конвертация мировых координат в пиксели экрана и обратно.

    Формулы повторяют то, как реальный Stormworks рисует карту: по ширине экрана
    помещается `zoom * 1000` метров, карта центрирована на (mapX, mapY);
    пиксельная ось Y направлена вниз, мировая — вверх (поэтому минус в `pixelY`).
    """

    def mapToScreen(self, mapX, mapY, zoom, screenW, screenH, worldX, worldY):
        """pixelX, pixelY = map.mapToScreen(...) — мировая координата в пиксель."""
        scale = MAP_WORLD_SCALE * zoom
        pixelX = screenW / 2 + (worldX - mapX) * screenW / scale
        pixelY = screenH / 2 - (worldY - mapY) * screenH / scale
        return pixelX, pixelY

    def screenToMap(self, mapX, mapY, zoom, screenW, screenH, pixelX, pixelY):
        """worldX, worldY = map.screenToMap(...) — пиксель в мировую координату."""
        scale = MAP_WORLD_SCALE * zoom
        worldX = mapX + (pixelX - screenW / 2) * scale / screenW
        worldY = mapY - (pixelY - screenH / 2) * scale / screenH
        return worldX, worldY


class ScreenAPI:
    """Lua-таблица `screen`. Команды рисования копят за тик и рендерятся в MonitorDock."""

    def __init__(self, width: int = SCREEN_WIDTH, height: int = SCREEN_HEIGHT, map_terrain=None):
        self.width = width
        self.height = height
        self.commands: list[tuple] = []
        self._color = (255, 255, 255, 255)
        self._map_terrain = map_terrain
        self._map_colors: dict[str, tuple[int, int, int, int]] = {}

    def clear_commands(self) -> None:
        self.commands = []

    def getWidth(self) -> int:
        return self.width

    def getHeight(self) -> int:
        return self.height

    def setColor(self, r: float, g: float, b: float, a: float = 255) -> None:
        self._color = (int(r), int(g), int(b), int(a))

    def drawClear(self) -> None:
        self.commands.append(("clear", self._color))

    def drawText(self, x: float, y: float, text: str) -> None:
        self.commands.append(("text", float(x), float(y), str(text), self._color))

    def drawLine(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self.commands.append(("line", float(x1), float(y1), float(x2), float(y2), self._color))

    def drawRect(self, x: float, y: float, width: float, height: float) -> None:
        self.commands.append(("rect", float(x), float(y), float(width), float(height), self._color, False))

    def drawRectF(self, x: float, y: float, width: float, height: float) -> None:
        self.commands.append(("rect", float(x), float(y), float(width), float(height), self._color, True))

    def drawCircle(self, x: float, y: float, radius: float) -> None:
        self.commands.append(("circle", float(x), float(y), float(radius), self._color, False))

    def drawCircleF(self, x: float, y: float, radius: float) -> None:
        self.commands.append(("circle", float(x), float(y), float(radius), self._color, True))

    def drawTriangle(self, x1: float, y1: float, x2: float, y2: float, x3: float, y3: float) -> None:
        self.commands.append(("triangle", float(x1), float(y1), float(x2), float(y2), float(x3), float(y3), self._color, False))

    def drawTriangleF(self, x1: float, y1: float, x2: float, y2: float, x3: float, y3: float) -> None:
        self.commands.append(("triangle", float(x1), float(y1), float(x2), float(y2), float(x3), float(y3), self._color, True))

    def drawMap(self, mapX: float, mapY: float, zoom: float) -> None:
        """Рисует мировую карту, центрированную на (mapX, mapY), с zoom (0.1..50)."""
        self.commands.append(("map", float(mapX), float(mapY), float(zoom), dict(self._map_colors), self._map_terrain))

    def setMapColorOcean(self, r: float, g: float, b: float, a: float = 255) -> None:
        self._set_map_color("ocean", r, g, b, a)

    def setMapColorShallows(self, r: float, g: float, b: float, a: float = 255) -> None:
        self._set_map_color("shallows", r, g, b, a)

    def setMapColorLand(self, r: float, g: float, b: float, a: float = 255) -> None:
        self._set_map_color("land", r, g, b, a)

    def setMapColorGrass(self, r: float, g: float, b: float, a: float = 255) -> None:
        self._set_map_color("grass", r, g, b, a)

    def setMapColorSand(self, r: float, g: float, b: float, a: float = 255) -> None:
        self._set_map_color("sand", r, g, b, a)

    def setMapColorSnow(self, r: float, g: float, b: float, a: float = 255) -> None:
        self._set_map_color("snow", r, g, b, a)

    def setMapColorRock(self, r: float, g: float, b: float, a: float = 255) -> None:
        self._set_map_color("rock", r, g, b, a)

    def setMapColorGravel(self, r: float, g: float, b: float, a: float = 255) -> None:
        self._set_map_color("gravel", r, g, b, a)

    def _set_map_color(self, name: str, r: float, g: float, b: float, a: float = 255) -> None:
        if name in MAP_COLOR_NAMES:
            self._map_colors[name] = (int(r), int(g), int(b), int(a))
