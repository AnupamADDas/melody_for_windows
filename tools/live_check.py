"""End-to-end check against a real device with the high-level client.

Usage: .venv\\Scripts\\python tools\\live_check.py <MAC> "<device name>" [anc-index ...]
Each extra arg is an ANC protocolIndex to try; the original mode is restored at the end.
"""
import asyncio
import logging
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from melody.device import MelodyDevice  # noqa: E402


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    addr, name = sys.argv[1], sys.argv[2]
    tries = [int(x) for x in sys.argv[3:]]
    dev = MelodyDevice()
    events = []
    dev.subscribe(lambda w: events.append(w) if w.startswith("key") else None)
    await dev.connect(addr, name)
    s, m = dev.state, dev.model
    print("model       :", m.name if m else None, f"pid={s.pid:06X}" if s.pid else "")
    print("caps        :", sorted(c for c in s.capabilities if c < 0x0F00))
    print("battery     :", {k: (v.level, v.charging) for k, v in s.battery.items()})
    print("ear         :", s.ear)
    print("firmware    :", s.firmware(), s.versions)
    print("anc         : supported=%s current=%s (%s) switch=%s" % (
        bin(s.noise.supported_mask), s.noise.current_index,
        m.noise_label(s.noise.current_index) if m else "?", s.noise.switch_mask))
    print("eq          :", s.eq_mode, [(p.eq_id, p.name, p.selected) for p in s.eq_presets])
    print("bass        :", s.bass)
    print("features    :", s.features)
    print("keys        :", s.key_functions)
    print("multi       :", [(e.name, e.is_current) for e in s.multi_connect])
    orig = s.noise.current_index
    for idx in tries:
        ok = await dev.set_noise_mode(idx)
        await asyncio.sleep(1.5)
        print(f"set anc {idx}: ok={ok} -> now {s.noise.current_index} ({m.noise_label(s.noise.current_index) if m else ''})")
    if tries and orig is not None:
        await dev.set_noise_mode(orig)
        print("restored anc ->", s.noise.current_index)
    await asyncio.sleep(1)
    await dev.disconnect()


asyncio.run(main())
