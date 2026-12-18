"""NSE session arithmetic for signals and execution (D24: signal at the close, execute at the next open).

Holidays come only from engine/config/nse_holidays.json (status VERIFIED, NSE circulars), loaded by
load_holidays below. A year missing from that file is treated as weekdays-only and the caller
reports it (pipeline_status nse_holiday_calendar = stale), never silently.

OH-3 (G098, D57): load_holidays and session_dates moved here unchanged from the retired legacy 2.0 builder
(engine/build_latest.py, restorable from git history).
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

HOLIDAYS_FILE = Path(__file__).resolve().parents[1] / "config" / "nse_holidays.json"


def _d(x) -> dt.date:
    return x if isinstance(x, dt.date) else dt.date.fromisoformat(str(x)[:10])



def load_holidays(path=HOLIDAYS_FILE) -> dict:
    """NSE trading holidays -> {"dates": {date: description}, "years": {year,...}, "status", "error", "source_url"}.

    Only a file with status VERIFIED (copied from NSE's own circulars) is used; anything else
    means "holidays unknown" and a holiday then shows up as stale data, as before."""
    p = Path(path) if path else None
    empty = {"dates": {}, "years": set(), "source_url": None}
    if p is None or not p.exists():
        return empty | {"status": "disabled", "error": "no NSE holiday file"}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
        if doc.get("status") != "VERIFIED":
            return empty | {"status": "disabled", "source_url": doc.get("source_url"),
                            "error": f"holiday list status {doc.get('status')!r}, not VERIFIED: not used"}
        dates = {}
        for year, items in (doc.get("years") or {}).items():
            for it in items:
                d = dt.date.fromisoformat(it["date"])
                if str(d.year) != str(year):
                    raise ValueError(f"{it['date']} listed under {year}")
                dates[d] = str(it.get("description") or "NSE trading holiday")
        # Batch O (O.3): special sessions NSE announces by circular (e.g. Muhurat trading on a weekend). They are
        # NOT normal sessions for the engine's calendar (signals, fills); they only tell the session cross-check
        # that NSE bars on that date are expected.
        special = {}
        for year, items in (doc.get("special_sessions") or {}).items():
            for it in items:
                d = dt.date.fromisoformat(it["date"])
                if str(d.year) != str(year):
                    raise ValueError(f"special session {it['date']} listed under {year}")
                special[d] = str(it.get("description") or "NSE special session")
        return {"dates": dates, "years": {int(y) for y in (doc.get("years") or {})}, "status": "ok",
                "error": None, "source_url": doc.get("source_url"), "special": special,
                "valid_until": {int(y): v for y, v in (doc.get("valid_until") or {}).items()}}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return empty | {"status": "failed", "error": f"unreadable holiday file: {type(e).__name__}: {e}"[:200]}


def session_dates(now: dt.datetime, model: dict, holidays: dict | None) -> tuple[dt.date, dt.date]:
    """-> (expected session skipping listed holidays, naive expected session ignoring holidays)."""
    from sources.nse_mcp import expected_session   # local import: keeps this module stdlib-only at import time
    ready = int(model.get("data_ready_hour_ist", 18))
    hol = set((holidays or {}).get("dates") or {})
    return expected_session(now, ready, hol), expected_session(now, ready)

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


def edition_date(today, available=None, holidays: dict | None = None) -> dt.date:
    """Newspaper edition a run on `today` reads (G028, Step 12).

    On an NSE session day: today (when no facts file exists the news shows MISSING, honestly).
    On a non-session day (weekend, or a weekday holiday): the newest published edition on or before today
    (`available` = the facts day folders, newsfeed.available_days), so a Saturday the reader really ran is read;
    only editions from the last session day up to today count (an older one would be stale news shown as fresh); with none,
    the last session day itself (news MISSING if it has no file).
    `holidays` is the NSE holiday list; None treats every weekday as a session day."""
    d = _d(today)
    if is_session(d, holidays):
        return d
    last = d - dt.timedelta(days=1)                 # the last session day before today: older editions are stale
    while not is_session(last, holidays):
        last -= dt.timedelta(days=1)
    have = sorted(x for x in (str(x)[:10] for x in (available or ())) if last.isoformat() <= x <= d.isoformat())
    return dt.date.fromisoformat(have[-1]) if have else last


# ---------------------------------------------------------------- batch O, O.3: sessions without a maintainer
SESSION_LOOKBACK_DAYS = 10     # calendar days of store history re-checked on every run


def session_check(asof, store_dates, mcp_session, holidays: dict | None, upto=None,
                  lookback_days: int = SESSION_LOOKBACK_DAYS) -> dict:
    """Confirm the trading days from the NSE official MCP data the engine already has, and cross-check them with the
    hand-kept holiday list (engine/config/nse_holidays.json). No new source (AD10).

    The MCP is the authority: a date with bars in the price store (store_dates = the store calendar, a date counts
    when at least half the symbols have a bar), or the MCP's own latest session (manifest target_session, from
    get_index_snapshot), WAS a session. The holiday list is the cross-check, over the last `lookback_days` calendar
    days up to the later of asof and mcp_session:
      * a date the MCP shows as a session that the list calls closed (a weekday holiday, or a weekend) and that is
        not a listed special session (special_sessions, e.g. Muhurat trading) -> mismatch MCP_SESSION_ON_CLOSED_DAY;
      * a weekday the list calls a session that the MCP skipped (bars before and after it, none on it)
        -> mismatch LIST_SESSION_MISSING_IN_MCP (an unlisted holiday, or a gap in the data);
      * a listed special session with bars -> fine (special_sessions_seen);
      * a date in a year the list does not cover (expired) -> not cross-checked: status unchecked (the MCP is used
        alone and the page says so), never a guessed holiday.
    upto = the latest date whose data can exist at the run's own time (pipeline: the naive expected session, holidays
    ignored): nothing after it is looked at, so a research run on an older day never sees later bars (CODE-13).
    blocking = a mismatch ON asof, or an MCP session on a listed-closed day AFTER asof (the engine skipped a day
    the market really traded, so the day this run would publish is the wrong one): the caller fails closed (no
    publish). A mismatch on an earlier date is logged as an amber note; the day being published is right.
    -> {"status": ok | mismatch | unchecked, "blocking", "asof", "mcp_session", "checked_from", "mismatches": [...],
        "special_sessions_seen": [...], "unchecked_years": [...], "text"}"""
    h = holidays or {}
    usable = h.get("status") == "ok"
    years = {int(y) for y in (h.get("years") or [])} if usable else set()
    closed = h.get("dates") or {}
    special = h.get("special") or {}
    a = _d(asof)
    cap = _d(upto) if upto else None
    mcp = _d(mcp_session) if mcp_session else None
    if mcp is not None and cap is not None and mcp > cap:
        mcp = None                                   # later than this run's own date: not looked at (no look-ahead)
    top = max(a, mcp) if mcp else a
    if cap is not None:
        top = max(a, min(top, cap))
    start = top - dt.timedelta(days=lookback_days)
    seen = sorted({_d(x) for x in (store_dates or []) if start <= _d(x) <= top} | ({mcp} if mcp else set()))
    mism, spec, unchecked = [], [], set()
    for d in seen:
        if d.year not in years:
            unchecked.add(d.year)
            continue
        if d in special:
            spec.append({"date": d.isoformat(), "description": special[d]})
            continue
        if d.weekday() >= 5 or d in closed:
            why = closed.get(d) or ("Saturday" if d.weekday() == 5 else "Sunday")
            mism.append({"date": d.isoformat(), "kind": "MCP_SESSION_ON_CLOSED_DAY",
                         "text": f"NSE MCP data shows a session on {d.isoformat()}, but the holiday list says "
                                 f"closed ({why}) and lists no special session"})
    for prev, nxt in zip(seen, seen[1:]):
        d = prev + dt.timedelta(days=1)
        while d < nxt:
            if d.year in years and d.weekday() < 5 and d not in closed and d not in special:
                mism.append({"date": d.isoformat(), "kind": "LIST_SESSION_MISSING_IN_MCP",
                             "text": f"the holiday list says {d.isoformat()} was a session, but the NSE MCP data has "
                                     f"bars on {prev.isoformat()} and {nxt.isoformat()} and none on it"})
            elif d.year not in years:
                unchecked.add(d.year)
            d += dt.timedelta(days=1)
    mism.sort(key=lambda m: m["date"])
    blocking = any(m["date"] == a.isoformat() or (m["kind"] == "MCP_SESSION_ON_CLOSED_DAY" and m["date"] > a.isoformat())
                   for m in mism)
    status = "mismatch" if mism else ("unchecked" if unchecked or not usable else "ok")
    if mism:
        text = "; ".join(m["text"] for m in mism[:3]) + (
            " - fail closed: this day is not published" if blocking else " - logged; the day being published is right")
    elif status == "unchecked":
        text = (f"NSE holiday list does not cover {', '.join(str(y) for y in sorted(unchecked)) or 'these dates'} "
                "(or is not usable): sessions are taken from the NSE MCP data alone, without the cross-check")
    else:
        text = f"sessions {start.isoformat()}..{top.isoformat()} agree with the NSE holiday list"
    return {"status": status, "blocking": blocking, "asof": a.isoformat(),
            "mcp_session": mcp.isoformat() if mcp else None,
            "checked_from": start.isoformat(), "mismatches": mism, "special_sessions_seen": spec,
            "unchecked_years": sorted(unchecked), "text": text}
