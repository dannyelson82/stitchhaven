"""StitchHaven (ADR 0035): the MCP endpoint gives an agent Create and the editor."""

from __future__ import annotations

import base64
import io
import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.db import get_session_factory
from app.models_auth import AuditLog
from app.seed import DEMO_PATTERN_ID, seed_demo_pattern


class Agent:
    def __init__(self, client: TestClient, key: str) -> None:
        self.client = client
        self.headers = {"Authorization": f"Bearer {key}"}
        self.next_id = 0

    def rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self.next_id += 1
        message = {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params or {}}
        response = self.client.post("/mcp", json=message, headers=self.headers)
        assert response.status_code == 200, response.text
        body: dict[str, Any] = response.json()
        return body

    def call(self, tool: str, **arguments: Any) -> list[dict[str, Any]]:
        body = self.rpc("tools/call", {"name": tool, "arguments": arguments})
        assert "result" in body, body
        assert body["result"]["isError"] is False, body["result"]["content"][0]["text"]
        content: list[dict[str, Any]] = body["result"]["content"]
        return content

    def fails(self, tool: str, **arguments: Any) -> str:
        body = self.rpc("tools/call", {"name": tool, "arguments": arguments})
        assert body["result"]["isError"] is True, body
        message: str = body["result"]["content"][0]["text"]
        return message

    def data(self, tool: str, **arguments: Any) -> Any:
        return json.loads(self.call(tool, **arguments)[0]["text"])


@pytest.fixture
def agent(client: TestClient) -> Iterator[Agent]:
    with get_session_factory()() as session:
        seed_demo_pattern(session)
    key = client.post("/api/auth/api-key").json()["api_key"]
    with TestClient(client.app) as other:
        yield Agent(other, key)


def _picture() -> str:
    image = Image.new("RGB", (240, 160), (250, 250, 245))
    draw = ImageDraw.Draw(image)
    draw.ellipse((30, 20, 130, 120), fill=(200, 30, 40))
    draw.rectangle((150, 40, 220, 140), fill=(20, 60, 160))
    out = io.BytesIO()
    image.save(out, format="PNG")
    return base64.b64encode(out.getvalue()).decode()


def test_handshake_and_tool_list(agent: Agent) -> None:
    hello = agent.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}})
    assert hello["result"]["protocolVersion"] == "2025-06-18"
    assert hello["result"]["serverInfo"]["name"] == "stitchhaven"
    note = agent.client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        headers=agent.headers,
    )
    assert note.status_code == 202
    names = {t["name"] for t in agent.rpc("tools/list")["result"]["tools"]}
    assert {
        "stitchhaven_list_charts",
        "stitchhaven_view_chart",
        "stitchhaven_read_cells",
        "stitchhaven_edit_chart",
        "stitchhaven_new_chart",
        "stitchhaven_create_from_image",
        "stitchhaven_make_versions",
        "stitchhaven_start_chart",
    } <= names
    assert all(name.startswith("stitchhaven_") for name in names)
    assert agent.rpc("nope")["error"]["code"] == -32601
    assert "activity" in agent.data("stitchhaven_chart_activity", chart_id=DEMO_PATTERN_ID)
    assert "waiting" in agent.data("stitchhaven_import_status")


def test_needs_a_key_and_refuses_other_web_pages(client: TestClient) -> None:
    with TestClient(client.app) as stranger:
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        assert stranger.post("/mcp", json=message).status_code == 401
        key = client.post("/api/auth/api-key").json()["api_key"]
        evil = stranger.post(
            "/mcp",
            json=message,
            headers={"Authorization": f"Bearer {key}", "Origin": "http://evil.example"},
        )
        assert evil.status_code == 403


def test_read_view_and_edit_a_chart(agent: Agent) -> None:
    charts = agent.data("stitchhaven_list_charts")
    assert [c["id"] for c in charts] == [DEMO_PATTERN_ID]
    info = agent.data("stitchhaven_get_chart", chart_id=DEMO_PATTERN_ID)
    assert info["width"] == 255 and info["key"][0]["key"] == 1

    picture = agent.call(
        "stitchhaven_view_chart", chart_id=DEMO_PATTERN_ID, x=0, y=0, width=30, height=20
    )
    assert picture[1]["type"] == "image" and picture[1]["mimeType"] == "image/png"
    image = Image.open(io.BytesIO(base64.b64decode(picture[1]["data"])))
    assert image.width > 30 * 6  # zoomed in, with grid lines

    agent.call(
        "stitchhaven_edit_chart",
        chart_id=DEMO_PATTERN_ID,
        operations=[
            {"op": "add_thread", "code": "321"},
            {"op": "rect", "colour": "321", "x": 0, "y": 0, "width": 3, "height": 2},
            {"op": "backstitch", "colour": "321", "lines": [[0, 0, 3, 0]]},
        ],
        allow_progress_loss=True,  # the demo chart is partly stitched
    )
    rows = agent.call(
        "stitchhaven_read_cells", chart_id=DEMO_PATTERN_ID, x=0, y=0, width=3, height=2
    )
    key_321 = next(
        k["key"]
        for k in agent.data("stitchhaven_get_chart", chart_id=DEMO_PATTERN_ID)["key"]
        if k["thread"] == "DMC 321"
    )
    assert rows[0]["text"].splitlines()[1:] == [f"{key_321} {key_321} {key_321}"] * 2
    with get_session_factory()() as session:
        assert session.query(AuditLog).filter(AuditLog.action == "pattern.edited").count() == 1
        actor = session.query(AuditLog).filter(AuditLog.action == "pattern.edited").one().actor
    assert actor.startswith("api_key:")


