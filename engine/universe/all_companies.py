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
SOURCES, the first one that answers wins:
  1. nifty500.csv                      sector of NSE Indices, reviewed bank / lender types
  2. NSE Indices' Total Market list    sector and ISIN of the 750 largest
  3. company_details.csv               read from mcapital.in (credit: Minerva Capital Research Solutions): the basic industry in the
                                       words of NSE Indices' own classification, and whether it files its accounts as a lender
The basic industry fixes industry, sector and macro sector through the guideline (nse_industry_structure.json). When it does not
fit the sector NSE Indices gives, that sector stays, the finer levels stay empty and the manifest names the company.
lender_or_insurer (D237 (4)): "yes" when source 3 calls it a lender or our own type is bank, nbfc or insurer; "no" when neither;
empty when nobody says so, also when source 3 only says "no lender" and the industry is not known (it files insurers as ordinary
companies). The quality score asks these companies no question about debt.

The live engine does not read this list before Batch 9 (plan/Plan.md 3z).

CLI:
  python engine/universe/all_companies.py build --symbols nse_equity_symbols.csv --asof YYYY-MM-DD [--sme FILE]
  --sme: NSE's own list of SME shares, {"read_at", "stocks": {symbol: series}}; one of them on the list = refused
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

from universe import classify, constituents  # noqa: E402

CONFIG_DIR = constituents.CONFIG_DIR
OUT, MANIFEST = CONFIG_DIR / "all_companies.csv", CONFIG_DIR / "all_companies_manifest.json"
DETAILS, DETAILS_SOURCE = CONFIG_DIR / "company_details.csv", CONFIG_DIR / "company_details_source.json"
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


def _financial_type(basic: str, lender: str) -> str:
    return TYPE_OF.get(basic) or ("nbfc" if lender == "yes" else "other_financial")


def build(symbols: list[dict], nifty500: list[dict], total_market: list[dict], details: list[dict], structure: dict, *, asof: str,
          not_companies=()) -> tuple[list[dict], dict]:
    """-> (rows with COLUMNS, sorted by symbol; report for the manifest)."""
    listed, n500 = _one_each(symbols, "NSE's list"), _one_each(nifty500, "nifty500.csv")
    market, det = _one_each(total_market, "Total Market list"), _one_each(details, "company_details.csv")
    levels, macro, aliases = _levels(structure), structure["sector_macro"], structure["aliases"]
    out, waiting, funds, conflicts, unknown = [], [], [], [], {}
    for sym in sorted(set(listed) | set(n500)):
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
            ftype = "" if not fin else "none" if fin == "no" else _financial_type(basic, d["lender"])
        lender = "yes" if d["lender"] == "yes" or ftype in LENDER_TYPES else \
            "no" if (d["lender"] == "no" and sector) or ftype == "none" or own else ""
        if d["lender"]:
            src.append(f"lender: {d['source']}")
        out.append({"symbol": sym, "company_name": (own or tm or d)["company_name"], "isin": (own or tm or {}).get("isin", ""),
                    "series": listed[sym]["series"] if sym in listed else own["series"],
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


def committed_inputs() -> dict:
    """The three sources that stand in the repo; NSE's symbol list comes from branch market-data."""
    return {"nifty500": classify.read_universe(CONFIG_DIR / "nifty500.csv"),
            "total_market": constituents.parse(TOTAL_MARKET.read_bytes()), "details": read_details(),
            "structure": classify.load_structure(),
            "not_companies": set(json.loads(DETAILS_SOURCE.read_text(encoding="utf-8"))["not_companies"])}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Every company of NSE's main market")
    b = ap.add_subparsers(dest="cmd", required=True).add_parser("build")
    b.add_argument("--symbols", required=True, help="nse_equity_symbols.csv of branch market-data")
    b.add_argument("--asof", required=True, help="the day of that list")
    b.add_argument("--sme", help="NSE's own list of SME shares (json)")
    b.add_argument("--out", default=str(OUT))
    b.add_argument("--manifest", default=str(MANIFEST))
    a = ap.parse_args(argv)
    from universe import symbol_master
    try:
        symbols = symbol_master.read_csv(a.symbols)
        odd = sorted({r["series"] for r in symbols} - set(SERIES))
        if odd:
            raise CompanyListError(f"NSE's list has series {odd}: decide first whether they belong on the list")
        rows, rep = build(symbols, asof=a.asof, **committed_inputs())
        sme = json.loads(Path(a.sme).read_text(encoding="utf-8")) if a.sme else None
        inside = sorted({r["symbol"] for r in rows} & set(sme["stocks"])) if sme else []
        if inside:
            raise CompanyListError(f"SME shares on the list: {inside[:5]}")
        old = len(read_rows(Path(a.out))) if Path(a.out).exists() else 0
        if len(rows) < max(MIN_COMPANIES, (1 - MAX_SHRINK) * old):
            raise CompanyListError(f"only {len(rows)} companies (the old list has {old})")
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
               "symbols": symbol_master.SOURCE, "sector_and_isin": "nifty500.csv and " + TOTAL_MARKET.relative_to(CONFIG_DIR).as_posix(),
               "industry_and_lender": "company_details.csv, see company_details_source.json"}, **rep}
    Path(a.manifest).write_text(json.dumps(man, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"ALL_COMPANIES {rep['companies']} companies, industry known for {rep['industry_known']}, lenders and insurers "
          f"{rep['lender_or_insurer']}, waiting {len(rep['left_out']['waiting'])}, conflicts {len(rep['conflicts'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
