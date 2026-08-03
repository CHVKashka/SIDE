"""Офлайн-конвертер mesh-террейна Stormworks в растровую карту.

Читает все `mega_island_X_Y.mesh` (и `arid_island_X_Y.mesh`) из папки meshes
игре и растеризует треугольники в регулярную сетку высот + цветов, которая
сохраняется в `assets/terrain/*.stwterrain` и используется рантаймом вместо
процедурного террейна.

Формат `.mesh` (версия 7), выяснен по данным игры:
    'mesh' + 5×u16 (version=7, _, vertex_count, 19, _) +
    vertex_count × 28 байт: pos(x,y,z) + ARGB-цвет (u32) + normal(nx,ny,nz) +
    u32 index_count + index_count × u16 индексов + 56 байт хвоста.

Индексы в файлах последовательные, треугольники — тройки вершин подряд.
Каждая ячейка сетки `X_Y` занимает 1000×1000 м с центром в (X*1000, Z*1000);
локальные координаты вершин ±500 м, высота — ось Y.

Запуск:  .venv\\Scripts\\python.exe tools\\build_terrain_data.py
"""

import os
import struct
import sys
import time
from array import array

MESH_DIR = r"C:\Program Files (x86)\Steam\steamapps\common\Stormworks\rom\meshes"
OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "terrain")

CELL_SIZE = 25.0
SEA_LEVEL_H = -120.0
WATER_COLOR = (26, 43, 62)

MAGIC = b"STWTER01"
VERSION = 1

PARSE_FAILURES = []


def parse_mesh(path: str):
    """Возвращает (vertices, indices): вершины (x, y, z, (r, g, b)), индексы u16."""
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:4] != b"mesh":
        raise ValueError(f"не mesh: {path}")
    _, _, count, _, _ = struct.unpack_from("<5H", data, 4)
    stride = 28
    vertices = []
    for i in range(count):
        o = 14 + i * stride
        x, y, z = struct.unpack_from("<3f", data, o)
        packed = struct.unpack_from("<I", data, o + 12)[0]
        color = ((packed >> 16) & 0xFF, (packed >> 8) & 0xFF, packed & 0xFF)
        vertices.append((x, y, z, color))
    pos = 14 + count * stride
    if pos + 4 > len(data):
        return vertices, tuple(range(count))
    idx_count = struct.unpack_from("<I", data, pos)[0]
    indices = struct.unpack_from("<%dH" % idx_count, data, pos + 4)
    return vertices, indices


