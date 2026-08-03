from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import QHBoxLayout, QPlainTextEdit, QPushButton

from src.ui.base_dock_widget import BaseDockWidget

DEFAULT_ERROR_COLOR = "#FF5555"
DEFAULT_PAUSE_COLOR = "#FF671D"


class LogDock(BaseDockWidget):
    """Док-окно консоли/лога приложения."""

    DEFAULT_AREA = Qt.DockWidgetArea.LeftDockWidgetArea

    def __init__(self, parent=None):
        super().__init__("Консоль", parent)
        self._error_color = QColor(DEFAULT_ERROR_COLOR)
        self._pause_color = QColor(DEFAULT_PAUSE_COLOR)

    def _setup_ui(self) -> None:
        controls_row = QHBoxLayout()
        self.autoscroll_button = QPushButton("Автопрокрутка", self.content)
        self.autoscroll_button.setCheckable(True)
        self.autoscroll_button.setChecked(True)
        controls_row.addWidget(self.autoscroll_button)
        controls_row.addStretch()
        self.content_layout.addLayout(controls_row)

        self.log_view = QPlainTextEdit(self.content)
        self.log_view.setObjectName("LogDock_console")
        self.log_view.setReadOnly(True)
        self.content_layout.addWidget(self.log_view)

    def set_error_color(self, color: QColor) -> None:
        self._error_color = QColor(color)

    def set_pause_color(self, color: QColor) -> None:
        self._pause_color = QColor(color)

    def append_message(self, message: str) -> None:
        self._insert(lambda: self.log_view.appendPlainText(message))

    def append_error(self, message: str) -> None:
        """Как `append_message`, но красится в цвет ошибок."""
        self._insert(lambda: self._insert_colored(message, self._error_color))

    def append_pause(self, message: str) -> None:
        """Как `append_message`, но красится в цвет паузы."""
        self._insert(lambda: self._insert_colored(message, self._pause_color))

    def _insert(self, do_insert) -> None:
        """Оборачивает вставку строки управлением прокруткой: если кнопка
        "Автопрокрутка" включена — после вставки едем в конец, иначе строго
        сохраняем текущую позицию прокрутки (не даём viewport'у дёрнуться),
        чтобы можно было спокойно читать историю при активном выводе."""
        scrollbar = self.log_view.verticalScrollBar()
        previous_value = scrollbar.value()
        do_insert()
        if self.autoscroll_button.isChecked():
            scrollbar.setValue(scrollbar.maximum())
        else:
            scrollbar.setValue(previous_value)

    def _insert_colored(self, message: str, color: QColor) -> None:
        """Вставляет строку заданным цветом (не через QSS — стиль виджета
        задаёт цвет всего текста разом, а не отдельных строк). Формат
        курсора сбрасывается сразу после вставки, иначе цвет "утёк" бы
        на все последующие обычные сообщения."""
        cursor = self.log_view.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not self.log_view.document().isEmpty():
            cursor.insertBlock()

        colored_format = QTextCharFormat()
        colored_format.setForeground(color)
        cursor.insertText(message, colored_format)
        cursor.setCharFormat(QTextCharFormat())

        self.log_view.setTextCursor(cursor)
