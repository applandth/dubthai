"""Input sources. Each calls on_video(ts, bgr_frame) and on_audio(ts, float32[n,2] @48 kHz)."""
import threading
import time

import cv2
import numpy as np

SR = 48000


def _fit_width(frame, max_w):
    h, w = frame.shape[:2]
    if w > max_w:
        frame = cv2.resize(frame, (max_w, int(h * max_w / w)), interpolation=cv2.INTER_AREA)
    return frame


def _wasapi_devices(p):
    import pyaudiowpatch as pa

    api = p.get_host_api_info_by_type(pa.paWASAPI)["index"]
    return [p.get_device_info_by_index(i) for i in range(p.get_device_count())
            if p.get_device_info_by_index(i)["hostApi"] == api]


def find_audio_input(p, name=None, loopback=False):
    """Return a PyAudioWPatch device dict. loopback=True: capture what an output device is playing."""
    import pyaudiowpatch as pa

    if loopback:
        devs = list(p.get_loopback_device_info_generator())
        if not name:
            spk = p.get_device_info_by_index(p.get_host_api_info_by_type(pa.paWASAPI)["defaultOutputDevice"])
            name = spk["name"]
    else:
        devs = [d for d in _wasapi_devices(p) if d["maxInputChannels"] > 0 and not d.get("isLoopbackDevice")]
        if not name:
            return p.get_device_info_by_index(p.get_host_api_info_by_type(pa.paWASAPI)["defaultInputDevice"])
    hits = [d for d in devs if name.lower() in d["name"].lower()]
    if not hits:
        raise RuntimeError(f"ไม่พบอุปกรณ์เสียง{' loopback' if loopback else ''} ที่ชื่อมี '{name}' (ใช้ --list-devices)")
    return hits[0]


def list_devices():
    import pyaudiowpatch as pa

    p = pa.PyAudio()
    devs = _wasapi_devices(p)
    print("== อุปกรณ์เสียงขาออก (ใช้กับ --output-device) ==")
    for d in devs:
        if d["maxOutputChannels"] > 0:
            print("  ", d["name"])
    print("== อุปกรณ์อินพุตเสียง (Mic / Capture card)  ใช้กับ --audio-in ... --no-loopback ==")
    for d in devs:
        if d["maxInputChannels"] > 0 and not d.get("isLoopbackDevice"):
            print("  ", d["name"])
    print("== Loopback (เสียงที่เล่นออกอุปกรณ์นั้น)  ใช้กับ --audio-in ==")
    for d in p.get_loopback_device_info_generator():
        print("  ", d["name"])
    p.terminate()
    print("== กล้อง / Capture card (index) ==")
    for i in range(6):
        cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
        if cap.isOpened():
            w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            print(f"   index {i}: {w}x{h}")
        cap.release()


