"""StitchHaven (ADR 0035): the tools an AI agent gets through ``/mcp``.

Every tool runs as the person whose API key the agent uses: it sees and changes only
their charts (the request's database session is scoped by ``require_user``). The tools
call the same functions as the web app's routes (Create, the editor's save), so the
checks, the "keep progress" rule and the audit log are the same.
"""

from __future__ import annotations

import base64
import io
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, UploadFile
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api import create as create_api
from app.api import edit as edit_api
from app.api import patterns as patterns_api
from app.auth.deps import Principal
from app.codec import decode_uint16_layer
from app.colour import lab_to_srgb_hex
from app.create.fabric_kinds import KINDS
from app.create.fabrics import fabric, fabrics
from app.exports.common import choose_symbols
from app.formats.chart import ChartData, ChartError, persist_chart
from app.formats.chart import Thread as ChartThread
from app.mcp import edits
from app.mcp.render import render
from app.models import Pattern
from app.symbol_memory import remembered
from app.threads import BRAND_FILES, shipped

PLAIN_FABRIC = "#f4efe4"
MAX_READ_CELLS = 40_000


class ToolError(Exception):
    """Shown to the agent as a failed tool call (``isError``)."""


@dataclass
class Context:
    session: Session
    principal: Principal


Content = list[dict[str, Any]]
Handler = Callable[[Context, dict[str, Any]], Content | Awaitable[Content]]


@dataclass
class Tool:
    name: str
    description: str
    schema: dict[str, Any]
    handler: Handler
    read_only: bool = False

    def listing(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.schema,
            "annotations": {"readOnlyHint": self.read_only, "destructiveHint": False},
        }


def text(value: Any) -> dict[str, Any]:
    body = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=1)
    return {"type": "text", "text": body}


def png(data: bytes) -> dict[str, Any]:
    return {"type": "image", "data": base64.b64encode(data).decode(), "mimeType": "image/png"}


def _http_message(error: HTTPException) -> str:
    detail = error.detail
    if isinstance(detail, dict):
        code = detail.get("code", "error")
        params = detail.get("params") or {}
        extra = "; ".join(f"{k}: {v}" for k, v in params.items())
        return f"{code}{' (' + extra + ')' if extra else ''}"
    return str(detail)


def run_safely(call: Callable[[], Any]) -> Any:
    """Turn the web routes' errors into messages for the agent."""
    try:
        return call()
    except HTTPException as error:
        raise ToolError(_http_message(error)) from error
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'input'}: {e['msg']}" for e in error.errors()
        )
        raise ToolError(f"Not valid: {problems}") from error
    except (edits.EditError, ChartError) as error:
        raise ToolError(str(error)) from error


# --- schemas --------------------------------------------------------------------------

