"""StitchHaven: progress from screenshots and highlighted paper charts (phase 0.8, ADR 0014).

All pictures are drawn here (synthetic): no real charts or photos in the repo.
"""

from __future__ import annotations

import base64
import io
import json
from collections.abc import Iterator

import numpy as np
import pytest
from fastapi.testclient import TestClient
from numpy.typing import NDArray
from PIL import Image, ImageDraw, ImageFilter

from app.codec import decode_uint16_layer, get_bit
from app.create.lab import srgb8_to_lab
from app.db import get_session_factory
from app.models import ProgressEvent
from app.progress_import.detect import (
    detect_paper,
    detect_screenshot,
    otsu,
    suggest_shift,
)
from app.progress_import.geometry import GeometryError, homography, sample_cells
from app.seed import DEMO_PATTERN_ID, seed_demo_pattern

P = f"/api/patterns/{DEMO_PATTERN_ID}"
COLOURS = [(0, 0, 0), (200, 30, 40), (40, 120, 200), (240, 200, 60), (60, 160, 80)]


def _chart(rows: int, cols: int, seed: int = 1) -> NDArray[np.int64]:
    rng = np.random.default_rng(seed)
    chart = rng.integers(1, len(COLOURS), size=(rows, cols))
    chart[rng.random((rows, cols)) < 0.08] = 0  # a few empty squares
    return chart


def _done(chart: NDArray[np.int64], seed: int = 2) -> NDArray[np.bool_]:
    rng = np.random.default_rng(seed)
    done = rng.random(chart.shape) < 0.45
    done[: chart.shape[0] // 3, :] = True  # a finished block, as when stitching
    return done & (chart > 0)


def _screenshot(
    chart: NDArray[np.int64],
    done: NDArray[np.bool_],
    *,
    cell: int = 14,
    margin: int = 37,
    dark: bool = False,
    palette: list[tuple[int, int, int]] = COLOURS,
) -> tuple[Image.Image, list[list[float]]]:
    rows, cols = chart.shape
    background = (28, 28, 30) if dark else (255, 255, 255)
    ink = (235, 235, 235) if dark else (20, 20, 20)
    image = Image.new("RGB", (cols * cell + 2 * margin, rows * cell + 2 * margin + 60), background)
    draw = ImageDraw.Draw(image)
    top = margin + 60  # an app toolbar above the chart
    draw.rectangle((0, 0, image.width, 50), fill=(90, 90, 200))
    for r in range(rows):
        for c in range(cols):
            x, y = margin + c * cell, top + r * cell
            if chart[r, c] and done[r, c]:
                draw.rectangle((x, y, x + cell, y + cell), fill=palette[chart[r, c]])
            elif chart[r, c]:
                k = int(chart[r, c])  # a different little symbol per colour
                if k % 2:
                    draw.line((x + 4, y + 4, x + cell - 4, y + cell - 4), fill=ink, width=2)
                    draw.line((x + 4, y + cell - 4, x + cell - 4, y + 4), fill=ink, width=2)
                else:
                    draw.ellipse((x + 4, y + 4, x + cell - 4, y + cell - 4), outline=ink, width=2)
    for r in range(rows + 1):
        draw.line((margin, top + r * cell, margin + cols * cell, top + r * cell), fill=(150,) * 3)
    for c in range(cols + 1):
        draw.line((margin + c * cell, top, margin + c * cell, top + rows * cell), fill=(150,) * 3)
    w, h = image.width - 1, image.height - 1
    x0, x1 = margin / w, (margin + cols * cell) / w
    y0, y1 = top / h, (top + rows * cell) / h
    return image, [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _paper_photo(
    chart: NDArray[np.int64], done: NDArray[np.bool_]
) -> tuple[Image.Image, list[list[float]]]:
    """A printed symbol chart with yellow highlighter, photographed at an angle, with
    uneven light and a little blur."""
    rows, cols = chart.shape
    cell, margin = 18, 40
    flat, _ = _screenshot(chart, np.zeros_like(done), cell=cell, margin=margin)
    pixels = np.asarray(flat, dtype=np.float64)
    top = margin + 60
    tint = np.array([1.0, 0.97, 0.45])  # highlighter multiplies the paper colour
    for r, c in zip(*np.nonzero(done), strict=True):
        y, x = top + r * cell, margin + c * cell
        pixels[y + 1 : y + cell, x + 1 : x + cell] *= tint
    # A slightly warm photo, lit from the left.
    gradient = np.linspace(1.0, 0.82, pixels.shape[1])[None, :, None]
    pixels = pixels * gradient * np.array([1.0, 0.97, 0.92])
    photo = Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8))
    # Perspective: the far edge is narrower.
    w, h = photo.size
    src = [
        (margin, top),
        (margin + cols * cell, top),
        (margin + cols * cell, top + rows * cell),
        (margin, top + rows * cell),
    ]
    dst = [(70, 50), (w - 40, 80), (w - 10, h - 20), (20, h - 60)]
    coeffs = _perspective_coeffs(dst, [(0, 0), (w, 0), (w, h), (0, h)])
    # Map the whole page: output pixel (x, y) comes from input (X, Y).
    warped = photo.transform(
        (w, h),
        Image.Transform.PERSPECTIVE,
        coeffs,
        Image.Resampling.BILINEAR,
        fillcolor=(90, 70, 50),
    ).filter(ImageFilter.GaussianBlur(0.7))
    inverse = np.linalg.inv(np.array([*coeffs, 1.0]).reshape(3, 3))
    corners = []
    for x, y in src:
        u, v, s = inverse @ np.array([x, y, 1.0])
        corners.append([u / s / (w - 1), v / s / (h - 1)])
    return warped, corners


