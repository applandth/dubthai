"""Talks to the browser window we launched (DevTools protocol on 127.0.0.1 only) to:
  * find where the <video> is inside the window -> crop to the video (no more reading page text)
  * read the subtitle text straight from the page (YouTube / Netflix / Disney+ / HTML5 text tracks):
    exact text, perfect Thai tone marks, no OCR errors."""
import asyncio
import threading
import time

import aiohttp

PROBE_JS = r"""(()=>{
const vids=[...document.querySelectorAll('video')].filter(v=>v.readyState>=2);
let best=null, area=0, bv=null;
for(const v of vids){const r=v.getBoundingClientRect();
  const a=Math.max(0,Math.min(r.right,innerWidth)-Math.max(r.left,0))*Math.max(0,Math.min(r.bottom,innerHeight)-Math.max(r.top,0));
  if(a>area){area=a;best=r;bv=v;}}
const sel=['.ytp-caption-segment','.player-timedtext-text-container','.dss-subtitle-renderer-cue',
  '.dss-subtitle-renderer-line','[data-testid="cueBoxRowTextCue"]','.atvwebplayersdk-captions-text',
  '.vjs-text-track-cue','.shaka-text-container span'];
let cap=null, capEl=false;
for(const s of sel){const els=[...document.querySelectorAll(s)].filter(e=>e.getClientRects().length);
  if(els.length){capEl=true; cap=els.map(e=>e.innerText).join(' ').replace(/\s+/g,' ').trim(); if(cap) break;}}
if(!cap && bv){for(const t of bv.textTracks||[]){ if(t.mode==='showing' && t.activeCues && t.activeCues.length){
  cap=[...t.activeCues].map(c=>c.text||'').join(' ').replace(/<[^>]+>/g,'').replace(/\s+/g,' ').trim(); }}}
const imgsub=!!document.querySelector('.image-based-timed-text image, .image-based-timed-text img');
return {v: best ? [best.left,best.top,best.width,best.height] : null, playing: bv ? !bv.paused : false,
  stall: bv ? (bv.seeking || bv.readyState < 3) : false,
  host: location.hostname, path: location.pathname, imgsub: imgsub,
  ow:outerWidth, oh:outerHeight, iw:innerWidth, ih:innerHeight, vis:document.visibilityState, cap:cap||'',
  hs:!!document.getElementById('dubthai-hide-subs')};
})()"""


# Hide the site's own subtitles in the picture (opacity only: the text stays readable for translation).
# Picture-based subtitles (Netflix image subs) are left alone: they are read from the picture.
HIDE_SUBS_CSS = (".ytp-caption-window-container,.player-timedtext-text-container,.dss-subtitle-renderer-wrapper,"
                 ".dss-subtitle-renderer-cue,[data-testid=\"cueBoxRowTextCue\"],.atvwebplayersdk-captions-overlay,"
                 ".vjs-text-track-display,.shaka-text-container{opacity:0!important}"
                 "video::cue{color:transparent!important;background:transparent!important;text-shadow:none!important}")


def web_subs_js(show):
    import json

    return ("(()=>{let s=document.getElementById('dubthai-hide-subs');"
            + ("if(s)s.remove();" if show else
               "if(!s){s=document.createElement('style');s.id='dubthai-hide-subs';s.textContent="
               + json.dumps(HIDE_SUBS_CSS) + ";(document.head||document.documentElement).appendChild(s);}")
            + "})()")


# Pages where a playing video is the movie the user chose (not a trailer playing by itself while browsing).
WATCH_PAGES = {
    "youtube.com": ("/watch", "/shorts/", "/live/", "/embed/"),
    "netflix.com": ("/watch",),
    "disneyplus.com": ("/video/", "/play/"),
    "primevideo.com": ("/detail", "/watch", "/region"),
    "amazon.com": ("/gp/video",),
    "max.com": ("/video/watch",),
}
PLAY_CONFIRM = 1.0  # s the video must keep playing before dubbing starts (skips quick hover previews)


def is_watch_page(info):
    """Is this the page of a movie / clip the user chose to watch?"""
    host, path = info.get("host") or "", info.get("path") or "/"
    for site, prefixes in WATCH_PAGES.items():
        if host == site or host.endswith("." + site):
            return path.startswith(prefixes)
    v, iw, ih = info.get("v"), info.get("iw"), info.get("ih")  # other sites: a big video = the movie
    return bool(v and iw and ih and v[2] * v[3] >= 0.25 * iw * ih)


