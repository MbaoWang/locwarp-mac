"""Keep the desktop API to the LocWarp window on this computer.

The backend listens on every network interface so that a phone on the same
WiFi can open /phone. Only that page and its own endpoints ask for the PIN;
the rest (moving the location, devices, bookmarks, logs, the WebSocket) is
meant for the desktop window and has no protection of its own. Two kinds of
strangers are turned away here:

* other computers, for everything but the phone page;
* websites open in a browser on this computer. Their requests do come from
  127.0.0.1, but the browser says which site is asking (Origin), and a site
  that points its own name at 127.0.0.1 gives itself away by it (Host).
"""

from __future__ import annotations

import ipaddress
import sys
from urllib.parse import urlsplit

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

_LOOPBACK = frozenset({"127.0.0.1", "::1", "::ffff:127.0.0.1"})
# What backend/static/phone.html loads and calls. Endpoints below these that
# are for the desktop only (info, rotate, ...) check for themselves.
_OPEN_TO_LAN = ("/phone", "/api/phone")

# The packaged window is a file:// page, whose Origin is "null". Any website
# can send that too, so frontend/electron/main.js puts this in its place,
# which a website cannot.
_APP_ORIGINS = {"app://locwarp"}
if not getattr(sys, "frozen", False):
    # The Vite dev server.
    _APP_ORIGINS |= {"http://localhost:5173", "http://127.0.0.1:5173"}


def _is_open_to_lan(path: str) -> bool:
    return any(path == p or path.startswith(p + "/") for p in _OPEN_TO_LAN)


def _is_own_host(host: str) -> bool:
    """Is this a way to write this computer's address, not a website's name.

    A website can make its own name resolve to this computer, but not an IP
    address, "localhost", or a .local name (those are looked up on the LAN).
    """
    if "@" in host:
        return False
    try:
        name = urlsplit(f"//{host}").hostname or ""
        if name == "localhost" or name.endswith(".local"):
            return True
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


def _is_own_origin(origin: str, host: str, path: str) -> bool:
    if origin in _APP_ORIGINS or origin == f"http://{host}":
        return True
    # The cookie-sync extension in extensions/. Its id depends on the folder
    # it was loaded from, so it cannot be told from other extensions.
    return origin.startswith("chrome-extension://") and path.startswith("/api/pipi/")


def _refusal(scope: Scope) -> str | None:
    """Why this request is turned away, or None."""
    path = scope["path"]
    client = scope.get("client")
    if (client is None or client[0] not in _LOOPBACK) and not _is_open_to_lan(path):
        return "Localhost only"
    hosts = [v.decode("latin-1").lower() for k, v in scope["headers"] if k == b"host"]
    if len(hosts) != 1 or not _is_own_host(hosts[0]):
        return "Unknown host"
    # A preflight does nothing by itself; the request after it is checked.
    if scope.get("method") != "OPTIONS":
        for key, value in scope["headers"]:
            if key == b"origin" and not _is_own_origin(value.decode("latin-1").lower(), hosts[0], path):
                return "Not allowed from this website"
    return None


class LanGuard:
    """Answers 403 to requests that are not LocWarp's own."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        refusal = _refusal(scope) if scope["type"] in ("http", "websocket") else None
        if refusal is None:
            await self.app(scope, receive, send)
        elif scope["type"] == "websocket":
            # Closing before accepting makes the server answer 403.
            await receive()
            await send({"type": "websocket.close", "code": 1008})
        else:
            await JSONResponse({"detail": refusal}, status_code=403)(scope, receive, send)
