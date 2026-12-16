"""G071 (SW-1): 1-year tracking difference of the factor index funds in engine/config/mf_watchlist.csv.

tracking difference = the fund's NAV return - its index's TRI return over the same two dates (percentage points;
negative = the fund lagged its index: expense ratio, cash drag, costs). Both inputs come from allowed sources only:
  * NAV history: MFapi.in /mf/<code> (one call per tracked fund; the name is checked like the daily NAV, G123);
  * index: the niftyindices.com TRI files committed in engine/config/benchmarks/ (found by index name through
    manifest.json, used only when the file's sha256 matches the manifest - the same rule as latest21.benchmark_tri).
Dates: `to` = the newest date that both the fund's NAV history and the TRI file have; `from` = the newest common date
on or before `to` - 365 days, at most MAX_GAP_DAYS before it (else NO_COMMON_DATE). A fund whose first NAV is after
`to` - 365 days shows NEW_FUND_LT_1Y and never a number.

Run once a week by .github/workflows/benchmarks_weekly.yml (after the TRI refresh), written to
engine/config/benchmarks/mf_tracking.json; the daily run only reads that file (attach), so daily_run keeps its one
NAVAll fetch. A fund whose fetch fails keeps last week's entry (with its own dates and a note), never a guess.

CLI: python engine/sources/mf_tracking.py --watchlist engine/config/mf_watchlist.csv \\
         --benchmarks engine/config/benchmarks --out engine/config/benchmarks/mf_tracking.json   -> exit 0 always
         (a failure is written into the file per fund); exit 2 only when the watch list cannot be read.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sources import mf_nav  # noqa: E402

SCHEMA = "mf-tracking-1"
FILE = "mf_tracking.json"
YEAR_DAYS = 365
MAX_GAP_DAYS = 7
STALE_AFTER_DAYS = 14          # a weekly file older than two weeks is shown as stale
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SOURCE = "MFapi.in NAV history + niftyindices.com TRI (engine/config/benchmarks, sha256-checked)"


def tri_series(bench_dir, tracks: str) -> tuple[dict | None, dict]:
    """-> ({date: TRI value}, info) for the index named `tracks` (case and spaces ignored), or (None, info) with
    info status missing / failed and the reason."""
    info = {"status": "missing", "error": None, "file": None}
    folder = Path(bench_dir)
    try:
        man = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        info["error"] = f"manifest.json not readable ({type(e).__name__})"
        return None, info
    want = mf_nav.norm(tracks)
    hit = next(((n, f) for n, f in sorted((man.get("files") or {}).items())
                if isinstance(f, dict) and mf_nav.norm(f.get("index_name")) == want
                and "total return" in str(f.get("kind", "")).lower()), None)
    if hit is None:
        info["error"] = f"the benchmarks manifest lists no TRI file for {tracks}"
        return None, info
    name, entry = hit
    info["file"] = name
    path = folder / name
    if Path(name).name != name or not path.exists():
        info.update(status="failed", error=f"{name} is named in the manifest but missing")
        return None, info
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != entry.get("sha256"):
        info.update(status="failed", error=f"{name} does not match the sha256 in its manifest: not used")
        return None, info
    out = {}
    try:
        for ln in data.decode("utf-8").splitlines()[1:]:
            if ln.strip():
                d, v = ln.split(",")[:2]
                out[d.strip()] = float(v)
    except ValueError as e:
        info.update(status="failed", error=f"{name} unreadable ({e})"[:160])
        return None, info
    info["status"] = "ok"
    return out, info


def tracking_diff(nav_hist: list[dict], tri: dict) -> dict:
    """nav_hist: MFapi rows [{date, nav}] (any order). tri: {date: value}. -> {status, pct, fund_return_pct,
    tri_return_pct, from, to}."""
    navs = {r["date"]: r["nav"] for r in nav_hist if r.get("date") and r.get("nav")}
    out = {"status": "NO_COMMON_DATE", "pct": None, "fund_return_pct": None, "tri_return_pct": None,
           "from": None, "to": None}
    common = sorted(d for d in navs if d in tri)
    if not common:
        return out
    to = common[-1]
    target = (dt.date.fromisoformat(to) - dt.timedelta(days=YEAR_DAYS)).isoformat()
    out["to"] = to
    if min(navs) > target:
        out["status"] = "NEW_FUND_LT_1Y"
        return out
    before = [d for d in common if d <= target]
    if not before or (dt.date.fromisoformat(target) - dt.date.fromisoformat(before[-1])).days > MAX_GAP_DAYS:
        return out
    frm = before[-1]
    f = 100 * (navs[to] / navs[frm] - 1)
    i = 100 * (tri[to] / tri[frm] - 1)
    out.update(status="OK", pct=round(f - i, 2), fund_return_pct=round(f, 2), tri_return_pct=round(i, 2), **{"from": frm})
    return out


def compute(watch: list[dict], bench_dir, *, get=None, previous: dict | None = None,
            now: dt.datetime | None = None) -> dict:
    """One entry per watch-list row with `tracks`: one MFapi history call each. -> the mf_tracking.json document."""
    now = (now or dt.datetime.now(IST)).astimezone(IST)
    today = now.date().isoformat()
    prev = (previous or {}).get("funds") or {}
    funds = {}
    for w in watch:
        if not w.get("tracks"):
            continue
        code = w["scheme_code"]
        base = {"tracks": w["tracks"], "computed_on": today, "source": SOURCE, "note": None}
        tri, info = tri_series(bench_dir, w["tracks"])
        base["tri_file"] = info.get("file")
        try:
            rows, meta = mf_nav.parse_mfapi((get or mf_nav._default_get)(f"{mf_nav.MFAPI_BASE}{code}"), code)
        except Exception as e:                       # noqa: BLE001 - one fund never stops the others
            old = prev.get(code)
            if old and old.get("status") == "OK":
                funds[code] = {**old, "note": f"kept from {old.get('computed_on')}: MFapi failed on {today} "
                                              f"({type(e).__name__})"}
            else:
                funds[code] = {**base, "status": "FETCH_FAILED", "pct": None,
                               "reason": f"MFapi history: {type(e).__name__}: {e}"[:160]}
            continue
        ok, why = mf_nav.name_check({"scheme_name": meta.get("scheme_name")}, w)
        if not ok:
            funds[code] = {**base, "status": "NAME_MISMATCH", "pct": None, "reason": f"MFapi {why}"[:160]}
            continue
        if tri is None:
            funds[code] = {**base, "status": "NO_TRI", "pct": None, "reason": info.get("error")}
            continue
        r = tracking_diff(rows, tri)
        funds[code] = {**base, **r, "reason": None if r["status"] == "OK" else
                       ("less than one year of NAVs" if r["status"] == "NEW_FUND_LT_1Y" else
                        f"no common NAV / TRI date within {MAX_GAP_DAYS} days of one year before the last one")}
    return {"schema": SCHEMA, "computed_at_ist": now.isoformat(timespec="seconds"), "source": SOURCE,
            "rule": "fund NAV return - index TRI return, same two dates, about one year apart (percentage points)",
            "funds": funds}


def load(path) -> dict | None:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("schema") == SCHEMA else None


def attach(navs: list[dict], doc: dict | None, *, today: dt.date) -> None:
    """Adds tracking_diff_1y to every published NAV row with `tracks` (latest.json mf_navs, G071)."""
    funds = (doc or {}).get("funds") or {}
    for n in navs:
        if not n.get("tracks"):
            continue
        f = funds.get(str(n.get("scheme_code")))
        if doc is None:
            n["tracking_diff_1y"] = {"status": "NOT_COMPUTED", "pct": None,
                                     "reason": "no weekly tracking file yet (benchmarks-weekly)"}
            continue
        if f is None:
            n["tracking_diff_1y"] = {"status": "NOT_COMPUTED", "pct": None,
                                     "reason": "fund not in the weekly tracking file yet"}
            continue
        keep = ("status", "pct", "fund_return_pct", "tri_return_pct", "from", "to", "tri_file", "computed_on",
                "reason", "note", "source")
        t = {k: f.get(k) for k in keep}
        try:
            t["stale"] = (today - dt.date.fromisoformat(f["computed_on"])).days > STALE_AFTER_DAYS
        except (KeyError, TypeError, ValueError):
            t["stale"] = True
        n["tracking_diff_1y"] = t


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--watchlist", required=True)
    ap.add_argument("--benchmarks", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        watch = mf_nav.load_watchlist(a.watchlist)
    except (OSError, ValueError) as e:
        print(f"MF_TRACKING FAILED: watch list not readable ({e})")
        return 2
    doc = compute(watch, a.benchmarks, previous=load(a.out))
    Path(a.out).write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for code, f in doc["funds"].items():
        print(f"{code} {f['tracks']}: {f['status']} {f.get('pct')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
