"""Link-layer framing and packet codec for the OPPO/OnePlus "Melody" SPP protocol.

Reverse engineered from HeyMelody v117.8.0:
  * Packet (inner)        p232p8/a.java, p232p8/b.java
      [cmd u16 LE][seq u8][len u16 LE][payload ...]
      Responses carry ``cmd | 0x8000`` and echo the request's seq.
  * Link frame ("OPOv1")  F8/b.java (encode), G8/b.java (decode), A8/c.java (stream read)
      0xAA | varint(N) | flag | 0x00 | [fsn] | data
      N      = number of bytes following the varint
      flag   = 0 single frame, 1 first slice, 2 middle slice, 3 last slice
      fsn    = frame sequence number, present only when flag != 0
      varint = little-endian base-128 (7 bits per byte, MSB = continuation)
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

SOF = 0xAA
RESPONSE_BIT = 0x8000
DEFAULT_MAX_FRAME = 660  # G8/b.java: f2403u default for SPP devices


# --------------------------------------------------------------------------- #
# Inner packet
# --------------------------------------------------------------------------- #
@dataclass
class Packet:
    cmd: int
    seq: int
    payload: bytes = b""

    @property
    def is_response(self) -> bool:
        return bool(self.cmd & RESPONSE_BIT)

    @property
    def base_cmd(self) -> int:
        return self.cmd & 0x7FFF

    def encode(self) -> bytes:
        return struct.pack("<HBH", self.cmd & 0xFFFF, self.seq & 0xFF, len(self.payload)) + bytes(self.payload)

    @classmethod
    def decode(cls, data: bytes) -> "Packet":
        if len(data) < 5:
            raise ValueError(f"packet too short: {data.hex()}")
        cmd, seq, length = struct.unpack_from("<HBH", data, 0)
        body = bytes(data[5:])
        if length < len(body):  # p8/a.java keeps the declared length but copies the rest
            body = body[:length]
        return cls(cmd, seq, body)

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        kind = "RSP" if self.is_response else "CMD"
        return f"<{kind} 0x{self.base_cmd:04x} seq={self.seq} {self.payload.hex(' ')}>"


# --------------------------------------------------------------------------- #
# Link layer
# --------------------------------------------------------------------------- #
def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def encode_frames(packet_bytes: bytes, max_frame: int = DEFAULT_MAX_FRAME) -> list[bytes]:
    """Wrap one encoded packet into one or more link frames (F8/b.java getFrameList)."""
    frames: list[bytes] = []
    remaining = len(packet_bytes)
    offset = 0
    index = 0
    while remaining > 0:
        len_size = 2 if (max_frame > 129 and remaining > (124 if index else 125)) else 1
        cap = max_frame - len_size  # i17
        if index == 0 and remaining <= cap - 3:
            flag, chunk, sliced = 0, remaining, False
        elif index == 0:
            flag, chunk, sliced = 1, cap - 4, True
        else:
            sliced = True
            if remaining <= cap - 4:
                flag, chunk = 3, remaining
            else:
                flag, chunk = 2, cap - 4
        data = packet_bytes[offset: offset + chunk]
        body = bytes([flag, 0x00]) + (bytes([index & 0xFF]) if sliced else b"") + data
        frames.append(bytes([SOF]) + _varint(len(body)) + body)
        offset += chunk
        remaining -= chunk
        index += 1
    if not frames:  # empty packet - never happens (header is 5 bytes) but keep symmetric
        frames.append(bytes([SOF, 0x02, 0x00, 0x00]))
    return frames


@dataclass
class FrameDecoder:
    """Incremental stream decoder: feed raw RFCOMM bytes, get complete packets."""

    _buf: bytearray = field(default_factory=bytearray)
    _slices: bytearray = field(default_factory=bytearray)
    _in_slice: bool = False

    def feed(self, data: bytes) -> list[Packet]:
        self._buf += data
        packets: list[Packet] = []
        while True:
            # resync to start-of-frame
            start = self._buf.find(SOF)
            if start < 0:
                self._buf.clear()
                break
            if start:
                del self._buf[:start]
            # varint length
            length = 0
            shift = 0
            pos = 1
            complete = False
            while pos < len(self._buf) and pos <= 3:
                b = self._buf[pos]
                length |= (b & 0x7F) << shift
                pos += 1
                if not b & 0x80:
                    complete = True
                    break
                shift += 7
            if not complete:
                if pos > 3:  # corrupt length -> drop SOF and resync
                    del self._buf[:1]
                    continue
                break  # need more bytes
            total = pos + length
            if len(self._buf) < total:
                break
            frame = bytes(self._buf[pos:total])
            del self._buf[:total]
            if len(frame) < 2:
                continue
            flag = frame[0] & 0x03
            if flag == 0:
                body = frame[2:]
                self._emit(body, packets)
            else:
                body = frame[3:]
                if flag == 1:
                    self._slices = bytearray(body)
                    self._in_slice = True
                elif self._in_slice:
                    self._slices += body
                    if flag == 3:
                        self._in_slice = False
                        self._emit(bytes(self._slices), packets)
                        self._slices.clear()
        return packets

    @staticmethod
    def _emit(body: bytes, out: list[Packet]) -> None:
        try:
            out.append(Packet.decode(body))
        except ValueError:
            pass


class SeqCounter:
    """Per-device rolling sequence number 0..255 (p232p8/b.java)."""

    def __init__(self) -> None:
        self._n = 0

    def next(self) -> int:
        n = self._n
        self._n = n + 1 if n + 1 <= 255 else 0
        return n
