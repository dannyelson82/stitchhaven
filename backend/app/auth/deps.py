"""Who is making this request, and is it allowed (ADR 0002, SECURITY.md).

Every API router except health, auth state, setup and login is included with
``Depends(require_user)`` in ``app/main.py``.
"""

from __future__ import annotations

import ipaddress
import logging
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Depends, Request
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app import ownership
from app.auth import sessions
from app.auth.tokens import hash_token, tokens_equal
from app.config import get_settings
from app.db import get_session
from app.http import api_error
from app.models import AppMeta
from app.models_auth import User

logger = logging.getLogger(__name__)

SESSION_COOKIE = "sh_session"
CSRF_COOKIE = "sh_csrf"
CSRF_HEADER = "x-csrf-token"
API_KEY_HEADER = "x-api-key"
API_KEY_HASH = "api_key_hash"
API_KEY_HINT = "api_key_hint"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


@dataclass(frozen=True)
class Principal:
    user_id: str
    username: str
    kind: Literal["session", "api_key"]
    is_admin: bool
    session_hash: str | None = None

    @property
    def actor(self) -> str:
        return self.username if self.kind == "session" else f"api_key:{self.username}"


def _peer(request: Request) -> str | None:
    return request.client.host if request.client else None


_warned_peers: set[str] = set()


def _trusted_peer(request: Request) -> bool:
    peer = _peer(request)
    trusted = peer is not None and peer in get_settings().trusted_proxy_set
    # Say once per address, so the owner can find the value for the setting.
    if (
        not trusted
        and peer is not None
        and "x-forwarded-for" in request.headers
        and peer not in _warned_peers
        and len(_warned_peers) < 100
    ):
        _warned_peers.add(peer)
        logger.warning(
            "Ignoring X-Forwarded-* headers from %s. If that is your reverse proxy "
            "(for example Tailscale Serve), add it to STITCHHAVEN_TRUSTED_PROXIES.",
            peer,
        )
    return trusted


def client_ip(request: Request) -> str | None:
    """The socket address, or the last ``X-Forwarded-For`` hop when the peer is a
    configured trusted proxy. Never believes the header from anyone else."""
    if _trusted_peer(request):
        forwarded = request.headers.get("x-forwarded-for", "")
        hops = [h.strip() for h in forwarded.split(",") if h.strip()]
        if hops:
            try:
                return str(ipaddress.ip_address(hops[-1]))
            except ValueError:
                pass
    return _peer(request)


def is_https(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    return _trusted_peer(request) and request.headers.get("x-forwarded-proto") == "https"


def setup_required(session: Session) -> bool:
    return not session.scalar(select(exists().where(User.id.is_not(None))))


def find_principal(request: Request, session: Session) -> Principal | None:
    token = request.cookies.get(SESSION_COOKIE)
    if token and len(token) <= 128:
        found = sessions.find(session, token)
        if found is not None:
            auth_session, user = found
            if sessions.refresh_if_due(session, auth_session, get_settings().session_idle_days):
                session.commit()
            return Principal(user.id, user.username, "session", user.is_admin, auth_session.id_hash)
    key = request.headers.get(API_KEY_HEADER)
    if key and len(key) <= 128:
        stored = session.get(AppMeta, API_KEY_HASH)
        if stored is not None and tokens_equal(stored.value, hash_token(key)):
            admin = session.scalars(select(User).where(User.is_admin.is_(True))).first()
            if admin is not None:
                return Principal(admin.id, admin.username, "api_key", False)
    return None


def require_user(request: Request, session: Annotated[Session, Depends(get_session)]) -> Principal:
    """Signed in (session cookie or API key), setup done, and CSRF checked."""
    if setup_required(session):
        raise api_error(409, "setup_required")
    principal = find_principal(request, session)
    if principal is None:
        raise api_error(401, "not_authenticated")
    # StitchHaven: from here on, chart queries only see this person's charts (ADR 0011).
    ownership.scope(session, principal.user_id, principal.is_admin)
    if principal.kind == "session" and request.method not in SAFE_METHODS:
        cookie = request.cookies.get(CSRF_COOKIE) or ""
        header = request.headers.get(CSRF_HEADER) or ""
        if not cookie or not header or not tokens_equal(cookie, header):
            raise api_error(403, "csrf_failed")
    return principal


def require_admin(principal: Annotated[Principal, Depends(require_user)]) -> Principal:
    """StitchHaven: admins only (accounts, full backup and restore; ADR 0011)."""
    if not principal.is_admin:
        raise api_error(403, "admin_required")
    return principal


def require_session_user(principal: Annotated[Principal, Depends(require_user)]) -> Principal:
    """Signed in with a password session: the API key can't change security settings."""
    if principal.kind != "session":
        raise api_error(403, "session_required")
    return principal


UserDep = Annotated[Principal, Depends(require_user)]
SessionUserDep = Annotated[Principal, Depends(require_session_user)]
