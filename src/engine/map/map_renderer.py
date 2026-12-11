"""Рендер мировой карты Stormworks по геометрии Ducky (`src/map_tiles`).

Каждая ячейка 1000x1000 м рисуется по бинарной геометрии тайла
(*_map_geometry.bin, формат sw_ducky): рельеф по слоям (море/суша/трава/
песок/снег/щебень/скала) в правильной палитре (Земля/Луна) и порядке
отрисовки, поверх — линии дорог/берегов. `screen.setMapColor*` переопределяет
цвет слоя (см. `OVERRIDE_LAYERS`/`MOON_OVERRIDE_LAYERS`).

Растеризация ячеек уходит в фоновый `QThread` (`_TileWorker`) — вызывающий
поток (UI) только собирает уже готовые растры ячеек в `_img_cache` и просит
дорендерить недостающие; при появлении нового растра эмитится `changed`,
по которому `ScreenWidget` перерисовывается. Так смена zoom/pan никогда не
блокирует UI, даже когда идёт тяжёлый рендер видимой области.

Ячейка всегда рендерится целиком, без обрезки геометрии по порогу: каждая
ячейка — это `BASE_RES`×`BASE_RES` растр со ВСЕМИ треугольниками слоя (обрезка
по размеру треугольника ломала мелкие детали — тонкая полоса отмели/песка
или маленький остров, целиком состоящий из мелких треугольников, пропадали
бы вместе с ними). Загрублением карты на дальнем zoom занимается mip-цепочка
(`_build_mip_chain`) — усреднённые (box-filter через `QImage.scaled` со
сглаживанием) уменьшенные копии базового растра, как в обычном мипмаппинге:
при компоновке (`_select_mip`) выбирается уровень, чьё разрешение чуть выше
нужного экранного размера ячейки, и он аккуратно доуменьшается со сглаживанием
до точного размера. Это убирает мелкие детали как усреднение цвета соседних
пикселей, а не как удаление геометрии — остров на самом грубом уровне станет
малозаметным пятном, но не исчезнет и не превратится в сплошной квадрат цвета
всей ячейки.
"""

import math
import os
import queue
from collections import OrderedDict

from PyQt6.QtCore import QObject, QPointF, QRectF, QThread, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF, QTransform

from sw_ducky import MapGeometry
from sw_ducky.sw_ducky import (
    BASE_COLORS,
    EARTH_COLORS,
    EARTH_LAYER_RENDER_ORDER,
    MOON_COLORS,
    MOON_LAYER_RENDER_ORDER,
)
from sw_ducky.utilitity import line_from_quad

from src.engine.runtime.stormworks_api import MAP_WORLD_SCALE, zoom_to_km
from src.engine.map.world_layout import CHUNK, Cell, WorldLayout, is_moon_tile, load_world_layout

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
_DEFAULT_TILES_DIR = os.path.join(_REPO_ROOT, "src", "map_tiles")
TILES_DIR = os.environ.get("STORMWORKS_TILES_DIR", _DEFAULT_TILES_DIR)

# Разрешение базового растра ячейки (1000x1000 м) — выше самого большого
# игрового монитора (9x5 блоков = 288x160 px, см. MonitorDock.SIZE_PRESETS)
# при zoom=1, чтобы карта не выглядела размытой на ближнем зуме.
BASE_RES = 256
MIN_MIP_RES = 8

# Имена цветов карты Stormworks (screen.setMapColor*) -> слои Ducky.
OVERRIDE_LAYERS = {
    "ocean": ("Sea-0", "Sea-1", "Sea-2", "Sea-3"),
    "shallows": ("Shallows",),
    "land": ("Land",),
    "grass": ("Grass",),
    "sand": ("Sand",),
    "snow": ("Snow",),
    "rock": ("Rock",),
    "gravel": ("Gravel",),
}
MOON_OVERRIDE_LAYERS = {
    "ocean": ("Moon-0", "Moon-1", "Moon-2", "Moon-3"),
    "shallows": ("Shallows",),
    "land": ("Land",),
    "grass": ("Grass",),
    "sand": ("Sand",),
    "snow": ("Snow",),
    "rock": ("Rock",),
    "gravel": ("Gravel",),
}
DEFAULT_LINE_COLORS = [(90, 90, 90), (140, 140, 140)]

