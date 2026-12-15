"""Command ids, capability map and payload parsers for the Melody protocol.

See ../../docs/protocol-*.md for the reverse-engineering notes (file:line citations into
the decompiled HeyMelody v117.8.0 sources).
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Optional

# --------------------------------------------------------------------------- #
# Device / side ids (Aa/q.java, J8/d.java, KeyFunctionInfo)
# --------------------------------------------------------------------------- #
LEFT, RIGHT, CASE, BOTH = 1, 2, 3, 4


class Cmd:
    # ---- GET (0x01xx) -> response 0x81xx, payload[0] = status (0 == OK)
    GET_CAPABILITY = 0x0100
    GET_MTU = 0x0101
    GET_VID = 0x0102
    GET_PID = 0x0103
    GET_PROTOCOL_VERSION = 0x0104
    GET_VERSION = 0x0105
    GET_BATTERY = 0x0106
    GET_UPGRADE_CAP = 0x0107
    GET_KEY_FUNCTIONS = 0x0108
    GET_EAR_STATUS = 0x0109
    GET_COLOR = 0x010B
    GET_NOISE_REDUCTION = 0x010C
    GET_FEATURE_SWITCH = 0x010D
    GET_EQ_MODE = 0x010F
    GET_MULTI_CONNECT = 0x0112
    GET_CODEC = 0x0114
    GET_IDENTITY = 0x0117
    GET_ALL_EQ = 0x0122
    GET_CODEC_LIST = 0x0123
    GET_BASS_ENGINE = 0x0124
    GET_SPATIAL_TYPE = 0x012A
    GET_GAME_SOUND = 0x012B
    GET_VOLUME_INFO = 0x0130
    GET_TAP_LEVEL = 0x0133
    GET_HEAD_MOTION = 0x0134
    GET_LE_BR_STATE = 0x0136

    # ---- SET (0x04xx) -> response 0x84xx, payload[0] = status (0 == OK)
    SET_FIND_MODE = 0x0400
    SET_KEY_FUNCTIONS = 0x0401
    DEVICE_FREE_MUSIC = 0x0402     # sent BY the device, app acks [0]
    SET_FEATURE_SWITCH = 0x0403
    SET_NOISE_REDUCTION = 0x0404
    SET_FIT_TEST = 0x0405
    SET_EQ_MODE = 0x0406
    SET_CUSTOM_EQ = 0x0418
    SET_BASS_ENGINE = 0x041B
    SET_SPATIAL_AUDIO = 0x041E
    SET_DEVICE_MODEL = 0x041F
    SET_GAME_STATUS = 0x0420
    SET_HEADSET_SPATIAL = 0x0422
    SET_GAME_SOUND = 0x0423
    SET_TAP_LEVEL = 0x042D
    SET_MULTI_CONNECT_OP = 0x0429


# Sub-queries of GET_NOISE_REDUCTION (j.java:539-580)
NR_Q_CURRENT, NR_Q_SWITCH, NR_Q_SUPPORTED, NR_Q_INTELLIGENT = 1, 2, 3, 4

# Commands the app always treats as supported (p024b8/a.java:22)
ALWAYS_SUPPORTED = {256, 257, 258, 259, 260, 262, 267, 269, 3840, 3843, 3844}

# capability bit -> command ids it enables (p024b8/a.java:13)
CAPABILITY_BITS: dict[int, tuple[int, ...]] = {
    0: (261,), 1: (262,), 2: (263,), 3: (264, 1025, 1046), 4: (265,), 5: (1024,), 6: (1026,),
    7: (1027,), 8: (268, 1028), 9: (1029,), 10: (1030, 271), 11: (1031,), 13: (1032,),
    14: (1033,), 17: (276,), 19: (1038, 1037, 277, 278), 20: (1039,), 21: (1040, 281),
    22: (517,), 23: (3840,), 25: (280, 1041), 26: (282, 1042), 27: (284, 1043), 29: (274, 1035),
    30: (286, 287, 1045), 31: (1037,), 33: (289, 1047), 34: (290, 1048), 35: (1049,),
    36: (285, 1044), 37: (291, 1050), 38: (292, 1051), 39: (293, 1052, 295, 1053, 1055),
    40: (1057, 35, 36, 34, 294, 297), 41: (61185,), 42: (61186,), 43: (61187, 1054),
    44: (1056,), 45: (28,), 47: (1058, 298), 48: (61188,), 49: (1059, 299), 51: (1060,),
    52: (61190,), 55: (1061, 302, 1062), 56: (303,), 57: (1063, 304), 58: (305, 1064),
    59: (1065, 306), 60: (20,), 61: (1069, 307), 62: (1070,), 63: (61191,),
    64: (61192, 310, 1075), 65: (61193,), 66: (1073, 308), 67: (1074, 309, 1077), 68: (279,),
}

def feature_query_ids(f: dict, capabilities: set[int]) -> list[int]:
    """Feature-switch ids to request with GET 0x010D - port of PollCommandManager.m()
    (commands/j.java:1356-1477). ``f`` is the model's whitelist ``function`` block."""
    def on(k: str) -> bool:
        return f.get(k) == 1

    ids = [5]
    checks = [
        (f.get("wearDetection") in (1, 2), 4),
        (on("hearingEnhancement") or on("hearingEnhancementNew"), 11),
        (on("personalNoise") or (f.get("personalNoiseCompat") or {}).get("personalNoise") == 1, 12),
        (on("clickTakePic") or on("clickTakePicNew"), 13),
        ((f.get("zenMode") or 0) > 0, 15),
        (f.get("multiDevicesConnect") in (1, 2), 17),
        (on("vocalEnhance"), 9),
        (on("headSetSoundRecord"), 19),
        (f.get("highToneQuality") in (1, 2), 24),
        (on("longPowerMode"), 23),
        (on("smartCall"), 21),
        (on("deviceLostRemind"), 22),
        (f.get("voiceWake") in (1, 3), 20),
        (f.get("voiceCommand") in (1, 2), 25),
        (on("gameMode") or f.get("gameModeList") is not None, 6),
        (f.get("spatialTypes") is not None, 27),
        (on("bassEngineSupport"), 29),
        (on("controlAutoVolumeSupport"), 28),
        (on("collectLogs"), 30),
        (bool(f.get("gameEqPkgList")), 33),
    ]
    ids += [fid for cond, fid in checks if cond]
    if f.get("spineHealth") in (1, 2):
        ids += [34, 35, 36] + ([60] if f.get("spineHealth") == 2 else [])
    if f.get("gameSoundList") or 1059 in capabilities:
        ids += [39, 40]
    ids += [fid for key, fid in (("adaptiveVolume", 48), ("adaptiveEar", 49), ("speechPerception", 50),
                                  ("meetingAssistant", 52), ("longPressVolume", 53), ("swiftPair", 55),
                                  ("hearingOptimize", 56), ("incomingCallControl", 57), ("headMotion", 59))
            if on(key)]
    if f.get("gmnVoiceAssist") in (1, 2):
        ids.append(61)
    if on("sleepDetection"):
        ids.append(58)
    return ids