def _perspective_coeffs(
    out_pts: list[tuple[int, int]], in_pts: list[tuple[int, int]]
) -> list[float]:
    """PIL coefficients: output point → input point."""
    a, b = [], []
    for (x, y), (u, v) in zip(out_pts, in_pts, strict=True):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        b.append(u)
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        b.append(v)
    return list(np.linalg.solve(np.array(a, dtype=float), np.array(b, dtype=float)))


def _samples(image: Image.Image, corners: list[list[float]], rows: int, cols: int):  # type: ignore[no-untyped-def]
    pixels = np.asarray(image, dtype=np.uint8)
    points = tuple((p[0], p[1]) for p in corners)
    return srgb8_to_lab(sample_cells(pixels, points, rows, cols))  # type: ignore[arg-type]


def _chart_lab(chart: NDArray[np.int64]) -> NDArray[np.float64]:
    table = srgb8_to_lab(np.array(COLOURS, dtype=np.uint8))
    lab = table[chart].astype(float)
    lab[chart == 0] = np.nan
    return lab


# -- pure parts -------------------------------------------------------------------


def test_otsu_splits_two_groups() -> None:
    values = np.concatenate([np.full(50, 0.2), np.full(30, 0.95)])
    assert 0.2 < otsu(values) <= 0.95


def test_homography_maps_the_unit_square_onto_the_corners() -> None:
    corners = np.array([[10.0, 20.0], [110.0, 25.0], [100.0, 130.0], [5.0, 120.0]])
    h = homography(corners)
    for (u, v), (x, y) in zip([(0, 0), (1, 0), (1, 1), (0, 1)], corners, strict=True):
        p = h @ np.array([u, v, 1.0])
        assert p[0] / p[2] == pytest.approx(x) and p[1] / p[2] == pytest.approx(y)


def test_corners_out_of_order_are_refused() -> None:
    pixels = np.zeros((50, 50, 3), dtype=np.uint8)
    with pytest.raises(GeometryError):
        sample_cells(pixels, ((0.1, 0.1), (0.9, 0.9), (0.9, 0.1), (0.1, 0.9)), 4, 4)


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
def test_a_screenshot_finds_exactly_the_filled_squares(dark: bool) -> None:
    chart = _chart(40, 60)
    done = _done(chart)
    image, corners = _screenshot(chart, done, dark=dark)
    detection = detect_screenshot(_samples(image, corners, 40, 60), chart > 0)
    assert np.array_equal(detection.done, done)


