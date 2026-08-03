from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QInputDialog,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QToolBar,
    QToolButton,
    QWidget,
)

from engine.simulator import Simulator
from src import recent_projects
from src.modules.editor_dock import EditorDock
from src.modules.input_dock import InputDock
from src.modules.log_dock import LogDock
from src.modules.monitor_dock import MonitorDock
from src.modules.output_dock import OutputDock
from src.modules.project_tree_dock import ProjectTreeDock
from src.project import EXTENSION as PROJECT_EXTENSION
from src.project import Project, ensure_extension
from src.ui.highlight_settings_dialog import HighlightSettingsDialog
from src.ui.theme_manager import load_active_theme
from src.ui.theme_settings_dialog import ThemeSettingsDialog

PROJECT_FILE_FILTER = f"Проекты StormworksIDE (*{PROJECT_EXTENSION})"

APP_ICON = Path(__file__).resolve().parent.parent.parent / "Stormworks_IDE.ico"

ICONS_DIR = Path(__file__).resolve().parent.parent / "icons"
ICON_MENU = ICONS_DIR / "menu_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_PLAY = ICONS_DIR / "play_arrow_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_STOP = ICONS_DIR / "stop_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_PAUSE = ICONS_DIR / "pause_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_RESUME = ICONS_DIR / "resume_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"

SIMULATION_TICK_MS = 16


