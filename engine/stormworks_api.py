CHANNEL_COUNT = 32
SCREEN_WIDTH = 96
SCREEN_HEIGHT = 96


class ChannelBank:
    """Хранилище булевых и числовых каналов (1..32, как в Stormworks)."""

    def __init__(self, size: int = CHANNEL_COUNT):
        self.size = size
        self.bools: list[bool] = [False] * size
        self.numbers: list[float] = [0.0] * size

    def get_bool(self, channel: int) -> bool:
        index = int(channel) - 1
        return self.bools[index] if 0 <= index < self.size else False

    def set_bool(self, channel: int, value: object) -> None:
        index = int(channel) - 1
        if 0 <= index < self.size:
            self.bools[index] = bool(value)

    def get_number(self, channel: int) -> float:
        index = int(channel) - 1
        return self.numbers[index] if 0 <= index < self.size else 0.0

    def set_number(self, channel: int, value: object) -> None:
        index = int(channel) - 1
        if 0 <= index < self.size:
            self.numbers[index] = float(value)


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


class ScreenAPI:
    """Lua-таблица `screen`. Команды рисования копят за тик и рендерятся в MonitorDock."""

    def __init__(self, width: int = SCREEN_WIDTH, height: int = SCREEN_HEIGHT):
        self.width = width
        self.height = height
        self.commands: list[tuple] = []
        self._color = (255, 255, 255, 255)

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
