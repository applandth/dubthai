"""Delayed video window with Thai subtitle overlay and keyboard controls."""
import os
import time
import unicodedata

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import diag

FONT_CANDIDATES = [r"C:\Windows\Fonts\LeelawUI.ttf", r"C:\Windows\Fonts\leelawad.ttf",
                   r"C:\Windows\Fonts\tahoma.ttf", "/usr/share/fonts/truetype/tlwg/Garuda.ttf"]
THAI_MARKS = set(range(0x0E31, 0x0E32)) | set(range(0x0E34, 0x0E3B)) | set(range(0x0E47, 0x0E4F))


class ThaiSubtitle:
    def __init__(self):
        self.path = next((p for p in FONT_CANDIDATES if os.path.exists(p)), None)
        self.cache = {}

    def _wrap(self, text, font, maxw):
        lines, line = [], ""
        for ch in text:
            if font.getlength(line + ch) > maxw and line and ord(ch) not in THAI_MARKS and not unicodedata.combining(ch):
                sp = line.rfind(" ")
                if sp > len(line) // 2:
                    lines.append(line[:sp])
                    line = line[sp + 1:]
                else:
                    lines.append(line)
                    line = ""
            line += ch
        if line:
            lines.append(line)
        return lines[-3:]

    def render(self, text, frame_w):
        key = (text, frame_w)
        if key in self.cache:
            return self.cache[key]
        size = max(20, frame_w // 34)
        font = ImageFont.truetype(self.path, size) if self.path else ImageFont.load_default()
        lines = self._wrap(text, font, frame_w * 0.9)
        lh = int(size * 1.5)
        w = int(max(font.getlength(l) for l in lines)) + 20
        img = Image.new("RGBA", (w, lh * len(lines) + 10), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        for n, l in enumerate(lines):
            x = (w - font.getlength(l)) / 2
            d.text((x, 5 + n * lh), l, font=font, fill=(255, 235, 60, 255), stroke_width=3, stroke_fill=(0, 0, 0, 255))
        arr = np.array(img)[:, :, [2, 1, 0, 3]]  # RGBA -> BGRA
        if len(self.cache) > 50:
            self.cache.clear()
        self.cache[key] = arr
        return arr

    def draw(self, frame, text, top=0):
        sub = self.render(text, frame.shape[1])
        h, w = sub.shape[:2]
        fh, fw = frame.shape[:2]
        y, x = max(top, int(fh * 0.06)), max(0, (fw - w) // 2)  # top of frame, so original subs stay visible
        h, w = min(h, fh - y), min(w, fw - x)
        a = sub[:h, :w, 3:4].astype(np.float32) / 255.0
        roi = frame[y:y + h, x:x + w].astype(np.float32)
        frame[y:y + h, x:x + w] = (roi * (1 - a) + sub[:h, :w, :3] * a).astype(np.uint8)
        return frame


# Thai Kedmanee keyboard: the same physical keys give Thai letters, so map them back to the shortcut keys
THAI_KEYS = {"ๆ": "q", "ะ": "t", "บ": "[", "ล": "]", "ฟ": "a", "ห": "s", "ด": "f", "้": "h", "ป": "x", "แ": "c",
             "อ": "v", "ิ": "b", "ม": ",", "ใ": ".", "ข": "-", "ช": "=",
             "ื": "n"}


def key_char(kx):
    """waitKeyEx code -> shortcut character, whichever keyboard language is active."""
    if kx == -1:
        return ""
    if 0 < kx < 0x110000:
        ch = chr(kx)
        if ch in THAI_KEYS:
            return THAI_KEYS[ch]
        if kx < 256:
            return ch.lower()
    return ""


def pad_to_aspect(img, w, h):
    """Black bars so `img` has the aspect of a w x h box (the window stretches it to the box afterwards)."""
    if w <= 0 or h <= 0:
        return img
    ih, iw = img.shape[:2]
    want = w / h
    if abs(iw / ih - want) / want < 0.01:
        return img
    if iw / ih > want:  # wider than the box -> bars top and bottom
        nh = int(round(iw / want))
        top = (nh - ih) // 2
        return cv2.copyMakeBorder(img, top, nh - ih - top, 0, 0, cv2.BORDER_CONSTANT, value=0)
    nw = int(round(ih * want))
    left = (nw - iw) // 2
    return cv2.copyMakeBorder(img, 0, 0, left, nw - iw - left, cv2.BORDER_CONSTANT, value=0)


class Player:
    def __init__(self, vbuf, delay, mixer, pipeline, view=None, title="DubThai - dub player", show_subs=True,
                 browser=None, matcher=None, browser_win=None, buffer_mode=False, fullscreen=False,
                 dock=None, embed_parent=0, dock_owner=None, on_new_title=None, embed_rect=None):
        self.embed_rect = embed_rect  # app window tells where the movie area is (x, y, w, h) inside it
        self.on_new_title = on_new_title
        self.dock, self.embed_parent, self.dock_owner = dock, embed_parent, dock_owner  # see _place()
        self.vbuf, self.delay, self.mixer, self.pipeline, self.title = vbuf, delay, mixer, pipeline, title
        self.view, self.browser, self.matcher = view, browser, matcher
        self.browser_win, self.buffer_mode = browser_win, buffer_mode
        # show_hud = technical overlay (H); the friendly Thai control bar appears on mouse move / key press
        self.show_subs, self.show_hud, self.full = show_subs, False, False
        self.start_full = fullscreen
        self.subs = ThaiSubtitle()
        self._bar_until = time.monotonic() + 5  # show the control bar for a few seconds at the start
        self._bar_cache = {}
        self._toast, self._toast_until = "", 0.0
        self._want_full_toggle = False

    # ---------- friendly Thai control bar (auto-hides like a normal video player) ----------
    def poke(self, seconds=3.0):
        self._bar_until = time.monotonic() + seconds

    def toast(self, text, seconds=2.0):
        """Short message in the middle of the bar, e.g. 'โทนเสียง +1.0'."""
        self._toast, self._toast_until = text, time.monotonic() + seconds
        self.poke(seconds + 1)

    def _bar_image(self, lines, width):
        key = (tuple(lines), width)
        if key in self._bar_cache:
            return self._bar_cache[key]
        size = max(14, width // 70)
        font = ImageFont.truetype(self.subs.path, size) if self.subs.path else ImageFont.load_default()
        big = ImageFont.truetype(self.subs.path, int(size * 1.25)) if self.subs.path else font
        h = int(size * 1.9 * len(lines) + size)
        img = Image.new("RGBA", (width, h), (0, 0, 0, 170))
        d = ImageDraw.Draw(img)
        y = size // 2
        for i, line in enumerate(lines):
            f = big if i == 0 else font
            d.text((size, y), line, font=f, fill=(255, 255, 255, 255) if i == 0 else (205, 205, 215, 255))
            y += int(size * 1.9)
        arr = np.array(img)[:, :, [2, 1, 0, 3]]
        if len(self._bar_cache) > 30:
            self._bar_cache.clear()
        self._bar_cache[key] = arr
        return arr

    def _draw_bar(self, disp):
        now = time.monotonic()
        if now > self._bar_until and not self.delay.paused:
            return
        d, m = self.delay, self.matcher
        # (no ▶/⏸ symbols here: the Thai font has no glyph for them)
        first = ("หยุดชั่วคราว" if d.paused else "กำลังเล่น") + f"   •   ดีเลย์ภาพ {d.current:.0f} วิ"
        if m is not None:
            hz = getattr(self, "_live_hz", 0)
            first += f"   •   จูนเสียง {m.strength * 100:.0f}%  โทน {m.shift_st:+.1f}"
            first += f"   •   เสียงในหนังตอนนี้ {hz:.0f} Hz" if hz else ""
        if now < self._toast_until:
            first = self._toast
        keys = "Space หยุด/เล่น   •   ดับเบิลคลิก/F เต็มจอ   •   [ ] โทนเสียง   •   , . ความเข้มจูน   •   S ซับไทย"
        keys2 = ("N เปลี่ยนเรื่อง   •   " if self.on_new_title is not None else "") + \
                ("B แสดง/ซ่อนเบราว์เซอร์   •   " if self.browser_win is not None else "") + \
                ("V ก๊อปเนื้อเสียง   •   " if m is not None and m.model is not None else "") + "H ข้อมูลเทคนิค   •   Q ปิด"
        bar = self._bar_image([first, keys, keys2], disp.shape[1])
        h = min(bar.shape[0], disp.shape[0])
        a = bar[-h:, :, 3:4].astype(np.float32) / 255.0
        roi = disp[-h:].astype(np.float32)
        disp[-h:] = (roi * (1 - a) + bar[-h:, :, :3] * a).astype(np.uint8)

    # ---------- placing the player: docked over the Chrome page (extension) / inside the app (all-in-one) ----------
    def _hwnd(self):
        import ctypes

        if not getattr(self, "_my_hwnd", None):
            self._my_hwnd = ctypes.windll.user32.FindWindowW(None, self.title)
        return self._my_hwnd

    def _strip_frame(self, child=False):
        import ctypes

        u = ctypes.windll.user32
        hwnd = self._hwnd()
        style = u.GetWindowLongW(hwnd, -16)  # GWL_STYLE
        style &= ~(0x00C00000 | 0x00040000)  # no caption, no sizing border
        if child:
            style = (style & ~0x80000000) | 0x40000000  # WS_POPUP off, WS_CHILD on
        u.SetWindowLongW(hwnd, -16, style)

    def _place(self, state):
        """Every ~0.2 s: keep the player exactly where it belongs."""
        import ctypes
        from ctypes import wintypes

        u = ctypes.windll.user32
        hwnd = self._hwnd()
        if not hwnd:
            return
        if self.embed_parent:
            if not state.get("embedded"):
                self._strip_frame(child=True)
                u.SetParent(hwnd, self.embed_parent)
                state["embedded"] = True
            box = self.embed_rect() if self.embed_rect else None
            if box is None:
                r = wintypes.RECT()
                u.GetClientRect(self.embed_parent, ctypes.byref(r))
                box = (0, 0, r.right, r.bottom)
            x, y, w, h = box
            if w < 2 or h < 2:  # the app shows another page: hide the movie
                if state.get("shown", True):
                    u.ShowWindow(hwnd, 0)
                    state["shown"] = False
                return
            if not state.get("shown", True):
                u.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
                state["shown"] = True
            if box != state.get("box"):
                state["box"], state["size"] = box, (w, h)
                u.SetWindowPos(hwnd, 0, x, y, w, h, 0x0010)  # HWND_TOP (above the web view), NOACTIVATE
        elif self.dock is not None and not self.full:
            rect = self.dock()
            owner = self.dock_owner() if self.dock_owner else None
            if owner and u.IsIconic(owner):
                rect = "hide"  # Chrome minimised -> the overlay goes with it
            if getattr(self.view, "play_start", None) is None:
                rect = "hide"  # choosing another movie: get out of the way
            if rect == "hide":
                if state.get("shown", True):
                    u.ShowWindow(hwnd, 0)  # SW_HIDE
                    state["shown"] = False
                return
            if not rect:
                return
            if not state.get("stripped"):
                self._strip_frame()
                state["stripped"] = True
            if owner and state.get("owner") != owner:
                # owned by the Chrome window: always just above Chrome, but never above other programs
                u.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # NOTOPMOST, NOSIZE|NOMOVE
                u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
                u.SetWindowLongPtrW(hwnd, -8, owner)  # GWLP_HWNDPARENT = owner window
                state["owner"] = owner
            if not state.get("shown", True):
                u.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
                state["shown"] = True
            if rect != state.get("rect"):
                state["rect"] = rect
                x, y, w, h = rect
                flags = 0x0010 | (0x0004 if owner else 0)  # NOACTIVATE (+ NOZORDER once owned)
                u.SetWindowPos(hwnd, 0 if owner else -1, int(x), int(y), int(w), int(h), flags)

    def _on_mouse(self, event, x, y, flags, param):
        if event == cv2.EVENT_MOUSEMOVE:
            self.poke()
        elif event == cv2.EVENT_LBUTTONDBLCLK:
            self._want_full_toggle = True
        elif event == cv2.EVENT_LBUTTONUP:
            self.poke()

    def _hud(self, img):
        d = self.delay
        lat = f"{d.last_latency:.2f}s" if d.last_latency is not None else "-"
        mx = f"{d.max_recent:.2f}s" if d.max_recent is not None else "-"
        lines = [f"Delay {d.current:.2f}s -> {d.target:.2f}s [{'AUTO' if d.auto else 'MANUAL'}]   latency {lat} (max {mx})",
                 "+/- delay  A auto  C crop video  X reset crop  S subs  H hud  F fullscreen  T on-top  Q quit"]
        if self.matcher is not None:
            m = self.matcher
            live = ""
            if getattr(m, "tracker", None) is not None:
                hz = self._live_hz  # computed by the decoder thread: the display loop never waits on a lock
                live = f"   film voice now: {hz:.0f} Hz" if hz else "   film voice now: -"
            lines.append(f"Voice tune {m.strength * 100:.0f}% (, .)   tone {m.shift_st:+.1f} semitone ([ ])"
                         f"   actor timbre {'ON' if m.timbre_on else 'OFF'} (V){live}")
        if self.view is not None and getattr(self.view, "drm_black", False):
            lines.append("BLACK VIDEO = hardware DRM. Use dub_browser.bat (no --gpu, not Edge). Dubbing still works.")
        if self.browser is not None:
            lines.append("SPACE pause/play   B show/hide browser" + ("" if self.buffer_mode else "   <- -> seek 10s"))
        s = max(0.3, min(0.6, img.shape[1] / 1600))
        for n, t in enumerate(lines):
            y = int((26 + n * 24) * s / 0.6)
            cv2.putText(img, t, (10, y), cv2.FONT_HERSHEY_SIMPLEX, s, (0, 0, 0), 4, cv2.LINE_AA)
            cv2.putText(img, t, (10, y), cv2.FONT_HERSHEY_SIMPLEX, s, (80, 255, 80), 1, cv2.LINE_AA)

    def _select_crop(self, img):
        """Drag a box around the video area (excluding browser toolbars), Enter to confirm, Esc to cancel."""
        win = "Select video area - drag, then ENTER"
        h, w = img.shape[:2]
        r = cv2.selectROI(win, img, showCrosshair=False, fromCenter=False)
        cv2.destroyWindow(win)
        if r[2] > 10 and r[3] > 10:
            self.view.crop = (r[0] / w, r[1] / h, r[2] / w, r[3] / h)
            print(f"[player] crop = {','.join(f'{v:.3f}' for v in self.view.crop)}  (ใส่ --crop ค่านี้ครั้งหน้าได้)")

    def _card(self, lines, progress=None, size=(1280, 720)):
        """Dark screen with centred Thai text (+ optional progress bar) - buffering / paused."""
        w, h = size
        img = Image.new("RGB", (w, h), (12, 12, 16))
        d = ImageDraw.Draw(img)
        fs = max(22, w // 34)
        font = ImageFont.truetype(self.subs.path, fs) if self.subs.path else ImageFont.load_default()
        small = ImageFont.truetype(self.subs.path, int(fs * 0.62)) if self.subs.path else font
        y = h // 2 - int(fs * 1.6) - (fs if progress is not None else 0)
        for i, line in enumerate(lines):
            f = font if i == 0 else small
            d.text((w / 2, y), line, font=f, fill=(255, 255, 255) if i == 0 else (180, 180, 190), anchor="mm")
            y += int((fs if i == 0 else fs * 0.62) * 1.6)
        if progress is not None:
            bw, bh = int(w * 0.6), max(10, h // 60)
            x0, y0 = (w - bw) // 2, y + fs // 2
            d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=bh // 2, fill=(50, 50, 60))
            d.rounded_rectangle([x0, y0, x0 + max(bh, int(bw * min(1.0, progress))), y0 + bh], radius=bh // 2,
                                fill=(80, 200, 120))
        return np.array(img)[:, :, ::-1].copy()

    def _toggle_pause(self):
        now = time.monotonic()
        if self.delay.paused:
            if self.browser is not None:
                self.browser.control("play")
            self.delay.resume(now)
            print("[player] เล่นต่อ", flush=True)
        else:
            self.delay.pause(now)
            if self.browser is not None:
                self.browser.control("pause")
            print("[player] หยุดชั่วคราว (หยุดเว็บด้วย)", flush=True)

    def _decoder(self, stop):
        """Decode the frames that are about to be shown in the background, so the display loop never
        waits on a full-resolution JPEG decode (smoother playback)."""
        last_ts = None
        next_hz = 0.0
        while not stop.is_set():
            now = time.monotonic()
            if self.matcher is not None and getattr(self.matcher, "tracker", None) is not None and now > next_hz:
                self._live_hz = self.matcher.tracker.at(now - self.delay.current - self.mixer.output_latency)
                next_hz = now + 0.1
            t = now - self.delay.current - self.mixer.output_latency + 0.06
            item = self.vbuf.peek(t)
            if item is not None and item[0] != last_ts:
                last_ts = item[0]
                img = cv2.imdecode(item[1], cv2.IMREAD_COLOR)
                with self._dec_lock:
                    self._decoded[item[0]] = img
                    while len(self._decoded) > 4:
                        self._decoded.pop(next(iter(self._decoded)))
            else:
                time.sleep(0.004)

    def _image_for(self, item):
        with self._dec_lock:
            img = self._decoded.pop(item[0], None)
        return img if img is not None else cv2.imdecode(item[1], cv2.IMREAD_COLOR)

    def run(self, should_exit, snapshot_dir=None):
        import threading

        self._decoded, self._dec_lock = {}, threading.Lock()
        self._live_hz = 0.0
        dec_stop = threading.Event()
        threading.Thread(target=self._decoder, args=(dec_stop,), daemon=True).start()
        try:
            self._run(should_exit, snapshot_dir)
        finally:
            dec_stop.set()

    def _run(self, should_exit, snapshot_dir=None):
        # browser mode: the buffer screen opens when the user presses play in the browser
        while self.browser is not None and getattr(self.view, "play_start", None) is None:
            if should_exit():
                return
            time.sleep(0.1)
        cv2.namedWindow(self.title, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(self.title, 1280, 720)
        cv2.setMouseCallback(self.title, self._on_mouse)
        place_state, next_place = {}, 0.0
        if self.start_full and not self.embed_parent and self.dock is None:
            self.full = True
            cv2.setWindowProperty(self.title, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
        last, img = None, None
        topmost, auto_top = None, True
        quit_armed = 0.0
        next_snap = time.monotonic() + 15
        prev_loop = time.monotonic()
        while True:
            now = time.monotonic()
            diag.loop((now - prev_loop) * 1000)
            prev_loop = now
            t = now - self.delay.current - self.mixer.output_latency
            start = getattr(self.view, "play_start", None)
            choosing = self.browser is not None and start is None  # 'change title': waiting for the next movie
            buffering = choosing or (start is not None and t < start)
            item = None if buffering else self.vbuf.get(t)
            if item is not None and item is not last:
                last, img = item, self._image_for(item)
                diag.shown(item[0])
            if choosing:
                disp = self._card(["เลือกเรื่องใหม่ในหน้าต่าง Chrome แล้วกดเล่น",
                                   "จอนี้จะเริ่มเตรียมเสียงพากย์ให้เองทันทีที่เรื่องใหม่เริ่มเล่น",
                                   "B ดูเบราว์เซอร์   •   Q Q ปิด"], progress=0.0)
            elif buffering:
                total = max(1.0, self.delay.current)
                left = start - t
                done = self.mixer.played + len(self.mixer.pending)
                mins, secs = divmod(int(left), 60)
                when = f"{mins} นาที {secs} วินาที" if mins else f"{secs} วินาที"
                disp = self._card([("หยุดบัฟเฟอร์ไว้ชั่วคราว" if self.delay.paused else "กำลังเตรียมเสียงพากย์...")
                                   + f"   {100 * (1 - left / total):.0f}%",
                                   f"หนังจะเริ่มในอีก {when}   •   เตรียมเสียงพากย์ไว้แล้ว {done} ประโยค",
                                   "ระหว่างนี้ไปหยิบขนมได้เลย  •  Space หยุด/เล่นต่อ   •   B ดูเบราว์เซอร์   •   Q Q ปิด"],
                                  progress=1 - left / total)
            elif img is not None:
                # crop recorded with the frame (the video's position at capture time), else the current one
                crop = last[2] if len(last) > 2 and last[2] is not None else None
                if crop == "cropped" or not self.view:  # already cut to the video when it was stored
                    disp = img.copy()
                else:
                    disp = self.view.apply(img, crop).copy()
                if self.show_subs and self.mixer.current_text:
                    hud_h = int(26 * 5 * max(0.3, min(0.6, disp.shape[1] / 1600)) / 0.6) + 8 if self.show_hud else 0
                    disp = self.subs.draw(disp, self.mixer.current_text, top=hud_h)
            else:
                disp = self._card(["กำลังรอภาพ..."])
            box = place_state.get("rect") or place_state.get("size")
            if box:  # docked / embedded: keep the picture's own aspect inside the box (never stretch)
                disp = pad_to_aspect(disp, box[-2], box[-1])
            if self.delay.paused and not buffering:
                h, w = disp.shape[:2]
                cv2.rectangle(disp, (w // 2 - 70, h // 2 - 70), (w // 2 + 70, h // 2 + 70), (0, 0, 0), -1)
                cv2.rectangle(disp, (w // 2 - 40, h // 2 - 45), (w // 2 - 12, h // 2 + 45), (255, 255, 255), -1)
                cv2.rectangle(disp, (w // 2 + 12, h // 2 - 45), (w // 2 + 40, h // 2 + 45), (255, 255, 255), -1)
            t_a = time.monotonic()
            if self.show_hud and not buffering:
                self._hud(disp)
            if not buffering:
                self._draw_bar(disp)
            t_b = time.monotonic()
            cv2.imshow(self.title, disp)
            t_c = time.monotonic()
            if diag.ENABLED and t_c - now > 0.1:
                print(f"[diag] slow frame {1000 * (t_c - now):.0f}ms: prepare {1000 * (t_a - now):.0f} "
                      f"hud {1000 * (t_b - t_a):.0f} imshow {1000 * (t_c - t_b):.0f}", flush=True)
            if (self.embed_parent or self.dock is not None) and time.monotonic() > next_place:
                next_place = time.monotonic() + 0.2
                try:
                    self._place(place_state)
                except Exception:
                    pass
            # stay on top of the browser only while its video plays, so you can log in / pick a title meanwhile
            want_top = self.browser is None or bool(self.view.video_ok)
            if self.embed_parent or self.dock is not None:
                want_top = topmost  # placement is handled by _place()
            if auto_top and want_top != topmost:
                topmost = want_top
                cv2.setWindowProperty(self.title, cv2.WND_PROP_TOPMOST, 1 if topmost else 0)
            if snapshot_dir and time.monotonic() > next_snap:
                cv2.imwrite(os.path.join(snapshot_dir, f"player_{int(time.time())}.jpg"), disp)
                next_snap = time.monotonic() + 15
            t_w = time.monotonic()
            kx = cv2.waitKeyEx(8)
            if diag.ENABLED and time.monotonic() - t_w > 0.1:
                print(f"[diag] slow waitKey {1000 * (time.monotonic() - t_w):.0f}ms", flush=True)
            kc = key_char(kx)
            k = ord(kc) if kc else 255
            if kx != -1:
                self.poke()
            if self._want_full_toggle or kx == 27:  # double-click toggles, Esc only ever LEAVES full screen
                self._want_full_toggle = False
                if self.embed_parent:  # inside the app window: the app goes full screen (sidebar folds away)
                    self._app_full = False if kx == 27 else not getattr(self, "_app_full", False)
                    print(f"[ui] fullscreen {int(self._app_full)}", flush=True)
                    continue
                place_state.pop("rect", None)  # docked: re-dock after leaving full screen
                if kx != 27 or self.full:
                    self.full = not self.full
                    cv2.setWindowProperty(self.title, cv2.WND_PROP_FULLSCREEN,
                                          cv2.WINDOW_FULLSCREEN if self.full else cv2.WINDOW_NORMAL)
                continue
            if kx in (2424832, 2555904) and self.browser is not None:  # left / right arrow
                if self.buffer_mode:
                    self.toast("โหมดบัฟเฟอร์ข้ามเวลาไม่ได้ - ใช้ Space หยุด/เล่นต่อ")
                else:
                    self.browser.control("back" if kx == 2424832 else "fwd")
                    self.toast("ถอยหลัง 10 วินาที" if kx == 2424832 else "ข้ามไป 10 วินาที")
                continue
            if k == ord("q"):  # press twice: a single stray key must not throw away the buffered movie
                if time.monotonic() < quit_armed:
                    break
                quit_armed = time.monotonic() + 2.5
                self.toast("กด Q อีกครั้งเพื่อปิดโปรแกรม", 2.5)
                continue
            if k == ord(" "):
                self._toggle_pause()
                self.toast("หยุดชั่วคราว (หยุดเว็บด้วย)" if self.delay.paused else "เล่นต่อ")
            elif k == ord("n") and self.on_new_title is not None:
                self.on_new_title()
                self.toast("เปลี่ยนเรื่อง: เลือกเรื่องใหม่ใน Chrome แล้วกดเล่น")
            elif k == ord("b") and self.browser_win is not None:
                self.browser_win.toggle()
                if not self.browser_win.hidden:  # let the user use the browser
                    auto_top, topmost = False, False
                    cv2.setWindowProperty(self.title, cv2.WND_PROP_TOPMOST, 0)
                    self.toast("แสดงเบราว์เซอร์แล้ว - กด B อีกครั้งเพื่อซ่อน")
                else:
                    auto_top = True
                    self.toast("ซ่อนเบราว์เซอร์แล้ว")
            elif self.matcher is not None and k == ord("v") and self.matcher.model is not None:
                self.matcher.timbre_on = not self.matcher.timbre_on
                self.toast(f"ก๊อปเนื้อเสียงนักแสดง: {'เปิด' if self.matcher.timbre_on else 'ปิด'} (มีผลประโยคถัดไป)")
            elif self.matcher is not None and k in (ord("["), ord("]"), ord(","), ord(".")):
                if k in (ord("["), ord("]")):
                    self.matcher.adjust(shift=0.5 if k == ord("]") else -0.5)
                    self.toast(f"โทนเสียงพากย์ {self.matcher.shift_st:+.1f} ครึ่งเสียง (มีผลประโยคถัดไป)")
                else:
                    self.matcher.adjust(strength=0.1 if k == ord(".") else -0.1)
                    self.toast(f"จูนตามเสียงในหนัง {self.matcher.strength * 100:.0f}% (มีผลประโยคถัดไป)")
            elif k == ord("t"):
                auto_top = False
                topmost = not topmost
                cv2.setWindowProperty(self.title, cv2.WND_PROP_TOPMOST, 1 if topmost else 0)
            elif k in (ord("+"), ord("=")):
                self.delay.adjust(+0.25)
            elif k in (ord("-"), ord("_")):
                self.delay.adjust(-0.25)
            elif k == ord("a"):
                self.delay.toggle_auto()
            elif k == ord("c") and img is not None and self.view is not None:
                self._select_crop(img)
            elif k == ord("x") and self.view is not None:
                self.view.crop = None
            elif k == ord("s"):
                self.show_subs = not self.show_subs
                self.toast(f"ซับไทยบนจอ: {'เปิด' if self.show_subs else 'ปิด'}")
            elif k == ord("h"):
                self.show_hud = not self.show_hud
            elif k == ord("f") and self.embed_parent:
                self._want_full_toggle = True
            elif k == ord("f"):
                place_state.pop("rect", None)
                self.full = not self.full
                cv2.setWindowProperty(self.title, cv2.WND_PROP_FULLSCREEN,
                                      cv2.WINDOW_FULLSCREEN if self.full else cv2.WINDOW_NORMAL)
            if cv2.getWindowProperty(self.title, cv2.WND_PROP_VISIBLE) < 1 or should_exit():
                break
        cv2.destroyAllWindows()
