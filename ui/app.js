// DubThai window: talks to the Python controller through pywebview (window.pywebview.api).
const $ = (id) => document.getElementById(id);
const $$ = (sel) => [...document.querySelectorAll(sel)];
let api = null, S = {}, snap = {}, logTotal = 0, view = "home", fs = false;

const TITLES = { home: "ดูหนัง", watch: "กำลังพากย์", voice: "เสียงพากย์", settings: "ตั้งค่า", system: "ตรวจระบบ", log: "บันทึก" };
const SITES = [["Netflix", "https://www.netflix.com"], ["YouTube", "https://www.youtube.com"],
               ["Disney+", "https://www.disneyplus.com"], ["Prime Video", "https://www.primevideo.com"]];
// labels and help text come from info.js (the (i) next to each setting)
const SLIDERS = [
  ["strength", 0, 100, 5, "%", "100% = ขึ้นลงตามนักแสดงทุกจังหวะ, 0% = เสียงเรียบ"],
  ["smooth", 0, 100, 5, "%", "สูง = นุ่มไม่สะดุด, ต่ำ = ตามนักแสดงไว"],
  ["shift", -6, 6, 0.5, "", "+ แหลมขึ้น, − ทุ้มลง (หน่วยครึ่งเสียง)"],
  ["dynamics", 0, 100, 5, "%", "นักแสดงตะโกน เสียงพากย์ก็ดังขึ้น"],
  ["duck", 0, 60, 5, "%", "ใช้ตอนปิด 'ลบเสียงพูดภาษาเดิมออก'"],
];
const TOGGLES = [
  ["actor_voice", "น้ำเสียง อารมณ์ และเพศตรงกับนักแสดงแต่ละคน (เสียงคนจริงเท่านั้น)"],
  ["auto_gender", "ตัวละครชายได้เสียงชาย หญิงได้เสียงหญิง (เสียง Microsoft)"],
  ["remove_voice", "เหลือแต่เพลงและเสียงประกอบ ไม่มีเสียงภาษาเดิมซ้อน"],
  ["timbre", "แต่งเสียง Microsoft ให้คล้ายนักแสดง อาจฟังไม่ชัดบางประโยค"],
  ["thai_subs", "ตัวหนังสือสีเหลืองด้านบนภาพ (กด S ในจอหนังก็ได้)"],
  ["hide_web_subs", "ซ่อนซับ Netflix/YouTube ในภาพ ยังใช้แปลได้ตามปกติ"],
];
// each helper can be switched on/off to compare (saved in profiles; applies live)
const HELPERS = [
  ["pause_marks", "นักแสดงหยุดคิดตรงไหน เสียงพากย์ก็หยุดตรงนั้น"],
  ["pronounce", "ฉัน → ชั้น, ไหม → มั้ย, เขา → เค้า (เสียงคนจริง)"],
  ["speakers", "แต่ละตัวละครมีเสียงของตัวเอง เปลี่ยนคนพูดก็เปลี่ยนเสียง"],
  ["align", "ซับขึ้นก่อนหรือค้างนาน ก็ยังพากย์ตรงจังหวะปากนักแสดง"],
  ["eq", "ฟังเหมือนอยู่ในฉากเดียวกัน ลดเสียงแหลมแบบ AI"],
  ["best_of", "ให้ AI ฟังเลือกรอบที่อ่านถูกและชัดที่สุด"],
  ["lookahead", "แปลต่อเนื่องเป็นเรื่องเดียวกัน"],
];
const F5MODELS = [["v1", "V1 ธรรมชาติที่สุด"], ["v2", "V2 อ่านผิดน้อย"]];
const BUFFERS = [[0, "ไม่รอ"], [60, "1 นาที"], [120, "2 นาที (แนะนำ)"], [300, "5 นาที"]];
const LAYOUTS = [["emu", "จอรวมในหน้าต่างนี้"], ["separate", "จอดูหนังแยก"]];
const QUALITY = [["high", "คุณภาพสูงสุด"], ["fast", "เร็ว (ดีเลย์น้อย)"]];
const TRANSLATOR = [["auto", "อัตโนมัติ (แนะนำ)"], ["4bit", "ประหยัดการ์ดจอ"], ["full", "เต็มขนาด"]];
const CHECKS = { gpu: "การ์ดจอ", vdev: "ช่องเสียงสำหรับแยกเสียง Chrome", net: "อินเทอร์เน็ต (เสียง Microsoft)", models: "ไฟล์ AI (แปลภาษา / ฟังเสียง / สร้างเสียง)", chrome: "Google Chrome" };

