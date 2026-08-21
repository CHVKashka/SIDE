"""Парсит результат сканера раскладки мира из script_data сейва Stormworks.

Сканер (временный блок в миссии Testmapaddon) записывает в g_savedata.layout_scan
таблицу cells: "x,z" -> имя файла тайла, где x,z — сырые мировые метры точки
сэмпла (наблюдались только значения вида N*1000+500, т.е. центр ячейки).
Движок сериализует g_savedata в `%APPDATA%/Stormworks/saves/<имя>/script_data/0.xml`.

Скрипт читает этот XML и пишет `src/assets/terrain/world_layout.json` в том же
формате, что и build_world_layout.py: cells: "x,z" -> "data/tiles/<тайл>.xml",
где x,z — целочисленный ИНДЕКС ячейки 1000x1000 м (а не метры!). Поэтому сырые
метры сканера здесь переводятся в индекс той же формулой, что и
`src.engine.map.world_layout.cell_index` (два места не импортируют друг друга,
чтобы src/tools/ оставался независимым от src/engine/, но формула обязана совпадать
— иначе world_layout.py прочитает эту раскладку неверно, как уже было с
build_world_layout.py при обратной ошибке: индекс однажды по ошибке пропустили
через cell_index() ещё раз и все ячейки схлопнулись в одну).

Запуск:  .venv\\Scripts\\python.exe src\\tools\\parse_layout_scan.py [путь_к_сейву]
"""

import json
import os
import sys
import xml.etree.ElementTree as ET

CHUNK = 1000.0

OUT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "assets", "terrain", "world_layout.json")
DEFAULT_SAVE = os.path.join(os.environ.get("APPDATA", ""), "Stormworks", "saves", "my save")


def cell_index(x: float, z: float) -> tuple[int, int]:
    """Мировые метры -> индекс ячейки 1000x1000 м (см. docstring модуля)."""
    return int((x + CHUNK / 2) // CHUNK), int((z + CHUNK / 2) // CHUNK)


def find_layout_scan(root: ET.Element) -> ET.Element | None:
    gs = root if root.tag == "g_savedata" else root.find(".//g_savedata")
    if gs is None:
        return None
    for t in gs.findall(".//t"):
        if t.get("name") == "layout_scan":
            return t
    return None


def extract_cells(scan: ET.Element) -> dict[str, str]:
    cells: dict[str, str] = {}
    # layout_scan -> <table> -> <t name="cells"> -> <var> with <v name="x,z" value="tile"/>
    # (or nested <table> with <t name="x,z"> entries)
    for table in scan.findall("table"):
        for t in table.findall("t"):
            if t.get("name") != "cells":
                continue
            for var in t.findall("var"):
                for v in var.findall("v"):
                    key = v.get("name")
                    value = v.get("value")
                    if key and value:
                        cells[key] = value
            for inner in t.findall("table"):
                for entry in inner.findall("t"):
                    key = entry.get("name")
                    if key is None:
                        continue
                    for var in entry.findall("var"):
                        for v in var.findall("v"):
                            value = v.get("value")
                            if value:
                                cells[key] = value
                                break
                        break
    return cells


def main() -> None:
    save = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SAVE
    xml_paths = []
    for dirpath, _dirs, files in os.walk(save):
        for name in files:
            if name.endswith(".xml"):
                xml_paths.append(os.path.join(dirpath, name))
    if not xml_paths:
        print(f"нет *.xml в сейве: {save}")
        sys.exit(1)

    cells: dict[str, str] = {}
    found_in = None
    for xml_path in sorted(xml_paths):
        try:
            root = ET.parse(xml_path).getroot()
        except ET.ParseError:
            continue
        scan = find_layout_scan(root)
        if scan is not None:
            cells = extract_cells(scan)
            found_in = xml_path
            break
    if found_in is None:
        print(f"layout_scan не найден в сейве {save}. Сканер ещё не отработал? "
              f"(команда /start, затем Save/выход в меню)")
        sys.exit(1)

    if not cells:
        print(f"layout_scan пуст в {found_in} — тайлы не собраны.")
        sys.exit(1)
    if not cells:
        print("layout_scan пуст — тайлы не собраны.")
        sys.exit(1)

    xs: list[int] = []
    zs: list[int] = []
    normalized: dict[str, str] = {}
    for key, name in cells.items():
        x_str, _, z_str = key.partition(",")
        try:
            raw_x, raw_z = int(x_str), int(z_str)
        except ValueError:
            continue
        # Сырые мировые метры сканера -> индекс ячейки (см. docstring модуля) —
        # тот же формат, что и у build_world_layout.py. Несколько сэмплов
        # сканера могут попасть в одну и ту же ячейку; тайл у них должен
        # совпадать (одна ячейка — один тайл), overwrite здесь безопасен.
        cx, cz = cell_index(raw_x, raw_z)
        xs.append(cx)
        zs.append(cz)
        if "/" not in name:
            name = f"data/tiles/{name}.xml"
        normalized[f"{cx},{cz}"] = name

    payload = {
        "cells": {k: normalized[k] for k in sorted(normalized, key=lambda s: tuple(map(int, s.split(","))))},
        "bounds": {
            "x_min": min(xs), "x_max": max(xs),
            "z_min": min(zs), "z_max": max(zs),
        },
        "source": os.path.basename(os.path.normpath(save)),
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=1, ensure_ascii=False)

    names = sorted(set(normalized.values()))
    print(f"Ячеек: {len(normalized)} (сэмплов сканера: {len(cells)})")
    print(f"Границы: x[{payload['bounds']['x_min']}..{payload['bounds']['x_max']}], "
          f"z[{payload['bounds']['z_min']}..{payload['bounds']['z_max']}]")
    print(f"Разных тайлов: {len(names)}")
    for name in names[:40]:
        print("  ", name)
    if len(names) > 40:
        print(f"   ... и ещё {len(names) - 40}")
    print(f"Записано: {OUT_PATH}")


if __name__ == "__main__":
    main()
