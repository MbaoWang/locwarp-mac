"""Exercise core/no_root_tunnel.py against simulated phones.

No iPhone and no root needed. Each simulated phone is a separate process
that answers the CDTunnel handshake and runs its own TCP/IP stack with an
echo server on it, so real IPv6/TCP crosses the tunnel:

    python backend/tests/check_no_root_tunnel.py

Uses asyncio's own event loop, like the backend (see the end of main.py).
"""

import asyncio
import json
import os
import struct
import sys
from pathlib import Path

os.environ["LOCWARP_NO_ROOT_TUNNEL"] = "0" if sys.argv[1:2] == ["phone"] else "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import no_root_tunnel as nrt  # noqa: E402
from pymobiledevice3.remote.tunnel_service import RemotePairingTcpTunnel, StartTcpTunnel  # noqa: E402

MAGIC = b"CDTunnel"
ECHO_PORT = 5000


async def phone_main(name: str, prefix: str) -> None:
    """Runs in the phone's process: the device end of its tunnels."""
    from pmd_pytcp.socket import AF_INET6, SOCK_STREAM, socket as stack_socket
    from pymobiledevice3.remote.userspace_tunnel import UserspaceTun

    async def echo(sock) -> None:
        await sock.send(name.encode() + b"\n")
        while data := await sock.recv(65536):
            await sock.send(data)
        sock.close()

    async def accept_loop(listener, tasks) -> None:
        while True:
            sock, _ = await listener.accept()
            tasks.append(asyncio.create_task(echo(sock)))

    async def tunnel(reader, writer) -> None:
        header = await reader.readexactly(10)
        await reader.readexactly(struct.unpack(">H", header[8:])[0])
        tun = UserspaceTun()
        tun.addr, tun.mtu = f"{prefix}::1", 1500
        await tun.up()
        tun.set_peer(f"{prefix}::2")
        listener = stack_socket(AF_INET6, SOCK_STREAM)
        listener.bind((tun.addr, ECHO_PORT))
        listener.listen()
        body = json.dumps({
            "clientParameters": {"address": f"{prefix}::2", "mtu": 1500},
            "serverAddress": tun.addr, "serverRSDPort": ECHO_PORT,
        }).encode()
        writer.write(MAGIC + struct.pack(">H", len(body)) + body)

        async def outbound() -> None:
            while True:
                for packet in await tun.async_read_batch():
                    if packet and packet[0] >> 4 == 6:
                        writer.write(packet)
                await writer.drain()

        tasks = [asyncio.create_task(outbound())]
        tasks.append(asyncio.create_task(accept_loop(listener, tasks)))
        try:
            while True:
                head = await reader.readexactly(40)
                tun.write(head + await reader.readexactly(struct.unpack(">H", head[4:6])[0]))
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await tun.close()
            writer.close()

    # One tunnel at a time: the plain UserspaceTun owns its process's stack.
    busy = asyncio.Lock()

    async def serve(reader, writer) -> None:
        async with busy:
            try:
                await tunnel(reader, writer)
            except asyncio.IncompleteReadError:
                writer.close()  # Hung up before the handshake.

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    print(server.sockets[0].getsockname()[1], flush=True)
    await asyncio.Event().wait()


class Phone:
    """Host-side handle of one simulated phone."""

    def __init__(self, name: str, prefix: str) -> None:
        self.name, self.prefix = name, prefix

    async def start(self) -> None:
        env = {**os.environ, "LOCWARP_NO_ROOT_TUNNEL": "0"}
        self.proc = await asyncio.create_subprocess_exec(
            sys.executable, __file__, "phone", self.name, self.prefix,
            stdout=asyncio.subprocess.PIPE, env=env,
        )
        self.port = int(await self.proc.stdout.readline())
        self.alive = True
        self.started.append(self)

    def pull_cable(self) -> None:
        self.proc.kill()
        self.alive = False

    started: list["Phone"] = []

    @classmethod
    def running(cls) -> int:
        return sum(p.alive for p in cls.started)


