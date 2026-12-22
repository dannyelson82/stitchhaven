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

from app.dmc_codes import find
from app.dmc_colors import FALLBACK_HEX, display_hex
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
MIN_PAGE_SYMBOLS = 10
MIN_KEY_PAGE_GRID = 20
"""A key page holds a whole chart too only with a grid at least this many squares."""
"""A grid page of a chart in the symbol font can be a narrow strip (the last columns):
fewer symbols, but it still needs a lattice and ruler numbers."""
"""A page with fewer squares of the symbol font isn't a grid page."""

LATTICE_TOLERANCE = 0.2
MAX_MISSING_LINES = 4
"""Gap, in squares, beyond which a line on the grid's spacing isn't part of it."""
"""Lines within this fraction of a square of the expected spot belong to the lattice."""

_NUMBER_RE = re.compile(
    r"^(?:([A-Za-z]+)\s+)?([A-Za-z]?\d+[A-Za-z]?|blanc|blank|ecru|white)$", re.I
)
_WHITE = {"blank": "blanc", "white": "blanc"}
"""DMC's white is "blanc"; FlossCross has written it "BLANK", others "White"."""


@dataclass(frozen=True)
class _SymbolFonts:
    """The chart's symbol font, and any other font used only for single symbols (a
    chart can write one symbol in a second font: Cross Stitch Pro's "#")."""

    main: str
    others: frozenset[str] = frozenset()

    def __contains__(self, font: object) -> bool:
        return font == self.main or font in self.others

    def glyph(self, font: str, code: int) -> int | str:
        """A symbol's identity: its glyph id, with the font's name in any other font."""
        return code if font == self.main else f"{font}:{code}"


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
    main_font = _symbol_font(traces)
    key_pages = [i for i, page in enumerate(document) if _is_key_page(page)]
    # A key running onto the next page, without its headings there.
    for i in list(key_pages):
        if i + 1 < len(document) and i + 1 not in key_pages:
            following = document[i + 1]
            if (
                sum(w[4] == "DMC" for w in following.get_text("words")) >= 2
                and _lattice(following, i + 2) is None
            ):
                key_pages.append(i + 1)
    symbol_font = (
        _SymbolFonts(main_font, _other_symbol_fonts(traces, main_font, key_pages))
        if main_font
        else None
    )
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
        if not key_rows:
            key_rows = [row for page in document for row in _picture_column_rows(page)]
        for i, page in enumerate(document):
            # A key page is a chart page too when it also holds a whole grid of symbols
            # (a one-page chart with its key beside it).
            whole_grid = i in key_pages or any(
                row.location.page_number == i + 1 for row in key_rows
            )
            # One square per character: FlossCross writes one per piece of text, a PDF
            # re-saved by text recognition writes runs of them.
            squares: list[tuple[tuple[float, ...], int | str]] = [
                (tuple(float(v) for v in char[3]), symbol_font.glyph(span["font"], int(char[1])))
                for span in traces[i]
                if span["font"] in symbol_font
                for char in span["chars"]
                if char[0] != 32
            ]
            if len(squares) < (MIN_GRID_SYMBOLS if whole_grid else MIN_PAGE_SYMBOLS):
                continue
            grid = _lattice(page, i + 1)
            if grid is not None and whole_grid:
                if min(grid.columns, grid.rows) < MIN_KEY_PAGE_GRID:
                    continue
                # Only the squares on the grid: not the key's own symbols beside it.
                squares = [
                    (box, glyph)
                    for box, glyph in squares
                    if grid.x0 <= (box[0] + box[2]) / 2 <= grid.x0 + grid.columns * grid.pitch_x
                    and grid.y0 <= (box[1] + box[3]) / 2 <= grid.y0 + grid.rows * grid.pitch_y
                ]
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
    stated = _stated_size(document)
    if len(grid_pages) > 1 and not _place_pages(document, [g for g, _ in grid_pages], stated):
        return None  # Can't tell where the pages go: leave it to the other readers.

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
            hex_value = display_hex(row.code) if row.brand == "DMC" else FALLBACK_HEX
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
    _match_shapes(document, key_rows, grid_pages, by_glyph)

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
    # The drawn grid of an end page can run past the last stitches.
    cropped = _crop(cells, columns, rows, stated) if stated else None
    if cropped is not None and stated is not None:
        cells, (columns, rows) = cropped, stated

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
    if len(pictures) < MIN_PAGE_SYMBOLS:
        return None
    pitch = statistics.median(p["bbox"][2] - p["bbox"][0] for p in pictures)
    squares: list[tuple[tuple[float, ...], int | str]] = [
        (tuple(float(v) for v in p["bbox"]), fingerprints(p["xref"])) for p in pictures
    ]
    x0 = min(p["bbox"][0] for p in pictures)
    y0 = min(p["bbox"][1] for p in pictures)
    x1 = max(p["bbox"][2] for p in pictures)
    y1 = max(p["bbox"][3] for p in pictures)
    # The drawn grid, when it holds every stitch and more: the stitches may start well
    # inside it, and the ruler numbers sit along the grid's edge, not the stitches'.
    # (When the stitches fill the page, they place the grid exactly by themselves.)
    lattice = _lattice(page, number)
    if (
        lattice is not None
        and abs(lattice.pitch_x - pitch) < LATTICE_TOLERANCE * pitch
        and lattice.x0 <= x0 + pitch / 2
        and lattice.y0 <= y0 + pitch / 2
        and lattice.x0 + lattice.columns * lattice.pitch_x >= x1 - pitch / 2
        and lattice.y0 + lattice.rows * lattice.pitch_y >= y1 - pitch / 2
    ):
        # Drawn grid lines show it's a chart page, even with few stitches on it (the
        # chart's last rows).
        return lattice, squares
    if len(pictures) < MIN_GRID_SYMBOLS:
        return None
    columns = round((x1 - x0) / pitch)
    rows = round((y1 - y0) / pitch)
    grid = _GridPage(
        number=number, x0=x0, y0=y0, pitch_x=pitch, pitch_y=pitch, columns=columns, rows=rows
    )
    return grid, squares


