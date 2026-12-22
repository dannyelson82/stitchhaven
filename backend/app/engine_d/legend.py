"""Read a chart's key in a photo or scan and match it to the grid's groups (§5.3
step 6, ADR 0022).

The key is the printed list beside or below the grid: a symbol (or a colour swatch),
then the thread number and usually its name. Text is read with RapidOCR (bundled,
offline). Each thread number found outside the grid is one key row; the mark just to
its left is that row's symbol. Key symbols are then paired with the grid's groups by
how they look (symbol charts) or by colour (colour charts), best pairs first.

Nothing here guesses a thread: a group gets a number only when a key row clearly
matches it, and the user checks every row in the wizard.
"""

from __future__ import annotations

import io
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image

from app.dmc_codes import find
from app.dmc_colors import display_hex
from app.engine_d.cells import Cells
from app.engine_d.classify import Grouping
from app.engine_d.grid import Grid
from app.threads import shipped

LOOK = 24
"""Symbols are compared as ink masks of this many pixels a side."""
MAX_SYMBOL_DIFFERENCE = 0.3
"""Most a key symbol and a group's symbol can differ (1 - correlation of their soft
ink pictures) and still pair."""
MAX_COLOUR_DIFFERENCE = 18.0
"""Most a key swatch and a group's colour can differ (CIELAB distance) and still pair."""
SWATCH_FROM_PAPER = 8.0
"""A key mark filled with a colour at least this far from the paper's is a swatch."""
SAME_SYMBOL = 0.06
"""A symbol this close to a key row's is the same one (true pairs score 0.00–0.04 on
test photos; neighbours 0.07 and up)."""
SYMBOL_MARGIN = 0.03
COLOUR_MARGIN = 5.0
"""How much better than the next best choice a pairing must be to be taken."""
SAME_HUE = 6.0
"""Most two colours' a/b (hue and strength) can differ to be one thread in light and shadow."""
_GLUED = re.compile(r"(?<![A-Za-z0-9])(B?\d{1,4})(?=[A-Za-z]{2})")
"""A thread number with its name stuck on ("310Black", "B5200Snow")."""
_FABRIC_WORDS = ("aida", "evenweave", "linen", "fabric", "count:", "on")
"""Words just before a fabric count ("Aida 14", "Fabric: 14")."""


def _fabric_count(tokens: list[str], index: int) -> bool:
    """StitchHaven: is the number at ``index`` a fabric count, not a thread number? The
    key page's size notes ("14 ct: 3.1 in", "16 Count, 18.41w", "Aida 14, Antique
    White") were read as DMC 14, 16 and 18 on 4 of 15 test charts."""
    after = tokens[index + 1].lower().strip(".,:;()") if index + 1 < len(tokens) else ""
    before = tokens[index - 1].lower().strip(".,;()") if index > 0 else ""
    return after in ("ct", "count", "counts") or before.rstrip(":") in _FABRIC_WORDS


RULER_SQUARES = 3
"""Text this close to the grid (in squares) is ruler numbers, not the key."""


@dataclass(frozen=True)
class KeyRow:
    code: str
    name: str
    hex: str
    box: tuple[int, int, int, int]
    """The symbol or swatch beside the number, in picture pixels."""
    look: NDArray[np.float64] | None
    """The symbol's ink, LOOK × LOOK, zero mean and unit length (None: no symbol)."""
    colour: NDArray[np.float64] | None
    """CIELAB colour of a swatch (None: plain symbol on paper)."""


@dataclass(frozen=True)
class LegendResult:
    rows: list[KeyRow]
    matches: dict[int, KeyRow]
    """Group index (0-based, as in the palette) → the key row it matched."""


_SPECIALTY_TOKEN = re.compile(r"^[ECSDG]\d{2,4}$")


def _dmc() -> dict[str, tuple[str, str]]:
    return {thread.code.upper(): (thread.code, thread.name) for thread in shipped("DMC")}


def _known(known: dict[str, tuple[str, str]], token: str) -> tuple[str, str] | None:
    """StitchHaven (ADR 0037): a stranded code as printed, or a specialty code ("E321")."""
    if token in known:
        return known[token]
    thread = find(token) if _SPECIALTY_TOKEN.match(token) else None
    if thread is None or thread.hex is None:  # never a colourless guess from a photo
        return None
    return thread.code, thread.name


