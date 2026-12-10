"""Reviewed NSE symbol renames and the stitch of the old symbol's history (batch 6, step 6.1; audit DATA-02).

A renamed company keeps trading under a new symbol; NSE's MCP answers the OLD symbol with the bars before the
rename and the NEW symbol only from the rename date. Without a stitch the store holds only the post-rename
history (ICICILIFE from 2026-10-23, LTM from 2026-02-27, ETERNAL from 2025-04-09) and the rank model, the
algo engine and the backtest treat the stock as newly listed.

`engine/config/symbol_renames.json` lists reviewed rows. A row is ACCEPTED only when both checks hold:
  1. consecutive sessions: no NSE trading day lies between `last_old_session` and `first_new_session`
     (weekends and the holidays of engine/config/nse_holidays.json skipped; a weekday in a year that file does
     not cover cannot be proven a holiday, so such a gap REJECTS the row - fail closed);
  2. price continuity: `new_first_prev_close` equals `old_last_close` within `tolerance_inr`.
`stitch()` checks the same two facts again on the bars actually fetched, so a wrong or stale config row can
never join two different stocks. The old bars are stored under the new symbol unchanged (raw prices); the
manifest records `stitched_from`. Design choices: PROJECT_MASTER section 10.5 (batch 6).
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
RENAMES_FILE = ENGINE / "config" / "symbol_renames.json"
HOLIDAYS_FILE = ENGINE / "config" / "nse_holidays.json"
REQUIRED = ("new", "old", "last_old_session", "first_new_session", "old_last_close", "new_first_prev_close")


def load_holidays(path: Path = HOLIDAYS_FILE) -> tuple[set[str], set[int]]:
    """-> (holiday dates, years the file covers). Missing file -> (empty, empty): nothing can be proven."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set(), set()
    years = doc.get("years") or {}
    return ({h["date"] for y in years.values() for h in y if h.get("date")},
            {int(y) for y in years if str(y).isdigit()})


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
