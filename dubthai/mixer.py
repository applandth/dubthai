"""Audio output: delayed original audio (ducked) + Thai voice clips placed at the source time the actor spoke."""
import bisect
import threading
import time
import wave
from dataclasses import dataclass, field

import numpy as np


@dataclass(order=True)
class Clip:
    src_start: float
    audio: np.ndarray = field(compare=False)
    text: str = field(compare=False, default="")
    orig: str = field(compare=False, default="")
    meta: object = field(compare=False, default=None)  # WORLD analysis for the real-time tone render
    rendered: bool = field(compare=False, default=False)
    planned: float = field(compare=False, default=None)  # when it is heard (source time)
    version: int = field(compare=False, default=-1)  # tone settings it was rendered with


class Mixer:
    def __init__(self, ring, delay, sr=48000, duck=0.25, voice_gain=1.0, device=None, blocksize=960,
                 save_path=None, log=print):
        self.ring, self.delay, self.sr = ring, delay, sr
        self.duck, self.voice_gain, self.device, self.blocksize = duck, voice_gain, device, blocksize
        self.save_path, self.saved, self.log = save_path, [], log
        self.pending = []
        self.lock = threading.Lock()
        self.cur, self.cur_pos = None, 0
        self.cur_end_src = 0.0
        self.renderer = None  # VoiceMatcher: real-time tone render
        self.p = None
        self.gain = 1.0
        self.duck_until = -1e9
        self.separator = None  # VoiceRemover (optional)
        self.view = None  # shared View (play_start)
        self.holding = False  # 'change title' chosen: silent until the next movie plays
        self.use_separator = True
        self.tune_version = 0  # bumped by retune(): tone settings changed -> re-render, even the line playing now
        self.current_text = None
        self.output_latency = 0.0
        self.played = 0
        self.skipped = 0
        self._stream = None
        self._stop = threading.Event()

    def add_clip(self, src_start, audio, text="", orig="", meta=None):
        if len(audio) == 0:
            return
        with self.lock:
            bisect.insort(self.pending, Clip(src_start, audio, text, orig, meta, meta is None))

    def hold(self):
        """Change of movie: forget the lines still waiting and stay silent until the next movie starts."""
        with self.lock:
            self.pending.clear()
            self.cur, self.current_text = None, None
        self.holding = True

    def retune(self):
        """Tone settings changed: hear it right away (line playing now + lines already prepared)."""
        self.tune_version += 1

    MAX_LATE = 3.0  # s: a line that would start later than this after the actor spoke is dropped

    # ---- real-time tone: re-voice each line right before it plays, using the film's tone at that moment ----
    RENDER_AHEAD = 1.5  # s before a line is heard

    def _render_loop(self):
        from .browser_watch import keep_running

        keep_running(self._render_loop_inner, self._stop, "tone render", self.log)

    def _render_loop_inner(self):
        while not self._stop.is_set():
            time.sleep(0.03)
            if self.p is None:
                continue
            p_now = self.p
            with self.lock:
                queue = list(self.pending)
                cur = self.cur
                t = self.cur_end_src if cur is not None else p_now
            ver = self.tune_version
            if cur is not None and cur.meta is not None and cur.version != ver and cur.planned is not None:
                self._retune_playing(cur, ver)
            for clip in queue:
                planned = max(clip.src_start, t)  # when it will really be heard (after the line before it)
                if planned - p_now > self.RENDER_AHEAD:
                    break
                if not clip.rendered or (clip.meta is not None and clip.version != ver):
                    from . import diag

                    diag.event("tone-render")
                    try:
                        audio, info = self.renderer.render(clip.audio, clip.meta, planned)
                    except Exception as e:
                        audio, info = clip.audio, None
                        self.log(f"[tone] error: {e!r}")
                    with self.lock:
                        if clip in self.pending:  # not started meanwhile -> swap in the tuned version
                            clip.audio, clip.rendered, clip.planned, clip.version = audio, True, planned, ver
                    if info and info.get("actor_hz") and clip.version == ver and ver == 0:
                        self.log(f"[tone] '{clip.text[:24]}' ตามเสียงในหนังช่วงนั้น ~{info['actor_hz']:.0f}Hz "
                                 f"ขึ้นลง {info['range']:.1f}st")
                t = planned + len(clip.audio) / self.sr

    def _retune_playing(self, clip, ver):
        """Re-render the line being heard with the new settings and continue from the same spot (short crossfade)."""
        try:
            audio, _ = self.renderer.render(clip.audio, clip.meta, clip.planned)
        except Exception as e:
            self.log(f"[tone] error: {e!r}")
            clip.version = ver
            return
        with self.lock:
            if self.cur is not clip:
                return
            pos, old = self.cur_pos, clip.audio
            n = min(len(audio), len(old))
            if pos < n:
                new = audio[:n].copy()
                k = min(480, n - pos)  # 10 ms crossfade at the switch point
                w = np.linspace(0.0, 1.0, k, dtype=np.float32)
                new[pos:pos + k] = old[pos:pos + k] * (1 - w) + new[pos:pos + k] * w
                new[:pos] = old[:pos]
                clip.audio = new
            clip.version = ver

    def busy(self):
        return self.cur is not None or bool(self.pending)

    def _process(self, frames):
        now = time.monotonic()
        dur = frames / self.sr
        self.delay.skip_gaps(now)
        if self.delay.paused:  # paused from the buffer screen: silence, nothing advances
            self.delay.step(dur)
            self.p = now - self.delay.current
            out = np.zeros((frames, 2), np.float32)
            if self.save_path:
                self.saved.append(out)
            return out
        d0 = self.delay.current
        self.delay.step(dur)
        d1 = self.delay.current
        ideal = now - d0
        if self.p is None or abs(self.p - ideal) > 0.08:
            self.p = ideal
        p_start = self.p
        p_end = p_start + dur - (d1 - d0)
        self.p = p_end
        span = max(p_end - p_start, 1e-6)

        if self.holding:
            start = getattr(self.view, "play_start", None)
            if start is None or p_end < start:  # still choosing / buffering the next movie
                with self.lock:  # lines from the old movie (translated late) are never played
                    self.pending = [c for c in self.pending if start is not None and c.src_start >= start]
                out = np.zeros((frames, 2), np.float32)
                if self.save_path:
                    self.saved.append(out)
                return out
            self.holding = False
        sep = self.separator  # voice remover: film audio without the actors' voices, when ready in time
        clean = sep is not None and self.use_separator and sep.covers(p_start, p_end)
        bg = (sep.bg if clean else self.ring).read(p_start, frames, span * self.sr / frames)
        voice = np.zeros(frames, np.float32)
        i = 0
        while i < frames:
            if self.cur is None:
                with self.lock:
                    nxt = self.pending[0] if self.pending else None
                    if nxt is None or nxt.src_start > p_end:
                        break
                    self.pending.pop(0)
                k = max(i, int((nxt.src_start - p_start) / span * frames))
                late = p_start + span * k / frames - nxt.src_start
                # far too late and the delay can't grow any more (fixed buffer, or auto delay at its ceiling):
                # skip it rather than push every later line out of sync. In auto mode the delay grows instead.
                can_grow = self.delay.auto and self.delay.target < self.delay.max_delay - 0.5
                if late > self.MAX_LATE and not can_grow:
                    self.skipped += 1
                    self.log(f"[skip] ข้ามประโยคที่มาช้าเกินไป {late:.1f}s: {nxt.text[:40]}")
                    continue
                self.cur, self.cur_pos, self.current_text = nxt, 0, nxt.text
                if nxt.planned is None:
                    nxt.planned = p_start + span * k / frames
                self.cur_end_src = p_start + span * k / frames + len(nxt.audio) / self.sr
                self.played += 1
                self.log(f"[play] {nxt.text}  (ช้ากว่าจังหวะต้นฉบับ {late:+.2f}s)")
                i = min(k, frames)
                if i >= frames:
                    break
            n = min(frames - i, len(self.cur.audio) - self.cur_pos)
            voice[i:i + n] = self.cur.audio[self.cur_pos:self.cur_pos + n]
            self.cur_pos += n
            i += n
            if self.cur_pos >= len(self.cur.audio):
                self.cur, self.current_text = None, None

        if self.cur is not None or voice.any():
            self.duck_until = p_end + 0.3
        # voices already removed -> music/effects stay at full level under the dub; else duck the original
        target = (1.0 if clean else self.duck) if p_start < self.duck_until else 1.0
        ramp = np.linspace(self.gain, target, frames, dtype=np.float32)
        self.gain = target
        out = bg * ramp[:, None] + (voice * self.voice_gain)[:, None]
        np.clip(out, -1.0, 1.0, out=out)
        if self.save_path:
            self.saved.append(out.copy())
        return out

    def start(self):
        if self.renderer is not None:
            threading.Thread(target=self._render_loop, daemon=True).start()
        if self.device == "none":
            threading.Thread(target=self._null_loop, daemon=True).start()
            return
        import sounddevice as sd

        def cb(outdata, frames, time_info, status):
            try:
                outdata[:] = self._process(frames)
            except Exception as e:
                outdata.fill(0)
                self.log(f"[mixer] error: {e}")

        dev = None if self.device in (None, "") else (int(self.device) if str(self.device).isdigit() else self.device)
        self._stream = sd.OutputStream(samplerate=self.sr, channels=2, dtype="float32", blocksize=self.blocksize,
                                       device=dev, callback=cb, latency="low")
        self._stream.start()
        self.output_latency = float(self._stream.latency)

    def _null_loop(self):
        period = self.blocksize / self.sr
        nxt = time.monotonic()
        while not self._stop.is_set():
            self._process(self.blocksize)
            nxt += period
            time.sleep(max(0.0, nxt - time.monotonic()))

    def stop(self):
        self._stop.set()
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
        if self.save_path and self.saved:
            data = (np.concatenate(self.saved) * 32767).astype(np.int16)
            with wave.open(self.save_path, "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(self.sr)
                w.writeframes(data.tobytes())
            self.log(f"[mixer] saved {self.save_path}")
