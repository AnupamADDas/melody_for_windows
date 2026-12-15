"""In-window overlays: COUI bottom sheet (MelodyListPanelFragment / assignment dialog), alert
dialog and toast.

Performance: while an overlay is up, it paints a *snapshot* of the window plus the scrim as an
opaque layer, so the live pages underneath never repaint during the slide/fade animations.
"""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import theme
from .strings import S
from .widgets import Card, ChoiceRow, RoundedPanel, button, label


class OverlayHost(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.hide()
        self._alpha = 0.0
        self._bg: Optional[QPixmap] = None
        self._panel: Optional[QFrame] = None
        self._is_sheet = False
        self._on_close: Optional[Callable[[], None]] = None
        self._fade = QVariantAnimation(self)
        self._fade.setDuration(200)
        self._fade.valueChanged.connect(self._set_alpha)
        self._fade.finished.connect(self._fade_done)
        self._slide: Optional[QPropertyAnimation] = None
        parent.installEventFilter(self)

    # ------------------------------------------------------------- plumbing
    @property
    def active(self) -> bool:
        return self._panel is not None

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
        return False

    def _set_alpha(self, v) -> None:
        self._alpha = float(v)
        self.update()

    def _fade_done(self) -> None:
        if self._panel is None and self._alpha <= 0.01:
            self.hide()
            self._bg = None

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        if self._bg is not None:
            p.drawPixmap(0, 0, self._bg)
        c = theme.current().c("scrim")
        c.setAlphaF(c.alphaF() * self._alpha)
        p.fillRect(self.rect(), c)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if self._panel and not self._panel.geometry().contains(e.position().toPoint()):
            self.close_overlay()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() == Qt.Key_Escape:
            self.close_overlay()

    def _target_rect(self) -> QRect:
        assert self._panel is not None
        w = min(self.width() - (0 if self._is_sheet else 48), 560)
        self._panel.setFixedWidth(w)
        h = min(self._panel.sizeHint().height(), int(self.height() * (0.85 if self._is_sheet else 0.8)))
        x = (self.width() - w) // 2
        y = self.height() - h if self._is_sheet else (self.height() - h) // 2
        return QRect(x, y, w, h)

    def _open(self, panel: QFrame, sheet: bool) -> None:
        if self._panel is not None:
            self._panel.deleteLater()
        elif not self.isVisible():
            self.setGeometry(self.parentWidget().rect())
            self._snapshot()
        self._panel, self._is_sheet, self._on_close = panel, sheet, None
        panel.setParent(self)
        self.show()
        self.raise_()
        self.setFocus()
        target = self._target_rect()
        panel.setGeometry(target)
        panel.show()
        self._fade.stop()
        self._fade.setStartValue(self._alpha)
        self._fade.setEndValue(1.0)
        self._fade.start()
        anim = QPropertyAnimation(panel, b"pos", self)
        anim.setDuration(240)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.setStartValue(QPoint(target.x(), self.height()) if sheet else QPoint(target.x(), target.y() + 20))
        anim.setEndValue(target.topLeft())
        anim.start()
        self._slide = anim

    def close_overlay(self) -> None:
        panel = self._panel
        if panel is None:
            return
        self._panel = None
        cb, self._on_close = self._on_close, None
        self._fade.stop()
        self._fade.setStartValue(self._alpha)
        self._fade.setEndValue(0.0)
        self._fade.start()
        anim = QPropertyAnimation(panel, b"pos", self)
        anim.setDuration(170)
        anim.setEasingCurve(QEasingCurve.InCubic)
        anim.setStartValue(panel.pos())
        anim.setEndValue(QPoint(panel.x(), self.height()) if self._is_sheet else panel.pos())
        anim.finished.connect(panel.deleteLater)
        anim.start()
        self._slide = anim
        if cb:
            cb()

    def on_close(self, cb: Callable[[], None]) -> None:
        """Run ``cb`` when the current overlay is dismissed without choosing an action."""
        self._on_close = cb

    # ------------------------------------------------------------- builders
    @staticmethod
    def _buttons(buttons, danger: bool = False) -> tuple[QHBoxLayout, list[QPushButton]]:
        h = QHBoxLayout()
        h.setSpacing(12)
        out = []
        for text, kind, cb in buttons:
            b = button(text, "danger" if danger and kind == "primary" else kind)
            b.clicked.connect(cb)
            h.addWidget(b, 1)
            out.append(b)
        return h, out

    def _sheet_panel(self, title: str, body: QWidget, message: Optional[str]) -> tuple[QFrame, QVBoxLayout, QWidget]:
        panel = RoundedPanel("sheet_bg", 24, top_only=True)
        v = QVBoxLayout(panel)
        v.setContentsMargins(16, 10, 16, 20)
        v.setSpacing(10)
        grab = RoundedPanel("label_tertiary", 2)
        grab.setFixedSize(32, 4)
        v.addWidget(grab, 0, Qt.AlignHCenter)
        t = label(title, "sheetTitle", wrap=True)
        t.setAlignment(Qt.AlignHCenter)
        v.addWidget(t)
        msg = label(message or "", "hint", wrap=True)
        msg.setAlignment(Qt.AlignHCenter)
        v.addWidget(msg)
        if not message:
            msg.hide()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setAutoFillBackground(False)
        scroll.viewport().setAutoFillBackground(False)
        scroll.verticalScrollBar().setStyleSheet(theme.qss_scrollbar())
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        scroll.setMinimumHeight(min(body.sizeHint().height() + 4, 420))
        v.addWidget(scroll, 1)
        return panel, v, msg

    @staticmethod
    def _list_card() -> Card:
        return Card(bg="page_bg")

    def choice(self, title: str, options: list[tuple[str, Optional[str], object]], selected,
               on_pick: Callable[[object], None], message: Optional[str] = None) -> None:
        """Single-choice bottom sheet (COUI assignment dialog). options: (text, summary, value)."""
        card = self._list_card()
        for text, summary, value in options:
            def pick(v=value) -> None:
                self._on_close = None
                self.close_overlay()
                if v != selected:
                    QTimer.singleShot(0, lambda: on_pick(v))
            card.add(ChoiceRow(text, summary, value == selected, pick))
        panel, _v, _m = self._sheet_panel(title, card, message)
        self._open(panel, sheet=True)

    def multi_choice(self, title: str, options: list[tuple[str, Optional[str], object]], selected: set,
                     on_done: Callable[[set], None], hint: Optional[Callable[[int], str]] = None,
                     min_count: int = 1) -> None:
        card = self._list_card()
        chosen = set(selected)
        panel, v, msg = self._sheet_panel(title, card, hint(len(chosen)) if hint else None)

        def ok() -> None:
            self.close_overlay()
            QTimer.singleShot(0, lambda: on_done(set(chosen)))

        row_layout, (cancel_btn, ok_btn) = self._buttons(
            [(S("melody_common_cancel"), "secondary", self.close_overlay),
             (S("melody_ui_save"), "primary", ok)])

        def sync() -> None:
            ok_btn.setEnabled(len(chosen) >= min_count)
            if hint:
                msg.setText(hint(len(chosen)))

        for text, summary, value in options:
            row = ChoiceRow(text, summary, value in chosen, multi=True)

            def toggle(r=row, val=value) -> None:
                chosen.symmetric_difference_update({val})
                r.set_selected(val in chosen)
                sync()
            row.clicked.connect(toggle)
            card.add(row)
        v.addLayout(row_layout)
        sync()
        self._open(panel, sheet=True)

    def confirm(self, title: str, message: str, ok_text: str, on_ok: Callable[[], None],
                danger: bool = False) -> None:
        panel = RoundedPanel("sheet_bg", 24)
        v = QVBoxLayout(panel)
        v.setContentsMargins(24, 24, 24, 20)
        v.setSpacing(12)
        t = label(title, "sheetTitle", wrap=True)
        t.setAlignment(Qt.AlignHCenter)
        v.addWidget(t)
        if message:
            m = label(message, "hint", wrap=True)
            m.setAlignment(Qt.AlignHCenter)
            v.addWidget(m)
        v.addSpacing(6)

        def ok() -> None:
            self._on_close = None
            self.close_overlay()
            QTimer.singleShot(0, on_ok)
        layout, _ = self._buttons([(S("melody_common_cancel"), "secondary", self.close_overlay),
                                   (ok_text, "primary", ok)], danger)
        v.addLayout(layout)
        self._open(panel, sheet=False)


class Toast(QWidget):
    """Android-style toast pill near the bottom of the window."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.lbl = label("", "toast", wrap=True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 10, 18, 10)
        lay.addWidget(self.lbl)
        self.hide()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)

    def show_text(self, text: str, ms: int = 2200) -> None:
        if not text:
            return
        self.lbl.setText(text)
        p = self.parentWidget()
        self.setMaximumWidth(max(200, p.width() - 64))
        self.adjustSize()
        self.move((p.width() - self.width()) // 2, p.height() - self.height() - 48)
        self.raise_()
        self.show()
        self.timer.start(ms)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(40, 40, 40, 235))
        p.drawRoundedRect(self.rect(), min(20, self.height() / 2), min(20, self.height() / 2))
