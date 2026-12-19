"""StitchHaven phase 0.3: Pattern Maker .xsd import (synthetic charts only).

`_chart` ports stitchx's `tests/fixtures/xsd/generate.js` (ISC), including its
hard-coded key schedule, so the reader is checked against independent values.
"""

from __future__ import annotations

import struct
from typing import Any

import pytest

from app.formats.chart import ChartError
from app.formats.xsd import is_xsd, parse_xsd
from app.slots import BL, BR, HALF_BACKWARD, HALF_FORWARD, TL, TR

EMPTY = 0x0F000000


def _p16(buf: bytearray, at: int, value: int) -> None:
    struct.pack_into("<H", buf, at, value)


def _chart(**opts: Any) -> bytes:
    width, height = opts.get("width", 3), opts.get("height", 2)
    entries = opts.get("palette", [(0, "310", (0, 0, 0)), (0, "321", (200, 0, 0))])
    small = opts.get("small", [])
    joints = opts.get("joints", [])
    header = bytearray(763)
    _p16(header, 0, 0x0510)
    for i, value in enumerate(opts.get("version", (8, 4, 12, 4))):
        _p16(header, 6 + i * 2, value)
    _p16(header, 741, width)
    _p16(header, 743, height)
    struct.pack_into("<I", header, 745, len(small))
    _p16(header, 749, len(joints))
    _p16(header, 751, 14)
    _p16(header, 753, opts.get("spi_y", 14))
    _p16(header, 759, 0x1600)
    _p16(header, 761, len(entries))
    palette = bytearray(len(entries) * 123)
    for i, entry in enumerate(entries):
        brand, ident, rgb = entry[:3]
        extra = entry[3] if len(entry) > 3 else {}
        o = i * 123
        palette[o + 2] = brand
        palette[o + 3 : o + 3 + len(ident)] = ident.encode()
        palette[o + 55 : o + 58] = bytes(rgb)
        blends = extra.get("blends", [])
        _p16(palette, o + 59, len(blends))
        for j, (b_brand, b_id, strands) in enumerate(blends):
            palette[o + 61 + j * 12] = b_brand
            palette[o + 62 + j * 12 : o + 62 + j * 12 + len(b_id)] = b_id.encode()
            palette[o + 109 + j] = strands
        if extra.get("bead"):
            struct.pack_into("<I", palette, o + 113, 1)
    positions = bytearray(len(entries) * 2)
    for i in range(len(entries)):
        _p16(positions, i * 2, i)
    n = len(entries)
    fixed = bytes(n * (18 + 16) + 28080 + n * 12 + 380 + 56 + 109 + 2626 + 52 + 32 + 16412 + 512)
    words = opts.get("words", [0x00000000, 0x00010000, EMPTY, EMPTY, EMPTY, EMPTY])
    seed = [498347506, 626547637, 1679951037, 2146703145]
    shifts = [18, 25, 28, 30, 21, 26, 13, 22, 29, 30, 15, 23, 9, 20, 10, 5]
    key, rand = -228908503 & 0xFFFFFFFF, seed[0]
    encoded = bytearray(struct.pack("<5I", *seed, len(words)))
    for i, value in enumerate(words):
        encoded += struct.pack("<I", (value ^ key ^ rand) & 0xFFFFFFFF)
        s = shifts[i % 16]
        key = ((key << s) | (key >> (32 - s))) & 0xFFFFFFFF
        rand = (rand + seed[1]) & 0xFFFFFFFF
    out = bytearray(header + palette + positions + fixed + encoded)
    for record in small:
        out += bytes(record)
    out += bytes(4)  # no special models
    for j in joints:
        if j["kind"] == 3:
            b = bytearray(7 + len(j["points"]) * 4)
            _p16(b, 0, 3)
            _p16(b, 5, len(j["points"]))
            for i, (px, py) in enumerate(j["points"]):
                _p16(b, 7 + i * 4, px)
                _p16(b, 9 + i * 4, py)
        else:
            b = bytearray(12 if j["kind"] == 6 else 14)
            _p16(b, 0, j["kind"])
            _p16(b, 4, int(j["x"] * 2))
            _p16(b, 6, int(j["y"] * 2))
            if j["kind"] == 6:
                b[8] = j.get("pi", 0)
                _p16(b, 10, j.get("rotation", 0))
            else:
                _p16(b, 8, int(j.get("x2", 0) * 2))
                _p16(b, 10, int(j.get("y2", 0) * 2))
                b[12] = j.get("pi", 0)
        out += b
    return bytes(out)


def _codes(chart: Any) -> list[str | None]:
    return [chart.palette[v - 1].code if v else None for v in chart.full]