def test_a_screenshot_with_nothing_done_finds_nothing() -> None:
    chart = _chart(20, 20)
    none = np.zeros_like(chart, dtype=bool)
    image, corners = _screenshot(chart, none)
    detection = detect_screenshot(_samples(image, corners, 20, 20), chart > 0)
    assert not detection.done.any()


def test_a_screenshot_with_one_grey_fill_colour_still_works() -> None:
    """Some apps fill finished stitches with one colour, not the thread's."""
    chart = _chart(30, 30)
    done = _done(chart)
    grey = [(0, 0, 0)] + [(110, 110, 110)] * (len(COLOURS) - 1)
    image, corners = _screenshot(chart, done, palette=grey)
    detection = detect_screenshot(_samples(image, corners, 30, 30), chart > 0)
    assert np.array_equal(detection.done, done)
    # No colour to line up with, so no shift is suggested.
    assert suggest_shift(detection, _chart_lab(chart), 0, 0) == (0, 0)


def test_a_screenshot_off_by_one_row_gets_a_shift_suggestion() -> None:
    chart = _chart(40, 50)
    done = _done(chart)
    # The screenshot shows rows 11-30, but the user said rows 10-29.
    shown = slice(11, 31)
    image, corners = _screenshot(chart[shown], done[shown])
    detection = detect_screenshot(_samples(image, corners, 20, 50), chart[10:30] > 0)
    assert suggest_shift(detection, _chart_lab(chart), 10, 0) == (1, 0)
    detection = detect_screenshot(_samples(image, corners, 20, 50), chart[11:31] > 0)
    assert suggest_shift(detection, _chart_lab(chart), 11, 0) == (0, 0)


def test_a_highlighted_paper_chart_photo_is_read() -> None:
    chart = _chart(40, 50, seed=5)
    done = _done(chart, seed=6)
    image, corners = _paper_photo(chart, done)
    detection = detect_paper(_samples(image, corners, 40, 50), chart > 0)
    wrong = int((detection.done != done).sum())
    assert wrong == 0, f"{wrong} squares read wrongly"


def test_a_paper_chart_with_no_highlights_finds_nothing() -> None:
    chart = _chart(30, 30, seed=7)
    none = np.zeros_like(chart, dtype=bool)
    image, corners = _paper_photo(chart, none)
    detection = detect_paper(_samples(image, corners, 30, 30), chart > 0)
    assert not detection.done.any()


# -- API --------------------------------------------------------------------------


@pytest.fixture
def seeded(client: TestClient) -> Iterator[TestClient]:
    with get_session_factory()() as session:
        seed_demo_pattern(session)
    yield client


def _demo_area(client: TestClient, rows: int, cols: int, row0: int, col0: int):  # type: ignore[no-untyped-def]
    detail = client.get(P).json()
    grid = client.get(f"{P}/grid").json()
    width = detail["width"]
    full = np.array(decode_uint16_layer(base64.b64decode(grid["layer_full"]))).reshape(-1, width)
    palette = {e["index_in_grid"]: e["rgb_hex"] for e in detail["palette"]}
    colours = [(0, 0, 0)] * 256
    for index, hex_colour in palette.items():
        red, green, blue = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
        colours[index] = (red, green, blue)
    return full[row0 : row0 + rows, col0 : col0 + cols], colours, width


def _png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_sources_list_pictures_pattern_keeper_and_other_files_later(client: TestClient) -> None:
    sources = {s["id"]: s for s in client.get("/api/progress-import/sources").json()}
    assert sources["screenshot"]["available"] and sources["paper"]["available"]
    assert sources["pattern-keeper"]["available"]
    assert not sources["markup-rxp"]["available"]
    assert sources["stitchhub"]["kind"] == "file"


