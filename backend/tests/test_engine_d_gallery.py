"""StitchHaven engine D: the symbol gallery, merging and splitting groups (ADR 0023).

Pictures are drawn by `tests/synth_chart.py` with the right answer known.
"""

from __future__ import annotations

import io
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from numpy.typing import NDArray
from synth_chart import draw_page, make_chart, photograph

from app.engine_d import detect_engine_d_image, gallery


def _read(style: str, seed: int) -> tuple[NDArray[np.int64], Any]:
    chart = make_chart(30, 36, 6, seed=seed)
    photo = photograph(draw_page(chart, style=style), seed=seed).image
    result = detect_engine_d_image(np.asarray(photo.convert("RGB")))
    assert result is not None and result.picture is not None and result.corners is not None
    return chart, result


def test_merge_moves_squares_and_renumbers() -> None:
    assert gallery.merge([0, 1, 2, 3, 2, 4], source=2, into=4) == [0, 1, 3, 2, 3, 3]
    assert gallery.merge([1, 2, 3], source=3, into=1) == [1, 2, 1]
    assert [gallery.renumber_after_removal(i, 2, 4) for i in (0, 1, 2, 3, 4)] == [0, 1, 3, 2, 3]


@pytest.mark.parametrize(("style", "seed"), [("symbols", 3), ("colour", 2), ("colour_only", 4)])
def test_a_merged_group_splits_back_into_its_two_halves(style: str, seed: int) -> None:
    chart, result = _read(style, seed)
    cells = np.array(result.cells)
    # The two groups the reader found, merged as if the reader had taken them for one.
    a, b = 1, 2
    joined = np.flatnonzero((cells == a) | (cells == b))
    halves = gallery.split(result.picture, result.corners, joined)
    assert halves is not None
    moved = set(halves.moved.tolist())
    group_a, group_b = set(np.flatnonzero(cells == a)), set(np.flatnonzero(cells == b))
    smaller = group_a if len(group_a) <= len(group_b) else group_b
    wrong = len(moved ^ smaller)
    assert wrong <= 0.02 * len(joined), (style, halves.by, wrong, len(joined))


def test_samples_are_a_strip_of_squares() -> None:
    _, result = _read("symbols", 3)
    members = np.flatnonzero(np.array(result.cells) == 1)
    uri = gallery.samples(result.picture, result.corners, members)
    assert uri.startswith("data:image/png;base64,")
    assert gallery.samples(result.picture, result.corners, members[:0]) == ""
    assert gallery.split(result.picture, result.corners, members[:1]) is None


def _upload(client: TestClient, style: str = "symbols", seed: int = 3) -> tuple[str, Any]:
    chart = make_chart(30, 36, 6, seed=seed)
    buffer = io.BytesIO()
    photograph(draw_page(chart, style=style), seed=seed).image.save(buffer, "JPEG", quality=88)
    job_id = client.post(
        "/api/imports", files={"file": ("chart.jpg", buffer.getvalue(), "image/jpeg")}
    ).json()["id"]
    return job_id, chart


def test_the_gallery_merge_and_split_through_the_api(client: TestClient) -> None:
    job_id, _ = _upload(client)
    job = client.get(f"/api/imports/{job_id}").json()
    before = job["config"]["palette"]
    cells = job["config"]["detected_cells"]

    groups = client.get(f"/api/imports/{job_id}/groups").json()
    assert groups["available"] is True
    assert [g["index"] for g in groups["groups"]] == list(range(1, len(before) + 1))
    assert sum(g["count"] for g in groups["groups"]) == sum(1 for c in cells if c)
    assert all(g["samples"].startswith("data:image/png") for g in groups["groups"])

    # A painted area of the removed row follows it into the row that stays.
    patched = client.patch(
        f"/api/imports/{job_id}/config",
        json={"fills": [{"x0": 0, "y0": 0, "x1": 1, "y1": 1, "palette_index": 3}]},
    )
    assert patched.status_code == 200, patched.text
    merged = client.post(f"/api/imports/{job_id}/groups/merge", json={"source": 3, "into": 1})
    assert merged.status_code == 200, merged.text
    config = merged.json()["config"]
    assert len(config["palette"]) == len(before) - 1
    assert config["fills"][0]["palette_index"] == 1
    count_1 = sum(1 for c in cells if c in (1, 3))
    assert sum(1 for c in config["detected_cells"] if c == 1) == count_1
    assert max(config["detected_cells"]) == len(before) - 1

    split = client.post(f"/api/imports/{job_id}/groups/1/split")
    assert split.status_code == 200, split.text
    config = split.json()["config"]
    assert len(config["palette"]) == len(before)
    new = config["palette"][-1]
    assert new["code"] == "" and new["symbol_svg"].startswith("<svg")
    assert new["symbol_key"] not in {e["symbol_key"] for e in config["palette"][:-1]}
    after = np.array(config["detected_cells"])
    original = np.array(cells)
    smaller = 1 if (original == 1).sum() <= (original == 3).sum() else 3
    assert np.sum((after == len(before)) != (original == smaller)) <= 0.02 * count_1


def test_the_gallery_refuses_other_imports(client: TestClient) -> None:
    job_id, _ = _upload(client)
    bad = client.post(f"/api/imports/{job_id}/groups/merge", json={"source": 2, "into": 2})
    assert bad.status_code == 400 and "import_group_not_found" in bad.text
    assert client.post(f"/api/imports/{job_id}/groups/99/split").status_code == 400


def test_black_symbols_split_by_shape_not_colour() -> None:
    _, result = _read("symbols", 3)
    cells = np.array(result.cells)
    halves = gallery.split(
        result.picture, result.corners, np.flatnonzero((cells == 1) | (cells == 2))
    )
    assert halves is not None and halves.by == "symbol"


def test_a_colour_charts_new_row_gets_the_measured_colour(client: TestClient) -> None:
    job_id, _ = _upload(client, style="colour_only", seed=4)
    client.post(f"/api/imports/{job_id}/groups/merge", json={"source": 2, "into": 1})
    config = client.post(f"/api/imports/{job_id}/groups/1/split").json()["config"]
    new = config["palette"][-1]
    assert new["name"].startswith("Colour")
    # Close to one of the threads the chart was drawn with (the photo's light varies).
    measured = np.array([int(new["rgb_hex"][i : i + 2], 16) for i in (1, 3, 5)])
    threads = draw_page(make_chart(30, 36, 6, seed=4), style="colour_only").threads
    assert min(np.abs(measured - np.array(t[2])).max() for t in threads) <= 40
