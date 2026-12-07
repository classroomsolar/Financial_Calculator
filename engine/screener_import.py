"""Import Sir's quarterly Screener.in screen export into the two fundamentals files (decision D3).

Plain words: Sir downloads his Screener screen once a quarter (his own login, by hand, personal
use - no scraping). This script reads that file, picks the columns it recognises, checks units,
and writes rows in exactly the format engine/fundamentals.py validates:
  fundamentals.csv             non-financial companies
  fundamentals_financials.csv  banks and NBFCs (financial_type bank/nbfc in the universe file)
Every row carries a source (the export's file name) and an as-of date. A number the export does
not have stays blank and is listed in the report as INSUFFICIENT_DATA - never guessed.

Column names and units: engine/config/screener_columns.json (marked VERIFY until Sir's first real
export is checked). Readers: .csv, and .xlsx through the standard library (zipfile + xml).

Never writes into engine/inputs/ (Step 3 does that after review):
  python engine/screener_import.py --in EXPORT.xlsx --asof YYYY-MM-DD --out-dir DIR \
      [--universe engine/config/universe/nifty500.csv] [--map engine/config/screener_columns.json]
Exit 0 = files written (gaps are reported, not errors); 1 = the export could not be used.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import re
import statistics
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

import fundamentals  # noqa: E402

MAP_FILE = ENGINE / "config" / "screener_columns.json"
UNIVERSE_FILE = ENGINE / "config" / "universe" / "nifty500.csv"
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "rel": "http://schemas.openxmlformats.org/package/2006/relationships"}
OUT_NAMES = {"non_financial": "fundamentals.csv", "financial": "fundamentals_financials.csv"}
_BAD_CRORE = re.compile(r"\b(lakh|lac|lacs|million|mn|billion|bn)\b", re.I)


class ImportError_(Exception):
    """The export cannot be used at all (wrong file, no symbol column...)."""


# ---------------- readers ----------------
def _col_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def read_xlsx(path: Path) -> list[list[str]]:
    """First worksheet of an .xlsx as rows of strings (standard library only)."""
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise ImportError_(f"{Path(path).name} is not an .xlsx file ({e})") from e
    with z:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        first = wb.find("m:sheets/m:sheet", NS)
        if first is None:
            raise ImportError_("workbook has no sheets")
        rid = first.get(f"{{{NS['r']}}}id")
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        target = next((r.get("Target") for r in rels.findall("rel:Relationship", NS) if r.get("Id") == rid), None)
        if not target:
            raise ImportError_("first sheet not found in workbook relationships")
        target = target.lstrip("/")
        sheet_path = target if target.startswith("xl/") else "xl/" + target
        root = ET.fromstring(z.read(sheet_path))
        rows = []
        for row in root.iter(f"{{{NS['m']}}}row"):
            cells = {}
            for c in row.findall("m:c", NS):
                t = c.get("t")
                v = c.find("m:v", NS)
                if t == "s" and v is not None:
                    val = shared[int(v.text)]
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t"))
                else:
                    val = v.text if v is not None and v.text is not None else ""
                cells[_col_index(c.get("r"))] = val
            if cells:
                rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
        return rows


def read_csv_rows(path: Path) -> list[list[str]]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return [r for r in csv.reader(fh)]


def read_export(path: Path) -> list[list[str]]:
    p = Path(path)
    if p.suffix.lower() == ".xlsx":
        return read_xlsx(p)
    if p.suffix.lower() == ".csv":
        return read_csv_rows(p)
    raise ImportError_(f"{p.name}: only .xlsx and .csv exports are supported")


# ---------------- mapping ----------------
def norm(h: str) -> str:
    h = re.sub(r"<br\s*/?>", " ", h or "", flags=re.I)
    return re.sub(r"\s+", " ", h).strip().rstrip(":").strip().lower()


def find_header(rows: list[list[str]], symbol_aliases: list[str]) -> int:
    want = {norm(a) for a in symbol_aliases}
    for i, r in enumerate(rows[:20]):
        if want & {norm(c) for c in r}:
            return i
    raise ImportError_("no header row with an NSE code column found (aliases: " + ", ".join(symbol_aliases)
                       + "). Add the 'NSE Code' column to the Screener screen and export again.")


def locate(header: list[str], aliases: list[str]) -> tuple[int | None, str | None]:
    idx = {norm(h): i for i, h in enumerate(header)}
    for a in aliases:
        if norm(a) in idx:
            return idx[norm(a)], header[idx[norm(a)]]
    return None, None


def parse_number(raw: str) -> tuple[float | None, str | None]:
    s = (raw or "").strip().replace(",", "")
    if s in ("", "-", "--", "NA", "N/A", "na", "n/a"):
        return None, None
    s = s.rstrip("%").strip()
    try:
        v = float(s)
    except ValueError:
        return None, f"'{raw}' is not a number"
    if v != v or v in (float("inf"), float("-inf")):
        return None, f"'{raw}' is not finite"
    return v, None


def _column_values(body, i):
    out, errs = [], []
    for r in body:
        v, e = parse_number(r[i] if i < len(r) else "")
        out.append(v)
        errs.append(e)
    return out, errs


def import_export(path: Path, *, asof: str, universe: dict[str, dict], mapping: dict) -> dict:
    """-> {"rows": {kind: [row dicts]}, "report": {...}} (nothing written here)."""
    try:
        d = dt.date.fromisoformat(asof)
    except ValueError as e:
        raise ImportError_(f"--asof {asof!r} is not YYYY-MM-DD") from e
    if d > dt.date.today():
        raise ImportError_(f"--asof {asof} is in the future")
    rows = read_export(path)
    if not rows:
        raise ImportError_("export is empty")
    h = find_header(rows, mapping["symbol_column"]["aliases"])
    header, body = rows[h], [r for r in rows[h + 1:] if any((c or "").strip() for c in r)]
    sym_i, _ = locate(header, mapping["symbol_column"]["aliases"])
    name_i, _ = locate(header, mapping["name_column"]["aliases"])
    report = {"file": Path(path).name, "asof": asof, "header_row": h + 1, "export_rows": len(body),
              "columns_in_export": header, "mapped": {}, "missing_fields": {}, "unit_problems": [],
              "value_problems": [], "skipped_rows": [], "insufficient_data": {}, "not_in_universe": [],
              "financial_not_lender": [], "rows_written": {}}
    source = f"Screener.in screen export {Path(path).name} (Sir's own login, personal use; D3)"
    # resolve every field to a column (or a derived pair)
    columns: dict[str, dict[str, list]] = {}
    for kind, fields in mapping["fields"].items():
        columns[kind] = {}
        report["mapped"][kind], report["missing_fields"][kind] = {}, []
        for field, spec in fields.items():
            if spec.get("derived") == "ratio":
                ni, nh = locate(header, spec["numerator"]["aliases"])
                di, dh = locate(header, spec["denominator"]["aliases"])
                if ni is None or di is None:
                    report["missing_fields"][kind].append(field)
                    continue
                bad = [x for x in (nh, dh) if _BAD_CRORE.search(x)]
                if bad or spec["numerator"]["unit"] != spec["denominator"]["unit"]:
                    report["unit_problems"].append(f"{kind}.{field}: headers {nh!r} / {dh!r} not both Rs crore; not computed")
                    report["missing_fields"][kind].append(field)
                    continue
                nv, ne = _column_values(body, ni)
                dv, de = _column_values(body, di)
                vals = [(a / b) if (a is not None and b not in (None, 0.0)) else None for a, b in zip(nv, dv)]
                errs = [x or y for x, y in zip(ne, de)]
                columns[kind][field] = [vals, errs]
                report["mapped"][kind][field] = f"{nh} / {dh}"
                continue
            i, hdr = locate(header, spec["aliases"])
            if i is None:
                report["missing_fields"][kind].append(field)
                continue
            vals, errs = _column_values(body, i)
            if spec.get("unit") == "rs_crore" and _BAD_CRORE.search(hdr):
                report["unit_problems"].append(f"{kind}.{field}: header {hdr!r} is not Rs crore; column ignored")
                report["missing_fields"][kind].append(field)
                continue
            nums = [abs(v) for v in vals if v is not None]
            if spec.get("fraction_check") and len(nums) >= 10 and statistics.median(nums) < 1:
                report["unit_problems"].append(f"{kind}.{field}: column {hdr!r} median {statistics.median(nums):g} "
                                               "looks like fractions, not percent (UNIT_SUSPECT_FRACTION); column ignored")
                report["missing_fields"][kind].append(field)
                continue
            columns[kind][field] = [vals, errs]
            report["mapped"][kind][field] = hdr
    out = {"non_financial": [], "financial": []}
    seen: dict[str, list[int]] = {}
    for n, r in enumerate(body, start=h + 2):
        sym = (r[sym_i] if sym_i < len(r) else "").strip().upper()
        if sym:
            seen.setdefault(sym, []).append(n)
    for n, r in enumerate(body, start=h + 2):
        j = n - h - 2
        sym = (r[sym_i] if sym_i < len(r) else "").strip().upper()
        name = r[name_i].strip() if name_i is not None and name_i < len(r) else ""
        if not sym:
            report["skipped_rows"].append({"line": n, "name": name, "reason": "no NSE code (BSE-only or blank)"})
            continue
        if len(seen[sym]) > 1:
            report["skipped_rows"].append({"line": n, "symbol": sym, "reason": f"duplicate NSE code on lines {seen[sym]}"})
            continue
        u = universe.get(sym)
        if u is None:
            report["not_in_universe"].append(sym)
            continue
        if u.get("is_financial") == "yes":
            if u.get("financial_type") in mapping["lender_types"]:
                kind = "financial"
            else:
                report["financial_not_lender"].append({"symbol": sym, "financial_type": u.get("financial_type") or None})
                continue
        elif u.get("is_financial") == "no":
            kind = "non_financial"
        else:
            report["skipped_rows"].append({"line": n, "symbol": sym, "reason": "universe has no sector for it"})
            continue
        row = {"symbol": sym}
        missing = []
        for field in fundamentals.KINDS[kind]["ranges"]:
            col = columns[kind].get(field)
            v = col[0][j] if col else None
            if col and col[1][j]:
                report["value_problems"].append(f"line {n} {sym} {field}: {col[1][j]}")
            row[field] = "" if v is None else f"{v:.6g}"
            if v is None:
                missing.append(field)
        row["source"], row["asof"] = source, asof
        if missing:
            report["insufficient_data"][sym] = missing
        out[kind].append(row)
    return {"rows": out, "report": report}


def write_outputs(result: dict, out_dir: Path) -> dict:
    """Write both files, then load them back through engine/fundamentals.py (same checks as the
    daily run) and add its verdict to the report."""
    out_dir = Path(out_dir)
    inputs = (ENGINE / "inputs").resolve()
    if out_dir.resolve() == inputs or inputs in out_dir.resolve().parents:
        raise ImportError_("refusing to write into engine/inputs/ (Step 3 reviews and copies the files)")
    out_dir.mkdir(parents=True, exist_ok=True)
    rep = result["report"]
    for kind, name in OUT_NAMES.items():
        p = out_dir / name
        with open(p, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fundamentals.columns(kind), lineterminator="\n")
            w.writeheader()
            w.writerows(sorted(result["rows"][kind], key=lambda r: r["symbol"]))
        chk = fundamentals.load(p, kind)
        rep["rows_written"][kind] = {"file": str(p), "rows": len(result["rows"][kind]),
                                     "accepted_by_fundamentals_py": len(chk["rows"]),
                                     "rejected": chk["problems"][:50]}
    (out_dir / "screener_import_report.json").write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    return rep


def load_universe(path: Path) -> dict[str, dict]:
    with open(path, encoding="utf-8", newline="") as fh:
        return {r["symbol"].strip().upper(): r for r in csv.DictReader(fh)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Screener export -> fundamentals files (D3)")
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--asof", required=True, help="date the export's data refers to (YYYY-MM-DD)")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--universe", default=str(UNIVERSE_FILE))
    ap.add_argument("--map", default=str(MAP_FILE))
    a = ap.parse_args(argv)
    try:
        uni = load_universe(Path(a.universe))
        mapping = json.loads(Path(a.map).read_text(encoding="utf-8"))
        res = import_export(Path(a.inp), asof=a.asof, universe=uni, mapping=mapping)
        rep = write_outputs(res, Path(a.out_dir))
    except (ImportError_, OSError) as e:
        print(f"IMPORT FAILED: {e}")
        return 1
    written = ", ".join(f"{k}: {v['rows']}" for k, v in rep["rows_written"].items())
    print(f"export rows {rep['export_rows']}; written {written}; "
          f"missing fields {rep['missing_fields']}; rows with gaps {len(rep['insufficient_data'])}; "
          f"not in universe {len(rep['not_in_universe'])}; financial non-lenders {len(rep['financial_not_lender'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
