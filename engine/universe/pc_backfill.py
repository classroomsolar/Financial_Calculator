"""MB-5 / G042: rebuild the price-store bars NSE's MCP cannot give back, from NSE CM bhavcopy files on Jay's own PC.

Why: NSE's MCP keeps one row per symbol and date. On 7,913 sessions of 106 symbols (register AB6-2, 6C-S3) it holds
a bond / T0 / block-deal row instead of the EQ row (SOURCE_SERIES_COLLISION), or no row at all although the next
bar's previous close proves a trade (NO_ROW_FROM_SOURCE). Nothing on GitHub can re-fetch them (CLAUDE.md rule 3);
the daily CM bhavcopy files that Jay downloads on his PC (PLAN-PC, D69) hold every series of every symbol.

NO NETWORK AT ALL: this script only reads files Jay put in a folder, and the market-data checkout he points it to.

Two file formats, detected by the HEADER ROW ONLY (never by the file name). Both header maps are written from
Claude's knowledge on 17 Dec 2026 and were NOT re-read from NSE that day [Medium - not re-read from NSE today].
A file whose header is not EXACTLY one of them is refused and its header printed, and the whole run stops before
anything is written - a wrong guess fails loudly on Jay's PC, it never writes bad bars:
  LEGACY_CM_BHAVCOPY  cmDDMONYYYYbhav.csv(.zip), sessions before 8 Jul 2024
  UDIFF_CM_BHAVCOPY   BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv(.zip), sessions from 8 Jul 2024
A .zip is read in memory (its .csv members), never extracted.

What `apply` does, per store symbol (status ok):
  1. bars = the bhavcopy rows of the symbol (the OLD symbol's rows up to a stitched rename's last old session), one
     per date by the store's own series rule (store.bars_from_mcp + store.normal_series: EQ first, then BE/BZ/RR/IV;
     BL, T0, N1..N9 bonds dropped) - the NTPC-style collision is resolved by the same rule the MCP rows go through;
  2. OVERLAP check (review I-3): on a date the store already holds, EVERY mapped field must agree - open, high, low,
     close within 0.005, volume exactly, traded value within 1e-6 relative (a field the store lacks is skipped);
     one mismatch refuses the FILE: the whole run stops, field and values printed, nothing written (a wrong column
     map or unit, e.g. traded value in lakhs, fails loudly);
  3. only dates the store lacks are added, never later than its last stored date (the daily job owns new sessions)
     and never before corporate_actions.checked_from (corporate actions were not checked there: BEFORE_CA_RANGE);
  4. JOIN check (prev_close join within 0.01): for every pair of neighbouring bars where one is new and no session
     lies between them, the later bar's previous close must equal the earlier close; on a corporate-action ex-date a
     difference is only reported (NSE may print an adjusted base price there); any other difference refuses the
     symbol (JOIN_MISMATCH);
  5. the adjusted series is rebuilt OFFLINE by the store's own code (backfill._adjusted) from the corporate-action
     rows already in the manifest: the factor price check (store.check_factors) and the residual check
     (store.residuals) run again on the filled series; a factor the filled series now contradicts refuses the symbol
     (FACTOR_CHECK_FAILED); new residual flags are kept as flags (reviewed under D15 / series_review.json);
  6. manifest: rows / dates / sha256, the filled dates leave series_unresolved_dates / series_repair_pending, the
     SOURCE_SERIES_COLLISION flag is recomputed, and `pc_backfill` records provenance PC_BACKFILL (dates, files with
     their format and sha256). backfill.verify then lists every such symbol under `pc_backfill` in the report.
All work happens in a staging folder; only an apply that is not --dry-run moves the files into the store and saves
the manifest, then runs the store's offline verify (coverage_report.json).

CLI (store = a local checkout of the `market-data` branch):
  python engine/universe/pc_backfill.py plan  --store DIR [--out dates.txt]
  python engine/universe/pc_backfill.py apply --store DIR --files FOLDER [--dry-run]
Exit codes: 0 = done (every symbol with rows written or nothing to do); 5 = a file was refused (unknown header,
two dates in one file, two files of one session that disagree, an overlap field mismatch, unreadable) - NOTHING
written; 6 = one or more symbols refused by a check (the others
written unless --dry-run); 2 = bad arguments / no manifest.
"""
from __future__ import annotations

import argparse
import copy
import csv
import datetime as dt
import gzip
import io
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from universe import backfill, store  # noqa: E402

