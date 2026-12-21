"""Draw made-up chart pages and "photograph" them, with the right answer known.

Used by the engine D tests (phase 0.9) and handy by hand:
``python tests/synth_chart.py OUT.png`` writes one example.
Nothing here is a real chart: symbols come from StitchHaven's own font.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.symbols import SYMBOLS

FONT = Path(__file__).resolve().parents[1] / "app" / "data" / "fonts" / "StitchHavenSymbols.ttf"

THREADS = [
    ("310", "Black", (0, 0, 0)),
    ("321", "Red", (199, 43, 59)),
    ("797", "Royal Blue", (19, 71, 125)),
    ("703", "Chartreuse", (123, 181, 71)),
    ("444", "Lemon Dark", (255, 214, 0)),
    ("3865", "Winter White", (249, 247, 241)),
    ("434", "Light Brown", (152, 94, 51)),
    ("552", "Medium Violet", (128, 58, 107)),
    ("3846", "Light Bright Turquoise", (6, 227, 230)),
    ("945", "Tawny", (251, 213, 187)),
    ("700", "Bright Green", (7, 115, 27)),
    ("608", "Bright Orange", (253, 93, 53)),
]


@dataclass
class Synth:
    image: Image.Image
    chart: NDArray[np.int64]
    """Palette index per square (0 = empty), rows × cols."""
    threads: list[tuple[str, str, tuple[int, int, int]]]
    symbols: list[str]
    grid_box: tuple[float, float, float, float] = (0, 0, 0, 0)
    extras: dict[str, object] = field(default_factory=dict)


def make_chart(rows: int, cols: int, colours: int, seed: int = 0) -> NDArray[np.int64]:
    """Blobby areas like a real design, with a few lone stitches and empty fabric."""
    rng = np.random.default_rng(seed)
    small = rng.integers(0, colours + 1, size=(max(2, rows // 6), max(2, cols // 6)))
    big = np.kron(small, np.ones((6, 6), dtype=np.int64))[:rows, :cols]
    pad_r, pad_c = rows - big.shape[0], cols - big.shape[1]
    if pad_r or pad_c:
        big = np.pad(big, ((0, pad_r), (0, pad_c)), mode="edge")
    noise = rng.random((rows, cols)) < 0.12
    big[noise] = rng.integers(0, colours + 1, size=int(noise.sum()))
    for k in range(1, colours + 1):  # every colour appears
        big[rng.integers(rows), rng.integers(cols)] = k
    return big


def draw_page(
    chart: NDArray[np.int64],
    *,
    cell: int = 24,
    style: str = "symbols",
    legend: bool = True,
    seed: int = 0,
) -> Synth:
    """A white page with a title, the chart grid (bold every 10) and a key.

    ``style``: "symbols" (black symbols on white), "colour" (coloured squares with
    symbols), "blocks" (coloured squares, no symbols)."""
    rows, cols = chart.shape
    colours = int(np.max(chart))
    threads = THREADS[:colours]
    symbols = [s.char for s in SYMBOLS[:colours]]
    margin = 3 * cell
    legend_h = (colours + 2) * 30 + 40 if legend else 0
    width = cols * cell + 2 * margin
    height = rows * cell + 2 * margin + 60 + legend_h
    page = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(page)
    title = ImageFont.load_default(size=28)
    draw.text((margin, 20), "Sample chart", fill="black", font=title)
    top = margin + 60
    symbol_font = ImageFont.truetype(str(FONT), int(cell * 0.72))
    for r in range(rows):
        for c in range(cols):
            k = int(chart[r, c])
            if not k:
                continue
            x, y = margin + c * cell, top + r * cell
            ink = "black"
            if style in ("colour", "blocks"):
                rgb = threads[k - 1][2]
                draw.rectangle((x, y, x + cell, y + cell), fill=rgb)
                ink = "white" if sum(rgb) < 300 else "black"
            if style != "blocks":
                draw.text(
                    (x + cell / 2, y + cell / 2),
                    symbols[k - 1],
                    fill=ink,
                    font=symbol_font,
                    anchor="mm",
                )
    for i in range(rows + 1):
        w = 3 if i % 10 == 0 else 1
        y = top + i * cell
        draw.line((margin, y, margin + cols * cell, y), fill=(60, 60, 60), width=w)
    for i in range(cols + 1):
        w = 3 if i % 10 == 0 else 1
        x = margin + i * cell
        draw.line((x, top, x, top + rows * cell), fill=(60, 60, 60), width=w)
    if legend:
        _draw_key(draw, margin, top + rows * cell + 40, threads, symbols, style)
    grid_box = (margin, top, margin + cols * cell, top + rows * cell)
    return Synth(page, chart, threads, symbols, grid_box)


def _draw_key(
    draw: ImageDraw.ImageDraw,
    x: int,
    top: int,
    threads: list[tuple[str, str, tuple[int, int, int]]],
    symbols: list[str],
    style: str,
) -> None:
    text = ImageFont.load_default(size=20)
    draw.text((x, top), "Symbol  DMC  Name", fill="black", font=text)
    for i, (code, name, rgb) in enumerate(threads):
        y = top + 30 * (i + 1)
        box = (x, y, x + 24, y + 24)
        if style != "symbols":
            draw.rectangle(box, fill=rgb, outline="black")
        else:
            draw.rectangle(box, outline="black")
        draw.text(
            (x + 12, y + 12),
            symbols[i],
            fill="black",
            font=ImageFont.truetype(str(FONT), 18),
            anchor="mm",
        )
        draw.text((x + 50, y), f"{code}  {name}", fill="black", font=text)


def draw_key_page(synth: Synth, style: str = "symbols") -> Image.Image:
    """The chart's key on a page of its own (a chart whose key is on another page)."""
    colours = len(synth.threads)
    page = Image.new("RGB", (900, (colours + 2) * 30 + 200), "white")
    draw = ImageDraw.Draw(page)
    draw.text((72, 30), "Key", fill="black", font=ImageFont.load_default(size=28))
    _draw_key(draw, 72, 100, synth.threads, synth.symbols, style)
    return page


