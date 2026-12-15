"""Main window: page navigation, overlays, tray and auto-connect.

Smoothness:
  * page transitions slide two cached snapshots on one opaque layer (2 blits per frame) instead
    of moving live widget trees;
  * device events go only to the visible page - hidden pages are marked dirty and refresh when
    they come back;
  * the tray menu/icon is rebuilt only when what it shows actually changes.
"""
from __future__ import annotations

import time
from typing import Optional

from PySide6.QtCore import QEasingCurve, QRectF, QSettings, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QAction, QCloseEvent, QColor, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QSystemTrayIcon, QWidget

from melody import protocol as P
from melody.models import ModelCatalog

from . import theme
from .icons import app_icon, battery_icon
from .overlay import OverlayHost, Toast
from .pages.detail import DetailPage
from .pages.equalizer import CustomEqPage, EqualizerPage
from .pages.home import HomePage
from .pages.sub import ControlsPage, FindPage, FitTestPage, MoreSettingsPage, MultiConnectPage
from .strings import S, noise_mode_label
from .worker import Worker

PAGES = {"equalizer": EqualizerPage, "custom_eq": CustomEqPage, "controls": ControlsPage, "multi": MultiConnectPage,
         "find": FindPage, "more": MoreSettingsPage, "fit": FitTestPage}


class SlideLayer(QWidget):
    """Opaque layer that animates a page transition from two snapshots."""

    def __init__(self, parent: QWidget, below: QPixmap, above: QPixmap, forward: bool) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.below, self.above, self.forward = below, above, forward
        self.p = 0.0
        self.setGeometry(parent.rect())

    def paintEvent(self, _e) -> None:  # noqa: N802
        w = self.width()
        p = QPainter(self)
        k = self.p if self.forward else 1.0 - self.p   # 0 = "above" off-screen right, 1 = in place
        p.drawPixmap(int(-w * 0.25 * k), 0, self.below)
        dim = QColor(0, 0, 0, int(40 * k))
        p.fillRect(self.rect(), dim)
        x = int(w * (1.0 - k))
        grad = QLinearGradient(x - 16, 0, x, 0)
        grad.setColorAt(0, QColor(0, 0, 0, 0))
        grad.setColorAt(1, QColor(0, 0, 0, int(35 * min(1.0, k * 3))))
        p.fillRect(QRectF(x - 16, 0, 16, self.height()), grad)
        p.drawPixmap(x, 0, self.above)


class MainWindow(QMainWindow):
    def __init__(self, catalog: ModelCatalog) -> None:
        super().__init__()
        self.catalog = catalog
        self.settings = QSettings("MelodyWindows", "Melody")
        self.worker = Worker(catalog)
        self.devices: list = []
        self.current: Optional[tuple[str, str]] = None
        self._last_attempt = 0.0
        self._really_quit = False
        self._tray_sig = None
        self.setWindowTitle(S("heymelody_app_name"))
        self.setWindowIcon(app_icon())
        self.resize(440, 900)
        self.setMinimumSize(380, 620)

        self.host = QWidget()
        self.setCentralWidget(self.host)
        self.stack: list = []
        self.overlay = OverlayHost(self.host)
        self._toast = Toast(self.host)
        self._layer: Optional[SlideLayer] = None
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(250)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._on_anim)
        self._anim.finished.connect(self._end_transition)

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

    # ================================================================ transitions
    @property
    def top(self):
        return self.stack[-1]

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        for p in self.stack:
            p.setGeometry(self.host.rect())
        if self._layer is not None:
            self._end_transition()

    def _on_anim(self, v) -> None:
        if self._layer is not None:
            self._layer.p = float(v)
            self._layer.update()

    def _end_transition(self) -> None:
        self._anim.stop()
        if self._layer is not None:
            self._layer.hide()
            self._layer.deleteLater()
            self._layer = None

    def _transition(self, below: QPixmap, above: QPixmap, forward: bool) -> None:
        self._end_transition()
        self._layer = SlideLayer(self.host, below, above, forward)
        self._layer.show()
        self._layer.raise_()
        self._toast.raise_()
        self._anim.start()

    def _prepare(self, page) -> QPixmap:
        page.setParent(self.host)
        page.setGeometry(self.host.rect())
        page.show()
        page.layout().activate()
        return page.grab()

    def push(self, page, animate: bool = True) -> None:
        if self.overlay.active:
            self.overlay.close_overlay()
        old = self.stack[-1] if self.stack else None
        old_pm = old.grab() if (animate and old is not None) else None
        new_pm = self._prepare(page)
        page.raise_()
        self.stack.append(page)
        if old is not None:
            old.hide()
        if old_pm is not None:
            self._transition(old_pm, new_pm, forward=True)
        self.overlay.raise_()
        page.on_show()

    def pop(self) -> None:
        if self.overlay.active:
            self.overlay.close_overlay()
            return
        if len(self.stack) <= 1:
            return
        page = self.stack.pop()
        under = self.top
        if under.dirty:
            under.dirty = False
            under.on_state("all")
        page_pm = page.grab()
        under_pm = self._prepare(under)
        page.hide()
        if page is not self.home:
            page.deleteLater()
        self._transition(under_pm, page_pm, forward=False)
        self.overlay.raise_()
        under.on_show()

    def open_page(self, name: str, **kw) -> None:
        page = PAGES[name](self, **kw)
        page.rebuild()
        self.push(page)

    def go_home(self) -> None:
        while len(self.stack) > 1:
            self.pop()

    def open_device(self, address: str, name: str, connect: bool = True, animate: bool = True) -> None:
        dev = self.worker.device
        if dev.state.connected and dev.state.address != address:
            self.worker.disconnect()
        self.current = (address, name)
        self.settings.setValue("last_device", f"{address}|{name}")
        if not (dev.state.connected and dev.state.address == address):
            dev.state.address, dev.state.name = address, name
            dev.model = self.catalog.lookup(name=name)
        while len(self.stack) > 1:
            p = self.stack.pop()
            p.hide()
            p.deleteLater()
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
        self.worker.shutdown()
        self.tray.hide()
        e.accept()
        QApplication.quit()