class Source:
    def __init__(self, on_video, on_audio, max_width=1280):
        self.on_video, self.on_audio, self.max_width = on_video, on_audio, max_width
        self.stop_evt = threading.Event()
        self.finished = threading.Event()
        self.threads = []

    def start(self):
        for t in self.threads:
            t.start()

    def stop(self):
        self.stop_evt.set()

    def _silence(self, ts, seconds):
        n = int(seconds * SR)
        step = SR // 10
        for i in range(0, n, step):
            self.on_audio(ts + i / SR, np.zeros((min(step, n - i), 2), np.float32))

    # shared live-audio loop
    def _audio_loop(self, name, loopback):
        """Keeps recording; if the device is missing or the stream breaks, say so and retry (never die silently)."""
        warned = False
        while not self.stop_evt.is_set():
            try:
                self._audio_loop_once(name, loopback)
                return
            except Exception as e:
                if not warned:
                    print(f"[error] audio อัดเสียงจาก '{name}' ไม่ได้ ({e}) - จะลองใหม่เรื่อยๆ", flush=True)
                    warned = True
                time.sleep(3)

    def _audio_loop_once(self, name, loopback):
        import pyaudiowpatch as pa
        from scipy.signal import resample_poly

        p = pa.PyAudio()
        dev = find_audio_input(p, name, loopback)
        rate, ch = int(dev["defaultSampleRate"]), max(1, int(dev["maxInputChannels"]))
        print(f"[source] audio: {dev['name']} ({rate} Hz, {ch} ch)")
        block = rate // 50
        stream = p.open(format=pa.paFloat32, channels=ch, rate=rate, input=True,
                        input_device_index=dev["index"], frames_per_buffer=block)
        # WASAPI loopback delivers NOTHING while the device is silent (paused video, quiet scene).
        # Downstream buffers count samples, so we insert the missing silence to keep the timeline continuous.
        expected = time.monotonic()  # capture time of the next sample we will emit
        try:
            while not self.stop_evt.is_set():
                if stream.get_read_available() >= block:
                    raw = stream.read(block, exception_on_overflow=False)
                    now = time.monotonic()
                    ts = now - block / rate
                    if ts - expected > 0.2:  # sound resumed after a gap we haven't filled yet
                        self._silence(expected, ts - expected)
                        expected = ts
                    x = np.frombuffer(raw, np.float32).reshape(-1, ch)
                    x = np.repeat(x, 2, axis=1) if ch == 1 else x[:, :2]
                    if rate != SR:
                        x = resample_poly(x, SR, rate, axis=0).astype(np.float32)
                    self.on_audio(expected, np.ascontiguousarray(x))
                    expected += len(x) / SR
                else:
                    gap = time.monotonic() - 0.1 - expected
                    if gap > 0.15:  # device silent: emit zeros up to ~100 ms ago
                        self._silence(expected, gap)
                        expected += int(gap * SR) / SR
                    time.sleep(0.005)
        finally:
            stream.stop_stream()
            stream.close()
            p.terminate()


class FileSource(Source):
    """Plays a video file as if it were a live TV signal (arrives in real time)."""

    def __init__(self, path, on_video, on_audio, **kw):
        super().__init__(on_video, on_audio, **kw)
        self.path = path
        self.threads = [threading.Thread(target=self._run, daemon=True)]

    def _run(self):
        import av

        try:
            c = av.open(self.path)
            streams = list(c.streams.video[:1]) + list(c.streams.audio[:1])
            for s in c.streams.video[:1]:
                s.thread_type = "AUTO"
            res = av.AudioResampler(format="flt", layout="stereo", rate=SR)
            t0 = time.monotonic() + 0.3
            for frame in c.decode(*streams):
                if self.stop_evt.is_set():
                    break
                if frame.time is None:
                    continue
                target = t0 + frame.time
                dt = target - time.monotonic()
                if dt > 0:
                    time.sleep(dt)
                if isinstance(frame, av.VideoFrame):
                    img = frame.to_ndarray(format="bgr24")
                    self.on_video(target, _fit_width(img, self.max_width))
                else:
                    for rf in res.resample(frame):
                        self.on_audio(target, rf.to_ndarray().reshape(-1, 2).astype(np.float32))
            c.close()
        finally:
            self.finished.set()


class ScreenSource(Source):
    """Captures a monitor / screen region + an audio input (loopback or e.g. VB-Cable)."""

    def __init__(self, on_video, on_audio, monitor=1, region=None, fps=30, audio_device=None, loopback=True, **kw):
        super().__init__(on_video, on_audio, **kw)
        self.monitor, self.region, self.fps = monitor, region, fps
        self.threads = [
            threading.Thread(target=self._video, daemon=True),
            threading.Thread(target=self._audio_loop, args=(audio_device, loopback), daemon=True),
        ]

    def _video(self):
        import mss

        with mss.mss() as sct:
            if self.region:
                x, y, w, h = self.region
                mon = {"left": x, "top": y, "width": w, "height": h}
            else:
                mon = sct.monitors[self.monitor]
            print(f"[source] screen: {mon}")
            period = 1.0 / self.fps
            nxt = time.monotonic()
            while not self.stop_evt.is_set():
                ts = time.monotonic()
                img = np.asarray(sct.grab(mon))[:, :, :3]
                self.on_video(ts, _fit_width(np.ascontiguousarray(img), self.max_width))
                nxt += period
                time.sleep(max(0.0, nxt - time.monotonic()))


