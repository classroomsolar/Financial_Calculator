"""Schema + privacy validator for website/data/latest.json. Standard library only.

Engine copy of the india-quant-engine skill's scripts/validate_latest_json.py (7 Dec 2026),
plus engine-side checks: schema_version, generated_at_ist with +05:30, watchlist
real_trading_authorized exactly false, and no synthetic document at the website path.

Usage: python validate_latest_json.py path/to/latest.json
Exit 0 and print 'PASS ...' when safe; exit 1 and print every 'FAIL ...' otherwise.
The workflow must stop (and not commit) on exit 1.
"""
from __future__ import annotations

import json
import re
import sys

REQUIRED_TOP = ("schema_version", "model", "generated_at_ist", "data_asof", "regime", "watchlist",
                "mf_navs", "news", "pipeline_status", "disclaimer")
DECISIONS = {"BUY", "HOLD", "AVOID", "INSUFFICIENT_DATA"}
REGIMES = {"RISK_ON", "RISK_OFF", "UNKNOWN"}
SOURCE_STATES = {"ok", "stale", "failed", "disabled"}

# Private-data keys: never allowed at any depth.
FORBIDDEN_KEYS = {
    "holdings", "holding", "quantity", "qty", "units", "avg_cost", "average_cost", "buy_price",
    "cost_basis", "invested", "invested_value", "current_value", "pnl", "p_and_l", "unrealised",
    "unrealized", "realised", "realized", "folio", "folio_number", "pan", "account",
    "account_number", "demat", "dp_id", "client_id", "email", "phone", "mobile", "dob",
    "user_profile", "monthly_expense", "salary", "income", "access_token", "broker_token",
    "password", "article_body", "body", "content", "full_text",
}
PATTERNS = {
    "PAN-like": re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"),
    "long digit run (account/folio/demat?)": re.compile(r"(?<![\d.])\d{9,18}(?![\d.])"),
    "NSDL demat-like": re.compile(r"\bIN\d{14}\b"),
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
}
MAX_SUMMARY_WORDS = 60


def _walk(node, path, errors):
    if isinstance(node, dict):
        for k, v in node.items():
            if str(k).lower() in FORBIDDEN_KEYS:
                errors.append(f"FAIL private key '{k}' at {path or '$'}")
            _walk(v, f"{path}.{k}", errors)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _walk(v, f"{path}[{i}]", errors)
    elif isinstance(node, str):
        is_url = node.startswith(("https://", "http://"))
        for name, rx in PATTERNS.items():
            if is_url and name.startswith(("long digit", "NSDL")):
                continue  # article IDs in news URLs are long digit runs, not account numbers
            if rx.search(node):
                errors.append(f"FAIL {name} value at {path}")
    elif node is True and path.endswith("real_trading_authorized"):
        errors.append(f"FAIL real_trading_authorized=true at {path}")


def validate(doc) -> list[str]:
    errors: list[str] = []
    if not isinstance(doc, dict):
        return ["FAIL top level must be an object"]
    for k in REQUIRED_TOP:
        if k not in doc:
            errors.append(f"FAIL missing top-level key '{k}'")
    _walk(doc, "", errors)
    if doc.get("schema_version") != "2.0":
        errors.append(f"FAIL schema_version must be '2.0', got {doc.get('schema_version')!r}")
    if not str(doc.get("generated_at_ist", "")).endswith("+05:30"):
        errors.append("FAIL generated_at_ist must be ISO 8601 with +05:30")
    if not doc.get("disclaimer"):
        errors.append("FAIL disclaimer empty")

    regime = doc.get("regime") or {}
    if regime.get("state") not in REGIMES:
        errors.append("FAIL regime.state must be one of " + ",".join(sorted(REGIMES)))
    for k in ("source", "asof"):
        if regime.get("state") != "UNKNOWN" and not regime.get(k):
            errors.append(f"FAIL regime.{k} missing")

    for i, w in enumerate(doc.get("watchlist") or []):
        p = f"watchlist[{i}]"
        if not w.get("symbol"):
            errors.append(f"FAIL {p}.symbol missing")
        if w.get("decision") not in DECISIONS:
            errors.append(f"FAIL {p}.decision invalid: {w.get('decision')}")
        if not isinstance(w.get("missing"), list):
            errors.append(f"FAIL {p}.missing must be a list")
        if w.get("real_trading_authorized") is not False:
            errors.append(f"FAIL {p}.real_trading_authorized must be false")
        if w.get("decision") == "BUY":
            if w.get("missing"):
                errors.append(f"FAIL {p} is BUY with missing data {w.get('missing')}")
            if regime.get("state") != "RISK_ON":
                errors.append(f"FAIL {p} is BUY while regime is {regime.get('state')}")
            top_n = (doc.get("model") or {}).get("top_n")
            if not isinstance(w.get("rank"), int) or not isinstance(top_n, int) or w["rank"] > top_n:
                errors.append(f"FAIL {p} is BUY with rank {w.get('rank')} (model.top_n {top_n})")
            if any(str(f).startswith("ADVERSE_EVENT:") for f in w.get("flags") or []):
                errors.append(f"FAIL {p} is BUY despite an adverse-event veto")
        if w.get("decision") == "INSUFFICIENT_DATA" and not (w.get("missing") or w.get("reasons")):
            errors.append(f"FAIL {p} INSUFFICIENT_DATA without missing/reasons")

    for i, n in enumerate(doc.get("mf_navs") or []):
        p = f"mf_navs[{i}]"
        for k in ("scheme_code", "scheme_name", "nav", "nav_date", "source"):
            if n.get(k) in (None, ""):
                errors.append(f"FAIL {p}.{k} missing")

    for i, n in enumerate(doc.get("news") or []):
        p = f"news[{i}]"
        for k in ("title", "link", "source", "published_ist"):
            if not n.get(k):
                errors.append(f"FAIL {p}.{k} missing")
        if len(str(n.get("summary", "")).split()) > MAX_SUMMARY_WORDS:
            errors.append(f"FAIL {p}.summary longer than {MAX_SUMMARY_WORDS} words")

    for name, st in (doc.get("pipeline_status") or {}).get("sources", {}).items():
        if st.get("status") not in SOURCE_STATES:
            errors.append(f"FAIL pipeline_status.sources.{name}.status invalid")
    return errors


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 1:
        print("usage: validate_latest_json.py latest.json")
        return 2
    with open(argv[0], encoding="utf-8") as fh:
        doc = json.load(fh)
    errors = validate(doc)
    norm = argv[0].replace("\\", "/")
    if doc.get("synthetic") and norm.endswith("website/data/latest.json"):
        errors.append("FAIL synthetic document at the public website path")
    if errors:
        print("\n".join(errors))
        print(f"RESULT FAIL {len(errors)} problem(s) in {argv[0]}")
        return 1
    print(f"PASS {argv[0]}: {len(doc['watchlist'])} watchlist, {len(doc['mf_navs'])} MF NAVs, "
          f"{len(doc['news'])} news clusters, regime {doc['regime']['state']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
