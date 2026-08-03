import time
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor, QIcon, QKeySequence
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QToolBar,
    QToolButton,
    QWidget,
)

from engine.simulator_network import SimulatorNetwork, compute_active_connections
from src import recent_projects
from src.modules.connections_dock import ConnectionsDock
from src.modules.editor_dock import EditorDock
from src.modules.input_dock import InputDock
from src.modules.log_dock import LogDock
from src.modules.monitor_dock import MonitorDock
from src.modules.output_dock import OutputDock
from src.modules.project_tree_dock import ProjectTreeDock
from src.project import BroadcastConfig, Project, ReceiveConfig
from src.ui.channel_picker_dialog import ChannelPickerDialog
from src.ui.highlight_settings_dialog import HighlightSettingsDialog
from src.ui.receive_channel_picker_dialog import ReceiveChannelPickerDialog
from src.ui.theme_manager import load_active_theme
from src.ui.theme_settings_dialog import ThemeSettingsDialog

APP_ICON = Path(__file__).resolve().parent.parent.parent / "Stormworks_IDE.ico"

ICONS_DIR = Path(__file__).resolve().parent.parent / "icons"
ICON_MENU = ICONS_DIR / "menu_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_PLAY = ICONS_DIR / "play_arrow_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_STOP = ICONS_DIR / "stop_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_PAUSE = ICONS_DIR / "pause_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_RESUME = ICONS_DIR / "resume_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"

