"""Login sessions. Only SHA-256 hashes of session IDs are stored (ADR 0002)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth.tokens import hash_token, new_session_token
from app.models_auth import AuthSession, User

# Refresh "last seen" (and the sliding expiry) at most this often per session, so
# ordinary requests don't each cause a database write.
REFRESH_INTERVAL = timedelta(minutes=5)


def utcnow() -> datetime:
    return datetime.now(UTC)


def aware(value: datetime) -> datetime:
    """SQLite returns naive datetimes even for timezone-aware columns (always UTC here)."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def create(
    session: Session,
    user: User,
    idle_days: int,
    ip: str | None,
    user_agent: str | None,
    remember: bool = True,
) -> str:
    """Create a session and return the raw token for the cookie."""
    now = utcnow()
    session.execute(delete(AuthSession).where(AuthSession.expires_at < now))
    token = new_session_token()
    session.add(
        AuthSession(
            id_hash=hash_token(token),
            user_id=user.id,
            created_at=now,
            last_seen_at=now,
            expires_at=now + timedelta(days=idle_days),
            ip=ip,
            user_agent=(user_agent or "")[:512] or None,
            remember=remember,
        )
    )
    return token


def find(session: Session, token: str) -> tuple[AuthSession, User] | None:
    row = session.execute(
        select(AuthSession, User)
        .join(User, User.id == AuthSession.user_id)
        .where(AuthSession.id_hash == hash_token(token))
    ).one_or_none()
    if row is None or aware(row[0].expires_at) <= utcnow():
        return None
    if row[1].disabled_at is not None:  # StitchHaven: disabled accounts (ADR 0011)
        return None
    return row[0], row[1]


def refresh_if_due(session: Session, auth_session: AuthSession, idle_days: int) -> bool:
    """Slide the expiry forward; returns True if something changed (caller commits)."""
    now = utcnow()
    if now - aware(auth_session.last_seen_at) < REFRESH_INTERVAL:
        return False
    auth_session.last_seen_at = now
    auth_session.expires_at = now + timedelta(days=idle_days)
    return True


def revoke(session: Session, id_hash: str) -> None:
    session.execute(delete(AuthSession).where(AuthSession.id_hash == id_hash))


def revoke_all(session: Session, user_id: str, keep: str | None = None) -> int:
    stmt = delete(AuthSession).where(AuthSession.user_id == user_id)
    if keep is not None:
        stmt = stmt.where(AuthSession.id_hash != keep)
    result = session.execute(stmt)
    return int(getattr(result, "rowcount", 0) or 0)
