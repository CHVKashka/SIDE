from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QMenu, QTreeWidget, QTreeWidgetItem, QHeaderView

from src.i18n import t
from src.ui.app_icons import app_icon, tinted_icon
from src.ui.widgets.base_dock_widget import BaseDockWidget

# Роль, в которой узел дерева хранит путь ПАПКИ (для узлов-папок); файлы
# хранят своё имя в UserRole (как и раньше) — папка в UserRole хранит None,
# поэтому двойной клик по ней не эмитит fileActivated.
_FOLDER_ROLE = Qt.ItemDataRole.UserRole + 1

# Иконки дерева: файлы — «описание» (#dd40ff), папки и корень проекта —
# «папка» (#44a6eb), бейджи каналов — стрелки (цвет темы по умолчанию).
FILE_ICON = lambda: tinted_icon("description", "#dd40ff")
FOLDER_ICON = lambda: tinted_icon("folder", "#44a6eb")
SEND_ICON = lambda: tinted_icon("arrow_upward", "#c8cdd6")
RECEIVE_ICON = lambda: tinted_icon("arrow_downward", "#c8cdd6")


def send_channel_count(project, filename: str) -> int:
    """Сколько каналов файл ИСПОЛЬЗУЕТ ДЛЯ ОТПРАВКИ другим файлам
    (сумма числовых и логических каналов его настройки трансляции)."""
    config = project.broadcast.get(filename)
    if config is None:
        return 0
    return len(config.numbers) + len(config.bools)


def receive_channel_count(project, filename: str) -> int:
    """Сколько каналов файл ПРИНИМАЕТ от других файлов (сумма настроенных
    каналов приёма по всем источникам)."""
    config = project.receive.get(filename)
    if config is None:
        return 0
    return sum(len(channels) for channels in config.numbers.values()) + \
        sum(len(channels) for channels in config.bools.values())


