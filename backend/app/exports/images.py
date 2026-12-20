"""PNG preview and CSV thread list (addendum §6, ADR 0012)."""

from __future__ import annotations

import csv
import io

from PIL import Image

from app.exports.common import ThreadRow, preview_pixels
from app.formats.chart import ChartData

MAX_PNG_SIDE = 4096


def chart_png(chart: ChartData, square: int = 8, fabric_hex: str = "#FFFFFF") -> bytes:
    """The chart as a picture: one coloured block per square, ``square`` pixels wide."""
    side = max(chart.width, chart.height)
    square = max(1, min(square, MAX_PNG_SIDE // side))
    pixels = preview_pixels(chart, fabric_hex)
    if square > 1:
        pixels = pixels.repeat(square, axis=0).repeat(square, axis=1)
    out = io.BytesIO()
    Image.fromarray(pixels, "RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()


def thread_csv(rows: list[ThreadRow]) -> bytes:
    """One line per thread: what to buy and how much of the chart it stitches."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "Symbol", "Brand", "Number", "Name", "Strands", "Full stitches", "Half stitches",
            "Quarter stitches", "Backstitch lines", "French knots", "Skeins",
        ]
    )  # fmt: skip
    for row in rows:
        writer.writerow(
            [
                row.symbol,
                row.thread.brand,
                row.thread.code,
                row.thread.name,
                row.thread.strands_full or 2,
                row.full,
                row.half,
                row.quarter,
                row.backstitch,
                row.knots,
                f"{row.skeins:.2f}",
            ]
        )
    return ("﻿" + out.getvalue()).encode("utf-8")  # BOM: Excel opens it as UTF-8
