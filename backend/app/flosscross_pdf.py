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
import math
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
    blend_code: str | None = None
    """A blend's second thread (same brand), from a table key (ADR 0021)."""
    blend_name: str | None = None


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


def detect_symbol_key_chart(pdf_path: Path) -> TypeAResult | None:
    """Any PDF chart built like a FlossCross one (a symbol font, ruler numbers, a key
    of symbols and thread numbers), FlossCross or not: the second opinion the import
    asks for when type A leaves symbols unrecognised (ADR 0021)."""
    try:
        with pymupdf.open(pdf_path) as document:  # type: ignore[no-untyped-call]
            return _read(document)
    except Exception:  # pragma: no cover - defensive
        return None


def _read(document: Any) -> TypeAResult | None:
    traces = [page.get_texttrace() for page in document]
    symbol_font = _symbol_font(traces)
    key_pages = [i for i, page in enumerate(document) if _is_key_page(page)]
    # Each grid page with its squares: (box, symbol).
    grid_pages: list[tuple[_GridPage, list[tuple[tuple[float, ...], int | str]]]] = []
    key_rows: list[_KeyRow] = []
    if symbol_font is not None:
        key_rows = [
            row
            for i in key_pages
            for row in (
                _table_key_rows(document[i], traces[i], symbol_font)
                if _is_table_key(document[i])
                else _key_rows(document[i], traces[i], symbol_font)
            )
        ]
        for i, page in enumerate(document):
            if i in key_pages:
                continue
            # One square per character: FlossCross writes one per piece of text, a PDF
            # re-saved by text recognition writes runs of them.
            squares: list[tuple[tuple[float, ...], int | str]] = [
                (tuple(float(v) for v in char[3]), int(char[1]))
                for span in traces[i]
                if span["font"] == symbol_font
                for char in span["chars"]
                if char[0] != 32
            ]
            if len(squares) < MIN_GRID_SYMBOLS:
                continue
            grid = _lattice(page, i + 1)
            if grid is not None:
                _cover(grid, squares)
                grid_pages.append((grid, squares))
    if not key_rows or not grid_pages:
        # Older FlossCross: every square is a small picture of its symbol.
        grid_pages = []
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
        if row.blend_code is not None:
            second = _thread_hex(row.brand, row.blend_code)
            hex_value = _mix(hex_value, second) if hex_value and second else None
        if hex_value is None:
            unknown_codes.append(f"{row.brand} {row.code}".strip())
            hex_value = FALLBACK_HEX
        palette.append(
            TypeAPaletteEntry(
                code=row.code,
                name=row.name if row.blend_name is None else f"{row.name} + {row.blend_name}",
                symbol_key=_symbol_key(len(palette)),
                rgb_hex=hex_value,
                symbol_glyph=row.location,
                categories=(FULL,),
                blend_code=row.blend_code,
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
    """The font of the squares: the one with the most characters in pieces of text
    without spaces (one symbol each in FlossCross, runs of them in a PDF re-saved by
    text recognition; sentences have spaces)."""
    counts: Counter[str] = Counter()
    for trace in traces:
        for span in trace:
            if all(char[0] != 32 for char in span["chars"]):
                counts[span["font"]] += len(span["chars"])
    if not counts:
        return None
    font, count = counts.most_common(1)[0]
    return font if count >= MIN_GRID_SYMBOLS else None


def _is_key_page(page: Any) -> bool:
    words = {w[4] for w in page.get_text("words")}
    return {"Symbol", "Number"} <= words and bool({"Name", "Color"} & words)


def _is_table_key(page: Any) -> bool:
    """A key with "Strands" or "Type" columns (PCStitch's layout), not FlossCross's."""
    words = {w[4] for w in page.get_text("words")}
    return bool({"Strands", "Type"} & words)


def _mix(first: str, second: str) -> str:
    """The colour of a blend: halfway between its two threads."""
    a = [int(first[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(second[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{(x + y) // 2:02x}" for x, y in zip(a, b, strict=True))


def _table_key_rows(page: Any, trace: list[dict[str, Any]], symbol_font: str) -> list[_KeyRow]:
    """Rows of a table key, "Symbol | Strands | Type | Number | Color" (PCStitch's
    layout). A blend has two numbers and two colour names stacked in its row, with its
    symbol between them, so a row runs halfway to the symbols above and below."""
    words = page.get_text("words")
    heads = {w[4]: w for w in words if w[4] in ("Symbol", "Type", "Number", "Color", "Name")}
    if not {"Symbol", "Number"} <= heads.keys():
        return []
    number_x = heads["Number"][0]
    name_head = heads.get("Color") or heads.get("Name")
    type_head = heads.get("Type")
    symbols = sorted(
        (
            (tuple(float(v) for v in span["bbox"]), span["chars"][0][1])
            for span in trace
            if span["font"] == symbol_font
            and len(span["chars"]) == 1
            and span["bbox"][1] > heads["Symbol"][3]
        ),
        key=lambda item: item[0][1],
    )
    centres = [(box[1] + box[3]) / 2 for box, _ in symbols]
    rows = []
    for k, (box, glyph) in enumerate(symbols):
        up = centres[k] - centres[k - 1] if k else None
        down = centres[k + 1] - centres[k] if k + 1 < len(symbols) else None
        up = up or down or 3 * (box[3] - box[1])
        down = down or up
        top, bottom = centres[k] - up / 2, centres[k] + down / 2
        band = [w for w in words if top <= (w[1] + w[3]) / 2 < bottom]
        numbers = [w[4] for w in sorted(band, key=lambda w: w[1]) if abs(w[0] - number_x) < 25]
        if not 1 <= len(numbers) <= 2 or _NUMBER_RE.match(numbers[0]) is None:
            continue
        names: list[str] = []
        if name_head is not None:
            lines: dict[int, list[Any]] = {}
            for w in band:
                if w[0] >= name_head[0] - 2:
                    lines.setdefault(round(w[1]), []).append(w)
            names = [
                " ".join(w[4] for w in sorted(line, key=lambda w: w[0]))
                for _, line in sorted(lines.items())
            ]
        brand_words = (
            [w[4] for w in band if abs(w[0] - type_head[0]) < 25] if type_head is not None else []
        )
        brand = canonical_brand(brand_words[0] if brand_words else "DMC") or "DMC"
        codes = [_WHITE.get(n.lower(), n) for n in numbers]
        rows.append(
            _KeyRow(
                glyph=glyph,
                brand=brand,
                code=codes[0],
                name=names[0] if names else "",
                location=SymbolGlyphLocation(
                    page_number=page.number + 1, bbox=(box[0], box[1], box[2], box[3])
                ),
                blend_code=codes[1] if len(codes) == 2 else None,
                blend_name=(names[1] if len(names) > 1 else "") if len(codes) == 2 else None,
            )
        )
    return rows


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


def _cover(grid: _GridPage, squares: list[tuple[tuple[float, ...], int | str]]) -> None:
    """Widen the lattice to every symbol on the page: a re-saved PDF can lose a few grid
    lines, which cuts the evenly spaced run short."""
    if not squares:
        return
    columns = [((b[0] + b[2]) / 2 - grid.x0) / grid.pitch_x for b, _ in squares]
    rows = [((b[1] + b[3]) / 2 - grid.y0) / grid.pitch_y for b, _ in squares]
    left, top = math.floor(min(columns)), math.floor(min(rows))
    if left < 0:
        grid.x0 += left * grid.pitch_x
        grid.columns -= left
    if top < 0:
        grid.y0 += top * grid.pitch_y
        grid.rows -= top
    grid.columns = max(grid.columns, math.floor(max(columns)) + 1 - min(0, left))
    grid.rows = max(grid.rows, math.floor(max(rows)) + 1 - min(0, top))


def _place_by_rulers(page: Any, grid: _GridPage) -> bool:
    """Where the page sits in the whole chart, from the ruler numbers along its top and
    left edges (each centred on the line it counts). Only numbers just outside the grid
    count (not a page heading), and a label at either end of a ruler can be pushed
    inwards to fit the page, so the others are trusted first."""
    column_offsets: list[tuple[int, bool]] = []
    row_offsets: list[tuple[int, bool]] = []
    for x0, y0, x1, y1, text, *_ in page.get_text("words"):
        if not text.isdigit():
            continue
        value = int(text)
        if grid.y0 - 3 * grid.pitch_y <= y1 <= grid.y0 + 1:
            where = ((x0 + x1) / 2 - grid.x0) / grid.pitch_x
            inner = 0.75 < where < grid.columns - 0.75
            column_offsets.append((value - round(where), inner))
        elif grid.x0 - 6 * grid.pitch_x <= x1 <= grid.x0 + 1:
            where = ((y0 + y1) / 2 - grid.y0) / grid.pitch_y
            inner = 0.75 < where < grid.rows - 0.75
            row_offsets.append((value - round(where), inner))
    if not column_offsets or not row_offsets:
        return False
    grid.column_offset = _most_trusted(column_offsets)
    grid.row_offset = _most_trusted(row_offsets)
    return grid.column_offset >= 0 and grid.row_offset >= 0


def _most_trusted(offsets: list[tuple[int, bool]]) -> int:
    inner = [offset for offset, is_inner in offsets if is_inner]
    return Counter(inner or [offset for offset, _ in offsets]).most_common(1)[0][0]
