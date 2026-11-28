"""Timestamped buffers for delayed playback (all times are time.monotonic() seconds)."""
import threading
from collections import deque

import cv2
import numpy as np


class AudioRing:
    """Continuous audio stream; sample i was captured at t0 + i/sr."""

    def __init__(self, sr=48000, channels=2, max_seconds=30.0):
        self.sr, self.ch = sr, channels
        self.size = int(sr * max_seconds)
        self.buf = np.zeros((self.size, channels), np.float32)
        self.t0 = None
        self.written = 0
        self.lock = threading.Lock()

    def write(self, ts, samples):
        n = len(samples)
        if n == 0:
            return
        with self.lock:
            if self.t0 is None:
                self.t0 = ts
            start = self.written % self.size
            end = start + n
            if end <= self.size:
                self.buf[start:end] = samples
            else:
                k = self.size - start
                self.buf[start:] = samples[:k]
                self.buf[: n - k] = samples[k:]
            self.written += n

    def latest_time(self):
        with self.lock:
            return None if self.t0 is None else self.t0 + self.written / self.sr

    def read(self, t_start, frames, step=1.0):
        """Read `frames` samples starting at source time t_start, advancing `step` input samples per output sample."""
        out = np.zeros((frames, self.ch), np.float32)
        with self.lock:
            if self.t0 is None:
                return out
            pos = (t_start - self.t0) * self.sr + np.arange(frames) * step
            lo = max(0, self.written - self.size + 1)
            hi = self.written - 1
            valid = (pos >= lo) & (pos < hi)
            if not valid.any():
                return out
            p = pos[valid]
            i = p.astype(np.int64)
            f = (p - i)[:, None].astype(np.float32)
            a = self.buf[i % self.size]
            b = self.buf[(i + 1) % self.size]
            out[valid] = a + (b - a) * f
        return out


class VideoBuffer:
    """Frames stored as JPEG so several seconds of HD video fit in little RAM."""

    def __init__(self, max_seconds=20.0, jpeg_quality=94):
        self.q = deque()
        self.lock = threading.Lock()
        self.max_seconds = max_seconds
        self.params = [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality]

    def push(self, ts, frame, meta=None):
        ok, enc = cv2.imencode(".jpg", frame, self.params)
        if not ok:
            return
        with self.lock:
            if self.q and ts < self.q[-1][0]:  # encoded by another worker a little out of order: keep sorted
                i = len(self.q)
                while i > 0 and self.q[i - 1][0] > ts:
                    i -= 1
                self.q.insert(i, (ts, enc, meta))
            else:
                self.q.append((ts, enc, meta))
            while self.q and ts - self.q[0][0] > self.max_seconds:
                self.q.popleft()

    def get(self, t):
        """Newest frame captured at or before source time t."""
        with self.lock:
            while len(self.q) > 1 and self.q[1][0] <= t:
                self.q.popleft()
            if self.q and self.q[0][0] <= t:
                return self.q[0]
        return None

    def peek(self, t):
        """Like get() but without dropping anything (used to decode the next frame ahead of time)."""
        with self.lock:
            best = None
            for item in self.q:
                if item[0] <= t:
                    best = item
                else:
                    break
            return best

    def __len__(self):
        return len(self.q)