_GEO_CACHE_LIMIT = 1024
_IMG_CACHE_LIMIT = 600  # кэш хранит целую mip-цепочку на ячейку, не один растр


def _base_color(moon: bool, overrides: dict | None) -> tuple[int, int, int]:
    if overrides and "ocean" in overrides:
        return tuple(int(c) for c in overrides["ocean"][:3])
    return BASE_COLORS["Moon"] if moon else BASE_COLORS["Earth"]


def _layer_colors(moon: bool, overrides: dict | None) -> dict:
    colors = dict(MOON_COLORS if moon else EARTH_COLORS)
    if not overrides:
        return colors
    mapping = MOON_OVERRIDE_LAYERS if moon else OVERRIDE_LAYERS
    for name, layers in mapping.items():
        if name not in overrides:
            continue
        rgb = overrides[name][:3]
        for layer in layers:
            colors[layer] = tuple(int(c) for c in rgb)
    return colors


class _GeometryCache:
    """LRU-кэш распарсенной геометрии тайлов; используется только из
    фонового потока рендера."""

    def __init__(self, tiles_dir: str, limit: int = _GEO_CACHE_LIMIT):
        self._dir = tiles_dir
        self._cache: OrderedDict[tuple[str, bool], dict] = OrderedDict()
        self._limit = limit

    def get(self, tile: str, moon: bool) -> dict | None:
        key = (tile, moon)
        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return cached
        path = os.path.join(self._dir, tile + "_map_geometry.bin")
        if not os.path.isfile(path):
            return None
        geo = MapGeometry.from_file(path, moon=moon)
        entry = {"v": geo.terrain_vertices, "t": geo.terrain_tris, "lines": geo.line_data}
        self._cache[key] = entry
        if len(self._cache) > self._limit:
            self._cache.popitem(last=False)
        return entry


def _render_cell_base(geo: dict, moon: bool, cx: int, cz: int,
                      overrides: dict | None) -> QImage:
    """Базовый растр ячейки в полном разрешении (`BASE_RES`), без обрезки
    геометрии — вся детализация тайла, как она есть в файле Ducky."""
    res = BASE_RES
    img = QImage(res, res, QImage.Format.Format_RGB888)
    img.fill(QColor(*_base_color(moon, overrides)))

    ox, oz = cx * CHUNK, cz * CHUNK
    x0, x1, z0, z1 = ox - CHUNK / 2, ox + CHUNK / 2, oz - CHUNK / 2, oz + CHUNK / 2
    scale = res / CHUNK

    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    tr = QTransform()
    tr.translate(-x0 * scale, res + z0 * scale)
    tr.scale(scale, -scale)
    p.setTransform(tr)
    p.setClipRect(QRectF(x0, z0, x1 - x0, z1 - z0))
    p.setPen(Qt.PenStyle.NoPen)

    layer_colors = _layer_colors(moon, overrides)
    verts_by_layer = geo["v"]
    tris_by_layer = geo["t"]
    for layer in (MOON_LAYER_RENDER_ORDER if moon else EARTH_LAYER_RENDER_ORDER):
        verts = verts_by_layer.get(layer)
        tris = tris_by_layer.get(layer)
        if not verts or not tris:
            continue
        c = layer_colors.get(layer)
        if c is None:
            continue
        p.setBrush(QColor(int(c[0]), int(c[1]), int(c[2])))
        for tri in tris:
            ax, ay = verts[tri[0]]
            bx, by = verts[tri[1]]
            cxv, cyv = verts[tri[2]]
            poly = QPolygonF([QPointF(ox + ax, oz + ay), QPointF(ox + bx, oz + by),
                              QPointF(ox + cxv, oz + cyv)])
            p.drawPolygon(poly)

    lines = geo["lines"]
    if lines:
        pen = QPen(QColor(0, 0, 0))
        pen.setCosmetic(True)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        for gi, quads in enumerate(lines):
            if not quads:
                continue
            col = DEFAULT_LINE_COLORS[gi % len(DEFAULT_LINE_COLORS)]
            pen.setColor(QColor(*col))
            pen.setWidthF(max(1.0, 2.0 / scale))
            pen.setStyle(Qt.PenStyle.DashLine if bool(gi % 2) else Qt.PenStyle.SolidLine)
            p.setPen(pen)
            for quad in quads:
                a, b = line_from_quad(quad)
                p.drawLine(QPointF(ox + a[0], oz + a[1]), QPointF(ox + b[0], oz + b[1]))

    p.end()
    return img