def test_picture_import_then_one_labelled_undoable_change(seeded: TestClient) -> None:
    client = seeded
    area, colours, width = _demo_area(client, 30, 40, 5, 7)
    done = _done(area)
    image, corners = _screenshot(area, done, palette=colours)
    response = client.post(
        f"{P}/progress-import/picture",
        files={"file": ("shot.png", _png(image), "image/png")},
        data={
            "source": "screenshot",
            "corners": json.dumps(corners),
            "first_row": "5",
            "first_col": "7",
            "rows": "30",
            "cols": "40",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["found"] == int(done.sum())
    assert (body["suggested_shift_rows"], body["suggested_shift_cols"]) == (0, 0)
    bits = base64.b64decode(body["done"])
    found = np.array([get_bit(bits, i) for i in range(30 * 40)]).reshape(30, 40)
    assert np.array_equal(found, done)

    # The app sends it as one change labelled with its source.
    indices = [(5 + r) * width + 7 + c for r, c in zip(*np.nonzero(done), strict=True)]
    before = client.get(f"{P}/progress").json()
    ops = [{"layer": "full", "index": int(i), "stitched": True} for i in indices]
    sync = client.post(
        f"{P}/progress",
        json={"base_version": before["version"], "ops": ops, "source": "import:screenshot"},
    )
    assert sync.status_code == 200, sync.text
    assert sync.json()["stitched_count"] == before["stitched_count"] + len(indices)
    with get_session_factory()() as session:
        event = session.query(ProgressEvent).order_by(ProgressEvent.id.desc()).first()
        assert event is not None
        assert event.source == "import:screenshot" and not event.counts_for_today
    after = client.get(f"{P}/progress").json()
    assert after["last_row"] == before["last_row"]  # the last-stitch marker stays put

    # Undo: the same squares, unmarked, same label.
    undo = client.post(
        f"{P}/progress",
        json={
            "base_version": sync.json()["version"],
            "ops": [{**op, "stitched": False} for op in ops],
            "source": "import:screenshot",
        },
    )
    assert undo.json()["stitched_count"] == before["stitched_count"]


def test_imports_are_not_counted_as_stitching_today(seeded: TestClient) -> None:
    client = seeded
    version = client.get(f"{P}/progress").json()["version"]
    client.post(
        f"{P}/progress",
        json={
            "base_version": version,
            "ops": [{"layer": "full", "index": i, "stitched": True} for i in range(500)],
            "source": "import:paper",
        },
    )
    activity = client.get(f"{P}/activity").json()
    assert activity["sessions"] == []
    assert all(day["stitches"] == 0 for day in activity["activity"])
    stats = client.get(f"{P}/stats")
    assert stats.status_code == 200, stats.text
    assert stats.json()["today_stitches"] == 0


def test_bad_source_labels_and_corners_are_refused(seeded: TestClient) -> None:
    client = seeded
    version = client.get(f"{P}/progress").json()["version"]
    bad = client.post(
        f"{P}/progress",
        json={"base_version": version, "ops": [], "source": "user; drop"},
    )
    assert bad.status_code == 422
    image, _ = _screenshot(np.ones((5, 5), dtype=np.int64), np.zeros((5, 5), dtype=bool))
    response = client.post(
        f"{P}/progress-import/picture",
        files={"file": ("shot.png", _png(image), "image/png")},
        data={"source": "screenshot", "corners": "[[0,0],[1,1]]", "rows": "5", "cols": "5"},
    )
    assert response.status_code == 400
    outside = client.post(
        f"{P}/progress-import/picture",
        files={"file": ("shot.png", _png(image), "image/png")},
        data={
            "source": "screenshot",
            "corners": "[[0,0],[1,0],[1,1],[0,1]]",
            "first_row": "179",
            "rows": "5",
        },
    )
    assert outside.status_code == 400
