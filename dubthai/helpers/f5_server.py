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


def respell(text, pauses=()):
    """Spoken spelling + a short break (", ") at the word boundary nearest each place the actor paused
    (pauses = fractions 0..1 of the line)."""
    try:
        from pythainlp.tokenize import word_tokenize

        words = [SAY.get(w, w) for w in word_tokenize(text, engine="newmm", keep_whitespace=True)]
    except Exception:
        return text
    if pauses:
        total = max(1, sum(len(w.strip()) for w in words))
        cands, n = [], 0
        for i, w in enumerate(words[:-1]):  # a break may go after word i (i.e. before word i+1)
            n += len(w.strip())
            nxt = next((x for x in words[i + 1:] if x.strip()), "")
            if not w.strip() or not nxt or nxt in NO_BREAK_BEFORE:
                continue
            cands.append((n / total, i, -0.08 if nxt in BREAK_BEFORE else 0.0))
        used = set()
        for frac in sorted(set(pauses)):
            if not 0.08 < frac < 0.92 or not cands:
                continue
            pos, i, bonus = min(cands, key=lambda c: abs(c[0] - frac) + c[2])
            if abs(pos - frac) < 0.22 and i not in used:
                used.add(i)
                if words[i + 1:i + 2] == [" "]:
                    words[i + 1] = ", "
                elif not words[i].endswith((",", " ")):
                    words[i] += ", "
    return "".join(words)


def main():
    out, inp = sys.stdout.buffer, sys.stdin.buffer
    real_stdout = os.dup(1)
    os.dup2(2, 1)  # the library prints progress: keep stdout for our replies only
    out = os.fdopen(real_stdout, "wb", buffering=0)
    import numpy as np
    from f5_tts_th.tts import TTS

    tts = TTS(model="v1", hf_cache_dir=os.environ.get("DUBTHAI_F5_CACHE") or None)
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
            fix = None
            if req.get("target"):  # exact length wanted (seconds of new speech) -> total incl. the reference
                import soundfile as sf

                fix = sf.info(req["ref"]).duration + 0.05 + float(req["target"])
            wav = tts.infer(req["ref"], req["ref_text"], respell(req["text"], req.get("pauses") or ()), step=int(req.get("steps", 32)),
                            speed=float(req.get("speed", 1.0)), fix_duration=fix,
                            cfg=float(req.get("cfg", 2.0)))
            wav = np.asarray(wav, np.float32)
            out.write(json.dumps({"n": int(len(wav))}).encode() + b"\n" + wav.tobytes())
        except Exception as e:
            out.write(json.dumps({"error": repr(e)}).encode() + b"\n")


if __name__ == "__main__":
    main()
