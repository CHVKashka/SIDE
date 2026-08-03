from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMenu,
    QSizePolicy,
    QToolBar,
    QToolButton,
    QWidget,
)

from src.modules.editor_dock import EditorDock
from src.modules.input_dock import InputDock
from src.modules.log_dock import LogDock
from src.modules.monitor_dock import MonitorDock
from src.modules.output_dock import OutputDock
from src.ui.highlight_settings_dialog import HighlightSettingsDialog
from src.ui.theme_settings_dialog import ThemeSettingsDialog


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("StormworksIDE")
        self.resize(1200, 800)

        # Без центрального виджета QMainWindow не может корректно
        # пересчитывать размеры сплиттеров между областями доков —
        # без него нижняя/боковые области не сжимаются меньше половины окна.
        # Максимальный размер 0x0 схлопывает сам виджет, чтобы он не
        # занимал место в центре — вся площадь достаётся докам.
        central_stub = QWidget(self)
        central_stub.setMinimumSize(0, 0)
        central_stub.setMaximumSize(0, 0)
        self.setCentralWidget(central_stub)

        self.setDockOptions(
            QMainWindow.DockOption.AllowNestedDocks
            | QMainWindow.DockOption.AllowTabbedDocks
            | QMainWindow.DockOption.AnimatedDocks
            | QMainWindow.DockOption.GroupedDragging
        )

        # Нижняя область растягивается на всю ширину окна, а не
        # зажимается между левой/правой областями в углах.
        self.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.BottomDockWidgetArea)
        self.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.BottomDockWidgetArea)

        self._docks = []

        self._setup_toolbar()
        self._setup_docks()

    def _setup_toolbar(self) -> None:
        self.toolbar = QToolBar("Основная панель", self)
        self.toolbar.setMovable(False)
        self.toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.toolbar)

        self._setup_file_menu()
        self._setup_view_menu()

        # Растягивающийся спейсер отодвигает кнопки запуска в правый край тулбара.
        spacer = QWidget(self.toolbar)
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.toolbar.addWidget(spacer)

        self._setup_run_controls()

    def _setup_file_menu(self) -> None:
        file_menu = QMenu("Файл", self)
        exit_action = file_menu.addAction("Выход")
        exit_action.triggered.connect(self.close)

        file_button = QToolButton(self.toolbar)
        file_button.setText("Файл")
        file_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        file_button.setMenu(file_menu)
        self.toolbar.addWidget(file_button)

    def _setup_view_menu(self) -> None:
        self.view_menu = QMenu("Вид", self)

        themes_menu = self.view_menu.addMenu("Темы")
        appearance_action = themes_menu.addAction("Внешний вид…")
        appearance_action.triggered.connect(self._open_theme_settings)
        highlight_action = themes_menu.addAction("Настройки синтаксиса…")
        highlight_action.triggered.connect(self._open_highlight_settings)

        self.view_menu.addSeparator()

        view_button = QToolButton(self.toolbar)
        view_button.setText("Вид")
        view_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        view_button.setMenu(self.view_menu)
        self.toolbar.addWidget(view_button)

    def _open_highlight_settings(self) -> None:
        dialog = HighlightSettingsDialog(self.editor_dock.highlighter, self)
        dialog.exec()

    def _open_theme_settings(self) -> None:
        dialog = ThemeSettingsDialog(QApplication.instance(), self)
        dialog.exec()

    def _setup_run_controls(self) -> None:
        self.run_button = QToolButton(self.toolbar)
        self.run_button.setObjectName("runButton")
        self.run_button.setText("Запуск")
        self.run_button.setCheckable(True)
        self.toolbar.addWidget(self.run_button)

        self.pause_button = QToolButton(self.toolbar)
        self.pause_button.setObjectName("pauseButton")
        self.pause_button.setText("Пауза")
        self.pause_button.setCheckable(True)
        self.toolbar.addWidget(self.pause_button)

    def _setup_docks(self) -> None:
        editor_dock = EditorDock(self)
        self.editor_dock = editor_dock
        console_dock = LogDock(self)
        output_dock = OutputDock(self)
        input_dock = InputDock(self)
        monitor_dock = MonitorDock(self)

        # Левый верх: редактор / левый низ: консоль
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, editor_dock)
        self.splitDockWidget(editor_dock, console_dock, Qt.Orientation.Vertical)

        # Правый верх: ввод/вывод во вкладках / правый низ: monitor.
        # Сначала разбиваем область на верх/низ, и только потом
        # объединяем ввод/вывод во вкладки внутри верхней части —
        # иначе splitDockWidget после tabify присоединит monitor
        # к той же группе вкладок вместо отдельной области.
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, output_dock)
        self.splitDockWidget(output_dock, monitor_dock, Qt.Orientation.Vertical)
        self.tabifyDockWidget(output_dock, input_dock)
        output_dock.raise_()

        # Равномерно делим экран: 50/50 по горизонтали (лево/право)
        # и по 50/50 по вертикали в каждой колонке (верх/низ).
        self.resizeDocks([editor_dock, output_dock], [1, 1], Qt.Orientation.Horizontal)
        self.resizeDocks([editor_dock, console_dock], [1, 1], Qt.Orientation.Vertical)
        self.resizeDocks([output_dock, monitor_dock], [1, 1], Qt.Orientation.Vertical)

        self._register_dock(editor_dock)
        self._register_dock(console_dock)
        self._register_dock(output_dock)
        self._register_dock(input_dock)
        self._register_dock(monitor_dock)

    def _register_dock(self, dock) -> None:
        """Добавляет док в список и кнопку переключения его видимости в меню "Вид"."""
        self._docks.append(dock)
        self.view_menu.addAction(dock.toggleViewAction())
