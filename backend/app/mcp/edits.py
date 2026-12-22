"""StitchHaven (ADR 0035): chart edits an AI agent asks for, as pure functions.

A chart here is :class:`Chart`: the key (threads, 1-based like the grid) and the
layers. :func:`apply` runs a list of operations on it; the result is saved through the
editor's own save (``PUT /api/patterns/{id}/chart``), which keeps progress on every
square that didn't change.

Colours are named by their place in the key (the number ``3``), by thread number (the
text ``"310"``, ``"DMC 310"``, ``"Anchor 403"``), or ``0`` / ``"empty"`` for bare fabric.
Squares are ``(x, y)`` from the top left, starting at 0.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any

from app.colour import delta_e_2000, hex_to_lab
from app.threads import BRAND_FILES, ShippedThread, shipped


class EditError(ValueError):
    """An operation can't be done (message is for the agent)."""


@dataclass
class Thread:
    brand: str
    code: str
    name: str
    rgb_hex: str
    symbol: str | None = None
    strands_full: int | None = None
    strands_back: int | None = None
    blend_brand: str | None = None
    blend_code: str | None = None
    blend_strands: int | None = None


@dataclass
class Chart:
    width: int
    height: int
    palette: list[Thread]
    full: list[int]
    half: list[int] | None = None
    half_dir: list[int] | None = None
    slots: list[int] | None = None
    backstitch: list[dict[str, float | int]] = field(default_factory=list)
    knots: list[dict[str, float | int]] = field(default_factory=list)


HALF_DIRECTIONS = {"/": 1, "\\": 2}
ALL_OPERATIONS = (
    "paint",
    "rect",
    "fill",
    "replace",
    "rows",
    "half",
    "backstitch",
    "remove_backstitch",
    "knots",
    "remove_knots",
    "add_thread",
    "remove_thread",
    "set_symbol",
)


def colour_of(chart: Chart, ref: Any) -> int:
    """A colour reference → its 1-based place in the key (0 = fabric)."""
    if isinstance(ref, bool):
        raise EditError(f"Not a colour: {ref!r}.")
    if isinstance(ref, int):
        if 0 <= ref <= len(chart.palette):
            return ref
        raise EditError(f"Colour {ref} isn't in the key (it has {len(chart.palette)}).")
    if isinstance(ref, str):
        text = ref.strip()
        if text.lower() in ("0", "empty", "fabric", "none", ""):
            return 0
        brand, code = _split(text)
        for index, thread in enumerate(chart.palette, start=1):
            same_code = thread.code.upper() == code.upper()
            if same_code and (brand is None or thread.brand.lower() == brand.lower()):
                return index
        if text.isdigit() and 1 <= int(text) <= len(chart.palette):
            return int(text)
        raise EditError(f"Thread {ref!r} isn't in the key. Add it first with add_thread.")
    raise EditError(f"Not a colour: {ref!r}.")


def _split(text: str) -> tuple[str | None, str]:
    parts = text.split()
    if len(parts) >= 2:
        return " ".join(parts[:-1]), parts[-1]
    return None, text


def _cell(chart: Chart, x: Any, y: Any) -> int:
    if not isinstance(x, int) or not isinstance(y, int) or isinstance(x, bool):
        raise EditError(f"Square ({x!r}, {y!r}): x and y must be whole numbers.")
    if not (0 <= x < chart.width and 0 <= y < chart.height):
        raise EditError(
            f"Square ({x}, {y}) is outside the chart ({chart.width} × {chart.height}; "
            "x and y start at 0, top left)."
        )
    return y * chart.width + x


def _full(chart: Chart, at: int, colour: int) -> None:
    """A full stitch; it replaces a half stitch in the same square (like the editor)."""
    chart.full[at] = colour
    if colour and chart.half is not None and chart.half[at]:
        chart.half[at] = 0
        if chart.half_dir is not None:
            chart.half_dir[at] = 0


def _box(chart: Chart, op: dict[str, Any]) -> tuple[int, int, int, int]:
    x, y = int(op.get("x", 0)), int(op.get("y", 0))
    w = int(op.get("width", chart.width - x))
    h = int(op.get("height", chart.height - y))
    if w <= 0 or h <= 0:
        raise EditError("width and height must be at least 1.")
    _cell(chart, x, y)
    _cell(chart, x + w - 1, y + h - 1)
    return x, y, w, h


def _points(op: dict[str, Any], name: str, size: int) -> list[list[Any]]:
    items = op.get(name)
    if not isinstance(items, list) or not items:
        raise EditError(f"{op.get('op')} needs a list {name!r}.")
    for item in items:
        if not isinstance(item, list | tuple) or len(item) != size:
            raise EditError(f"Each item in {name!r} must have {size} numbers: {item!r}.")
    return [list(item) for item in items]


