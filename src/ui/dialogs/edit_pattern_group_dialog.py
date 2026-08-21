from PyQt6.QtCore import QRegularExpression
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
)

from src.i18n import t


class EditPatternGroupDialog(QDialog):
    """Редактирование группы подсветки, заданной регулярным выражением
    (например "Числа", "Строки", "Комментарии") — название, само
    выражение и цвет.
    """

    def __init__(
        self,
        parent=None,
        title: str | None = None,
        name: str = "",
        pattern: str = "",
        color: QColor | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(title or t("highlight.edit_group_title"))
        self._color = QColor(color) if color is not None else QColor("#C9CDD6")

        self.name_edit = QLineEdit(name, self)
        self.name_edit.setPlaceholderText(t("highlight.group.pattern_name_placeholder"))

        self.pattern_edit = QLineEdit(pattern, self)
        self.pattern_edit.setPlaceholderText(r"\b[0-9]+\.?[0-9]*\b")

        self.color_button = QPushButton(self)
        self.color_button.clicked.connect(self._pick_color)
        self._refresh_color_button()

        layout = QFormLayout(self)
        layout.addRow(t("highlight.group.name"), self.name_edit)
        layout.addRow(t("highlight.group.pattern"), self.pattern_edit)
        layout.addRow(t("highlight.group.color"), self.color_button)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _pick_color(self) -> None:
        color = QColorDialog.getColor(self._color, self, t("highlight.pick_color"))
        if color.isValid():
            self._color = color
            self._refresh_color_button()

    def _refresh_color_button(self) -> None:
        text_color = "#000000" if self._color.lightness() > 128 else "#ffffff"
        self.color_button.setText(self._color.name())
        self.color_button.setStyleSheet(f"background-color: {self._color.name()}; color: {text_color};")

    def _on_accept(self) -> None:
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, self.windowTitle(), t("highlight.group.name_required"))
            return
        text = self.pattern_edit.text().strip()
        if not text:
            QMessageBox.warning(self, self.windowTitle(), t("highlight.group.pattern_required"))
            return
        if not QRegularExpression(text).isValid():
            QMessageBox.warning(self, self.windowTitle(), t("highlight.group.pattern_invalid"))
            return
        self.accept()

    def group_name(self) -> str:
        return self.name_edit.text().strip()

    def pattern(self) -> str:
        return self.pattern_edit.text().strip()

    def color(self) -> QColor:
        return self._color