def find_window(title_part=None, pid=None):
    """Return (hwnd, full_title) of the first visible top-level window whose title contains title_part
    (or, with pid, that belongs to that process)."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                rect = wintypes.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(rect))
                area = (rect.right - rect.left) * (rect.bottom - rect.top)
                if pid is not None:
                    owner = wintypes.DWORD()
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
                    if owner.value == pid:
                        found.append((area, hwnd, buf.value))
                elif title_part.lower() in buf.value.lower() and "DubThai" not in buf.value:
                    found.append((area, hwnd, buf.value))
        return True

    user32.EnumWindows(cb, 0)
    if not found:
        return None, None
    _, hwnd, title = max(found)  # the main browser window, not a small popup/bubble
    return hwnd, title


def dpi_scale():
    """Windows display scaling (1.25 = 125 %). The process is DPI-aware, so window APIs use real pixels."""
    import ctypes

    try:
        return ctypes.windll.user32.GetDpiForSystem() / 96.0
    except Exception:
        return 1.0


def screen_size():
    """Primary screen size in the units Chrome's --window-size uses (DIPs = pixels / scaling)."""
    import ctypes

    u = ctypes.windll.user32
    s = dpi_scale()
    return int(u.GetSystemMetrics(0) / s), int(u.GetSystemMetrics(1) / s)


class BrowserWindow:
    """Hide the browser while dubbing (moved far outside the screen: unlike minimizing, Windows keeps
    drawing it, so capture continues at full resolution) and bring it back on demand."""

    OFF_X = -31000

    def __init__(self, pid, hwnd=None):
        self.pid, self.hwnd, self.saved, self.hidden = pid, hwnd, None, False

    def _hwnd(self):
        if self.hwnd:
            return self.hwnd
        return find_window(pid=self.pid)[0] if self.pid else None

    def hide(self):
        import ctypes
        from ctypes import wintypes

        from . import diag

        diag.event("browser-hide")
        hwnd = self._hwnd()
        if not hwnd or self.hidden:
            return
        r = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
        self.saved = (r.left, r.top, r.right - r.left, r.bottom - r.top)
        ctypes.windll.user32.SetWindowPos(hwnd, 0, self.OFF_X, r.top, self.saved[2], self.saved[3], 0x0014)
        self.hidden = True

    def show(self):
        import ctypes

        hwnd = self._hwnd()
        if not hwnd or not self.hidden or not self.saved:
            return
        x, y, w, h = self.saved
        ctypes.windll.user32.SetWindowPos(hwnd, 0, x, y, w, h, 0x0004)
        ctypes.windll.user32.SetForegroundWindow(hwnd)
        self.hidden = False

    def toggle(self):
        self.show() if self.hidden else self.hide()