def _hex_of(code: str) -> str:
    for thread in shipped("DMC"):
        if thread.code.upper() == code.upper():
            return thread.hex
    return display_hex(code)  # StitchHaven (ADR 0037): specialty threads, else grey


def _words(rgb: NDArray[np.uint8]) -> list[tuple[str, float, float, float, float]]:
    from app.progress_import.pk_threads import read_words

    buffer = io.BytesIO()
    Image.fromarray(rgb).save(buffer, format="PNG")
    return [(w.text, w.x0, w.y0, w.x1, w.y1) for w in read_words(buffer.getvalue())]


def _grid_box(grid: Grid) -> tuple[float, float, float, float]:
    corners = [grid.corner(r, c) for r in (0, grid.rows) for c in (0, grid.cols)]
    xs, ys = [p[0] for p in corners], [p[1] for p in corners]
    return min(xs), min(ys), max(xs), max(ys)


def _ink_look(darkness: NDArray[np.float64]) -> NDArray[np.float64] | None:
    """A symbol as a soft picture of its ink (``darkness``: 0 paper, higher = more
    ink), cut to the ink's own outline, padded square, scaled to LOOK × LOOK, blurred a
    little and normalised, so size, blur and stroke weight matter less than shape."""
    peak = float(np.max(darkness)) if darkness.size else 0.0
    if peak <= 0:
        return None
    ink = darkness / peak
    ys, xs = np.nonzero(ink > 0.5)
    if len(xs) < 4:
        return None
    top, bottom = int(np.min(ys)), int(np.max(ys)) + 1
    left, right = int(np.min(xs)), int(np.max(xs)) + 1
    crop = np.asarray(ink[top:bottom, left:right], dtype=np.float32)
    # Padded to a square, not stretched: ■, ▬ and ▮ differ only in their proportions.
    side = max(crop.shape)
    square = np.zeros((side, side), dtype=np.float32)
    y, x = (side - crop.shape[0]) // 2, (side - crop.shape[1]) // 2
    square[y : y + crop.shape[0], x : x + crop.shape[1]] = crop
    small = cv2.resize(square, (LOOK, LOOK), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (3, 3), 0.8).astype(np.float64)
    small -= small.mean()
    length = float(np.linalg.norm(small))
    if length == 0:
        return None
    return np.asarray(small / length)


