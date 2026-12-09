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


HOLIDAY_WARN_DAYS = 45


def holiday_list_note(today, holidays: dict | None, warn_days: int = HOLIDAY_WARN_DAYS) -> dict | None:
    """The loud reminder that next year's NSE holiday list is missing (audit 9 Dec 2026, CODE-11 / DATA-15).

    engine/config/nse_holidays.json holds only the years copied from NSE's circulars. A year that is not there
    is treated as weekdays-only: 26 Jan 2027 would count as a session (the file published that day says
    MARKET_HOURS) and 27 Jan would show STALE_DATA. The dates are NEVER guessed here - the fix is the reminder:
      * today is in a year that has no list                        -> HOLIDAY_LIST_MISSING_<that year>
      * today is within warn_days of the last listed year's end
        and the next year has no list                              -> HOLIDAY_LIST_MISSING_<next year>
    -> {"code", "year", "text"} or None. Only for a usable (VERIFIED) file: a missing or unverified file already
    has its own status (pipeline_status nse_holiday_calendar disabled / failed)."""
    h = holidays or {}
    years = sorted(int(y) for y in (h.get("years") or []))
    if h.get("status") != "ok" or not years:
        return None
    d = _d(today)
    last = years[-1]
    where = "engine/config/nse_holidays.json"
    if d.year not in years and d.year > last:
        y = d.year
        text = (f"No NSE holiday list for {y} in {where}: every weekday of {y} is treated as a trading day, so a "
                f"market holiday shows as stale data the next day. Add the {y} list from NSE's own circular.")
    elif d.year == last and (last + 1) not in years and (dt.date(last, 12, 31) - d).days <= warn_days:
        y = last + 1
        left = (dt.date(y, 1, 1) - d).days
        text = (f"The NSE holiday list for {y} is not in {where} yet ({left} day(s) to 1 Jan {y}). Without it every "
                f"weekday of {y} is treated as a trading day and a holiday shows as stale data. Add it from NSE's "
                "own circular when NSE publishes it.")
    else:
        return None
    return {"code": f"HOLIDAY_LIST_MISSING_{y}", "year": y, "text": text}


def edition_date(today) -> dt.date:
    """Newspaper edition expected for a run on `today`: today on a weekday, else the previous Friday
    (Sir uploads on weekdays, D8)."""
    d = _d(today)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d
