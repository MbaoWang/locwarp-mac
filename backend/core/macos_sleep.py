"""The Mac going to sleep, for core/macos_wifi.py. Used on macOS only."""

from __future__ import annotations

import logging
import os
import subprocess
import time

logger = logging.getLogger(__name__)


class SleepClock:
    """Tells how long the Mac slept: the wall clock goes on then, the
    monotonic one stands still."""

    def __init__(self) -> None:
        self._offset = time.time() - time.monotonic()

    def slept(self) -> float:
        """Seconds slept since the last call, 0 or close to it if none."""
        before, self._offset = self._offset, time.time() - time.monotonic()
        return max(0.0, self._offset - before)


class StayAwake:
    """Keeps an unattended Mac from falling asleep while a route is running.

    Only idle sleep: closing the lid always wins, and the display may still
    turn off.
    """

    def __init__(self) -> None:
        self._caffeinate: subprocess.Popen | None = None

    def set(self, wanted: bool) -> None:
        running = self._caffeinate is not None and self._caffeinate.poll() is None
        if wanted and not running:
            try:
                # -w: ends with this process, however that ends.
                self._caffeinate = subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())])
            except OSError:
                logger.warning("Could not keep the Mac awake", exc_info=True)
        elif not wanted and running:
            self._caffeinate.terminate()
            self._caffeinate.wait()
            self._caffeinate = None
