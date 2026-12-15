"""Melody for Windows - control OnePlus / OPPO (HeyMelody-protocol) earbuds from a PC."""
import logging
import os
import sys

from PySide6.QtWidgets import QApplication


def main() -> int:
    logging.basicConfig(level=os.environ.get("MELODY_LOG", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:  # own taskbar identity instead of python.exe
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("melody.windows.controller")
    except Exception:  # noqa: BLE001
        pass

    from gui import theme
    from gui.main_window import MainWindow
    from melody.models import ModelCatalog

    app = QApplication(sys.argv)
    app.setApplicationName("Melody")
    app.setQuitOnLastWindowClosed(False)
    theme.manager = theme.ThemeManager()
    win = MainWindow(ModelCatalog())
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
