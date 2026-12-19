"""Create mode, stages 3–6 and 9: palette, map, clean up, eyes, check (addendum §4.1).

Input is one Lab value per stitch (``image.prepared_lab``). Output is a grid of
palette indices (1-based, 0 = fabric / unstitched) and the DMC palette. Pure
functions: no database, no files.

Not done yet (see ADR 0010): colour families, the ΔE 8 neighbour rule, skin and
fur rules, fractionals (off by default anyway) and automatic backstitch.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from app.create.lab import Array, delta_e_2000, lab_to_srgb8, nearest
from app.create.presets import Preset
from app.create.regions import Grid, components, lone_mask

SEED = 20261219


@dataclass(frozen=True)
class CatalogueThread:
    code: str
    name: str
    lab: tuple[float, float, float]


@dataclass
class PaletteColour:
    code: str
    name: str
    lab: tuple[float, float, float]
    hex: str
    count: int = 0


@dataclass
class Conversion:
    grid: Grid  # (h, w) 1-based palette indices, 0 = fabric
    palette: list[PaletteColour]
    protect: NDArray[np.bool_]


# --- stage 6 (partly): eye highlights -----------------------------------------------


def highlight_mask(lab: Array) -> NDArray[np.bool_]:
    """Small bright spots inside dark areas (catch-lights in eyes) to protect.

    A stitch is a highlight when it is at least 30 L brighter than the median of
    its 5×5 neighbourhood, that median is dark (L < 50), and the bright spot is
    at most 6 stitches.
    """
    h, w, _ = lab.shape
    light = lab[..., 0]
    padded = np.pad(light, 2, mode="edge")
    stack = np.stack([padded[dy : dy + h, dx : dx + w] for dy in range(5) for dx in range(5)])
    median = np.median(stack, axis=0)
    candidate = (light >= median + 30) & (median < 50)
    if not candidate.any():
        return np.asarray(candidate)
    labels, sizes = components(candidate.astype(np.int32))
    keep = np.zeros_like(candidate)
    for label, size in enumerate(sizes):
        if size <= 6:
            keep |= labels == label
    return np.asarray(keep & candidate)


# --- stage 3: palette ------------------------------------------------------------------


def _kmeans(points: Array, weights: Array, k: int, iterations: int = 12) -> Array:
    rng = np.random.default_rng(SEED)
    k = min(k, len(points))
    centres = np.empty((k, 3))
    first = rng.choice(len(points), p=weights / weights.sum())
    centres[0] = points[first]
    closest = np.sum((points - centres[0]) ** 2, axis=1)
    for i in range(1, k):
        p = closest * weights
        if p.sum() == 0:
            centres[i:] = centres[0]
            break
        index = rng.choice(len(points), p=p / p.sum())
        centres[i] = points[index]
        closest = np.minimum(closest, np.sum((points - centres[i]) ** 2, axis=1))
    for _ in range(iterations):
        distance = np.sum((points[:, None, :] - centres[None, :, :]) ** 2, axis=2)
        assign = np.argmin(distance, axis=1)
        for i in range(k):
            members = assign == i
            if members.any():
                centres[i] = np.average(points[members], axis=0, weights=weights[members])
    return centres


def _sample(points: Array, weights: Array, limit: int = 20000) -> tuple[Array, Array]:
    if len(points) <= limit:
        return points, weights
    index = np.random.default_rng(SEED).choice(len(points), size=limit, replace=False)
    return points[index], weights[index]


def choose_palette(
    lab: Array,
    stitched: NDArray[np.bool_],
    protect: NDArray[np.bool_],
    catalogue: list[CatalogueThread],
    preset: Preset,
) -> list[CatalogueThread]:
    """Weighted k-means in Lab, plus the darkest, the lightest and protected colours,
    snapped to the nearest DMC thread (ΔE2000)."""
    cat_lab = np.array([t.lab for t in catalogue])
    points = lab[stitched]
    if len(points) == 0:
        return []
    weights = np.where(protect[stitched], 8.0, 1.0)
    if preset.pixel_art:
        unique = np.unique(np.round(points, 1), axis=0)
        centres = (
            unique
            if len(unique) <= preset.max_colours
            else _kmeans(*_sample(points, weights), preset.max_colours)
        )
    else:
        centres = _kmeans(*_sample(points, weights), preset.max_colours)
    extras = [points[np.argmin(points[:, 0])], points[np.argmax(points[:, 0])]]
    if protect.any():
        extras.extend(lab[protect])
    centres = np.vstack([centres, np.array(extras)])
    index, _ = nearest(centres, cat_lab)
    seen: dict[int, None] = {}
    for i in index:
        seen.setdefault(int(i), None)
    return [catalogue[i] for i in seen]


def map_to_palette(lab: Array, stitched: NDArray[np.bool_], palette_lab: Array) -> Grid:
    h, w, _ = lab.shape
    grid = np.zeros((h, w), dtype=np.int32)
    if len(palette_lab) == 0:
        return grid
    index, _ = nearest(lab[stitched], palette_lab)
    grid[stitched] = index + 1
    return grid


def _remap(grid: Grid, mapping: dict[int, int]) -> Grid:
    out = grid.copy()
    for old, new in mapping.items():
        out[grid == old] = new
    return out


def merge_colours(
    grid: Grid, palette_lab: Array, protect: NDArray[np.bool_], preset: Preset
) -> Grid:
    """Merge colours closer than ΔE ``merge_delta_e``, then rare colours (fewer than
    ``rare_min`` stitches, unless protected), then down to ``max_colours``."""
    protected = set(np.unique(grid[protect]).tolist()) - {0}

    def counts() -> NDArray[np.int64]:
        return np.bincount(grid.ravel(), minlength=len(palette_lab) + 1)

    def alive() -> list[int]:
        c = counts()
        return [i for i in range(1, len(palette_lab) + 1) if c[i] > 0]

    def closest_other(colour: int, among: list[int]) -> tuple[int, float]:
        others = [o for o in among if o != colour]
        distances = delta_e_2000(
            palette_lab[colour - 1][None, :], palette_lab[np.array(others) - 1]
        )
        best = int(np.argmin(distances))
        return others[best], float(distances[best])

    if preset.merge_delta_e > 0:
        changed = True
        while changed:
            changed = False
            live = alive()
            if len(live) < 2:
                break
            c = counts()
            for colour in sorted(live, key=lambda i: c[i]):
                other, distance = closest_other(colour, live)
                if distance < preset.merge_delta_e and colour not in protected:
                    grid = _remap(grid, {colour: other})
                    changed = True
                    break
    if preset.rare_min > 0:
        c = counts()
        live = alive()
        for colour in sorted(live, key=lambda i: c[i]):
            live = alive()
            if len(live) < 2:
                break
            if counts()[colour] < preset.rare_min and colour not in protected:
                other, _ = closest_other(colour, live)
                grid = _remap(grid, {colour: other})
    while len(alive()) > preset.max_colours:
        c = counts()
        live = alive()
        movable = [i for i in live if i not in protected] or live
        colour = min(movable, key=lambda i: c[i])
        other, _ = closest_other(colour, live)
        grid = _remap(grid, {colour: other})
    return grid


# --- stage 5: clean up ---------------------------------------------------------------------


def _neighbour_colours(grid: Grid) -> NDArray[np.int32]:
    h, w = grid.shape
    padded = np.pad(grid, 1, constant_values=-1)
    return np.stack(
        [
            padded[1 + dy : 1 + dy + h, 1 + dx : 1 + dx + w]
            for dy in (-1, 0, 1)
            for dx in (-1, 0, 1)
            if (dy, dx) != (0, 0)
        ]
    )


def majority_filter(grid: Grid, protect: NDArray[np.bool_], passes: int) -> Grid:
    """3×3 majority: a stitch takes the colour of at least 5 of its 8 neighbours."""
    for _ in range(passes):
        neighbours = _neighbour_colours(grid)
        best = np.zeros_like(grid)
        best_count = np.zeros_like(grid)
        for colour in np.unique(grid):
            count = np.sum(neighbours == colour, axis=0)
            better = count > best_count
            best[better] = colour
            best_count[better] = count[better]
        change = (best_count >= 5) & (best != grid) & ~protect
        if not change.any():
            break
        grid = np.where(change, best, grid).astype(np.int32)
    return grid


def _is_line(cells_y: NDArray[np.intp], cells_x: NDArray[np.intp]) -> bool:
    """A 1-stitch-wide run of 3 or more (whiskers, hair, outlines) is kept."""
    if len(cells_y) < 3:
        return False
    span = int(max(np.ptp(cells_y), np.ptp(cells_x))) + 1
    return bool(len(cells_y) <= span + 1 and span >= 3)


def merge_small_patches(
    grid: Grid, palette_lab: Array, protect: NDArray[np.bool_], min_patch: int
) -> Grid:
    """Patches under ``min_patch`` stitches join the neighbour colour they share the
    longest border with (closest colour breaks ties). Lines and protected stitches stay."""
    if min_patch <= 1:
        return grid
    h, w = grid.shape
    for _ in range(4):
        labels, sizes = components(grid)
        small = np.nonzero(sizes < min_patch)[0]
        if len(small) == 0:
            break
        changed = False
        for label in small:
            ys, xs = np.nonzero(labels == label)
            if protect[ys, xs].any() or _is_line(ys, xs):
                continue
            colour = int(grid[ys[0], xs[0]])
            border: dict[int, int] = {}
            for y, x in zip(ys, xs, strict=True):
                for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                    if 0 <= ny < h and 0 <= nx < w and labels[ny, nx] != label:
                        other = int(grid[ny, nx])
                        border[other] = border.get(other, 0) + 1
            if not border:
                continue
            longest = max(border.values())
            ties = [c for c, n in border.items() if n == longest]
            if len(ties) > 1 and colour > 0:
                tie_lab = np.array([palette_lab[c - 1] if c > 0 else [100.0, 0, 0] for c in ties])
                pick = ties[int(np.argmin(delta_e_2000(palette_lab[colour - 1][None, :], tie_lab)))]
            else:
                pick = ties[0]
            grid[ys, xs] = pick
            changed = True
        if not changed:
            break
    return grid


def remove_lone(grid: Grid, palette_lab: Array, protect: NDArray[np.bool_], passes: int) -> Grid:
    """Stitches with no same-colour neighbour take their most common neighbour colour."""
    for _ in range(passes):
        lone = lone_mask(grid) & ~protect
        if not lone.any():
            break
        neighbours = _neighbour_colours(grid)
        ys, xs = np.nonzero(lone)
        for y, x in zip(ys, xs, strict=True):
            values = neighbours[:, y, x]
            values = values[values >= 0]
            if values.size == 0:
                continue
            counts = np.bincount(values)
            top = int(np.max(counts))
            ties = np.nonzero(counts == top)[0]
            colour = int(grid[y, x])
            if len(ties) > 1 and colour > 0:
                tie_lab = np.array([palette_lab[c - 1] if c > 0 else [100.0, 0, 0] for c in ties])
                pick = int(
                    ties[int(np.argmin(delta_e_2000(palette_lab[colour - 1][None, :], tie_lab)))]
                )
            else:
                pick = int(ties[0])
            grid[y, x] = pick
    return grid


def clean_up(grid: Grid, palette_lab: Array, protect: NDArray[np.bool_], preset: Preset) -> Grid:
    grid = majority_filter(grid, protect, preset.majority_passes)
    grid = merge_small_patches(grid, palette_lab, protect, preset.min_patch)
    return remove_lone(grid, palette_lab, protect, preset.lone_passes)


# --- the whole conversion ---------------------------------------------------------------------


def _hex(lab: tuple[float, float, float]) -> str:
    r, g, b = lab_to_srgb8(np.array(lab)).tolist()
    return f"#{r:02x}{g:02x}{b:02x}"


def finish(grid: Grid, palette: list[CatalogueThread]) -> tuple[Grid, list[PaletteColour]]:
    """Drop unused colours and renumber 1..K by how much each is used."""
    counts = np.bincount(grid.ravel(), minlength=len(palette) + 1)
    used = sorted(
        (i for i in range(1, len(palette) + 1) if counts[i] > 0), key=lambda i: -counts[i]
    )
    mapping = {old: new for new, old in enumerate(used, start=1)}
    out = np.zeros_like(grid)
    for old, new in mapping.items():
        out[grid == old] = new
    colours = [
        PaletteColour(
            palette[old - 1].code,
            palette[old - 1].name,
            palette[old - 1].lab,
            _hex(palette[old - 1].lab),
            int(counts[old]),
        )
        for old in used
    ]
    return out, colours


def convert(
    lab: Array,
    catalogue: list[CatalogueThread],
    preset: Preset,
    *,
    fabric_lab: tuple[float, float, float] | None = None,
    background: NDArray[np.bool_] | None = None,
) -> Conversion:
    """Stages 3–6: palette, map, merge, clean up (with eye highlights protected).

    Stitches within ΔE 5 of the fabric, and the background when removed, stay
    unstitched (0).
    """
    h, w, _ = lab.shape
    stitched = np.ones((h, w), dtype=bool)
    if background is not None:
        stitched &= ~background
    if fabric_lab is not None:
        stitched &= delta_e_2000(lab, np.array(fabric_lab)[None, None, :]) >= 5
    protect = (
        highlight_mask(lab) & stitched if not preset.pixel_art else np.zeros((h, w), dtype=bool)
    )
    palette = choose_palette(lab, stitched, protect, catalogue, preset)
    palette_lab = np.array([t.lab for t in palette]) if palette else np.zeros((0, 3))
    grid = map_to_palette(lab, stitched, palette_lab)
    if not preset.pixel_art:
        grid = merge_colours(grid, palette_lab, protect, preset)
        grid = clean_up(grid, palette_lab, protect, preset)
    grid, colours = finish(grid, palette)
    return Conversion(grid=grid, palette=colours, protect=protect)


def fix_confetti(conversion: Conversion, preset: Preset) -> Conversion:
    """One-tap "Fix confetti": a stronger clean-up of an existing result."""
    palette_lab = (
        np.array([c.lab for c in conversion.palette]) if conversion.palette else np.zeros((0, 3))
    )
    grid = clean_up(conversion.grid.copy(), palette_lab, conversion.protect, preset)
    threads = [CatalogueThread(c.code, c.name, c.lab) for c in conversion.palette]
    grid, colours = finish(grid, threads)
    return Conversion(grid=grid, palette=colours, protect=conversion.protect)
