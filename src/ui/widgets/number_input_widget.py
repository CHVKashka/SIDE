"""Карточка числового источника ввода и её встроенная панель настроек.

Виджет — панель с закруглёнными углами: слева живое значение, в центре слайдер
(или спинбокс при «точном значении»), справа кнопки «настройки» и «удалить».
Кнопка «настройки» плавно разворачивает карточку вниз: под основной строкой
появляется более серая зона с параметрами источника (min/max/step, точное
значение, осцилляция).
"""

import math

from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, QSize, QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from src.i18n import t
from src.ui.app_icons import app_icon
from src.ui.input_sources import NumberSource
from src.ui.widgets.channel_name_badge import ChannelNameBadge

# Максимум дискретных позиций слайдера между min и max — защита от переполнения
# int при крошечном шаге (0.001 на диапазоне 0..1e6 дало бы миллиард позиций).
MAX_SLIDER_STEPS = 1_000_000

# Анимация разворачивания панели настроек и задержка применения ввода.
SETTINGS_ANIMATION_MS = 180
SETTINGS_APPLY_DELAY_MS = 250
SETTINGS_PANEL_MARGIN = 8


def clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))


def format_number(value: float) -> str:
    """Компактный вывод: целые без дробной части, дробные с точностью 6 знаков.

    NaN/±Inf (в Lua это `0/0` и `1/0` — например, деление на длину нулевого
    вектора) выводятся как есть: `int()` от них бросается, а необработанное
    исключение в слоте тика PyQt аварийно завершает всё приложение."""
    if not math.isfinite(value):
        return str(value)
    if value == int(value) and abs(value) < 1e15:
        return str(int(value))
    return f"{value:.6g}"


def decimals_for(step: float) -> int:
    """Число знаков после запятой в спинбоксе под шаг (0..6)."""
    if step <= 0 or step >= 1:
        return 0
    text = f"{step:.6f}".rstrip("0")
    if text.endswith("."):
        return 0
    return min(6, len(text.split(".")[1]))


class NumberInputSettingsForm(QWidget):
    """Поля настроек числового источника (для встроенной панели и диалога)."""

    settingsChanged = pyqtSignal()

    def __init__(self, source: NumberSource, parent: QWidget | None = None):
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

        self.min_spin = QDoubleSpinBox(self)
        self.min_spin.setRange(-1_000_000, 1_000_000)
        self.min_spin.setDecimals(3)
        form.addRow(t("input.minimum"), self.min_spin)

        self.max_spin = QDoubleSpinBox(self)
        self.max_spin.setRange(-1_000_000, 1_000_000)
        self.max_spin.setDecimals(3)
        form.addRow(t("input.maximum"), self.max_spin)

        self.step_spin = QDoubleSpinBox(self)
        self.step_spin.setRange(0.000001, 1_000_000)
        self.step_spin.setDecimals(6)
        form.addRow(t("input.step"), self.step_spin)

        self.exact_check = QCheckBox(t("input.exact_check"), self)
        form.addRow(self.exact_check)

        self.oscillate_check = QCheckBox(t("input.oscillate_check"), self)
        form.addRow(self.oscillate_check)

        for spin in (self.min_spin, self.max_spin, self.step_spin):
            spin.valueChanged.connect(self._schedule_apply)
        self.exact_check.toggled.connect(self._schedule_apply)
        self.oscillate_check.toggled.connect(self._schedule_apply)

        self.load_from_source()

    def load_from_source(self) -> None:
        source = self.source
        self._loading = True
        try:
            self.min_spin.setValue(min(source.minimum, source.maximum))
            self.max_spin.setValue(max(source.minimum, source.maximum))
            self.step_spin.setValue(source.step if source.step > 0 else 1.0)
            self.exact_check.setChecked(source.exact)
            self.oscillate_check.setChecked(source.oscillate)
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

    def flush(self) -> bool:
        """Применяет отложенные изменения немедленно (например, при сворачивании)."""
        self._apply_timer.stop()
        if not self.apply_to_source():
            return False
        if self._last_apply_changed:
            self.settingsChanged.emit()
        return True

    def apply_to_source(self) -> bool:
        minimum = self.min_spin.value()
        maximum = self.max_spin.value()
        if minimum >= maximum:
            QMessageBox.warning(self, t("input.settings_title"), t("input.min_max_warning"))
            return False
        step = self.step_spin.value()
        exact = self.exact_check.isChecked()
        oscillate = self.oscillate_check.isChecked()
        self._last_apply_changed = (
            self.source.minimum != minimum
            or self.source.maximum != maximum
            or self.source.step != step
            or self.source.exact != exact
            or self.source.oscillate != oscillate
        )
        self.source.minimum = minimum
        self.source.maximum = maximum
        self.source.step = step
        self.source.exact = exact
        self.source.oscillate = oscillate
        return True


class NumberInputSettingsDialog(QDialog):
    """Настройки числового источника: min/max/step, «точное значение»,
    «осциллирующее значение» (диалог-обёртка над NumberInputSettingsForm)."""

    def __init__(self, source: NumberSource, parent: QWidget | None = None):
        super().__init__(parent)
        self.source = source
        self.setWindowTitle(t("input.channel_settings_title", channel=source.channel))
        self.setMinimumWidth(320)

        layout = QVBoxLayout(self)
        self.form = NumberInputSettingsForm(source, self)
        layout.addWidget(self.form)

        self.min_spin = self.form.min_spin
        self.max_spin = self.form.max_spin
        self.step_spin = self.form.step_spin
        self.exact_check = self.form.exact_check
        self.oscillate_check = self.form.oscillate_check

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


