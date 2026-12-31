"""Batch 3 (points 4 and 5; D216, D237 (4), D240; G386, G399): the list of every company of NSE's main market.

Writes engine/config/universe/all_companies.csv and all_companies_manifest.json. The columns are those of nifty500.csv (so every
reader of that file can read this one) plus `in_nifty500` and `lender_or_insurer`.

WHO IS ON IT: every symbol of NSE's equity segment (nse_equity_symbols.csv of branch market-data; series EQ and BE) that a source
below knows as a company, and the 500 themselves. NSE keeps SME shares in a segment of their own, so none is in that file.
  left out, `not_a_company`   funds, the index values of funds (...INAV) and rights entitlements, each looked at once
                              (company_details_source.json `not_companies`)
  left out, `waiting`         a symbol no source knows yet, for instance a company listed last week. It is named in the manifest,
                              never guessed. It needs 253 sessions before it can be ranked (D217), and the company file is renewed
                              every June and December (D238), so it is known in time.
  a new symbol                (audit 1, P7-2) a reviewed row of symbol_renames.json carries everything the sources know under the old
                              symbol over to the new one. Without a row the new symbol waits; when its first previous close is the
                              last close of a symbol that ended the day before (--store, --first-quotes), the pair is named under
                              `rename_to_review` and the company stays on the list under its old symbol, without a series: a held
                              share is then a case for a person, never "no longer on the list".
  gone from the segment       (P7-7, D240 (1)) a member of the 500 that NSE moved to BZ or suspended stays for the sell rules, with an
                              empty series and its name under `not_in_segment`; the price store blocks a Buy.
SOURCES, the first one that answers wins:
  1. nifty500.csv                      sector of NSE Indices, reviewed bank / lender types
  2. NSE Indices' Total Market list    sector and ISIN of the 750 largest
  3. company_details.csv               read from mcapital.in (credit: Minerva Capital Research Solutions): the basic industry in the
                                       words of NSE Indices' own classification, and whether it files its accounts as a lender
The basic industry fixes industry, sector and macro sector through the guideline (nse_industry_structure.json). When it does not
fit the sector NSE Indices gives, that sector stays, the finer levels stay empty and the manifest names the company.
lender_or_insurer (D237 (4)): "yes" when source 3 calls it a lender, our own type is bank, nbfc or insurer, or our own list
lending_groups.csv says that the GROUP lends (source 3 looks at the parent company, the accounts are those of the group; audit 1,
P7-3); "no" when none does; empty when nobody says so, also when source 3 only says "no lender" and the industry is not known (it
files insurers as ordinary companies) or only as far as "Finance" or "Capital Markets" (P7-4). The quality score asks these
companies no question about debt.

Made new every night by .github/scripts/all_companies_night.sh into branch market-data-all (companies.py says which list counts); the
live engine reads it from Batch 9 on (plan/Plan.md 3z).

CLI:
  python engine/universe/all_companies.py build --symbols nse_equity_symbols.csv --asof YYYY-MM-DD [--sme FILE]
                                                [--store DIR ...] [--first-quotes FILE] [--total-market FILE]
  --sme: NSE's own list of SME shares, {"read_at", "stocks": {symbol: series}}; one of them on the list = refused
  --store, --first-quotes: to name renames without a row: price stores (which symbols ended, at what close), and NSE's first quote
  of the waiting symbols, {symbol: {"date", "prev_close"}}
Exit 0 written, 1 refused (the old list stays).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from universe import classify, constituents, renames  # noqa: E402

CONFIG_DIR = constituents.CONFIG_DIR
OUT, MANIFEST = CONFIG_DIR / "all_companies.csv", CONFIG_DIR / "all_companies_manifest.json"
DETAILS, DETAILS_SOURCE = CONFIG_DIR / "company_details.csv", CONFIG_DIR / "company_details_source.json"
LENDING_GROUPS = CONFIG_DIR / "lending_groups.csv"
TOTAL_MARKET = CONFIG_DIR / "lists_2026-12-16" / "ind_niftytotalmarket_list.csv"
COLUMNS = classify.OUTPUT_COLUMNS + ["in_nifty500", "lender_or_insurer"]
DETAIL_COLUMNS = ["symbol", "company_name", "industry_name", "lender", "source"]
SERIES = ("EQ", "BE")
MIN_COMPANIES = 2300            # about 2,600 on 28 Dec 2026; far fewer = a broken input
MAX_SHRINK = 0.05               # a new list may be at most 5% shorter than the old one
LENDER_TYPES = ("bank", "nbfc", "insurer")
TYPE_OF = {"Public Sector Bank": "bank", "Private Sector Bank": "bank", "Other Bank": "bank",
           "Financial Institution": "nbfc", "Housing Finance Company": "nbfc", "Microfinance Institutions": "nbfc",
           "Non Banking Financial Company (NBFC)": "nbfc",
           "General Insurance": "insurer", "Life Insurance": "insurer", "Other Insurance Companies": "insurer"}
TYPE_OF_INDUSTRY = {"Banks": "bank", "Insurance": "insurer"}        # when the source names only the industry above
LENDERS_HIDE_IN = ("Finance", "Capital Markets")                       # ... and here it says nothing about lending


class CompanyListError(Exception):
    """The inputs do not give a list that can be trusted; the old one stays."""


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def _levels(structure: dict) -> dict:
    """{plain name: (sector, industry, basic industry)}. A basic industry stands in the guideline only once; for a few companies
    the source names only the industry above it, then the basic industry stays empty unless there is just one."""
    pairs = [(s, i, basics) for s, inds in structure["industries"].items() for i, basics in inds.items()]
    return {**{_key(i): (s, i, basics[0] if len(basics) == 1 else "") for s, i, basics in pairs},
            **{_key(b): (s, i, b) for s, i, basics in pairs for b in basics}}


def _one_each(rows: list[dict], what: str) -> dict:
    twice = [s for s, n in Counter(r["symbol"] for r in rows).items() if n > 1]
    if twice:
        raise CompanyListError(f"{what}: {', '.join(sorted(twice)[:5])} stand(s) in it twice")
    return {r["symbol"]: r for r in rows}


def _financial_type(industry: str, basic: str, lender: str) -> str:
    """'' = not known: only the industry above the basic one is named, and lenders and others stand in it side by side."""
    if basic:
        return TYPE_OF.get(basic) or ("nbfc" if lender == "yes" else "other_financial")
    return TYPE_OF_INDUSTRY.get(industry) or ("nbfc" if lender == "yes" else "" if industry in LENDERS_HIDE_IN else "other_financial")


def _carried(rows: dict, listed: dict, renamed: dict, done: dict) -> dict:
    """A source that still holds a company under its old symbol gives it under the new one (reviewed renames, {old: new})."""
    out = dict(rows)
    for old, new in renamed.items():
        if old in out and new in listed and old not in listed:
            row = out.pop(old)
            out.setdefault(new, {**row, "symbol": new})
            done[old] = new
    return out


def build(symbols: list[dict], nifty500: list[dict], total_market: list[dict], details: list[dict], structure: dict, *, asof: str,
          not_companies=(), renamed: dict | None = None, lending_groups=(), ended: dict | None = None,
          began: dict | None = None) -> tuple[list[dict], dict]:
    """-> (rows with COLUMNS, sorted by symbol; report for the manifest). renamed {old symbol: symbol now}, the reviewed rows;
    lending_groups: symbols; ended {symbol: (last session, close)}, began {symbol: (first session, previous close)}."""
    listed, done = _one_each(symbols, "NSE's list"), {}
    n500, market, det = (_carried(_one_each(rows, what), listed, renamed or {}, done) for rows, what in
                         ((nifty500, "nifty500.csv"), (total_market, "Total Market list"), (details, "company_details.csv")))
    unknown_now = {s for s in listed if not (s in n500 or s in market or s in det) and s not in not_companies}
    review = [r for r in renames.candidates({s: x for s, x in (ended or {}).items() if s not in listed and (s in n500 or s in market or s in det)},
                                            {s: x for s, x in (began or {}).items() if s in unknown_now})]
    levels, macro, aliases = _levels(structure), structure["sector_macro"], structure["aliases"]
    out, waiting, funds, conflicts, unknown, gone = [], [], [], [], {}, []
    for sym in sorted(set(listed) | set(n500) | {r["old"] for r in review}):
        own, tm, d = n500.get(sym), market.get(sym), det.get(sym)
        if not (own or tm or d) or sym in not_companies:
            if own or tm or d:
                raise CompanyListError(f"{sym} is called a company and not a company")
            (funds if sym in not_companies or sym.endswith("INAV") else waiting).append(sym)
            continue
        d = d or {"company_name": "", "industry_name": "", "lender": "", "source": ""}
        src = []
        found = levels.get(_key(d["industry_name"]))
        if d["industry_name"] and not found:
            unknown.setdefault(d["industry_name"], []).append(sym)
        given = own["sector"] if own else aliases.get(tm["nifty_industry"], tm["nifty_industry"]) if tm else ""
        if given:
            src.append(own["classification_source"] if own else "sector: niftyindices Total Market list Industry column")
        if found and given and found[0] != given:
            conflicts.append({"symbol": sym, "nse_indices": given, "second_source": f"{found[0]} / {found[2] or found[1]}"})
            found = None
        sector = given or (found[0] if found else "")
        industry, basic = (own["industry"], own["basic_industry"]) if own else ("", "")
        if found and industry in ("", found[1]) and basic in ("", found[2]) and not (industry and basic):
            industry, basic = found[1], found[2]
            src.append(f"{'industry' if given else 'sector, industry'}: {d['source']}, NSE Indices classification guideline 2023-07")
        fin = "" if not sector else "yes" if sector == classify.FINANCIAL_SECTOR else "no"
        if own:
            ftype = own["financial_type"]
        else:
            ftype = "" if not fin else "none" if fin == "no" else _financial_type(industry, basic, d["lender"])
        lender = "yes" if d["lender"] == "yes" or ftype in LENDER_TYPES or sym in lending_groups else \
            "no" if (d["lender"] == "no" and ftype) or ftype == "none" or own else ""
        if d["lender"]:
            src.append(f"lender: {d['source']}")
        if sym in lending_groups:
            src.append(f"lending group: {LENDING_GROUPS.name}")
        series = listed[sym]["series"] if sym in listed else own["series"] if own and own["series"] not in SERIES else ""
        if not series:
            gone.append(sym)
        out.append({"symbol": sym, "company_name": (own or tm or d)["company_name"], "isin": (own or tm or {}).get("isin", ""),
                    "series": series,
                    "nifty_industry": (own or tm or {}).get("nifty_industry", ""), "macro_sector": macro.get(sector, ""),
                    "sector": sector, "industry": industry, "basic_industry": basic, "is_financial": fin, "financial_type": ftype,
                    "classification_source": "; ".join(src), "asof": asof, "in_nifty500": "yes" if own else "no",
                    "lender_or_insurer": lender})
    report = {"companies": len(out), "in_nifty500": len(n500),
              "series": dict(sorted(Counter(r["series"] for r in out).items())),
              "industry_known": sum(1 for r in out if r["sector"]),
              "lender_or_insurer": {k or "not known": n for k, n in sorted(Counter(r["lender_or_insurer"] for r in out).items())},
              "no_industry": [r["symbol"] for r in out if not r["sector"]],
              "lender_not_known": [r["symbol"] for r in out if not r["lender_or_insurer"]],
              "conflicts": conflicts, "unknown_industry_names": unknown,
              "renamed": done, "rename_to_review": review, "not_in_segment": gone,
              "lending_groups_not_on_the_list": sorted(set(lending_groups) - {r["symbol"] for r in out}),
              "left_out": {"not_a_company": funds, "waiting": waiting}}
    return out, report


def read_rows(path: Path = OUT) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        if rd.fieldnames != COLUMNS:
            raise ValueError(f"{path}: header {rd.fieldnames} != {COLUMNS}")
        return list(rd)


def read_details(path: Path = DETAILS) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        rows = list(rd)
    if rd.fieldnames != DETAIL_COLUMNS or any(r["lender"] not in ("yes", "no", "") or not r["source"] for r in rows):
        raise CompanyListError(f"{Path(path).name}: wrong header, or a row without a source")
    return rows


def read_lending_groups(path: Path = LENDING_GROUPS) -> set[str]:
    with open(path, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if any(not all(r.get(k) for k in ("symbol", "why", "source", "reviewed_by", "reviewed_on")) for r in rows):
        raise CompanyListError(f"{Path(path).name}: a row without a reason, a source or a date")
    return set(_one_each(rows, Path(path).name))


def total_market_rows(path=None) -> tuple[list[dict], str]:
    """NSE Indices' Total Market list: the one fetched tonight when it is whole (that is where the industry of a new company comes from
    without anybody's help, D217), else the committed one. -> (rows, where from)"""
    if path:
        try:
            rows = constituents.parse(Path(path).read_bytes())
            if constituents.validate(rows, 700, 800)["ok"]:
                return rows, f"{Path(path).name} of tonight"
        except (OSError, constituents.ConstituentError):
            pass
    return constituents.parse(TOTAL_MARKET.read_bytes()), TOTAL_MARKET.relative_to(CONFIG_DIR).as_posix()