def keep_running(fn, stop_evt, name, log=print):
    """Run a worker loop; if it ever raises, report it and start it again instead of dying silently
    (a dead worker = captions / speech / tone quietly stop for the rest of the movie)."""
    errors = 0
    while not stop_evt.is_set():
        try:
            fn()
            return
        except Exception as e:
            errors += 1
            if errors <= 3:
                log(f"[warn] {name}: {e!r} - เริ่มใหม่อัตโนมัติ")
            time.sleep(0.5)


YT_CAPTION_FIX_JS =r"""(()=>{const b=document.querySelector('.ytp-subtitles-button');
const p=document.querySelector('#movie_player');
if(!b || b.getAttribute('aria-pressed')!=='true' || !p || !p.loadModule) return false;
p.loadModule('captions'); const t=p.getOption && p.getOption('captions','track');
if(t && t.languageCode) p.setOption('captions','track',t); return true;})()"""

TEXT_SUB_SITES = ("youtube.com", "netflix.com", "disneyplus.com", "hotstar.com", "primevideo.com", "amazon.com")


class CDP:
    """Minimal DevTools client that evaluates JS in the visible tab."""

    def __init__(self, port):
        self.port = port
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.session = self.ws = None
        self.msg_id = 0

    async def _connect(self):
        if self.session is None:
            self.session = aiohttp.ClientSession()
        async with self.session.get(f"http://127.0.0.1:{self.port}/json", timeout=aiohttp.ClientTimeout(total=3)) as r:
            tabs = await r.json(content_type=None)
        pages = [t for t in tabs if t.get("type") == "page"
                 and not t.get("url", "").startswith(("chrome://", "devtools://", "chrome-extension://", "edge://"))]
        for t in pages:  # pick the tab the user is looking at
            ws = await self.session.ws_connect(t["webSocketDebuggerUrl"], max_msg_size=0)
            self.ws = ws
            if await self._send("document.visibilityState") == "visible" or t is pages[-1]:
                return
            await ws.close()
        self.ws = None

    async def _send(self, expr):
        self.msg_id += 1
        mid = self.msg_id
        await self.ws.send_json({"id": mid, "method": "Runtime.evaluate",
                                 "params": {"expression": expr, "returnByValue": True, "awaitPromise": True}})
        while True:
            msg = await asyncio.wait_for(self.ws.receive_json(), 3)
            if msg.get("id") == mid:
                return msg.get("result", {}).get("result", {}).get("value")

    async def _eval(self, expr):
        try:
            if self.ws is None or self.ws.closed:
                await self._connect()
            if self.ws is None:
                return None
            return await self._send(expr)
        except Exception:
            if self.ws is not None and not self.ws.closed:
                await self.ws.close()
            self.ws = None
            return None

    def eval(self, expr, timeout=5):
        fut = asyncio.run_coroutine_threadsafe(self._eval(expr), self.loop)
        try:
            return fut.result(timeout)
        except Exception:
            return None

    def reconnect(self):
        async def close():
            if self.ws is not None and not self.ws.closed:
                await self.ws.close()
            self.ws = None
        asyncio.run_coroutine_threadsafe(close(), self.loop)