PROVENANCE = "PC_BACKFILL"
JOIN_TOL = 0.01            # rupees: G042 "prev_close join within 0.01"
OVERLAP_TOL = 0.005        # prices: same rule as the verify spot check (stored close vs NSE close)
VOLUME_TOL = 0.5           # shares: whole numbers must be equal
TRADED_VALUE_REL = 1e-6    # rupees: NSE's MCP prints the value as a double with ~10 significant digits [Medium]
# Review I-3: a wrong header map (swapped columns, another unit) must fail loudly, so on every date the store already
# holds EVERY mapped field is compared. prev_close is not: NSE may print an adjusted base price on an ex-date in the
# bhavcopy while the MCP keeps it unadjusted [Medium], and the join check below already reads it.
OVERLAP_FIELDS = ("open", "high", "low", "close", "volume", "traded_value")
MAX_MEMBER_BYTES = 300 * 1024 * 1024
UDIFF_FROM = "2024-07-08"  # first UDiFF session (Gaps 18.7 G042) [Medium - forum report, not an NSE circular]

# [Medium - not re-read from NSE today] Header rows exactly as NSE prints them (legacy ends with a comma: an empty
# last cell, dropped before comparing). Map: store column -> file column.
FORMATS = {
    "LEGACY_CM_BHAVCOPY": {
        "header": ["SYMBOL", "SERIES", "OPEN", "HIGH", "LOW", "CLOSE", "LAST", "PREVCLOSE", "TOTTRDQTY", "TOTTRDVAL",
                   "TIMESTAMP", "TOTALTRADES", "ISIN"],
        "symbol": "SYMBOL", "series": "SERIES", "date": "TIMESTAMP", "date_format": "DD-MON-YYYY",
        "map": {"open": "OPEN", "high": "HIGH", "low": "LOW", "close": "CLOSE", "prev_close": "PREVCLOSE",
                "volume": "TOTTRDQTY", "traded_value": "TOTTRDVAL"}},
    "UDIFF_CM_BHAVCOPY": {
        "header": ["TradDt", "BizDt", "Sgmt", "Src", "FinInstrmTp", "FinInstrmId", "ISIN", "TckrSymb", "SctySrs",
                   "XpryDt", "FininstrmActlXpryDt", "StrkPric", "OptnTp", "FinInstrmNm", "OpnPric", "HghPric", "LwPric",
                   "ClsPric", "LastPric", "PrvsClsgPric", "UndrlygPric", "SttlmPric", "OpnIntrst", "ChngInOpnIntrst",
                   "TtlTradgVol", "TtlTrfVal", "TtlNbOfTxsExctd", "SsnId", "NewBrdLotQty", "Rmks", "Rsvd1", "Rsvd2",
                   "Rsvd3", "Rsvd4"],
        "symbol": "TckrSymb", "series": "SctySrs", "date": "TradDt", "date_format": "YYYY-MM-DD",
        "map": {"open": "OpnPric", "high": "HghPric", "low": "LwPric", "close": "ClsPric", "prev_close": "PrvsClsgPric",
                "volume": "TtlTradgVol", "traded_value": "TtlTrfVal"}},
}
IDENTITY = {c: c for c in store.RAW_COLUMNS}
MONTHS = {m: i for i, m in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV",
                                      "DEC"), start=1)}


def legacy_date(text: str) -> str:
    """'05-JUL-2024' -> '2024-07-05' with a fixed English month table (strptime's %b follows the PC's locale)."""
    d, m, y = text.strip().split("-")
    if m.upper() not in MONTHS:
        raise ValueError(f"month {m!r}")
    return dt.date(int(y), MONTHS[m.upper()], int(d)).isoformat()


def _parse_date(text: str, fmt: str) -> str:
    try:
        return legacy_date(text) if fmt == "DD-MON-YYYY" else dt.date.fromisoformat(text.strip()).isoformat()
    except (ValueError, KeyError):
        raise ValueError(text) from None


class BhavcopyError(Exception):
    """A file that must not be used (unknown header, mixed dates, unreadable). The whole run stops."""


# ===================================================================== reading files
def detect_format(header: list[str], name: str) -> str:
    cells = [h.strip().lstrip("\ufeff") for h in header]
    while cells and cells[-1] == "":
        cells.pop()
    for fmt, spec in FORMATS.items():
        if cells == spec["header"]:
            return fmt
    raise BhavcopyError(f"{name}: header matches no known NSE CM bhavcopy format (legacy or UDiFF); header seen: "
                        f"{','.join(cells)}")


