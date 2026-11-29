"""Runs in the separate AI environment (.venv_f5): removes speech from film audio, keeps music + effects.

Protocol on stdin/stdout (binary): request = uint32 frames, uint32 sample_rate, then frames*2 float32 (stereo);
reply = frames*2 float32 = the same audio without the voices. Prints b"READY\n" once the model is loaded.
Model: Hybrid Demucs (Meta) trained on MUSDB-HQ + extra data, shipped with torchaudio."""
import os
import struct
import sys

import numpy as np
import torch
import torchaudio
from torchaudio.pipelines import HDEMUCS_HIGH_MUSDB_PLUS as BUNDLE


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
    out = sys.stdout.buffer
    inp = sys.stdin.buffer
    # CPU by default: ~4x faster than needed on 4 cores, and leaves the graphics card's memory to the
    # translator + voice models (all on a 12 GB card made everything 10x slower). DUBTHAI_SEPARATE_GPU=1 for GPU.
    dev = "cuda" if os.environ.get("DUBTHAI_SEPARATE_GPU") == "1" and torch.cuda.is_available() else "cpu"
    torch.set_num_threads(4)
    model = BUNDLE.get_model().to(dev).eval()
    msr = BUNDLE.sample_rate  # 44100
    voc = list(model.sources).index("vocals")
    out.write(b"READY\n")
    out.flush()
    while True:
        head = inp.read(8)
        if len(head) < 8:
            return
        n, sr = struct.unpack("<II", head)
        raw = inp.read(n * 8)
        x = torch.from_numpy(np.frombuffer(raw, np.float32).reshape(n, 2).T.copy())
        with torch.inference_mode():
            y = torchaudio.functional.resample(x, sr, msr).to(dev)
            mean, std = y.mean(), y.std() + 1e-8
            stems = model(((y - mean) / std)[None])[0] * std + mean  # (sources, 2, time)
            keep = [i for i in range(stems.shape[0]) if i != voc]
            bg = stems[keep].sum(0) - mean * (len(keep) - 1)
            bg = torchaudio.functional.resample(bg.float().cpu(), msr, sr)
        bg = bg[:, :n]
        if bg.shape[1] < n:
            bg = torch.nn.functional.pad(bg, (0, n - bg.shape[1]))
        out.write(np.ascontiguousarray(bg.numpy().T, dtype=np.float32).tobytes())
        out.flush()


if __name__ == "__main__":
    exit_with_parent()
    main()
