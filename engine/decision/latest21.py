"""latest.json schema 2.1 (website/data/contract_latest_2_1.json): pieces the pipeline assembles.

* tax_constants: every key the website reads, resolved for the data date from engine/config/costs_tax.json
  (value, effective_from, status, source) - the website never types a rate (same keys and rule as
  website/tests/make_sample_data.py tax_constants_for, checked by a test).
* sell_rules: D21-D22 parameters from engine/config/model.json, so the browser applies the same rules.
* market_outlook_reason(): the reason written next to a null market_outlook (the key is always present).
* sanitize(): newspaper-derived text is public; a PAN-like code, e-mail or long digit run is replaced
  before publishing, so one odd summary can never make the validator refuse the whole file.
"""
from __future__ import annotations

import re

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
    sm = costs.get("section_map_1961_to_2025", {})
    return {"source_file": "engine/config/costs_tax.json", "reviewed_on": costs.get("_reviewed_on"),
            "resolved_for": day, "values": values,
            "section_map": {k: v for k, v in sm.items() if not k.startswith("_")},
            "section_map_status": sm.get("_status")}


def sell_rules(model: dict) -> dict:
    sr = model["sell_rules"]
    return {k: sr[k] for k in SELL_RULE_KEYS if k in sr}


def performance_block(tri_present: bool) -> dict:
    if not tri_present:
        return {"status": "NOT_AVAILABLE", "reason": TRI_NOT_AVAILABLE, "asof": None}
    return {"status": "NOT_AVAILABLE", "asof": None,
            "reason": "Official Nifty 50 TRI file found, but the after-tax comparison is built in Step 4/6 "
                      "(backtest and rehearsal); the paper-ledger figures are kept on branch paper-ledger."}


def market_outlook_reason(edition: str, facts_loaded: bool) -> str:
    """Why market_outlook is null (audit 9 Dec 2026, WEB-05). latest.json 2.1 ALWAYS carries the key
    market_outlook: the object when a paper gave a market view, else null with this reason in
    market_outlook_reason, so the website shows "not available today" and never fills the gap with SAMPLE text."""
    if not facts_loaded:
        return (f"No newspaper facts for {edition}: the reader has not published them (see Newspapers read), "
                "so there is no market outlook.")
    return f"No market view in the papers of {edition}: the reader extracted no market view item."


def _clean(s: str) -> str:
    for rx in _REDACT:
        s = rx.sub("[removed]", s)
    return s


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
