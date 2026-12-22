"""StitchHaven: first-run setup, login, CSRF, API key and audit log (ADR 0002-0005)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.config import get_settings
from app.db import get_session_factory
from app.models import AppMeta
from app.models_auth import AuditLog, User


@pytest.fixture
def fresh(make_client: object) -> Iterator[TestClient]:
    """A client on a brand-new instance: no user, not signed in."""
    with make_client(None, signed_in=False) as test_client:  # type: ignore[operator]
        yield test_client


def _actions() -> list[str]:
    with get_session_factory()() as session:
        return list(session.scalars(select(AuditLog.action).order_by(AuditLog.id)))


def test_fresh_instance_requires_setup(fresh: TestClient) -> None:
    state = fresh.get("/api/auth/state").json()
    assert state["setup_required"] is True
    assert state["authenticated"] is False
    assert state["csrf_token"]
    response = fresh.get("/api/patterns")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "setup_required"


def test_health_stays_public(fresh: TestClient) -> None:
    assert fresh.get("/api/health").status_code == 200


def test_setup_creates_admin_once_and_signs_in(fresh: TestClient) -> None:
    response = fresh.post("/api/setup", json={"username": "danny", "password": "a" * 12})
    assert response.status_code == 201
    assert response.json()["authenticated"] is True
    assert fresh.get("/api/patterns").status_code == 200
    again = fresh.post("/api/setup", json={"username": "other", "password": "b" * 12})
    assert again.status_code == 409
    assert "setup.admin_created" in _actions()


def test_setup_rejects_short_password_and_odd_username(fresh: TestClient) -> None:
    assert fresh.post("/api/setup", json={"username": "x", "password": "short"}).status_code == 422
    bad = fresh.post("/api/setup", json={"username": "a b", "password": "a" * 12})
    assert bad.status_code == 422


def test_not_signed_in_gets_401(client: TestClient) -> None:
    client.cookies.clear()
    response = client.get("/api/patterns")
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "not_authenticated"


def test_login_logout_and_wrong_password(client: TestClient, credentials: tuple[str, str]) -> None:
    TEST_USERNAME, TEST_PASSWORD = credentials  # noqa: N806
    client.post("/api/auth/logout")
    assert client.get("/api/patterns").status_code == 401
    wrong = client.post("/api/auth/login", json={"username": TEST_USERNAME, "password": "nope"})
    assert wrong.status_code == 401
    right = client.post(
        "/api/auth/login", json={"username": TEST_USERNAME, "password": TEST_PASSWORD}
    )
    assert right.status_code == 200
    assert client.get("/api/patterns").status_code == 200
    assert "login.success" in _actions()


def test_unsafe_request_without_csrf_header_is_refused(client: TestClient) -> None:
    token = client.headers.pop("X-CSRF-Token")
    response = client.delete("/api/patterns/whatever")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "csrf_failed"
    client.headers["X-CSRF-Token"] = token
    assert client.delete("/api/patterns/whatever").status_code == 404


def test_login_is_throttled_after_repeated_failures(
    client: TestClient, credentials: tuple[str, str]
) -> None:
    TEST_USERNAME = credentials[0]  # noqa: N806
    client.post("/api/auth/logout")
    codes = [
        client.post(
            "/api/auth/login", json={"username": TEST_USERNAME, "password": "x"}
        ).status_code
        for _ in range(5)
    ]
    assert 429 in codes
    assert "login.throttled" in _actions()


def test_api_key_works_for_reads_but_not_for_security_settings(client: TestClient) -> None:
    created = client.post("/api/auth/api-key")
    assert created.status_code == 200
    key = created.json()["api_key"]
    assert key.startswith("sth_")
    info = client.get("/api/auth/api-key").json()
    assert info["exists"] is True and key not in str(info)

    with TestClient(client.app) as other:
        assert other.get("/api/patterns").status_code == 401
        assert other.get("/api/patterns", headers={"X-Api-Key": key}).status_code == 200
        # No CSRF needed for API-key requests (no cookie), but no security changes either.
        refused = other.post("/api/auth/api-key", headers={"X-Api-Key": key})
        assert refused.status_code == 403
        assert other.get("/api/patterns", headers={"X-Api-Key": key + "x"}).status_code == 401


def test_password_change_signs_out_other_devices(
    client: TestClient, credentials: tuple[str, str]
) -> None:
    TEST_USERNAME, TEST_PASSWORD = credentials  # noqa: N806
    with TestClient(client.app) as phone:
        phone.post("/api/auth/login", json={"username": TEST_USERNAME, "password": TEST_PASSWORD})
        assert phone.get("/api/patterns").status_code == 200
        response = client.post(
            "/api/auth/password",
            json={"current_password": TEST_PASSWORD, "new_password": "new password 123"},
        )
        assert response.status_code == 204
        assert phone.get("/api/patterns").status_code == 401
    assert client.get("/api/patterns").status_code == 200


def test_security_headers(client: TestClient) -> None:
    response = client.get("/api/health")
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_api_docs_need_a_login(client: TestClient) -> None:
    assert client.get("/api/openapi.json").status_code == 200
    client.cookies.clear()
    assert client.get("/api/openapi.json").status_code == 401
    assert client.get("/api/docs").status_code == 404


def test_forwarded_address_is_used_only_from_a_trusted_proxy(
    make_client: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    def logins_from(header_ip: str) -> list[str | None]:
        with make_client(None, signed_in=False) as c:  # type: ignore[operator]
            c.post(
                "/api/setup",
                json={"username": "danny", "password": "a" * 12},
                headers={"X-Forwarded-For": header_ip},
            )
        with get_session_factory()() as session:
            return list(
                session.scalars(
                    select(AuditLog.target).where(AuditLog.action == "setup.admin_created")
                )
            )

    # Starlette's test client connects from the address "testclient".
    assert logins_from("203.0.113.9") == ["testclient"]
    monkeypatch.setenv("STITCHHAVEN_TRUSTED_PROXIES", "testclient")
    get_settings.cache_clear()
    with get_session_factory()() as session:
        session.execute(delete(User))
        session.execute(delete(AppMeta))
        session.execute(delete(AuditLog))
        session.commit()
    assert logins_from("203.0.113.9") == ["203.0.113.9"]


def _second_user(client: TestClient, username: str = "second") -> TestClient:
    password = "another good password"
    added = client.post("/api/admin/users", json={"username": username, "password": password})
    assert added.status_code == 201, added.text
    other = TestClient(client.app)
    other.__enter__()
    signed = other.post("/api/auth/login", json={"username": username, "password": password})
    other.headers["X-CSRF-Token"] = signed.json()["csrf_token"]
    return other


def test_each_person_has_their_own_api_key(client: TestClient) -> None:
    """StitchHaven (ADR 0034): a key opens its owner's charts only (it used to open the
    first admin's charts, whoever made it)."""
    from app.db import get_session_factory
    from app.seed import DEMO_PATTERN_ID, seed_demo_pattern

    with get_session_factory()() as session:
        seed_demo_pattern(session)  # belongs to the admin
    other = _second_user(client)
    theirs = other.post("/api/auth/api-key").json()["api_key"]
    mine = client.post("/api/auth/api-key").json()["api_key"]
    assert theirs != mine
    assert other.get("/api/auth/api-key").json()["exists"] is True
    with TestClient(client.app) as agent:
        seen = agent.get("/api/patterns", headers={"Authorization": f"Bearer {theirs}"})
        assert seen.status_code == 200 and seen.json() == []
        demo = agent.get(f"/api/patterns/{DEMO_PATTERN_ID}", headers={"X-Api-Key": theirs})
        assert demo.status_code == 404
        mine_seen = agent.get("/api/patterns", headers={"Authorization": f"Bearer {mine}"})
        assert [p["id"] for p in mine_seen.json()] == [DEMO_PATTERN_ID]
    # Replacing one person's key leaves the other's working.
    other.post("/api/auth/api-key")
    with TestClient(client.app) as agent:
        assert agent.get("/api/patterns", headers={"X-Api-Key": theirs}).status_code == 401
        assert agent.get("/api/patterns", headers={"X-Api-Key": mine}).status_code == 200


def test_a_disabled_person_s_key_stops_working(client: TestClient) -> None:
    other = _second_user(client, "leaving")
    key = other.post("/api/auth/api-key").json()["api_key"]
    users = client.get("/api/admin/users").json()
    user_id = next(u["id"] for u in users if u["username"] == "leaving")
    assert client.patch(f"/api/admin/users/{user_id}", json={"disabled": True}).status_code == 200
    with TestClient(client.app) as agent:
        assert agent.get("/api/patterns", headers={"X-Api-Key": key}).status_code == 401


def test_removing_your_key(client: TestClient) -> None:
    key = client.post("/api/auth/api-key").json()["api_key"]
    assert client.delete("/api/auth/api-key").status_code == 204
    assert client.get("/api/auth/api-key").json()["exists"] is False
    with TestClient(client.app) as agent:
        assert agent.get("/api/patterns", headers={"X-Api-Key": key}).status_code == 401
