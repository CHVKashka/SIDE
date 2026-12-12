from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QLabel, QMenu, QTreeWidget, QTreeWidgetItem

from src.i18n import t
from src.ui.app_icons import app_icon
from src.ui.widgets.base_dock_widget import BaseDockWidget

# Роль, в которой узел дерева хранит путь ПАПКИ (для узлов-папок); файлы
# хранят своё имя в UserRole (как и раньше) — папка в UserRole хранит None,
# поэтому двойной клик по ней не эмитит fileActivated.
_FOLDER_ROLE = Qt.ItemDataRole.UserRole + 1


class ProjectTreeDock(BaseDockWidget):
    """Док-окно дерева проекта — файлы `.lua` открытого проекта в виде дерева
    с подпапками (имена файлов в проекте — относительные пути с `/`, см.
    `Project.open`/`list_file_names`).

    Двойной клик по файлу эмитит `fileActivated` — `MainWindow` открывает
    его в редакторе. Все действия вынесены в контекстное меню (ПКМ):
    «Добавить файл» — новая запись в проект (в кликнутую папку или рядом с
    кликнутым файлом; без клика — в корень), «Настройка библиотек»/
    «Переименовать»/«Удалить» — операции над файлом под курсором. Меню
    эмитит `fileAddRequested` (с путём папки)/`fileLibrarySettingsRequested`/
    `fileRenameRequested`/`fileRemoveRequested` — фактическое изменение
    проекта и его сохранение на диск делает `MainWindow`.

    Развёрнутость папок переживает `refresh()` (переименование/удаление
    файлов пересобирает дерево) и сбрасывается только на новом проекте
    (`show_project`).
    """

    DEFAULT_AREA = Qt.DockWidgetArea.LeftDockWidgetArea

    fileActivated = pyqtSignal(str)
    fileAddRequested = pyqtSignal(str)
    fileLibrarySettingsRequested = pyqtSignal(str)
    fileRenameRequested = pyqtSignal(str)
    fileRemoveRequested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(t("dock.project_tree.title"), parent)

    def _setup_ui(self) -> None:
        self._expanded_folders: set[str] = set()
        self._folder_keys: set[str] = set()

        self.project_label = QLabel(t("project_tree.no_project"), self.content)
        self.content_layout.addWidget(self.project_label)

        self.tree = QTreeWidget(self.content)
        self.tree.setObjectName("ProjectTreeDock_tree")
        self.tree.setHeaderHidden(True)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree.itemExpanded.connect(self._on_folder_expanded)
        self.tree.itemCollapsed.connect(self._on_folder_collapsed)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        self.content_layout.addWidget(self.tree)

    def show_project(self, project) -> None:
        self.project_label.setText(t("project_tree.project", name=project.name))
        self._expanded_folders.clear()
        self.refresh(project)
        self.tree.expandAll()
        # expandAll() разворачивает программно и не эмитит itemExpanded —
        # фиксируем состояние руками, чтобы первый refresh() не свернул всё.
        self._expanded_folders |= set(self._folder_keys)

    def show_no_project(self) -> None:
        self.project_label.setText(t("project_tree.no_project"))
        self.tree.clear()
        self._expanded_folders.clear()
        self._folder_keys.clear()

    def refresh(self, project) -> None:
        previous_folders = self._folder_keys
        self.tree.clear()
        self._folder_keys = set()
        folder_nodes: dict[str, QTreeWidgetItem] = {}

        for filename in project.list_file_names():
            parts = filename.split("/")
            parent: QTreeWidgetItem | None = None
            for depth, part in enumerate(parts[:-1], start=1):
                key = "/".join(parts[:depth])
                node = folder_nodes.get(key)
                if node is None:
                    node = QTreeWidgetItem([part])
                    node.setData(0, Qt.ItemDataRole.UserRole, None)
                    node.setData(0, _FOLDER_ROLE, key)
                    if parent is None:
                        self.tree.addTopLevelItem(node)
                    else:
                        parent.addChild(node)
                    # Состояние переживает refresh; папка, которой раньше не
                    # было (новая — создана добавлением файла), показывается
                    # развёрнутой, чтобы её сразу было видно.
                    node.setExpanded(key in self._expanded_folders or key not in previous_folders)
                    self._folder_keys.add(key)
                    folder_nodes[key] = node
                parent = node
            label = f"{parts[-1]} •" if filename in project.dirty else parts[-1]
            item = QTreeWidgetItem([label])
            item.setData(0, Qt.ItemDataRole.UserRole, filename)
            if parent is None:
                self.tree.addTopLevelItem(item)
            else:
                parent.addChild(item)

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
        if item is not None:
            self.tree.setCurrentItem(item)

        menu = QMenu(self.tree)
        add_action = menu.addAction(app_icon("add"), t("project_tree.add_file"))
        add_action.triggered.connect(lambda: self.fileAddRequested.emit(self._context_add_target(item)))
        if filename:
            menu.addSeparator()
            library_settings_action = menu.addAction(t("project_tree.library_settings"))
            library_settings_action.triggered.connect(lambda: self.fileLibrarySettingsRequested.emit(filename))
            rename_action = menu.addAction(t("project_tree.rename"))
            rename_action.triggered.connect(lambda: self.fileRenameRequested.emit(filename))
            delete_action = menu.addAction(app_icon("delete"), t("project_tree.delete"))
            delete_action.triggered.connect(lambda: self.fileRemoveRequested.emit(filename))
        menu.exec(self.tree.viewport().mapToGlobal(position))

    @staticmethod
    def _context_add_target(item) -> str:
        """Папка для «Добавить файл» из контекстного меню: кликнутая папка,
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
