"""StitchHaven: a chart plus its Pattern Keeper progress and thread swaps in one import
(ADR 0018). Made-up chart (FlossCross-style PDF), progress file and thread-list
screenshots drawn like Pattern Keeper's; plus the owner's real set when available."""

from __future__ import annotations

import io
import os
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from test_flosscross_pdf import KEY, _chart, _pdf
from test_progress_import_pk import _pk_file

from app.db import get_session_factory
from app.models import ProgressEvent
from app.progress_import.pk_threads import (
    AppRow,
    Word,
    match_threads,
    merge_rows,
    read_words,
    thread_rows,
)
from app.threads import shipped

SYMBOL_FONT = (
    Path(__file__).resolve().parents[1] / "app" / "data" / "fonts" / "StitchHavenSymbols.ttf"
)


def _thread_list(rows: list[tuple[str, str, int | None]]) -> bytes:
    """A screenshot like Pattern Keeper's thread list: colour bar, symbol, number, and the
    stitches left in brackets (None: left out, as when the reader misses it). A sort
    button and a ruler number are drawn too: they must be ignored."""
    font = ImageFont.load_default(size=44)
    symbols = ImageFont.truetype(str(SYMBOL_FONT), 40)
    image = Image.new("RGB", (720, 120 + 91 * len(rows)), "white")
    draw = ImageDraw.Draw(image)
    draw.text((60, 30), "123", font=font, fill=(60, 60, 60))
    for k, (symbol, code, left) in enumerate(rows):
        y = 120 + 91 * k
        draw.rectangle((0, y, 18, y + 90), fill=(30, 40, 90))
        draw.line((0, y + 90, 720, y + 90), fill=(210, 210, 210), width=2)
        draw.text((40, y + 22), symbol, font=symbols, fill="black")
        draw.text((90, y + 20), code, font=font, fill=(40, 40, 40))
        if left is not None:
            draw.text((560, y + 20), f"({left})", font=font, fill=(40, 40, 40))
    draw.text((660, 300), "10", font=ImageFont.load_default(size=26), fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _w(text: str, x0: float, y0: float, x1: float, height: float = 40) -> Word:
    return Word(text, x0, y0, x1, y0 + height, 1.0)


def test_rows_pair_each_count_with_the_number_on_its_line() -> None:
    words = [
        _w("123", 60, 30, 130),  # sort button
        _w("●3371", 40, 120, 190),  # symbol read in front of the number
        _w("(1851)", 560, 120, 700),
        _w("820", 90, 211, 160),
        _w("(1919)", 560, 211, 700),
        _w("10", 660, 300, 690, 26),  # ruler
        _w("S 824", 40, 302, 160),  # count not read
        _w("B5200", 90, 393, 210),
        _w("(846)", 560, 393, 680),
    ]
    rows = thread_rows(words, frozenset({"3371", "820", "824", "B5200", "10", "123"}))
    assert rows == [
        AppRow("3371", 1851),
        AppRow("820", 1919),
        AppRow("B5200", 846),
        AppRow("824", None),
    ]


def test_matching_same_swap_check_and_missing() -> None:
    chart = [("310", 971), ("823", 1919), ("158", 70), ("939", 1851), ("741", 276)]
    rows = [AppRow("310", 971), AppRow("820", 1919), AppRow("824", None), AppRow("3371", 1851)]
    result = {m.chart_code: (m.app_code, m.status) for m in match_threads(chart, rows)}
    assert result == {
        "310": ("310", "same"),
        "823": ("820", "swap"),
        "939": ("3371", "swap"),
        "158": (None, "missing"),  # two threads open, one row: no guessing
        "741": (None, "missing"),
    }
    # With one thread and one row left, they're paired for the user to check.
    statuses = {m.chart_code: m.status for m in match_threads(chart[:4], rows)}
    assert statuses["158"] == "check"


def test_two_threads_with_the_same_count_left_are_not_guessed() -> None:
    chart = [("310", 50), ("321", 50)]
    rows = [AppRow("817", 50), AppRow("3371", 50)]
    assert {m.status for m in match_threads(chart, rows)} == {"missing"}


def test_a_symbol_read_into_the_number_is_dropped() -> None:
    dmc = frozenset(t.code for t in shipped("DMC"))
    words = [
        _w("Z3752", 40, 100, 200),
        _w("(383)", 560, 100, 680),
        _w("83811", 40, 200, 200),
        _w("(196)", 560, 200, 680),
        _w("03750", 40, 300, 200),
        _w("(6835)", 560, 300, 700),
    ]
    assert [(r.code, r.left) for r in thread_rows(words, dmc)] == [
        ("3752", 383),
        ("3811", 196),
        ("3750", 6835),
    ]


def test_blends_listed_under_the_same_number_are_all_kept() -> None:
    # A blend is listed under its first thread: 823 alone and 823 + 3799 are two rows.
    # Scrolling repeats the 801 row on both screenshots: it's one row.
    first = [AppRow("801", 73), AppRow("823", 6472), AppRow("823", 2956)]
    second = [AppRow("801", 73), AppRow("823", 2956), AppRow("902", 49), AppRow("902", None)]
    rows = merge_rows([first, second])
    assert sorted((r.code, r.left) for r in rows) == [
        ("801", 73),
        ("823", 2956),
        ("823", 6472),
        ("902", 49),
    ]
    chart = [("823", 6472), ("823", 2956), ("801", 73), ("820", 49)]
    result = [(m.chart_code, m.app_code, m.status) for m in match_threads(chart, rows)]
    assert result == [
        ("823", "823", "same"),
        ("823", "823", "same"),
        ("801", "801", "same"),
        ("820", "902", "swap"),
    ]


def test_a_phone_photo_stored_sideways_is_turned_upright() -> None:
    # Phones often save the picture on its side with a tag saying which way is up.
    upright = Image.open(io.BytesIO(_thread_list([("A", "310", 450), ("B", "817", 120)])))
    sideways = upright.rotate(90, expand=True)
    exif = Image.Exif()
    exif[0x0112] = 6  # orientation: turn 90° clockwise to view
    buffer = io.BytesIO()
    sideways.save(buffer, format="JPEG", quality=92, exif=exif)
    rows = thread_rows(read_words(buffer.getvalue()))
    assert [(r.code, r.left) for r in rows] == [("310", 450), ("817", 120)]


def test_the_text_reader_reads_a_drawn_thread_list() -> None:
    rows = thread_rows(
        read_words(_thread_list([("●", "3371", 1851), ("□", "820", 1919), ("S", "824", None)])),
        frozenset({"3371", "820", "824", "10"}),
    )
    assert rows == [AppRow("3371", 1851), AppRow("820", 1919), AppRow("824", None)]


def test_one_import_brings_the_chart_its_progress_and_its_swaps(
    tmp_path: Path, client: TestClient
) -> None:
    chart = _chart(30, 24, seed=11)
    pdf = _pdf(tmp_path, chart, [(0, 30)])
    job = client.post(
        "/api/imports", files={"file": ("c.pdf", pdf.read_bytes(), "application/pdf")}
    )
    assert job.status_code == 200, job.text
    job_id = job.json()["id"]

    rng = np.random.default_rng(12)
    done = rng.random(30 * 24) < 0.3
    cells = np.array([v + 1 for row in chart for v in row])
    left = Counter(int(v) for v in cells[~done])
    # In "Pattern Keeper": 321 swapped for 817, 08 for 3787 (its count not read).
    shot = _thread_list(
        [
            ("A", "310", left[1]),
            ("B", "817", left[2]),
            ("C", "3866", left[3]),
            ("D", "B5200", left[4]),
            ("E", "3787", None),
        ]
    )
    states: list[bool | None] = [True if d else None for d in done]
    response = client.post(
        f"/api/imports/{job_id}/pattern-keeper",
        files=[
            ("progress", ("c.pk_progress", _pk_file(states), "application/octet-stream")),
            ("screenshots", ("list.png", shot, "image/png")),
        ],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["done"] == int(done.sum())
    statuses = {t["chart_code"]: (t["app_code"], t["status"]) for t in body["threads"]}
    assert statuses == {
        "310": ("310", "same"),
        "321": ("817", "swap"),
        "3866": ("3866", "same"),
        "B5200": ("B5200", "same"),
        "08": ("3787", "check"),
    }

    palette = client.get(f"/api/imports/{job_id}").json()["config"]["palette"]
    assert [p["code"] for p in palette] == ["310", "817", "3866", "B5200", "3787"]
    assert palette[1]["replaces"]["code"] == "321" and palette[1]["replaces"]["status"] == "swap"
    assert palette[1]["name"] != "Red"  # the swap's own name and colour
    assert palette[0]["replaces"] is None

    # Sending again starts from the chart's numbers, never stacking swaps.
    again = client.post(
        f"/api/imports/{job_id}/pattern-keeper",
        files=[("progress", ("c.pk_progress", _pk_file(states), "application/octet-stream"))],
    )
    assert again.status_code == 200
    codes = [p["code"] for p in client.get(f"/api/imports/{job_id}").json()["config"]["palette"]]
    assert codes == [k[1].split()[1] for k in KEY]

    client.post(
        f"/api/imports/{job_id}/pattern-keeper",
        files=[
            ("progress", ("c.pk_progress", _pk_file(states), "application/octet-stream")),
            ("screenshots", ("list.png", shot, "image/png")),
        ],
    )
    commit = client.post(f"/api/imports/{job_id}/commit", json={"name": "From Pattern Keeper"})
    assert commit.status_code == 200, commit.text
    pattern_id = commit.json()["pattern_id"]
    progress = client.get(f"/api/patterns/{pattern_id}/progress").json()
    assert progress["stitched_count"] == int(done.sum())
    detail = client.get(f"/api/patterns/{pattern_id}").json()
    assert sorted(e["code"] for e in detail["palette"]) == sorted(
        ["310", "817", "3866", "B5200", "3787"]
    )
    with get_session_factory()() as session:
        events = session.query(ProgressEvent).filter_by(pattern_id=pattern_id).all()
    assert [(e.source, e.counts_for_today) for e in events] == [("import:pattern-keeper", False)]
    stats = client.get(f"/api/patterns/{pattern_id}/stats").json()
    assert stats["today_stitches"] == 0


def test_a_progress_file_for_another_chart_is_refused(tmp_path: Path, client: TestClient) -> None:
    pdf = _pdf(tmp_path, _chart(20, 20, seed=13), [(0, 20)])
    job_id = client.post(
        "/api/imports", files={"file": ("c.pdf", pdf.read_bytes(), "application/pdf")}
    ).json()["id"]
    response = client.post(
        f"/api/imports/{job_id}/pattern-keeper",
        files=[("progress", ("c.pk_progress", _pk_file([True] * 10), "application/octet-stream"))],
    )
    assert response.status_code == 400
    assert "progress_import_file_size_mismatch" in response.text


REAL = os.environ.get("STITCHHAVEN_TESTCHARTS")


@pytest.mark.skipif(not REAL, reason="real samples live outside the repo")
def test_real_chart_progress_and_screenshots_find_all_ten_swaps(client: TestClient) -> None:
    folder = Path(REAL or "")
    pk = folder / "progress-samples" / "pattern-keeper"
    pdf = folder / "pk-exports" / "flosscross-pattern-keeper-1.pdf"
    shots = sorted(pk.glob("thread-counts-*.png"))
    if not (pdf.exists() and shots):
        pytest.skip("samples not present")
    job_id = client.post(
        "/api/imports", files={"file": ("c.pdf", pdf.read_bytes(), "application/pdf")}
    ).json()["id"]
    response = client.post(
        f"/api/imports/{job_id}/pattern-keeper",
        files=[
            (
                "progress",
                ("p.pk_progress", (pk / "flosscross-pattern-keeper-1.pk_progress").read_bytes()),
            ),
            *[("screenshots", (s.name, s.read_bytes(), "image/png")) for s in shots],
        ],
    )
    assert response.status_code == 200, response.text
    swaps = {
        t["chart_code"]: t["app_code"]
        for t in response.json()["threads"]
        if t["status"] in ("swap", "check")
    }
    assert swaps == {
        "08": "3787", "28": "414", "158": "824", "413": "930", "782": "781",
        "823": "820", "939": "3371", "3608": "603", "3842": "825", "3866": "951",
    }  # fmt: skip
    assert {t["status"] for t in response.json()["threads"]} <= {"same", "swap", "check"}


KRAKEN = (
    Path(os.environ.get("STITCHHAVEN_TESTCHARTS", "/nonexistent"))
    / "progress-samples/pattern-keeper/the-kraken"
)


@pytest.mark.skipif(not KRAKEN.is_dir(), reason="owner's Kraken photos aren't here")
def test_real_photos_of_a_thread_list_with_blends() -> None:
    # Five phone photos of the screen, overlapping. 53 rows (blends listed under their
    # first thread), and the counts add up to the whole 350 x 350 chart.
    dmc = frozenset(t.code for t in shipped("DMC"))
    shots = [
        thread_rows(read_words(photo.read_bytes()), dmc)
        for photo in sorted(KRAKEN.glob("thread-counts-photo-*.jpg"))
    ]
    rows = merge_rows(shots)
    assert len(rows) == 53
    assert sum(r.left or 0 for r in rows) == 350 * 350
    assert Counter(r.code for r in rows)["823"] == 3
