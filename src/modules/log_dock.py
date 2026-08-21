from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QKeySequence, QShortcut, QTextCharFormat, QTextCursor, QTextDocument
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QWidget,
)

from src.i18n import t
from src.ui.app_icons import app_icon
from src.ui.widgets.base_dock_widget import BaseDockWidget

DEFAULT_ERROR_COLOR = "#FF5555"
DEFAULT_PAUSE_COLOR = "#FF671D"

DEFAULT_LINE_LIMIT = 100
LINE_LIMIT_MIN = 1
LINE_LIMIT_MAX = 100000

# Цвета подсветки найденных совпадений в консоли.
SEARCH_CURRENT_BG = "#2E5395"
SEARCH_OTHER_BG = "#3A4468"


class LogDock(BaseDockWidget):
    """Док-окно консоли/лога приложения.

    Помимо лога с автопрокруткой и лимитом строк умеет искать по содержимому:
    кнопка «Поиск» (или Ctrl+F) открывает поисковую строку, где можно вводить
    текст и переходить вверх/вниз по найденным значениям. Совпадения
    подсвечиваются, текущее — ярче.
    """

    DEFAULT_AREA = Qt.DockWidgetArea.LeftDockWidgetArea

    def __init__(self, parent=None):
        super().__init__(t("dock.console.title"), parent)
        self._error_color = QColor(DEFAULT_ERROR_COLOR)
        self._pause_color = QColor(DEFAULT_PAUSE_COLOR)
        self._matches: list[tuple[int, int]] = []
        self._match_index = -1

        # Ctrl+F по консоли: WidgetWithChildrenShortcut — срабатывает, только
        # когда фокус внутри дока, чтобы не конфликтовать с поиском редактора
        # (у того такой же Ctrl+F). Родитель — сам док, чтобы QShortcut
        # уничтожался вместе с владельцем, без висячих ссылок.
        self._search_shortcut = QShortcut(
            QKeySequence.StandardKey.Find, self,
            context=Qt.ShortcutContext.WidgetWithChildrenShortcut,
        )
        self._search_shortcut.activated.connect(self.show_search)

    def _setup_ui(self) -> None:
        controls_row = QHBoxLayout()
        self.autoscroll_button = QPushButton(t("log.autoscroll"), self.content)
        self.autoscroll_button.setCheckable(True)
        self.autoscroll_button.setChecked(True)
        controls_row.addWidget(self.autoscroll_button)

        controls_row.addWidget(QLabel(t("log.line_limit_label"), self.content))
        self.limit_spin = QSpinBox(self.content)
        self.limit_spin.setRange(LINE_LIMIT_MIN, LINE_LIMIT_MAX)
        self.limit_spin.setValue(DEFAULT_LINE_LIMIT)
        self.limit_spin.setToolTip(t("log.line_limit_tooltip"))
        self.limit_spin.valueChanged.connect(self._on_limit_changed)
        controls_row.addWidget(self.limit_spin)

        controls_row.addStretch()

        self.search_button = QPushButton(t("log.search"), self.content)
        self.search_button.setIcon(app_icon("search"))
        self.search_button.setCheckable(True)
        self.search_button.setToolTip(t("log.search_tooltip"))
        self.search_button.clicked.connect(self.toggle_search)
        controls_row.addWidget(self.search_button)

        self.content_layout.addLayout(controls_row)

        self._build_search_bar()

        self.log_view = QPlainTextEdit(self.content)
        self.log_view.setObjectName("LogDock_console")
        self.log_view.setReadOnly(True)
        self.log_view.textChanged.connect(self._on_log_text_changed)
        self.content_layout.addWidget(self.log_view)

    # ---- поиск по консоли ----
    def _build_search_bar(self) -> None:
        self.search_bar = QWidget(self.content)
        search_layout = QHBoxLayout(self.search_bar)
        search_layout.setContentsMargins(0, 0, 0, 0)
        search_layout.setSpacing(4)

        self.search_edit = QLineEdit(self.search_bar)
        self.search_edit.setPlaceholderText(t("log.search_placeholder"))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._on_query_changed)
        self.search_edit.returnPressed.connect(self._go_next)
        search_layout.addWidget(self.search_edit, 1)

        search_action_button = QPushButton(self.search_bar)
        search_action_button.setIcon(app_icon("search"))
        search_action_button.setToolTip(t("log.search_next_tooltip"))
        search_action_button.clicked.connect(self._go_next)
        search_layout.addWidget(search_action_button)

        self.search_up = QPushButton("▲", self.search_bar)
        self.search_up.setFixedWidth(32)
        self.search_up.setToolTip(t("log.search_prev_tooltip"))
        self.search_up.clicked.connect(self._go_prev)
        search_layout.addWidget(self.search_up)

        self.search_down = QPushButton("▼", self.search_bar)
        self.search_down.setFixedWidth(32)
        self.search_down.setToolTip(t("log.search_next_tooltip"))
        self.search_down.clicked.connect(self._go_next)
        search_layout.addWidget(self.search_down)

        self.search_count = QLabel("0/0", self.search_bar)
        self.search_count.setToolTip(t("log.search_count_tooltip"))
        search_layout.addWidget(self.search_count)

        close_button = QPushButton(self.search_bar)
        close_button.setIcon(app_icon("close"))
        close_button.setToolTip(t("log.search_close_tooltip"))
        close_button.clicked.connect(self.close_search)
        search_layout.addWidget(close_button)

        self.search_bar.setVisible(False)
        self.content_layout.addWidget(self.search_bar)

    def show_search(self) -> None:
        self.search_bar.setVisible(True)
        self.search_button.setChecked(True)
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def toggle_search(self, checked: bool) -> None:
        self.search_bar.setVisible(checked)
        if checked:
            self.search_edit.setFocus()
            self.search_edit.selectAll()
        else:
            self._clear_search()

    def close_search(self) -> None:
        self.search_bar.setVisible(False)
        self.search_button.setChecked(False)
        self._clear_search()

    def _clear_search(self) -> None:
        self.search_edit.clear()
        self._matches = []
        self._match_index = -1
        self._update_highlights()

    def _on_query_changed(self, text: str) -> None:
        self._run_search()
        if text and self._matches:
            self._go_next()

    def _on_log_text_changed(self) -> None:
        """Новые строки лога сдвигают позиции совпадений — пересчитываем их,
        но курсор/прокрутку не трогаем (этим управляет `_insert`)."""
        if not (self.search_bar.isVisible() and self.search_edit.text()):
            return
        previous = self._match_index
        self._run_search()
        if self._matches:
            self._match_index = min(max(previous, 0), len(self._matches) - 1)
        self._update_highlights()

    def _run_search(self) -> None:
        text = self.search_edit.text()
        self._matches = []
        self._match_index = -1
        if text:
            document = self.log_view.document()
            position = 0
            while True:
                found = document.find(text, position)
                if found.isNull():
                    break
                start = found.selectionStart()
                end = found.selectionEnd()
                self._matches.append((start, end))
                if end <= position:
                    break
                position = end
        self._update_highlights()

    def _go_next(self) -> None:
        if not self._matches:
            return
        self._match_index = (self._match_index + 1) % len(self._matches)
        self._show_match()

    def _go_prev(self) -> None:
        if not self._matches:
            return
        self._match_index = (self._match_index - 1) % len(self._matches)
        self._show_match()

    def _show_match(self) -> None:
        if not (0 <= self._match_index < len(self._matches)):
            return
        start, end = self._matches[self._match_index]
        cursor = self.log_view.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self.log_view.setTextCursor(cursor)
        self.log_view.centerCursor()
        self._update_highlights()

    def _update_highlights(self) -> None:
        selections = []
        for index, (start, end) in enumerate(self._matches):
            extra = QTextEdit.ExtraSelection()
            match_cursor = QTextCursor(self.log_view.document())
            match_cursor.setPosition(start)
            match_cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            if index == self._match_index:
                extra.format.setBackground(QColor(SEARCH_CURRENT_BG))
                extra.format.setForeground(QColor("#FFFFFF"))
            else:
                extra.format.setBackground(QColor(SEARCH_OTHER_BG))
            selections.append(extra)
        self.log_view.setExtraSelections(selections)
        if self._matches:
            self.search_count.setText(f"{self._match_index + 1}/{len(self._matches)}")
        else:
            self.search_count.setText("0/0")

    # ---- существующая логика лога ----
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
