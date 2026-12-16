"""Карточка булева источника ввода и диалог её настроек.

Виджет — панель с закруглёнными углами: слева кнопка «настройки», в центре
большая кнопка «Сигнал», справа красная кнопка «удалить». Кнопка «Сигнал»
работает по типу из настроек: toggle (переключение), push (зажатие), pulse
(одно нажатие = один тик). Хоткей клавиатуры дублирует нажатие кнопки —
обрабатывает InputDock через фильтр событий всего приложения.
"""

from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, QSize, QTimer, Qt, pyqtSignal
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
    QSizePolicy,
    QVBoxLayout,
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

# Анимация разворачивания панели настроек и задержка применения ввода.
SETTINGS_ANIMATION_MS = 180
SETTINGS_APPLY_DELAY_MS = 250
SETTINGS_PANEL_MARGIN = 8


class BoolInputWidget(QWidget):
    """Карточка источника: настройки | Сигнал | удалить."""

    settingsChanged = pyqtSignal()
    deleteRequested = pyqtSignal()
    nameEdited = pyqtSignal()
    expandedChanged = pyqtSignal(bool)

    def __init__(self, source: BoolSource, parent: QWidget | None = None):
        super().__init__(parent)
        self.source = source
        source.widget = self
        self._settings_expanded = False

        self._pulse_timer = QTimer(self)
        self._pulse_timer.setSingleShot(True)
        self._pulse_timer.timeout.connect(self._on_pulse_visual_timeout)

        self._build()

    def _build(self) -> None:
        self.setObjectName("InputDock_bool_card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._header = QWidget(self)
        self._header.setObjectName("InputDock_bool_header")
        self._header.setFixedHeight(56)
        layout = QHBoxLayout(self._header)
        layout.setContentsMargins(8, 4, 6, 4)
        layout.setSpacing(4)
        root.addWidget(self._header)

        self.channel_badge = QLabel(str(self.source.channel), self._header)
        self.channel_badge.setObjectName("InputDock_channel_badge")
        self.channel_badge.setFixedSize(30, 30)
        self.channel_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.channel_badge)

        self.name_badge = ChannelNameBadge(self._header, "InputDock_name_badge")
        self.name_badge.set_name(self.source.name)
        self.name_badge.nameChanged.connect(self._on_name_changed)
        layout.addWidget(self.name_badge)

        self.signal_button = QPushButton(self._header)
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

        self.settings_button = QPushButton(self._header)
        self.settings_button.setObjectName("InputDock_settings_button")
        self.settings_button.setIcon(app_icon("settings"))
        self.settings_button.setIconSize(QSize(18, 18))
        self.settings_button.setFixedSize(34, 34)
        self.settings_button.setCheckable(True)
        self.settings_button.setToolTip(t("common.settings"))
        self.settings_button.clicked.connect(self._toggle_settings)
        layout.addWidget(self.settings_button)

        delete_button = QPushButton(self._header)
        delete_button.setObjectName("InputDock_delete_button")
        delete_button.setIcon(app_icon("delete"))
        delete_button.setIconSize(QSize(18, 18))
        delete_button.setFixedSize(34, 34)
        delete_button.setToolTip(t("common.delete"))
        delete_button.clicked.connect(self.deleteRequested)
        delete_button.setEnabled(self.source.touch_role is None)
        layout.addWidget(delete_button)
        self.delete_button = delete_button

        self.settings_panel = QWidget(self)
        self.settings_panel.setObjectName("InputDock_bool_settings_panel")
        self.settings_panel.setMinimumHeight(0)
        self.settings_panel.setMaximumHeight(0)
        self.settings_panel.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        panel_layout = QVBoxLayout(self.settings_panel)
        panel_layout.setContentsMargins(
            SETTINGS_PANEL_MARGIN, SETTINGS_PANEL_MARGIN,
            SETTINGS_PANEL_MARGIN, SETTINGS_PANEL_MARGIN,
        )
        panel_layout.setSpacing(0)
        self.settings_form = BoolInputSettingsForm(self.source, self.settings_panel)
        panel_layout.addWidget(self.settings_form)
        self.settings_panel.setVisible(False)
        root.addWidget(self.settings_panel)

        self._settings_animation = QPropertyAnimation(self.settings_panel, b"maximumHeight", self)
        self._settings_animation.setDuration(SETTINGS_ANIMATION_MS)
        self._settings_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._settings_animation.finished.connect(self._on_settings_animation_finished)
        self.settings_form.settingsChanged.connect(self._on_settings_changed)

        self.update_visual()

    def _on_name_changed(self, text: str) -> None:
        self.source.name = text
        self.nameEdited.emit()

    def _on_settings_changed(self) -> None:
        self.update_after_settings()
        self.settingsChanged.emit()

    def _toggle_settings(self, _checked: bool = False) -> None:
        self.set_settings_expanded(not self._settings_expanded)

    def is_settings_expanded(self) -> bool:
        return self._settings_expanded

    def set_settings_expanded(self, expanded: bool, animated: bool = True) -> None:
        """Разворачивает/сворачивает панель настроек под основной строкой."""
        if expanded == self._settings_expanded:
            return
        if not expanded and not self.settings_form.flush():
            self.settings_button.setChecked(True)
            self._settings_expanded = True
            return

        self._settings_expanded = expanded
        self.settings_button.setChecked(expanded)
        self.settings_button.setToolTip(
            t("input.settings_collapse") if expanded else t("common.settings")
        )
        self._settings_animation.stop()

        if expanded:
            self.settings_form.load_from_source()
            self.settings_panel.setVisible(True)
            self.settings_panel.layout().activate()
            target = self.settings_panel.sizeHint().height()
            if target <= 0:
                target = self.settings_form.sizeHint().height() + 2 * SETTINGS_PANEL_MARGIN
            start = self.settings_panel.maximumHeight()
            if start <= 0 or start > target:
                start = 0
            self.settings_panel.setMaximumHeight(start)
            if animated:
                self._settings_animation.setStartValue(start)
                self._settings_animation.setEndValue(target)
                self._settings_animation.start()
            else:
                self.settings_panel.setMaximumHeight(target)
                self._on_settings_animation_finished()
        else:
            start = self.settings_panel.height()
            if start <= 0:
                start = self.settings_panel.maximumHeight()
            if animated and start > 0:
                self._settings_animation.setStartValue(start)
                self._settings_animation.setEndValue(0)
                self._settings_animation.start()
            else:
                self.settings_panel.setMaximumHeight(0)
                self._on_settings_animation_finished()
        self.updateGeometry()

    def _on_settings_animation_finished(self) -> None:
        if self._settings_expanded:
            self.settings_panel.setMaximumHeight(16777215)
            self.updateGeometry()
            self.expandedChanged.emit(True)
        else:
            self.settings_panel.setVisible(False)
            self.settings_panel.setMaximumHeight(0)
            self.updateGeometry()
            self.expandedChanged.emit(False)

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


