"""StitchHaven phase 0.3: charts made of several files, and stitch-along parts.

Parts are made from tiny synthetic OXS files (fast); adding a part works on
stored charts, so it's the same whichever importer (PDF wizard or chart
file) produced them."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from app.codec import base64_to_bytes, decode_uint16_layer, get_bit


def _oxs(name: str, w: int, h: int, code: str, *, backstitch: bool = False) -> bytes:
    stitches = "".join(
        f'<stitch x="{x}" y="{y}" palindex="1"/>' for y in range(h) for x in range(w)
    )
    back = (
        '<backstitches><backstitch x1="0" y1="0" x2="1" y2="1" palindex="1"/></backstitches>'
        if backstitch
        else ""
    )
    return (
        f'<chart><properties chartwidth="{w}" chartheight="{h}" charttitle="{name}"/>'
        f'<palette><palette_item index="0" number="cloth" color="FFFFFF"/>'
        f'<palette_item index="1" number="DMC {code}" color="112233"/></palette>'
        f"<fullstitches>{stitches}</fullstitches>{back}</chart>"
    ).encode()


def _import(client: TestClient, data: bytes) -> str:
    response = client.post(
        "/api/charts/import", files={"file": ("part.oxs", data, "application/xml")}
    )
    assert response.status_code == 200, response.text
    return str(response.json()["pattern_id"])


def _add(client: TestClient, target: str, part: str, x: int, y: int) -> Any:
    return client.post(f"/api/patterns/{target}/parts", json={"part_id": part, "x": x, "y": y})


def _codes(client: TestClient, pattern_id: str) -> list[list[str | None]]:
    detail = client.get(f"/api/patterns/{pattern_id}").json()
    palette = {e["index_in_grid"]: e["code"] for e in detail["palette"]}
    grid = client.get(f"/api/patterns/{pattern_id}/grid").json()
    full = decode_uint16_layer(base64_to_bytes(grid["layer_full"]))
    w = detail["width"]
    return [[palette.get(v) for v in full[r * w : (r + 1) * w]] for r in range(len(full) // w)]


def _mark(client: TestClient, pattern_id: str, index: int) -> None:
    version = client.get(f"/api/patterns/{pattern_id}/progress").json()["version"]
    response = client.post(
        f"/api/patterns/{pattern_id}/progress",
        json={
            "base_version": version,
            "ops": [{"layer": "full", "index": index, "stitched": True}],
        },
    )
    assert response.status_code == 200, response.text


def _done(client: TestClient, pattern_id: str) -> set[tuple[int, int]]:
    w = client.get(f"/api/patterns/{pattern_id}").json()["width"]
    bitmap = base64_to_bytes(client.get(f"/api/patterns/{pattern_id}/progress").json()["bitmap"])
    return {(i // w, i % w) for i in range(len(bitmap) * 8) if get_bit(bitmap, i)}


def test_three_files_make_one_chart_and_part_four_keeps_progress(client: TestClient) -> None:
    main = _import(client, _oxs("Garden part 1", 4, 3, "310"))
    two = _import(client, _oxs("Garden part 2", 4, 3, "321"))
    three = _import(client, _oxs("Garden part 3", 4, 3, "310"))
    assert _add(client, main, two, 4, 0).json()["part_number"] == 2
    result = _add(client, main, three, 0, 3).json()
    assert (result["width"], result["height"], result["new_threads"]) == (8, 6, 0)

    codes = _codes(client, main)
    assert codes[0] == ["310"] * 4 + ["321"] * 4
    assert codes[5] == ["310"] * 4 + [None] * 4

    # Stitch a few squares, then a later "part 4" arrives.
    for row, col in ((0, 0), (2, 7), (5, 3)):
        _mark(client, main, row * 8 + col)
    before = _done(client, main)
    four = _import(client, _oxs("Garden part 4", 4, 3, "666", backstitch=True))
    result = _add(client, main, four, 4, 3).json()
    assert (result["added_cells"], result["conflicts"], result["new_threads"]) == (12, 0, 1)

    assert _done(client, main) == before
    assert _codes(client, main)[5] == ["310"] * 4 + ["666"] * 4
    grid = client.get(f"/api/patterns/{main}/grid").json()
    assert grid["backstitch"][0]["x1"] == 4 and grid["backstitch"][0]["y2"] == 4
    sources = client.get(f"/api/patterns/{main}/sources").json()
    assert [(s["part_number"], s["x"], s["y"]) for s in sources] == [
        (1, 0, 0),
        (2, 4, 0),
        (3, 0, 3),
        (4, 4, 3),
    ]
    # The separate part charts were only a step: they are gone.
    assert [p["id"] for p in client.get("/api/patterns").json()] == [main]


def test_overlapping_pages_keep_the_main_chart(client: TestClient) -> None:
    main = _import(client, _oxs("A", 4, 2, "310"))
    _mark(client, main, 3)
    part = _import(client, _oxs("B", 4, 2, "321"))
    result = _add(client, main, part, 2, 0).json()  # two columns overlap
    assert (result["width"], result["added_cells"], result["conflicts"]) == (6, 4, 4)
    assert _codes(client, main)[0] == ["310"] * 4 + ["321"] * 2
    assert _done(client, main) == {(0, 3)}


def test_part_progress_comes_along(client: TestClient) -> None:
    main = _import(client, _oxs("A", 2, 2, "310"))
    part = _import(client, _oxs("B", 2, 2, "310"))
    _mark(client, part, 1)  # row 0, col 1 of the part
    _add(client, main, part, 0, 2)
    assert _done(client, main) == {(2, 1)}


def test_bad_requests_are_refused(client: TestClient) -> None:
    main = _import(client, _oxs("A", 2, 2, "310"))
    part = _import(client, _oxs("B", 2, 2, "310"))
    assert _add(client, main, main, 2, 0).status_code == 400
    assert _add(client, main, part, 999, 0).status_code == 400  # over 1000 wide
    assert _add(client, main, "missing", 2, 0).status_code == 404
    assert _add(client, main, part, -1, 0).status_code == 422
    assert len(client.get("/api/patterns").json()) == 2


def test_history_follows_the_wider_chart(client: TestClient) -> None:
    import json

    from app.db import get_session_factory
    from app.models import ProgressEvent

    main = _import(client, _oxs("A", 2, 2, "310"))
    _mark(client, main, 3)  # row 1, col 1
    part = _import(client, _oxs("B", 2, 2, "310"))
    _add(client, main, part, 2, 0)  # now 4 wide: row 1, col 1 is cell 5
    with get_session_factory()() as session:
        [event] = session.query(ProgressEvent).filter_by(pattern_id=main).all()
        assert json.loads(event.ops_json)[0]["index"] == 5
