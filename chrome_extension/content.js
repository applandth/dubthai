// DubThai content script: only in the tab you chose to dub. Reads where the video is, whether it plays and the
// subtitle text on the page, and carries out pause / play requests from the DubThai program.
(() => {
  if (window.top !== window) return; // top page only
  let active = false;
  let busy = false;

  const CAPTION_SELECTORS = [
    ".ytp-caption-segment", ".player-timedtext-text-container", ".dss-subtitle-renderer-cue",
    ".dss-subtitle-renderer-line", '[data-testid="cueBoxRowTextCue"]', ".atvwebplayersdk-captions-text",
    ".vjs-text-track-cue", ".shaka-text-container span",
  ];

  // hide the site's own subtitles in the picture (opacity only: the text stays readable for translation)
  const HIDE_SUBS_CSS = ".ytp-caption-window-container,.player-timedtext-text-container,.dss-subtitle-renderer-wrapper," +
    '.dss-subtitle-renderer-cue,[data-testid="cueBoxRowTextCue"],.atvwebplayersdk-captions-overlay,' +
    ".vjs-text-track-display,.shaka-text-container{opacity:0!important}" +
    "video::cue{color:transparent!important;background:transparent!important;text-shadow:none!important}";

  function webSubs(show) {
    let s = document.getElementById("dubthai-hide-subs");
    if (show) { if (s) s.remove(); return; }
    if (!s) {
      s = document.createElement("style");
      s.id = "dubthai-hide-subs";
      s.textContent = HIDE_SUBS_CSS;
      (document.head || document.documentElement).appendChild(s);
    }
  }

  function mainVideo() {
    let best = null, area = 0;
    for (const v of document.querySelectorAll("video")) {
      if (v.readyState < 2) continue;
      const r = v.getBoundingClientRect();
      const a = Math.max(0, Math.min(r.right, innerWidth) - Math.max(r.left, 0)) *
                Math.max(0, Math.min(r.bottom, innerHeight) - Math.max(r.top, 0));
      if (a > area) { area = a; best = v; }
    }
    return best;
  }

  function probe() {
    const v = mainVideo();
    const r = v ? v.getBoundingClientRect() : null;
    let cap = "";
    for (const s of CAPTION_SELECTORS) {
      const els = [...document.querySelectorAll(s)].filter((e) => e.getClientRects().length);
      if (els.length) {
        cap = els.map((e) => e.innerText).join(" ").replace(/\s+/g, " ").trim();
        if (cap) break;
      }
    }
    if (!cap && v) {
      for (const t of v.textTracks || []) {
        if (t.mode === "showing" && t.activeCues && t.activeCues.length) {
          cap = [...t.activeCues].map((c) => c.text || "").join(" ").replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim();
        }
      }
    }
    return {
      v: r ? [r.left, r.top, r.width, r.height] : null, playing: v ? !v.paused : false,
      stall: v ? (v.seeking || v.readyState < 3) : false,
      host: location.hostname, path: location.pathname, title: document.title, cap,
      imgsub: !!document.querySelector(".image-based-timed-text image, .image-based-timed-text img"),
      ow: outerWidth, oh: outerHeight, iw: innerWidth, ih: innerHeight, sx: screenX, sy: screenY,
      fs: !!document.fullscreenElement, vis: document.visibilityState,
      hs: !!document.getElementById("dubthai-hide-subs"),
    };
  }

  function run(cmd) {
    const v = mainVideo();
    if (cmd === "ytfix") return window.postMessage({ dubthai: "ytfix" }, "*");
    if (cmd === "subs0" || cmd === "subs1") return webSubs(cmd === "subs1");
    if (!v) return;
    if (cmd === "pause") v.pause();
    else if (cmd === "play") v.play().catch(() => {});
    else if (cmd === "toggle") (v.paused ? v.play() : v.pause());
    else if (cmd === "back") v.currentTime = Math.max(0, v.currentTime - 10);
    else if (cmd === "fwd") v.currentTime = v.currentTime + 10;
  }

  function send(msg) {
    return new Promise((resolve) => {
      try {
        chrome.runtime.sendMessage(msg, (r) => resolve(chrome.runtime.lastError ? null : r));
      } catch (e) { resolve(null); } // extension reloaded
    });
  }

  setInterval(async () => { // am I the tab being dubbed?
    const r = await send({ type: "amIActive" });
    const was = active;
    active = !!(r && r.active);
    if (was && !active) webSubs(true); // dubbing stopped: give the site its subtitles back
  }, 1000);

  setInterval(async () => {
    if (!active || busy) return;
    busy = true;
    const r = await send({ type: "probe", data: probe() });
    busy = false;
    if (r && r.commands) r.commands.forEach(run);
  }, 150);
})();