class BoolInputSettingsForm(QWidget):
    """Поля настроек булева источника (для встроенной панели и диалога)."""

    settingsChanged = pyqtSignal()

    def __init__(self, source: BoolSource, parent: QWidget | None = None):
        super().__init__(parent)
        self.source = source
        self._loading = False
        self._last_apply_changed = False
        self._apply_timer = QTimer(self)
        self._apply_timer.setSingleShot(True)
        self._apply_timer.setInterval(SETTINGS_APPLY_DELAY_MS)
        self._apply_timer.timeout.connect(self._apply_now)

        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(6)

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
        self.clear_button = QPushButton(t("common.clear"), self)
        self.clear_button.clicked.connect(self._clear_hotkey)
        key_row.addWidget(self.clear_button)
        form.addRow(t("input.hotkey_label"), key_row)

        self.type_combo.currentIndexChanged.connect(self._schedule_apply)
        self.key_edit.keySequenceChanged.connect(self._schedule_apply)

        self.load_from_source()

    def load_from_source(self) -> None:
        source = self.source
        self._loading = True
        try:
            index = self.type_combo.findData(source.button_type)
            self.type_combo.setCurrentIndex(max(0, index))
            if source.hotkey:
                self.key_edit.setKeySequence(QKeySequence(source.hotkey))
            else:
                self.key_edit.clear()
        finally:
            self._loading = False

    def _schedule_apply(self, *_args) -> None:
        if self._loading:
            return
        self._apply_timer.start()

    def _apply_now(self) -> None:
        self._apply_timer.stop()
        if self.apply_to_source() and self._last_apply_changed:
            self.settingsChanged.emit()

    def _clear_hotkey(self) -> None:
        self.key_edit.clear()
        self._apply_now()

    def flush(self) -> bool:
        """Применяет отложенные изменения немедленно (например, при сворачивании)."""
        self._apply_timer.stop()
        if not self.apply_to_source():
            return False
        if self._last_apply_changed:
            self.settingsChanged.emit()
        return True

    def apply_to_source(self) -> bool:
        button_type = self.type_combo.currentData()
        sequence = self.key_edit.keySequence()
        if sequence.isEmpty():
            hotkey = ""
        else:
            hotkey = sequence.toString(QKeySequence.SequenceFormat.PortableText)
        self._last_apply_changed = (
            self.source.button_type != button_type or self.source.hotkey != hotkey
        )
        self.source.button_type = button_type
        self.source.hotkey = hotkey
        return True


class BoolInputSettingsDialog(QDialog):
    """Настройки булева источника: тип кнопки и хоткей клавиатуры
    (диалог-обёртка над BoolInputSettingsForm)."""

    def __init__(self, source: BoolSource, parent: QWidget | None = None):
        super().__init__(parent)
        self.source = source
        self.setWindowTitle(t("input.button_settings_title", channel=source.channel))
        self.setMinimumWidth(320)

        layout = QVBoxLayout(self)
        self.form = BoolInputSettingsForm(source, self)
        layout.addWidget(self.form)

        self.type_combo = self.form.type_combo
        self.key_edit = self.form.key_edit

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def accept(self) -> None:
        if not self.form.apply_to_source():
            return
        super().accept()
