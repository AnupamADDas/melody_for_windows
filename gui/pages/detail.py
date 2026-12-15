"""Device detail page (DetailMainActivity): header + dynamic cards."""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from melody import protocol as P
from melody.models import NoiseMode

from ..layout_rules import build_sections
from ..strings import (
    S, eq_name, eq_summary, eq_title, noise_level_label, noise_mode_icon, noise_mode_label, spatial_title,
)
from ..widgets import (
    BatteryStrip, Card, DangerRow, button, JumpRow, ModeButton, ProductImage, StaticRow, SwitchRow, label,
)
from .base import Page, clear_layout

# Mode button order (NoiseReductionItem.java:347)
UI_ORDER_V1 = [4, 3, 5, 10, 1, 2, 6]
UI_ORDER_V2 = [4, 3, 5, 10, 2, 6, 1]


# =========================================================================== noise widget
class NoiseControl(QWidget):
    """NoiseReductionItem: DeviceControlWidget (equal-width mode buttons) + child-mode panel."""

    def __init__(self, page: "DetailPage") -> None:
        super().__init__()
        self.page = page
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 16, 0, 16)
        v.setSpacing(0)
        self.row = QHBoxLayout()
        self.row.setContentsMargins(16, 0, 16, 0)
        self.row.setSpacing(0)
        v.addLayout(self.row)
        self.child_wrap = QWidget()
        cw = QVBoxLayout(self.child_wrap)
        cw.setContentsMargins(16, 10, 16, 0)
        self.child_card = Card(bg="mode_unselected", radius=16)
        cw.addWidget(self.child_card)
        v.addWidget(self.child_wrap)
        self.child_wrap.setMaximumHeight(0)
        self._anim = QPropertyAnimation(self.child_wrap, b"maximumHeight", self)
        self._anim.setDuration(200)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.buttons: dict[int, ModeButton] = {}
        self._modes_sig = None
        self._child_kind: Optional[tuple] = None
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
            clear_layout(self.row)
            self.buttons = {}
            for m in modes:
                b = ModeButton(noise_mode_label(m.mode_type), noise_mode_icon(m.mode_type))
                b.clicked.connect(lambda m=m: self.pick(m.index))
                self.buttons[m.index] = b
                self.row.addWidget(b, 1)
        act = self.active(modes)
        for idx, b in self.buttons.items():
            b.set_selected(act is not None and act.index == idx)
        self.refresh_children(act)

    def _child_spec(self, act: Optional[NoiseMode]):
        """-> (kind, parent index, row factory, row updater) for the selected mode's child panel."""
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
            make = lambda: JumpRow(S("melody_common_noise_reduction_type_title"), summary(),  # noqa: E731
                                   on_click=lambda: self.choose_levels(levels, S("melody_common_noise_reduction_type_popup_title")))
            return ("levels", act.index), make, lambda row: row.set_summary(summary())
        if act.mode_type == 10 and act.children:
            def summary() -> str:
                cur = next((c for c in act.children if c.index == nr.current_index), None)
                return noise_level_label(cur.mode_type if cur else 12)
            make = lambda: JumpRow(S("melody_common_adapter_noise_range_title"), summary(),  # noqa: E731
                                   on_click=lambda: self.choose_levels(act.children, S("melody_common_adapter_noise_range_title")))
            return ("scope", act.index), make, lambda row: row.set_summary(summary())
        if act.mode_type == 2 and len(act.children) > 1:
            voice = act.children[1]
            make = lambda: SwitchRow(S("melody_common_noise_reduction_vocal_enhancement"),  # noqa: E731
                                     S("melody_common_noise_reduction_vocal_enhancement_summary"),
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
        was_open = self._child_kind is not None
        self._child_kind = kind
        self.child_card.setUpdatesEnabled(False)
        clear_layout(self.child_card.v)
        self.child_card.rows = []
        self._child_row = None
        if spec:
            self._child_row = spec[1]()
            self.child_card.add(self._child_row)
        self.child_card.setUpdatesEnabled(True)
        target = self.child_wrap.layout().sizeHint().height() if spec else 0
        if was_open and spec:
            self.child_wrap.setMaximumHeight(target)  # content swap: no animation
            return
        self._anim.stop()
        self._anim.setStartValue(self.child_wrap.maximumHeight())
        self._anim.setEndValue(target)
        self._anim.start()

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
        b = self.buttons.get(index)
        if b:
            b.set_loading(True)

        def done(ok) -> None:
            if b:
                b.set_loading(False)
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
        self.connect_btn = button(S("melody_common_connect"))
        self.connect_btn.clicked.connect(self.app.connect_current)
        wrap = QWidget()
        wl = QHBoxLayout(wrap)
        wl.setContentsMargins(32, 8, 32, 20)
        wl.addWidget(self.connect_btn)
        self.connect_wrap = wrap
        self.layout().addWidget(wrap)

    # ---------------------------------------------------------------- build
    def signature(self):
        st = self.st
        return st.connected, tuple((s.key, tuple(s.items)) for s in build_sections(self.model, st))

    def build(self) -> None:
        self.updaters = {}
        st = self.st
        header = QWidget()
        hv = QVBoxLayout(header)
        hv.setContentsMargins(16, 0, 16, 0)
        hv.setSpacing(6)
        self.name_lbl = label("", "deviceName", wrap=True)
        self.battery = BatteryStrip()
        hv.addWidget(self.name_lbl)
        hv.addWidget(self.battery)
        self.body.addWidget(header)
        self.body.addWidget(ProductImage())
        self.updaters["header"] = self.update_header

        for sec in build_sections(self.model, st):
            box = self.section(sec.title)
            for item in sec.items:
                w = self.make_item(item)
                if w is not None:
                    box.add(w, divider=item != "NoiseReductionItem")
            box.setEnabled(st.connected)
        for fn in self.updaters.values():
            fn()

    def make_item(self, key: str) -> Optional[QWidget]:
        st, model, dev = self.st, self.model, self.dev
        f = model.function if model else {}

        def feature_switch(fid: int, title: str, summary: Optional[str] = None) -> SwitchRow:
            row = SwitchRow(title, summary or None, bool(st.features.get(fid)))
            sync = lambda *_: row.set_checked(bool(self.st.features.get(fid)))  # noqa: E731
            row.toggled.connect(lambda on: self.run(dev.set_feature(fid, on), then=sync))
            self.updaters[key] = sync
            return row

        if key == "NoiseReductionItem":
            w = NoiseControl(self)
            self.updaters[key] = w.refresh
            return w
        if key == "FreeDialogItem":
            return feature_switch(21, S("melody_common_smart_call_title"), S("melody_common_smart_call_summary"))
        if key == "VocalEnhanceSwitchItem":
            return feature_switch(9, S("melody_ui_vocal_enhancement_switch_title"))
        if key == "MultiDevicesConnectItem":
            return JumpRow(S("melody_ui_multiple_devices_conenct_title"), S("melody_ui_multiple_devices_conenct_summary"),
                           on_click=lambda: self.app.open_page("multi"))
        if key == "HiQualityAudioItem":
            return feature_switch(24, S("melody_common_high_tone_quality_title"), S("melody_common_high_tone_quality_summary"))
        if key in ("SpatialAudioItem", "SpatialSoundSwitch"):
            title = spatial_title(f.get("spatialDescriptionType"))
            return feature_switch(27, title, S("melody_ui_pref_spatial_audio_summary_new", title))
        if key == "EqualizerItem":
            row = JumpRow(eq_title(model.name if model else "", f.get("equalizer", 0)), None, "", True,
                          on_click=self.open_equalizer)
            self.updaters[key] = lambda: row.set_status(self.current_eq_name())
            return row
        if key == "AdaptiveVolumeItem":
            return feature_switch(48, S("melody_ui_guide_adaptive_volume_title"), S("melody_ui_guide_adaptive_volume_intro"))
        if key == "AdaptiveEarItem":
            return feature_switch(49, S("melody_ui_guide_adaptive_lr_ear_title"), S("melody_ui_guide_adaptive_lr_ear_intro"))
        if key == "EarphoneControlsItem":
            return JumpRow(S("melody_ui_earphone_controls_title"), on_click=lambda: self.app.open_page("controls"))
        if key == "GameModeItem":
            fid = 40 if 40 in st.features else 6
            return feature_switch(fid, S("melody_ui_earphone_function_control_game_mode"), S("melody_ui_guide_game_mode_intro"))
        if key == "DropDetectionItem":
            return feature_switch(22, S("melody_common_drop_detection_title"))
        if key == "FindDeviceItem":
            return JumpRow(S("melody_ui_find_device_title"), on_click=lambda: self.app.open_page("find"))
        if key == "MoreSettingItem":
            return JumpRow(S("melody_ui_more_setting_title"), on_click=lambda: self.app.open_page("more"))
        if key == "FirmwareVersionItem":
            row = StaticRow(S("melody_ui_firmware_version_title"), " ")
            self.updaters[key] = lambda: row.set_summary(self.st.firmware(P.LEFT) or self.st.firmware(P.RIGHT) or " ")
            return row
        if key == "DisconnectItem":
            return DangerRow(S("melody_ui_detail_main_menu_disconnect"), self.app.disconnect)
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
        if self.name_lbl.text() != name:
            self.name_lbl.setText(name)
        self.battery.update_state(st.connected, st.battery, S("melody_ui_unconnect"))
        self.connect_wrap.setVisible(not st.connected)

    # ---------------------------------------------------------------- state
    def on_state(self, what: str) -> None:
        if what.startswith("key:"):
            return
        if self.signature() != self._sig:
            self.rebuild()
            return
        for fn in self.updaters.values():
            fn()
