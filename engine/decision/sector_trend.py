"""Sector trend (plan item DH-3; gap G166; Jay's addition S16, register D85). Stdlib only, pure.

Before a BUY, look at the trend of the stock's sector: a FALLING sector marks the pick "sector against". DISPLAY ONLY
(D85): the tag never blocks, sizes or reorders a BUY - the quantity effect comes only through S17's setup grade
(DH-4), on paper first.

  sector_trend(closes, ma=50, slope_sessions=20) -> UP | FLAT | FALLING | SHORT_HISTORY
    FALLING = the last close is below its 50-session average AND that average is below its own value 20 sessions
              earlier (the spec's rule). UP = the mirror (close above a rising average). FLAT = anything else (for
              example a dip below a still-rising average). SHORT_HISTORY = fewer than ma + slope_sessions closes.
  The sector's series: the NSE sectoral PRICE index of engine/config/sector_index_map.json from the store's index/
  folder (the evening market-data job fetches it through NSE MCP get_index_history), or - for an industry without an
  index - a PROXY: the chained median daily return of the industry's member stocks (store, split/bonus adjusted).
  The series must have a value ON the signal close, else NO_DATA with the reason (never yesterday's value as today's).

The settings are registered here before any use (D85) and never tuned after.
"""
from __future__ import annotations

import json
import math
import statistics
from pathlib import Path

MAP_FILE = Path(__file__).resolve().parents[1] / "config" / "sector_index_map.json"
SETTINGS = {"ma": 50, "slope_sessions": 20, "proxy_min_members": 3}
STATES = ("UP", "FLAT", "FALLING", "SHORT_HISTORY", "NO_DATA")
TAG = "against"
RULE = ("Sector against (G166, Jay's addition S16, D85): a BUY whose sector index closed below its 50-session "
        "average while that average is lower than 20 sessions earlier is tagged 'sector against' (sector_trend.tag). "
        "The index is the NSE sectoral price index mapped to the stock's NSE industry (engine/config/"
        "sector_index_map.json); an industry without one uses the median daily return of its member stocks, "
        "labelled PROXY. No value on the signal close or fewer than 70 sessions -> no tag, and the case-against "
        "check is listed as not checked with the reason. Display only: the tag never blocks, sizes or changes a "
        "BUY; a quantity effect can come only through the S17 setup grade, on paper first.")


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
    avg = sum(c[-ma:]) / ma
    prev = sum(c[-ma - k:-k]) / ma
    last = c[-1]
    if last < avg < prev:
        state = "FALLING"
    elif last > avg > prev:
        state = "UP"
    else:
        state = "FLAT"
    return {"state": state, "close": round(last, 2), "average": round(avg, 2), "average_prev": round(prev, 2),
            "sessions": n}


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
    return m


def index_names(m: dict) -> list[str]:
    """The distinct sectoral index names of the map, in the map's order."""
    out = []
    for v in (m.get("map") or {}).values():
        n = (v or {}).get("index")
        if n and n not in out:
            out.append(n)
    return out


# ---------------------------------------------------------------- the PROXY series
def proxy_levels(member_bars: dict, asof: str, min_members: int | None = None) -> list[tuple[str, float]]:
    """Chained median daily return of the members: level 100 on the first date where at least `min_members` have a
    close, then level x (1 + median of the members' close-to-close returns between consecutive dates of the union).
    A step with fewer than `min_members` returns keeps the level (no guess). Bars after `asof` are never read."""
    need = int(min_members or SETTINGS["proxy_min_members"])
    series = {}
    for s, bars in (member_bars or {}).items():
        d = {b["date"]: b["close"] for b in bars or [] if isinstance(b, dict) and str(b.get("date") or "") <= asof
             and _num(b.get("close")) is not None and b["close"] > 0}
        if d:
            series[s] = d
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
        rets = [series[s][day] / series[s][prev] - 1.0 for s in have if prev in series[s]]
        if len(rets) >= need:
            level = level * (1.0 + statistics.median(rets))
        out.append((day, round(level, 6)))
        prev = day
    return out


# ---------------------------------------------------------------- per sector
def _view(kind, index, basis, source, closes_by_date: list[tuple[str, float]], asof, members=None) -> dict:
    v = {"state": "NO_DATA", "kind": kind, "index": index, "basis": basis, "members": members, "close": None,
         "average": None, "average_prev": None, "sessions": 0, "date": None, "source": source, "reason": None}
    pts = [(d, c) for d, c in closes_by_date if d <= asof and _num(c) is not None]
    what = index or "the member-stock median"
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
          source: str = "market-data store index/ (NSE official MCP get_index_history, price index)") -> dict:
    """-> {asof, settings, sectors: {sector: view}} for every sector of members_by_sector. index_bars = {index name:
    [bars]}; member_bars = {symbol: adjusted bars} (only read for PROXY sectors)."""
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
        src = (f"PROXY: median daily return of the industry's member stocks (market-data store, split/bonus "
               f"adjusted) - no NSE sectoral index for {sector}")
        if len(syms) < need:
            v = _view("PROXY", None, basis, src, [], asof, members=len(syms))
            v["reason"] = f"{len(syms)} member stock(s) in the store, {need} needed for a PROXY trend"
            out[sector] = v
            continue
        lv = proxy_levels({s: member_bars[s] for s in syms}, asof, need)
        out[sector] = _view("PROXY", None, basis, src, lv, asof, members=len(syms))
    return {"asof": asof, "settings": dict(SETTINGS), "sectors": out}


def row_view(sector, trends: dict | None) -> dict | None:
    """The BUY row's sector_trend field: the sector's view plus tag 'against' when FALLING, else tag None.
    None when the trends were not computed in this run or the row has no sector."""
    if not trends or not sector:
        return None
    v = (trends.get("sectors") or {}).get(sector)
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
