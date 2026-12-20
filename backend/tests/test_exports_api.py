"""StitchHaven: chart downloads through the API (phase 0.7, ADR 0012)."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.db import get_session_factory
from app.seed import DEMO_PATTERN_ID, seed_demo_pattern

P = f"/api/patterns/{DEMO_PATTERN_ID}/export"


@pytest.fixture
def seeded(client: TestClient) -> Iterator[TestClient]:
    with get_session_factory()() as session:
        seed_demo_pattern(session)
    yield client


@pytest.mark.parametrize("kind", ["pattern_keeper", "print"])
def test_pdf_downloads(seeded: TestClient, kind: str) -> None:
    response = seeded.get(f"{P}/pdf?kind={kind}&paper=a4")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
    assert ".pdf" in response.headers["content-disposition"]


def test_png_is_the_chart_size_times_the_square(seeded: TestClient) -> None:
    response = seeded.get(f"{P}/png?square=2")
    assert response.status_code == 200
    image = Image.open(io.BytesIO(response.content))
    assert image.size == (255 * 2, 180 * 2)


def test_csv_lists_every_thread(seeded: TestClient) -> None:
    detail = seeded.get(f"/api/patterns/{DEMO_PATTERN_ID}").json()
    response = seeded.get(f"{P}/csv")
    assert response.status_code == 200
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0][:3] == ["Symbol", "Brand", "Number"]
    assert len(rows) - 1 == len(detail["palette"])
    assert len({row[0] for row in rows[1:]}) == len(rows) - 1  # one symbol per thread


def test_remembered_symbols_fill_in_but_the_charts_own_symbols_win(seeded: TestClient) -> None:
    from app.models_auth import User
    from app.models_stitch import SymbolMemory
    from app.symbols import BY_CHAR

    palette = seeded.get(f"/api/patterns/{DEMO_PATTERN_ID}").json()["palette"]
    own = next(e for e in palette if e["symbol_key"] in BY_CHAR)
    other = next(e for e in palette if e["symbol_key"] not in BY_CHAR)
    with get_session_factory()() as session:
        user = session.query(User).first()
        assert user is not None
        for entry in (own, other):
            session.add(
                SymbolMemory(owner_id=user.id, brand=entry["brand"], code=entry["code"], symbol="♣")
            )
        session.commit()
    rows = list(csv.reader(io.StringIO(seeded.get(f"{P}/csv").content.decode("utf-8-sig"))))
    by_code = {r[2]: r[0] for r in rows[1:]}
    assert by_code[own["code"]] == own["symbol_key"]  # what the app shows, the PDF shows
    assert by_code[other["code"]] == "♣"


def test_someone_elses_chart_cant_be_downloaded(seeded: TestClient) -> None:
    seeded.post("/api/admin/users", json={"username": "sam", "password": "another good password"})
    sam = TestClient(seeded.app)
    sam.post("/api/auth/login", json={"username": "sam", "password": "another good password"})
    for path in ("pdf", "png", "csv"):
        assert sam.get(f"{P}/{path}").status_code == 404
