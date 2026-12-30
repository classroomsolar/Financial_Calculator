"""red_flags.json writer. The file loads through loaders.load_red_flags UNCHANGED:

  generated_at_ist  tz-aware ISO time
  items[]           one per (symbol, event type): symbol, type (scoring.ADVERSE_EVENT_TYPES -> veto),
                    title, link (https), source, published_ist (tz-aware), summary (own words, <= 40 words)
                    plus fields load_red_flags ignores: level (SUSPECTED | CONFIRMED), hard_event,
                    reasons[], evidence[], source_ref
  Rows follow the shared Step 2 contract C3: the evidence field is `evidence` (never `sources`); every
  evidence item has source_kind ("official" | "newspaper" | "headline") and source (publisher or paper name).
  Headline-only flags (engine/news/feeds.py, 9 Dec 2026) are always SUSPECTED and carry the newest headline's
  https link, so they are in items[].
  newspaper_only[]  flags whose only evidence is newspapers. They have no https link (no `link` key), so they are kept
                    OUT of items[] while newspaper_link_mode is "off" (load_red_flags would drop them).
                    newspaper_link() is the Step 3 switch ("nse_quote").
  unresolved[], ignored[], sources{}, counts{}  for the audit trail (ignored by load_red_flags)

Summaries are written from fixed templates (symbol, event label, level, source names), so they never
copy more than a few words of any source.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from urllib.parse import quote

from redflags.rules import CONFIRMED, LABELS, PAPERS

SCHEMA = "redflags-1.0"
MAX_LIST = 200


def newspaper_link(symbol: str, cfg: dict) -> str | None:
    """PROPOSAL for Step 3: the https link shown for a newspaper-only flag.

    mode "off" (default): None -> the flag stays in newspaper_only[] and does not reach load_red_flags.
    mode "nse_quote": the company's official NSE quote page (pattern in redflag_sources.json, checked
    7 Dec 2026), where Jay can open the company's filings; the paper/page goes in source_ref."""
    if cfg.get("newspaper_link_mode") != "nse_quote":
        return None
    pattern = cfg.get("nse_quote_url_pattern") or ""
    if not pattern.startswith("https://") or "{symbol}" not in pattern:
        return None
    return pattern.format(symbol=quote(symbol, safe=""))          # M&M (audit 1, R2)


def _summary(group: dict) -> str:
    srcs = []
    for e in group["evidence"]:
        name = e.get("paper") if e["source_kind"] == "newspaper" else (e.get("source_name") or e["source"]).split(" (")[0]
        if name not in srcs:
            srcs.append(name)
    action = "sell at next open (Step 3)" if group["level"] == CONFIRMED else "no new buys"
    text = (f"{group['symbol']}: {LABELS[group['type']]}, {group['level']} - {action}. "
            f"Source: {', '.join(srcs[:4])}. Verify on the official page.")
    words = text.split()
    return " ".join(words[:40])


def _evidence_out(e: dict) -> dict:
    keep = ("source", "source_kind", "filing", "title", "link", "published_ist", "paper", "page", "page_label",
            "printed_page", "edition_date", "source_ref", "minor", "person_level", "hard", "resolved_by", "keyword",
            "feed_id")   # G262: page_label and printed_page (the paper's own folio) only when the evidence has them
    out = {k: e[k] for k in keep if k in e and e[k] is not None}
    if e["source_kind"] == "official" and e.get("source_name"):
        out["source"] = e["source_name"]          # C3: publisher name (the row's source uses the same name)
    return out


def build_document(result: dict, *, now: dt.datetime, cfg: dict, source_status: dict, universe_info: dict,
                   synthetic: bool = False) -> dict:
    items, paper_only = [], []
    for g in result["groups"]:
        official = [e for e in g["evidence"] if e["source_kind"] == "official"]
        refs = [e["source_ref"] for e in g["evidence"] if e["source_kind"] == "newspaper"]
        row = {"symbol": g["symbol"], "type": g["type"], "level": g["level"], "hard_event": g["hard_event"],
               "reasons": g["reasons"], "summary": _summary(g),
               "evidence": [_evidence_out(e) for e in g["evidence"]]}
        if refs:
            row["source_ref"] = refs
        if official:
            lead = official[0]       # newest official item (evidence is sorted newest first)
            row.update({"title": lead["title"], "link": lead["link"],
                        "source": lead.get("source_name") or lead["source"], "published_ist": lead["published_ist"]})
            items.append(row)
            continue
        names = {}
        for e in g["evidence"]:
            if e["source_kind"] == "newspaper":
                names.setdefault(e["paper"], PAPERS.get(e["paper"]) or e.get("source") or e["paper"])
        papers = sorted(names)
        if not papers:
            # headline-only flag (engine/news/feeds.py): SUSPECTED by rule; title/link of the newest headline
            heads = [e for e in g["evidence"] if e["source_kind"] == "headline"]
            lead = heads[0]
            row.update({"title": lead["title"], "link": lead["link"],
                        "source": "Headlines (" + ", ".join(sorted({e["source"] for e in heads})[:4]) + ")",
                        "published_ist": lead["published_ist"]})
            items.append(row)
            continue
        row.update({"title": f"{g['symbol']}: {LABELS[g['type']]} reported in {', '.join(refs[:4])}",
                    "source": "Newspapers (" + ", ".join(names[p] for p in papers) + ")",
                    "published_ist": g["evidence"][0]["published_ist"]})
        link = newspaper_link(g["symbol"], cfg)
        if link:
            row["link"] = link
            items.append(row)
        else:
            paper_only.append(row)                 # C3: link is optional and, when present, https only
    doc = {
        "schema": SCHEMA,
        "generated_at_ist": now.replace(microsecond=0).isoformat(),
        "generated_by": "engine/redflags (Step 2D)",
        "note": ("SYNTHETIC test output - not market evidence. " if synthetic else "") +
                "Research labels only; no orders. SUSPECTED blocks new buys; CONFIRMED = sell at the next open "
                "(acted on from Step 3). Verify every item on its official page.",
        "newspaper_link_mode": cfg.get("newspaper_link_mode", "off"),
        "universe": universe_info,
        "sources": source_status,
        "counts": {**result["counts"], "items": len(items), "newspaper_only": len(paper_only)},
        "items": items,
        "newspaper_only": paper_only,
        "unresolved": [_trim(u) for u in result["unresolved"][:MAX_LIST]],
        # OPS-12: newspaper flags without an NSE symbol, grouped, with the level the same rules would give
        "newspaper_unresolved": list(result.get("newspaper_unresolved") or [])[:MAX_LIST],
        "ignored": [_trim(i) for i in result["ignored"][:MAX_LIST]],
    }
    return doc


def _trim(e: dict) -> dict:
    keep = ("source", "source_kind", "title", "link", "published_ist", "paper", "page", "page_label", "printed_page",
            "edition_date", "source_ref", "id", "symbol", "type", "types", "reason")   # G262: as _evidence_out
    return {k: e[k] for k in keep if k in e and e[k] is not None}


def write(doc: dict, path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)
