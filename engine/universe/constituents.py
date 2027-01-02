"""Official niftyindices constituent CSVs: fetch, parse, validate, fingerprint.

The file format (header checked, never assumed):
    Company Name,Industry,Symbol,Series,ISIN Code
"Industry" in these files is the SECTOR level of the NSE Indices industry classification
(22 sectors, e.g. "Financial Services", "Capital Goods"); classify.py maps it to the
macro-economic sector.

Fetching: only the market-data workflow on GitHub fetches (plain GET, honest User-Agent from
sources/net.py). This sandbox cannot reach niftyindices.com. If GitHub is refused too, the file
may come from a documented connector fetch; the manifest's retrieved_how says which.

CLI:
  python engine/universe/constituents.py fetch --out DIR        (GitHub only: downloads every list in sources.json)
  python engine/universe/constituents.py check FILE [--min 480 --max 520]
  python engine/universe/constituents.py manifest FILE --url URL --how TEXT [--retrieved-at ISO]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import re
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from sources import net  # noqa: E402

CONFIG_DIR = ENGINE / "config" / "universe"
SOURCES_FILE = CONFIG_DIR / "sources.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
EXPECTED_HEADER = ["Company Name", "Industry", "Symbol", "Series", "ISIN Code"]
ISIN_INE = re.compile(r"^INE[A-Z0-9]{9}$")        # Indian company equity ISIN
ISIN_ANY = re.compile(r"^IN[A-Z0-9]{10}$")        # any Indian ISIN (reported, not rejected)
SYMBOL = re.compile(r"^[A-Z0-9][A-Z0-9&_.\-]{0,19}$")
NAMES_LIST = "nifty_total_market"                 # sources.json key of the list that names companies outside the Nifty 500


class Rows(list):
    """parse()'s rows; `placeholders` = the rows it left out (07-4), which validate() turns into notes."""

    def __init__(self, rows=(), placeholders=()):
        super().__init__(rows)
        self.placeholders = list(placeholders)


def is_placeholder(symbol: str, isin: str) -> bool:
    """07-4: during a demerger NSE Indices lists the not yet traded company as a dummy, e.g. (16 Dec 2026) 'Dummy Inox
    Green Ltd.,Construction,DUMMYINXGN,EQ,DUM510W01014'. Both marks are needed; it has no price and cannot be bought."""
    return symbol.startswith("DUMMY") and isin.startswith("DUM")


class ConstituentError(Exception):
    """The file is not a usable niftyindices constituent list."""


def load_sources(path: Path = SOURCES_FILE) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse(data: bytes | str) -> list[dict]:
    """Parse a constituent CSV -> list of {company_name, nifty_industry, symbol, series, isin}.

    Raises ConstituentError when the header is not exactly the expected one (a changed format
    must be looked at by a person, not silently remapped). A demerger placeholder row (is_placeholder) is left out and
    kept in the result's `placeholders`: one such row used to make the whole list unusable (07-4, 07-5)."""
    try:
        text = data.decode("utf-8-sig") if isinstance(data, bytes) else data.lstrip("\ufeff")
    except UnicodeDecodeError as e:
        # a file that is not UTF-8 text is a bad list (FETCH_FAILED, old snapshot kept), never a crash (CODE-10)
        raise ConstituentError(f"not UTF-8 text (byte {e.start}: {e.reason}); the file is not used") from e
    if text.lstrip().lower().startswith(("<!doctype", "<html")):
        raise ConstituentError("got an HTML page, not a CSV (blocked or moved?)")
    rows = list(csv.reader(io.StringIO(text)))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        raise ConstituentError("empty file")
    header = [c.strip() for c in rows[0]]
    if header != EXPECTED_HEADER:
        raise ConstituentError(f"unexpected header {header} (expected {EXPECTED_HEADER})")
    out, dummies = [], []
    for i, r in enumerate(rows[1:], start=2):
        if len(r) != len(EXPECTED_HEADER):
            raise ConstituentError(f"line {i}: {len(r)} cells, expected {len(EXPECTED_HEADER)}")
        name, ind, sym, ser, isin = (c.strip() for c in r)
        row = {"company_name": name, "nifty_industry": ind, "symbol": sym.upper(),
               "series": ser.upper(), "isin": isin.upper(), "line": i}
        (dummies if is_placeholder(row["symbol"], row["isin"]) else out).append(row)
    return Rows(out, dummies)