// ------------------------------------------------------------------ helpers
function toast(text) {
  const t = $("toast"); t.textContent = text; t.classList.add("show");
  clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("show"), 2200);
}
function dialog(title, text, { input = null, ok = "ตกลง", cancel = true } = {}) {
  return new Promise((resolve) => {
    $("modalTitle").textContent = title; $("modalText").textContent = text || "";
    $("modalInput").hidden = input === null; $("modalInput").value = input || "";
    $("modalOk").textContent = ok; $("modalCancel").hidden = !cancel; $("modal").hidden = false;
    hideScreen(true);
    if (input !== null) setTimeout(() => $("modalInput").focus(), 50);
    const done = (v) => { $("modal").hidden = true; hideScreen(false); $("modalOk").onclick = $("modalCancel").onclick = null; resolve(v); };
    $("modalOk").onclick = () => done(input !== null ? $("modalInput").value : true);
    $("modalCancel").onclick = () => done(null);
  });
}
// a change heavier than this PC should run -> explain and ask first
async function allowHeavy(changes) {
  for (const [k, v] of Object.entries(changes)) {
    const why = window.dtHeavy && dtHeavy(snap.rec, k, v);
    if (why && !(await dialog("เกินค่าที่แนะนำสำหรับเครื่องนี้", why, { ok: "เปลี่ยนเลย", cancel: true }))) return false;
  }
  return true;
}
async function set(changes) {
  if (!(await allowHeavy(changes))) { renderAll(); return; }
  Object.assign(S, changes);
  S = await api.update(changes);
  renderAll();
}

// ------------------------------------------------------------------ navigation
function go(v) {
  view = v;
  $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === v));
  $$(".view").forEach((s) => s.classList.toggle("active", s.id === "view-" + v));
  $("viewTitle").textContent = TITLES[v];
  reportScreen();
}
$$(".nav-item").forEach((b) => b.addEventListener("click", () => go(b.dataset.view)));
$$("[data-goto]").forEach((b) => b.addEventListener("click", () => go(b.dataset.goto)));

