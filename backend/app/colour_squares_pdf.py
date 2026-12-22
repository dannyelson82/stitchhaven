"""StitchHaven: PDF charts drawn as coloured squares with a colour key (ADR 0020).

Some designers export the chart as one filled square per stitch, in the thread's
colour, with the symbol drawn on top as a small picture. The key lists each thread
number next to a swatch of its colour; the swatch can be a filled square or part of a
picture. Seen on a single-page chart made in Acrobat:
- grid: filled squares of one size (7.37 pt), page-white squares for empty stitches,
  a 64 × 64 symbol picture on each stitched square;
- key: "08", "310", "BLANC"... with the swatches (symbols drawn in them) as one tall
  picture to their left.

Each square takes the key thread whose swatch colour it is nearest to; a square without
a symbol picture is empty when the chart has symbol pictures. Tried after every other
PDF reader, so files they read are untouched.
"""

# PyMuPDF has no type hints.
# mypy: disable-error-code="no-untyped-call"
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf

from app.dmc_codes import DmcThread, find
from app.dmc_colors import display_hex
from app.schemas import DetectionWarning
from app.threads import shipped
from app.type_a import (
    FULL,
    SymbolGlyphLocation,
    TypeAPaletteEntry,
    TypeAResult,
    _count_palette_usage,
    _symbol_key,
)

_SPECIALTY_WORD = re.compile(r"^[ecsdg]\d{2,4}$")


def _specialty(word: str) -> DmcThread | None:
    """A Light Effects, Étoile, Satin or Diamant code printed as one word ("E321")."""
    return find(word) if _SPECIALTY_WORD.match(word) else None


MIN_SQUARES = 100
"""A page with fewer coloured squares of one size isn't a chart page."""

MAX_COLOUR_DISTANCE = 60.0
"""Farthest (RGB distance) a square's colour may be from its key swatch."""

SAMPLE_DPI = 150


@dataclass
class _KeyRow:
    code: str
    name: str
    rgb: tuple[int, int, int]
    location: SymbolGlyphLocation


def detect_colour_squares(pdf_path: Path) -> TypeAResult | None:
    """The chart, or None (never raising) when the file isn't drawn this way."""
    try:
        with pymupdf.open(pdf_path) as document:
            return _read(document)
    except Exception:  # pragma: no cover - defensive: the file goes to assisted mode
        return None


def _rgb(fill: Any) -> tuple[int, int, int]:
    return tuple(round(255 * float(c)) for c in fill[:3])  # type: ignore[return-value]


def _squares(page: Any) -> tuple[float, list[tuple[pymupdf.Rect, tuple[int, int, int]]]]:
    """(size, [(box, colour)]) of the page's filled squares of the most common size."""
    found = []
    for drawing in page.get_drawings():
        if drawing.get("type") != "f" or not drawing.get("fill") or len(drawing["items"]) != 1:
            continue
        if drawing["items"][0][0] != "re":
            continue
        box = drawing["rect"]
        if box.width > 0 and abs(box.width - box.height) < 0.05:
            found.append((box, _rgb(drawing["fill"])))
    if not found:
        return 0.0, []
    size = Counter(round(box.width, 1) for box, _ in found).most_common(1)[0][0]
    return size, [(box, rgb) for box, rgb in found if round(box.width, 1) == size]


