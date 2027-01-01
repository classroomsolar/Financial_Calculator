"""Batch 7 (point 6; D218, D237, D238, D260; G388): the own quality score from profit, equity and debt, one rule for every company.

THE FIGURES stand in engine/config/company_figures/: figures.csv, one row per company and full year, and manifest.json (sources with day
and hash, the hash of figures.csv, `held_back`: companies whose figures at the source look like another company's; they are never taken).
Source: mcapital.in (credit: Minerva Capital Research Solutions). No program fetches from it. First load: read once by Claude through its
connector; after that `add-file` reads the file "one row per company" that Jay downloads by hand every June and December (README.md 5.2
part C).
  year_end, months       the last day of the year and its length; empty = the source does not say
  net_profit_cr, eps_rs, equity_cr (equity capital + reserves), borrowings_cr      Rs crore, EPS in rupees
  borrowings_cr          empty before March 2022: older debt figures are not reliable (D218)
  shares_cr              number of shares on the day of the reading (market value / price); empty in rows from the file, which has none
  source                 key of manifest.json `sources`
A year keeps the number that was saved first (D237 (8)).

THE SCORE (D237): three questions, each answer becomes a mark from 0 to 100 = its place among all companies of the list that have a score.
  profit   net profit for each Rs 100 of equity (average of the start and the end of the year), middle value of the last 3 full years
  weak     the lowest of these values in the last 5 full years
  debt     borrowings / equity at the last full year; not asked of banks, lenders and insurers
The score is the plain average of the marks; scoring.py gets it as 0 to 1.
  only the owners' part of the profit counts: EPS x shares clearly below the profit = the difference belongs to outside shareholders
  equity of zero or less = the lowest answer
  fewer than 3 full years, a last full year that ended more than 24 months ago, or a missing figure = no score, no rank, no Buy

SWITCH: model.json quality_source, "own_score" or "nse_quality_lists" (engine/quality_lists.py). run_daily.py --quality for one run.

CLI:
  python engine/company_figures.py add-file --from FILE.csv --date YYYY-MM-DD     only full years newer than the saved ones; exit 1 = refused
  python engine/company_figures.py add-readings --from DIR --date YYYY-MM-DD      saved answers of the connector (compare_companies, json)
  python engine/company_figures.py score [--today YYYY-MM-DD] [--symbols A,B]     prints the scores of all companies
"""
from __future__ import annotations

import argparse
import calendar
import csv
import datetime as dt
import hashlib
import json
import math
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from scoring import NO_SCORE, percentile_ranks  # noqa: E402

FOLDER = ENGINE / "config" / "company_figures"
COLUMNS = ["symbol", "year_end", "months", "basis", "net_profit_cr", "eps_rs", "equity_cr", "borrowings_cr", "shares_cr", "source"]
CREDIT = "mcapital.in (Minerva Capital Research Solutions), shown here with credit to mcapital.in"
DEBT_FROM = "2022-03-31"             # D218: no debt figure before March 2022
MIN_YEARS, PROFIT_YEARS, WEAK_YEARS = 3, 3, 5
WINDOW_MONTHS = 60                   # the years asked end at most this long before the last one (one missing year does no harm)
MAX_AGE_YEARS = 2                    # D237 (7)
OWNERS_LIMIT = 0.97                  # EPS x shares below 97% of the profit = a part belongs to outside shareholders
RESTATED = 0.02                      # D237 (8): more than 2% away from the saved number
MIN_COMPANIES = 2000                 # a file with fewer companies of our list is not the whole file
MIN_SCORED = 0.5                     # fewer scored companies than this share of the list = the figures are not usable
LOWEST = -math.inf
OK, (MISSING, OLD, FEW, LENDER) = "ok", NO_SCORE["own_score"]


class FiguresError(Exception):
    """The input is not what it should be; the saved figures stay."""


# ---------------------------------------------------------------- the saved figures
def _num(text):
    if text in ("", None):
        return None
    v = float(str(text).replace(",", ""))
    if not math.isfinite(v):
        raise ValueError(f"not a number: {text}")
    return v


def _text(v) -> str:
    return "" if v is None else format(v, ".10g")


