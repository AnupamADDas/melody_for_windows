"""Secondary pages: earbud controls, dual connection, find, more settings, fit test."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer

from melody import protocol as P
from melody.models import _functions, whitelist_action_to_protocol

from ..layout_rules import more_setting_items
from ..strings import S, function_label, gesture_label, noise_cycle_tip, noise_mode_label
from ..widgets import JumpRow, ProductImage, SegmentedControl, StaticRow, SwitchRow, button, label
from .base import Page


# =========================================================================== controls
class ControlsPage(Page):
    def signature(self):
        return tuple((k.side, k.button, k.action, k.function) for k in self.st.key_functions), \
            self.st.noise.switch_mask

    def build(self) -> None:
        self.set_title(S("melody_ui_earphone_controls_title"))
        st, model = self.st, self.model
        name = model.name
        current = {(k.side, k.action): k for k in st.key_functions if k.button == 1}
        calls = model.function.get("callControl") or []

        tabs = []
        if calls:
            # two states of the same controls -> segmented control (not a second heading style)
            tab = getattr(self, "_tab", 0)
            seg = SegmentedControl([(S("melody_ui_guide_not_in_call_state"), None),
                                    (S("melody_ui_guide_in_call_state"), None)], tab)
            self.body.addWidget(seg)
            tabs = [self.container(), self.container()]

            def switch(i: int) -> None:
                self._tab = i
                for j, lay in enumerate(tabs):
                    lay.parentWidget().setHidden(j != i)
            seg.selected.connect(switch)
            self.sink = tabs[0]

        for slot in model.controls:
            if slot.functions:
                sec = self.section(gesture_label(slot.gesture))
                sides = (P.LEFT, P.RIGHT) if slot.ear == 2 and not slot.show_ear else (P.BOTH,)
                for side in sides:
                    k = current.get((side, slot.gesture)) or current.get((P.LEFT, slot.gesture))
                    title = {P.LEFT: S("melody_spy_tap_left_ear"), P.RIGHT: S("melody_spy_tap_right_ear")}.get(
                        side, S("melody_ui_long_press_long_press_both_ear"))
                    sec.add(JumpRow(title, None, function_label(k.function, name) if k else "",
                                    on_click=lambda s=side, sl=slot: self.choose(s, sl)))
                continue
            k = current.get((P.LEFT, slot.gesture))
            if k is None or k.function == 8:   # key_long_click_noise: which modes touch-and-hold cycles
                mask = st.noise.switch_mask or 0
                count = sum(1 for m in model.noise_modes if mask >> m.index & 1)
                sec = self.section(gesture_label(slot.gesture), footer=noise_cycle_tip(count))
                sec.add(JumpRow(S("melody_ui_earphone_sound_noise_switch"), None, self.cycle_summary(),
                                on_click=self.choose_cycle))
            else:
                sec = self.section(gesture_label(slot.gesture))
                sec.add(StaticRow(function_label(k.function, name)))

        if calls:
            self.sink = tabs[1]
            sec = self.section()
            for c in calls:
                fns = _functions(c.get("support", 0), name)
                sec.add(StaticRow(gesture_label(whitelist_action_to_protocol(c.get("action", 0))),
                                  ", ".join(function_label(fn, name) for fn in fns)))
            self.sink = None
            switch(getattr(self, "_tab", 0))

    def cycle_summary(self) -> str:
        mask = self.st.noise.switch_mask
        if mask is None:
            return ""
        return ", ".join(noise_mode_label(m.mode_type) for m in self.model.noise_modes if mask >> m.index & 1)

    def choose_cycle(self) -> None:
        modes = self.model.noise_modes
        mask = self.st.noise.switch_mask or 0
        opts = [(noise_mode_label(m.mode_type), None, m.index) for m in modes]
        sel = {m.index for m in modes if mask >> m.index & 1}
        self.app.overlay.multi_choice(
            S("melody_ui_earphone_sound_noise_switch"), opts, sel,
            lambda chosen: self.run(self.dev.set_noise_cycle(sum(1 << i for i in chosen))),
            hint=noise_cycle_tip, min_count=1)

    def choose(self, side: int, slot) -> None:
        name = self.model.name
        cur = next((k for k in self.st.key_functions
                    if k.side in (side, P.LEFT) and k.action == slot.gesture and k.button == 1), None)
        opts = [(function_label(fn, name), None, fn) for fn in slot.functions]
        self.app.overlay.choice(gesture_label(slot.gesture), opts, cur.function if cur else None,
                                lambda fn: self.run(self.dev.set_key_function(side, 1, slot.gesture, fn)))

    def on_show(self) -> None:
        self.run(self.dev.refresh_key_functions())


# =========================================================================== dual connection
class MultiConnectPage(Page):
    def signature(self):
        st = self.st
        return bool(st.features.get(17)), tuple((e.address, e.name, e.state, e.is_current) for e in st.multi_connect)

    def build(self) -> None:
        self.set_title(S("melody_ui_multiple_devices_conenct_title"))
        st = self.st
        sec = self.section(footer=S("melody_common_multi_connect_switch_summary"))
        self.switch = SwitchRow(S("melody_ui_multiple_devices_conenct_title"), None, bool(st.features.get(17)))
        self.switch.toggled.connect(self.toggle)
        sec.add(self.switch)
        if st.multi_connect:
            sec = self.section(S("melody_ui_multi_devices_connection_history_title"))
            for e in st.multi_connect:
                if e.is_current:
                    status = S("melody_ui_multiple_devices_using_current_device")
                elif e.state == 2:
                    status = S("melody_ui_connected")
                else:
                    status = S("melody_ui_unconnect")
                sec.add(StaticRow(e.name, status))

    def toggle(self, on: bool) -> None:
        kind = "open" if on else "close"
        self.app.overlay.confirm(S(f"melody_ui_multi_devices_switch_confirm_{kind}_dialog_title"),
                                 S(f"melody_ui_multi_devices_switch_confirm_{kind}_dialog_summary"),
                                 S("melody_common_confirm"), lambda: self.run(self.dev.set_feature(17, on)))
        self.app.overlay.on_close(lambda: self.switch.set_checked(bool(self.st.features.get(17))))

    def on_show(self) -> None:
        self.run(self.dev.refresh_extras())


# =========================================================================== find
class FindPage(Page):
    def signature(self):
        return self.st.finding, self.st.connected

    def build(self) -> None:
        st = self.st
        self.set_title(S("melody_ui_find_device_title"))
        self.body.addWidget(ProductImage())
        sec = self.section(S("melody_ui_find_device_bluetooth_headset_device"),
                           footer=S("melody_ui_find_device_play_the_headset_sound"))
        sec.add(StaticRow(st.name or self.model.name))
        b = button(S("melody_ui_find_device_stop_play_voice" if st.finding else "melody_ui_find_device_play_voice"),
                   "destructive" if st.finding else "filled")
        b.setEnabled(st.connected)
        b.clicked.connect(self.toggle)
        self.body.addWidget(b)

    def toggle(self) -> None:
        st = self.st
        if st.finding:
            self.run(self.dev.find_earbuds(False))
        elif any(e.in_ear for s, e in st.ear.items() if s in (P.LEFT, P.RIGHT)):
            self.app.overlay.confirm(S("melody_ui_find_device_title"), S("melody_ui_find_device_play_prompt_in_ears"),
                                     S("melody_ui_find_device_play_voice"), lambda: self.run(self.dev.find_earbuds(True)))
        else:
            self.run(self.dev.find_earbuds(True))


# =========================================================================== more settings
class MoreSettingsPage(Page):
    def signature(self):
        f = self.st.features
        return tuple(more_setting_items(self.model, self.st)), f.get(4), f.get(55)

    def build(self) -> None:
        self.set_title(S("melody_ui_more_setting_title"))
        st, f, dev = self.st, self.model.function, self.dev

        def switch(fid: int, title: str, footer: str) -> None:
            row = SwitchRow(title, None, bool(st.features.get(fid)))
            row.toggled.connect(lambda on: self.run(dev.set_feature(fid, on), then=lambda *_: self.on_state("features")))
            self.section(footer=footer).add(row)

        for item in more_setting_items(self.model, st):
            if item == "SmartPlayItem":
                v2 = f.get("wearDetection") == 2
                switch(4, S("melody_ui_wear_detection_title" if v2 else "melody_ui_wear_detection_smart_pause_title"),
                       S("melody_ui_wear_detection_smart_pause_summary2" if v2
                         else "melody_ui_wear_detection_smart_pause_summary"))
            elif item == "SwiftPairItem":
                switch(55, S("melody_ui_swift_pair_switch_title"), S("melody_ui_swift_pair_switch_summary"))
            elif item == "FitDetectionItem":
                self.section(footer=S("melody_ui_fit_detection_summary")).add(
                    JumpRow(S("melody_ui_fit_detection_title"), on_click=lambda: self.app.open_page("fit")))


# =========================================================================== fit test
class FitTestPage(Page):
    RESULT_RES = {1: "melody_ui_fit_detection_result_good", 0: "melody_ui_fit_detection_result_no_good",
                  6: "melody_ui_fit_detection_result_poor"}

    def __init__(self, app) -> None:
        super().__init__(app)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.timeout)
        self.failed = False

    def signature(self):
        return tuple(sorted(self.st.fit.items())), self.st.fit_running, self.failed

    def build(self) -> None:
        st = self.st
        self.set_title(S("melody_ui_fit_detection_title"))
        self.body.addWidget(ProductImage())
        res = st.fit
        if res and not st.fit_running:
            good = res.get(P.LEFT) == 1 and res.get(P.RIGHT) == 1
            big = label(S("melody_ui_fit_detection_result_good_title" if good
                          else "melody_ui_fit_detection_result_no_good_title"), "title2", wrap=True)
            big.setAlignment(Qt.AlignHCenter)
            self.body.addWidget(big)
            footer = None
            if not good:
                bad = [s for s in (P.LEFT, P.RIGHT) if res.get(s) != 1]
                who = S("melody_ui_fit_detection_both_device") if len(bad) == 2 else \
                    S("melody_ui_fit_detection_left_device" if bad[0] == P.LEFT else "melody_ui_fit_detection_right_device")
                footer = S("melody_ui_fit_detection_result_no_good_tips", who)
            sec = self.section(footer=footer)
            for side, res_name in ((P.LEFT, "melody_ui_function_device_left"), (P.RIGHT, "melody_ui_function_device_right")):
                sec.add(StaticRow(S(res_name), S(self.RESULT_RES.get(res.get(side), "melody_ui_fit_detection_fail"))))
        elif self.failed:
            self.hint(S("melody_ui_fit_detection_fail"))
        else:
            self.hint(S("melody_ui_fit_detection_pre_tips"))
        running = st.fit_running
        text = S("melody_ui_fit_detection_btn_detecting" if running else
                 "melody_ui_fit_detection_redo" if (res or self.failed) else "melody_ui_fit_detection_btn_start")
        b = button(text)
        b.setEnabled(not running and st.connected)
        b.clicked.connect(self.start)
        self.body.addWidget(b)
        if running:
            self.hint(S("melody_ui_fit_detection_btn_detecting_tips"))

    def start(self) -> None:
        ears = [e for s, e in self.st.ear.items() if s in (P.LEFT, P.RIGHT)]
        if ears and not all(e.in_ear for e in ears):
            self.app.toast(S("melody_ui_fit_detection_no_device"))
            return
        self.failed = False
        self.run(self.dev.start_fit_test())
        self.timer.start(25000)

    def timeout(self) -> None:
        if self.st.fit_running:
            self.failed = True
            self.run(self.dev.stop_fit_test())

    def on_state(self, what: str) -> None:
        if what == "fit" and self.st.fit:
            self.timer.stop()
        super().on_state(what)
