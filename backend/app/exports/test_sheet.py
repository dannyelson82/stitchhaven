"""Printable symbol test sheet (addendum §5, ADR 0012).

Every StitchHaven symbol at the real square size of 11, 14 and 18 count fabric, black
on white and on a dark and a mid thread colour, so the owner can print it at 100 % and
check that no two symbols blur together.
"""

from __future__ import annotations

import pymupdf

from app.exports.chart_pdf import MARGIN, PAPER, Paper
from app.symbols import FONT_PATH, SYMBOLS

COUNTS = (11, 14, 18)
PER_ROW = 25
BACKGROUNDS = (
    ("on white", (1.0, 1.0, 1.0), (0.0, 0.0, 0.0)),
    ("on a mid colour (DMC 3810)", (0.29, 0.6, 0.64), (0.0, 0.0, 0.0)),
    ("on a dark colour (DMC 336)", (0.13, 0.2, 0.36), (1.0, 1.0, 1.0)),
)


def test_sheet_pdf(paper: Paper = "letter") -> bytes:
    doc = pymupdf.open()
    font = pymupdf.Font(fontfile=str(FONT_PATH))
    width, height = PAPER[paper]
    page = doc.new_page(width=width, height=height)
    y = MARGIN

    def heading(text: str, size: float) -> None:
        nonlocal y
        page.insert_text((MARGIN, y + size), text, fontname="helv", fontsize=size)
        y += size + 6

    def new_page() -> None:
        nonlocal page, y
        page = doc.new_page(width=width, height=height)
        y = MARGIN

    heading("StitchHaven symbol test sheet", 16)
    page.insert_text(
        (MARGIN, y + 9),
        'Print at 100 % ("actual size", no fit to page). Each block is the real square size '
        "for that fabric count.",
        fontname="helv",
        fontsize=9,
    )
    y += 18
    page.insert_text(
        (MARGIN, y + 9),
        "Circle any two symbols you can't tell apart at arm's length. The first four rows "
        "are used on every chart; the rest only on charts with over 100 threads.",
        fontname="helv",
        fontsize=9,
    )
    y += 22

    for count in COUNTS:
        cell = 72.0 / count
        rows = -(-len(SYMBOLS) // PER_ROW)
        block = len(BACKGROUNDS) * (rows * cell + 16) + 22
        if y + block > height - MARGIN:
            new_page()
        heading(f"{count} count (squares {25.4 / count:.2f} mm)", 11)
        for label, fill, ink in BACKGROUNDS:
            page.insert_text((MARGIN, y + 8), label, fontname="helv", fontsize=8)
            y += 12
            writer = pymupdf.TextWriter(page.rect, color=ink)
            shape = page.new_shape()
            for i, symbol in enumerate(SYMBOLS):
                col, row = i % PER_ROW, i // PER_ROW
                x0 = MARGIN + col * cell
                y0 = y + row * cell
                shape.draw_rect(pymupdf.Rect(x0, y0, x0 + cell, y0 + cell))
                size = cell * 0.7 / 0.93
                w = font.text_length(symbol.char, fontsize=size)
                writer.append(
                    (x0 + (cell - w) / 2, y0 + cell / 2 + 0.36 * size),
                    symbol.char,
                    font=font,
                    fontsize=size,
                )
            shape.finish(color=(0.55, 0.55, 0.55), fill=fill, width=0.3, closePath=False)
            shape.commit()
            writer.write_text(page)
            y += rows * cell + 4
        y += 10

    doc.subset_fonts()
    data: bytes = doc.tobytes(garbage=3, deflate=True)
    return data
