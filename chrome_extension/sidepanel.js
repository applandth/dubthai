// DubThai side panel: settings beside the page. Talks to the DubThai app on this PC through background.js.
const PRESETS = [
  ["sub_en_th", "หนังอังกฤษ มีซับ → พากย์ไทย"],
  ["asr_en_th", "หนังอังกฤษ ไม่มีซับ → พากย์ไทย"],
  ["sub_th_th", "หนังภาษาอื่น มีซับไทย → พากย์ไทย"],
  ["sub_th_en", "หนังไทย มีซับไทย → พากย์อังกฤษ"],
  ["asr_th_en", "หนังไทย ไม่มีซับ → พากย์อังกฤษ"],
];
const VOICES = {
  th: [["th-TH-NiwatNeural", "นิวัฒน์ (ชาย)"], ["th-TH-PremwadeeNeural", "เปรมวดี (หญิง)"],
       ["en-US-AvaMultilingualNeural", "เอวา (หญิง)"], ["en-US-AndrewMultilingualNeural", "แอนดรูว์ (ชาย)"]],
  en: [["en-US-JennyNeural", "Jenny (หญิง)"], ["en-US-GuyNeural", "Guy (ชาย)"],
       ["en-US-AvaNeural", "Ava (หญิง)"], ["en-US-AndrewNeural", "Andrew (ชาย)"]],
};
const $ = (id) => document.getElementById(id);
const HELPERS = ["pause_marks", "pronounce", "speakers", "align", "eq", "best_of", "lookahead", "auto_gender"]
  .map((k) => [k, window.infoName ? infoName(k, k) : k]);
