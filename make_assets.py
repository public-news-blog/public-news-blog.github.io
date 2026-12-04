#!/usr/bin/env python3
"""Creates assets/logo.png, favicon.png and og-default.png when they are missing, so no image upload is needed."""
import json, os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.abspath(__file__))
cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
NAME = cfg["site_name"]
BRAND = cfg.get("theme_color", "#204ecf")
os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)


def font(size):
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def make(name, size, text, fsize):
    path = os.path.join(ROOT, "assets", name)
    if os.path.exists(path):
        return
    img = Image.new("RGB", size, BRAND)
    d = ImageDraw.Draw(img)
    f = font(fsize)
    box = d.textbbox((0, 0), text, font=f)
    while fsize > 10 and box[2] - box[0] > size[0] * 0.9:
        fsize -= 4
        f = font(fsize)
        box = d.textbbox((0, 0), text, font=f)
    x = (size[0] - (box[2] - box[0])) / 2 - box[0]
    y = (size[1] - (box[3] - box[1])) / 2 - box[1]
    d.text((x, y), text, font=f, fill="white")
    img.save(path)
    print("created", path)


initials = "".join(w[0] for w in NAME.split()[:2]).upper() or "N"
make("favicon.png", (128, 128), initials, 72)
make("og-default.png", (1200, 630), NAME, 84)
make("logo.png", (256, 256), initials, 130)