def _picture_column_rows(page: Any) -> list[_KeyRow]:
    """A key headed "DMC | Anchor | Stitch Count" (no "Symbol" heading), each row's
    symbol shown as a small picture left of its DMC number. The pictures are paired
    with the chart's symbols by how they look (`_match_shapes`)."""
    words = page.get_text("words")
    heads = [w for w in words if w[4] == "DMC"]
    others = {w[4] for w in words}
    if not heads or not ({"Anchor", "Count"} & others):
        return []
    pictures = [
        info
        for info in page.get_image_info()
        if 6 < info["bbox"][2] - info["bbox"][0] < 30 and 6 < info["bbox"][3] - info["bbox"][1] < 30
    ]
    rows: list[_KeyRow] = []
    for head in heads:
        if not any(
            abs(w[1] - head[1]) < 2 and w[4] in ("Anchor", "Stitch", "Count") for w in words
        ):
            continue  # "DMC" in a sentence, not a column heading.
        column = [w for w in words if abs(w[0] - head[0]) < 12 and w[1] > head[3]]
        for info in pictures:
            x0, y0, x1, y1 = (float(v) for v in info["bbox"])
            if not (x1 <= head[0] and head[0] - x1 < 40 and y0 > head[3]):
                continue
            middle = (y0 + y1) / 2
            number = next(
                (w[4] for w in column if abs((w[1] + w[3]) / 2 - middle) < (y1 - y0) / 2), None
            )
            if number is None or _NUMBER_RE.match(number) is None:
                continue
            code = _WHITE.get(number.lower(), number)
            rows.append(
                _KeyRow(
                    glyph=f"picture:{page.number}:{x0:.1f}:{y0:.1f}",
                    brand="DMC",
                    code=code,
                    name=_thread_name("DMC", code),
                    location=SymbolGlyphLocation(
                        page_number=page.number + 1, bbox=(x0, y0, x1, y1)
                    ),
                )
            )
    rows.sort(key=lambda row: row.location.bbox[1])
    return rows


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


def _symbol_like(span: dict[str, Any]) -> bool:
    """A piece of text that can be symbols: no spaces (one symbol each in FlossCross,
    runs of them in a PDF re-saved by text recognition), or single characters with
    spaces between them (MacStitch's "c c I c"). Sentences have words."""
    codes = [char[0] for char in span["chars"]]
    if 32 not in codes:
        return True
    return all(len(word) == 1 for word in "".join(map(chr, codes)).split())


