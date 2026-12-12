import gc
import sys
import traceback
from datetime import datetime
from pathlib import Path

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from src.i18n import load_saved_language
from src.ui.fonts import load_bundled_fonts
from src.ui.main_window import MainWindow
from src.ui.theme.theme import render_qss
from src.ui.theme.theme_manager import load_active_theme

APP_ICON = Path(__file__).resolve().parent / "Stormworks_IDE.ico"


def _install_excepthook() -> None:
    """Необработанное исключение (в т.ч. из Qt-слота/таймера) PyQt после
    sys.excepthook всё равно аварийно завершает процесс — но хотя бы
    причина остаётся в crash.log рядом с settings.ini, а не исчезает вместе
    с окном (у собранного exe нет консоли, иначе никак)."""
    def hook(exc_type, exc_value, exc_tb):
        try:
            from src.ui.settings import SETTINGS_PATH

            SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
            with (SETTINGS_PATH.parent / "crash.log").open("a", encoding="utf-8") as log:
                log.write(f"\n[{datetime.now():%Y-%m-%d %H:%M:%S}] Python {sys.version.split()[0]}\n")
                traceback.print_exception(exc_type, exc_value, exc_tb, file=log)
        except Exception:
            pass  # сам логгер не должен ронять процесс
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = hook


def _set_windows_taskbar_icon() -> None:
    # Без явного AppUserModelID панель задач Windows берёт иконку из
    # python.exe, игнорируя setWindowIcon. Задаём собственный ID, чтобы
    # кнопка в панели задач показывала иконку приложения (WM_SETICON).
    if sys.platform != "win32":
        return
    import ctypes

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
        "stormworks.ide.app.1"
    )


def main() -> int:
    _set_windows_taskbar_icon()
    _install_excepthook()
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(str(APP_ICON)))
    load_bundled_fonts()
    load_saved_language()
    app.setStyleSheet(render_qss(load_active_theme()))
    window = MainWindow()
    window.show()
    exit_code = app.exec()

    # Явно разрушаем окно и его дочерние виджеты до завершения интерпретатора.
    # Без этого SIP при завершении процесса находит осиротевшие C++-объекты
    # (виджеты, уже удалённые Qt по родительской цепочке) и падает с access
    # violation в sip.cp312-win_amd64.pyd (0xC0000005).
    window.deleteLater()
    app.processEvents()
    del window
    gc.collect()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