def _without_frame(mark: NDArray[np.bool_]) -> NDArray[np.bool_] | None:
    """The ink with a box drawn round the symbol taken away (the box is a hollow part
    spanning nearly the whole mark), or None when there's no such box."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(
        mark.astype(np.uint8), connectivity=8
    )
    height, width = mark.shape
    for k in range(1, count):
        w, h = stats[k][cv2.CC_STAT_WIDTH], stats[k][cv2.CC_STAT_HEIGHT]
        hollow = stats[k][cv2.CC_STAT_AREA] < 0.4 * w * h
        if w >= 0.9 * width and h >= 0.9 * height and hollow:
            frame = cv2.dilate((labels == k).astype(np.uint8), np.ones((3, 3), np.uint8))
            inside = np.zeros_like(mark)
            inside[1:-1, 1:-1] = True
            return np.asarray(mark & ~frame.astype(bool) & inside, dtype=bool)
    return None


def _inside_frame(mark: NDArray[np.bool_]) -> tuple[int, int, int, int]:
    """Bounds (top, bottom, left, right) inside a box drawn round the symbol: thin,
    nearly solid lines at the edges are peeled off, never more than a sixth of a side,
    so a solid symbol touching its box survives."""
    height, width = mark.shape
    top, bottom, left, right = 0, height, 0, width
    for _ in range(max(height, width)):
        changed = False
        inner = mark[top:bottom, left:right]
        if inner.shape[0] < 3 or inner.shape[1] < 3:
            break
        if top < height // 6 and inner[0].mean() > 0.7:
            top, changed = top + 1, True
        if bottom > height - height // 6 and inner[-1].mean() > 0.7:
            bottom, changed = bottom - 1, True
        if left < width // 6 and inner[:, 0].mean() > 0.7:
            left, changed = left + 1, True
        if right > width - width // 6 and inner[:, -1].mean() > 0.7:
            right, changed = right - 1, True
        if not changed:
            break
    return top, bottom, left, right


def _symbol_beside(
    rgb: NDArray[np.uint8], lab: NDArray[Any], left_edge: float, y0: float, y1: float
) -> (
    tuple[tuple[int, int, int, int], NDArray[np.float64] | None, NDArray[np.float64] | None] | None
):
    """The mark just left of a key row's number: its box, its ink and (for a filled
    swatch) its colour."""
    height = y1 - y0
    cy = (y0 + y1) / 2
    top, bottom = max(0, int(cy - 0.9 * height)), min(rgb.shape[0], int(cy + 0.9 * height) + 1)
    left, right = max(0, int(left_edge - 6 * height)), max(0, int(left_edge - 0.1 * height))
    if right - left < 3 or bottom - top < 3:
        return None
    gray = cv2.cvtColor(rgb[top:bottom, left:right], cv2.COLOR_RGB2GRAY)
    paper = float(np.percentile(gray, 90))
    ink = (gray < paper - 40).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    middle = cy - top
    # Only marks on the number's own line: the rows above and below have theirs.
    parts = [
        stats[k]
        for k in range(1, count)
        if stats[k][cv2.CC_STAT_AREA] >= 0.02 * height * height
        and stats[k][cv2.CC_STAT_TOP]
        <= middle
        <= stats[k][cv2.CC_STAT_TOP] + stats[k][cv2.CC_STAT_HEIGHT]
    ]
    if not parts:
        return None
    nearest = max(parts, key=lambda s: s[cv2.CC_STAT_LEFT] + s[cv2.CC_STAT_WIDTH])
    x_lo = nearest[cv2.CC_STAT_LEFT] - 0.3 * height
    x_hi = nearest[cv2.CC_STAT_LEFT] + nearest[cv2.CC_STAT_WIDTH] + 0.3 * height
    joined = [
        s
        for s in parts
        if s[cv2.CC_STAT_LEFT] + s[cv2.CC_STAT_WIDTH] >= x_lo and s[cv2.CC_STAT_LEFT] <= x_hi
    ]
    bx0 = min(int(s[cv2.CC_STAT_LEFT]) for s in joined)
    by0 = min(int(s[cv2.CC_STAT_TOP]) for s in joined)
    bx1 = max(int(s[cv2.CC_STAT_LEFT] + s[cv2.CC_STAT_WIDTH]) for s in joined)
    by1 = max(int(s[cv2.CC_STAT_TOP] + s[cv2.CC_STAT_HEIGHT]) for s in joined)
    box = (left + bx0, top + by0, left + bx1, top + by1)
    region_lab = lab[top:bottom, left:right]
    paper_lab = np.median(region_lab[gray >= paper - 10].reshape(-1, 3), axis=0)
    # A filled swatch: inside its outline, mostly one colour that isn't the paper's.
    inset = max(1, round(0.12 * min(by1 - by0, bx1 - bx0)))
    swatch = region_lab[by0 + inset : by1 - inset, bx0 + inset : bx1 - inset]
    if swatch.size:
        colour = np.median(swatch.reshape(-1, 3), axis=0).astype(np.float64)
        distance = np.linalg.norm(swatch - colour[None, None, :], axis=2).astype(np.float64)
        uniform = float((distance < 15).mean()) > 0.5
        if uniform and float(np.linalg.norm(colour - paper_lab)) > SWATCH_FROM_PAPER:
            return box, _ink_look(np.where(distance > 25, distance, 0.0)), colour
    # A symbol on paper, maybe in a drawn box: the box isn't part of it.
    mark = ink[by0:by1, bx0:bx1].astype(bool)
    darkness = np.clip(paper - gray[by0:by1, bx0:bx1].astype(np.float64) - 20, 0, None)
    keep = _without_frame(mark)
    if keep is not None:
        near = cv2.dilate(keep.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
        return box, _ink_look(np.where(near, darkness, 0.0)), None
    t, b, lo, r = _inside_frame(mark)
    margin = max(1, round(0.04 * (b - t)))
    t, b, lo, r = t + margin, b - margin, lo + margin, r - margin
    if b - t < 2 or r - lo < 2:
        return None
    inner = gray[by0 + t : by0 + b, bx0 + lo : bx0 + r].astype(np.float64)
    return box, _ink_look(np.clip(paper - inner - 20, 0, None)), None


def _blank_grid(picture: NDArray[np.uint8], grid: Grid) -> None:
    """Reading the grid's own symbols as text is slow and useless: blank them out (and
    the rulers round the grid)."""
    gx0, gy0, gx1, gy1 = _grid_box(grid)
    reach = RULER_SQUARES * (gx1 - gx0) / max(grid.cols, 1)
    picture[
        max(0, int(gy0 - reach)) : int(gy1 + reach), max(0, int(gx0 - reach)) : int(gx1 + reach)
    ] = 255


def read_key(rgb: NDArray[np.uint8], grid: Grid | None) -> list[KeyRow]:
    """Every key row found outside the grid (``None``: a picture of the key alone): a
    known DMC number with its symbol."""
    blank = rgb.copy()
    if grid is None:
        from app.engine_d.grid import find_grid

        grid = find_grid(rgb)  # a page that is another part of the chart
    if grid is not None:
        _blank_grid(blank, grid)
    known = _dmc()
    lab = cv2.cvtColor(rgb.astype(np.float32) / 255.0, cv2.COLOR_RGB2LAB)
    rows: list[KeyRow] = []
    seen: set[str] = set()
    for text, x0, y0, x1, y1 in _words(blank):
        # "310Black": text read without a space still has the number at its start.
        spaced = _GLUED.sub(r"\1 ", text.replace("DMC", " ").replace("dmc", " "))
        tokens = spaced.split()
        index = next((i for i, t in enumerate(tokens) if _known(known, t.upper())), None)
        if index is None:
            continue
        if len(tokens[index]) <= 2 and index + 1 >= len(tokens):
            continue  # DMC 1-35 exist, but a lone short number is more likely a stray mark
        if _fabric_count(tokens, index):
            continue  # StitchHaven: "14 ct", "16 Count", "Aida 14" are fabric, not thread
        code, catalogue_name = _known(known, tokens[index].upper()) or ("", "")
        if code.upper() in seen:
            continue
        # Where the number starts inside the read text ("+ 310 Black" → after "+ ").
        start = text.find(tokens[index].split()[0])
        left_edge = x0 + (x1 - x0) * max(0, start) / max(len(text), 1)
        found = _symbol_beside(rgb, lab, left_edge, y0, y1)
        if found is None:
            continue
        box, look, colour = found
        seen.add(code.upper())
        rows.append(KeyRow(code, catalogue_name, _hex_of(code), box, look, colour))
    return rows if len(rows) >= 2 else []


SAMPLES = 25
"""Squares averaged for a group's symbol: one blurry square is a noisy sample."""


