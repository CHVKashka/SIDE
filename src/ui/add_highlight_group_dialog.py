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


class AddHighlightGroupDialog(QDialog):
    """Создание или редактирование пользовательской группы подсветки по списку ключевых слов."""

    def __init__(
        self,
        parent=None,
        title: str = "Новая группа подсветки",
        name: str = "",
        keywords: list[str] | None = None,
        color: QColor | None = None,
        name_editable: bool = True,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._color = QColor(color) if color is not None else QColor("#7FB4E0")

        self.name_edit = QLineEdit(name, self)
        self.name_edit.setPlaceholderText("Например: Встроенные функции")
        self.name_edit.setEnabled(name_editable)

        self.keywords_edit = QLineEdit(", ".join(keywords or []), self)
        self.keywords_edit.setPlaceholderText("Ключевые слова через запятую или пробел")

        self.color_button = QPushButton(self)
        self.color_button.clicked.connect(self._pick_color)
        self._refresh_color_button()

        layout = QFormLayout(self)
        layout.addRow("Название", self.name_edit)
        layout.addRow("Ключевые слова", self.keywords_edit)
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
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, self.windowTitle(), "Укажите название группы.")
            return
        if not self.keywords():
            QMessageBox.warning(self, self.windowTitle(), "Укажите хотя бы одно ключевое слово.")
            return
        self.accept()

    def group_name(self) -> str:
        return self.name_edit.text().strip()

    def keywords(self) -> list[str]:
        raw = self.keywords_edit.text().replace(",", " ")
        return [word for word in raw.split() if word]

    def color(self) -> QColor:
        return self._color
