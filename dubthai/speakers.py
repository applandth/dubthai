"""Who is speaking? Keeps a small book of the characters in the current scenes, so that
  * a clear change of voice (woman -> man, deep -> middle) starts that character's own voice at once,
  * every character keeps one consistent dub voice (their best, clearest reference clip),
  * short lines ("Thanks.") use the voice of the character who said them, not of the previous line.

Identity = OpenVoice tone-colour embedding (timbre) + typical pitch. A big pitch jump alone already means
another person; otherwise the timbre decides."""
import threading
import time

import numpy as np

SAME_TIMBRE = 0.72  # cosine similarity above this (and similar pitch) = same person (measured: same >= 0.79, different <= 0.67)
PITCH_JUMP = 4.0  # semitones: more = clearly another voice (woman/man, deep/middle)
MIN_EMBED = 0.4  # s of voice needed to judge timbre
SURE_LEN = 1.3  # s: shorter lines are matched to a known character, never start a new one
GOOD_REF = (1.5, 8.0)  # s: reference clips this long are good enough to copy a voice from


def median_pitch(x, sr):
    """Typical pitch (Hz) of voiced parts, or None."""
    try:
        import pyworld

        y = np.ascontiguousarray(x[:: max(1, sr // 16000)], dtype=np.float64)
        f0, _ = pyworld.dio(y, 16000, f0_floor=60, f0_ceil=600, frame_period=10)
        v = f0[f0 > 0]
        return float(np.median(v)) if len(v) >= 8 else None
    except Exception:
        return None


def semitones(a, b):
    return abs(12 * np.log2(a / b)) if a and b else 0.0


class Speaker:
    def __init__(self, sid, emb, f0, now):
        self.id, self.emb, self.f0, self.seen, self.lines = sid, emb, f0, now, 0
        self.ref = None  # (audio, text, quality) best clip to copy this character's voice from

    @property
    def male(self):
        return self.f0 is not None and self.f0 < 160

    def label(self):
        return f"คนที่ {self.id} ({'ชาย' if self.male else 'หญิง' if self.f0 else '?'})"


class SpeakerBook:
    def __init__(self, embed, sr, log=print, keep=8):
        self.embed, self.sr, self.log, self.keep = embed, sr, log, keep  # embed(audio) -> vector or None
        self.people = []
        self.lock = threading.Lock()
        self._next = 1

    def _embedding(self, x):
        if len(x) < MIN_EMBED * self.sr:
            return None
        try:
            e = np.asarray(self.embed(x), np.float32).ravel()
            n = float(np.linalg.norm(e))
            return e / n if n > 0 else None
        except Exception:
            return None

    def identify(self, audio, text=""):
        """Which character said this line (voice-only audio). Creates a new one for a clearly new voice."""
        x = np.asarray(audio, np.float32)
        if len(x) == 0 or float(np.abs(x).max()) < 1e-3:
            return None
        f0, emb, now = median_pitch(x, self.sr), self._embedding(x), time.monotonic()
        dur = len(x) / self.sr
        sure = dur >= SURE_LEN  # long enough to judge pitch and timbre reliably
        with self.lock:
            best, best_score = None, -9.0
            for p in self.people:
                diff = semitones(f0, p.f0) if f0 and p.f0 else 0.0
                if sure and diff > PITCH_JUMP:
                    continue  # clearly another voice
                score = float(np.dot(emb, p.emb)) if emb is not None and p.emb is not None else 0.5
                score -= 0.03 * diff if not sure else 0.0
                score -= 0.02 * min(5.0, (now - p.seen) / 60)  # recent speakers are more likely
                if score > best_score:
                    best, best_score = p, score
            if not sure:  # a short line never starts a new character: whoever it sounds most like
                if best is None:
                    return None
                best.seen, best.lines = now, best.lines + 1
                return best
            known = best is not None and (emb is None or best.emb is None or best_score >= SAME_TIMBRE)
            if not known:
                best = Speaker(self._next, emb, f0, now)
                self._next += 1
                self.people.append(best)
                if len(self.people) > self.keep:  # forget whoever has been silent longest
                    self.people.remove(min(self.people, key=lambda p: p.seen))
                self.log(f"[speaker] เสียงใหม่ {best.label()} ~{f0 or 0:.0f}Hz")
            else:
                if emb is not None:
                    best.emb = emb if best.emb is None else _unit(0.85 * best.emb + 0.15 * emb)
                if f0:
                    best.f0 = f0 if best.f0 is None else 0.8 * best.f0 + 0.2 * f0
            best.seen, best.lines = now, best.lines + 1
            if GOOD_REF[0] <= dur <= GOOD_REF[1]:
                q = min(dur, 5.0) - 0.5 * abs(dur - 4.0) / 4.0  # ~3-6 s clips are the best references
                if best.ref is None or q >= best.ref[2]:
                    best.ref = (x.copy(), text, q)
            return best

    def reset(self):
        with self.lock:
            self.people.clear()


def _unit(v):
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else v


def match_eq(dub, scene, sr, max_db=6.0):
    """Shape the dub's tone (long-term spectrum) toward the voice in the scene, gently (+/- max_db, smooth),
    and take a little off the 2-4 kHz 'AI shine'. Makes the dub sit in the movie instead of on top of it."""
    dub = np.asarray(dub, np.float32)
    scene = np.asarray(scene, np.float32)
    if len(dub) < sr // 4 or len(scene) < sr // 4:
        return dub
    n = 2048

    def ltas(x):
        frames = len(x) // n
        if frames < 1:
            return None
        spec = np.abs(np.fft.rfft(x[: frames * n].reshape(frames, n) * np.hanning(n), axis=1)) ** 2
        energy = spec.sum(axis=1)
        keep = energy > np.percentile(energy, 40)  # loud (speech) frames only
        return spec[keep].mean(axis=0) + 1e-12 if keep.any() else None

    a, b = ltas(dub), ltas(scene)
    if a is None or b is None:
        return dub
    freqs = np.fft.rfftfreq(n, 1 / sr)
    gain_db = 10 * np.log10(b / a)
    gain_db -= np.median(gain_db[(freqs > 300) & (freqs < 3000)])  # tone only, loudness is matched elsewhere
    k = 25  # smooth over ~ +/- 300 Hz: a broad tilt, not a comb filter
    gain_db = np.convolve(gain_db, np.ones(k) / k, mode="same")
    gain_db = np.clip(gain_db, -max_db, max_db)
    gain_db[(freqs < 80)] = np.minimum(gain_db[(freqs < 80)], 0)  # never boost rumble
    gain_db -= 2.0 * np.exp(-(((freqs - 3000) / 900) ** 2))  # soften the synthetic 2-4 kHz edge
    gain_db *= 0.7  # partway only: keep the dub clear
    # apply with overlap-add filtering
    g = 10 ** (gain_db / 20)
    hop = n // 2
    win = np.hanning(n).astype(np.float32)
    pad = np.concatenate([np.zeros(hop, np.float32), dub, np.zeros(n, np.float32)])
    out = np.zeros_like(pad)
    norm = np.zeros_like(pad)
    for i in range(0, len(pad) - n, hop):
        seg = pad[i:i + n] * win
        out[i:i + n] += np.fft.irfft(np.fft.rfft(seg) * g, n).astype(np.float32) * win
        norm[i:i + n] += win ** 2
    out = out / np.maximum(norm, 1e-6)
    out = out[hop:hop + len(dub)]
    peak = float(np.abs(out).max())
    return (out * (min(1.0, 0.98 / peak) if peak > 0 else 1.0)).astype(np.float32)
