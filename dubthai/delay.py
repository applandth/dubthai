"""Controls how far playback (video + original audio) lags behind the live source, incl. pause/resume.

playback position p = now - current.
  * target/current: in auto mode current slides toward target (= worst processing latency + margin);
    with a fixed buffer (e.g. 120 s) auto is off and the delay simply stays there.
  * pause: p stops (current grows with the wall clock). The browser is paused at the same moment, so the
    source records a 'gap' (silence / frozen picture) that is skipped when playback reaches it."""
import threading
from collections import deque


class DelayController:
    def __init__(self, initial=3.0, auto=True, min_delay=1.5, max_delay=15.0, margin=0.6, slew=0.12):
        self.current = self.target = float(initial)
        self.auto = auto
        self.min_delay, self.max_delay = min_delay, max_delay
        self.margin, self.slew = margin, slew
        self.latencies = deque(maxlen=10)
        self.last_latency = None
        self.lock = threading.Lock()
        self.paused = False
        self.gaps = []  # [(src_start, src_end)] stretches of source recorded while paused -> skipped
        self._pause_src = None
        # fixed buffer: when dubbing runs slower than the buffer, the picture waits for it (like a video site
        # buffering) instead of skipping every line. waiting = True while it waits.
        self.rebuffer = False
        self.waiting = False

    def _clamp(self, v):
        return max(self.min_delay, min(self.max_delay, v))

    def report_latency(self, latency):
        with self.lock:
            self.latencies.append(latency)
            self.last_latency = latency
            if self.auto:
                self.target = self._clamp(max(self.latencies) + self.margin)

    REBUFFER_MARGIN = 10.0  # s of extra buffer added each time the dub falls behind

    def need(self, age):
        """A line that started `age` s ago (source time) is still not ready: make sure the picture is far
        enough behind to wait for it."""
        if self.auto or not self.rebuffer:
            return
        with self.lock:
            if age + 3.0 > self.target and self.target < self.max_delay:
                self.target = self._clamp(age + self.REBUFFER_MARGIN)

    def adjust(self, delta):
        with self.lock:
            self.auto = False
            self.target = self._clamp(self.target + delta)

    def toggle_auto(self):
        with self.lock:
            self.auto = not self.auto
            if self.auto and self.latencies:
                self.target = self._clamp(max(self.latencies) + self.margin)

    def step(self, dt):
        if self.paused:  # playback frozen: the delay grows with the clock
            self.current += dt
            self.target += dt
            return
        if self.rebuffer and not self.auto and self.target - self.current > 0.3:
            self.waiting = True  # the picture holds still until the dub has caught up
            self.current = min(self.target, self.current + dt)
            return
        self.waiting = False
        diff = self.target - self.current
        m = (self.slew * 2 if abs(diff) > 1.5 else self.slew) * dt  # catch up faster when far off
        self.current += max(-m, min(m, diff))

    # ---- pause / resume (the browser is paused at the same time by the caller) ----
    def pause(self, now):
        with self.lock:
            if not self.paused:
                self.paused = True
                self._pause_src = now  # live source time the browser stopped at

    def resume(self, now):
        with self.lock:
            if self.paused:
                self.paused = False
                if self._pause_src is not None and now - self._pause_src > 0.05:
                    self.gaps.append((self._pause_src, now))

    def skip_gaps(self, now):
        """When playback reaches a stretch recorded while paused, jump over it."""
        if not self.gaps:
            return
        p = now - self.current
        with self.lock:
            for g in list(self.gaps):
                if g[1] <= p:
                    self.gaps.remove(g)
                elif g[0] <= p < g[1]:
                    # (a pause made on the web page longer than the delay: keep at least min_delay of buffer)
                    jump = min(g[1] - p, max(0.0, self.current - self.min_delay))
                    self.current -= jump
                    self.target -= jump
                    self.gaps.remove(g)

    @property
    def max_recent(self):
        return max(self.latencies) if self.latencies else None
