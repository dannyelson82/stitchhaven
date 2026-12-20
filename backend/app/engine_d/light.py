"""Even out the lighting of a photo (§5.3 step 1).

The paper around the grid should be white. The paper's brightness is sampled in a band
around the grid (the lightest pixels of each small block, so ink and text are
ignored), a smooth surface (quadratic in x and y, one per colour channel) is fitted to
it, and the picture is divided by that surface. This also removes a colour cast.
Large coloured areas inside the chart don't affect it, unlike a plain blur.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from app.engine_d.grid import Grid


def _design(x: NDArray[np.float64], y: NDArray[np.float64]) -> NDArray[np.float64]:
    return np.stack([np.ones_like(x), x, y, x * x, x * y, y * y], axis=1)


def flatten_light(rgb: NDArray[np.uint8], grid: Grid) -> NDArray[np.uint8]:
    height, width = rgb.shape[:2]
    pitch = (grid.xs[-1] - grid.xs[0]) / max(grid.cols, 1)
    block = max(6, int(round(pitch)))
    x0, x1, y0, y1 = grid.xs[0], grid.xs[-1], grid.ys[0], grid.ys[-1]
    band = 4 * block
    samples_xy: list[tuple[float, float]] = []
    samples_rgb: list[NDArray[np.float64]] = []
    for top in range(0, height - block, block):
        for left in range(0, width - block, block):
            cx, cy = left + block / 2, top + block / 2
            inside = x0 - block <= cx <= x1 + block and y0 - block <= cy <= y1 + block
            near = x0 - band <= cx <= x1 + band and y0 - band <= cy <= y1 + band
            if inside or not near:
                continue
            patch = rgb[top : top + block, left : left + block].reshape(-1, 3).astype(np.float64)
            brightness = patch.sum(axis=1)
            light = patch[brightness >= np.percentile(brightness, 90)]
            samples_xy.append((cx / width, cy / height))
            samples_rgb.append(light.mean(axis=0))
    if len(samples_xy) < 12:
        return rgb
    xy = np.array(samples_xy)
    values = np.array(samples_rgb)
    # Paper is the bright majority; drop blocks that are clearly darker (text, table).
    brightness = values.sum(axis=1)
    keep = brightness >= np.percentile(brightness, 25)
    design = _design(xy[keep, 0], xy[keep, 1])
    yy, xx = np.mgrid[0:height, 0:width]
    full = _design(xx.ravel() / width, yy.ravel() / height)
    out = np.empty((height, width, 3), dtype=np.float64)
    for channel in range(3):
        coeffs, *_ = np.linalg.lstsq(design, values[keep, channel], rcond=None)
        surface = np.clip((full @ coeffs).reshape(height, width), 30, None)
        out[..., channel] = rgb[..., channel] * (255.0 / surface)
    return np.clip(out, 0, 255).astype(np.uint8)
