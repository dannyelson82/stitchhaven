"""Group squares into threads (§5.3 step 5), without AI.

- Each square's **fill** is the median colour of its crop (a symbol covers less than
  half of it); its **ink** is what differs clearly from the fill, as a small blurred
  map of the symbol's shape.
- **Colour charts** (several clearly coloured fills): group by fill colour, then split a
  colour group by symbol when two different symbols each appear often (two threads
  printed in nearly the same colour). The plain-paper group without ink is empty fabric.
- **Symbol charts** (fills are all paper): empty squares have no ink; the rest are
  grouped by symbol shape (normalised correlation, leader clustering refined a few
  times, near-duplicates merged).
- A square is **unsure** when it's barely closer to its group than to the next one,
  or not close to any.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]

INK_DISTANCE = 22.0
EMPTY_INK = 0.012
COLOUR_JOIN = 9.0
SYMBOL_JOIN = 0.9
SYMBOL_MERGE = 0.82
PAPER_L, PAPER_CHROMA = 82.0, 10.0
RING = 2
SAME_SYMBOL_SHIFTED = 0.85
SPLIT_MARGIN = 0.15
MERGE_GAP = 0.06
SAME_SYMBOL = 0.95


@dataclass
class Grouping:
    labels: NDArray[np.int64]
    """(rows, cols): 0 = empty fabric, 1..n = group, ordered by size."""
    unsure: NDArray[np.bool_]
    fills: Array
    """(n, 3) Lab fill colour per group (for symbol charts: the paper colour)."""
    representatives: list[tuple[int, int]]
    """(row, col) of the most typical square of each group."""
    colour_chart: bool


def _features(lab: NDArray[np.float32]) -> tuple[Array, Array, Array, Array]:
    """Fill colour (n, 3), ink fraction (n,), normalised ink shape (n, d), raw soft ink
    (n, d)."""
    side = lab.shape[-2]
    flat = lab.reshape(-1, side * side, 3).astype(np.float64)
    # The background is read from the crop's outer ring: symbols sit in the middle.
    ring = np.zeros((side, side), dtype=bool)
    ring[:RING, :] = ring[-RING:, :] = ring[:, :RING] = ring[:, -RING:] = True
    fill = np.median(flat[:, ring.ravel()], axis=1)
    distance = np.linalg.norm(flat - fill[:, None, :], axis=-1)
    # Soft ink (anti-aliased edges carry shape), compared after removing the average
    # symbol, so what tells symbols apart counts rather than "a dark blob in the middle".
    soft = np.clip((distance - 10.0) / 30.0, 0.0, 1.0)
    # The edge can catch a neighbouring (bold) grid line; symbols sit inside it.
    soft[:, ring.ravel()] = 0.0
    # How much ink: thin outline symbols (♡) have few dark pixels but clear soft ink.
    fraction = soft.mean(axis=1)
    soft = _recentre(soft, side)
    inked = fraction >= EMPTY_INK
    centred = soft - (soft[inked].mean(axis=0, keepdims=True) if inked.any() else 0.0)
    norms = np.linalg.norm(centred, axis=1, keepdims=True)
    shape = np.divide(centred, norms, out=np.zeros_like(centred), where=norms > 1e-6)
    return fill, fraction.astype(np.float64), shape.astype(np.float64), soft.astype(np.float64)


def _recentre(soft: Array, side: int) -> Array:
    """Move each symbol so its ink is centred: a grid line placed a pixel off shifts
    every symbol in that column, which mustn't look like a different symbol."""
    maps = soft.reshape(-1, side, side)
    total = maps.sum(axis=(1, 2))
    coords = np.arange(side, dtype=np.float64)
    safe = np.maximum(total, 1e-9)
    cy = (maps.sum(axis=2) @ coords) / safe
    cx = (maps.sum(axis=1) @ coords) / safe
    middle = (side - 1) / 2
    out = np.empty_like(maps, dtype=np.float32)
    for i in range(len(maps)):
        if total[i] < 1e-6:
            out[i] = maps[i]
            continue
        dy, dx = int(round(middle - cy[i])), int(round(middle - cx[i]))
        out[i] = np.roll(np.roll(maps[i], dy, axis=0), dx, axis=1)  # whole pixels: no blur
    return out.reshape(len(maps), -1).astype(np.float64)


