"""Simulated OnePlus Nord Buds 3 Pro built from payloads captured on real hardware."""
from __future__ import annotations

import struct

from melody.framing import FrameDecoder, Packet, encode_frames

VERSIONS = b"1,1,111,1,2,155,1,3,155,2,1,111,2,2,155,2,3,155,3,1,111,3,2,100,3,3,100"


def _eq(eid, name, gains):
    n = name.encode()
    out = bytes([0, 0xFA, 6, eid, len(n)]) + n + bytes([6])
    for f, g in zip([62, 250, 1000, 4000, 8000, 16000], gains):
        out += struct.pack("<Hb", f, g)
    return out


class FakeNord:
    def __init__(self, link) -> None:
        self.link = link
        self.dec = FrameDecoder()
        self.anc = 7
        self.cycle = 0x03
        self.eq = 3
        self.features = {4: 0, 6: 0, 9: 0, 17: 1, 24: 0, 27: 0, 29: 1, 33: 1}
        self.keys = [(2, 1, 1, 1), (2, 1, 2, 6), (2, 1, 3, 17), (2, 1, 4, 8), (2, 1, 6, 11),
                     (1, 1, 1, 1), (1, 1, 2, 5), (1, 1, 3, 17), (1, 1, 4, 8), (1, 1, 6, 12)]
        self.custom = {7: ("Custom1", [0, 1, 1, 1, 1, 2]), 8: ("Custom2", [1, 1, 0, 0, 1, 2])}
        self.bass = -4

    def push(self, pkt: Packet) -> None:
        raw = b"".join(encode_frames(pkt.encode()))
        self.link._on_data(raw)

    async def write(self, data: bytes) -> None:
        for p in self.dec.feed(data):
            body = self.answer(p)
            if body is not None:
                self.push(Packet(p.cmd | 0x8000, p.seq, body))
            if p.cmd == 0x0404 and p.payload[:1] == b"\x01":
                self.push(Packet(0x0204, 99, bytes([3, 1, 1]) + (1 << self.anc).to_bytes(2, "little")))
                if self.anc == 7:
                    self.push(Packet(0x0204, 99, bytes([3, 4, 1, 0x40])))

    def answer(self, p: Packet):
        c, d = p.cmd, p.payload
        if c == 0x0100:
            return bytes.fromhex("00ff2752eec714")
        if c == 0x0102:
            return b"\x00\xff\xff"
        if c == 0x0103:
            return bytes.fromhex("00144406")
        if c == 0x010B:
            return b"\x00\x01"
        if c == 0x0200:
            return bytes.fromhex("00020201")
        if c == 0x0106:
            return bytes.fromhex("0003016402e40332")
        if c == 0x0105:
            return b"\x00\x09" + VERSIONS
        if c == 0x010C:
            q = d[0]
            if q == 3:
                return bytes.fromhex("0003010f")
            if q == 1:
                return bytes([0, 1, 1]) + (1 << (6 if self.anc == 7 else self.anc)).to_bytes(2, "little")
            if q == 2:
                return bytes([0, 2, 1, self.cycle])
            if q == 4:
                return bytes.fromhex("00040140")
        if c == 0x010D:
            body = b"".join(bytes([k, v]) for k, v in self.features.items())
            return bytes([0, 19]) + body + bytes(2 * (19 - len(self.features)))
        if c == 0x0109:
            return bytes.fromhex("0003010302030304")
        if c == 0x0108:
            return bytes([0, len(self.keys)]) + b"".join(bytes(k) for k in self.keys)
        if c == 0x010F:
            return bytes([0, self.eq])
        if c == 0x0122:
            return bytes([0, len(self.custom)]) + b"".join(
                _eq(i, n, g)[:0] + bytes([1 if i == self.eq else 0]) + _eq(i, n, g)[1:] for i, (n, g) in self.custom.items())
        if c == 0x0124:
            return struct.pack("<Bbbb", 0, -10, 10, self.bass)
        if c == 0x0114:
            return b"\x00\x01"
        if c == 0x0112:
            entries = [("My-PC", 2, 1), ("My Phone", 2, 0), ("Old Phone", 0, 0)]
            out = bytes([0, len(entries)])
            for i, (name, state, flags) in enumerate(entries):
                n = name.encode()
                out += bytes([i + 1, 2, 3, 4, 5, 6, len(n) + 3, state, flags, len(n)]) + n
            return out
        if c == 0x0404:
            if d[0] == 1:
                self.anc = int.from_bytes(d[2:], "little").bit_length() - 1
            else:
                self.cycle = int.from_bytes(d[2:], "little")
            return b"\x00"
        if c == 0x0403:
            self.features[d[0]] = d[1]
            return b"\x00"
        if c == 0x0406:
            self.eq = d[0]
            return b"\x00"
        if c == 0x0418:
            action, eid = d[0], d[3]
            name = d[5:5 + d[4]].decode()
            if action == 1:
                eid = max(self.custom) + 1
                self.custom[eid] = (name, [0] * 6)
            elif action == 3:
                self.custom.pop(eid, None)
            else:
                self.eq = eid
            return bytes([0, eid])
        if c == 0x041B:
            self.bass = struct.unpack("b", d[2:3])[0]
            return b"\x00"
        if c in (0x0401, 0x0400, 0x0405):
            if c == 0x0401:
                n = d[0]
                for i in range(n):
                    rec = tuple(d[1 + 4 * i: 5 + 4 * i])
                    self.keys = [k for k in self.keys if k[:3] != rec[:3]] + [rec]
            return b"\x00"
        if c in (0x0201, 0x0205):
            return None
        return b"\x05"
