"""The main window must fit any screen: default size for many resolutions / scalings, the real
window on this machine, and re-fitting a restored oversized geometry."""
import os
import sys

os.environ.setdefault("MELODY_PROFILE", "test")   # never touch the user's settings
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PySide6.QtCore import QRect, QSettings, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from gui import theme  # noqa: E402
from melody.models import ModelCatalog  # noqa: E402

app = QApplication(sys.argv)
theme.manager = theme.ThemeManager()
from gui.main_window import MainWindow, default_geometry  # noqa: E402

results = []


def check(name, cond, info=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, info, flush=True)


# usable areas (logical px) of common setups: resolution @ scaling, minus the taskbar
SCREENS = {
    "1280x720 @125%": (1024, 528), "1366x768 @100%": (1366, 728), "1920x1080 @125%": (1536, 832),
    "1920x1080 @100%": (1920, 1032), "2560x1440 @100%": (2560, 1392), "2560x1600 @150%": (1707, 1035),
    "3840x2160 @150%": (2560, 1392), "3840x2160 @100%": (3840, 2112), "1024x768 @100%": (1024, 728),
    "portrait 1080x1920 @100%": (1080, 1872),
}
FW, FH = 16, 40
for name, (aw, ah) in SCREENS.items():
    avail = QRect(0, 0, aw, ah)
    min_w, min_h = min(MainWindow.MIN_W, aw - FW), min(MainWindow.MIN_H, ah - FH)
    g = default_geometry(avail, FW, FH, min_w, min_h)
    frame = g.adjusted(-FW // 2, -(FH - FW // 2), FW // 2, FW // 2)
    check(f"default fits {name}", avail.contains(frame) and g.width() >= min_w and g.height() >= min_h,
          f"-> {g.width()}x{g.height()}")

# the real window on this machine
s = QSettings("MelodyWindows", "Melody-test")
s.remove("window_geometry")
win = MainWindow(ModelCatalog())
win.auto_timer.stop()
win.show()


def real_fit():
    avail = win.screen().availableGeometry()
    check("real window fits this screen", avail.contains(win.frameGeometry()),
          f"frame {win.frameGeometry().getRect()} avail {avail.getRect()}")
    win.resize(win.width(), avail.height() + 400)                  # e.g. restored from a bigger screen
    win.move(avail.x() - 200, avail.y() + 300)
    win._fit_to_screen()


def refit():
    avail = win.screen().availableGeometry()
    check("oversized / off-screen window re-fitted", avail.contains(win.frameGeometry()),
          f"frame {win.frameGeometry().getRect()}")
    win._really_quit = True
    win.close()


QTimer.singleShot(600, real_fit)
QTimer.singleShot(1200, refit)
QTimer.singleShot(1800, lambda: (print(f"{sum(results)}/{len(results)} passed"), app.quit()))
app.exec()
s.remove("window_geometry")
sys.exit(0 if all(results) else 1)
