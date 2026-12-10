#!/usr/bin/env python3
"""Creates the brand images when they are missing, so nothing has to be uploaded:
assets/brand-logo.png (600x60, news wordmark), assets/favicon.png and assets/og-default.png (1200x630 share card).
Your own assets/logo.png, favicon.png or og-default.png always win."""
import json, os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.abspath(__file__))
cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
NAME = cfg["site_name"]
NAVY, RED, WHITE, INK = (11, 42, 91), (215, 38, 61), (255, 255, 255), (17, 24, 39)
os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)

SERIF = ["/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"]
SANS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]


def font(size, paths):
    for p in paths:
        if os.path.exists(p):
            return ImageFont.truetype(p, int(size))
    try:
        return ImageFont.load_default(int(size))
    except TypeError:
        return ImageFont.load_default()


def parts():
    main, sub = (cfg.get("logo_main") or "").strip(), (cfg.get("logo_sub") or "").strip()
    if main:
        return main.upper(), sub.upper()
    words = NAME.split()
    if len(words) >= 2:
        return " ".join(words[:-1]).upper(), words[-1].upper()
    return NAME.upper(), ""


def width(d, text, f, spacing=0):
    return sum(d.textlength(c, font=f) + spacing for c in text) - spacing if text else 0


def spaced(d, x, y, text, f, fill, spacing=0):
    for c in text:
        d.text((x, y), c, font=f, fill=fill)
        x += d.textlength(c, font=f) + spacing


def badge(d, x, y, size, letter):
    d.rectangle((x, y, x + size, y + size), fill=NAVY)
    d.rectangle((x, y + size * 0.86, x + size, y + size), fill=RED)
    f = font(size * 0.62, SERIF)
    box = d.textbbox((0, 0), letter, font=f)
    d.text((x + (size - (box[2] - box[0])) / 2 - box[0], y + (size * 0.86 - (box[3] - box[1])) / 2 - box[1]), letter, font=f, fill=WHITE)


def brand_logo():
    S = 4
    img = Image.new("RGB", (600 * S, 60 * S), WHITE)
    d = ImageDraw.Draw(img)
    badge(d, 0, 0, 60 * S, NAME[:1].upper())
    main, sub = parts()
    size = 30 * S
    f = font(size, SERIF)
    while width(d, main, f, 1 * S) > (600 - 74) * S and size > 10 * S:
        size -= 2 * S
        f = font(size, SERIF)
    fs = font(11 * S, SANS)
    mb = d.textbbox((0, 0), main, font=f)
    block = (mb[3] - mb[1]) + (17 * S if sub else 0)
    y = (60 * S - block) / 2 - mb[1]
    spaced(d, 74 * S, y, main, f, INK, 1 * S)
    if sub:
        d.line((74 * S, y + mb[3] + 5 * S, 74 * S + width(d, main, f, 1 * S), y + mb[3] + 5 * S), fill=(200, 205, 214), width=S)
        spaced(d, 74 * S, y + mb[3] + 9 * S, sub, fs, RED, 5 * S)
    img.resize((600, 60), Image.LANCZOS).save(os.path.join(ROOT, "assets", "brand-logo.png"))
    print("created assets/brand-logo.png")


def favicon():
    path = os.path.join(ROOT, "assets", "favicon.png")
    if os.path.exists(path):
        return
    img = Image.new("RGB", (128, 128), WHITE)
    badge(ImageDraw.Draw(img), 0, 0, 128, NAME[:1].upper())
    img.save(path)
    print("created assets/favicon.png")


def og():
    path = os.path.join(ROOT, "assets", "og-default.png")
    if os.path.exists(path):
        return
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(img)
    for i in range(H):
        t = i / H
        d.line((0, i, W, i), fill=(int(11 + 14 * t), int(42 + 10 * t), int(91 - 25 * t)))
    d.rectangle((0, 0, W, 14), fill=RED)
    badge(d, 90, 150, 150, NAME[:1].upper())
    d.rectangle((90, 150, 240, 300), outline=WHITE, width=4)
    main, sub = parts()
    size = 104
    f = font(size, SERIF)
    while width(d, main, f, 2) > W - 380 and size > 30:
        size -= 4
        f = font(size, SERIF)
    spaced(d, 280, 150, main, f, WHITE, 2)
    if sub:
        spaced(d, 284, 150 + size * 1.25, sub, font(34, SANS), (255, 120, 135), 14)
    tag = (cfg.get("tagline") or "").strip()
    if tag:
        d.text((90, 440), tag, font=font(38, SANS), fill=(210, 220, 240))
    d.rectangle((90, 520, 390, 526), fill=RED)
    img.save(path)
    print("created assets/og-default.png")


brand_logo()
favicon()
og()
