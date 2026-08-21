"""Раскладка мира Stormworks: какой тайл занимает какую ячейку 1000x1000 м.

Сами файлы тайлов (`src/map_tiles/*_map_geometry.bin`) не содержат мировых
координат — только геометрию относительно центра тайла. Раскладка хранится
отдельно, в `src/assets/terrain/world_layout.json`
(см. `src/tools/build_world_layout.py` / `src/tools/parse_layout_scan.py`).

Это единственное место в кодовой базе, которое знает формат JSON-раскладки:
рендерer работает с `WorldLayout`/`Cell`, не с сырым словарём. Если координаты
конкретных островов в сгенерированной раскладке окажутся неверными, их можно
поправить точечно, не пересканируя весь мир — положить те же ключи с верными
тайлами в `world_layout.override.json` рядом; `load_world_layout` накладывает
его поверх основного файла.
"""

import json
import os
from dataclasses import dataclass

CHUNK = 1000.0

_ASSETS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "assets", "terrain",
)
DEFAULT_LAYOUT_PATH = os.path.join(_ASSETS_DIR, "world_layout.json")
DEFAULT_OVERRIDE_PATH = os.path.join(_ASSETS_DIR, "world_layout.override.json")


@dataclass(frozen=True)
class Cell:
    tile: str
    x: float  # мировой центр ячейки (м)
    z: float


def is_moon_tile(tile: str) -> bool:
    return tile.startswith("moon")


def cell_index(x: float, z: float) -> tuple[int, int]:
    """Индекс ячейки 1000x1000 м, содержащей мировую точку (x, z)."""
    return int((x + CHUNK / 2) // CHUNK), int((z + CHUNK / 2) // CHUNK)


class WorldLayout:
    """Отображение индекса ячейки (cx, cz) -> `Cell`."""

    def __init__(self, cells: dict[tuple[int, int], Cell]):
        self._cells = cells

    def get(self, cx: int, cz: int) -> Cell | None:
        return self._cells.get((cx, cz))

    def __contains__(self, key: tuple[int, int]) -> bool:
        return key in self._cells

    def __len__(self) -> int:
        return len(self._cells)

    def __iter__(self):
        return iter(self._cells.items())


def _parse_cells(data: dict) -> dict[tuple[int, int], Cell | None]:
    """Ключ -> `Cell`, либо `None` для пустого значения (маркер удаления
    ячейки — имеет смысл только при наложении override, см. `_merge`).

    Ключ "x,z" в world_layout.json — это уже индекс ячейки 1000x1000 м (его
    именно так и пишут tools/build_world_layout.py/parse_layout_scan.py, см.
    их bounds вида x[-4..6]), а НЕ мировые метры. Раньше здесь ошибочно ещё
    раз прогоняли эти координаты через `cell_index()` (которая ждёт метры и
    делит на CHUNK=1000) — почти все ячейки одной раскладки схлопывались в
    один и тот же (0, 0), и на экране всегда рисовался один и тот же
    крошечный кусок карты вместо реальной раскладки: смена zoom/позиции в
    screen.drawMap визуально ничего не меняла, потому что показывать было
    почти нечего."""
    cells: dict[tuple[int, int], Cell | None] = {}
    for key, value in data.get("cells", {}).items():
        x_str, _, z_str = key.partition(",")
        try:
            cx, cz = int(x_str), int(z_str)
        except ValueError:
            continue
        if not value:
            cells[(cx, cz)] = None
            continue
        tile = os.path.splitext(os.path.basename(value))[0]
        cells[(cx, cz)] = Cell(tile, float(cx * CHUNK), float(cz * CHUNK))
    return cells


def _merge(base: dict[tuple[int, int], Cell], patch: dict[tuple[int, int], Cell | None]) -> None:
    for key, value in patch.items():
        if value is None:
            base.pop(key, None)
        else:
            base[key] = value


def load_world_layout(path: str | None = None, override_path: str | None = None) -> WorldLayout:
    """Раскладка из `path` (по умолчанию `world_layout.json`), с точечными
    правками из `override_path` (по умолчанию `world_layout.override.json`,
    применяется только если файл существует). Отсутствие основного файла —
    не ошибка (свежий чекаут без сгенерированной раскладки): раскладка
    получится пустой, карта отрендерится сплошным океаном."""
    path = path or DEFAULT_LAYOUT_PATH
    cells: dict[tuple[int, int], Cell] = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            _merge(cells, _parse_cells(json.load(fh)))

    override_path = override_path or DEFAULT_OVERRIDE_PATH
    if os.path.isfile(override_path):
        with open(override_path, encoding="utf-8") as fh:
            _merge(cells, _parse_cells(json.load(fh)))

    return WorldLayout(cells)
