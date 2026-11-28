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
    t = re.sub(r"[\"“”'‘’()\[\]{}*#_/\\|<>~^]", " ", t)  # symbols nobody pronounces
    t = re.sub(r"\.{2,}|…", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def spoken_english(text):
    t = re.sub(r"[\"“”()\[\]{}*#_\\|<>~^]", " ", text)
    return re.sub(r"\s+", " ", t).strip()


def spoken(text, lang):
    return spoken_thai(text) if lang == "th" else spoken_english(text)
