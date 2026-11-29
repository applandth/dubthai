"""Draw the DubThai icon: a blue-violet rounded square with a play triangle and sound waves (= video + voice).
Makes assets/DubThai.ico (16-256 px), assets/icon-*.png and the Chrome extension icons.
Run: .venv\\Scripts\\python tools\\make_icon.py"""
import os

from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
TOP, BOTTOM = (59, 108, 255), (124, 77, 255)  # the app's gradient (#3b6cff -> #7c4dff)


def draw(size):
    s = size * 4  # draw big, shrink = smooth edges
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    # gradient rounded square
    grad = Image.new("RGBA", (s, s))
    gd = ImageDraw.Draw(grad)
    for y in range(s):
        t = y / (s - 1)
        x_mix = [round(TOP[i] * (1 - t) + BOTTOM[i] * t) for i in range(3)]
        gd.line([(0, y), (s, y)], fill=(*x_mix, 255))
    mask = Image.new("L", (s, s), 0)
    pad = round(s * 0.04)
    ImageDraw.Draw(mask).rounded_rectangle([pad, pad, s - pad, s - pad], radius=round(s * 0.23), fill=255)
    img.paste(grad, (0, 0), mask)
    # soft light at the top
    shine = Image.new("L", (s, s), 0)
    ImageDraw.Draw(shine).ellipse([-s * 0.3, -s * 0.75, s * 1.3, s * 0.45], fill=34)
    shine = Image.composite(shine, Image.new("L", (s, s), 0), mask).filter(ImageFilter.GaussianBlur(s * 0.09))
    img = Image.composite(Image.new("RGBA", (s, s), (255, 255, 255, 255)), img, shine)
    img.putalpha(mask)
    d = ImageDraw.Draw(img)
    white = (255, 255, 255, 255)
    # play triangle (left)
    cx, cy, h = s * 0.36, s * 0.5, s * 0.40
    d.polygon([(cx - h * 0.40, cy - h / 2), (cx - h * 0.40, cy + h / 2), (cx + h * 0.50, cy)], fill=white)
    # sound waves (right) - fewer at small sizes so they stay readable
    waves = 2 if size >= 32 else 1
    w = max(2, round(s * 0.055))
    for k in range(waves):
        r = s * (0.19 + 0.13 * k)
        ox = s * 0.47
        d.arc([ox - r, cy - r, ox + r, cy + r], start=-48, end=48, fill=white, width=w)
    return img.resize((size, size), Image.LANCZOS)


def main():
    os.makedirs(ASSETS, exist_ok=True)
    sizes = [16, 24, 32, 48, 64, 128, 256]
    imgs = {n: draw(n) for n in sizes + [512]}
    imgs[256].save(os.path.join(ASSETS, "DubThai.ico"), sizes=[(n, n) for n in sizes],
                   append_images=[imgs[n] for n in sizes[:-1]])
    for n in (256, 512):
        imgs[n].save(os.path.join(ASSETS, f"icon-{n}.png"))
    ext = os.path.join(ROOT, "chrome_extension", "icons")
    for n in (16, 48, 128):
        (imgs[n] if n in imgs else draw(n)).save(os.path.join(ext, f"icon{n}.png"))
    print("icons written to", ASSETS)


if __name__ == "__main__":
    main()
