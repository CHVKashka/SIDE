from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QSpinBox

from src.i18n import t

# Мягкая защита от опечаток (0, отрицательные, случайно дописанный лишний
# ноль) — не заявленные лимиты игры/движка: кастомные экраны добавляют моды,
# и их реальный диапазон размеров нам не известен и не проверяется нигде
# дальше по цепочке (SimulatorNetwork.set_screen_size принимает любые
# положительные width/height как есть).
MIN_BLOCKS = 1
MAX_BLOCKS = 64
MIN_RESOLUTION_PX = 1
MAX_RESOLUTION_PX = 99999


class AddScreenSizeDialog(QDialog):
    """Добавление кастомного размера экрана монитора (моды, добавляющие
    свои экраны — см. `MonitorDock.SIZE_PRESETS`/`BLOCK_PX` для ванильных).

    Физический размер (в блоках, как в редакторе техники) и пиксельное
    разрешение экрана — два независимых поля, а не одно, как у ванильных
    экранов, где разрешение всегда получается из блоков умножением на
    `BLOCK_PX` (32px/блок). У модовых экранов эта пропорция не гарантирована:
    экран может физически занимать, например, 2×2 блока в технике, но
    рендерить в разрешении в несколько раз выше блочного эквивалента —
    поэтому оба параметра запрашиваются отдельно."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("dialog.add_screen_size.title"))

        self.blocks_width_spin = QSpinBox(self)
        self.blocks_width_spin.setRange(MIN_BLOCKS, MAX_BLOCKS)
        self.blocks_width_spin.setValue(MIN_BLOCKS)

        self.blocks_height_spin = QSpinBox(self)
        self.blocks_height_spin.setRange(MIN_BLOCKS, MAX_BLOCKS)
        self.blocks_height_spin.setValue(MIN_BLOCKS)

        self.width_spin = QSpinBox(self)
        self.width_spin.setRange(MIN_RESOLUTION_PX, MAX_RESOLUTION_PX)
        self.width_spin.setValue(MIN_RESOLUTION_PX)
        self.width_spin.setSuffix(" px")

        self.height_spin = QSpinBox(self)
        self.height_spin.setRange(MIN_RESOLUTION_PX, MAX_RESOLUTION_PX)
        self.height_spin.setValue(MIN_RESOLUTION_PX)
        self.height_spin.setSuffix(" px")

        layout = QFormLayout(self)
        layout.addRow(t("dialog.add_screen_size.blocks_width"), self.blocks_width_spin)
        layout.addRow(t("dialog.add_screen_size.blocks_height"), self.blocks_height_spin)
        layout.addRow(t("dialog.add_screen_size.resolution_width"), self.width_spin)
        layout.addRow(t("dialog.add_screen_size.resolution_height"), self.height_spin)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _on_accept(self) -> None:
        # QSpinBox сам не пускает значения за пределы своих range() —
        # отдельная проверка тут не нужна, диалог всегда закрывается с
        # валидными числами.
        self.accept()

    def blocks(self) -> tuple[int, int]:
        return self.blocks_width_spin.value(), self.blocks_height_spin.value()

    def resolution_px(self) -> tuple[int, int]:
        return self.width_spin.value(), self.height_spin.value()
