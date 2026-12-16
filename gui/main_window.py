"""Main window: navigation stack, overlays, tray and auto-connect.

Navigation follows UINavigationController:
  * push/pop are springs (damping 1.0, response 0.4) driving a snapshot layer - the incoming
    page slides over, the outgoing one moves back 30% and dims;
  * transitions are interruptible: "back" during a push reverses the same motion from where it
    is, keeping its velocity (no jump);
  * interactive edge swipe: drag from the left edge to go back. The page tracks 1:1; on release
    the flick is projected and the transition completes or cancels with the finger's velocity;
  * Windows "Animation effects" off -> no slides (instant change).
Device events go only to the visible page; hidden pages refresh when they come back.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Callable, Optional

from PySide6.QtCore import QEvent, QRect, QRectF, QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QColor, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QSystemTrayIcon, QWidget

from melody import protocol as P
from melody.models import ModelCatalog

from . import theme
from .icons import app_icon, battery_icon
from .motion import Spring, VelocityTracker, project
from .overlay import OverlayHost, Toast
from .pages.detail import DetailPage
from .pages.equalizer import CustomEqPage, EqualizerPage
from .pages.home import HomePage
from .pages.sub import ControlsPage, FindPage, FitTestPage, MoreSettingsPage, MultiConnectPage
from .strings import S, noise_mode_label
from .worker import Worker

PAGES = {"equalizer": EqualizerPage, "custom_eq": CustomEqPage, "controls": ControlsPage, "multi": MultiConnectPage,
         "find": FindPage, "more": MoreSettingsPage, "fit": FitTestPage}
EDGE = 22   # px from the left edge that starts a swipe-back
log = logging.getLogger(__name__)


def default_geometry(avail: QRect, frame_w: int, frame_h: int, min_w: int, min_h: int) -> QRect:
    """First-run client geometry for a screen's usable area: a tall, phone-like column (width =
    0.6 x height, 380..600 px) with a 4% margin, centred - whatever the resolution or scaling."""
    margin = int(avail.height() * 0.04)
    h = max(min_h, min(960, avail.height() - frame_h - 2 * margin))
    w = max(min_w, min(600, avail.width() - frame_w - 2 * margin, round(h * 0.6)))
    x = avail.x() + (avail.width() - w - frame_w) // 2
    y = avail.y() + (avail.height() - h - frame_h) // 2
    return QRect(x + frame_w // 2, y + frame_h - frame_w // 2, w, h)   # client area inside the frame


class SlideLayer(QWidget):
    """Opaque layer drawing a navigation transition from two snapshots.
    ``p`` = presence of the upper page: 1 fully shown, 0 slid off to the right."""

    def __init__(self, parent: QWidget, below: QPixmap, above: QPixmap) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.below, self.above = below, above
        self.p = 0.0
        self.setGeometry(parent.rect())

    def paintEvent(self, _e) -> None:  # noqa: N802
        w = self.width()
        p = QPainter(self)
        k = max(-0.05, min(1.05, self.p))
        p.drawPixmap(int(-w * 0.3 * k), 0, self.below)
        p.fillRect(self.rect(), QColor(0, 0, 0, int(28 * max(0.0, min(1.0, k)))))
        x = int(w * (1.0 - k))
        grad = QLinearGradient(x - 14, 0, x, 0)
        grad.setColorAt(0, QColor(0, 0, 0, 0))
        grad.setColorAt(1, QColor(0, 0, 0, int(30 * max(0.0, min(1.0, k * 2)))))
        p.fillRect(QRectF(x - 14, 0, 14, self.height()), grad)
        p.drawPixmap(x, 0, self.above)


class MainWindow(QMainWindow):
    def __init__(self, catalog: ModelCatalog) -> None:
        super().__init__()
        self.catalog = catalog
        # MELODY_PROFILE gives tests / tools their own settings (never the user's window size or
        # last device)
        profile = os.environ.get("MELODY_PROFILE")
        self.settings = QSettings("MelodyWindows", f"Melody-{profile}" if profile else "Melody")
        self.worker = Worker(catalog)
        self.devices: list = []
        self.current: Optional[tuple[str, str]] = None
        self._last_attempt = 0.0
        self._really_quit = False
        self._tray_sig = None
        self.setWindowTitle(S("heymelody_app_name"))
        self.setWindowIcon(app_icon())
        self._place_window()

        self.host = QWidget()
        self.setCentralWidget(self.host)
        self.stack: list = []
        self.overlay = OverlayHost(self.host)
        self._toast = Toast(self.host)
        self._layer: Optional[SlideLayer] = None
        self._kind = ""                       # "push" | "pop" | "swipe"
        self._done: Optional[Callable[[], None]] = None
        self._spring = Spring(0.0, 1.0, 0.4, self)
        self._spring.valueChanged.connect(self._on_progress)
        self._swipe: Optional[dict] = None
        self._vt = VelocityTracker()
        QApplication.instance().installEventFilter(self)

        theme.manager.changed.connect(self.on_theme)
        self.apply_stylesheet()

        w = self.worker
        w.stateChanged.connect(self.on_state)
        w.devicesListed.connect(self.on_devices)

        self.home = HomePage(self)
        self.home.rebuild()
        self.home.setParent(self.host)
        self.home.show()
        self.stack = [self.home]
        self._build_tray()

        self.auto_timer = QTimer(self)
        self.auto_timer.setInterval(5000)
        self.auto_timer.timeout.connect(self.auto_connect_tick)
        self.auto_timer.start()
        self.battery_timer = QTimer(self)
        self.battery_timer.setInterval(60_000)
        self.battery_timer.timeout.connect(
            lambda: self.worker.device.state.connected and self.worker.submit(self.worker.device.refresh_battery()))
        self.battery_timer.start()

        last = self.settings.value("last_device")
        if last:
            address, name = last.split("|", 1)
            self.open_device(address, name, connect=False, animate=False)
        self.worker.scan()

    # ================================================================ transition engine
    @property
    def top(self):
        return self.stack[-1]

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._finish_transition()
        for p in self.stack:
            p.setGeometry(self.host.rect())

    def _on_progress(self, v: float) -> None:
        if self._layer is not None:
            self._layer.p = v
            self._layer.update()

    def _start_layer(self, below: QPixmap, above: QPixmap, p0: float, kind: str) -> None:
        self._finish_transition()
        self._layer = SlideLayer(self.host, below, above)
        self._layer.p = p0
        self._layer.show()
        self._layer.raise_()
        self._toast.raise_()
        self.overlay.raise_()
        self._kind = kind
        self._spring.jump(p0)

    def _run(self, target: float, velocity: Optional[float] = None, done: Optional[Callable[[], None]] = None,
             damping: float = 1.0) -> None:
        self._done = done
        self._spring.configure(damping, 0.4).animate_to(target, velocity=velocity, done=self._settled)

    def _settled(self) -> None:
        done, self._done = self._done, None
        if self._layer is not None:
            self._layer.hide()
            self._layer.deleteLater()
            self._layer = None
        self._kind = ""
        if done:
            done()

    def _finish_transition(self) -> None:
        """Jump any running transition to its end state."""
        if self._layer is None:
            return
        self._spring.stop()
        self._settled()

    def _prepare(self, page, snapshot: bool = True) -> Optional[QPixmap]:
        page.setParent(self.host)
        page.setGeometry(self.host.rect())
        page.show()
        return page.grab() if snapshot else None

    # ================================================================ navigation
    def push(self, page, animate: bool = True) -> None:
        if self.overlay.active:
            self.overlay.close_overlay()
        self._finish_transition()
        old = self.stack[-1] if self.stack else None
        if old is not None:
            page.topbar.set_back_text(old.title_text or S("coui_toolbar_navigation_back"))
        old_pm = old.grab() if (animate and old is not None) else None
        new_pm = self._prepare(page, snapshot=old_pm is not None)
        page.raise_()
        self.stack.append(page)
        if old is not None:
            old.hide()
        if old_pm is not None:
            self._start_layer(old_pm, new_pm, 0.0, "push")
            self._run(1.0)
        page.on_show()

    def pop(self) -> None:
        if self.overlay.active:
            self.overlay.close_overlay()
            return
        if len(self.stack) <= 1 or self._swipe is not None:
            return
        if self._layer is not None and self._kind == "push":
            # interrupted push: reverse the same motion from where it is, keeping its velocity
            page = self.stack.pop()
            under = self.top
            page.hide()
            under.show()
            self._kind = "pop"
            self._run(0.0, velocity=self._spring.velocity, done=lambda: self._popped(page, under))
            return
        self._finish_transition()
        page = self.stack.pop()
        under = self.top
        self._refresh(under)
        page_pm = page.grab()
        under_pm = self._prepare(under)
        page.hide()
        self._start_layer(under_pm, page_pm, 1.0, "pop")
        self._run(0.0, done=lambda: self._popped(page, under))

    def _popped(self, page, under) -> None:
        if page is not self.home:
            page.deleteLater()
        under.on_show()

    def _refresh(self, page) -> None:
        if page.dirty:
            page.dirty = False
            page.on_state("all")

    def open_page(self, name: str, **kw) -> None:
        page = PAGES[name](self, **kw)
        page.rebuild()
        self.push(page)

    def go_home(self) -> None:
        self._finish_transition()
        while len(self.stack) > 1:
            p = self.stack.pop()
            p.hide()
            p.deleteLater()
        self.home.show()
        self._refresh(self.home)
        self.home.on_show()

    # ================================================================ edge swipe back
    def eventFilter(self, obj, e) -> bool:  # noqa: N802
        t = e.type()
        if t not in (QEvent.MouseButtonPress, QEvent.MouseMove, QEvent.MouseButtonRelease):
            return False
        if self._swipe is None:
            if t != QEvent.MouseButtonPress or e.button() != Qt.LeftButton or len(self.stack) <= 1:
                return False
            if self.overlay.isVisible() or self._layer is not None or not isinstance(obj, QWidget):
                return False
            if not (obj is self.host or self.host.isAncestorOf(obj)):
                return False
            pos = self.host.mapFromGlobal(e.globalPosition().toPoint())
            if pos.x() > EDGE or pos.y() < 0:
                return False
            self._swipe_begin(pos.x())
            return True
        x = self.host.mapFromGlobal(e.globalPosition().toPoint()).x()
        if t == QEvent.MouseMove:
            self._swipe_move(x)
        elif t == QEvent.MouseButtonRelease:
            self._swipe_end(x)
        return True

    def _swipe_begin(self, x: float) -> None:
        page = self.top
        under = self.stack[-2]
        self._refresh(under)
        page_pm = page.grab()
        under_pm = self._prepare(under)
        page.hide()
        self._start_layer(under_pm, page_pm, 1.0, "swipe")
        self._swipe = {"x0": x, "page": page, "under": under}
        self._vt.reset(x)

    def _swipe_move(self, x: float) -> None:
        dx = max(0.0, x - self._swipe["x0"])
        self._vt.add(x)
        self._spring.jump(1.0 - dx / max(1, self.host.width()))       # 1:1 with the pointer

    def _swipe_end(self, x: float) -> None:
        s, self._swipe = self._swipe, None
        w = max(1, self.host.width())
        dx = max(0.0, x - s["x0"])
        v = self._vt.velocity()
        page, under = s["page"], s["under"]
        log.debug("swipe end dx=%.0f v=%.0f projected=%.0f width=%d", dx, v, dx + project(v), w)
        if dx + project(v) > w * 0.5:
            self.stack.remove(page)
            self._run(0.0, velocity=-v / w, done=lambda: self._popped(page, under))
        else:
            def cancel() -> None:
                under.hide()
                page.show()
            self._run(1.0, velocity=-v / w, done=cancel, damping=0.9)

    def open_device(self, address: str, name: str, connect: bool = True, animate: bool = True) -> None:
        dev = self.worker.device
        if dev.state.connected and dev.state.address != address:
            self.worker.disconnect()
        self.current = (address, name)
        self.settings.setValue("last_device", f"{address}|{name}")
        if not (dev.state.connected and dev.state.address == address):
            dev.state.address, dev.state.name = address, name
            dev.model = self.catalog.lookup(name=name)
        self._finish_transition()
        while len(self.stack) > 1:
            p = self.stack.pop()
            p.hide()
            p.deleteLater()
        self.home.show()
        page = DetailPage(self)
        page.rebuild()
        self.push(page, animate)
        if connect:
            self.connect_current()

    # ================================================================ connection
    def connect_current(self) -> None:
        if not self.current or self.worker.connecting or self.worker.device.state.connected:
            return
        self._last_attempt = time.monotonic()
        address, name = self.current
        self.toast(S("melody_common_device_connecting"), 1500)
        self.worker.connect(address, name, fail=lambda _e: self.toast(S("melody_ui_connect_fail_toast")))

    def disconnect(self) -> None:
        self._last_attempt = time.monotonic() + 120  # no auto-reconnect right after a manual disconnect
        self.worker.disconnect()

    def auto_connect_tick(self) -> None:
        dev = self.worker.device
        if not self.current or dev.state.connected or self.worker.connecting:
            return
        if time.monotonic() - self._last_attempt < 20:
            return

        def check(devs) -> None:
            d = next((x for x in devs if self.current and x.address == self.current[0]), None)
            if d is not None and d.connected and d.supported and not dev.state.connected and not self.worker.connecting:
                self.connect_current()
        self.worker.scan(then=check)

    def on_devices(self, devices: list) -> None:
        self.devices = devices
        self.home.devices = devices
        if self.top is self.home:
            self.home.on_state("devices")
        else:
            self.home.dirty = True

    # ================================================================ state fan-out
    def on_state(self, what: str) -> None:
        for p in self.stack[:-1]:
            p.dirty = True
        try:
            self.top.on_state(what)
        except RuntimeError:
            pass
        if not what.startswith("key:"):
            self._update_tray()

    def toast(self, text: str, ms: int = 2200) -> None:
        self._toast.show_text(text, ms)

    # ================================================================ theme
    def apply_stylesheet(self) -> None:
        theme.apply_app(QApplication.instance())

    def on_theme(self, _t) -> None:
        self.apply_stylesheet()
        self.tray_menu.setStyleSheet(theme.qss_menu())
        for p in self.stack:
            p.on_theme()
        self._tray_sig = None
        self._update_tray()

    # ================================================================ tray
    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray_menu = QMenu()
        self.tray_menu.setStyleSheet(theme.qss_menu())
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(lambda r: self.show_normal() if r == QSystemTrayIcon.Trigger else None)
        self._update_tray()
        self.tray.show()

    def _update_tray(self) -> None:
        dev = self.worker.device
        st, model = dev.state, dev.model
        parent = model.noise_parent_of(st.noise.current_index) if model else None
        batt = tuple(sorted((s, b.level, b.charging) for s, b in st.battery.items() if b.level > 0))
        sig = (st.connected, st.name, model.pid if model else None, parent.index if parent else None, batt)
        if sig == self._tray_sig:
            return
        self._tray_sig = sig
        m = self.tray_menu
        m.clear()
        m.addAction(S("heymelody_app_name"), self.show_normal)
        if st.connected and model and model.noise_modes:
            m.addSeparator()
            for mode in model.noise_modes:
                a = QAction(noise_mode_label(mode.mode_type), m, checkable=True)
                a.setChecked(parent is not None and parent.index == mode.index)
                a.triggered.connect(lambda _=False, i=mode.index: self.worker.submit(dev.set_noise_mode(i)))
                m.addAction(a)
        m.addSeparator()
        m.addAction(S("melody_ui_common_exit"), self.quit_app)
        names = {P.LEFT: S("melody_ui_function_device_left"), P.RIGHT: S("melody_ui_function_device_right"),
                 P.CASE: S("melody_ui_ear_box")}
        lines = [st.name or S("heymelody_app_name")]
        lines.append("  ".join(f"{names[s]} {lvl}%" for s, lvl, _c in batt) if st.connected and batt
                     else S("melody_ui_unconnect"))
        self.tray.setToolTip("\n".join(lines))
        lvl = min((lvl for s, lvl, _c in batt if s != P.CASE), default=None)
        self.tray.setIcon(battery_icon(lvl) if st.connected and lvl is not None else app_icon())

    # ================================================================ window placement
    # Everything is derived from the usable area of the window's current screen, so the window
    # fits any resolution / scaling (a fixed 440x900 overflowed a 1080p display at 125%).
    FRAME = 40          # title bar + borders (not part of resize()) before the window has a frame
    MIN_W, MIN_H = 380, 560

    def _screen(self):
        return (QApplication.screenAt(self.frameGeometry().center()) or self.screen()
                or QApplication.primaryScreen())

    def _frame_extra(self) -> tuple[int, int]:
        fr = self.frameGeometry()
        ew, eh = fr.width() - self.width(), fr.height() - self.height()
        return (ew, eh) if eh > 0 else (16, self.FRAME)          # no frame yet -> estimate

    def _apply_limits(self, avail) -> None:
        """Minimum size never larger than the screen (small laptops, high scaling)."""
        ew, eh = self._frame_extra()
        self.setMinimumSize(min(self.MIN_W, avail.width() - ew), min(self.MIN_H, avail.height() - eh))

    def _place_window(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            self.resize(440, 760)
            return
        saved = self.settings.value("window_geometry")
        if saved is not None and self.restoreGeometry(saved):   # the user's own size/position
            self._fit_to_screen()
            return
        avail = screen.availableGeometry()
        self._apply_limits(avail)
        ew, eh = self._frame_extra()
        self.setGeometry(default_geometry(avail, ew, eh, self.minimumWidth(), self.minimumHeight()))

    def _fit_to_screen(self, *_args) -> None:
        """Keep the whole window on its current screen - after restoring, moving to another
        monitor, or a resolution / scaling / taskbar change."""
        screen = self._screen()
        if screen is None or self.isMaximized() or self.isFullScreen():
            return
        avail = screen.availableGeometry()
        self._apply_limits(avail)
        ew, eh = self._frame_extra()
        w = min(self.width(), avail.width() - ew)
        h = min(self.height(), avail.height() - eh)
        if (w, h) != (self.width(), self.height()):
            self.resize(max(self.minimumWidth(), w), max(self.minimumHeight(), h))
        fr = self.frameGeometry()
        x = min(max(fr.x(), avail.left()), avail.right() + 1 - fr.width())
        y = min(max(fr.y(), avail.top()), avail.bottom() + 1 - fr.height())
        if (x, y) != (fr.x(), fr.y()):
            self.move(x, y)

    def _watch_screen(self, screen=None) -> None:
        """Re-fit when the window changes screen or the screen's usable area changes."""
        handle = self.windowHandle()
        if handle is None:
            return
        if not getattr(self, "_screen_hooked", False):
            self._screen_hooked = True
            handle.screenChanged.connect(self._watch_screen)
        old = getattr(self, "_watched", None)
        if old is not None:
            try:
                old.availableGeometryChanged.disconnect(self._fit_to_screen)
            except (RuntimeError, TypeError):
                pass
        self._watched = screen or handle.screen()
        if self._watched is not None:
            self._watched.availableGeometryChanged.connect(self._fit_to_screen)
        if screen is not None:                                  # moved to another monitor
            QTimer.singleShot(0, self._fit_to_screen)

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        if not getattr(self, "_shown_once", False):
            self._shown_once = True
            self._watch_screen()
            QTimer.singleShot(0, self._fit_to_screen)           # real frame size known now

    def _save_window(self) -> None:
        if not self.isMinimized():
            self.settings.setValue("window_geometry", self.saveGeometry())

    def hideEvent(self, e) -> None:  # noqa: N802
        self._save_window()                               # hiding to the tray counts as closing
        super().hideEvent(e)

    def show_normal(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_app(self) -> None:
        self._really_quit = True
        self.close()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() == Qt.Key_Escape or (e.key() == Qt.Key_Left and e.modifiers() & Qt.AltModifier):
            self.pop()
            return
        super().keyPressEvent(e)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.BackButton:
            self.pop()
            return
        super().mousePressEvent(e)

    def closeEvent(self, e: QCloseEvent) -> None:  # noqa: N802
        if not self._really_quit and self.tray.isVisible() and self.worker.device.state.connected:
            self.hide()
            e.ignore()
            return
        self._save_window()
        self.worker.shutdown()
        self.tray.hide()
        e.accept()
        QApplication.quit()
