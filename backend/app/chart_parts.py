"""StitchHaven: charts made of several files (phase 0.3, Addendum §2.7).

A big chart often comes as several PDFs (one per quarter), and stitch-alongs
send a new part every month. Each file is imported on its own (PDF wizard or
chart file), then *added* to the main chart at a column and row:

- the main chart grows if the part goes past its edge (max 1000 per side);
- squares already filled in the main chart are never changed, so existing
  progress stays exactly where it was; where the part disagrees with an
  existing square (pages that overlap), the main chart wins and the number
  of such squares is reported;
- threads are matched by brand and code, new ones are added to the key;
- backstitch and knots move with the part; the part's own progress comes too;
- each file is recorded in ``chart_sources`` (file, SHA-256, part number,
  area), and the separate part chart is then removed (it was only a step).

Grid and progress versions go up, so other devices reload the chart.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.codec import (
    bitmap_byte_length,
    count_set_bits,
    decode_uint16_layer,
    encode_uint16_layer,
    get_bit,
    set_bit,
)
from app.models import PaletteEntry, Pattern, Progress, ProgressEvent
from app.models_stitch import ChartSource
from app.slots import SLOTS_PER_CELL

MAX_SIDE = 1000


class PartError(ValueError):
    """The part can't be added; the text is shown to the user."""


@dataclass
class PartResult:
    part_number: int
    width: int
    height: int
    added_cells: int
    conflicts: int
    new_threads: int


def _layer(data: bytes | None, cells: int) -> list[int]:
    return decode_uint16_layer(data) if data else [0] * cells


def _bits(data: bytes | None, count: int) -> list[bool]:
    return [bool(data) and get_bit(data, i) for i in range(count)] if data else [False] * count


def _pack(bits: list[bool]) -> bytes:
    out = bytearray(bitmap_byte_length(len(bits)))
    for i, value in enumerate(bits):
        if value:
            set_bit(out, i, True)
    return bytes(out)


def _record_source(
    session: Session,
    target: Pattern,
    pattern: Pattern,
    number: int,
    area: tuple[int, int, int, int],
) -> None:
    x, y, w, h = area
    session.add(
        ChartSource(
            id=uuid.uuid4().hex,
            pattern_id=target.id,
            filename=(pattern.source_filename or pattern.name)[:255],
            sha256=pattern.source_sha256 or "",
            part_number=number,
            area_x=x,
            area_y=y,
            area_width=w,
            area_height=h,
        )
    )