def _other_symbol_fonts(
    traces: list[list[dict[str, Any]]], main: str, key_pages: list[int]
) -> frozenset[str]:
    """Other fonts that look like symbols: used both in the key and on the chart, only
    in text that can be symbols (`_symbol_like`; sentences and page headings aren't),
    and not a ruler's font (several of 10, 20, 30, …). A chart's label written without
    spaces ("centralline") isn't in the key."""
    rejected: set[str] = set()
    tens: dict[str, set[int]] = {}
    in_key: set[str] = set()
    on_chart: set[str] = set()
    for number, trace in enumerate(traces):
        for span in trace:
            text = "".join(chr(c[0]) for c in span["chars"] if c[0] != 32)
            if not text:
                continue
            if not _symbol_like(span):
                rejected.add(span["font"])
                continue
            if text.isascii() and text.isdigit() and int(text) >= 10 and int(text) % 10 == 0:
                tens.setdefault(span["font"], set()).add(int(text))
            (in_key if number in key_pages else on_chart).add(span["font"])
    rulers = {font for font, values in tens.items() if len(values) >= 3}
    return frozenset((in_key & on_chart) - rejected - rulers - {main})


def _symbol_font(traces: list[list[dict[str, Any]]]) -> str | None:
    """The font of the squares: the one with the most characters in pieces of text
    that look like symbols (`_symbol_like`)."""
    counts: Counter[str] = Counter()
    for trace in traces:
        for span in trace:
            if _symbol_like(span):
                counts[span["font"]] += sum(1 for char in span["chars"] if char[0] != 32)
    if not counts:
        return None
    font, count = counts.most_common(1)[0]
    return font if count >= MIN_GRID_SYMBOLS else None


def _is_key_page(page: Any) -> bool:
    words = {w[4] for w in page.get_text("words")}
    return (
        ({"Symbol", "Number"} <= words and bool({"Name", "Color"} & words))
        or _is_no_color_key(words)
        # MacStitch: "Number | Name", the symbol column without a heading.
        or ({"Number", "Name", "DMC"} <= words and "Symbol" not in words)
    )


def _is_no_color_key(words: set[str]) -> bool:
    """A key headed "Symbol | No. color | No. of threads", often in groups side by side."""
    return {"Symbol", "No.", "color"} <= words and "Number" not in words


def _is_table_key(page: Any) -> bool:
    """A key with "Strands" or "Type" columns (PCStitch's layout), or a "No. color" key;
    not FlossCross's."""
    words = {w[4] for w in page.get_text("words")}
    return bool({"Strands", "Type"} & words) or _is_no_color_key(words)


