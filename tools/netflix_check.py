"""Diagnose Netflix in the dub browser profile: logged in? video plays? captured frame black? why?
usage: python tools/netflix_check.py <out_dir> [--play] [--gpu] [chrome flags...]  (closes the browser afterwards)"""
import json
import os
import sys
import time

import cv2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dubthai.audio_route import close_browser, launch_browser  # noqa: E402
from dubthai.browser_watch import CDP, PROBE_JS, BrowserWatcher  # noqa: E402
from dubthai.sources import WindowSource  # noqa: E402

STATE_JS = r"""(()=>{const v=document.querySelector('video');
const err=document.querySelector('.nfp-fatal-error-view, .error-page, [data-uia="player-error"], .watch-video--error');
return {url:location.href, title:document.title, login:!!document.querySelector('form[data-uia="login-page-container"], input[name="userLoginId"]'),
 profiles:!!document.querySelector('.profile-gate-container, [data-uia="profile-link"]'),
 video: v ? {t:v.currentTime, paused:v.paused, rs:v.readyState, w:v.videoWidth, h:v.videoHeight, keys:!!v.mediaKeys} : null,
 error: err ? err.innerText.slice(0,300) : null};})()"""


def main():
    out = sys.argv[1]
    play = "--play" in sys.argv
    gpu = "--gpu" in sys.argv
    extra = [a for a in sys.argv[2:] if a not in ("--play", "--gpu")]
    os.makedirs(out, exist_ok=True)
    pid = launch_browser("chrome", "https://www.netflix.com/browse", gpu=gpu,
                         extra=["--remote-debugging-port=9336", *extra])
    try:
        cdp = CDP(9336)
        st = None
        for _ in range(20):
            time.sleep(0.5)
            st = cdp.eval(STATE_JS)
            if st and "netflix" in st.get("url", "") and st.get("title"):
                break
        time.sleep(2)
        st = cdp.eval(STATE_JS)
        print("BROWSE:", json.dumps(st, ensure_ascii=False))
        if play and st and not st.get("login"):
            # open the first title on the home page and start it muted
            href = cdp.eval("(()=>{const a=[...document.querySelectorAll('a[href*=\"/watch/\"]')][0];"
                            "if(a) return a.href; const b=document.querySelector('[data-uia=\"play-button\"]');"
                            "return b?'click':null})()")
            print("TITLE LINK:", href)
            if href and href != "click":
                cdp.eval(f"location.href={json.dumps(href)}")
            for _ in range(30):
                time.sleep(0.5)
                cdp.eval("(()=>{const v=document.querySelector('video'); if(v){v.muted=true;}})()")
                st = cdp.eval(STATE_JS)
                if st and st.get("video") and st["video"]["t"] > 2:
                    break
            print("WATCH:", json.dumps(st, ensure_ascii=False))
        info = cdp.eval(PROBE_JS)
        frames = []
        src = WindowSource(lambda ts, f: frames.append(f), lambda *a: None, pid=pid, max_width=4000)
        src.threads = src.threads[:1]
        src.start()
        time.sleep(3)
        src.stop()
        if frames:
            f = frames[-1]
            cv2.imwrite(os.path.join(out, "netflix_window.jpg"), f)
            crop = BrowserWatcher.video_crop(info) if info and info.get("v") else None
            if crop:
                h, w = f.shape[:2]
                x, y, cw, ch = crop
                v = f[int(y * h):int((y + ch * 0.8) * h), int(x * w):int((x + cw) * w)]
                print(f"video area mean={float(v.mean()):.1f} std={float(v.std()):.1f}")
        if play:  # stop playback so we don't leave it running
            cdp.eval("(()=>{const v=document.querySelector('video'); if(v) v.pause();})()")
    finally:
        close_browser(pid)
        time.sleep(3)
        os._exit(0)


if __name__ == "__main__":
    main()