def add_part(session: Session, target: Pattern, part: Pattern, x: int, y: int) -> PartResult:
    if target.id == part.id:
        raise PartError("A chart can't be added to itself.")
    if target.grid is None or part.grid is None:
        raise PartError("Both charts need a grid.")
    if x < 0 or y < 0:
        raise PartError("Column and row start at 0.")
    tw, th, pw, ph = target.width, target.height, part.width, part.height
    w, h = max(tw, x + pw), max(th, y + ph)
    if w > MAX_SIDE or h > MAX_SIDE:
        raise PartError(f"The combined chart would be {w}×{h}; the limit is {MAX_SIDE}.")

    # Record the main chart's own file as part 1 the first time.
    existing = session.execute(
        select(func.max(ChartSource.part_number)).where(ChartSource.pattern_id == target.id)
    ).scalar()
    if existing is None:
        _record_source(session, target, target, 1, (0, 0, tw, th))
        existing = 1
    number = int(existing) + 1

    # Threads: same brand and code share an entry; others are appended.
    entries = sorted(target.palette_entries, key=lambda e: e.index_in_grid)
    by_code = {(e.brand.lower(), e.code.lower()): e.index_in_grid for e in entries}
    next_index = max((e.index_in_grid for e in entries), default=0) + 1
    remap = {0: 0}
    new_threads = 0
    for entry in sorted(part.palette_entries, key=lambda e: e.index_in_grid):
        key = (entry.brand.lower(), entry.code.lower())
        if key not in by_code:
            by_code[key] = next_index
            session.add(
                PaletteEntry(
                    id=uuid.uuid4().hex,
                    pattern_id=target.id,
                    index_in_grid=next_index,
                    brand=entry.brand,
                    code=entry.code,
                    name=entry.name,
                    rgb_hex=entry.rgb_hex,
                    symbol_key=entry.symbol_key,
                    symbol_svg=entry.symbol_svg,
                    strands_full=entry.strands_full,
                    strands_back=entry.strands_back,
                    blend_brand=entry.blend_brand,
                    blend_code=entry.blend_code,
                    blend_strands=entry.blend_strands,
                )
            )
            next_index += 1
            new_threads += 1
        remap[entry.index_in_grid] = by_code[key]

    tg, pg = target.grid, part.grid
    tcells, pcells, cells = tw * th, pw * ph, w * h

    def grow(values: list[int], per: int) -> list[int]:
        out = [0] * (cells * per)
        for row in range(th):
            start = row * tw * per
            out[row * w * per : row * w * per + tw * per] = values[start : start + tw * per]
        return out

    full, part_full = grow(_layer(tg.layer_full, tcells), 1), _layer(pg.layer_full, pcells)
    half, part_half = grow(_layer(tg.layer_half, tcells), 1), _layer(pg.layer_half, pcells)
    quarter = grow(_layer(tg.layer_quarter, tcells), 1)
    part_quarter = _layer(pg.layer_quarter, pcells)
    half_dir = grow(list(tg.layer_half_dir or bytes(tcells)), 1)
    part_dir = list(pg.layer_half_dir or bytes(pcells))
    slots = grow(_layer(tg.layer_slots, tcells * SLOTS_PER_CELL), SLOTS_PER_CELL)
    part_slots = _layer(pg.layer_slots, pcells * SLOTS_PER_CELL)

    tp, pp = target.progress, part.progress
    done = grow([int(b) for b in _bits(tp.bitmap if tp else None, tcells)], 1)
    done_half = grow([int(b) for b in _bits(tp.bitmap_half if tp else None, tcells)], 1)
    done_quarter = grow([int(b) for b in _bits(tp.bitmap_quarter if tp else None, tcells)], 1)
    done_slots = grow(
        [int(b) for b in _bits(tp.bitmap_slots if tp else None, tcells * SLOTS_PER_CELL)],
        SLOTS_PER_CELL,
    )
    p_done = _bits(pp.bitmap if pp else None, pcells)
    p_half = _bits(pp.bitmap_half if pp else None, pcells)
    p_quarter = _bits(pp.bitmap_quarter if pp else None, pcells)
    p_slots = _bits(pp.bitmap_slots if pp else None, pcells * SLOTS_PER_CELL)

    added = conflicts = 0
    for row in range(ph):
        for col in range(pw):
            src = row * pw + col
            dst = (y + row) * w + (x + col)
            incoming = (
                part_full[src],
                part_half[src],
                part_quarter[src],
                part_dir[src],
                tuple(part_slots[src * 4 : src * 4 + 4]),
            )
            if not any(incoming[:4]) and not any(incoming[4]):
                continue
            mapped = (
                remap.get(part_full[src], 0),
                remap.get(part_half[src], 0),
                remap.get(part_quarter[src], 0),
                part_dir[src],
                tuple(remap.get(v, 0) for v in incoming[4]),
            )
            current = (
                full[dst],
                half[dst],
                quarter[dst],
                half_dir[dst],
                tuple(slots[dst * 4 : dst * 4 + 4]),
            )
            if any(current[:4]) or any(current[4]):
                if current != mapped:
                    conflicts += 1
                continue
            full[dst], half[dst], quarter[dst], half_dir[dst] = mapped[:4]
            slots[dst * 4 : dst * 4 + 4] = list(mapped[4])
            done[dst], done_half[dst], done_quarter[dst] = (
                int(p_done[src]),
                int(p_half[src]),
                int(p_quarter[src]),
            )
            done_slots[dst * 4 : dst * 4 + 4] = [int(b) for b in p_slots[src * 4 : src * 4 + 4]]
            added += 1

    def moved(items: list[dict[str, Any]], keys: tuple[str, ...]) -> list[dict[str, Any]]:
        out = []
        for item in items:
            copy = dict(item)
            for key in keys:
                copy[key] = copy[key] + (x if key.startswith("x") else y)
            copy["palette_index"] = remap.get(int(copy.get("palette_index", 0)), 0)
            out.append(copy)
        return out

    back = json.loads(tg.backstitch_json or "[]")
    knots = json.loads(tg.french_knots_json or "[]")
    part_back = moved(json.loads(pg.backstitch_json or "[]"), ("x1", "y1", "x2", "y2"))
    part_knots = moved(json.loads(pg.french_knots_json or "[]"), ("x", "y"))
    done_back = _bits(tp.bitmap_backstitch if tp else None, len(back)) + _bits(
        pp.bitmap_backstitch if pp else None, len(part_back)
    )
    done_knots = _bits(tp.bitmap_knots if tp else None, len(knots)) + _bits(
        pp.bitmap_knots if pp else None, len(part_knots)
    )

    target.width, target.height = w, h
    target.updated_at = datetime.now(UTC)
    tg.layer_full = encode_uint16_layer(full)
    tg.layer_half = encode_uint16_layer(half) if any(half) else None
    tg.layer_quarter = encode_uint16_layer(quarter) if any(quarter) else None
    tg.layer_half_dir = bytes(half_dir) if any(half_dir) else None
    tg.layer_slots = encode_uint16_layer(slots) if any(slots) else None
    tg.backstitch_json = json.dumps(back + part_back)
    tg.french_knots_json = json.dumps(knots + part_knots)
    tg.version += 1

    if tp is None:
        tp = Progress(pattern_id=target.id, version=0, stitched_count=0)
        session.add(tp)
    tp.bitmap = _pack([bool(v) for v in done])
    tp.bitmap_half = _pack([bool(v) for v in done_half]) if any(half) else None
    tp.bitmap_quarter = _pack([bool(v) for v in done_quarter]) if any(quarter) else None
    tp.bitmap_slots = _pack([bool(v) for v in done_slots]) if any(slots) else None
    tp.bitmap_backstitch = _pack(done_back) if done_back else None
    tp.bitmap_knots = _pack(done_knots) if done_knots else None
    tp.stitched_count = count_set_bits(tp.bitmap)
    tp.version += 1
    tp.updated_at = datetime.now(UTC)
    # last_row/last_col keep their meaning: rows and columns don't move.

    if w != tw:
        _renumber_history(session, target.id, tw, w)
    _record_source(session, target, part, number, (x, y, pw, ph))
    session.flush()
    # The part's own history refers to its old cell numbers: it is dropped
    # with the part chart (its marks are now in the main chart's progress).
    session.query(ProgressEvent).filter(ProgressEvent.pattern_id == part.id).delete()
    session.query(ChartSource).filter(ChartSource.pattern_id == part.id).delete()
    session.delete(part)
    session.flush()
    session.refresh(target)
    _recount(session, target)
    return PartResult(number, w, h, added, conflicts, new_threads)


