"""Builds and writes the daily newspaper outputs (claude_session mode; stdlib only).

  facts_<date>.json       schema-valid (engine/news/schema.json -> facts_file), facts only, every
                          item tagged paper/date/page; written only when the run succeeded
  run_report_<date>.json  papers (status, pages, note naming the parts), extra sources (magazines,
                          codes MAG1..MAG9, same status rules), files ignored, items kept/dropped with
                          reasons, copy-check results, PDFs deleted, and the reader's summary block
Schema news-facts-1.1 (W6, 9 Dec 2026): papers[] stays exactly FE, ET, Mint, BS (contract C1);
extra sources go to extra_sources[] and their items carry source.paper = MAG<n>.

Used by engine/news/session_mode.py (finalize and the SYNTHETIC dry-run). There is no AI API
mode and no Drive service account (Jay's decision, 8 Dec 2026): the reader is the Claude
scheduled task.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from news import validate
from news.facts import LISTS
from news.papers import IST, PAPERS, is_extra_code

SCHEMA_VERSION = "news-facts-1.1"

READER_MODES = ("claude_session", "gemini_script")       # news_reader.json mode: before / after the switch (GR-4)
MODES = ("claude_session", "dry_run", "gemini_script")   # gemini_script: GR-2 importer (engine/news/gemini_import.py)
NOTE = ("Facts and own-words summaries extracted from newspapers Jay uploads; no newspaper text or PDF is stored. "
        "Research only; not investment advice; no orders.")


def load_config(path: Path) -> dict:
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    for k in ("session", "papers", "copy_check", "resolver", "sector_map"):
        if k not in cfg:
            raise ValueError(f"news_reader.json lacks '{k}'")
    if cfg.get("mode") not in READER_MODES:
        raise ValueError("news_reader.json mode must be claude_session or gemini_script (the switch, GR-4)")
    if list(cfg["papers"]) != PAPERS:
        raise ValueError("news_reader.json papers must be exactly FE, ET, Mint, BS (in this order)")
    return cfg


def new_report(date: str, mode: str, now: dt.datetime) -> dict:
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}")
    return {"schema_version": "news-run-report-1.0", "date": date,
            "generated_at_ist": now.astimezone(IST).isoformat(timespec="seconds"), "mode": mode,
            "synthetic": mode == "dry_run", "status": None, "papers": [], "extra_sources": [], "ignored_files": [],
            "pages_read": 0, "pages_unreadable": 0, "files": [], "items_kept": {}, "items_dropped": [], "copy_check": {"counts": {}, "log": []},
            "resolver": {}, "pdfs_downloaded": 0, "pdfs_deleted": None, "temp_dir_removed": None, "errors": [],
            "reader_summary": None, "expert_theme_table": None, "papers_kept": None}


def empty_items() -> dict:
    return {k: [] for k in LISTS}


def paper_rec(p, status, pages_total=None, pages_read=0, unconfirmed=None, note=None, name=None, *,
              pages_unreadable=None, verify=None, partial_reasons=None, uploaded_at_ist=None, unit=None,
              pages_missing=None) -> dict:
    """One paper's (or extra source's) status row. pages_read counts READ + NO_RELEVANT_CONTENT pages only;
    pages_unreadable the pages reported UNREADABLE or whose text was lost (OPS-03). The fields after `note` are
    optional in the schema (files published before 10 Dec 2026 do not have them): pages_unreadable, verify (the
    D31 verify record or null = not recorded, OPS-16), partial_reasons (codes), uploaded_at_ist (latest Drive
    upload time of its files, OPS-07) and unit ("pages" | "text sections" | "pages + text sections")."""
    rec = {"paper": p, "status": status, "pages_total": pages_total, "pages_read": pages_read,
           "pages_unconfirmed": unconfirmed or [], "note": (note or None) and str(note)[:300]}
    if is_extra_code(p):
        rec["name"] = (name or p)[:60]
    if pages_unreadable is not None:
        rec["pages_unreadable"] = int(pages_unreadable)
        rec["verify"] = dict(verify) if isinstance(verify, dict) else None
        rec["partial_reasons"] = list(partial_reasons or [])
        rec["uploaded_at_ist"] = uploaded_at_ist
        rec["unit"] = unit or "pages"
    if pages_missing:
        rec["pages_missing"] = [int(n) for n in pages_missing][:200]   # NF-2 (G003): PDF pages the Drive text skipped
    return rec


def write_outputs(report: dict, papers: dict, items: dict, status: str, code: int, out_dir: Path) -> tuple[int, dict]:
    """Fill the report totals, validate and write facts_<date>.json (only when code == 0) and
    run_report_<date>.json."""
    date, mode = report["date"], report["mode"]
    report["status"] = status
    report["papers"] = [papers[p] for p in PAPERS]
    report["extra_sources"] = [papers[p] for p in sorted((k for k in papers if is_extra_code(k)), key=lambda c: int(c[3:]))]
    report["items_kept"] = {k: len(v) for k, v in items.items()}
    cc = {}
    for k in items:
        for it in items[k]:
            cc[it["copy_check"]["status"]] = cc.get(it["copy_check"]["status"], 0) + 1
    report["copy_check"]["counts"] = cc
    out_dir = Path(out_dir)
    if code == 0:
        doc = {"schema_version": SCHEMA_VERSION, "kind": "newspaper_facts", "date": date,
               "generated_at_ist": report["generated_at_ist"], "mode": mode, "synthetic": mode == "dry_run",
               "status": status, "papers": report["papers"], "extra_sources": report["extra_sources"],
               "items": items, "note": NOTE}
        errs = validate.validate_def(doc, "facts_file")
        if errs:
            report["errors"].append("facts file failed the schema: " + "; ".join(errs[:5]))
            report["status"], code = "FAILED", 1
        else:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / f"facts_{date}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n",
                                                        encoding="utf-8")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"run_report_{date}.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n",
                                                     encoding="utf-8")
    return code, report
