"""StitchHaven phase 0.3: the `.stitchhaven` chart file (Addendum §2).

Done-when check: export → import into an empty server gives an identical
chart, progress and history."""

from __future__ import annotations

import io
import json
import shutil
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import get_session_factory
from app.seed import DEMO_PATTERN_ID, WIDTH, seed_demo_pattern


def _comparable(pattern: dict[str, Any]) -> dict[str, Any]:
    """A backed-up pattern without the ids an import is allowed to change."""
    out = dict(pattern)
    for key in ("id", "owner_id"):
        out.pop(key)
    out["palette"] = [{k: v for k, v in e.items() if k != "id"} for e in out["palette"]]
    out["progress_events"] = [
        {k: v for k, v in e.items() if k != "id"} for e in out["progress_events"]
    ]
    return out


def _upload(client: TestClient, data: bytes, name: str = "chart.stitchhaven") -> Any:
    return client.post("/api/charts/import", files={"file": (name, data, "application/zip")})


def test_round_trip_into_an_empty_server(make_client: Any, tmp_path: Path) -> None:
    with make_client(None) as source:
        with get_session_factory()() as session:
            seed_demo_pattern(session)
        for version, index in ((1, 90 * WIDTH + 130), (2, 91 * WIDTH + 130)):
            sync = source.post(
                f"/api/patterns/{DEMO_PATTERN_ID}/progress",
                json={
                    "base_version": version,
                    "ops": [{"layer": "full", "index": index, "stitched": True}],
                },
            )
            assert sync.status_code == 200, sync.text
        [before] = source.get("/api/backup").json()["patterns"]
        exported = source.get(f"/api/patterns/{DEMO_PATTERN_ID}/export/stitchhaven")
        assert exported.status_code == 200
        assert ".stitchhaven" in exported.headers["content-disposition"]

    shutil.rmtree(tmp_path / "data")
    with make_client(None) as target:
        assert target.get("/api/patterns").json() == []
        response = _upload(target, exported.content)
        assert response.status_code == 200, response.text
        new_id = response.json()["pattern_id"]
        assert new_id != DEMO_PATTERN_ID
        [after] = target.get("/api/backup").json()["patterns"]
        assert after["id"] == new_id
        assert len(before["progress_events"]) == 2
        assert _comparable(after) == _comparable(before)
        # The history still drives statistics on the new server.
        activity = target.get(f"/api/patterns/{new_id}/activity").json()
        assert sum(s["stitches"] for s in activity["sessions"]) == 2


def test_import_never_replaces_and_can_repeat(client: TestClient) -> None:
    with get_session_factory()() as session:
        seed_demo_pattern(session)
    data = client.get(f"/api/patterns/{DEMO_PATTERN_ID}/export/stitchhaven").content
    first = _upload(client, data).json()["pattern_id"]
    second = _upload(client, data).json()["pattern_id"]
    ids = {p["id"] for p in client.get("/api/patterns").json()}
    assert ids == {DEMO_PATTERN_ID, first, second}


def test_file_is_readable_without_stitchhaven(client: TestClient) -> None:
    with get_session_factory()() as session:
        seed_demo_pattern(session)
    data = client.get(f"/api/patterns/{DEMO_PATTERN_ID}/export/stitchhaven").content
    archive = zipfile.ZipFile(io.BytesIO(data))
    manifest = json.loads(archive.read("manifest.json"))
    assert manifest["format"] == "stitchhaven" and manifest["format_version"] == 1
    assert "layers/full.bin" in manifest["files"]
    assert (
        len(archive.read("layers/full.bin"))
        == manifest["chart"]["width"] * manifest["chart"]["height"] * 2
    )
    assert "README.txt" in archive.namelist()


def _zip(files: dict[str, bytes | str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"not a zip", "isn't a zip"),
        (_zip({"manifest.json": '{"format": "other"}'}), "isn't a StitchHaven"),
        (_zip({"manifest.json": '{"format": "stitchhaven", "format_version": 99}'}), "newer"),
        (_zip({"manifest.json": "{broken"}), "damaged"),
        (
            _zip(
                {
                    "manifest.json": json.dumps(
                        {
                            "format": "stitchhaven",
                            "format_version": 1,
                            "chart": {
                                "name": "x",
                                "width": 2,
                                "height": 2,
                                "created_at": "2026-01-01T00:00:00Z",
                                "updated_at": "2026-01-01T00:00:00Z",
                            },
                        }
                    ),
                    "layers/full.bin": b"\x00" * 3,
                }
            ),
            "wrong size",
        ),
    ],
)
def test_bad_files_are_refused(client: TestClient, data: bytes, message: str) -> None:
    response = _upload(client, data)
    assert response.status_code == 400
    assert message in json.dumps(response.json())
    assert client.get("/api/patterns").json() == []
