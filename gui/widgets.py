"""Apple-style widgets: inset-grouped lists, iOS switch, segmented control, nav bar...

Interaction rules (WWDC "Designing Fluid Interfaces"):
  * feedback on press, never only on release (cells highlight, buttons shrink instantly);
  * every animation is a spring from the *current* value, so it can be grabbed / reversed;
  * drags track 1:1 and hand their release velocity to the settling spring.
"""
from __future__ import annotations

import os
from typing import Callable, Optional

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractSlider, QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget,
)

from . import theme
from .motion import Spring, VelocityTracker, project
from .vector import drawable_pixmap

_ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")


# =========================================================================== text
def label(text: str, style: str, wrap: bool = False) -> QLabel:
    """QLabel styled from theme.TEXT_STYLES (font + palette; no stylesheet)."""
    lbl = QLabel(text)
    lbl.setObjectName(style)
    lbl.setWordWrap(wrap)
    theme.style_label(lbl, style)
    return lbl


def icon_label(name: str, size: int, color: Optional[str] = None, force: bool = True) -> QLabel:
    lbl = QLabel()
    lbl.setFixedSize(size, size)
    lbl.setPixmap(drawable_pixmap(name, size, color or theme.current().icon_tint, force))
    return lbl


def draw_chevron(p: QPainter, cx: float, cy: float, h: float, color: QColor, left: bool = False,
                 width: float = 2.0) -> None:
    """SF-style chevron (› or ‹) with round caps."""
    pen = QPen(color, width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    w = h * 0.55
    path = QPainterPath()
    if left:
        path.moveTo(cx + w / 2, cy - h / 2)
        path.lineTo(cx - w / 2, cy)
        path.lineTo(cx + w / 2, cy + h / 2)
    else:
        path.moveTo(cx - w / 2, cy - h / 2)
        path.lineTo(cx + w / 2, cy)
        path.lineTo(cx - w / 2, cy + h / 2)
    p.drawPath(path)


def draw_checkmark(p: QPainter, cx: float, cy: float, size: float, color: QColor) -> None:
    pen = QPen(color, 2.2)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    path = QPainterPath()
    path.moveTo(cx - size * 0.45, cy)
    path.lineTo(cx - size * 0.1, cy + size * 0.35)
    path.lineTo(cx + size * 0.5, cy - size * 0.38)
    p.drawPath(path)


# =========================================================================== surfaces
class RoundedPanel(QFrame):
    """Self-painted rounded background. ``bg`` is a Theme colour token."""

    def __init__(self, bg: str = "card_bg", radius: float = 12.0, top_only: bool = False) -> None:
        super().__init__()
        self.bg, self.radius, self.top_only = bg, radius, top_only

    def paintEvent(self, _e) -> None:  # noqa: N802
        if not self.bg:
            return  # transparent container
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(theme.current().c(self.bg))
        r = QRectF(self.rect())
        if self.top_only:
            r.adjust(0, 0, 0, self.radius)
        p.drawRoundedRect(r, self.radius, self.radius)


def fill_hairline(p: QPainter, dpr: float, x: float, y: float, length: float, color: QColor,
                  vertical: bool = False) -> None:
    """A separator exactly one *device* pixel thick at any display scale. A 1px logical line at
    125% would cover 1 or 2 physical rows depending on where it lands (uneven separators); an
    aliased fill 1 device px thick always covers exactly one pixel row/column."""
    t = 1.0 / max(dpr, 1.0)
    p.save()
    p.setRenderHint(QPainter.Antialiasing, False)
    p.fillRect(QRectF(x, y, t, length) if vertical else QRectF(x, y, length, t), color)
    p.restore()


class Hairline(QWidget):
    """Cell separator: inset from the leading edge, runs to the trailing edge (iOS)."""

    def __init__(self, inset: int = 16, vertical: bool = False) -> None:
        super().__init__()
        self.inset = inset
        self.vertical = vertical
        if vertical:
            self.setFixedWidth(1)
        else:
            self.setFixedHeight(1)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        c = theme.current().c("separator")
        if self.vertical:
            fill_hairline(p, self.devicePixelRatioF(), 0, self.inset, self.height() - self.inset, c, True)
        else:
            fill_hairline(p, self.devicePixelRatioF(), self.inset, 0, self.width() - self.inset, c)


# =========================================================================== press feedback
class _Pressable:
    """Mixin: instant highlight on press, spring fade-out on release (cell deselection)."""

    def _init_press(self) -> None:
        self._press = Spring(0.0, 1.0, 0.25, self)
        self._press.valueChanged.connect(lambda _v: self.update())
        self._down = False

    def _press_down(self) -> None:
        self._down = True
        self._press.jump(1.0)

    def _press_up(self) -> None:
        self._down = False
        self._press.animate_to(0.0)


# =========================================================================== switch
class ToggleSwitch(QAbstractButton, _Pressable):
    """iOS switch: 51x31, green when on; spring thumb that stretches while pressed."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(51, 31)
        self._pos = Spring(0.0, 0.82, 0.3, self)
        self._pos.valueChanged.connect(lambda _v: self.update())
        self._init_press()
        self.toggled.connect(lambda on: self._pos.animate_to(1.0 if on else 0.0))

    def setCheckedSilently(self, on: bool) -> None:  # noqa: N802
        self.blockSignals(True)
        self.setChecked(on)
        self.blockSignals(False)
        self._pos.jump(1.0 if on else 0.0)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        self._press_down()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        self._press_up()
        super().mouseReleaseEvent(e)

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        k = max(0.0, min(1.0, self._pos.value))
        off = QColor("#39393D") if t.dark else QColor("#E9E9EA")
        on = QColor(t.green)
        track = QColor(int(off.red() + (on.red() - off.red()) * k), int(off.green() + (on.green() - off.green()) * k),
                       int(off.blue() + (on.blue() - off.blue()) * k))
        if not self.isEnabled():
            p.setOpacity(0.4)
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0, 0, 51, 31), 15.5, 15.5)
        stretch = 7.0 * self._press.value                       # thumb widens while held
        w = 27 + stretch
        x = 2 + self._pos.value * (51 - 4 - 27) - (stretch if self._pos.value > 0.5 else 0)
        for i, a in ((3, 18), (1, 28)):                         # soft shadow
            p.setBrush(QColor(0, 0, 0, a))
            p.drawRoundedRect(QRectF(x, 2 + i * 0.6, w, 27), 13.5, 13.5)
        p.setBrush(QColor("#FFFFFF"))
        p.drawRoundedRect(QRectF(x, 2, w, 27), 13.5, 13.5)


# =========================================================================== buttons
class PillButton(QAbstractButton, _Pressable):
    """Filled / gray / destructive / plain button; shrinks to 97% on press."""

    def __init__(self, text: str, kind: str = "filled") -> None:
        super().__init__()
        self.setText(text)
        self.kind = kind
        self.setCursor(Qt.PointingHandCursor)
        self._init_press()
        self.setMinimumHeight(50)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(max(120, self.fontMetrics().horizontalAdvance(self.text()) + 48), 50)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        self._press_down()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        self._press_up()
        super().mouseReleaseEvent(e)

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = 1.0 - 0.03 * self._press.value
        p.translate(self.width() / 2, self.height() / 2)
        p.scale(s, s)
        p.translate(-self.width() / 2, -self.height() / 2)
        if not self.isEnabled():
            p.setOpacity(0.35)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self.kind == "filled":
            bg, fg = QColor(t.accent), QColor("#FFFFFF")
        elif self.kind == "destructive":
            bg, fg = t.c("fill"), QColor(t.danger)
        elif self.kind == "plain":
            bg, fg = QColor(0, 0, 0, 0), QColor(t.accent)
        elif self.kind == "plain_destructive":
            bg, fg = QColor(0, 0, 0, 0), QColor(t.danger)
        else:
            bg, fg = t.c("fill"), QColor(t.accent)
        plain = self.kind.startswith("plain")
        if self._press.value > 0 and not plain:
            bg = bg.darker(100 + int(12 * self._press.value)) if not t.dark else bg.lighter(100 + int(25 * self._press.value))
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, 14, 14)
        if plain and self._press.value > 0:
            p.setOpacity(1.0 - 0.6 * self._press.value)
        p.setPen(fg)
        p.setFont(theme.font(17, QFont.DemiBold, -0.2))
        p.drawText(r, Qt.AlignCenter, self.text())


def button(text: str, kind: str = "filled") -> PillButton:
    """kind: filled | gray | destructive | plain (old names primary/secondary/danger/text map too)."""
    kind = {"primary": "filled", "secondary": "gray", "danger": "destructive", "text": "plain"}.get(kind, kind)
    return PillButton(text, kind)


# =========================================================================== rows
class Row(QFrame, _Pressable):
    """Inset-grouped cell: 17px title (+ optional 15px subtitle), accessories on the right."""
    clicked = Signal()

    def __init__(self, title: str, summary: Optional[str] = None, clickable: bool = False,
                 title_obj: str = "rowTitle") -> None:
        super().__init__()
        self._clickable = clickable
        self.first = self.last = False
        self._init_press()
        self.setMinimumHeight(46)
        if clickable:
            self.setCursor(Qt.PointingHandCursor)
        self.h = QHBoxLayout(self)
        self.h.setContentsMargins(16, 11, 16, 11)
        self.h.setSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.title = label(title, title_obj, wrap=True)
        self.summary = label(summary or "", "rowSummary", wrap=True)
        col.addWidget(self.title)
        col.addWidget(self.summary)
        self.h.addLayout(col, 1)
        # only toggle visibility once parented (parentless setVisible(True) = native window)
        if not summary:
            self.summary.hide()

    def set_summary(self, text: Optional[str]) -> None:
        if self.summary.text() != (text or ""):
            self.summary.setText(text or "")
        self.summary.setVisible(bool(text))

    def set_position(self, first: bool, last: bool) -> None:
        self.first, self.last = first, last

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if self._clickable and self.isEnabled() and e.button() == Qt.LeftButton:
            self._press_down()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        # drag away cancels, drag back re-arms (iOS touch hysteresis)
        inside = self.rect().adjusted(-10, -10, 10, 10).contains(e.position().toPoint())
        if self._down and not inside:
            self._press_up()
            self._cancelled = True
        elif inside and getattr(self, "_cancelled", False) and e.buttons() & Qt.LeftButton:
            self._cancelled = False
            self._press_down()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        was = self._down
        self._cancelled = False
        if was:
            self._press_up()
            if self.rect().adjusted(-10, -10, 10, 10).contains(e.position().toPoint()):
                self.on_click()

    def on_click(self) -> None:
        self.clicked.emit()

    def paintEvent(self, _e) -> None:  # noqa: N802
        k = self._press.value
        if k <= 0.001 or not self.isEnabled():
            return
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        rad = 12.0
        path = QPainterPath()
        tl = rad if self.first else 0
        bl = rad if self.last else 0
        path.moveTo(r.left() + tl, r.top())
        path.lineTo(r.right() - tl, r.top())
        path.quadTo(r.right(), r.top(), r.right(), r.top() + tl)
        path.lineTo(r.right(), r.bottom() - bl)
        path.quadTo(r.right(), r.bottom(), r.right() - bl, r.bottom())
        path.lineTo(r.left() + bl, r.bottom())
        path.quadTo(r.left(), r.bottom(), r.left(), r.bottom() - bl)
        path.lineTo(r.left(), r.top() + tl)
        path.quadTo(r.left(), r.top(), r.left() + tl, r.top())
        c = t.c("card_pressed")
        c.setAlphaF(c.alphaF() * k)
        p.fillPath(path, c)


class _Chevron(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(10, 18)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        draw_chevron(p, 5, 9, 12, theme.current().c("chevron"), width=2.0)


class JumpRow(Row):
    """Disclosure cell: title, optional value on the right, chevron."""

    def __init__(self, title: str, summary: Optional[str] = None, status: Optional[str] = None,
                 blue_status: bool = False, on_click: Optional[Callable[[], None]] = None) -> None:
        super().__init__(title, summary, clickable=True)
        self.status = label(status or "", "rowStatus")
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.status.setMaximumWidth(190)
        self.chevron = _Chevron()
        self.h.addWidget(self.status, 0, Qt.AlignVCenter)
        self.h.addWidget(self.chevron, 0, Qt.AlignVCenter)
        self._own_summary = bool(summary)
        self._status_text = status or ""
        self._stacked = False
        if not status:
            self.status.hide()
        if on_click:
            self.clicked.connect(on_click)

    def set_summary(self, text: Optional[str]) -> None:
        self._own_summary = bool(text)
        super().set_summary(text)

    def set_status(self, text: Optional[str]) -> None:
        self._status_text = text or ""
        if self._stacked:
            self._stacked = False
            Row.set_summary(self, None)
        if self.status.text() != self._status_text:
            self.status.setText(self._status_text)
        self.status.setVisible(bool(text))
        self._fit()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._fit()

    def _fit(self) -> None:
        """iOS value cell: title and value side by side; if they don't fit, the value moves under
        the title (instead of the title wrapping next to it)."""
        if not self._status_text or self._own_summary:
            return
        m = self.h.contentsMargins()
        need = (QFontMetricsCompat.width(self.title.font(), self.title.text())
                + QFontMetricsCompat.width(self.status.font(), self._status_text)
                + m.left() + m.right() + 3 * self.h.spacing() + self.chevron.width() + 8)
        stacked = need > self.width()
        if stacked == self._stacked:
            return
        self._stacked = stacked
        self.status.setVisible(not stacked)
        Row.set_summary(self, self._status_text if stacked else None)


class SwitchRow(Row):
    toggled = Signal(bool)

    def __init__(self, title: str, summary: Optional[str] = None, checked: bool = False,
                 on_toggled: Optional[Callable[[bool], None]] = None) -> None:
        super().__init__(title, summary, clickable=False)
        self.switch = ToggleSwitch()
        self.switch.setCheckedSilently(checked)
        self.h.addWidget(self.switch, 0, Qt.AlignVCenter)
        self.switch.toggled.connect(self.toggled.emit)
        if on_toggled:
            self.toggled.connect(on_toggled)

    def set_checked(self, on: bool) -> None:
        if self.switch.isChecked() != on:
            self.switch.setCheckedSilently(on)


class StaticRow(Row):
    """Title on the left, value on the right (long values wrap below as a subtitle)."""

    def __init__(self, title: str, value: Optional[str] = None) -> None:
        long_value = bool(value) and len(value) > 26
        super().__init__(title, value if long_value else None, clickable=False)
        self.value = label("" if long_value else (value or ""), "rowStatus")
        self.value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.value.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.h.addWidget(self.value, 0, Qt.AlignVCenter)
        if long_value or not value:
            self.value.hide()

    def set_summary(self, text: Optional[str]) -> None:
        if self.value.text() != (text or ""):
            self.value.setText(text or "")
        self.value.setVisible(bool(text))


class DangerRow(Row):
    def __init__(self, title: str, on_click: Callable[[], None]) -> None:
        super().__init__(title, None, clickable=True, title_obj="rowTitleDanger")
        self.clicked.connect(on_click)


class _Check(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(22, 22)
        self.on = False

    def paintEvent(self, _e) -> None:  # noqa: N802
        if not self.on:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        draw_checkmark(p, 11, 11, 15, QColor(theme.current().accent))


class ChoiceRow(Row):
    """List option with a tint checkmark when selected (single or multiple selection)."""

    def __init__(self, title: str, summary: Optional[str] = None, selected: bool = False,
                 on_click: Optional[Callable[[], None]] = None, multi: bool = False) -> None:
        super().__init__(title, summary, clickable=True)
        self.multi = multi
        self.mark = _Check()
        self.h.addWidget(self.mark, 0, Qt.AlignVCenter)
        self.set_selected(selected)
        if on_click:
            self.clicked.connect(on_click)

    def set_selected(self, on: bool) -> None:
        self.selected = on
        self.mark.on = on
        self.mark.update()


class InfoButton(QAbstractButton, _Pressable):
    """Circled "i" detail-disclosure button (UIButton.ButtonType.detailDisclosure)."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(30, 30)
        self.setCursor(Qt.PointingHandCursor)
        self._init_press()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        self._press_down()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        self._press_up()
        super().mouseReleaseEvent(e)

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(1.0 - 0.6 * self._press.value)
        c = QColor(t.accent)
        p.setPen(QPen(c, 1.6))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(5, 5, 20, 20))
        p.setPen(c)
        p.setFont(theme.font(13, QFont.Bold))
        p.drawText(QRectF(5, 5, 20, 20), Qt.AlignCenter, "i")


