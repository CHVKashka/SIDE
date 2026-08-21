from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QApplication,
    QColorDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from src.i18n import t
from src.ui.widgets.base_dock_widget import BaseDockWidget

# Стандартная палитра (см. приложенный скриншот "Game Preset:") — 26 цветов,
# по 13 в двух рядах, взяты пиксель-в-пиксель с оригинала.
STANDARD_PALETTE = [
    "#FFFFFF", "#C2C3C7", "#969696", "#6E6E6E", "#454545", "#141414",
    "#8F0000", "#FF002B", "#FF7F27", "#FFA502", "#FFE727", "#00E232", "#009E1D",
    "#008331", "#29ADFF", "#0059FF", "#20337B", "#7E2553", "#FF77A8", "#FFCCAA",
    "#AB5236", "#3D1F1F", "#433428", "#455233", "#2D492E", "#243C55",
]

PALETTE_COLUMNS = 13
SWATCH_SIZE = 20


class ColorPickerDock(BaseDockWidget):
    """Док-окно подбора цвета: RGBA-редактор с живым превью, поля для
    копирования значения в форматах RGB/RGBA/HEX/Lua (`screen.setColor`),
    стандартная палитра (скриншот из игры) и своя палитра, которую можно
    пополнять кликом «Сохранить цвет» — она привязана не к файлу, а к
    проекту целиком и сохраняется в `project.json` (`Project.custom_palette`,
    см. `MainWindow._on_custom_palette_changed`/`set_custom_palette`).

    Док "тупой", как и остальные: сам не трогает `Project`, только хранит
    свою копию палитры и эмитит `customPaletteChanged` при её изменении —
    сохранение остаётся за `MainWindow`.
    """

    DEFAULT_AREA = Qt.DockWidgetArea.BottomDockWidgetArea

    customPaletteChanged = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(t("dock.color_picker.title"), parent)

    def _setup_ui(self) -> None:
        self._custom_colors: list[str] = []
        self._updating = False
        self._color = QColor(255, 255, 255, 255)

        self.content_layout.addLayout(self._build_editor_row())
        self.content_layout.addLayout(self._build_fields())

        self.content_layout.addWidget(QLabel(t("color_picker.standard_palette_label"), self.content))
        self.content_layout.addWidget(self._build_standard_palette())

        self._build_custom_palette_section()

        self.content_layout.addStretch(1)

        self._refresh_display()
        self._rebuild_custom_palette()

    # ---- редактор RGBA + превью ----
    def _build_editor_row(self) -> QHBoxLayout:
        row = QHBoxLayout()

        self._preview = QToolButton(self.content)
        self._preview.setObjectName("ColorPickerDock_preview")
        self._preview.setFixedSize(44, 44)
        self._preview.setAutoRaise(True)
        self._preview.setToolTip(t("color_picker.pick_system"))
        self._preview.clicked.connect(self._open_system_picker)
        row.addWidget(self._preview)

        channels = QGridLayout()
        channels.setSpacing(4)
        self._r_spin = self._make_channel_spin()
        self._g_spin = self._make_channel_spin()
        self._b_spin = self._make_channel_spin()
        self._a_spin = self._make_channel_spin()
        self._a_spin.setValue(255)
        for column, (label_key, spin) in enumerate(
            (
                ("color_picker.channel_r", self._r_spin),
                ("color_picker.channel_g", self._g_spin),
                ("color_picker.channel_b", self._b_spin),
                ("color_picker.channel_a", self._a_spin),
            )
        ):
            label = QLabel(t(label_key), self.content)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            channels.addWidget(label, 0, column)
            channels.addWidget(spin, 1, column)
            spin.valueChanged.connect(self._on_channel_edited)
        row.addLayout(channels)
        row.addStretch(1)
        return row

    def _make_channel_spin(self) -> QSpinBox:
        spin = QSpinBox(self.content)
        spin.setRange(0, 255)
        return spin

    def _on_channel_edited(self, _value: int = 0) -> None:
        if self._updating:
            return
        self._color = QColor(self._r_spin.value(), self._g_spin.value(), self._b_spin.value(), self._a_spin.value())
        self._refresh_display()

    def _open_system_picker(self) -> None:
        color = QColorDialog.getColor(
            self._color, self, t("color_picker.dialog_title"), QColorDialog.ColorDialogOption.ShowAlphaChannel
        )
        if color.isValid():
            self._set_color(color)

    def _set_color(self, color: QColor) -> None:
        """Программно задаёт текущий цвет (клик по палитре/системный диалог) —
        обновляет спинбоксы без повторного срабатывания `_on_channel_edited`."""
        self._color = QColor(color)
        self._updating = True
        try:
            self._r_spin.setValue(self._color.red())
            self._g_spin.setValue(self._color.green())
            self._b_spin.setValue(self._color.blue())
            self._a_spin.setValue(self._color.alpha())
        finally:
            self._updating = False
        self._refresh_display()

    # ---- копируемые поля ----
    def _build_fields(self) -> QVBoxLayout:
        layout = QVBoxLayout()
        self._rgb_field = self._add_copy_field(layout, t("color_picker.field_rgb"))
        self._rgba_field = self._add_copy_field(layout, t("color_picker.field_rgba"))
        self._hex_field = self._add_copy_field(layout, t("color_picker.field_hex"))
        self._lua_field = self._add_copy_field(layout, t("color_picker.field_lua"))
        return layout

    def _add_copy_field(self, layout: QVBoxLayout, label_text: str) -> QLineEdit:
        row = QHBoxLayout()
        label = QLabel(label_text, self.content)
        label.setFixedWidth(50)
        row.addWidget(label)
        field = QLineEdit(self.content)
        field.setReadOnly(True)
        row.addWidget(field, 1)
        copy_button = QPushButton(t("color_picker.copy"), self.content)
        copy_button.clicked.connect(lambda _checked=False, f=field: self._copy_to_clipboard(f))
        row.addWidget(copy_button)
        layout.addLayout(row)
        return field

    @staticmethod
    def _copy_to_clipboard(field: QLineEdit) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(field.text())

    def _refresh_display(self) -> None:
        r, g, b, a = self._color.red(), self._color.green(), self._color.blue(), self._color.alpha()
        hex_rgb = "#{:02X}{:02X}{:02X}".format(r, g, b)

        self._preview.setStyleSheet(
            f"QToolButton#ColorPickerDock_preview {{ background-color: {hex_rgb}; "
            "border: 1px solid #00000066; border-radius: 6px; }"
        )
        self._preview.setToolTip(f"{hex_rgb} — {t('color_picker.pick_system')}")

        self._rgb_field.setText(f"{r}, {g}, {b}")
        self._rgba_field.setText(f"{r}, {g}, {b}, {a}")
        self._hex_field.setText(hex_rgb)
        if a >= 255:
            lua_text = f"screen.setColor({r}, {g}, {b})"
        else:
            lua_text = f"screen.setColor({r}, {g}, {b}, {a})"
        self._lua_field.setText(lua_text)

    # ---- стандартная палитра (не редактируется) ----
    def _build_standard_palette(self) -> QWidget:
        container = QWidget(self.content)
        grid = QGridLayout(container)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        for index, hex_code in enumerate(STANDARD_PALETTE):
            swatch = self._make_swatch(hex_code, container)
            grid.addWidget(swatch, index // PALETTE_COLUMNS, index % PALETTE_COLUMNS)
        return container

    def _make_swatch(self, hex_code: str, parent: QWidget) -> QToolButton:
        swatch = QToolButton(parent)
        swatch.setFixedSize(SWATCH_SIZE, SWATCH_SIZE)
        swatch.setAutoRaise(True)
        swatch.setToolTip(hex_code)
        swatch.setStyleSheet(
            f"QToolButton {{ background-color: {hex_code}; border-radius: {SWATCH_SIZE // 2}px;"
            " border: 1px solid #00000066; }"
            "QToolButton:hover { border: 1px solid #FFFFFFAA; }"
        )
        swatch.clicked.connect(lambda _checked=False, hc=hex_code: self._set_color(QColor(hc)))
        return swatch

    # ---- своя палитра (сохраняется в проект) ----
    def _build_custom_palette_section(self) -> None:
        header = QHBoxLayout()
        header.addWidget(QLabel(t("color_picker.custom_palette_label"), self.content))
        save_button = QPushButton(t("color_picker.save_current"), self.content)
        save_button.clicked.connect(self._save_current_to_palette)
        header.addWidget(save_button)
        header.addStretch(1)
        self.content_layout.addLayout(header)

        self._custom_palette_container = QWidget(self.content)
        self._custom_palette_grid = QGridLayout(self._custom_palette_container)
        self._custom_palette_grid.setContentsMargins(0, 0, 0, 0)
        self._custom_palette_grid.setSpacing(4)
        self.content_layout.addWidget(self._custom_palette_container)

        self._empty_palette_label = QLabel(t("color_picker.custom_palette_empty"), self.content)
        self._empty_palette_label.setObjectName("ColorPickerDock_empty_label")
        self._empty_palette_label.setWordWrap(True)
        self.content_layout.addWidget(self._empty_palette_label)

    def _make_removable_swatch(self, hex_code: str) -> QToolButton:
        swatch = self._make_swatch(hex_code, self._custom_palette_container)
        swatch.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        swatch.customContextMenuRequested.connect(lambda _pos, hc=hex_code: self._remove_from_palette(hc))
        swatch.setToolTip(t("color_picker.remove_hint", hex=hex_code))
        return swatch

    def _rebuild_custom_palette(self) -> None:
        while self._custom_palette_grid.count():
            item = self._custom_palette_grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for index, hex_code in enumerate(self._custom_colors):
            swatch = self._make_removable_swatch(hex_code)
            self._custom_palette_grid.addWidget(swatch, index // PALETTE_COLUMNS, index % PALETTE_COLUMNS)
        self._empty_palette_label.setVisible(not self._custom_colors)

    def _save_current_to_palette(self) -> None:
        hex_code = "#{:02X}{:02X}{:02X}".format(self._color.red(), self._color.green(), self._color.blue())
        if hex_code in self._custom_colors:
            return
        self._custom_colors.append(hex_code)
        self._rebuild_custom_palette()
        self.customPaletteChanged.emit(list(self._custom_colors))

    def _remove_from_palette(self, hex_code: str) -> None:
        if hex_code not in self._custom_colors:
            return
        self._custom_colors.remove(hex_code)
        self._rebuild_custom_palette()
        self.customPaletteChanged.emit(list(self._custom_colors))

    def set_custom_palette(self, colors: list[str]) -> None:
        """Программно загружает палитру проекта (при открытии/создании
        проекта) — не эмитит `customPaletteChanged` (вызывается MainWindow
        для отображения, а не в ответ на действие пользователя)."""
        seen: set[str] = set()
        deduped: list[str] = []
        for color in colors:
            upper = str(color).upper()
            if upper not in seen:
                seen.add(upper)
                deduped.append(upper)
        self._custom_colors = deduped
        self._rebuild_custom_palette()
