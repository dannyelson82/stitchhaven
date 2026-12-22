"""Create mode, stages 3–6 and 9: palette, map, clean up, eyes, check (addendum §4.1).

Input is one Lab value per stitch (``image.prepared_lab``). Output is a grid of
palette indices (1-based, 0 = fabric / unstitched) and the DMC palette. Pure
functions: no database, no files.

Not done yet (see ADR 0010): colour families, the ΔE 8 neighbour rule, skin and
fur rules, fractionals (off by default anyway) and automatic backstitch.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from app.create.faces import (
    Face,
    eye_windows,
    face_mask,
    feature_mask,
    fix_eyes,
    importance,
)
from app.create.lab import Array, delta_e_2000, lab_to_srgb8, nearest
from app.create.presets import Preset
from app.create.regions import Grid, components, lone_mask

SEED = 20261219
SMALL_FACE = 20
"""A face narrower than this many stitches loses its expression: the user is told."""
CANDIDATES = 2
"""Colours first picked, as a multiple of the preset's maximum."""
PROTECT_WEIGHT = 8
"""A protected stitch (eye highlight) counts this many times when colours are chosen."""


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
    backstitch: list[tuple[int, int, int, int]] = field(default_factory=list)
    """Outlines (x1, y1, x2, y2) between grid corners, in thread ``backstitch_colour``."""
    backstitch_colour: int = 0
    """1-based palette index of the outline thread (0: no outlines)."""
    faces: int = 0
    """Faces found in the picture (eye rules applied to the big enough ones)."""
    small_faces: int = 0
    """Faces too narrow in stitches for their eyes to show."""
    text_lines: int = 0
    """StitchHaven (ADR 0029): lines of lettering found and kept readable."""
    text_readable_width: int | None = None
    """A chart width that would make the smallest lettering easy to read, if it isn't."""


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
    importance: Array | None = None,
) -> list[CatalogueThread]:
    """Weighted k-means in Lab, plus the darkest, the lightest and protected colours,
    snapped to the nearest DMC thread (ΔE2000)."""
    cat_lab = np.array([t.lab for t in catalogue])
    points = lab[stitched]
    if len(points) == 0:
        return []
    weights = np.where(protect[stitched], float(PROTECT_WEIGHT), 1.0)
    if importance is not None:
        weights = weights * importance[stitched]
    if preset.pixel_art:
        unique = np.unique(np.round(points, 1), axis=0)
        centres = (
            unique
            if len(unique) <= preset.max_colours
            else _kmeans(*_sample(points, weights), preset.max_colours)
        )
    else:
        # Twice as many as wanted: :func:`merge_colours` then keeps the ones that would
        # be missed most, so a small but distinct area (pale skin, a red logo) keeps
        # its own thread instead of sharing one picked for a bigger area.
        centres = _kmeans(*_sample(points, weights), CANDIDATES * preset.max_colours)
    extras = [points[np.argmin(points[:, 0])], points[np.argmax(points[:, 0])]]
    if protect.any():
        # At most 3 colours for protected spots (eye highlights), not one per stitch:
        # a busy picture can have hundreds of small bright spots.
        spots = lab[protect]
        extras.extend(_kmeans(spots, np.ones(len(spots)), min(3, len(spots))))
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
    grid: Grid,
    palette_lab: Array,
    protect: NDArray[np.bool_],
    preset: Preset,
    lab: Array | None = None,
    importance: Array | None = None,
) -> Grid:
    """Fewer colours, without drift.

    Colours are dropped one at a time: first any colour closer than ΔE
    ``merge_delta_e`` to another (the less used one goes), then colours used fewer
    than ``rare_min`` times (unless protected), then, while there are more than
    ``max_colours``, the colour that would be missed least (its stitches × how far
    they'd move). Each dropped colour's stitches go to the nearest colour still in use
    for their own picture colour (``lab``), never to whatever the dropped colour was
    merged into: chains of small merges can't carry navy to grey.
    """
    grid = grid.copy()
    protected = set(np.unique(grid[protect]).tolist()) - {0}
    n = len(palette_lab)
    if n < 2:
        return grid
    pairwise = delta_e_2000(palette_lab[:, None, :], palette_lab[None, :, :])
    np.fill_diagonal(pairwise, np.inf)

    def counts() -> NDArray[np.int64]:
        return np.bincount(grid.ravel(), minlength=n + 1)

    def alive() -> list[int]:
        c = counts()
        return [i for i in range(1, n + 1) if c[i] > 0]

    def drop(colour: int, live: list[int]) -> None:
        others = [o for o in live if o != colour]
        where = grid == colour
        if lab is not None:
            index, _ = nearest(lab[where], palette_lab[np.array(others) - 1])
            grid[where] = np.array(others)[index]
        else:
            grid[where] = others[int(np.argmin(pairwise[colour - 1, np.array(others) - 1]))]

    def nearest_other(colour: int, live: list[int]) -> float:
        others = np.array([o for o in live if o != colour]) - 1
        return float(pairwise[colour - 1, others].min())

    while preset.merge_delta_e > 0:
        live = alive()
        if len(live) < 2:
            break
        index = np.array(live) - 1
        sub = pairwise[np.ix_(index, index)]
        a, b = np.unravel_index(int(np.argmin(sub)), sub.shape)
        if sub[a, b] >= preset.merge_delta_e:
            break
        first, second = live[int(a)], live[int(b)]
        c = counts()
        loser = first if c[first] <= c[second] else second
        if loser in protected:
            loser = second if loser == first else first
        if loser in protected:
            # Two protected colours this close: keep both, stop looking at this pair.
            pairwise[first - 1, second - 1] = pairwise[second - 1, first - 1] = np.inf
            continue
        drop(loser, live)

    while preset.rare_min > 0:
        live = alive()
        c = counts()
        rare = [i for i in live if c[i] < preset.rare_min and i not in protected]
        if len(live) < 2 or not rare:
            break
        drop(min(rare, key=lambda i: c[i]), live)

    # Down to the limit: protected stitches count extra, but no colour is kept
    # whatever the cost (a busy picture can protect dozens of colours).
    while len(alive()) > preset.max_colours:
        live = alive()
        each = np.where(protect, float(PROTECT_WEIGHT), 1.0)
        if importance is not None:
            each = each * importance
        cost = np.bincount(grid.ravel(), weights=each.ravel(), minlength=n + 1)
        drop(min(live, key=lambda i: cost[i] * nearest_other(i, live)), live)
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


