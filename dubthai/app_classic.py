"""DubThai - the app window (Thai UI).
Home: paste a link -> pick a dubbing preset -> one big Start button. Voice / advanced settings and a system
check live in their own tabs. Starts/stops run.py, shows friendly progress & errors, remembers settings."""
import json
import os
import queue
import re
import socket
import subprocess
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the DubThai folder
SETTINGS = os.path.join(HERE, "settings.json")
PY = os.path.join(HERE, ".venv", "Scripts", "python.exe")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FONT = "Leelawadee UI"

DEFAULTS = {
    "url": "https://www.netflix.com", "preset": "sub_en_th", "quality": "high", "voice": "",
    "strength": 100, "shift": 0.0, "dynamics": 70, "smooth": 50, "timbre": False, "remove_voice": True, "duck": 20, "buffer": 120,
    "fullscreen": True, "theme": "dark", "layout": "emu",
}
AGENT_PORT = 9440  # the Chrome extension talks to this window here (127.0.0.1 only)
EXT_DIR = os.path.join(HERE, "chrome_extension")
# what the user wants, in their words -> (source, in_lang, out_lang)
PRESETS = [
    ("sub_en_th", "ซับอังกฤษ → พากย์ไทย", "แนะนำ: แม่นที่สุด ต้องเปิดซับอังกฤษในเว็บ", ("ocr", "en", "th")),
    ("asr_en_th", "เสียงอังกฤษ → พากย์ไทย", "ใช้เมื่อไม่มีซับ (ฟังเสียงพูดแล้วแปล)", ("asr", "en", "th")),
    ("sub_th_th", "ซับไทย → อ่านออกเสียงไทย", "มีซับไทยอยู่แล้ว อยากฟังแทนอ่าน", ("ocr", "th", "th")),
    ("sub_th_en", "ซับไทย → พากย์อังกฤษ", "ฝึกภาษาอังกฤษจากหนังไทย", ("ocr", "th", "en")),
    ("asr_th_en", "เสียงไทย → พากย์อังกฤษ", "หนังไทยไม่มีซับ", ("asr", "th", "en")),
]
VOICE_CHOICES = {
    "th": ["th-TH-NiwatNeural (ชาย)", "th-TH-PremwadeeNeural (หญิง)", "en-US-AvaMultilingualNeural (หญิง)",
           "en-US-AndrewMultilingualNeural (ชาย)"],
    "en": ["en-US-JennyNeural (หญิง)", "en-US-GuyNeural (ชาย)", "en-US-AvaNeural (หญิง)", "en-US-AndrewNeural (ชาย)"],
}
SITES = [("Netflix", "https://www.netflix.com"), ("YouTube", "https://www.youtube.com"),
         ("Disney+", "https://www.disneyplus.com"), ("Prime Video", "https://www.primevideo.com")]

# "[error] <code> ..." lines from run.py -> what to tell the user
ERRORS = {
    "no_virtual_device": ("ไม่พบอุปกรณ์เสียงเสมือน",
                          "โปรแกรมต้องใช้อุปกรณ์เสียงเสมือนเพื่อรับเสียงจากเว็บโดยไม่ให้เสียงต้นฉบับดังซ้อน\n\n"
                          "วิธีแก้ (เลือกอย่างใดอย่างหนึ่ง):\n• ติดตั้ง Steam (มีมาให้อัตโนมัติ)\n"
                          "• ติดตั้ง VB-Cable ฟรีจาก vb-audio.com\nแล้วเปิดโปรแกรมใหม่"),
    "no_internet": ("ต่ออินเทอร์เน็ตไม่ได้", "เสียงพากย์ AI ต้องใช้อินเทอร์เน็ต\nตรวจการเชื่อมต่อแล้วกดเริ่มใหม่"),
    "audio": ("รับเสียงจากเว็บไม่ได้", "อุปกรณ์เสียงเสมือนมีปัญหา ลองถอด/เสียบหูฟัง หรือรีสตาร์ทเครื่องแล้วลองใหม่"),
    "tts": ("สร้างเสียงพากย์ไม่ได้", "ตรวจอินเทอร์เน็ต - ระหว่างนี้ภาพและเสียงต้นฉบับยังเล่นตามปกติ"),
    "translator": ("ตัวแปลภาษาหยุดทำงาน", "ประโยคที่เหลือจะพากย์ภาษาเดิม ปิดโปรแกรมอื่นที่ใช้การ์ดจอหนัก (เช่น เกม) แล้วเริ่มใหม่"),
    "gpu_black": ("ภาพดำ - ปิด 'ใช้การเร่งกราฟิก' ใน Chrome แล้วเปิด Chrome ใหม่",
                  "Chrome ใช้การ์ดจอวาดวิดีโอ Windows เลยจับภาพวิดีโอไม่ได้ (เสียงพากย์ยังทำงาน)\n\n"
                  "วิธีแก้:\n1. Chrome > ⋮ > การตั้งค่า > ระบบ\n2. ปิด 'ใช้การเร่งกราฟิกเมื่อพร้อมใช้งาน'\n"
                  "3. กด 'เปิดใหม่' แล้วกด 'พากย์แท็บนี้' อีกครั้ง\n\n"
                  "หรือใช้แบบจอรวมในโปรแกรมนี้ (เปิด Chrome ที่ตั้งค่าไว้แล้วให้เอง)"),
    "crash": ("โปรแกรมพากย์หยุดทำงาน", "เกิดข้อผิดพลาดที่ไม่คาดคิด ดูรายละเอียดในแท็บ 'บันทึก'"),
}
STEPS = {"step 1/4": 15, "step 2/4": 45, "step 3/4": 65, "step 4/4": 85, "[ready]": 100}


def load_settings():
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            s.update(json.load(f))
    except Exception:
        pass
    return s


def single_instance():
    """Only one DubThai window at a time (two would fight over the browser and the sound device)."""
    import ctypes

    handle = ctypes.windll.kernel32.CreateMutexW(None, False, "DUBTHAI_app_single_instance")
    return handle if ctypes.windll.kernel32.GetLastError() != 183 else None  # 183 = already exists


