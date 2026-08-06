import re

from PyQt6.QtCore import QRect, QSize, Qt, pyqtProperty, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QKeySequence,
    QPainter,
    QShortcut,
    QStandardItem,
    QStandardItemModel,
    QTextCursor,
    QTextFormat,
)
from PyQt6.QtWidgets import QCompleter, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QTextEdit, QWidget

from src.i18n import t
from src.ui.app_icons import app_icon
from src.ui.lua_completion import (
    KIND_CLASS,
    KIND_FUNCTION,
    KIND_VARIABLE,
    MEMBER_COMPLETIONS,
    STATIC_COMPLETIONS,
    CompletionItem,
)
from src.ui.lua_completion_delegate import KIND_COLUMN_WIDTH, KIND_ROLE, CompletionItemDelegate, icon_for_kind

CURRENT_LINE_BACKGROUND = QColor("#2A2E38")

# Цвета подсветки найденных совпадений при поиске (как в консоли).
SEARCH_CURRENT_BG = "#2E5395"
SEARCH_OTHER_BG = "#3A4468"

IDENTIFIER_PATTERN = re.compile(r"[A-Za-z_]\w*")
MIN_COMPLETION_PREFIX_LENGTH = 1

# Эвристики для угадывания категории идентификаторов, уже встречающихся в
# документе (по объявлению, а не по типу времени выполнения — Lua
# динамический, точнее не определить без полноценного анализа AST).
LOCAL_DECL_PATTERN = re.compile(r"\blocal\s+(?!function\b)([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)")
FUNCTION_DECL_PATTERN = re.compile(r"\bfunction\s+([\w:.]+)\s*\(")
TABLE_ASSIGN_PATTERN = re.compile(r"\b([A-Za-z_]\w*)\s*=\s*\{")
ASSIGN_PATTERN = re.compile(r"\b([A-Za-z_]\w*)\s*=(?!=)")
PARAMETER_LIST_PATTERN = re.compile(r"function\s*[\w:.]*\s*\(([^)]*)\)")

# Строка-объявление функции целиком (`function foo()`, `local function T:m(a)`):
# после Enter на такой строке редактор ставит `end` ниже курсора.
FUNCTION_LINE_PATTERN = re.compile(r"^\s*(?:local\s+)?function\s+[\w:.]+\([^)]*\)\s*$")
OPEN_TO_CLOSE = {"(": ")", "[": "]", "{": "}"}

