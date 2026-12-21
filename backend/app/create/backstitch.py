"""Create mode, stage 8: a first pass of backstitch outlines (addendum §4.1; ADR 0025).

Cartoons, posters and drawings have ink outlines thinner than a stitch, so shrinking
the picture to stitches loses them. Here they come back as backstitch: wherever the
full-size picture has a dark line running along the edge between two stitches, that
edge is backstitched. Photos have no ink lines, so they get next to none.

The lines are a rough first pass (the spec's words); the editor's backstitch tools are
the main way to draw them. The colour is the darkest thread in the chart when it is
near-black, otherwise DMC 310.

:func:`ink_edges` is a pure function of the picture's lightness; :func:`segments` joins
the edges into straight lines.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from app.create.lab import srgb8_to_lab
from app.create.pipeline import CatalogueThread, Conversion, PaletteColour, _hex

SCALE = 8
"""Picture pixels per stitch while looking for ink lines."""
MIN_INK = 0.7
"""Ink pixels an edge needs, as a share of its length in pixels."""
INK_DARKER = 18.0
"""An ink line is at least this much darker (L) than the stitches on both sides."""
INK_MAX_L = 45.0
MIN_RUN = 3
"""Shorter runs of edges (a single edge) are left out: they read as specks."""


@dataclass(frozen=True)
class Line:
    """A backstitch line between grid corners (x right, y down, in stitches)."""

    x1: int
    y1: int
    x2: int
    y2: int


def _lightness(image: Image.Image, width: int, height: int) -> NDArray[np.float64]:
    big = image.convert("RGB").resize((width * SCALE, height * SCALE), Image.Resampling.BOX)
    return np.asarray(srgb8_to_lab(np.asarray(big))[..., 0], dtype=np.float64)


def ink_mask(light: NDArray[np.float64]) -> NDArray[np.bool_]:
    """Ink pixels: dark (L ≤ :data:`INK_MAX_L`) and at least :data:`INK_DARKER` darker
    than the median of the stitch-sized area around them, so a thin line counts and a
    large dark area (hair, a night sky) doesn't."""
    import cv2

    size = 2 * SCALE + 1
    median = cv2.medianBlur(np.clip(light * 2.55, 0, 255).astype(np.uint8), size) / 2.55
    return np.asarray((light <= INK_MAX_L) & (light <= median - INK_DARKER))


def ink_edges(
    light: NDArray[np.float64], width: int, height: int
) -> tuple[NDArray[np.bool_], NDArray[np.bool_]]:
    """``(vertical, horizontal)``: ``vertical[r, c]`` is the edge left of stitch
    (r, c) for c in 1..width-1 (column 0 unused), ``horizontal[r, c]`` the edge above
    stitch (r, c) for r in 1..height-1. Each ink pixel is snapped to the nearest stitch
    edge; an edge with ink along at least half its length is backstitched. A line at
    an angle becomes a staircase of edges."""
    s = SCALE
    ys, xs = np.nonzero(ink_mask(light))
    r, fy = np.divmod(ys, s)
    c, fx = np.divmod(xs, s)
    fy, fx = fy + 0.5, fx + 0.5
    distances = np.stack([fx, s - fx, fy, s - fy])  # left, right, top, bottom
    side = np.argmin(distances, axis=0)
    vertical_count = np.zeros((height, width + 1))
    horizontal_count = np.zeros((height + 1, width))
    np.add.at(vertical_count, (r[side == 0], c[side == 0]), 1)
    np.add.at(vertical_count, (r[side == 1], c[side == 1] + 1), 1)
    np.add.at(horizontal_count, (r[side == 2], c[side == 2]), 1)
    np.add.at(horizontal_count, (r[side == 3] + 1, c[side == 3]), 1)
    need = MIN_INK * s
    vertical = vertical_count[:, :width] >= need
    vertical[:, 0] = False
    horizontal = horizontal_count[:height, :] >= need
    horizontal[0, :] = False
    return vertical, horizontal


