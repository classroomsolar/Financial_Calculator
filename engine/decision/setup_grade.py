"""Setup grade of each BUY (plan item DH-4; gap G167; Jay's addition S17, register D85). Stdlib only, pure.

Five fixed checks, each PASS / WEAK / MISSING, registered here before any use (D85) and never tuned after:
  (1) trend       trend clean - the G147 monthly trend state (research/trend_filter) is not LONG_DOWNTREND AND the
                  close is above its 200-day simple average (case_against.price_stats `trend`, after a series cut)
  (2) sector      sector aligned - todays_list.buy[].sector_trend.state: UP / FLAT = PASS, FALLING = WEAK,
                  SHORT_HISTORY / NO_DATA (or no tag) = MISSING (DH-3, G166)
  (3) stretch     not stretched - case-against check 3 STRETCHED did not apply
  (4) results     no results / board meeting on the day of the close or within 5 sessions after it - case-against check 2 RESULTS_SOON did not apply
  (5) volatility  volatility not in the universe's top fifth - case-against check 4 HIGH_VOLATILITY did not apply
The grade reads each check's OWN result (case_against_detail()['applied'] and ['skipped'] - applied / clear /
skipped with its reason), never the two-line display list. A skipped check is MISSING; MISSING is never a PASS.

  A+ = all five PASS; B = exactly one WEAK or MISSING; two or more = WATCH ("WATCH, no quantity" - D85 choice 2).
  INCOMPLETE = a check is MISSING because its source is down for the WHOLE list (outages: the sector trends not worked
  out or no sector with a usable trend, the case-against context faulted, no results-events record, no price
  statistics, no universe ATR cut-off): every pick then shows "INCOMPLETE - <check> data missing" instead of a grade,
  so an outage never turns the list into WATCH by itself (D85 choice 2).
The hard rules (regime, red flags, rank) are not grade checks: they already block a BUY. Since BL-2 (D196) the points
behind checks (2) to (5) take the Buy away by themselves; a stock they took off the list is still graded, because the
paper portfolio does not follow that stricter rule and its BUY order carries the grade (D198 (7)).

DISPLAY / INFORMATION ONLY (D85 paper-first): the grade never removes, reorders or resizes a BUY row, never changes a
count, label or a paper-ledger order. The ticket halving of a B quantity (and no quantity for WATCH) exists only behind
`setup_grade.halve_b_on_tickets` in engine/config/model.json, OFF; it is proposed for adoption only at 60+ closed trades
per grade (the activation bar of engine/config/algo.json) AND Jay's yes (D85 choice 1).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

CHECKS = ("trend", "sector", "stretch", "results", "volatility")
CHECK_NO = {"trend": 1, "sector": 2, "stretch": 3, "results": 4, "volatility": 5}
CHECK_NAME = {"trend": "trend", "sector": "sector", "stretch": "stretch", "results": "results date",
              "volatility": "volatility"}
# case-against code of the three checks the grade reads from it (engine/decision/case_against.py)
CA_CODE = {"stretch": "STRETCHED", "results": "RESULTS_SOON", "volatility": "HIGH_VOLATILITY"}
GRADES = ("A+", "B", "WATCH", "INCOMPLETE")
STATES = ("PASS", "WEAK", "MISSING")
SECTOR_PASS, SECTOR_WEAK, SECTOR_MISSING = ("UP", "FLAT"), ("FALLING",), ("SHORT_HISTORY", "NO_DATA")
# Fixed settings (D85: registered before use, never tuned after)
SETTINGS = {"weak_for_watch": 2,                  # two or more WEAK / MISSING -> WATCH (D85 choice 2)
            "show_min_closed_trades_per_grade": 30,   # the scorecard shows a grade from 30 closed trades (D85 choice 1)
            "adopt_min_closed_trades_per_grade": 60}  # halving proposed only at 60+ per grade (algo.json activation)
MODEL_FILE = Path(__file__).resolve().parents[1] / "config" / "model.json"
RULE = ("Setup grade (G167, Jay's addition S17, D85): five fixed checks per BUY, each PASS / WEAK / MISSING - (1) trend "
        "clean: the monthly trend is not a long downtrend and the close is above its 200-day average; (2) sector "
        "aligned: the sector trend is UP or FLAT (FALLING = weak; short history or no data = missing); (3) not "
        "stretched (case-against check 3); (4) no results or board meeting on the day of the close or within 5 sessions after it (check 2); (5) volatility "
        "not in the universe's top fifth (check 4). A+ = all pass; B = exactly one weak or missing; two or more = "
        "WATCH. A check missing because its source is down for the whole list gives INCOMPLETE on every pick, never "
        "WATCH. Information only: the grade never removes, reorders or resizes a BUY and never changes the paper "
        "ledger. Halving a B quantity on a ticket (and no quantity for WATCH) waits for 60+ closed trades per grade "
        "and Jay's yes (switch setup_grade.halve_b_on_tickets, OFF).")
FAULT_TEXT = "INCOMPLETE - the grade could not be worked out for this row (fault); the BUY row is unchanged"


def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


# ---------------------------------------------------------------- the switch (published, never typed in the site)
def load_config(path=None) -> dict:
    """engine/config/model.json `setup_grade` -> the block latest.json publishes as todays_list.setup_grade_config.
    The switch is ON only when the file says exactly true; a missing / unreadable block -> OFF (fail safe)."""
    src = "engine/config/model.json setup_grade (D85 choice 1)"
    try:
        m = json.loads(Path(path or MODEL_FILE).read_text(encoding="utf-8"))
        b = m.get("setup_grade") if isinstance(m, dict) else None
        on = isinstance(b, dict) and b.get("halve_b_on_tickets") is True
        note = (b or {}).get("note") if isinstance(b, dict) else None
    except (OSError, ValueError):
        on, note, src = False, None, src + " - not readable, switch OFF"
    return {"halve_b_on_tickets": on,
            "show_min_closed_trades_per_grade": SETTINGS["show_min_closed_trades_per_grade"],
            "adopt_min_closed_trades_per_grade": SETTINGS["adopt_min_closed_trades_per_grade"],
            "source": src,
            "note": note or ("OFF: a B grade halves the risk-sized ticket quantity (and WATCH gives none) only after "
                             "60+ closed trades per grade and Jay's yes (D85 choice 1).")}


# ---------------------------------------------------------------- list-wide outages (D85 choice 2)
def outages(*, ctx: dict | None, sector_trends: dict | None, ctx_fault: bool = False) -> dict:
    """{check: reason} for every check whose source is down for the WHOLE list in this run. ctx = the case-against
    context (None when it faulted - ctx_fault True - or was not built)."""
    out = {}
    if sector_trends is None:
        out["sector"] = "the sector trends were not worked out in this run"
    else:
        views = list((sector_trends.get("sectors") or {}).values()) + list((sector_trends.get("groups") or {}).values())
        if not any(isinstance(v, dict) and v.get("state") in SECTOR_PASS + SECTOR_WEAK for v in views):
            out["sector"] = "no sector has a trend on the signal close (every sector index short or not in the store)"
    if ctx is None:
        why = ("the case-against step faulted before any BUY row was checked" if ctx_fault
               else "the case against was not worked out in this run")
        for k in ("stretch", "results", "volatility", "trend"):
            out[k] = why
        return out
    st = ctx.get("stats")
    if not isinstance(st, dict):
        for k in ("trend", "stretch", "volatility"):
            out[k] = "the store's price statistics were not passed to the list in this run"
    elif _num(st.get("atr_cut_pct")) is None:
        out["volatility"] = str(st.get("atr_reason") or "no universe ATR cut-off")
    if ctx.get("events") is None:
        out["results"] = str(ctx.get("events_note") or "no dated results / board-meeting record in this run")
    elif ctx.get("events_note"):
        out["results"] = str(ctx["events_note"])
    elif not isinstance(ctx.get("next_sessions"), list) or len(ctx["next_sessions"]) < 5:
        out["results"] = "the next 5 NSE sessions are not known (holiday list missing)"
    return out


# ---------------------------------------------------------------- per check
def trend_check(stat) -> dict:
    """Check (1) from case_against.price_stats symbols[sym]['trend'] (None / {skip} -> MISSING)."""
    if not isinstance(stat, dict):
        return {"state": "MISSING", "reason": "no trend statistics for this stock in this run"}
    if stat.get("skip"):
        return {"state": "MISSING", "reason": str(stat["skip"])}
    ts, c, a = stat.get("state"), _num(stat.get("close")), _num(stat.get("sma200"))
    if ts not in ("NEAR_HIGH", "NEUTRAL", "LONG_DOWNTREND") or c is None or a is None:
        return {"state": "MISSING", "reason": "the trend numbers are incomplete"}
    weak = ts == "LONG_DOWNTREND" or round(c, 2) <= round(a, 2)
    return {"state": "WEAK" if weak else "PASS", "trend_state": ts, "close": round(c, 2), "sma200": round(a, 2)}


def sector_check(st) -> dict:
    """Check (2) from the row's own todays_list.buy[].sector_trend (DH-3)."""
    if not isinstance(st, dict) or not isinstance(st.get("state"), str):
        return {"state": "MISSING", "reason": "no sector trend on this row"}
    s = st["state"]
    if s in SECTOR_PASS:
        return {"state": "PASS", "sector_state": s}
    if s in SECTOR_WEAK:
        return {"state": "WEAK", "sector_state": s}
    return {"state": "MISSING", "sector_state": s, "reason": str(st.get("reason") or s)}


