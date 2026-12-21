"""One small crop per square (§5.3 step 4)."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from app.engine_d.grid import Grid

SIDE = 24


def crop_side(squares: int) -> int:
    """Smaller crops for big charts, to keep memory in check (300 × 300 squares at 12 px
    is about 0.5 GB of working data at most)."""
    if squares <= 20_000:
        return SIDE
    return 16 if squares <= 60_000 else 12


INSET = 0.14


@dataclass
class Cells:
    lab: NDArray[np.float32]
    """(rows, cols, SIDE, SIDE, 3) CIELAB (L 0-100, a/b about -128..127)."""
    boxes: NDArray[np.float64]
    """(rows, cols, 4) x0, y0, x1, y1 in picture pixels (before the inset)."""


def grid_corners(grid: Grid) -> NDArray[np.float64]:
    """(rows+1, cols+1, 2): where the grid lines cross, x then y."""
    return np.array(
        [[grid.corner(r, c) for c in range(grid.cols + 1)] for r in range(grid.rows + 1)],
        dtype=np.float64,
    )


def cut_cells(rgb: NDArray[np.uint8], grid: Grid, side: int = SIDE) -> Cells:
    """Each square is sampled between its four real corners (bilinear), so leaning or
    slightly uneven lines are followed."""
    return cut_cells_at(rgb, grid_corners(grid), side)


def cut_cells_at(rgb: NDArray[np.uint8], corners: NDArray[np.float64], side: int = SIDE) -> Cells:
    """:func:`cut_cells` from saved grid corners (see :func:`grid_corners`)."""
    lab_image = cv2.cvtColor(rgb.astype(np.float32) / 255.0, cv2.COLOR_RGB2LAB)
    rows, cols = corners.shape[0] - 1, corners.shape[1] - 1
    steps = INSET + (1 - 2 * INSET) * (np.arange(side) + 0.5) / side
    v, u = np.meshgrid(steps, steps, indexing="ij")  # (side, side)
    tl = corners[:-1, :-1][:, :, None, None, :]
    tr = corners[:-1, 1:][:, :, None, None, :]
    bl = corners[1:, :-1][:, :, None, None, :]
    br = corners[1:, 1:][:, :, None, None, :]
    uu, vv = u[None, None, :, :, None], v[None, None, :, :, None]
    points = (1 - uu) * (1 - vv) * tl + uu * (1 - vv) * tr + (1 - uu) * vv * bl + uu * vv * br
    map_x = (
        points[..., 0].transpose(0, 2, 1, 3).reshape(rows * side, cols * side).astype(np.float32)
    )
    map_y = (
        points[..., 1].transpose(0, 2, 1, 3).reshape(rows * side, cols * side).astype(np.float32)
    )
    sampled = cv2.remap(lab_image, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    lab = sampled.reshape(rows, side, cols, side, 3).transpose(0, 2, 1, 3, 4)
    boxes = np.concatenate([corners[:-1, :-1], corners[1:, 1:]], axis=-1)
    return Cells(lab=np.ascontiguousarray(lab), boxes=boxes)
