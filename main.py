import sys
from pathlib import Path

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from src.ui.fonts import load_bundled_fonts
from src.ui.main_window import MainWindow
from src.ui.theme import render_qss
from src.ui.theme_manager import load_active_theme

APP_ICON = Path(__file__).resolve().parent / "Stormworks_IDE.ico"


def main() -> int:
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(str(APP_ICON)))
    load_bundled_fonts()
    app.setStyleSheet(render_qss(load_active_theme()))
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
