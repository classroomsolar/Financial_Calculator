"""Red flags for the 07:30 run: official sources (SEBI RSS, RBI press releases, IBBI) + newspaper facts,
levelled by engine/redflags (D20 as amended 8 Dec 2026, contract C3/C4).

* Newspaper facts: every facts file on branch news-facts inside the red-flag lookback (30 days,
  engine/config/redflag_sources.json) goes through the C4 adapter, so a one-paper flag keeps blocking
  buys for the whole lookback, and two papers on different days still confirm (D20 b).
* newspaper_link_mode is forced to "nse_quote" here (Step 3 switch agreed in 2D): newspaper-only flags get
  the company's official NSE quote page as link, so they reach build_latest.load_red_flags and the
  SUSPECTED level really blocks new buys.
* A source that fails is a status, never a crash. If every official source failed AND no newspaper was
  read, the check is incomplete: the caller blocks new buys (fail closed).
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from redflags import news_adapter, output
from redflags import run as rf_run
from redflags import sources as rf_sources

LINK_MODE = "nse_quote"


def build(cfg: dict, *, now: dt.datetime, universe_csv, facts_docs: list[dict], http=None,
          read_official=True, headline_items=()) -> tuple[dict, dict]:
    """-> (2D red_flags document, status summary). headline_items: engine/news/feeds.redflag_items (daily headline
    feeds, 9 Dec 2026) - SUSPECTED-only evidence, never CONFIRMED."""
    cfg = {**cfg, "newspaper_link_mode": LINK_MODE}
    facts, pre_ignored, bad = [], [], []
    for doc in facts_docs:
        try:
            f, ig = news_adapter.from_news_facts(doc)
            facts += f
            pre_ignored += ig
        except ValueError as e:
            bad.append(str(e)[:120])
    universe, uinfo = rf_run.load_universe(cfg, universe_csv)
    if read_official:
        items, status = rf_sources.read_all(cfg, http=http)
    else:
        items, status = [], {s["id"]: {"status": "disabled", "error": "not read in this run mode", "items": 0}
                             for s in cfg.get("sources", [])}
    doc = rf_run.build(cfg, now=now, official_items=items, source_status=status, newspaper_facts=facts,
                       universe=universe, universe_info=uinfo, pre_ignored=pre_ignored,
                       headline_items=headline_items)
    enabled = [k for k, v in status.items() if v.get("status") != "disabled"]
    ok = [k for k in enabled if status[k].get("status") == "ok"]
    summary = {"official_enabled": enabled, "official_ok": ok, "newspaper_files": len(facts_docs),
               "bad_facts_files": bad, "counts": doc["counts"]}
    return doc, summary


def write(doc: dict, path) -> None:
    output.write(doc, path)


def rows_for_latest(doc: dict) -> list[dict]:
    """2D items[] + newspaper_only[] -> latest.json 2.1 red_flags[] (field for field, contract C3)."""
    keep = ("symbol", "type", "level", "hard_event", "reasons", "summary", "evidence", "source_ref", "title",
            "link", "source", "published_ist")
    out = []
    for r in list(doc.get("items") or []) + list(doc.get("newspaper_only") or []):
        row = {k: r[k] for k in keep if k in r}
        row["effect"] = ("SELL at the next open (D20, D22c)" if r.get("level") == "CONFIRMED"
                         else "No new buys until confirmed or cleared (D20)")
        out.append(row)
    return sorted(out, key=lambda r: (r["level"] != "CONFIRMED", r["symbol"], r["type"]))


def levels_by_symbol(rows: list[dict]) -> dict[str, list[dict]]:
    by = {}
    for r in rows:
        by.setdefault(r["symbol"], []).append(r)
    return by


def pipeline_entries(doc: dict, summary: dict) -> dict:
    """pipeline_status.sources entries: one per official source + newspapers-as-red-flag input."""
    out = {}
    for k, v in (doc.get("sources") or {}).items():
        out[f"red_flags_{k}"] = {"status": v.get("status") if v.get("status") in ("ok", "failed", "disabled")
                                 else "failed", "error": v.get("error"), "items": v.get("items", 0)}
    c = doc.get("counts") or {}
    st = "ok" if summary["official_ok"] else ("failed" if summary["official_enabled"] else "disabled")
    out["red_flags_official"] = {"status": st, "error": None if st == "ok" else
                                 "no official red-flag source answered this run",
                                 "confirmed": c.get("confirmed", 0), "suspected": c.get("suspected", 0),
                                 "unresolved": c.get("unresolved", 0),
                                 "newspaper_files_read": summary["newspaper_files"]}
    return out


def load_cfg(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
