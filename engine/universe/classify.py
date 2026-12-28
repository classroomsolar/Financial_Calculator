"""Industry map for the universe: macro sector -> sector -> industry -> basic industry, plus
is_financial and financial_type (bank / nbfc / insurer / other_financial / none).

Where each level comes from (nothing is guessed; an unsourced level stays empty with a reason):
  sector          the "Industry" column of the official niftyindices constituent CSV. That column
                  holds the SECTOR level of the NSE Indices classification (all 22 values match the
                  guideline's sector names; a value that does not match is reported, not mapped).
  macro_sector    the guideline's table (config/universe/nse_industry_structure.json): every sector
                  belongs to exactly one macro-economic sector.
  industry /      (1) a reviewed row in config/universe/classification_overrides.csv (own source), else
  basic_industry  (2) membership of an official sectoral index list whose scope fixes it (e.g. Nifty PSU
                  Bank -> Banks / Public Sector Bank; see sources.json), else
                  (3) the guideline leaves exactly one child (e.g. sector Realty has one industry, Realty).
                  Otherwise empty: NSE's MCP endpoint publishes no industry fields (checked 7 Dec 2026:
                  get_bulk_quote, search_symbols, cm_get_stock_quote, cm_get_equity_stocks).
  is_financial    "yes" when the sector is Financial Services (sourced), else "no".
  financial_type  overrides, else official sectoral index membership (bank / nbfc / insurer lists in
                  sources.json); a stock in lists of two different types, or in none, stays empty.
                  "none" for every non-financial stock.

CLI:
  python engine/universe/classify.py build --nifty500 FILE --lists-dir DIR --asof YYYY-MM-DD \
      [--overrides FILE] [--out engine/config/universe/nifty500.csv] [--coverage FILE]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from fundamentals import check_source  # noqa: E402
from universe import constituents  # noqa: E402

CONFIG_DIR = constituents.CONFIG_DIR
STRUCTURE_FILE = CONFIG_DIR / "nse_industry_structure.json"
OVERRIDES_FILE = CONFIG_DIR / "classification_overrides.csv"
OUTPUT_COLUMNS = ["symbol", "company_name", "isin", "series", "nifty_industry", "macro_sector", "sector",
                  "industry", "basic_industry", "is_financial", "financial_type", "classification_source", "asof"]
FINANCIAL_TYPES = ("bank", "nbfc", "insurer", "other_financial")
FINANCIAL_SECTOR = "Financial Services"
OVERRIDE_COLUMNS = ["symbol", "industry", "basic_industry", "financial_type", "source", "reviewed_by", "reviewed_on"]


def load_structure(path: Path = STRUCTURE_FILE) -> dict:
    """-> {"sector_macro": {sector: macro}, "industries": {sector: {industry: [basic...]}}, "doc": raw}"""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    sector_macro, industries = {}, {}
    for macro, sectors in doc["structure"].items():
        for sector, inds in sectors.items():
            if sector in sector_macro:
                raise ValueError(f"sector {sector} under two macro sectors")
            sector_macro[sector] = macro
            industries[sector] = inds
    aliases = {}
    for alias, target in doc.get("csv_sector_aliases", {}).items():
        if alias.startswith("_"):
            continue
        if target not in sector_macro or alias != target.replace(",", ""):
            raise ValueError(f"alias {alias!r} -> {target!r} is not a comma-removal of a guideline sector")
        aliases[alias] = target
    return {"sector_macro": sector_macro, "industries": industries, "aliases": aliases, "doc": doc}


def load_overrides(path: Path, structure: dict, universe_syms: set[str]) -> tuple[dict, list[str]]:
    """Reviewed manual overrides. A row is used only if it is complete and consistent with the
    guideline; otherwise it is rejected whole and reported."""
    rows, problems, seen = {}, [], set()
    p = Path(path)
    if not p.exists():
        return rows, [f"{p.name} not found (no overrides used)"]
    with open(p, encoding="utf-8-sig", newline="") as fh:
        rd = csv.DictReader(fh)
        if [c.strip() for c in (rd.fieldnames or [])] != OVERRIDE_COLUMNS:
            return {}, [f"{p.name}: header must be {','.join(OVERRIDE_COLUMNS)}"]
        for i, r in enumerate(rd, start=2):
            r = {k: (v or "").strip() for k, v in r.items()}
            sym = r["symbol"].upper()
            errs = []
            if sym not in universe_syms:
                errs.append("symbol not in the universe file")
            why = check_source(r["source"])
            if why:
                errs.append(why)
            if not r["reviewed_by"]:
                errs.append("reviewed_by empty")
            try:
                dt.date.fromisoformat(r["reviewed_on"])
            except ValueError:
                errs.append("reviewed_on is not YYYY-MM-DD")
            if r["financial_type"] and r["financial_type"] not in FINANCIAL_TYPES + ("none",):
                errs.append(f"financial_type {r['financial_type']!r} not one of {FINANCIAL_TYPES + ('none',)}")
            all_inds = {i: b for s in structure["industries"].values() for i, b in s.items()}
            if r["industry"] and r["industry"] not in all_inds:
                errs.append(f"industry {r['industry']!r} not in the guideline")
            if r["basic_industry"]:
                parent = r["industry"] or None
                ok = any(r["basic_industry"] in b for i, b in all_inds.items() if parent in (None, i))
                if not ok:
                    errs.append(f"basic_industry {r['basic_industry']!r} not in the guideline under {parent}")
            if sym in seen:                      # audit #4 C11: every line, so a third one does not come back in
                errs.append("duplicate symbol")
            seen.add(sym)
            if errs:
                problems.append(f"overrides line {i} ({sym}): " + "; ".join(errs) + "; row rejected")
                rows.pop(sym, None)
                continue
            rows[sym] = {**r, "symbol": sym}
    return rows, problems


def build(universe_rows: list[dict], lists: dict[str, dict], structure: dict, *, asof: str,
          universe_file: str, overrides: dict | None = None) -> tuple[list[dict], dict]:
    """-> (output rows in OUTPUT_COLUMNS order, coverage report).

    lists: {key: {"spec": sources.json entry, "symbols": set, "file": name}} for the classification
    lists that were fetched; a list that could not be fetched is simply absent (and reported)."""
    overrides = overrides or {}
    sector_macro, industries = structure["sector_macro"], structure["industries"]
    all_inds = {i: b for s in industries.values() for i, b in s.items()}
    out, gaps = [], {"sector": [], "industry": [], "basic_industry": [], "financial_type": []}
    conflicts, unknown_sectors = [], {}
    for u in universe_rows:
        sym = u["symbol"]
        src = [f"sector: niftyindices {universe_file} Industry column"]
        raw_sector = structure.get("aliases", {}).get(u["nifty_industry"], u["nifty_industry"])
        sector = raw_sector if raw_sector in sector_macro else None
        if sector and sector != u["nifty_industry"]:
            src.append("sector name: commas restored per config csv_sector_aliases")
        if sector is None:
            unknown_sectors.setdefault(u["nifty_industry"], []).append(sym)
            gaps["sector"].append({"symbol": sym, "reason": f"Industry value {u['nifty_industry']!r} is not a sector "
                                                            "name in the 2023 guideline"})
        macro = sector_macro.get(sector) if sector else None
        if macro:
            src.append("macro_sector: NSE Indices classification guideline 2023-07")
        industry = basic = None
        ftype = None
        ov = overrides.get(sym)

        # ---- financial type from official sectoral index lists ----
        member_of = [k for k, L in lists.items() if sym in L["symbols"]]
        pos = [k for k in member_of if lists[k]["spec"].get("role") == "classification"]
        neg = [k for k in member_of if lists[k]["spec"].get("role") == "classification_negative"]
        types = sorted({lists[k]["spec"]["financial_type"] for k in pos})
        if pos and sector != FINANCIAL_SECTOR:
            conflicts.append({"symbol": sym, "issue": f"in {pos} but sector is {sector!r}; list ignored"})
            pos, types = [], []
        if len(types) > 1:
            conflicts.append({"symbol": sym, "issue": f"in lists of different types {types} ({pos}); type left empty"})
        elif len(types) == 1:
            t = types[0]
            bad_neg = [k for k in neg if lists[k]["spec"].get("not_financial_type") == t]
            if bad_neg:
                conflicts.append({"symbol": sym, "issue": f"{t} by {pos} but also in {bad_neg}; type left empty"})
            else:
                ftype = t
                specs = [lists[k]["spec"] for k in pos]
                inds = {s.get("industry") for s in specs if s.get("industry")}
                basics = {s.get("basic_industry") for s in specs if s.get("basic_industry")}
                if len(inds) == 1:
                    industry = inds.pop()
                if len(basics) == 1:
                    basic = basics.pop()
                src.append("financial_type: member of " + ", ".join(lists[k]["file"] for k in pos))

        # ---- industry from scope-fixed sectoral lists (NF-3, G017, D103) ----
        ind_keys = [k for k in member_of if lists[k]["spec"].get("role") == "industry"]
        fit = []
        for k in ind_keys:
            spec = lists[k]["spec"]
            if sector != spec.get("sector"):
                conflicts.append({"symbol": sym, "issue": f"in {k} (scope: {spec.get('industry')} under "
                                                          f"{spec.get('sector')!r}) but sector is {sector!r}; list ignored"})
            else:
                fit.append(k)
        fit_inds = {lists[k]["spec"]["industry"] for k in fit}
        if len(fit_inds) > 1:
            conflicts.append({"symbol": sym, "issue": f"in industry lists {fit} naming different industries; "
                                                      "industry left as it was"})
        elif fit_inds and industry is None:
            industry = fit_inds.pop()
            basics = {lists[k]["spec"].get("basic_industry") for k in fit if lists[k]["spec"].get("basic_industry")}
            if len(basics) == 1 and basic is None:
                basic = basics.pop()
            src.append("industry: member of " + ", ".join(lists[k]["file"] for k in fit)
                       + " (index scope fixes the industry; sources.json)")

        # ---- single-child rule from the guideline ----
        if sector and industry is None and len(industries[sector]) == 1:
            industry = next(iter(industries[sector]))
            src.append("industry: only industry under this sector in the guideline")
        if industry and basic is None and len(all_inds.get(industry, [])) == 1:
            basic = all_inds[industry][0]
            src.append("basic_industry: only basic industry under this industry in the guideline")

        # ---- reviewed overrides win ----
        if ov:
            if ov["industry"]:
                industry = ov["industry"]
            if ov["basic_industry"]:
                basic = ov["basic_industry"]
            if ov["financial_type"]:
                ftype = ov["financial_type"]
            src.append(f"override (reviewed by {ov['reviewed_by']} {ov['reviewed_on']}): {ov['source']}")

        if sector is None:
            is_fin = ""
        else:
            is_fin = "yes" if sector == FINANCIAL_SECTOR else "no"
        if is_fin == "no":
            if ftype and ftype != "none":
                conflicts.append({"symbol": sym, "issue": f"override says {ftype} but sector is {sector}; set to none"})
            ftype = "none"
        if industry is None:
            gaps["industry"].append({"symbol": sym, "reason": "no allowed per-stock source (guideline has "
                                     f"{len(industries.get(sector, {}))} industries under {sector!r})"})
        if basic is None:
            gaps["basic_industry"].append({"symbol": sym, "reason": "no allowed per-stock source"})
        if is_fin == "yes" and not ftype:
            gaps["financial_type"].append({"symbol": sym, "company_name": u["company_name"],
                                           "reason": "Financial Services stock in none (or conflicting) of the "
                                                     "official bank/NBFC/housing-finance/insurance lists; needs a "
                                                     "reviewed override row"})
        out.append({"symbol": sym, "company_name": u["company_name"], "isin": u["isin"], "series": u["series"],
                    "nifty_industry": u["nifty_industry"], "macro_sector": macro or "", "sector": sector or "",
                    "industry": industry or "", "basic_industry": basic or "", "is_financial": is_fin,
                    "financial_type": ftype or "", "classification_source": "; ".join(src), "asof": asof})
    n = len(out)
    filled = {lvl: n - len(gaps[lvl]) for lvl in ("sector", "industry", "basic_industry")}
    fin = [r for r in out if r["is_financial"] == "yes"]
    coverage = {
        "asof": asof, "rows": n,
        "filled": {**filled, "macro_sector": sum(1 for r in out if r["macro_sector"])},
        "financial": {"is_financial_yes": len(fin),
                      "by_type": {t: sum(1 for r in fin if r["financial_type"] == t) for t in FINANCIAL_TYPES},
                      "type_unresolved": len(gaps["financial_type"])},
        "unknown_sectors": unknown_sectors, "conflicts": conflicts, "gaps": gaps,
        "lists_used": {k: {"file": L["file"], "members": len(L["symbols"])} for k, L in lists.items()},
        "why_levels_missing": "NSE's MCP endpoint (bhavcopy and cm-market) returns no industry fields; the "
                              "niftyindices CSV gives only the sector. Industry/basic industry are filled only "
                              "where an official index list (financial lists; NF-3 industry lists, scope-fixed) "
                              "or the guideline's single-child rule fixes them.",
    }
    return out, coverage


def load_lists(lists_dir: Path, sources: dict) -> tuple[dict, list[str]]:
    lists, missing = {}, []
    for key, spec in sources["lists"].items():
        if spec.get("role") not in ("classification", "classification_negative", "industry"):
            continue
        name = spec["url"].rsplit("/", 1)[-1]
        p = Path(lists_dir) / name
        if not p.exists():
            missing.append(f"{key}: {name} not available")
            continue
        rows = constituents.parse(p.read_bytes())
        lists[key] = {"spec": spec, "symbols": {r["symbol"] for r in rows}, "file": name}
    return lists, missing


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=OUTPUT_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read_universe(path: Path) -> list[dict]:
    """Read engine/config/universe/nifty500.csv (the Step 3 contract file)."""
    with open(path, encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        if rd.fieldnames != OUTPUT_COLUMNS:
            raise ValueError(f"{path}: header {rd.fieldnames} != {OUTPUT_COLUMNS}")
        return list(rd)


def write_manifest(path: Path, raw_file: Path, lists_dir: Path, rows: list[dict], lists: dict, cov: dict,
                   out_csv: Path) -> dict:
    """nifty500_manifest.json: where the snapshot came from (from the workflow's fetch_log.json),
    its fingerprint, the classification lists used, and the survivorship limit."""
    from universe.backfill import SURVIVORSHIP_LIMIT
    log = json.loads((lists_dir / "fetch_log.json").read_text(encoding="utf-8"))
    entry = next(e for e in log["lists"].values() if e["file"] == raw_file.name) if raw_file.name in \
        {e["file"] for e in log["lists"].values()} else None
    data = raw_file.read_bytes()
    if entry is None or entry.get("sha256") != constituents.sha256(data):
        raise ValueError(f"{raw_file.name}: not in fetch_log.json or sha256 differs; refusing to write a manifest")
    v = constituents.validate(rows, 480, 520)
    rf = raw_file.resolve()
    man = {"file": rf.relative_to(CONFIG_DIR).as_posix() if CONFIG_DIR in rf.parents else raw_file.name,
           "source_url": entry["url"],
           "page_url": constituents.load_sources()["lists"]["nifty500"]["page_url"],
           "retrieved_at_ist": log["retrieved_at_ist"],
           "retrieved_how": f"GitHub Actions workflow market-data: plain HTTPS GET, User-Agent '{log['user_agent']}', "
                            f"HTTP {entry.get('http')}; exact bytes copied from branch market-data-log",
           "sha256": entry["sha256"], "bytes": entry["bytes"], "rows": len(rows),
           "columns": constituents.EXPECTED_HEADER,
           "validation": {k: v[k] for k in ("ok", "problems", "notes", "series", "industries")},
           "classified_file": out_csv.name, "classified_columns": OUTPUT_COLUMNS,
           "classification_lists": {k: {"file": L["file"], "members": len(L["symbols"]),
                                        "url": L["spec"]["url"],
                                        "sha256": next((e.get("sha256") for e in log["lists"].values()
                                                        if e["file"] == L["file"]), None)}
                                    for k, L in lists.items()},
           "classification_summary": {"filled": cov["filled"], "financial": cov["financial"],
                                      "conflicts": len(cov["conflicts"])},
           "survivorship_limit": SURVIVORSHIP_LIMIT,
           "review": "Next NSE Indices semi-annual reconstitution: refresh this snapshot (new dated folder), never "
                     "edit it in place."}
    path.write_text(json.dumps(man, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return man


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the classified universe file")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--nifty500", required=True)
    b.add_argument("--lists-dir", required=True)
    b.add_argument("--asof", required=True)
    b.add_argument("--overrides", default=str(OVERRIDES_FILE))
    b.add_argument("--out", default=str(CONFIG_DIR / "nifty500.csv"))
    b.add_argument("--coverage", default=str(CONFIG_DIR / "classification_coverage.json"))
    b.add_argument("--manifest", help="also write the universe manifest here (needs fetch_log.json in --lists-dir)")
    a = ap.parse_args(argv)
    p = Path(a.nifty500)
    rows = constituents.parse(p.read_bytes())
    v = constituents.validate(rows, 480, 520)
    if not v["ok"]:
        print("REFUSED:", v["problems"][:10])
        return 1
    structure = load_structure()
    lists, missing = load_lists(Path(a.lists_dir), constituents.load_sources())
    ov, ov_problems = load_overrides(Path(a.overrides), structure, {r["symbol"] for r in rows})
    out, cov = build(rows, lists, structure, asof=a.asof, universe_file=p.name, overrides=ov)
    cov["lists_missing"] = missing
    cov["override_problems"] = ov_problems
    write_csv(out, Path(a.out))
    Path(a.coverage).write_text(json.dumps(cov, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if a.manifest:
        write_manifest(Path(a.manifest), p, Path(a.lists_dir), rows, lists, cov, Path(a.out))
    print(f"{len(out)} rows -> {a.out}; filled {cov['filled']}; financial {cov['financial']}; "
          f"lists missing {missing}; conflicts {len(cov['conflicts'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
