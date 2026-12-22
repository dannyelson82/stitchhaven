"""StitchHaven: Create never squashes or stretches the picture."""

from __future__ import annotations

import io

from fastapi.testclient import TestClient
from PIL import Image


def _design(client: TestClient, size: tuple[int, int]) -> str:
    out = io.BytesIO()
    Image.new("RGB", size, (200, 120, 60)).save(out, format="PNG")
    response = client.post(
        "/api/create/designs",
        files={"file": ("p.png", out.getvalue(), "image/png")},
        data={"name": "Poster"},
    )
    return str(response.json()["id"])


def test_a_tall_poster_gets_narrower_not_squashed(client: TestClient) -> None:
    design = _design(client, (768, 1024))  # 3 × 4
    sized = client.post(f"/api/create/designs/{design}/fabrics", json={"width": 900}).json()
    assert (sized["width"], sized["height"]) == (750, 1000)
    versions = client.post(
        f"/api/create/designs/{design}/versions",
        json={"width": 900, "presets": ["beginner"]},
    ).json()
    assert (versions[0]["width"], versions[0]["height"]) == (750, 1000)


def test_a_shape_that_fits_is_kept(client: TestClient) -> None:
    design = _design(client, (768, 1024))
    sized = client.post(f"/api/create/designs/{design}/fabrics", json={"width": 300}).json()
    assert (sized["width"], sized["height"]) == (300, 400)


def test_a_very_wide_picture_is_trimmed_not_stretched(client: TestClient) -> None:
    design = _design(client, (2000, 100))  # 20 × 1
    sized = client.post(f"/api/create/designs/{design}/fabrics", json={"width": 100}).json()
    assert (sized["width"], sized["height"]) == (100, 20)
