"""StitchHaven: local AI (ADR 0026), against recorded answers only (no live model)."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import create_images
import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai import provider as ai_provider
from app.ai.provider import AiConfig, AiError, OpenAICompatible, is_local, provider
from app.ai.review import Facts, chart_png, review

RECORDED = json.loads(
    (Path(__file__).parent / "fixtures" / "ai" / "review_preview.v1.ollama.json").read_text()
)
OLLAMA = AiConfig(provider="ollama", url="http://127.0.0.1:11434")
FACTS = Facts(48, 36, 8, "white Aida", "14", "3.4 × 2.6 in", 0, 0)
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC"
)


class Fake(httpx.MockTransport):
    """An AI server that answers from a script and remembers what it was asked."""

    def __init__(self, answers: dict[str, Callable[[httpx.Request], httpx.Response]]) -> None:
        self.requests: list[httpx.Request] = []

        def handle(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return answers[request.url.path](request)

        super().__init__(handle)


def chat(body: dict[str, Any]) -> Callable[[httpx.Request], httpx.Response]:
    return lambda _: httpx.Response(200, json=body)


def tags(*names: str) -> Callable[[httpx.Request], httpx.Response]:
    return lambda _: httpx.Response(200, json={"models": [{"name": n} for n in names]})


@pytest.mark.parametrize(
    ("url", "local"),
    [
        ("http://127.0.0.1:11434", True),
        ("http://192.168.1.20:11434", True),
        ("http://100.64.2.3:11434", True),  # Tailscale
        ("http://ollama:11434", True),  # a container name
        ("http://tower.example.ts.net:11434", True),
        ("https://8.8.8.8/v1", False),
        ("not a url", False),
    ],
)
def test_only_local_servers_count_as_local(url: str, local: bool) -> None:
    assert is_local(url) is local


def test_cloud_servers_are_refused_unless_allowed() -> None:
    cloud = AiConfig(provider="openai", url="https://8.8.8.8")
    with pytest.raises(AiError) as refused:
        provider(cloud)
    assert refused.value.code == "ai_not_local"
    assert isinstance(
        provider(AiConfig("openai", "https://8.8.8.8", allow_cloud=True)), OpenAICompatible
    )
    with pytest.raises(AiError) as off:
        provider(AiConfig())
    assert off.value.code == "ai_off"


def test_ollama_review_from_a_recorded_answer() -> None:
    fake = Fake({"/api/chat": chat(RECORDED)})
    result = review(provider(OLLAMA, fake), OLLAMA, PNG, PNG, FACTS, use_cache=False)
    sent = json.loads(fake.requests[0].content)
    assert sent["think"] is False and sent["stream"] is False
    assert sent["format"]["required"] == ["suggestions"]
    assert len(sent["messages"][0]["images"]) == 2
    assert "48 × 36 stitches" in sent["messages"][0]["content"]
    assert result.source == "ai:qwen3-vl:4b-instruct"
    assert 1 <= len(result.suggestions) <= 5
    assert all(s.text and s.kind and s.area for s in result.suggestions)


def test_a_thinking_only_answer_is_explained() -> None:
    fake = Fake({"/api/chat": chat({"message": {"content": "", "thinking": "Hmm"}})})
    with pytest.raises(AiError) as error:
        provider(OLLAMA, fake).ask("m", "p", [], {})
    assert error.value.code == "ai_bad_answer" and "instruct" in str(error.value)


def test_odd_answers_are_cleaned_and_cached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STITCHHAVEN_DATA_DIR", str(tmp_path))
    from app.config import get_settings

    get_settings.cache_clear()
    odd = {
        "suggestions": [
            {"kind": "glitter", "area": "everywhere", "suggestion": "  Use more red.  "},
            {"kind": "colour", "area": "top", "suggestion": ""},
            "not an object",
            *({"kind": "detail", "area": "centre", "suggestion": f"Tip {i}"} for i in range(8)),
        ]
    }
    fake = Fake(
        {"/api/chat": chat({"message": {"content": "```json\n" + json.dumps(odd) + "\n```"}})}
    )
    ai = provider(OLLAMA, fake)
    first = review(ai, OLLAMA, PNG, PNG, FACTS)
    assert [(s.kind, s.area, s.text) for s in first.suggestions[:1]] == [
        ("other", "whole", "Use more red.")
    ]
    assert len(first.suggestions) == 5 and not first.cached
    again = review(ai, OLLAMA, PNG, PNG, FACTS)
    assert again.cached and len(fake.requests) == 1
    get_settings.cache_clear()


def test_openai_compatible_servers_get_pictures_as_data_urls() -> None:
    answer = {
        "choices": [{"message": {"content": '{"suggestions": []}'}}],
        "usage": {"total_tokens": 9},
    }
    fake = Fake({"/v1/chat/completions": chat(answer)})
    config = AiConfig(provider="openai", url="http://127.0.0.1:1234")
    result = provider(config, fake).ask("m", "p", [PNG], {"type": "object"})
    sent = json.loads(fake.requests[0].content)
    assert sent["messages"][0]["content"][1]["image_url"]["url"].startswith(
        "data:image/png;base64,"
    )
    assert sent["response_format"]["type"] == "json_schema"
    assert result.data == {"suggestions": []} and result.tokens == 9


def test_chart_png_draws_fabric_stitches_and_outlines() -> None:
    import io

    import numpy as np
    from PIL import Image

    grid = np.array([[0, 1], [2, 1]], np.int32)
    png = chart_png(grid, ["#ff0000", "#0000ff"], "#ffffff", [(1, 0, 1, 2)], "#000000")
    image = Image.open(io.BytesIO(png)).convert("RGB")
    assert image.size[0] == image.size[1] >= 300
    assert image.getpixel((5, 5)) == (255, 255, 255)
    assert image.getpixel((image.size[0] - 5, 5)) == (255, 0, 0)
    assert image.getpixel((image.size[0] // 2, image.size[1] // 2)) == (0, 0, 0)


@pytest.fixture
def fake_server(monkeypatch: pytest.MonkeyPatch) -> Iterator[Fake]:
    fake = Fake(
        {
            "/api/tags": tags("glm-ocr:latest", "qwen3-vl:8b"),
            "/api/chat": chat(RECORDED),
            "/api/pull": lambda _: httpx.Response(200, json={"status": "success"}),
        }
    )
    monkeypatch.setattr(ai_provider, "TRANSPORT", fake)
    yield fake


def test_settings_check_and_review_through_the_api(client: TestClient, fake_server: Fake) -> None:
    assert client.get("/api/ai/status").json()["enabled"] is False
    settings = client.put(
        "/api/ai/settings",
        json={
            "provider": "ollama",
            "url": "http://127.0.0.1:11434",
            "vision_model": "qwen3-vl:4b-instruct",
            "ocr_model": "glm-ocr",
        },
    )
    assert settings.status_code == 200, settings.text
    assert client.get("/api/ai/status").json()["enabled"] is True
    check = client.post("/api/ai/check").json()
    assert check["reachable"] and check["missing"] == ["qwen3-vl:4b-instruct"]
    assert client.post("/api/ai/pull/qwen3-vl:4b-instruct").status_code == 202
    assert client.post("/api/ai/pull/some-other-model").status_code == 400

    png, _ = create_images.pet()
    design = client.post(
        "/api/create/designs", files={"file": ("cat.png", png, "image/png")}, data={"name": "Cat"}
    ).json()["id"]
    version = client.post(
        f"/api/create/designs/{design}/versions", json={"width": 60, "presets": ["classic"]}
    ).json()[0]
    reviewed = client.post(
        f"/api/create/designs/{design}/versions/{version['id']}/review", json={"language": "fr"}
    )
    assert reviewed.status_code == 200, reviewed.text
    body = reviewed.json()
    assert body["source"] == "ai:qwen3-vl:4b-instruct" and body["suggestions"]
    asked = json.loads(fake_server.requests[-1].content)["messages"][0]["content"]
    assert "60 × 48 stitches" in asked and "in French" in asked
    # Suggestions only: the version is unchanged, so its chart is the version's grid.
    started = client.post(
        f"/api/create/designs/{design}/versions/{version['id']}/start", json={}
    ).json()
    grid = client.get(f"/api/patterns/{started['pattern_id']}/grid").json()
    assert grid["layer_full"] == version["grid"]


def test_review_when_ai_is_off_or_cloud(client: TestClient) -> None:
    png, _ = create_images.pet()
    design = client.post(
        "/api/create/designs", files={"file": ("cat.png", png, "image/png")}, data={"name": "Cat"}
    ).json()["id"]
    version = client.post(
        f"/api/create/designs/{design}/versions", json={"width": 40, "presets": ["classic"]}
    ).json()[0]
    off = client.post(f"/api/create/designs/{design}/versions/{version['id']}/review", json={})
    assert off.status_code == 409 and off.json()["detail"]["code"] == "ai_off"
    client.put(
        "/api/ai/settings",
        json={
            "provider": "openai",
            "url": "https://8.8.8.8",
            "vision_model": "m",
            "ocr_model": "o",
        },
    )
    cloud = client.post(f"/api/create/designs/{design}/versions/{version['id']}/review", json={})
    assert cloud.json()["detail"]["code"] == "ai_not_local"
    assert client.post("/api/ai/check").json()["error"] == "ai_not_local"
