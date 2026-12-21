"""Create mode conversion (phase 0.6 Done-when) on synthetic pictures."""

from __future__ import annotations

import io
import time

import create_images
import numpy as np
import pytest
from PIL import Image

from app.create.image import ImageError, background_mask, load_rgb, prepared_lab
from app.create.pipeline import CatalogueThread, Conversion, convert, fix_confetti
from app.create.presets import PRESETS, stronger
from app.create.quality import report
from app.threads import shipped

DMC = [CatalogueThread(t.code, t.name, t.lab) for t in shipped("DMC")]
W, H = 160, 128


def run(png: bytes, preset: str = "classic") -> tuple[np.ndarray, Conversion]:
    p = PRESETS[preset]
    image = load_rgb(png)
    lab = prepared_lab(
        image,
        W,
        H,
        smooth=p.smooth,
        contrast=p.contrast,
        saturation=p.saturation,
        pixel_art=p.pixel_art,
    )
    return lab, convert(lab, DMC, p)


@pytest.mark.parametrize("name", ["pet", "face", "cartoon", "landscape"])
def test_classic_has_under_1_percent_lone_stitches(name: str) -> None:
    made = getattr(create_images, name)()
    png = made[0] if isinstance(made, tuple) else made
    _, result = run(png)
    r = report(result.grid)
    assert r.lone_percent < 1, r
    assert 3 <= r.colours <= 25
    assert r.stitches > 0.8 * W * H


@pytest.mark.parametrize("name", ["pet", "face"])
def test_classic_keeps_every_eye_highlight(name: str) -> None:
    png, eyes = getattr(create_images, name)()
    _, result = run(png)
    light = {i + 1: c.lab[0] for i, c in enumerate(result.palette)}
    for hx, hy in eyes:
        x, y = hx // 4, hy // 4
        around = result.grid[y - 1 : y + 2, x - 1 : x + 2]
        assert max(light.get(int(v), 0) for v in around.ravel()) > 80, (name, hx, hy)
        # ... and the pupil around it stays dark.
        ring = result.grid[y - 3 : y + 4, x - 3 : x + 4]
        assert min(light.get(int(v), 100) for v in ring.ravel()) < 25


def test_160_by_128_takes_under_10_seconds() -> None:
    png, _ = create_images.pet()
    start = time.perf_counter()
    for preset in ("beginner", "classic", "detailed"):
        _, result = run(png, preset)
        report(result.grid)
    per_version = (time.perf_counter() - start) / 3
    assert per_version < 10, per_version


def test_presets_differ_as_described() -> None:
    png = create_images.landscape()
    reports = {name: report(run(png, name)[1].grid) for name in ("beginner", "classic", "detailed")}
    assert reports["beginner"].colours <= 12
    assert reports["classic"].colours <= 25
    assert reports["detailed"].colours <= 50
    assert reports["beginner"].average_patch > reports["detailed"].average_patch


def test_pixel_art_keeps_exact_pixels() -> None:
    art = np.zeros((16, 16, 3), dtype=np.uint8)
    art[:, :] = (255, 255, 255)
    art[4:12, 4:12] = (200, 30, 40)
    art[7, 7] = (0, 0, 0)
    out = io.BytesIO()
    Image.fromarray(art).save(out, format="PNG")
    p = PRESETS["pixel"]
    lab = prepared_lab(
        load_rgb(out.getvalue()), 16, 16, smooth=0, contrast=0, saturation=0, pixel_art=True
    )
    result = convert(lab, DMC, p)
    assert len(result.palette) == 3
    assert result.grid[7, 7] != result.grid[8, 8]  # the single black pixel stays


def test_fix_confetti_removes_lone_stitches() -> None:
    png = create_images.landscape()
    _, result = run(png, "detailed")
    before = report(result.grid).lone_stitches
    fixed = fix_confetti(result, stronger(PRESETS["detailed"]))
    assert report(fixed.grid).lone_stitches <= before
    assert report(fixed.grid).lone_percent < 1


def test_fabric_coloured_areas_stay_unstitched() -> None:
    png = create_images.cartoon()
    p = PRESETS["classic"]
    lab = prepared_lab(
        load_rgb(png), W, H, smooth=p.smooth, contrast=p.contrast, saturation=p.saturation
    )
    result = convert(lab, DMC, p, fabric_lab=(100.0, 0.0, 0.0))
    assert (result.grid == 0).mean() > 0.3  # the white background is fabric


def test_background_removal_finds_a_plain_background() -> None:
    png = create_images.cartoon()
    lab = prepared_lab(load_rgb(png), W, H, smooth=1, contrast=0, saturation=0)
    mask = background_mask(lab)
    assert mask[0, 0] and not mask[H // 2 - 20, 50]  # corner yes, inside the sun no
    noisy = prepared_lab(
        load_rgb(create_images.landscape()), W, H, smooth=1, contrast=0, saturation=0
    )
    assert not background_mask(noisy).all()


def test_a_display_p3_photo_is_colour_managed() -> None:
    # The same numbers mean a more vivid colour in Display P3 than in sRGB, so a
    # P3-tagged mid green must come out greener in sRGB, not unchanged.
    image = Image.new("RGB", (32, 32), (40, 160, 60))
    out = io.BytesIO()
    image.save(out, format="PNG", icc_profile=create_images.display_p3_profile())
    r, g, b = load_rgb(out.getvalue()).getpixel((0, 0))  # type: ignore[misc]
    assert g - r > 160 - 40 + 10
    untagged = io.BytesIO()
    image.save(untagged, format="PNG")
    assert load_rgb(untagged.getvalue()).getpixel((0, 0)) == (40, 160, 60)


def test_not_a_picture() -> None:
    with pytest.raises(ImageError):
        load_rgb(b"not an image")


def test_fabric_suggestions_have_reasons() -> None:
    from app.create.fabrics import finished_size, suggest

    lab = prepared_lab(load_rgb(create_images.cartoon()), W, H, smooth=1, contrast=0, saturation=0)
    picks = suggest(lab)
    assert len(picks) == 3 and len({p.fabric.id for p in picks}) == 3
    assert picks[0].fabric.id == "white-aida" and picks[0].reason == "matches_background"
    assert picks[0].unstitched_percent > 30
    assert finished_size(160, 128, 14, False) == (11.4, 9.1)
    assert finished_size(160, 128, 28, True) == (11.4, 9.1)


def test_the_tidy_up_keeps_high_contrast_detail() -> None:
    """StitchHaven (ADR 0030): a lone dark stitch (a pupil) on skin stays; a lone stitch
    of a close shade (confetti) still merges."""
    import numpy as np

    from app.create.pipeline import majority_filter, merge_small_patches, remove_lone

    palette = np.array([[75.0, 15.0, 20.0], [72.0, 16.0, 21.0], [15.0, 0.0, 0.0]])
    grid = np.full((7, 7), 1, dtype=np.int32)
    grid[2, 2] = 3  # a dark pupil
    grid[4, 4] = 2  # a near-identical shade
    protect = np.zeros_like(grid, dtype=bool)
    for out in (
        remove_lone(grid.copy(), palette, protect, 1, 18.0),
        merge_small_patches(grid.copy(), palette, protect, 4, 18.0),
        majority_filter(grid.copy(), protect, 1, palette, 18.0),
    ):
        assert out[2, 2] == 3
        assert out[4, 4] == 1
    assert remove_lone(grid.copy(), palette, protect, 1)[2, 2] == 1  # no limit: lost
