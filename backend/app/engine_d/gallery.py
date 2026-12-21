"""StitchHaven engine D: the symbol gallery of a photo import (phase 0.9, ADR 0023).

Specification §5.3 step 8: one row per symbol group with sample squares from the
picture, so the user can see a group that holds two symbols (split it) or two groups
that are the same symbol (merge them).

The straightened picture and its grid corners are saved with the import job when the
chart is read (:func:`save`), so the gallery and a split don't read the photo again.
Everything here works on the job's current squares (``detected_cells``: 0 = empty,
1..n = palette row), so it stays right after merges, splits and removed rows.
"""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from app.engine_d.cells import SIDE, cut_cells_at
from app.engine_d.classify import COLOUR_JOIN, EMPTY_INK, _features, _is_paper
from app.engine_d.detect import EngineDResult

PICTURE = "engine-d.jpg"
CORNERS = "engine-d-corners.npy"
SAMPLES = 8
SAMPLE_PX = 40
ROUNDS = 12


def save(job_dir: Path, picture: NDArray[np.uint8], corners: NDArray[np.float64]) -> None:
    Image.fromarray(picture).save(job_dir / PICTURE, quality=92)
    np.save(job_dir / CORNERS, corners)


def save_result(job_dir: Path, result: EngineDResult) -> None:
    if result.picture is not None and result.corners is not None:
        save(job_dir, result.picture, result.corners)


def load(job_dir: Path) -> tuple[NDArray[np.uint8], NDArray[np.float64]] | None:
    """``None`` for a job read before the gallery existed, or not by engine D."""
    picture, corners = job_dir / PICTURE, job_dir / CORNERS
    if not picture.exists() or not corners.exists():
        return None
    with Image.open(picture) as image:
        rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    return rgb, np.load(corners, allow_pickle=False)


def box(corners: NDArray[np.float64], index: int) -> NDArray[np.float64]:
    """x0, y0, x1, y1 of square ``index`` (reading order) in the picture."""
    cols = corners.shape[1] - 1
    row, col = divmod(index, cols)
    x0, y0 = corners[row, col]
    x1, y1 = corners[row + 1, col + 1]
    return np.array([x0, y0, x1, y1], dtype=np.float64)


def samples(
    rgb: NDArray[np.uint8], corners: NDArray[np.float64], members: NDArray[np.int64]
) -> str:
    """A strip of up to :data:`SAMPLES` squares spread over the group, as a PNG data
    URI (an empty string for an empty group)."""
    if members.size == 0:
        return ""
    picks = members[np.linspace(0, members.size - 1, min(SAMPLES, members.size)).astype(int)]
    strip = Image.new("RGB", (SAMPLE_PX * len(picks) + 2 * (len(picks) - 1), SAMPLE_PX), "white")
    for n, index in enumerate(picks):
        x0, y0, x1, y1 = box(corners, int(index))
        left, top = max(0, int(x0)), max(0, int(y0))
        right, bottom = min(rgb.shape[1], int(np.ceil(x1))), min(rgb.shape[0], int(np.ceil(y1)))
        crop = Image.fromarray(rgb[top : max(bottom, top + 1), left : max(right, left + 1)])
        crop = crop.resize((SAMPLE_PX, SAMPLE_PX), Image.Resampling.LANCZOS)
        strip.paste(crop, (n * (SAMPLE_PX + 2), 0))
    buffer = io.BytesIO()
    strip.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def merge(cells: list[int], source: int, into: int) -> list[int]:
    """Group ``source``'s squares join group ``into``; groups after ``source`` move up
    one, as its palette row is removed."""
    out: list[int] = []
    for value in cells:
        if value == source:
            value = into
        out.append(value - 1 if value > source else value)
    return out


def renumber_after_removal(index: int, removed: int, into: int) -> int:
    """A palette number elsewhere in the job (painted areas) after :func:`merge`."""
    if index == removed:
        index = into
    return index - 1 if index > removed else index


