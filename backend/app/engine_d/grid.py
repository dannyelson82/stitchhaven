"""Find the chart grid (§5.3 step 3).

Line-shaped dark pixels are kept (a morphological opening with a long thin kernel
removes symbols and text), then projected on each axis. Every grid line is a peak; the
spacing between them is the square size. The grid is the longest run of evenly spaced
lines (allowing a missed line, which is put back), so a key table or page border next
to the chart isn't mistaken for it. Each line keeps its own measured position.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

MIN_PITCH = 6
SPACING_TOLERANCE = 0.22


@dataclass
class Grid:
    xs: list[float]
    """Vertical line positions where they cross the picture's middle row, left to right
    (cols + 1 of them)."""
    ys: list[float]
    regularity: float
    """1.0 when every square is the same size; lower when spacing wobbles."""
    x_slopes: list[float] | None = None
    """Per vertical line: how far it leans (dx per pixel of y, from the middle row)."""
    y_slopes: list[float] | None = None
    centre: tuple[float, float] = (0.0, 0.0)
    """(x, y) the positions are measured from: the picture's middle."""

    def corner(self, row_line: int, col_line: int) -> tuple[float, float]:
        """Where horizontal line ``row_line`` meets vertical line ``col_line``."""
        cx, cy = self.centre
        a, p = self.xs[col_line], (self.x_slopes or [0.0] * len(self.xs))[col_line]
        b, q = self.ys[row_line], (self.y_slopes or [0.0] * len(self.ys))[row_line]
        # x = a + p (y - cy);  y = b + q (x - cx)
        y = (b + q * (a - p * cy - cx)) / (1 - q * p)
        x = a + p * (y - cy)
        return x, y

    @property
    def cols(self) -> int:
        return len(self.xs) - 1

    @property
    def rows(self) -> int:
        return len(self.ys) - 1


def dark_mask(gray: NDArray[np.uint8]) -> NDArray[np.uint8]:
    block = max(15, (min(gray.shape) // 40) | 1)
    mask = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, block, 8
    )
    return np.asarray(mask, dtype=np.uint8)


def edge_mask(rgb: NDArray[np.uint8]) -> NDArray[np.uint8]:
    """Boundaries between differently coloured squares count as lines too (colour
    charts whose grid lines are faint)."""
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    gx = np.abs(np.diff(lab, axis=1, prepend=lab[:, :1])).sum(axis=2)
    gy = np.abs(np.diff(lab, axis=0, prepend=lab[:1])).sum(axis=2)
    strong = (np.maximum(gx, gy) > 40).astype(np.uint8) * 255
    return np.asarray(strong, dtype=np.uint8)


def _line_masks(
    mask: NDArray[np.uint8], length: int
) -> tuple[NDArray[np.uint8], NDArray[np.uint8]]:
    horizontal = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (length, 1))
    )
    vertical = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, length))
    )
    return np.asarray(horizontal, dtype=np.uint8), np.asarray(vertical, dtype=np.uint8)


def _peaks(profile: NDArray[np.float64]) -> list[float]:
    """Centres of the runs where the profile is well above its background."""
    if float(np.max(profile)) <= 0:
        return []
    threshold = max(float(np.max(profile)) * 0.1, np.percentile(profile, 60) * 2)
    above = profile > threshold
    peaks: list[float] = []
    start = None
    for i, flag in enumerate(np.append(above, False)):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            idx = np.arange(start, i)
            weights = profile[start:i]
            peaks.append(float((idx * weights).sum() / weights.sum()))
            start = None
    return peaks


def _pitch(peaks: list[float]) -> float | None:
    """The most common spacing between neighbouring lines."""
    if len(peaks) < 4:
        return None
    gaps = np.diff(peaks)
    gaps = gaps[gaps >= MIN_PITCH]
    if gaps.size < 3:
        return None
    best, best_votes = None, 0
    for candidate in gaps:
        votes = int((np.abs(gaps - candidate) <= SPACING_TOLERANCE * candidate).sum())
        if votes > best_votes or (votes == best_votes and best is not None and candidate < best):
            best, best_votes = float(candidate), votes
    if best is None:
        return None
    close = gaps[np.abs(gaps - best) <= SPACING_TOLERANCE * best]
    return float(np.median(close))


