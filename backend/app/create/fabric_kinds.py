"""StitchHaven: the kinds of fabric a chart can be stitched on, with their counts.

A fabric's **count** is how many holes (Aida, canvas, paper) or threads (evenweave,
linen) it has per inch. Evenweave, linen and Hardanger are usually stitched **over two**
threads, which halves the stitches per inch (28 ct over 2 = 14 stitches per inch); fine
work goes over one. Aida, canvas and paper are always stitched over one hole.

Counts are the ones sold by the main makers (Zweigart, Wichelt, DMC, Charles Craft,
Mill Hill, Darice). Colours are separate (``app/data/fabrics.csv``): any colour can go
with any kind.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

OverTwo = Literal["never", "optional", "usual"]


@dataclass(frozen=True)
class FabricKind:
    id: str
    name: str
    counts: tuple[int, ...]
    over_two: OverTwo
    """never: over one hole only; optional: over one usually, over two allowed;
    usual: over two usually, over one for fine work."""
    default_count: int


KINDS: tuple[FabricKind, ...] = (
    FabricKind("aida", "Aida", (6, 8, 11, 14, 16, 18, 20), "never", 14),
    FabricKind("hardanger", "Hardanger", (22,), "optional", 22),
    # Lugana 20/25/28/32/36, Linda 27, Jobelan and Brittney 28, Murano 30/32.
    FabricKind("evenweave", "Evenweave", (20, 25, 27, 28, 30, 32, 36), "usual", 28),
    # Dublin 25, Cashel 28, 30, Belfast 32, 35, Edinburgh 36, Newcastle 40, 46.
    FabricKind("linen", "Linen", (25, 28, 30, 32, 35, 36, 40, 46), "usual", 32),
    FabricKind("plastic-canvas", "Plastic canvas", (7, 10, 14), "never", 7),
    FabricKind("perforated-paper", "Perforated paper", (14, 18), "never", 14),
    FabricKind("waste-canvas", "Waste canvas", (10, 14, 16), "never", 14),
    FabricKind("binca", "Binca", (6,), "never", 6),
    FabricKind("klostern", "Klostern", (7,), "never", 7),
)

ALL_COUNTS: tuple[int, ...] = tuple(sorted({c for k in KINDS for c in k.counts}))


def kind(kind_id: str | None) -> FabricKind | None:
    return next((k for k in KINDS if k.id == kind_id), None)


def allowed(kind_id: str, count: int, over_two: bool) -> bool:
    """Is ``count`` (over two or not) a real choice for this kind of fabric?"""
    k = kind(kind_id)
    if k is None or count not in k.counts:
        return False
    return not over_two or k.over_two != "never"


def describe(kind_id: str | None, count: int | None, over_two: bool) -> str:
    """Plain English for chart exports, e.g. "28 count evenweave over two"."""
    if count is None:
        return ""
    k = kind(kind_id)
    name = f" {k.name.lower()}" if k is not None else ""
    return f"{count} count{name}" + (" over two" if over_two else "")
