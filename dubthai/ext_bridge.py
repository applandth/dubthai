"""Bridge for the DubThai Chrome extension (dub the tab you're watching in your own Chrome).

The extension's content script looks at the page ~7x per second (video position, playing, caption text) and
POSTs it here (http://127.0.0.1:9441/probe, local only). We answer with queued commands (pause / play / ...)
for the page. Everything else (capture, translation, dubbing, player) is the same as in the app mode."""
import json
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .browser_watch import BrowserWatcher

PORT = 9441


class ExtBridge(BrowserWatcher):
    def __init__(self, view, on_caption=None, port=PORT, log=print):
        threading.Thread.__init__(self, daemon=True)
        self.cdp, self.view, self.on_caption, self.log = None, view, on_caption, log
        self.on_first_play = None
        self.stop_evt = threading.Event()
        self.connected = False
        self.port = port
        self.commands = deque()
        self.title = None  # page title -> finds the Chrome window to capture
        self.last_probe = 0.0
        self.status = lambda: {}  # set by run.py: engine status for the side panel

    # the extension executes these in the page
    def control(self, action):
        self.commands.append(action)

    def youtube_caption_fix(self):
        self.commands.append("ytfix")

    def web_subs(self, show):
        self.commands.append("subs1" if show else "subs0")

    def run(self):
        bridge = self

        class Handler(BaseHTTPRequestHandler):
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
                self.send_header("Access-Control-Allow-Private-Network", "true")
                self.end_headers()

            def do_GET(self):
                self._send(bridge.status() if self.path.startswith("/status") else {"ok": True})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                try:
                    data = json.loads(self.rfile.read(n) or b"{}")
                except ValueError:
                    data = {}
                if self.path.startswith("/probe"):
                    bridge.on_probe(data)
                    cmds = []
                    while bridge.commands:
                        cmds.append(bridge.commands.popleft())
                    self._send({"commands": cmds})
                else:
                    self._send({"ok": False}, 404)

        try:
            self.server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        except OSError as e:
            self.log(f"[error] bridge เปิดช่องสื่อสารกับ extension ไม่ได้ (port {self.port}): {e}")
            return
        self.log(f"[browser] รอข้อมูลจาก Chrome extension ที่ 127.0.0.1:{self.port}")
        self.server.serve_forever(poll_interval=0.2)

    def on_probe(self, info):
        if not self.connected:
            self.log("[browser] extension เชื่อมต่อแล้ว - จะอ่านเฉพาะส่วนวิดีโอ")
            self.connected = True
        self.last_probe = time.monotonic()
        self._last = info
        if info.get("title"):
            self.title = info["title"]
        try:
            self.apply(info)
        except Exception as e:
            self.log(f"[warn] probe: {e!r}")

    def dock(self):
        """Where the player goes: exactly over the <video> on the page (same position, size and aspect), so the
        dubbed picture replaces the original one in place and the rest of the page stays visible.
        Returns (x, y, w, h) in screen pixels, "hide" (tab hidden / no video) or None (no information)."""
        info = getattr(self, "_last", None)
        if not info or time.monotonic() - self.last_probe > 3:
            return None
        if info.get("vis") == "hidden":
            return "hide"
        import ctypes

        from .sources import dpi_scale

        if info.get("fs"):  # full screen on the page -> the video fills the screen
            u = ctypes.windll.user32
            return (0, 0, int(u.GetSystemMetrics(0)), int(u.GetSystemMetrics(1)))
        ow, oh, iw, ih, v = (info.get(k) for k in ("ow", "oh", "iw", "ih", "v"))
        if not (ow and oh and iw and ih) or not v:
            return "hide"
        bx = max(0.0, (ow - iw - float(info.get("panel_w") or 0)) / 2)  # window border (side panel excluded)
        top = max(0.0, oh - ih - bx)  # tab strip + address bar
        x0, y0 = max(0.0, v[0]), max(0.0, v[1])  # visible part of the video only (page may be scrolled)
        x1, y1 = min(float(iw), v[0] + v[2]), min(float(ih), v[1] + v[3])
        if x1 - x0 < 80 or y1 - y0 < 45:
            return "hide"
        s = dpi_scale()  # page sizes are CSS px (DIPs); window APIs here use real pixels
        ox, oy = info.get("sx", 0) + bx, info.get("sy", 0) + top
        return (round((ox + x0) * s), round((oy + y0) * s), round((x1 - x0) * s), round((y1 - y0) * s))

    def stop(self):
        self.stop_evt.set()
        try:
            self.server.shutdown()
        except Exception:
            pass
