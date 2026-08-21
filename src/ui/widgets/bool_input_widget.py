"""Карточка булева источника ввода и диалог её настроек.

Виджет — панель с закруглёнными углами: слева кнопка «настройки», в центре
большая кнопка «Сигнал», справа красная кнопка «удалить». Кнопка «Сигнал»
работает по типу из настроек: toggle (переключение), push (зажатие), pulse
(одно нажатие = один тик). Хоткей клавиатуры дублирует нажатие кнопки —
обрабатывает InputDock через фильтр событий всего приложения.
"""

from PyQt6.QtCore import QSize, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QPushButton,
    QWidget,
)

from src.i18n import t
from src.ui.app_icons import app_icon
from src.ui.input_sources import BUTTON_TYPES, BoolSource
from src.ui.widgets.channel_name_badge import ChannelNameBadge

BUTTON_TYPE_LABELS = {
    "toggle": "bool_type.toggle",
    "push": "bool_type.push",
    "pulse": "bool_type.pulse",
}

# Как долго светиться кнопке после пульса (чисто визуально).
PULSE_VISUAL_MS = 150


class BoolInputWidget(QWidget):
    """Карточка источника: настройки | Сигнал | удалить."""

    settingsRequested = pyqtSignal()
    deleteRequested = pyqtSignal()
    nameEdited = pyqtSignal()

    def __init__(self, source: BoolSource, parent: QWidget | None = None):
        super().__init__(parent)
        self.source = source
        source.widget = self

        self._pulse_timer = QTimer(self)
        self._pulse_timer.setSingleShot(True)
        self._pulse_timer.timeout.connect(self._on_pulse_visual_timeout)

        self._build()

    def _build(self) -> None:
        self.setObjectName("InputDock_bool_card")
        self.setFixedHeight(56)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 6, 4)
        layout.setSpacing(4)

        self.channel_badge = QLabel(str(self.source.channel), self)
        self.channel_badge.setObjectName("InputDock_channel_badge")
        self.channel_badge.setFixedSize(30, 30)
        self.channel_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.channel_badge)

        self.name_badge = ChannelNameBadge(self, "InputDock_name_badge")
        self.name_badge.set_name(self.source.name)
        self.name_badge.nameChanged.connect(self._on_name_changed)
        layout.addWidget(self.name_badge)

        self.signal_button = QPushButton(self)
        self.signal_button.setObjectName("InputDock_signal_button")
        self.signal_button.setIconSize(QSize(22, 22))
        self.signal_button.setFixedSize(34, 34)
        self.signal_button.pressed.connect(self.trigger_press)
        self.signal_button.released.connect(self.trigger_release)
        # Карточка тачскрина (нажатие на экран в MonitorDock) сама пишет
        # source.held каждый тик — ручная кнопка «Сигнал» здесь заблокирована,
        # как слайдер/спинбокс у X/Y-карточек координат (см. NumberInputWidget).
        self.signal_button.setEnabled(self.source.touch_role is None)
        layout.addWidget(self.signal_button)
        layout.addStretch(1)

        settings_button = QPushButton(self)
        settings_button.setObjectName("InputDock_settings_button")
        settings_button.setIcon(app_icon("settings"))
        settings_button.setIconSize(QSize(18, 18))
        settings_button.setFixedSize(34, 34)
        settings_button.setToolTip(t("common.settings"))
        settings_button.clicked.connect(self.settingsRequested)
        layout.addWidget(settings_button)

        delete_button = QPushButton(self)
        delete_button.setObjectName("InputDock_delete_button")
        delete_button.setIcon(app_icon("delete"))
        delete_button.setIconSize(QSize(18, 18))
        delete_button.setFixedSize(34, 34)
        delete_button.setToolTip(t("common.delete"))
        delete_button.clicked.connect(self.deleteRequested)
        delete_button.setEnabled(self.source.touch_role is None)
        layout.addWidget(delete_button)
        self.delete_button = delete_button

        self.update_visual()

    def _on_name_changed(self, text: str) -> None:
        self.source.name = text
        self.nameEdited.emit()

    def trigger_press(self) -> None:
        """Общий обработчик «нажали» — и для кнопки мышью, и для хоткея."""
        self.source.on_pressed()
        if self.source.button_type == "pulse":
            self._pulse_timer.start(PULSE_VISUAL_MS)
        self.update_visual()

    def trigger_release(self) -> None:
        self.source.on_released()
        self.update_visual()

    def _on_pulse_visual_timeout(self) -> None:
        self.update_visual()

    def update_visual(self) -> None:
        """Подсвечивает кнопку «Сигнал», когда источник активен (иконка
        radio_button_checked/unchecked вместо текста), и показывает хоткей в
        подсказке."""
        active = self.source.is_active_visual()
        self.signal_button.setIcon(app_icon("radio_button_checked" if active else "radio_button_unchecked"))
        self.signal_button.setProperty("active", active)
        style = self.signal_button.style()
        style.unpolish(self.signal_button)
        style.polish(self.signal_button)
        self.signal_button.update()

        hint = t(BUTTON_TYPE_LABELS.get(self.source.button_type, self.source.button_type))
        if self.source.hotkey:
            hint += t("input.hotkey_suffix", hotkey=self.source.hotkey)
        self.signal_button.setToolTip(hint)

    def update_after_settings(self) -> None:
        self.update_visual()


class BoolInputSettingsDialog(QDialog):
    """Настройки булева источника: тип кнопки и хоткей клавиатуры."""

    def __init__(self, source: BoolSource, parent: QWidget | None = None):
        super().__init__(parent)
        self.source = source
        self.setWindowTitle(t("input.button_settings_title", channel=source.channel))
        self.setMinimumWidth(320)

        form = QFormLayout(self)

        self.type_combo = QComboBox(self)
        for key in BUTTON_TYPES:
            self.type_combo.addItem(t(BUTTON_TYPE_LABELS.get(key, key)), key)
        form.addRow(t("input.button_type_label"), self.type_combo)

        hint = QLabel(t("input.hotkey_hint"), self)
        hint.setWordWrap(True)
        form.addRow(hint)

        key_row = QHBoxLayout()
        self.key_edit = QKeySequenceEdit(self)
        key_row.addWidget(self.key_edit, 1)
        clear_button = QPushButton(t("common.clear"), self)
        clear_button.clicked.connect(lambda: self.key_edit.clear())
        key_row.addWidget(clear_button)
        form.addRow(t("input.hotkey_label"), key_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

        self._load_from_source()

    def _load_from_source(self) -> None:
        source = self.source
        index = self.type_combo.findData(source.button_type)
        self.type_combo.setCurrentIndex(max(0, index))
        if source.hotkey:
            self.key_edit.setKeySequence(QKeySequence(source.hotkey))

    def accept(self) -> None:
        self.source.button_type = self.type_combo.currentData()
        sequence = self.key_edit.keySequence()
        if sequence.isEmpty():
            self.source.hotkey = ""
        else:
            self.source.hotkey = sequence.toString(QKeySequence.SequenceFormat.PortableText)
        super().accept()