def test_full_crosses_in_row_order() -> None:
    chart = parse_xsd(_chart(words=[0x00010000, EMPTY, 0, EMPTY, 0x00010000, 0]))
    assert (chart.width, chart.height, chart.fabric_count) == (3, 2, 14)
    assert _codes(chart) == ["321", None, "310", None, "321", "310"]
    assert chart.palette[1].rgb_hex == "#C80000"


def test_run_length_expands_exactly() -> None:
    chart = parse_xsd(_chart(words=[0x40060000, 0]))
    assert _codes(chart) == ["310"] * 6


def test_halves_quarters_and_petites() -> None:
    chart = parse_xsd(
        _chart(
            words=[0x80000000, 0x80010000, 0x80020000, EMPTY, EMPTY, EMPTY],
            small=[
                [1, 0, 0, 0, 0, 0, 0, 0, 0, 0],  # "\" half, colour 0
                [2, 0, 0, 1, 0, 0, 0, 0, 0, 0],  # "/" half, colour 1
                [0, 15, 0, 0, 0, 1, 1, 0, 0, 0],  # four petites
            ],
        )
    )
    assert chart.half == [1, 2, 0, 0, 0, 0]
    assert chart.half_dir is not None
    assert chart.half_dir[:2] == [HALF_BACKWARD, HALF_FORWARD]
    assert chart.slots is not None
    cell = chart.slots[8:12]
    assert (cell[TL], cell[BL], cell[TR], cell[BR]) == (1, 2, 2, 1)


def test_quarters_go_to_their_corners() -> None:
    chart = parse_xsd(
        _chart(words=[0x80000000, EMPTY, EMPTY, EMPTY, EMPTY, EMPTY],
               small=[[4 | 32, 0, 0, 0, 1, 0, 0, 0, 0, 0]])
    )  # fmt: skip
    assert chart.slots is not None
    assert chart.slots[TL] == 2 and chart.slots[BR] == 1 and chart.slots[BL] == chart.slots[TR] == 0


def test_lines_knots_and_skipped_items() -> None:
    chart = parse_xsd(
        _chart(
            joints=[
                {"kind": 2, "x": 0, "y": 0, "x2": 3, "y2": 2, "pi": 1},
                {"kind": 5, "x": 0.5, "y": 0, "x2": 2.5, "y2": 2},
                {"kind": 1, "x": 1.5, "y": 0.5},
                {"kind": 6, "x": 0.5, "y": 0, "pi": 1, "rotation": 90},
                {"kind": 3, "points": [(0, 0), (30, 30)]},
            ]
        )
    )
    assert chart.backstitch == [{"x1": 0, "y1": 0, "x2": 3, "y2": 2, "palette_index": 2}]
    assert chart.knots == [{"x": 1.5, "y": 0.5, "palette_index": 1}]
    text = " ".join(chart.warnings)
    assert "straight (long) stitch" in text and "bead" in text and "curved stitch" in text


def test_non_dmc_threads_become_placeholders() -> None:
    chart = parse_xsd(
        _chart(
            palette=[
                (0, "310", (0, 0, 0), {"blends": [(0, "310", 1), (0, "321", 1)]}),
                (1, "403", (1, 2, 3)),
            ]
        )
    )
    assert [t.code for t in chart.palette] == ["U1", "U2"]
    assert "Anchor 403" in chart.palette[1].name
    assert any("placeholder" in w for w in chart.warnings)


@pytest.mark.parametrize(
    "data",
    [
        b'<?xml version="1.0"?><xs:schema/>',
        _chart(version=(8, 4, 11, 4)),
        _chart(words=[0x01000000, EMPTY, EMPTY, EMPTY, EMPTY, EMPTY]),  # unknown kind
        _chart(words=[0x00050000, EMPTY, EMPTY, EMPTY, EMPTY, EMPTY]),  # colour 5
        _chart(words=[0x40070000, 0]),  # run too long
        _chart(words=[EMPTY] * 6),  # nothing to import
        _chart(joints=[{"kind": 2, "x": 0, "y": 0, "x2": 9, "y2": 2}]),  # off chart
    ],
)
def test_bad_files_are_refused(data: bytes) -> None:
    with pytest.raises(ChartError):
        parse_xsd(data)


def test_every_truncation_is_refused_cleanly() -> None:
    data = _chart(joints=[{"kind": 2, "x": 0, "y": 0, "x2": 3, "y2": 2, "pi": 1}])
    for cut in [*range(0, 800, 37), *range(len(data) - 120, len(data) - 1)]:
        with pytest.raises(ChartError):
            parse_xsd(data[:cut])


def test_signature_check() -> None:
    assert is_xsd(_chart()) and not is_xsd(b"<?xml")


def test_upload_through_the_api(client: Any) -> None:
    # `client` is the signed-in test client from conftest.py.
    response = client.post(
        "/api/charts/import",
        files={"file": ("tiny.xsd", _chart(), "application/octet-stream")},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["width"], body["height"], body["colours"]) == (3, 2, 2)
