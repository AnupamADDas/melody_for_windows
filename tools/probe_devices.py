"""List paired Bluetooth Classic devices and the RFCOMM services each one exposes.

Usage:  .venv\\Scripts\\python tools\\probe_devices.py
"""
import asyncio

from winrt.windows.devices.bluetooth import BluetoothDevice, BluetoothCacheMode
from winrt.windows.devices.enumeration import DeviceInformation

MELODY_UUID = "00001107-d102-11e1-9b23-00025b00a5a5"


async def main() -> None:
    selector = BluetoothDevice.get_device_selector_from_pairing_state(True)
    infos = await DeviceInformation.find_all_async_aqs_filter(selector)
    print(f"{infos.size} paired device(s)")
    for info in infos:
        dev = await BluetoothDevice.from_id_async(info.id)
        if dev is None:
            continue
        addr = ":".join(f"{(dev.bluetooth_address >> (8 * i)) & 0xFF:02X}" for i in reversed(range(6)))
        print(f"\n{dev.name}  [{addr}]  status={dev.connection_status}")
        try:
            res = await dev.get_rfcomm_services_with_cache_mode_async(BluetoothCacheMode.UNCACHED)
            for svc in res.services:
                uid = str(svc.service_id.uuid).lower()
                mark = "   <== HeyMelody SPP" if uid == MELODY_UUID else ""
                print(f"   rfcomm {uid}  host={svc.connection_host_name.display_name} "
                      f"svc={svc.connection_service_name}{mark}")
        except Exception as exc:  # noqa: BLE001
            print(f"   (rfcomm query failed: {exc})")
        dev.close()


if __name__ == "__main__":
    asyncio.run(main())
