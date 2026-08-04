from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton

from src.lua_minifier import minify_lua
from src.ui.app_icons import app_icon
from src.ui.base_dock_widget import BaseDockWidget
from src.ui.code_editor import CodeEditor
from src.ui.file_tabs import FileTabs
from src.ui.lua_syntax_highlighter import LuaSyntaxHighlighter

# Лимит символов Lua-файла микроконтроллера Stormworks.
CHAR_LIMIT = 8192

# Режимы сжатия: (подпись, hard, line_breakers).
MINIFY_MODES = (
    ("Lite — сохранять переносы", False, True),
    ("Lite — в одну строку", False, False),
    ("Hard — сохранять переносы", True, True),
    ("Hard — в одну строку", True, False),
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
        super().__init__("Редактор", parent)

    def _setup_ui(self) -> None:
        controls_row = QHBoxLayout()
        controls_row.addStretch()
        self.char_count = QLabel(f"0 / {CHAR_LIMIT}", self.content)
        self.char_count.setObjectName("EditorDock_char_count")
        self.char_count.setToolTip(
            f"Длина активного файла в символах. Лимит микроконтроллера Stormworks — {CHAR_LIMIT}."
        )
        controls_row.addWidget(self.char_count)

        self.minify_mode = QComboBox(self.content)
        self.minify_mode.setObjectName("EditorDock_minify_mode")
        self.minify_mode.setToolTip("Режим сжатия (см. «Сжать»)")
        for label, hard, line_breakers in MINIFY_MODES:
            self.minify_mode.addItem(label, (hard, line_breakers))
        self.minify_mode.setCurrentIndex(0)
        controls_row.addWidget(self.minify_mode)

        self.minify_button = QPushButton("Сжать", self.content)
        self.minify_button.setObjectName("EditorDock_minify_button")
        self.minify_button.setToolTip(
            "Сжимает активный файл и сохраняет результат как «<имя>_minify.lua». "
            "Hard дополнительно переименовывает идентификаторы."
        )
        self.minify_button.clicked.connect(self._minify)
        controls_row.addWidget(self.minify_button)

        self.search_button = QPushButton("Поиск", self.content)
        self.search_button.setIcon(app_icon("search"))
        self.search_button.setCheckable(True)
        self.search_button.setToolTip("Поиск в редакторе (Ctrl+F)")
        self.search_button.clicked.connect(self.toggle_search)
        controls_row.addWidget(self.search_button)
        self.content_layout.addLayout(controls_row)

        self.tabs = FileTabs(self.content)
        self.tabs.setObjectName("EditorDock_tabs")
        self.content_layout.addWidget(self.tabs)

        self.editor = CodeEditor(self.content)
        self.editor.setObjectName("EditorDock_editor")
        self.editor.setPlaceholderText("Код здесь...")
        self.editor.searchVisibilityChanged.connect(self._on_editor_search_visibility)
        self.editor.textChanged.connect(self._update_char_count)
        self.content_layout.addWidget(self.editor)

        self.highlighter = LuaSyntaxHighlighter(self.editor.document())
        self._update_char_count()

    def toggle_search(self, checked: bool) -> None:
        self.editor.toggle_search(checked)

    def _on_editor_search_visibility(self, visible: bool) -> None:
        self.search_button.setChecked(visible)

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
        hard, line_breakers = self.minify_mode.currentData()
        self.minifyRequested.emit(
            minify_lua(self.editor.toPlainText(), hard=hard, line_breakers=line_breakers)
        )