def _longest_run(peaks: list[float], pitch: float) -> list[float]:
    """The longest chain of lines spaced by ``pitch`` (up to two missed lines in a row
    are put back)."""
    best: list[float] = []
    n = len(peaks)
    for i in range(n):
        chain = [peaks[i]]
        j = i + 1
        while j < n:
            gap = peaks[j] - chain[-1]
            if gap < (1 - SPACING_TOLERANCE) * pitch:
                j += 1  # a double-detected line: skip it
                continue
            steps = int(round(gap / pitch))
            if 1 <= steps <= 3 and abs(gap - steps * pitch) <= SPACING_TOLERANCE * pitch:
                # Up to two missed lines in a row are put back, evenly spaced.
                start = chain[-1]
                chain.extend(start + gap * k / steps for k in range(1, steps))
                chain.append(peaks[j])
            else:
                break
            j += 1
        if len(chain) > len(best):
            best = chain
    return best


def _best_shear(
    points_along: NDArray[np.float64], points_across: NDArray[np.float64], size: int
) -> float:
    """The lean (across-shift per pixel along) that makes the lines sharpest."""
    best, best_score = 0.0, -1.0
    for slope in np.linspace(-0.05, 0.05, 101):
        moved = points_across - slope * points_along
        hist = np.bincount(np.clip(moved.astype(np.int64), 0, size - 1), minlength=size).astype(
            np.float64
        )
        score = float((hist**2).sum())
        if score > best_score:
            best, best_score = float(slope), score
    return best


def _profile(
    mask: NDArray[np.uint8], axis: int, slope: float, centre: float
) -> NDArray[np.float64]:
    """Projection of line pixels across ``axis`` after undoing a lean ``slope``.
    axis=1: horizontal lines, positions are y; axis=0: vertical lines, positions are x."""
    ys, xs = np.nonzero(mask)
    if axis == 1:
        along, across, size = xs, ys, mask.shape[0]
    else:
        along, across, size = ys, xs, mask.shape[1]
    moved = across - slope * (along - centre)
    hist = np.bincount(np.clip(np.rint(moved).astype(np.int64), 0, size - 1), minlength=size)
    return hist.astype(np.float64)


def _refine(
    mask: NDArray[np.uint8],
    axis: int,
    lines: list[float],
    slope: float,
    centre_along: float,
    pitch: float,
) -> tuple[list[float], list[float]]:
    """Measure each line in 6 strips along it and fit position + lean per line, so a
    page that isn't perfectly flat doesn't make far lines drift."""
    ys, xs = np.nonzero(mask)
    along, across = (xs, ys) if axis == 1 else (ys, xs)
    along = along.astype(np.float64)
    across = across.astype(np.float64)
    lo, hi = float(np.min(along)), float(np.max(along))
    edges = np.linspace(lo, hi, 7)
    window = pitch * 0.3
    # Per strip: line pixels sorted across, with running sums, so each line's local
    # mean position is two binary searches away.
    strips = []
    for k in range(6):
        in_strip = (along >= edges[k]) & (along < edges[k + 1])
        values = np.sort(across[in_strip])
        sums = np.concatenate([[0.0], np.cumsum(values)])
        strips.append(((edges[k] + edges[k + 1]) / 2 - centre_along, values, sums))
    positions, slopes = [], []
    for line in lines:
        samples_t, samples_p = [], []
        for t, values, sums in strips:
            guess = line + slope * t
            first = int(np.searchsorted(values, guess - window, side="left"))
            last = int(np.searchsorted(values, guess + window, side="right"))
            if last - first < 3:
                continue
            samples_t.append(t)
            samples_p.append(float((sums[last] - sums[first]) / (last - first)))
        if len(samples_t) >= 3:
            fit_slope, fit_pos = np.polyfit(samples_t, samples_p, 1)
            positions.append(float(fit_pos))
            slopes.append(float(fit_slope))
        else:
            positions.append(line)
            slopes.append(slope)
    return positions, slopes


def _coverage(mask: NDArray[np.uint8], grid: Grid, vertical: bool, index: int) -> float:
    """Share of a line's length (between the grid's other two outer lines) that is
    drawn in the picture."""
    height, width = mask.shape
    cx, cy = grid.centre
    if vertical:
        top, bottom = grid.corner(0, index)[1], grid.corner(grid.rows, index)[1]
        ts = np.linspace(top, bottom, 200)
        xs = grid.xs[index] + (grid.x_slopes or [0.0] * len(grid.xs))[index] * (ts - cy)
        points = np.stack([xs, ts], axis=1)
    else:
        left, right = grid.corner(index, 0)[0], grid.corner(index, grid.cols)[0]
        ts = np.linspace(left, right, 200)
        ys = grid.ys[index] + (grid.y_slopes or [0.0] * len(grid.ys))[index] * (ts - cx)
        points = np.stack([ts, ys], axis=1)
    px = np.clip(np.rint(points[:, 0]).astype(int), 0, width - 1)
    py = np.clip(np.rint(points[:, 1]).astype(int), 0, height - 1)
    return float((mask[py, px] > 0).mean())


