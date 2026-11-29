"""Thai <-> English translation, locally on the GPU.
  LLMTranslator: Typhoon Translate 1.5 (SCB10X, 4B, Thai<->English LLM) - understands idioms and context (default)
  Translator:    Meta NLLB-200 - smaller / faster fallback (--translator nllb)"""
import os
import re
import threading
from collections import deque

LANG_NAME = {"en": "English", "th": "Thai"}

# What a good film dub needs, given to the LLM as translation rules.
RULES = {
    "th": [
        "This is one line of dialogue from a movie or TV show; it will be spoken aloud as a Thai voice-over.",
        "Use natural, everyday spoken Thai that a Thai dubbing artist would say, not literal or formal written Thai.",
        "Translate idioms and slang by meaning (e.g. 'I was blown away' means amazed), never word by word. "
        "Replace foreign idioms, jokes and cultural references with what Thai people would naturally say in the "
        "same situation, the way Thai movie dubbing does (e.g. 'break a leg' -> สู้ๆ นะ, "
        "'piece of cake' -> ง่ายจะตาย, 'it's raining cats and dogs' -> ฝนตกหนักมาก).",
        "Do not add the polite particles ครับ, ค่ะ, คะ or นะคะ: the speaker's gender is unknown.",
        "Keep people's names, places and brands as they are pronounced, written in Thai script.",
        "Write it exactly the way it is spoken aloud, as a dubbing artist would read it: numbers, times, money "
        "and units in Thai words (9 -> เก้า, $20 -> ยี่สิบดอลลาร์), English names and words in Thai script as "
        "they are pronounced, no symbols, abbreviations or brackets.",
        "Put a space between phrases like Thai subtitles do, and mark where the speaker would pause or take a "
        "breath with ' / ' (one '/' for a short breath, '//' for a longer pause); never inside a phrase.",
        "Write it like a Thai dubbing script: short and easy to follow when heard once. Say the meaning "
        "briefly, cut filler words, repetition and details the viewer can already see.",
    ],
    "en": [
        "This is one line of dialogue from a movie or TV show; it will be spoken aloud as an English voice-over.",
        "Use natural, everyday spoken English, not literal word-by-word English.",
        "Translate Thai idioms and slang by meaning.",
        "Keep people's names and places as they are.",
        "Write it exactly the way it is spoken aloud: numbers and times in words, no symbols or brackets. "
        "Mark where the speaker would pause or take a breath with ' / ' (one '/' short, '//' longer).",
        "Write it like a dubbing script: short and easy to follow when heard once. Say the meaning briefly "
        "and cut filler words and repetition.",
    ],
}
CHARS_PER_SEC = 14  # the AI voice speaks ~15.5 chars/s (Thai, measured): a little under that = relaxed pace


def char_budget(seconds):
    """How many characters fit in a line the actor says in `seconds`, spoken at a calm pace."""
    return max(8, int(round(seconds * CHARS_PER_SEC))) if seconds else None


def _translator_server(conn, src, tgt, model):
    """Child process: owns the LLM. Its Python loop (token by token) then never competes with the video
    capture / player threads for the main process's GIL - that competition caused visible stutters."""
    import os
    import sys

    from .lifecycle import exit_with_parent

    exit_with_parent()  # the engine is gone -> don't keep the model on the graphics card

    sys.stdout = sys.stderr = open(os.devnull, "w")
    try:
        tr = LLMTranslator(src, tgt, model=model)
        conn.send(("ready", None))
    except Exception as e:
        conn.send(("error", repr(e)))
        return
    while True:
        try:
            msg = conn.recv()
        except EOFError:
            return
        if msg is None:
            return
        kind, payload = msg
        if kind == "translate":
            try:
                conn.send(("ok", tr(*payload) if isinstance(payload, (list, tuple)) else tr(payload)))
            except Exception as e:
                conn.send(("error", repr(e)))
        elif kind == "clear":
            tr.history.clear()
            conn.send(("ok", None))


