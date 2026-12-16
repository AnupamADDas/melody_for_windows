"""Measure transition smoothness (frames, frame gaps) and rebuild costs against the simulated device."""
import os
import sys

os.environ.setdefault("MELODY_PROFILE", "test")   # never touch the user's settings
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from fake_nord import FakeNord  # noqa: E402
from gui import theme  # noqa: E402
from melody.models import ModelCatalog  # noqa: E402

app = QApplication(sys.argv)
theme.manager = theme.ThemeManager()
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
win.resize(440, 900)
win.show()
stamps = []
win._spring.valueChanged.connect(lambda _v: stamps.append(time.perf_counter()))
ov_stamps = []
win.overlay._pos.valueChanged.connect(lambda _v: ov_stamps.append(time.perf_counter()))


def report(name, st):
    if len(st) < 2:
        print(f"{name}: no frames")
        return
    gaps = [(b - a) * 1000 for a, b in zip(st, st[1:])]
    print(f"{name}: {len(st)} frames over {(st[-1] - st[0]) * 1000:.0f} ms, "
          f"avg gap {sum(gaps) / len(gaps):.1f} ms, worst {max(gaps):.1f} ms")
    st.clear()


def run_plan(plan):
    """Run (delay_ms, fn) steps strictly in order: each step schedules the next with a precise
    timer, so long (coarse) timers cannot reorder steps."""
    steps = iter(plan)

    def nxt():
        step = next(steps, None)
        if step is None:
            return
        ms, fn = step
        QTimer.singleShot(ms, lambda: (fn(), nxt()))
    nxt()


PROFILE = os.environ.get("PERF_PROFILE")


def timed(name, fn):
    def f():
        t = time.perf_counter()
        if PROFILE and PROFILE in name:
            import cProfile
            import pstats
            pr = cProfile.Profile()
            pr.enable()
            fn()
            pr.disable()
            pstats.Stats(pr).sort_stats("cumulative").print_stats(25)
        else:
            fn()
        print(f"{name}: {(time.perf_counter() - t) * 1000:.1f} ms (synchronous part)")
    return f


_win_prof = {}


def prof_start():
    import cProfile
    _win_prof["p"] = cProfile.Profile()
    _win_prof["p"].enable()


def prof_stop():
    import pstats
    p = _win_prof.pop("p", None)
    if p:
        p.disable()
        pstats.Stats(p).sort_stats("tottime").print_stats(12)


if os.environ.get("PERF_WINDOW"):
    plan = [
        (300, lambda: win.open_device("AA:BB:CC:DD:EE:FF", "OnePlus Nord Buds 3 Pro")),
        (2500, lambda: win.open_page("controls")),
        (800, prof_start),
        (10, lambda: win.top.choose_cycle()),
        (600, prof_stop),
        (10, win.overlay.close_overlay),
        (400, prof_start),
        (10, win.pop),
        (600, prof_stop),
        (100, lambda: (win.worker.shutdown(), app.quit())),
    ]
    run_plan(plan)
    app.exec()
    sys.exit(0)

plan = [
    (300, lambda: win.open_device("AA:BB:CC:DD:EE:FF", "OnePlus Nord Buds 3 Pro")),
    (2500, lambda: stamps.clear()),
    (10, timed("open equalizer", lambda: win.open_page("equalizer"))),
    (600, lambda: report("push transition", stamps)),
    (10, timed("pop", win.pop)),
    (600, lambda: report("pop transition", stamps)),
    (10, timed("open controls", lambda: win.open_page("controls"))),
    (600, lambda: report("push transition", stamps)),
    (10, timed("open sheet", lambda: win.top.choose_cycle())),
    (600, lambda: report("sheet present", ov_stamps)),
    (10, win.overlay.close_overlay),
    (600, lambda: report("sheet dismiss", ov_stamps)),
    (10, win.pop),
    (600, lambda: stamps.clear()),
    (10, timed("100 noise events (detail page)", lambda: [win.on_state("noise") for _ in range(100)])),
    (100, lambda: (win.worker.shutdown(), app.quit())),
]
run_plan(plan)
app.exec()
