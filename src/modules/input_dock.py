from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QCheckBox, QDoubleSpinBox, QHBoxLayout, QTableWidget, QTableWidgetItem, QWidget

from src.ui.base_dock_widget import BaseDockWidget

CHANNEL_COUNT = 32


class InputDock(BaseDockWidget):
    """Док-окно каналов ввода (`input.getBool`/`input.getNumber`) —
    32 булевых и 32 числовых канала, задаются вручную перед/во время симуляции.
    """

    DEFAULT_AREA = Qt.DockWidgetArea.BottomDockWidgetArea

    def __init__(self, parent=None):
        super().__init__("Ввод", parent)

    def _setup_ui(self) -> None:
        self.table = QTableWidget(CHANNEL_COUNT, 3, self.content)
        self.table.setObjectName("InputDock_table")
        self.table.setHorizontalHeaderLabels(["Канал", "Число", "Булево"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)

        self._number_spins: list[QDoubleSpinBox] = []
        self._bool_checks: list[QCheckBox] = []

        for row in range(CHANNEL_COUNT):
            channel_item = QTableWidgetItem(str(row + 1))
            channel_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(row, 0, channel_item)

            spin = QDoubleSpinBox(self.table)
            spin.setRange(-1_000_000, 1_000_000)
            spin.setDecimals(3)
            self.table.setCellWidget(row, 1, spin)
            self._number_spins.append(spin)

            check = QCheckBox(self.table)
            check_container = QWidget(self.table)
            check_layout = QHBoxLayout(check_container)
            check_layout.addWidget(check)
            check_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            check_layout.setContentsMargins(0, 0, 0, 0)
            self.table.setCellWidget(row, 2, check_container)
            self._bool_checks.append(check)

        self.content_layout.addWidget(self.table)

    def apply_to_bank(self, bank) -> None:
        """Переносит значения из таблицы в `ChannelBank` перед тиком симуляции."""
        for index in range(CHANNEL_COUNT):
            channel = index + 1
            bank.set_number(channel, self._number_spins[index].value())
            bank.set_bool(channel, self._bool_checks[index].isChecked())
