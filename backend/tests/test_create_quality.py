"""Create mode: quality report numbers (phase 0.6 Done-when) and patch helpers."""

from __future__ import annotations

import numpy as np
import pytest

from app.create.quality import grade, report
from app.create.regions import components, lone_mask
from app.shopping import skeins_for, whole


def g(rows: list[str]) -> np.ndarray:
    """A grid from strings: '.' = fabric, digits = palette index."""
    return np.array([[0 if c == "." else int(c) for c in row] for row in rows], dtype=np.int32)


def test_components_and_lone_stitches() -> None:
    grid = g(
        [
            "11.2",
            "1..2",
            "..3.",
            "1...",
        ]
    )
    labels, sizes = components(grid)
    assert sorted(sizes.tolist()) == [1, 1, 2, 3]
    assert labels[0, 2] == -1
    assert lone_mask(grid).tolist() == [
        [False, False, False, False],
        [False, False, False, False],
        [False, False, True, False],
        [True, False, False, False],
    ]


def test_diagonal_neighbours_are_not_lone() -> None:
    assert not lone_mask(g(["1.", ".1"])).any()


def test_report_counts() -> None:
    grid = g(
        [
            "1111222",
            "1111222",
            "1131222",
            "....444",
        ]
    )
    r = report(grid, waste_percent=20)
    assert r.colours == 4 and r.stitches == 24
    assert r.lone_stitches == 1 and r.lone_percent == pytest.approx(100 / 24, abs=0.01)
    # Patches: the 1s (11), the 2s (9), the lone 3, the 4s (3) → 4 patches.
    assert r.average_patch == pytest.approx(24 / 4)
    assert r.rare_colours == 4  # all under 30 stitches
    # Changes per row: 1→2, 1→3→1→2, 1→2, none → (1 + 3 + 1 + 0) / 4.
    assert r.thread_changes_per_row == pytest.approx(1.2, abs=0.05)
    assert r.thread_changes == "low"
    assert r.skeins == sum(whole(skeins_for(n)) for n in (11, 9, 1, 3))
    assert r.grade == "challenging"


def test_busy_rows_and_scattered_colours() -> None:
    checker = np.indices((6, 12)).sum(axis=0) % 2 + 1
    r = report(checker.astype(np.int32))
    assert r.busy_rows == 6
    assert r.scattered_colours == 2
    assert r.lone_percent == 0  # diagonal neighbours: no lone stitches, but busy


def test_grades() -> None:
    assert grade(0.1, 41, 12) == "very_easy"
    assert grade(0.6, 19, 25) == "good"
    assert grade(2.0, 8, 30) == "fair"
    assert grade(3.8, 6, 44) == "challenging"
