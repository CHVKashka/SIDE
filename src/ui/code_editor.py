from PyQt6.QtCore import QRect, QSize, Qt, pyqtProperty
from PyQt6.QtGui import QColor, QFont, QPainter, QTextCursor, QTextFormat
from PyQt6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

CURRENT_LINE_BACKGROUND = QColor("#2A2E38")


class LineNumberArea(QWidget):
    """Гуттер с номерами строк. Цвета настраиваются через QSS (`qproperty-*`),
    селектор по типу — `LineNumberArea { qproperty-backgroundColor: ...; }`.
    """

    def __init__(self, editor: "CodeEditor"):
        super().__init__(editor)
        self._editor = editor
        self._background_color = QColor("#1B1E28")
        self._border_color = QColor("#3A3D52")
        self._text_color = QColor("#6C7086")
        self._current_text_color = QColor("#C9CDD6")

    def sizeHint(self) -> QSize:
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event) -> None:
        self._editor.paint_line_numbers(event)

    def _get_background_color(self) -> QColor:
        return self._background_color

    def _set_background_color(self, color: QColor) -> None:
        self._background_color = QColor(color)
        self.update()

    def _get_border_color(self) -> QColor:
        return self._border_color

    def _set_border_color(self, color: QColor) -> None:
        self._border_color = QColor(color)
        self.update()

    def _get_text_color(self) -> QColor:
        return self._text_color

    def _set_text_color(self, color: QColor) -> None:
        self._text_color = QColor(color)
        self.update()

    def _get_current_text_color(self) -> QColor:
        return self._current_text_color

    def _set_current_text_color(self, color: QColor) -> None:
        self._current_text_color = QColor(color)
        self.update()

    backgroundColor = pyqtProperty(QColor, _get_background_color, _set_background_color)
    borderColor = pyqtProperty(QColor, _get_border_color, _set_border_color)
    textColor = pyqtProperty(QColor, _get_text_color, _set_text_color)
    currentTextColor = pyqtProperty(QColor, _get_current_text_color, _set_current_text_color)