def majority_filter(
    grid: Grid,
    protect: NDArray[np.bool_],
    passes: int,
    palette_lab: Array | None = None,
    max_jump: float | None = None,
) -> Grid:
    """3×3 majority: a stitch takes the colour of at least 5 of its 8 neighbours.
    StitchHaven (ADR 0030): with ``max_jump``, only when that colour is that close."""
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
        if max_jump is not None and palette_lab is not None and change.any():
            colours = np.vstack([[[100.0, 0.0, 0.0]], palette_lab])
            jump = delta_e_2000(colours[grid], colours[best])
            change &= (jump <= max_jump) & (grid > 0) & (best > 0)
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
    grid: Grid,
    palette_lab: Array,
    protect: NDArray[np.bool_],
    min_patch: int,
    max_jump: float | None = None,
) -> Grid:
    """Patches under ``min_patch`` stitches join the neighbour colour they share the
    longest border with (closest colour breaks ties). Lines and protected stitches stay.

    StitchHaven (ADR 0030): with ``max_jump``, a patch only joins a neighbour colour
    within that ΔE2000 of its own. Confetti (a slightly different shade) still merges;
    detail (a dark outline, a glasses rim, a badge letter) has no close neighbour and
    stays."""
    if min_patch <= 1:
        return grid
    h, w = grid.shape
    table = _distances(palette_lab) if max_jump is not None else None
    for _ in range(4):
        labels, sizes = components(grid)
        small = np.nonzero(sizes < min_patch)[0]
        if len(small) == 0:
            break
        changed = False
        # StitchHaven: every patch's stitches in one pass (was a full-chart search each).
        flat = labels.ravel()
        order = np.argsort(flat, kind="stable")
        starts = np.searchsorted(flat[order], np.arange(len(sizes) + 1))
        for label in small:
            at = int(label)
            cells = order[int(starts[at]) : int(starts[at + 1])]
            ys, xs = np.divmod(cells, w)
            if protect[ys, xs].any() or _is_line(ys, xs):
                continue
            colour = int(grid[ys[0], xs[0]])
            border: dict[int, int] = {}
            for y, x in zip(ys, xs, strict=True):
                for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                    if 0 <= ny < h and 0 <= nx < w and labels[ny, nx] != label:
                        other = int(grid[ny, nx])
                        border[other] = border.get(other, 0) + 1
            if table is not None and max_jump is not None and colour > 0 and border:
                border = {
                    c: n
                    for c, n in border.items()
                    if c > 0 and float(table[colour - 1, c - 1]) <= max_jump
                }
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


