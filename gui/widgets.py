"""COUI-style widgets mirroring HeyMelody's look (cards, preference rows, switch, mode buttons...)."""
from __future__ import annotations

import os
from typing import Callable, Optional

from PySide6.QtCore import (
    Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Signal,
)
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from . import theme
from .vector import drawable_pixmap

_ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")


def icon_label(name: str, size: int, color: Optional[str] = None, force: bool = True) -> QLabel:
    lbl = QLabel()
    lbl.setFixedSize(size, size)
    lbl.setPixmap(drawable_pixmap(name, size, color or theme.current().icon_tint, force))
    return lbl


def label(text: str, style: str, wrap: bool = False) -> QLabel:
    """QLabel styled from theme.TEXT_STYLES (font + palette; no stylesheet)."""
    lbl = QLabel(text)
    lbl.setObjectName(style)
    lbl.setWordWrap(wrap)
    theme.style_label(lbl, style)
    return lbl


def button(text: str, kind: str = "primary") -> QPushButton:
    """QPushButton with a tiny per-widget stylesheet (primary/secondary/danger/text/icon)."""
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    b.setStyleSheet(theme.qss_button(kind))
    return b


class Hairline(QWidget):
    """Inset divider between rows (0.33dp line, COUI)."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(1)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect().adjusted(16, 0, -16, 0), theme.current().c("divider"))


# --------------------------------------------------------------------------- switch
class ToggleSwitch(QAbstractButton):
    """COUISwitch: 44x24 track, 18px thumb with 3px inset, animated."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(44, 24)
        self._pos = 0.0
        self._anim = QPropertyAnimation(self, b"pos_", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._animate)

    def _animate(self, on: bool) -> None:
        self._anim.stop()
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def setCheckedSilently(self, on: bool) -> None:  # noqa: N802
        self.blockSignals(True)
        self.setChecked(on)
        self.blockSignals(False)
        self._anim.stop()
        self._pos = 1.0 if on else 0.0
        self.update()

    def get_pos(self) -> float:
        return self._pos

    def set_pos(self, v: float) -> None:
        self._pos = v
        self.update()

    pos_ = Property(float, get_pos, set_pos)

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        off, on = t.c("switch_off"), QColor(t.accent)
        k = self._pos
        track = QColor(int(off.red() + (on.red() - off.red()) * k), int(off.green() + (on.green() - off.green()) * k),
                       int(off.blue() + (on.blue() - off.blue()) * k), int(off.alpha() + (255 - off.alpha()) * k))
        if not self.isEnabled():
            track.setAlphaF(track.alphaF() * 0.4)
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0, 0, 44, 24), 12, 12)
        x = 3 + k * (44 - 18 - 6)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(x, 3, 18, 18))


