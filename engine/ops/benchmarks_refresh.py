"""B4-9 (runbook 5.2 part C "Benchmark TRI files"): the guard of the weekly automatic benchmark refresh.

.github/workflows/benchmarks_weekly.yml runs the SAME discover / fetch / validate code as benchmarks-probe
(engine/benchmarks.py) into a temporary folder, then this guard decides whether the fresh niftyindices.com files
may replace the committed ones in engine/config/benchmarks/ on main. It never fetches anything itself.

Rules (any refusal: exit 5, a REFUSED line per problem, and NOTHING is written):
  * the committed files must still match their manifest sha256 (a hand edit is never overwritten silently);
  * every committed file must come back in the fetch, with the same columns;
  * append-only: every committed row (date and every value) must come back unchanged and in the same place -
    a changed value, a missing row or a row inserted before the last stored date is a change of history;
  * new rows only after the last stored date, never after today (IST), ascending, no duplicates, every value a
    positive finite number;
  * no new row on a Saturday/Sunday unless that date is an NSE special session listed in
    engine/config/nse_holidays.json special_sessions (e.g. Muhurat trading); any other weekend row is refused and
    the files are refreshed by hand through benchmarks-probe and a reviewed pull request;
  * a day-on-day move above MAX_DAILY_MOVE (15%, an index, not a stock) from the last stored row through the new
    rows is refused;
  * the validate step's result must say ok.
Nothing new in any file -> "NO_CHANGE", exit 0, nothing written.

Otherwise each changed file = the committed bytes + the new rows (the committed history is never rewritten), and
manifest.json is rebuilt: the fetch's retrieval record (chunks, request names, retrieved_at_ist) for the committed
files only, rows / first_date / last_date / bytes / sha256 recomputed from the final bytes, the validate result,
review_by = the OLDEST last_date of the files + REVIEW_AFTER_DAYS (35 days), so a stalled refresh (or one series
that stops updating) expires the files and raises the existing out-of-date flag (engine/ops/expiry.py
benchmark_rows reads manifest review_by; paper_clock and latest21 stop using expired files). A file the fetch
offers that is not committed yet (an optional series) is never adopted here: it is listed in refresh.not_adopted
and comes in only through benchmarks-probe and a reviewed pull request. After writing, every sha256 is read back
and checked; a mismatch restores the previous files and exits 5.

Long-history files (MB-4b, G051 files): a committed manifest entry with history "long" (<key>_long.csv, added by
`engine/benchmarks.py merge-long` from a benchmarks-probe run with input `start`) is not part of the weekly 5-year
fetch. It is still checked against its sha256, then carried over unchanged (bytes and manifest entry), the
top-level "long_history" record is kept, and it is left out of review_by's oldest last_date (its rows end where the
probe run ended; the 5-year file of the same index carries the new rows, and MB-2's reader joins the two).

Run stamp and result (G086, AR-O31): with --stamp, every COMPLETED run (UPDATED or NO_CHANGE) writes the top-level
manifest key "last_checked_ist" (IST date-time of this run) and changes nothing else in the manifest; the same-day gate
of the chained Saturday job (engine/ops/weekly_chain.py) keys on it, so a run that found no new rows still stops a
second start the same day (on Sat 19 Dec 2026 three runs found no rows, retrieved_at_ist stayed 18 Dec and every start
passed). A refused run writes no stamp (the next start tries again). With --result PATH the guard writes THIS run's
outcome ({status, appended_rows, last_date, checked_at_ist}) for the commit message, which is never built from the
manifest's older refresh record. Without --stamp a NO_CHANGE run still writes nothing.

CLI:
  python engine/ops/benchmarks_refresh.py --stored engine/config/benchmarks --fetched /tmp/bm/out \
         --validation /tmp/bm/validate.json [--today YYYY-MM-DD] [--holidays engine/config/nse_holidays.json] \
         [--stamp] [--result /tmp/guard_result.json] [--now YYYY-MM-DDTHH:MM:SS+05:30]
  -> exit 0 (UPDATED or NO_CHANGE) | 5 (REFUSED)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import math
import os
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
MAX_DAILY_MOVE = 0.15
REVIEW_AFTER_DAYS = 35
REVIEW_BASIS = ("weekly automatic refresh (B4-9, benchmarks-weekly every Saturday): review_by = the oldest last_date "
                f"of the files + {REVIEW_AFTER_DAYS} days, so a refresh that stalls for about five weeks (or one "
                "series that stops updating) expires the files and raises the out-of-date flag. A hand run of "
                "benchmarks-probe sets its own review_by.")
REFUSED_RC = 5


class Refused(Exception):
    pass


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def parse_csv(data: bytes, name: str) -> tuple[list[str], list[dict]]:
    text = data.decode("utf-8")
    rd = csv.DictReader(io.StringIO(text))
    rows = list(rd)
    return list(rd.fieldnames or []), rows


def _dec(v, name, date, col) -> Decimal:
    try:
        x = Decimal(str(v).strip())
    except (InvalidOperation, AttributeError):
        raise Refused(f"{name}: {date} {col} = {v!r} is not a number")
    if not x.is_finite() or x <= 0:
        raise Refused(f"{name}: {date} {col} = {v!r} is not a positive finite number")
    return x


def value_col(cols: list[str]) -> str:
    return "tri" if "tri" in cols else "close"


def special_sessions(holidays: dict | None) -> set[str]:
    out = set()
    for entries in ((holidays or {}).get("special_sessions") or {}).values():
        for e in entries or []:
            if isinstance(e, dict) and e.get("date"):
                out.add(str(e["date"])[:10])
    return out


def check_file(name: str, old: bytes, new: bytes, today: dt.date, specials: set[str],
               max_move: float = MAX_DAILY_MOVE) -> list[dict]:
    """-> the new rows (as dicts of the fetched text values) or raises Refused. Pure: reads nothing else."""
    ocols, orows = parse_csv(old, name)
    ncols, nrows = parse_csv(new, name)
    if ocols != ncols:
        raise Refused(f"{name}: columns changed {ocols} -> {ncols}")
    if not orows:
        raise Refused(f"{name}: the committed file has no rows (adopt it by hand through benchmarks-probe)")
    if len(nrows) < len(orows):
        raise Refused(f"{name}: history changed - the fetch has {len(nrows)} rows, {len(orows)} are committed")
    for i, (o, n) in enumerate(zip(orows, nrows)):
        if o.get("date") != n.get("date"):
            raise Refused(f"{name}: history changed - row {i + 1} is {n.get('date')} in the fetch, "
                          f"{o.get('date')} committed (a row was removed or inserted)")
        for c in ocols:
            if c == "date":
                continue
            if _dec(o.get(c), name, o["date"], c) != _dec(n.get(c), name, n["date"], c):
                raise Refused(f"{name}: history changed - {o['date']} {c} {o.get(c)} committed, {n.get(c)} fetched")
    added = nrows[len(orows):]
    vc = value_col(ocols)
    prev_date, prev_val = orows[-1]["date"], _dec(orows[-1][vc], name, orows[-1]["date"], vc)
    for r in added:
        d = r.get("date") or ""
        try:
            day = dt.date.fromisoformat(d)
        except ValueError:
            raise Refused(f"{name}: new row date {d!r} is not YYYY-MM-DD")
        if d <= prev_date:
            raise Refused(f"{name}: new row {d} is not after {prev_date} (order or duplicate)")
        if day > today:
            raise Refused(f"{name}: new row {d} is after today {today.isoformat()}")
        if day.weekday() >= 5 and d not in specials:
            raise Refused(f"{name}: new row {d} is on a weekend and not an NSE special session in nse_holidays.json")
        for c in ocols:
            if c != "date":
                _dec(r.get(c), name, d, c)
        v = _dec(r[vc], name, d, vc)
        move = float(v / prev_val - 1)
        if not math.isfinite(move) or abs(move) > max_move:
            raise Refused(f"{name}: {vc} moved {move * 100:+.2f}% from {prev_date} to {d} (bound {max_move * 100:.0f}%)")
        prev_date, prev_val = d, v
    return added


def _append(old: bytes, new: bytes, n_added: int) -> bytes:
    """The committed bytes + the last n_added data lines of the fetched file, verbatim."""
    if n_added == 0:
        return old
    lines = new.decode("utf-8").splitlines()
    tail = [ln for ln in lines if ln.strip()][-n_added:]
    base = old if old.endswith(b"\n") else old + b"\n"
    return base + ("\n".join(tail) + "\n").encode("utf-8")


def plan(stored: Path, fetched: Path, validation: dict, today: dt.date, holidays: dict | None,
         run_id: str | None = None) -> dict | None:
    """-> None when nothing is new, else {"files": {name: bytes}, "manifest": dict}. Raises Refused."""
    stored, fetched = Path(stored), Path(fetched)
    smp, fmp = stored / "manifest.json", fetched / "manifest.json"
    if not smp.exists() or not fmp.exists():
        raise Refused(f"manifest missing ({smp if not smp.exists() else fmp})")
    sraw = smp.read_bytes()
    sman, fman = json.loads(sraw), json.loads(fmp.read_text(encoding="utf-8"))
    if not isinstance(sman.get("files"), dict) or not sman["files"]:
        raise Refused("the committed manifest lists no files")
    if not isinstance(validation, dict) or validation.get("ok") is not True:
        raise Refused("the validate result is not ok")
    specials = special_sessions(holidays)
    out, appended, prev_last, kept_long = {}, {}, {}, {}
    for name, e in sman["files"].items():
        sp, fp = stored / name, fetched / name
        if not sp.exists():
            raise Refused(f"{name}: listed in the committed manifest but missing")
        old = sp.read_bytes()
        if sha256(old) != e.get("sha256"):
            raise Refused(f"{name}: the committed file does not match its manifest sha256 (hand edit?)")
        if isinstance(e, dict) and e.get("history") == "long":
            kept_long[name] = e                 # MB-4b: carried over unchanged, never refreshed here
            continue
        if not fp.exists() or name not in (fman.get("files") or {}):
            raise Refused(f"{name}: not in the fetch")
        new = fp.read_bytes()
        added = check_file(name, old, new, today, specials)
        appended[name] = len(added)
        prev_last[name] = e.get("last_date")
        out[name] = _append(old, new, len(added))
        final_rows = parse_csv(out[name], name)[1]
        if len(final_rows) != len(parse_csv(old, name)[1]) + len(added) or (added and final_rows[-len(added):] != added):
            raise Refused(f"{name}: the appended file does not equal committed rows + new rows")
    if not any(appended.values()):
        return None
    files = {}
    for name, data in out.items():
        cols, rows = parse_csv(data, name)
        fe = dict(fman["files"][name])
        fe.update(rows=len(rows), first_date=rows[0]["date"], last_date=rows[-1]["date"], bytes=len(data),
                  sha256=sha256(data))
        files[name] = fe
    man = {k: v for k, v in fman.items() if k not in ("files", "failures")}
    man["files"] = files
    fails = fman.get("failures") or {}
    man["failures"] = {k: v for k, v in fails.items() if f"{k}.csv" in files}
    if man["failures"]:
        raise Refused(f"the fetch reports failures for committed files: {sorted(man['failures'])}")
    oldest = min(f["last_date"] for f in files.values())       # the 5-year files only (long ones added below)
    for name, e in kept_long.items():
        man["files"][name] = e
    if "long_history" in sman:
        man["long_history"] = sman["long_history"]
    man["review_by"] = (dt.date.fromisoformat(oldest) + dt.timedelta(days=REVIEW_AFTER_DAYS)).isoformat()
    man["expiry_basis"] = REVIEW_BASIS
    man["retrieved_how"] = ("GitHub Actions job benchmarks-weekly (engine/benchmarks.py discover/fetch/validate, "
                            "engine/ops/benchmarks_refresh.py append-only guard), plain HTTPS, no key")
    man["validation"] = validation
    if run_id:
        man["github_run_id"] = run_id
    man["refresh"] = {
        "by": "benchmarks-weekly",
        "rule": "append-only: every committed row unchanged; new rows only after the last stored date; weekend rows "
                f"only on NSE special sessions; day-on-day move at most {MAX_DAILY_MOVE * 100:.0f}%",
        "previous_manifest_sha256": sha256(sraw),
        "previous_last_date": prev_last,
        "appended_rows": appended,
        "not_adopted": sorted(set(fman.get("files") or {}) - set(files) - set(kept_long)),
        "long_history_kept": sorted(kept_long),
        "optional_not_fetched": {k: v for k, v in fails.items() if f"{k}.csv" not in files},
    }
    return {"files": out, "manifest": man}


def write(stored: Path, p: dict) -> None:
    """Write the planned files, read every sha256 back; on any mismatch restore the previous bytes and refuse."""
    stored = Path(stored)
    names = list(p["files"]) + ["manifest.json"]
    backup = {n: (stored / n).read_bytes() for n in names if (stored / n).exists()}
    mbytes = (json.dumps(p["manifest"], indent=1) + "\n").encode("utf-8")
    try:
        for n, data in list(p["files"].items()) + [("manifest.json", mbytes)]:
            tmp = stored / f".{n}.tmp"
            tmp.write_bytes(data)
            os.replace(tmp, stored / n)
        man = json.loads((stored / "manifest.json").read_text(encoding="utf-8"))
        for n, e in man["files"].items():
            if sha256((stored / n).read_bytes()) != e["sha256"]:
                raise Refused(f"{n}: sha256 read back does not match the new manifest")
    except Exception:
        for n, data in backup.items():
            (stored / n).write_bytes(data)
        raise


STAMP_KEY = "last_checked_ist"


def stamp(stored: Path, now: str) -> None:
    """G086: set manifest.json top-level last_checked_ist = now; every other key and value stays as it is."""
    mp = Path(stored) / "manifest.json"
    man = json.loads(mp.read_text(encoding="utf-8"))
    man[STAMP_KEY] = now
    tmp = mp.with_name(".manifest.json.tmp")
    tmp.write_text(json.dumps(man, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, mp)


def run_result(stored: Path, p: dict | None, now: str) -> dict:
    """G086: THIS run's outcome for the commit message. last_date = the oldest last_date of the 5-year files after the
    run (long-history files left out, as for review_by); appended_rows = this run's rows per file (0 on NO_CHANGE)."""
    if p is not None:
        files, appended = p["manifest"]["files"], dict(p["manifest"]["refresh"]["appended_rows"])
    else:
        files = json.loads((Path(stored) / "manifest.json").read_text(encoding="utf-8")).get("files") or {}
        appended = {n: 0 for n, e in files.items() if not (isinstance(e, dict) and e.get("history") == "long")}
    lasts = [e.get("last_date") for n, e in files.items() if n in appended and isinstance(e, dict) and e.get("last_date")]
    return {"status": "UPDATED" if p is not None else "NO_CHANGE", "appended_rows": appended,
            "last_date": min(lasts) if lasts else None, "checked_at_ist": now}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="append-only guard of the weekly benchmark refresh (B4-9)")
    ap.add_argument("--stored", default=str(ENGINE / "config" / "benchmarks"))
    ap.add_argument("--fetched", required=True)
    ap.add_argument("--validation", required=True, help="JSON written by `engine/benchmarks.py validate`")
    ap.add_argument("--today", default=None)
    ap.add_argument("--holidays", default=str(ENGINE / "config" / "nse_holidays.json"))
    ap.add_argument("--stamp", action="store_true",
                    help="G086: on a completed run (UPDATED or NO_CHANGE) write manifest last_checked_ist")
    ap.add_argument("--result", default=None, help="G086: write this run's outcome (JSON) here")
    ap.add_argument("--now", default=None, help="IST date-time of the run (tests); default now in IST")
    a = ap.parse_args(argv)
    today = dt.date.fromisoformat(a.today) if a.today else dt.datetime.now(IST).date()
    now = a.now or dt.datetime.now(IST).isoformat(timespec="seconds")
    try:
        try:
            validation = json.loads(Path(a.validation).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise Refused(f"validate result unreadable: {e}")
        try:
            holidays = json.loads(Path(a.holidays).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            holidays = None
        p = plan(Path(a.stored), Path(a.fetched), validation, today, holidays, os.environ.get("GITHUB_RUN_ID"))
        if p is not None:
            write(Path(a.stored), p)
    except Refused as e:
        print(f"REFUSED: {e}")
        return REFUSED_RC
    res = run_result(Path(a.stored), p, now)
    if a.stamp:
        stamp(Path(a.stored), now)
    if a.result:
        Path(a.result).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    tail = f"; manifest {STAMP_KEY} {now}" if a.stamp else ""
    if p is None:
        print("NO_CHANGE: no new rows after the last stored dates; " + ("only the run stamp written" if a.stamp
                                                                         else "nothing written") + tail)
        return 0
    r = p["manifest"]["refresh"]
    print(f"UPDATED: appended {r['appended_rows']}; review_by {p['manifest']['review_by']}{tail}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
