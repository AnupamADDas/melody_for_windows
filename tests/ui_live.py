"""Open the real UI against a real device (read-only navigation) and save screenshots.

Usage: .venv\\Scripts\\python tests\\ui_live.py <MAC> "<name>" <out_dir>
"""
import os
import sys

os.environ.setdefault("MELODY_PROFILE", "test")   # never touch the user's settings

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from gui import theme  # noqa: E402

addr, name, out = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(out, exist_ok=True)
app = QApplication(sys.argv)
theme.manager = theme.ThemeManager()
from gui.main_window import MainWindow  # noqa: E402
from melody.models import ModelCatalog  # noqa: E402

win = MainWindow(ModelCatalog())
win.auto_timer.stop()
win.resize(440, 1400)
win.show()


def shot(n):
    def f():
        app.processEvents()
        win.grab().save(os.path.join(out, f"live_{n}.png"))
        st = win.worker.device.state
        print("saved", n, "| connected", st.connected, "| anc", st.noise.current_index, "smart", st.noise.smart_level)
    return f


plan = [(500, lambda: win.open_device(addr, name)), (9000, shot("detail")),
        (200, lambda: win.open_page("equalizer")), (1800, shot("equalizer")), (200, win.pop),
        (800, lambda: win.open_page("controls")), (1800, shot("controls")), (200, win.pop),
        (800, lambda: win.open_page("multi")), (2000, shot("multi")), (200, win.pop),
        (800, lambda: (win.worker.shutdown(), app.quit()))]
t = 0
for ms, fn in plan:
    t += ms
    QTimer.singleShot(t, fn)
app.exec()
