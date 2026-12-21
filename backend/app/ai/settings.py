"""StitchHaven: AI settings (ADR 0026). The server's environment gives the defaults
(``STITCHHAVEN_AI_*``, also in the Unraid template); what an admin saves in
Settings → AI wins. Stored server-wide (``user_settings`` row with no owner)."""

from __future__ import annotations

from dataclasses import asdict, replace
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.provider import AiConfig, ProviderName
from app.config import get_settings
from app.models_stitch import UserSetting

KEY = "ai"
PROVIDERS: tuple[ProviderName, ...] = ("none", "ollama", "openai")


def defaults() -> AiConfig:
    s = get_settings()
    name = s.ai_provider if s.ai_provider in PROVIDERS else "none"
    return AiConfig(
        provider=name,
        url=s.ai_url,
        vision_model=s.ai_vision_model,
        ocr_model=s.ai_ocr_model,
        allow_cloud=s.ai_allow_cloud,
        timeout=s.ai_timeout_seconds,
    )


def _row(session: Session) -> UserSetting | None:
    return session.scalars(
        select(UserSetting).where(UserSetting.owner_id.is_(None), UserSetting.key == KEY)
    ).first()


def load(session: Session) -> AiConfig:
    config = defaults()
    row = _row(session)
    if row is None or not isinstance(row.value, dict):
        return config
    saved: dict[str, Any] = {
        k: v
        for k, v in row.value.items()
        if k in {"provider", "url", "vision_model", "ocr_model", "allow_cloud"}
    }
    if saved.get("provider") not in PROVIDERS:
        saved.pop("provider", None)
    return replace(config, **saved)


def save(session: Session, config: AiConfig) -> None:
    value = {k: v for k, v in asdict(config).items() if k != "timeout"}
    row = _row(session)
    if row is None:
        session.add(UserSetting(owner_id=None, key=KEY, value=value))
    else:
        row.value = value
    session.flush()
