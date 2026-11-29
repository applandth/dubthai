"""Pictures of the app for the README / posts: the real UI (ui/) with demo data, rendered by headless Chrome
(nothing is shown on screen). The movie area gets a frame of samples/test_en.mp4 with the Thai subtitle drawn by
the real player code. Output: docs/screenshots/*.png
Run: .venv\\Scripts\\python tools\\make_screenshots.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "docs", "screenshots")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

SETTINGS = {"url": "https://www.netflix.com", "preset": "sub_en_th", "voice": "f5:a", "strength": 100, "shift": 0,
            "smooth": 50, "dynamics": 70, "duck": 20, "buffer": 120, "layout": "emu", "quality": "high",
            "f5_model": "v1", "profile": "หนังแอคชั่น", "actor_voice": True, "thai_subs": True, "remove_voice": True,
            "auto_gender": True, "pause_marks": True, "pronounce": True, "speakers": True, "align": True, "eq": True,
            "best_of": True, "lookahead": True, "translator": "auto",
            "optimized_for": "NVIDIA GeForce RTX 4070 Ti 12 GB • แรม 16 GB • ซีพียู 12 เธรด"}


def movie_frame(path):
    from dubthai.player import ThaiSubtitle

    cap = cv2.VideoCapture(os.path.join(ROOT, "samples", "test_en.mp4"))
    cap.set(cv2.CAP_PROP_POS_MSEC, 2500)
    ok, img = cap.read()
    cap.release()
    img = cv2.resize(img, (1280, 720))
    ThaiSubtitle().draw(img, "เฮ้ รายงานสำหรับการประชุมพรุ่งนี้เสร็จแล้วป่ะ")
    cv2.imwrite(path, img)


def main():
    from dubthai import optimize
    from dubthai.controller import PRESETS

    os.makedirs(OUT, exist_ok=True)
    work = tempfile.mkdtemp(prefix="dubthai_shots_")
    for f in os.listdir(os.path.join(ROOT, "ui")):
        shutil.copy(os.path.join(ROOT, "ui", f), work)
    movie_frame(os.path.join(work, "movie.jpg"))
    rec = optimize.recommend({"gpu": "NVIDIA GeForce RTX 4070 Ti", "vram": 12, "ram": 16, "cpu": 12})
    presets = [{k: v for k, v in p.items() if k != "run"} for p in PRESETS]
    html = open(os.path.join(ROOT, "ui", "index.html"), encoding="utf-8").read()
    checks = {"gpu": {"ok": True, "text": "NVIDIA GeForce RTX 4070 Ti, 12282 MiB"},
              "vdev": {"ok": True, "text": "Steam Streaming Speakers"}, "net": {"ok": True, "text": "เชื่อมต่อได้"},
              "models": {"ok": True, "text": "ครบ 5/5"}, "chrome": {"ok": True, "text": "พร้อม"}}

    def page(name, view, script="", running=True):
        state = {"running": running, "mode": "app", "status": "กำลังพากย์ • พากย์ไปแล้ว 12 ประโยค", "progress": 100,
                 "started": True, "paused": False, "embedded": True, "rec": rec, "checks": checks,
                 "engine": {"delay": "120.0", "auto": "0", "latency": "24.6", "played": "12", "ready": "15",
                            "started": "1", "paused": "0", "video": "1", "drm_black": "0", "buffer_left": "0"},
                 "alerts": [], "download": {}, "log": [], "log_total": 0, "profiles": ["หนังแอคชั่น", "การ์ตูน"]}
        stub = f"""<script>
localStorage.clear(); {script.get('pre', '') if isinstance(script, dict) else ''}
const SETTINGS = {json.dumps(SETTINGS, ensure_ascii=False)};
window.pywebview = {{ api: {{
  init: async () => ({{ presets: {json.dumps(presets, ensure_ascii=False)}, settings: SETTINGS, profiles: ["หนังแอคชั่น", "การ์ตูน"] }}),
  state: async () => ({json.dumps(state, ensure_ascii=False)}),
  update: async (c) => Object.assign(SETTINGS, c),
  voices: async () => [{{ id: "f5:a", name: "ชายวัยทำงาน", kind: "เสียงคนจริง", natural: true }},
                       {{ id: "f5:b", name: "หญิงสาว", kind: "เสียงคนจริง", natural: true }},
                       {{ id: "th-TH-NiwatNeural", name: "นิวัฒน์", kind: "Microsoft • ชาย", natural: false }},
                       {{ id: "th-TH-PremwadeeNeural", name: "เปรมวดี", kind: "Microsoft • หญิง", natural: false }}],
  viewport: () => {{}}, pause: () => {{}}, fullscreen: () => {{}} }} }};
window.addEventListener("load", () => setTimeout(() => window.dispatchEvent(new Event("pywebviewready")), 50));
</script>"""
        after = f"""<style>.view{{animation:none!important}} #screen{{background:#000 url(movie.jpg) center/contain no-repeat}}
#screenMsg{{display:none!important}}</style>
<script>window.addEventListener("load", () => setTimeout(() => {{ go("{view}"); {script.get('post', '') if isinstance(script, dict) else script} }}, 800));</script>"""
        h = html.replace('<script src="info.js"></script>', stub + '<script src="info.js"></script>')
        h = h.replace("</body>", after + "</body>")
        p = os.path.join(work, f"{name}.html")
        open(p, "w", encoding="utf-8").write(h)
        out = os.path.join(OUT, f"{name}.png")
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={os.path.join(work, 'prof_' + name)}",
                        "--window-size=1440,900", "--hide-scrollbars", "--virtual-time-budget=4000",
                        f"--screenshot={out}", "file:///" + p.replace("\\", "/")], capture_output=True, timeout=60)
        print("wrote", out)

    hover = """const el=[...document.querySelectorAll('.info[data-info="%s"]')].find(e=>e.offsetParent);
const r=el.getBoundingClientRect(); const o={bubbles:true,clientX:r.left+8,clientY:r.top+8};
el.dispatchEvent(new MouseEvent("mouseover",o)); document.dispatchEvent(new MouseEvent("mousemove",o));"""
    page("watch", "watch", {"post": "setStatusOpen(true);"})
    page("home", "home", running=False)
    page("voice", "voice", {"post": "setTimeout(()=>{" + hover % "actor_voice" + "},300)"})
    page("settings", "settings", running=False)
    if "--keep" not in sys.argv:
        shutil.rmtree(work, ignore_errors=True)
    else:
        print("work dir", work)


if __name__ == "__main__":
    main()
