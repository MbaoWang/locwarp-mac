"""Temporary: find out why a bulk transfer stalls on macOS now and then.
   stress_tmp.py LOOP ROUNDS SIZE NPHONES"""
import asyncio, os, signal, sys, time, collections
R = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "backend")
sys.path[:0] = [R, R + "/tests"]
args = sys.argv[1:]
PHONE = args[0] == "phone"
sys.argv = ["x", "phone"] if PHONE else ["x", "uvloop"]
import check_no_root_tunnel as T
T.__file__ = os.path.abspath(__file__)
from pmd_pytcp import stack
from pmd_pytcp.runtime import tx_ring as X
import pymobiledevice3.remote.userspace_tunnel as U

errs = collections.Counter(); last = collections.defaultdict(float); n_out = collections.Counter(); n_in = collections.Counter()
w = X.io_backend.writev
def writev(fd, bufs):
    try:
        r = w(fd, bufs); last["stack->pair"] = time.time(); n_out["stack->pair"] += 1; return r
    except OSError as e:
        errs[f"{type(e).__name__} {e.errno}"] += 1; raise
X.io_backend.writev = writev
rb = U.UserspaceTun.async_read_batch
async def batch(self):
    r = await rb(self); last["pair->tunnel"] = time.time(); n_out["pair->tunnel"] += len(r); return r
U.UserspaceTun.async_read_batch = batch
tw = U.UserspaceTun.write
def write(self, d):
    last["tunnel->stack"] = time.time(); n_in["tunnel->stack"] += 1; return tw(self, d)
U.UserspaceTun.write = write

def flat(o, depth=0):
    out = {}
    names = list(getattr(o, "__dict__", {})) + [s for c in type(o).__mro__ for s in getattr(c, "__slots__", ())]
    for k in names:
        try: v = getattr(o, k)
        except Exception: continue
        if isinstance(v, (int, float, bool)) or v is None: out[k] = v
        elif isinstance(v, (bytes, bytearray, list, dict, collections.deque)): out[k + "#"] = len(v)
        elif hasattr(v, "name") and hasattr(v, "value"): out[k] = v.name
        elif depth < 1 and type(v).__module__.startswith("pmd_pytcp") and k.strip("_") not in ("socket", "parent"): out[k] = flat(v, depth + 1)
    return out

def dump(who):
    now = time.time()
    print(f"==== {who} errs={dict(errs)} out={dict(n_out)} in={dict(n_in)} ago={ {k: round(now - v, 1) for k, v in last.items()} }", file=sys.stderr)
    for h in stack.interfaces.values():
        print("  if", h._ifindex, "txq", len(h._tx_ring._tx_deque), "armed", h._tx_ring._writer_armed, "sched", h._tx_ring._drain_scheduled,
              {k: v for k, v in flat(h._packet_stats_tx).items() if v and "drop" in k} if hasattr(h, "_packet_stats_tx") else "", file=sys.stderr)
    for s in stack.sockets.values():
        ses = getattr(s, "_tcp_session", None)
        if ses is not None: print("  sock", s, flat(ses), file=sys.stderr)
    for t in asyncio.all_tasks():
        c = t.get_coro(); print("  task", t.get_name(), getattr(c, "__qualname__", c), [f.f_lineno for f in t.get_stack()][-1:], file=sys.stderr)
    sys.stderr.flush()

if PHONE:
    async def pm():
        asyncio.get_running_loop().add_signal_handler(signal.SIGUSR1, dump, args[1])
        await T.phone_main(*args[1:3])
    asyncio.run(pm()); sys.exit()
loop, rounds, size, n = args[0], int(args[1]), int(args[2]), int(args[3])

async def m():
    ph = [T.Phone(f"phone{i}", f"fd00:{i}:aa") for i in range(1, n + 1)]
    await asyncio.gather(*(p.start() for p in ph))
    bad = 0
    try:
        cs = [T.nrt.open_tunnel(T.Service(p)) for p in ph]; ts = [await c.__aenter__() for c in cs]
        async def one(t, p):
            a = time.time(); task = asyncio.create_task(T.check_echo(t, p, size))
            done, _ = await asyncio.wait({task}, timeout=20)
            if not done or task.exception():
                print("STALL", p.name, task.exception() if done else "20s", flush=True)
                dump("host"); p.proc.send_signal(signal.SIGUSR1); await asyncio.sleep(1); task.cancel(); return "FAIL"
            return "%.1f" % (time.time() - a)
        for r in range(rounds):
            res = await asyncio.gather(*(one(t, p) for t, p in zip(ts, ph))); print(r, res, dict(errs), flush=True)
            if "FAIL" in res: bad = 1; break
    finally:
        for p in ph: p.proc.kill()
    os._exit(bad)
if loop == "uvloop":
    import uvloop; uvloop.run(m())
else: asyncio.run(m())