def _mix(first: str, second: str) -> str:
    """The colour of a blend: halfway between its two threads."""
    a = [int(first[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(second[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{(x + y) // 2:02x}" for x, y in zip(a, b, strict=True))


_OTHER_STITCHES = {"Back", "Straight", "French", "Bead", "Beads", "Knot", "Knots", "Specialty"}
"""Words in the title of a key table for stitches other than full crosses."""


def _table_key_rows(
    page: Any, trace: list[dict[str, Any]], symbol_font: _SymbolFonts
) -> list[_KeyRow]:
    """Rows of a table key, "Symbol | Strands | Type | Number | Color" (PCStitch's
    layout) or "Symbol | No. color | No. of threads". A page can have several tables,
    each under its own heading ("Floss Used for Full Stitches:", "Back Stitch."): only
    full-stitch tables count. A heading line can hold several tables side by side, one
    per "Symbol"."""
    words = page.get_text("words")
    heads_by_line: dict[int, list[Any]] = {}
    for w in words:
        if w[4] == "Symbol":
            line = next((k for k in heads_by_line if abs(k - w[1]) < 2), round(w[1]))
            heads_by_line.setdefault(line, []).append(w)
    lines = sorted(heads_by_line)
    rows: list[_KeyRow] = []
    for k, line in enumerate(lines):
        symbol_heads = sorted(heads_by_line[line], key=lambda w: w[0])
        first = symbol_heads[0]
        height = first[3] - first[1]
        title = {w[4].rstrip(":.") for w in words if first[1] - 3 * height <= w[1] < first[1] - 1}
        if title & _OTHER_STITCHES and "Full" not in title:
            continue
        bottom = lines[k + 1] - 2 * height if k + 1 < len(lines) else page.rect.height
        for j, symbol_head in enumerate(symbol_heads):
            left = symbol_head[0] - 2
            right = symbol_heads[j + 1][0] - 2 if j + 1 < len(symbol_heads) else page.rect.width
            group = [w for w in words if left <= w[0] < right]
            header = [w for w in group if abs(w[1] - first[1]) < 2]
            heads = {
                w[4]: w for w in header if w[4] in ("Symbol", "Type", "Number", "Color", "Name")
            }
            for a, b in zip(header, header[1:], strict=False):
                if a[4] == "No." and b[4] == "color" and "Number" not in heads:
                    heads["Number"] = a
            section = [w for w in group if first[3] <= w[1] < bottom]
            rows += _table_section_rows(
                page, section, trace, symbol_font, heads, bottom, (left, right)
            )
    return rows


def _overlap(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _drawn_symbols(
    page: Any, top: float, bottom: float, left: float, right: float
) -> list[tuple[tuple[float, float, float, float], str]]:
    """Symbols drawn as filled shapes in a key's Symbol column, not written in the
    chart's font: matched to the grid's symbols by how they look (`_match_shapes`)."""
    found = []
    for drawing in page.get_drawings():
        rect = drawing["rect"]
        if (
            drawing.get("fill") is not None
            and any(item[0] != "re" for item in drawing["items"])  # a shape, not a swatch
            and 3 < rect.width < 20
            and 3 < rect.height < 20
            and left <= rect.x0
            and rect.x1 <= right
            and top < rect.y0 < bottom
        ):
            box = (rect.x0, rect.y0, rect.x1, rect.y1)
            found.append((box, f"shape:{page.number}:{rect.x0:.1f}:{rect.y0:.1f}"))
    return found


def _table_section_rows(
    page: Any,
    words: list[Any],
    trace: list[dict[str, Any]],
    symbol_font: _SymbolFonts,
    heads: dict[str, Any],
    bottom: float,
    span_x: tuple[float, float] = (0.0, float("inf")),
) -> list[_KeyRow]:
    """One table's rows. A blend has two numbers and two colour names stacked in its
    row, with its symbol between them, so a row runs halfway to the symbols above and
    below."""
    if not {"Symbol", "Number"} <= heads.keys():
        return []
    number_x = heads["Number"][0]
    name_head = heads.get("Color") or heads.get("Name")
    type_head = heads.get("Type")
    symbol_right = number_x - 2
    written: list[tuple[tuple[float, ...], int | str]] = [
        (
            tuple(float(v) for v in span["bbox"]),
            symbol_font.glyph(span["font"], span["chars"][0][1]),
        )
        for span in trace
        if span["font"] in symbol_font
        and len(span["chars"]) == 1
        and heads["Symbol"][3] < span["bbox"][1] < bottom
        and span_x[0] <= span["bbox"][0] < min(span_x[1], symbol_right)
    ]
    drawn: list[tuple[tuple[float, ...], int | str]] = [
        (box, glyph)
        for box, glyph in _drawn_symbols(
            page, heads["Symbol"][3], bottom, span_x[0], min(span_x[1], symbol_right)
        )
        if not any(_overlap(box, other) for other, _ in written)
    ]
    symbols = sorted(written + drawn, key=lambda item: item[0][1])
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
                name=names[0] if names else _thread_name(brand, codes[0]),
                location=SymbolGlyphLocation(
                    page_number=page.number + 1, bbox=(box[0], box[1], box[2], box[3])
                ),
                blend_code=codes[1] if len(codes) == 2 else None,
                blend_name=(names[1] if len(names) > 1 else "") if len(codes) == 2 else None,
            )
        )
    return rows


def _key_rows(page: Any, trace: list[dict[str, Any]], symbol_font: _SymbolFonts) -> list[_KeyRow]:
    """Each key row: a symbol of the chart's font, then on the same line (to its right)
    the thread number ("DMC 310") and its name."""
    lines: list[tuple[tuple[float, float, float, float], str]] = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            spans = [s for s in line["spans"] if s["font"] not in symbol_font and s["text"].strip()]
            if spans:
                text = " ".join(s["text"].strip() for s in spans)
                lines.append((tuple(line["bbox"]), text))
    rows = []
    for span in trace:
        if span["font"] not in symbol_font or len(span["chars"]) != 1:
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
        texts = [t for _, t in same_row]
        match = _NUMBER_RE.match(texts[0])
        if match is None and len(texts) > 2:
            # The brand and the number in columns of their own ("DMC" | "310").
            texts = [f"{texts[0]} {texts[1]}", *texts[2:]]
            match = _NUMBER_RE.match(texts[0])
        if match is None:
            continue
        brand = canonical_brand(match.group(1) or "DMC") or (match.group(1) or "")
        rows.append(
            _KeyRow(
                glyph=symbol_font.glyph(span["font"], span["chars"][0][1]),
                brand=brand,
                code=_WHITE.get(match.group(2).lower(), match.group(2)),
                name=" ".join(texts[1:]),
                location=SymbolGlyphLocation(page_number=page.number + 1, bbox=(x0, y0, x1, y1)),
            )
        )
    return rows


def _thread_name(brand: str, code: str) -> str:
    """A thread's name from the shipped catalogue, for keys that only list numbers."""
    if brand == "DMC":  # every DMC spelling and specialty line (ADR 0037)
        dmc = find(code)
        return dmc.name if dmc is not None else ""
    if brand in BRAND_FILES:
        wanted = code.strip().lower()
        for thread in shipped(brand):
            if thread.code.lower() == wanted:
                return thread.name
    return ""


def _thread_hex(brand: str, code: str) -> str | None:
    if brand == "DMC":  # exact colours only; approximate ones are flagged (ADR 0037)
        dmc = find(code)
        return dmc.hex if dmc is not None and dmc.exact else None
    if brand not in BRAND_FILES:
        return None
    wanted = code.strip().lower()
    for thread in shipped(brand):
        if thread.code.lower() == wanted:
            return thread.hex
    return None


def _regular_run(positions: list[float]) -> tuple[float, float, int] | None:
    """(first line, pitch, number of squares) of the evenly spaced lines. The pitch is
    the most common gap; every line on that spacing counts, even with lines missing in
    between (a re-saved PDF can lose some), and lines off it (a frame) don't."""
    if len(positions) < 3:
        return None
    gaps = [round(b - a, 1) for a, b in zip(positions, positions[1:], strict=False)]
    common = Counter(g for g in gaps if g > 0).most_common(1)
    if not common:
        return None
    rough = common[0][0]
    close = [
        b - a
        for a, b in zip(positions, positions[1:], strict=False)
        if abs(b - a - rough) <= LATTICE_TOLERANCE * rough
    ]
    pitch = statistics.median(close)
    # The lattice: the largest set of lines a whole number of pitches apart.
    best: list[float] = []
    for anchor in positions:
        on = [
            p
            for p in positions
            if abs((p - anchor) / pitch - round((p - anchor) / pitch)) < LATTICE_TOLERANCE
        ]
        if len(on) > len(best):
            best = on
    # Lines can go missing, but a line far beyond the rest (a page frame that happens
    # to fall on the spacing) isn't part of the grid: keep the longest stretch.
    stretches: list[list[float]] = [[best[0]]] if best else []
    for p in best[1:]:
        if p - stretches[-1][-1] > MAX_MISSING_LINES * pitch * (1 + LATTICE_TOLERANCE):
            stretches.append([])
        stretches[-1].append(p)
    best = max(stretches, key=len) if stretches else []
    if len(best) < 3:
        return None
    first, last = best[0], best[-1]
    squares = round((last - first) / pitch)
    if squares < 2:
        return None
    return first, (last - first) / squares, squares


def _long_lines(lengths: Counter[float]) -> list[float]:
    """Positions whose drawn length is at least half the typical one (most lines on a
    grid page are grid lines; lines drawn over them can make a few look longer)."""
    if not lengths:
        return []
    typical = statistics.median(lengths.values())
    return sorted(p for p, length in lengths.items() if length >= typical / 2)


def _lattice(page: Any, number: int) -> _GridPage | None:
    # Total drawn length at each position: grid lines run the whole grid, while
    # backstitches drawn as short lines, or leftovers off the page, don't.
    vertical: Counter[float] = Counter()
    horizontal: Counter[float] = Counter()
    width, height = page.rect.width, page.rect.height
    for drawing in page.get_drawings():
        if "s" not in (drawing.get("type") or "s"):
            # A filled shape's edges (a coloured square behind a symbol) aren't grid
            # lines: grid lines are drawn as strokes.
            continue
        for item in drawing["items"]:
            if item[0] != "l":
                continue
            a, b = item[1], item[2]
            if abs(a.x - b.x) < 0.01 and abs(a.y - b.y) > 0 and 0 <= a.x <= width:
                vertical[round(a.x, 2)] += abs(a.y - b.y)
            elif abs(a.y - b.y) < 0.01 and abs(a.x - b.x) > 0 and 0 <= a.y <= height:
                horizontal[round(a.y, 2)] += abs(a.x - b.x)
    xs = _regular_run(_long_lines(vertical))
    ys = _regular_run(_long_lines(horizontal))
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


_Label = tuple[int, int, bool]
"""A ruler label: (its number, the grid line it marks, whether it's clear of the ends)."""


def _ruler_labels(page: Any, grid: _GridPage) -> tuple[list[_Label], list[_Label]]:
    """The ruler numbers along the top and left of a grid page. Only numbers just
    outside the grid count, and only those on the ruler's own line (not a page
    heading such as "Page 1")."""
    top: dict[int, list[_Label]] = {}
    side: dict[int, list[_Label]] = {}
    for x0, y0, x1, y1, text, *_ in page.get_text("words"):
        if not (text.isascii() and text.isdigit()):
            continue
        value = int(text)
        if grid.y0 - 3 * grid.pitch_y <= y1 <= grid.y0 + 1:
            where = ((x0 + x1) / 2 - grid.x0) / grid.pitch_x
            label = (value, _ruler_line(where, grid.columns), 0.75 < where < grid.columns - 0.75)
            top.setdefault(round(y1), []).append(label)
        elif grid.x0 - 6 * grid.pitch_x <= x1 <= grid.x0 + 1:
            where = ((y0 + y1) / 2 - grid.y0) / grid.pitch_y
            label = (value, _ruler_line(where, grid.rows), 0.75 < where < grid.rows - 0.75)
            side.setdefault(round(x1), []).append(label)
    return (
        max(top.values(), key=len) if top else [],
        max(side.values(), key=len) if side else [],
    )


def _falls(labels: list[_Label]) -> bool:
    """The numbers get smaller along the ruler: it counts from the chart's centre, and
    this page is before it."""
    ordered = [value for value, _, _ in sorted(labels, key=lambda label: label[1])]
    return len(ordered) >= 2 and ordered[0] > ordered[-1]


def _offset(labels: list[_Label], centre: int | None) -> int | None:
    """Where the page's first line sits in the chart. A ruler either counts lines from
    the chart's edge, or (when `centre` is given) squares outwards from the centre line,
    each number at the square's far edge."""
    if not labels:
        return None
    if centre is None:
        return _most_trusted([(value - line, inner) for value, line, inner in labels])
    if len(labels) < 2:
        return None
    if _falls(labels):
        return _most_trusted([(centre - value - line + 1, inner) for value, line, inner in labels])
    return _most_trusted([(centre + value - line, inner) for value, line, inner in labels])


def _place_pages(document: Any, grids: list[_GridPage], stated: tuple[int, int] | None) -> bool:
    """Set every grid page's place in the chart from its rulers."""
    labels = [_ruler_labels(document[grid.number - 1], grid) for grid in grids]
    centres: list[int | None] = []
    for axis in (0, 1):
        if any(_falls(page_labels[axis]) for page_labels in labels):
            if stated is None:
                return False  # Counted from the centre, but the chart's size isn't given.
            centres.append(stated[axis] // 2)
        else:
            centres.append(None)
    for grid, (top, side) in zip(grids, labels, strict=True):
        column_offset = _offset(top, centres[0])
        row_offset = _offset(side, centres[1])
        if column_offset is None or row_offset is None or column_offset < 0 or row_offset < 0:
            return False
        grid.column_offset, grid.row_offset = column_offset, row_offset
    return True


def _match_shapes(
    document: Any,
    key_rows: list[_KeyRow],
    grid_pages: list[tuple[_GridPage, list[tuple[tuple[float, ...], int | str]]]],
    by_glyph: dict[int | str, int],
) -> None:
    """Pair key symbols drawn as shapes with the grid's symbols that the key doesn't
    list, by how they look, and file those grid symbols under the shape's thread."""
    shapes = [row for row in key_rows if isinstance(row.glyph, str) and row.glyph in by_glyph]
    if not shapes:
        return
    on_colour = any(str(row.glyph).startswith("picture:") for row in shapes)
    seen: dict[int | str, list[tuple[int, tuple[float, ...]]]] = {}
    for grid, squares in grid_pages:
        for box, glyph in squares:
            if glyph not in by_glyph and len(seen.setdefault(glyph, [])) < 5:
                # On a coloured chart the whole square counts (its colour is a clue).
                seen[glyph].append((grid.number - 1, _square_of(grid, box) if on_colour else box))
    if not seen:
        return
    # Symbols shown as pictures sit on their thread's colour (so do the grid's): ink is
    # what stands out from that background, and the background colour must agree too.
    pairs: list[tuple[float, int | str, int | str]]
    if on_colour:
        coloured = {
            row.glyph: _contrast_look(document[row.location.page_number - 1], row.location.bbox)
            for row in shapes
        }
        grid_looks = {
            glyph: [_contrast_look(document[page], box) for page, box in places]
            for glyph, places in seen.items()
        }
        pairs = sorted(
            (
                min(
                    _difference(coloured[row.glyph][0], other)
                    + _colour_distance(coloured[row.glyph][1], colour) / COLOUR_WEIGHT
                    for other, colour in grid_looks[glyph]
                ),
                row.glyph,
                glyph,
            )
            for row in shapes
            for glyph in grid_looks
        )
    else:
        looks = {
            row.glyph: _look(document[row.location.page_number - 1], row.location.bbox)
            for row in shapes
        }
        candidates = {
            glyph: [_look(document[page], box) for page, box in places]
            for glyph, places in seen.items()
        }
        pairs = sorted(
            (
                min(_difference(looks[row.glyph], other) for other in candidates[glyph]),
                row.glyph,
                glyph,
            )
            for row in shapes
            for glyph in candidates
        )
    used_shapes: set[int | str] = set()
    used_glyphs: set[int | str] = set()
    for difference, shape, glyph in pairs:
        if shape in used_shapes or glyph in used_glyphs or difference > MAX_SHAPE_DIFFERENCE:
            continue
        by_glyph[glyph] = by_glyph[shape]
        used_shapes.add(shape)
        used_glyphs.add(glyph)
    # One key symbol and one grid symbol left over: they can only go together.
    left_shapes = [row.glyph for row in shapes if row.glyph not in used_shapes]
    left_glyphs = [glyph for glyph in seen if glyph not in used_glyphs]
    if len(left_shapes) == 1 and len(left_glyphs) == 1:
        by_glyph[left_glyphs[0]] = by_glyph[left_shapes[0]]


MAX_SHAPE_DIFFERENCE = 0.25
"""Most a drawn key symbol and a grid symbol can differ (share of pixels) and still match."""
_LOOK_SIZE = 20


def _look(page: Any, box: tuple[float, ...]) -> list[bool]:
    """A symbol's ink, cut to its own outline and scaled to a small fixed square."""
    from PIL import Image

    clip = pymupdf.Rect(*box)  # type: ignore[no-untyped-call]
    scale = pymupdf.Matrix(8, 8)  # type: ignore[no-untyped-call]
    pixmap = page.get_pixmap(matrix=scale, clip=clip, colorspace=pymupdf.csGRAY)
    image = Image.frombytes("L", (pixmap.width, pixmap.height), pixmap.samples)
    ink = image.point(lambda v: 255 if v < 128 else 0)
    outline = ink.getbbox()
    if outline is None:
        return [False] * (_LOOK_SIZE * _LOOK_SIZE)
    small = ink.crop(outline).resize((_LOOK_SIZE, _LOOK_SIZE), Image.Resampling.BILINEAR)
    return [v >= 128 for v in small.tobytes()]


def _square_of(grid: _GridPage, box: tuple[float, ...]) -> tuple[float, ...]:
    """The grid square a symbol sits in."""
    column = ((box[0] + box[2]) / 2 - grid.x0) // grid.pitch_x
    row = ((box[1] + box[3]) / 2 - grid.y0) // grid.pitch_y
    x0, y0 = grid.x0 + column * grid.pitch_x, grid.y0 + row * grid.pitch_y
    return (x0, y0, x0 + grid.pitch_x, y0 + grid.pitch_y)


def _colour_distance(a: tuple[int, ...], b: tuple[int, ...]) -> float:
    return float(sum((x - y) ** 2 for x, y in zip(a, b, strict=True)) ** 0.5)


def _contrast_look(page: Any, box: tuple[float, ...]) -> tuple[list[bool], tuple[int, ...]]:
    """Like `_look`, for a symbol on a coloured square: ink is what differs clearly
    from the square's own background (the colour around its edge)."""
    from PIL import Image, ImageChops

    clip = pymupdf.Rect(*box)  # type: ignore[no-untyped-call]
    scale = pymupdf.Matrix(8, 8)  # type: ignore[no-untyped-call]
    pixmap = page.get_pixmap(matrix=scale, clip=clip, colorspace=pymupdf.csRGB)
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    width, height = image.size
    inset = max(1, min(width, height) // 6)  # past the grid line on the edge
    ring = [
        image.getpixel((x, y))
        for x in range(inset, width - inset)
        for y in (inset, height - 1 - inset)
    ] + [
        image.getpixel((x, y))
        for y in range(inset, height - inset)
        for x in (inset, width - 1 - inset)
    ]
    if not ring:
        return [False] * (_LOOK_SIZE * _LOOK_SIZE), (255, 255, 255)
    background = tuple(sorted(channel)[len(channel) // 2] for channel in zip(*ring, strict=True))
    inner = image.crop((inset, inset, width - inset, height - inset))
    distance = ImageChops.difference(inner, Image.new("RGB", inner.size, background)).convert("L")
    ink = distance.point(lambda v: 255 if v > CONTRAST else 0)
    outline = ink.getbbox()
    if outline is None:
        return [False] * (_LOOK_SIZE * _LOOK_SIZE), background
    small = ink.crop(outline).resize((_LOOK_SIZE, _LOOK_SIZE), Image.Resampling.BILINEAR)
    return [v >= 128 for v in small.tobytes()], background


CONTRAST = 60
"""How far (grey levels) a pixel must be from a square's background to be ink."""
COLOUR_WEIGHT = 400.0
"""A colour difference this large (RGB distance) counts like a wholly different shape."""


def _difference(a: list[bool], b: list[bool]) -> float:
    return sum(x != y for x, y in zip(a, b, strict=True)) / len(a)


def _ruler_line(where: float, lines: int) -> int:
    """The grid line a ruler label counts. A label near either end was pushed inwards
    to fit the page, so it belongs to the end line."""
    if where < 0.75:
        return 0
    if where > lines - 0.75:
        return lines
    return round(where)


_STATED_SIZE = re.compile(
    r"(\d+)\s*w\s*[xX×]\s*(\d+)\s*h|(\d+)\s*[xX×]\s*(\d+)\s*stitches", re.IGNORECASE
)
"""The size a chart states: "116w X 154h Stitches" (PCStitch), "Design size: 200 x 200
stitches" (FlossCross), "14 ct 181x225 Stitches" (MacStitch)."""


def _stated_size(document: Any) -> tuple[int, int] | None:
    for page in document:
        found = _STATED_SIZE.search(page.get_text())
        if found:
            width, height = (g for g in found.groups() if g is not None)
            return int(width), int(height)
    return None


def _crop(cells: list[int], columns: int, rows: int, size: tuple[int, int]) -> list[int] | None:
    """The cells cut to the stated size, or None if the stitches don't fit in it (then
    the stated size is wrong and the grid's own size stands). The cut starts at the
    top left, moved only as far as needed to hold every stitch (a design can count a
    blank margin of its own in its size)."""
    width, height = size
    if width > columns or height > rows:
        return None
    stitched = [index for index, value in enumerate(cells) if value]
    if not stitched:
        return None
    left = min(index % columns for index in stitched)
    right = max(index % columns for index in stitched)
    top = min(index // columns for index in stitched)
    bottom = max(index // columns for index in stitched)
    if right - left + 1 > width or bottom - top + 1 > height:
        return None
    x, y = max(0, right - width + 1), max(0, bottom - height + 1)
    return [cells[(y + r) * columns + x + c] for r in range(height) for c in range(width)]


def _most_trusted(offsets: list[tuple[int, bool]]) -> int:
    inner = [offset for offset, is_inner in offsets if is_inner]
    return Counter(inner or [offset for offset, _ in offsets]).most_common(1)[0][0]
