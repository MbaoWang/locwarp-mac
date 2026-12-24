// Keeps slow requests from holding up 瞬移 and the other buttons.
//
// Chromium has at most 6 requests at a time under way to one server, and the
// backend is one server. Every teleport looks up the place name and time zone
// on the internet, which takes 5 seconds or more when a service does not
// answer, and a WiFi search can take a minute. A few of those at once used up
// all 6, and the next teleport waited until one of them gave up.

class Lane {
  private running = 0;
  private readonly waiting: (() => void)[] = [];
  private readonly shared = new Map<string, Promise<unknown>>();

  constructor(
    private readonly max: number,
    /** For lookups: only the latest is still of interest, so it goes first,
     *  and the same lookup asked for twice is done once. */
    private readonly lookups: boolean,
  ) {}

  run<T>(key: string, send: () => Promise<T>): Promise<T> {
    if (!this.lookups) return this.queued(send);
    const same = this.shared.get(key);
    if (same) return same as Promise<T>;
    const result = this.queued(send).finally(() => this.shared.delete(key));
    this.shared.set(key, result);
    return result;
  }

  private async queued<T>(send: () => Promise<T>): Promise<T> {
    if (this.running < this.max) this.running++;
    else await new Promise<void>((go) => this.waiting.push(go));
    try {
      return await send();
    } finally {
      // Hand the place on, or give it back.
      const next = this.lookups ? this.waiting.pop() : this.waiting.shift();
      if (next) next();
      else this.running--;
    }
  }
}

const lookupLane = new Lane(2, true);
const wifiLane = new Lane(2, false);

/** Send now, or when its lane has room if this is one of the slow ones. */
export function inLane<T>(method: string, path: string, body: unknown, send: () => Promise<T>): Promise<T> {
  if (method === 'GET' && /^\/api\/geocode\/(reverse|timezone)\?/.test(path)) return lookupLane.run(path, send);
  // skip_connected marks the phones an automatic pass is trying. A connection
  // the user starts by hand does not wait for those.
  const automatic = path === '/api/device/wifi/tunnel/start-and-connect'
    && (body as { skip_connected?: boolean } | undefined)?.skip_connected;
  if (automatic || path.startsWith('/api/device/wifi/tunnel/discover')) return wifiLane.run(path, send);
  return send();
}
