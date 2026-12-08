"""NSE session arithmetic for signals and execution (D24: signal at the close, execute at the next open).

Holidays come only from engine/config/nse_holidays.json (status VERIFIED, NSE circulars), loaded by
build_latest.load_holidays. A year missing from that file is treated as weekdays-only and the caller
reports it (pipeline_status nse_holiday_calendar = stale), never silently.
"""
from __future__ import annotations

import datetime as dt


def _d(x) -> dt.date:
    return x if isinstance(x, dt.date) else dt.date.fromisoformat(str(x)[:10])


def is_session(day, holidays: dict | None) -> bool:
    d = _d(day)
    return d.weekday() < 5 and d not in ((holidays or {}).get("dates") or {})


def next_session(day, holidays: dict | None) -> dt.date:
    """First NSE trading day strictly after `day`."""
    d = _d(day) + dt.timedelta(days=1)
    while not is_session(d, holidays):
        d += dt.timedelta(days=1)
    return d


def is_week_end_session(day, holidays: dict | None) -> bool:
    """True when `day` is the last NSE session of its ISO week (normally Friday; Thursday when Friday is a
    holiday). The weekly rank check (D22a, D21 buys) uses this close: Saturday list, Monday open."""
    d = _d(day)
    return next_session(d, holidays).isocalendar()[:2] != d.isocalendar()[:2]


def week_end_on_or_before(day, holidays: dict | None) -> dt.date:
    """Latest week-end session on or before `day` (the Saturday job's signal session)."""
    d = _d(day)
    while not (is_session(d, holidays) and is_week_end_session(d, holidays)):
        d -= dt.timedelta(days=1)
    return d


def edition_date(today) -> dt.date:
    """Newspaper edition expected for a run on `today`: today on a weekday, else the previous Friday
    (Sir uploads on weekdays, D8)."""
    d = _d(today)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d
