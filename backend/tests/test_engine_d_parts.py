"""StitchHaven: a chart read from several photos (ADR 0024), on generated charts."""

from __future__ import annotations

import numpy as np
import pytest
from fastapi.testclient import TestClient
from synth_chart import draw_page, make_chart, photograph

from app.engine_d.parts import detect_parts_images

CHART = make_chart(44, 56, 10, seed=11)
QUARTERS = [(0, 26, 0, 32), (0, 26, 26, 56), (20, 44, 0, 32), (20, 44, 26, 56)]


def _photos(
    pieces: list[tuple[int, int, int, int]], style: str = "symbols", tilt: float = 0.05
) -> list[np.ndarray]:
    out = []
    for n, (r0, r1, c0, c1) in enumerate(pieces):
        page = draw_page(CHART[r0:r1, c0:c1], cell=26, style=style, legend=False, seed=n)
        shot = photograph(page, seed=30 + n, tilt=tilt + 0.02 * n)
        out.append(np.asarray(shot.image.convert("RGB")))
    return out


def _wrong(cells: list[int], rows: int, cols: int) -> int:
    got = np.array(cells).reshape(rows, cols)
    mapping = {}
    for g in np.unique(got):
        values, counts = np.unique(CHART[got == g], return_counts=True)
        mapping[int(g)] = int(values[np.argmax(counts)])
    return int((np.vectorize(mapping.get)(got) != CHART).sum())


@pytest.mark.parametrize("style", ["symbols", "colour"])
def test_four_photos_at_different_angles_join_into_the_chart(style: str) -> None:
    photos = _photos(QUARTERS, style)
    read = detect_parts_images(photos[::-1])  # in any order
    assert read is not None
    result = read.result
    assert (result.rows, result.columns) == CHART.shape
    assert all(p.joined for p in read.placements)
    assert _wrong(result.cells, result.rows, result.columns) == 0
    assert len(result.uncertain_cells) <= 0.01 * CHART.size
    assert result.picture is not None and result.corners is not None
    assert result.picture.shape[:2] == (CHART.shape[0] * read.px, CHART.shape[1] * read.px)
    codes = [w.code for w in result.warnings]
    assert "detection.d_parts_summary" in codes and "detection.d_parts_not_joined" not in codes


def test_a_steep_photo_still_joins() -> None:
    pieces = [(0, 44, 0, 32), (0, 44, 24, 56)]
    photos = _photos(pieces[:1]) + [
        np.asarray(
            photograph(
                draw_page(CHART[0:44, 24:56], cell=26, legend=False), seed=41, tilt=0.14
            ).image.convert("RGB")
        )
    ]
    read = detect_parts_images(photos)
    assert read is not None and all(p.joined for p in read.placements)
    assert (read.result.rows, read.result.columns) == CHART.shape
    assert _wrong(read.result.cells, read.result.rows, read.result.columns) == 0


def test_pages_that_dont_overlap_are_set_side_by_side_for_the_user() -> None:
    read = detect_parts_images(_photos([(0, 44, 0, 28), (0, 44, 28, 56)]))
    assert read is not None
    assert [p.joined for p in read.placements] == [False, False]
    # Laid out left to right, in the order given: here that's already right.
    assert (read.placements[1].row, read.placements[1].col) == (0, 28)
    assert "detection.d_parts_not_joined" in [w.code for w in read.result.warnings]


def test_a_photo_without_a_grid_is_skipped_and_named() -> None:
    blank = np.full((900, 1200, 3), 200, dtype=np.uint8)
    read = detect_parts_images([*_photos(QUARTERS[:2]), blank])
    assert read is not None and read.skipped == [2]
    warning = next(w for w in read.result.warnings if w.code == "detection.d_parts_no_grid")
    assert warning.params == {"photos": "3"}


def _jpeg(picture: np.ndarray) -> bytes:
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.fromarray(picture).save(buffer, "JPEG", quality=90)
    return buffer.getvalue()


def test_photos_join_and_move_through_the_api(client: TestClient) -> None:
    photos = [_jpeg(p) for p in _photos(QUARTERS)]
    job_id = client.post(
        "/api/imports", files={"file": ("part1.jpg", photos[0], "image/jpeg")}
    ).json()["id"]
    job = client.get(f"/api/imports/{job_id}").json()
    assert job["detection"]["grid_type"] == "D"
    assert (job["config"]["rows"], job["config"]["columns"]) == (26, 32)

    files = [
        ("photos", (f"part{n}.jpg", data, "image/jpeg")) for n, data in enumerate(photos[1:], 2)
    ]
    answer = client.post(f"/api/imports/{job_id}/parts", files=files)
    assert answer.status_code == 200, answer.text
    layout = answer.json()
    assert (layout["rows"], layout["columns"]) == CHART.shape
    assert [(p["row"], p["col"]) for p in layout["parts"]] == [(0, 0), (0, 26), (20, 0), (20, 26)]
    assert all(p["joined"] and p["thumbnail"].startswith("data:image/png") for p in layout["parts"])
    job = client.get(f"/api/imports/{job_id}").json()
    config = job["config"]
    assert (config["rows"], config["columns"]) == CHART.shape
    assert _wrong(config["detected_cells"], *CHART.shape) == 0
    assert client.get(f"/api/imports/{job_id}/parts").json() == layout
    groups = client.get(f"/api/imports/{job_id}/groups")
    assert groups.status_code == 200  # the gallery works on the joined picture

    # Moving photo 4 one square right widens the chart by one column.
    moved = client.put(f"/api/imports/{job_id}/parts/4", json={"row": 20, "col": 27})
    assert moved.status_code == 200, moved.text
    assert moved.json()["columns"] == CHART.shape[1] + 1
    assert client.get(f"/api/imports/{job_id}").json()["config"]["columns"] == CHART.shape[1] + 1
    back = client.put(f"/api/imports/{job_id}/parts/4", json={"row": 20, "col": 26}).json()
    assert back["columns"] == CHART.shape[1]
    job = client.get(f"/api/imports/{job_id}").json()
    assert _wrong(job["config"]["detected_cells"], *CHART.shape) == 0

    assert (
        client.put(f"/api/imports/{job_id}/parts/9", json={"row": 0, "col": 0}).status_code == 404
    )
    # After merging two groups, moving a photo would undo the merge: refused.
    client.post(f"/api/imports/{job_id}/groups/merge", json={"source": 2, "into": 1})
    refused = client.put(f"/api/imports/{job_id}/parts/1", json={"row": 0, "col": 0})
    assert (
        refused.status_code == 400
        and refused.json()["detail"]["code"] == "import_parts_groups_changed"
    )


def test_parts_need_a_photo_import_and_photos(client: TestClient) -> None:
    job_id = client.post(
        "/api/imports", files={"file": ("part1.jpg", _jpeg(_photos(QUARTERS[:1])[0]), "image/jpeg")}
    ).json()["id"]
    empty = client.post(f"/api/imports/{job_id}/parts", files=[])
    assert empty.status_code in (400, 422)
    assert client.get(f"/api/imports/{job_id}/parts").status_code == 404
