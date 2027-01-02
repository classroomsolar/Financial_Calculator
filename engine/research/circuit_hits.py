"""RN-2 (G054): the 6.12 circuit-hit list - share of days a stock closed locked at a price band (information only;
R8 / PLAN-C2-1 wait for Jay; the NSE 2026 momentum eligibility drops non-F&O stocks hitting a circuit on 20% or more
of days, RESEARCH_UPGRADE_SPEC 13.2).

Source check (RN-2 build session, 16 Dec 2026 ~19:15 IST): the NSE official MCP bhavcopy reply
(get_stock_history, INFY, 16 Nov - 15 Dec 2026) has the fields symbol, series, ltp, open, high, low, close,
prevClose, volume, totalTradedValue, ch52WeekHigh, ch52WeekLow, mktType, deliveryQty, date - NO price-band field,
and the market-data store keeps only date, series, OHLC, prev_close, volume, traded_value. So the list is a PROXY:

  PROXY day (Step 12 rule, Gaps 18.7 G054): close equals high (upper) or close equals low (lower) AND the move from
  prev_close equals one band (2 / 5 / 10 / 20%) within one price tick.
  EXACT day: a bar that carries its own band (`price_band_pct`, or the `bands` map {date: pct}) - only that band.

Tick: NSE tick sizes are price-dependent and revised by circular (e.g. CMTR67133), and the store has no tick column,
so no tick is typed here. The caller may pass `tick` (rupees); without one it is read off the stock itself (price_step): the
largest step in which every stored price of the days around that day moves. LA05-10: the earlier tolerance of 0.05% of the
price was up to nine ticks wide and counted ordinary days as circuits.
"""
from __future__ import annotations

import math

BANDS_PCT = (2.0, 5.0, 10.0, 20.0)
SESSIONS_6M = 126
STEPS_PAISE = (500, 100, 50, 10, 5, 1)      # steps looked for, largest first
STEP_SPAN, STEP_MIN_PRICES = 10, 20         # bars before and after the day; fewer prices than this prove no step: one paisa
LABEL_PROXY = ("PROXY (no NSE price-band field in the store or the NSE MCP reply): close at the high / low on a move "
               "equal to a 2/5/10/20% band within one tick - information only")
LABEL_EXACT = "EXACT (the bar's own price band) - information only"


def _num(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


def price_step(rows: list[dict], i: int) -> float:
    """The step (rupees) in which the stored prices of rows[i - STEP_SPAN .. i + STEP_SPAN] move; one paisa when they are too few."""
    ps = [round(100 * _num(b.get(k))) for b in rows[max(0, i - STEP_SPAN):i + STEP_SPAN + 1] for k in ("open", "high", "low", "close")
          if _num(b.get(k)) is not None]
    return next(s for s in STEPS_PAISE if s == 1 or (len(ps) >= STEP_MIN_PRICES and all(p % s == 0 for p in ps))) / 100


def _is_hit(prev, close, high, low, bands, tol):
    for b in bands:
        if abs(close - prev * (1 + b / 100.0)) <= tol + 1e-9 and abs(close - high) <= 1e-9:
            return "upper", b
        if abs(close - prev * (1 - b / 100.0)) <= tol + 1e-9 and abs(close - low) <= 1e-9:
            return "lower", b
    return None, None


def circuit_hit_share(bars: list[dict], bands: dict | None, *, sessions: int = SESSIONS_6M,
                      tick: float | None = None) -> dict:
    """bars: [{date, high, low, close, prev_close[, price_band_pct]}] (raw bars, any order); bands: {date: band
    pct} from a price-band source, or None. The last `sessions` bars with a prev_close are judged.
    -> {status, mode PROXY | EXACT, sessions, not_judged, hits, upper_hits, lower_hits, share, from, to, hit_days,
    tolerance, label}; status MISSING when no bar can be judged (never a guessed zero). EXACT mode: a day without its
    band is not judged - left out of sessions and the share, counted in not_judged (03-11)."""
    rows = sorted((b for b in bars or [] if isinstance(b, dict) and b.get("date")), key=lambda b: b["date"])
    rows = [b for b in rows if all(_num(b.get(k)) is not None for k in ("prev_close", "close", "high", "low"))
            and _num(b["prev_close"]) > 0]
    rows = rows[-int(sessions):]
    if not rows:
        return {"status": "MISSING", "reason": "no bar with prev_close, high, low and close", "mode": None,
                "sessions": 0, "hits": None, "share": None}
    bands = bands or {}
    exact = bool(bands) or any(_num(b.get("price_band_pct")) is not None for b in rows)
    hits, up, dn, n = [], 0, 0, 0
    for i, b in enumerate(rows):
        prev, close, high, low = (float(b[k]) for k in ("prev_close", "close", "high", "low"))
        tol = float(tick) if tick is not None else price_step(rows, i)
        if exact:
            own = _num(bands.get(b["date"])) if b["date"] in bands else _num(b.get("price_band_pct"))
            if own is None:
                continue
            use = (own,)
        else:
            use = BANDS_PCT
        n += 1
        side, band = _is_hit(prev, close, high, low, use, tol)
        if side:
            hits.append({"date": b["date"], "side": side, "band_pct": band})
            up += side == "upper"
            dn += side == "lower"
    if not n:
        return {"status": "MISSING", "reason": "no bar with its price band in the window", "mode": "EXACT",
                "sessions": 0, "hits": None, "share": None}
    return {"status": "ok", "mode": "EXACT" if exact else "PROXY", "sessions": n, "not_judged": len(rows) - n,
            "hits": len(hits),
            "upper_hits": up, "lower_hits": dn, "share": len(hits) / n, "from": rows[0]["date"],
            "to": rows[-1]["date"], "hit_days": hits,
            "tolerance": {"kind": "tick", "inr": float(tick)} if tick is not None else
            {"kind": "price_step", "note": "the step in which the stock's own stored prices move around that day (NSE's tick is not in the store)"},
            "label": LABEL_EXACT if exact else LABEL_PROXY}


def hit_list(bars_by_symbol: dict, asof: str, *, sessions: int = SESSIONS_6M, top: int = 50) -> dict:
    """The 6.12 list over a universe: each symbol's share on bars dated on or before `asof` (no look-ahead),
    sorted by share (highest first), only symbols with at least one hit. Information only."""
    rows, missing = [], []
    for sym in sorted(bars_by_symbol):
        r = circuit_hit_share([b for b in bars_by_symbol[sym] or [] if str(b.get("date") or "") <= asof], None,
                              sessions=sessions)
        if r["status"] != "ok":
            missing.append(sym)
        elif r["hits"]:
            rows.append({"symbol": sym, "share": round(r["share"], 6), "hits": r["hits"],
                         "upper_hits": r["upper_hits"], "lower_hits": r["lower_hits"], "sessions": r["sessions"],
                         "mode": r["mode"]})
    rows.sort(key=lambda x: (-x["share"], x["symbol"]))
    modes = sorted({x["mode"] for x in rows})
    return {"asof": asof, "sessions": sessions, "symbols_judged": len(bars_by_symbol) - len(missing),
            "symbols_missing": missing, "symbols_with_hits": len(rows), "rows": rows[:top],
            "mode": "EXACT" if modes == ["EXACT"] else "PROXY", "label": LABEL_PROXY if modes != ["EXACT"] else LABEL_EXACT,
            "research_only": True}
