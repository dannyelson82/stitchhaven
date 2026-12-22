"""StitchHaven: a free type E chart (a grid of small reused pictures), CC0.

Same structure as the tiled-image chart described in ``fixtures/README.md`` (type E),
with our own design: one 64 × 64 px picture per thread (its colour with a symbol on
top), placed once per stitch on grid pages that are put together 2 wide × 2 high,
square numbers above and left of each grid page, then a key page (the same pictures
in one column, with each thread's stitch count), a preview page that mixes two
picture sizes, and a page map made of large, non-square pictures. Only the grid pages
must be read.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

from app.fixtures_free.design import Floss, counts, palette, scene

WIDTH, HEIGHT = 46, 38
PITCH = 9.0
LEFT, TOP = 60.0, 70.0
PAGE_COLUMNS, PAGE_ROWS = 23, 19
CODES = ("3753", "B5200", "726", "321", "700", "434", "310", "3865", "907", "809")


@dataclass
class TruthE:
    width: int
    height: int
    codes: list[str]
    full: list[int]
    stitches: list[int]


def truth() -> TruthE:
    grid = scene(WIDTH, HEIGHT)
    return TruthE(
        WIDTH, HEIGHT, list(CODES), [v for row in grid for v in row], counts(grid, len(CODES))[1:]
    )


def _tile(floss: Floss, index: int, size: int = 64) -> bytes:
    r, g, b = (round(v * 255) for v in floss.rgb)
    image = Image.new("RGB", (size, size), (r, g, b))
    draw = ImageDraw.Draw(image)
    ink = (0, 0, 0) if r + g + b > 384 else (255, 255, 255)
    m = size // 4
    # A different simple symbol per thread.
    kind = index % 5
    if kind == 0:
        draw.ellipse((m, m, size - m, size - m), outline=ink, width=4)
    elif kind == 1:
        draw.line((m, m, size - m, size - m), fill=ink, width=5)
        draw.line((m, size - m, size - m, m), fill=ink, width=5)
    elif kind == 2:
        draw.rectangle((m, m, size - m, size - m), outline=ink, width=4)
    elif kind == 3:
        draw.polygon([(size // 2, m), (size - m, size - m), (m, size - m)], outline=ink, width=4)
    else:
        draw.line((size // 2, m, size // 2, size - m), fill=ink, width=5)
    draw.text((2, 2), str(index), fill=ink)  # makes every tile distinct
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def _numbers(page: pymupdf.Page, x0: int, y0: int, columns: int, rows: int) -> None:
    for x in range(x0, x0 + columns):
        if (x + 1) % 5 == 0:
            page.insert_text(
                (LEFT + (x - x0) * PITCH, TOP - 8), str(x + 1), fontname="helv", fontsize=6
            )
    for y in range(y0, y0 + rows):
        if (y + 1) % 5 == 0:
            page.insert_text(
                (30, TOP + (y - y0) * PITCH + 7), str(y + 1), fontname="helv", fontsize=6
            )


def write(path: Path) -> TruthE:
    t = truth()
    flosses = palette(CODES)
    tiles = [_tile(f, i) for i, f in enumerate(flosses, start=1)]
    doc = pymupdf.open()
    size = (LEFT + PAGE_COLUMNS * PITCH + 40, TOP + PAGE_ROWS * PITCH + 40)

    # Preview of the finished piece: two picture sizes mixed (must not be read).
    preview = doc.new_page(width=size[0], height=size[1])
    preview.insert_text((LEFT, 40), "Preview", fontname="helv", fontsize=10)
    small = [_tile(f, i, 48) for i, f in enumerate(flosses, start=1)]
    xrefs: dict[tuple[int, int], int] = {}
    for y in range(0, t.height, 2):
        for x in range(0, t.width, 2):
            index = t.full[y * t.width + x]
            if not index:
                continue
            big = (x + y) % 4 == 0
            stream = tiles[index - 1] if big else small[index - 1]
            key = (index, 64 if big else 48)
            rect = pymupdf.Rect(LEFT + x * 4, TOP + y * 4, LEFT + x * 4 + 8, TOP + y * 4 + 8)
            if key in xrefs:
                preview.insert_image(rect, xref=xrefs[key])
            else:
                xrefs[key] = preview.insert_image(rect, stream=stream)

    # Grid pages, 2 × 2.
    tile_xrefs: dict[int, int] = {}
    for y0 in range(0, t.height, PAGE_ROWS):
        for x0 in range(0, t.width, PAGE_COLUMNS):
            page = doc.new_page(width=size[0], height=size[1])
            columns, rows = min(PAGE_COLUMNS, t.width - x0), min(PAGE_ROWS, t.height - y0)
            _numbers(page, x0, y0, columns, rows)
            for y in range(y0, y0 + rows):
                for x in range(x0, x0 + columns):
                    index = t.full[y * t.width + x]
                    if not index:
                        continue
                    rect = pymupdf.Rect(
                        LEFT + (x - x0) * PITCH,
                        TOP + (y - y0) * PITCH,
                        LEFT + (x - x0 + 1) * PITCH,
                        TOP + (y - y0 + 1) * PITCH,
                    )
                    if index in tile_xrefs:
                        page.insert_image(rect, xref=tile_xrefs[index])
                    else:
                        tile_xrefs[index] = page.insert_image(rect, stream=tiles[index - 1])

    # Key: one row per thread, its picture in a single column, then the stitch count.
    key_page = doc.new_page(width=595, height=842)
    key_page.insert_text(
        (60, 50), "Free test chart (StitchHaven, CC0)", fontname="helv", fontsize=10
    )
    key_page.insert_text((60, 64), f"{t.width}x{t.height} Stitches", fontname="helv", fontsize=9)
    row_y = 90.0
    for index, floss in enumerate(flosses, start=1):
        rect = pymupdf.Rect(60, row_y, 60 + PITCH, row_y + PITCH)
        if index in tile_xrefs:
            key_page.insert_image(rect, xref=tile_xrefs[index])
        for offset, text in enumerate(
            ("DMC", floss.code, floss.name, "2", "1 Skeins", str(t.stitches[index - 1]))
        ):
            key_page.insert_text((80, row_y + 7 + offset * 9), text, fontname="helv", fontsize=7)
        row_y += 60

    # Page map: large, non-square pictures (must not be read).
    plan = doc.new_page(width=595, height=842)
    plan.insert_text((60, 50), "Page map", fontname="helv", fontsize=10)
    for i in range(4):
        rect = pymupdf.Rect(
            60 + (i % 2) * 220, 80 + (i // 2) * 300, 267 + (i % 2) * 220, 374 + (i // 2) * 300
        )
        image = Image.new("RGB", (207, 294), (230, 230, 230))
        ImageDraw.Draw(image).text((90, 140), f"Page {i + 1}", fill=(0, 0, 0))
        out = io.BytesIO()
        image.save(out, format="PNG")
        plan.insert_image(rect, stream=out.getvalue())

    doc.set_metadata(
        {"title": "StitchHaven free test chart (type E)", "author": "StitchHaven (CC0)"}
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path, garbage=3, deflate=True, no_new_id=True)  # same bytes every run
    return t
