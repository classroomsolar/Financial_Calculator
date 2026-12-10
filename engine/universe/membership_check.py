"""Membership sizes and pre-listing rows (batch 6C step 6.3, audit DATA-14). Standard library only; no network.

The point-in-time membership (engine/index_history.py) is rebuilt BACKWARDS from today's official lists by undoing
each NSE Indices press release. A stock that joined through a change the rebuild did not find stays a "member"
all the way back - even before it was listed. Seen in the data of 11 Dec 2026: CONCORDBIO (first NSE bar
2023-08-18) and NSLNISP (first NSE bar 2023-02-20) are Nifty 500 members on every date from the window start,
which is also why the rebuilt Nifty 500 has 502 members until 2023-09-29 and 501 until 2025-03-21 (and the
Smallcap 250 has 252 / 251).

What this module does (report and helper; it never edits the membership file):
  * listing_date(entry): the store's first normal-series bar is a PROVEN listing date only when the history
    starts late (after the 60-month window start), NSE's MCP returned no row of any series before it (no
    collision dates before the first bar), the history is not stitched, and the symbol is not the new side of
    a reviewed rename row (a rename or demerger date is not a listing: LTM, TMPV); otherwise None.
  * pre_listing(...): member rows on dates before the proven listing date (PRE_LISTING: the stock could not be
    bought; such a row is not a real member-day).
  * size_check(...): per change date, the rebuilt size, the pre-listing members, the size without them and the
    expected size (500 / 250 ...). A size still off after removing pre-listing members means a missed release.
  * clip(members, day, listed): the member set without stocks not yet listed on `day` (for the backtest / rank).
"""
from __future__ import annotations

from typing import Callable, Iterable


def listing_date(entry: dict | None) -> str | None:
    """Proven listing date from a store manifest entry, else None (see module docstring)."""
    e = entry or {}
    first = e.get("first_date")
    if not first or e.get("status") not in ("ok", "OK", "PARTIAL") or not e.get("history_starts_late"):
        return None
    before = [d for k in ("series_unresolved_dates", "series_repair_pending") for d in (e.get(k) or []) if d < first]
    if before or e.get("stitched_from"):
        return None
    return first


def renamed_symbols() -> set[str]:
    """Symbols that are the NEW side of a reviewed rename row, joined or not (engine/config/symbol_renames.json):
    their first bar under the new symbol is a rename / demerger date, not a listing (LTM, TMPV, PIRAMALFIN ...)."""
    import json
    from universe import renames
    try:
        doc = json.loads(renames.RENAMES_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {r.get("new") for k in ("renames", "not_joined") for r in (doc.get(k) or []) if r.get("new")}


def listing_dates(entries: dict, not_listings: Iterable[str] = ()) -> dict[str, str]:
    """{symbol: proven listing date} for every manifest entry that proves one (symbols in `not_listings`, the
    renamed ones, never do)."""
    out = {}
    skip = set(not_listings)
    for sym, e in (entries or {}).items():
        if sym in skip:
            continue
        d = listing_date(e)
        if d:
            out[sym] = d
    return out


def clip(members: Iterable[str] | None, day: str, listed: dict[str, str]) -> set[str] | None:
    """Members on `day` without the stocks whose proven listing date is after `day`."""
    if members is None:
        return None
    return {s for s in members if not (s in listed and day < listed[s])}


def pre_listing(members_on: Callable[[str], Iterable[str] | None], days: list[str],
                listed: dict[str, str]) -> list[dict]:
    """PRE_LISTING rows: per symbol, the first and last of `days` on which it is a member before its listing.
    -> [{"symbol", "listed_on", "member_from", "member_to", "sessions"}] sorted by symbol."""
    rows: dict[str, dict] = {}
    for d in days:
        for s in members_on(d) or ():
            if s in listed and d < listed[s]:
                r = rows.setdefault(s, {"symbol": s, "listed_on": listed[s], "member_from": d, "member_to": d,
                                        "sessions": 0})
                r["member_to"] = d
                r["sessions"] += 1
    return [rows[s] for s in sorted(rows)]


def size_check(sizes: list[tuple[str, int]], expected: int, members_on: Callable[[str], Iterable[str] | None],
               listed: dict[str, str], first_day: str) -> list[dict]:
    """Per change date of one index (sizes = Membership.sizes()[index]; '0000-00-00' = before the first change,
    checked on `first_day`): rebuilt size, pre-listing members, size without them, expected, ok."""
    out = []
    for d, n in sizes:
        day = first_day if d < first_day else d
        mem = set(members_on(day) or ())
        pre = sorted(s for s in mem if s in listed and day < listed[s])
        out.append({"effective_date": d, "checked_on": day, "size": n, "pre_listing_members": pre,
                    "size_without_pre_listing": n - len(pre), "expected": expected,
                    "ok": n == expected, "ok_without_pre_listing": n - len(pre) == expected})
    return out


def report(membership, entries: dict, calendar: list[str], indices: Iterable[str] = ("nifty500",),
           expected: dict | None = None, not_listings: Iterable[str] = ()) -> dict:
    """The verify-report block: pre-listing rows and size checks for `indices` (membership = index_history
    Membership; entries = store manifest symbols; calendar = store sessions)."""
    listed = listing_dates(entries, not_listings)
    exp = expected or {}
    out = {"rule": "DATA-14 (batch 6C step 6.3): a member row before the stock's proven listing date (first NSE bar "
                   "after a late history start with no earlier row of any series) is PRE_LISTING; sizes are checked "
                   "with and without those rows. Report only: the membership file is not edited.",
           "proven_listing_dates": len(listed), "indices": {}}
    for idx in indices:
        def on(day, _i=idx):
            return membership.members(_i, day)
        sizes = (membership.sizes() or {}).get(idx) or []
        pre = pre_listing(on, calendar, listed)
        sc = size_check(sizes, int(exp.get(idx) or 0), on, listed, calendar[0]) if calendar and idx in exp else []
        out["indices"][idx] = {"pre_listing": pre, "pre_listing_member_sessions": sum(r["sessions"] for r in pre),
                               "size_check": sc,
                               "sizes_off": [r["effective_date"] for r in sc if not r["ok"]],
                               "sizes_off_without_pre_listing": [r["effective_date"] for r in sc
                                                                 if not r["ok_without_pre_listing"]]}
    return out