let settings = { strength: 100, smooth: 50, shift: 0, dynamics: 70, duck: 20, timbre: false, remove_voice: true, actor_voice: true, f5_model: "v1",
                 thai_subs: true, hide_web_subs: false,
                 pause_marks: true, pronounce: true, speakers: true, align: true, eq: true, best_of: true,
                 lookahead: true, auto_gender: true,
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
  $("helpers").innerHTML = HELPERS.map(([k, l]) =>
    `<label class="check"><input type="checkbox" data-helper="${k}"> ${l}${infoIcon(k)}</label>`).join("");
  document.querySelectorAll("[data-helper]").forEach((el) => {
    el.checked = settings[el.dataset.helper] !== false;
    el.addEventListener("change", () => {
      if (!okHeavy(el.dataset.helper, el.checked)) { el.checked = !el.checked; return; }
      settings[el.dataset.helper] = el.checked; save();
      agent("/settings", "POST", { [el.dataset.helper]: el.checked });  // applies live while dubbing
    });
  });
  $("f5model").value = settings.f5_model || "v1";
  $("f5model").addEventListener("change", () => {
    settings.f5_model = $("f5model").value; save(); agent("/settings", "POST", { f5_model: settings.f5_model });
  });
  $("actorVoice").checked = settings.actor_voice !== false;
  $("actorVoice").addEventListener("change", () => {
    if (!okHeavy("actor_voice", $("actorVoice").checked)) { $("actorVoice").checked = !$("actorVoice").checked; return; }
    settings.actor_voice = $("actorVoice").checked; save();
    if (running) agent("/cmd", "POST", { cmd: `set actorvoice ${settings.actor_voice ? 1 : 0}` });
  });
  $("profile").addEventListener("change", async () => {
    const name = $("profile").value;
    if (!name) return;
    const r = await agent("/profile/load", "POST", { name });
    if (r && r.ok) { applyAppSettings(r.settings); }
  });
  $("profileSave").addEventListener("click", async () => {
    const name = prompt("ตั้งชื่อชุดการตั้งค่า (ชื่อเดิม = บันทึกทับ)", $("profile").value || "");
    if (!name) return;
    await agent("/settings", "POST", appSettings());
    await agent("/profile/save", "POST", { name });
    lastProfiles = ""; refresh();
  });
  $("thaiSubs").checked = settings.thai_subs !== false;
  $("hideWebSubs").checked = !!settings.hide_web_subs;
  for (const [id, key] of [["thaiSubs", "thai_subs"], ["hideWebSubs", "hide_web_subs"]]) {
    $(id).addEventListener("change", () => {
      settings[key] = $(id).checked; save();
      agent("/settings", "POST", { [key]: settings[key] });  // applies live while dubbing
    });
  }
  $("removeVoice").checked = settings.remove_voice !== false;
  $("removeVoice").addEventListener("change", () => {
    if (!okHeavy("remove_voice", $("removeVoice").checked)) { $("removeVoice").checked = !$("removeVoice").checked; return; }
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
  $("buffer").addEventListener("change", () => {
    if (!okHeavy("buffer", Number($("buffer").value))) { $("buffer").value = String(settings.buffer); return; }
    settings.buffer = Number($("buffer").value); save();
  });
  $("voice").addEventListener("change", () => {
    if (!okHeavy("voice", $("voice").value)) { $("voice").value = settings.voice; return; }
    settings.voice = $("voice").value; save();
  });
  $("timbre").addEventListener("change", () => {
    if (!okHeavy("timbre", $("timbre").checked)) { $("timbre").checked = !$("timbre").checked; return; }
    settings.timbre = $("timbre").checked; save();
    if (running) agent("/cmd", "POST", { cmd: `set timbre ${settings.timbre ? 1 : 0}` });
  });
  $("start").addEventListener("click", start);
  $("optimize").addEventListener("click", async () => {
    const r = await agent("/optimize", "POST", {});
    if (r && r.ok) {
      applyAppSettings(r.settings);
      alert("ใช้ค่าที่แนะนำสำหรับเครื่องนี้แล้ว" + (rec ? `\n${rec.summary}` : "") +
            "\n\nถ้าปรับให้หนักกว่านี้ จะมีหน้าต่างเตือนก่อนทุกครั้ง");
    }
  });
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

let lastProfiles = "";

function appSettings() {  // this panel's settings in the program's units
  const out = { preset: settings.preset, buffer: settings.buffer, voice: settings.voice, strength: settings.strength,
           smooth: settings.smooth, shift: settings.shift, dynamics: settings.dynamics, duck: settings.duck,
           timbre: settings.timbre, remove_voice: settings.remove_voice, actor_voice: settings.actor_voice,
           f5_model: settings.f5_model, thai_subs: settings.thai_subs !== false,
           hide_web_subs: !!settings.hide_web_subs };
  for (const [k] of HELPERS) out[k] = settings[k] !== false;
  return out;
}

function applyAppSettings(a) {  // a profile chosen here or in the program -> show it here too
  for (const k of Object.keys(appSettings())) if (a[k] !== undefined && a[k] !== "") settings[k] = a[k];
  save();
  $("preset").value = settings.preset; $("buffer").value = String(settings.buffer); fillVoices();
  $("timbre").checked = !!settings.timbre; $("removeVoice").checked = !!settings.remove_voice;
  $("actorVoice").checked = !!settings.actor_voice;
  $("thaiSubs").checked = settings.thai_subs !== false; $("hideWebSubs").checked = !!settings.hide_web_subs;
  document.querySelectorAll("[data-helper]").forEach((el) => { el.checked = settings[el.dataset.helper] !== false; });
  $("f5model").value = settings.f5_model || "v1";
  document.querySelectorAll(".slider").forEach((el) => {
    const input = el.querySelector("input"); input.value = settings[el.dataset.key]; sliderText(el, Number(input.value));
  });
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

let rec = null;  // settings recommended for this PC (from the program)
function okHeavy(key, val) {  // a change heavier than this PC should run -> ask first
  const why = window.dtHeavy && dtHeavy(rec, key, val);
  return !why || confirm(why + "\n\nกด OK เพื่อเปลี่ยน, Cancel เพื่อไม่เปลี่ยน");
}

async function refresh() {
  const st = await agent("/state");
  $("offline").hidden = !!st;
  $("online").hidden = !st;
  if (!st) return;
  rec = st.rec || rec;
  if (rec) $("optInfo").textContent = `เครื่องนี้: ${rec.summary} (ระดับ ${rec.tier})`;
  const profiles = st.profiles || [];
  if (profiles.join() !== lastProfiles) {
    lastProfiles = profiles.join();
    $("profile").innerHTML = '<option value="">— ไม่ได้เลือก —</option>' + profiles.map((n) => `<option>${n}</option>`).join("");
    $("profile").value = (st.settings && st.settings.profile) || "";
  }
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