class NumberInputWidget(QWidget):
    """Карточка источника: значение | слайдер/спинбокс | настройки | удалить."""

    settingsChanged = pyqtSignal()
    deleteRequested = pyqtSignal()
    nameEdited = pyqtSignal()
    expandedChanged = pyqtSignal(bool)

    def __init__(self, source: NumberSource, parent: QWidget | None = None):
        super().__init__(parent)
        self.source = source
        source.widget = self
        self._step_count = 1
        self._settings_expanded = False
        self._build()

    def _build(self) -> None:
        self.setObjectName("InputDock_number_card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._header = QWidget(self)
        self._header.setObjectName("InputDock_number_header")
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

        self.value_label = QLabel(self._header)
        self.value_label.setObjectName("InputDock_value_label")
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.value_label.setFixedWidth(52)
        layout.addWidget(self.value_label)

        self.slider = QSlider(Qt.Orientation.Horizontal, self._header)
        self.slider.valueChanged.connect(self._on_slider_changed)
        layout.addWidget(self.slider, 1)

        self.spinbox = QDoubleSpinBox(self._header)
        self.spinbox.setFixedWidth(120)
        self.spinbox.valueChanged.connect(self._on_spin_changed)
        layout.addWidget(self.spinbox)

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
        self.settings_panel.setObjectName("InputDock_number_settings_panel")
        self.settings_panel.setMinimumHeight(0)
        self.settings_panel.setMaximumHeight(0)
        self.settings_panel.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        panel_layout = QVBoxLayout(self.settings_panel)
        panel_layout.setContentsMargins(
            SETTINGS_PANEL_MARGIN, SETTINGS_PANEL_MARGIN,
            SETTINGS_PANEL_MARGIN, SETTINGS_PANEL_MARGIN,
        )
        panel_layout.setSpacing(0)
        self.settings_form = NumberInputSettingsForm(self.source, self.settings_panel)
        panel_layout.addWidget(self.settings_form)
        self.settings_panel.setVisible(False)
        root.addWidget(self.settings_panel)

        self._settings_animation = QPropertyAnimation(self.settings_panel, b"maximumHeight", self)
        self._settings_animation.setDuration(SETTINGS_ANIMATION_MS)
        self._settings_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._settings_animation.finished.connect(self._on_settings_animation_finished)
        self.settings_form.settingsChanged.connect(self._on_settings_changed)

        self.reconfigure()

    def _on_name_changed(self, text: str) -> None:
        self.source.name = text
        self.nameEdited.emit()

    def _on_settings_changed(self) -> None:
        self.reconfigure()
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
            # Невалидный диапазон: оставляем панель открытой, чтобы пользователь
            # мог исправить значения (QMessageBox уже показан в apply_to_source).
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

    # ---- значение <-> виджет ----
    def _step(self) -> float:
        return (self.source.maximum - self.source.minimum) / self._step_count

    def _value_to_slider(self, value: float) -> int:
        span = self.source.maximum - self.source.minimum
        if span <= 0:
            return 0
        return int(round((value - self.source.minimum) / span * self._step_count))

    def _slider_to_value(self, slider_value: int) -> float:
        return clamp(self.source.minimum + slider_value * self._step(), self.source.minimum, self.source.maximum)

    def _on_slider_changed(self, slider_value: int) -> None:
        self.source.value = self._slider_to_value(slider_value)
        self._update_label()

    def _on_spin_changed(self, value: float) -> None:
        self.source.value = value
        self._update_label()

    def _update_label(self) -> None:
        self.value_label.setText(format_number(self.source.value))

    def reconfigure(self) -> None:
        """Переносит настройки источника в виджет (после изменения параметров)."""
        minimum = min(self.source.minimum, self.source.maximum)
        maximum = max(self.source.minimum, self.source.maximum)
        span = maximum - minimum
        step = self.source.step if self.source.step > 0 else 1.0
        if span <= 0:
            span = 1.0
            step = 1.0
        self._step_count = max(1, min(int(round(span / step)), MAX_SLIDER_STEPS))

        self.source.value = clamp(self.source.value, minimum, maximum)
        self.slider.blockSignals(True)
        self.slider.setRange(0, self._step_count)
        self.slider.setValue(self._value_to_slider(self.source.value))
        self.slider.blockSignals(False)

        self.spinbox.blockSignals(True)
        self.spinbox.setRange(minimum, maximum)
        self.spinbox.setSingleStep(step)
        self.spinbox.setDecimals(decimals_for(step))
        self.spinbox.setValue(self.source.value)
        self.spinbox.blockSignals(False)

        self.slider.setVisible(not self.source.exact)
        self.spinbox.setVisible(self.source.exact)
        locked = self.source.oscillate or self.source.touch_role is not None
        self.slider.setEnabled(not locked)
        self.spinbox.setEnabled(not locked)
        self.delete_button.setEnabled(self.source.touch_role is None)
        self.update_display()

    def update_display(self) -> None:
        """Обновляет подписи и позицию слайдера/спинбокса (каждый тик при
        осцилляции, чтобы значение «жило» на экране)."""
        self._update_label()
        if not (self.source.oscillate or self.source.touch_role):
            return
        if self.source.exact:
            self.spinbox.blockSignals(True)
            self.spinbox.setValue(self.source.value)
            self.spinbox.blockSignals(False)
        else:
            self.slider.blockSignals(True)
            self.slider.setValue(self._value_to_slider(self.source.value))
            self.slider.blockSignals(False)
