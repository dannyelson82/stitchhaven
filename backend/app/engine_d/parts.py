"""StitchHaven engine D: read a chart from several photos (phase 0.9, ADR 0024).

Each photo is straightened and its grid found on its own (its own angle, distance and
page bend). The squares of all the photos are then grouped together, so a symbol is
the same group in every photo, and :mod:`app.engine_d.join` places and merges them.

For the symbol gallery, the key and the preview, a joined picture is made: each
photo's grid is cut out square by square onto a regular grid (:func:`rectify`), and
each square of the joined chart is taken from the photo that saw it best. The joined
picture has straight, even squares, so everything that works on one photo works on it.
"""

from __future__ import annotations

import itertools
import json
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image

from app.engine_d.cells import Cells, crop_side, cut_cells, cut_cells_at, grid_corners
from app.engine_d.classify import Grouping, group_cells
from app.engine_d.detect import (
    MAX_SQUARES,
    PLACEHOLDERS,
    EngineDPaletteEntry,
    EngineDResult,
    _lab_to_hex,
    _load_picture,
    _symbol_svg,
)
from app.engine_d.grid import Grid, find_grid
from app.engine_d.join import Joined, Part, Placement, merge, place
from app.engine_d.legend import KeyRow, match_key, read_key
from app.engine_d.light import flatten_light
from app.engine_d.page import find_page, straighten
from app.schemas import DetectionWarning
from app.symbols import SYMBOLS

MAX_PHOTOS = 12
JOINED_LONG_SIDE = 4000
"""The joined picture's longest side in pixels, at most."""

PARTS_FILE = "engine-d-parts.npz"
LAYOUT_FILE = "engine-d-parts.json"


