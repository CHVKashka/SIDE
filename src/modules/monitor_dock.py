import json

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from src.i18n import t
from src.modules.input_dock import CHANNEL_COUNT
from src.ui.app_icons import app_icon
from src.ui.dialogs.add_screen_size_dialog import AddScreenSizeDialog
from src.ui.settings import get_settings
from src.ui.theme.theme_manager import load_active_theme
from src.ui.widgets.base_dock_widget import BaseDockWidget
from src.ui.widgets.screen_widget import ScreenWidget
from src.ui.widgets.slider_widget import SliderWidget

BLOCK_PX = 32
SIZE_PRESETS: tuple[tuple[int, int], ...] = (
    (1, 1), (2, 1), (2, 2), (3, 1), (3, 2), (3, 3), (5, 3), (8, 6), (9, 5),
)
DEFAULT_PRESET = (3, 3)
# Элементы `size_combo` хранят в itemData четвёрку (blocks_w, blocks_h,
# width_px, height_px) — и физический размер в блоках, и пиксельное
# разрешение отдельно, т.к. у кастомных (модовых) экранов они не обязаны
# совпадать в ванильной пропорции ×BLOCK_PX (см. AddScreenSizeDialog).
# `selected_size()` использует только последнюю пару (width_px, height_px) —
# это единственное, что важно для превью/симуляции; блоки — чисто
# информационная часть подписи в комбобоксе.
VANILLA_ITEMS = frozenset(
    (blocks_w, blocks_h, blocks_w * BLOCK_PX, blocks_h * BLOCK_PX) for blocks_w, blocks_h in SIZE_PRESETS
)
# Этим множеством `size_combo` отличает встроенный пункт от кастомного,
# добавленного через AddScreenSizeDialog: у ванильных нет кнопки удаления
# (см. _update_delete_size_button/_on_delete_size_clicked).
# Кастомные размеры — не свойство проекта (как и сам monitor_size), а
# доступных на этой машине вариантов в целом (как включённые библиотеки,
# LIBRARIES_ENABLED_SETTING в main_window.py) — их добавляют моды, которые
# либо стоят у пользователя, либо нет, независимо от того, какой .lua-проект
# сейчас открыт.
CUSTOM_SIZES_SETTING = "Monitor/custom_sizes"

DEFAULT_PRIMARY_CHANNELS = (1, 2)
DEFAULT_SECONDARY_CHANNELS = (3, 4)
DEFAULT_BROADCAST_CHANNELS = (5, 6)
# Каналы «нажатие» — булево пространство номеров, отдельное от X/Y (те —
# числовые каналы), поэтому 1/2 здесь не конфликтуют с DEFAULT_PRIMARY/
# SECONDARY_CHANNELS выше (см. InputDock.is_bool_channel_free).
DEFAULT_PRIMARY_PUSH_CHANNEL = 1
DEFAULT_SECONDARY_PUSH_CHANNEL = 2


