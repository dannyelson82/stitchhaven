"""Create mode quality report (addendum §4.2) and stitchability check (§4.1 stage 9).

Pure function of the grid; numbers are unit-tested in ``tests/test_create_quality.py``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
from numpy.typing import NDArray

from app.create.regions import Grid, components, lone_mask
from app.shopping import skeins_for, whole

RARE_UNDER = 30


@dataclass
class QualityReport:
    colours: int
    stitches: int
    lone_stitches: int
    lone_percent: float
    average_patch: float
    rare_colours: int
    thread_changes_per_row: float
    thread_changes: str  # low / medium / high
    skeins: int
    waste_percent: float
    busy_rows: int  # rows with many short colour runs
    scattered_colours: int  # colours used mostly in tiny spots
    grade: str  # very_easy / good / fair / challenging
    kept_spots: int = 0
    """StitchHaven (ADR 0025): lone stitches kept on purpose (eye highlights, small
    bright spots such as lights or snowflakes). Not in ``lone_stitches``: Fix confetti
    leaves them, so they would only make the report look worse than it is."""

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def _changes_per_row(grid: Grid) -> float:
    rows = []
    for row in grid:
        values = row[row != 0]
        rows.append(int(np.count_nonzero(values[1:] != values[:-1])) if values.size else 0)
    return float(np.mean(rows)) if rows else 0.0


def _busy_rows(grid: Grid) -> int:
    """Rows where runs of 1–2 stitches make up more than 30 % of the stitched squares."""
    busy = 0
    for row in grid:
        short = stitched = 0
        start = 0
        for i in range(1, len(row) + 1):
            if i == len(row) or row[i] != row[start]:
                length = i - start
                if row[start] != 0:
                    stitched += length
                    if length <= 2:
                        short += length
                start = i
        if stitched and short / stitched > 0.3:
            busy += 1
    return busy


def grade(lone_percent: float, average_patch: float, colours: int) -> str:
    if lone_percent < 0.5 and average_patch >= 30 and colours <= 12:
        return "very_easy"
    if lone_percent < 1 and average_patch >= 10:
        return "good"
    if lone_percent < 3:
        return "fair"
    return "challenging"


def report(
    grid: Grid,
    *,
    fabric_count: int = 14,
    over_two: bool = False,
    strands: int = 2,
    waste_percent: float = 20,
    kept: NDArray[np.bool_] | None = None,
) -> QualityReport:
    """``kept``: stitches protected on purpose; lone ones among them are counted in
    ``kept_spots`` instead of ``lone_stitches``."""
    stitched = int(np.count_nonzero(grid))
    counts = np.bincount(grid.ravel())[1:]
    used = counts[counts > 0]
    alone = lone_mask(grid)
    kept_spots = int((alone & kept).sum()) if kept is not None else 0
    lone = int(alone.sum()) - kept_spots
    labels, sizes = components(grid)
    scattered = 0
    for colour in (np.nonzero(counts)[0] + 1).tolist():
        patch_labels = np.unique(labels[grid == colour])
        if counts[colour - 1] >= 10 and counts[colour - 1] / len(patch_labels) < 2.5:
            scattered += 1
    lone_percent = round(100 * lone / stitched, 2) if stitched else 0.0
    average_patch = round(stitched / len(sizes), 1) if len(sizes) else 0.0
    changes = round(_changes_per_row(grid), 1)
    skeins = sum(
        whole(
            skeins_for(
                int(n),
                fabric_count=fabric_count,
                over_two=over_two,
                strands=strands,
                waste_percent=waste_percent,
            )
        )
        for n in used
    )
    return QualityReport(
        colours=int(len(used)),
        stitches=stitched,
        lone_stitches=lone,
        lone_percent=lone_percent,
        average_patch=average_patch,
        rare_colours=int(np.count_nonzero(used < RARE_UNDER)),
        thread_changes_per_row=changes,
        thread_changes="low" if changes < 3 else "medium" if changes < 8 else "high",
        skeins=int(skeins),
        waste_percent=waste_percent,
        busy_rows=_busy_rows(grid),
        scattered_colours=scattered,
        grade=grade(lone_percent, average_patch, int(len(used))),
        kept_spots=kept_spots,
    )
