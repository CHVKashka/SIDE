from PyQt6.QtCore import Qt

from src.ui.base_dock_widget import BaseDockWidget
from src.ui.code_editor import CodeEditor
from src.ui.lua_syntax_highlighter import LuaSyntaxHighlighter


class EditorDock(BaseDockWidget):
    """Док-окно редактора кода."""

    DEFAULT_AREA = Qt.DockWidgetArea.RightDockWidgetArea

    def __init__(self, parent=None):
        super().__init__("Редактор", parent)

    def _setup_ui(self) -> None:
        self.editor = CodeEditor(self.content)
        self.editor.setObjectName("EditorDock_editor")
        self.editor.setPlaceholderText("Код здесь...")
        self.content_layout.addWidget(self.editor)

        self.highlighter = LuaSyntaxHighlighter(self.editor.document())
