from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from src.i18n import t
from src.lua.lua_minifier import minify_lua
from src.ui.app_icons import app_icon
from src.ui.widgets.base_dock_widget import BaseDockWidget
from src.ui.code_editor import CodeEditor
from src.ui.file_tabs import FileTabs
from src.ui.lua.lua_syntax_highlighter import LuaSyntaxHighlighter

# Лимит символов Lua-файла микроконтроллера Stormworks.
CHAR_LIMIT = 8192

# Режимы сжатия: (ключ перевода, mode, line_breakers).
MINIFY_MODES = (
    ("editor.minify.lite_keep_breaks", "lite", True),
    ("editor.minify.lite_single_line", "lite", False),
    ("editor.minify.conservation_keep_breaks", "conservation", True),
    ("editor.minify.conservation_single_line", "conservation", False),
    ("editor.minify.hard_keep_breaks", "hard", True),
    ("editor.minify.hard_single_line", "hard", False),
)


class EditorDock(BaseDockWidget):
    """Док-окно редактора кода.

    Поиск по активному документу встроен в сам редактор: кнопка «Поиск» (или
    Ctrl+F) открывает строку поиска поверх кода (см. CodeEditor.show_search).

    «Сжать» + выпадающий список режимов минифицируют активный документ
    (src.lua_minifier.minify_lua) и передают результат через `minifyRequested` —
    имя итогового файла и запись на диск решает MainWindow.
    """

    minifyRequested = pyqtSignal(str)

    DEFAULT_AREA = Qt.DockWidgetArea.RightDockWidgetArea

    def __init__(self, parent=None):
        super().__init__(t("dock.editor.title"), parent)

    def _setup_ui(self) -> None:
        controls_row = QHBoxLayout()
        controls_row.addStretch()

        # Зум-виджет — дублирует зум ScreenWidget (MonitorDock): те же
        # плашка «N%» и кнопки −/+ на ±25 процентных пунктов за клик. Кнопки
        # созданы здесь, но подключены к CodeEditor.step_zoom_percent только
        # ниже, после self.editor = CodeEditor(...) — сам editor к этому
        # моменту ещё не существует, а lambda в connect() резолвит self.editor
        # лениво, в момент клика, когда он уже точно есть.
        self.zoom_out_button = QPushButton("−", self.content)
        self.zoom_out_button.setObjectName("EditorDock_zoom_out_button")
        self.zoom_out_button.setFixedWidth(28)
        self.zoom_out_button.setToolTip(t("editor.zoom_out_tooltip"))
        self.zoom_out_button.clicked.connect(
            lambda: self.editor.step_zoom_percent(-CodeEditor.ZOOM_PERCENT_STEP)
        )
        controls_row.addWidget(self.zoom_out_button)

        self.zoom_label = QLabel("100%", self.content)
        self.zoom_label.setObjectName("EditorDock_zoom_label")
        self.zoom_label.setFixedWidth(40)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_label.setToolTip(t("editor.zoom_tooltip"))
        controls_row.addWidget(self.zoom_label)

        self.zoom_in_button = QPushButton("+", self.content)
        self.zoom_in_button.setObjectName("EditorDock_zoom_in_button")
        self.zoom_in_button.setFixedWidth(28)
        self.zoom_in_button.setToolTip(t("editor.zoom_in_tooltip"))
        self.zoom_in_button.clicked.connect(
            lambda: self.editor.step_zoom_percent(CodeEditor.ZOOM_PERCENT_STEP)
        )
        controls_row.addWidget(self.zoom_in_button)

        self.char_count = QLabel(f"0 / {CHAR_LIMIT}", self.content)
        self.char_count.setObjectName("EditorDock_char_count")
        self.char_count.setToolTip(t("editor.char_count_tooltip", limit=CHAR_LIMIT))
        controls_row.addWidget(self.char_count)

        self.minify_mode = QComboBox(self.content)
        self.minify_mode.setObjectName("EditorDock_minify_mode")
        self.minify_mode.setToolTip(t("editor.minify_mode_tooltip"))
        for key, mode, line_breakers in MINIFY_MODES:
            self.minify_mode.addItem(t(key), (mode, line_breakers))
        self.minify_mode.setCurrentIndex(0)
        controls_row.addWidget(self.minify_mode)

        self.minify_button = QPushButton(t("editor.minify"), self.content)
        self.minify_button.setObjectName("EditorDock_minify_button")
        self.minify_button.setIcon(app_icon("compress"))
        self.minify_button.setIconSize(QSize(16, 16))
        self.minify_button.setToolTip(t("editor.minify_tooltip"))
        self.minify_button.clicked.connect(self._minify)
        controls_row.addWidget(self.minify_button)

        self.search_button = QPushButton(t("editor.search"), self.content)
        self.search_button.setIcon(app_icon("search"))
        self.search_button.setCheckable(True)
        self.search_button.setToolTip(t("editor.search_tooltip"))
        self.search_button.clicked.connect(self.toggle_search)
        controls_row.addWidget(self.search_button)
        self.content_layout.addLayout(controls_row)

        self.tabs = FileTabs(self.content)
        self.tabs.setObjectName("EditorDock_tabs")
        self.content_layout.addWidget(self.tabs)

        self.editor = CodeEditor(self.content)
        self.editor.setObjectName("EditorDock_editor")
        self.editor.setPlaceholderText(t("editor.placeholder"))
        self.editor.searchVisibilityChanged.connect(self._on_editor_search_visibility)
        self.editor.textChanged.connect(self._update_char_count)
        self.editor.zoomChanged.connect(self._on_editor_zoom_changed)
        self._on_editor_zoom_changed(self.editor.zoom_percent())

        self.empty_placeholder = self._build_empty_placeholder()

        self.editor_stack = QStackedWidget(self.content)
        self.editor_stack.setObjectName("EditorDock_editor_stack")
        self.editor_stack.addWidget(self.editor)
        self.editor_stack.addWidget(self.empty_placeholder)
        self.content_layout.addWidget(self.editor_stack)

        self.highlighter = LuaSyntaxHighlighter(self.editor.document())
        self._update_char_count()

    def _build_empty_placeholder(self) -> QWidget:
        """Экран «нет открытых вкладок» — вместо пустого редактора, когда
        закрыт последний файл."""
        widget = QWidget(self.content)
        widget.setObjectName("EditorDock_empty_placeholder")
        layout = QVBoxLayout(widget)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        title = QLabel(t("editor.empty_title"), widget)
        title.setObjectName("EditorDock_empty_title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = title.font()
        font.setPointSize(28)
        title.setFont(font)
        layout.addWidget(title)

        subtitle = QLabel(t("editor.empty_subtitle"), widget)
        subtitle.setObjectName("EditorDock_empty_subtitle")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = subtitle.font()
        font.setPointSize(16)
        subtitle.setFont(font)
        layout.addWidget(subtitle)

        return widget

    def set_empty_state(self, empty: bool) -> None:
        """Показывает плейсхолдер вместо редактора, когда не открыто ни
        одной вкладки (`empty=True`), иначе — сам редактор."""
        self.editor_stack.setCurrentWidget(self.empty_placeholder if empty else self.editor)

    def toggle_search(self, checked: bool) -> None:
        self.editor.toggle_search(checked)

    def _on_editor_search_visibility(self, visible: bool) -> None:
        self.search_button.setChecked(visible)

    def _on_editor_zoom_changed(self, percent: int) -> None:
        self.zoom_label.setText(f"{percent}%")

    def _update_char_count(self) -> None:
        """Счётчик символов активного документа: «N / 8192». Красный и жирный,
        когда лимит превышен."""
        length = len(self.editor.toPlainText())
        self.char_count.setText(f"{length} / {CHAR_LIMIT}")
        over = length > CHAR_LIMIT
        if over != self.char_count.property("overLimit"):
            self.char_count.setProperty("overLimit", over)
            style = self.char_count.style()
            style.unpolish(self.char_count)
            style.polish(self.char_count)

    def _minify(self) -> None:
        mode, line_breakers = self.minify_mode.currentData()
        self.minifyRequested.emit(
            minify_lua(self.editor.toPlainText(), mode=mode, line_breakers=line_breakers)
        )
