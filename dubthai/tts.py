"""Thai text-to-speech. EdgeTTS = Microsoft neural voices (needs internet).
A voice-cloning engine (e.g. F5-TTS-THAI) can be added later with the same synth_fit() interface."""
import asyncio
import io
import os
import time

import numpy as np


def decode_audio_bytes(data, sr):
    import av

    chunks = []
    with av.open(io.BytesIO(data)) as c:
        res = av.AudioResampler(format="flt", layout="mono", rate=sr)
        for f in c.decode(audio=0):
            for r in res.resample(f):
                chunks.append(r.to_ndarray().reshape(-1))
        for r in res.resample(None):
            chunks.append(r.to_ndarray().reshape(-1))
    return np.concatenate(chunks).astype(np.float32) if chunks else np.zeros(0, np.float32)


def trim_silence(a, sr, thr=0.01):
    idx = np.flatnonzero(np.abs(a) > thr)
    if len(idx) == 0:
        return a[:0]
    return a[max(0, idx[0] - int(0.005 * sr)): idx[-1] + int(0.01 * sr)]


FALLBACKS = {"th": ["th-TH-NiwatNeural", "th-TH-PremwadeeNeural", "en-US-AvaMultilingualNeural"],
             "en": ["en-US-JennyNeural", "en-US-GuyNeural", "en-US-AvaNeural"]}


from concurrent.futures import ThreadPoolExecutor  # noqa: E402

_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="tts")


class EdgeTTS:
    def __init__(self, voice="th-TH-NiwatNeural", sr=48000, fallback=True, lang=None):
        self.voice, self.sr = voice, sr
        lang = lang or voice[:2]  # language being spoken (a multilingual en-US voice can speak Thai)
        self.voices = [voice] + ([v for v in FALLBACKS.get(lang, []) if v != voice] if fallback else [])

    def _bytes(self, text, rate, pitch=0, voices=None):
        last = None
        voices = list(voices or []) + [v for v in self.voices if v not in (voices or [])]
        if len(voices) >= 2:
            # Some voices take ~3 s to refuse a sentence (server-side NoAudioReceived), so ask the first
            # two voices at the same time and use the backup only if the preferred one fails.
            # (Never wait for the request we don't need.)
            futs = [_POOL.submit(self._bytes_voice, text, rate, v, pitch) for v in voices[:2]]
            for fut in futs:
                try:
                    return fut.result(timeout=15)
                except Exception as e:
                    last = e
            voices = voices[2:]
        for v in voices:  # some voices reject certain sentences (server-side NoAudioReceived)
            try:
                return self._bytes_voice(text, rate, v, pitch)
            except Exception as e:
                last = e
        raise RuntimeError(last)

    def _bytes_voice(self, text, rate, voice, pitch=0):
        import edge_tts

        async def go():
            comm = edge_tts.Communicate(text, voice, rate=f"{rate:+d}%", pitch=f"{pitch:+d}Hz")
            out = bytearray()
            async for ch in comm.stream():
                if ch["type"] == "audio":
                    out += ch["data"]
            return bytes(out)

        from edge_tts.exceptions import NoAudioReceived

        last = None
        for attempt in range(2):  # the service occasionally drops a request
            try:
                data = asyncio.run(go())
                if data:
                    return data
            except NoAudioReceived as e:  # this voice refuses this sentence: retrying won't help, try next voice
                raise RuntimeError(e)
            except Exception as e:
                last = e
            time.sleep(0.3 * (attempt + 1))
        raise RuntimeError(last or "no audio")

    def synth(self, text, rate=0, pitch=0, voices=None, pauses=None):
        if not any(ch.isalnum() for ch in text):
            return np.zeros(0, np.float32)
        if "/" in text:  # pause marks: say each piece, exact silence between ("/" = 0.2 s)
            from .spoken import split_pauses

            out = []
            for piece, gap in split_pauses(text):
                a = self.synth(piece, rate, pitch, voices)
                out += [a, np.zeros(int(gap * self.sr), np.float32)]
            return np.concatenate(out) if out else np.zeros(0, np.float32)
        try:
            data = self._bytes(text, rate, pitch, voices)
        except Exception as e:
            print(f"[tts] error: {e}")
            return np.zeros(0, np.float32)
        return trim_silence(decode_audio_bytes(data, self.sr), self.sr) if data else np.zeros(0, np.float32)

    def synth_fit(self, text, slot=None, max_rate=50, pitch=0, voices=None, pauses=None):
        """Synthesize; if longer than the original line (slot seconds), speak faster to fit."""
        a = self.synth(text, 0, pitch, voices)
        if slot and slot > 0.3 and len(a):
            d = len(a) / self.sr
            if d > slot * 1.08:
                rate = int(min(max_rate, (d / slot - 1) * 100 + 3))
                b = self.synth(text, rate, pitch, voices)
                if len(b):
                    a = b
        return a


