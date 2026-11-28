"""Thai text that renders correctly: vowels and tone marks in the right place (ที่นี่, พรุ่งนี้, น้ำ).

Pillow without libraqm can't shape Thai, so marks above/below a letter land in the wrong spot or overlap.
On Windows we draw with GDI (DrawTextW goes through Uniscribe, which shapes Thai properly) into an
off-screen bitmap and use it as a mask; elsewhere we fall back to Pillow."""
import os
import re
import sys
import threading

import numpy as np

FONT_FACE = "Leelawadee UI"
FONT_FILES = [r"C:\Windows\Fonts\LeelawUI.ttf", r"C:\Windows\Fonts\leelawad.ttf",
              r"C:\Windows\Fonts\tahoma.ttf", "/usr/share/fonts/truetype/tlwg/Garuda.ttf"]
_lock = threading.Lock()

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _gdi, _user = ctypes.WinDLL("gdi32"), ctypes.WinDLL("user32")
    _H = ctypes.c_void_p
    _gdi.CreateCompatibleDC.restype, _gdi.CreateCompatibleDC.argtypes = _H, [_H]
    _gdi.CreateFontW.restype = _H
    _gdi.CreateFontW.argtypes = [ctypes.c_int] * 5 + [wintypes.DWORD] * 8 + [wintypes.LPCWSTR]
    _gdi.SelectObject.restype, _gdi.SelectObject.argtypes = _H, [_H, _H]
    _gdi.DeleteObject.argtypes, _gdi.DeleteDC.argtypes = [_H], [_H]
    _gdi.SetBkMode.argtypes, _gdi.SetTextColor.argtypes = [_H, ctypes.c_int], [_H, wintypes.DWORD]
    _gdi.CreateDIBSection.restype = _H
    _gdi.CreateDIBSection.argtypes = [_H, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), _H,
                                      wintypes.DWORD]
    _user.DrawTextW.argtypes = [_H, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(wintypes.RECT), wintypes.UINT]

    class _BMI(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD), ("colors", wintypes.DWORD * 3)]

    DT_SINGLELINE, DT_NOPREFIX, DT_NOCLIP, DT_CALCRECT = 0x20, 0x800, 0x100, 0x400
    _dc = _gdi.CreateCompatibleDC(None)
    _fonts = {}

    def _font(px, bold):
        key = (px, bold)
        if key not in _fonts:
            # ANTIALIASED_QUALITY (4): grey edges, no ClearType colour fringes (we use the result as a mask)
            _fonts[key] = _gdi.CreateFontW(-px, 0, 0, 0, 700 if bold else 500, 0, 0, 0, 1, 0, 0, 4, 0, FONT_FACE)
        return _fonts[key]

    def text_width(text, px, bold=False):
        with _lock:
            _gdi.SelectObject(_dc, _font(px, bold))
            r = wintypes.RECT(0, 0, 0, 0)
            _user.DrawTextW(_dc, text, -1, ctypes.byref(r), DT_CALCRECT | DT_SINGLELINE | DT_NOPREFIX)
            return r.right

    def text_mask(text, px, bold=False):
        """Grey mask (uint8, h x w) of one line of text. Room above/below for stacked marks (ที่, ปู่)."""
        with _lock:
            _gdi.SelectObject(_dc, _font(px, bold))
            r = wintypes.RECT(0, 0, 0, 0)
            _user.DrawTextW(_dc, text, -1, ctypes.byref(r), DT_CALCRECT | DT_SINGLELINE | DT_NOPREFIX)
            pad = max(2, px // 4)
            w, h = max(1, r.right + 2 * pad), max(1, r.bottom + 2 * pad)
            bmi = _BMI()
            bmi.biSize, bmi.biWidth, bmi.biHeight = 40, w, -h  # top-down
            bmi.biPlanes, bmi.biBitCount = 1, 32
            bits = ctypes.c_void_p()
            bmp = _gdi.CreateDIBSection(_dc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
            if not bmp or not bits.value:
                return np.zeros((h, w), np.uint8)
            old = _gdi.SelectObject(_dc, bmp)
            try:
                ctypes.memset(bits, 0, w * h * 4)
                _gdi.SetBkMode(_dc, 1)  # TRANSPARENT
                _gdi.SetTextColor(_dc, 0x00FFFFFF)
                rr = wintypes.RECT(pad, pad, w, h)
                _user.DrawTextW(_dc, text, -1, ctypes.byref(rr), DT_SINGLELINE | DT_NOPREFIX | DT_NOCLIP)
                _gdi.GdiFlush()
                buf = np.ctypeslib.as_array((ctypes.c_uint8 * (w * h * 4)).from_address(bits.value))
                mask = buf.reshape(h, w, 4)[:, :, :3].max(axis=2).copy()
            finally:
                _gdi.SelectObject(_dc, old)
                _gdi.DeleteObject(bmp)
            return mask

else:  # Pillow fallback (marks may be misplaced without libraqm)
    from PIL import Image, ImageDraw, ImageFont

    _path = next((p for p in FONT_FILES if os.path.exists(p)), None)
    _pfonts = {}

    def _pfont(px):
        if px not in _pfonts:
            _pfonts[px] = ImageFont.truetype(_path, px) if _path else ImageFont.load_default()
        return _pfonts[px]

    def text_width(text, px, bold=False):
        return int(_pfont(px).getlength(text))

    def text_mask(text, px, bold=False):
        pad = max(2, px // 4)
        img = Image.new("L", (text_width(text, px) + 2 * pad, int(px * 1.4) + 2 * pad), 0)
        ImageDraw.Draw(img).text((pad, pad), text, font=_pfont(px), fill=255)
        return np.array(img)


def _pieces(text):
    """Places a line may break: at spaces, and between Thai words (never inside a word or a letter+mark)."""
    out = []
    for chunk in re.split(r"(\s+)", text):
        if not chunk or chunk.isspace() or not re.search(r"[\u0E00-\u0E7F]", chunk):
            out.append(chunk)
            continue
        try:
            from pythainlp.tokenize import word_tokenize

            out += word_tokenize(chunk, engine="newmm", keep_whitespace=True)
        except Exception:
            out.append(chunk)
    return out


def wrap(text, px, max_w, bold=False, max_lines=3):
    lines, line = [], ""
    for p in _pieces(text):
        if line and not p.isspace() and text_width(line + p, px, bold) > max_w:
            lines.append(line.strip())
            line = p.lstrip()
        else:
            line += p
    if line.strip():
        lines.append(line.strip())
    return lines[-max_lines:]


def render_lines(lines, px, fill=(255, 235, 60), outline=(0, 0, 0), stroke=3, bold=True, line_gap=1.0,
                 align="center"):
    """Lines of text -> BGRA image with an outline (subtitle look)."""
    import cv2

    masks = [text_mask(l, px, bold) for l in lines if l]
    if not masks:
        return np.zeros((1, 1, 4), np.uint8)
    lh = int(px * 1.45 * line_gap)
    w = max(m.shape[1] for m in masks) + 2 * stroke
    h = lh * (len(masks) - 1) + masks[-1].shape[0] + 2 * stroke
    fill_a = np.zeros((h, w), np.uint8)
    for n, m in enumerate(masks):
        x = stroke + ((w - 2 * stroke - m.shape[1]) // 2 if align == "center" else 0)
        y = stroke + n * lh
        mh, mw = min(m.shape[0], h - y), min(m.shape[1], w - x)
        fill_a[y:y + mh, x:x + mw] = np.maximum(fill_a[y:y + mh, x:x + mw], m[:mh, :mw])
    if stroke > 0:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * stroke + 1, 2 * stroke + 1))
        alpha = cv2.dilate(fill_a, k)
    else:
        alpha = fill_a
    f = fill_a.astype(np.float32)[:, :, None] / 255.0
    bgr = np.array(fill[::-1], np.float32) * f + np.array(outline[::-1], np.float32) * (1 - f)
    return np.dstack([bgr.astype(np.uint8), alpha])


def blend(frame, img, x, y):
    """Alpha-blend a BGRA image onto a BGR frame at (x, y), clipped to the frame."""
    fh, fw = frame.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(fw, x + img.shape[1]), min(fh, y + img.shape[0])
    if x1 <= x0 or y1 <= y0:
        return frame
    part = img[y0 - y:y1 - y, x0 - x:x1 - x]
    a = part[:, :, 3:4].astype(np.float32) / 255.0
    roi = frame[y0:y1, x0:x1].astype(np.float32)
    frame[y0:y1, x0:x1] = (roi * (1 - a) + part[:, :, :3].astype(np.float32) * a).astype(np.uint8)
    return frame


def put_text(frame, text, px, xy, color=(255, 255, 255), anchor="lt", bold=False, stroke=0):
    """Draw one line on a BGR frame. anchor: 'lt' = (x, y) is the top-left, 'mm' = the centre."""
    img = render_lines([text], px, fill=color, stroke=stroke, bold=bold)
    x, y = xy
    if anchor == "mm":
        x, y = int(x - img.shape[1] / 2), int(y - img.shape[0] / 2)
    return blend(frame, img, int(x), int(y))