def parse_text(text: str, name: str) -> dict:
    """One bhavcopy file -> {"file", "format", "date", "rows": [store-column dict + "symbol"]}."""
    rd = csv.reader(io.StringIO(text.lstrip("\ufeff")))
    try:
        header = next(rd)
    except StopIteration:
        raise BhavcopyError(f"{name}: empty file") from None
    fmt = detect_format(header, name)
    spec = FORMATS[fmt]
    col = {h.strip(): i for i, h in enumerate(header)}
    rows, dates = [], set()
    for n, cells in enumerate(rd, start=2):
        if not any(c.strip() for c in cells):
            continue
        get = lambda k: cells[col[k]].strip() if col[k] < len(cells) else ""  # noqa: E731
        sym = get(spec["symbol"]).upper()
        if not sym:
            continue
        try:
            d = _parse_date(get(spec["date"]), spec["date_format"])
        except ValueError:
            raise BhavcopyError(f"{name} line {n}: date {get(spec['date'])!r} is not {spec['date_format']}") from None
        dates.add(d)
        r = {"symbol": sym, "date": d, "series": get(spec["series"]).upper()}
        for c, src in spec["map"].items():
            r[c] = get(src)
        rows.append(r)
    if len(dates) != 1:
        raise BhavcopyError(f"{name}: one bhavcopy file must hold one session; dates seen: {sorted(dates)[:5]}")
    return {"file": name, "format": fmt, "date": dates.pop(), "rows": rows}


def read_path(path: Path) -> list[dict]:
    """A .csv file, or every .csv member of a .zip (read in memory). -> [parsed day] with each file's sha256."""
    path = Path(path)
    data = path.read_bytes()
    if zipfile.is_zipfile(path):
        out = []
        with zipfile.ZipFile(path) as zf:
            for info in zf.infolist():
                if info.is_dir() or not info.filename.lower().endswith(".csv"):
                    continue
                if info.file_size > MAX_MEMBER_BYTES:
                    raise BhavcopyError(f"{path.name}!{info.filename}: member too large ({info.file_size} bytes)")
                raw = zf.read(info)
                day = parse_text(_decode(raw, path.name), f"{path.name}!{info.filename}")
                out.append(dict(day, sha256=store.sha256(raw)))
        if not out:
            raise BhavcopyError(f"{path.name}: zip holds no .csv file")
        return out
    return [dict(parse_text(_decode(data, path.name), path.name), sha256=store.sha256(data))]


def _decode(raw: bytes, name: str) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise BhavcopyError(f"{name}: not UTF-8 text") from None


def field_mismatches(stored: dict, got: dict) -> list[tuple[str, float | None, float | None]]:
    """The mapped fields of two bars of one symbol and session that disagree -> [(field, stored, got)]. A field the
    stored bar does not hold (None) is not compared."""
    out = []
    for k in OVERLAP_FIELDS:
        a, b = store._num(stored.get(k)), store._num(got.get(k))
        if a is None:
            continue
        if b is None:
            out.append((k, a, b))
            continue
        tol = (VOLUME_TOL if k == "volume" else max(1.0, abs(a) * TRADED_VALUE_REL) if k == "traded_value"
               else OVERLAP_TOL)
        if abs(a - b) > tol:
            out.append((k, a, b))
    return out


def folder_files(folder: Path) -> list[Path]:
    """Every .csv / .zip file directly in `folder`, sorted by name."""
    return sorted(p for p in Path(folder).iterdir() if p.is_file() and p.suffix.lower() in (".csv", ".zip"))


def pick_bars(rows: list[dict], only: set[str] | None = None) -> dict[str, dict]:
    """Rows of one session -> {symbol: store bar}, by the store's own series rule (EQ first, then the other
    normal-market series; any other series dropped). Numbers parsed exactly as MCP numbers are. `only`: keep just
    these symbols (the store's own, so a 5-year folder of files fits in memory)."""
    by_sym: dict[str, list[dict]] = {}
    for r in rows:
        if only is not None and r["symbol"] not in only:
            continue
        by_sym.setdefault(r["symbol"], []).append({k: v for k, v in r.items() if k != "symbol"})
    out = {}
    for sym, rs in by_sym.items():
        keep, _ = store.normal_series(store.bars_from_mcp(rs, IDENTITY))
        if keep:
            out[sym] = keep[0]
    return out