// ------------------------------------------------------------------ renderers
function renderSites() {
  $("sites").innerHTML = "";
  for (const [name, url] of SITES) {
    const b = document.createElement("button");
    b.className = "chip" + (S.url === url ? " on" : ""); b.textContent = name;
    b.onclick = () => { $("url").value = url; set({ url }); };
    $("sites").append(b);
  }
}
function renderPresets() {
  $("presets").innerHTML = "";
  for (const p of window.PRESETS || []) {
    const b = document.createElement("button");
    b.className = "pick" + (S.preset === p.id ? " on" : "");
    b.innerHTML = `<b>${p.title}</b><span>${p.desc}</span>${p.best ? '<i class="tag">แนะนำ</i>' : ""}`;
    b.onclick = () => set({ preset: p.id });
    $("presets").append(b);
  }
}
let voiceList = [];
async function renderVoices() {
  voiceList = await api.voices(S.preset);
  const cur = S.voice || (voiceList[0] && voiceList[0].id);
  $("voices").innerHTML = "";
  for (const v of voiceList) {
    const b = document.createElement("button");
    b.className = "pick vcard" + (v.id === cur ? " on" : "");
    b.innerHTML = `<div class="avatar">${v.name[0].toUpperCase()}</div><div><b>${v.name}</b><small>${v.kind}</small></div>` +
                  (v.natural ? '<i class="badge">ธรรมชาติ</i>' : "");
    b.onclick = () => set({ voice: v.id });
    $("voices").append(b);
  }
  const q = voiceList.find((v) => v.id === cur) || voiceList[0];
  if (q) $("quickVoice").innerHTML = `<div class="avatar">${q.name[0].toUpperCase()}</div><div><b>${q.name}</b><small>${q.kind}${
    q.natural && S.actor_voice ? " • ตามอารมณ์นักแสดง" : ""}</small></div>`;
}
function sliderHTML(key, min, max, step, unit, hint) {
  return `<div class="slider"><div class="top"><span>${infoName(key, key)}${infoIcon(key)}</span><b data-val="${key}"></b></div>
    <input type="range" data-key="${key}" min="${min}" max="${max}" step="${step}"><small>${hint}</small></div>`;
}
function buildControls() {
  $$("[data-sliders]").forEach((box) => { box.innerHTML = SLIDERS.map((s) => sliderHTML(...s)).join(""); });
  const sw = ([k, h]) => `<label class="switch-row"><span><b>${infoName(k, k)}${infoIcon(k)}</b><small>${h}</small></span>
      <input type="checkbox" class="switch" data-key="${k}"></label>`;
  $$("[data-toggles]").forEach((box) => { box.innerHTML = TOGGLES.map(sw).join(""); });
  $$("[data-helpers]").forEach((box) => { box.innerHTML = HELPERS.map(sw).join(""); });
  $$('input[type=range][data-key]').forEach((el) => {
    let timer = null;
    el.addEventListener("input", () => {
      const k = el.dataset.key, v = Number(el.value);
      S[k] = v; paintSliders();
      clearTimeout(timer); timer = setTimeout(() => api.update({ [k]: v }), 120); // live while dragging
    });
  });
  $$('input.switch[data-key]').forEach((el) => el.addEventListener("change", () => set({ [el.dataset.key]: el.checked })));
}
function paintSliders() {
  for (const [k, min, max, , unit] of SLIDERS) {
    $$(`input[type=range][data-key="${k}"]`).forEach((el) => {
      if (document.activeElement !== el) el.value = S[k];
      el.style.setProperty("--p", `${(100 * (S[k] - min)) / (max - min)}%`);
    });
    $$(`[data-val="${k}"]`).forEach((el) => { el.textContent = k === "shift" ? `${S[k] > 0 ? "+" : ""}${S[k]}` : `${Math.round(S[k])}${unit}`; });
  }
  $$('input.switch[data-key]').forEach((el) => { el.checked = !!S[el.dataset.key]; });
}
function seg(id, options, key) {
  $(id).innerHTML = "";
  for (const [val, label] of options) {
    const b = document.createElement("button");
    b.textContent = label; b.className = String(S[key]) === String(val) ? "on" : "";
    b.onclick = () => set({ [key]: val });
    $(id).append(b);
  }
}
async function renderProfiles(list) {
  const sel = $("profileSel"), cur = S.profile || "";
  sel.innerHTML = '<option value="">— ไม่ได้เลือก —</option>' + list.map((n) => `<option>${n}</option>`).join("");
  sel.value = list.includes(cur) ? cur : "";
  $("profileDel").hidden = !sel.value;
}
function renderAll() {
  if (document.activeElement !== $("url")) $("url").value = S.url || "";
  renderSites(); renderPresets(); renderVoices(); paintSliders();
  seg("f5Seg", F5MODELS, "f5_model");
  seg("bufferSeg", BUFFERS, "buffer"); seg("layoutSeg", LAYOUTS, "layout"); seg("qualitySeg", QUALITY, "quality");
  seg("translatorSeg", TRANSLATOR, "translator");
  renderOpt();
  $("fullscreen").checked = !!S.fullscreen;
}

function renderOpt() {
  const r = snap.rec;
  if (!r) { $("optSummary").textContent = "ตรวจเครื่องไม่ได้"; return; }
  $("optSummary").textContent = r.summary;
  $("optTier").textContent = `ระดับเครื่อง: ${r.tier}`;
  const st = r.settings, yes = (b) => (b ? "เปิด" : "ปิด");
  const rows = [["เสียงพากย์", st.voice_kind === "f5" ? "เสียงคนจริง" : "เสียง Microsoft"],
    ["ให้เสียงพากย์เหมือนนักแสดงพูดเอง", yes(st.actor_voice)], ["สร้างเสียงหลายรอบ", yes(st.best_of)],
    ["ลบเสียงพูดภาษาเดิมออก", yes(st.remove_voice)], ["ขนาดตัวแปลภาษา", st.translator === "full" ? "เต็มขนาด" : "ประหยัดการ์ดจอ"],
    ["เน้นคุณภาพ หรือเน้นเร็ว", st.quality === "high" ? "คุณภาพสูงสุด" : "เร็ว"],
    ["เวลาเตรียมเสียง", `${st.buffer / 60} นาที (สูงสุด ${r.max_buffer / 60} นาที)`]];
  $("optList").innerHTML = rows.map(([k, v]) => `<span>${k}</span><b>${v}</b>`).join("");
  $("optState").textContent = S.optimized_for ? "ตั้งค่าให้เหมาะกับเครื่องนี้แล้ว" : "";
}

