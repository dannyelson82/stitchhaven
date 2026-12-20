"""StitchHaven: first-run setup, login, logout, password and API key (ADR 0002, 0005).

Adapted from ReelHaven. Public routes: ``GET /auth/state``, ``POST /setup`` (only
while no user exists) and ``POST /auth/login``. Everything else needs a login.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit, ownership
from app.auth import passwords, sessions
from app.auth.deps import (
    API_KEY_HASH,
    API_KEY_HINT,
    CSRF_COOKIE,
    SESSION_COOKIE,
    SessionUserDep,
    client_ip,
    find_principal,
    is_https,
    setup_required,
)
from app.auth.throttle import LoginThrottle
from app.auth.tokens import hash_token, new_api_key, new_csrf_token
from app.config import get_settings
from app.db import get_session
from app.http import api_error
from app.models import AppMeta
from app.models_auth import User

logger = logging.getLogger(__name__)

router = APIRouter(tags=["auth"])

_USERNAME = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

SessionDep = Annotated[Session, Depends(get_session)]


def get_throttle(request: Request) -> LoginThrottle:
    """One throttle per app instance (in memory; a restart clears it)."""
    state = request.app.state
    if not hasattr(state, "login_throttle"):
        state.login_throttle = LoginThrottle()
    throttle: LoginThrottle = state.login_throttle
    return throttle


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(_Strict):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)
    remember: bool = True


class SetupRequest(_Strict):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=passwords.MIN_LENGTH, max_length=passwords.MAX_LENGTH)

    @field_validator("username")
    @classmethod
    def _username(cls, value: str) -> str:
        if not _USERNAME.match(value):
            raise ValueError("letters, digits, dot, dash and underscore only")
        return value


class PasswordChange(_Strict):
    current_password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)
    new_password: str = Field(min_length=passwords.MIN_LENGTH, max_length=passwords.MAX_LENGTH)


class AuthState(BaseModel):
    setup_required: bool
    authenticated: bool
    username: str | None = None
    method: str | None = None
    csrf_token: str
    is_admin: bool = False  # StitchHaven: shows the People screen (ADR 0011)


class ApiKeyInfo(BaseModel):
    exists: bool
    hint: str | None = None


class NewApiKey(BaseModel):
    api_key: str = Field(description="Shown once. Only its hash is stored.")
    hint: str


def _csrf_token(request: Request, response: Response) -> str:
    token = request.cookies.get(CSRF_COOKIE)
    if not token or len(token) > 128:
        token = new_csrf_token()
        # Readable by the page's JavaScript on purpose (double-submit pattern).
        response.set_cookie(
            CSRF_COOKIE,
            token,
            httponly=False,
            samesite="strict",
            secure=is_https(request),
            path="/",
        )
    return token


def _set_session_cookie(
    request: Request, response: Response, token: str, remember: bool = True
) -> None:
    max_age = get_settings().session_idle_days * 86400 if remember else None
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=is_https(request),
        path="/",
    )


def _state(
    request: Request, response: Response, user: User | None, method: str | None
) -> AuthState:
    return AuthState(
        setup_required=False,
        authenticated=user is not None,
        username=user.username if user else None,
        method=method,
        csrf_token=_csrf_token(request, response),
        is_admin=bool(user and user.is_admin),
    )


@router.get("/auth/state", response_model=AuthState, summary="Setup, login or app?")
def auth_state(request: Request, response: Response, session: SessionDep) -> AuthState:
    """Public: tells the app whether to show first-run setup, the login page or itself."""
    if setup_required(session):
        return AuthState(
            setup_required=True,
            authenticated=False,
            csrf_token=_csrf_token(request, response),
        )
    principal = find_principal(request, session)
    return AuthState(
        setup_required=False,
        authenticated=principal is not None,
        username=principal.username if principal else None,
        method=principal.kind if principal else None,
        csrf_token=_csrf_token(request, response),
        is_admin=bool(principal and principal.is_admin),
    )


@router.post("/setup", response_model=AuthState, status_code=201, summary="Create the admin")
def setup(
    body: SetupRequest, request: Request, response: Response, session: SessionDep
) -> AuthState:
    """Create the admin account. Works only while no user exists (ADR 0005)."""
    password_hash = passwords.hash_password(body.password)  # slow: before the write
    if not setup_required(session):
        raise api_error(409, "setup_already_done")
    # Two setups racing would both see zero users. The "setup_done" row has a primary
    # key, so only one transaction can insert it; the other fails and gets 409.
    user = User(
        id=uuid.uuid4().hex,
        username=body.username,
        password_hash=password_hash,
        is_admin=True,
    )
    try:
        session.add(AppMeta(key="setup_done", value=datetime.now(UTC).isoformat()))
        session.add(user)
        session.flush()  # the user row must exist before its login session
    except IntegrityError:
        session.rollback()
        raise api_error(409, "setup_already_done") from None
    ownership.claim_unowned(session, user.id)  # StitchHaven: ADR 0011
    ip = client_ip(request)
    token = sessions.create(
        session,
        user,
        get_settings().session_idle_days,
        ip,
        request.headers.get("user-agent"),
    )
    audit.record(session, body.username, "setup.admin_created", ip)
    session.commit()
    _set_session_cookie(request, response, token)
    return _state(request, response, user, "session")


@router.post("/auth/login", response_model=AuthState, summary="Sign in")
def login(
    body: Credentials,
    request: Request,
    response: Response,
    session: SessionDep,
    throttle: Annotated[LoginThrottle, Depends(get_throttle)],
) -> AuthState:
    if setup_required(session):
        raise api_error(409, "setup_required")
    ip = client_ip(request) or "unknown"
    keys = [f"user:{body.username.lower()}", f"ip:{ip}"]
    wait = throttle.retry_after(keys)
    if wait > 0:
        raise api_error(429, "too_many_attempts", retry_after=int(wait) + 1)

    user = session.scalars(select(User).where(User.username == body.username)).first()
    if user is None:
        passwords.burn_verify_time(body.password)
        ok = False
    else:
        ok = passwords.verify_password(user.password_hash, body.password)

    if not ok or user is None:
        locked = throttle.failure(keys)
        logger.warning("login failed for %r from %s", body.username[:64], ip)
        if locked:
            audit.record(session, ip, "login.throttled", body.username, {"keys": locked})
            session.commit()
        raise api_error(401, "invalid_credentials")

    throttle.success(keys)
    # StitchHaven: a disabled account can't sign in (ADR 0011).
    if user.disabled_at is not None:
        audit.record(session, user.username, "login.disabled", ip)
        session.commit()
        raise api_error(403, "account_disabled")
    if passwords.needs_rehash(user.password_hash):
        user.password_hash = passwords.hash_password(body.password)
    token = sessions.create(
        session,
        user,
        get_settings().session_idle_days,
        ip,
        request.headers.get("user-agent"),
        remember=body.remember,
    )
    audit.record(session, user.username, "login.success", ip)
    session.commit()
    _set_session_cookie(request, response, token, body.remember)
    return _state(request, response, user, "session")


@router.post("/auth/logout", status_code=204, summary="Sign out on this device")
def logout(request: Request, session: SessionDep) -> Response:
    token = request.cookies.get(SESSION_COOKIE)
    if token and len(token) <= 128:
        sessions.revoke(session, hash_token(token))
        session.commit()
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.post("/auth/logout-all", status_code=204, summary="Sign out everywhere")
def logout_everywhere(principal: SessionUserDep, session: SessionDep) -> Response:
    count = sessions.revoke_all(session, principal.user_id)
    audit.record(session, principal.actor, "sessions.revoked_all", None, {"count": count})
    session.commit()
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.post("/auth/password", status_code=204, summary="Change password")
def change_password(
    body: PasswordChange, principal: SessionUserDep, session: SessionDep
) -> Response:
    user = session.get(User, principal.user_id)
    if user is None or not passwords.verify_password(user.password_hash, body.current_password):
        raise api_error(400, "wrong_current_password")
    user.password_hash = passwords.hash_password(body.new_password)
    user.password_changed_at = datetime.now(UTC)
    # Other devices must sign in again with the new password.
    sessions.revoke_all(session, user.id, keep=principal.session_hash)
    audit.record(session, principal.actor, "password.changed")
    session.commit()
    return Response(status_code=204)


@router.get("/auth/api-key", response_model=ApiKeyInfo, summary="Is there an API key?")
def api_key_info(_principal: SessionUserDep, session: SessionDep) -> ApiKeyInfo:
    hint = session.get(AppMeta, API_KEY_HINT)
    return ApiKeyInfo(
        exists=session.get(AppMeta, API_KEY_HASH) is not None, hint=hint.value if hint else None
    )


@router.post("/auth/api-key", response_model=NewApiKey, summary="Create or replace the API key")
def rotate_api_key(principal: SessionUserDep, session: SessionDep) -> NewApiKey:
    key = new_api_key()
    hint = key[:8] + "…"
    for name, value in ((API_KEY_HASH, hash_token(key)), (API_KEY_HINT, hint)):
        row = session.get(AppMeta, name)
        if row is None:
            session.add(AppMeta(key=name, value=value))
        else:
            row.value = value
    audit.record(session, principal.actor, "api_key.rotated")
    session.commit()
    return NewApiKey(api_key=key, hint=hint)


@router.delete("/auth/api-key", status_code=204, summary="Remove the API key")
def delete_api_key(principal: SessionUserDep, session: SessionDep) -> Response:
    for name in (API_KEY_HASH, API_KEY_HINT):
        row = session.get(AppMeta, name)
        if row is not None:
            session.delete(row)
    audit.record(session, principal.actor, "api_key.removed")
    session.commit()
    return Response(status_code=204)
