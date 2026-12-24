"""iOS 17+ tunnels without root, used on macOS.

A tunnel normally needs a kernel network interface, which only root may
create. On Windows the installer asks for administrator rights; on macOS
that would mean typing the login password at every launch and leaving
root-owned files in the home folder. pymobiledevice3 ships a TCP/IP stack
that runs inside the process instead (``UserspaceTun``), but its version
starts and stops the whole stack with each tunnel, so only one can exist at
a time. LocWarp drives several iPhones at once, and also opens a WiFi tunnel
to a phone while its USB tunnel is still up.

The stack itself is multi-homed: it routes by the /64 each tunnel brings.
Here it is started once and every tunnel adds and removes its own interface.

On platforms where this is off, :func:`open_tunnel` and :func:`make_rsd`
behave exactly like the plain pymobiledevice3 calls they wrap.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import sys
from contextlib import asynccontextmanager, suppress

import pymobiledevice3.remote.tunnel_service as tunnel_service
from pymobiledevice3.remote.remote_service_discovery import RemoteServiceDiscoveryService

logger = logging.getLogger(__name__)

# The variable is for exercising this path on a development machine that is
# not a Mac.
ENABLED = sys.platform == "darwin" or os.environ.get("LOCWARP_NO_ROOT_TUNNEL") == "1"

# Device tunnel address -> dial plane. The address exists only inside this
# process, so connections to it have to go through the plane's dialer.
_planes: dict = {}

if ENABLED:
    from pmd_net_addr import Ip6Address, Ip6IfAddr, MacAddress
    from pmd_pytcp import stack
    from pmd_pytcp.lib.interface_layer import InterfaceLayer
    from pmd_pytcp.lib.io_backend import register_interface_fd, unregister_interface_fd
    from pymobiledevice3.remote import userspace_tunnel as _us

    _stack_started = False
    # Serializes interface add / remove, which touch the shared stack.
    _stack_lock = asyncio.Lock()

    async def _ensure_stack() -> None:
        """Start the shared stack on first use. It keeps running with no
        interfaces between tunnels, and ends with the event loop."""
        global _stack_started
        if _stack_started:
            return
        stack.init(sysctls={"icmp6.default.accept_dad": 0, **_us.throughput_sysctls()})
        await stack.start()
        _stack_started = True

    class SharedStackTun(_us.UserspaceTun):
        """``UserspaceTun`` that is one interface of the shared stack instead
        of owning the stack."""

        _fd_registered = False

        async def up(self) -> None:
            self._mtu = min(self._mtu, _us.INTERFACE_MTU)
            network = ipaddress.ip_interface(f"{self._addr}/64").network
            async with _stack_lock:
                await _ensure_stack()
                # Each tunnel gets a random /64 from the phone. Two equal ones
                # would make the stack send one phone's traffic to the other.
                for host in stack.local_ip6_hosts():
                    if ipaddress.ip_address(str(host.address)) in network:
                        raise ConnectionError(f"tunnel network {network} is already in use")
                register_interface_fd(self._pend)
                self._fd_registered = True
                self._ifidx = stack.add_interface(
                    fd=self._pend.fileno(),
                    layer=InterfaceLayer.L2,
                    mac_address=MacAddress(_us._STACK_MAC),
                    mtu=self._mtu,
                    ip6_support=True,
                    ip6_host=Ip6IfAddr(f"{self._addr}/64"),
                    ip6_lla_autoconfig=True,
                    ip6_gua_autoconfig=False,
                    ip4_support=False,
                )
                self._link = stack.link.interface(self._ifidx)
                # The address is installed by the stack's own tasks a moment
                # later; connecting before that fails.
                target = Ip6Address(self._addr)
                deadline = asyncio.get_running_loop().time() + 5
                while not any(h.address == target for h in stack.local_ip6_hosts()):
                    if asyncio.get_running_loop().time() > deadline:
                        raise ConnectionError(f"tunnel address {self._addr} was not assigned")
                    await asyncio.sleep(0)

        async def close(self) -> None:
            if self._closed:
                return
            self._closed = True
            self._link = None
            if self._nudge_timer is not None:
                self._nudge_timer.cancel()
                self._nudge_timer = None
            try:
                async with _stack_lock:
                    if self._ifidx is not None:
                        iface = stack.remove_interface(self._ifidx)
                        # Let its worker tasks end before their fd is closed.
                        for part in (iface, *(getattr(iface, name, None) for name in (
                                "_dhcp6_client", "_arp_cache", "_nd_cache"))):
                            wait_stopped = getattr(part, "wait_stopped", None)
                            if wait_stopped is not None:
                                await wait_stopped()
            except Exception:
                logger.warning("Removing the tunnel interface failed", exc_info=True)
            finally:
                if self._fd_registered:
                    unregister_interface_fd(self._pend)
                for s in (self._peer, self._pend):
                    with suppress(OSError):
                        s.close()

    # The one place pymobiledevice3 creates a tunnel interface.
    tunnel_service.create_tun_device = lambda interface_name="": SharedStackTun(interface_name)


@asynccontextmanager
async def open_tunnel(service):
    """``service.start_tcp_tunnel()``, reachable without root where needed.

    Args:
        service: a connected ``CoreDeviceTunnelProxy`` or
            ``RemotePairingTunnelService``.

    Yields:
        The ``TunnelResult``. Connect to it with :func:`make_rsd`.
    """
    if not ENABLED:
        async with service.start_tcp_tunnel() as result:
            yield result
        return
    tun = None
    try:
        async with service.start_tcp_tunnel() as result:
            tun = result.client.tun
            tun.set_peer(result.address)
            plane = _us.UserspaceDialPlane(tun, result.address)
            closing = False

            async def _close_when_transport_dies() -> None:
                # Nothing else notices a pulled cable: the relays' other end is
                # this process, so reads on them would wait forever.
                await result.client.wait_closed()
                if closing:
                    # wait_closed() swallows the cancellation from below.
                    return
                logger.info("Tunnel transport to %s closed", result.address)
                await plane.__aexit__(None, None, None)

            watcher = asyncio.create_task(_close_when_transport_dies())
            _planes[result.address] = plane
            try:
                yield result
            finally:
                closing = True
                if _planes.get(result.address) is plane:
                    del _planes[result.address]
                # Before the watcher: cancelling it also ends the tunnel's read
                # task, and closing the plane still has goodbyes to send.
                try:
                    await plane.__aexit__(None, None, None)
                finally:
                    watcher.cancel()
                    await asyncio.wait({watcher})
    finally:
        # Normally done already. pymobiledevice3 skips it when its own tasks
        # ended with an error, and the interface would stay in the stack.
        if tun is not None:
            await tun.close()


def is_tunnel_open(address: str) -> bool:
    """Whether the tunnel to this device address still has its transport."""
    plane = _planes.get(address)
    return plane is not None and not plane._closing


def make_rsd(address: str, port: int) -> RemoteServiceDiscoveryService:
    """An unconnected RSD client for a tunnel opened with :func:`open_tunnel`."""
    plane = _planes.get(address)
    if plane is None:
        return RemoteServiceDiscoveryService((address, port))
    return RemoteServiceDiscoveryService((address, port), open_connection=plane.dial)
