from collections.abc import Callable

from engine.lua_runtime import LuaError, LuaRuntime
from engine.map_terrain import MapTerrain, WORLD_SIZE
from engine.stormworks_api import SCREEN_HEIGHT, SCREEN_WIDTH, ChannelBank, InputAPI, MapAPI, OutputAPI, PropertyAPI, ScreenAPI


class Simulator:
    """Симулятор Stormworks-микроконтроллера: input/output каналы, property,
    экран и цикл onTick()/onDraw() — поверх реального Lua-рантайма (lupa).
    """

    def __init__(
        self,
        on_print: Callable[[str], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        screen_width: int = SCREEN_WIDTH,
        screen_height: int = SCREEN_HEIGHT,
    ):
        self._on_error = on_error or (lambda text: None)

        self.input_bank = ChannelBank()
        self.output_bank = ChannelBank()
        self.properties: dict[str, object] = {}
        self.map_terrain = MapTerrain(WORLD_SIZE, WORLD_SIZE)
        self.screen = ScreenAPI(screen_width, screen_height, map_terrain=self.map_terrain)
        self.map = MapAPI()

        self._runtime = LuaRuntime(on_print=on_print)
        self._loaded = False
        self.tick_count = 0

    def load(self, source: str) -> bool:
        """Компилирует и выполняет скрипт (объявляет функции/глобальные переменные).

        Возвращает False при ошибке компиляции/выполнения верхнего уровня.
        """
        self.tick_count = 0
        self._loaded = False
        # Новый запуск — карточки выходов показывают только записанные каналы.
        self.input_bank.written_numbers.clear()
        self.input_bank.written_bools.clear()
        self.output_bank.written_numbers.clear()
        self.output_bank.written_bools.clear()

        g = self._runtime.globals()
        g["input"] = InputAPI(self.input_bank)
        g["output"] = OutputAPI(self.output_bank)
        g["property"] = PropertyAPI(self.properties)
        g["screen"] = self.screen
        g["map"] = self.map

        try:
            self._runtime.execute(source)
        except LuaError as error:
            self._on_error(str(error))
            return False

        self._loaded = True
        return True

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def tick(self) -> None:
        """Один тик симуляции: вызывает onTick(), затем onDraw() (если объявлены)."""
        if not self._loaded:
            return

        self.screen.clear_commands()
        try:
            self._runtime.call_if_exists("onTick")
            self._runtime.call_if_exists("onDraw")
        except LuaError as error:
            self._loaded = False
            self._on_error(str(error))
            return

        self.tick_count += 1
