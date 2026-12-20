"""StitchHaven: symbol choice, "remember my symbols" and the test sheet (phase 0.7)."""

from __future__ import annotations

import base64
from collections.abc import Iterator
from typing import Any

import pdfplumber
import pytest
from fastapi.testclient import TestClient

from app.codec import decode_uint16_layer
from app.db import get_session_factory
from app.seed import DEMO_PATTERN_ID, seed_demo_pattern
from app.symbols import SYMBOLS

P = f"/api/patterns/{DEMO_PATTERN_ID}"


@pytest.fixture
def seeded(client: TestClient) -> Iterator[TestClient]:
    with get_session_factory()() as session:
        seed_demo_pattern(session)
    yield client


def _body(client: TestClient) -> dict[str, Any]:
    detail = client.get(P).json()
    grid = client.get(f"{P}/grid").json()
    return {
        "palette": [
            {"brand": e["brand"], "code": e["code"], "name": e["name"], "rgb_hex": e["rgb_hex"]}
            for e in sorted(detail["palette"], key=lambda e: e["index_in_grid"])
        ],
        "full": decode_uint16_layer(base64.b64decode(grid["layer_full"])),
        "backstitch": grid["backstitch"],
        "knots": grid["french_knots"],
    }


def test_symbol_set_and_test_sheet(client: TestClient) -> None:
    assert len(client.get("/api/symbols").json()) == len(SYMBOLS) == 100
    response = client.get("/api/symbols/test-sheet.pdf?paper=a4")
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF")
    import io

    with pdfplumber.open(io.BytesIO(response.content)) as pdf:
        text = "".join(page.extract_text() or "" for page in pdf.pages)
    assert "14 count" in text and "18 count" in text and "11 count" in text
    for symbol in SYMBOLS[:20]:
        assert symbol.char in text  # real text, not pictures


def test_chosen_symbols_are_kept_remembered_and_used_in_exports(seeded: TestClient) -> None:
    body = _body(seeded)
    body["palette"][0]["symbol"] = "♣"
    preview = seeded.put(f"{P}/chart", json={**body, "dry_run": True}).json()
    assert "symbol_clashes" in preview
    result = seeded.put(f"{P}/chart", json={**body, "remember_symbols": True})
    assert result.status_code == 200, result.text
    first = body["palette"][0]
    palette = sorted(seeded.get(P).json()["palette"], key=lambda e: e["index_in_grid"])
    assert palette[0]["symbol_key"] == "♣"
    memory = {m["thread"]: m["symbol"] for m in seeded.get("/api/symbols/memory").json()}
    assert memory[f"{first['brand']} {first['code']}"] == "♣"
    from app.symbols import BY_CHAR

    # Only StitchHaven symbols are remembered (the demo's older symbols aren't).
    assert len(memory) == sum(1 for e in palette if e["symbol_key"] in BY_CHAR)
    csv_text = seeded.get(f"{P}/export/csv").content.decode("utf-8-sig")
    assert next(line for line in csv_text.splitlines() if f",{first['code']}," in line).startswith(
        "♣"
    )

    assert seeded.delete("/api/symbols/memory").status_code == 204
    assert seeded.get("/api/symbols/memory").json() == []


def test_two_threads_cannot_share_a_symbol(seeded: TestClient) -> None:
    body = _body(seeded)
    body["palette"][0]["symbol"] = "♣"
    body["palette"][1]["symbol"] = "♣"
    assert seeded.put(f"{P}/chart", json=body).status_code == 200
    symbols = [e["symbol_key"] for e in seeded.get(P).json()["palette"]]
    assert len(set(symbols)) == len(symbols)


def test_look_alike_colours_with_look_alike_symbols_are_flagged(seeded: TestClient) -> None:
    body = _body(seeded)
    # Two near-identical blacks, both given a filled-square-family symbol.
    body["palette"][0].update(rgb_hex="#000000", symbol="■")
    body["palette"].append(
        {"brand": "DMC", "code": "3371", "name": "Black Brown", "rgb_hex": "#050101", "symbol": "□"}
    )
    preview = seeded.put(f"{P}/chart", json={**body, "dry_run": True}).json()
    from app.symbols import BY_CHAR

    if BY_CHAR["■"].family == BY_CHAR["□"].family:
        assert [body["palette"][0]["code"], "3371"] in [list(p) for p in preview["symbol_clashes"]]
