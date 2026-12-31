"""Audit 1, step 11 (31 Dec 2026), the part on main: P6-2, a merger of shares (10 old = 1 new) was adjusted by nothing and flagged by
nothing, because trading stops for some days and NSE sets a new previous close. The bars are NSE's own, as stored in branch
market-data-all on 30 Dec 2026; rows marked "made up" are not. No network."""
from __future__ import annotations

import json

import pytest

from decision import prices
from universe import backfill, ca_overrides, store

# symbol: [(date, series, open, close, NSE's previous close), ...] around the date
REAL = {
    "CCAVENUE": [("2026-10-09", "EQ", 15.05, 14.9, 15.02), ("2026-10-12", "EQ", 14.91, 13.83, 14.9),
                 ("2026-10-19", "EQ", 135.65, 130.05, 138.3), ("2026-10-21", "EQ", 128.5, 123.66, 130.05)],
    "MITTAL": [("2026-12-11", "EQ", 0.85, 0.87, 0.82), ("2026-12-14", "EQ", 0.89, 0.89, 0.87),
               ("2026-12-28", "EQ", 9.41, 8.87, 8.9), ("2026-12-29", "EQ", 8.87, 8.89, 8.87)],
    "VERTOZ": [("2025-06-23", "BE", 9.33, 9.36, 9.53), ("2025-06-24", "BE", 9.36, 9.17, 9.36),
               ("2025-07-11", "BE", 96.28, 87.11, 9.81), ("2025-07-14", "EQ", 81.82, 79.96, 87.11)],
    "SHEKHAWATI": [("2024-08-26", "BE", 9.06, 9.0, 8.89), ("2024-08-27", "BE", 8.82, 8.82, 9.0),
                   ("2024-09-10", "BE", 86.43, 86.43, 2.1), ("2024-09-11", "BE", 84.7, 84.7, 86.43)],
    "KAUSHALYA": [("2024-01-10", "BE", 9.7, 9.7, 9.55), ("2024-01-11", "BE", 9.85, 9.85, 9.7),
                  ("2024-02-06", "BE", 965.5, 988.3, 985.0), ("2024-02-07", "BE", 1008.05, 1008.05, 988.3)]}
LISTED = {"VERTOZ": [{"exDate": "2025-06-25", "actionType": "OTHER", "adjustmentFactor": 1.0,
                      "purpose": "Consolidation Of Equity Shares From Re 1 Per Share To Rs 10 Per Share"}]}


def bars(rows):
    return [{"date": d, "series": s, "open": o, "high": max(o, c), "low": min(o, c), "close": c, "prev_close": p, "volume": 1000.0,
             "traded_value": 1000.0 * c} for d, s, o, c, p in rows]


def adjusted(tmp_path, sym, raw, actions=(), **entry):
    e = dict(entry)
    backfill._adjusted(tmp_path, sym, raw, [dict(a) for a in actions], e, {"checked_from": raw[0]["date"], "checked_to": raw[-1]["date"]},
                       raw[-1]["date"])
    return e, store.read_bars(store.adj_path(tmp_path, sym))


def dates(e):
    return [f.split()[1] for f in e["flags"] if f.startswith("UNEXPLAINED_MOVE")]


@pytest.mark.parametrize("sym", REAL)
def test_a_merger_of_shares_is_flagged_until_a_row_is_reviewed(tmp_path, monkeypatch, sym):
    raw, day = bars(REAL[sym]), REAL[sym][2][0]
    monkeypatch.setattr(ca_overrides, "load", lambda *a, **k: {"accepted": {}, "rejected": [], "cost_splits": {}})
    monkeypatch.setattr(backfill, "_OVERRIDES", None)
    e, _ = adjusted(tmp_path, sym, raw, LISTED.get(sym, ()))
    assert dates(e) == [day] == prices.unexplained_dates(e) and day in prices.break_dates(e)       # no rank, no Buy, no stop-loss Sell over it


@pytest.mark.parametrize("sym", REAL)
def test_the_reviewed_row_makes_the_series_whole(tmp_path, monkeypatch, sym):
    monkeypatch.setattr(backfill, "_OVERRIDES", None)
    raw = bars(REAL[sym])
    e, adj = adjusted(tmp_path, sym, raw, LISTED.get(sym, ()))
    f = 100.0 if sym == "KAUSHALYA" else 10.0
    assert e["corporate_actions"]["status"] == "ok" and dates(e) == []
    assert [b["adj_factor"] for b in adj] == [f, f, 1.0, 1.0]
    assert adj[1]["close"] == pytest.approx(raw[1]["close"] * f) and adj[1]["volume"] == pytest.approx(1000 / f)
    assert 0.8 < adj[2]["open"] / adj[1]["close"] < 1.2


def test_a_wrong_factor_is_still_flagged(tmp_path, monkeypatch):
    row = {**next(r for r in ca_overrides.load()["accepted"]["MITTAL"]), "factor": 5.0}                          # made up
    monkeypatch.setattr(backfill, "_OVERRIDES", {"accepted": {"MITTAL": [row]}})
    e, _ = adjusted(tmp_path, "MITTAL", bars(REAL["MITTAL"]))
    assert dates(e) == ["2026-12-28"]


