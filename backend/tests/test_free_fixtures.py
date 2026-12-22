"""StitchHaven: the free test charts in ``fixtures/free/`` read back exactly.

They replace the copyrighted inherited PDFs in CI (ADR 0036): one per kind of chart
PDF, made by ``app/fixtures_free`` with a known design, so each reader is compared with
the truth.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from app.fixtures_free import type_a as free_a
from app.fixtures_free import type_c as free_c
from app.fixtures_free import type_e as free_e
from app.type_a import detect_type_a
from app.type_bc import detect_type_bc
from app.type_e import detect_type_e

FREE = Path(__file__).resolve().parents[2] / "fixtures" / "free"
TYPE_A = FREE / "type-a.pdf"
TYPE_C_OVERLAY = FREE / "type-c-overlay.pdf"
TYPE_C_FRAMED = FREE / "type-c-framed.pdf"
TYPE_E = FREE / "type-e.pdf"


def _codes_per_cell(cells: Sequence[int], codes: Sequence[str]) -> list[str | None]:
    return [codes[v - 1].upper() if v else None for v in cells]


def test_type_a_reads_every_stitch() -> None:
    truth = free_a.truth()
    result = detect_type_a(TYPE_A)
    assert result is not None
    assert (result.columns, result.rows) == (truth.width, truth.height)
    assert result.confidence == 1.0 and result.warnings == []
    codes = [e.code for e in result.palette]
    assert codes == [c.upper() if c.startswith("b") else c for c in truth.codes]
    assert _codes_per_cell(result.cells, codes) == _codes_per_cell(truth.full, truth.codes)
    assert result.fabric_count == truth.fabric_count

    half = {
        (i % truth.width, i // truth.width): codes[v - 1]
        for i, v in enumerate(result.cells_half or [])
        if v
    }
    assert half == truth.half
    quarter = {
        (i % truth.width, i // truth.width): codes[v - 1]
        for i, v in enumerate(result.cells_quarter or [])
        if v
    }
    assert quarter == truth.quarter
    knots = sorted((k.x, k.y, codes[k.palette_index - 1]) for k in result.french_knots)
    assert knots == sorted(truth.knots)
    lines = sorted((b.x1, b.y1, b.x2, b.y2, codes[b.palette_index - 1]) for b in result.backstitch)
    assert lines == sorted(truth.backstitch)


@pytest.mark.parametrize("path", [TYPE_C_OVERLAY, TYPE_C_FRAMED], ids=["overlay", "framed"])
def test_type_c_reads_every_stitch_and_symbol(path: Path) -> None:
    truth = free_c.truth()
    result = detect_type_bc(path)
    assert result is not None
    assert (result.columns, result.rows) == (truth.width, truth.height)
    assert result.grid_type == "C"  # symbols read: page 2 laid over, or page 1's own
    codes = [e.code for e in result.palette]
    assert sorted(c.upper() for c in codes) == sorted(c.upper() for c in truth.codes)
    assert _codes_per_cell(result.cells, codes) == _codes_per_cell(truth.full, truth.codes)


def test_type_c_overlay_is_sure_of_every_square() -> None:
    result = detect_type_bc(TYPE_C_OVERLAY)
    assert result is not None
    assert result.confidence == 1.0 and result.uncertain_cells == []


def test_type_c_flags_squares_drawn_off_their_key_colour() -> None:
    """The framed chart draws one thread a little off its key colour (as a real DMC
    chart was measured to): right thread, but every one of its squares flagged."""
    truth = free_c.truth()
    result = detect_type_bc(TYPE_C_FRAMED)
    assert result is not None
    assert sorted(result.uncertain_cells) == truth.cells_of(free_c.OFF_COLOUR_CODE)
    assert "type_bc.uncertain_cells" in {w.code for w in result.warnings}


def test_type_e_reads_every_stitch_by_count() -> None:
    truth = free_e.truth()
    result = detect_type_e(TYPE_E)
    assert result is not None
    assert (result.columns, result.rows) == (truth.width, truth.height)
    assert [e.match_method for e in result.palette] == ["count"] * len(truth.codes)
    codes = [e.code for e in result.palette]
    assert _codes_per_cell(result.cells, codes) == _codes_per_cell(truth.full, truth.codes)
    assert result.uncertain_cells == []
    # The preview, the key and the page map are never read as grid pages.
    assert {w.code for w in result.warnings} <= {"type_e.pages_without_axis_numbers"}


@pytest.mark.parametrize(
    ("path", "reader"),
    [(TYPE_A, "A"), (TYPE_C_OVERLAY, "C"), (TYPE_C_FRAMED, "C"), (TYPE_E, "E")],
)
def test_each_chart_is_claimed_by_its_own_reader_only(path: Path, reader: str) -> None:
    claimed = {
        "A": detect_type_a(path) is not None,
        "C": detect_type_bc(path) is not None,
        "E": detect_type_e(path) is not None,
    }
    assert claimed == {name: name == reader for name in claimed}


def test_the_committed_charts_are_what_the_generator_makes(tmp_path: Path) -> None:
    """Changing the generator without rewriting ``fixtures/free/`` fails here."""
    from app.fixtures_free.__main__ import main

    for made in main(tmp_path):
        committed = FREE / made.name
        if made.name == "type-e.pdf":
            # PyMuPDF names pictures by time: compare what's read, not the bytes.
            a, b = detect_type_e(made), detect_type_e(committed)
            assert a is not None and b is not None and a.cells == b.cells
        else:
            assert made.read_bytes() == committed.read_bytes(), made.name


def test_the_two_type_c_charts_share_a_template_fingerprint() -> None:
    """Same page size, fonts and wording, different content: a recipe saved on one is
    offered on the other (used by the e2e recipe test); the other kinds differ."""
    from app.fingerprint import compute_fingerprint

    prints = {
        p.name: compute_fingerprint(p, "pdf")
        for p in (TYPE_A, TYPE_C_OVERLAY, TYPE_C_FRAMED, TYPE_E)
    }
    assert prints["type-c-overlay.pdf"] == prints["type-c-framed.pdf"]
    assert len(set(prints.values())) == 3
