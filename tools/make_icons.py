"""Build the application icon set from corgicam/icons/original.png (the coronagraph artwork).

Writes into corgicam/icons/: corgicam.png (1024 px square master), png/corgicam-{16..1024}.png (Linux hicolor
sizes), corgicam.ico (Windows) and, on macOS, corgicam.icns via iconutil. A plain background (the colour at the
corners, reached from the border) is made transparent; the artwork is then padded to a square.
Usage: python tools/make_icons.py
"""
import os
import shutil
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICONS = os.path.join(ROOT, "corgicam", "icons")
SIZES = (16, 24, 32, 48, 64, 128, 256, 512, 1024)


def key_background(img: Image.Image, tolerance: int = 40) -> Image.Image:
    """Make the background transparent: the corner colour, flood-filled from the four corners only
    (so a same-coloured area inside the artwork, like a white ring, is kept)."""
    img = img.convert("RGBA")
    if img.getpixel((0, 0))[3] == 0:
        return img                        # already transparent
    probe = img.convert("RGB")
    sentinel = (1, 254, 3)
    w, h = probe.size
    for corner in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        if probe.getpixel(corner) != sentinel:
            ImageDraw.floodfill(probe, corner, sentinel, thresh=tolerance)
    mask = np.all(np.asarray(probe) == sentinel, axis=-1)
    a = np.asarray(img).copy()
    a[mask, 3] = 0
    return Image.fromarray(a)


def square(img: Image.Image, margin: float = 0.04) -> Image.Image:
    img = key_background(img)
    bbox = img.getbbox() or (0, 0, *img.size)
    img = img.crop(bbox)
    side = int(max(img.size) * (1 + 2 * margin))
    out = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    out.paste(img, ((side - img.width) // 2, (side - img.height) // 2), img)
    return out


def main() -> int:
    src = Image.open(os.path.join(ICONS, "original.png"))
    master = square(src).resize((1024, 1024), Image.Resampling.LANCZOS)
    master.save(os.path.join(ICONS, "corgicam.png"))
    png_dir = os.path.join(ICONS, "png")
    os.makedirs(png_dir, exist_ok=True)
    for s in SIZES:
        master.resize((s, s), Image.Resampling.LANCZOS).save(os.path.join(png_dir, f"corgicam-{s}.png"))
    master.save(os.path.join(ICONS, "corgicam.ico"), sizes=[(s, s) for s in SIZES if s <= 256])
    print("wrote corgicam.png, png/corgicam-*.png, corgicam.ico")
    if sys.platform == "darwin" and shutil.which("iconutil"):
        iconset = os.path.join(ICONS, "corgicam.iconset")
        os.makedirs(iconset, exist_ok=True)
        for s in (16, 32, 128, 256, 512):
            master.resize((s, s), Image.Resampling.LANCZOS).save(os.path.join(iconset, f"icon_{s}x{s}.png"))
            master.resize((2 * s, 2 * s), Image.Resampling.LANCZOS).save(os.path.join(iconset, f"icon_{s}x{s}@2x.png"))
        subprocess.run(["iconutil", "-c", "icns", iconset, "-o", os.path.join(ICONS, "corgicam.icns")], check=True)
        shutil.rmtree(iconset)
        print("wrote corgicam.icns")
    else:
        print("corgicam.icns needs macOS (iconutil); skipped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