@dataclass
class Split:
    moved: NDArray[np.int64]
    """Squares (reading order) that make the new group."""
    by: str
    """``"colour"`` or ``"symbol"``: what tells the two halves apart."""
    colour: NDArray[np.float64]
    """The new group's Lab colour: the square's edge when it is coloured, else its
    middle (a colour block drawn inside the square)."""


def _member_squares(
    rgb: NDArray[np.uint8], corners: NDArray[np.float64], members: NDArray[np.int64]
) -> NDArray[np.float32]:
    """(len(members), SIDE, SIDE, 3) Lab crops, cut a row at a time from just the strip
    of picture that row covers (a whole big chart at once would take too much memory)."""
    cols = corners.shape[1] - 1
    out = np.empty((members.size, SIDE, SIDE, 3), dtype=np.float32)
    rows = members // cols
    for row in np.unique(rows):
        band = corners[row : row + 2].copy()
        top = max(0, int(np.floor(np.min(band[..., 1]))) - 2)
        bottom = min(rgb.shape[0], int(np.ceil(np.max(band[..., 1]))) + 2)
        band[..., 1] -= top
        cut = cut_cells_at(rgb[top:bottom], band, SIDE).lab[0]
        here = rows == row
        out[here] = cut[members[here] % cols]
    return out


def _two_means(points: NDArray[np.float64]) -> tuple[NDArray[np.bool_], float]:
    """Two groups (farthest-point start, so the same answer every time) and how
    clearly apart they are: centre distance over the spread inside the groups."""
    centre = points.mean(axis=0)
    a = points[np.argmax(np.linalg.norm(points - centre, axis=1))]
    b = points[np.argmax(np.linalg.norm(points - a, axis=1))]
    second = np.zeros(len(points), dtype=bool)
    for _ in range(ROUNDS):
        second = np.linalg.norm(points - b, axis=1) < np.linalg.norm(points - a, axis=1)
        if second.all() or not second.any():
            return second, 0.0
        a, b = points[~second].mean(axis=0), points[second].mean(axis=0)
    spread = np.sqrt(
        (np.sum((points[~second] - a) ** 2) + np.sum((points[second] - b) ** 2)) / len(points)
    )
    return second, float(np.linalg.norm(a - b) / max(spread, 1e-6))


def split(
    rgb: NDArray[np.uint8], corners: NDArray[np.float64], members: NDArray[np.int64]
) -> Split | None:
    """Divide a group in two, by fill colour or by symbol shape, whichever separates
    the squares more clearly. ``None`` when the group has fewer than two squares."""
    if members.size < 2:
        return None
    lab = _member_squares(rgb, corners, members)
    fill, fraction, shape, _ = _features(lab)
    # Colour is read at the square's edge (a coloured square) and in its middle (a
    # colour block drawn inside the square, or a coloured symbol).
    middle = np.median(
        lab[:, SIDE // 3 : -SIDE // 3, SIDE // 3 : -SIDE // 3].reshape(len(lab), -1, 3), axis=1
    ).astype(np.float64)
    best: tuple[float, NDArray[np.bool_]] | None = None
    # In the middle only hue counts: a black ★ and a hollow ♡ differ in lightness there.
    hue_only = middle * np.array([0.0, 1.0, 1.0])
    for compared in (fill, hue_only):
        halves, _ = _two_means(compared)
        if halves.any() and not halves.all():
            apart = float(
                np.linalg.norm(compared[halves].mean(axis=0) - compared[~halves].mean(axis=0))
            )
            if best is None or apart > best[0]:
                best = (apart, halves)
    if best is not None and best[0] >= COLOUR_JOIN:
        # Two clearly different colours: a colour split.
        by, second = "colour", best[1]
    elif (fraction >= EMPTY_INK).mean() > 0.5:
        by, (second, _) = "symbol", _two_means(shape)
    elif best is not None:
        by, second = "colour", best[1]
    else:
        return None
    if second.all() or not second.any():
        return None
    # The smaller half becomes the new group; the row keeps its thread number.
    if second.sum() > (~second).sum():
        second = ~second
    edge = fill[second].mean(axis=0)
    colour = middle[second].mean(axis=0) if _is_paper(edge[None])[0] else edge
    return Split(moved=members[second], by=by, colour=colour)
