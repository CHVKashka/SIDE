import json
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
from src import libraries, recent_projects
from src.modules.connections_dock import ConnectionsDock
from src.modules.editor_dock import EditorDock
from src.modules.input_dock import InputDock
from src.modules.libraries_dock import LibrariesDock
from src.modules.log_dock import LogDock
from src.modules.monitor_dock import MonitorDock
from src.modules.output_dock import OutputDock
from src.modules.project_tree_dock import ProjectTreeDock
from src.project import BroadcastConfig, Project, ReceiveConfig
from src.ui.channel_picker_dialog import ChannelPickerDialog
from src.ui.highlight_settings_dialog import HighlightSettingsDialog
from src.ui.receive_channel_picker_dialog import ReceiveChannelPickerDialog
from src.ui.settings import get_settings
from src.ui.theme_manager import load_active_theme
from src.ui.theme_settings_dialog import ThemeSettingsDialog

LIBRARIES_ENABLED_SETTING = "Libraries/enabled"
LIBRARY_TAB_COLOR = "#4CAF50"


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

# Справочная информация по модулям (докам) для меню «Справка».
MODULE_HELP = (
    (
        "Дерево проекта",
        "Список `.lua`-файлов открытого проекта. Двойной клик по файлу "
        "открывает его в редакторе.\n\n"
        "Все действия — в контекстном меню (ПКМ): «Добавить файл» — новая "
        "запись в проект, «Переименовать» и «Удалить» — операции над файлом "
        "под курсором. Точка «•» у имени отмечает несохранённые изменения.",
    ),
    (
        "Библиотеки",
        "Личные наборы Lua-функций, хранящиеся отдельно от проекта (по одному "
        "`.lua`-файлу на библиотеку).\n\n"
        "Галочка «Использовать» включает функции библиотеки в автонабор "
        "редактора и подсвечивает их зелёным в файлах проекта. «Применить» "
        "вставляет использованные функции в текущий файл, «Отключить» убирает "
        "вставленный блок.\n\n"
        "Действия — в контекстном меню (ПКМ): «Создать», «Открыть», "
        "«Применить», «Отключить», «Переименовать», «Удалить».",
    ),
    (
        "Редактор",
        "Редактор Lua-кода с подсветкой синтаксиса и автонабором.\n\n"
        "Поиск по документу — кнопка «Поиск» или Ctrl+F. Внизу — счётчик "
        "символов (лимит файла микроконтроллера — 8192).\n\n"
        "«Сжать» с выбранным режимом минификации создаёт файл «<имя>_minify.lua» "
        "с сжатым кодом рядом с исходным (исходник не меняется).",
    ),
    (
        "Консоль",
        "Вывод `print()` и ошибок исполнения скриптов. Ошибки — красным, "
        "сообщения о паузе — оранжевым.\n\n"
        "«Лимит строк» ограничивает число хранимых строк, «Автопрокрутка» "
        "следует за последней строкой. Поиск по содержимому — кнопка «Поиск» "
        "или Ctrl+F (совпадения подсвечиваются, текущее — ярче).",
    ),
    (
        "Вывод",
        "Каналы вывода (`output.setBool`/`output.setNumber`) — вкладки "
        "Number и Boolean с карточками каналов, обновляются симулятором "
        "каждый тик.\n\n"
        "Карточка канала появляется, только когда скрипт реально записал "
        "канал (`output.setNumber`/`output.setBool`), и держит последнее "
        "значение.\n\n"
        "«Транслировать выход» направляет каналы в другие файлы проекта: "
        "«не отправлять», «во все» или в выбранные файлы. Кнопки выбора "
        "задают номера транслируемых числовых/логических каналов.",
    ),
    (
        "Ввод",
        "Каналы ввода (`input.getBool`/`input.getNumber`).\n\n"
        "Вкладки Number и Boolean: дропдаун канала и «Добавить», ниже "
        "скроллится список карточек источников (точные значения, осцилляция, "
        "кнопки с хоткеями). Верхняя панель — приём каналов из других файлов "
        "проекта.",
    ),
    (
        "Монитор",
        "Превью экрана Stormworks-микроконтроллера (`screen.*`).\n\n"
        "«Размер» — стандартные блочные размеры игры (1 блок = 32px), "
        "применяется к следующему запуску симуляции. Масштаб превью — кнопки "
        "−/100%/+ или Ctrl+колесо; граница разрешения обведена красным.",
    ),
    (
        "Связи файлов",
        "Граф связей файлов проекта: узлы — lua-файлы, стрелки — реально "
        "работающие связи трансляции/приёма каналов (когда обе стороны "
        "согласны). На стрелке — число транслируемых числовых/логических "
        "каналов.\n\n"
        "Колесо мыши — зум, перетаскивание левой кнопкой — перемещение "
        "холста.",
    ),
)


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
        # Имена открытых во вкладках редактора файлов, в порядке вкладок.
        self._open_tabs: list[str] = []
        # Вкладки, показывающие файлы библиотек (эталоны), а не файлы проекта.
        self._library_tabs: set[str] = set()
        self._library_dirty: set[str] = set()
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

        raw = get_settings().value(LIBRARIES_ENABLED_SETTING, "")
        if isinstance(raw, (list, tuple)):
            enabled = [str(name) for name in raw]
        elif isinstance(raw, str) and raw:
            try:
                parsed = json.loads(raw)
            except (TypeError, ValueError):
                parsed = []
            enabled = [str(name) for name in parsed] if isinstance(parsed, list) else []
        else:
            enabled = []
        self._enabled_libraries: set[str] = set(enabled)
        self._refresh_libraries_dock()
        self._refresh_library_completions_and_highlight()

    def _setup_toolbar(self) -> None:
        self.toolbar = QToolBar("Основная панель", self)
        self.toolbar.setMovable(False)
        self.toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.toolbar)

        self._setup_file_menu()
        self._setup_view_menu()
        self._setup_help_menu()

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

    def _setup_help_menu(self) -> None:
        help_menu = QMenu("Справка", self)
        for title, text in MODULE_HELP:
            action = help_menu.addAction(title)
            action.triggered.connect(
                lambda _checked=False, t=title, x=text: self._show_module_help(t, x)
            )

        help_button = QToolButton(self.toolbar)
        help_button.setText("Справка")
        help_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        help_button.setMenu(help_menu)
        self.toolbar.addWidget(help_button)

    def _show_module_help(self, title: str, text: str) -> None:
        QMessageBox.about(self, f"Справка — {title}", text)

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
        self._update_editor_library_style()

    def _create_unsaved_project(self) -> None:
        project = Project.new_unsaved()
        self.project = project
        self.current_file_name = "main.lua"
        self._open_tabs = ["main.lua"]
        self._library_tabs = set()
        self._library_dirty = set()
        self._set_editor_text(project.read_file("main.lua"))
        self.project_tree_dock.show_project(project)
        self._sync_tabs()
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
        self._open_tabs = ["main.lua"]
        self._library_tabs = set()
        self._library_dirty = set()
        self._set_editor_text(project.read_file("main.lua"))
        self.project_tree_dock.show_project(project)
        self._sync_tabs()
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
        self._open_tabs = []
        self._library_tabs = set()
        self._library_dirty = set()

        files = project.list_file_names()
        if files:
            self._open_file(files[0])
        else:
            self.current_file_name = None
            self._set_editor_text("")
            self._sync_tabs()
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

    # ---- вкладки открытых файлов ----
    def _is_tab_dirty(self, filename: str) -> bool:
        if filename in self._library_tabs:
            return filename in self._library_dirty
        return self.project is not None and filename in self.project.dirty

    def _style_tab(self, index: int, filename: str) -> None:
        """Зелёный текст вкладок файлов библиотек (эталонов)."""
        tabs = self.editor_dock.tabs
        if filename in self._library_tabs:
            tabs.setTabTextColor(index, QColor(LIBRARY_TAB_COLOR))
        else:
            tabs.setTabTextColor(index, QColor())

    def _sync_tabs(self) -> None:
        """Перестраивает вкладки редактора под `_open_tabs`. Текст «• имя» —
        у файлов с несохранёнными изменениями. Вся перестройка идёт с
        заблокированными сигналами, чтобы не эмитить `currentChanged` при
        загрузке/смене проекта — текущую вкладку в конце выставляет сама
        MainWindow через `current_file_name`."""
        if self.project is None:
            return
        tabs = self.editor_dock.tabs
        tabs.blockSignals(True)
        while tabs.count():
            tabs.removeTab(0)
        for filename in self._open_tabs:
            label = f"• {filename}" if self._is_tab_dirty(filename) else filename
            index = tabs.addTab(label)
            tabs.setTabData(index, filename)
            self._style_tab(index, filename)
        if self.current_file_name in self._open_tabs:
            tabs.setCurrentIndex(self._open_tabs.index(self.current_file_name))
        tabs.blockSignals(False)

    def _update_tab_markers(self) -> None:
        """Обновляет только маркеры «•» на вкладках — без перестройки
        (когда поменялся лишь dirty-флаг текущего/открытого файла)."""
        if self.project is None:
            return
        tabs = self.editor_dock.tabs
        tabs.blockSignals(True)
        for index, filename in enumerate(self._open_tabs):
            label = f"• {filename}" if self._is_tab_dirty(filename) else filename
            tabs.setTabText(index, label)
        tabs.blockSignals(False)

    def _on_editor_tab_changed(self, index: int) -> None:
        if self.project is None:
            return
        if index < 0 or index >= len(self._open_tabs):
            return
        filename = self._open_tabs[index]
        if filename == self.current_file_name:
            return
        self._open_tab(filename)

    def _on_editor_tab_close_requested(self, index: int) -> None:
        if 0 <= index < len(self._open_tabs):
            self._close_editor_tab(self._open_tabs[index])

    def _on_editor_tab_middle_clicked(self, filename: str) -> None:
        self._close_editor_tab(filename)

    def _close_editor_tab(self, filename: str, prompt: bool = True) -> None:
        """Закрывает вкладку файла (сам файл остаётся в проекте или в папке
        библиотек). Несохранённый файл спрашиваем, сохранить ли перед
        закрытием. `prompt=False` закрывает без сохранения (удаление файла)."""
        if filename not in self._open_tabs:
            return

        if prompt and self._is_tab_dirty(filename):
            answer = QMessageBox.question(
                self,
                "Сохранить файл",
                f"Файл «{filename}» содержит несохранённые изменения. Сохранить перед закрытием?",
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
            )
            if answer == QMessageBox.StandardButton.Cancel:
                return
            if answer == QMessageBox.StandardButton.Save:
                if filename in self._library_tabs:
                    libraries.write_library(filename, self.editor_dock.editor.toPlainText())
                    self._library_dirty.discard(filename)
                elif self.project is not None:
                    if filename == self.current_file_name:
                        self.project.save_file(filename, self.editor_dock.editor.toPlainText())
                    try:
                        self.project.write_file(filename)
                    except ValueError:
                        pass  # у проекта ещё нет папки на диске — содержимое уже в памяти

        was_current = filename == self.current_file_name
        self._open_tabs.remove(filename)
        self._library_tabs.discard(filename)
        self._library_dirty.discard(filename)

        if was_current:
            self.current_file_name = None
            if self._open_tabs:
                self._open_tab(self._open_tabs[0])
            else:
                self._set_editor_text("")
                self._sync_tabs()
                self._update_window_title()
                self._refresh_routing_ui()
        else:
            self._sync_tabs()

        self._update_tab_markers()
        if self.project is not None:
            self.project_tree_dock.refresh(self.project)

    def _open_file(self, filename: str) -> None:
        if self.project is None:
            return
        try:
            content = self.project.read_file(filename)
        except KeyError as error:
            QMessageBox.warning(self, "Открыть файл", str(error))
            return

        # Буфер редактора синхронизируется ПЕРЕД переключением — иначе
        # несохранённые правки в прежнем файле молча терялись бы.
        self._flush_current_buffer()

        self._library_tabs.discard(filename)  # это файл проекта, а не библиотека
        if filename not in self._open_tabs:
            self._open_tabs.append(filename)

        self.current_file_name = filename
        self._set_editor_text(content)
        self._sync_tabs()
        self._update_window_title()
        self._refresh_routing_ui()
        self._refresh_channel_values_ui()

    # ---- файлы библиотек в редакторе ----
    def _open_tab(self, filename: str) -> None:
        """Открывает вкладку по имени — файл проекта или файл библиотеки."""
        if filename in self._library_tabs:
            self._open_library(filename)
        else:
            self._open_file(filename)

    def _open_library(self, name: str) -> None:
        """Открывает файл библиотеки в редакторе (зелёная пометка)."""
        if self.project is None:
            return
        try:
            content = libraries.read_library(name)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Открыть библиотеку", str(error))
            return

        self._flush_current_buffer()
        self._library_tabs.add(name)
        if name not in self._open_tabs:
            self._open_tabs.append(name)

        self.current_file_name = name
        self._set_editor_text(content)
        self._sync_tabs()
        self._update_window_title()
        self._refresh_routing_ui()
        self._refresh_channel_values_ui()

    def _flush_current_buffer(self) -> None:
        """Синхронизирует живой буфер редактора: файл проекта — в память
        проекта, файл библиотеки — сразу на диск."""
        name = self.current_file_name
        if name is None:
            return
        if name in self._library_tabs:
            libraries.write_library(name, self.editor_dock.editor.toPlainText())
            self._library_dirty.discard(name)
        elif self.project is not None:
            self.project.save_file(name, self.editor_dock.editor.toPlainText())

    def _update_editor_library_style(self) -> None:
        """Зелёный фон редактора, когда открыт файл библиотеки."""
        self.editor_dock.editor.set_library_mode(self.current_file_name in self._library_tabs)

    def _on_editor_text_changed(self) -> None:
        """Помечает текущий файл "не сохранён" (точка в дереве проекта или
        маркер «•» на вкладке) при первой же правке после загрузки."""
        if self._loading_file or self.current_file_name is None:
            return
        if self.current_file_name in self._library_tabs:
            if self.current_file_name not in self._library_dirty:
                self._library_dirty.add(self.current_file_name)
                self._update_tab_markers()
            return
        if self.project is None:
            return
        if self.current_file_name not in self.project.dirty:
            self.project.dirty.add(self.current_file_name)
            self.project_tree_dock.refresh(self.project)
            self._update_tab_markers()

    def _save_current_file(self) -> None:
        """Сохраняет на диск только текущий файл (Ctrl+S)."""
        if self.current_file_name is None:
            return

        if self.current_file_name in self._library_tabs:
            libraries.write_library(self.current_file_name, self.editor_dock.editor.toPlainText())
            self._library_dirty.discard(self.current_file_name)
            self._update_tab_markers()
            self._update_window_title()
            self._refresh_library_completions_and_highlight()
            self._log_console(f"Библиотека «{self.current_file_name}» сохранена.")
            return

        if self.project is None:
            return
        self.project.save_file(self.current_file_name, self.editor_dock.editor.toPlainText())
        if not self._ensure_project_path():
            return
        self.project.write_file(self.current_file_name)
        recent_projects.add_recent_project(self.project.path)
        self.project_tree_dock.refresh(self.project)
        self._update_tab_markers()
        self._update_window_title()
        self._log_console(f"Файл «{self.current_file_name}» сохранён.")

    def _save_project(self) -> None:
        """Сохраняет весь проект: все файлы на диск + метаданные (project.json),
        т.е. настройки трансляции/приёма каналов (Ctrl+Shift+S)."""
        if self.project is None:
            return

        self._flush_current_buffer()
        if not self._ensure_project_path():
            return
        self.project.write_all_files()
        self.project.save()
        recent_projects.add_recent_project(self.project.path)
        self.project_tree_dock.refresh(self.project)
        self._update_tab_markers()
        self._update_window_title()
        self._log_console("Проект сохранён.")

    def _save_file_as(self) -> None:
        if self.project is None:
            QMessageBox.information(self, "Сохранить как", "Сначала создайте или откройте проект.")
            return
        if self.current_file_name is None:
            return

        self._flush_current_buffer()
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
        self._library_tabs.discard(self.current_file_name)
        if self.current_file_name not in self._open_tabs:
            self._open_tabs.append(self.current_file_name)
        self.project_tree_dock.refresh(self.project)
        self._sync_tabs()
        self._update_tab_markers()
        self._update_editor_library_style()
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

    def _on_minify_requested(self, minified: str) -> None:
        """Кнопка «Сжать» в доке редактора: пишет сжатый код активного файла в
        отдельный файл «<имя>_minify.lua» и открывает его. Исходный файл не
        трогается."""
        if self.project is None or self.current_file_name is None:
            return
        if self.current_file_name in self._library_tabs:
            self._log_console("Сжатие доступно только для файлов проекта, не для библиотек.")
            return

        base = self.current_file_name[:-4] if self.current_file_name.lower().endswith(".lua") else self.current_file_name
        target = f"{base}_minify.lua"
        if target == self.current_file_name:
            return

        self.project.save_file(target, minified)
        if not self._ensure_project_path():
            return
        self.project.write_file(target)
        recent_projects.add_recent_project(self.project.path)
        self.project_tree_dock.refresh(self.project)
        self._open_file(target)
        self._log_console(f"Файл «{target}» создан ({len(minified)} из 8192 символов).")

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
        was_current = filename == self.current_file_name
        if filename in self._open_tabs:
            self._open_tabs.remove(filename)
        self._library_tabs.discard(filename)
        if was_current:
            # Текущий файл удалён из проекта — его буфер больше некуда
            # сохранять, поэтому сбрасываем current_file_name ДО _open_tab,
            # иначе тот сохранил бы буфер удалённого файла обратно в память.
            self.current_file_name = None
            if self._open_tabs:
                self._open_tab(self._open_tabs[0])
            else:
                self._set_editor_text("")
                self._sync_tabs()
                self._update_window_title()
        else:
            self._sync_tabs()
        self._refresh_routing_ui()

    def _rename_file_in_project(self, old_name: str) -> None:
        if self.project is None:
            return
        name, ok = QInputDialog.getText(
            self, "Переименовать файл", "Новое имя файла (.lua):", text=old_name
        )
        if not ok or not name.strip():
            return
        try:
            real = self.project.rename_file(old_name, name.strip())
        except ValueError as error:
            QMessageBox.warning(self, "Переименовать файл", str(error))
            return

        if self.project.path is not None:
            self.project.save()  # ссылки на файл в broadcast/receive могли измениться
        if old_name in self._open_tabs:
            self._open_tabs[self._open_tabs.index(old_name)] = real
        self._library_tabs.discard(old_name)  # это файл проекта, а не библиотека
        if self.current_file_name == old_name:
            self.current_file_name = real
        self.project_tree_dock.refresh(self.project)
        self._sync_tabs()
        self._update_window_title()
        self._refresh_routing_ui()
        self._log_console(f"Файл «{old_name}» переименован в «{real}».")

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

        # Файл библиотеки не участвует в трансляции каналов проекта.
        if self.current_file_name in self._library_tabs:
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
        self.output_dock.update_from_bank(simulator.output_bank)
        self.monitor_dock.screen_widget.update_screen(
            simulator.screen.commands, simulator.screen.width, simulator.screen.height
        )

    # ---- библиотеки ----
    def _save_enabled_libraries(self) -> None:
        """Сохраняет галочки «Использовать» в настройки (JSON-строка, как
        недавние проекты, чтобы имена с запятыми не рвали INI-список)."""
        settings = get_settings()
        if self._enabled_libraries:
            settings.setValue(LIBRARIES_ENABLED_SETTING, json.dumps(sorted(self._enabled_libraries)))
        else:
            settings.remove(LIBRARIES_ENABLED_SETTING)

    def _refresh_libraries_dock(self) -> None:
        """Обновляет список библиотек в доке «Библиотеки» и галочки."""
        self.libraries_dock.show_libraries(libraries.list_libraries(), self._enabled_libraries)

    def _refresh_library_completions_and_highlight(self) -> None:
        """Собирает имена функций всех включённых библиотек и отдаёт их
        подсветке (зелёным в файлах проекта) и автонабору редактора."""
        functions: dict[str, str] = {}
        for name in sorted(self._enabled_libraries):
            try:
                functions.update(libraries.parse_functions(libraries.read_library(name)))
            except (OSError, ValueError):
                continue
        names = sorted(functions)
        self.editor_dock.highlighter.set_library_functions(names)
        self.editor_dock.editor.set_library_functions(names)

    def _mark_project_file_dirty(self) -> None:
        """Помечает текущий файл проекта «не сохранён» — после вставки или
        удаления блока библиотеки (правка не идёт через textChanged, поэтому
        помечаем сами)."""
        if self.project is None or self.current_file_name is None:
            return
        if self.current_file_name in self._library_tabs:
            return
        if self.current_file_name not in self.project.dirty:
            self.project.dirty.add(self.current_file_name)
            self.project_tree_dock.refresh(self.project)
        self._update_tab_markers()

    def _on_library_use_toggled(self, name: str, enabled: bool) -> None:
        if enabled:
            self._enabled_libraries.add(name)
        else:
            self._enabled_libraries.discard(name)
        self._save_enabled_libraries()
        self._refresh_library_completions_and_highlight()
        self._log_console(f"Библиотека «{name}» {'используется' if enabled else 'отключена'}.")

    def _on_library_create_requested(self) -> None:
        name, ok = QInputDialog.getText(self, "Новая библиотека", "Название библиотеки:")
        if not ok or not name.strip():
            return
        try:
            real = libraries.create_library(name.strip())
        except ValueError as error:
            QMessageBox.warning(self, "Новая библиотека", str(error))
            return
        self._refresh_libraries_dock()
        self._open_library(real)
        self._log_console(f"Библиотека «{real}» создана.")

    def _on_library_rename_requested(self, old_name: str) -> None:
        name, ok = QInputDialog.getText(
            self, "Переименовать библиотеку", "Новое название библиотеки:", text=old_name
        )
        if not ok or not name.strip():
            return
        try:
            real = libraries.rename_library(old_name, name.strip())
        except ValueError as error:
            QMessageBox.warning(self, "Переименовать библиотеку", str(error))
            return

        if old_name in self._enabled_libraries:
            self._enabled_libraries.discard(old_name)
            self._enabled_libraries.add(real)
            self._save_enabled_libraries()
        if old_name in self._library_dirty:
            self._library_dirty.discard(old_name)
            self._library_dirty.add(real)
        if old_name in self._open_tabs:
            self._open_tabs[self._open_tabs.index(old_name)] = real
        if old_name in self._library_tabs:
            self._library_tabs.discard(old_name)
            self._library_tabs.add(real)
        if self.current_file_name == old_name:
            self.current_file_name = real
        self._refresh_libraries_dock()
        self._refresh_library_completions_and_highlight()
        self._sync_tabs()
        self._update_window_title()
        self._log_console(f"Библиотека «{old_name}» переименована в «{real}».")

    def _on_library_open_requested(self, name: str) -> None:
        self._open_library(name)

    def _on_library_apply_requested(self, name: str) -> None:
        if self.project is None:
            QMessageBox.information(self, "Библиотеки", "Сначала создайте или откройте проект.")
            return
        if self.current_file_name is None or self.current_file_name in self._library_tabs:
            QMessageBox.information(
                self, "Библиотеки", "Вставить функции можно только в файл проекта."
            )
            return
        try:
            functions = libraries.parse_functions(libraries.read_library(name))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Библиотеки", str(error))
            return
        text = self.editor_dock.editor.toPlainText()
        used = libraries.functions_used(text, functions)
        if not used:
            QMessageBox.information(
                self,
                "Библиотеки",
                f"В текущем файле не используется ни одной функции библиотеки «{name}».",
            )
            return
        self._set_editor_text(libraries.apply_library(text, name, functions, used))
        self._mark_project_file_dirty()
        self._log_console(f"Библиотека «{name}» применена: {', '.join(used)}.")

    def _on_library_disable_requested(self, name: str) -> None:
        if self.project is None or self.current_file_name is None:
            return
        if self.current_file_name in self._library_tabs:
            return
        text = self.editor_dock.editor.toPlainText()
        if libraries.applied_block(text, name) is None:
            QMessageBox.information(
                self, "Библиотеки", f"Блок библиотеки «{name}» не вставлен в текущий файл."
            )
            return
        self._set_editor_text(libraries.remove_library(text, name))
        self._mark_project_file_dirty()
        self._log_console(f"Библиотека «{name}» отключена.")

    def _on_library_delete_requested(self, name: str) -> None:
        answer = QMessageBox.question(self, "Удалить библиотеку", f"Удалить библиотеку «{name}»?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        if name in self._open_tabs:
            self._close_editor_tab(name, prompt=False)
        libraries.delete_library(name)
        self._enabled_libraries.discard(name)
        self._save_enabled_libraries()
        self._refresh_libraries_dock()
        self._refresh_library_completions_and_highlight()
        self._log_console(f"Библиотека «{name}» удалена.")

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
        project_tree_dock.fileRenameRequested.connect(self._rename_file_in_project)
        project_tree_dock.fileRemoveRequested.connect(self._remove_file_from_project)

        libraries_dock = LibrariesDock(self)
        self.libraries_dock = libraries_dock
        libraries_dock.libraryUseToggled.connect(self._on_library_use_toggled)
        libraries_dock.libraryCreateRequested.connect(self._on_library_create_requested)
        libraries_dock.libraryOpenRequested.connect(self._on_library_open_requested)
        libraries_dock.libraryApplyRequested.connect(self._on_library_apply_requested)
        libraries_dock.libraryDisableRequested.connect(self._on_library_disable_requested)
        libraries_dock.libraryRenameRequested.connect(self._on_library_rename_requested)
        libraries_dock.libraryDeleteRequested.connect(self._on_library_delete_requested)

        active_theme = load_active_theme()

        editor_dock = EditorDock(self)
        self.editor_dock = editor_dock
        editor_dock.highlighter.import_state(active_theme.get("highlighter", {}))
        editor_dock.editor.textChanged.connect(self._on_editor_text_changed)
        editor_dock.tabs.currentChanged.connect(self._on_editor_tab_changed)
        editor_dock.tabs.tabCloseRequested.connect(self._on_editor_tab_close_requested)
        editor_dock.tabs.fileCloseRequested.connect(self._on_editor_tab_middle_clicked)
        editor_dock.minifyRequested.connect(self._on_minify_requested)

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
        self._register_dock(libraries_dock)
        self._register_dock(editor_dock)
        self._register_dock(console_dock)
        self._register_dock(output_dock)
        self._register_dock(input_dock)
        self._register_dock(monitor_dock)
        self._register_dock(connections_dock)

    def _arrange_docks_standard(self) -> None:
        """Расставляет доки по стандартной раскладке: дерево проекта | редактор
        | вывод-ввод(вкладки) сверху, консоль — под деревом и редактором,
        монитор — под выводом. Вызывается при первом запуске и по кнопке
        "Вид → Восстановить стандартное расположение" — восстанавливает доки
        после перетаскивания, откола во всплывающее окно или скрытия."""
        project_tree_dock = self.project_tree_dock
        libraries_dock = self.libraries_dock
        editor_dock = self.editor_dock
        console_dock = self.console_dock
        output_dock = self.output_dock
        input_dock = self.input_dock
        monitor_dock = self.monitor_dock
        connections_dock = self.connections_dock

        docks = (
            project_tree_dock,
            libraries_dock,
            editor_dock,
            console_dock,
            output_dock,
            input_dock,
            monitor_dock,
            connections_dock,
        )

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

        # Порядок встраивания важен: сначала создаём вертикальный ряд
        # (дерево над консолью), затем расширяем верхний ряд по горизонтали
        # (дерево + редактор + вывод) — тогда консоль растягивается под
        # деревом И редактором, а не только под одной колонкой. Только после
        # этого добавляем монитор справа от консоли в нижнем ряду.
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, project_tree_dock)
        self.splitDockWidget(project_tree_dock, console_dock, Qt.Orientation.Vertical)
        self.splitDockWidget(project_tree_dock, editor_dock, Qt.Orientation.Horizontal)
        self.splitDockWidget(editor_dock, output_dock, Qt.Orientation.Horizontal)
        self.splitDockWidget(console_dock, monitor_dock, Qt.Orientation.Horizontal)

        # Верхний ряд: вывод-ввод во вкладках, нижний ряд: монитор-связи во
        # вкладках, левая панель: дерево-библиотеки во вкладках.
        self.tabifyDockWidget(output_dock, input_dock)
        self.tabifyDockWidget(monitor_dock, connections_dock)
        self.tabifyDockWidget(project_tree_dock, libraries_dock)
        input_dock.raise_()
        monitor_dock.raise_()
        project_tree_dock.raise_()

        self.resizeDocks([project_tree_dock, editor_dock, output_dock], [1, 3, 3], Qt.Orientation.Horizontal)
        self.resizeDocks([editor_dock, console_dock], [1, 1], Qt.Orientation.Vertical)
        self.resizeDocks([console_dock, monitor_dock], [4, 3], Qt.Orientation.Horizontal)

    def _register_dock(self, dock) -> None:
        """Добавляет док в список и кнопку переключения его видимости в меню "Вид"."""
        self._docks.append(dock)
        self.view_menu.addAction(dock.toggleViewAction())
