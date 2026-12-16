"""Interaction tests for the fluid-motion behaviours (simulated device, synthetic mouse input).

Checks: interrupting a push with "back", edge swipe-back (complete and cancel), sheet drag to
dismiss (flick) and snap-back (slow short drag), segmented-control click.
"""
import os
import sys

os.environ.setdefault("MELODY_PROFILE", "test")   # never touch the user's settings

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from fake_nord import FakeNord  # noqa: E402
from gui import theme  # noqa: E402
from melody.models import ModelCatalog  # noqa: E402

app = QApplication(sys.argv)
theme.manager = theme.ThemeManager()
from gui.main_window import MainWindow  # noqa: E402
from gui.motion import set_reduced_motion  # noqa: E402
from gui.overlay import _Grabber  # noqa: E402
from gui.widgets import SegmentedControl  # noqa: E402

set_reduced_motion(False)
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
win.resize(440, 900)
win.show()
results = []


def check(name, cond):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name, "| stack:", names(), flush=True)
    if os.environ.get("MOTION_DEBUG"):
        s = win._spring
        print(f"     layer={win._layer is not None} kind={win._kind!r} spring v={s.value:.3f} vel={s.velocity:.2f} "
              f"target={s.target} running={s.running}", flush=True)


if os.environ.get("MOTION_DEBUG"):
    for _n in ("_swipe_begin", "_swipe_end"):
        _orig = getattr(win, _n)
        setattr(win, _n, (lambda o, n: (lambda *a: (print("  ", n, a, flush=True), o(*a))))(_orig, _n))


def names():
    return [type(p).__name__ for p in win.stack]


def drag(widget, start: QPoint, end: QPoint, steps: int, ms: int):
    QTest.mousePress(widget, Qt.LeftButton, Qt.NoModifier, start)
    for i in range(1, steps + 1):
        pt = start + (end - start) * i / steps
        QTest.mouseMove(widget, pt, ms)
    QTest.mouseRelease(widget, Qt.LeftButton, Qt.NoModifier, end, ms)


plan = []
add = plan.append
add((300, lambda: win.open_device("AA:BB:CC:DD:EE:FF", "OnePlus Nord Buds 3 Pro")))
# 1. interrupted push
add((2500, lambda: win.open_page("equalizer")))
add((90, lambda: (check("push is animating", win._layer is not None and win._kind == "push"), win.pop())))
add((900, lambda: check("interrupted push reversed to detail, layer gone",
                        names()[-1] == "DetailPage" and win._layer is None)))
# 2. edge swipe back - complete
add((100, lambda: win.open_page("controls")))
add((900, lambda: drag(win.top, QPoint(6, 400), QPoint(330, 400), 12, 8)))
add((900, lambda: check("swipe-back completed", names()[-1] == "DetailPage" and win._layer is None)))
# 3. edge swipe back - cancel (short, slow)
add((100, lambda: win.open_page("controls")))
add((900, lambda: drag(win.top, QPoint(6, 400), QPoint(90, 400), 6, 60)))
add((900, lambda: check("short slow swipe cancelled", names()[-1] == "ControlsPage" and win._layer is None
                        and win.top.isVisible())))
add((100, win.pop))
# 4. sheet: open, slow small drag -> snaps back; flick -> dismissed
add((900, lambda: win.top.updaters["NoiseReductionItem"].__self__.choose_levels(
    win.top.updaters["NoiseReductionItem"].__self__.modes()[0].children, "Test")))
add((600, lambda: drag(win.overlay.findChild(_Grabber), QPoint(150, 20), QPoint(150, 70), 5, 60)))
add((800, lambda: check("slow short sheet drag snapped back", win.overlay.active and abs(win.overlay._pos.value) < 1)))
add((100, lambda: drag(win.overlay.findChild(_Grabber), QPoint(150, 20), QPoint(150, 120), 4, 10)))
add((900, lambda: check("flicked sheet dismissed", not win.overlay.active and not win.overlay.isVisible())))
# 5. segmented control click switches mode
add((200, lambda: QTest.mouseClick(win.top.findChild(SegmentedControl), Qt.LeftButton, Qt.NoModifier,
                                   QPoint(int(win.top.findChild(SegmentedControl).width() * 0.83), 30))))
add((1500, lambda: check("segment click changed ANC mode", dev.state.noise.current_index == 2)))


# 5b. switching back to Noise cancellation must reveal its level row (it stayed collapsed at 0 px)
def _noise():
    from gui.pages.detail import NoiseControl
    return win.top.findChild(NoiseControl)


add((100, lambda: QTest.mouseClick(_noise().seg, Qt.LeftButton, Qt.NoModifier,
                                   QPoint(int(_noise().seg.width() * 0.17), 30))))
add((1500, lambda: check("level row visible after switching to noise cancellation",
                         _noise()._child_row is not None and _noise()._child_row.isVisible()
                         and _noise().child_wrap.height() >= _noise()._child_row.height() > 20)))
# 6. a widget deleted mid-animation must not stall other animations (this froze the UI)
_owner = {}


def _start_orphan():
    from PySide6.QtCore import QObject
    from gui.motion import Spring
    _owner["obj"] = QObject()
    _owner["dead"] = Spring(0.0, 1.0, 0.3, _owner["obj"])
    _owner["live"] = Spring(0.0, 1.0, 0.3)
    _owner["dead"].animate_to(1.0)
    _owner["live"].animate_to(1.0)
    _owner["obj"].deleteLater()          # the C++ spring dies while still registered


add((200, _start_orphan))
def _orphan_ok():
    from gui.motion import _get_ticker
    return (_owner["live"].value == 1.0 and not _owner["live"].running
            and _owner["dead"] not in _get_ticker().springs)       # unregistered, not erroring each frame


add((900, lambda: check("animations keep running after a widget is deleted mid-animation", _orphan_ok())))
add((200, lambda: (print(f"{sum(r for _n, r in results)}/{len(results)} passed"), win.worker.shutdown(), app.quit())))

steps = iter(plan)


def nxt():
    """Run steps strictly in order (chained, so coarse timers cannot reorder them)."""
    step = next(steps, None)
    if step is not None:
        QTimer.singleShot(step[0], lambda: (step[1](), nxt()))


nxt()
app.exec()
sys.exit(0 if results and all(r for _n, r in results) else 1)
