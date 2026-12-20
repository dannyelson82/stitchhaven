"""StitchHaven: FlossCross PDF reader (ADR 0016), on made-up PDFs built like a real
FlossCross "Pattern Keeper" export: one character of the symbol font per square, a thin
line lattice (bold every 10), ruler numbers centred on every tenth line, and a key page
with "Symbol / Number / Name" columns."""

# mypy: disable-error-code="no-untyped-call"
from __future__ import annotations

import os
import random
from collections import Counter
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.flosscross_pdf import detect_flosscross

PITCH = 8.5
LEFT = 56.7
TOP = 56.7
KEY = [
    ("A", "DMC 310", "Black"),
    ("B", "DMC 321", "Red"),
    ("C", "DMC 3866", "Mocha - Ultra Very Light"),
    ("D", "DMC B5200", "Snow White"),
    ("E", "DMC 08", "Driftwood - Dark"),
]


def _chart(columns: int, rows: int, seed: int = 1) -> list[list[int]]:
    rng = random.Random(seed)
    return [[rng.randrange(len(KEY)) for _ in range(columns)] for _ in range(rows)]


def _grid_page(
    document: pymupdf.Document,
    chart: list[list[int]],
    first_column: int,
    columns: int,
    rulers: bool = True,
) -> None:
    rows = len(chart)
    page = document.new_page(width=2 * LEFT + columns * PITCH, height=2 * TOP + rows * PITCH)
    for i in range(columns + 1):
        x = LEFT + i * PITCH
        width = 1.13 if (first_column + i) % 10 == 0 else 0.57
        page.draw_line((x, TOP), (x, TOP + rows * PITCH), color=(0.31, 0.31, 0.31), width=width)
    for j in range(rows + 1):
        y = TOP + j * PITCH
        width = 1.13 if j % 10 == 0 else 0.57
        page.draw_line(
            (LEFT, y), (LEFT + columns * PITCH, y), color=(0.31, 0.31, 0.31), width=width
        )
    # The frame a little outside the grid, as FlossCross draws it.
    page.draw_rect(
        pymupdf.Rect(LEFT - 11, TOP - 11, LEFT + columns * PITCH + 11, TOP + rows * PITCH + 11),
        color=(0.31, 0, 0),
        width=0.57,
    )
    for j in range(rows):
        for i in range(columns):
            symbol = KEY[chart[j][first_column + i]][0]
            page.insert_text(
                (LEFT + i * PITCH + 1.5, TOP + (j + 1) * PITCH - 1.5),
                symbol,
                fontname="cour",
                fontsize=7.2,
            )
    if rulers:
        for i in range(columns + 1):
            if (first_column + i) % 10 == 0 and first_column + i > 0:
                label = str(first_column + i)
                width = pymupdf.get_text_length(label, fontname="helv", fontsize=10)
                page.insert_text((LEFT + i * PITCH - width / 2, TOP - 3), label, fontsize=10)
        for j in range(10, rows + 1, 10):
            page.insert_text((LEFT - 17, TOP + j * PITCH + 3.5), str(j), fontsize=10)


def _key_page(document: pymupdf.Document) -> None:
    page = document.new_page(width=595, height=842)
    page.insert_text((60, 60), "Symbol", fontsize=10)
    page.insert_text((120, 60), "Number", fontsize=10)
    page.insert_text((220, 60), "Name", fontsize=10)
    for k, (symbol, number, name) in enumerate(KEY):
        y = 80 + 18 * k
        page.insert_text((70, y), symbol, fontname="cour", fontsize=10)
        page.insert_text((120, y), number, fontsize=10)
        page.insert_text((220, y), name, fontsize=10)
    page.insert_text((300, 820), "Produced using FlossCross", fontsize=8)


def _pdf(tmp_path: Path, chart: list[list[int]], pages: list[tuple[int, int]], **kw: bool) -> Path:
    document = pymupdf.open()
    for first_column, columns in pages:
        _grid_page(document, chart, first_column, columns, **kw)
    _key_page(document)
    document.set_metadata({"creator": "flosscross - test", "producer": "jsPDF 3.0.1"})
    path = tmp_path / "chart.pdf"
    document.save(path)
    return path