class ProjectTreeDock(BaseDockWidget):
    """Док-окно «Проект»: корневой узел с именем проекта, внутри — файлы
    (с иконкой) и папки любой глубины, включая пустые (они есть только на
    диске — см. `Project.list_folder_paths`).

    В колонках справа у файлов показано, сколько каналов занято под обмен
    данными между файлами: стрелка вниз + число (приём, настройки «Принять»
    в доке ввода) и стрелка вверх + число (отправка, «Трансляция» в доке
    вывода). Пустые значения не рисуются.

    Двойной клик по файлу эмитит `fileActivated` — `MainWindow` открывает
    его в редакторе. Контекстное меню (ПКМ): «Добавить» (подменю — Lua файл
    или Папка, в кликнутую папку / рядом с файлом / в корень), «Настройка
    библиотек», «Переименовать» и «Удалить» — для файлов и папок. Меню
    эмитит сигналы — фактическое изменение проекта и его сохранение на диск
    делает `MainWindow`.

    Развёрнутость папок переживает `refresh()` (переименование/удаление
    файлов пересобирает дерево) и сбрасывается только на новом проекте
    (`show_project`).
    """

    DEFAULT_AREA = Qt.DockWidgetArea.LeftDockWidgetArea

    fileActivated = pyqtSignal(str)
    luaAddRequested = pyqtSignal(str)        # путь папки, куда добавить
    folderAddRequested = pyqtSignal(str)
    fileLibrarySettingsRequested = pyqtSignal(str)
    fileRenameRequested = pyqtSignal(str)
    fileRemoveRequested = pyqtSignal(str)
    folderRenameRequested = pyqtSignal(str)
    folderRemoveRequested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(t("dock.project_tree.title"), parent)

    def _setup_ui(self) -> None:
        self._expanded_folders: set[str] = set()
        self._folder_keys: set[str] = set()

        self.tree = QTreeWidget(self.content)
        self.tree.setObjectName("ProjectTreeDock_tree")
        self.tree.setColumnCount(3)
        self.tree.setHeaderHidden(True)
        # Колонка имени тянется; бейджи каналов — узкие колонки у правого края.
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree.itemExpanded.connect(self._on_folder_expanded)
        self.tree.itemCollapsed.connect(self._on_folder_collapsed)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        self.content_layout.addWidget(self.tree)

    def show_project(self, project) -> None:
        self._expanded_folders.clear()
        self.refresh(project)
        self.tree.expandAll()
        # expandAll() разворачивает программно и не эмитит itemExpanded —
        # фиксируем состояние руками, чтобы первый refresh() не свернул всё.
        self._expanded_folders |= set(self._folder_keys)

    def show_no_project(self) -> None:
        self.tree.clear()
        self._expanded_folders.clear()
        self._folder_keys.clear()

    def refresh(self, project) -> None:
        previous_folders = self._folder_keys
        self.tree.clear()
        self._folder_keys = set()
        folder_nodes: dict[str, QTreeWidgetItem] = {}

        root = QTreeWidgetItem([project.name])
        root.setIcon(0, FOLDER_ICON())
        root.setData(0, Qt.ItemDataRole.UserRole, None)
        root.setData(0, _FOLDER_ROLE, "")
        self.tree.addTopLevelItem(root)

        folder_paths = set(project.list_folder_paths()) | {
            "/".join(filename.split("/")[:-1])
            for filename in project.list_file_names()
            if "/" in filename
        }

        def folder_node(key: str) -> QTreeWidgetItem:
            """Узел папки с созданием недостающих родителей («a/b» без «a»)."""
            if key in folder_nodes:
                return folder_nodes[key]
            parts = key.split("/")
            parent = root if len(parts) == 1 else folder_node("/".join(parts[:-1]))
            node = QTreeWidgetItem([parts[-1]])
            node.setIcon(0, FOLDER_ICON())
            node.setData(0, Qt.ItemDataRole.UserRole, None)
            node.setData(0, _FOLDER_ROLE, key)
            parent.addChild(node)
            # Состояние переживает refresh; новая папка (добавлена файлом или
            # с диска) показывается развёрнутой, чтобы её сразу было видно.
            node.setExpanded(key in self._expanded_folders or key not in previous_folders)
            self._folder_keys.add(key)
            folder_nodes[key] = node
            return node

        # Внутри каждой папки порядок: сначала файлы, затем подпапки
        # (корень проекта -> основные файлы -> сторонние папки).
        all_folders = sorted(folder_paths)
        files_by_folder: dict[str, list[str]] = {}
        for filename in sorted(project.list_file_names()):
            parent_key = "/".join(filename.split("/")[:-1])
            files_by_folder.setdefault(parent_key, []).append(filename)
        subfolders_by_folder: dict[str, list[str]] = {}
        for key in all_folders:
            parent_key = "/".join(key.split("/")[:-1])
            subfolders_by_folder.setdefault(parent_key, []).append(key)

        def build(parent_item, folder_key: str) -> None:
            for filename in files_by_folder.get(folder_key, []):
                label = f"{filename.rsplit('/', 1)[-1]} •" if filename in project.dirty \
                    else filename.rsplit("/", 1)[-1]
                item = QTreeWidgetItem([label])
                item.setIcon(0, FILE_ICON())
                item.setData(0, Qt.ItemDataRole.UserRole, filename)
                parent_item.addChild(item)
                self._fill_channel_badges(item, project, filename)
            for key in subfolders_by_folder.get(folder_key, []):
                # folder_node сам прикрепляет узел к родителю (в т.ч. рекурсивно
                # создавая недостающих родителей)
                build(folder_node(key), key)

        build(root, "")

    def _fill_channel_badges(self, item: QTreeWidgetItem, project, filename: str) -> None:
        """Колонки 1/2: стрелка вниз + число (приём) и стрелка вверх + число
        (отправка), выравнивание по правому краю. Ноль/нет настройки — пусто."""
        receive = receive_channel_count(project, filename)
        send = send_channel_count(project, filename)
        if receive:
            item.setIcon(1, RECEIVE_ICON())
            item.setText(1, str(receive))
            item.setToolTip(1, t("project_tree.receive_tooltip", count=receive))
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if send:
            item.setIcon(2, SEND_ICON())
            item.setText(2, str(send))
            item.setToolTip(2, t("project_tree.send_tooltip", count=send))
            item.setTextAlignment(2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def _on_folder_expanded(self, item: QTreeWidgetItem) -> None:
        self._expanded_folders.add(item.data(0, _FOLDER_ROLE))

    def _on_folder_collapsed(self, item: QTreeWidgetItem) -> None:
        self._expanded_folders.discard(item.data(0, _FOLDER_ROLE))

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        filename = item.data(0, Qt.ItemDataRole.UserRole)
        if filename:
            self.fileActivated.emit(filename)

    def _on_context_menu(self, position) -> None:
        item = self.tree.itemAt(position)
        filename = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        folder = item.data(0, _FOLDER_ROLE) if item else None
        if item is not None:
            self.tree.setCurrentItem(item)

        # «Добавить» попадает в кликнутую папку; на файле — в папку этого
        # файла (новый файл обычно создают рядом с текущим); на корне и
        # пустом месте — в корень проекта.
        if folder is not None:
            add_target = str(folder)
        elif filename and "/" in filename:
            add_target = filename.rsplit("/", 1)[0]
        else:
            add_target = ""

        menu = QMenu(self.tree)
        add_menu = menu.addMenu(app_icon("add"), t("project_tree.add_file"))
        add_menu.addAction(t("project_tree.add_lua")).triggered.connect(
            lambda: self.luaAddRequested.emit(add_target))
        add_menu.addAction(t("project_tree.add_folder")).triggered.connect(
            lambda: self.folderAddRequested.emit(add_target))

        if filename:
            if filename.lower().endswith(".lua"):
                menu.addAction(t("project_tree.library_settings")).triggered.connect(
                    lambda: self.fileLibrarySettingsRequested.emit(filename))
            menu.addAction(t("project_tree.rename")).triggered.connect(
                lambda: self.fileRenameRequested.emit(filename))
            delete_action = menu.addAction(app_icon("delete"), t("project_tree.delete"))
            delete_action.triggered.connect(lambda: self.fileRemoveRequested.emit(filename))
        elif folder is not None:
            menu.addAction(t("project_tree.rename")).triggered.connect(
                lambda: self.folderRenameRequested.emit(folder))
            delete_action = menu.addAction(app_icon("delete"), t("project_tree.delete"))
            delete_action.triggered.connect(lambda: self.folderRemoveRequested.emit(folder))
        menu.exec(self.tree.viewport().mapToGlobal(position))

    @staticmethod
    def _context_add_target(item) -> str:
        """Папка для «Добавить» из контекстного меню: кликнутая папка,
        папка кликнутого файла (новый файл обычно создают рядом с текущим)
        или корень проекта."""
        if item is None:
            return ""
        folder = item.data(0, _FOLDER_ROLE)
        if folder is not None:
            return str(folder)
        filename = item.data(0, Qt.ItemDataRole.UserRole)
        if filename and "/" in filename:
            return filename.rsplit("/", 1)[0]
        return ""
