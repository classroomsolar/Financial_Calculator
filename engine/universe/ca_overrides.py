"""Reviewed corporate-action overrides (batch 6C step 6.4; Sir's decision 9 of 10 Dec 2026; audit DATA-07).

NSE's MCP `get_corporate_actions` is the store's source for split/bonus factors (D15) and the store checks every
factor against the prices (store.check_factors). A few events are listed in a way that cannot be used as an
equity price factor. The first one: TVSMOTOR 2025-08-25 "Scheme Of Arrangement - Bonus Ncrps 4:1" is listed as
a BONUS with factor 0.2, but the bonus was of preference shares (NCRPS), not equity shares; the equity close went
3294.6 -> 3284.7, the price check contradicts the factor, and TVSMOTOR gets no adjusted series at all.

`engine/config/corporate_action_overrides.json` holds REVIEWED rows only (a human checked each against the
company's or NSE's own disclosure). Every row needs every field of REQUIRED (and `factor` per event type); a row
with a missing or bad field is ignored and reported (`rejected`), never guessed.

Event types:
  NOT_AN_EQUITY_ADJUSTMENT  drop NSE's SPLIT/BONUS factor on `ex_date` (the event did not change the equity
                            share count). Applied only when (1) NSE lists a SPLIT/BONUS on that date whose purpose
                            contains `nse_purpose`, and (2) the raw close moved less than `max_move` across the
                            ex-date (adjacent bars, within 7 days). `factor` must be 1.0.
  EQUITY_FACTOR             use `factor` (0 < factor, != 1) as the equity split/bonus factor on `ex_date` in place
                            of NSE's (or when NSE lists none). The store's own price check (check_factors) still
                            runs on it; a contradicted factor leaves the stock CORPORATE_ACTIONS_UNVERIFIED.
A row that does not apply (no matching NSE event, price check failed) changes nothing and is reported in the
manifest (`corporate_actions.overrides`). Demerger cost-of-acquisition ratios are NOT a row type yet: none was
read in a primary disclosure (PROJECT_MASTER 10.13, 6C-S7); a demerger keeps the fail-closed +-20-session
exclusion.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
OVERRIDES_FILE = ENGINE / "config" / "corporate_action_overrides.json"
REQUIRED = ("symbol", "event", "ex_date", "factor", "source_url", "checked_on", "reviewer_note")
EVENTS = ("NOT_AN_EQUITY_ADJUSTMENT", "EQUITY_FACTOR")
MAX_MOVE_DEFAULT = 0.12        # a NOT_AN_EQUITY_ADJUSTMENT date must not show an equity-sized price change
MAX_GAP_DAYS = 7


def _date(v) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(v))
    except (TypeError, ValueError):
        return None


def check_row(row: dict, today: dt.date | None = None) -> str | None:
    """None when the row is complete and well-formed, else the reason it is ignored."""
    if not isinstance(row, dict):
        return "row is not an object"
    missing = [k for k in REQUIRED if row.get(k) in (None, "")]
    if missing:
        return f"missing {', '.join(missing)}"
    if row["event"] not in EVENTS:
        return f"unknown event {row['event']!r} (allowed: {', '.join(EVENTS)})"
    if _date(row["ex_date"]) is None:
        return f"bad ex_date {row['ex_date']!r}"
    chk = _date(row["checked_on"])
    if chk is None:
        return f"bad checked_on {row['checked_on']!r}"
    if today is not None and chk > today:
        return f"checked_on {row['checked_on']} is in the future"
    if not str(row["source_url"]).startswith("https://"):
        return "source_url must be an https:// link to the company's or NSE's own disclosure"
    f = row["factor"]
    if isinstance(f, bool) or not isinstance(f, (int, float)) or not f > 0:
        return f"bad factor {f!r}"
    if row["event"] == "NOT_AN_EQUITY_ADJUSTMENT":
        if float(f) != 1.0:
            return "NOT_AN_EQUITY_ADJUSTMENT needs factor 1.0"
        if not str(row.get("nse_purpose") or "").strip():
            return "NOT_AN_EQUITY_ADJUSTMENT needs nse_purpose (the text NSE lists for the event)"
    if row["event"] == "EQUITY_FACTOR" and float(f) == 1.0:
        return "EQUITY_FACTOR with factor 1.0 changes nothing (use NOT_AN_EQUITY_ADJUSTMENT)"
    return None


def load(path: Path = OVERRIDES_FILE, today: dt.date | None = None) -> dict:
    """-> {"accepted": {symbol: [rows]}, "rejected": [{"row", "reason"}]}. A missing file -> nothing accepted.
    Two rows for the same symbol and ex_date reject both (no silent precedence)."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"accepted": {}, "rejected": []}
    rows = list(doc.get("rows") or []) if isinstance(doc, dict) else []
    keys = [(r.get("symbol"), r.get("ex_date")) for r in rows if isinstance(r, dict)]
    accepted: dict[str, list] = {}
    rejected = []
    for r in rows:
        why = check_row(r, today)
        if why is None and keys.count((r.get("symbol"), r.get("ex_date"))) > 1:
            why = "more than one row for this symbol and ex_date"
        if why:
            rejected.append({"row": r, "reason": why})
        else:
            accepted.setdefault(r["symbol"], []).append(r)
    return {"accepted": accepted, "rejected": rejected}


