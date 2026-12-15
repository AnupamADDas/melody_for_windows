"""Runs the asyncio/WinRT side on a background thread and bridges it to Qt."""
from __future__ import annotations

import asyncio
import logging
import threading
from concurrent.futures import Future
from typing import Any, Callable, Coroutine, Optional

from PySide6.QtCore import QObject, Qt, Signal

from melody.device import MelodyDevice
from melody.framing import Packet
from melody.models import ModelCatalog
from melody.transport import list_paired_devices

log = logging.getLogger(__name__)


class Worker(QObject):
    stateChanged = Signal(str)          # area name from MelodyDevice
    devicesListed = Signal(list)        # list[PairedDevice]
    busy = Signal(bool)
    trace = Signal(str, str)            # direction, text
    _gui = Signal(object)               # callable to run on the GUI thread

    def __init__(self, catalog: ModelCatalog) -> None:
        super().__init__()
        self._gui.connect(lambda fn: fn(), Qt.QueuedConnection)
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run, name="melody-asyncio", daemon=True)
        self._thread.start()
        self.device = MelodyDevice(catalog)
        self.device.subscribe(self.stateChanged.emit)
        self.device.link.trace = self._on_trace
        self.connecting = False

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def _on_trace(self, direction: str, pkt: Packet) -> None:
        self.trace.emit(direction, repr(pkt))

    # ------------------------------------------------------------------ API
    def submit(self, coro: Coroutine[Any, Any, Any], busy: bool = False,
               then: Optional[Callable[[Any], None]] = None,
               fail: Optional[Callable[[BaseException], None]] = None) -> Future:
        """Run ``coro`` on the asyncio thread; ``then(result)`` / ``fail(exc)`` run on the GUI thread."""
        if busy:
            self.busy.emit(True)
        fut = asyncio.run_coroutine_threadsafe(coro, self.loop)

        def done(f: Future) -> None:
            if busy:
                self.busy.emit(False)
            exc = f.exception()
            if exc is not None:
                log.warning("task failed: %s", exc)
                if fail is not None:
                    self._gui.emit(lambda: fail(exc))
                return
            if then is not None:
                res = f.result()
                self._gui.emit(lambda: then(res))

        fut.add_done_callback(done)
        return fut

    def scan(self, then: Optional[Callable[[list], None]] = None) -> None:
        async def go():
            devs = await list_paired_devices()
            self.devicesListed.emit(devs)
            return devs
        self.submit(go(), then=then)

    def connect(self, address: str, name: str, then: Optional[Callable[[Any], None]] = None,
                fail: Optional[Callable[[BaseException], None]] = None) -> None:
        self.connecting = True

        async def go():
            try:
                await self.device.connect(address, name)
            finally:
                self.connecting = False
        self.submit(go(), busy=True, then=then, fail=fail)

    def disconnect(self) -> None:
        self.submit(self.device.disconnect())

    def shutdown(self) -> None:
        if self.device.state.connected:
            try:
                self.submit(self.device.disconnect()).result(timeout=3)
            except Exception:  # noqa: BLE001
                pass
        self.loop.call_soon_threadsafe(self.loop.stop)