def ca_check(key: str, ca: dict | None, numbers: dict | None = None) -> dict:
    """Checks (3) (4) (5) from the case against's own result: ca = {applied: [codes], skipped: [{code, reason}]}
    (case_against_detail of the row) or None (not worked out for this row -> MISSING)."""
    code = CA_CODE[key]
    if not isinstance(ca, dict):
        return {"state": "MISSING", "reason": "the case against was not worked out for this row"}
    sk = [x for x in ca.get("skipped") or [] if isinstance(x, dict) and x.get("code") == code]
    out = {k: v for k, v in (numbers or {}).items() if v is not None}
    if code in (ca.get("applied") or []):
        return {"state": "WEAK", **out}
    if sk:
        return {"state": "MISSING", "reason": str(sk[0].get("reason") or "skipped")}
    return {"state": "PASS", **out}


def numbers_of(sym, ctx: dict | None) -> dict:
    """The published numbers the validator re-derives checks (1) (3) (5) from: {stretch: {pct, p95}, volatility:
    {pct, cut}} from the case-against price statistics (empty when not available)."""
    st = (ctx or {}).get("stats")
    if not isinstance(st, dict):
        return {}
    s = ((st.get("symbols") or {}).get(sym) or {})
    out = {}
    sr = s.get("stretch") if isinstance(s.get("stretch"), dict) else {}
    if _num(sr.get("pct")) is not None and _num(sr.get("p95")) is not None:
        out["stretch"] = {"pct": sr["pct"], "p95": sr["p95"]}
    at = s.get("atr") if isinstance(s.get("atr"), dict) else {}
    if _num(at.get("pct")) is not None and _num(st.get("atr_cut_pct")) is not None:
        out["volatility"] = {"pct": at["pct"], "cut": st["atr_cut_pct"]}
    return out


