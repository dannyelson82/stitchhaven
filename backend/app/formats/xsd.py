"""StitchHaven: Pattern Maker for Cross Stitch ``.xsd`` import (phase 0.3).

A Python port of the bounded reader in Kate-nc/cross-stitch ("stitchx", ISC),
``import-engine/formats/xsd.js``, whose notes credit the MIT-licensed
embroidery-space/xsp-specs layout. Only the binary layout written by Pattern
Maker 4.8.4.12 is read; anything else is refused, never guessed.

The stitch grid is stored scrambled with a key held in the same file (ordinary
serialisation, not a password or licence check), then run-length coded.

Mapping to StitchHaven:
- full cross → full; half crosses → half + direction; quarters and petites →
  corner slots (petites are drawn like quarters, as for OXS);
- backstitch and French knots kept (knots on cell corners or centres only);
- DMC solids kept; Anchor, other brands, blends and beads become placeholder
  threads ("U<n>") with a warning, so nothing is silently recoloured;
- straight stitches, curves, beads and special motifs are counted and skipped.
"""

from __future__ import annotations

import struct

from app.dmc_catalog import dmc_name
from app.formats.chart import ChartData, ChartError, Thread
from app.slots import BL, BR, HALF_BACKWARD, HALF_FORWARD, SLOTS_PER_CELL, TL, TR

MAX_BYTES = 16 * 1024 * 1024
MAX_CELLS = 250_000
MAX_OBJECTS = 1_000_000
MAX_PALETTE = 240
_MASK = 0xFFFFFFFF


class _Reader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.offset = 0

    def need(self, n: int) -> None:
        if n < 0 or n > len(self.data) - self.offset:
            raise ChartError("This Pattern Maker file is cut short or damaged.")

    def skip(self, n: int) -> None:
        self.need(n)
        self.offset += n

    def u8(self) -> int:
        self.need(1)
        self.offset += 1
        return self.data[self.offset - 1]

    def u16(self) -> int:
        self.need(2)
        self.offset += 2
        return int(struct.unpack_from("<H", self.data, self.offset - 2)[0])

    def u32(self) -> int:
        self.need(4)
        self.offset += 4
        return int(struct.unpack_from("<I", self.data, self.offset - 4)[0])

    def text(self, n: int) -> str:
        self.need(n)
        raw = self.data[self.offset : self.offset + n].split(b"\x00", 1)[0]
        self.offset += n
        try:
            return raw.decode("utf-8").strip()
        except UnicodeDecodeError:
            return raw.decode("cp1251", errors="replace").strip()


def is_xsd(data: bytes) -> bool:
    return data[:2] == b"\x10\x05"


def _rotl(value: int, shift: int) -> int:
    return ((value << shift) | (value >> ((32 - shift) % 32))) & _MASK


