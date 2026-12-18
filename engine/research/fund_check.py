"""RN-5 (G155, Jay's S12, D85; G071 page; G132 overlap (a)): the fund check of the index funds on the public list
engine/config/mf_watchlist.csv. Pure functions; the weekly benchmarks job calls them through
engine/sources/mf_tracking.py (the SAME MFapi.in history call that gives the 1-year tracking difference - no extra
fetch), and the daily run publishes the result as latest.json `mf_review` (display only).

Inputs, all from allowed sources (CLAUDE.md rule 3): the fund's NAV history (MFapi.in), the niftyindices.com TRI files
committed in engine/config/benchmarks/ (sha256-checked, the 5-year file joined with its long-history file by
algo.data.load_benchmark_dir) and the niftyindices constituent lists committed in engine/config/quality_lists/<date>/.
Nothing is filled in: a window, a fall or a list that the data does not hold is MISSING / null with a reason.

Definitions (Jay, read these on the site under "i"):
* rolling N-year return (N = 3 or 5): for every NAV date E that has a start S = the newest NAV date on or before
  E minus N calendar years (29 Feb -> 28 Feb), at most MAX_GAP_DAYS before it, the annualised return
  (NAV_E / NAV_S) ^ (365 / days(S..E)) - 1, in percent. Reported: the number of windows, the first and last end
  date, min / median / max. Compared with the fund's own index TRI on the SAME S and E (both dates must be in the
  TRI file, else that window is not compared): the share of windows where the fund beat its index and the median
  of (fund - index). The index line is worked out ONLY over the fund's own windows (identical start and end
  dates), with their date range (first window start - last window end) and count; the index's history before the
  fund's first window is not used (lead ruling I1, 17 Dec 2026). A fund younger
  than N years gets NO fund number (NEW_FUND_LT_<N>Y) and so no index line either; it gets the fund proxy instead (its
  index TRI less its direct-plan TER from costs_tax.json index_fund_tax_shadow.scheme_ter, labelled PROXY; MB-1b,
  G231) - MISSING for a fund without a sourced TER, never a guessed TER.
* constituent lists for the overlap: engine/config/quality_lists/<date>/ and, since MB-1 (G227, G240), the newest
  engine/config/index_lists/<date>/ (NIFTY 50 and NIFTY200 Momentum 30, outside the quality half).
* fall capture: a Nifty 50 TRI fall = the index closing at least `min_fall_pct` (default 10%) below its highest
  close since the fund's first NAV (or since the last recovery). The fall's peak = that high, its trough = the
  lowest close before the index closes at or above the peak again (`recovered`); a fall not recovered by the last
  date is `ongoing`. For each fall: Nifty's fall (trough / peak - 1), the fund's NAV change between the same two
  dates (each date's NAV = the newest NAV on or before it, at most MAX_GAP_DAYS earlier, else null) and its own
  index's TRI change; capture = fund fall / Nifty fall x 100 (100 = fell as much as Nifty, 60 = fell 60% as much).
"""
from __future__ import annotations

import bisect
import csv
import datetime as dt
import hashlib
import io
import json
import statistics
from pathlib import Path

MAX_GAP_DAYS = 7
MAX_EPISODES = 12                  # newest falls kept in the published block (episodes_total counts all)
YOUNG_INDEX_NOTE = ("no index line: it is shown only over the fund's own windows, and the fund is younger than the "
                    "window; see the PROXY line (index TRI less the fund's TER, G231) where its TER is sourced")
INDEX_SAME_LABEL = "the fund's own index TRI over the same start and end dates as the fund's windows"


