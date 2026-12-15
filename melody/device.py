"""High-level earbud model: connection, initial sync, live state and control actions."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Callable, Optional

from . import protocol as P
from .framing import Packet
from .link import MelodyLink
from .models import ModelCatalog, ModelInfo
from .notifications import GET_NOTIFY_CAPABILITY, REGISTER_NOTIFY, REGISTER_NOTIFY_MULTI
from .protocol import Cmd

log = logging.getLogger(__name__)


@dataclass
class DeviceState:
    address: str = ""
    name: str = ""
    connected: bool = False
    capabilities: set[int] = field(default_factory=set)
    capability_known: bool = False
    pid: Optional[int] = None
    color: Optional[int] = None
    battery: dict[int, P.Battery] = field(default_factory=dict)
    ear: dict[int, P.EarStatus] = field(default_factory=dict)
    versions: dict[int, dict[int, str]] = field(default_factory=dict)
    identity: dict[int, bytes] = field(default_factory=dict)
    noise: P.NoiseState = field(default_factory=P.NoiseState)
    features: dict[int, Optional[bool]] = field(default_factory=dict)
    eq_mode: Optional[int] = None
    eq_presets: list[P.EqPreset] = field(default_factory=list)
    bass: Optional[tuple[int, int, int]] = None
    spatial_type: Optional[int] = None
    game_sound: Optional[tuple[int, list[int]]] = None
    key_functions: list[P.KeyFunction] = field(default_factory=list)
    multi_connect: list[P.MultiConnectEntry] = field(default_factory=list)
    finding: bool = False
    codec: Optional[int] = None
    fit: dict[int, int] = field(default_factory=dict)   # side -> status (1 good, 0 average, 6 poor)
    fit_running: bool = False

    def supports(self, cmd: int) -> bool:
        # Until the capability bitmap is known, be optimistic.
        return (not self.capability_known) or cmd in self.capabilities

    def firmware(self, side: int = P.LEFT) -> Optional[str]:
        """Firmware version (type 2) reported for ``side``."""
        return self.versions.get(side, {}).get(2)


Listener = Callable[[str], None]  # receives the name of the state area that changed


class MelodyDevice:
    def __init__(self, catalog: Optional[ModelCatalog] = None) -> None:
        self.state = DeviceState()
        self.catalog = catalog or ModelCatalog()
        self.model: Optional[ModelInfo] = None
        self.link = MelodyLink()
        self.link.add_packet_handler(self._on_packet)
        self.link.add_close_handler(self._on_closed)
        self._listeners: list[Listener] = []

    # ----------------------------------------------------------------- events
    def subscribe(self, fn: Listener) -> None:
        self._listeners.append(fn)

    def _emit(self, what: str) -> None:
        for fn in list(self._listeners):
            try:
                fn(what)
            except Exception:  # noqa: BLE001
                log.exception("listener failed")

    # ------------------------------------------------------------- lifecycle
    async def connect(self, address: str, name: str = "") -> None:
        self.state = DeviceState(address=address, name=name)
        self.model = self.catalog.lookup(name=name) if name else None
        await self.link.open(address)
        self.state.connected = True
        self._emit("connection")
        await self.initial_sync()

    async def disconnect(self) -> None:
        await self.link.close()
        self.state.connected = False
        self._emit("connection")

    def _on_closed(self, err: Optional[BaseException]) -> None:
        self.state.connected = False
        self._emit("connection")

    # ------------------------------------------------------------- requests
    async def _get(self, cmd: int, payload: bytes = b"", timeout: float = 2.5) -> Optional[Packet]:
        if not self.state.supports(cmd):
            return None
        try:
            rsp = await self.link.request(cmd, payload, timeout)
        except asyncio.TimeoutError:
            log.info("timeout waiting for 0x%04x", cmd)
            return None
        except ConnectionError:
            return None
        if not P.status_ok(rsp.payload):
            log.info("0x%04x returned status %s", cmd, rsp.payload[:1].hex())
            return None
        return rsp

    async def initial_sync(self) -> None:
        """Mirror of the app's init burst (PollCommandManager j.java:386-421)."""
        rsp = await self._get(Cmd.GET_CAPABILITY)
        if rsp is not None:
            self.state.capabilities = P.parse_capability(rsp.payload)
            self.state.capability_known = True
        # Identify ourselves like the HeyMelody store app does (VID 0xFFFF), then the rest.
        await self._get(Cmd.GET_VID, b"\xff\xff")
        for coro in (self.refresh_pid(), self.register_notifications(),
                     self.refresh_battery(), self.refresh_versions(),
                     self.refresh_noise(), self.refresh_eq(), self.refresh_features(),
                     self.refresh_ear_status(), self.refresh_key_functions(),
                     self.refresh_extras()):
            try:
                await coro
            except Exception:  # noqa: BLE001
                log.exception("initial sync step failed")
        self._emit("all")

    async def register_notifications(self) -> None:
        """0x0200 -> [status][n][ids]; then 0x0205 [n][ids] (cap bit 22) or 0x0201 [id] each."""
        try:
            rsp = await self.link.request(GET_NOTIFY_CAPABILITY, b"", 2.5)
        except (asyncio.TimeoutError, ConnectionError):
            return
        p = rsp.payload
        if not P.status_ok(p) or len(p) < 2:
            return
        ids = list(p[2:2 + p[1]])
        if not ids:
            return
        if REGISTER_NOTIFY_MULTI in self.state.capabilities:
            await self.link.send(REGISTER_NOTIFY_MULTI, bytes([len(ids), *ids]))
        else:
            for i in ids:
                await self.link.send(REGISTER_NOTIFY, bytes([i]))

    async def refresh_battery(self) -> None:
        rsp = await self._get(Cmd.GET_BATTERY)
        if rsp:
            self._apply_battery(P.parse_battery(rsp.payload))

    async def refresh_pid(self) -> None:
        rsp = await self._get(Cmd.GET_PID)
        if rsp:
            self.state.pid = P.parse_pid(rsp.payload)
            m = self.catalog.lookup(pid=self.state.pid, name=self.state.name)
            if m is not None:
                self.model = m
        rsp = await self._get(Cmd.GET_COLOR)
        if rsp and len(rsp.payload) > 1:
            self.state.color = rsp.payload[1]
        rsp = await self._get(Cmd.GET_IDENTITY, bytes([6, 1, 2, 3, 4, 5, 6]))
        if rsp:
            self.state.identity = P.parse_identity(rsp.payload)
        self._emit("info")

    async def refresh_versions(self) -> None:
        rsp = await self._get(Cmd.GET_VERSION)
        if rsp:
            self.state.versions = P.parse_versions(rsp.payload)
            self._emit("info")

    async def refresh_noise(self) -> None:
        nr = self.state.noise
        for q in (P.NR_Q_SUPPORTED, P.NR_Q_CURRENT, P.NR_Q_SWITCH, P.NR_Q_INTELLIGENT):
            if q == P.NR_Q_CURRENT and nr.event_seen:
                continue  # an event already told us the logical mode; GET only knows the level
            rsp = await self._get(Cmd.GET_NOISE_REDUCTION, bytes([q, 1]))
            if rsp and not (q == P.NR_Q_CURRENT and nr.event_seen):
                P.parse_noise_response(rsp.payload, nr)
        self._emit("noise")

    async def refresh_eq(self) -> None:
        rsp = await self._get(Cmd.GET_EQ_MODE)
        if rsp:
            self.state.eq_mode = P.parse_eq_mode(rsp.payload)
        rsp = await self._get(Cmd.GET_ALL_EQ)
        if rsp:
            self.state.eq_presets = P.parse_all_eq(rsp.payload)
        rsp = await self._get(Cmd.GET_BASS_ENGINE)
        if rsp:
            self.state.bass = P.parse_bass_engine(rsp.payload)
        self._emit("eq")

    async def refresh_features(self) -> None:
        ids = P.feature_query_ids(self.model.function if self.model else {}, self.state.capabilities)
        rsp = await self._get(Cmd.GET_FEATURE_SWITCH, bytes([len(ids), *ids]))
        if rsp:
            self.state.features.update(P.parse_feature_switches(rsp.payload))
            self._emit("features")

    async def refresh_ear_status(self) -> None:
        rsp = await self._get(Cmd.GET_EAR_STATUS)
        if rsp:
            self._apply_ear(P.parse_ear_status(rsp.payload))

    async def refresh_key_functions(self) -> None:
        # HeyMelody sends [2][3][1]; the OPPO-ROM variant adds 0x02 -> [3][2][3][1] (j.java:1552-1574)
        rsp = await self._get(Cmd.GET_KEY_FUNCTIONS, bytes([2, 3, 1]))
        if rsp is None:
            rsp = await self._get(Cmd.GET_KEY_FUNCTIONS, bytes([3, 2, 3, 1]))
        if rsp:
            self.state.key_functions = P.parse_key_functions(rsp.payload)
            self._emit("keys")

    async def refresh_extras(self) -> None:
        rsp = await self._get(Cmd.GET_CODEC)
        if rsp and len(rsp.payload) > 1:
            self.state.codec = rsp.payload[1]
        rsp = await self._get(Cmd.GET_SPATIAL_TYPE)
        if rsp and len(rsp.payload) > 1:
            self.state.spatial_type = rsp.payload[1]
        rsp = await self._get(Cmd.GET_GAME_SOUND)
        if rsp:
            self.state.game_sound = P.parse_game_sound(rsp.payload)
        rsp = await self._get(Cmd.GET_MULTI_CONNECT)
        if rsp:
            self.state.multi_connect = P.parse_multi_connect(rsp.payload)
        self._emit("extras")

    # ------------------------------------------------------------- setters
    async def _set(self, cmd: int, payload: bytes) -> bool:
        try:
            rsp = await self.link.request(cmd, payload, 3.0)
        except (asyncio.TimeoutError, ConnectionError) as exc:
            log.warning("set 0x%04x failed: %s", cmd, exc)
            return False
        ok = P.status_ok(rsp.payload)
        if not ok:
            log.warning("set 0x%04x rejected, status=%s", cmd, rsp.payload[:1].hex())
        return ok

    async def set_noise_mode(self, index: int) -> bool:
        """Select an ANC mode by protocolIndex (parent -> device resumes its last level)."""
        nr = self.state.noise
        nr.event_seen = False
        ok = await self._set(Cmd.SET_NOISE_REDUCTION, P.encode_current_noise(index))
        if not ok:
            return False
        # No optimistic update: selecting a parent mode makes the earbuds resume a child level,
        # so the confirming event is the only reliable value. The device confirms with a 0x0204/03 event (it reports the logical mode, e.g. Smart=7).
        # Only fall back to a GET read-back (which reports the *effective* level) if none arrives.
        for _ in range(12):
            await asyncio.sleep(0.1)
            if nr.event_seen:
                return True
        rsp = await self._get(Cmd.GET_NOISE_REDUCTION, bytes([P.NR_Q_CURRENT, 1]))
        if rsp and not nr.event_seen:
            P.parse_noise_response(rsp.payload, nr)
            self._emit("noise")
        return True

    async def set_feature(self, feature_id: int, on: bool) -> bool:
        ok = await self._set(Cmd.SET_FEATURE_SWITCH, bytes([feature_id, 1 if on else 0]))
        if ok:
            self.state.features[feature_id] = on
            self._emit("features")
        return ok

    async def set_eq_mode(self, index: int) -> bool:
        custom = next((p for p in self.state.eq_presets if p.eq_id == index), None)
        builtin = self.model is not None and any(e.index == index for e in self.model.eq_modes)
        if custom is not None and not builtin:
            # Custom EQs are selected with 0x0418 action 2 (apply) + full band data, not 0x0406
            # (observed: 0x0406 [7] is ACKed but ignored on Nord Buds 3 Pro).
            return await self.apply_custom_eq(custom)
        ok = await self._set(Cmd.SET_EQ_MODE, bytes([index]))
        if ok:
            self.state.eq_mode = index
            for p in self.state.eq_presets:
                p.selected = p.eq_id == index
            self._emit("eq")
        return ok

    async def apply_custom_eq(self, preset: P.EqPreset, action: int = 2) -> bool:
        """0x0418: [action][min][max][eqId][nameLen][name][n] + n*(freq u16 LE, gain i8)."""
        ok = await self._set(Cmd.SET_CUSTOM_EQ, P.encode_custom_eq(preset, action))
        if ok and action == 2:
            self.state.eq_mode = preset.eq_id
            for p in self.state.eq_presets:
                p.selected = p.eq_id == preset.eq_id
            self._emit("eq")
        return ok

    async def add_custom_eq(self, name: str, freqs: list[int], gains: list[int],
                            min_db: int = -6, max_db: int = 6) -> Optional[int]:
        """0x0418 action 1; the device answers [status, newEqId]. Returns the new id."""
        preset = P.EqPreset(0, name, False, min_db, max_db, list(freqs), list(gains))
        try:
            rsp = await self.link.request(Cmd.SET_CUSTOM_EQ, P.encode_custom_eq(preset, 1), 3.0)
        except (asyncio.TimeoutError, ConnectionError):
            return None
        if not P.status_ok(rsp.payload):
            return None
        await self.refresh_eq()
        return rsp.payload[1] if len(rsp.payload) > 1 else None

    async def update_custom_eq(self, preset: P.EqPreset) -> bool:
        """0x0418 action 2 = save + apply."""
        ok = await self.apply_custom_eq(preset, 2)
        await self.refresh_eq()
        return ok

    async def delete_custom_eq(self, preset: P.EqPreset) -> bool:
        ok = await self._set(Cmd.SET_CUSTOM_EQ, P.encode_custom_eq(preset, 3))
        await self.refresh_eq()
        return ok

    async def set_noise_cycle(self, mask: int, noise_type: int = 1) -> bool:
        """0x0404 action 2: which modes the 'touch and hold' gesture cycles through
        (NoiseReductionInfo.getData: [2][type][value LE, minimal length])."""
        n = max(1, (mask.bit_length() + 7) // 8)
        ok = await self._set(Cmd.SET_NOISE_REDUCTION, bytes([2, noise_type]) + mask.to_bytes(n, "little"))
        if ok:
            self.state.noise.switch_mask = mask
            self._emit("noise")
        return ok

    async def start_fit_test(self) -> bool:
        self.state.fit = {}
        ok = await self._set(Cmd.SET_FIT_TEST, b"\x01")
        self.state.fit_running = ok
        self._emit("fit")
        return ok

    async def stop_fit_test(self) -> bool:
        self.state.fit_running = False
        self._emit("fit")
        return await self._set(Cmd.SET_FIT_TEST, b"\x00")

    async def set_bass(self, value: int) -> bool:
        if not self.state.bass:
            return False
        mn, mx, _ = self.state.bass
        value = max(mn, min(mx, value))
        ok = await self._set(Cmd.SET_BASS_ENGINE, bytes([mn & 0xFF, mx & 0xFF, value & 0xFF]))
        if ok:
            self.state.bass = (mn, mx, value)
            self._emit("eq")
        return ok

    async def set_spatial(self, mode: int) -> bool:
        ok = await self._set(Cmd.SET_HEADSET_SPATIAL, bytes([mode]))
        if ok:
            self.state.spatial_type = mode
            self._emit("extras")
        return ok

    async def set_key_function(self, side: int, button: int, gesture: int, function: int) -> bool:
        ok = await self._set(Cmd.SET_KEY_FUNCTIONS, bytes([1, side, button, gesture, function]))
        await self.refresh_key_functions()
        return ok

    async def find_earbuds(self, on: bool) -> bool:
        ok = await self._set(Cmd.SET_FIND_MODE, bytes([1 if on else 0]))
        if ok:
            self.state.finding = on
            self._emit("find")
        return ok

    # ------------------------------------------------------------ inbound
    def _apply_battery(self, items: list[P.Battery]) -> None:
        for b in items:
            self.state.battery[b.side] = b
        self._emit("battery")

    def _apply_ear(self, items: list[P.EarStatus]) -> None:
        for e in items:
            self.state.ear[e.side] = e
        self._emit("ear")

    def _on_packet(self, pkt: Packet) -> None:
        if pkt.is_response and pkt.base_cmd != 0x0202:
            return
        asyncio.get_event_loop().create_task(self._handle_notification(pkt))

    async def _handle_notification(self, pkt: Packet) -> None:
        from .notifications import handle_notification  # late import: filled in from RE notes
        await handle_notification(self, pkt)