def _read(document: Any) -> TypeAResult | None:
    pages = [(page, *_squares(page)) for page in document]
    chart_pages = [p for p in pages if len(p[2]) >= MIN_SQUARES]
    if len(chart_pages) != 1:
        return None  # Charts over several pages aren't read this way yet.
    page, pitch, squares = chart_pages[0]
    if "DMC" not in "".join(p.get_text() for p in document):
        return None
    dmc = {thread.code.lower(): thread for thread in shipped("DMC")}

    x0 = min(box.x0 for box, _ in squares)
    y0 = min(box.y0 for box, _ in squares)
    columns = round((max(box.x1 for box, _ in squares) - x0) / pitch)
    rows = round((max(box.y1 for box, _ in squares) - y0) / pitch)
    # The squares can include a blank margin: the rulers say where stitch 1 is, the
    # stated stitch count how big the chart is.
    first_column, first_row = _ruler_origin(page, x0, y0, pitch, columns, rows)
    x0 += first_column * pitch
    y0 += first_row * pitch
    columns -= first_column
    rows -= first_row
    # Symbol pictures drawn on squares, as (column, row).
    lattice = pymupdf.Rect(x0, y0, x0 + columns * pitch, y0 + rows * pitch)
    with_symbol: set[tuple[int, int]] = set()
    for info in page.get_image_info():
        box = pymupdf.Rect(info["bbox"])
        if box.width > pitch * 1.01 or not lattice.contains(box):
            continue
        with_symbol.add(
            (
                int(((box.x0 + box.x1) / 2 - x0) // pitch),
                int(((box.y0 + box.y1) / 2 - y0) // pitch),
            )
        )
    stitched = with_symbol or {
        (int(((box.x0 + box.x1) / 2 - x0) // pitch), int(((box.y0 + box.y1) / 2 - y0) // pitch))
        for box, rgb in squares
        if rgb != (255, 255, 255)
    }
    # The stated stitch count (the chart page's own figure first: a cover page can
    # disagree), but never smaller than the stitched squares: a figure can be a row out.
    stated = _STATED_SIZE.search(page.get_text()) or _STATED_SIZE.search(
        " ".join(p.get_text() for p in document)
    )
    if stated is not None and stitched:
        width = max(int(stated.group(1)), 1 + max(c for c, _ in stitched))
        height = max(int(stated.group(2)), 1 + max(r for _, r in stitched))
        columns, rows = min(columns, width), min(rows, height)
    grid_area = pymupdf.Rect(x0, y0, x0 + columns * pitch, y0 + rows * pitch)

    key = _key_rows(document, dmc, grid_area, page.number)
    if len(key) < 2:
        return None

    cells = [0] * (columns * rows)
    unmatched = 0
    for box, rgb in squares:
        column = int(((box.x0 + box.x1) / 2 - x0) // pitch)
        row = int(((box.y0 + box.y1) / 2 - y0) // pitch)
        if not (0 <= column < columns and 0 <= row < rows):
            continue
        if with_symbol and (column, row) not in with_symbol:
            continue  # An empty square.
        nearest = min(range(len(key)), key=lambda k: math.dist(rgb, key[k].rgb))
        if math.dist(rgb, key[nearest].rgb) > MAX_COLOUR_DISTANCE:
            unmatched += 1
            continue
        cells[row * columns + column] = nearest + 1

    used = {value for value in cells if value}
    if len(used) < 2:
        return None
    palette = [
        TypeAPaletteEntry(
            code=row.code,
            name=row.name,
            symbol_key=_symbol_key(k),
            rgb_hex=dmc[row.code.lower()].hex if row.code.lower() in dmc else display_hex(row.code),
            symbol_glyph=row.location,
            categories=(FULL,),
        )
        for k, row in enumerate(key)
    ]
    confidence = 1.0 - min(0.5, unmatched / max(1, columns * rows))
    warnings = [
        DetectionWarning(code="detection.colour_squares_read", params={"threads": len(key)})
    ]
    if unmatched:
        warnings.append(
            DetectionWarning(code="detection.colour_squares_unmatched", params={"count": unmatched})
        )
    result = TypeAResult(
        columns=columns,
        rows=rows,
        cells=cells,
        palette=palette,
        confidence=confidence,
        warnings=warnings,
        cells_half=[0] * (columns * rows),
        cells_quarter=[0] * (columns * rows),
    )
    _count_palette_usage(result)
    return result


_STATED_SIZE = re.compile(r"(\d+)\s*w\s*[x×]\s*(\d+)\s*h\b", re.I)
""""Stitch count: 43w x 35h"."""


def _ruler_origin(
    page: Any, x0: float, y0: float, pitch: float, columns: int, rows: int
) -> tuple[int, int]:
    """(column, row) of the chart's first stitch among the squares, from the ruler
    numbers (each centred on the line it counts) above and left of them."""
    across: Counter[int] = Counter()
    down: Counter[int] = Counter()
    for wx0, wy0, wx1, wy1, text, *_ in page.get_text("words"):
        if not text.isdigit() or int(text) == 0:
            continue
        value = int(text)
        line_x = round(((wx0 + wx1) / 2 - x0) / pitch)
        line_y = round(((wy0 + wy1) / 2 - y0) / pitch)
        if wy1 <= y0 + 0.5 * pitch and 0 <= line_x <= columns:
            across[line_x - value] += 1
        elif wx1 <= x0 + 0.5 * pitch and 0 <= line_y <= rows:
            down[line_y - value] += 1
    first_column = across.most_common(1)[0][0] if across else 0
    first_row = down.most_common(1)[0][0] if down else 0
    return max(0, first_column), max(0, first_row)


def _key_rows(
    document: Any, dmc: dict[str, Any], grid_area: pymupdf.Rect, grid_page: int
) -> list[_KeyRow]:
    """Thread numbers with a colour swatch just to their left, in reading order. The
    first swatch row found for a number wins; numbers in the grid (rulers) are skipped."""
    found: list[tuple[int, int, _KeyRow]] = []
    for page in document:
        for x0, y0, x1, y1, text, *_ in page.get_text("words"):
            code = text.strip().lower()
            thread = dmc.get(code) or _specialty(code)
            if thread is None:
                continue
            word = pymupdf.Rect(x0, y0, x1, y1)
            if page.number == grid_page and word.intersects(grid_area):
                continue
            swatch = _swatch(page, word)
            if swatch is None:
                continue
            colour, box = swatch
            found.append(
                (
                    page.number,
                    round(box.x0),
                    _KeyRow(
                        code=thread.code,
                        name=thread.name,
                        rgb=colour,
                        location=SymbolGlyphLocation(
                            page_number=page.number + 1, bbox=(box.x0, box.y0, box.x1, box.y1)
                        ),
                    ),
                )
            )
    if not found:
        return []
    # A key's swatches line up in a column; other swatches (backstitch lines) don't
    # belong to it.
    column = Counter((page, x) for page, x, _ in found).most_common(1)[0][0]
    rows: list[_KeyRow] = []
    seen: set[str] = set()
    for page, x, row in found:
        if (page, x) == column and row.code.lower() not in seen:
            seen.add(row.code.lower())
            rows.append(row)
    return rows


def _swatch(page: Any, word: pymupdf.Rect) -> tuple[tuple[int, int, int], pymupdf.Rect] | None:
    """The colour of the swatch left of a word: the run of non-background pixels on the
    word's line, at most four line heights away, and its most common colour (the symbol
    drawn in it is smaller than the swatch)."""
    height = word.height
    strip = pymupdf.Rect(max(0, word.x0 - 4 * height), word.y0, word.x0 - 0.15 * height, word.y1)
    if strip.width <= 0:
        return None
    pixmap = page.get_pixmap(clip=strip, dpi=SAMPLE_DPI, alpha=False)
    width, rows = pixmap.width, pixmap.height
    if width < 4 or rows < 2:
        return None
    samples = pixmap.samples
    middle = rows // 2

    def pixel(x: int, y: int) -> tuple[int, int, int]:
        i = (y * width + x) * 3
        return samples[i], samples[i + 1], samples[i + 2]

    background = (255, 255, 255)
    # The page renders as exactly white; a white swatch is still a shade off it.
    marked = [x for x in range(width) if math.dist(pixel(x, middle), background) > 2]
    if not marked:
        return None
    # The swatch is what's marked within about two line heights of its right edge (a
    # white swatch is only its border).
    right = marked[-1]
    if width - right > 0.8 * width / 4:  # More than about a line height of gap: no swatch.
        return None
    left = min(x for x in marked if right - x <= 2 * rows)
    span = right - left + 1
    if span < 0.5 * rows:
        return None  # A thin mark (a dash, a bullet), not a swatch.
    # Most common colour inside the swatch, inset to skip its border.
    inset_x, inset_y = max(1, span // 6), max(1, rows // 6)
    counts: Counter[tuple[int, int, int]] = Counter(
        tuple(v // 8 * 8 + 4 for v in pixel(x, y))  # type: ignore[misc]
        for x in range(left + inset_x, right - inset_x + 1)
        for y in range(inset_y, rows - inset_y)
    )
    if not counts:
        return None
    colour = counts.most_common(1)[0][0]
    scale = strip.width / width
    box = pymupdf.Rect(strip.x0 + left * scale, strip.y0, strip.x0 + (right + 1) * scale, strip.y1)
    return colour, box
