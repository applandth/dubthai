"""Step 4 of the dub: the Thai dub script (correct spelling, shown as the subtitle) -> the same line written the way
it is *said*, for the voice model. F5 reads letters, so it gets the sound spelled out: สวัสดี -> สะหวัดดี,
กบฏ -> กะบด, ภรรยา -> พันระยา, ฉัน -> ชั้น. The "/" pause marks (where the actor paused) stay where they are.

Per word, after word segmentation:
1. SAY: how people really say everyday words, and fixes where the model below is wrong.
2. A name written in Thai (not in the Thai dictionary: มาร์คัส, เจสสัป) is read as spelled.
3. Every other Thai word: PyThaiNLP's word-to-pronunciation model (w2p, trained on dictionary readings).
   Its syllable marks ('ปฺระ-หฺวัด-สาด') are removed: 'ประหวัดสาด'.

mode: "full" (every word, default) / "off" (spelling unchanged). Setting: อ่านแบบภาษาพูด / helpers pronounce."""
import re
import threading

SAY = {
    # everyday speech
    "ฉัน": "ชั้น", "เขา": "เค้า", "ไหม": "มั้ย", "ใช่ไหม": "ใช่มั้ย", "ยังไง": "ยังงัย", "เท่าไร": "เท่าไหร่",
    "หรือเปล่า": "รึเปล่า", "หรือไม่": "รึไม่", "เท้า": "ท้าว", "รองเท้า": "รองท้าว", "เช้า": "ช้าว",
    "เมื่อเช้า": "เมื่อช้าว", "ตอนเช้า": "ตอนช้าว", "พรุ่งนี้เช้า": "พรุ่งนี้ช้าว", "เก้า": "ก้าว", "น้ำ": "น้าม",
    "ครับ": "คับ", "จริง": "จิง", "อย่างไร": "หย่างไร",
    # w2p reads these wrong
    "กบฏ": "กะบด", "อร่อย": "อะหร่อย", "ทหาร": "ทะหาน",
}
THAI = re.compile(r"[฀-๿]")
THAI_WORD = re.compile(r"[ก-๎]+")
_lock = threading.Lock()
_dict = None
_cache = {}
_w2p_ok = True


def _dictionary():
    global _dict
    if _dict is None:
        from pythainlp.corpus import thai_words

        _dict = set(thai_words())
    return _dict


def _w2p(word):
    global _w2p_ok
    if not _w2p_ok:
        return word
    try:
        from pythainlp.transliterate import pronunciate

        p = pronunciate(word, engine="w2p")
    except Exception:
        _w2p_ok = False  # the model can't be loaded / downloaded: keep the spelling
        return word
    p = p.replace("ฺ", "").replace("-", "").replace("็่", "่").replace(" ", "").strip()
    # still Thai letters and about as long as the word; anything odd -> keep the spelling
    if not p or not THAI.search(p) or not (0.5 * len(word) <= len(p) <= 1.8 * len(word) + 2):
        return word
    return p


def reading(word):
    """One word -> its reading."""
    if word in SAY:
        return SAY[word]
    if len(word) < 2 or not THAI_WORD.fullmatch(word):
        return word
    with _lock:
        if word not in _cache:
            _cache[word] = _w2p(word) if word in _dictionary() else word  # not a dictionary word = a name
        return _cache[word]


def to_reading(text, mode="full"):
    """The whole line as it is said. Spaces and "/" pause marks are kept as they are."""
    if mode == "off" or not THAI.search(text or ""):
        return text
    try:
        from pythainlp.tokenize import word_tokenize

        return "".join(reading(w) for w in word_tokenize(text, engine="newmm", keep_whitespace=True))
    except Exception:
        return text


def warm_up():
    """Load the dictionary and the w2p model now (the first use downloads ~10 MB), not on the first line."""
    try:
        to_reading("ประวัติศาสตร์")
    except Exception:
        pass


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.argv[1:] or ["สวัสดีครับ ฉันชื่อมาร์คัส", "ฉันเชื่อว่าเขาเป็นกบฏ / แต่เราสามารถหยุดเขาได้",
                                  "เธอเป็นภรรยาของฉัน", "อย่าทรมานฉันเลย // ได้โปรด", "ฤดูหนาวมาถึงแล้ว",
                                  "เขาทำงานที่บริษัทใกล้สนามบิน", "ทรัพย์สินทั้งหมดเป็นของพรรค", "เจสสัป รีบหน่อย",
                                  "กษัตริย์เสด็จมาแล้ว", "ศรัทธาในธรรมชาติ"]:
        print(line, "->", to_reading(line))
