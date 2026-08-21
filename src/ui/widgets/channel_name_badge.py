"""Декоративная плашка «имя канала» — скруглённый прямоугольник стандартного
размера 150px с центрированным полем ввода внутри. Общий виджет для карточек
`InputDock` (`NumberInputWidget`/`BoolInputWidget`) и `OutputDock`: ставится
слева от номера канала, задаёт человекочитаемое имя, которое сохраняется в
данные проекта (см. `InputDock.sources_state()`/`OutputDock.names_state()`).
"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLineEdit, QWidget

from src.i18n import t

# Стандартный размер плашки, как явно запрошено пользователем.
CHANNEL_NAME_BADGE_WIDTH = 150
CHANNEL_NAME_BADGE_HEIGHT = 30


class ChannelNameBadge(QWidget):
    """Скруглённый декоративный `QWidget` с центрированным `QLineEdit`
    внутри — редактируемое имя канала."""

    nameChanged = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None, object_name: str = "ChannelNameBadge"):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setFixedWidth(CHANNEL_NAME_BADGE_WIDTH)
        self.setFixedHeight(CHANNEL_NAME_BADGE_HEIGHT)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(0)

        self.edit = QLineEdit(self)
        self.edit.setObjectName(f"{object_name}_edit")
        self.edit.setFrame(False)
        self.edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.edit.setPlaceholderText(t("common.channel_name_placeholder"))
        self.edit.textChanged.connect(self.nameChanged)
        layout.addWidget(self.edit)

    def name(self) -> str:
        return self.edit.text()

    def set_name(self, value: str) -> None:
        """Программно выставляет текст, не эмитя `nameChanged` (загрузка из
        проекта не должна помечать файл изменённым)."""
        if self.edit.text() == value:
            return
        self.edit.blockSignals(True)
        self.edit.setText(value)
        self.edit.blockSignals(False)
