"""Check who may reach the backend: api/lan_guard.py on a real server.

    python backend/tests/check_lan_access.py

Requests to this computer's own LAN address arrive with that address as
their source, so they look like another computer's.
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

os.environ["HOME"] = tempfile.mkdtemp()  # The backend writes to ~/.locwarp.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import uvicorn  # noqa: E402
import websockets  # noqa: E402

import main as backend  # noqa: E402
from api import phone_control  # noqa: E402

DESKTOP_ONLY = [
    ("GET", "/"), ("GET", "/docs"), ("GET", "/openapi.json"), ("GET", "/redoc"),
    ("GET", "/api/device/list"), ("DELETE", "/api/device/paired/x"),
    ("POST", "/api/location/teleport"), ("POST", "/api/location/restore"),
    ("GET", "/api/location/status"), ("POST", "/api/system/open-log"),
    ("GET", "/api/bookmarks"), ("GET", "/api/route/saved"), ("GET", "/api/pipi/status"),
    ("GET", "/ws/status"), ("GET", "/does-not-exist"), ("OPTIONS", "/api/device/list"),
    ("GET", "/phonebook"), ("GET", "/api/phonebook"),
    ("GET", "/api/phone/../device/list"), ("GET", "/phone/%2e%2e/api/device/list"),
    ("GET", "//api/device/list"),
]


async def websocket_status(url: str, **kw) -> int:
    try:
        async with websockets.connect(url, proxy=None, **kw):
            return 101
    except websockets.InvalidStatus as e:
        return e.response.status_code


async def main() -> None:
    lan_ip = phone_control._primary_route_ip()
    assert lan_ip, "this check needs a network connection"
    server = uvicorn.Server(uvicorn.Config(
        backend.app, host="0.0.0.0", port=0, lifespan="off", log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    async with httpx.AsyncClient(trust_env=False, timeout=10) as http:
        async def status(host: str, method: str, path: str, **kw) -> int:
            # The raw path: httpx would resolve the ".." itself.
            url = httpx.URL(f"http://{host}:{port}").copy_with(raw_path=path.encode())
            return (await http.request(method, url, **kw)).status_code

        for path in ("/", "/docs", "/api/device/list", "/api/bookmarks", "/phone", "/api/phone/info"):
            got = await status("127.0.0.1", "GET", path)
            assert got == 200, (path, got)
        assert await websocket_status(f"ws://127.0.0.1:{port}/ws/status") == 101
        print("ok   this computer reaches everything")

        for method, path in DESKTOP_ONLY:
            got = await status(lan_ip, method, path)
            # A ".." that stays in the path matches no route: 404 is fine too.
            assert got == 403 or (".." in path or "%2e" in path) and got in (401, 404), (method, path, got)
        assert await websocket_status(f"ws://{lan_ip}:{port}/ws/status") == 403
        # What a request claims about its origin does not count.
        spoof = {"X-Forwarded-For": "127.0.0.1", "X-Real-IP": "127.0.0.1", "Host": "localhost",
                 "Origin": "app://locwarp"}
        assert await status(lan_ip, "GET", "/api/device/list", headers=spoof) == 403
        print("ok   other computers get 403 for the desktop API, docs and WebSocket")

        for path in ("/phone", "/phone/icon.png", "/phone/manifest.webmanifest", "/api/phone/_reach"):
            got = await status(lan_ip, "GET", path)
            assert got == 200, (path, got)
        assert await status(lan_ip, "GET", "/api/phone/status") == 401
        assert await status(lan_ip, "POST", "/api/phone/auth", json={"pin": "x"}) in (401, 422)
        for method, path in (("GET", "/api/phone/info"), ("POST", "/api/phone/rotate"),
                             ("POST", "/api/phone/firewall_repair")):
            assert await status(lan_ip, method, path) == 403, path
        r = await http.post(f"http://{lan_ip}:{port}/api/phone/auth", json={"pin": phone_control._auth.pin})
        headers = {"X-LocWarp-Token": r.json()["token"]}
        assert await status(lan_ip, "GET", "/api/phone/bookmarks", headers=headers) == 200
        here = f"http://{lan_ip}:{port}"
        assert await status(lan_ip, "GET", "/api/phone/bookmarks", headers={**headers, "Origin": here}) == 200
        assert await status(lan_ip, "GET", "/phone", headers={"Host": f"my-mac.local:{port}"}) == 200
        print("ok   a phone gets the page, needs the PIN, and works with it")

        async def local(path: str, method: str = "GET", **headers) -> int:
            return await status("127.0.0.1", method, path, headers=headers)

        ws = f"ws://127.0.0.1:{port}/ws/status"
        for origin in ("app://locwarp", f"http://127.0.0.1:{port}"):
            assert await local("/api/bookmarks", Origin=origin) == 200, origin
            assert await websocket_status(ws, origin=origin) == 101, origin
        extension = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"
        assert await local("/api/pipi/status", Origin=extension) == 200
        assert await local("/api/bookmarks", Origin=extension) == 403
        print("ok   LocWarp's window and the cookie extension are let in")

        # "null" is also what a sandboxed frame on any website sends.
        for origin in ("https://evil.example", "null", "file://", "http://localhost:3000",
                       f"https://127.0.0.1:{port}", f"http://127.0.0.1:{port}.evil.example",
                       "app://locwarp.evil.example", ""):
            for path in ("/api/bookmarks", "/api/phone/info", "/api/pipi/status"):
                assert await local(path, Origin=origin) == 403, (origin, path)
            assert await local("/api/location/restore", "POST", Origin=origin) == 403, origin
            assert await websocket_status(ws, origin=origin) == 403, origin
        for host in ("evil.example", f"evil.example:{port}", "127.0.0.1.evil.example", "localhost.evil.example",
                     "evil.example@127.0.0.1", "", "[", "2130706433"):
            assert await local("/api/phone/info", Host=host) in (400, 403), host
        print("ok   websites are not, by address or by name")
    server.should_exit = True
    await task


if __name__ == "__main__":
    asyncio.run(main())
