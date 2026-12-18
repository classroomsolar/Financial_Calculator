"""GR-3 (plan item 5, gap G170; register D96, D101): the Claude and the Gemini newspaper readers side by side.

RESEARCH ONLY - it changes nothing the engine publishes. Until the switch (GR-4) both readers read the same papers:
the Claude 09:30 reader publishes the edition <date>/facts_<date>.json on branch news-facts, and the Gemini reader
(GR-2) publishes gemini/<date>/facts_<date>.json + run_report_<date>.json beside it. For every date found there this
module matches the two files' facts by company + number + page and lists what each reader found and the other
missed - stock calls and red flags first - plus each side's unread pages and TOO_BIG files. Offline, stdlib only.

How a Claude item and a Gemini item are paired (one item pairs at most once; best pairs first):
  * same paper (an extra source MAG1..MAG9 is paired by its display name, as the two readers number them apart)
    and same kind (stock call, red flag, company news, macro figure, view, market view);
  * company: both names resolved -> the NSE symbols are equal; otherwise by name (legal words dropped, one name's
    words all inside the other's - "Tata Motors" never pairs with "Tata Steel"; the other side's resolved name
    counts too). Views and market views: their subject; macro figures: the figure's name (a shared word);
  * page within 1 (PAGE_TOL). A Claude text-route item (unit text_section) is compared by its PDF page
    (source.printed_page, the Drive page marker); without one its page is unknown and only company + number count.
    A constant page offset in one paper (at least OFFSET_MIN_PAIRS pairs, OFFSET_SHARE of them the same) is found
    first and applied, and said in the notes;
  * number: the printed numbers of entry / target / stop loss (stock calls), the value (macro figures) and the
    levels (market views), compared FIELD BY FIELD (AR-N39): a field agrees when both sides print the same set of
    numbers in it (exact, after the commas are dropped and the value rounded to 4 decimals). A pair is
    "action / type differs" when the stock-call action (BUY vs SELL) or the red-flag type differs, else
    "numbers differ" when any field differs, else "one-sided" when a field has numbers on one side only, else a
    match. Only a match counts as agree; the other three are found by both but count against the pass mark.
An item on a paper the other reader did not read (MISSING, FAILED, NOT_RUN, TOO_BIG) or on a page the other listed
as not read is "not comparable", never a miss. A day where only one reader published is listed, never counted.

A day counts (days / weekdays compared, readiness) only when at least one paper is READ or PARTIAL on both sides
(AR-N38): a no-upload day (every paper MISSING) is listed, never counted.

The report holds every date, the totals over the days both readers published and the count of weekdays compared;
GR-4 needs 3 weekdays (Jay's fast track of 18 Dec 2026, D135; was 5, D96) and Jay's yes. `gr4_pass` (AR-N40) checks
the D106 (3) pass mark over the last 3 counted weekdays with unrounded ratios (every paper fully read on all 3 days);
Jay still decides.

  python engine/research/reader_compare.py --facts-dir <news-facts checkout> [--out R.json] [--today YYYY-MM-DD]
                                           [--github-output F]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter
from pathlib import Path

SCHEMA_VERSION = "reader-compare-1.0"
GEMINI_MODE = "gemini_script"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
KIND_ORDER = ["stock_calls", "red_flags", "company_news", "macro_figures", "views", "market_views"]
ALL_KINDS = KIND_ORDER
COMPANY_KINDS = {"stock_calls", "red_flags", "company_news"}
NUMBER_FIELDS = {"stock_calls": ("entry_text", "target_text", "stop_loss_text"), "macro_figures": ("value_text",),
                 "market_views": ("levels_text",)}
SUBJECT_FIELD = {"macro_figures": "name", "views": "subject_text", "market_views": "market_text"}
NOTE_FIELD = {"stock_calls": "action", "red_flags": "type", "views": "stance", "market_views": "stance"}
PAGE_TOL = 1
OFFSET_MIN_PAIRS = 3
OFFSET_SHARE = 0.6
WEEKDAYS_TARGET = 3                # Jay's fast track 18 Dec 2026 (D135): 3 counted weekdays (was 5, D96 / D106 (3))
SUMMARY_CHARS = 100
LIST_CAP = 300
NOT_READ = {"MISSING", "FAILED", "NOT_RUN", "AMBIGUOUS"}
READ_STATES = {"READ", "PARTIAL"}                # AR-N38: a paper the reader actually read
# AR-N39: the note field compared between paired items (stock-call action, red-flag type)
COMPARED_NOTE = {"stock_calls": "action", "red_flags": "type"}
# AR-N40 / D106 (3): the GR-4 pass mark, as integer percentages compared without rounding
GR4_FOUND_MIN_PCT = 90
GR4_AGREE_MIN_PCT = 95
GR4_FULLY_READ_MIN_DAYS = 3        # D135: every paper fully read on all 3 days (was 4 of 5)
PAIR_BUCKETS = ("matched", "numbers_differ", "numbers_one_sided", "action_type_differs")
LEGAL = {"the", "ltd", "limited", "pvt", "private", "plc", "inc", "co", "company", "corp", "corporation", "and",
         "of", "ipo"}
STOP = {"the", "and", "for", "with", "from", "into", "per", "cent", "rate", "year", "india", "indian", "market",
        "markets", "sector", "stocks", "stock", "shares"}
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_WORD = re.compile(r"[a-z0-9]+")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ---------------------------------------------------------------- small helpers
def _words(text) -> list[str]:
    return _WORD.findall(str(text or "").lower().replace("&", " and ").replace("’", "'").replace("'s ", " "))


def name_core(text) -> frozenset:
    return frozenset(w for w in _words(text) if w not in LEGAL)


def subject_words(text) -> frozenset:
    """Words of 3+ letters that are not filler; a subject made only of short words ('US AI stocks') keeps those."""
    words = [w for w in _words(text) if w not in STOP]
    return frozenset(w for w in words if len(w) >= 3) or frozenset(w for w in words if len(w) >= 2)


def _field_numbers(text) -> list[float]:
    out: list[float] = []
    for tok in _NUM.findall(str(text or "")):
        try:
            v = round(float(tok.replace(",", "")), 4)
        except ValueError:
            continue
        if v not in out:
            out.append(v)
    return out


def field_numbers(fact: dict, kind: str) -> dict:
    """AR-N39: {number field: its numbers} - entry, target and stop are kept apart."""
    return {f: _field_numbers(fact.get(f)) for f in NUMBER_FIELDS.get(kind, ())}


def numbers(fact: dict, kind: str) -> list[float]:
    out: list[float] = []
    for vals in field_numbers(fact, kind).values():
        out.extend(v for v in vals if v not in out)
    return out


def ranges(nums) -> str:
    nums = sorted(set(n for n in nums if isinstance(n, int)))
    out, i = [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(str(nums[i]) if i == j else f"{nums[i]}-{nums[j]}")
        i = j + 1
    return ", ".join(out)


def _pct(a: int, b: int):
    return round(100.0 * a / b, 1) if b else None


def _is_weekday(date: str) -> bool:
    try:
        return dt.date.fromisoformat(date).weekday() < 5
    except ValueError:
        return False


# ---------------------------------------------------------------- one file -> papers and items
def _paper_key(code: str, extra_names: dict) -> str:
    if code in extra_names:
        return "EX:" + " ".join(_words(extra_names[code]))
    return code


def _unread_text(unconf: list, missing: list, unit: str) -> str:
    """Unread pages as shown: unconfirmed pages / sections, plus the PDF pages the Drive text skipped (NF-2)."""
    if not missing:
        return ranges(unconf)
    if not unconf or "section" not in unit:
        return ranges(list(unconf) + list(missing))
    return f"{ranges(unconf)} (text sections); {ranges(missing)} (PDF pages)"


def _papers(doc: dict, report: dict | None) -> tuple[dict, dict]:
    """-> ({paper key: info}, {extra code: name}). info: status, display code, unread pages, too_big, ..."""
    extra_names = {e.get("paper"): e.get("name") or e.get("paper") for e in (doc.get("extra_sources") or [])
                   if isinstance(e, dict) and e.get("paper")}
    blocks: dict = {}
    for b in (report or {}).get("unread_blocks") or []:
        if isinstance(b, dict) and b.get("first") is not None:
            blocks.setdefault(b.get("code"), []).append(f"{b['first']}-{b.get('last', b['first'])} "
                                                        f"{str(b.get('reason') or '').strip()[:40]}".strip())
    out = {}
    for p in list(doc.get("papers") or []) + list(doc.get("extra_sources") or []):
        if not isinstance(p, dict) or not p.get("paper"):
            continue
        note = str(p.get("note") or "")
        unit = p.get("unit") or "pages"
        unconf = [n for n in (p.get("pages_unconfirmed") or []) if isinstance(n, int)]
        # NF-2 (G003, D102): PDF pages the Claude reader's Drive text skipped (`pages_missing`, from Drive's page
        # markers) were never seen - not read, like an unconfirmed page (rule (5) of D101)
        missing = [n for n in (p.get("pages_missing") or []) if isinstance(n, int) and not isinstance(n, bool)]
        out[_paper_key(p["paper"], extra_names)] = {
            "code": p["paper"], "name": p.get("name"), "status": p.get("status"), "pages_total": p.get("pages_total"),
            "pages_read": p.get("pages_read"), "pages_unreadable": p.get("pages_unreadable"),
            "unit": unit, "unread_pages": _unread_text(unconf, missing, unit),
            "unread_set": (set(unconf) if "section" not in unit else set()) | set(missing),
            "too_big": bool(re.search(r"too[_ ]big", note, re.I)), "note": note[:160] or None,
            "unread_blocks": blocks.get(p["paper"], [])}
    return out, extra_names


def _items(doc: dict, extra_names: dict) -> list[dict]:
    out = []
    for kind in KIND_ORDER:
        for it in (doc.get("items") or {}).get(kind) or []:
            if not isinstance(it, dict):
                continue
            src, fact = it.get("source") or {}, it.get("fact") or {}
            res = (it.get("derived") or {}).get("resolution") or {}
            unit = src.get("unit") or "pdf_page"
            page = src.get("page")
            if unit == "text_section":
                page = src.get("printed_page") if isinstance(src.get("printed_page"), int) else None
            company = fact.get("company_text") if kind in COMPANY_KINDS else None
            subject = fact.get(SUBJECT_FIELD[kind]) if kind in SUBJECT_FIELD else None
            names = {name_core(company)} | ({name_core(res.get("matched_name"))} if res.get("matched_name") else set())
            out.append({
                "kind": kind, "paper": _paper_key(src.get("paper"), extra_names), "code": src.get("paper"),
                "page": page if isinstance(page, int) and not isinstance(page, bool) else None,
                "page_cited": src.get("page"), "unit": unit, "id": it.get("id"), "company_text": company,
                "subject_text": subject, "symbol": res.get("nse_symbol"), "resolved": bool(res.get("nse_symbol")),
                "ticker": str(fact.get("ticker_text") or "").strip().upper() or None,
                "names": [n for n in names if n], "subject": subject_words(subject),
                "numbers": numbers(fact, kind), "fields": field_numbers(fact, kind),
                "note": fact.get(NOTE_FIELD.get(kind, "")) if kind in NOTE_FIELD else None,
                "summary": str(fact.get("summary") or "")[:SUMMARY_CHARS]})
    return out


# ---------------------------------------------------------------- pairing rules
def same_company(a: dict, b: dict) -> str | None:
    """-> 'symbol' | 'name' | None."""
    if a["kind"] not in COMPANY_KINDS:
        if a["kind"] == "macro_figures":
            return "name" if a["subject"] & b["subject"] else None
        shared = a["subject"] & b["subject"]
        small = min(len(a["subject"]), len(b["subject"]))
        return "name" if shared and small and len(shared) / small >= 0.5 else None
    if a["resolved"] and b["resolved"]:
        return "symbol" if a["symbol"] == b["symbol"] else None
    if a["ticker"] and a["ticker"] == b["ticker"]:
        return "name"
    for x in a["names"]:
        for y in b["names"]:
            small, big = (x, y) if len(x) <= len(y) else (y, x)
            if small and small == big:          # RU-1 lead fix (G259): identical names pair even when short (TVS, GMR)
                return "name"
            if small and small <= big and any(len(w) >= 4 for w in small):
                return "name"
    return None


def similarity(a: dict, b: dict) -> float:
    """Tie-break between pairs that pass the rules: the share of words the two names / subjects have in common."""
    xs = [a["subject"]] if a["kind"] not in COMPANY_KINDS else a["names"]
    ys = [b["subject"]] if b["kind"] not in COMPANY_KINDS else b["names"]
    best = 0.0
    for x in xs:
        for y in ys:
            if x | y:
                best = max(best, len(x & y) / len(x | y))
    return round(best, 4)


def _field_state(x: list, y: list) -> str:
    if x and y:
        return "agree" if set(x) == set(y) else "differ"
    return "one_side" if (x or y) else "none"


def field_states(a: dict, b: dict) -> dict:
    """AR-N39 (Check 2): each number field on its own - one shared number no longer makes the pair agree."""
    return {f: _field_state(a["fields"].get(f) or [], b["fields"].get(f) or [])
            for f in NUMBER_FIELDS.get(a["kind"], ())}


def number_state(a: dict, b: dict) -> str:
    states = set(field_states(a, b).values())
    for s in ("differ", "one_side", "agree"):
        if s in states:
            return s
    return "none"


def _norm_note(v):
    return str(v).strip().upper() if v is not None and str(v).strip() else None


def pair_state(a: dict, b: dict) -> str:
    """AR-N39: 'action_differs' (stock-call action / red-flag type) first, then the number state."""
    if a["kind"] in COMPARED_NOTE:
        x, y = _norm_note(a["note"]), _norm_note(b["note"])
        if x and y and x != y:
            return "action_differs"
    return number_state(a, b)


def _offsets(cl: list[dict], gm: list[dict]) -> dict:
    deltas: dict = {}
    for a in cl:
        for b in gm:
            if (a["paper"] == b["paper"] and a["kind"] == b["kind"] and a["page"] is not None and b["page"] is not None
                    and same_company(a, b) and number_state(a, b) != "differ"):
                deltas.setdefault(a["paper"], []).append(b["page"] - a["page"])
    out = {}
    for paper, ds in deltas.items():
        (d, n), = Counter(ds).most_common(1)
        if d != 0 and abs(d) > PAGE_TOL and len(ds) >= OFFSET_MIN_PAIRS and n / len(ds) >= OFFSET_SHARE:
            out[paper] = d
    return out


def _pair(cl: list[dict], gm: list[dict], offsets: dict) -> list[tuple]:
    cands = []
    for i, a in enumerate(cl):
        for j, b in enumerate(gm):
            if a["paper"] != b["paper"] or a["kind"] != b["kind"]:
                continue
            how = same_company(a, b)
            if not how:
                continue
            if a["page"] is None or b["page"] is None:
                dist, page_known = 0, False
            else:
                dist, page_known = abs(b["page"] - offsets.get(a["paper"], 0) - a["page"]), True
                if dist > PAGE_TOL:
                    continue
            ns = pair_state(a, b)
            rank = {"agree": 0, "none": 1, "one_side": 1, "differ": 2, "action_differs": 3}[ns]
            cands.append((rank, dist, -similarity(a, b), 0 if page_known else 1, i, j, how, ns, page_known))
    cands.sort()
    used_c, used_g, pairs = set(), set(), []
    for rank, dist, _sim, _pk, i, j, how, ns, page_known in cands:
        if i in used_c or j in used_g:
            continue
        used_c.add(i)
        used_g.add(j)
        pairs.append((i, j, how, ns, page_known))
    return pairs


# ---------------------------------------------------------------- one day
def _public(it: dict) -> dict:
    return {k: it[k] for k in ("kind", "code", "page", "page_cited", "unit", "id", "company_text", "subject_text",
                               "symbol", "numbers", "note", "summary")}


def _side_paper(info: dict | None) -> dict:
    if info is None:
        return {"status": None, "pages_total": None, "pages_read": None, "pages_unreadable": None, "unit": None,
                "unread_pages": "", "too_big": False, "unread_blocks": [], "note": None}
    return {k: info[k] for k in ("status", "pages_total", "pages_read", "pages_unreadable", "unit", "unread_pages",
                                 "too_big", "unread_blocks", "note")}


def _readable(info: dict | None, page) -> bool:
    if info is None or info["status"] in NOT_READ or info["too_big"]:
        return False
    return not (page is not None and page in info["unread_set"])


def _gemini_not_fully_read(pc: dict, pg: dict) -> list[str]:
    """AR-N40 / D106 (3) 'every paper fully read': the Gemini papers with unread pages, TOO_BIG, a status other than
    READ, or MISSING while the Claude reader read it. A paper neither reader had (not uploaded) is no fault."""
    out = []
    for key in dict.fromkeys([*pc, *pg]):
        c, g = pc.get(key), pg.get(key)
        code = (g or c)["code"] if not key.startswith("EX:") else key[3:]
        c_read = bool(c) and c["status"] in READ_STATES
        if g is None:
            if c_read:
                out.append(f"{code}: not in the Gemini file (the Claude reader read it)")
        elif g["too_big"]:
            out.append(f"{code}: TOO_BIG")
        elif g["status"] == "READ":
            if g["unread_set"] or g["unread_blocks"]:
                out.append(f"{code}: unread pages {g['unread_pages'] or ', '.join(g['unread_blocks'])}")
        elif g["status"] == "MISSING":
            if c_read:
                out.append(f"{code}: MISSING (the Claude reader read it)")
        else:
            out.append(f"{code}: {g['status']}" + (f", unread pages {g['unread_pages']}" if g["unread_pages"] else ""))
    return out


def compare_day(date: str, claude: dict | None, gemini: dict | None, gemini_report: dict | None) -> dict:
    day = {"date": date, "weekday": _is_weekday(date), "state": None, "counted": False,
           "gemini_fully_read": False, "gemini_not_fully_read": [],
           "claude_status": (claude or {}).get("status"), "gemini_status": (gemini or {}).get("status"),
           "gemini_state": (gemini_report or {}).get("gemini_state"), "papers": [], "page_offsets": {}, "kinds": {},
           "unresolved": {"claude": 0, "gemini": 0}, "only_claude": [], "only_gemini": [], "numbers_differ": [],
           "numbers_one_sided": [], "action_type_differs": [],
           "gemini_on_papers_claude_did_not_read": [], "notes": []}
    if claude is None or gemini is None:
        day["state"] = "NEITHER" if claude is None and gemini is None else ("CLAUDE_ONLY" if gemini is None
                                                                             else "GEMINI_ONLY")
        if day["state"] != "NEITHER":
            day["notes"].append(f"only the {'Claude' if gemini is None else 'Gemini'} reader published for {date}: "
                                "not compared, not counted")
        return day
    day["state"] = "BOTH"
    pc, ex_c = _papers(claude, None)
    pg, ex_g = _papers(gemini, gemini_report)
    for key in list(dict.fromkeys([*pc, *pg])):
        c, g = pc.get(key), pg.get(key)
        day["papers"].append({"paper": (c or g)["code"] if not key.startswith("EX:") else key[3:],
                              "claude": _side_paper(c), "gemini": _side_paper(g)})
    # AR-N38 (Check 2; D101 (1), Plan P3): a day counts only when at least one paper is READ or PARTIAL on both
    # sides - a no-upload day (both NO_PAPERS, every paper MISSING) is listed, never counted
    day["counted"] = any((pc[k]["status"] in READ_STATES) and (pg.get(k) or {}).get("status") in READ_STATES
                         for k in pc)
    if not day["counted"]:
        day["notes"].append("no paper READ or PARTIAL by both readers (no upload?): listed, not counted")
    day["gemini_not_fully_read"] = _gemini_not_fully_read(pc, pg)
    day["gemini_fully_read"] = not day["gemini_not_fully_read"]
    cl, gm = _items(claude, ex_c), _items(gemini, ex_g)
    day["unresolved"] = {"claude": sum(1 for x in cl if x["kind"] in COMPANY_KINDS and not x["resolved"]),
                         "gemini": sum(1 for x in gm if x["kind"] in COMPANY_KINDS and not x["resolved"])}
    offsets = _offsets(cl, gm)
    day["page_offsets"] = {(pc.get(k) or pg.get(k) or {"code": k})["code"]: v for k, v in offsets.items()}
    for k, v in day["page_offsets"].items():
        day["notes"].append(f"{k}: Gemini pages are {v:+d} from Claude's in this paper - offset applied")
    pairs = _pair(cl, gm, offsets)
    kinds = {k: {"claude": 0, "gemini": 0, "matched": 0, "matched_by_name": 0, "matched_page_unknown": 0,
                 "numbers_differ": 0, "numbers_one_sided": 0, "action_type_differs": 0, "only_claude": 0,
                 "only_gemini": 0, "not_comparable_claude": 0, "not_comparable_gemini": 0} for k in KIND_ORDER}
    for x in cl:
        kinds[x["kind"]]["claude"] += 1
    for x in gm:
        kinds[x["kind"]]["gemini"] += 1
    pc_i, pg_j = set(), set()
    for i, j, how, ns, page_known in pairs:
        a, b = cl[i], gm[j]
        pc_i.add(i)
        pg_j.add(j)
        k = kinds[a["kind"]]
        # AR-N39: only a full agreement is a match; the other three buckets are found by both but not agree
        bucket = {"differ": "numbers_differ", "one_side": "numbers_one_sided",
                  "action_differs": "action_type_differs"}.get(ns)
        if bucket:
            k[bucket] += 1
            day[bucket].append({"kind": a["kind"], "claude": _public(a), "gemini": _public(b),
                                "fields": field_states(a, b)})
            continue
        k["matched"] += 1
        k["matched_by_name"] += how == "name"
        k["matched_page_unknown"] += not page_known
    for i, a in enumerate(cl):
        if i in pc_i:
            continue
        g_info = pg.get(a["paper"])
        g_page = a["page"] + offsets.get(a["paper"], 0) if a["page"] is not None else None
        if _readable(g_info, g_page):
            kinds[a["kind"]]["only_claude"] += 1
            day["only_claude"].append(_public(a))
        else:
            kinds[a["kind"]]["not_comparable_claude"] += 1
    for j, b in enumerate(gm):
        if j in pg_j:
            continue
        c_info = pc.get(b["paper"])
        c_page = b["page"] - offsets.get(b["paper"], 0) if b["page"] is not None else None
        if _readable(c_info, c_page):
            kinds[b["kind"]]["only_gemini"] += 1
            day["only_gemini"].append(_public(b))
        else:
            kinds[b["kind"]]["not_comparable_gemini"] += 1
            if c_info is None or c_info["status"] in NOT_READ:
                day["gemini_on_papers_claude_did_not_read"].append(_public(b))
    day["kinds"] = {k: _rates(v) for k, v in kinds.items()}
    for key in ("only_claude", "only_gemini", "numbers_differ", "numbers_one_sided", "action_type_differs",
                "gemini_on_papers_claude_did_not_read"):
        if len(day[key]) > LIST_CAP:
            day["notes"].append(f"{key}: {len(day[key])} items, first {LIST_CAP} listed (counts are complete)")
            day[key] = day[key][:LIST_CAP]
    return day


def _rates(k: dict) -> dict:
    found_g = sum(k.get(b, 0) for b in PAIR_BUCKETS)       # AR-N39: every pair is found by both
    k["gemini_found_pct"] = _pct(found_g, found_g + k["only_claude"])
    k["claude_found_pct"] = _pct(found_g, found_g + k["only_gemini"])
    k["number_agree_pct"] = _pct(k["matched"], found_g)
    return k


# ---------------------------------------------------------------- AR-N40: the D106 (3) pass mark
def _ratio(num: int, den: int) -> dict:
    return {"numerator": num, "denominator": den, "ratio": (num / den) if den else None}


def _at_least(r: dict, pct: int) -> bool:
    """Exact integer test num / den >= pct / 100 - never on a rounded percentage (359/399 is not 90%)."""
    return bool(r["denominator"]) and r["numerator"] * 100 >= pct * r["denominator"]


def gr4_pass(days: list[dict]) -> dict:
    """AR-N40 (Check 2; D106 (3), Plan P3; D135 fast track): the GR-4 pass mark over the LAST 3 COUNTED weekdays only,
    with unrounded ratios and each criterion true / false. 'met' needs 3 counted weekdays and every criterion."""
    window = sorted((d for d in days if d.get("counted") and d.get("weekday")), key=lambda d: d["date"])
    window = window[-WEEKDAYS_TARGET:]
    s = {k: {f: sum(d["kinds"][k].get(f, 0) for d in window) for f in ("matched", "only_claude", *PAIR_BUCKETS[1:])}
         for k in ("stock_calls", "red_flags")}
    sc, rf = s["stock_calls"], s["red_flags"]
    found = sum(sc[b] for b in PAIR_BUCKETS)
    gemini_found, number_agree = _ratio(found, found + sc["only_claude"]), _ratio(sc["matched"], found)
    not_full = [d["date"] for d in window if not d.get("gemini_fully_read")]
    full_days = len(window) - len(not_full)
    criteria = {
        "red_flags_only_claude_zero": rf["only_claude"] == 0,
        # AR-N39: a wrong red-flag type counts against the pass mark (Gemini found the flag but called it wrong)
        "red_flags_type_differs_zero": rf["action_type_differs"] == 0,
        "stock_calls_gemini_found_ge_0_90": _at_least(gemini_found, GR4_FOUND_MIN_PCT),
        "stock_calls_number_agree_ge_0_95": _at_least(number_agree, GR4_AGREE_MIN_PCT),
        "papers_fully_read_on_every_day": full_days >= GR4_FULLY_READ_MIN_DAYS}
    enough = len(window) >= WEEKDAYS_TARGET
    return {"window": [d["date"] for d in window], "weekdays_in_window": len(window), "enough_days": enough,
            "red_flags": {"only_claude": rf["only_claude"], "action_type_differs": rf["action_type_differs"],
                          "matched": rf["matched"]},
            "stock_calls": {"gemini_found": gemini_found, "number_agree": number_agree,
                            "matched": sc["matched"], "numbers_differ": sc["numbers_differ"],
                            "numbers_one_sided": sc["numbers_one_sided"],
                            "action_type_differs": sc["action_type_differs"], "only_claude": sc["only_claude"]},
            "papers_fully_read": {"days": full_days, "of": len(window), "dates_not_fully_read": not_full},
            "thresholds": {"gemini_found_min": GR4_FOUND_MIN_PCT / 100, "number_agree_min": GR4_AGREE_MIN_PCT / 100,
                           "fully_read_min_days": GR4_FULLY_READ_MIN_DAYS, "weekdays": WEEKDAYS_TARGET},
            "criteria": criteria, "met": enough and all(criteria.values()),
            "not_computed": "D106 (3) also asks that every miss has a known cause the RU-1 script update fixes: "
                            "read the per-day lists"}


# ---------------------------------------------------------------- the news-facts folder
def _load(path: Path, who: str, notes: list) -> dict | None:
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        notes.append(f"{path.name} ({who}) not readable: {str(e)[:60]} - treated as not published")
        return None
    if not isinstance(doc, dict):
        notes.append(f"{path.name} ({who}) not readable: not a JSON object - treated as not published")
        return None
    return doc


def compare_dir(facts_dir, today: str | None = None) -> dict:
    base = Path(facts_dir)
    today = today or dt.datetime.now(IST).date().isoformat()
    def date_dirs(folder: Path) -> set:
        return {p.name for p in folder.iterdir() if p.is_dir() and DATE_RE.match(p.name)} if folder.is_dir() else set()

    dates = sorted(date_dirs(base) | date_dirs(base / "gemini"))
    days = []
    for d in dates:
        notes: list = []
        c = _load(base / d / f"facts_{d}.json", "Claude", notes)
        if c is not None and c.get("mode") == GEMINI_MODE:        # after GR-4 the edition itself is Gemini's
            notes.append(f"{d}/facts_{d}.json is mode {GEMINI_MODE}, not the Claude reader - Claude side absent")
            c, g_edition = None, c
        else:
            g_edition = None
        g = _load(base / "gemini" / d / f"facts_{d}.json", "Gemini", notes) or g_edition
        r = (_load(base / "gemini" / d / f"run_report_{d}.json", "Gemini run report", notes)
             or (_load(base / d / f"run_report_{d}.json", "Gemini run report", notes) if g_edition else None))
        day = compare_day(d, c, g, r)
        day["notes"] = notes + day["notes"]
        days.append(day)
    both = [d for d in days if d["state"] == "BOTH"]
    counted = [d for d in both if d["counted"]]          # AR-N38: no-upload days never count
    total = {k: {f: sum(d["kinds"][k][f] for d in both) for f in
                 ("claude", "gemini", "matched", "matched_by_name", "matched_page_unknown", "numbers_differ",
                  "numbers_one_sided", "action_type_differs", "only_claude", "only_gemini", "not_comparable_claude",
                  "not_comparable_gemini")} for k in KIND_ORDER}
    total = {k: _rates(v) for k, v in total.items()}
    wk = sum(1 for d in counted if d["weekday"])
    passmark = gr4_pass(days)
    t = next((d for d in days if d["date"] == today), None)
    return {"schema_version": SCHEMA_VERSION, "research_only": True,
            "generated_at_ist": dt.datetime.now(IST).isoformat(timespec="seconds"),
            "rules": {"page_tolerance": PAGE_TOL, "offset_min_pairs": OFFSET_MIN_PAIRS, "offset_share": OFFSET_SHARE,
                      "number_fields": {k: list(v) for k, v in NUMBER_FIELDS.items()}},
            "today": {"date": today, "state": t["state"] if t else "NEITHER"},
            "days_compared": len(counted), "days_both_published": len(both), "weekdays_compared": wk,
            "weekdays_target": WEEKDAYS_TARGET, "ready_for_gr4_review": wk >= WEEKDAYS_TARGET,
            "gr4_note": (f"{wk} of {WEEKDAYS_TARGET} weekdays compared (a day with no paper read by both readers "
                         f"does not count). D106 (3) pass mark over the last {passmark['weekdays_in_window']} counted "
                         f"weekdays: {'MET' if passmark['met'] else 'NOT MET'} (gr4_pass; the rounded % in 'total' "
                         "are for display only). Jay reads the counts and decides the switch (GR-4, D96)."),
            "gr4_pass": passmark, "total": total, "dates": days}


# ---------------------------------------------------------------- CLI
def table(rep: dict) -> str:
    lines = [f"{'date':<12}{'state':<13}{'kind':<15}{'claude':>7}{'gemini':>7}{'match':>6}{'differ':>7}"
             f"{'only C':>7}{'only G':>7}{'G found %':>10}"]
    for d in rep["dates"] + [{"date": "TOTAL", "state": f"{rep['weekdays_compared']}/{rep['weekdays_target']} wkdays",
                              "kinds": rep["total"]}]:
        if not d["kinds"]:
            lines.append(f"{d['date']:<12}{d['state']:<13}")
            continue
        for k in KIND_ORDER:
            c = d["kinds"][k]
            pct = "-" if c["gemini_found_pct"] is None else f"{c['gemini_found_pct']:.1f}"
            lines.append(f"{d['date']:<12}{d['state']:<13}{k:<15}{c['claude']:>7}{c['gemini']:>7}{c['matched']:>6}"
                         f"{c['numbers_differ']:>7}{c['only_claude']:>7}{c['only_gemini']:>7}{pct:>10}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="GR-3: the Claude and Gemini newspaper readers side by side (research)")
    ap.add_argument("--facts-dir", required=True, help="a checkout of branch news-facts")
    ap.add_argument("--out")
    ap.add_argument("--today", help="IST date YYYY-MM-DD (default: today in IST)")
    ap.add_argument("--github-output")
    a = ap.parse_args(argv)
    rep = compare_dir(a.facts_dir, a.today)
    if a.out:
        Path(a.out).write_text(json.dumps(rep, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if a.github_output:
        with open(a.github_output, "a", encoding="utf-8") as fh:
            fh.write(f"today_state={rep['today']['state']}\n")
            fh.write(f"weekdays_compared={rep['weekdays_compared']}\n")
    print(table(rep))
    for d in rep["dates"]:
        for n in d["notes"]:
            print(f"note {d['date']}: {n}")
    print(rep["gr4_note"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