# ===================================================================== plan: which files Jay downloads
def file_name_hint(d: str) -> str:
    """The NSE archive file name for a session [Medium - names not re-read from NSE today; the script itself never
    relies on a name]."""
    day = dt.date.fromisoformat(d)
    if d >= UDIFF_FROM:
        return f"BhavCopy_NSE_CM_0_0_0_{day.strftime('%Y%m%d')}_F_0000.csv.zip"
    return f"cm{day.strftime('%d%b%Y').upper()}bhav.csv.zip"


def _calendar(st: Path, man: dict, extra=()) -> list[str]:
    syms = [s for s, e in (man.get("symbols") or {}).items() if e.get("status") == "ok"]
    return sorted(set(store.trading_calendar(st, syms)) | set(extra))


def wanted_dates(st: Path, sym: str, e: dict, cal: list[str]) -> list[str]:
    """Dates of one symbol the store cannot fill from NSE's MCP: series collisions (unresolved or pending) and
    sessions the data proves were traded but have no bar (store.prev_close_gaps 'missing')."""
    raw = store.read_bars(store.raw_path(st, sym))
    if not raw:
        return []
    have = {b["date"] for b in raw}
    want = set(e.get("series_unresolved_dates") or []) | set(e.get("series_repair_pending") or [])
    want |= set(store.prev_close_gaps(raw, cal)["missing"])
    # review M-4: only dates apply can fill (inside the corporate-action range, not after the last stored date)
    lo = (e.get("corporate_actions") or {}).get("checked_from") or raw[0]["date"]
    return sorted(d for d in want if d not in have and lo <= d <= raw[-1]["date"])


def plan(st: Path) -> dict:
    st = Path(st)
    man = store.load_json(st / "manifest.json", None)
    if man is None:
        raise FileNotFoundError(f"no manifest.json in {st}")
    cal = _calendar(st, man)
    per: dict[str, list[str]] = {}
    for sym, e in sorted((man.get("symbols") or {}).items()):
        if e.get("status") != "ok":
            continue
        for d in wanted_dates(st, sym, e, cal):
            per.setdefault(d, []).append(sym)
    dates = sorted(per)
    return {"dates": dates, "symbols_by_date": per,
            "files": [{"date": d, "file_name_hint": file_name_hint(d), "symbols": len(per[d])} for d in dates],
            "sessions": sum(len(v) for v in per.values()), "symbols": len({s for v in per.values() for s in v})}


# ===================================================================== apply
def _actions_from_manifest(ca: dict) -> list[dict] | None:
    """NSE's own corporate-action rows as the market_data job read them (same rebuild as backfill._offline_upgrade,
    plus the dividend rows). None when the lookup never worked (the entry stays CORPORATE_ACTIONS_UNVERIFIED)."""
    if "split_bonus_events" not in ca:
        return None
    acts = [dict(a) for a in ca.get("nse_split_bonus_events", ca["split_bonus_events"])]
    acts += [dict(a) for a in ca.get("other_events", []) if not a.get("override")]
    acts += [dict(a) for a in ca.get("dividend_events", [])]
    return acts


def _ex_dates(ca: dict) -> set[str]:
    out = set()
    for k in ("split_bonus_events", "nse_split_bonus_events", "other_events", "dividend_events", "applied"):
        out |= {str(a.get("exDate")) for a in ca.get(k) or [] if a.get("exDate")}
    return out


def _collision_flags(unresolved: list[str]) -> list[str]:
    # same text as backfill._repair_series
    if not unresolved:
        return []
    return [f"SOURCE_SERIES_COLLISION: {len(unresolved)} session(s) have no normal-series row in NSE's MCP (another "
            "series stored instead); left as gaps"]