class WindowSource(Source):
    """Captures one window (e.g. the browser playing Netflix/YouTube) via Windows Graphics Capture,
    which works even when the window is covered by other windows (but not minimized),
    plus the loopback of the device the browser plays to."""

    def __init__(self, on_video, on_audio, window="Chrome", audio_device=None, loopback=True, fps=60, pid=None, **kw):
        super().__init__(on_video, on_audio, **kw)
        self.window, self.fps, self.pid = window, fps, pid
        self.hwnd = None
        self.threads = [
            threading.Thread(target=self._video, daemon=True),
            threading.Thread(target=self._audio_loop, args=(audio_device, loopback), daemon=True),
        ]

    def _video(self):
        from windows_capture import WindowsCapture

        hwnd, title = None, None
        tries = 600 if callable(self.window) else 60  # extension mode: wait until the user opens the tab
        for _ in range(tries):  # a freshly launched browser needs a moment to show its window
            name = self.window() if callable(self.window) else self.window
            if name or self.pid:
                hwnd, title = find_window(name, pid=self.pid)
                if callable(self.window) and hwnd and "Chrome" not in (title or ""):
                    hwnd = None  # same title in another program: only a Chrome window will do
            if hwnd or self.stop_evt.is_set():
                break
            time.sleep(0.5)
        self.hwnd = hwnd
        if not hwnd:
            print(f"[source] ไม่พบหน้าต่าง {'pid ' + str(self.pid) if self.pid else repr(self.window)}")
            self.finished.set()
            return
        print(f"[source] window: {title}")
        import ctypes

        min_dt = 1.0 / self.fps
        state = {"last": 0.0, "errors": 0}
        while not self.stop_evt.is_set():
            # A capture session can end on its own (e.g. an error escaped the callback, the GPU reset).
            # Keep restarting it as long as the window exists, so the picture never freezes for good.
            if not ctypes.windll.user32.IsWindow(hwnd):
                print("[source] หน้าต่างถูกปิด")
                break
            cap = WindowsCapture(cursor_capture=False, draw_border=False, window_hwnd=hwnd)

            @cap.event
            def on_frame_arrived(frame, control):
                if self.stop_evt.is_set():
                    control.stop()
                    return
                now = time.monotonic()
                # the moment Windows composed this frame (QPC, 100 ns units) - same clock as time.monotonic();
                # "when our callback happened to run" jitters and makes playback uneven
                ts = frame.timespan * 1e-7 if getattr(frame, "timespan", 0) else now
                if abs(ts - now) > 0.5:
                    ts = now
                if ts - state["last"] < min_dt * 0.9:
                    return
                state["last"] = ts
                try:
                    img = np.ascontiguousarray(frame.frame_buffer[:, :, :3])
                    self.on_video(ts, _fit_width(img, self.max_width))
                except Exception as e:  # never let one bad frame kill the capture
                    state["errors"] += 1
                    if state["errors"] <= 3:
                        print(f"[source] frame error (ignored): {e!r}", flush=True)

            @cap.event
            def on_closed():
                pass

            try:
                control = cap.start_free_threaded()
                while not self.stop_evt.is_set() and not control.is_finished():
                    time.sleep(0.2)
                if self.stop_evt.is_set():
                    control.stop()
                    break
            except Exception as e:
                print(f"[source] capture error: {e!r}", flush=True)
            if not self.stop_evt.is_set():
                print("[source] การจับภาพหยุดไป - เริ่มใหม่อัตโนมัติ", flush=True)
                time.sleep(0.5)
        self.finished.set()


class CaptureSource(Source):
    """HDMI capture card (shows up as a webcam) + its audio input."""

    def __init__(self, on_video, on_audio, index=0, audio_device=None, width=1920, height=1080, fps=30, **kw):
        super().__init__(on_video, on_audio, **kw)
        self.index, self.size, self.fps = index, (width, height), fps
        self.threads = [
            threading.Thread(target=self._video, daemon=True),
            threading.Thread(target=self._audio_loop, args=(audio_device, False), daemon=True),
        ]

    def _video(self):
        cap = cv2.VideoCapture(self.index, cv2.CAP_DSHOW)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.size[0])
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.size[1])
        cap.set(cv2.CAP_PROP_FPS, self.fps)
        if not cap.isOpened():
            raise RuntimeError(f"เปิด capture device index {self.index} ไม่ได้")
        while not self.stop_evt.is_set():
            ok, frame = cap.read()
            ts = time.monotonic()
            if ok:
                self.on_video(ts, _fit_width(frame, self.max_width))
        cap.release()
