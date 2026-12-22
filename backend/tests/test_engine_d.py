"""StitchHaven engine D: charts from photos and scans (phase 0.9, ADR 0015).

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
from PIL import Image
from synth_chart import THREADS, Synth, draw_page, make_chart, photograph

from app.engine_d import detect_engine_d_image, is_scanned_pdf
from app.engine_d.grid import Grid

FIXTURES = upstream_fixtures.ROOT  # StitchHaven: private copies (ADR 0036)


def _wrong(truth: NDArray[np.int64], found: NDArray[np.int64]) -> int:
    """Squares in the wrong group, matching each found group to the thread most of its
    squares really are (group numbers are arbitrary)."""
    mapping = {}
    for group in np.unique(found):
        values, counts = np.unique(truth[found == group], return_counts=True)
        mapping[int(group)] = int(values[np.argmax(counts)])
    predicted = np.vectorize(mapping.get)(found)
    return int((predicted != truth).sum())


def _codes(truth: NDArray[np.int64], found: NDArray[np.int64], result: Any) -> dict[str, int]:
    """How many palette entries got the right thread number from the key."""
    tally = {"right": 0, "wrong": 0, "empty": 0}
    for index, entry in enumerate(result.palette, start=1):
        values, counts = np.unique(truth[found == index], return_counts=True)
        real = THREADS[int(values[np.argmax(counts)]) - 1][0]
        tally["empty" if not entry.code else "right" if entry.code == real else "wrong"] += 1
    return tally


def _read(synth: Synth) -> tuple[Any, NDArray[np.int64]]:
    result = detect_engine_d_image(np.asarray(synth.image, dtype=np.uint8))
    assert result is not None
    found = np.array(result.cells).reshape(result.rows, result.columns)
    return result, found


@pytest.mark.parametrize("style", ["symbols", "colour"])
@pytest.mark.parametrize("photo", [False, True], ids=["scan", "photo"])
def test_symbol_and_colour_charts_are_read_exactly(style: str, photo: bool) -> None:
    chart = make_chart(40, 50, 10, seed=3)
    synth = draw_page(chart, style=style)
    if photo:
        synth = photograph(synth, seed=4)
    result, found = _read(synth)
    assert (result.rows, result.columns) == chart.shape
    assert len(result.palette) == 10
    assert _wrong(chart, found) == 0
    assert all(entry.symbol_svg for entry in result.palette)
    # The page's key gives every group its thread (ADR 0022).
    assert _codes(chart, found, result) == {"right": 10, "wrong": 0, "empty": 0}
    codes = {w.code for w in result.warnings}
    assert ("detection.d_page_straightened" in codes) == photo
    assert "detection.d_key_read" in codes
    assert "detection.d_symbols_need_threads" not in codes


def test_a_different_photo_and_chart_size() -> None:
    chart = make_chart(60, 45, 8, seed=11)
    synth = photograph(draw_page(chart, style="symbols", cell=30), seed=12, tilt=0.04, blur=1.0)
    result, found = _read(synth)
    assert (result.rows, result.columns) == chart.shape
    assert _wrong(chart, found) == 0


def test_colour_blocks_without_symbols() -> None:
    """Only a near-white thread printed without a symbol can't be told from fabric."""
    chart = make_chart(40, 50, 10, seed=3)
    result, found = _read(photograph(draw_page(chart, style="blocks"), seed=4))
    white = int(np.flatnonzero([t[0] == "3865" for t in THREADS])[0]) + 1
    assert _wrong(chart, found) <= int((chart == white).sum())
    assert result.palette[0].rgb_hex.startswith("#")