def backfill_symbol(st: Path, stage: Path, man: dict, sym: str, days: dict[str, dict], cal: list[str],
                    files_by_date: dict[str, list[dict]], now: str) -> dict:
    """One symbol: checks, then (in `stage`) the new raw + adjusted files. -> result with status OK / NOTHING /
    REFUSED and, for OK, the new manifest entry."""
    e = copy.deepcopy(man["symbols"][sym])
    res = {"symbol": sym, "status": "NOTHING", "added": [], "problems": [], "notes": []}
    old = store.read_bars(store.raw_path(st, sym))
    if not old:
        res["notes"].append("no stored bars")
        return res
    # review M-2: raw file newer than the manifest (e.g. a crash between moving files and saving the manifest)
    if e.get("raw_sha256") and store.sha256(gzip.decompress(store.raw_path(st, sym).read_bytes())) != e["raw_sha256"]:
        res["problems"].append("RAW_SHA_MISMATCH: the raw file does not match manifest raw_sha256 - re-clone "
                               "market-data and run again")
        res["status"] = "REFUSED"
        return res
    sf = e.get("stitched_from") or {}
    bhav = {}
    for d, bars in days.items():
        ask = sf["old"] if sf.get("old") and sf.get("last_old_session") and d <= sf["last_old_session"] else sym
        if ask in bars:
            bhav[d] = bars[ask]
    have = {b["date"]: b for b in old}
    ca_old = e.get("corporate_actions") or {}
    # 2. overlap: every mapped field (review I-3); a mismatch refuses the FILE (apply stops before writing)
    res["overlap"] = [(d, k, a, b) for d in sorted(set(bhav) & set(have)) for k, a, b in field_mismatches(have[d], bhav[d])]
    if res["overlap"]:
        res["problems"].append(f"OVERLAP_MISMATCH on {len(res['overlap'])} field(s)")
    # 3. new dates
    ca_from = ca_old.get("checked_from") or old[0]["date"]
    new = {}
    for d in sorted(set(bhav) - set(have)):
        if d > old[-1]["date"]:
            continue
        if d < ca_from:
            res["notes"].append(f"BEFORE_CA_RANGE {d} (corporate actions checked from {ca_from}; left gated)")
            continue
        new[d] = bhav[d]
    if res["problems"]:
        res["status"] = "REFUSED"
        return res
    missing = [d for d in wanted_dates(st, sym, e, cal) if d not in bhav]
    if missing:
        res["notes"].append(f"NOT_IN_FILES {len(missing)} date(s) {missing[0]}..{missing[-1]} (no file held this symbol "
                            "on them: a missing download or another symbol name)")
    if not new:
        return res
    merged = sorted(old + list(new.values()), key=lambda b: b["date"])
    # 4. join
    import bisect
    exd = _ex_dates(ca_old)
    for p, c in zip(merged, merged[1:]):
        if p["date"] not in new and c["date"] not in new:
            continue
        if bisect.bisect_left(cal, c["date"]) - bisect.bisect_right(cal, p["date"]) > 0:
            res["notes"].append(f"JOIN_ACROSS_GAP {p['date']}->{c['date']} (a session between: not checkable)")
            continue
        pc, pclose = store._num(c.get("prev_close")), store._num(p.get("close"))
        if pc is not None and pclose is not None and abs(pc - pclose) <= JOIN_TOL:
            continue
        if c["date"] in exd:
            res["notes"].append(f"JOIN_AT_CORPORATE_ACTION {c['date']}: previous close {pc} vs {pclose}")
            continue
        res["problems"].append(f"JOIN_MISMATCH {p['date']}->{c['date']}: {c['date']} previous close {pc} vs "
                               f"{p['date']} close {pclose} (tolerance {JOIN_TOL})")
    if res["problems"]:
        res["status"] = "REFUSED"
        return res
    # 5./6. write in the stage, rebuild the adjusted series with the store's own code
    added = sorted(new)
    raw_bytes = store.to_csv_bytes(merged, store.RAW_COLUMNS)
    store.write_gz(store.raw_path(stage, sym), raw_bytes)
    series = {}
    for b in merged:
        series[b.get("series") or ""] = series.get(b.get("series") or "", 0) + 1
    unresolved = sorted(set(e.get("series_unresolved_dates") or []) - set(added))
    e.update(first_date=merged[0]["date"], last_date=merged[-1]["date"], rows=len(merged),
             raw_sha256=store.sha256(raw_bytes), series_counts=series,
             traded_value_missing=sum(1 for b in merged if b.get("traded_value") is None),
             series_unresolved_dates=unresolved,
             series_repair_pending=sorted(set(e.get("series_repair_pending") or []) - set(added)),
             flags_series=_collision_flags(unresolved))
    prev = e.get("pc_backfill") or {}
    files = {f["file"]: f for f in prev.get("files") or []}
    for d in added:
        for f in files_by_date.get(d, []):
            files[f["file"]] = {"file": f["file"], "date": d, "format": f["format"], "sha256": f["sha256"]}
    e["pc_backfill"] = {"provenance": PROVENANCE, "dates": sorted(set(prev.get("dates") or []) | set(added)),
                        "files": sorted(files.values(), key=lambda f: (f["date"], f["file"])),
                        "source": "NSE CM bhavcopy files (legacy / UDiFF) downloaded by Jay on his PC "
                                  "(G042, PLAN-PC, D69); bars mapped by engine/universe/pc_backfill.py",
                        "applied_at_ist": now}
    flags_before = list(e.get("flags") or [])
    target = e.get("ca_checked_through") or merged[-1]["date"]
    ca_base = {k: ca_old[k] for k in ("checked_from", "checked_to", "source", "also_checked_old_symbol")
               if k in ca_old}
    actions = _actions_from_manifest(ca_old)
    if actions is None:                  # audit #2 C9: the lookup never worked: its state and saved dividends stay
        ca_base.update({k: ca_old[k] for k in ("status", "error", "dividend_events", "dividend_lookup") if k in ca_old})
    backfill._adjusted(stage, sym, merged, actions, e, ca_base, target)
    if actions is not None and "dividend_events" not in ca_old:      # never read: MISSING, not "no dividends"
        for k in ("dividend_events", "dividend_lookup"):
            e["corporate_actions"].pop(k, None)
    if ca_old.get("status") == "ok" and e["corporate_actions"].get("status") != "ok":
        res["problems"].append("FACTOR_CHECK_FAILED: " + str(e["corporate_actions"].get("error"))[:300])
        res["status"] = "REFUSED"
        return res
    res.update(status="OK", added=added, entry=e,
               flags_added=sorted(set(e["flags"]) - set(flags_before)),
               flags_removed=sorted(set(flags_before) - set(e["flags"])))
    return res