class Tooltip:
    def __init__(self, widget, text):
        self.widget, self.text, self.tip = widget, text, None
        widget.bind("<Enter>", self.show)
        widget.bind("<Leave>", self.hide)

    def show(self, _=None):
        x, y = self.widget.winfo_rootx() + 20, self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x}+{y}")
        tk.Label(self.tip, text=self.text, justify="left", bg="#2b2b30", fg="#f0f0f0", relief="solid", bd=1,
                 font=(FONT, 9), padx=8, pady=5, wraplength=360).pack()

    def hide(self, _=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


class App:
    def __init__(self, root):
        self.root = root
        self.proc = None
        self.q = queue.Queue()
        self.clean_exit = False
        self.started_seen = False
        self.shown_errors = set()
        self.s = load_settings()
        root.title("DubThai - พากย์ไทยอัตโนมัติ")
        root.geometry("820x760")
        root.minsize(720, 640)
        try:
            import sv_ttk

            sv_ttk.set_theme(self.s.get("theme", "dark"))
        except Exception:
            pass
        st = ttk.Style()
        for name in ("TLabel", "TButton", "TRadiobutton", "TCheckbutton", "TLabelframe.Label", "TNotebook.Tab"):
            st.configure(name, font=(FONT, 10))
        st.configure("Title.TLabel", font=(FONT, 18, "bold"))
        st.configure("Sub.TLabel", font=(FONT, 10), foreground="#9aa0a6")
        st.configure("Hint.TLabel", font=(FONT, 9), foreground="#9aa0a6")
        st.configure("Status.TLabel", font=(FONT, 11, "bold"))
        st.configure("Big.TButton", font=(FONT, 13, "bold"), padding=(18, 10))
        self.mode, self.engine_kv, self.snapshot = "app", {}, {}
        from dubthai.tts import f5_voices

        self.f5_list = f5_voices()
        self._build()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(150, self._poll)
        root.after(300, self.run_checks)
        threading.Thread(target=self._agent_server, daemon=True).start()

    # ======================================================================== Chrome extension link
    def _agent_server(self):
        """Tiny local HTTP API for the DubThai Chrome extension (side panel): state / start / stop / live settings."""
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        app = self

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
                self._send(dict(app.snapshot, app="dubthai"))

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                try:
                    data = json.loads(self.rfile.read(n) or b"{}")
                except ValueError:
                    data = {}
                if self.path.startswith("/start"):
                    if app.proc:
                        return self._send({"ok": False, "message": "กำลังพากย์อยู่แล้ว - กดหยุดก่อน"})
                    app.q.put(("call", lambda: app.start_from_extension(data)))
                    self._send({"ok": True})
                elif self.path.startswith("/stop"):
                    app.q.put(("call", app.stop))
                    self._send({"ok": True})
                elif self.path.startswith("/newtitle"):
                    app.q.put(("call", app.new_title))
                    self._send({"ok": True})
                elif self.path.startswith("/cmd"):
                    app.q.put(("call", lambda: app.apply_cmd(str(data.get("cmd", "")))))
                    self._send({"ok": True})
                else:
                    self._send({"ok": False}, 404)

        try:
            ThreadingHTTPServer(("127.0.0.1", AGENT_PORT), H).serve_forever()
        except OSError:
            pass  # port busy: the extension link just won't be available

    def apply_cmd(self, cmd):
        """A live change from the side panel: mirror it in this window's sliders too, then pass it on."""
        parts = cmd.split()
        if len(parts) == 3 and parts[0] == "set":
            var = {"strength": self.strength, "smooth": self.smooth, "shift": self.shift,
                   "dynamics": self.dynamics, "duck": self.duck}.get(parts[1])
            if var is not None:
                v = float(parts[2])
                var.set(v if parts[1] == "shift" else v * 100)
            if parts[1] == "timbre":
                self.timbre.set(parts[2] not in ("0", "0.0"))
            if parts[1] == "removevoice":
                self.remove_voice.set(parts[2] not in ("0", "0.0"))
        self._send(cmd)

    def start_from_extension(self, data):
        keys = {"preset": self.preset, "voice": self.voice}
        for k, var in keys.items():
            if data.get(k):
                var.set(data[k])
        for k in ("strength", "smooth", "shift", "dynamics", "duck"):
            if k in data:
                getattr(self, k).set(float(data[k]))
        if "buffer" in data:
            self.buffer.set(int(data["buffer"]))
        if "timbre" in data:
            self.timbre.set(bool(data["timbre"]))
        if "remove_voice" in data:
            self.remove_voice.set(bool(data["remove_voice"]))
        self._voices()
        if data.get("voice"):
            match = [c for c in self.voice_box["values"] if c.startswith(data["voice"])]
            if match:
                self.voice.set(match[0])
        self.start(mode="extension")

    def new_title(self):
        """Stop this movie and pick another one (the engine resets its buffer when the next one plays)."""
        self.set_fullscreen(False)
        self._send("newtitle")

    def install_extension(self):
        messagebox.showinfo(
            "ติดตั้ง Chrome Extension (ครั้งเดียว)",
            "1. Chrome จะเปิดหน้า chrome://extensions ให้\n"
            "2. เปิดสวิตช์ 'Developer mode' มุมขวาบน\n"
            "3. กด 'Load unpacked' แล้วเลือกโฟลเดอร์ที่โปรแกรมเปิดให้ (chrome_extension)\n"
            "4. กดไอคอนจิ๊กซอว์ แล้วปักหมุด 'DubThai พากย์ไทย'\n\n"
            "ใช้งาน: เปิดหน้าหนัง > กดไอคอน DubThai > แผงตั้งค่าจะเปิดข้างจอ > กด 'พากย์แท็บนี้'\n"
            "(หน้าต่างโปรแกรมนี้ต้องเปิดค้างไว้)")
        os.startfile(EXT_DIR)
        chrome = next((p for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                                   r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe")
                       if os.path.exists(p)), None)
        if chrome:
            subprocess.Popen([chrome, "chrome://extensions"])

    # ======================================================================== UI
    def _build(self):
        head = ttk.Frame(self.root, padding=(16, 12, 16, 4))
        head.pack(fill="x")
        ttk.Label(head, text="🎬  พากย์ไทยอัตโนมัติ", style="Title.TLabel").pack(anchor="w")
        ttk.Label(head, text="ดู Netflix / YouTube / Disney+ พร้อมเสียงพากย์ AI ที่จูนตามเสียงนักแสดง",
                  style="Sub.TLabel").pack(anchor="w")

        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=12, pady=6)
        self.tab_home = ttk.Frame(self.nb, padding=12)
        self.tab_voice = ttk.Frame(self.nb, padding=12)
        self.tab_adv = ttk.Frame(self.nb, padding=12)
        self.tab_check = ttk.Frame(self.nb, padding=12)
        self.tab_log = ttk.Frame(self.nb, padding=8)
        self.nb.add(self.tab_home, text="  ดูหนัง  ")
        self.nb.add(self.tab_voice, text="  เสียงพากย์  ")
        self.nb.add(self.tab_adv, text="  ตั้งค่า  ")
        self.nb.add(self.tab_check, text="  ตรวจระบบ  ")
        self.nb.add(self.tab_log, text="  บันทึก  ")
        self._build_home()
        self._build_voice()
        self._build_adv()
        self._build_check()
        self._build_log()

        bottom = ttk.Frame(self.root, padding=(16, 4, 16, 12))
        bottom.pack(fill="x")
        self.head, self.bottom = head, bottom
        self.progress = ttk.Progressbar(bottom, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(0, 6))
        self.status = tk.StringVar(value="พร้อม - วางลิงก์แล้วกดเริ่มดู")
        ttk.Label(bottom, textvariable=self.status, style="Status.TLabel", wraplength=760).pack(anchor="w")
        self._build_viewer()

    # ---------- all-in-one screen: the movie on the left, settings on the right (like an emulator) ----------
    def _build_viewer(self):
        self.viewer = ttk.Frame(self.root)
        self.screen = tk.Frame(self.viewer, bg="black")  # the dub player is placed inside this
        self.screen.pack(side="left", fill="both", expand=True)
        self.screen_msg = tk.Label(self.screen, bg="black", fg="#9aa0a6", font=(FONT, 14),
                                   text="เลือกเรื่องในหน้าต่าง Chrome ที่เปิดขึ้นมา\nเปิดซับ แล้วกดเล่น\n\n"
                                        "จอนี้จะเริ่มเตรียมเสียงพากย์ทันทีที่กดเล่น")
        self.screen_msg.place(relx=0.5, rely=0.5, anchor="center")
        side = ttk.Frame(self.viewer, padding=12, width=330)
        side.pack(side="right", fill="y")
        side.pack_propagate(False)
        self.sidebar = side
        ttk.Label(side, text="🎬 พากย์ไทย", style="Title.TLabel").pack(anchor="w")
        ttk.Label(side, textvariable=self.status, style="Hint.TLabel", wraplength=300).pack(anchor="w", pady=(4, 6))
        self.progress2 = ttk.Progressbar(side, mode="determinate", maximum=100)
        self.progress2.pack(fill="x")
        b1 = ttk.Frame(side)
        b1.pack(fill="x", pady=(10, 4))
        self.pause_btn2 = ttk.Button(b1, text="⏸ หยุดชั่วคราว", command=lambda: self._send("pause"))
        self.pause_btn2.pack(side="left", fill="x", expand=True)
        ttk.Button(b1, text="⛶ เต็มจอ", command=lambda: self.set_fullscreen(True)).pack(side="left", padx=(6, 0))
        b2 = ttk.Frame(side)
        b2.pack(fill="x")
        ttk.Button(b2, text="แสดง/ซ่อน Chrome", command=lambda: self._send("browser")).pack(side="left", fill="x",
                                                                                           expand=True)
        ttk.Button(b2, text="■ หยุด", command=self.stop).pack(side="left", padx=(6, 0))
        ttk.Button(side, text="🎬 เปลี่ยนเรื่อง (เลือกเรื่องใหม่)", command=self.new_title).pack(fill="x", pady=(4, 0))
        ttk.Separator(side).pack(fill="x", pady=10)
        ttk.Label(side, text="ปรับเสียงพากย์ (มีผลประโยคถัดไป)", style="Status.TLabel").pack(anchor="w")
        for label, var, lo, hi, unit, cmd, conv, res in (
                ("จูนตามเสียงในหนัง", self.strength, 0, 100, "%", "strength", lambda v: v / 100, 1),
                ("ความนุ่มนวลของโทน", self.smooth, 0, 100, "%", "smooth", lambda v: v / 100, 1),
                ("โทน สูง/ต่ำ", self.shift, -6, 6, "", "shift", lambda v: v, 0.5),
                ("ดัง-เบาตามอารมณ์", self.dynamics, 0, 100, "%", "dynamics", lambda v: v / 100, 1),
                ("เสียงต้นฉบับตอนพากย์", self.duck, 0, 60, "%", "duck", lambda v: v / 100, 1)):
            self._side_slider(side, label, var, lo, hi, unit, cmd, conv, res)
        ttk.Checkbutton(side, text="ตัดเสียงพูดในหนังออก", variable=self.remove_voice,
                        command=lambda: self._send(f"set removevoice {int(self.remove_voice.get())}")).pack(
            anchor="w", pady=(8, 0))
        ttk.Checkbutton(side, text="ก๊อปเนื้อเสียงนักแสดง (ทดลอง)", variable=self.timbre,
                        command=lambda: self._send(f"set timbre {int(self.timbre.get())}")).pack(anchor="w", pady=8)
        ttk.Label(side, text="ในจอ: Space หยุด/เล่น • ดับเบิลคลิก เต็มจอ\nEsc ออกจากเต็มจอ • [ ] โทน • Q Q ปิด",
                  style="Hint.TLabel").pack(anchor="w", side="bottom")
        self.viewer_on = False

    def _side_slider(self, parent, label, var, lo, hi, unit, cmd, conv, res):
        ttk.Label(parent, text=label, style="Hint.TLabel").pack(anchor="w", pady=(6, 0))
        row = ttk.Frame(parent)
        row.pack(fill="x")
        val = ttk.Label(row, width=7)
        val.pack(side="right")

        def show(*_):
            v = var.get()
            val.configure(text=f"{v:+g}" if lo < 0 else f"{v:g}{unit}")

        def changed(_=None):
            var.set(round(var.get() / res) * res)
            self._send(f"set {cmd} {conv(var.get()):.3f}")

        ttk.Scale(row, from_=lo, to=hi, variable=var, command=changed).pack(side="left", fill="x", expand=True)
        var.trace_add("write", show)
        show()

    def enter_viewer(self):
        if self.viewer_on:
            return
        self.viewer_on = True
        for w in (self.head, self.nb, self.bottom):
            w.pack_forget()
        self.viewer.pack(fill="both", expand=True)
        self.root.state("zoomed")
        self.root.update_idletasks()

    def leave_viewer(self):
        if not self.viewer_on:
            return
        self.set_fullscreen(False)
        self.viewer.pack_forget()
        self.head.pack(fill="x")
        self.nb.pack(fill="both", expand=True, padx=12, pady=6)
        self.bottom.pack(fill="x")
        self.root.state("normal")
        self.viewer_on = False

    def set_fullscreen(self, on):
        """Full screen = the movie only; the sidebar folds away (Esc / double-click brings it back)."""
        if not self.viewer_on:
            return
        self.root.attributes("-fullscreen", bool(on))
        if on:
            self.sidebar.pack_forget()
        elif not self.sidebar.winfo_ismapped():
            self.sidebar.pack(side="right", fill="y", before=self.screen)

    def _build_home(self):
        f = self.tab_home
        ttk.Label(f, text="1.  ลิงก์หนังหรือเว็บที่จะดู", style="Status.TLabel").pack(anchor="w")
        self.url = tk.StringVar(value=self.s["url"])
        ttk.Entry(f, textvariable=self.url, font=("Segoe UI", 11)).pack(fill="x", pady=(4, 4))
        row = ttk.Frame(f)
        row.pack(fill="x")
        for name, u in SITES:
            ttk.Button(row, text=name, command=lambda u=u: self.url.set(u)).pack(side="left", padx=(0, 6))
        ttk.Label(row, text="หรือวางลิงก์เรื่องที่จะดู", style="Hint.TLabel").pack(side="left", padx=6)

        ttk.Label(f, text="2.  อยากได้แบบไหน", style="Status.TLabel").pack(anchor="w", pady=(16, 4))
        self.preset = tk.StringVar(value=self.s.get("preset", "sub_en_th"))
        for key, title, hint, _ in PRESETS:
            r = ttk.Frame(f)
            r.pack(fill="x", pady=1)
            ttk.Radiobutton(r, text=title, variable=self.preset, value=key, command=self._voices).pack(side="left")
            ttk.Label(r, text="   " + hint, style="Hint.TLabel").pack(side="left")

        ttk.Label(f, text="3.  กดเริ่ม แล้วเลือกเรื่อง + เปิดซับ + กดเล่นในหน้าต่าง Chrome ที่เปิดขึ้นมา",
                  style="Status.TLabel").pack(anchor="w", pady=(16, 8))
        btns = ttk.Frame(f)
        btns.pack(fill="x")
        self.start_btn = ttk.Button(btns, text="▶   เริ่มดูพร้อมพากย์", style="Big.TButton", command=self.start)
        try:
            self.start_btn.configure(style="Accent.TButton")
        except Exception:
            pass
        self.start_btn.pack(side="left", ipadx=10, ipady=6)
        self.stop_btn = ttk.Button(btns, text="■  หยุด", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", padx=8, ipady=6)
        self.pause_btn = ttk.Button(btns, text="⏸  หยุดชั่วคราว", command=lambda: self._send("pause"), state="disabled")
        self.pause_btn.pack(side="left", ipady=6)
        self.browser_btn = ttk.Button(btns, text="แสดง/ซ่อน Chrome", command=lambda: self._send("browser"),
                                      state="disabled")
        self.browser_btn.pack(side="left", padx=8, ipady=6)
        Tooltip(self.browser_btn, "เรียกหน้าต่าง Chrome กลับมา เช่น เพื่อเลือกตอนต่อไป")
        self.new_btn = ttk.Button(btns, text="🎬 เปลี่ยนเรื่อง", command=self.new_title, state="disabled")
        self.new_btn.pack(side="left", ipady=6)
        Tooltip(self.new_btn, "ทิ้งเรื่องที่ดูอยู่ แล้วเลือกเรื่องใหม่ใน Chrome\nกดเล่นเรื่องใหม่เมื่อไร จะเริ่มเตรียมเสียงพากย์ให้ใหม่")

        # one short label per line: Tk breaks Thai vowel marks apart when it draws very long lines
        tips = ["💡 ครั้งแรก: ล็อกอิน Netflix / Disney+ ในหน้าต่าง Chrome ที่โปรแกรมเปิด",
                "     (ล็อกอินครั้งเดียว โปรแกรมจำไว้ให้)",
                "💡 พอกดเล่น จอดูหนังจะขึ้นมา และเตรียมเสียงพากย์ล่วงหน้าให้",
                "💡 ในจอดูหนัง: Space หยุด/เล่น  •  ดับเบิลคลิก เต็มจอ  •  [ ] ปรับโทนเสียง",
                "     ขยับเมาส์เพื่อดูปุ่มทั้งหมด"]
        box = ttk.Frame(f)
        box.pack(anchor="w", pady=(16, 0))
        for t in tips:
            ttk.Label(box, text=t, style="Hint.TLabel").pack(anchor="w")

    def _slider(self, parent, label, var, lo, hi, unit, cmd, conv, res=1, tip=None):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=6)
        lab = ttk.Label(row, text=label, width=24)
        lab.pack(side="left")
        if tip:
            Tooltip(lab, tip)
        val = ttk.Label(row, width=14)
        val.pack(side="right")

        def show(v):
            val.configure(text=f"{v:+g}{unit}" if lo < 0 else f"{v:g}{unit}")

        def changed(_=None):
            v = round(var.get() / res) * res
            var.set(v)
            show(v)
            self._send(f"set {cmd} {conv(v):.3f}")

        ttk.Scale(row, from_=lo, to=hi, variable=var, command=changed).pack(side="left", fill="x", expand=True, padx=8)
        show(var.get())

    def _build_voice(self):
        f, s = self.tab_voice, self.s
        ttk.Label(f, text="เสียง AI ที่ใช้พากย์", style="Status.TLabel").pack(anchor="w")
        self.voice = tk.StringVar()
        self.voice_box = ttk.Combobox(f, textvariable=self.voice, state="readonly", width=42)
        self.voice_box.pack(anchor="w", pady=(4, 12))
        self._voices(initial=s.get("voice"))
        ttk.Label(f, text="ปรับเสียงพากย์ให้เหมือนคนพูดในหนัง  (ปรับได้ระหว่างดู มีผลตั้งแต่ประโยคถัดไป)",
                  style="Status.TLabel").pack(anchor="w")
        self.strength = tk.DoubleVar(value=s["strength"])
        self.shift = tk.DoubleVar(value=s["shift"])
        self.dynamics = tk.DoubleVar(value=s["dynamics"])
        self.duck = tk.DoubleVar(value=s["duck"])
        self._slider(f, "จูนตามเสียงในหนัง", self.strength, 0, 100, "%", "strength", lambda v: v / 100,
                     tip="100% = เสียงพากย์ขึ้นลงตามนักแสดงทุกจังหวะ\n0% = เสียง AI แบบเรียบๆ")
        self._slider(f, "โทนเสียง สูง/ต่ำ", self.shift, -6, 6, " ครึ่งเสียง", "shift", lambda v: v, res=0.5,
                     tip="ดันเสียงพากย์ให้สูงขึ้น (+) หรือต่ำลง (-) เช่น ตัวละครเสียงแหลม/เสียงทุ้ม")
        self.smooth = tk.DoubleVar(value=s.get("smooth", 50))
        self._slider(f, "ความนุ่มนวลของโทน", self.smooth, 0, 100, "%", "smooth", lambda v: v / 100,
                     tip="สูง = เสียงพากย์ค่อยๆ ไต่ขึ้นลงอย่างนุ่มนวล (เฉลี่ยโทน)\n"
                         "ต่ำ = ตามนักแสดงไวขึ้น มีชีวิตชีวา แต่อาจฟังกระโดด")
        self._slider(f, "ดัง-เบาตามอารมณ์", self.dynamics, 0, 100, "%", "dynamics", lambda v: v / 100,
                     tip="นักแสดงตะโกน เสียงพากย์ก็ดังขึ้น พูดเบา ก็เบาลง")
        self._slider(f, "เสียงต้นฉบับตอนพากย์", self.duck, 0, 60, "%", "duck", lambda v: v / 100,
                     tip="ความดังของเสียงหนังต้นฉบับขณะที่เสียงพากย์กำลังพูด (0 = เงียบสนิท)")
        self.timbre = tk.BooleanVar(value=s["timbre"])
        cb = ttk.Checkbutton(f, text="ก๊อปเนื้อเสียงนักแสดงด้วย (ทดลอง)", variable=self.timbre,
                             command=lambda: self._send(f"set timbre {int(self.timbre.get())}"))
        cb.pack(anchor="w", pady=(10, 0))
        Tooltip(cb, "ทำให้เนื้อเสียงพากย์คล้ายนักแสดงมากขึ้น บางเรื่องอาจฟังแปร่ง ลองเปิด/ปิดเทียบดูได้")
        self.remove_voice = tk.BooleanVar(value=s.get("remove_voice", True))
        cb2 = ttk.Checkbutton(f, text="ตัดเสียงพูดในหนังออก (เหลือแต่เพลง + เสียงประกอบ)", variable=self.remove_voice,
                              command=lambda: self._send(f"set removevoice {int(self.remove_voice.get())}"))
        cb2.pack(anchor="w", pady=(6, 0))
        Tooltip(cb2, "AI แยกเสียงคนพูดออกจากเสียงหนัง เสียงพากย์จะไม่ซ้อนกับเสียงนักแสดง\n"
                     "ปิด = ใช้วิธีลดเสียงต้นฉบับตอนพากย์แทน")

    def _build_adv(self):
        f, s = self.tab_adv, self.s
        ttk.Label(f, text="เตรียมเสียงพากย์ล่วงหน้า (บัฟเฟอร์)", style="Status.TLabel").pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(4, 2))
        self.buffer = tk.IntVar(value=int(s.get("buffer", 120)))
        for secs, label in ((0, "ไม่รอ"), (60, "1 นาที"), (120, "2 นาที (แนะนำ)"), (300, "5 นาที")):
            ttk.Radiobutton(row, text=label, variable=self.buffer, value=secs).pack(side="left", padx=(0, 14))
        for t in ("ยิ่งรอนาน ระบบยิ่งมีเวลาแปลและจูนเสียงให้ดี ภาพกับเสียงตรงกันเสมอ",
                  "ไม่รอ = เริ่มทันที แต่ถ้าเครื่องช้า เสียงพากย์อาจข้ามบางประโยค"):
            ttk.Label(f, text=t, style="Hint.TLabel").pack(anchor="w")

        ttk.Label(f, text="ความแม่นยำ", style="Status.TLabel").pack(anchor="w", pady=(14, 2))
        self.quality = tk.StringVar(value=s["quality"])
        ttk.Radiobutton(f, text="คุณภาพสูง - แปลด้วย AI ภาษาไทย (Typhoon) เข้าใจสำนวน",
                        variable=self.quality, value="high").pack(anchor="w")
        ttk.Radiobutton(f, text="เร็ว - ตัวแปลเล็ก ใช้การ์ดจอน้อย (เหมาะถ้าเปิดเกมไปด้วย)",
                        variable=self.quality, value="fast").pack(anchor="w")

        ttk.Label(f, text="จอดูหนัง", style="Status.TLabel").pack(anchor="w", pady=(14, 2))
        self.fullscreen = tk.BooleanVar(value=s.get("fullscreen", True))
        ttk.Checkbutton(f, text="เปิดแบบเต็มจอทันที (กด Esc หรือดับเบิลคลิกเพื่อย่อ)",
                        variable=self.fullscreen).pack(anchor="w")

        ttk.Label(f, text="หน้าตาโปรแกรม", style="Status.TLabel").pack(anchor="w", pady=(14, 2))
        self.theme = tk.StringVar(value=s.get("theme", "dark"))
        row2 = ttk.Frame(f)
        row2.pack(anchor="w")
        for val, label in (("dark", "มืด"), ("light", "สว่าง")):
            ttk.Radiobutton(row2, text=label, variable=self.theme, value=val, command=self._apply_theme).pack(
                side="left", padx=(0, 14))

        ttk.Label(f, text="แบบหน้าจอ", style="Status.TLabel").pack(anchor="w", pady=(14, 2))
        self.layout = tk.StringVar(value=s.get("layout", "emu"))
        ttk.Radiobutton(f, text="จอรวม: ดูหนังทางซ้าย + แถบตั้งค่าทางขวา ในหน้าต่างเดียว (แนะนำ)",
                        variable=self.layout, value="emu").pack(anchor="w")
        ttk.Radiobutton(f, text="จอดูหนังแยก (เปิดเป็นหน้าต่างของมันเอง)",
                        variable=self.layout, value="separate").pack(anchor="w")

        ttk.Separator(f).pack(fill="x", pady=14)
        row3 = ttk.Frame(f)
        row3.pack(anchor="w")
        ttk.Button(row3, text="ติดตั้ง Chrome Extension", command=self.install_extension).pack(side="left")
        ttk.Label(row3, text="  ใช้พากย์จาก Chrome ปกติของคุณ แผงตั้งค่าอยู่ข้างหน้าเว็บ",
                  style="Hint.TLabel").pack(side="left")
        ttk.Button(f, text="Chrome ไม่มีเสียง? กดแก้", command=self.fix_audio).pack(anchor="w", pady=(10, 0))
        ttk.Label(f, text="ใช้เมื่อปิดโปรแกรมผิดปกติแล้วเสียงของ Chrome หายไป", style="Hint.TLabel").pack(anchor="w")

    def _build_check(self):
        f = self.tab_check
        ttk.Label(f, text="ความพร้อมของเครื่อง", style="Status.TLabel").pack(anchor="w")
        self.check_rows = {}
        for key, label in (("gpu", "การ์ดจอ NVIDIA"), ("vdev", "อุปกรณ์เสียงเสมือน"), ("net", "อินเทอร์เน็ต"),
                           ("models", "โมเดล AI"), ("chrome", "Google Chrome")):
            r = ttk.Frame(f)
            r.pack(fill="x", pady=4)
            icon = ttk.Label(r, text="…", width=3, font=(FONT, 12))
            icon.pack(side="left")
            ttk.Label(r, text=label, width=20).pack(side="left")
            msg = ttk.Label(r, text="กำลังตรวจ...", style="Hint.TLabel")
            msg.pack(side="left", fill="x", expand=True)
            btn = ttk.Button(r, text="แก้")
            self.check_rows[key] = (icon, msg, btn)
        ttk.Button(f, text="ตรวจอีกครั้ง", command=self.run_checks).pack(anchor="w", pady=(12, 0))
        self.dl_text = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.dl_text, style="Hint.TLabel", wraplength=740).pack(anchor="w", pady=(8, 0))

    def _build_log(self):
        self.log = tk.Text(self.tab_log, height=10, wrap="word", font=(FONT, 9), state="disabled",
                           bg="#1c1c1c", fg="#d0d0d0", insertbackground="#d0d0d0", relief="flat")
        sb = ttk.Scrollbar(self.tab_log, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log.pack(fill="both", expand=True)

    def _apply_theme(self):
        try:
            import sv_ttk

            sv_ttk.set_theme(self.theme.get())
        except Exception:
            pass

    def _voices(self, initial=None):
        out = self._preset()[2]
        choices = list(VOICE_CHOICES[out])
        if out == "th":  # natural voices (F5-TTS voice clone), one per clip in voices/
            from dubthai.tts import f5_voices

            choices = [f"f5:{n} (เสียงคนจริง ธรรมชาติ)" for n in f5_voices()] + choices
        self.voice_box["values"] = choices
        cur = initial if initial is not None else self.voice.get().split(" ")[0]
        match = [c for c in choices if cur and c.startswith(cur)]
        self.voice.set(match[0] if match else choices[0])

    def _preset(self):
        key = self.preset.get()
        return next((p[3] for p in PRESETS if p[0] == key), PRESETS[0][3])

    def _write(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text)
        if int(self.log.index("end-1c").split(".")[0]) > 800:
            self.log.delete("1.0", "300.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    # ======================================================================== system check
    def _set_check(self, key, ok, text, fix=None, fix_label="แก้"):
        icon, msg, btn = self.check_rows[key]
        icon.configure(text="✔" if ok else ("⚠" if ok is None else "✖"),
                       foreground="#3ccf6e" if ok else ("#e0b000" if ok is None else "#ff5c5c"))
        msg.configure(text=text)
        if fix and not ok:
            btn.configure(text=fix_label, command=fix)
            btn.pack(side="right")
        else:
            btn.pack_forget()

    def run_checks(self):
        for key in self.check_rows:
            self._set_check(key, None, "กำลังตรวจ...")
        threading.Thread(target=self._checks_worker, daemon=True).start()

    def _checks_worker(self):
        res = {}
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                                 capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW).stdout.strip()
            res["gpu"] = (True, out.splitlines()[0]) if out else (False, "ไม่พบการ์ดจอ NVIDIA - ระบบจะช้ามาก")
        except Exception:
            res["gpu"] = (False, "ไม่พบการ์ดจอ NVIDIA - ระบบจะช้ามาก")
        code = "from dubthai.audio_route import find_virtual_device as f; print(f() or '')"
        try:
            name = subprocess.run([PY, "-c", code], cwd=HERE, capture_output=True, text=True, timeout=30,
                                  creationflags=NO_WINDOW).stdout.strip()
        except Exception:
            name = ""
        res["vdev"] = (True, name) if name else (False, "ไม่พบ - ติดตั้ง VB-Cable (ฟรี) หรือ Steam")
        try:
            socket.create_connection(("speech.platform.bing.com", 443), timeout=5).close()
            res["net"] = (True, "เชื่อมต่อบริการเสียง AI ได้")
        except Exception:
            res["net"] = (False, "เชื่อมต่อบริการเสียง AI ไม่ได้ - ตรวจอินเทอร์เน็ต")
        try:
            out = subprocess.run([PY, "-m", "dubthai.prefetch", "--check"], cwd=HERE, capture_output=True, text=True,
                                 timeout=120, creationflags=NO_WINDOW, encoding="utf-8", errors="replace").stdout
            missing = [ln.split(" ", 4)[-1] for ln in out.splitlines() if " missing " in ln]
            res["models"] = (True, "ครบทุกตัว") if "[models] ready" in out else \
                (False, "ยังไม่ได้ดาวน์โหลด: " + ", ".join(missing))
        except Exception:
            res["models"] = (False, "ตรวจไม่ได้")
        chrome = [p for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                              r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe") if os.path.exists(p)]
        res["chrome"] = (True, "พบแล้ว") if chrome else (False, "ไม่พบ Google Chrome")
        self.q.put(("checks", res))

    def _show_checks(self, res):
        fixes = {"vdev": (lambda: webbrowser.open("https://vb-audio.com/Cable/"), "ไปหน้าดาวน์โหลด"),
                 "models": (self.download_models, "ดาวน์โหลดเลย"),
                 "chrome": (lambda: webbrowser.open("https://www.google.com/chrome/"), "ไปหน้าดาวน์โหลด"),
                 "net": (self.run_checks, "ลองใหม่")}
        for key, (ok, text) in res.items():
            fix, label = fixes.get(key, (None, ""))
            self._set_check(key, ok, text, fix, label)
        bad = [k for k, (ok, _) in res.items() if not ok and k != "gpu"]
        if bad and not self.proc:
            self.status.set("⚠ เครื่องยังไม่พร้อม - ดูแท็บ 'ตรวจระบบ'")
            self.nb.select(self.tab_check)
        self.checks_ok = not bad

    def download_models(self):
        if getattr(self, "dl_proc", None) and self.dl_proc.poll() is None:
            return
        if not messagebox.askyesno("ดาวน์โหลดโมเดล AI",
                                   "ต้องดาวน์โหลดโมเดล AI ครั้งแรก รวมประมาณ 12 GB\n"
                                   "อาจใช้เวลา 10-60 นาที ขึ้นกับความเร็วเน็ต\n\nเริ่มดาวน์โหลดเลยไหม?"):
            return
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        self.dl_proc = subprocess.Popen([PY, "-m", "dubthai.prefetch"], cwd=HERE, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, env=env, creationflags=NO_WINDOW)
        self.dl_text.set("กำลังเริ่มดาวน์โหลด...")

        def reader():
            for raw in iter(self.dl_proc.stdout.readline, b""):
                self.q.put(("dl", raw.decode("utf-8", "replace").strip()))
            self.q.put(("dl_done", None))

        threading.Thread(target=reader, daemon=True).start()

    # ======================================================================== settings
    def _buffer_value(self):
        try:
            return max(0, min(900, int(self.buffer.get())))
        except Exception:
            return 120

    def _collect(self):
        return {
            "url": self.url.get().strip(), "preset": self.preset.get(), "quality": self.quality.get(),
            "voice": self.voice.get().split(" ")[0], "strength": self.strength.get(), "shift": self.shift.get(),
            "dynamics": self.dynamics.get(), "smooth": self.smooth.get(), "timbre": self.timbre.get(), "remove_voice": self.remove_voice.get(),
            "duck": self.duck.get(), "buffer": self._buffer_value(), "fullscreen": self.fullscreen.get(),
            "theme": self.theme.get(), "layout": self.layout.get(),
        }

    def _save(self):
        try:
            with open(SETTINGS, "w", encoding="utf-8") as f:
                json.dump(self._collect(), f, ensure_ascii=False, indent=1)
        except Exception:
            pass

    # ======================================================================== run / stop
    def start(self, mode="app"):
        """mode 'app': this program opens its own Chrome. mode 'extension': dub the tab chosen in the user's
        own Chrome through the DubThai extension (player docks over the page, side panel stays beside it)."""
        if self.proc:
            return
        self.mode = mode
        if not os.path.exists(PY):
            messagebox.showerror("DubThai", "ยังติดตั้งไม่ครบ - ดับเบิลคลิก setup.bat")
            return
        if getattr(self, "checks_ok", True) is False and not messagebox.askyesno(
                "เครื่องยังไม่พร้อม", "บางอย่างในแท็บ 'ตรวจระบบ' ยังไม่ผ่าน ต้องการเริ่มต่อไหม?"):
            return
        c = self._collect()
        if mode == "app" and not c["url"]:
            messagebox.showinfo("DubThai", "วางลิงก์หนัง หรือกดปุ่ม Netflix / YouTube ก่อน")
            return
        self._save()
        source, in_lang, out_lang = self._preset()
        where = ["--extension-mode"] if mode == "extension" else ["--launch", c["url"], "--browser", "chrome"]
        args = [PY, "-u", os.path.join(HERE, "run.py"), "--control-stdin", *where,
                "--source", source, "--in-lang", in_lang, "--out-lang", out_lang,
                "--tune-strength", str(c["strength"]), "--tune-shift", str(c["shift"]),
                "--tune-dynamics", str(c["dynamics"]), "--tune-smooth", str(c["smooth"]),
                "--duck", str(c["duck"] / 100)]
        if c["voice"]:
            args += ["--voice", c["voice"]]
        if c["buffer"] > 0:
            args += ["--buffer", str(c["buffer"])]
        if c["quality"] == "fast":
            args.append("--fast")
        if c["timbre"]:
            args += ["--voice-match", "timbre"]
        if c.get("remove_voice"):
            args.append("--remove-voice")
        if mode == "app" and c["layout"] == "emu":
            self.enter_viewer()  # all-in-one: the player is placed inside this window's movie area
            args += ["--embed", str(self.screen.winfo_id())]
        elif mode == "app" and c["fullscreen"]:
            args.append("--fullscreen")
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        self.clean_exit, self.started_seen, self.shown_errors = False, False, set()
        self.proc = subprocess.Popen(args, cwd=HERE, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, env=env, creationflags=NO_WINDOW)
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()
        for b in (self.stop_btn, self.pause_btn, self.browser_btn, self.new_btn):
            b.configure(state="normal")
        self.start_btn.configure(state="disabled")
        self.progress.configure(value=5)
        self.status.set("กำลังเตรียมระบบ... (ครั้งแรกของการเปิดเครื่องอาจใช้ 30-60 วินาที)" if mode == "app" else
                        "กำลังเตรียมระบบ... แล้วกดเล่นวิดีโอในแท็บที่เลือกไว้")
        self._write("\n=== เริ่ม ===\n")

    def _reader(self, proc):
        for raw in iter(proc.stdout.readline, b""):
            self.q.put(("line", raw.decode("utf-8", errors="replace")))
        proc.wait()
        self.q.put(("end", None))

    def _send(self, cmd):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.stdin.write((cmd + "\n").encode())
                self.proc.stdin.flush()
            except Exception:
                pass

    def stop(self):
        if not self.proc:
            return
        self.status.set("กำลังหยุด... (คืนค่าเสียงและปิด Chrome)")
        self._send("quit")
        proc = self.proc
        self.root.after(15000, lambda: proc.poll() is None and proc.kill())

    def fix_audio(self):
        code = ("from dubthai.audio_route import main_pids, restore_pid\n"
                "pids = main_pids('chrome.exe')\n[restore_pid(p) for p in pids]\nprint('reset', len(pids))")
        r = subprocess.run([PY, "-c", code], cwd=HERE, capture_output=True, text=True, creationflags=NO_WINDOW)
        self._write(r.stdout + r.stderr[-300:])
        messagebox.showinfo("DubThai", "คืนค่าเสียงของ Chrome เป็นปกติแล้ว\n\nถ้ายังไม่มีเสียง: Settings > System > Sound > "
                                     "Volume mixer > Chrome > Output = Default")

    # ======================================================================== events
    def _poll(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "line":
                    self._handle(payload)
                elif kind == "end":
                    self._finished()
                elif kind == "checks":
                    self._show_checks(payload)
                elif kind == "dl":
                    if payload.startswith(("[download]", "[error]", "[models]")):
                        self.dl_text.set(payload.split("] ", 1)[-1])
                        self.status.set("ดาวน์โหลดโมเดล: " + payload.split("] ", 1)[-1])
                elif kind == "dl_done":
                    self.dl_text.set("ดาวน์โหลดเสร็จแล้ว")
                    self.run_checks()
                elif kind == "call":  # requests from the Chrome extension, run on the UI thread
                    payload()
        except queue.Empty:
            pass
        self.progress2.configure(value=self.progress["value"])
        self.snapshot = {"running": self.proc is not None, "mode": self.mode, "status": self.status.get(),
                         "progress": float(self.progress["value"]), "engine": self.engine_kv,
                         "f5_voices": self.f5_list}
        self.root.after(150, self._poll)

    def _handle(self, line):
        line = line.rstrip("\r\n") + "\n"
        if line.startswith("[status]"):
            self._status_line(line)
            return
        if line.startswith("[ui] newtitle"):
            self.status.set("🎬 เลือกเรื่องใหม่ในหน้าต่าง Chrome แล้วกดเล่น")
            return
        if line.startswith("[ui] fullscreen"):  # double-click / Esc inside the embedded movie screen
            self.set_fullscreen(line.strip().endswith("1"))
            return
        for key, val in STEPS.items():
            if key in line:
                self.progress.configure(value=val)
                self.status.set(line.split("]", 1)[-1].replace(key, "").strip(" .\r\n") or self.status.get())
        if line.startswith("[ready]"):
            self.status.set(self._ready_text())
        if line.startswith("[error]"):
            code = line.split()[1] if len(line.split()) > 1 else "crash"
            title, msg = ERRORS.get(code, ("เกิดข้อผิดพลาด", line[8:].strip()))
            self.status.set("✖ " + title)
            if code not in self.shown_errors:
                self.shown_errors.add(code)
                self.root.after(10, lambda: messagebox.showwarning("DubThai - " + title, msg))
        if "[done]" in line:
            self.clean_exit = True
        if re.search(r"Loading weights|it/s\]|UserWarning|warnings\.warn|return_complex|WeightNorm|^\s*$", line):
            return
        self._write(line)

    def _ready_text(self):
        if self.mode == "extension":
            return "พร้อมแล้ว ✔  กดเล่นวิดีโอในแท็บที่เลือกไว้ (เปิดซับด้วย)"
        return "พร้อมแล้ว ✔  เลือกเรื่องในหน้าต่าง Chrome  •  เปิดซับ  •  กดเล่น"

    def _status_line(self, line):
        kv = dict(re.findall(r"(\w+)=(\S+)", line))
        self.engine_kv = kv
        if kv.get("started") == "1" and not self.started_seen:
            self.started_seen = True
            if self.viewer_on:
                self.screen_msg.place_forget()
            elif self.mode == "app":
                self.root.iconify()  # separate movie screen takes over; this window waits in the taskbar
        paused_txt = "▶  เล่นต่อ" if kv.get("paused") == "1" else "⏸  หยุดชั่วคราว"
        self.pause_btn.configure(text=paused_txt)
        self.pause_btn2.configure(text=paused_txt)
        left = float(kv.get("buffer_left", "0") or 0)
        if kv.get("drm_black") == "1":
            self.status.set("⚠ ภาพเป็นสีดำ (เว็บป้องกันการจับภาพ) - เสียงพากย์ยังทำงาน")
        elif kv.get("paused") == "1":
            self.status.set("⏸ หยุดชั่วคราวอยู่ (เว็บหยุดด้วย) - กด 'เล่นต่อ' หรือ Space ในจอดูหนัง")
        elif kv.get("started") == "1" and left > 0:
            m, s = divmod(int(left), 60)
            self.status.set(f"⏳ กำลังเตรียมเสียงพากย์... หนังจะเริ่มในอีก {f'{m} นาที ' if m else ''}{s} วินาที"
                            f"  •  พร้อมแล้ว {kv.get('ready')} ประโยค")
            total = max(1.0, float(kv.get("delay", "1")))
            self.progress.configure(value=100 * (1 - left / total))
        elif kv.get("video") == "1" and kv.get("started") == "1":
            self.progress.configure(value=100)
            self.status.set(f"● กำลังพากย์  •  พากย์ไปแล้ว {kv.get('played')} ประโยค")
        elif self.progress["value"] >= 100:
            self.status.set(self._ready_text())

    def _finished(self):
        code = self.proc.returncode if self.proc else None
        self.proc = None
        self.start_btn.configure(state="normal")
        for b in (self.stop_btn, self.pause_btn, self.browser_btn, self.new_btn):
            b.configure(state="disabled")
        self.pause_btn.configure(text="⏸  หยุดชั่วคราว")
        self.progress.configure(value=0)
        self.leave_viewer()
        self.screen_msg.place(relx=0.5, rely=0.5, anchor="center")
        self.engine_kv = {}
        self.root.deiconify()
        if not self.clean_exit:
            self._write(f"\n[หยุดผิดปกติ (code {code}) - คืนค่าเสียง Chrome ให้แล้ว]\n")
            code2 = "from dubthai.audio_route import main_pids, restore_pid\n[restore_pid(p) for p in main_pids('chrome.exe')]"
            subprocess.run([PY, "-c", code2], cwd=HERE, capture_output=True, creationflags=NO_WINDOW)
            if "crash" not in self.shown_errors:
                messagebox.showwarning("DubThai", "โปรแกรมพากย์หยุดทำงานกะทันหัน\nคืนค่าเสียงของ Chrome ให้แล้ว\n"
                                                "ดูรายละเอียดในแท็บ 'บันทึก' แล้วลองเริ่มใหม่")
        if not self.status.get().startswith("✖"):
            self.status.set("หยุดแล้ว - กดเริ่มดูเพื่อดูต่อ")

    def on_close(self):
        self._save()
        if self.proc and self.proc.poll() is None:
            if not messagebox.askyesno("DubThai", "กำลังพากย์อยู่ ต้องการหยุดและปิดโปรแกรม?"):
                return
            self._send("quit")
            t0 = time.time()
            while self.proc.poll() is None and time.time() - t0 < 15:
                self.root.update()
                time.sleep(0.1)
            if self.proc.poll() is None:
                self.proc.kill()
        self.root.destroy()


def main():
    try:
        from ctypes import windll

        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    lock = True if os.environ.get("DUBTHAI_MUTEX_HELD") else single_instance()  # held by app.pyw already
    if lock is None:
        r = tk.Tk()
        r.withdraw()
        messagebox.showinfo("DubThai", "โปรแกรมเปิดอยู่แล้ว - ดูที่แถบ taskbar")
        return
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