class Slider(QAbstractSlider):
    """UISlider: 4px track, tint fill from the minimum, 28px round white thumb with a soft shadow
    (the same knob as the switch). Click anywhere to jump, then drag; the wheel is left to the
    page so scrolling never changes a value by accident."""
    R = 14.0  # thumb radius

    def __init__(self, orientation=Qt.Horizontal) -> None:
        super().__init__()
        self.setOrientation(orientation)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self._grab = 0.0
        if orientation == Qt.Horizontal:
            self.setFixedHeight(32)
        else:
            self.setFixedWidth(32)

    def _span(self) -> float:
        length = self.width() if self.orientation() == Qt.Horizontal else self.height()
        return max(1.0, length - 2 * self.R)

    def _frac(self) -> float:
        rng = self.maximum() - self.minimum()
        return 0.0 if rng <= 0 else (self.sliderPosition() - self.minimum()) / rng

    def _center(self) -> float:
        """Thumb centre along the track (px)."""
        if self.orientation() == Qt.Horizontal:
            return self.R + self._frac() * self._span()
        return self.R + (1.0 - self._frac()) * self._span()

    def _value_at(self, pos: float) -> int:
        f = (pos - self.R) / self._span()
        if self.orientation() != Qt.Horizontal:
            f = 1.0 - f
        f = max(0.0, min(1.0, f))
        return round(self.minimum() + f * (self.maximum() - self.minimum()))

    def _pos(self, e) -> float:
        pt = e.position()
        return pt.x() if self.orientation() == Qt.Horizontal else pt.y()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() != Qt.LeftButton:
            return
        pos = self._pos(e)
        self._grab = pos - self._center() if abs(pos - self._center()) <= self.R else 0.0
        self.setSliderDown(True)
        self.setSliderPosition(self._value_at(pos - self._grab))

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self.isSliderDown():
            self.setSliderPosition(self._value_at(self._pos(e) - self._grab))

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if self.isSliderDown():
            self.setSliderDown(False)

    def wheelEvent(self, e) -> None:  # noqa: N802
        e.ignore()

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.4)
        horiz = self.orientation() == Qt.Horizontal
        c = self._center()
        mid = (self.height() if horiz else self.width()) / 2
        p.setPen(Qt.NoPen)
        # the track runs edge to edge (aligned with the cell text); the thumb stays inside it
        if horiz:
            track = QRectF(2, mid - 2, self.width() - 4, 4)
            fill = QRectF(2, mid - 2, c - 2, 4)
            knob = QPointF(c, mid)
        else:
            track = QRectF(mid - 2, 2, 4, self.height() - 4)
            fill = QRectF(mid - 2, c, 4, self.height() - 2 - c)
            knob = QPointF(mid, c)
        p.setBrush(t.c("fill"))
        p.drawRoundedRect(track, 2, 2)
        p.setBrush(QColor(t.accent))
        p.drawRoundedRect(fill, 2, 2)
        for dy, a in ((2.0, 16), (0.8, 26)):                     # soft shadow, like the switch knob
            p.setBrush(QColor(0, 0, 0, a))
            p.drawEllipse(knob + QPointF(0, dy), self.R, self.R)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(knob, self.R - 0.5, self.R - 0.5)


