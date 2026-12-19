"""StitchHaven phase 0.3: PCStitch 7 import (synthetic files only).

`_fixture` is a Python port of stitchx's `tests/fixtures/pat/make-fixture.js`
(ISC); the expectations mirror its hand-written tests.
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

import pytest

from app.formats.chart import ChartError
from app.formats.pat import is_pat, parse_pat
from app.slots import BL, BR, HALF_BACKWARD, HALF_FORWARD, TL, TR

FIXTURES = Path(__file__).parent / "format_fixtures" / "pat"


def _fixture(**opts: Any) -> bytes:
    out = bytearray()

    def u8(n: int) -> None:
        out.extend(bytes([n]))

    def u16(n: int) -> None:
        out.extend(struct.pack("<H", n))

    def u32(n: int) -> None:
        out.extend(struct.pack("<I", n))

    def text(s: str) -> None:
        raw = s.encode("latin-1")
        u16(len(raw))
        out.extend(raw)

    w, h = opts.get("w", 3), opts.get("h", 2)
    head = f"PCStitch {opts.get('version', 7)} Pattern File".encode().ljust(256, b"\x00")
    out.extend(head)
    out.extend(bytes(8))
    for value in (w, h, 14, opts.get("fabric_y", 14)):
        u16(value)
    out.extend(bytes([255, 255, 255, 0]))
    for s in ("Test author", "", "Original fixture", "", "", "", ""):
        text(s)
    u16(2)
    u16(1)
    out.extend(b"PCStitch Floss Palette!!!")
    out.extend(bytes(4))
    palette = opts.get(
        "palette",
        [("DMC", "310", (0, 0, 0)), ("DMC", "321", (199, 43, 59))],
    )
    u16(len(palette))
    for scheme, ident, rgb in palette:
        record = bytearray(250)
        record[0 : len(scheme)] = scheme.encode("latin-1")
        record[33 : 33 + len(ident)] = ident.encode("latin-1")
        record[43 : 43 + len(ident)] = ident.encode("latin-1")
        record[77:80] = bytes(rgb)
        out.extend(record)
    for n, colour, kind in opts.get("runs", [(1, 1, 1), (1, 255, 255), (2, 2, 1), (2, 255, 255)]):
        u16(n)
        u8(colour)
        u8(kind)
    extras = opts.get("extras", [])
    u32(len(extras))
    for x, y, stitches in extras:
        u16(x)
        u16(y)
        for colour, kind in stitches:
            u8(colour)
            u8(kind)
    knots = opts.get("knots", [])
    u32(len(knots))
    for knot in knots:
        for v in knot:
            u16(v)
    lines = opts.get("lines", [])
    u32(len(lines))
    for line in lines:
        for v in line:
            u16(v)
    out.extend(opts.get("trailing", b""))
    return bytes(out)


def _codes(chart: Any) -> list[str | None]:
    return [chart.palette[v - 1].code if v else None for v in chart.full]


def test_column_major_grid_becomes_row_major() -> None:
    chart = parse_pat(_fixture())
    assert (chart.width, chart.height, chart.fabric_count) == (3, 2, 14)
    assert _codes(chart) == ["310", "321", None, None, "321", None]
    assert chart.palette[1].rgb_hex == "#C72B3B"
    assert chart.name == "Original fixture"


@pytest.mark.parametrize(
    ("source", "code"), [("White", "BLANC"), ("5200", "B5200"), ("Ecru", "ECRU")]
)
def test_dmc_aliases(source: str, code: str) -> None:
    chart = parse_pat(
        _fixture(w=1, h=1, palette=[("DMC", source, (255, 255, 255))], runs=[(1, 1, 1)])
    )
    assert chart.palette[0].code == code


def test_non_dmc_and_blends_are_placeholders() -> None:
    chart = parse_pat(
        _fixture(palette=[("Blend", "310+321", (100, 20, 30)), ("Anchor", "310", (1, 2, 3))])
    )
    assert [t.code for t in chart.palette] == ["U1", "U2"]
    assert any("placeholder" in w for w in chart.warnings)


@pytest.mark.parametrize(
    ("kind", "quadrants"),
    [(2, (TL, TR, BL)), (3, (TL, TR, BR)), (4, (TL, BL, BR)), (5, (TR, BL, BR)),
     (9, (TL,)), (10, (TR,)), (11, (BL,)), (12, (BR,))],
)  # fmt: skip
def test_fractional_types_fill_exact_slots(kind: int, quadrants: tuple[int, ...]) -> None:
    chart = parse_pat(_fixture(w=1, h=1, runs=[(1, 1, kind)]))
    assert chart.full == [0]
    assert chart.slots is not None
    assert [q for q in range(4) if chart.slots[q] == 1] == sorted(quadrants)


@pytest.mark.parametrize(("kind", "direction"), [(6, HALF_BACKWARD), (7, HALF_FORWARD)])
def test_half_stitches_keep_their_direction(kind: int, direction: int) -> None:
    chart = parse_pat(_fixture(w=1, h=1, runs=[(1, 1, kind)]))
    assert chart.half == [1] and chart.half_dir == [direction]


def test_extras_put_two_colours_in_one_square() -> None:
    chart = parse_pat(
        _fixture(runs=[(6, 255, 255)], extras=[(3, 2, [(1, 9), (2, 12), (255, 255), (255, 255)])])
    )
    assert chart.slots is not None
    assert chart.slots[5 * 4 + TL] == 1 and chart.slots[5 * 4 + BR] == 2


def test_backstitch_snap_points() -> None:
    chart = parse_pat(
        _fixture(runs=[(6, 255, 255)], lines=[(1, 1, 1, 3, 2, 9, 2), (1, 1, 5, 2, 1, 6, 1)])
    )
    assert chart.backstitch == [
        {"x1": 0.0, "y1": 0.0, "x2": 3.0, "y2": 2.0, "palette_index": 2},
        {"x1": 0.5, "y1": 0.5, "x2": 2.0, "y2": 0.5, "palette_index": 1},
    ]


def test_knots_trailing_data_and_odd_fabric_are_reported() -> None:
    chart = parse_pat(
        _fixture(runs=[(6, 255, 255)], knots=[(2, 2, 1)], trailing=b"xx", fabric_y=16)
    )
    text = " ".join(chart.warnings)
    assert "French knot" in text and "extra data" in text and "isn't square" in text


def test_stitchx_sample_files() -> None:
    sparse = parse_pat((FIXTURES / "sparse.pat").read_bytes())
    assert _codes(sparse) == ["310", "321", None, None, "321", None]
    empty = parse_pat((FIXTURES / "empty.pat").read_bytes())
    assert not any(empty.full)
    geometry = parse_pat((FIXTURES / "geometry.pat").read_bytes())
    assert geometry.slots is not None
    assert geometry.slots[5 * 4 + TL] == 1 and geometry.slots[5 * 4 + BR] == 2
    assert geometry.backstitch[0] == {"x1": 0, "y1": 0, "x2": 3, "y2": 2, "palette_index": 2}
    unsupported = parse_pat((FIXTURES / "unsupported.pat").read_bytes())
    assert any("French knot" in w for w in unsupported.warnings)


@pytest.mark.parametrize(
    "data",
    [
        b"GIMP pattern file",
        _fixture(version=8),
        _fixture()[:300],
        _fixture(runs=[(7, 1, 1)]),
        _fixture(runs=[(6, 3, 1)]),
    ],
)
def test_bad_files_are_refused(data: bytes) -> None:
    with pytest.raises(ChartError):
        parse_pat(data)


def test_every_truncation_is_refused_cleanly() -> None:
    data = _fixture(lines=[(1, 1, 1, 3, 2, 9, 2)])
    for cut in range(0, len(data) - 1, 7):
        with pytest.raises(ChartError):
            parse_pat(data[:cut])


def test_signature_check() -> None:
    assert is_pat(_fixture()) and not is_pat(b"PCStitch 7 Pattern Filez")
