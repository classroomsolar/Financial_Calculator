"""Check the session's extracted items, then turn them into the daily facts file (code decides, AD6).

check_chunk(): every item the reading session wrote is validated against schema.json one by one;
an invalid item is reported (finalize then fails the run) and pages outside the paper are refused.

For each kept item: copy check (copycheck.py), then the derived fields:
  * stock calls, company news, red flags -> NSE symbol via resolver.py (unresolved stays unresolved);
  * sector views -> NSE industry via the sector map (unmapped text kept as printed);
  * printed prices and figures -> parsed numbers (text kept; value only when one number is printed,
    low/high when a range is printed, nothing when unclear - never computed or converted);
  * red flags -> hard_event by the D20 rule (below).

D20 hard events (one paper is enough for CONFIRMED in Step 3): auditor resignation, insolvency
filing, default or downgrade below investment grade (only when the paper says so), regulator-alleged
fraud (only when the paper says the regulator alleges it). A regulator order is NOT hard by its type
alone (audit 9 Dec 2026, OPS-02): most are small actions (show-cause notice, settlement, monetary
penalty), which D20 keeps at SUSPECTED; engine/redflags/rules.py decides it from the summary's words
(a strong action such as a debarment by SEBI/ED, with no small-action cue). This flag is the reader's
proposal only: rules.newspaper_evidence never lets it make a hard event without those words (AD6).
"""
from __future__ import annotations

import re

from news import copycheck, validate
from news.validate import RED_FLAG_TYPES

LISTS = ["market_views", "views", "stock_calls", "company_news", "red_flags", "macro_figures"]
ITEM_DEF = {"market_views": "ai_market_view", "views": "ai_view", "stock_calls": "ai_stock_call",
            "company_news": "ai_company_news", "red_flags": "ai_red_flag", "macro_figures": "ai_macro_figure"}



def check_chunk(answer: dict, first: int, last: int) -> tuple[dict, list[str], set[int]]:
    """Validate one paper's extraction item by item. -> (kept items by list, problems, pages confirmed)."""
    drops: list[str] = []
    kept = {k: [] for k in LISTS}
    top = {k: answer.get(k) for k in ["page_notes", *LISTS]}
    extra = [k for k in answer if k not in top]
    if extra:
        drops.append(f"pages {first}-{last}: ignored unexpected top-level field(s) {', '.join(map(str, extra))[:80]}")
    confirmed = set()
    for i, note in enumerate(top["page_notes"] or []):
        errs = validate.validate_def(note, "page_note")
        if errs or not first <= note["page"] <= last:
            drops.append(f"pages {first}-{last}: page_notes[{i}] dropped ({(errs or ['page outside chunk'])[0]})")
            continue
        confirmed.add(note["page"])
    for k in LISTS:
        items = top[k]
        if items is None:
            drops.append(f"pages {first}-{last}: {k} missing from the answer")
            continue
        if not isinstance(items, list):
            drops.append(f"pages {first}-{last}: {k} is not a list")
            continue
        for i, it in enumerate(items):
            errs = validate.validate_def(it, ITEM_DEF[k])
            if not errs and not first <= it["page"] <= last:
                errs = [f"page {it['page']} outside chunk"]
            if errs:
                drops.append(f"pages {first}-{last}: {k}[{i}] dropped ({errs[0]})")
                continue
            kept[k].append(it)
    return kept, drops, confirmed


KIND_TAG = {"market_views": "market", "views": "view", "stock_calls": "call", "company_news": "news",
            "red_flags": "flag", "macro_figures": "macro"}
ALWAYS_HARD = {"auditor_resignation", "insolvency_or_nclt"}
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
    """-> (fact items by list, copy-check log). `counters` keeps ids unique within the run."""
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