// ------------------------------------------------------------------ live state
function renderState() {
  const s = snap, running = s.running;
  $("startBtn").disabled = running;
  $("navWatch").hidden = !(running && s.embedded);
  $("miniStatus").textContent = running ? (s.started ? "กำลังพากย์" : "กำลังเตรียม") : "พร้อม";
  $("miniPulse").classList.toggle("live", running);
  $("livePulse").classList.toggle("live", running && s.started && !s.paused);
  $("status").textContent = s.status;
  $("progress").style.width = `${s.progress}%`;
  $("pauseBtn").textContent = s.paused ? "▶ เล่นต่อ" : "⏸ หยุดชั่วคราว";
  renderStatusPop();
  // movie screen message (the movie itself is a separate window placed over #screen)
  $("screenMsg").style.display = running && s.started ? "none" : "";
  $("screenTitle").textContent = running ? (s.progress >= 100 ? "พร้อมแล้ว" : "กำลังเตรียมระบบ") : "หยุดแล้ว";
  $("screenSub").textContent = running ? s.status : "กดเริ่มดูจากหน้า 'ดูหนัง'";
  // checks
  const bad = Object.values(s.checks || {}).some((c) => c.ok === false);
  $("sysDot").classList.toggle("bad", bad);
  $("checks").innerHTML = Object.entries(CHECKS).map(([k, label]) => {
    const c = (s.checks || {})[k] || { ok: null, text: "รอตรวจ" };
    const cls = c.ok === true ? "ok" : c.ok === false ? "bad" : "wait";
    const icon = c.ok === true ? "✓" : c.ok === false ? "!" : "…";
    const fix = c.fix && c.ok === false ? `<button class="ghost" data-fix="${c.fix[1]}">${c.fix[0]}</button>` : "";
    return `<div class="check"><div class="ico ${cls}">${icon}</div><div><b>${label}</b><small>${c.text}</small></div>${fix}</div>`;
  }).join("");
  $$("[data-fix]").forEach((b) => (b.onclick = () => fixAction(b.dataset.fix)));
  $("dlText").textContent = s.download && s.download.text ? "ดาวน์โหลดโมเดล: " + s.download.text : "";
  // log
  if (s.log && s.log.length) {
    const pre = $("log"), atEnd = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 30;
    pre.textContent += s.log.join("\n") + "\n";
    if (pre.textContent.length > 200000) pre.textContent = pre.textContent.slice(-150000);
    if (atEnd) pre.scrollTop = pre.scrollHeight;
  }
  logTotal = s.log_total;
}
// ------------------------------------------------------------------ status window (bottom of the left bar)
function renderStatusPop() {
  const s = snap, e = s.engine || {}, running = s.running;
  $("popPulse").classList.toggle("live", !!(running && s.started && !s.paused));
  $("popStatus").textContent = s.status || "พร้อม";
  $("popProgress").style.width = `${running ? s.progress : 0}%`;
  if ($("statusPop").hidden) return;
  const num = (v) => (v === undefined || v === "" || v === "None" ? null : Number(v));
  const delay = num(e.delay), lat = num(e.latency), left = num(e.buffer_left);
  const voice = (voiceList.find((v) => v.id === (S.voice || (voiceList[0] && voiceList[0].id))) || {}).name || "–";
  const rows = [];
  const row = (k, v, cls = "") => rows.push(`<span>${k}</span><b class="${cls}">${v}</b>`);
  row("โปรแกรมพากย์", running ? (s.mode === "extension" ? "ทำงาน (Extension)" : "ทำงาน") : "ปิดอยู่", running ? "ok" : "");
  if (running) {
    row("การเล่น", e.paused === "1" ? "หยุดชั่วคราว" : e.started === "1" ? "กำลังเล่น" : "รอเลือกเรื่อง");
    row("ภาพจาก Chrome", e.drm_black === "1" ? "ภาพดำ (DRM)" : e.video === "1" ? "ปกติ" : "ไม่พบวิดีโอ",
        e.drm_black === "1" || e.video !== "1" ? "warn" : "ok");
    if (delay !== null) row("ดีเลย์ภาพ", `${delay.toFixed(0)} วิ${e.auto === "1" ? " (อัตโนมัติ)" : ""}`);
    if (left) row("หนังเริ่มในอีก", `${left.toFixed(0)} วิ`);
    if (lat !== null) {
      const late = delay !== null && lat > delay;
      row("เตรียมเสียง/ประโยค", `${lat.toFixed(1)} วิ`, late ? "bad" : "ok");
      if (late) rows.push('<div class="note">ช้ากว่าดีเลย์ภาพ: บางประโยคอาจพากย์ไม่ทัน ลองเพิ่มเวลาเตรียมล่วงหน้า หรือปิดตัวช่วยบางอย่าง</div>');
    }
    row("พากย์แล้ว", `${e.played || 0} ประโยค`);
    row("เตรียมไว้", `${e.ready || 0} ประโยค`);
  }
  row("เสียงพากย์", voice);
  row("จูน / โทน", `${Math.round(S.strength ?? 0)}% / ${S.shift > 0 ? "+" : ""}${S.shift ?? 0}`);
  row("ชุดการตั้งค่า", S.profile || "–");
  $("popStats").innerHTML = rows.join("");
}
function setStatusOpen(open) {
  $("statusPop").hidden = !open;
  if (open && document.body.classList.contains("nav-min")) setNavMin(false); // needs the room
  localStorage.setItem("statusOpen", open ? "1" : "");
  renderStatusPop();
}
function setNavMin(min) {
  document.body.classList.toggle("nav-min", min);
  if (min && !$("statusPop").hidden) $("statusPop").hidden = true;
  localStorage.setItem("navMin", min ? "1" : "");
  setTimeout(reportScreen, 220);
}
function setPanelMin(min) {
  $$(".watch").forEach((w) => w.classList.toggle("min", min));
  localStorage.setItem("panelMin", min ? "1" : "");
  setTimeout(reportScreen, 220);
}
$("navToggle").addEventListener("click", () => setNavMin(!document.body.classList.contains("nav-min")));
$("panelClose").addEventListener("click", () => setPanelMin(true));
$("panelOpen").addEventListener("click", () => setPanelMin(false));
const toggleStatus = () => setStatusOpen($("statusPop").hidden);
$("statusBtn").addEventListener("click", toggleStatus);
$("railStatus").addEventListener("click", toggleStatus);
$("miniBtn").addEventListener("click", toggleStatus);
$("statusClose").addEventListener("click", () => setStatusOpen(false));
$("railPause").addEventListener("click", () => api.pause());
$("railFs").addEventListener("click", () => setFullscreen(true));
setNavMin(localStorage.getItem("navMin") === "1");
setPanelMin(localStorage.getItem("panelMin") === "1");
if (localStorage.getItem("statusOpen") === "1") $("statusPop").hidden = false;

