"""Write the two fundamentals input files and their coverage report (Step 3A). Standard library only.

Plain words: this is the ONLY way engine/inputs/fundamentals.csv and
engine/inputs/fundamentals_financials.csv are written (never by hand). It asks every source
that the GitHub probe proved working (engine/config/fundamentals_sources.json ->
field_groups.*.working_sources, each with a reader registered in READERS below) for its
numbers, checks units and sanity ranges, keeps one source + as-of date per row, and writes:

  engine/inputs/fundamentals.csv              non-financial stocks
  engine/inputs/fundamentals_financials.csv   lenders (is_financial = yes)
  engine/config/fundamentals_coverage.json    per field: eligible symbols, filled, and why the rest are not

A field no working source gives stays blank, so the scorer shows INSUFFICIENT_DATA. Nothing
is ever guessed, averaged or carried over from another stock.

Status on 8 Dec 2026 (probe log branch fundamentals-probe-log): no free official source gives
company financials, bank ratios or promoter pledge from GitHub, so READERS is empty and both
files stay header-only. The coverage report says so field by field.

CLI (the daily / weekly job may call it; it is safe to run any time):
  python engine/fundamentals_build.py build [--dry-run] [--asof YYYY-MM-DD]
  python engine/fundamentals_build.py coverage          # print the coverage table only
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
import tempfile
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

import fundamentals  # noqa: E402
import quality_lists  # noqa: E402

CONFIG = ENGINE / "config" / "fundamentals_sources.json"
UNIVERSE = ENGINE / "config" / "universe" / "nifty500.csv"
UNIVERSE_DIR = ENGINE / "config" / "universe"
COVERAGE = ENGINE / "config" / "fundamentals_coverage.json"
OVERRIDES = UNIVERSE_DIR / "classification_overrides.csv"

# source id -> reader(universe_rows, asof) -> {SYM: {"values": {field: float}, "source": url, "asof": iso}}
# A reader is added here only after the probe shows its source working from GitHub in 2+ runs.
READERS: dict = {}


class UnitError(ValueError):
    """A value's unit is unknown or the value is impossible for that unit."""


# ---------------------------------------------------------------- unit checks
def to_pct(value: float, unit: str) -> float:
    """Percent from a source value. unit 'pct' (12.5 = 12.5%) or 'fraction' (0.125 = 12.5%).
    A 'fraction' above 5 in size is refused: it is almost surely already a percent."""
    if unit == "pct":
        return float(value)
    if unit == "fraction":
        if abs(value) > 5:
            raise UnitError(f"fraction {value} is too large to be a fraction (already a percent?)")
        return float(value) * 100.0
    raise UnitError(f"unknown percent unit {unit!r}")


_RS = {"rupees": 1.0, "thousand": 1e3, "lakh": 1e5, "million": 1e6, "crore": 1e7, "billion": 1e9}


def to_crore(value: float, unit: str) -> float:
    """Rupee amount in crore (1 crore = 100 lakh = 10,000,000 rupees)."""
    if unit not in _RS:
        raise UnitError(f"unknown money unit {unit!r} (allowed: {', '.join(_RS)})")
    return float(value) * _RS[unit] / 1e7


def ratio(numerator: float | None, denominator: float | None, *, need_positive_denominator: bool = True):
    """numerator / denominator, or None when it is meaningless (missing, zero, or negative base).
    Used for OCF/PAT and D/E: a negative PAT or equity makes the ratio's sign misleading -> None."""
    if numerator is None or denominator is None or denominator == 0:
        return None
    if need_positive_denominator and denominator < 0:
        return None
    return float(numerator) / float(denominator)


# ---------------------------------------------------------------- inputs
def load_universe(path: Path = UNIVERSE) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as fh:
        return [{"symbol": r["symbol"].strip().upper(),
                 "is_financial": (r.get("is_financial") or "").strip().lower() == "yes",
                 "financial_type": (r.get("financial_type") or "").strip()}
                for r in csv.DictReader(fh) if (r.get("symbol") or "").strip()]


def latest_liquidity(directory: Path = UNIVERSE_DIR) -> Path | None:
    files = sorted(p for p in Path(directory).glob("liquidity_????-??-??.csv"))
    return files[-1] if files else None


def eligible_symbols(liquidity_csv: Path | None) -> tuple[set[str] | None, str]:
    """Symbols kept by the liquidity screen (status KEEP). None = no screen file (all universe used)."""
    if not liquidity_csv or not Path(liquidity_csv).exists():
        return None, "no liquidity screen file; every universe symbol counted as eligible"
    with open(liquidity_csv, encoding="utf-8", newline="") as fh:
        keep = {r["symbol"].strip().upper() for r in csv.DictReader(fh) if (r.get("status") or "").strip() == "KEEP"}
    return keep, Path(liquidity_csv).name