class MonitorDock(BaseDockWidget):
    """Док-окно монитора — превью экрана Stormworks-микроконтроллера (`screen.*`).

    Экран уложен в `SliderWidget` (`src/ui/widgets/slider_widget.py`): сам
    превью-виджет — постоянный основной контент, занимающий всё доступное
    место дока, а зум/размер/настройки тачскрина собраны в одну панель под
    ним, свёрнутую по умолчанию (ручка «▾ Настройки»/«▴ Настройки» под
    экраном) — так настройки не отъедают место у превью, пока не понадобились.

    Размер монитора выбирается из стандартных блочных размеров игры
    (1 блок = 32px) и применяется к следующему запуску симуляции.
    Превью можно масштабировать независимо от размера дока (кнопки в
    развёрнутой панели или `Ctrl+колесо` прямо на экране в любом состоянии
    панели).

    В панели — настройки тачскрин-эмуляции: клик по превью (ЛКМ) шлёт
    XY нажатия в выбранные каналы InputDock (см. `attach_input_dock`),
    ПКМ — во второй набор каналов («второе нажатие», доступно только при
    включённом первом). Координаты — от левого верхнего угла экрана,
    сбрасываются в 0 при отпускании кнопки; перетаскивание не отслеживается,
    важен только момент нажатия/отпускания.

    Третий спинбокс в каждой из этих двух строк («P:») — булев канал
    «нажатие»: `true`, пока зажата кнопка мыши на превью, `false` иначе
    (отдельное пространство номеров каналов от X/Y — как input.getBool/
    input.getNumber в самой игре, см. `InputDock.is_bool_channel_free`/
    `configure_touchscreen_push`).

    Каналы X/Y/P можно менять всегда (не только при включённом тачскрине) —
    конфликт с уже занятым каналом не откатывает спинбокс, а блокирует
    галочку включения этой строки и подсвечивает конфликтующую подпись
    («X:»/«Y:»/«P:») цветом ошибки; строка «Второе нажатие» дополнительно
    целиком заблокирована, пока не включён основной тачскрин.

    Строка «Транслировать размер экрана» — независимая третья пара
    каналов (та же логика конфликтов, всегда разблокирована) — держит в
    выбранных X/Y каналах текущую ширину/высоту экрана в пикселях,
    обновляясь при смене пресета размера.

    Смена размера в `size_combo` применяется «на горячую»: и к превью
    (сразу), и к уже запущенной симуляции, если она есть (см.
    `sizeChanged` -> `MainWindow._on_monitor_size_changed` ->
    `SimulatorNetwork.set_screen_size` — без пересоздания сети/скриптов).
    Размер общий на весь проект (не привязан к конкретному файлу — как
    `custom_palette`, а не как `TouchscreenConfig`): физический размер
    экрана в технике не зависит от того, какой lua-скрипт сейчас открыт.

    Кроме стандартных блочных пресетов, `size_combo` умеет хранить
    кастомные размеры (для модов, добавляющих нестандартные экраны) —
    кнопка «+» справа от комбобокса открывает `AddScreenSizeDialog`, где
    физический размер в блоках и пиксельное разрешение задаются двумя
    независимыми парами полей (у модового экрана они не обязаны совпадать
    в пропорции ×BLOCK_PX, как у ванильных — например, 2×2 блока физически,
    но разрешение в разы выше блочного эквивалента). Кнопка «−» удаляет
    текущий выбранный кастомный размер (заблокирована для ванильных
    пресетов — их четвёрки перечислены в `VANILLA_ITEMS` и защищены от
    удаления). Кастомные размеры хранятся machine-wide в `QSettings`
    (`CUSTOM_SIZES_SETTING`), а не в проекте — как и включённые библиотеки
    в `main_window.py`.
    """

    DEFAULT_AREA = Qt.DockWidgetArea.RightDockWidgetArea

    # Пиксельные width/height нового выбранного размера — испускается и при
    # ручном выборе в комбобоксе, и при программной загрузке (`load_monitor_size`).
    sizeChanged = pyqtSignal(int, int)

    def __init__(self, parent=None):
        self._input_dock = None
        super().__init__(t("dock.monitor.title"), parent)

    def _setup_ui(self) -> None:
        theme = load_active_theme()
        self._conflict_style = f"color: {theme.get('console_error_text', '#FF5555')};"

        self.slider = SliderWidget(t("monitor.settings_toggle"), self.content)
        self.content_layout.addWidget(self.slider, 1)

        self.screen_widget = ScreenWidget(self.slider)
        self.slider.set_main_widget(self.screen_widget)
        self.screen_widget.touchPressed.connect(self._on_touch_pressed)
        self.screen_widget.touchReleased.connect(self._on_touch_released)

        # Зум/размер/тачскрин собраны в одну панель, которую SliderWidget
        # держит свёрнутой по умолчанию — сама панель не знает про сворачивание,
        # просто обычный QWidget с обычным layout'ом внутри.
        settings_panel = QWidget(self.slider)
        settings_layout = QVBoxLayout(settings_panel)
        settings_layout.setContentsMargins(0, 0, 0, 0)

        zoom_row = QHBoxLayout()
        zoom_row.addStretch()

        zoom_out_button = QPushButton("−", settings_panel)
        zoom_out_button.setFixedWidth(28)
        zoom_row.addWidget(zoom_out_button)

        self.zoom_label = QLabel("100%", settings_panel)
        self.zoom_label.setFixedWidth(40)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        zoom_row.addWidget(self.zoom_label)

        zoom_in_button = QPushButton("+", settings_panel)
        zoom_in_button.setFixedWidth(28)
        zoom_row.addWidget(zoom_in_button)

        settings_layout.addLayout(zoom_row)

        zoom_out_button.clicked.connect(self.screen_widget.zoom_out)
        zoom_in_button.clicked.connect(self.screen_widget.zoom_in)
        self.screen_widget.zoomChanged.connect(lambda percent: self.zoom_label.setText(f"{percent}%"))

        size_row = QHBoxLayout()
        size_row.addWidget(QLabel(t("monitor.size_label"), settings_panel))
        self.size_combo = QComboBox(settings_panel)
        for blocks_w, blocks_h in SIZE_PRESETS:
            width_px, height_px = blocks_w * BLOCK_PX, blocks_h * BLOCK_PX
            self.size_combo.addItem(
                f"{blocks_w}×{blocks_h}  ({width_px}×{height_px})", (blocks_w, blocks_h, width_px, height_px)
            )
        for blocks_w, blocks_h, width_px, height_px in self._load_custom_sizes():
            self._add_custom_size_item(blocks_w, blocks_h, width_px, height_px)
        self.size_combo.setCurrentIndex(SIZE_PRESETS.index(DEFAULT_PRESET))
        self.size_combo.currentIndexChanged.connect(self._on_size_changed)
        size_row.addWidget(self.size_combo)

        self.add_size_button = QPushButton(settings_panel)
        self.add_size_button.setIcon(app_icon("add"))
        self.add_size_button.setFixedWidth(28)
        self.add_size_button.setToolTip(t("monitor.add_size_tooltip"))
        self.add_size_button.clicked.connect(self._on_add_size_clicked)
        size_row.addWidget(self.add_size_button)

        self.delete_size_button = QPushButton(settings_panel)
        self.delete_size_button.setIcon(app_icon("delete"))
        self.delete_size_button.setFixedWidth(28)
        self.delete_size_button.setToolTip(t("monitor.delete_size_tooltip"))
        self.delete_size_button.clicked.connect(self._on_delete_size_clicked)
        size_row.addWidget(self.delete_size_button)

        size_row.addStretch()
        settings_layout.addLayout(size_row)
        self._update_delete_size_button()

        # Грид вместо отдельных QHBoxLayout на строку — так все спинбоксы и
        # подписи «X:»/«Y:» выравниваются по одним и тем же столбцам, даже
        # если текст галочек в разных строках разной длины.
        touch_grid = QGridLayout()
        touch_grid.setHorizontalSpacing(10)
        touch_grid.setVerticalSpacing(6)

        self._touch_checkbox = QCheckBox(t("monitor.touchscreen_label"), settings_panel)
        self._touch_x_label = QLabel("X:", settings_panel)
        self._touch_x_spin = self._make_channel_spin(DEFAULT_PRIMARY_CHANNELS[0], settings_panel)
        self._touch_y_label = QLabel("Y:", settings_panel)
        self._touch_y_spin = self._make_channel_spin(DEFAULT_PRIMARY_CHANNELS[1], settings_panel)
        self._touch_push_label = QLabel("P:", settings_panel)
        self._touch_push_label.setToolTip(t("monitor.touch_push_tooltip"))
        self._touch_push_spin = self._make_channel_spin(DEFAULT_PRIMARY_PUSH_CHANNEL, settings_panel)
        self._touch_push_spin.setToolTip(t("monitor.touch_push_tooltip"))
        touch_grid.addWidget(self._touch_checkbox, 0, 0)
        touch_grid.addWidget(self._touch_x_label, 0, 1)
        touch_grid.addWidget(self._touch_x_spin, 0, 2)
        touch_grid.addWidget(self._touch_y_label, 0, 3)
        touch_grid.addWidget(self._touch_y_spin, 0, 4)
        touch_grid.addWidget(self._touch_push_label, 0, 5)
        touch_grid.addWidget(self._touch_push_spin, 0, 6)

        self._touch2_checkbox = QCheckBox(t("monitor.second_touch_label"), settings_panel)
        self._touch2_x_label = QLabel("X:", settings_panel)
        self._touch2_x_spin = self._make_channel_spin(DEFAULT_SECONDARY_CHANNELS[0], settings_panel)
        self._touch2_y_label = QLabel("Y:", settings_panel)
        self._touch2_y_spin = self._make_channel_spin(DEFAULT_SECONDARY_CHANNELS[1], settings_panel)
        self._touch2_push_label = QLabel("P:", settings_panel)
        self._touch2_push_label.setToolTip(t("monitor.touch_push_tooltip"))
        self._touch2_push_spin = self._make_channel_spin(DEFAULT_SECONDARY_PUSH_CHANNEL, settings_panel)
        self._touch2_push_spin.setToolTip(t("monitor.touch_push_tooltip"))
        touch_grid.addWidget(self._touch2_checkbox, 1, 0)
        touch_grid.addWidget(self._touch2_x_label, 1, 1)
        touch_grid.addWidget(self._touch2_x_spin, 1, 2)
        touch_grid.addWidget(self._touch2_y_label, 1, 3)
        touch_grid.addWidget(self._touch2_y_spin, 1, 4)
        touch_grid.addWidget(self._touch2_push_label, 1, 5)
        touch_grid.addWidget(self._touch2_push_spin, 1, 6)

        self._broadcast_checkbox = QCheckBox(t("monitor.broadcast_screen_size_label"), settings_panel)
        self._broadcast_x_label = QLabel("X:", settings_panel)
        self._broadcast_x_spin = self._make_channel_spin(DEFAULT_BROADCAST_CHANNELS[0], settings_panel)
        self._broadcast_y_label = QLabel("Y:", settings_panel)
        self._broadcast_y_spin = self._make_channel_spin(DEFAULT_BROADCAST_CHANNELS[1], settings_panel)
        touch_grid.addWidget(self._broadcast_checkbox, 2, 0)
        touch_grid.addWidget(self._broadcast_x_label, 2, 1)
        touch_grid.addWidget(self._broadcast_x_spin, 2, 2)
        touch_grid.addWidget(self._broadcast_y_label, 2, 3)
        touch_grid.addWidget(self._broadcast_y_spin, 2, 4)

        touch_grid.setColumnStretch(7, 1)
        settings_layout.addLayout(touch_grid)

        self._touch_checkbox.toggled.connect(self._on_touch_settings_changed)
        self._touch_x_spin.valueChanged.connect(self._on_touch_settings_changed)
        self._touch_y_spin.valueChanged.connect(self._on_touch_settings_changed)
        self._touch_push_spin.valueChanged.connect(self._on_touch_settings_changed)
        self._touch2_checkbox.toggled.connect(self._on_touch_settings_changed)
        self._touch2_x_spin.valueChanged.connect(self._on_touch_settings_changed)
        self._touch2_y_spin.valueChanged.connect(self._on_touch_settings_changed)
        self._touch2_push_spin.valueChanged.connect(self._on_touch_settings_changed)
        self._broadcast_checkbox.toggled.connect(self._on_touch_settings_changed)
        self._broadcast_x_spin.valueChanged.connect(self._on_touch_settings_changed)
        self._broadcast_y_spin.valueChanged.connect(self._on_touch_settings_changed)

        self.slider.set_panel_widget(settings_panel)
        # allow_compact() из BaseDockWidget.__init__ ужимает только прямых
        # потомков self.content — теперь это только сам SliderWidget, а
        # кнопки/спинбоксы/комбобокс живут внутри его панели. Применяем те
        # же правила сжатия отдельно к панели, чтобы узкий док по-прежнему
        # не ломал вёрстку настроек.
        self.allow_compact(root=settings_panel)

        self._revalidate_and_apply()
        self._on_size_changed()

    def _make_channel_spin(self, value: int, parent: QWidget) -> QSpinBox:
        spin = QSpinBox(parent)
        spin.setRange(1, CHANNEL_COUNT)
        spin.setValue(value)
        spin.setFixedWidth(56)
        return spin

    def selected_size(self) -> tuple[int, int]:
        """Пиксельное разрешение текущего выбранного пункта — единственное,
        что нужно превью/симуляции (см. VANILLA_ITEMS про формат itemData)."""
        _blocks_w, _blocks_h, width_px, height_px = self.size_combo.currentData()
        return width_px, height_px

    def _on_size_changed(self, _index: int = 0) -> None:
        width, height = self.selected_size()
        self.screen_widget.update_screen([], width, height)
        self._push_broadcast_screen_size()
        self.sizeChanged.emit(width, height)
        self._update_delete_size_button()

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

    def _custom_sizes_from_combo(self) -> list[tuple[int, int, int, int]]:
        sizes = []
        for i in range(self.size_combo.count()):
            data = self.size_combo.itemData(i)
            if data not in VANILLA_ITEMS:
                sizes.append(data)
        return sizes

    def _add_custom_size_item(self, blocks_w: int, blocks_h: int, width_px: int, height_px: int) -> int:
        label = t("monitor.custom_size_label", blocks_w=blocks_w, blocks_h=blocks_h, width=width_px, height=height_px)
        self.size_combo.addItem(label, (blocks_w, blocks_h, width_px, height_px))
        return self.size_combo.count() - 1

    def _on_add_size_clicked(self) -> None:
        dialog = AddScreenSizeDialog(self)
        if not dialog.exec():
            return
        blocks_w, blocks_h = dialog.blocks()
        width_px, height_px = dialog.resolution_px()
        new_item = (blocks_w, blocks_h, width_px, height_px)
        for i in range(self.size_combo.count()):
            if self.size_combo.itemData(i) == new_item:
                QMessageBox.information(
                    self, t("dialog.add_screen_size.title"), t("msg.screen_size_exists")
                )
                self.size_combo.setCurrentIndex(i)
                return
        index = self._add_custom_size_item(blocks_w, blocks_h, width_px, height_px)
        self._save_custom_sizes(self._custom_sizes_from_combo())
        self.size_combo.setCurrentIndex(index)

    def _on_delete_size_clicked(self) -> None:
        index = self.size_combo.currentIndex()
        if index < 0:
            return
        data = self.size_combo.itemData(index)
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
        self.size_combo.blockSignals(True)
        self.size_combo.removeItem(index)
        self.size_combo.setCurrentIndex(SIZE_PRESETS.index(DEFAULT_PRESET))
        self.size_combo.blockSignals(False)
        self._save_custom_sizes(self._custom_sizes_from_combo())
        self._on_size_changed()

    def _update_delete_size_button(self) -> None:
        data = self.size_combo.currentData()
        self.delete_size_button.setEnabled(data is not None and data not in VANILLA_ITEMS)

    # ---- загрузка/сохранение размера (project-wide, не per-file) ----
    def monitor_size_state(self) -> list[int]:
        width, height = self.selected_size()
        return [width, height]

    def load_monitor_size(self, size: list[int] | None) -> None:
        """Восстанавливает размер, сохранённый в проекте (`Project.monitor_size`,
        `None` — не задан, свежий/старый проект без сохранённого размера).
        В проекте хранится только пиксельное (width, height) — физический
        размер в блоках для превью/симуляции не важен (см. selected_size),
        поэтому ищем пункт `size_combo` по последней паре его itemData,
        а не по всей четвёрке. Если несколько пунктов дают одно и то же
        разрешение при разных блоках (совпадение, которое можно нарочно
        подстроить через AddScreenSizeDialog) — выбирается первый подходящий,
        на рендер это не влияет. Сохранённое значение, не найденное ни у
        одного пункта (правка вручную в project.json, версия с другим
        набором пресетов, или удалённый с тех пор кастомный размер),
        откатывается на `DEFAULT_PRESET`."""
        target = tuple(size) if size else None
        index = -1
        if target is not None:
            for i in range(self.size_combo.count()):
                data = self.size_combo.itemData(i)
                if (data[2], data[3]) == target:
                    index = i
                    break
        if index < 0:
            index = SIZE_PRESETS.index(DEFAULT_PRESET)
        self.size_combo.blockSignals(True)
        self.size_combo.setCurrentIndex(index)
        self.size_combo.blockSignals(False)
        self._on_size_changed()

    # ---- привязка к InputDock ----
    def attach_input_dock(self, input_dock) -> None:
        self._input_dock = input_dock
        self._revalidate_and_apply()

    def _on_touch_settings_changed(self, *_args) -> None:
        self._revalidate_and_apply()

    def _revalidate_and_apply(self) -> None:
        """Полный пересчёт всех строк тачскрина сверху вниз: применённые
        каналы primary должны быть актуальны ДО проверки конфликтов
        secondary (иначе секундная строка сверялась бы с уже устаревшими
        каналами первой), и то же самое для трансляции размера экрана."""
        if self._input_dock is None:
            return
        self._sync_row(
            "primary", self._touch_checkbox, self._touch_x_spin, self._touch_y_spin,
            self._touch_x_label, self._touch_y_label, prerequisite_enabled=True,
            push_spin=self._touch_push_spin, push_label=self._touch_push_label,
        )
        self._sync_row(
            "secondary", self._touch2_checkbox, self._touch2_x_spin, self._touch2_y_spin,
            self._touch2_x_label, self._touch2_y_label, prerequisite_enabled=self._touch_checkbox.isChecked(),
            push_spin=self._touch2_push_spin, push_label=self._touch2_push_label,
        )
        self._sync_row(
            "broadcast", self._broadcast_checkbox, self._broadcast_x_spin, self._broadcast_y_spin,
            self._broadcast_x_label, self._broadcast_y_label, prerequisite_enabled=True,
        )
        self._push_broadcast_screen_size()

    def _push_broadcast_screen_size(self) -> None:
        """Заносит текущий размер экрана (в пикселях) в каналы трансляции —
        в отличие от тач-каналов, значение держится постоянно, а не
        сбрасывается по отпусканию кнопки."""
        if self._input_dock is None or not self._broadcast_checkbox.isChecked():
            return
        width, height = self.selected_size()
        self._input_dock.set_touch_position("broadcast", width, height)

    def _sync_row(
        self,
        slot: str,
        checkbox: QCheckBox,
        x_spin: QSpinBox,
        y_spin: QSpinBox,
        x_label: QLabel,
        y_label: QLabel,
        *,
        prerequisite_enabled: bool,
        push_spin: QSpinBox | None = None,
        push_label: QLabel | None = None,
    ) -> None:
        x_spin.setEnabled(prerequisite_enabled)
        y_spin.setEnabled(prerequisite_enabled)
        if push_spin is not None:
            push_spin.setEnabled(prerequisite_enabled)
        if not prerequisite_enabled:
            checkbox.setEnabled(False)
            self._set_checked_silently(checkbox, False)
            x_label.setStyleSheet("")
            y_label.setStyleSheet("")
            if push_label is not None:
                push_label.setStyleSheet("")
            self._input_dock.configure_touchscreen_slot(slot, None)
            if push_spin is not None:
                self._input_dock.configure_touchscreen_push(slot, None)
            return

        x_channel = x_spin.value()
        y_channel = y_spin.value()
        same_channel = x_channel == y_channel
        x_conflict = same_channel or not self._input_dock.is_channel_free(x_channel, ignore_role=f"{slot}_x")
        y_conflict = same_channel or not self._input_dock.is_channel_free(y_channel, ignore_role=f"{slot}_y")

        push_conflict = False
        push_channel = None
        if push_spin is not None:
            push_channel = push_spin.value()
            push_conflict = not self._input_dock.is_bool_channel_free(push_channel, ignore_role=f"{slot}_push")
            push_label.setStyleSheet(self._conflict_style if push_conflict else "")

        x_label.setStyleSheet(self._conflict_style if x_conflict else "")
        y_label.setStyleSheet(self._conflict_style if y_conflict else "")

        conflict = x_conflict or y_conflict or push_conflict
        checkbox.setEnabled(not conflict)
        if conflict:
            self._set_checked_silently(checkbox, False)

        channels = (x_channel, y_channel) if checkbox.isChecked() else None
        self._input_dock.configure_touchscreen_slot(slot, channels)
        if push_spin is not None:
            self._input_dock.configure_touchscreen_push(slot, push_channel if checkbox.isChecked() else None)

    @staticmethod
    def _set_checked_silently(checkbox: QCheckBox, checked: bool) -> None:
        if checkbox.isChecked() == checked:
            return
        checkbox.blockSignals(True)
        checkbox.setChecked(checked)
        checkbox.blockSignals(False)

    def _slot_active(self, slot: str) -> bool:
        if slot == "primary":
            return self._touch_checkbox.isChecked()
        return self._touch_checkbox.isChecked() and self._touch2_checkbox.isChecked()

    def _on_touch_pressed(self, slot: str, x: float, y: float) -> None:
        if self._input_dock is None or not self._slot_active(slot):
            return
        self._input_dock.set_touch_position(slot, x, y)
        self._input_dock.set_touch_push(slot, True)

    def _on_touch_released(self, slot: str) -> None:
        if self._input_dock is None or not self._slot_active(slot):
            return
        self._input_dock.clear_touch_position(slot)
        self._input_dock.set_touch_push(slot, False)

    # ---- загрузка/сохранение конфигурации (per-file) ----
    def touchscreen_state(self) -> dict:
        return {
            "enabled": self._touch_checkbox.isChecked(),
            "x_channel": self._touch_x_spin.value(),
            "y_channel": self._touch_y_spin.value(),
            "push_channel": self._touch_push_spin.value(),
            "second_enabled": self._touch2_checkbox.isChecked(),
            "second_x_channel": self._touch2_x_spin.value(),
            "second_y_channel": self._touch2_y_spin.value(),
            "second_push_channel": self._touch2_push_spin.value(),
            "broadcast_screen_size": self._broadcast_checkbox.isChecked(),
            "broadcast_x_channel": self._broadcast_x_spin.value(),
            "broadcast_y_channel": self._broadcast_y_spin.value(),
        }

    def load_touchscreen_config(self, config) -> None:
        widgets = (
            self._touch_checkbox, self._touch_x_spin, self._touch_y_spin, self._touch_push_spin,
            self._touch2_checkbox, self._touch2_x_spin, self._touch2_y_spin, self._touch2_push_spin,
            self._broadcast_checkbox, self._broadcast_x_spin, self._broadcast_y_spin,
        )
        for widget in widgets:
            widget.blockSignals(True)
        try:
            self._touch_checkbox.setChecked(config.enabled)
            self._touch_x_spin.setValue(config.x_channel)
            self._touch_y_spin.setValue(config.y_channel)
            self._touch_push_spin.setValue(config.push_channel)
            self._touch2_checkbox.setChecked(config.second_enabled)
            self._touch2_x_spin.setValue(config.second_x_channel)
            self._touch2_y_spin.setValue(config.second_y_channel)
            self._touch2_push_spin.setValue(config.second_push_channel)
            self._broadcast_checkbox.setChecked(config.broadcast_screen_size)
            self._broadcast_x_spin.setValue(config.broadcast_x_channel)
            self._broadcast_y_spin.setValue(config.broadcast_y_channel)
        finally:
            for widget in widgets:
                widget.blockSignals(False)
        # `_revalidate_and_apply` пересоздаёт в InputDock карточки-каналы
        # тачскрина (`configure_touchscreen_slot`/`configure_touchscreen_push`) —
        # в отличие от чекбоксов/спинбоксов выше, эти карточки не были
        # заблокированы через blockSignals и без явного подавления пометили
        # бы файл "не сохранён" сразу при загрузке сохранённого конфига.
        if self._input_dock is not None:
            self._input_dock.set_suppress_edits(True)
        try:
            self._revalidate_and_apply()
        finally:
            if self._input_dock is not None:
                self._input_dock.set_suppress_edits(False)