# --------------------------------------------------------------------------- rows
class Row(QFrame):
    """Base COUI preference row: min height 48, 16px side padding, pressed highlight."""
    clicked = Signal()

    def __init__(self, title: str, summary: Optional[str] = None, clickable: bool = False,
                 title_obj: str = "rowTitle") -> None:
        super().__init__()
        self.setObjectName("row")
        self._clickable = clickable
        self._pressed = False
        self._hover = False
        self.first = self.last = False
        self.setMinimumHeight(52)
        if clickable:
            self.setCursor(Qt.PointingHandCursor)
        self.h = QHBoxLayout(self)
        self.h.setContentsMargins(16, 12, 16, 12)
        self.h.setSpacing(8)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.title = label(title, title_obj, wrap=True)
        self.summary = label(summary or "", "rowSummary", wrap=True)
        col.addWidget(self.title)
        col.addWidget(self.summary)
        self.h.addLayout(col, 1)
        # NB: only toggle visibility once parented - setVisible(True) on a parentless widget
        # creates a native top-level window (visible flicker + ~20 ms each).
        if not summary:
            self.summary.hide()

    def set_summary(self, text: Optional[str]) -> None:
        if self.summary.text() != (text or ""):
            self.summary.setText(text or "")
        self.summary.setVisible(bool(text))

    def set_position(self, first: bool, last: bool) -> None:
        self.first, self.last = first, last
        self.h.setContentsMargins(16, 14 if first else 12, 16, 14 if last else 12)

    def enterEvent(self, e) -> None:  # noqa: N802
        self._hover = self._clickable
        self.update()

    def leaveEvent(self, e) -> None:  # noqa: N802
        self._hover = self._pressed = False
        self.update()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if self._clickable and self.isEnabled() and e.button() == Qt.LeftButton:
            self._pressed = True
            self.update()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if self._pressed:
            self._pressed = False
            self.update()
            if self.rect().contains(e.position().toPoint()):
                self.on_click()

    def on_click(self) -> None:
        self.clicked.emit()

    def paintEvent(self, e) -> None:  # noqa: N802
        if not (self._pressed or self._hover) or not self.isEnabled():
            return
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        path = QPainterPath()
        rad = 20.0
        tl = tr = rad if self.first else 0
        bl = br = rad if self.last else 0
        path.moveTo(r.left() + tl, r.top())
        path.lineTo(r.right() - tr, r.top())
        path.quadTo(r.right(), r.top(), r.right(), r.top() + tr)
        path.lineTo(r.right(), r.bottom() - br)
        path.quadTo(r.right(), r.bottom(), r.right() - br, r.bottom())
        path.lineTo(r.left() + bl, r.bottom())
        path.quadTo(r.left(), r.bottom(), r.left(), r.bottom() - bl)
        path.lineTo(r.left(), r.top() + tl)
        path.quadTo(r.left(), r.top(), r.left() + tl, r.top())
        c = t.c("card_pressed")
        if not self._pressed:
            c.setAlphaF(c.alphaF() * 0.55)
        p.fillPath(path, c)


class JumpRow(Row):
    """Title/summary + optional right status text + chevron (MelodyUiCOUIJumpPreference)."""

    def __init__(self, title: str, summary: Optional[str] = None, status: Optional[str] = None,
                 blue_status: bool = False, on_click: Optional[Callable[[], None]] = None) -> None:
        super().__init__(title, summary, clickable=True)
        self.status = label(status or "", "rowStatusBlue" if blue_status else "rowStatus")
        self.status.setMaximumWidth(170)
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.chevron = icon_label("coui_btn_next_normal", 16, theme.current().label_tertiary, True)
        self.h.addWidget(self.status, 0, Qt.AlignVCenter)
        self.h.addWidget(self.chevron, 0, Qt.AlignVCenter)
        if not status:
            self.status.hide()
        if on_click:
            self.clicked.connect(on_click)

    def set_status(self, text: Optional[str]) -> None:
        if self.status.text() != (text or ""):
            self.status.setText(text or "")
        self.status.setVisible(bool(text))


class SwitchRow(Row):
    toggled = Signal(bool)

    def __init__(self, title: str, summary: Optional[str] = None, checked: bool = False,
                 on_toggled: Optional[Callable[[bool], None]] = None) -> None:
        super().__init__(title, summary, clickable=True)
        self.switch = ToggleSwitch()
        self.switch.setCheckedSilently(checked)
        self.h.addSpacing(8)
        self.h.addWidget(self.switch, 0, Qt.AlignVCenter)
        self.switch.toggled.connect(self.toggled.emit)
        if on_toggled:
            self.toggled.connect(on_toggled)

    def on_click(self) -> None:
        self.switch.toggle()

    def set_checked(self, on: bool) -> None:
        if self.switch.isChecked() != on:
            self.switch.setCheckedSilently(on)


class StaticRow(Row):
    def __init__(self, title: str, summary: Optional[str] = None) -> None:
        super().__init__(title, summary, clickable=False)


class DangerRow(Row):
    def __init__(self, title: str, on_click: Callable[[], None]) -> None:
        super().__init__(title, None, clickable=True, title_obj="rowTitleDanger")
        self.clicked.connect(on_click)