# --------------------------------------------------------------------------- #
# Parsed state containers
# --------------------------------------------------------------------------- #
@dataclass
class Battery:
    side: int
    level: int
    charging: bool


@dataclass
class EarStatus:
    side: int
    in_case: bool
    in_ear: bool
    lid_open: bool


@dataclass
class KeyFunction:
    side: int
    button: int
    action: int
    function: int


@dataclass
class EqPreset:
    eq_id: int
    name: str
    selected: bool
    min_db: int
    max_db: int
    freqs: list[int] = field(default_factory=list)
    gains: list[int] = field(default_factory=list)


@dataclass
class NoiseState:
    supported_mask: int = 0
    current_index: Optional[int] = None  # protocolIndex of the active mode (first set bit)
    current_type: int = 1                 # CurrentNoiseModeInfo.mType
    current_raw: bytes = b""
    switch_mask: Optional[int] = None    # long-press cycle mask
    smart_level: Optional[int] = None    # level picked by Smart/intelligent ANC (sub-query 4)
    event_seen: bool = False             # set when a 0x0204/03 event updated current_index


@dataclass
class MultiConnectEntry:
    address: str
    name: str
    state: int
    is_current: bool
    is_main_audio: bool
    is_audio_active: bool


# --------------------------------------------------------------------------- #
# Parsers  (all take the payload *after* the status byte stripping is decided
# by the caller; helpers below accept the full payload incl. status at [0])
# --------------------------------------------------------------------------- #
def status_ok(payload: bytes) -> bool:
    return len(payload) > 0 and payload[0] == 0


