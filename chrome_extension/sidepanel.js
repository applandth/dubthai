// DubThai side panel: settings beside the page. Talks to the DubThai app on this PC through background.js.
const PRESETS = [
  ["sub_en_th", "ซับอังกฤษ → พากย์ไทย (แนะนำ)"],
  ["asr_en_th", "เสียงอังกฤษ → พากย์ไทย (ไม่มีซับ)"],
  ["sub_th_th", "ซับไทย → อ่านออกเสียงไทย"],
  ["sub_th_en", "ซับไทย → พากย์อังกฤษ"],
  ["asr_th_en", "เสียงไทย → พากย์อังกฤษ"],
];
const VOICES = {
  th: [["th-TH-NiwatNeural", "นิวัฒน์ (ชาย)"], ["th-TH-PremwadeeNeural", "เปรมวดี (หญิง)"],
       ["en-US-AvaMultilingualNeural", "เอวา (หญิง)"], ["en-US-AndrewMultilingualNeural", "แอนดรูว์ (ชาย)"]],
  en: [["en-US-JennyNeural", "Jenny (หญิง)"], ["en-US-GuyNeural", "Guy (ชาย)"],
       ["en-US-AvaNeural", "Ava (หญิง)"], ["en-US-AndrewNeural", "Andrew (ชาย)"]],
};
const $ = (id) => document.getElementById(id);
let settings = { strength: 100, smooth: 50, shift: 0, dynamics: 70, duck: 20, timbre: false, remove_voice: true,
                 preset: "sub_en_th", buffer: 120, voice: "" };
let running = false;
let paused = false;

function agent(path, method = "GET", body = null) {
  return new Promise((resolve) => {
    chrome.runtime.sendMessage({ type: "agent", path, method, body }, (r) =>
      resolve(chrome.runtime.lastError || !r || r.error ? null : r));
  });
}

function outLang() { return settings.preset.endsWith("_en") ? "en" : "th"; }

let f5Voices = [];  // natural voices (F5-TTS voice clone) installed in the DubThai program

function fillVoices() {
  const sel = $("voice");
  sel.innerHTML = "";
  const list = outLang() === "th" ? f5Voices.map((n) => [`f5:${n}`, `${n} (เสียงคนจริง ธรรมชาติ)`]) : [];
  for (const [id, label] of list.concat(VOICES[outLang()])) sel.add(new Option(label, id));
  if ([...sel.options].some((o) => o.value === settings.voice)) sel.value = settings.voice;
  settings.voice = sel.value;
}

function save() { chrome.storage.local.set({ settings }); }

function sliderText(el, v) {
  const unit = el.dataset.unit;
  el.querySelector("b").textContent = el.dataset.key === "shift" ? `${v > 0 ? "+" : ""}${v} ครึ่งเสียง` : `${v}${unit}`;
}

function liveValue(key, v) {  // what the engine expects
  return key === "shift" ? v : v / 100;
}

async function init() {
  const stored = await chrome.storage.local.get(["settings"]);
  Object.assign(settings, stored.settings || {});
  for (const [k, label] of PRESETS) $("preset").add(new Option(label, k));
  $("preset").value = settings.preset;
  $("buffer").value = String(settings.buffer);
  fillVoices();
  $("timbre").checked = !!settings.timbre;
  $("removeVoice").checked = settings.remove_voice !== false;
  $("removeVoice").addEventListener("change", () => {
    settings.remove_voice = $("removeVoice").checked; save();
    if (running) agent("/cmd", "POST", { cmd: `set removevoice ${settings.remove_voice ? 1 : 0}` });
  });
  document.querySelectorAll(".slider").forEach((el) => {
    const input = el.querySelector("input");
    Object.assign(input, { min: el.dataset.min, max: el.dataset.max, step: el.dataset.step });
    input.value = settings[el.dataset.key];
    sliderText(el, Number(input.value));
    let last = 0, timer = null;
    const send = () => {  // live while dragging (at most ~7x per second), so you hear each change right away
      last = Date.now(); timer = null;
      settings[el.dataset.key] = Number(input.value);
      if (running) agent("/cmd", "POST", { cmd: `set ${el.dataset.key} ${liveValue(el.dataset.key, Number(input.value))}` });
    };
    input.addEventListener("input", () => {
      sliderText(el, Number(input.value));
      if (Date.now() - last > 150) send();
      else if (!timer) timer = setTimeout(send, 150);
    });
    input.addEventListener("change", () => { send(); save(); });
  });
  $("preset").addEventListener("change", () => { settings.preset = $("preset").value; fillVoices(); save(); });
  $("buffer").addEventListener("change", () => { settings.buffer = Number($("buffer").value); save(); });
  $("voice").addEventListener("change", () => { settings.voice = $("voice").value; save(); });
  $("timbre").addEventListener("change", () => {
    settings.timbre = $("timbre").checked; save();
    if (running) agent("/cmd", "POST", { cmd: `set timbre ${settings.timbre ? 1 : 0}` });
  });
  $("start").addEventListener("click", start);
  $("stop").addEventListener("click", () => agent("/stop", "POST", {}));
  $("pause").addEventListener("click", () => agent("/cmd", "POST", { cmd: "pause" }));
  $("newTitle").addEventListener("click", () => agent("/newtitle", "POST", {}));
  $("retry").addEventListener("click", refresh);
  const report = () => chrome.runtime.sendMessage({ type: "panelWidth", width: window.innerWidth });
  window.addEventListener("resize", report);
  report();
  refresh();
  setInterval(refresh, 1000);
}

async function start() {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (!tab) return;
  await chrome.runtime.sendMessage({ type: "setActiveTab", tabId: tab.id });
  $("start").disabled = true;
  const r = await agent("/start", "POST", { mode: "extension", ...settings });
  if (!r || !r.ok) {
    $("start").disabled = false;
    alert(r && r.message ? r.message : "เริ่มไม่ได้ - ตรวจว่าเปิดโปรแกรม DubThai อยู่");
  }
}

async function refresh() {
  const st = await agent("/state");
  $("offline").hidden = !!st;
  $("online").hidden = !st;
  if (!st) return;
  const f5 = st.f5_voices || [];
  if (f5.join() !== f5Voices.join()) { f5Voices = f5; fillVoices(); }
  running = st.running;
  $("runCard").hidden = !running;
  $("setupCard").hidden = running;
  $("start").disabled = running;
  $("status").textContent = st.status || "";
  $("progress").style.width = `${Math.max(0, Math.min(100, st.progress || 0))}%`;
  paused = !!(st.engine && st.engine.paused === "1");
  $("pause").textContent = paused ? "▶ เล่นต่อ" : "⏸ หยุดชั่วคราว";
}

init();