def _trim(grid: Grid, mask: NDArray[np.uint8], min_coverage: float = 0.5) -> Grid:
    """Keep the longest unbroken run of lines that are really drawn across the grid.
    Removes lines that were filled in towards a page edge, a title rule or a key
    table that happened to line up with the squares."""
    thick = np.asarray(cv2.dilate(mask, np.ones((3, 3), np.uint8)), dtype=np.uint8)
    for _ in range(3):  # each axis' extent depends on the other's
        before = (len(grid.xs), len(grid.ys))
        for vertical in (True, False):
            count = len(grid.xs) if vertical else len(grid.ys)
            drawn = [_coverage(thick, grid, vertical, i) >= min_coverage for i in range(count)]
            best_start, best_len, run_start = 0, 0, None
            for i, ok in enumerate([*drawn, False]):
                if ok and run_start is None:
                    run_start = i
                elif not ok and run_start is not None:
                    if i - run_start > best_len:
                        best_start, best_len = run_start, i - run_start
                    run_start = None
            if best_len < 2:
                return Grid(xs=grid.xs[:1], ys=grid.ys[:1], regularity=0.0)
            keep = slice(best_start, best_start + best_len)
            if vertical:
                grid.xs = grid.xs[keep]
                grid.x_slopes = (grid.x_slopes or [0.0] * count)[keep]
            else:
                grid.ys = grid.ys[keep]
                grid.y_slopes = (grid.y_slopes or [0.0] * count)[keep]
        if (len(grid.xs), len(grid.ys)) == before:
            break
    return grid


def find_grid(rgb: NDArray[np.uint8], min_squares: int = 5) -> Grid | None:
    gray = np.asarray(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), dtype=np.uint8)
    mask = np.asarray(cv2.bitwise_or(dark_mask(gray), edge_mask(rgb)), dtype=np.uint8)
    height, width = gray.shape
    cx, cy = width / 2, height / 2
    best: Grid | None = None
    # A grid line is long; try a few lengths since the square size isn't known yet.
    for fraction in (40, 20, 10):
        length = max(15, min(height, width) // fraction)
        horizontal, vertical = _line_masks(mask, length)
        hy, hx = np.nonzero(horizontal)
        vy, vx = np.nonzero(vertical)
        if len(hy) < 50 or len(vx) < 50:
            continue
        slope_h = _best_shear(hx - cx, hy.astype(np.float64), height)
        slope_v = _best_shear(vy - cy, vx.astype(np.float64), width)
        ys_all = _peaks(_profile(horizontal, 1, slope_h, cx))
        xs_all = _peaks(_profile(vertical, 0, slope_v, cy))
        pitch_x, pitch_y = _pitch(xs_all), _pitch(ys_all)
        if pitch_x is None or pitch_y is None:
            continue
        if abs(pitch_x - pitch_y) > 0.25 * max(pitch_x, pitch_y):
            big, small = max(pitch_x, pitch_y), min(pitch_x, pitch_y)
            if big / small >= 1.8 and abs(big / small - round(big / small)) < 0.15:
                # StitchHaven: one axis found a fraction of the square (symbol strokes
                # on colour squares make lines in between): the grid is the bigger one.
                pitch_x = pitch_y = big
            else:
                # Squares are square: keep the size that makes the bigger grid both ways
                # (one axis can be fooled by a key table or text lines).
                pitch_x = pitch_y = max(
                    (pitch_x, pitch_y),
                    key=lambda p: len(_longest_run(xs_all, p)) * len(_longest_run(ys_all, p)),
                )
        xs = _longest_run(xs_all, pitch_x)
        ys = _longest_run(ys_all, pitch_y)
        if len(xs) - 1 < min_squares or len(ys) - 1 < min_squares:
            continue
        xs, x_slopes = _refine(vertical, 0, xs, slope_v, cy, pitch_x)
        ys, y_slopes = _refine(horizontal, 1, ys, slope_h, cx, pitch_y)
        spacing = np.concatenate([np.diff(xs), np.diff(ys)])
        regularity = float(max(0.0, 1 - np.std(spacing) / np.mean(spacing) * 4))
        grid = Grid(
            xs=xs,
            ys=ys,
            regularity=regularity,
            x_slopes=x_slopes,
            y_slopes=y_slopes,
            centre=(cx, cy),
        )
        grid = _trim(grid, mask)
        if grid.rows < min_squares or grid.cols < min_squares:
            continue
        if best is None or grid.rows * grid.cols > best.rows * best.cols:
            best = grid
    return best