BLEND_DELTA_E = 8.0


def _distances(palette_lab: Array) -> NDArray[np.float64]:
    """StitchHaven: ΔE2000 between every two palette colours, worked out once (index
    ``c - 1`` for colour ``c``) instead of once per patch or stitch."""
    p = np.asarray(palette_lab, dtype=np.float64)
    n = len(p)
    if n == 0:
        return np.zeros((0, 0))
    a = np.repeat(p, n, axis=0)
    b = np.tile(p, (n, 1))
    return np.asarray(delta_e_2000(a, b), dtype=np.float64).reshape(n, n)


def _cells_by_label(
    labels: NDArray[np.integer], count: int
) -> tuple[NDArray[np.intp], NDArray[np.intp]]:
    """StitchHaven: every patch's stitches from one sort (``order[starts[l]:starts[l+1]]``
    are patch ``l``'s flat indices, in reading order)."""
    flat = labels.ravel()
    order = np.argsort(flat, kind="stable")
    starts = np.searchsorted(flat[order], np.arange(count + 1))
    return order, starts


def blend_close_patches(
    grid: Grid, palette_lab: Array, protect: NDArray[np.bool_], max_size: int
) -> Grid:
    """A patch of up to ``max_size`` stitches joins the colour it borders most when
    that colour is within ΔE :data:`BLEND_DELTA_E` (a shade so close it only makes a
    blotch). Clearly different details (eyes, a mouth, a logo) are far more than ΔE 8
    from what's around them, so they stay. Protected stitches stay."""
    if max_size <= 0 or len(palette_lab) < 2:
        return grid
    h, w = grid.shape
    labels, sizes = components(grid)
    order = np.argsort(sizes)
    cells_of, starts = _cells_by_label(labels, len(sizes))  # StitchHaven: one pass
    table = _distances(palette_lab)
    for label in order:
        if sizes[label] > max_size:
            break
        at = int(label)
        ys, xs = np.divmod(cells_of[int(starts[at]) : int(starts[at + 1])], w)
        colour = int(grid[ys[0], xs[0]])
        if colour == 0 or protect[ys, xs].any():
            continue
        border: dict[int, int] = {}
        for y, x in zip(ys, xs, strict=True):
            for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= ny < h and 0 <= nx < w and grid[ny, nx] != colour:
                    other = int(grid[ny, nx])
                    border[other] = border.get(other, 0) + 1
        if not border:
            continue
        other = max(border, key=lambda c: border[c])
        if other == 0:
            continue
        distance = float(table[colour - 1, other - 1])
        if distance < BLEND_DELTA_E:
            grid[ys, xs] = other
    return grid


