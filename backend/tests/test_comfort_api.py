"""StitchHaven phase 0.4: settings, parking marks, unpick flags, day stats API."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.db import get_session_factory
from app.models import ProgressEvent
from app.seed import DEMO_PATTERN_ID, seed_demo_pattern

P = f"/api/patterns/{DEMO_PATTERN_ID}"


@pytest.fixture
def seeded(client: TestClient) -> Iterator[TestClient]:
    with get_session_factory()() as session:
        seed_demo_pattern(session)
    yield client


def test_settings_defaults_and_changes(client: TestClient) -> None:
    assert client.get("/api/settings").json() == {
        "day_ends_at": "03:00",
        "time_zone": "UTC",
        "show_streak": True,
        "waste_percent": 20,
    }
    changed = client.put(
        "/api/settings", json={"day_ends_at": "02:30", "time_zone": "America/Chicago"}
    )
    assert changed.status_code == 200
    assert changed.json()["day_ends_at"] == "02:30"
    assert client.get("/api/settings").json()["time_zone"] == "America/Chicago"
    assert client.put("/api/settings", json={"day_ends_at": "09:00"}).status_code == 400
    assert client.put("/api/settings", json={"time_zone": "Mars/Base"}).status_code == 400


def test_parking_marks_round_trip(seeded: TestClient) -> None:
    first = seeded.post(f"{P}/parking", json={"palette_index": 2, "row": 5, "col": 7}).json()
    assert first["corner"] == "tl"
    # Parking the same colour again moves the needle.
    seeded.post(f"{P}/parking", json={"palette_index": 2, "row": 9, "col": 1, "corner": "br"})
    seeded.post(f"{P}/parking", json={"palette_index": 3, "row": 0, "col": 0})
    marks = seeded.get(f"{P}/parking").json()
    assert [(m["palette_index"], m["row"], m["corner"]) for m in marks] == [
        (3, 0, "tl"),
        (2, 9, "br"),
    ]
    assert seeded.delete(f"{P}/parking/{marks[0]['id']}").status_code == 204
    assert len(seeded.get(f"{P}/parking").json()) == 1
    assert (
        seeded.post(f"{P}/parking", json={"palette_index": 2, "row": 999, "col": 0}).status_code
        == 400
    )


def test_unpick_flags(seeded: TestClient) -> None:
    flag = seeded.post(f"{P}/unpick", json={"index": 12, "note": "wrong red"}).json()
    seeded.post(f"{P}/unpick", json={"layer": "backstitch", "index": 0})
    assert [f["layer"] for f in seeded.get(f"{P}/unpick").json()] == ["full", "backstitch"]
    assert seeded.delete(f"{P}/unpick/{flag['id']}").status_code == 204
    assert seeded.post(f"{P}/unpick", json={"layer": "knot", "index": 9999}).status_code == 400


def test_stats_use_the_day_end_and_time_zone(seeded: TestClient) -> None:
    seeded.put("/api/settings", json={"day_ends_at": "03:00", "time_zone": "America/Chicago"})
    now = datetime.now(UTC)
    with get_session_factory()() as session:
        for hours, count in ((30, 10), (2, 4)):
            session.add(
                ProgressEvent(
                    pattern_id=DEMO_PATTERN_ID,
                    ts=now - timedelta(hours=hours),
                    ops_json=json.dumps([{"layer": "full", "index": 1, "stitched": True}] * count),
                    version_after=99,
                )
            )
        session.commit()
    stats = seeded.get(f"{P}/stats", params={"target": "2099-01-01"}).json()
    assert stats["time_zone"] == "America/Chicago"
    assert sum(d["stitches"] for d in stats["days"]) == 14
    assert stats["remaining"] == stats["total_stitches"] - stats["done_stitches"]
    assert stats["per_day_for_target"] is not None
    assert stats["finish_estimate"] is not None


def test_timer_counts_stitches_made_while_running(seeded: TestClient) -> None:
    started = seeded.post(f"{P}/timer/start").json()
    assert started["ended_at"] is None and started["stitch_count"] == 0
    assert seeded.post(f"{P}/timer/start").json()["id"] == started["id"]  # already running
    version = seeded.get(f"{P}/progress").json()["version"]
    seeded.post(
        f"{P}/progress",
        json={
            "base_version": version,
            "ops": [
                {"layer": "full", "index": 90 * 255 + 130 + i, "stitched": True} for i in range(3)
            ],
        },
    )
    stopped = seeded.post(f"{P}/timer/stop").json()
    assert stopped["id"] == started["id"] and stopped["stitch_count"] == 3
    assert stopped["ended_at"] is not None
    assert seeded.post(f"{P}/timer/stop").status_code == 404
    assert [s["id"] for s in seeded.get(f"{P}/timer").json()] == [started["id"]]
