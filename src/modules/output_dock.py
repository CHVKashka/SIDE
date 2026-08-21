from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.i18n import t
from src.ui.widgets.base_dock_widget import BaseDockWidget
from src.ui.widgets.channel_name_badge import ChannelNameBadge
from src.ui.widgets.multi_file_select_button import MultiFileSelectButton
from src.ui.widgets.number_input_widget import format_number

CHANNEL_COUNT = 32

# Максимальная задержка (в тиках), которую можно выставить на одной стороне
# (трансляция здесь, приём — см. MAX_CHANNEL_DELAY в input_dock.py). Итоговая
# задержка связи — сумма обеих сторон, см. `SimulatorNetwork.apply_routing`.
MAX_CHANNEL_DELAY = 300

BROADCAST_SPECIAL_OPTIONS = [
    ("none", "output.broadcast.none"),
    ("all", "output.broadcast.all"),
]

# Подписи значений булевых каналов.
BOOL_ON_LABEL = "output.bool_on"
BOOL_OFF_LABEL = "output.bool_off"


class OutputDock(BaseDockWidget):
    """Док-окно каналов вывода (`output.setBool`/`output.setNumber`) —
    только для чтения, обновляется симулятором после каждого тика.

    Значения разбиты на вкладки Number и Boolean (та же подложка карточек,
    что у входов). Карточка канала появляется, только когда скрипт реально
    записал этот канал (`output.setNumber`/`output.setBool`) в текущем
    запуске, и держит последнее значение. Верхняя панель — настройка
    трансляции выхода в другие файлы проекта, а также тиковая задержка
    трансляции (эмуляция задержки между блоками/МК в игре) — отдельно для
    числовых и логических каналов, спинбоксы рядом с соответствующими
    кнопками выбора каналов.

    Док "тупой" (как `ProjectTreeDock`): не хранит `Project`, только эмитит
    сигналы на действия пользователя (выбор трансляции, клики по кнопкам
    выбора каналов, изменение задержки) и принимает `set_*`-методы для
    отображения — вся мутация настроек проекта и открытие диалогов остаются
    в `MainWindow`.

    Слева от номера канала карточка показывает декоративную плашку с полем
    ввода имени канала (см. `ChannelNameBadge`). Так как сами карточки
    эфемерны (пересоздаются в зависимости от того, что скрипт реально
    записал в текущем запуске), введённые имена кэшируются отдельно —
    `self._number_names`/`self._bool_names` (ключ — 0-индекс канала) — и
    переживают пересоздание карточки. `names_state()`/`load_names()`
    round-trip'ят этот кэш через `Project.get_output_names`/`set_output_names`.
    """

    DEFAULT_AREA = Qt.DockWidgetArea.BottomDockWidgetArea

    broadcastTargetsChanged = pyqtSignal(object)
    digitalChannelsButtonClicked = pyqtSignal()
    logicChannelsButtonClicked = pyqtSignal()
    numbersDelayChanged = pyqtSignal(int)
    boolsDelayChanged = pyqtSignal(int)
    namesEdited = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(t("dock.output.title"), parent)
        self._bank = None
        self._number_cards: dict[int, QWidget] = {}
        self._bool_cards: dict[int, QWidget] = {}
        self._number_names: dict[int, str] = {}
        self._bool_names: dict[int, str] = {}

    def _setup_ui(self) -> None:
        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel(t("output.broadcast_label"), self.content))

        self.broadcast_select = MultiFileSelectButton(BROADCAST_SPECIAL_OPTIONS, self.content)
        self.broadcast_select.selectionChanged.connect(self.broadcastTargetsChanged)
        toolbar.addWidget(self.broadcast_select)

        self.digital_channels_button = QPushButton(t("output.digital_channels"), self.content)
        self.digital_channels_button.setEnabled(False)
        self.digital_channels_button.clicked.connect(self.digitalChannelsButtonClicked)
        toolbar.addWidget(self.digital_channels_button)

        self.digital_delay_spin = self._make_delay_spin(t("output.digital_delay_tooltip"))
        self.digital_delay_spin.valueChanged.connect(self.numbersDelayChanged)
        toolbar.addWidget(self.digital_delay_spin)

        self.logic_channels_button = QPushButton(t("output.logic_channels"), self.content)
        self.logic_channels_button.setEnabled(False)
        self.logic_channels_button.clicked.connect(self.logicChannelsButtonClicked)
        toolbar.addWidget(self.logic_channels_button)

        self.logic_delay_spin = self._make_delay_spin(t("output.logic_delay_tooltip"))
        self.logic_delay_spin.valueChanged.connect(self.boolsDelayChanged)
        toolbar.addWidget(self.logic_delay_spin)

        toolbar.addStretch(1)
        self.content_layout.addLayout(toolbar)

        self.tabs = QTabWidget(self.content)
        self.tabs.setObjectName("OutputDock_tabs")
        self._number_scroll = self._make_scroll_tab("OutputDock_number_scroll")
        self._bool_scroll = self._make_scroll_tab("OutputDock_bool_scroll")
        self.tabs.addTab(self._number_scroll, "Number")
        self.tabs.addTab(self._bool_scroll, "Boolean")
        self.content_layout.addWidget(self.tabs, 1)

    def _make_delay_spin(self, tooltip: str) -> QSpinBox:
        spin = QSpinBox(self.content)
        spin.setRange(0, MAX_CHANNEL_DELAY)
        spin.setSuffix(" " + t("output.delay_suffix"))
        spin.setToolTip(tooltip)
        spin.setEnabled(False)
        return spin

    def _make_scroll_tab(self, object_name: str) -> QScrollArea:
        scroll = QScrollArea(self.content)
        scroll.setObjectName(object_name)
        scroll.setWidgetResizable(True)
        container = QWidget()
        container.setObjectName("OutputDock_scroll_container")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(6)
        layout.addStretch(1)
        scroll.setWidget(container)
        return scroll

    # ---- карточки каналов ----
    def _make_number_card(self, channel: int) -> QWidget:
        return self._make_card("OutputDock_number_card", channel, fixed_value_width=110, names=self._number_names)

    def _make_bool_card(self, channel: int) -> QWidget:
        return self._make_card("OutputDock_bool_card", channel, fixed_value_width=64, names=self._bool_names)

    def _make_card(self, object_name: str, channel: int, fixed_value_width: int, names: dict[int, str]) -> QWidget:
        """channel — 0-индекс канала; карточка показывает номер 1..32."""
        card = QWidget(self.content)
        card.setObjectName(object_name)
        card.setFixedHeight(44)
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        layout = QHBoxLayout(card)
        layout.setContentsMargins(8, 4, 6, 4)
        layout.setSpacing(6)

        badge = QLabel(str(channel + 1), card)
        badge.setObjectName("InputDock_channel_badge")
        badge.setFixedSize(30, 30)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(badge)

        name_badge = ChannelNameBadge(card, "OutputDock_name_badge")
        name_badge.set_name(names.get(channel, ""))
        name_badge.nameChanged.connect(lambda text, ch=channel: self._on_name_changed(ch, names, text))
        layout.addWidget(name_badge)
        card._name_badge = name_badge

        name_label = QLabel(t("output.channel_n", channel=channel + 1), card)
        name_label.setObjectName("OutputDock_channel_name_label")
        layout.addWidget(name_label)

        layout.addStretch(1)

        value_label = QLabel("—", card)
        value_label.setObjectName("OutputDock_output_value_label")
        value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        value_label.setFixedWidth(fixed_value_width)
        layout.addWidget(value_label)
        card._output_value_label = value_label
        return card

    def _clear_cards(self) -> None:
        for layout in (self._number_scroll.widget().layout(), self._bool_scroll.widget().layout()):
            while layout.count() > 1:  # последний элемент — растягивающийся спейсер
                item = layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()
        self._number_cards.clear()
        self._bool_cards.clear()

    def _sync_cards(self, cards: dict[int, QWidget], layout, bank, is_number: bool) -> None:
        written = bank.written_numbers if is_number else bank.written_bools
        for channel in sorted(written):
            card = cards.get(channel)
            if card is None:
                card = self._make_number_card(channel) if is_number else self._make_bool_card(channel)
                layout.insertWidget(layout.count() - 1, card)
                cards[channel] = card
            value_label = card._output_value_label
            if is_number:
                value_label.setText(format_number(bank.numbers[channel]))
            else:
                value_label.setText(t(BOOL_ON_LABEL if bank.bools[channel] else BOOL_OFF_LABEL))
        for channel in [ch for ch in cards if ch not in written]:
            card = cards.pop(channel)
            layout.removeWidget(card)
            card.deleteLater()

    def update_from_bank(self, bank) -> None:
        """Обновляет карточки значениями `ChannelBank` после тика симуляции.
        Показываются только каналы, которые скрипт реально записал."""
        if self._bank is not bank:
            self._bank = bank
            self._clear_cards()
        self._sync_cards(self._number_cards, self._number_scroll.widget().layout(), bank, True)
        self._sync_cards(self._bool_cards, self._bool_scroll.widget().layout(), bank, False)

    # ---- имена каналов (декоративная плашка) ----
    def _on_name_changed(self, channel: int, names: dict[int, str], text: str) -> None:
        if text:
            names[channel] = text
        else:
            names.pop(channel, None)
        self.namesEdited.emit()

    def names_state(self) -> tuple[dict[str, str], dict[str, str]]:
        """Текущие имена каналов вывода в формате для `Project.set_output_names`
        (строковые ключи каналов — под JSON)."""
        numbers = {str(channel): name for channel, name in self._number_names.items() if name}
        bools = {str(channel): name for channel, name in self._bool_names.items() if name}
        return numbers, bools

    def load_names(self, numbers: dict, bools: dict) -> None:
        """Заменяет кэш имён каналов вывода (переключение текущего файла
        проекта) и обновляет уже показанные карточки, если они есть.
        Обновляет словари на месте (а не переприсваивает атрибут), чтобы
        уже созданные карточки — их обработчик `nameChanged` захватывает
        сам словарь по ссылке — продолжали писать в актуальный кэш."""
        self._number_names.clear()
        self._number_names.update({int(ch): str(name) for ch, name in (numbers or {}).items()})
        self._bool_names.clear()
        self._bool_names.update({int(ch): str(name) for ch, name in (bools or {}).items()})
        for channel, card in self._number_cards.items():
            card._name_badge.set_name(self._number_names.get(channel, ""))
        for channel, card in self._bool_cards.items():
            card._name_badge.set_name(self._bool_names.get(channel, ""))

    # ---- трансляция выхода в другие файлы проекта ----
    def set_available_files(self, filenames: list[str]) -> None:
        self.broadcast_select.set_files(filenames)

    def set_broadcast_state(
        self,
        targets: str | list[str],
        numbers: list[int],
        bools: list[int],
        numbers_delay: int = 0,
        bools_delay: int = 0,
    ) -> None:
        """Программно обновляет дропдаун, вкл/выкл кнопок выбора каналов и
        значения спинбоксов задержки — не эмитит `broadcastTargetsChanged`/
        `numbersDelayChanged`/`boolsDelayChanged` (вызывается MainWindow для
        отображения, а не в ответ на действие пользователя)."""
        self.broadcast_select.set_value(targets)
        enabled = targets != "none"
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
