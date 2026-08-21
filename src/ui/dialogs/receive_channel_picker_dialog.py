from PyQt6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QLabel, QVBoxLayout

from src.i18n import t
from src.ui.widgets.channel_grid_widget import ChannelGridWidget


class ReceiveChannelPickerDialog(QDialog):
    """Выбор принимаемых каналов — раздельно для каждого файла-источника
    (в отличие от `ChannelPickerDialog` на стороне трансляции): комбобокс
    выбирает, чью конфигурацию сейчас показывает сетка чекбоксов."""

    def __init__(
        self,
        parent=None,
        title: str | None = None,
        sources: list[str] | None = None,
        channels_by_source: dict[str, list[int]] | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(title or t("channel_picker.default_title"))

        self._sources = list(sources or [])
        self._channels_by_source: dict[str, list[int]] = {
            name: list(channels) for name, channels in (channels_by_source or {}).items()
        }
        self._current_source: str | None = self._sources[0] if self._sources else None

        self.source_combo = QComboBox(self)
        self.grid = ChannelGridWidget(parent=self)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(t("receive_channel_picker.source_label"), self))
        layout.addWidget(self.source_combo)
        layout.addWidget(self.grid)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        # Заполняем комбобокс и грид ДО подключения currentTextChanged — иначе
        # addItems() на первом элементе сразу выстрелит сигнал, и обработчик
        # "сохранить состояние грида под прежний источник" перезапишет только
        # что загруженное состояние первого источника пустым/дефолтным.
        self.source_combo.addItems(self._sources)
        if self._current_source is not None:
            self.grid.set_checked_channels(self._channels_by_source.get(self._current_source, []))
        self.source_combo.currentTextChanged.connect(self._on_source_changed)

    def _on_source_changed(self, name: str) -> None:
        if self._current_source is not None:
            self._channels_by_source[self._current_source] = self.grid.checked_channels()
        self._current_source = name or None
        self.grid.set_checked_channels(self._channels_by_source.get(name, []) if name else [])

    def channels_by_source(self) -> dict[str, list[int]]:
        if self._current_source is not None:
            self._channels_by_source[self._current_source] = self.grid.checked_channels()
        return self._channels_by_source
