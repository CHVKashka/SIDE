"""Окно «Что нового»: журнал изменений после обновления программы.

Показывается один раз при первом запуске новой версии (вызывает
`MainWindow`). Принимает либо плоский список строк для одной версии,
либо список пар ``(версия, изменения)`` — например, результат
``src.changelog.changes_between`` — и тогда выводит заголовок для каждой
версии.
"""

from __future__ import annotations

from html import escape

from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from src.i18n import t


def _heading_text(version: str) -> str:
    """Заголовок версии по локали ``changelog.version``.

    Если в локали нет плейсхолдера ``{version}`` (или ключ ещё не
    переведён), номер версии дописывается вручную — пользователь в любом
    случае должен видеть, о какой версии идёт речь.
    """
    heading = t("changelog.version", version=version)
    if version not in heading:
        heading = f"{heading} {version}"
    return heading


class ChangelogDialog(QDialog):
    """Окно с журналом изменений и кнопкой «Закрыть».

    Вызывающий код может открыть его как модально (``exec()``), так и
    немодально (``show()``) — «Закрыть» в обоих случаях закрывает окно.
    """

    def __init__(
        self,
        version: str,
        changes: list[tuple[str, list[str]]] | list[str],
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.version = version
        self.setWindowTitle(t("changelog.title"))
        self.resize(620, 520)

        self.text_browser = QTextBrowser(self)
        self.text_browser.setOpenExternalLinks(False)
        self.text_browser.setHtml(self._build_html(version, changes))

        self.close_button = QPushButton(t("changelog.close"), self)
        self.close_button.setAutoDefault(False)
        self.close_button.setDefault(False)
        self.close_button.clicked.connect(self.accept)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)

        layout = QVBoxLayout(self)
        layout.addWidget(self.text_browser, 1)
        layout.addLayout(buttons)

    @staticmethod
    def _is_grouped(changes: object) -> bool:
        """Похож ли ``changes`` на список пар ``(версия, строки)``."""
        if not isinstance(changes, (list, tuple)) or not changes:
            return False
        return all(
            isinstance(item, (tuple, list))
            and len(item) == 2
            and isinstance(item[0], str)
            and isinstance(item[1], (list, tuple))
            for item in changes
        )

    def _build_html(
        self,
        version: str,
        changes: list[tuple[str, list[str]]] | list[str],
    ) -> str:
        if self._is_grouped(changes):
            sections = [(str(v), [str(line) for line in lines]) for v, lines in changes]  # type: ignore[union-attr]
        else:
            flat = [str(line) for line in changes] if changes else []
            sections = [(version, flat)]

        parts = ["<html><body>"]
        for section_version, lines in sections:
            parts.append(f"<h2>{escape(_heading_text(section_version))}</h2>")
            if lines:
                parts.append("<ul>")
                for line in lines:
                    parts.append(f"<li>{escape(line)}</li>")
                parts.append("</ul>")
        parts.append("</body></html>")
        return "".join(parts)
