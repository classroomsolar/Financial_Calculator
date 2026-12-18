"""MB-1 (G227, G240): niftyindices.com constituent lists of the indices the index funds track, for the fund overlap.

GitHub only (this sandbox cannot reach niftyindices.com); run by `.github/workflows/benchmarks_probe.yml` (input
`constituents`). For each target index:
  1. GET the index's own niftyindices page and read its 'Index Constituent' link (a niftyindices
     /IndexConstituent/<file>.csv link in the page); when the page gives none, the repo's file-name pattern is tried
     (marked "derived"). Every URL tried and its HTTP result is logged - nothing is guessed silently.
  2. GET the CSV; it counts only when it has the niftyindices header (Company Name, Industry, Symbol, Series,
     ISIN Code), exactly the index's expected number of rows and unique non-empty symbols.
  3. The exact bytes go into a dated snapshot <out>/<IST date>/ with manifest.json (sha256, source_url, url_basis,
     page_url, rows, github_run_id = proven_by) in the same shape as engine/config/quality_lists/<date>/, so
     engine/research/fund_check.index_lists reads it. They reach main only through a reviewed pull request.

These lists are NOT quality lists: they live in engine/config/index_lists/, never in quality_lists.json, so the
Momentum 30 list can never enter the quality half of the rank (G240 note).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import benchmarks  # noqa: E402  (the same cookie-keeping, logging Http as the TRI probe)
from sources import net  # noqa: E402

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
BASE = "https://www.niftyindices.com/IndexConstituent/"
EXPECTED_HEADER = ["Company Name", "Industry", "Symbol", "Series", "ISIN Code"]
LINK_RE = re.compile(r"""https?://(?:www\.)?niftyindices\.com/IndexConstituent/[A-Za-z0-9_\-]+\.csv""", re.I)
REL_RE = re.compile(r"""["'](/IndexConstituent/[A-Za-z0-9_\-]+\.csv)["']""", re.I)
OUT_ROOT = Path(__file__).resolve().parents[1] / "config" / "index_lists"

# key -> index name (as mf_watchlist.csv `tracks` names it), page candidates (the first that answers 200 is read),
# derived file name (the repo's pattern, tried only when no page gives a link), expected rows
TARGETS = {
    "nifty50": {
        "index": "NIFTY 50",
        "pages": ["https://www.niftyindices.com/indices/equity/broad-based-indices/nifty--50",
                  "https://www.niftyindices.com/indices/equity/broad-based-indices/nifty-50"],
        "derived": "ind_nifty50list.csv",
        "expected_rows": 50,
    },
    "nifty200_momentum30": {
        "index": "NIFTY200 Momentum 30",
        "pages": ["https://www.niftyindices.com/indices/equity/strategy-indices/nifty200-momentum-30"],
        "derived": "ind_nifty200Momentum30_list.csv",
        "expected_rows": 30,
    },
}


