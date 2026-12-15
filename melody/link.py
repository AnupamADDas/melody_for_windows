"""Request/response layer on top of the RFCOMM transport."""
from __future__ import annotations

import asyncio
import logging
from typing import Callable, Optional

from .framing import RESPONSE_BIT, FrameDecoder, Packet, SeqCounter, encode_frames
from .transport import RfcommTransport

log = logging.getLogger(__name__)

PacketHandler = Callable[[Packet], None]


class MelodyLink:
    """Sends commands, matches responses (cmd|0x8000, same seq), forwards everything else."""

    def __init__(self) -> None:
        self._decoder = FrameDecoder()
        self._seq = SeqCounter()
        self._pending: dict[tuple[int, int], asyncio.Future[Packet]] = {}
        self._handlers: list[PacketHandler] = []
        self._close_handlers: list[Callable[[Optional[BaseException]], None]] = []
        self._transport = RfcommTransport(self._on_data, self._on_closed)
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self.trace: Optional[Callable[[str, Packet], None]] = None

    # ---------------------------------------------------------------- events
    def add_packet_handler(self, fn: PacketHandler) -> None:
        self._handlers.append(fn)

    def add_close_handler(self, fn: Callable[[Optional[BaseException]], None]) -> None:
        self._close_handlers.append(fn)

    @property
    def connected(self) -> bool:
        return self._transport.is_open

    @property
    def service_uuid(self):
        return self._transport.service_uuid

    # ------------------------------------------------------------- lifecycle
    async def open(self, address: str) -> None:
        self._loop = asyncio.get_running_loop()
        self._decoder = FrameDecoder()
        await self._transport.open(address)

    async def close(self) -> None:
        await self._transport.close()
        self._fail_pending(ConnectionError("link closed"))

    # --------------------------------------------------------------- traffic
    async def send(self, cmd: int, payload: bytes = b"") -> int:
        seq = self._seq.next()
        await self._write(Packet(cmd, seq, payload))
        return seq

    async def request(self, cmd: int, payload: bytes = b"", timeout: float = 3.0) -> Packet:
        seq = self._seq.next()
        fut: asyncio.Future[Packet] = asyncio.get_running_loop().create_future()
        key = (cmd & 0x7FFF, seq)
        self._pending[key] = fut
        try:
            await self._write(Packet(cmd, seq, payload))
            return await asyncio.wait_for(fut, timeout)
        finally:
            self._pending.pop(key, None)

    async def respond(self, request: Packet, payload: bytes) -> None:
        """ACK a device-originated packet (PacketFactory.b: cmd|0x8000, same seq)."""
        await self._write(Packet((request.cmd & 0x7FFF) | RESPONSE_BIT, request.seq, payload))

    async def _write(self, pkt: Packet) -> None:
        if self.trace:
            self.trace(">>", pkt)
        for frame in encode_frames(pkt.encode()):
            await self._transport.write(frame)

    # -------------------------------------------------------------- inbound
    def _on_data(self, data: bytes) -> None:
        for pkt in self._decoder.feed(data):
            if self.trace:
                self.trace("<<", pkt)
            if pkt.is_response:
                fut = self._pending.get((pkt.base_cmd, pkt.seq))
                if fut is None:  # some firmwares don't echo seq; fall back to first waiter on cmd
                    fut = next((f for (c, _), f in self._pending.items() if c == pkt.base_cmd and not f.done()), None)
                if fut is not None and not fut.done():
                    fut.set_result(pkt)
            for h in list(self._handlers):
                try:
                    h(pkt)
                except Exception:  # noqa: BLE001
                    log.exception("packet handler failed for %r", pkt)

    def _on_closed(self, err: Optional[BaseException]) -> None:
        self._fail_pending(ConnectionError(f"link closed: {err}" if err else "link closed"))
        for h in list(self._close_handlers):
            try:
                h(err)
            except Exception:  # noqa: BLE001
                log.exception("close handler failed")

    def _fail_pending(self, exc: BaseException) -> None:
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(exc)
        self._pending.clear()
