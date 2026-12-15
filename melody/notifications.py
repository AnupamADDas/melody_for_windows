"""Device -> host traffic: unsolicited events (0x0204 / 0x8202), pushes (0x05xx) and requests.

Reverse-engineering notes: docs/protocol-notifications-handshake.md (NotificationCommandManager
commands/h.java and HeadsetCoreService.n0 dispatch).
"""
from __future__ import annotations

import logging
import struct
import time
from typing import TYPE_CHECKING

from . import protocol as P
from .framing import Packet

if TYPE_CHECKING:  # pragma: no cover
    from .device import MelodyDevice

log = logging.getLogger(__name__)

NOTIFY_EVENT = 0x0204            # device -> app event
NOTIFY_EVENT_RSP_FORM = 0x0202   # seen as 0x8202 [status][event...]
GET_NOTIFY_CAPABILITY = 0x0200
REGISTER_NOTIFY = 0x0201
REGISTER_NOTIFY_MULTI = 0x0205

EV_BATTERY, EV_EAR_STATUS, EV_NOISE, EV_FIT, EV_GAME_MODE, EV_MULTI_CONNECT = 0x01, 0x02, 0x03, 0x04, 0x05, 0x06
EV_KEY = 0xF1
ACKED_EVENTS = {0xF2, 0xF4}


async def handle_notification(dev: "MelodyDevice", pkt: Packet) -> None:
    group = pkt.cmd & 0x7F00
    if pkt.is_response:
        if pkt.base_cmd == NOTIFY_EVENT_RSP_FORM and P.status_ok(pkt.payload):
            _apply_event(dev, pkt.payload[1:])
        return
    if pkt.cmd == NOTIFY_EVENT:
        ev = pkt.payload[0] if pkt.payload else -1
        _apply_event(dev, pkt.payload)
        if ev in ACKED_EVENTS:
            await dev.link.respond(pkt, bytes([0, ev]))
        return
    if group == 0x0500:
        await _handle_push(dev, pkt)
        return
    if pkt.cmd == P.Cmd.DEVICE_FREE_MUSIC:
        await dev.link.respond(pkt, b"\x00")
        return
    if group in (0x0100, 0x0200, 0x0300, 0x0400, 0x0F00):
        log.debug("ignoring device packet %r", pkt)
        return
    # Unknown group & not a response: app answers [0x01] (HeadsetCoreService.java:3697)
    await dev.link.respond(pkt, b"\x01")


def _apply_event(dev: "MelodyDevice", data: bytes) -> None:
    if not data:
        return
    ev, body = data[0], data[1:]
    st = dev.state
    if ev == EV_BATTERY:
        dev._apply_battery(P.parse_battery(body, 0))
    elif ev == EV_EAR_STATUS:
        dev._apply_ear(P.parse_ear_status(body, 0))
    elif ev == EV_NOISE and body:
        # Observed on Nord Buds 3 Pro: in Smart ANC the device pushes `03 01 01 80` (mode 7) and
        # `03 04 01 40` (auto level 6) every ~3 s, while GET 0x010C/01 returns the *effective* level.
        sub = body[0]
        if sub == 1:
            P.apply_current_noise(body[1:], st.noise)
            st.noise.event_seen = True
        elif sub == 2 and len(body) >= 3:
            if body[1] in (1, 3):
                st.noise.switch_mask = int.from_bytes(body[2:6], "little")
        elif sub == 4:
            P.apply_intelligent_noise(body[1:], st.noise)
        dev._emit("noise")
    elif ev == EV_FIT and len(body) >= 4:
        # [devType][status][devType][status]  (CompactnessDetectionInfo); 1 good, 0 average, 6 poor
        for i in range(0, len(body) - 1, 2):
            st.fit[body[i]] = body[i + 1]
        st.fit_running = False
        dev._emit("fit")
    elif ev == EV_GAME_MODE and body:
        on = bool(body[0])
        for fid in (6, 40):
            if fid in st.features:
                st.features[fid] = on
        dev._emit("features")
    elif ev == EV_MULTI_CONNECT:
        st.multi_connect = P.parse_multi_connect(body, 0)
        dev._emit("extras")
    elif ev == EV_KEY and len(body) >= 4:
        dev._emit(f"key:{body[0]}:{body[2]}:{body[3]}")
    else:
        log.debug("unhandled event 0x%02x %s", ev, body.hex(" "))


async def _handle_push(dev: "MelodyDevice", pkt: Packet) -> None:
    st = dev.state
    c, d = pkt.cmd, pkt.payload
    if c == 0x0500:  # UTC time request (HeadsetCoreService.java:3276-3310)
        reply = b"\x00" + struct.pack("<I", int(time.time()))
        if dev.model is not None and dev.model.has("utcTimeZone"):
            offset = -time.altzone if (time.daylight and time.localtime().tm_isdst) else -time.timezone
            reply += struct.pack("<i", offset)
        await dev.link.respond(pkt, reply)
    elif c == 0x0503:  # feature switch sync [n][(type,status)...]
        st.features.update(P.parse_feature_switches(d, 0))
        dev._emit("features")
    elif c == 0x0504 and d:  # EQ mode changed
        st.eq_mode = d[0]
        dev._emit("eq")
    elif c == 0x0506:
        st.eq_presets = P.parse_all_eq(b"\x00" + d)
        dev._emit("eq")
    elif c == 0x0508 and len(d) >= 3:
        st.bass = struct.unpack_from("bbb", d, 0)
        dev._emit("eq")
    elif c == 0x050C:
        await dev.link.respond(pkt, b"\x00\x01\x01")
    elif c == 0x051C:
        await dev.link.respond(pkt, b"\x00\x00\x00")
    elif c == 0x051D:
        await dev.link.respond(pkt, b"\x00")
    else:
        log.debug("unhandled push %r", pkt)
