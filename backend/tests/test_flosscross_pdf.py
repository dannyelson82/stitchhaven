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
import upstream_fixtures  # StitchHaven (ADR 0036)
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
    fixtures = upstream_fixtures.ROOT  # StitchHaven: private copies (ADR 0036)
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


# Older FlossCross: every square is a small picture of its symbol, and the key repeats
# the pictures (separate copies) next to a colour swatch, with "N" and "Stitches" columns.
PICTURE_KEY = [
    ("DMC 310", "Black"),
    ("DMC 3866", "Mocha - Ultra Very Light"),
    ("DMC BLANK", "White"),
    ("DMC 158", "Cornflower Blue - Medium Very Dark"),
]


def _symbol_png(k: int, swatch: bool = False) -> bytes:
    import io

    from PIL import Image, ImageDraw

    image = Image.new("RGB", (32, 32), (200, 120, 40) if swatch else "white")
    if not swatch:
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, 31, 31), outline="black")
        draw.text((10, 8), "WXYZ"[k], fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _picture_pdf(tmp_path: Path, chart: list[list[int]], pages: list[tuple[int, int]]) -> Path:
    document = pymupdf.open()
    rows = len(chart)
    pictures = [_symbol_png(k) for k in range(len(PICTURE_KEY))]
    for first_column, columns in pages:
        page = document.new_page(width=2 * LEFT + columns * PITCH, height=2 * TOP + rows * PITCH)
        for j in range(rows):
            for i in range(columns):
                x, y = LEFT + i * PITCH, TOP + j * PITCH
                page.insert_image(
                    pymupdf.Rect(x, y, x + PITCH, y + PITCH),
                    stream=pictures[chart[j][first_column + i]],
                )
        for i in range(10, columns + 1, 10):
            label = str(first_column + i)
            width = pymupdf.get_text_length(label, fontname="helv", fontsize=10)
            page.insert_text((LEFT + i * PITCH - width / 2, TOP - 3), label, fontsize=10)
        for j in range(10, rows + 1, 10):
            page.insert_text((LEFT - 17, TOP + j * PITCH + 3.5), str(j), fontsize=10)
    page = document.new_page(width=595, height=842)
    for x, title in ((45, "N"), (68, "Symbol"), (130, "Number"), (200, "Name"), (356, "Stitches")):
        page.insert_text((x, 52), title, fontsize=9)
    counts = Counter(v for row in chart for v in row)
    for k, (number, name) in enumerate(PICTURE_KEY):
        y = 68 + 22 * k
        page.insert_text((45, y + 13), str(k + 1), fontsize=10)
        page.insert_image(pymupdf.Rect(68, y, 88, y + 20), stream=_symbol_png(k) + b"\0")
        page.insert_image(pymupdf.Rect(100, y, 120, y + 20), stream=_symbol_png(k, swatch=True))
        page.insert_text((130, y + 13), number, fontsize=10)
        page.insert_text((200, y + 13), name, fontsize=10)
        page.insert_text((356, y + 13), str(counts[k]), fontsize=10)
    page.insert_text((300, 820), "Produced using FlossCross", fontsize=8)
    document.set_metadata({"creator": "", "producer": "jsPDF 2.5.1"})
    path = tmp_path / "pictures.pdf"
    document.save(path)
    return path


def test_older_flosscross_with_picture_symbols_is_read_exactly(tmp_path: Path) -> None:
    rng = random.Random(7)
    chart = [[rng.randrange(len(PICTURE_KEY)) for _ in range(40)] for _ in range(20)]
    result = detect_flosscross(_picture_pdf(tmp_path, chart, [(0, 20), (20, 20)]))
    assert result is not None
    assert (result.columns, result.rows) == (40, 20)
    assert [e.code for e in result.palette] == ["310", "3866", "blanc", "158"]
    assert result.palette[2].rgb_hex != "#9a9a9a"  # "BLANK" is DMC's white
    assert result.palette[1].name == "Mocha - Ultra Very Light"  # no stitch count in it
    assert result.cells == [v + 1 for row in chart for v in row]
    assert result.confidence == 1.0
    assert {w.code for w in result.warnings} == {"detection.flosscross_pictures_read"}


DRAGON = (
    Path(os.environ.get("STITCHHAVEN_TESTCHARTS", "/nonexistent"))
    / "designer-charts/magical-rainbow-dragon-uncoloured.pdf"
)


@pytest.mark.skipif(not DRAGON.is_file(), reason="owner's chart isn't here")
def test_real_older_flosscross_chart() -> None:
    result = detect_flosscross(DRAGON)
    assert result is not None
    assert (result.columns, result.rows, len(result.palette)) == (200, 200, 116)
    assert 0 not in result.cells
    assert result.confidence == 1.0


# A chart built by PCStitch and re-saved by text recognition (ADR 0021): symbols written
# in runs, a "Symbol | Strands | Type | Number | Color" key with blends on two lines,
# pages overlapping by 3 squares, a page heading with a number, ruler labels pushed in
# at the ends of a narrow page, and grid lines lost on one page.
TABLE_KEY = [
    ("A", ["310"], ["Black"]),
    ("B", ["823"], ["Navy Blue-DK"]),
    ("C", ["823", "3799"], ["Navy Blue-DK", "Pewter Gray-VY DK"]),
    ("D", ["3750"], ["Antique Blue-VY DK"]),
]


def _table_pdf(tmp_path: Path, chart: list[list[int]], pages: list[tuple[int, int]]) -> Path:
    document = pymupdf.open()
    rows = len(chart)
    for number, (first, columns) in enumerate(pages, start=1):
        page = document.new_page(width=2 * LEFT + 58 * PITCH, height=2 * TOP + rows * PITCH)
        page.insert_text((LEFT, 22), f"Page {number}  The Chart", fontsize=9)
        lost = 2 if number == 1 else 0  # Page 1 loses its first two vertical lines.
        for i in range(lost, columns + 1):
            x = LEFT + i * PITCH
            page.draw_line((x, TOP), (x, TOP + rows * PITCH), color=(0.3, 0.3, 0.3), width=0.5)
        for j in range(rows + 1):
            y = TOP + j * PITCH
            page.draw_line((LEFT, y), (LEFT + columns * PITCH, y), color=(0.3, 0.3, 0.3), width=0.5)
        for j in range(rows):
            run = "".join(TABLE_KEY[chart[j][first + i]][0] for i in range(columns))
            page.insert_text(
                (LEFT + 1.4, TOP + (j + 1) * PITCH - 1.5),
                run,
                fontname="cour",
                fontsize=PITCH / 0.6,
            )
        for i in range(0, columns + 1):
            value = first + i
            if value % 10 or value == 0:
                continue
            label = str(value)
            width = pymupdf.get_text_length(label, fontname="helv", fontsize=8)
            x = LEFT + i * PITCH - width / 2
            x = min(max(x, LEFT), LEFT + columns * PITCH - width)  # pushed in at the ends
            page.insert_text((x, TOP - 3), label, fontsize=8)
        for j in range(10, rows + 1, 10):
            page.insert_text((LEFT - 14, TOP + j * PITCH + 3), str(j), fontsize=8)
    page = document.new_page(width=595, height=842)
    for x, title in (
        (60, "Symbol"),
        (110, "Strands"),
        (160, "Type"),
        (210, "Number"),
        (270, "Color"),
    ):
        page.insert_text((x, 100), title, fontsize=9)
    y = 125.0
    for symbol, numbers, names in TABLE_KEY:
        lines = len(numbers)
        page.insert_text((66, y + 6 * (lines - 1)), symbol, fontname="cour", fontsize=10)
        for k, (code, name) in enumerate(zip(numbers, names, strict=True)):
            line_y = y + 12 * k
            page.insert_text((115, line_y), "1" if lines == 2 else "2", fontsize=9)
            page.insert_text((160, line_y), "DMC", fontsize=9)
            page.insert_text((210, line_y), code, fontsize=9)
            page.insert_text((270, line_y), name, fontsize=9)
        y += 12 * lines + 8
    document.set_metadata({"creator": "ABBYY FineReader PDF 15", "producer": "ABBYY"})
    path = tmp_path / "table.pdf"
    document.save(path)
    return path


def test_a_table_key_chart_with_blends_is_read_exactly(tmp_path: Path) -> None:
    from app.flosscross_pdf import detect_symbol_key_chart

    rng = random.Random(11)
    chart = [[rng.randrange(len(TABLE_KEY)) for _ in range(75)] for _ in range(30)]
    path = _table_pdf(tmp_path, chart, [(0, 58), (55, 20)])
    assert detect_flosscross(path) is None  # not a FlossCross file
    result = detect_symbol_key_chart(path)
    assert result is not None
    assert (result.columns, result.rows) == (75, 30)
    assert [(e.code, e.blend_code) for e in result.palette] == [
        ("310", None),
        ("823", None),
        ("823", "3799"),
        ("3750", None),
    ]
    assert result.palette[2].name == "Navy Blue-DK + Pewter Gray-VY DK"
    assert result.cells == [v + 1 for row in chart for v in row]
    assert result.confidence == 1.0


KRAKEN_PDF = (
    Path(os.environ.get("STITCHHAVEN_TESTCHARTS", "/nonexistent"))
    / "designer-charts/the-kraken-bw.pdf"
)


@pytest.mark.skipif(not KRAKEN_PDF.is_file(), reason="owner's chart isn't here")
def test_real_table_key_chart_matches_pattern_keeper() -> None:
    from app.flosscross_pdf import detect_symbol_key_chart

    result = detect_symbol_key_chart(KRAKEN_PDF)
    assert result is not None
    assert (result.columns, result.rows, len(result.palette)) == (350, 350, 53)
    assert 0 not in result.cells
    by_thread = {(e.code, e.blend_code): e.count_full for e in result.palette}
    # As Pattern Keeper lists them (a blend under its first thread).
    assert by_thread[("823", None)] == 6472
    assert by_thread[("823", "3799")] == 2956
    assert by_thread[("939", None)] == 16306


def test_a_ruler_label_at_either_end_counts_for_the_end_line() -> None:
    from app.flosscross_pdf import _ruler_line

    assert _ruler_line(0.67, 8) == 0  # "110" pushed right to fit a narrow page
    assert _ruler_line(7.4, 8) == 8
    assert _ruler_line(4.98, 58) == 5


def test_the_stated_size_is_used_only_when_every_stitch_fits() -> None:
    from app.flosscross_pdf import _crop

    cells = [1, 2, 0, 3, 4, 0, 0, 0, 0]  # 3 x 3, stitches in the top-left 2 x 2
    assert _crop(cells, 3, 3, (2, 2)) == [1, 2, 3, 4]
    assert _crop(cells, 3, 3, (1, 2)) is None  # a stitch would be cut off
    assert _crop(cells, 3, 3, (4, 2)) is None  # bigger than the grid


RUDOLPH_PDF = (
    Path(os.environ.get("STITCHHAVEN_TESTCHARTS", "/nonexistent"))
    / "designer-charts/rudolph-ornament.pdf"
)


@pytest.mark.skipif(not RUDOLPH_PDF.is_file(), reason="owner's chart isn't here")
def test_real_table_key_chart_with_back_stitch_tables_matches_its_summary() -> None:
    from app.flosscross_pdf import detect_symbol_key_chart

    result = detect_symbol_key_chart(RUDOLPH_PDF)
    assert result is not None
    assert (result.columns, result.rows, len(result.palette)) == (116, 154, 23)
    by_thread = {(e.code, e.blend_code): e.count_full for e in result.palette}
    # As the chart's own Usage Summary lists them.
    assert by_thread[("310", None)] == 517
    assert by_thread[("blanc", None)] == 2485
    assert by_thread[("809", "blanc")] == 888


# A chart in quarters with rulers counted from the centre and a "Symbol | No. color |
# No. of threads" key in groups side by side, one symbol drawn as a shape (Winter Cabin's
# layout): 20 x 6 squares on two pages of 10 x 6, no overlap.
CENTRE_KEY = [("A", "310"), ("B", "823"), ("I", "3750"), ("C", "939")]


def _centre_pdf(tmp_path: Path, chart: list[list[int]]) -> Path:
    document = pymupdf.open()
    pitch = 14.4
    left, top = 81.6, 176.6
    for number, first in enumerate((0, 10), start=1):
        page = document.new_page(width=595, height=842)
        page.insert_text((left, 156), f"Page {number}", fontsize=10)
        for i in range(11):
            x = left + i * pitch
            page.draw_line((x, top), (x, top + 6 * pitch), color=(0.5, 0.5, 0.5), width=0.5)
        for j in range(7):
            y = top + j * pitch
            page.draw_line((left, y), (left + 10 * pitch, y), color=(0.5, 0.5, 0.5), width=0.5)
        page.draw_line((left, 839), (left + 10 * pitch, 839), width=0.5)  # far below
        for j in range(6):
            for i in range(10):
                symbol = CENTRE_KEY[chart[j][first + i]][0]
                page.insert_text(
                    (left + i * pitch + 3, top + (j + 1) * pitch - 3),
                    symbol,
                    fontname="hebo",
                    fontsize=10,
                )
        for line in (5, 10) if number == 2 else (1, 6):
            label = str(line if number == 2 else 11 - line)  # squares from the centre
            width = pymupdf.get_text_length(label, fontname="helv", fontsize=6)
            page.insert_text((left + line * pitch - width, top - 3), label, fontsize=6)
        for line in (5,):
            page.insert_text((left - 9, top + line * pitch + 2), str(line), fontsize=6)
    page = document.new_page(width=595, height=842)
    page.insert_text((60, 60), "finished size: 20w x 6h stitches", fontsize=10)
    page.insert_text((240, 128), "Full Cross Stitch.", fontsize=12)
    for x in (53, 300):
        page.insert_text((x, 150), "Symbol", fontsize=8)
        page.insert_text((x + 60, 150), "No. color", fontsize=8)
        page.insert_text((x + 124, 150), "No. of", fontsize=8)
        page.insert_text((x + 124, 160), "threads", fontsize=8)
    for k, (symbol, code) in enumerate(CENTRE_KEY):
        x = 53 if k < 2 else 300
        y = 185 + 19 * (k % 2)
        if symbol == "I":  # drawn as a filled shape, not written
            page.draw_polyline(
                [(x + 7, y - 9), (x + 12, y - 9), (x + 12, y), (x + 7, y), (x + 7, y - 9)],
                color=(0, 0, 0),
                fill=(0, 0, 0),
            )
        else:
            page.insert_text((x + 7, y), symbol, fontname="hebo", fontsize=10)
        page.insert_text((x + 69, y), code, fontsize=8)
        page.insert_text((x + 133, y), "2", fontsize=8)
    path = tmp_path / "centre.pdf"
    document.save(path)
    return path


def test_a_chart_with_centre_rulers_and_a_drawn_key_symbol_is_read_exactly(
    tmp_path: Path,
) -> None:
    from app.flosscross_pdf import detect_symbol_key_chart

    rng = random.Random(5)
    chart = [[rng.randrange(len(CENTRE_KEY)) for _ in range(20)] for _ in range(6)]
    result = detect_symbol_key_chart(_centre_pdf(tmp_path, chart))
    assert result is not None
    assert (result.columns, result.rows) == (20, 6)
    assert [e.code for e in result.palette] == ["310", "823", "3750", "939"]
    assert result.palette[3].name  # the key lists no names: taken from DMC's list
    assert result.cells == [v + 1 for row in chart for v in row]
    assert result.confidence == 1.0


WINTER_CABIN_PDF = (
    Path(os.environ.get("STITCHHAVEN_TESTCHARTS", "/nonexistent"))
    / "designer-charts/winter-cabin-mini-bw.pdf"
)


@pytest.mark.skipif(not WINTER_CABIN_PDF.is_file(), reason="owner's chart isn't here")
def test_real_chart_with_centre_rulers_matches_its_stated_count() -> None:
    from app.flosscross_pdf import detect_symbol_key_chart

    result = detect_symbol_key_chart(WINTER_CABIN_PDF)
    assert result is not None
    assert (result.columns, result.rows, len(result.palette)) == (60, 60, 22)
    assert sum(e.count_full or 0 for e in result.palette) == 2837  # "total stitch count"
    by_code = {e.code: e.count_full for e in result.palette}
    # The three symbols drawn as shapes in the key.
    assert (by_code["726"], by_code["918"], by_code["3752"]) == (6, 16, 90)


DESIGNER = Path(os.environ.get("STITCHHAVEN_TESTCHARTS", "/nonexistent")) / "designer-charts"


@pytest.mark.parametrize(
    ("name", "size", "threads", "stitches"),
    [
        ("black-white-pattern-1.pdf", (180, 180), 6, 25334),
        ("northern-light-winter-forest-bw.pdf", (200, 200), 44, 31458),
    ],
)
def test_real_picture_symbol_charts_whose_stitches_start_inside_the_grid(
    name: str, size: tuple[int, int], threads: int, stitches: int
) -> None:
    """Older FlossCross charts (a picture per square) where the stitches don't reach the
    grid's edge on some pages, and a last row of pages with only a few stitches. Every
    thread's count must equal the key's."""
    path = DESIGNER / name
    if not path.is_file():
        pytest.skip("owner's chart isn't here")
    import re

    import pymupdf

    from app.flosscross_pdf import detect_flosscross

    result = detect_flosscross(path)
    assert result is not None
    assert (result.columns, result.rows, len(result.palette)) == (*size, threads)
    with pymupdf.open(path) as document:
        text = "".join(page.get_text() for page in document)
    key = {m[1]: int(m[2]) for m in re.finditer(r"DMC (B?\d+)\n[^\n]+\n(\d+)\n", text)}
    counts = [result.cells.count(i) for i in range(1, threads + 1)]
    assert sum(counts) == stitches
    assert {e.code: counts[i] for i, e in enumerate(result.palette)} == key


def test_a_second_symbol_font_counts_only_if_it_is_in_the_key_and_on_the_chart() -> None:
    from app.flosscross_pdf import _other_symbol_fonts

    def span(font: str, text: str) -> dict[str, object]:
        return {"font": font, "chars": [(ord(c), 0, (0, 0), (0, 0, 1, 1)) for c in text]}

    traces = [
        [span("Times", "Thread key"), span("Main", "A"), span("Extra", "#")],  # the key
        # The chart: symbols, ruler numbers, and a label written without spaces.
        [span("Main", "AB"), span("Extra", "##"), span("Arial", "10"), span("Label", "midline")],
    ]
    assert _other_symbol_fonts(traces, "Main", key_pages=[0]) == frozenset({"Extra"})


TRUCK_PDF = DESIGNER / "vintage-red-truck-mini-bw.pdf"


@pytest.mark.skipif(not TRUCK_PDF.is_file(), reason="owner's chart isn't here")
def test_real_chart_with_coloured_squares_and_a_second_symbol_font() -> None:
    """Cross Stitch Pro Platinum: each square has a filled colour shape behind its
    symbol (not grid lines), and one symbol ("#") is written in another font."""
    from app.flosscross_pdf import detect_symbol_key_chart

    result = detect_symbol_key_chart(TRUCK_PDF)
    assert result is not None
    # "finished size: 60w x 60h", "DMC colors: 28", "total stitch count: 2837".
    assert (result.columns, result.rows, len(result.palette)) == (60, 60, 28)
    assert sum(e.count_full or 0 for e in result.palette) == 2837
    assert {e.code: e.count_full for e in result.palette}["3787"] == 15


SANTA_PDF = DESIGNER / "santa-claus-coming-to-town.pdf"


@pytest.mark.skipif(not SANTA_PDF.is_file(), reason="owner's chart isn't here")
def test_real_one_page_chart_whose_key_shows_symbols_as_pictures() -> None:
    """The chart and its key on one page; the key ("DMC | Anchor | Stitch Count") shows
    each symbol as a small picture on its colour, paired with the chart's symbols by
    look and colour."""
    from app.flosscross_pdf import detect_symbol_key_chart

    result = detect_symbol_key_chart(SANTA_PDF)
    assert result is not None
    assert (result.columns, result.rows, len(result.palette)) == (124, 184, 22)
    counts = {e.code: e.count_full for e in result.palette}
    # The key's own stitch counts. Three differ by a few stitches from what the chart
    # draws (319 789, 367 1157, 310 147): the chart is taken as it is.
    key = {"225": 22, "434": 480, "666": 660, "729": 388, "760": 237, "801": 168, "815": 103}
    key |= {"3753": 843, "3801": 2656, "3829": 414, "498": 122, "676": 125, "739": 99}
    key |= {"761": 106, "807": 175, "3752": 396, "3787": 75, "3809": 163, "3865": 286}
    assert {code: counts[code] for code in key} == key
    assert (counts["319"], counts["367"], counts["310"]) == (789, 1157, 147)


BIRDS_PDF = DESIGNER / "extraordinary-birds-pk.pdf"


@pytest.mark.skipif(not BIRDS_PDF.is_file(), reason="owner's chart isn't here")
def test_real_macstitch_chart_with_two_symbol_fonts() -> None:
    """MacStitch: symbols in two fonts, written with spaces between them; a "Number |
    Name" key running onto a second page; a stated size that counts a blank margin."""
    from app.flosscross_pdf import detect_symbol_key_chart

    result = detect_symbol_key_chart(BIRDS_PDF)
    assert result is not None
    assert (result.columns, result.rows, len(result.palette)) == (181, 225, 34)  # "181x225"
    assert not [w for w in result.warnings if w.code.startswith("type_a.unmapped")]
    counts = {e.code: e.count_full for e in result.palette}
    assert sum(counts.values()) == 18980
    assert (counts["310"], counts["BLANC"], counts["3847"]) == (3889, 549, 1357)


def test_the_stated_size_crop_moves_only_as_far_as_the_stitches_need() -> None:
    from app.flosscross_pdf import _crop

    cells = [0, 0, 0, 0, 0, 1, 1, 0, 0, 1, 1, 1]  # 4 x 3, stitches in columns 1-3
    assert _crop(cells, 4, 3, (3, 2)) == [1, 1, 0, 1, 1, 1]  # moved right and down by 1
    assert _crop(cells, 4, 3, (2, 3)) is None  # too narrow for the stitches
    assert _crop([1, 0, 0, 0], 2, 2, (1, 1)) == [1]  # fits at the top left: not moved