# ---------------------------------------------------------------- build
def collect(universe: list[dict], config: dict, asof: str, readers: dict | None = None) -> tuple[dict, dict]:
    """Run every working reader. -> ({kind: {SYM: row}}, {field: {source_id: count}}, problems in rows)."""
    readers = READERS if readers is None else readers
    kind_of = {u["symbol"]: ("financial" if u["is_financial"] else "non_financial") for u in universe}
    rows = {"non_financial": {}, "financial": {}}
    log = {"problems": [], "filled_by": {}}
    for gname, g in config.get("field_groups", {}).items():
        for sid in g.get("working_sources", []):
            reader = readers.get(sid)
            if reader is None:
                if g.get("files"):
                    log["problems"].append(f"{gname}: source {sid} is marked working but has no reader")
                continue
            try:
                got = reader(universe, asof)
            except Exception as e:  # noqa: BLE001 - one failing source must not stop the others
                log["problems"].append(f"{gname}: reader {sid} failed: {type(e).__name__}: {e}"[:300])
                continue
            for sym, rec in got.items():
                kind = kind_of.get(sym)
                if kind is None or kind not in g.get("files", []):
                    continue
                allowed = set(fundamentals.KINDS[kind]["ranges"]) & set(g["fields"])
                row = rows[kind].setdefault(sym, {"values": {}, "source": rec["source"], "asof": rec["asof"]})
                if (row["source"], row["asof"]) != (rec["source"], rec["asof"]):
                    log["problems"].append(f"{sym}: {sid} gives a second source/asof for one row; its fields "
                                           "are not used (one source per row)")
                    continue
                for f, v in rec["values"].items():
                    if f in allowed and v is not None:
                        row["values"][f] = v
                        log["filled_by"].setdefault(f, {}).setdefault(sid, 0)
                        log["filled_by"][f][sid] += 1
    return rows, log


def write_file(kind: str, rows: dict, path: Path) -> None:
    cols = fundamentals.columns(kind)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(cols)
        for sym in sorted(rows):
            r = rows[sym]
            if not r["values"]:
                continue
            w.writerow([sym, *[_fmt(r["values"].get(f)) for f in cols[1:-2]], r["source"], r["asof"]])


def _fmt(v) -> str:
    return "" if v is None else f"{v:.4f}".rstrip("0").rstrip(".")


def validate_written(kind: str, rows: dict, today: dt.date) -> list[str]:
    """Write to a temp file and load it back through fundamentals.load (D16 sanity ranges,
    source/asof checks). Any rejected row means nothing is written."""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "check.csv"
        write_file(kind, rows, p)
        res = fundamentals.load(p, kind=kind, today=today)
    return ([res["file_error"]] if res["file_error"] else []) + res["problems"]


def coverage(universe: list[dict], eligible: set[str] | None, rows: dict, config: dict, log: dict, *,
             asof: str, liquidity_name: str) -> dict:
    elig = [u for u in universe if eligible is None or u["symbol"] in eligible]
    by_kind = {"non_financial": [u for u in elig if not u["is_financial"]],
               "financial": [u for u in elig if u["is_financial"]]}
    groups = config.get("field_groups", {})
    files = {}
    for kind, members in by_kind.items():
        fname = Path(fundamentals.KINDS[kind]["default_path"]).name
        fields = {}
        for f in fundamentals.KINDS[kind]["ranges"]:
            filled = sum(1 for u in members if f in rows[kind].get(u["symbol"], {}).get("values", {}))
            g = next((gn for gn, gv in groups.items() if f in gv.get("fields", []) and kind in gv.get("files", [])),
                     None)
            why = None
            if filled < len(members):
                why = groups[g]["why_missing"] if g else "no source group lists this field"
            fields[f] = {"eligible": len(members), "filled": filled, "missing": len(members) - filled,
                         "source_group": g, "filled_by": log["filled_by"].get(f, {}), "why_missing": why}
        files[fname] = {"eligible_symbols": len(members),
                        "rows_written": sum(1 for r in rows[kind].values() if r["values"]),
                        "fields": fields}
    ftypes = {}
    for u in by_kind["financial"]:
        ftypes[u["financial_type"] or "unresolved"] = ftypes.get(u["financial_type"] or "unresolved", 0) + 1
    scored_possible = 0
    for kind, members in by_kind.items():
        need = [f for f in fundamentals.KINDS[kind]["ranges"] if f not in ("pe", "pe_5y_median", "pb", "pb_5y_median")]
        for u in members:
            vals = rows[kind].get(u["symbol"], {}).get("values", {})
            if "promoter_pledge_pct" in vals and sum(1 for f in need if f in vals) >= 0.8 * len(need):
                scored_possible += 1
    return {
        "schema": "fundamentals-coverage-1.0",
        "asof": asof,
        "generated_by": "engine/fundamentals_build.py",
        "universe_file": "engine/config/universe/nifty500.csv",
        "liquidity_file": liquidity_name,
        "eligible_symbols": len(elig),
        "eligible_non_financial": len(by_kind["non_financial"]),
        "eligible_financial": len(by_kind["financial"]),
        "eligible_financial_by_type": dict(sorted(ftypes.items())),
        "quality_model_note": "Since 8 Dec 2026 (Jay) the model's quality half comes from the NSE Indices quality "
                              "lists (engine/quality_lists.py, model.json quality_source=nse_quality_lists). These "
                              "fundamentals files serve only the legacy mode (quality_source=fundamentals), kept "
                              "for a future free source.",
        "quality_lists": _quality_coverage(universe, eligible, asof),
        "symbols_with_enough_quality_inputs": scored_possible,
        "gate_note": "Legacy mode only: scoring.rank_universe needs a known promoter_pledge_pct and >= 80% of "
                     "quality inputs; a stock without them is INSUFFICIENT_DATA (never ranked on a guess).",
        "files": files,
        "field_groups": {gn: {"working_sources": gv.get("working_sources", []),
                              "candidates": gv.get("candidates", []), "why_missing": gv.get("why_missing")}
                         for gn, gv in groups.items()},
        "probe": config.get("probe_runs", {}),
        "problems": log["problems"],
        "lender_type_evidence": config.get("lender_type_evidence", []),
    }


