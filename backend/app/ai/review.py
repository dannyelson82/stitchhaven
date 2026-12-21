"""StitchHaven: "Review my preview" (addendum §4.5, ADR 0026).

A vision model compares the picture with the chart made from it and suggests up to five
changes. Suggestions only: nothing here changes a chart. Each answer is checked against
the prompt's schema (anything else is dropped) and cached.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageDraw

from app.ai import cache
from app.ai.prompts import prompt
from app.ai.provider import AiConfig, AiError, Provider

PROMPT = ("review_preview", 1)
LONG_SIDE = 768
"""Pictures are sent at most this many pixels on their long side."""
MAX_TEXT = 300
LANGUAGES = {"en": "English", "fr": "French"}


@dataclass(frozen=True)
class Suggestion:
    kind: str
    area: str
    text: str


@dataclass(frozen=True)
class Review:
    model: str
    seconds: float
    cached: bool
    suggestions: list[Suggestion]

    @property
    def source(self) -> str:
        return f"ai:{self.model}"


@dataclass(frozen=True)
class Facts:
    width: int
    height: int
    colours: int
    fabric: str
    count: str
    inches: str
    faces: int
    outlines: int


def _png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()


def picture_png(image: Image.Image) -> bytes:
    small = image.convert("RGB")
    small.thumbnail((LONG_SIDE, LONG_SIDE), Image.Resampling.LANCZOS)
    return _png(small)


def chart_png(
    grid: NDArray[np.int32],
    palette_hex: list[str],
    fabric_hex: str,
    backstitch: Sequence[tuple[int, int, int, int]] = (),
    backstitch_hex: str | None = None,
) -> bytes:
    """The chart as the stitcher would see it: one flat square per stitch, fabric where
    unstitched, outlines on top."""
    height, width = grid.shape
    scale = max(1, LONG_SIDE // max(width, height))

    def rgb(h: str) -> tuple[int, int, int]:
        return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)

    colours = np.array([rgb(fabric_hex), *(rgb(h) for h in palette_hex)], dtype=np.uint8)
    flat = Image.fromarray(colours[np.clip(grid, 0, len(colours) - 1)])
    image = flat.resize((width * scale, height * scale), Image.Resampling.NEAREST)
    if backstitch and backstitch_hex:
        draw = ImageDraw.Draw(image)
        for x1, y1, x2, y2 in backstitch:
            draw.line(
                (x1 * scale, y1 * scale, x2 * scale, y2 * scale),
                fill=rgb(backstitch_hex),
                width=max(1, scale // 3),
            )
    return _png(image)


def _suggestions(data: dict[str, Any], schema: dict[str, Any]) -> list[Suggestion]:
    item = schema["properties"]["suggestions"]["items"]["properties"]
    kinds, areas = set(item["kind"]["enum"]), set(item["area"]["enum"])
    out: list[Suggestion] = []
    raw = data.get("suggestions")
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        text = str(entry.get("suggestion", "")).strip()
        if not text:
            continue
        kind = entry.get("kind") if entry.get("kind") in kinds else "other"
        area = entry.get("area") if entry.get("area") in areas else "whole"
        out.append(Suggestion(str(kind), str(area), text[:MAX_TEXT]))
    return out[:5]


def review(
    ai: Provider,
    config: AiConfig,
    picture: bytes,
    chart: bytes,
    facts: Facts,
    language: str = "en",
    *,
    use_cache: bool = True,
) -> Review:
    """Ask ``config.vision_model`` to review ``chart`` (PNG) against ``picture`` (PNG)."""
    p = prompt(*PROMPT)
    text = p.text.format(
        width=facts.width,
        height=facts.height,
        colours=facts.colours,
        fabric=facts.fabric,
        count=facts.count,
        inches=facts.inches,
        faces=facts.faces,
        outlines="yes" if facts.outlines else "none",
        language=LANGUAGES.get(language, "English"),
    )
    model = config.vision_model
    name = cache.key(picture, chart, p.id, model, text)
    stored = cache.get(name) if use_cache else None
    if stored is not None:
        return Review(model, float(stored.get("seconds", 0)), True, _suggestions(stored, p.schema))
    answer = ai.ask(model, text, [picture, chart], p.schema)
    if not isinstance(answer.data.get("suggestions"), list):
        raise AiError("ai_bad_answer", "The model's answer has no suggestions list.")
    cache.put(name, {**answer.data, "seconds": answer.seconds})
    return Review(model, answer.seconds, False, _suggestions(answer.data, p.schema))