class TranslatorProcess:
    """Same interface as LLMTranslator, but the model runs in its own process."""

    def __init__(self, src="en", tgt="th", model="scb10x/typhoon-translate1.5-4b", timeout=1800):
        # first run may have to download ~8 GB, hence the long timeout
        self.args, self.timeout = (src, tgt, model), timeout
        self.lock = threading.Lock()
        self.history = _RemoteHistory(self)
        self.restarts = 0
        self._start()

    def _start(self):
        import multiprocessing as mp

        ctx = mp.get_context("spawn")
        self.conn, child = ctx.Pipe()
        self.proc = ctx.Process(target=_translator_server, args=(child, *self.args), daemon=True)
        self.proc.start()
        ok = self.conn.poll(self.timeout)
        kind, info = self.conn.recv() if ok else ("error", "timeout")
        if kind != "ready":
            if self.proc.is_alive():  # never leave a half-started model process behind
                self.proc.terminate()
            raise RuntimeError(f"translator process failed: {info}")

    closed = False

    def shorten(self, text, previous, seconds, after=None, before=None):
        return self(text, seconds, previous, after, before)

    def __call__(self, text, seconds=None, previous=None, after=None, before=None):
        with self.lock:
            for attempt in range(2):
                if self.closed:
                    return text  # shutting down: lines still in flight are dropped quietly
                try:
                    from .gpu import URGENT as GPU

                    with GPU:  # take turns with the voice / speech models (see gpu.py)
                        self.conn.send(("translate", (text, seconds, previous, after, before)))
                        kind, res = self.conn.recv()
                    break
                except (EOFError, OSError, BrokenPipeError):
                    # the model process died (e.g. GPU driver reset): restart it once or twice
                    if self.closed or self.restarts >= 2 or attempt:
                        print("[error] translator ตัวแปลภาษาหยุดทำงาน - ประโยคนี้จะพากย์ภาษาเดิม", flush=True)
                        return text
                    self.restarts += 1
                    print("[warn] ตัวแปลภาษาหยุดทำงาน กำลังเปิดใหม่...", flush=True)
                    try:
                        self._start()
                    except Exception:
                        return text
        if kind != "ok":
            raise RuntimeError(res)
        return res

    def close(self):
        self.closed = True
        try:
            self.conn.send(None)
        except Exception:
            pass


class _RemoteHistory:
    def __init__(self, owner):
        self.owner = owner

    def clear(self):
        with self.owner.lock:
            self.owner.conn.send(("clear", None))
            self.owner.conn.recv()