def validate(rows: list[dict], min_rows: int = 1, max_rows: int = 100000) -> dict:
    """-> {"ok": bool, "problems": [...], "notes": [...], "rows": n, "series": {..}, "industries": {..}}

    problems = reasons to refuse the file; notes = facts worth recording (e.g. a non-INE ISIN)."""
    problems = []
    notes = [f"line {r['line']}: placeholder {r['symbol']} ({r['company_name']}, ISIN {r['isin']}) left out (07-4)"
             for r in getattr(rows, "placeholders", [])]
    n = len(rows)
    if not (min_rows <= n <= max_rows):
        problems.append(f"{n} rows, expected {min_rows}..{max_rows}")
    seen_sym, seen_isin = {}, {}
    for r in rows:
        for key, seen in (("symbol", seen_sym), ("isin", seen_isin)):
            seen.setdefault(r[key], []).append(r["line"])
        if not SYMBOL.match(r["symbol"]):
            problems.append(f"line {r['line']}: symbol {r['symbol']!r} is not NSE-style")
        if not r["company_name"]:
            problems.append(f"line {r['line']}: company name empty")
        if not r["nifty_industry"]:
            problems.append(f"line {r['line']}: Industry empty")
        if not ISIN_ANY.match(r["isin"]):
            problems.append(f"line {r['line']}: ISIN {r['isin']!r} is not a 12-character Indian ISIN")
        elif not ISIN_INE.match(r["isin"]):
            notes.append(f"line {r['line']}: {r['symbol']} ISIN {r['isin']} does not start with INE (kept; check)")
        if not re.fullmatch(r"[A-Z]{1,2}", r["series"] or ""):
            problems.append(f"line {r['line']}: series {r['series']!r} unexpected")
    for key, seen in (("symbol", seen_sym), ("ISIN", seen_isin)):
        for v, lines in sorted(seen.items()):
            if len(lines) > 1:
                problems.append(f"duplicate {key} {v} on lines {lines}")
    series, inds = {}, {}
    for r in rows:
        series[r["series"]] = series.get(r["series"], 0) + 1
        inds[r["nifty_industry"]] = inds.get(r["nifty_industry"], 0) + 1
    return {"ok": not problems, "problems": problems, "notes": notes, "rows": n,
            "series": dict(sorted(series.items())), "industries": dict(sorted(inds.items()))}


def manifest(data: bytes, rows: list[dict], *, source_url: str, retrieved_how: str,
             retrieved_at_ist: str, file_name: str) -> dict:
    """Manifest for one committed snapshot: where it came from, when, how, and its fingerprint."""
    return {"file": file_name, "source_url": source_url, "retrieved_at_ist": retrieved_at_ist,
            "retrieved_how": retrieved_how, "sha256": sha256(data), "bytes": len(data),
            "rows": len(rows), "columns": EXPECTED_HEADER}


def get_bytes(url: str, timeout: float = 60.0, retries: int = 3, backoff: float = 3.0, sleep=None) -> tuple[int, bytes]:
    """Plain GET returning the exact bytes (sha256 is taken of what the server sent).
    Honest User-Agent from sources/net.py; retries only temporary failures (network, 429, 5xx)."""
    import time
    import urllib.error
    import urllib.request
    sleep = sleep or time.sleep
    last = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": net.USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if e.code != 429 and e.code < 500:
                raise net.HttpError(f"{url}: {last}") from e
        except net.TRANSIENT as e:                 # incl. a body cut off part-way (IncompleteRead), CODE-10
            last = f"{type(e).__name__}: {str(e)[:200]}"
        if attempt < retries:
            sleep(backoff * (2 ** attempt))
    raise net.HttpError(f"{url}: failed after {retries + 1} attempts ({last})")


