from dataclasses import dataclass, field

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QKeySequence, QShortcut, QTextCharFormat, QTextCursor, QTextDocument
from PyQt6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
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

# Настройка «Очищать при перезапуске»: включена по умолчанию — каждый новый
# запуск симуляции начинается с чистой консоли (см. MainWindow._start_simulation).
CLEAR_ON_RESTART_SETTING = "LogDock/clear_on_restart"

# Цвета подсветки найденных совпадений в консоли.
SEARCH_CURRENT_BG = "#2E5395"
SEARCH_OTHER_BG = "#3A4468"

# Ключ/заголовок основной вкладки: в неё идёт вся системная информация.
TERMINAL_TAB_NAME = "Terminal"


@dataclass
class _ConsoleTab:
    """Состояние одной вкладки консоли: виджет, настройки и поиск."""

    name: str
    view: QPlainTextEdit
    autoscroll: bool = True
    line_limit: int = DEFAULT_LINE_LIMIT
    search_query: str = ""
    search_visible: bool = False
    matches: list[tuple[int, int]] = field(default_factory=list)
    match_index: int = -1


class LogDock(BaseDockWidget):
    """Док-окно консоли/лога приложения с вкладками.

    Основная вкладка `Terminal` принимает всю системную информацию
    (запуск/остановка симуляции, сообщения проекта, ошибки сохранения и т.п.).
    Для каждого запущенного lua-скрипта создаётся собственная вкладка с его
    именем; вкладки сохраняются до перезапуска приложения. У каждой вкладки
    свои автопрокрутка, лимит строк и поиск: общие элементы управления над
    вкладками отражают настройки активной вкладки и переключаются вместе с ней.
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
        self._tabs: dict[str, _ConsoleTab] = {}
        self._tabs_by_view: dict[QPlainTextEdit, _ConsoleTab] = {}
        self._active_tab: _ConsoleTab | None = None

        controls_row = QHBoxLayout()
        self.autoscroll_button = QPushButton(t("log.autoscroll"), self.content)
        self.autoscroll_button.setCheckable(True)
        self.autoscroll_button.setChecked(True)
        self.autoscroll_button.toggled.connect(self._on_autoscroll_toggled)
        controls_row.addWidget(self.autoscroll_button)

        self.clear_button = QPushButton(t("log.clear"), self.content)
        self.clear_button.setIcon(app_icon("delete"))
        self.clear_button.setToolTip(t("log.clear_tooltip"))
        self.clear_button.clicked.connect(self.clear_active_tab)
        controls_row.addWidget(self.clear_button)

        self.clear_on_restart_check = QCheckBox(t("log.clear_on_restart"), self.content)
        self.clear_on_restart_check.setToolTip(t("log.clear_on_restart_tooltip"))
        self.clear_on_restart_check.setChecked(self._load_clear_on_restart())
        self.clear_on_restart_check.toggled.connect(self._on_clear_on_restart_toggled)
        controls_row.addWidget(self.clear_on_restart_check)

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

        self.tabs = QTabWidget(self.content)
        self.tabs.setObjectName("LogDock_tabs")
        self.tabs.setDocumentMode(True)
        self.content_layout.addWidget(self.tabs, 1)

        terminal = self._create_tab(TERMINAL_TAB_NAME)
        self._active_tab = terminal
        self.tabs.setCurrentIndex(0)
        self.tabs.currentChanged.connect(self._on_current_tab_changed)

    # ---- вкладки ----
    def _create_tab(self, name: str) -> _ConsoleTab:
        existing = self._tabs.get(name)
        if existing is not None:
            return existing
        view = QPlainTextEdit(self.tabs)
        view.setObjectName("LogDock_console")
        view.setReadOnly(True)
        tab = _ConsoleTab(name=name, view=view)
        view.textChanged.connect(lambda tab=tab: self._on_log_text_changed(tab))
        self._tabs[name] = tab
        self._tabs_by_view[view] = tab
        label = t("log.tab.terminal") if name == TERMINAL_TAB_NAME else name
        self.tabs.addTab(view, label)
        return tab

    def ensure_tab(self, name: str) -> None:
        """Создаёт вкладку скрипта (если её ещё нет); вкладки живут до
        перезапуска приложения."""
        self._create_tab(name)

    def select_tab(self, name: str) -> None:
        tab = self._tabs.get(name)
        if tab is not None:
            self.tabs.setCurrentWidget(tab.view)

    def tab_names(self) -> list[str]:
        """Ключи вкладок в порядке их создания (Terminal первой)."""
        return list(self._tabs)

    def tab_text(self, name: str) -> str:
        tab = self._tabs.get(name)
        return tab.view.toPlainText() if tab is not None else ""

    def all_text(self) -> str:
        """Текст всех вкладок (для тестов/диагностики)."""
        return "\n".join(tab.view.toPlainText() for tab in self._tabs.values())

    def clear_active_tab(self) -> None:
        """Очищает содержимое активной вкладки консоли."""
        self.clear_tab()

    def clear_all_tabs(self) -> None:
        """Очищает содержимое ВСЕХ вкладок консоли (Terminal и вкладки
        скриптов) — используется настройкой «Очищать при перезапуске».
        Вкладки при этом остаются на месте, стирается только их текст."""
        for name in list(self._tabs):
            self.clear_tab(name)

    def clear_on_restart(self) -> bool:
        """Включена ли настройка «Очищать при перезапуске» (по умолчанию —
        да): при каждом новом запуске симуляции консоль очищается."""
        return self.clear_on_restart_check.isChecked()

    def _load_clear_on_restart(self) -> bool:
        """Читает настройку из QSettings. INI-хранилище возвращает значение
        строкой ("true"/"false" или "1"/"0"), поэтому строки разбираются
        явно; отсутствие ключа — включено (заводское значение)."""
        raw = self.settings.value(CLEAR_ON_RESTART_SETTING, True)
        if isinstance(raw, bool):
            return raw
        return str(raw).strip().lower() not in ("false", "0", "", "no")

    def _on_clear_on_restart_toggled(self, checked: bool) -> None:
        self.settings.setValue(CLEAR_ON_RESTART_SETTING, bool(checked))

    def clear_tab(self, name: str | None = None) -> None:
        tab = self._active_tab if name is None else self._tabs.get(name)
        if tab is None:
            return
        tab.view.clear()
        tab.view.setExtraSelections([])
        tab.matches = []
        tab.match_index = -1
        if tab is self._active_tab:
            self._matches = []
            self._match_index = -1
            self._update_highlights()

    def _on_current_tab_changed(self, index: int) -> None:
        view = self.tabs.widget(index)
        tab = self._tabs_by_view.get(view)
        if tab is None:
            return
        self._active_tab = tab
        self._sync_controls_to_active_tab()

    def _sync_controls_to_active_tab(self) -> None:
        """Переносит настройки активной вкладки в общие элементы управления."""
        tab = self._active_tab
        if tab is None:
            return
        self.autoscroll_button.blockSignals(True)
        self.autoscroll_button.setChecked(tab.autoscroll)
        self.autoscroll_button.blockSignals(False)
        self.limit_spin.blockSignals(True)
        self.limit_spin.setValue(tab.line_limit)
        self.limit_spin.blockSignals(False)
        self.search_button.blockSignals(True)
        self.search_button.setChecked(tab.search_visible)
        self.search_button.blockSignals(False)
        self.search_bar.setVisible(tab.search_visible)
        self.search_edit.blockSignals(True)
        self.search_edit.setText(tab.search_query)
        self.search_edit.blockSignals(False)
        previous_index = tab.match_index
        self._run_search()
        if self._matches:
            self._match_index = min(max(previous_index, 0), len(self._matches) - 1)
        self._update_highlights()

    def _on_autoscroll_toggled(self, checked: bool) -> None:
        if self._active_tab is not None:
            self._active_tab.autoscroll = checked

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
        if self._active_tab is not None:
            self._active_tab.search_visible = True
        self.search_bar.setVisible(True)
        self.search_button.setChecked(True)
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def toggle_search(self, checked: bool) -> None:
        if self._active_tab is not None:
            self._active_tab.search_visible = checked
        self.search_bar.setVisible(checked)
        if checked:
            self.search_edit.setFocus()
            self.search_edit.selectAll()
        else:
            self._clear_search()

    def close_search(self) -> None:
        if self._active_tab is not None:
            self._active_tab.search_visible = False
        self.search_bar.setVisible(False)
        self.search_button.setChecked(False)
        self._clear_search()

    def _clear_search(self) -> None:
        self.search_edit.blockSignals(True)
        self.search_edit.clear()
        self.search_edit.blockSignals(False)
        if self._active_tab is not None:
            self._active_tab.search_query = ""
        self._matches = []
        self._match_index = -1
        self._update_highlights()

    def _on_query_changed(self, text: str) -> None:
        if self._active_tab is not None:
            self._active_tab.search_query = text
        self._run_search()
        if text and self._matches:
            self._go_next()

    def _on_log_text_changed(self, tab: _ConsoleTab) -> None:
        """Новые строки активной вкладки сдвигают позиции совпадений —
        пересчитываем их, но курсор/прокрутку не трогаем (этим управляет
        `_insert`). Для неактивных вкладок поиск пересчитается при переключении."""
        if tab is not self._active_tab:
            return
        if self.search_bar.isHidden() or not self.search_edit.text():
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

    def append_message(self, message: str, *, tab: str | None = None) -> None:
        target = self._resolve_tab(tab)
        self._insert(target, lambda: self._append_line(target, message, None))

    def append_error(self, message: str, *, tab: str | None = None) -> None:
        """Как `append_message`, но красится в цвет ошибок."""
        target = self._resolve_tab(tab)
        self._insert(target, lambda: self._append_line(target, message, self._error_color))

    def append_pause(self, message: str, *, tab: str | None = None) -> None:
        """Как `append_message`, но красится в цвет паузы."""
        target = self._resolve_tab(tab)
        self._insert(target, lambda: self._append_line(target, message, self._pause_color))

    def _resolve_tab(self, tab: str | None) -> _ConsoleTab:
        if tab is None:
            return self._tabs.get(TERMINAL_TAB_NAME) or self._create_tab(TERMINAL_TAB_NAME)
        return self._create_tab(tab)

    def _insert(self, tab: _ConsoleTab, do_insert) -> None:
        """Оборачивает вставку строки управлением прокруткой: если кнопка
        "Автопрокрутка" включена — после вставки едем в конец, иначе строго
        сохраняем текущую позицию прокрутки (не даём viewport'у дёрнуться),
        чтобы можно было спокойно читать историю при активном выводе."""
        scrollbar = tab.view.verticalScrollBar()
        previous_value = scrollbar.value()
        do_insert()
        self._enforce_line_limit(tab)
        if tab.autoscroll:
            scrollbar.setValue(scrollbar.maximum())
        else:
            scrollbar.setValue(previous_value)

    def _append_line(self, tab: _ConsoleTab, message: str, color: QColor | None) -> None:
        """Вставляет одну строку в конец. Формат строки задаётся явно (цвет
        или пустой — обычный текст цвета по умолчанию), чтобы следующий вызов
        не унаследовал цвет предыдущей строки: `appendPlainText` берёт текущий
        char-формат виджета, который после цветной строки может остаться
        "грязным" (например, оранжевым после уведомления о паузе)."""
        view = tab.view
        cursor = view.textCursor()
        cursor.beginEditBlock()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not view.document().isEmpty():
            cursor.insertBlock()
        color_format = QTextCharFormat()
        if color is not None:
            color_format.setForeground(color)
        cursor.insertText(message, color_format)
        cursor.endEditBlock()
        # Явный сброс char-формата виджета: пустой формат сбрасывает цвет,
        # в отличие от cursor.setCharFormat(пустой) на невыделенном курсоре.
        view.setCurrentCharFormat(QTextCharFormat())
        view.setTextCursor(cursor)

    def _on_limit_changed(self, value: int) -> None:
        if self._active_tab is not None:
            self._active_tab.line_limit = value
            self._enforce_line_limit(self._active_tab)

    def _enforce_line_limit(self, tab: _ConsoleTab) -> None:
        """Обрезает историю консоли до значения спинбокса — удаляет самые
        старые строки сверху, сохраняя все цвета вставленных блоков."""
        limit = tab.line_limit
        document = tab.view.document()
        overflow = document.blockCount() - limit
        if overflow <= 0:
            return
        cursor = QTextCursor(document)
        cursor.movePosition(QTextCursor.MoveOperation.Down, QTextCursor.MoveMode.KeepAnchor, overflow)
        cursor.removeSelectedText()

    # ---- свойства для совместимости с прежним API (активная вкладка) ----
    @property
    def log_view(self) -> QPlainTextEdit:
        return self._active_tab.view

    @property
    def _matches(self) -> list[tuple[int, int]]:
        return self._active_tab.matches

    @_matches.setter
    def _matches(self, value: list[tuple[int, int]]) -> None:
        self._active_tab.matches = value

    @property
    def _match_index(self) -> int:
        return self._active_tab.match_index

    @_match_index.setter
    def _match_index(self, value: int) -> None:
        self._active_tab.match_index = value
