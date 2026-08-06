from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton

from src.i18n import t
from src.ui.base_dock_widget import BaseDockWidget
from src.ui.screen_widget import ScreenWidget

BLOCK_PX = 32
SIZE_PRESETS: tuple[tuple[int, int], ...] = (
    (1, 1), (2, 1), (2, 2), (3, 1), (3, 2), (3, 3), (5, 3), (8, 6), (9, 5),
)
DEFAULT_PRESET = (3, 3)


class MonitorDock(BaseDockWidget):
    """Док-окно монитора — превью экрана Stormworks-микроконтроллера (`screen.*`).

    Размер монитора выбирается из стандартных блочных размеров игры
    (1 блок = 32px) и применяется к следующему запуску симуляции.
    Превью можно масштабировать независимо от размера дока (кнопки
    ниже или `Ctrl+колесо` прямо на экране).
    """

    DEFAULT_AREA = Qt.DockWidgetArea.RightDockWidgetArea

    def __init__(self, parent=None):
        super().__init__(t("dock.monitor.title"), parent)

    def _setup_ui(self) -> None:
        size_row = QHBoxLayout()
        size_row.addWidget(QLabel(t("monitor.size_label"), self.content))

        self.size_combo = QComboBox(self.content)
        for blocks_w, blocks_h in SIZE_PRESETS:
            width_px, height_px = blocks_w * BLOCK_PX, blocks_h * BLOCK_PX
            self.size_combo.addItem(f"{blocks_w}×{blocks_h}  ({width_px}×{height_px})", (width_px, height_px))
        self.size_combo.setCurrentIndex(SIZE_PRESETS.index(DEFAULT_PRESET))
        self.size_combo.currentIndexChanged.connect(self._on_size_changed)
        size_row.addWidget(self.size_combo)
        size_row.addStretch()

        zoom_out_button = QPushButton("−", self.content)
        zoom_out_button.setFixedWidth(28)
        size_row.addWidget(zoom_out_button)

        self.zoom_label = QLabel("100%", self.content)
        self.zoom_label.setFixedWidth(40)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        size_row.addWidget(self.zoom_label)

        zoom_in_button = QPushButton("+", self.content)
        zoom_in_button.setFixedWidth(28)
        size_row.addWidget(zoom_in_button)

        self.content_layout.addLayout(size_row)

        self.screen_widget = ScreenWidget(self.content)
        self.content_layout.addWidget(self.screen_widget)

        zoom_out_button.clicked.connect(self.screen_widget.zoom_out)
        zoom_in_button.clicked.connect(self.screen_widget.zoom_in)
        self.screen_widget.zoomChanged.connect(lambda percent: self.zoom_label.setText(f"{percent}%"))

        self._on_size_changed()

    def selected_size(self) -> tuple[int, int]:
        return self.size_combo.currentData()

    def _on_size_changed(self, _index: int = 0) -> None:
        width, height = self.selected_size()
        self.screen_widget.update_screen([], width, height)