class LLMTranslator:
    def __init__(self, src="en", tgt="th", model="scb10x/typhoon-translate1.5-4b", device="cuda", context_lines=4):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.torch, self.src, self.tgt = torch, src, tgt
        self.device = device if torch.cuda.is_available() else "cpu"
        self.tok = AutoTokenizer.from_pretrained(model)
        self.model = self._load(AutoModelForCausalLM, model)
        self.history = deque(maxlen=context_lines)  # previous source lines -> consistent, in-context translation
        self.lock = threading.Lock()

    def _load(self, cls, model):
        """Full size (bf16, ~8 GB) only on big graphics cards. On a 12 GB card the voice models need room too:
        when everything did not fit, Windows moved part of it to slow shared memory and each line took over a
        minute (no dub at all). 4-bit (~3 GB) keeps everything on the card. DUBTHAI_TRANSLATOR=full|4bit."""
        torch = self.torch
        if self.device != "cuda":
            return cls.from_pretrained(model, dtype=torch.float32).eval()
        mode = os.environ.get("DUBTHAI_TRANSLATOR", "auto")
        total = torch.cuda.get_device_properties(0).total_memory / 2 ** 30
        if mode == "4bit" or (mode == "auto" and total < 20):
            try:
                from transformers import BitsAndBytesConfig

                q = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                       bnb_4bit_compute_dtype=torch.bfloat16)
                m = cls.from_pretrained(model, quantization_config=q, device_map={"": 0}).eval()
                print(f"[init] ตัวแปลภาษาแบบประหยัดการ์ดจอ (4-bit) การ์ดจอ {total:.0f} GB", flush=True)
                return m
            except Exception as e:
                print(f"[warn] โหลดตัวแปลแบบ 4-bit ไม่ได้ ({e!r}) ใช้แบบเต็มแทน", flush=True)
        return cls.from_pretrained(model, dtype=torch.bfloat16).to(self.device).eval()

    def _prompt(self, text, seconds=None, previous=None, after=None, before=None):
        rules = list(RULES[self.tgt])
        n = char_budget(seconds)
        if n:
            rules.append(f"The actor says this line in {seconds:.1f} seconds, so the translation must be at most "
                         f"{n} characters long, to be spoken at a calm, clear pace.")
        if previous:
            rules.append(f"The translation '{previous}' is too long to say in time. Give a clearly shorter "
                         f"version with the same core meaning.")
        if before is not None:  # the conversation this line is part of (pipeline: film order, gaps = new talk)
            if before:
                said = " | ".join(f'"{s}"' + (f' (translated: "{t}")' if t else "") for s, t in before)
                rules.append("For context only (do not translate these), this conversation so far, in order: "
                             + said + ". Keep names, how people address each other, tone and words consistent "
                             "with it, and translate this line as the next thing said in it.")
            else:
                rules.append("This line starts a new conversation: translate it on its own.")
        elif self.history:
            rules.append("For context only (do not translate these), the previous lines were: "
                         + " / ".join(self.history))
        if after:
            rules.append(f"For context only (do not translate it), the next line is: {after}")
        numbered = "\n".join(f"{i + 1}. {r}" for i, r in enumerate(rules))
        return (f"Translate the following {LANG_NAME[self.src]} text into {LANG_NAME[self.tgt]}, strictly following "
                f"the rules below and return only the translated text.\nRules:\n{numbered}\nSource Text:\n{text}")

    def _clean(self, out, text):
        out = out.strip().split("\n")[0].strip()  # one line of dialogue in, one line out
        if len(out) >= 2 and out[0] in "\"'“" and out[-1] in "\"'”" and not (text[:1] in "\"'“"):
            out = out[1:-1].strip()
        if self.tgt == "th":
            out = re.sub(r"\s*(นะคะ|ค่ะ|คะ|ครับ)(?=[\s?!.]*$)", "", out)  # in case the model added one anyway
        return out

    def shorten(self, text, previous, seconds, after=None, before=None):
        return self(text, seconds, previous, after, before)

    def __call__(self, text, seconds=None, previous=None, after=None, before=None):
        with self.lock, self.torch.inference_mode():
            msgs = [{"role": "user", "content": self._prompt(text, seconds, previous, after, before)}]
            ids = self.tok.apply_chat_template(msgs, add_generation_prompt=True, return_tensors="pt",
                                               enable_thinking=False)
            if not isinstance(ids, self.torch.Tensor):  # newer transformers may return a BatchEncoding
                ids = ids["input_ids"]
            ids = ids.to(self.device)
            out = self.model.generate(ids, max_new_tokens=160, do_sample=False,
                                      pad_token_id=self.tok.eos_token_id)
            res = self._clean(self.tok.decode(out[0][ids.shape[-1]:], skip_special_tokens=True), text)
            if not previous:  # a shortening retry is the same line: don't count it twice
                self.history.append(text)
            return res

NLLB_CODE = {"en": "eng_Latn", "th": "tha_Thai"}


class Translator:
    def __init__(self, src="en", tgt="th", model="facebook/nllb-200-distilled-600M", device="cuda"):
        import torch
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        self.torch = torch
        self.device = device if torch.cuda.is_available() else "cpu"
        self.tok = AutoTokenizer.from_pretrained(model, src_lang=NLLB_CODE[src])
        dtype = torch.float16 if self.device == "cuda" else torch.float32
        self.model = AutoModelForSeq2SeqLM.from_pretrained(model, dtype=dtype).to(self.device).eval()
        self.model.generation_config.max_length = None
        self.tgt_id = self.tok.convert_tokens_to_ids(NLLB_CODE[tgt])
        self.lock = threading.Lock()

    @staticmethod
    def _pieces(text):
        """NLLB tends to drop the second half of long multi-clause lines, so translate clause by clause:
        split at sentence ends, and at commas/semicolons when a sentence is long."""
        import re

        sentences = [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]
        out = []
        for s in sentences:
            if len(s) > 45:
                parts = [p.strip() for p in re.split(r"(?<=[,;:])\s+", s) if p.strip()]
                merged = []  # don't leave tiny fragments like "Well,"
                for p in parts:
                    if merged and (len(merged[-1]) < 15 or len(p) < 12):
                        merged[-1] += " " + p
                    else:
                        merged.append(p)
                out.extend(merged)
            else:
                out.append(s)
        return out or [text]

    def _one(self, text):
        inputs = self.tok(text, return_tensors="pt").to(self.device)
        out = self.model.generate(**inputs, forced_bos_token_id=self.tgt_id, max_new_tokens=200, num_beams=4)
        return self.tok.batch_decode(out, skip_special_tokens=True)[0].strip()

    def __call__(self, text, seconds=None, previous=None, after=None, before=None):  # NLLB: no context
        with self.lock, self.torch.inference_mode():
            return " ".join(self._one(p) for p in self._pieces(text))