class Service(StartTcpTunnel):
    """Host side: pymobiledevice3's own TCP tunnel over a socket to a Phone."""

    def __init__(self, phone: Phone) -> None:
        self.phone = phone

    @property
    def remote_identifier(self) -> str:
        return self.phone.name

    def start_tcp_tunnel(self):
        return nrt.asynccontextmanager(self._start)()

    async def _start(self):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.phone.port)
        async with self._established(RemotePairingTcpTunnel(reader, writer), {}) as result:
            yield result

    async def close(self) -> None:
        pass


async def dial(tunnel):
    # The same dialer every service connection of the RSD client uses.
    rsd = nrt.make_rsd(tunnel.address, tunnel.port)
    assert rsd.is_in_process_tunnel
    return await rsd.open_connection(tunnel.address, tunnel.port)


async def check_echo(tunnel, phone: Phone, size: int = 2_000_000) -> None:
    reader, writer = await dial(tunnel)
    assert (await reader.readline()).decode().strip() == phone.name, "reached the wrong phone"
    blob = os.urandom(size)

    async def send():
        writer.write(blob)
        await writer.drain()

    _, back = await asyncio.gather(send(), reader.readexactly(size))
    assert back == blob
    writer.close()


async def main() -> None:
    phones = [Phone(f"phone{i}", f"fd00:{i}:aa") for i in range(1, 6)]
    await asyncio.gather(*(p.start() for p in phones))
    try:
        # The first tunnel starts the shared stack, which then stays.
        async with nrt.open_tunnel(Service(phones[0])) as t:
            await check_echo(t, phones[0], 1000)
        before = await leftovers()
        await checks(phones)
        await check_runner_and_device_manager(phones)
        after = await leftovers()
        assert after == before, f"leaked: (tasks, fds) went from {before} to {after}"
        print("ok   no task or file descriptor left behind")
    finally:
        for p in phones:
            if p.proc.returncode is None:
                p.proc.kill()
            await p.proc.wait()


async def leftovers() -> tuple[int, int]:
    """(tasks, open file descriptors). A phone's process holds some too, so
    they are counted out."""
    await asyncio.sleep(0.5)
    return len(asyncio.all_tasks()), len(os.listdir("/dev/fd")) - Phone.running()


async def check_runner_and_device_manager(phones: list[Phone]) -> None:
    from core import device_manager, wifi_tunnel

    async def fake_remotepairing(udid, ip, port, **kwargs):
        return Service(next(p for p in phones if p.name == udid))

    nrt.tunnel_service.create_core_device_tunnel_service_using_remotepairing = fake_remotepairing

    # A normal stop must leave the transport up until the plane is closed.
    transport_up = []
    plane_exit = nrt._us.UserspaceDialPlane.__aexit__

    async def spy(self, *exc):
        transport_up.append(not reader_task.done())
        await plane_exit(self, *exc)

    runner = wifi_tunnel.TunnelRunner()
    await runner.start("phone1", "x", 1)
    reader_task = next(t for t in asyncio.all_tasks() if t.get_name().startswith("sock-read-task"))
    nrt._us.UserspaceDialPlane.__aexit__ = spy
    await runner.stop()
    nrt._us.UserspaceDialPlane.__aexit__ = plane_exit
    assert transport_up == [True], transport_up
    assert reader_task.done() and not nrt._planes
    print("ok   stopping a WiFi tunnel closes connections before the transport")

    # Cancelled while the phone is not answering, and while still opening.
    class Proxy:
        closed = 0

        @classmethod
        async def create(cls, lockdown):
            service = Service(phones[0])

            async def close():
                cls.closed += 1

            service.close = close
            return service

    device_manager.CoreDeviceTunnelProxy = Proxy
    dm = device_manager.DeviceManager()
    delays = (0, 0.002, 0.005, 0.02, 0.5)
    for delay in delays:
        task = asyncio.create_task(dm._connect_tunnel("phone1", None, "26.0"))
        await asyncio.sleep(delay)
        task.cancel()
        await asyncio.wait({task})
        assert task.cancelled()
        assert not nrt._planes and not nrt.stack.interfaces.values(), delay
    assert Proxy.closed >= len(delays) - 1  # The first may not have begun.
    print("ok   a cancelled USB connection leaves nothing open")

    # Cancelled again while it is still cleaning up.
    for gap in (0, 0.001, 0.005, 0.02):
        before = Proxy.closed
        task = asyncio.create_task(dm._connect_tunnel("phone1", None, "26.0"))
        await asyncio.sleep(0.5)
        task.cancel()
        await asyncio.sleep(gap)
        task.cancel()
        await asyncio.wait({task})
        await asyncio.wait(device_manager._cleanups or {task}, timeout=3)
        assert task.cancelled() and Proxy.closed == before + 1, (gap, task, Proxy.closed - before)
        assert not nrt._planes and not nrt.stack.interfaces.values(), gap
    print("ok   nor does one that is cancelled twice")


