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
from pathlib import Path

TAX_KEYS = {
    "trading_costs_equity_delivery_nse": [
        "brokerage_rate", "stt_buy_rate", "stt_sell_rate", "exchange_txn_rate", "sebi_fee_rate",
        "stamp_duty_buy_rate", "gst_rate", "dp_charge_per_scrip_sell_inr", "slippage_rate_assumption"],
    "capital_gains_listed_equity_and_equity_mf": [
        "long_term_if_held_more_than_months", "stcg_rate", "ltcg_rate", "ltcg_annual_exemption_inr",
        "health_education_cess", "surcharge_cap_on_these_gains", "rebate_87a_applies_to_special_rate_gains",
        "loss_carry_forward_years"],
    "other_instruments": ["ppf_rate", "fd_tds_threshold_inr"],
}
SELL_RULE_KEYS = ("hold_rank", "buy_top_n", "stop_loss_from_entry_pct", "stop_loss_from_high_pct",
                  "trim_above_weight_pct", "trim_to_weight_pct", "ltcg_delay_rank_band", "ltcg_delay_days",
                  "positions", "position_weight_pct", "sector_cap_pct", "source")
TRI_NOT_AVAILABLE = ("The NSE MCP endpoint has no Nifty 50 TRI; the engine needs the official Nifty 50 TRI file "
                     "(niftyindices) before it can compare the model with a Nifty 50 index fund after costs and tax.")
BENCHMARKS_REL = "engine/config/benchmarks"
TRI_INDEX = "NIFTY 50"
TRI_MAX_SESSIONS_BEHIND = 7          # DATA-11: older than this many sessions = say so (no refresh job yet)

_REDACT = [re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"), re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
           re.compile(r"(?<![\d.])\d{9,18}(?![\d.])"), re.compile(r"\bIN\d{14}\b"),
           # audit 9 Dec 2026: the validator's added value patterns (PAN in any letter case, a spaced mobile
           # number, a spaced 12-digit Aadhaar-style number) are redacted here too, in the same words
           re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{5}[0-9]{4}[A-Za-z](?![A-Za-z0-9])"),
           re.compile(r"(?<![\d.])(?:(?:\+91|91|0)[\s-]?[6-9]\d{4}[\s-]\d{5}|[6-9]\d{4}\s\d{5})(?![\d.])"),
           re.compile(r"(?<![\d.])(?!(?:(?:19|20)\d\d\s?){3}(?![\d.]))\d{4}\s\d{4}\s\d{4}(?![\d.])")]


def tax_constants_for(day: str, costs: dict) -> dict:
    values = {}
    for section, keys in TAX_KEYS.items():
        for key in keys:
            entries = sorted(costs[section][key], key=lambda e: e["effective_from"])
            chosen = [e for e in entries if e["effective_from"] <= day] or entries[:1]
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
            ends = [e[k] for k in ("valid_until", "review_by") if e.get(k)]
            if ends:
                values[key]["expired"] = day > min(ends)
    sm = costs.get("section_map_1961_to_2025", {})
    return {"source_file": "engine/config/costs_tax.json", "reviewed_on": costs.get("_reviewed_on"),
            "resolved_for": day, "values": values,
            "section_map": {k: v for k, v in sm.items() if not k.startswith("_")},
            "section_map_status": sm.get("_status")}


def sell_rules(model: dict) -> dict:
    sr = model["sell_rules"]
    return {k: sr[k] for k in SELL_RULE_KEYS if k in sr}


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
                        and "total return" in str(f.get("kind", "")).lower()), (None, None))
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


def performance_block(bench, asof: str | None = None, calendar=None) -> dict:
    """latest.json `performance` while the after-tax comparison is not built: NOT_AVAILABLE with the reason and,
    when the official TRI file is there, a `benchmark` block that says which file, its dates and how many store
    sessions it is behind the data date (DATA-11: more than TRI_MAX_SESSIONS_BEHIND = stale, said in the reason;
    the benchmarks have no refresh job yet). bench = benchmark_tri(...) (True / False = the old yes / no call)."""
    if bench is True or bench is False or bench is None:
        bench = {"status": "ok" if bench else "missing", "error": None}
    if bench.get("status") != "ok":
        why = f" ({bench['error']}.)" if bench.get("error") else ""
        return {"status": "NOT_AVAILABLE", "reason": TRI_NOT_AVAILABLE + why, "asof": None}
    out = {"status": "NOT_AVAILABLE", "asof": None,
           "reason": "Official Nifty 50 TRI file found, but the after-tax comparison is built in Step 4/6 "
                     "(backtest and rehearsal); the paper-ledger figures are kept on branch paper-ledger."}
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
    out["reason"] = (f"Official Nifty 50 TRI file found ({bench.get('first_date')} to {last}, niftyindices.com), but "
                     "the after-tax comparison is built in Step 4/6 (backtest and rehearsal); the paper-ledger "
                     "figures are kept on branch paper-ledger.")
    if stale:
        out["reason"] += (f" The TRI file ends {last}, {behind} sessions before the data date {asof} (limit "
                          f"{TRI_MAX_SESSIONS_BEHIND}): it must be refreshed first (no refresh job yet).")
    return out


def benchmark_status(bench: dict, block: dict) -> dict:
    """pipeline_status.sources.benchmark_tri: ok | stale (file older than the limit) | failed (missing, unreadable)."""
    b = block.get("benchmark") or {}
    if bench.get("status") != "ok":
        return {"status": "failed", "error": bench.get("error") or "NIFTY 50 TRI file not found", "asof": None}
    return {"status": "stale" if b.get("stale") else "ok", "asof": bench.get("last_date"), "file": bench.get("file"),
            "sessions_behind": b.get("sessions_behind"),
            "error": (f"NIFTY 50 TRI file ends {bench.get('last_date')}, {b.get('sessions_behind')} sessions behind "
                      f"the data date (limit {TRI_MAX_SESSIONS_BEHIND}); no refresh job yet") if b.get("stale") else None}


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
    parts = _REPORT_NAME.split(s)
    for i in range(0, len(parts), 2):
        for rx in _REDACT:
            parts[i] = rx.sub("[removed]", parts[i])
    return "".join(parts)


def sanitize(node, max_len: dict | None = None, key: str | None = None):
    """Redact private-looking tokens in every string; clip strings to max_len[key] characters."""
    if isinstance(node, dict):
        return {k: sanitize(v, max_len, k) for k, v in node.items()}
    if isinstance(node, list):
        return [sanitize(v, max_len, key) for v in node]
    if isinstance(node, str):
        if node.startswith("https://"):
            return node
        s = _clean(node)
        lim = (max_len or {}).get(key)
        if lim and len(s) > lim:
            s = s[: lim - 3].rstrip() + "..."
        return s
    return node


TEXT_LIMITS = {"summary": 320, "reason": 240, "note": 300}
