"""Draw the StitchHaven app icon: a heart of cross stitches on the teal accent.

Usage (from the repo root, with the backend's virtualenv for Pillow):
    backend/.venv/bin/python tools/make_icon.py
Writes assets/icon.png and frontend/public/icons/*.png. Original artwork, GPL-3.0.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
TEAL = (15, 118, 110)
GROUND = (247, 246, 243)
AMBER = (245, 182, 60)

HEART = [
    ".XX.XX.",
    "XXXXXXX",
    "XXXXXXX",
    ".XXXXX.",
    "..XXX..",
    "...X...",
]


def draw(size: int, padding: float, rounded: bool) -> Image.Image:
    scale = 4  # draw big, then shrink for smooth edges
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if rounded:
        d.rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.22), fill=TEAL)
    else:
        d.rectangle([0, 0, s, s], fill=TEAL)
    cols, rows = len(HEART[0]), len(HEART)
    area = s * (1 - 2 * padding)
    cell = area / cols
    top = (s - cell * rows) / 2 + cell * 0.15
    left = (s - cell * cols) / 2
    width = max(2, int(cell * 0.2))
    inset = cell * 0.18
    for r, line in enumerate(HEART):
        for c, ch in enumerate(line):
            if ch != "X":
                continue
            x0, y0 = left + c * cell + inset, top + r * cell + inset
            x1, y1 = left + (c + 1) * cell - inset, top + (r + 1) * cell - inset
            colour = AMBER if (r, c) == (1, 1) else GROUND
            d.line([x0, y0, x1, y1], fill=colour, width=width)
            d.line([x0, y1, x1, y0], fill=colour, width=width)
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    icons = ROOT / "frontend" / "public" / "icons"
    (ROOT / "assets").mkdir(exist_ok=True)
    draw(512, 0.14, True).save(ROOT / "assets" / "icon.png")
    draw(512, 0.14, True).save(icons / "icon-512.png")
    draw(192, 0.14, True).save(icons / "icon-192.png")
    # Maskable: full bleed, artwork inside the 80% safe zone.
    draw(512, 0.22, False).save(icons / "icon-512-maskable.png")
    # iOS adds its own rounded corners; no transparency allowed.
    draw(180, 0.16, False).convert("RGB").save(icons / "apple-touch-icon.png")


if __name__ == "__main__":
    main()
