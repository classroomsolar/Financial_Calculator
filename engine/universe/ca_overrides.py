"""Reviewed corporate-action overrides (batch 6C step 6.4; Jay's decision 9 of 10 Dec 2026; audit DATA-07).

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
  DEMERGER_PRICE_FACTOR     (G044, B2-3) the PRICE factor of a demerger = ex-date open / T-1 close (NSE: the
                            special pre-open price is the open of an F&O stock; a non-F&O stock uses its normal
                            open, ST7-1). Needs `t1_close` and `ex_open` (both read in NSE's bhavcopy) with
                            factor = ex_open / t1_close (0 < factor < 1). Applied only when the stored raw bars agree:
                            ex-date bar present, its prev_close equals the T-1 close, and open / T-1 close is within
                            0.5% of `factor`. The store then multiplies open, high, low and close (and prev_close)
                            of every bar before the ex-date by it - NEVER the volume (a demerger does not change the
                            share count; store.adjust, its own event path) - and writes 'DEMERGER_ADJUSTED <ex-date>'
                            in place of 'DEMERGER_UNADJUSTED <ex-date>', so the B1 fail-closed gate opens.
  DEMERGER_COST_SPLIT       (G044, Dec16) Jay's TAX cost-of-acquisition split of a demerger (the company's own
                            letter). Never used by the store or the engine: load() returns it apart (`cost_splits`)
                            for the browser cost helper only. status NOT_VERIFIED rows carry no ratio
                            (parent_cost_share null) until the primary letter is read; REVIEWED rows need
                            0 < parent_cost_share < 1 and an https source_url. No factor field.
A row that does not apply (no matching NSE event, price check failed) changes nothing and is reported in the
manifest (`corporate_actions.overrides`).
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
OVERRIDES_FILE = ENGINE / "config" / "corporate_action_overrides.json"
REQUIRED = ("symbol", "event", "ex_date", "factor", "source_url", "checked_on", "reviewer_note")
EVENTS = ("NOT_AN_EQUITY_ADJUSTMENT", "EQUITY_FACTOR", "DEMERGER_PRICE_FACTOR", "DEMERGER_COST_SPLIT")
PRICE_FACTOR_EVENTS = ("DEMERGER_PRICE_FACTOR",)    # scale prices only, never volume (store.adjust)
COST_SPLIT_REQUIRED = ("symbol", "event", "ex_date", "status", "checked_on", "reviewer_note")
COST_SPLIT_STATUS = ("NOT_VERIFIED", "REVIEWED")
PRICE_FACTOR_TOL = 0.005       # G044: the factor must match the stored ex-date open / T-1 close within 0.5%
MAX_MOVE_DEFAULT = 0.12        # a NOT_AN_EQUITY_ADJUSTMENT date must not show an equity-sized price change
MAX_GAP_DAYS = 7


def _date(v) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(v))
    except (TypeError, ValueError):
        return None


SERIES_REVIEW_FILE = ENGINE / "config" / "series_review.json"
UNEXPLAINED_MOVE = "UNEXPLAINED_MOVE"          # 07-2: store flag "UNEXPLAINED_MOVE <date>" (store.unexplained_moves)


def cleared_moves(path: Path = SERIES_REVIEW_FILE) -> set:
    """07-2: {(symbol, date)} of UNEXPLAINED_MOVE flags a reviewer CLEARED in series_review.json (a real fall or rise, no
    missing split or bonus). Only complete rows count; a missing or unreadable file clears nothing (fail closed)."""
    try:
        rows = json.loads(Path(path).read_text(encoding="utf-8")).get("rows") or []
    except (OSError, ValueError, AttributeError):
        return set()
    return {(r["symbol"], r["date"]) for r in rows if isinstance(r, dict) and r.get("flag") == UNEXPLAINED_MOVE
            and r.get("decision") == "CLEARED"
            and all(r.get(k) for k in ("symbol", "date", "reviewed_by", "reviewed_on", "evidence"))}


def check_row(row: dict, today: dt.date | None = None) -> str | None:
    """None when the row is complete and well-formed, else the reason it is ignored."""
    if not isinstance(row, dict):
        return "row is not an object"
    if row.get("event") == "DEMERGER_COST_SPLIT":
        return _check_cost_split(row, today)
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
    if row["event"] == "DEMERGER_PRICE_FACTOR":
        if not 0 < float(f) < 1:
            return "DEMERGER_PRICE_FACTOR needs a factor between 0 and 1 (a demerger lowers the price)"
        for k in ("t1_close", "ex_open"):
            v = row.get(k)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not v > 0:
                return f"DEMERGER_PRICE_FACTOR needs {k} (read in NSE's bhavcopy)"
        if abs(float(f) - float(row["ex_open"]) / float(row["t1_close"])) > 1e-6:
            return (f"factor {f} is not ex_open / t1_close = {row['ex_open']} / {row['t1_close']} "
                    f"= {float(row['ex_open']) / float(row['t1_close']):.6f}")
    return None


def _check_cost_split(row: dict, today: dt.date | None) -> str | None:
    """DEMERGER_COST_SPLIT (Dec16): a NOT_VERIFIED row holds no ratio; a REVIEWED row needs one and its source."""
    missing = [k for k in COST_SPLIT_REQUIRED if row.get(k) in (None, "")]
    if missing:
        return f"missing {', '.join(missing)}"
    if _date(row["ex_date"]) is None:
        return f"bad ex_date {row['ex_date']!r}"
    chk = _date(row["checked_on"])
    if chk is None or (today is not None and chk > today):
        return f"bad or future checked_on {row['checked_on']!r}"
    if row["status"] not in COST_SPLIT_STATUS:
        return f"unknown status {row['status']!r} (allowed: {', '.join(COST_SPLIT_STATUS)})"
    share = row.get("parent_cost_share")
    if row["status"] == "NOT_VERIFIED":
        return None if share is None else "a NOT_VERIFIED cost split carries no ratio (parent_cost_share null)"
    if isinstance(share, bool) or not isinstance(share, (int, float)) or not 0 < share < 1:
        return "a REVIEWED cost split needs 0 < parent_cost_share < 1"
    if not str(row.get("source_url") or "").startswith("https://"):
        return "a REVIEWED cost split needs an https:// source_url (the company's own letter)"
    return None


def load(path: Path = OVERRIDES_FILE, today: dt.date | None = None) -> dict:
    """-> {"accepted": {symbol: [rows]}, "rejected": [{"row", "reason"}], "cost_splits": {symbol: [rows]}}.
    A missing file -> nothing accepted. Two price rows for the same symbol and ex_date reject both (no silent
    precedence); a DEMERGER_COST_SPLIT row is keyed apart (it never reaches the store)."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"accepted": {}, "rejected": [], "cost_splits": {}}
    rows = list(doc.get("rows") or []) if isinstance(doc, dict) else []
    keys = [(r.get("symbol"), r.get("ex_date"), r.get("event") == "DEMERGER_COST_SPLIT")
            for r in rows if isinstance(r, dict)]
    accepted: dict[str, list] = {}
    splits: dict[str, list] = {}
    rejected = []
    for r in rows:
        why = check_row(r, today)
        if why is None and keys.count((r.get("symbol"), r.get("ex_date"), r.get("event") == "DEMERGER_COST_SPLIT")) > 1:
            why = "more than one row for this symbol and ex_date"
        if why:
            rejected.append({"row": r, "reason": why})
        elif r["event"] == "DEMERGER_COST_SPLIT":
            splits.setdefault(r["symbol"], []).append(r)
        else:
            accepted.setdefault(r["symbol"], []).append(r)
    return {"accepted": accepted, "rejected": rejected, "cost_splits": splits}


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
    -> (effective actions, one report line per row: {"ex_date", "event", "status", "detail", "source_url"}).
    A DEMERGER_PRICE_FACTOR row does not touch the action list: an APPLIED line carries its `factor`, and the
    caller passes it to store.adjust as a price-only event (backfill._adjusted)."""
    eff = [dict(a) for a in actions]
    report = []
    for r in rows or []:
        if r.get("event") == "DEMERGER_COST_SPLIT":
            continue                                  # tax cost basis only: never a store adjustment
        ex = str(r["ex_date"])
        line = {"ex_date": ex, "event": r["event"], "source_url": r["source_url"], "checked_on": r["checked_on"]}
        nse = [a for a in eff if a.get("exDate") == ex and a.get("actionType") in ("SPLIT", "BONUS")]
        if raw and not (raw[0]["date"] < ex <= raw[-1]["date"]):
            report.append(dict(line, status="OUTSIDE_STORED_RANGE", detail="ex_date outside the stored bars"))
            continue
        if r["event"] == "DEMERGER_PRICE_FACTOR":
            report.append(dict(line, **_price_factor_check(raw, ex, float(r["factor"]))))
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


def _price_factor_check(raw: list[dict], ex: str, factor: float) -> dict:
    """G044: the stored raw bars must show the factor - a bar ON the ex-date whose prev_close equals the T-1 close
    (adjacent, no lost session) and open / T-1 close within PRICE_FACTOR_TOL of `factor`. -> report fields."""
    prev = next((b for b in reversed(raw) if b["date"] < ex), None)
    cur = next((b for b in raw if b["date"] >= ex), None)
    if not prev or not cur or cur["date"] != ex or not prev.get("close") or not cur.get("open"):
        return {"status": "NOT_APPLIED", "detail": f"no stored bar on {ex} with the bar before it"}
    pc = cur.get("prev_close")
    if pc is None or abs(float(pc) - float(prev["close"])) > 0.005:
        return {"status": "NOT_APPLIED", "detail": f"{ex} prev_close {pc} is not the stored T-1 close {prev['close']}"}
    seen = float(cur["open"]) / float(prev["close"])
    if abs(factor / seen - 1.0) > PRICE_FACTOR_TOL:
        return {"status": "NOT_APPLIED",
                "detail": f"price check failed: open {cur['open']} / T-1 close {prev['close']} = {seen:.6f}, factor "
                          f"{factor} is more than {PRICE_FACTOR_TOL:.1%} away"}
    return {"status": "APPLIED", "factor": factor,
            "detail": f"price factor {factor} matches open {cur['open']} / T-1 close {prev['close']} = {seen:.6f} "
                      f"(within {PRICE_FACTOR_TOL:.1%}); prices before {ex} x {factor}, volume unchanged"}
