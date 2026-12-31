"""Check the reader's extracted items, then turn them into the daily facts file (code decides, AD6).

check_chunk(): every item the reader wrote is validated against schema.json one by one; an invalid item is
reported and pages outside the paper are refused.

For each kept item the derived fields (gemini_import.py makes the copy check):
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

from news import validate
from news.validate import RED_FLAG_TYPES

LISTS = ["market_views", "views", "stock_calls", "company_news", "red_flags", "macro_figures"]
ITEM_DEF = {"market_views": "ai_market_view", "views": "ai_view", "stock_calls": "ai_stock_call",
            "company_news": "ai_company_news", "red_flags": "ai_red_flag", "macro_figures": "ai_macro_figure"}


class PagesRead(set):
    """The pages a reader reported as READ or NO_RELEVANT_CONTENT (a plain set, as before the 9 Dec 2026 audit),
    plus `.unreadable`: the pages it reported UNREADABLE. A page reported UNREADABLE is NOT read (OPS-03: it used
    to count as read, so a paper whose every page was unreadable was published as read in full). When a page has
    two notes the last one wins."""

    def __init__(self, status_by_page: dict | None = None):
        status_by_page = status_by_page or {}
        super().__init__(p for p, s in status_by_page.items() if s != "UNREADABLE")
        self.unreadable = {p for p, s in status_by_page.items() if s == "UNREADABLE"}
        self.reported = set(status_by_page)
        self.status = dict(status_by_page)                # page -> READ | NO_RELEVANT_CONTENT | UNREADABLE (05-2)


OPTIONAL_TOP = ("verify",)       # the verify record (D31, OPS-16) of old files, not an item list


def check_chunk(answer: dict, first: int, last: int) -> tuple[dict, list[str], set[int]]:
    """Validate one paper's extraction item by item. -> (kept items by list, problems, pages read).

    pages read = a PagesRead set: READ and NO_RELEVANT_CONTENT pages only; `.unreadable` holds the pages
    reported UNREADABLE and `.reported` every page with a valid note."""
    drops: list[str] = []
    kept = {k: [] for k in LISTS}
    top = {k: answer.get(k) for k in ["page_notes", *LISTS]}
    extra = [k for k in answer if k not in top and k not in OPTIONAL_TOP]
    if extra:
        drops.append(f"pages {first}-{last}: ignored unexpected top-level field(s) {', '.join(map(str, extra))[:80]}")
    notes: dict = {}
    for i, note in enumerate(top["page_notes"] or []):
        errs = validate.validate_def(note, "page_note")
        if errs or not first <= note["page"] <= last:
            drops.append(f"pages {first}-{last}: page_notes[{i}] dropped ({(errs or ['page outside chunk'])[0]})")
            continue
        notes[note["page"]] = note["status"]
    confirmed = PagesRead(notes)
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


# ---------------------------------------------------------------- grounding (audit 9 Dec 2026, OPS-08)


KIND_TAG = {"market_views": "market", "views": "view", "stock_calls": "call", "company_news": "news",
            "red_flags": "flag", "macro_figures": "macro"}
ALWAYS_HARD = {"auditor_resignation", "insolvency_or_nclt"}
# G351: '.5' (no zero in front) is 0.5; the dot of a short word ('Rs.500', 'No.5') is no decimal point
_NUM = r"[-−]?(?:\d[\d,]*(?:\.\d+)?|(?<![\w.])\.\d+)"
_RS_DOT = re.compile(r"\brs\s+\.\d", re.I)      # 'Rs .500': the dot of 'Rs.' or a decimal point - not known


def _to_float(tok: str) -> float | None:
    try:
        return float(tok.replace(",", "").replace("−", "-"))
    except ValueError:
        return None


_CUR = r"(?:rs\.?|₹|(?:us)?\$|£|€)?"
_NEGATIVE = re.compile(rf"^\s*(?:{_CUR}\s*[-−]\s*(?=\.?\d)|[-−]\s*{_CUR}\s*(?=\.?\d)|{_CUR}\s*\(\s*{_CUR}\s*[\d,.]+\s*%?\s*\))", re.I)
# AS-26: a dash right at the number (or at its currency sign) and not joined to a word, number or bracket before it
_SIGN = re.compile(r"(?<![\w)%/])[-−–](?=(?:(?:rs\.?|₹|(?:us)?\$|£|€)\s*)?\.?\d)", re.I)


def parse_number(text: str | None, *, price: bool = False) -> dict | None:
    """'Rs 1,250' -> SINGLE 1250.0; '1,240-1,260' or '1240 to 1260' -> RANGE; anything else UNPARSED.

    05-22: '-$5.8 billion' and '(5.2)%' are negative. price = a stock call's entry, target or stop: brackets or a
    dash before the currency sign are no minus there, and '2,540/2,600' is a range when the two are close (under
    1.5 times); for any other figure 'a / b' is two different figures (production / exports) = UNPARSED.
    AS-26: a sign at the number is kept after a label too ('GDP -1.2%', '(-1.2)', en dash as well); 'target - 500',
    'Nifty-50' and 'FY-26' have none. A price is never negative: '-770' = UNPARSED, the text says why.
    G351: '.5%' is 0.5; 'Rs .500' (0.5 or 500?) = UNPARSED."""
    if text is None:
        return None
    t = text.strip()[:60] or "?"
    s = t if price else re.sub(r"(?<![\w)%/])–(?=\.?\d)", "-", t)
    nums = re.findall(_NUM, s) if not _RS_DOT.search(s) else []
    rng = re.fullmatch(rf"\D*?({_NUM})\s*(?:-|–|—|to|/)\s*(?:rs\.?|₹)?\s*({_NUM})\D*", s, re.I)
    if rng and len(nums) == 2:
        lo, hi = _to_float(rng.group(1)), _to_float(rng.group(2))
        if "/" in t[rng.end(1):rng.start(2)] and not (price and lo and hi and 0 < max(lo, hi) / min(lo, hi) < 1.5):
            return {"text": t, "parse": "UNPARSED", "value": None, "low": None, "high": None}
        if lo is not None and hi is not None and not (price and min(lo, hi) < 0):
            return {"text": t, "parse": "RANGE", "value": None, "low": min(lo, hi), "high": max(lo, hi)}
    if len(nums) == 1:
        v = _to_float(nums[0])
        # a leading hyphen is a minus only when nothing but a currency sign / space comes before it (others: _SIGN)
        if v is not None and v < 0 and not re.match(r"^\s*(?:rs\.?|₹|\$)?\s*[-−]", t, re.I):
            v = -v
        if v is not None and v > 0 and not price and (_NEGATIVE.match(t) or _SIGN.search(t)):
            v = -v
        if v is not None and not (price and v < 0):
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
        return {"resolution": res, "entry": parse_number(fact.get("entry_text"), price=True),
                "target": parse_number(fact.get("target_text"), price=True),
                "stop_loss": parse_number(fact.get("stop_loss_text"), price=True)}
    if kind == "company_news":
        return {"resolution": res}
    return {"resolution": res, "hard_event": hard_event(fact),
            "adverse_type_known": fact["type"] in RED_FLAG_TYPES and fact["type"] != "other"}


