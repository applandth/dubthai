"""Runs in the separate AI environment (.venv_f5): F5-TTS-THAI, natural Thai speech in the voice of a short
reference clip (voice cloning, VIZINTZOR/F5-TTS-THAI, CC-BY-4.0).

Protocol: one JSON line per request {"text", "ref", "ref_text", "speed"} on stdin; reply = JSON line {"n": samples}
then n float32 samples (mono, 24 kHz) on stdout, or {"error": "..."}. Prints READY once the model is loaded."""
import json
import os
import sys


# Written Thai -> how it is actually said, so the voice doesn't read it "by the letters".
# Whole words only (after word segmentation): "ภูเขา" (mountain) stays, the pronoun "เขา" becomes "เค้า".
SAY = {
    "ฉัน": "ชั้น", "เขา": "เค้า", "ไหม": "มั้ย", "ใช่ไหม": "ใช่มั้ย", "ยังไง": "ยังงัย", "เท่าไร": "เท่าไหร่",
    "หรือเปล่า": "รึเปล่า", "หรือไม่": "รึไม่", "เท้า": "ท้าว", "รองเท้า": "รองท้าว", "เช้า": "ช้าว",
    "เมื่อเช้า": "เมื่อช้าว", "ตอนเช้า": "ตอนช้าว", "พรุ่งนี้เช้า": "พรุ่งนี้ช้าว", "เก้า": "ก้าว", "น้ำ": "น้าม",
}


# Thai phrase rules for breaks: never split a verb from what completes it; breaking before a joining word is natural
NO_BREAK_BEFORE = {"ไป", "มา", "ได้", "แล้ว", "ไว้", "อยู่", "ด้วย", "นะ", "เลย", "หรอก", "สิ", "มั้ย", "ไหม", "กัน",
                   "ขึ้น", "ลง", "ออก", "เข้า", "ทัน", "เสร็จ", "หมด", "ไหน", "อะไร", "ใคร", "เอง", "ครับ", "ค่ะ", "จ้ะ",
                   "ๆ", "แน่", "แน่ๆ", "จะ", "ก่อน", "อีก", "มาก", "จัง", "ซะ", "เถอะ", "หน่อย", "ที่", "ของ"}
BREAK_BEFORE = {"แต่", "ก็", "ถ้า", "เพราะ", "ว่า", "และ", "หรือ", "แล้วก็", "หลังจาก", "ตอนที่", "ซึ่ง", "เพื่อ",
                "จนกว่า", "ทั้งที่", "ไม่งั้น", "งั้น", "พอ", "เมื่อ"}


def respell(text):
    """Written Thai -> how it is said (whole words only)."""
    try:
        from pythainlp.tokenize import word_tokenize

        return "".join(SAY.get(w, w) for w in word_tokenize(text, engine="newmm", keep_whitespace=True))
    except Exception:
        return text


def split_pauses(text):
    """'a // b' -> [('a', 0.4), ('b', 0.0)]  ("/" = 0.2 s of silence)"""
    import re

    parts = re.split(r"\s*(/+)\s*", text or "")
    out = []
    for k in range(0, len(parts), 2):
        seg = parts[k].strip()
        pause = len(parts[k + 1]) * 0.2 if k + 1 < len(parts) else 0.0
        if seg:
            out.append((seg, pause))
        elif out:
            out[-1] = (out[-1][0], out[-1][1] + pause)
    return out


def exit_with_parent():
    """End this helper as soon as the DubThai process that started it is gone (crash / killed included)."""
    import ctypes
    import threading
    import time

    pid = int(os.environ.get("DUBTHAI_PARENT_PID") or 0)
    if not pid or sys.platform != "win32":
        return
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not h:
        return

    def watch():
        k32.WaitForSingleObject(h, 0xFFFFFFFF)
        time.sleep(0.2)
        os._exit(0)

    threading.Thread(target=watch, daemon=True).start()


def main():
    out, inp = sys.stdout.buffer, sys.stdin.buffer
    real_stdout = os.dup(1)
    os.dup2(2, 1)  # the library prints progress: keep stdout for our replies only
    out = os.fdopen(real_stdout, "wb", buffering=0)
    import numpy as np
    from f5_tts_th.tts import TTS

    model = os.environ.get("DUBTHAI_F5_MODEL", "v1")  # v1: most natural, v2: reads from phonemes (fewer misreads)
    tts = TTS(model=model if model in ("v1", "v2") else "v1", hf_cache_dir=os.environ.get("DUBTHAI_F5_CACHE") or None)
    out.write(b"READY\n")
    while True:
        line = inp.readline()
        if not line:
            return
        try:
            req = json.loads(line)
            if req.get("seed") is not None:  # different takes of the same line
                import random

                import torch

                random.seed(int(req["seed"]))
                torch.manual_seed(int(req["seed"]))
            pieces = split_pauses(req["text"]) or [(req["text"], 0.0)]
            ref_len = None
            if req.get("target"):
                import soundfile as sf

                ref_len = sf.info(req["ref"]).duration + 0.05
            speech = max(0.3, float(req.get("target") or 0) - sum(p for _, p in pieces))
            chars = max(1, sum(len(t.replace(" ", "")) for t, _ in pieces))
            sr_out, chunks = 24000, []
            for text, pause in pieces:
                fix = None
                if ref_len is not None:  # exact length: this piece's share of the actor's speaking time
                    fix = ref_len + max(0.3, speech * len(text.replace(" ", "")) / chars)
                say = respell(text) if req.get("respell", True) else text
                w = tts.infer(req["ref"], req["ref_text"], say, step=int(req.get("steps", 32)),
                              speed=float(req.get("speed", 1.0)), fix_duration=fix, cfg=float(req.get("cfg", 2.0)))
                w = np.asarray(w, np.float32)
                nz = np.flatnonzero(np.abs(w) > 0.01)  # trim the edges so the pause length is exact
                if len(nz):
                    w = w[max(0, nz[0] - 120): nz[-1] + 240]
                chunks.append(w)
                if pause > 0:
                    chunks.append(np.zeros(int(pause * sr_out), np.float32))
            wav = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
            wav = np.asarray(wav, np.float32)
            out.write(json.dumps({"n": int(len(wav))}).encode() + b"\n" + wav.tobytes())
        except Exception as e:
            out.write(json.dumps({"error": repr(e)}).encode() + b"\n")


if __name__ == "__main__":
    exit_with_parent()
    main()
