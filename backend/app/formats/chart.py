"""StitchHaven: a chart in memory, independent of any file format (phase 0.3)."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.codec import decode_uint16_layer, empty_bitmap, encode_uint16_layer
from app.models import Grid, PaletteEntry, Pattern, Progress
from app.slots import SLOTS_PER_CELL

MAX_SIDE = 1000
DEFAULT_SYMBOLS = "▲●■◆★♥✚✖◼◀▶▼○□◇☆♡+x/\\=#%&@$?!ABCDEFGHJKLMNPQRSTUVWXYZabdefghkmnqrtuy0123456789"


class ChartError(ValueError):
    """The file can't be turned into a chart (message is for the user)."""


@dataclass
class Thread:
    code: str
    name: str
    rgb_hex: str  # "#RRGGBB"
    brand: str = "DMC"
    symbol: str = ""
    strands_full: int | None = 2
    strands_back: int | None = 1


@dataclass
class ChartData:
    """Palette indices are 1-based (0 = empty), like ``Grid.layer_full``."""

    width: int
    height: int
    name: str
    palette: list[Thread]
    full: list[int]
    half: list[int] | None = None
    half_dir: list[int] | None = None
    quarter: list[int] | None = None  # inherited unpositioned 1/4 layer
    slots: list[int] | None = None  # 4 per cell (TL, TR, BL, BR)
    backstitch: list[dict[str, float | int]] = field(default_factory=list)
    knots: list[dict[str, float | int]] = field(default_factory=list)
    fabric_count: int | None = None
    warnings: list[str] = field(default_factory=list)

    def check(self) -> None:
        if not (0 < self.width <= MAX_SIDE and 0 < self.height <= MAX_SIDE):
            raise ChartError(f"Chart size {self.width}×{self.height} is outside 1–{MAX_SIDE}.")
        cells = self.width * self.height
        n = len(self.palette)
        for label, layer, size in (
            ("full", self.full, cells),
            ("half", self.half, cells),
            ("half direction", self.half_dir, cells),
            ("quarter", self.quarter, cells),
            ("slots", self.slots, cells * SLOTS_PER_CELL),
        ):
            if layer is None:
                continue
            if len(layer) != size:
                raise ChartError(f"The {label} layer has the wrong size.")
            if label != "half direction" and any(v < 0 or v > n for v in layer):
                raise ChartError(f"The {label} layer uses a colour that isn't in the key.")
        for item in (*self.backstitch, *self.knots):
            if not 1 <= int(item["palette_index"]) <= n:
                raise ChartError("A backstitch or knot uses a colour that isn't in the key.")

    def assign_missing_symbols(self) -> None:
        used = {t.symbol for t in self.palette if t.symbol}
        free = (s for s in DEFAULT_SYMBOLS if s not in used)
        for thread in self.palette:
            if not thread.symbol:
                thread.symbol = next(free, "?")


def _nonzero(layer: list[int] | None) -> list[int] | None:
    return layer if layer is not None and any(layer) else None


def persist_chart(
    session: Session,
    chart: ChartData,
    *,
    source_filename: str | None = None,
    source_sha256: str | None = None,
) -> str:
    """Save a chart as a new pattern with empty progress; returns the pattern id."""
    chart.check()
    chart.assign_missing_symbols()
    now = datetime.now(UTC)
    pattern_id = uuid.uuid4().hex
    session.add(
        Pattern(
            id=pattern_id,
            owner_id=None,
            name=chart.name[:200] or "Chart",
            source_filename=source_filename,
            source_sha256=source_sha256,
            width=chart.width,
            height=chart.height,
            fabric_count=chart.fabric_count,
            created_at=now,
            updated_at=now,
            import_config_json=None,
            recipe_id=None,
            notes=None,
        )
    )
    half = _nonzero(chart.half)
    quarter = _nonzero(chart.quarter)
    slots = _nonzero(chart.slots)
    for position, thread in enumerate(chart.palette):
        index = position + 1
        session.add(
            PaletteEntry(
                id=uuid.uuid4().hex,
                pattern_id=pattern_id,
                index_in_grid=index,
                brand=thread.brand[:32],
                code=thread.code[:32],
                name=thread.name[:200],
                rgb_hex=thread.rgb_hex,
                symbol_key=thread.symbol[:8],
                symbol_svg=None,
                strands_full=thread.strands_full,
                strands_back=thread.strands_back,
                count_full=chart.full.count(index),
                count_half=half.count(index) if half else 0,
                count_quarter=(quarter.count(index) if quarter else 0)
                + (slots.count(index) if slots else 0),
                count_french=sum(1 for k in chart.knots if k["palette_index"] == index),
                count_beads=0,
                backstitch_length_cm=None,
            )
        )
    cells = chart.width * chart.height
    session.add(
        Grid(
            pattern_id=pattern_id,
            layer_full=encode_uint16_layer(chart.full),
            layer_half=encode_uint16_layer(half) if half else None,
            layer_quarter=encode_uint16_layer(quarter) if quarter else None,
            layer_half_dir=bytes(chart.half_dir) if half and chart.half_dir else None,
            layer_slots=encode_uint16_layer(slots) if slots else None,
            backstitch_json=json.dumps(chart.backstitch),
            french_knots_json=json.dumps(chart.knots),
            encoding="uint16le",
            version=1,
        )
    )
    session.add(
        Progress(
            pattern_id=pattern_id,
            bitmap=empty_bitmap(cells),
            version=1,
            stitched_count=0,
            updated_at=now,
        )
    )
    session.flush()
    return pattern_id


def load_chart(session: Session, pattern_id: str) -> ChartData | None:
    pattern = session.get(Pattern, pattern_id)
    if pattern is None or pattern.grid is None:
        return None
    grid = pattern.grid
    palette = [
        Thread(
            code=e.code,
            name=e.name,
            rgb_hex=e.rgb_hex,
            brand=e.brand,
            symbol=e.symbol_key,
            strands_full=e.strands_full,
            strands_back=e.strands_back,
        )
        for e in sorted(pattern.palette_entries, key=lambda e: e.index_in_grid)
    ]
    return ChartData(
        width=pattern.width,
        height=pattern.height,
        name=pattern.name,
        palette=palette,
        full=decode_uint16_layer(grid.layer_full),
        half=decode_uint16_layer(grid.layer_half) if grid.layer_half else None,
        half_dir=list(grid.layer_half_dir) if grid.layer_half_dir else None,
        quarter=decode_uint16_layer(grid.layer_quarter) if grid.layer_quarter else None,
        slots=decode_uint16_layer(grid.layer_slots) if grid.layer_slots else None,
        backstitch=json.loads(grid.backstitch_json or "[]"),
        knots=json.loads(grid.french_knots_json or "[]"),
        fabric_count=pattern.fabric_count,
    )
