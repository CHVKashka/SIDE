"""Извлекает раскладку мира Stormworks из сейва игры.

Мир — сетка ячеек 1000×1000 м. Ячейка (X, Z) лежит в мировых метрах
[X*1000 - 500, X*1000 + 500] × [Z*1000 - 500, Z*1000 + 500]. Раскладка
(ячейка → файл тайла) сохраняется игрой в `saves/<имя>/tiles/tile_*.bin`:
первые 2 байта — длина строки, далее путь вида `data/tiles/<тайл>.xml`.

Скрипт читает сейв и пишет `src/assets/terrain/world_layout.json`:

    {
      "cells": { "x,z": "data/tiles/island12.xml", ... },
      "bounds": {"x_min": -4, "x_max": 6, "z_min": -31, "z_max": 0}
    }

По умолчанию сейв берётся из `%APPDATA%/Stormworks/saves/autosave`;
можно передать путь к другой папке сейва аргументом.

Запуск:  .venv\\Scripts\\python.exe src\\tools\\build_world_layout.py [путь_к_сейву]
"""

import glob
import json
import os
import re
import sys

TILE_RE = re.compile(r"tile_(n?)(\d+)_(n?)(\d+)\.bin$")
OUT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "assets", "terrain", "world_layout.json")
DEFAULT_SAVE = os.path.join(os.environ.get("APPDATA", ""), "Stormworks", "saves", "autosave")


def parse_cell(filename: str) -> tuple[int, int] | None:
    m = TILE_RE.match(filename)
    if not m:
        return None
    x = -int(m.group(2)) if m.group(1) else int(m.group(2))
    z = -int(m.group(4)) if m.group(3) else int(m.group(4))
    return x, z


def read_tile_name(path: str) -> str | None:
    with open(path, "rb") as fh:
        data = fh.read()
    if len(data) < 2:
        return None
    ln = data[0] | (data[1] << 8)
    if ln <= 0 or len(data) < 2 + ln:
        return None
    return data[2:2 + ln].decode("utf-8", "replace")


def extract(save_dir: str) -> dict[tuple[int, int], str]:
    tiles: dict[tuple[int, int], str] = {}
    tile_dir = os.path.join(save_dir, "tiles")
    if not os.path.isdir(tile_dir):
        raise FileNotFoundError(f"нет папки tiles в сейве: {save_dir}")
    for path in glob.glob(os.path.join(tile_dir, "tile_*.bin")):
        cell = parse_cell(os.path.basename(path))
        if cell is None:
            continue
        name = read_tile_name(path)
        if name:
            tiles[cell] = name
    return tiles


def main() -> None:
    save = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SAVE
    tiles = extract(save)
    if not tiles:
        print(f"В сейве {save} не найдено ни одной ячейки тайла.")
        sys.exit(1)

    xs = [c[0] for c in tiles]
    zs = [c[1] for c in tiles]
    payload = {
        "cells": {f"{x},{z}": name for (x, z), name in sorted(tiles.items())},
        "bounds": {
            "x_min": min(xs), "x_max": max(xs),
            "z_min": min(zs), "z_max": max(zs),
        },
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=1, ensure_ascii=False)

    cells = sorted(tiles)
    print(f"Ячеек: {len(cells)}")
    print(f"Границы: x[{payload['bounds']['x_min']}..{payload['bounds']['x_max']}], "
          f"z[{payload['bounds']['z_min']}..{payload['bounds']['z_max']}]")
    names = sorted(set(tiles.values()))
    print(f"Разных тайлов: {len(names)}")
    for name in names[:30]:
        print("  ", name)
    if len(names) > 30:
        print(f"   ... и ещё {len(names) - 30}")
    print(f"Записано: {OUT_PATH}")


if __name__ == "__main__":
    main()
