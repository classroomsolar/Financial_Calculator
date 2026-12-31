"""Shared dividend reading (G041, MB-3; moved out of engine/backtest.py so the backtest and the paper-ledger replay
use ONE rule).

* `dividend_amount(purpose)` - rupees per share from NSE's corporate-action text (Audit A, AUD-A-09; the rule lives
  in universe/store.py since B2-3 / G140 and is re-exported here unchanged).
* `dividend_events(entry)` - the DIVIDEND rows of one market-data manifest entry, as the store fetched them from the
  NSE official MCP get_corporate_actions (batch 6C, 6.5).
* `factor_on(factors, dates, day)` - the share-basis factor (adjusted price / raw price) on a day; raw shares =
  adjusted shares x factor (backtest rule 6C-M1).
No network, no guess: a symbol without a dividend list is MISSING, never zero.
"""
from __future__ import annotations

import bisect

from universe import store

DIVIDEND_LABEL = "dividends credited before the investor's slab tax"
DIV_AMOUNT_RE = store.DIV_AMOUNT_RE
dividend_amount = store.dividend_amount


def dividend_events(entry: dict) -> dict:
    """The dividend rows of one market-data manifest entry, as the store fetched them from the NSE MCP
    get_corporate_actions (actionType DIVIDEND, kept by universe/backfill.py in
    entry["corporate_actions"]["dividend_events"] = [{exDate, actionType, purpose}, ...]).

    -> {"status": OK | MISSING, "through": last date the lookup covered (ca_checked_through) or None,
        "events": [(exDate, rupees per share, purpose)], "unparsed": [{exDate, purpose}]}
    MISSING when the store holds no dividend list for the symbol (older store, failed lookup): the caller then
    flags DIVIDENDS_NOT_INCLUDED for every session the model holds it - never a silent zero."""
    ca = (entry or {}).get("corporate_actions") or {}
    rows = ca.get("dividend_events")
    lookup_ok = ca.get("status") == "ok" or (ca.get("dividend_lookup") or {}).get("status") == "ok"
    if not isinstance(rows, list) or not lookup_ok:
        return {"status": "MISSING", "through": None, "events": [], "unparsed": []}
    events, unparsed = [], []
    rows = [a for a in rows if (a.get("actionType") or "DIVIDEND") == "DIVIDEND"]
    for a in rows + [x for x in ca.get("other_events") or [] if store.is_dividend_event(x)]:      # P6-8: "Interim Divdend", type OTHER
        if not a.get("exDate"):
            continue
        amt = dividend_amount(a.get("purpose"))
        if amt is None or amt <= 0:
            unparsed.append({"exDate": a["exDate"], "purpose": a.get("purpose")})
            continue
        events.append((str(a["exDate"])[:10], amt, a.get("purpose")))
    return {"status": "OK", "through": entry.get("ca_checked_through") or (ca.get("dividend_lookup") or {}).get("target"),
            "events": sorted(events),
            "unparsed": unparsed}


def factor_on(factors: dict, dates: list, day: str) -> float:
    """adj_factor (adjusted price / raw price) of the share basis on `day`: the day's bar, else the first bar after
    it (the post-ex basis), else the last bar before it, else 1.0. `factors` = {date: adj_factor}, `dates` = the
    sorted bar dates. Raw shares = adjusted shares x factor."""
    fac = factors or {}
    if day in fac:
        return float(fac[day])
    ds = dates or []
    k = bisect.bisect_left(ds, day)
    for d in ((ds[k],) if k < len(ds) else ()) + ((ds[k - 1],) if k else ()):
        if d in fac:
            return float(fac[d])
    return 1.0
