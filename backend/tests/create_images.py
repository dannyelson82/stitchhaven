"""Synthetic test pictures for Create mode (phase 0.6). Drawn in code, no real photos.

Each returns PNG bytes (640×512, so 160×128 stitches is exactly 4 pixels per
stitch) and, for pictures with eyes, the eye-highlight centres in pixels.
"""

from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 640, 512


def _png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def _noise(image: Image.Image, amount: float, seed: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    pixels = np.asarray(image, dtype=np.float64)
    pixels += rng.normal(0, amount, pixels.shape)
    return Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8))


def _eye(
    draw: ImageDraw.ImageDraw, cx: int, cy: int, iris: tuple[int, int, int], r: int
) -> tuple[int, int]:
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=iris)
    p = int(r * 0.6)
    draw.ellipse((cx - p, cy - p, cx + p, cy + p), fill=(12, 10, 10))
    hx, hy, hr = cx - p // 2, cy - p // 2, max(4, r // 5)
    draw.ellipse((hx - hr, hy - hr, hx + hr, hy + hr), fill=(252, 252, 250))
    return hx, hy


def pet() -> tuple[bytes, list[tuple[int, int]]]:
    rows = np.linspace(0, 1, H)[:, None, None]
    bg = (np.array([200, 208, 218]) * (1 - rows) + np.array([150, 160, 175]) * rows) * np.ones(
        (H, W, 1)
    )
    image = Image.fromarray(bg.astype(np.uint8))
    draw = ImageDraw.Draw(image)
    draw.polygon([(190, 150), (240, 40), (290, 140)], fill=(176, 104, 52))
    draw.polygon([(350, 140), (400, 40), (450, 150)], fill=(176, 104, 52))
    draw.ellipse((150, 100, 490, 470), fill=(190, 116, 60))
    draw.ellipse((250, 300, 390, 440), fill=(236, 214, 190))
    image = _noise(image, 9, 1)
    draw = ImageDraw.Draw(image)
    eyes = [_eye(draw, 250, 250, (96, 140, 52), 34), _eye(draw, 390, 250, (96, 140, 52), 34)]
    draw.polygon([(305, 320), (335, 320), (320, 340)], fill=(214, 120, 130))
    for dy in (-12, 0, 12):
        draw.line((330, 345 + dy, 470, 330 + dy * 2), fill=(250, 248, 240), width=4)
        draw.line((310, 345 + dy, 170, 330 + dy * 2), fill=(250, 248, 240), width=4)
    return _png(image), eyes


def face() -> tuple[bytes, list[tuple[int, int]]]:
    image = Image.new("RGB", (W, H), (222, 210, 186))
    draw = ImageDraw.Draw(image)
    draw.ellipse((170, 40, 470, 400), fill=(70, 46, 30))  # hair
    draw.rectangle((210, 330, 430, 512), fill=(60, 90, 150))  # shirt
    draw.ellipse((205, 90, 435, 420), fill=(232, 184, 150))  # skin
    yy, xx = np.mgrid[0:H, 0:W]
    shade = np.clip(((xx - 260) ** 2 + (yy - 200) ** 2) / 50000, 0, 1)[..., None]
    pixels = np.asarray(image, dtype=np.float64)
    skin = (np.abs(pixels - [232, 184, 150]).sum(axis=-1) < 5)[..., None]
    pixels = np.where(skin, pixels * (1 - 0.18 * shade), pixels)
    image = _noise(Image.fromarray(pixels.astype(np.uint8)), 4, 2)
    draw = ImageDraw.Draw(image)
    eyes = []
    for cx in (275, 365):
        draw.ellipse((cx - 26, 215, cx + 26, 245), fill=(244, 242, 236))
        eyes.append(_eye(draw, cx, 230, (92, 60, 36), 15))
    draw.ellipse((285, 330, 355, 352), fill=(190, 70, 80))
    return _png(image), eyes