async def checks(phones: list[Phone]) -> None:
    async with asyncio.timeout(90):
        # Five at once (MAX_DEVICES).
        ctxs = [nrt.open_tunnel(Service(p)) for p in phones]
        tunnels = [await c.__aenter__() for c in ctxs]
        await asyncio.gather(*(check_echo(t, p) for t, p in zip(tunnels, phones)))
        print("ok   5 tunnels at once, each reaching its own phone")

        # Closing one leaves a connection on another alone.
        reader, writer = await dial(tunnels[1])
        await reader.readline()
        await ctxs[0].__aexit__(None, None, None)
        writer.write(b"still here\n")
        assert await reader.readline() == b"still here\n"
        writer.close()
        print("ok   closing one tunnel does not disturb the others")

        # Pulled cable: a read that is waiting must end, not hang.
        reader, writer = await dial(tunnels[1])
        await reader.readline()
        waiting = asyncio.create_task(reader.read(1))
        await asyncio.sleep(0.1)
        phones[1].pull_cable()
        try:
            assert await asyncio.wait_for(waiting, 3) == b""
        except ConnectionError:
            pass
        await ctxs[1].__aexit__(None, None, None)
        await check_echo(tunnels[2], phones[2])
        print("ok   a pulled cable ends waiting reads; other phones keep working")

        # Gone in the middle of sending: the interface must not stay behind.
        lost = Phone("lost", "fd00:99:aa")
        await lost.start()
        interfaces = len(nrt.stack.interfaces.values())
        ctx = nrt.open_tunnel(Service(lost))
        reader, writer = await dial(await ctx.__aenter__())
        await reader.readline()
        lost.pull_cable()
        for _ in range(20):
            writer.write(b"x" * 1000)
            await asyncio.sleep(0.01)
        try:
            await ctx.__aexit__(None, None, None)
        except Exception as e:
            print(f"     closing raised {type(e).__name__}")
        writer.close()
        assert len(nrt.stack.interfaces.values()) == interfaces
        print("ok   a phone that vanishes while sending leaves no interface behind")

        # Reconnect repeatedly.
        for _ in range(20):
            async with nrt.open_tunnel(Service(phones[0])) as t:
                await check_echo(t, phones[0], 50_000)
        print("ok   20 reconnects")

        # Same /64 twice is refused rather than misrouted, and leaves no trace.
        twin = Phone("twin", phones[0].prefix)
        await twin.start()
        phones.append(twin)
        async with nrt.open_tunnel(Service(phones[0])) as t:
            try:
                async with nrt.open_tunnel(Service(twin)):
                    raise AssertionError("duplicate network accepted")
            except ConnectionError:
                pass
            await check_echo(t, phones[0])
        print("ok   duplicate tunnel network refused")

        # Closing everything, then opening again.
        for c in ctxs[2:]:
            await c.__aexit__(None, None, None)
        assert not nrt._planes and not nrt.stack.interfaces.values()
        async with nrt.open_tunnel(Service(phones[3])) as t:
            await check_echo(t, phones[3])
        print("ok   reopened after all tunnels were closed")


if __name__ == "__main__":
    if sys.argv[1:2] == ["phone"]:
        asyncio.run(phone_main(*sys.argv[2:4]))
    else:
        asyncio.run(main())