def read(folder: Path = FOLDER) -> tuple[list[dict], dict]:
    """-> (rows with numbers, manifest); FiguresError when a file is missing, broken or not the one the manifest speaks of."""
    try:
        man = json.loads((Path(folder) / "manifest.json").read_text(encoding="utf-8"))
        raw = (Path(folder) / "figures.csv").read_bytes()
        if hashlib.sha256(raw).hexdigest() != man["sha256"]:
            raise FiguresError("figures.csv is not the file its manifest speaks of")
        rd = csv.DictReader(raw.decode("utf-8").splitlines())
        rows = [{**r, "months": int(r["months"]) if r["months"] else None,
                 **{k: _num(r[k]) for k in COLUMNS[4:9]}} for r in rd]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise FiguresError(f"company figures not readable ({type(e).__name__}: {getattr(e, 'strerror', None) or str(e)[:120]})") from e      # never a path: the list is public
    if rd.fieldnames != COLUMNS or any(r["source"] not in man["sources"] for r in rows):
        raise FiguresError("figures.csv: wrong header, or a row without a source")
    twice = [k for k, n in Counter((r["symbol"], r["year_end"]) for r in rows).items() if n > 1]
    if twice:
        raise FiguresError(f"figures.csv: {twice[:3]} stand(s) in it twice")
    return rows, man


def write(rows: list[dict], man: dict, folder: Path = FOLDER) -> None:
    rows = sorted(rows, key=lambda r: (r["symbol"], r["year_end"]))
    lines = [",".join(COLUMNS)] + [",".join([r["symbol"], r["year_end"], str(r["months"] or ""), r["basis"],
                                             *(_text(r[k]) for k in COLUMNS[4:9]), r["source"]]) for r in rows]
    raw = ("\n".join(lines) + "\n").encode("utf-8")
    by: dict = {}
    for r in rows:
        by[r["symbol"]] = max(by.get(r["symbol"], ""), r["year_end"])
    man = {**man, "sha256": hashlib.sha256(raw).hexdigest(), "companies": len(by), "rows": len(rows),
           "last_year": dict(sorted(Counter(by.values()).items()))}
    Path(folder).mkdir(parents=True, exist_ok=True)
    (Path(folder) / "figures.csv").write_bytes(raw)
    (Path(folder) / "manifest.json").write_text(json.dumps(man, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- the score
def _months(a: str, b: str) -> int:
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7])


def _owners(r: dict) -> tuple[float, bool | None]:
    """(the part of the profit that belongs to the owners of the listed company, was a part taken off; None = it cannot be told)."""
    p, eps, sh = r["net_profit_cr"], r["eps_rs"], r["shares_cr"]
    if p <= 0 or not eps or not sh:                            # a loss counts as given; EPS 0 or missing says nothing
        return p, None
    if (eps + 0.005) * sh < OWNERS_LIMIT * (p - 0.5):          # 0.005 and 0.5: both numbers are rounded
        return eps * sh, True
    return p, False if eps * sh <= p / OWNERS_LIMIT else None      # clearly above: there were fewer shares in that year


def answers(rows: list[dict], today: dt.date) -> dict:
    """The three answers of one company (rows of figures.csv, any order), or {"status": why there is none}."""
    rows = sorted((r for r in rows if r["net_profit_cr"] is not None and r["equity_cr"] is not None), key=lambda r: r["year_end"])
    if not rows:
        return {"status": MISSING}
    years, share = [], None
    for i, r in enumerate(rows):
        start = next((q for q in rows[:i] if _months(q["year_end"], r["year_end"]) == 12), None)
        months = r["months"] or (12 if start and start is rows[i - 1] else None)
        if months != 12:
            continue
        profit, off = _owners(r)
        if r["shares_cr"] is None and share is not None and profit > 0:       # a row of the file: the part of the last known year
            profit, off = profit * share, share < 1
        elif off is not None and r["net_profit_cr"] > 0:
            share = profit / r["net_profit_cr"]
        low = min(r["equity_cr"], start["equity_cr"] if start else r["equity_cr"])
        mean = (r["equity_cr"] + (start["equity_cr"] if start else r["equity_cr"])) / 2
        years.append({"row": r, "value": 100 * profit / mean if low > 0 else LOWEST, "off": off})
    if not years:
        return {"status": FEW, "asof": None, "years": 0}
    last = years[-1]["row"]
    years = [y for y in years if _months(y["row"]["year_end"], last["year_end"]) <= WINDOW_MONTHS][-WEAK_YEARS:]
    out = {"asof": last["year_end"], "years": len(years), "source": last["source"]}
    end = dt.date.fromisoformat(last["year_end"])
    limit = end.replace(year=end.year + MAX_AGE_YEARS) if (end.month, end.day) != (2, 29) else dt.date(end.year + MAX_AGE_YEARS, 2, 28)
    if len(years) < MIN_YEARS:
        return {**out, "status": FEW}
    if today > limit:
        return {**out, "status": OLD}
    known = [y["off"] for y in years[-PROFIT_YEARS:]]
    return {**out, "status": OK, "profit": statistics.median(y["value"] for y in years[-PROFIT_YEARS:]), "weak": min(y["value"] for y in years),
            "debt": None if last["borrowings_cr"] is None else last["borrowings_cr"] / last["equity_cr"] if last["equity_cr"] > 0 else math.inf,
            "outside": "taken off" if True in known else "none" if None not in known else "not known"}