class SliderRow(QWidget):
    def __init__(self, title: Optional[str], minimum: int, maximum: int, value: int,
                 on_release: Callable[[int], None], fmt: Callable[[int], str] = str) -> None:
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 6, 16, 6)
        v.setSpacing(2)
        if title:
            v.addWidget(label(title, "rowSummary"))
        line = QHBoxLayout()
        line.setSpacing(12)
        self.slider = Slider(Qt.Horizontal)
        self.slider.setRange(minimum, maximum)
        self.slider.setValue(value)
        self.value_lbl = label(fmt(value), "rowStatus")
        self.value_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.value_lbl.setMinimumWidth(QFontMetricsCompat.width(theme.text_font("rowStatus"), "-00"))
        line.addWidget(self.slider, 1)
        line.addWidget(self.value_lbl)
        v.addLayout(line)
        self.slider.valueChanged.connect(lambda x: self.value_lbl.setText(fmt(x)))
        self.slider.sliderReleased.connect(lambda: on_release(self.slider.value()))
        self._fmt = fmt

    def set_value(self, value: int) -> None:
        if not self.slider.isSliderDown():
            self.slider.blockSignals(True)
            self.slider.setValue(value)
            self.slider.blockSignals(False)
            self.slider.update()
            self.value_lbl.setText(self._fmt(value))


