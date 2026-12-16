"""Page base class: iOS-style large title + translucent navigation bar over a scrolling,
inset-grouped body.

Content scrolls *under* the nav bar; once it does, the bar shows a frosted backdrop (blurred
snapshot of what is underneath) and a hairline, and the inline title fades in as the large
title scrolls away. Pages rebuild only when their content signature changes.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

from .. import theme
from ..widgets import NavBar, Section, blur_pixmap, label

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
    large_title = True

    def __init__(self, app: "MainWindow") -> None:
        super().__init__()
        self.app = app
        self._sig = object()
        self.dirty = False
        self.title_text = ""
        self.setAutoFillBackground(True)   # palette Window = grouped background

        self.scroll = QScrollArea(self)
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
        outer = QVBoxLayout(self.content)
        outer.setContentsMargins(16, NavBar.HEIGHT, 16, 0)
        outer.setSpacing(0)
        self.large = label("", "largeTitle")
        self.large.setContentsMargins(4, 0, 0, 10)
        outer.addWidget(self.large)
        if not self.large_title:
            self.large.hide()
        body_holder = QWidget()
        self.body = QVBoxLayout(body_holder)
        self.body.setContentsMargins(0, 6, 0, 36)
        self.body.setSpacing(22)
        outer.addWidget(body_holder)
        self.footer_area = QVBoxLayout()           # pinned bottom actions (outside the scroll)
        self.scroll.setWidget(holder)

        self.topbar = NavBar(self.show_back)
        self.topbar.setParent(self)
        self.topbar.back.connect(self.app.pop)
        self.scroll.verticalScrollBar().valueChanged.connect(self._on_scroll)
        self._blur_timer = QTimer(self)
        self._blur_timer.setSingleShot(True)
        self._blur_timer.setInterval(30)
        self._blur_timer.timeout.connect(self._update_backdrop)
        self.bottom: Optional[QWidget] = None

    # ---------------------------------------------------------------- layout
    def set_title(self, text: str) -> None:
        self.title_text = text
        self.large.setText(text)
        self.topbar.set_title(text)

    def set_bottom(self, w: Optional[QWidget]) -> None:
        """Pinned bottom bar (e.g. the Connect button)."""
        if self.bottom is not None:
            self.bottom.setParent(None)
        self.bottom = w
        if w is not None:
            w.setParent(self)
            w.show()
        self._layout_children()

    def resizeEvent(self, e) -> None:  # noqa: N802
        self.content.setFixedWidth(min(640, max(320, self.width() - 2)))
        self._layout_children()
        super().resizeEvent(e)

    def _layout_children(self) -> None:
        bh = self.bottom.sizeHint().height() if self.bottom is not None and not self.bottom.isHidden() else 0
        self.scroll.setGeometry(0, 0, self.width(), self.height() - bh)
        self.topbar.setGeometry(0, 0, self.width(), NavBar.HEIGHT)
        self.topbar.raise_()
        if self.bottom is not None:
            self.bottom.setGeometry(0, self.height() - bh, self.width(), bh)

    def _on_scroll(self, y: int) -> None:
        scrolled = max(0.0, min(1.0, y / 8.0))
        if self.large_title and not self.large.isHidden():
            fade_start = self.large.sizeHint().height() - 18     # large title passes under the bar
            title_alpha = max(0.0, min(1.0, (y - fade_start) / 14.0))
        else:
            title_alpha = 1.0
        self.topbar.set_scroll(scrolled, title_alpha)
        if scrolled > 0:
            self._blur_timer.start()

    def _update_backdrop(self) -> None:
        vp = self.scroll.viewport()
        pm = vp.grab(QRect(0, 0, vp.width(), NavBar.HEIGHT))
        self.topbar.set_backdrop(blur_pixmap(pm, 10))

    # ---------------------------------------------------------------- data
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
            self.sink = None
            self.build()
            self.sink = None
            self._sig = self.signature()
        finally:
            self.setUpdatesEnabled(True)
        self.scroll.verticalScrollBar().setValue(bar)
        self._on_scroll(bar)

    def on_theme(self) -> None:
        theme.style_label(self.large, "largeTitle")
        self.topbar.refresh_icons()
        self.scroll.verticalScrollBar().setStyleSheet(theme.qss_scrollbar())
        self.rebuild()

    def on_show(self) -> None:
        """Page became the top page."""

    # ---------------------------------------------------------------- helpers
    def _sink(self):
        """Layout that section()/hint() add to: the page body, or a container set via ``sink``."""
        return getattr(self, "sink", None) or self.body

    def section(self, title: Optional[str] = None, action=None, footer: Optional[str] = None) -> Section:
        s = Section(title, action, footer)
        self._sink().addWidget(s)
        return s

    def container(self) -> QVBoxLayout:
        """A body-level box spaced like the body (e.g. one tab of a segmented page)."""
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(self.body.spacing())
        self.body.addWidget(w)
        return lay

    def hint(self, text: str) -> None:
        h = label(text, "hint", wrap=True)
        h.setContentsMargins(16, 0, 16, 0)
        self._sink().addWidget(h)
