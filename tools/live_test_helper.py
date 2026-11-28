"""Test helper: keeps a YouTube tab playing (skips ads) via DevTools and screenshots the screen periodically.
usage: python tools/live_test_helper.py <cdp_port> <seconds> <out_dir>"""
import asyncio
import json
import os
import sys
import time

import aiohttp
import mss
import mss.tools

JS = """(()=>{const v=document.querySelector('video'); if(!v) return {nov:document.title};
const s=document.querySelector('.ytp-skip-ad-button,.ytp-ad-skip-button-modern,.ytp-ad-skip-button'); if(s) s.click();
if(v.paused && !window.__dubthai_started) v.play().catch(()=>{});
if(!v.paused && v.currentTime > 1) window.__dubthai_started = true;  // after that, leave pause/play to the app
const cc=document.querySelector('.ytp-subtitles-button');
return {t:Math.round(v.currentTime*10)/10, paused:v.paused, ad:!!document.querySelector('.ad-showing'),
  cc: cc && cc.getAttribute('aria-pressed'),
  cap:[...document.querySelectorAll('.ytp-caption-segment')].map(e=>e.innerText).join(' ').slice(0,60)}})()"""


async def evaluate(port):
    async with aiohttp.ClientSession() as s:
        async with s.get(f"http://127.0.0.1:{port}/json") as r:
            tabs = [t for t in await r.json() if t["type"] == "page"]
        async with s.ws_connect(tabs[0]["webSocketDebuggerUrl"], max_msg_size=0) as ws:
            await ws.send_json({"id": 1, "method": "Runtime.evaluate",
                                "params": {"expression": JS, "returnByValue": True, "userGesture": True}})
            while True:
                msg = json.loads((await asyncio.wait_for(ws.receive(), 5)).data)
                if msg.get("id") == 1:
                    return msg.get("result", {}).get("result", {}).get("value")


SETUP_JS = """(()=>{const b=document.querySelector('.ytp-subtitles-button');
if(b && b.getAttribute('aria-pressed')!=='true') b.click();
const p=document.querySelector('#movie_player'); if(!document.fullscreenElement && p) p.requestFullscreen().catch(()=>{});
return {cc: b && b.getAttribute('aria-pressed'), fs: !!document.fullscreenElement}})()"""


def main():
    global JS
    port, secs, out = sys.argv[1], float(sys.argv[2]), sys.argv[3]
    mode = sys.argv[4] if len(sys.argv) > 4 else ""
    if mode in ("ccfs", "cc"):
        setup = SETUP_JS if mode == "ccfs" else SETUP_JS.replace("p.requestFullscreen()", "Promise.resolve()")
        head, tail = JS.rsplit("return {", 1)
        JS = head + "(" + setup + ");\nreturn {" + tail
    os.makedirs(out, exist_ok=True)
    t0 = time.time()
    shot = 0
    while time.time() - t0 < secs:
        try:
            st = asyncio.run(evaluate(port))
        except Exception as e:
            st = f"cdp: {type(e).__name__}"
        el = time.time() - t0
        print(f"[helper {el:5.1f}s] {st}", flush=True)
        if el > 45 and shot < 3 and el > 45 + shot * 20:
            with mss.MSS() as s:
                img = s.grab(s.monitors[1])
                mss.tools.to_png(img.rgb, img.size, output=os.path.join(out, f"live_{shot}.png"))
            shot += 1
        time.sleep(3)


if __name__ == "__main__":
    main()
