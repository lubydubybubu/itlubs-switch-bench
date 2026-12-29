#!/usr/bin/env python3
"""Draw part labels with leader lines on a render (anchors from render.py). Needs Pillow."""
import json
import sys

from PIL import Image, ImageDraw, ImageFont

png, labels, title = sys.argv[1:4]
foot = sys.argv[4] if len(sys.argv) > 4 else ""
im = Image.open(png).convert("RGB")
d = ImageDraw.Draw(im)
W, H = im.size
try:
    font = ImageFont.truetype("DejaVuSans.ttf", 22)
    tfont = ImageFont.truetype("DejaVuSans-Bold.ttf", 28)
except OSError:
    font = tfont = ImageFont.load_default()
anchors = json.load(open(labels))
items = sorted(anchors.values(), key=lambda a: a["y"])
if max(a["x"] for a in items) - min(a["x"] for a in items) < W * 0.2:   # all near the axis: alternate sides
    left, right = items[0::2], items[1::2]
else:
    left = [a for a in items if a["x"] < W / 2]
    right = [a for a in items if a["x"] >= W / 2]
for side, items in (("l", left), ("r", right)):
    n = len(items)
    for i, a in enumerate(items):
        ty = 80 + (H - 140) * (i + 0.5) / max(n, 1)
        tw = d.textlength(a["text"], font=font)
        tx = 20 if side == "l" else W - 20 - tw
        lx = tx + tw + 6 if side == "l" else tx - 6
        d.line([(lx, ty), (a["x"], a["y"])], fill=(40, 40, 40), width=2)
        d.ellipse([a["x"] - 4, a["y"] - 4, a["x"] + 4, a["y"] + 4], fill=(200, 30, 30))
        d.rectangle([tx - 4, ty - 14, tx + tw + 4, ty + 14], fill=(255, 255, 255))
        d.text((tx, ty), a["text"], fill=(10, 10, 10), font=font, anchor="lm")
d.text((20, 24), title, fill=(10, 10, 10), font=tfont, anchor="lm")
if foot:
    d.text((20, H - 24), foot, fill=(10, 10, 10), font=font, anchor="lm")
im.save(png)