def cartoon() -> bytes:
    image = Image.new("RGB", (W, H), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    draw.ellipse((80, 80, 320, 320), fill=(240, 196, 40), outline=(20, 20, 20), width=10)
    star = [
        (470, 70),
        (500, 170),
        (600, 170),
        (520, 230),
        (550, 330),
        (470, 270),
        (390, 330),
        (420, 230),
        (340, 170),
        (440, 170),
    ]
    draw.polygon(star, fill=(220, 50, 60), outline=(20, 20, 20))
    draw.line(star + [star[0]], fill=(20, 20, 20), width=10)
    draw.rounded_rectangle(
        (80, 380, 560, 460), radius=30, fill=(40, 110, 200), outline=(20, 20, 20), width=10
    )
    for x in range(130, 520, 70):
        draw.rectangle((x, 400, x + 40, 440), fill=(255, 255, 255))
    return _png(image)


def landscape() -> bytes:
    rows = np.linspace(0, 1, H)[:, None, None]
    sky = np.array([120, 170, 225]) * (1 - rows) + np.array([250, 210, 170]) * rows
    image = Image.fromarray((sky * np.ones((H, W, 1))).astype(np.uint8))
    draw = ImageDraw.Draw(image)
    draw.ellipse((440, 90, 520, 170), fill=(255, 210, 110))
    xs = np.arange(W)
    ridge = (250 + 30 * np.sin(xs / 60) + 12 * np.sin(xs / 23)).astype(int)
    draw.polygon(
        [(0, H)] + list(zip(xs.tolist(), ridge.tolist(), strict=True)) + [(W, H)],
        fill=(78, 120, 60),
    )
    draw.rectangle((0, 360, W, H), fill=(60, 110, 160))
    image = _noise(image, 7, 3).filter(ImageFilter.GaussianBlur(1.2))
    return _png(image)


def display_p3_profile() -> bytes:
    """A minimal ICC v2 Display P3 profile (D50-adapted primaries, gamma 2.2 curves).

    Built by hand so the tests don't need a profile file; close enough to
    Apple's to show that P3 pixels are converted, not read as sRGB.
    """
    import struct

    def s15(v: float) -> bytes:
        return struct.pack(">i", round(v * 65536))

    def xyz(x: float, y: float, z: float) -> bytes:
        return b"XYZ " + b"\0" * 4 + s15(x) + s15(y) + s15(z)

    text = b"Display P3 (test)\0"
    desc = (
        b"desc"
        + b"\0" * 4
        + struct.pack(">I", len(text))
        + text
        + b"\0" * 8
        + b"\0" * 3
        + b"\0" * 67
    )
    curve = (
        b"curv" + b"\0" * 4 + struct.pack(">I", 1) + struct.pack(">H", round(2.2 * 256)) + b"\0\0"
    )
    tags = [
        (b"desc", desc),
        (b"wtpt", xyz(0.9642, 1.0, 0.8249)),
        (b"rXYZ", xyz(0.5151, 0.2412, -0.0011)),
        (b"gXYZ", xyz(0.2920, 0.6922, 0.0419)),
        (b"bXYZ", xyz(0.1571, 0.0666, 0.7841)),
        (b"rTRC", curve),
        (b"gTRC", curve),
        (b"bTRC", curve),
    ]
    offset = 128 + 4 + 12 * len(tags)
    table = struct.pack(">I", len(tags))
    body = b""
    for sig, data in tags:
        while len(data) % 4:
            data += b"\0"
        table += sig + struct.pack(">II", offset + len(body), len(data))
        body += data
    size = offset + len(body)
    header = (
        struct.pack(">I", size)
        + b"\0" * 4
        + struct.pack(">I", 0x02100000)
        + b"mntrRGB XYZ "
        + b"\0" * 12
        + b"acsp"
        + b"\0" * 24
        + b"\0" * 4
        + s15(0.9642)
        + s15(1.0)
        + s15(0.8249)
        + b"\0" * 4
        + b"\0" * 16
        + b"\0" * 28
    )
    assert len(header) == 128
    return header + table + body