def nearest_threads(
    hex_colour: str, brand: str = "DMC", limit: int = 5
) -> list[tuple[ShippedThread, float]]:
    """The threads closest to ``hex_colour`` (``#RRGGBB``), with their ΔE 2000."""
    text = hex_colour.strip()
    if not text.startswith("#"):
        text = "#" + text
    if len(text) != 7 or any(c not in "0123456789abcdefABCDEF" for c in text[1:]):
        raise EditError(f"{hex_colour!r} isn't a colour like #RRGGBB.")
    if brand not in BRAND_FILES:
        raise EditError(f"Brand is one of {', '.join(BRAND_FILES)}.")
    target = hex_to_lab(text)
    scored = sorted(((t, delta_e_2000(target, t.lab)) for t in shipped(brand)), key=lambda x: x[1])
    return scored[:limit]


def _thread_from_catalogue(brand: str, code: str) -> Thread:
    if brand not in BRAND_FILES:
        raise EditError(f"Brand is one of {', '.join(BRAND_FILES)}.")
    for thread in shipped(brand):
        if thread.code.upper() == code.upper():
            return Thread(
                brand=thread.brand, code=thread.code, name=thread.name, rgb_hex=thread.hex
            )
    raise EditError(f"{brand} {code} isn't a known thread.")


def apply(chart: Chart, operations: list[dict[str, Any]]) -> list[str]:
    """Run ``operations`` in order on ``chart`` (changed in place). Returns one line per
    operation saying what it did. Raises :class:`EditError` on the first bad one."""
    done: list[str] = []
    for number, op in enumerate(operations, start=1):
        if not isinstance(op, dict) or op.get("op") not in ALL_OPERATIONS:
            raise EditError(f"Operation {number}: 'op' must be one of {', '.join(ALL_OPERATIONS)}.")
        try:
            done.append(_one(chart, op))
        except EditError as error:
            raise EditError(f"Operation {number} ({op['op']}): {error}") from error
    return done


