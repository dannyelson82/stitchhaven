"""Colour maths (phase 0.5): conversions and CIEDE2000."""

from __future__ import annotations

import pytest

from app.colour import (
    delta_e_2000,
    hex_to_lab,
    lab_to_p3,
    lab_to_srgb_hex,
    nudge,
    p3_string,
    srgb_to_lab,
)

# Sharma, Wu and Dalal (2005), test data pairs 1, 7, 13, 17, 25, 34.
SHARMA = [
    ((50.0000, 2.6772, -79.7751), (50.0000, 0.0000, -82.7485), 2.0425),
    ((50.0000, 0.0000, 0.0000), (50.0000, -1.0000, 2.0000), 2.3669),
    ((50.0000, 2.4900, -0.0010), (50.0000, -2.4900, 0.0011), 7.2195),
    ((50.0000, 2.5000, 0.0000), (73.0000, 25.0000, -18.0000), 27.1492),
    ((60.2574, -34.0099, 36.2677), (60.4626, -34.1751, 39.4387), 1.2644),
    ((2.0776, 0.0795, -1.1350), (0.9033, -0.0636, -0.5514), 0.9082),
]


@pytest.mark.parametrize(("a", "b", "expected"), SHARMA)
def test_delta_e_2000_matches_the_published_test_data(
    a: tuple[float, float, float], b: tuple[float, float, float], expected: float
) -> None:
    assert delta_e_2000(a, b) == pytest.approx(expected, abs=1e-4)
    assert delta_e_2000(b, a) == pytest.approx(expected, abs=1e-4)


def test_white_and_black() -> None:
    assert srgb_to_lab((255, 255, 255)) == pytest.approx((100, 0, 0), abs=0.01)
    assert srgb_to_lab((0, 0, 0)) == pytest.approx((0, 0, 0), abs=0.01)


def test_srgb_round_trips_through_lab() -> None:
    for colour in ("#050505", "#b0000c", "#7b3f00", "#abc1e1", "#ffffff", "#2e8b57"):
        assert lab_to_srgb_hex(hex_to_lab(colour)) == colour


def test_pure_srgb_red_is_inside_p3() -> None:
    r, g, b = lab_to_p3(hex_to_lab("#ff0000"))
    # sRGB red in Display P3 (CSS Color 4 example: about 0.9175 0.2003 0.1386).
    assert (r, g, b) == pytest.approx((0.9175, 0.2003, 0.1386), abs=2e-3)
    assert [float(c) for c in p3_string(hex_to_lab("#ffffff")).split()] == pytest.approx(
        [1, 1, 1], abs=2e-4
    )


def test_nudge_moves_lightness_warmth_and_chroma() -> None:
    base = (50.0, 10.0, 10.0)
    assert nudge(base, lighter=2)[0] == 52
    assert nudge(base, warmer=2)[2] == 12
    vivid = nudge(base, vivid=2)
    assert vivid[1] == pytest.approx(11) and vivid[2] == pytest.approx(11)
    assert nudge((99.0, 0, 0), lighter=5)[0] == 100
