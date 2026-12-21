"""StitchHaven: Create's speed-ups give exactly the same charts."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.create import lab as lab_module
from app.create.lab import delta_e_2000, nearest
from app.create.pipeline import CatalogueThread, Conversion
from app.create.presets import PRESETS
from app.create.text import TextAreas
from app.create.versions import Job, make_all, make_one
from app.threads import shipped


def test_nearest_in_pieces_is_the_same() -> None:
    rng = np.random.default_rng(7)
    colours = np.column_stack(
        [rng.uniform(5, 95, 30000), rng.uniform(-60, 60, 30000), rng.uniform(-60, 70, 30000)]
    )
    palette = np.array([t.lab for t in shipped("DMC")])[::4]
    whole = delta_e_2000(colours[:, None, :], palette[None, :, :])
    index, distance = nearest(colours, palette)
    assert np.array_equal(index, whole.argmin(axis=1))
    assert np.allclose(distance, whole.min(axis=1))


def test_one_colour_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STITCHHAVEN_COLOUR_THREADS", "1")
    assert lab_module._workers() == 1


def _jobs() -> list[Job]:
    image = Image.new("RGB", (320, 240), (200, 220, 240))
    draw = ImageDraw.Draw(image)
    draw.ellipse((60, 40, 260, 200), fill=(220, 120, 40))
    draw.rectangle((140, 90, 180, 150), fill=(40, 60, 120))
    w, h = 64, 48
    catalogue = [
        CatalogueThread(t.code, t.name, (t.lab[0], t.lab[1], t.lab[2])) for t in shipped("DMC")
    ]
    none = TextAreas(np.zeros((h, w), bool), np.zeros((h, w), bool), np.zeros((h, w, 3)))
    return [
        Job(image, w, h, PRESETS[n], catalogue, (95.0, 0.0, 2.0), False, False, (), None, none)
        for n in ("beginner", "classic", "detailed")
    ]


def _same(a: Conversion, b: Conversion) -> bool:
    return np.array_equal(a.grid, b.grid) and [c.code for c in a.palette] == [
        c.code for c in b.palette
    ]


def test_side_by_side_is_the_same(monkeypatch: pytest.MonkeyPatch) -> None:
    jobs = _jobs()
    one_by_one = [make_one(job) for job in jobs]
    monkeypatch.setenv("STITCHHAVEN_CREATE_PARALLEL", "true")
    side_by_side = make_all(jobs)
    assert all(_same(a, b) for a, b in zip(one_by_one, side_by_side, strict=True))


def test_parallel_can_be_turned_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STITCHHAVEN_CREATE_PARALLEL", "false")
    jobs = _jobs()[:2]
    assert all(
        _same(a, b) for a, b in zip(make_all(jobs), [make_one(j) for j in jobs], strict=True)
    )