def segments(vertical: NDArray[np.bool_], horizontal: NDArray[np.bool_]) -> list[Line]:
    """Runs of edges joined into straight lines; runs under :data:`MIN_RUN` dropped."""
    height, width = vertical.shape
    lines: list[Line] = []
    for c in range(1, width):
        r = 0
        while r < height:
            if not vertical[r, c]:
                r += 1
                continue
            start = r
            while r < height and vertical[r, c]:
                r += 1
            if r - start >= MIN_RUN:
                lines.append(Line(c, start, c, r))
    for r in range(1, height):
        c = 0
        while c < width:
            if not horizontal[r, c]:
                c += 1
                continue
            start = c
            while c < width and horizontal[r, c]:
                c += 1
            if c - start >= MIN_RUN:
                lines.append(Line(start, r, c, r))
    return lines


SHAPE_DELTA_E = 15.0
"""An outline must also separate two clearly different colours in the chart: ink
inside one colour area is texture (leaves, brickwork), not a shape's edge."""


def shape_edges(
    grid: NDArray[np.int32], palette_lab: NDArray[np.float64]
) -> tuple[NDArray[np.bool_], NDArray[np.bool_]]:
    """Edges (as in :func:`ink_edges`) between stitches whose threads differ by at least
    :data:`SHAPE_DELTA_E`, or between a stitch and unstitched fabric."""
    from app.create.lab import delta_e_2000

    height, width = grid.shape
    colours = np.vstack([[100.0, 0.0, 0.0], palette_lab]) if len(palette_lab) else np.zeros((1, 3))
    lab = colours[grid]
    vertical = np.zeros((height, width), dtype=bool)
    horizontal = np.zeros((height, width), dtype=bool)
    vertical[:, 1:] = (grid[:, 1:] != grid[:, :-1]) & (
        delta_e_2000(lab[:, 1:], lab[:, :-1]) >= SHAPE_DELTA_E
    )
    horizontal[1:, :] = (grid[1:, :] != grid[:-1, :]) & (
        delta_e_2000(lab[1:, :], lab[:-1, :]) >= SHAPE_DELTA_E
    )
    return vertical, horizontal


def outlines(
    image: Image.Image,
    grid: NDArray[np.int32],
    palette_lab: NDArray[np.float64],
) -> list[Line]:
    """The picture's own ink outlines along the chart's shape edges, as backstitch
    lines on the chart (``grid``: palette indices, 0 = fabric)."""
    height, width = grid.shape
    ink_v, ink_h = ink_edges(_lightness(image, width, height), width, height)
    shape_v, shape_h = shape_edges(grid, palette_lab)
    return segments(ink_v & shape_v, ink_h & shape_h)


OUTLINE_THREAD = "310"
NEAR_BLACK_L = 20.0


def with_outlines(
    conversion: Conversion, image: Image.Image, catalogue: list[CatalogueThread]
) -> Conversion:
    """``conversion`` with the picture's ink outlines as backstitch, in its darkest
    thread when that is near-black, otherwise DMC 310 (added to the key)."""
    if not conversion.palette:
        return conversion
    palette_lab = np.array([c.lab for c in conversion.palette])
    lines = outlines(image, conversion.grid, palette_lab)
    if not lines:
        return replace(conversion, backstitch=[], backstitch_colour=0)
    palette = list(conversion.palette)
    darkest = int(np.argmin(palette_lab[:, 0]))
    if palette_lab[darkest, 0] <= NEAR_BLACK_L:
        colour = darkest + 1
    else:
        black = next((t for t in catalogue if t.code == OUTLINE_THREAD), None)
        if black is None:
            colour = darkest + 1
        else:
            palette.append(PaletteColour(black.code, black.name, black.lab, _hex(black.lab), 0))
            colour = len(palette)
    return replace(
        conversion,
        palette=palette,
        backstitch=[(line.x1, line.y1, line.x2, line.y2) for line in lines],
        backstitch_colour=colour,
    )
