"""Check that an automatic WiFi attempt leaves a connected phone alone.

    python backend/tests/check_wifi_skip.py

Answers for usbmuxd on a socket of its own, so it needs neither a Mac nor a
phone. It also notices when a pymobiledevice3 update changes what
_macos_wifi_phones() uses.
"""

import asyncio
import functools
import os
import plistlib
import socket
import struct
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ["HOME"] = tempfile.mkdtemp()  # The backend writes to ~/.locwarp.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import main as backend  # noqa: E402
from api import device  # noqa: E402
from pymobiledevice3 import usbmux  # noqa: E402

V4, V6, USB = "00008150-000A00000000001C", "00008150-000A00000000002C", "00008150-000A00000000003C"


def listed(udid: str, kind: str, address: bytes | None = None) -> dict:
    props = {"SerialNumber": udid, "ConnectionType": kind, "DeviceID": 1}
    if address is not None:
        props["NetworkAddress"] = address
    return {"MessageType": "Attached", "DeviceID": 1, "Properties": props}


DEVICES = [
    listed(V4, "Network", bytes([16, 2, 0, 0]) + socket.inet_aton("192.168.1.17") + bytes(8)),
    listed(V6, "Network", bytes([28, 30]) + bytes(6) + socket.inet_pton(socket.AF_INET6, "fe80::1") + bytes(4)),
    listed(USB, "USB"),
]


async def usbmuxd(reader, writer) -> None:
    try:
        while True:
            size, version, kind, tag = struct.unpack("<IIII", await reader.readexactly(16))
            request = plistlib.loads(await reader.readexactly(size - 16))
            assert request["MessageType"] in ("ListDevices", "ReadBUID"), request
            body = plistlib.dumps({"DeviceList": DEVICES, "BUID": "x"})
            writer.write(struct.pack("<IIII", 16 + len(body), version, kind, tag) + body)
    except asyncio.IncompleteReadError:
        writer.close()


async def main() -> None:
    path = os.path.join(tempfile.mkdtemp(), "usbmuxd")
    await asyncio.start_unix_server(usbmuxd, path)
    usbmux.create_mux = functools.partial(usbmux.create_mux, usbmux_address=path)
    device._sys = SimpleNamespace(platform="darwin")
    phones = await device._macos_wifi_phones()
    assert phones == {"192.168.1.17": V4, "fe80::1": V6}, phones
    print("ok   usbmuxd's list of WiFi phones is understood")

    tried = []

    async def start(req):
        tried.append(req.ip)
        return {"status": "failed"}

    device.wifi_tunnel_start = start
    connections = backend.app_state.device_manager._connections

    async def attempt(ip: str, **kw) -> dict | None:
        tried.clear()
        try:
            return await device.wifi_tunnel_start_and_connect(device.WifiTunnelStartRequest(ip=ip, **kw))
        except device.HTTPException:
            return None

    assert await attempt("192.168.1.17", skip_connected=True) is None and tried
    connections[V4] = connections[USB] = object()
    skipped = {"status": "already_connected", "udid": V4}
    assert await attempt("192.168.1.17", skip_connected=True) == skipped and not tried
    assert await attempt("10.0.0.9", udid=V4, skip_connected=True) == skipped and not tried
    print("ok   a connected phone is recognised by its address or UDID, without a scan")

    assert await attempt("192.168.1.18", skip_connected=True) is None and tried
    assert await attempt("192.168.1.17") is None and tried
    device._sys = SimpleNamespace(platform="win32")
    assert await attempt("192.168.1.17", skip_connected=True) is None and tried
    print("ok   another phone, a connection started by hand, and Windows go on as before")

    device._sys = SimpleNamespace(platform="darwin")
    usbmux.create_mux = functools.partial(usbmux.create_mux.func, usbmux_address=path + ".missing")
    assert await attempt("192.168.1.17", skip_connected=True) is None and tried
    print("ok   so does an attempt when usbmuxd cannot be asked")


if __name__ == "__main__":
    asyncio.run(main())