class CodeEditor(QPlainTextEdit):
    """QPlainTextEdit с базовыми возможностями IDE: нумерация строк,
    подсветка текущей строки, табуляция/авто-отступ пробелами и зум шрифта.
    """

    TAB_WIDTH_SPACES = 4
    DEFAULT_FONT_SIZE = 11
    MIN_FONT_SIZE = 6
    MAX_FONT_SIZE = 48

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)

        font = QFont("Consolas")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(self.DEFAULT_FONT_SIZE)
        self.setFont(font)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._update_tab_stop_distance()

        self._line_number_area = LineNumberArea(self)
        self.blockCountChanged.connect(self._update_viewport_margins)
        self.updateRequest.connect(self._update_line_number_area)
        self.cursorPositionChanged.connect(self._highlight_current_line)

        self._update_viewport_margins()
        self._highlight_current_line()

    # ---- нумерация строк ----
    def line_number_area_width(self) -> int:
        digits = max(1, len(str(max(1, self.blockCount()))))
        return 12 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_viewport_margins(self, _block_count: int = 0) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_line_number_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self._line_number_area.scroll(0, dy)
        else:
            self._line_number_area.update(0, rect.y(), self._line_number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_viewport_margins()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        area = self.contentsRect()
        self._line_number_area.setGeometry(QRect(area.left(), area.top(), self.line_number_area_width(), area.height()))

    def paint_line_numbers(self, event) -> None:
        gutter = self._line_number_area
        painter = QPainter(gutter)
        painter.fillRect(event.rect(), gutter.backgroundColor)
        painter.setPen(gutter.borderColor)
        painter.drawLine(event.rect().topRight(), event.rect().bottomRight())

        # Шрифт гуттера явно синхронизируется с редактором на каждой отрисовке,
        # т.к. по умолчанию QSS-правило для QWidget иначе перебивает
        # унаследованный размер шрифта и цифры перестают зумиться вместе с кодом.
        painter.setFont(self.font())
        font_metrics = self.fontMetrics()

        current_block_number = self.textCursor().blockNumber()
        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + int(self.blockBoundingRect(block).height())

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.setPen(gutter.currentTextColor if block_number == current_block_number else gutter.textColor)
                painter.drawText(
                    0, top, gutter.width() - 6, font_metrics.height(),
                    Qt.AlignmentFlag.AlignRight, str(block_number + 1),
                )
            block = block.next()
            top = bottom
            bottom = top + int(self.blockBoundingRect(block).height())
            block_number += 1

    # ---- подсветка текущей строки ----
    def _highlight_current_line(self) -> None:
        selection = QTextEdit.ExtraSelection()
        selection.format.setBackground(CURRENT_LINE_BACKGROUND)
        selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        selection.cursor = self.textCursor()
        selection.cursor.clearSelection()
        self.setExtraSelections([selection])

    # ---- табуляция / авто-отступ ----
    def keyPressEvent(self, event) -> None:
        ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)

        if ctrl and event.key() in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom_in()
            return
        if ctrl and event.key() == Qt.Key.Key_Minus:
            self.zoom_out()
            return
        if ctrl and event.key() == Qt.Key.Key_0:
            self.reset_zoom()
            return

        if event.key() == Qt.Key.Key_Tab:
            if self.textCursor().hasSelection():
                self._indent_selection(unindent=False)
            else:
                self.insertPlainText(" " * self.TAB_WIDTH_SPACES)
            return
        if event.key() == Qt.Key.Key_Backtab:
            self._indent_selection(unindent=True)
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._insert_new_line_with_indent()
            return

        super().keyPressEvent(event)

    def _indent_selection(self, unindent: bool) -> None:
        cursor = self.textCursor()
        start_block = self.document().findBlock(cursor.selectionStart()).blockNumber()
        end_block = self.document().findBlock(cursor.selectionEnd()).blockNumber()

        cursor.beginEditBlock()
        block = self.document().findBlockByNumber(start_block)
        for _ in range(start_block, end_block + 1):
            line_cursor = QTextCursor(block)
            if unindent:
                line = block.text()
                strip_count = 0
                while strip_count < self.TAB_WIDTH_SPACES and strip_count < len(line) and line[strip_count] == " ":
                    strip_count += 1
                if strip_count:
                    line_cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                    line_cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, strip_count)
                    line_cursor.removeSelectedText()
            else:
                line_cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                line_cursor.insertText(" " * self.TAB_WIDTH_SPACES)
            block = block.next()
        cursor.endEditBlock()

    def _insert_new_line_with_indent(self) -> None:
        current_line = self.textCursor().block().text()
        indent = current_line[: len(current_line) - len(current_line.lstrip(" "))]
        self.insertPlainText("\n" + indent)

    # ---- зум ----
    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_in() if event.angleDelta().y() > 0 else self.zoom_out()
            event.accept()
            return
        super().wheelEvent(event)

    def zoom_in(self) -> None:
        self._set_font_size(self.font().pointSize() + 1)

    def zoom_out(self) -> None:
        self._set_font_size(self.font().pointSize() - 1)

    def reset_zoom(self) -> None:
        self._set_font_size(self.DEFAULT_FONT_SIZE)

    def _set_font_size(self, size: int) -> None:
        size = max(self.MIN_FONT_SIZE, min(self.MAX_FONT_SIZE, size))
        font = self.font()
        font.setPointSize(size)
        self.setFont(font)
        self._update_tab_stop_distance()
        self._update_viewport_margins()
        self._line_number_area.update()

    def _update_tab_stop_distance(self) -> None:
        self.setTabStopDistance(self.TAB_WIDTH_SPACES * self.fontMetrics().horizontalAdvance(" "))
