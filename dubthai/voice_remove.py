"""Remove the actors' voices from the film audio (keep music + sound effects), so the dub never talks over them.

Uses the delay we already have: the separator runs a few seconds ahead of playback on the captured audio,
6 s at a time (+1.5 s context each side so the seams are clean), in a separate process / Python environment.
Parts that aren't ready in time simply play the original audio, ducked as before."""
import os
import struct
import subprocess
import threading
import time

import numpy as np

from .buffers import AudioRing

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AI_PY = os.path.join(HERE, ".venv_f5", "Scripts", "python.exe")
SERVER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "helpers", "separate_server.py")


def available():
    return os.path.exists(AI_PY)


def use_gpu():
    """Graphics card for the separator when it has room (>= 10 GB): ~0.1 s per 9 s of audio and ~1 GB of card
    memory. On the processor it took 1.4 s with nothing else running, but 5-12 s per 6 s while Chrome was playing
    a film (the browser decodes the video on the processor): it fell behind and every line waited for it."""
    if os.environ.get("DUBTHAI_SEPARATE_GPU") in ("0", "1"):
        return os.environ["DUBTHAI_SEPARATE_GPU"] == "1"
    try:
        from .optimize import hardware

        return hardware()["vram"] >= 10
    except Exception:
        return False


class VoiceRemover(threading.Thread):
    CHUNK, CTX = 6.0, 1.5

    def __init__(self, ring, play_pos, log=print):
        super().__init__(daemon=True)
        self.ring, self.play_pos, self.log = ring, play_pos, log
        self.sr = ring.sr
        self.bg = None  # AudioRing on the same timeline as `ring`, without voices
        self.ready_until = None
        self.ok = False
        self.stop_evt = threading.Event()
        self.proc = None

    gpu = False

    def behind(self, t1):
        """Seconds until audio up to t1 should be ready (None = falling behind: don't wait for it)."""
        ru = self.ready_until
        if not self.ok or ru is None:
            return None
        lag = t1 - ru  # not separated yet
        if lag <= 0:
            return 0.0
        # one chunk is done once CHUNK + CTX s more audio is in, plus the time it takes to separate
        return lag + self.CTX + 1.0 if lag <= 2 * self.CHUNK else None

    def covers(self, t0, t1):
        bg = self.bg
        return self.ok and bg is not None and bg.t0 is not None and bg.t0 <= t0 and t1 <= (self.ready_until or 0)

    def _start(self):
        self.gpu = use_gpu()
        env = dict(os.environ, DUBTHAI_SEPARATE_GPU="1" if self.gpu else "0")
        self.proc = subprocess.Popen([AI_PY, "-u", SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, creationflags=0x08000000, env=env)  # no console
        line = self.proc.stdout.readline()
        if line.strip() != b"READY":
            raise RuntimeError("separator did not start")

    def _separate(self, x):
        n = len(x)
        self.proc.stdin.write(struct.pack("<II", n, self.sr) + np.ascontiguousarray(x, np.float32).tobytes())
        self.proc.stdin.flush()
        raw = self.proc.stdout.read(n * 8)
        if len(raw) < n * 8:
            raise EOFError("separator stopped")
        return np.frombuffer(raw, np.float32).reshape(n, 2)

    def run(self):
        try:
            self._start()
        except Exception as e:
            self.log(f"[warn] ตัดเสียงพูดต้นฉบับไม่ได้ ({e}) - ใช้วิธีลดเสียงต้นฉบับแทน")
            return
        self.ok = True
        self.log(f"[voice-remove] พร้อมตัดเสียงพูดต้นฉบับ (เหลือเพลง+เสียงประกอบ) ใช้{'การ์ดจอ' if self.gpu else 'ซีพียู'}")
        chunk_n = int(self.CHUNK * self.sr)
        done = None
        slow = 0.0
        while not self.stop_evt.is_set():
            latest, t0 = self.ring.latest_time(), self.ring.t0
            if latest is None:
                time.sleep(0.1)
                continue
            pos = self.play_pos()
            if done is None or (pos is not None and pos > done):
                # just started, or playback overtook us (delay too short): restart a little ahead of playback
                done = max(t0, (pos or t0) + 1.0)
                self.bg, self.ready_until = AudioRing(self.sr, 2, self.ring.size / self.sr), None
            if latest < done + self.CHUNK + self.CTX:
                time.sleep(0.05)
                continue
            a = max(t0, done - self.CTX)
            x = self.ring.read(a, int((done + self.CHUNK + self.CTX - a) * self.sr))
            off = int(round((done - a) * self.sr))
            if np.abs(x).max() < 1e-4:
                y = np.zeros((chunk_n, 2), np.float32)  # silence: nothing to separate
            else:
                t_s = time.monotonic()
                try:
                    y = self._separate(x)[off:off + chunk_n]
                except Exception as e:
                    self.ok = False
                    self.log(f"[warn] ตัวตัดเสียงพูดหยุดทำงาน ({e!r}) - ใช้วิธีลดเสียงต้นฉบับแทน")
                    return
                took = time.monotonic() - t_s
                if took > self.CHUNK * 0.8 and time.monotonic() - slow > 60:
                    slow = time.monotonic()
                    self.log(f"[warn] ตัดเสียงพูดช้า ({took:.1f}s ต่อ {self.CHUNK:.0f}s) - "
                             f"{'การ์ดจอ' if self.gpu else 'ซีพียู'}ทำงานหนัก")
            self.bg.write(done, y)
            done += chunk_n / self.sr
            self.ready_until = done

    def stop(self):
        self.stop_evt.set()
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=3)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass
