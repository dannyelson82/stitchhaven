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

import hashlib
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

_NUMBER_RE = re.compile(
    r"^(?:([A-Za-z]+)\s+)?([A-Za-z]?\d+[A-Za-z]?|blanc|blank|ecru|white)$", re.I
)
_WHITE = {"blank": "blanc", "white": "blanc"}
"""DMC's white is "blanc"; FlossCross has written it "BLANK", others "White"."""


@dataclass
class _KeyRow:
    glyph: int | str
    """The symbol: a glyph id of the chart's font, or (older FlossCross, symbols drawn
    as pictures) a fingerprint of the picture's pixels."""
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
    key_pages = [i for i, page in enumerate(document) if _is_key_page(page)]
    # Each grid page with its squares: (box, symbol).
    grid_pages: list[tuple[_GridPage, list[tuple[tuple[float, ...], int | str]]]] = []
    if symbol_font is not None:
        key_rows = [
            row for i in key_pages for row in _key_rows(document[i], traces[i], symbol_font)
        ]
        for i, page in enumerate(document):
            if i in key_pages:
                continue
            spans = [s for s in traces[i] if s["font"] == symbol_font and len(s["chars"]) == 1]
            if len(spans) < MIN_GRID_SYMBOLS:
                continue
            grid = _lattice(page, i + 1)
            if grid is not None:
                squares: list[tuple[tuple[float, ...], int | str]] = [
                    (tuple(float(v) for v in s["bbox"]), int(s["chars"][0][1]))
                    for s in spans
                    if s["chars"][0][0] != 32
                ]
                grid_pages.append((grid, squares))
    else:
        # Older FlossCross: every square is a small picture of its symbol.
        fingerprints = _Fingerprints(document)
        key_rows = [row for i in key_pages for row in _picture_key_rows(document[i], fingerprints)]
        for i, page in enumerate(document):
            if i not in key_pages:
                found = _picture_grid(page, i + 1, fingerprints)
                if found is not None:
                    grid_pages.append(found)
    if not key_rows or not grid_pages:
        return None

    warnings: list[DetectionWarning] = []
    confidence = 1.0
    if len(grid_pages) > 1:
        for grid, _ in grid_pages:
            if not _place_by_rulers(document[grid.number - 1], grid):
                return None  # Can't tell where the page goes: leave it to the other readers.

    # Palette, in key order; a glyph listed twice can't be told apart.
    palette: list[TypeAPaletteEntry] = []
    by_glyph: dict[int | str, int] = {}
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
    for grid, squares in grid_pages:
        for (x0, y0, x1, y1), glyph in squares:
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
            code=(
                "detection.flosscross_read"
                if symbol_font is not None
                else "detection.flosscross_pictures_read"
            ),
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


class _Fingerprints:
    """A fingerprint of each picture's pixels, so the same symbol drawn as two separate
    pictures (one in the grid, one in the key) is recognised."""

    def __init__(self, document: Any) -> None:
        self.document = document
        self.known: dict[int, str] = {}

    def __call__(self, xref: int) -> str:
        if xref not in self.known:
            pixels = pymupdf.Pixmap(self.document, xref)  # type: ignore[no-untyped-call]
            self.known[xref] = hashlib.sha1(pixels.samples, usedforsecurity=False).hexdigest()
        return self.known[xref]


def _width(info: dict[str, Any]) -> float:
    return float(info["bbox"][2] - info["bbox"][0])


def _square_pictures(page: Any) -> list[dict[str, Any]]:
    """The page's pictures of the most common square size."""
    pictures = [
        info
        for info in page.get_image_info(xrefs=True)
        if info["xref"] and abs(_width(info) - (info["bbox"][3] - info["bbox"][1])) < 0.1
    ]
    if not pictures:
        return []
    sizes = Counter(round(info["bbox"][2] - info["bbox"][0], 1) for info in pictures)
    size = sizes.most_common(1)[0][0]
    return [p for p in pictures if round(p["bbox"][2] - p["bbox"][0], 1) == size]


def _picture_grid(
    page: Any, number: int, fingerprints: _Fingerprints
) -> tuple[_GridPage, list[tuple[tuple[float, ...], int | str]]] | None:
    """A grid page drawn as one picture per square: the lattice is where they sit."""
    pictures = _square_pictures(page)
    if len(pictures) < MIN_GRID_SYMBOLS:
        return None
    pitch = statistics.median(p["bbox"][2] - p["bbox"][0] for p in pictures)
    x0 = min(p["bbox"][0] for p in pictures)
    y0 = min(p["bbox"][1] for p in pictures)
    columns = round((max(p["bbox"][2] for p in pictures) - x0) / pitch)
    rows = round((max(p["bbox"][3] for p in pictures) - y0) / pitch)
    grid = _GridPage(
        number=number, x0=x0, y0=y0, pitch_x=pitch, pitch_y=pitch, columns=columns, rows=rows
    )
    squares: list[tuple[tuple[float, ...], int | str]] = [
        (tuple(float(v) for v in p["bbox"]), fingerprints(p["xref"])) for p in pictures
    ]
    return grid, squares


def _picture_key_rows(page: Any, fingerprints: _Fingerprints) -> list[_KeyRow]:
    """Key rows of older FlossCross: the symbol's picture, a colour swatch, then the
    thread number ("DMC 909"), its name and the stitch count."""
    pictures = _square_pictures(page)
    if not pictures:
        return []
    symbol_column = min(round(p["bbox"][0]) for p in pictures)
    lines: list[tuple[tuple[float, float, float, float], str]] = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = " ".join(s["text"].strip() for s in line["spans"] if s["text"].strip())
            if text:
                lines.append((tuple(line["bbox"]), text))
    rows = []
    for picture in pictures:
        x0, y0, x1, y1 = (float(v) for v in picture["bbox"])
        if round(x0) != symbol_column:
            continue  # The colour swatch.
        middle = (y0 + y1) / 2
        same_row = sorted(
            (
                (box, text)
                for box, text in lines
                if box[0] > x1 and abs((box[1] + box[3]) / 2 - middle) < (y1 - y0) / 2
            ),
            key=lambda item: item[0][0],
        )
        if not same_row:
            continue
        match = _NUMBER_RE.match(same_row[0][1])
        if match is None:
            continue
        name = [t for _, t in same_row[1:] if not t.isdigit()]  # The stitch count.
        brand = canonical_brand(match.group(1) or "DMC") or (match.group(1) or "")
        rows.append(
            _KeyRow(
                glyph=fingerprints(picture["xref"]),
                brand=brand,
                code=_WHITE.get(match.group(2).lower(), match.group(2)),
                name=" ".join(name),
                location=SymbolGlyphLocation(page_number=page.number + 1, bbox=(x0, y0, x1, y1)),
            )
        )
    rows.sort(key=lambda row: (row.location.page_number, row.location.bbox[1]))
    return rows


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
                code=_WHITE.get(match.group(2).lower(), match.group(2)),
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
