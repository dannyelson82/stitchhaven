"""StitchHaven: Settings → AI (SPEC §6 rule 5, ADR 0026).

Everyone signed in can see whether AI is on (to show the AI buttons). Admins change the
settings, check the connection, download a missing model (Ollama) and test on a sample.
"""

from __future__ import annotations

import threading
from dataclasses import asdict, replace
from typing import Annotated, Literal

import numpy as np
from fastapi import APIRouter, Depends
from PIL import Image, ImageDraw
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import audit
from app.ai import settings as ai_settings
from app.ai.provider import AiConfig, AiError, Ollama, provider
from app.ai.review import Facts, Review, chart_png, picture_png, review
from app.auth.deps import UserDep, require_admin
from app.db import get_session
from app.http import api_error

router = APIRouter(prefix="/ai", tags=["ai"])
admin_router = APIRouter(prefix="/ai", tags=["ai"], dependencies=[Depends(require_admin)])
SessionDep = Annotated[Session, Depends(get_session)]


class StatusOut(BaseModel):
    enabled: bool
    provider: str
    vision_model: str
    ocr_model: str


class SettingsIn(BaseModel):
    provider: Literal["none", "ollama", "openai"]
    url: str = Field("", max_length=300, pattern=r"^(|https?://\S+)$")
    vision_model: str = Field(min_length=1, max_length=120)
    ocr_model: str = Field(min_length=1, max_length=120)
    allow_cloud: bool = False


class SettingsOut(SettingsIn):
    pass


class CheckOut(BaseModel):
    reachable: bool
    error: str | None = Field(None, description="Error code when not reachable.")
    message: str | None = None
    models: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list, description="Chosen models not on the server.")


class SuggestionOut(BaseModel):
    kind: str
    area: str
    text: str


class ReviewOut(BaseModel):
    source: str = Field(description='"ai:<model>": these are suggestions, not facts.')
    model: str
    seconds: float
    cached: bool
    suggestions: list[SuggestionOut]


def failure(error: AiError) -> Exception:
    """An :class:`AiError` as an API error the screen can translate."""
    status = 409 if error.code in {"ai_off", "ai_not_local", "ai_model_missing"} else 503
    return api_error(status, error.code, detail=str(error)[:300])


def _settings_out(config: AiConfig) -> SettingsOut:
    return SettingsOut(**{k: v for k, v in asdict(config).items() if k != "timeout"})


@router.get("/status", response_model=StatusOut, summary="Is AI on (for the AI buttons)")
def status(session: SessionDep) -> StatusOut:
    config = ai_settings.load(session)
    return StatusOut(
        enabled=config.enabled,
        provider=config.provider,
        vision_model=config.vision_model,
        ocr_model=config.ocr_model,
    )


@admin_router.get("/settings", response_model=SettingsOut, summary="AI settings (admins)")
def get_ai_settings(session: SessionDep) -> SettingsOut:
    return _settings_out(ai_settings.load(session))


@admin_router.put("/settings", response_model=SettingsOut, summary="Change AI settings")
def put_ai_settings(body: SettingsIn, session: SessionDep, principal: UserDep) -> SettingsOut:
    config = replace(ai_settings.load(session), **body.model_dump())
    ai_settings.save(session, config)
    audit.record(
        session,
        principal.actor,
        "ai.settings_changed",
        None,
        {"provider": config.provider, "allow_cloud": config.allow_cloud},
    )
    session.commit()
    return _settings_out(config)


@admin_router.post("/check", response_model=CheckOut, summary="Check the AI server and models")
def check(session: SessionDep) -> CheckOut:
    config = ai_settings.load(session)
    try:
        models = provider(config).models()
    except AiError as error:
        return CheckOut(reachable=False, error=error.code, message=str(error)[:300])
    have = set(models)
    have |= {m.removesuffix(":latest") for m in models}
    missing = [m for m in dict.fromkeys((config.vision_model, config.ocr_model)) if m not in have]
    return CheckOut(reachable=True, error=None, message=None, models=models, missing=missing)


_pulling: set[str] = set()


@admin_router.post(
    "/pull/{model}",
    status_code=202,
    summary="Download a chosen model on the Ollama server (runs in the background)",
)
def pull(model: str, session: SessionDep, principal: UserDep) -> dict[str, str]:
    config = ai_settings.load(session)
    if model not in (config.vision_model, config.ocr_model):
        raise api_error(400, "ai_model_not_chosen")
    try:
        ai = provider(config)
    except AiError as error:
        raise failure(error) from error
    if not isinstance(ai, Ollama):
        raise api_error(409, "ai_pull_ollama_only")
    if model not in _pulling:
        _pulling.add(model)

        def run() -> None:
            try:
                ai.pull(model)
            except AiError:
                pass
            finally:
                _pulling.discard(model)

        threading.Thread(target=run, daemon=True, name=f"ai-pull-{model}").start()
        audit.record(session, principal.actor, "ai.model_pulled", None, {"model": model})
        session.commit()
    return {"status": "downloading", "model": model}


def _sample() -> tuple[bytes, bytes, Facts]:
    """A drawn picture (a sun over a hill and a house) and a rough chart of it."""
    picture = Image.new("RGB", (480, 360), (122, 174, 224))
    draw = ImageDraw.Draw(picture)
    draw.ellipse((350, 40, 430, 120), fill=(255, 211, 110))
    draw.polygon([(0, 260), (240, 180), (480, 250), (480, 360), (0, 360)], fill=(78, 122, 60))
    draw.rectangle((150, 190, 270, 290), fill=(200, 80, 60), outline=(30, 30, 30), width=3)
    draw.polygon([(140, 195), (210, 140), (280, 195)], fill=(90, 60, 50))
    small = picture.resize((48, 36), Image.Resampling.BOX).quantize(8)
    palette = small.getpalette() or []
    hexes = ["#{:02x}{:02x}{:02x}".format(*palette[i * 3 : i * 3 + 3]) for i in range(8)]
    grid = np.asarray(small, dtype=np.int32) + 1
    facts = Facts(48, 36, 8, "white Aida", "14", "3.4 × 2.6 in", 0, 0)
    return picture_png(picture), chart_png(grid, hexes, "#ffffff"), facts


@admin_router.post("/test", response_model=ReviewOut, summary="Test the picture model on a sample")
def test_sample(session: SessionDep) -> ReviewOut:
    config = ai_settings.load(session)
    picture, chart, facts = _sample()
    try:
        result = review(provider(config), config, picture, chart, facts, use_cache=False)
    except AiError as error:
        raise failure(error) from error
    return review_out(result)


def review_out(result: Review) -> ReviewOut:
    return ReviewOut(
        source=result.source,
        model=result.model,
        seconds=result.seconds,
        cached=result.cached,
        suggestions=[
            SuggestionOut(kind=s.kind, area=s.area, text=s.text) for s in result.suggestions
        ],
    )
