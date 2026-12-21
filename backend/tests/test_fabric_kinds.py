"""StitchHaven: every kind of fabric and count, in Create and on the chart."""

from __future__ import annotations

import create_images
from fastapi.testclient import TestClient

from app.create.fabric_kinds import ALL_COUNTS, KINDS, allowed, describe, kind
from app.create.fabrics import fabrics
from app.db import get_session_factory
from app.models import Pattern


def test_every_aida_count_is_there() -> None:
    aida = kind("aida")
    assert aida is not None and aida.counts == (6, 8, 11, 14, 16, 18, 20)
    assert kind("hardanger").counts == (22,)  # type: ignore[union-attr]
    assert {25, 28, 32, 36} <= set(kind("evenweave").counts)  # type: ignore[union-attr]
    assert {28, 32, 36, 40} <= set(kind("linen").counts)  # type: ignore[union-attr]
    assert set(ALL_COUNTS) >= {6, 7, 8, 10, 11, 14, 16, 18, 20, 22, 25, 27, 28, 32, 36, 40}


def test_kinds_are_sane() -> None:
    for k in KINDS:
        assert k.default_count in k.counts and list(k.counts) == sorted(k.counts)
    assert len({k.id for k in KINDS}) == len(KINDS)


def test_over_two_only_where_it_makes_sense() -> None:
    assert allowed("evenweave", 25, True) and allowed("evenweave", 25, False)
    assert allowed("linen", 32, True) and allowed("hardanger", 22, True)
    assert not allowed("aida", 14, True)
    assert not allowed("plastic-canvas", 7, True)
    assert not allowed("aida", 28, False)  # no 28 ct Aida
    assert not allowed("nope", 14, False)


def test_describe() -> None:
    assert describe("evenweave", 28, True) == "28 count evenweave over two"
    assert describe("aida", 14, False) == "14 count aida"
    assert describe(None, 14, False) == "14 count"
    assert describe("aida", None, False) == ""


def test_every_colour_has_a_known_kind() -> None:
    ids = {k.id for k in KINDS}
    assert all(f.type in ids for f in fabrics())
    assert len([f for f in fabrics() if f.type == "aida"]) >= 20


def _design(client: TestClient) -> str:
    png, _ = create_images.pet()
    return str(
        client.post(
            "/api/create/designs",
            files={"file": ("cat.png", png, "image/png")},
            data={"name": "Cat"},
        ).json()["id"]
    )


def test_create_with_a_kind_of_fabric(client: TestClient) -> None:
    listed = client.get("/api/create/fabric-kinds").json()
    assert [k["id"] for k in listed][:2] == ["aida", "hardanger"]
    assert next(k for k in listed if k["id"] == "linen")["over_two"] == "usual"

    design = _design(client)
    url = f"/api/create/designs/{design}/versions"
    body = {"width": 64, "presets": ["classic"], "fabric_id": "natural-linen"}
    made = client.post(url, json={**body, "fabric_kind": "linen", "count": 32, "over_two": True})
    assert made.status_code == 200, made.text
    version = made.json()[0]
    assert version["finished_inches"][0] == 4.0  # 64 stitches at 16 per inch

    for bad in (
        {"fabric_kind": "aida", "count": 14, "over_two": True},
        {"fabric_kind": "aida", "count": 32},
        {"fabric_kind": "silk", "count": 14},
        {"count": 13},
    ):
        assert client.post(url, json={**body, **bad}).status_code == 400, bad

    started = client.post(f"{url}/{version['id']}/start", json={})
    assert started.status_code == 200, started.text
    pattern_id = started.json()["pattern_id"]
    with get_session_factory()() as session:
        pattern = session.get(Pattern, pattern_id)
        assert pattern is not None
        assert (pattern.fabric_type, pattern.fabric_count, pattern.fabric_over_two) == (
            "linen",
            32,
            True,
        )
    assert client.get(f"/api/patterns/{pattern_id}/export/pdf").status_code == 200
    old = client.post(url, json={**body, "count": 6})  # older clients: any count sold
    assert old.status_code == 200
