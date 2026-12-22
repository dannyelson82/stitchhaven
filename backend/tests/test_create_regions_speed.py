"""StitchHaven: the whole-array patch finder gives the same patches, numbered the same
way (by each patch's first stitch in reading order), as a plain flood fill."""

from __future__ import annotations

from collections import deque

import numpy as np

from app.create.regions import components


def _flood(grid: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    h, w = grid.shape
    labels = np.full((h, w), -1, dtype=np.int32)
    sizes: list[int] = []
    for y in range(h):
        for x in range(w):
            if grid[y, x] == 0 or labels[y, x] >= 0:
                continue
            label, colour, size = len(sizes), grid[y, x], 0
            labels[y, x] = label
            queue = deque([(y, x)])
            while queue:
                cy, cx = queue.popleft()
                size += 1
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    inside = 0 <= ny < h and 0 <= nx < w
                    if inside and labels[ny, nx] < 0 and grid[ny, nx] == colour:
                        labels[ny, nx] = label
                        queue.append((ny, nx))
            sizes.append(size)
    return labels, np.array(sizes, dtype=np.int64)


def test_patches_match_a_flood_fill() -> None:
    rng = np.random.default_rng(7)
    for trial in range(200):
        h, w = (int(v) for v in rng.integers(1, 30, 2))
        grid = rng.integers(0, int(rng.integers(1, 5)), (h, w)).astype(np.int32)
        if trial % 3 == 0:  # bigger blobs
            grid = np.kron(grid, np.ones((3, 3), np.int32))[:h, :w].copy()
        labels, sizes = components(grid)
        want_labels, want_sizes = _flood(grid)
        assert np.array_equal(labels, want_labels), trial
        assert np.array_equal(sizes, want_sizes), trial


def test_a_snake_shaped_patch_is_one_patch() -> None:
    grid = np.zeros((40, 40), np.int32)
    grid[::2, :] = 1
    grid[1::4, -1] = 1
    grid[3::4, 0] = 1
    labels, sizes = components(grid)
    assert len(sizes) == 1 and sizes[0] == int((grid == 1).sum())
