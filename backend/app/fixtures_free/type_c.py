"""StitchHaven: free type C charts (like a DMC vector chart), CC0.

Same structure as the DMC charts described in ``fixtures/README.md`` (type C), with
our own design:

- ``overlay``: page 1 is the colour grid (one filled square per stitch, no symbols),
  page 2 the same grid in black and white with a drawn symbol per stitch, page 3 the
  key (a colour swatch, then the thread number and name).
- ``framed``: the tricky variant. Page 1 already has the symbols, and every square
  has a thin darker frame inside it, which a reader must not take for the square's
  colour. Page 2 is a black-and-white copy that must not be laid over page 1.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pymupdf

from app.fixtures_free.design import Floss, palette, scene

WIDTH, HEIGHT = 50, 44
PITCH = 6.0
LEFT, TOP = 60.0, 80.0
CODES = ("3753", "B5200", "726", "321", "700", "434", "310", "3865", "907", "809")
# In the framed chart, this thread's squares are drawn a little off its key colour (as
# measured on a real DMC chart), so the reader must flag them as unsure.
OFF_COLOUR_CODE = "907"
OFF_COLOUR_SHIFT = 0.93


@dataclass
class TruthC:
    width: int
    height: int
    codes: list[str]
    full: list[int]

    def cells_of(self, code: str) -> list[int]:
        index = self.codes.index(code) + 1
        return [i for i, v in enumerate(self.full) if v == index]


def truth() -> TruthC:
    grid = scene(WIDTH, HEIGHT)
    return TruthC(WIDTH, HEIGHT, list(CODES), [v for row in grid for v in row])


class _Squares:
    """Filled squares written as plain PDF rectangles (``re f``), like the DMC charts.
    PyMuPDF's ``draw_rect`` adds a close-path, which readers see as a general shape."""

    def __init__(self, page: pymupdf.Page) -> None:
        self.page = page
        self.ops: list[str] = []

    def add(self, rect: pymupdf.Rect, rgb: tuple[float, float, float]) -> None:
        height = self.page.rect.height
        r, g, b = rgb
        self.ops.append(
            f"{r:.4f} {g:.4f} {b:.4f} rg {rect.x0:.3f} {height - rect.y1:.3f} "
            f"{rect.width:.3f} {rect.height:.3f} re f"
        )

    def outline(self, rect: pymupdf.Rect, width: float) -> None:
        height = self.page.rect.height
        self.ops.append(
            f"0 0 0 RG {width:.2f} w {rect.x0:.3f} {height - rect.y1:.3f} "
            f"{rect.width:.3f} {rect.height:.3f} re S"
        )

    def flush(self) -> None:
        if not self.ops:
            return
        doc = self.page.parent
        xref = doc.get_new_xref()
        doc.update_object(xref, "<<>>")
        doc.update_stream(xref, ("q\n" + "\n".join(self.ops) + "\nQ\n").encode())
        contents = self.page.get_contents()
        refs = " ".join(f"{x} 0 R" for x in [xref, *contents])  # squares underneath
        doc.xref_set_key(self.page.xref, "Contents", f"[{refs}]")
        self.ops = []


def _symbol(
    shape: pymupdf.Shape, index: int, x: float, y: float, colour: tuple[float, float, float]
) -> None:
    """A small drawn symbol (vector lines, never text), different for each thread."""
    m = PITCH * 0.2
    a, b = x + m, x + PITCH - m
    c, d = y + m, y + PITCH - m
    mid_x, mid_y = (a + b) / 2, (c + d) / 2
    shapes = {
        1: [((a, c), (b, d))],
        2: [((a, d), (b, c))],
        3: [((a, mid_y), (b, mid_y)), ((mid_x, c), (mid_x, d))],
        4: [((a, c), (b, d)), ((a, d), (b, c))],
        5: [((a, c), (b, c)), ((b, c), (b, d)), ((b, d), (a, d)), ((a, d), (a, c))],
        6: [((a, d), (mid_x, c)), ((mid_x, c), (b, d)), ((b, d), (a, d))],
        7: [((a, mid_y), (b, mid_y))],
        8: [((mid_x, c), (mid_x, d))],
        9: [((a, c), (mid_x, d)), ((mid_x, d), (b, c))],
        10: [((a, c), (b, c)), ((a, d), (b, d))],
    }
    for start, end in shapes[index]:
        # As a path (with a middle point), like the DMC charts' symbols, not a bare line.
        middle = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
        shape.draw_polyline([start, middle, end])
        shape.finish(color=colour, width=0.4, closePath=False)


