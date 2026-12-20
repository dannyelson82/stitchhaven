"""StitchHaven: reader for PDF charts exported from FlossCross (ADR 0016).

FlossCross (a free online chart designer) exports a "Pattern Keeper" PDF: grid pages
where every square is one character of the chart's own symbol font, drawn on a lattice
of thin lines (bold every 10), with ruler numbers along the top and left edge, and a
key page with three columns, "Symbol", "Number" (e.g. "DMC 310") and "Name".

The font's characters don't map to unique letters (two different symbols can both come
out as "o"), so symbols are matched by **glyph id** between the grid and the key, never
by the text extraction. Measured on a real FlossCross export (kept outside the repo):
one 150 x 150 grid page, 25 threads, every square a symbol, ruler labels centred on
every tenth line.

Returns the same result as the WinStitch/MacStitch reader (`app/type_a.py`), so the
import wizard, symbol previews and counts work unchanged. Never raises: `None` means
"not a FlossCross chart" and the other readers are tried.
"""

from __future__ import annotations

import re
import statistics
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf

from app.dmc_colors import FALLBACK_HEX
from app.schemas import DetectionWarning
from app.threads import BRAND_FILES, canonical_brand, shipped
from app.type_a import (
    FULL,
    SymbolGlyphLocation,
    TypeAPaletteEntry,
    TypeAResult,
    _count_palette_usage,
    _symbol_key,
)

MIN_GRID_SYMBOLS = 100
"""A page with fewer squares of the symbol font isn't a grid page."""

LATTICE_TOLERANCE = 0.2
"""Lines within this fraction of a square of the expected spot belong to the lattice."""

_NUMBER_RE = re.compile(r"^(?:([A-Za-z]+)\s+)?([A-Za-z]?\d+[A-Za-z]?|blanc|ecru|white)$", re.I)


@dataclass
class _KeyRow:
    glyph: int
    brand: str
    code: str
    name: str
    location: SymbolGlyphLocation


@dataclass
class _GridPage:
    number: int
    """1-based page number."""
    x0: float
    y0: float
    pitch_x: float
    pitch_y: float
    columns: int
    rows: int
    column_offset: int = 0
    row_offset: int = 0


def is_flosscross(document: Any) -> bool:
    creator = (document.metadata or {}).get("creator") or ""
    if creator.lower().startswith("flosscross"):
        return True
    last = document[document.page_count - 1].get_text() if document.page_count else ""
    return "Produced using FlossCross" in last


def detect_flosscross(pdf_path: Path) -> TypeAResult | None:
    try:
        with pymupdf.open(pdf_path) as document:  # type: ignore[no-untyped-call]
            if not is_flosscross(document):
                return None
            return _read(document)
    except Exception:  # pragma: no cover - defensive: other readers get their turn
        return None


