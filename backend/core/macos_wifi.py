"""Keep the phone macOS has on WiFi connected. Used on macOS only.

macOS itself reaches a paired iPhone over WiFi, and LocWarp connects through
that. The phone comes and goes there: it disappears while it sleeps and is
back once it is unlocked. The usbmux watchdog in main.py leaves WiFi phones
to the WiFi tunnel, which these do not use, so a phone that slept while
LocWarp started, or dropped out later, stayed disconnected.
"""

from __future__ import annotations

import asyncio
import logging
import time

from core.macos_sleep import SleepClock, StayAwake
from core.no_root_tunnel import is_tunnel_open
from models.schemas import SimulationState
from services.location_service import DeviceLostError

logger = logging.getLogger(__name__)

RETRY_FIRST = 5.0
RETRY_MAX = 20.0

MOVING = frozenset({
    SimulationState.NAVIGATING, SimulationState.LOOPING, SimulationState.MULTI_STOP,
    SimulationState.RANDOM_WALK, SimulationState.FLOWER, SimulationState.JOYSTICK,
})


class WifiWatch:
    def __init__(self, state) -> None:
        self._state = state
        # Phones that were connected since the start, and the one before that.
        self._known: set[str] = {state.last_udid} if state.last_udid else set()
        # Failed attempts: UDID -> (not before, delay after the next failure).
        self._retry: dict[str, tuple[float, float]] = {}

    async def run(self, poll: float = 2.0) -> None:
        clock, awake = SleepClock(), StayAwake()
        try:
            await self._watch(poll, clock, awake)
        finally:
            awake.set(False)

    async def _watch(self, poll: float, clock: SleepClock, awake: StayAwake) -> None:
        while True:
            await asyncio.sleep(poll)
            try:
                awake.set(any(e.state in MOVING for e in self._state.simulation_engines.values()))
                slept = clock.slept()
                if slept > 5:
                    logger.info("The Mac slept for %.0f s, checking the connections", slept)
                    self._retry.clear()
                    await self._drop_connections_lost_asleep()
                await self._drop_dead_connections()
                await self._connect_waiting_phones()
            except Exception:
                logger.debug("WiFi watch iteration failed", exc_info=True)

    async def _drop_connections_lost_asleep(self) -> None:
        """After a sleep a connection can look open for minutes although the
        phone gave it up long ago. Ask each one, USB too, for an answer."""
        from api.location import _handle_device_lost

        async def check(udid: str) -> None:
            engine = self._state.simulation_engines.get(udid)
            position = engine and engine.current_position
            try:
                if position:
                    await asyncio.wait_for(
                        engine.location_service.set(position.lat, position.lng), timeout=6)
                    return
            except Exception as e:
                logger.info("%s did not answer after the sleep: %r", udid, e)
            await _handle_device_lost(DeviceLostError(
                "Connection lost while the Mac slept", reason=DeviceLostError.REASON_TUNNEL_DEAD), udid)

        await asyncio.gather(*(
            check(udid) for udid, conn in self._state.device_manager._connections.items()
            if conn.tunnel_proxy is not None
        ))

    async def _drop_dead_connections(self) -> None:
        from api.location import _handle_device_lost
        for udid, conn in list(self._state.device_manager._connections.items()):
            self._known.add(udid)
            if conn.connection_type != "Network":
                continue
            # tunnel_proxy: opened through macOS. A WiFi tunnel of our own has
            # a watchdog in api/device.py.
            if conn.tunnel_proxy is None or is_tunnel_open(conn.rsd.service.address[0]):
                continue
            logger.warning("WiFi connection to %s ended", udid)
            await _handle_device_lost(DeviceLostError(
                "WiFi connection ended", reason=DeviceLostError.REASON_TUNNEL_DEAD), udid)

    async def _connect_waiting_phones(self) -> None:
        from api.device import MAX_DEVICES, connect_device
        from pymobiledevice3.usbmux import list_devices
        state = self._state
        connections = state.device_manager._connections

        devices = await list_devices()
        on_usb = {d.serial for d in devices if d.connection_type == "USB"}
        on_wifi = {d.serial for d in devices if d.connection_type == "Network"} - on_usb
        # One that comes back is tried right away.
        self._retry = {u: r for u, r in self._retry.items() if u in on_wifi}

        # In use again over USB: from then on WiFi may take over as before.
        state.wifi_left_by_user -= {u for u, c in connections.items() if c.connection_type == "USB"}
        waiting = on_wifi - connections.keys() - state.wifi_left_by_user
        if connections or self._known or len(waiting) > 1:
            # Every device this Mac is paired with shows up here, a tablet at
            # home too. Only the first one is taken unasked; after that it is
            # the phones in use that are waited for.
            waiting &= self._known
        for udid in waiting:
            not_before, delay = self._retry.get(udid, (0.0, RETRY_FIRST))
            if len(connections) >= MAX_DEVICES or time.monotonic() < not_before:
                continue
            logger.info("%s is on WiFi, connecting", udid)
            try:
                await asyncio.wait_for(connect_device(udid), timeout=30)
            except Exception as e:
                logger.info("Connecting to %s over WiFi failed, next try in %.0f s: %s", udid, delay, e)
                self._retry[udid] = (time.monotonic() + delay, min(delay * 2, RETRY_MAX))
                continue
            self._known.add(udid)
            self._retry.pop(udid, None)
            from main import _auto_sync_new_device_to_primary
            await _auto_sync_new_device_to_primary(udid)
