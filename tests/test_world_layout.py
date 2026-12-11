"""Раскладка мира: какая ячейка 1000×1000 м какой тайл занимает."""

import json
from pathlib import Path

import pytest

from src.engine.map import world_layout
from src.engine.map.world_layout import (
    CHUNK,
    DEFAULT_LAYOUT_PATH,
    Cell,
    WorldLayout,
    cell_index,
    is_moon_tile,
    load_world_layout,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def write_layout(path: Path, cells: dict, **extra) -> Path:
    path.write_text(json.dumps({"cells": cells, **extra}), encoding="utf-8")
    return path


class TestCellIndex:
    """Ячейка 0 — квадрат [-500, 500) м, ячейка N — [N*1000 - 500, N*1000 + 500)."""

    @pytest.mark.parametrize("x, z, expected", [
        (0, 0, (0, 0)), (499.9, 499.9, (0, 0)), (-499.9, -499.9, (0, 0)),
        (500, 500, (1, 1)), (1499.9, 500, (1, 1)),
        (-500, -500, (0, 0)), (-500.1, -500.1, (-1, -1)), (-1500, -1500, (-1, -1)),
        (1500, -2500, (2, -2)), (-63_500, 124_500, (-63, 125)),
    ])
    def test_boundaries(self, x, z, expected):
        assert cell_index(x, z) == expected

    def test_cell_size_is_1000_meters(self):
        assert CHUNK == 1000.0

    def test_shipped_layout_indexes_match_their_centers(self):
        for cx, cz in ((0, 0), (1, 1), (-1, -1), (215, -63), (-63, 125)):
            assert cell_index(cx * CHUNK, cz * CHUNK) == (cx, cz)


def keys(layout: WorldLayout) -> list[tuple[int, int]]:
    return sorted(key for key, _cell in layout)


class TestCellAndLayout:
    def test_cell_fields(self):
        cell = Cell("island12", 1000.0, -2000.0)
        assert (cell.tile, cell.x, cell.z) == ("island12", 1000.0, -2000.0)

    @pytest.mark.parametrize("tile, expected", [
        ("moon_base", True), ("moonarctic", True), ("arctic_island", False), ("Moon", False),
    ])
    def test_is_moon_tile(self, tile, expected):
        assert is_moon_tile(tile) is expected

    def test_layout_container_protocol(self):
        cell_a, cell_b = Cell("a", 0.0, 0.0), Cell("b", 1000.0, 0.0)
        layout = WorldLayout({(0, 0): cell_a, (1, 0): cell_b})
        assert len(layout) == 2
        assert (0, 0) in layout and (5, 5) not in layout
        assert layout.get(1, 0) is cell_b
        assert layout.get(9, 9) is None
        assert dict(layout) == {(0, 0): cell_a, (1, 0): cell_b}


class TestLoadWorldLayout:
    def test_missing_files_give_an_empty_layout(self, tmp_path):
        layout = load_world_layout(tmp_path / "nope.json", tmp_path / "nope-override.json")
        assert len(layout) == 0

    def test_keys_are_cell_indexes_not_meters(self, tmp_path):
        # Регрессия: индекс однажды пропустили через cell_index() ещё раз, и все
        # ячейки схлопнулись в (0, 0) — на карте рисовался один крошечный кусок.
        write_layout(tmp_path / "layout.json", {"-4,-31": "data/tiles/a.xml", "6,0": "tiles/b"})
        layout = load_world_layout(tmp_path / "layout.json", tmp_path / "none.json")
        assert keys(layout) == [(-4, -31), (6, 0)]
        assert layout.get(-4, -31) == Cell("a", -4000.0, -31000.0)
        assert layout.get(6, 0) == Cell("b", 6000.0, 0.0)

    def test_override_replaces_and_deletes_cells(self, tmp_path):
        write_layout(tmp_path / "layout.json", {"0,0": "data/tiles/a.xml", "1,0": "data/tiles/b.xml", "2,0": "c"})
        write_layout(tmp_path / "override.json", {"1,0": "data/tiles/fixed.xml", "2,0": None, "3,0": "data/tiles/new.xml"})
        layout = load_world_layout(tmp_path / "layout.json", tmp_path / "override.json")
        assert keys(layout) == [(0, 0), (1, 0), (3, 0)]
        assert [layout.get(*key).tile for key in keys(layout)] == ["a", "fixed", "new"]

    def test_bad_keys_are_skipped(self, tmp_path):
        write_layout(tmp_path / "layout.json", {
            "1,2": "a", "x,y": "b", "1.5,2": "c", "1": "d", "": "e", " 3 , 4 ": "f", "5,": "g",
        })
        assert keys(load_world_layout(tmp_path / "layout.json", tmp_path / "none.json")) == [(1, 2), (3, 4)]

    def test_empty_value_marks_a_cell_as_absent(self, tmp_path):
        write_layout(tmp_path / "layout.json", {"0,0": ""})
        assert len(load_world_layout(tmp_path / "layout.json", tmp_path / "none.json")) == 0

    def test_no_cells_section(self, tmp_path):
        (tmp_path / "layout.json").write_text(json.dumps({"bounds": {}}), encoding="utf-8")
        assert len(load_world_layout(tmp_path / "layout.json", tmp_path / "none.json")) == 0

    def test_default_paths_point_into_the_repo(self):
        assert Path(DEFAULT_LAYOUT_PATH).name == "world_layout.json"
        assert Path(DEFAULT_LAYOUT_PATH).parent.name == "terrain"


class TestShippedLayout:
    """Раскладка, которая реально поставляется с приложением (только чтение)."""

    # Тайлы, названные в раскладке, но без файлов геометрии в src/map_tiles:
    # их ячейки рисуются сплошным океаном (см. _TileWorker.run). Если список
    # вырастёт — из поставки пропали файлы.
    KNOWN_TILES_WITHOUT_GEOMETRY = {"arid_island_30_9", "arid_island_5_11", "seabed_shipwreck"}

    @pytest.fixture(scope="class")
    def layout(self):
        path = Path(DEFAULT_LAYOUT_PATH)
        if not path.is_file():
            pytest.skip("раскладка не сгенерирована")
        return load_world_layout(path, path.with_name("absent.override.json"))

    def test_loads_and_is_consistent(self, layout):
        assert len(layout) > 100
        for (cx, cz), cell in layout:
            assert isinstance(cx, int) and isinstance(cz, int)
            assert (cell.x, cell.z) == (cx * CHUNK, cz * CHUNK)  # метры центра = индекс × 1000
            assert cell.tile

    def test_tiles_referenced_by_the_layout_have_geometry(self, layout):
        tiles_dir = REPO_ROOT / "src" / "map_tiles"
        with_geometry = {path.name.removesuffix("_map_geometry.bin")
                         for path in tiles_dir.glob("*_map_geometry.bin")}
        assert with_geometry
        used = {cell.tile for _key, cell in layout}
        assert used - with_geometry <= self.KNOWN_TILES_WITHOUT_GEOMETRY