def _icon(path: Path) -> QIcon:
    return QIcon(str(path))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("StormworksIDE")
        self.setWindowIcon(_icon(APP_ICON))
        self.resize(1200, 800)

        self.project: Project | None = None
        self.current_file_name: str | None = None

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
        self._load_initial_project()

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

        new_project_action = file_menu.addAction("Новый проект…")
        new_project_action.triggered.connect(self._new_project)
        open_project_action = file_menu.addAction("Открыть проект…")
        open_project_action.triggered.connect(self._open_project)

        self.recent_menu = file_menu.addMenu("Недавние…")
        file_menu.aboutToShow.connect(self._refresh_recent_menu)

        file_menu.addSeparator()

        save_action = file_menu.addAction("Сохранить")
        save_action.triggered.connect(self._save_file)
        save_as_action = file_menu.addAction("Сохранить как…")
        save_as_action.triggered.connect(self._save_file_as)

        file_menu.addSeparator()

        add_file_action = file_menu.addAction("Добавить файл в проект…")
        add_file_action.triggered.connect(self._add_file_to_project)

        file_menu.addSeparator()

        exit_action = file_menu.addAction("Выход")
        exit_action.triggered.connect(self.close)

        file_button = QToolButton(self.toolbar)
        file_button.setIcon(_icon(ICON_MENU))
        file_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        file_button.setToolTip("Файл")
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

        reset_layout_action = self.view_menu.addAction("Восстановить стандартное расположение")
        reset_layout_action.triggered.connect(self._arrange_docks_standard)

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
        dialog = ThemeSettingsDialog(QApplication.instance(), self.editor_dock.highlighter, self.console_dock, self)
        dialog.exec()

    def _setup_run_controls(self) -> None:
        self.run_button = QToolButton(self.toolbar)
        self.run_button.setObjectName("runButton")
        self.run_button.setIcon(_icon(ICON_PLAY))
        self.run_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.run_button.setToolTip("Запуск")
        self.run_button.setCheckable(True)
        self.run_button.toggled.connect(self._on_run_toggled)
        self.toolbar.addWidget(self.run_button)

        self.pause_button = QToolButton(self.toolbar)
        self.pause_button.setObjectName("pauseButton")
        self.pause_button.setIcon(_icon(ICON_PAUSE))
        self.pause_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.pause_button.setToolTip("Пауза")
        self.pause_button.setCheckable(True)
        self.pause_button.setEnabled(False)
        self.pause_button.toggled.connect(self._on_pause_toggled)
        self.toolbar.addWidget(self.pause_button)

        self._simulator: Simulator | None = None
        self._sim_timer = QTimer(self)
        self._sim_timer.setInterval(SIMULATION_TICK_MS)
        self._sim_timer.timeout.connect(self._simulation_tick)

    def _on_run_toggled(self, checked: bool) -> None:
        self.run_button.setIcon(_icon(ICON_STOP if checked else ICON_PLAY))
        self.run_button.setToolTip("Остановить" if checked else "Запуск")
        if checked:
            self._start_simulation()
        else:
            self._stop_simulation()

    def _on_pause_toggled(self, checked: bool) -> None:
        self.pause_button.setIcon(_icon(ICON_RESUME if checked else ICON_PAUSE))
        self.pause_button.setToolTip("Продолжить" if checked else "Пауза")
        if self._simulator is None:
            return
        if checked:
            self._sim_timer.stop()
            self.console_dock.append_pause("Симуляция приостановлена.")
        else:
            self._sim_timer.start()
            self.console_dock.append_pause("Симуляция продолжена.")

    def _start_simulation(self) -> None:
        source = self.editor_dock.editor.toPlainText()
        screen_width, screen_height = self.monitor_dock.selected_size()
        simulator = Simulator(
            on_print=self._log_console,
            on_error=self._log_console_error,
            screen_width=screen_width,
            screen_height=screen_height,
        )
        if not simulator.load(source):
            self.run_button.setChecked(False)
            return

        self._simulator = simulator
        self.pause_button.setEnabled(True)
        self.pause_button.setChecked(False)
        self._sim_timer.start()
        self._log_console("Симуляция запущена.")

    def _stop_simulation(self) -> None:
        self._sim_timer.stop()
        self._simulator = None
        self.pause_button.setEnabled(False)
        self.pause_button.setChecked(False)
        self._log_console("Симуляция остановлена.")

    def _simulation_tick(self) -> None:
        simulator = self._simulator
        if simulator is None:
            return

        self.input_dock.apply_to_bank(simulator.input_bank)
        simulator.tick()
        if self._simulator is None:
            return  # выполнение остановилось из-за ошибки в середине тика

        self.output_dock.update_from_bank(simulator.output_bank)
        self.monitor_dock.screen_widget.update_screen(
            simulator.screen.commands, simulator.screen.width, simulator.screen.height
        )

    def _log_console(self, message: str) -> None:
        self.console_dock.append_message(message)

    def _log_console_error(self, message: str) -> None:
        self.console_dock.append_error(f"[Ошибка] {message}")
        self.run_button.setChecked(False)

    # ---- проект ----
    def _load_initial_project(self) -> None:
        """При запуске пытается открыть предыдущий проект; если не вышло — создаёт новый (в памяти)."""
        last_path = recent_projects.get_last_project()
        if last_path is not None and self._open_project_path(last_path, silent=True):
            return
        self._create_unsaved_project()

    def _create_unsaved_project(self) -> None:
        project = Project.new_unsaved()
        self.project = project
        self.current_file_name = "main.lua"
        self.editor_dock.editor.setPlainText(project.read_file("main.lua"))
        self.project_tree_dock.show_project(project)
        self._update_window_title()

    def _new_project(self) -> None:
        path_str, _ = QFileDialog.getSaveFileName(self, "Новый проект", "", PROJECT_FILE_FILTER)
        if not path_str:
            return

        path = Path(path_str)
        try:
            project = Project.create(path, path.stem)
        except OSError as error:
            QMessageBox.warning(self, "Новый проект", f"Не удалось создать проект: {error}")
            return

        self.project = project
        recent_projects.add_recent_project(project.path)
        self.current_file_name = "main.lua"
        self.editor_dock.editor.setPlainText(project.read_file("main.lua"))
        self.project_tree_dock.show_project(project)
        self._update_window_title()

    def _open_project(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(self, "Открыть проект", "", PROJECT_FILE_FILTER)
        if not path_str:
            return
        self._open_project_path(Path(path_str))

    def _open_project_path(self, path: Path, silent: bool = False) -> bool:
        try:
            project = Project.open(path)
        except (OSError, ValueError) as error:
            if not silent:
                QMessageBox.warning(self, "Открыть проект", f"Не удалось открыть проект: {error}")
            return False

        self.project = project
        recent_projects.add_recent_project(project.path)
        self.project_tree_dock.show_project(project)

        files = project.list_file_names()
        if files:
            self._open_file(files[0])
        else:
            self.current_file_name = None
            self.editor_dock.editor.setPlainText("")
            self._update_window_title()
        return True

    def _refresh_recent_menu(self) -> None:
        self.recent_menu.clear()
        recents = recent_projects.get_recent_projects()
        if not recents:
            empty_action = self.recent_menu.addAction("(пусто)")
            empty_action.setEnabled(False)
            return
        for path in recents:
            action = self.recent_menu.addAction(path.stem)
            action.triggered.connect(lambda _checked=False, p=path: self._open_project_path(p))

    def _ensure_project_path(self) -> bool:
        """Если у проекта ещё нет пути на диске (новый несохранённый проект),
        запрашивает его — как "Сохранить как" для всего проекта целиком."""
        if self.project.path is not None:
            return True
        path_str, _ = QFileDialog.getSaveFileName(self, "Сохранить проект", self.project.name, PROJECT_FILE_FILTER)
        if not path_str:
            return False
        self.project.path = ensure_extension(Path(path_str))
        return True

    def _open_file(self, filename: str) -> None:
        if self.project is None:
            return
        try:
            content = self.project.read_file(filename)
        except KeyError as error:
            QMessageBox.warning(self, "Открыть файл", str(error))
            return

        self.current_file_name = filename
        self.editor_dock.editor.setPlainText(content)
        self._update_window_title()

    def _save_file(self) -> None:
        if self.project is None or self.current_file_name is None:
            self._save_file_as()
            return

        self.project.save_file(self.current_file_name, self.editor_dock.editor.toPlainText())
        if not self._ensure_project_path():
            return
        self.project.save()
        recent_projects.add_recent_project(self.project.path)
        self.project_tree_dock.refresh(self.project)
        self._update_window_title()
        self._log_console(f"Файл «{self.current_file_name}» сохранён.")

    def _save_file_as(self) -> None:
        if self.project is None:
            QMessageBox.information(self, "Сохранить как", "Сначала создайте или откройте проект.")
            return

        name, ok = QInputDialog.getText(
            self, "Сохранить как", "Имя файла (.lua):", text=self.current_file_name or "main.lua"
        )
        if not ok or not name.strip():
            return

        self.current_file_name = self.project.save_file(name.strip(), self.editor_dock.editor.toPlainText())
        if not self._ensure_project_path():
            return
        self.project.save()
        recent_projects.add_recent_project(self.project.path)
        self.project_tree_dock.refresh(self.project)
        self._update_window_title()

    def _add_file_to_project(self) -> None:
        if self.project is None:
            QMessageBox.information(self, "Добавить файл", "Сначала создайте или откройте проект.")
            return

        name, ok = QInputDialog.getText(self, "Добавить файл", "Имя нового файла (.lua):")
        if not ok or not name.strip():
            return

        try:
            filename = self.project.add_file(name.strip())
        except ValueError as error:
            QMessageBox.warning(self, "Добавить файл", str(error))
            return

        if self.project.path is not None:
            self.project.save()
        self.project_tree_dock.refresh(self.project)
        self._open_file(filename)

    def _remove_file_from_project(self, filename: str) -> None:
        if self.project is None:
            return

        answer = QMessageBox.question(self, "Удалить файл", f"Удалить файл «{filename}» из проекта?")
        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            self.project.remove_file(filename)
        except ValueError as error:
            QMessageBox.warning(self, "Удалить файл", str(error))
            return

        if self.project.path is not None:
            self.project.save()
        self.project_tree_dock.refresh(self.project)
        if self.current_file_name == filename:
            self.current_file_name = None
            self.editor_dock.editor.setPlainText("")
            self._update_window_title()

    def _update_window_title(self) -> None:
        if self.project is None:
            self.setWindowTitle("StormworksIDE")
            return
        project_label = self.project.name if self.project.path is not None else f"{self.project.name} (не сохранён)"
        file_part = f" — {self.current_file_name}" if self.current_file_name else ""
        self.setWindowTitle(f"StormworksIDE — {project_label}{file_part}")

    def _setup_docks(self) -> None:
        project_tree_dock = ProjectTreeDock(self)
        self.project_tree_dock = project_tree_dock
        project_tree_dock.fileActivated.connect(self._open_file)
        project_tree_dock.fileAddRequested.connect(self._add_file_to_project)
        project_tree_dock.fileRemoveRequested.connect(self._remove_file_from_project)

        active_theme = load_active_theme()

        editor_dock = EditorDock(self)
        self.editor_dock = editor_dock
        editor_dock.highlighter.import_state(active_theme.get("highlighter", {}))

        console_dock = LogDock(self)
        self.console_dock = console_dock
        console_dock.set_error_color(QColor(active_theme.get("console_error_text", "#FF5555")))
        console_dock.set_pause_color(QColor(active_theme.get("console_pause_text", "#FF671D")))
        output_dock = OutputDock(self)
        self.output_dock = output_dock
        input_dock = InputDock(self)
        self.input_dock = input_dock
        monitor_dock = MonitorDock(self)
        self.monitor_dock = monitor_dock

        self._arrange_docks_standard()

        self._register_dock(project_tree_dock)
        self._register_dock(editor_dock)
        self._register_dock(console_dock)
        self._register_dock(output_dock)
        self._register_dock(input_dock)
        self._register_dock(monitor_dock)

    def _arrange_docks_standard(self) -> None:
        """Расставляет доки по стандартной раскладке: дерево проекта | редактор+консоль
        | вывод-ввод(вкладки)+монитор. Вызывается при первом запуске и по кнопке
        "Вид → Восстановить стандартное расположение" — восстанавливает доки после
        перетаскивания, откола во всплывающее окно или скрытия."""
        project_tree_dock = self.project_tree_dock
        editor_dock = self.editor_dock
        console_dock = self.console_dock
        output_dock = self.output_dock
        input_dock = self.input_dock
        monitor_dock = self.monitor_dock

        docks = (project_tree_dock, editor_dock, console_dock, output_dock, input_dock, monitor_dock)

        # Снимаем флаг плавающего окна, пока док ещё привязан к прежнему месту —
        # setFloating(False) на уже отсоединённом доке (после removeDockWidget)
        # не всегда возвращает его в основную раскладку.
        for dock in docks:
            dock.setFloating(False)

        # Полностью выводим доки из текущего дерева сплиттеров: если этого не
        # сделать, resizeDocks ниже учитывает прежние (перетащенные пользователем)
        # пропорции и раскладка получается перекошенной, хотя формально доки
        # стоят в нужных областях.
        for dock in docks:
            self.removeDockWidget(dock)

        for dock in docks:
            dock.setVisible(True)

        # Сначала фиксируем общий горизонтальный ряд из трёх колонок —
        # дерево проекта | редактор | вывод, — пока каждая колонка ещё
        # состоит из одного дока. Только потом разбиваем колонки редактора
        # и вывода по вертикали: если разбить по вертикали раньше, третья
        # колонка встраивается внутрь вертикального сплиттера редактора,
        # и консоль растягивается на всю ширину под редактором и выводом.
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, project_tree_dock)
        self.splitDockWidget(project_tree_dock, editor_dock, Qt.Orientation.Horizontal)
        self.splitDockWidget(editor_dock, output_dock, Qt.Orientation.Horizontal)

        self.splitDockWidget(editor_dock, console_dock, Qt.Orientation.Vertical)

        # Сначала разбиваем область вывода на верх/низ, и только потом
        # объединяем ввод/вывод во вкладки внутри верхней части —
        # иначе splitDockWidget после tabify присоединит monitor
        # к той же группе вкладок вместо отдельной области.
        self.splitDockWidget(output_dock, monitor_dock, Qt.Orientation.Vertical)
        self.tabifyDockWidget(output_dock, input_dock)
        output_dock.raise_()

        self.resizeDocks([project_tree_dock, editor_dock, output_dock], [1, 3, 3], Qt.Orientation.Horizontal)
        self.resizeDocks([editor_dock, console_dock], [1, 1], Qt.Orientation.Vertical)
        self.resizeDocks([output_dock, monitor_dock], [1, 1], Qt.Orientation.Vertical)

    def _register_dock(self, dock) -> None:
        """Добавляет док в список и кнопку переключения его видимости в меню "Вид"."""
        self._docks.append(dock)
        self.view_menu.addAction(dock.toggleViewAction())
