from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QTableWidget, QTableWidgetItem

from src.ui.base_dock_widget import BaseDockWidget

CHANNEL_COUNT = 32


class OutputDock(BaseDockWidget):
    """Док-окно каналов вывода (`output.setBool`/`output.setNumber`) —
    только для чтения, обновляется симулятором после каждого тика.
    """

    DEFAULT_AREA = Qt.DockWidgetArea.BottomDockWidgetArea

    def __init__(self, parent=None):
        super().__init__("Вывод", parent)

    def _setup_ui(self) -> None:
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