class BrowserWatcher(threading.Thread):
    def __init__(self, port, view, on_caption=None, interval=0.15, log=print):
        super().__init__(daemon=True)
        self.cdp, self.view, self.on_caption, self.interval, self.log = CDP(port), view, on_caption, interval, log
        self.on_first_play = None
        self.stop_evt = threading.Event()
        self.connected = False

    on_page_pause = None  # set by run.py: (paused, monotonic time) when the page video stops / goes on
    hide_web_subs = False  # hide the site's own subtitles (the dub + Thai subtitle replace them)
    _last_hs = 0.0

    def web_subs(self, show):
        threading.Thread(target=self.cdp.eval, args=(web_subs_js(show),), daemon=True).start()

    def control(self, action):
        """Remote control for the page's video from the dub player window."""
        js = {
            "toggle": "(()=>{const v=[...document.querySelectorAll('video')].find(v=>v.readyState>=2);"
                      "if(v){v.paused?v.play():v.pause();}})()",
            "pause": "(()=>{const v=[...document.querySelectorAll('video')].find(v=>v.readyState>=2);"
                     "if(v)v.pause();})()",
            "play": "(()=>{const v=[...document.querySelectorAll('video')].find(v=>v.readyState>=2);"
                    "if(v)v.play();})()",
            "back": "(()=>{const v=[...document.querySelectorAll('video')].find(v=>v.readyState>=2);"
                    "if(v)v.currentTime=Math.max(0,v.currentTime-10);})()",
            "fwd": "(()=>{const v=[...document.querySelectorAll('video')].find(v=>v.readyState>=2);"
                   "if(v)v.currentTime=v.currentTime+10;})()",
        }[action]
        threading.Thread(target=self.cdp.eval, args=(js,), daemon=True).start()

    @staticmethod
    def video_crop(info):
        """Video rect (CSS px, viewport) -> fractions of the captured window image."""
        ow, oh, iw, ih = info["ow"], info["oh"], info["iw"], info["ih"]
        if not (ow and oh and iw and ih):
            return None
        x, y, w, h = info["v"]
        x0, y0 = max(0.0, x), max(0.0, y)
        x1, y1 = min(float(iw), x + w), min(float(ih), y + h)
        if x1 - x0 < 50 or y1 - y0 < 50:
            return None
        # side border (Chrome's side panel, when open, sits right of the page: not part of the border)
        bx = max(0.0, (ow - iw - float(info.get("panel_w") or 0)) / 2)
        top = max(0.0, oh - ih - bx)  # tab strip + address bar (0 in fullscreen)
        return ((bx + x0) / ow, (top + y0) / oh, (x1 - x0) / ow, (y1 - y0) / oh)

    def run(self):
        keep_running(self._run, self.stop_evt, "browser", self.log)

    def _run(self):
        last_vis_check = 0.0
        while not self.stop_evt.is_set():
            t0 = time.monotonic()
            info = self.cdp.eval(PROBE_JS)
            if not info:
                if self.connected:
                    self.log("[browser] ขาดการเชื่อมต่อกับแท็บ กำลังเชื่อมใหม่...")
                self.connected = False
                self.view.video_ok = False
                time.sleep(1.0)
                continue
            if not self.connected:
                self.log("[browser] เชื่อมกับแท็บแล้ว - จะอ่านเฉพาะส่วนวิดีโอ")
                self.connected = True
            if info.get("vis") == "hidden" and t0 - last_vis_check > 2:  # user switched tab
                last_vis_check = t0
                self.cdp.reconnect()
            self.apply(info)
            time.sleep(max(0.0, self.interval - (time.monotonic() - t0)))

    _last_yt_fix = 0.0

    def youtube_caption_fix(self):
        self.cdp.eval(YT_CAPTION_FIX_JS)

    def apply(self, info):
        """One look at the page (video position, playing, caption text) -> update the shared view."""
        t0 = time.monotonic()
        crop = self.video_crop(info) if info.get("v") else None
        self.view.playing = bool(info.get("playing"))
        # paused / loading on the page itself (not with the player's Space): that stretch of the recording is a
        # still picture -> tell the delay to skip it, or the buffered movie would freeze there later
        moving = self.view.playing and not info.get("stall")
        if self.on_page_pause and getattr(self.view, "play_start", None) is not None and                 moving != getattr(self, "_moving", True):
            self.on_page_pause(not moving, t0)
        self._moving = moving
        # dubbing starts when the user plays a movie on a watch page (not a trailer on the home page)
        watching = self.view.playing and crop is not None and is_watch_page(info)
        if not watching:
            self._play_since = None
        elif getattr(self.view, "play_start", None) is None:
            self._play_since = getattr(self, "_play_since", None) or t0
            if t0 - self._play_since >= PLAY_CONFIRM:
                self.view.play_start = self._play_since  # buffering counts from when it started playing
                self.log("[browser] เริ่มเล่นเรื่องที่เลือกแล้ว - เริ่มเตรียมเสียงพากย์")
                if self.on_first_play:
                    self.on_first_play()
        if crop:
            old = self.view.crop
            if old is None or max(abs(a - b) for a, b in zip(old, crop)) > 0.004:
                self.view.crop = crop
            self.view.video_ok = True
        else:
            self.view.video_ok = False
        # Sites whose subtitles are page text: never OCR there (OCR would read Skip/Sponsored/player buttons).
        host = info.get("host") or ""
        known = any(host == d or host.endswith("." + d) for d in TEXT_SUB_SITES)
        self.view.ocr_allowed = (not known) or bool(info.get("imgsub"))
        if "youtube.com" in host and info.get("playing") and not info.get("cap") and t0 - self._last_yt_fix > 8:
            # YouTube quirk: CC button shows ON but the captions module isn't loaded -> nothing rendered
            self._last_yt_fix = t0
            self.youtube_caption_fix()
        if bool(info.get("hs")) != self.hide_web_subs and t0 - self._last_hs > 1.0:
            self._last_hs = t0  # (also re-applies after the page reloads / changes title)
            self.web_subs(not self.hide_web_subs)
        if self.on_caption:
            self.on_caption(time.monotonic(), info.get("cap") or "")
