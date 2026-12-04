"""Draw the app icon as build/icon.icns: German's own letter, ß, large in a white serif on a flat petrol tile, with a
warm full stop. Needs Pillow and iconutil.

  python3 make_icon.py build [language]
"""
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

out = Path(sys.argv[1] if len(sys.argv) > 1 else "build")
SERIFS = ("/System/Library/Fonts/NewYork.ttf", "/System/Library/Fonts/Supplemental/Georgia.ttf", "/Library/Fonts/Georgia.ttf")
S = 1024
SS = 4  # draw large, then downsample, for smooth edges

PETROL = (46, 122, 138)  # the app's accent (static/app.css --act)
WHITE = (255, 255, 255)
CLAY = (217, 119, 87)  # the accent's opposite: the one warm mark


def language_tile(size, weight=700, scale=0.78):
    """A flat petrol tile, a large white serif ß, a warm dot after it: no gradients, edges or shadows. The letter's own ink
    (not its text box) is centred, a touch left so the dot balances it; drawn 4x and scaled down, so every size is sharp."""
    big = size * SS
    pad, radius = round(big * 100 / 1024), round(big * 185 / 1024)
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([pad, pad, big - pad, big - pad], radius, fill=PETROL + (255,))
    font = next((ImageFont.truetype(f, round(big * scale)) for f in SERIFS if Path(f).exists()), ImageFont.load_default())
    try:  # (New York is a variable font: a bold, so the letter's thin strokes hold at Dock size)
        font.set_variation_by_axes([weight if a["name"] in (b"Weight", "Weight") else a["default"] for a in font.get_variation_axes()])
    except (OSError, AttributeError):
        pass
    x0, y0, x1, y1 = d.textbbox((0, 0), "ß", font=font)
    w, h = x1 - x0, y1 - y0
    cx, cy = big * 0.47, big * 0.5
    left, top = cx - w / 2, cy - h / 2
    d.text((left - x0, top - y0), "ß", font=font, fill=WHITE + (255,))
    r = big * 0.042
    dx, dy = left + w + big * 0.055, top + h - r  # (on the baseline, just after the letter)
    d.ellipse([dx - r, dy - r, dx + r, dy + r], fill=CLAY + (255,))
    return img.resize((size, size), Image.LANCZOS)


def tile(size):
    return language_tile(size)


iconset = out / "icon.iconset"
shutil.rmtree(iconset, ignore_errors=True)
iconset.mkdir(parents=True)
for base in (16, 32, 128, 256, 512):
    tile(base).save(iconset / f"icon_{base}x{base}.png")
    tile(base * 2).save(iconset / f"icon_{base}x{base}@2x.png")
subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(out / "icon.icns")], check=True)
shutil.rmtree(iconset)
print(out / "icon.icns")
