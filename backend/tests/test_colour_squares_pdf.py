"""StitchHaven: PDF charts drawn as coloured squares with a colour key (ADR 0020), on
made-up PDFs built like the owner's: one filled square per stitch with a symbol picture
on it, page-white squares (and a blank margin) for no stitch, ruler numbers, a stated
stitch count, and the key's swatches as one tall picture left of the thread numbers."""

# mypy: disable-error-code="no-untyped-call"
from __future__ import annotations

import io
import os
import random
from collections import Counter
from pathlib import Path

import pymupdf
import pytest
from PIL import Image, ImageDraw

from app.colour_squares_pdf import detect_colour_squares

PITCH = 7.366
LEFT = 40.0
TOP = 75.0
# (code, colour of the squares, colour of the key swatch: a little off, as when the key
# is a compressed picture)
THREADS = [
    ("310", (0.05, 0.05, 0.05), (14, 12, 12)),
    ("720", (1.0, 0.49, 0.31), (250, 128, 82)),
    ("3362", (0.48, 0.58, 0.26), (122, 147, 66)),
    ("BLANC", (0.99, 0.99, 0.99), (252, 252, 252)),
]


def _symbol() -> bytes:
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    ImageDraw.Draw(image).ellipse((20, 20, 44, 44), fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _key_picture() -> bytes:
    """The swatches (symbol in each) as one tall picture; white BLANC has a grey edge."""
    image = Image.new("RGB", (63, 63 * len(THREADS)), "white")
    draw = ImageDraw.Draw(image)
    for k, (_, _, swatch) in enumerate(THREADS):
        top = 63 * k + 4
        draw.rectangle((4, top, 58, top + 54), fill=swatch, outline=(200, 200, 200))
        draw.ellipse((24, top + 20, 38, top + 34), fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _pdf(tmp_path: Path, chart: list[list[int | None]], stated: tuple[int, int]) -> Path:
    rows, columns = len(chart), len(chart[0])
    document = pymupdf.open()
    page = document.new_page(width=396, height=612)
    symbol = _symbol()
    # One extra blank column and row: the margin some designers leave.
    for j in range(rows + 1):
        for i in range(columns + 1):
            value = chart[j][i] if j < rows and i < columns else None
            box = pymupdf.Rect(
                LEFT + i * PITCH, TOP + j * PITCH, LEFT + (i + 1) * PITCH, TOP + (j + 1) * PITCH
            )
            fill = (1.0, 1.0, 1.0) if value is None else THREADS[value][1]
            page.draw_rect(box, color=None, fill=fill)
            if value is not None:
                page.insert_image(box + (0.7, 0.7, -0.7, -0.7), stream=symbol)
    for i in range(10, columns + 1, 10):
        width = pymupdf.get_text_length(str(i), fontsize=8)
        page.insert_text((LEFT + i * PITCH - width / 2, TOP - 5), str(i), fontsize=8)
    for j in range(10, rows + 1, 10):
        page.insert_text((LEFT - 20, TOP + j * PITCH + 3), str(j), fontsize=8)
    page.insert_text((250, 420), f"Stitch count: {stated[0]}w x {stated[1]}h", fontsize=8)
    # Floss key: one picture for all swatches, numbers to its right.
    key_top = 400.0
    page.insert_image(
        pymupdf.Rect(31, key_top, 47.7, key_top + 16.7 * len(THREADS)), stream=_key_picture()
    )
    page.insert_text((31, key_top - 6), "Floss Color Key (DMC)", fontsize=9)
    for k, (code, _, _) in enumerate(THREADS):
        page.insert_text((55, key_top + 16.7 * k + 11), code, fontsize=10)
    # Backstitch key: a coloured line left of "310" (not a floss swatch).
    page.draw_rect(pymupdf.Rect(120, 520, 140, 526), color=None, fill=(0.4, 0, 0.8))
    page.insert_text((150, 527), "310", fontsize=10)
    path = tmp_path / "squares.pdf"
    document.save(path)
    return path


def _chart(columns: int, rows: int, seed: int) -> list[list[int | None]]:
    rng = random.Random(seed)
    return [
        [None if rng.random() < 0.3 else rng.randrange(len(THREADS)) for _ in range(columns)]
        for _ in range(rows)
    ]


def test_coloured_squares_are_read_by_their_key_swatches(tmp_path: Path) -> None:
    chart = _chart(24, 22, seed=1)
    chart[-1][3] = 2  # A stitch in the last row, which the stated count leaves out.
    result = detect_colour_squares(_pdf(tmp_path, chart, stated=(24, 21)))
    assert result is not None
    assert (result.columns, result.rows) == (24, 22)  # not the margin, not 21
    assert [e.code for e in result.palette] == ["310", "720", "3362", "blanc"]
    assert result.palette[0].rgb_hex == "#000000"  # 310 from the floss key, not purple
    expected = [0 if v is None else v + 1 for row in chart for v in row]
    assert result.cells == expected
    counts = Counter(v for v in expected if v)
    assert [e.count_full for e in result.palette] == [counts[k + 1] for k in range(4)]
    assert result.confidence == 1.0
    assert {w.code for w in result.warnings} == {"detection.colour_squares_read"}


def test_a_pdf_without_coloured_squares_is_not_taken(tmp_path: Path) -> None:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((50, 50), "DMC 310 Black", fontsize=10)
    path = tmp_path / "text.pdf"
    document.save(path)
    assert detect_colour_squares(path) is None


PUMPKIN = (
    Path(os.environ.get("STITCHHAVEN_TESTCHARTS", "/nonexistent"))
    / "designer-charts/pumpkin-tower.pdf"
)


@pytest.mark.skipif(not PUMPKIN.is_file(), reason="owner's chart isn't here")
def test_real_coloured_squares_chart() -> None:
    result = detect_colour_squares(PUMPKIN)
    assert result is not None
    assert (result.columns, result.rows, len(result.palette)) == (43, 36, 11)
    assert {e.code: e.count_full for e in result.palette}["08"] == 54
    assert result.confidence == 1.0
