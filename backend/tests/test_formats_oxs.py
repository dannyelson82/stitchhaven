"""StitchHaven phase 0.3: OXS read/write (synthetic charts only)."""

from __future__ import annotations

import pytest

from app.formats.chart import ChartData, ChartError, Thread
from app.formats.oxs import parse_oxs, write_oxs
from app.slots import BL, BR, HALF_BACKWARD, HALF_FORWARD, TL, TR


def _sample() -> ChartData:
    w, h = 6, 4
    cells = w * h
    full = [0] * cells
    full[0] = 1
    full[7] = 2
    full[23] = 3
    half = [0] * cells
    half_dir = [0] * cells
    half[2], half_dir[2] = 2, HALF_FORWARD
    half[3], half_dir[3] = 3, HALF_BACKWARD
    slots = [0] * (cells * 4)
    # A 3/4 in colour 1 and a 1/4 in colour 3 in the same square (cell 9).
    for q in (TL, BL, BR):
        slots[9 * 4 + q] = 1
    slots[9 * 4 + TR] = 3
    slots[15 * 4 + BR] = 2
    return ChartData(
        width=w,
        height=h,
        name='Test & "quotes" <chart>',
        palette=[
            Thread("310", "Black", "#000000", symbol="▲"),
            Thread("B5200", "Snow White", "#FFFFFF", symbol="●", strands_full=1),
            Thread("666", "Bright Red", "#E31D42", symbol="x", strands_back=2),
        ],
        full=full,
        half=half,
        half_dir=half_dir,
        slots=slots,
        backstitch=[
            {"x1": 0, "y1": 0, "x2": 2, "y2": 1, "palette_index": 1},
            {"x1": 3, "y1": 2.5, "x2": 4, "y2": 3, "palette_index": 3},
        ],
        knots=[{"x": 1.5, "y": 1.5, "palette_index": 2}, {"x": 4, "y": 2, "palette_index": 1}],
        fabric_count=14,
    )


def test_round_trip_keeps_every_stitch() -> None:
    chart = _sample()
    back = parse_oxs(write_oxs(chart))
    assert (back.width, back.height, back.name, back.fabric_count) == (6, 4, chart.name, 14)
    assert [
        (t.code, t.name, t.rgb_hex, t.symbol, t.strands_full, t.strands_back) for t in back.palette
    ] == [
        (t.code, t.name, t.rgb_hex, t.symbol, t.strands_full, t.strands_back) for t in chart.palette
    ]
    assert back.full == chart.full
    assert back.half == chart.half
    assert back.half_dir == chart.half_dir
    assert back.slots == chart.slots
    assert back.backstitch == chart.backstitch
    assert back.knots == chart.knots
    assert back.warnings == []


def test_reads_ursa_three_quarter_stitches_and_cloth() -> None:
    xml = b"""<?xml version="1.0"?>
<chart><properties chartwidth="2" chartheight="1" charttitle="Ursa"/>
<palette>
 <palette_item index="0" number="cloth" name="cloth" color="FFFFFF"/>
 <palette_item index="1" number="DMC 310" name="Black" color="000000"/>
 <palette_item index="2" number="DMC 666" name="Red" color="E31D42"/>
</palette>
<fullstitches><stitch x="1" y="0" palindex="0"/></fullstitches>
<partstitches>
 <partstitch x="0" y="0" palindex1="1" palindex2="0" direction="1"/>
 <partstitch x="1" y="0" palindex1="1" palindex2="2" direction="2" major="2"/>
</partstitches>
</chart>"""
    chart = parse_oxs(xml)
    assert chart.full == [0, 0]  # cloth is not a stitch
    assert chart.slots is not None
    # Direction 1, one colour: everything but the top-right quadrant.
    assert chart.slots[0:4] == [1, 0, 1, 1]
    # Direction 2, two colours: TL to 1, BR to 2, the "/" diagonal to the major (2).
    assert chart.slots[4 + TL] == 1 and chart.slots[4 + BR] == 2
    assert chart.slots[4 + TR] == 2 and chart.slots[4 + BL] == 2


def test_number_without_colour_uses_dmc_colour_and_bare_numbers_are_dmc() -> None:
    xml = b"""<chart><properties chartwidth="1" chartheight="1"/>
<palette><palette_item index="1" number="310" name=""/></palette>
<fullstitches><stitch x="0" y="0" palindex="1"/></fullstitches></chart>"""
    chart = parse_oxs(xml, fallback_name="From file")
    assert chart.name == "From file"
    assert chart.palette[0].code == "310"
    assert chart.palette[0].rgb_hex.upper() != "#9A9A9A"
    assert chart.full == [1]


def test_bad_items_are_reported_not_fatal() -> None:
    xml = b"""<chart><properties chartwidth="2" chartheight="2"/>
<palette><palette_item index="1" number="DMC 310" color="000000"/></palette>
<fullstitches><stitch x="5" y="0" palindex="1"/><stitch x="0" y="0" palindex="9"/>
<stitch x="1" y="1" palindex="1"/></fullstitches></chart>"""
    chart = parse_oxs(xml)
    assert chart.full == [0, 0, 0, 1]
    assert any("outside the chart" in w for w in chart.warnings)
    assert any("unknown colour" in w for w in chart.warnings)


@pytest.mark.parametrize(
    "data",
    [
        b"not xml at all",
        b"<chart><palette/></chart>",
        b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><chart/>',
        b'<chart><properties chartwidth="5000" chartheight="2"/></chart>',
    ],
)
def test_unreadable_files_are_refused(data: bytes) -> None:
    with pytest.raises(ChartError):
        parse_oxs(data)


def test_upload_creates_a_pattern_and_export_gives_the_same_chart(client) -> None:  # type: ignore[no-untyped-def]
    original = write_oxs(_sample())
    response = client.post(
        "/api/charts/import",
        files={"file": ("sample.oxs", original, "application/xml")},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["width"], body["height"], body["colours"]) == (6, 4, 3)
    pattern_id = body["pattern_id"]

    grid = client.get(f"/api/patterns/{pattern_id}/grid").json()
    assert grid["width"] == 6 and grid["layer_slots"]

    exported = client.get(f"/api/patterns/{pattern_id}/export/oxs")
    assert exported.status_code == 200
    assert "attachment" in exported.headers["content-disposition"]
    again = parse_oxs(exported.content)
    first = parse_oxs(original)
    for field in ("full", "half", "half_dir", "slots", "backstitch", "knots"):
        assert getattr(again, field) == getattr(first, field), field


def test_upload_refuses_other_files(client) -> None:  # type: ignore[no-untyped-def]
    response = client.post("/api/charts/import", files={"file": ("x.txt", b"hello", "text/plain")})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "chart_format_unsupported"
    response = client.post(
        "/api/charts/import", files={"file": ("x.oxs", b"<oops", "application/xml")}
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "chart_file_invalid"
