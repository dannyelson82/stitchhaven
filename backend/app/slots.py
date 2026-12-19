"""StitchHaven: quarter-slot helpers (addendum §2.1, ADR 0004).

Each cell has 4 quarter slots, one per corner leg: 0 top-left, 1 top-right,
2 bottom-left, 3 bottom-right. ``Grid.layer_slots`` stores one palette index per
slot (uint16le, 4 per cell); ``Progress.bitmap_slots`` one bit per slot. A half
stitch keeps its colour in ``layer_half`` and its direction in ``layer_half_dir``.
A 3/4 stitch is a half plus one quarter slot in the same colour; petite stitches use
the slots too.
"""

from __future__ import annotations

TL, TR, BL, BR = 0, 1, 2, 3
SLOTS_PER_CELL = 4

HALF_NONE = 0
HALF_FORWARD = 1  # "/" bottom-left to top-right
HALF_BACKWARD = 2  # "\" top-left to bottom-right


def slot_index(cell: int, slot: int) -> int:
    if not 0 <= slot < SLOTS_PER_CELL:
        raise ValueError(f"slot must be 0-3, got {slot}")
    return cell * SLOTS_PER_CELL + slot


def half_covers(direction: int) -> tuple[int, int] | None:
    """The two corner slots a half stitch runs between (useful for drawing)."""
    if direction == HALF_FORWARD:
        return (BL, TR)
    if direction == HALF_BACKWARD:
        return (TL, BR)
    return None
