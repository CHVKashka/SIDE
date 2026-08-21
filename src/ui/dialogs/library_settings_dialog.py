from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.i18n import t
from src.lua import libraries


class LibrarySettingsDialog(QDialog):
    """Настройка библиотек для ОДНОГО файла проекта (открывается по ПКМ на
    файле в дереве проекта -> «Настройка библиотек»).

    По строке на каждую существующую библиотеку, две независимые кнопки
    справа от названия:

    - «Включить»/«Выключить» — machine-wide переключатель (общий для всех
      проектов на этой машине, а не только для этого файла): даёт автонабор
      и зелёную подсветку функций библиотеки в файлах проекта, И делает эти
      функции вызываемыми при запуске симуляции — даже если их текст ещё не
      вставлен физически в файл (см. `Simulator._load_enabled_libraries`).
      То есть включённой библиотеки достаточно, чтобы код скомпилировался и
      запустился; кнопка «Вставить» ниже нужна, только когда текст функции
      должен реально попасть в файл (например, для финального экспорта в игру,
      где ограничение в 8048 символов не позволяет держать библиотеки отдельно).
    - «Вставить»/«Удалить» — переключатель, привязанный именно к ЭТОМУ файлу:
      «Вставить» копирует использованные (+ транзитивно зависимые) функции
      библиотеки в начало текста файла, «Удалить» убирает ранее вставленный
      блок обратно (см. `src.lua.libraries.apply_library`/`remove_library`).
      Подпись кнопки отражает текущее состояние и меняется сразу после клика.

    Диалог не буферизует правки до «Закрыть» — каждый клик применяется
    немедленно: `libraryEnabledToggled` испускается сразу при переключении
    кнопки «Включить»/«Выключить», `libraryInserted`/`libraryRemoved` — сразу
    после того, как текст файла обновлён локально (`self._text`), с самим
    новым текстом файла в payload'е — `MainWindow` записывает его в правильное
    место (буфер редактора, если файл сейчас открыт активной вкладкой, иначе
    прямо в `Project.files`) и помечает файл несохранённым. Единственная
    кнопка внизу — «Закрыть», без семантики ОК/Отмена (отменять нечего — всё
    уже применено)."""

    libraryEnabledToggled = pyqtSignal(str, bool)
    libraryInserted = pyqtSignal(str, str, list)
    libraryRemoved = pyqtSignal(str, str)

    def __init__(
        self,
        filename: str,
        library_names: list[str],
        enabled_libraries: set[str],
        text: str,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(t("dialog.library_settings.title", filename=filename))
        self.resize(460, 420)
        self._text = text
        # Текущее состояние кнопки «Включить»/«Выключить» по каждой
        # библиотеке — в отличие от кнопки «Вставить»/«Удалить» (её состояние
        # всегда можно вычислить прямо из `self._text`, см. `_is_inserted`),
        # включённость нигде в тексте файла не отражается, поэтому её нужно
        # хранить отдельно.
        self._enabled_state: dict[str, bool] = {name: name in enabled_libraries for name in library_names}
        self._enable_buttons: dict[str, QPushButton] = {}
        self._insert_buttons: dict[str, QPushButton] = {}

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        container = QWidget(scroll)
        rows_layout = QVBoxLayout(container)

        if not library_names:
            rows_layout.addWidget(QLabel(t("dialog.library_settings.empty"), container))
        for name in library_names:
            rows_layout.addLayout(self._build_row(name, container))
        rows_layout.addStretch(1)
        scroll.setWidget(container)

        layout = QVBoxLayout(self)
        layout.addWidget(scroll)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _build_row(self, name: str, parent: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(QLabel(name, parent), 1)

        enable_button = QPushButton(parent)
        enable_button.setToolTip(t("dialog.library_settings.enable_tooltip"))
        enable_button.clicked.connect(lambda _checked=False, n=name: self._on_enable_clicked(n))
        self._enable_buttons[name] = enable_button
        self._update_enable_label(name)
        row.addWidget(enable_button)

        insert_button = QPushButton(parent)
        insert_button.clicked.connect(lambda _checked=False, n=name: self._on_insert_clicked(n))
        self._insert_buttons[name] = insert_button
        self._update_insert_label(name)
        row.addWidget(insert_button)

        return row

    def _is_inserted(self, name: str) -> bool:
        return libraries.applied_block(self._text, name) is not None

    def _update_enable_label(self, name: str) -> None:
        self._enable_buttons[name].setText(
            t("dialog.library_settings.disable") if self._enabled_state[name] else t("dialog.library_settings.enable")
        )

    def _update_insert_label(self, name: str) -> None:
        self._insert_buttons[name].setText(
            t("libraries.disable") if self._is_inserted(name) else t("libraries.apply")
        )

    def _on_enable_clicked(self, name: str) -> None:
        enabled = not self._enabled_state[name]
        self._enabled_state[name] = enabled
        self._update_enable_label(name)
        self.libraryEnabledToggled.emit(name, enabled)

    def _on_insert_clicked(self, name: str) -> None:
        if self._is_inserted(name):
            self._text = libraries.remove_library(self._text, name)
            self._update_insert_label(name)
            self.libraryRemoved.emit(name, self._text)
            return

        try:
            libraries.read_library(name)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, self.windowTitle(), str(error))
            return
        # Функции `name` плюс всё, что она подключает через `include(...)` —
        # одним словарём, чтобы вставка захватывала и чужую библиотеку, если
        # `name` реально пользуется её функциями (см. докстринг
        # `libraries.collect_functions_with_includes`).
        functions = libraries.collect_functions_with_includes(name)
        used = libraries.functions_used(self._text, functions)
        if not used:
            QMessageBox.information(self, self.windowTitle(), t("msg.library.not_used", name=name))
            return
        self._text = libraries.apply_library(self._text, name, functions, used)
        self._update_insert_label(name)
        self.libraryInserted.emit(name, self._text, used)
