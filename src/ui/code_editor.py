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
    QTextDocument,
)
from PyQt6.QtWidgets import (
    QCompleter,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTextEdit,
    QWidget,
)

from src.i18n import t
from src.ui.app_icons import app_icon
from src.ui.lua import completion_stats
from src.ui.lua.lua_completion import (
    IDE_ONLY_FUNCTIONS,
    KIND_CLASS,
    KIND_FUNCTION,
    KIND_VARIABLE,
    MEMBER_COMPLETIONS,
    STATIC_COMPLETIONS,
    CompletionItem,
)
from src.ui.lua.lua_completion_delegate import (
    KIND_COLUMN_WIDTH,
    KIND_ROLE,
    USAGE_FREQUENT,
    USAGE_RARE,
    USAGE_ROLE,
    CompletionItemDelegate,
    icon_for_kind,
)

CURRENT_LINE_BACKGROUND = QColor("#2A2E38")

# Цвета подсветки найденных совпадений при поиске (как в консоли).
SEARCH_CURRENT_BG = "#2E5395"
SEARCH_OTHER_BG = "#3A4468"

# Подсветка ВСЕХ вхождений слова под курсором/выделенного слова (как в
# VS Code): подсвечиваются все места, где встречается тот же идентификатор —
# так видно, где ещё используется переменная или функция, не выделяя их
# настоящим выделением (оно в документе всегда одно).
OCCURRENCE_BACKGROUND = QColor(87, 87, 87, 140)

# Сколько вхождений максимум подсвечивать: на огромном файле слово вроде
# `x` встречается сотни раз, и рисовать их все бессмысленно (и медленно).
MAX_OCCURRENCE_HIGHLIGHTS = 500

# Слово короче двух символов не подсвечивается: одиночные буквы встречаются
# почти в каждой строке и подсветка превращалась бы в сплошной фон.
MIN_OCCURRENCE_LENGTH = 2

# Мультикурсор (Alt+ЛКМ) / блочное выделение (Alt+СКМ): цвет реального
# выделения (когда у доп. курсора есть диапазон текста) и цвет-имитация
# самого курсора (QPlainTextEdit умеет мигать только ОДНИМ, "родным",
# кареткой — для остальных курсоров подсвечивается один соседний символ,
# см. `_cursor_list_to_selections`).
MULTI_CURSOR_SELECTION_BG = "#2E5395"
MULTI_CURSOR_CARET_BG = "#8AB4F8"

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


def _long_bracket_close(text: str, open_index: int) -> str | None:
    """Закрывающая скобка длинной скобки, чья открывающая `[` стоит на
    `open_index`, иначе None — в частности, для `--[note]`, где после `[` нет
    ни `[`, ни `=`: это обычный однострочный комментарий, а не начало длинного
    (та же логика, что в `src.lua.libraries._long_bracket_close`)."""
    if text[open_index : open_index + 1] != "[":
        return None
    k = open_index + 1
    while k < len(text) and text[k] == "=":
        k += 1
    if text[k : k + 1] == "[":
        return "]" + "=" * (k - open_index - 1) + "]"
    return None


