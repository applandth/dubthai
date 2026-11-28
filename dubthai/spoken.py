"""Make a translated line read the way it is spoken (what the voice should say, not how it is written):
numbers, times, money, percent and common symbols become Thai words, leftover symbols are dropped."""
import re

DIGITS = ["ศูนย์", "หนึ่ง", "สอง", "สาม", "สี่", "ห้า", "หก", "เจ็ด", "แปด", "เก้า"]
PLACES = ["", "สิบ", "ร้อย", "พัน", "หมื่น", "แสน"]


def _below_million(n):
    if n == 0:
        return ""
    s, digits = "", str(n)
    size = len(digits)
    for i, ch in enumerate(digits):
        d, place = int(ch), size - i - 1
        if d == 0:
            continue
        if place == 1 and d == 1:
            s += "สิบ"
        elif place == 1 and d == 2:
            s += "ยี่สิบ"
        elif place == 0 and d == 1 and size > 1:
            s += "เอ็ด"
        else:
            s += DIGITS[d] + PLACES[place]
    return s


def thai_number(n):
    """1250 -> หนึ่งพันสองร้อยห้าสิบ, 21 -> ยี่สิบเอ็ด, 2000000 -> สองล้าน"""
    n = int(n)
    if n == 0:
        return "ศูนย์"
    if n < 0:
        return "ลบ" + thai_number(-n)
    parts, millions = [], 0
    while n:
        n, chunk = divmod(n, 1_000_000)
        if chunk:
            parts.append(_below_million(chunk) + "ล้าน" * millions)
        millions += 1
    return "".join(reversed(parts))


def _decimal(m):
    whole, frac = m.group(1).replace(",", ""), m.group(2)
    return thai_number(whole) + "จุด" + "".join(DIGITS[int(c)] for c in frac)


MONEY = {"$": "ดอลลาร์", "฿": "บาท", "€": "ยูโร", "£": "ปอนด์", "¥": "เยน"}


