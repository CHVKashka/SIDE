from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from src.ui.base_dock_widget import BaseDockWidget
from src.ui.multi_file_select_button import MultiFileSelectButton

CHANNEL_COUNT = 32

RECEIVE_SPECIAL_OPTIONS = [("none", "Не принимать")]


class InputDock(BaseDockWidget):
    """Док-окно каналов ввода (`input.getBool`/`input.getNumber`) —
    32 булевых и 32 числовых канала, задаются вручную перед/во время симуляции.

    Док "тупой" (как `ProjectTreeDock`): не хранит `Project`, только эмитит
    сигналы на действия пользователя и принимает `set_*`-методы для
    отображения — вся мутация настроек проекта и открытие диалогов
    остаются в `MainWindow`.
    """

    DEFAULT_AREA = Qt.DockWidgetArea.BottomDockWidgetArea

    receiveSourcesChanged = pyqtSignal(object)
    digitalChannelsButtonClicked = pyqtSignal()
    logicChannelsButtonClicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__("Ввод", parent)

    def _setup_ui(self) -> None:
        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel("Принимать данные:", self.content))

        self.receive_select = MultiFileSelectButton(RECEIVE_SPECIAL_OPTIONS, self.content)
        self.receive_select.selectionChanged.connect(self.receiveSourcesChanged)
        toolbar.addWidget(self.receive_select)

        self.digital_channels_button = QPushButton("Цифровые входы", self.content)
        self.digital_channels_button.setEnabled(False)
        self.digital_channels_button.clicked.connect(self.digitalChannelsButtonClicked)
        toolbar.addWidget(self.digital_channels_button)

        self.logic_channels_button = QPushButton("Логические входы", self.content)
        self.logic_channels_button.setEnabled(False)
        self.logic_channels_button.clicked.connect(self.logicChannelsButtonClicked)
        toolbar.addWidget(self.logic_channels_button)

        toolbar.addStretch(1)
        self.content_layout.addLayout(toolbar)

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

    def load_from_bank(self, bank) -> None:
        """Обратное к `apply_to_bank` — отображает текущее состояние `ChannelBank`
        в таблице (например, при переключении текущего файла во время работающей сети)."""
        for index in range(CHANNEL_COUNT):
            self._number_spins[index].blockSignals(True)
            self._number_spins[index].setValue(bank.numbers[index])
            self._number_spins[index].blockSignals(False)
            self._bool_checks[index].blockSignals(True)
            self._bool_checks[index].setChecked(bank.bools[index])
            self._bool_checks[index].blockSignals(False)

    # ---- приём данных из других файлов проекта ----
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
