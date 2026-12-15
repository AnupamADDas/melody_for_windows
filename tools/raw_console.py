"""Low-level protocol console for experimenting with an earbud.

Usage:
    .venv\\Scripts\\python tools\\raw_console.py AA:BB:CC:DD:EE:FF [0x0106 0x0105:01 ...]

Each argument is ``cmd[:payloadhex]``. With no commands an interactive prompt opens:
    > 0105            send cmd 0x0105 with empty payload
    > 0404 01         send cmd 0x0404 with payload 01
    > q               quit
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from melody.framing import FrameDecoder, Packet, SeqCounter, encode_frames  # noqa: E402
from melody.transport import RfcommTransport  # noqa: E402


def parse(spec: str) -> tuple[int, bytes]:
    spec = spec.replace(":", " ").strip()
    parts = spec.split(None, 1)
    cmd = int(parts[0], 16)
    payload = bytes.fromhex(parts[1].replace(" ", "")) if len(parts) > 1 else b""
    return cmd, payload


async def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        return
    addr = sys.argv[1]
    dec = FrameDecoder()
    seq = SeqCounter()
    closed = asyncio.Event()

    def on_data(data: bytes) -> None:
        print(f"  <<raw {data.hex(' ')}")
        for p in dec.feed(data):
            print(f"  << {p!r}")

    tr = RfcommTransport(on_data, lambda e: (print(f"closed: {e}"), closed.set()))
    await tr.open(addr)
    print(f"connected via {tr.service_uuid}")

    async def send(spec: str) -> None:
        cmd, payload = parse(spec)
        pkt = Packet(cmd, seq.next(), payload)
        for f in encode_frames(pkt.encode()):
            print(f"  >> {f.hex(' ')}")
            await tr.write(f)

    if len(sys.argv) > 2:
        for spec in sys.argv[2:]:
            await send(spec)
            await asyncio.sleep(1.0)
        await asyncio.sleep(1.5)
    else:
        loop = asyncio.get_running_loop()
        while not closed.is_set():
            line = (await loop.run_in_executor(None, input, "> ")).strip()
            if line in ("q", "quit", "exit"):
                break
            if line:
                try:
                    await send(line)
                except ValueError as exc:
                    print(f"bad input: {exc}")
            await asyncio.sleep(0.6)
    await tr.close()


if __name__ == "__main__":
    asyncio.run(main())
