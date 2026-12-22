"""StitchHaven: a free type A chart (like a charting-software export), CC0.

Same structure as the export described in ``fixtures/README.md`` (type A): one glyph
of a symbol font per square on a small square of the thread's colour, square numbers
every 10 above and left of the grid, the chart split over two pages side by side, and
a key with "Floss Used for ..." sections (full, half, quarter stitches, French knots,
backstitch) where knots and backstitch show a drawn sample in the exact grid colour.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from app.fixtures_free.design import Floss, palette, scene

# Seven of these were missing from the type A reader's old 33-colour table (ADR 0037),
# and E321 is a Light Effects thread.
CODES = ("3841", "B5200", "743", "E321", "702", "300", "310", "3856", "704", "797")

WIDTH, HEIGHT = 60, 40
PITCH = 9.0
LEFT, TOP = 50.0, 60.0
PAGE_COLUMNS = 30  # two grid pages side by side
SYMBOLS = "ABCDEFGHJKMNPRSTUVWXYZ"
SYMBOL_FONT = "cour"  # Courier: the "symbol font" (it tiles the grid)
TEXT_FONT = "helv"

HALF_CODE = "3856"
QUARTER_CODE = "310"
KNOT = ("743", (0.95, 0.75, 0.05))
BACKSTITCH = (("310", (0.15, 0.15, 0.12)), ("300", (0.45, 0.28, 0.12)))
# Half and quarter stitches have their own symbols in the key.
HALF_SYMBOL, QUARTER_SYMBOL = "h", "q"


@dataclass
class TruthA:
    width: int
    height: int
    codes: list[str]
    full: list[int]
    half: dict[tuple[int, int], str] = field(default_factory=dict)
    quarter: dict[tuple[int, int], str] = field(default_factory=dict)
    knots: list[tuple[float, float, str]] = field(default_factory=list)
    backstitch: list[tuple[float, float, float, float, str]] = field(default_factory=list)
    fabric_count: int = 14


def truth() -> TruthA:
    flosses = palette(CODES)
    grid = scene(WIDTH, HEIGHT)
    codes = [f.code for f in flosses]
    result = TruthA(WIDTH, HEIGHT, codes, [v for row in grid for v in row])
    # Half stitches on a strip of the path; quarter stitches by the door.
    for y in range(30, 33):
        x = 3
        result.full[y * WIDTH + x] = 0
        result.half[(x, y)] = HALF_CODE
    result.quarter[(40, 36)] = QUARTER_CODE
    result.knots = [(10.5, 30.5, KNOT[0]), (50.5, 28.5, KNOT[0])]
    result.backstitch = [
        (12.0, 14.0, 27.0, 14.0, BACKSTITCH[0][0]),  # along the eaves
        (12.0, 14.0, 12.0, 24.0, BACKSTITCH[0][0]),
        (40.0, 10.0, 46.0, 16.0, BACKSTITCH[1][0]),  # a branch, diagonal
        (35.5, 20.0, 36.5, 22.0, BACKSTITCH[1][0]),  # on half-square points
    ]
    return result


def _symbol_of(index: int) -> str:
    return SYMBOLS[index - 1]


def _cell_origin(x: int, page_x0: int) -> float:
    return LEFT + (x - page_x0) * PITCH


def _grid_page(doc: pymupdf.Document, t: TruthA, flosses: list[Floss], x0: int) -> None:
    columns = min(PAGE_COLUMNS, t.width - x0)
    page = doc.new_page(width=LEFT * 2 + columns * PITCH, height=TOP + t.height * PITCH + 60)
    # Square numbers every 10, absolute (so the two pages can be put together).
    for x in range(x0, x0 + columns):
        if (x + 1) % 10 == 0 or x == x0:
            page.insert_text(
                (_cell_origin(x, x0), TOP - 6), str(x + 1), fontname=TEXT_FONT, fontsize=6
            )
    for y in range(t.height):
        if (y + 1) % 10 == 0 or y == 0:
            page.insert_text(
                (LEFT - 22, TOP + y * PITCH + 6), str(y + 1), fontname=TEXT_FONT, fontsize=6
            )
    by_code = {f.code: i for i, f in enumerate(flosses, start=1)}
    shape = page.new_shape()  # one batch: drawing item by item is very slow
    for y in range(t.height):
        for x in range(x0, x0 + columns):
            value = t.full[y * t.width + x]
            half = t.half.get((x, y))
            index = by_code[half] if half else value
            if not index:
                continue
            cell = pymupdf.Rect(
                _cell_origin(x, x0),
                TOP + y * PITCH,
                _cell_origin(x, x0) + PITCH,
                TOP + (y + 1) * PITCH,
            )
            shape.draw_rect(cell)
            shape.finish(color=None, fill=flosses[index - 1].rgb, width=0)
            glyph = HALF_SYMBOL if half else _symbol_of(index)
            shape.insert_text(
                (cell.x0 + 1.6, cell.y1 - 1.8), glyph, fontname=SYMBOL_FONT, fontsize=8
            )
    for (x, y), _code in t.quarter.items():
        if x0 <= x < x0 + columns:
            # Only a small glyph in the corner of a square that is already stitched.
            ox, oy = _cell_origin(x, x0), TOP + y * PITCH
            shape.insert_text(
                (ox + 0.6, oy + PITCH / 2 - 0.6), QUARTER_SYMBOL, fontname=SYMBOL_FONT, fontsize=4
            )
    # Grid lines across the whole grid, bold every 10 (the reader finds square corners
    # from them).
    right, bottom = _cell_origin(x0 + columns, x0), TOP + t.height * PITCH
    for x in range(x0, x0 + columns + 1):
        bold = x % 10 == 0
        shape.draw_line((_cell_origin(x, x0), TOP), (_cell_origin(x, x0), bottom))
        shape.finish(color=(0.4, 0.4, 0.4), width=0.8 if bold else 0.25)
    for y in range(t.height + 1):
        bold = y % 10 == 0
        shape.draw_line((LEFT, TOP + y * PITCH), (right, TOP + y * PITCH))
        shape.finish(color=(0.4, 0.4, 0.4), width=0.8 if bold else 0.25)
    shape.commit()
    colours = dict(BACKSTITCH)
    for x1, y1, x2, y2, code in t.backstitch:
        if x0 <= min(x1, x2) and max(x1, x2) <= x0 + columns:
            a = (LEFT + (x1 - x0) * PITCH, TOP + y1 * PITCH)
            b = (LEFT + (x2 - x0) * PITCH, TOP + y2 * PITCH)
            page.draw_line(a, b, color=colours[code], width=2.0)
    for kx, ky, _code in t.knots:
        if x0 <= kx < x0 + columns:
            centre = (LEFT + (kx - x0) * PITCH, TOP + ky * PITCH)
            page.draw_circle(centre, PITCH * 0.4, color=None, fill=KNOT[1], width=0)


def _key_page(doc: pymupdf.Document, t: TruthA, flosses: list[Floss]) -> None:
    page = doc.new_page(width=612, height=792)
    y = 60.0

    def line(text: str, x: float = 60.0) -> None:
        nonlocal y
        page.insert_text((x, y), text, fontname=TEXT_FONT, fontsize=9)
        y += 14

    line("Free test chart (StitchHaven, CC0)")
    line(f"Design Size: {t.width}w X {t.height}h Stitches")
    line(f"Fabric: {t.fabric_count} Count Aida, White")
    y += 10
    by_code = {f.code: i for i, f in enumerate(flosses, start=1)}

    def glyph_row(index: int, symbol: str | None = None) -> None:
        nonlocal y
        floss = flosses[index - 1]
        page.draw_rect(pymupdf.Rect(60, y - 8, 69, y + 1), color=None, fill=floss.rgb, width=0)
        page.insert_text(
            (61.6, y - 0.8), symbol or _symbol_of(index), fontname=SYMBOL_FONT, fontsize=8
        )
        page.insert_text(
            (74, y), f"2 DMC {floss.code} {floss.name}", fontname=TEXT_FONT, fontsize=9
        )
        y += 14

    line("Floss Used for Full Stitches:")
    line("Symbol Strands Type Number Color")
    for index in range(1, len(flosses) + 1):
        glyph_row(index)
    y += 8
    line("Floss Used for Half Stitches:")
    glyph_row(by_code[HALF_CODE], HALF_SYMBOL)
    y += 8
    line("Floss Used for Quarter Stitches:")
    glyph_row(by_code[QUARTER_CODE], QUARTER_SYMBOL)
    y += 8
    line("Floss Used for French Knots:")
    code, colour = KNOT
    page.draw_circle((64, y - 3.5), 3.5, color=None, fill=colour, width=0)
    line(f"2 DMC {code} {flosses[by_code[code] - 1].name}", x=74)
    y += 8
    line("Floss Used for Back Stitches:")
    for code, colour in BACKSTITCH:
        page.draw_line((58, y - 3.5), (70, y - 3.5), color=colour, width=2.0)
        line(f"1 DMC {code} {flosses[by_code[code] - 1].name}", x=74)


def write(path: Path) -> TruthA:
    t = truth()
    flosses = palette(CODES)
    doc = pymupdf.open()
    for x0 in range(0, t.width, PAGE_COLUMNS):
        _grid_page(doc, t, flosses, x0)
    _key_page(doc, t, flosses)
    doc.set_metadata(
        {"title": "StitchHaven free test chart (type A)", "author": "StitchHaven (CC0)"}
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path, garbage=3, deflate=True, no_new_id=True)  # same bytes every run
    return t
