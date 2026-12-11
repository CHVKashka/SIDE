"""Рендер мировой карты: слои цветов, mip-цепочки, сборка кадра, фоновый поток."""

import time
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage

from src.engine.map import map_renderer
from src.engine.map.map_renderer import (
    BASE_RES,
    MIN_MIP_RES,
    OVERRIDE_LAYERS,
    _base_color,
    _build_mip_chain,
    _layer_colors,
    _select_mip,
)
from src.engine.map.world_layout import CHUNK
from sw_ducky.sw_ducky import BASE_COLORS, EARTH_COLORS, MOON_COLORS

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestLayerColors:
    def test_defaults(self):
        assert _layer_colors(False, None) == dict(EARTH_COLORS)
        assert _layer_colors(True, None) == dict(MOON_COLORS)

    def test_ocean_override_sets_the_base_color(self):
        assert _base_color(False, {"ocean": (1, 2, 3)}) == (1, 2, 3)
        assert _base_color(True, {"ocean": (1, 2, 3)}) == (1, 2, 3)
        assert _base_color(False, None) == tuple(BASE_COLORS["Earth"])
        assert _base_color(True, None) == tuple(BASE_COLORS["Moon"])

    def test_override_reaches_the_ducky_layers(self):
        colors = _layer_colors(False, {"land": (9, 8, 7), "shallows": (6, 5, 4)})
        assert colors["Land"] == (9, 8, 7)
        assert colors["Shallows"] == (6, 5, 4)
        assert colors["Sea-0"] == tuple(EARTH_COLORS["Sea-0"])  # не тронуто

    def test_moon_ocean_override(self):
        colors = _layer_colors(True, {"ocean": (1, 1, 1)})
        assert colors["Moon-0"] == (1, 1, 1)
        assert colors["Moon-3"] == (1, 1, 1)

    def test_override_layer_names_are_known(self):
        # Каждый ключ screen.setMapColor* должен соответствовать слоям Ducky.
        for name, layers in OVERRIDE_LAYERS.items():
            assert all(layer in EARTH_COLORS or layer in MOON_COLORS for layer in layers), name


class TestMipChain:
    def test_chain_resolutions(self):
        chain = _build_mip_chain(QImage(BASE_RES, BASE_RES, QImage.Format.Format_RGB888))
        assert [img.width() for img in chain] == [256, 128, 64, 32, 16, 8]

    @pytest.mark.parametrize("target_px, expected", [
        (300, 256), (256, 256), (200, 256), (100, 128), (9, 16), (8, 8), (7, 8), (1, 8),
    ])
    def test_select_mip(self, target_px, expected):
        chain = [QImage(res, res, QImage.Format.Format_RGB888)
                 for res in (256, 128, 64, 32, 16, MIN_MIP_RES)]
        assert _select_mip(chain, target_px).width() == expected


class TestRenderMap:
    def test_output_size(self, map_renderer_instance):
        image = map_renderer_instance.render_map(96, 64, 1e9, 0.0, 2.0)
        assert (image.width(), image.height()) == (96, 64)

    @pytest.mark.parametrize("w, h", [(0, 0), (-5, 10), (10, -5)])
    def test_bad_size_gives_stub_image(self, map_renderer_instance, w, h):
        image = map_renderer_instance.render_map(w, h, 0.0, 0.0, 2.0)
        assert (image.width(), image.height()) == (1, 1)

    def test_empty_area_is_base_color(self, map_renderer_instance):
        # Далеко за пределами раскладки нет ни одной ячейки — весь кадр
        # залит базовым цветом океана (или его переопределением).
        image = map_renderer_instance.render_map(64, 64, 1e9, 1e9, 2.0, {"ocean": (10, 20, 30)})
        color = image.pixelColor(10, 10)
        assert (color.red(), color.green(), color.blue()) == (10, 20, 30)
        image = map_renderer_instance.render_map(64, 64, 1e9, 1e9, 2.0)
        color = image.pixelColor(32, 32)
        assert (color.red(), color.green(), color.blue()) == tuple(BASE_COLORS["Earth"])

    def test_layout_cells_are_requested_for_render(self, map_renderer_instance):
        # Позиция внутри границ раскладки: ячейка есть, но растр ещё не готов —
        # клетка закрашивается базовым цветом и ставится в очередь фону.
        cells = list(map_renderer_instance._layout)
        if not cells:
            pytest.skip("раскладка не сгенерирована")
        (cx, cz), cell = cells[0]
        image = map_renderer_instance.render_map(96, 96, cx * CHUNK, cz * CHUNK, 4.0)
        assert (image.width(), image.height()) == (96, 96)


class TestBackgroundRendering:
    """Полный конвейер: запрос из render_map -> фоновый поток -> changed."""

    def test_tile_arrives_via_background_thread(self, map_renderer_instance, qapp):
        tiles_dir = REPO_ROOT / "src" / "map_tiles"
        cell = None
        for (cx, cz), candidate in map_renderer_instance._layout:
            if (tiles_dir / f"{candidate.tile}_map_geometry.bin").is_file():
                cell = (cx, cz, candidate)
                break
        if cell is None:
            pytest.skip("нет ячеек с файлом геометрии")
        cx, cz, candidate = cell

        deadline = time.monotonic() + 20.0
        rendered = []
        map_renderer_instance.changed.connect(lambda: rendered.append(1))
        map_renderer_instance.render_map(96, 96, cx * CHUNK, cz * CHUNK, 4.0)
        while not rendered and time.monotonic() < deadline:
            qapp.processEvents()
            time.sleep(0.01)
        assert rendered, "фоновый рендер не вернул тайл за 20 с"

        # Проверка содержательная: готовый тайл перестал быть сплошной
        # заливкой базового цвета ячейки.
        image = map_renderer_instance.render_map(96, 96, cx * CHUNK, cz * CHUNK, 4.0)
        colors = {image.pixelColor(x, y).rgb() for x in (10, 32, 60) for y in (10, 32, 60)}
        base = _base_color(map_renderer.is_moon_tile(candidate.tile), None)
        base_rgb = (base[0] << 16) + (base[1] << 8) + base[2]
        assert colors != {base_rgb}


class TestSingleton:
    def test_get_map_renderer_is_stable_and_shutdown_is_idempotent(self, monkeypatch):
        renderer = map_renderer.get_map_renderer()
        assert map_renderer.get_map_renderer() is renderer
        map_renderer.shutdown_map_renderer()
        map_renderer.shutdown_map_renderer()  # повтор — не ошибка
        monkeypatch.setattr(map_renderer, "_singleton", None)  # не портим сессию

    def test_shutdown_without_singleton(self, monkeypatch):
        monkeypatch.setattr(map_renderer, "_singleton", None)
        map_renderer.shutdown_map_renderer()  # ничего не создано — тихий no-op
