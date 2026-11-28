"""Builds samples/test_<lang>.mp4: two 'actors' speaking with burned-in subtitles, a clock and soft background music."""
import argparse
import asyncio
import json
import os
import sys

import av
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dubthai.tts import decode_audio_bytes, trim_silence  # noqa: E402

SR, FPS, W, H = 48000, 25, 1280, 720
LINES = {
    "en": [("en-US-GuyNeural", "Hey, did you finish the report for tomorrow's meeting?"),
           ("en-US-JennyNeural", "Almost. I just need to check the numbers one more time."),
           ("en-US-GuyNeural", "Great. The boss wants it on her desk by nine."),
           ("en-US-JennyNeural", "Don't worry, I will send it to you tonight."),
           ("en-US-GuyNeural", "Thanks. Let's grab some coffee after work.")],
    "th": [("th-TH-NiwatNeural", "เธอทำรายงานสำหรับประชุมพรุ่งนี้เสร็จหรือยัง"),
           ("en-US-AvaMultilingualNeural", "เกือบแล้ว ขอตรวจตัวเลขอีกรอบเดียว"),
           ("th-TH-NiwatNeural", "ดีมาก หัวหน้าอยากได้ก่อนเก้าโมง"),
           ("en-US-AvaMultilingualNeural", "ไม่ต้องห่วง เดี๋ยวคืนนี้ส่งให้นะ")],
}


async def tts(voice, text):
    import edge_tts

    out = bytearray()
    async for ch in edge_tts.Communicate(text, voice).stream():
        if ch["type"] == "audio":
            out += ch["data"]
    return bytes(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", default="en")
    a = ap.parse_args()
    os.makedirs("samples", exist_ok=True)
    from dubthai.tts import EdgeTTS

    clips = [(v, t, EdgeTTS(v, SR, fallback=False).synth(t)) for v, t in LINES[a.lang]]
    assert all(len(c[2]) for c in clips), "TTS failed"

    t, timeline = 1.5, []
    for v, text, audio in clips:
        timeline.append({"start": t, "end": t + len(audio) / SR, "text": text, "voice": v})
        t += len(audio) / SR + 1.3
    total = t + 1.0
    n = int(total * SR)
    tt = np.arange(n) / SR
    music = 0.04 * (np.sin(2 * np.pi * 220 * tt) + 0.6 * np.sin(2 * np.pi * 277.2 * tt) + 0.5 * np.sin(2 * np.pi * 329.6 * tt))
    music *= 0.6 + 0.4 * np.sin(2 * np.pi * 0.25 * tt)
    mix = np.stack([music, music], 1).astype(np.float32)
    for seg, (_, _, audio) in zip(timeline, clips):
        s = int(seg["start"] * SR)
        mix[s:s + len(audio)] += audio[:, None] * 0.9
    np.clip(mix, -1, 1, out=mix)

    font = ImageFont.truetype(r"C:\Windows\Fonts\LeelawUI.ttf", 38)
    big = ImageFont.truetype(r"C:\Windows\Fonts\LeelawUI.ttf", 90)
    path = f"samples/test_{a.lang}.mp4"
    out = av.open(path, "w")
    vs = out.add_stream("mpeg4", rate=FPS)
    vs.width, vs.height, vs.pix_fmt, vs.bit_rate = W, H, "yuv420p", 6_000_000
    aus = out.add_stream("aac", rate=SR)
    aus.layout = "stereo"

    for i in range(int(total * FPS)):
        ts = i / FPS
        cur = next((s for s in timeline if s["start"] <= ts < s["end"] + 0.4), None)
        color = (40, 60, 120) if cur and "Guy" in cur["voice"] or (cur and "Niwat" in cur["voice"]) else (90, 40, 70)
        img = Image.new("RGB", (W, H), color if cur else (30, 30, 30))
        d = ImageDraw.Draw(img)
        d.text((W / 2, 260), f"{ts:5.1f}s", font=big, fill=(255, 255, 255), anchor="mm")
        if cur:
            who = "ACTOR A" if ("Guy" in cur["voice"] or "Niwat" in cur["voice"]) else "ACTOR B"
            d.text((W / 2, 380), who + " speaking", font=font, fill=(200, 200, 200), anchor="mm")
            d.text((W / 2, 620), cur["text"], font=font, fill=(255, 255, 255), anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0))
        frame = av.VideoFrame.from_ndarray(np.array(img), format="rgb24")
        for p in vs.encode(frame):
            out.mux(p)
    for p in vs.encode():
        out.mux(p)

    for i in range(0, n, 1024):
        chunk = mix[i:i + 1024]
        if len(chunk) < 1024:
            chunk = np.pad(chunk, ((0, 1024 - len(chunk)), (0, 0)))
        fr = av.AudioFrame.from_ndarray(np.ascontiguousarray(chunk.T), format="fltp", layout="stereo")
        fr.sample_rate, fr.pts = SR, i
        for p in aus.encode(fr):
            out.mux(p)
    for p in aus.encode():
        out.mux(p)
    out.close()
    with open(f"samples/test_{a.lang}.json", "w", encoding="utf-8") as f:
        json.dump(timeline, f, ensure_ascii=False, indent=1)
    print(path, f"{total:.1f}s")
    for s in timeline:
        print(f"  {s['start']:5.2f}-{s['end']:5.2f}  {s['text']}")


if __name__ == "__main__":
    main()
