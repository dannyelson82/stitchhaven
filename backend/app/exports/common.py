"""Shared pieces for chart outputs: symbols, counts, thread rows, preview pixels."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from app.colour import hex_to_lab
from app.formats.chart import ChartData, Thread
from app.shopping import skeins_for
from app.symbols import BY_CHAR, SymbolColour, assign

Rgb = tuple[float, float, float]


def rgb(hex_code: str) -> Rgb:
    value = hex_code.lstrip("#")
    if len(value) != 6:
        return (0.5, 0.5, 0.5)
    return (int(value[0:2], 16) / 255, int(value[2:4], 16) / 255, int(value[4:6], 16) / 255)


def ink_for(hex_code: str) -> Rgb:
    """Black or white symbol on a thread colour, whichever reads better."""
    return (0.0, 0.0, 0.0) if hex_to_lab(hex_code)[0] > 55 else (1.0, 1.0, 1.0)


@dataclass(frozen=True)
class ThreadRow:
    """One key line: what the thread is, its symbol and how much of it the chart uses."""

    index: int  # 1-based palette index, as in the grid layers
    thread: Thread
    symbol: str
    full: int
    half: int
    quarter: int
    backstitch: int
    knots: int
    skeins: float

    @property
    def label(self) -> str:
        return f"{self.thread.brand} {self.thread.code}".strip()


def _count(layer: list[int] | None, n: int) -> list[int]:
    counts = [0] * (n + 1)
    for value in layer or ():
        if 0 < value <= n:
            counts[value] += 1
    return counts


def choose_symbols(
    chart: ChartData, remembered: dict[str, str] | None, counts: list[int] | None = None
) -> list[str]:
    """One StitchHaven symbol per thread (ADR 0012).

    The chart's own symbols win when they're in the StitchHaven set (so a PDF shows what
    the app shows); then "remember my symbols"; the rest follow the assignment rules.
    """
    if counts is None:
        n = len(chart.palette)
        full = _count(chart.full, n)
        half = _count(chart.half, n)
        counts = [full[i + 1] + half[i + 1] for i in range(n)]
    keys = [f"{t.brand} {t.code}" for t in chart.palette]
    memory = dict(remembered or {})
    for key, thread in zip(keys, chart.palette, strict=True):
        if thread.symbol in BY_CHAR:
            memory[key] = thread.symbol
    colours = [
        SymbolColour(lab=hex_to_lab(t.rgb_hex), count=counts[i], key=keys[i])
        for i, t in enumerate(chart.palette)
    ]
    return assign(colours, memory)


def thread_rows(
    chart: ChartData,
    remembered: dict[str, str] | None = None,
    *,
    over_two: bool = False,
    waste_percent: float = 20.0,
) -> list[ThreadRow]:
    """Key rows in palette order, with StitchHaven symbols assigned (ADR 0012).

    A symbol the chart already uses is kept when it's in the StitchHaven set and fits
    the look-alike rule; otherwise a new one is chosen.
    """
    n = len(chart.palette)
    full = _count(chart.full, n)
    half = _count(chart.half, n)
    quarter = _count(chart.quarter, n)
    for value in chart.slots or ():
        if 0 < value <= n:
            quarter[value] += 1
    back = [0] * (n + 1)
    for seg in chart.backstitch:
        back[int(seg["palette_index"])] += 1
    knots = [0] * (n + 1)
    for knot in chart.knots:
        knots[int(knot["palette_index"])] += 1

    symbols = choose_symbols(chart, remembered, [full[i + 1] + half[i + 1] for i in range(n)])
    rows: list[ThreadRow] = []
    for i, thread in enumerate(chart.palette, start=1):
        stitches = full[i] + 0.5 * half[i] + 0.25 * quarter[i]
        rows.append(
            ThreadRow(
                index=i,
                thread=thread,
                symbol=symbols[i - 1],
                full=full[i],
                half=half[i],
                quarter=quarter[i],
                backstitch=back[i],
                knots=knots[i],
                skeins=skeins_for(
                    stitches,
                    fabric_count=chart.fabric_count or 14,
                    over_two=over_two,
                    strands=thread.strands_full or 2,
                    brand=thread.brand,
                    waste_percent=waste_percent,
                ),
            )
        )
    return rows


def preview_pixels(chart: ChartData, fabric_hex: str = "#FFFFFF") -> npt.NDArray[np.uint8]:
    """One RGB pixel per square: full stitches, else half/quarter colour, else fabric."""
    lut = np.array(
        [[int(c * 255) for c in rgb(fabric_hex)]]
        + [[int(c * 255) for c in rgb(t.rgb_hex)] for t in chart.palette],
        dtype=np.uint8,
    )
    cells = chart.width * chart.height
    index = np.zeros(cells, dtype=np.int64)
    if chart.slots:
        slots = np.asarray(chart.slots, dtype=np.int64).reshape(cells, 4)
        index = np.where(index == 0, slots.max(axis=1), index)
    for layer in (chart.quarter, chart.half, chart.full):
        if layer:
            values = np.asarray(layer, dtype=np.int64)
            index = np.where(values > 0, values, index)
    index = np.clip(index, 0, len(chart.palette))
    return lut[index].reshape(chart.height, chart.width, 3)
