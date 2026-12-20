"""Decide which squares are finished, from the pixels sampled in each square.

Pure functions on CIELAB samples shaped (rows, cols, n, 3), as made by
:func:`app.progress_import.geometry.sample_cells` then converted to Lab.

- **Screenshot** (any app that fills finished stitches with colour): a finished square is
  mostly covered by something that isn't the page background; an unfinished one shows
  the background with a small symbol on it.
- **Paper** (highlighter on a printed black-and-white chart): the paper in a finished
  square is tinted; ink is ignored by looking only at the lightest half of each square.

Thresholds are measured on the picture at hand (Otsu's method), within fixed limits, and
squares close to the threshold are reported as unsure.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from app.create.lab import delta_e_2000

Array = NDArray[np.float64]
Mask = NDArray[np.bool_]

BACKGROUND_DISTANCE = 12.0
"""Lab distance from the page background that counts as "covered" in a screenshot."""
MIXED_STD = 8.0
"""Lightness spread inside a square that means "symbol on background"."""
SHIFT_RANGE = 2
SAME_COLOUR = 12.0


@dataclass
class Detection:
    done: Mask
    unsure: Mask
    threshold: float
    feature: Array
    fill: Array | None = None
    """Screenshot only: the colour each finished square was filled with (Lab)."""


def otsu(values: Array, bins: int = 64) -> float:
    """The cut that best splits ``values`` into two groups."""
    values = values[np.isfinite(values)]
    if values.size < 2 or float(np.ptp(values)) < 1e-9:
        return float(values.mean()) if values.size else 0.0
    hist, edges = np.histogram(values, bins=bins)
    centres = (edges[:-1] + edges[1:]) / 2
    weight1 = np.cumsum(hist)
    weight2 = weight1[-1] - weight1
    sum1 = np.cumsum(hist * centres)
    mean1 = sum1 / np.maximum(weight1, 1)
    mean2 = (sum1[-1] - sum1) / np.maximum(weight2, 1)
    between = weight1 * weight2 * (mean1 - mean2) ** 2
    return float(edges[int(np.argmax(between[:-1])) + 1])


def _background(samples: Array, active: Mask) -> Array:
    """The page colour: the commoner colour inside squares that show a symbol."""
    lightness = samples[..., 0]
    mixed = active & (lightness.std(axis=-1) > MIXED_STD)
    if not mixed.any():
        # No symbols visible: either nothing or everything is done. Use the lightest
        # colour if the picture is mostly light, else the darkest (dark mode).
        flat = samples[active].reshape(-1, 3)
        light = flat[:, 0] >= np.median(flat[:, 0])
        return np.asarray(np.median(flat[light], axis=0))
    pixels = samples[mixed].reshape(-1, 3)
    cut = otsu(pixels[:, 0])
    upper = pixels[pixels[:, 0] >= cut]
    lower = pixels[pixels[:, 0] < cut]
    bigger = upper if len(upper) >= len(lower) else lower
    return np.asarray(np.median(bigger, axis=0))


def detect_screenshot(samples: Array, active: Mask) -> Detection:
    """``active``: squares that have a stitch in the chart (others are ignored)."""
    background = _background(samples, active)
    distance = np.linalg.norm(samples - background, axis=-1)
    covered = distance > BACKGROUND_DISTANCE
    coverage = covered.mean(axis=-1)
    threshold = float(np.clip(otsu(coverage[active]), 0.55, 0.85))
    done = active & (coverage >= threshold)
    unsure = active & (np.abs(coverage - threshold) < 0.12)
    weights = covered[..., None].astype(float)
    fill = (samples * weights).sum(axis=-2) / np.maximum(weights.sum(axis=-2), 1)
    return Detection(done=done, unsure=unsure, threshold=threshold, feature=coverage, fill=fill)


def detect_paper(samples: Array, active: Mask) -> Detection:
    order = np.argsort(samples[..., 0], axis=-1)
    half = samples.shape[-2] // 2
    lightest = np.take_along_axis(samples, order[..., half:, None], axis=-2)
    ab = lightest[..., 1:].mean(axis=-2)
    chroma = np.linalg.norm(ab, axis=-1)
    reference_pool = active & (chroma <= np.percentile(chroma[active], 20))
    paper = np.median(ab[reference_pool], axis=0)
    tint = np.linalg.norm(ab - paper, axis=-1)
    measured = otsu(tint[active])
    threshold = float(max(measured, 10.0)) if float(np.max(tint[active])) >= 15 else 15.0
    done = active & (tint >= threshold)
    unsure = active & (np.abs(tint - threshold) < 4.0)
    return Detection(done=done, unsure=unsure, threshold=threshold, feature=tint)


def suggest_shift(
    detection: Detection, chart_lab: Array, first_row: int, first_col: int
) -> tuple[int, int]:
    """(rows, cols) to move the found squares by so their fill colours best match the
    chart (a page-join off by one is the usual cause). (0, 0) unless clearly better.

    ``chart_lab``: the chart's colour per square (NaN where there's no stitch)."""
    if detection.fill is None or not detection.done.any():
        return (0, 0)
    local_rows, local_cols = np.nonzero(detection.done)
    fills = detection.fill[local_rows, local_cols]
    height, width = chart_lab.shape[:2]
    scores: dict[tuple[int, int], float] = {}
    for dy in range(-SHIFT_RANGE, SHIFT_RANGE + 1):
        for dx in range(-SHIFT_RANGE, SHIFT_RANGE + 1):
            rows = local_rows + first_row + dy
            cols = local_cols + first_col + dx
            inside = (rows >= 0) & (rows < height) & (cols >= 0) & (cols < width)
            if not inside.any():
                scores[(dy, dx)] = 0.0
                continue
            target = chart_lab[rows[inside], cols[inside]]
            stitched = ~np.isnan(target[:, 0])
            if not stitched.any():
                scores[(dy, dx)] = 0.0
                continue
            difference = delta_e_2000(fills[inside][stitched], target[stitched])
            scores[(dy, dx)] = float((difference < SAME_COLOUR).sum()) / len(fills)
    best = max(scores, key=lambda key: (scores[key], -abs(key[0]) - abs(key[1])))
    if scores[best] >= 0.5 and scores[best] - scores[(0, 0)] >= 0.1:
        return best
    return (0, 0)