async function fixAction(a) {
  if (a === "download") {
    const ok = await dialog("ดาวน์โหลดโมเดล AI", "ต้องดาวน์โหลดโมเดล AI ครั้งแรก รวมประมาณ 12 GB\nอาจใช้เวลา 10-60 นาที ขึ้นกับความเร็วเน็ต", { ok: "เริ่มดาวน์โหลด" });
    if (!ok) return;
  }
  api.fix(a);
}
let lastRunning = false;
async function poll() {
  try {
    snap = await api.state(logTotal);
    renderState();
    if (snap.running && !lastRunning && snap.embedded) go("watch");
    if (!snap.running && lastRunning) { if (view === "watch") go("home"); setFullscreen(false); }
    lastRunning = snap.running;
    if (snap.rec && !window._recShown) { window._recShown = true; renderOpt(); }
    if (JSON.stringify(snap.profiles) !== JSON.stringify(window._profiles)) { window._profiles = snap.profiles; renderProfiles(snap.profiles); }
    for (const [title, msg] of snap.alerts || []) await dialog(title, msg, { cancel: false });
  } catch (e) { /* window closing */ }
  setTimeout(poll, 300);
}

// ------------------------------------------------------------------ the movie area (native window over #screen)
let screenHidden = false;
function hideScreen(h) { screenHidden = h; reportScreen(); }
function reportScreen() {
  if (!api) return;
  const r = $("screen").getBoundingClientRect(), d = window.devicePixelRatio || 1;
  const show = view === "watch" && !screenHidden && r.width > 10;
  api.viewport(show ? Math.round(r.left * d) : 0, show ? Math.round(r.top * d) : 0,
               show ? Math.round(r.width * d) : 0, show ? Math.round(r.height * d) : 0);
}
new ResizeObserver(reportScreen).observe($("screen"));
window.addEventListener("resize", reportScreen);
function setFullscreen(on) {
  if (fs === on) return;
  fs = on; document.body.classList.toggle("fs", on); api.fullscreen(on);
  setTimeout(reportScreen, 150); setTimeout(reportScreen, 500);
}
window.setFullscreen = setFullscreen; // called by Python when the movie is double-clicked
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && fs) setFullscreen(false); });

