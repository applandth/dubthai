"""One graphics-card job at a time, urgent jobs first.

Translator (~8 GB), Whisper (~2.3 GB) and the F5 voice don't all fit in a 12 GB card at once. Running them
together made Windows page card memory to RAM: each job took 8-10 s instead of 1-2 s. Taking turns is far faster.
Listening to the movie and translating are URGENT (everything after them waits on them); extra voice takes and
the AI listener are not, so they never hold up the next line.
Among the not-urgent jobs the line that plays first goes first (see `for_line`): with several lines in the
works, a lock that lets any thread in made early lines wait behind later ones and the dub fell behind."""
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


class _Ctx:
    def __init__(self, urgent):
        self.urgent = urgent

    def __enter__(self):
        _TURNS.acquire(self.urgent)
        return self

    def __exit__(self, *exc):
        _TURNS.release()
        return False


LOCK = _Ctx(False)  # voice synthesis, AI listener, speaker fingerprints
URGENT = _Ctx(True)  # listening to the movie (Whisper), translation
