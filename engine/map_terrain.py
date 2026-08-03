"""Рельеф карты Stormworks.

Основной режим — растровая карта из `assets/terrain/*.stwterrain`, построенная
из игровых mesh-файлов (см. `tools/build_terrain_data.py`): регулярная сетка
высот (метры) и настоящие цвета вершин. Координаты — мировые метры игры.

Если данные отсутствуют, используется процедурный детерминированный террейн
(запасной вариант): значение рельефа считается «на лету» по мировым
координатам, кэш по узлам сетки, билинейная интерполяция.
"""

import math
import os
import struct
from array import array

# ---------------------------------------------------------------------------
# Процедурный террейн (запасной вариант)
# ---------------------------------------------------------------------------

_SEED = 1337


def _hash(ix: int, iy: int, seed: int) -> float:
    h = (ix * 374761393 + iy * 668265263 + seed * 2246822519) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    h ^= h >> 16
    return h / 0xFFFFFFFF


def _smooth(t: float) -> float:
    return t * t * (3 - 2 * t)


def _value_noise(x: float, y: float, seed: int) -> float:
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    sx, sy = _smooth(fx), _smooth(fy)
    a = _hash(ix, iy, seed)
    b = _hash(ix + 1, iy, seed)
    c = _hash(ix, iy + 1, seed)
    d = _hash(ix + 1, iy + 1, seed)
    return a + (b - a) * sx + (c - a) * sy + (a - b - c + d) * sx * sy


# Размер мира (метров по каждой стороне) для процедурного террейна —
# соответствует zoom=50, который по официальной справке показывает 50 км.
WORLD_SIZE = 50_000.0

# Цвета карты по значению рельефа (стилистика карты Stormworks).
TERRAIN_COLORS: tuple[tuple[int, int, int], ...] = (
    (28, 52, 74),     # глубокая вода
    (42, 74, 96),     # вода
    (76, 116, 128),   # отмель
    (148, 140, 104),  # песок
    (92, 110, 72),    # земля
    (74, 92, 60),     # лес
    (112, 112, 98),   # горы
)

TERRAIN_BANDS: tuple[tuple[float, int], ...] = (
    (0.45, 0),
    (0.52, 1),
    (0.56, 2),
    (0.58, 3),
    (0.78, 4),
    (0.92, 5),
)

# Имя цвета карты Stormworks (screen.setMapColor*) для каждой зоны рельефа.
ZONE_COLOR_NAMES: tuple[str, ...] = (
    "ocean",     # глубокая вода
    "ocean",     # вода
    "shallows",  # отмель
    "sand",      # песок
    "land",      # земля
    "grass",     # лес
    "rock",      # горы
)


def terrain_zone(value: float) -> int:
    """Индекс зоны рельефа для значения рельефа (0..6)."""
    for threshold, index in TERRAIN_BANDS:
        if value < threshold:
            return index
    return len(TERRAIN_COLORS) - 1


def terrain_color(value: float, overrides: dict | None = None) -> tuple[int, int, int]:
    """Цвет пикселя карты для значения рельефа.

    `overrides` — словарь {имя цвета Stormworks: (r, g, b, a)}, заданный
    скриптом через `screen.setMapColor*`; переопределяет цвет зоны.
    """
    return _zone_color(terrain_zone(value), overrides)


def _zone_color(index: int, overrides: dict | None) -> tuple[int, int, int]:
    name = ZONE_COLOR_NAMES[index]
    if overrides and name in overrides:
        return overrides[name][:3]
    return TERRAIN_COLORS[index]


# ---------------------------------------------------------------------------
# Растровая карта из игровых mesh
# ---------------------------------------------------------------------------

# Данные собираются офлайн из meshes игры (см. tools/build_terrain_data.py).
# По умолчанию — основная карта (mainland); через STORMWORKS_MAP=arid можно
# включить пустынную карту (arid.stwterrain).
_TERRAIN_DATA_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "assets", "terrain",
    "arid.stwterrain" if os.environ.get("STORMWORKS_MAP") == "arid" else "mainland.stwterrain",
)

_MAGIC = b"STWTER01"
_VERSION = 1

# Пороги зон по высоте (метры) для screen.setMapColor*: игра делит карту на
# зоны по рельефу, и переопределение цвета применяется к зоне целиком.
_ZONE_BANDS: tuple[tuple[float, str], ...] = (
    (-5.0, "ocean"),
    (-1.0, "shallows"),
    (1.5, "sand"),
    (25.0, "land"),
    (110.0, "grass"),
    (math.inf, "rock"),
)