def square_pixels(rows: int, cols: int) -> int:
    """Pixels per square in the joined picture."""
    return int(np.clip(JOINED_LONG_SIDE // max(rows, cols, 1), 8, 32))


def rectify(rgb: NDArray[np.uint8], corners: NDArray[np.float64], px: int) -> NDArray[np.uint8]:
    """The photo's grid cut out onto even squares of ``px`` pixels: each square is
    sampled between its own four corners, so leaning or bent lines come out straight."""
    rows, cols = corners.shape[0] - 1, corners.shape[1] - 1
    ys = (np.arange(rows * px) + 0.5) / px
    xs = (np.arange(cols * px) + 0.5) / px
    r = np.minimum(ys.astype(np.int64), rows - 1)[:, None]
    c = np.minimum(xs.astype(np.int64), cols - 1)[None, :]
    v = (ys - r[:, 0])[:, None, None]
    u = (xs - c[0])[None, :, None]
    top = corners[r, c] * (1 - u) + corners[r, c + 1] * u
    bottom = corners[r + 1, c] * (1 - u) + corners[r + 1, c + 1] * u
    where = (top * (1 - v) + bottom * v).astype(np.float32)
    out = cv2.remap(
        rgb,
        where[..., 0],
        where[..., 1],
        interpolation=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )
    return np.asarray(out, dtype=np.uint8)


def even_corners(rows: int, cols: int, px: int) -> NDArray[np.float64]:
    """(rows+1, cols+1, 2) corners of an even grid of ``px``-pixel squares."""
    yy, xx = np.mgrid[0 : rows + 1, 0 : cols + 1]
    return np.stack([xx * px, yy * px], axis=-1).astype(np.float64)


def compose(
    pictures: Sequence[NDArray[np.uint8]], placements: Sequence[Placement], joined: Joined, px: int
) -> NDArray[np.uint8]:
    """The joined picture: each square from the photo :func:`merge` chose for it
    (white where no photo covers the chart)."""
    rows, cols = joined.labels.shape
    out = np.full((rows * px, cols * px, 3), 255, dtype=np.uint8)
    for index, (picture, p) in enumerate(zip(pictures, placements, strict=True)):
        h, w = picture.shape[0] // px, picture.shape[1] // px
        chosen = joined.part[p.row : p.row + h, p.col : p.col + w] == index
        mask = np.kron(chosen, np.ones((px, px), dtype=bool))
        window = out[p.row * px : (p.row + h) * px, p.col * px : (p.col + w) * px]
        window[mask] = picture[mask]
    return out


@dataclass
class _Read:
    rgb: NDArray[np.uint8]
    grid: Grid
    straightened: bool


def _read_photo(rgb: NDArray[np.uint8]) -> _Read | None:
    corners = find_page(rgb)
    straightened = corners is not None
    if corners is not None:
        rgb = straighten(rgb, corners)
    grid = find_grid(rgb)
    if grid is None or grid.rows > MAX_SQUARES or grid.cols > MAX_SQUARES:
        return None
    return _Read(flatten_light(rgb, grid), grid, straightened)


@dataclass
class PartsResult:
    result: EngineDResult
    parts: list[Part]
    placements: list[Placement]
    pictures: list[NDArray[np.uint8]]
    """Each photo's grid on even squares (:func:`rectify`)."""
    px: int
    skipped: list[int] = field(default_factory=list)
    """Photos (0-based) where no chart grid was found."""


def _grouping_of(joined: Joined, joint: Grouping, groups: int) -> Grouping:
    """The joined chart's grouping: the photos' groups, with a sample square of each
    from the joined chart (a group no chosen square holds keeps square (0, 0))."""
    representatives: list[tuple[int, int]] = []
    for g in range(1, groups + 1):
        members = np.argwhere((joined.labels == g) & ~joined.unsure)
        if members.size == 0:
            members = np.argwhere(joined.labels == g)
        representatives.append((int(members[0][0]), int(members[0][1])) if members.size else (0, 0))
    return Grouping(
        labels=joined.labels,
        unsure=joined.unsure,
        fills=joint.fills,
        representatives=representatives,
        colour_chart=joint.colour_chart,
    )


def detect_parts_images(
    photos: Sequence[NDArray[np.uint8]], more_keys: Iterable[NDArray[np.uint8]] = ()
) -> PartsResult | None:
    """``None`` when no photo has a chart grid, or there are too many groups."""
    started = time.monotonic()
    reads: list[_Read] = []
    skipped: list[int] = []
    for number, rgb in enumerate(photos[:MAX_PHOTOS]):
        read = _read_photo(rgb)
        if read is None:
            skipped.append(number)
        else:
            reads.append(read)
    if not reads:
        return None

    side = crop_side(sum(r.grid.rows * r.grid.cols for r in reads))
    cut: list[Cells] = [cut_cells(r.rgb, r.grid, side) for r in reads]
    # All the photos' squares in one row, grouped together.
    flat = np.concatenate([c.lab.reshape(1, -1, side, side, 3) for c in cut], axis=1)
    joint = group_cells(flat)
    del flat
    groups = len(joint.representatives)
    if groups == 0 or groups > len(SYMBOLS):
        return None

    parts: list[Part] = []
    start = 0
    for r in reads:
        n = r.grid.rows * r.grid.cols
        pitch = (r.grid.xs[-1] - r.grid.xs[0]) / r.grid.cols
        parts.append(
            Part(
                labels=joint.labels[0, start : start + n].reshape(r.grid.rows, r.grid.cols),
                unsure=joint.unsure[0, start : start + n].reshape(r.grid.rows, r.grid.cols),
                quality=float(pitch * (0.5 + 0.5 * r.grid.regularity)),
            )
        )
        start += n
    placements = place(parts)
    joined = merge(parts, placements)
    rows, cols = joined.labels.shape
    px = square_pixels(rows, cols)
    pictures = [rectify(r.rgb, grid_corners(r.grid), px) for r in reads]
    del cut
    picture = compose(pictures, placements, joined, px)
    corners = even_corners(rows, cols, px)
    grouping = _grouping_of(joined, joint, groups)

    palette: list[EngineDPaletteEntry] = []
    for index, (row, col) in enumerate(grouping.representatives):
        x0, y0 = col * px, row * px
        box = np.array([x0, y0, x0 + px, y0 + px], dtype=np.float64)
        if grouping.colour_chart:
            colour, name = _lab_to_hex(grouping.fills[index]), f"Colour {index + 1}"
        else:
            colour, name = PLACEHOLDERS[index % len(PLACEHOLDERS)], f"Symbol {index + 1}"
        palette.append(
            EngineDPaletteEntry(
                code="",
                name=name,
                rgb_hex=colour,
                symbol_key=SYMBOLS[index].char,
                symbol_svg=_symbol_svg(picture, box),
            )
        )

    # A photo without a grid may be the key's page.
    keys = itertools.chain((photos[n] for n in skipped), more_keys)
    matched = _apply_key(picture, corners, side, grouping, palette, reads, keys)
    result = _result(joined, grouping, palette, matched, placements, skipped, reads, started)
    result.picture, result.corners = picture, corners
    return PartsResult(result, parts, placements, pictures, px, skipped)


def _apply_key(
    picture: NDArray[np.uint8],
    corners: NDArray[np.float64],
    side: int,
    grouping: Grouping,
    palette: list[EngineDPaletteEntry],
    reads: Sequence[_Read],
    more_keys: Iterable[NDArray[np.uint8]],
) -> int:
    """The key beside any photo's grid, then the other key pictures, matched against
    the joined chart's squares. Reading the key never stops the import."""
    groups = len(palette)
    try:
        cells = cut_cells_at(picture, corners, side)
        rows: list[KeyRow] = []
        matches: dict[int, KeyRow] = {}
        sources = [(r.rgb, r.grid) for r in reads]
        for rgb, grid in [*sources, *((key, None) for key in more_keys)]:
            if len(matches) == groups:
                break
            seen = {row.code for row in rows}
            rows += [row for row in read_key(rgb, grid) if row.code not in seen]
            matches = match_key(rows, cells, grouping)
    except (RuntimeError, ValueError, OSError, cv2.error):
        return 0
    for index, row in matches.items():
        entry = palette[index]
        entry.code, entry.name, entry.rgb_hex = row.code, row.name, row.hex
    return len(matches)


def _result(
    joined: Joined,
    grouping: Grouping,
    palette: list[EngineDPaletteEntry],
    matched: int,
    placements: Sequence[Placement],
    skipped: Sequence[int],
    reads: Sequence[_Read],
    started: float,
) -> EngineDResult:
    rows, cols = joined.labels.shape
    groups = len(palette)
    warnings = [
        DetectionWarning(
            code="detection.d_parts_summary",
            params={
                "photos": len(placements),
                "rows": rows,
                "columns": cols,
                "groups": groups,
            },
        )
    ]
    apart = sum(1 for p in placements if not p.joined)
    if len(placements) > 1 and apart:
        warnings.append(
            DetectionWarning(code="detection.d_parts_not_joined", params={"count": apart})
        )
    if skipped:
        warnings.append(
            DetectionWarning(
                code="detection.d_parts_no_grid",
                params={"photos": ", ".join(str(n + 1) for n in skipped)},
            )
        )
    if joined.disagree:
        warnings.append(
            DetectionWarning(code="detection.d_parts_disagree", params={"count": joined.disagree})
        )
    if matched:
        warnings.append(
            DetectionWarning(
                code="detection.d_key_read", params={"matched": matched, "groups": groups}
            )
        )
    if matched < groups:
        warnings.append(
            DetectionWarning(
                code="detection.d_colours_need_threads"
                if grouping.colour_chart
                else "detection.d_symbols_need_threads"
            )
        )
    unsure = np.flatnonzero(joined.unsure.ravel()).tolist()
    if unsure:
        warnings.append(DetectionWarning(code="detection.d_unsure", params={"count": len(unsure)}))
    regularity = min(r.grid.regularity for r in reads)
    covered = float((joined.part >= 0).mean())
    sure_share = 1 - len(unsure) / max(rows * cols, 1)
    confidence = round(float(np.clip(sure_share * covered * (0.5 + 0.5 * regularity), 0.0, 1.0)), 3)
    return EngineDResult(
        columns=cols,
        rows=rows,
        cells=joined.labels.ravel().tolist(),
        palette=palette,
        confidence=confidence,
        warnings=warnings,
        uncertain_cells=unsure,
        seconds=round(time.monotonic() - started, 2),
    )


def detect_parts(paths: Sequence[Path], key_photos: Sequence[Path] = ()) -> PartsResult | None:
    photos = [_load_picture(path) for path in paths]
    return detect_parts_images(photos, (_load_picture(path) for path in key_photos))


# ---- Saved with the import job, so a photo can be moved without reading them again.


def save(job_dir: Path, read: PartsResult) -> None:
    arrays: dict[str, NDArray[np.int64] | NDArray[np.bool_]] = {}
    for n, part in enumerate(read.parts):
        arrays[f"labels{n}"] = part.labels
        arrays[f"unsure{n}"] = part.unsure
        Image.fromarray(read.pictures[n]).save(job_dir / f"engine-d-part-{n + 1}.jpg", quality=92)
    np.savez_compressed(job_dir / PARTS_FILE, **arrays)  # type: ignore[arg-type]
    layout = {
        "px": read.px,
        "skipped": read.skipped,
        "parts": [
            {"row": p.row, "col": p.col, "joined": p.joined, "quality": part.quality}
            for p, part in zip(read.placements, read.parts, strict=True)
        ],
    }
    (job_dir / LAYOUT_FILE).write_text(json.dumps(layout))


@dataclass
class Saved:
    parts: list[Part]
    placements: list[Placement]
    px: int
    skipped: list[int]


def load(job_dir: Path) -> Saved | None:
    if not (job_dir / LAYOUT_FILE).exists() or not (job_dir / PARTS_FILE).exists():
        return None
    layout = json.loads((job_dir / LAYOUT_FILE).read_text())
    with np.load(job_dir / PARTS_FILE, allow_pickle=False) as arrays:
        parts = [
            Part(
                labels=arrays[f"labels{n}"],
                unsure=arrays[f"unsure{n}"],
                quality=float(entry["quality"]),
            )
            for n, entry in enumerate(layout["parts"])
        ]
    placements = [Placement(e["row"], e["col"], e["joined"]) for e in layout["parts"]]
    return Saved(parts, placements, int(layout["px"]), list(layout.get("skipped", [])))


def save_layout(job_dir: Path, saved: Saved) -> None:
    layout = json.loads((job_dir / LAYOUT_FILE).read_text())
    for entry, p in zip(layout["parts"], saved.placements, strict=True):
        entry.update(row=p.row, col=p.col, joined=p.joined)
    (job_dir / LAYOUT_FILE).write_text(json.dumps(layout))


def load_pictures(job_dir: Path, count: int) -> list[NDArray[np.uint8]]:
    out = []
    for n in range(count):
        with Image.open(job_dir / f"engine-d-part-{n + 1}.jpg") as image:
            out.append(np.asarray(image.convert("RGB"), dtype=np.uint8))
    return out


def normalised(placements: Sequence[Placement]) -> list[Placement]:
    """Moved so the topmost and leftmost photos start at square 0."""
    top = min(p.row for p in placements)
    left = min(p.col for p in placements)
    return [Placement(p.row - top, p.col - left, p.joined) for p in placements]
