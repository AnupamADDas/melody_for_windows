"""Icons painted at runtime so the app has no binary assets."""
from __future__ import annotations

from functools import lru_cache
from typing import Optional

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap

ACCENT = QColor("#0A7FFB")  # HeyMelody theme blue


@lru_cache(maxsize=1)
def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        s = size / 64.0
        p.setBrush(ACCENT)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(2 * s, 2 * s, 60 * s, 60 * s), 14 * s, 14 * s)
        pen = QPen(QColor("white"), max(1.5, 5 * s), Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        path = QPainterPath()
        path.moveTo(16 * s, 38 * s)
        path.cubicTo(16 * s, 14 * s, 48 * s, 14 * s, 48 * s, 38 * s)
        p.drawPath(path)
        p.setBrush(QColor("white"))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(11 * s, 34 * s, 11 * s, 18 * s), 4 * s, 4 * s)
        p.drawRoundedRect(QRectF(42 * s, 34 * s, 11 * s, 18 * s), 4 * s, 4 * s)
        p.end()
        icon.addPixmap(pm)
    return icon


def battery_icon(level: Optional[int]) -> QIcon:
    size = 64
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    color = QColor("#e5484d") if (level or 0) <= 20 else QColor("#30a46c")
    p.setBrush(QColor("#1c1c1f"))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(0, 0, 64, 64), 14, 14)
    p.setPen(color)
    f = QFont("Segoe UI", 26, QFont.Bold)
    p.setFont(f)
    p.drawText(QRectF(0, 0, 64, 64), Qt.AlignCenter, "?" if level is None else str(level))
    p.end()
    return QIcon(pm)