# Паттерны для вывода членов таблиц при написании `имя.`/`имя:` — помимо
# встроенных таблиц (math/string/table/input/...), члены угадываются по
# объявлениям в самом документе: табличные литералы, методы, поля, псевдонимы.
TABLE_DEF_PATTERN = re.compile(r"\b([A-Za-z_]\w*)\s*=\s*\{")
MEMBER_FUNCTION_PATTERN = re.compile(r"\bfunction\s+([A-Za-z_]\w*)[.:]([A-Za-z_]\w*)\s*\(")
MEMBER_ASSIGN_PATTERN = re.compile(r"\b([A-Za-z_]\w*)[.:]([A-Za-z_]\w*)\s*=")
ALIAS_PATTERN = re.compile(r"\b(?:local\s+)?([A-Za-z_]\w*)\s*=\s*([A-Za-z_]\w*)\s*$", re.MULTILINE)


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

    # Излучается при открытии/закрытии строки поиска — чтобы кнопка «Поиск»
    # в доке оставалась синхронизированной с Ctrl+F.
    searchVisibilityChanged = pyqtSignal(bool)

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

        self._search_selections: list[QTextEdit.ExtraSelection] = []
        self._matches: list[tuple[int, int]] = []
        self._match_index = -1

        self._build_search_bar()
        self.textChanged.connect(self._on_text_changed)

        # Ctrl+F открывает поиск: WidgetWithChildrenShortcut — срабатывает и при
        # фокусе внутри строки поиска.
        self._search_shortcut = QShortcut(
            QKeySequence.StandardKey.Find, self,
            context=Qt.ShortcutContext.WidgetWithChildrenShortcut,
        )
        self._search_shortcut.activated.connect(self.show_search)

        self._update_viewport_margins()
        self._highlight_current_line()

        self._completer_model = QStandardItemModel(self)
        self._completer = QCompleter(self)
        self._completer.setModel(self._completer_model)
        self._completer.setWidget(self)
        self._completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.activated.connect(self._insert_completion)

        popup = self._completer.popup()
        popup.setItemDelegate(CompletionItemDelegate(popup))
        popup.setIconSize(QSize(16, 16))
        popup.setStyleSheet(
            "QListView { background-color: #1B1E28; color: #C9CDD6; border: 1px solid #3A3D52; "
            "outline: none; padding: 2px; }"
            "QListView::item { border: none; padding: 0px; }"
            "QListView::item:selected { background-color: #3A3D52; }"
        )

        self._library_functions: set[str] = set()

    def set_library_functions(self, names: list[str]) -> None:
        """Имена функций включённых библиотек — предлагаются в автонаборе
        как функции, не попадая при этом в текст файла."""
        self._library_functions = set(names)

    def set_library_mode(self, active: bool) -> None:
        """Помечает редактор зелёным, когда открыт файл библиотеки (эталон),
        а не файл проекта."""
        if active:
            self.setStyleSheet(
                "#EditorDock_editor { background-color: #1E3A2B; border: 1px solid #2E7D4F; }"
            )
        else:
            self.setStyleSheet("")

    # ---- нумерация строк ----
    def line_number_area_width(self) -> int:
        digits = max(1, len(str(max(1, self.blockCount()))))
        return 12 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_viewport_margins(self, _block_count: int = 0) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)
        self._reposition_search_bar()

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
        self._reposition_search_bar()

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
        self._apply_extra_selections()

    def _apply_extra_selections(self) -> None:
        """Выставляет подсветку текущей строки вместе с подсветкой совпадений
        поиска — они не должны затирать друг друга."""
        self.setExtraSelections([self._current_line_selection()] + self._search_selections)

    def _current_line_selection(self) -> QTextEdit.ExtraSelection:
        selection = QTextEdit.ExtraSelection()
        selection.format.setBackground(CURRENT_LINE_BACKGROUND)
        selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        selection.cursor = self.textCursor()
        selection.cursor.clearSelection()
        return selection

    def set_search_selections(self, selections) -> None:
        """Подсветка найденных совпадений (ставится поверх подсветки текущей
        строки). Пустой список очищает подсветку поиска."""
        self._search_selections = list(selections)
        self._apply_extra_selections()

    # ---- поиск в редакторе ----
    def search_bar_is_visible(self) -> bool:
        return self._search_bar.isVisible()

    def _build_search_bar(self) -> None:
        self._search_bar = QWidget(self)
        self._search_bar.setObjectName("CodeEditor_search_bar")
        layout = QHBoxLayout(self._search_bar)
        layout.setContentsMargins(6, 3, 6, 3)
        layout.setSpacing(4)

        self.search_edit = QLineEdit(self._search_bar)
        self.search_edit.setPlaceholderText(t("editor.search_placeholder"))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._on_query_changed)
        self.search_edit.returnPressed.connect(self._go_next)
        layout.addWidget(self.search_edit, 1)

        self.search_up = QPushButton("▲", self._search_bar)
        self.search_up.setFixedWidth(32)
        self.search_up.setToolTip(t("log.search_prev_tooltip"))
        self.search_up.clicked.connect(self._go_prev)
        layout.addWidget(self.search_up)

        self.search_down = QPushButton("▼", self._search_bar)
        self.search_down.setFixedWidth(32)
        self.search_down.setToolTip(t("log.search_next_tooltip"))
        self.search_down.clicked.connect(self._go_next)
        layout.addWidget(self.search_down)

        self.search_count = QLabel("0/0", self._search_bar)
        self.search_count.setToolTip(t("log.search_count_tooltip"))
        layout.addWidget(self.search_count)

        close_button = QPushButton(self._search_bar)
        close_button.setIcon(app_icon("close"))
        close_button.setToolTip(t("editor.search_close_tooltip"))
        close_button.clicked.connect(self.close_search)
        layout.addWidget(close_button)

        self._close_shortcut = QShortcut(
            QKeySequence(Qt.Key.Key_Escape), self._search_bar,
            context=Qt.ShortcutContext.WidgetWithChildrenShortcut,
        )
        self._close_shortcut.activated.connect(self.close_search)

        self._search_bar.setVisible(False)

    def show_search(self) -> None:
        self._search_bar.setVisible(True)
        self._reposition_search_bar()
        self.search_edit.setFocus()
        self.search_edit.selectAll()
        self.searchVisibilityChanged.emit(True)

    def close_search(self) -> None:
        self._search_bar.setVisible(False)
        self._clear_search()
        self.setFocus()
        self.searchVisibilityChanged.emit(False)

    def toggle_search(self, checked: bool) -> None:
        if checked:
            self.show_search()
        else:
            self.close_search()

    def _clear_search(self) -> None:
        self.search_edit.clear()
        self._matches = []
        self._match_index = -1
        self._update_highlights()

    def _on_query_changed(self, _text: str) -> None:
        self._run_search()
        if self._matches:
            self._go_next()

    def _on_text_changed(self) -> None:
        if not (self._search_bar.isVisible() and self.search_edit.text()):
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
            document = self.document()
            position = 0
            while True:
                found = document.find(text, position)
                if found.isNull():
                    break
                start = found.selectionStart()
                end = found.selectionEnd()
                if end <= position:
                    break
                self._matches.append((start, end))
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
        cursor = self.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)
        self.centerCursor()
        self._update_highlights()

    def _update_highlights(self) -> None:
        selections = []
        for index, (start, end) in enumerate(self._matches):
            extra = QTextEdit.ExtraSelection()
            match_cursor = QTextCursor(self.document())
            match_cursor.setPosition(start)
            match_cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            if index == self._match_index:
                extra.format.setBackground(QColor(SEARCH_CURRENT_BG))
                extra.format.setForeground(QColor("#FFFFFF"))
            else:
                extra.format.setBackground(QColor(SEARCH_OTHER_BG))
            extra.cursor = match_cursor
            selections.append(extra)
        self.set_search_selections(selections)
        if self._matches:
            self.search_count.setText(f"{self._match_index + 1}/{len(self._matches)}")
        else:
            self.search_count.setText("0/0")

    def _reposition_search_bar(self) -> None:
        if self._search_bar is None or not self._search_bar.isVisible():
            return
        viewport = self.viewport()
        width = viewport.width() - 8
        if width > 420:
            width = 420
        width = max(width, 200)
        height = self._search_bar.sizeHint().height()
        self._search_bar.setGeometry(
            viewport.x() + viewport.width() - width - 4,
            viewport.y() + 4,
            width,
            height,
        )
        self._search_bar.raise_()

    # ---- табуляция / авто-отступ ----
    def keyPressEvent(self, event) -> None:
        ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)

        # Пока попап автодополнения открыт, полностью берём на себя навигацию
        # и принятие/закрытие: QCompleter.setWidget() НЕ подключает эти клавиши
        # автоматически (в отличие от того, что можно ожидать по C++-примеру) —
        # без явной обработки Enter/Tab/Escape/стрелки просто попадали бы в
        # обычную логику редактора (перенос строки, отступ, движение курсора).
        if self._completer.popup().isVisible():
            key = event.key()
            if key in (
                Qt.Key.Key_Up, Qt.Key.Key_Down,
                Qt.Key.Key_PageUp, Qt.Key.Key_PageDown,
                Qt.Key.Key_Home, Qt.Key.Key_End,
            ):
                self._completer.popup().keyPressEvent(event)
                return
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab):
                index = self._completer.popup().currentIndex()
                if index.isValid():
                    self._insert_completion(index.data(Qt.ItemDataRole.EditRole))
                self._completer.popup().hide()
                return
            if key in (Qt.Key.Key_Escape, Qt.Key.Key_Backtab):
                self._completer.popup().hide()
                return

        is_completion_shortcut = ctrl and event.key() == Qt.Key.Key_Space

        if not is_completion_shortcut:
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
                self._handle_enter()
                return

            if self._handle_typed_char(event):
                return

            super().keyPressEvent(event)

        self._update_completer(force=is_completion_shortcut)

    # ---- автодополнение ----
    def _completion_prefix(self) -> str:
        block_text = self.textCursor().block().text()
        pos = self.textCursor().positionInBlock()
        start = pos
        while start > 0 and (block_text[start - 1].isalnum() or block_text[start - 1] == "_"):
            start -= 1
        return block_text[start:pos]

    def _member_context(self, prefix_length: int) -> str | None:
        """Если перед текущим словом стоит `имя.` или `имя:` — возвращает `имя`,
        чтобы предложить члены конкретной таблицы (`math.` → функции math,
        `input:` → методы input)."""
        block_text = self.textCursor().block().text()
        dot_pos = self.textCursor().positionInBlock() - prefix_length - 1
        if dot_pos < 0 or block_text[dot_pos] not in (".", ":"):
            return None
        end = dot_pos
        start = end
        while start > 0 and (block_text[start - 1].isalnum() or block_text[start - 1] == "_"):
            start -= 1
        return block_text[start:end] or None

    @staticmethod
    def _classify_document_identifiers(text: str) -> dict[str, str]:
        """Лучшее приближение категории (переменная/функция/класс) для
        идентификаторов, уже встречающихся в документе — по тому, как они
        объявлены (`local x`, `function f()`, `T = {}`), а не по типу
        значения в рантайме: Lua динамический, точнее без AST не определить."""
        kinds: dict[str, str] = {}

        def set_kind(name: str, kind: str) -> None:
            # Более точная категория не должна перезатираться более общей
            # (например, голое присваивание `Table.x = 1` не должно понизить
            # уже найденное объявление `function Table.method()`).
            if name and (name not in kinds or kinds[name] == KIND_VARIABLE):
                kinds[name] = kind

        for match in TABLE_ASSIGN_PATTERN.finditer(text):
            set_kind(match.group(1), KIND_CLASS)

        for match in FUNCTION_DECL_PATTERN.finditer(text):
            parts = re.split(r"[.:]", match.group(1))
            set_kind(parts[-1], KIND_FUNCTION)
            if len(parts) > 1:
                set_kind(parts[0], KIND_CLASS)

        for match in PARAMETER_LIST_PATTERN.finditer(text):
            for name in IDENTIFIER_PATTERN.findall(match.group(1)):
                set_kind(name, KIND_VARIABLE)

        for match in LOCAL_DECL_PATTERN.finditer(text):
            for name in match.group(1).split(","):
                set_kind(name.strip(), KIND_VARIABLE)

        for match in ASSIGN_PATTERN.finditer(text):
            set_kind(match.group(1), KIND_VARIABLE)

        for name in IDENTIFIER_PATTERN.findall(text):
            kinds.setdefault(name, KIND_VARIABLE)

        return kinds

    def _completion_items(self, member_of: str | None) -> list[CompletionItem]:
        if member_of is not None:
            return self._member_completions_for(member_of)

        items = {
            name: CompletionItem(name, kind)
            for name, kind in self._classify_document_identifiers(self.toPlainText()).items()
        }
        for static_item in STATIC_COMPLETIONS:
            items[static_item.name] = static_item
        for name in self._library_functions:
            if name not in items:
                items[name] = CompletionItem(name, KIND_FUNCTION)
        return list(items.values())

    # ---- члены таблиц при вводе `имя.`/`имя:` ----
    def _member_completions_for(self, obj: str) -> list[CompletionItem]:
        """Варианты для `obj.`/`obj:`: встроенные таблицы (math/string/table/
        input/output/property/screen), затем таблицы, объявленные в документе
        (`T = { ... }`, `function T.m() end`, `T.x = v`), с учётом псевдонимов
        (`local m = math` — члены math) и вложенных таблиц (`T.sub.x`)."""
        known = MEMBER_COMPLETIONS.get(obj)
        if known is not None:
            return list(known)

        text = self._strip_comments_and_strings(self.toPlainText())
        tables = self._document_tables(text)
        aliases = self._document_aliases(text)

        resolved = obj
        seen: set[str] = set()
        while resolved in aliases and resolved not in seen:
            seen.add(resolved)
            resolved = aliases[resolved]

        if resolved != obj:
            known = MEMBER_COMPLETIONS.get(resolved)
            if known is not None:
                return list(known)

        members = tables.get(resolved)
        if members is None and "." in resolved:
            # `T.sub` зарегистрирован в документе как таблица по имени `sub`
            # (см. `_scan_table_literal` с путём) — пробуем последний сегмент.
            members = tables.get(resolved.rsplit(".", 1)[-1])
        if members is None:
            return []
        return [CompletionItem(name, kind) for name, kind in members.items()]

    def _document_tables(self, text: str) -> dict[str, dict[str, str]]:
        """Таблицы, объявленные в документе: имя -> {член: категория}.
        Источники: литерал `Name = { ... }` (включая вложенные), методы
        `function Name.m()`/`function Name:m()` и поля `Name.x = value`."""
        tables: dict[str, dict[str, str]] = {}

        def add(table: str, member: str, kind: str) -> None:
            members = tables.setdefault(table, {})
            if members.get(member) != KIND_FUNCTION:
                members[member] = kind

        for match in TABLE_DEF_PATTERN.finditer(text):
            table = match.group(1)
            end = self._table_literal_end(text, match.end() - 1)
            self._scan_table_literal(table, text[match.end():end], tables)

        for match in MEMBER_FUNCTION_PATTERN.finditer(text):
            add(match.group(1), match.group(2), KIND_FUNCTION)

        for match in MEMBER_ASSIGN_PATTERN.finditer(text):
            kind = KIND_FUNCTION if re.match(r"\s*function\b", text[match.end():]) else KIND_VARIABLE
            add(match.group(1), match.group(2), kind)

        return tables

    def _document_aliases(self, text: str) -> dict[str, str]:
        """Псевдонимы таблиц: `local m = math`, `t = SomeTable` → {имя: цель}."""
        aliases: dict[str, str] = {}
        for match in ALIAS_PATTERN.finditer(text):
            name, target = match.group(1), match.group(2)
            if name != target:
                aliases.setdefault(name, target)
        return aliases

    def _scan_table_literal(
        self, table: str, literal: str, tables: dict[str, dict[str, str]]
    ) -> None:
        """Разбирает тело табличного литерала `{ ... }` по полям верхнего
        уровня: `key = value` (включая `["key"]`/`['key']`), методы
        `key = function() end` и вложенные литералы `key = { ... }` —
        вложенные таблицы регистрируются по пути `родитель.ключ`."""
        def add(member: str, kind: str) -> None:
            members = tables.setdefault(table, {})
            if members.get(member) != KIND_FUNCTION:
                members[member] = kind

        i, n = 0, len(literal)
        while i < n:
            ch = literal[i]
            if ch in " \t\r\n,":
                i += 1
                continue

            if ch == "[":
                j = i + 1
                if j < n and literal[j] in "\"'":
                    quote = literal[j]
                    k = j + 1
                    while k < n and literal[k] != quote:
                        k += 1
                    if k + 1 < n and literal[k + 1] == "]":
                        key = literal[j + 1:k]
                        i = k + 2
                    else:
                        i += 1
                        continue
                else:
                    i += 1
                    continue
            elif ch.isalpha() or ch == "_":
                j = i
                while j < n and (literal[j].isalnum() or literal[j] == "_"):
                    j += 1
                key = literal[i:j]
                i = j
            else:
                i += 1
                continue

            j = i
            while j < n and literal[j] in " \t\r\n":
                j += 1
            if j >= n or literal[j] != "=":
                continue
            i = j + 1

            j = i
            while j < n and literal[j] in " \t\r\n":
                j += 1
            if j >= n:
                continue

            if literal.startswith("function", j):
                add(key, KIND_FUNCTION)
                end_pos = self._find_function_end(literal, j)
                i = end_pos if end_pos is not None else n
            elif literal[j] == "{":
                add(key, KIND_CLASS)
                end_pos = self._table_literal_end(literal, j)
                self._scan_table_literal(f"{table}.{key}", literal[j + 1:end_pos], tables)
                i = end_pos + 1
            else:
                add(key, KIND_VARIABLE)
                i = self._skip_expr(literal, j)

    @staticmethod
    def _table_literal_end(text: str, brace_index: int) -> int:
        """Индекс закрывающей `}` для открывающей по `brace_index` — с учётом
        вложенных `{ }` и строк."""
        depth = 0
        in_string = None
        i = brace_index
        n = len(text)
        while i < n:
            ch = text[i]
            if in_string is not None:
                if ch == "\\":
                    i += 2
                    continue
                if ch == in_string:
                    in_string = None
            elif ch in "\"'":
                in_string = ch
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return i
            i += 1
        return n

    @staticmethod
    def _skip_expr(text: str, start: int) -> int:
        """Пропускает выражение-значение поля таблицы до следующей запятой
        верхнего уровня (с учётом строк и вложенных `{ }`)."""
        depth = 0
        in_string = None
        i = start
        n = len(text)
        while i < n:
            ch = text[i]
            if in_string is not None:
                if ch == "\\":
                    i += 2
                    continue
                if ch == in_string:
                    in_string = None
            elif ch in "\"'":
                in_string = ch
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth < 0:
                    return i + 1
            elif ch == "," and depth == 0:
                return i + 1
            i += 1
        return n

    @staticmethod
    def _find_function_end(text: str, start: int) -> int | None:
        """Индекс за закрывающим `end` анонимной `function`, начинающейся на
        `start`, — с учётом вложенных `function ... end`."""
        depth = 0
        i = start
        n = len(text)
        while i < n:
            if text.startswith("function", i) and not (
                i > 0 and (text[i - 1].isalnum() or text[i - 1] == "_")
            ):
                depth += 1
                i += 8
                continue
            if text.startswith("end", i) and not (
                i > 0 and (text[i - 1].isalnum() or text[i - 1] == "_")
            ):
                depth -= 1
                if depth == 0:
                    return i + 3
                i += 3
                continue
            i += 1
        return None

    @staticmethod
    def _strip_comments_and_strings(text: str) -> str:
        """Возвращает текст без комментариев (`--` и `--[[ ... ]]`) и с
        пустыми телами строк — чтобы объявления таблиц/псевдонимов не находились
        внутри комментариев и строк."""
        result: list[str] = []
        i, n = 0, len(text)
        while i < n:
            ch = text[i]
            if ch == "-" and i + 1 < n and text[i + 1] == "-":
                if i + 2 < n and text[i + 2] == "[":
                    level = 0
                    k = i + 3
                    while k < n and text[k] == "=":
                        level += 1
                        k += 1
                    close = "]" + "=" * level + "]"
                    idx = text.find(close, k)
                    i = n if idx == -1 else idx + len(close)
                else:
                    nl = text.find("\n", i)
                    i = n if nl == -1 else nl + 1
                continue
            if ch in "\"'":
                quote = ch
                result.append(ch)
                i += 1
                while i < n:
                    if text[i] == "\\" and i + 1 < n:
                        result.append("  ")
                        i += 2
                        continue
                    if text[i] == quote:
                        result.append(ch)
                        i += 1
                        break
                    result.append(" ")
                    i += 1
                continue
            result.append(ch)
            i += 1
        return "".join(result)

    def _update_completer(self, force: bool) -> None:
        prefix = self._completion_prefix()
        member_of = self._member_context(len(prefix))
        items = self._completion_items(member_of)
        # Слово, которое пользователь только что печатает, само попадает в
        # документ ещё до завершения ввода — без этого фильтра оно оказалось
        # бы в списке кандидатов наравне с "myVar"/"myFunc" и, будучи точным
        # совпадением с префиксом, сортировалось бы первым, из-за чего Enter
        # молча "дополнял" бы слово само в себя.
        items = sorted(
            (item for item in items if item.name.lower() != prefix.lower()),
            key=lambda item: item.name.lower(),
        )

        # В контексте члена таблицы (`math.`) попап показывается и при пустом
        # префиксе — сразу после точки/двоеточия. Порог длины префикса
        # действует только на обычное автодополнение без члена.
        if member_of is None and not force and len(prefix) < MIN_COMPLETION_PREFIX_LENGTH:
            self._completer.popup().hide()
            return

        self._completer_model.clear()
        for item in items:
            row = QStandardItem(item.name)
            row.setData(item.name, Qt.ItemDataRole.EditRole)
            row.setIcon(icon_for_kind(item.kind))
            row.setData(item.kind, KIND_ROLE)
            self._completer_model.appendRow(row)

        self._completer.setCompletionPrefix(prefix)

        matches = self._completer.completionCount()
        if matches == 0 or (matches == 1 and self._completer.currentCompletion() == prefix):
            self._completer.popup().hide()
            return

        self._completer.popup().setCurrentIndex(self._completer.completionModel().index(0, 0))
        rect = self.cursorRect()
        rect.setWidth(
            self._completer.popup().sizeHintForColumn(0)
            + self._completer.popup().verticalScrollBar().sizeHint().width()
            + KIND_COLUMN_WIDTH
        )
        self._completer.complete(rect)

    def _insert_completion(self, completion: str) -> None:
        cursor = self.textCursor()
        prefix_length = len(self._completer.completionPrefix())
        cursor.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor, prefix_length)
        cursor.insertText(completion)
        self.setTextCursor(cursor)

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

    # ---- авто-закрытие скобок/кавычек ----
    @staticmethod
    def _char_at(doc, position: int) -> str:
        if position < 0 or position >= doc.characterCount():
            return ""
        return str(doc.characterAt(position))

    def _handle_typed_char(self, event) -> bool:
        """Обрабатывает автозакрытие при вводе печатного символа.
        Возвращает True, если символ обработан и обычная вставка не нужна."""
        if event.modifiers() & (
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.AltModifier
            | Qt.KeyboardModifier.MetaModifier
        ):
            return False
        text = event.text()
        if not text or len(text) != 1:
            return False
        ch = text[0]
        if ch in OPEN_TO_CLOSE:
            self._auto_close_pair(ch)
            return True
        if ch in (")", "]", "}"):
            return self._skip_over_closing(ch)
        if ch in ("'", '"'):
            self._auto_close_quote(ch)
            return True
        return False

    def _auto_close_pair(self, open_ch: str) -> None:
        close_ch = OPEN_TO_CLOSE[open_ch]
        cursor = self.textCursor()
        self._completer.popup().hide()
        if cursor.hasSelection():
            start = cursor.selectionStart()
            end = cursor.selectionEnd()
            cursor.beginEditBlock()
            cursor.setPosition(end)
            cursor.insertText(close_ch)
            cursor.setPosition(start)
            cursor.insertText(open_ch)
            cursor.setPosition(start + 1)
            cursor.setPosition(end + 1, QTextCursor.MoveMode.KeepAnchor)
            cursor.endEditBlock()
        else:
            cursor.insertText(open_ch + close_ch)
            cursor.movePosition(QTextCursor.MoveOperation.Left)
        self.setTextCursor(cursor)

    def _skip_over_closing(self, close_ch: str) -> bool:
        """Если курсор стоит прямо перед уже вставленным автозакрытием —
        не дублировать символ, а перешагнуть через него."""
        cursor = self.textCursor()
        if cursor.hasSelection():
            return False
        if self._char_at(self.document(), cursor.position()) == close_ch:
            cursor.movePosition(QTextCursor.MoveOperation.Right)
            self.setTextCursor(cursor)
            return True
        return False

    def _auto_close_quote(self, quote: str) -> None:
        cursor = self.textCursor()
        self._completer.popup().hide()
        if cursor.hasSelection():
            start = cursor.selectionStart()
            end = cursor.selectionEnd()
            cursor.beginEditBlock()
            cursor.setPosition(end)
            cursor.insertText(quote)
            cursor.setPosition(start)
            cursor.insertText(quote)
            cursor.setPosition(start + 1)
            cursor.setPosition(end + 1, QTextCursor.MoveMode.KeepAnchor)
            cursor.endEditBlock()
            self.setTextCursor(cursor)
            return
        position = cursor.position()
        doc = self.document()
        next_char = self._char_at(doc, position)
        if next_char == quote:
            # Пользователь печатает закрывающую кавычку сам — просто перешагиваем.
            cursor.movePosition(QTextCursor.MoveOperation.Right)
            self.setTextCursor(cursor)
            return
        prev_char = self._char_at(doc, position - 1)
        if prev_char and (prev_char.isalnum() or prev_char == "_"):
            # После идентификатора кавычка — явное закрытие строки, пара не нужна.
            cursor.insertText(quote)
            self.setTextCursor(cursor)
            return
        cursor.insertText(quote + quote)
        cursor.movePosition(QTextCursor.MoveOperation.Left)
        self.setTextCursor(cursor)

    # ---- Enter: `end` после объявления функции ----
    def _handle_enter(self) -> None:
        cursor = self.textCursor()
        if cursor.hasSelection():
            self._insert_new_line_with_indent()
            return
        line_text = cursor.block().text()
        indent = line_text[: len(line_text) - len(line_text.lstrip(" "))]
        if FUNCTION_LINE_PATTERN.match(line_text):
            cursor.beginEditBlock()
            cursor.insertText("\n" + indent + " " * self.TAB_WIDTH_SPACES)
            body_position = cursor.position()
            cursor.insertText("\n" + indent + "end")
            cursor.endEditBlock()
            cursor.setPosition(body_position)
            self.setTextCursor(cursor)
        else:
            self._insert_new_line_with_indent()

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
