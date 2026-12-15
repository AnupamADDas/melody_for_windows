"""Bluetooth Classic RFCOMM transport built on WinRT (Windows 10/11)."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional
from uuid import UUID

from winrt.windows.devices.bluetooth import BluetoothCacheMode, BluetoothConnectionStatus, BluetoothDevice
from winrt.windows.devices.bluetooth.rfcomm import RfcommServiceId
from winrt.windows.devices.enumeration import DeviceInformation
from winrt.windows.networking.sockets import SocketProtectionLevel, StreamSocket
from winrt.windows.storage.streams import DataReader, DataWriter, InputStreamOptions

log = logging.getLogger(__name__)

# RFCOMM service UUIDs used by the HeyMelody SPP channel, in preference order.
#  * 0000079A-... : per-device override from SupportDeviceConfig (seen on Nord Buds 3 Pro, Enco, realme)
#  * 00001107-... : A8/d.java default when the config has no uuid
MELODY_SERVICE_UUIDS = (
    UUID("0000079a-d102-11e1-9b23-00025b00a5a5"),
    UUID("00001107-d102-11e1-9b23-00025b00a5a5"),
)


def mac_to_int(mac: str) -> int:
    return int(mac.replace(":", "").replace("-", ""), 16)


def int_to_mac(value: int) -> str:
    return ":".join(f"{(value >> (8 * i)) & 0xFF:02X}" for i in reversed(range(6)))


@dataclass
class PairedDevice:
    name: str
    address: str
    connected: bool
    melody_uuid: Optional[UUID]  # which melody RFCOMM service it exposes (cached SDP), if any

    @property
    def supported(self) -> bool:
        return self.melody_uuid is not None


async def _melody_service_uuid(dev: BluetoothDevice) -> Optional[UUID]:
    # Cached SDP only: an uncached query blocks for many seconds on devices that are off.
    try:
        res = await dev.get_rfcomm_services_with_cache_mode_async(BluetoothCacheMode.CACHED)
    except Exception:  # noqa: BLE001
        return None
    found = {UUID(str(s.service_id.uuid)) for s in res.services}
    for uid in MELODY_SERVICE_UUIDS:
        if uid in found:
            return uid
    return None


async def list_paired_devices() -> list[PairedDevice]:
    selector = BluetoothDevice.get_device_selector_from_pairing_state(True)
    infos = await DeviceInformation.find_all_async_aqs_filter(selector)
    out: list[PairedDevice] = []
    for info in infos:
        try:
            dev = await BluetoothDevice.from_id_async(info.id)
        except Exception:  # noqa: BLE001
            continue
        if dev is None:
            continue
        try:
            uid = await _melody_service_uuid(dev)
            out.append(PairedDevice(
                name=dev.name,
                address=int_to_mac(dev.bluetooth_address),
                connected=dev.connection_status == BluetoothConnectionStatus.CONNECTED,
                melody_uuid=uid,
            ))
        finally:
            dev.close()
    out.sort(key=lambda d: (not d.supported, not d.connected, d.name.lower()))
    return out


class RfcommTransport:
    """Owns one RFCOMM StreamSocket and pumps received bytes to a callback."""

    def __init__(self, on_data: Callable[[bytes], None], on_closed: Callable[[Optional[BaseException]], None]):
        self._on_data = on_data
        self._on_closed = on_closed
        self._device: Optional[BluetoothDevice] = None
        self._socket: Optional[StreamSocket] = None
        self._writer: Optional[DataWriter] = None
        self._reader_task: Optional[asyncio.Task] = None
        self._write_lock = asyncio.Lock()
        self.service_uuid: Optional[UUID] = None

    @property
    def is_open(self) -> bool:
        return self._socket is not None

    async def open(self, address: str, uuids: tuple[UUID, ...] = MELODY_SERVICE_UUIDS) -> None:
        dev = await BluetoothDevice.from_bluetooth_address_async(mac_to_int(address))
        if dev is None:
            raise ConnectionError(f"Bluetooth device {address} not found (is it paired?)")
        self._device = dev
        last_err: Optional[BaseException] = None
        for uid in uuids:
            for mode in (BluetoothCacheMode.UNCACHED, BluetoothCacheMode.CACHED):
                try:
                    res = await dev.get_rfcomm_services_for_id_with_cache_mode_async(
                        RfcommServiceId.from_uuid(uid), mode)
                except Exception as exc:  # noqa: BLE001
                    last_err = exc
                    continue
                if res.services.size == 0:
                    continue
                svc = res.services[0]
                sock = StreamSocket()
                try:
                    await sock.connect_with_protection_level_async(
                        svc.connection_host_name, svc.connection_service_name,
                        SocketProtectionLevel.BLUETOOTH_ENCRYPTION_ALLOW_NULL_AUTHENTICATION)
                except Exception as exc:  # noqa: BLE001
                    last_err = exc
                    sock.close()
                    log.debug("connect %s via %s failed: %s", address, uid, exc)
                    continue
                self._socket = sock
                self._writer = DataWriter(sock.output_stream)
                self.service_uuid = uid
                self._reader_task = asyncio.create_task(self._read_loop())
                log.info("RFCOMM connected to %s on service %s", address, uid)
                return
        await self.close()
        raise ConnectionError(
            f"Could not open the Melody RFCOMM channel on {address}. Make sure the earbuds are "
            f"out of the case and connected to this PC, and the phone app is not holding the channel."
            + (f" ({last_err})" if last_err else ""))

    async def _read_loop(self) -> None:
        assert self._socket is not None
        reader = DataReader(self._socket.input_stream)
        reader.input_stream_options = InputStreamOptions.PARTIAL
        err: Optional[BaseException] = None
        try:
            while True:
                n = await reader.load_async(1024)
                if n == 0:
                    break
                buf = reader.read_buffer(n)
                self._on_data(bytes(memoryview(buf)))
        except asyncio.CancelledError:
            return
        except Exception as exc:  # noqa: BLE001
            err = exc
        finally:
            try:
                reader.detach_stream()
            except Exception:  # noqa: BLE001
                pass
        await self._teardown()
        self._on_closed(err)

    async def write(self, data: bytes) -> None:
        if self._writer is None:
            raise ConnectionError("not connected")
        async with self._write_lock:
            self._writer.write_bytes(data)
            await self._writer.store_async()

    async def _teardown(self) -> None:
        if self._writer is not None:
            try:
                self._writer.detach_stream()
            except Exception:  # noqa: BLE001
                pass
            self._writer = None
        if self._socket is not None:
            self._socket.close()
            self._socket = None
        if self._device is not None:
            self._device.close()
            self._device = None

    async def close(self) -> None:
        task, self._reader_task = self._reader_task, None
        if task is not None and task is not asyncio.current_task():
            task.cancel()
            try:
                await task
            except BaseException:  # noqa: BLE001
                pass
        await self._teardown()
