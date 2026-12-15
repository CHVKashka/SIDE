"""Инструменты, которые генерируют src/assets/terrain/world_layout.json.

Оба скрипта из src/tools запускаются вручную по сейву игры и пишут в репозиторий;
тесты трогают только их чистые функции и временные папки.
"""

import struct
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from src.tools import build_world_layout, parse_layout_scan
from src.tools.build_world_layout import extract, parse_cell, read_tile_name
from src.tools.parse_layout_scan import cell_index as scan_cell_index
from src.tools.parse_layout_scan import extract_cells, find_layout_scan


def write_tile(path: Path, name: str) -> Path:
    payload = name.encode("utf-8")
    return path.write_bytes(struct.pack("<H", len(payload)) + payload)


class TestParseCell:
    """Имя файла tile_*.bin -> индекс ячейки; n-префикс = отрицательная ось."""

    @pytest.mark.parametrize("filename, expected", [
        ("tile_0_0.bin", (0, 0)), ("tile_5_7.bin", (5, 7)),
        ("tile_n5_3.bin", (-5, 3)), ("tile_3_n7.bin", (3, -7)),
        ("tile_n12_n34.bin", (-12, -34)), ("tile_007_08.bin", (7, 8)),
    ])
    def test_parses(self, filename, expected):
        assert parse_cell(filename) == expected

    @pytest.mark.parametrize("filename", [
        "tile_5.bin", "tile_a_1.bin", "tile_1_2.bin.txt", "tile_1_2.txt",
        "TILE_1_2.bin", "data_tile_1_2.bin", "tile__1_2.bin", "tile_1_2.binx",
    ])
    def test_rejects(self, filename):
        assert parse_cell(filename) is None


class TestReadTileName:
    def test_reads_the_name(self, tmp_path):
        path = tmp_path / "tile_0_0.bin"
        write_tile(path, "data/tiles/island12.xml")
        assert read_tile_name(str(path)) == "data/tiles/island12.xml"

    @pytest.mark.parametrize("blob", [
        b"", b"\x05",                      # короче префикса длины
        b"\x00\x00",                      # объявлена пустая строка
        b"\x32\x00data",                  # объявлено 50 байт, а есть 4
    ])
    def test_rejects_bad_files(self, tmp_path, blob):
        path = tmp_path / "tile.bin"
        path.write_bytes(blob)
        assert read_tile_name(str(path)) is None

    def test_extra_trailing_bytes_are_ignored(self, tmp_path):
        path = tmp_path / "tile.bin"
        path.write_bytes(struct.pack("<H", 1) + b"x" + b"garbage")
        assert read_tile_name(str(path)) == "x"

    def test_broken_utf8_is_replaced_not_raised(self, tmp_path):
        path = tmp_path / "tile.bin"
        path.write_bytes(struct.pack("<H", 3) + b"a\xffb")
        assert read_tile_name(str(path)) == "a\ufffdb"


class TestExtract:
    def test_collects_tiles_from_the_save(self, tmp_path):
        tiles = tmp_path / "tiles"
        tiles.mkdir()
        write_tile(tiles / "tile_0_0.bin", "data/tiles/a.xml")
        write_tile(tiles / "tile_n1_2.bin", "data/tiles/b.xml")
        assert extract(str(tmp_path)) == {(0, 0): "data/tiles/a.xml", (-1, 2): "data/tiles/b.xml"}

    def test_broken_entries_are_skipped(self, tmp_path):
        tiles = tmp_path / "tiles"
        tiles.mkdir()
        write_tile(tiles / "tile_0_0.bin", "data/tiles/good.xml")
        (tiles / "tile_x_9.bin").write_bytes(b"")     # имя без индексов
        write_tile(tiles / "tile_9_9.bin", "")        # пустое имя тайла
        (tiles / "tile_1_1.bin").write_bytes(b"\x32\x00")  # обрезанное содержимое
        (tiles / "readme.txt").write_text("not a tile", encoding="utf-8")
        assert extract(str(tmp_path)) == {(0, 0): "data/tiles/good.xml"}

    def test_missing_tiles_dir_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            extract(str(tmp_path))


