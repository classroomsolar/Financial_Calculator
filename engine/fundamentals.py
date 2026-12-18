"""Fundamentals input files (WP 1.7): load, validate and check. Standard library only.

Two committed, PUBLIC files, one row per stock, every row with a source and an as-of date:

  inputs/fundamentals.csv             non-financial companies (quality block of spec section 3)
  inputs/fundamentals_financials.csv  banks / NBFCs (decision D16, PROPOSED - awaiting Sir)

Plain words: each row is a few numbers copied by hand from an annual report or an exchange
filing. This module refuses rows it cannot trust (no source, no date, a date in the future,
a typo in a column name, a duplicate symbol, an impossible number) and says exactly why.
It never fills a gap and never invents a number.

Plausibility ranges below are SANITY GUARDS only. They catch typing mistakes (a pledge of
150%, an ROE of 2200 because a decimal point was lost). They are not opinions about what a
good or bad company looks like, and a number inside the range is not thereby "verified".

CLI:
  python engine/fundamentals.py check [--file F] [--watchlist W] [--require-all]
  exit 0 = no problems, 1 = problems (missing watchlist rows count only with --require-all)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parent

STALE_MONTHS = 15   # an annual-report figure older than this has missed a whole reporting cycle

# column -> (low, high, low_inclusive) ; None = no bound. Sanity guards, see module docstring.
_PCT = (0.0, 100.0, True)
NON_FINANCIAL_RANGES = {
    "roe_pct": (-100.0, 200.0, True),
    "roce_pct": (-100.0, 200.0, True),
    "ocf_to_pat": (-20.0, 20.0, True),
    "debt_to_equity": (0.0, 50.0, True),
    "promoter_pledge_pct": _PCT,
    "pe": (0.0, None, False),             # > 0 or blank (loss-makers have no meaningful PE)
    "pe_5y_median": (0.0, None, False),
}
FINANCIAL_RANGES = {
    "roa_pct": (-20.0, 20.0, True),
    "roe_pct": (-100.0, 200.0, True),
    "gnpa_pct": _PCT,
    "nnpa_pct": _PCT,
    "crar_pct": _PCT,
    "promoter_pledge_pct": _PCT,
    "pb": (0.0, None, False),             # > 0 or blank
    "pb_5y_median": (0.0, None, False),
}

KINDS = {
    "non_financial": {"ranges": NON_FINANCIAL_RANGES,
                      "default_path": ENGINE / "inputs" / "fundamentals.csv",
                      "status_key": "fundamentals_file"},
    "financial": {"ranges": FINANCIAL_RANGES,
                  "default_path": ENGINE / "inputs" / "fundamentals_financials.csv",
                  "status_key": "fundamentals_financials_file"},
}
META_COLUMNS = ("symbol", "source", "asof")

# Field tuples, in file order (kept for loaders.ALL_FUND_FIELDS / scoring callers).
NON_FINANCIAL_FIELDS = tuple(NON_FINANCIAL_RANGES)
FINANCIAL_FIELDS = tuple(FINANCIAL_RANGES)

_PLACEHOLDERS = {"", "-", "--", "?", "na", "n/a", "nil", "none", "null", "tbd", "todo", "unknown", "source"}
_SYMBOL = re.compile(r"^[A-Z0-9][A-Z0-9&_.\-]{0,19}$")


def columns(kind: str) -> list[str]:
    return ["symbol", *KINDS[kind]["ranges"], "source", "asof"]


def detect_kind(header: list[str]) -> str:
    h = {c.strip().lower() for c in header}
    return "financial" if {"gnpa_pct", "crar_pct", "roa_pct"} & h else "non_financial"


def _months_back(d: dt.date, months: int) -> dt.date:
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    return dt.date(y, m + 1, min(d.day, 28))


def check_source(src: str) -> str | None:
    """None if acceptable, else the reason. https URL, or a document reference with words in it."""
    s = (src or "").strip()
    if s.lower() in _PLACEHOLDERS:
        return "source is empty or a placeholder"
    if "://" in s or s.lower().startswith("www."):
        if not re.match(r"^https://[A-Za-z0-9.\-]+\.[A-Za-z]{2,}(/\S*)?$", s):
            return "source URL must be a full https:// address"
        return None
    if len(s) < 4 or not re.search(r"[A-Za-z]{2,}", s):
        return "source reference too short (e.g. 'Annual Report FY2025-26 p.123')"
    return None


def check_asof(asof: str, today: dt.date) -> tuple[dt.date | None, str | None]:
    s = (asof or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return None, f"asof '{s}' is not an ISO date YYYY-MM-DD"
    try:
        d = dt.date.fromisoformat(s)
    except ValueError:
        return None, f"asof '{s}' is not a real date"
    if d > today:
        return None, f"asof {s} is in the future (today {today})"
    return d, None


def _parse_value(field, raw, rng) -> tuple[float | None, str | None]:
    s = (raw or "").strip()
    if s == "":
        return None, None
    try:
        v = float(s)
    except ValueError:
        return None, f"{field} '{s}' is not a number"
    if v != v or v in (float("inf"), float("-inf")):
        return None, f"{field} '{s}' is not a finite number"
    lo, hi, lo_incl = rng
    if lo is not None and (v < lo or (v == lo and not lo_incl)):
        return None, f"{field} {v:g} out of sanity range ({'>=' if lo_incl else '>'}{lo:g})"
    if hi is not None and v > hi:
        return None, f"{field} {v:g} out of sanity range (<={hi:g})"
    return v, None


def load(path, kind: str | None = None, today: dt.date | None = None) -> dict:
    """Read and validate one fundamentals file.

    -> {"path", "kind", "rows": {SYM: {field: float|None, ..., source, asof, stale, flags, kind}},
        "problems": [str], "file_error": str|None, "data_rows": int, "stale": [SYM]}
    A row with any problem is rejected whole (never half-used). A duplicate symbol rejects
    every row of that symbol. A stale row (asof older than STALE_MONTHS) is kept and flagged.
    """
    today = today or dt.date.today()
    p = Path(path)
    res = {"path": str(p), "kind": kind, "rows": {}, "problems": [], "file_error": None,
           "data_rows": 0, "stale": []}
    if not p.exists():
        res["file_error"] = f"{p.name} not found"
        res["kind"] = kind or "non_financial"
        return res
    try:
        with open(p, encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh)
            header = next(reader, None)
            body = list(reader)
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        res["file_error"] = f"{p.name} unreadable: {e}"[:200]
        res["kind"] = kind or "non_financial"
        return res
    if not header:
        res["file_error"] = f"{p.name} has no header line"
        res["kind"] = kind or "non_financial"
        return res
    header = [c.strip().lower() for c in header]
    kind = kind or detect_kind(header)
    res["kind"] = kind
    ranges = KINDS[kind]["ranges"]
    allowed = set(columns(kind))
    unknown = [c for c in header if c not in allowed]
    if unknown:
        res["problems"].append(f"{p.name}: unknown column(s) {', '.join(unknown)} (typo? allowed: "
                               f"{', '.join(columns(kind))})")
    dup_cols = sorted({c for c in header if header.count(c) > 1})
    if dup_cols:
        res["file_error"] = f"{p.name}: duplicate column(s) {', '.join(dup_cols)}"
        return res
    missing_cols = [c for c in columns(kind) if c not in header]
    if missing_cols:
        res["file_error"] = f"{p.name}: missing column(s) {', '.join(missing_cols)}"
        return res

    parsed, seen = [], {}
    for lineno, cells in enumerate(body, start=2):
        if not any((c or "").strip() for c in cells):
            continue                                   # blank line
        res["data_rows"] += 1
        if len(cells) != len(header):
            res["problems"].append(f"line {lineno}: {len(cells)} cells, header has {len(header)}; row rejected")
            continue
        r = dict(zip(header, cells))
        sym = (r.get("symbol") or "").strip().upper()
        if not sym:
            res["problems"].append(f"line {lineno}: symbol missing; row rejected")
            continue
        seen.setdefault(sym, []).append(lineno)
        parsed.append((lineno, sym, r))

    dups = {s: ln for s, ln in seen.items() if len(ln) > 1}
    for s, ln in sorted(dups.items()):
        res["problems"].append(f"{s}: duplicate symbol on lines {', '.join(map(str, ln))}; all rows rejected")

    stale_before = _months_back(today, STALE_MONTHS)
    for lineno, sym, r in parsed:
        if sym in dups:
            continue
        errs = []
        if not _SYMBOL.match(sym):
            errs.append(f"symbol '{sym}' is not an NSE-style symbol")
        src, asof_raw = (r.get("source") or "").strip(), (r.get("asof") or "").strip()
        if not src or not asof_raw:
            errs.append("no source/asof")
        else:
            why = check_source(src)
            if why:
                errs.append(why)
            asof, why = check_asof(asof_raw, today)
            if why:
                errs.append(why)
        vals = {}
        for f, rng in ranges.items():
            v, why = _parse_value(f, r.get(f), rng)
            if why:
                errs.append(why)
            vals[f] = v
        if kind == "financial" and vals.get("gnpa_pct") is not None and vals.get("nnpa_pct") is not None \
                and vals["nnpa_pct"] > vals["gnpa_pct"]:
            errs.append(f"nnpa_pct {vals['nnpa_pct']:g} > gnpa_pct {vals['gnpa_pct']:g} (net NPA % cannot "
                        "exceed gross NPA %)")
        if errs:
            res["problems"].append(f"{sym} (line {lineno}): " + "; ".join(errs) + "; row rejected")
            continue
        stale = asof < stale_before
        res["rows"][sym] = {**vals, "source": src, "asof": asof_raw, "stale": stale,
                            "flags": ["FUNDAMENTALS_STALE"] if stale else [], "kind": kind}
        if stale:
            res["stale"].append(sym)
    return res


def merge(results: list[dict]) -> dict:
    """Merge loaded files into {SYM: row}. A symbol in two files is a problem: rejected in both."""
    owners: dict[str, list[dict]] = {}
    for r in results:
        for sym in r["rows"]:
            owners.setdefault(sym, []).append(r)
    out = {}
    for sym, rs in owners.items():
        if len(rs) > 1:
            names = ", ".join(Path(r["path"]).name for r in rs)
            for r in rs:
                r["rows"].pop(sym, None)
                if sym in r["stale"]:
                    r["stale"].remove(sym)
                r["problems"].append(f"{sym}: present in more than one file ({names}); rejected in all")
        else:
            out[sym] = rs[0]["rows"][sym]
    return out


def status_entry(res: dict, watchlist: list[dict] | None = None) -> dict:
    """pipeline_status entry: {status ok|stale|failed|disabled, error, rows, symbols_missing}.

    disabled = header only (no sourced rows yet); failed = file unusable or every row rejected;
    stale = some rows rejected or older than STALE_MONTHS (the rest are used); ok otherwise.
    symbols_missing lists watchlist symbols of this file's peer group that have no usable row.
    """
    want_fin = res["kind"] == "financial"
    group = [w["symbol"] for w in (watchlist or []) if bool(w.get("is_financial")) == want_fin]
    missing = [s for s in group if s not in res["rows"]]
    name = Path(res["path"]).name
    n = len(res["rows"])
    errs = list(res["problems"])
    if res["file_error"]:
        status, errs = "failed", [res["file_error"]] + errs
    elif res["data_rows"] == 0:
        status = "disabled"
        errs.insert(0, f"no sourced rows yet in {name} (header only)")
    elif n == 0:
        status = "failed"
    elif errs or res["stale"]:
        status = "stale"
        if res["stale"]:
            errs.insert(0, f"older than {STALE_MONTHS} months (kept, flagged FUNDAMENTALS_STALE): "
                        + ", ".join(sorted(res["stale"])))
    else:
        status = "ok"
    return {"status": status, "error": "; ".join(errs)[:600] or None, "rows": n, "symbols_missing": missing}


def load_watchlist(path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if (r.get("symbol") or "").strip()]
    return [{"symbol": r["symbol"].strip().upper(),
             "is_financial": (r.get("is_financial") or "").strip().lower() in ("yes", "true", "1")} for r in rows]


def check(files: list[Path], watchlist_path: Path | None, require_all: bool = False,
          today: dt.date | None = None, out=print) -> int:
    wl = load_watchlist(watchlist_path) if watchlist_path else []
    fin = {w["symbol"] for w in wl if w["is_financial"]}
    results = [load(f, today=today) for f in files]
    merge(results)
    bad = False
    for res in results:
        st = status_entry(res, wl)
        if wl:
            for sym in sorted(res["rows"]):
                if sym in {w["symbol"] for w in wl} and (sym in fin) != (res["kind"] == "financial"):
                    other = "fundamentals_financials.csv" if sym in fin else "fundamentals.csv"
                    res["problems"].append(f"{sym}: watchlist is_financial={'yes' if sym in fin else 'no'}, "
                                           f"so its row belongs in {other}; it will not be used from here")
        out(f"FILE {res['path']} ({res['kind']}): status {st['status']}, {st['rows']} usable row(s) of "
            f"{res['data_rows']}")
        if res["file_error"]:
            out(f"  PROBLEM {res['file_error']}")
            bad = True
        for p in res["problems"]:
            out(f"  PROBLEM {p}")
            bad = True
        if res["data_rows"] == 0 and not res["file_error"]:
            out("  NOTE no sourced rows yet (header only)")
        for sym in res["stale"]:
            out(f"  STALE {sym}: asof {res['rows'][sym]['asof']} older than {STALE_MONTHS} months (kept, flagged)")
        if wl:
            if st["symbols_missing"]:
                out(f"  MISSING watchlist symbols with no usable row: {', '.join(st['symbols_missing'])}")
                bad = bad or require_all
            else:
                out("  MISSING none")
    out("RESULT " + ("PROBLEMS FOUND" if bad else "CLEAN"))
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check the fundamentals input files (WP 1.7).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="validate files and list watchlist symbols without a row")
    c.add_argument("--file", action="append", help="file to check (repeatable; default: both inputs/ files)")
    c.add_argument("--watchlist", help="watchlist CSV with symbol,is_financial (default: none = no symbol check; "
                                       "OH-3 retired the old 6-stock list)")
    c.add_argument("--require-all", action="store_true", help="also fail when a watchlist symbol has no row")
    a = ap.parse_args(argv)
    files = [Path(f) for f in a.file] if a.file else [KINDS[k]["default_path"] for k in KINDS]
    wl = None if (a.watchlist or "none").lower() == "none" else Path(a.watchlist)
    return check(files, wl, a.require_all)


if __name__ == "__main__":
    sys.exit(main())
