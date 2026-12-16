"""Apple-style overlays: card sheets, alerts and a HUD toast.

* Sheet: the page behind scales back (94%) with rounded corners and dims; the sheet rises on a
  critically-damped spring. Drag the grabber/title down to dismiss - tracked 1:1, rubber-banded
  upward, and on release the flick is *projected* (momentum) to decide dismiss vs. snap back,
  with the release velocity handed to the spring. Every animation can be grabbed mid-flight.
* Alert: materialises with Apple's 1.15 -> 1.0 scale + fade.
* Everything is drawn over a snapshot of the window, so live pages never repaint during motion.
"""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from . import theme
from .motion import Spring, VelocityTracker, project, reduced_motion, rubberband
from .strings import S
from .widgets import Card, ChoiceRow, RoundedPanel, button, label


class _Grabber(QWidget):
    """Drag handle area of a sheet (grabber + title)."""

    def __init__(self, host: "OverlayHost", title: str) -> None:
        super().__init__()
        self.host = host
        self.setCursor(Qt.OpenHandCursor)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 6, 16, 4)
        v.setSpacing(10)
        bar = RoundedPanel("label_tertiary", 2.5)
        bar.setFixedSize(36, 5)
        v.addWidget(bar, 0, Qt.AlignHCenter)
        t = label(title, "sheetTitle", wrap=True)
        t.setAlignment(Qt.AlignHCenter)
        v.addWidget(t)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        self.setCursor(Qt.ClosedHandCursor)
        self.host._drag_start(e.globalPosition().y())

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        self.host._drag_move(e.globalPosition().y())

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        self.setCursor(Qt.OpenHandCursor)
        self.host._drag_end()