def build_map(folder: str, prefix: str, out_name: str) -> dict:
    mesh_dir = os.path.join(MESH_DIR, folder)
    files = sorted(f for f in os.listdir(mesh_dir) if f.endswith(".mesh") and f.startswith(prefix))
    print(f"[{out_name}] {len(files)} файлов")

    min_x = min_z = 10 ** 9
    max_x = max_z = -(10 ** 9)
    for name in files:
        base = name[len(prefix):].split(".mesh")[0]
        cx, cz = (int(p) for p in base.split("_"))
        min_x, max_x = min(min_x, cx), max(max_x, cx)
        min_z, max_z = min(min_z, cz), max(max_z, cz)

    origin_x = min_x * 1000 - 500
    origin_z = min_z * 1000 - 500
    extent_x = (max_x - min_x + 1) * 1000
    extent_z = (max_z - min_z + 1) * 1000
    nx = int(round(extent_x / CELL_SIZE))
    nz = int(round(extent_z / CELL_SIZE))
    print(f"[{out_name}] сетка {nx}x{nz}, origin=({origin_x}, {origin_z})")

    heights = array("f", [SEA_LEVEL_H]) * (nx * nz)
    mask = bytearray(nx * nz)
    colors = bytearray(nx * nz * 3)
    water_r, water_g, water_b = WATER_COLOR
    for i in range(nx * nz):
        colors[i * 3] = water_r
        colors[i * 3 + 1] = water_g
        colors[i * 3 + 2] = water_b

    cell = CELL_SIZE
    o_x, o_z = origin_x, origin_z
    hmin, hmax = SEA_LEVEL_H, SEA_LEVEL_H
    tris = 0
    t0 = time.perf_counter()

    for name in files:
        base = name[len(prefix):].split(".mesh")[0]
        cx, cz = (int(p) for p in base.split("_"))
        off_x, off_z = cx * 1000, cz * 1000
        try:
            vertices, indices = parse_mesh(os.path.join(mesh_dir, name))
        except (ValueError, struct.error) as exc:
            PARSE_FAILURES.append((name, str(exc)))
            continue
        if not vertices:
            continue
        nv = len(vertices)
        # Указатели/данные треугольника считаем тройками последовательных индексов.
        idx = indices if len(indices) >= 3 else tuple(range(nv))
        for t in range(0, len(idx) - 2, 3):
            i0, i1, i2 = idx[t], idx[t + 1], idx[t + 2]
            if i0 >= nv or i1 >= nv or i2 >= nv:
                continue
            x0, y0, z0, c0 = vertices[i0]
            x1, y1, z1, c1 = vertices[i1]
            x2, y2, z2, c2 = vertices[i2]
            wx0, wz0 = off_x + x0, off_z + z0
            wx1, wz1 = off_x + x1, off_z + z1
            wx2, wz2 = off_x + x2, off_z + z2
            tris += 1
            e1x = wx1 - wx0
            e1z = wz1 - wz0
            e2x = wx2 - wx0
            e2z = wz2 - wz0
            det = e1x * e2z - e1z * e2x
            if det == 0:
                continue
            inv_det = 1.0 / det

            mnx = min(wx0, wx1, wx2)
            mxx = max(wx0, wx1, wx2)
            mnz = min(wz0, wz1, wz2)
            mxz = max(wz0, wz1, wz2)
            ix0 = int((mnx - o_x) / cell)
            ix1 = int((mxx - o_x) / cell)
            iz0 = int((mnz - o_z) / cell)
            iz1 = int((mxz - o_z) / cell)
            if ix0 < 0:
                ix0 = 0
            if iz0 < 0:
                iz0 = 0
            if ix1 >= nx:
                ix1 = nx - 1
            if iz1 >= nz:
                iz1 = nz - 1

            for iz in range(iz0, iz1 + 1):
                czc = o_z + (iz + 0.5) * cell
                for ix in range(ix0, ix1 + 1):
                    cxc = o_x + (ix + 0.5) * cell
                    qx = cxc - wx0
                    qz = czc - wz0
                    b1 = (qx * e2z - qz * e2x) * inv_det
                    b2 = (e1x * qz - e1z * qx) * inv_det
                    b0 = 1.0 - b1 - b2
                    if b0 < -1e-6 or b1 < -1e-6 or b2 < -1e-6:
                        continue
                    h = b0 * y0 + b1 * y1 + b2 * y2
                    cell_i = iz * nx + ix
                    if mask[cell_i] and h <= heights[cell_i]:
                        continue
                    mask[cell_i] = 1
                    heights[cell_i] = h
                    if h < hmin:
                        hmin = h
                    if h > hmax:
                        hmax = h
                    r = b0 * c0[0] + b1 * c1[0] + b2 * c2[0]
                    g = b0 * c0[1] + b1 * c1[1] + b2 * c2[1]
                    b = b0 * c0[2] + b1 * c1[2] + b2 * c2[2]
                    o = cell_i * 3
                    colors[o] = int(r + 0.5)
                    colors[o + 1] = int(g + 0.5)
                    colors[o + 2] = int(b + 0.5)

    filled = sum(mask)
    print(f"[{out_name}] треугольников: {tris}, заполнено ячеек: {filled}/{nx * nz} "
          f"({100.0 * filled / (nx * nz):.1f}%), высоты {hmin:.1f}..{hmax:.1f} м, "
          f"{time.perf_counter() - t0:.1f} c")

    out_path = os.path.join(OUT_DIR, out_name)
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(out_path, "wb") as fh:
        fh.write(MAGIC)
        fh.write(struct.pack("<I", VERSION))
        fh.write(struct.pack("<I", nx))
        fh.write(struct.pack("<I", nz))
        fh.write(struct.pack("<f", cell))
        fh.write(struct.pack("<f", o_x))
        fh.write(struct.pack("<f", o_z))
        fh.write(struct.pack("<f", hmin))
        fh.write(struct.pack("<f", hmax))
        heights.tofile(fh)
        fh.write(bytes(colors))

    return {"path": out_path, "nx": nx, "nz": nz, "filled": filled, "hmin": hmin, "hmax": hmax}


def main() -> None:
    build_map("mainland", "mega_island_", "mainland.stwterrain")
    build_map("arid_mainland", "arid_island_", "arid.stwterrain")
    if PARSE_FAILURES:
        print("Не разобранные файлы:")
        for name, err in PARSE_FAILURES:
            print("  ", name, err)
    print("Готово.")


if __name__ == "__main__":
    main()
