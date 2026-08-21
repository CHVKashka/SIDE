from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QMenu, QTreeWidget, QTreeWidgetItem

from src.i18n import t
from src.ui.app_icons import app_icon
from src.ui.widgets.base_dock_widget import BaseDockWidget


class LibrariesDock(BaseDockWidget):
    """Док-окно «Библиотеки» — список личных наборов Lua-функций.

    Каждая библиотека — просто строка с названием. Включение/выключение
    (автонабор + зелёная подсветка в файлах проекта + доступность функций при
    компиляции без физической вставки) и вставка/удаление использованных
    функций в конкретный файл переехали в диалог «Настройка библиотек»
    (правый клик по файлу в дереве проекта, см.
    `src.ui.dialogs.library_settings_dialog.LibrarySettingsDialog`) — там это
    привязано к конкретному файлу, а не к этому списку. Здесь в контекстном
    меню строки (ПКМ) остались только действия над самим файлом библиотеки:
    «Создать» — новая библиотека, «Открыть» — открыть файл библиотеки в
    редакторе, «Вставить»/«Удалить» — то же самое действие, что и в новом
    диалоге, но нацеленное на текущий активный файл редактора (быстрый путь,
    когда нужный файл и так уже открыт), «Переименовать», «Удалить» — удалить
    файл библиотеки. Док «тупой»: только эмитит сигналы, вся логика остаётся
    в `MainWindow`.
    """

    DEFAULT_AREA = Qt.DockWidgetArea.LeftDockWidgetArea

    libraryCreateRequested = pyqtSignal()
    libraryOpenRequested = pyqtSignal(str)
    libraryApplyRequested = pyqtSignal(str)
    libraryDisableRequested = pyqtSignal(str)
    libraryRenameRequested = pyqtSignal(str)
    libraryDeleteRequested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(t("dock.libraries.title"), parent)

    def _setup_ui(self) -> None:
        self.list = QTreeWidget(self.content)
        self.list.setObjectName("LibrariesDock_list")
        self.list.setHeaderLabels([t("libraries.header_name")])
        self.list.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._on_context_menu)
        self.content_layout.addWidget(self.list)

    def show_libraries(self, names: list[str]) -> None:
        self.list.clear()
        for name in names:
            item = QTreeWidgetItem([name])
            item.setData(0, Qt.ItemDataRole.UserRole, name)
            self.list.addTopLevelItem(item)

    def _selected_library(self) -> str | None:
        items = self.list.selectedItems()
        if not items:
            return None
        return items[0].data(0, Qt.ItemDataRole.UserRole)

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
