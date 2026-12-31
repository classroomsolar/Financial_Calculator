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

from research import fund_check  # noqa: E402
from ops.store_verify import public_subject  # noqa: E402
from sources import mf_nav  # noqa: E402

SCHEMA = "mf-tracking-1"
FILE = "mf_tracking.json"
YEAR_DAYS = 365
MAX_GAP_DAYS = 7
STALE_AFTER_DAYS = 14          # a weekly file older than two weeks is shown as stale
STALE_TO_DAYS = 21             # index values that end more than three weeks ago too (weekly file + one missed week)
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
NIFTY_TRI = "NIFTY 50"
REVIEW_SCHEMA = "mf-review-1"
REVIEW_MAX_BYTES = 60000           # judgement: 14 funds x about 1.5 kB + the lists; OH-4 counts it in the size budget
CORE_INDICES = ("NIFTY200 Momentum 30", "NIFTY200 Quality 30")      # D66: the real-money index-fund core
REVIEW_RULES = {
    "rolling": "Rolling N-year return: for every NAV date with a start N calendar years earlier (the newest NAV on or "
               "before it, at most 7 days before), (NAV end / NAV start) ^ (365 / days) - 1. Min, median, max over "
               "all such windows (shown with the first window start and last window end); compared with the fund's "
               "own index TRI on the same two dates - the index line uses only the fund's own windows; the index's "
               "history before the fund's first window is not used. A fund younger than N years shows no number at all.",
    "fall_capture": "Each fall of the Nifty 50 TRI of 10% or more from its high since the fund's first NAV (peak -> "
                    "lowest close before it closes at the peak again): Nifty's fall, the fund's NAV change over the "
                    "same dates and capture = fund fall / Nifty fall x 100.",
    "overlap": "Index funds: the niftyindices constituent list of the index (names only, no weights). Any fund: "
               "the portfolio file you load in your browser (never sent anywhere). An active fund with no file: "
               "no allowed source, no overlap shown.",
    "guidance": "CORE_HOLD = an index fund on the D66 core (NIFTY200 Momentum 30 / Quality 30); REVIEW = anything "
                "else, with its reasons. NO_NEW_MONEY = 0.50 points or more behind the best fund on "
                "the same index over a year, or the weaker of two held funds on it (D168). Never an instruction to sell.",
}
SOURCE = "MFapi.in NAV history + niftyindices.com TRI (engine/config/benchmarks, sha256-checked)"


def _past_review(man: dict, today: dt.date | None) -> str | None:
    """The manifest's review_by when `today` is after it (the benchmark files are then not used), else None."""
    end = str((man or {}).get("review_by") or "")[:10]
    return end if today is not None and end and today.isoformat() > end else None


