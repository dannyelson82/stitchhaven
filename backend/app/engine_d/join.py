"""StitchHaven engine D: one chart from several photos (phase 0.9, ADR 0024).

Each photo is straightened and read on its own (its own angle, distance and bend), and
the squares of all the photos are grouped together, so a symbol has the same group
number in every photo. This module then works on those numbers only:

- :func:`find_offset`: where one photo's squares sit against another's, found by the
  squares themselves where the photos overlap (never by where the photos were taken).
- :func:`place`: every photo's position in the whole chart, joining the surest
  overlaps first. Photos that overlap no other are laid out to the right, for the user
  to move.
- :func:`merge`: the whole chart. Where photos overlap, the best view of each square
  wins (closest, most regular grid, away from the photo's edge, read with certainty);
  squares the photos disagree on are marked unsure.

Everything here is pure: arrays in, arrays out.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

MIN_AGREE = 20
"""Fewest stitched squares two photos must agree on to be joined."""
MIN_SHARE = 0.9
"""Of the overlap's stitched squares, the share that must agree."""
RUNNER_UP_SHARE = 0.1
RUNNER_UP_AGREE = 0.3
"""Another offset that agrees nearly as well (share within :data:`RUNNER_UP_SHARE`,
with at least this part of the agreeing squares) makes the join unsure: a repeating
border, or big areas of one colour. The photos are then left for the user to place."""
EDGE_SQUARES = 3
"""Squares this close to a photo's edge count as a poorer view."""
UNSURE_WEIGHT = 0.25


@dataclass(frozen=True)
class Part:
    """One photo's squares, as read."""

    labels: NDArray[np.int64]
    """(rows, cols): 0 = empty, 1..n = symbol group (shared by all the photos)."""
    unsure: NDArray[np.bool_]
    quality: float
    """How good a view the photo is: its square size in pixels times how regular its
    grid is (a close, straight-on photo scores highest)."""

    @property
    def shape(self) -> tuple[int, int]:
        rows, cols = self.labels.shape
        return int(rows), int(cols)


@dataclass(frozen=True)
class Offset:
    row: int
    """Where the second photo's top-left square sits in the first photo's squares."""
    col: int
    agree: int
    share: float


def _correlate(a: NDArray[np.float64], b: NDArray[np.float64]) -> NDArray[np.float64]:
    """``out[dy + hb - 1, dx + wb - 1]`` = sum over squares of a[y, x] * b[y - dy, x - dx]:
    how much ``a`` and ``b`` share with ``b``'s top left at (dy, dx) in ``a``."""
    ha, wa = a.shape
    hb, wb = b.shape
    h, w = ha + hb - 1, wa + wb - 1
    fa = np.fft.rfft2(a, (h, w))
    fb = np.fft.rfft2(b[::-1, ::-1], (h, w))
    return np.rint(np.fft.irfft2(fa * fb, (h, w)))


def find_offset(a: Part, b: Part) -> Offset | None:
    """Where ``b`` sits against ``a``, or ``None`` when no overlap is clear enough."""
    sure_a = (a.labels > 0) & ~a.unsure
    sure_b = (b.labels > 0) & ~b.unsure
    # Empty fabric counts too, but only next to stitches (huge blank areas would
    # match anywhere): what matters is that both photos see the same stitches.
    known_a = ~a.unsure
    known_b = ~b.unsure
    agree = np.zeros((a.shape[0] + b.shape[0] - 1, a.shape[1] + b.shape[1] - 1))
    for label in np.intersect1d(np.unique(a.labels[sure_a]), np.unique(b.labels[sure_b])):
        agree += _correlate(
            ((a.labels == label) & sure_a).astype(np.float64),
            ((b.labels == label) & sure_b).astype(np.float64),
        )
    # Stitched in either photo where the other photo sees the square clearly.
    either = (
        _correlate(sure_a.astype(np.float64), known_b.astype(np.float64))
        + _correlate(known_a.astype(np.float64), sure_b.astype(np.float64))
        - _correlate(sure_a.astype(np.float64), sure_b.astype(np.float64))
    )
    share = np.where(either > 0, agree / np.maximum(either, 1), 0.0)
    good = (agree >= MIN_AGREE) & (share >= MIN_SHARE)
    if not good.any():
        return None
    scores = np.where(good, agree, -1.0)
    best = np.unravel_index(int(np.argmax(scores)), scores.shape)
    best_agree = float(scores[best])
    rival = (share >= share[best] - RUNNER_UP_SHARE) & (
        agree >= max(MIN_AGREE, RUNNER_UP_AGREE * best_agree)
    )
    rival[best] = False
    if rival.any():
        return None
    return Offset(
        row=int(best[0]) - (b.shape[0] - 1),
        col=int(best[1]) - (b.shape[1] - 1),
        agree=int(best_agree),
        share=round(float(share[best]), 3),
    )