class ChoiceRow(Row):
    """Radio-style row used in lists (title/summary + blue check when selected)."""

    def __init__(self, title: str, summary: Optional[str] = None, selected: bool = False,
                 on_click: Optional[Callable[[], None]] = None, multi: bool = False) -> None:
        super().__init__(title, summary, clickable=True)
        self.multi = multi
        self.mark = QLabel()
        self.mark.setFixedSize(24, 24)
        self.h.addWidget(self.mark, 0, Qt.AlignVCenter)
        self.set_selected(selected)
        if on_click:
            self.clicked.connect(on_click)

    def set_selected(self, on: bool) -> None:
        self.selected = on
        t = theme.current()
        if self.multi:
            name = "coui_btn_check_on_normal" if on else "coui_btn_check_off_normal"
            self.mark.setPixmap(drawable_pixmap(name, 24, t.accent if on else t.label_tertiary, False))
        else:
            self.mark.setPixmap(drawable_pixmap("coui_menu_ic_checkbox_selected_new", 24, t.accent, True)
                                if on else QPixmap())


class SliderRow(QWidget):
    def __init__(self, title: Optional[str], minimum: int, maximum: int, value: int,
                 on_release: Callable[[int], None], fmt: Callable[[int], str] = str) -> None:
        super().__init__()
        from PySide6.QtWidgets import QSlider
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 6, 16, 14)
        top = QHBoxLayout()
        if title:
            top.addWidget(label(title, "rowSummary"))
        top.addStretch(1)
        self.value_lbl = label(fmt(value), "rowStatus")
        top.addWidget(self.value_lbl)
        v.addLayout(top)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setStyleSheet(theme.qss_slider())
        self.slider.setRange(minimum, maximum)
        self.slider.setValue(value)
        self.slider.setCursor(Qt.PointingHandCursor)
        self.slider.valueChanged.connect(lambda x: self.value_lbl.setText(fmt(x)))
        self.slider.sliderReleased.connect(lambda: on_release(self.slider.value()))
        v.addWidget(self.slider)

    def set_value(self, value: int) -> None:
        if not self.slider.isSliderDown():
            self.slider.blockSignals(True)
            self.slider.setValue(value)
            self.slider.blockSignals(False)
            self.value_lbl.setText(str(value))


# --------------------------------------------------------------------------- cards
class RoundedPanel(QFrame):
    """Self-painted rounded background (no stylesheet). ``bg`` is a Theme colour token."""

    def __init__(self, bg: str = "card_bg", radius: float = 20.0, top_only: bool = False) -> None:
        super().__init__()
        self.bg, self.radius, self.top_only = bg, radius, top_only

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(theme.current().c(self.bg))
        r = QRectF(self.rect())
        if self.top_only:
            r.adjust(0, 0, 0, self.radius)
        p.drawRoundedRect(r, self.radius, self.radius)


class Card(RoundedPanel):
    """COUI preference card: 20px radius, rows separated by inset hairline dividers."""

    def __init__(self, bg: str = "card_bg", radius: float = 20.0) -> None:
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
    """Category header (12px, secondary colour) + card; optional header action button."""

    def __init__(self, title: Optional[str] = None, action: Optional[tuple[str, Callable[[], None]]] = None) -> None:
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        if title or action:
            h = QHBoxLayout()
            h.setContentsMargins(16, 8, 8, 0)
            if title:
                h.addWidget(label(title, "categoryTitle"))
            h.addStretch(1)
            if action:
                b = button(action[0], "text")
                b.clicked.connect(action[1])
                h.addWidget(b)
                self.action_button = b
            v.addLayout(h)
        self.card = Card()
        v.addWidget(self.card)

    def add(self, w: QWidget, divider: bool = True) -> QWidget:
        return self.card.add(w, divider)


