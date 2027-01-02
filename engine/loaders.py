"""Small input loaders and fixed texts of the daily engine (engine/decision/pipeline.py, run_daily.py).

OH-3 (G098, D57): these helpers moved here unchanged from the retired legacy schema 2.0 builder
engine/build_latest.py (restorable from git history). The NSE holiday list and session dates moved to
engine/decision/calendar.py (load_holidays, session_dates).

  load_model               engine/config/model.json (required keys checked)
  load_fundamentals_files  several fundamentals CSVs -> merged rows, problems, per-file results (fundamentals.py)
  load_red_flags           red_flags.json (engine/redflags/output.py) -> events by symbol, news items, status;
                           adverse events act as a veto only
  news_section             news[] rows of latest.json from red-flag news items (duplicate headlines merged)
  ALL_FUND_FIELDS, BLOCKED_FROM_CI, DISCLAIMER   fixed field list and published texts

Never reads holdings or the user profile.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import fundamentals as fund_mod
from news_dedupe import dedupe
from scoring import ADVERSE_EVENT_TYPES

ALL_FUND_FIELDS = tuple(dict.fromkeys(fund_mod.NON_FINANCIAL_FIELDS + fund_mod.FINANCIAL_FIELDS))
DISCLAIMER = ("Research output only. Not investment advice. No orders are placed. "
              "NSE data is used for information and learning; AMFI and MFapi.in for NAVs.")
# CODE-18 (audit 9 Dec 2026): the 07:45 / 10:30 digest task is retired; the 09:30 reader task's filings step reads
# the NSE filings RSS and publishes the facts to branch filings-facts (D30).
BLOCKED_FROM_CI = ("blocked from GitHub Actions (tested 7 Dec 2026); read by the 09:30 reader task's filings step "
                   "instead")


def load_model(path) -> dict:
    m = json.loads(Path(path).read_text(encoding="utf-8"))
    for k in ("name", "weights", "top_n", "hold_rank", "regime_index"):
        if k not in m:
            raise ValueError(f"model.json missing '{k}'")
    return m


def load_fundamentals_files(paths, today: dt.date | None = None) -> tuple[dict, list[str], list[dict]]:
    """Load several fundamentals files -> (merged rows, all problems, per-file results for pipeline_status)."""
    results = [fund_mod.load(p, today=today) for p in paths]
    merged = fund_mod.merge(results)
    problems = [x for r in results for x in ([r["file_error"]] if r["file_error"] else []) + r["problems"]]
    return merged, problems, results


def load_red_flags(path, now: dt.datetime, max_age_hours: float) -> tuple[dict, list[dict], dict]:
    """-> (events by symbol, news items, status). A stale file is still applied: a veto only removes BUYs."""
    p = Path(path) if path else None
    if p is None or not p.exists():
        return {}, [], {"status": "disabled", "error": "no red-flags file for this run"}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return {}, [], {"status": "failed", "error": f"unreadable red-flags file: {e}"[:200]}
    gen = doc.get("generated_at_ist")
    if not gen:
        return {}, [], {"status": "disabled", "error": "red-flags file has never been written (it came from the retired market digest; the daily run builds its own red flags)"}
    try:
        gen_t = dt.datetime.fromisoformat(gen)
        if gen_t.tzinfo is None:
            raise ValueError("generated_at_ist needs a timezone")
    except ValueError as e:
        return {}, [], {"status": "failed", "error": f"bad generated_at_ist: {e}"}
    by_sym, news, bad, unmapped = {}, [], 0, set()
    for it in doc.get("items") or []:
        try:
            t = dt.datetime.fromisoformat(it["published_ist"])
            # no link = one the engine took out on purpose (redfeed.clean_doc): the event counts, news[] shows only rows with a link
            if t.tzinfo is None or not all(it.get(k) for k in ("title", "source", "type")) \
                    or (it["link"] is not None and not str(it["link"]).startswith("https://")):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            bad += 1
            continue
        sym = (it.get("symbol") or "").strip().upper()
        typ = it["type"].strip()
        if typ not in ADVERSE_EVENT_TYPES and typ != "none":
            unmapped.add(typ)
        if sym:
            by_sym.setdefault(sym, []).append({"type": typ})
        if it["link"] is None:
            continue
        news.append({k: it[k] for k in ("title", "link", "source", "published_ist")} |
                    {"symbol": sym or None, "type": typ,
                     **({"summary": it["summary"]} if it.get("summary") else {})})
    age_h = (now - gen_t).total_seconds() / 3600
    errs = []
    if bad:
        errs.append(f"{bad} item(s) skipped (missing title/link/source/type, non-https link or no timezone)")
    if unmapped:
        errs.append("types not in the veto list (shown, no veto): " + ", ".join(sorted(unmapped)))
    state = "ok"
    if age_h > max_age_hours:
        state = "stale"
        errs.insert(0, f"red-flags file is {age_h:.0f} h old (limit {max_age_hours:.0f} h); still applied as a veto")
    return by_sym, news, {"status": state, "error": "; ".join(errs) or None, "asof": gen}


def news_section(items):
    if not items:
        return []
    out = []
    for c in dedupe(items):
        h = c["head"]
        row = {"title": h["title"], "link": h["link"], "source": h["source"], "published_ist": h["published_ist"],
               "symbol": h.get("symbol"), "type": h.get("type"), "also_reported_by": c["sources"],
               "duplicates": len(c["duplicates"])}
        if h.get("summary") and len(h["summary"].split()) <= 60:
            row["summary"] = h["summary"]
        out.append(row)
    return out
