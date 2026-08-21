from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QCheckBox, QFrame, QMenu, QToolButton, QVBoxLayout, QWidget, QWidgetAction

from src.i18n import t


class MultiFileSelectButton(QToolButton):
    """Кнопка-дропдаун с множественным выбором файлов проекта — выпадающее
    меню со списком чекбоксов (через `QWidgetAction`, а не обычные `QAction`,
    иначе меню закрывалось бы при каждом клике по чекбоксу).

    Значение (`value()`) — либо один из "спецпунктов" (`special_options`,
    например "не отправлять"/"во все" — взаимоисключающие между собой и с
    выбором файлов, как радиокнопки), либо непустой список выбранных файлов.
    Спецпункт нельзя снять напрямую кликом — только выбрав другой спецпункт
    или файл; а снятие последнего выбранного файла откатывает к первому
    спецпункту (обычно "не выбрано" по умолчанию).

    `icon` переключает кнопку в компактный "только иконка" режим (как
    кнопки тулбара `MainWindow` — например "Настройки запуска"): вместо
    текста с описанием выбора на самой кнопке показывается фиксированная
    иконка, а описание уходит во всплывающую подсказку (`tooltip_prefix` —
    необязательный статический префикс перед ней, поясняющий назначение
    кнопки, раз текст на ней самой больше не отображается).
    """

    selectionChanged = pyqtSignal(object)

    def __init__(
        self,
        special_options: list[tuple[str, str]],
        parent: QWidget | None = None,
        icon: QIcon | None = None,
        tooltip_prefix: str = "",
    ):
        super().__init__(parent)
        self._special_options = list(special_options)
        self._value: str | list[str] = special_options[0][0] if special_options else []
        self._tooltip_prefix = tooltip_prefix
        self._icon_only = icon is not None

        if icon is not None:
            self.setIcon(icon)
            self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self)
        self.setMenu(menu)

        self._container = QWidget(menu)
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(6, 6, 6, 6)
        self._layout.setSpacing(2)

        self._special_checks: dict[str, QCheckBox] = {}
        for value, label in self._special_options:
            check = QCheckBox(t(label), self._container)
            check.toggled.connect(lambda checked, v=value: self._on_special_toggled(v, checked))
            self._layout.addWidget(check)
            self._special_checks[value] = check

        if self._special_options:
            separator = QFrame(self._container)
            separator.setFrameShape(QFrame.Shape.HLine)
            self._layout.addWidget(separator)

        self._file_checks: dict[str, QCheckBox] = {}

        action = QWidgetAction(menu)
        action.setDefaultWidget(self._container)
        menu.addAction(action)

        self._apply_value_to_checks()
        self._update_button_text()

    def set_files(self, names: list[str]) -> None:
        """Пересоздаёт список файлов-чекбоксов (например, при изменении состава проекта)."""
        for check in self._file_checks.values():
            self._layout.removeWidget(check)
            check.deleteLater()
        self._file_checks.clear()

        for name in names:
            check = QCheckBox(name, self._container)
            check.toggled.connect(lambda checked, n=name: self._on_file_toggled(n, checked))
            self._layout.addWidget(check)
            self._file_checks[name] = check

        self._apply_value_to_checks()

    def set_value(self, value: str | list[str]) -> None:
        """Программная установка значения (для обновления из внешнего состояния) — не эмитит selectionChanged."""
        self._value = value
        self._apply_value_to_checks()
        self._update_button_text()

    def value(self) -> str | list[str]:
        return self._value

    def _apply_value_to_checks(self) -> None:
        checks = list(self._special_checks.values()) + list(self._file_checks.values())
        for check in checks:
            check.blockSignals(True)
        try:
            if isinstance(self._value, list):
                for name, check in self._file_checks.items():
                    check.setChecked(name in self._value)
                for check in self._special_checks.values():
                    check.setChecked(False)
            else:
                for value, check in self._special_checks.items():
                    check.setChecked(value == self._value)
                for check in self._file_checks.values():
                    check.setChecked(False)
        finally:
            for check in checks:
                check.blockSignals(False)

    def _on_special_toggled(self, value: str, checked: bool) -> None:
        if not checked:
            # Спецпункты ведут себя как радиокнопки — снять текущий напрямую
            # нельзя, только выбрав другой спецпункт или файл.
            check = self._special_checks[value]
            check.blockSignals(True)
            check.setChecked(True)
            check.blockSignals(False)
            return

        self._value = value
        for other_value, check in self._special_checks.items():
            if other_value != value:
                check.blockSignals(True)
                check.setChecked(False)
                check.blockSignals(False)
        for check in self._file_checks.values():
            check.blockSignals(True)
            check.setChecked(False)
            check.blockSignals(False)

        self._update_button_text()
        self.selectionChanged.emit(self._value)

    def _on_file_toggled(self, name: str, checked: bool) -> None:
        current = list(self._value) if isinstance(self._value, list) else []
        if checked and name not in current:
            current.append(name)
        elif not checked and name in current:
            current.remove(name)

        if not current:
            # Ни одного файла не выбрано — откат к первому спецпункту.
            self._value = self._special_options[0][0] if self._special_options else []
            self._apply_value_to_checks()
        else:
            self._value = current
            for check in self._special_checks.values():
                check.blockSignals(True)
                check.setChecked(False)
                check.blockSignals(False)

        self._update_button_text()
        self.selectionChanged.emit(self._value)

    def _update_button_text(self) -> None:
        if isinstance(self._value, list):
            if len(self._value) <= 2:
                text = ", ".join(self._value) if self._value else t("common.not_selected")
            else:
                text = t("common.files_selected", count=len(self._value))
        else:
            label = dict(self._special_options).get(self._value, str(self._value))
            text = t(label)

        if self._icon_only:
            # Иконка на кнопке не меняется — описание выбора уходит во
            # всплывающую подсказку, а не на саму (компактную) кнопку.
            self.setToolTip(f"{self._tooltip_prefix}{text}" if self._tooltip_prefix else text)
        else:
            self.setText(text)
