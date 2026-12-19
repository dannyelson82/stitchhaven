"""Create mode fabrics (addendum §4.4): the list and three suggestions with a reason.

Fabric colours in ``app/data/fabrics.csv`` are approximate screen colours of
common Aida, evenweave and linen shades, stored here as Lab.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from app.create.lab import Array, delta_e_2000, srgb8_to_lab

DATA = Path(__file__).resolve().parents[1] / "data" / "fabrics.csv"
COUNTS = (11, 14, 16, 18, 22, 25, 28, 32)


@dataclass(frozen=True)
class Fabric:
    id: str
    name: str
    type: str
    hex: str
    lab: tuple[float, float, float]


@dataclass
class Suggestion:
    fabric: Fabric
    reason: str  # matches_background / light_classic / dark_glow / soft_neutral
    unstitched_percent: float  # stitches close enough to stay bare fabric
    low_contrast_percent: float  # stitches hard to see on it (ΔE 5–10)


@lru_cache(maxsize=1)
def fabrics() -> tuple[Fabric, ...]:
    out = []
    with DATA.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            h = row["hex"].lstrip("#")
            rgb = np.array([int(h[i : i + 2], 16) for i in (0, 2, 4)])
            lab = tuple(float(v) for v in srgb8_to_lab(rgb))
            out.append(
                Fabric(row["id"], row["name"], row["type"], row["hex"], (lab[0], lab[1], lab[2]))
            )
    return tuple(out)


def fabric(fabric_id: str) -> Fabric | None:
    return next((f for f in fabrics() if f.id == fabric_id), None)


def _score(lab: Array, f: Fabric) -> tuple[float, float]:
    distance = delta_e_2000(lab, np.array(f.lab)[None, None, :])
    return (
        round(float((distance < 5).mean() * 100), 1),
        round(float(((distance >= 5) & (distance < 10)).mean() * 100), 1),
    )


def suggest(lab: Array) -> list[Suggestion]:
    """Three fabrics for this picture (one value per stitch), each with a reason."""
    border = np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])
    background = np.median(border, axis=0)
    picks: list[tuple[Fabric, str]] = []
    aida = [f for f in fabrics() if f.type == "aida"]
    distances = [float(delta_e_2000(background, np.array(f.lab))) for f in aida]
    best = int(np.argmin(distances))
    if distances[best] < 12:
        picks.append((aida[best], "matches_background"))
    mean_light = float(lab[..., 0].mean())
    by_id = {f.id: f for f in fabrics()}
    if mean_light < 75:
        picks.append((by_id["antique-white-aida"], "light_classic"))
    if mean_light > 55:
        picks.append((by_id["navy-aida"] if mean_light < 80 else by_id["black-aida"], "dark_glow"))
    for fallback in ("white-aida", "ivory-aida", "ecru-aida"):
        picks.append(
            (by_id[fallback], "soft_neutral" if fallback != "white-aida" else "light_classic")
        )
    seen: set[str] = set()
    out: list[Suggestion] = []
    for f, reason in picks:
        if f.id in seen:
            continue
        seen.add(f.id)
        unstitched, low = _score(lab, f)
        out.append(Suggestion(f, reason, unstitched, low))
        if len(out) == 3:
            break
    return out


def finished_size(width: int, height: int, count: int, over_two: bool) -> tuple[float, float]:
    """Finished size in inches for a fabric count (evenweave/linen over two)."""
    per_inch = count / 2 if over_two else count
    return round(width / per_inch, 1), round(height / per_inch, 1)
