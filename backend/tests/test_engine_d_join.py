"""StitchHaven: joining the squares of several photos into one chart (ADR 0024)."""

from __future__ import annotations

import numpy as np
from synth_chart import make_chart

from app.engine_d.join import Part, Placement, find_offset, merge, place


def _part(chart: np.ndarray, rows: slice, cols: slice, quality: float = 10.0) -> Part:
    labels = chart[rows, cols].copy()
    return Part(labels=labels, unsure=np.zeros(labels.shape, bool), quality=quality)


def test_the_overlap_gives_the_offset() -> None:
    chart = make_chart(50, 60, 8, seed=1)
    a = _part(chart, slice(0, 30), slice(0, 35))
    b = _part(chart, slice(22, 50), slice(28, 60))
    offset = find_offset(a, b)
    assert offset is not None and (offset.row, offset.col) == (22, 28)
    assert offset.share == 1.0
    back = find_offset(b, a)
    assert back is not None and (back.row, back.col) == (-22, -28)


def test_no_overlap_or_too_little_gives_none() -> None:
    chart = make_chart(40, 80, 8, seed=2)
    a = _part(chart, slice(0, 40), slice(0, 40))
    b = _part(chart, slice(0, 40), slice(40, 80))
    assert find_offset(a, b) is None
    c = _part(chart, slice(0, 40), slice(39, 80))  # one shared column: 40 squares
    offset = find_offset(a, c)
    assert offset is None or (offset.row, offset.col) == (0, 39)


def test_misread_squares_in_the_overlap_still_join() -> None:
    rng = np.random.default_rng(3)
    chart = make_chart(50, 50, 10, seed=3)
    a = _part(chart, slice(0, 30), slice(0, 50))
    noisy = chart[18:50, 0:50].copy()
    wrong = rng.random(noisy.shape) < 0.05
    noisy[wrong] = rng.integers(0, 11, int(wrong.sum()))
    b = Part(labels=noisy, unsure=np.zeros(noisy.shape, bool), quality=10.0)
    offset = find_offset(a, b)
    assert offset is not None and (offset.row, offset.col) == (18, 0)


def test_a_repeating_pattern_is_not_joined_by_guess() -> None:
    tile = make_chart(6, 6, 4, seed=4)
    chart = np.tile(tile, (8, 8))
    a = _part(chart, slice(0, 30), slice(0, 30))
    b = _part(chart, slice(12, 42), slice(12, 42))
    assert find_offset(a, b) is None


def test_four_photos_of_one_chart_join_back_into_it() -> None:
    chart = make_chart(70, 90, 12, seed=5)
    pieces = [
        (slice(0, 40), slice(0, 50)),
        (slice(0, 40), slice(42, 90)),
        (slice(33, 70), slice(0, 50)),
        (slice(33, 70), slice(42, 90)),
    ]
    order = [3, 0, 2, 1]  # photos come in any order
    parts = [_part(chart, *pieces[i]) for i in order]
    placements = place(parts)
    assert all(p.joined for p in placements)
    joined = merge(parts, placements)
    assert joined.labels.shape == chart.shape
    assert np.array_equal(joined.labels, chart)
    assert joined.disagree == 0 and not joined.unsure.any()
    assert (joined.part >= 0).all()


def test_the_best_view_wins_and_disagreements_are_unsure() -> None:
    chart = make_chart(30, 60, 6, seed=6)
    near = _part(chart, slice(0, 30), slice(0, 36), quality=30.0)
    far_labels = chart[:, 24:60].copy()
    far_labels[10, 6] = (far_labels[10, 6] % 6) + 1  # misread: chart (10, 30)
    far = Part(labels=far_labels, unsure=np.zeros(far_labels.shape, bool), quality=10.0)
    joined = merge([near, far], [Placement(0, 0, True), Placement(0, 24, True)])
    assert joined.labels[10, 30] == chart[10, 30]  # the closer photo's reading
    assert joined.unsure[10, 30] and joined.disagree == 1
    assert joined.part[10, 30] == 0 and joined.part[10, 50] == 1


def test_a_sure_reading_beats_an_unsure_one() -> None:
    chart = make_chart(20, 40, 6, seed=7)
    a = _part(chart, slice(0, 20), slice(0, 25), quality=30.0)
    unsure = np.zeros(a.labels.shape, bool)
    unsure[5, 20] = True
    a = Part(labels=a.labels, unsure=unsure, quality=30.0)
    b = _part(chart, slice(0, 20), slice(15, 40), quality=10.0)
    joined = merge([a, b], [Placement(0, 0, True), Placement(0, 15, True)])
    assert joined.part[5, 20] == 1 and not joined.unsure[5, 20]


def test_a_photo_that_joins_nothing_is_set_aside_to_the_right() -> None:
    chart = make_chart(40, 120, 8, seed=8)
    a = _part(chart, slice(0, 40), slice(0, 45))
    b = _part(chart, slice(0, 40), slice(38, 80))
    c = _part(chart, slice(0, 40), slice(85, 120))  # a gap: no overlap
    placements = place([c, a, b])
    assert placements[1] == Placement(0, 0, True) and placements[2] == Placement(0, 38, True)
    assert placements[0] == Placement(0, 80, False)