# --------------------------------------------------------------------------- noise mode button
class ModeButton(QWidget):
    """NormalModeButton: 56px circle + 24px icon, 12px label 6px below (devicecontrol/c.java)."""
    clicked = Signal()

    def __init__(self, text: str, icon: str) -> None:
        super().__init__()
        self.text, self.icon = text, icon
        self.selected = False
        self.loading = False
        self._spin = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(70 + 30)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._press = False

    def _tick(self) -> None:
        self._spin = (self._spin + 30) % 360
        self.update()

    def set_selected(self, on: bool) -> None:
        if on:
            self.set_loading(False)
        if self.selected == on:
            return
        self.selected = on
        self.update()

    def set_loading(self, on: bool) -> None:
        if self.loading == on:
            return
        self.loading = on
        self._timer.start(60) if on else self._timer.stop()
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(80, 100)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        self._press = True
        self.update()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if self._press and self.rect().contains(e.position().toPoint()) and self.isEnabled():
            self.clicked.emit()
        self._press = False
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.3)
        cx = self.width() / 2
        circle = QRectF(cx - 28, 4, 56, 56)
        bg = QColor(t.mode_selected) if self.selected else t.c("mode_unselected")
        if self._press and not self.selected:
            bg = bg.darker(115) if not t.dark else bg.lighter(160)
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawEllipse(circle)
        if self.loading and not self.selected:
            pen = p.pen()
            from PySide6.QtGui import QPen
            pen = QPen(QColor(t.accent), 2.2)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawArc(QRectF(cx - 9, 23, 18, 18), -self._spin * 16, 270 * 16)
        else:
            tint = t.mode_icon_selected if self.selected else t.mode_icon_unselected
            pm = drawable_pixmap(self.icon, 24, tint, True)
            p.drawPixmap(int(cx - 12), 20, pm)
        p.setPen(t.c("label_primary") if self.selected else t.c("label_secondary"))
        p.setFont(theme.font(12, QFont.Medium if self.selected else QFont.Normal))
        p.drawText(QRectF(2, 66, self.width() - 4, 32), Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, self.text)


# --------------------------------------------------------------------------- battery
class BatterySlot(QWidget):
    def __init__(self, icon: str) -> None:
        super().__init__()
        self.icon = icon
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 10, 0)
        h.setSpacing(2)
        self.icon_lbl = QLabel()
        self.icon_lbl.setFixedSize(14, 14)
        self.value = label("", "battery")
        self.extra = QLabel()
        self.extra.setFixedSize(12, 14)
        h.addWidget(self.icon_lbl)
        h.addWidget(self.value)
        h.addWidget(self.extra)
        self.refresh_icon()

    def refresh_icon(self) -> None:
        t = theme.current()
        if getattr(self, "_icon_dark", None) == t.dark:
            return
        self._icon_dark = t.dark
        self._last = None
        self.icon_lbl.setPixmap(drawable_pixmap(self.icon, 14, t.icon_tint, True))

    def update_value(self, level: Optional[int], charging: bool) -> None:
        # MelodyBatteryViews: hidden when level <= 0; number only; bolt or low-battery mini bar
        key = (level, charging)
        if getattr(self, "_last", None) == key:
            return
        self._last = key
        if level is None or level <= 0:
            self.hide()
            return
        self.show()
        self.value.setText(str(level))
        t = theme.current()
        if charging:
            self.extra.setPixmap(drawable_pixmap("melody_ui_battery_charging_icon", 14, None, False))
            self.extra.show()
        elif level <= 20:
            pm = QPixmap(12 * 2, 14 * 2)
            pm.setDevicePixelRatio(2)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QColor(t.low_battery))
            p.drawRoundedRect(QRectF(3, 1.5, 6, 11.5), 1.5, 1.5)
            fill = max(1.5, 11.5 * level / 100)
            p.fillRect(QRectF(4, 13 - fill, 4, fill - 0.5), QColor(t.low_battery))
            p.end()
            self.extra.setPixmap(pm)
            self.extra.show()
        else:
            self.extra.hide()