class _TerrainGrid:
    """Растровая карта высот и цветов, собранная из mesh игры."""

    __slots__ = ("nx", "nz", "cell", "origin_x", "origin_z", "hmin", "hmax",
                 "extent_x", "extent_z", "_heights", "_colors")

    def __init__(self, path: str):
        with open(path, "rb") as fh:
            data = fh.read()
        if data[:8] != _MAGIC:
            raise ValueError(f"неверный файл карты: {path}")
        version, nx, nz = struct.unpack_from("<III", data, 8)
        if version != _VERSION:
            raise ValueError(f"неизвестная версия карты {version}: {path}")
        header = struct.unpack_from("<7f", data, 20)
        cell, self.origin_x, self.origin_z, self.hmin, self.hmax = header[:5]
        off = 20 + 5 * 4
        height_bytes = nx * nz * 4
        self.nx, self.nz = nx, nz
        self.cell = cell
        self.extent_x = nx * cell
        self.extent_z = nz * cell
        self._heights = array("f")
        self._heights.frombytes(data[off:off + height_bytes])
        color_bytes = nx * nz * 3
        self._colors = data[off + height_bytes:off + height_bytes + color_bytes]

    def _grid(self, x: float, z: float):
        """Индексы угла ячейки и доля внутри неё; None, если вне карты."""
        gx = (x - self.origin_x) / self.cell
        gz = (z - self.origin_z) / self.cell
        if gx < 0 or gz < 0 or gx >= self.nx - 1 or gz >= self.nz - 1:
            return None
        ix = math.floor(gx)
        iz = math.floor(gz)
        return ix, iz, gx - ix, gz - iz

    def height(self, x: float, z: float) -> float:
        pos = self._grid(x, z)
        if pos is None:
            return self.hmin
        ix, iz, fx, fz = pos
        i00 = iz * self.nx + ix
        i01 = i00 + self.nx
        h = (
            self._heights[i00] * (1 - fx) * (1 - fz)
            + self._heights[i00 + 1] * fx * (1 - fz)
            + self._heights[i01] * (1 - fx) * fz
            + self._heights[i01 + 1] * fx * fz
        )
        return h

    def color(self, x: float, z: float, overrides: dict | None) -> tuple[int, int, int]:
        pos = self._grid(x, z)
        if pos is None:
            base = (self._colors[0], self._colors[1], self._colors[2])
            if overrides and "ocean" in overrides:
                return overrides["ocean"][:3]
            return base
        ix, iz, fx, fz = pos
        i00 = iz * self.nx + ix
        i01 = i00 + self.nx
        # Цвет через билинейную интерполяцию по каналам.
        r = self._blend(i00, i00 + 1, i01, i01 + 1, fx, fz, 0)
        g = self._blend(i00, i00 + 1, i01, i01 + 1, fx, fz, 1)
        b = self._blend(i00, i00 + 1, i01, i01 + 1, fx, fz, 2)
        if not overrides:
            return r, g, b
        name = self._zone(r, g, b, self.height_at_cell(i00, i00 + 1, i01, i01 + 1, fx, fz))
        if name in overrides:
            return overrides[name][:3]
        return r, g, b

    def height_at_cell(self, i00, i01, i02, i03, fx, fz) -> float:
        h = (
            self._heights[i00] * (1 - fx) * (1 - fz)
            + self._heights[i01] * fx * (1 - fz)
            + self._heights[i02] * (1 - fx) * fz
            + self._heights[i03] * fx * fz
        )
        return h

    def _blend(self, i00, i10, i01, i11, fx, fz, channel) -> int:
        colors = self._colors
        c00 = colors[i00 * 3 + channel]
        c10 = colors[i10 * 3 + channel]
        c01 = colors[i01 * 3 + channel]
        c11 = colors[i11 * 3 + channel]
        top = c00 + (c10 - c00) * fx
        bottom = c01 + (c11 - c01) * fx
        return int(top + (bottom - top) * fz + 0.5)

    def _zone(self, r: int, g: int, b: int, h: float) -> str:
        if h >= 150 and r >= 200 and g >= 200 and b >= 200:
            return "snow"
        for threshold, name in _ZONE_BANDS:
            if h < threshold:
                return name
        return "rock"

    def normalized(self, x: float, z: float) -> float:
        span = self.hmax - self.hmin
        if span <= 0:
            return 0.5
        return min(1.0, max(0.0, (self.height(x, z) - self.hmin) / span))


