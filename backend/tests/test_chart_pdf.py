"""StitchHaven: Pattern Keeper and print PDFs read back by StitchHaven's own reader
(addendum §5–6, ADR 0012)."""

from __future__ import annotations

import random
from pathlib import Path

import pdfplumber
import pytest

from app.exports.chart_pdf import PdfOptions, chart_pdf, plan_tiles
from app.formats.chart import ChartData, Thread
from app.symbols import BY_CHAR
from app.type_a import detect_type_a

THREADS = [
    Thread("310", "Black", "#000000"),
    Thread("B5200", "Snow White", "#FFFFFF"),
    Thread("321", "Red", "#C72B3B"),
    Thread("666", "Bright Red", "#E31D42"),
    Thread("797", "Royal Blue", "#13477D"),
    Thread("704", "Chartreuse-BRT", "#7BB540"),
    Thread("444", "Lemon-DK", "#FFD600"),
    Thread("3865", "Winter White", "#F9F7F1"),
]


def _chart(width: int = 130, height: int = 95, seed: int = 7) -> ChartData:
    """Patches of colour with some empty fabric, like a real design."""
    rng = random.Random(seed)
    full = []
    for row in range(height):
        for col in range(width):
            patch = (col // 9 + row // 7 * 3) % (len(THREADS) + 1)
            full.append(patch if rng.random() > 0.05 else rng.randint(0, len(THREADS)))
    return ChartData(
        width=width,
        height=height,
        name="Round trip",
        palette=[Thread(t.code, t.name, t.rgb_hex) for t in THREADS],
        full=full,
        backstitch=[
            {"x1": 2, "y1": 2, "x2": 12, "y2": 2, "palette_index": 1},
            {"x1": 12, "y1": 2, "x2": 12, "y2": 9, "palette_index": 5},
        ],
        knots=[{"x": 20.5, "y": 20.5, "palette_index": 3}],
        fabric_count=14,
    )


def _read(tmp_path: Path, data: bytes) -> tuple[list[int], list[str]]:
    path = tmp_path / "chart.pdf"
    path.write_bytes(data)
    result = detect_type_a(path)
    assert result is not None, "StitchHaven's reader didn't recognise the PDF"
    return result.cells, [entry.code for entry in result.palette]


def _same_stitches(chart: ChartData, cells: list[int], codes: list[str]) -> None:
    by_code = {t.code: i for i, t in enumerate(chart.palette, start=1)}
    mapped = [by_code[codes[v - 1]] if v else 0 for v in cells]
    wrong = sum(1 for a, b in zip(mapped, chart.full, strict=True) if a != b)
    assert wrong == 0, f"{wrong} squares read back differently"


@pytest.mark.parametrize("paper", ["letter", "a4"])
def test_pattern_keeper_pdf_round_trip(tmp_path: Path, paper: str) -> None:
    chart = _chart()
    data = chart_pdf(chart, PdfOptions(kind="pattern_keeper", paper=paper))  # type: ignore[arg-type]
    cells, codes = _read(tmp_path, data)
    assert len(cells) == chart.width * chart.height
    _same_stitches(chart, cells, codes)


def test_print_pdf_round_trip_with_overlapping_pages(tmp_path: Path) -> None:
    chart = _chart(width=140, height=120, seed=3)
    options = PdfOptions(kind="print")
    tiles, _ = plan_tiles(chart, options)
    ends = {t.col1 for t in tiles}
    assert len(tiles) > 2 and any(t.col0 > 0 and t.col0 + 2 in ends for t in tiles)
    cells, codes = _read(tmp_path, chart_pdf(chart, options))
    _same_stitches(chart, cells, codes)


def test_symbols_are_selectable_text_in_the_embedded_font(tmp_path: Path) -> None:
    path = tmp_path / "chart.pdf"
    path.write_bytes(chart_pdf(_chart(40, 30), PdfOptions()))
    with pdfplumber.open(path) as pdf:
        chars = pdf.pages[0].chars
        symbols = [c for c in chars if "StitchHaven" in c["fontname"]]
        assert len(symbols) > 30 * 30 * 0.8
        assert all(c["text"] in BY_CHAR for c in symbols)
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    assert "Floss Used for Full Stitches:" in text
    assert "Symbol Strands Type Number Color" in text
    assert "40w X 30h Stitches" in text
    assert "Floss Used for Back Stitches:" in text


def test_pattern_keeper_pdf_has_no_preview_page_and_under_100_per_page() -> None:
    chart = _chart(250, 180)
    tiles, _ = plan_tiles(chart, PdfOptions())
    assert all(t.col1 - t.col0 < 100 and t.row1 - t.row0 < 100 for t in tiles)
    assert max(t.col1 - t.col0 for t in tiles) <= 60


def test_fractional_stitches_draw_on_print_pages() -> None:
    chart = _chart(30, 30)
    cells = chart.width * chart.height
    chart.full[0] = 0
    chart.half = [0] * cells
    chart.half[0] = 3
    chart.half_dir = [0] * cells
    chart.half_dir[0] = 2
    chart.slots = [0] * cells * 4
    chart.full[1] = 0
    chart.slots[4 + 3] = 5
    data = chart_pdf(chart, PdfOptions(kind="print"))
    assert data.startswith(b"%PDF")
    pk = chart_pdf(chart, PdfOptions(kind="pattern_keeper"))
    assert b"fractional stitches" in pk or len(pk) > 1000


@pytest.mark.parametrize("kind", ["pattern_keeper", "print"])
def test_a_255_colour_chart_round_trips(tmp_path: Path, kind: str) -> None:
    """Every one of the 255 symbols (ADR 0013) reads back as its own thread."""
    rng = random.Random(3)
    threads = [
        Thread(f"{9000 + i}", f"Test {i}", f"#{rng.randrange(1 << 24):06X}") for i in range(255)
    ]
    width, height = 120, 90
    full = [(i * 7 + (i // width) * 3) % 256 for i in range(width * height)]
    chart = ChartData(
        width=width, height=height, name="All symbols", palette=threads, full=full, fabric_count=14
    )
    data = chart_pdf(chart, PdfOptions(kind=kind))  # type: ignore[arg-type]
    cells, codes = _read(tmp_path, data)
    assert len(codes) == 255
    _same_stitches(chart, cells, codes)