def score_universe(symbols, *, today: dt.date, lenders: dict, renamed: dict | None = None, folder: Path = FOLDER) -> dict:
    """{symbol: {"score": 0..1 or None, "status", "source", "asof", "parts"}} for every company of the list in use.
    lenders {symbol: "yes" | "no" | ""}; renamed {old symbol: symbol now}. Never raises: unreadable figures = every company MISSING."""
    symbols = sorted(set(symbols))
    try:
        rows, man = read(folder)
    except FiguresError as e:
        return {s: {"score": None, "status": MISSING, "source": None, "asof": None, "error": str(e)} for s in symbols}
    by: dict = {}
    for r in rows:
        by.setdefault(r["symbol"], []).append(r)
    for old, new in (renamed or {}).items():
        if old in by and new not in by:
            by[new] = by[old]
    got = {s: answers(by.get(s) or [], today) for s in symbols}
    for s, a in got.items():
        if a["status"] == OK and lenders.get(s) != "yes":
            a["status"] = LENDER if lenders.get(s) != "no" else MISSING if a["debt"] is None else OK
    ok = [s for s, a in got.items() if a["status"] == OK]
    asked = {"profit": {s: got[s]["profit"] for s in ok}, "weak": {s: got[s]["weak"] for s in ok},
             "debt": {s: -got[s]["debt"] for s in ok if lenders.get(s) != "yes"}}
    marks = {q: percentile_ranks(v) for q, v in asked.items()}
    out = {}
    for s, a in got.items():
        src = f"mcapital.in, {man['sources'][a['source']]['read_on']}" if a.get("source") else None
        out[s] = {"score": None, "status": a["status"], "source": src, "asof": a.get("asof")}
        if a["status"] == OK:
            mine = {q: marks[q][s] for q in marks if s in marks[q]}
            out[s]["score"] = round(statistics.fmean(mine.values()), 6)
            out[s]["parts"] = {**{q: [None if math.isinf(asked[q][s]) else round(abs(asked[q][s]) if q == "debt" else asked[q][s], 2),
                                      round(100 * m)] for q, m in mine.items()},
                               "years": a["years"], "outside": a["outside"]}
    return out


def state(scores: dict, folder: Path = FOLDER) -> dict:
    """The pipeline_status entry of the figures: "ok", or "failed" (no new Buys) when they are unreadable or hold too few companies."""
    n = sum(1 for v in scores.values() if v["score"] is not None)
    error = next((v["error"] for v in scores.values() if v.get("error")), None)
    if not error and n < MIN_SCORED * max(len(scores), 1):
        error = f"only {n} of {len(scores)} companies have a score"
    why = Counter(v["status"] for v in scores.values() if v["status"] != OK)
    try:
        man = read(folder)[1]
    except FiguresError:
        man = {}
    return {"status": "failed" if error else "ok", "error": error, "asof": max((x["read_on"] for x in (man.get("sources") or {}).values()), default=None),
            "source": CREDIT, "scored": n, "without": dict(sorted(why.items())), "next_file_by": man.get("review_by")}


# ---------------------------------------------------------------- the file of June and December, and the connector's answers
MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
HEAD = re.compile(r"^(Annual profit & loss|Balance sheet): (Net Profit|EPS in Rs|Equity Capital|Reserves|Borrowings?) "
                  r"(%s) (\d{4})(?: +(\(S\)))?(?: +(\d+)m)?$" % "|".join(MONTHS))
FILE_FIRST_YEAR = 6                  # years of a company that is new to us


def _month_end(year, month) -> str:
    return dt.date(int(year), int(month), calendar.monthrange(int(year), int(month))[1]).isoformat()


