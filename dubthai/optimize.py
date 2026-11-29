"""Settings that fit this PC. Every computer is different: a 6 GB graphics card can't run what a 16 GB one can.

hardware()  -> what this PC has (graphics card + its memory, RAM, CPU threads)
recommend() -> the settings that run smoothly on it, plus the reasons and limits shown to the user.
The app applies them on first start; the UI warns when a change goes beyond them (see HEAVY)."""
import ctypes
import os
import subprocess

NO_WINDOW = 0x08000000


def _ram_gb():
    class MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    try:
        m = MS()
        m.dwLength = ctypes.sizeof(MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.ullTotalPhys / 2 ** 30
    except Exception:
        return 0.0


def hardware():
    gpu, vram = "", 0.0
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW).stdout
        name, mem = [x.strip() for x in out.strip().splitlines()[0].split(",")[:2]]
        gpu, vram = name, float(mem) / 1024
    except Exception:
        pass
    return {"gpu": gpu, "vram": round(vram, 1), "ram": round(_ram_gb(), 1), "cpu": os.cpu_count() or 4}


# settings that cost more as they go up (True / later in the list = heavier)
HEAVY = {
    "actor_voice": "bool", "best_of": "bool", "remove_voice": "bool", "timbre": "bool",
    "quality": ["fast", "high"], "translator": ["4bit", "full"], "voice_kind": ["edge", "f5"],
}


def recommend(hw):
    """-> {"tier", "summary", "settings": {...}, "limits": {key: (recommended, reason)}}"""
    vram, ram, cpu = hw.get("vram", 0), hw.get("ram", 0), hw.get("cpu", 4)
    s, why = {}, {}
    if vram >= 16:
        tier = "สูงมาก"
        s.update(translator="full", quality="high", voice_kind="f5", actor_voice=True, best_of=True)
    elif vram >= 10:
        tier = "สูง"
        s.update(translator="4bit", quality="high", voice_kind="f5", actor_voice=True, best_of=True)
        why["translator"] = (f"การ์ดจอ {vram:.0f} GB: ตัวแปลแบบเต็มใช้ 8 GB คนเดียว เหลือไม่พอให้ตัวสร้างเสียง "
                             "ทุกอย่างจะช้าจนพากย์ไม่ทัน (ไม่มีเสียงพากย์)")
    elif vram >= 6:
        tier = "กลาง"
        s.update(translator="4bit", quality="high", voice_kind="f5", actor_voice=False, best_of=False)
        why["actor_voice"] = f"การ์ดจอ {vram:.0f} GB: สร้างเสียงตามนักแสดงทุกประโยคหนักเกินไป อาจพากย์ไม่ทัน"
        why["best_of"] = f"การ์ดจอ {vram:.0f} GB: สร้างเสียงหลายรอบทำให้พากย์ไม่ทัน"
        why["translator"] = f"การ์ดจอ {vram:.0f} GB: ตัวแปลแบบเต็มใหญ่เกินการ์ดจอ"
    else:
        tier = "เริ่มต้น"
        s.update(translator="4bit", quality="fast", voice_kind="edge", actor_voice=False, best_of=False)
        lack = "ไม่พบการ์ดจอ NVIDIA" if not vram else f"การ์ดจอ {vram:.0f} GB"
        why["quality"] = f"{lack}: ตัวแปลตัวใหญ่จะช้ามาก ใช้แบบเร็วแทน"
        why["voice_kind"] = f"{lack}: เสียงคนจริงต้องใช้การ์ดจอ ใช้เสียง Microsoft แทน (ต้องมีอินเทอร์เน็ต)"
        why["actor_voice"] = f"{lack}: ทำไม่ได้หรือช้าเกินไป"
        why["best_of"] = f"{lack}: ทำให้พากย์ไม่ทัน"
        why["translator"] = f"{lack}: ตัวแปลแบบเต็มใหญ่เกินไป"
    # removing the original voices runs on the CPU
    s["remove_voice"] = cpu >= 8
    if cpu < 8:
        why["remove_voice"] = f"ซีพียู {cpu} เธรด: ลบเสียงพูดเดิมต้องใช้ซีพียูมาก อาจทำให้ภาพกระตุกและพากย์ไม่ทัน"
    s["timbre"] = False
    why["timbre"] = "ยังอยู่ในขั้นทดลอง ใช้การ์ดจอเพิ่ม และบางประโยคฟังไม่ชัด"
    # the picture is kept in memory while it waits: ~1 GB per minute at full resolution
    if ram >= 30:  # (a "32 GB" PC reports a little less)
        s["buffer"], max_buffer = 120, 300
    elif ram >= 15:
        s["buffer"], max_buffer = 120, 120
    else:
        s["buffer"], max_buffer = 60, 60
    if max_buffer < 300:
        why["buffer"] = (f"แรม {ram:.0f} GB: ภาพที่เตรียมไว้เก็บในแรม ~1 GB ต่อนาที "
                         f"เกิน {max_buffer // 60} นาทีอาจทำให้เครื่องหน่วงหรือโปรแกรมปิดเอง")
    gpu = hw.get("gpu") or "ไม่พบการ์ดจอ NVIDIA"
    summary = f"{gpu} {vram:.0f} GB • แรม {ram:.0f} GB • ซีพียู {cpu} เธรด"
    limits = {k: (s[k], why[k]) for k in why if k in s}
    limits["buffer"] = (max_buffer, why.get("buffer", ""))
    return {"tier": tier, "summary": summary, "settings": s, "limits": limits, "max_buffer": max_buffer}


def heavier(key, new, rec):
    """Is `new` beyond what this PC is recommended to run?"""
    if key == "buffer":
        return float(new or 0) > float(rec)
    kind = HEAVY.get(key)
    if kind == "bool":
        return bool(new) and not bool(rec)
    if isinstance(kind, list) and new in kind and rec in kind:
        return kind.index(new) > kind.index(rec)
    return False