def _quality_coverage(universe: list[dict], eligible: set[str] | None, asof: str) -> dict:
    snap_dir = quality_lists.latest_snapshot_dir()
    snap = quality_lists.load_snapshot(snap_dir, today=dt.date.fromisoformat(asof))
    sc = quality_lists.score([u["symbol"] for u in universe], snap)
    man = snap.get("manifest") or {}
    return {"snapshot": man.get("snapshot_date"), "effective_from": man.get("effective_from"),
            "status": snap["status"], "error": snap["error"], **quality_lists.coverage(sc, eligible)}


def build(*, universe_path: Path = UNIVERSE, liquidity: Path | None = None, config_path: Path = CONFIG,
          out_dir: Path | None = None, coverage_path: Path | None = COVERAGE, asof: str | None = None,
          dry_run: bool = False, readers: dict | None = None, today: dt.date | None = None, out=print) -> int:
    today = today or dt.date.today()
    asof = asof or today.isoformat()
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    universe = load_universe(universe_path)
    liq = liquidity if liquidity is not None else latest_liquidity(Path(universe_path).parent)
    eligible, liq_name = eligible_symbols(liq)
    rows, log = collect(universe, config, asof, readers)
    bad = []
    for kind in ("non_financial", "financial"):
        bad += [f"{kind}: {p}" for p in validate_written(kind, rows[kind], today)]
    cov = coverage(universe, eligible, rows, config, log, asof=asof, liquidity_name=liq_name)
    for line in table(cov):
        out(line)
    if bad:
        for p in bad:
            out(f"PROBLEM {p}")
        out("RESULT NOT WRITTEN (a row failed the fundamentals.py checks)")
        return 1
    if dry_run:
        out("RESULT DRY RUN (nothing written)")
        return 0
    out_dir = Path(out_dir) if out_dir else ENGINE / "inputs"
    for kind in ("non_financial", "financial"):
        write_file(kind, rows[kind], out_dir / Path(fundamentals.KINDS[kind]["default_path"]).name)
    if coverage_path:
        Path(coverage_path).write_text(json.dumps(cov, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    out(f"RESULT WRITTEN {out_dir} (+ coverage {coverage_path})")
    return 0


def table(cov: dict) -> list[str]:
    lines = [f"Fundamentals coverage asof {cov['asof']}: {cov['eligible_symbols']} eligible symbols "
             f"({cov['eligible_non_financial']} non-financial, {cov['eligible_financial']} financial "
             f"{cov['eligible_financial_by_type']}); liquidity {cov['liquidity_file']}",
             f"{'file':32} {'field':20} {'eligible':>8} {'filled':>6}  why missing"]
    for fname, f in cov["files"].items():
        for field, c in f["fields"].items():
            lines.append(f"{fname:32} {field:20} {c['eligible']:>8} {c['filled']:>6}  "
                         f"{(c['why_missing'] or '-')[:90]}")
    q = cov.get("quality_lists") or {}
    lines.append(f"NSE quality lists (the model's quality half): snapshot {q.get('snapshot')} status {q.get('status')}: "
                 f"{q.get('scored')} of {q.get('symbols')} eligible scored, {q.get('non_zero')} non-zero")
    lines.append(f"legacy fundamentals mode - symbols with enough quality inputs: "
                 f"{cov['symbols_with_enough_quality_inputs']}")
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="run working readers, write both files and the coverage report")
    b.add_argument("--dry-run", action="store_true")
    b.add_argument("--asof")
    b.add_argument("--universe", default=str(UNIVERSE))
    b.add_argument("--liquidity", help="liquidity screen CSV (default: newest dated file)")
    b.add_argument("--out-dir")
    b.add_argument("--coverage", default=str(COVERAGE))
    sub.add_parser("coverage", help="print the committed coverage report as a table")
    a = ap.parse_args(argv)
    if a.cmd == "coverage":
        cov = json.loads(COVERAGE.read_text(encoding="utf-8"))
        print("\n".join(table(cov)))
        return 0
    return build(universe_path=Path(a.universe), liquidity=Path(a.liquidity) if a.liquidity else None,
                 out_dir=Path(a.out_dir) if a.out_dir else None, coverage_path=Path(a.coverage),
                 asof=a.asof, dry_run=a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
