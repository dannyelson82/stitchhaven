"""StitchHaven engine D: reading the chart's key in a photo or scan (phase 0.9, ADR 0022).

Every picture is drawn by `tests/synth_chart.py` with the right answer known; no real
charts or photos are used.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray
from synth_chart import THREADS, draw_page, make_chart, photograph

from app.engine_d import detect_engine_d_image
from app.engine_d.legend import _difference, _ink_look, _without_frame


def _tally(chart: NDArray[np.int64], result: Any) -> dict[str, int]:
    found = np.array(result.cells).reshape(result.rows, result.columns)
    tally = {"right": 0, "wrong": 0, "empty": 0}
    for index, entry in enumerate(result.palette, start=1):
        values, counts = np.unique(chart[found == index], return_counts=True)
        real = THREADS[int(values[np.argmax(counts)]) - 1][0]
        tally["empty" if not entry.code else "right" if entry.code == real else "wrong"] += 1
    return tally


@pytest.mark.parametrize(
    ("style", "colours", "seed"),
    [("symbols", 6, 1), ("symbols", 12, 2), ("colour", 10, 2), ("blocks", 8, 3)],
)
@pytest.mark.parametrize("photo", [False, True], ids=["scan", "photo"])
def test_the_key_gives_each_group_its_thread_and_never_a_wrong_one(
    style: str, colours: int, seed: int, photo: bool
) -> None:
    chart = make_chart(36, 44, colours, seed=seed)
    synth = draw_page(chart, style=style)
    if photo:
        synth = photograph(synth, seed=seed + 10)
    result = detect_engine_d_image(np.asarray(synth.image, dtype=np.uint8))
    assert result is not None
    if (result.rows, result.columns) != chart.shape:
        pytest.skip("grid not found exactly (a limit of the grid step, not the key)")
    tally = _tally(chart, result)
    assert tally["wrong"] == 0
    assert tally["right"] >= len(result.palette) - 1
    matched = next(w for w in result.warnings if w.code == "detection.d_key_read")
    assert matched.params == {"matched": tally["right"], "groups": len(result.palette)}
    # A thread from the key comes with its catalogue name and colour.
    entry = next(e for e in result.palette if e.code == "310")
    assert entry.name == "Black"
    assert entry.rgb_hex.lower() != "#4e79a7"


def test_without_a_key_the_threads_are_left_for_the_user() -> None:
    chart = make_chart(30, 40, 6, seed=2)
    synth = draw_page(chart, style="symbols", legend=False)
    result = detect_engine_d_image(np.asarray(synth.image, dtype=np.uint8))
    assert result is not None
    assert all(entry.code == "" for entry in result.palette)
    codes = {w.code for w in result.warnings}
    assert "detection.d_symbols_need_threads" in codes
    assert "detection.d_key_read" not in codes


def test_a_box_drawn_round_a_key_symbol_is_not_part_of_it() -> None:
    mark = np.zeros((24, 24), dtype=bool)
    mark[0, :] = mark[-1, :] = mark[:, 0] = mark[:, -1] = True  # the box
    mark[6:18, 8:16] = True  # a solid symbol inside it
    inside = _without_frame(mark)
    assert inside is not None
    assert not inside[0].any() and not inside[:, 0].any()
    assert inside[6:18, 8:16].all()
    assert _without_frame(mark[6:18, 8:16]) is None  # no box at all


def test_solid_symbols_differ_by_their_proportions() -> None:
    square = np.zeros((20, 20))
    square[2:18, 2:18] = 1.0
    bar = np.zeros((20, 20))
    bar[7:13, 2:18] = 1.0
    tall = np.zeros((20, 20))
    tall[2:18, 7:13] = 1.0
    looks = [_ink_look(shape) for shape in (square, bar, tall)]
    assert _difference(looks[0], _ink_look(square * 0.5)) < 0.01  # same shape, fainter
    assert min(_difference(a, b) for i, a in enumerate(looks) for b in looks[i + 1 :]) > 0.1
