"""StitchHaven: user accounts, invite links, private libraries and sharing (ADR 0011)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import get_session_factory
from app.seed import DEMO_PATTERN_ID, seed_demo_pattern

PASSWORD = "another good password"
P = f"/api/patterns/{DEMO_PATTERN_ID}"


@pytest.fixture
def seeded(client: TestClient) -> Iterator[TestClient]:
    with get_session_factory()() as session:
        seed_demo_pattern(session)
    yield client


def _sign_in(admin: TestClient, username: str, password: str = PASSWORD) -> TestClient:
    other = TestClient(admin.app)
    other.__enter__()
    response = other.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    other.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    return other


def _add(admin: TestClient, username: str, **extra: Any) -> dict[str, Any]:
    response = admin.post(
        "/api/admin/users", json={"username": username, "password": PASSWORD, **extra}
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def test_admin_flag_in_auth_state(client: TestClient) -> None:
    assert client.get("/api/auth/state").json()["is_admin"] is True


def test_libraries_are_private(seeded: TestClient) -> None:
    _add(seeded, "sam")
    sam = _sign_in(seeded, "sam")
    assert sam.get("/api/auth/state").json()["is_admin"] is False
    # The admin's chart is invisible to Sam everywhere.
    assert sam.get("/api/patterns").json() == []
    for path in ("", "/grid", "/progress", "/parking", "/unpick", "/stats", "/timer"):
        assert sam.get(P + path).status_code == 404, path
    assert sam.get(f"{P}/export/stitchhaven").status_code == 404
    assert sam.get(f"{P}/export/oxs").status_code == 404
    assert sam.delete(P).status_code == 404
    assert sam.post(f"{P}/duplicate", json={"name": "Mine now"}).status_code == 404
    sync = {"base_version": 1, "ops": [{"layer": "full", "index": 0, "stitched": True}]}
    assert sam.post(f"{P}/progress", json=sync).status_code == 404
    assert sam.get("/api/shopping").json()["lines"] == []
    # Sam's own import belongs to Sam and is invisible to the admin.
    data = seeded.get(f"{P}/export/stitchhaven").content
    imported = sam.post(
        "/api/charts/import", files={"file": ("c.stitchhaven", data, "application/zip")}
    )
    assert imported.status_code in (200, 201), imported.text
    sam_chart = imported.json()["pattern_id"]
    assert [p["id"] for p in sam.get("/api/patterns").json()] == [sam_chart]
    assert seeded.get(f"/api/patterns/{sam_chart}").status_code == 404
    assert [p["id"] for p in seeded.get("/api/patterns").json()] == [DEMO_PATTERN_ID]


def test_regular_people_cant_use_admin_routes(client: TestClient) -> None:
    _add(client, "sam")
    sam = _sign_in(client, "sam")
    assert sam.get("/api/admin/users").status_code == 403
    assert sam.post("/api/admin/invites", json={}).status_code == 403
    assert sam.get("/api/backup").status_code == 403
    assert sam.get("/api/backup/auto").status_code == 403


def test_admin_manages_accounts(seeded: TestClient) -> None:
    sam = _add(seeded, "sam")
    assert _add(seeded, "kim", is_admin=True)["is_admin"] is True
    duplicate = seeded.post("/api/admin/users", json={"username": "SAM", "password": PASSWORD})
    assert duplicate.status_code == 409
    users = {u["username"]: u for u in seeded.get("/api/admin/users").json()}
    assert users["admin"]["charts"] == 1 and users["sam"]["charts"] == 0

    # Disable: Sam is signed out and can't sign in again.
    session = _sign_in(seeded, "sam")
    assert seeded.patch(f"/api/admin/users/{sam['id']}", json={"disabled": True}).status_code == 200
    assert session.get("/api/patterns").status_code == 401
    login = session.post("/api/auth/login", json={"username": "sam", "password": PASSWORD})
    assert login.status_code == 403 and login.json()["detail"]["code"] == "account_disabled"
    seeded.patch(f"/api/admin/users/{sam['id']}", json={"disabled": False})

    # Reset password: the old one stops working.
    reset = seeded.post(
        f"/api/admin/users/{sam['id']}/password", json={"password": "a brand new password"}
    )
    assert reset.status_code == 204
    old = TestClient(seeded.app).post(
        "/api/auth/login", json={"username": "sam", "password": PASSWORD}
    )
    assert old.status_code == 401
    _sign_in(seeded, "sam", "a brand new password")


def test_admin_cant_lock_themselves_out(client: TestClient) -> None:
    me = next(u for u in client.get("/api/admin/users").json() if u["username"] == "admin")
    assert client.patch(f"/api/admin/users/{me['id']}", json={"disabled": True}).status_code == 409
    assert client.patch(f"/api/admin/users/{me['id']}", json={"is_admin": False}).status_code == 409
    assert client.delete(f"/api/admin/users/{me['id']}").status_code == 409


def test_remove_person_keep_or_delete_charts(seeded: TestClient) -> None:
    for name in ("sam", "kim"):
        _add(seeded, name)
        seeded.post(f"{P}/share", json={"username": name})
    users = {u["username"]: u["id"] for u in seeded.get("/api/admin/users").json()}
    keep = seeded.delete(f"/api/admin/users/{users['sam']}?charts=keep")
    assert keep.status_code == 204
    assert len(seeded.get("/api/patterns").json()) == 2  # Sam's copy is now the admin's
    assert seeded.delete(f"/api/admin/users/{users['kim']}").status_code == 204
    assert len(seeded.get("/api/patterns").json()) == 2
    assert {u["username"] for u in seeded.get("/api/admin/users").json()} == {"admin"}


def test_invite_link_creates_an_account_once(client: TestClient) -> None:
    made = client.post("/api/admin/invites", json={"note": "For Sam", "days": 3})
    assert made.status_code == 201
    token, path = made.json()["token"], made.json()["path"]
    assert path == f"/invite/{token}"
    assert [i["note"] for i in client.get("/api/admin/invites").json()] == ["For Sam"]

    guest = TestClient(client.app)
    assert guest.get(f"/api/invites/{token}").json()["valid"] is True
    assert guest.get("/api/invites/not-a-real-token").json()["valid"] is False
    weak = guest.post(f"/api/invites/{token}/accept", json={"username": "sam", "password": "x"})
    assert weak.status_code == 422
    taken = guest.post(
        f"/api/invites/{token}/accept", json={"username": "Admin", "password": PASSWORD}
    )
    assert taken.status_code == 409
    accepted = guest.post(
        f"/api/invites/{token}/accept", json={"username": "sam", "password": PASSWORD}
    )
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["authenticated"] is True and accepted.json()["is_admin"] is False
    assert guest.get("/api/patterns").status_code == 200  # signed in straight away

    again = TestClient(client.app).post(
        f"/api/invites/{token}/accept", json={"username": "sam2", "password": PASSWORD}
    )
    assert again.status_code == 404
    assert client.get("/api/admin/invites").json() == []


def test_cancelled_invite_stops_working(client: TestClient) -> None:
    made = client.post("/api/admin/invites", json={}).json()
    assert client.delete(f"/api/admin/invites/{made['id']}").status_code == 204
    assert TestClient(client.app).get(f"/api/invites/{made['token']}").json()["valid"] is False


def test_sharing_gives_an_independent_copy(seeded: TestClient) -> None:
    _add(seeded, "sam")
    assert seeded.get("/api/people").json() == [{"username": "sam"}]
    shared = seeded.post(f"{P}/share", json={"username": "sam"})
    assert shared.status_code == 201, shared.text
    copy_id = shared.json()["pattern_id"]
    assert seeded.post(f"{P}/share", json={"username": "nobody"}).status_code == 404
    assert seeded.post(f"{P}/share", json={"username": "admin"}).status_code == 404

    sam = _sign_in(seeded, "sam")
    assert sam.get("/api/people").json() == [{"username": "admin"}]
    detail = sam.get(f"/api/patterns/{copy_id}").json()
    assert detail["shared_by"] == "admin"
    copy_grid = sam.get(f"/api/patterns/{copy_id}/grid").json()
    original_grid = seeded.get(f"{P}/grid").json()
    assert copy_grid.pop("pattern_id") == copy_id
    original_grid.pop("pattern_id")
    assert copy_grid == original_grid
    # Sam's stitching doesn't touch the admin's progress, and the other way round.
    before = seeded.get(f"{P}/progress").json()
    version = sam.get(f"/api/patterns/{copy_id}/progress").json()["version"]
    sync = {"base_version": version, "ops": [{"layer": "full", "index": 0, "stitched": True}]}
    assert sam.post(f"/api/patterns/{copy_id}/progress", json=sync).status_code == 200
    assert seeded.get(f"{P}/progress").json() == before
    # Sam can't share the admin's original, only their own copy.
    assert sam.post(f"{P}/share", json={"username": "admin"}).status_code == 404