def _build_mip_chain(base_img: QImage) -> list[QImage]:
    """[BASE_RES, BASE_RES/2, ..., MIN_MIP_RES] — каждый уровень получен
    сглаженным (площадным) уменьшением предыдущего вдвое, как в мипмаппинге:
    мелкие детали усредняются в цвет, а не отбрасываются, поэтому даже
    маленький остров на грубом уровне остаётся видимым пятном."""
    chain = [base_img]
    img, res = base_img, base_img.width()
    while res > MIN_MIP_RES:
        res //= 2
        img = img.scaled(res, res, Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
        chain.append(img)
    return chain


def _select_mip(chain: list[QImage], target_px: float) -> QImage:
    """Самый грубый уровень, который всё ещё не мельче нужного экранного
    размера ячейки — так финальное сглаженное уменьшение всегда небольшое
    (чётче), а не растягивание маленького растра на весь экран (мыльно)."""
    for img in reversed(chain):
        if img.width() >= target_px:
            return img
    return chain[0]


class _TileWorker(QThread):
    """Фоновый рендер запрошенных ячеек; отдаёт готовую mip-цепочку в
    основной поток через сигнал (Qt копирует QImage безопасно между потоками)."""

    tileReady = pyqtSignal(object, object)

    def __init__(self, tiles_dir: str, parent: QObject | None = None):
        super().__init__(parent)
        self._queue: queue.Queue = queue.Queue()
        self._geo = _GeometryCache(tiles_dir)

    def request(self, cx: int, cz: int, tile: str, moon: bool, colors_key,
                overrides: dict | None) -> None:
        self._queue.put((cx, cz, tile, moon, colors_key, overrides))

    def stop(self) -> None:
        # Невыполненные запросы выбрасываются: поток берёт их из очереди строго
        # по порядку и без этого успел бы дорендерить все ячейки, накопившиеся
        # при дальнем зуме (в раскладке их больше двух тысяч, по несколько
        # десятков мс каждая) — `shutdown()` не дождался бы конца за отведённые
        # 3 секунды, и поток оказался бы уничтожен всё ещё запущенным.
        with self._queue.mutex:
            self._queue.queue.clear()
        self._queue.put(None)

    def run(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                break
            cx, cz, tile, moon, colors_key, overrides = item
            geo = self._geo.get(tile, moon)
            if geo is None:
                base = QImage(BASE_RES, BASE_RES, QImage.Format.Format_RGB888)
                base.fill(QColor(*_base_color(moon, overrides)))
            else:
                base = _render_cell_base(geo, moon, cx, cz, overrides)
            self.tileReady.emit((cx, cz, colors_key), _build_mip_chain(base))


class DuckyMapRenderer(QObject):
    """Собирает `render_map()` из уже отрендеренных ячеек; недостающие
    ставит в очередь фонового потока и уведомляет о готовности через
    `changed` — вызывающая сторона (ScreenWidget) перерисовывается по нему."""

    changed = pyqtSignal()

    def __init__(self, layout: WorldLayout | None = None, tiles_dir: str | None = None,
                 parent: QObject | None = None):
        super().__init__(parent)
        self._layout = layout if layout is not None else load_world_layout()
        self._img_cache: OrderedDict[tuple, list[QImage]] = OrderedDict()
        self._pending: set[tuple] = set()
        self._worker = _TileWorker(tiles_dir or TILES_DIR, self)
        self._worker.tileReady.connect(self._on_tile_ready)
        self._worker.start()

    def shutdown(self) -> None:
        self._worker.stop()
        self._worker.wait(3000)

    def _on_tile_ready(self, key: tuple, chain: list[QImage]) -> None:
        self._pending.discard(key)
        self._img_cache[key] = chain
        if len(self._img_cache) > _IMG_CACHE_LIMIT:
            self._img_cache.popitem(last=False)
        self.changed.emit()

    @staticmethod
    def _colors_key(overrides: dict | None):
        if not overrides:
            return None
        return tuple(sorted((k, tuple(v)) for k, v in overrides.items()))

    def _cached(self, key: tuple) -> list[QImage] | None:
        chain = self._img_cache.get(key)
        if chain is not None:
            self._img_cache.move_to_end(key)
        return chain

    def _request(self, cx: int, cz: int, cell: Cell, colors_key,
                overrides: dict | None) -> None:
        key = (cx, cz, colors_key)
        if key in self._img_cache or key in self._pending:
            return
        self._pending.add(key)
        self._worker.request(cx, cz, cell.tile, is_moon_tile(cell.tile), colors_key, overrides)

    def render_map(self, w: int, h: int, map_x: float, map_y: float, zoom: float,
                   overrides: dict | None = None) -> QImage:
        """Карта в QImage размером w×h, центрированная на (map_x, map_y).

        Не блокирует поток вызывающего: ячейки без готового растра рисуются
        сплошным базовым цветом и ставятся в очередь фонового рендера —
        готовый растр появится на одном из следующих кадров через `changed`.
        """
        if w <= 0 or h <= 0:
            return QImage(1, 1, QImage.Format.Format_RGB888)
        mpp = MAP_WORLD_SCALE * zoom_to_km(zoom) / min(w, h)
        half_w, half_h = w / 2.0, h / 2.0
        x0 = map_x - half_w * mpp
        x1 = map_x + half_w * mpp
        z0 = map_y - half_h * mpp
        z1 = map_y + half_h * mpp

        img = QImage(w, h, QImage.Format.Format_RGB888)
        img.fill(QColor(*_base_color(False, overrides)))

        c0 = int(math.floor((x0 + CHUNK / 2) / CHUNK))
        c1 = int(math.floor((x1 + CHUNK / 2) / CHUNK))
        r0 = int(math.floor((z0 + CHUNK / 2) / CHUNK))
        r1 = int(math.floor((z1 + CHUNK / 2) / CHUNK))

        target_px = CHUNK / mpp
        colors_key = self._colors_key(overrides)

        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        for cz in range(r0, r1 + 1):
            for cx in range(c0, c1 + 1):
                cell = self._layout.get(cx, cz)
                if cell is None:
                    continue
                key = (cx, cz, colors_key)
                chain = self._cached(key)
                w0 = cx * CHUNK - CHUNK / 2
                h0 = cz * CHUNK - CHUNK / 2
                sx0 = (w0 - x0) / mpp
                sy0 = (z1 - (h0 + CHUNK)) / mpp
                dest = QRectF(sx0, sy0, CHUNK / mpp, CHUNK / mpp)
                if chain is not None:
                    p.drawImage(dest, _select_mip(chain, target_px))
                else:
                    self._request(cx, cz, cell, colors_key, overrides)
                    p.fillRect(dest, QColor(*_base_color(is_moon_tile(cell.tile), overrides)))
        p.end()
        return img


_singleton: DuckyMapRenderer | None = None


def shutdown_map_renderer() -> None:
    """Останавливает фоновый поток рендера общего рендерера перед выходом
    из приложения (см. `MainWindow.closeEvent`). Без этого поток, ждущий
    запросы в `queue.get()`, уничтожается всё ещё запущенным при разборе
    модуля на выходе интерпретатора — Qt считает это фатальным
    («QThread: Destroyed while thread is still running», abort). Если
    симуляцию ни разу не запускали и рендерер не создавался — ничего не делает."""
    if _singleton is not None:
        _singleton.shutdown()


def get_map_renderer() -> DuckyMapRenderer:
    """Общий на весь процесс рендерer карты: геометрия/раскладка read-only и
    одинаковы для всех симуляторов, а фоновый поток рендера и кэш растров
    должны переживать пересоздание `Simulator` (например, каждый Запуск
    создаёт новые `Simulator` в `SimulatorNetwork.load()` без явного
    завершения старых — общий рендерer не даёт плодить потоки на каждый запуск)."""
    global _singleton
    if _singleton is None:
        _singleton = DuckyMapRenderer()
    return _singleton
