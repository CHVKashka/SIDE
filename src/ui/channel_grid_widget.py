from PyQt6.QtWidgets import QCheckBox, QGridLayout, QWidget

CHANNEL_COUNT = 32
GRID_COLUMNS = 8


class ChannelGridWidget(QWidget):
    """Сетка чекбоксов для массового выбора номеров каналов (1..N) —
    общий строительный блок для диалогов выбора транслируемых/принимаемых каналов."""

    def __init__(self, channel_count: int = CHANNEL_COUNT, columns: int = GRID_COLUMNS, parent: QWidget | None = None):
        super().__init__(parent)
        self._checks: list[QCheckBox] = []

        grid = QGridLayout(self)
        for index in range(channel_count):
            check = QCheckBox(str(index + 1), self)
            grid.addWidget(check, index // columns, index % columns)
            self._checks.append(check)

    def checked_channels(self) -> list[int]:
        return [index + 1 for index, check in enumerate(self._checks) if check.isChecked()]

    def set_checked_channels(self, channels: list[int]) -> None:
        channels_set = set(channels)
        for index, check in enumerate(self._checks):
            check.setChecked((index + 1) in channels_set)