def check_csv(data: bytes, expected_rows: int) -> tuple[list[str], int]:
    """-> (problems, rows). The niftyindices constituent CSV: exact header, expected rows, unique symbols."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return ["not UTF-8 text"], 0
    if text.lstrip().startswith("<"):
        return ["an HTML page, not a CSV"], 0
    rd = csv.reader(io.StringIO(text))
    rows = [r for r in rd if any(c.strip() for c in r)]
    if not rows:
        return ["empty file"], 0
    head = [c.strip() for c in rows[0]]
    probs = []
    if head != EXPECTED_HEADER:
        probs.append(f"header {head} is not {EXPECTED_HEADER}")
    body = rows[1:]
    if len(body) != expected_rows:
        probs.append(f"{len(body)} rows, expected {expected_rows}")
    syms = [r[2].strip() for r in body if len(r) >= 3]
    if len(syms) != len(body) or any(not s for s in syms):
        probs.append("a row without a symbol")
    if len(set(syms)) != len(syms):
        probs.append("duplicate symbols")
    return probs, len(body)


def find_link(html: str, derived: str | None = None) -> str | None:
    """The page's constituent CSV link (absolute). With several links the one whose file name matches the derived
    name (case-insensitive) wins; else the first."""
    links = list(dict.fromkeys(LINK_RE.findall(html) + [("https://www.niftyindices.com" + m) for m in REL_RE.findall(html)]))
    if not links:
        return None
    if derived:
        for u in links:
            if u.rsplit("/", 1)[-1].lower() == derived.lower():
                return u
    return links[0]


def fetch_one(http, key: str, t: dict) -> dict:
    """-> {status OK | FAILED, index, url, url_basis, page_url, page_http, data (bytes, OK only), rows, problems}."""
    res = {"key": key, "index": t["index"], "status": "FAILED", "url": None, "url_basis": None, "page_url": None,
           "page_http": None, "rows": 0, "problems": []}
    link = None
    for pu in t["pages"]:
        try:
            st, body = http.request(pu, note=f"{t['index']} index page")
        except net.HttpError as e:
            res["problems"].append(f"page {pu}: {str(e)[:160]}")
            continue
        res.update(page_url=pu, page_http=st)
        link = find_link(body.decode("utf-8", "replace"), t.get("derived"))
        if link:
            res["url_basis"] = f"read from the index's niftyindices page {pu} ('Index Constituent' link) on the runner"
            break
        res["problems"].append(f"page {pu}: no IndexConstituent link in the page")
    if not link:
        link = BASE + t["derived"]
        res["url_basis"] = ("derived from the repo's niftyindices file-name pattern (no page link found); counts only "
                            "because this GitHub run returned a valid list")
    res["url"] = link
    try:
        st, data = http.request(link, note=f"{t['index']} constituent CSV")
    except net.HttpError as e:
        res["problems"].append(f"csv {link}: {str(e)[:160]}")
        return res
    probs, n = check_csv(data, t["expected_rows"])
    res["rows"] = n
    if probs:
        res["problems"] += [f"csv {link}: {p}" for p in probs]
        return res
    res.update(status="OK", data=data, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))
    return res


def run(out_root: Path, http=None, now: dt.datetime | None = None, run_id: str | None = None,
        targets: dict | None = None) -> dict:
    """Fetch every target; write the OK ones into <out_root>/<IST date>/ with manifest.json. -> the report dict
    (no bytes). A target that fails is reported and left out; the snapshot holds only checked files."""
    http = http or benchmarks.Http()
    now = (now or dt.datetime.now(IST)).astimezone(IST)
    day = now.date().isoformat()
    results = [fetch_one(http, k, t) for k, t in (targets or TARGETS).items()]
    ok = [r for r in results if r["status"] == "OK"]
    rep = {"snapshot_date": day, "retrieved_at_ist": now.isoformat(timespec="seconds"),
           "results": [{k: v for k, v in r.items() if k != "data"} for r in results], "requests": http.log}
    if ok:
        snap = Path(out_root) / day
        snap.mkdir(parents=True, exist_ok=True)
        lists = {}
        for r in ok:
            fname = r["url"].rsplit("/", 1)[-1]
            (snap / fname).write_bytes(r["data"])
            lists[r["key"]] = {"index": r["index"], "role": "fund_overlap", "file": fname, "source_url": r["url"],
                               "url_basis": r["url_basis"], "page_url": r["page_url"], "sha256": r["sha256"],
                               "bytes": r["bytes"], "rows": r["rows"]}
        man = {"snapshot_date": day, "effective_from": day,
               "effective_from_basis": "retrieval date: the membership is proven from this date on (the index's own "
                                       "reconstitution date may be earlier)",
               "retrieved_at_ist": rep["retrieved_at_ist"],
               "retrieved_how": "GitHub Actions benchmarks-probe (engine/sources/index_lists.py): plain GET, honest "
                                "User-Agent; exact bytes",
               "github_run_id": run_id, "user_agent": net.USER_AGENT,
               "use": "fund overlap only (G227, G240; engine/research/fund_check.index_lists) - never the quality half",
               "lists": lists}
        (snap / "manifest.json").write_text(json.dumps(man, indent=1) + "\n", encoding="utf-8")
        rep["snapshot_dir"] = str(snap)
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="niftyindices constituent lists for the fund overlap (G227, G240)")
    ap.add_argument("--out", default=str(OUT_ROOT))
    ap.add_argument("--log", default="index_lists_log.json")
    a = ap.parse_args(argv)
    rep = run(Path(a.out), run_id=os.environ.get("GITHUB_RUN_ID"))
    Path(a.log).write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    for r in rep["results"]:
        print(f"{r['key']}: {r['status']} rows {r['rows']} url {r['url']} ({r['url_basis']}) page {r['page_url']} "
              f"HTTP {r['page_http']}" + (f" problems {r['problems']}" if r["problems"] else ""))
    for q in rep["requests"]:
        print("REQUEST", json.dumps({k: q.get(k) for k in ("method", "url", "http", "bytes", "error", "note")}))
    return 0 if all(r["status"] == "OK" for r in rep["results"]) else 2


if __name__ == "__main__":
    sys.exit(main())