def _grid(
    page: pymupdf.Page,
    t: TruthC,
    flosses: list[Floss],
    *,
    colour: bool,
    symbols: bool,
    frames: bool,
) -> None:
    squares = _Squares(page)
    shape = page.new_shape()  # one batch: drawing item by item is very slow
    for y in range(t.height):
        for x in range(t.width):
            index = t.full[y * t.width + x]
            if not index:
                continue
            x0, y0 = LEFT + x * PITCH, TOP + y * PITCH
            floss = flosses[index - 1]
            if colour:
                rgb = floss.rgb
                if frames and floss.code == OFF_COLOUR_CODE:
                    rgb = (
                        rgb[0] * OFF_COLOUR_SHIFT,
                        rgb[1] * OFF_COLOUR_SHIFT,
                        rgb[2] * OFF_COLOUR_SHIFT,
                    )
                squares.add(pymupdf.Rect(x0, y0, x0 + PITCH, y0 + PITCH), rgb)
                if frames:
                    darker = tuple(v * 0.8 for v in floss.rgb)
                    inner = PITCH * 0.05
                    shape.draw_rect(
                        pymupdf.Rect(x0 + inner, y0 + inner, x0 + PITCH - inner, y0 + PITCH - inner)
                    )
                    shape.finish(color=darker, fill=None, width=0.15)
            if symbols:
                ink = (0.0, 0.0, 0.0) if not colour or sum(floss.rgb) > 1.5 else (1.0, 1.0, 1.0)
                _symbol(shape, index, x0, y0, ink)
    right, bottom = LEFT + t.width * PITCH, TOP + t.height * PITCH
    for x in range(0, t.width + 1, 10):
        page.draw_line(
            (LEFT + x * PITCH, TOP), (LEFT + x * PITCH, bottom), color=(0, 0, 0), width=0.5
        )
    for y in range(0, t.height + 1, 10):
        page.draw_line(
            (LEFT, TOP + y * PITCH), (right, TOP + y * PITCH), color=(0, 0, 0), width=0.5
        )
    shape.commit()
    squares.outline(pymupdf.Rect(LEFT, TOP, right, bottom), 0.8)
    squares.flush()


def _key(page: pymupdf.Page, flosses: list[Floss]) -> None:
    page.insert_text((60, 60), "Free test chart (StitchHaven, CC0)", fontname="helv", fontsize=10)
    page.insert_text(
        (60, 76), "Design size: 9.1 x 8 cm on 14 count Aida", fontname="helv", fontsize=8
    )
    y = 110.0
    swatches = _Squares(page)
    for floss in flosses:
        swatches.add(pymupdf.Rect(60, y - 7.1, 67.1, y), floss.rgb)
        page.insert_text((92, y - 1), floss.code, fontname="helv", fontsize=8)
        page.insert_text((130, y - 1), floss.name, fontname="helv", fontsize=8)
        y += 14
    swatches.flush()


def write(path: Path, variant: Literal["overlay", "framed"]) -> TruthC:
    t = truth()
    flosses = palette(CODES)
    doc = pymupdf.open()
    size = (LEFT * 2 + t.width * PITCH, TOP + t.height * PITCH + 80)
    first = doc.new_page(width=size[0], height=size[1])
    first.insert_text((LEFT, 40), "Colour chart", fontname="helv", fontsize=10)
    _grid(first, t, flosses, colour=True, symbols=variant == "framed", frames=variant == "framed")
    second = doc.new_page(width=size[0], height=size[1])
    second.insert_text((LEFT, 40), "Symbol chart", fontname="helv", fontsize=10)
    _grid(second, t, flosses, colour=False, symbols=True, frames=False)
    _key(doc.new_page(width=595, height=842), flosses)
    doc.set_metadata(
        {"title": f"StitchHaven free test chart (type C, {variant})", "author": "StitchHaven (CC0)"}
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path, garbage=3, deflate=True, no_new_id=True)  # same bytes every run
    return t