def read_file(path) -> dict:
    """mcapital.in's file "one row per company" -> {symbol: [rows without a source]}. A year needs profit, equity and borrowings. "(S)" marks
    a standalone year in between; it counts only when there is no other one and the whole row is standalone."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            rd = csv.DictReader(fh)
            table, names = list(rd), rd.fieldnames or []
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise FiguresError(f"{Path(path).name} not readable ({type(e).__name__})") from e
    cols = [(h, m) for h in names if (m := HEAD.match(h))]
    if names[:3] != ["Company", "NSE symbol", "Basis"] or not {"Net Profit", "Equity Capital", "Reserves", "Borrowings", "Borrowing"} <= {m[2] for _, m in cols}:
        raise FiguresError(f"{Path(path).name} is not mcapital.in's file with one row per company (its columns are others)")
    out, bad = {}, set()
    for t in table:
        sym = (t["NSE symbol"] or "").strip().upper()
        if not sym:
            continue
        years: dict = {}
        for h, m in cols:
            if t[h] in ("", None) or (m[5] and t["Basis"] != "standalone"):
                continue
            y = years.setdefault(_month_end(m[4], MONTHS[m[3]]), {})
            key = "Borrowings" if m[2] == "Borrowing" else m[2]
            if m[1].startswith("Annual") and key == "Net Profit" and not (m[5] and "months" in y):
                y["months"] = int(m[6] or 12)
            if not (m[5] and key in y):
                y[key] = _num(t[h])
        rows = [{"symbol": sym, "year_end": e, "months": y.get("months"), "basis": t["Basis"], "net_profit_cr": y["Net Profit"],
                 "eps_rs": y.get("EPS in Rs"), "equity_cr": round(y["Equity Capital"] + y["Reserves"], 4), "borrowings_cr": y["Borrowings"], "shares_cr": None}
                for e, y in sorted(years.items()) if all(y.get(k) is not None for k in ("Net Profit", "Equity Capital", "Reserves", "Borrowings"))]
        if sym in out and out[sym] != rows:
            bad.add(sym)
        out[sym] = rows
    return {s: r for s, r in out.items() if s not in bad}


def read_readings(folder) -> tuple[dict, list[str]]:
    """The connector's answers (compare_companies with 6 years) -> ({symbol: [rows]}, the companies whose figures the source holds back
    because they look like another company's)."""
    out, held = {}, []
    for p in sorted(Path(folder).iterdir()):
        for c in json.loads(p.read_text(encoding="utf-8")).get("companies") or []:
            if "withheld" in c:
                held.append(c["company"]["nse"])
                continue
            v = c.get("valuation") or {}
            shares = v["marketCapCr"] / v["price"] if v.get("marketCapCr") and v.get("price") else None
            out[c["company"]["nse"]] = [
                {"symbol": c["company"]["nse"], "year_end": a["periodEnd"], "months": None, "basis": c["provenance"]["basis"], "net_profit_cr": a["netProfit"],
                 "eps_rs": a.get("eps"), "equity_cr": a.get("netWorthCr"), "borrowings_cr": a.get("borrowingsCr"),
                 "shares_cr": float(f"{shares:.6g}") if shares else None} for a in c.get("annual") or [] if a.get("netWorthCr") is not None]
    return out, held


def add(rows: list[dict], new: dict, source: str, companies: set[str]) -> tuple[list[dict], dict]:
    """The saved rows plus the full years of `new` that are newer than the last saved one of the company; a company nobody knew gets its
    last six. Nothing saved is ever changed. -> (rows, report)"""
    have: dict = {}
    for r in rows:
        have.setdefault(r["symbol"], {})[r["year_end"]] = r
    out, added, restated, same, off = list(rows), {}, [], 0, 0
    for sym in sorted(set(new) & companies):
        old = have.get(sym) or {}
        for r in new[sym]:
            was = old.get(r["year_end"])
            if was:
                far = [k for k in ("net_profit_cr", "equity_cr", "borrowings_cr") if was[k] is not None and r[k] is not None
                       and abs(r[k] - was[k]) > max(RESTATED * abs(was[k]), 1)]
                same, off = same + (not far), off + bool(far)
                if far:
                    restated.append({"symbol": sym, "year_end": r["year_end"], "what": far})
        take = [r for r in new[sym] if r["months"] in (12, None) and r["year_end"] > max(old, default="")]
        take = [r for r in take if _months(r["year_end"], take[-1]["year_end"]) <= WINDOW_MONTHS + 12]      # a year of long ago helps nobody
        for r in take[-FILE_FIRST_YEAR:]:
            out.append({**r, "source": source, "borrowings_cr": r["borrowings_cr"] if r["year_end"] >= DEBT_FROM else None})
            added.setdefault(sym, []).append(r["year_end"])
    return out, {"companies_with_new_years": len(added), "new_years": sum(map(len, added.values())), "new_companies": sorted(s for s in added if s not in have),
                 "same_as_saved": same, "restated_not_taken": restated, "not_in_the_input": len(companies - set(new))}


