"""Map four corners on a picture onto a grid of squares and sample each square.

Corners are given as fractions of the picture's width and height (0-1), in the order
top-left, top-right, bottom-right, bottom-left, so a tilted or slightly skewed photo of
a paper chart works as well as a straight screenshot.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from numpy.typing import NDArray

Corners = tuple[tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float]]

INSET = 0.22
"""Fraction of a square left out on each side, so grid lines aren't sampled."""


class GeometryError(ValueError):
    pass


def homography(corners_px: NDArray[np.float64]) -> NDArray[np.float64]:
    """3×3 matrix mapping the unit square (u, v) onto the four corners (x, y)."""
    unit = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
    a: list[list[float]] = []
    b: list[float] = []
    for (u, v), (x, y) in zip(unit, corners_px.tolist(), strict=True):
        a.append([u, v, 1, 0, 0, 0, -u * x, -v * x])
        b.append(x)
        a.append([0, 0, 0, u, v, 1, -u * y, -v * y])
        b.append(y)
    try:
        h = np.linalg.solve(np.array(a), np.array(b))
    except np.linalg.LinAlgError as exc:
        raise GeometryError("The four corners don't make a usable shape.") from exc
    return np.append(h, 1.0).reshape(3, 3)


def check_corners(corners: Corners) -> None:
    pts = np.array(corners, dtype=float)
    if pts.shape != (4, 2) or not np.all((pts >= -0.01) & (pts <= 1.01)):
        raise GeometryError("Corners must be inside the picture.")
    # Convex and in order: every turn has the same sign.
    turns = []
    for i in range(4):
        p, q, r = pts[i], pts[(i + 1) % 4], pts[(i + 2) % 4]
        a, b = q - p, r - q
        turns.append(float(a[0] * b[1] - a[1] * b[0]))
    if not (all(t > 0 for t in turns) or all(t < 0 for t in turns)):
        raise GeometryError("The corners cross over: put them in order around the chart.")


def sample_cells(
    image: NDArray[Any], corners: Corners, rows: int, cols: int, per_side: int = 5
) -> NDArray[np.float64]:
    """Pixels from the middle of every square: shape (rows, cols, per_side², channels)."""
    check_corners(corners)
    height, width = image.shape[:2]
    pts = np.array(corners, dtype=float) * np.array([width - 1, height - 1])
    h = homography(pts)
    steps = INSET + (1 - 2 * INSET) * (np.arange(per_side) + 0.5) / per_side
    du, dv = np.meshgrid(steps, steps)
    u = (np.arange(cols)[None, :, None] + du.ravel()[None, None, :]) / cols
    v = (np.arange(rows)[:, None, None] + dv.ravel()[None, None, :]) / rows
    u, v = np.broadcast_arrays(u, v)
    w = h[2, 0] * u + h[2, 1] * v + h[2, 2]
    x = (h[0, 0] * u + h[0, 1] * v + h[0, 2]) / w
    y = (h[1, 0] * u + h[1, 1] * v + h[1, 2]) / w
    xi = np.clip(np.rint(x), 0, width - 1).astype(int)
    yi = np.clip(np.rint(y), 0, height - 1).astype(int)
    return np.asarray(image[yi, xi], dtype=np.float64)
