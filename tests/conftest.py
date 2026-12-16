"""Общая обвязка тестов.

Запуск из корня проекта:  .venv\\Scripts\\python.exe -m pytest

* Qt работает в offscreen-режиме — окно и виджеты создаются без дисплея.
* Все «машинные» хранилища — `config/settings.ini`, папки `libraries/` и
  `themes/`, кэши статистики автонабора — подменяются временными: тесты
  никогда не трогают реальные настройки, библиотеки и темы пользователя.
* Модальные диалоги (вопросы о сохранении, ввод имени, выбор папки/цвета)
  заменяются заглушками — настоящий диалог открыл бы вложенный цикл событий,
  и тест завис бы на нём навсегда.
"""

import gc
import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.engine.map import map_renderer
from src.i18n import DEFAULT_LANGUAGE
from src.lua import libraries as libraries_mod
from src.ui import settings as settings_mod
from src.ui.lua import completion_stats
from src.ui.theme import theme_manager as theme_manager_mod

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session", autouse=True)
def isolated_stores(tmp_path_factory):
    """Перенаправляет машинные хранилища во временную папку на всю сессию.

    Модули читают эти константы в момент обращения (`get_settings()` и т.п.),
    поэтому достаточно подменить атрибуты — реальный `config/settings.ini`
    не создаётся и не перезаписывается даже при первом прогоне."""
    base = tmp_path_factory.mktemp("stores")
    (base / "libraries").mkdir()
    (base / "themes").mkdir()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(settings_mod, "SETTINGS_PATH", base / "settings.ini")
        patch.setattr(libraries_mod, "LIBRARIES_DIR", base / "libraries")
        patch.setattr(theme_manager_mod, "THEMES_DIR", base / "themes")
        yield base


@pytest.fixture(scope="session", autouse=True)
def qapp(isolated_stores):
    """Единственный QApplication на всю сессию (offscreen)."""
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture(scope="session", autouse=True)
def _stop_map_renderer_on_exit(qapp):
    """Фоновый поток рендера карты (синглтон, см. `get_map_renderer`) нужно
    останавливать до выхода интерпретатора — иначе Qt аварийно завершает
    процесс «QThread: Destroyed while thread is still running»."""
    yield
    map_renderer.shutdown_map_renderer()


@pytest.fixture(autouse=True)
def clean_stores(isolated_stores, qapp):
    """Каждый тест начинает с пустых настроек/библиотек/тем и сброшенных кэшей.

    Удаляет файлы только во ВРЕМЕННЫХ папках сессии — путь проверяется явно,
    чтобы случайная отмена перенаправления не привела к удалению настоящих
    библиотек и тем пользователя."""
    import shutil

    import src.i18n as i18n_mod

    for folder, pattern in (
        (libraries_mod.LIBRARIES_DIR, "*.lua"),
        (theme_manager_mod.THEMES_DIR, "*.json"),
    ):
        folder = Path(folder)
        assert folder.is_relative_to(isolated_stores), f"хранилище не изолировано: {folder}"
        for stale in folder.glob(pattern):
            stale.unlink()
    settings_mod.get_settings().clear()
    completion_stats._cache = None
    i18n_mod._current_code = DEFAULT_LANGUAGE
    yield


class DialogStubs:
    """Ответы заглушек модальных диалогов — тест меняет их по мере необходимости."""

    def __init__(self) -> None:
        self.question_answer = None  # задаётся в фикстуре (нужен QMessageBox)
        self.text_input = ("", False)  # QInputDialog.getText: (текст, OK нажат?)
        self.directory = ""  # QFileDialog.getExistingDirectory: "" = отмена
        self.color = None  # QColorDialog.getColor: задаётся в фикстуре
        self.messages: list[str] = []  # тексты information/warning/critical


@pytest.fixture(autouse=True)
def dialog_stubs(monkeypatch):
    """Подменяет статические модальные диалоги, чтобы тест не вис на их
    вложенном цикле событий. Возвращает объект с настраиваемыми ответами."""
    from PyQt6.QtGui import QColor
    from PyQt6.QtWidgets import QColorDialog, QFileDialog, QInputDialog, QMessageBox

    stubs = DialogStubs()
    stubs.question_answer = QMessageBox.StandardButton.No
    stubs.color = QColor()  # невалидный — «пользователь закрыл диалог»

    def notice(*args, **_kwargs):
        stubs.messages.append(str(args[2]) if len(args) > 2 else "")
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: stubs.question_answer)
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, notice)
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: stubs.text_input)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args, **kwargs: stubs.directory)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: (stubs.directory, ""))
    monkeypatch.setattr(QColorDialog, "getColor", lambda *args, **kwargs: stubs.color)
    return stubs


@pytest.fixture
def main_window(qapp, dialog_stubs):
    """Готовое `MainWindow`. По завершении теста окно закрывается и разбирается
    той же последовательностью, что и `main.main()` (иначе sip падает с access
    violation на выходе интерпретатора — см. комментарий в main.py)."""
    from PyQt6.QtWidgets import QMessageBox

    from src.ui.main_window import MainWindow

    window = MainWindow()
    yield window
    dialog_stubs.question_answer = QMessageBox.StandardButton.Discard
    window.close()
    window.deleteLater()
    qapp.processEvents()
    for stale in libraries_mod.LIBRARIES_DIR.glob("*.lua"):
        stale.unlink()
    del window
    gc.collect()


@pytest.fixture
def map_renderer_instance(qapp):
    """Собственный рендер карты с запущенным рабочим потоком (не синглтон
    приложения — его поток останавливается при закрытии MainWindow)."""
    renderer = map_renderer.DuckyMapRenderer()
    yield renderer
    renderer.shutdown()


def make_project_dir(path: Path, name: str = "Demo", files: dict[str, str] | None = None,
                     metadata: dict | None = None) -> Path:
    """Папка проекта на диске: lua-файлы + необязательный project.json."""
    path.mkdir(parents=True, exist_ok=True)
    files = {"main.lua": "function onTick() end\n"} if files is None else files
    for filename, content in files.items():
        (path / filename).write_text(content, encoding="utf-8")
    if metadata is not None:
        metadata = {"name": name, **metadata}
        (path / "project.json").write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
    return path


def write_library(name: str, content: str) -> Path:
    """Библиотека в изолированной папке libraries/ (см. `isolated_stores`)."""
    libraries_mod.write_library(name, content)
    return libraries_mod.path_for(name)
