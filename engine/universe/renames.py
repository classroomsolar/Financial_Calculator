"""Reviewed NSE symbol renames and the stitch of the old symbol's history (batch 6, step 6.1; audit DATA-02).

A renamed company keeps trading under a new symbol; NSE's MCP answers the OLD symbol with the bars before the
rename and the NEW symbol only from the rename date. Without a stitch the store holds only the post-rename
history (ICICILIFE from 2026-10-23, LTM from 2026-02-27, ETERNAL from 2025-04-09) and the rank model, the
algo engine and the backtest treat the stock as newly listed.

`engine/config/symbol_renames.json` lists reviewed rows. A row is ACCEPTED only when both checks hold:
  1. consecutive sessions: no NSE trading day lies between `last_old_session` and `first_new_session`
     (weekends and the holidays of engine/config/nse_holidays.json skipped; for the years before that file the NIFTY 50
     trading days of NSE Indices say it, engine/config/benchmarks/nifty50_price.csv; a weekday in a year that neither
     covers cannot be proven a holiday, so such a gap REJECTS the row - fail closed);
  2. price continuity: `new_first_prev_close` equals `old_last_close` within `tolerance_inr`.
`stitch()` checks the same two facts again on the bars actually fetched, so a wrong or stale config row can
never join two different stocks. The old bars are stored under the new symbol unchanged (raw prices); the
manifest records `stitched_from`. Design choices: PROJECT_MASTER section 10.5 (batch 6).

FINDING NEW ONES (audit 1, P6-4 and P7-2): candidates() pairs every symbol that ended with every symbol that began on the next
session with a previous close equal to the old last close. It only names them; a person looks and writes the row.
  python engine/universe/renames.py find --store DIR [--store DIR ...]     prints the pairs of the price stores without a row
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
RENAMES_FILE = ENGINE / "config" / "symbol_renames.json"
HOLIDAYS_FILE = ENGINE / "config" / "nse_holidays.json"
TRADING_DAYS = ENGINE / "config" / "benchmarks" / "nifty50_price.csv"          # NSE Indices, one row per session
REQUIRED = ("new", "old", "last_old_session", "first_new_session", "old_last_close", "new_first_prev_close")


def load_holidays(path: Path = HOLIDAYS_FILE, trading_days: Path = TRADING_DAYS) -> tuple[set[str], set[int]]:
    """-> (holiday dates, years covered). Before the first year of the holiday list: every weekday without a row in the
    trading-day file, for the years that file holds from January to December. Both files missing -> (empty, empty):
    nothing can be proven."""
    try:
        years = json.loads(Path(path).read_text(encoding="utf-8")).get("years") or {}
    except (OSError, ValueError):
        years = {}
    holidays = {h["date"] for y in years.values() for h in y if h.get("date")}
    covered = {int(y) for y in years if str(y).isdigit()}
    try:
        with open(trading_days, encoding="utf-8", newline="") as fh:
            days = {r["date"] for r in csv.DictReader(fh)}
    except (OSError, KeyError, csv.Error):
        days = set()
    for y in sorted({int(d[:4]) for d in days} - covered):
        inside = sorted(d for d in days if d.startswith(f"{y}-"))
        if inside[0] > f"{y}-01-07" or inside[-1] < f"{y}-12-24":
            continue                                                       # a part year proves nothing
        d = dt.date(y, 1, 1)
        while d.year == y:
            if d.weekday() < 5 and d.isoformat() not in days:
                holidays.add(d.isoformat())
            d += dt.timedelta(days=1)
        covered.add(y)
    return holidays, covered


def sessions_between(a: str, b: str, holidays: set[str], covered_years: set[int]) -> tuple[int, int]:
    """Weekdays strictly between dates a < b: -> (trading days, weekdays that cannot be classified).
    A weekday is a trading day unless it is a listed holiday; in a year the holiday file does not cover it is
    'unknown' (it might be a holiday or a trading day)."""
    d, end = dt.date.fromisoformat(a) + dt.timedelta(days=1), dt.date.fromisoformat(b)
    trading = unknown = 0
    while d < end:
        if d.weekday() < 5:
            if d.isoformat() in holidays:
                pass
            elif d.year in covered_years:
                trading += 1
            else:
                unknown += 1
        d += dt.timedelta(days=1)
    return trading, unknown


def check_row(row: dict, tol: float, holidays: set[str], covered_years: set[int]) -> str | None:
    """None when the row is acceptable, else the reason it is rejected."""
    missing = [k for k in REQUIRED if row.get(k) in (None, "")]
    if missing:
        return f"missing {', '.join(missing)}"
    if row["new"] == row["old"]:
        return "old and new symbol are the same"
    try:
        a, b = str(row["last_old_session"]), str(row["first_new_session"])
        if dt.date.fromisoformat(a) >= dt.date.fromisoformat(b):
            return "last_old_session is not before first_new_session"
        old_c, new_p = float(row["old_last_close"]), float(row["new_first_prev_close"])
    except (TypeError, ValueError) as e:
        return f"bad value: {e}"
    if abs(old_c - new_p) > tol:
        return f"price break: old last close {old_c} vs new first prev close {new_p}"
    trading, unknown = sessions_between(a, b, holidays, covered_years)
    if trading:
        return f"{trading} trading session(s) between {a} and {b}"
    if unknown:
        return f"{unknown} weekday(s) between {a} and {b} in a year without a holiday list (cannot prove consecutive)"
    return None


def load(path: Path = RENAMES_FILE, holidays_path: Path = HOLIDAYS_FILE) -> dict:
    """-> {"accepted": {new_symbol: row}, "rejected": [{"row": row, "reason": str}], "tolerance_inr": float}.
    A new symbol listed twice, or an old symbol used by two rows, rejects every row involved."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"accepted": {}, "rejected": [], "tolerance_inr": 0.01}
    tol = float(doc.get("tolerance_inr", 0.01))
    hol, years = load_holidays(holidays_path)
    rows = list(doc.get("renames") or [])
    news = [r.get("new") for r in rows]
    olds = [r.get("old") for r in rows]
    accepted, rejected = {}, []
    for r in rows:
        if news.count(r.get("new")) > 1 or olds.count(r.get("old")) > 1:
            rejected.append({"row": r, "reason": "symbol used by more than one row"})
            continue
        why = check_row(r, tol, hol, years)
        if why:
            rejected.append({"row": r, "reason": why})
        else:
            accepted[r["new"]] = r
    return {"accepted": accepted, "rejected": rejected, "tolerance_inr": tol}