def remove_lone(
    grid: Grid,
    palette_lab: Array,
    protect: NDArray[np.bool_],
    passes: int,
    max_jump: float | None = None,
) -> Grid:
    """Stitches with no same-colour neighbour take their most common neighbour colour.
    StitchHaven (ADR 0030): with ``max_jump``, only a neighbour colour that close; a lone
    stitch of real contrast (a pupil, a star, a badge letter) stays."""
    table = _distances(palette_lab) if max_jump is not None else None
    for _ in range(passes):
        lone = lone_mask(grid) & ~protect
        if not lone.any():
            break
        neighbours = _neighbour_colours(grid)
        ys, xs = np.nonzero(lone)
        for y, x in zip(ys, xs, strict=True):
            values = neighbours[:, y, x]
            values = values[values >= 0]
            if table is not None and max_jump is not None:
                here = int(grid[y, x])
                if here > 0:
                    near = values > 0
                    near[near] = table[here - 1, values[near] - 1] <= max_jump
                    values = values[near]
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
    # StitchHaven (ADR 0030): only confetti (a close shade) is tidied, not detail.
    jump = preset.detail_delta_e
    grid = majority_filter(grid, protect, preset.majority_passes, palette_lab, jump)
    grid = merge_small_patches(grid, palette_lab, protect, preset.min_patch, jump)
    grid = blend_close_patches(grid, palette_lab, protect, preset.blend_patch)
    return remove_lone(grid, palette_lab, protect, preset.lone_passes, jump)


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
    faces: Sequence[Face] = (),
    subject: NDArray[np.float64] | None = None,
    keep: NDArray[np.bool_] | None = None,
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
    if preset.pixel_art:
        protect = np.zeros((h, w), dtype=bool)
        weight = None
    else:
        # StitchHaven (ADR 0025): faces count more, and their features are kept.
        in_face = face_mask(faces, h, w)
        protect = (
            highlight_mask(lab) | feature_mask(lab, in_face) | eye_windows(faces, h, w)
        ) & stitched
        if keep is not None:  # StitchHaven (ADR 0029): lettering is kept as found,
            # bare-fabric letters too (cream letters on cream fabric stay unstitched).
            protect |= keep
        weight = importance(in_face)
        if subject is not None:  # StitchHaven (ADR 0027): the main subject counts more.
            weight = weight * subject
    palette = choose_palette(lab, stitched, protect, catalogue, preset, weight)
    palette_lab = np.array([t.lab for t in palette]) if palette else np.zeros((0, 3))
    grid = map_to_palette(lab, stitched, palette_lab)
    if not preset.pixel_art:
        grid = merge_colours(grid, palette_lab, protect, preset, lab, weight)
        grid = clean_up(grid, palette_lab, protect, preset)
        grid = np.where(stitched, fix_eyes(grid, palette_lab, faces), grid).astype(np.int32)
    grid, colours = finish(grid, palette)
    return Conversion(
        grid=grid,
        palette=colours,
        protect=protect,
        faces=len(faces),
        small_faces=sum(1 for face in faces if face.w < SMALL_FACE),
    )


def fix_confetti(conversion: Conversion, preset: Preset) -> Conversion:
    """One-tap "Fix confetti": a stronger clean-up of an existing result."""
    palette_lab = (
        np.array([c.lab for c in conversion.palette]) if conversion.palette else np.zeros((0, 3))
    )
    grid = clean_up(conversion.grid.copy(), palette_lab, conversion.protect, preset)
    threads = [CatalogueThread(c.code, c.name, c.lab) for c in conversion.palette]
    grid, colours = finish(grid, threads)
    # The outline thread may be used only for backstitch: keep it in the key.
    outline = 0
    if conversion.backstitch_colour:
        thread = conversion.palette[conversion.backstitch_colour - 1]
        codes = [c.code for c in colours]
        if thread.code not in codes:
            colours.append(PaletteColour(thread.code, thread.name, thread.lab, thread.hex, 0))
            codes.append(thread.code)
        outline = codes.index(thread.code) + 1
    return Conversion(
        grid=grid,
        palette=colours,
        protect=conversion.protect,
        backstitch=list(conversion.backstitch),
        backstitch_colour=outline,
        faces=conversion.faces,
        small_faces=conversion.small_faces,
        text_lines=conversion.text_lines,
        text_readable_width=conversion.text_readable_width,
    )
