"""Streaming English speech recognition: Silero VAD cuts utterances, faster-whisper transcribes them."""
import os
import queue
import threading
import time
from dataclasses import dataclass
from typing import Optional

import numpy as np

ASR_SR = 16000
JUNK = {"thank you.", "thanks for watching!", "thank you for watching.", "you", "bye.", "."}


def add_cuda_dlls():
    """ctranslate2 on Windows needs cuBLAS/cuDNN DLLs; torch's CUDA wheel ships them."""
    try:
        import torch

        d = os.path.join(os.path.dirname(torch.__file__), "lib")
        if os.path.isdir(d):
            os.add_dll_directory(d)
            os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass


@dataclass
class Utterance:
    start: float  # source time the speech / subtitle started
    end: Optional[float]  # source time it ended (None if unknown)
    text: str
    lang: str
    detected_at: float


class SpeechRecognizer(threading.Thread):
    def __init__(self, on_utterance, model="large-v3-turbo", device="cuda", language="en",
                 max_seg=7.0, min_silence=0.45, log=print):
        super().__init__(daemon=True)
        add_cuda_dlls()
        from faster_whisper import WhisperModel

        self.model = WhisperModel(model, device=device, compute_type="float16" if device == "cuda" else "int8")
        self.on_utterance, self.language, self.log = on_utterance, language, log
        self.max_seg, self.min_silence = max_seg, min_silence
        self.q = queue.Queue()
        self.stop_evt = threading.Event()
        self.flush_evt = threading.Event()

    def feed(self, ts, pcm48_stereo):
        self.q.put((ts, pcm48_stereo.mean(axis=1)))

    def flush(self):
        self.flush_evt.set()

    def warmup(self):
        self._transcribe(np.zeros(ASR_SR, np.float32))

    def _transcribe(self, audio):
        from .gpu import URGENT as GPU

        with GPU:  # take turns with the translator / voice (see gpu.py)
            return self._transcribe_now(audio)

    def _transcribe_now(self, audio):
        segs, _ = self.model.transcribe(
            audio, language=self.language, beam_size=5, vad_filter=False,
            condition_on_previous_text=False, without_timestamps=True)
        parts = []
        for s in segs:
            if s.no_speech_prob > 0.6 and s.avg_logprob < -0.8:
                continue
            if s.avg_logprob < -1.2:
                continue
            parts.append(s.text.strip())
        text = " ".join(parts).strip()
        if text.lower() in JUNK and len(audio) < 2 * ASR_SR:
            return ""
        return text

    def run(self):
        from .browser_watch import keep_running

        keep_running(self._run, self.stop_evt, "speech", self.log)

    def _run(self):
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        opts = VadOptions(threshold=0.5, min_silence_duration_ms=int(self.min_silence * 1000),
                          speech_pad_ms=120, min_speech_duration_ms=200)
        buf = np.zeros(0, np.float32)
        buf_t0 = None
        rem = np.zeros(0, np.float32)
        last_vad = 0.0
        while not self.stop_evt.is_set():
            chunks = []
            try:
                chunks.append(self.q.get(timeout=0.2))
                while True:
                    chunks.append(self.q.get_nowait())
            except queue.Empty:
                pass
            for ts, m in chunks:
                if buf_t0 is None:
                    buf_t0 = ts
                m = np.concatenate([rem, m])
                k = len(m) // 3 * 3
                rem = m[k:]
                buf = np.concatenate([buf, m[:k].reshape(-1, 3).mean(axis=1).astype(np.float32)])

            flushing = self.flush_evt.is_set()
            now = time.monotonic()
            if buf_t0 is None or (now - last_vad < 0.3 and not flushing) or len(buf) < int(0.6 * ASR_SR):
                continue
            last_vad = now
            n = len(buf)
            speech = get_speech_timestamps(buf, opts)
            if not speech:
                keep = int(0.5 * ASR_SR)
                if n > keep:
                    buf, buf_t0 = buf[n - keep:], buf_t0 + (n - keep) / ASR_SR
                continue

            tail_ok = n - int((self.min_silence + 0.15) * ASR_SR)
            commit = [s for s in speech if s["end"] <= tail_ok]
            if flushing:
                commit = speech
            elif not commit and n - speech[0]["start"] > self.max_seg * ASR_SR:
                commit = [{"start": speech[0]["start"], "end": n}]  # force-cut a very long sentence
            if not commit:
                continue

            for s in commit:
                audio = buf[s["start"]:s["end"]]
                t_start, t_end = buf_t0 + s["start"] / ASR_SR, buf_t0 + s["end"] / ASR_SR
                text = self._transcribe(audio)
                if text:
                    self.on_utterance(Utterance(t_start, t_end, text, self.language, time.monotonic()))
            cut = commit[-1]["end"]
            buf, buf_t0 = buf[cut:], buf_t0 + cut / ASR_SR
            if flushing:
                self.flush_evt.clear()
