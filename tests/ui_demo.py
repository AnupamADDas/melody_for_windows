"""Drive the real UI against the simulated Nord Buds 3 Pro and save screenshots of each page.

Usage: .venv\\Scripts\\python tests\\ui_demo.py <out_dir> [light|dark]
"""
import os
import sys

os.environ.setdefault("MELODY_PROFILE", "test")   # never touch the user's settings

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from fake_nord import FakeNord  # noqa: E402
from gui import theme  # noqa: E402
from melody.models import ModelCatalog  # noqa: E402
from melody.transport import PairedDevice  # noqa: E402

out = sys.argv[1]
mode = sys.argv[2] if len(sys.argv) > 2 else "light"
os.makedirs(out, exist_ok=True)
app = QApplication(sys.argv)
theme.manager = theme.ThemeManager()
theme.manager.force(mode == "dark")

from gui.main_window import MainWindow  # noqa: E402

win = MainWindow(ModelCatalog())
dev = win.worker.device
fake = FakeNord(dev.link)


class _Sock:
    def close(self):
        pass


async def fake_open(addr, uuids=()):
    dev.link._transport._socket = _Sock()

dev.link._transport.open = fake_open
dev.link._transport.write = fake.write
win.auto_timer.stop()
win.resize(440, 1500)
win.show()
nord = PairedDevice("OnePlus Nord Buds 3 Pro", "AA:BB:CC:DD:EE:FF", True, None)
nord.__dict__["melody_uuid"] = "x"
steps = []


def shot(name):
    def f():
        app.processEvents()
        win.grab().save(os.path.join(out, f"{mode}_{name}.png"))
        print("saved", name)
    return f


def step(ms, fn):
    steps.append((ms, fn))


step(300, lambda: win.on_devices([nord]))
step(400, shot("home"))
step(100, lambda: win.open_device(nord.address, nord.name))
step(2200, shot("detail"))
def open_levels():
    from gui.widgets import JumpRow
    next(w for w in win.top.findChildren(JumpRow) if "Noise" in w.title.text()).clicked.emit()


step(100, open_levels)
step(700, shot("anc_levels"))
step(100, win.overlay.close_overlay)
step(400, lambda: win.open_page("equalizer"))
step(900, shot("equalizer"))
step(100, lambda: win.open_page("custom_eq", preset=dev.state.eq_presets[0]))
step(800, shot("custom_eq"))
step(100, win.pop)
step(400, win.pop)
step(800, lambda: win.open_page("controls"))
step(1500, shot("controls"))
step(100, lambda: win.top.choose_cycle())
step(700, shot("cycle_sheet"))
step(100, win.overlay.close_overlay)
step(400, win.pop)
step(400, lambda: win.open_page("multi"))
step(900, shot("multi"))
step(100, win.pop)
step(400, lambda: win.open_page("more"))
step(700, shot("more"))
step(100, lambda: (win.worker.shutdown(), app.quit()))

t = 0
for ms, fn in steps:
    t += ms
    QTimer.singleShot(t, fn)
app.exec()