def inputs(row: dict, ca_detail: dict | None, ctx: dict | None, outage: dict) -> dict:
    """The `checks` argument of grade() for one BUY row."""
    sym = row.get("symbol")
    st = (ctx or {}).get("stats")
    trend = (((st.get("symbols") or {}).get(sym) or {}).get("trend")) if isinstance(st, dict) else None
    return {"trend": trend, "case_against": ca_detail, "numbers": numbers_of(sym, ctx), "outages": dict(outage)}


# ---------------------------------------------------------------- the grade
def grade_of(states: dict, incomplete: list) -> str:
    """THE grade rule (used by grade() and by the validator's re-derivation)."""
    if incomplete:
        return "INCOMPLETE"
    n = sum(1 for k in CHECKS if states.get(k) != "PASS")
    return "A+" if n == 0 else ("B" if n < SETTINGS["weak_for_watch"] else "WATCH")


def grade(row: dict, checks: dict) -> dict:
    """-> {grade, checks {key: {check, state, reason?, numbers}}, weak [keys], missing [keys], incomplete [keys], text,
    basis, display_only}. row = the BUY row (its sector_trend); checks = inputs()."""
    nums = checks.get("numbers") or {}
    ca = checks.get("case_against")
    res = {"trend": trend_check(checks.get("trend")), "sector": sector_check(row.get("sector_trend")),
           "stretch": ca_check("stretch", ca, nums.get("stretch")),
           "results": ca_check("results", ca),
           "volatility": ca_check("volatility", ca, nums.get("volatility"))}
    out_ = checks.get("outages") or {}
    for k in CHECKS:
        res[k] = {"check": CHECK_NO[k], **res[k]}
        if res[k]["state"] == "MISSING" and k in out_:
            res[k]["outage"] = True
            res[k]["reason"] = str(out_[k])
    weak = [k for k in CHECKS if res[k]["state"] == "WEAK"]
    missing = [k for k in CHECKS if res[k]["state"] == "MISSING"]
    incomplete = [k for k in missing if res[k].get("outage")]
    g = grade_of({k: res[k]["state"] for k in CHECKS}, incomplete)
    return {"grade": g, "checks": res, "weak": weak, "missing": missing, "incomplete": incomplete,
            "text": text_of(g, weak, missing, incomplete), "display_only": True,
            "basis": "five fixed checks (G167, D85); information only - never changes the BUY row or the paper ledger"}