def committed_inputs() -> dict:
    """The sources that stand in the repo; NSE's symbol list comes from branch market-data."""
    from decision.ledger import rename_map
    return {"nifty500": classify.read_universe(CONFIG_DIR / "nifty500.csv"),
            "total_market": constituents.parse(TOTAL_MARKET.read_bytes()), "details": read_details(),
            "structure": classify.load_structure(), "renamed": rename_map(), "lending_groups": read_lending_groups(),
            "not_companies": set(json.loads(DETAILS_SOURCE.read_text(encoding="utf-8"))["not_companies"])}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Every company of NSE's main market")
    b = ap.add_subparsers(dest="cmd", required=True).add_parser("build")
    b.add_argument("--symbols", required=True, help="nse_equity_symbols.csv of branch market-data")
    b.add_argument("--asof", required=True, help="the day of that list")
    b.add_argument("--sme", help="NSE's own list of SME shares (json)")
    b.add_argument("--store", action="append", default=[], help="a price store: which symbols ended")
    b.add_argument("--first-quotes", help="NSE's first quote of the waiting symbols (json)")
    b.add_argument("--total-market", help="tonight's ind_niftytotalmarket_list.csv; without a whole one the committed list counts")
    b.add_argument("--out", default=str(OUT))
    b.add_argument("--manifest", default=str(MANIFEST))
    a = ap.parse_args(argv)
    from universe import symbol_master
    try:
        symbols = symbol_master.read_csv(a.symbols)
        odd = sorted({r["series"] for r in symbols} - set(SERIES))
        if odd:
            raise CompanyListError(f"NSE's list has series {odd}: decide first whether they belong on the list")
        first = json.loads(Path(a.first_quotes).read_text(encoding="utf-8")) if a.first_quotes else {}
        ended, began = renames.ended_and_began(a.store)
        began.update({s: (q["date"], q["prev_close"]) for s, q in first.items()})
        market, market_from = total_market_rows(a.total_market)
        rows, rep = build(symbols, asof=a.asof, ended=ended, began=began, **{**committed_inputs(), "total_market": market})
        sme = json.loads(Path(a.sme).read_text(encoding="utf-8")) if a.sme else None
        inside = sorted({r["symbol"] for r in rows} & set(sme["stocks"])) if sme else []
        if inside:
            raise CompanyListError(f"SME shares on the list: {inside[:5]}")
        old = {r["symbol"] for r in read_rows(Path(a.out))} if Path(a.out).exists() else set()
        if len(rows) < max(MIN_COMPANIES, (1 - MAX_SHRINK) * len(old)):
            raise CompanyListError(f"only {len(rows)} companies (the old list has {len(old)})")
        now = {r["symbol"] for r in rows}
        rep["left_the_list"], rep["new_on_the_list"] = sorted(old - now), sorted(now - old) if old else []
    except (CompanyListError, OSError, ValueError, KeyError) as e:
        print(f"ALL_COMPANIES REFUSED: {e}")
        return 1
    with open(a.out, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    man = {"file": Path(a.out).name, "asof": a.asof, "sha256": constituents.sha256(Path(a.out).read_bytes()),
           "decision": "D216, D237 (4), D240",
           "sme_check": {"nse_sme_shares": len(sme["stocks"]), "read_at": sme["read_at"], "on_this_list": 0} if sme else None, "sources": {
               "symbols": symbol_master.SOURCE, "sector_and_isin": "nifty500.csv and " + market_from,
               "industry_and_lender": "company_details.csv, see company_details_source.json",
               "groups_that_lend": LENDING_GROUPS.name, "new_symbols": renames.RENAMES_FILE.name}, **rep}
    Path(a.manifest).write_text(json.dumps(man, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for r in rep["rename_to_review"]:
        print(f"::warning::{r['new']} looks like the new symbol of {r['old']} (last close {r['old_last_close']} on {r['last_old_session']}, first "
              f"previous close the same on {r['first_new_session']}): look, then add the row to engine/config/symbol_renames.json")
    if rep["lending_groups_not_on_the_list"]:
        print(f"::warning::{LENDING_GROUPS.name}: not on the list: {', '.join(rep['lending_groups_not_on_the_list'])}")
    print(f"ALL_COMPANIES {rep['companies']} companies, industry known for {rep['industry_known']}, lenders and insurers "
          f"{rep['lender_or_insurer']}, waiting {len(rep['left_out']['waiting'])}, conflicts {len(rep['conflicts'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