def apply(st: Path, folder: Path, dry_run: bool = False, log=print) -> int:
    st = Path(st)
    man = store.load_json(st / "manifest.json", None)
    if man is None:
        log(f"no manifest.json in {st}")
        return 2
    wanted = set(man.get("symbols") or {})
    wanted |= {(e.get("stitched_from") or {}).get("old") for e in (man.get("symbols") or {}).values()} - {None}
    days: dict[str, dict] = {}
    files_by_date: dict[str, list[dict]] = {}
    formats, n_files = set(), 0
    try:
        for path in folder_files(Path(folder)):
            for p in read_path(path):          # one file at a time: only the store's symbols are kept
                n_files += 1
                formats.add(p["format"])
                bars = pick_bars(p["rows"], wanted)
                if p["date"] in days:          # two files of one session: must agree on every shared symbol
                    for s, b in bars.items():
                        o = days[p["date"]].get(s)
                        bad = field_mismatches(o, b) if o else []
                        if bad:
                            raise BhavcopyError(f"{p['file']} and another file for {p['date']} disagree on {s}: "
                                                + "; ".join(f"{k} {x} vs {y}" for k, x, y in bad))
                        days[p["date"]].setdefault(s, b)
                else:
                    days[p["date"]] = bars
                files_by_date.setdefault(p["date"], []).append({k: p[k] for k in ("file", "format", "sha256")})
    except (BhavcopyError, zipfile.BadZipFile, OSError) as e:
        log(f"REFUSED FILE: {e}")
        log("Nothing was written. Send this output to Claude: the header map (or the file) needs a reviewed fix.")
        return 5
    log(f"read {n_files} bhavcopy file(s): {len(days)} session(s) "
        f"{min(days) if days else '-'}..{max(days) if days else '-'}; formats " + (", ".join(sorted(formats)) or "-"))
    cal = _calendar(st, man, days)
    now = backfill.now_ist()
    results = []
    with tempfile.TemporaryDirectory(prefix="pc_backfill_") as tmp:
        stage = Path(tmp)
        for sym in sorted(man.get("symbols") or {}):
            if (man["symbols"][sym] or {}).get("status") != "ok":
                continue
            results.append(backfill_symbol(st, stage, man, sym, days, cal, files_by_date, now))
        over = [(r["symbol"], *o) for r in results for o in r.get("overlap") or []]
        if over:
            for sym, d, k, a, b in over[:50]:
                names = ", ".join(f["file"] for f in files_by_date.get(d, []))
                log(f"OVERLAP_MISMATCH file {names}: {sym} {d} {k} stored {a} vs file {b}")
            log(f"REFUSED FILE(S): {len(over)} field(s) on dates the store already holds disagree with the bhavcopy - "
                "the header map or the file is wrong. Nothing was written. Send this output to Claude.")
            return 5
        ok = [r for r in results if r["status"] == "OK"]
        bad = [r for r in results if r["status"] == "REFUSED"]
        log(("DRY RUN - nothing written. " if dry_run else "") +
            f"{len(ok)} symbol(s) gain {sum(len(r['added']) for r in ok)} session(s); {len(bad)} refused")
        for r in ok:
            log(f"  {r['symbol']}: +{len(r['added'])} session(s) {r['added'][0]}..{r['added'][-1]}"
                + (f"; flags added {r['flags_added']}" if r["flags_added"] else "")
                + (f"; flags removed {r['flags_removed']}" if r["flags_removed"] else ""))
        for r in bad:
            log(f"  REFUSED {r['symbol']}: " + "; ".join(r["problems"][:5]))
        for r in results:
            for n in r["notes"][:3]:
                log(f"  note {r['symbol']}: {n}")
        if not dry_run and ok:
            # Q1b audit M10: keep the old files and manifest; any exception puts them back (nothing half-moved is left).
            backup = Path(tmp) / "_backup"
            backup.mkdir()
            saved = {}                                   # path -> backup copy, or None when the file did not exist

            def keep(path):
                if path in saved:
                    return
                if path.exists():
                    cp = backup / f"{len(saved)}.bak"
                    shutil.copy2(path, cp)
                    saved[path] = cp
                else:
                    saved[path] = None
            try:
                keep(st / "manifest.json")
                for r in ok:
                    sym = r["symbol"]
                    for src, dst in ((store.raw_path(stage, sym), store.raw_path(st, sym)),
                                     (store.adj_path(stage, sym), store.adj_path(st, sym))):
                        keep(dst)
                        if src.exists():
                            dst.parent.mkdir(parents=True, exist_ok=True)
                            shutil.move(str(src), str(dst))
                        elif dst == store.adj_path(st, sym):
                            dst.unlink(missing_ok=True)
                    man["symbols"][sym] = r["entry"]
                store.save_json(st / "manifest.json", man)
            except Exception as e:  # noqa: BLE001 - any fault: restore, then say so
                for path, cp in saved.items():
                    if cp is not None:
                        shutil.copy2(cp, path)
                    else:
                        path.unlink(missing_ok=True)
                log(f"WRITE FAILED ({type(e).__name__}: {e}). The store was put back as it was. DO NOT PUSH; "
                    "fix the cause and run apply again.")
                return 7
    if not dry_run:
        syms = sorted(s for s, e in (man.get("symbols") or {}).items() if e.get("status") == "ok")
        rep = backfill.verify(st, syms, None)
        log(f"verify (offline): gated {rep['gated']['symbols']} symbol(s) / {rep['gated']['sessions']} session(s); "
            f"PC_BACKFILL {rep['pc_backfill']['symbols']} symbol(s) / {rep['pc_backfill']['sessions']} session(s); "
            f"residual flags {rep['residual_check']['count']}; report {st / 'coverage_report.json'}")
    return 6 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="MB-5 / G042: fill store gaps from local NSE CM bhavcopy files (no network)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="list the sessions to download")
    p.add_argument("--store", required=True)
    p.add_argument("--out", help="write the dates (one per line, with the file name hint) to this file")
    a_ = sub.add_parser("apply", help="read the files and fill the store")
    a_.add_argument("--store", required=True)
    a_.add_argument("--files", required=True, help="folder holding the downloaded .csv / .zip files")
    a_.add_argument("--dry-run", action="store_true", help="print what would change; write nothing")
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        try:
            pl = plan(Path(a.store))
        except FileNotFoundError as e:
            print(e)
            return 2
        print(f"{pl['symbols']} symbol(s), {pl['sessions']} symbol-session(s), {len(pl['dates'])} bhavcopy file(s) "
              f"to download ({pl['dates'][0] if pl['dates'] else '-'}..{pl['dates'][-1] if pl['dates'] else '-'})")
        lines = [f"{f['date']} {f['file_name_hint']} {f['symbols']}" for f in pl["files"]]
        if a.out:
            Path(a.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
            print(f"written {a.out}")
        else:
            print("\n".join(lines))
        return 0
    return apply(Path(a.store), Path(a.files), a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