// ------------------------------------------------------------------ actions
$("url").addEventListener("change", () => set({ url: $("url").value.trim() }));
$("startBtn").addEventListener("click", async () => {
  await api.update({ url: $("url").value.trim() });
  const r = await api.start();
  if (!r.ok) dialog("เริ่มไม่ได้", r.message, { cancel: false });
  else toast("กำลังเริ่ม... เลือกเรื่องใน Chrome ที่เปิดขึ้นมา");
});
$("stopBtn").addEventListener("click", () => api.stop());
$("pauseBtn").addEventListener("click", () => api.pause());
$("newBtn").addEventListener("click", () => { setFullscreen(false); api.new_title(); toast("เลือกเรื่องใหม่ใน Chrome แล้วกดเล่น"); });
$("chromeBtn").addEventListener("click", () => api.toggle_browser());
$("fsBtn").addEventListener("click", () => setFullscreen(true));
$("fullscreen").addEventListener("change", () => set({ fullscreen: $("fullscreen").checked }));
$("extBtn").onclick = $("extBtn2").onclick = async () => {
  await dialog("ติดตั้ง Chrome Extension (ครั้งเดียว)",
    "1. Chrome จะเปิดหน้า chrome://extensions\n2. เปิดสวิตช์ Developer mode มุมขวาบน\n3. กด Load unpacked แล้วเลือกโฟลเดอร์ chrome_extension ที่เปิดให้\n" +
    "4. กดไอคอนจิ๊กซอว์ แล้วปักหมุด DubThai\n\nใช้งาน: เปิดหน้าหนัง > กดไอคอน DubThai > กด 'พากย์แท็บนี้'", { cancel: false, ok: "เปิดเลย" });
  api.install_extension();
};
$("fixAudio").onclick = async () => { await api.fix_audio(); toast("คืนค่าเสียงของ Chrome แล้ว"); };
$("recheck").onclick = () => api.fix("recheck");
$("setupBtn").onclick = () => { api.fix("setup"); toast("เปิดหน้าต่างติดตั้งแล้ว"); };
$("optimizeBtn").onclick = $("optimizeBtn2").onclick = $("optimizeBtn3").onclick = async () => {
  const r = await api.optimize();  // the program then shows what it set (alert)
  if (r && r.ok) { S = r.settings; renderAll(); renderProfiles(window._profiles || []); }
};
$("voicesFolder").onclick = () => api.open_folder("voices");
$("profileSel").addEventListener("change", async () => {
  const name = $("profileSel").value;
  if (!name) { await api.update({ profile: "" }); return; }
  const r = await api.load_profile(name);
  if (r.ok) { S = r.settings; renderAll(); toast(`ใช้ชุด "${name}" แล้ว`); }
  $("profileDel").hidden = !name;
});
$("profileSave").addEventListener("click", async () => {
  const name = await dialog("บันทึกชุดการตั้งค่า", "ตั้งชื่อชุดนี้ เช่น \"หนังแอคชั่น\" หรือ \"การ์ตูน\" (ชื่อเดิม = บันทึกทับ)",
                            { input: S.profile || "", ok: "บันทึก" });
  if (!name) return;
  const r = await api.save_profile(name);
  if (!r.ok) return dialog("บันทึกไม่ได้", r.message, { cancel: false });
  S.profile = name; window._profiles = r.profiles; renderProfiles(r.profiles); toast(`บันทึกชุด "${name}" แล้ว`);
});
$("profileDel").addEventListener("click", async () => {
  const name = $("profileSel").value;
  if (!name || !(await dialog("ลบชุดการตั้งค่า", `ลบชุด "${name}" ใช่ไหม`, { ok: "ลบ" }))) return;
  const r = await api.delete_profile(name);
  S.profile = ""; window._profiles = r.profiles; renderProfiles(r.profiles);
});

// ------------------------------------------------------------------ start
window.addEventListener("pywebviewready", async () => {
  api = window.pywebview.api;
  const init = await api.init();
  window.PRESETS = init.presets; S = init.settings;
  buildControls(); renderAll(); renderProfiles(init.profiles); window._profiles = init.profiles;
  poll();
});