def _one(chart: Chart, op: dict[str, Any]) -> str:  # noqa: C901 - one branch per operation
    kind = op["op"]
    if kind == "paint":
        colour = colour_of(chart, op.get("colour"))
        cells = [_cell(chart, x, y) for x, y in _points(op, "cells", 2)]
        for at in cells:
            _full(chart, at, colour)
        return f"painted {len(cells)} squares"
    if kind == "rect":
        colour = colour_of(chart, op.get("colour"))
        x, y, w, h = _box(chart, op)
        for row in range(y, y + h):
            for at in range(row * chart.width + x, row * chart.width + x + w):
                _full(chart, at, colour)
        return f"filled a {w} × {h} box at ({x}, {y})"
    if kind == "fill":
        colour = colour_of(chart, op.get("colour"))
        start = _cell(chart, op.get("x"), op.get("y"))
        old = chart.full[start]
        if old == colour:
            return "nothing to fill (already that colour)"
        queue, count = deque([start]), 0
        _full(chart, start, colour)
        while queue:
            at = queue.popleft()
            count += 1
            y, x = divmod(at, chart.width)
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if 0 <= nx < chart.width and 0 <= ny < chart.height:
                    near = ny * chart.width + nx
                    if chart.full[near] == old:
                        _full(chart, near, colour)
                        queue.append(near)
        return f"filled {count} touching squares"
    if kind == "replace":
        old = colour_of(chart, op.get("from"))
        new = colour_of(chart, op.get("to"))
        x, y, w, h = _box(chart, op)
        count = 0
        for row in range(y, y + h):
            for at in range(row * chart.width + x, row * chart.width + x + w):
                if chart.full[at] == old:
                    _full(chart, at, new)
                    count += 1
        return f"changed {count} squares"
    if kind == "rows":
        x0, y0 = int(op.get("x", 0)), int(op.get("y", 0))
        rows = op.get("rows")
        if not isinstance(rows, list) or not rows:
            raise EditError("rows needs a list of text rows, as read_cells gives them.")
        count = 0
        for dy, line in enumerate(rows):
            if not isinstance(line, str):
                raise EditError("Each row is a text of colours separated by spaces.")
            for dx, token in enumerate(line.split()):
                at = _cell(chart, x0 + dx, y0 + dy)
                if token != "." and not token.isdigit():
                    raise EditError(f"Row {dy + 1}: {token!r} isn't a key number or '.'.")
                _full(chart, at, 0 if token == "." else colour_of(chart, int(token)))
                count += 1
        return f"set {count} squares"
    if kind == "half":
        colour = colour_of(chart, op.get("colour"))
        direction = HALF_DIRECTIONS.get(str(op.get("direction", "/")))
        if direction is None:
            raise EditError("direction is '/' or '\\'.")
        cells = [_cell(chart, x, y) for x, y in _points(op, "cells", 2)]
        size = chart.width * chart.height
        if chart.half is None:
            chart.half = [0] * size
        if chart.half_dir is None:
            chart.half_dir = [0] * size
        for at in cells:
            chart.half[at] = colour
            chart.half_dir[at] = direction if colour else 0
            if colour:
                chart.full[at] = 0  # a square holds a full or a half stitch, not both
        return f"set {len(cells)} half stitches"
    if kind == "backstitch":
        colour = colour_of(chart, op.get("colour"))
        if colour == 0:
            raise EditError("Backstitch needs a thread.")
        lines = _points(op, "lines", 4)
        for x1, y1, x2, y2 in lines:
            for px, py in ((x1, y1), (x2, y2)):
                if not (0 <= px <= chart.width and 0 <= py <= chart.height):
                    raise EditError(
                        f"Point ({px}, {py}) is off the chart. Backstitch goes between "
                        f"square corners, 0–{chart.width} across and 0–{chart.height} down."
                    )
            chart.backstitch.append(
                {"x1": x1, "y1": y1, "x2": x2, "y2": y2, "palette_index": colour}
            )
        return f"added {len(lines)} backstitch lines"
    if kind == "remove_backstitch":
        before = len(chart.backstitch)
        if op.get("lines") == "all":
            chart.backstitch = []
        else:
            gone = {tuple(float(v) for v in line) for line in _points(op, "lines", 4)}
            chart.backstitch = [
                b
                for b in chart.backstitch
                if (b["x1"], b["y1"], b["x2"], b["y2"]) not in gone
                and (b["x2"], b["y2"], b["x1"], b["y1"]) not in gone
            ]
        return f"removed {before - len(chart.backstitch)} backstitch lines"
    if kind == "knots":
        colour = colour_of(chart, op.get("colour"))
        if colour == 0:
            raise EditError("A knot needs a thread.")
        squares = _points(op, "cells", 2)
        for px, py in squares:
            _cell(chart, px, py)
            chart.knots.append({"x": px + 0.5, "y": py + 0.5, "palette_index": colour})
        return f"added {len(squares)} knots"
    if kind == "remove_knots":
        before = len(chart.knots)
        if op.get("cells") == "all":
            chart.knots = []
        else:
            gone = {(int(x), int(y)) for x, y in _points(op, "cells", 2)}
            chart.knots = [k for k in chart.knots if (int(k["x"]), int(k["y"])) not in gone]
        return f"removed {before - len(chart.knots)} knots"
    if kind == "add_thread":
        brand = str(op.get("brand", "DMC"))
        code = str(op.get("code", "")).strip()
        if not code and op.get("hex"):
            code = nearest_threads(str(op["hex"]), brand, 1)[0][0].code
        if not code:
            raise EditError("add_thread needs a thread number (code) or a colour (hex).")
        for index, thread in enumerate(chart.palette, start=1):
            if thread.brand.lower() == brand.lower() and thread.code.upper() == code.upper():
                return f"{brand} {code} is already colour {index}"
        thread = _thread_from_catalogue(brand, code)
        if op.get("symbol"):
            thread.symbol = str(op["symbol"])
        chart.palette.append(thread)
        return f"added {thread.brand} {thread.code} {thread.name} as colour {len(chart.palette)}"
    if kind == "remove_thread":
        colour = colour_of(chart, op.get("colour"))
        if colour == 0:
            raise EditError("Name the thread to remove.")
        replacement = colour_of(chart, op.get("replace_with", 0))
        if replacement == colour:
            raise EditError("replace_with must be another colour.")
        if len(chart.palette) == 1:
            raise EditError("A chart needs at least one thread.")

        def moved(value: int) -> int:
            if value == colour:
                value = replacement
            return value - 1 if value > colour else value

        chart.full = [moved(v) for v in chart.full]
        if chart.half is not None:
            chart.half = [moved(v) for v in chart.half]
            if chart.half_dir is not None:
                chart.half_dir = [
                    d if h else 0 for d, h in zip(chart.half_dir, chart.half, strict=True)
                ]
        if chart.slots is not None:
            chart.slots = [moved(v) for v in chart.slots]
        chart.backstitch = _renumbered(chart.backstitch, colour, replacement, moved)
        chart.knots = _renumbered(chart.knots, colour, replacement, moved)
        removed = chart.palette.pop(colour - 1)
        return f"removed {removed.brand} {removed.code}; colours after it moved up one"
    if kind == "set_symbol":
        colour = colour_of(chart, op.get("colour"))
        symbol = str(op.get("symbol", ""))
        if colour == 0 or not symbol:
            raise EditError("set_symbol needs a thread and a symbol.")
        chart.palette[colour - 1].symbol = symbol
        return f"colour {colour} now uses {symbol}"
    raise EditError(f"Unknown operation {kind!r}.")  # pragma: no cover - checked above


def _renumbered(
    items: list[dict[str, float | int]], colour: int, replacement: int, moved: Any
) -> list[dict[str, float | int]]:
    out: list[dict[str, float | int]] = []
    for item in items:
        if item["palette_index"] == colour and replacement == 0:
            continue  # lines and knots of a removed thread go, unless it's replaced
        out.append({**item, "palette_index": moved(int(item["palette_index"]))})
    return out


def cells_text(chart: Chart, x: int, y: int, width: int, height: int) -> list[str]:
    """Rows of colours (place in the key; ``.`` for fabric), as ``rows`` takes them."""
    _cell(chart, x, y)
    _cell(chart, x + width - 1, y + height - 1)
    out = []
    for row in range(y, y + height):
        values = chart.full[row * chart.width + x : row * chart.width + x + width]
        out.append(" ".join("." if v == 0 else str(v) for v in values))
    return out
