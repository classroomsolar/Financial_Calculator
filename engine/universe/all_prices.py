"""Batch 4 (points 4 and 5; D216, D240; G386): five years of prices for every company of all_companies.csv that is not one of the
500, into a data branch of its own, `market-data-all`. The live store (branch market-data) and the daily chain are not touched.

The fetching is backfill.py's own (`run`, `verify`): same store format, checks and manifest, so Batch 5 can go on with both stores.
This file adds only what a first load of about 2,100 companies needs (job .github/workflows/all_prices.yml):
  symbols   the list for this run, companies without a stored price first
  left      how many companies have not been asked yet (for the newest day of the store), failed only once, wait for the prices under
            their old symbol (a reviewed rename) or for the quarters an older first load left out (audit 1, P6-4, P6-7)
  window    the hours in which the load may ask NSE: outside the morning and the evening chain
  coverage  one row per company: first and last day, sessions, gaps, corporate actions, what is missing

CLI:
  python engine/universe/all_prices.py symbols --store DIR --out CSV
  python engine/universe/all_prices.py left --store DIR
  python engine/universe/all_prices.py window [--wait]        prints the minutes left; --wait sleeps until it opens
  python engine/universe/all_prices.py coverage --store DIR    writes DIR/coverage.csv and prints the counts
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
import time
from collections import Counter
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from ops import day_times  # noqa: E402
from sources.nse_mcp import IST  # noqa: E402
from universe import backfill, store  # noqa: E402

LIST = ENGINE / "config" / "universe" / "all_companies.csv"
# (closes, opens again), IST: the morning chain with the check of 11:25; the price slots of 19:05 and 22:05 with the filings
QUIET = ((day_times.T["reader_start"], dt.time(11, 30)), (dt.time(19, 0), dt.time(23, 30)))
MARGIN_MIN = 10                    # the last company and the push end before the window closes
COLUMNS = ["symbol", "company_name", "status", "first_date", "last_date", "sessions", "starts_late", "sme_until", "missing_sessions",
           "days_without_trade", "corporate_actions", "flags", "error"]


def others(path: Path = LIST) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as fh:
        return [r for r in csv.DictReader(fh) if r["in_nifty500"] != "yes"]


def manifest(st) -> dict:
    return store.load_json(Path(st) / "manifest.json", backfill.new_manifest())


def _older_prices_missing(s: str, man: dict) -> bool:
    """A stored company whose prices under its old symbol, or behind two empty quarters, were never asked."""
    e, target, row = man["symbols"].get(s) or {}, man.get("target_session"), backfill._rename_row(s)
    if not target or not e.get("last_date"):
        return False
    start = backfill.months_back(dt.date.fromisoformat(target), backfill.HISTORY_MONTHS).isoformat()
    return backfill._walk_pending(e) or bool(row and backfill._stitch_pending(e, row, start, target))


def in_order(symbols: list[str], man: dict) -> list[str]:
    """Never stored first, then those whose older prices are missing: a load that goes on after a new session does not bring the
    finished ones up to date before that."""
    return sorted(symbols, key=lambda s: 0 if not (man["symbols"].get(s) or {}).get("last_date") else
                  1 if _older_prices_missing(s, man) else 2)                                                # stable


def left(symbols: list[str], man: dict) -> list[str]:
    """Not asked yet for the newest day of the store, older prices missing, or failed in one job run only (a second run asks once more;
    then the reason stands in the coverage)."""
    out = []
    for s in symbols:
        e = man["symbols"].get(s) or {}
        if not e.get("attempted_target") or e["attempted_target"] != man.get("target_session") or _older_prices_missing(s, man) or (e.get("status") == "failed" and int((e.get("tries") or {}).get("n") or 0)
                                             < backfill.MAX_ATTEMPTS_PER_RUN):
            out.append(s)
    return out


def window(now: dt.datetime) -> tuple[int, int]:
    """-> (minutes in which the load may still start a company, minutes until it may start); one of the two is 0."""
    now = now.astimezone(IST)

    def at(t, day):
        return dt.datetime.combine(now.date() + dt.timedelta(days=day), t, IST)
    for closes, opens in QUIET:
        shut = at(closes, 0) - dt.timedelta(minutes=MARGIN_MIN)
        if shut <= now < at(opens, 0):
            return 0, int((at(opens, 0) - now).total_seconds() // 60) + 1
    nxt = min(at(c, d) for c, _ in QUIET for d in (0, 1) if at(c, d) > now) - dt.timedelta(minutes=MARGIN_MIN)
    return max(int((nxt - now).total_seconds() // 60), 1), 0


def coverage(st, rows: list[dict], report: dict | None = None) -> tuple[list[dict], dict]:
    st = Path(st)
    man = manifest(st)
    gaps = (report if report is not None else store.load_json(st / "coverage_report.json", {})).get("gaps") or {}
    out = []
    for r in rows:
        e = man["symbols"].get(r["symbol"]) or {}
        g = gaps.get(r["symbol"]) or {}
        out.append({"symbol": r["symbol"], "company_name": r["company_name"], "status": e.get("status") or "not asked",
                    "first_date": e.get("first_date") or "", "last_date": e.get("last_date") or "", "sessions": e.get("rows") or 0,
                    "starts_late": "yes" if e.get("history_starts_late") else "no" if e.get("first_date") else "",
                    "sme_until": (e.get("sme_sessions") or {}).get("last", ""),
                    "missing_sessions": g.get("missing_sessions") or 0, "days_without_trade": g.get("not_traded_sessions") or 0,
                    "corporate_actions": (e.get("corporate_actions") or {}).get("status", ""),
                    "flags": "; ".join(e.get("flags") or []), "error": e.get("error") or ""})
    c = Counter(r["status"] for r in out)
    need = 253
    return out, {"target_session": man.get("target_session"), "companies": len(out), "status": dict(c),
                 "with_253_sessions": sum(1 for r in out if r["sessions"] >= need and r["status"] == "ok"),
                 "full_five_years": sum(1 for r in out if r["starts_late"] == "no"),
                 "came_from_sme": sum(1 for r in out if r["sme_until"]),
                 "corporate_actions_unverified": sum(1 for r in out if r["status"] == "ok" and r["corporate_actions"] != "ok"),
                 "not_ok": [r["symbol"] for r in out if r["status"] != "ok"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="First load of the prices of all companies outside the 500")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("symbols", "left", "coverage"):
        sub.add_parser(name).add_argument("--store", required=True)
    sub.choices["symbols"].add_argument("--out", required=True)
    sub.add_parser("window").add_argument("--wait", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "window":
        minutes, wait = window(dt.datetime.now(IST))
        while a.wait and wait:
            print(f"the window opens in {wait} minutes", file=sys.stderr, flush=True)
            time.sleep(min(wait, 15) * 60)
            minutes, wait = window(dt.datetime.now(IST))
        print(minutes)
        return 0
    rows = others()
    syms = [r["symbol"] for r in rows]
    if a.cmd == "symbols":
        Path(a.out).write_text("symbol,\n" + "".join(f"{s},\n" for s in in_order(syms, manifest(a.store))), encoding="utf-8")
        print(f"{len(syms)} companies")
    elif a.cmd == "left":
        print(len(left(syms, manifest(a.store))))
    else:
        table, summary = coverage(a.store, rows)
        with open(Path(a.store) / "coverage.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
            w.writeheader()
            w.writerows(table)
        print("COVERAGE " + json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
