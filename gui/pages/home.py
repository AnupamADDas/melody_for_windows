"""Device list (HeyMelody home): paired OnePlus/OPPO earbuds as cards."""
from __future__ import annotations

import os

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from .. import theme
from ..strings import S
from ..widgets import BatteryStrip, RoundedPanel, label
from .base import Page

_IMG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "images",
                    "melody_ui_detail_default_img.webp")


class _Thumb(QWidget):
    _pm: QPixmap | None = None

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(84, 84)
        if _Thumb._pm is None:
            _Thumb._pm = QPixmap(_IMG)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setPen(Qt.NoPen)
        p.setBrush(theme.current().c("mode_unselected"))
        p.drawRoundedRect(QRectF(0, 0, 84, 84), 16, 16)
        if not self._pm.isNull():
            p.drawPixmap(QRectF(6, 6, 72, 72).toRect(), self._pm)


class DeviceCard(RoundedPanel):
    clicked = Signal()

    def __init__(self, name: str, status: str, connected: bool) -> None:
        super().__init__("card_bg", 20)
        self.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 14, 18, 14)
        h.setSpacing(14)
        h.addWidget(_Thumb())
        col = QVBoxLayout()
        col.setSpacing(4)
        col.addStretch(1)
        col.addWidget(label(name, "rowTitle", wrap=True))
        self.battery = BatteryStrip()
        self.battery.hide()
        col.addWidget(self.battery)
        col.addWidget(label(status, "rowStatusBlue" if connected else "rowSummary"))
        col.addStretch(1)
        h.addLayout(col, 1)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if self.rect().contains(e.position().toPoint()):
            self.clicked.emit()


class HomePage(Page):
    show_back = False

    def __init__(self, app) -> None:
        super().__init__(app)
        self.topbar.title.setText(S("melody_common_my_devices"))
        self.topbar.title.setObjectName("bigTitle")
        theme.style_label(self.topbar.title, "bigTitle")
        self.devices: list = []

    def _melody(self) -> list:
        return [d for d in self.devices if d.supported]

    def signature(self):
        st = self.st
        return (tuple((d.address, d.name, d.connected) for d in self._melody()), st.connected, st.address,
                tuple(sorted((s, b.level, b.charging) for s, b in st.battery.items())) if st.connected else ())

    def build(self) -> None:
        st = self.st
        for d in self._melody():
            active = st.connected and st.address == d.address
            card = DeviceCard(d.name, S("melody_ui_connected" if active or d.connected else "melody_ui_unconnect"),
                              active or d.connected)
            if active:
                card.battery.update_state(True, st.battery, "")
                card.battery.show()
            card.clicked.connect(lambda d=d: self.app.open_device(d.address, d.name))
            self.body.addWidget(card)

    def set_devices(self, devices: list) -> None:
        self.devices = devices
        self.on_state("devices")

    def on_show(self) -> None:
        self.app.worker.scan()
