"""Where do frames get lost? Measures, for a playing YouTube video:
  * Chrome's own dropped frames (getVideoPlaybackQuality)
  * gaps between frames delivered by Windows Graphics Capture
  * time our capture callback spends per frame (copy + JPEG)
in phases: window visible -> hidden (moved off-screen) -> hide/show toggling.
usage: python tools/capture_diag.py [--gpu]   (closes the browser afterwards)"""
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dubthai.audio_route import close_browser, launch_browser  # noqa: E402
from dubthai.browser_watch import CDP  # noqa: E402
from dubthai.sources import BrowserWindow, WindowSource, screen_size  # noqa: E402

QUALITY = "(()=>{const v=document.querySelector('video'); if(!v) return null; const q=v.getVideoPlaybackQuality();" \
          "return {t:v.currentTime, dropped:q.droppedVideoFrames, total:q.totalVideoFrames, w:v.videoWidth, h:v.videoHeight," \
          "ad:!!document.querySelector('.ad-showing'), paused:v.paused}})()"


def main():
    gpu = "--gpu" in sys.argv
    pid = launch_browser("chrome", "https://www.youtube.com/watch?v=iG9CE55wbtY", gpu=gpu,
                         extra=["--remote-debugging-port=9336"], size=screen_size())
    try:
        cdp = CDP(9336)
        for _ in range(80):  # get past ads, playing
            time.sleep(0.5)
            st = cdp.eval("(()=>{const v=document.querySelector('video'); if(!v) return null;"
                          "const s=document.querySelector('.ytp-skip-ad-button,.ytp-ad-skip-button-modern'); if(s) s.click();"
                          "v.muted=true; if(v.paused) v.play(); return {t:v.currentTime, ad:!!document.querySelector('.ad-showing')}})()")
            if st and not st["ad"] and st["t"] > 2:
                break
        arrivals, cb_ms = [], []
        enc = [cv2.IMWRITE_JPEG_QUALITY, 90]

        def on_video(ts, frame):
            t0 = time.perf_counter()
            cv2.imencode(".jpg", frame, enc)  # same work the real program does per frame
            cb_ms.append((time.perf_counter() - t0) * 1000)
            arrivals.append(ts)

        src = WindowSource(on_video, lambda *a: None, pid=pid, max_width=3840)
        src.threads = src.threads[:1]
        src.start()
        win = BrowserWindow(pid)
        phases = []

        def phase(name, seconds, action=None):
            q0 = cdp.eval(QUALITY)
            a0, c0 = len(arrivals), len(cb_ms)
            t_start = time.monotonic()
            if action:
                action()
            while time.monotonic() - t_start < seconds:
                time.sleep(0.05)
            q1 = cdp.eval(QUALITY)
            arr = np.array(arrivals[a0:])
            gaps = np.diff(arr) * 1000 if len(arr) > 1 else np.array([0])
            cbs = np.array(cb_ms[c0:]) if len(cb_ms) > c0 else np.array([0])
            phases.append((name, len(arr) / seconds, float(gaps.max()), int((gaps > 150).sum()),
                           float(np.percentile(cbs, 50)), float(cbs.max()),
                           (q1["dropped"] - q0["dropped"]), (q1["total"] - q0["total"]), q1["w"], q1["h"]))

        phase("visible", 8)
        phase("hidden", 8, win.hide)
        def toggle():
            for _ in range(3):
                win.show(); time.sleep(0.7); win.hide(); time.sleep(0.7)
        phase("toggling", 6, toggle)
        phase("hidden again", 8)
        src.stop()
        print(f"Chrome GPU: {'ON' if gpu else 'OFF (--disable-gpu)'}   frame size {phases[0][8]}x{phases[0][9]}")
        print(f"{'phase':14s} {'cap fps':>8s} {'max gap ms':>10s} {'gaps>150ms':>10s} {'jpeg p50':>9s} {'jpeg max':>9s} "
              f"{'chrome dropped/total':>21s}")
        for name, fps, gmax, ngap, p50, cmax, dr, tot, _, _ in phases:
            print(f"{name:14s} {fps:8.1f} {gmax:10.0f} {ngap:10d} {p50:8.1f}ms {cmax:8.1f}ms {dr:10d}/{tot:<10d}")
    finally:
        close_browser(pid)
        time.sleep(2)
        os._exit(0)


if __name__ == "__main__":
    main()
