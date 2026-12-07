"""Turn checked AI items into the daily facts file (code decides, AD6).

For each item: copy check (copycheck.py), then the derived fields:
  * stock calls, company news, red flags -> NSE symbol via resolver.py (unresolved stays unresolved);
  * sector views -> NSE industry via the sector map (unmapped text kept as printed);
  * printed prices and figures -> parsed numbers (text kept; value only when one number is printed,
    low/high when a range is printed, nothing when unclear - never computed or converted);
  * red flags -> hard_event by the D20 rule (below).

D20 hard events (one paper is enough for CONFIRMED in Step 3): auditor resignation, insolvency
filing, SEBI/ED or other regulator action, default or downgrade below investment grade (only when
the paper says so), regulator-alleged fraud (only when the paper says the regulator alleges it).
"""
from __future__ import annotations

import re

from news import copycheck
from news.reader import LISTS
from news.validate import RED_FLAG_TYPES

KIND_TAG = {"market_views": "market", "views": "view", "stock_calls": "call", "company_news": "news",
            "red_flags": "flag", "macro_figures": "macro"}
ALWAYS_HARD = {"auditor_resignation", "insolvency_or_nclt", "sebi_or_regulator_order"}
_NUM = r"[-−]?\d[\d,]*(?:\.\d+)?"


def _to_float(tok: str) -> float | None:
    try:
        return float(tok.replace(",", "").replace("−", "-"))
    except ValueError:
        return None


def parse_number(text: str | None) -> dict | None:
    """'Rs 1,250' -> SINGLE 1250.0; '1,240-1,260' or '1240 to 1260' -> RANGE; anything else UNPARSED."""
    if text is None:
        return None
    t = text.strip()[:60] or "?"
    nums = re.findall(_NUM, t)
    rng = re.fullmatch(rf"\D*?({_NUM})\s*(?:-|–|—|to|/)\s*(?:rs\.?|₹)?\s*({_NUM})\D*", t, re.I)
    if rng and len(nums) == 2:
        lo, hi = _to_float(rng.group(1)), _to_float(rng.group(2))
        if lo is not None and hi is not None:
            return {"text": t, "parse": "RANGE", "value": None, "low": min(lo, hi), "high": max(lo, hi)}
    if len(nums) == 1:
        v = _to_float(nums[0])
        # a leading hyphen is a minus only when nothing but a currency sign / space comes before it
        if v is not None and v < 0 and not re.match(r"^\s*(?:rs\.?|₹|\$)?\s*[-−]", t, re.I):
            v = -v
        if v is not None:
            return {"text": t, "parse": "SINGLE", "value": v, "low": None, "high": None}
    return {"text": t, "parse": "UNPARSED", "value": None, "low": None, "high": None}


def hard_event(flag: dict) -> bool:
    t = flag.get("type")
    if t in ALWAYS_HARD:
        return True
    if t == "debt_default_or_downgrade":
        return flag.get("below_investment_grade_or_default") is True
    if t == "fraud_or_forensic":
        return flag.get("alleged_by_regulator") is True
    return False


def derive(kind: str, fact: dict, resolver, sectors) -> dict:
    if kind == "market_views":
        return {}
    if kind == "views":
        return {"nse_industry": sectors.map(fact["subject_text"]) if fact["kind"] == "SECTOR" else None}
    if kind == "macro_figures":
        return {"value": parse_number(fact["value_text"])}
    res = resolver.resolve(fact["company_text"], fact.get("ticker_text"))
    if kind == "stock_calls":
        return {"resolution": res, "entry": parse_number(fact.get("entry_text")),
                "target": parse_number(fact.get("target_text")), "stop_loss": parse_number(fact.get("stop_loss_text"))}
    if kind == "company_news":
        return {"resolution": res}
    return {"resolution": res, "hard_event": hard_event(fact),
            "adverse_type_known": fact["type"] in RED_FLAG_TYPES and fact["type"] != "other"}


def build_items(paper: str, date: str, items: dict, paper_text: copycheck.PaperText, *, resolver, sectors,
                copy_cfg: dict, counters: dict) -> tuple[dict, list[dict]]:
    """-> (fact items by list, copy-check log). `counters` keeps ids unique across a paper's files."""
    out = {k: [] for k in LISTS}
    log = []
    for kind in LISTS:
        for fact in items.get(kind, []):
            fact = dict(fact)
            page = fact["page"]
            cc = copycheck.check_item(fact, page, paper_text, copy_cfg)
            if cc["status"] != "PASS":
                log.append({"paper": paper, "page": page, "kind": kind, "status": cc["status"], "detail": cc["detail"]})
            key = (paper, page, kind)
            counters[key] = counters.get(key, 0) + 1
            out[kind].append({"id": f"{paper}-p{page}-{KIND_TAG[kind]}-{counters[key]}",
                              "source": {"paper": paper, "date": date, "page": page},
                              "fact": fact, "derived": derive(kind, fact, resolver, sectors), "copy_check": cc})
    return out, log
