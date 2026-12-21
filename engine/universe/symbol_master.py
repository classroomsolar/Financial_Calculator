"""NSE equity symbol master (NF-3, G018; register D102 (6), D103).

What it writes: nse_equity_symbols.csv (columns symbol,name,series) = every symbol of NSE's capital-market
EQUITY segment (series EQ, BE, BL, BT, IL, IQ), plus nse_equity_symbols.json (status, counts, source, dates).
NF-2's resolver (engine/news/resolver.py from_config) reads the csv at engine/config/universe/nse_equity_symbols.csv
for its outside-Nifty-500 routes (ALL_NSE_NAME / ALL_NSE_SYMBOL) and NOT_IN_NSE_EQUITY_LIST; the file is never
committed to main (.gitignore): it lives on branch market-data and `install` copies it into place.

Source (CLAUDE.md rule 3): NSE's official cash-market MCP endpoint https://mcp.nseindia.in/cmmkt/mcp, tool
cm_get_equity_stocks(limit, symbolFilter): a symbol-PREFIX filter, at most 500 rows a call (recorded 16 Dec 2026
12:54 IST: rows carry symbol and series, NO company name). Completeness check: cm_get_allstocks_status
segmentCounts.EQUITY (3,176 on 16 Dec 2026 12:54 IST).
Names: the tool gives none, so `name` comes only from official niftyindices lists (the committed nifty500.csv
and the raw lists the market-data job fetched, e.g. Nifty Total Market = 750 companies); any other symbol keeps
an EMPTY name (never guessed). An empty name still serves the symbol routes and NOT_IN_NSE_EQUITY_LIST.

Paging (Development_SoFar B3-3, step 12): start with the empty prefix; a prefix whose reply holds 500 rows is
split into longer prefixes (every next character seen in the reply plus A-Z 0-9 & - _ .), recursively, until
every reply is under 500.

FAIL CLOSED: a failed call, a symbol outside its prefix, a call budget used up, a count that differs from the
segment count (or, with no segment count, fewer than max(MIN_ROWS, 90% of the old file)) -> the OLD csv is kept
untouched, the status file says FAILED with the reason and the date of the last good list. Never a partial list.

CLI:
  python engine/universe/symbol_master.py refresh --dir DIR [--names FILE ...] [--names-dir DIR]
        writes DIR/nse_equity_symbols.csv (only when complete) and DIR/nse_equity_symbols.json; exit 0 OK, 2 kept old
  python engine/universe/symbol_master.py install --from DIR [--refresh-if-older-hours H --names ... --names-dir ...]
  python engine/universe/symbol_master.py install --git [--branch market-data]
        copy a checked list to engine/config/universe/nse_equity_symbols.csv (the resolver's path); exit 0 installed,
        2 nothing installed (the routes stay off, as before NF-3)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

REPO = ENGINE.parent
CONFIG_DIR = ENGINE / "config" / "universe"
CSV_NAME = "nse_equity_symbols.csv"
STATUS_NAME = "nse_equity_symbols.json"
DEST = CONFIG_DIR / CSV_NAME                      # engine/config/news_reader.json resolver.nse_equity_list
COLUMNS = ["symbol", "name", "series"]
CM_URL = "https://mcp.nseindia.in/cmmkt/mcp"
TOOL = "cm_get_equity_stocks"
STATUS_TOOL = "cm_get_allstocks_status"
SOURCE = f"NSE official MCP endpoint {CM_URL} ({TOOL}, prefix-paged; count from {STATUS_TOOL})"
NAME_SOURCE = "niftyindices.com constituent lists (committed nifty500.csv and the lists fetched by the market-data job)"
PAGE_MAX = 500                                     # tool limit: max 500 rows a call
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789&-_."
MAX_CALLS = 400                                    # about 60 calls for 3,176 symbols; a runaway split stops here
MIN_ROWS = 2500                                    # 3,176 EQUITY rows on 16 Dec 2026; far fewer = a broken reply
SHRINK_LIMIT = 0.9                                 # without a segment count: at least 90% of the old file
INSTALL_MAX_AGE_DAYS = 14                          # an older list is not installed (listings change; fail closed)
SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9&_.\-]{0,19}$")
SERIES_RE = re.compile(r"^[A-Z0-9]{1,2}$")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


class MasterError(Exception):
    """The fetch cannot give a complete list (the old file is kept)."""


# ---------------------------------------------------------------- fetch
SERIES_ORDER = ("EQ", "BE", "BZ", "BT", "IL", "IQ", "BL")   # one row per symbol: the first series of this order


def fetch_all(call, *, max_calls: int = MAX_CALLS) -> tuple[dict, dict]:
    """call(tool, arguments) -> parsed JSON (NseMcpClient.call). -> ({symbol: series}, log).
    Raises MasterError on any reply that cannot be trusted.

    log["leaf_rows"] = rows in the replies under 500 (their prefixes never overlap, so this is the number of segment
    rows the paging covered); log["duplicate_rows"] = the same symbol given twice there (merged; first seen on the PR
    probe of 16 Dec 2026: 3,171 symbols for a segment count of 3,175)."""
    rows: dict[str, str] = {}
    queue, calls, split, exact_unseen = [""], 0, [], []
    leaf_rows, leaf_seen, dup, extra_series, first_chars = 0, set(), [], {}, set()
    while queue:
        p = queue.pop(0)
        if calls >= max_calls:
            raise MasterError(f"call budget {max_calls} used up with {len(queue) + 1} prefix(es) left")
        calls += 1
        try:
            data = call(TOOL, {"limit": PAGE_MAX, "symbolFilter": p})
        except Exception as e:  # noqa: BLE001 - any transport/tool fault = no complete list
            raise MasterError(f"{TOOL}(symbolFilter={p!r}) failed: {str(e)[:200]}") from e
        stocks = data.get("stocks") if isinstance(data, dict) else None
        if not isinstance(stocks, list):
            raise MasterError(f"{TOOL}(symbolFilter={p!r}): reply has no stocks list")
        if isinstance(data.get("segment"), str) and data["segment"] != "EQUITY":
            raise MasterError(f"{TOOL}(symbolFilter={p!r}): segment {data['segment']!r}, expected EQUITY")
        if len(stocks) > PAGE_MAX:
            raise MasterError(f"{TOOL}(symbolFilter={p!r}): {len(stocks)} rows, more than the {PAGE_MAX} limit")
        full = len(stocks) == PAGE_MAX
        seen = []
        for s in stocks:
            sym = str((s or {}).get("symbol") or "").strip().upper()
            ser = str((s or {}).get("series") or "").strip().upper()
            if not SYMBOL_RE.match(sym):
                raise MasterError(f"{TOOL}(symbolFilter={p!r}): symbol {sym!r} is not NSE-style")
            if not sym.startswith(p):
                raise MasterError(f"{TOOL}(symbolFilter={p!r}): {sym} does not start with the prefix (not a prefix filter?)")
            if not SERIES_RE.match(ser):
                raise MasterError(f"{TOOL}(symbolFilter={p!r}): {sym} series {ser!r} unexpected")
            first_chars.add(sym[0])
            seen.append(sym)
            if not full:
                leaf_rows += 1
                if sym in leaf_seen:
                    dup.append(f"{sym}:{rows[sym]}/{ser}")
                leaf_seen.add(sym)
            old = rows.get(sym)
            if old and old != ser:
                extra_series.setdefault(sym, set()).update({old, ser})
                rank = {x: i for i, x in enumerate(SERIES_ORDER)}
                ser = min((old, ser), key=lambda x: (rank.get(x, 99), x))
            rows[sym] = ser
        if full:                                   # full reply: split into longer prefixes
            split.append(p)
            nxt = {x[len(p)] for x in seen if len(x) > len(p)}
            queue.extend(p + c for c in sorted(nxt | set(ALPHABET)))
            if p and p not in seen:
                exact_unseen.append(p)             # a symbol equal to p itself could be cut off (checked by the count)
    return rows, {"calls": calls, "split_prefixes": split, "exact_prefix_unseen": exact_unseen,
                  "leaf_rows": leaf_rows, "duplicate_rows": sorted(dup)[:50],
                  "extra_series": {k: sorted(v) for k, v in sorted(extra_series.items())},
                  "first_chars": "".join(sorted(first_chars))}


def segment_count(call) -> tuple[int | None, str | None]:
    """-> (EQUITY segment count, None) or (None, why)."""
    try:
        data = call(STATUS_TOOL, {})
        n = ((data or {}).get("segmentCounts") or {}).get("EQUITY")
        if isinstance(n, bool) or not isinstance(n, int) or n <= 0:
            return None, f"{STATUS_TOOL}: no usable EQUITY count ({n!r})"
        return n, None
    except Exception as e:  # noqa: BLE001
        return None, f"{STATUS_TOOL} failed: {str(e)[:200]}"


# ---------------------------------------------------------------- names (official lists only)
def load_names(files=(), dirs=()) -> dict:
    """{symbol: company name} from niftyindices lists: the committed contract file (header symbol,company_name...)
    or raw constituent CSVs (Company Name,Industry,Symbol,...). The first file that names a symbol wins. In a folder
    with the job's fetch_log.json only lists whose checks passed (status ok) are read."""
    from universe import constituents
    out: dict[str, str] = {}
    paths = [Path(f) for f in files]
    for d in dirs:
        if not Path(d).is_dir():
            continue
        ok = None                                  # fetch_log.json of the market-data job: only lists that passed
        try:
            log = json.loads((Path(d) / "fetch_log.json").read_text(encoding="utf-8"))
            ok = {e.get("file") for e in (log.get("lists") or {}).values() if e.get("status") == "ok"}
        except (OSError, ValueError, AttributeError):
            pass
        paths += [p for p in sorted(Path(d).glob("*.csv")) if ok is None or p.name in ok]
    for p in paths:
        if not p.exists():
            continue
        data = p.read_bytes()
        head = data.decode("utf-8-sig", "replace").splitlines()[0] if data else ""
        try:
            if head.startswith("symbol,"):
                rd = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
                pairs = [(r.get("symbol", ""), r.get("company_name", "")) for r in rd]
            else:
                pairs = [(r["symbol"], r["company_name"]) for r in constituents.parse(data)]
        except Exception:  # noqa: BLE001 - a file that is not a list gives no names
            continue
        for sym, name in pairs:
            sym, name = (sym or "").strip().upper(), " ".join((name or "").split())
            if sym and name and sym not in out:
                out[sym] = name
    return out


