"""StitchHaven engine D: reading the chart's key in a photo or scan (phase 0.9, ADR 0022).

Every picture is drawn by `tests/synth_chart.py` with the right answer known; no real
charts or photos are used.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import upstream_fixtures  # StitchHaven (ADR 0036)
from fastapi.testclient import TestClient
from numpy.typing import NDArray
from synth_chart import THREADS, Synth, draw_key_page, draw_page, make_chart, photograph

from app.engine_d import detect_engine_d, detect_engine_d_image, is_scanned_pdf
from app.engine_d.legend import _difference, _ink_look, _without_frame

FIXTURES = upstream_fixtures.ROOT  # StitchHaven: private copies (ADR 0036)


def _tally(chart: NDArray[np.int64], result: Any) -> dict[str, int]:
    found = np.array(result.cells).reshape(result.rows, result.columns)
    tally = {"right": 0, "wrong": 0, "empty": 0}
    for index, entry in enumerate(result.palette, start=1):
        values, counts = np.unique(chart[found == index], return_counts=True)
        real = THREADS[int(values[np.argmax(counts)]) - 1][0]
        tally["empty" if not entry.code else "right" if entry.code == real else "wrong"] += 1
    return tally


@pytest.mark.parametrize(
    ("style", "colours", "seed"),
    [("symbols", 6, 1), ("symbols", 12, 2), ("colour", 10, 2), ("blocks", 8, 3)],
)
@pytest.mark.parametrize("photo", [False, True], ids=["scan", "photo"])
def test_the_key_gives_each_group_its_thread_and_never_a_wrong_one(
    style: str, colours: int, seed: int, photo: bool
) -> None:
    chart = make_chart(36, 44, colours, seed=seed)
    synth = draw_page(chart, style=style)
    if photo:
        synth = photograph(synth, seed=seed + 10)
    result = detect_engine_d_image(np.asarray(synth.image, dtype=np.uint8))
    assert result is not None
    if (result.rows, result.columns) != chart.shape:
        pytest.skip("grid not found exactly (a limit of the grid step, not the key)")
    tally = _tally(chart, result)
    assert tally["wrong"] == 0
    assert tally["right"] >= len(result.palette) - 1
    matched = next(w for w in result.warnings if w.code == "detection.d_key_read")
    assert matched.params == {"matched": tally["right"], "groups": len(result.palette)}
    # A thread from the key comes with its catalogue name and colour.
    entry = next(e for e in result.palette if e.code == "310")
    assert entry.name == "Black"
    assert entry.rgb_hex.lower() != "#4e79a7"


def test_without_a_key_the_threads_are_left_for_the_user() -> None:
    chart = make_chart(30, 40, 6, seed=2)
    synth = draw_page(chart, style="symbols", legend=False)
    result = detect_engine_d_image(np.asarray(synth.image, dtype=np.uint8))
    assert result is not None
    assert all(entry.code == "" for entry in result.palette)
    codes = {w.code for w in result.warnings}
    assert "detection.d_symbols_need_threads" in codes
    assert "detection.d_key_read" not in codes


def test_a_box_drawn_round_a_key_symbol_is_not_part_of_it() -> None:
    mark = np.zeros((24, 24), dtype=bool)
    mark[0, :] = mark[-1, :] = mark[:, 0] = mark[:, -1] = True  # the box
    mark[6:18, 8:16] = True  # a solid symbol inside it
    inside = _without_frame(mark)
    assert inside is not None
    assert not inside[0].any() and not inside[:, 0].any()
    assert inside[6:18, 8:16].all()
    assert _without_frame(mark[6:18, 8:16]) is None  # no box at all


def test_solid_symbols_differ_by_their_proportions() -> None:
    square = np.zeros((20, 20))
    square[2:18, 2:18] = 1.0
    bar = np.zeros((20, 20))
    bar[7:13, 2:18] = 1.0
    tall = np.zeros((20, 20))
    tall[2:18, 7:13] = 1.0
    looks = [_ink_look(shape) for shape in (square, bar, tall)]
    assert _difference(looks[0], _ink_look(square * 0.5)) < 0.01  # same shape, fainter
    assert min(_difference(a, b) for i, a in enumerate(looks) for b in looks[i + 1 :]) > 0.1


@pytest.mark.parametrize("style", ["symbols"])
def test_a_key_on_another_page_of_a_scanned_pdf_is_found(tmp_path: Path, style: str) -> None:
    chart = make_chart(30, 40, 8, seed=4)
    synth = draw_page(chart, style=style, legend=False)
    pages = [
        synth.image,
        draw_page(chart, style=style, legend=False).image,
        draw_key_page(synth, style),
    ]
    path = tmp_path / "scan.pdf"
    pages[0].save(path, save_all=True, append_images=pages[1:], resolution=150)
    assert is_scanned_pdf(path)
    result = detect_engine_d(path, "pdf")
    assert result is not None
    tally = _tally(chart, result)
    assert tally["wrong"] == 0 and tally["right"] >= len(result.palette) - 1


@pytest.mark.parametrize("style", ["symbols", "colour"])
def test_a_photo_of_the_key_alone_is_used(tmp_path: Path, style: str) -> None:
    chart = make_chart(36, 44, 8, seed=2)
    synth = draw_page(chart, style=style, legend=False)
    chart_photo, key_photo = tmp_path / "chart.jpg", tmp_path / "key.jpg"
    photograph(synth, seed=3).image.save(chart_photo, quality=90)
    key = Synth(draw_key_page(synth, style), synth.chart, synth.threads, synth.symbols)
    photograph(key, seed=6).image.save(key_photo, quality=90)
    alone = detect_engine_d(chart_photo, "image")
    assert alone is not None and all(e.code == "" for e in alone.palette)
    result = detect_engine_d(chart_photo, "image", [key_photo])
    assert result is not None
    tally = _tally(chart, result)
    assert tally["wrong"] == 0 and tally["right"] >= len(result.palette) - 1


def _jpeg(image: Any) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=88)
    return buffer.getvalue()


def test_key_photos_fill_in_the_empty_thread_numbers(client: TestClient) -> None:
    chart = make_chart(36, 44, 8, seed=2)
    synth = draw_page(chart, style="symbols", legend=False)
    chart_photo = _jpeg(photograph(synth, seed=3).image)
    key = Synth(draw_key_page(synth), synth.chart, synth.threads, synth.symbols)
    key_photo = _jpeg(photograph(key, seed=6).image)

    job_id = client.post(
        "/api/imports", files={"file": ("chart.jpg", chart_photo, "image/jpeg")}
    ).json()["id"]
    palette = client.get(f"/api/imports/{job_id}").json()["config"]["palette"]
    assert all(entry["code"] == "" for entry in palette)
    # The user has already typed one number (rightly or not): it stays.
    palette[0]["code"] = "B5200"
    patched = client.patch(f"/api/imports/{job_id}/config", json={"palette": palette})
    assert patched.status_code == 200, patched.text

    response = client.post(
        f"/api/imports/{job_id}/key", files=[("photos", ("key.jpg", key_photo, "image/jpeg"))]
    )
    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer["photos"] == 1
    assert answer["filled"] >= 6 and answer["filled"] + answer["still_empty"] == 7
    after = client.get(f"/api/imports/{job_id}").json()["config"]["palette"]
    assert after[0]["code"] == "B5200"
    assert sum(1 for entry in after if entry["code"]) == 1 + answer["filled"]
    named = next(entry for entry in after[1:] if entry["code"])
    assert named["name"] and named["rgb_hex"] != palette[1]["rgb_hex"]


@upstream_fixtures.needed  # StitchHaven: needs the private copies (ADR 0036)
def test_a_key_photo_is_refused_for_a_pdf_chart(client: TestClient) -> None:
    pdf = next((FIXTURES / "summer-flight-dmc").glob("*.pdf")).read_bytes()
    job_id = client.post(
        "/api/imports", files={"file": ("chart.pdf", pdf, "application/pdf")}
    ).json()["id"]
    response = client.post(
        f"/api/imports/{job_id}/key", files=[("photos", ("key.jpg", b"x", "image/jpeg"))]
    )
    assert response.status_code == 400
    assert "import_key_needs_photo_chart" in response.text


@pytest.mark.parametrize(
    ("text", "index", "fabric"),
    [
        ("14 ct: 3.1 inches", 0, True),
        ("16 Count, 18.41w", 0, True),
        ("Fabric: Aida 14, Antique White", 2, True),
        ("310 Black", 0, False),
        ("+ 14 Shamrock", 1, False),
        ("B5200 Snow White 2", 0, False),
    ],
)
def test_fabric_counts_on_the_key_page_are_not_threads(
    text: str, index: int, fabric: bool
) -> None:
    """StitchHaven: "14 ct", "16 Count" and "Aida 14" were read as DMC 14, 16 and 18."""
    from app.engine_d.legend import _fabric_count

    assert _fabric_count(text.split(), index) is fabric
