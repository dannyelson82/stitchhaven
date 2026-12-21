"""Reader for Pattern Keeper's progress export (``.pk_progress``, ADR 0017).

Measured on a real export from Pattern Keeper on Android (kept outside the repo, with
screenshots of the app's per-thread counts it was checked against): a MessagePack
document

    ["PatternKeeperAndroid", "chart_progress", 1,
     [2, "<chart uuid>", [], [<one entry per square>], {}, {}]]

with one entry per square of the chart, row by row from the top left:

- ``None``: never marked;
- ``[<timestamp>, true]``: done, marked at that time;
- ``[<timestamp>, false]``: marked, then unmarked again (not done).

The empty list and the two empty maps are left alone: with no sample that fills them
(probably partial stitches or parking) nothing is guessed; the reader says they're
there so the import can warn.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

import msgpack
import numpy as np
from numpy.typing import NDArray

APP = "PatternKeeperAndroid"
KIND = "chart_progress"


class PatternKeeperError(ValueError):
    """Not a Pattern Keeper progress file, or one laid out differently."""


@dataclass(frozen=True)
class PatternKeeperProgress:
    chart_id: str
    done: NDArray[np.bool_]
    """One value per square, row by row."""
    unmarked: int
    """Squares marked then unmarked again."""
    first_stitched: dt.datetime | None
    last_stitched: dt.datetime | None
    has_other_parts: bool
    """True when the parts not read yet aren't empty."""


def read_pk_progress(data: bytes) -> PatternKeeperProgress:
    try:
        root: Any = msgpack.unpackb(data, raw=False, timestamp=3, strict_map_key=False)
    except Exception as exc:
        raise PatternKeeperError("not a MessagePack document") from exc
    if not (isinstance(root, list) and len(root) >= 4 and root[0] == APP and root[1] == KIND):
        raise PatternKeeperError("not a Pattern Keeper chart progress file")
    body = root[3]
    if not (isinstance(body, list) and len(body) >= 4 and isinstance(body[3], list)):
        raise PatternKeeperError("unexpected layout")
    squares = body[3]
    if not squares:
        raise PatternKeeperError("no squares")

    done = np.zeros(len(squares), dtype=bool)
    unmarked = 0
    times: list[dt.datetime] = []
    for i, entry in enumerate(squares):
        if entry is None:
            continue
        if not (isinstance(entry, list) and len(entry) >= 2 and isinstance(entry[1], bool)):
            raise PatternKeeperError(f"unexpected entry for square {i}")
        if entry[1]:
            done[i] = True
            if isinstance(entry[0], dt.datetime):
                times.append(entry[0])
        else:
            unmarked += 1

    others = [part for part in body[4:]] + ([body[2]] if len(body) > 2 else [])
    return PatternKeeperProgress(
        chart_id=str(body[1]) if len(body) > 1 else "",
        done=done,
        unmarked=unmarked,
        first_stitched=min(times) if times else None,
        last_stitched=max(times) if times else None,
        has_other_parts=any(bool(part) for part in others),
    )
