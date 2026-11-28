"""Send a browser's sound to a virtual output device (so the original isn't heard live while we capture it),
and launch a capture-ready browser window.

Note: Windows stores the per-app output device per executable, so while dubbing, every window of that
browser plays into the virtual device. It is reset to "Default" when the program exits."""
import os
import subprocess

from . import winaudio_policy as wp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BROWSER_EXE = {"chrome": "chrome.exe", "edge": "msedge.exe", "brave": "brave.exe", "firefox": "firefox.exe"}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _ps(cmd):
    return subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True,
                          timeout=30, creationflags=NO_WINDOW).stdout


def main_pids(exe, cmdline_like=None):
    """PIDs of the browser's main processes (command line without --type=)."""
    extra = f" -and $_.CommandLine -like '*{cmdline_like}*'" if cmdline_like else ""
    out = _ps(f"Get-CimInstance Win32_Process -Filter \"Name='{exe}'\" | Where-Object "
              f"{{ $_.CommandLine -notmatch '--type='{extra} }} | ForEach-Object {{ $_.ProcessId }}")
    return [int(p) for p in out.split() if p.strip().isdigit()]


VIRTUAL_DEVICES = ["Steam Streaming Speakers", "CABLE Input", "VB-Audio Virtual Cable", "Virtual Desktop Audio"]


def find_virtual_device():
    """A playback device nobody listens to, used as a 'cable': the browser plays into it, we record it.
    Steam installs one; VB-Cable (free) is the alternative. Returns its name or None."""
    for name in VIRTUAL_DEVICES:
        try:
            if wp.find_render_device_id(name):
                return name
        except Exception:
            pass
    return None


def _device(name):
    dev = wp.find_render_device_id(name)
    if not dev:
        raise RuntimeError(f"ไม่พบอุปกรณ์เสียงขาออกที่ชื่อมี '{name}'")
    return dev


def route_pid(pid, device_name):
    wp.set_app_output(pid, _device(device_name))
    print(f"[route] เสียงของ process {pid} -> {device_name}")


class PidRouter:
    """Windows refuses (E_INVALIDARG) to route a process that hasn't opened an audio stream yet,
    e.g. a browser that just started. Keep retrying in the background until the video starts playing."""

    def __init__(self, pid, device_name):
        import threading

        self.pid, self.dev = pid, _device(device_name)
        self.device_name = device_name
        self.routed = False
        self.stop_evt = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        waiting_msg = False
        while not self.stop_evt.is_set():
            try:
                wp.set_app_output(self.pid, self.dev)
                self.routed = True
                print(f"[route] เสียงของเบราว์เซอร์ (pid {self.pid}) -> {self.device_name}", flush=True)
                return
            except OSError:
                if not waiting_msg:
                    print("[route] รอให้วิดีโอเริ่มเล่นเสียง แล้วจะสลับเสียงเบราว์เซอร์ให้อัตโนมัติ...", flush=True)
                    waiting_msg = True
            self.stop_evt.wait(0.5)

    def restore(self):
        self.stop_evt.set()
        if self.routed:
            restore_pid(self.pid)


def restore_pid(pid):
    try:
        wp.set_app_output(pid, None)
        print(f"[route] คืนเสียงของ process {pid} -> Default")
    except OSError as e:
        print(f"[route] คืนค่าไม่สำเร็จ ({e}) - ตั้งเองได้ที่ Settings > Sound > Volume mixer")


def route_app(exe, device_name):
    pids = main_pids(exe)
    if not pids:
        raise RuntimeError(f"ไม่พบ {exe} ที่เปิดอยู่")
    for pid in pids:
        route_pid(pid, device_name)
    return pids


def restore_app(exe):
    for pid in main_pids(exe):
        restore_pid(pid)


BROWSER_PATHS = {
    "chrome": [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
               r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"],
    "edge": [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
             r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"],
    "brave": [r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"],
}
CAPTURE_FLAGS = [
    "--no-first-run", "--no-default-browser-check", "--hide-crash-restore-bubble",
    "--autoplay-policy=no-user-gesture-required",
    # keep rendering video while our player window covers the browser
    "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
    "--disable-background-media-suspend",
    "--disable-features=CalculateNativeWinOcclusion,BackgroundVideoTrackOptimization",
]


def close_browser(pid):
    """Politely close every top-level window of the browser we launched (like clicking X)."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    hwnds = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            hwnds.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    for h in hwnds:
        user32.PostMessageW(h, 0x0010, 0, 0)  # WM_CLOSE
    if hwnds:
        print("[browser] ปิดหน้าต่างเบราว์เซอร์ที่เปิดไว้แล้ว", flush=True)


def clean_url(raw):
    """Pasted links often carry invisible characters (BOM U+FEFF, zero-width spaces) or quotes, which make
    Chrome open 'http://https//...' (DNS_PROBE_FINISHED_NXDOMAIN). Keep only the real URL."""
    import re

    s = re.sub(r"[﻿​‌‍⁠]", "", raw or "")
    s = re.sub(r"[\"'<> ]", " ", s)
    m = re.search(r"https?://\S+", s, re.I)
    if m:
        return m.group(0)
    s = s.strip().split()[0] if s.strip() else ""
    if s and "." in s:  # e.g. 'netflix.com' or 'www.youtube.com/watch?v=...'
        return "https://" + s.lstrip("/:")
    return "https://www.netflix.com"


def launch_browser(browser, url, gpu=False, extra=(), size=None):
    """Open a dedicated browser window (own profile, so log in to Netflix/Disney+ once) and return its PID.
    gpu=False disables hardware acceleration so DRM video (Netflix/Disney+) is capturable instead of black."""
    exe = next((p for p in BROWSER_PATHS[browser] if os.path.exists(p)), None)
    if not exe:
        raise RuntimeError(f"ไม่พบ {browser}")
    profile = os.path.join(ROOT, "browser_profile", browser)
    w, h = size or (1280, 800)  # a full-screen-sized window = the video renders at full resolution
    args = [exe, f"--user-data-dir={profile}", *CAPTURE_FLAGS, f"--window-size={w},{h}", "--window-position=0,0",
            *extra]
    if not gpu:
        args.append("--disable-gpu")
    url = clean_url(url)
    args.append(url)
    print(f"[browser] URL: {url}", flush=True)
    p = subprocess.Popen(args)
    pid = p.pid
    try:
        p.wait(timeout=2.0)  # exited => this profile was already open and the URL was handed to it
        pids = main_pids(os.path.basename(exe), profile)
        pid = pids[0] if pids else pid
    except subprocess.TimeoutExpired:
        pass
    print(f"[browser] เปิด {browser} (profile: {profile}) pid {pid}")
    return pid
