import json
import os
import subprocess
import threading
import time
from pathlib import Path

from PyQt6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import (
    QAction,
    QColor,
    QCursor,
    QDesktopServices,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QRegion,
    QTextCursor,
)
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QTabBar,
    QToolBar,
    QToolButton,
    QWidget,
)

from src.engine.map.map_renderer import shutdown_map_renderer
from src.engine.runtime.simulator_network import SimulatorNetwork, compute_active_connections
from src.engine.runtime.stormworks_api import SCREEN_HEIGHT, SCREEN_WIDTH
from src.lua import libraries
from src.project import recent_projects
from src import updater
from src.i18n import get_language, set_language, t
from src.modules.color_picker_dock import ColorPickerDock
from src.modules.connections_dock import ConnectionsDock
from src.modules.editor_dock import EditorDock
from src.modules.input_dock import InputDock
from src.modules.log_dock import LogDock
from src.modules.monitor_dock import MonitorDock
from src.modules.monitor_panel_dock import MonitorPanelDock
from src.modules.output_dock import OutputDock
from src.modules.project_tree_dock import (
    STATUS_ERROR,
    STATUS_IDLE,
    STATUS_RUNNING,
    ProjectTreeDock,
)
from src.project.file_io import write_text_with_retry
from src.project.project import (
    METADATA_FILENAME,
    BroadcastConfig,
    MonitorConfig,
    Project,
    ReceiveConfig,
    TouchscreenConfig,
)
from src.tools.elevation import run_elevated_write
from src.ui.win_native_frame import disable_native_frame, enable_native_frame
from src.ui.dialogs.api_help_dialog import ApiHelpDialog
from src.ui.dialogs.changelog_dialog import ChangelogDialog
from src.ui.dialogs.channel_picker_dialog import ChannelPickerDialog
from src.ui.dialogs.highlight_settings_dialog import HighlightSettingsDialog
from src.ui.dialogs.library_settings_dialog import LibrarySettingsDialog
from src.ui.dialogs.program_help_dialog import ProgramHelpDialog
from src.ui.dialogs.receive_channel_picker_dialog import ReceiveChannelPickerDialog
from src.ui.dialogs.settings_dialog import SettingsDialog
from src.ui.settings import get_settings
from src.ui.shortcuts import ShortcutManager
from src.ui.theme.theme_manager import load_active_theme
from src.ui.dialogs.theme_settings_dialog import ThemeSettingsDialog
from src.ui.widgets.multi_file_select_button import MultiFileSelectButton
from src.ui.widgets.window_drag_handle import TitleBarDragHandle
from src.version import APP_VERSION, GITHUB_URL
from src import changelog

LIBRARIES_ENABLED_SETTING = "Libraries/enabled"
LAST_SEEN_VERSION_SETTING = "App/last_seen_version"


APP_ICON = Path(__file__).resolve().parent.parent.parent / "Stormworks_IDE.ico"

ICONS_DIR = Path(__file__).resolve().parent.parent / "icons"
ICON_MENU = ICONS_DIR / "menu_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_MORE_VERT = ICONS_DIR / "more_vert_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_PLAY = ICONS_DIR / "play_arrow_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_STOP = ICONS_DIR / "stop_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_PAUSE = ICONS_DIR / "pause_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_RESUME = ICONS_DIR / "resume_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_MINIMIZE = ICONS_DIR / "minimize_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_MAXIMIZE = ICONS_DIR / "maximize_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_RESTORE = ICONS_DIR / "restore_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_CLOSE_WINDOW = ICONS_DIR / "close_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"
ICON_DOWNLOAD = ICONS_DIR / "download_24dp_E3E3E3_FILL0_wght400_GRAD0_opsz24.svg"

# Бейдж версии в тулбаре и кнопка обновления (см. _setup_version_badge).
VERSION_BADGE_WIDTH = 70
VERSION_BADGE_HEIGHT = 30
# Задержка перед автоматической проверкой обновлений при старте — окно
# успевает показаться, а сеть не тормозит запуск.
UPDATE_CHECK_DELAY_MS = 1500

# Своя рамка окна — см. MainWindow._maybe_start_edge_resize и
# TitleBarDragHandle для того, почему это Qt.FramelessWindowHint +
# startSystemMove()/startSystemResize(), а не nativeEvent/WM_NCHITTEST.
_RESIZE_MARGIN = 6
# QMainWindow не поддерживает border/border-radius через QSS так же, как
# обычный QWidget (в отличие от карточек вроде InputDock_bool_card) — рамка
# рисуется вручную в MainWindow.paintEvent, а форма окна обрезается по
# скруглённому прямоугольнику через setMask() в MainWindow.resizeEvent.
_WINDOW_BORDER_WIDTH = 2
_WINDOW_BORDER_RADIUS = 8

# Квадратные кнопки-иконки тулбара (Файл свёрнутая, Запуск, Пауза, управление
# окном) — обычный padding кнопки даёт равный отступ со всех сторон, но не
# равные итоговые ширину/высоту (в общем правиле QSS они разные), поэтому
# фиксированный квадратный размер задаётся явно в коде, а не через QSS.
_TOOLBAR_ICON_BUTTON_SIZE = QSize(30, 30)

# Размер самих иконок внутри квадратных кнопок тулбара (см. выше) — совпадает
# с `self.toolbar.setIconSize(...)`. Кнопки, добавленные в тулбар напрямую
# (`toolbar.addWidget(button)`), получают этот размер от тулбара автоматически;
# запуск/пауза лежат внутри обёртки `runPauseBadge` (единый скруглённый блок),
# поэтому тулбар их не видит и не масштабирует — размер приходится выставлять
# этим кнопкам явно, иначе стиль подставляет свой меньший дефолт и иконки
# выглядят мельче/с большим отступом, чем у соседних кнопок.
_TOOLBAR_ICON_SIZE = QSize(28, 28)

