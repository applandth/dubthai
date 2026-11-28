"""Checks whether DRM (Widevine, like Netflix) video can be captured with given browser flags.
usage: python tools/drm_test.py <out.png> [--gpu] [extra chrome flags...]
Always closes the browser it opened."""
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dubthai.audio_route import close_browser, launch_browser  # noqa: E402
from dubthai.browser_watch import CDP, PROBE_JS, BrowserWatcher  # noqa: E402
from dubthai.sources import WindowSource  # noqa: E402

URL = "https://reference.dashif.org/dash.js/latest/samples/drm/widevine.html"


def main():
    out = sys.argv[1]
    gpu = "--gpu" in sys.argv
    extra = [a for a in sys.argv[2:] if a != "--gpu"]
    pid = launch_browser("chrome", URL, gpu=gpu, extra=["--remote-debugging-port=9336", *extra])
    try:
        cdp = CDP(9336)
        info = None
        for _ in range(40):
            time.sleep(0.5)
            cdp.eval("(()=>{const v=document.querySelector('video'); if(v){v.muted=true; v.play().catch(()=>{});}})()")
            info = cdp.eval(PROBE_JS)
            if info and info.get("v") and info.get("playing"):
                break
        t1 = cdp.eval("document.querySelector('video') && document.querySelector('video').currentTime")
        time.sleep(2)
        t2 = cdp.eval("document.querySelector('video') && document.querySelector('video').currentTime")
        keys = cdp.eval("(()=>{const v=document.querySelector('video'); return v ? !!v.mediaKeys : null})()")
        print(f"playing={info and info.get('playing')} currentTime {t1} -> {t2}  mediaKeys(DRM)={keys}")
        frames = []
        src = WindowSource(lambda ts, f: frames.append(f), lambda *a: None, pid=pid, max_width=4000)
        src.threads = src.threads[:1]
        src.start()
        time.sleep(3)
        src.stop()
        if not frames:
            print("no frames captured")
            return
        f = frames[-1]
        crop = BrowserWatcher.video_crop(info) if info and info.get("v") else None
        if crop:
            h, w = f.shape[:2]
            x, y, cw, ch = crop
            v = f[int(y * h):int((y + ch * 0.8) * h), int(x * w):int((x + cw) * w)]  # skip player controls
        else:
            v = f
        cv2.imwrite(out, f)
        print(f"frames={len(frames)} video-area mean brightness={float(v.mean()):.1f} std={float(v.std()):.1f}"
              f"  -> {'BLACK' if v.mean() < 8 and v.std() < 5 else 'VISIBLE'}")
    finally:
        close_browser(pid)
        time.sleep(3)
        os._exit(0)


if __name__ == "__main__":
    main()
