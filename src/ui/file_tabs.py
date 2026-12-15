from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QMouseEvent, QPainter
from PyQt6.QtWidgets import QTabBar


class FileTabs(QTabBar):
    """Вкладки открытых файлов редактора (как в настоящей IDE).

    Клик по вкладке переключает файл (эмитится стандартный `currentChanged`),
    крестик на вкладке или средний клик по ней — закрывает вкладку (эмитится
    `fileCloseRequested` с именем файла; для крестика срабатывает и штатный
    `tabCloseRequested` с индексом). Тексты вкладок («имя •» у несохранённых)
    и сопоставление индексов обновляет MainWindow через `setTabText`/`tabData`.

    Крестик располагается ПОСЛЕ названия вкладки: Fusion (стиль приложения)
    ставит стандартную кнопку закрытия слева от текста — каждый добавленный
    tab переносится в правую позицию (см. `tabInserted`).
    """

    fileCloseRequested = pyqtSignal(str)

    # Полупрозрачная заливка — тема одинаково стилизует фон всех вкладок
    # через `QTabBar::tab { background: ... }`, адресоваться по индексу
    # средствами QSS нельзя, поэтому вкладки библиотек подсвечиваются
    # заливкой поверх обычной отрисовки (см. `paintEvent`).
    LIBRARY_TAB_COLOR = QColor(76, 175, 80, 60)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTabsClosable(True)
        self.setMovable(True)
        self.setExpanding(False)
        self.setElideMode(Qt.TextElideMode.ElideRight)
        self._library_files: set[str] = set()

    def tabInserted(self, index: int) -> None:
        """Qt создаёт кнопку закрытия при вставке вкладки (addTab/insertTab)
        слева от текста (стиль Fusion) — переносим её направо, после названия."""
        super().tabInserted(index)
        button = self.tabButton(index, QTabBar.ButtonPosition.LeftSide)
        if button is not None:
            self.setTabButton(index, QTabBar.ButtonPosition.LeftSide, None)
            self.setTabButton(index, QTabBar.ButtonPosition.RightSide, button)

    def set_library_files(self, filenames) -> None:
        """Имена файлов библиотек (эталонов) — их вкладки подсвечиваются
        зелёным фоном."""
        library_files = set(filenames)
        if library_files != self._library_files:
            self._library_files = library_files
            self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self._library_files:
            return
        painter = QPainter(self)
        for index in range(self.count()):
            if self.tabData(index) in self._library_files:
                painter.fillRect(self.tabRect(index), self.LIBRARY_TAB_COLOR)
        painter.end()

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
