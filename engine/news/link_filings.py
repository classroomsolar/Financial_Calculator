"""News vs NSE filings (plan item NR-2, old name F1-2; gap G019, requirement O014). Stdlib only, pure.

Each news item (a newspaper or headline red flag, a company-news fact) is checked against the NSE exchange filings of
the same stock, from `before_days` (3) days before to `after_days` (1) day after the news date:
  MATCH    a filing of the same NSE symbol and the same event type in the window
  RELATED  a filing of the same symbol in the window, another event type (company news carries no red-flag type, so
           its best is RELATED)
  NONE     nothing in the window; filing_match_reason says why:
             FILINGS_MISSING      no filings facts in this run (branch not checked out, every file failed)
             FILINGS_NOT_CURRENT  the newest filings file is older than the news date (the filing may come later)
             NO_FILING_IN_WINDOW  filings read, none of the stock in the window
             NO_NEWS_DATE / NO_SYMBOL   the news item cannot be placed
             LINKER_FAILED        a fault in the linker (set by the caller's guard; never a stopped run)
filing_ref = {feed, date, link, type} of the chosen filing (MATCH first, then the nearest date, then the link).

EVIDENCE ONLY (D20 / Dec21): the result is shown next to the news item; it never changes a red-flag level, a label
or an action - no decision code reads it. The filings are the top-level edition of branch filings-facts
(the one the red-flag engine reads); the runner's proof files under runner/ join it when gate P4 passes (RU-3).
"""
from __future__ import annotations

import datetime as dt

MATCH, RELATED, NONE = "MATCH", "RELATED", "NONE"
STATES = (MATCH, RELATED, NONE)
REASONS = ("FILINGS_MISSING", "FILINGS_NOT_CURRENT", "NO_FILING_IN_WINDOW", "NO_NEWS_DATE", "NO_SYMBOL",
           "LINKER_FAILED")
BEFORE_DAYS, AFTER_DAYS = 3, 1
RULE = ("News vs NSE filings (G019): each news item is checked against the NSE filings of the same stock from 3 days "
        "before to 1 day after the news date - MATCH = same event type, RELATED = another filing of the stock, "
        "NONE = none (with the reason). Evidence only: it never changes a red-flag level (D20).")


def _date(x) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(x)[:10]) if x else None
    except ValueError:
        return None


def none(reason: str) -> dict:
    """The three fields for NONE with its reason."""
    return {"filing_match": NONE, "filing_ref": None, "filing_match_reason": reason}


def _ref(f: dict) -> dict:
    src = str(f.get("source") or "")
    feed = src[len("NSE-RSS "):] if src.startswith("NSE-RSS ") else (src or "NSE filing")
    return {"feed": feed, "date": str(f.get("published_ist"))[:10], "link": f.get("link"), "type": f.get("type")}


def _best(news_item: dict, filing_items: list[dict], before_days: int, after_days: int) -> tuple[str, dict | None]:
    sym, typ, day = news_item.get("symbol"), news_item.get("type"), _date(news_item.get("date"))
    lo, hi = day - dt.timedelta(days=before_days), day + dt.timedelta(days=after_days)
    cands = []
    for f in filing_items:
        fd = _date(f.get("published_ist")) if isinstance(f, dict) else None
        if fd is None or f.get("symbol") != sym or not lo <= fd <= hi:
            continue
        same = bool(typ) and f.get("type") == typ
        cands.append((not same, abs((fd - day).days), str(f.get("link") or ""), f))
    if not cands:
        return NONE, None
    cands.sort(key=lambda c: c[:3])
    return (MATCH if not cands[0][0] else RELATED), cands[0][3]


def link_one(news_item: dict, filing_items: list[dict] | None, before_days: int = BEFORE_DAYS,
             after_days: int = AFTER_DAYS, *, filings_latest: str | None = None) -> dict:
    """The three fields (filing_match, filing_ref, filing_match_reason on NONE) for one news item
    {symbol, type?, date}."""
    if filing_items is None:
        return none("FILINGS_MISSING")
    if not news_item.get("symbol"):
        return none("NO_SYMBOL")
    day = _date(news_item.get("date"))
    if day is None:
        return none("NO_NEWS_DATE")
    state, f = _best(news_item, filing_items, before_days, after_days)
    if f is None:
        latest = _date(filings_latest)
        return none("FILINGS_NOT_CURRENT" if latest is not None and latest < day else "NO_FILING_IN_WINDOW")
    return {"filing_match": state, "filing_ref": _ref(f)}


def link(news_items: list[dict], filing_items: list[dict] | None, before_days: int = BEFORE_DAYS,
         after_days: int = AFTER_DAYS, *, filings_latest: str | None = None) -> list[dict]:
    """news items [{symbol, type?, date}] -> copies with filing_match, filing_ref (and filing_match_reason on NONE).
    filing_items None = no filings facts in this run (FILINGS_MISSING); [] = read, none there."""
    return [{**n, **link_one(n, filing_items, before_days, after_days, filings_latest=filings_latest)}
            for n in news_items]