MAX_BOUNDARY_JUMP = 0.10   # judgement (plan v2 C2, 10 Dec 2026): a >10% close-to-close move across the rename
                           # is refused - a wrong pairing must never pass on a matching prev_close alone


def stitch(old_bars: list[dict], new_bars: list[dict], row: dict, tol: float = 0.01) -> tuple[list[dict], str | None]:
    """Join the OLD symbol's bars (up to last_old_session) in front of the NEW symbol's bars.

    Checks on the fetched data, not only on the config: the old series must end exactly on last_old_session
    with that close, and the new series' first bar must be first_new_session with that previous close.
    -> (merged bars, None) or (new_bars unchanged, reason)."""
    if not new_bars:
        return new_bars, "no bars for the new symbol"
    old = sorted((b for b in old_bars if b.get("date") and b["date"] <= row["last_old_session"]),
                 key=lambda b: b["date"])
    if not old:
        return new_bars, f"no bars for {row['old']} up to {row['last_old_session']}"
    last = old[-1]
    if last["date"] != row["last_old_session"]:
        return new_bars, f"{row['old']} ends {last['date']}, config says {row['last_old_session']}"
    if last.get("close") is None or abs(float(last["close"]) - float(row["old_last_close"])) > tol:
        return new_bars, f"{row['old']} last close {last.get('close')} differs from config {row['old_last_close']}"
    nb = sorted(new_bars, key=lambda b: b["date"])
    first_new = [b for b in nb if b["date"] >= row["first_new_session"]]
    if not first_new or first_new[0]["date"] != row["first_new_session"]:
        return new_bars, f"{row['new']} has no bar on {row['first_new_session']}"
    pc = first_new[0].get("prev_close")
    if pc is None or abs(float(pc) - float(last["close"])) > tol:
        return new_bars, f"price break at the rename: {row['new']} prev close {pc} vs {row['old']} close {last['close']}"
    c_new = first_new[0].get("close")
    if c_new is None or float(last["close"]) <= 0 or \
            abs(float(c_new) / float(last["close"]) - 1) > MAX_BOUNDARY_JUMP:
        return new_bars, (f"boundary jump above {MAX_BOUNDARY_JUMP:.0%}: {row['old']} close {last['close']} -> "
                          f"{row['new']} close {c_new} on {row['first_new_session']} (fail-closed, not stitched)")
    keep_new = [b for b in nb if b["date"] > row["last_old_session"]]
    return old + keep_new, None