# ---------------------------------------------------------------------------------------------------------------
# F5-TTS-THAI: natural Thai speech in the voice of a short reference recording (runs locally on the GPU)
VOICES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "voices")
AI_PY = os.path.join(os.path.dirname(VOICES_DIR), ".venv_f5", "Scripts", "python.exe")


def f5_voices():
    """Reference voices: voices/<name>.wav + voices/<name>.txt (what is said in the clip, 2-8 s, Thai)."""
    if not (os.path.exists(AI_PY) and os.path.isdir(VOICES_DIR)):
        return []
    return sorted(f[:-4] for f in os.listdir(VOICES_DIR)
                  if f.endswith(".wav") and os.path.exists(os.path.join(VOICES_DIR, f[:-4] + ".txt")))


class F5TTS:
    """Same interface as EdgeTTS (synth / synth_fit / sr). Falls back to Edge if the model can't run."""

    MODEL_SR = 24000
    steps, cfg = 32, 2.0  # diffusion steps (more = cleaner) / how strictly it follows the text (more = clearer)

    def __init__(self, name, sr=48000, fallback=None, model="v1", respell=True):
        import threading

        self.sr, self.fallback = sr, fallback
        self.model = model
        self.respell = False  # the text already comes spelled as it is said (pipeline step 4, thai_reading.py)
        self.voice = f"f5:{name}"  # same attributes as EdgeTTS
        self.voices = [self.voice]
        self.ref = os.path.join(VOICES_DIR, name + ".wav")
        self.ref_text = open(os.path.join(VOICES_DIR, name + ".txt"), encoding="utf-8").read().strip()
        import soundfile as sf

        info = sf.info(self.ref)
        self.ref_dur = info.frames / info.samplerate
        self.ref_chars = max(1, len(self.ref_text.replace(" ", "")))
        self.lock = threading.Lock()
        self.proc, self.failed = None, False
        self._start()

    def _start(self):
        import subprocess

        here = os.path.dirname(os.path.abspath(__file__))
        env = dict(os.environ, HF_HUB_DISABLE_XET="1", PYTHONIOENCODING="utf-8", DUBTHAI_F5_MODEL=self.model,
                   DUBTHAI_F5_CACHE=os.environ.get("DUBTHAI_F5_CACHE", r"D:\hf_cache\cached_path"
                                                 if os.path.isdir("D:\\") else ""))
        self.proc = subprocess.Popen([AI_PY, "-u", os.path.join(here, "helpers", "f5_server.py")],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     env=env, creationflags=0x08000000)
        if self.proc.stdout.readline().strip() != b"READY":
            self.failed = True
            raise RuntimeError("F5-TTS did not start")

    def natural_seconds(self, text):
        """How long F5 will speak this at speed 1 (it copies the reference's speaking pace)."""
        # x1.25: F5 adds natural pauses at spaces / phrase ends (measured: real length 1.16-1.37x the plain ratio)
        from .spoken import pause_seconds, strip_marks

        plain = strip_marks(text)
        return 1.25 * self.ref_dur * len(plain.replace(" ", "")) / self.ref_chars + pause_seconds(text)

    def _f5(self, text, speed, ref=None, ref_text=None, target=None, seed=None, pauses=None):
        import json

        from scipy.signal import resample_poly

        from .gpu import LOCK as GPU

        with GPU, self.lock:  # take turns with the translator / Whisper (see gpu.py)
            req = {"text": text, "ref": ref or self.ref, "ref_text": ref_text or self.ref_text,
                   "speed": round(speed, 3)}
            if target:
                req["target"] = round(float(target), 3)
            if seed is not None:
                req["seed"] = int(seed)
            if pauses:
                req["pauses"] = list(pauses)
            req["steps"], req["cfg"], req["respell"] = self.steps, self.cfg, bool(self.respell)
            self.proc.stdin.write(json.dumps(req, ensure_ascii=False).encode("utf-8") + b"\n")
            self.proc.stdin.flush()
            head = json.loads(self.proc.stdout.readline() or b'{"error": "stopped"}')
            if "error" in head:
                raise RuntimeError(head["error"])
            raw = self.proc.stdout.read(head["n"] * 4)
        w = np.frombuffer(raw, np.float32)
        w = resample_poly(w, self.sr // 1000, self.MODEL_SR // 1000).astype(np.float32)
        return trim_silence(w, self.sr)

    def synth(self, text, rate=0, pitch=0, voices=None, pauses=None):
        if not any(ch.isalnum() for ch in text):
            return np.zeros(0, np.float32)
        if not self.failed:
            try:
                return self._f5(text, 1.0 + rate / 100.0, pauses=pauses)
            except Exception as e:
                print(f"[tts] F5 error: {e!r} - ใช้เสียง Edge แทน", flush=True)
                self.failed = True
        return self.fallback.synth(text, rate, pitch) if self.fallback else np.zeros(0, np.float32)

    def synth_actor(self, text, actor_audio, actor_text, seconds, seeds=(None,), judge=None, pauses=None,
                    good=0.9):
        """Speak `text` the way the actor said their line: F5 copies voice, energy and emotion from the
        actor's own audio of this line, and makes it last `seconds` (the actor's timing)."""
        import tempfile

        import soundfile as sf
        from scipy.signal import resample_poly

        x = np.asarray(actor_audio, np.float32)
        x = resample_poly(x, self.MODEL_SR // 1000, self.sr // 1000).astype(np.float32)
        peak = float(np.abs(x).max())
        if peak < 1e-3:
            return None
        x = x * (0.9 / peak)
        d = os.path.join(tempfile.gettempdir(), "dubthai_ref")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, f"ref_{os.getpid()}_{id(x)}.wav")
        sf.write(path, x, self.MODEL_SR)
        try:
            takes = []
            for seed in seeds:  # several takes; an AI listener keeps the clearest one
                takes.append(self._f5(text, 1.0, ref=path, ref_text=actor_text, target=seconds, seed=seed,
                                      pauses=pauses))
                if judge is None:
                    break
                if judge.score(takes[-1], text, seconds) >= good:  # clear enough: no need for more takes
                    break
            if judge is None:
                return takes[0]
            best = max(takes, key=lambda a: judge.score(a, text, seconds))
            self.last_score = judge.score(best, text, seconds)
            return best
        except Exception as e:
            print(f"[tts] F5 actor voice error: {e!r}", flush=True)
            return None
        finally:
            try:
                os.remove(path)
            except OSError:
                pass

    def synth_fit(self, text, slot=None, max_rate=50, pitch=0, voices=None, pauses=None):
        """One synthesis at the right pace: as natural as possible, a little faster only if needed to fit."""
        rate = 0
        if slot and slot > 0.3:
            need = self.natural_seconds(text) / slot
            rate = int(min(max_rate, max(0.0, (need - 1.0) * 100)))
        return self.synth(text, rate, pitch, pauses=pauses)

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=3)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass
