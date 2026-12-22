"""StitchHaven: OXS (Open Cross Stitch, Ursa Software) read and write (phase 0.3).

OXS is the XML exchange format read by Cross Stitch Saga, StitchHub, MyCozyApp,
WinStitch/MacStitch and KG-Chart. Mapping to StitchHaven (ADR 0007):

- ``<fullstitches><stitch x y palindex/>`` ↔ ``full``.
- ``<partstitches><partstitch x y palindex1 palindex2 direction/>``:
  direction 3 = "/" and 4 = "\\" are half stitches (``half`` + ``half_dir``);
  directions 1 and 2 are three-quarter stitches, read into the quarter slots
  (each covered quadrant gets the colour).
- ``<ornaments_inc_knots_and_beads><object objecttype="quarter" x1 y1/>``
  ↔ one quarter slot (x1, y1 in stitches, on half-stitch steps).
- ``objecttype="knot"`` ↔ French knot (same continuous coordinates).
- ``<backstitches><backstitch x1 y1 x2 y2 palindex/>`` ↔ backstitch (grid
  corner coordinates).
- Palette index 0 is the cloth. Palette items carry ``number`` ("DMC 310"),
  ``name``, ``color`` (RRGGBB), ``strands``, ``bsstrands`` and, written by
  StitchHaven, ``symbol``.

Reference: Kate-nc/cross-stitch (ISC) ``import-formats.js`` (see NOTICE).
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import quoteattr

from app.dmc_catalog import dmc_name, nearest_dmc
from app.dmc_colors import FALLBACK_HEX, display_hex, dmc_hex  # StitchHaven: ADR 0037
from app.formats.chart import ChartData, ChartError, Thread
from app.slots import BL, BR, HALF_BACKWARD, HALF_FORWARD, SLOTS_PER_CELL, TL, TR

MAX_BYTES = 30 * 1024 * 1024

_BRANDS = ("DMC", "Anchor", "Madeira", "Cosmo", "Sullivans", "Presencia", "Olympus", "Finca")
_REF = re.compile(
    r"^\s*(?:(" + "|".join(_BRANDS) + r")\b[\s:#-]*)?([A-Za-z]{0,6}\d[\w-]*|blanc|ecru|white)\s*$",
    re.I,
)


def _attr(el: ET.Element, *names: str) -> str | None:
    for name in names:
        for key, value in el.attrib.items():
            if key.lower() == name:
                return value
    return None


def _num(el: ET.Element, *names: str) -> float | None:
    raw = _attr(el, *names)
    if raw is None:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _find(root: ET.Element, *tags: str) -> ET.Element | None:
    wanted = {t.lower() for t in tags}
    for el in root.iter():
        if el.tag.lower() in wanted:
            return el
    return None


def _children(parent: ET.Element | None, *tags: str) -> list[ET.Element]:
    if parent is None:
        return []
    wanted = {t.lower() for t in tags}
    return [el for el in parent if el.tag.lower() in wanted]


def _hex(raw: str | None) -> str | None:
    if raw is None:
        return None
    clean = raw.strip().lstrip("#")
    if re.fullmatch(r"[0-9A-Fa-f]{6}", clean):
        return "#" + clean.upper()
    return None


def _parse_thread(item: ET.Element) -> tuple[Thread, list[str]]:
    warnings: list[str] = []
    number = (_attr(item, "number") or "").strip()
    name = (_attr(item, "name") or "").strip()
    colour = _hex(_attr(item, "color", "hex", "rgb"))
    match = _REF.match(number) if number else None
    brand = (match.group(1) or "DMC").strip() if match else "DMC"
    brand = next((b for b in _BRANDS if b.lower() == brand.lower()), brand)
    code = match.group(2) if match else ""
    if brand.lower() == "dmc":
        brand = "DMC"
    if brand == "DMC" and code and colour is None:
        colour = dmc_hex(code)
        if colour is None and display_hex(code) != FALLBACK_HEX:  # StitchHaven (ADR 0037)
            colour = display_hex(code)
            warnings.append(f"Colour {number} is a DMC specialty thread; colour approximate.")
    if colour is None:
        colour = "#9A9A9A"
        warnings.append(f"Colour {number or name or '?'} has no colour value; shown grey.")
    if not code:
        # No thread number: use the closest DMC and say so.
        rgb = tuple(int(colour[i : i + 2], 16) for i in (1, 3, 5))
        guess = nearest_dmc((float(rgb[0]), float(rgb[1]), float(rgb[2])))
        code = guess.code
        brand = "DMC"
        label = name or number or colour
        warnings.append(f"{label} has no thread number; matched to DMC {code}.")
    if brand != "DMC":
        warnings.append(
            f"{brand} {code} kept as is; StitchHaven's thread tools are DMC-only for now."
        )
    if not name:
        name = (dmc_name(code) if brand == "DMC" else None) or f"{brand} {code}"

    def strands(*names: str, default: int) -> int | None:
        value = _num(item, *names)
        return int(value) if value is not None and 0 < value <= 12 else default

    symbol = (_attr(item, "symbol") or "").strip()[:8]
    return (
        Thread(
            code=code,
            name=name,
            rgb_hex=colour,
            brand=brand,
            symbol=symbol,
            strands_full=strands("strands", default=2),
            strands_back=strands("bsstrands", default=1),
        ),
        warnings,
    )


def _is_cloth(item: ET.Element) -> bool:
    text = f"{_attr(item, 'number') or ''} {_attr(item, 'name') or ''}".lower()
    return "cloth" in text or "fabric" in text


def parse_oxs(data: bytes, fallback_name: str = "Chart") -> ChartData:
    if len(data) > MAX_BYTES:
        raise ChartError("This OXS file is too large.")
    head = data[:4096].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in data.upper():
        # Entities can be abused (billion laughs, external files): never needed by OXS.
        raise ChartError("This OXS file uses XML features StitchHaven doesn't accept.")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ChartError("This isn't a readable OXS file (broken XML).") from exc

    props = _find(root, "properties")
    width = height = None
    for el in (props, root):
        if el is None:
            continue
        width = width or _num(el, "chartwidth", "width", "stitchwidth")
        height = height or _num(el, "chartheight", "height", "stitchheight")
    if not width or not height or width != int(width) or height != int(height):
        raise ChartError("The OXS file doesn't say how big the chart is.")
    w, h = int(width), int(height)
    if not (0 < w <= 1000 and 0 < h <= 1000):
        raise ChartError(f"Chart size {w}×{h} is outside 1–1000.")
    title = (_attr(props, "charttitle", "title") if props is not None else None) or fallback_name
    fabric = _num(props, "stitchesperinch", "fabriccount") if props is not None else None

    warnings: list[str] = []
    palette: list[Thread] = []
    index_map: dict[str, int] = {}  # OXS palindex -> StitchHaven 1-based index
    cloth: set[str] = set()
    for item in _children(_find(root, "palette"), "palette_item", "paletteitem", "item"):
        raw_index = (_attr(item, "index") or "").strip()
        if not raw_index.isdigit():
            continue
        key = str(int(raw_index))
        if key == "0" or _is_cloth(item):
            cloth.add(key)
            continue
        thread, notes = _parse_thread(item)
        warnings.extend(notes)
        palette.append(thread)
        index_map[key] = len(palette)

    cells = w * h
    full = [0] * cells
    half = [0] * cells
    half_dir = [0] * cells
    slots = [0] * (cells * SLOTS_PER_CELL)
    lost: dict[str, int] = {}

    def lose(reason: str) -> None:
        lost[reason] = lost.get(reason, 0) + 1

    def colour(raw: str | None) -> int | None:
        if raw is None:
            return None
        key = str(int(raw)) if raw.strip().isdigit() else raw.strip()
        if key in cloth:
            return None
        found = index_map.get(key)
        if found is None:
            lose("unknown colour")
        return found

    def cell_of(x: float | None, y: float | None) -> int | None:
        if x is None or y is None or x != int(x) or y != int(y):
            lose("bad position")
            return None
        if not (0 <= x < w and 0 <= y < h):
            lose("outside the chart")
            return None
        return int(y) * w + int(x)

    for el in _children(_find(root, "fullstitches"), "stitch"):
        cell = cell_of(_num(el, "x"), _num(el, "y"))
        index = colour(_attr(el, "palindex"))
        if cell is not None and index is not None:
            full[cell] = index

    for el in _children(_find(root, "partstitches"), "partstitch"):
        cell = cell_of(_num(el, "x"), _num(el, "y"))
        direction = _num(el, "direction")
        if cell is None:
            continue
        first = colour(_attr(el, "palindex1"))
        if direction in (3, 4):
            if first is not None:
                half[cell] = first
                half_dir[cell] = HALF_FORWARD if direction == 3 else HALF_BACKWARD
            continue
        if direction not in (1, 2):
            lose("unknown part stitch")
            continue
        second = colour(_attr(el, "palindex2"))
        # Direction 1: "/" axis, palindex1 on the bottom-left side; 2: "\" axis,
        # palindex1 on the top-left side (Ursa). Each colour fills the three
        # quadrants away from the other side; with two colours, each keeps its
        # side's corner and the diagonal goes to the major one (or the first).
        left, right = (BL, TR) if direction == 1 else (TL, BR)
        diagonal = (TL, BR) if direction == 1 else (BL, TR)
        major = _num(el, "major")
        if first is not None and second is not None:
            slots[cell * 4 + left] = first
            slots[cell * 4 + right] = second
            owner = second if major == 2 else first
            for q in diagonal:
                slots[cell * 4 + q] = owner
        else:
            only = first if first is not None else second
            if only is None:
                continue
            skip = right if first is not None else left
            for q in (TL, TR, BL, BR):
                if q != skip:
                    slots[cell * 4 + q] = only

    backstitch: list[dict[str, float | int]] = []
    for el in _children(_find(root, "backstitches"), "backstitch", "line"):
        kind = (_attr(el, "objecttype", "type") or "backstitch").lower()
        x1, y1, x2, y2 = (_num(el, n) for n in ("x1", "y1", "x2", "y2"))
        index = colour(_attr(el, "palindex"))
        if index is None:
            continue
        if None in (x1, y1, x2, y2):
            lose("bad position")
            continue
        assert x1 is not None and y1 is not None and x2 is not None and y2 is not None
        if (x1, y1) == (x2, y2) or min(x1, y1, x2, y2) < 0 or max(x1, x2) > w or max(y1, y2) > h:
            lose("bad backstitch")
            continue
        if kind not in ("backstitch", "straightstitch", "longstitch"):
            lose(f"{kind} line")
            continue
        backstitch.append({"x1": x1, "y1": y1, "x2": x2, "y2": y2, "palette_index": index})

    knots: list[dict[str, float | int]] = []
    ornaments = _find(root, "ornaments_inc_knots_and_beads", "ornaments")
    for el in _children(ornaments, "object", "ornament"):
        kind = (_attr(el, "objecttype", "type") or "").lower()
        x, y = _num(el, "x1", "x"), _num(el, "y1", "y")
        index = colour(_attr(el, "palindex"))
        if index is None:
            continue
        if x is None or y is None or x < 0 or y < 0 or x > w or y > h:
            lose("bad position")
            continue
        if kind in ("knot", "frenchknot", "french_knot"):
            knots.append({"x": x, "y": y, "palette_index": index})
        elif kind in ("quarter", "petite"):
            if x * 2 != int(x * 2) or y * 2 != int(y * 2) or x + 0.5 > w or y + 0.5 > h:
                lose("bad quarter")
                continue
            cx, cy = int(x), int(y)
            slot = (TL if x == cx else TR) if y == cy else (BL if x == cx else BR)
            slots[(cy * w + cx) * 4 + slot] = index
        else:
            lose(f"{kind or 'unknown'} ornament")

    for reason, count in sorted(lost.items()):
        warnings.append(f"{count} item(s) skipped: {reason}.")

    return ChartData(
        width=w,
        height=h,
        name=title.strip()[:200] or fallback_name,
        palette=palette,
        full=full,
        half=half if any(half) else None,
        half_dir=half_dir if any(half) else None,
        slots=slots if any(slots) else None,
        backstitch=backstitch,
        knots=knots,
        fabric_count=int(fabric) if fabric and 6 <= fabric <= 40 else None,
        warnings=warnings,
    )


def _fmt(value: float | int) -> str:
    number = float(value)
    return str(int(number)) if number == int(number) else repr(number)


def write_oxs(chart: ChartData, app_version: str = "") -> bytes:
    """Write a chart as OXS (``quarter`` layer cells become top-left quarters)."""
    w = chart.width
    out: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<chart>",
        f'<format comments01="Written by StitchHaven {app_version}" />'.replace(" />", "/>"),
        '<properties oxsversion="1.0" software="StitchHaven"'
        f' chartwidth="{chart.width}" chartheight="{chart.height}"'
        f' charttitle={quoteattr(chart.name)} palettecount="{len(chart.palette)}"'
        + (f' stitchesperinch="{chart.fabric_count}"' if chart.fabric_count else "")
        + "/>",
        "<palette>",
        '<palette_item index="0" number="cloth" name="cloth" color="FFFFFF"/>',
    ]
    for index, thread in enumerate(chart.palette, start=1):
        out.append(
            f'<palette_item index="{index}"'
            f" number={quoteattr(f'{thread.brand} {thread.code}')}"
            f" name={quoteattr(thread.name)}"
            f' color="{thread.rgb_hex.lstrip("#").upper()}"'
            + (f' strands="{thread.strands_full}"' if thread.strands_full else "")
            + (f' bsstrands="{thread.strands_back}"' if thread.strands_back else "")
            + (f" symbol={quoteattr(thread.symbol)}" if thread.symbol else "")
            + "/>"
        )
    out.append("</palette>")
    out.append("<fullstitches>")
    for cell, index in enumerate(chart.full):
        if index:
            out.append(f'<stitch x="{cell % w}" y="{cell // w}" palindex="{index}"/>')
    out.append("</fullstitches>")
    out.append("<partstitches>")
    if chart.half:
        for cell, index in enumerate(chart.half):
            if index:
                direction = 4 if chart.half_dir and chart.half_dir[cell] == HALF_BACKWARD else 3
                out.append(
                    f'<partstitch x="{cell % w}" y="{cell // w}" palindex1="{index}"'
                    f' palindex2="0" direction="{direction}"/>'
                )
    out.append("</partstitches>")
    out.append("<backstitches>")
    for seg in chart.backstitch:
        out.append(
            f'<backstitch x1="{_fmt(seg["x1"])}" y1="{_fmt(seg["y1"])}"'
            f' x2="{_fmt(seg["x2"])}" y2="{_fmt(seg["y2"])}"'
            f' palindex="{int(seg["palette_index"])}" objecttype="backstitch"/>'
        )
    out.append("</backstitches>")
    out.append("<ornaments_inc_knots_and_beads>")
    for knot in chart.knots:
        out.append(
            f'<object x1="{_fmt(knot["x"])}" y1="{_fmt(knot["y"])}"'
            f' palindex="{int(knot["palette_index"])}" objecttype="knot"/>'
        )
    offsets = {TL: (0.0, 0.0), TR: (0.5, 0.0), BL: (0.0, 0.5), BR: (0.5, 0.5)}
    if chart.slots:
        for position, index in enumerate(chart.slots):
            if index:
                cell, slot = divmod(position, SLOTS_PER_CELL)
                dx, dy = offsets[slot]
                out.append(
                    f'<object x1="{_fmt(cell % w + dx)}" y1="{_fmt(cell // w + dy)}"'
                    f' palindex="{index}" objecttype="quarter"/>'
                )
    if chart.quarter:
        for cell, index in enumerate(chart.quarter):
            if index:
                out.append(
                    f'<object x1="{cell % w}" y1="{cell // w}"'
                    f' palindex="{index}" objecttype="quarter"/>'
                )
    out.append("</ornaments_inc_knots_and_beads>")
    out.append("</chart>")
    return ("\n".join(out) + "\n").encode("utf-8")
