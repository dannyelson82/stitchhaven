"""StitchHaven phase 0.6: Create mode routes, end to end on a synthetic picture."""

from __future__ import annotations

import base64

import create_images
from fastapi.testclient import TestClient

from app.codec import decode_uint16_layer


def _upload(client: TestClient) -> str:
    png, _ = create_images.pet()
    response = client.post(
        "/api/create/designs",
        files={"file": ("cat.png", png, "image/png")},
        data={"name": "Ginger"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "Ginger" and body["image_width"] == 640
    return str(body["id"])


def test_picture_to_chart(client: TestClient) -> None:
    design = _upload(client)
    assert (
        client.get(f"/api/create/designs/{design}/image?max=200").headers["content-type"]
        == "image/jpeg"
    )

    size = client.post(f"/api/create/designs/{design}/fabrics", json={"width": 80}).json()
    assert size["width"] == 80 and size["height"] == 64
    assert len(size["suggestions"]) == 3 and all(s["reason"] for s in size["suggestions"])

    versions = client.post(
        f"/api/create/designs/{design}/versions",
        json={"width": 80, "fabric_id": "white-aida", "count": 14},
    ).json()
    assert [v["preset"] for v in versions] == ["beginner", "classic", "detailed"]
    classic = versions[1]
    assert classic["width"] == 80 and classic["height"] == 64
    grid = decode_uint16_layer(base64.b64decode(classic["grid"]))
    assert len(grid) == 80 * 64 and max(grid) == len(classic["palette"])
    assert classic["report"]["colours"] == len(classic["palette"])
    assert classic["report"]["lone_percent"] < 1
    assert classic["finished_inches"] == [5.7, 4.6]
    assert versions[0]["report"]["colours"] <= 12

    fixed = client.post(
        f"/api/create/designs/{design}/versions/{versions[2]['id']}/fix-confetti"
    ).json()
    assert fixed["id"] != versions[2]["id"]
    assert fixed["report"]["lone_stitches"] <= versions[2]["report"]["lone_stitches"]

    started = client.post(
        f"/api/create/designs/{design}/versions/{classic['id']}/start", json={"name": "Ginger cat"}
    )
    assert started.status_code == 200, started.text
    pattern = client.get(f"/api/patterns/{started.json()['pattern_id']}").json()
    assert pattern["name"] == "Ginger cat" and pattern["width"] == 80
    assert [p["code"] for p in pattern["palette"]] == [p["code"] for p in classic["palette"]]
    assert client.get("/api/create/designs").json()[0]["pattern_id"] == started.json()["pattern_id"]


def test_bad_input_is_refused(client: TestClient) -> None:
    bad = client.post("/api/create/designs", files={"file": ("x.png", b"nope", "image/png")})
    assert bad.status_code == 400
    design = _upload(client)
    assert (
        client.post(
            f"/api/create/designs/{design}/versions", json={"width": 80, "fabric_id": "nope"}
        ).status_code
        == 400
    )
    assert (
        client.post(f"/api/create/designs/{design}/versions", json={"width": 5}).status_code == 422
    )
    assert client.delete(f"/api/create/designs/{design}").status_code == 204
    assert client.get(f"/api/create/designs/{design}/image").status_code == 404
