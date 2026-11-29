"""Does the voice say the lines right? F5 speaks each dub line twice as written and twice as spelled out by step 4
(dubthai/thai_reading.py). Whisper listens; the closer what it hears is to the correct line, the better
(character error rate, lower = better). Uses the graphics card (~3 minutes).
Run: .venv\\Scripts\\python tools\\check_reading.py"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.stdout.reconfigure(encoding="utf-8")

LINES = [  # everyday dub lines (several from real runs) + words that are not read as spelled
    "ยืนอยู่ตรงนี้เดี๋ยวนี้ ไม่งั้นจะยิงทันที", "เราทุกคนนอนหลับสบายขึ้น รู้ว่าเขาไม่โผล่มาบนถนนแล้ว",
    "พวกคุณคืออสูรกาย", "ฉันเชื่อว่าฉันสมควรจะได้มัน", "สะดวกดีนะที่เธอไม่ต้องเลือกข้างระหว่างพวกเขา",
    "ใครจะเป็นคนตัดสินใจสุดท้ายสำหรับรางวัลที่คุณอยากได้", "ฉันจะทำทุกอย่างเท่าที่ทำได้", "คุณอยากดื่มน้ำไหม",
    "กลับไปนอนต่อเถอะ", "สวัสดีครับ ยินดีที่ได้รู้จัก", "พวกนั้นคือกบฏ", "เธอเป็นภรรยาของฉัน",
    "ฉันชอบเรียนประวัติศาสตร์", "เขาทำงานที่บริษัทใกล้สนามบิน", "อย่าทรมานฉันเลย", "กษัตริย์เสด็จมาแล้ว",
    "ฤดูหนาวมาถึงแล้ว", "ทรัพย์สินทั้งหมดเป็นของพรรค", "จริงเหรอ", "ศรัทธาในธรรมชาติ",
]


def cer(ref, hyp):
    import re

    a, b = re.sub(r"[\s.,!?]", "", ref), re.sub(r"[\s.,!?]", "", hyp)
    d = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(b) + 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (a[i - 1] != b[j - 1]))
    return d[len(b)] / max(1, len(a))


def main():
    import numpy as np
    from scipy.signal import resample_poly

    from dubthai.asr import add_cuda_dlls

    add_cuda_dlls()
    from faster_whisper import WhisperModel

    from dubthai.thai_reading import to_reading
    from dubthai.tts import F5TTS

    tts = F5TTS("f5_sample")
    wm = WhisperModel("large-v3-turbo", device="cuda", compute_type="int8_float16")

    def hear(text):
        x = resample_poly(tts._f5(text, 1.0), 1, tts.sr // 16000).astype(np.float32)
        segs, _ = wm.transcribe(x, language="th", beam_size=5, condition_on_previous_text=False)
        return "".join(s.text for s in segs).strip()

    total = {"เดิม": [], "คำอ่าน": []}
    better = worse = 0
    try:
        for line in LINES:
            conv = to_reading(line)
            res = {}
            for name, t in (("เดิม", line), ("คำอ่าน", conv)):
                heard = [hear(t) for _ in range(2)]
                res[name] = sum(cer(line, h) for h in heard) / 2
                total[name].append(res[name])
                print(f"   {name}[{t}] ผิด {100 * res[name]:.0f}%  ได้ยิน: {' | '.join(heard)}", flush=True)
            mark = "ดีขึ้น" if res["คำอ่าน"] < res["เดิม"] - 0.02 else "แย่ลง" if res["คำอ่าน"] > res["เดิม"] + 0.02 else "เท่าเดิม"
            better += mark == "ดีขึ้น"
            worse += mark == "แย่ลง"
            print(f"{line}: {mark}\n")
    finally:
        tts.close()
    avg = {k: 100 * sum(v) / len(v) for k, v in total.items()}
    print(f"ผิดเฉลี่ย: ตามตัวเขียน {avg['เดิม']:.1f}%  เขียนเป็นคำอ่าน {avg['คำอ่าน']:.1f}%  "
          f"(ดีขึ้น {better} ประโยค, แย่ลง {worse} ประโยค จาก {len(LINES)})")


if __name__ == "__main__":
    main()
