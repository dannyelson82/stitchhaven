"""StitchHaven (ADR 0018): progress a new chart starts with, when its import carries
Pattern Keeper's (see `app/api/pk_import.py`)."""

from __future__ import annotations

import base64
import json
from typing import Any

from app.codec import empty_bitmap
from app.models import ProgressEvent

SOURCE = "import:pattern-keeper"


def initial_progress(
    result: dict[str, Any], cells: list[int], squares: int
) -> tuple[bytes, int, ProgressEvent | None]:
    """Progress for the new chart when the import carries Pattern Keeper's: the done
    squares that still have a stitch, and the event recording them. Empty otherwise."""
    saved = result.get("pattern_keeper")
    if not saved or saved.get("squares") != squares:
        return empty_bitmap(squares), 0, None
    bitmap = bytearray(base64.b64decode(saved["done"]))
    indices = []
    for index in range(squares):
        byte, bit = divmod(index, 8)
        if bitmap[byte] >> bit & 1:
            if cells[index] > 0:
                indices.append(index)
            else:
                bitmap[byte] &= ~(1 << bit)
    if not indices:
        return bytes(bitmap), 0, None
    event = ProgressEvent(
        ops_json=json.dumps([{"layer": "full", "index": i, "stitched": True} for i in indices]),
        version_after=2,
        source=SOURCE,
        counts_for_today=False,
    )
    return bytes(bitmap), len(indices), event