class BatteryStrip(QWidget):
    """MelodyStatusInfoViews (detailMain): Case -> Left -> Right, or 'Not connected'."""

    def __init__(self) -> None:
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        self.slots = {3: BatterySlot("melody_ui_battery_box_icon_black"),
                      1: BatterySlot("melody_ui_battery_left_icon_black"),
                      2: BatterySlot("melody_ui_battery_right_icon_black")}
        for s in self.slots.values():
            h.addWidget(s)
        self.dot = QLabel()
        self.dot.setFixedSize(8, 8)
        self.not_connected = label("", "statusGrey")
        h.addWidget(self.dot)
        h.addWidget(self.not_connected)
        h.addStretch(1)
        self.setFixedHeight(23)

    def update_state(self, connected: bool, battery: dict, text_not_connected: str) -> None:
        t = theme.current()
        for s in self.slots.values():
            s.refresh_icon()
        if not connected:
            for s in self.slots.values():
                s._last = None
            for s in self.slots.values():
                s.hide()
            pm = QPixmap(16, 16)
            pm.setDevicePixelRatio(2)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(t.c("label_tertiary"))
            p.drawEllipse(QRectF(1, 1, 6, 6))
            p.end()
            self.dot.setPixmap(pm)
            self.dot.show()
            self.not_connected.setText(text_not_connected)
            self.not_connected.show()
            return
        self.dot.hide()
        self.not_connected.hide()
        for side, slot in self.slots.items():
            b = battery.get(side)
            slot.update_value(b.level if b else None, bool(b and b.charging))


class ProductImage(QWidget):
    """MelodyDetailModelView: 339px square box with a 225px product image; the list overlaps
    its bottom 57px - we simply don't reserve that area."""

    def __init__(self, image: str = "melody_ui_detail_default_img.webp") -> None:
        super().__init__()
        self.pm = QPixmap(os.path.join(_ASSETS, "images", image))
        self.setFixedHeight(339 - 57)

    def set_image(self, image: str) -> None:
        pm = QPixmap(os.path.join(_ASSETS, "images", image))
        if not pm.isNull():
            self.pm = pm
            self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        if self.pm.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        size = 225
        x = (self.width() - size) / 2
        y = (339 - size) / 2
        p.drawPixmap(QRectF(x, y, size, size).toRect(), self.pm)


# --------------------------------------------------------------------------- top bar
class TopBar(QWidget):
    back = Signal()

    def __init__(self, title: str = "", show_back: bool = True) -> None:
        super().__init__()
        self.setFixedHeight(56)
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 8, 8, 0)
        h.setSpacing(4)
        self.back_btn = button("", "icon")
        self.back_btn.setFixedSize(40, 40)
        self.back_btn.clicked.connect(self.back.emit)
        h.addWidget(self.back_btn)
        if not show_back:
            self.back_btn.hide()
        self.title = label(title, "pageTitle")
        h.addWidget(self.title, 1)
        self.right = QHBoxLayout()
        self.right.setSpacing(2)
        h.addLayout(self.right)
        self.refresh_icons()

    def add_action(self, icon: str, cb: Callable[[], None], tip: str = "") -> QPushButton:
        b = button("", "icon")
        b.setFixedSize(40, 40)
        if tip:
            b.setToolTip(tip)
        b.setProperty("icon_name", icon)
        b.clicked.connect(cb)
        self.right.addWidget(b)
        self.refresh_icons()
        return b

    def refresh_icons(self) -> None:
        t = theme.current()
        from PySide6.QtGui import QIcon
        theme.style_label(self.title, self.title.objectName() or "pageTitle")
        self.back_btn.setStyleSheet(theme.qss_button("icon"))
        self.back_btn.setIcon(QIcon(drawable_pixmap("coui_back_arrow_normal", 24, t.icon_tint, True)))
        self.back_btn.setIconSize(QSize(24, 24))
        for i in range(self.right.count()):
            w = self.right.itemAt(i).widget()
            if w is not None and w.property("icon_name"):
                w.setIcon(QIcon(drawable_pixmap(w.property("icon_name"), 24, t.icon_tint, True)))
                w.setIconSize(QSize(24, 24))
