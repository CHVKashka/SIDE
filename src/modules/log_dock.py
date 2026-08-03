from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSpinBox

from src.ui.base_dock_widget import BaseDockWidget

DEFAULT_ERROR_COLOR = "#FF5555"
DEFAULT_PAUSE_COLOR = "#FF671D"

DEFAULT_LINE_LIMIT = 100
LINE_LIMIT_MIN = 1
LINE_LIMIT_MAX = 100000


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

        controls_row.addWidget(QLabel("Лимит строк:", self.content))
        self.limit_spin = QSpinBox(self.content)
        self.limit_spin.setRange(LINE_LIMIT_MIN, LINE_LIMIT_MAX)
        self.limit_spin.setValue(DEFAULT_LINE_LIMIT)
        self.limit_spin.setToolTip("Максимальное число строк, хранимых в консоли")
        self.limit_spin.valueChanged.connect(self._on_limit_changed)
        controls_row.addWidget(self.limit_spin)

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
        self._insert(lambda: self._append_line(message, None))

    def append_error(self, message: str) -> None:
        """Как `append_message`, но красится в цвет ошибок."""
        self._insert(lambda: self._append_line(message, self._error_color))

    def append_pause(self, message: str) -> None:
        """Как `append_message`, но красится в цвет паузы."""
        self._insert(lambda: self._append_line(message, self._pause_color))

    def _insert(self, do_insert) -> None:
        """Оборачивает вставку строки управлением прокруткой: если кнопка
        "Автопрокрутка" включена — после вставки едем в конец, иначе строго
        сохраняем текущую позицию прокрутки (не даём viewport'у дёрнуться),
        чтобы можно было спокойно читать историю при активном выводе."""
        scrollbar = self.log_view.verticalScrollBar()
        previous_value = scrollbar.value()
        do_insert()
        self._enforce_line_limit()
        if self.autoscroll_button.isChecked():
            scrollbar.setValue(scrollbar.maximum())
        else:
            scrollbar.setValue(previous_value)

    def _append_line(self, message: str, color: QColor | None) -> None:
        """Вставляет одну строку в конец. Формат строки задаётся явно (цвет
        или пустой — обычный текст цвета по умолчанию), чтобы следующий вызов
        не унаследовал цвет предыдущей строки: `appendPlainText` берёт текущий
        char-формат виджета, который после цветной строки может остаться
        "грязным" (например, оранжевым после уведомления о паузе)."""
        cursor = self.log_view.textCursor()
        cursor.beginEditBlock()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not self.log_view.document().isEmpty():
            cursor.insertBlock()
        color_format = QTextCharFormat()
        if color is not None:
            color_format.setForeground(color)
        cursor.insertText(message, color_format)
        cursor.endEditBlock()
        # Явный сброс char-формата виджета: пустой формат сбрасывает цвет,
        # в отличие от cursor.setCharFormat(пустой) на невыделенном курсоре.
        self.log_view.setCurrentCharFormat(QTextCharFormat())
        self.log_view.setTextCursor(cursor)

    def _on_limit_changed(self, _value: int) -> None:
        self._enforce_line_limit()

    def _enforce_line_limit(self) -> None:
        """Обрезает историю консоли до значения спинбокса — удаляет самые
        старые строки сверху, сохраняя все цвета вставленных блоков."""
        limit = self.limit_spin.value()
        document = self.log_view.document()
        overflow = document.blockCount() - limit
        if overflow <= 0:
            return
        cursor = QTextCursor(document)
        cursor.movePosition(QTextCursor.MoveOperation.Down, QTextCursor.MoveMode.KeepAnchor, overflow)
        cursor.removeSelectedText()
