"""Device list: paired OnePlus/OPPO earbuds as an inset-grouped list (Settings › Bluetooth style)."""
from __future__ import annotations

import os

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QVBoxLayout, QWidget

from .. import theme
from ..strings import S
from ..widgets import BatteryStrip, JumpRow
from .base import Page

_IMG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "images",
                    "melody_ui_detail_default_img.webp")


class _Thumb(QWidget):
    _pm: QPixmap | None = None

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(52, 52)
        if _Thumb._pm is None:
            _Thumb._pm = QPixmap(_IMG)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setPen(Qt.NoPen)
        p.setBrush(theme.current().c("page_bg"))
        p.drawRoundedRect(QRectF(0, 0, 52, 52), 12, 12)
        if not self._pm.isNull():
            p.drawPixmap(QRectF(4, 4, 44, 44).toRect(), self._pm)


class DeviceRow(JumpRow):
    def __init__(self, name: str, status: str, battery=None) -> None:
        super().__init__(name, status)
        self.h.insertWidget(0, _Thumb(), 0, Qt.AlignVCenter)
        self.h.setContentsMargins(12, 10, 16, 10)
        self.setMinimumHeight(72)
        if battery is not None:
            strip = BatteryStrip()
            strip.layout().setSpacing(14)
            strip.layout().takeAt(0)                 # left-align (drop the leading stretch)
            col = self.h.itemAt(1).layout()
            col.addWidget(strip)
            strip.update_state(True, battery, "")
            self.set_summary(None)


class HomePage(Page):
    show_back = False

    def __init__(self, app) -> None:
        super().__init__(app)
        self.set_title(S("melody_common_my_devices"))
        self.devices: list = []

    def _melody(self) -> list:
        return [d for d in self.devices if d.supported]

    def signature(self):
        st = self.st
        return (tuple((d.address, d.name, d.connected) for d in self._melody()), st.connected, st.address,
                tuple(sorted((s, b.level, b.charging) for s, b in st.battery.items())) if st.connected else ())

    def build(self) -> None:
        st = self.st
        devices = self._melody()
        if not devices:
            return
        sec = self.section()
        for d in devices:
            active = st.connected and st.address == d.address
            row = DeviceRow(d.name, S("melody_ui_connected" if active or d.connected else "melody_ui_unconnect"),
                            st.battery if active else None)
            row.clicked.connect(lambda d=d: self.app.open_device(d.address, d.name))
            sec.add(row)

    def set_devices(self, devices: list) -> None:
        self.devices = devices
        self.on_state("devices")

    def on_show(self) -> None:
        self.app.worker.scan()
