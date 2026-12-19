"""StitchHaven: a 3/4 and a 1/4 of different colours in one square (ROADMAP 0.1).

The square at (0, 0) holds a 3/4 stitch in colour 1 (half "/" + top-left quarter
slot) and a 1/4 stitch in colour 2 (bottom-right slot). Each part saves, reloads and
is tracked on its own.
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.codec import (
    base64_to_bytes,
    decode_uint16_layer,
    empty_bitmap,
    encode_uint16_layer,
    get_bit,
)
from app.db import get_session_factory
from app.models import Grid, PaletteEntry, Pattern, Progress
from app.slots import BL, BR, HALF_FORWARD, TL, TR, slot_index

PATTERN_ID = "fractional0000000000000000000001"
W, H = 3, 2


def _make_chart() -> None:
    now = datetime.now(UTC)
    cells = W * H
    full = [0] * cells
    full[1] = 1  # a plain full stitch next to the fractional square
    half = [0] * cells
    half[0] = 1
    half_dir = bytearray(cells)
    half_dir[0] = HALF_FORWARD
    slots = [0] * (cells * 4)
    slots[slot_index(0, TL)] = 1  # with the half: a 3/4 in colour 1
    slots[slot_index(0, BR)] = 2  # a 1/4 in colour 2
    with get_session_factory()() as session:
        session.add(
            Pattern(
                id=PATTERN_ID, name="Fractions", width=W, height=H, created_at=now, updated_at=now
            )
        )
        for index, (code, hex_) in enumerate((("310", "#000000"), ("666", "#e31d42")), start=1):
            session.add(
                PaletteEntry(
                    id=f"pe{index}".ljust(32, "0"),
                    pattern_id=PATTERN_ID,
                    index_in_grid=index,
                    brand="DMC",
                    code=code,
                    name=code,
                    rgb_hex=hex_,
                    symbol_key="sq" if index == 1 else "ci",
                )
            )
        session.add(
            Grid(
                pattern_id=PATTERN_ID,
                layer_full=encode_uint16_layer(full),
                layer_half=encode_uint16_layer(half),
                layer_half_dir=bytes(half_dir),
                layer_slots=encode_uint16_layer(slots),
            )
        )
        session.add(Progress(pattern_id=PATTERN_ID, bitmap=empty_bitmap(cells), version=1))
        session.commit()


def _sync(client: TestClient, version: int, ops: list[dict[str, object]]) -> int:
    response = client.post(
        f"/api/patterns/{PATTERN_ID}/progress",
        json={"base_version": version, "ops": ops, "device": "ipad"},
    )
    assert response.status_code == 200, response.text
    return int(response.json()["version"])


def test_three_quarter_and_quarter_in_one_square(client: TestClient) -> None:
    _make_chart()

    grid = client.get(f"/api/patterns/{PATTERN_ID}/grid").json()
    slots = decode_uint16_layer(base64_to_bytes(grid["layer_slots"]))
    assert slots[0:4] == [1, 0, 0, 2]  # TL colour 1, BR colour 2
    assert base64_to_bytes(grid["layer_half_dir"])[0] == HALF_FORWARD
    assert decode_uint16_layer(base64_to_bytes(grid["layer_half"]))[0] == 1

    # Stitch the 3/4 (its half and its quarter), not the 1/4.
    version = _sync(
        client,
        1,
        [
            {"layer": "half", "index": 0, "stitched": True},
            {"layer": "slot", "index": slot_index(0, TL), "stitched": True},
        ],
    )
    progress = client.get(f"/api/patterns/{PATTERN_ID}/progress").json()
    bits = base64_to_bytes(progress["bitmap_slots"])
    assert get_bit(bits, slot_index(0, TL)) is True
    assert get_bit(bits, slot_index(0, BR)) is False
    assert get_bit(base64_to_bytes(progress["bitmap_half"]), 0) is True
    assert progress["stitched_count_slots"] == 1
    assert progress["stitched_count"] == 0  # fractions never count as full stitches
    assert (progress["last_row"], progress["last_col"]) == (0, 0)

    # Now the 1/4, then unpick the 3/4's quarter: each part changes alone.
    version = _sync(
        client, version, [{"layer": "slot", "index": slot_index(0, BR), "stitched": True}]
    )
    _sync(client, version, [{"layer": "slot", "index": slot_index(0, TL), "stitched": False}])
    bits = base64_to_bytes(
        client.get(f"/api/patterns/{PATTERN_ID}/progress").json()["bitmap_slots"]
    )
    assert [get_bit(bits, slot_index(0, s)) for s in (TL, TR, BL, BR)] == [
        False,
        False,
        False,
        True,
    ]


def test_slot_index_out_of_range_is_refused(client: TestClient) -> None:
    _make_chart()
    response = client.post(
        f"/api/patterns/{PATTERN_ID}/progress",
        json={"base_version": 1, "ops": [{"layer": "slot", "index": W * H * 4, "stitched": True}]},
    )
    assert response.status_code == 400


def test_backup_round_trip_keeps_slots_and_their_progress(client: TestClient) -> None:
    _make_chart()
    _sync(client, 1, [{"layer": "slot", "index": slot_index(0, BR), "stitched": True}])
    before_grid = client.get(f"/api/patterns/{PATTERN_ID}/grid").json()
    before_progress = client.get(f"/api/patterns/{PATTERN_ID}/progress").json()

    document = client.get("/api/backup").json()
    empty = {**document, "patterns": [], "recipes": []}
    assert client.post("/api/backup/restore", json=empty).status_code == 200
    assert client.get(f"/api/patterns/{PATTERN_ID}/grid").status_code == 404
    restored = client.post("/api/backup/restore", json=document)
    assert restored.status_code == 200, restored.text

    after_grid = client.get(f"/api/patterns/{PATTERN_ID}/grid").json()
    after_progress = client.get(f"/api/patterns/{PATTERN_ID}/progress").json()
    assert after_grid["layer_slots"] == before_grid["layer_slots"]
    assert after_grid["layer_half_dir"] == before_grid["layer_half_dir"]
    assert after_progress["bitmap_slots"] == before_progress["bitmap_slots"]
    assert (after_progress["last_row"], after_progress["last_col"]) == (0, 0)