def _d(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def _minus_years(d: dt.date, years: int) -> dt.date:
    try:
        return d.replace(year=d.year - years)
    except ValueError:                             # 29 Feb in a year without one
        return d.replace(year=d.year - years, day=28)


def _clean(series: dict | None) -> tuple[list[str], dict]:
    s = {k: float(v) for k, v in (series or {}).items() if v is not None and float(v) > 0}
    return sorted(s), s


def _on_or_before(dates: list[str], values: dict, day: str, max_gap: int = MAX_GAP_DAYS):
    """-> (date, value) of the newest point on or before `day`, at most max_gap days before it, else (None, None)."""
    i = bisect.bisect_right(dates, day) - 1
    if i < 0 or (_d(day) - _d(dates[i])).days > max_gap:
        return None, None
    return dates[i], values[dates[i]]


def _cagr(v0: float, v1: float, days: int) -> float:
    return 100 * ((v1 / v0) ** (365 / days) - 1)


def _windows(dates: list[str], vals: dict, years: int, max_gap: int) -> list[tuple[str, str, float]]:
    """-> [(start, end, annualised %)] for every end date that has a start (definition in the module doc)."""
    out = []
    if not dates:
        return out
    first = dates[0]
    for e in dates:
        target = _minus_years(_d(e), years).isoformat()
        if target < first:
            continue
        s, v0 = _on_or_before(dates, vals, target, max_gap)
        if s is None or s == e:
            continue
        out.append((s, e, _cagr(v0, vals[e], (_d(e) - _d(s)).days)))
    return out


def _stats(xs: list[float]) -> dict:
    if not xs:
        return {"min_pct": None, "median_pct": None, "max_pct": None}
    return {"min_pct": round(min(xs), 2), "median_pct": round(statistics.median(xs), 2), "max_pct": round(max(xs), 2)}


def rolling_returns(navs: dict, years: int, index: dict | None = None, max_gap_days: int = MAX_GAP_DAYS) -> dict:
    """navs / index: {YYYY-MM-DD: value}. -> {status OK | NEW_FUND_LT_<N>Y | NO_DATA, years, windows, first_end,
    last_end, min_pct, median_pct, max_pct, compared, beat_index_share_pct, median_diff_pct, index}."""
    dates, vals = _clean(navs)
    idates, ivals = _clean(index)
    out = {"status": "NO_DATA", "years": years, "windows": 0, "first_start": None, "first_end": None, "last_end": None,
           **_stats([]), "compared": 0, "beat_index_share_pct": None, "median_diff_pct": None, "index": None,
           "index_note": None}
    if not dates:
        return out
    win = _windows(dates, vals, years, max_gap_days)
    if not win:
        out.update(status=f"NEW_FUND_LT_{years}Y", index_note=YOUNG_INDEX_NOTE)
        return out
    out.update(status="OK", windows=len(win), first_start=win[0][0], first_end=win[0][1], last_end=win[-1][1],
               **_stats([w[2] for w in win]))
    diffs, idx_r, used = [], [], []
    for s, e, f in win:                            # the fund's own windows only (ruling I1)
        if s in ivals and e in ivals:
            i = _cagr(ivals[s], ivals[e], (_d(e) - _d(s)).days)
            idx_r.append(i)
            diffs.append(f - i)
            used.append((s, e))
    out["compared"] = len(diffs)
    if diffs:
        out["beat_index_share_pct"] = round(100 * sum(1 for x in diffs if x > 0) / len(diffs), 1)
        out["median_diff_pct"] = round(statistics.median(diffs), 2)
        out["index"] = {"same_windows": True, "label": INDEX_SAME_LABEL, "windows": len(idx_r),
                        "first_start": used[0][0], "last_end": used[-1][1], **_stats(idx_r)}
    elif idates:
        out["index_note"] = "no fund window has both of its dates in the index TRI file: no index line"
    return out


PROXY_LABEL = "PROXY: the fund's own index TRI less its expense ratio (not the fund's NAV)"


def proxy_rolling(index: dict | None, years: int, ter_pct, ter_source: str | None = None,
                  max_gap_days: int = MAX_GAP_DAYS) -> dict:
    """G231 (MB-1): for a fund younger than the window, a labelled proxy - the rolling `years`-year returns of its
    own index TRI less the fund's expense ratio (TER, % a year, accrued daily on calendar days: TRI_t x (1 - TER /
    100) ^ (days since the first TRI date / 365)). Never the fund's own number. ter_pct None (no dated, sourced TER
    in engine/config/costs_tax.json index_fund_tax_shadow.scheme_ter, read from AMFI's TER page in MB-1b) -> status
    MISSING with the reason; nothing is guessed."""
    out = {"status": "MISSING", "label": PROXY_LABEL, "years": years, "ter_pct": None, "ter_source": ter_source,
           "windows": 0, "first_start": None, "last_end": None, **_stats([])}
    if isinstance(ter_pct, bool) or not isinstance(ter_pct, (int, float)) or not 0 <= ter_pct < 5:
        out["reason"] = ("no dated, sourced expense ratio (TER) for this fund in engine/config/costs_tax.json: "
                         "the proxy is not computed (G050 / G231)")
        return out
    dates, vals = _clean(index)
    if not dates:
        out["reason"] = "no index TRI file for this fund"
        return out
    d0 = _d(dates[0])
    net = {d: v * (1 - ter_pct / 100) ** ((_d(d) - d0).days / 365) for d, v in vals.items()}
    win = _windows(dates, net, years, max_gap_days)
    out["ter_pct"] = ter_pct
    if not win:
        out["reason"] = f"the index TRI file is shorter than {years} years"
        return out
    out.update(status="PROXY", windows=len(win), first_start=win[0][0], last_end=win[-1][1],
               **_stats([w[2] for w in win]))
    return out


def _falls(dates: list[str], vals: dict, min_fall_pct: float) -> list[dict]:
    eps, peak_d, peak_v, in_fall, tr_d, tr_v = [], None, None, False, None, None
    for d in dates:
        v = vals[d]
        if peak_v is None:
            peak_d, peak_v = d, v
            continue
        if in_fall:
            if v < tr_v:
                tr_d, tr_v = d, v
            if v >= peak_v:
                eps.append({"peak": peak_d, "trough": tr_d, "recovered": d, "ongoing": False,
                            "_pv": peak_v, "_tv": tr_v})
                in_fall, peak_d, peak_v = False, d, v
            continue
        if v >= peak_v:
            peak_d, peak_v = d, v
        elif 100 * (v / peak_v - 1) <= -min_fall_pct:
            in_fall, tr_d, tr_v = True, d, v
    if in_fall:
        eps.append({"peak": peak_d, "trough": tr_d, "recovered": None, "ongoing": True, "_pv": peak_v, "_tv": tr_v})
    return eps


def fall_capture(fund_navs: dict, nifty_tri: dict, index_tri: dict | None = None, min_fall_pct: float = 10.0,
                 max_gap_days: int = MAX_GAP_DAYS, max_episodes: int = MAX_EPISODES) -> dict:
    """-> {status OK | NO_FALL | NO_DATA, min_fall_pct, since, to, episodes_total, episodes: [{peak, trough,
    recovered, ongoing, nifty_fall_pct, fund_fall_pct, index_fall_pct, capture_pct, note}]} (definition above)."""
    fdates, fvals = _clean(fund_navs)
    ndates, nvals = _clean(nifty_tri)
    idates, ivals = _clean(index_tri)
    out = {"status": "NO_DATA", "min_fall_pct": min_fall_pct, "since": fdates[0] if fdates else None, "to": None,
           "episodes_total": 0, "episodes": []}
    if not fdates or not ndates:
        return out
    scan = [d for d in ndates if d >= fdates[0]]
    if not scan:
        return out
    out["to"] = scan[-1]
    eps = []
    for e in _falls(scan, nvals, min_fall_pct):
        row = {k: e[k] for k in ("peak", "trough", "recovered", "ongoing")}
        row["nifty_fall_pct"] = round(100 * (e["_tv"] / e["_pv"] - 1), 2)
        _, f0 = _on_or_before(fdates, fvals, e["peak"], max_gap_days)
        _, f1 = _on_or_before(fdates, fvals, e["trough"], max_gap_days)
        _, i0 = _on_or_before(idates, ivals, e["peak"], max_gap_days) if idates else (None, None)
        _, i1 = _on_or_before(idates, ivals, e["trough"], max_gap_days) if idates else (None, None)
        row["fund_fall_pct"] = round(100 * (f1 / f0 - 1), 2) if f0 and f1 else None
        row["index_fall_pct"] = round(100 * (i1 / i0 - 1), 2) if i0 and i1 else None
        row["capture_pct"] = (round(100 * row["fund_fall_pct"] / row["nifty_fall_pct"], 1)
                              if row["fund_fall_pct"] is not None and row["nifty_fall_pct"] else None)
        row["note"] = (None if row["fund_fall_pct"] is not None else
                       f"no fund NAV within {max_gap_days} days on or before the peak or the trough")
        eps.append(row)
    out["episodes_total"] = len(eps)
    out["episodes"] = eps[-max_episodes:]
    out["status"] = "OK" if eps else "NO_FALL"
    return out


def _norm(s) -> str:
    return "".join(ch for ch in str(s or "").lower() if ch.isalnum())


# MB-1 (G227, G240): the fund-overlap constituent lists (NIFTY 50, NIFTY200 Momentum 30) fetched by
# engine/sources/index_lists.py through benchmarks-probe and merged by a reviewed pull request; kept OUT of
# quality_lists so they never enter the quality half of the rank
INDEX_LISTS_ROOT = Path(__file__).resolve().parents[1] / "config" / "index_lists"


def latest_index_lists_dir(root=None) -> Path | None:
    """The newest dated snapshot folder (YYYY-MM-DD with a manifest.json) under engine/config/index_lists/."""
    r = Path(root) if root is not None else INDEX_LISTS_ROOT
    try:
        dirs = sorted(d for d in r.iterdir() if d.is_dir() and len(d.name) == 10 and (d / "manifest.json").exists())
    except OSError:
        return None
    return dirs[-1] if dirs else None


def _manifest(snap: Path | None) -> dict | None:
    if snap is None:
        return None
    try:
        return json.loads((snap / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def index_lists(tracks: list[str], snap_dir, extra_dirs=None) -> dict:
    """Overlap (a) (G132, Jay's #19): the constituent list of every tracked index that a committed niftyindices
    snapshot holds (engine/config/quality_lists/<date>/ = snap_dir, then - MB-1, G227 / G240 - the newest
    engine/config/index_lists/<date>/ unless `extra_dirs` names others; file sha256 = its manifest; the first folder
    that lists the index wins). -> {index name: {status OK | MISSING | FAILED, asof, file, source_url, sha256, members
    [{symbol, isin}], weights None, note, reason}}.
    The lists carry no weights (niftyindices constituent CSVs list names only): overlap is by name only."""
    out = {}
    if extra_dirs is None:
        extra_dirs = [d for d in (latest_index_lists_dir(),) if d is not None]
    snaps = [Path(d) for d in ([snap_dir] if snap_dir else []) + list(extra_dirs)]
    mans = [(s, _manifest(s)) for s in snaps]
    for name in dict.fromkeys(t for t in tracks if t):
        row = {"status": "MISSING", "asof": None, "file": None, "source_url": None, "sha256": None, "members": [],
               "weights": None, "note": "names only: the niftyindices constituent list carries no weights",
               "reason": f"no committed constituent list for {name} (nothing is guessed)"}
        hit, snap, man = None, None, None
        for s, m in mans:
            hit = next((v for v in ((m or {}).get("lists") or {}).values()
                        if isinstance(v, dict) and _norm(v.get("index")) == _norm(name)), None)
            if hit is not None:
                snap, man = s, m
                break
        if hit is not None:
            f = snap / str(hit.get("file"))
            row.update(asof=man.get("snapshot_date"), file=f"{snap.name}/{hit.get('file')}",
                       source_url=hit.get("source_url"), sha256=hit.get("sha256"))
            try:
                data = f.read_bytes()
                if Path(str(hit.get("file"))).name != hit.get("file") or hashlib.sha256(data).hexdigest() != hit.get("sha256"):
                    raise ValueError("file does not match the sha256 in its manifest")
                rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
                mem = [{"symbol": (r.get("Symbol") or "").strip(), "isin": (r.get("ISIN Code") or "").strip()}
                       for r in rows if (r.get("Symbol") or "").strip()]
                if not mem:
                    raise ValueError("no rows")
                row.update(status="OK", members=mem, reason=None)
            except (OSError, ValueError, UnicodeDecodeError) as e:
                row.update(status="FAILED", members=[], reason=f"{row['file']}: {e}"[:160])
        out[name] = row
    return out
