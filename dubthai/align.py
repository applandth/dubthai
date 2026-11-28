"""Put each dubbed line where the character actually speaks, not where the subtitle happens to be on screen.

Subtitles appear a little before / stay after the speech, and one subtitle often holds two people
("- Where were you? - Out."). We listen to the film audio for that subtitle (Silero voice detector, CPU) and
  * start the dub when the voice starts, give it as long as the voice lasts,
  * split a two-person subtitle into its parts and give each part its own stretch of speech."""
import re
import threading
from dataclasses import replace

import numpy as np

VAD_SR = 16000
PAD_BEFORE, PAD_AFTER = 0.5, 0.6  # s of audio looked at around the subtitle
MIN_GAP = 0.3  # s of silence that separates two speakers / sentences
PAUSE_MIN = 0.22  # s: a breath / pause inside a line that the dub should keep


def guess_seconds(text):
    """How long a subtitle line is probably spoken (only used when the subtitle's end isn't known)."""
    return min(8.0, max(1.0, len(text or "") / 13.0)) + 0.4


def split_parts(raw):
    """'- Where were you? - Out.' -> ['Where were you?', 'Out.']; else sentences if there are several."""
    t = re.sub(r"\s+", " ", raw).strip()
    if re.match(r"^[-–—]\s*\S", t) or re.search(r"\s[-–—]\s", t):  # dialogue dashes = different speakers
        parts = [p.strip() for p in re.split(r"(?:^|\s)[-–—]\s*", t) if p.strip()]
        if len(parts) >= 2:
            return parts
    parts = [p.strip() for p in re.split(r"(?<=[.?!…])\s+(?=\S)", t) if p.strip()]
    return parts if len(parts) >= 2 else [t]


class SpeechAligner:
    def __init__(self, ring, log=print):
        self.ring, self.log = ring, log
        self._vad = None
        self.lock = threading.Lock()

    def _speech(self, t0, t1):
        """Speech stretches [(start, end)] in source time between t0 and t1."""
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        sr = self.ring.sr
        x = self.ring.read(t0, int((t1 - t0) * sr)).mean(axis=1)
        if np.abs(x).max() < 1e-3:
            return []
        step = sr // VAD_SR
        x16 = x[: len(x) // step * step].reshape(-1, step).mean(axis=1).astype(np.float32)
        opts = VadOptions(threshold=0.45, min_speech_duration_ms=150, min_silence_duration_ms=int(PAUSE_MIN * 1000),
                          speech_pad_ms=60)
        with self.lock:
            ts = get_speech_timestamps(x16, opts)
        return [(t0 + s["start"] / VAD_SR, t0 + s["end"] / VAD_SR) for s in ts]

    def align(self, utt, raw):
        """-> list of utterances (usually one) with start/end moved onto the actual speech."""
        if utt.end is None:  # subtitle read from the picture: its end is unknown -> guess, then listen
            utt = replace(utt, end=utt.start + guess_seconds(raw))
        if utt.end - utt.start < 0.2:
            return [utt]
        try:
            segs = self._speech(utt.start - PAD_BEFORE, utt.end + PAD_AFTER)
        except Exception as e:
            self.log(f"[align] {e!r}")
            return [utt]
        # speech that belongs to this subtitle: overlapping its time on screen
        segs = [s for s in segs if s[1] > utt.start - 0.2 and s[0] < utt.end - 0.05]  # speech starting after
        # the subtitle is gone belongs to the next line
        if not segs:
            return [utt]
        parts = split_parts(raw)
        if len(parts) >= 2 and len(segs) >= 2:
            groups = self._group(segs, parts)
            if groups:
                return [self._with_pauses(replace(utt, start=g[0], end=g[1], text=p), segs)
                        for p, g in zip(parts, groups)]
        return [self._with_pauses(replace(utt, start=segs[0][0], end=segs[-1][1]), segs)]

    @staticmethod
    def _with_pauses(u, segs):
        """Where the actor paused inside this line, as fractions of its length (the dub pauses there too)."""
        length = max(1e-3, u.end - u.start)
        u.pauses = [(round(((a[1] + b[0]) / 2 - u.start) / length, 3), round(b[0] - a[1], 2))  # (where, seconds)
                    for a, b in zip(segs, segs[1:])
                    if b[0] - a[1] >= PAUSE_MIN and u.start < a[1] and b[0] < u.end]
        return u

    @staticmethod
    def _group(segs, parts):
        """Split the speech stretches at the largest pauses: one group per text part (in order)."""
        n = len(parts)
        if len(segs) < n:
            return None
        gaps = sorted(range(1, len(segs)), key=lambda i: segs[i][0] - segs[i - 1][1], reverse=True)[: n - 1]
        if any(segs[i][0] - segs[i - 1][1] < MIN_GAP for i in gaps):
            return None
        cuts = [0] + sorted(gaps) + [len(segs)]
        return [(segs[a][0], segs[b - 1][1]) for a, b in zip(cuts, cuts[1:])]
