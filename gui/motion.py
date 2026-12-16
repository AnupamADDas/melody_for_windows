"""Fluid-motion primitives (Apple "Designing Fluid Interfaces", WWDC 2018).

* ``Spring``   - damped harmonic oscillator parameterised like UIKit/SwiftUI: *damping ratio*
                 (1.0 = critically damped, <1 overshoots) and *response* (seconds, not a
                 duration). Always animates from the current value and keeps its velocity when
                 re-targeted, so every animation can be interrupted and reversed without a jump.
* ``project``  - where a flick would come to rest (Apple's sample-code deceleration formula).
* ``rubberband`` - progressive resistance past a boundary.
* ``reduced_motion()`` - Windows "Animation effects" off -> no slides / springs, quick fades.
"""
from __future__ import annotations

import ctypes
import logging
import math
import threading
import time
from typing import Callable, Optional

from PySide6.QtCore import QObject, Qt, Signal
from shiboken6 import isValid

log = logging.getLogger(__name__)

# ----------------------------------------------------------------------------- accessibility
_reduced: Optional[bool] = None


def reduced_motion() -> bool:
    """True when Windows' "Animation effects" setting is off (SPI_GETCLIENTAREAANIMATION)."""
    global _reduced
    if _reduced is None:
        try:
            val = ctypes.c_bool(True)
            ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(val), 0)
            _reduced = not val.value
        except Exception:  # noqa: BLE001
            _reduced = False
    return _reduced


def set_reduced_motion(value: Optional[bool]) -> None:
    """Override (tests) or re-read (None) the reduced-motion setting."""
    global _reduced
    _reduced = value


# ----------------------------------------------------------------------------- helpers
def project(velocity: float, deceleration_rate: float = 0.998) -> float:
    """Distance a flick at ``velocity`` (px/s) travels before resting (UIScrollView deceleration)."""
    return (velocity / 1000.0) * deceleration_rate / (1.0 - deceleration_rate)


def rubberband(overshoot: float, dimension: float, constant: float = 0.55) -> float:
    """The further past the bound, the less the content follows."""
    if dimension <= 0:
        return 0.0
    return (overshoot * dimension * constant) / (dimension + constant * abs(overshoot))


class VelocityTracker:
    """Pointer velocity from the last ~100 ms of samples."""

    def __init__(self) -> None:
        self.samples: list[tuple[float, float]] = []

    def reset(self, pos: float) -> None:
        self.samples = [(time.perf_counter(), pos)]

    def add(self, pos: float) -> None:
        now = time.perf_counter()
        self.samples.append((now, pos))
        self.samples = [s for s in self.samples if now - s[0] <= 0.1] or self.samples[-1:]

    MAX = 8000.0   # px/s - clamp bursty input (coalesced / synthetic events)

    def velocity(self) -> float:
        if len(self.samples) < 2:
            return 0.0
        (t0, p0), (t1, p1) = self.samples[0], self.samples[-1]
        if time.perf_counter() - t1 > 0.08:  # finger stopped before release
            return 0.0
        if t1 - t0 < 0.012:                   # not enough history to measure speed
            return 0.0
        return max(-self.MAX, min(self.MAX, (p1 - p0) / (t1 - t0)))


# ----------------------------------------------------------------------------- spring
_fine = False


def _fine_timer(on: bool) -> None:
    """Windows' default timer tick is 15.6 ms, so an 8 ms animation timer really fires at ~64 Hz
    with uneven pacing. Request 1 ms resolution only while something animates (as browsers do)."""
    global _fine
    if on == _fine:
        return
    try:
        winmm = ctypes.windll.winmm
        (winmm.timeBeginPeriod if on else winmm.timeEndPeriod)(1)
        _fine = on
    except Exception:  # noqa: BLE001 - not Windows / no winmm
        pass


