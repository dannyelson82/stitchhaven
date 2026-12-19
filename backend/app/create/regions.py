"""Patch (connected area) helpers for the clean-up and the quality report."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

Grid = NDArray[np.int32]


def components(grid: Grid) -> tuple[NDArray[np.int32], NDArray[np.int64]]:
    """4-connected same-colour patches: (label per cell, size per label).

    Fabric (0) cells get label -1. Two-pass union-find; fast enough for 500×500.
    """
    h, w = grid.shape
    flat = grid.ravel()
    parent = np.arange(h * w, dtype=np.int64)

    def find(i: int) -> int:
        root = i
        while parent[root] != root:
            root = int(parent[root])
        while parent[i] != root:
            parent[i], i = root, int(parent[i])
        return root

    right = (grid[:, :-1] == grid[:, 1:]) & (grid[:, :-1] != 0)
    down = (grid[:-1, :] == grid[1:, :]) & (grid[:-1, :] != 0)
    for y, x in zip(*np.nonzero(right), strict=True):
        a, b = find(int(y) * w + int(x)), find(int(y) * w + int(x) + 1)
        if a != b:
            parent[max(a, b)] = min(a, b)
    for y, x in zip(*np.nonzero(down), strict=True):
        a, b = find(int(y) * w + int(x)), find((int(y) + 1) * w + int(x))
        if a != b:
            parent[max(a, b)] = min(a, b)
    roots = np.array([find(i) for i in range(h * w)], dtype=np.int64)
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
