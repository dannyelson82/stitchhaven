"""StitchHaven phase 0.4: stats by stitching day ("day ends at")."""

from __future__ import annotations

from datetime import UTC, date, datetime, time

from app.stats import (
    DEFAULT_DAY_ENDS_AT,
    Event,
    compute_day_stats,
    parse_day_ends_at,
    parse_time_zone,
    stitching_day,
)

CHICAGO = parse_time_zone("America/Chicago")


def _marks(n: int) -> list[dict[str, object]]:
    return [{"layer": "full", "index": i, "stitched": True} for i in range(n)]


def _local(y: int, m: int, d: int, hh: int, mm: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=CHICAGO).astimezone(UTC)


def test_stitching_past_midnight_counts_for_the_evening_before() -> None:
    # Monday 15 June 2026, 22:00 → Tuesday 01:30, day ends at 3:00 am.
    events = [
        Event(_local(2026, 6, 15, 22), _marks(40)),
        Event(_local(2026, 6, 16, 1, 30), _marks(25)),
    ]
    stats = compute_day_stats(
        events,
        zone=CHICAGO,
        day_ends_at=time(3, 0),
        remaining=1000,
        now=_local(2026, 6, 16, 2, 45),
    )
    assert stats.days == {date(2026, 6, 15): 65}
    assert stats.today == date(2026, 6, 15)
    assert stats.today_stitches == 65


def test_after_day_end_it_is_a_new_day() -> None:
    assert stitching_day(_local(2026, 6, 16, 3, 1), CHICAGO, time(3, 0)) == date(2026, 6, 16)
    assert stitching_day(_local(2026, 6, 16, 2, 59), CHICAGO, time(3, 0)) == date(2026, 6, 15)


def test_with_midnight_day_end_the_calendar_day_is_used() -> None:
    assert stitching_day(_local(2026, 6, 16, 0, 30), CHICAGO, time(0, 0)) == date(2026, 6, 16)


def test_daylight_saving_change() -> None:
    # US clocks go back on 1 November 2026 at 2:00, so 1:30 happens twice; both are before 3:00.
    first = datetime(2026, 11, 1, 6, 30, tzinfo=UTC)  # 1:30 CDT (summer time)
    second = datetime(2026, 11, 1, 7, 30, tzinfo=UTC)  # 1:30 CST (winter time)
    assert stitching_day(first, CHICAGO, time(3, 0)) == date(2026, 10, 31)
    assert stitching_day(second, CHICAGO, time(3, 0)) == date(2026, 10, 31)


def test_undo_and_imports_dont_count() -> None:
    unmark = [{"layer": "full", "index": 0, "stitched": False}]
    events = [
        Event(_local(2026, 6, 15, 20), _marks(10)),
        Event(_local(2026, 6, 15, 20, 5), unmark),
        Event(_local(2026, 6, 15, 20, 6), _marks(500), counts_for_today=False),
    ]
    stats = compute_day_stats(
        events, zone=CHICAGO, day_ends_at=time(3, 0), remaining=10, now=_local(2026, 6, 15, 21)
    )
    assert stats.today_stitches == 9


def test_streak_average_finish_and_target() -> None:
    events = [Event(_local(2026, 6, d, 20), _marks(100)) for d in (10, 11, 12, 13, 14)]
    stats = compute_day_stats(
        events,
        zone=CHICAGO,
        day_ends_at=time(3, 0),
        remaining=1000,
        now=_local(2026, 6, 15, 12),
        target=date(2026, 6, 24),
    )
    assert stats.streak == 5  # today not stitched yet: counts up to yesterday
    assert stats.average_per_day == 100.0
    # 100 a stitching day on 5 of the last 30 days ≈ 17 a day → 59 days.
    assert stats.finish_estimate == date(2026, 8, 13)
    assert stats.per_day_for_target == 100  # 1000 over 10 days


def test_nothing_stitched_has_no_estimate() -> None:
    stats = compute_day_stats([], zone=CHICAGO, day_ends_at=time(3, 0), remaining=5)
    assert stats.finish_estimate is None and stats.streak == 0


def test_setting_parsers_fall_back_safely() -> None:
    assert parse_day_ends_at("02:30") == time(2, 30)
    assert parse_day_ends_at("07:00") == DEFAULT_DAY_ENDS_AT
    assert parse_day_ends_at("nonsense") == DEFAULT_DAY_ENDS_AT
    assert str(parse_time_zone("Not/AZone")) == "UTC"