# Скорость симуляции ограничена сверху частотой логики реального Stormworks
# (60 Гц). Интервал таймера — округление 1000/60 вверх, чтобы даже номинально
# не превышать 60 тик/с.
SIMULATION_TICKS_PER_SECOND = 60
SIMULATION_TICK_MS = -(-1000 // SIMULATION_TICKS_PER_SECOND)  # 17 мс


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
        # Пока True, self.editor_dock.editor.textChanged игнорируется —
        # setPlainText() при загрузке файла тоже эмитит textChanged, и без
        # этого флага загрузка файла помечала бы его "не сохранённым".
        self._loading_file = False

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

        # Ctrl+S — сохранить только текущий файл; Ctrl+Shift+S — сохранить
        # все файлы проекта + метаданные (project.json) разом. Оба действия
        # также добавлены напрямую в окно (self.addAction), а не только в
        # это меню — иначе горячие клавиши не работали бы, пока меню закрыто:
        # меню открывается только из кнопки на тулбаре, а не через QMenuBar.
        save_file_action = file_menu.addAction("Сохранить файл")
        save_file_action.setShortcut(QKeySequence.StandardKey.Save)
        save_file_action.triggered.connect(self._save_current_file)
        self.addAction(save_file_action)

        save_project_action = file_menu.addAction("Сохранить проект")
        save_project_action.setShortcut(QKeySequence("Ctrl+Shift+S"))
        save_project_action.triggered.connect(self._save_project)
        self.addAction(save_project_action)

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
        # Слева от кнопки запуска — текущая скорость исполнения скрипта
        # (фактически замеренное число тиков в секунду).
        self.speed_label = QLabel("Скорость: —", self.toolbar)
        self.speed_label.setToolTip(f"Скорость исполнения скрипта (максимум {SIMULATION_TICKS_PER_SECOND} тик/с)")
        self.toolbar.addWidget(self.speed_label)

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

        self._network: SimulatorNetwork | None = None
        self._sim_timer = QTimer(self)
        self._sim_timer.setInterval(SIMULATION_TICK_MS)
        self._sim_timer.timeout.connect(self._simulation_tick)
        self._tick_window_start = 0.0
        self._tick_window_count = 0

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
        if self._network is None:
            return
        if checked:
            self._sim_timer.stop()
            self.console_dock.append_pause("Симуляция приостановлена.")
        else:
            self._sim_timer.start()
            self.console_dock.append_pause("Симуляция продолжена.")

    def _start_simulation(self) -> None:
        if self.project is None or self.current_file_name is None:
            self.run_button.setChecked(False)
            return

        screen_width, screen_height = self.monitor_dock.selected_size()
        network = SimulatorNetwork(
            on_print=self._log_network_print,
            on_error=self._log_network_error,
            screen_width=screen_width,
            screen_height=screen_height,
        )
        # Весь проект — сеть из виртуальных МК (по одному на lua-файл); для
        # текущего открытого файла берём живой буфер редактора, а не
        # сохранённое содержимое — как и раньше, несохранённые правки
        # учитываются сразу.
        sources = dict(self.project.files)
        sources[self.current_file_name] = self.editor_dock.editor.toPlainText()
        network.load(sources)

        current_sim = network.simulators.get(self.current_file_name)
        if current_sim is None or not current_sim.is_loaded:
            self.run_button.setChecked(False)
            return

        self._network = network
        self.pause_button.setEnabled(True)
        self.pause_button.setChecked(False)
        self._tick_window_start = time.monotonic()
        self._tick_window_count = 0
        self.speed_label.setText("Скорость: 0 тик/с")
        self._sim_timer.start()
        self._log_console("Симуляция запущена.")

    def _stop_simulation(self) -> None:
        self._sim_timer.stop()
        self._network = None
        self.pause_button.setEnabled(False)
        self.pause_button.setChecked(False)
        self.speed_label.setText("Скорость: —")
        self._log_console("Симуляция остановлена.")

    def _simulation_tick(self) -> None:
        network = self._network
        if network is None:
            return

        current_sim = network.simulators.get(self.current_file_name)
        if current_sim is not None:
            self.input_dock.apply_to_bank(current_sim.input_bank)  # ручные значения дока — сначала

        network.apply_routing(self.project)  # маршрутизация перетирает только "подключённые" каналы
        network.tick_all()
        if self._network is None:
            return  # выполнение остановилось из-за ошибки в текущем файле в середине тика

        current_sim = network.simulators.get(self.current_file_name)
        if current_sim is not None:
            self.output_dock.update_from_bank(current_sim.output_bank)
            self.monitor_dock.screen_widget.update_screen(
                current_sim.screen.commands, current_sim.screen.width, current_sim.screen.height
            )

        self._update_speed_label()

    def _update_speed_label(self) -> None:
        """Раз в полсекунды пересчитывает измеренную скорость исполнения
        (тик/с) и показывает её в тулбаре, не превышая заявленного максимума."""
        self._tick_window_count += 1
        elapsed = time.monotonic() - self._tick_window_start
        if elapsed < 0.5:
            return
        ticks_per_second = min(self._tick_window_count / elapsed, SIMULATION_TICKS_PER_SECOND)
        self._tick_window_count = 0
        self._tick_window_start = time.monotonic()
        self.speed_label.setText(f"Скорость: {ticks_per_second:.0f} тик/с")

    def _log_console(self, message: str) -> None:
        self.console_dock.append_message(message)

    def _log_console_error(self, message: str) -> None:
        self.console_dock.append_error(f"[Ошибка] {message}")
        self.run_button.setChecked(False)

    def _log_network_print(self, filename: str, message: str) -> None:
        self.console_dock.append_message(f"[{filename}] {message}")

    def _log_network_error(self, filename: str, message: str) -> None:
        """Ошибка одного файла сети не должна глушить остальные — сеть
        останавливается только если упал ИМЕННО текущий открытый файл
        (тот, что показывают доки)."""
        self.console_dock.append_error(f"[Ошибка] [{filename}] {message}")
        if filename == self.current_file_name:
            self.run_button.setChecked(False)

    # ---- проект ----
    def _load_initial_project(self) -> None:
        """При запуске пытается открыть предыдущий проект; если не вышло — создаёт новый (в памяти)."""
        last_path = recent_projects.get_last_project()
        if last_path is not None and self._open_project_path(last_path, silent=True):
            return
        self._create_unsaved_project()

    def _set_editor_text(self, text: str) -> None:
        """`setPlainText`, помеченный так, чтобы `_on_editor_text_changed` не
        принял загрузку файла за правку пользователя и не пометил его "не сохранён"."""
        self._loading_file = True
        self.editor_dock.editor.setPlainText(text)
        self._loading_file = False

    def _create_unsaved_project(self) -> None:
        project = Project.new_unsaved()
        self.project = project
        self.current_file_name = "main.lua"
        self._set_editor_text(project.read_file("main.lua"))
        self.project_tree_dock.show_project(project)
        self._update_window_title()
        self._refresh_routing_ui()

    def _new_project(self) -> None:
        """Проект — папка на диске: спрашиваем название, потом папку, куда
        её положить, и создаём/сохраняем сразу же (второй раз называть не
        придётся — дальше проект просто открывается по пути)."""
        name, ok = QInputDialog.getText(self, "Новый проект", "Название проекта:")
        if not ok or not name.strip():
            return
        name = name.strip()

        parent_str = QFileDialog.getExistingDirectory(self, "Новый проект — выберите папку")
        if not parent_str:
            return

        path = Path(parent_str) / name
        if path.exists():
            QMessageBox.warning(self, "Новый проект", f"Папка «{path}» уже существует.")
            return

        try:
            project = Project.create(path, name)
        except OSError as error:
            QMessageBox.warning(self, "Новый проект", f"Не удалось создать проект: {error}")
            return

        self.project = project
        recent_projects.add_recent_project(project.path)
        self.current_file_name = "main.lua"
        self._set_editor_text(project.read_file("main.lua"))
        self.project_tree_dock.show_project(project)
        self._update_window_title()
        self._refresh_routing_ui()

    def _open_project(self) -> None:
        path_str = QFileDialog.getExistingDirectory(self, "Открыть проект")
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
            self._set_editor_text("")
            self._update_window_title()
            self._refresh_routing_ui()
        return True

    def _refresh_recent_menu(self) -> None:
        self.recent_menu.clear()
        recents = recent_projects.get_recent_projects()
        if not recents:
            empty_action = self.recent_menu.addAction("(пусто)")
            empty_action.setEnabled(False)
            return
        for path in recents:
            action = self.recent_menu.addAction(path.name)
            action.triggered.connect(lambda _checked=False, p=path: self._open_project_path(p))

    def _ensure_project_path(self) -> bool:
        """Если у проекта ещё нет папки на диске (новый несохранённый проект),
        запрашивает название и папку — как при "Новый проект", но для уже
        существующего в памяти проекта (например, дефолтного при первом запуске)."""
        if self.project.path is not None:
            return True

        name, ok = QInputDialog.getText(self, "Сохранить проект", "Название проекта:", text=self.project.name)
        if not ok or not name.strip():
            return False

        parent_str = QFileDialog.getExistingDirectory(self, "Сохранить проект — выберите папку")
        if not parent_str:
            return False

        self.project.name = name.strip()
        self.project.path = Path(parent_str) / self.project.name
        return True

    def _open_file(self, filename: str) -> None:
        if self.project is None:
            return
        try:
            content = self.project.read_file(filename)
        except KeyError as error:
            QMessageBox.warning(self, "Открыть файл", str(error))
            return

        # Буфер редактора синхронизируется в память ПЕРЕД переключением —
        # иначе несохранённые правки в прежнем файле молча терялись бы.
        if self.current_file_name is not None and self.current_file_name != filename:
            self.project.save_file(self.current_file_name, self.editor_dock.editor.toPlainText())

        self.current_file_name = filename
        self._set_editor_text(content)
        self._update_window_title()
        self._refresh_routing_ui()
        self._refresh_channel_values_ui()

    def _on_editor_text_changed(self) -> None:
        """Помечает текущий файл "не сохранён" (точка в дереве проекта) при
        первой же правке после загрузки."""
        if self._loading_file or self.project is None or self.current_file_name is None:
            return
        if self.current_file_name not in self.project.dirty:
            self.project.dirty.add(self.current_file_name)
            self.project_tree_dock.refresh(self.project)

    def _save_current_file(self) -> None:
        """Сохраняет на диск только текущий файл (Ctrl+S)."""
        if self.project is None or self.current_file_name is None:
            return

        self.project.save_file(self.current_file_name, self.editor_dock.editor.toPlainText())
        if not self._ensure_project_path():
            return
        self.project.write_file(self.current_file_name)
        recent_projects.add_recent_project(self.project.path)
        self.project_tree_dock.refresh(self.project)
        self._update_window_title()
        self._log_console(f"Файл «{self.current_file_name}» сохранён.")

    def _save_project(self) -> None:
        """Сохраняет весь проект: все файлы на диск + метаданные (project.json),
        т.е. настройки трансляции/приёма каналов (Ctrl+Shift+S)."""
        if self.project is None:
            return

        if self.current_file_name is not None:
            self.project.save_file(self.current_file_name, self.editor_dock.editor.toPlainText())
        if not self._ensure_project_path():
            return
        self.project.write_all_files()
        self.project.save()
        recent_projects.add_recent_project(self.project.path)
        self.project_tree_dock.refresh(self.project)
        self._update_window_title()
        self._log_console("Проект сохранён.")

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
        self.project.write_file(self.current_file_name)
        recent_projects.add_recent_project(self.project.path)
        self.project_tree_dock.refresh(self.project)
        self._update_window_title()
        self._refresh_routing_ui()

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
            self.project.write_file(filename)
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
            self.project.save()  # метаданные могли измениться — вычищены ссылки на удалённый файл
        self.project_tree_dock.refresh(self.project)
        if self.current_file_name == filename:
            self.current_file_name = None
            self._set_editor_text("")
            self._update_window_title()
        self._refresh_routing_ui()

    def _update_window_title(self) -> None:
        if self.project is None:
            self.setWindowTitle("StormworksIDE")
            return
        project_label = self.project.name if self.project.path is not None else f"{self.project.name} (не сохранён)"
        file_part = f" — {self.current_file_name}" if self.current_file_name else ""
        self.setWindowTitle(f"StormworksIDE — {project_label}{file_part}")

    # ---- трансляция/приём каналов между файлами проекта ----
    def _refresh_channel_routing_config_ui(self) -> None:
        """Дропдауны + вкл/выкл кнопок выбора каналов в OutputDock/InputDock —
        под текущий открытый файл. Вызывается при каждой смене текущего файла
        и при каждом изменении состава файлов проекта, независимо от того,
        запущена ли симуляция."""
        if self.project is None or self.current_file_name is None:
            self.output_dock.set_available_files([])
            self.output_dock.set_broadcast_state("none", [], [])
            self.input_dock.set_available_files([])
            self.input_dock.set_receive_state([])
            return

        other_files = [name for name in self.project.list_file_names() if name != self.current_file_name]

        self.output_dock.set_available_files(other_files)
        broadcast_cfg = self.project.broadcast.get(self.current_file_name, BroadcastConfig())
        self.output_dock.set_broadcast_state(broadcast_cfg.targets, broadcast_cfg.numbers, broadcast_cfg.bools)

        self.input_dock.set_available_files(other_files)
        receive_cfg = self.project.receive.get(self.current_file_name, ReceiveConfig())
        self.input_dock.set_receive_state(receive_cfg.sources)

    def _refresh_connections_graph(self) -> None:
        """Граф связей файлов проекта — узлы и стрелки только по реально
        работающим связям (см. `compute_active_connections`)."""
        if self.project is None:
            self.connections_dock.set_graph([], [])
            return
        self.connections_dock.set_graph(self.project.list_file_names(), compute_active_connections(self.project))

    def _refresh_routing_ui(self) -> None:
        """Дропдауны/кнопки в OutputDock/InputDock + граф связей — везде, где
        меняется конфигурация трансляции/приёма или состав файлов проекта."""
        self._refresh_channel_routing_config_ui()
        self._refresh_connections_graph()

    def _refresh_channel_values_ui(self) -> None:
        """Значения каналов в доках (числа/булевы, экран монитора) — только
        когда сеть уже запущена, чтобы переключение текущего файла сразу
        показывало его состояние, а не ждало следующего тика."""
        network = self._network
        if network is None or self.current_file_name is None:
            return
        simulator = network.simulators.get(self.current_file_name)
        if simulator is None:
            return
        self.input_dock.load_from_bank(simulator.input_bank)
        self.output_dock.update_from_bank(simulator.output_bank)
        self.monitor_dock.screen_widget.update_screen(
            simulator.screen.commands, simulator.screen.width, simulator.screen.height
        )

    def _on_output_broadcast_targets_changed(self, targets: object) -> None:
        if self.project is None or self.current_file_name is None:
            return
        self.project.get_broadcast(self.current_file_name).targets = targets
        self._refresh_routing_ui()

    def _open_output_digital_dialog(self) -> None:
        if self.project is None or self.current_file_name is None:
            return
        cfg = self.project.get_broadcast(self.current_file_name)
        dialog = ChannelPickerDialog(self, "Цифровые выходы — транслируемые числовые каналы", selected=cfg.numbers)
        if dialog.exec():
            cfg.numbers = dialog.selected_channels()
            self._refresh_routing_ui()

    def _open_output_logic_dialog(self) -> None:
        if self.project is None or self.current_file_name is None:
            return
        cfg = self.project.get_broadcast(self.current_file_name)
        dialog = ChannelPickerDialog(self, "Логические выходы — транслируемые булевы каналы", selected=cfg.bools)
        if dialog.exec():
            cfg.bools = dialog.selected_channels()
            self._refresh_routing_ui()

    def _on_input_receive_sources_changed(self, sources: object) -> None:
        if self.project is None or self.current_file_name is None:
            return
        self.project.get_receive(self.current_file_name).sources = list(sources) if isinstance(sources, list) else []
        self._refresh_routing_ui()

    def _open_input_digital_dialog(self) -> None:
        if self.project is None or self.current_file_name is None:
            return
        cfg = self.project.get_receive(self.current_file_name)
        dialog = ReceiveChannelPickerDialog(
            self, "Цифровые входы — принимаемые числовые каналы", sources=cfg.sources, channels_by_source=cfg.numbers
        )
        if dialog.exec():
            cfg.numbers = dialog.channels_by_source()
            self._refresh_routing_ui()

    def _open_input_logic_dialog(self) -> None:
        if self.project is None or self.current_file_name is None:
            return
        cfg = self.project.get_receive(self.current_file_name)
        dialog = ReceiveChannelPickerDialog(
            self, "Логические входы — принимаемые булевы каналы", sources=cfg.sources, channels_by_source=cfg.bools
        )
        if dialog.exec():
            cfg.bools = dialog.channels_by_source()
            self._refresh_routing_ui()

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
        editor_dock.editor.textChanged.connect(self._on_editor_text_changed)

        console_dock = LogDock(self)
        self.console_dock = console_dock
        console_dock.set_error_color(QColor(active_theme.get("console_error_text", "#FF5555")))
        console_dock.set_pause_color(QColor(active_theme.get("console_pause_text", "#FF671D")))
        output_dock = OutputDock(self)
        self.output_dock = output_dock
        output_dock.broadcastTargetsChanged.connect(self._on_output_broadcast_targets_changed)
        output_dock.digitalChannelsButtonClicked.connect(self._open_output_digital_dialog)
        output_dock.logicChannelsButtonClicked.connect(self._open_output_logic_dialog)

        input_dock = InputDock(self)
        self.input_dock = input_dock
        input_dock.receiveSourcesChanged.connect(self._on_input_receive_sources_changed)
        input_dock.digitalChannelsButtonClicked.connect(self._open_input_digital_dialog)
        input_dock.logicChannelsButtonClicked.connect(self._open_input_logic_dialog)

        monitor_dock = MonitorDock(self)
        self.monitor_dock = monitor_dock

        connections_dock = ConnectionsDock(self)
        self.connections_dock = connections_dock

        self._arrange_docks_standard()

        self._register_dock(project_tree_dock)
        self._register_dock(editor_dock)
        self._register_dock(console_dock)
        self._register_dock(output_dock)
        self._register_dock(input_dock)
        self._register_dock(monitor_dock)
        self._register_dock(connections_dock)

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
        connections_dock = self.connections_dock

        docks = (project_tree_dock, editor_dock, console_dock, output_dock, input_dock, monitor_dock, connections_dock)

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
        self.tabifyDockWidget(monitor_dock, connections_dock)
        output_dock.raise_()
        monitor_dock.raise_()

        self.resizeDocks([project_tree_dock, editor_dock, output_dock], [1, 3, 3], Qt.Orientation.Horizontal)
        self.resizeDocks([editor_dock, console_dock], [1, 1], Qt.Orientation.Vertical)
        self.resizeDocks([output_dock, monitor_dock], [1, 1], Qt.Orientation.Vertical)

    def _register_dock(self, dock) -> None:
        """Добавляет док в список и кнопку переключения его видимости в меню "Вид"."""
        self._docks.append(dock)
        self.view_menu.addAction(dock.toggleViewAction())