_GRID_CACHE: _TerrainGrid | None = None


def _load_grid() -> _TerrainGrid | None:
    global _GRID_CACHE
    if _GRID_CACHE is None and os.path.exists(_TERRAIN_DATA_PATH):
        try:
            _GRID_CACHE = _TerrainGrid(_TERRAIN_DATA_PATH)
        except (OSError, ValueError):
            _GRID_CACHE = None
    return _GRID_CACHE


class MapTerrain:
    """Рельеф карты размером width×height метров.

    Если собрана растровая карта (`assets/terrain`), используется она;
    иначе — процедурный террейн. `color_at(x, y, overrides)` отдаёт цвет
    карты в точке (реальные цвета вершин mesh с учётом setMapColor*).
    """

    CELL_SIZE = 64.0
    CACHE_LIMIT = 300_000

    def __init__(self, width: float, height: float):
        grid = _load_grid()
        if grid is not None:
            self._grid = grid
            self.width = grid.extent_x
            self.height = grid.extent_z
            self._cell_cache = None
            self._cache_keys = None
        else:
            self._grid = None
            self.width = float(width)
            self.height = float(height)
            self._cell_cache: dict[tuple[int, int], float] = {}
            self._cache_keys: list[tuple[int, int]] = []

    def color_at(self, x: float, y: float, overrides: dict | None = None) -> tuple[int, int, int]:
        """Цвет карты в мировых координатах (x, y) — метры, как у игры."""
        if self._grid is not None:
            return self._grid.color(x, y, overrides)
        return terrain_color(self.sample(x, y), overrides)

    def sample(self, x: float, y: float) -> float:
        """Значение рельефа в точке, нормированное примерно в [0..1].

        Для растровой карты — нормированная высота; за пределами карты вода.
        """
        if self._grid is not None:
            return self._grid.normalized(x, y)
        return self._sample_procedural(x, y)

    def _sample_procedural(self, x: float, y: float) -> float:
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            return 0.0
        gx, gy = x / self.CELL_SIZE, y / self.CELL_SIZE
        ix, iy = math.floor(gx), math.floor(gy)
        fx, fy = gx - ix, gy - iy
        a = self._elevation_cell(ix, iy)
        b = self._elevation_cell(ix + 1, iy)
        c = self._elevation_cell(ix, iy + 1)
        d = self._elevation_cell(ix + 1, iy + 1)
        sx, sy = _smooth(fx), _smooth(fy)
        return a + (b - a) * sx + (c - a) * sy + (a - b - c + d) * sx * sy

    def _elevation_cell(self, ix: int, iy: int) -> float:
        key = (ix, iy)
        cached = self._cell_cache.get(key)
        if cached is not None:
            return cached
        value = self._elevation(ix * self.CELL_SIZE, iy * self.CELL_SIZE)
        if len(self._cell_cache) >= self.CACHE_LIMIT:
            for old_key in self._cache_keys[: self.CACHE_LIMIT // 2]:
                self._cell_cache.pop(old_key, None)
            self._cache_keys = self._cache_keys[self.CACHE_LIMIT // 2:]
        self._cell_cache[key] = value
        self._cache_keys.append(key)
        return value

    def _elevation(self, x: float, y: float) -> float:
        cx, cy = self.width / 2, self.height / 2

        # Основной континент в центре карты.
        dx, dy = x - cx, y - cy
        dist = math.sqrt(dx * dx + dy * dy)
        continent = math.exp(-((dist / (self.width * 0.22)) ** 2))

        # Архипелаг по краям.
        islands = 0.0
        for ox, oy, strength, size in ((0.42, 0.34, 0.6, 2600), (0.28, 0.72, 0.55, 2200), (0.76, 0.62, 0.5, 1900)):
            bx = cx + (ox - 0.5) * self.width
            by = cy + (oy - 0.5) * self.height
            d = math.sqrt((x - bx) ** 2 + (y - by) ** 2)
            islands += math.exp(-((d / size) ** 2)) * strength

        noise = (
            _value_noise(x / 1500.0, y / 1500.0, _SEED) * 0.55
            + _value_noise(x / 5000.0, y / 5000.0, _SEED + 1) * 0.45
        )

        return continent * 0.5 + islands * 0.5 + noise * 0.65