# ---------------------------------------------------------------- what must not be flagged
def test_a_split_inside_a_stop_of_trading_is_explained_by_its_factor(tmp_path):
    """DRCSYSTEMS 2022 (real): split 10 to 1 with ex-date 16 Mar, no trade from 14 to 21 Mar, NSE's previous close already divided."""
    raw = bars([("2022-03-07", "BE", 366.0, 366.0, 385.0), ("2022-03-14", "BE", 365.95, 381.3, 366.0),
                ("2022-03-21", "BE", 36.8, 40.05, 38.15), ("2022-03-28", "BE", 40.0, 38.05, 40.05)])
    split = [{"exDate": "2022-03-16", "actionType": "SPLIT", "purpose": "Face Value Split From Rs 10 To Re 1", "adjustmentFactor": 0.1}]
    assert dates(adjusted(tmp_path, "DRCSYSTEMS", raw, split)[0]) == []
    assert dates(adjusted(tmp_path, "DRCSYSTEMS", raw)[0]) == ["2022-03-21"]                                      # NSE's list without it


def test_a_dividend_inside_a_stop_of_trading_is_taken_out(tmp_path):
    raw = bars([("2026-06-01", "BE", 28.62, 28.62, 28.06), ("2026-06-04", "BE", 15.93, 15.93, 15.62)])                # made up
    paid = [{"exDate": "2026-06-02", "actionType": "DIVIDEND", "purpose": "Interim Dividend - Rs 13 Per Share"}]
    assert dates(adjusted(tmp_path, "X", raw, paid)[0]) == [] and dates(adjusted(tmp_path, "X", raw)[0]) == ["2026-06-04"]


def test_sessions_of_another_paper_widen_the_limits_and_do_not_hide_a_merger(tmp_path):
    """Made up: NSE's service holds only the bond of the company on some sessions, the share traded and moved."""
    raw = bars([("2026-03-02", "EQ", 100.0, 100.0, 100.0), ("2026-03-06", "EQ", 152.0, 155.0, 150.0)])
    lost = ["2026-03-03", "2026-03-04", "2026-03-05"]
    assert dates(adjusted(tmp_path, "X", raw)[0]) == ["2026-03-06"]
    assert dates(adjusted(tmp_path, "X", raw, series_unresolved_dates=lost)[0]) == []
    assert dates(adjusted(tmp_path, "X", raw, series_repair_pending=lost)[0]) == []
    raw = bars([("2026-03-02", "EQ", 100.0, 100.0, 100.0), ("2026-03-06", "EQ", 1010.0, 990.0, 1000.0)])
    assert dates(adjusted(tmp_path, "X", raw, series_unresolved_dates=lost)[0]) == ["2026-03-06"]
    # the earlier bar IS NSE's last close: no price is lost between them, so nothing is widened (KEEPLEARN 2024-05-15)
    raw = bars([("2024-05-13", "EQ", 6.05, 6.05, 5.8), ("2024-05-15", "EQ", 4.0, 4.0, 6.05)])
    assert dates(adjusted(tmp_path, "X", raw, series_unresolved_dates=["2024-05-14"])[0]) == ["2024-05-15"]


def test_a_base_nse_changed_without_a_word_is_named(tmp_path):
    raw = bars([("2023-10-11", "BE", 4.0, 4.0, 3.85), ("2023-10-12", "BE", 4.05, 4.05, 2.55)])                       # TVVISION, real
    e, _ = adjusted(tmp_path, "TVVISION", raw)
    assert dates(e) == ["2023-10-12"] and e["corporate_actions"]["unexplained_moves"][0]["nse_base_move"] == 0.6375
    raw[1]["prev_close"] = 3.8                                                                                      # a dividend NSE took off
    assert dates(adjusted(tmp_path, "TVVISION", raw)[0]) == []


def test_the_evening_names_it_with_both_days_and_nses_base(tmp_path, monkeypatch):
    monkeypatch.setattr(backfill, "_OVERRIDES", {"accepted": {}})
    raw = bars(REAL["CCAVENUE"])
    store.write_gz(store.raw_path(tmp_path, "CCAVENUE"), store.to_csv_bytes(raw, store.RAW_COLUMNS))
    e, _ = adjusted(tmp_path, "CCAVENUE", raw)
    e.update(status="ok", first_date=raw[0]["date"], last_date=raw[-1]["date"], rows=len(raw))
    store.save_json(tmp_path / "manifest.json", {"target_session": raw[-1]["date"], "symbols": {"CCAVENUE": e}, "indices": {}})
    line = next(w for w in backfill.verify_warnings(backfill.verify(tmp_path, ["CCAVENUE"], None)) if w.startswith("UNEXPLAINED_MOVE"))
    assert "CCAVENUE 2026-10-19: close 13.83 on 2026-10-12 -> open 135.65, close 130.05; NSE's previous close x10.0" in line
    assert "merger of shares" in line


def test_the_five_rows_are_complete_and_accepted():
    r = ca_overrides.load()
    assert r["rejected"] == []
    rows = {s: r["accepted"][s][0] for s in REAL}
    assert {s: (x["event"], x["factor"]) for s, x in rows.items()} == {s: ("EQUITY_FACTOR", 100.0 if s == "KAUSHALYA" else 10.0) for s in REAL}
    for s, x in rows.items():
        assert REAL[s][1][0] < x["ex_date"] <= REAL[s][2][0], s                 # between the last old and the first new price
    assert json.loads(ca_overrides.OVERRIDES_FILE.read_text(encoding="utf-8"))["rows"]
