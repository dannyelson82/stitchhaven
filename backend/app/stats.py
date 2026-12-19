"""StitchHaven: stitching statistics by day (phase 0.4).

Pure functions, worked out from `progress_events` every time (Addendum §2.6:
never stored as daily totals that could get lost). A "stitching day" runs
from the person's "day ends at" time to the next one, in their time zone:
with "day ends at 3:00", stitches made at 1:30 on Tuesday night count for
Monday.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_DAY_ENDS_AT = time(3, 0)
_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
AVERAGE_WINDOW_DAYS = 30


def parse_day_ends_at(value: object) -> time:
    """ "HH:MM" from midnight to 06:00; anything else gives the default."""
    if isinstance(value, str) and (match := _HHMM.match(value)):
        parsed = time(int(match.group(1)), int(match.group(2)))
        if parsed <= time(6, 0):
            return parsed
    return DEFAULT_DAY_ENDS_AT


def parse_time_zone(value: object) -> ZoneInfo:
    if isinstance(value, str) and value:
        try:
            return ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return ZoneInfo("UTC")


def stitching_day(ts: datetime, zone: ZoneInfo, day_ends_at: time) -> date:
    moment = ts if ts.tzinfo is not None else ts.replace(tzinfo=UTC)
    local = moment.astimezone(zone)
    shift = timedelta(hours=day_ends_at.hour, minutes=day_ends_at.minute)
    return (local - shift).date()


def net_stitches(ops: Iterable[dict[str, Any]]) -> int:
    """Marks minus unmarks in one event (undo doesn't count as stitching)."""
    return sum(1 if op.get("stitched") else -1 for op in ops)


@dataclass
class Event:
    ts: datetime
    ops: list[dict[str, Any]]
    counts_for_today: bool = True


@dataclass
class DayStats:
    today: date
    today_stitches: int
    days: dict[date, int] = field(default_factory=dict)
    streak: int = 0
    average_per_day: float = 0.0
    finish_estimate: date | None = None
    per_day_for_target: int | None = None


def compute_day_stats(
    events: Iterable[Event],
    *,
    zone: ZoneInfo,
    day_ends_at: time,
    remaining: int,
    now: datetime | None = None,
    target: date | None = None,
) -> DayStats:
    now = now or datetime.now(UTC)
    today = stitching_day(now, zone, day_ends_at)
    days: dict[date, int] = {}
    for event in events:
        if not event.counts_for_today:
            continue
        day = stitching_day(event.ts, zone, day_ends_at)
        days[day] = days.get(day, 0) + net_stitches(event.ops)
    days = {day: count for day, count in sorted(days.items()) if count != 0}

    # Streak: days in a row with stitching, ending today (or yesterday, so a
    # streak isn't "lost" before today's stitching has started).
    streak = 0
    day = today if days.get(today, 0) > 0 else today - timedelta(days=1)
    while days.get(day, 0) > 0:
        streak += 1
        day -= timedelta(days=1)

    window_start = today - timedelta(days=AVERAGE_WINDOW_DAYS - 1)
    recent = [count for day, count in days.items() if day >= window_start and count > 0]
    average = sum(recent) / len(recent) if recent else 0.0
    # Average per stitching day, spread over the share of days actually stitched.
    active_share = len(recent) / AVERAGE_WINDOW_DAYS
    per_calendar_day = average * active_share
    finish = None
    if remaining <= 0:
        finish = today
    elif per_calendar_day > 0:
        finish = today + timedelta(days=-(-remaining // max(1, round(per_calendar_day))))

    per_day_for_target = None
    if target is not None and target >= today:
        days_left = (target - today).days + 1
        per_day_for_target = max(0, -(-remaining // days_left))

    return DayStats(
        today=today,
        today_stitches=max(0, days.get(today, 0)),
        days=days,
        streak=streak,
        average_per_day=round(average, 1),
        finish_estimate=finish,
        per_day_for_target=per_day_for_target,
    )