def _shift_similarity(a: Array, b: Array, side: int, reach: int = 3) -> float:
    """Best normalised correlation of two symbol shapes, allowing a small shift."""
    img_a, img_b = a.reshape(side, side), b.reshape(side, side)
    best = -1.0
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            moved = np.roll(np.roll(img_b, dy, axis=0), dx, axis=1)
            x, y = img_a - img_a.mean(), moved - moved.mean()
            denominator = float(np.linalg.norm(x) * np.linalg.norm(y))
            if denominator > 1e-9:
                best = max(best, float((x * y).sum()) / denominator)
    return best


def _leader(points: Array, join: float, similarity: bool) -> NDArray[np.int64]:
    """Leader clustering then three refinement passes. ``similarity``: cosine
    similarity (higher is closer, join when ≥ ``join``); else Euclidean distance."""
    labels = np.full(len(points), -1, dtype=np.int64)
    centres: list[Array] = []
    for i, point in enumerate(points):
        if centres:
            stack = np.array(centres)
            scores = stack @ point if similarity else -np.linalg.norm(stack - point, axis=1)
            best = int(np.argmax(scores))
            ok = scores[best] >= join if similarity else -scores[best] <= join
            if ok:
                labels[i] = best
                continue
        centres.append(point.copy())
        labels[i] = len(centres) - 1
    for _ in range(3):
        stack = np.array([points[labels == k].mean(axis=0) for k in range(len(centres))])
        if similarity:
            stack /= np.maximum(np.linalg.norm(stack, axis=1, keepdims=True), 1e-9)
            labels = np.argmax(points @ stack.T, axis=1)
        else:
            labels = np.argmin(np.linalg.norm(points[:, None] - stack[None], axis=2), axis=1)
        used = np.unique(labels)
        remap = {old: new for new, old in enumerate(used)}
        labels = np.array([remap[v] for v in labels], dtype=np.int64)
        centres = [stack[k] for k in used]
    return labels


def _merge_symbols(
    shapes: Array, soft: Array, labels: NDArray[np.int64], side: int, reach: int = 2
) -> NDArray[np.int64]:
    """Merge symbol groups that are the same symbol: their average ink pictures match
    almost exactly once a small shift is allowed (measured on drawn charts: the same
    symbol ≥ 0.97, the most alike different symbols ≤ 0.93). All pairs are compared
    at once, then joined in one pass."""
    groups = np.unique(labels)
    k = len(groups)
    if k < 2:
        return labels
    raw = np.array([soft[labels == g].mean(axis=0) for g in groups]).reshape(k, side, side)

    def normalised(maps: Array) -> Array:
        flat = maps.reshape(k, -1)
        flat = flat - flat.mean(axis=1, keepdims=True)
        return flat / np.maximum(np.linalg.norm(flat, axis=1, keepdims=True), 1e-9)

    base = normalised(raw)
    best = np.full((k, k), -1.0)
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            moved = normalised(np.roll(np.roll(raw, dy, axis=1), dx, axis=2))
            best = np.maximum(best, base @ moved.T)
    best = np.maximum(best, best.T)
    parent = list(range(k))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, j in zip(*np.nonzero(np.triu(best >= SAME_SYMBOL, 1)), strict=True):
        parent[root(int(i))] = root(int(j))
    mapping = {int(g): int(groups[root(i)]) for i, g in enumerate(groups)}
    return np.array([mapping[int(v)] for v in labels], dtype=np.int64)