def _cell_look(
    crop: NDArray[np.float64], fill: NDArray[np.float64] | None
) -> NDArray[np.float64] | None:
    if fill is not None:
        distance = np.linalg.norm(crop - fill[None, None, :], axis=2)
        return _ink_look(np.where(distance > 25, distance, 0.0))
    lightness = crop[..., 0]
    paper = float(np.percentile(lightness, 90))
    return _ink_look(np.clip(paper - lightness - 8, 0, None))


def _group_looks(cells: Cells, grouping: Grouping) -> list[NDArray[np.float64] | None]:
    looks: list[NDArray[np.float64] | None] = []
    for index in range(len(grouping.representatives)):
        fill = np.asarray(grouping.fills[index], np.float64) if grouping.colour_chart else None
        members = np.argwhere((grouping.labels == index + 1) & ~grouping.unsure)
        if len(members) == 0:
            members = np.array([grouping.representatives[index]])
        step = max(1, len(members) // SAMPLES)
        samples = [
            _cell_look(cells.lab[r, c].astype(np.float64), fill)
            for r, c in members[::step][:SAMPLES]
        ]
        found = [look for look in samples if look is not None]
        if not found:
            looks.append(None)
            continue
        mean = np.mean(found, axis=0)
        length = float(np.linalg.norm(mean))
        looks.append(mean / length if length else None)
    return looks


def _difference(a: NDArray[np.float64] | None, b: NDArray[np.float64] | None) -> float:
    """1 - correlation, allowing a pixel's shift: 0 for the same shape, 1 for unrelated
    ones."""
    if a is None or b is None:
        return 1.0 if (a is None) != (b is None) else 0.0
    best = -1.0
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            shifted = np.roll(np.roll(b, dy, axis=0), dx, axis=1)
            best = max(best, float(np.sum(a * shifted)))
    return 1.0 - best


def match_key(rows: list[KeyRow], cells: Cells, grouping: Grouping) -> dict[int, KeyRow]:
    """Pair key rows with groups, best pairs first, each used once."""
    if not rows:
        return {}
    pairs: list[tuple[float, int, int]] = []
    if grouping.colour_chart:
        for g, fill in enumerate(grouping.fills):
            for k, row in enumerate(rows):
                if row.colour is not None:
                    distance = float(
                        np.linalg.norm(np.asarray(fill, dtype=np.float64) - row.colour)
                    )
                    if distance <= MAX_COLOUR_DIFFERENCE:
                        pairs.append((distance, g, k))
    else:
        looks = _group_looks(cells, grouping)
        for g, look in enumerate(looks):
            for k, row in enumerate(rows):
                difference = _difference(look, row.look)
                if difference <= MAX_SYMBOL_DIFFERENCE:
                    pairs.append((difference, g, k))
    margin = COLOUR_MARGIN if grouping.colour_chart else SYMBOL_MARGIN
    matches: dict[int, KeyRow] = {}
    used: set[int] = set()
    for score, g, k in sorted(pairs):
        if g in matches or k in used:
            continue
        # Only a clear winner: no other free key row suits this group nearly as well,
        # and no other free group suits this key row nearly as well. Otherwise both
        # stay empty for the user, rather than risk a wrong thread.
        rivals = [
            other
            for other, g2, k2 in pairs
            if (g2 == g and k2 != k and k2 not in used)
            or (k2 == k and g2 != g and g2 not in matches)
        ]
        if rivals and min(rivals) - score < margin:
            continue
        matches[g] = rows[k]
        used.add(k)
    # A thread the grouping split in two (part of it in shadow, say): a very close
    # match may share its key row.
    for score, g, k in sorted(pairs):
        if g in matches:
            continue
        if grouping.colour_chart:
            # Shadow changes how light a colour is, not its hue.
            colour = rows[k].colour
            assert colour is not None
            hue_shift = float(
                np.linalg.norm(np.asarray(grouping.fills[g][1:], np.float64) - colour[1:])
            )
            if hue_shift > SAME_HUE:
                continue
        elif score > SAME_SYMBOL:
            continue
        matches[g] = rows[k]
        used.add(k)
    # One group and one key row left over (a white thread on white paper, say): they
    # belong together.
    groups_left = [g for g in range(len(grouping.representatives)) if g not in matches]
    rows_left = [k for k in range(len(rows)) if k not in used]
    if len(groups_left) == 1 and len(rows_left) == 1:
        g, k = groups_left[0], rows_left[0]
        unmeasured = rows[k].colour is None if grouping.colour_chart else rows[k].look is None
        if unmeasured or any(pg == g and pk == k for _, pg, pk in pairs):
            matches[g] = rows[k]
    return matches


def read_legend(
    rgb: NDArray[np.uint8],
    grid: Grid,
    cells: Cells,
    grouping: Grouping,
    more_keys: Iterable[NDArray[np.uint8]] = (),
) -> LegendResult:
    """The key beside the grid, and if that doesn't name every group, ``more_keys``:
    pictures of the key alone (another page of a scan, another photo), read in turn
    until every group has its thread."""
    rows = read_key(rgb, grid)
    matches = match_key(rows, cells, grouping)
    for picture in more_keys:
        if len(matches) == len(grouping.representatives):
            break
        seen = {row.code for row in rows}
        rows += [row for row in read_key(picture, None) if row.code not in seen]
        matches = match_key(rows, cells, grouping)
    return LegendResult(rows=rows, matches=matches)