def parse_xsd(data: bytes, fallback_name: str = "Chart") -> ChartData:
    if len(data) > MAX_BYTES:
        raise ChartError("This Pattern Maker file is too large.")
    r = _Reader(data)
    if r.u16() != 0x0510:
        raise ChartError(
            "This isn't a Pattern Maker chart (an .xsd can also be an XML schema, "
            "which isn't a chart)."
        )
    r.skip(4)
    v = [r.u16() for _ in range(4)]
    version = f"{v[1]}.{v[0]}.{v[3]}.{v[2]}"
    if version != "4.8.4.12":
        raise ChartError(
            f"Pattern Maker version {version} files aren't supported yet (only 4.8.4.12). "
            "Export OXS or PDF from Pattern Maker instead."
        )
    r.skip(727)
    w, h = r.u16(), r.u16()
    cells = w * h
    if not (0 < w <= 1000 and 0 < h <= 1000) or cells > MAX_CELLS:
        raise ChartError(f"Chart size {w}×{h} is outside the supported range.")
    small_count, joint_count = r.u32(), r.u16()
    if small_count > cells:
        raise ChartError("This Pattern Maker file's stitch data is damaged.")
    spi_x, spi_y = r.u16(), r.u16()
    if not (0 < spi_x <= 100 and 0 < spi_y <= 100):
        raise ChartError("This Pattern Maker file has an impossible fabric count.")
    r.skip(4)
    if r.u16() != 0x1600:
        raise ChartError("This Pattern Maker file's colour list isn't in a known layout.")
    n_palette = r.u16()
    if not 0 < n_palette <= MAX_PALETTE:
        raise ChartError("This Pattern Maker file has no colours, or too many.")
    r.need(n_palette * 123)

    warnings: list[str] = []
    lost: dict[str, int] = {}

    def lose(reason: str, count: int = 1) -> None:
        lost[reason] = lost.get(reason, 0) + count

    palette: list[Thread] = []
    for i in range(n_palette):
        r.skip(2)
        brand, number, name = r.u8(), r.text(11), r.text(41)
        red, green, blue = r.u8(), r.u8(), r.u8()
        r.skip(1)
        blend_count = r.u16()
        if blend_count == 1 or blend_count > 4:
            raise ChartError("This Pattern Maker file has a damaged blend.")
        parts = []
        for _ in range(4):
            part_brand, part_id = r.u8(), r.text(11)
            parts.append(f"{'DMC' if part_brand == 0 else f'brand {part_brand}'} {part_id}")
        for j in range(4):
            strands = r.u8()
            if j < blend_count and not 0 < strands <= 12:
                raise ChartError("This Pattern Maker file has a damaged blend.")
        bead = r.u32()
        if bead > 1:
            raise ChartError("This Pattern Maker file's colour list is damaged.")
        r.skip(6)
        rgb_hex = f"#{red:02X}{green:02X}{blue:02X}"
        code = number.upper() if number.lower() in ("blanc", "ecru", "b5200") else number
        if brand == 0 and not blend_count and not bead and code and dmc_name(code) is not None:
            palette.append(Thread(code=code, name=name or dmc_name(code) or code, rgb_hex=rgb_hex))
            continue
        if blend_count:
            label = "blend of " + " + ".join(parts[:blend_count])
        elif bead:
            label = f"bead {number}"
        else:
            label = (
                f"{'DMC' if brand == 0 else 'Anchor' if brand == 1 else f'brand {brand}'} {number}"
            )
        warnings.append(f"{label.strip()} kept as a placeholder thread (U{i + 1}); check it.")
        palette.append(Thread(code=f"U{i + 1}", name=label[:200], rgb_hex=rgb_hex, brand="Custom"))

    for _ in range(n_palette):
        if r.u16() >= n_palette:
            raise ChartError("This Pattern Maker file's colour list is damaged.")
    for _ in range(n_palette * 9):
        r.skip(r.u16())
    r.skip(n_palette * 16 + 240 * 117 + n_palette * 12 + 380 + 56)
    r.text(41)
    r.skip(3 + 65)
    title = r.text(41)
    for size in (41, 41, 201, 2049):  # author, company, copyright, notes
        r.text(size)
    r.skip(6 + 41 + 206 + 52 + 32 + 16412 + 512)

    seed = [r.u32() for _ in range(4)]
    key = (
        ((seed[0] & 255) << 24)
        | (((seed[1] >> 8) & 255) << 16)
        | (((seed[2] >> 16) & 255) << 8)
        | (seed[3] & 255)
    )
    shifts = [(seed[i >> 2] >> (i % 4)) % 32 for i in range(16)]
    state = {"key": key, "random": seed[0], "seq": 0}

    def word() -> int:
        value = (r.u32() ^ state["key"] ^ state["random"]) & _MASK
        shift = shifts[state["seq"] % 16]
        state["seq"] += 1
        state["key"] = _rotl(state["key"], shift)
        state["random"] = (state["random"] + seed[1]) & _MASK
        return value

    words: list[int] = []
    while len(words) < cells:
        count = r.u32()
        if count == 0 or count > cells * 2:
            raise ChartError("This Pattern Maker file's stitch data is damaged.")
        r.need(count * 4)
        i = 0
        while i < count:
            value, repeat = word(), 1
            if value & 0x40000000:
                repeat = (value & 0x3FFFFFFF) >> 16
                i += 1
                if repeat == 0 or i >= count:
                    raise ChartError("This Pattern Maker file's stitch data is damaged.")
                value = word()
            if repeat > cells - len(words):
                raise ChartError("This Pattern Maker file's stitch data is damaged.")
            words.extend([value] * repeat)
            i += 1

    r.need(small_count * 10)
    small_at = r.offset
    r.skip(small_count * 10)
    r.skip(2)
    model_count = r.u16()
    if model_count > 240:
        raise ChartError("This Pattern Maker file has too many special stitches.")

    full = [0] * cells
    half = [0] * cells
    half_dir = [0] * cells
    slots = [0] * (cells * SLOTS_PER_CELL)
    objects = 0

    def colour(index: int) -> int:
        nonlocal objects
        objects += 1
        if objects > MAX_OBJECTS:
            raise ChartError("This Pattern Maker file has too many stitches.")
        if index >= n_palette:
            raise ChartError("This Pattern Maker file uses a colour that isn't in its list.")
        return index + 1

    for cell, value in enumerate(words):
        kind = value >> 24
        if kind == 15:
            continue
        if kind == 0:
            full[cell] = colour((value >> 16) & 255)
            continue
        if not value & 0x80000000:
            raise ChartError(f"This Pattern Maker file has an unknown stitch kind ({kind}).")
        index = (value >> 16) & 0x7FFF
        if index >= small_count:
            raise ChartError("This Pattern Maker file's stitch data is damaged.")
        b = data[small_at + index * 10 : small_at + index * 10 + 10]
        if b[0] & ~127 or b[1] & ~15:
            lose("square with unknown small stitches")
            continue
        taken: set[int] = set()
        for bit, at, quads, direction in (
            (1, 2, (TL, BR), HALF_BACKWARD),
            (2, 3, (BL, TR), HALF_FORWARD),
            (4, 4, (TL,), 0),
            (8, 5, (BL,), 0),
            (16, 6, (TR,), 0),
            (32, 7, (BR,), 0),
        ):
            if not b[0] & bit:
                continue
            c = colour(b[at])
            if taken.intersection(quads):
                lose("overlapping part stitch")
                continue
            taken.update(quads)
            if direction and not half[cell]:  # a second half becomes two corners
                half[cell], half_dir[cell] = c, direction
            else:
                for q in quads:
                    slots[cell * 4 + q] = c
        for j, q in enumerate((TL, BL, TR, BR)):  # petites: bit j → x + (j>=2)/2, y + (j%2)/2
            if b[1] & (1 << j):
                c = colour(b[4 + j])
                if q in taken:
                    lose("overlapping part stitch")
                    continue
                taken.add(q)
                slots[cell * 4 + q] = c

    backstitch: list[dict[str, float | int]] = []
    knots: list[dict[str, float | int]] = []
    knot_spots: set[tuple[float, float]] = set()

    def inside(x: float, y: float) -> None:
        if not (0 <= x <= w and 0 <= y <= h):
            raise ChartError("This Pattern Maker file has a stitch outside the chart.")

    def joints(count: int, model: bool) -> None:
        r.need(count * 7)
        for _ in range(count):
            kind = r.u16()
            if kind == 3:
                r.skip(3)
                n = r.u16()
                r.need(n * 4)
                for _ in range(n):
                    x, y = r.u16() / 30, r.u16() / 30
                    if not model:
                        inside(x, y)
                if not model:
                    lose("curved stitch")
                continue
            if kind not in (1, 2, 4, 5, 6):
                raise ChartError(f"This Pattern Maker file has an unknown item kind ({kind}).")
            if kind == 4:
                r.skip(2)
                pi = r.u8()
                r.skip(4)
                x, y = r.u16() / 2, r.u16() / 2
                r.skip(10)
                mi = r.u16()
                if not model:
                    inside(x, y)
                    if pi >= n_palette or mi >= model_count:
                        raise ChartError("This Pattern Maker file's special stitches are damaged.")
                    lose("special stitch")
                continue
            r.skip(2)
            x1, y1 = r.u16() / 2, r.u16() / 2
            x2 = y2 = 0.0
            if kind == 6:
                pi = r.u8()
                r.skip(1)
                rotation = r.u16()
            else:
                x2, y2 = r.u16() / 2, r.u16() / 2
                pi = r.u8()
                r.skip(1)
            if model:
                continue
            inside(x1, y1)
            if pi >= n_palette:
                raise ChartError("This Pattern Maker file uses a colour that isn't in its list.")
            if kind == 6:
                if rotation not in (0, 90, 180, 270):
                    raise ChartError("This Pattern Maker file has a damaged bead.")
                lose("bead")
                continue
            if kind in (2, 5):
                inside(x2, y2)
                if (x1, y1) == (x2, y2):
                    raise ChartError("This Pattern Maker file has a damaged backstitch.")
            c = colour(pi)
            if kind == 1:
                if (x1 * 2) % 2 != (y1 * 2) % 2:
                    lose("French knot on the edge of a square")
                elif (x1, y1) in knot_spots:
                    lose("duplicate French knot")
                else:
                    knot_spots.add((x1, y1))
                    knots.append({"x": x1, "y": y1, "palette_index": c})
            elif kind == 5:
                lose("straight (long) stitch")
            else:
                backstitch.append({"x1": x1, "y1": y1, "x2": x2, "y2": y2, "palette_index": c})

    for _ in range(model_count):
        if r.u16() != 4:
            raise ChartError("This Pattern Maker file's special stitches are damaged.")
        r.skip(2)
        if r.text(4) != "sps1":
            raise ChartError("This Pattern Maker file's special stitches are damaged.")
        r.skip(256 + 256 + 2)
        for _ in range(3):
            r.skip(10)
            if r.u16() != 0x0510:
                raise ChartError("This Pattern Maker file's special stitches are damaged.")
            joints(r.u16(), True)
    joints(joint_count, False)

    if not (any(full) or any(half) or any(slots) or backstitch or knots):
        raise ChartError("This Pattern Maker file has no stitches StitchHaven can read.")
    for reason, count in sorted(lost.items()):
        warnings.append(f"{count} item(s) skipped: {reason}.")
    if r.offset < len(data):
        warnings.append(
            "The file has extra data StitchHaven doesn't read; some items may be missing."
        )
    if spi_x != spi_y:
        warnings.append(f"Fabric count {spi_x}×{spi_y} isn't square; using {spi_x}.")
    warnings.append(
        "Pattern Maker: symbols, fonts and strand settings aren't read. "
        "Compare the chart with the original."
    )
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
        knots=knots,
        fabric_count=spi_x if 6 <= spi_x <= 40 else None,
        warnings=warnings,
    )
