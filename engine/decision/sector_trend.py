"""Sector trend (plan item DH-3; gap G166; Jay's addition S16, register D85). Stdlib only, pure.

Before a BUY, look at the trend of the stock's sector: a FALLING sector marks the pick "sector against". Since
BL-2 (D196, Jay, 25 Dec 2026) that takes the Buy away: the stock is "not good enough" (case_against.BUY_BLOCKERS). The
trend itself sizes nothing; a quantity effect can come only through S17's setup grade (DH-4), on paper first.

  sector_trend(closes, ma=50, slope_sessions=20) -> UP | FLAT | FALLING | SHORT_HISTORY
    FALLING = the last close is below its 50-session average AND that average is below its own value 20 sessions
              earlier (the spec's rule). UP = the mirror (close above a rising average). FLAT = anything else (for
              example a dip below a still-rising average). SHORT_HISTORY = fewer than ma + slope_sessions closes.
  The sector's series: the NSE sectoral PRICE index of engine/config/sector_index_map.json from the store's index/
  folder (the evening market-data job fetches it through NSE MCP get_index_history), or - for an industry without an
  index - a PROXY: the chained average daily return of the industry's member stocks (store, split/bonus adjusted; an
  equal-weight index. Audit 02-2: before, the median - it is below the average on most days, so chaining it lost 25-33%
  a year by construction and called sectors FALLING whose average stock was rising).
  The series must have a value ON the signal close, else NO_DATA with the reason (never yesterday's value as today's).

  Banks (DH-3b, G181, Jay's delegated choice of 16 Dec 2026): a bank in Financial Services follows the map's
  bank_sub_map by its NSE basic industry (engine/config/universe/nifty500.csv, NF-3 classification): Public Sector
  Bank -> Nifty PSU Bank, Private Sector Bank -> Nifty Private Bank, any other bank sub-class -> Nifty Bank. A bank
  with no sub-class, or whose bank index has no usable value on the signal close, keeps the Financial Services view
  and its basis line says why. Every other row is unchanged.

The settings are registered here before any use (D85) and never tuned after.
"""
from __future__ import annotations

import csv
import json
import math
import statistics
from pathlib import Path

MAP_FILE = Path(__file__).resolve().parents[1] / "config" / "sector_index_map.json"
UNIVERSE_FILE = Path(__file__).resolve().parents[1] / "config" / "universe" / "nifty500.csv"
SETTINGS = {"ma": 50, "slope_sessions": 20, "proxy_min_members": 3}
STATES = ("UP", "FLAT", "FALLING", "SHORT_HISTORY", "NO_DATA")
TAG = "against"
RULE = ("Sector against (G166, Jay's addition S16, D85): a BUY whose sector index closed below its 50-session "
        "average while that average is lower than 20 sessions earlier is tagged 'sector against' (sector_trend.tag). "
        "The index is the NSE sectoral price index mapped to the stock's NSE industry (engine/config/"
        "sector_index_map.json); a bank follows its NSE sub-class (Public Sector Bank -> Nifty PSU Bank, Private "
        "Sector Bank -> Nifty Private Bank, another bank sub-class -> Nifty Bank; no sub-class -> the Financial "
        "Services view, and the basis line says why); an industry without an index uses the average daily return of its member stocks, "
        "labelled PROXY. No value on the signal close or fewer than 70 sessions -> no tag, and the case-against "
        "check is listed as not checked with the reason. A stock with the tag is not a BUY "
        "(D196: not good enough); a quantity effect can come only through the S17 setup grade, on paper first.")


def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


def trend_detail(closes: list, ma: int | None = None, slope_sessions: int | None = None) -> dict:
    """-> {state, close, average, average_prev, sessions}; numbers None on SHORT_HISTORY."""
    ma = int(ma or SETTINGS["ma"])
    k = int(slope_sessions or SETTINGS["slope_sessions"])
    c = [float(x) for x in closes or [] if _num(x) is not None]
    n = len(c)
    if n < ma + k:
        return {"state": "SHORT_HISTORY", "close": None, "average": None, "average_prev": None, "sessions": n}
    # AR-E19 (Check 2, D120 (3) (9)): the numbers are rounded FIRST and the state is decided on the rounded numbers
    # that are published, through the one helper the validator also uses - so its re-derivation can never disagree.
    last, avg, prev = rounded(c[-1]), rounded(sum(c[-ma:]) / ma), rounded(sum(c[-ma - k:-k]) / ma)
    return {"state": state_of(last, avg, prev), "close": last, "average": avg, "average_prev": prev, "sessions": n}


def rounded(x: float) -> float:
    """AR-E19: the published precision of close / average / average_prev (2 decimals)."""
    return round(float(x), 2)


