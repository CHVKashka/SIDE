from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QLabel, QMenu, QTreeWidget, QTreeWidgetItem

from src.i18n import t
from src.ui.app_icons import app_icon
from src.ui.widgets.base_dock_widget import BaseDockWidget


class ProjectTreeDock(BaseDockWidget):
    """Док-окно дерева проекта — список `.lua`-файлов открытого проекта.

    Двойной клик по файлу эмитит `fileActivated` — `MainWindow` открывает
    его в редакторе. Все действия вынесены в контекстное меню (ПКМ):
    «Добавить файл» — новая запись в проект, «Настройка библиотек»/
    «Переименовать»/«Удалить» — операции над файлом под курсором. Меню
    эмитит `fileAddRequested`/`fileLibrarySettingsRequested`/
    `fileRenameRequested`/`fileRemoveRequested` — фактическое изменение
    проекта и его сохранение на диск делает `MainWindow`.
    """

    DEFAULT_AREA = Qt.DockWidgetArea.LeftDockWidgetArea

    fileActivated = pyqtSignal(str)
    fileAddRequested = pyqtSignal()
    fileLibrarySettingsRequested = pyqtSignal(str)
    fileRenameRequested = pyqtSignal(str)
    fileRemoveRequested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(t("dock.project_tree.title"), parent)

    def _setup_ui(self) -> None:
        self.project_label = QLabel(t("project_tree.no_project"), self.content)
        self.content_layout.addWidget(self.project_label)

        self.tree = QTreeWidget(self.content)
        self.tree.setObjectName("ProjectTreeDock_tree")
        self.tree.setHeaderHidden(True)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        self.content_layout.addWidget(self.tree)

    def show_project(self, project) -> None:
        self.project_label.setText(t("project_tree.project", name=project.name))
        self.refresh(project)

    def show_no_project(self) -> None:
        self.project_label.setText(t("project_tree.no_project"))
        self.tree.clear()

    def refresh(self, project) -> None:
        self.tree.clear()
        for filename in project.list_file_names():
            label = f"{filename} •" if filename in project.dirty else filename
            item = QTreeWidgetItem([label])
            item.setData(0, Qt.ItemDataRole.UserRole, filename)
            self.tree.addTopLevelItem(item)

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        filename = item.data(0, Qt.ItemDataRole.UserRole)
        if filename:
            self.fileActivated.emit(filename)

    def _on_context_menu(self, position) -> None:
        item = self.tree.itemAt(position)
        filename = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if filename:
            self.tree.setCurrentItem(item)

        menu = QMenu(self.tree)
        add_action = menu.addAction(app_icon("add"), t("project_tree.add_file"))
        add_action.triggered.connect(self.fileAddRequested.emit)
        if filename:
            menu.addSeparator()
            library_settings_action = menu.addAction(t("project_tree.library_settings"))
            library_settings_action.triggered.connect(lambda: self.fileLibrarySettingsRequested.emit(filename))
            rename_action = menu.addAction(t("project_tree.rename"))
            rename_action.triggered.connect(lambda: self.fileRenameRequested.emit(filename))
            delete_action = menu.addAction(app_icon("delete"), t("project_tree.delete"))
            delete_action.triggered.connect(lambda: self.fileRemoveRequested.emit(filename))
        menu.exec(self.tree.viewport().mapToGlobal(position))
