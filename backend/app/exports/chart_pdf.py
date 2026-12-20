"""Chart PDFs (addendum §5–6, ADR 0012), written with PyMuPDF.

Two kinds share one page engine:

- **Pattern Keeper PDF** (also Markup R-XP and other PDF trackers): symbols are real
  text in the embedded StitchHaven Symbols font, on squares filled with the thread
  colour; full stitches only on chart pages; no preview page; key headers copied from
  WinStitch/MacStitch's "Export to PDF for Pattern Keeper" ("Floss Used for Full
  Stitches:", "Symbol Strands Type Number Color"). Backstitch, fractional stitches and
  knots go on separate, labelled pages.
- **Print PDF**: cover page (preview, size, fabric, needle), page overview, every stitch
  type on the chart pages, 2 rows/columns repeated between pages, bold line every 10,
  numbers on the edges, centre arrows, and a key with symbol, number, name, strands,
  stitch count and skeins.

Ruler numbers sit at the left edge of their column and the top of their row, so
StitchHaven's own PDF reader (``app.type_a``) can put every page back in place.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

import pymupdf

from app.exports.common import Rgb, ThreadRow, ink_for, preview_pixels, rgb, thread_rows
from app.formats.chart import ChartData
from app.symbols import FONT_PATH, KEY_FONT_PATH

Kind = Literal["pattern_keeper", "print"]
Paper = Literal["letter", "a4"]

PAPER: dict[Paper, tuple[float, float]] = {"letter": (612.0, 792.0), "a4": (595.28, 841.89)}
MARGIN = 30.0
RULER = 22.0
HEADER = 22.0
MAX_PER_PAGE = 99
BLACK: Rgb = (0.0, 0.0, 0.0)
GRID_GREY: Rgb = (0.55, 0.55, 0.55)
TEXT_FONT = "cour"  # Courier, like the WinStitch export
KEY_TEXT_FONT = "helv"
TEXT_BOLD = "cobo"
RULER_FONT = "hebo"  # Helvetica Bold
BACK_STYLES: tuple[tuple[float, ...] | None, ...] = (None, (3, 2), (1, 1.5), (4, 1.5, 1, 1.5))


@dataclass(frozen=True)
class PdfOptions:
    kind: Kind = "pattern_keeper"
    paper: Paper = "letter"
    per_page: int = 60  # stitches across a page (rows fill the page height)
    fabric: str | None = None  # e.g. "Aida 14, White"
    over_two: bool = False
    remembered: dict[str, str] | None = None
    waste_percent: float = 20.0


@dataclass(frozen=True)
class Tile:
    """One chart page: which columns and rows of the chart it shows (0-based, end excl.)."""

    number: int
    col0: int
    col1: int
    row0: int
    row1: int


def _spans(size: int, per: int, overlap: int) -> list[tuple[int, int]]:
    pages = max(1, math.ceil(size / per))
    step = math.ceil(size / pages)
    out = []
    for i in range(pages):
        start = max(0, i * step - (overlap if i else 0))
        out.append((start, min(size, (i + 1) * step)))
    return out


def plan_tiles(chart: ChartData, options: PdfOptions) -> tuple[list[Tile], float]:
    """Pages and the square size (points). Columns are split evenly, so no page is
    a thin sliver; rows fill the page height."""
    width, height = PAPER[options.paper]
    per = max(10, min(MAX_PER_PAGE, options.per_page))
    overlap = 2 if options.kind == "print" else 0
    cols = _spans(chart.width, per, overlap)
    widest = max(c1 - c0 for c0, c1 in cols)
    cell = min(14.0, (width - 2 * MARGIN - RULER) / widest)
    fit_rows = int(
        (height - 2 * MARGIN - RULER - HEADER - (40 if options.kind == "print" else 0)) / cell
    )
    rows = _spans(chart.height, max(10, min(MAX_PER_PAGE, fit_rows)), overlap)
    tiles: list[Tile] = []
    for r0, r1 in rows:
        for c0, c1 in cols:
            tiles.append(Tile(len(tiles) + 1, c0, c1, r0, r1))
    return tiles, cell


class _Writer:
    def __init__(self, chart: ChartData, options: PdfOptions) -> None:
        self.chart = chart
        self.options = options
        self.doc = pymupdf.open()
        self.size = PAPER[options.paper]
        self.font = pymupdf.Font(fontfile=str(FONT_PATH))
        self.key_font = pymupdf.Font(fontfile=str(KEY_FONT_PATH))
        self.rows = thread_rows(
            chart,
            options.remembered,
            over_two=options.over_two,
            waste_percent=options.waste_percent,
        )
        self.by_index = {row.index: row for row in self.rows}
        self.tiles, self.cell = plan_tiles(chart, options)
        self.title = chart.name or "Chart"

    # --- pages ----------------------------------------------------------------------

    def page(self, heading: str) -> pymupdf.Page:
        page = self.doc.new_page(width=self.size[0], height=self.size[1])
        page.insert_text((MARGIN, MARGIN + 10), heading, fontname=TEXT_BOLD, fontsize=10)
        return page

    def text(
        self,
        page: pymupdf.Page,
        x: float,
        y: float,
        value: str,
        size: float = 8,
        bold: bool = False,
        colour: Rgb = BLACK,
        fontname: str | None = None,
    ) -> None:
        font = fontname or (TEXT_BOLD if bold else TEXT_FONT)
        page.insert_text((x, y), value, fontname=font, fontsize=size, color=colour)

    # --- chart pages ----------------------------------------------------------------

    def origin(self, tile: Tile) -> tuple[float, float]:
        return MARGIN + RULER, MARGIN + HEADER + RULER

    def cell_rect(self, tile: Tile, col: int, row: int) -> pymupdf.Rect:
        x0, y0 = self.origin(tile)
        x = x0 + (col - tile.col0) * self.cell
        y = y0 + (row - tile.row0) * self.cell
        return pymupdf.Rect(x, y, x + self.cell, y + self.cell)

    def cells(self, tile: Tile) -> Iterator[tuple[int, int, int]]:
        width = self.chart.width
        for row in range(tile.row0, tile.row1):
            for col in range(tile.col0, tile.col1):
                yield col, row, row * width + col

    def symbol_text(
        self,
        writers: dict[Rgb, pymupdf.TextWriter],
        page: pymupdf.Page,
        rect: pymupdf.Rect,
        symbol: str,
        colour: Rgb,
        scale: float = 0.7,
        *,
        key: bool = False,
    ) -> None:
        font = self.key_font if key else self.font
        size = rect.height * scale / 0.93
        width = font.text_length(symbol, fontsize=size)
        x = rect.x0 + (rect.width - width) / 2
        y = rect.y0 + rect.height / 2 + size * 0.36
        writer = writers.get(colour)
        if writer is None:
            writer = writers[colour] = pymupdf.TextWriter(page.rect)
        writer.append((x, y), symbol, font=font, fontsize=size)

    def grid_lines(self, page: pymupdf.Page, tile: Tile) -> None:
        shape = page.new_shape()
        x0, y0 = self.origin(tile)
        x1 = x0 + (tile.col1 - tile.col0) * self.cell
        y1 = y0 + (tile.row1 - tile.row0) * self.cell
        bold_x: list[float] = []
        bold_y: list[float] = []
        for col in range(tile.col0, tile.col1 + 1):
            x = x0 + (col - tile.col0) * self.cell
            if col % 10 == 0:
                bold_x.append(x)
            shape.draw_line((x, y0), (x, y1))
        for row in range(tile.row0, tile.row1 + 1):
            y = y0 + (row - tile.row0) * self.cell
            if row % 10 == 0:
                bold_y.append(y)
            shape.draw_line((x0, y), (x1, y))
        shape.finish(color=GRID_GREY, width=0.25)
        for x in bold_x:
            shape.draw_line((x, y0), (x, y1))
        for y in bold_y:
            shape.draw_line((x0, y), (x1, y))
        shape.draw_rect(pymupdf.Rect(x0, y0, x1, y1))
        shape.finish(color=BLACK, width=0.9)
        shape.commit()

    def rulers(self, page: pymupdf.Page, tile: Tile) -> None:
        """Column numbers above, row numbers on the left: multiples of 10 plus the first
        and last of the page when they don't crowd another number."""
        x0, y0 = self.origin(tile)
        size = max(5.0, min(7.5, self.cell * 0.8))

        def marks(first: int, last: int) -> list[int]:
            numbers = [n for n in range(first, last + 1) if n % 10 == 0]
            for extra in (first, last):
                if all(abs(extra - n) >= 4 for n in numbers):
                    numbers.append(extra)
            return sorted(numbers)

        for n in marks(tile.col0 + 1, tile.col1):
            x = x0 + (n - 1 - tile.col0) * self.cell + self.cell * 0.12
            page.insert_text((x, y0 - 4), str(n), fontname=RULER_FONT, fontsize=size)
        for n in marks(tile.row0 + 1, tile.row1):
            rect = self.cell_rect(tile, tile.col0, n - 1)
            label = str(n)
            width = pymupdf.get_text_length(label, fontname=RULER_FONT, fontsize=size)
            page.insert_text(
                (x0 - 3 - width, rect.y0 + rect.height / 2 + size * 0.36),
                label,
                fontname=RULER_FONT,
                fontsize=size,
            )

    def centre_arrows(self, page: pymupdf.Page, tile: Tile) -> None:
        x0, y0 = self.origin(tile)
        x1 = x0 + (tile.col1 - tile.col0) * self.cell
        y1 = y0 + (tile.row1 - tile.row0) * self.cell
        shape = page.new_shape()
        mid_col, mid_row = self.chart.width / 2, self.chart.height / 2
        if tile.col0 <= mid_col <= tile.col1:
            x = x0 + (mid_col - tile.col0) * self.cell
            shape.draw_polyline([(x - 3, y1 + 7), (x + 3, y1 + 7), (x, y1 + 2), (x - 3, y1 + 7)])
        if tile.row0 <= mid_row <= tile.row1:
            y = y0 + (mid_row - tile.row0) * self.cell
            shape.draw_polyline([(x1 + 7, y - 3), (x1 + 7, y + 3), (x1 + 2, y), (x1 + 7, y - 3)])
        shape.finish(color=BLACK, fill=BLACK, width=0.5)
        shape.commit()

    def chart_page(self, tile: Tile, *, full_only: bool, label: str = "") -> None:
        total = len(self.tiles)
        page = self.page(f"Page {tile.number} of {total}  {self.title}{label}")
        coloured = self.options.kind == "pattern_keeper"
        chart = self.chart
        fills: dict[Rgb, list[pymupdf.Rect]] = defaultdict(list)
        writers: dict[Rgb, pymupdf.TextWriter] = {}
        lines: list[tuple[Rgb, pymupdf.Point, pymupdf.Point]] = []
        for col, row, i in self.cells(tile):
            rect = self.cell_rect(tile, col, row)
            value = chart.full[i]
            if value:
                symbol_row = self.by_index[value]
                if coloured:
                    fills[rgb(symbol_row.thread.rgb_hex)].append(rect)
                ink = ink_for(symbol_row.thread.rgb_hex) if coloured else BLACK
                self.symbol_text(writers, page, rect, symbol_row.symbol, ink)
                continue
            if full_only:
                continue
            half = chart.half[i] if chart.half else 0
            if half:
                direction = chart.half_dir[i] if chart.half_dir else 1
                start, end = (rect.bl, rect.tr) if direction != 2 else (rect.tl, rect.br)
                lines.append((rgb(self.by_index[half].thread.rgb_hex), start, end))
                half_rect = (
                    pymupdf.Rect(
                        rect.x0, rect.y0, rect.x0 + rect.width * 0.6, rect.y0 + rect.height * 0.6
                    )
                    if direction != 2
                    else pymupdf.Rect(
                        rect.x1 - rect.width * 0.6, rect.y0, rect.x1, rect.y0 + rect.height * 0.6
                    )
                )
                self.symbol_text(writers, page, half_rect, self.by_index[half].symbol, BLACK)
            quarter = chart.quarter[i] if chart.quarter else 0
            if quarter and not half:
                small = pymupdf.Rect(
                    rect.x0, rect.y0, rect.x0 + rect.width / 2, rect.y0 + rect.height / 2
                )
                self.symbol_text(writers, page, small, self.by_index[quarter].symbol, BLACK, 0.8)
            if chart.slots:
                for slot in range(4):
                    value = chart.slots[i * 4 + slot]
                    if not value:
                        continue
                    sx = rect.x0 + (rect.width / 2 if slot in (1, 3) else 0)
                    sy = rect.y0 + (rect.height / 2 if slot in (2, 3) else 0)
                    small = pymupdf.Rect(sx, sy, sx + rect.width / 2, sy + rect.height / 2)
                    self.symbol_text(writers, page, small, self.by_index[value].symbol, BLACK, 0.8)
        if fills:
            shape = page.new_shape()
            for colour, rects in fills.items():
                for rect in rects:
                    shape.draw_rect(rect)
                shape.finish(fill=colour, color=None, width=0, closePath=False)
            shape.commit()
        if lines:
            shape = page.new_shape()
            for colour, start, end in lines:
                shape.draw_line(start, end)
                shape.finish(color=colour, width=max(0.6, self.cell * 0.12))
            shape.commit()
        for colour, writer in writers.items():
            writer.write_text(page, color=colour)
        self.grid_lines(page, tile)
        if not full_only:
            self.backstitch_and_knots(page, tile)
        self.rulers(page, tile)
        if self.options.kind == "print":
            self.centre_arrows(page, tile)
            self.mini_key(page)

    def backstitch_and_knots(self, page: pymupdf.Page, tile: Tile) -> None:
        x0, y0 = self.origin(tile)
        style_of = {
            row.index: BACK_STYLES[k % len(BACK_STYLES)]
            for k, row in enumerate(r for r in self.rows if r.backstitch)
        }
        shape = page.new_shape()
        drawn = False
        for seg in self.chart.backstitch:
            xs = (float(seg["x1"]), float(seg["x2"]))
            ys = (float(seg["y1"]), float(seg["y2"]))
            if (
                max(xs) < tile.col0
                or min(xs) > tile.col1
                or max(ys) < tile.row0
                or min(ys) > tile.row1
            ):
                continue
            index = int(seg["palette_index"])
            start = (x0 + (xs[0] - tile.col0) * self.cell, y0 + (ys[0] - tile.row0) * self.cell)
            end = (x0 + (xs[1] - tile.col0) * self.cell, y0 + (ys[1] - tile.row0) * self.cell)
            shape.draw_line(start, end)
            dashes = style_of.get(index)
            shape.finish(
                color=rgb(self.by_index[index].thread.rgb_hex),
                width=max(1.0, self.cell * 0.18),
                dashes=f"[{' '.join(str(d) for d in dashes)}] 0" if dashes else None,
                lineCap=1,
            )
            drawn = True
        for knot in self.chart.knots:
            x, y = float(knot["x"]), float(knot["y"])
            if not (tile.col0 <= x <= tile.col1 and tile.row0 <= y <= tile.row1):
                continue
            index = int(knot["palette_index"])
            centre = (x0 + (x - tile.col0) * self.cell, y0 + (y - tile.row0) * self.cell)
            shape.draw_circle(centre, max(1.4, self.cell * 0.22))
            shape.finish(color=BLACK, fill=rgb(self.by_index[index].thread.rgb_hex), width=0.4)
            drawn = True
        if drawn:
            shape.commit()

    def mini_key(self, page: pymupdf.Page) -> None:
        """The key repeated small along the bottom of a print page."""
        height = self.size[1]
        x, y = MARGIN, height - MARGIN + 2
        writers: dict[Rgb, pymupdf.TextWriter] = {}
        for row in self.rows:
            label = row.thread.code
            width = 8 + pymupdf.get_text_length(label, fontname=TEXT_FONT, fontsize=6) + 8
            if x + width > self.size[0] - MARGIN:
                x = MARGIN
                y += 8
                if y > height - 4:
                    break
            self.symbol_text(
                writers,
                page,
                pymupdf.Rect(x, y - 6.5, x + 7, y + 0.5),
                row.symbol,
                BLACK,
                0.9,
                key=True,
            )
            self.text(page, x + 8, y, label, size=6)
            x += width
        for colour, writer in writers.items():
            writer.write_text(page, color=colour)

    # --- key ----------------------------------------------------------------------------

    def key_pages(self) -> None:
        """WinStitch-style key: one row per thread, no line breaks."""
        chart = self.chart
        page = self.page(self.title)
        y = MARGIN + 34
        line = 11.0
        fabric = self.options.fabric or (f"Aida {chart.fabric_count}" if chart.fabric_count else "")
        header = [f"Pattern Name: {self.title}"]
        if fabric:
            header.append(f"Fabric: {fabric}")
        header.append(f"{chart.width}w X {chart.height}h Stitches")
        count = chart.fabric_count or 14
        per_inch = count / 2 if self.options.over_two else count
        header.append(
            f"Size: {chart.width / per_inch:.1f}w X {chart.height / per_inch:.1f}h in "
            f"({chart.width / per_inch * 2.54:.1f}w X {chart.height / per_inch * 2.54:.1f}h cm)"
        )
        for value in header:
            self.text(page, MARGIN, y, value, size=9)
            y += line
        y += line / 2

        sections: list[tuple[str, list[ThreadRow], str]] = [
            ("Full Stitches", [r for r in self.rows if r.full], "full"),
            ("Half Stitches", [r for r in self.rows if r.half], "half"),
            ("Quarter Stitches", [r for r in self.rows if r.quarter], "quarter"),
            ("Back Stitches", [r for r in self.rows if r.backstitch], "back"),
            ("French Knots", [r for r in self.rows if r.knots], "knot"),
        ]
        print_key = self.options.kind == "print"
        writers: dict[Rgb, pymupdf.TextWriter] = {}

        def flush() -> None:
            for colour, writer in writers.items():
                writer.write_text(page, color=colour)
            writers.clear()

        for title, rows, kind in sections:
            if not rows:
                continue
            if y > self.size[1] - MARGIN - 4 * line:
                flush()
                page = self.page(self.title)
                y = MARGIN + 34
            columns = "Symbol Strands Type Number Color"
            if print_key:
                columns += "  (stitches, skeins)"

            def section_header(
                page: pymupdf.Page, y: float, title: str = title, columns: str = columns
            ) -> float:
                # Repeated on every page the section reaches: PDF readers (Pattern
                # Keeper, ours) only take key rows under a heading on the same page.
                self.text(page, MARGIN, y, f"Floss Used for {title}:", size=9, bold=True)
                self.text(page, MARGIN, y + line, columns, size=8, bold=True)
                return y + 2 * line

            y = section_header(page, y)
            for row in rows:
                if y > self.size[1] - MARGIN:
                    flush()
                    page = self.page(self.title)
                    y = section_header(page, MARGIN + 34)
                swatch = pymupdf.Rect(MARGIN, y - 8, MARGIN + 9, y + 1)
                strands = (
                    row.thread.strands_back if kind in ("back", "knot") else row.thread.strands_full
                )
                text_x = MARGIN + 13
                if kind in ("back", "knot"):
                    self.sample(page, swatch, row, kind)
                else:
                    if not print_key:
                        shape = page.new_shape()
                        shape.draw_rect(swatch)
                        shape.finish(
                            fill=rgb(row.thread.rgb_hex), color=None, width=0, closePath=False
                        )
                        shape.commit()
                    ink = ink_for(row.thread.rgb_hex) if not print_key else BLACK
                    self.symbol_text(writers, page, swatch, row.symbol, ink, 0.85)
                value = f"{strands or 2} {row.thread.brand} {row.thread.code} {row.thread.name}"
                if print_key:
                    stitches = {
                        "full": row.full,
                        "half": row.half,
                        "quarter": row.quarter,
                        "back": row.backstitch,
                        "knot": row.knots,
                    }[kind]
                    value += f"  ({stitches}, {row.skeins:.1f})"
                # Proportional text: a long key in a fixed-width font tiles like a
                # grid, and PDF readers can mistake it for the chart (ADR 0013).
                self.text(page, text_x, y, value, size=8, fontname=KEY_TEXT_FONT)
                y += line
            y += line / 2
        flush()

    def sample(self, page: pymupdf.Page, swatch: pymupdf.Rect, row: ThreadRow, kind: str) -> None:
        colour = rgb(row.thread.rgb_hex)
        if kind == "back":
            page.draw_line(swatch.bl + (0, -1), swatch.tr + (0, 1), color=colour, width=1.6)
        else:
            page.draw_circle(
                (swatch.x0 + swatch.width / 2, swatch.y0 + swatch.height / 2),
                2.6,
                color=BLACK,
                fill=colour,
                width=0.4,
            )

    # --- print-only pages ---------------------------------------------------------------

    def cover(self) -> None:
        chart = self.chart
        page = self.page(self.title)
        pixels = preview_pixels(chart)
        scale = max(1, int(900 / max(chart.width, chart.height)))
        if scale > 1:  # crisp squares: repeat pixels rather than let the viewer smooth them
            pixels = pixels.repeat(scale, axis=0).repeat(scale, axis=1)
        image = pymupdf.Pixmap(
            pymupdf.csRGB, pixels.shape[1], pixels.shape[0], pixels.tobytes(), False
        )
        box_w = self.size[0] - 2 * MARGIN
        box_h = self.size[1] * 0.5
        ratio = min(box_w / chart.width, box_h / chart.height)
        w, h = chart.width * ratio, chart.height * ratio
        rect = pymupdf.Rect(
            MARGIN + (box_w - w) / 2, MARGIN + 30, MARGIN + (box_w + w) / 2, MARGIN + 30 + h
        )
        page.insert_image(rect, pixmap=image)
        y = rect.y1 + 26
        count = chart.fabric_count or 14
        per_inch = count / 2 if self.options.over_two else count
        stitches = sum(1 for v in chart.full if v)
        needle = 22 if per_inch <= 11 else 24 if per_inch <= 14 else 26 if per_inch <= 18 else 28
        for value in (
            f"Size: {chart.width} x {chart.height} stitches",
            f"Finished size on {count} count{' over two' if self.options.over_two else ''}: "
            f"{chart.width / per_inch:.1f} x {chart.height / per_inch:.1f} in "
            f"({chart.width / per_inch * 2.54:.1f} x {chart.height / per_inch * 2.54:.1f} cm)",
            f"Fabric: {self.options.fabric or f'{count} count'}",
            f"Needle: tapestry {needle}",
            f"Colours: {len(self.rows)}    Full stitches: {stitches}",
            f"Chart pages: {len(self.tiles)}",
        ):
            self.text(page, MARGIN, y, value, size=10)
            y += 15

    def overview(self) -> None:
        page = self.page(f"{self.title}: page layout")
        chart = self.chart
        box_w = self.size[0] - 2 * MARGIN
        box_h = self.size[1] - 2 * MARGIN - 60
        ratio = min(box_w / chart.width, box_h / chart.height)
        x0, y0 = MARGIN, MARGIN + 40
        page.draw_rect(
            pymupdf.Rect(x0, y0, x0 + chart.width * ratio, y0 + chart.height * ratio),
            color=BLACK,
            width=1.2,
        )
        for tile in self.tiles:
            rect = pymupdf.Rect(
                x0 + tile.col0 * ratio,
                y0 + tile.row0 * ratio,
                x0 + tile.col1 * ratio,
                y0 + tile.row1 * ratio,
            )
            page.draw_rect(rect, color=GRID_GREY, width=0.6)
            label = str(tile.number)
            size = 14
            width = pymupdf.get_text_length(label, fontname=TEXT_BOLD, fontsize=size)
            page.insert_text(
                (rect.x0 + (rect.width - width) / 2, rect.y0 + rect.height / 2 + 5),
                label,
                fontname=TEXT_BOLD,
                fontsize=size,
            )

    # --- Pattern Keeper extra pages -----------------------------------------------------

    def extra_pages(self) -> None:
        chart = self.chart
        has_fractions = any(chart.half or ()) or any(chart.quarter or ()) or any(chart.slots or ())
        has_lines = bool(chart.backstitch or chart.knots)
        if not (has_fractions or has_lines):
            return
        labels = []
        if has_fractions:
            labels.append("fractional stitches")
        if has_lines:
            labels.append("backstitch and French knots")
        label = " - " + " and ".join(labels) + " (print to stitch; not for tracking)"
        for tile in self.tiles:
            self._extra_page(tile, label)

    def _extra_page(self, tile: Tile, label: str) -> None:
        page = self.page(f"{self.title}: page {tile.number}{label}")
        chart = self.chart
        writers: dict[Rgb, pymupdf.TextWriter] = {}
        for col, row, i in self.cells(tile):
            rect = self.cell_rect(tile, col, row)
            half = chart.half[i] if chart.half else 0
            if half and not chart.full[i]:
                direction = chart.half_dir[i] if chart.half_dir else 1
                start, end = (rect.bl, rect.tr) if direction != 2 else (rect.tl, rect.br)
                page.draw_line(start, end, color=rgb(self.by_index[half].thread.rgb_hex), width=1)
                self.symbol_text(writers, page, rect, self.by_index[half].symbol, GRID_GREY, 0.5)
            if chart.slots and not chart.full[i]:
                for slot in range(4):
                    value = chart.slots[i * 4 + slot]
                    if value:
                        sx = rect.x0 + (rect.width / 2 if slot in (1, 3) else 0)
                        sy = rect.y0 + (rect.height / 2 if slot in (2, 3) else 0)
                        small = pymupdf.Rect(sx, sy, sx + rect.width / 2, sy + rect.height / 2)
                        self.symbol_text(
                            writers, page, small, self.by_index[value].symbol, BLACK, 0.8
                        )
        for colour, writer in writers.items():
            writer.write_text(page, color=colour)
        self.grid_lines(page, tile)
        self.backstitch_and_knots(page, tile)

    # --- whole document -----------------------------------------------------------------

    def build(self) -> bytes:
        if self.options.kind == "print":
            self.cover()
            if len(self.tiles) > 1:
                self.overview()
            for tile in self.tiles:
                self.chart_page(tile, full_only=False)
            self.key_pages()
        else:
            for tile in self.tiles:
                self.chart_page(tile, full_only=True)
            self.key_pages()
            self.extra_pages()
        self.doc.set_metadata(
            {"title": self.title, "creator": "StitchHaven", "producer": "StitchHaven"}
        )
        self.doc.subset_fonts()
        data: bytes = self.doc.tobytes(garbage=3, deflate=True)
        self.doc.close()
        return data


def chart_pdf(chart: ChartData, options: PdfOptions | None = None) -> bytes:
    """A Pattern Keeper or print PDF of ``chart``."""
    return _Writer(chart, options or PdfOptions()).build()
