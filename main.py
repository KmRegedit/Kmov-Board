"""Launch KMOV BOARD with Python 3.12."""
import sys
import multiprocessing
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication

from kmov_board.assets import ICONS, install_fonts
from kmov_board.ui import MainWindow, STYLE
from kmov_board.diagnostics import install_exception_logging
from kmov_board.theme import configure_qt, apply_light_theme


def main():
    install_exception_logging()
    configure_qt()
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("KMOV.Board")
    filenames = [str(Path(arg).resolve()) for arg in sys.argv[1:]
                 if Path(arg).suffix.lower() in (".kmov", ".pdf")]
    app = QApplication(sys.argv)
    app.setApplicationName("KMOV BOARD")
    app.setOrganizationName("KMOV")
    install_fonts()
    app.setFont(QFont("Nunito", 10))
    apply_light_theme(app, STYLE)
    app.setWindowIcon(QIcon(str(ICONS / "app.ico")))
    window = MainWindow()
    window.show()
    if filenames:
        filename = filenames[0]
        if Path(filename).suffix.lower() == ".pdf":
            QTimer.singleShot(0, lambda: window.media.import_paths([filename], True))
        else:
            QTimer.singleShot(0, lambda: window._load(filename, False))
    return app.exec()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
