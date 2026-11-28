// Runs in YouTube's own page context (the player API isn't reachable from a normal content script).
// YouTube quirk: the CC button shows ON but captions don't render until the captions module is (re)loaded.
window.addEventListener("message", (e) => {
  if (!e.data || e.data.dubthai !== "ytfix") return;
  const b = document.querySelector(".ytp-subtitles-button");
  const p = document.querySelector("#movie_player");
  if (!b || b.getAttribute("aria-pressed") !== "true" || !p || !p.loadModule) return;
  p.loadModule("captions");
  const t = p.getOption && p.getOption("captions", "track");
  if (t && t.languageCode) p.setOption("captions", "track", t);
});
