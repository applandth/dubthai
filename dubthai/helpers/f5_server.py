"""Runs in the separate AI environment (.venv_f5): F5-TTS-THAI, natural Thai speech in the voice of a short
reference clip (voice cloning, VIZINTZOR/F5-TTS-THAI, CC-BY-4.0).

Protocol: one JSON line per request {"text", "ref", "ref_text", "speed"} on stdin; reply = JSON line {"n": samples}
then n float32 samples (mono, 24 kHz) on stdout, or {"error": "..."}. Prints READY once the model is loaded."""
import json
import os
import sys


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
            wav = tts.infer(req["ref"], req["ref_text"], req["text"], step=int(req.get("steps", 32)),
                            speed=float(req.get("speed", 1.0)), fix_duration=fix)
            wav = np.asarray(wav, np.float32)
            out.write(json.dumps({"n": int(len(wav))}).encode() + b"\n" + wav.tobytes())
        except Exception as e:
            out.write(json.dumps({"error": repr(e)}).encode() + b"\n")


if __name__ == "__main__":
    main()