def fetch_all(out_dir: Path, sources: dict | None = None, request=get_bytes, now=None) -> dict:
    """Download every list in sources.json into out_dir. Never raises for one bad list:
    each gets {status ok|failed, http, bytes, sha256, error} in fetch_log.json."""
    sources = sources or load_sources()
    out_dir.mkdir(parents=True, exist_ok=True)
    now = (now or dt.datetime.now(IST)).astimezone(IST)
    log = {"retrieved_at_ist": now.isoformat(timespec="seconds"), "user_agent": net.USER_AGENT, "lists": {}}
    for key, spec in sources["lists"].items():
        name = spec["url"].rsplit("/", 1)[-1]
        entry = {"url": spec["url"], "file": name}
        try:
            status, data = request(spec["url"])
            entry.update(http=status, bytes=len(data), sha256=sha256(data))
            rows = parse(data)
            v = validate(rows)
            entry.update(rows=len(rows), problems=v["problems"][:20], notes=v["notes"][:20])
            (out_dir / name).write_bytes(data)
            entry["status"] = "ok" if v["ok"] else "failed"
        except (net.HttpError, ConstituentError) as e:
            entry.update(status="failed", error=str(e)[:300])
        log["lists"][key] = entry
    (out_dir / "fetch_log.json").write_text(json.dumps(log, indent=1), encoding="utf-8")
    return log


# ---------------------------------------------------------------- universe status (audit 9 Dec 2026, DATA-06)
UNIVERSE_MAX_LISTED = 25          # added symbols named in the status (the counts are always complete). The removed
                                  # list is complete (G141, B2-3): the engine gives no new BUY to a removed stock


def _symbols_of(path: Path) -> list[str]:
    """Symbols of the committed contract file (nifty500.csv, column `symbol`) or of a raw niftyindices list."""
    data = Path(path).read_bytes()
    head = data.decode("utf-8-sig", "replace").splitlines()[0] if data else ""
    if head.startswith("symbol,"):
        with open(path, encoding="utf-8", newline="") as fh:
            return [r["symbol"].strip().upper() for r in csv.DictReader(fh) if r.get("symbol")]
    return [r["symbol"] for r in parse(data)]


def universe_status(committed, fresh, previous: dict | None = None, now=None) -> dict:
    """Is the committed universe list still NSE Indices' Nifty 500? (DATA-06: the engine used the committed
    nifty500.csv for ever; a fresh list was fetched every night but went only to the log branch.)

    committed = the universe file the engine uses; fresh = tonight's niftyindices download (path, may be missing).
    -> {"status": "ok" | "changed" | "stale", "detail", "checked_at_ist", "committed_symbols", "fresh_symbols",
        "fresh_sha256", "added": [...], "removed": [...], "added_count", "removed_count", "last_ok_fetch_ist"}
      ok       the fresh list has exactly the committed symbols;
      changed  it differs: "+n -m" (added = in the fresh list only; removed = in the committed file only);
      stale    no usable fresh list this run (fetch failed, bad file): the last successful fetch date is kept
               from the previous status, so the age of the check is visible. What that fetch found stays too, as far
               as the committed file has not taken it over since: a stock NSE removed stays blocked (last audit 1, LA07-1).
    The engine keeps using the committed, reviewed file; since G141 (B2-3) a stock in `removed` (complete list) gets
    no new BUY, in 'changed' and in 'stale' (engine/decision/prices.universe_removed)."""
    now = (now or dt.datetime.now(IST)).astimezone(IST).isoformat(timespec="seconds")
    prev = previous if isinstance(previous, dict) else {}
    out = {"status": "stale", "detail": None, "checked_at_ist": now, "committed_symbols": None, "fresh_symbols": None,
           "fresh_sha256": None, "added": [], "removed": [], "added_count": 0, "removed_count": 0,
           "last_ok_fetch_ist": prev.get("last_ok_fetch_ist")}
    try:
        have = _symbols_of(Path(committed))
        out["committed_symbols"] = len(have)
    except (OSError, ConstituentError, UnicodeDecodeError, KeyError, IndexError) as e:
        out["detail"] = f"committed universe file not readable ({type(e).__name__})"
        return {**out, **{k: prev[k] for k in ("added", "removed", "added_count", "removed_count") if k in prev}}
    here = set(have)
    for k, left in (("added", lambda s: s not in here), ("removed", lambda s: s in here)):
        named = [str(s).strip().upper() for s in prev.get(k) or [] if str(s).strip()]
        out[k] = [s for s in named if left(s)]
        # names the status before could not hold are counted on
        out[f"{k}_count"] = len(out[k]) + max(0, int(prev.get(f"{k}_count") or 0) - len(named))
    f = Path(fresh) if fresh else None
    if f is None or not f.exists():
        out["detail"] = ("no fresh niftyindices list this run; last successful fetch "
                         f"{prev.get('last_ok_fetch_ist') or 'never recorded'}")
        return out
    try:
        data = f.read_bytes()
        rows = parse(data)
        v = validate(rows, 400, 600)
        if not v["ok"]:
            raise ConstituentError("; ".join(v["problems"][:3]))
        got = [r["symbol"] for r in rows]
    except (OSError, ConstituentError) as e:
        out["detail"] = (f"fresh list not usable ({str(e)[:160]}); last successful fetch "
                         f"{prev.get('last_ok_fetch_ist') or 'never recorded'}")
        return out
    added, removed = sorted(set(got) - set(have)), sorted(set(have) - set(got))
    out.update(fresh_symbols=len(got), fresh_sha256=sha256(data), last_ok_fetch_ist=now,
               added=added[:UNIVERSE_MAX_LISTED], removed=removed,      # G141: the engine blocks buys by name
               added_count=len(added), removed_count=len(removed))
    if added or removed:
        out.update(status="changed", detail=f"+{len(added)} -{len(removed)}: the Nifty 500 list on niftyindices.com "
                                            "differs from the committed universe file; review and update it")
    else:
        out.update(status="ok", detail="the fresh niftyindices list has the same symbols as the committed universe file")
    return out


