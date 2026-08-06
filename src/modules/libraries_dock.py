from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QMenu, QTreeWidget, QTreeWidgetItem

from src.i18n import t
from src.ui.app_icons import app_icon
from src.ui.base_dock_widget import BaseDockWidget


class LibrariesDock(BaseDockWidget):
    """Док-окно «Библиотеки» — список личных наборов Lua-функций.

    Каждая библиотека — строка с названием и галочкой «Использовать» (даёт
    автонабор и зелёную подсветку функций в файлах проекта). Все действия
    вынесены в контекстное меню строки (ПКМ): «Создать» — новая библиотека,
    «Открыть» — открыть файл библиотеки в редакторе, «Применить» — вставить
    использованные функции библиотеки в текущий файл, «Отключить» — убрать
    вставленный блок, «Переименовать» — переименовать библиотеку,
    «Удалить» — удалить файл библиотеки. Док «тупой»: только эмитит сигналы,
    вся логика остаётся в `MainWindow`.
    """

    DEFAULT_AREA = Qt.DockWidgetArea.LeftDockWidgetArea

    libraryUseToggled = pyqtSignal(str, bool)
    libraryCreateRequested = pyqtSignal()
    libraryOpenRequested = pyqtSignal(str)
    libraryApplyRequested = pyqtSignal(str)
    libraryDisableRequested = pyqtSignal(str)
    libraryRenameRequested = pyqtSignal(str)
    libraryDeleteRequested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(t("dock.libraries.title"), parent)
        self._refreshing = False

    def _setup_ui(self) -> None:
        self.list = QTreeWidget(self.content)
        self.list.setObjectName("LibrariesDock_list")
        self.list.setHeaderLabels([t("libraries.header_name"), t("libraries.header_use")])
        self.list.setColumnWidth(0, 150)
        self.list.itemChanged.connect(self._on_item_changed)
        self.list.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._on_context_menu)
        self.content_layout.addWidget(self.list)

    def show_libraries(self, names: list[str], enabled: set[str]) -> None:
        self._refreshing = True
        self.list.clear()
        for name in names:
            item = QTreeWidgetItem([name])
            item.setData(0, Qt.ItemDataRole.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(1, Qt.CheckState.Checked if name in enabled else Qt.CheckState.Unchecked)
            self.list.addTopLevelItem(item)
        self._refreshing = False

    def _selected_library(self) -> str | None:
        items = self.list.selectedItems()
        if not items:
            return None
        return items[0].data(0, Qt.ItemDataRole.UserRole)

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._refreshing or column != 1:
            return
        name = item.data(0, Qt.ItemDataRole.UserRole)
        if name:
            self.libraryUseToggled.emit(name, item.checkState(1) == Qt.CheckState.Checked)

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        name = item.data(0, Qt.ItemDataRole.UserRole)
        if name:
            self.libraryOpenRequested.emit(name)

    def _on_context_menu(self, position) -> None:
        item = self.list.itemAt(position)
        name = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if name:
            self.list.setCurrentItem(item)

        menu = QMenu(self.list)
        create_action = menu.addAction(app_icon("add"), t("libraries.create"))
        create_action.triggered.connect(self.libraryCreateRequested.emit)
        if name:
            menu.addSeparator()
            open_action = menu.addAction(t("libraries.open"))
            open_action.triggered.connect(lambda: self.libraryOpenRequested.emit(name))
            apply_action = menu.addAction(t("libraries.apply"))
            apply_action.triggered.connect(lambda: self.libraryApplyRequested.emit(name))
            disable_action = menu.addAction(t("libraries.disable"))
            disable_action.triggered.connect(lambda: self.libraryDisableRequested.emit(name))
            rename_action = menu.addAction(t("libraries.rename"))
            rename_action.triggered.connect(lambda: self.libraryRenameRequested.emit(name))
            delete_action = menu.addAction(app_icon("delete"), t("libraries.delete"))
            delete_action.triggered.connect(lambda: self.libraryDeleteRequested.emit(name))
        menu.exec(self.list.viewport().mapToGlobal(position))
