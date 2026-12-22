"""StitchHaven: PCStitch 7 ``.pat`` import (phase 0.3, import only).

Byte layout from the public notes of Kate-nc/cross-stitch (ISC), which in
turn cites KXStitch and stitchcraft as references. Only the plain v7 layout is
read; other versions are refused with advice. Nothing is decrypted or guessed.

Layout (little-endian):
- 256-byte text header ``PCStitch 7 Pattern File``, 8 bytes, width, height
  (u16), fabric x/y (u16), fabric RGB + 1 byte, seven u16-length strings
  (author, copyright, title, fabric, instructions, keywords, website), stitch
  and backstitch strands (u16), the 25-byte marker ``PCStitch Floss Palette!!!``,
  4 bytes, palette count (u16), 250-byte palette records (scheme 33, id 10,
  description 30, 4, RGB + 1, rest).
- Stitches: runs of (u16 count, u8 colour, u8 type) in **column-major**
  order; 255/255 = empty. Types: 1 full; 2–5 three-quarter; 6 "\\" half;
  7 "/" half; 9–12 one quarter.
- Extras: u32 count, then (u16 x, u16 y, 4 × (u8 colour, u8 type)), 1-based.
- Knots: u32 count, (u16 x, u16 y, u16 colour) — snap semantics unverified, so
  they're skipped with a warning.
- Lines: u32 count, (x, y, snap, x, y, snap, colour) u16 each; snap 1–9 is a
  3×3 position inside the 1-based cell.
"""

from __future__ import annotations

import re
import struct

from app.dmc_catalog import dmc_name
from app.dmc_codes import find  # StitchHaven (ADR 0037)
from app.formats.chart import ChartData, ChartError, Thread
from app.slots import BL, BR, HALF_BACKWARD, HALF_FORWARD, SLOTS_PER_CELL, TL, TR

MAX_BYTES = 16 * 1024 * 1024
MAX_OBJECTS = 250_000
_SIGNATURE = re.compile(rb"^PCStitch ([0-9]{1,2}) Pattern File(?=[\x00 \r\n]|$)")
_THREE_QUARTER = {2: (TL, TR, BL), 3: (TL, TR, BR), 4: (TL, BL, BR), 5: (TR, BL, BR)}
_QUARTER = {9: TL, 10: TR, 11: BL, 12: BR}
_HALF = {6: HALF_BACKWARD, 7: HALF_FORWARD}


class _Reader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.offset = 0

    def take(self, n: int) -> bytes:
        if n < 0 or self.offset + n > len(self.data):
            raise ChartError("This PCStitch file is cut short or damaged.")
        chunk = self.data[self.offset : self.offset + n]
        self.offset += n
        return chunk

    def u8(self) -> int:
        return self.take(1)[0]

    def u16(self) -> int:
        return int(struct.unpack("<H", self.take(2))[0])

    def u32(self) -> int:
        return int(struct.unpack("<I", self.take(4))[0])

    def text(self, n: int) -> str:
        return self.take(n).split(b"\x00", 1)[0].decode("latin-1").strip()

    def count(self, record: int) -> int:
        n = self.u32()
        if n > MAX_OBJECTS or self.offset + n * record > len(self.data):
            raise ChartError("This PCStitch file has an impossible number of objects.")
        return n


def is_pat(data: bytes) -> bool:
    return _SIGNATURE.match(data[:40]) is not None


def _dmc_code(scheme: str, raw: str) -> str | None:
    if scheme.lower() != "dmc":
        return None
    if re.fullmatch(r"white|blanc", raw, re.I):
        return "BLANC"
    if re.fullmatch(r"b?5200", raw, re.I):
        return "B5200"
    if re.fullmatch(r"ecru", raw, re.I):
        return "ECRU"
    if re.fullmatch(r"\d+", raw):
        return raw
    thread = find(raw)  # StitchHaven (ADR 0037): the specialty lines
    return thread.code if thread is not None else None