def text_of(g: str, weak: list, missing: list, incomplete: list) -> str:
    nm = lambda ks: ", ".join(CHECK_NAME[k] for k in ks)
    if g == "INCOMPLETE":
        return f"INCOMPLETE - {nm(incomplete)} data missing"
    if g == "A+":
        return "A+ - all five checks pass"
    parts = ([f"weak: {nm(weak)}"] if weak else []) + ([f"missing: {nm(missing)}"] if missing else [])
    if g == "B":
        return "B - one check not passing (" + "; ".join(parts) + ")"
    return (f"WATCH - {len(weak) + len(missing)} checks not passing (" + "; ".join(parts) + "); D85 'WATCH, no "
            "quantity' applies to tickets only once the halving switch is adopted")


def fault(reason: str) -> dict:
    """A row whose grading faulted: INCOMPLETE with the reason (the run never stops; the row is unchanged)."""
    return {"grade": "INCOMPLETE", "fault": True, "reason": str(reason)[:120], "checks": {}, "weak": [],
            "missing": [], "incomplete": ["fault"], "text": FAULT_TEXT, "display_only": True,
            "basis": "five fixed checks (G167, D85); information only - never changes the BUY row or the paper ledger"}


# ---------------------------------------------------------------- ticket quantity (mirror of wealth_core.js)
def ticket_quantity(quantity, grade_letter, halve_on: bool) -> dict:
    """Python mirror of wealth_core.js riskQuantity's grade step (vectors risk_sizing b_grade_*): switch OFF -> the
    quantity unchanged (the grade is information); ON: B -> floor(q / 2) once; WATCH -> no quantity; A+ / INCOMPLETE /
    unknown -> unchanged (an outage never changes a quantity by itself)."""
    q = quantity if isinstance(quantity, int) and not isinstance(quantity, bool) else None
    if q is None:
        return {"quantity": None, "grade_effect": "NONE"}
    if not halve_on:
        return {"quantity": q, "grade_effect": "INFO_ONLY" if grade_letter in GRADES else "NONE"}
    if grade_letter == "B":
        return {"quantity": q // 2, "grade_effect": "HALVED", "quantity_before_grade": q}
    if grade_letter == "WATCH":
        return {"quantity": None, "grade_effect": "WATCH_NO_QUANTITY", "quantity_before_grade": q}
    return {"quantity": q, "grade_effect": "NONE"}


# ---------------------------------------------------------------- the paper-ledger tag and the live split
def ledger_tag(g: dict | None) -> dict | None:
    """The small tag an ORDER / FILL of a BUY carries in ledger.jsonl (additive field `setup_grade`)."""
    if not isinstance(g, dict) or g.get("grade") not in GRADES:
        return None
    return {"grade": g["grade"], "weak": list(g.get("weak") or []), "missing": list(g.get("missing") or []),
            "incomplete": list(g.get("incomplete") or [])}


def ledger_split(state: dict, *, min_trades: int | None = None) -> dict:
    """Closed round trips of the MODEL paper ledger per grade, after all costs (ledger.replay state: closed positions
    carry the FILL's setup_grade tag). Net return = (sale proceeds - sale charges) / (invested + buy charges) - 1 over
    every sale of the lot. Rows without a tag (fills before DH-4) count as UNGRADED."""
    need = int(min_trades or SETTINGS["show_min_closed_trades_per_grade"])
    by_lot: dict = {}
    for r in state.get("realised") or []:
        by_lot.setdefault((r["symbol"], r["buy_date"]), []).append(r)
    rows = {g: [] for g in GRADES + ("UNGRADED",)}
    for p in state.get("closed") or []:
        tag = p.get("setup_grade") if isinstance(p.get("setup_grade"), dict) else {}
        g = tag.get("grade") if tag.get("grade") in GRADES else "UNGRADED"
        sales = by_lot.get((p["symbol"], p["entry_date"])) or []
        paid = float(p["invested_inr"]) + float(p.get("buy_cost_inr") or 0.0)
        got = sum(float(s["value_inr"]) - float(s["cost_inr"]) for s in sales)
        if paid > 0 and sales:
            rows[g].append((got / paid - 1.0, got - paid))
    out = {}
    for g, xs in rows.items():
        n = len(xs)
        wins, losses = sum(b for _, b in xs if b > 0), -sum(b for _, b in xs if b < 0)
        out[g] = {"trades": n, "win_rate": round(sum(1 for a, _ in xs if a > 0) / n, 6) if n else None,
                  "avg_net_return_pct": round(100 * sum(a for a, _ in xs) / n, 6) if n else None,
                  "profit_factor": round(wins / losses, 6) if losses > 0 else None, "too_few_trades": n < need}
    return {"basis": "MODEL paper ledger closed lots, after all costs (pre-tax)", "min_trades_per_grade": need,
            "adopt_min_closed_trades_per_grade": SETTINGS["adopt_min_closed_trades_per_grade"], "grades": out}


def evidence_line(split: dict, *, show_min: int | None = None, adopt_min: int | None = None) -> dict:
    """The per-grade evidence bar of the scorecard split: 'too few trades' below 30, information only from 30, the
    halving proposal line only at 60+ closed trades in EVERY one of A+ and B (never adopted here)."""
    lo = int(show_min or SETTINGS["show_min_closed_trades_per_grade"])
    hi = int(adopt_min or SETTINGS["adopt_min_closed_trades_per_grade"])
    rows = {}
    for g in ("A+", "B", "WATCH"):
        n = int((split.get(g) or {}).get("trades") or 0)
        rows[g] = ("too few trades" if n < lo else "information only" if n < hi else "enough trades to propose")
    ready = all(int((split.get(g) or {}).get("trades") or 0) >= hi for g in ("A+", "B"))
    return {"per_grade": rows, "halving_line": (
        f"Halving B quantities on tickets can be proposed to Jay: A+ and B each have {hi}+ closed trades. Not adopted "
        "- the switch stays OFF until Jay says yes (D85 choice 1)." if ready else
        f"Halving B quantities on tickets is proposed only at {hi}+ closed trades per grade (A+ and B) and Jay's "
        "yes (D85 choice 1); not yet."), "proposal_ready": ready}
