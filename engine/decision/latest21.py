"""latest.json schema 2.1 (website/data/contract_latest_2_1.json): pieces the pipeline assembles.

* tax_constants: every key the website reads, resolved for the data date from engine/config/costs_tax.json
  (value, effective_from, status, source; valid_until + expired when the entry has an end date) - the website
  never types a rate (same keys and rule as website/tests/make_sample_data.py tax_constants_for, checked by a
  test).
* sell_rules: D21-D22 parameters from engine/config/model.json, so the browser applies the same rules.
* market_outlook_reason(): the reason written next to a null market_outlook (the key is always present).
* sanitize(): newspaper-derived text is public; a PAN-like code, e-mail or long digit run is replaced
  before publishing, so one odd summary can never make the validator refuse the whole file.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date as _date, timedelta as _timedelta
from pathlib import Path

from decision import order_size

TAX_KEYS = {
    "trading_costs_equity_delivery_nse": [
        "brokerage_rate", "brokerage_min_inr", "brokerage_max_inr", "stt_buy_rate", "stt_sell_rate", "exchange_txn_rate", "sebi_fee_rate",
        "stamp_duty_buy_rate", "gst_rate", "dp_charge_per_scrip_sell_inr", "slippage_rate_assumption",
        "nse_tick_size"],
    "capital_gains_listed_equity_and_equity_mf": [
        "long_term_if_held_more_than_months", "stcg_rate", "ltcg_rate", "ltcg_annual_exemption_inr",
        "health_education_cess", "surcharge_cap_on_these_gains", "rebate_87a_applies_to_special_rate_gains",
        "loss_carry_forward_years", "ltcg_grandfathering_acquired_before"],
    "other_instruments": ["ppf_rate", "fd_tds_threshold_inr", "stt_equity_fund_redemption_rate"],
}
# DH-2b (G150): keys copied only when costs_tax.json has them (an older file, e.g. the tests' frozen 11 Dec 2026 copy,
# has no tick table: the key is then absent from latest.json and the website says 'tick size not loaded').
OPTIONAL_TAX_KEYS = frozenset({"nse_tick_size", "ltcg_grandfathering_acquired_before",
                               "stt_equity_fund_redemption_rate",    # RN-6 (G077): absent in older files
                               "brokerage_min_inr", "brokerage_max_inr"})   # P4-3 (D249): a plain rate without them
ORDER_DAY_TAX_KEYS = frozenset({"nse_tick_size"})   # resolved on the order day (DH-2b I2); the rest on the data day
# G263 (D139 MB-1 note): keys published with ALL their dated periods (tax_constants.dated_periods), so the browser prices
# an old buy or sell at the periods in force on its trade date. The IPFT contribution and the exchange charge are one
# pair: since 1 Mar 2026 the exchange entry already holds the IPFT (NSE/FA/73061), so the old IPFT is right only beside
# the old exchange rate. The other charges are still resolved for the data day (dated periods for them = a possible
# follow-up). A costs file without every key here -> no block (the browser keeps the behaviour before G263).
DATED_TAX_KEYS = {"trading_costs_equity_delivery_nse": ["exchange_txn_rate", "ipft_contribution_rate"]}
SELL_RULE_KEYS = ("hold_rank", "buy_top_n", "stop_loss_from_entry_pct", "stop_loss_from_high_pct",
                  "trim_above_weight_pct", "trim_to_weight_pct", "ltcg_delay_rank_band", "ltcg_delay_days",
                  "positions", "position_weight_pct", "sector_cap_pct", "source")
TRI_NOT_AVAILABLE = ("The NSE MCP endpoint has no Nifty 50 TRI; the engine needs the official Nifty 50 TRI file "
                     "(niftyindices) before it can compare the model with a Nifty 50 index fund after costs and tax.")
BENCHMARKS_REL = "engine/config/benchmarks"
TRI_INDEX = "NIFTY 50"
TRI_MAX_SESSIONS_BEHIND = 7          # DATA-11: older than this many sessions = say so (benchmarks-weekly is late)

_REDACT = [re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"), re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
           # audit 08-5: closed by "not a digit and not a decimal part", so a full stop ends the number, it does not
           # hide it (the validator's PATTERNS use the same ends)
           re.compile(r"(?<!\d)(?<!\d\.)\d{9,}(?!\d|\.\d)"), re.compile(r"\bIN\d{14}\b"),
           # audit 9 Dec 2026: the validator's added value patterns (PAN in any letter case, a spaced mobile
           # number, a spaced 12-digit Aadhaar-style number) are redacted here too, in the same words
           re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{5}[0-9]{4}[A-Za-z](?![A-Za-z0-9])"),
           re.compile(r"(?<!\d)(?<!\d\.)(?:(?:\+91|91|0)[\s-]?[6-9]\d{4}[\s-]\d{5}|[6-9]\d{4}\s\d{5})(?!\d|\.\d)"),
           re.compile(r"(?<!\d)(?<!\d\.)(?!(?:(?:19|20)\d\d[\s-]?){3}(?!\d|\.\d))"
                      r"(?!(?:\d{3}[05]-){2}\d{3}[05](?!\d))\d{4}[\s-]\d{4}[\s-]\d{4}(?!\d|\.\d)"),
           # audit 02-8: a hyphenated mobile number next to a phone word, a UPI id, a sentence about an own holding
           re.compile(r"(?i)\b(?:call|phone|mobile|mob|tel|whatsapp|contact|sms)\b[^\d]{0,20}"
                      r"(?!\d{3}[05]0-\d{3}[05]0)[6-9]\d{4}-\d{5}(?!\d|\.\d)"),
           re.compile(r"(?i)[a-z0-9][\w.-]{2,}@(?:ok[a-z]{3,8}|ybl|ibl|axl|apl|yapl|upi|paytm|pt[a-z]{2,6}|sbi|icici|"
                      r"kotak|fam|waaxis|wahdfcbank|waicici|wasbi|[a-z]*bank)\b(?!\.\w)"),
           re.compile(r"(?i)\b(?:you|i|we|jay)\s+(?:hold|held|own|owned|bought|have)\s+[\d,]+\s+(?:shares?|units?)\b"
                      r"|\bportfolio value\s*(?:is|of|:)?\s*(?:rs\b|inr\b|\u20b9)")]


def tax_constants_for(day: str, costs: dict, order_day: str | None = None) -> dict:
    """DH-2b (I2, lead review): nse_tick_size is resolved on order_day (the next NSE session, the day an order from
    this list is placed - the same table the BUY rows' nse_tick used) and then carries its own resolved_for; every
    other key, and nse_tick_size without order_day, on `day`."""
    values = {}
    for section, keys in TAX_KEYS.items():
        for key in keys:
            kday = order_day if (order_day and key in ORDER_DAY_TAX_KEYS) else day
            if key in OPTIONAL_TAX_KEYS and not any(e["effective_from"] <= kday for e in (costs.get(section) or {}).get(key) or []):
                continue      # optional: absent when the file has no entry in force on day (never the earliest)
            entries = sorted(costs[section][key], key=lambda e: e["effective_from"])
            chosen = [e for e in entries if e["effective_from"] <= kday] or entries[:1]
            e = chosen[-1]
            values[key] = {"value": e["value"], "effective_from": e["effective_from"],
                           "status": e.get("status"), "source": e.get("source")}
            # CODE-15 (audit 9 Dec 2026) + batch O (O.4): an entry with an end date says so, and says when it has run
            # out - valid_until (the source's own end) or review_by (judgement date); expired = resolved_for after it,
            # the same test as costs_tax.rate_on. The value is still the last known one, never a guess; the website
            # blocks an expired value (wealth_core.js tcv -> null).
            for end_key in ("valid_until", "review_by"):
                if e.get(end_key):
                    values[key][end_key] = e[end_key]
            if kday != day:
                values[key]["resolved_for"] = kday
            ends = [e[k] for k in ("valid_until", "review_by") if e.get(k)]
            if ends:
                values[key]["expired"] = kday > min(ends)
    sm = costs.get("section_map_1961_to_2025", {})
    out = {"source_file": "engine/config/costs_tax.json", "reviewed_on": costs.get("_reviewed_on"),
           "resolved_for": day, "values": values,
           "section_map": {k: v for k, v in sm.items() if not k.startswith("_")},
           "section_map_status": sm.get("_status")}
    dated = dated_periods_for(costs)
    if dated:
        out["dated_periods"] = dated
    return out


def dated_periods_for(costs: dict) -> dict:
    """G263: every dated period of the DATED_TAX_KEYS, copied from costs_tax.json (never a typed number): value,
    effective_from, effective_to (the day before the next period's effective_from; null for the last), status, source,
    and valid_until / review_by / verified_until when the entry has them. The browser picks the period covering a trade
    date by the same rule as costs_tax.rate_on (the latest effective_from on or before it; a date before the first
    period, or after the period's verified_until, is flagged approximate; past valid_until / review_by it is expired).
    Independent of the data day. {} when any key is missing from the file."""
    out = {}
    for section, keys in DATED_TAX_KEYS.items():
        for key in keys:
            entries = sorted((costs.get(section) or {}).get(key) or [], key=lambda e: e["effective_from"])
            if not entries:
                return {}                    # the pair is incomplete: no block at all
            periods = []
            for i, e in enumerate(entries):
                nxt = entries[i + 1]["effective_from"] if i + 1 < len(entries) else None
                p = {"value": e["value"], "effective_from": e["effective_from"],
                     "effective_to": (_date.fromisoformat(nxt) - _timedelta(days=1)).isoformat() if nxt else None,
                     "status": e.get("status"), "source": e.get("source")}
                for end_key in ("valid_until", "review_by", "verified_until"):
                    if e.get(end_key):
                        p[end_key] = e[end_key]
                periods.append(p)
            out[key] = periods
    return out


def sell_rules(model: dict) -> dict:
    sr = model["sell_rules"]
    out = {k: sr[k] for k in SELL_RULE_KEYS if k in sr}
    # G035 (SW-3 tail): the D22e goal is published so the browser's "Review this profit" prompt uses the engine's
    # number (model.json profit_review.goal_daily_pct), never one typed in the page; absent -> the page says so.
    goal = (model.get("profit_review") or {}).get("goal_daily_pct")
    if isinstance(goal, (int, float)) and not isinstance(goal, bool) and goal > 0:
        out["profit_review_goal_daily_pct"] = goal
    # audit 1 (P10-6): the smallest order (D139 (4)), so the page trims no holding by a few shares that the engine would leave alone
    if "min_order_value_inr" in model:
        out["min_order_value_inr"] = order_size.min_order_inr(model)
    return out


def benchmark_tri(folder, asof: str | None = None) -> dict:
    """The committed NIFTY 50 TRI file, found through engine/config/benchmarks/manifest.json (audit 9 Dec 2026,
    DATA-11: run_daily looked for engine/inputs/nifty50_tri.csv, which never existed, so the Performance block
    always said "TRI file missing").

    -> {"status": "ok" | "missing" | "failed", "error", "file", "index", "first_date", "last_date", "rows",
        "retrieved_at_ist", "source"}. ok = the manifest names a total-return file for NIFTY 50, the file is there
    and its sha256 is the manifest's (a file that does not match its manifest is not used). Nothing is fetched."""
    out = {"status": "missing", "error": None, "file": None, "index": TRI_INDEX + " TRI", "first_date": None,
           "last_date": None, "rows": None, "retrieved_at_ist": None, "source": None}
    if folder is None:
        out["error"] = "no benchmarks folder given"
        return out
    folder = Path(folder)
    mf = folder / "manifest.json"
    if not mf.exists():
        out["error"] = f"{BENCHMARKS_REL}/manifest.json not found"
        return out
    try:
        man = json.loads(mf.read_text(encoding="utf-8"))
        files = man.get("files") if isinstance(man, dict) else None
        name, e = next(((n, f) for n, f in sorted((files or {}).items())
                        if isinstance(f, dict) and str(f.get("index_name", "")).upper() == TRI_INDEX
                        and "total return" in str(f.get("kind", "")).lower()
                        and f.get("history") != "long"), (None, None))   # G179: never the frozen long file
        if name is None:
            out["error"] = f"the manifest lists no total-return file for {TRI_INDEX}"
            return out
        out.update(file=f"{BENCHMARKS_REL}/{name}", source=man.get("source"),
                   retrieved_at_ist=e.get("retrieved_at_ist") or man.get("retrieved_at_ist"))
        path = folder / name
        if Path(name).name != name or not path.exists():
            out["error"] = f"{name} is named in the manifest but is not in {BENCHMARKS_REL}/"
            return out
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != e.get("sha256"):
            out.update(status="failed", error=f"{name} does not match the sha256 in its manifest: not used")
            return out
        dates = [ln.split(",", 1)[0] for ln in data.decode("utf-8").splitlines()[1:] if ln.strip()]
        if not dates or dates != sorted(dates) or not all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) for d in dates):
            out.update(status="failed", error=f"{name}: dates missing or not in ascending order")
            return out
        out.update(status="ok", first_date=dates[0], last_date=dates[-1], rows=len(dates))
        # batch O (O.4): the manifest's review_by; after it the files are out of date and the comparison is blocked
        # (status failed -> performance NOT_AVAILABLE), never computed on an out-of-date benchmark.
        rb = man.get("review_by")
        out["review_by"] = rb
        if asof and rb and str(asof) > str(rb):
            out.update(status="failed", error=f"benchmark files out of date since {rb} (review_by in "
                                              f"{BENCHMARKS_REL}/manifest.json): not used")
    except (OSError, ValueError, AttributeError, TypeError) as ex:
        out.update(status="failed", error=f"benchmarks manifest or file unreadable ({type(ex).__name__})")
    return out


# G177 (RN-4, D112 / D114): since MB-3 the after-tax line (model before and after investor tax next to the index
# lines, switch-on test 2) is published in performance.paper_clock; this block only names the TRI file.
PERFORMANCE_REASON_TAIL = ("The model's returns before and after investor tax, next to the index lines, are in "
                           "performance.paper_clock (the forward test, switch-on test 2); the backtest evidence is in "
                           "website/data/performance_evidence.json; the paper-ledger figures are kept on branch "
                           "paper-ledger.")
PERFORMANCE_REASON_OK = "Official Nifty 50 TRI file found. " + PERFORMANCE_REASON_TAIL


def performance_block(bench, asof: str | None = None, calendar=None) -> dict:
    """latest.json `performance` while the after-tax comparison is not built: NOT_AVAILABLE with the reason and,
    when the official TRI file is there, a `benchmark` block that says which file, its dates and how many store
    sessions it is behind the data date (DATA-11: more than TRI_MAX_SESSIONS_BEHIND = stale, said in the reason;
    the job benchmarks-weekly refreshes them after each Saturday weekly run, G086). bench = benchmark_tri(...) (True / False = the old yes / no call)."""
    if bench is True or bench is False or bench is None:
        bench = {"status": "ok" if bench else "missing", "error": None}
    if bench.get("status") != "ok":
        why = f" ({bench['error']}.)" if bench.get("error") else ""
        return {"status": "NOT_AVAILABLE", "reason": TRI_NOT_AVAILABLE + why, "asof": None}
    out = {"status": "NOT_AVAILABLE", "asof": None,
           "reason": PERFORMANCE_REASON_OK}
    last = bench.get("last_date")
    if not last:
        return out
    behind = None
    if asof and calendar is not None:
        behind = sum(1 for d in calendar if last < d <= asof)
    stale = behind is not None and behind > TRI_MAX_SESSIONS_BEHIND
    out["benchmark"] = {"index": bench.get("index"), "file": bench.get("file"), "source": bench.get("source"),
                        "first_date": bench.get("first_date"), "last_date": last, "rows": bench.get("rows"),
                        "retrieved_at_ist": bench.get("retrieved_at_ist"), "sessions_behind": behind, "stale": stale}
    out["reason"] = (f"Official Nifty 50 TRI file found ({bench.get('first_date')} to {last}, niftyindices.com). "
                     + PERFORMANCE_REASON_TAIL)
    if stale:
        out["reason"] += (f" The TRI file ends {last}, {behind} sessions before the data date {asof} (limit "
                          f"{TRI_MAX_SESSIONS_BEHIND}): it must be refreshed first (the weekly job "
                          "benchmarks-weekly did not refresh it - see its last run).")
    return out


def benchmark_status(bench: dict, block: dict) -> dict:
    """pipeline_status.sources.benchmark_tri: ok | stale (file older than the limit) | failed (missing, unreadable)."""
    b = block.get("benchmark") or {}
    if bench.get("status") != "ok":
        return {"status": "failed", "error": bench.get("error") or "NIFTY 50 TRI file not found", "asof": None}
    return {"status": "stale" if b.get("stale") else "ok", "asof": bench.get("last_date"), "file": bench.get("file"),
            "sessions_behind": b.get("sessions_behind"),
            "error": (f"NIFTY 50 TRI file ends {bench.get('last_date')}, {b.get('sessions_behind')} sessions behind "
                      f"the data date (limit {TRI_MAX_SESSIONS_BEHIND}); benchmarks-weekly did not refresh it") if b.get("stale") else None}


def market_outlook_reason(edition: str, facts_loaded: bool) -> str:
    """Why market_outlook is null (audit 9 Dec 2026, WEB-05). latest.json 2.1 ALWAYS carries the key
    market_outlook: the object when a paper gave a market view, else null with this reason in
    market_outlook_reason, so the website shows "not available today" and never fills the gap with SAMPLE text."""
    if not facts_loaded:
        return (f"No newspaper facts for {edition}: the reader has not published them (see Newspapers read), "
                "so there is no market outlook.")
    return f"No market view in the papers of {edition}: the reader extracted no market view item."


_REPORT_NAME = re.compile(r"(backtest_\d{4}-\d{2}-\d{2}_[0-9a-f]{10}_[0-9a-f]{8}\.json)")


def _clean(s: str) -> str:
    # batch B2: a backtest report file name (hex hash prefixes, possibly all digits) is kept whole, never redacted
    def redact(text: str) -> str:
        parts = _REPORT_NAME.split(text)
        for i in range(0, len(parts), 2):
            for rx in _REDACT:
                parts[i] = rx.sub("[removed]", parts[i])
        return "".join(parts)

    s = redact(s)
    if "%" in s and refused_text(s):                  # G361: an address written with %40: read the codes, then redact
        import validate_latest_json
        s = redact(validate_latest_json.percent_decoded(s))
    return s


def refused_text(s) -> bool:
    """AS-45: would the privacy check of the validator refuse this text? (its own walk, so the two never differ)"""
    import validate_latest_json
    errors: list[str] = []
    validate_latest_json._walk(s, "", errors)
    return bool(errors)


def sanitize(node, max_len: dict | None = None, key: str | None = None):
    """Redact private-looking tokens in every string; clip strings to max_len[key] characters. An https link stays as
    it is; one the privacy check refuses (AS-45: an e-mail address, a PAN) becomes null under the key `link` - never a
    changed address - and is redacted like any text elsewhere (a title that starts with a link)."""
    if isinstance(node, dict):
        return {k: sanitize(v, max_len, k) for k, v in node.items()}
    if isinstance(node, list):
        return [sanitize(v, max_len, key) for v in node]
    if isinstance(node, str):
        if node.startswith("https://"):
            if not refused_text(node):
                return node
            if key == "link":
                return None
        s = _clean(node)
        lim = (max_len or {}).get(key)
        if lim and len(s) > lim:
            s = s[: lim - 3].rstrip() + "..."
        return s
    return node


TEXT_LIMITS = {"summary": 320, "reason": 240, "note": 300}


# ---------------------------------------------------------------- SW-2 (B4-2): published blocks
# G073: peak_staircase. It is published in the second part of the list file (latest_part2.json, G400) and is never left out for
# its size (audit 1, P3-3: with all companies the old limit of 450,000 bytes took the whole block away, and with it a Sell from
# the 20% stop). Written as whole paise and as steps from point to point, which is exact and half the size: 0.77 MB in place of
# 1.54 MB for 2,621 companies on the close of 31 Dec 2026 (105,668 points).
PEAK_STAIRCASE_RULE = ("Highest close since a buy date (D22b trailing stop) = the value of the first point dated on or "
                       "after the buy date: every point is higher than every later close (suffix maxima of the whole "
                       "market-data store). No point on or after the buy date, or a buy date before 'from' -> not "
                       "checked from the staircase (use price_history; say 'partly checked').")


def peak_staircase_block(st: dict, asof: str) -> dict:
    """prices.peak_staircases(...) -> peak_staircase (compact): one shared sorted `dates` list and per symbol {"from", "last" (date
    of the stock's last close), "p"}, oldest first. p = [index into dates, paise, then for every further point: how many places
    later in dates, how many paise lower]. Values already carry the read dividend / rights factors (cash_factors_applied: the
    browser must NOT multiply them again) and have 2 decimals, so paise are exact."""
    used = sorted({d for s in st["symbols"].values() for d, _ in s["points"]})
    pos = {d: i for i, d in enumerate(used)}
    syms = {sym: {"from": s["from"], "last": s["points"][-1][0], "p": _peak_steps([(pos[d], round(v * 100)) for d, v in s["points"]])}
            for sym, s in sorted(st["symbols"].items())}
    return {"asof": asof,
            "basis": "split/bonus-adjusted NSE closes from the market-data store (NSE official MCP get_stock_history), "
                     "each x the read dividend / rights factors whose ex-date is after it up to asof (G158)",
            "cash_factors_applied": True, "unit": "paise", "rule": PEAK_STAIRCASE_RULE, "dates": used, "symbols": syms,
            "skipped": dict(sorted(st["skipped"].items())),
            "note": "SW-2 (G073). 'from' = the first date the staircase covers: the store's first bar, or the latest "
                    "unadjusted-demerger / corporate-action-residual date (G001), never a peak from before it."}


def _peak_steps(points: list[tuple[int, int]]) -> list[int]:
    out, at, v = [], 0, 0
    for i, paise in points:
        out += [i - at, v - paise if out else paise]
        at, v = i, paise
    return out


def peak_points(s: dict, n_dates: int) -> list[tuple[int, float]]:
    """One symbol of the block -> [(index into dates, rupees)], oldest first. ValueError when it is no such list: whole numbers
    only, every point later and lower than the one before, the last one above zero, no index outside `dates`."""
    p = s.get("p") if isinstance(s, dict) else None
    if isinstance(p, list) and p and all(isinstance(x, list) and len(x) == 2 and type(x[0]) is int and type(x[1]) in (int, float) for x in p):
        p = _peak_steps([(i, round(v * 100)) for i, v in p])        # [index, rupees] pairs: a list written before Batch 6
    if not isinstance(p, list) or not p or len(p) % 2 or any(type(x) is not int for x in p):
        raise ValueError("points must be pairs of whole numbers")
    out, at, v = [], 0, 0
    for k in range(0, len(p), 2):
        at, v = at + p[k], p[k + 1] if k == 0 else v - p[k + 1]
        if k and p[k] < 1 or p[k] < 0 or at >= n_dates:
            raise ValueError("date indexes out of range or not increasing")
        if k and p[k + 1] < 1 or v < 1:
            raise ValueError("values must be positive and strictly falling (each beats every later close)")
        out.append((at, v / 100))
    return out


def staircase_highest(block: dict, sym: str, since: str):
    """Decoder (what the browser does in SW-3): the highest close on or after `since`, or None (not covered)."""
    s = ((block or {}).get("symbols") or {}).get(sym)
    if not s or since < s.get("from", ""):
        return None
    dates = block["dates"]
    for i, v in peak_points(s, len(dates)):
        if dates[i] >= since:
            return v
    return None


# G146 (DH-2b): month-end closes for the BUY rows. Size: about 2.0 kB per stock compact (60 dated months since SW-3c,
# G216; was 1.24 kB undated); at most the buy band's 20 BUY rows -> about 40 kB. Cap (judgement, 17 Dec 2026): 60,000
# bytes, room for about 29 stocks - the band is 20.
MONTH_END_MAX_BYTES = 60_000
MONTH_END_MONTHS = 60
MONTH_END_RULE = ("G146 (D119 (8)): per BUY stock, the split/bonus-adjusted close of the last store session of each "
                  "month for up to the last 60 months (c = [YYYY-MM, close, date of that close], oldest first) and the "
                  "highest adjusted daily close in that window (high_5y = [close, date]). gaps = months inside the "
                  "window with no store bar (missing, never filled with an earlier close; G216); early = complete "
                  "months whose close is from before the month's last NSE session (the stock did not trade at the "
                  "month end; G216). The last month is partial (last_partial true) when its close is before that "
                  "month's last NSE session (NSE holidays skipped, G217). A stock whose series is cut by an unadjusted demerger or a corporate-action residual "
                  "starts at that date ('from'). Not adjusted for dividends (like price_history).")


def month_end_block(st: dict, asof: str) -> dict:
    """prices.month_end_closes(...) -> latest.json month_end_closes (compact)."""
    syms = {}
    for sym in sorted((st or {}).get("symbols") or {}):
        s = st["symbols"][sym]
        if not s.get("months"):
            continue
        syms[sym] = {"c": [[m, c, d] for m, c, d in s["months"]], "last_date": s["months"][-1][2],
                     "last_partial": bool(s["last_partial"]), "high_5y": [s["high"][0], s["high"][1]],
                     "from": s["from"], "gaps": list(s.get("gaps") or []), "early": list(s.get("early") or [])}
    return {"asof": asof, "source": "NSE official MCP get_stock_history (market-data store, split/bonus adjusted)",
            "basis": "split/bonus-adjusted close of the last store session of each month", "months_max": MONTH_END_MONTHS,
            "rule": MONTH_END_RULE, "symbols": syms, "skipped": dict(sorted(((st or {}).get("skipped") or {}).items()))}


def compact_size(obj) -> int:
    return len(json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


# G070: switch_on (D39). All three tests must be MET; anything missing or unknown is NOT_MET (fail closed: the planner
# then keeps 0% DIY stocks and the satellite in the factor index funds, as D39 / D66 decided).
SWITCH_ON_RULE = ("D39 switch-on rule (all three): (1) the repaired backtest after costs and tax beats NIFTY 50 TRI "
                  "and the 50/50 Momentum 30 + Quality 30 TRI blend, drawdown no worse than the blend's + 5 points, "
                  "passes PROVISIONAL < 10Y; (2) at least 24 months of paper tracking against the index-fund tax "
                  "shadow, excess at least +1.5% a year and ahead in 5 of 8 quarters; (3) no critical bug in the "
                  "trailing 90 days. Until all three are MET the satellite stays in the passive factor index funds.")
EVIDENCE_FILE_REL = "website/data/performance_evidence.json"
SATELLITE_UNTIL_MET = "EQUITY_SATELLITE_FACTOR_INDEX"
TEST_STATES = ("MET", "NOT_MET", "NOT_COMPUTED", "TOO_EARLY")
_PASS_MAP = {"PASS": "MET", "FAIL": "NOT_MET", "NOT_COMPUTED": "NOT_COMPUTED", "TOO_EARLY": "TOO_EARLY"}


def switch_on_block(evidence: dict | None, paper_clock: dict | None, asof: str) -> dict:
    """latest.json switch_on: {status MET | NOT_MET, rule, tests [{id, name, status, source, asof, reason}],
    satellite_until_met, asof}. Test 1 from website/data/performance_evidence.json switch_on_test1 (written by
    engine/research/backtest_evidence.py from the audited backtest report); tests 2 and 3 from the paper clock's
    24-month mark (performance.paper_clock, engine/decision/paper_clock.py) - before that mark test 2 is TOO_EARLY."""
    tests = []
    # test 1
    sw1 = (evidence or {}).get("switch_on_test1") if isinstance(evidence, dict) else None
    if isinstance(evidence, dict) and evidence.get("schema") == "performance-evidence-1.0" and isinstance(sw1, dict) \
            and sw1.get("status") in ("MET", "NOT_MET"):
        w = evidence.get("window") or {}
        parts = sw1.get("parts") or {}
        failed = [k for k, v in parts.items() if v is False]
        tests.append({"id": 1, "name": "repaired backtest beats NIFTY 50 TRI and the 50/50 blend after costs and tax",
                      "status": sw1["status"], "source": f"{EVIDENCE_FILE_REL} (report {evidence.get('report')})",
                      "asof": w.get("to") if isinstance(w.get("to"), str) else None,
                      "reason": ("parts not met: " + ", ".join(failed)) if failed and sw1["status"] != "MET" else None})
    else:
        tests.append({"id": 1, "name": "repaired backtest beats NIFTY 50 TRI and the 50/50 blend after costs and tax",
                      "status": "NOT_COMPUTED", "source": EVIDENCE_FILE_REL, "asof": None,
                      "reason": f"{EVIDENCE_FILE_REL} missing or without switch_on_test1"})
    # tests 2 and 3
    marks = (paper_clock or {}).get("marks") if isinstance(paper_clock, dict) else None
    pc_src = "latest.json performance.paper_clock (engine/decision/paper_clock.py, branch paper-ledger)"
    mark24 = next((m for m in marks or [] if isinstance(m, dict) and m.get("months") == 24), None)
    names = {2: "24 months of paper tracking beat the index-fund tax shadow (+1.5% a year, 5 of 8 quarters)",
             3: "no critical bug in the trailing 90 days"}
    for tid in (2, 3):
        if not isinstance(paper_clock, dict) or paper_clock.get("status") != "RUNNING" or mark24 is None:
            why = (paper_clock or {}).get("reason") if isinstance(paper_clock, dict) else None
            tests.append({"id": tid, "name": names[tid], "status": "NOT_COMPUTED", "source": pc_src, "asof": None,
                          "reason": "paper clock not running" + (f" ({why})" if why else "")})
            continue
        if mark24.get("state") != "REACHED":
            tests.append({"id": tid, "name": names[tid], "status": "TOO_EARLY", "source": pc_src, "asof": None,
                          "reason": f"judged at the 24-month mark (first session on or after "
                                    f"{mark24.get('due_on_or_after')}); paper clock started "
                                    f"{paper_clock.get('start_session')}"})
            continue
        t = mark24.get(f"test{tid}") or {}
        st = _PASS_MAP.get(t.get("status"), "NOT_COMPUTED")
        tests.append({"id": tid, "name": names[tid], "status": st, "source": pc_src, "asof": mark24.get("session"),
                      "reason": t.get("reason") if st != "MET" else None})
    met = all(t["status"] == "MET" for t in tests)
    return {"status": "MET" if met else "NOT_MET", "asof": asof, "rule": SWITCH_ON_RULE, "tests": tests,
            "satellite_until_met": SATELLITE_UNTIL_MET,
            "reason": None if met else "not every test is MET: " + "; ".join(
                f"test {t['id']} {t['status']}" for t in tests if t["status"] != "MET"),
            "note": "SW-2 (G070). Jay still decides (D13); this only sets the planner's default recommendation."}


def switch_on_failed(asof: str, err: Exception) -> dict:
    """The block when switch_on_block itself fails: NOT_MET (fail closed), never a crash."""
    return {"status": "NOT_MET", "asof": asof, "rule": SWITCH_ON_RULE, "tests": [
        {"id": i, "name": n, "status": "NOT_COMPUTED", "source": "engine", "asof": None, "reason": "not worked out"}
        for i, n in ((1, "backtest"), (2, "paper tracking"), (3, "critical bugs"))],
        "satellite_until_met": SATELLITE_UNTIL_MET,
        "reason": f"switch-on not worked out ({type(err).__name__}: {str(err)[:120]}): NOT_MET (fail closed)",
        "note": "SW-2 (G070)."}


def load_evidence(path) -> dict | None:
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


# G082 part (2): website/data/price_history.json. Since SW-3d (D129 (6)) it is the ONLY copy: latest.json drops its own
# (run_daily.split_side) and the site pairs the two files by data_asof + generated_at_ist.
PRICE_HISTORY_SCHEMA = "price-history-1.0"


def price_history_doc(doc: dict) -> dict:
    return _beside(doc, {"schema": PRICE_HISTORY_SCHEMA, "generated_at_ist": doc.get("generated_at_ist"),
           "data_asof": doc.get("data_asof"), "price_history": doc.get("price_history"),
           "note": "Written with latest.json by engine/run_daily.py (SW-2, G082 part 2); since SW-3d the only copy of the "
                   "price history: the site pairs it with latest.json by data_asof and generated_at_ist."})


# G400 (Batch 6): website/data/latest_part2.json, the second part of the list file: what the page does not need to open. Today that is
# the block for the stop from the highest close; the site reads it when stocks of Jay's own are loaded.
PART2_SCHEMA = "latest-part2-1.0"


def part2_doc(doc: dict) -> dict:
    return _beside(doc, {"schema": PART2_SCHEMA, "generated_at_ist": doc.get("generated_at_ist"),
                         "data_asof": doc.get("data_asof"), "peak_staircase": doc.get("peak_staircase"),
                         "note": "The second part of latest.json, written by engine/run_daily.py in the same run (G400): the site "
                                 "pairs the two by data_asof and generated_at_ist."})


def _beside(doc: dict, out: dict) -> dict:
    if doc.get("synthetic"):
        out["synthetic"] = True
    return out
