"""StitchHaven: Create keeps small lettering readable (ADR 0029)."""

from __future__ import annotations

import io

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.create.text import COVER, READABLE, TextAreas, find_lines, text_areas, with_text


def _sign(text: str = "HELLO WORLD 2026", size: int = 40) -> Image.Image:
    """Thin cream letters on a navy band, on a busy orange-red picture."""
    image = Image.new("RGB", (900, 400), (210, 120, 60))
    draw = ImageDraw.Draw(image)
    for x in range(0, 900, 30):  # stripes: something that isn't text
        draw.rectangle((x, 0, x + 12, 400), fill=(180, 40, 40))
    draw.rectangle((60, 140, 840, 140 + size * 2), fill=(30, 40, 70))
    font = ImageFont.load_default(size=size)
    draw.text((90, 140 + size // 2), text, fill=(240, 230, 210), font=font)
    return image


def test_the_sign_is_found_and_stripes_are_not() -> None:
    lines = find_lines(_sign())
    assert len(lines) == 1
    line = lines[0]
    assert "HELLO" in line.text.upper()
    assert 0.05 < line.x0 < 0.2 and 0.3 < line.y0 < 0.5


def test_no_text_no_areas() -> None:
    plain = Image.new("RGB", (400, 300), (200, 200, 200))
    areas = text_areas(plain, 80, 60)
    assert not areas.found and not areas.protect.any() and not areas.split.any()
    lab = np.zeros((60, 80, 3))
    assert with_text(lab, areas) is lab


def test_letters_get_two_colours_and_thin_strokes_survive() -> None:
    areas = text_areas(_sign(), 180, 80)
    assert areas.found and areas.split.any()
    inside = areas.lab[areas.split]
    lights = inside[:, 0]
    # Exactly two colours in the lettering: cream letters, navy band.
    assert len(np.unique(np.round(lights, 3))) == 2
    assert float(np.max(lights)) > 85 and float(np.min(lights)) < 25
    # Letters are a fair part of the band, not lost to the background colour.
    share = float((lights > 50).mean())
    assert 0.12 < share < 0.6, share
    assert COVER < 0.5


def test_small_letters_ask_for_a_wider_chart() -> None:
    areas = text_areas(_sign(), 120, 53)
    assert areas.smallest is not None and areas.smallest < READABLE
    wider = areas.readable_width(120)
    assert wider is not None and wider > 120
    big = TextAreas(protect=areas.protect, split=areas.split, lab=areas.lab, lines=1, smallest=9.0)
    assert big.readable_width(120) is None


def _png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def test_create_keeps_the_lettering(client: TestClient) -> None:
    design = client.post(
        "/api/create/designs",
        files={"file": ("sign.png", _png(_sign()), "image/png")},
        data={"name": "Sign"},
    ).json()["id"]
    versions = client.post(
        f"/api/create/designs/{design}/versions",
        json={"width": 120, "presets": ["beginner", "classic"], "fabric_id": "white-aida"},
    ).json()
    for version in versions:
        assert version["text_lines"] == 1
        assert version["text_readable_width"] is not None
        assert version["text_readable_width"] > 120


def test_letters_the_colour_of_the_fabric_are_kept() -> None:
    """Cream letters on cream fabric stay bare fabric: the tidy-up mustn't fill thin
    strokes in with the background colour."""
    from app.create.pipeline import CatalogueThread, convert
    from app.create.presets import PRESETS
    from app.threads import shipped

    catalogue = [
        CatalogueThread(t.code, t.name, (t.lab[0], t.lab[1], t.lab[2])) for t in shipped("DMC")
    ]
    fabric = (93.0, 1.0, 6.0)
    lab = np.zeros((12, 20, 3))
    lab[...] = (15.0, 0.0, -12.0)  # navy band
    lab[5, 2:18] = fabric  # a one-stitch bar of letter, the fabric's colour
    keep = np.zeros((12, 20), dtype=bool)
    keep[3:9, :] = True
    from dataclasses import replace

    old = replace(PRESETS["beginner"], detail_delta_e=None)  # the tidy-up with no limit
    without = convert(lab, catalogue, old, fabric_lab=fabric)
    kept = convert(lab, catalogue, old, fabric_lab=fabric, keep=keep)
    assert (without.grid[5, 2:18] != 0).any()  # the tidy-up eats the bar...
    assert (kept.grid[5, 2:18] == 0).all()  # ...unless it's lettering
