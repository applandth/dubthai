"""Everything the DubThai window does, without the window: settings + saved profiles, starting / stopping the
dubbing engine (run.py) and reading its progress, system checks, model download, and the local link for the
Chrome extension. The UI (app.pyw, HTML) only calls these methods and shows `snapshot()`."""
import json
import os
import re
import socket
import subprocess
import threading
import time
import webbrowser
from collections import deque

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETTINGS = os.path.join(HERE, "settings.json")
PROFILES = os.path.join(HERE, "profiles.json")
PY = os.path.join(HERE, ".venv", "Scripts", "python.exe")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
AGENT_PORT = 9440  # the Chrome extension talks to the app here (127.0.0.1 only)
EXT_DIR = os.path.join(HERE, "chrome_extension")
CHROME = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
          r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"]

DEFAULTS = {
    "url": "https://www.netflix.com", "preset": "sub_en_th", "quality": "high", "voice": "",
    "strength": 100, "shift": 0.0, "dynamics": 70, "smooth": 50, "timbre": False, "remove_voice": True,
    "actor_voice": True, "auto_gender": True, "duck": 20, "f5_model": "v1",
    # helpers that each can be switched on/off to compare (see FEATURES)
    "pause_marks": True, "pronounce": True, "eq": True, "speakers": True, "best_of": True, "align": True,
    "lookahead": True, "buffer": 120, "fullscreen": True, "layout": "emu",
    "thai_subs": True, "hide_web_subs": False,  # yellow translated subtitle / the site's own subtitle
    "optimized_for": "",  # the PC the settings were set up for (empty = set up on next start)
    "translator": "auto",  # 4bit = small on the graphics card (~3 GB), full = 8 GB; auto = what fits this PC
}
# what the user wants, in their words -> (source, in_lang, out_lang)
PRESETS = [
    {"id": "sub_en_th", "title": "หนังอังกฤษ มีซับ → พากย์ไทย",
     "desc": "แม่นที่สุด: คำแปลจากซับ จังหวะและอารมณ์จากเสียงนักแสดง (เปิดซับในเว็บด้วย)", "best": True,
     "run": ("ocr", "en", "th")},
    {"id": "asr_en_th", "title": "หนังอังกฤษ ไม่มีซับ → พากย์ไทย", "desc": "AI ฟังเสียงพูดภาษาอังกฤษแล้วแปลเอง", "run": ("asr", "en", "th")},
    {"id": "sub_th_th", "title": "หนังภาษาอื่น มีซับไทย → พากย์ไทย",
     "desc": "หนังเกาหลี จีน ญี่ปุ่น ฯลฯ ที่มีซับไทยแต่ไม่มีเสียงพากย์ไทย", "run": ("ocr", "th", "th")},
    {"id": "sub_th_en", "title": "หนังไทย มีซับไทย → พากย์อังกฤษ", "desc": "ฟังหนังไทยเป็นภาษาอังกฤษ ใช้ฝึกภาษาได้", "run": ("ocr", "th", "en")},
    {"id": "asr_th_en", "title": "หนังไทย ไม่มีซับ → พากย์อังกฤษ", "desc": "AI ฟังเสียงพูดภาษาไทยแล้วแปลเป็นอังกฤษ", "run": ("asr", "th", "en")},
]
EDGE_VOICES = {
    "th": [("th-TH-NiwatNeural", "นิวัฒน์", "ชาย"), ("th-TH-PremwadeeNeural", "เปรมวดี", "หญิง"),
           ("en-US-AvaMultilingualNeural", "เอวา", "หญิง"), ("en-US-AndrewMultilingualNeural", "แอนดรูว์", "ชาย")],
    "en": [("en-US-JennyNeural", "Jenny", "หญิง"), ("en-US-GuyNeural", "Guy", "ชาย"),
           ("en-US-AvaNeural", "Ava", "หญิง"), ("en-US-AndrewNeural", "Andrew", "ชาย")],
}
SITES = [("Netflix", "https://www.netflix.com"), ("YouTube", "https://www.youtube.com"),
         ("Disney+", "https://www.disneyplus.com"), ("Prime Video", "https://www.primevideo.com")]
