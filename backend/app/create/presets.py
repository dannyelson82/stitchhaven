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


PRESETS: dict[str, Preset] = {
    "beginner": Preset("beginner", 12, 3, 0.3, 0.06, 3, 8, 30, 4),
    "classic": Preset("classic", 25, 2, 0.3, 0.06, 2, 4, 30, 4),
    "detailed": Preset("detailed", 50, 1, 0.2, 0.04, 1, 2, 10, 1, merge_delta_e=3.0),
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