def _add(a, folder: Path) -> int:
    from universe import all_companies
    companies = {r["symbol"] for r in all_companies.read_rows(Path(a.list) if a.list else all_companies.OUT)}
    day = dt.date.fromisoformat(a.date)
    path = Path(getattr(a, "from"))
    rows, man = read(folder)
    whole = a.cmd == "add-file"
    new, held = (read_file(path), []) if whole else read_readings(path)
    man["held_back"] = sorted({*man.get("held_back", []), *held})
    companies -= set(man["held_back"])
    if whole and len(set(new) & companies) < MIN_COMPANIES:
        raise FiguresError(f"only {len(set(new) & companies)} companies of our list are in the file, expected {MIN_COMPANIES}")
    key = f"{'file' if whole else 'connector'} {day}"
    if key in man["sources"]:
        raise FiguresError(f"a {key} is in the figures already")
    rows, rep = add(rows, new, key, companies)
    seen = rep["same_as_saved"] + len(rep["restated_not_taken"])
    if whole and len(rep["restated_not_taken"]) > 0.2 * max(seen, 1):
        raise FiguresError(f"{len(rep['restated_not_taken'])} of {seen} saved years have another number in the file: other units, or not the same source")
    man = {**man, "sources": {**man["sources"], key: {
        "what": "file \"one row per company\", downloaded by hand" if whole else "mcapital.in's own data connector (compare_companies), read once by Claude",
        "read_on": str(day), **({"file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} if whole else {}),
        **{k: rep[k] for k in ("companies_with_new_years", "new_years", "same_as_saved", "restated_not_taken")}}}}
    if whole:
        man["review_by"] = str(next(d for d in (dt.date(day.year, 6, 30), dt.date(day.year, 12, 31), dt.date(day.year + 1, 6, 30))
                                    if (d - day).days > 60))
    write(rows, man, folder)
    print(json.dumps({**rep, "new_companies": len(rep["new_companies"]), "restated_not_taken": len(rep["restated_not_taken"])}))
    if not rep["new_years"]:
        print("nothing new: no company has a newer full year with profit, equity and debt in it; the saved years go on counting")
    return 0


def lender_marks(universe=()) -> dict:
    """{symbol: yes | no | ""} of the committed list of all companies; a row of the list in use that knows it wins (an older list of the
    night that does not know a company yet says nothing)."""
    from universe import all_companies
    return {**{r["symbol"]: r["lender_or_insurer"] for r in all_companies.read_rows()},
            **{u["symbol"]: u["lender_or_insurer"] for u in universe if u.get("lender_or_insurer")}}


def main(argv=None, folder: Path = FOLDER) -> int:
    ap = argparse.ArgumentParser(description="The own quality score from profit, equity and debt")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("add-file", "add-readings"):
        p = sub.add_parser(name)
        p.add_argument("--from", required=True)
        p.add_argument("--date", required=True, help="the day of the download or the reading")
        p.add_argument("--list", help="all_companies.csv (default: the committed one)")
    p = sub.add_parser("score")
    p.add_argument("--today")
    p.add_argument("--symbols")
    a = ap.parse_args(argv)
    if a.cmd == "score":
        lenders = lender_marks()
        got = score_universe(lenders, today=dt.date.fromisoformat(a.today) if a.today else dt.date.today(), lenders=lenders, folder=folder)
        for s in a.symbols.split(",") if a.symbols else sorted(got, key=lambda s: (-(got[s]["score"] or -1), s)):
            print(s, json.dumps(got.get(s)))
        print("STATE " + json.dumps(state(got, folder)))
        return 0
    try:
        return _add(a, folder)
    except FiguresError as e:
        print(f"REFUSED: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
