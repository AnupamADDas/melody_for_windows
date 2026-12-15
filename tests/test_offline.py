"""Offline simulation: a fake Nord Buds 3 Pro answering the real framing/packet layer."""
import asyncio
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from melody.device import MelodyDevice  # noqa: E402
from melody.framing import FrameDecoder, Packet, encode_frames  # noqa: E402


class FakeEarbuds:
    def __init__(self, link):
        self.link = link
        self.dec = FrameDecoder()
        self.anc_index = 7
        self.sent = []

    def frames(self, pkt):
        return b"".join(encode_frames(pkt.encode()))

    async def write(self, data):
        for p in self.dec.feed(data):
            self.sent.append(p.cmd)
            body = self.answer(p)
            if body is not None:
                rsp = Packet(p.cmd | 0x8000, p.seq, body)
                raw = self.frames(rsp)
                # deliver in two chunks to exercise reassembly
                self.link._on_data(raw[:3])
                self.link._on_data(raw[3:])

    def answer(self, p):
        c, d = p.cmd, p.payload
        cap = bytearray(9)
        for bit in (0, 1, 3, 4, 5, 7, 8, 10, 22, 34, 38, 47):
            cap[bit // 8] |= 1 << (bit % 8)
        table = {
            0x0100: b"\x00" + bytes(cap),
            0x0102: b"\x00\xff\xff",
            0x0103: b"\x00" + (0x064414).to_bytes(3, "little"),
            0x010B: b"\x00\x02",
            0x0117: b"\x00\x01\x05\x05\x00Nord3",
            0x0200: b"\x00\x03\x01\x02\x03",
            0x0106: b"\x00\x03\x01\x50\x02\xe4\x03\x1e",
            0x0105: b"\x00\x02" + b"1,2,1.2.3,2,2,1.2.3",
            0x010F: b"\x00\x03",
            0x0122: b"\x00\x01" + bytes([1, 0xFA, 6, 3, 8]) + b"Balanced" + bytes([1]) + struct.pack("<Hb", 1000, 2),
            0x0124: b"\x00\xfa\x06\x02",
            0x010D: b"\x00\x02\x04\x01\x06\x00",
            0x0109: b"\x00\x03\x01\x03\x02\x03\x03\x04",
            0x0108: b"\x00\x02\x01\x01\x02\x06\x02\x01\x02\x05",
            0x012A: b"\x00\x01",
        }
        if c == 0x010C:
            q = d[0]
            if q == 3:
                return b"\x00\x03\x01" + (0x1F7).to_bytes(2, "little")
            if q == 1:
                return bytes([0, 1, 1]) + (1 << self.anc_index).to_bytes(2, "little")
            return b"\x00" + bytes([q, 1, 0x86])
        if c == 0x0404:
            self.anc_index = (int.from_bytes(d[2:], "little")).bit_length() - 1
            return b"\x00"
        if c in (0x0403, 0x0406, 0x041B, 0x0400):
            return b"\x00\x01"
        if c in (0x0201, 0x0205):
            return None
        return table.get(c, b"\x05")  # status 5 = unsupported


async def main():
    dev = MelodyDevice()
    events = []
    dev.subscribe(events.append)
    fake = FakeEarbuds(dev.link)

    async def fake_open(addr, uuids=()):
        dev.link._transport._socket = object()

    dev.link._transport.open = fake_open
    dev.link._transport.write = fake.write
    await dev.connect("AA:BB:CC:DD:EE:FF", "OnePlus Nord Buds 3 Pro")
    s = dev.state
    print("model:", dev.model and dev.model.name, "| pid", hex(s.pid or 0))
    print("battery:", s.battery)
    print("ear:", s.ear)
    print("fw:", s.firmware())
    print("anc supported mask", bin(s.noise.supported_mask), "current", s.noise.current_index,
          "->", dev.model.noise_label(s.noise.current_index))
    print("eq:", s.eq_mode, [(p.eq_id, p.name) for p in s.eq_presets], "bass", s.bass)
    print("features:", s.features, "spatial", s.spatial_type)
    print("keys:", s.key_functions)
    print("model noise modes:", [(m.index, m.mode_type, [(c.index, c.mode_type) for c in m.children]) for m in dev.model.noise_modes])
    print("model eq:", [(e.index, e.mode_type) for e in dev.model.eq_modes])
    print("controls:", [(c.gesture, c.functions) for c in dev.model.controls])
    assert await dev.set_noise_mode(2)
    print("after set -> current", s.noise.current_index, dev.model.noise_label(s.noise.current_index))
    # push an unsolicited ANC change + battery event
    ev = Packet(0x0204, 9, bytes([0x03, 0x01, 0x01, 1 << 4, 0]))
    dev.link._on_data(b"".join(encode_frames(ev.encode())))
    ev = Packet(0x0204, 10, bytes([0x01, 0x01, 0x01, 0x8A]))
    dev.link._on_data(b"".join(encode_frames(ev.encode())))
    await asyncio.sleep(0.05)
    print("after events -> anc", dev.model.noise_label(s.noise.current_index), "| left batt", s.battery[1])
    print("cmds sent:", [hex(c) for c in fake.sent])
    print("events:", sorted(set(events)))


if __name__ == "__main__":
    asyncio.run(main())
