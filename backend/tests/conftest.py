from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import reset_engine_cache

TEST_USERNAME = "admin"
TEST_PASSWORD = "correct horse battery"


class SignedInClient(TestClient):
    """StitchHaven: a test client that finishes first-run setup when it starts, so the
    inherited tests run against a signed-in session (ADR 0002). The session cookie
    stays in the client's cookie jar and the CSRF header is sent on every request."""

    def __enter__(self) -> SignedInClient:
        super().__enter__()
        response = self.post(
            "/api/setup", json={"username": TEST_USERNAME, "password": TEST_PASSWORD}
        )
        assert response.status_code == 201, response.text
        self.headers["X-CSRF-Token"] = response.json()["csrf_token"]
        return self


def _reset_caches() -> None:
    get_settings.cache_clear()
    reset_engine_cache()


@pytest.fixture
def frontend_dist(tmp_path: Path) -> Path:
    """Fake build directory mimicking Vite's output."""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>StitchHaven</title>")
    (dist / "assets" / "index-abc123.js").write_text("console.log('app')")
    (dist / "manifest.webmanifest").write_text('{"name":"StitchHaven"}')
    (dist / "sw.js").write_text("// service worker")
    return dist


@pytest.fixture
def make_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[object]:
    """Build a test client, with or without a built frontend."""

    def factory(dist: Path | None = None, signed_in: bool = True) -> TestClient:
        monkeypatch.setenv("STITCHHAVEN_DATA_DIR", str(tmp_path / "data"))
        # Automatic backup loop (Lot 8, `app/auto_backup.py`): disabled by
        # default in tests, same principle as migrations — no background task
        # writing to disk in every test that instantiates a client.
        # `test_auto_backup.py` re-enables it explicitly for what it needs
        # to check.
        monkeypatch.setenv("STITCHHAVEN_RUN_AUTO_BACKUP_LOOP", "false")
        monkeypatch.setenv("STITCHHAVEN_RUN_WATCH_LOOP", "false")
        # StitchHaven (ADR 0033): absent unless a test makes it.
        monkeypatch.setenv("STITCHHAVEN_WATCH_DIR", str(tmp_path / "charts"))
        if dist is not None:
            monkeypatch.setenv("STITCHHAVEN_FRONTEND_DIST", str(dist))
        else:
            monkeypatch.delenv("STITCHHAVEN_FRONTEND_DIST", raising=False)
        _reset_caches()

        from app.main import create_app

        application: FastAPI = create_app()
        return SignedInClient(application) if signed_in else TestClient(application)

    _reset_caches()
    yield factory
    _reset_caches()


@pytest.fixture
def credentials() -> tuple[str, str]:
    """StitchHaven: the admin username and password the signed-in client uses."""
    return TEST_USERNAME, TEST_PASSWORD


@pytest.fixture
def client(make_client: object) -> Iterator[TestClient]:
    with make_client(None) as test_client:  # type: ignore[operator]
        yield test_client