def test_stitched_squares_are_not_lost_without_asking(agent: Agent, client: TestClient) -> None:
    def stitched() -> int:
        count: int = client.get(f"/api/patterns/{DEMO_PATTERN_ID}/progress").json()[
            "stitched_count"
        ]
        return count

    progress = client.get(f"/api/patterns/{DEMO_PATTERN_ID}/progress").json()
    marked = client.post(
        f"/api/patterns/{DEMO_PATTERN_ID}/progress",
        json={
            "base_version": progress["version"],
            "ops": [{"layer": "full", "index": 0, "stitched": True}],
        },
    )
    assert marked.status_code == 200
    before = stitched()
    change = [
        {"op": "add_thread", "code": "321"},
        {"op": "paint", "colour": "321", "cells": [[0, 0]]},
    ]
    first = agent.data("stitchhaven_edit_chart", chart_id=DEMO_PATTERN_ID, operations=change)
    assert first["saved"] is False and first["progress_lost"] == 1
    assert stitched() == before
    second = agent.data(
        "stitchhaven_edit_chart",
        chart_id=DEMO_PATTERN_ID,
        operations=change,
        allow_progress_loss=True,
    )
    assert second["saved"] is True
    assert stitched() == before - 1


def test_bad_edits_explain_themselves_and_change_nothing(agent: Agent) -> None:
    before = agent.call(
        "stitchhaven_read_cells", chart_id=DEMO_PATTERN_ID, x=0, y=0, width=4, height=1
    )
    message = agent.fails(
        "stitchhaven_edit_chart",
        chart_id=DEMO_PATTERN_ID,
        operations=[
            {"op": "rect", "colour": 1, "x": 0, "y": 0, "width": 4, "height": 1},
            {"op": "paint", "colour": "999", "cells": [[0, 0]]},
        ],
    )
    assert "Operation 2" in message and "add_thread" in message
    after = agent.call(
        "stitchhaven_read_cells", chart_id=DEMO_PATTERN_ID, x=0, y=0, width=4, height=1
    )
    assert before == after
    assert "pattern_not_found" in agent.fails("stitchhaven_get_chart", chart_id="nope")


def test_from_a_picture_to_an_edited_chart(agent: Agent) -> None:
    design = agent.data("stitchhaven_create_from_image", image_base64=_picture(), name="Shapes")
    assert design["picture"] == "240 × 160 pixels"
    size = agent.data("stitchhaven_suggest_fabrics", design_id=design["design_id"], width=40)
    assert size["width"] == 40 and size["suggestions"]
    fabric_id = size["suggestions"][0]["fabric"]["id"]
    made = agent.call(
        "stitchhaven_make_versions",
        design_id=design["design_id"],
        width=40,
        fabric_id=fabric_id,
        presets=["beginner", "classic"],
    )
    summaries = [json.loads(c["text"]) for c in made[:-1:2]]
    assert [s["preset"] for s in summaries] == ["beginner", "classic"]
    assert all(c["type"] == "image" for c in made[1:-1:2])
    version_id = summaries[1]["version_id"]
    fixed = agent.call(
        "stitchhaven_fix_confetti", design_id=design["design_id"], version_id=version_id
    )
    assert fixed[1]["type"] == "image"
    started = agent.data(
        "stitchhaven_start_chart", design_id=design["design_id"], version_id=version_id
    )
    chart_id = started["chart_id"]
    info = agent.data("stitchhaven_get_chart", chart_id=chart_id)
    assert info["name"] == "Shapes" and info["width"] == 40 and info["height"] == 27
    agent.call(
        "stitchhaven_edit_chart",
        chart_id=chart_id,
        operations=[
            {"op": "add_thread", "hex": "#ffd700"},
            {"op": "knots", "colour": len(info["key"]) + 1, "cells": [[1, 1]]},
        ],
    )
    assert agent.data("stitchhaven_get_chart", chart_id=chart_id)["knots"] == 1


def test_a_blank_chart_to_draw_on(agent: Agent) -> None:
    made = agent.data(
        "stitchhaven_new_chart",
        name="Heart",
        width=20,
        height=15,
        threads=["DMC 321", "Anchor 403"],
    )
    assert [k["thread"] for k in made["key"]] == ["DMC 321", "Anchor 403"]
    agent.call(
        "stitchhaven_edit_chart",
        chart_id=made["chart_id"],
        operations=[
            {
                "op": "rows",
                "x": 2,
                "y": 2,
                "rows": [". 1 . 1 .", "1 1 1 1 1", ". 1 1 1 .", ". . 1 . ."],
            }
        ],
    )
    info = agent.data("stitchhaven_get_chart", chart_id=made["chart_id"])
    assert info["full_stitches"] == 11 and info["key"][0]["full_stitches"] == 11
    assert any(c["id"] == made["chart_id"] for c in agent.data("stitchhaven_list_charts"))


def test_an_agent_only_sees_its_person_s_charts(agent: Agent, client: TestClient) -> None:
    password = "another good password"
    client.post("/api/admin/users", json={"username": "friend", "password": password})
    with TestClient(client.app) as friend:
        signed = friend.post("/api/auth/login", json={"username": "friend", "password": password})
        friend.headers["X-CSRF-Token"] = signed.json()["csrf_token"]
        key = friend.post("/api/auth/api-key").json()["api_key"]
    theirs = Agent(agent.client, key)
    assert theirs.data("stitchhaven_list_charts") == []
    assert "pattern_not_found" in theirs.fails("stitchhaven_view_chart", chart_id=DEMO_PATTERN_ID)
    assert "pattern_not_found" in theirs.fails(
        "stitchhaven_edit_chart",
        chart_id=DEMO_PATTERN_ID,
        operations=[{"op": "paint", "colour": 1, "cells": [[0, 0]]}],
    )
