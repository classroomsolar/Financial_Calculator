"""Coverage of NSE filing red flags by Google News headlines (Batch R step R.3, 10 Dec 2026). Offline, stdlib only.

RESEARCH ONLY. Inputs are files: N probe runs written by engine/research/filings_headline_probe.py (branch
probe-results, folder filings_headline_probe/) and the reader's real filings files <D>/filings_<D>.json (branch
filings-facts). For each filing red-flag item it asks: did a Google News headline name the company (its name
without the legal suffix) or its NSE symbol (whole word, exact case, 3+ characters) with a pubDate inside the
window [published_ist - before_h, published_ist + after_h]? An item is "checkable" only when at least one probe run
happened inside [published_ist, published_ist + after_h]. Coverage = matched / checkable. A match is a SUSPECTED
signal at best (D32): this measures reach, not truth.

  python engine/research/filings_headline_compare.py --probe P1.json P2.json ... --filings F1.json ... [--out C.json]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

SCHEMA_VERSION = "filings-headline-compare-1.0"
BEFORE_H = 24
AFTER_H = 72              # covers a Friday filing reported on Monday
LEGAL_SUFFIX = {"limited", "ltd", "pvt", "private", "plc", "inc", "the", "co", "company", "corporation", "corp"}
MIN_CORE_CHARS = 4
MIN_SYMBOL_CHARS = 3


def _norm(text: str) -> str:
    return " " + " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower().replace("&", " and ")).split()) + " "


def company_core(company: str) -> str:
    toks = [t for t in _norm(company).split() if t not in LEGAL_SUFFIX]
    return " ".join(toks)


def _ts(s):
    try:
        d = dt.datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else None


def match(item: dict, title: str) -> str | None:
    core = company_core(item.get("company", ""))
    if len(core.replace(" ", "")) >= MIN_CORE_CHARS and f" {core} " in _norm(title):
        return "company"
    sym = item.get("symbol", "")
    if len(sym) >= MIN_SYMBOL_CHARS and re.search(r"(?<![A-Za-z0-9&-])" + re.escape(sym) + r"(?![A-Za-z0-9&-])", title or ""):
        return "symbol"
    return None


def load_headlines(probe_docs: list[dict]) -> list[dict]:
    seen, out = set(), []
    for d in probe_docs:
        for r in d.get("google_news", []):
            for it in r.get("items", []):
                key = it.get("link") or it.get("title")
                if key in seen:
                    continue
                seen.add(key)
                out.append({**it, "query_id": r.get("id"), "_ts": _ts(it.get("pub_date"))})
    return out


def compare(probe_paths, filings_paths, before_h: int = BEFORE_H, after_h: int = AFTER_H) -> dict:
    probes = [json.loads(Path(p).read_text(encoding="utf-8")) for p in probe_paths]
    runs = sorted(t for t in (_ts(d.get("run_time_ist")) for d in probes) if t)
    heads = load_headlines(probes)
    notes, rows = [], []
    undated = sum(1 for h in heads if h["_ts"] is None)
    if undated:
        notes.append(f"{undated} headline(s) without a readable pubDate were not used")
    for fp in filings_paths:
        doc = json.loads(Path(fp).read_text(encoding="utf-8"))
        if doc.get("status") != "OK":
            notes.append(f"{Path(fp).name}: status {doc.get('status')} (FAILED or unknown) - skipped, not a quiet day")
            continue
        for it in doc.get("items", []):
            pub = _ts(it.get("published_ist"))
            row = {"date": doc.get("date"), "symbol": it.get("symbol"), "company": it.get("company"),
                   "type": it.get("type"), "published_ist": it.get("published_ist"), "checkable": False,
                   "matched": False, "match_reason": None, "headline_title": None, "headline_link": None,
                   "headline_source": None, "query_id": None}
            if pub is None:
                notes.append(f"{it.get('symbol')}: unreadable published_ist - not checkable")
                rows.append(row)
                continue
            lo, hi = pub - dt.timedelta(hours=before_h), pub + dt.timedelta(hours=after_h)
            row["checkable"] = any(pub <= r <= hi for r in runs)
            for h in heads:
                if h["_ts"] is None or not (lo <= h["_ts"] <= hi):
                    continue
                why = match(it, h.get("title", ""))
                if why:
                    row.update(matched=True, match_reason=why, headline_title=h.get("title"),
                               headline_link=h.get("link"), headline_source=h.get("source"), query_id=h["query_id"])
                    break
            rows.append(row)

    def tot(rs):
        chk = [r for r in rs if r["checkable"]]
        m = sum(1 for r in chk if r["matched"])
        return {"filing_items": len(rs), "checkable": len(chk), "matched": m,
                "coverage_pct": round(100.0 * m / len(chk), 1) if chk else None}

    dates = sorted({r["date"] for r in rows if r["date"]})
    return {"schema_version": SCHEMA_VERSION, "research_only": True,
            "window_hours": {"before": before_h, "after": after_h},
            "probe_files": [Path(p).name for p in probe_paths], "filings_files": [Path(p).name for p in filings_paths],
            "probe_runs_ist": [r.isoformat(timespec="minutes") for r in runs], "headlines": len(heads),
            "dates": [{"date": d, **tot([r for r in rows if r["date"] == d])} for d in dates],
            "total": tot(rows), "items": rows, "notes": notes}


def table(res: dict) -> str:
    lines = [f"{'date':<12}{'filings':>8}{'checkable':>10}{'matched':>8}{'coverage %':>12}"]
    for d in res["dates"] + [{"date": "TOTAL", **res["total"]}]:
        cov = "-" if d["coverage_pct"] is None else f"{d['coverage_pct']:.1f}"
        lines.append(f"{d['date']:<12}{d['filing_items']:>8}{d['checkable']:>10}{d['matched']:>8}{cov:>12}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="coverage of filing red flags by Google News headlines (research)")
    ap.add_argument("--probe", nargs="+", required=True)
    ap.add_argument("--filings", nargs="+", required=True)
    ap.add_argument("--out")
    ap.add_argument("--before-h", type=int, default=BEFORE_H)
    ap.add_argument("--after-h", type=int, default=AFTER_H)
    a = ap.parse_args(argv)
    res = compare(a.probe, a.filings, a.before_h, a.after_h)
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(table(res))
    for n in res["notes"]:
        print("note:", n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