ERRORS = {
    "no_virtual_device": ("ไม่พบอุปกรณ์เสียงเสมือน",
                          "โปรแกรมต้องใช้อุปกรณ์เสียงเสมือนเพื่อรับเสียงจากเว็บโดยไม่ให้เสียงต้นฉบับดังซ้อน\n\n"
                          "ติดตั้ง Steam (มีมาให้อัตโนมัติ) หรือ VB-Cable ฟรีจาก vb-audio.com แล้วเปิดโปรแกรมใหม่"),
    "no_internet": ("ต่ออินเทอร์เน็ตไม่ได้", "เสียงพากย์ AI ต้องใช้อินเทอร์เน็ต ตรวจการเชื่อมต่อแล้วกดเริ่มใหม่"),
    "audio": ("รับเสียงจากเว็บไม่ได้", "อุปกรณ์เสียงเสมือนมีปัญหา ลองถอด/เสียบหูฟัง หรือรีสตาร์ทเครื่องแล้วลองใหม่"),
    "tts": ("สร้างเสียงพากย์ไม่ได้", "ตรวจอินเทอร์เน็ต ระหว่างนี้ภาพและเสียงต้นฉบับยังเล่นตามปกติ"),
    "translator": ("ตัวแปลภาษาหยุดทำงาน",
                   "ประโยคที่เหลือจะพากย์ภาษาเดิม ปิดโปรแกรมอื่นที่ใช้การ์ดจอหนัก (เช่น เกม) แล้วเริ่มใหม่"),
    "gpu_black": ("ภาพดำ: ปิด 'ใช้การเร่งกราฟิก' ใน Chrome",
                  "Chrome ใช้การ์ดจอวาดวิดีโอ Windows เลยจับภาพไม่ได้ (เสียงพากย์ยังทำงาน)\n\n"
                  "Chrome > ⋮ > การตั้งค่า > ระบบ > ปิด 'ใช้การเร่งกราฟิกเมื่อพร้อมใช้งาน' > เปิดใหม่\n"
                  "หรือใช้แบบจอรวมในโปรแกรมนี้"),
    "crash": ("โปรแกรมพากย์หยุดทำงาน", "เกิดข้อผิดพลาดที่ไม่คาดคิด ดูรายละเอียดในหน้า 'บันทึก'"),
}
STEPS = {"step 1/4": 15, "step 2/4": 45, "step 3/4": 65, "step 4/4": 85, "[ready]": 100}
# setting -> live command for the running engine (value converter)
LIVE = {"strength": ("strength", lambda v: v / 100), "smooth": ("smooth", lambda v: v / 100),
        "shift": ("shift", float), "dynamics": ("dynamics", lambda v: v / 100), "duck": ("duck", lambda v: v / 100),
        "timbre": ("timbre", lambda v: int(bool(v))), "remove_voice": ("removevoice", lambda v: int(bool(v))),
        "actor_voice": ("actorvoice", lambda v: int(bool(v))), "thai_subs": ("thaisubs", lambda v: int(bool(v))),
        "hide_web_subs": ("websubs", lambda v: int(not v))}
# setting -> engine helper name (switchable live with "feature <name> 0/1")
FEATURES = {"pause_marks": "pause_marks", "pronounce": "pronounce", "eq": "eq", "speakers": "speakers",
            "best_of": "best_of", "align": "align", "lookahead": "lookahead"}
NOISE = re.compile(r"Loading weights|it/s\]|UserWarning|warnings\.warn|return_complex|WeightNorm|^\s*$")


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


