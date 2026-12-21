"""Create mode presets (addendum §4.3). Every number is a default."""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Preset:
    name: str
    max_colours: int
    smooth: int  # bilateral radius at 4× stitch size
    contrast: float
    saturation: float
    majority_passes: int
    min_patch: int  # patches smaller than this merge into a neighbour
    rare_min: int  # colours used fewer times merge away
    lone_passes: int  # passes that remove stitches with no same-colour neighbour
    merge_delta_e: float = 5.0
    pixel_art: bool = False
    blend_patch: int = 0
    """Patches up to this size that are within ΔE :data:`BLEND_DELTA_E` of the colour
    around them join it (addendum §4.1 stage 3: neighbouring areas differ by ΔE 8 or
    merge). Keeps skin and sky from turning into blotches of near-identical shades."""
    detail_delta_e: float | None = None
    """StitchHaven (ADR 0030): the tidy-up only changes a stitch to a colour within this
    ΔE2000 of its own, so outlines and small high-contrast details stay. None: no limit
    (the old behaviour)."""


PRESETS: dict[str, Preset] = {
    "beginner": Preset(
        "beginner", 12, 3, 0.3, 0.06, 3, 8, 30, 4, blend_patch=60, detail_delta_e=25.0
    ),
    "classic": Preset(
        "classic", 25, 2, 0.3, 0.06, 2, 4, 30, 4, blend_patch=30, detail_delta_e=20.0
    ),
    "detailed": Preset(
        "detailed",
        50,
        1,
        0.2,
        0.04,
        1,
        2,
        10,
        1,
        merge_delta_e=3.0,
        blend_patch=12,
        detail_delta_e=18.0,
    ),
    "pixel": Preset("pixel", 255, 0, 0.0, 0.0, 0, 0, 0, 0, merge_delta_e=0.0, pixel_art=True),
}


def stronger(preset: Preset) -> Preset:
    """'Fix confetti': bigger minimum patch and every lone stitch merged."""
    return replace(
        preset,
        majority_passes=preset.majority_passes + 1,
        min_patch=max(preset.min_patch + 2, 4),
        lone_passes=max(preset.lone_passes, 4) + 2,
    )
