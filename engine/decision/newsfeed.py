"""Newspaper facts (Step 2B, branch `news-facts`) -> latest.json 2.1 newspapers, newspaper_views,
market_outlook, sector_views, and the stock calls the scorecard tracks.

Branch layout (engine/news/session_mode.py publish): <D>/facts_<D>.json and <D>/run_report_<D>.json.
A missing or late facts file is a STATUS (each paper NOT_RUN or the report's own status), never a crash
and never "no red flags" (PROJECT_MASTER section 13).

Mappings (contract website/data/contract_latest_2_1.json, newspaper_views description):
  stock_calls[]   -> STOCK_CALL (symbol = derived.resolution.nse_symbol, call = fact.action mapped to the
                     contract enum, entry/target/stop_loss = derived parsed SINGLE values)
  market_views[]  -> MARKET_VIEW, and together -> market_outlook (D19: context only)
  views[]         -> SECTOR_VIEW, and the ones mapped to an NSE sector/industry -> sector_views (D19)
  company_news[]  -> COMPANY_NEWS      macro_figures[] -> MACRO
  red_flags[]     -> NOT here: they go through engine/redflags (contract C4) into red_flags.
Extra sources (W6, news-facts-1.1: magazines and other files, codes MAG1..MAG9) are NOT shown in
newspaper_views, market_outlook or sector_views (the latest.json 2.1 contract allows only FE, ET, Mint, BS
there, C1); they reach the engine through the scorecard (calls_from keeps every source), the red-flag
adapter (C4) and the W6 outputs engine/news/stock_layer.py and engine/news/themes.py.
Summaries are the reader's own-words summaries (already copy-checked, 40 words or fewer); items whose
summary was removed by the copy check get a fixed template sentence instead (never paper text).
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

PAPERS = ("FE", "ET", "Mint", "BS")
PAPER_NAMES = {"FE": "Financial Express", "ET": "Economic Times", "Mint": "Mint", "BS": "Business Standard"}
KIND = "newspaper_facts"
SCHEMA = "news-facts-1.1"
SCHEMAS = ("news-facts-1.0", "news-facts-1.1")     # 1.1 (W6) adds extra sources; both are read

# fact.action (2B schema) -> contract call enum; the original is kept in call_text when it differs.
CALL_MAP = {"BUY": "BUY", "SELL": "SELL", "HOLD": "HOLD", "ACCUMULATE": "ACCUMULATE", "REDUCE": "REDUCE",
            "ADD": "ACCUMULATE", "BOOK_PROFIT": "REDUCE", "AVOID": None, "OTHER": None}
# direction for the scorecard (D18): +1 bullish, -1 bearish, 0 not scored
DIRECTION = {"BUY": 1, "ACCUMULATE": 1, "ADD": 1, "SELL": -1, "REDUCE": -1, "BOOK_PROFIT": -1, "AVOID": -1,
             "HOLD": 0, "OTHER": 0}
STANCE_VIEW = {"BULLISH": "POSITIVE", "BEARISH": "NEGATIVE", "NEUTRAL": "NEUTRAL", "MIXED": "NEUTRAL",
               "NOT_STATED": "NEUTRAL"}
MAX_WORDS = 40


def _words(s: str | None, n: int = MAX_WORDS) -> str | None:
    if not s:
        return None
    w = str(s).split()
    return " ".join(w[:n])


def facts_path(root, day: str) -> Path:
    return Path(root) / day / f"facts_{day}.json"


def report_path(root, day: str) -> Path:
    return Path(root) / day / f"run_report_{day}.json"


def load_day(root, day: str) -> tuple[dict | None, dict | None, str | None]:
    """-> (facts doc or None, run report or None, error)."""
    if root is None:
        return None, None, "news-facts branch not available to this run"
    fp, rp = facts_path(root, day), report_path(root, day)
    rep = None
    if rp.exists():
        try:
            rep = json.loads(rp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            rep = None
    if not fp.exists():
        return None, rep, f"no facts file for {day} on branch news-facts (reader did not run, failed or was late)"
    try:
        doc = json.loads(fp.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return None, rep, f"unreadable facts file {fp.name}: {e}"[:200]
    if doc.get("kind") != KIND or doc.get("schema_version") not in SCHEMAS or doc.get("date") != day:
        return None, rep, f"{fp.name} is not a news-facts-1.0 facts file (nor news-facts-1.1) for {day}"
    if not isinstance(doc.get("items"), dict) or not isinstance(doc.get("papers"), list):
        return None, rep, f"{fp.name} has no items/papers"
    return doc, rep, None


def available_days(root) -> list[str]:
    if root is None or not Path(root).exists():
        return []
    out = []
    for p in Path(root).iterdir():
        if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name) and facts_path(root, p.name).exists():
            out.append(p.name)
    return sorted(out)


def newspapers_section(day: str, doc: dict | None, rep: dict | None, err: str | None) -> dict:
    src = (doc or {}).get("papers") or (rep or {}).get("papers") or []
    by = {p.get("paper"): p for p in src if isinstance(p, dict)}
    counts = {p: 0 for p in PAPERS}
    for lst in ((doc or {}).get("items") or {}).values():
        for it in lst or []:
            pp = ((it or {}).get("source") or {}).get("paper")
            if pp in counts:
                counts[pp] += 1
    out = []
    for p in PAPERS:
        r = by.get(p)
        if r is None:
            status = "NOT_RUN"
            note = err or "reader did not report this paper"
            out.append({"paper": p, "name": PAPER_NAMES[p], "status": status, "pages_read": 0, "pages_total": None,
                        "items_extracted": 0, "note": _words(note, 60)})
            continue
        row = {"paper": p, "name": PAPER_NAMES[p], "status": r.get("status") or "NOT_RUN",
               "pages_read": int(r.get("pages_read") or 0), "pages_total": r.get("pages_total"),
               "items_extracted": counts[p] if doc else 0, "note": r.get("note")}
        if r.get("pages_unconfirmed"):
            row["pages_unconfirmed"] = list(r["pages_unconfirmed"])
        if doc is None and row["status"] == "READ":
            row["status"], row["note"] = "FAILED", (err or "facts file missing")
        out.append(row)
    return {"date": day, "papers": out}


def status_entry(day: str, doc, rep, err) -> dict:
    """ok = every paper READ; stale = some READ/PARTIAL; failed = no facts file or no paper read."""
    if doc is not None:
        sts = [(p or {}).get("status") for p in doc.get("papers") or []]
        if sts and all(s == "READ" for s in sts):
            return {"status": "ok", "error": None, "asof": day}
        if any(s in ("READ", "PARTIAL") for s in sts):
            return {"status": "stale", "error": f"reader status {doc.get('status')} (see newspapers)", "asof": day}
        return {"status": "failed", "error": f"facts file for {day} has no paper read (reader status "
                                             f"{doc.get('status')})", "asof": day}
    return {"status": "failed", "error": err, "asof": None}


def any_paper_read(section: dict) -> bool:
    return any(p["status"] in ("READ", "PARTIAL") for p in section["papers"])


def _c1(it) -> bool:
    """True for an item from one of the four newspapers (contract C1); False for an extra source (MAG<n>)."""
    return ((it or {}).get("source") or {}).get("paper") in PAPERS


def _num(parsed) -> float | None:
    if isinstance(parsed, dict) and parsed.get("parse") == "SINGLE" and isinstance(parsed.get("value"), (int, float)):
        return float(parsed["value"])
    return None


def _slug(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


def source_id(expert, firm, paper) -> str:
    if not expert and not firm:
        return f"unattributed-{paper}"
    return f"{_slug(expert) or 'none'}--{_slug(firm) or 'none'}"


def _summary(it: dict, fallback: str) -> str:
    return _words((it.get("fact") or {}).get("summary")) or fallback


def views_for_day(doc: dict | None, next_open: str | None) -> list[dict]:
    """newspaper_views[] for one facts file (today's)."""
    if not doc:
        return []
    items = {k: [it for it in (v or []) if _c1(it)] for k, v in doc["items"].items()}
    out = []
    for it in items.get("stock_calls") or []:
        f, d, s = it["fact"], it.get("derived") or {}, it["source"]
        sym = ((d.get("resolution") or {}).get("nse_symbol")) or None
        call = CALL_MAP.get(f.get("action"))
        row = {"id": it["id"], "paper": s["paper"], "page": s.get("page"), "kind": "STOCK_CALL", "symbol": sym,
               "resolved": sym is not None, "company_text": f.get("company_text"), "call": call,
               "entry": _num(d.get("entry")), "target": _num(d.get("target")), "stop_loss": _num(d.get("stop_loss")),
               "horizon": f.get("horizon_text"), "expert": f.get("expert_name"), "firm": f.get("firm"),
               "source_id": source_id(f.get("expert_name"), f.get("firm"), s["paper"]),
               "summary": _summary(it, f"{s['paper']} p.{s.get('page')}: {f.get('action')} call on "
                                       f"{f.get('company_text')} (summary removed by the copy check)."),
               "tracked_from": (f"next open {next_open}" if sym and DIRECTION.get(f.get("action")) and next_open
                                else None)}
        if call != f.get("action"):
            row["call_text"] = f.get("action")
        out.append(row)
    for kind, key, subj in (("MARKET_VIEW", "market_views", "market_text"), ("SECTOR_VIEW", "views", "subject_text")):
        for it in items.get(key) or []:
            f, s = it["fact"], it["source"]
            out.append({"id": it["id"], "paper": s["paper"], "page": s.get("page"), "kind": kind, "symbol": None,
                        "resolved": False, "company_text": None, "expert": f.get("expert_name"),
                        "firm": f.get("firm"), "horizon": f.get("horizon_text"),
                        "summary": _summary(it, f"{s['paper']} p.{s.get('page')}: {f.get('stance')} view on "
                                                f"{f.get(subj)}.")})
    for it in items.get("company_news") or []:
        f, d, s = it["fact"], it.get("derived") or {}, it["source"]
        sym = ((d.get("resolution") or {}).get("nse_symbol")) or None
        out.append({"id": it["id"], "paper": s["paper"], "page": s.get("page"), "kind": "COMPANY_NEWS", "symbol": sym,
                    "resolved": sym is not None, "company_text": f.get("company_text"),
                    "summary": _summary(it, f"{s['paper']} p.{s.get('page')}: {f.get('category')} news "
                                            f"({str(f.get('sentiment')).lower()}) about {f.get('company_text')}.")})
    for it in items.get("macro_figures") or []:
        f, s = it["fact"], it["source"]
        out.append({"id": it["id"], "paper": s["paper"], "page": s.get("page"), "kind": "MACRO", "symbol": None,
                    "resolved": False, "company_text": None,
                    "summary": _summary(it, f"{s['paper']} p.{s.get('page')}: {f.get('name')} "
                                            f"{f.get('value_text')} {f.get('period_text') or ''}".strip() + ".")})
    return out


OUTLOOK_SUMMARY_CHARS = 320        # contract market_outlook.summary maxLength (latest21.TEXT_LIMITS["summary"])
OUTLOOK_TAIL = "Context only (D19)."


def _outlook_summary(n_views: int, parts: list[str]) -> str:
    """The outlook summary in whole sentences (audit 9 Dec 2026, WEB-14: the old text was cut at 40 words in the
    middle of its closing sentence, "... on Sensex. Context"). As many of the given view phrases as fit in
    MAX_WORDS words and OUTLOOK_SUMMARY_CHARS characters, the views left out counted as "and N more", then the
    closing sentence. Never ends mid-sentence, so the later character clip in latest21.sanitize never applies."""
    head = f"{n_views} market view(s) today"
    for k in range(len(parts), 0, -1):
        more = n_views - k
        s = f"{head}: " + "; ".join(parts[:k]) + (f"; and {more} more" if more else "") + f". {OUTLOOK_TAIL}"
        if len(s.split()) <= MAX_WORDS and len(s) <= OUTLOOK_SUMMARY_CHARS:
            return s
    return f"{head}. {OUTLOOK_TAIL}"


def market_outlook(doc: dict | None) -> dict | None:
    """D19: combine today's market views into one stance (deterministic, code decides):
    only bullish -> POSITIVE, only bearish -> NEGATIVE, both bullish and bearish (or MIXED) -> CAUTIOUS,
    otherwise NEUTRAL. None when no paper gave a market view."""
    views = [v for v in ((doc or {}).get("items") or {}).get("market_views") or [] if _c1(v)]
    if not views:
        return None
    st = [v["fact"].get("stance") for v in views]
    bull, bear, mixed = st.count("BULLISH"), st.count("BEARISH"), st.count("MIXED")
    stance = ("CAUTIOUS" if (bull and bear) or mixed else "POSITIVE" if bull else "NEGATIVE" if bear else "NEUTRAL")
    papers = [p for p in PAPERS if any(v["source"]["paper"] == p for v in views)]
    parts = [f"{v['source']['paper']} {str(v['fact'].get('stance')).lower().replace('_', ' ')} on "
             f"{v['fact'].get('market_text')}" for v in views[:4]]
    summary = _outlook_summary(len(views), parts)
    drivers = [d for d in (_words(v["fact"].get("summary")) for v in views) if d][:5]
    return {"stance": stance, "summary": summary, "drivers": drivers, "papers": papers}


def sector_views(days: list[tuple[str, dict]], expiry_sessions: int, sessions_since) -> list[dict]:
    """D19 sector views from facts files still inside the expiry window, newest first, one per
    (sector, industry, paper). sessions_since(day) -> NSE sessions elapsed since that edition."""
    out, seen = [], set()
    for day, doc in sorted(days, key=lambda x: x[0], reverse=True):
        left = expiry_sessions - sessions_since(day)
        if left <= 0:
            continue
        for it in (doc.get("items") or {}).get("views") or []:
            if not _c1(it):
                continue
            m = (it.get("derived") or {}).get("nse_industry")
            if not isinstance(m, dict) or not m.get("path"):
                continue
            path = m["path"]
            sector = path[1] if len(path) > 1 else path[0]
            industry = path[2] if len(path) > 2 else None
            key = (sector, industry, it["source"]["paper"])
            if key in seen:
                continue
            seen.add(key)
            f = it["fact"]
            out.append({"sector": sector, "industry": industry, "view": STANCE_VIEW.get(f.get("stance"), "NEUTRAL"),
                        "summary": _summary(it, f"{it['source']['paper']} {day}: {str(f.get('stance')).lower()} view "
                                                f"on {f.get('subject_text')}."),
                        "papers": [it["source"]["paper"]], "expires_after_sessions": left,
                        "edition_date": day, "source_ref": f"{it['source']['paper']} {day} p.{it['source'].get('page')}"})
    return out


def calls_from(days: list[tuple[str, dict]]) -> list[dict]:
    """Every resolved, directional stock call across facts files (scorecard input)."""
    out = []
    for day, doc in sorted(days, key=lambda x: x[0]):
        for it in (doc.get("items") or {}).get("stock_calls") or []:
            f, d, s = it["fact"], it.get("derived") or {}, it["source"]
            out.append({"id": it["id"], "edition_date": day, "paper": s["paper"], "page": s.get("page"),
                        "symbol": ((d.get("resolution") or {}).get("nse_symbol")) or None,
                        "action": f.get("action"), "direction": DIRECTION.get(f.get("action"), 0),
                        "expert": f.get("expert_name"), "firm": f.get("firm"),
                        "source_id": source_id(f.get("expert_name"), f.get("firm"), s["paper"]),
                        "target": _num(d.get("target")), "stop_loss": _num(d.get("stop_loss"))})
    return out


def load_window(root, upto: str, days_back: int) -> list[tuple[str, dict]]:
    """(day, facts doc) for every readable facts file with upto - days_back < day <= upto."""
    lo = (dt.date.fromisoformat(upto) - dt.timedelta(days=days_back)).isoformat()
    out = []
    for d in available_days(root):
        if lo < d <= upto:
            doc, _, err = load_day(root, d)
            if doc is not None:
                out.append((d, doc))
    return out
