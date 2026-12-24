"""Temporary: how long does a small request take on macOS, also after a pause.
   latency.py LOOP"""
import asyncio, os, sys, time
R = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "backend")
loop = sys.argv[1]; sys.argv = ["x"]; sys.path[:0] = [R, R + "/tests"]
import check_no_root_tunnel as T
T.__file__ = R + "/tests/check_no_root_tunnel.py"

async def m():
    p = T.Phone("phone1", "fd00:1:aa"); await p.start()
    async with T.nrt.open_tunnel(T.Service(p)) as t:
        r, w = await T.dial(t); await r.readline()
        async def one():
            a = time.perf_counter(); w.write(b"x" * 200); await asyncio.wait_for(r.readexactly(200), 40)
            return (time.perf_counter() - a) * 1000
        async def many(n, pause):
            q = []
            for _ in range(n):
                await asyncio.sleep(pause); q.append(await one())
            q.sort(); print(f"{loop:8} {n} requests, {pause:g} s apart: median {q[n // 2]:.1f} ms, worst {[round(x) for x in q[-4:]]}", flush=True)
        await many(3000, 0); await many(300, 0.02); await many(40, 1); await many(3, 12); await many(1, 40)
    p.proc.kill(); os._exit(0)
if loop == "uvloop":
    import uvloop; uvloop.run(m())
else: asyncio.run(m())
