"""Выбор разрешения экрана монитора: ванильные пресеты + кастомные размеры.

Компонент вынесен из `MonitorDock` (см. `src/modules/monitor_dock.py`),
чтобы те же элементы управления размером можно было использовать и в
панели мониторов (`src/modules/monitor_panel_dock.py`).
"""

import json

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QWidget,
)

from src.i18n import t
from src.ui.app_icons import app_icon
from src.ui.dialogs.add_screen_size_dialog import AddScreenSizeDialog
from src.ui.settings import get_settings

BLOCK_PX = 32
SIZE_PRESETS: tuple[tuple[int, int], ...] = (
    (1, 1), (2, 1), (2, 2), (3, 1), (3, 2), (3, 3), (5, 3), (8, 6), (9, 5),
)
DEFAULT_PRESET = (3, 3)
# Элементы `combo` хранят в itemData четвёрку (blocks_w, blocks_h,
# width_px, height_px) — и физический размер в блоках, и пиксельное
# разрешение отдельно, т.к. у кастомных (модовых) экранов они не обязаны
# совпадать в ванильной пропорции ×BLOCK_PX (см. AddScreenSizeDialog).
# `selected_size()` использует только последнюю пару (width_px, height_px) —
# это единственное, что важно для превью/симуляции; блоки — чисто
# информационная часть подписи в комбобоксе.
VANILLA_ITEMS = frozenset(
    (blocks_w, blocks_h, blocks_w * BLOCK_PX, blocks_h * BLOCK_PX) for blocks_w, blocks_h in SIZE_PRESETS
)
# Этим множеством `combo` отличает встроенный пункт от кастомного,
# добавленного через AddScreenSizeDialog: у ванильных нет кнопки удаления.
# Кастомные размеры — не свойство проекта (как и сам monitor_size), а
# доступных на этой машине вариантов в целом (как включённые библиотеки,
# LIBRARIES_ENABLED_SETTING в main_window.py) — их добавляют моды, которые
# либо стоят у пользователя, либо нет, независимо от того, какой .lua-проект
# сейчас открыт.
CUSTOM_SIZES_SETTING = "Monitor/custom_sizes"


