"""Utterance -> (translate) -> Thai TTS -> mixer, reporting latency to the delay controller."""
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor


def spoken_text(caption):
    """Keep only what is actually said: drop sound descriptions '(Laughter)', '[door slams]', music notes,
    speaker labels 'JOHN:' and dialogue dashes."""
    t = re.sub(r"[♪♫][^♪♫]*([♪♫]|$)", " ", caption)  # song lyrics: don't dub singing
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]|\{[^}]*\}", " ", t)
    t = re.sub(r"(^|[-–—]\s*)[A-Z][A-Z .'\-]{1,24}:\s", " ", t.strip())  # 'JOHN:' / 'DR. SMITH:' at line start
    t = re.sub(r"(^|\s)[-–—]\s+", " ", t)
    return re.sub(r"\s+", " ", t).strip(" -–—")


MAX_SPEEDUP = 20  # % faster than normal at most; more than that is hard to follow


class DubPipeline:
    def __init__(self, translator, tts, mixer, delay, log=print, workers=3, matcher=None):
        self.translator, self.tts, self.mixer, self.delay, self.log = translator, tts, mixer, delay, log
        self.matcher = matcher  # VoiceMatcher: make the dub sound like the actor of each line
        self.pool = ThreadPoolExecutor(max_workers=workers)
        self.inflight = 0
        self._count_lock = threading.Lock()
        self.tts_failures = 0

    def _add_inflight(self, n):
        with self._count_lock:  # several worker threads update it
            self.inflight += n

    def submit(self, utt):
        utt.text = spoken_text(utt.text)
        if sum(ch.isalnum() for ch in utt.text) < 2:  # only '(Laughter)' / '♪' etc. -> nothing to say
            return
        self._add_inflight(1)
        self.pool.submit(self._process, utt)

    def _process(self, utt):
        try:
            t_a = time.monotonic()
            slot = (utt.end - utt.start + 0.25) if utt.end else None
            # dubbing-script style: the translator knows how long the actor speaks and keeps the line short
            th = self.translator(utt.text, seconds=slot) if self.translator else utt.text
            voice_info, meta, shortened = "", None, False
            estimate = getattr(self.tts, "natural_seconds", None)  # F5: length known before synthesis
            audio = None if (estimate or not slot) else self.tts.synth(th)

            def length(text, a):
                return estimate(text) if estimate else len(a) / self.tts.sr

            if slot and (estimate or len(audio)) and length(th, audio) > slot * 1.25                     and hasattr(self.translator, "shorten"):
                # still too long to say calmly -> ask for a shorter line rather than speaking very fast
                th2 = self.translator.shorten(utt.text, th, slot)
                if th2 and len(th2) < len(th):
                    th, shortened = th2, True
                    audio = None if estimate else self.tts.synth(th)
            t_b = time.monotonic()
            if audio is None or (slot and len(audio) and length(th, audio) > slot * 1.08):
                audio = self.tts.synth_fit(th, slot, max_rate=MAX_SPEEDUP)  # a little faster, never rushed
            if len(audio) == 0:
                self.tts_failures += 1
                if self.tts_failures in (1, 5, 20):
                    self.log(f"[error] tts สร้างเสียงพากย์ไม่ได้ ({self.tts_failures} ครั้ง) - ตรวจอินเทอร์เน็ต")
                return
            if self.matcher:
                # tone is applied later, in real time, just before the line is heard (see Mixer renderer)
                ref = self.matcher.reference(utt, len(utt.text)) if self.matcher.timbre_on else None
                audio, meta = self.matcher.prepare(audio, ref)
                voice_info = ", จูนโทนแบบ realtime ตอนเล่น"
            ready = time.monotonic()
            latency = ready - utt.start
            self.delay.report_latency(latency)
            self.mixer.add_clip(utt.start, audio, th, utt.text, meta=meta)
            dur = f"{utt.end - utt.start:.1f}s" if utt.end else "?"
            self.log(f"[{utt.lang.upper()} {dur}] {utt.text}\n   -> {th}{'  (ย่อให้พูดทัน)' if shortened else ''}\n   ความหน่วง {latency:.2f}s "
                     f"(รู้ข้อความ {utt.detected_at - utt.start:.2f}s, แปล {t_b - t_a:.2f}s, "
                     f"TTS {ready - t_b:.2f}s{voice_info}) | delay target {self.delay.target:.2f}s")
        except Exception as e:
            self.log(f"[pipeline] error: {e!r}")
        finally:
            self._add_inflight(-1)