NAMES_DROP_WARN = 0.10


def names_warnings(status: dict, dirs=()) -> list[str]:
    """07-5: company names went missing without a word on 16-21 Dec 2026 (519 in place of 749). -> texts when this run
    filled more than 10% fewer names than the last one, or when the job's Total Market list did not pass its checks."""
    from universe.constituents import NAMES_LIST
    out, now, before = [], status.get("names_filled"), status.get("previous_names_filled")
    if isinstance(now, int) and isinstance(before, int) and now < (1 - NAMES_DROP_WARN) * before:
        out.append(f"company names: {now} now, {before} in the last run")
    for d in dirs:
        try:
            e = (json.loads((Path(d) / "fetch_log.json").read_text(encoding="utf-8")).get("lists") or {}).get(NAMES_LIST)
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(e, dict) and e.get("status") != "ok":
            why = e.get("error") or "; ".join(e.get("problems") or []) or "no reason given"
            out.append(f"list {NAMES_LIST} failed ({str(why)[:160]}): companies outside the Nifty 500 have no name")
    return out


# ---------------------------------------------------------------- files
def read_csv(path) -> list[dict]:
    """Rows of a symbol-master csv; ValueError when the header or a row is wrong."""
    with open(path, encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        if rd.fieldnames != COLUMNS:
            raise ValueError(f"{Path(path).name}: header {rd.fieldnames} != {COLUMNS}")
        rows = list(rd)
    seen = set()
    for i, r in enumerate(rows, start=2):
        s = r["symbol"]
        if not SYMBOL_RE.match(s or "") or not SERIES_RE.match(r["series"] or "") or s in seen:
            raise ValueError(f"{Path(path).name} line {i}: bad or duplicate row {r}")
        seen.add(s)
    return rows


def _read_status(path) -> dict:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def refresh(out_dir, call, *, names: dict | None = None, now: dt.datetime | None = None,
            max_calls: int = MAX_CALLS) -> dict:
    """Fetch the whole EQUITY list; write the csv ONLY when complete; always write the status file.
    -> the status dict (status OK | FAILED)."""
    out = Path(out_dir)
    csv_p, st_p = out / CSV_NAME, out / STATUS_NAME
    now = (now or dt.datetime.now(IST)).astimezone(IST)
    prev = _read_status(st_p)
    try:
        prev_rows = len(read_csv(csv_p)) if csv_p.exists() else 0
        prev_ok = True
    except ValueError:
        prev_rows, prev_ok = 0, False
    status = {"file": CSV_NAME, "columns": COLUMNS, "source": SOURCE, "name_source": NAME_SOURCE,
              "checked_at_ist": now.isoformat(timespec="seconds"),
              "last_ok_at_ist": prev.get("last_ok_at_ist"), "last_ok_rows": prev.get("last_ok_rows"),
              "decision": "D103 (NF-3, G018)",
              "previous_names_filled": prev.get("names_filled", prev.get("previous_names_filled"))}
    try:
        expected, why = segment_count(call)
        rows, log = fetch_all(call, max_calls=max_calls)
        status.update(fetched=len(rows), expected_equity_count=expected, **log)
        if expected is not None:
            again, _ = segment_count(call)        # the cache is re-crawled every minute: accept either count
            covered = {len(rows), log["leaf_rows"]}
            if not covered & {expected, again}:
                raise MasterError(f"fetched {len(rows)} symbols ({log['leaf_rows']} rows) but the EQUITY segment "
                                  f"holds {expected}" + (f" (then {again})" if again not in (None, expected) else "")
                                  + f"; first characters seen {log['first_chars']!r}")
            status["count_check"] = (f"equal to {STATUS_TOOL} EQUITY count" if len(rows) in {expected, again} else
                                     f"rows covered = {STATUS_TOOL} EQUITY count; {log['leaf_rows'] - len(rows)} "
                                     "duplicate row(s) of the same symbol merged (duplicate_rows)")
        else:
            floor = max(MIN_ROWS, int(SHRINK_LIMIT * prev_rows))
            if len(rows) < floor:
                raise MasterError(f"{why}; fetched {len(rows)} symbols, fewer than the floor {floor}")
            status["count_check"] = f"no segment count ({why}); {len(rows)} >= floor {floor}"
        if len(rows) < MIN_ROWS:
            raise MasterError(f"fetched {len(rows)} symbols, fewer than {MIN_ROWS}")
        names = names or {}
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(COLUMNS)
        for sym in sorted(rows):
            w.writerow([sym, names.get(sym, ""), rows[sym]])
        _write_atomic(csv_p, buf.getvalue())
        series = {}
        for s in rows.values():
            series[s] = series.get(s, 0) + 1
        status.update(status="OK", rows=len(rows), names_filled=sum(1 for s in rows if names.get(s)),
                      series=dict(sorted(series.items())), last_ok_at_ist=status["checked_at_ist"],
                      last_ok_rows=len(rows), kept_previous=False, detail=None)
    except MasterError as e:
        status.update(status="FAILED", detail=str(e)[:400], kept_previous=prev_rows > 0 and prev_ok,
                      rows=prev_rows if prev_ok else 0)
        status["note"] = ("the previous complete list is kept unchanged" if status["kept_previous"]
                          else "no previous list: the outside-Nifty-500 resolver routes stay off")
    _write_atomic(st_p, json.dumps(status, indent=1, ensure_ascii=False) + "\n")
    return status


# ---------------------------------------------------------------- install (into the resolver's path)
def age_hours(status: dict, now: dt.datetime | None = None) -> float | None:
    ts = status.get("last_ok_at_ist")
    try:
        t = dt.datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None
    now = (now or dt.datetime.now(IST)).astimezone(IST)
    return (now - t.astimezone(IST)).total_seconds() / 3600


def install(src_dir, dest: Path = DEST, *, now: dt.datetime | None = None,
            max_age_days: float = INSTALL_MAX_AGE_DAYS) -> tuple[bool, str]:
    """Copy src_dir/nse_equity_symbols.csv to dest after its checks. -> (installed, message)."""
    src = Path(src_dir)
    csv_p, st = src / CSV_NAME, _read_status(src / STATUS_NAME)
    if not csv_p.exists():
        return False, f"no {CSV_NAME} in {src}: outside-Nifty-500 routes stay off"
    try:
        rows = read_csv(csv_p)
    except ValueError as e:
        return False, f"{e}: not installed"
    if len(rows) < MIN_ROWS:
        return False, f"{CSV_NAME} has {len(rows)} rows (< {MIN_ROWS}): not installed"
    age = age_hours(st, now)
    if age is None:
        return False, f"{STATUS_NAME} has no last_ok_at_ist: not installed"
    if age > max_age_days * 24:
        return False, f"list is {age / 24:.1f} days old (> {max_age_days}): not installed"
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(csv_p, dest)
    return True, (f"installed {len(rows)} symbols ({sum(1 for r in rows if r['name'])} with a name) from {src}, "
                  f"list of {st.get('last_ok_at_ist')}; last check {st.get('checked_at_ist')} {st.get('status')}")


def install_from_git(repo: Path = REPO, dest: Path = DEST, *, branch: str = "market-data",
                     runner=subprocess.run, now: dt.datetime | None = None) -> tuple[bool, str]:
    """Fetch the list from branch `branch` of origin (the Claude reader's and the gemini-import runner's clone of
    main) and install it. Every failure = (False, why); nothing is written to the repo except dest."""
    tmp = Path(tempfile.mkdtemp(prefix="symbol_master_"))
    try:
        r = runner(["git", "-C", str(repo), "fetch", "-q", "--depth", "1", "origin", branch],
                   capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            return False, f"git fetch {branch} failed: {(r.stderr or '').strip()[:200]}"
        for name in (CSV_NAME, STATUS_NAME):
            r = runner(["git", "-C", str(repo), "show", f"FETCH_HEAD:{name}"], capture_output=True, text=True,
                       timeout=60)
            if r.returncode != 0:
                return False, f"{name} not on branch {branch} yet: outside-Nifty-500 routes stay off"
            (tmp / name).write_text(r.stdout, encoding="utf-8")
        return install(tmp, dest, now=now)
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"git not usable: {str(e)[:200]}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- CLI
def _client_call():
    from sources.nse_mcp import NseMcpClient
    c = NseMcpClient(CM_URL)
    return c.call


def main(argv=None, call=None) -> int:
    ap = argparse.ArgumentParser(description="NSE equity symbol master (NF-3, G018)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("refresh")
    r.add_argument("--dir", required=True)
    r.add_argument("--names", action="append", default=[])
    r.add_argument("--names-dir", action="append", default=[])
    i = sub.add_parser("install")
    g = i.add_mutually_exclusive_group(required=True)
    g.add_argument("--from", dest="src")
    g.add_argument("--git", action="store_true")
    i.add_argument("--branch", default="market-data")
    i.add_argument("--dest", default=str(DEST))
    i.add_argument("--refresh-if-older-hours", type=float, default=None,
                   help="morning fallback: when the stored list is missing or older, fetch a fresh one for this run "
                        "only (not stored)")
    i.add_argument("--names", action="append", default=[])
    i.add_argument("--names-dir", action="append", default=[])
    a = ap.parse_args(argv)
    if a.cmd == "refresh":
        st = refresh(a.dir, call or _client_call(), names=load_names(a.names, a.names_dir))
        print(f"SYMBOL_MASTER {st['status']} rows={st.get('rows')} fetched={st.get('fetched')} "
              f"expected={st.get('expected_equity_count')} leaf_rows={st.get('leaf_rows')} calls={st.get('calls')} "
              f"names={st.get('names_filled')}"
              + (f" | {st['detail']} | {st.get('note')}" if st["status"] != "OK" else
                 f" | {st.get('count_check')} | duplicates {st.get('duplicate_rows')} | two series "
                 f"{st.get('extra_series')}"))
        for w in names_warnings(st, a.names_dir):
            print("NAMES_WARNING " + w)
        return 0 if st["status"] == "OK" else 2
    if a.git:
        ok, msg = install_from_git(REPO, Path(a.dest), branch=a.branch)
        print(f"SYMBOL_MASTER install {'OK' if ok else 'SKIPPED'}: {msg}")
        return 0 if ok else 2
    src = Path(a.src)
    if a.refresh_if_older_hours is not None:
        age = age_hours(_read_status(src / STATUS_NAME))
        if age is None or age > a.refresh_if_older_hours or not (src / CSV_NAME).exists():
            tmp = Path(tempfile.mkdtemp(prefix="symbol_master_run_"))
            for name in (CSV_NAME, STATUS_NAME):
                if (src / name).exists():
                    shutil.copyfile(src / name, tmp / name)
            st = refresh(tmp, call or _client_call(), names=load_names(a.names, a.names_dir))
            print(f"SYMBOL_MASTER morning refresh (this run only, not stored): {st['status']} rows={st.get('rows')}"
                  + (f" | {st['detail']}" if st["status"] != "OK" else ""))
            src = tmp
    ok, msg = install(src, Path(a.dest))
    print(f"SYMBOL_MASTER install {'OK' if ok else 'SKIPPED'}: {msg}")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