class _VsyncThread(threading.Thread):
    """CADisplayLink for Windows: waits for each DWM composition (DwmFlush returns once per
    display refresh) and asks the UI thread for one animation frame. A Qt timer can't do this -
    its 15.6 ms tick beats against a 16.7 ms (60 Hz) refresh and drops/doubles frames."""

    def __init__(self, ticker: "_Ticker") -> None:
        super().__init__(name="vsync", daemon=True)
        self.ticker = ticker
        self.active = threading.Event()
        self.pending = False          # one frame request in flight at a time (no backlog)
        try:
            self.dwm_flush = ctypes.windll.dwmapi.DwmFlush
        except Exception:  # noqa: BLE001
            self.dwm_flush = None

    def run(self) -> None:
        while True:
            self.active.wait()
            t0 = time.perf_counter()
            ok = self.dwm_flush is not None and self.dwm_flush() == 0
            if not ok or time.perf_counter() - t0 < 0.002:   # no compositor: plain ~120 Hz pacing
                time.sleep(0.008)
            if not self.active.is_set() or self.pending:
                continue
            try:
                if not isValid(self.ticker):
                    return
                self.pending = True
                self.ticker.frame.emit()        # queued to the UI thread
            except RuntimeError:                # app shutting down
                return


class _Ticker(QObject):
    """One display-synced clock shared by all running springs."""
    frame = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.springs: set["Spring"] = set()
        self.last = time.perf_counter()
        self.frame.connect(self._tick, Qt.QueuedConnection)
        self.clock = _VsyncThread(self)
        self.clock.start()

    def add(self, s: "Spring") -> None:
        if not self.springs:
            self.last = time.perf_counter()
            _fine_timer(True)
            self.clock.active.set()
        self.springs.add(s)

    def remove(self, s: "Spring") -> None:
        if s not in self.springs:
            return
        self.springs.discard(s)
        if not self.springs:
            self.clock.active.clear()
            _fine_timer(False)

    def _tick(self) -> None:
        self.clock.pending = False
        if not self.springs:
            return
        now = time.perf_counter()
        dt = min(now - self.last, 0.05)
        self.last = now
        for s in list(self.springs):
            if not isValid(s):                   # its widget was deleted mid-animation
                self.remove(s)
                continue
            try:
                s._step(dt)
            except Exception:  # noqa: BLE001 - one broken animation must not stall the others
                log.exception("spring step failed")
                s.running = False
                self.remove(s)


_ticker: Optional[_Ticker] = None


def _get_ticker() -> _Ticker:
    global _ticker
    if _ticker is None:
        _ticker = _Ticker()
    return _ticker


class Spring(QObject):
    """value -> target with Apple-style (damping ratio, response) parameters."""
    valueChanged = Signal(float)
    settled = Signal()

    def __init__(self, value: float = 0.0, damping: float = 1.0, response: float = 0.35,
                 parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.value = float(value)
        self.velocity = 0.0
        self.target = float(value)
        self.damping = damping
        self.response = response
        self.running = False
        self._done: Optional[Callable[[], None]] = None

    def configure(self, damping: float, response: float) -> "Spring":
        self.damping, self.response = damping, response
        return self

    def jump(self, value: float) -> None:
        """Set the value with no animation (e.g. 1:1 tracking during a drag)."""
        self.stop()
        self.value = self.target = float(value)
        self.velocity = 0.0
        self.valueChanged.emit(self.value)

    def animate_to(self, target: float, velocity: Optional[float] = None,
                   done: Optional[Callable[[], None]] = None) -> None:
        """Retarget from the *current* value; ``velocity`` (units/s) hands off gesture speed."""
        self.target = float(target)
        self._done = done
        self._span = max(abs(self.target - self.value), 1e-6)
        if velocity is not None:
            self.velocity = float(velocity)
        if reduced_motion():
            self.jump(self.target)
            self._finish()
            return
        if not self.running:
            self.running = True
            _get_ticker().add(self)

    def stop(self) -> None:
        if self.running:
            self.running = False
            _get_ticker().remove(self)

    def _finish(self) -> None:
        cb, self._done = self._done, None
        self.settled.emit()
        if cb:
            cb()

    def _step(self, dt: float) -> None:
        omega = 2 * math.pi / max(self.response, 1e-3)      # natural frequency
        k, c = omega * omega, 2 * self.damping * omega      # stiffness, damping (mass = 1)
        steps = max(1, int(dt / 0.004))
        h = dt / steps
        for _ in range(steps):                               # semi-implicit Euler substeps
            a = -k * (self.value - self.target) - c * self.velocity
            self.velocity += a * h
            self.value += self.velocity * h
        scale = max(getattr(self, "_span", 1.0), 1.0)      # settle tolerance relative to the move
        if abs(self.value - self.target) < 0.002 * scale and abs(self.velocity) < 0.03 * scale:
            self.value, self.velocity = self.target, 0.0
            self.valueChanged.emit(self.value)
            self.stop()
            self._finish()
            return
        self.valueChanged.emit(self.value)