@dataclass(frozen=True)
class Placement:
    row: int
    col: int
    joined: bool
    """False: the photo overlaps no other clearly, so it was set aside for the user."""


def place(parts: list[Part]) -> list[Placement]:
    """Each photo's top-left square in the whole chart (all ≥ 0). Photos are joined by
    their surest overlaps first; a group of photos that joins nothing else is laid out
    to the right of the biggest group, and marked as not joined."""
    n = len(parts)
    edges: list[tuple[int, int, int, Offset]] = []
    for i in range(n):
        for j in range(i + 1, n):
            offset = find_offset(parts[i], parts[j])
            if offset is not None:
                edges.append((offset.agree, i, j, offset))
    edges.sort(key=lambda edge: -edge[0])

    group = list(range(n))
    position = [(0, 0)] * n
    for _, i, j, offset in edges:
        gi, gj = group[i], group[j]
        if gi == gj:
            continue
        # Move j's whole group so that j sits at i + offset.
        target = (position[i][0] + offset.row, position[i][1] + offset.col)
        dr, dc = target[0] - position[j][0], target[1] - position[j][1]
        for k in range(n):
            if group[k] == gj:
                position[k] = (position[k][0] + dr, position[k][1] + dc)
                group[k] = gi

    groups: dict[int, list[int]] = {}
    for k in range(n):
        groups.setdefault(group[k], []).append(k)
    ordered = sorted(groups.values(), key=lambda members: (-len(members), members[0]))
    out: list[Placement | None] = [None] * n
    right = 0
    for number, members in enumerate(ordered):
        top = min(position[k][0] for k in members)
        left = min(position[k][1] for k in members)
        width = max(position[k][1] + parts[k].shape[1] for k in members) - left
        for k in members:
            out[k] = Placement(
                row=position[k][0] - top,
                col=position[k][1] - left + right,
                joined=number == 0 and len(members) > 1,
            )
        right += width
    return [p for p in out if p is not None]


@dataclass(frozen=True)
class Joined:
    labels: NDArray[np.int64]
    """(rows, cols) of the whole chart."""
    unsure: NDArray[np.bool_]
    part: NDArray[np.int64]
    """Which photo each square was taken from (-1: no photo covers it)."""
    disagree: int
    """Squares two photos read differently."""


def _view_quality(part: Part) -> NDArray[np.float64]:
    rows, cols = part.shape
    r = np.minimum(np.arange(rows), np.arange(rows)[::-1])[:, None]
    c = np.minimum(np.arange(cols), np.arange(cols)[::-1])[None, :]
    edge = np.minimum(np.minimum(r, c) + 1, EDGE_SQUARES) / EDGE_SQUARES
    quality = part.quality * (0.6 + 0.4 * edge)
    return np.asarray(np.where(part.unsure, quality * UNSURE_WEIGHT, quality), np.float64)


def merge(parts: list[Part], placements: list[Placement]) -> Joined:
    rows = max(p.row + part.shape[0] for p, part in zip(placements, parts, strict=True))
    cols = max(p.col + part.shape[1] for p, part in zip(placements, parts, strict=True))
    labels = np.zeros((rows, cols), dtype=np.int64)
    chosen_unsure = np.zeros((rows, cols), dtype=bool)
    best = np.full((rows, cols), -np.inf)
    source = np.full((rows, cols), -1, dtype=np.int64)
    seen = np.full((rows, cols), -1, dtype=np.int64)
    """The first sure reading of each square, to spot photos that disagree."""
    disagree = np.zeros((rows, cols), dtype=bool)
    for index, (p, part) in enumerate(zip(placements, parts, strict=True)):
        h, w = part.shape
        window = (slice(p.row, p.row + h), slice(p.col, p.col + w))
        quality = _view_quality(part)
        better = quality > best[window]
        labels[window] = np.where(better, part.labels, labels[window])
        chosen_unsure[window] = np.where(better, part.unsure, chosen_unsure[window])
        source[window] = np.where(better, index, source[window])
        best[window] = np.maximum(best[window], quality)
        sure = ~part.unsure
        first = seen[window]
        disagree[window] |= sure & (first >= 0) & (first != part.labels)
        seen[window] = np.where(sure & (first < 0), part.labels, first)
    return Joined(
        labels=labels,
        unsure=chosen_unsure | disagree,
        part=source,
        disagree=int(disagree.sum()),
    )
