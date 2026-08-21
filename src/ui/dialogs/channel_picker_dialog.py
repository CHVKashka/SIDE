from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout

from src.i18n import t
from src.ui.widgets.channel_grid_widget import ChannelGridWidget


class ChannelPickerDialog(QDialog):
    """Выбор каналов для трансляции — один общий список 1..32, одинаковый
    для всех выбранных файлов-получателей."""

    def __init__(self, parent=None, title: str | None = None, selected: list[int] | None = None):
        super().__init__(parent)
        self.setWindowTitle(title or t("channel_picker.default_title"))

        self.grid = ChannelGridWidget(parent=self)
        self.grid.set_checked_channels(selected or [])

        layout = QVBoxLayout(self)
        layout.addWidget(self.grid)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_channels(self) -> list[int]:
        return self.grid.checked_channels()
