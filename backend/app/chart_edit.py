"""StitchHaven: saving a hand-edited chart while keeping progress (phase 0.7, ADR 0012).

Rule (roadmap 0.7): squares that didn't change keep their progress; squares that changed
lose it, and the editor shows how many before saving. "Didn't change" means the same
thread (brand + number, and blend) in the same place, so reordering or adding colours
in the key costs nothing.

The cleared marks are written as one ordinary progress event (``source="edit"``, not
counted as today's stitching), so other devices catch up through the normal sync.
Backstitch lines and knots are matched by position and thread, since their order in
the list can change.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.codec import (
    bitmap_byte_length,
    count_set_bits,
    decode_uint16_layer,
    encode_uint16_layer,
    get_bit,
    set_bit,
)
from app.colour import hex_to_lab
from app.formats.chart import ChartData, Thread
from app.models import PaletteEntry, Pattern, ProgressEvent
from app.models_stitch import ParkingMark, UnpickFlag
from app.symbols import BY_CHAR, SymbolColour, clashes

ThreadKey = tuple[str, str, str, str]


@dataclass(frozen=True)
class EditThread:
    brand: str
    code: str
    name: str
    rgb_hex: str
    strands_full: int | None = None
    strands_back: int | None = None
    blend_brand: str | None = None
    blend_code: str | None = None
    blend_strands: int | None = None
    # A symbol chosen in the editor; None keeps the current one (or picks one).
    symbol: str | None = None

    @property
    def key(self) -> ThreadKey:
        return (self.brand, self.code, self.blend_brand or "", self.blend_code or "")


@dataclass(frozen=True)
class EditResult:
    changed_squares: int
    progress_lost: int
    # Thread codes of look-alike colours whose symbols share a shape (addendum §5).
    symbol_clashes: list[tuple[str, str]]
    symbols: list[str]


def _key(entry: PaletteEntry) -> ThreadKey:
    return (entry.brand, entry.code, entry.blend_brand or "", entry.blend_code or "")


def _identities(layer: Sequence[int], keys: Sequence[ThreadKey]) -> list[ThreadKey | None]:
    return [keys[v - 1] if 0 < v <= len(keys) else None for v in layer]


def _line_key(
    item: dict[str, float | int], keys: Sequence[ThreadKey], fields: Sequence[str]
) -> tuple[object, ...]:
    index = int(item["palette_index"])
    return (
        *(round(float(item[f]), 3) for f in fields),
        keys[index - 1] if 0 < index <= len(keys) else None,
    )


def apply_edit(
    session: Session,
    pattern: Pattern,
    palette: Sequence[EditThread],
    chart: ChartData,
    *,
    dry_run: bool,
) -> EditResult:
    """Check, count and (unless ``dry_run``) save an edited chart. ``chart`` carries the
    new layers; its palette is rebuilt from ``palette``."""
    grid = pattern.grid
    progress = pattern.progress
    assert grid is not None and progress is not None
    chart.palette = [Thread(t.code, t.name, t.rgb_hex, t.brand) for t in palette]
    chart.check()

    old_entries = sorted(pattern.palette_entries, key=lambda e: e.index_in_grid)
    old_keys = [_key(e) for e in old_entries]
    new_keys = [t.key for t in palette]
    cells = pattern.width * pattern.height

    old_full = _identities(decode_uint16_layer(grid.layer_full), old_keys)
    new_full = _identities(chart.full, new_keys)
    old_half_raw = decode_uint16_layer(grid.layer_half) if grid.layer_half else [0] * cells
    old_half = _identities(old_half_raw, old_keys)
    new_half = _identities(chart.half or [0] * cells, new_keys)
    old_dir = list(grid.layer_half_dir) if grid.layer_half_dir else [0] * cells
    new_dir = chart.half_dir or [0] * cells
    old_slots = _identities(
        decode_uint16_layer(grid.layer_slots) if grid.layer_slots else [0] * cells * 4, old_keys
    )
    new_slots = _identities(chart.slots or [0] * cells * 4, new_keys)

    changed_full = [i for i in range(cells) if old_full[i] != new_full[i]]
    changed_half = [
        i
        for i in range(cells)
        if old_half[i] != new_half[i] or (new_half[i] and old_dir[i] != new_dir[i])
    ]
    changed_slots = [i for i in range(cells * 4) if old_slots[i] != new_slots[i]]
    changed_cells = set(changed_full) | set(changed_half) | {i // 4 for i in changed_slots}

    # Progress bits that would be lost.
    ops: list[dict[str, object]] = []
    lost = 0
    for layer, attr, changed in (
        ("full", "bitmap", changed_full),
        ("half", "bitmap_half", changed_half),
        ("slot", "bitmap_slots", changed_slots),
    ):
        bitmap: bytes | None = getattr(progress, attr)
        if bitmap is None:
            continue
        for index in changed:
            if index < len(bitmap) * 8 and get_bit(bitmap, index):
                lost += 1
                ops.append({"layer": layer, "index": index, "stitched": False})

    old_back = json.loads(grid.backstitch_json or "[]")
    old_knots = json.loads(grid.french_knots_json or "[]")
    remapped: dict[str, bytearray] = {}
    for layer, attr, old_items, new_items, fields in (
        ("backstitch", "bitmap_backstitch", old_back, chart.backstitch, ("x1", "y1", "x2", "y2")),
        ("knot", "bitmap_knots", old_knots, chart.knots, ("x", "y")),
    ):
        bitmap = getattr(progress, attr)
        done = {
            _line_key(item, old_keys, fields)
            for index, item in enumerate(old_items)
            if bitmap is not None and index < len(bitmap) * 8 and get_bit(bitmap, index)
        }
        fresh = bytearray(bitmap_byte_length(len(new_items)))
        kept = set()
        for index, item in enumerate(new_items):
            key = _line_key(item, new_keys, fields)
            if key in done:
                set_bit(fresh, index, True)
                kept.add(key)
        lost += len(done - kept)
        remapped[attr] = fresh
        if old_items != new_items or len(done - kept):
            ops.extend(
                {"layer": layer, "index": index, "stitched": bool(get_bit(bytes(fresh), index))}
                for index in range(len(new_items))
            )

    # Symbols: the one chosen in the editor, else the thread's current one, else a free one.
    by_key = {_key(e): e for e in old_entries}
    symbols: list[str] = []
    for thread in palette:
        old = by_key.get(thread.key)
        wanted = [thread.symbol, old.symbol_key if old is not None else None]
        symbol = next((s for s in wanted if s and s not in symbols), None)
        if symbol is None:
            symbol = next(s for s in BY_CHAR if s not in symbols)
        symbols.append(symbol[:8])
    colours = [SymbolColour(lab=hex_to_lab(t.rgb_hex), count=0, key=t.code) for t in palette]
    pairs = [(palette[a].code, palette[b].code) for a, b in clashes(colours, symbols)]
    result = EditResult(
        changed_squares=len(changed_cells),
        progress_lost=lost,
        symbol_clashes=pairs,
        symbols=symbols,
    )
    if dry_run:
        return result

    # --- save -------------------------------------------------------------------------
    session.execute(delete(PaletteEntry).where(PaletteEntry.pattern_id == pattern.id))
    session.flush()
    half = chart.half if chart.half and any(chart.half) else None
    slots = chart.slots if chart.slots and any(chart.slots) else None
    for position, thread in enumerate(palette, start=1):
        old = by_key.get(thread.key)
        symbol = symbols[position - 1]
        session.add(
            PaletteEntry(
                id=uuid.uuid4().hex,
                pattern_id=pattern.id,
                index_in_grid=position,
                brand=thread.brand[:32],
                code=thread.code[:32],
                name=thread.name[:200],
                # Keep the stored colour: the app shows calibrated colours, which must
                # not be written back into the chart.
                rgb_hex=old.rgb_hex if old is not None else thread.rgb_hex,
                symbol_key=symbol[:8],
                symbol_svg=old.symbol_svg if old is not None else None,
                strands_full=thread.strands_full
                if thread.strands_full is not None
                else (old.strands_full if old else 2),
                strands_back=thread.strands_back
                if thread.strands_back is not None
                else (old.strands_back if old else 1),
                count_full=chart.full.count(position),
                count_half=half.count(position) if half else 0,
                count_quarter=slots.count(position) if slots else 0,
                count_french=sum(1 for k in chart.knots if int(k["palette_index"]) == position),
                count_beads=0,
                backstitch_length_cm=None,
                catalogue_id=old.catalogue_id if old is not None else None,
                blend_brand=thread.blend_brand,
                blend_code=thread.blend_code,
                blend_strands=thread.blend_strands,
            )
        )

    grid.layer_full = encode_uint16_layer(chart.full)
    grid.layer_half = encode_uint16_layer(half) if half else None
    grid.layer_half_dir = bytes(chart.half_dir) if half and chart.half_dir else None
    grid.layer_slots = encode_uint16_layer(slots) if slots else None
    grid.backstitch_json = json.dumps(chart.backstitch)
    grid.french_knots_json = json.dumps(chart.knots)
    grid.version = (grid.version or 1) + 1

    for attr, changed in (
        ("bitmap", changed_full),
        ("bitmap_half", changed_half),
        ("bitmap_slots", changed_slots),
    ):
        current: bytes | None = getattr(progress, attr)
        if current is None:
            continue
        if attr == "bitmap_half" and half is None:
            setattr(progress, attr, None)
            continue
        if attr == "bitmap_slots" and slots is None:
            setattr(progress, attr, None)
            continue
        bits = bytearray(current)
        for index in changed:
            if index < len(bits) * 8:
                set_bit(bits, index, False)
        setattr(progress, attr, bytes(bits))
    progress.bitmap_backstitch = bytes(remapped["bitmap_backstitch"]) if chart.backstitch else None
    progress.bitmap_knots = bytes(remapped["bitmap_knots"]) if chart.knots else None
    progress.stitched_count = count_set_bits(progress.bitmap)
    progress.version += 1
    session.add(
        ProgressEvent(
            pattern_id=pattern.id,
            ops_json=json.dumps(ops),
            version_after=progress.version,
            device=None,
            source="edit",
            counts_for_today=False,
        )
    )

    # Parked threads follow their colour; unpick flags stay only on unchanged squares.
    new_index = {key: i for i, key in enumerate(new_keys, start=1)}
    for mark in session.scalars(select(ParkingMark).where(ParkingMark.pattern_id == pattern.id)):
        old_index = mark.palette_index
        mark_key = old_keys[old_index - 1] if 0 < old_index <= len(old_keys) else None
        if mark_key is not None and mark_key in new_index:
            mark.palette_index = new_index[mark_key]
        else:
            session.delete(mark)
    changed_by_layer = {
        "full": set(changed_full),
        "half": set(changed_half),
        "slot": set(changed_slots),
    }
    for flag in session.scalars(select(UnpickFlag).where(UnpickFlag.pattern_id == pattern.id)):
        layer_changes = changed_by_layer.get(flag.layer)
        if layer_changes is None or flag.index in layer_changes:  # lines and knots may move
            session.delete(flag)
    pattern.updated_at = datetime.now(UTC)
    return result