class OverlayHost(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.hide()
        self._bg: Optional[QPixmap] = None
        self._panel: Optional[QFrame] = None
        self._panel_pm: Optional[QPixmap] = None     # alert intro/outro is drawn from a snapshot
        self._kind = "sheet"
        self._on_close: Optional[Callable[[], None]] = None
        self._closing = False
        # sheet: offset in px below its resting position; alert: 0 hidden .. 1 shown
        self._pos = Spring(0.0, 1.0, 0.38, self)
        self._pos.valueChanged.connect(self._apply)
        self._vt = VelocityTracker()
        self._drag_y0: Optional[float] = None
        self._drag_off0 = 0.0
        parent.installEventFilter(self)

    # ------------------------------------------------------------- plumbing
    @property
    def active(self) -> bool:
        return self._panel is not None and not self._closing

    def _snapshot(self) -> None:
        was = self.isVisible()
        if was:
            self.hide()
        self._bg = self.parentWidget().grab()
        if was:
            self.show()

    def eventFilter(self, obj, e) -> bool:  # noqa: N802
        if obj is self.parentWidget() and e.type() == e.Type.Resize and self.isVisible():
            self.setGeometry(obj.rect())
            self._snapshot()
            if self._panel is not None:
                self._panel.setGeometry(self._target_rect())
                self._apply(self._pos.value)
        return False

    def _sheet_h(self) -> int:
        return self._panel.height() if self._panel is not None else self.height()

    def _progress(self) -> float:
        """0 = dismissed, 1 = fully presented."""
        if self._kind == "alert":
            return max(0.0, min(1.0, self._pos.value))
        return max(0.0, min(1.0, 1.0 - self._pos.value / max(1, self._sheet_h())))

    def _target_rect(self) -> QRect:
        assert self._panel is not None
        if self._kind == "alert":
            w = 290
            h = self._panel.sizeHint().height()
            return QRect((self.width() - w) // 2, (self.height() - h) // 2, w, h)
        w = min(self.width(), 600)
        self._panel.setFixedWidth(w)
        h = min(self._panel.sizeHint().height(), int(self.height() * 0.86))
        return QRect((self.width() - w) // 2, self.height() - h, w, h)

    def _apply(self, _v=None) -> None:
        if self._panel is not None and self._kind == "sheet":
            r = self._target_rect()
            self._panel.move(r.x(), int(r.y() + self._pos.value))
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        k = self._progress()
        p.fillRect(self.rect(), QColor("#000000"))
        if self._bg is not None:
            if self._kind == "sheet" and not reduced_motion():
                # card stack: the presenting page recedes
                s = 1.0 - 0.06 * k
                w, h = self.width() * s, self.height() * s
                r = QRectF((self.width() - w) / 2, 10 * k, w, h)
                path = QPainterPath()
                path.addRoundedRect(r, 12 * k, 12 * k)
                p.save()
                p.setClipPath(path)
                p.drawPixmap(r.toRect(), self._bg)
                p.restore()
            else:
                p.drawPixmap(0, 0, self._bg)
        scrim = t.c("scrim")
        scrim.setAlphaF(scrim.alphaF() * k)
        p.fillRect(self.rect(), scrim)
        if self._kind == "alert" and self._panel_pm is not None:
            r = QRectF(self._target_rect())
            s = 1.0 if reduced_motion() else 1.15 - 0.15 * k
            p.setOpacity(k)
            p.translate(r.center())
            p.scale(s, s)
            p.translate(-r.center())
            p.drawPixmap(r.toRect(), self._panel_pm)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if self._panel and not self._panel.geometry().contains(e.position().toPoint()):
            self.close_overlay()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() == Qt.Key_Escape:
            self.close_overlay()

    # ------------------------------------------------------------- open / close
    def _open(self, panel: QFrame, kind: str) -> None:
        if self._panel is not None:
            self._panel.deleteLater()
        if not self.isVisible():
            self.setGeometry(self.parentWidget().rect())
            self._snapshot()
        self._panel, self._kind, self._on_close, self._closing = panel, kind, None, False
        panel.setParent(self)
        self.show()
        self.raise_()
        self.setFocus()
        target = self._target_rect()
        panel.setGeometry(target)
        if kind == "alert":
            panel.show()
            self._panel_pm = panel.grab()
            panel.hide()
            self._pos.configure(1.0, 0.3).jump(0.0)
            self._pos.animate_to(1.0, done=lambda: self._alert_shown(panel))
        else:
            for sa in panel.findChildren(QScrollArea):        # size the list now that rows exist
                sa.setMinimumHeight(min(sa.widget().sizeHint().height() + 4, int(self.height() * 0.6)))
            target = self._target_rect()
            panel.setGeometry(target)
            panel.show()
            self._pos.configure(1.0, 0.38).jump(float(target.height()))
            self._pos.animate_to(0.0)

    def _alert_shown(self, panel: QFrame) -> None:
        if self._panel is panel and not self._closing:
            self._panel_pm = None
            panel.show()
            self.update()

    def close_overlay(self, velocity: float = 0.0) -> None:
        panel = self._panel
        if panel is None or self._closing:
            return
        self._closing = True
        cb, self._on_close = self._on_close, None

        def done() -> None:
            if self._panel is panel:
                panel.deleteLater()
                self._panel = None
                self._panel_pm = None
                self._bg = None
                self.hide()
        if self._kind == "alert":
            self._panel_pm = panel.grab()
            panel.hide()
            self._pos.configure(1.0, 0.25).animate_to(0.0, done=done)
        else:
            self._pos.configure(1.0, 0.32).animate_to(float(self._sheet_h()), velocity=velocity or None, done=done)
        if cb:
            cb()

    def on_close(self, cb: Callable[[], None]) -> None:
        """Run ``cb`` when the overlay is dismissed without choosing an action."""
        self._on_close = cb

    # ------------------------------------------------------------- sheet drag (interruptible)
    def _drag_start(self, y: float) -> None:
        if self._closing:
            return
        self._pos.stop()                                   # grab it mid-flight
        self._drag_y0 = y
        self._drag_off0 = self._pos.value
        self._vt.reset(y)

    def _drag_move(self, y: float) -> None:
        if self._drag_y0 is None:
            return
        self._vt.add(y)
        off = self._drag_off0 + (y - self._drag_y0)
        if off < 0:
            off = -rubberband(-off, self.height())            # resist pulling past the top
        self._pos.jump(off)

    def _drag_end(self) -> None:
        if self._drag_y0 is None:
            return
        self._drag_y0 = None
        v = self._vt.velocity()
        landing = self._pos.value + project(v)
        if landing > self._sheet_h() * 0.5:
            self.close_overlay(velocity=v)
        else:
            self._pos.configure(0.85, 0.36).animate_to(0.0, velocity=v)

    # ------------------------------------------------------------- builders
    def _sheet_panel(self, title: str, body: QWidget, footer: Optional[str]) -> tuple[QFrame, QVBoxLayout, QWidget]:
        panel = RoundedPanel("sheet_bg", 14, top_only=True)
        v = QVBoxLayout(panel)
        v.setContentsMargins(0, 0, 0, 18)
        v.setSpacing(8)
        v.addWidget(_Grabber(self, title))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setAutoFillBackground(False)
        scroll.viewport().setAutoFillBackground(False)
        scroll.verticalScrollBar().setStyleSheet(theme.qss_scrollbar())
        inner = QWidget()
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(16, 4, 16, 0)
        iv.setSpacing(7)
        iv.addWidget(body)
        msg = label(footer or "", "footer", wrap=True)
        msg.setContentsMargins(16, 0, 16, 0)
        iv.addWidget(msg)
        if not footer:
            msg.hide()
        scroll.setWidget(inner)
        scroll.setMinimumHeight(min(inner.sizeHint().height() + 4, 460))
        v.addWidget(scroll, 1)
        return panel, v, msg

    @staticmethod
    def _list_card() -> Card:
        return Card(bg="sheet_cell")

    def choice(self, title: str, options: list[tuple[str, Optional[str], object]], selected,
               on_pick: Callable[[object], None], message: Optional[str] = None) -> None:
        """Single-choice sheet with checkmarks. options: (text, subtitle, value)."""
        card = self._list_card()
        rows: list[ChoiceRow] = []
        for text, summary, value in options:
            def pick(v=value) -> None:
                for r in rows:
                    r.set_selected(r.value == v)              # immediate feedback, then dismiss
                self._on_close = None
                QTimer.singleShot(120, self.close_overlay)
                if v != selected:
                    QTimer.singleShot(0, lambda: on_pick(v))
            row = ChoiceRow(text, summary, value == selected, pick)
            row.value = value
            rows.append(row)
            card.add(row)
        panel, _v, _m = self._sheet_panel(title, card, message)
        self._open(panel, "sheet")

    def multi_choice(self, title: str, options: list[tuple[str, Optional[str], object]], selected: set,
                     on_done: Callable[[set], None], hint: Optional[Callable[[int], str]] = None,
                     min_count: int = 1) -> None:
        card = self._list_card()
        chosen = set(selected)
        panel, v, msg = self._sheet_panel(title, card, hint(len(chosen)) if hint else None)

        def ok() -> None:
            self.close_overlay()
            QTimer.singleShot(0, lambda: on_done(set(chosen)))

        save = button(S("melody_ui_save"))
        save.clicked.connect(ok)

        def sync() -> None:
            save.setEnabled(len(chosen) >= min_count)
            if hint:
                msg.setText(hint(len(chosen)))
                msg.setVisible(True)

        for text, summary, value in options:
            row = ChoiceRow(text, summary, value in chosen, multi=True)

            def toggle(r=row, val=value) -> None:
                chosen.symmetric_difference_update({val})
                r.set_selected(val in chosen)
                sync()
            row.clicked.connect(toggle)
            card.add(row)
        wrap = QWidget()
        wl = QHBoxLayout(wrap)
        wl.setContentsMargins(16, 6, 16, 0)
        wl.addWidget(save)
        v.addWidget(wrap)
        sync()
        self._open(panel, "sheet")

    def confirm(self, title: str, message: str, ok_text: str, on_ok: Callable[[], None],
                danger: bool = False) -> None:
        """UIAlertController-style alert: centred card, side-by-side text buttons."""
        panel = RoundedPanel("sheet_cell" if theme.current().dark else "card_bg", 14)
        v = QVBoxLayout(panel)
        v.setContentsMargins(0, 20, 0, 0)
        v.setSpacing(4)
        t = label(title, "alertTitle", wrap=True)
        t.setAlignment(Qt.AlignHCenter)
        t.setContentsMargins(16, 0, 16, 0)
        v.addWidget(t)
        if message:
            m = label(message, "alertMessage", wrap=True)
            m.setAlignment(Qt.AlignHCenter)
            m.setContentsMargins(16, 0, 16, 0)
            v.addWidget(m)
        v.addSpacing(16)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {theme.css(theme.current().separator)};")
        v.addWidget(line)
        row = QHBoxLayout()
        row.setSpacing(0)

        def ok() -> None:
            self._on_close = None
            self.close_overlay()
            QTimer.singleShot(0, on_ok)
        cancel = button(S("melody_common_cancel"), "plain")
        okb = button(ok_text, "plain_destructive" if danger else "plain")
        cancel.clicked.connect(self.close_overlay)
        okb.clicked.connect(ok)
        for b in (cancel, okb):
            b.setMinimumHeight(46)
        row.addWidget(cancel, 1)
        sep = QFrame()
        sep.setFixedWidth(1)
        sep.setStyleSheet(f"background: {theme.css(theme.current().separator)};")
        row.addWidget(sep)
        row.addWidget(okb, 1)
        v.addLayout(row)
        self._open(panel, "alert")


class Toast(QWidget):
    """HUD capsule that drops in from the top (spring) and fades away."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.lbl = label("", "toast", wrap=True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 12, 20, 12)
        lay.addWidget(self.lbl)
        self.hide()
        self._k = Spring(0.0, 0.85, 0.4, self)
        self._k.valueChanged.connect(self._place)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(lambda: self._k.configure(1.0, 0.3).animate_to(0.0, done=self.hide))

    def show_text(self, text: str, ms: int = 2400) -> None:
        if not text:
            return
        theme.style_label(self.lbl, "toast")
        self.lbl.setText(text)
        p = self.parentWidget()
        self.setMaximumWidth(max(220, p.width() - 64))
        self.adjustSize()
        self.raise_()
        self.show()
        self._k.configure(0.85, 0.4).animate_to(1.0)
        self.timer.start(ms)

    def _place(self, _v=None) -> None:
        p = self.parentWidget()
        k = self._k.value
        self.move((p.width() - self.width()) // 2, int(-self.height() + (self.height() + 58) * k))
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(max(0.0, min(1.0, self._k.value)))
        for i, a in ((6, 10), (3, 16)):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, a))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(2, i * 0.5, -2, -2 + i * 0.5),
                              self.height() / 2, self.height() / 2)
        p.setBrush(t.c("sheet_cell" if t.dark else "card_bg"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -3), self.height() / 2 - 2, self.height() / 2 - 2)
