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


class EditPatternGroupDialog(QDialog):
    """Редактирование группы подсветки, заданной регулярным выражением
    (`number`, `string`, `call`, `comment`) — само выражение и цвет.
    """

    def __init__(self, parent=None, title: str = "Изменить группу", pattern: str = "", color: QColor | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._color = QColor(color) if color is not None else QColor("#C9CDD6")

        self.pattern_edit = QLineEdit(pattern, self)
        self.pattern_edit.setPlaceholderText(r"Например: \b[0-9]+\.?[0-9]*\b")

        self.color_button = QPushButton(self)
        self.color_button.clicked.connect(self._pick_color)
        self._refresh_color_button()

        layout = QFormLayout(self)
        layout.addRow("Регулярное выражение", self.pattern_edit)
        layout.addRow("Цвет", self.color_button)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _pick_color(self) -> None:
        color = QColorDialog.getColor(self._color, self, "Выберите цвет")
        if color.isValid():
            self._color = color
            self._refresh_color_button()

    def _refresh_color_button(self) -> None:
        text_color = "#000000" if self._color.lightness() > 128 else "#ffffff"
        self.color_button.setText(self._color.name())
        self.color_button.setStyleSheet(f"background-color: {self._color.name()}; color: {text_color};")

    def _on_accept(self) -> None:
        text = self.pattern_edit.text().strip()
        if not text:
            QMessageBox.warning(self, self.windowTitle(), "Регулярное выражение не может быть пустым.")
            return
        if not QRegularExpression(text).isValid():
            QMessageBox.warning(self, self.windowTitle(), "Некорректное регулярное выражение.")
            return
        self.accept()

    def pattern(self) -> str:
        return self.pattern_edit.text().strip()

    def color(self) -> QColor:
        return self._color