def _adjacent_move(raw: list[dict], ex: str) -> float | None:
    prev = next((b for b in reversed(raw) if b["date"] < ex), None)
    cur = next((b for b in raw if b["date"] >= ex), None)
    if not prev or not cur or not prev.get("close") or not cur.get("close"):
        return None
    if (dt.date.fromisoformat(cur["date"]) - dt.date.fromisoformat(prev["date"])).days > MAX_GAP_DAYS:
        return None
    return float(cur["close"]) / float(prev["close"])


def apply(sym: str, actions: list[dict], raw: list[dict], rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Apply the reviewed rows of one symbol to NSE's action list (input not modified).
    -> (effective actions, one report line per row: {"ex_date", "event", "status", "detail", "source_url"})."""
    eff = [dict(a) for a in actions]
    report = []
    for r in rows or []:
        ex = str(r["ex_date"])
        line = {"ex_date": ex, "event": r["event"], "source_url": r["source_url"], "checked_on": r["checked_on"]}
        nse = [a for a in eff if a.get("exDate") == ex and a.get("actionType") in ("SPLIT", "BONUS")]
        if raw and not (raw[0]["date"] < ex <= raw[-1]["date"]):
            report.append(dict(line, status="OUTSIDE_STORED_RANGE", detail="ex_date outside the stored bars"))
            continue
        if r["event"] == "NOT_AN_EQUITY_ADJUSTMENT":
            want = str(r["nse_purpose"]).strip().lower()
            hit = [a for a in nse if want in str(a.get("purpose") or "").lower()]
            if not hit:
                report.append(dict(line, status="NOT_APPLIED",
                                   detail=f"NSE lists no SPLIT/BONUS on {ex} with purpose containing {r['nse_purpose']!r}"))
                continue
            move = _adjacent_move(raw, ex)
            lim = float(r.get("max_move") or MAX_MOVE_DEFAULT)
            if move is None or abs(move - 1.0) > lim:
                report.append(dict(line, status="NOT_APPLIED",
                                   detail=f"price check failed: close move {None if move is None else round(move, 4)} "
                                          f"across {ex} (must be adjacent bars within {lim:.0%})"))
                continue
            for a in hit:
                a["actionType"] = "OTHER"
                a["override"] = f"NOT_AN_EQUITY_ADJUSTMENT (NSE factor {a.get('adjustmentFactor')} dropped)"
                a.pop("adjustmentFactor", None)
            report.append(dict(line, status="APPLIED",
                               detail=f"NSE factor dropped for {len(hit)} event(s); close move x{round(move, 4)}"))
        else:  # EQUITY_FACTOR
            for a in nse:
                a["actionType"] = "OTHER"
                a["override"] = f"EQUITY_FACTOR (NSE factor {a.get('adjustmentFactor')} replaced)"
                a.pop("adjustmentFactor", None)
            eff.append({"exDate": ex, "actionType": r.get("action_type") or "SPLIT",
                        "purpose": f"reviewed override: {r['reviewer_note'][:80]}",
                        "adjustmentFactor": float(r["factor"])})
            report.append(dict(line, status="APPLIED", detail=f"equity factor {r['factor']} used (price check follows)"))
    return eff, report
