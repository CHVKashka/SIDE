import sys

from PyQt6.QtWidgets import QApplication

from src.ui.main_window import MainWindow
from src.ui.theme import render_qss
from src.ui.theme_manager import load_active_theme


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyleSheet(render_qss(load_active_theme()))
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