def parse_pat(data: bytes, fallback_name: str = "Chart") -> ChartData:
    match = _SIGNATURE.match(data[:40])
    if match is None:
        raise ChartError("This isn't a PCStitch chart (other .pat files aren't supported).")
    if match.group(1) != b"7":
        raise ChartError(
            f"PCStitch version {match.group(1).decode()} files aren't supported yet. "
            "In PCStitch, save a copy as version 7, or export OXS or PDF."
        )
    if len(data) > MAX_BYTES:
        raise ChartError("This PCStitch file is too large.")
    r = _Reader(data)
    r.take(256 + 8)
    w, h = r.u16(), r.u16()
    if not (0 < w <= 1000 and 0 < h <= 1000):
        raise ChartError(f"Chart size {w}×{h} is outside 1–1000.")
    fabric_x, fabric_y = r.u16(), r.u16()
    r.take(4)
    meta = [r.text(r.u16()) for _ in range(7)]
    title = meta[2]
    stitch_strands, back_strands = r.u16(), r.u16()
    if r.take(25) != b"PCStitch Floss Palette!!!":
        raise ChartError("This PCStitch file's colour list isn't in the expected layout.")
    r.take(4)
    n_palette = r.u16()
    if n_palette > 254:
        raise ChartError("This PCStitch file has too many colours.")
    warnings = [
        "PCStitch 7: blends, symbols and custom colour details aren't read. "
        "Compare every thread with the original chart."
    ]
    palette: list[Thread] = []
    for i in range(n_palette):
        record = r.take(250)
        scheme = record[0:33].split(b"\x00", 1)[0].decode("latin-1").strip()
        raw_id = record[33:43].split(b"\x00", 1)[0].decode("latin-1").strip()
        description = record[43:73].split(b"\x00", 1)[0].decode("latin-1").strip()
        red, green, blue = record[77], record[78], record[79]
        code = _dmc_code(scheme, raw_id)
        rgb_hex = f"#{red:02X}{green:02X}{blue:02X}"
        if code is None:
            label = " ".join(p for p in (scheme, raw_id, description) if p) or f"colour {i + 1}"
            warnings.append(f"{label} isn't a plain DMC thread; kept as a placeholder (U{i + 1}).")
            palette.append(
                Thread(code=f"U{i + 1}", name=label[:200], rgb_hex=rgb_hex, brand="Custom")
            )
        else:
            palette.append(
                Thread(
                    code=code,
                    name=description or dmc_name(code) or f"DMC {code}",
                    rgb_hex=rgb_hex,
                    strands_full=stitch_strands if 0 < stitch_strands <= 12 else 2,
                    strands_back=back_strands if 0 < back_strands <= 12 else 1,
                )
            )

    cells = w * h
    full = [0] * cells
    half = [0] * cells
    half_dir = [0] * cells
    slots = [0] * (cells * SLOTS_PER_CELL)
    skipped: dict[int, int] = {}

    def add(x: int, y: int, colour: int, kind: int) -> None:
        if colour == 255 and kind == 255:
            return
        if not 1 <= colour <= n_palette:
            raise ChartError("This PCStitch file uses a colour that isn't in its list.")
        if not (0 <= x < w and 0 <= y < h):
            raise ChartError("This PCStitch file has a stitch outside the chart.")
        cell = y * w + x
        if kind == 1:
            full[cell] = colour
        elif kind in _HALF:
            half[cell] = colour
            half_dir[cell] = _HALF[kind]
        elif kind in _THREE_QUARTER:
            for q in _THREE_QUARTER[kind]:
                slots[cell * 4 + q] = colour
        elif kind in _QUARTER:
            slots[cell * 4 + _QUARTER[kind]] = colour
        else:
            skipped[kind] = skipped.get(kind, 0) + 1

    done = 0
    while done < cells:
        n, colour, kind = r.u16(), r.u8(), r.u8()
        if n == 0 or n > cells - done:
            raise ChartError("This PCStitch file's stitch data is damaged.")
        for pos in range(done, done + n):
            add(pos // h, pos % h, colour, kind)  # column-major
        done += n

    for _ in range(r.count(12)):
        x, y = r.u16() - 1, r.u16() - 1
        for _ in range(4):
            colour, kind = r.u8(), r.u8()
            add(x, y, colour, kind)

    knots = r.count(6)
    r.take(knots * 6)
    if knots:
        warnings.append(f"{knots} French knot(s) not imported yet; add them from the original.")

    backstitch: list[dict[str, float | int]] = []

    def point(x: int, y: int, snap: int) -> tuple[float, float]:
        if not (1 <= snap <= 9) or x == 0 or y == 0:
            raise ChartError("This PCStitch file has a damaged backstitch.")
        px = x - 1 + ((snap - 1) % 3) / 2
        py = y - 1 + ((snap - 1) // 3) / 2
        if px > w or py > h:
            raise ChartError("This PCStitch file has a backstitch outside the chart.")
        return px, py

    for _ in range(r.count(14)):
        a = point(r.u16(), r.u16(), r.u16())
        b = point(r.u16(), r.u16(), r.u16())
        colour = r.u16()
        if not 1 <= colour <= n_palette or a == b:
            raise ChartError("This PCStitch file has a damaged backstitch.")
        backstitch.append({"x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1], "palette_index": colour})

    for kind, count in sorted(skipped.items()):
        warnings.append(f"{count} stitch(es) of PCStitch type {kind} not supported; skipped.")
    if r.offset < len(data):
        warnings.append(
            "The file has extra data StitchHaven doesn't read; some items may be missing."
        )
    if fabric_x != fabric_y:
        warnings.append(f"Fabric count {fabric_x}×{fabric_y} isn't square; using {fabric_x}.")

    return ChartData(
        width=w,
        height=h,
        name=(title or fallback_name)[:200],
        palette=palette,
        full=full,
        half=half if any(half) else None,
        half_dir=half_dir if any(half) else None,
        slots=slots if any(slots) else None,
        backstitch=backstitch,
        fabric_count=fabric_x if 6 <= fabric_x <= 40 else None,
        warnings=warnings,
    )
