from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QTreeWidget, QTreeWidgetItem

from src.ui.base_dock_widget import BaseDockWidget


class ProjectTreeDock(BaseDockWidget):
    """Док-окно дерева проекта — список `.lua`-файлов открытого проекта.

    Двойной клик по файлу эмитит `fileActivated` — `MainWindow` открывает
    его в редакторе. Кнопки "Добавить"/"Удалить файл" эмитят
    `fileAddRequested`/`fileRemoveRequested` — фактическое изменение
    проекта и его сохранение на диск делает `MainWindow`.
    """

    DEFAULT_AREA = Qt.DockWidgetArea.LeftDockWidgetArea

    fileActivated = pyqtSignal(str)
    fileAddRequested = pyqtSignal()
    fileRemoveRequested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__("Дерево проекта", parent)

    def _setup_ui(self) -> None:
        self.project_label = QLabel("Проект не открыт", self.content)
        self.content_layout.addWidget(self.project_label)

        buttons_row = QHBoxLayout()
        self.add_button = QPushButton("Добавить файл", self.content)
        self.add_button.clicked.connect(self.fileAddRequested.emit)
        buttons_row.addWidget(self.add_button)

        self.remove_button = QPushButton("Удалить файл", self.content)
        self.remove_button.setEnabled(False)
        self.remove_button.clicked.connect(self._on_remove_clicked)
        buttons_row.addWidget(self.remove_button)
        self.content_layout.addLayout(buttons_row)

        self.tree = QTreeWidget(self.content)
        self.tree.setObjectName("ProjectTreeDock_tree")
        self.tree.setHeaderHidden(True)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree.itemSelectionChanged.connect(self._on_selection_changed)
        self.content_layout.addWidget(self.tree)

    def show_project(self, project) -> None:
        self.project_label.setText(f"Проект: {project.name}")
        self.refresh(project)

    def show_no_project(self) -> None:
        self.project_label.setText("Проект не открыт")
        self.tree.clear()

    def refresh(self, project) -> None:
        self.tree.clear()
        for filename in project.list_file_names():
            label = f"• {filename}" if filename in project.dirty else filename
            item = QTreeWidgetItem([label])
            item.setData(0, Qt.ItemDataRole.UserRole, filename)
            self.tree.addTopLevelItem(item)
        self.remove_button.setEnabled(False)

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        filename = item.data(0, Qt.ItemDataRole.UserRole)
        if filename:
            self.fileActivated.emit(filename)

    def _on_selection_changed(self) -> None:
        self.remove_button.setEnabled(bool(self.tree.selectedItems()))

    def _on_remove_clicked(self) -> None:
        items = self.tree.selectedItems()
        if not items:
            return
        filename = items[0].data(0, Qt.ItemDataRole.UserRole)
        if filename:
            self.fileRemoveRequested.emit(filename)
