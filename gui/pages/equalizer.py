"""Equalizer page (/ui/custom_eq) and custom EQ editor (CustomEqActivity), Apple-style."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QSlider, QVBoxLayout, QWidget

from melody import protocol as P

from .. import theme
from ..strings import S, eq_name, eq_summary, eq_title
from ..widgets import Card, ChoiceRow, InfoButton, Row, SliderRow, SwitchRow, button, label
from .base import Page

DEFAULT_FREQS = [62, 250, 1000, 4000, 8000, 16000]   # vb/p.java:115
DEFAULT_CUSTOM_MAX = 3                              # customEqMax default


def _freq_text(f: int) -> str:
    return f"{f // 1000}k" if f >= 1000 and f % 1000 == 0 else (f"{f / 1000:.1f}k" if f >= 1000 else str(f))


class EqualizerPage(Page):
    def __init__(self, app) -> None:
        super().__init__(app)
        self.topbar.set_back_text(S("coui_toolbar_navigation_back") or "")
        self.choice_rows: dict[int, ChoiceRow] = {}
        self.bass_switch: Optional[SwitchRow] = None
        self.bass_slider: Optional[SliderRow] = None

    def _custom(self) -> list[P.EqPreset]:
        builtin = {e.index for e in self.model.eq_modes}
        return [p for p in self.st.eq_presets if p.eq_id not in builtin]

    def _bass_supported(self) -> bool:
        return self.model.function.get("bassEngineSupport") == 1 and self.st.supports(1051) and bool(self.st.bass)

    def signature(self):
        st = self.st
        return (tuple((p.eq_id, p.name) for p in self._custom()), self._bass_supported(),
                bool(st.features.get(29)), st.bass[:2] if st.bass else None)

    def build(self) -> None:
        st, model, dev = self.st, self.model, self.dev
        f = model.function
        self.set_title(eq_title(model.name, f.get("equalizer", 0)))
        self.choice_rows = {}
        self.bass_switch = self.bass_slider = None

        if model.eq_modes:
            sec = self.section(S("melody_ui_equalizer_recommend_title"))
            for e in model.eq_modes:
                row = ChoiceRow(eq_name(e.mode_type), eq_summary(e.summary_id) or None, st.eq_mode == e.index,
                                lambda i=e.index: self.select(i))
                self.choice_rows[e.index] = row
                sec.add(row)

        if self._bass_supported():
            on = bool(st.features.get(29))
            sec = self.section(footer=S("melody_ui_bass_engine_summary"))
            self.bass_switch = SwitchRow(S("melody_ui_bass_engine_title"), None, on)
            self.bass_switch.toggled.connect(
                lambda v: self.run(dev.set_feature(29, v), then=lambda *_: self.on_state("features")))
            sec.add(self.bass_switch)
            if on:
                mn, mx, cur = st.bass
                self.bass_slider = SliderRow(None, mn, mx, cur, lambda v: self.run(dev.set_bass(v)))
                sec.add(self.bass_slider)

        if st.supports(1048) and f.get("customEqualizer") == 1:
            custom = self._custom()
            sec = self.section(S("melody_ui_equalizer_custom_title"))
            for p in custom:
                row = ChoiceRow(p.name, None, st.eq_mode == p.eq_id, lambda i=p.eq_id: self.select(i))
                info = InfoButton()
                info.clicked.connect(lambda _=False, p=p: self.app.open_page("custom_eq", preset=p))
                row.h.insertWidget(1, info, 0, Qt.AlignVCenter)
                self.choice_rows[p.eq_id] = row
                sec.add(row)
            if len(custom) < (f.get("customEqMax") or DEFAULT_CUSTOM_MAX):
                add = Row(S("melody_ui_equalizer_custom_add"), None, clickable=True, title_obj="rowTitleAccent")
                add.clicked.connect(lambda: self.app.open_page("custom_eq", preset=None))
                sec.add(add)
        self.update_values()

    def select(self, index: int) -> None:
        for i, row in self.choice_rows.items():
            row.set_selected(i == index)
        self.run(self.dev.set_eq_mode(index), then=lambda *_: self.update_values())

    def update_values(self) -> None:
        st = self.st
        for i, row in self.choice_rows.items():
            if row.selected != (i == st.eq_mode):
                row.set_selected(i == st.eq_mode)
        if self.bass_switch is not None:
            self.bass_switch.set_checked(bool(st.features.get(29)))
        if self.bass_slider is not None and st.bass:
            self.bass_slider.set_value(st.bass[2])

    def on_state(self, what: str) -> None:
        if self.signature() != self._sig:
            self.rebuild()
        else:
            self.update_values()

    def on_show(self) -> None:
        self.run(self.dev.refresh_eq())


class CustomEqPage(Page):
    """Band editor. Existing presets preview live (0x0418 action 2) as sliders are released."""

    def __init__(self, app, preset: Optional[P.EqPreset] = None) -> None:
        self.preset = preset
        super().__init__(app)
        self.topbar.set_back_text(S("coui_toolbar_navigation_back") or "")
        self.set_title(preset.name if preset else S("melody_ui_equalizer_custom_add"))

    def on_state(self, what: str) -> None:
        pass  # keep unsaved edits

    def build(self) -> None:
        p = self.preset
        freqs = list(p.freqs) if p else list(self.model.function.get("customEqFrequency") or DEFAULT_FREQS)
        gains = list(p.gains) if p else [0] * len(freqs)
        self.freqs, self.mn, self.mx = freqs, (p.min_db if p else -6), (p.max_db if p else 6)

        self.name = QLineEdit(p.name if p else "")
        self.name.setPlaceholderText(S("melody_ui_equalizer_custom_name_input_hint"))
        self.name.setMaxLength(16)
        self.name.setStyleSheet(theme.qss_lineedit())
        self.body.addWidget(self.name)

        card = Card()
        grid_w = QWidget()
        grid = QHBoxLayout(grid_w)
        grid.setContentsMargins(12, 18, 12, 14)
        grid.setSpacing(4)
        self.sliders: list[QSlider] = []
        for f, g in zip(freqs, gains):
            col = QVBoxLayout()
            col.setSpacing(8)
            val = label(f"{g:+d}" if g else "0", "rowSummary")
            val.setAlignment(Qt.AlignHCenter)
            s = QSlider(Qt.Vertical)
            s.setStyleSheet(theme.qss_slider())
            s.setRange(self.mn, self.mx)
            s.setValue(g)
            s.setMinimumHeight(230)
            s.setCursor(Qt.PointingHandCursor)
            s.valueChanged.connect(lambda v, lab=val: lab.setText(f"{v:+d}" if v else "0"))
            s.sliderReleased.connect(self.preview)
            fl = label(_freq_text(f), "footer")
            fl.setAlignment(Qt.AlignHCenter)
            col.addWidget(val)
            col.addWidget(s, 1, Qt.AlignHCenter)
            col.addWidget(fl)
            grid.addLayout(col, 1)
            self.sliders.append(s)
        card.add(grid_w)
        self.body.addWidget(card)

        save = button(S("melody_ui_save"))
        save.clicked.connect(self.save)
        self.body.addWidget(save)
        if p:
            delete = button(S("melody_common_delete"), "destructive")
            delete.clicked.connect(self.delete)
            self.body.addWidget(delete)

    def _gains(self) -> list[int]:
        return [s.value() for s in self.sliders]

    def preview(self) -> None:
        if self.preset:
            p = P.EqPreset(self.preset.eq_id, self.preset.name, True, self.mn, self.mx, self.freqs, self._gains())
            self.run(self.dev.apply_custom_eq(p, 2))

    def save(self) -> None:
        name = self.name.text().strip()
        if not name:
            self.app.toast(S("melody_ui_equalizer_custom_name_input_hint"))
            return
        if self.preset:
            p = P.EqPreset(self.preset.eq_id, name, True, self.mn, self.mx, self.freqs, self._gains())
            self.run(self.dev.update_custom_eq(p), then=self._done)
            return

        async def add_and_apply():
            new_id = await self.dev.add_custom_eq(name, self.freqs, self._gains(), self.mn, self.mx)
            created = next((x for x in self.dev.state.eq_presets if x.eq_id == new_id), None)
            if created:
                await self.dev.apply_custom_eq(created, 2)
            return new_id is not None
        self.run(add_and_apply(), then=self._done)

    def delete(self) -> None:
        p = self.preset
        self.app.overlay.confirm(p.name, "", S("melody_common_delete"),
                                 lambda: self.run(self.dev.delete_custom_eq(p), then=self._done), danger=True)

    def _done(self, ok) -> None:
        if ok:
            self.app.pop()
        else:
            self.app.toast(S("melody_ui_peronalpress_apply_fail"))
