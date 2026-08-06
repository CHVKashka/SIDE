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
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from src.i18n import t
from src.ui.app_icons import app_icon
from src.ui.base_dock_widget import BaseDockWidget
from src.ui.bool_input_widget import BoolInputSettingsDialog, BoolInputWidget
from src.ui.input_sources import BoolSource, NumberSource
from src.ui.multi_file_select_button import MultiFileSelectButton
from src.ui.number_input_widget import NumberInputSettingsDialog, NumberInputWidget

CHANNEL_COUNT = 32

RECEIVE_SPECIAL_OPTIONS = [("none", "input.receive.none")]


class InputDock(BaseDockWidget):
    """Док-окно каналов ввода (`input.getBool`/`input.getNumber`).

    Вкладки Number и Boolean: в каждой — дропдаун канала и кнопка «Добавить»,
    над которыми скроллится список карточек источников (с закруглёнными
    краями). Док управляет источниками сам (это состояние UI, а не проекта):
    каждый тик `apply_to_bank` переносит текущие значения источников в
    `ChannelBank` текущего файла (осцилляция числовых шагает сама). Приём
    данных из других файлов проекта остался в верхней панели дока.
    """

    DEFAULT_AREA = Qt.DockWidgetArea.BottomDockWidgetArea

    receiveSourcesChanged = pyqtSignal(object)
    digitalChannelsButtonClicked = pyqtSignal()
    logicChannelsButtonClicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(t("dock.input.title"), parent)

    def _setup_ui(self) -> None:
        self._number_sources: list[NumberSource] = []
        self._bool_sources: list[BoolSource] = []
        self._hotkey_map: dict[str, BoolSource] = {}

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

        self.logic_channels_button = QPushButton(t("input.logic_channels"), self.content)
        self.logic_channels_button.setEnabled(False)
        self.logic_channels_button.clicked.connect(self.logicChannelsButtonClicked)
        toolbar.addWidget(self.logic_channels_button)

        toolbar.addStretch(1)
        self.content_layout.addLayout(toolbar)

    def set_available_files(self, filenames: list[str]) -> None:
        self.receive_select.set_files(filenames)

    def set_receive_state(self, sources: list[str]) -> None:
        """Программно обновляет дропдаун и вкл/выкл кнопок выбора каналов —
        не эмитит `receiveSourcesChanged` (вызывается MainWindow для отображения,
        а не в ответ на действие пользователя)."""
        self.receive_select.set_value(sources if sources else "none")
        enabled = bool(sources)
        self.digital_channels_button.setEnabled(enabled)
        self.logic_channels_button.setEnabled(enabled)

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
        source = NumberSource(int(channel))
        widget = NumberInputWidget(source, self._number_scroll)
        widget.settingsRequested.connect(lambda: self._open_number_settings(source))
        widget.deleteRequested.connect(lambda: self._remove_number_source(source))
        self._number_layout.insertWidget(self._number_layout.count() - 1, widget)
        self._number_sources.append(source)
        self._drop_channel(self._number_channel_combo, int(channel))
        self._on_number_combo_changed()
        self._scroll_to_bottom(self._number_scroll)

    def _add_bool_source(self) -> None:
        channel = self._bool_channel_combo.currentData()
        if channel is None:
            return
        source = BoolSource(int(channel))
        widget = BoolInputWidget(source, self._bool_scroll)
        widget.settingsRequested.connect(lambda: self._open_bool_settings(source))
        widget.deleteRequested.connect(lambda: self._remove_bool_source(source))
        self._bool_layout.insertWidget(self._bool_layout.count() - 1, widget)
        self._bool_sources.append(source)
        self._drop_channel(self._bool_channel_combo, int(channel))
        self._on_bool_combo_changed()
        self._rebuild_hotkey_map()
        self._scroll_to_bottom(self._bool_scroll)

    def _remove_number_source(self, source: NumberSource) -> None:
        if source not in self._number_sources:
            return
        self._number_sources.remove(source)
        self._detach_widget(self._number_layout, source)
        self._reinsert_channel(self._number_channel_combo, source.channel)
        self._on_number_combo_changed()

    def _remove_bool_source(self, source: BoolSource) -> None:
        if source not in self._bool_sources:
            return
        self._bool_sources.remove(source)
        self._detach_widget(self._bool_layout, source)
        self._reinsert_channel(self._bool_channel_combo, source.channel)
        self._on_bool_combo_changed()
        self._rebuild_hotkey_map()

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

    def _open_bool_settings(self, source: BoolSource) -> None:
        dialog = BoolInputSettingsDialog(source, self)
        if dialog.exec():
            if source.widget is not None:
                source.widget.update_after_settings()
            self._rebuild_hotkey_map()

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
