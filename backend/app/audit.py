"""StitchHaven: audit log helper (ADR 0003)."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.models_auth import AuditLog

logger = logging.getLogger("stitchhaven.audit")


def record(
    session: Session,
    actor: str,
    action: str,
    target: str | None = None,
    detail: dict[str, Any] | None = None,
) -> None:
    """Add an audit entry to ``session``; it is committed with the caller's transaction."""
    session.add(AuditLog(actor=actor[:64], action=action, target=target, detail=detail))
    logger.info("audit: %s by %s", action, actor)
