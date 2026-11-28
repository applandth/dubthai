"""Real-time pitch / loudness tracker of the film's original audio.

Runs all the time on the captured audio (not per sentence) and keeps a continuous timeline:
every 5 ms -> pitch (Hz, 0 = no voice) and loudness (dB), indexed by source time.
Because playback is delayed, the actor's tone at any moment the dub will be heard is already known."""
import threading
import time

import numpy as np
from scipy.signal import resample_poly

FRAME_S = 0.005
SR16 = 16000


class ProsodyTracker(threading.Thread):
    def __init__(self, ring, keep_seconds=60.0, log=print):
        super().__init__(daemon=True)
        self.ring, self.log = ring, log
        self.n = int(keep_seconds / FRAME_S)
        self.f0 = np.zeros(self.n, np.float32)
        self.db = np.full(self.n, -120.0, np.float32)
        self.done = -1  # highest frame index computed
        self.lock = threading.Lock()
        self.stop_evt = threading.Event()

    # frame index i <-> source time ring.t0 + i * FRAME_S
    def _idx(self, t):
        return int(round((t - self.ring.t0) / FRAME_S))

    def run(self):
        from .browser_watch import keep_running

        keep_running(self._run, self.stop_evt, "tone tracker", self.log)

    def _run(self):
        import pyworld as pw

        while not self.stop_evt.is_set():
            time.sleep(0.05)
            if self.ring.t0 is None:
                continue
            latest = self.ring.latest_time()
            last_done = self.done
            start_i = last_done + 1
            end_i = self._idx(latest) - 2
            if end_i - start_i < 10:  # wait for >= 50 ms of new audio
                continue
            ctx = 40  # 200 ms of context before the new part (pitch tracking needs a run-up)
            t_from = self.ring.t0 + max(0, start_i - ctx) * FRAME_S
            n_frames = end_i - max(0, start_i - ctx) + 1
            x = self.ring.read(t_from, int(n_frames * FRAME_S * self.ring.sr)).mean(axis=1)
            y = resample_poly(x, 1, 3).astype(np.float64)  # 48k -> 16k
            if len(y) < 400:
                continue
            f0, _ = pw.dio(y, SR16, f0_floor=65, f0_ceil=500, frame_period=FRAME_S * 1000)
            f0 = pw.stonemask(y, f0, _, SR16)
            from .voice_match import frame_rms

            db = (20 * np.log10(frame_rms(y, SR16, len(f0)))).astype(np.float32)
            first = max(0, start_i - ctx)
            ks = np.arange(start_i, end_i + 1)
            js = ks - first
            ok = (js >= 0) & (js < len(f0))
            with self.lock:  # vectorized: the lock is held for microseconds only
                self.f0[ks[ok] % self.n] = f0[js[ok]]
                self.db[ks[ok] % self.n] = db[js[ok]]
                self.done = end_i

    def window(self, t_start, n_frames):
        """Pitch (Hz) and loudness (dB) for n_frames starting at source time t_start (5 ms frames).
        Frames not tracked yet come back as f0=0 / db=-120."""
        f0 = np.zeros(n_frames, np.float32)
        db = np.full(n_frames, -120.0, np.float32)
        if self.ring.t0 is None:
            return f0, db
        i0 = self._idx(t_start)
        with self.lock:
            lo = max(i0, self.done - self.n + 1, 0)
            hi = min(i0 + n_frames - 1, self.done)
            if hi >= lo:
                idx = np.arange(lo, hi + 1)
                f0[idx - i0] = self.f0[idx % self.n]
                db[idx - i0] = self.db[idx % self.n]
        return f0, db

    def at(self, t, span=0.15):
        """Actor's pitch right around source time t (for the on-screen meter), 0 if not speaking."""
        f0, db = self.window(t - span / 2, int(span / FRAME_S))
        v = f0[(f0 > 0) & (db > db.max() - 20)]
        return float(np.median(v)) if len(v) else 0.0