ID = {"type": "string", "description": "The chart's id (from stitchhaven_list_charts)."}
DESIGN = {"type": "string", "description": "The design's id (from stitchhaven_create_from_image)."}
CROP = {
    "type": "object",
    "description": "Part of the picture to use, as shares of its width and height (0–1).",
    "properties": {
        "x": {"type": "number"},
        "y": {"type": "number"},
        "w": {"type": "number"},
        "h": {"type": "number"},
    },
}
REGION = {
    "x": {"type": "integer", "minimum": 0, "description": "Left square (0 = left edge)."},
    "y": {"type": "integer", "minimum": 0, "description": "Top square (0 = top edge)."},
    "width": {"type": "integer", "minimum": 1},
    "height": {"type": "integer", "minimum": 1},
}
COLOUR = {
    "description": 'A key number (3), a thread number ("310", "DMC 310", "Anchor 403"), or 0 '
    "for bare fabric.",
    "anyOf": [{"type": "integer", "minimum": 0}, {"type": "string"}],
}
SQUARES = {
    "type": "array",
    "items": {"type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 2},
    "description": "Squares as [x, y].",
}
OPERATION = {
    "type": "object",
    "required": ["op"],
    "properties": {
        "op": {"type": "string", "enum": list(edits.ALL_OPERATIONS)},
        "colour": COLOUR,
        "cells": SQUARES,
        "x": {"type": "integer"},
        "y": {"type": "integer"},
        "width": {"type": "integer"},
        "height": {"type": "integer"},
        "from": COLOUR,
        "to": COLOUR,
        "rows": {"type": "array", "items": {"type": "string"}},
        "direction": {"type": "string", "enum": ["/", "\\"]},
        "lines": {
            "description": 'Backstitch lines [x1, y1, x2, y2] between square corners, or "all" '
            "(remove_backstitch).",
            "anyOf": [
                {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
                {"type": "string", "enum": ["all"]},
            ],
        },
        "brand": {"type": "string", "enum": ["DMC", "Anchor"]},
        "code": {"type": "string"},
        "hex": {"type": "string", "description": "#RRGGBB: add the nearest thread."},
        "symbol": {"type": "string"},
        "replace_with": COLOUR,
    },
}

EDIT_HELP = """Operations, run in order (squares are [x, y] from the top left, from 0):
- paint {colour, cells}: full stitches on those squares (0 = clear them).
- rect {colour, x, y, width, height}: fill a box.
- fill {colour, x, y}: flood-fill the touching squares that share that square's colour.
- replace {from, to, x?, y?, width?, height?}: change one colour to another (whole chart, or
  inside a box).
- rows {x, y, rows}: write squares from text rows, one key number or "." (fabric) per
  square, separated by spaces, exactly like stitchhaven_read_cells gives them.
- half {colour, cells, direction "/" or "\\"}: half stitches (they replace a full stitch).
- backstitch {colour, lines [[x1, y1, x2, y2], ...]}: lines between square corners
  (0..width across, 0..height down; halves like 2.5 allowed).
- remove_backstitch {lines | "all"}.
- knots {colour, cells}: French knots in the middle of squares. remove_knots {cells | "all"}.
- add_thread {brand?, code | hex, symbol?}: add a thread to the key (hex picks the nearest).
- remove_thread {colour, replace_with?}: take a thread out; its squares become replace_with
  (default fabric) and the key numbers after it move up one.
- set_symbol {colour, symbol}: choose the symbol shown for a thread.
A colour must be in the key before it's used: add_thread first."""


# --- helpers --------------------------------------------------------------------------


def _pattern(ctx: Context, chart_id: Any) -> Pattern:
    pattern: Pattern = run_safely(lambda: patterns_api._get_pattern(ctx.session, str(chart_id)))
    if pattern.grid is None:
        raise ToolError("This chart has no grid.")
    return pattern


def _fabric_hex(pattern: Pattern) -> str:
    if pattern.fabric_lab_l is None or pattern.fabric_lab_a is None or pattern.fabric_lab_b is None:
        return PLAIN_FABRIC
    return lab_to_srgb_hex((pattern.fabric_lab_l, pattern.fabric_lab_a, pattern.fabric_lab_b))


def _chart(pattern: Pattern) -> edits.Chart:
    grid = pattern.grid
    assert grid is not None
    entries = sorted(pattern.palette_entries, key=lambda e: e.index_in_grid)
    return edits.Chart(
        width=pattern.width,
        height=pattern.height,
        palette=[
            edits.Thread(
                brand=e.brand,
                code=e.code,
                name=e.name,
                rgb_hex=e.rgb_hex,
                strands_full=e.strands_full,
                strands_back=e.strands_back,
                blend_brand=e.blend_brand,
                blend_code=e.blend_code,
                blend_strands=e.blend_strands,
            )
            for e in entries
        ],
        full=decode_uint16_layer(grid.layer_full),
        half=decode_uint16_layer(grid.layer_half) if grid.layer_half else None,
        half_dir=list(grid.layer_half_dir) if grid.layer_half_dir else None,
        slots=decode_uint16_layer(grid.layer_slots) if grid.layer_slots else None,
        backstitch=json.loads(grid.backstitch_json or "[]"),
        knots=json.loads(grid.french_knots_json or "[]"),
    )


def _region(chart: edits.Chart, args: dict[str, Any]) -> tuple[int, int, int, int]:
    x, y = int(args.get("x", 0)), int(args.get("y", 0))
    if not (0 <= x < chart.width and 0 <= y < chart.height):
        raise ToolError(f"({x}, {y}) is outside the chart ({chart.width} × {chart.height}).")
    w = min(int(args.get("width", chart.width - x)), chart.width - x)
    h = min(int(args.get("height", chart.height - y)), chart.height - y)
    if w < 1 or h < 1:
        raise ToolError("width and height must be at least 1.")
    return x, y, w, h


def _key(chart: edits.Chart, pattern: Pattern | None = None) -> list[dict[str, Any]]:
    symbols = {e.index_in_grid: e.symbol_key for e in pattern.palette_entries} if pattern else {}
    counts = [0] * (len(chart.palette) + 1)
    for value in chart.full:
        if 0 < value < len(counts):
            counts[value] += 1
    out = []
    for number, t in enumerate(chart.palette, start=1):
        item: dict[str, Any] = {
            "key": number,
            "thread": f"{t.brand} {t.code}",
            "name": t.name,
            "hex": t.rgb_hex,
            "full_stitches": counts[number],
        }
        if t.blend_code:
            item["blend"] = f"{t.blend_brand or t.brand} {t.blend_code}"
        if number - 1 in symbols:
            item["symbol"] = symbols[number - 1]
        out.append(item)
    return out


# --- reading --------------------------------------------------------------------------


def list_charts(ctx: Context, _args: dict[str, Any]) -> Content:
    rows = patterns_api.list_patterns(ctx.session)
    return [
        text(
            [
                {
                    "id": p.id,
                    "name": p.name,
                    "size": f"{p.width} × {p.height}",
                    "colours": p.palette_count,
                    "stitched_percent": p.percent,
                    "shared_by": p.shared_by,
                }
                for p in rows
            ]
        )
    ]


def get_chart(ctx: Context, args: dict[str, Any]) -> Content:
    pattern = _pattern(ctx, args.get("chart_id"))
    chart = _chart(pattern)
    progress = pattern.progress
    cells = pattern.width * pattern.height
    stitchable = sum(1 for v in chart.full if v)
    info = {
        "id": pattern.id,
        "name": pattern.name,
        "width": pattern.width,
        "height": pattern.height,
        "fabric": {
            "name": pattern.fabric_name,
            "type": pattern.fabric_type,
            "count": pattern.fabric_count,
            "over_two": pattern.fabric_over_two,
            "hex": _fabric_hex(pattern),
        },
        "full_stitches": stitchable,
        "half_stitches": sum(1 for v in chart.half or [] if v),
        "backstitch_lines": len(chart.backstitch),
        "knots": len(chart.knots),
        "stitched": progress.stitched_count if progress else 0,
        "stitched_percent": round(100 * (progress.stitched_count if progress else 0) / cells)
        if cells
        else 0,
        "key": _key(chart, pattern),
    }
    return [text(info)]


def view_chart(ctx: Context, args: dict[str, Any]) -> Content:
    pattern = _pattern(ctx, args.get("chart_id"))
    chart = _chart(pattern)
    x, y, w, h = _region(chart, args)
    image = render(chart, _fabric_hex(pattern), x, y, w, h, grid=bool(args.get("grid", True)))
    return [text(f"Squares {x}–{x + w - 1} across, {y}–{y + h - 1} down."), png(image)]


def read_cells(ctx: Context, args: dict[str, Any]) -> Content:
    pattern = _pattern(ctx, args.get("chart_id"))
    chart = _chart(pattern)
    x, y, w, h = _region(chart, args)
    if w * h > MAX_READ_CELLS:
        raise ToolError(f"At most {MAX_READ_CELLS} squares at a time: read a smaller box.")
    rows = edits.cells_text(chart, x, y, w, h)
    head = (
        f"Squares from ({x}, {y}), {w} across and {h} down. One row per line; each value is "
        "a key number (see stitchhaven_get_chart) or '.' for fabric."
    )
    return [text(head + "\n" + "\n".join(rows))]


def find_threads(_ctx: Context, args: dict[str, Any]) -> Content:
    brand = str(args.get("brand", "DMC"))
    limit = max(1, min(20, int(args.get("limit", 5))))
    if args.get("hex"):
        found = run_safely(lambda: edits.nearest_threads(str(args["hex"]), brand, limit))
        return [
            text(
                [
                    {
                        "thread": f"{t.brand} {t.code}",
                        "name": t.name,
                        "hex": t.hex,
                        "delta_e": round(d, 1),
                    }
                    for t, d in found
                ]
            )
        ]
    query = str(args.get("query", "")).strip().lower()
    if not query:
        raise ToolError("Give a colour (hex) or words to search for (query).")
    if brand not in BRAND_FILES:
        raise ToolError(f"Brand is one of {', '.join(BRAND_FILES)}.")
    hits = [
        {"thread": f"{t.brand} {t.code}", "name": t.name, "hex": t.hex}
        for t in shipped(brand)
        if query == t.code.lower() or query in t.name.lower()
    ]
    return [text(hits[: limit * 4] or "No thread matches.")]


def chart_activity(ctx: Context, args: dict[str, Any]) -> Content:
    pattern = _pattern(ctx, args.get("chart_id"))
    out = run_safely(lambda: patterns_api.get_activity(pattern.id, ctx.session))
    return [text(out.model_dump())]


def import_status(ctx: Context, _args: dict[str, Any]) -> Content:
    from app.api import watch_folder as watch_api
    from app.config import get_settings

    out = run_safely(lambda: watch_api.state(ctx.session, get_settings(), ctx.principal))
    return [text(out.model_dump(mode="json"))]


# --- editing --------------------------------------------------------------------------


def edit_chart(ctx: Context, args: dict[str, Any]) -> Content:
    pattern = _pattern(ctx, args.get("chart_id"))
    operations = args.get("operations")
    if not isinstance(operations, list) or not operations:
        raise ToolError("operations must be a list (see the tool's description).")
    chart = _chart(pattern)
    done = run_safely(lambda: edits.apply(chart, operations))
    if not chart.palette:
        raise ToolError("A chart needs at least one thread.")

    def body(dry_run: bool) -> edit_api.ChartEditIn:
        return edit_api.ChartEditIn(
            palette=[
                edit_api.EditThreadIn(
                    brand=t.brand,
                    code=t.code,
                    name=t.name,
                    rgb_hex=t.rgb_hex,
                    strands_full=t.strands_full,
                    strands_back=t.strands_back,
                    blend_brand=t.blend_brand,
                    blend_code=t.blend_code,
                    blend_strands=t.blend_strands,
                    symbol=t.symbol,
                )
                for t in chart.palette
            ],
            full=chart.full,
            half=chart.half,
            half_dir=chart.half_dir,
            slots=chart.slots,
            backstitch=[edit_api.LineIn(**line) for line in chart.backstitch],  # type: ignore[arg-type]
            knots=[edit_api.KnotIn(**knot) for knot in chart.knots],  # type: ignore[arg-type]
            dry_run=dry_run,
        )

    def save(dry_run: bool) -> edit_api.ChartEditOut:
        result: edit_api.ChartEditOut = run_safely(
            lambda: edit_api.save_edit(pattern.id, body(dry_run), ctx.session, ctx.principal)
        )
        return result

    check = save(True)
    report: dict[str, Any] = {
        "done": done,
        "changed_squares": check.changed_squares,
        "progress_lost": check.progress_lost,
    }
    if bool(args.get("dry_run", False)):
        report["saved"] = False
        return [text(report)]
    if check.progress_lost and not bool(args.get("allow_progress_loss", False)):
        report["saved"] = False
        report["why"] = (
            f"{check.progress_lost} squares that are already stitched would lose their marks. "
            "Nothing was saved. Ask the person first; to go ahead, repeat with "
            "allow_progress_loss true."
        )
        return [text(report)]
    result = save(False)
    report["saved"] = result.saved
    if result.symbol_clashes:
        report["symbol_clashes"] = result.symbol_clashes
    ctx.session.expire_all()
    report["key"] = _key(_chart(_pattern(ctx, pattern.id)))
    return [text(report)]


def new_chart(ctx: Context, args: dict[str, Any]) -> Content:
    name = str(args.get("name") or "New chart")[:200]
    width, height = int(args.get("width", 0)), int(args.get("height", 0))
    lo, hi = create_api.MIN_SIDE, create_api.MAX_SIDE
    if not (1 <= width <= hi and 1 <= height <= hi):
        raise ToolError(f"width and height are 1–{hi} squares (Create makes {lo}–{hi}).")
    codes = args.get("threads") or ["DMC 310"]
    palette: list[ChartThread] = []
    for ref in codes:
        brand, code = edits._split(str(ref))
        try:
            found = edits._thread_from_catalogue(brand or "DMC", code)
        except edits.EditError as error:
            raise ToolError(str(error)) from error
        palette.append(
            ChartThread(code=found.code, name=found.name, rgb_hex=found.rgb_hex, brand=found.brand)
        )
    count = int(args.get("fabric_count", 14))
    chart = ChartData(
        width=width,
        height=height,
        name=name,
        palette=palette,
        full=[0] * (width * height),
        fabric_count=count,
    )
    for thread, symbol in zip(
        chart.palette,
        choose_symbols(chart, remembered(ctx.session, ctx.principal.user_id)),
        strict=True,
    ):
        thread.symbol = symbol
    pattern_id = run_safely(
        lambda: persist_chart(ctx.session, chart, source_filename=f"{name} (agent)")
    )
    pattern = ctx.session.get(Pattern, pattern_id)
    chosen = fabric(str(args.get("fabric_id", ""))) or fabrics()[1]
    if pattern is not None:
        pattern.fabric_type = chosen.type
        pattern.fabric_name = chosen.name
        pattern.fabric_lab_l, pattern.fabric_lab_a, pattern.fabric_lab_b = chosen.lab
    ctx.session.commit()
    return [
        text(
            {
                "chart_id": pattern_id,
                "width": width,
                "height": height,
                "key": [
                    {"key": n, "thread": f"{t.brand} {t.code}", "name": t.name}
                    for n, t in enumerate(palette, 1)
                ],
            }
        )
    ]


# --- Create (a chart from a picture) --------------------------------------------------


async def create_from_image(ctx: Context, args: dict[str, Any]) -> Content:
    raw = str(args.get("image_base64", ""))
    if "," in raw[:100] and raw.startswith("data:"):
        raw = raw.split(",", 1)[1]
    try:
        data = base64.b64decode(raw, validate=False)
    except ValueError as error:
        raise ToolError("image_base64 isn't base64.") from error
    if not data:
        raise ToolError("Give the picture as image_base64.")
    upload = UploadFile(io.BytesIO(data), filename=str(args.get("filename") or "picture.jpg"))
    try:
        design = await create_api.create_design(
            upload, ctx.session, ctx.principal, name=args.get("name")
        )
    except HTTPException as error:
        raise ToolError(_http_message(error)) from error
    return [
        text(
            {
                "design_id": design.id,
                "name": design.name,
                "picture": f"{design.image_width} × {design.image_height} pixels",
                "next": "stitchhaven_suggest_fabrics (size and fabric), then "
                "stitchhaven_make_versions.",
            }
        )
    ]


def find_subject(ctx: Context, args: dict[str, Any]) -> Content:
    found = run_safely(lambda: create_api.find_subject(str(args.get("design_id")), ctx.session))
    return [text(found.model_dump())]


def list_fabrics(_ctx: Context, _args: dict[str, Any]) -> Content:
    return [
        text(
            {
                "fabric_colours": [
                    {"fabric_id": f.id, "name": f.name, "type": f.type, "hex": f.hex}
                    for f in fabrics()
                ],
                "fabric_kinds": [
                    {
                        "fabric_kind": k.id,
                        "name": k.name,
                        "counts": list(k.counts),
                        "over_two": k.over_two,
                    }
                    for k in KINDS
                ],
            }
        )
    ]


def suggest_fabrics(ctx: Context, args: dict[str, Any]) -> Content:
    design_id = str(args.get("design_id"))
    size = run_safely(
        lambda: create_api.SizeIn(**{k: args[k] for k in ("crop", "width", "height") if k in args})
    )
    out = run_safely(lambda: create_api.suggest_fabrics(design_id, size, ctx.session))
    return [text(out.model_dump())]


def _version_picture(version: create_api.VersionOut, fabric_hex: str) -> bytes:
    chart = edits.Chart(
        width=version.width,
        height=version.height,
        palette=[edits.Thread("DMC", c.code, c.name, c.hex) for c in version.palette],
        full=decode_uint16_layer(base64.b64decode(version.grid)),
        backstitch=[
            {"x1": a, "y1": b, "x2": c, "y2": d, "palette_index": version.backstitch_colour}
            for a, b, c, d in version.backstitch
        ]
        if version.backstitch_colour
        else [],
    )
    return render(chart, fabric_hex, grid=False)


def _version_summary(version: create_api.VersionOut) -> dict[str, Any]:
    return {
        "version_id": version.id,
        "preset": version.preset,
        "size": f"{version.width} × {version.height}",
        "finished_inches": version.finished_inches,
        "colours": [f"DMC {c.code} {c.name} ({c.count})" for c in version.palette],
        "report": version.report,
        "faces": version.faces,
        "text_lines": version.text_lines,
        "text_readable_width": version.text_readable_width,
        "backstitch_lines": len(version.backstitch),
    }


VERSION_FIELDS = (
    "crop",
    "width",
    "height",
    "fabric_id",
    "count",
    "over_two",
    "fabric_kind",
    "remove_background",
    "max_colours",
    "outlines",
    "presets",
)


def make_versions(ctx: Context, args: dict[str, Any]) -> Content:
    design_id = str(args.get("design_id"))
    body = run_safely(
        lambda: create_api.VersionsIn(**{k: args[k] for k in VERSION_FIELDS if k in args})
    )
    versions = run_safely(
        lambda: create_api.make_versions(design_id, body, ctx.session, ctx.principal)
    )
    chosen = fabric(body.fabric_id)
    fabric_hex = chosen.hex if chosen else PLAIN_FABRIC
    out: Content = []
    for version in versions:
        out.append(text(_version_summary(version)))
        out.append(png(_version_picture(version, fabric_hex)))
    out.append(
        text(
            "Pick one with stitchhaven_start_chart (it becomes a chart you can edit), or "
            "tidy one first with stitchhaven_fix_confetti."
        )
    )
    return out


def fix_confetti(ctx: Context, args: dict[str, Any]) -> Content:
    design_id, version_id = str(args.get("design_id")), str(args.get("version_id"))
    version = run_safely(
        lambda: create_api.fix_version(design_id, version_id, ctx.session, ctx.principal)
    )
    return [text(_version_summary(version)), png(_version_picture(version, PLAIN_FABRIC))]


def start_chart(ctx: Context, args: dict[str, Any]) -> Content:
    design_id, version_id = str(args.get("design_id")), str(args.get("version_id"))
    body = run_safely(lambda: create_api.StartIn(name=args.get("name")))
    out = run_safely(
        lambda: create_api.start_version(design_id, version_id, body, ctx.session, ctx.principal)
    )
    return [
        text(
            {
                "chart_id": out.pattern_id,
                "next": "It's in the person's library now. Look at it with "
                "stitchhaven_view_chart and change it with stitchhaven_edit_chart.",
            }
        )
    ]


def _obj(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return schema


TOOLS = [
    Tool(
        "stitchhaven_list_charts",
        "Your charts: id, name, size, number of colours and how much is stitched.",
        _obj({}),
        list_charts,
        read_only=True,
    ),
    Tool(
        "stitchhaven_get_chart",
        "One chart: size, fabric, progress, and the key (each thread's key number, thread "
        "number, colour and how many full stitches use it).",
        _obj({"chart_id": ID}, ["chart_id"]),
        get_chart,
        read_only=True,
    ),
    Tool(
        "stitchhaven_view_chart",
        "A picture (PNG) of the chart or part of it, one square per stitch, with grid lines "
        "and square numbers every 10 when zoomed in. Use x, y, width, height to zoom.",
        _obj(
            {"chart_id": ID, **REGION, "grid": {"type": "boolean", "default": True}}, ["chart_id"]
        ),
        view_chart,
        read_only=True,
    ),
    Tool(
        "stitchhaven_chart_activity",
        "Stitching stats for a chart: stitches per day over the last 7 days and recent sessions.",
        _obj({"chart_id": ID}, ["chart_id"]),
        chart_activity,
        read_only=True,
    ),
    Tool(
        "stitchhaven_import_status",
        "Charts waiting in the watch folder to be checked and imported.",
        _obj({}),
        import_status,
        read_only=True,
    ),
    Tool(
        "stitchhaven_read_cells",
        "The exact squares of a box as text rows (key numbers, '.' for fabric), up to "
        f"{MAX_READ_CELLS} squares. Change them and write them back with the 'rows' edit.",
        _obj({"chart_id": ID, **REGION}, ["chart_id"]),
        read_cells,
        read_only=True,
    ),
    Tool(
        "stitchhaven_find_threads",
        "Find threads by colour (hex: the nearest ones, with their ΔE) or by number or name "
        "(query).",
        _obj(
            {
                "hex": {"type": "string"},
                "query": {"type": "string"},
                "brand": {"type": "string", "enum": ["DMC", "Anchor"], "default": "DMC"},
                "limit": {"type": "integer", "default": 5},
            }
        ),
        find_threads,
        read_only=True,
    ),
    Tool(
        "stitchhaven_edit_chart",
        "Change a chart, like the editor: stitches, half stitches, backstitch, knots and the "
        "key. All operations are saved together. Squares that don't change keep their "
        "progress; if stitched squares would lose their marks, nothing is saved unless "
        "allow_progress_loss is true (ask the person first). dry_run only counts.\n\n" + EDIT_HELP,
        _obj(
            {
                "chart_id": ID,
                "operations": {"type": "array", "items": OPERATION, "minItems": 1},
                "dry_run": {"type": "boolean", "default": False},
                "allow_progress_loss": {"type": "boolean", "default": False},
            },
            ["chart_id", "operations"],
        ),
        edit_chart,
    ),
    Tool(
        "stitchhaven_new_chart",
        "Start an empty chart (all fabric) to draw on with stitchhaven_edit_chart.",
        _obj(
            {
                "name": {"type": "string"},
                "width": {"type": "integer", "minimum": 1, "maximum": create_api.MAX_SIDE},
                "height": {"type": "integer", "minimum": 1, "maximum": create_api.MAX_SIDE},
                "threads": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": 'Threads for the key, like ["DMC 310", "DMC 666"].',
                },
                "fabric_id": {"type": "string", "description": "From stitchhaven_list_fabrics."},
                "fabric_count": {"type": "integer", "default": 14},
            },
            ["width", "height"],
        ),
        new_chart,
    ),
    Tool(
        "stitchhaven_create_from_image",
        "Create, step 1: give a picture (JPEG, PNG, WebP, HEIC as base64). Returns a "
        "design id. Then stitchhaven_suggest_fabrics, stitchhaven_make_versions and "
        "stitchhaven_start_chart, like the Create screen.",
        _obj(
            {
                "image_base64": {"type": "string"},
                "filename": {"type": "string"},
                "name": {"type": "string", "description": "The chart's name."},
            },
            ["image_base64"],
        ),
        create_from_image,
    ),
    Tool(
        "stitchhaven_find_subject",
        "Create: find the main subject of the picture; returns a crop to use.",
        _obj({"design_id": DESIGN}, ["design_id"]),
        find_subject,
        read_only=True,
    ),
    Tool(
        "stitchhaven_list_fabrics",
        "Fabric colours (fabric_id) and kinds of fabric with the counts sold for each.",
        _obj({}),
        list_fabrics,
        read_only=True,
    ),
    Tool(
        "stitchhaven_suggest_fabrics",
        "Create, step 2: the chart size for a width (height follows the picture unless "
        "given) and the fabric colours that suit the picture best.",
        _obj(
            {
                "design_id": DESIGN,
                "crop": CROP,
                "width": {
                    "type": "integer",
                    "minimum": create_api.MIN_SIDE,
                    "maximum": create_api.MAX_SIDE,
                },
                "height": {
                    "type": "integer",
                    "minimum": create_api.MIN_SIDE,
                    "maximum": create_api.MAX_SIDE,
                },
            },
            ["design_id"],
        ),
        suggest_fabrics,
        read_only=True,
    ),
    Tool(
        "stitchhaven_make_versions",
        "Create, step 3: make the versions (Beginner, Classic, Detailed) and get a picture "
        "and a quality report for each. Big charts take a few minutes.",
        _obj(
            {
                "design_id": DESIGN,
                "crop": CROP,
                "width": {
                    "type": "integer",
                    "minimum": create_api.MIN_SIDE,
                    "maximum": create_api.MAX_SIDE,
                },
                "height": {
                    "type": "integer",
                    "minimum": create_api.MIN_SIDE,
                    "maximum": create_api.MAX_SIDE,
                },
                "fabric_id": {"type": "string", "default": "antique-white-aida"},
                "fabric_kind": {"type": "string"},
                "count": {"type": "integer", "default": 14},
                "over_two": {"type": "boolean", "default": False},
                "remove_background": {"type": "boolean", "default": False},
                "max_colours": {
                    "type": "integer",
                    "minimum": create_api.MIN_COLOURS,
                    "maximum": create_api.MAX_COLOURS,
                },
                "outlines": {
                    "type": "boolean",
                    "default": False,
                    "description": "Backstitch the outlines.",
                },
                "presets": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["beginner", "classic", "detailed"]},
                },
            },
            ["design_id"],
        ),
        make_versions,
    ),
    Tool(
        "stitchhaven_fix_confetti",
        "Create: tidy a version by merging lone stitches into the colour around them. "
        "Returns a new version.",
        _obj({"design_id": DESIGN, "version_id": {"type": "string"}}, ["design_id", "version_id"]),
        fix_confetti,
    ),
    Tool(
        "stitchhaven_start_chart",
        "Create, last step: turn the chosen version into a chart in the person's library. "
        "Returns its chart id for the editing tools.",
        _obj(
            {"design_id": DESIGN, "version_id": {"type": "string"}, "name": {"type": "string"}},
            ["design_id", "version_id"],
        ),
        start_chart,
    ),
]

BY_NAME = {tool.name: tool for tool in TOOLS}
