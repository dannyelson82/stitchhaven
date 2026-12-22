"""Patch (connected area) helpers for the clean-up and the quality report."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

Grid = NDArray[np.int32]


def components(grid: Grid) -> tuple[NDArray[np.int32], NDArray[np.int64]]:
    """4-connected same-colour patches: (label per cell, size per label).

    Fabric (0) cells get label -1. Labels are numbered by each patch's first stitch in
    reading order. StitchHaven: whole-array min-label hooking with pointer jumping (the
    same labels as the old Python union-find, many times faster on 1000 × 1000).
    """
    h, w = grid.shape
    n = h * w
    flat = grid.ravel()
    index = np.arange(n, dtype=np.int64).reshape(h, w)
    right = (grid[:, :-1] == grid[:, 1:]) & (grid[:, :-1] != 0)
    down = (grid[:-1, :] == grid[1:, :]) & (grid[:-1, :] != 0)
    a = np.concatenate([index[:, :-1][right], index[:-1, :][down]])
    b = np.concatenate([index[:, 1:][right], index[1:, :][down]])
    root = np.arange(n, dtype=np.int64)
    while a.size:
        ra, rb = root[a], root[b]
        differ = ra != rb
        if not differ.any():
            break
        a, b, ra, rb = a[differ], b[differ], ra[differ], rb[differ]
        low = np.minimum(ra, rb)
        np.minimum.at(root, np.maximum(ra, rb), low)  # hook the higher root under the lower
        while True:  # pointer jumping until every stitch points at a root
            jumped = root[root]
            if np.array_equal(jumped, root):
                break
            root = jumped
    roots = root.copy()
    roots[flat == 0] = -1
    unique, labels = np.unique(roots, return_inverse=True)
    sizes = np.bincount(labels).astype(np.int64)
    labels = labels.astype(np.int32)
    if unique.size and unique[0] == -1:
        labels -= 1  # fabric becomes -1, patches start at 0
        sizes = sizes[1:]
    return np.asarray(labels.reshape(h, w), dtype=np.int32), np.asarray(sizes, dtype=np.int64)


def neighbour_counts(grid: Grid, diagonal: bool = True) -> NDArray[np.int32]:
    """For each cell, how many of its neighbours (8 or 4) have the same colour."""
    h, w = grid.shape
    padded = np.pad(grid, 1, constant_values=-1)
    offsets = [(-1, 0), (1, 0), (0, -1), (0, 1)]
    if diagonal:
        offsets += [(-1, -1), (-1, 1), (1, -1), (1, 1)]
    same = np.zeros((h, w), dtype=np.int32)
    for dy, dx in offsets:
        same += padded[1 + dy : 1 + dy + h, 1 + dx : 1 + dx + w] == grid
    return same


def lone_mask(grid: Grid) -> NDArray[np.bool_]:
    """Stitches with no neighbour (of the 8) in the same colour: "confetti"."""
    return np.asarray((grid != 0) & (neighbour_counts(grid) == 0))
