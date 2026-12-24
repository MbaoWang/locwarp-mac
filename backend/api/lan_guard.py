"""Keep the desktop API to this computer.

The backend listens on every network interface so that a phone on the same
WiFi can open /phone. Only that page and its own endpoints ask for the PIN;
the rest (moving the location, devices, bookmarks, logs, the WebSocket) is
meant for the desktop window and has no protection of its own.
"""

from __future__ import annotations

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

_LOOPBACK = frozenset({"127.0.0.1", "::1", "::ffff:127.0.0.1"})
# What backend/static/phone.html loads and calls. Endpoints below these that
# are for the desktop only (info, rotate, ...) check for themselves.
_OPEN_TO_LAN = ("/phone", "/api/phone")


def _is_open_to_lan(path: str) -> bool:
    return any(path == p or path.startswith(p + "/") for p in _OPEN_TO_LAN)


class LanGuard:
    """Answers 403 to other computers for everything but the phone page."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            client = scope.get("client")
            local = client is not None and client[0] in _LOOPBACK
            if not local and not _is_open_to_lan(scope["path"]):
                if scope["type"] == "websocket":
                    # Closing before accepting makes the server answer 403.
                    await receive()
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    response = JSONResponse({"detail": "Localhost only"}, status_code=403)
                    await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
