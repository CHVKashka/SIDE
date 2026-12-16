import faulthandler
import gc
import sys
import traceback
from datetime import datetime
from pathlib import Path

if "--elevated-write" in sys.argv:
    # Elevated-помощник записи файлов (UAC): без Qt/GUI, только запись
    # манифеста и выход. Проверка стоит до импорта PyQt6, чтобы не поднимать
    # GUI-стек в административном процессе.
    from src.tools.elevated_write import main as elevated_write_main

    sys.exit(elevated_write_main(sys.argv))

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from src.i18n import load_saved_language
from src.ui.fonts import load_bundled_fonts
from src.ui.main_window import MainWindow
from src.ui.theme.theme import render_qss
from src.ui.theme.theme_manager import load_active_theme

APP_ICON = Path(__file__).resolve().parent / "Stormworks_IDE.ico"


def _crash_log_path() -> Path:
    from src.ui.settings import SETTINGS_PATH

    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    return SETTINGS_PATH.parent / "crash.log"


def _install_excepthook() -> None:
    """Необработанное исключение (в т.ч. из Qt-слота/таймера) PyQt после
    sys.excepthook всё равно аварийно завершает процесс — но хотя бы
    причина остаётся в crash.log рядом с settings.ini, а не исчезает вместе
    с окном (у собранного exe нет консоли, иначе никак)."""
    def hook(exc_type, exc_value, exc_tb):
        try:
            with _crash_log_path().open("a", encoding="utf-8") as log:
                log.write(f"\n[{datetime.now():%Y-%m-%d %H:%M:%S}] Python {sys.version.split()[0]}\n")
                traceback.print_exception(exc_type, exc_value, exc_tb, file=log)
        except Exception:
            pass  # сам логгер не должен ронять процесс
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = hook
    # faulthandler ловит то, что excepthook не видит в принципе: access
    # violation и другие фатальные сигналы нативного кода (0xC0000005,
    # 0xC0000409) — при таком краше в crash.log попадает стек Python
    # (файл/строка/функция) всех потоков на момент падения.
    try:
        crash_log = _crash_log_path().open("a", encoding="utf-8")
        faulthandler.enable(crash_log, all_threads=True)
        # crash_log держится открытым намеренно: файловый дескриптор нужен
        # faulthandlerу на весь срок жизни процесса.
    except Exception:
        pass  # нет доступа к папке настроек — краши остаются только в консоли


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
    # Список изменений — при первом запуске после обновления (сравнение с
    # последней увиденной версией в настройках).
    window.show_changelog_if_needed()
    # Проверка обновлений на GitHub — после показа окна и из main(), а не из
    # MainWindow.__init__: тесты создают окно напрямую и в сеть не ходят.
    window.start_update_check()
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