# =========================================================================== grouped list
class Card(RoundedPanel):
    """Inset-grouped section body (12px radius); rows separated by inset hairlines."""

    def __init__(self, bg: str = "card_bg", radius: float = 12.0) -> None:
        super().__init__(bg, radius)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(0)
        self.rows: list[QWidget] = []

    def add(self, w: QWidget, divider: bool = True) -> QWidget:
        if self.rows and divider:
            self.v.addWidget(Hairline())
        self.v.addWidget(w)
        self.rows.append(w)
        for i, r in enumerate(self.rows):
            if isinstance(r, Row):
                r.set_position(i == 0, i == len(self.rows) - 1)
        return w


class Section(QWidget):
    """Uppercase header + card + footer (UITableView.Style.insetGrouped)."""

    def __init__(self, title: Optional[str] = None, action: Optional[tuple[str, Callable[[], None]]] = None,
                 footer: Optional[str] = None) -> None:
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(7)
        if title or action:
            h = QHBoxLayout()
            h.setContentsMargins(16, 0, 8, 0)
            if title:
                h.addWidget(label(title.upper(), "categoryTitle"))
            h.addStretch(1)
            if action:
                b = button(action[0], "plain")
                b.setMinimumHeight(24)
                b.clicked.connect(action[1])
                h.addWidget(b)
                self.action_button = b
            v.addLayout(h)
        self.card = Card()
        v.addWidget(self.card)
        self.footer = label(footer or "", "footer", wrap=True)
        self.footer.setContentsMargins(16, 0, 16, 0)
        v.addWidget(self.footer)
        if not footer:
            self.footer.hide()

    def add(self, w: QWidget, divider: bool = True) -> QWidget:
        return self.card.add(w, divider)

    def set_footer(self, text: Optional[str]) -> None:
        self.footer.setText(text or "")
        self.footer.setVisible(bool(text))


