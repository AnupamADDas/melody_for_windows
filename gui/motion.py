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
import math
import time
from typing import Callable, Optional

from PySide6.QtCore import QObject, Qt, QTimer, Signal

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
class _Ticker(QObject):
    """One display-rate clock shared by all running springs."""

    def __init__(self) -> None:
        super().__init__()
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(8)
        self.timer.timeout.connect(self._tick)
        self.springs: set["Spring"] = set()
        self.last = time.perf_counter()

    def add(self, s: "Spring") -> None:
        if not self.springs:
            self.last = time.perf_counter()
            self.timer.start()
        self.springs.add(s)

    def remove(self, s: "Spring") -> None:
        self.springs.discard(s)
        if not self.springs:
            self.timer.stop()

    def _tick(self) -> None:
        now = time.perf_counter()
        dt = min(now - self.last, 0.05)
        self.last = now
        for s in list(self.springs):
            s._step(dt)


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
