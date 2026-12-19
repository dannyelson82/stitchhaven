"""StitchHaven phase 0.5: colour card, calibration, converter, stash, shopping."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.colour import delta_e_2000
from app.db import get_session_factory
from app.seed import DEMO_PATTERN_ID, seed_demo_pattern
from app.shopping import whole

P = f"/api/patterns/{DEMO_PATTERN_ID}"


@pytest.fixture
def seeded(client: TestClient) -> Iterator[TestClient]:
    with get_session_factory()() as session:
        seed_demo_pattern(session)
    yield client


def test_the_colour_card_has_every_dmc_colour_in_lab(client: TestClient) -> None:
    threads = client.get("/api/threads").json()
    assert len(threads) == 525
    black = next(t for t in threads if t["code"] == "310")
    assert black["name"] and black["hex"].startswith("#") and len(black["p3"].split()) == 3
    assert black["lab"][0] < 10 and black["checked_at"] is None
    assert len(client.get("/api/threads?brand=anchor").json()) == 704


def test_a_calibration_changes_the_colour_everywhere(seeded: TestClient, tmp_path: object) -> None:
    palette = seeded.get(P).json()["palette"]
    entry = next(e for e in palette if e["brand"] == "DMC")
    code, before = entry["code"], entry["rgb_hex"]
    card = next(t for t in seeded.get("/api/threads").json() if t["code"] == code)
    lab = card["lab"]
    corrected = [max(0, lab[0] - 8), lab[1] + 4, lab[2] - 4]

    saved = seeded.put(f"/api/threads/DMC/{code}/calibration", json={"lab": corrected})
    assert saved.status_code == 200
    new_hex = saved.json()["hex"]
    assert new_hex != before and saved.json()["checked_at"] is not None
    assert saved.json()["original_hex"] == card["original_hex"]
    # The chart, the colour card and the stash all show the new colour.
    after = next(e for e in seeded.get(P).json()["palette"] if e["code"] == code)
    assert after["rgb_hex"] == new_hex and after["p3"]
    assert next(t for t in seeded.get("/api/threads").json() if t["code"] == code)["hex"] == new_hex
    stash = seeded.put(f"/api/stash/DMC/{code}", json={"skeins": 1}).json()
    assert stash["hex"] == new_hex
    # The readable file lists it.
    csv_text = seeded.get("/api/threads/calibration.csv").text
    assert csv_text.splitlines()[0].startswith("brand,code,name,original_l")
    assert f"DMC,{code}," in csv_text
    # Reset goes back to the original everywhere.
    # Reset: the card shows the original colour again and the chart its own colour.
    assert seeded.delete(f"/api/threads/DMC/{code}/calibration").json()["hex"] == card["hex"]
    reset = next(e for e in seeded.get(P).json()["palette"] if e["code"] == code)
    assert reset["rgb_hex"] == before and reset["p3"] is None


def test_converter_gives_anchor_with_a_colour_difference(client: TestClient) -> None:
    out = client.get("/api/threads/convert?brand=DMC&code=310&to=Anchor").json()
    assert out[0]["thread"]["code"] == "403" and out[0]["confidence"] == "official"
    back = client.get("/api/threads/convert?brand=Anchor&code=403&to=DMC").json()
    assert "310" in [c["thread"]["code"] for c in back]
    assert client.get("/api/threads/convert?brand=DMC&code=nope").status_code == 404


def test_shopping_list_is_what_charts_need_minus_the_stash(seeded: TestClient) -> None:
    first = seeded.get("/api/shopping").json()
    assert first["waste_percent"] == 20
    line = next(line for line in first["lines"] if line["needed"] > 1.2)
    total = sum(p["skeins"] for p in line["projects"])
    assert line["needed"] == pytest.approx(total, abs=0.01)
    assert line["to_buy"] == whole(line["needed"])

    seeded.put(f"/api/stash/{line['brand']}/{line['code']}", json={"skeins": 1})
    after = next(
        x for x in seeded.get("/api/shopping").json()["lines"] if x["code"] == line["code"]
    )
    assert after["owned"] == 1 and after["to_buy"] == whole(line["needed"] - 1)
    assert [s["code"] for s in seeded.get("/api/stash").json()] == [line["code"]]

    # More waste allowance: more thread.
    seeded.put("/api/settings", json={"waste_percent": 40})
    more = next(x for x in seeded.get("/api/shopping").json()["lines"] if x["code"] == line["code"])
    assert more["needed"] == pytest.approx(line["needed"] * 1.4 / 1.2, rel=1e-3)


def test_unknown_threads_are_refused(client: TestClient) -> None:
    assert client.put("/api/stash/DMC/99999", json={"skeins": 1}).status_code == 404
    assert (
        client.put("/api/threads/DMC/310/calibration", json={"lab": [120, 0, 0]}).status_code == 422
    )


def test_delta_e_between_dmc_310_and_anchor_403_is_small(client: TestClient) -> None:
    dmc = next(t for t in client.get("/api/threads").json() if t["code"] == "310")
    anchor = next(t for t in client.get("/api/threads?brand=Anchor").json() if t["code"] == "403")
    assert delta_e_2000(tuple(dmc["lab"]), tuple(anchor["lab"])) < 10
