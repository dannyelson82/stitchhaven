"""StitchHaven: the watch folder (ADR 0033). Charts are drawn by `tests/synth_chart.py`."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from synth_chart import draw_page, make_chart

from app import watch_folder
from app.config import get_settings
from app.db import get_session_factory

PASSWORD = "another good password"


def _charts() -> Path:
    folder = get_settings().watch_dir
    assert folder is not None
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _drop(name: str, seed: int = 1, age: float = 120.0) -> Path:
    """A drawn chart page saved in the watch folder, ``age`` seconds old."""
    path = _charts() / name
    path.parent.mkdir(parents=True, exist_ok=True)
    draw_page(make_chart(12, 14, 4, seed=seed), style="symbols").image.save(path)
    old = time.time() - age
    os.utime(path, (old, old))
    return path


def _look() -> int:
    return watch_folder.look(get_session_factory(), get_settings())


def _state(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/watch-folder")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_without_a_folder_nothing_happens(client: TestClient) -> None:
    body = _state(client)
    assert body["available"] is False and body["waiting"] == []
    assert client.post("/api/watch-folder/look").status_code == 400


def test_a_dropped_chart_is_read_and_waits_to_be_checked(client: TestClient) -> None:
    _drop("Autumn/fox.png")
    assert _look() == 1
    body = _state(client)
    assert body["available"] is True
    [waiting] = body["waiting"]
    assert waiting["file"] == "Autumn/fox.png" and waiting["reading"] is False
    job = client.get(f"/api/imports/{waiting['job_id']}").json()
    assert job["source_filename"] == "fox.png"
    assert job["detection"] is not None  # read like an upload
    assert job["config"]["columns"] == 14 and job["config"]["rows"] == 12


def test_each_file_is_imported_once(client: TestClient) -> None:
    first = _drop("fox.png")
    assert _look() == 1
    assert _look() == 0  # unchanged
    (first.parent / "renamed fox.png").write_bytes(first.read_bytes())
    old = time.time() - 120
    os.utime(first.parent / "renamed fox.png", (old, old))
    assert _look() == 0  # same file under another name
    assert len(_state(client)["waiting"]) == 1


def test_files_still_copying_and_hidden_files_wait(client: TestClient) -> None:
    _drop("new.png", age=5)
    _drop(".hidden/fox.png", seed=2)
    (_charts() / "notes.txt").write_text("not a chart")
    assert _look() == 0
    assert _state(client)["waiting"] == []


def test_the_folder_is_never_changed(client: TestClient) -> None:
    path = _drop("fox.png")
    before = path.read_bytes()
    _look()
    job_id = _state(client)["waiting"][0]["job_id"]
    assert client.post(f"/api/watch-folder/{job_id}/remove").status_code == 204
    assert path.read_bytes() == before
    assert sorted(p.name for p in _charts().iterdir()) == ["fox.png"]


def test_a_removed_chart_isnt_imported_again(client: TestClient) -> None:
    _drop("fox.png")
    _look()
    job_id = _state(client)["waiting"][0]["job_id"]
    client.post(f"/api/watch-folder/{job_id}/remove")
    assert _state(client)["waiting"] == []
    assert client.get(f"/api/imports/{job_id}").status_code == 404
    assert _look() == 0


def test_a_committed_chart_leaves_the_list(client: TestClient) -> None:
    _drop("fox.png")
    _look()
    job_id = _state(client)["waiting"][0]["job_id"]
    response = client.post(f"/api/imports/{job_id}/commit", json={"name": "Fox"})
    assert response.status_code == 200, response.text
    assert _state(client)["waiting"] == []


def test_look_now_is_for_admins_and_charts_belong_to_the_first_admin(
    client: TestClient,
) -> None:
    added = client.post("/api/admin/users", json={"username": "second", "password": PASSWORD})
    assert added.status_code == 201, added.text
    other = TestClient(client.app)
    other.__enter__()
    signed = other.post("/api/auth/login", json={"username": "second", "password": PASSWORD})
    other.headers["X-CSRF-Token"] = signed.json()["csrf_token"]
    _drop("fox.png")
    assert other.post("/api/watch-folder/look").status_code == 403
    found = client.post("/api/watch-folder/look")
    assert found.status_code == 200 and found.json()["found"] == 1
    assert len(_state(client)["waiting"]) == 1
    assert _state(other)["waiting"] == []  # not theirs
    job_id = _state(client)["waiting"][0]["job_id"]
    assert other.post(f"/api/watch-folder/{job_id}/remove").status_code == 404
