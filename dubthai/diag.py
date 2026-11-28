"""Optional frame-flow diagnostics (set DUBTHAI_DIAG=1): where do pictures freeze?"""
import os
import threading
import time

ENABLED = os.environ.get("DUBTHAI_DIAG") == "1"
_lock = threading.Lock()
_cap, _shown, _loop = [], [], []
_events = []


def cap(ts):
    if ENABLED:
        with _lock:
            _cap.append(ts)


def shown(src_ts):
    if ENABLED:
        with _lock:
            _shown.append((time.monotonic(), src_ts))


def loop(ms):
    if ENABLED:
        with _lock:
            _loop.append(ms)


def event(name):
    if ENABLED:
        with _lock:
            _events.append((time.monotonic(), name))


def gil_watch(path, stall_s=0.1):
    """If no Python thread can run for stall_s (something holds the GIL), faulthandler's C watchdog dumps
    every thread's stack to `path` - showing exactly what blocked everything."""
    import faulthandler

    f = open(path, "w", encoding="utf-8")

    def run():
        while True:
            faulthandler.dump_traceback_later(stall_s, repeat=False, file=f)
            time.sleep(0.01)
            faulthandler.cancel_dump_traceback_later()
            f.flush()

    threading.Thread(target=run, daemon=True).start()


def report_loop(log=print, every=10.0):
    if not ENABLED:
        return
    gil_watch(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples", "gil_stalls.txt"))

    def run():
        while True:
            time.sleep(every)
            with _lock:
                c, s, lp, ev = list(_cap), list(_shown), list(_loop), list(_events)
                _cap.clear(), _shown.clear(), _loop.clear(), _events.clear()
            cg = [(b - a) * 1000 for a, b in zip(c, c[1:])]
            wall = [(b[0] - a[0]) * 1000 for a, b in zip(s, s[1:])]
            src = [(b[1] - a[1]) * 1000 for a, b in zip(s, s[1:])]
            big = [f"{w:.0f}ms(src {g:.0f}ms)" for w, g in zip(wall, src) if w > 150 or g > 150][:6]
            log(f"[diag] capture {len(c)} fr, max gap {max(cg, default=0):.0f}ms, >150ms: {sum(g > 150 for g in cg)} | "
                f"shown {len(s)} fr, max wall gap {max(wall, default=0):.0f}ms, max src gap {max(src, default=0):.0f}ms "
                f"{' '.join(big)} | player loop max {max(lp, default=0):.0f}ms | events {[n for _, n in ev][:8]}")

    threading.Thread(target=run, daemon=True).start()