def write_universe_status(manifest_path, committed, fresh, now=None) -> dict:
    """Put universe_status() into the store manifest (key `universe`). A missing manifest is left alone."""
    p = Path(manifest_path)
    if not p.exists():
        return {"status": "stale", "detail": "no store manifest to write to"}
    man = json.loads(p.read_text(encoding="utf-8"))
    st = universe_status(committed, fresh, man.get("universe"), now)
    man["universe"] = st
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(man, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(p)
    return st


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="niftyindices constituent lists")
    sub = ap.add_subparsers(dest="cmd", required=True)
    u = sub.add_parser("universe-status", help="compare the committed universe with tonight's list -> store manifest")
    u.add_argument("--committed", required=True)
    u.add_argument("--fresh", help="tonight's ind_nifty500list.csv (may not exist)")
    u.add_argument("--manifest", required=True, help="<market-data checkout>/manifest.json")
    f = sub.add_parser("fetch")
    f.add_argument("--out", required=True)
    c = sub.add_parser("check")
    c.add_argument("file")
    c.add_argument("--min", type=int, default=1)
    c.add_argument("--max", type=int, default=100000)
    m = sub.add_parser("manifest")
    m.add_argument("file")
    m.add_argument("--url", required=True)
    m.add_argument("--how", required=True)
    m.add_argument("--retrieved-at", required=True, help="ISO time in IST of the download")
    a = ap.parse_args(argv)
    if a.cmd == "universe-status":
        st = write_universe_status(a.manifest, a.committed, a.fresh)
        print(f"UNIVERSE {st['status']}: {st.get('detail')}"
              + (f" | added {', '.join(st['added'])}" if st.get("added") else "")
              + (f" | removed {', '.join(st['removed'])}" if st.get("removed") else ""))
        return 0                              # a status, never a failure of the job
    if a.cmd == "fetch":
        log = fetch_all(Path(a.out))
        for k, e in log["lists"].items():
            probs = "; ".join(e.get("problems") or [])[:300] if e["status"] != "ok" else ""
            left_out = "; ".join(n for n in e.get("notes") or [] if "placeholder" in n)
            print(f"{k}: {e['status']} {e.get('rows', '')} rows {e.get('error', '')}" + (f" | {probs}" if probs else "")
                  + (f" | {left_out}" if left_out else ""))
        return 0 if log["lists"].get("nifty500", {}).get("status") == "ok" else 1
    data = Path(a.file).read_bytes()
    rows = parse(data)
    if a.cmd == "check":
        v = validate(rows, a.min, a.max)
        print(json.dumps(v, indent=1))
        return 0 if v["ok"] else 1
    print(json.dumps(manifest(data, rows, source_url=a.url, retrieved_how=a.how,
                              retrieved_at_ist=a.retrieved_at, file_name=Path(a.file).name), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
