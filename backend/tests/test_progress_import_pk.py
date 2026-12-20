"""StitchHaven: Pattern Keeper progress files (ADR 0017), on made-up files laid out like
a real ``.pk_progress`` export, plus a check on the owner's own export when the test
folder is available."""

from __future__ import annotations

import base64
import datetime as dt
import os
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import msgpack
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.codec import get_bit
from app.db import get_session_factory
from app.progress_import.pattern_keeper import PatternKeeperError, read_pk_progress
from app.seed import DEMO_PATTERN_ID, seed_demo_pattern

P = f"/api/patterns/{DEMO_PATTERN_ID}"
START = dt.datetime(2026, 9, 17, 3, 11, 48, tzinfo=dt.UTC)


def _pk_file(states: list[bool | None], extra: list[object] | None = None) -> bytes:
    """`True` done, `False` marked then unmarked, `None` never marked."""
    squares = [
        None
        if state is None
        else [msgpack.Timestamp.from_datetime(START + dt.timedelta(minutes=i)), state]
        for i, state in enumerate(states)
    ]
    body = [2, "35c22134-0000-4000-8000-000000000000", extra or [], squares, {}, {}]
    packed: bytes = msgpack.packb(["PatternKeeperAndroid", "chart_progress", 1, body])
    return packed


def test_done_unmarked_and_dates_are_read() -> None:
    states: list[bool | None] = [True, None, False, True, None, True]
    progress = read_pk_progress(_pk_file(states))
    assert progress.done.tolist() == [True, False, False, True, False, True]
    assert progress.unmarked == 1
    assert progress.first_stitched == START
    assert progress.last_stitched == START + dt.timedelta(minutes=5)
    assert progress.chart_id.startswith("35c22134")
    assert not progress.has_other_parts


def test_parts_not_read_yet_are_reported() -> None:
    assert read_pk_progress(_pk_file([True], extra=[[1, 2]])).has_other_parts


@pytest.mark.parametrize(
    "data",
    [
        b"not msgpack at all \xff\xfe",
        msgpack.packb(["SomethingElse", "chart_progress", 1, [2, "x", [], [None], {}, {}]]),
        msgpack.packb(["PatternKeeperAndroid", "chart_progress", 1, [2, "x", [], [], {}, {}]]),
        msgpack.packb(["PatternKeeperAndroid", "chart_progress", 1, [2, "x", [], ["odd"], {}, {}]]),
    ],
)
def test_other_files_are_refused(data: bytes) -> None:
    with pytest.raises(PatternKeeperError):
        read_pk_progress(data)


@pytest.fixture
def seeded(client: TestClient) -> Iterator[TestClient]:
    with get_session_factory()() as session:
        seed_demo_pattern(session)
    yield client


def test_upload_returns_the_done_squares_of_the_whole_chart(seeded: TestClient) -> None:
    detail = seeded.get(P).json()
    width, height = detail["width"], detail["height"]
    rng = np.random.default_rng(3)
    done = rng.random(width * height) < 0.2
    states: list[bool | None] = [True if d else None for d in done]
    states[1] = False if not done[1] else states[1]
    response = seeded.post(
        f"{P}/progress-import/file",
        files={"file": ("chart.pk_progress", _pk_file(states), "application/octet-stream")},
        data={"source": "pattern-keeper"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["rows"], body["cols"], body["first_row"], body["first_col"]) == (
        height,
        width,
        0,
        0,
    )
    assert body["found"] == int(done.sum())
    assert body["unsure_count"] == 0
    assert body["first_stitched"] == "2026-09-17"
    bits = base64.b64decode(body["done"])
    assert [bool(get_bit(bits, i)) for i in range(0, width * height, 97)] == done[::97].tolist()


def test_a_file_for_another_chart_size_is_refused(seeded: TestClient) -> None:
    response = seeded.post(
        f"{P}/progress-import/file",
        files={"file": ("other.pk_progress", _pk_file([True] * 100), "application/octet-stream")},
        data={"source": "pattern-keeper"},
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "progress_import_file_size_mismatch"


def test_a_file_that_is_not_pattern_keeper_is_refused(seeded: TestClient) -> None:
    response = seeded.post(
        f"{P}/progress-import/file",
        files={"file": ("x.pk_progress", b"hello", "application/octet-stream")},
        data={"source": "pattern-keeper"},
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "progress_import_file_unreadable"


REAL = os.environ.get("STITCHHAVEN_TESTCHARTS")


@pytest.mark.skipif(not REAL, reason="real samples live outside the repo")
def test_real_export_matches_the_apps_own_counts() -> None:
    """The owner's export, on the FlossCross chart it belongs to: the squares still to
    stitch per thread equal Pattern Keeper's own per-thread list (screenshots kept with
    the sample). Pattern Keeper showed some threads under substitute codes (e.g. 820
    for 823); they're the same symbols with the same counts."""
    from app.flosscross_pdf import detect_flosscross

    folder = Path(REAL or "")
    pk = folder / "progress-samples" / "pattern-keeper" / "flosscross-pattern-keeper-1.pk_progress"
    pdf = folder / "pk-exports" / "flosscross-pattern-keeper-1.pdf"
    if not (pk.exists() and pdf.exists()):
        pytest.skip("samples not present")
    progress = read_pk_progress(pk.read_bytes())
    chart = detect_flosscross(pdf)
    assert chart is not None
    assert progress.done.size == chart.columns * chart.rows
    assert int(progress.done.sum()) == 6277
    done = Counter(chart.cells[i] for i in np.nonzero(progress.done)[0])
    left = {e.code: e.count_full - done[i + 1] for i, e in enumerate(chart.palette)}
    assert left == {
        "08": 432, "28": 100, "158": 70, "310": 971, "312": 140, "336": 410, "413": 914,
        "433": 451, "453": 1251, "580": 383, "741": 276, "782": 462, "801": 561,
        "823": 1919, "920": 147, "924": 2002, "938": 1036, "939": 1851, "3011": 497,
        "3346": 261, "3608": 284, "3743": 250, "3842": 270, "3866": 439, "B5200": 846,
    }  # fmt: skip
