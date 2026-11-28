"""Reads burned-in / on-screen subtitles from the bottom of the frame."""
import difflib
import re
import threading
import time

from .asr import Utterance


def _norm(t):
    return re.sub(r"[\W_]+", "", t.lower())


def _similar(a, b, thr=0.75):
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return False
    return difflib.SequenceMatcher(None, a, b).ratio() >= thr


class SubtitleReader(threading.Thread):
    def __init__(self, on_utterance, get_frame, lang="en", fps=3.0, roi=(0.65, 1.0), gpu=True, stable=2, min_conf=0.3):
        super().__init__(daemon=True)
        import easyocr

        self.reader = easyocr.Reader(["th", "en"] if lang == "th" else ["en"], gpu=gpu, verbose=False)
        self.on_utterance, self.get_frame = on_utterance, get_frame
        self.lang, self.fps, self.roi, self.stable, self.min_conf = lang, fps, roi, stable, min_conf
        self.stop_evt = threading.Event()
        self.cur = None
        self.cand, self.cand_ts, self.cand_n = None, None, 0
        # captions read from the web page (BrowserWatcher) - preferred over OCR when available
        self.lock = threading.Lock()
        self.last_dom = -1e9  # last time the page showed a non-empty caption
        self.dom_pending, self.dom_start, self.dom_changed = "", 0.0, 0.0
        self.dom_emitted = ""

    DOM_STABLE = 0.35  # fast mode: s the caption must stay unchanged before we speak it
    DOM_MAX_WAIT = 6.0  # quality mode: speak a caption that is still on screen after this long
    wait_end = True  # quality mode: wait until the caption leaves the screen -> exact line length

    def push_dom(self, ts, text):
        """Caption text currently shown by the page ('' = none). Called ~7x per second."""
        text = re.sub(r"\s+", " ", text or "").strip()
        with self.lock:
            if text:
                self.last_dom = ts
            if text != self.dom_pending:
                p = self.dom_pending
                extends = bool(p) and text.startswith(p[: max(1, len(p) - 2)])  # roll-up caption grew
                if p and not extends:
                    self._flush_dom(end=ts)  # a different caption replaced the old one (or it disappeared)
                if not extends:
                    self.dom_start = ts
                    if not (self.dom_emitted and text.startswith(self.dom_emitted)):
                        self.dom_emitted = ""  # new caption: the same line may be spoken again later
                self.dom_pending, self.dom_changed = text, ts
            elif text and not self.wait_end and ts - self.dom_changed >= self.DOM_STABLE:
                self._flush_dom()
            elif text and self.wait_end and ts - self.dom_start >= self.DOM_MAX_WAIT:
                self._flush_dom(end=ts)

    def _flush_dom(self, end=None):
        text = self.dom_pending
        if not text or text == self.dom_emitted:
            return
        new = text
        if self.dom_emitted and text.startswith(self.dom_emitted):  # roll-up caption grew: say only the new words
            new = text[len(self.dom_emitted):].strip()
        if len(_norm(new)) >= 2:
            self.on_utterance(Utterance(self.dom_start, end, new, self.lang, time.monotonic()))
        self.dom_emitted = text
        self.dom_start = self.dom_changed

    def dom_active(self):
        return time.monotonic() - self.last_dom < 20

    @staticmethod
    def _is_logo(txt):
        """On-screen graphics (channel logos, name plates like 'SIRKENROBINSON') - not dialogue."""
        letters = re.sub(r"[^A-Za-z]", "", txt)
        return len(letters) >= 6 and letters.isupper() and " " not in txt.strip()

    def _read(self, crop):
        import cv2

        crop = cv2.copyMakeBorder(crop, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=(0, 0, 0))
        res = self.reader.readtext(crop, detail=1, paragraph=False)
        boxes = [((box[0][1] + box[2][1]) / 2, box[0][0], box[2][1] - box[0][1], txt) for box, txt, conf in res
                 if conf >= self.min_conf and not self._is_logo(txt)]
        boxes.sort()
        lines = []  # group boxes whose vertical centres are within half a text height
        for cy, x, h, txt in boxes:
            if lines and abs(cy - lines[-1][0]) < max(h, lines[-1][1]) * 0.5:
                lines[-1][2].append((x, txt))
            else:
                lines.append([cy, h, [(x, txt)]])
        text = " ".join(t for _, _, words in lines for _, t in sorted(words)).strip()
        if len(text) > 160 or len(lines) > 3:  # a whole web page (not fullscreen yet), not a subtitle
            return ""
        letters = sum(ch.isalpha() for ch in text)
        if letters < 2 or letters < 0.5 * len(text.replace(" ", "")):  # timers, counters, '[82]' ...
            return ""
        if self.lang == "en":  # EasyOCR often reads '.' as ':' or ';'
            text = re.sub(r"(?<=[a-z])[:;](?=\s|$)", ".", text)
        return text

    def _update(self, ts, text):
        if len(_norm(text)) < 2:
            text = ""
        if self.cur and text and _similar(text, self.cur):
            self.cand = None
            return
        if not text:
            self.cur, self.cand = None, None
            return
        if self.cand and _similar(text, self.cand):
            self.cand_n += 1
            if len(text) > len(self.cand):
                self.cand = text
        else:
            self.cand, self.cand_ts, self.cand_n = text, ts, 1
        if self.cand_n >= self.stable:
            self.on_utterance(Utterance(self.cand_ts, None, self.cand, self.lang, time.monotonic()))
            self.cur, self.cand = self.cand, None

    def run(self):
        from .browser_watch import keep_running

        keep_running(self._run, self.stop_evt, "subtitles")

    def _run(self):
        last_ts = None
        period = 1.0 / self.fps
        while not self.stop_evt.is_set():
            t0 = time.monotonic()
            item = None if self.dom_active() else self.get_frame()
            if item is not None and item[0] != last_ts:
                last_ts, frame = item
                h = frame.shape[0]
                crop = frame[int(h * self.roi[0]):int(h * self.roi[1])]
                self._update(last_ts, self._read(crop))
            time.sleep(max(0.0, period - (time.monotonic() - t0)))