def tri_series(bench_dir, tracks: str, today: dt.date | None = None) -> tuple[dict | None, dict]:
    """-> ({date: TRI value}, info) for the index named `tracks` (case and spaces ignored), or (None, info) with
    info status missing / failed and the reason. today (audit #2 B9): benchmark files past the manifest's review_by are
    refused, as paper_clock and latest21 do; None = not checked."""
    info = {"status": "missing", "error": None, "file": None}
    folder = Path(bench_dir)
    try:
        man = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        info["error"] = f"manifest.json not readable ({type(e).__name__})"
        return None, info
    end = _past_review(man, today)
    if end:
        info.update(status="failed", error=f"the benchmark files are out of date since {end}: not used")
        return None, info
    want = mf_nav.norm(tracks)
    hit = next(((n, f) for n, f in sorted((man.get("files") or {}).items())
                if isinstance(f, dict) and mf_nav.norm(f.get("index_name")) == want
                and "total return" in str(f.get("kind", "")).lower()
                and f.get("history") != "long"), None)          # G179: never the frozen long file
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
    bench = _joined_tri(bench_dir, now.date())
    try:
        costs = json.loads(COSTS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        costs = {}
    for w in watch:
        if not w.get("tracks"):
            continue
        code = w["scheme_code"]
        base = {"tracks": w["tracks"], "computed_on": today, "source": SOURCE, "note": None}
        tri, info = tri_series(bench_dir, w["tracks"], now.date())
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
        try:                                                              # RN-5 (G155): the same history call
            base["fund_check"] = fund_check_of(rows, w["tracks"], bench, scheme_ter(code, costs, now.date()))
        except Exception as e:                       # noqa: BLE001 - the tracking difference must still be written
            base["note"] = f"fund check not worked out ({type(e).__name__}: {e})"[:160]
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


def _joined_tri(bench_dir, today: dt.date | None = None) -> dict:
    """RN-5: {INDEX NAME (upper): {date: TRI}} - the 5-year file joined with its long-history file
    (algo.data.load_benchmark_dir: sha256-checked, overlaps must agree). {} on any fault (then every fund check
    says NO_DATA for the index part, never a guess). audit #3 B2: files past the manifest's review_by are refused here too."""
    try:
        if _past_review(json.loads((Path(bench_dir) / "manifest.json").read_text(encoding="utf-8")), today):
            return {}
        from algo import data as algo_data
        tri = algo_data.load_benchmark_dir(bench_dir).get("TRI") or {}
        return {k: v.get("points") or {} for k, v in tri.items()}
    except Exception:                              # noqa: BLE001 - the tracking difference must still run
        return {}


COSTS_FILE = Path(__file__).resolve().parents[1] / "config" / "costs_tax.json"


def scheme_ter(code, costs: dict | None = None, today: dt.date | None = None) -> tuple[float | None, str | None]:
    """G231 (MB-1b): (direct-plan TER % a year, source text) of one watch-list fund from costs_tax.json
    index_fund_tax_shadow.scheme_ter (filled from AMFI's TER page, G050); (None, reason) when not sourced."""
    if costs is None:
        try:
            costs = json.loads(COSTS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None, "engine/config/costs_tax.json not readable"
    e = (((costs.get("index_fund_tax_shadow") or {}).get("scheme_ter") or {}).get(str(code))) or {}
    v = e.get("value")
    if e.get("status") != "VERIFIED" or isinstance(v, bool) or not isinstance(v, (int, float)):
        return None, e.get("source") or "no TER entry for this scheme in costs_tax.json index_fund_tax_shadow.scheme_ter"
    end = min((str(e[k])[:10] for k in ("valid_until", "review_by") if e.get(k)), default=None)
    if end and (today or dt.datetime.now(IST).date()).isoformat() > end:          # audit #2 B3 (O.4): never an old charge
        return None, f"the TER in costs_tax.json is out of date since {end}: not used"
    return float(v), f"{e.get('source')} (in force from {e.get('effective_from')})"[:400]


def fund_check_of(rows: list[dict], tracks: str, bench: dict, ter: tuple | None = None) -> dict:
    """RN-5 (G155, S12): rolling 3- / 5-year returns vs the fund's own index TRI and the fall capture vs the
    Nifty 50 TRI, from the MFapi rows [{date, nav}] already fetched (definitions: engine/research/fund_check.py).
    G231 (MB-1b): a window the fund is too young for (NEW_FUND_LT_<N>Y) also carries `proxy` - its own index TRI less
    its TER (fund_check.proxy_rolling, labelled PROXY); ter = (pct, source) from scheme_ter, None = not sourced."""
    navs = {r["date"]: r["nav"] for r in rows if r.get("date") and r.get("nav")}
    idx = bench.get(str(tracks).upper()) or None
    nifty = bench.get(NIFTY_TRI) or {}
    out = {"rolling_3y": fund_check.rolling_returns(navs, 3, idx), "rolling_5y": fund_check.rolling_returns(navs, 5, idx),
           "fall_capture": fund_check.fall_capture(navs, nifty, idx),
           # audit #4 B7: how far the fund's own two series reach (fall_capture "to" is the last day of the NIFTY 50 TRI)
           "data_to": {"fund_nav": max(navs, default=None), "index_tri": max(idx, default=None) if idx else None}}
    pct, src = ter if ter else (None, None)
    for key, yrs in (("rolling_3y", 3), ("rolling_5y", 5)):
        if out[key].get("status") == f"NEW_FUND_LT_{yrs}Y":
            out[key]["proxy"] = fund_check.proxy_rolling(idx, yrs, pct, src)
    if idx is None:
        out["note"] = f"no usable TRI file for {tracks}: the index comparison is missing"
    return out


def lists_snapshot(today: dt.date, snap_dir=None, snapshot: dict | None = None, store_root=None) -> dict:
    """G229 (MB-1b, D128 (5)): the quality-list snapshot the RANKER uses - quality_lists.select_snapshot (the weekly-
    verified one: staleness from its latest verification when the market-data store is given), or `snapshot` when the
    caller already has that result. snap_dir (the old argument) only names the folder the snapshots are in.
    -> {status OK | OUT_OF_DATE | MISSING, asof, verified_on, location, unreviewed, dir, reason}."""
    import quality_lists
    sel = snapshot
    if sel is None:
        sel = quality_lists.select_snapshot(today=today, store_root=Path(store_root) if store_root else None,
                                            config_root=Path(snap_dir).parent if snap_dir else None)
    st = sel.get("status")
    status = "OK" if st == "ok" else "OUT_OF_DATE" if st == "QUALITY_LISTS_STALE" else "MISSING"
    reason = None
    if status == "OUT_OF_DATE":
        reason = f"list out of date: {sel.get('error') or 'the quality-list snapshot is stale'}"
    elif status == "MISSING":
        reason = f"no usable quality-list snapshot: {sel.get('error') or st}"
    return {"status": status, "asof": (sel.get("manifest") or {}).get("snapshot_date"),
            "verified_on": sel.get("verified_on"), "location": sel.get("location"),
            "unreviewed": bool(sel.get("unreviewed")), "dir": sel.get("dir"), "reason": (reason or None) and reason[:240]}


def _expire_lists(lists: dict, snap: dict, today: dt.date) -> dict:
    """G229: a list read from the quality snapshot is shown only when that snapshot is the ranker's usable one; a list
    from another committed snapshot (engine/config/index_lists, G227 / G240) expires by the same max_age_months rule
    from its own date. An expired list keeps its date and gets no members and the reason (validator: MISSING).
    AS-29: both roots name their folders by date only, so the snapshot's own manifest says which lists are its own
    (fund_check.index_lists takes every list from it first)."""
    import quality_lists
    max_age = quality_lists.load_config().get("max_age_months", 7)
    man = fund_check._manifest(Path(snap["dir"]) if snap.get("dir") else None) or {}
    own = {fund_check._norm(v.get("index")) for v in (man.get("lists") or {}).values() if isinstance(v, dict)}
    for name, li in lists.items():
        if li.get("status") != "OK":
            continue
        if fund_check._norm(name) in own:
            if snap["status"] != "OK":
                li.update(status="MISSING", members=[], reason=snap["reason"])
            continue
        try:
            age = quality_lists._months_between(dt.date.fromisoformat(str(li.get("asof"))), today)
        except (TypeError, ValueError):
            li.update(status="MISSING", members=[], reason="list out of date: the snapshot has no valid date")
            continue
        if age > max_age:
            li.update(status="MISSING", members=[],
                      reason=f"list out of date: the constituent snapshot of {li.get('asof')} is {age:.1f} months old "
                             f"(> {max_age}): a reconstitution may have been missed")
    return lists


def _public_text(x):
    """Source texts of the weekly file name the GitHub run they were read by ('benchmarks-probe run <11 digits>'). The
    public file's privacy scan reads 9+ digits as an account number and dropped the whole review block (mf_review
    missing from every list since 21 Dec 2026): long digit runs become '...' + the last 4 digits, as for the
    market-data commit subjects."""
    if isinstance(x, str):
        return public_subject(x)
    if isinstance(x, dict):
        return {k: _public_text(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_public_text(v) for v in x]
    return x


def _check_is_old(f: dict, today: dt.date) -> bool:
    """One fund's check: worked out too long ago, or today from old values (audit #3 B12). audit #4 B7: the OLDEST of its series
    decides - its own NAVs, its own index TRI and the NIFTY 50 TRI; one fresh index used to hide the other two."""
    r3 = f.get("rolling_3y") if isinstance(f.get("rolling_3y"), dict) else {}
    ends = [*(f.get("data_to") or {}).values(), (f.get("fall_capture") or {}).get("to"), r3.get("last_end"),
            (r3.get("index") or {}).get("last_end")]
    try:
        ages = [(today - dt.date.fromisoformat(str(x)[:10])).days for x in ends if x]
        return (today - dt.date.fromisoformat(str(f.get("computed_on")))).days > STALE_AFTER_DAYS or max(ages, default=0) > STALE_TO_DAYS
    except ValueError:
        return True


def review_block(navs: list[dict], doc: dict | None, *, today: dt.date, snap_dir=None, snapshot: dict | None = None,
                 store_root=None) -> dict:
    """RN-5: latest.json `mf_review` (optional, display only): the weekly fund check of every PUBLISHED mf_navs row
    with `tracks`, the constituent lists for overlap (a) and the rule texts. The weekly file missing -> status
    NOT_COMPUTED, no fund numbers (the lists are still given). G229 (MB-1b): the lists come from the ranker's own
    snapshot (lists_snapshot), whose date is shown in `lists_snapshot`; an old one is expired with a reason."""
    tracked = [n for n in navs if n.get("tracks")]
    funds_doc = (doc or {}).get("funds") or {}
    funds, computed = {}, []
    for n in tracked:
        f = funds_doc.get(str(n.get("scheme_code")))
        if isinstance(f, dict) and isinstance(f.get("fund_check"), dict):
            funds[str(n["scheme_code"])] = {"tracks": n["tracks"], "computed_on": f.get("computed_on"),
                                            **_public_text(f["fund_check"])}
            computed.append(f.get("computed_on"))
    on = max((c for c in computed if c), default=None)
    old = sorted(c for c, f in funds.items() if _check_is_old(f, today))
    stale = on is None or bool(old)
    reason = None
    if doc is None:
        reason = "no weekly tracking file yet (benchmarks-weekly, Saturdays)"
    elif not funds:
        reason = "the weekly tracking file has no fund check yet (the first benchmarks-weekly after RN-5)"
    elif old and len(old) < len(funds):
        reason = f"old numbers for scheme {', '.join(old[:5])}" + (f" and {len(old) - 5} more" if len(old) > 5 else "")
    snap = lists_snapshot(today, snap_dir, snapshot, store_root)
    lists = _expire_lists(fund_check.index_lists([n["tracks"] for n in tracked], snap["dir"]), snap, today)
    return {"schema": REVIEW_SCHEMA, "status": "OK" if funds else "NOT_COMPUTED", "computed_on": on,
            "stale": stale, "reason": reason, "source": SOURCE, "core_indices": list(CORE_INDICES),
            "core_basis": "D66 (11 Dec 2026): real money = a NIFTY200 Momentum 30 + NIFTY200 Quality 30 index-fund core",
            "rules": dict(REVIEW_RULES), "funds": funds, "index_lists": lists,
            "lists_snapshot": {k: v for k, v in snap.items() if k != "dir"}}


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
            if f.get("status") == "OK" and f.get("to"):       # audit #2 B9: computed today from old index values is stale too
                t["stale"] = t["stale"] or (today - dt.date.fromisoformat(f["to"])).days > STALE_TO_DAYS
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