def state_of(close: float, average: float, average_prev: float) -> str:
    """AR-E19 (Check 2): the ONE trend-state rule, on the published (2-decimal) numbers; used by trend_detail and by
    the validator (validate_latest_json._check_sector_trend). FALLING = close < average < average_prev, UP = the
    mirror, FLAT = anything else (D120 (3)). Rounding an already-rounded number changes nothing."""
    c, a, p = rounded(close), rounded(average), rounded(average_prev)
    if c < a < p:
        return "FALLING"
    if c > a > p:
        return "UP"
    return "FLAT"


def sector_trend(closes: list, ma: int | None = None, slope_sessions: int | None = None) -> str:
    return trend_detail(closes, ma, slope_sessions)["state"]


# ---------------------------------------------------------------- the map
def load_map(path=None) -> dict:
    """Read and check engine/config/sector_index_map.json. Raises ValueError on a broken file."""
    m = json.loads(Path(path or MAP_FILE).read_text(encoding="utf-8"))
    if not isinstance(m, dict) or m.get("schema") != "sector-index-map-1.0" or not isinstance(m.get("map"), dict):
        raise ValueError("sector_index_map.json: schema sector-index-map-1.0 with a 'map' object expected")
    for k, v in m["map"].items():
        if not isinstance(v, dict) or not v.get("basis") or not (v.get("index") is None or
                                                                 (isinstance(v["index"], str) and v["index"].strip())):
            raise ValueError(f"sector_index_map.json: row {k!r} needs a basis line and an index name or null")
    if "bank_sub_map" in m:
        _bank_rows(m["bank_sub_map"])
    return m


def _bank_rows(b) -> tuple[str, dict, dict, str]:
    """-> (sector, {sub-class: row}, other-bank row, no-sub-class basis) of bank_sub_map. Raises ValueError."""
    ok = lambda r: isinstance(r, dict) and r.get("basis") and isinstance(r.get("index"), str) and r["index"].strip()
    if not isinstance(b, dict) or not b.get("sector") or not isinstance(b.get("rows"), dict) \
            or not all(ok(r) for r in b["rows"].values()) or not ok(b.get("other_bank")) \
            or not (b.get("no_sub_class") or {}).get("basis"):
        raise ValueError("sector_index_map.json: bank_sub_map needs sector, rows {sub-class: {index, basis}}, "
                         "other_bank {index, basis} and no_sub_class {basis}")
    return b["sector"], b["rows"], b["other_bank"], b["no_sub_class"]["basis"]


def bank_index_names(m: dict) -> list[str]:
    """The index names of bank_sub_map (DH-3b), in the file's order; [] when the map has none."""
    if "bank_sub_map" not in m:
        return []
    _, rows, other, _ = _bank_rows(m["bank_sub_map"])
    out = []
    for r in list(rows.values()) + [other]:
        if r["index"] not in out:
            out.append(r["index"])
    return out


