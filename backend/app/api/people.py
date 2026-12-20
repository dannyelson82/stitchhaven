"""StitchHaven: accounts, invite links and sharing charts (ADR 0011).

- Admins add, disable, reset and remove accounts, and make one-time invite links.
- Anyone with a valid invite link creates their own (non-admin) account.
- Anyone can share one of their charts with another person. The other person gets
  their own copy, with their own progress; nothing they do changes yours.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit, ownership
from app.api.auth import (
    _USERNAME,
    AuthState,
    _set_session_cookie,
    _state,
    get_throttle,
)
from app.api.patterns import _copy_columns, _get_pattern
from app.auth import passwords, sessions
from app.auth.deps import Principal, client_ip, require_admin, require_user, setup_required
from app.auth.throttle import LoginThrottle
from app.auth.tokens import hash_token
from app.codec import empty_bitmap
from app.config import get_settings
from app.db import get_session
from app.http import api_error
from app.models import Grid, ImportJob, PaletteEntry, Pattern, Progress
from app.models_auth import AuthSession, Invite, User
from app.models_stitch import Design, StashItem, SymbolMemory, UserSetting

SessionDep = Annotated[Session, Depends(get_session)]
AdminDep = Annotated[Principal, Depends(require_admin)]
UserDep = Annotated[Principal, Depends(require_user)]

INVITE_DAYS_DEFAULT = 7
INVITE_DAYS_MAX = 30

admin_router = APIRouter(prefix="/admin", tags=["people"])
invite_router = APIRouter(prefix="/invites", tags=["people"])
share_router = APIRouter(tags=["people"])


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


class _Strict(BaseModel):
    model_config = {"extra": "forbid"}


class NewAccount(_Strict):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=passwords.MIN_LENGTH, max_length=passwords.MAX_LENGTH)

    @field_validator("username")
    @classmethod
    def _username(cls, value: str) -> str:
        if not _USERNAME.match(value):
            raise ValueError("letters, digits, dot, dash and underscore only")
        return value


class NewUser(NewAccount):
    is_admin: bool = False


class UserChange(_Strict):
    is_admin: bool | None = None
    disabled: bool | None = None


class PasswordReset(_Strict):
    password: str = Field(min_length=passwords.MIN_LENGTH, max_length=passwords.MAX_LENGTH)


class UserOut(BaseModel):
    id: str
    username: str
    is_admin: bool
    disabled: bool
    created_at: datetime
    last_seen_at: datetime | None
    charts: int


class NewInvite(_Strict):
    note: str | None = Field(default=None, max_length=100)
    days: int = Field(default=INVITE_DAYS_DEFAULT, ge=1, le=INVITE_DAYS_MAX)


class InviteOut(BaseModel):
    id: str
    note: str | None
    created_at: datetime
    expires_at: datetime


class InviteCreated(InviteOut):
    token: str = Field(description="Shown once. Only its hash is stored.")
    path: str


class InviteCheck(BaseModel):
    valid: bool
    expires_at: datetime | None = None


class ShareIn(_Strict):
    username: str = Field(min_length=1, max_length=64)


class ShareOut(BaseModel):
    username: str
    pattern_id: str


class PersonOut(BaseModel):
    username: str


# --- admin: accounts ------------------------------------------------------------


def _user(session: Session, user_id: str) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise api_error(404, "user_not_found")
    return user


def _active_admins(session: Session) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(User)
            .where(User.is_admin.is_(True), User.disabled_at.is_(None))
        )
        or 0
    )


def _username_free(session: Session, username: str) -> None:
    taken = session.scalar(
        select(func.count()).select_from(User).where(func.lower(User.username) == username.lower())
    )
    if taken:
        raise api_error(409, "username_taken")


def _user_out(session: Session, user: User) -> UserOut:
    mine = Pattern.owner_id == user.id
    if user.is_admin:  # charts with no owner belong to admins (see app.ownership)
        mine = or_(mine, Pattern.owner_id.is_(None))
    charts = session.scalar(
        select(func.count()).select_from(Pattern).where(mine).execution_options(all_owners=True)
    )
    last_seen = session.scalar(
        select(func.max(AuthSession.last_seen_at)).where(AuthSession.user_id == user.id)
    )
    return UserOut(
        id=user.id,
        username=user.username,
        is_admin=user.is_admin,
        disabled=user.disabled_at is not None,
        created_at=user.created_at,
        last_seen_at=last_seen,
        charts=charts or 0,
    )


@admin_router.get("/users", response_model=list[UserOut], summary="Everyone with an account")
def list_users(session: SessionDep, _admin: AdminDep) -> list[UserOut]:
    users = session.scalars(select(User).order_by(func.lower(User.username))).all()
    return [_user_out(session, user) for user in users]


@admin_router.post("/users", response_model=UserOut, status_code=201, summary="Add a person")
def add_user(body: NewUser, session: SessionDep, admin: AdminDep) -> UserOut:
    password_hash = passwords.hash_password(body.password)  # slow: before the write
    _username_free(session, body.username)
    user = User(
        id=uuid.uuid4().hex,
        username=body.username,
        password_hash=password_hash,
        is_admin=body.is_admin,
        password_changed_at=_now(),
    )
    session.add(user)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise api_error(409, "username_taken") from None
    audit.record(session, admin.actor, "user.created", user.username, {"is_admin": body.is_admin})
    session.commit()
    return _user_out(session, user)


@admin_router.patch("/users/{user_id}", response_model=UserOut, summary="Change an account")
def change_user(user_id: str, body: UserChange, session: SessionDep, admin: AdminDep) -> UserOut:
    user = _user(session, user_id)
    if user.id == admin.user_id and (body.is_admin is False or body.disabled):
        raise api_error(409, "cannot_change_self")
    losing_admin = (
        user.is_admin and user.disabled_at is None and (body.is_admin is False or body.disabled)
    )
    if losing_admin and _active_admins(session) <= 1:
        raise api_error(409, "last_admin")
    if body.is_admin is not None and body.is_admin != user.is_admin:
        user.is_admin = body.is_admin
        audit.record(
            session, admin.actor, "user.admin_changed", user.username, {"is_admin": body.is_admin}
        )
    if body.disabled is not None and body.disabled != (user.disabled_at is not None):
        user.disabled_at = _now() if body.disabled else None
        if body.disabled:
            sessions.revoke_all(session, user.id)
        audit.record(
            session,
            admin.actor,
            "user.disabled" if body.disabled else "user.enabled",
            user.username,
        )
    session.commit()
    return _user_out(session, user)


@admin_router.post(
    "/users/{user_id}/password", status_code=204, summary="Set a new password for someone"
)
def reset_password(
    user_id: str, body: PasswordReset, session: SessionDep, admin: AdminDep
) -> Response:
    password_hash = passwords.hash_password(body.password)
    user = _user(session, user_id)
    user.password_hash = password_hash
    user.password_changed_at = _now()
    keep = admin.session_hash if user.id == admin.user_id else None
    sessions.revoke_all(session, user.id, keep=keep)
    audit.record(session, admin.actor, "user.password_reset", user.username)
    session.commit()
    return Response(status_code=204)


@admin_router.delete("/users/{user_id}", status_code=204, summary="Remove a person")
def remove_user(
    user_id: str,
    session: SessionDep,
    admin: AdminDep,
    charts: Literal["delete", "keep"] = "delete",
) -> Response:
    """Removes the account. ``charts=keep`` moves their charts and designs to you;
    ``charts=delete`` deletes them with their progress."""
    user = _user(session, user_id)
    if user.id == admin.user_id:
        raise api_error(409, "cannot_change_self")
    if user.is_admin and user.disabled_at is None and _active_admins(session) <= 1:
        raise api_error(409, "last_admin")
    with ownership.unscoped(session):
        owned = session.scalars(select(Pattern).where(Pattern.owner_id == user.id)).all()
        designs = session.scalars(select(Design).where(Design.owner_id == user.id)).all()
        if charts == "keep":
            for pattern in owned:
                pattern.owner_id = admin.user_id
            for design in designs:
                design.owner_id = admin.user_id
        else:
            for row in [*owned, *designs]:
                session.delete(row)
        session.execute(delete(ImportJob).where(ImportJob.owner_id == user.id))
        for model in (StashItem, SymbolMemory, UserSetting):
            session.execute(delete(model).where(model.owner_id == user.id))
        session.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
        session.execute(
            delete(Invite).where(Invite.created_by == user.id, Invite.used_at.is_(None))
        )
        audit.record(
            session,
            admin.actor,
            "user.removed",
            user.username,
            {"charts": charts, "count": len(owned)},
        )
        session.delete(user)
        session.commit()
    return Response(status_code=204)


# --- admin: invite links --------------------------------------------------------


def _invite_out(invite: Invite) -> InviteOut:
    return InviteOut(
        id=invite.id, note=invite.note, created_at=invite.created_at, expires_at=invite.expires_at
    )


@admin_router.get("/invites", response_model=list[InviteOut], summary="Unused invite links")
def list_invites(session: SessionDep, _admin: AdminDep) -> list[InviteOut]:
    rows = session.scalars(
        select(Invite).where(Invite.used_at.is_(None)).order_by(Invite.created_at.desc())
    ).all()
    now = _now()
    return [_invite_out(row) for row in rows if _aware(row.expires_at) > now]


@admin_router.post(
    "/invites", response_model=InviteCreated, status_code=201, summary="Make an invite link"
)
def create_invite(body: NewInvite, session: SessionDep, admin: AdminDep) -> InviteCreated:
    token = secrets.token_urlsafe(32)
    now = _now()
    invite = Invite(
        id=uuid.uuid4().hex,
        token_hash=hash_token(token),
        note=body.note or None,
        created_by=admin.user_id,
        created_at=now,
        expires_at=now + timedelta(days=body.days),
    )
    session.add(invite)
    audit.record(session, admin.actor, "invite.created", invite.id, {"note": invite.note})
    session.commit()
    return InviteCreated(**_invite_out(invite).model_dump(), token=token, path=f"/invite/{token}")


@admin_router.delete("/invites/{invite_id}", status_code=204, summary="Cancel an invite link")
def cancel_invite(invite_id: str, session: SessionDep, admin: AdminDep) -> Response:
    invite = session.get(Invite, invite_id)
    if invite is None or invite.used_at is not None:
        raise api_error(404, "invite_not_found")
    audit.record(session, admin.actor, "invite.cancelled", invite.id, {"note": invite.note})
    session.delete(invite)
    session.commit()
    return Response(status_code=204)


# --- public: using an invite link -----------------------------------------------


def _valid_invite(session: Session, token: str) -> Invite | None:
    if not token or len(token) > 128:
        return None
    invite = session.scalars(select(Invite).where(Invite.token_hash == hash_token(token))).first()
    if invite is None or invite.used_at is not None or _aware(invite.expires_at) <= _now():
        return None
    return invite


def _throttled(request: Request, throttle: LoginThrottle) -> list[str]:
    keys = [f"invite:{client_ip(request) or 'unknown'}"]
    wait = throttle.retry_after(keys)
    if wait > 0:
        raise api_error(429, "too_many_attempts", retry_after=int(wait) + 1)
    return keys


@invite_router.get("/{token}", response_model=InviteCheck, summary="Is this invite link valid?")
def check_invite(
    token: str,
    request: Request,
    session: SessionDep,
    throttle: Annotated[LoginThrottle, Depends(get_throttle)],
) -> InviteCheck:
    keys = _throttled(request, throttle)
    invite = _valid_invite(session, token)
    if invite is None:
        throttle.failure(keys)
        return InviteCheck(valid=False)
    return InviteCheck(valid=True, expires_at=invite.expires_at)


@invite_router.post(
    "/{token}/accept", response_model=AuthState, status_code=201, summary="Create my account"
)
def accept_invite(
    token: str,
    body: NewAccount,
    request: Request,
    response: Response,
    session: SessionDep,
    throttle: Annotated[LoginThrottle, Depends(get_throttle)],
) -> AuthState:
    keys = _throttled(request, throttle)
    if setup_required(session):
        raise api_error(409, "setup_required")
    password_hash = passwords.hash_password(body.password)
    invite = _valid_invite(session, token)
    if invite is None:
        throttle.failure(keys)
        raise api_error(404, "invite_not_found")
    _username_free(session, body.username)
    user = User(
        id=uuid.uuid4().hex,
        username=body.username,
        password_hash=password_hash,
        is_admin=False,
        password_changed_at=_now(),
    )
    session.add(user)
    invite.used_at = _now()
    invite.used_by = user.id
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise api_error(409, "username_taken") from None
    ip = client_ip(request)
    login_token = sessions.create(
        session, user, get_settings().session_idle_days, ip, request.headers.get("user-agent")
    )
    audit.record(session, user.username, "invite.accepted", invite.id, {"ip": ip})
    session.commit()
    _set_session_cookie(request, response, login_token)
    return _state(request, response, user, "session")


# --- sharing ----------------------------------------------------------------------


@share_router.get("/people", response_model=list[PersonOut], summary="People you can share with")
def list_people(session: SessionDep, principal: UserDep) -> list[PersonOut]:
    rows = session.scalars(
        select(User.username)
        .where(User.id != principal.user_id, User.disabled_at.is_(None))
        .order_by(func.lower(User.username))
    ).all()
    return [PersonOut(username=name) for name in rows]


@share_router.post(
    "/patterns/{pattern_id}/share",
    response_model=ShareOut,
    status_code=201,
    summary="Give someone their own copy of a chart",
)
def share_pattern(
    pattern_id: str, body: ShareIn, session: SessionDep, principal: UserDep
) -> ShareOut:
    source = _get_pattern(session, pattern_id)  # only your own charts
    recipient = session.scalars(
        select(User).where(User.username == body.username, User.disabled_at.is_(None))
    ).first()
    if recipient is None or recipient.id == principal.user_id:
        raise api_error(404, "user_not_found")
    now = _now()
    new_id = uuid.uuid4().hex
    session.add(
        Pattern(
            **_copy_columns(
                source,
                Pattern,
                {"id", "owner_id", "shared_by", "shared_from", "created_at", "updated_at"},
            ),
            id=new_id,
            owner_id=recipient.id,
            shared_by=principal.username,
            shared_from=source.id,
            created_at=now,
            updated_at=now,
        )
    )
    session.flush()
    for entry in source.palette_entries:
        session.add(
            PaletteEntry(
                **_copy_columns(entry, PaletteEntry, {"id", "pattern_id"}),
                id=uuid.uuid4().hex,
                pattern_id=new_id,
            )
        )
    if source.grid is not None:
        session.add(Grid(**_copy_columns(source.grid, Grid, {"pattern_id"}), pattern_id=new_id))
    session.add(
        Progress(
            pattern_id=new_id,
            bitmap=empty_bitmap(source.width * source.height),
            version=1,
            stitched_count=0,
            updated_at=now,
        )
    )
    audit.record(
        session,
        principal.actor,
        "pattern.shared",
        source.id,
        {"to": recipient.username, "copy": new_id, "name": source.name},
    )
    session.commit()
    return ShareOut(username=recipient.username, pattern_id=new_id)
