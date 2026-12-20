"""StitchHaven: editing a chart keeps progress on unchanged squares (phase 0.7, ADR 0012)."""

from __future__ import annotations

import base64
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.codec import decode_uint16_layer, get_bit
from app.db import get_session_factory
from app.seed import DEMO_PATTERN_ID, seed_demo_pattern

P = f"/api/patterns/{DEMO_PATTERN_ID}"
WIDTH = 255


@pytest.fixture
def seeded(client: TestClient) -> Iterator[TestClient]:
    with get_session_factory()() as session:
        seed_demo_pattern(session)
    yield client


def _current(client: TestClient) -> dict[str, Any]:
    detail = client.get(P).json()
    grid = client.get(f"{P}/grid").json()
    full = decode_uint16_layer(base64.b64decode(grid["layer_full"]))
    return {
        "palette": [
            {"brand": e["brand"], "code": e["code"], "name": e["name"], "rgb_hex": e["rgb_hex"]}
            for e in sorted(detail["palette"], key=lambda e: e["index_in_grid"])
        ],
        "full": full,
        "half": decode_uint16_layer(base64.b64decode(grid["layer_half"]))
        if grid["layer_half"]
        else None,
        "half_dir": list(base64.b64decode(grid["layer_half_dir"]))
        if grid["layer_half_dir"]
        else None,
        "slots": decode_uint16_layer(base64.b64decode(grid["layer_slots"]))
        if grid["layer_slots"]
        else None,
        "backstitch": grid["backstitch"],
        "knots": grid["french_knots"],
    }


def _marked(client: TestClient, index: int) -> bool:
    bitmap = base64.b64decode(client.get(f"{P}/progress").json()["bitmap"])
    return get_bit(bitmap, index)


def _mark(client: TestClient, *indices: int) -> int:
    version = client.get(f"{P}/progress").json()["version"]
    ops = [{"layer": "full", "index": i, "stitched": True} for i in indices]
    response = client.post(f"{P}/progress", json={"base_version": version, "ops": ops})
    assert response.status_code == 200, response.text
    version_after: int = response.json()["version"]
    return version_after


def _other_colour(body: dict[str, Any], index: int) -> int:
    current = body["full"][index]
    return 1 if current != 1 else 2


def test_unchanged_squares_keep_progress_and_the_count_is_shown_first(seeded: TestClient) -> None:
    a, b, c, keep = 100 * WIDTH + 100, 100 * WIDTH + 101, 100 * WIDTH + 102, 100 * WIDTH + 103
    version = _mark(seeded, a, b, keep)
    body = _current(seeded)
    for index in (a, b, c):
        body["full"][index] = _other_colour(body, index)

    preview = seeded.put(f"{P}/chart", json={**body, "dry_run": True}).json()
    assert preview | {"symbol_clashes": []} == {
        "changed_squares": 3,
        "progress_lost": 2,
        "saved": False,
        "symbol_clashes": [],
    }
    assert _marked(seeded, a)  # a dry run changes nothing

    saved = seeded.put(f"{P}/chart", json=body).json()
    assert (saved["changed_squares"], saved["progress_lost"], saved["saved"]) == (3, 2, True)
    assert not _marked(seeded, a) and not _marked(seeded, b)
    assert _marked(seeded, keep)
    grid = seeded.get(f"{P}/grid").json()
    assert decode_uint16_layer(base64.b64decode(grid["layer_full"]))[c] == body["full"][c]

    # Another device that last synced before the edit replays the cleared marks.
    sync = seeded.post(f"{P}/progress", json={"base_version": version, "ops": []}).json()
    cleared = {
        op["index"] for op in sync["missing_ops"] if op["layer"] == "full" and not op["stitched"]
    }
    assert {a, b} <= cleared


def test_reordering_or_adding_colours_costs_nothing(seeded: TestClient) -> None:
    marked = 50 * WIDTH + 50
    _mark(seeded, marked)
    body = _current(seeded)
    palette = body["palette"]
    order = list(range(len(palette)))[::-1]  # reverse the key
    remap = {old + 1: new + 1 for new, old in enumerate(order)}
    body["palette"] = [palette[i] for i in order] + [
        {"brand": "DMC", "code": "B5200", "name": "Snow White", "rgb_hex": "#FFFFFF"}
    ]
    body["full"] = [remap.get(v, 0) for v in body["full"]]
    if body["half"]:
        body["half"] = [remap.get(v, 0) for v in body["half"]]
    if body["slots"]:
        body["slots"] = [remap.get(v, 0) for v in body["slots"]]
    for item in (*body["backstitch"], *body["knots"]):
        item["palette_index"] = remap[item["palette_index"]]
    result = seeded.put(f"{P}/chart", json=body).json()
    assert result["changed_squares"] == 0 and result["progress_lost"] == 0
    assert _marked(seeded, marked)
    assert len(seeded.get(P).json()["palette"]) == len(palette) + 1


def test_parked_threads_follow_their_colour(seeded: TestClient) -> None:
    body = _current(seeded)
    parked = seeded.post(f"{P}/parking", json={"palette_index": 1, "row": 3, "col": 3}).json()
    code = body["palette"][0]["code"]
    body["palette"] = body["palette"][::-1]
    n = len(body["palette"])
    body["full"] = [n + 1 - v if v else 0 for v in body["full"]]
    if body["half"]:
        body["half"] = [n + 1 - v if v else 0 for v in body["half"]]
    if body["slots"]:
        body["slots"] = [n + 1 - v if v else 0 for v in body["slots"]]
    for item in (*body["backstitch"], *body["knots"]):
        item["palette_index"] = n + 1 - item["palette_index"]
    assert seeded.put(f"{P}/chart", json=body).status_code == 200
    marks = seeded.get(f"{P}/parking").json()
    mark = next(m for m in marks if m["id"] == parked["id"])
    palette = seeded.get(P).json()["palette"]
    assert next(e for e in palette if e["index_in_grid"] == mark["palette_index"])["code"] == code


def test_bad_edits_are_refused(seeded: TestClient) -> None:
    body = _current(seeded)
    body["full"] = body["full"][:-1]
    assert seeded.put(f"{P}/chart", json=body).status_code == 400
    body = _current(seeded)
    body["full"][0] = len(body["palette"]) + 5
    assert seeded.put(f"{P}/chart", json=body).status_code == 400
    body = _current(seeded)
    body["palette"].append(dict(body["palette"][0]))
    assert seeded.put(f"{P}/chart", json=body).status_code == 400


def test_only_the_owner_can_edit(seeded: TestClient) -> None:
    body = _current(seeded)
    seeded.post("/api/admin/users", json={"username": "sam", "password": "another good password"})
    sam = TestClient(seeded.app)
    login = sam.post(
        "/api/auth/login", json={"username": "sam", "password": "another good password"}
    )
    sam.headers["X-CSRF-Token"] = login.json()["csrf_token"]
    assert sam.put(f"{P}/chart", json=body).status_code == 404
