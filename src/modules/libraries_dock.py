from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
)

from src.ui.base_dock_widget import BaseDockWidget


class LibrariesDock(BaseDockWidget):
    """Док-окно «Библиотеки» — список личных наборов Lua-функций.

    Каждая библиотека — строка с названием и галочкой «Использовать» (даёт
    автонабор и зелёную подсветку функций в файлах проекта). Кнопки работают
    с выбранной библиотекой: «Создать» — новая библиотека, «Открыть» —
    открыть файл библиотеки в редакторе, «Применить» — вставить использованные
    функции библиотеки в текущий файл, «Отключить» — убрать вставленный блок,
    «Удалить» — удалить файл библиотеки. Док «тупой»: только эмитит сигналы,
    вся логика остаётся в `MainWindow`.
    """

    DEFAULT_AREA = Qt.DockWidgetArea.LeftDockWidgetArea

    libraryUseToggled = pyqtSignal(str, bool)
    libraryCreateRequested = pyqtSignal()
    libraryOpenRequested = pyqtSignal(str)
    libraryApplyRequested = pyqtSignal(str)
    libraryDisableRequested = pyqtSignal(str)
    libraryDeleteRequested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__("Библиотеки", parent)
        self._refreshing = False

    def _setup_ui(self) -> None:
        hint = QLabel(
            "Функции библиотеки с галочкой «Использовать» доступны в автонаборе "
            "и подсвечены зелёным. «Применить» вставит использованные функции "
            "в текущий файл.",
            self.content,
        )
        hint.setWordWrap(True)
        self.content_layout.addWidget(hint)

        self.list = QTreeWidget(self.content)
        self.list.setObjectName("LibrariesDock_list")
        self.list.setHeaderLabels(["Библиотека", "Использовать"])
        self.list.setColumnWidth(0, 150)
        self.list.itemChanged.connect(self._on_item_changed)
        self.list.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.list.itemSelectionChanged.connect(self._on_selection_changed)
        self.content_layout.addWidget(self.list)

        first_row = QHBoxLayout()
        self.create_button = QPushButton("Создать", self.content)
        self.create_button.clicked.connect(self.libraryCreateRequested.emit)
        first_row.addWidget(self.create_button)

        self.open_button = QPushButton("Открыть", self.content)
        self.open_button.clicked.connect(self._on_open_clicked)
        first_row.addWidget(self.open_button)

        self.delete_button = QPushButton("Удалить", self.content)
        self.delete_button.clicked.connect(self._on_delete_clicked)
        first_row.addWidget(self.delete_button)
        self.content_layout.addLayout(first_row)

        second_row = QHBoxLayout()
        self.apply_button = QPushButton("Применить", self.content)
        self.apply_button.clicked.connect(self._on_apply_clicked)
        second_row.addWidget(self.apply_button)

        self.disable_button = QPushButton("Отключить", self.content)
        self.disable_button.clicked.connect(self._on_disable_clicked)
        second_row.addWidget(self.disable_button)
        self.content_layout.addLayout(second_row)

        self._on_selection_changed()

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

    def _on_selection_changed(self) -> None:
        has_selection = bool(self.list.selectedItems())
        for button in (self.open_button, self.apply_button, self.disable_button, self.delete_button):
            button.setEnabled(has_selection)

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

    def _on_open_clicked(self) -> None:
        name = self._selected_library()
        if name:
            self.libraryOpenRequested.emit(name)

    def _on_apply_clicked(self) -> None:
        name = self._selected_library()
        if name:
            self.libraryApplyRequested.emit(name)

    def _on_disable_clicked(self) -> None:
        name = self._selected_library()
        if name:
            self.libraryDisableRequested.emit(name)

    def _on_delete_clicked(self) -> None:
        name = self._selected_library()
        if name:
            self.libraryDeleteRequested.emit(name)
