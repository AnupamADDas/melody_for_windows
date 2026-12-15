"""Melody for Windows - control OnePlus / OPPO (HeyMelody-protocol) earbuds from a PC.

Options:
  --minimized   start hidden in the tray (used by the "start with Windows" shortcut)
"""
import logging
import os
import sys

from PySide6.QtCore import QByteArray
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

INSTANCE_KEY = "melody-for-windows-single-instance"


def _setup_logging() -> None:
    level = os.environ.get("MELODY_LOG", "INFO")
    fmt = "%(asctime)s %(levelname)s %(name)s: %(message)s"
    if getattr(sys, "frozen", False):
        # windowed exe: no console - log to %LOCALAPPDATA%\Melody\melody.log
        log_dir = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Melody")
        os.makedirs(log_dir, exist_ok=True)
        logging.basicConfig(level=level, format=fmt, filename=os.path.join(log_dir, "melody.log"),
                            filemode="w", encoding="utf-8")
    else:
        logging.basicConfig(level=level, format=fmt)


def _notify_running_instance() -> bool:
    """True if another instance is running (and was asked to show its window)."""
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE_KEY)
    if sock.waitForConnected(300):
        sock.write(QByteArray(b"show"))
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return True
    return False


def main() -> int:
    _setup_logging()
    try:  # own taskbar identity instead of python.exe
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("melody.windows.controller")
    except Exception:  # noqa: BLE001
        pass

    app = QApplication(sys.argv)
    if _notify_running_instance():
        return 0
    QLocalServer.removeServer(INSTANCE_KEY)
    server = QLocalServer()
    server.listen(INSTANCE_KEY)

    from gui import theme
    from gui.main_window import MainWindow
    from gui.strings import S
    from melody import __version__
    from melody.models import ModelCatalog

    app.setApplicationName(S("heymelody_app_name") or "Melody")
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)
    theme.manager = theme.ThemeManager()
    win = MainWindow(ModelCatalog())

    def on_connection() -> None:
        conn = server.nextPendingConnection()
        if conn is not None:
            conn.readyRead.connect(lambda: (conn.readAll(), win.show_normal()))
    server.newConnection.connect(on_connection)

    if "--selftest" in sys.argv:
        # packaging smoke test: resources + WinRT Bluetooth discovery, then quit
        from PySide6.QtCore import QTimer
        log = logging.getLogger("selftest")
        log.info("version %s, models %d, strings ok=%s", __version__, len(win.catalog.by_pid), bool(S("melody_ui_connected")))
        win.worker.scan(then=lambda devs: log.info("paired: %s", [(d.name, d.supported) for d in devs]))
        QTimer.singleShot(6000, win.quit_app)
    elif "--minimized" not in sys.argv:
        win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