def _read(document: Any) -> TypeAResult | None:
    traces = [page.get_texttrace() for page in document]
    symbol_font = _symbol_font(traces)
    if symbol_font is None:
        return None

    key_pages = [i for i, page in enumerate(document) if _is_key_page(page)]
    key_rows = [row for i in key_pages for row in _key_rows(document[i], traces[i], symbol_font)]
    if not key_rows:
        return None

    grid_pages: list[tuple[_GridPage, list[dict[str, Any]]]] = []
    for i, page in enumerate(document):
        if i in key_pages:
            continue
        spans = [s for s in traces[i] if s["font"] == symbol_font and len(s["chars"]) == 1]
        if len(spans) < MIN_GRID_SYMBOLS:
            continue
        grid = _lattice(page, i + 1)
        if grid is not None:
            grid_pages.append((grid, spans))
    if not grid_pages:
        return None

    warnings: list[DetectionWarning] = []
    confidence = 1.0
    if len(grid_pages) > 1:
        for grid, _ in grid_pages:
            if not _place_by_rulers(document[grid.number - 1], grid):
                return None  # Can't tell where the page goes: leave it to the other readers.

    # Palette, in key order; a glyph listed twice can't be told apart.
    palette: list[TypeAPaletteEntry] = []
    by_glyph: dict[int, int] = {}
    unknown_codes: list[str] = []
    ambiguous_codes: list[str] = []
    for row in key_rows:
        if row.glyph in by_glyph:
            ambiguous_codes.append(row.code)
            continue
        hex_value = _thread_hex(row.brand, row.code)
        if hex_value is None:
            unknown_codes.append(f"{row.brand} {row.code}".strip())
            hex_value = FALLBACK_HEX
        palette.append(
            TypeAPaletteEntry(
                code=row.code,
                name=row.name,
                symbol_key=_symbol_key(len(palette)),
                rgb_hex=hex_value,
                symbol_glyph=row.location,
                categories=(FULL,),
            )
        )
        by_glyph[row.glyph] = len(palette)

    columns = max(g.column_offset + g.columns for g, _ in grid_pages)
    rows = max(g.row_offset + g.rows for g, _ in grid_pages)
    cells = [0] * (columns * rows)
    unmatched = 0
    for grid, spans in grid_pages:
        for span in spans:
            code_point, glyph = span["chars"][0][0], span["chars"][0][1]
            if code_point == 32:
                continue
            x0, y0, x1, y1 = span["bbox"]
            column = int(((x0 + x1) / 2 - grid.x0) // grid.pitch_x)
            row_index = int(((y0 + y1) / 2 - grid.y0) // grid.pitch_y)
            if not (0 <= column < grid.columns and 0 <= row_index < grid.rows):
                continue  # A symbol outside the grid (a note, a ruler mark).
            index = by_glyph.get(glyph)
            if index is None:
                unmatched += 1
                continue
            cells[(grid.row_offset + row_index) * columns + grid.column_offset + column] = index

    warnings.append(
        DetectionWarning(
            code="detection.flosscross_read",
            params={"threads": len(palette), "pages": len(grid_pages)},
        )
    )
    if unknown_codes:
        warnings.append(
            DetectionWarning(
                code="type_a.unknown_dmc_codes",
                params={"count": len(unknown_codes), "codes": ", ".join(unknown_codes)},
            )
        )
        confidence -= min(0.1, 0.02 * len(unknown_codes))
    if ambiguous_codes:
        warnings.append(
            DetectionWarning(
                code="type_a.ambiguous_dmc_codes",
                params={"count": len(ambiguous_codes), "codes": ", ".join(ambiguous_codes)},
            )
        )
        confidence -= min(0.2, 0.05 * len(ambiguous_codes))
    if unmatched:
        warnings.append(
            DetectionWarning(code="detection.flosscross_unmatched", params={"count": unmatched})
        )
        confidence -= min(0.3, unmatched / max(1, columns * rows))

    result = TypeAResult(
        columns=columns,
        rows=rows,
        cells=cells,
        palette=palette,
        confidence=max(0.0, min(1.0, confidence)),
        warnings=warnings,
        cells_half=[0] * (columns * rows),
        cells_quarter=[0] * (columns * rows),
    )
    _count_palette_usage(result)
    return result


def _symbol_font(traces: list[list[dict[str, Any]]]) -> str | None:
    """The font of the squares: the one with the most one-character spans."""
    counts: Counter[str] = Counter(
        span["font"] for trace in traces for span in trace if len(span["chars"]) == 1
    )
    if not counts:
        return None
    font, count = counts.most_common(1)[0]
    return font if count >= MIN_GRID_SYMBOLS else None


def _is_key_page(page: Any) -> bool:
    words = {w[4] for w in page.get_text("words")}
    return {"Symbol", "Number", "Name"} <= words


def _key_rows(page: Any, trace: list[dict[str, Any]], symbol_font: str) -> list[_KeyRow]:
    """Each key row: a symbol of the chart's font, then on the same line (to its right)
    the thread number ("DMC 310") and its name."""
    lines: list[tuple[tuple[float, float, float, float], str]] = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            spans = [s for s in line["spans"] if s["font"] != symbol_font and s["text"].strip()]
            if spans:
                text = " ".join(s["text"].strip() for s in spans)
                lines.append((tuple(line["bbox"]), text))
    rows = []
    for span in trace:
        if span["font"] != symbol_font or len(span["chars"]) != 1:
            continue
        x0, y0, x1, y1 = (float(v) for v in span["bbox"])
        middle = (y0 + y1) / 2
        same_row = [
            (box, text)
            for box, text in lines
            if box[0] > x0 and abs((box[1] + box[3]) / 2 - middle) < 4.0
        ]
        same_row.sort(key=lambda item: item[0][0])
        if len(same_row) < 2:
            continue
        match = _NUMBER_RE.match(same_row[0][1])
        if match is None:
            continue
        brand = canonical_brand(match.group(1) or "DMC") or (match.group(1) or "")
        rows.append(
            _KeyRow(
                glyph=span["chars"][0][1],
                brand=brand,
                code=match.group(2),
                name=" ".join(t for _, t in same_row[1:]),
                location=SymbolGlyphLocation(page_number=page.number + 1, bbox=(x0, y0, x1, y1)),
            )
        )
    return rows


def _thread_hex(brand: str, code: str) -> str | None:
    if brand not in BRAND_FILES:
        return None
    wanted = code.strip().lower()
    for thread in shipped(brand):
        if thread.code.lower() == wanted:
            return thread.hex
    return None


def _regular_run(positions: list[float]) -> tuple[float, float, int] | None:
    """(first line, pitch, number of squares) of the longest evenly spaced run."""
    if len(positions) < 3:
        return None
    pitch = statistics.median(b - a for a, b in zip(positions, positions[1:], strict=False))
    if pitch <= 0:
        return None
    best: tuple[int, int] = (0, 0)
    start = 0
    for i in range(1, len(positions) + 1):
        if (
            i == len(positions)
            or abs(positions[i] - positions[i - 1] - pitch) > LATTICE_TOLERANCE * pitch
        ):
            if i - start > best[1] - best[0]:
                best = (start, i)
            start = i
    first, last = positions[best[0]], positions[best[1] - 1]
    squares = best[1] - best[0] - 1
    if squares < 2:
        return None
    return first, (last - first) / squares, squares


def _lattice(page: Any, number: int) -> _GridPage | None:
    vertical: list[float] = []
    horizontal: list[float] = []
    for drawing in page.get_drawings():
        for item in drawing["items"]:
            if item[0] != "l":
                continue
            a, b = item[1], item[2]
            if abs(a.x - b.x) < 0.01 and abs(a.y - b.y) > 0:
                vertical.append(round(a.x, 2))
            elif abs(a.y - b.y) < 0.01 and abs(a.x - b.x) > 0:
                horizontal.append(round(a.y, 2))
    xs = _regular_run(sorted(set(vertical)))
    ys = _regular_run(sorted(set(horizontal)))
    if xs is None or ys is None:
        return None
    return _GridPage(
        number=number,
        x0=xs[0],
        y0=ys[0],
        pitch_x=xs[1],
        pitch_y=ys[1],
        columns=xs[2],
        rows=ys[2],
    )


def _place_by_rulers(page: Any, grid: _GridPage) -> bool:
    """Where the page sits in the whole chart, from the ruler numbers along its top and
    left edges (each centred on the line it counts)."""
    column_offsets: list[int] = []
    row_offsets: list[int] = []
    for x0, y0, x1, y1, text, *_ in page.get_text("words"):
        if not text.isdigit():
            continue
        value = int(text)
        if y1 <= grid.y0 + 1:
            line = round(((x0 + x1) / 2 - grid.x0) / grid.pitch_x)
            column_offsets.append(value - line)
        elif x1 <= grid.x0 + 1:
            line = round(((y0 + y1) / 2 - grid.y0) / grid.pitch_y)
            row_offsets.append(value - line)
    if not column_offsets or not row_offsets:
        return False
    grid.column_offset = Counter(column_offsets).most_common(1)[0][0]
    grid.row_offset = Counter(row_offsets).most_common(1)[0][0]
    return grid.column_offset >= 0 and grid.row_offset >= 0
