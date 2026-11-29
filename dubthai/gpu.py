"""One graphics-card job at a time, urgent jobs first.

Translator (~8 GB), Whisper (~2.3 GB) and the F5 voice don't all fit in a 12 GB card at once. Running them
together made Windows page card memory to RAM: each job took 8-10 s instead of 1-2 s. Taking turns is far faster.
Listening to the movie and translating are URGENT (everything after them waits on them); extra voice takes and
the AI listener are not, so they never hold up the next line.
Among the not-urgent jobs the line that plays first goes first (see `for_line`): with several lines in the
works, a lock that lets any thread in made early lines wait behind later ones and the dub fell behind."""
import os
import sys
import threading
import time

_local = threading.local()


def for_line(start):
    """Jobs on this thread are for the line heard at `start` (time.monotonic): earlier lines get the card first."""
    _local.prio = start


class _GpuTurns:
    def __init__(self):
        self.cond = threading.Condition()
        self.busy = False
        self.urgent_waiting = 0
        self.waiting = {}  # not-urgent jobs waiting: ticket -> priority (smaller = sooner)
        self._ticket = 0

    def acquire(self, urgent=False):
        with self.cond:
            if urgent:
                self.urgent_waiting += 1
                try:
                    while self.busy:
                        self.cond.wait()
                finally:
                    self.urgent_waiting -= 1
            else:
                self._ticket += 1
                me = self._ticket
                self.waiting[me] = (getattr(_local, "prio", None) or time.monotonic(), me)
                try:
                    while self.busy or self.urgent_waiting or min(self.waiting.values()) != self.waiting[me]:
                        self.cond.wait()
                finally:
                    del self.waiting[me]
                    self.cond.notify_all()
            self.busy = True

    def release(self):
        with self.cond:
            self.busy = False
            self.cond.notify_all()


_TURNS = _GpuTurns()


_stats_lock = threading.Lock()
_stats = {}  # who used the card: file name -> [jobs, seconds waiting, seconds using]
_since = time.monotonic()
NAMES = {"translate": "แปล", "tts": "เสียงพากย์", "judge": "Whisper ฟังเสียง", "asr": "Whisper ฟังหนัง",
         "voice_match": "แยกเสียงคน"}


def report():
    """'การ์ดจอ 30 วิที่ผ่านมา: ใช้ 28.1 วิ (94%) | แปล 9 งาน 12.0 วิ ...' and start counting again."""
    global _since
    with _stats_lock:
        stats, span = dict(_stats), time.monotonic() - _since
        _stats.clear()
        _since = time.monotonic()
    if not stats:
        return None
    used = sum(v[2] for v in stats.values())
    parts = [f"{NAMES.get(k, k)} {v[0]} งาน ใช้ {v[2]:.1f} วิ รอคิวเฉลี่ย {v[1] / v[0]:.1f} วิ"
             for k, v in sorted(stats.items(), key=lambda kv: -kv[1][2])]
    return f"การ์ดจอ {span:.0f} วิที่ผ่านมา: ใช้งาน {used:.1f} วิ ({100 * used / max(span, 1e-3):.0f}%) | " + " | ".join(parts)


class _Ctx:
    def __init__(self, urgent):
        self.urgent = urgent
        self._t = threading.local()

    def __enter__(self):
        who = os.path.splitext(os.path.basename(sys._getframe(1).f_code.co_filename))[0]
        t0 = time.monotonic()
        _TURNS.acquire(self.urgent)
        self._t.v = (who, t0, time.monotonic())
        return self

    def __exit__(self, *exc):
        _TURNS.release()
        who, t0, t1 = self._t.v
        with _stats_lock:
            v = _stats.setdefault(who, [0, 0.0, 0.0])
            v[0] += 1
            v[1] += t1 - t0
            v[2] += time.monotonic() - t1
        return False


LOCK = _Ctx(False)  # voice synthesis, AI listener, speaker fingerprints
URGENT = _Ctx(True)  # listening to the movie (Whisper), translation
