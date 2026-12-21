"""StitchHaven: talking to a local AI server (SPEC §6, ADR 0026).

Two kinds of server: Ollama (``/api/chat``) and anything OpenAI-compatible (LM Studio,
llama.cpp server, vLLM, LocalAI: ``/v1/chat/completions``). Both are asked for JSON that
follows a schema, with pictures attached. Servers outside the local network (and
Tailscale) are refused unless the admin allows cloud providers.

Nothing here decides anything: callers treat every answer as a suggestion tagged
``ai:<model>``.
"""

from __future__ import annotations

import base64
import ipaddress
import json
import socket
import time
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol
from urllib.parse import urlparse

import httpx

ProviderName = Literal["none", "ollama", "openai"]
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")
TRANSPORT: httpx.BaseTransport | None = None
"""Tests replay recorded answers through this (SPEC §6.1: no live model in CI)."""


class AiError(Exception):
    """The AI server can't be used: not set up, refused, unreachable, or a bad answer.
    ``code`` is stable for the screen (``ai_off``, ``ai_not_local``, ``ai_unreachable``,
    ``ai_model_missing``, ``ai_bad_answer``, ``ai_timeout``)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class AiConfig:
    provider: ProviderName = "none"
    url: str = ""
    vision_model: str = "qwen3-vl:4b-instruct"
    ocr_model: str = "glm-ocr"
    allow_cloud: bool = False
    timeout: float = 180.0

    @property
    def enabled(self) -> bool:
        return self.provider != "none" and bool(self.url.strip())


@dataclass
class Answer:
    data: dict[str, Any]
    model: str
    seconds: float
    tokens: int = 0
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def source(self) -> str:
        return f"ai:{self.model}"


def is_local(url: str) -> bool:
    """True when ``url``'s host is this machine, the local network or Tailscale."""
    host = urlparse(url).hostname or ""
    if not host:
        return False
    if host == "localhost" or host.endswith((".local", ".lan", ".home.arpa", ".ts.net")):
        return True
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except OSError:
        # Not resolvable here: only a bare name (a container or LAN name) counts as local.
        return "." not in host
    for address in addresses:
        ip = ipaddress.ip_address(str(address).split("%")[0])
        if not (ip.is_private or ip.is_loopback or ip.is_link_local or ip in TAILSCALE):
            return False
    return bool(addresses)


class Provider(Protocol):
    def models(self) -> list[str]: ...

    def ask(
        self, model: str, prompt: str, images: list[bytes], schema: dict[str, Any]
    ) -> Answer: ...


class _Base:
    def __init__(self, config: AiConfig, transport: httpx.BaseTransport | None = None) -> None:
        if not config.enabled:
            raise AiError("ai_off", "AI is turned off.")
        if not config.allow_cloud and not is_local(config.url):
            raise AiError(
                "ai_not_local",
                "The AI server isn't on the local network. An admin can allow cloud "
                "providers in Settings → AI.",
            )
        self.config = config
        self.client = httpx.Client(
            base_url=config.url.rstrip("/"),
            timeout=httpx.Timeout(config.timeout, connect=5.0),
            transport=transport or TRANSPORT,
        )

    def _send(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = self.client.request(method, path, **kwargs)
        except httpx.TimeoutException as exc:
            raise AiError("ai_timeout", "The AI server took too long to answer.") from exc
        except httpx.HTTPError as exc:
            raise AiError("ai_unreachable", f"Can't reach the AI server: {exc}") from exc
        if response.status_code == 404 and "model" in response.text.lower():
            raise AiError("ai_model_missing", response.text[:300])
        if response.status_code >= 400:
            raise AiError("ai_unreachable", f"The AI server said {response.status_code}.")
        try:
            body = response.json()
        except ValueError as exc:
            raise AiError("ai_bad_answer", "The AI server's answer isn't JSON.") from exc
        if not isinstance(body, dict):
            raise AiError("ai_bad_answer", "The AI server's answer isn't a JSON object.")
        return body


def _parse(text: str) -> dict[str, Any]:
    """The JSON object in a model's text (some models wrap it in ``` fences)."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{") :]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise AiError("ai_bad_answer", "The model gave no JSON answer.")
    try:
        data = json.loads(text[start : end + 1])
    except ValueError as exc:
        raise AiError("ai_bad_answer", "The model's JSON answer is broken.") from exc
    if not isinstance(data, dict):
        raise AiError("ai_bad_answer", "The model's answer isn't a JSON object.")
    return data


class Ollama(_Base):
    def models(self) -> list[str]:
        body = self._send("GET", "/api/tags")
        return sorted(str(m.get("name", "")) for m in body.get("models", []) if m.get("name"))

    def ask(self, model: str, prompt: str, images: list[bytes], schema: dict[str, Any]) -> Answer:
        started = time.monotonic()
        body = self._send(
            "POST",
            "/api/chat",
            json={
                "model": model,
                "stream": False,
                "think": False,
                "format": schema,
                "keep_alive": "5m",
                "options": {"temperature": 0.2},
                "messages": [
                    {
                        "role": "user",
                        "content": prompt,
                        "images": [base64.b64encode(image).decode() for image in images],
                    }
                ],
            },
        )
        content = str(body.get("message", {}).get("content", ""))
        if not content.strip():
            raise AiError(
                "ai_bad_answer",
                "The model answered with thinking only. Use an instruct model (for "
                "example qwen3-vl:4b-instruct).",
            )
        return Answer(
            _parse(content),
            model,
            round(time.monotonic() - started, 1),
            int(body.get("eval_count", 0) or 0) + int(body.get("prompt_eval_count", 0) or 0),
            body,
        )

    def pull(self, model: str) -> None:
        """Ask Ollama to download ``model`` (it can take minutes)."""
        self._send("POST", "/api/pull", json={"model": model, "stream": False})


class OpenAICompatible(_Base):
    def models(self) -> list[str]:
        body = self._send("GET", "/v1/models")
        return sorted(str(m.get("id", "")) for m in body.get("data", []) if m.get("id"))

    def ask(self, model: str, prompt: str, images: list[bytes], schema: dict[str, Any]) -> Answer:
        started = time.monotonic()
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        content += [
            {
                "type": "image_url",
                "image_url": {"url": "data:image/png;base64," + base64.b64encode(i).decode()},
            }
            for i in images
        ]
        body = self._send(
            "POST",
            "/v1/chat/completions",
            json={
                "model": model,
                "temperature": 0.2,
                "messages": [{"role": "user", "content": content}],
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "answer", "schema": schema},
                },
            },
        )
        try:
            text = str(body["choices"][0]["message"]["content"] or "")
        except (KeyError, IndexError, TypeError) as exc:
            raise AiError("ai_bad_answer", "The AI server's answer has no message.") from exc
        usage = body.get("usage") or {}
        return Answer(
            _parse(text),
            model,
            round(time.monotonic() - started, 1),
            int(usage.get("total_tokens", 0) or 0),
            body,
        )


def provider(
    config: AiConfig, transport: httpx.BaseTransport | None = None
) -> Ollama | OpenAICompatible:
    """The provider for ``config``; :class:`AiError` ``ai_off`` when AI is off."""
    if config.provider == "ollama":
        return Ollama(config, transport)
    if config.provider == "openai":
        return OpenAICompatible(config, transport)
    raise AiError("ai_off", "AI is turned off.")