def _expected(chart: list[list[int]]) -> list[int]:
    return [value + 1 for row in chart for value in row]


def test_one_page_chart_is_read_exactly(tmp_path: Path) -> None:
    chart = _chart(30, 24)
    result = detect_flosscross(_pdf(tmp_path, chart, [(0, 30)]))
    assert result is not None
    assert (result.columns, result.rows) == (30, 24)
    assert [e.code for e in result.palette] == ["310", "321", "3866", "B5200", "08"]
    assert result.palette[2].name == "Mocha - Ultra Very Light"
    assert result.palette[0].rgb_hex == "#000000"
    assert result.palette[4].rgb_hex != "#9a9a9a"  # 08 is in the shipped DMC table
    assert result.cells == _expected(chart)
    counts = Counter(_expected(chart))
    assert [e.count_full for e in result.palette] == [counts[i + 1] for i in range(len(KEY))]
    assert result.confidence == 1.0
    assert result.palette[0].symbol_glyph is not None
    assert result.palette[0].symbol_glyph.page_number == 2
    assert {w.code for w in result.warnings} == {"detection.flosscross_read"}


def test_pages_are_placed_by_their_ruler_numbers(tmp_path: Path) -> None:
    chart = _chart(40, 20, seed=2)
    result = detect_flosscross(_pdf(tmp_path, chart, [(0, 20), (20, 20)]))
    assert result is not None
    assert (result.columns, result.rows) == (40, 20)
    assert result.cells == _expected(chart)


def test_pages_without_rulers_are_left_to_the_other_readers(tmp_path: Path) -> None:
    chart = _chart(40, 20, seed=3)
    assert detect_flosscross(_pdf(tmp_path, chart, [(0, 20), (20, 20)], rulers=False)) is None


def test_other_pdfs_are_not_taken(tmp_path: Path) -> None:
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), "Just a letter")
    path = tmp_path / "other.pdf"
    document.save(path)
    assert detect_flosscross(path) is None
    fixtures = Path(__file__).resolve().parents[2] / "fixtures"
    for pdf in sorted(fixtures.glob("*/*.pdf")):
        assert detect_flosscross(pdf) is None, pdf.name


def test_upload_prefills_the_import_wizard(tmp_path: Path, client: TestClient) -> None:
    chart = _chart(20, 20, seed=4)
    path = _pdf(tmp_path, chart, [(0, 20)])
    response = client.post(
        "/api/imports", files={"file": ("chart.pdf", path.read_bytes(), "application/pdf")}
    )
    assert response.status_code == 200, response.text
    job = client.get(f"/api/imports/{response.json()['id']}").json()
    assert job["detecting"] is False
    assert job["detection"]["grid_type"] == "A"
    config = job["config"]
    assert (config["rows"], config["columns"]) == (20, 20)
    assert [e["code"] for e in config["palette"]] == ["310", "321", "3866", "B5200", "08"]
    assert config["palette"][0]["symbol_svg"].startswith("<svg")
    assert config["detected_cells"] == _expected(chart)


REAL = os.environ.get("STITCHHAVEN_TESTCHARTS")


@pytest.mark.skipif(not REAL, reason="real test charts live outside the repo")
def test_real_flosscross_export() -> None:
    """Expectations measured on the owner's own FlossCross export (not in the repo)."""
    path = Path(REAL or "") / "pk-exports" / "flosscross-pattern-keeper-1.pdf"
    if not path.exists():
        pytest.skip("sample not present")
    result = detect_flosscross(path)
    assert result is not None
    assert (result.columns, result.rows) == (150, 150)
    assert len(result.palette) == 25
    assert result.cells.count(0) == 0
    counts = {e.code: e.count_full for e in result.palette}
    # 924 and 939 print the same letter "o": told apart by glyph only.
    assert (counts["924"], counts["939"], counts["823"], counts["B5200"]) == (
        2421,
        2614,
        2810,
        1126,
    )
