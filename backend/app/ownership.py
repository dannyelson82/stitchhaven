"""StitchHaven: each person sees only their own charts (ADR 0011).

``require_user`` puts the signed-in person in ``session.info``. While it's there,
every ORM query for charts, designs and import jobs is limited to theirs, through
``with_loader_criteria``. That includes ``session.get`` and relationship loads, so
inherited routes stay private without changes.

Things without an owner (from before accounts existed, or the demo chart) belong to
admins. Code that really needs everyone's rows (full backup, account admin) runs the
query with ``execution_options(all_owners=True)`` or calls :func:`unscoped`.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import event, or_, update
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria

from app.models import ImportJob, Pattern
from app.models_stitch import Design, StashItem, SymbolMemory, UserSetting

OWNER_KEY = "stitchhaven_owner"
ADMIN_KEY = "stitchhaven_admin"
_OWNED = (Pattern, Design, ImportJob)


def scope(session: Session, user_id: str, is_admin: bool) -> None:
    """Limit this session's chart queries to ``user_id``."""
    session.info[OWNER_KEY] = user_id
    session.info[ADMIN_KEY] = is_admin


def owner_of(session: Session) -> str | None:
    value = session.info.get(OWNER_KEY)
    return value if isinstance(value, str) else None


@contextmanager
def unscoped(session: Session) -> Iterator[None]:
    """See everyone's rows for the duration of the block."""
    saved = session.info.pop(OWNER_KEY, None), session.info.pop(ADMIN_KEY, None)
    try:
        yield
    finally:
        if saved[0] is not None:
            session.info[OWNER_KEY] = saved[0]
            session.info[ADMIN_KEY] = saved[1]


@event.listens_for(Session, "do_orm_execute")
def _limit_to_owner(state: ORMExecuteState) -> None:
    owner = state.session.info.get(OWNER_KEY)
    if owner is None or not state.is_select or state.execution_options.get("all_owners"):
        return
    admin = bool(state.session.info.get(ADMIN_KEY))
    for model in _OWNED:
        column = model.owner_id
        rule = or_(column == owner, column.is_(None)) if admin else column == owner
        state.statement = state.statement.options(
            with_loader_criteria(model, rule, include_aliases=True)
        )


def claim_unowned(session: Session, user_id: str) -> None:
    """Give rows from before accounts existed (and the demo chart) to ``user_id``."""
    for model in (Pattern, Design, ImportJob, StashItem, SymbolMemory, UserSetting):
        session.execute(
            update(model)
            .where(model.owner_id.is_(None))
            .values(owner_id=user_id)
            .execution_options(synchronize_session=False)
        )


@event.listens_for(Session, "before_flush")
def _stamp_owner(session: Session, _context: object, _instances: object) -> None:
    """New charts, designs and import jobs belong to whoever is signed in."""
    owner = session.info.get(OWNER_KEY)
    if owner is None:
        return
    for obj in session.new:
        if isinstance(obj, _OWNED) and obj.owner_id is None:
            obj.owner_id = owner
