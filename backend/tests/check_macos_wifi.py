"""Check when core/macos_wifi.py connects a phone macOS has on WiFi.

    python backend/tests/check_macos_wifi.py

Phones and connections are made up, everything around them is the real code.
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ["HOME"] = tempfile.mkdtemp()  # The backend writes to ~/.locwarp.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import main as backend  # noqa: E402
from api import device  # noqa: E402
from core import macos_wifi, no_root_tunnel  # noqa: E402
from models.schemas import DeviceInfo  # noqa: E402
from pymobiledevice3 import usbmux  # noqa: E402

PHONE, TABLET = "00008150-000A00000000001C", "00008150-000A00000000002C"
state = backend.app_state
dm = state.device_manager
visible: dict[str, str] = {}  # What usbmuxd lists: UDID -> connection type.
asleep: set[str] = set()  # Listed, but connecting fails.
connects: list[str] = []


class Location:
    async def set(self, lat, lng): ...
    async def clear(self): ...


async def list_devices():
    return [SimpleNamespace(serial=u, connection_type=t) for u, t in visible.items()]


async def connect(udid):
    connects.append(udid)
    if udid in asleep:
        raise RuntimeError("no answer")
    no_root_tunnel._planes[udid] = SimpleNamespace(_closing=False)
    dm._connections[udid] = SimpleNamespace(
        udid=udid, connection_type=visible[udid], tunnel_proxy=object(),
        rsd=SimpleNamespace(service=SimpleNamespace(address=(udid, 1))), location_service=Location())


async def disconnect(udid):
    dm._connections.pop(udid, None)


async def discover():
    return [DeviceInfo(udid=u, name="x", ios_version="27.0", connection_type=t) for u, t in visible.items()]


async def location_service(udid):
    return dm._connections[udid].location_service


async def settle() -> list[str]:
    """Give the watch a few rounds; which phones did it try to connect."""
    connects.clear()
    await asyncio.sleep(0.12)
    return list(connects)


async def main() -> None:
    usbmux.list_devices = list_devices
    dm.connect, dm.disconnect, dm.discover_devices = connect, disconnect, discover
    dm.get_location_service = location_service
    macos_wifi.RETRY_FIRST = 0.03
    task = asyncio.create_task(macos_wifi.WifiWatch(state).run(poll=0.01))

    assert await settle() == []
    visible[PHONE] = "Network"
    assert await settle() == [PHONE] and PHONE in state.simulation_engines
    print("ok   a phone that wakes up after the start is connected, once")

    visible[TABLET] = "Network"
    assert await settle() == []
    print("ok   another device of the household is not pulled in")

    no_root_tunnel._planes[PHONE]._closing = True
    del visible[PHONE]
    assert await settle() == [] and not dm._connections
    print("ok   nor when the phone in use drops out")
    del visible[TABLET]
    asleep.add(PHONE)
    visible[PHONE] = "Network"
    tries = await settle()
    assert 2 <= len(tries) <= 4, tries
    asleep.clear()
    await settle()
    assert PHONE in dm._connections
    print("ok   a phone that dropped out is retried with pauses until it answers")

    old = dm._connections[PHONE]
    no_root_tunnel._planes[PHONE]._closing = True
    assert await settle() == [PHONE] and dm._connections[PHONE] is not old
    print("ok   a connection that ended is replaced")

    await device.disconnect_device(PHONE)
    assert await settle() == [] and PHONE not in dm._connections
    print("ok   a phone the user disconnected stays disconnected")
    await device.connect_device(PHONE)
    no_root_tunnel._planes[PHONE]._closing = True
    assert await settle() == [PHONE]
    print("ok   until the user connects it again")

    await device.disconnect_device(PHONE)
    visible[PHONE] = "USB"
    assert await settle() == []
    await connect(PHONE)
    await settle()
    await disconnect(PHONE)
    visible[PHONE] = "Network"
    assert await settle() == [PHONE]
    print("ok   USB is left to its own watchdog, and WiFi takes over when it is unplugged")

    dm._connections.clear(), state.simulation_engines.clear(), visible.clear()
    task.cancel()
    asyncio.create_task(macos_wifi.WifiWatch(state).run(poll=0.01))
    visible.update({PHONE: "Network", TABLET: "Network"})
    assert await settle() == []
    print("ok   with two unknown devices it does not guess")


if __name__ == "__main__":
    asyncio.run(main())