class MonitorResolutionSelector(QWidget):
    """Комбобокс разрешения экрана с кнопками добавления/удаления кастомных
    (модовых) размеров.

    Пресеты ванильных блочных экранов (1 блок = 32px) перечислены в
    `SIZE_PRESETS`, их разрешение вычисляется умножением на `BLOCK_PX` и
    защищено от удаления (`VANILLA_ITEMS`). Кастомные размеры хранятся
    machine-wide в QSettings (`CUSTOM_SIZES_SETTING`) в виде JSON-списка
    четвёрок [blocks_w, blocks_h, width_px, height_px]; их добавляют через
    `AddScreenSizeDialog` и удаляют кнопкой «−» с подтверждением.

    Сигналы:
    * `sizeChanged(width, height)` — выбран новый пиксельный размер (и при
      ручном выборе, и при программных `set_size`/`load_size`/`refresh_custom_sizes`,
      если он изменился);
    * `customSizesChanged()` — список кастомных размеров изменён (добавлен
      или удалён пользователем); `refresh_custom_sizes` его не эмитит.
    """

    sizeChanged = pyqtSignal(int, int)
    customSizesChanged = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.combo = QComboBox(self)
        self._populate_items(self._load_custom_sizes())
        self.combo.setCurrentIndex(self._default_index())
        self.combo.currentIndexChanged.connect(self._on_combo_changed)
        layout.addWidget(self.combo)

        self.add_size_button = QPushButton(self)
        self.add_size_button.setIcon(app_icon("add"))
        self.add_size_button.setFixedWidth(28)
        self.add_size_button.setToolTip(t("monitor.add_size_tooltip"))
        self.add_size_button.clicked.connect(self._on_add_size_clicked)
        layout.addWidget(self.add_size_button)

        self.delete_size_button = QPushButton(self)
        self.delete_size_button.setIcon(app_icon("delete"))
        self.delete_size_button.setFixedWidth(28)
        self.delete_size_button.setToolTip(t("monitor.delete_size_tooltip"))
        self.delete_size_button.clicked.connect(self._on_delete_size_clicked)
        layout.addWidget(self.delete_size_button)

        layout.addStretch()
        self._update_delete_button()

    # ---- выбор размера ----
    def selected_size(self) -> tuple[int, int]:
        """Пиксельное разрешение текущего выбранного пункта — единственное,
        что нужно превью/симуляции (см. VANILLA_ITEMS про формат itemData)."""
        data = self.combo.currentData()
        if data is None:
            width_px, height_px = DEFAULT_PRESET[0] * BLOCK_PX, DEFAULT_PRESET[1] * BLOCK_PX
            return width_px, height_px
        return data[2], data[3]

    def set_size(self, width: int, height: int, *, emit: bool = True) -> None:
        """Программно выбирает размер по пиксельному разрешению. Если такого
        пункта нет (например, кастомный размер удалён или проект сохранён с
        другим набором пресетов) — откатывается на `DEFAULT_PRESET`."""
        index = self._find_index(width, height)
        if index < 0:
            index = self._default_index()
        self._select_index(index, emit=emit)

    def load_size(self, size: list[int] | None, *, emit: bool = True) -> None:
        """Восстанавливает размер, сохранённый в проекте (`Project.monitor_size`,
        `None` — не задан). В проекте хранится только пиксельная пара
        (width, height), поэтому ищем пункт по последней паре itemData, а не по
        всей четвёрке; если несколько пунктов дают одно разрешение при разных
        блоках, выбирается первый подходящий. Неизвестное значение откатывается
        на `DEFAULT_PRESET`."""
        index = -1
        target = tuple(size) if size else None
        if target is not None and len(target) >= 2:
            index = self._find_index(target[0], target[1])
        if index < 0:
            index = self._default_index()
        self._select_index(index, emit=emit)

    def _select_index(self, index: int, *, emit: bool) -> None:
        self.combo.blockSignals(True)
        self.combo.setCurrentIndex(index)
        self.combo.blockSignals(False)
        self._update_delete_button()
        if emit:
            width, height = self.selected_size()
            self.sizeChanged.emit(width, height)

    def _on_combo_changed(self, _index: int = 0) -> None:
        self._update_delete_button()
        width, height = self.selected_size()
        self.sizeChanged.emit(width, height)

    def _default_index(self) -> int:
        return SIZE_PRESETS.index(DEFAULT_PRESET)

    def _find_index(self, width: int, height: int) -> int:
        target = (width, height)
        for i in range(self.combo.count()):
            data = self.combo.itemData(i)
            if data is not None and (data[2], data[3]) == target:
                return i
        return -1

    # ---- кастомные (модовые) размеры экрана — machine-wide, не per-project ----
    def _load_custom_sizes(self) -> list[tuple[int, int, int, int]]:
        raw = get_settings().value(CUSTOM_SIZES_SETTING, "")
        if not raw:
            return []
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return []
        if not isinstance(parsed, list):
            return []
        sizes: list[tuple[int, int, int, int]] = []
        for entry in parsed:
            # len == 4: (blocks_w, blocks_h, width_px, height_px). Записи из
            # старого формата (пара [width_px, height_px], до появления
            # отдельного поля блоков) молча пропускаются — без известного
            # блочного размера их не восстановить корректно, а восстанавливать
            # с фиктивными блоками означало бы тихо подменить то, что ввёл
            # пользователь.
            if (
                isinstance(entry, list)
                and len(entry) == 4
                and all(isinstance(v, int) and v > 0 for v in entry)
            ):
                sizes.append((entry[0], entry[1], entry[2], entry[3]))
        return sizes

    def _save_custom_sizes(self, sizes: list[tuple[int, int, int, int]]) -> None:
        settings = get_settings()
        if sizes:
            settings.setValue(CUSTOM_SIZES_SETTING, json.dumps([list(size) for size in sizes]))
        else:
            settings.remove(CUSTOM_SIZES_SETTING)

    def custom_sizes(self) -> list[tuple[int, int, int, int]]:
        """Кастомные размеры, сейчас присутствующие в комбобоксе (без ванильных)."""
        sizes: list[tuple[int, int, int, int]] = []
        for i in range(self.combo.count()):
            data = self.combo.itemData(i)
            if data is not None and data not in VANILLA_ITEMS:
                sizes.append(data)
        return sizes

    def _add_custom_size_item(self, blocks_w: int, blocks_h: int, width_px: int, height_px: int) -> int:
        label = t("monitor.custom_size_label", blocks_w=blocks_w, blocks_h=blocks_h, width=width_px, height=height_px)
        self.combo.addItem(label, (blocks_w, blocks_h, width_px, height_px))
        return self.combo.count() - 1

    def _populate_items(self, custom_sizes: list[tuple[int, int, int, int]]) -> None:
        for blocks_w, blocks_h in SIZE_PRESETS:
            width_px, height_px = blocks_w * BLOCK_PX, blocks_h * BLOCK_PX
            self.combo.addItem(
                f"{blocks_w}×{blocks_h}  ({width_px}×{height_px})", (blocks_w, blocks_h, width_px, height_px)
            )
        for blocks_w, blocks_h, width_px, height_px in custom_sizes:
            self._add_custom_size_item(blocks_w, blocks_h, width_px, height_px)

    def _rebuild_combo(self, custom_sizes: list[tuple[int, int, int, int]]) -> None:
        self.combo.clear()
        self._populate_items(custom_sizes)

    def refresh_custom_sizes(self) -> None:
        """Перечитывает кастомные размеры из QSettings и пересобирает комбобокс,
        сохраняя текущее пиксельное разрешение. Если выбранный кастомный размер
        исчез — откатывается на `DEFAULT_PRESET` и эмитит `sizeChanged`;
        `customSizesChanged` при этом не эмитится (список изменился не через
        этот виджет)."""
        current = self.selected_size()
        custom_sizes = self._load_custom_sizes()
        self.combo.blockSignals(True)
        self._rebuild_combo(custom_sizes)
        index = self._find_index(*current)
        if index < 0:
            index = self._default_index()
        self.combo.setCurrentIndex(index)
        self.combo.blockSignals(False)
        self._update_delete_button()
        new_size = self.selected_size()
        if new_size != current:
            self.sizeChanged.emit(*new_size)

    def _on_add_size_clicked(self) -> None:
        dialog = AddScreenSizeDialog(self)
        if not dialog.exec():
            return
        blocks_w, blocks_h = dialog.blocks()
        width_px, height_px = dialog.resolution_px()
        new_item = (blocks_w, blocks_h, width_px, height_px)
        for i in range(self.combo.count()):
            if self.combo.itemData(i) == new_item:
                QMessageBox.information(
                    self, t("dialog.add_screen_size.title"), t("msg.screen_size_exists")
                )
                self._select_index(i, emit=self.combo.currentIndex() != i)
                return
        index = self._add_custom_size_item(blocks_w, blocks_h, width_px, height_px)
        self._save_custom_sizes(self.custom_sizes())
        self._select_index(index, emit=True)
        self.customSizesChanged.emit()

    def _on_delete_size_clicked(self) -> None:
        index = self.combo.currentIndex()
        if index < 0:
            return
        data = self.combo.itemData(index)
        if data in VANILLA_ITEMS:
            return
        blocks_w, blocks_h, width_px, height_px = data
        answer = QMessageBox.question(
            self,
            t("msg.delete_screen_size.title"),
            t("msg.delete_screen_size.question", size=f"{blocks_w}×{blocks_h} ({width_px}×{height_px})"),
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.combo.blockSignals(True)
        self.combo.removeItem(index)
        self.combo.setCurrentIndex(self._default_index())
        self.combo.blockSignals(False)
        self._save_custom_sizes(self.custom_sizes())
        self._on_combo_changed()
        self.customSizesChanged.emit()

    def _update_delete_button(self) -> None:
        data = self.combo.currentData()
        self.delete_size_button.setEnabled(data is not None and data not in VANILLA_ITEMS)
