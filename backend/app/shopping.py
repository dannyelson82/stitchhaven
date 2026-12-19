"""StitchHaven skein estimates and the shopping list (phase 0.5, ADR 0009).

Pure functions. Thread model (from stitchx's planning benchmark): a full cross on
14-count with 2 strands uses about 1 inch of single strand, scaling with the
stitch size and the number of strands. A skein is 8 m (Madeira 10 m) of 6
strands. The waste allowance is added once.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

INCHES_PER_METRE = 100 / 2.54
STRANDS_PER_SKEIN = 6
SKEIN_METRES = {"DMC": 8.0, "Anchor": 8.0, "Madeira": 10.0, "Cosmo": 8.0}
DEFAULT_WASTE_PERCENT = 20


def skeins_for(
    stitches: float,
    *,
    fabric_count: int = 14,
    over_two: bool = False,
    strands: int = 2,
    brand: str = "DMC",
    waste_percent: float = DEFAULT_WASTE_PERCENT,
) -> float:
    """Unrounded skeins needed for ``stitches`` full-cross equivalents."""
    if stitches <= 0:
        return 0.0
    effective = fabric_count / 2 if over_two else fabric_count
    effective = effective if effective > 0 else 14
    inches = stitches * (14 / effective) * (max(1, strands) / 2) * (1 + waste_percent / 100)
    per_skein = SKEIN_METRES.get(brand, 8.0) * INCHES_PER_METRE * STRANDS_PER_SKEIN
    return inches / per_skein


def whole(skeins: float) -> int:
    """Rounds up, ignoring floating-point noise."""
    return max(0, math.ceil(skeins - 1e-9))


@dataclass
class ProjectNeed:
    pattern_id: str
    pattern_name: str
    skeins: float


@dataclass
class ShoppingLine:
    brand: str
    code: str
    name: str
    hex: str
    needed: float
    owned: float
    to_buy: int
    projects: list[ProjectNeed] = field(default_factory=list)


def shopping_list(
    needs: list[tuple[str, str, str, str, ProjectNeed]],
    stash: dict[tuple[str, str], float],
) -> list[ShoppingLine]:
    """One line per thread: the sum of every project's need, minus what's owned.

    ``needs`` items are (brand, code, name, hex, project need); stash keys are
    (brand, lower-case code). ``to_buy`` = whole skeins of (needed − owned).
    """
    lines: dict[tuple[str, str], ShoppingLine] = {}
    for brand, code, name, hex_colour, need in needs:
        key = (brand, code.lower())
        line = lines.get(key)
        if line is None:
            line = lines[key] = ShoppingLine(brand, code, name, hex_colour, 0.0, 0.0, 0)
        line.needed += need.skeins
        line.projects.append(need)
    for key, line in lines.items():
        line.owned = stash.get(key, 0.0)
        line.to_buy = whole(line.needed - line.owned)
    return sorted(lines.values(), key=lambda line: (-line.to_buy, line.brand, _code_key(line.code)))


def _code_key(code: str) -> tuple[int, str]:
    return (int(code), "") if code.isdigit() else (10**6, code.lower())
