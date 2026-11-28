"""One graphics-card job at a time, urgent jobs first.

Translator (~8 GB), Whisper (~2.3 GB) and the F5 voice don't all fit in a 12 GB card at once. Running them
together made Windows page card memory to RAM: each job took 8-10 s instead of 1-2 s. Taking turns is far faster.
Listening to the movie and translating are URGENT (everything after them waits on them); extra voice takes and
the AI listener are not, so they never hold up the next line."""
import threading


class _GpuTurns:
    def __init__(self):
        self.cond = threading.Condition()
        self.busy = False
        self.urgent_waiting = 0

    def acquire(self, urgent=False):
        with self.cond:
            if urgent:
                self.urgent_waiting += 1
            try:
                while self.busy or (not urgent and self.urgent_waiting):
                    self.cond.wait()
            finally:
                if urgent:
                    self.urgent_waiting -= 1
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
