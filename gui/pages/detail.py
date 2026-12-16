"""Device page: large-title device name, hero image + battery, inset-grouped settings."""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from melody import protocol as P
from melody.models import NoiseMode

from ..layout_rules import build_sections
from ..motion import Spring
from ..strings import (
    S, eq_name, eq_summary, eq_title, noise_level_label, noise_mode_icon, noise_mode_label, spatial_title,
)
from ..widgets import (
    BatteryStrip, Card, DangerRow, JumpRow, ProductImage, SegmentedControl, StaticRow, SwitchRow, button,
)
from .base import Page, clear_layout

# Mode button order (NoiseReductionItem.java:347)
UI_ORDER_V1 = [4, 3, 5, 10, 1, 2, 6]
UI_ORDER_V2 = [4, 3, 5, 10, 2, 6, 1]


# =========================================================================== noise control
class NoiseControl(QWidget):
    """Segmented control of the model's noise modes + a level row for the selected mode."""

    def __init__(self, page: "DetailPage") -> None:
        super().__init__()
        self.page = page
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.seg_wrap = QWidget()
        sl = QVBoxLayout(self.seg_wrap)
        sl.setContentsMargins(12, 12, 12, 12)
        v.addWidget(self.seg_wrap)
        self.seg: Optional[SegmentedControl] = None
        self.modes_list: list[NoiseMode] = []
        self.child = Card(bg="")          # transparent: sits inside the noise group's card
        self.child_wrap = QWidget()
        cl = QVBoxLayout(self.child_wrap)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addWidget(self.child)
        v.addWidget(self.child_wrap)
        self.child_wrap.setMaximumHeight(0)
        self._height = Spring(0.0, 1.0, 0.3, self)          # row insertion / removal
        self._height.valueChanged.connect(lambda h: self.child_wrap.setMaximumHeight(max(0, int(h))))
        self._modes_sig = None
        self._child_kind = None
        self._child_row = None

    # ---------------------------------------------------------------- data
    def modes(self) -> list[NoiseMode]:
        st, model = self.page.st, self.page.model
        if not model:
            return []
        mask = st.noise.supported_mask
        order = UI_ORDER_V2 if model.function.get("noiseReductionUIVersion") == 2 else UI_ORDER_V1
        out = [m for m in model.noise_modes
               if not mask or (mask >> m.index & 1) or any(mask >> c.index & 1 for c in m.children)]
        return sorted(out, key=lambda m: order.index(m.mode_type) if m.mode_type in order else 99)

    def active(self, modes: list[NoiseMode]) -> Optional[NoiseMode]:
        cur = self.page.st.noise.current_index
        return next((m for m in modes if m.index == cur or any(c.index == cur for c in m.children)), None)

    # ---------------------------------------------------------------- render
    def refresh(self) -> None:
        modes = self.modes()
        sig = tuple((m.index, m.mode_type) for m in modes)
        if sig != self._modes_sig:
            self._modes_sig = sig
            self.modes_list = modes
            clear_layout(self.seg_wrap.layout())
            self.seg = SegmentedControl([(noise_mode_label(m.mode_type), noise_mode_icon(m.mode_type)) for m in modes])
            self.seg.selected.connect(lambda i: self.pick(self.modes_list[i].index))
            self.seg_wrap.layout().addWidget(self.seg)
        act = self.active(modes)
        if self.seg is not None:
            self.seg.set_index(modes.index(act) if act in modes else -1)
            self.seg.set_busy(-1)
        self.refresh_children(act)

    def _child_spec(self, act: Optional[NoiseMode]):
        nr = self.page.st.noise
        if act is None:
            return None
        if act.mode_type == 5:
            levels = [c for c in act.children if c.mode_type in (7, 4, 8, 3)]
            if not levels:
                return None

            def summary() -> str:
                cur = next((c for c in levels if c.index == nr.current_index), None)
                text = noise_level_label(cur.mode_type) if cur else ""
                if cur is not None and cur.mode_type == 7 and nr.smart_level is not None:
                    auto = next((c for c in levels if c.index == nr.smart_level), None)
                    if auto is not None:
                        text = f"{text}: {noise_level_label(auto.mode_type)}"
                return text
            make = lambda: JumpRow(S("melody_common_noise_reduction_type_title"), None, summary(),  # noqa: E731
                                   on_click=lambda: self.choose_levels(levels, S("melody_common_noise_reduction_type_popup_title")))
            return ("levels", act.index), make, lambda row: row.set_status(summary())
        if act.mode_type == 10 and act.children:
            def summary() -> str:
                cur = next((c for c in act.children if c.index == nr.current_index), None)
                return noise_level_label(cur.mode_type if cur else 12)
            make = lambda: JumpRow(S("melody_common_adapter_noise_range_title"), None, summary(),  # noqa: E731
                                   on_click=lambda: self.choose_levels(act.children, S("melody_common_adapter_noise_range_title")))
            return ("scope", act.index), make, lambda row: row.set_status(summary())
        if act.mode_type == 2 and len(act.children) > 1:
            voice = act.children[1]
            make = lambda: SwitchRow(S("melody_common_noise_reduction_vocal_enhancement"), None,  # noqa: E731
                                     nr.current_index == voice.index,
                                     lambda on: self.pick(voice.index if on else act.children[0].index, False))
            return ("voice", act.index), make, lambda row: row.set_checked(nr.current_index == voice.index)
        return None

    def refresh_children(self, act: Optional[NoiseMode]) -> None:
        spec = self._child_spec(act)
        kind = spec[0] if spec else None
        if kind == self._child_kind:
            if spec and self._child_row is not None:
                spec[2](self._child_row)
            return
        self._child_kind = kind
        self.child.setUpdatesEnabled(False)
        clear_layout(self.child.v)
        self.child.rows = []
        self._child_row = None
        if spec:
            from ..widgets import Hairline
            line = Hairline()
            self.child.v.addWidget(line)
            self._child_row = spec[1]()
            self.child.add(self._child_row)
            self._child_row.set_position(False, True)
            # Widgets added to an already *visible* parent stay hidden until Qt's deferred show,
            # and the layout ignores hidden widgets - measuring now would give 0 and the row would
            # stay collapsed (switching Off -> Noise cancellation hid the level row). Both are
            # parented here, so showing them is safe.
            line.show()
            self._child_row.show()
            self.child.v.activate()
        self.child.setUpdatesEnabled(True)
        target = float(self.child.sizeHint().height()) if spec else 0.0
        self._animate_height(target)

    def _animate_height(self, target: float) -> None:
        unlimited = 16777215                                   # QWIDGETSIZE_MAX

        def settled() -> None:
            # once open, let the row size itself (e.g. its value moving under the title)
            if self._child_row is not None:
                self.child_wrap.setMaximumHeight(unlimited)
        if not self.isVisible():                               # off-screen: no animation
            self._height.jump(target)
            settled()
            return
        if not self._height.running:                           # start from the real height
            self._height.jump(float(self.child_wrap.height()))
        self._height.animate_to(target, done=settled)

    # ---------------------------------------------------------------- actions
    def pick(self, index: int, check_parent: bool = True) -> None:
        st = self.page.st
        ears = [e for s, e in st.ear.items() if s in (P.LEFT, P.RIGHT)]
        if ears and not any(e.in_ear for e in ears):
            self.page.app.toast(S("melody_ui_detail_main_need_wear_earphone2"))
            self.refresh()
            return
        if check_parent:
            act = self.active(self.modes())
            if act is not None and act.index == index:
                return
        if self.seg is not None:
            i = next((n for n, m in enumerate(self.modes_list) if m.index == index), -1)
            self.seg.set_busy(i)

        def done(ok) -> None:
            if not ok:
                self.page.app.toast(S("melody_ui_detail_main_set_noise_reduction_failed"))
            self.refresh()
        self.page.run(self.page.dev.set_noise_mode(index), then=done)

    def choose_levels(self, levels: list[NoiseMode], title: str) -> None:
        intellect = sum(1 for c in levels if c.mode_type in (4, 8, 3))
        opts = []
        for c in levels:
            desc = None
            if c.mode_type == 7:
                desc = S("melody_common_reduce_noise_intellect_summary" if intellect >= 3
                         else "melody_common_reduce_noise_intellect_summary_v2")
            elif c.mode_type == 11:
                desc = S("melody_common_adapter_noise_less_noise_summary")
            elif c.mode_type == 12:
                desc = S("melody_common_adapter_noise_standard_noise_summary")
            opts.append((noise_level_label(c.mode_type), desc or None, c.index))
        self.page.app.overlay.choice(title, opts, self.page.st.noise.current_index,
                                     lambda idx: self.pick(idx, check_parent=False))


