"""Skein estimates and the shopping list (phase 0.5)."""

from __future__ import annotations

import pytest

from app.shopping import ProjectNeed, shopping_list, skeins_for, whole


def test_an_8m_skein_covers_about_1575_crosses_with_20_percent_waste() -> None:
    assert skeins_for(1575) == pytest.approx(1.0, abs=0.001)
    assert skeins_for(1575, waste_percent=0) == pytest.approx(1 / 1.2, abs=0.001)


def test_smaller_stitches_and_fewer_strands_use_less() -> None:
    assert skeins_for(1000, fabric_count=28) == pytest.approx(skeins_for(1000) / 2)
    assert skeins_for(1000, fabric_count=28, over_two=True) == pytest.approx(skeins_for(1000))
    assert skeins_for(1000, strands=1) == pytest.approx(skeins_for(1000) / 2)
    assert skeins_for(1000, brand="Madeira") == pytest.approx(skeins_for(1000) * 0.8)
    assert skeins_for(0) == 0


def test_whole_rounds_up_but_ignores_noise() -> None:
    assert whole(1.0000000001) == 1
    assert whole(1.01) == 2
    assert whole(-3) == 0


def test_shopping_totals_are_project_needs_minus_stash() -> None:
    a = ProjectNeed("p1", "Roses", 1.4)
    b = ProjectNeed("p2", "Fox", 0.9)
    c = ProjectNeed("p2", "Fox", 0.3)
    needs = [
        ("DMC", "310", "Black", "#000000", a),
        ("DMC", "310", "Black", "#000000", b),
        ("DMC", "816", "Garnet", "#800000", c),
    ]
    lines = {line.code: line for line in shopping_list(needs, {("DMC", "310"): 1.0})}
    assert lines["310"].needed == pytest.approx(1.4 + 0.9)
    assert lines["310"].owned == 1
    assert lines["310"].to_buy == whole(1.4 + 0.9 - 1)  # 2
    assert [p.pattern_id for p in lines["310"].projects] == ["p1", "p2"]
    assert lines["816"].to_buy == 1
    # Owning more than needed: nothing to buy.
    assert shopping_list(needs, {("DMC", "310"): 5, ("DMC", "816"): 1})[0].to_buy == 0