# =========================================================================== segmented control
class SegmentedControl(QWidget):
    """UISegmentedControl with icon + label segments. The thumb is a spring: click to move it,
    or drag it 1:1 and flick - the release velocity projects which segment it lands on."""
    selected = Signal(int)

    def __init__(self, items: list[tuple[str, Optional[str]]], index: int = -1) -> None:
        super().__init__()
        self.items = items
        self.index = index
        self.busy = -1
        self.has_icons = any(icon for _t, icon in items)
        self.setFixedHeight(76 if self.has_icons else 34)
        self.setCursor(Qt.PointingHandCursor)
        self._thumb = Spring(float(max(index, 0)), 1.0, 0.32, self)
        self._thumb.valueChanged.connect(lambda _v: self.update())
        self._alpha = Spring(1.0 if index >= 0 else 0.0, 1.0, 0.25, self)
        self._alpha.valueChanged.connect(lambda _v: self.update())
        self._pressed_seg = -1
        self._drag = False
        self._grab_dx = 0.0
        self._vt = VelocityTracker()

    # ----------------------------------------------------------------- geometry
    def _seg_w(self) -> float:
        return (self.width() - 4) / max(1, len(self.items))

    def _seg_at(self, x: float) -> int:
        return max(0, min(len(self.items) - 1, int((x - 2) // self._seg_w())))

    def set_index(self, index: int, animate: bool = True) -> None:
        if index == self.index and (self._thumb.running or self._thumb.value == index):
            return
        self.index = index
        if index < 0:
            self._alpha.animate_to(0.0)
            return
        if self._alpha.value < 0.01 or not animate:
            self._thumb.jump(float(index))
        else:
            self._thumb.configure(1.0, 0.32).animate_to(float(index))
        self._alpha.animate_to(1.0)

    def set_busy(self, index: int) -> None:
        self.busy = index
        self.update()

    # ----------------------------------------------------------------- input
    def mousePressEvent(self, e) -> None:  # noqa: N802
        if not self.isEnabled():
            return
        x = e.position().x()
        seg = self._seg_at(x)
        self._pressed_seg = seg
        thumb_x = 2 + self._thumb.value * self._seg_w()
        self._drag = self.index >= 0 and thumb_x <= x <= thumb_x + self._seg_w()
        self._grab_dx = x - thumb_x
        self._vt.reset(x)
        self.update()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if not self._drag:
            return
        x = e.position().x()
        self._vt.add(x)
        pos = (x - self._grab_dx - 2) / self._seg_w()
        self._thumb.jump(max(-0.15, min(len(self.items) - 0.85, pos)))   # 1:1 tracking

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        x = e.position().x()
        seg = self._seg_at(x)
        if self._drag and abs(self._thumb.value - self.index) > 0.05:
            v = self._vt.velocity() / self._seg_w()                   # segments / s
            landing = self._thumb.value + project(v * 1000, 0.99) / 1000
            target = max(0, min(len(self.items) - 1, round(landing)))
            self._thumb.configure(0.85, 0.32).animate_to(float(target), velocity=v)
            self._drag = False
            self._pressed_seg = -1
            if target != self.index:
                self.index = target
                self.selected.emit(target)
            self.update()
            return
        self._drag = False
        self._pressed_seg = -1
        if self.rect().contains(e.position().toPoint()) and seg != self.index:
            self.set_index(seg)
            self.selected.emit(seg)
        self.update()

    # ----------------------------------------------------------------- paint
    def paintEvent(self, _e) -> None:  # noqa: N802
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.4)
        rad = 12.0 if self.has_icons else 9.0
        p.setPen(Qt.NoPen)
        p.setBrush(t.c("fill"))
        p.drawRoundedRect(QRectF(self.rect()), rad, rad)
        sw = self._seg_w()
        # separators between unselected neighbours
        for i in range(1, len(self.items)):
            if abs(i - 0.5 - self._thumb.value) > 0.9:
                fill_hairline(p, self.devicePixelRatioF(), 2 + i * sw, self.height() * 0.28,
                              self.height() * 0.44, t.c("separator"), vertical=True)
        # thumb
        if self._alpha.value > 0.01:
            p.setOpacity(p.opacity() * self._alpha.value)
            r = QRectF(2 + self._thumb.value * sw, 2, sw, self.height() - 4)
            if self._drag:
                r.adjust(-1.5, -1.5, 1.5, 1.5)
            p.setPen(Qt.NoPen)
            for dy, a in ((3, 14), (1, 20)):
                p.setBrush(QColor(0, 0, 0, a))
                p.drawRoundedRect(r.translated(0, dy * 0.5), rad - 2, rad - 2)
            p.setBrush(t.c("thumb"))
            p.drawRoundedRect(r, rad - 2, rad - 2)
            p.setOpacity(0.4 if not self.isEnabled() else 1.0)
        # contents
        fg = t.c("label_primary")
        for i, (text, icon) in enumerate(self.items):
            cell = QRectF(2 + i * sw, 2, sw, self.height() - 4)
            sel = self._alpha.value > 0.5 and abs(self._thumb.value - i) < 0.5
            p.save()
            if i == self._pressed_seg and not self._drag and i != self.index:
                p.setOpacity(p.opacity() * 0.45)
            if self.has_icons:
                if icon:
                    tint = t.accent if sel else t.label_primary
                    pm = drawable_pixmap(icon, 24, tint, True)
                    if i == self.busy:
                        p.setOpacity(p.opacity() * 0.4)
                    p.drawPixmap(int(cell.center().x() - 12), int(cell.top() + 12), pm)
                p.setPen(fg if (sel or not t.dark) else t.c("label_secondary"))
                p.setFont(theme.font(12, QFont.DemiBold if sel else QFont.Medium, 0.1))
                p.drawText(QRectF(cell.left() + 2, cell.top() + 40, cell.width() - 4, 30),
                           Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, text)
            else:
                p.setPen(fg)
                p.setFont(theme.font(13, QFont.DemiBold if sel else QFont.Normal))
                p.drawText(cell, Qt.AlignCenter, text)
            p.restore()


# =========================================================================== battery
class BatteryGlyph(QWidget):
    """iOS battery capsule: outline, nub, fill (green when charging, red when low)."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(27, 13)
        self.level, self.charging = 0, False

    def set_level(self, level: int, charging: bool) -> None:
        self.level, self.charging = level, charging
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        body = QRectF(0.5, 0.5, 23, 12)
        outline = t.c("label_secondary")
        p.setPen(QPen(outline, 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(body, 3.5, 3.5)
        p.setPen(Qt.NoPen)
        p.setBrush(outline)
        p.drawRoundedRect(QRectF(24.5, 4, 2, 5), 1, 1)
        color = QColor(t.green) if self.charging else QColor(t.danger) if self.level <= 20 else t.c("label_primary")
        p.setBrush(color)
        w = max(2.0, 19.0 * self.level / 100)
        p.drawRoundedRect(QRectF(2.5, 2.5, w, 8), 1.8, 1.8)


class BatterySlot(QWidget):
    def __init__(self, icon: str, compact: bool = False) -> None:
        super().__init__()
        self.icon = icon
        self.style = "batteryCompact" if compact else "battery"
        self.icon_px = 14 if compact else 16
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4 if compact else 6)
        self.icon_lbl = QLabel()
        self.icon_lbl.setFixedSize(self.icon_px, self.icon_px)
        self.value = label("", self.style)
        self.glyph = BatteryGlyph()
        h.addWidget(self.icon_lbl)
        h.addWidget(self.glyph)
        h.addWidget(self.value)
        self._last = None
        self._icon_dark = None
        self.refresh_icon()

    def refresh_icon(self) -> None:
        t = theme.current()
        if self._icon_dark == t.dark:
            return
        self._icon_dark = t.dark
        self._last = None
        self.icon_lbl.setPixmap(drawable_pixmap(self.icon, self.icon_px, t.label_secondary, True))
        theme.style_label(self.value, self.style)

    def update_value(self, level: Optional[int], charging: bool) -> None:
        key = (level, charging)
        if self._last == key:
            return
        self._last = key
        if level is None or level <= 0:
            self.hide()
            return
        self.show()
        self.value.setText(f"{level}%")
        self.glyph.set_level(level, charging)


class BatteryStrip(QWidget):
    """Case / left / right battery, centred; or "Not connected".
    ``compact``: left-aligned, smaller secondary text (subtitle of a list row)."""

    def __init__(self, compact: bool = False) -> None:
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12 if compact else 22)
        if not compact:
            h.addStretch(1)
        self.slots = {1: BatterySlot("melody_ui_battery_left_icon_black", compact),
                      2: BatterySlot("melody_ui_battery_right_icon_black", compact),
                      3: BatterySlot("melody_ui_battery_box_icon_black", compact)}
        for s in self.slots.values():
            h.addWidget(s)
        self.not_connected = label("", "statusGrey")
        h.addWidget(self.not_connected)
        h.addStretch(1)
        self.setFixedHeight(20 if compact else 26)

    def update_state(self, connected: bool, battery: dict, text_not_connected: str) -> None:
        for s in self.slots.values():
            s.refresh_icon()
        if not connected:
            for s in self.slots.values():
                s._last = None
                s.hide()
            self.not_connected.setText(text_not_connected)
            self.not_connected.show()
            return
        self.not_connected.hide()
        for side, slot in self.slots.items():
            b = battery.get(side)
            slot.update_value(b.level if b else None, bool(b and b.charging))


class ProductImage(QWidget):
    """Hero product image (fallback render shipped with the app)."""

    _cache: dict[str, QPixmap] = {}

    def __init__(self, image: str = "melody_ui_detail_default_img.webp", size: int = 210) -> None:
        super().__init__()
        if image not in self._cache:
            self._cache[image] = QPixmap(os.path.join(_ASSETS, "images", image))
        self.pm = self._cache[image]
        self.size = size
        self.setFixedHeight(size + 8)

    def paintEvent(self, _e) -> None:  # noqa: N802
        if self.pm.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        x = (self.width() - self.size) / 2
        p.drawPixmap(QRectF(x, 4, self.size, self.size).toRect(), self.pm)


# =========================================================================== navigation bar
class BackButton(QAbstractButton, _Pressable):
    def __init__(self) -> None:
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(44)
        self._init_press()
        self.setText("")

    def setText(self, text: str) -> None:  # noqa: N802
        f = theme.text_font("back")
        if text and QFontMetricsCompat.width(f, text) > 110:     # iOS: too long -> generic "Back"
            from .strings import S
            text = S("coui_toolbar_navigation_back") or text
        super().setText(text)
        self.setFixedWidth(28 + QFontMetricsCompat.width(f, text) + 6)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        self._press_down()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        self._press_up()
        super().mouseReleaseEvent(e)

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(1.0 - 0.65 * self._press.value)                 # iOS bar-button dim on press
        color = QColor(t.accent)
        draw_chevron(p, 14, self.height() / 2, 18, color, left=True, width=2.6)
        p.setPen(color)
        p.setFont(theme.text_font("back"))
        p.drawText(QRectF(28, 0, self.width() - 28, self.height()), Qt.AlignVCenter | Qt.AlignLeft,
                   p.fontMetrics().elidedText(self.text(), Qt.ElideRight, self.width() - 30))


class QFontMetricsCompat:
    @staticmethod
    def width(f: QFont, text: str) -> int:
        from PySide6.QtGui import QFontMetrics
        return QFontMetrics(f).horizontalAdvance(text)


class NavBar(QWidget):
    """Translucent navigation bar: back button, inline title that fades in once the large title
    scrolls away, and a blurred material + hairline that appear when content is underneath."""
    back = Signal()
    HEIGHT = 52

    def __init__(self, show_back: bool = True) -> None:
        super().__init__()
        self.setFixedHeight(self.HEIGHT)
        self._scrolled = 0.0         # 0 = at top, 1 = content under the bar
        self._title_alpha = 0.0
        self._backdrop: Optional[QPixmap] = None
        self.text = ""
        h = QHBoxLayout(self)
        h.setContentsMargins(4, 4, 8, 4)
        self.back_btn = BackButton()
        self.back_btn.clicked.connect(self.back.emit)
        h.addWidget(self.back_btn)
        h.addStretch(1)
        self.right = QHBoxLayout()
        h.addLayout(self.right)
        if not show_back:
            self.back_btn.hide()

    def set_back_text(self, text: str) -> None:
        self.back_btn.setText(text)

    def set_title(self, text: str) -> None:
        self.text = text
        self.update()

    def set_scroll(self, scrolled: float, title_alpha: float) -> None:
        if abs(scrolled - self._scrolled) > 0.01 or abs(title_alpha - self._title_alpha) > 0.01:
            self._scrolled, self._title_alpha = scrolled, title_alpha
            self.update()

    def set_backdrop(self, pm: Optional[QPixmap]) -> None:
        self._backdrop = pm
        self.update()

    def refresh_icons(self) -> None:
        self.update()
        self.back_btn.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self._scrolled > 0.01:
            p.setOpacity(self._scrolled)
            if self._backdrop is not None:
                p.drawPixmap(self.rect(), self._backdrop)
                p.fillRect(self.rect(), t.c("nav_material"))
            else:
                p.fillRect(self.rect(), t.c("page_bg"))
            dpr = self.devicePixelRatioF()
            fill_hairline(p, dpr, 0, self.height() - 1.0 / max(dpr, 1.0), self.width(), t.c("separator"))
            p.setOpacity(1.0)
        if self._title_alpha > 0.01 and self.text:
            p.setOpacity(self._title_alpha)
            p.setPen(theme.text_color("navTitle"))
            p.setFont(theme.text_font("navTitle"))
            side = (self.back_btn.width() + 12) if self.back_btn.isVisible() else 16
            w = max(40, self.width() - 2 * side)
            p.drawText(QRectF(side, 0, w, self.height()), Qt.AlignCenter,
                       p.fontMetrics().elidedText(self.text, Qt.ElideRight, w))


def blur_pixmap(src: QPixmap, radius_factor: int = 8) -> QPixmap:
    """Cheap frosted-glass blur: downscale + smooth upscale twice (backdrop material)."""
    if src.isNull():
        return src
    img = src.toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied)
    w, h = img.width(), img.height()
    small = img.scaled(max(1, w // radius_factor), max(1, h // radius_factor), Qt.IgnoreAspectRatio,
                       Qt.SmoothTransformation)
    small = small.scaled(max(1, w // (radius_factor * 2)), max(1, h // (radius_factor * 2)),
                         Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    out = QPixmap.fromImage(small.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
    out.setDevicePixelRatio(src.devicePixelRatio())
    return out


# backwards-compatible name used by pages
TopBar = NavBar