def bank_sub_classes(path=None, symbols=None) -> tuple[dict, str | None]:
    """DH-3b (G181): {symbol: NSE basic industry or None} for every bank of the universe classification file
    (engine/config/universe/nifty500.csv: financial_type 'bank' or industry 'Banks'); None = a bank whose sub-class
    the file does not give. symbols limits the result. Never raises: -> ({}, error) when the file cannot be read; a
    file without the classification columns (the SYNTHETIC universe) -> ({}, None)."""
    try:
        out = {}
        with open(Path(path or UNIVERSE_FILE), encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                sym = (r.get("symbol") or "").strip().upper()
                if not sym or (symbols is not None and sym not in symbols):
                    continue
                if (r.get("financial_type") or "").strip() == "bank" or (r.get("industry") or "").strip() == "Banks":
                    out[sym] = (r.get("basic_industry") or "").strip() or None
        return out, None
    except Exception as e:  # noqa: BLE001 - display only; the caller keeps today's mapping
        return {}, f"{type(e).__name__}: {str(e)[:200]}"


def index_names(m: dict) -> list[str]:
    """The distinct sectoral index names of the map, in the map's order, then the bank sub-map's (DH-3b) - the list
    the evening market-data job fetches (backfill.load_sector_indices)."""
    out = []
    for v in (m.get("map") or {}).values():
        n = (v or {}).get("index")
        if n and n not in out:
            out.append(n)
    for n in bank_index_names(m):
        if n not in out:
            out.append(n)
    return out


# ---------------------------------------------------------------- the PROXY series
def _clean_from(closes: dict, prev: str, day: str, breaks: list[str]) -> str | None:
    """The day a member's return up to `day` starts from: `prev`, or its first close on or after the last break date in
    between; None when that is `day` itself (no return yet)."""
    last = max((x for x in breaks if prev < x <= day), default=None)
    if last is None:
        return prev
    first = min(d for d in closes if d >= last)
    return first if first < day else None


def proxy_levels(member_bars: dict, asof: str, min_members: int | None = None,
                 breaks: dict | None = None) -> list[tuple[str, float]]:
    """Chained average daily return of the members (an equal-weight index; audit 02-2): level 100 on the first date where
    at least `min_members` have a close, then level x (1 + average of the close-to-close returns, between consecutive
    dates of the union, of the members with a close on both - the same members at both ends of every step).
    A day with fewer than `min_members` returns gets NO point (audit #3 A7: the level of the day before stood there as if it
    were today's, so one member with a price could make a sector FALLING); the next step then starts from the last day with
    enough members. breaks = {symbol: dates} (prices.break_dates; audit #3 A6): a step of a member over such a date is left
    out, because the unadjusted jump is no return. When such a date leaves a small sector without enough returns (audit #4
    A11), the next step starts from the day before it, so the others' return of that day is not lost; the member with the
    jump counts from its first close after it. Bars after `asof` are never read."""
    need = int(min_members or SETTINGS["proxy_min_members"])
    series = {}
    for s, bars in (member_bars or {}).items():
        d = {b["date"]: b["close"] for b in bars or [] if isinstance(b, dict) and str(b.get("date") or "") <= asof
             and _num(b.get("close")) is not None and b["close"] > 0}
        if d:
            series[s] = d
    cut = {s: sorted(str(x) for x in (breaks or {}).get(s) or []) for s in series}
    dates = sorted({x for d in series.values() for x in d})
    out, level, prev = [], None, None
    for day in dates:
        have = [s for s, d in series.items() if day in d]
        if level is None:
            if len(have) >= need:
                level = 100.0
                out.append((day, level))
            prev = day
            continue
        both = [s for s in have if prev in series[s]]
        base = {s: _clean_from(series[s], prev, day, cut[s]) for s in both}
        rets = [series[s][day] / series[s][base[s]] - 1.0 for s in both if base[s]]
        if len(rets) >= need:
            level = level * (1.0 + statistics.fmean(rets))
            out.append((day, round(level, 6)))
        if len(have) >= need and (len(rets) >= need or len(both) < need):      # else only a break is missing: wait
            prev = day
    return out


# ---------------------------------------------------------------- per sector
def _view(kind, index, basis, source, closes_by_date: list[tuple[str, float]], asof, members=None) -> dict:
    v = {"state": "NO_DATA", "kind": kind, "index": index, "basis": basis, "members": members, "close": None,
         "average": None, "average_prev": None, "sessions": 0, "date": None, "source": source, "reason": None}
    pts = [(d, c) for d, c in closes_by_date if d <= asof and _num(c) is not None]
    what = index or "the member-stock average"
    if not pts:
        v["reason"] = (f"no {what} values in the store yet (the sectoral indices are back-filled by the evening "
                       "market-data job)" if kind == "INDEX" else f"no member-stock values for {what}")
        return v
    if pts[-1][0] != asof:
        v["reason"] = (f"the {what} series ends {pts[-1][0]}, before the signal close {asof} (a failed evening fetch "
                       "keeps the earlier values; the trend is not read from them)")
        return v
    d = trend_detail([c for _, c in pts])
    v.update(d)
    v["date"] = asof
    if d["state"] == "SHORT_HISTORY":
        need = SETTINGS["ma"] + SETTINGS["slope_sessions"]
        v["reason"] = f"short history ({d['sessions']} of {need} sessions needed for the {SETTINGS['ma']}-session " \
                      f"average and its {SETTINGS['slope_sessions']}-session slope)"
    return v


def build(index_bars: dict, members_by_sector: dict, member_bars: dict, asof: str, m: dict | None = None,
          source: str = "market-data store index/ (NSE official MCP get_index_history, price index)",
          banks: dict | None = None, breaks: dict | None = None) -> dict:
    """-> {asof, settings, sectors: {sector: view}} for every sector of members_by_sector. index_bars = {index name:
    [bars]}; member_bars = {symbol: adjusted bars} (only read for PROXY sectors). banks = bank_sub_classes() of the
    run (DH-3b): adds groups / symbol_group for the banks (a fault there -> bank_error, the banks keep the sector's
    view); None -> today's mapping for every row. breaks = {symbol: dates} for the PROXY members (proxy_levels)."""
    m = m if m is not None else load_map()
    rows = m.get("map") or {}
    out = {}
    for sector in sorted(members_by_sector):
        row = rows.get(sector)
        name = (row or {}).get("index")
        if name:
            pts = [(b["date"], b.get("close")) for b in index_bars.get(name) or [] if isinstance(b, dict) and b.get("date")]
            out[sector] = _view("INDEX", name, row.get("basis"), source, pts, asof)
            continue
        basis = (row or {}).get("basis") or ("industry not in engine/config/sector_index_map.json: treated as having "
                                             "no sectoral index")
        syms = [s for s in members_by_sector.get(sector) or [] if s in member_bars]
        need = SETTINGS["proxy_min_members"]
        src = (f"PROXY: average daily return of the industry's member stocks (market-data store, split/bonus "
               f"adjusted) - no NSE sectoral index for {sector}")
        if len(syms) < need:
            v = _view("PROXY", None, basis, src, [], asof, members=len(syms))
            v["reason"] = f"{len(syms)} member stock(s) in the store, {need} needed for a PROXY trend"
            out[sector] = v
            continue
        lv = proxy_levels({s: member_bars[s] for s in syms}, asof, need, breaks)
        out[sector] = _view("PROXY", None, basis, src, lv, asof, members=len(syms))
    res = {"asof": asof, "settings": dict(SETTINGS), "sectors": out}
    if banks:
        try:
            _bank_groups(res, index_bars, members_by_sector, banks, asof, m, source)
        except Exception as e:  # noqa: BLE001 - display only: the banks keep the Financial Services view
            res.pop("groups", None)
            res.pop("symbol_group", None)
            res["bank_error"] = f"{type(e).__name__}: {str(e)[:200]}"
    return res


def _bank_groups(res, index_bars, members_by_sector, banks, asof, m, source) -> None:
    """DH-3b (G181): res['groups'] = {group key: view}, res['symbol_group'] = {symbol: group key} for the banks of
    the sub-map's sector. A bank index without a usable trend on the signal close (NO_DATA / SHORT_HISTORY) -> the
    bank keeps the sector's view, its basis line naming the index and why."""
    if "bank_sub_map" not in m:
        return
    sector, rows, other, no_sub = _bank_rows(m["bank_sub_map"])
    base = res["sectors"].get(sector)
    if not isinstance(base, dict):
        return
    groups, sg = {}, {}
    for sym in members_by_sector.get(sector) or []:
        if sym not in banks:
            continue
        sub = banks[sym]
        key = f"{sector} / {sub or 'bank, sub-class not known'}"
        if key not in groups:
            if not sub:
                v = dict(base, basis=f"{base.get('basis') or ''} {no_sub}".strip())
            else:
                row = rows.get(sub) or other
                name = row["index"]
                if name not in index_bars:                     # the caller could not read it (a fault, not "empty")
                    why = f"{name} was not read from the store in this run"
                    v = {"state": "NO_DATA", "reason": why}
                else:
                    pts = [(b["date"], b.get("close")) for b in index_bars.get(name) or [] if isinstance(b, dict)
                           and b.get("date")]
                    v = _view("INDEX", name, f"NSE basic industry '{sub}': {row['basis']}", source, pts, asof)
                if v["state"] in ("NO_DATA", "SHORT_HISTORY"):
                    v = dict(base, basis=(f"{base.get('basis') or ''} NSE basic industry '{sub}' maps to {name}, "
                                          f"which gives no trend today ({v.get('reason')}): judged by the "
                                          f"{sector} index meanwhile.").strip())
            groups[key] = v
        sg[sym] = key
    res["groups"], res["symbol_group"] = groups, sg


def row_view(sector, trends: dict | None, symbol=None) -> dict | None:
    """The BUY row's sector_trend field: the sector's view (for a bank of the sub-map, given its symbol, its bank
    group's view - DH-3b) plus tag 'against' when FALLING, else tag None. None when the trends were not computed in
    this run or the row has no sector."""
    if not trends or not sector:
        return None
    v = (trends.get("sectors") or {}).get(sector)
    key = (trends.get("symbol_group") or {}).get(symbol) if symbol else None
    if key and isinstance((trends.get("groups") or {}).get(key), dict):
        v = trends["groups"][key]
    if not isinstance(v, dict):
        return None
    out = {k: v.get(k) for k in ("state", "kind", "index", "basis", "members", "close", "average", "average_prev",
                                 "sessions", "date", "source", "reason")}
    out["tag"] = TAG if v.get("state") == "FALLING" else None
    return out


def gap_pct(close, average):
    """The close's distance to its average in % (negative when below), 2 decimals - the case-against number."""
    c, a = _num(close), _num(average)
    return round((c / a - 1.0) * 100.0, 2) if c is not None and a else None
