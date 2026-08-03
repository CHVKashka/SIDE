from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QTabBar


class FileTabs(QTabBar):
    """Вкладки открытых файлов редактора (как в настоящей IDE).

    Клик по вкладке переключает файл (эмитится стандартный `currentChanged`),
    крестик на вкладке или средний клик по ней — закрывает вкладку (эмитится
    `fileCloseRequested` с именем файла; для крестика срабатывает и штатный
    `tabCloseRequested` с индексом). Тексты вкладок («• имя» у несохранённых)
    и сопоставление индексов обновляет MainWindow через `setTabText`/`tabData`.
    """

    fileCloseRequested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTabsClosable(True)
        self.setMovable(True)
        self.setExpanding(False)
        self.setElideMode(Qt.TextElideMode.ElideRight)

    def _tab_filename(self, index: int) -> str | None:
        if 0 <= index < self.count():
            return self.tabData(index)
        return None

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            filename = self._tab_filename(self.tabAt(event.position().toPoint()))
            if filename is not None:
                self.fileCloseRequested.emit(filename)
                return
        super().mouseReleaseEvent(event)