# ---------------------------------------------------------------- finding renames nobody has written down yet
def candidates(ended: dict, began: dict, tol: float = 0.01, holidays=None, covered_years=None) -> list[dict]:
    """ended {symbol: (last session, close)}, began {symbol: (first session, previous close)} -> rows in the form of
    symbol_renames.json, to be looked at by a person: the two sessions follow each other and the prices are the same. Several
    pairs with one symbol are all given (`more_than_one`): then the price alone does not decide."""
    if holidays is None:
        holidays, covered_years = load_holidays()
    out = []
    for new, (first, prev) in sorted(began.items()):
        for old, (last, close) in sorted(ended.items()):
            if old == new or not close or not prev or abs(float(close) - float(prev)) > tol or not last < first:
                continue
            if sessions_between(last, first, holidays, covered_years) == (0, 0):
                out.append({"new": new, "old": old, "last_old_session": last, "first_new_session": first,
                            "old_last_close": close, "new_first_prev_close": prev})
    for r in out:
        if sum(r["new"] == x["new"] or r["old"] == x["old"] for x in out) > 1:
            r["more_than_one"] = True
    return out


def ended_and_began(roots) -> tuple[dict, dict]:
    """The two sides for candidates() from price stores (folders with manifest.json and raw/): a symbol ended when its last bar
    is older than the newest day of its store, it began when its first one is more than a week after the start of its store."""
    from universe import store
    ended, began = {}, {}
    for root in roots:
        seen = {s: (e["first_date"], e["last_date"]) for s, e in (store.load_json(Path(root) / "manifest.json", {}).get("symbols") or {}).items()
                if e.get("first_date") and e.get("last_date")}
        if not seen:
            continue
        start = (dt.date.fromisoformat(min(a for a, _ in seen.values())) + dt.timedelta(days=7)).isoformat()
        end = max(z for _, z in seen.values())
        for sym, (a, z) in seen.items():
            if not (a > start or z < end):
                continue
            bars = store.read_bars(store.raw_path(root, sym))
            if z < end:
                ended[sym] = (bars[-1]["date"], bars[-1]["close"])
            if a > start:
                began[sym] = (bars[0]["date"], bars[0]["prev_close"])
    return ended, began


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="NSE symbol renames")
    f = ap.add_subparsers(dest="cmd", required=True).add_parser("find")
    f.add_argument("--store", action="append", required=True)
    a = ap.parse_args(argv)
    doc = load()
    ended, began = ended_and_began(a.store)
    rows = [r for r in candidates(ended, began, doc["tolerance_inr"]) if doc["accepted"].get(r["new"], {}).get("old") != r["old"]]
    for r in rows:
        print("RENAME TO REVIEW " + json.dumps(r))
    print(f"{len(ended)} symbols ended, {len(began)} began, {len(rows)} pair(s) without a reviewed row")
    return 0


if __name__ == "__main__":
    if str(ENGINE) not in sys.path:
        sys.path.insert(0, str(ENGINE))
    sys.exit(main())