def parse_capability(payload: bytes) -> set[int]:
    cmds = set(ALWAYS_SUPPORTED)
    bitmap = payload[1:]
    for i in range(min(len(bitmap) * 8, 69)):
        if bitmap[i // 8] >> (i % 8) & 1:
            cmds.update(CAPABILITY_BITS.get(i, ()))
    return cmds


def parse_battery(payload: bytes, offset: int = 1) -> list[Battery]:
    out = []
    if len(payload) <= offset:
        return out
    n = payload[offset]
    p = offset + 1
    for _ in range(n):
        if p + 2 > len(payload):
            break
        side, b = payload[p], payload[p + 1]
        out.append(Battery(side, min(100, b & 0x7F), bool(b & 0x80)))
        p += 2
    return out


def parse_ear_status(payload: bytes, offset: int = 1) -> list[EarStatus]:
    out = []
    if len(payload) <= offset:
        return out
    n = payload[offset]
    p = offset + 1
    for _ in range(n):
        if p + 2 > len(payload):
            break
        side, f = payload[p], payload[p + 1]
        out.append(EarStatus(side, in_case=not (f & 1), in_ear=bool(f & 2), lid_open=bool(f & 4)))
        p += 2
    return out


def parse_versions(payload: bytes, offset: int = 1) -> dict[int, dict[int, str]]:
    """-> {side: {type: version}}; type 2 is the firmware version."""
    out: dict[int, dict[int, str]] = {}
    if len(payload) <= offset + 1:
        return out
    text = payload[offset + 1:].decode("utf-8", "replace")
    tok = text.split(",")
    for i in range(0, len(tok) - 2, 3):
        try:
            side, typ, ver = int(tok[i]), int(tok[i + 1]), tok[i + 2].strip().strip("\x00")
        except ValueError:
            continue
        out.setdefault(side, {})[typ] = ver
    return out


def parse_key_functions(payload: bytes, offset: int = 1) -> list[KeyFunction]:
    out = []
    if len(payload) <= offset:
        return out
    n = payload[offset]
    p = offset + 1
    for _ in range(n):
        if p + 4 > len(payload):
            break
        out.append(KeyFunction(*payload[p:p + 4]))
        p += 4
    return out


def parse_feature_switches(payload: bytes, offset: int = 1) -> dict[int, Optional[bool]]:
    out: dict[int, Optional[bool]] = {}
    if len(payload) <= offset:
        return out
    n = payload[offset]
    p = offset + 1
    for _ in range(n):
        if p + 2 > len(payload):
            break
        fid, st = payload[p], payload[p + 1]
        p += 2
        if fid == 0:  # firmware echoes the requested count and zero-pads unknown ids
            continue
        out[fid] = True if st == 1 else False if st == 0 else None
    return out


def _le_value(data: bytes) -> int:
    return int.from_bytes(data[:4], "little") if data else 0


def first_bit(mask: int) -> Optional[int]:
    if mask <= 0:
        return None
    return (mask & -mask).bit_length() - 1


def parse_noise_response(payload: bytes, nr: NoiseState) -> Optional[int]:
    """Handle a 0x810C response; returns the sub-query type it answered."""
    if len(payload) < 3:
        return None
    q = payload[1]
    if q == NR_Q_CURRENT:
        apply_current_noise(payload[2:], nr)
    elif q == NR_Q_SUPPORTED:
        nr.supported_mask = _le_value(payload[3:7])
    elif q == NR_Q_SWITCH:
        if payload[2] in (1, 3):  # both / left variant
            nr.switch_mask = _le_value(payload[3:7])
    elif q == NR_Q_INTELLIGENT:
        apply_intelligent_noise(payload[2:], nr)
    return q


def apply_intelligent_noise(data: bytes, nr: NoiseState) -> None:
    """IntelligentNoiseModeInfo: [mType][bitmask...] - the level Smart ANC is currently using."""
    if len(data) >= 2 and data[0] == 1:
        nr.smart_level = first_bit(int.from_bytes(data[1:], "little"))


def apply_current_noise(data: bytes, nr: NoiseState) -> None:
    """data = [mType][bitmask... | level]  (CurrentNoiseModeInfo(2, b))."""
    if not data:
        return
    nr.current_type = data[0]
    nr.current_raw = bytes(data)
    if data[0] in (1, 5):
        nr.current_index = first_bit(int.from_bytes(data[1:], "little"))


def encode_current_noise(index: int, mtype: int = 1) -> bytes:
    """Payload for SET 0x0404 (CurrentNoiseModeInfo.getData): [1][mType][bitmask...].

    The app's default 8-entry mode array serialises to a single mask byte: ``01 01 (1<<idx)``.
    """
    mask = (1 << index).to_bytes((index // 8) + 1, "little")
    return bytes([1, mtype]) + mask


def parse_eq_mode(payload: bytes) -> Optional[int]:
    return payload[1] if len(payload) > 1 else None


def parse_all_eq(payload: bytes, offset: int = 1) -> list[EqPreset]:
    out: list[EqPreset] = []
    if len(payload) <= offset:
        return out
    n = payload[offset]
    p = offset + 1
    try:
        for _ in range(n):
            sel, mn, mx, eid, nlen = payload[p], struct.unpack_from("b", payload, p + 1)[0], \
                struct.unpack_from("b", payload, p + 2)[0], payload[p + 3], payload[p + 4]
            p += 5
            name = payload[p:p + nlen].decode("utf-8", "replace")
            p += nlen
            nb = payload[p]
            p += 1
            freqs, gains = [], []
            for _ in range(nb):
                f, g = struct.unpack_from("<Hb", payload, p)
                freqs.append(f)
                gains.append(g)
                p += 3
            out.append(EqPreset(eid, name, bool(sel), mn, mx, freqs, gains))
    except (IndexError, struct.error):
        pass
    return out


def encode_custom_eq(p: EqPreset, action: int = 2) -> bytes:
    """SET 0x0418 payload (HeadsetCoreService.java:2220-2268). action 1=add 2=apply/update 3=delete."""
    name = p.name.encode("utf-8")
    out = bytearray([action, p.min_db & 0xFF, p.max_db & 0xFF, p.eq_id & 0xFF, len(name)])
    out += name
    out.append(len(p.freqs))
    for f, g in zip(p.freqs, p.gains):
        out += struct.pack("<Hb", f, g)
    return bytes(out)


def parse_bass_engine(payload: bytes) -> Optional[tuple[int, int, int]]:
    if len(payload) < 4:
        return None
    return struct.unpack_from("bbb", payload, 1)


def parse_game_sound(payload: bytes) -> Optional[tuple[int, list[int]]]:
    if len(payload) < 3:
        return None
    sel, n = struct.unpack_from("b", payload, 1)[0], payload[2]
    return sel, list(struct.unpack_from(f"{n}b", payload, 3)) if len(payload) >= 3 + n else []


def parse_multi_connect(payload: bytes, offset: int = 1) -> list[MultiConnectEntry]:
    out: list[MultiConnectEntry] = []
    if len(payload) <= offset:
        return out
    n = payload[offset]
    p = offset + 1
    try:
        for _ in range(n):
            mac = ":".join(f"{b:02X}" for b in reversed(payload[p:p + 6]))
            ln = payload[p + 6]
            state, flags, nlen = payload[p + 7], payload[p + 8], payload[p + 9]
            name = payload[p + 10:p + 10 + nlen].decode("utf-8", "replace").rstrip("\x00")
            if mac != "00:00:00:00:00:00":
                out.append(MultiConnectEntry(mac, name, state, bool(flags & 1), bool(flags & 2), bool(flags & 4)))
            p = p + 7 + ln
    except IndexError:
        pass
    return out


def parse_identity(payload: bytes, offset: int = 1) -> dict[int, bytes]:
    out: dict[int, bytes] = {}
    if len(payload) <= offset:
        return out
    n = payload[offset]
    p = offset + 1
    for _ in range(n):
        if p + 3 > len(payload):
            break
        typ = payload[p]
        ln = int.from_bytes(payload[p + 1:p + 3], "little")
        out[typ] = bytes(payload[p + 3:p + 3 + ln]).rstrip(b"\x00")
        p += 3 + ln
    return out


def parse_pid(payload: bytes) -> Optional[int]:
    if len(payload) < 4:
        return None
    return int.from_bytes(payload[1:4], "little")
