from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QTableWidget, QTableWidgetItem

from src.ui.base_dock_widget import BaseDockWidget
from src.ui.multi_file_select_button import MultiFileSelectButton

CHANNEL_COUNT = 32

BROADCAST_SPECIAL_OPTIONS = [("none", "Не отправлять"), ("all", "Во все")]


class OutputDock(BaseDockWidget):
    """Док-окно каналов вывода (`output.setBool`/`output.setNumber`) —
    только для чтения, обновляется симулятором после каждого тика.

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
        super().__init__("Вывод", parent)

    def _setup_ui(self) -> None:
        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel("Транслировать выход:", self.content))

        self.broadcast_select = MultiFileSelectButton(BROADCAST_SPECIAL_OPTIONS, self.content)
        self.broadcast_select.selectionChanged.connect(self.broadcastTargetsChanged)
        toolbar.addWidget(self.broadcast_select)

        self.digital_channels_button = QPushButton("Цифровые выходы", self.content)
        self.digital_channels_button.setEnabled(False)
        self.digital_channels_button.clicked.connect(self.digitalChannelsButtonClicked)
        toolbar.addWidget(self.digital_channels_button)

        self.logic_channels_button = QPushButton("Логические выходы", self.content)
        self.logic_channels_button.setEnabled(False)
        self.logic_channels_button.clicked.connect(self.logicChannelsButtonClicked)
        toolbar.addWidget(self.logic_channels_button)

        toolbar.addStretch(1)
        self.content_layout.addLayout(toolbar)

        self.table = QTableWidget(CHANNEL_COUNT, 3, self.content)
        self.table.setObjectName("OutputDock_table")
        self.table.setHorizontalHeaderLabels(["Канал", "Число", "Булево"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        self._number_items: list[QTableWidgetItem] = []
        self._bool_items: list[QTableWidgetItem] = []

        for row in range(CHANNEL_COUNT):
            channel_item = QTableWidgetItem(str(row + 1))
            channel_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(row, 0, channel_item)

            number_item = QTableWidgetItem("0.000")
            number_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(row, 1, number_item)
            self._number_items.append(number_item)

            bool_item = QTableWidgetItem("—")
            bool_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(row, 2, bool_item)
            self._bool_items.append(bool_item)

        self.content_layout.addWidget(self.table)

    def update_from_bank(self, bank) -> None:
        """Обновляет таблицу значениями `ChannelBank` после тика симуляции."""
        for index in range(CHANNEL_COUNT):
            self._number_items[index].setText(f"{bank.numbers[index]:.3f}")
            self._bool_items[index].setText("Вкл" if bank.bools[index] else "—")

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
