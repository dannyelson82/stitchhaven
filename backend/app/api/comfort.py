"""StitchHaven: stitching comfort (phase 0.4).

- ``GET/PUT /api/settings``: per-person settings (day ends at, time zone, streak).
- ``/api/patterns/{id}/parking``: parked threads (colour, square, corner); the
  tracker polls this every few seconds so phone and tablet stay in step.
- ``/api/patterns/{id}/unpick``: stitches flagged "to unpick", with a note.
- ``GET /api/patterns/{id}/stats``: stats by stitching day (`app/stats.py`).
- ``/api/patterns/{id}/timer``: start/stop a stitching timer (``stitch_sessions``).
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.auth.deps import UserDep
from app.db import get_session
from app.http import api_error
from app.models import Pattern, ProgressEvent
from app.models_stitch import ParkingMark, StitchSession, UnpickFlag, UserSetting
from app.stats import Event, compute_day_stats, parse_day_ends_at, parse_time_zone

router = APIRouter(tags=["comfort"])

Corner = Literal["tl", "tr", "bl", "br"]
Layer = Literal["full", "half", "quarter", "slot", "backstitch", "knot"]


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _pattern(session: Session, pattern_id: str) -> Pattern:
    pattern = session.get(Pattern, pattern_id)
    if pattern is None:
        raise api_error(404, "pattern_not_found")
    return pattern


# --- settings ---------------------------------------------------------------


class SettingsOut(BaseModel):
    day_ends_at: str = Field("03:00", description='"HH:MM", 00:00 to 06:00.')
    time_zone: str = Field("UTC", description="IANA name, e.g. America/Chicago.")
    show_streak: bool = True
    waste_percent: int = Field(20, description="Phase 0.5: thread allowance for skein estimates.")


class SettingsIn(BaseModel):
    day_ends_at: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    time_zone: str | None = Field(None, max_length=64)
    show_streak: bool | None = None
    waste_percent: int | None = Field(None, ge=0, le=50)


def _settings(session: Session, owner_id: str) -> SettingsOut:
    rows = session.execute(select(UserSetting).where(UserSetting.owner_id == owner_id)).scalars()
    values = {row.key: row.value for row in rows}
    return SettingsOut(
        day_ends_at=parse_day_ends_at(values.get("day_ends_at")).strftime("%H:%M"),
        time_zone=str(parse_time_zone(values.get("time_zone"))),
        show_streak=bool(values.get("show_streak", True)),
        waste_percent=int(values.get("waste_percent", 20)),
    )


@router.get("/settings", response_model=SettingsOut, summary="Your settings")
def get_settings_route(
    session: Annotated[Session, Depends(get_session)], principal: UserDep
) -> SettingsOut:
    return _settings(session, principal.user_id)


@router.put("/settings", response_model=SettingsOut, summary="Change your settings")
def put_settings(
    body: SettingsIn, session: Annotated[Session, Depends(get_session)], principal: UserDep
) -> SettingsOut:
    changes = body.model_dump(exclude_none=True)
    if (
        "day_ends_at" in changes
        and parse_day_ends_at(changes["day_ends_at"]).strftime("%H:%M") != changes["day_ends_at"]
    ):
        raise api_error(400, "setting_invalid", name="day_ends_at")
    if (
        "time_zone" in changes
        and str(parse_time_zone(changes["time_zone"])) != changes["time_zone"]
    ):
        raise api_error(400, "setting_invalid", name="time_zone")
    for key, value in changes.items():
        row = session.execute(
            select(UserSetting).where(
                UserSetting.owner_id == principal.user_id, UserSetting.key == key
            )
        ).scalar_one_or_none()
        if row is None:
            session.add(UserSetting(owner_id=principal.user_id, key=key, value=value))
        else:
            row.value = value
    session.commit()
    return _settings(session, principal.user_id)


# --- parking ------------------------------------------------------------------


class ParkingIn(BaseModel):
    palette_index: int = Field(ge=1)
    row: int = Field(ge=0)
    col: int = Field(ge=0)
    corner: Corner = "tl"


class ParkingOut(ParkingIn):
    id: str
    created_at: datetime


def _parking_out(mark: ParkingMark) -> ParkingOut:
    return ParkingOut(
        id=mark.id,
        palette_index=mark.palette_index,
        row=mark.row,
        col=mark.col,
        corner=mark.corner,  # type: ignore[arg-type]
        created_at=_utc(mark.created_at),
    )


@router.get(
    "/patterns/{pattern_id}/parking", response_model=list[ParkingOut], summary="Parked threads"
)
def list_parking(
    pattern_id: str, session: Annotated[Session, Depends(get_session)]
) -> list[ParkingOut]:
    _pattern(session, pattern_id)
    marks = session.execute(
        select(ParkingMark)
        .where(ParkingMark.pattern_id == pattern_id)
        .order_by(ParkingMark.created_at.desc())
    ).scalars()
    return [_parking_out(mark) for mark in marks]


@router.post("/patterns/{pattern_id}/parking", response_model=ParkingOut, summary="Park a thread")
def add_parking(
    pattern_id: str, body: ParkingIn, session: Annotated[Session, Depends(get_session)]
) -> ParkingOut:
    pattern = _pattern(session, pattern_id)
    if body.row >= pattern.height or body.col >= pattern.width:
        raise api_error(400, "parking_outside_chart")
    if body.palette_index > len(pattern.palette_entries):
        raise api_error(400, "parking_unknown_colour")
    # One parked needle per colour: parking again moves it.
    for old in session.execute(
        select(ParkingMark).where(
            ParkingMark.pattern_id == pattern_id, ParkingMark.palette_index == body.palette_index
        )
    ).scalars():
        session.delete(old)
    mark = ParkingMark(
        id=uuid.uuid4().hex,
        pattern_id=pattern_id,
        palette_index=body.palette_index,
        row=body.row,
        col=body.col,
        corner=body.corner,
        created_at=datetime.now(UTC),
    )
    session.add(mark)
    session.commit()
    return _parking_out(mark)


@router.delete(
    "/patterns/{pattern_id}/parking/{mark_id}", status_code=204, summary="Remove a parked thread"
)
def delete_parking(
    pattern_id: str, mark_id: str, session: Annotated[Session, Depends(get_session)]
) -> None:
    _pattern(session, pattern_id)  # StitchHaven: only your own charts (ADR 0011)
    mark = session.get(ParkingMark, mark_id)
    if mark is None or mark.pattern_id != pattern_id:
        raise api_error(404, "parking_not_found")
    session.delete(mark)
    session.commit()


# --- unpick -------------------------------------------------------------------


class UnpickIn(BaseModel):
    layer: Layer = "full"
    index: int = Field(ge=0)
    note: str | None = Field(None, max_length=500)


class UnpickOut(UnpickIn):
    id: str
    created_at: datetime


@router.get(
    "/patterns/{pattern_id}/unpick", response_model=list[UnpickOut], summary="Flags to unpick"
)
def list_unpick(
    pattern_id: str, session: Annotated[Session, Depends(get_session)]
) -> list[UnpickOut]:
    _pattern(session, pattern_id)
    flags = session.execute(
        select(UnpickFlag)
        .where(UnpickFlag.pattern_id == pattern_id)
        .order_by(UnpickFlag.created_at)
    ).scalars()
    return [
        UnpickOut(
            id=f.id,
            layer=f.layer,  # type: ignore[arg-type]
            index=f.index,
            note=f.note,
            created_at=_utc(f.created_at),
        )
        for f in flags
    ]


@router.post(
    "/patterns/{pattern_id}/unpick", response_model=UnpickOut, summary="Flag a stitch to unpick"
)
def add_unpick(
    pattern_id: str, body: UnpickIn, session: Annotated[Session, Depends(get_session)]
) -> UnpickOut:
    pattern = _pattern(session, pattern_id)
    cells = pattern.width * pattern.height
    grid = pattern.grid
    bounds = {
        "full": cells,
        "half": cells,
        "quarter": cells,
        "slot": cells * 4,
        "backstitch": len(json.loads(grid.backstitch_json or "[]")) if grid else 0,
        "knot": len(json.loads(grid.french_knots_json or "[]")) if grid else 0,
    }
    if body.index >= bounds[body.layer]:
        raise api_error(400, "unpick_outside_chart")
    flag = UnpickFlag(
        id=uuid.uuid4().hex,
        pattern_id=pattern_id,
        layer=body.layer,
        index=body.index,
        note=body.note,
        created_at=datetime.now(UTC),
    )
    session.add(flag)
    session.commit()
    return UnpickOut(
        id=flag.id, layer=body.layer, index=body.index, note=body.note, created_at=flag.created_at
    )


@router.delete(
    "/patterns/{pattern_id}/unpick/{flag_id}", status_code=204, summary="Clear an unpick flag"
)
def delete_unpick(
    pattern_id: str,
    flag_id: str,
    session: Annotated[Session, Depends(get_session)],
    principal: UserDep,
) -> None:
    _pattern(session, pattern_id)  # StitchHaven: only your own charts (ADR 0011)
    flag = session.get(UnpickFlag, flag_id)
    if flag is None or flag.pattern_id != pattern_id:
        raise api_error(404, "unpick_not_found")
    audit.record(session, principal.actor, "unpick.cleared", pattern_id, {"flag": flag_id})
    session.delete(flag)
    session.commit()


# --- stats --------------------------------------------------------------------


class StatsDayOut(BaseModel):
    date: date
    stitches: int


class PatternStatsOut(BaseModel):
    today: date
    today_stitches: int
    total_stitches: int
    done_stitches: int
    remaining: int
    days: list[StatsDayOut] = Field(description="Every stitching day, oldest first, kept forever.")
    streak: int
    show_streak: bool
    average_per_day: float
    finish_estimate: date | None
    target_date: date | None
    per_day_for_target: int | None
    day_ends_at: str
    time_zone: str


@router.get(
    "/patterns/{pattern_id}/stats",
    response_model=PatternStatsOut,
    summary="Stats by stitching day (uses your day-ends-at and time zone)",
)
def pattern_stats(
    pattern_id: str,
    session: Annotated[Session, Depends(get_session)],
    principal: UserDep,
    target: Annotated[date | None, Query(description="Finish-by date for a daily target.")] = None,
) -> PatternStatsOut:
    pattern = _pattern(session, pattern_id)
    settings = _settings(session, principal.user_id)
    total = sum(entry.count_full for entry in pattern.palette_entries)
    done = pattern.progress.stitched_count if pattern.progress else 0
    events = [
        Event(_utc(e.ts), json.loads(e.ops_json or "[]"), e.counts_for_today)
        for e in session.execute(
            select(ProgressEvent)
            .where(ProgressEvent.pattern_id == pattern_id)
            .order_by(ProgressEvent.id)
        ).scalars()
    ]
    stats = compute_day_stats(
        events,
        zone=parse_time_zone(settings.time_zone),
        day_ends_at=parse_day_ends_at(settings.day_ends_at),
        remaining=max(0, total - done),
        target=target,
    )
    return PatternStatsOut(
        today=stats.today,
        today_stitches=stats.today_stitches,
        total_stitches=total,
        done_stitches=done,
        remaining=max(0, total - done),
        days=[StatsDayOut(date=d, stitches=n) for d, n in stats.days.items()],
        streak=stats.streak,
        show_streak=settings.show_streak,
        average_per_day=stats.average_per_day,
        finish_estimate=stats.finish_estimate,
        target_date=target,
        per_day_for_target=stats.per_day_for_target,
        day_ends_at=settings.day_ends_at,
        time_zone=settings.time_zone,
    )


# --- stitching timer (sessions) -----------------------------------------------


class TimerSessionOut(BaseModel):
    id: str
    started_at: datetime
    ended_at: datetime | None
    stitch_count: int
    minutes: int


def _session_out(row: StitchSession) -> TimerSessionOut:
    end = _utc(row.ended_at) if row.ended_at is not None else None
    start = _utc(row.started_at)
    minutes = round(((end or datetime.now(UTC)) - start).total_seconds() / 60)
    return TimerSessionOut(
        id=row.id, started_at=start, ended_at=end, stitch_count=row.stitch_count, minutes=minutes
    )


def _done(pattern: Pattern) -> int:
    return pattern.progress.stitched_count if pattern.progress else 0


@router.get(
    "/patterns/{pattern_id}/timer",
    response_model=list[TimerSessionOut],
    summary="Timed stitching sessions, newest first (the running one, if any, first)",
)
def list_timer(
    pattern_id: str, session: Annotated[Session, Depends(get_session)]
) -> list[TimerSessionOut]:
    _pattern(session, pattern_id)
    rows = session.execute(
        select(StitchSession)
        .where(StitchSession.pattern_id == pattern_id)
        .order_by(StitchSession.started_at.desc())
        .limit(50)
    ).scalars()
    return [_session_out(row) for row in rows]


@router.post(
    "/patterns/{pattern_id}/timer/start",
    response_model=TimerSessionOut,
    summary="Start the stitching timer (does nothing if it's already running)",
)
def start_timer(
    pattern_id: str, session: Annotated[Session, Depends(get_session)]
) -> TimerSessionOut:
    pattern = _pattern(session, pattern_id)
    running = session.execute(
        select(StitchSession).where(
            StitchSession.pattern_id == pattern_id, StitchSession.ended_at.is_(None)
        )
    ).scalar_one_or_none()
    if running is not None:
        return _session_out(running)
    row = StitchSession(
        id=uuid.uuid4().hex,
        pattern_id=pattern_id,
        started_at=datetime.now(UTC),
        ended_at=None,
        # While running, stitch_count holds the done count at the start.
        stitch_count=_done(pattern),
    )
    session.add(row)
    session.commit()
    out = _session_out(row)
    out.stitch_count = 0
    return out


@router.post(
    "/patterns/{pattern_id}/timer/stop",
    response_model=TimerSessionOut,
    summary="Stop the stitching timer and save the session",
)
def stop_timer(
    pattern_id: str, session: Annotated[Session, Depends(get_session)]
) -> TimerSessionOut:
    pattern = _pattern(session, pattern_id)
    running = session.execute(
        select(StitchSession).where(
            StitchSession.pattern_id == pattern_id, StitchSession.ended_at.is_(None)
        )
    ).scalar_one_or_none()
    if running is None:
        raise api_error(404, "timer_not_running")
    running.ended_at = datetime.now(UTC)
    running.stitch_count = max(0, _done(pattern) - running.stitch_count)
    session.commit()
    return _session_out(running)