def _renumber_history(session: Session, pattern_id: str, old_w: int, new_w: int) -> None:
    """Cell numbers in the stored history follow the wider chart, so statistics
    and other devices' catch-up still point at the same squares."""

    def cell(index: int) -> int:
        return (index // old_w) * new_w + index % old_w

    events = session.execute(
        select(ProgressEvent).where(ProgressEvent.pattern_id == pattern_id)
    ).scalars()
    for event in events:
        ops = json.loads(event.ops_json or "[]")
        for op in ops:
            layer, index = op.get("layer", "full"), int(op.get("index", 0))
            if layer in ("full", "half", "quarter"):
                op["index"] = cell(index)
            elif layer == "slot":
                op["index"] = (
                    cell(index // SLOTS_PER_CELL) * SLOTS_PER_CELL + index % SLOTS_PER_CELL
                )
        event.ops_json = json.dumps(ops)


def _recount(session: Session, pattern: Pattern) -> None:
    grid = pattern.grid
    assert grid is not None
    cells = pattern.width * pattern.height
    full = _layer(grid.layer_full, cells)
    half = _layer(grid.layer_half, cells)
    quarter = _layer(grid.layer_quarter, cells) + _layer(grid.layer_slots, cells * 4)
    knots = json.loads(grid.french_knots_json or "[]")
    for entry in pattern.palette_entries:
        i = entry.index_in_grid
        entry.count_full = full.count(i)
        entry.count_half = half.count(i)
        entry.count_quarter = quarter.count(i)
        entry.count_french = sum(1 for k in knots if k.get("palette_index") == i)
    session.flush()
