from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.i18n import t
from src.ui.base_dock_widget import BaseDockWidget
from src.ui.multi_file_select_button import MultiFileSelectButton
from src.ui.number_input_widget import format_number

CHANNEL_COUNT = 32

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
    трансляции выхода в другие файлы проекта.

    Док "тупой" (как `ProjectTreeDock`): не хранит `Project`, только эмитит
    сигналы на действия пользователя (выбор трансляции, клики по кнопкам
    выбора каналов) и принимает `set_*`-методы для отображения — вся
    мутация настроек проекта и открытие диалогов остаются в `MainWindow`.
    """

    DEFAULT_AREA = Qt.DockWidgetArea.BottomDockWidgetArea

    broadcastTargetsChanged = pyqtSignal(object)
    digitalChannelsButtonClicked = pyqtSignal()
    logicChannelsButtonClicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(t("dock.output.title"), parent)
        self._bank = None
        self._number_cards: dict[int, QWidget] = {}
        self._bool_cards: dict[int, QWidget] = {}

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

        self.logic_channels_button = QPushButton(t("output.logic_channels"), self.content)
        self.logic_channels_button.setEnabled(False)
        self.logic_channels_button.clicked.connect(self.logicChannelsButtonClicked)
        toolbar.addWidget(self.logic_channels_button)

        toolbar.addStretch(1)
        self.content_layout.addLayout(toolbar)

        self.tabs = QTabWidget(self.content)
        self.tabs.setObjectName("OutputDock_tabs")
        self._number_scroll = self._make_scroll_tab("OutputDock_number_scroll")
        self._bool_scroll = self._make_scroll_tab("OutputDock_bool_scroll")
        self.tabs.addTab(self._number_scroll, "Number")
        self.tabs.addTab(self._bool_scroll, "Boolean")
        self.content_layout.addWidget(self.tabs, 1)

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
        return self._make_card("OutputDock_number_card", channel, fixed_value_width=110)

    def _make_bool_card(self, channel: int) -> QWidget:
        return self._make_card("OutputDock_bool_card", channel, fixed_value_width=64)

    def _make_card(self, object_name: str, channel: int, fixed_value_width: int) -> QWidget:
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

    # ---- трансляция выхода в другие файлы проекта ----
    def set_available_files(self, filenames: list[str]) -> None:
        self.broadcast_select.set_files(filenames)

    def set_broadcast_state(self, targets: str | list[str], numbers: list[int], bools: list[int]) -> None:
        """Программно обновляет дропдаун и вкл/выкл кнопок выбора каналов —
        не эмитит `broadcastTargetsChanged` (вызывается MainWindow для отображения,
        а не в ответ на действие пользователя)."""
        self.broadcast_select.set_value(targets)
        enabled = targets != "none"
        self.digital_channels_button.setEnabled(enabled)
        self.logic_channels_button.setEnabled(enabled)
