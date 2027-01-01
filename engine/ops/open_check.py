"""The price check after the open (audit 1, P2-6; Jay's choice of 30 Dec 2026, D244).

Today's list is on the site before 09:00 IST, so its run finds no live price: the market opens at 09:15. This job takes the
prices at `open_check` of website/data/day_times.json and puts a Buy that has already moved too far under Watch, with the same
rule and the same numbers as a list made in market hours (run_daily.check_prices, engine/config/live_guard.json). Nothing else
of the list changes: no rank, no news, no paper order. When NSE's service gives no price, `run` says again=true until `open_check_until`
and the workflow starts it again every 5 minutes (D261); after that the rows say so, with the reason, and stay. A list from before
the open on an older close is checked too (audit 1, P12-5): it has no Buy, but its sells need the price.

  python engine/ops/open_check.py wait [--now ISO] [--file FILE]   -> todo=true|false, seconds=N, reason=... ($GITHUB_OUTPUT)
  python engine/ops/open_check.py run  [--now ISO] [--file FILE] [--store DIR] [--store-all DIR]   -> writes FILE; changed=true|false, again=true when it is to be
                                                                  started again in AGAIN_S seconds (nothing written)
Workflow: .github/workflows/open_check.yml, started by every finished morning run.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import sys
import time
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from decision.todays_list import made_before_session  # noqa: E402
from ops.day_times import T  # noqa: E402 - one switch for the morning's times (D215)

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
CLOSE = dt.time(15, 30)
FILE = ENGINE.parent / "website" / "data" / "latest.json"
TRIES, PAUSE_S = 2, 60            # no usable price at all: once more after a minute
AGAIN_S = 240                     # with PAUSE_S: a new start every 5 minutes
DONE = ("CHECKED", "PARTIAL")


def needed(doc, now: dt.datetime) -> tuple[bool, str]:
    """Is this the list of today, from before the open, still without live prices?"""
    t = doc.get("todays_list") if isinstance(doc, dict) else None
    now = now.astimezone(IST)
    if not isinstance(t, dict) or doc.get("sample") is True or doc.get("synthetic") is True:
        return False, "no real list"
    if t.get("built_by_mode") != "morning" or t.get("valid_from") != now.date().isoformat():
        return False, f"the live list is a {t.get('built_by_mode')} list for {t.get('valid_from')}, not this morning's"
    if not made_before_session(t):
        return False, f"the list was made after the open ({t.get('published_ist')}): it takes its own prices"
    if now.time() > CLOSE:
        return False, "the market is closed"
    if (t.get("live_guard") or {}).get("status") in DONE or (doc.get("live_prices") or {}).get("status") in DONE:
        return False, "the prices of this list are checked"
    return True, "a list from before the open without live prices"


def wait_seconds(now: dt.datetime) -> int:
    now = now.astimezone(IST)
    return max(0, int((dt.datetime.combine(now.date(), T["open_check"], IST) - now).total_seconds()))


def ticks_of(doc: dict, store, more=()) -> dict:
    """The price steps for the SELL / TRIM limits, as the morning run works them out; {} when the store cannot be read."""
    try:
        from costs_tax import load_constants
        from decision import pipeline, prices
        from decision.calendar import load_holidays
        return pipeline._live_ticks(prices.PriceStore(Path(store), more=more), doc, doc["data_asof"], load_holidays(), load_constants(), {})
    except Exception as e:                       # noqa: BLE001 - a rounding help never stops the check
        print(f"WARNING no price steps from the store ({type(e).__name__}: {str(e)[:120]})")
        return {}


def check(doc: dict, clock, ticks=None, sleep=time.sleep) -> dict:
    """The list with its live prices -> a new document."""
    from run_daily import check_prices
    new = doc
    for i in range(TRIES):
        if i:
            sleep(PAUSE_S)
        new = copy.deepcopy(doc)
        check_prices(new, clock().isoformat(timespec="seconds"), ticks=ticks)
        if not needed(new, clock())[0]:
            break
    return new


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=("wait", "run"))
    ap.add_argument("--file", default=str(FILE))
    ap.add_argument("--store", default=".data/market-data")
    ap.add_argument("--store-all", default=".data/market-data-all", help="read when it is there (the list of all companies)")
    ap.add_argument("--now")
    a = ap.parse_args(argv)

    def clock():
        return dt.datetime.fromisoformat(a.now).astimezone(IST) if a.now else dt.datetime.now(IST)
    doc = json.loads(Path(a.file).read_text(encoding="utf-8"))
    todo, why = needed(doc, clock())
    if a.what == "wait":
        print(f"todo={'true' if todo else 'false'}\nseconds={wait_seconds(clock()) if todo else 0}\nreason={why}")
        return 0
    if not todo:
        print(f"nothing to do: {why}\nchanged=false")
        return 0
    if wait_seconds(clock()):
        print(f"too early: the prices are taken at {T['open_check']:%H:%M} IST\nchanged=false")
        return 1
    import run_daily
    new = check(doc, clock, ticks_of(doc, a.store, [a.store_all] if Path(a.store_all).exists() else ()))
    if needed(new, clock())[0] and clock().time() < T["open_check_until"]:
        why = (new.get("live_prices") or {}).get("reason") or "no reason given"
        print(f"no live price at {clock():%H:%M:%S} IST: {why}; asked again until {T['open_check_until']:%H:%M} IST\nseconds={AGAIN_S}\nagain=true\nchanged=false")
        return 0
    errors, dropped = run_daily.publish_gate(new)
    print("\n".join(dropped + errors[:30]))
    if not errors and run_daily.rebuild_without(new, errors, dropped):
        errors = ["a part that ranks or buys rest on would go"]
    if errors:
        print(f"RESULT FAIL {len(errors)} problem(s); {a.file} NOT written, the list of this morning stays\nchanged=false")
        return 1
    run_daily._write_json(Path(a.file), new, compact=True)
    print("changed=true")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
