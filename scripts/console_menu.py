"""Interactive Thai menu (scripts/console.bat). Kept in Python because cmd.exe mangles Thai text in .bat files."""
import os
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
sys.stdin.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the DubThai folder


def ask(prompt, default, allowed=None):
    while True:
        try:
            v = input(f"{prompt} [{default}]: ").strip()
        except EOFError:
            v = ""
        v = v.lstrip("﻿").strip() or default
        if allowed is None or v in allowed:
            return v
        print(f"   กรุณาตอบ {' หรือ '.join(allowed)}")


def main():
    print("============================================")
    print("   DubThai - พากย์เสียงจากเว็บสตรีมมิ่ง")
    print("============================================")
    sys.path.insert(0, HERE)
    from dubthai.audio_route import clean_url

    url = clean_url(ask("วางลิงก์ (Netflix / YouTube / Disney+) แล้วกด Enter", "https://www.netflix.com"))
    print(f"   -> {url}")
    print()
    print(" 1 = อ่านซับบนจอ  (ดีเลย์น้อย ~2-3 วิ ต้องเปิดซับไว้)  [แนะนำ]")
    print(" 2 = ฟังเสียงพูด   (ไม่ต้องมีซับ ดีเลย์ ~3-10 วิ)")
    src = "asr" if ask("เลือก", "1", ["1", "2"]) == "2" else "ocr"
    in_lang = ask("ภาษาของซับ/เสียงต้นฉบับ en หรือ th", "en", ["en", "th"])
    out_lang = ask("ภาษาเสียงพากย์ที่ต้องการ th หรือ en", "th", ["th", "en"])
    print()
    print("กำลังโหลดโมเดล (~20 วินาที) แล้วจะเปิด Chrome หน้าต่างพิเศษให้")
    print("ครั้งแรก: ล็อกอิน Netflix/Disney+ ในหน้าต่างนั้น เปิดซับ แล้วกดเต็มจอ")
    print("ดูภาพจากหน้าต่าง 'DubThai - dub player'  (กด Q ในหน้าต่างนั้นเพื่อออก)")
    print()
    cmd = [sys.executable, os.path.join(HERE, "run.py"), "--launch", url, "--browser", "chrome",
           "--source", src, "--in-lang", in_lang, "--out-lang", out_lang, *sys.argv[1:]]
    return subprocess.call(cmd, cwd=HERE)


if __name__ == "__main__":
    sys.exit(main())
