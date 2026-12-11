"""Карточка числового источника ввода и диалог её настроек.

Виджет — панель с закруглёнными углами: слева живое значение, в центре слайдер
(или спинбокс при «точном значении»), справа кнопки «настройки» и «удалить».
"""

import math

from PyQt6.QtCore import QSize, Qt, pyqtSignal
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
    QSlider,
    QWidget,
)

from src.i18n import t
from src.ui.app_icons import app_icon
from src.ui.input_sources import NumberSource
from src.ui.widgets.channel_name_badge import ChannelNameBadge

# Максимум дискретных позиций слайдера между min и max — защита от переполнения
# int при крошечном шаге (0.001 на диапазоне 0..1e6 дало бы миллиард позиций).
MAX_SLIDER_STEPS = 1_000_000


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


class NumberInputWidget(QWidget):
    """Карточка источника: значение | слайдер/спинбокс | настройки | удалить."""

    settingsRequested = pyqtSignal()
    deleteRequested = pyqtSignal()
    nameEdited = pyqtSignal()

    def __init__(self, source: NumberSource, parent: QWidget | None = None):
        super().__init__(parent)
        self.source = source
        source.widget = self
        self._step_count = 1
        self._build()

    def _build(self) -> None:
        self.setObjectName("InputDock_number_card")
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

        self.value_label = QLabel(self)
        self.value_label.setObjectName("InputDock_value_label")
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.value_label.setFixedWidth(52)
        layout.addWidget(self.value_label)

        self.slider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.valueChanged.connect(self._on_slider_changed)
        layout.addWidget(self.slider, 1)

        self.spinbox = QDoubleSpinBox(self)
        self.spinbox.setFixedWidth(120)
        self.spinbox.valueChanged.connect(self._on_spin_changed)
        layout.addWidget(self.spinbox)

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

        self.reconfigure()

    def _on_name_changed(self, text: str) -> None:
        self.source.name = text
        self.nameEdited.emit()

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
        """Переносит настройки источника в виджет (после диалога настроек)."""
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


class NumberInputSettingsDialog(QDialog):
    """Настройки числового источника: min/max/step, «точное значение»,
    «осциллирующее значение»."""

    def __init__(self, source: NumberSource, parent: QWidget | None = None):
        super().__init__(parent)
        self.source = source
        self.setWindowTitle(t("input.channel_settings_title", channel=source.channel))
        self.setMinimumWidth(320)

        form = QFormLayout(self)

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
        self.min_spin.setValue(min(source.minimum, source.maximum))
        self.max_spin.setValue(max(source.minimum, source.maximum))
        self.step_spin.setValue(source.step if source.step > 0 else 1.0)
        self.exact_check.setChecked(source.exact)
        self.oscillate_check.setChecked(source.oscillate)

    def accept(self) -> None:
        minimum = self.min_spin.value()
        maximum = self.max_spin.value()
        if minimum >= maximum:
            QMessageBox.warning(self, t("input.settings_title"), t("input.min_max_warning"))
            return
        self.source.minimum = minimum
        self.source.maximum = maximum
        self.source.step = self.step_spin.value()
        self.source.exact = self.exact_check.isChecked()
        self.source.oscillate = self.oscillate_check.isChecked()
        super().accept()
