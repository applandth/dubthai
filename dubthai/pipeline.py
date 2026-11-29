"""Utterance -> (translate) -> Thai TTS -> mixer, reporting latency to the delay controller."""
import re

import numpy as np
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


def as_spoken(text):
    from .spoken import spoken

    return spoken(text, "th" if re.search(r"[฀-๿]", text) else "en")


from .spoken import mark_pauses, strip_marks, tidy_marks  # noqa: E402

MAX_SPEEDUP = 20  # % faster than normal at most; more than that is hard to follow


class DubPipeline:
    def __init__(self, translator, tts, mixer, delay, log=print, workers=32, matcher=None):
        self.translator, self.tts, self.mixer, self.delay, self.log = translator, tts, mixer, delay, log
        self.matcher = matcher  # VoiceMatcher: make the dub sound like the actor of each line
        self.pool = ThreadPoolExecutor(max_workers=workers)
        self.inflight = 0
        self._starts = {}  # lines being worked on: id -> source time they start (see oldest_start)
        self._count_lock = threading.Lock()
        self.tts_failures = 0
        self._talk = []  # the conversation so far, in film order: [start, end, source line, translation]

    TALK_GAP = 6.0  # s of nobody talking (or more) = the conversation before is over: new context
    TALK_LINES = 4  # earlier lines of the same conversation the translator sees

    def reset_context(self):
        with self._count_lock:
            self._talk = []

    def _conversation(self, utt):
        """Step 2: put this line in the conversation (film order, not the order lines finish) and return the
        lines just before it, as long as people kept talking: [(source, translation or None), ...]."""
        end = utt.end or utt.start + 2.0
        with self._count_lock:
            talk = [t for t in self._talk if t[0] > utt.start - 300]  # older than 5 min: never needed again
            me = [utt.start, end, utt.text, None]
            i = 0
            while i < len(talk) and talk[i][0] <= utt.start:
                i += 1
            talk.insert(i, me)
            self._talk = talk
            before, nxt_start = [], utt.start
            for t in reversed(talk[:i]):
                if nxt_start - t[1] > self.TALK_GAP or len(before) >= self.TALK_LINES:
                    break  # a long silence: what came before is another conversation
                before.insert(0, (t[2], t[3]))
                nxt_start = t[0]
        return me, before

    reading_mode = "full"  # step 4 for the F5 voice: "full" = every word as it is said, "off" = as written

    def _reading(self, text):
        """Step 4: the dub line spelled the way it is said (only for F5, which reads letters; the Microsoft
        voices read correct Thai themselves)."""
        if not hasattr(self.tts, "synth_actor") or self.reading_mode == "off":
            return text
        from .thai_reading import to_reading

        return to_reading(text, self.reading_mode)

    def oldest_start(self):
        """Source time of the oldest line still being translated / voiced (None = nothing waiting)."""
        with self._count_lock:
            return min(self._starts.values()) if self._starts else None

    def _add_inflight(self, n):
        with self._count_lock:  # several worker threads update it
            self.inflight += n

    # F5 voice: copy voice + emotion from the actor's own audio of each line (needs ring; separator optional)
    actor_voice = False
    ring = None
    separator = None
    _last_ref = None

    # helpers that can each be switched on/off (settings): see controller.FEATURES
    pause_marks = True  # "/" = 0.2 s pauses where the actor paused (or where the translator marked them)
    use_speakers = True  # per-character voices
    use_best_of = True  # several takes, keep the clearest
    use_align = True  # subtitles: place lines on the actual speech
    use_lookahead = True  # translator sees the next line
    transcriber = None  # VoiceJudge: what the actor really said (reference text for copying their voice)
    speakers = None  # SpeakerBook: who is talking (see speakers.py)
    gender_voices = None  # {"male": voice, "female": voice}: Microsoft voices follow the character's gender
    eq_match = True  # shape the dub's tone toward the voice in the scene

    def ref_text(self, voice, utt):
        """What the actor actually says in this clip. The voice copier needs the words of the *audio*; a subtitle
        can be in another language (Thai subtitles on a Korean film) or shortened."""
        if self.transcriber is None or voice is None:
            return utt.text
        try:
            heard = self.transcriber.heard(voice, lang=None).strip()
            return heard if len(heard) >= 2 else utt.text
        except Exception:
            return utt.text

    def scene_voice(self, utt, max_wait=15.0):
        """The actor's own voice for this line (music / effects removed when the voice remover is on)."""
        if self.ring is None or not utt.end:
            return None
        dur = utt.end - utt.start
        if not 0.15 <= dur <= 12.0:
            return None
        sep = self.separator
        if sep is not None and hasattr(sep, "behind"):
            need = sep.behind(utt.end)  # it is far behind: waiting would only hold this line up
            max_wait = 0.0 if need is None else min(max_wait, need + 1.0)
        deadline = time.monotonic() + max_wait
        # voice only copies / compares much better; it is ready a few seconds after capture
        while sep is not None and sep.ok and not sep.covers(utt.start, utt.end) and time.monotonic() < deadline:
            time.sleep(0.1)
        n = int(dur * self.ring.sr)
        mix = self.ring.read(utt.start, n).mean(axis=1)
        if sep is not None and sep.covers(utt.start, utt.end):
            mix = mix - sep.bg.read(utt.start, n).mean(axis=1)
        return mix if float(np.abs(mix).max()) > 1e-3 else None

    def _actor_voice(self, utt, text, voice=None, spk=None, ref_text=None):
        if not hasattr(self.tts, "synth_actor") or not utt.end:
            return None
        dur = utt.end - utt.start
        ref = None
        if voice is not None and 1.2 <= dur <= 9.0:
            ref = (voice, ref_text or utt.text)  # this very line: its emotion and timing
            self._last_ref = (voice, ref[1], time.monotonic())
        elif spk is not None and spk.ref is not None:
            ref = spk.ref[:2]  # short line: the best clip of the character who said it
        elif self._last_ref is not None and time.monotonic() - self._last_ref[2] < 30:
            ref = self._last_ref[:2]
        if ref is None:
            return None
        # Extra takes only with real time to spare: seconds left before this line must be ready to play.
        # (A fixed 3 takes per line made the dub fall further and further behind on busy dialogue.)
        # Lines ahead of this one in the queue use the card first (~5 s each): that time is not spare.
        # (Counting only this line's own time gave every line of a busy scene 3 takes + the AI listener,
        # a countdown of 12 short lines queued ~70 F5 jobs and the dub fell 100+ s behind.)
        with self._count_lock:
            ahead = sum(1 for st in self._starts.values() if st < utt.start - 1.0)  # not its own line
        slack = utt.start + self.delay.current - time.monotonic() - 4.0 - 5.0 * ahead
        takes = 3 if slack > 30 else 2 if slack > 14 else 1
        judge = self.judge if (self.judge is not None and slack > 6 and self.use_best_of) else None
        seeds = tuple(range(1, min(takes, self.best_of) + 1)) if judge else (None,)
        pauses = getattr(utt, "pauses", None)
        out = self.tts.synth_actor(text, ref[0], ref[1], max(0.6, dur), seeds=seeds, judge=judge, pauses=pauses)
        if judge is not None and out is not None and getattr(self.tts, "last_score", 1.0) < 0.75                 and spk is not None and spk.ref is not None and spk.ref[0] is not ref[0] and slack > 10:
            # not clear (noisy / odd clip): say it again from this character's best, cleanest reference
            again = self.tts.synth_actor(text, spk.ref[0], spk.ref[1], max(0.6, dur), seeds=(7,), judge=judge,
                                         pauses=pauses)
            if again is not None and getattr(self.tts, "last_score", 0.0) > 0.75:
                out = again
        if out is not None and len(out):
            # as loud as the actor was (their energy is part of the emotion), clearly above the music
            level = voice if voice is not None else ref[0]
            r_actor = float(np.sqrt(np.mean(level ** 2)) + 1e-6)
            r_out = float(np.sqrt(np.mean(out ** 2)) + 1e-6)
            out = np.clip(out * min(3.0, max(0.5, 1.15 * r_actor / r_out)), -1, 1).astype(np.float32)
        return out

    best_of = 1  # takes per line with the actor's voice (more = clearer, needs time: set from the buffer)
    judge = None

    aligner = None  # SpeechAligner: subtitles -> place each line on the actual speech (see align.py)

    lookahead = 0.0  # s a line may wait for the next one, so the translator also sees what comes after it
    _held = None

    def submit(self, utt):
        raw = utt.text
        utt.text = spoken_text(utt.text)
        if sum(ch.isalnum() for ch in utt.text) < 2:  # only '(Laughter)' / '♪' etc. -> nothing to say
            return
        self._add_inflight(1)
        with self._count_lock:
            self._starts[id(utt)] = utt.start
        if not (self.lookahead and self.use_lookahead):
            self.pool.submit(self._process, utt, raw)
            return
        with self._count_lock:
            held, self._held = self._held, (utt, raw, time.monotonic())
            if self._watch is None:
                self._watch = threading.Thread(target=self._release_late, daemon=True)
                self._watch.start()
        if held is not None:  # the previous line now knows its next line
            self.pool.submit(self._process, held[0], held[1], utt.text)

    _watch = None

    def _release_late(self):
        """A line with no next line within `lookahead` seconds (end of a scene) goes on without it."""
        while True:
            time.sleep(0.2)
            with self._count_lock:
                held = self._held
                if held is not None and time.monotonic() - held[2] >= self.lookahead:
                    self._held = None
                else:
                    held = None
            if held is not None:
                self.pool.submit(self._process, held[0], held[1], None)

    def _process(self, utt, raw=None, after=None):
        try:
            units = [utt]
            if self.aligner is not None and raw and self.use_align:
                from .align import PAD_AFTER, guess_seconds

                ring = self.aligner.ring  # wait until the audio just after the subtitle has been captured
                end = utt.end if utt.end is not None else utt.start + guess_seconds(raw)
                deadline = time.monotonic() + 10
                while (ring.latest_time() or 0) < end + PAD_AFTER and time.monotonic() < deadline:
                    time.sleep(0.05)
                units = self.aligner.align(utt, raw)
            for i, u in enumerate(units):
                u.text = spoken_text(u.text)
                nxt = spoken_text(units[i + 1].text) if i + 1 < len(units) else after
                if sum(ch.isalnum() for ch in u.text) >= 2:
                    if len(units) > 1 or u.start != utt.start:
                        self.log(f"[align] วางตามเสียงพูดจริง {u.start - utt.start:+.2f}s ยาว "
                                 f"{(u.end or u.start) - u.start:.1f}s: {u.text[:40]}")
                    self._process_one(u, nxt)
        finally:
            with self._count_lock:
                self._starts.pop(id(utt), None)
            self._add_inflight(-1)

    def _marks(self, text, utt):
        if not self.pause_marks:
            return strip_marks(text)
        pauses = getattr(utt, "pauses", None)
        if pauses:  # the actor's real pauses win over the translator's guesses
            return mark_pauses(text, pauses, "th" if re.search(r"[฀-๿]", text) else "en")
        return tidy_marks(text)  # translator's marks: only inside the line

    def _process_one(self, utt, after=None):
        try:
            from .gpu import for_line

            for_line(utt.start)  # the line heard first gets the graphics card first
            t_a = time.monotonic()
            queued = t_a - utt.detected_at  # waiting for the audio / the next line / a free worker
            slot = (utt.end - utt.start + 0.25) if utt.end else None
            # dubbing-script style: the translator knows how long the actor speaks and keeps the line short
            me, before = self._conversation(utt)
            th = (self.translator(utt.text, seconds=slot, after=after, before=before) if self.translator
                  else utt.text)
            me[3] = th  # later lines of this conversation see how this one was translated
            th = self._marks(as_spoken(th), utt)  # numbers/times -> words; "/" where the actor paused
            say = self._reading(th)  # what the voice reads: the sound spelled out (subtitle keeps `th`)
            t_tr = time.monotonic()
            voice_info, meta, shortened = "", None, False
            # wait for the voice-only audio only while there is time to spare before this line is heard
            slack = utt.start + self.delay.current - time.monotonic()
            voice = (self.scene_voice(utt, max_wait=max(0.0, min(15.0, slack - 25.0)))
                     if (self.actor_voice or self.speakers or self.eq_match) else None)
            t_v = time.monotonic()
            heard = self.ref_text(voice, utt) if (self.actor_voice and voice is not None) else utt.text
            t_h = time.monotonic()
            spk = (self.speakers.identify(voice, heard)
                   if (self.speakers is not None and self.use_speakers and voice is not None) else None)
            t_s = time.monotonic()
            vlist = None  # Microsoft voices: a man's or a woman's voice to match the character
            if spk is not None and self.gender_voices and spk.f0:
                vlist = [self.gender_voices["male" if spk.male else "female"]]
            estimate = getattr(self.tts, "natural_seconds", None)  # F5: length known before synthesis
            audio = None if (estimate or not slot) else self.tts.synth(say, voices=vlist)

            def length(text, a):
                return estimate(text) if estimate else len(a) / self.tts.sr

            if slot and (estimate or len(audio)) and length(say, audio) > slot * 1.25 and                     hasattr(self.translator, "shorten"):
                # still too long to say calmly -> ask for a shorter line rather than speaking very fast
                th2 = self.translator.shorten(utt.text, th, slot, after, before=before)
                th2 = self._marks(as_spoken(th2), utt) if th2 else th2
                if th2 and len(th2) < len(th):
                    th, shortened = th2, True
                    me[3] = th
                    say = self._reading(th)
                    audio = None if estimate else self.tts.synth(say, voices=vlist)
            t_b = time.monotonic()
            actor = self._actor_voice(utt, say, voice, spk, heard) if self.actor_voice else None
            if actor is not None and len(actor):
                audio, voice_info = actor, ", เสียงตามอารมณ์นักแสดง"
            elif audio is None or not len(audio) or (slot and length(say, audio) > slot * 1.08):
                audio = self.tts.synth_fit(say, slot, max_rate=MAX_SPEEDUP,  # a little faster, never rushed
                                           pauses=getattr(utt, "pauses", None), voices=vlist)
            if len(audio) == 0:
                self.tts_failures += 1
                if self.tts_failures in (1, 5, 20):
                    self.log(f"[error] tts สร้างเสียงพากย์ไม่ได้ ({self.tts_failures} ครั้ง) - ตรวจอินเทอร์เน็ต")
                return
            if voice is not None and self.eq_match and len(audio):
                from .speakers import match_eq

                audio = match_eq(audio, voice, self.tts.sr)  # sounds like it's in the same room as the scene
            if spk is not None:
                voice_info += f", {spk.label()}"
            if self.matcher and actor is None:
                # tone is applied later, in real time, just before the line is heard (see Mixer renderer)
                ref = self.matcher.reference(utt, len(utt.text)) if self.matcher.timbre_on else None
                audio, meta = self.matcher.prepare(audio, ref)
                if meta is not None and spk is not None:
                    meta["speaker"] = spk.id  # each character keeps their own running voice level
                voice_info += ", จูนโทนแบบ realtime ตอนเล่น"
            ready = time.monotonic()
            latency = ready - utt.start
            self.delay.report_latency(latency)
            self.mixer.add_clip(utt.start, audio, strip_marks(th), utt.text, meta=meta)
            dur = f"{utt.end - utt.start:.1f}s" if utt.end else "?"
            self.log(f"[{utt.lang.upper()} {dur}] {utt.text}\n   -> {th}{'  (ย่อให้พูดทัน)' if shortened else ''}\n"
                     f"{'   คำอ่าน -> ' + say + chr(10) if say != th else ''}"
                     f"{'   บริบท: ' + str(len(before)) + ' ประโยคก่อนหน้า' + chr(10) if before else ''}   ความหน่วง {latency:.2f}s "
                     f"(รู้ข้อความ {utt.detected_at - utt.start:.2f}s, แปล {t_b - t_a:.2f}s, "
                     f"TTS {ready - t_b:.2f}s{voice_info}) | delay target {self.delay.target:.2f}s\n"
                     f"   ละเอียด: รอคิวก่อนเริ่ม {queued:.1f}s, แปลจริง {t_tr - t_a:.1f}s, รอเสียงนักแสดง {t_v - t_tr:.1f}s, "
                     f"ฟังคำพูด {t_h - t_v:.1f}s, แยกคน {t_s - t_h:.1f}s, ย่อ {t_b - t_s:.1f}s")
        except Exception as e:
            self.log(f"[pipeline] error: {e!r}")