def _merge(
    points: Array, labels: NDArray[np.int64], threshold: float, similarity: bool
) -> NDArray[np.int64]:
    while True:
        groups = np.unique(labels)
        if len(groups) < 2:
            return labels
        centres = np.array([points[labels == g].mean(axis=0) for g in groups])
        if similarity:
            # Merge two groups only when their own squares can't tell them apart: on
            # average about as close to the other group's centre as to their own.
            # (Averages of two different thin symbols can look alike even when every
            # single square clearly belongs to one of them.)
            centres /= np.maximum(np.linalg.norm(centres, axis=1, keepdims=True), 1e-9)
            scores = centres @ centres.T
            np.fill_diagonal(scores, -np.inf)
            best_pair, best_gap = None, MERGE_GAP
            for i, j in zip(*np.nonzero(scores >= threshold - 0.15), strict=True):
                if i >= j:
                    continue
                gaps = []
                for own, other in ((i, j), (j, i)):
                    members = points[labels == groups[own]]
                    gaps.append(
                        float((members @ centres[own]).mean() - (members @ centres[other]).mean())
                    )
                if max(gaps) < best_gap:
                    best_pair, best_gap = (i, j), max(gaps)
            if best_pair is None:
                return labels
            i, j = best_pair
        else:
            gaps = np.linalg.norm(centres[:, None] - centres[None], axis=2)
            np.fill_diagonal(gaps, np.inf)
            i, j = np.unravel_index(np.argmin(gaps), gaps.shape)
            if gaps[i, j] > threshold:
                return labels
        labels = np.where(labels == groups[j], groups[i], labels)


def _is_paper(fill: Array) -> NDArray[np.bool_]:
    return (fill[..., 0] >= PAPER_L) & (np.hypot(fill[..., 1], fill[..., 2]) <= PAPER_CHROMA)