def photograph(
    synth: Synth, *, seed: int = 0, tilt: float = 0.06, blur: float = 0.8, quality: int = 80
) -> Synth:
    """The page on a darker table, seen at an angle, unevenly lit, blurred, JPEG'd."""
    rng = np.random.default_rng(seed)
    page = synth.image
    w, h = page.size
    pad = int(0.12 * max(w, h))
    out_w, out_h = w + 2 * pad, h + 2 * pad

    def jitter() -> float:
        return float(rng.uniform(-tilt, tilt) * min(w, h))

    dst = [
        (pad + jitter(), pad + jitter()),
        (pad + w + jitter(), pad + jitter()),
        (pad + w + jitter(), pad + h + jitter()),
        (pad + jitter(), pad + h + jitter()),
    ]
    src = [(0, 0), (w, 0), (w, h), (0, h)]
    coeffs = _coeffs(dst, src)
    canvas = page.transform(
        (out_w, out_h),
        Image.Transform.PERSPECTIVE,
        coeffs,
        Image.Resampling.BICUBIC,
        fillcolor=(96, 78, 60),
    )
    pixels = np.asarray(canvas, dtype=np.float64)
    yy, xx = np.mgrid[0:out_h, 0:out_w]
    light = 1.0 - 0.22 * (xx / out_w) - 0.08 * (yy / out_h)
    pixels = pixels * light[..., None] * np.array([1.0, 0.98, 0.93])
    pixels += rng.normal(0, 3.0, pixels.shape)
    photo = Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(blur)
    )
    buffer = io.BytesIO()
    photo.save(buffer, format="JPEG", quality=quality)
    buffer.seek(0)
    shot = Image.open(buffer).convert("RGB")
    return Synth(
        shot, synth.chart, synth.threads, synth.symbols, synth.grid_box, {"page_quad": dst}
    )


def _coeffs(out_pts: list[tuple[float, float]], in_pts: list[tuple[int, int]]) -> list[float]:
    a, b = [], []
    for (x, y), (u, v) in zip(out_pts, in_pts, strict=True):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        b.append(u)
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        b.append(v)
    return [float(v) for v in np.linalg.solve(np.array(a, dtype=float), np.array(b, dtype=float))]


if __name__ == "__main__":  # pragma: no cover
    import sys

    chart = make_chart(40, 50, 8, seed=3)
    photograph(draw_page(chart, style="symbols"), seed=4).image.save(sys.argv[1])
