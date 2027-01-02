"""RN-2 (G054, 6.12 circuit-hit list, R8 / PLAN-C2-1): share of days at a price band, information only.

The NSE MCP bhavcopy reply was checked on 16 Dec 2026 (~19:15 IST, get_stock_history INFY, 16 Nov - 15 Dec 2026):
its fields are symbol, series, ltp, open, high, low, close, prevClose, volume, totalTradedValue, ch52WeekHigh,
ch52WeekLow, mktType, deliveryQty, date - no price-band field. So the list is PROXY unless a bar carries a band.
Bars below are hand-made (never market data)."""
from __future__ import annotations

from research import circuit_hits as ch


def _bar(d, prev, close, high=None, low=None, **kw):
    return {"date": d, "prev_close": prev, "close": close, "high": high if high is not None else close,
            "low": low if low is not None else close, **kw}


def test_hit_share_known_answer():
    bars = [
        _bar("2026-01-01", 100.0, 100.0, 101.0, 99.0),
        _bar("2026-01-02", 100.0, 105.0, 105.0, 101.0),      # +5% closed at the high -> upper hit
        _bar("2026-01-05", 105.0, 94.5, 104.0, 94.5),        # -10% closed at the low -> lower hit
        _bar("2026-01-06", 94.5, 97.0, 98.0, 95.0),          # ordinary day
        _bar("2026-01-07", 97.0, 100.0, 100.0, 96.0),        # +3.09% at the high: no band matches -> not a hit
    ]
    r = ch.circuit_hit_share(bars, None, tick=0.05)
    assert r["status"] == "ok" and r["mode"] == "PROXY"
    assert r["sessions"] == 5 and r["upper_hits"] == 1 and r["lower_hits"] == 1 and r["hits"] == 2
    assert abs(r["share"] - 0.4) < 1e-12
    assert [h["date"] for h in r["hit_days"]] == ["2026-01-02", "2026-01-05"]


def test_no_band_source_is_proxy_labelled():
    bars = [_bar("2026-01-01", 100.0, 102.0, 102.0, 100.0)]          # +2% at the high
    r = ch.circuit_hit_share(bars, None, tick=0.05)
    assert r["mode"] == "PROXY" and "PROXY" in r["label"] and "information only" in r["label"]
    assert r["hits"] == 1
    # a bar with its own band field is EXACT: only that band counts (a 2% close-at-high on a 20% band is not a hit)
    ex = [_bar("2026-01-01", 100.0, 102.0, 102.0, 100.0, price_band_pct=20.0),
          _bar("2026-01-02", 102.0, 122.4, 122.4, 103.0, price_band_pct=20.0)]
    r2 = ch.circuit_hit_share(ex, None, tick=0.05)
    assert r2["mode"] == "EXACT" and r2["hits"] == 1 and r2["hit_days"][0]["date"] == "2026-01-02"


def test_window_is_the_last_six_months_and_short_input_is_missing():
    assert ch.circuit_hit_share([], None)["status"] == "MISSING"
    bars = [_bar(f"2026-{m:02d}-01", 100.0, 105.0, 105.0, 100.0) for m in range(1, 13)]   # every bar a hit
    bars += [_bar("2026-12-15", 105.0, 106.0, 107.0, 104.0)]
    r = ch.circuit_hit_share(bars, None, sessions=3, tick=0.05)
    assert r["sessions"] == 3 and r["hits"] == 2 and r["from"] == "2026-11-01"


def test_without_a_tick_the_step_of_the_stock_s_own_prices_counts():
    # last audit 1 (LA05-10): no tick given = the step in which the stored prices of the days around it move; too few prices = one paisa
    one = lambda c: ch.circuit_hit_share([_bar("2026-01-01", 1000.0, c, c, 1000.0)], None)  # noqa: E731
    assert one(1050.01)["hits"] == 1 and one(1050.01)["tolerance"]["kind"] == "price_step" and one(1050.3)["hits"] == 0
    days = [_bar(f"2026-01-{i:02d}", 1000.0, 1000.0 + 0.1 * i, 1003.0, 999.9) for i in range(1, 13)]          # moves in steps of 10 paise
    at = lambda c: ch.circuit_hit_share(days + [_bar("2026-01-20", 1000.4, c, c, 1000.0)], None)["hits"]  # noqa: E731
    assert at(1050.4) == 1 and at(1050.6) == 0                                                            # 1,000.40 + 5% = 1,050.42


def test_exact_mode_counts_only_days_with_a_band():
    """03-11: 2 hits on the only 2 days with a known band is 100%, not 2 of 10."""
    bars = [_bar(f"2026-01-{i:02d}", 100.0, 105.0, 105.0, 100.0) for i in range(1, 11)]
    r = ch.circuit_hit_share(bars, {"2026-01-01": 5, "2026-01-02": 5}, tick=0.05)
    assert (r["mode"], r["sessions"], r["not_judged"], r["hits"], r["share"]) == ("EXACT", 2, 8, 2, 1.0)
    assert ch.circuit_hit_share(bars, {"2025-01-01": 5}, tick=0.05)["status"] == "MISSING"
