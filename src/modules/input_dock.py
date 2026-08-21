from PyQt6.QtCore import QEvent, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from src.i18n import t
from src.ui.app_icons import app_icon
from src.ui.widgets.base_dock_widget import BaseDockWidget
from src.ui.widgets.bool_input_widget import BoolInputSettingsDialog, BoolInputWidget
from src.ui.input_sources import BoolSource, NumberSource
from src.ui.widgets.multi_file_select_button import MultiFileSelectButton
from src.ui.widgets.number_input_widget import NumberInputSettingsDialog, NumberInputWidget

CHANNEL_COUNT = 32

# Максимальная задержка (в тиках), которую можно выставить на одной стороне
# (приём здесь, трансляция — см. MAX_CHANNEL_DELAY в output_dock.py). Итоговая
# задержка связи — сумма обеих сторон, см. `SimulatorNetwork.apply_routing`.
MAX_CHANNEL_DELAY = 300

RECEIVE_SPECIAL_OPTIONS = [("none", "input.receive.none")]


class InputDock(BaseDockWidget):
    """Док-окно каналов ввода (`input.getBool`/`input.getNumber`).

    Вкладки Number и Boolean: в каждой — дропдаун канала и кнопка «Добавить»,
    над которыми скроллится список карточек источников (с закруглёнными
    краями). Конфигурация источников привязана к текущему файлу проекта и
    сохраняется в `project.json` (см. `Project.get_inputs`/`set_inputs`);
    при переключении файла MainWindow выгружает конфигурацию текущего файла
    и загружает конфигурацию нового. Каждый тик `apply_to_bank` переносит
    текущие значения источников в `ChannelBank` текущего файла (осцилляция
    числовых шагает сама). Приём данных из других файлов проекта остался в
    верхней панели дока — включая тиковую задержку приёма (эмуляция задержки
    между блоками/МК в игре), отдельно для числовых и логических каналов.
    """

    DEFAULT_AREA = Qt.DockWidgetArea.BottomDockWidgetArea

    receiveSourcesChanged = pyqtSignal(object)
    digitalChannelsButtonClicked = pyqtSignal()
    logicChannelsButtonClicked = pyqtSignal()
    numbersDelayChanged = pyqtSignal(int)
    boolsDelayChanged = pyqtSignal(int)
    sourcesEdited = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(t("dock.input.title"), parent)

    def _setup_ui(self) -> None:
        self._number_sources: list[NumberSource] = []
        self._bool_sources: list[BoolSource] = []
        self._hotkey_map: dict[str, BoolSource] = {}
        # Счётчик, а не bool: `load_sources()` подавляет сигнал и вызывает
        # `clear_sources()`, у которой свой независимый try/finally на тот же
        # флаг — с bool вложенный finally сбрасывал подавление раньше времени
        # (ещё до того, как load_sources добавит новые карточки), и каждая
        # программная загрузка источников помечала файл как изменённый.
        self._suppress_edit_depth = 0

        self._build_receive_toolbar()

        self.tabs = QTabWidget(self.content)
        self.tabs.setObjectName("InputDock_tabs")
        self.tabs.addTab(self._build_number_tab(), "Number")
        self.tabs.addTab(self._build_bool_tab(), "Boolean")
        self.content_layout.addWidget(self.tabs, 1)

        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    # ---- приём данных из других файлов проекта (верхняя панель) ----
    def _build_receive_toolbar(self) -> None:
        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel(t("input.receive_label"), self.content))

        self.receive_select = MultiFileSelectButton(RECEIVE_SPECIAL_OPTIONS, self.content)
        self.receive_select.selectionChanged.connect(self.receiveSourcesChanged)
        toolbar.addWidget(self.receive_select)

        self.digital_channels_button = QPushButton(t("input.digital_channels"), self.content)
        self.digital_channels_button.setEnabled(False)
        self.digital_channels_button.clicked.connect(self.digitalChannelsButtonClicked)
        toolbar.addWidget(self.digital_channels_button)

        self.digital_delay_spin = self._make_delay_spin(t("input.digital_delay_tooltip"))
        self.digital_delay_spin.valueChanged.connect(self.numbersDelayChanged)
        toolbar.addWidget(self.digital_delay_spin)

        self.logic_channels_button = QPushButton(t("input.logic_channels"), self.content)
        self.logic_channels_button.setEnabled(False)
        self.logic_channels_button.clicked.connect(self.logicChannelsButtonClicked)
        toolbar.addWidget(self.logic_channels_button)

        self.logic_delay_spin = self._make_delay_spin(t("input.logic_delay_tooltip"))
        self.logic_delay_spin.valueChanged.connect(self.boolsDelayChanged)
        toolbar.addWidget(self.logic_delay_spin)

        toolbar.addStretch(1)
        self.content_layout.addLayout(toolbar)

    def _make_delay_spin(self, tooltip: str) -> QSpinBox:
        spin = QSpinBox(self.content)
        spin.setRange(0, MAX_CHANNEL_DELAY)
        spin.setSuffix(" " + t("input.delay_suffix"))
        spin.setToolTip(tooltip)
        spin.setEnabled(False)
        return spin

    def set_available_files(self, filenames: list[str]) -> None:
        self.receive_select.set_files(filenames)

    def set_receive_state(self, sources: list[str], numbers_delay: int = 0, bools_delay: int = 0) -> None:
        """Программно обновляет дропдаун, вкл/выкл кнопок выбора каналов и
        значения спинбоксов задержки — не эмитит `receiveSourcesChanged`/
        `numbersDelayChanged`/`boolsDelayChanged` (вызывается MainWindow для
        отображения, а не в ответ на действие пользователя)."""
        self.receive_select.set_value(sources if sources else "none")
        enabled = bool(sources)
        self.digital_channels_button.setEnabled(enabled)
        self.logic_channels_button.setEnabled(enabled)
        self.digital_delay_spin.setEnabled(enabled)
        self.logic_delay_spin.setEnabled(enabled)
        self.digital_delay_spin.blockSignals(True)
        self.digital_delay_spin.setValue(numbers_delay)
        self.digital_delay_spin.blockSignals(False)
        self.logic_delay_spin.blockSignals(True)
        self.logic_delay_spin.setValue(bools_delay)
        self.logic_delay_spin.blockSignals(False)

    # ---- вкладки и карточки ----
    def _build_number_tab(self) -> QWidget:
        tab = QWidget(self.tabs)
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        row = QHBoxLayout()
        row.addWidget(QLabel(t("input.channel_label"), tab))
        self._number_channel_combo = QComboBox(tab)
        for channel in range(1, CHANNEL_COUNT + 1):
            self._number_channel_combo.addItem(str(channel), channel)
        row.addWidget(self._number_channel_combo)
        self._number_add_button = QPushButton(t("input.add"), tab)
        self._number_add_button.setObjectName("InputDock_add_button")
        self._number_add_button.setIcon(app_icon("add"))
        self._number_add_button.setIconSize(QSize(16, 16))
        row.addWidget(self._number_add_button)
        row.addStretch(1)
        layout.addLayout(row)

        self._number_scroll = QScrollArea(tab)
        self._number_scroll.setWidgetResizable(True)
        self._number_scroll.setObjectName("InputDock_number_scroll")
        self._number_layout = self._make_scroll_layout(self._number_scroll)
        layout.addWidget(self._number_scroll, 1)

        self._number_channel_combo.currentIndexChanged.connect(self._on_number_combo_changed)
        self._number_add_button.clicked.connect(self._add_number_source)
        self._on_number_combo_changed()
        return tab

    def _build_bool_tab(self) -> QWidget:
        tab = QWidget(self.tabs)
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        row = QHBoxLayout()
        row.addWidget(QLabel(t("input.channel_label"), tab))
        self._bool_channel_combo = QComboBox(tab)
        for channel in range(1, CHANNEL_COUNT + 1):
            self._bool_channel_combo.addItem(str(channel), channel)
        row.addWidget(self._bool_channel_combo)
        self._bool_add_button = QPushButton(t("input.add"), tab)
        self._bool_add_button.setObjectName("InputDock_add_button")
        self._bool_add_button.setIcon(app_icon("add"))
        self._bool_add_button.setIconSize(QSize(16, 16))
        row.addWidget(self._bool_add_button)
        row.addStretch(1)
        layout.addLayout(row)

        self._bool_scroll = QScrollArea(tab)
        self._bool_scroll.setWidgetResizable(True)
        self._bool_scroll.setObjectName("InputDock_bool_scroll")
        self._bool_layout = self._make_scroll_layout(self._bool_scroll)
        layout.addWidget(self._bool_scroll, 1)

        self._bool_channel_combo.currentIndexChanged.connect(self._on_bool_combo_changed)
        self._bool_add_button.clicked.connect(self._add_bool_source)
        self._on_bool_combo_changed()
        return tab

    @staticmethod
    def _make_scroll_layout(scroll: QScrollArea) -> QVBoxLayout:
        container = QWidget()
        container.setObjectName("InputDock_scroll_container")
        vbox = QVBoxLayout(container)
        vbox.setContentsMargins(4, 4, 4, 4)
        vbox.setSpacing(6)
        vbox.addStretch(1)
        scroll.setWidget(container)
        return vbox

    def _on_number_combo_changed(self, _index: int = 0) -> None:
        self._number_add_button.setEnabled(self._number_channel_combo.count() > 0)

    def _on_bool_combo_changed(self, _index: int = 0) -> None:
        self._bool_add_button.setEnabled(self._bool_channel_combo.count() > 0)

    def _add_number_source(self) -> None:
        channel = self._number_channel_combo.currentData()
        if channel is None:
            return
        self._add_number_source_widget(NumberSource(int(channel)))

    def _add_number_source_widget(self, source: NumberSource) -> None:
        """Создаёт карточку для источника и вставляет её в скролл."""
        widget = NumberInputWidget(source, self._number_scroll)
        widget.settingsRequested.connect(lambda: self._open_number_settings(source))
        widget.deleteRequested.connect(lambda: self._remove_number_source(source))
        widget.nameEdited.connect(self._emit_edited)
        self._number_layout.insertWidget(self._number_layout.count() - 1, widget)
        self._number_sources.append(source)
        self._drop_channel(self._number_channel_combo, int(source.channel))
        self._on_number_combo_changed()
        self._scroll_to_bottom(self._number_scroll)
        self._emit_edited()

    def _add_bool_source(self) -> None:
        channel = self._bool_channel_combo.currentData()
        if channel is None:
            return
        self._add_bool_source_widget(BoolSource(int(channel)))

    def _add_bool_source_widget(self, source: BoolSource) -> None:
        """Создаёт карточку для источника и вставляет её в скролл."""
        widget = BoolInputWidget(source, self._bool_scroll)
        widget.settingsRequested.connect(lambda: self._open_bool_settings(source))
        widget.deleteRequested.connect(lambda: self._remove_bool_source(source))
        widget.nameEdited.connect(self._emit_edited)
        self._bool_layout.insertWidget(self._bool_layout.count() - 1, widget)
        self._bool_sources.append(source)
        self._drop_channel(self._bool_channel_combo, int(source.channel))
        self._on_bool_combo_changed()
        self._rebuild_hotkey_map()
        self._scroll_to_bottom(self._bool_scroll)
        self._emit_edited()

    def _remove_number_source(self, source: NumberSource) -> None:
        if source not in self._number_sources:
            return
        self._number_sources.remove(source)
        self._detach_widget(self._number_layout, source)
        self._reinsert_channel(self._number_channel_combo, source.channel)
        self._on_number_combo_changed()
        self._emit_edited()

    def _remove_bool_source(self, source: BoolSource) -> None:
        if source not in self._bool_sources:
            return
        self._bool_sources.remove(source)
        self._detach_widget(self._bool_layout, source)
        self._reinsert_channel(self._bool_channel_combo, source.channel)
        self._on_bool_combo_changed()
        self._rebuild_hotkey_map()
        self._emit_edited()

    # ---- тачскрин (MonitorDock) ----
    def is_channel_free(self, channel: int, *, ignore_role: str | None = None) -> bool:
        """Свободен ли числовой канал для тачскрина: не занят ни одним
        источником, кроме (опционально) карточки с самой этой ролью
        (переконфигурация уже занятого этим же слотом канала не должна
        считаться конфликтом)."""
        return not any(
            source.channel == channel and source.touch_role != ignore_role
            for source in self._number_sources
        )

    def is_bool_channel_free(self, channel: int, *, ignore_role: str | None = None) -> bool:
        """Аналогично `is_channel_free`, но для булевых каналов (канал
        «нажатие» тачскрина — отдельное пространство номеров от X/Y,
        как input.getBool/input.getNumber в самой игре)."""
        return not any(
            source.channel == channel and source.touch_role != ignore_role
            for source in self._bool_sources
        )

    def configure_touchscreen_slot(self, slot: str, channels: tuple[int, int] | None) -> bool:
        """Атомарно пересоздаёт X/Y-карточки тачскрина для `slot`
        (`"primary"`/`"secondary"`). `channels=None` — снять слот.
        При конфликте канала ничего не меняет и возвращает `False`."""
        x_role = f"{slot}_x"
        y_role = f"{slot}_y"
        if channels is not None:
            x_channel, y_channel = channels
            if x_channel == y_channel:
                return False
            if not self.is_channel_free(x_channel, ignore_role=x_role):
                return False
            if not self.is_channel_free(y_channel, ignore_role=y_role):
                return False

        for source in [s for s in self._number_sources if s.touch_role in (x_role, y_role)]:
            self._remove_number_source(source)

        if channels is not None:
            x_channel, y_channel = channels
            x_source = NumberSource(x_channel)
            x_source.touch_role = x_role
            self._add_number_source_widget(x_source)
            y_source = NumberSource(y_channel)
            y_source.touch_role = y_role
            self._add_number_source_widget(y_source)
        return True

    def touchscreen_slot_channels(self, slot: str) -> tuple[int, int] | None:
        x_role = f"{slot}_x"
        y_role = f"{slot}_y"
        x_channel = next((s.channel for s in self._number_sources if s.touch_role == x_role), None)
        y_channel = next((s.channel for s in self._number_sources if s.touch_role == y_role), None)
        if x_channel is None or y_channel is None:
            return None
        return x_channel, y_channel

    def set_touch_position(self, slot: str, x: float, y: float) -> None:
        x_role = f"{slot}_x"
        y_role = f"{slot}_y"
        for source in self._number_sources:
            if source.touch_role == x_role:
                source.value = x
            elif source.touch_role == y_role:
                source.value = y
            else:
                continue
            if source.widget is not None:
                source.widget.update_display()

    def clear_touch_position(self, slot: str) -> None:
        self.set_touch_position(slot, 0.0, 0.0)

    def configure_touchscreen_push(self, slot: str, channel: int | None) -> bool:
        """Атомарно пересоздаёт булеву карточку «нажатие» тачскрина для
        `slot` (`"primary"`/`"secondary"`) — активна, пока зажата кнопка на
        превью экрана (см. `MonitorDock._on_touch_pressed`/`_on_touch_released`).
        `channel=None` — снять канал. При конфликте ничего не меняет и
        возвращает `False` (аналогично `configure_touchscreen_slot`)."""
        role = f"{slot}_push"
        if channel is not None and not self.is_bool_channel_free(channel, ignore_role=role):
            return False

        existing = next((s for s in self._bool_sources if s.touch_role == role), None)
        if existing is not None:
            self._remove_bool_source(existing)

        if channel is not None:
            source = BoolSource(channel)
            source.touch_role = role
            source.button_type = "push"
            self._add_bool_source_widget(source)
        return True

    def set_touch_push(self, slot: str, pressed: bool) -> None:
        """Обновляет значение булевой карточки «нажатие» для `slot` (если
        она сконфигурирована) — как и `set_touch_position`, пишет прямо в
        источник, минуя `on_pressed`/`on_released` (те заточены под ручную
        кнопку «Сигнал» с её toggle/pulse-режимами, здесь режим всегда
        `push`, а состояние приходит извне)."""
        role = f"{slot}_push"
        for source in self._bool_sources:
            if source.touch_role != role:
                continue
            source.held = pressed
            if source.widget is not None:
                source.widget.update_visual()
            break

    # ---- загрузка/сохранение конфигурации источников (per-file) ----
    def load_sources(self, number_configs: list[dict], bool_configs: list[dict]) -> None:
        """Заменяет набор источников вкладок на переданный — словари в формате
        `sources_state`. Вызывается при переключении текущего файла проекта."""
        self._suppress_edit_depth += 1
        try:
            self.clear_sources()
            for cfg in number_configs:
                source = NumberSource(int(cfg["channel"]))
                source.minimum = float(cfg.get("minimum", 0.0))
                source.maximum = float(cfg.get("maximum", 100.0))
                source.step = float(cfg.get("step", 1.0))
                source.exact = bool(cfg.get("exact", False))
                source.oscillate = bool(cfg.get("oscillate", False))
                source.value = float(cfg.get("value", 0.0))
                source.name = str(cfg.get("name", ""))
                self._add_number_source_widget(source)
            for cfg in bool_configs:
                source = BoolSource(int(cfg["channel"]))
                source.button_type = str(cfg.get("button_type", "toggle"))
                source.hotkey = str(cfg.get("hotkey", ""))
                source.name = str(cfg.get("name", ""))
                self._add_bool_source_widget(source)
        finally:
            self._suppress_edit_depth -= 1

    def sources_state(self) -> tuple[list[dict], list[dict]]:
        """Текущий набор источников в формате `Project.set_inputs`."""
        numbers = [
            {
                "channel": source.channel,
                "minimum": source.minimum,
                "maximum": source.maximum,
                "step": source.step,
                "exact": source.exact,
                "oscillate": source.oscillate,
                "value": source.value,
                "name": source.name,
            }
            for source in self._number_sources
            if source.touch_role is None
        ]
        bools = [
            {
                "channel": source.channel,
                "button_type": source.button_type,
                "hotkey": source.hotkey,
                "name": source.name,
            }
            for source in self._bool_sources
            if source.touch_role is None
        ]
        return numbers, bools

    def clear_sources(self) -> None:
        """Удаляет все карточки источников (переключение на файл без настроек)."""
        self._suppress_edit_depth += 1
        try:
            for source in list(self._number_sources):
                self._remove_number_source(source)
            for source in list(self._bool_sources):
                self._remove_bool_source(source)
        finally:
            self._suppress_edit_depth -= 1

    def set_suppress_edits(self, suppressed: bool) -> None:
        """Внешнее (де)подавление `sourcesEdited` — тем же счётчиком, что и
        `load_sources`/`clear_sources`. Нужно `MonitorDock.load_touchscreen_config`:
        программная загрузка сохранённого конфига тачскрина пересоздаёт
        карточки-каналы через `configure_touchscreen_slot`/`configure_touchscreen_push`
        (см. `_sync_row`), а те не подозревают о разнице между загрузкой файла
        и реальной правкой пользователем — без подавления снаружи это сразу
        помечало бы файл "не сохранён" при каждом открытии проекта с
        включённым тачскрином."""
        if suppressed:
            self._suppress_edit_depth += 1
        else:
            self._suppress_edit_depth -= 1

    def _emit_edited(self) -> None:
        """Сигнал «конфигурация источников изменена пользователем» — для метки
        несохранённого файла. Программная загрузка/очистка сигнал не эмитит."""
        if not self._suppress_edit_depth:
            self.sourcesEdited.emit()

    @staticmethod
    def _detach_widget(layout: QVBoxLayout, source) -> None:
        widget = source.widget
        source.widget = None
        if widget is None:
            return
        layout.removeWidget(widget)
        widget.deleteLater()

    @staticmethod
    def _drop_channel(combo: QComboBox, channel: int) -> None:
        index = combo.findData(channel)
        if index >= 0:
            combo.removeItem(index)

    @staticmethod
    def _reinsert_channel(combo: QComboBox, channel: int) -> None:
        """Возвращает канал в дропдаун на своё (сортированное) место."""
        index = 0
        for i in range(combo.count()):
            if combo.itemData(i) < channel:
                index = i + 1
            else:
                break
        combo.insertItem(index, str(channel), channel)

    @staticmethod
    def _scroll_to_bottom(scroll: QScrollArea) -> None:
        bar = scroll.verticalScrollBar()
        QTimer.singleShot(0, lambda b=bar: b.setValue(b.maximum()))

    def _open_number_settings(self, source: NumberSource) -> None:
        dialog = NumberInputSettingsDialog(source, self)
        if dialog.exec():
            if source.widget is not None:
                source.widget.reconfigure()
            self._emit_edited()

    def _open_bool_settings(self, source: BoolSource) -> None:
        dialog = BoolInputSettingsDialog(source, self)
        if dialog.exec():
            if source.widget is not None:
                source.widget.update_after_settings()
            self._rebuild_hotkey_map()
            self._emit_edited()

    # ---- хоткеи (фильтр событий всего приложения) ----
    def _rebuild_hotkey_map(self) -> None:
        self._hotkey_map = {source.hotkey: source for source in self._bool_sources if source.hotkey}

    def eventFilter(self, watched, event) -> bool:
        event_type = event.type()
        if event_type not in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            return False
        if event.isAutoRepeat() or not self._hotkey_map:
            return False
        if self._text_widget_has_focus():
            return False
        try:
            modifiers = getattr(event.modifiers(), "value", event.modifiers())
            key = getattr(event.key(), "value", event.key())
            sequence = QKeySequence(int(modifiers) | int(key))
            key_text = sequence.toString(QKeySequence.SequenceFormat.PortableText)
        except (AttributeError, TypeError):
            # Некорректный код клавиши/модификатора не должен ронять приложение
            # из нативного обработчика событий (иначе PyQt6 аварийно выходит).
            return False
        source = self._hotkey_map.get(key_text)
        if source is None or source.widget is None:
            return False
        if event_type == QEvent.Type.KeyPress:
            source.widget.trigger_press()
        else:
            source.widget.trigger_release()
        return True

    @staticmethod
    def _text_widget_has_focus() -> bool:
        """Хоткеи не должны срабатывать, пока пользователь печатает в поле
        ввода (редактор, диалоги) — иначе клавиша срабатывала бы «и туда,
        и сюда» и глоталась бы из текста."""
        widget = QApplication.focusWidget()
        return isinstance(
            widget,
            (QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QAbstractSpinBox, QKeySequenceEdit),
        )

    # ---- тик симуляции ----
    def apply_to_bank(self, bank) -> None:
        """Переносит значения источников в `ChannelBank` перед тиком: осцилляция
        числовых шагает на один шаг, пульс булевых выдаёт тик и гаснет."""
        for source in self._number_sources:
            if source.oscillate:
                source.advance()
                if source.widget is not None:
                    source.widget.update_display()
            bank.set_number(source.channel, source.value)
        for source in self._bool_sources:
            bank.set_bool(source.channel, source.current_value())