def test_two_threads_printed_in_the_same_colour_are_split_by_symbol(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    same = list(THREADS)
    same[1] = ("817", "Coral Red", THREADS[0][2])  # same colour as thread 1, other symbol
    monkeypatch.setattr("synth_chart.THREADS", same)
    chart = make_chart(40, 50, 6, seed=5)
    result, found = _read(draw_page(chart, style="colour"))
    assert len(result.palette) == 6
    # A few squares may go to the wrong one of the two, but only ones marked unsure.
    unsure = np.zeros(chart.size, dtype=bool)
    unsure[result.uncertain_cells] = True
    sure = ~unsure.reshape(chart.shape)
    assert _wrong(chart, found) <= chart.size // 200
    assert _wrong(chart[sure], found[sure]) == 0


def test_a_picture_without_a_grid_gives_nothing() -> None:
    rng = np.random.default_rng(1)
    noise = (rng.random((600, 800, 3)) * 255).astype(np.uint8)
    assert detect_engine_d_image(noise) is None
    blank = np.full((600, 800, 3), 240, dtype=np.uint8)
    assert detect_engine_d_image(blank) is None


def test_grid_corners_follow_leaning_lines() -> None:
    grid = Grid(
        xs=[10.0, 20.0],
        ys=[5.0, 15.0],
        regularity=1.0,
        x_slopes=[0.1, 0.1],
        y_slopes=[0.0, 0.0],
        centre=(0.0, 0.0),
    )
    x, y = grid.corner(1, 0)
    assert y == pytest.approx(15.0)
    assert x == pytest.approx(10.0 + 0.1 * 15.0)


@upstream_fixtures.needed  # StitchHaven: needs the private copies (ADR 0036)
def test_scanned_pdfs_are_recognised(tmp_path: Path) -> None:
    chart = make_chart(20, 20, 4, seed=1)
    scan = tmp_path / "scan.pdf"
    photograph(draw_page(chart), seed=2).image.save(scan, format="PDF", resolution=150)
    assert is_scanned_pdf(scan)
    vector = next(FIXTURES.glob("cafe-brasserie-charting-export/*.pdf"))
    assert not is_scanned_pdf(vector)


def test_an_uploaded_photo_prefills_the_import_wizard(client: TestClient) -> None:
    chart = make_chart(30, 35, 6, seed=8)
    buffer = io.BytesIO()
    photograph(draw_page(chart), seed=9).image.save(buffer, format="JPEG", quality=85)
    response = client.post(
        "/api/imports", files={"file": ("chart.jpg", buffer.getvalue(), "image/jpeg")}
    )
    assert response.status_code == 200, response.text
    job = client.get(f"/api/imports/{response.json()['id']}").json()
    assert job["detecting"] is False
    assert job["detection"]["grid_type"] == "D"
    config = job["config"]
    assert (config["rows"], config["columns"]) == chart.shape
    assert len(config["palette"]) == 6
    assert config["palette"][0]["symbol_svg"].startswith("<svg")
    found = np.array(config["detected_cells"]).reshape(chart.shape)
    assert _wrong(chart, found) == 0


def test_a_plain_photo_upload_still_works_by_hand(client: TestClient) -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), (200, 120, 80)).save(buffer, format="PNG")
    response = client.post(
        "/api/imports", files={"file": ("photo.png", buffer.getvalue(), "image/png")}
    )
    job = client.get(f"/api/imports/{response.json()['id']}").json()
    assert job["detecting"] is False
    assert job["detection"] is None
    assert job["config"]["columns"] is None


def test_thirty_symbols_with_lookalike_outlines_from_a_photo() -> None:
    """Includes ♣/♧, ♠/♤, ■/□ and ♡: lookalikes may be marked unsure, never wrong."""
    chart = make_chart(80, 70, 30, seed=6)
    image = photograph(draw_page(chart, style="symbols", cell=28), seed=3).image
    result, found = _read(Synth(image, chart, [], []))
    assert (result.rows, result.columns) == chart.shape
    assert len(result.palette) == 30
    assert _wrong(chart, found) == 0


def test_a_small_photo_asks_for_a_closer_one() -> None:
    chart = make_chart(30, 40, 8, seed=21)
    image = photograph(draw_page(chart), seed=22).image
    image.thumbnail((1000, 1000))
    result = detect_engine_d_image(np.asarray(image, dtype=np.uint8))
    assert result is not None
    assert "detection.d_small_squares" in {w.code for w in result.warnings}