def group_cells(lab: NDArray[np.float32]) -> Grouping:
    rows, cols = lab.shape[:2]
    fill, fraction, shape, soft_ink = _features(lab)
    n = len(fill)
    paper = _is_paper(fill)
    coloured = ~paper
    colour_chart = coloured.mean() > 0.15 and n > 0

    final = np.zeros(n, dtype=np.int64)  # 0 = empty
    split_unsure = np.zeros(n, dtype=bool)
    next_label = 1
    if colour_chart:
        colour_labels = _merge(
            fill, _leader(fill, COLOUR_JOIN, similarity=False), COLOUR_JOIN, similarity=False
        )
        for group in np.unique(colour_labels):
            members = np.nonzero(colour_labels == group)[0]
            group_fill = fill[members].mean(axis=0)
            inked = members[fraction[members] >= EMPTY_INK]
            if _is_paper(group_fill):
                # Paper-coloured squares without a symbol are empty fabric; with one,
                # a white-ish thread, grouped by symbol below.
                members = inked
                if len(members) == 0:
                    continue
            sub = np.zeros(len(members), dtype=np.int64)
            inked_mask = fraction[members] >= EMPTY_INK
            if inked_mask.sum() >= 10:
                shapes = _merge_symbols(
                    shape[members][inked_mask],
                    soft_ink[members][inked_mask],
                    _leader(shape[members][inked_mask], SYMBOL_JOIN, similarity=True),
                    lab.shape[-2],
                )
                shapes = np.unique(shapes, return_inverse=True)[1]
                counts = np.bincount(shapes)
                common = np.nonzero(counts >= max(5, 0.1 * len(members)))[0]
                if len(common) >= 2:
                    raw = soft_ink[members][inked_mask]
                    raw_centres = [raw[shapes == c].mean(axis=0) for c in common]
                    side = lab.shape[-2]
                    closest = max(
                        _shift_similarity(raw_centres[i], raw_centres[j], side)
                        for i in range(len(raw_centres))
                        for j in range(i + 1, len(raw_centres))
                    )
                    if closest >= SAME_SYMBOL_SHIFTED:
                        common = common[:1]  # one symbol, slightly shifted: one thread
                if len(common) >= 2:
                    # Two (or more) threads share this colour: split by symbol.
                    # Every symbol in the colour goes to the closest of the common ones.
                    group_shapes = shape[members][inked_mask]
                    centres = np.array([group_shapes[shapes == c].mean(axis=0) for c in common])
                    centres /= np.maximum(np.linalg.norm(centres, axis=1, keepdims=True), 1e-9)
                    scores = group_shapes @ centres.T
                    sub[inked_mask] = np.argmax(scores, axis=1)
                    ordered = np.sort(scores, axis=1)
                    close_call = ordered[:, -1] - ordered[:, -2] < SPLIT_MARGIN
                    split_unsure[members[inked_mask][close_call]] = True
            for s in np.unique(sub):
                final[members[sub == s]] = next_label
                next_label += 1
    else:
        inked = np.nonzero(fraction >= EMPTY_INK)[0]
        if len(inked):
            labels = _merge_symbols(
                shape[inked],
                soft_ink[inked],
                _leader(shape[inked], SYMBOL_JOIN, similarity=True),
                lab.shape[-2],
            )
            labels = np.unique(labels, return_inverse=True)[1]
            final[inked] = labels + 1
            next_label = int(np.max(labels)) + 2

    # A colour group of one or two squares in a big chart is a badly cut square, not a
    # thread: it joins the nearest colour and is marked unsure.
    tiny_unsure = np.zeros(n, dtype=bool)
    if colour_chart and n > 200:
        sizes = {int(g): int((final == g).sum()) for g in np.unique(final) if g != 0}
        big = [g for g, size in sizes.items() if size > 2]
        if big:
            big_fills = np.array([fill[final == g].mean(axis=0) for g in big])
            for g, size in sizes.items():
                if size > 2:
                    continue
                members = np.nonzero(final == g)[0]
                nearest = big[
                    int(np.argmin(np.linalg.norm(big_fills - fill[members].mean(axis=0), axis=1)))
                ]
                final[members] = nearest
                tiny_unsure[members] = True

    # Order groups by size, largest first; drop gaps.
    groups = [g for g in np.unique(final) if g != 0]
    groups.sort(key=lambda g: -int((final == g).sum()))
    remap = {g: i + 1 for i, g in enumerate(groups)}
    final = np.array([remap.get(int(v), 0) for v in final], dtype=np.int64)

    # Unsure squares and representatives.
    k = len(groups)
    unsure = np.zeros(n, dtype=bool)
    fills = np.zeros((k, 3))
    representatives: list[tuple[int, int]] = []
    if k:
        shape_centres = np.array([shape[final == g].mean(axis=0) for g in range(1, k + 1)])
        shape_centres /= np.maximum(np.linalg.norm(shape_centres, axis=1, keepdims=True), 1e-9)
        fill_centres = np.array([fill[final == g].mean(axis=0) for g in range(1, k + 1)])
        fills = fill_centres
        stitched = np.nonzero(final > 0)[0]
        if colour_chart:
            distance = np.linalg.norm(fill[stitched][:, None] - fill_centres[None], axis=2)
            score = -distance
            own = score[np.arange(len(stitched)), final[stitched] - 1]
            score[np.arange(len(stitched)), final[stitched] - 1] = -np.inf
            runner_up = score.max(axis=1) if k > 1 else np.full(len(stitched), -np.inf)
            unsure[stitched] = (-own > 2 * COLOUR_JOIN) | (own - runner_up < 3.0)
        else:
            sims = shape[stitched] @ shape_centres.T
            own = sims[np.arange(len(stitched)), final[stitched] - 1]
            sims[np.arange(len(stitched)), final[stitched] - 1] = -np.inf
            runner_up = sims.max(axis=1) if k > 1 else np.full(len(stitched), -1.0)
            unsure[stitched] = (own < 0.55) | (own - runner_up < 0.06)
        unsure |= split_unsure | tiny_unsure
        # Faint ink near the empty threshold is doubtful either way.
        unsure |= (
            (fraction > EMPTY_INK * 0.5)
            & (fraction < EMPTY_INK * 1.6)
            & ~(colour_chart & ~_is_paper(fill))
        )
        for g in range(1, k + 1):
            members = np.nonzero(final == g)[0]
            if colour_chart:
                closeness = -np.linalg.norm(fill[members] - fill_centres[g - 1], axis=1)
            else:
                closeness = shape[members] @ shape_centres[g - 1]
            best = int(members[int(np.argmax(closeness))])
            representatives.append(divmod(best, cols))
    return Grouping(
        labels=final.reshape(rows, cols),
        unsure=unsure.reshape(rows, cols),
        fills=fills,
        representatives=representatives,
        colour_chart=bool(colour_chart),
    )
