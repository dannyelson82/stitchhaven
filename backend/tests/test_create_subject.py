"""StitchHaven: Create mode's subject finder (ADR 0027)."""

from __future__ import annotations

import io

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.create import subject
from app.create.subject import MIN_PIECE, at_stitches, background, subject_box, weight

needs_model = pytest.mark.skipif(subject.model_path() is None, reason="subject model not installed")


def _bird() -> Image.Image:
    """A small dark-orange bird shape on a big pale field, like swans on snow."""
    image = Image.new("RGB", (640, 480), (214, 222, 230))
    draw = ImageDraw.Draw(image)
    draw.ellipse((360, 250, 480, 320), fill=(196, 92, 40))  # body
    draw.ellipse((450, 215, 495, 255), fill=(196, 92, 40))  # head
    draw.polygon([(492, 230), (520, 238), (492, 245)], fill=(240, 180, 40))  # beak
    draw.ellipse((470, 225, 478, 233), fill=(10, 10, 10))  # eye
    return image


def test_weight_favours_the_subject() -> None:
    assert weight(None) is None
    score = np.array([[0.0, 0.5, 1.0]], np.float32)
    assert weight(score).tolist() == [[1.0, 1.5, 2.0]]  # type: ignore[union-attr]


def test_background_tidies_specks() -> None:
    score = np.zeros((20, 20), np.float32)
    score[5:15, 5:15] = 1.0  # the subject
    score[9, 9] = 0.0  # a speck of "background" inside it
    score[1, 18] = 1.0  # a speck of "subject" in the background
    bg = background(score)
    assert not bg[5:15, 5:15].any()
    assert bg[1, 18] and bg[0, 0]
    assert MIN_PIECE > 1


def test_at_stitches_averages() -> None:
    score = np.zeros((320, 320), np.float32)
    score[:, 160:] = 1.0
    small = at_stitches(score, 10, 6)
    assert small.shape == (6, 10)
    assert float(np.max(small[:, :4])) < 0.1 and float(np.min(small[:, 6:])) > 0.9


def test_no_model_means_no_subject(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STITCHHAVEN_SUBJECT_MODEL", "/nonexistent/u2net.onnx")
    assert subject.subject_map(_bird(), 40, 30) is None
    assert subject_box(_bird()) is None


@needs_model
def test_the_model_finds_the_bird() -> None:
    box = subject_box(_bird())
    assert box is not None
    x, y, w, h = box
    # Around the bird (x 360–520, y 215–320 of 640 × 480), not the whole picture.
    assert 0.45 < x < 0.6 and 0.35 < y < 0.5 and w < 0.4 and h < 0.4
    score = subject.subject_map(_bird(), 64, 48)
    assert score is not None
    assert score[28, 42] > 0.5 and score[5, 5] < 0.2  # the body, a corner


def _png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


@needs_model
def test_crop_to_the_subject_and_leave_the_background(client: TestClient) -> None:
    design = client.post(
        "/api/create/designs",
        files={"file": ("bird.png", _png(_bird()), "image/png")},
        data={"name": "Bird"},
    ).json()["id"]
    found = client.get(f"/api/create/designs/{design}/subject").json()
    assert found["found"] and found["crop"]["w"] < 0.4
    versions = client.post(
        f"/api/create/designs/{design}/versions",
        json={
            "crop": found["crop"],
            "width": 60,
            "remove_background": True,
            "presets": ["classic"],
        },
    ).json()
    import base64

    from app.codec import decode_uint16_layer

    v = versions[0]
    grid = np.array(decode_uint16_layer(base64.b64decode(v["grid"]))).reshape(
        v["height"], v["width"]
    )
    assert grid[0, 0] == 0 and grid[-1, 0] == 0  # corners: bare fabric
    assert (grid > 0).mean() > 0.3  # the bird fills much of the cropped chart


def test_no_subject_route_without_the_model(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STITCHHAVEN_SUBJECT_MODEL", "/nonexistent/u2net.onnx")
    design = client.post(
        "/api/create/designs",
        files={"file": ("bird.png", _png(_bird()), "image/png")},
        data={"name": "Bird"},
    ).json()["id"]
    assert client.get(f"/api/create/designs/{design}/subject").json() == {
        "found": False,
        "crop": None,
    }