# =========================================================================== page
class DetailPage(Page):
    def __init__(self, app) -> None:
        super().__init__(app)
        self.updaters: dict[str, Callable[[], None]] = {}
        self.topbar.set_back_text(S("melody_common_my_devices"))
        bar = QWidget()
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(20, 10, 20, 20)
        self.connect_btn = button(S("melody_common_connect"))
        self.connect_btn.clicked.connect(self.app.connect_current)
        bl.addWidget(self.connect_btn)
        self.connect_bar = bar
        self.set_bottom(bar)

    # ---------------------------------------------------------------- build
    def signature(self):
        st = self.st
        return st.connected, tuple((s.key, tuple(s.items)) for s in build_sections(self.model, st))

    def build(self) -> None:
        self.updaters = {}
        st = self.st
        hero = QWidget()
        hv = QVBoxLayout(hero)
        hv.setContentsMargins(0, 0, 0, 0)
        hv.setSpacing(4)
        hv.addWidget(ProductImage())
        self.battery = BatteryStrip()
        hv.addWidget(self.battery)
        self.body.addWidget(hero)
        self.updaters["header"] = self.update_header

        for sec in build_sections(self.model, st):
            title = sec.title
            if sec.key == "noise":
                title = S("melody_common_detail_main_set_noise_reduction")
            box = None
            for item in sec.items:
                made = self.make_item(item)
                if made is None:
                    continue
                w, footer = made
                if footer or box is None:
                    # explanatory text becomes an iOS group footer -> the row gets its own group
                    box = self.section(title, footer=footer)
                    box.setEnabled(st.connected)
                    title = None
                box.add(w)
                if footer:
                    box = None
        for fn in self.updaters.values():
            fn()

    def make_item(self, key: str):
        """-> (widget, footer text or None)."""
        st, model, dev = self.st, self.model, self.dev
        f = model.function if model else {}

        def feature_switch(fid: int, title: str, footer: Optional[str] = None):
            row = SwitchRow(title, None, bool(st.features.get(fid)))
            sync = lambda *_: row.set_checked(bool(self.st.features.get(fid)))  # noqa: E731
            row.toggled.connect(lambda on: self.run(dev.set_feature(fid, on), then=sync))
            self.updaters[key] = sync
            return row, footer or None

        if key == "NoiseReductionItem":
            w = NoiseControl(self)
            self.updaters[key] = w.refresh
            return w, None
        if key == "FreeDialogItem":
            return feature_switch(21, S("melody_common_smart_call_title"), S("melody_common_smart_call_summary"))
        if key == "VocalEnhanceSwitchItem":
            return feature_switch(9, S("melody_ui_vocal_enhancement_switch_title"))
        if key == "MultiDevicesConnectItem":
            return JumpRow(S("melody_ui_multiple_devices_conenct_title"),
                           on_click=lambda: self.app.open_page("multi")), S("melody_ui_multiple_devices_conenct_summary")
        if key == "HiQualityAudioItem":
            return feature_switch(24, S("melody_common_high_tone_quality_title"), S("melody_common_high_tone_quality_summary"))
        if key in ("SpatialAudioItem", "SpatialSoundSwitch"):
            title = spatial_title(f.get("spatialDescriptionType"))
            return feature_switch(27, title, S("melody_ui_pref_spatial_audio_summary_new", title))
        if key == "EqualizerItem":
            row = JumpRow(eq_title(model.name if model else "", f.get("equalizer", 0)), None, "",
                          on_click=self.open_equalizer)
            self.updaters[key] = lambda: row.set_status(self.current_eq_name())
            return row, None
        if key == "AdaptiveVolumeItem":
            return feature_switch(48, S("melody_ui_guide_adaptive_volume_title"), S("melody_ui_guide_adaptive_volume_intro"))
        if key == "AdaptiveEarItem":
            return feature_switch(49, S("melody_ui_guide_adaptive_lr_ear_title"), S("melody_ui_guide_adaptive_lr_ear_intro"))
        if key == "EarphoneControlsItem":
            return JumpRow(S("melody_ui_earphone_controls_title"), on_click=lambda: self.app.open_page("controls")), None
        if key == "GameModeItem":
            fid = 40 if 40 in st.features else 6
            return feature_switch(fid, S("melody_ui_earphone_function_control_game_mode"), S("melody_ui_guide_game_mode_intro"))
        if key == "DropDetectionItem":
            return feature_switch(22, S("melody_common_drop_detection_title"))
        if key == "FindDeviceItem":
            return JumpRow(S("melody_ui_find_device_title"), on_click=lambda: self.app.open_page("find")), None
        if key == "MoreSettingItem":
            return JumpRow(S("melody_ui_more_setting_title"), on_click=lambda: self.app.open_page("more")), None
        if key == "FirmwareVersionItem":
            row = StaticRow(S("melody_ui_firmware_version_title"), " ")
            self.updaters[key] = lambda: row.set_summary(self.st.firmware(P.LEFT) or self.st.firmware(P.RIGHT) or "")
            return row, None
        if key == "DisconnectItem":
            return DangerRow(S("melody_ui_detail_main_menu_disconnect"), self.app.disconnect), None
        return None

    # ---------------------------------------------------------------- helpers
    def current_eq_name(self) -> str:
        st, model = self.st, self.model
        if st.eq_mode is None:
            return ""
        e = next((e for e in (model.eq_modes if model else []) if e.index == st.eq_mode), None)
        if e is not None:
            return eq_name(e.mode_type)
        p = next((p for p in st.eq_presets if p.eq_id == st.eq_mode), None)
        return p.name if p else ""

    def open_equalizer(self) -> None:
        st, model = self.st, self.model
        f = model.function if model else {}
        if (st.supports(1048) and f.get("customEqualizer") == 1) or \
                (f.get("bassEngineSupport") == 1 and st.supports(1051)):
            self.app.open_page("equalizer")
            return
        opts = [(eq_name(e.mode_type), eq_summary(e.summary_id) or None, e.index) for e in model.eq_modes]
        self.app.overlay.choice(eq_title(model.name, f.get("equalizer", 0)), opts, st.eq_mode,
                                lambda idx: self.run(self.dev.set_eq_mode(idx)))

    def update_header(self) -> None:
        st, model = self.st, self.model
        name = st.name or (model.name if model else "")
        if self.title_text != name:
            self.set_title(name)
        self.battery.update_state(st.connected, st.battery, S("melody_ui_unconnect"))
        if self.connect_bar.isHidden() != st.connected:
            self.connect_bar.setHidden(st.connected)
            self._layout_children()

    # ---------------------------------------------------------------- state
    def on_state(self, what: str) -> None:
        if what.startswith("key:"):
            return
        if self.signature() != self._sig:
            self.rebuild()
            return
        for fn in self.updaters.values():
            fn()
