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


def test_outlines_and_faces_reach_the_chart(client: TestClient) -> None:
    """StitchHaven (ADR 0025): ink outlines come back as backstitch and land in the
    pattern made by Start stitching."""
    response = client.post(
        "/api/create/designs",
        files={"file": ("shapes.png", create_images.cartoon(), "image/png")},
        data={"name": "Shapes"},
    )
    design = response.json()["id"]
    versions = client.post(
        f"/api/create/designs/{design}/versions",
        # At 50 stitches the cartoon's outlines are thinner than a stitch (at 80 they
        # are a stitch wide and get stitched in full instead).
        json={"width": 50, "outlines": True, "presets": ["classic"]},
    ).json()
    classic = versions[0]
    assert classic["backstitch"] and classic["backstitch_colour"] >= 1
    assert classic["faces"] == 0
    plain = client.post(
        f"/api/create/designs/{design}/versions", json={"width": 50, "presets": ["classic"]}
    ).json()[0]
    assert plain["backstitch"] == [] and plain["backstitch_colour"] == 0
    started = client.post(
        f"/api/create/designs/{design}/versions/{classic['id']}/start", json={}
    ).json()
    grid = client.get(f"/api/patterns/{started['pattern_id']}/grid").json()
    assert len(grid["backstitch"]) == len(classic["backstitch"])


def test_a_chosen_size_and_number_of_colours(client: TestClient) -> None:
    """StitchHaven: stitches across and down can both be chosen (the picture is trimmed,
    never stretched), and so can the number of colours."""
    design = _upload(client)  # 640 × 512
    size = client.post(
        f"/api/create/designs/{design}/fabrics", json={"width": 60, "height": 60}
    ).json()
    assert (size["width"], size["height"]) == (60, 60)
    versions = client.post(
        f"/api/create/designs/{design}/versions",
        json={"width": 60, "height": 90, "max_colours": 4},
    ).json()
    assert all((v["width"], v["height"]) == (60, 90) for v in versions)
    assert all(v["report"]["colours"] <= 4 for v in versions)
    assert max(v["report"]["colours"] for v in versions) == 4
    refused = client.post(
        f"/api/create/designs/{design}/versions", json={"width": 60, "max_colours": 1}
    )
    assert refused.status_code == 422
