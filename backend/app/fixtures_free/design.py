"""StitchHaven: the free test design: a small country scene drawn by code (CC0).

Deterministic: the same grid every time, no randomness and no picture files.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.threads import shipped


@dataclass(frozen=True)
class Floss:
    code: str
    name: str
    hex: str

    @property
    def rgb(self) -> tuple[float, float, float]:
        return tuple(int(self.hex[i : i + 2], 16) / 255 for i in (1, 3, 5))  # type: ignore[return-value]


# Real DMC numbers and names (from the shipped colour card), so every reader can match
# them. The colours are the card's colours.
CODES = ("3843", "B5200", "726", "321", "700", "434", "310", "3865", "907", "809")


def palette(codes: tuple[str, ...] = CODES) -> list[Floss]:
    card = {t.code.upper(): t for t in shipped("DMC")}
    return [Floss(card[c.upper()].code, card[c.upper()].name, card[c.upper()].hex) for c in codes]


def scene(width: int, height: int) -> list[list[int]]:
    """Palette indices (1-based, 0 = bare fabric) of a sky, sun, hills, a house and a
    tree. Every colour is used, and none covers more than about a quarter of it."""
    sky, white, sun, red, green, brown, black, cream, light_green, blue = range(1, 11)
    grid = [[0] * width for _ in range(height)]
    horizon = height * 6 // 10
    for y in range(height):
        for x in range(width):
            if y < horizon // 2:
                grid[y][x] = blue  # two shades of sky and of grass, so no colour covers
            elif y < horizon:  # most of the chart (a reader may take that for fabric)
                grid[y][x] = sky
            else:
                grid[y][x] = green if y > horizon + 3 + (x % 9) // 3 else light_green
    # Sun
    cx, cy, r = width * 4 // 5, height // 5, max(2, height // 8)
    for y in range(height):
        for x in range(width):
            if (x - cx) ** 2 + (y - cy) ** 2 <= r * r:
                grid[y][x] = sun
    # Cloud
    for y in range(height // 8, height // 8 + 3):
        for x in range(width // 6, width // 6 + 8):
            grid[y][x] = white
    # House: cream walls, red roof, brown door, black windows
    hx, hy, hw, hh = width // 5, horizon - height // 4, width // 4, height // 4
    for y in range(hy, horizon):
        for x in range(hx, hx + hw):
            grid[y][x] = cream
    for i in range(hh // 2 + 1):
        for x in range(hx - 1 + i, hx + hw + 1 - i):
            grid[hy - 1 - i][x] = red
    for y in range(horizon - hh // 2, horizon):
        for x in range(hx + hw // 2 - 1, hx + hw // 2 + 1):
            grid[y][x] = brown
    for x in (hx + 2, hx + hw - 4):
        for y in range(hy + 2, hy + 4):
            grid[y][x] = black
            grid[y][x + 1] = black
    # Tree
    tx = width * 2 // 3
    for y in range(horizon - height // 6, horizon + 2):
        grid[y][tx] = brown
    for y in range(horizon - height // 3, horizon - height // 6):
        for x in range(tx - 3, tx + 4):
            if abs(x - tx) + abs(y - (horizon - height // 4)) <= 4:
                grid[y][x] = light_green
    # A few bare squares (fabric) in the foreground path
    for y in range(horizon + 2, height):
        grid[y][hx + hw // 2] = 0
    return grid


def counts(grid: list[list[int]], colours: int) -> list[int]:
    out = [0] * (colours + 1)
    for row in grid:
        for value in row:
            out[value] += 1
    return out
