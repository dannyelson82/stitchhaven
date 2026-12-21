"""StitchHaven: Create mode polish (ADR 0025) — colours that don't drift, close shades
that merge, eye rules and ink outlines — on generated pictures."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.create import faces as face_rules
from app.create.backstitch import (
    MIN_RUN,
    SCALE,
    ink_edges,
    outlines,
    segments,
    shape_edges,
    with_outlines,
)
from app.create.faces import Face, eye_windows, face_mask, fix_eyes, importance
from app.create.lab import delta_e_2000, srgb8_to_lab
from app.create.pipeline import (
    CatalogueThread,
    blend_close_patches,
    convert,
    fix_confetti,
    merge_colours,
)
from app.create.presets import PRESETS, stronger
from app.threads import shipped

DMC = [CatalogueThread(t.code, t.name, t.lab) for t in shipped("DMC")]


def _lab(rgb: tuple[int, int, int]) -> np.ndarray:
    return np.asarray(srgb8_to_lab(np.array([[rgb]], dtype=np.uint8))[0, 0])


# --- colours ---------------------------------------------------------------------------


def test_dropping_colours_never_drifts_along_a_chain() -> None:
    """A chain of shades each ΔE ~4 apart: merging one into the next, again and again,
    used to carry the darkest to the lightest. Each stitch now keeps its nearest
    surviving colour."""
    steps = np.array([[20.0 + 4 * i, 0.0, -10.0] for i in range(8)])
    lab = np.repeat(steps[None, :, :], 40, axis=0)  # 40 rows × 8 shades
    grid = np.tile(np.arange(1, 9, dtype=np.int32), (40, 1))
    preset = PRESETS["classic"]
    merged = merge_colours(grid, steps, np.zeros(grid.shape, bool), preset, lab)
    final = steps[merged - 1]
    assert float(np.max(delta_e_2000(final, lab))) < 5


def test_many_protected_colours_cant_push_out_the_main_colour() -> None:
    """A busy poster protected dozens of small bright spots; protected colours could
    never be dropped, so the big navy background went instead."""
    rng = np.random.default_rng(1)
    h, w = 60, 60
    navy = np.array([20.0, 0.0, -15.0])
    lab = np.tile(navy, (h, w, 1))
    spots = rng.uniform([60, -40, -40], [95, 40, 40], size=(40, 3))
    protect = np.zeros((h, w), bool)
    for i, colour in enumerate(spots):
        y, x = divmod(i * 7, w)
        lab[y + 5, x] = colour
        protect[y + 5, x] = True
    result = convert(lab, DMC, PRESETS["beginner"])
    big = result.palette[int(np.argmax(np.bincount(result.grid.ravel()))) - 1]
    assert float(delta_e_2000(np.array(big.lab), navy)) < 8
    assert len(result.palette) <= PRESETS["beginner"].max_colours


def test_a_small_patch_of_a_close_shade_joins_its_surroundings() -> None:
    palette = np.array([[60.0, 20.0, 20.0], [63.0, 22.0, 18.0], [20.0, 0.0, 0.0]])
    grid = np.ones((10, 10), np.int32)
    grid[2:4, 2:4] = 2  # a blotch, ΔE ~3 from its surroundings
    grid[6:8, 6:8] = 3  # an eye: far darker
    out = blend_close_patches(grid.copy(), palette, np.zeros(grid.shape, bool), 30)
    assert (out[2:4, 2:4] == 1).all()
    assert (out[6:8, 6:8] == 3).all()


# --- faces -----------------------------------------------------------------------------

FACE = Face(x=10, y=10, w=40, h=48, eyes=((22.0, 26.0), (38.0, 26.0)), score=0.9)


def test_face_mask_covers_the_face_and_importance_favours_it() -> None:
    mask = face_mask([FACE], 80, 80)
    assert mask[34, 30] and not mask[2, 2] and not mask[75, 75]
    weight = importance(mask)
    assert weight[34, 30] > 2 * weight[2, 2]


def test_every_eye_gets_a_dark_pupil_of_the_same_size_and_a_highlight() -> None:
    palette = np.array([[70.0, 15.0, 15.0], [15.0, 0.0, 0.0], [95.0, 0.0, 0.0]])
    grid = np.ones((80, 80), np.int32)
    grid[0, 0] = 3  # the chart's near-white thread, used elsewhere
    grid[25, 21] = 2  # one eye has a dark stitch near it, the other a faint one
    grid[26, 38] = 2
    out = fix_eyes(grid, palette, [FACE])
    # A thread the chart doesn't use (dropped earlier) is never brought back.
    unused = np.vstack([palette, [[99.0, 0.0, 0.0]]])
    assert 4 not in fix_eyes(grid, unused, [FACE])
    for ex, ey in FACE.eyes:
        x, y = int(ex), int(ey)
        pupil = out[y - 1 : y + 1, x - 1 : x + 1]
        assert pupil[0, 0] == 3  # the highlight: the chart's near-white thread
        assert (pupil.ravel()[1:] == 2).all()  # the rest of the 2 × 2 pupil: dark
    small = Face(x=10, y=10, w=12, h=14, eyes=((14.0, 15.0), (19.0, 15.0)), score=0.9)
    grid = np.ones((40, 40), np.int32)
    grid[14, 13] = 2
    grid[15, 20] = 2
    out = fix_eyes(grid, palette, [small])
    assert out[15, 14] == 2 and out[15, 19] == 2
    assert int((out == 2).sum()) == 4  # one pupil stitch each, nothing else changed
    assert eye_windows([small], 40, 40)[15, 14]


def test_no_model_means_no_faces(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STITCHHAVEN_FACE_MODEL", "/nonexistent/model.onnx")
    image = Image.new("RGB", (200, 200), "white")
    assert face_rules.detect_faces(image, 50, 50) == []


@pytest.mark.skipif(face_rules.model_path() is None, reason="face model not installed")
def test_the_face_model_finds_nothing_in_a_blank_picture() -> None:
    assert face_rules.detect_faces(Image.new("RGB", (300, 200), "white"), 60, 40) == []


# --- outlines --------------------------------------------------------------------------


def _drawing(width: int, height: int) -> tuple[Image.Image, np.ndarray]:
    """Two flat colour areas split at column 10, with a thin black ink line on the
    split, a black diagonal across the left area, and a big dark square (not ink)."""
    s = SCALE
    image = Image.new("RGB", (width * s, height * s), (230, 200, 150))
    draw = ImageDraw.Draw(image)
    draw.rectangle((10 * s, 0, width * s, height * s), fill=(90, 140, 200))
    draw.line((10 * s, 2 * s, 10 * s, 14 * s), fill=(0, 0, 0), width=2)
    draw.line((2 * s, 2 * s, 8 * s, 8 * s), fill=(0, 0, 0), width=2)
    draw.rectangle((14 * s, 2 * s, 18 * s, 6 * s), fill=(20, 20, 20))
    grid = np.ones((height, width), np.int32)
    grid[:, 10:] = 2
    grid[2:6, 14:18] = 3
    return image, grid


def test_ink_lines_become_backstitch_along_shape_edges() -> None:
    width, height = 20, 16
    image, grid = _drawing(width, height)
    light = srgb8_to_lab(np.asarray(image))[..., 0]
    vertical, horizontal = ink_edges(light, width, height)
    assert vertical[2:14, 10].all()  # the line on the split
    assert not vertical[3:5, 15].any()  # inside the dark square: not ink
    palette = np.array(
        [_lab((230, 200, 150)), _lab((90, 140, 200)), _lab((20, 20, 20))], dtype=np.float64
    )
    lines = outlines(image, grid, palette)
    assert any(line.x1 == line.x2 == 10 and line.y2 - line.y1 >= 10 for line in lines)
    # The diagonal is inside one colour area (texture, not a shape edge): left out.
    assert all(line.x1 >= 10 for line in lines)


def test_short_runs_are_dropped() -> None:
    vertical = np.zeros((10, 10), bool)
    horizontal = np.zeros((10, 10), bool)
    vertical[2 : 2 + MIN_RUN, 4] = True
    vertical[7, 6] = True  # a single edge
    lines = segments(vertical, horizontal)
    assert len(lines) == 1 and (lines[0].x1, lines[0].y1, lines[0].y2) == (4, 2, 2 + MIN_RUN)


def test_shape_edges_ignore_close_shades() -> None:
    palette = np.array([[60.0, 10.0, 10.0], [62.0, 11.0, 10.0], [20.0, 0.0, 0.0]])
    grid = np.array([[1, 2, 3]], np.int32)
    vertical, _ = shape_edges(grid, palette)
    assert not vertical[0, 1] and vertical[0, 2]


def test_outlines_use_310_and_survive_fix_confetti() -> None:
    width, height = 20, 16
    image, _ = _drawing(width, height)
    lab = srgb8_to_lab(np.asarray(image.resize((width, height), Image.Resampling.BOX)))
    result = with_outlines(convert(lab, DMC, PRESETS["classic"]), image, DMC)
    assert result.backstitch and result.backstitch_colour
    assert result.palette[result.backstitch_colour - 1].code == "310"
    fixed = fix_confetti(result, stronger(PRESETS["classic"]))
    assert fixed.backstitch == result.backstitch
    assert fixed.palette[fixed.backstitch_colour - 1].code == "310"


def test_spots_kept_on_purpose_are_not_counted_as_confetti() -> None:
    from app.create.quality import report

    grid = np.ones((20, 20), np.int32)
    grid[5, 5] = grid[10, 10] = grid[15, 15] = 2
    kept = np.zeros(grid.shape, bool)
    kept[5, 5] = kept[10, 10] = True
    r = report(grid, kept=kept)
    assert (r.lone_stitches, r.kept_spots) == (1, 2)
    assert report(grid).lone_stitches == 3


def test_fit_trims_evenly_and_never_stretches() -> None:
    from app.create.image import fit

    image = Image.new("RGB", (400, 200))
    assert fit(image, 100, 100).size == (200, 200)
    assert fit(image, 100, 200).size == (100, 200)
    assert fit(image, 200, 50).size == (400, 100)
    assert fit(image, 120, 60) is image