def spoken_thai(text):
    t = text
    # times 9:30 -> เก้านาฬิกาสามสิบนาที, 9:00 -> เก้านาฬิกา
    t = re.sub(r"\b(\d{1,2})[:.](\d{2})\b(?!\d)",
               lambda m: thai_number(m.group(1)) + "นาฬิกา" +
               ("" if int(m.group(2)) == 0 else thai_number(m.group(2)) + "นาที"), t)
    # money $20 / 20$ -> ยี่สิบดอลลาร์
    t = re.sub(r"([$฿€£¥])\s?(\d[\d,]*(?:\.\d+)?)", lambda m: m.group(2) + " " + MONEY[m.group(1)], t)
    t = re.sub(r"(\d[\d,]*(?:\.\d+)?)\s?([$฿€£¥])", lambda m: m.group(1) + " " + MONEY[m.group(2)], t)
    t = re.sub(r"(\d)\s?%", r"\1 เปอร์เซ็นต์", t)
    t = re.sub(r"(\d[\d,]*)\.(\d+)", _decimal, t)
    t = re.sub(r"\d[\d,]*", lambda m: thai_number(m.group(0).replace(",", "")), t)
    t = t.replace("&", " และ ").replace("+", " บวก ").replace("=", " เท่ากับ ")
    t = re.sub(r"[\"“”'‘’()\[\]{}*#_\\|<>~^]", " ", t)  # symbols nobody pronounces ("/" = pause mark, kept)
    t = re.sub(r"\.{2,}|…", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def spoken_english(text):
    t = re.sub(r"[\"“”()\[\]{}*#_\\|<>~^]", " ", text)
    return re.sub(r"\s+", " ", t).strip()


def spoken(text, lang):
    return spoken_thai(text) if lang == "th" else spoken_english(text)


# ------------------------------------------------------------------ pause marks: "/" = 0.2 s of silence
PAUSE_UNIT = 0.2
# Thai phrase rules for breaks: never split a verb from what completes it; before a joining word is natural
NO_BREAK_BEFORE = {"ไป", "มา", "ได้", "แล้ว", "ไว้", "อยู่", "ด้วย", "นะ", "เลย", "หรอก", "สิ", "มั้ย", "ไหม", "กัน",
                   "ขึ้น", "ลง", "ออก", "เข้า", "ทัน", "เสร็จ", "หมด", "ไหน", "อะไร", "ใคร", "เอง", "ครับ", "ค่ะ", "จ้ะ",
                   "ๆ", "แน่", "แน่ๆ", "จะ", "ก่อน", "อีก", "มาก", "จัง", "ซะ", "เถอะ", "หน่อย", "ที่", "ของ", "มาทัน"}
BREAK_BEFORE = {"แต่", "ก็", "ถ้า", "เพราะ", "ว่า", "และ", "หรือ", "แล้วก็", "หลังจาก", "ตอนที่", "ซึ่ง", "เพื่อ",
                "จนกว่า", "ทั้งที่", "ไม่งั้น", "งั้น", "พอ", "เมื่อ", "but", "and", "because", "so", "if", "when"}


def _words(text, lang):
    if lang == "th":
        try:
            from pythainlp.tokenize import word_tokenize

            return word_tokenize(text, engine="newmm", keep_whitespace=True)
        except Exception:
            pass
    return re.split(r"(\s+)", text)


def strip_marks(text):
    return re.sub(r"\s+", " ", re.sub(r"\s*/+\s*", " ", text or "")).strip()


def mark_pauses(text, pauses, lang="th"):
    """Put "/" marks (one per 0.2 s) where the actor paused. pauses = [(fraction of the line 0..1, seconds)].
    Marks go on the nearest natural phrase boundary (never inside a phrase)."""
    text = strip_marks(text)
    if not pauses:
        return text
    words = _words(text, lang)
    total = max(1, sum(len(w.strip()) for w in words))
    cands, n = [], 0
    for i, w in enumerate(words[:-1]):  # a pause may go after word i
        n += len(w.strip())
        nxt = next((x.strip() for x in words[i + 1:] if x.strip()), "")
        if not w.strip() or not nxt or nxt.lower() in NO_BREAK_BEFORE:
            continue
        cands.append((n / total, i, -0.08 if nxt.lower() in BREAK_BEFORE else 0.0))
    used = {}
    for frac, sec in sorted(pauses):
        if not 0.06 < frac < 0.94 or not cands:
            continue
        pos, i, bonus = min(cands, key=lambda c: abs(c[0] - frac) + c[2])
        if abs(pos - frac) < 0.22:
            used[i] = max(used.get(i, 0), max(1, min(5, round(sec / PAUSE_UNIT))))
    out = []
    for i, w in enumerate(words):
        out.append(w)
        if i in used:
            out.append(" " + "/" * used[i] + " ")
    return re.sub(r"\s+", " ", "".join(out)).strip()


def tidy_marks(text):
    """Pause marks only *inside* a line: none at the start or end."""
    t = re.sub(r"^(\s*/+\s*)+|(\s*/+\s*)+$", "", text or "")
    return re.sub(r"\s*(/+)\s*", lambda m: " " + m.group(1) + " ", t).strip()


def split_pauses(text):
    """'เกือบแล้ว // แค่ต้องเช็ค' -> [('เกือบแล้ว', 0.4), ('แค่ต้องเช็ค', 0.0)]"""
    parts = re.split(r"\s*(/+)\s*", text or "")
    out = []
    for k in range(0, len(parts), 2):
        seg = parts[k].strip()
        pause = len(parts[k + 1]) * PAUSE_UNIT if k + 1 < len(parts) else 0.0
        if seg:
            out.append((seg, pause))
        elif out:  # marks with nothing before them: add to the previous pause
            out[-1] = (out[-1][0], out[-1][1] + pause)
    return out


def pause_seconds(text):
    return sum(p for _, p in split_pauses(text))
