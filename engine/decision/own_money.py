"""Batch I (24 Dec 2026; register D143, D178; G268, G269): website/data/own_money.json - the PUBLIC inputs of two cards that the
browser works out from Jay's own files: the yearly return of his money beside the NIFTY 50 TRI, and the rupee cost of a
fund's fees. Nothing about Jay is in it, and nothing here reads his files.

    tri   the NIFTY 50 total return index, one value per session (engine/config/benchmarks: the 5-year file the weekly refresh
          extends, joined with the long history from 2005; sha256 of each file checked against the manifest, overlapping
          dates must agree within 0.01% - algo.data.load_benchmark_dir). Not usable, or past the manifest's review_by ->
          status MISSING with the reason and no value.
    ter   the TER (% a year) of every fund on the engine's list, all direct plans, copied from costs_tax.json
          index_fund_tax_shadow.scheme_ter with its date and review_by. Not sourced -> pct null with the reason.

Written by run_daily.write_own_money beside latest.json; display only, read by no rule and no rank. The file has no run time in
it, so a day without a new value changes nothing. The browser joins no private data to a request: it only reads this file."""
from __future__ import annotations

import csv
import datetime as dt
import json
import re
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
BENCHMARKS = ENGINE / "config" / "benchmarks"
COSTS = ENGINE / "config" / "costs_tax.json"
WATCHLIST = ENGINE / "config" / "mf_watchlist.csv"
SCHEMA = "own-money 1"
INDEX = "NIFTY 50"
FILE_NAME = "own_money.json"
ABOUT = ("Public inputs of two cards on the website (your own yearly return beside the NIFTY 50 TRI; what a fund's fee costs). "
         "No personal data. Written by engine/run_daily.py (engine/decision/own_money.py).")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
MAX_TER_PCT = 5.0                       # an index fund's TER above this is a wrong number, not a fee


def _tri(folder: Path, today: dt.date) -> dict:
    out = {"status": "MISSING", "reason": None, "index": f"{INDEX} TRI", "source": None, "first_date": None, "last_date": None,
           "dates": [], "values": []}
    try:
        man = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        from algo import data as algo_data
        bench = algo_data.load_benchmark_dir(folder)
    except (OSError, ValueError) as e:
        out["reason"] = f"the benchmark files are not readable ({type(e).__name__})"
        return out
    out["source"] = man.get("source")
    review_by = str(man.get("review_by") or "")
    if not _DATE.fullmatch(review_by) or today.isoformat() > review_by:
        out["reason"] = f"the benchmark files are out of date (to be renewed by {review_by or 'an unknown date'})"
        return out
    points = ((bench.get("TRI") or {}).get(INDEX) or {}).get("points") or {}
    if not points:
        mine = [p for p in bench.get("problems") or [] if "nifty50_tri" in p or p.startswith(INDEX + ":")]
        out["reason"] = "; ".join(mine)[:200] or f"no total return file for {INDEX}"
        return out
    dates = sorted(points)
    out.update(status="OK", first_date=dates[0], last_date=dates[-1], dates=dates, values=[points[d] for d in dates])
    return out


def _names(path: Path) -> dict:
    with open(path, encoding="utf-8", newline="") as fh:
        return {r["scheme_code"]: re.sub(r"\s*\(.*\)\s*$", "", r["label"]) for r in csv.DictReader(fh)}


def _ter() -> dict:
    book = json.loads(COSTS.read_text(encoding="utf-8"))["index_fund_tax_shadow"]["scheme_ter"]
    names, funds = _names(WATCHLIST), {}
    for code, e in book.items():
        if code.startswith("_"):
            continue
        v = e.get("value")
        ok = e.get("status") == "VERIFIED" and isinstance(v, (int, float)) and not isinstance(v, bool)
        f = {"name": names.get(code) or e.get("scheme") or f"scheme {code}", "tracks": e.get("tracks"), "pct": float(v) if ok else None,
             "asof": e.get("effective_from") if ok else None, "review_by": e.get("review_by") if ok else None}
        if not ok:
            f["reason"] = "not found on AMFI's TER page on " + str(e.get("checked_on") or "an unknown date")
        funds[code] = f
    return {"source": "AMFI 'TER of MF schemes', copied by hand into engine/config/costs_tax.json (direct plans)", "funds": funds}


def build(folder=None, *, today: dt.date) -> dict:
    return {"schema": SCHEMA, "about": ABOUT, "tri": _tri(Path(folder or BENCHMARKS), today), "ter": _ter()}


def validate(doc) -> list[str]:
    """[] = may be published. Only the keys written here, so nothing private can slip in."""
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        return [f"schema must be {SCHEMA}"]
    errs = [f"unknown key {k}" for k in doc if k not in ("schema", "about", "tri", "ter")]
    tri, ter = doc.get("tri"), doc.get("ter")
    if not isinstance(tri, dict) or not isinstance(ter, dict) or not isinstance(ter.get("funds"), dict):
        return errs + ["tri and ter.funds must be objects"]
    errs += [f"unknown key tri.{k}" for k in tri if k not in ("status", "reason", "index", "source", "first_date", "last_date", "dates", "values")]
    dates, values = tri.get("dates"), tri.get("values")
    if not isinstance(dates, list) or not isinstance(values, list) or len(dates) != len(values):
        errs.append("tri needs one value per date")
    else:
        if any(not isinstance(d, str) or not _DATE.fullmatch(d) for d in dates) or any(b <= a for a, b in zip(dates, dates[1:])):
            errs.append("tri dates must be ascending")
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < v < 1e9 for v in values):
            errs.append("tri values must be above 0")
        if (tri.get("status") == "OK") != bool(dates) or (not dates and not tri.get("reason")):
            errs.append("tri: OK needs values, MISSING needs a reason and no value")
        if dates and (tri.get("first_date"), tri.get("last_date")) != (dates[0], dates[-1]):
            errs.append("tri first_date / last_date differ from its dates")
    for code, f in ter["funds"].items():
        if not isinstance(f, dict) or set(f) - {"name", "tracks", "pct", "asof", "review_by", "reason"} or not re.fullmatch(r"\d{3,7}", code):
            errs.append(f"TER of {code}: unknown shape")
        elif f.get("pct") is None:
            if not f.get("reason"):
                errs.append(f"TER of {code}: missing without a reason")
        elif isinstance(f["pct"], bool) or not isinstance(f["pct"], (int, float)) or not 0 <= f["pct"] <= MAX_TER_PCT or \
                not all(_DATE.fullmatch(str(f.get(k))) for k in ("asof", "review_by")):
            errs.append(f"TER of {code}: {f['pct']} is not a dated fee from 0 to {MAX_TER_PCT}%")
    return errs