class Controller:
    def __init__(self):
        self.s = dict(DEFAULTS, **_read_json(SETTINGS, {}))
        self.lock = threading.RLock()
        self.proc = None
        self.mode = "app"
        self.status, self.progress = "พร้อม - เลือกเว็บแล้วกดเริ่มดู", 0.0
        self.engine = {}
        self.log = deque(maxlen=600)
        self.alerts = deque()  # (title, message) for the UI to show once
        self.checks = {}
        self.download = {"running": False, "text": ""}
        self.started_seen = False
        self.clean_exit = False
        self.shown_errors = set()
        self.fullscreen_wanted = None  # the movie screen asked for full screen on/off (double-click / Esc)
        self.on_fullscreen = None  # set by the window
        self.embed_hwnd = None  # set by the window: the player is placed inside it
        self.on_exit_all = None  # set by the window: the user closed Chrome / the movie screen -> close the app
        self.exit_all = False
        from . import lifecycle

        self.job = lifecycle.new_job()  # the engine and all it starts die with this app (even on a crash)
        self.cleaned = threading.Event()  # leftovers from an earlier session are closed before we start

        def clean():
            try:
                lifecycle.clean_leftovers(HERE, log=self.log.append)
            finally:
                self.cleaned.set()

        threading.Thread(target=clean, daemon=True).start()
        self._viewport = None
        from .tts import f5_voices

        self.f5 = f5_voices()
        self.rec = None  # settings recommended for this PC (optimize.py)
        self._optimize_startup()
        threading.Thread(target=self._agent_server, daemon=True).start()
        threading.Thread(target=self._checks_worker, daemon=True).start()

    # ------------------------------------------------------------------ settings that fit this PC
    def _optimize_startup(self):
        from . import optimize

        try:
            self.hw = optimize.hardware()
            self.rec = optimize.recommend(self.hw)
        except Exception:
            self.hw, self.rec = {}, None
            return
        if not self.s.get("optimized_for"):  # first start: set everything up for this PC
            self.optimize(first=True)

    def optimize(self, first=False):
        """Settings that work on this PC (first start, or the 'ใช้ค่าที่แนะนำ' repair button): every sound / helper
        setting back to its default, then what this PC can run. Kept: the site, the dubbing type, the screen
        layout and subtitle choices."""
        if not self.rec:
            return {"ok": False}
        r = dict(self.rec["settings"])
        kind = r.pop("voice_kind", None)
        keep = {"url", "preset", "layout", "fullscreen", "thai_subs", "hide_web_subs", "profile", "optimized_for"}
        changes = {k: v for k, v in DEFAULTS.items() if k not in keep and k != "voice"}
        changes.update(r)
        cur = self.s.get("voice") or ""
        if kind == "edge" and (cur.startswith("f5:") or not cur):
            edge = [v["id"] for v in self.voices() if not v["id"].startswith("f5:")]
            changes["voice"] = edge[0] if edge else ""
        elif kind == "f5" and not cur.startswith("f5:") and self.f5:
            changes["voice"] = ""  # first voice = a real-person voice
        if kind != "f5":
            changes["actor_voice"] = False
        changes["optimized_for"] = self.rec["summary"]
        changes["profile"] = ""  # no saved set is in use any more
        self.update(changes)  # (while dubbing: sound settings and helpers apply at once)
        names = {"สูงมาก": "เปิดทุกอย่าง", "สูง": "เปิดเกือบทุกอย่าง (ตัวแปลแบบประหยัดการ์ดจอ)",
                 "กลาง": "ปิดตัวที่หนัก", "เริ่มต้น": "โหมดเบา"}
        self.alerts.append((
            "ปรับการตั้งค่าให้เหมาะกับเครื่องนี้แล้ว" if first else "ใช้ค่าที่แนะนำแล้ว",
            f"เครื่องนี้: {self.rec['summary']}\nระดับเครื่อง: {self.rec['tier']} - {names.get(self.rec['tier'], '')}\n\n"
            "ค่าทั้งหมดถูกตั้งให้พากย์ได้ลื่นและทันบนเครื่องนี้แล้ว ถ้าปรับให้หนักกว่าที่แนะนำ "
            "(เช่น เปิดตัวช่วยที่ปิดไว้ หรือเพิ่มเวลาเตรียมเสียง) อาจทำให้พากย์ไม่ทัน ไม่มีเสียงพากย์ หรือเครื่องหน่วง "
            "โปรแกรมจะเตือนทุกครั้งที่ปรับเกิน\n\nถ้าปรับแล้วใช้งานไม่ได้ กดปุ่ม \"ใช้ค่าที่แนะนำ\" (หน้าตั้งค่า, แผงข้างจอหนัง "
            "หรือใน Extension) เพื่อกลับมาใช้ค่าที่ใช้งานได้"
            + ("\n\nกำลังพากย์อยู่: เสียงพากย์และขนาดตัวแปลจะเปลี่ยนตอนเริ่มพากย์ครั้งถัดไป" if self.running() else "")))
        return {"ok": True, "settings": self.settings()}

    # ------------------------------------------------------------------ settings & profiles
    def settings(self):
        return dict(self.s)

    def out_lang(self, preset=None):
        p = next((p for p in PRESETS if p["id"] == (preset or self.s["preset"])), PRESETS[0])
        return p["run"][2]

    def voices(self, preset=None):
        lang = self.out_lang(preset)
        out = []
        if lang == "th":
            out += [{"id": f"f5:{n}", "name": n.replace("_", " "), "kind": "เสียงคนจริง", "natural": True}
                    for n in self.f5]
        out += [{"id": v, "name": name, "kind": f"Microsoft • {sex}", "natural": False}
                for v, name, sex in EDGE_VOICES[lang]]
        return out

    def update(self, changes):
        """Change settings (saved at once). While dubbing, voice settings apply live."""
        with self.lock:
            for k, v in changes.items():
                if k in DEFAULTS or k in ("profile",):
                    self.s[k] = v
                    if k in LIVE and self.running():
                        name, conv = LIVE[k]
                        self.send(f"set {name} {conv(v)}")
                    elif k in FEATURES and self.running():
                        self.send(f"feature {FEATURES[k]} {int(bool(v))}")
            if "preset" in changes and self.s.get("voice") and \
                    self.s["voice"] not in [v["id"] for v in self.voices()]:
                self.s["voice"] = ""  # that voice speaks the other language
            self.save()
        return self.settings()

    def save(self):
        try:
            _write_json(SETTINGS, self.s)
        except Exception:
            pass

    def profiles(self):
        return sorted(_read_json(PROFILES, {}).keys())

    def save_profile(self, name):
        name = (name or "").strip()[:40]
        if not name:
            return {"ok": False, "message": "ตั้งชื่อชุดการตั้งค่าก่อน"}
        data = _read_json(PROFILES, {})
        data[name] = {k: v for k, v in self.s.items() if k in DEFAULTS and k != "url"}
        _write_json(PROFILES, data)
        self.update({"profile": name})
        return {"ok": True, "profiles": self.profiles()}

    def load_profile(self, name):
        data = _read_json(PROFILES, {})
        if name not in data:
            return {"ok": False, "message": "ไม่พบชุดการตั้งค่านี้"}
        self.update(dict(data[name], profile=name))
        return {"ok": True, "settings": self.settings()}

    def delete_profile(self, name):
        data = _read_json(PROFILES, {})
        data.pop(name, None)
        _write_json(PROFILES, data)
        if self.s.get("profile") == name:
            self.update({"profile": ""})
        return {"ok": True, "profiles": self.profiles()}

    # ------------------------------------------------------------------ engine
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, mode="app"):
        """mode 'app': open our own Chrome. mode 'extension': dub the tab chosen in the user's own Chrome."""
        self.cleaned.wait(25)
        with self.lock:
            if self.proc:
                return {"ok": False, "message": "กำลังพากย์อยู่แล้ว"}
            if not os.path.exists(PY):
                return {"ok": False, "message": "ยังติดตั้งไม่ครบ: ไปที่หน้า ตรวจระบบ แล้วกด 'ติดตั้งส่วนที่ขาด'"}
            c = self.s
            if mode == "app" and not c["url"].strip():
                return {"ok": False, "message": "ใส่ลิงก์หนัง หรือเลือก Netflix / YouTube ก่อน"}
            p = next((p for p in PRESETS if p["id"] == c["preset"]), PRESETS[0])
            source, in_lang, out_lang = p["run"]
            where = ["--extension-mode"] if mode == "extension" else ["--launch", c["url"].strip(), "--browser", "chrome"]
            args = [PY, "-u", os.path.join(HERE, "run.py"), "--control-stdin", *where,
                    "--source", source, "--in-lang", in_lang, "--out-lang", out_lang,
                    "--tune-strength", str(c["strength"]), "--tune-shift", str(c["shift"]),
                    "--tune-dynamics", str(c["dynamics"]), "--tune-smooth", str(c["smooth"]),
                    "--duck", str(c["duck"] / 100)]
            voice = c["voice"] or self.voices()[0]["id"]
            args += ["--voice", voice]
            if int(c["buffer"]) > 0:
                args += ["--buffer", str(int(c["buffer"]))]
            if c["quality"] == "fast":
                args.append("--fast")
            if c["timbre"]:
                args += ["--voice-match", "timbre"]
            if c.get("remove_voice"):
                args.append("--remove-voice")
            if c.get("actor_voice") and voice.startswith("f5:"):
                args.append("--actor-voice")
            if c.get("auto_gender"):
                args.append("--auto-gender")
            args += ["--features", ",".join(f"{FEATURES[k]}={int(bool(c.get(k, True)))}" for k in FEATURES)]
            args += ["--thai-subs", "1" if c.get("thai_subs", True) else "0"]
            if c.get("hide_web_subs"):
                args.append("--hide-web-subs")
            if c.get("f5_model") in ("v1", "v2"):
                args += ["--f5-model", c["f5_model"]]
            self.embedded = mode == "app" and c["layout"] == "emu" and self.embed_hwnd
            if self.embedded:
                args += ["--embed", str(self.embed_hwnd)]
            elif mode == "app" and c["fullscreen"]:
                args.append("--fullscreen")
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", DUBTHAI_PARENT_PID=str(os.getpid()))
            tr = c.get("translator", "auto")
            if tr == "auto" and self.rec:
                tr = self.rec["settings"].get("translator", "auto")
            env["DUBTHAI_TRANSLATOR"] = tr
            self.mode = mode
            self.clean_exit, self.started_seen, self.shown_errors = False, False, set()
            self.engine, self.progress = {}, 5.0
            self.status = ("กำลังเตรียมระบบ... ครั้งแรกอาจใช้ 30-60 วินาที" if mode == "app" else
                           "กำลังเตรียมระบบ... แล้วกดเล่นวิดีโอในแท็บที่เลือกไว้")
            self.log.append("=== เริ่ม ===")
            try:  # the whole engine output of the last run, for finding problems afterwards (logs/last_run.log)
                os.makedirs(os.path.join(HERE, "logs"), exist_ok=True)
                self.logfile = open(os.path.join(HERE, "logs", "last_run.log"), "w", encoding="utf-8", buffering=1)
            except Exception:
                self.logfile = None
            self.proc = subprocess.Popen(args, cwd=HERE, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, env=env, creationflags=NO_WINDOW)
            from . import lifecycle

            lifecycle.assign(self.job, self.proc.pid)
            self.exit_all = False
            threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()
            if self._viewport:
                self.set_viewport(*self._viewport)
            return {"ok": True}

    def send(self, cmd):
        proc = self.proc
        if proc and proc.poll() is None:
            try:
                proc.stdin.write((cmd + "\n").encode())
                proc.stdin.flush()
            except Exception:
                pass

    def stop(self):
        proc = self.proc
        if not proc:
            return
        self.status = "กำลังหยุด... คืนค่าเสียงและปิด Chrome"
        self.send("quit")

        def killer():
            time.sleep(15)
            if proc.poll() is None:
                proc.kill()

        threading.Thread(target=killer, daemon=True).start()

    def pause(self):
        self.send("pause")

    def new_title(self):
        self.send("newtitle")

    def toggle_browser(self):
        self.send("browser")

    def set_viewport(self, x, y, w, h):
        """Where the movie goes inside the window (pixels, client area); 0 size = hide it."""
        self._viewport = (int(x), int(y), int(w), int(h))
        self.send("viewport {} {} {} {}".format(*self._viewport))

    def _reader(self, proc):
        for raw in iter(proc.stdout.readline, b""):
            try:
                self._handle(raw.decode("utf-8", errors="replace").rstrip("\r\n"))
            except Exception:
                pass
        proc.wait()
        self._finished(proc)

    logfile = None

    def _handle(self, line):
        f = self.logfile
        if f is not None and not line.startswith("[status]"):
            try:
                f.write(time.strftime("%H:%M:%S ") + line + "\n")
            except Exception:
                pass
        with self.lock:
            if line.startswith("[status]"):
                return self._status_line(line)
            if line.startswith("[ui] exit-all"):
                self.exit_all = True
                self.status = "กำลังปิดโปรแกรม..."
                return
            if line.startswith("[ui] newtitle"):
                self.status = "เลือกเรื่องใหม่ในหน้าต่าง Chrome แล้วกดเล่น"
                return
            if line.startswith("[ui] fullscreen"):
                self.fullscreen_wanted = line.strip().endswith("1")
                if self.on_fullscreen:
                    self.on_fullscreen(self.fullscreen_wanted)
                return
            for key, val in STEPS.items():
                if key in line:
                    self.progress = val
                    self.status = line.split("]", 1)[-1].replace(key, "").strip(" .") or self.status
            if line.startswith("[ready]"):
                self.status = self._ready_text()
            if line.startswith("[error]"):
                code = line.split()[1] if len(line.split()) > 1 else "crash"
                title, msg = ERRORS.get(code, ("เกิดข้อผิดพลาด", line[8:].strip()))
                self.status = "✖ " + title
                if code not in self.shown_errors:
                    self.shown_errors.add(code)
                    self.alerts.append((title, msg))
            if "[done]" in line:
                self.clean_exit = True
            if not NOISE.search(line):
                self.log.append(line)

    def _ready_text(self):
        if self.mode == "extension":
            return "พร้อมแล้ว กดเล่นวิดีโอในแท็บที่เลือกไว้ (เปิดซับด้วย)"
        return "พร้อมแล้ว เลือกเรื่องในหน้าต่าง Chrome เปิดซับ แล้วกดเล่น"

    def _status_line(self, line):
        kv = dict(re.findall(r"(\w+)=(\S+)", line))
        self.engine = kv
        self.started_seen = self.started_seen or kv.get("started") == "1"
        left = float(kv.get("buffer_left", "0") or 0)
        if kv.get("drm_black") == "1":
            self.status = "ภาพเป็นสีดำ (เว็บป้องกันการจับภาพ) เสียงพากย์ยังทำงาน"
        elif kv.get("paused") == "1":
            self.status = "หยุดชั่วคราว"
        elif kv.get("started") == "1" and left > 0:
            m, s = divmod(int(left), 60)
            self.status = f"กำลังเตรียมเสียงพากย์ หนังเริ่มในอีก {f'{m} นาที ' if m else ''}{s} วินาที"
            total = max(1.0, float(kv.get("delay", "1")))
            self.progress = 100 * (1 - left / total)
        elif kv.get("started") == "1" and kv.get("waiting") == "1":
            self.progress = 100
            self.status = "กำลังรอเสียงพากย์ให้ทันภาพ (ภาพหยุดรอสักครู่)"
        elif kv.get("started") == "1":
            self.progress = 100
            self.status = f"กำลังพากย์ • พากย์ไปแล้ว {kv.get('played')} ประโยค"
        elif self.progress >= 100:
            self.status = self._ready_text()

    def _finished(self, proc):
        with self.lock:
            if proc is not self.proc:
                return
            code = proc.returncode
            self.proc, self.engine, self.progress = None, {}, 0.0
            if not self.clean_exit:
                self.log.append(f"[หยุดผิดปกติ (code {code}) คืนค่าเสียง Chrome ให้แล้ว]")
                from . import lifecycle

                threading.Thread(target=lifecycle.clean_leftovers, args=(HERE, self.log.append),
                                 daemon=True).start()  # our Chrome / helpers left behind by the crash
                fix = ("from dubthai.audio_route import main_pids, restore_pid\n"
                       "[restore_pid(p) for p in main_pids('chrome.exe')]")
                subprocess.run([PY, "-c", fix], cwd=HERE, capture_output=True, creationflags=NO_WINDOW)
                if "crash" not in self.shown_errors:
                    self.alerts.append(("โปรแกรมพากย์หยุดทำงานกะทันหัน",
                                        "คืนค่าเสียงของ Chrome ให้แล้ว ดูรายละเอียดในหน้า 'บันทึก' แล้วลองเริ่มใหม่"))
            if not self.status.startswith("✖"):
                self.status = "หยุดแล้ว กดเริ่มดูเพื่อดูต่อ"
            if self.exit_all and self.on_exit_all:  # closed Chrome / the movie screen: close everything
                threading.Thread(target=self.on_exit_all, daemon=True).start()

    def snapshot(self, log_from=0):
        with self.lock:
            alerts = list(self.alerts)
            self.alerts.clear()
            log = list(self.log)
            return {
                "running": self.proc is not None, "mode": self.mode, "status": self.status,
                "progress": round(self.progress, 1), "engine": self.engine, "started": self.started_seen,
                "paused": self.engine.get("paused") == "1", "alerts": alerts, "checks": self.checks,
                "download": self.download, "log": log[log_from:] if log_from < len(log) else [],
                "log_total": len(log), "f5_voices": self.f5, "settings": self.settings(),
                "profiles": self.profiles(), "rec": self.rec, "embedded": bool(getattr(self, "embedded", False)) and self.running(),
            }

    def shutdown(self):
        self.save()
        if self.running():
            self.send("quit")
            t0 = time.time()
            while self.proc and self.proc.poll() is None and time.time() - t0 < 15:
                time.sleep(0.1)
            if self.proc and self.proc.poll() is None:
                self.proc.kill()

    # ------------------------------------------------------------------ system check / downloads / extras
    def run_checks(self):
        threading.Thread(target=self._checks_worker, daemon=True).start()

    def _checks_worker(self):
        res = {k: {"ok": None, "text": "กำลังตรวจ..."} for k in ("gpu", "vdev", "net", "models", "chrome")}
        self.checks = dict(res)
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                                 capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW).stdout.strip()
            res["gpu"] = {"ok": bool(out), "text": out.splitlines()[0] if out else "ไม่พบการ์ดจอ NVIDIA ระบบจะช้ามาก"}
        except Exception:
            res["gpu"] = {"ok": False, "text": "ไม่พบการ์ดจอ NVIDIA ระบบจะช้ามาก"}
        self.checks = dict(res)
        code = "from dubthai.audio_route import find_virtual_device as f; print(f() or '')"
        try:
            name = subprocess.run([PY, "-c", code], cwd=HERE, capture_output=True, text=True, timeout=30,
                                  creationflags=NO_WINDOW).stdout.strip()
        except Exception:
            name = ""
        res["vdev"] = {"ok": bool(name), "text": name or "ไม่พบ ติดตั้ง VB-Cable (ฟรี) หรือ Steam",
                       "fix": None if name else ("ไปหน้าดาวน์โหลด", "https://vb-audio.com/Cable/")}
        self.checks = dict(res)
        try:
            socket.create_connection(("speech.platform.bing.com", 443), timeout=5).close()
            res["net"] = {"ok": True, "text": "เชื่อมต่อบริการเสียง AI ได้"}
        except Exception:
            res["net"] = {"ok": False, "text": "เชื่อมต่อบริการเสียง AI ไม่ได้ ตรวจอินเทอร์เน็ต", "fix": ("ลองใหม่", "recheck")}
        self.checks = dict(res)
        try:
            out = subprocess.run([PY, "-m", "dubthai.prefetch", "--check"], cwd=HERE, capture_output=True, text=True,
                                 timeout=120, creationflags=NO_WINDOW, encoding="utf-8", errors="replace").stdout
            missing = [ln.split(" ", 4)[-1] for ln in out.splitlines() if " missing " in ln]
            ok = "[models] ready" in out
            res["models"] = {"ok": ok, "text": "ครบทุกตัว" if ok else "ยังไม่ได้ดาวน์โหลด: " + ", ".join(missing),
                             "fix": None if ok else ("ดาวน์โหลดเลย", "download")}
        except Exception:
            res["models"] = {"ok": False, "text": "ตรวจไม่ได้"}
        chrome = any(os.path.exists(p) for p in CHROME)
        res["chrome"] = {"ok": chrome, "text": "พบแล้ว" if chrome else "ไม่พบ Google Chrome",
                         "fix": None if chrome else ("ไปหน้าดาวน์โหลด", "https://www.google.com/chrome/")}
        self.checks = res

    def fix(self, action):
        if action == "recheck":
            self.run_checks()
        elif action == "download":
            self.download_models()
        elif action == "setup":  # the setup window: checks the PC and installs whatever is missing
            subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
                              "-File", os.path.join(HERE, "installer", "setup.ps1")], cwd=HERE, creationflags=NO_WINDOW)
        elif action.startswith("http"):
            webbrowser.open(action)

    def download_models(self):
        if self.download["running"]:
            return
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        proc = subprocess.Popen([PY, "-m", "dubthai.prefetch"], cwd=HERE, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, env=env, creationflags=NO_WINDOW)
        self.download = {"running": True, "text": "กำลังเริ่มดาวน์โหลด..."}

        def reader():
            for raw in iter(proc.stdout.readline, b""):
                line = raw.decode("utf-8", "replace").strip()
                if line.startswith(("[download]", "[error]", "[models]")):
                    self.download = {"running": True, "text": line.split("] ", 1)[-1]}
            self.download = {"running": False, "text": "ดาวน์โหลดเสร็จแล้ว"}
            self.run_checks()

        threading.Thread(target=reader, daemon=True).start()

    def fix_audio(self):
        code = ("from dubthai.audio_route import main_pids, restore_pid\n"
                "pids = main_pids('chrome.exe')\n[restore_pid(p) for p in pids]\nprint('reset', len(pids))")
        r = subprocess.run([PY, "-c", code], cwd=HERE, capture_output=True, text=True, creationflags=NO_WINDOW)
        self.log.append((r.stdout + r.stderr[-300:]).strip())
        return {"ok": True}

    def install_extension(self):
        os.startfile(EXT_DIR)
        chrome = next((p for p in CHROME if os.path.exists(p)), None)
        if chrome:
            subprocess.Popen([chrome, "chrome://extensions"])
        return {"ok": True}

    def open_folder(self, what):
        os.startfile({"voices": os.path.join(HERE, "voices"), "samples": os.path.join(HERE, "samples")}.get(what, HERE))

    # ------------------------------------------------------------------ Chrome extension link
    def _agent_server(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        ctl = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, obj, code=200):
                body = json.dumps(obj, ensure_ascii=False).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_OPTIONS(self):
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.end_headers()

            def do_GET(self):
                snap = ctl.snapshot(log_from=10 ** 9)
                snap.pop("log", None)
                self._send(dict(snap, app="dubthai"))

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                try:
                    data = json.loads(self.rfile.read(n) or b"{}")
                except ValueError:
                    data = {}
                path = self.path
                if path.startswith("/start"):
                    changes = {k: v for k, v in data.items() if k in DEFAULTS}
                    ctl.update(changes)
                    self._send(ctl.start(mode="extension"))
                elif path.startswith("/stop"):
                    ctl.stop()
                    self._send({"ok": True})
                elif path.startswith("/newtitle"):
                    ctl.new_title()
                    self._send({"ok": True})
                elif path.startswith("/optimize"):
                    self._send(ctl.optimize())
                elif path.startswith("/settings"):
                    self._send({"ok": True, "settings": ctl.update(data)})
                elif path.startswith("/profile/load"):
                    self._send(ctl.load_profile(data.get("name", "")))
                elif path.startswith("/profile/save"):
                    self._send(ctl.save_profile(data.get("name", "")))
                elif path.startswith("/cmd"):
                    ctl._legacy_cmd(str(data.get("cmd", "")))
                    self._send({"ok": True})
                else:
                    self._send({"ok": False}, 404)

        try:
            ThreadingHTTPServer(("127.0.0.1", AGENT_PORT), H).serve_forever()
        except OSError:
            pass  # port busy: the extension link just won't be available

    def _legacy_cmd(self, cmd):
        """'set strength 0.8' style commands (older side panel) -> settings (so the window shows them too)."""
        parts = cmd.split()
        names = {v[0]: k for k, v in LIVE.items()}
        if len(parts) == 3 and parts[0] == "set" and parts[1] in names:
            key, v = names[parts[1]], float(parts[2])
            if key in ("timbre", "remove_voice", "actor_voice", "thai_subs"):
                v = bool(v)
            elif key == "hide_web_subs":
                v = not bool(v)
            elif key != "shift":
                v = v * 100
            self.update({key: v})
        elif cmd == "pause":
            self.pause()
        else:
            self.send(cmd)
