"""StitchHaven (ADR 0035): a chart, or part of it, as a PNG for an AI agent to look at.

One flat square per stitch on the fabric colour, half stitches as a thick diagonal,
backstitch and knots on top. With ``grid`` on (and squares big enough) thin lines
mark every square and bold lines every 10, with the square numbers along the top and
left so the agent can tell where things are.
"""

from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageDraw

from app.mcp.edits import Chart

MAX_SIDE = 1600
MARGIN = 28


def _rgb(hex_colour: str) -> tuple[int, int, int]:
    return int(hex_colour[1:3], 16), int(hex_colour[3:5], 16), int(hex_colour[5:7], 16)


def render(
    chart: Chart,
    fabric_hex: str,
    x: int = 0,
    y: int = 0,
    width: int | None = None,
    height: int | None = None,
    grid: bool = True,
) -> bytes:
    w = min(width or chart.width, chart.width - x)
    h = min(height or chart.height, chart.height - y)
    scale = max(1, min(48, MAX_SIDE // max(w, h)))
    show_grid = grid and scale >= 6
    margin = MARGIN if show_grid else 0
    colours = np.array([_rgb(fabric_hex), *(_rgb(t.rgb_hex) for t in chart.palette)], np.uint8)
    layer = np.array(chart.full, dtype=np.int64).reshape(chart.height, chart.width)
    part = colours[np.clip(layer[y : y + h, x : x + w], 0, len(colours) - 1)]
    flat = Image.fromarray(part).resize((w * scale, h * scale), Image.Resampling.NEAREST)
    image = Image.new("RGB", (w * scale + margin, h * scale + margin), (255, 255, 255))
    image.paste(flat, (margin, margin))
    draw = ImageDraw.Draw(image)

    def at(cx: float, cy: float) -> tuple[float, float]:
        return margin + (cx - x) * scale, margin + (cy - y) * scale

    if chart.half is not None:
        thick = max(1, scale // 3)
        for row in range(y, y + h):
            for col in range(x, x + w):
                value = chart.half[row * chart.width + col]
                if not value or value > len(chart.palette):
                    continue
                back = chart.half_dir is not None and chart.half_dir[row * chart.width + col] == 2
                a = at(col, row) if back else at(col, row + 1)
                b = at(col + 1, row + 1) if back else at(col + 1, row)
                draw.line((*a, *b), fill=tuple(colours[value].tolist()), width=thick)
    if show_grid:
        line = (190, 190, 190)
        bold = (60, 60, 60)
        for col in range(x, x + w + 1):
            px = margin + (col - x) * scale
            draw.line((px, margin, px, margin + h * scale), fill=bold if col % 10 == 0 else line)
            if col % 10 == 0 and col < x + w:
                draw.text((px + 2, 4), str(col), fill=bold)
        for row in range(y, y + h + 1):
            py = margin + (row - y) * scale
            draw.line((margin, py, margin + w * scale, py), fill=bold if row % 10 == 0 else line)
            if row % 10 == 0 and row < y + h:
                draw.text((2, py + 2), str(row), fill=bold)
    for item in chart.backstitch:
        index = int(item["palette_index"])
        if 1 <= index <= len(chart.palette):
            draw.line(
                (*at(item["x1"], item["y1"]), *at(item["x2"], item["y2"])),
                fill=tuple(colours[index].tolist()),
                width=max(1, scale // 4),
            )
    radius = max(1, scale // 3)
    for item in chart.knots:
        index = int(item["palette_index"])
        if 1 <= index <= len(chart.palette):
            cx, cy = at(item["x"], item["y"])
            draw.ellipse(
                (cx - radius, cy - radius, cx + radius, cy + radius),
                fill=tuple(colours[index].tolist()),
            )
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()