# Скорость симуляции ограничена сверху частотой логики реального Stormworks
# (60 Гц). Интервал таймера — округление 1000/60 вверх, чтобы даже номинально
# не превышать 60 тик/с.
SIMULATION_TICKS_PER_SECOND = 60
SIMULATION_TICK_MS = -(-1000 // SIMULATION_TICKS_PER_SECOND)  # 17 мс

# Ссылка для пункта меню «Справка → Bug report» — пока ведёт просто на
# главную страницу репозитория (issue-трекера/шаблона багрепорта ещё нет);
# когда он появится, здесь достаточно поменять URL, например на
# BUG_REPORT_URL + "/issues/new".
BUG_REPORT_URL = GITHUB_URL


def _icon(path: Path) -> QIcon:
    return QIcon(str(path))


def _targets_equal(a: str | list[str], b: str | list[str]) -> bool:
    """Сравнивает значение BroadcastConfig.targets без учёта порядка файлов
    в списке — открыл дропдаун трансляции, потыкал файлы туда-сюда и вернул
    тот же набор — это не должно считаться изменением (см. _channels_equal)."""
    if isinstance(a, list) and isinstance(b, list):
        return set(a) == set(b)
    return a == b


def _channels_equal(a: list[int], b: list[int]) -> bool:
    """Сравнивает список номеров каналов без учёта порядка — диалог выбора
    каналов всегда возвращает их по возрастанию независимо от порядка
    кликов, но сохранённая конфигурация не обязана быть в том же порядке."""
    return set(a) == set(b)


def _channels_by_source_equal(a: dict[str, list[int]], b: dict[str, list[int]]) -> bool:
    """То же самое для ReceiveConfig.numbers/bools (словарь список-каналов на
    источник) — без учёта порядка каналов внутри каждого источника."""
    if a.keys() != b.keys():
        return False
    return all(_channels_equal(a[key], b[key]) for key in a)


class MainWindow(QMainWindow):
    # Сигналы фоновой проверки/загрузки обновлений: рабочие потоки не трогают
    # виджеты напрямую, а эмитят их — Qt доставляет вызов в поток UI.
    updateChecked = pyqtSignal(object)
    updateCheckFailed = pyqtSignal(str)
    updateDownloaded = pyqtSignal(str)
    updateDownloadFailed = pyqtSignal(str)

    def __init__(self):
        super().__init__()

        self.setWindowTitle("SIDE")
        self.setWindowIcon(_icon(APP_ICON))
        self.resize(1200, 800)
        # Своя рамка окна: кнопки свернуть/развернуть/закрыть — в тулбаре
        # (см. _setup_window_controls), вместо нативных. Перетаскивание —
        # TitleBarDragHandle.mousePressEvent, ресайз с краёв —
        # _maybe_start_edge_resize через eventFilter на QApplication.
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        # Скруглённые углы окна режутся маской (resizeEvent), а не QSS —
        # без WA_TranslucentBackground всё за пределами маски осталось бы
        # залито непрозрачным window_bg квадратом вместо прозрачных углов.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # Тулбар/доки доходят до самых краёв окна — без этого отступа
        # рамка, нарисованная в paintEvent, была бы у них под низом.
        self.setContentsMargins(
            _WINDOW_BORDER_WIDTH, _WINDOW_BORDER_WIDTH, _WINDOW_BORDER_WIDTH, _WINDOW_BORDER_WIDTH
        )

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
        # Пока True, программная загрузка проекта (load_monitor_size и т.п.)
        # не сохраняет project.json: это восстановление состояния, а не
        # действие пользователя. Папка проекта может быть временно
        # недоступна для записи (OneDrive/read-only), и падение из слота Qt
        # при запуске недопустимо.
        self._loading_project = False
        # Пользователь уже отказался от запроса прав администратора для
        # автоматических сохранений метаданных — не спрашиваем повторно
        # (явные сохранения Ctrl+S всё равно спрашивают).
        self._elevation_declined = False
        # Состояния файлов для цветной точки в бейдже дерева проекта:
        # idle (серое) / running (зелёное) / error (красное).
        self._file_statuses: dict[str, str] = {}
        # Обновления: результат проверки, идут ли сейчас фоновые запросы и
        # запросил ли пользователь проверку вручную (тогда об ошибке/отсутствии
        # обновления стоит сообщить, а при автопроверке — молча).
        self._update_info: updater.UpdateInfo | None = None
        self._update_check_running = False
        self._update_check_manual = False
        self._update_downloading = False

        # Список включённых библиотек нужен уже здесь — `_load_initial_project()`
        # ниже открывает вкладку и через `_set_editor_text` сразу же пересчитывает
        # зелёную подсветку/автонабор, которым нужен этот атрибут.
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
            | QMainWindow.DockOption.GroupedDragging
            # AnimatedDocks сознательно НЕ включён: анимированные перестройки
            # раскладки доков — самая хрупкая часть QDockAreaLayout (известный
            # класс access-violation крашей при откреплении/закрытии плавающих
            # доков, особенно табифицированных, см. QTBUG по QDockWidgetGroupWindow).
            # Краш «закрытие дерева проекта» (0xC0000005) пользователя попадает
            # в этот класс; мгновенная (не анимированная) установка доков
            # вычищает гонку «раскладка мутирует во время анимации».
        )

        # Нижняя область растягивается на всю ширину окна, а не
        # зажимается между левой/правой областями в углах.
        self.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.BottomDockWidgetArea)
        self.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.BottomDockWidgetArea)

        self._docks = []
        self._default_dock_state: bytes | None = None
        self._monitor_docks: list[MonitorDock] = []
        self._monitor_dock_by_id: dict[str, MonitorDock] = {}
        self.monitor_dock: MonitorDock | None = None

        self.shortcut_manager = ShortcutManager(self)
        self._setup_toolbar()
        # Глобально — доки занимают всю площадь окна вплотную к краям, так
        # что клик у самой границы окна получил бы дочерний виджет дока,
        # а не MainWindow; фильтр на QApplication видит событие независимо
        # от того, какой виджет там визуально оказался (см. eventFilter).
        QApplication.instance().installEventFilter(self)
        self._setup_docks()
        self._setup_shortcuts()
        self._load_initial_project()

        # Нативная рамка Windows (Aero Snap при перетаскивании + ресайв краёв
        # средствами самой системы) включается при первом показе окна —
        # см. showEvent и src.ui.win_native_frame. Пока не включена (не
        # Windows/offscreen), работает ручной ресайв из eventFilter.
        self._native_frame_applied = False
        # Автообновление файлов, изменённых внешним редактором: раз в секунду
        # сверяем папку проекта с памятью (см. _scan_external_changes).
        self._disk_state: dict[str, tuple[int, int]] = {}
        self._external_scan_timer = QTimer(self)
        self._external_scan_timer.setInterval(1000)
        self._external_scan_timer.timeout.connect(self._scan_external_changes)
        self._external_scan_timer.start()

        self._refresh_project_tree()
        self._refresh_library_completions_and_highlight()

    def _setup_toolbar(self) -> None:
        self._tab_hover_sync_pending = False
        self.toolbar = QToolBar(t("toolbar.main"), self)
        self.toolbar.setMovable(False)
        self.toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.toolbar.setIconSize(_TOOLBAR_ICON_SIZE)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.toolbar)

        # Лого в левом краю тулбара — перед ним ничего нет, поэтому именно
        # оно (плюс обычный spacing тулбара) отодвигает "Файл" чуть вправо
        # от самого края, а не вплотную к нему.
        logo_label = QLabel(self.toolbar)
        logo_label.setPixmap(_icon(APP_ICON).pixmap(24, 24))
        logo_label.setContentsMargins(6, 0, 2, 0)
        self.toolbar.addWidget(logo_label)

        self._setup_file_menu()
        self._setup_view_menu()
        self._setup_help_menu()

        # "Вид"/"Справка" изначально скрыты — появляются только пока раскрыта
        # вкладка "Файл" (см. _expand_file_tab/_collapse_file_tab). Видимость
        # переключается через QAction, возвращаемый addWidget() — сам
        # QToolBarLayout синхронизирует видимость виджета с этим экшеном на
        # каждом обновлении раскладки, так что setVisible() напрямую на
        # виджете (в обход экшена) не удержался бы.
        self.view_action.setVisible(False)
        self.help_action.setVisible(False)

        # Растягивающийся спейсер отодвигает кнопки запуска в правый край
        # тулбара и заодно служит зоной заголовка окна — см. TitleBarDragHandle.
        self.title_drag_handle = TitleBarDragHandle(self.toolbar)
        self.toolbar.addWidget(self.title_drag_handle)

        self._setup_run_controls()

    def _setup_file_menu(self) -> None:
        self.file_menu = file_menu = QMenu(t("menu.file"), self)

        self.new_project_action = new_project_action = file_menu.addAction(t("menu.new_project"))
        new_project_action.triggered.connect(self._new_project)
        self.addAction(new_project_action)
        self.shortcut_manager.bind_action("file.new_project", new_project_action)
        self.open_project_action = open_project_action = file_menu.addAction(t("menu.open_project"))
        open_project_action.triggered.connect(self._open_project)
        self.addAction(open_project_action)
        self.shortcut_manager.bind_action("file.open_project", open_project_action)

        self.recent_menu = file_menu.addMenu(t("menu.recent"))
        file_menu.aboutToShow.connect(self._refresh_recent_menu)

        file_menu.addSeparator()

        # Ctrl+S — сохранить только текущий файл; Ctrl+Shift+S — сохранить
        # все файлы проекта + метаданные (project.json) разом. Оба действия
        # также добавлены напрямую в окно (self.addAction), а не только в
        # это меню — иначе горячие клавиши не работали бы, пока меню закрыто:
        # меню открывается только из кнопки на тулбаре, а не через QMenuBar.
        self.save_file_action = save_file_action = file_menu.addAction(t("menu.save_file"))
        save_file_action.triggered.connect(self._save_current_file)
        self.addAction(save_file_action)
        self.shortcut_manager.bind_action("file.save_file", save_file_action)

        self.save_project_action = save_project_action = file_menu.addAction(t("menu.save_project"))
        save_project_action.triggered.connect(self._save_project)
        self.addAction(save_project_action)
        self.shortcut_manager.bind_action("file.save_project", save_project_action)

        self.save_as_action = save_as_action = file_menu.addAction(t("menu.save_as"))
        save_as_action.triggered.connect(self._save_file_as)
        self.addAction(save_as_action)
        self.shortcut_manager.bind_action("file.save_as", save_as_action)

        file_menu.addSeparator()

        self.add_file_action = add_file_action = file_menu.addAction(t("menu.add_file_to_project"))
        add_file_action.triggered.connect(self._add_file_to_project)
        self.addAction(add_file_action)
        self.shortcut_manager.bind_action("file.add_file", add_file_action)

        file_menu.addSeparator()

        self.settings_action = settings_action = file_menu.addAction(t("menu.settings"))
        settings_action.triggered.connect(self._open_settings)
        self.addAction(settings_action)
        self.shortcut_manager.bind_action("view.settings", settings_action)

        file_menu.addSeparator()

        exit_action = file_menu.addAction(t("menu.exit"))
        exit_action.triggered.connect(self.close)

        self.close_tab_action = QAction(t("menu.close_tab"), self)
        self.close_tab_action.triggered.connect(self._close_current_tab)
        self.addAction(self.close_tab_action)
        self.shortcut_manager.bind_action("file.close_tab", self.close_tab_action)
        self.next_tab_action = QAction(t("menu.next_tab"), self)
        self.next_tab_action.triggered.connect(self._next_tab)
        self.addAction(self.next_tab_action)
        self.shortcut_manager.bind_action("file.next_tab", self.next_tab_action)
        self.prev_tab_action = QAction(t("menu.prev_tab"), self)
        self.prev_tab_action.triggered.connect(self._prev_tab)
        self.addAction(self.prev_tab_action)
        self.shortcut_manager.bind_action("file.prev_tab", self.prev_tab_action)

        # "Файл" — единственная вкладка, видимая изначально: только иконка,
        # без выпадающего меню. Клик по ней раскрывает панель (см.
        # _expand_file_tab); пока панель раскрыта, открытием меню — этого
        # и соседних вкладок — управляет наведение курсора
        # (_check_file_tab_hover), а не повторный клик.
        self.file_button = file_button = QToolButton(self.toolbar)
        file_button.setObjectName("fileButton")
        file_button.setIcon(_icon(ICON_MENU))
        file_button.setText(t("menu.file"))
        file_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        file_button.setFixedSize(_TOOLBAR_ICON_BUTTON_SIZE)
        file_button.setToolTip(t("menu.tooltip.file"))
        file_button.clicked.connect(self._expand_file_tab)
        self.toolbar.addWidget(file_button)

    def _setup_view_menu(self) -> None:
        self.view_menu = QMenu(t("menu.view"), self)

        self.reset_layout_action = reset_layout_action = self.view_menu.addAction(t("menu.view.reset_layout"))
        reset_layout_action.triggered.connect(self._restore_standard_layout)
        self.addAction(reset_layout_action)
        self.shortcut_manager.bind_action("view.reset_layout", reset_layout_action)

        self.view_button = view_button = QToolButton(self.toolbar)
        view_button.setText(t("menu.view"))
        view_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        view_button.setMenu(self.view_menu)
        self.view_action = self.toolbar.addWidget(view_button)

    def _setup_help_menu(self) -> None:
        self.help_menu = help_menu = QMenu(t("menu.help"), self)

        program_help_action = help_menu.addAction(t("menu.help.program"))
        program_help_action.triggered.connect(self._open_program_help)

        api_help_action = help_menu.addAction(t("menu.help.api"))
        api_help_action.triggered.connect(self._open_api_help)

        help_menu.addSeparator()

        bug_report_action = help_menu.addAction(t("menu.help.bug_report"))
        bug_report_action.triggered.connect(self._open_bug_report)

        self.help_button = help_button = QToolButton(self.toolbar)
        help_button.setText(t("menu.help"))
        help_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        help_button.setMenu(help_menu)
        self.help_action = self.toolbar.addWidget(help_button)

    def _open_program_help(self) -> None:
        """Открывает окно «Справка → Помощь по программе» — тот же немодальный
        одноэкземплярный паттерн, что и у «Справка → API» (см.
        _open_api_help): повторный вызов поднимает уже открытое окно, а не
        плодит новые."""
        dialog = getattr(self, "_program_help_dialog", None)
        if dialog is None:
            dialog = ProgramHelpDialog(self)
            self._program_help_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _open_api_help(self) -> None:
        """Открывает окно «Справка → API» — не модально и в одном
        экземпляре: повторный вызов просто поднимает уже открытое окно
        наверх, а не плодит новые (справочник обычно держат открытым рядом
        с редактором, а не закрывают сразу после одного клика)."""
        dialog = getattr(self, "_api_help_dialog", None)
        if dialog is None:
            dialog = ApiHelpDialog(self)
            self._api_help_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _open_bug_report(self) -> None:
        """Открывает страницу репозитория в браузере по умолчанию — пока
        просто главную (см. комментарий у BUG_REPORT_URL), в дальнейшем
        должна вести на создание issue."""
        QDesktopServices.openUrl(QUrl(BUG_REPORT_URL))

    def _expand_file_tab(self) -> None:
        """Раскрывает панель: у "Файл" иконка сменяется текстом и к ней
        подключается её меню, рядом появляются "Вид"/"Справка". Дальше
        наведением курсора управляет eventFilter (см. _sync_tab_hover)."""
        self.file_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        # Квадратный размер и нулевой паддинг из QSS (#fileButton) — только
        # для свёрнутого состояния (иконка); с текстом кнопка должна расти
        # под надпись "Файл" и получать обычный текстовый паддинг как есть.
        self.file_button.setMinimumSize(0, 0)
        self.file_button.setMaximumSize(16777215, 16777215)
        self.file_button.setObjectName("fileButtonExpanded")
        self.file_button.style().unpolish(self.file_button)
        self.file_button.style().polish(self.file_button)
        self.file_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.file_button.setMenu(self.file_menu)
        self.view_action.setVisible(True)
        self.help_action.setVisible(True)
        for widget in self._file_tab_widgets():
            widget.installEventFilter(self)
        # Курсор уже стоит на "Файл" в момент клика — Enter на неё в этом
        # случае не придёт (он срабатывает только при пересечении границы),
        # поэтому меню открывается явно, а не только через eventFilter.
        self._schedule_tab_hover_sync()

    def _collapse_file_tab(self) -> None:
        """Сворачивает панель обратно: закрывает все её меню, "Вид"/
        "Справка" скрываются, "Файл" снова показывает только иконку."""
        for widget in self._file_tab_widgets():
            widget.removeEventFilter(self)
        for menu in (self.file_menu, self.view_menu, self.help_menu):
            if menu.isVisible():
                menu.hide()
        self.file_button.setMenu(None)
        self.file_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.file_button.setFixedSize(_TOOLBAR_ICON_BUTTON_SIZE)
        self.file_button.setObjectName("fileButton")
        self.file_button.style().unpolish(self.file_button)
        self.file_button.style().polish(self.file_button)
        self.view_action.setVisible(False)
        self.help_action.setVisible(False)

    def _file_tab_widgets(self):
        return (
            self.file_button, self.view_button, self.help_button,
            self.file_menu, self.view_menu, self.help_menu,
        )

    def eventFilter(self, obj, event) -> bool:
        # Этот фильтр установлен и на себя (для вкладок тулбара, см. ниже),
        # и на QApplication целиком (для ресайза с краёв — см.
        # _maybe_start_edge_resize) — поэтому event.type() проверяется
        # раньше, чем obj: ресайз должен сработать независимо от того, какой
        # именно виджет-док визуально оказался под курсором у края окна.
        #
        # Критично не трогать события чужих окон: отделённый (плавающий) док —
        # отдельное top-level окно со своим HWND, а `self.x()/self.y()` и
        # `self.windowHandle()` в _maybe_start_edge_resize относятся к
        # MainWindow, а не к нему. Без проверки `_belongs_to_this_window(obj)`
        # клик внутри плавающего дока мог по чистому совпадению координат
        # (посчитанных относительно MainWindow, а не дока) попасть в "краевую"
        # зону и вызвать startSystemResize() на ЧУЖОМ windowHandle() —
        # несовпадение окна, получившего нажатие, и окна, которому шлём
        # системный ресайз, валило процесс access violation'ом (0xC0000005)
        # при любом клике по содержимому только что отделённого дока (см. также
        # комментарий в _maybe_start_edge_resize про nativeEvent/WM_NCHITTEST —
        # нативные операции с окнами на этой связке PyQt6/Windows в принципе хрупкие).
        if (
            event.type() == QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
            and self._belongs_to_this_window(obj)
        ):
            if self._maybe_start_edge_resize(event):
                return True

        # Пока открыто чужое всплывающее меню, обычные Enter/Leave других
        # виджетов не приходят (меню держит грэб мыши) — поэтому наведение
        # на соседнюю вкладку отслеживается через MouseMove/Leave САМОГО
        # открытого меню (эти события ему гарантированно продолжают
        # приходить), а не через события кнопок.
        tabs = (self.file_button, self.view_button, self.help_button)
        menus = (self.file_menu, self.view_menu, self.help_menu)
        if (obj in tabs and event.type() == QEvent.Type.Enter) or (
            obj in menus and event.type() in (QEvent.Type.MouseMove, QEvent.Type.Leave)
        ):
            self._schedule_tab_hover_sync()
        return super().eventFilter(obj, event)

    def _belongs_to_this_window(self, obj) -> bool:
        """True, если `obj` — виджет, чьё top-level окно — само MainWindow
        (а не отдельное top-level окно вроде отделённого дока).

        Обёрнуто в try/except: фильтр установлен на весь QApplication и
        продолжает получать события, пока приложение закрывается и дочерние
        виджеты уничтожаются по цепочке (см. main.py) — к этому моменту
        Python-обёртка `obj` может ещё существовать, а её C++-сторона уже
        нет, и `obj.window()` бросает RuntimeError ("wrapped C/C++ object
        ... has been deleted") из sip. Исключение, вылетевшее необработанным
        из eventFilter (переопределения виртуального метода Qt), PyQt не
        может безопасно пробросить через границу C++ — вместо этого аварийно
        обрывает процесс (0xC0000409), поэтому здесь оно гасится."""
        if not isinstance(obj, QWidget):
            return False
        try:
            return obj.window() is self
        except RuntimeError:
            return False

    def _schedule_tab_hover_sync(self) -> None:
        # Переключение/закрытие меню откладывается на следующий тик цикла
        # событий, а не выполняется прямо в eventFilter: скрыть QMenu, пока
        # он сам ещё обрабатывает своё же событие (тот же стек вызовов),
        # приводило к падению приложения (использование C++-объекта, чьё
        # состояние уже меняется изнутри — та же природа проблемы, что и
        # access-violation при закрытии окна, см. main.py).
        if self._tab_hover_sync_pending:
            return
        self._tab_hover_sync_pending = True
        QTimer.singleShot(0, self._run_tab_hover_sync)

    def _run_tab_hover_sync(self) -> None:
        self._tab_hover_sync_pending = False
        self._sync_tab_hover()

    def _tab_row_rect(self) -> QRect:
        """Объединяющий прямоугольник всей полосы вкладок "Файл"..."Справка",
        включая маленькие зазоры (spacing тулбара) между соседними кнопками.
        Наведение мимо конкретной кнопки, но всё ещё внутри этой полосы, не
        должно сворачивать панель — иначе курсор, идущий от "Файл" к "Вид",
        задевает зазор между ними и панель гаснет раньше, чем доходит до цели."""
        rect = QRect(self.file_button.mapToGlobal(QPoint(0, 0)), self.file_button.size())
        for button in (self.view_button, self.help_button):
            rect = rect.united(QRect(button.mapToGlobal(QPoint(0, 0)), button.size()))
        return rect

    def _sync_tab_hover(self) -> None:
        """Сверяет текущую позицию курсора (глобальную — надёжна независимо
        от грэба мыши открытым меню) с вкладками и активным попапом;
        решает, переключить меню, оставить как есть или свернуть панель."""
        pos = QCursor.pos()
        for button in (self.file_button, self.view_button, self.help_button):
            if QRect(button.mapToGlobal(QPoint(0, 0)), button.size()).contains(pos):
                self._show_tab_menu(button)
                return
        if self._tab_row_rect().contains(pos):
            return
        if self._cursor_over_any_open_menu(pos):
            return
        self._collapse_file_tab()

    def _cursor_over_any_open_menu(self, pos: QPoint) -> bool:
        """True, если курсор внутри геометрии ЛЮБОГО сейчас видимого меню
        нашей системы вкладок — не только текущего верхнеуровневого меню
        (file_menu/view_menu/help_menu), но и любого его вложенного подменю
        ("Настройки" → "Язык", "Недавние", "Вид" → "Темы" и т.п., на любую
        глубину вложенности).

        Раньше здесь проверялся только `QApplication.activePopupWidget()` —
        но это САМЫЙ ВЕРХНИЙ (последним открытый) попап в каскаде. Qt сама
        (по таймеру наведения, без участия нашего кода) автораскрывает
        вложенное подменю, если задержаться на пункте, который его
        открывает, — и в момент автораскрытия курсор физически ещё стоит
        над этим пунктом РОДИТЕЛЬСКОГО меню, а не над свежеоткрывшимся
        подменю. `activePopupWidget()` к этому моменту уже возвращает
        подменю, а не родителя, — проверка `popup.geometry().contains(pos)`
        не засчитывала курсор, стоящий на границе родителя, и панель
        сворачивалась ровно после того, как подменю успевало открыться
        (то есть только при задержке на пункте, а не сразу)."""
        for top_menu in (self.file_menu, self.view_menu, self.help_menu):
            if not top_menu.isVisible():
                continue
            if top_menu.geometry().contains(pos):
                return True
            for submenu in top_menu.findChildren(QMenu):
                if submenu.isVisible() and submenu.geometry().contains(pos):
                    return True
        return False

    def _show_tab_menu(self, button: QToolButton) -> None:
        """Открывает меню наведённой вкладки, закрывая меню остальных.
        Именно QMenu.popup(), а не QToolButton.showMenu() — тот блокирует
        выполнение до закрытия меню (свой вложенный цикл событий), из-за
        чего переключение при наведении (закрыть текущее меню и открыть
        соседнее прямо из его же обработчика MouseMove) уходило в глубокую
        реентрантность и в итоге сворачивало всю панель вместо переключения.
        popup() ничего не блокирует — событиями наведения меню продолжает
        управлять eventFilter ровно так же."""
        menu = button.menu()
        if menu is None or menu.isVisible():
            return
        for other in (self.file_menu, self.view_menu, self.help_menu):
            if other is not menu and other.isVisible():
                other.hide()
        menu.popup(button.mapToGlobal(button.rect().bottomLeft()))

    def _open_highlight_settings(self) -> None:
        dialog = HighlightSettingsDialog(self.editor_dock.highlighter, self)
        dialog.exec()

    def _open_theme_settings(self) -> None:
        dialog = ThemeSettingsDialog(QApplication.instance(), self.editor_dock.highlighter, self.console_dock, self)
        dialog.exec()

    def _open_settings(self) -> None:
        dialog = SettingsDialog(
            QApplication.instance(),
            self.editor_dock.highlighter,
            self.console_dock,
            self.shortcut_manager,
            self,
        )
        dialog.languageChanged.connect(self._on_settings_language_changed)
        dialog.checkUpdatesRequested.connect(lambda: self._check_for_updates(manual=True))
        dialog.showChangelogRequested.connect(self._show_changelog)
        dialog.exec()

    def _on_settings_language_changed(self, code: str) -> None:
        if code != get_language():
            set_language(code)
            QMessageBox.information(self, t("menu.settings.language"), t("msg.language.restart"))

    def _show_changelog(self) -> None:
        changes = changelog.changes_for(APP_VERSION, get_language())
        if not changes:
            return
        dialog = ChangelogDialog(APP_VERSION, [(APP_VERSION, changes)], self)
        dialog.exec()

    def show_changelog_if_needed(self) -> bool:
        settings = get_settings()
        last = str(settings.value(LAST_SEEN_VERSION_SETTING, "") or "")
        if last == APP_VERSION:
            return False
        settings.setValue(LAST_SEEN_VERSION_SETTING, APP_VERSION)
        if last:
            changes = changelog.changes_between(last, APP_VERSION, get_language())
        else:
            changes = [(APP_VERSION, changelog.changes_for(APP_VERSION, get_language()))]
        changes = [(version, lines) for version, lines in changes if lines]
        if not changes:
            return False
        dialog = ChangelogDialog(APP_VERSION, changes, self)
        dialog.exec()
        return True

    def _close_current_tab(self) -> None:
        if self.current_file_name is not None and self.current_file_name in self._open_tabs:
            self._close_editor_tab(self.current_file_name)

    def _next_tab(self) -> None:
        if not self._open_tabs:
            return
        index = (
            self._open_tabs.index(self.current_file_name)
            if self.current_file_name in self._open_tabs
            else -1
        )
        self._open_tab(self._open_tabs[(index + 1) % len(self._open_tabs)])

    def _prev_tab(self) -> None:
        if not self._open_tabs:
            return
        index = (
            self._open_tabs.index(self.current_file_name)
            if self.current_file_name in self._open_tabs
            else 0
        )
        self._open_tab(self._open_tabs[(index - 1) % len(self._open_tabs)])

    def _shortcut_run_start(self) -> None:
        self.run_button.setChecked(True)

    def _shortcut_run_stop(self) -> None:
        if self.run_button.isChecked():
            self.run_button.setChecked(False)

    def _shortcut_run_pause(self) -> None:
        if self.pause_button.isEnabled():
            self.pause_button.setChecked(not self.pause_button.isChecked())

    def _setup_shortcuts(self) -> None:
        self.addAction(self.project_tree_dock.toggleViewAction())
        self.shortcut_manager.bind_action(
            "view.toggle_project_tree", self.project_tree_dock.toggleViewAction()
        )
        window_context = Qt.ShortcutContext.WindowShortcut
        self.shortcut_manager.bind_shortcut(
            "view.check_updates", self, lambda: self._check_for_updates(manual=True), context=window_context
        )
        self.shortcut_manager.bind_shortcut(
            "run.start", self, self._shortcut_run_start, context=window_context
        )
        self.shortcut_manager.bind_shortcut(
            "run.stop", self, self._shortcut_run_stop, context=window_context
        )
        self.shortcut_manager.bind_shortcut(
            "run.pause", self, self._shortcut_run_pause, context=window_context
        )
        editor = self.editor_dock.editor
        self.shortcut_manager.bind_shortcut("editor.find", editor, editor.show_search)
        self.shortcut_manager.bind_shortcut("editor.find_next", editor, editor.find_next)
        self.shortcut_manager.bind_shortcut("editor.find_prev", editor, editor.find_prev)
        self.shortcut_manager.bind_shortcut("editor.go_to_line", editor, editor.go_to_line)
        self.shortcut_manager.bind_shortcut("editor.toggle_comment", editor, editor.toggle_line_comment)
        self.shortcut_manager.bind_shortcut("editor.move_line_up", editor, editor.move_line_up)
        self.shortcut_manager.bind_shortcut("editor.move_line_down", editor, editor.move_line_down)
        self.shortcut_manager.bind_shortcut("editor.duplicate_line_down", editor, editor.duplicate_line_down)
        self.shortcut_manager.bind_shortcut("editor.duplicate_line_up", editor, editor.duplicate_line_up)
        self.shortcut_manager.bind_shortcut("editor.delete_line", editor, editor.delete_line)
        self.shortcut_manager.bind_shortcut("editor.zoom_in", editor, editor.zoom_in)
        self.shortcut_manager.bind_shortcut("editor.zoom_out", editor, editor.zoom_out)
        self.shortcut_manager.bind_shortcut("editor.zoom_reset", editor, editor.reset_zoom)
        self.shortcut_manager.bind_shortcut("editor.completion", editor, editor.show_completion)

    def _setup_run_controls(self) -> None:
        # Слева от счётчика TPS — единый бейдж версии и кнопки обновления.
        self._setup_version_badge()

        # Слева от кнопки запуска — текущая скорость исполнения скрипта
        # (фактически замеренное число тиков в секунду), в скруглённом
        # значке чуть темнее тулбара.
        speed_badge = QWidget(self.toolbar)
        speed_badge.setObjectName("speedBadge")
        self.speed_badge = speed_badge
        speed_layout = QHBoxLayout(speed_badge)
        speed_layout.setContentsMargins(10, 4, 10, 4)
        self.speed_label = QLabel(t("run.speed_idle"), speed_badge)
        self.speed_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.speed_label.setToolTip(t("run.speed_tooltip", max=SIMULATION_TICKS_PER_SECOND))
        speed_layout.addWidget(self.speed_label)
        self.toolbar.addWidget(speed_badge)

        # Ширина значка иначе "плавает" между простым "—" (нет проекта/
        # остановлен) и "<макс> TPS" (запущен) — дёргает соседние кнопки
        # тулбара при каждом запуске/остановке. Меряем сам возможный самый
        # широкий текст этим же QLabel (`ensurePolished()` — чтобы шрифт из
        # темы уже был применён к этому моменту, а не только при первом
        # показе), фиксируем по нему label и сам значок, потом возвращаем
        # исходный текст — дальше меняется только текст, не размер.
        self.speed_label.ensurePolished()
        widest_text = t("run.speed_value", value=f"{SIMULATION_TICKS_PER_SECOND:.0f}")
        self.speed_label.setText(widest_text)
        label_width = self.speed_label.sizeHint().width()
        self.speed_label.setFixedWidth(label_width)
        self.speed_label.setText(t("run.speed_idle"))
        margins = speed_layout.contentsMargins()
        speed_badge.setFixedWidth(label_width + margins.left() + margins.right())

        # Кнопки запуска/паузы — единый скруглённый блок (как и speedBadge),
        # а не два отдельных элемента тулбара со стандартными зазорами между
        # ними: визуально они одна группа управления, просто с двумя ролями.
        run_pause_badge = QWidget(self.toolbar)
        run_pause_badge.setObjectName("runPauseBadge")
        run_pause_layout = QHBoxLayout(run_pause_badge)
        run_pause_layout.setContentsMargins(4, 4, 4, 4)
        run_pause_layout.setSpacing(4)

        self.run_button = QToolButton(run_pause_badge)
        self.run_button.setObjectName("runButton")
        self.run_button.setIcon(_icon(ICON_PLAY))
        self.run_button.setIconSize(_TOOLBAR_ICON_SIZE)
        self.run_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.run_button.setFixedSize(_TOOLBAR_ICON_BUTTON_SIZE)
        self.run_button.setToolTip(t("run.start"))
        self.run_button.setCheckable(True)
        # Кнопка больше не прямой потомок QToolBar (а лежит внутри
        # run_pause_badge) — Qt включает "плоский" autoRaise-вид сама только
        # прямым детям тулбара, иначе кнопка рисуется обычной рельефной
        # рамкой стиля и иконка внутри неё выглядит куда мельче остальных
        # квадратных кнопок тулбара. Включаем явно, чтобы вид совпадал.
        self.run_button.setAutoRaise(True)
        self.run_button.toggled.connect(self._on_run_toggled)
        run_pause_layout.addWidget(self.run_button)

        self.pause_button = QToolButton(run_pause_badge)
        self.pause_button.setObjectName("pauseButton")
        self.pause_button.setIcon(_icon(ICON_PAUSE))
        self.pause_button.setIconSize(_TOOLBAR_ICON_SIZE)
        self.pause_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.pause_button.setFixedSize(_TOOLBAR_ICON_BUTTON_SIZE)
        self.pause_button.setToolTip(t("run.pause"))
        self.pause_button.setCheckable(True)
        self.pause_button.setEnabled(False)
        self.pause_button.setAutoRaise(True)  # см. комментарий у run_button выше
        self.pause_button.toggled.connect(self._on_pause_toggled)
        run_pause_layout.addWidget(self.pause_button)

        self.toolbar.addWidget(run_pause_badge)

        # Кнопка "Настройки запуска" — справа от блока запуска/паузы, слева
        # от кнопок управления окном: весь проект разом (по умолчанию) или
        # только отмеченные файлы, см. _start_simulation. Тот же
        # дропдаун-с-чекбоксами, что и у трансляции/приёма каналов
        # (MultiFileSelectButton), только в компактном "только иконка"
        # режиме — описание выбора уходит в подсказку, а не на саму кнопку
        # (иначе она была бы не квадратной).
        self.run_options_button = MultiFileSelectButton(
            [("all", "run.options.all_files")],
            self.toolbar,
            icon=_icon(ICON_MORE_VERT),
            tooltip_prefix=t("run.options.tooltip_prefix"),
        )
        self.run_options_button.setObjectName("runOptionsButton")
        self.run_options_button.setFixedSize(_TOOLBAR_ICON_BUTTON_SIZE)
        self.toolbar.addWidget(self.run_options_button)

        self._setup_window_controls()

        self._network: SimulatorNetwork | None = None
        self._sim_timer = QTimer(self)
        self._sim_timer.setInterval(SIMULATION_TICK_MS)
        self._sim_timer.timeout.connect(self._simulation_tick)
        self._tick_window_start = 0.0
        self._tick_window_count = 0

    def _setup_version_badge(self) -> None:
        """Единый бейдж версии и кнопки обновления слева от счётчика TPS."""
        self.version_update_badge = QWidget(self.toolbar)
        self.version_update_badge.setObjectName("versionUpdateBadge")
        badge_layout = QHBoxLayout(self.version_update_badge)
        badge_layout.setContentsMargins(0, 0, 0, 0)
        badge_layout.setSpacing(0)

        self.update_button = QToolButton(self.version_update_badge)
        self.update_button.setObjectName("updateButton")
        self.update_button.setIcon(_icon(ICON_DOWNLOAD))
        self.update_button.setIconSize(QSize(12, 12))
        self.update_button.setText(t("update.button"))
        self.update_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.update_button.setFixedHeight(VERSION_BADGE_HEIGHT)
        self.update_button.setMinimumWidth(VERSION_BADGE_WIDTH)
        self.update_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_button.setToolTip(t("update.button_tooltip"))
        self.update_button.setAutoRaise(True)
        self.update_button.clicked.connect(self._on_update_clicked)
        badge_layout.addWidget(self.update_button)
        self.update_button.setVisible(False)

        self.version_badge = QLabel(f"v{APP_VERSION}", self.version_update_badge)
        self.version_badge.setObjectName("versionBadge")
        self.version_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.version_badge.setFixedSize(VERSION_BADGE_WIDTH, VERSION_BADGE_HEIGHT)
        self.version_badge.setToolTip(t("version.tooltip", version=APP_VERSION))
        badge_layout.addWidget(self.version_badge)

        self.version_update_badge_action = self.toolbar.addWidget(self.version_update_badge)
        self.updateChecked.connect(self._on_update_checked)
        self.updateCheckFailed.connect(self._on_update_check_failed)
        self.updateDownloaded.connect(self._on_update_downloaded)
        self.updateDownloadFailed.connect(self._on_update_download_failed)

    def _show_update_button(self, info: updater.UpdateInfo) -> None:
        """Обновляет кнопку «Обновить» в бейдже версии, когда на GitHub есть
        новый релиз (см. _check_for_updates)."""
        self.update_button.setVisible(True)
        self.update_button.setText(t("update.button"))
        self.update_button.setEnabled(True)
        self.update_button.ensurePolished()
        self.update_button.setFixedWidth(
            max(VERSION_BADGE_WIDTH, self.update_button.sizeHint().width())
        )
        self.update_button.setToolTip(
            t("update.button_tooltip_version", version=info.version)
            if info.download_url
            else t("update.button_tooltip_release", version=info.version)
        )

    def _reset_update_button(self) -> None:
        """Возвращает кнопку обновления к обычному виду (нет доступного релиза)."""
        self.update_button.setVisible(False)
        self.update_button.setText(t("update.button"))
        self.update_button.setEnabled(True)
        self.update_button.setMinimumWidth(VERSION_BADGE_WIDTH)
        self.update_button.setMaximumWidth(16777215)
        self.update_button.setToolTip(t("update.button_tooltip"))


    def start_update_check(self) -> None:
        """Запускает отложенную проверку обновлений при старте приложения.

        Вызывается из main() после показа окна, а не из __init__: тесты
        создают MainWindow напрямую и не должны ходить в сеть."""
        self._update_check_timer = QTimer(self)
        self._update_check_timer.setSingleShot(True)
        self._update_check_timer.setInterval(UPDATE_CHECK_DELAY_MS)
        self._update_check_timer.timeout.connect(lambda: self._check_for_updates(manual=False))
        self._update_check_timer.start()

    def _check_for_updates(self, manual: bool = False) -> None:
        """Проверяет наличие нового релиза на GitHub в фоновом потоке."""
        if self._update_check_running or self._update_downloading:
            return
        self._update_check_running = True
        self._update_check_manual = manual
        if manual:
            self.version_badge.setToolTip(t("update.checking"))
            self.update_button.setToolTip(t("update.checking"))

        checked_signal = self.updateChecked
        failed_signal = self.updateCheckFailed
        emit = MainWindow._emit_update_signal

        def worker() -> None:
            try:
                info = updater.check_for_update()
            except Exception as error:  # noqa: BLE001 — сеть/формат не должны ронять приложение
                emit(failed_signal, str(error))
            else:
                emit(checked_signal, info)

        threading.Thread(target=worker, name="update-check", daemon=True).start()

    @staticmethod
    def _emit_update_signal(signal, *args) -> None:
        """Эмитит сигнал обновления из фонового потока, переживая удаление окна."""
        try:
            signal.emit(*args)
        except RuntimeError:
            pass  # окно уже закрыто/удалено — результат проверки не нужен

    def _on_update_checked(self, info) -> None:
        self._update_check_running = False
        manual = self._update_check_manual
        self._update_check_manual = False
        if info is None:
            self._reset_update_button()
            self.version_badge.setToolTip(t("version.tooltip", version=APP_VERSION))
            if manual:
                QMessageBox.information(
                    self, t("update.title"), t("update.up_to_date", version=APP_VERSION)
                )
            return
        self._update_info = info
        self._show_update_button(info)

    def _on_update_check_failed(self, error: str) -> None:
        self._update_check_running = False
        manual = self._update_check_manual
        self._update_check_manual = False
        self._reset_update_button()
        self.version_badge.setToolTip(t("version.tooltip", version=APP_VERSION))
        if manual:
            QMessageBox.warning(self, t("update.title"), t("update.check_failed", error=error))

    def _on_update_clicked(self) -> None:
        """Клик по кнопке «Обновить»: скачивает установщик или открывает релиз."""
        if self._update_downloading:
            return
        info = self._update_info
        if info is None:
            self._check_for_updates(manual=True)
            return
        if not info.download_url:
            QDesktopServices.openUrl(QUrl(info.release_url))
            return
        self._update_downloading = True
        self.update_button.setEnabled(False)
        self.update_button.setText(t("update.downloading"))
        self.update_button.setToolTip(t("update.downloading"))
        self.update_button.setFixedWidth(
            max(VERSION_BADGE_WIDTH, self.update_button.sizeHint().width())
        )

        downloaded_signal = self.updateDownloaded
        failed_signal = self.updateDownloadFailed
        emit = MainWindow._emit_update_signal

        def worker() -> None:
            try:
                path = updater.download_installer(info)
            except Exception as error:  # noqa: BLE001
                emit(failed_signal, str(error))
            else:
                emit(downloaded_signal, str(path))

        threading.Thread(target=worker, name="update-download", daemon=True).start()

    def _on_update_downloaded(self, path: str) -> None:
        self._update_downloading = False
        if self._update_info is not None:
            self._show_update_button(self._update_info)
        else:
            self._reset_update_button()
        if not updater.launch_installer(Path(path)):
            QMessageBox.warning(
                self, t("update.title"), t("update.launch_failed", path=path)
            )
            return
        QMessageBox.information(self, t("update.title"), t("update.started"))

    def _on_update_download_failed(self, error: str) -> None:
        self._update_downloading = False
        if self._update_info is not None:
            self._show_update_button(self._update_info)
        else:
            self._reset_update_button()
        QMessageBox.warning(self, t("update.title"), t("update.download_failed", error=error))

    def _setup_window_controls(self) -> None:
        """Кнопки управления окном (свернуть/развернуть/закрыть) — заменяют
        собой нативные кнопки заголовка (см. _maybe_start_edge_resize)."""
        self.minimize_button = QToolButton(self.toolbar)
        self.minimize_button.setObjectName("minimizeButton")
        self.minimize_button.setIcon(_icon(ICON_MINIMIZE))
        self.minimize_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.minimize_button.setFixedSize(_TOOLBAR_ICON_BUTTON_SIZE)
        self.minimize_button.setToolTip(t("window.minimize"))
        self.minimize_button.clicked.connect(self.showMinimized)
        self.toolbar.addWidget(self.minimize_button)

        self.maximize_button = QToolButton(self.toolbar)
        self.maximize_button.setObjectName("maximizeButton")
        self.maximize_button.setIcon(_icon(ICON_MAXIMIZE))
        self.maximize_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.maximize_button.setFixedSize(_TOOLBAR_ICON_BUTTON_SIZE)
        self.maximize_button.setToolTip(t("window.maximize"))
        self.maximize_button.clicked.connect(self._toggle_maximize_restore)
        self.toolbar.addWidget(self.maximize_button)

        self.close_button = QToolButton(self.toolbar)
        self.close_button.setObjectName("closeButton")
        self.close_button.setIcon(_icon(ICON_CLOSE_WINDOW))
        self.close_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.close_button.setFixedSize(_TOOLBAR_ICON_BUTTON_SIZE)
        self.close_button.setToolTip(t("window.close"))
        self.close_button.clicked.connect(self.close)
        self.toolbar.addWidget(self.close_button)

    def _toggle_maximize_restore(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # Нативная рамка ставится при первом показе: winId() становится
        # настоящим HWND только у показанного окна (в offscreen-тестах
        # останется False — см. _native_frame_applied в __init__).
        if not self._native_frame_applied:
            self._native_frame_applied = enable_native_frame(self)
        self._schedule_stale_tab_bar_hide()

    def changeEvent(self, event) -> None:
        if event.type() == QEvent.Type.WindowStateChange:
            maximized = self.isMaximized()
            self.maximize_button.setIcon(_icon(ICON_RESTORE if maximized else ICON_MAXIMIZE))
            self.maximize_button.setToolTip(t("window.restore") if maximized else t("window.maximize"))
            self._adjust_maximized_margins(maximized)
            # Диагностика максимизации (баг «интерфейс не растягивается при
            # развороте»): состояние окна и геометрия ключевых детей — рядом
            # с логом нативных WM_SIZE из win_native_frame в config/diag.log.
            # Весь блок диагностики — под try/except: исключение из него
            # однажды уже оборвало super().changeEvent() (TypeError на
            # int(WindowState) в PyQt6) и ломало окно дальше по цепочке.
            from src.ui.win_native_frame import diag_log

            try:
                diag_log(
                    f"qt changeEvent WindowStateChange maximized={maximized} "
                    f"minimized={self.isMinimized()} fullscreen={self.isFullScreen()} "
                    f"size={self.width()}x{self.height()} frame={self.frameGeometry().width()}x{self.frameGeometry().height()} "
                    f"children: toolbar={self.toolbar.width()}x{self.toolbar.height()} "
                    f"editor_dock={self.editor_dock.width()}x{self.editor_dock.height()} "
                    f"tree_dock={self.project_tree_dock.width()}x{self.project_tree_dock.height()}"
                )
            except Exception:
                pass  # диагностика не должна ломать окно
            super().changeEvent(event)
            # Защита от застрявшей раскладки при развороте (баг пользователя:
            # окно развёрнуто, виджет уже 1920×1032, а тулбар/доки остались
            # в геометрии 1200×800). QMainWindowLayout в этой ситуации изредка
            # остаётся со старым прямоугольником после нативной максимизации
            # безрамочного translucent-окна (не воспроизводится пробами ни на
            # одном пути разворота — потому лечим по факту): принудительная
            # активация раскладки — no-op в здоровом случае, пересбор в
            # застрявшем. Маску перевешиваем тоже — она клипует и раскраску,
            # и клики детей.
            layout = self.layout()
            if layout is not None:
                layout.activate()
            self._apply_window_mask()
            return
        super().changeEvent(event)

    def _adjust_maximized_margins(self, maximized: bool) -> None:
        """Компенсация «нахлёста» развёрнутого окна (см. win_native_frame:
        клиент = всё окно, а прямоугольник окна при максимизации Windows
        раздувает на толщину рамки за края монитора). Ушедшие за экран
        BORDER пикселей с каждой стороны приходятся на фон окна: контент
        сдвигается внутрь дополнительными отступами и остаётся полностью
        видимым. В окне без нахлёста (обычный режим) — базовые отступы."""
        from src.ui.win_native_frame import border_thickness

        inset = _WINDOW_BORDER_WIDTH + (border_thickness(self) if maximized else 0)
        self.setContentsMargins(inset, inset, inset, inset)

    def _apply_window_mask(self) -> None:
        """Скруглённая маска окна под ТЕКУЩИЙ размер (resizeEvent + защита
        от застрявшей раскладки в changeEvent)."""
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), _WINDOW_BORDER_RADIUS, _WINDOW_BORDER_RADIUS)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def _on_run_toggled(self, checked: bool) -> None:
        self.run_button.setIcon(_icon(ICON_STOP if checked else ICON_PLAY))
        self.run_button.setToolTip(t("run.stop") if checked else t("run.start"))
        if checked:
            self._start_simulation()
        else:
            self._stop_simulation()

    def _on_pause_toggled(self, checked: bool) -> None:
        self.pause_button.setIcon(_icon(ICON_RESUME if checked else ICON_PAUSE))
        self.pause_button.setToolTip(t("run.resume") if checked else t("run.pause"))
        if self._network is None:
            return
        if checked:
            self._sim_timer.stop()
            self.console_dock.append_pause(t("run.sim_paused"))
        else:
            self._sim_timer.start()
            self.console_dock.append_pause(t("run.sim_resumed"))

    def _start_simulation(self) -> None:
        if self.project is None or self.current_file_name is None:
            self.run_button.setChecked(False)
            return
        self._reset_file_statuses()
        # «Очищать при перезапуске» (настройка консоли, по умолчанию включена):
        # каждый новый запуск начинается с чистой консоли. Чистим ДО создания
        # сети и ДО сообщения «Симуляция запущена», чтобы ошибки этого запуска
        # (в том числе ошибки компиляции) остались видны.
        if self.console_dock.clear_on_restart():
            self.console_dock.clear_all_tabs()

        monitor_sizes = self._monitor_sizes()
        screen_width, screen_height = monitor_sizes[0]
        network = SimulatorNetwork(
            on_print=self._log_network_print,
            on_error=self._log_network_error,
            screen_width=screen_width,
            screen_height=screen_height,
            monitor_sizes=monitor_sizes,
            # Снимок на момент запуска — библиотека, включённая/выключенная
            # уже во время работающей симуляции, подхватится только со
            # следующего Run (как и остальная конфигурация сети).
            enabled_libraries=frozenset(self._enabled_libraries),
        )
        # Сеть из виртуальных МК — по умолчанию по одному на каждый lua-файл
        # проекта ("Настройки запуска" = "Все файлы проекта"), либо только на
        # отмеченные там файлы, если выбран конкретный набор. Для текущего
        # открытого файла берём живой буфер редактора, а не сохранённое
        # содержимое — как и раньше, несохранённые правки учитываются сразу.
        run_selection = self.run_options_button.value()
        selected_names = (
            self.project.list_file_names() if run_selection == "all" else list(run_selection)
        )
        sources = {name: self.project.files[name] for name in selected_names if name in self.project.files}
        if self.current_file_name in sources:
            sources[self.current_file_name] = self.editor_dock.editor.toPlainText()
        # У каждого запускаемого lua-скрипта своя консоль; вкладки живут до
        # перезапуска приложения (повторный запуск переиспользует их).
        for name in selected_names:
            if name in self.project.files:
                self.console_dock.ensure_tab(name)
        network.load(sources)

        current_sim = network.simulators.get(self.current_file_name)
        if current_sim is None:
            # Текущий открытый файл не входит в выбранный для запуска набор
            # (см. "Настройки запуска") — докам (Выход/Монитор) нечего было
            # бы показывать, поэтому явно объясняем, а не просто не запускаем.
            self._log_console_error(t("run.error_current_file_excluded"))
            return
        if not current_sim.is_loaded:
            self.run_button.setChecked(False)
            return

        for filename, simulator in network.simulators.items():
            self._set_file_status(
                filename, STATUS_RUNNING if simulator.is_loaded else STATUS_ERROR
            )
        self._network = network
        self.pause_button.setEnabled(True)
        self.pause_button.setChecked(False)
        self._tick_window_start = time.monotonic()
        self._tick_window_count = 0
        self.speed_label.setText(t("run.speed_value", value=0))
        self._sim_timer.start()
        if len(sources) < len(self.project.files):
            self._log_console(t("run.sim_started_partial", count=len(sources), total=len(self.project.files)))
        else:
            self._log_console(t("run.sim_started"))

    def _stop_simulation(self) -> None:
        self._sim_timer.stop()
        self._network = None
        for filename, status in list(self._file_statuses.items()):
            if status == STATUS_RUNNING:
                self._set_file_status(filename, STATUS_IDLE)
        self.pause_button.setEnabled(False)
        self.pause_button.setChecked(False)
        self.speed_label.setText(t("run.speed_idle"))
        self._log_console(t("run.sim_stopped"))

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
            for index, dock in enumerate(self._monitor_docks):
                if index < len(current_sim.screens):
                    screen = current_sim.screens[index]
                    dock.screen_widget.update_screen(screen.commands, screen.width, screen.height)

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
        self.speed_label.setText(t("run.speed_value", value=f"{ticks_per_second:.0f}"))

    def _log_console(self, message: str) -> None:
        self.console_dock.append_message(message)

    def _set_file_status(self, filename: str, status: str) -> None:
        """Обновляет состояние файла (точка в бейдже дерева проекта)."""
        if status == STATUS_IDLE:
            self._file_statuses.pop(filename, None)
        else:
            self._file_statuses[filename] = status
        self.project_tree_dock.set_file_status(filename, status)

    def _reset_file_statuses(self) -> None:
        """Сбрасывает состояния всех файлов в idle (серое)."""
        self._file_statuses = {}
        self.project_tree_dock.set_file_statuses({})

    def _log_console_error(self, message: str) -> None:
        self.console_dock.append_error(t("console.error", message=message))
        self.run_button.setChecked(False)

    def _log_network_print(self, filename: str, message: str) -> None:
        self.console_dock.append_message(message, tab=filename)

    def _log_network_error(self, filename: str, message: str) -> None:
        """Ошибка одного файла сети не должна глушить остальные — сеть
        останавливается только если упал ИМЕННО текущий открытый файл
        (тот, что показывают доки)."""
        self.console_dock.append_error(
            t("console.error_file", filename=filename, message=message), tab=filename
        )
        self._set_file_status(filename, STATUS_ERROR)
        if filename == self.current_file_name:
            self.run_button.setChecked(False)
            # Подробности — во вкладке скрипта; в Terminal — системное
            # сообщение о том, что симуляция остановлена из-за ошибки.
            self._log_console_error(t("run.error_current_file", filename=filename))

    # ---- проект ----
    def _load_initial_project(self) -> None:
        """При запуске открывает последний сохранённый проект (если он ещё
        существует); когда сохранённых проектов нет — создаёт новый проект
        в памяти. Такой проект становится настоящим только после сохранения
        (тогда спрашиваем название и папку); при закрытии без сохранения он
        просто удаляется."""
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
        # Единая точка: сюда стекаются и открытие вкладки (см. `_open_file`/
        # `_open_library`), и любая программная перезапись текста активной
        # вкладки (например, «Вставить»/«Удалить» библиотеку), поэтому
        # подсветку #3C00BE достаточно пересчитывать только тут + по мере
        # набора текста (см. `_on_editor_text_changed`).
        self._refresh_library_include_highlight()
        # То же самое для зелёной группы «Библиотеки» — при переключении на
        # вкладку самой библиотеки её собственные функции нужно исключить
        # из зелёного списка (см. `_refresh_library_completions_and_highlight`).
        self._refresh_library_completions_and_highlight()

    def _create_unsaved_project(self) -> None:
        project = Project.new_unsaved(name=t("project.unsaved_default_name"))
        self.project = project
        self.color_picker_dock.set_custom_palette(project.custom_palette)
        self._sync_monitors_from_project(project)
        # Выбор файлов для запуска — состояние сессии, не проекта: у нового/
        # только что открытого проекта всегда начинаем с "Все файлы проекта".
        self.run_options_button.set_value("all")
        self.current_file_name = "main.lua"
        self._open_tabs = ["main.lua"]
        self._library_tabs = set()
        self._library_dirty = set()
        self._set_editor_text(project.read_file("main.lua"))
        self._reset_file_statuses()
        self.project_tree_dock.show_project(project, libraries.list_libraries())
        self._sync_tabs()
        self._update_window_title()
        self._refresh_routing_ui()
        self._apply_input_sources_to_project()

    # ---- своя рамка окна ----
    def _maybe_start_edge_resize(self, event) -> bool:
        """Ресайв с краёв окна при Qt.FramelessWindowHint — ЗАПАСНОЙ путь:
        работает только там, где не включилась нативная рамка Windows
        (`win_native_frame.enable_native_frame`: offscreen, не-Windows,
        сбой вызова) — на реальном окне края обрабатывает сама система
        через WM_NCHITTEST. Докам необязателен: они занимают всю площадь
        окна вплотную к границам, поэтому обычный mousePressEvent самого
        MainWindow до курсора у края никогда бы не дошёл (событие получил
        бы дочерний виджет дока) — ловим клик через общий eventFilter на
        QApplication (см. __init__), который видит событие раньше/независимо
        от того, какой виджет визуально там находится. НЕ через nativeEvent
        у виджета: переопределение nativeEvent на этом стенде надёжно роняло
        процесс через несколько секунд после запуска
        (STATUS_FATAL_USER_CALLBACK_EXCEPTION, 0xC000041D) —
        воспроизвелось даже с пустым телом метода, то есть дело не в логике
        обработчика, а в самом факте перехвата нативных сообщений ОКНА из
        Python (нативный фильтр уровня приложения в win_native_frame.py
        этому не подвержен: он не виртуальный метод виджета)."""
        if self._native_frame_applied or self.isMaximized():
            return False
        pos = event.globalPosition().toPoint()
        local_x = pos.x() - self.x()
        local_y = pos.y() - self.y()
        edges = Qt.Edge(0)
        if local_x <= _RESIZE_MARGIN:
            edges |= Qt.Edge.LeftEdge
        elif local_x >= self.width() - _RESIZE_MARGIN:
            edges |= Qt.Edge.RightEdge
        if local_y <= _RESIZE_MARGIN:
            edges |= Qt.Edge.TopEdge
        elif local_y >= self.height() - _RESIZE_MARGIN:
            edges |= Qt.Edge.BottomEdge
        if not edges:
            return False
        handle = self.windowHandle()
        if handle is None:
            return False
        handle.startSystemResize(edges)
        return True

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # Диагностика максимизации: размер, который Qt применил к виджетам.
        from src.ui.win_native_frame import diag_log

        diag_log(f"qt resizeEvent size={self.width()}x{self.height()}")
        # Обрезает форму самого окна (не только рисунок) по скруглённому
        # прямоугольнику — без этого дочерние виджеты (тулбар/доки, они
        # доходят до самых краёв) рисовали бы прямые углы поверх скруглённой
        # рамки из paintEvent.
        self._apply_window_mask()
        self._schedule_stale_tab_bar_hide()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        # QMainWindow не красит border/border-radius из QSS так же надёжно,
        # как обычный QWidget (см. _WINDOW_BORDER_WIDTH) — рамка рисуется
        # вручную поверх фона, цвет берётся из активной темы напрямую
        # (MainWindow не хранит её у себя, а ThemeSettingsDialog не
        # сообщает об изменениях обратно).
        theme = load_active_theme()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(theme.get("border", "#323232")), _WINDOW_BORDER_WIDTH)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        half = _WINDOW_BORDER_WIDTH / 2
        rect = QRectF(self.rect()).adjusted(half, half, -half, -half)
        painter.drawRoundedRect(rect, _WINDOW_BORDER_RADIUS, _WINDOW_BORDER_RADIUS)

    # ---- закрытие окна ----
    def closeEvent(self, event) -> None:
        """Перед закрытием напоминает о несохранённых изменениях: предлагает
        сохранить, сбросить или отменить закрытие."""
        if not self._confirm_close():
            event.ignore()
            return
        event.accept()
        # Фильтр на QApplication (ресайз с краёв + наведение вкладок тулбара)
        # снимается явно: без этого он продолжает получать события, пока Qt
        # разрушает дочерние виджеты окна уже после того, как Python-обёртка
        # окна начала размонтироваться (последовательность в main.py), и
        # обращение к self.file_button из eventFilter бросает AttributeError —
        # а необработанное исключение из eventFilter аварийно завершает
        # процесс. Проявлялось на выходе после запущенной симуляции.
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        # Нативная рамка держит HWND окна в фильтре приложения — снимаем,
        # чтобы сообщения полуразрушенного окна больше не перехватывались.
        disable_native_frame(self)
        # Фоновый поток рендера карты живёт в общем синглтоне (переживает
        # пересоздание Simulator-ов, см. `get_map_renderer`) — его никто не
        # останавливает вместе с окном. Без явной остановки он уничтожается
        # всё ещё запущенным при выходе из приложения, и Qt аварийно
        # завершает процесс («QThread: Destroyed while thread is still
        # running») — именно так приложение падало на выходе после любого
        # запуска симуляции.
        shutdown_map_renderer()

    def _confirm_close(self) -> bool:
        """True — окно можно закрыть. При несохранённых изменениях спрашиваем:
        сохранить / сбросить / отменить. Сброс = изменения теряются (если
        проект ещё не был сохранён, он удаляется вместе с окном)."""
        self._sync_input_sources_to_project()
        self._flush_current_buffer()

        if not self._has_unsaved_changes():
            return True

        answer = QMessageBox.question(
            self,
            t("msg.save_file.question_title"),
            t("msg.close.question"),
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Cancel:
            return False
        if answer == QMessageBox.StandardButton.Discard:
            return True
        return self._save_project()

    def _has_unsaved_changes(self) -> bool:
        """Есть ли правки, ещё не записанные на диск: несохранённые файлы
        проекта (правки редактора, конфигурации каналов, источники ввода) или
        несохранённые правки файлов библиотек."""
        if self.project is not None and self.project.dirty:
            return True
        return bool(self._library_dirty)

    def _new_project(self) -> None:
        """Проект — папка на диске: спрашиваем название, потом папку, куда
        её положить, и создаём/сохраняем сразу же (второй раз называть не
        придётся — дальше проект просто открывается по пути)."""
        name, ok = QInputDialog.getText(self, t("msg.new_project.title"), t("msg.new_project.prompt"))
        if not ok or not name.strip():
            return
        name = name.strip()

        parent_str = QFileDialog.getExistingDirectory(self, t("msg.new_project.select_folder"))
        if not parent_str:
            return

        path = Path(parent_str) / name
        if path.exists():
            QMessageBox.warning(self, t("msg.new_project.title"), t("msg.new_project.exists", path=path))
            return

        try:
            project = Project.create(path, name)
        except OSError as error:
            QMessageBox.warning(self, t("msg.new_project.title"), t("msg.new_project.failed", error=error))
            return

        self.project = project
        self.color_picker_dock.set_custom_palette(project.custom_palette)
        self._sync_monitors_from_project(project)
        # Выбор файлов для запуска — состояние сессии, не проекта: у нового/
        # только что открытого проекта всегда начинаем с "Все файлы проекта".
        self.run_options_button.set_value("all")
        recent_projects.add_recent_project(project.path)
        self._reset_disk_state()  # для автообновления внешних изменений
        self._reset_file_statuses()
        self.current_file_name = "main.lua"
        self._open_tabs = ["main.lua"]
        self._library_tabs = set()
        self._library_dirty = set()
        self._set_editor_text(project.read_file("main.lua"))
        self.project_tree_dock.show_project(project, libraries.list_libraries())
        self._sync_tabs()
        self._update_window_title()
        self._refresh_routing_ui()
        self._apply_input_sources_to_project()

    def _open_project(self) -> None:
        path_str = QFileDialog.getExistingDirectory(self, t("msg.open_project.select_folder"))
        if not path_str:
            return
        self._open_project_path(Path(path_str))

    def _open_project_path(self, path: Path, silent: bool = False) -> bool:
        try:
            project = Project.open(path)
        except (OSError, ValueError) as error:
            if not silent:
                QMessageBox.warning(self, t("msg.open_project.title"), t("msg.open_project.failed", error=error))
            return False

        # Старый буфер редактора не должен попасть в новый проект:
        # _open_file() перед переключением вызывает _flush_current_buffer(),
        # который пишет текст текущего файла в self.project — если оставить
        # здесь старое имя файла, оно перезапишет main.lua нового проекта.
        self.current_file_name = None
        self.project = project
        self.color_picker_dock.set_custom_palette(project.custom_palette)
        self._sync_monitors_from_project(project)
        # Выбор файлов для запуска — состояние сессии, не проекта: у нового/
        # только что открытого проекта всегда начинаем с "Все файлы проекта".
        self.run_options_button.set_value("all")
        recent_projects.add_recent_project(project.path)
        self._reset_file_statuses()
        self.project_tree_dock.show_project(project, libraries.list_libraries())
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
            self._apply_input_sources_to_project()
        # Снимок диска для автообновления внешних изменений (см.
        # _scan_external_changes) — от этого момента, чтобы правки,
        # сделанные ДО открытия, не считались «внешними».
        self._reset_disk_state()
        return True

    def _refresh_recent_menu(self) -> None:
        self.recent_menu.clear()
        recents = recent_projects.get_recent_projects()
        if not recents:
            empty_action = self.recent_menu.addAction(t("msg.recent.empty"))
            empty_action.setEnabled(False)
            return
        for path in recents:
            action = self.recent_menu.addAction(path.name)
            action.triggered.connect(lambda _checked=False, p=path: self._open_project_path(p))

    def _ensure_project_path(self) -> bool:
        """Если у проекта ещё нет папки на диске (новый несохранённый проект),
        запрашивает название и папку — как при "Новый проект", но для уже
        существующего в памяти проекта (например, дефолтного при первом запуске).
        Возвращает False, если пользователь отменил или путь занят."""
        if self.project.path is not None:
            return True

        name, ok = QInputDialog.getText(
            self, t("msg.save_project.title"), t("msg.save_project.prompt"), text=self.project.name
        )
        if not ok or not name.strip():
            return False
        name = name.strip()

        parent_str = QFileDialog.getExistingDirectory(self, t("msg.save_project.select_folder"))
        if not parent_str:
            return False

        path = Path(parent_str) / name
        if path.exists():
            QMessageBox.warning(self, t("msg.save_project.title"), t("msg.new_project.exists", path=path))
            return False

        self.project.name = name
        self.project.path = path
        return True

    # ---- вкладки открытых файлов ----
    def _is_tab_dirty(self, filename: str) -> bool:
        if filename in self._library_tabs:
            return filename in self._library_dirty
        return self.project is not None and filename in self.project.dirty

    def _sync_tabs(self) -> None:
        """Перестраивает вкладки редактора под `_open_tabs`. Текст «имя •» —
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
            label = f"{filename} •" if self._is_tab_dirty(filename) else filename
            index = tabs.addTab(label)
            tabs.setTabData(index, filename)
        if self.current_file_name in self._open_tabs:
            tabs.setCurrentIndex(self._open_tabs.index(self.current_file_name))
        tabs.blockSignals(False)
        tabs.set_library_files(self._library_tabs)
        self.editor_dock.set_empty_state(not self._open_tabs)

    def _update_tab_markers(self) -> None:
        """Обновляет только маркеры «•» справа от имени на вкладках — без перестройки
        (когда поменялся лишь dirty-флаг текущего/открытого файла)."""
        if self.project is None:
            return
        tabs = self.editor_dock.tabs
        tabs.blockSignals(True)
        for index, filename in enumerate(self._open_tabs):
            label = f"{filename} •" if self._is_tab_dirty(filename) else filename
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

        self._sync_input_sources_to_project()

        if prompt and self._is_tab_dirty(filename):
            answer = QMessageBox.question(
                self,
                t("msg.save_file.question_title"),
                t("msg.save_file.question", name=filename),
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
            self._refresh_project_tree()

    def _open_file(self, filename: str) -> None:
        if self.project is None:
            return
        try:
            content = self.project.read_file(filename)
        except KeyError as error:
            QMessageBox.warning(self, t("msg.open_file.title"), str(error))
            return

        # Буфер редактора синхронизируется ПЕРЕД переключением — иначе
        # несохранённые правки в прежнем файле молча терялись бы.
        self._sync_input_sources_to_project()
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
        self._apply_input_sources_to_project()

    # ---- автообновление изменённых извне файлов ----
    def _read_disk_state(self) -> dict[str, tuple[int, int]]:
        """Снимок папки проекта: относительный путь -> (mtime_ns, размер)."""
        project = self.project
        if project is None or project.path is None or not project.path.is_dir():
            return {}
        state: dict[str, tuple[int, int]] = {}
        for lua_path in project.path.rglob("*.lua"):
            try:
                stat = lua_path.stat()
                state[lua_path.relative_to(project.path).as_posix()] = (stat.st_mtime_ns, stat.st_size)
            except OSError:
                continue
        return state

    def _reset_disk_state(self) -> None:
        self._disk_state = self._read_disk_state()

    def _scan_external_changes(self) -> None:
        """Раз в секунду сверяет папку проекта с памятью — файлы, изменённые/
        добавленные/удалённые сторонним редактором, подхватываются без
        перезапуска IDE. Файл с несохранёнными правками (в `project.dirty`)
        не перезагружается — только предупреждение в консоль, чтобы не
        затирать работу пользователя. Собственные сохранения (Ctrl+S) и
        создание файлов из IDE не считаются «внешними»: их содержимое
        совпадает с памятью и молча обновляет лишь снимок."""
        project = self.project
        if project is None or project.path is None or not project.path.is_dir():
            return
        disk = self._read_disk_state()
        previous = self._disk_state
        self._disk_state = disk

        changed = [name for name, stamp in disk.items() if previous.get(name) != stamp]
        removed = [name for name in previous if name not in disk]
        if not changed and not removed:
            return

        # Правки в текущем файле живут в буфере редактора — синхронизируем
        # его в память, чтобы сравнение «диск против памяти» было честным.
        self._sync_input_sources_to_project()
        self._flush_current_buffer()

        tree_changed = False
        for name in changed:
            try:
                content = (project.path / name).read_text(encoding="utf-8")
            except OSError:
                continue
            if name in project.files:
                if content == project.files[name]:
                    continue  # собственное сохранение из IDE или touch без правок
                if name in project.dirty:
                    self._log_console(t("project.external_conflict", name=name))
                    continue
                project.files[name] = content
                if name == self.current_file_name:
                    self._reload_current_editor_text(content)
                self._log_console(t("project.external_reloaded", name=name))
            else:
                project.files[name] = content
                tree_changed = True
                self._log_console(t("project.external_added", name=name))

        for name in removed:
            if name not in project.files:
                continue
            if name in project.dirty:
                # Несохранённые правки — оставляем файл в памяти и во вкладке:
                # Ctrl+S вернёт его на диск.
                self._log_console(t("project.external_removed_unsaved", name=name))
                continue
            project.remove_file(name)  # память + вычистка ссылок трансляции/приёма
            tree_changed = True
            if name in self._open_tabs:
                self._close_editor_tab(name, prompt=False)
            self._log_console(t("project.external_removed", name=name))

        if tree_changed:
            self._refresh_project_tree()
            self._refresh_routing_ui()

    def _reload_current_editor_text(self, content: str) -> None:
        """Заменяет текст редактора с сохранением позиции курсора/выделения
        (внешний файл перезагружен, пользователь продолжит там же, где был)."""
        editor = self.editor_dock.editor
        cursor = editor.textCursor()
        position, anchor = cursor.position(), cursor.anchor()
        self._set_editor_text(content)
        limit = editor.document().characterCount() - 1
        new_cursor = editor.textCursor()
        new_cursor.setPosition(min(position, max(limit, 0)))
        if anchor != position:
            new_cursor.setPosition(min(anchor, max(limit, 0)), QTextCursor.MoveMode.KeepAnchor)
        editor.setTextCursor(new_cursor)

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
            QMessageBox.warning(self, t("msg.open_library.title"), str(error))
            return

        self._sync_input_sources_to_project()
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
        self._apply_input_sources_to_project()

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

    def _on_editor_text_changed(self) -> None:
        """Помечает текущий файл "не сохранён" (точка в дереве проекта или
        маркер «•» на вкладке) при первой же правке после загрузки."""
        if self._loading_file or self.current_file_name is None:
            return
        if self.current_file_name in self._library_tabs:
            if self.current_file_name not in self._library_dirty:
                self._library_dirty.add(self.current_file_name)
                self._update_tab_markers()
            self._refresh_library_include_highlight()
            self._refresh_library_completions_and_highlight()
            return
        # Параметр, случайно названный так же, как функция включённой
        # библиотеки, не должен подсвечиваться зелёным — пересчитываем
        # список исключений и в файлах проекта, не только в библиотеках
        # (см. `_refresh_library_completions_and_highlight`).
        self._refresh_library_completions_and_highlight()
        if self.project is None:
            return
        if self.current_file_name not in self.project.dirty:
            self.project.dirty.add(self.current_file_name)
            self._refresh_project_tree()
            self._update_tab_markers()

    def _refresh_library_include_highlight(self) -> None:
        """Обновляет группу подсветки #3C00BE «Функции include» — функции,
        которые в ТЕКУЩЕЙ открытой вкладке библиотеки на самом деле
        определены в ДРУГОЙ библиотеке, подключённой командой
        `include(...)` (см. `src.lua.libraries.parse_includes`/
        `collect_functions_with_includes`). Для файлов проекта (не
        библиотек) группа всегда пустая — `include` там недоступна вообще.

        `_loading_file` вокруг `set_included_library_functions` — как и в
        `_refresh_library_completions_and_highlight`: сам вызов дёргает
        `rehighlight()`, а тот эмитит `textChanged`, который иначе снова
        попал бы сюда же и/или ложно пометил файл "не сохранён"."""
        words: list[str] = []
        if self.current_file_name is not None and self.current_file_name in self._library_tabs:
            source = self.editor_dock.editor.toPlainText()
            own_functions = libraries.parse_functions(source)
            local_names = libraries.parse_local_names(source)
            included_functions: dict[str, str] = {}
            for included_name in libraries.parse_includes(source):
                included_functions.update(libraries.collect_functions_with_includes(included_name))
            # Параметр или локальная переменная, случайно названные так же,
            # как включённая через `include` функция, — это локальное имя,
            # а не обращение к библиотеке, красить его отдельным цветом не
            # нужно (см. ту же логику для группы «Библиотеки» в
            # `_refresh_library_completions_and_highlight`).
            words = sorted(set(included_functions) - set(own_functions) - local_names)

        was_loading = self._loading_file
        self._loading_file = True
        try:
            self.editor_dock.highlighter.set_included_library_functions(words)
        finally:
            self._loading_file = was_loading

    def _report_save_error(self, error: OSError, *, show_error: bool = True) -> None:
        """Сообщает об ошибке записи на диск, не роняя приложение.

        Папка проекта может быть временно недоступна для записи (OneDrive,
        антивирус, права доступа). Исключение из слота Qt завершило бы
        приложение, поэтому показываем предупреждение и пишем в консоль."""
        message = t("msg.project_save_failed", error=error)
        self.console_dock.append_error(t("console.error", message=message))
        if show_error:
            QMessageBox.warning(self, t("msg.save_project.title"), message)

    def _write_files_with_elevation(
        self,
        files: list[tuple[Path, str]],
        *,
        remember_decline: bool = False,
    ) -> bool:
        """Пишет файлы проекта; при PermissionError предлагает запросить права
        администратора и повторить запись через elevated-помощник."""
        try:
            for path, content in files:
                path.parent.mkdir(parents=True, exist_ok=True)
                write_text_with_retry(path, content)
            self._elevation_declined = False
            return True
        except PermissionError as error:
            return self._request_elevated_write(
                files, original_error=error, remember_decline=remember_decline
            )
        except OSError as error:
            self._report_save_error(error)
            return False

    def _request_elevated_write(
        self,
        files: list[tuple[Path, str]],
        *,
        original_error: PermissionError,
        remember_decline: bool = False,
    ) -> bool:
        """Спрашивает пользователя и запускает elevated-помощник записи."""
        if remember_decline and self._elevation_declined:
            self._report_save_error(original_error)
            return False
        answer = QMessageBox.question(
            self,
            t("msg.elevation.title"),
            t("msg.elevation.question"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer != QMessageBox.StandardButton.Yes:
            if remember_decline:
                self._elevation_declined = True
            self._report_save_error(original_error)
            return False
        root = self.project.path if self.project is not None else None
        if root is None:
            self._report_save_error(original_error)
            return False
        self._log_console(t("msg.elevation.requesting"))
        try:
            success, detail = run_elevated_write(files, root=root)
        except Exception as error:
            success, detail = False, str(error)
        if success:
            self._elevation_declined = False
            self._log_console(t("msg.elevation.saved"))
            return True
        message = detail or t("msg.project_save_failed", error=original_error)
        self.console_dock.append_error(t("console.error", message=message))
        QMessageBox.warning(self, t("msg.elevation.title"), message)
        return False

    def _save_project_metadata(self, *, show_error: bool = True) -> bool:
        """Сохраняет project.json, перехватывая ошибки записи.

        Возвращает True при успехе. При PermissionError предлагает запросить
        права администратора (для автоматических сохранений — один раз за
        сессию, если пользователь отказался; явные сохранения спрашивают
        всегда)."""
        if self.project is None or self.project.path is None:
            return False
        files = [(self.project.path / METADATA_FILENAME, self.project.metadata_json())]
        if not show_error:
            try:
                write_text_with_retry(files[0][0], files[0][1])
                return True
            except OSError as error:
                self._report_save_error(error)
                return False
        return self._write_files_with_elevation(files, remember_decline=True)

    def _save_current_file(self) -> None:
        """Сохраняет на диск текущий файл и метаданные проекта (project.json) —
        иначе конфигурация входов/связей файла осталась бы только в памяти и
        терялась при перезапуске, а метка «не сохранён» гасла бы ложно (Ctrl+S)."""
        if self.current_file_name is None:
            return

        if self.current_file_name in self._library_tabs:
            try:
                libraries.write_library(self.current_file_name, self.editor_dock.editor.toPlainText())
            except OSError as error:
                self._report_save_error(error)
                return
            self._library_dirty.discard(self.current_file_name)
            self._update_tab_markers()
            self._update_window_title()
            self._refresh_library_completions_and_highlight()
            self._log_console(t("msg.library_saved", name=self.current_file_name))
            return

        if self.project is None:
            return
        self.project.save_file(self.current_file_name, self.editor_dock.editor.toPlainText())
        if not self._ensure_project_path():
            return
        self._sync_input_sources_to_project()
        files = [
            (self.project.path / self.current_file_name, self.editor_dock.editor.toPlainText()),
            (self.project.path / METADATA_FILENAME, self.project.metadata_json()),
        ]
        if not self._write_files_with_elevation(files):
            return
        self.project.dirty.discard(self.current_file_name)
        recent_projects.add_recent_project(self.project.path)
        self._refresh_project_tree()
        self._update_tab_markers()
        self._update_window_title()
        self._log_console(t("msg.file_saved", name=self.current_file_name))

    def _save_project(self) -> bool:
        """Сохраняет весь проект: все файлы на диск + метаданные (project.json),
        т.е. настройки трансляции/приёма каналов (Ctrl+Shift+S). Возвращает
        True, если сохранилось (путь выбран и запись прошла)."""
        if self.project is None:
            return False

        self._sync_input_sources_to_project()
        self._flush_current_buffer()
        if not self._ensure_project_path():
            return False
        files = [
            (self.project.path / name, content)
            for name, content in self.project.files.items()
        ]
        files.append((self.project.path / METADATA_FILENAME, self.project.metadata_json()))
        if not self._write_files_with_elevation(files):
            return False
        self.project.dirty.clear()
        recent_projects.add_recent_project(self.project.path)
        self._refresh_project_tree()
        self._update_tab_markers()
        self._update_window_title()
        self._log_console(t("msg.project_saved"))
        return True

    def _save_file_as(self) -> None:
        if self.project is None:
            QMessageBox.information(self, t("msg.save_as.title"), t("msg.save_as.no_project"))
            return
        if self.current_file_name is None:
            return

        self._flush_current_buffer()
        name, ok = QInputDialog.getText(
            self, t("msg.save_as.title"), t("msg.save_as.prompt"), text=self.current_file_name or "main.lua"
        )
        if not ok or not name.strip():
            return

        self.current_file_name = self.project.save_file(name.strip(), self.editor_dock.editor.toPlainText())
        if not self._ensure_project_path():
            return
        files = [(self.project.path / self.current_file_name, self.editor_dock.editor.toPlainText())]
        if not self._write_files_with_elevation(files):
            return
        self.project.dirty.discard(self.current_file_name)
        recent_projects.add_recent_project(self.project.path)
        self._library_tabs.discard(self.current_file_name)
        if self.current_file_name not in self._open_tabs:
            self._open_tabs.append(self.current_file_name)
        self._refresh_project_tree()
        self._sync_tabs()
        self._update_tab_markers()
        self._update_window_title()
        self._refresh_routing_ui()

    def _add_file_to_project(self, folder: str = "") -> None:
        if self.project is None:
            QMessageBox.information(self, t("msg.add_file.title"), t("msg.add_file.no_project"))
            return

        # Из контекстного меню дерева может прийти путь папки, в которую
        # добавляем (см. ProjectTreeDock._on_context_menu).
        prefix = f"{folder.strip('/')}/" if folder else ""
        name, ok = QInputDialog.getText(self, t("msg.add_file.title"), t("msg.add_file.prompt"), text=prefix)
        if not ok or not name.strip():
            return

        try:
            filename = self.project.add_file(name.strip())
        except ValueError as error:
            QMessageBox.warning(self, t("msg.add_file.title"), str(error))
            return

        if self.project.path is not None:
            files = [(self.project.path / filename, self.project.files[filename])]
            if not self._write_files_with_elevation(files):
                self.project.dirty.add(filename)
        self._refresh_project_tree()
        self._open_file(filename)

    def _on_minify_requested(self, minified: str) -> None:
        """Кнопка «Сжать» в доке редактора: пишет сжатый код активного файла в
        отдельный файл «<имя>_minify.lua» и открывает его. Исходный файл не
        трогается."""
        if self.project is None or self.current_file_name is None:
            return
        if self.current_file_name in self._library_tabs:
            self._log_console(t("msg.minify.library_only"))
            return

        base = self.current_file_name[:-4] if self.current_file_name.lower().endswith(".lua") else self.current_file_name
        target = f"{base}_minify.lua"
        if target == self.current_file_name:
            return

        self.project.save_file(target, minified)
        if not self._ensure_project_path():
            return
        files = [(self.project.path / target, minified)]
        if not self._write_files_with_elevation(files):
            self.project.dirty.add(target)
        recent_projects.add_recent_project(self.project.path)
        self._refresh_project_tree()
        self._open_file(target)
        self._log_console(t("msg.minify.created", name=target, used=len(minified)))

    def _remove_file_from_project(self, filename: str) -> None:
        if self.project is None:
            return

        answer = QMessageBox.question(self, t("msg.delete_file.title"), t("msg.delete_file.question", name=filename))
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._sync_input_sources_to_project()
        try:
            self.project.remove_file(filename)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, t("msg.delete_file.title"), str(error))
            return

        # метаданные могли измениться — вычищены ссылки на удалённый файл
        self._save_project_metadata()
        self._refresh_project_tree()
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
                self._apply_input_sources_to_project()
        else:
            self._sync_tabs()
        self._refresh_routing_ui()

    def _rename_file_in_project(self, old_name: str) -> None:
        if self.project is None:
            return
        name, ok = QInputDialog.getText(
            self, t("msg.rename_file.title"), t("msg.rename_file.prompt"), text=old_name
        )
        if not ok or not name.strip():
            return
        self._sync_input_sources_to_project()
        try:
            real = self.project.rename_file(old_name, name.strip())
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, t("msg.rename_file.title"), str(error))
            return

        # ссылки на файл в broadcast/receive могли измениться
        self._save_project_metadata()
        if old_name in self._open_tabs:
            self._open_tabs[self._open_tabs.index(old_name)] = real
        self._library_tabs.discard(old_name)  # это файл проекта, а не библиотека
        if self.current_file_name == old_name:
            self.current_file_name = real
        self._refresh_project_tree()
        self._sync_tabs()
        self._update_window_title()
        self._refresh_routing_ui()
        self._log_console(t("msg.file_renamed", old=old_name, new=real))

    # ---- перемещение файлов в браузере проекта (drag & drop) ----
    def _move_project_file_to_folder(self, filename: str, target_folder: str) -> None:
        if self.project is None or filename not in self.project.files:
            return
        target_folder = target_folder.strip("/")
        parent = filename.rsplit("/", 1)[0] if "/" in filename else ""
        if target_folder == parent:
            return
        basename = filename.rsplit("/", 1)[-1]
        new_name = f"{target_folder}/{basename}" if target_folder else basename
        if new_name in self.project.files:
            QMessageBox.warning(self, t("msg.move_file.title"), t("msg.move_file.exists", name=new_name))
            return
        self._sync_input_sources_to_project()
        self._flush_current_buffer()
        try:
            real = self.project.rename_file(filename, new_name)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, t("msg.move_file.title"), str(error))
            return
        self._save_project_metadata()
        if filename in self._open_tabs:
            self._open_tabs[self._open_tabs.index(filename)] = real
        if self.current_file_name == filename:
            self.current_file_name = real
        self._refresh_project_tree()
        self._sync_tabs()
        self._update_window_title()
        self._refresh_routing_ui()
        self._refresh_channel_values_ui()
        self._log_console(t("msg.file_moved", old=filename, new=real))

    def _move_project_file_to_libraries(self, filename: str) -> None:
        if self.project is None or filename not in self.project.files:
            return
        library_name = filename.rsplit("/", 1)[-1]
        if library_name.lower().endswith(".lua"):
            library_name = library_name[:-4]
        if library_name in libraries.list_libraries():
            QMessageBox.warning(
                self, t("msg.move_file.title"), t("msg.move_file.library_exists", name=library_name)
            )
            return
        self._sync_input_sources_to_project()
        self._flush_current_buffer()
        content = self._text_for_project_file(filename)
        try:
            real = libraries.create_library(library_name, content)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, t("msg.move_file.title"), str(error))
            return
        try:
            self.project.remove_file(filename)
        except (ValueError, OSError) as error:
            libraries.delete_library(real)
            QMessageBox.warning(self, t("msg.move_file.title"), str(error))
            return
        self._save_project_metadata()
        was_current = filename == self.current_file_name
        was_open = filename in self._open_tabs
        if was_open:
            self._open_tabs[self._open_tabs.index(filename)] = real
            self._library_tabs.add(real)
            self._library_dirty.discard(real)
        if was_current:
            self.current_file_name = real
        self._refresh_project_tree()
        self._sync_tabs()
        self._update_window_title()
        self._refresh_routing_ui()
        self._refresh_library_completions_and_highlight()
        self._refresh_library_include_highlight()
        if was_current:
            self._apply_input_sources_to_project()
            self._refresh_channel_values_ui()
        self._log_console(t("msg.file_moved_to_library", name=filename, library=real))

    def _move_library_to_project_folder(self, library_name: str, target_folder: str) -> None:
        if self.project is None:
            return
        target_folder = target_folder.strip("/")
        try:
            content = libraries.read_library(library_name)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, t("msg.move_file.title"), str(error))
            return
        target_name = f"{target_folder}/{library_name}.lua" if target_folder else f"{library_name}.lua"
        if target_name in self.project.files:
            QMessageBox.warning(self, t("msg.move_file.title"), t("msg.move_file.exists", name=target_name))
            return
        self._sync_input_sources_to_project()
        self._flush_current_buffer()
        self.project.save_file(target_name, content)
        if self.project.path is not None:
            if not self._write_files_with_elevation([(self.project.path / target_name, content)]):
                self.project.files.pop(target_name, None)
                self.project.dirty.discard(target_name)
                return
        else:
            self.project.dirty.add(target_name)
        libraries.delete_library(library_name)
        if library_name in self._enabled_libraries:
            self._enabled_libraries.discard(library_name)
            self._save_enabled_libraries()
        was_current = library_name == self.current_file_name
        was_open = library_name in self._open_tabs
        if was_open:
            self._open_tabs[self._open_tabs.index(library_name)] = target_name
            self._library_tabs.discard(library_name)
            self._library_dirty.discard(library_name)
        if was_current:
            self.current_file_name = target_name
        self._save_project_metadata()
        self._refresh_project_tree()
        self._sync_tabs()
        self._update_window_title()
        self._refresh_routing_ui()
        self._refresh_library_completions_and_highlight()
        self._refresh_library_include_highlight()
        if was_current:
            self._apply_input_sources_to_project()
            self._refresh_channel_values_ui()
        self._log_console(t("msg.library_moved_to_project", library=library_name, name=target_name))

    # ---- Open in explorer / Copy path (контекстное меню дерева) ----
    def _resolve_tree_path(self, kind: str, name: str) -> Path | None:
        if kind == "library_file":
            return libraries.path_for(name)
        if kind == "library_folder":
            return libraries.LIBRARIES_DIR
        if self.project is None or self.project.path is None:
            return None
        if kind == "project_file":
            return self.project.path / name
        if kind == "project_folder":
            return self.project.path / name if name else self.project.path
        return None

    def _on_open_in_explorer_requested(self, kind: str, name: str) -> None:
        path = self._resolve_tree_path(kind, name)
        if path is None:
            QMessageBox.information(self, t("msg.open_in_explorer.title"), t("msg.open_in_explorer.no_path"))
            return
        if not path.exists():
            QMessageBox.warning(
                self, t("msg.open_in_explorer.title"), t("msg.open_in_explorer.not_found", path=path)
            )
            return
        is_file = kind in ("project_file", "library_file")
        if os.name == "nt":
            if is_file:
                subprocess.Popen(["explorer", f"/select,{path}"])
            else:
                subprocess.Popen(["explorer", str(path)])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path if not is_file else path.parent)))

    def _on_copy_path_requested(self, kind: str, name: str) -> None:
        path = self._resolve_tree_path(kind, name)
        if path is None:
            QMessageBox.information(self, t("msg.copy_path.title"), t("msg.copy_path.no_path"))
            return
        QApplication.clipboard().setText(str(path))

    # ---- папки в браузере проекта ----
    def _add_folder_to_project(self, folder: str = "") -> None:
        if self.project is None:
            QMessageBox.information(self, t("msg.add_folder.title"), t("msg.add_file.no_project"))
            return

        prefix = f"{folder.strip('/')}/" if folder else ""
        name, ok = QInputDialog.getText(self, t("msg.add_folder.title"), t("msg.add_folder.prompt"), text=prefix)
        if not ok or not name.strip():
            return

        try:
            if not self._ensure_project_path():
                return
            created = self.project.add_folder(name.strip())
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, t("msg.add_folder.title"), str(error))
            return

        self._refresh_project_tree()
        self._log_console(t("msg.folder_created", name=created))

    def _rename_folder_in_project(self, path: str) -> None:
        if self.project is None:
            return
        name, ok = QInputDialog.getText(
            self, t("msg.rename_folder.title"), t("msg.rename_folder.prompt"),
            text=path.rsplit("/", 1)[-1],
        )
        if not ok or not name.strip():
            return
        self._sync_input_sources_to_project()
        try:
            real = self.project.rename_folder(path, f"{path.rsplit('/', 1)[0]}/{name.strip()}" if "/" in path else name.strip())
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, t("msg.rename_folder.title"), str(error))
            return

        self._save_project_metadata()
        # вкладки и текущий файл, лежавшие в папке, переезжают с ней
        self._open_tabs = [real + tab[len(path):] if tab.startswith(f"{path}/") else tab
                           for tab in self._open_tabs]
        if self.current_file_name is not None and self.current_file_name.startswith(f"{path}/"):
            self.current_file_name = real + self.current_file_name[len(path):]
        self._refresh_project_tree()
        self._sync_tabs()
        self._update_tab_markers()
        self._update_window_title()
        self._refresh_routing_ui()
        self._log_console(t("msg.folder_renamed", old=path, new=real))

    def _remove_folder_from_project(self, path: str) -> None:
        if self.project is None:
            return
        answer = QMessageBox.question(
            self, t("msg.delete_folder.title"), t("msg.delete_folder.question", name=path)
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._sync_input_sources_to_project()
        try:
            removed = self.project.remove_folder(path)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, t("msg.delete_folder.title"), str(error))
            return

        self._save_project_metadata()
        for filename in removed:
            if filename in self._open_tabs:
                self._close_editor_tab(filename, prompt=False)
        self._refresh_project_tree()
        self._sync_tabs()
        self._refresh_routing_ui()
        self._log_console(t("msg.folder_removed", name=path, count=len(removed)))

    def _update_window_title(self) -> None:
        if self.project is None:
            title = "SIDE"
        else:
            project_label = self.project.name if self.project.path is not None else f"{self.project.name}{t('msg.unsaved_suffix')}"
            file_part = f" — {self.current_file_name}" if self.current_file_name else ""
            title = f"SIDE — {project_label}{file_part}"
        self.setWindowTitle(title)
        self.title_drag_handle.title_label.setText(title)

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
        self.output_dock.set_broadcast_state(
            broadcast_cfg.targets,
            broadcast_cfg.numbers,
            broadcast_cfg.bools,
            broadcast_cfg.numbers_delay,
            broadcast_cfg.bools_delay,
        )

        self.input_dock.set_available_files(other_files)
        receive_cfg = self.project.receive.get(self.current_file_name, ReceiveConfig())
        self.input_dock.set_receive_state(receive_cfg.sources, receive_cfg.numbers_delay, receive_cfg.bools_delay)

    def _refresh_connections_graph(self) -> None:
        """Граф связей файлов проекта — узлы и стрелки только по реально
        работающим связям (см. `compute_active_connections`)."""
        if self.project is None:
            self.connections_dock.set_graph([], [])
            return
        self.connections_dock.set_graph(self.project.list_file_names(), compute_active_connections(self.project))

    def _refresh_run_options_ui(self) -> None:
        """Список файлов в дропдауне "Настройки запуска" — все файлы проекта
        (в отличие от трансляции/приёма, здесь текущий файл тоже валидный
        выбор: его можно явно включить в запуск вместе с другими, см.
        _start_simulation). Сам выбор (всё / конкретные файлы) не сбрасывается
        при рефреше состава файлов — только при смене проекта, см. три места,
        где создаётся/открывается `Project`."""
        if self.project is None:
            self.run_options_button.set_files([])
            return
        self.run_options_button.set_files(self.project.list_file_names())

    def _refresh_routing_ui(self) -> None:
        """Дропдауны/кнопки в OutputDock/InputDock + граф связей + список
        файлов в "Настройках запуска" — везде, где меняется конфигурация
        трансляции/приёма или состав файлов проекта."""
        self._refresh_channel_routing_config_ui()
        self._refresh_connections_graph()
        self._refresh_run_options_ui()

    # ---- размер монитора (общепроектный, не привязан к файлу) ----
    def _on_monitor_size_changed(self, width: int, height: int, monitor_id: str | None = None) -> None:
        """Как и `_on_custom_palette_changed` — сохраняется сразу (если у
        проекта уже есть папка на диске), а не по dirty-флагу файла.
        Дополнительно, в отличие от палитры, применяется «на горячую» к уже
        запущенной симуляции (см. `SimulatorNetwork.set_screen_size`) — без
        перезапуска: `_start_simulation` и так использует этот же размер при
        следующем запуске, но пока сеть уже работает, менять размер в панели
        монитора не должно требовать Stop/Run."""
        if self.project is None:
            return
        config = None
        if monitor_id is not None:
            config = next((m for m in self.project.monitors if m.id == monitor_id), None)
        if config is None and self.project.monitors:
            config = self.project.monitors[0]
        if config is not None:
            config.width = width
            config.height = height
            self.project.monitor_size = [
                self.project.monitors[0].width,
                self.project.monitors[0].height,
            ]
        else:
            self.project.monitor_size = [width, height]
        self._update_monitor_panel()
        if self._network is not None:
            self._network.set_monitor_sizes(self._monitor_sizes())
        if self.project.path is not None and not self._loading_project:
            self._save_project_metadata()

    def _monitor_sizes(self) -> list[tuple[int, int]]:
        if self.project is not None and self.project.monitors:
            return [(m.width, m.height) for m in self.project.monitors]
        return [(SCREEN_WIDTH, SCREEN_HEIGHT)]

    def _next_monitor_number(self) -> int:
        numbers: list[int] = []
        for config in (self.project.monitors if self.project is not None else []):
            if config.id.startswith("monitor_"):
                try:
                    numbers.append(int(config.id.split("_", 1)[1]))
                except ValueError:
                    pass
        return max(numbers, default=0) + 1

    def _create_monitor_dock(self, config: MonitorConfig) -> MonitorDock:
        dock = MonitorDock(
            self,
            monitor_id=config.id,
            name=config.name,
            width=config.width,
            height=config.height,
        )
        dock.attach_input_dock(self.input_dock)
        dock.sizeChanged.connect(
            lambda width, height, monitor_id=config.id: self._on_monitor_size_changed(
                width, height, monitor_id
            )
        )
        dock.customSizesChanged.connect(self._refresh_monitor_resolution_selectors)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock)
        self.tabifyDockWidget(self.monitor_panel_dock, dock)
        dock.setVisible(True)
        self._monitor_docks.append(dock)
        self._monitor_dock_by_id[config.id] = dock
        self.view_menu.addAction(dock.toggleViewAction())
        return dock

    def _sync_monitors_from_project(self, project: Project | None) -> None:
        """Пересоздаёт dock-окна мониторов по списку проекта."""
        self._loading_project = True
        try:
            for dock in list(self._monitor_docks):
                self.removeDockWidget(dock)
                self.view_menu.removeAction(dock.toggleViewAction())
                dock.deleteLater()
            self._monitor_docks.clear()
            self._monitor_dock_by_id.clear()
            self.monitor_dock = None
            QApplication.processEvents()

            configs: list[MonitorConfig] = []
            if project is not None:
                configs = list(project.monitors)
                if not configs and project.monitor_size:
                    configs = [
                        MonitorConfig(
                            id="monitor_1",
                            name="",
                            width=project.monitor_size[0],
                            height=project.monitor_size[1],
                        )
                    ]
                if not configs:
                    configs = [
                        MonitorConfig(
                            id="monitor_1",
                            name="",
                            width=SCREEN_WIDTH,
                            height=SCREEN_HEIGHT,
                        )
                    ]
                used_ids: set[str] = set()
                for index, config in enumerate(configs, start=1):
                    if not config.id or config.id in used_ids:
                        config.id = f"monitor_{index}"
                    used_ids.add(config.id)
                    if not config.name:
                        config.name = t("monitor.default_name", index=index)
                project.monitors = configs
                project.monitor_size = [configs[0].width, configs[0].height]
            else:
                configs = [
                    MonitorConfig(
                        id="monitor_1",
                        name=t("monitor.default_name", index=1),
                        width=SCREEN_WIDTH,
                        height=SCREEN_HEIGHT,
                    )
                ]

            for index, config in enumerate(configs):
                dock = self._create_monitor_dock(config)
                self._apply_monitor_touchscreen_config(
                    dock, config.id, legacy_fallback=(index == 0)
                )
            self.monitor_dock = self._monitor_docks[0] if self._monitor_docks else None
            self._update_monitor_panel()
            if self.monitor_panel_dock is not None:
                self.monitor_panel_dock.raise_()
            self._schedule_stale_tab_bar_hide()
        finally:
            self._loading_project = False

    def _update_monitor_panel(self) -> None:
        if self.monitor_panel_dock is None:
            return
        monitors = []
        for config in (self.project.monitors if self.project is not None else []):
            monitors.append((config.id, config.name, config.width, config.height))
        self.monitor_panel_dock.set_monitors(monitors)

    def _on_add_monitor_requested(self, width: int, height: int) -> None:
        if self.project is None:
            return
        number = self._next_monitor_number()
        config = MonitorConfig(
            id=f"monitor_{number}",
            name=t("monitor.default_name", index=number),
            width=width,
            height=height,
        )
        self.project.monitors.append(config)
        self.project.monitor_size = [
            self.project.monitors[0].width,
            self.project.monitors[0].height,
        ]
        dock = self._create_monitor_dock(config)
        self._apply_monitor_touchscreen_config(dock, config.id)
        self._update_monitor_panel()
        if self._network is not None:
            self._network.set_monitor_sizes(self._monitor_sizes())
        if self.project.path is not None and not self._loading_project:
            self._save_project_metadata()
        dock.raise_()
        self._schedule_stale_tab_bar_hide()

    def _on_monitor_settings_requested(self, monitor_id: str) -> None:
        dock = self._monitor_dock_by_id.get(monitor_id)
        if dock is None:
            return
        dock.raise_()
        dock.show_settings()

    def _on_monitor_delete_requested(self, monitor_id: str) -> None:
        dock = self._monitor_dock_by_id.get(monitor_id)
        if dock is None or self.project is None:
            return
        config = next((m for m in self.project.monitors if m.id == monitor_id), None)
        self.removeDockWidget(dock)
        self.view_menu.removeAction(dock.toggleViewAction())
        dock.deleteLater()
        self._monitor_docks.remove(dock)
        self._monitor_dock_by_id.pop(monitor_id, None)
        if config is not None and config in self.project.monitors:
            self.project.monitors.remove(config)
        self.project.remove_monitor_touchscreen(monitor_id)
        self.project.monitor_size = (
            [self.project.monitors[0].width, self.project.monitors[0].height]
            if self.project.monitors
            else None
        )
        self.monitor_dock = self._monitor_docks[0] if self._monitor_docks else None
        self._update_monitor_panel()
        if self._network is not None:
            self._network.set_monitor_sizes(self._monitor_sizes())
        if self.project.path is not None and not self._loading_project:
            self._save_project_metadata()
        if self.monitor_dock is not None:
            self.monitor_dock.raise_()
        elif self.monitor_panel_dock is not None:
            self.monitor_panel_dock.raise_()
        self._schedule_stale_tab_bar_hide()

    def _refresh_monitor_resolution_selectors(self) -> None:
        if self.monitor_panel_dock is not None:
            self.monitor_panel_dock.refresh_resolutions()
        for dock in self._monitor_docks:
            dock.refresh_resolutions()

    def _find_active_dock_for_tab_bar(self, tab_bar: QTabBar):
        index = tab_bar.currentIndex()
        if index < 0:
            return None
        title = tab_bar.tabText(index)
        for dock in [*self._docks, *self._monitor_docks]:
            if dock.windowTitle() == title and dock.isVisible():
                return dock
        return None

    def _hide_stale_dock_tab_bars(self) -> None:
        """Прячет дублирующиеся QTabBar, которые Qt оставляет от старых
        табифицированных групп (баг QMainWindow при нескольких группах)."""
        for tab_bar in self.findChildren(QTabBar):
            if tab_bar.parentWidget() is not self or tab_bar.count() < 2:
                continue
            active_dock = self._find_active_dock_for_tab_bar(tab_bar)
            if active_dock is None:
                continue
            dock_rect = active_dock.geometry()
            bar_rect = tab_bar.geometry()
            is_current = (
                bar_rect.x() == dock_rect.x()
                and bar_rect.width() == dock_rect.width()
                and bar_rect.y() == dock_rect.y() + dock_rect.height()
            )
            tab_bar.setVisible(is_current)

    def _schedule_stale_tab_bar_hide(self) -> None:
        QTimer.singleShot(0, self._hide_stale_dock_tab_bars)

    def _apply_monitor_touchscreen_config(
        self, dock: MonitorDock, monitor_id: str, *, legacy_fallback: bool = False
    ) -> None:
        if self.project is None or self.current_file_name is None:
            dock.load_touchscreen_config(TouchscreenConfig())
            return
        config = self.project.get_monitor_touchscreen(self.current_file_name, monitor_id)
        if legacy_fallback and config == TouchscreenConfig():
            config = self.project.get_touchscreen(self.current_file_name)
        dock.load_touchscreen_config(config)

    # ---- палитра ColorPickerDock (общепроектная, не привязана к файлу) ----
    def _on_custom_palette_changed(self, colors: list) -> None:
        """Своя палитра пользователя не привязана к конкретному файлу, поэтому
        не помечает файл "не сохранён" — сохраняем метаданные проекта сразу
        же, как и после других структурных изменений (см. `project.save()`
        после переименования/удаления файла), но только если у проекта уже
        есть папка на диске: для ещё не сохранённого нового проекта палитра
        просто остаётся в памяти до первого сохранения (`project.save()`
        всё равно вызывается при любом Save — см. `_save_file`/`_save_project`)."""
        if self.project is None:
            return
        self.project.custom_palette = list(colors)
        if self.project.path is not None and not self._loading_project:
            self._save_project_metadata()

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
        for index, dock in enumerate(self._monitor_docks):
            if index < len(simulator.screens):
                screen = simulator.screens[index]
                dock.screen_widget.update_screen(screen.commands, screen.width, screen.height)

    # ---- источники ввода: конфигурация привязана к текущему файлу ----
    def _sync_input_sources_to_project(self) -> None:
        """Переносит текущие источники ввода дока в конфигурацию текущего
        файла проекта. Вызывается перед переключением файла и перед
        сохранением, чтобы правки вкладок Number/Boolean не терялись."""
        if self.project is None or self.current_file_name is None:
            return
        if self.current_file_name in self._library_tabs:
            return  # у файлов библиотек нет своей конфигурации входов
        if self.current_file_name not in self.project.list_file_names():
            return  # текущий файл не принадлежит открытому проекту
        numbers, bools = self.input_dock.sources_state()
        self.project.set_inputs(self.current_file_name, numbers, bools)
        output_numbers, output_bools = self.output_dock.names_state()
        self.project.set_output_names(self.current_file_name, output_numbers, output_bools)
        for index, dock in enumerate(self._monitor_docks):
            config = TouchscreenConfig(**dock.touchscreen_state())
            self.project.set_monitor_touchscreen(self.current_file_name, dock.monitor_id, config)
            if index == 0:
                self.project.set_touchscreen(self.current_file_name, config)

    def _apply_input_sources_to_project(self) -> None:
        """Загружает конфигурацию входов текущего файла в док; для файлов
        библиотек и отсутствующего файла — очищает карточки."""
        if self.project is None or self.current_file_name is None:
            self.input_dock.load_sources([], [])
            self.output_dock.load_names({}, {})
            for dock in self._monitor_docks:
                dock.load_touchscreen_config(TouchscreenConfig())
            return
        if self.current_file_name in self._library_tabs:
            self.input_dock.load_sources([], [])
            self.output_dock.load_names({}, {})
            for dock in self._monitor_docks:
                dock.load_touchscreen_config(TouchscreenConfig())
            return
        cfg = self.project.get_inputs(self.current_file_name)
        self.input_dock.load_sources(cfg.numbers, cfg.bools)
        output_names_cfg = self.project.get_output_names(self.current_file_name)
        self.output_dock.load_names(output_names_cfg.numbers, output_names_cfg.bools)
        for index, dock in enumerate(self._monitor_docks):
            config = self.project.get_monitor_touchscreen(self.current_file_name, dock.monitor_id)
            if index == 0 and config == TouchscreenConfig():
                config = self.project.get_touchscreen(self.current_file_name)
            dock.load_touchscreen_config(config)

    # ---- библиотеки ----
    def _save_enabled_libraries(self) -> None:
        """Сохраняет список включённых кнопкой «Включить» библиотек в
        настройки (JSON-строка, как недавние проекты, чтобы имена с запятыми
        не рвали INI-список)."""
        settings = get_settings()
        if self._enabled_libraries:
            settings.setValue(LIBRARIES_ENABLED_SETTING, json.dumps(sorted(self._enabled_libraries)))
        else:
            settings.remove(LIBRARIES_ENABLED_SETTING)

    def _refresh_project_tree(self) -> None:
        """Перерисовывает дерево проекта вместе с зелёной папкой библиотек."""
        if self.project is None:
            return
        self.project_tree_dock.refresh(self.project, libraries.list_libraries())

    def _refresh_library_completions_and_highlight(self) -> None:
        """Собирает имена функций всех включённых библиотек и отдаёт их
        подсветке (зелёным в файлах проекта) и автонабору редактора.
        `set_library_functions` вызывает `rehighlight()`, а тот у Qt эмитит
        `QPlainTextEdit.textChanged` (форматирование — тоже "изменение
        содержимого" с точки зрения сигнала), хотя сам текст не менялся —
        без `_loading_file` это ложно помечало бы текущий файл "не
        сохранён", например сразу при открытии проекта с включёнными
        библиотеками.

        Если сейчас открыта вкладка САМОЙ библиотеки (а не файла проекта),
        её собственные функции исключаются из зелёного списка: вызов одной
        функции библиотеки другой её же функцией — это не обращение к
        внешней библиотеке, и подсвечивать его как таковое не нужно (даже
        если эта библиотека сама входит в число включённых).

        Локальные имена ТЕКУЩЕГО файла (параметры функций, `local`-переменные,
        переменные циклов `for`) тоже исключаются из зелёного списка (и из
        автонабора) независимо от того, файл это проекта или библиотеки:
        если что-то из этого случайно назвали так же, как функцию
        библиотеки, это локальное имя, а не обращение к библиотеке — иначе
        и само это имя, и все его использования красились бы зелёным, как
        будто это внешний вызов."""
        is_library_file = self.current_file_name is not None and self.current_file_name in self._library_tabs
        functions: dict[str, str] = {}
        for name in sorted(self._enabled_libraries):
            try:
                functions.update(libraries.parse_functions(libraries.read_library(name)))
            except (OSError, ValueError):
                continue
        current_text = self.editor_dock.editor.toPlainText()
        if is_library_file:
            own_functions = libraries.parse_functions(current_text)
            functions = {name: body for name, body in functions.items() if name not in own_functions}
        local_names = libraries.parse_local_names(current_text)
        functions = {name: body for name, body in functions.items() if name not in local_names}
        names = sorted(functions)
        was_loading = self._loading_file
        self._loading_file = True
        try:
            self.editor_dock.highlighter.set_library_functions(names)
        finally:
            self._loading_file = was_loading
        self.editor_dock.editor.set_library_functions(names)
        # `include(...)` реально работает только внутри файлов библиотек
        # (см. Simulator._on_lua_include) — не предлагаем его в автонаборе
        # в обычных файлах проекта, там он всё равно упадёт как nil-глобаль.
        self.editor_dock.editor.set_library_file_context(is_library_file)

    def _mark_project_file_dirty(self) -> None:
        """Помечает текущий файл проекта «не сохранён» — после вставки или
        удаления блока библиотеки (правка не идёт через textChanged, поэтому
        помечаем сами). Обновляет и дерево: вызывается всеми мутациями
        маршрутизации каналов, а бейджи «стрелка + число» в дереве считаются
        из этих настроек при каждом refresh."""
        if self.project is None or self.current_file_name is None:
            return
        if self.current_file_name in self._library_tabs:
            return
        self.project.dirty.add(self.current_file_name)
        self._refresh_project_tree()
        self._update_tab_markers()

    def _on_input_sources_edited(self) -> None:
        """Источники ввода текущего файла изменены пользователем (добавлены,
        удалены, переделаны настройки) — файл снова «не сохранён»."""
        self._mark_project_file_dirty()

    def _on_library_enabled_toggled(self, name: str, enabled: bool) -> None:
        """Кнопка «Включить»/«Выключить» в диалоге «Настройка библиотек» —
        machine-wide переключатель (не привязан к конкретному файлу). Даёт
        автонабор/зелёную подсветку функций библиотеки и, отдельно, делает их
        вызываемыми в симуляции без физической вставки в файл (см.
        `Simulator.load`/`_start_simulation`)."""
        if enabled:
            self._enabled_libraries.add(name)
        else:
            self._enabled_libraries.discard(name)
        self._save_enabled_libraries()
        self._refresh_library_completions_and_highlight()
        self._log_console(t("msg.library_used", name=name) if enabled else t("msg.library_disabled", name=name))

    def _on_library_create_requested(self) -> None:
        name, ok = QInputDialog.getText(self, t("msg.new_library.title"), t("msg.new_library.prompt"))
        if not ok or not name.strip():
            return
        try:
            real = libraries.create_library(name.strip())
        except ValueError as error:
            QMessageBox.warning(self, t("msg.new_library.title"), str(error))
            return
        self._refresh_project_tree()
        self._open_library(real)
        self._log_console(t("msg.library_created", name=real))

    def _on_library_rename_requested(self, old_name: str) -> None:
        name, ok = QInputDialog.getText(
            self, t("msg.rename_library.title"), t("msg.rename_library.prompt"), text=old_name
        )
        if not ok or not name.strip():
            return
        try:
            real = libraries.rename_library(old_name, name.strip())
        except ValueError as error:
            QMessageBox.warning(self, t("msg.rename_library.title"), str(error))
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
        self._refresh_project_tree()
        self._refresh_library_completions_and_highlight()
        self._sync_tabs()
        self._update_window_title()
        self._log_console(t("msg.library_renamed", old=old_name, new=real))

    def _on_library_open_requested(self, name: str) -> None:
        self._open_library(name)

    def _on_library_apply_requested(self, name: str) -> None:
        if self.project is None:
            QMessageBox.information(self, t("msg.library.no_project_title"), t("msg.library.no_project"))
            return
        if self.current_file_name is None or self.current_file_name in self._library_tabs:
            QMessageBox.information(
                self, t("msg.library.no_project_title"), t("msg.library.project_file_only")
            )
            return
        try:
            libraries.read_library(name)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, t("msg.library.no_project_title"), str(error))
            return
        # `collect_functions_with_includes` — не только сама `name`, но и
        # рекурсивно всё, что она подключает через `include(...)`, одним
        # общим словарём, так что функция другой библиотеки, вызванная
        # изнутри `name`, тоже найдётся и вставится вместе с остальным.
        functions = libraries.collect_functions_with_includes(name)
        text = self.editor_dock.editor.toPlainText()
        used = libraries.functions_used(text, functions)
        if not used:
            QMessageBox.information(
                self,
                t("msg.library.no_project_title"),
                t("msg.library.not_used", name=name),
            )
            return
        self._set_editor_text(libraries.apply_library(text, name, functions, used))
        self._mark_project_file_dirty()
        self._log_console(t("msg.library.applied", name=name, functions=", ".join(used)))

    def _on_library_disable_requested(self, name: str) -> None:
        if self.project is None or self.current_file_name is None:
            return
        if self.current_file_name in self._library_tabs:
            return
        text = self.editor_dock.editor.toPlainText()
        if libraries.applied_block(text, name) is None:
            QMessageBox.information(
                self, t("msg.library.no_project_title"), t("msg.library.not_applied", name=name)
            )
            return
        self._set_editor_text(libraries.remove_library(text, name))
        self._mark_project_file_dirty()
        self._log_console(t("msg.library.disabled", name=name))

    # ---- диалог «Настройка библиотек» для конкретного файла (дерево проекта) ----
    def _on_file_library_settings_requested(self, filename: str) -> None:
        """ПКМ по файлу в дереве проекта -> «Настройка библиотек» — в отличие
        от `_on_library_apply_requested`/`_on_library_disable_requested` выше
        (которые всегда работают с активной вкладкой редактора), этот диалог
        нацелен на КОНКРЕТНЫЙ `filename`, даже если он сейчас не открыт или
        открыт не на переднем плане."""
        if self.project is None:
            return
        text = self._text_for_project_file(filename)
        dialog = LibrarySettingsDialog(filename, libraries.list_libraries(), self._enabled_libraries, text, self)
        dialog.libraryEnabledToggled.connect(self._on_library_enabled_toggled)
        dialog.libraryInserted.connect(
            lambda name, new_text, used, f=filename: self._on_library_settings_inserted(f, name, new_text, used)
        )
        dialog.libraryRemoved.connect(
            lambda name, new_text, f=filename: self._on_library_settings_removed(f, name, new_text)
        )
        dialog.exec()

    def _text_for_project_file(self, filename: str) -> str:
        """Актуальный текст файла проекта: живой буфер редактора, если это
        активная вкладка, иначе `Project.files` — тот всегда синхронизирован
        для НЕактивных файлов через `_flush_current_buffer` (см. её докстринг)."""
        if filename == self.current_file_name:
            return self.editor_dock.editor.toPlainText()
        if self.project is not None and filename in self.project.files:
            return self.project.files[filename]
        return ""

    def _write_project_file_text(self, filename: str, text: str) -> None:
        """Обратная операция к `_text_for_project_file` — пишет новый текст
        туда же, откуда он был прочитан, и помечает файл несохранённым."""
        if filename == self.current_file_name:
            self._set_editor_text(text)
        elif self.project is not None:
            self.project.save_file(filename, text)
        self._mark_file_dirty(filename)

    def _mark_file_dirty(self, filename: str) -> None:
        """То же самое, что `_mark_project_file_dirty`, но для произвольного
        файла проекта, а не только активной вкладки — нужно диалогу
        «Настройка библиотек», который может менять файл, не открывая его."""
        if self.project is None:
            return
        if filename not in self.project.dirty:
            self.project.dirty.add(filename)
            self._refresh_project_tree()
        self._update_tab_markers()

    def _on_library_settings_inserted(self, filename: str, name: str, new_text: str, used: list[str]) -> None:
        self._write_project_file_text(filename, new_text)
        self._log_console(t("msg.library.applied", name=name, functions=", ".join(used)))

    def _on_library_settings_removed(self, filename: str, name: str, new_text: str) -> None:
        self._write_project_file_text(filename, new_text)
        self._log_console(t("msg.library.disabled", name=name))

    def _on_library_delete_requested(self, name: str) -> None:
        answer = QMessageBox.question(self, t("msg.delete_library.title"), t("msg.delete_library.question", name=name))
        if answer != QMessageBox.StandardButton.Yes:
            return
        if name in self._open_tabs:
            self._close_editor_tab(name, prompt=False)
        libraries.delete_library(name)
        self._enabled_libraries.discard(name)
        self._save_enabled_libraries()
        self._refresh_project_tree()
        self._refresh_library_completions_and_highlight()
        self._log_console(t("msg.library_deleted", name=name))

    def _on_output_broadcast_targets_changed(self, targets: object) -> None:
        if self.project is None or self.current_file_name is None:
            return
        cfg = self.project.get_broadcast(self.current_file_name)
        # Дропдаун транслирует каждый клик по чекбоксу немедленно (без
        # OK/Cancel) — если пользователь потыкал файлы туда-сюда и вернулся к
        # уже сохранённому набору, это не должно помечать файл "не сохранён".
        if _targets_equal(cfg.targets, targets):
            return
        cfg.targets = targets
        self._refresh_routing_ui()
        self._mark_project_file_dirty()

    def _open_output_digital_dialog(self) -> None:
        if self.project is None or self.current_file_name is None:
            return
        cfg = self.project.get_broadcast(self.current_file_name)
        dialog = ChannelPickerDialog(self, t("dialog.output_digital.title"), selected=cfg.numbers)
        if dialog.exec():
            selected = dialog.selected_channels()
            # Диалог модальный — сравниваем финальный набор каналов с тем,
            # что было ДО открытия: включил/выключил и вернул как было —
            # не изменение, файл не должен становиться "не сохранён".
            if _channels_equal(selected, cfg.numbers):
                return
            cfg.numbers = selected
            self._refresh_routing_ui()
            self._mark_project_file_dirty()

    def _open_output_logic_dialog(self) -> None:
        if self.project is None or self.current_file_name is None:
            return
        cfg = self.project.get_broadcast(self.current_file_name)
        dialog = ChannelPickerDialog(self, t("dialog.output_logic.title"), selected=cfg.bools)
        if dialog.exec():
            selected = dialog.selected_channels()
            if _channels_equal(selected, cfg.bools):
                return
            cfg.bools = selected
            self._refresh_routing_ui()
            self._mark_project_file_dirty()

    def _on_input_receive_sources_changed(self, sources: object) -> None:
        if self.project is None or self.current_file_name is None:
            return
        cfg = self.project.get_receive(self.current_file_name)
        new_sources = list(sources) if isinstance(sources, list) else []
        if set(new_sources) == set(cfg.sources):
            return
        cfg.sources = new_sources
        self._refresh_routing_ui()
        self._mark_project_file_dirty()

    def _open_input_digital_dialog(self) -> None:
        if self.project is None or self.current_file_name is None:
            return
        cfg = self.project.get_receive(self.current_file_name)
        dialog = ReceiveChannelPickerDialog(
            self, t("dialog.input_digital.title"), sources=cfg.sources, channels_by_source=cfg.numbers
        )
        if dialog.exec():
            channels = dialog.channels_by_source()
            if _channels_by_source_equal(channels, cfg.numbers):
                return
            cfg.numbers = channels
            self._refresh_routing_ui()
            self._mark_project_file_dirty()

    def _open_input_logic_dialog(self) -> None:
        if self.project is None or self.current_file_name is None:
            return
        cfg = self.project.get_receive(self.current_file_name)
        dialog = ReceiveChannelPickerDialog(
            self, t("dialog.input_logic.title"), sources=cfg.sources, channels_by_source=cfg.bools
        )
        if dialog.exec():
            channels = dialog.channels_by_source()
            if _channels_by_source_equal(channels, cfg.bools):
                return
            cfg.bools = channels
            self._refresh_routing_ui()
            self._mark_project_file_dirty()

    # ---- тиковая задержка трансляции/приёма (эмуляция задержки между
    # блоками/МК в игре, см. Simulator.delayed_number/delayed_bool) ----
    def _on_output_numbers_delay_changed(self, value: int) -> None:
        if self.project is None or self.current_file_name is None:
            return
        cfg = self.project.get_broadcast(self.current_file_name)
        if cfg.numbers_delay == value:
            return
        cfg.numbers_delay = value
        self._refresh_routing_ui()
        self._mark_project_file_dirty()

    def _on_output_bools_delay_changed(self, value: int) -> None:
        if self.project is None or self.current_file_name is None:
            return
        cfg = self.project.get_broadcast(self.current_file_name)
        if cfg.bools_delay == value:
            return
        cfg.bools_delay = value
        self._refresh_routing_ui()
        self._mark_project_file_dirty()

    def _on_input_numbers_delay_changed(self, value: int) -> None:
        if self.project is None or self.current_file_name is None:
            return
        cfg = self.project.get_receive(self.current_file_name)
        if cfg.numbers_delay == value:
            return
        cfg.numbers_delay = value
        self._refresh_routing_ui()
        self._mark_project_file_dirty()

    def _on_input_bools_delay_changed(self, value: int) -> None:
        if self.project is None or self.current_file_name is None:
            return
        cfg = self.project.get_receive(self.current_file_name)
        if cfg.bools_delay == value:
            return
        cfg.bools_delay = value
        self._refresh_routing_ui()
        self._mark_project_file_dirty()

    def _setup_docks(self) -> None:
        project_tree_dock = ProjectTreeDock(self)
        self.project_tree_dock = project_tree_dock
        project_tree_dock.fileActivated.connect(self._open_file)
        project_tree_dock.luaAddRequested.connect(self._add_file_to_project)
        project_tree_dock.folderAddRequested.connect(self._add_folder_to_project)
        project_tree_dock.fileLibrarySettingsRequested.connect(self._on_file_library_settings_requested)
        project_tree_dock.fileRenameRequested.connect(self._rename_file_in_project)
        project_tree_dock.fileRemoveRequested.connect(self._remove_file_from_project)
        project_tree_dock.folderRenameRequested.connect(self._rename_folder_in_project)
        project_tree_dock.folderRemoveRequested.connect(self._remove_folder_from_project)

        project_tree_dock.libraryOpenRequested.connect(self._on_library_open_requested)
        project_tree_dock.libraryCreateRequested.connect(self._on_library_create_requested)
        project_tree_dock.libraryApplyRequested.connect(self._on_library_apply_requested)
        project_tree_dock.libraryDisableRequested.connect(self._on_library_disable_requested)
        project_tree_dock.libraryRenameRequested.connect(self._on_library_rename_requested)
        project_tree_dock.libraryDeleteRequested.connect(self._on_library_delete_requested)
        project_tree_dock.fileMoveRequested.connect(self._move_project_file_to_folder)
        project_tree_dock.fileToLibraryRequested.connect(self._move_project_file_to_libraries)
        project_tree_dock.libraryToProjectRequested.connect(self._move_library_to_project_folder)
        project_tree_dock.openInExplorerRequested.connect(self._on_open_in_explorer_requested)
        project_tree_dock.copyPathRequested.connect(self._on_copy_path_requested)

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
        output_dock.numbersDelayChanged.connect(self._on_output_numbers_delay_changed)
        output_dock.boolsDelayChanged.connect(self._on_output_bools_delay_changed)
        output_dock.namesEdited.connect(self._mark_project_file_dirty)

        input_dock = InputDock(self)
        self.input_dock = input_dock
        input_dock.receiveSourcesChanged.connect(self._on_input_receive_sources_changed)
        input_dock.digitalChannelsButtonClicked.connect(self._open_input_digital_dialog)
        input_dock.logicChannelsButtonClicked.connect(self._open_input_logic_dialog)
        input_dock.numbersDelayChanged.connect(self._on_input_numbers_delay_changed)
        input_dock.boolsDelayChanged.connect(self._on_input_bools_delay_changed)
        input_dock.sourcesEdited.connect(self._on_input_sources_edited)

        monitor_panel_dock = MonitorPanelDock(self)
        self.monitor_panel_dock = monitor_panel_dock
        monitor_panel_dock.addMonitorRequested.connect(self._on_add_monitor_requested)
        monitor_panel_dock.monitorSettingsRequested.connect(self._on_monitor_settings_requested)
        monitor_panel_dock.monitorDeleteRequested.connect(self._on_monitor_delete_requested)
        monitor_panel_dock.customSizesChanged.connect(self._refresh_monitor_resolution_selectors)

        color_picker_dock = ColorPickerDock(self)
        self.color_picker_dock = color_picker_dock
        color_picker_dock.customPaletteChanged.connect(self._on_custom_palette_changed)

        connections_dock = ConnectionsDock(self)
        self.connections_dock = connections_dock

        self._arrange_docks_standard()
        # Снимок "эталонной" раскладки сразу после первой (гарантированно
        # чистой) сборки — см. _restore_standard_layout: восстанавливать по
        # этому снимку через restoreState() надёжнее, чем пере-собирать
        # дерево сплиттеров вручную поверх уже подвинутых пользователем доков.
        self._default_dock_state = self.saveState()

        self._register_dock(project_tree_dock)
        self._register_dock(editor_dock)
        self._register_dock(console_dock)
        self._register_dock(output_dock)
        self._register_dock(input_dock)
        self._register_dock(monitor_panel_dock)
        self._register_dock(color_picker_dock)
        self._register_dock(connections_dock)
        self._sync_monitors_from_project(None)

    def _restore_standard_layout(self) -> None:
        """Обработчик "Вид → Восстановить стандартное расположение".

        Пере-собирать дерево сплиттеров вручную (см. _arrange_docks_standard)
        поверх доков, которые пользователь уже успел подвигать — перетащить,
        открепить во всплывающее окно или скрыть — оказалось ненадёжно: часть
        доков после такой пересборки схлопывалась в пустую/прозрачную
        область вместо содержимого. restoreState() — штатный механизм Qt
        именно для "вернуть раскладку к снимку вне зависимости от того, что
        с ней успели сделать" — используем снимок, снятый сразу после первой
        (гарантированно чистой) сборки в _setup_docks, вместо пересборки с нуля.
        """
        if self._default_dock_state is None:
            # Снимка ещё нет (не должно происходить в норме — _setup_docks
            # снимает его сразу после первичной сборки) — собираем как обычно.
            self._arrange_docks_standard()
            self._sync_monitors_from_project(self.project)
            return

        # Снимаем "плавающесть" до restoreState — как и раньше, всплывающее
        # окно дока иногда не подхватывает восстановленную позицию, если само
        # ещё остаётся отдельным top-level окном в момент вызова.
        for dock in self._docks:
            dock.setFloating(False)
        QApplication.processEvents()

        self.restoreState(self._default_dock_state)

        # restoreState() не всегда возвращает видимость докам, которые были
        # явно закрыты крестиком — досовываем.
        for dock in self._docks:
            dock.setVisible(True)
        self._sync_monitors_from_project(self.project)

    def _arrange_docks_standard(self) -> None:
        """Расставляет доки по стандартной раскладке с нуля: дерево проекта |
        редактор | вывод-ввод-связи (вкладки) сверху, консоль — под деревом и
        редактором, монитор-цвета (вкладки) — под выводом. Вызывается один
        раз при первом запуске (доки только что созданы, никто их ещё не
        трогал). Для кнопки "Вид → Восстановить стандартное расположение"
        см. _restore_standard_layout — пересборка с нуля поверх уже
        подвинутых пользователем доков ненадёжна."""
        project_tree_dock = self.project_tree_dock
        editor_dock = self.editor_dock
        console_dock = self.console_dock
        output_dock = self.output_dock
        input_dock = self.input_dock
        monitor_panel_dock = self.monitor_panel_dock
        color_picker_dock = self.color_picker_dock
        connections_dock = self.connections_dock

        docks = (
            project_tree_dock,
            editor_dock,
            console_dock,
            output_dock,
            input_dock,
            monitor_panel_dock,
            color_picker_dock,
            connections_dock,
        )

        # Снимаем флаг плавающего окна, пока док ещё привязан к прежнему месту —
        # setFloating(False) на уже отсоединённом доке (после removeDockWidget)
        # не всегда возвращает его в основную раскладку.
        #
        # Важно: setFloating(False) на доке, который реально был всплывающим
        # окном, — это репарентинг между отдельными top-level окнами. Qt не
        # всегда завершает его синхронно в момент вызова; если сразу за этим,
        # без прогона очереди событий, вызвать removeDockWidget/addDockWidget/
        # splitDockWidget для ДРУГИХ доков, они строятся поверх ещё не до
        # конца устоявшегося дерева раскладки — и вся раскладка (кроме,
        # возможно, докa, которого перестановка не коснулась) разваливается в
        # пустые/прозрачные области. Поэтому явно прогоняем очередь событий
        # после каждого этапа смены состояния, прежде чем переходить к
        # следующему — это то, что отличает "просто открыли IDE" (доки ещё
        # никто не двигал, вызовы ниже — no-op, раскладка строится с нуля
        # без проблем) от "восстановить после перетаскивания/открепления/
        # скрытия" (именно тут раньше и ломалось).
        for dock in docks:
            dock.setFloating(False)
        QApplication.processEvents()

        # Полностью выводим доки из текущего дерева сплиттеров: если этого не
        # сделать, resizeDocks ниже учитывает прежние (перетащенные пользователем)
        # пропорции и раскладка получается перекошенной, хотя формально доки
        # стоят в нужных областях.
        for dock in docks:
            self.removeDockWidget(dock)
        QApplication.processEvents()

        for dock in docks:
            dock.setVisible(True)
        QApplication.processEvents()

        # Порядок встраивания важен: сначала создаём вертикальный ряд
        # (дерево над консолью), затем расширяем верхний ряд по горизонтали
        # (дерево + редактор + вывод) — тогда консоль растягивается под
        # деревом И редактором, а не только под одной колонкой. Только после
        # этого добавляем монитор справа от консоли в нижнем ряду.
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, project_tree_dock)
        self.splitDockWidget(project_tree_dock, console_dock, Qt.Orientation.Vertical)
        self.splitDockWidget(project_tree_dock, editor_dock, Qt.Orientation.Horizontal)
        self.splitDockWidget(editor_dock, input_dock, Qt.Orientation.Horizontal)
        self.splitDockWidget(console_dock, monitor_panel_dock, Qt.Orientation.Horizontal)

        # Верхний ряд: вывод-ввод-связи во вкладках (связи — тоже про сеть
        # каналов между файлами, логично рядом с вводом/выводом), нижний
        # ряд: монитор-цвета во вкладках (подбор цвета — про экран, как и
        # монитор), левая панель: дерево проекта (библиотеки — зелёная папка
        # внутри него).
        self.tabifyDockWidget(input_dock, output_dock)
        self.tabifyDockWidget(input_dock, connections_dock)
        self.tabifyDockWidget(monitor_panel_dock, color_picker_dock)
        input_dock.raise_()
        monitor_panel_dock.raise_()
        project_tree_dock.raise_()

        self.resizeDocks([project_tree_dock, editor_dock, input_dock], [1, 3, 3], Qt.Orientation.Horizontal)
        self.resizeDocks([editor_dock, console_dock], [1, 1], Qt.Orientation.Vertical)
        self.resizeDocks([console_dock, monitor_panel_dock], [4, 3], Qt.Orientation.Horizontal)

    def _register_dock(self, dock) -> None:
        """Добавляет док в список и кнопку переключения его видимости в меню "Вид"."""
        self._docks.append(dock)
        self.view_menu.addAction(dock.toggleViewAction())