def _skip_long_string(text: str, start: int) -> int:
    """Индекс за концом длинной строки `[[...]]`/`[=[...]=]` с открывающей
    скобкой на `start`."""
    close = _long_bracket_close(text, start)
    end = text.find(close, start + 2)
    return len(text) if end == -1 else end + len(close)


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
    подсветка текущей строки, табуляция/авто-отступ табами и зум шрифта.
    """

    # Ширина табуляции в «пробельных» единицах (таб-стоп и Backtab для
    # строк, отступленных пробелами); сам Tab вставляет TAB_CHAR.
    TAB_WIDTH_SPACES = 4
    TAB_CHAR = "\t"
    DEFAULT_FONT_SIZE = 11
    MIN_FONT_SIZE = 6
    MAX_FONT_SIZE = 48
    # Шаг зум-виджета в тулбаре EditorDock (кнопки −/+) — в процентах, как у
    # ScreenWidget.ZOOM_STEP. Сам зум при этом по-прежнему хранится как pt
    # шрифта (см. _set_font_size): 100% == DEFAULT_FONT_SIZE.
    ZOOM_PERCENT_STEP = 25

    # Излучается при открытии/закрытии строки поиска — чтобы кнопка «Поиск»
    # в доке оставалась синхронизированной с Ctrl+F.
    searchVisibilityChanged = pyqtSignal(bool)
    # Текущий зум в процентах (100 == DEFAULT_FONT_SIZE) — при любом
    # изменении размера шрифта, будь то Ctrl+колесо/Ctrl+±/Ctrl+0 или
    # кнопки зум-виджета в тулбаре. Дублирует ScreenWidget.zoomChanged у
    # экрана монитора для того же виджета в EditorDock.
    zoomChanged = pyqtSignal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)

        font = QFont("Consolas")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(self.DEFAULT_FONT_SIZE)
        self.setFont(font)
        # Авторитетное значение зума в процентах для зум-виджета в тулбаре —
        # НЕ то же самое, что `round(pointSize / DEFAULT_FONT_SIZE * 100)`
        # (см. _set_font_size/step_zoom_percent): целочисленный pt шрифта не
        # может точно представить каждый процент, и если каждый клик кнопки
        # виджета брать «текущий процент, округлённый от pt» как базу для
        # следующего +25, ошибка округления накапливается за несколько
        # кликов подряд. Здесь же хранится независимое от pt значение,
        # которое кнопки двигают ровно на 25 без дрейфа (как ScreenWidget._zoom
        # у экрана монитора) — а Ctrl+колесо/Ctrl+±/Ctrl+0 (шаг 1pt) просто
        # пересчитывают его обратно из итогового pt, оставаясь «плавными».
        self._zoom_percent = 100.0
        # WidgetWidth — перенос по ширине текущего поля редактора
        # (viewport), а не бесконечная строка вбок: непомещающиеся символы
        # переносятся визуально на следующую строку без выдачи им отдельного
        # номера строки (line_number_area рисует номер один раз на блок
        # QTextBlock — Qt сам растягивает высоту блока под все перенесённые
        # визуальные строки, см. paint_line_numbers).
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self._update_tab_stop_distance()

        self._line_number_area = LineNumberArea(self)
        self.blockCountChanged.connect(self._update_viewport_margins)
        self.updateRequest.connect(self._update_line_number_area)
        self.cursorPositionChanged.connect(self._on_cursor_position_changed)
        # Подсветка вхождений слова под курсором обновляется и при простом
        # перетаскивании выделения (курсор при этом не двигается —
        # cursorPositionChanged не придёт).
        self.selectionChanged.connect(self._on_cursor_position_changed)

        self._search_selections: list[QTextEdit.ExtraSelection] = []
        self._occurrence_selections: list[QTextEdit.ExtraSelection] = []
        self._matches: list[tuple[int, int]] = []
        self._match_index = -1

        # Мультикурсор: доп. курсоры, ДОПОЛНИТЕЛЬНО к обычному self.textCursor()
        # (тот всегда остаётся "основным" и не дублируется в этом списке).
        # Пустой список -- обычный однокурсорный режим (по умолчанию).
        self._extra_cursors: list[QTextCursor] = []
        # Блочное (Alt+СКМ) выделение в процессе перетаскивания: точка старта
        # и предпросмотр (список QTextCursor с диапазонами по столбцам,
        # ещё не зафиксированный в _extra_cursors) -- см. mouse*Event ниже.
        self._box_select_start: QTextCursor | None = None
        self._box_select_preview: list[QTextCursor] = []

        self._build_search_bar()
        self.textChanged.connect(self._on_text_changed)

        self._update_viewport_margins()
        self._on_cursor_position_changed()

        self._completer_model = QStandardItemModel(self)
        self._completer = QCompleter(self)
        self._completer.setModel(self._completer_model)
        self._completer.setWidget(self)
        self._completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.activated.connect(self._insert_completion)

        # Ссылки на popup/делегат держим на self — иначе, поскольку сам
        # QCompleter не создаёт себе постоянного Qt-родителя для popup,
        # локальная переменная `popup` (и созданный для неё делегат) была бы
        # единственным владельцем на Python-стороне и уничтожалась бы сборщиком
        # мусора сразу по выходу из __init__. QCompleter в этом случае молча
        # создаёт НОВЫЙ popup со стандартным делегатом при следующем же
        # обращении к `.popup()` — так что и цветные иконки категорий, и
        # значки частоты использования (см. `completion_stats`) переставали
        # применяться сразу после конструктора, хотя код их выставлял верно.
        popup = self._completer.popup()
        self._completer_popup = popup
        self._completion_delegate = CompletionItemDelegate(popup)
        popup.setItemDelegate(self._completion_delegate)
        popup.setIconSize(QSize(16, 16))
        popup.setStyleSheet(
            "QListView { background-color: #1B1E28; color: #C9CDD6; border: 1px solid #3A3D52; "
            "outline: none; padding: 2px; }"
            "QListView::item { border: none; padding: 0px; }"
            "QListView::item:selected { background-color: #3A3D52; }"
        )

        self._library_functions: set[str] = set()
        # `include(...)` реально доступна только внутри файлов библиотек
        # (см. Simulator._on_lua_include) — в обычном файле проекта её
        # вызов упал бы как nil-глобаль, поэтому и в автонаборе она не
        # должна появляться вне файла библиотеки.
        self._is_library_file = False
        # Объект (`math`, `screen`, ...), для членов которого сейчас показан
        # попап автодополнения — запоминается в `_update_completer` и
        # используется в `_insert_completion`, чтобы записать статистику
        # использования именно под этим объектом (см. `completion_stats`).
        self._completion_member_of: str | None = None

    def set_library_functions(self, names: list[str]) -> None:
        """Имена функций включённых библиотек — предлагаются в автонаборе
        как функции, не попадая при этом в текст файла."""
        self._library_functions = set(names)

    def set_library_file_context(self, is_library_file: bool) -> None:
        """Сообщает редактору, что сейчас открыт файл БИБЛИОТЕКИ (а не файл
        проекта) — влияет на то, предлагается ли `include(...)` в автонаборе."""
        self._is_library_file = is_library_file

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
    def _on_cursor_position_changed(self) -> None:
        """Курсор или выделение изменились: пересчитываем вхождения слова
        под курсором и перерисовываем всю группу доп. подсветок (текущая
        строка, поиск, мультикурсор, вхождения)."""
        self._update_occurrence_highlights()
        self._apply_extra_selections()

    def _occurrence_needle(self) -> str:
        """Текст, вхождения которого подсвечивать: выделенный фрагмент, если
        он выделен, иначе слово под курсором. Пустая строка — подсвечивать
        нечего."""
        cursor = self.textCursor()
        if cursor.hasSelection():
            text = cursor.selectedText()
        else:
            word = QTextCursor(cursor)
            word.movePosition(QTextCursor.MoveOperation.StartOfWord)
            word.movePosition(QTextCursor.MoveOperation.EndOfWord, QTextCursor.MoveMode.KeepAnchor)
            text = word.selectedText()
        if len(text) < MIN_OCCURRENCE_LENGTH or len(text) > 100:
            return ""
        # Внутри выделения перевод строки приходит как U+2029 — по такому
        # фрагменту искать бессмысленно (и он не бывает «именем»).
        if "\n" in text or "\r" in text or "\u2029" in text:
            return ""
        if not text.strip():
            return ""
        return text

    def _update_occurrence_highlights(self) -> None:
        """Подсвечивает все вхождения слова под курсором (или выделенного
        слова) — как в VS Code. Настоящее выделение пропускается: его рисует
        сам Qt цветом выделения, поверх него серая плашка только мешала бы.
        Для имён проверяются границы слова, чтобы `cid` не подсвечивался
        внутри `selectedTargetID`."""
        needle = self._occurrence_needle()
        if not needle:
            self._occurrence_selections = []
            return
        document = self.document()
        whole_word = IDENTIFIER_PATTERN.fullmatch(needle) is not None
        current = self.textCursor()
        current_start, current_end = current.selectionStart(), current.selectionEnd()
        selections: list[QTextEdit.ExtraSelection] = []
        position = 0
        while len(selections) < MAX_OCCURRENCE_HIGHLIGHTS:
            # FindCaseSensitively — иначе `cid` подсвечивался бы и в `CID`.
            found = document.find(needle, position, QTextDocument.FindFlag.FindCaseSensitively)
            if found.isNull():
                break
            start, end = found.selectionStart(), found.selectionEnd()
            position = start + 1
            if start == current_start and end == current_end:
                continue
            if whole_word and not (
                self._is_identifier_boundary(start - 1) and self._is_identifier_boundary(end)
            ):
                continue
            extra = QTextEdit.ExtraSelection()
            occurrence = QTextCursor(document)
            occurrence.setPosition(start)
            occurrence.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            extra.cursor = occurrence
            extra.format.setBackground(OCCURRENCE_BACKGROUND)
            selections.append(extra)
        self._occurrence_selections = selections

    @staticmethod
    def _is_identifier_char(char: str) -> bool:
        return bool(char) and (char.isalnum() or char == "_")

    def _is_identifier_boundary(self, position: int) -> bool:
        """True, если в позиции `position` НЕ продолжается идентификатор
        (в том числе когда позиция за пределами документа)."""
        return not self._is_identifier_char(self.document().characterAt(position))

    def _apply_extra_selections(self) -> None:
        """Выставляет подсветку текущей строки вместе с подсветкой совпадений
        поиска, вхождений слова под курсором и мультикурсора/блочного
        выделения — они не должны затирать друг друга (все идут в один список
        `setExtraSelections`)."""
        selections = [self._current_line_selection()] + self._search_selections
        selections += self._occurrence_selections
        selections += self._cursor_list_to_selections(self._extra_cursors)
        if self._box_select_preview:
            selections += self._cursor_list_to_selections(self._box_select_preview)
        self.setExtraSelections(selections)

    def _cursor_list_to_selections(self, cursors: list[QTextCursor]) -> list[QTextEdit.ExtraSelection]:
        """Доп. курсоры/выделения -> `ExtraSelection` для рендера. Реальное
        выделение (блочное/box-select) красится цветом обычного выделения;
        для курсора без выделения (обычный доп. курсор от Alt+ЛКМ) рисуется
        имитация каретки — подсветка одного соседнего символа, т.к. Qt не
        умеет мигать больше чем одним "родным" курсором в QPlainTextEdit."""
        selections = []
        for cursor in cursors:
            extra = QTextEdit.ExtraSelection()
            if cursor.hasSelection():
                extra.cursor = cursor
                extra.format.setBackground(QColor(MULTI_CURSOR_SELECTION_BG))
            else:
                caret_cursor = QTextCursor(cursor)
                block_text = caret_cursor.block().text()
                col = caret_cursor.positionInBlock()
                if col < len(block_text):
                    caret_cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor)
                elif col > 0:
                    caret_cursor.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor)
                extra.cursor = caret_cursor
                extra.format.setBackground(QColor(MULTI_CURSOR_CARET_BG))
            selections.append(extra)
        return selections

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

    # ---- мультикурсор (Alt+ЛКМ) / блочное выделение (Alt+СКМ) ----
    def mousePressEvent(self, event) -> None:
        alt = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        if alt and event.button() == Qt.MouseButton.LeftButton:
            self._completer.popup().hide()
            self._toggle_extra_cursor_at(event.pos())
            event.accept()
            return
        if alt and event.button() == Qt.MouseButton.MiddleButton:
            self._completer.popup().hide()
            self._box_select_start = self.cursorForPosition(event.pos())
            self._box_select_preview = []
            event.accept()
            return
        if not alt and self._extra_cursors:
            self._clear_extra_cursors()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._box_select_start is not None and (event.buttons() & Qt.MouseButton.MiddleButton):
            current = self.cursorForPosition(event.pos())
            self._box_select_preview = self._column_cursors(self._box_select_start, current)
            self._apply_extra_selections()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._box_select_start is not None and event.button() == Qt.MouseButton.MiddleButton:
            current = self.cursorForPosition(event.pos())
            columns = self._column_cursors(self._box_select_start, current)
            self._box_select_start = None
            self._box_select_preview = []
            if columns:
                *extras, primary = columns
                self._extra_cursors = extras
                self.setTextCursor(primary)
            else:
                self._apply_extra_selections()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _column_cursors(self, anchor_cursor: QTextCursor, current_cursor: QTextCursor) -> list[QTextCursor]:
        """Один `QTextCursor` на строку между `anchor_cursor` и `current_cursor`
        (включительно), с выделением по одинаковому диапазону столбцов
        (позиция-в-блоке). Короткие строки, не дотягивающие до столбца,
        получают курсор без выделения в конце своего текста (как в VSCode:
        колонка "не растягивает" короткие строки лишними пробелами)."""
        anchor_block = anchor_cursor.block()
        current_block = current_cursor.block()
        low_col, high_col = sorted((anchor_cursor.positionInBlock(), current_cursor.positionInBlock()))
        start_num = min(anchor_block.blockNumber(), current_block.blockNumber())
        end_num = max(anchor_block.blockNumber(), current_block.blockNumber())

        cursors = []
        doc = self.document()
        block = doc.findBlockByNumber(start_num)
        for _ in range(start_num, end_num + 1):
            line_len = len(block.text())
            col_a = min(low_col, line_len)
            col_b = min(high_col, line_len)
            cursor = QTextCursor(doc)
            cursor.setPosition(block.position() + col_a)
            if col_b > col_a:
                cursor.setPosition(block.position() + col_b, QTextCursor.MoveMode.KeepAnchor)
            cursors.append(cursor)
            block = block.next()
        return cursors

    def _toggle_extra_cursor_at(self, pos) -> None:
        """Alt+ЛКМ: добавляет курсор в позиции клика (текущий self.textCursor()
        становится ещё одним доп. курсором, как в VSCode); повторный Alt+ЛКМ
        точно на уже существующем доп. курсоре без выделения снимает его."""
        clicked = self.cursorForPosition(pos)
        clicked.clearSelection()
        position = clicked.position()

        for index, extra in enumerate(self._extra_cursors):
            if not extra.hasSelection() and extra.position() == position:
                del self._extra_cursors[index]
                self._apply_extra_selections()
                return

        primary = self.textCursor()
        if primary.position() == position:
            return

        self._extra_cursors.append(QTextCursor(primary))
        self.setTextCursor(clicked)

    def _clear_extra_cursors(self) -> None:
        if not self._extra_cursors:
            return
        self._extra_cursors = []
        self._apply_extra_selections()

    def _handle_multi_cursor_key(self, event) -> bool:
        """Применяет клавишу сразу ко всем курсорам (основному + доп.), пока
        активен мультикурсор/блочное выделение. Возвращает `True`, если
        клавиша обработана (обычный keyPressEvent на этом останавливается).
        Любая клавиша вне явно поддержанного набора (стрелки, Ctrl-комбинации
        и т.п.) выходит из режима мультикурсора и возвращает `False` — иначе
        доп. курсоры остались бы висеть на устаревших позициях после
        операции, которая их не учла."""
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self._clear_extra_cursors()
            return True

        ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        alt = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        meta = bool(event.modifiers() & Qt.KeyboardModifier.MetaModifier)
        plain = not (ctrl or alt or meta)

        if key == Qt.Key.Key_Backspace and plain:
            self._apply_to_all_cursors(self._delete_backward_for_cursor)
            return True
        if key == Qt.Key.Key_Delete and plain:
            self._apply_to_all_cursors(self._delete_forward_for_cursor)
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and plain:
            self._apply_to_all_cursors(lambda c: c.insertText("\n"))
            return True
        if key == Qt.Key.Key_Tab and plain:
            self._apply_to_all_cursors(lambda c: c.insertText(self.TAB_CHAR))
            return True

        text = event.text()
        if text and len(text) == 1 and text.isprintable() and not (ctrl or meta):
            self._apply_to_all_cursors(lambda c: c.insertText(text))
            return True

        self._clear_extra_cursors()
        return False

    def _apply_to_all_cursors(self, apply_fn) -> None:
        """Применяет `apply_fn(cursor)` (мутирует документ через `cursor`)
        сразу к основному курсору и всем `self._extra_cursors`, одной
        отменяемой операцией. Курсоры обрабатываются справа налево (по
        позиции конца выделения/каретки), чтобы правка более ранней (левой)
        позиции не сдвигала ещё не обработанные, более поздние."""
        primary = self.textCursor()
        all_cursors = [primary, *self._extra_cursors]
        order = sorted(
            range(len(all_cursors)),
            key=lambda i: all_cursors[i].selectionEnd() if all_cursors[i].hasSelection() else all_cursors[i].position(),
            reverse=True,
        )

        doc = self.document()
        edit_cursor = QTextCursor(doc)
        edit_cursor.beginEditBlock()

        results: dict[int, QTextCursor] = {}
        for index in order:
            source = all_cursors[index]
            local = QTextCursor(doc)
            if source.hasSelection():
                local.setPosition(source.selectionStart())
                local.setPosition(source.selectionEnd(), QTextCursor.MoveMode.KeepAnchor)
            else:
                local.setPosition(source.position())
            apply_fn(local)
            local.clearSelection()
            results[index] = local

        edit_cursor.endEditBlock()

        self._extra_cursors = [results[i] for i in range(1, len(all_cursors))]
        self.setTextCursor(results[0])

    @staticmethod
    def _delete_backward_for_cursor(cursor: QTextCursor) -> None:
        if cursor.hasSelection():
            cursor.removeSelectedText()
        else:
            cursor.deletePreviousChar()

    @staticmethod
    def _delete_forward_for_cursor(cursor: QTextCursor) -> None:
        if cursor.hasSelection():
            cursor.removeSelectedText()
        else:
            cursor.deleteChar()

    # ---- комментирование (Ctrl+/) ----
    def _toggle_line_comment(self) -> None:
        """Ctrl+/ — комментирует/раскомментирует Lua-строки (`--`) текущей
        строки или всех строк, затронутых выделением (диапазон блоков — как
        у Tab/Shift+Tab, см. `_indent_selection`). Пустые строки внутри
        выделения пропускаются (не получают `--` и не влияют на решение
        комментировать/раскомментировать остальные)."""
        cursor = self.textCursor()
        doc = self.document()
        start_block_num = doc.findBlock(cursor.selectionStart()).blockNumber()
        end_block_num = doc.findBlock(cursor.selectionEnd()).blockNumber()
        if cursor.hasSelection():
            end_block_at_pos = doc.findBlock(cursor.selectionEnd())
            if end_block_at_pos.position() == cursor.selectionEnd() and end_block_num > start_block_num:
                end_block_num -= 1

        blocks = []
        block = doc.findBlockByNumber(start_block_num)
        for _ in range(start_block_num, end_block_num + 1):
            blocks.append(block)
            block = block.next()

        non_blank = [b for b in blocks if b.text().strip()] or blocks
        should_comment = any(not b.text().lstrip().startswith("--") for b in non_blank)

        cursor.beginEditBlock()
        for b in blocks:
            text = b.text()
            if not text.strip():
                continue
            stripped = text.lstrip(" \t")
            indent_len = len(text) - len(stripped)
            line_cursor = QTextCursor(b)
            if should_comment:
                # Смешанное выделение (часть строк уже закомментирована) —
                # комментируем только ещё не закомментированные, остальные
                # не трогаем (как в VSCode), а не дублируем "--".
                if stripped.startswith("--"):
                    continue
                line_cursor.setPosition(b.position() + indent_len)
                line_cursor.insertText("-- ")
            elif stripped.startswith("--"):
                remove_len = 3 if stripped.startswith("-- ") else 2
                line_cursor.setPosition(b.position() + indent_len)
                line_cursor.setPosition(b.position() + indent_len + remove_len, QTextCursor.MoveMode.KeepAnchor)
                line_cursor.removeSelectedText()
        cursor.endEditBlock()

    # ---- перемещение строки (Alt+Вверх/Вниз) ----
    def _move_current_line(self, direction: int) -> None:
        """Alt+Вверх (`direction=-1`) / Alt+Вниз (`direction=+1`) — двигает
        текущую строку (или все строки текущего выделения) на одну строку
        вверх/вниз, меняя местами с соседней. Курсор/выделение остаются на
        том же символьном смещении от начала строки после перемещения."""
        cursor = self.textCursor()
        doc = self.document()
        start_block_num = doc.findBlock(cursor.selectionStart()).blockNumber()
        end_block_num = doc.findBlock(cursor.selectionEnd()).blockNumber()
        if cursor.hasSelection():
            end_block_at_pos = doc.findBlock(cursor.selectionEnd())
            if end_block_at_pos.position() == cursor.selectionEnd() and end_block_num > start_block_num:
                end_block_num -= 1

        if direction < 0 and start_block_num == 0:
            return
        if direction > 0 and end_block_num >= doc.blockCount() - 1:
            return

        start_offset = cursor.selectionStart() - doc.findBlockByNumber(start_block_num).position()
        end_offset = cursor.selectionEnd() - doc.findBlockByNumber(end_block_num).position()
        had_selection = cursor.hasSelection()

        moved_lines = []
        block = doc.findBlockByNumber(start_block_num)
        for _ in range(start_block_num, end_block_num + 1):
            moved_lines.append(block.text())
            block = block.next()

        edit_cursor = QTextCursor(doc)
        edit_cursor.beginEditBlock()
        if direction < 0:
            neighbor_num = start_block_num - 1
            neighbor_text = doc.findBlockByNumber(neighbor_num).text()
            span = QTextCursor(doc)
            span.setPosition(doc.findBlockByNumber(neighbor_num).position())
            end_block = doc.findBlockByNumber(end_block_num)
            span.setPosition(end_block.position() + len(end_block.text()), QTextCursor.MoveMode.KeepAnchor)
            span.insertText("\n".join([*moved_lines, neighbor_text]))
            new_start_num = neighbor_num
        else:
            neighbor_num = end_block_num + 1
            neighbor_block = doc.findBlockByNumber(neighbor_num)
            neighbor_text = neighbor_block.text()
            span = QTextCursor(doc)
            span.setPosition(doc.findBlockByNumber(start_block_num).position())
            span.setPosition(neighbor_block.position() + len(neighbor_text), QTextCursor.MoveMode.KeepAnchor)
            span.insertText("\n".join([neighbor_text, *moved_lines]))
            new_start_num = start_block_num + 1
        edit_cursor.endEditBlock()

        new_start_block = doc.findBlockByNumber(new_start_num)
        new_end_block = doc.findBlockByNumber(new_start_num + (end_block_num - start_block_num))
        new_cursor = QTextCursor(doc)
        if had_selection:
            new_cursor.setPosition(new_start_block.position() + min(start_offset, len(new_start_block.text())))
            new_cursor.setPosition(
                new_end_block.position() + min(end_offset, len(new_end_block.text())),
                QTextCursor.MoveMode.KeepAnchor,
            )
        else:
            new_cursor.setPosition(new_start_block.position() + min(end_offset, len(new_start_block.text())))
        self.setTextCursor(new_cursor)

    # ---- публичные действия для настраиваемых горячих клавиш ----
    def toggle_line_comment(self) -> None:
        self._toggle_line_comment()

    def move_line_up(self) -> None:
        self._move_current_line(-1)

    def move_line_down(self) -> None:
        self._move_current_line(1)

    def _line_range(self):
        cursor = self.textCursor()
        doc = self.document()
        start_num = doc.findBlock(cursor.selectionStart()).blockNumber()
        end_num = doc.findBlock(cursor.selectionEnd()).blockNumber()
        if cursor.hasSelection():
            end_block_at_pos = doc.findBlock(cursor.selectionEnd())
            if end_block_at_pos.position() == cursor.selectionEnd() and end_num > start_num:
                end_num -= 1
        start_block = doc.findBlockByNumber(start_num)
        end_block = doc.findBlockByNumber(end_num)
        start_offset = cursor.selectionStart() - start_block.position()
        end_offset = cursor.selectionEnd() - end_block.position()
        lines = []
        block = start_block
        for _ in range(start_num, end_num + 1):
            lines.append(block.text())
            block = block.next()
        return cursor, doc, start_num, end_num, start_block, end_block, start_offset, end_offset, lines

    def _restore_line_selection(self, doc, start_num, end_num, start_offset, end_offset, had_selection):
        start_block = doc.findBlockByNumber(start_num)
        end_block = doc.findBlockByNumber(end_num)
        new_cursor = QTextCursor(doc)
        if had_selection:
            new_cursor.setPosition(start_block.position() + min(start_offset, len(start_block.text())))
            new_cursor.setPosition(
                end_block.position() + min(end_offset, len(end_block.text())),
                QTextCursor.MoveMode.KeepAnchor,
            )
        else:
            new_cursor.setPosition(start_block.position() + min(start_offset, len(start_block.text())))
        self.setTextCursor(new_cursor)

    def duplicate_line_down(self) -> None:
        cursor, doc, start_num, end_num, start_block, end_block, start_offset, end_offset, lines = self._line_range()
        had_selection = cursor.hasSelection()
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        edit.setPosition(end_block.position() + len(end_block.text()))
        edit.insertText("\n" + "\n".join(lines))
        edit.endEditBlock()
        new_start_num = end_num + 1
        new_end_num = new_start_num + (end_num - start_num)
        self._restore_line_selection(doc, new_start_num, new_end_num, start_offset, end_offset, had_selection)

    def duplicate_line_up(self) -> None:
        cursor, doc, start_num, end_num, start_block, end_block, start_offset, end_offset, lines = self._line_range()
        had_selection = cursor.hasSelection()
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        edit.setPosition(start_block.position())
        edit.insertText("\n".join(lines) + "\n")
        edit.endEditBlock()
        new_start_num = start_num + len(lines)
        new_end_num = end_num + len(lines)
        self._restore_line_selection(doc, new_start_num, new_end_num, start_offset, end_offset, had_selection)

    def delete_line(self) -> None:
        cursor, doc, start_num, end_num, start_block, end_block, start_offset, end_offset, _lines = self._line_range()
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        if end_num < doc.blockCount() - 1:
            next_block = doc.findBlockByNumber(end_num + 1)
            edit.setPosition(start_block.position())
            edit.setPosition(next_block.position(), QTextCursor.MoveMode.KeepAnchor)
            edit.removeSelectedText()
            new_block_num = start_num
        elif start_num > 0:
            prev_block = doc.findBlockByNumber(start_num - 1)
            edit.setPosition(prev_block.position() + len(prev_block.text()))
            edit.setPosition(end_block.position() + len(end_block.text()), QTextCursor.MoveMode.KeepAnchor)
            edit.removeSelectedText()
            new_block_num = start_num - 1
        else:
            edit.setPosition(start_block.position())
            edit.setPosition(end_block.position() + len(end_block.text()), QTextCursor.MoveMode.KeepAnchor)
            edit.removeSelectedText()
            new_block_num = 0
        edit.endEditBlock()
        new_block = doc.findBlockByNumber(min(new_block_num, max(0, doc.blockCount() - 1)))
        new_cursor = QTextCursor(doc)
        new_cursor.setPosition(new_block.position() + min(start_offset, len(new_block.text())))
        self.setTextCursor(new_cursor)

    def go_to_line(self) -> None:
        doc = self.document()
        line, ok = QInputDialog.getInt(
            self,
            t("editor.go_to_line.title"),
            t("editor.go_to_line.prompt"),
            1,
            1,
            max(1, doc.blockCount()),
        )
        if not ok:
            return
        line = max(1, min(line, doc.blockCount()))
        block = doc.findBlockByNumber(line - 1)
        cursor = QTextCursor(doc)
        cursor.setPosition(block.position())
        self.setTextCursor(cursor)
        self.setFocus()

    def find_next(self) -> None:
        if self._search_bar.isVisible() and self._matches:
            self._go_next()
        else:
            self.show_search()

    def find_prev(self) -> None:
        if self._search_bar.isVisible() and self._matches:
            self._go_prev()
        else:
            self.show_search()

    def show_completion(self) -> None:
        self._update_completer(force=True)

    # ---- табуляция / авто-отступ ----
    def keyPressEvent(self, event) -> None:
        # Пока попап автодополнения открыт, полностью берём на себя навигацию
        # и принятие/закрытие: QCompleter.setWidget() НЕ подключает эти клавиши
        # автоматически (в отличие от того, что можно ожидать по C++-примеру) —
        # без явной обработки Enter/Tab/Escape/стрелки просто попадали бы в
        # обычную логику редактора (перенос строки, отступ, движение курсора).
        if self._completer.popup().isVisible():
            key = event.key()
            shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and shift:
                # Shift+Enter — всегда перенос строки, даже при открытом
                # попапе автодополнения: подсказка не применяется. Закрываем
                # попап и проваливаемся в обычную обработку Enter ниже.
                self._completer.popup().hide()
            else:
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

        # Мультикурсор/блочное выделение активны — печатаемые символы и
        # Backspace/Delete/Enter/Tab применяются сразу ко всем курсорам, пока
        # `_handle_multi_cursor_key` явно не решит выйти из режима (тогда
        # `_extra_cursors` уже очищен и обработка продолжается как обычно).
        if self._extra_cursors and self._handle_multi_cursor_key(event):
            return

        if event.key() == Qt.Key.Key_Tab:
            if self.textCursor().hasSelection():
                self._indent_selection(unindent=False)
            else:
                self.insertPlainText(self.TAB_CHAR)
            return
        if event.key() == Qt.Key.Key_Backtab:
            self._indent_selection(unindent=True)
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._handle_enter()
            return

        if self._handle_typed_char(event):
            self._update_completer(force=False)
            return

        super().keyPressEvent(event)
        self._update_completer(force=False)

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
        if not self._is_library_file:
            for name in IDE_ONLY_FUNCTIONS:
                items.pop(name, None)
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
        верхнего уровня (с учётом строк и вложенных скобок — включая `()`:
        запятая внутри вызова функции значением поля не заканчивается)."""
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
            elif ch in "([{":
                depth += 1
            elif ch in ")]}":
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
                close = _long_bracket_close(text, i + 2)
                if close is not None:
                    idx = text.find(close, i + 3)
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
            if ch == "[" and _long_bracket_close(text, i) is not None:
                result.append(" ")  # длинная строка — тоже литерал
                i = _skip_long_string(text, i)
                continue
            result.append(ch)
            i += 1
        return "".join(result)

    def _update_completer(self, force: bool) -> None:
        prefix = self._completion_prefix()
        member_of = self._member_context(len(prefix))
        self._completion_member_of = member_of
        items = [item for item in self._completion_items(member_of) if item.name.lower() != prefix.lower()]
        # Слово, которое пользователь только что печатает, само попадает в
        # документ ещё до завершения ввода — без этого фильтра оно оказалось
        # бы в списке кандидатов наравне с "myVar"/"myFunc" и, будучи точным
        # совпадением с префиксом, сортировалось бы первым, из-за чего Enter
        # молча "дополнял" бы слово само в себя.

        # Для членов таблицы (`obj.метод`) — как в PyCharm: чаще выбиравшиеся
        # раньше методы поднимаются в начало списка. Простое алфавитное
        # автодополнение (без объекта) статистикой не переупорядочивается.
        usage: dict[str, int] = {}
        max_usage = 0
        if member_of is not None:
            usage = completion_stats.usage_counts(member_of)
            max_usage = max(usage.values(), default=0)
        if max_usage > 0:
            items.sort(key=lambda item: (-usage.get(item.name, 0), item.name.lower()))
        else:
            items.sort(key=lambda item: item.name.lower())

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
            count = usage.get(item.name, 0)
            if count > 0:
                row.setData(USAGE_FREQUENT if count == max_usage else USAGE_RARE, USAGE_ROLE)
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
        # Учитываем выбор в статистике использования, только если это был
        # член конкретного объекта (`obj.метод`) — как в PyCharm, обычные
        # ключевые слова/переменные счётчиком не отслеживаются.
        if self._completion_member_of is not None:
            completion_stats.record_usage(self._completion_member_of, completion)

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
                if line.startswith(self.TAB_CHAR):
                    strip_count = 1
                else:
                    strip_count = 0
                    while (
                        strip_count < self.TAB_WIDTH_SPACES
                        and strip_count < len(line)
                        and line[strip_count] == " "
                    ):
                        strip_count += 1
                if strip_count:
                    line_cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                    line_cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, strip_count)
                    line_cursor.removeSelectedText()
            else:
                line_cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                line_cursor.insertText(self.TAB_CHAR)
            block = block.next()
        cursor.endEditBlock()

    def _insert_new_line_with_indent(self) -> None:
        current_line = self.textCursor().block().text()
        indent = current_line[: len(current_line) - len(current_line.lstrip(" \t"))]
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
        indent = line_text[: len(line_text) - len(line_text.lstrip(" \t"))]
        if (FUNCTION_LINE_PATTERN.match(line_text)
                and cursor.positionInBlock() >= len(line_text.rstrip())
                and not self._function_already_closed()):
            cursor.beginEditBlock()
            cursor.insertText("\n" + indent + self.TAB_CHAR)
            body_position = cursor.position()
            cursor.insertText("\n" + indent + "end")
            cursor.endEditBlock()
            cursor.setPosition(body_position)
            self.setTextCursor(cursor)
        else:
            self._insert_new_line_with_indent()

    def _function_already_closed(self) -> bool:
        """True, если за объявлением функции уже идёт парный `end` — авто-end не нужен."""
        block = self.textCursor().block()
        indent_len = len(block.text()) - len(block.text().lstrip(" \t"))
        blk = block.next()
        while blk.isValid():
            text = blk.text()
            if not text.strip():
                blk = blk.next()
                continue
            if len(text) - len(text.lstrip(" \t")) <= indent_len:
                return bool(re.match(r"^\s*end\b", text))
            blk = blk.next()
        return False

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

    def zoom_percent(self) -> int:
        """Целое отображаемое значение для зум-виджета в тулбаре — округление
        от `_zoom_percent` (см. его докстринг в __init__ про то, почему это
        НЕ то же самое, что `round(pointSize / DEFAULT_FONT_SIZE * 100)`)."""
        return round(self._zoom_percent)

    def step_zoom_percent(self, delta: int) -> None:
        """Кнопки зум-виджета в тулбаре — шаг ровно на `delta` процентных
        пунктов от `_zoom_percent` (без дрейфа при повторных кликах), а не на
        фиксированный шаг в pt, как `zoom_in`/`zoom_out` (те дают Ctrl+колесу/
        Ctrl+±/Ctrl+0 их обычную мелкую зернистость в 1pt — она не тронута)."""
        target_percent = self._zoom_percent + delta
        target_size = round(self.DEFAULT_FONT_SIZE * target_percent / 100)
        clamped_size = max(self.MIN_FONT_SIZE, min(self.MAX_FONT_SIZE, target_size))
        # Если запрошенный процент укладывается в диапазон pt — используем
        # его как есть (иначе через пару кликов число «пожуёт» round-trip'ом
        # туда-обратно через pt). На границе диапазона (клампинг) вместо
        # этого показываем процент, реально соответствующий клампнутому pt —
        # иначе полностью зажатый в MIN/MAX_FONT_SIZE зум продолжал бы
        # «копить» нереализованные проценты и следующие клики какое-то время
        # ничего бы не меняли.
        exact_percent = target_percent if clamped_size == target_size else None
        self._set_font_size(clamped_size, exact_percent=exact_percent)

    def _set_font_size(self, size: int, exact_percent: float | None = None) -> None:
        size = max(self.MIN_FONT_SIZE, min(self.MAX_FONT_SIZE, size))
        font = self.font()
        font.setPointSize(size)
        self.setFont(font)
        self._update_tab_stop_distance()
        self._update_viewport_margins()
        self._line_number_area.update()
        self._zoom_percent = (
            exact_percent if exact_percent is not None else size / self.DEFAULT_FONT_SIZE * 100
        )
        self.zoomChanged.emit(self.zoom_percent())

    def _update_tab_stop_distance(self) -> None:
        self.setTabStopDistance(self.TAB_WIDTH_SPACES * self.fontMetrics().horizontalAdvance(" "))
