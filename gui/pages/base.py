"""Page base class: top bar + scrolling body, like a COUI preference fragment.

Pages only rebuild when their own content signature changes (``signature()``), with painting
suspended during the rebuild - device events that don't affect a page cost nothing.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

from .. import theme
from ..widgets import Section, TopBar, label

if TYPE_CHECKING:  # pragma: no cover
    from ..main_window import MainWindow


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


class Page(QWidget):
    show_back = True

    def __init__(self, app: "MainWindow") -> None:
        super().__init__()
        self.app = app
        self._sig = object()
        self.dirty = False
        self.setAutoFillBackground(True)   # palette Window = page background
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.topbar = TopBar("", self.show_back)
        self.topbar.back.connect(self.app.pop)
        outer.addWidget(self.topbar)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.viewport().setAutoFillBackground(False)
        self.scroll.verticalScrollBar().setStyleSheet(theme.qss_scrollbar())
        holder = QWidget()
        hv = QVBoxLayout(holder)
        hv.setContentsMargins(0, 0, 0, 0)
        self.content = QWidget()
        hv.addWidget(self.content, 0, Qt.AlignHCenter)
        hv.addStretch(1)
        self.body = QVBoxLayout(self.content)
        self.body.setContentsMargins(16, 4, 16, 28)
        self.body.setSpacing(14)
        self.scroll.setWidget(holder)
        outer.addWidget(self.scroll, 1)

    @property
    def dev(self):
        return self.app.worker.device

    @property
    def st(self):
        return self.app.worker.device.state

    @property
    def model(self):
        return self.app.worker.device.model

    def run(self, coro, then=None, busy: bool = False):
        return self.app.worker.submit(coro, busy=busy, then=then)

    def resizeEvent(self, e) -> None:  # noqa: N802
        self.content.setFixedWidth(min(620, max(320, self.width() - 2)))
        super().resizeEvent(e)

    # ---------------------------------------------------------------- hooks
    def build(self) -> None:
        """Create the page content (called by rebuild)."""

    def signature(self):
        """Everything the page content depends on; the page rebuilds only when it changes."""
        return None

    def on_state(self, what: str) -> None:
        if self.signature() != self._sig:
            self.rebuild()

    def rebuild(self) -> None:
        bar = self.scroll.verticalScrollBar().value()
        self.setUpdatesEnabled(False)
        try:
            clear_layout(self.body)
            self.build()
            self._sig = self.signature()
        finally:
            self.setUpdatesEnabled(True)
        self.scroll.verticalScrollBar().setValue(bar)

    def on_theme(self) -> None:
        self.topbar.refresh_icons()
        self.scroll.verticalScrollBar().setStyleSheet(theme.qss_scrollbar())
        self.rebuild()

    def on_show(self) -> None:
        """Page became the top page."""

    # ---------------------------------------------------------------- helpers
    def section(self, title: Optional[str] = None, action=None) -> Section:
        s = Section(title, action)
        self.body.addWidget(s)
        return s

    def group_title(self, text: str) -> None:
        g = label(text, "groupTitle")
        g.setContentsMargins(16, 6, 0, 0)
        self.body.addWidget(g)

    def hint(self, text: str) -> None:
        h = label(text, "hint", wrap=True)
        h.setContentsMargins(16, 0, 16, 0)
        self.body.addWidget(h)
