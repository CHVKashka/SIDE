"""Панель списка мониторов проекта.

Док показывает все мониторы проекта (имя + разрешение) и позволяет:
* добавить новый монитор с выбранным в верхней панели разрешением;
* открыть настройки конкретного монитора (кнопка-шестерёнка) — по сигналу
  `monitorSettingsRequested(id)`;
* удалить монитор (кнопка-корзина) — по сигналу `monitorDeleteRequested(id)`.

Как и остальные доки (`OutputDock`, `ProjectTreeDock`), панель «тупая»: не
хранит `Project` и не мутирует его, только эмитит сигналы; отображение
обновляется через `set_monitors`. Список кастомных размеров общий с
`MonitorResolutionSelector` (QSettings, `Monitor/custom_sizes`); кнопка «+»/
«−» в верхней панели эмитит `customSizesChanged`, чтобы `MainWindow` мог
пересчитать разрешения всех `MonitorDock`.
"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.i18n import t
from src.ui.app_icons import app_icon
from src.ui.widgets.base_dock_widget import BaseDockWidget
from src.ui.widgets.monitor_resolution_selector import MonitorResolutionSelector


class MonitorPanelDock(BaseDockWidget):
    """Док-окно панели мониторов: добавление/список/настройки/удаление."""

    DEFAULT_AREA = Qt.DockWidgetArea.RightDockWidgetArea

    addMonitorRequested = pyqtSignal(int, int)
    monitorSettingsRequested = pyqtSignal(str)
    monitorDeleteRequested = pyqtSignal(str)
    customSizesChanged = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(t("dock.monitor_panel.title"), parent)

    def _setup_ui(self) -> None:
        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)

        self.add_monitor_button = QPushButton(t("monitor_panel.add_monitor"), self.content)
        self.add_monitor_button.setObjectName("MonitorPanel_add_monitor_button")
        self.add_monitor_button.setIcon(app_icon("add"))
        self.add_monitor_button.clicked.connect(self._on_add_monitor_clicked)
        toolbar.addWidget(self.add_monitor_button)

        toolbar.addWidget(QLabel(t("monitor_panel.resolution_label"), self.content))

        self.resolution_selector = MonitorResolutionSelector(self.content)
        self.resolution_selector.customSizesChanged.connect(self.customSizesChanged)
        toolbar.addWidget(self.resolution_selector)

        toolbar.addStretch(1)
        self.content_layout.addLayout(toolbar)

        self.scroll_area = QScrollArea(self.content)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setObjectName("MonitorPanel_scroll")
        self.scroll_container = QWidget()
        self.scroll_container.setObjectName("MonitorPanel_scroll_container")
        self._rows_layout = QVBoxLayout(self.scroll_container)
        self._rows_layout.setContentsMargins(4, 4, 4, 4)
        self._rows_layout.setSpacing(6)
        self._rows_layout.addStretch(1)
        self.scroll_area.setWidget(self.scroll_container)
        self.content_layout.addWidget(self.scroll_area, 1)

        self._rows: list[QWidget] = []

    # ---- верхняя панель ----
    def _on_add_monitor_clicked(self) -> None:
        width, height = self.resolution_selector.selected_size()
        self.addMonitorRequested.emit(width, height)

    # ---- список мониторов ----
    def _clear_rows(self) -> None:
        for row in self._rows:
            self._rows_layout.removeWidget(row)
            # Снимаем родителя сразу: иначе removeWidget + deleteLater оставляют
            # старые строки в findChildren(QWidget, "MonitorPanel_row") до
            # обработки очереди удалений (следующий set_monitors ещё видит их).
            row.setParent(None)
            row.deleteLater()
        self._rows.clear()

    def set_monitors(self, monitors: list[tuple[str, str, int, int]]) -> None:
        """Пересобирает список строк: `(id, name, width, height)` для каждого
        монитора. Кнопки строк эмитят `monitorSettingsRequested(id)`/
        `monitorDeleteRequested(id)`."""
        self._clear_rows()
        for monitor_id, name, width, height in monitors:
            row = self._make_row(monitor_id, name, width, height)
            self._rows_layout.insertWidget(self._rows_layout.count() - 1, row)
            self._rows.append(row)

    def _make_row(self, monitor_id: str, name: str, width: int, height: int) -> QWidget:
        row = QWidget(self.scroll_container)
        row.setObjectName("MonitorPanel_row")
        row.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(8, 4, 6, 4)
        layout.setSpacing(6)

        name_label = QLabel(name, row)
        name_label.setObjectName("MonitorPanel_row_name")
        layout.addWidget(name_label, 1)

        resolution_label = QLabel(f"{width}×{height}", row)
        resolution_label.setObjectName("MonitorPanel_row_resolution")
        layout.addWidget(resolution_label)

        settings_button = QPushButton(row)
        settings_button.setObjectName("MonitorPanel_settings_button")
        settings_button.setIcon(app_icon("settings"))
        settings_button.setFixedSize(30, 30)
        settings_button.setToolTip(t("monitor_panel.settings_tooltip"))
        settings_button.clicked.connect(lambda _checked=False, mid=monitor_id: self.monitorSettingsRequested.emit(mid))
        layout.addWidget(settings_button)

        delete_button = QPushButton(row)
        delete_button.setObjectName("MonitorPanel_delete_button")
        delete_button.setIcon(app_icon("delete"))
        delete_button.setFixedSize(30, 30)
        delete_button.setToolTip(t("monitor_panel.delete_tooltip"))
        delete_button.clicked.connect(lambda _checked=False, mid=monitor_id: self.monitorDeleteRequested.emit(mid))
        layout.addWidget(delete_button)

        row._name_label = name_label
        row._resolution_label = resolution_label
        row._settings_button = settings_button
        row._delete_button = delete_button
        row._monitor_id = monitor_id
        return row

    def refresh_resolutions(self) -> None:
        """Перечитывает кастомные размеры в селекторе разрешения."""
        self.resolution_selector.refresh_custom_sizes()
