"""Inputs that do not come from a cron-reachable feed. Standard library only.

1. Red flags (WP 1.6). NSE filings RSS and Business Standard RSS are blocked from GitHub, so the
   07:45 india-745-morning-digest reads them and supplies a red-flags JSON file:

   {"schema_version": "1.0", "generated_at_ist": "2026-12-07T07:46:00+05:30",
    "source": "india-745-morning-digest",
    "items": [{"symbol": "ABC", "type": "auditor_resignation",
               "title": "...", "link": "https://...", "source": "NSE filing",
               "published_ist": "2026-12-06T18:10:00+05:30",
               "summary": "<= 60 words, own words", "verified_on_exchange": true}]}

   `type` must be one of scoring.ADVERSE_EVENT_TYPES; any other item is rejected and
   reported, never guessed into a category. An item stays active for `active_days`
   (default 30) after publication: a veto should not vanish the next morning.

2. Fundamentals (WP 1.7, not built yet): optional CSV with one source per row:
   symbol,roe_pct,roce_pct,ocf_to_pat,debt_to_equity,promoter_pledge_pct,pe,pe_5y_median,source_url,asof
   A row without source_url is ignored. Blank cells stay missing (None), never 0.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
from pathlib import Path

from scoring import ADVERSE_EVENT_TYPES

ACTIVE_DAYS = 30
FILE_STALE_HOURS = 36
FUND_FIELDS = ("roe_pct", "roce_pct", "ocf_to_pat", "debt_to_equity", "promoter_pledge_pct",
               "pe", "pe_5y_median")


def _ist(ts: str) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(ts))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else None


def load_red_flags(path, *, now: dt.datetime, active_days: int = ACTIVE_DAYS):
    """Return (by_symbol {SYM: [item, ...]}, news_items [...], status dict)."""
    p = Path(path) if path else None
    if p is None or not p.exists():
        return {}, [], {"status": "disabled",
                        "error": "no red-flags file supplied (07:45 digest output not present)"}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
        items = doc["items"]
        if not isinstance(items, list):
            raise ValueError("items must be a list")
    except (OSError, ValueError, KeyError, TypeError) as e:
        return {}, [], {"status": "failed", "error": f"unreadable red-flags file: {e}"[:300]}
    by_symbol, news, rejected, expired = {}, [], [], 0
    for i, it in enumerate(items):
        sym = str(it.get("symbol", "")).strip().upper()
        typ = it.get("type")
        pub = _ist(it.get("published_ist"))
        link = str(it.get("link", ""))
        if not sym or typ not in ADVERSE_EVENT_TYPES or pub is None or not it.get("title") \
                or not link.startswith("https://"):
            rejected.append(i)
            continue
        if (now - pub).days > active_days:
            expired += 1
            continue
        clean = {"symbol": sym, "type": typ, "title": str(it["title"])[:300], "link": link,
                 "source": str(it.get("source") or doc.get("source") or "07:45 digest"),
                 "published_ist": pub.isoformat(),
                 "verified_on_exchange": bool(it.get("verified_on_exchange", False))}
        by_symbol.setdefault(sym, []).append(clean)
        news.append({"title": clean["title"], "link": link, "source": clean["source"],
                     "published_ist": clean["published_ist"], "also_reported_by": [],
                     "duplicates": 0, "tickers": [sym], "event_type": typ,
                     "summary": " ".join(str(it.get("summary", "")).split()[:60])})
    gen = _ist(doc.get("generated_at_ist"))
    state, err = "ok", None
    if gen is None or (now - gen).total_seconds() > FILE_STALE_HOURS * 3600:
        state, err = "stale", f"red-flags file generated {doc.get('generated_at_ist')}"
    if rejected:
        err = ((err + "; ") if err else "") + f"rejected items at index {rejected}"
        if state == "ok":
            state = "stale"
    return by_symbol, news, {"status": state, "error": err, "active": sum(map(len, by_symbol.values())),
                             "expired": expired, "file_generated_ist": doc.get("generated_at_ist")}


def _float(cell):
    cell = (cell or "").strip()
    if not cell:
        return None
    try:
        return float(cell)
    except ValueError:
        return None


def load_fundamentals(path):
    """Return ({SYM: {field: float|None, source_url, asof}}, status)."""
    p = Path(path) if path else None
    if p is None or not p.exists():
        return {}, {"status": "disabled",
                    "error": "no fundamentals file (WP 1.7 not built): every stock is INSUFFICIENT_DATA"}
    out, skipped = {}, 0
    try:
        with p.open(encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                sym = (row.get("symbol") or "").strip().upper()
                if not sym or not (row.get("source_url") or "").startswith("https://"):
                    skipped += 1
                    continue
                out[sym] = {f: _float(row.get(f)) for f in FUND_FIELDS}
                out[sym].update(source_url=row["source_url"].strip(), asof=(row.get("asof") or "").strip())
    except (OSError, csv.Error) as e:
        return {}, {"status": "failed", "error": str(e)[:300]}
    return out, {"status": "ok" if out else "failed",
                 "error": f"{skipped} row(s) without symbol/source_url ignored" if skipped else None,
                 "rows": len(out)}
