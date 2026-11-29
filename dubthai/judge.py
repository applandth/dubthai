"""An AI listener that picks the best of several takes of a dubbed line.

F5 sometimes slurs or skips a word. When there is time (the buffer), we make a few takes of the line, let
Whisper listen to each, and keep the one that says the words most clearly at the right length."""
import difflib
import re
import threading

import numpy as np


def _plain(t):
    return re.sub(r"[\s.,!?…'\"“”‘’/-]+", "", t or "").lower()


class VoiceJudge:
    def __init__(self, model=None, lang="th"):
        self.model, self.lang = model, lang  # reuse the speech recognizer's model when it is loaded
        self.lock = threading.Lock()
        self._cache = {}

    def _ensure(self):
        if self.model is None:
            from faster_whisper import WhisperModel

            from .asr import add_cuda_dlls

            add_cuda_dlls()
            # int8: ~1 GB of card memory, plenty to judge clarity
            self.model = WhisperModel("large-v3-turbo", device="cuda", compute_type="int8_float16")

    def heard(self, audio, sr=48000, lang="same"):
        """What Whisper hears. lang=None: detect the language (actor audio)."""
        from scipy.signal import resample_poly

        from .gpu import LOCK as GPU

        x = resample_poly(np.asarray(audio, np.float32), 1, sr // 16000).astype(np.float32)
        with self.lock:
            self._ensure()
        with GPU, self.lock:  # card turn first: the earliest line gets it (see gpu.py)
            segs, _ = self.model.transcribe(x, language=self.lang if lang == "same" else lang, beam_size=1,
                                            vad_filter=False,
                                            condition_on_previous_text=False, without_timestamps=True)
            return "".join(s.text for s in segs)

    def score(self, audio, text, seconds=None, sr=48000):
        """1.0 = every word heard clearly and the length is right."""
        if audio is None or len(audio) == 0:
            return -1.0
        key = (id(audio), len(audio))
        if key in self._cache:
            return self._cache[key]
        clear = difflib.SequenceMatcher(None, _plain(text), _plain(self.heard(audio, sr))).ratio()
        fit = 0.0
        if seconds:
            fit = max(0.0, abs(len(audio) / sr / seconds - 1.0) - 0.15)  # within 15 % of the actor = no penalty
        s = clear - 0.5 * fit
        if len(self._cache) > 64:
            self._cache.clear()
        self._cache[key] = s
        return s