class TestCellIndexMatchesEngine:
    """Формула в parse_layout_scan обязана совпадать с world_layout.cell_index
    (модули не импортируют друг друга — см. docstring parse_layout_scan)."""

    @pytest.mark.parametrize("x", [-1500.5, -1000, -500.1, -500, -0.1, 0, 499.9, 500, 1499.9, 63_500])
    @pytest.mark.parametrize("z", [-124_500.5, -1500, -500, -499.9, 0, 2500, 999_999])
    def test_same_answer_as_engine(self, x, z):
        from src.engine.map.world_layout import cell_index as engine_index

        assert scan_cell_index(x, z) == engine_index(x, z)

    @pytest.mark.parametrize("n", [-5, -1, 0, 1, 3, 217])
    def test_scanner_sample_meters(self, n):
        # Сканер пишет сэмплы вида N*1000+500 (см. docstring модуля); по
        # конвенции границ (ячейка N = [N*1000-500, N*1000+500)) такой сэмпл
        # попадает в ячейку N+1.
        assert scan_cell_index(n * 1000 + 500, n * 1000 + 500) == (n + 1, n + 1)


def element(xml: str) -> ET.Element:
    return ET.fromstring(xml)


class TestFindLayoutScan:
    def test_top_level_element(self):
        root = element('<g_savedata><t name="layout_scan"/></g_savedata>')
        assert find_layout_scan(root) is not None

    def test_nested_g_savedata(self):
        root = element('<save><g_savedata><t name="layout_scan"/></g_savedata></save>')
        assert find_layout_scan(root) is not None

    @pytest.mark.parametrize("xml", [
        '<save/>',
        '<g_savedata/>',
        '<g_savedata><t name="other"/></g_savedata>',
        '<g_savedata><d name="layout_scan"/></g_savedata>',   # не <t>
        '<save><gsavedata><t name="layout_scan"/></gsavedata></save>',
    ])
    def test_not_found(self, xml):
        assert find_layout_scan(element(xml)) is None


class TestExtractCells:
    def test_flat_layout(self):
        scan = element(
            '<t name="layout_scan"><table><t name="cells"><var>'
            '<v name="1,2" value="island12"/><v name="3,4" value="rock"/>'
            "</var></t></table></t>"
        )
        assert extract_cells(scan) == {"1,2": "island12", "3,4": "rock"}

    def test_nested_table_layout(self):
        scan = element(
            '<t name="layout_scan"><table><t name="cells"><table>'
            '<t name="1,2"><var><v name="value" value="island12"/></var></t>'
            '<t name="3,4"><var><v name="value" value="rock"/></var></t>'
            "</table></t></table></t>"
        )
        assert extract_cells(scan) == {"1,2": "island12", "3,4": "rock"}

    @pytest.mark.parametrize("xml, expected", [
        ('<t name="layout_scan"><table><t name="not_cells"><var>'
         '<v name="1,2" value="x"/></var></t></table></t>', {}),
        ('<t name="layout_scan"><table><t name="cells"><var>'
         '<v value="no-name"/><v name="no-value"/><v name="" value="x"/>'
         "</var></t></table></t>", {}),
        ('<t name="layout_scan"><table/></t>', {}),
        ('<t name="layout_scan"/>', {}),
    ])
    def test_empty_and_malformed(self, xml, expected):
        assert extract_cells(element(xml)) == expected


class TestScriptWiring:
    """Мелочи, на которых скрипты молча ломаются при рефакторинге."""

    def test_both_tools_write_to_the_same_layout_file(self):
        assert Path(build_world_layout.OUT_PATH) == Path(parse_layout_scan.OUT_PATH)
        assert Path(build_world_layout.OUT_PATH).name == "world_layout.json"


class TestInstaller:
    def test_requests_admin_once_and_launches_app_as_user(self):
        repo_root = Path(__file__).resolve().parent.parent
        text = (repo_root / "installer" / "StormworksIDE.iss").read_text(encoding="utf-8")
        assert "PrivilegesRequired=admin" in text
        assert "runasoriginaluser" in text
