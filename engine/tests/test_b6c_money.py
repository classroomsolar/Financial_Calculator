"""Batch 6C money repairs (PROJECT_MASTER 7.2.2, steps 6.5-6.7; decisions 6C-M1.. in section 10.14).

6.5 dividends credited to the backtest model (pre-tax, labelled) or flagged DIVIDENDS_NOT_INCLUDED;
6.6 weekly RBI 91-day T-bill history: idle cash earns the yield in force on every day of the covered window;
6.7 SEBI fee and stamp duty from primary sources, with sells/buys either side of each change date.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backtest as bt  # noqa: E402
import costs_tax  # noqa: E402
import index_history  # noqa: E402
from tests import backtest_fixtures as fx  # noqa: E402
from tests.frozen_config import entries_until  # noqa: E402
from universe import store  # noqa: E402

COSTS = costs_tax.load_constants()
HIST_PATH = costs_tax.CONFIG_PATH.parent / "tbill_91d_history.json"
HIST = json.loads(HIST_PATH.read_text(encoding="utf-8"))
MODEL = json.loads(bt.MODEL.read_text(encoding="utf-8"))
BCFG = json.loads(bt.CONFIG.read_text(encoding="utf-8"))
SMALL = {"min_universe": 1}
BACKTEST_START = "2022-12-16"          # W4 window start (PROJECT_MASTER section 1)


# ======================================================================== 6.6 T-bill history
def test_history_file_is_rbi_sourced_and_every_row_reproduces_its_yield():
    assert HIST["tenor_days"] == 91 and HIST["entries"]
    for k, src in HIST["sources"].items():
        assert "rbi.org.in" in src["url"] and src["released"] and src["read"], k
    for e in HIST["entries"]:
        assert e["source"] in HIST["sources"], e
        if e["value"] is None:
            assert e["implicit_yield_pct"] == "-" and e["cut_off_price_inr"] == "-"
            continue
        assert e["value"] == round(float(e["implicit_yield_pct"]) / 100, 6)
        price = e["cut_off_price_inr"]
        tol = 0.00025 if len(price.split(".")[1]) == 2 else 0.000001     # 2-decimal tables vs 4-decimal releases
        assert abs((100 / float(price) - 1) * 365 / 91 - e["value"]) <= tol, e["effective_from"]
    dates = [e["effective_from"] for e in HIST["entries"]]
    assert dates == sorted(dates) and len(dates) == len(set(dates))


def test_history_covers_the_backtest_window_without_a_gap_longer_than_the_tenor():
    valued = [dt.date.fromisoformat(e["effective_from"]) for e in HIST["entries"] if e["value"] is not None]
    valued += [dt.date.fromisoformat(e["effective_from"])
               for e in COSTS["risk_free_and_cash_yield"]["tbill_91d_cutoff_yield"]]
    # AUD-B-01: the rule covers the window up to the frozen day (11 Dec 2026); entries Jay adds later (runbook 5.2 C)
    # are judged by test_audit_b_f1_config_rules.py, so a late renewal never turns this test red
    valued = sorted(d for d in set(valued) if d <= dt.date(2026, 12, 11))
    assert valued[0] <= dt.date.fromisoformat(BACKTEST_START)
    assert max((b - a).days for a, b in zip(valued, valued[1:])) <= 91


def test_idle_cash_has_a_sourced_yield_on_every_day_of_the_covered_window():
    day, end = dt.date.fromisoformat(BACKTEST_START), dt.date(2026, 12, 11)
    while day <= end:
        v, info = costs_tax.cash_yield_on(day, COSTS)
        assert v is not None and 0.03 < v < 0.09 and info["source"].startswith("https://"), day
        day += dt.timedelta(days=1)
    assert costs_tax.cash_yield_on("2022-08-02", COSTS)[0] is None             # before the first auction
    assert costs_tax.cash_yield_first_date(COSTS) == "2022-08-03"


def test_point_in_time_values_and_precedence():
    assert costs_tax.cash_yield_on("2022-12-16", COSTS)[0] == pytest.approx(0.063977)   # 14-Dec-2022 auction
    # an auction printed '-' keeps the previous yield in force (29-Mar-2023 -> 23-Mar-2023's 6.7366%)
    v, info = costs_tax.cash_yield_on("2023-04-03", COSTS)
    assert v == pytest.approx(0.067366) and info["effective_from"] == "2023-03-23"
    # same date in both files: the costs_tax.json entry (4-decimal press release) wins
    v, info = costs_tax.cash_yield_on("2026-09-30", COSTS)
    assert v == pytest.approx(0.055199) and info["source"].endswith("prid=63696")
    assert costs_tax.cash_yield_on("2026-12-08", COSTS)[0] == pytest.approx(0.061081)
    assert costs_tax.cash_yield_on("2026-12-09", COSTS)[0] == pytest.approx(0.061449)


def test_in_force_constant_is_the_latest_auction_with_its_tenor_end():
    # AUD-B-01: the entry in force on the frozen day (11 Dec 2026), not the live file's last entry
    e = [x for x in sorted(COSTS["risk_free_and_cash_yield"]["tbill_91d_cutoff_yield"], key=lambda x: x["effective_from"])
         if x["effective_from"] <= "2026-12-11"][-1]
    assert e["effective_from"] == "2026-12-09" and e["source"].endswith("prid=64156")
    assert dt.date.fromisoformat(e["valid_until"]) == dt.date(2026, 12, 9) + dt.timedelta(days=91)
    assert abs((100 / float(e["as_printed"]["cut_off_price_inr"]) - 1) * 365 / 91 - e["value"]) < 1e-6
    assert max(x["effective_from"] for x in HIST["entries"] if x["effective_from"] <= "2026-12-11") < e["effective_from"]


def test_live_file_holds_the_16_dec_auction():
    # audit 21 Dec 2026 (06-10): the committed file was one weekly auction behind
    v, info = costs_tax.cash_yield_on("2026-12-16")
    assert v == pytest.approx(0.061342) and info["source"].endswith("prid=64205")
    assert costs_tax.cash_yield_on("2026-12-15")[0] == pytest.approx(0.061449)


def test_history_entry_is_not_used_beyond_its_tenor(tmp_path, monkeypatch):
    doc = {"tenor_days": 91, "sources": {"S": {"url": "https://example.invalid/SYNTHETIC"}},
           "entries": [{"effective_from": "2024-01-03", "value": 0.07, "source": "S"}]}
    (tmp_path / "hist.json").write_text(json.dumps(doc), encoding="utf-8")
    monkeypatch.setattr(costs_tax, "CONFIG_PATH", tmp_path / "costs_tax.json")
    c = {"risk_free_and_cash_yield": {"tbill_91d_cutoff_yield": [], "_history_file": "hist.json"}}
    assert costs_tax.cash_yield_on("2024-04-03", c)[0] == 0.07                  # day 91
    v, info = costs_tax.cash_yield_on("2024-04-04", c)
    assert v is None and info["status"] == "EXPIRED" and info["expired_since"] == "2024-04-03"
    assert costs_tax.cash_yield_on("2024-01-02", c)[0] is None
    # a section without _history_file ignores the history (synthetic test copies)
    assert costs_tax.cash_yield_on("2024-02-01", fx.costs_without_tbill_history(COSTS))[0] is None
    assert costs_tax.cash_yield_on("2024-02-01", {})[0] is None


def test_backtest_flags_sessions_without_a_yield_after_the_first_sourced_one(tmp_path):
    root = tmp_path / "s"
    info = fx.write_store(root, n_sessions=420)
    cal = info["sessions"]
    c = copy.deepcopy(COSTS)
    c["risk_free_and_cash_yield"] = {"tbill_91d_cutoff_yield": [
        {"value": 0.05, "effective_from": cal[300], "valid_until": cal[330], "status": "SYNTHETIC",
         "source": "https://example.invalid/SYNTHETIC"}]}
    eng = _engine(tmp_path, root, info, c)
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    n = sum(1 for d in cal if d > cal[330] and rep["config"]["window"]["start"] <= d <= rep["config"]["window"]["end"]) \
        if "window" in rep["config"] else None
    flag = [f for f in rep["flags"] if f.startswith("CASH_YIELD_NOT_SOURCED_SESSIONS:")]
    assert flag and int(flag[0].split(":")[1]) > 0
    if n is not None:
        assert int(flag[0].split(":")[1]) == n


# ======================================================================== 6.5 dividends
@pytest.mark.parametrize("purpose,amount", [
    ("Interim Dividend - Rs 6.25 Per Share", 6.25),
    ("Dividend - Rs 7.50 Per Share", 7.5),
    ("Annual General Meeting/Special Dividend - Rs 8 Per Share /Dividend - Rs 20 Per Share", 28.0),
    ("Final Dividend - Re 1 Per Share", 1.0),
    ("Dividend - Rs.2.50/- Per Share", 2.5),
    ("Dividend", None),
    ("Bonus 1:1", None),
    (None, None),
])
def test_dividend_amount_is_read_from_the_nse_purpose_text(purpose, amount):
    assert bt.dividend_amount(purpose) == amount


def test_dividend_events_status():
    ok = {"corporate_actions": {"status": "ok", "dividend_events": [
        {"exDate": "2024-06-04", "actionType": "DIVIDEND", "purpose": "Dividend - Rs 7.50 Per Share"},
        {"exDate": "2024-02-08", "actionType": "DIVIDEND", "purpose": "Interim Dividend - Rs 6.25 Per Share"},
        {"exDate": "2024-09-01", "actionType": "DIVIDEND", "purpose": "Dividend"}]},
        "ca_checked_through": "2026-12-08"}
    r = bt.dividend_events(ok)
    assert r["status"] == "OK" and r["through"] == "2026-12-08"
    assert [e[:2] for e in r["events"]] == [("2024-02-08", 6.25), ("2024-06-04", 7.5)]
    assert r["unparsed"] == [{"exDate": "2024-09-01", "purpose": "Dividend"}]
    assert bt.dividend_events({})["status"] == "MISSING"                        # no list = missing, not zero
    assert bt.dividend_events({"corporate_actions": {"status": "ok"}})["status"] == "MISSING"
    assert bt.dividend_events({"corporate_actions": {"status": "CORPORATE_ACTIONS_UNVERIFIED",
                                                     "dividend_events": []}})["status"] == "MISSING"
    assert bt.dividend_events({"corporate_actions": {"status": "ok", "dividend_events": []},
                               "ca_checked_through": "2026-12-08"})["status"] == "OK"


def _engine(tmp_path, root, info, costs=None):
    uni = fx.write_universe(tmp_path / "u.csv", info["symbols"])
    data = bt.Data(root, universe_csv=uni)
    cur = fx.current_sets(info["symbols"])
    mem = index_history.Membership(fx.membership_doc(None), cur, "2099-12-31")
    return bt.Engine(data, mem, MODEL, BCFG, costs or fx.costs_without_tbill_history(COSTS), bt.load_benchmarks(None),
                     start_value=1_000_000.0, today_sets=cur, overrides=dict(SMALL))


HOLD = dict(positions=1, sector_cap=1.0, hold_rank=10 ** 6, stop_entry=0.99, stop_high=0.99, trim_above=99.0,
            regime="off", variant="control_momentum_only")


def _settings(**kw):
    return bt.Settings({**bt.default_settings(MODEL), **SMALL, **kw})


def _first_buy(tmp_path):
    root = tmp_path / "probe"
    info = fx.write_store(root, n_syms=12)
    eng = _engine(tmp_path, root, info)
    start = eng.weekly_days[60]
    eng.set_window(start, info["sessions"][-1])
    res = eng.simulate(_settings(**HOLD), pay_tax=False)
    return [t for t in res["trades"] if t["side"] == "buy"][0], start, info


def _with_dividends(root: Path, rows: dict, through: str | None):
    man = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    for sym, events in rows.items():
        man["symbols"][sym]["corporate_actions"] = {"status": "ok", "dividend_events": events}
        man["symbols"][sym]["ca_checked_through"] = through
    store.save_json(root / "manifest.json", man)


def test_held_stock_earns_its_dividend_on_the_ex_date_per_share_held(tmp_path):
    b, start, info = _first_buy(tmp_path)
    cal, sym = info["sessions"], b["symbol"]
    k = cal.index(b["trade_date"])
    ex1, ex_buy = cal[k + 10], b["trade_date"]                     # ex-date on the buy day: bought ex, no credit
    root = tmp_path / "div"
    fx.write_store(root, n_syms=12)
    _with_dividends(root, {s: [] for s in info["symbols"]}, cal[-1])
    _with_dividends(root, {sym: [{"exDate": ex1, "actionType": "DIVIDEND", "purpose": "SYNTHETIC Dividend - Rs 5 Per Share"},
                                 {"exDate": ex_buy, "actionType": "DIVIDEND", "purpose": "SYNTHETIC Dividend - Rs 9 Per Share"}]},
                    cal[-1])
    eng = _engine(tmp_path, root, info)
    eng.set_window(start, cal[-1])
    res = eng.simulate(_settings(**HOLD), pay_tax=False)
    assert [t["trade_date"] for t in res["trades"] if t["side"] == "buy"] == [b["trade_date"]]
    cr = res["dividend_credits"]
    assert [c["ex_date"] for c in cr] == [ex1]                       # not the one on the buy day
    assert cr[0]["raw_shares"] == pytest.approx(b["quantity"], rel=1e-6)   # fx store: no splits, factor 1
    assert cr[0]["amount_inr"] == pytest.approx(5 * b["quantity"], abs=0.01)
    assert res["dividends_inr"] == pytest.approx(cr[0]["amount_inr"], abs=0.01)
    assert res["dividends_not_included"] == []
    # the curve is the no-dividend curve plus the credited cash from the ex-date on
    base_root = tmp_path / "nodiv"
    fx.write_store(base_root, n_syms=12)
    _with_dividends(base_root, {s: [] for s in info["symbols"]}, cal[-1])
    base = _engine(tmp_path, base_root, info)
    base.set_window(start, cal[-1])
    r0 = base.simulate(_settings(**HOLD), pay_tax=False)
    c0, c1 = dict(r0["curve"]), dict(res["curve"])
    assert all(c1[d] == c0[d] for d in c0 if d < ex1)
    assert all(abs(c1[d] - c0[d] - cr[0]["amount_inr"]) < 0.02 for d in c0 if d >= ex1)


def test_dividend_uses_raw_shares_after_a_split(tmp_path):
    """adj_factor 0.5 (1:1 bonus later): a dividend per RAW share before the bonus is paid on raw shares = adjusted
    shares x factor; Data.factor_on reads the factor of the ex-date's bar."""
    b, start, info = _first_buy(tmp_path)
    cal, sym = info["sessions"], b["symbol"]
    eng = _engine(tmp_path, tmp_path / "probe", info)
    eng.d.adj_factor[sym] = {d: (0.5 if d < cal[-20] else 1.0) for d in cal}
    assert eng.d.factor_on(sym, cal[-30]) == 0.5 and eng.d.factor_on(sym, cal[-20]) == 1.0
    assert eng.d.factor_on(sym, "2099-01-01") == 1.0 and eng.d.factor_on("NOPE", cal[0]) == 1.0


def test_missing_dividend_data_is_flagged_never_zero(tmp_path):
    b, start, info = _first_buy(tmp_path)
    cal, sym = info["sessions"], b["symbol"]
    eng = _engine(tmp_path, tmp_path / "probe", info)                   # fixture store: no dividend lists at all
    eng.set_window(start, cal[-1])
    res = eng.simulate(_settings(**HOLD), pay_tax=False)
    miss = {m["symbol"]: m for m in res["dividends_not_included"]}
    assert sym in miss and miss[sym]["reason"] == "no dividend rows in the store" and miss[sym]["sessions"] > 0
    assert res["dividends_inr"] == 0
    # lookup only up to a date: the sessions after it are listed
    root = tmp_path / "partial"
    fx.write_store(root, n_syms=12)
    _with_dividends(root, {s: [] for s in info["symbols"]}, cal[-50])
    eng2 = _engine(tmp_path, root, info)
    eng2.set_window(start, cal[-1])
    m2 = {m["symbol"]: m for m in eng2.simulate(_settings(**HOLD), pay_tax=False)["dividends_not_included"]}
    assert m2[sym]["from"] == cal[-49] and m2[sym]["sessions"] == 49 and "covers only to" in m2[sym]["reason"]


def test_report_carries_the_dividend_flags_and_label(tmp_path):
    root = tmp_path / "r"
    info = fx.write_store(root)
    eng = _engine(tmp_path, root, info)
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    review = rep.get("data_review") or rep.get("review") or {}
    blk = review.get("dividends") if isinstance(review, dict) else None
    if blk is None:                                                    # locate the review block wherever it lives
        blk = next(v["dividends"] for v in rep.values() if isinstance(v, dict) and "dividends" in v)
    assert blk["label"] == "dividends credited before the investor's slab tax"
    if blk["not_included"]:
        assert any(f.startswith("DIVIDENDS_NOT_INCLUDED:") for f in rep["flags"])


def test_dividend_gap_check_band():
    ig = {"2024": {"tri_start": 100.0, "tri_end": 112.0, "price_start": 100.0, "price_end": 110.0}}   # SYNTHETIC
    G = 112 / 110 - 1
    rows = [{"symbol": "OK", "year": 2024, "events": [{"exDate": "2024-05-01", "amount_inr": 3.0,
                                                       "close_before_ex_inr": 100.0}]},
            {"symbol": "BIG", "year": 2024, "events": [{"exDate": "2024-05-01", "amount_inr": 300.0,
                                                        "close_before_ex_inr": 100.0}]},
            {"symbol": "NONE", "year": 2024, "events": []},
            {"symbol": "NOIDX", "year": 2023, "events": []}]
    r = bt.dividend_gap_check(rows, ig)
    v = {x["symbol"]: x for x in r["rows"]}
    assert v["OK"]["verdict"] == "CONSISTENT" and v["OK"]["stock_dividend_gap"] == pytest.approx(0.03)
    assert v["OK"]["index_tri_minus_price_gap"] == pytest.approx(G, abs=1e-6)
    assert v["BIG"]["verdict"] == "REVIEW" and v["NONE"]["verdict"].startswith("REVIEW")
    assert v["NOIDX"]["verdict"] == "NO_INDEX_GAP" and r["all_consistent"] is False


# ---- MB-6 (G064, D82 #6 (b')): one-time exact check of the store's dividend rows against each company's own totals
DIV_FIX = Path(__file__).resolve().parent / "fixtures" / "dividend_totals_2026_12_16"


def _paise(x) -> int:
    return int(round(float(x) * 100))


def test_dividend_rows_equal_company_totals():
    """ITC, INFY, HDFCBANK x calendar years 2024 and 2025 (year of the ex-date, the 6C-M4 table's year): the store's
    NSE DIVIDEND rows (RECORDED from branch market-data) read through universe/dividends.dividend_events must equal,
    to the paisa, the totals the companies declared in their own disclosures (COMPANY_declared_dividends.json, each
    amount with URL, title and date read). Share basis: both sides are rupees per share on the record date (T+1:
    ex-date = record date); the HDFCBANK 1:1 bonus (ex 2025-08-26) comes after its 2025 dividends, so they are
    pre-bonus per share on both sides and are never converted to today's adjusted basis. A cell the company pages
    did not give is MISSING in the fixture and skipped here (named in the skip reason) - never guessed."""
    from universe import dividends

    company = json.loads((DIV_FIX / "COMPANY_declared_dividends.json").read_text(encoding="utf-8"))
    rec = json.loads((DIV_FIX / "RECORDED_store_dividend_rows.json").read_text(encoding="utf-8"))
    assert rec["store_commit"] and rec["source_branch"] == "market-data"
    cells, skipped = 0, []
    for sym, years in company["totals"].items():
        entry = rec["symbols"][sym]["manifest_entry"]
        got = dividends.dividend_events(entry)
        assert got["status"] == "OK" and got["through"] >= "2025-12-31", sym       # the lookup covers both years
        assert got["unparsed"] == [], sym                                           # no row lost to the parser
        factors, dates = rec["symbols"][sym]["adj_factor_on"], sorted(rec["symbols"][sym]["adj_factor_on"])
        bonus = [e["exDate"] for e in entry["corporate_actions"].get("split_bonus_events") or []]
        for year, cell in years.items():
            if cell["status"] != "OK":
                skipped.append(f"{sym} {year}: {cell.get('reason')}")
                continue
            store_rows = [e for e in got["events"] if e[0][:4] == year]
            # each company dividend sits on a store ex-date equal to its record date (T+1 settlement)
            by_date = {}
            for d in cell["dividends"]:
                assert d["source"]["url"].startswith("https://") and d["source"]["title"] and d["source"]["read_ist"]
                by_date[d["record_date"]] = by_date.get(d["record_date"], 0) + _paise(d["amount_inr"])
            assert sorted(by_date) == [e[0] for e in store_rows], f"{sym} {year}: dates differ"
            for ex, amt, _purpose in store_rows:
                assert _paise(amt) == by_date[ex], f"{sym} {year} {ex}: store {amt} vs company {by_date[ex] / 100}"
                # same share basis: the store's factor on the ex-date is the one of the last session before it
                # (no split / bonus takes effect on a dividend's own ex-date in this window)
                assert ex not in bonus
                prev = max(d for d in dates if d < ex)
                assert dividends.factor_on(factors, dates, ex) == dividends.factor_on(factors, dates, prev), (sym, ex)
            assert sum(_paise(e[1]) for e in store_rows) == _paise(cell["total_inr"]) == sum(by_date.values())
            cells += 1
    # HDFCBANK 2025: the company states the special dividend "pre-bonus", and the store's share basis on both 2025
    # ex-dates is the pre-bonus one (factor 0.5 to today's shares): comparing per adjusted share would halve them
    h = rec["symbols"]["HDFCBANK"]
    hf, hd = h["adj_factor_on"], sorted(h["adj_factor_on"])
    assert [e["exDate"] for e in h["manifest_entry"]["corporate_actions"]["split_bonus_events"]] == ["2025-08-26"]
    assert dividends.factor_on(hf, hd, "2025-07-25") == 0.5 and dividends.factor_on(hf, hd, "2025-08-26") == 1.0
    assert all(d["share_basis"].startswith("pre-bonus") for d in company["totals"]["HDFCBANK"]["2025"]["dividends"])
    if skipped:
        pytest.skip("company total not read from a primary page (MISSING): " + "; ".join(skipped))
    assert cells == 6


# ======================================================================== 6.7 SEBI fee + stamp duty
def _part(side, day, name, value=1e7):
    return costs_tax.trade_cost(side, value, day, include_slippage=False)["parts_inr"][name]


def test_sebi_fee_and_stamp_duty_cite_primary_sources():
    t = COSTS["trading_costs_equity_delivery_nse"]
    for key in ("sebi_fee_rate", "stamp_duty_buy_rate"):
        for e in entries_until(t[key]):                          # a renewal by the runbook names its link only (P8-1)
            assert e["status"] == "VERIFIED" and "zerodha" not in e["source"], (key, e["effective_from"])
            assert e["source"].endswith((".pdf", ".PDF")) and e["source_title"] and e["as_printed"]
    assert all("sebi.gov.in" in e["source"] for e in entries_until(t["sebi_fee_rate"]))
    duty = next(e for e in t["stamp_duty_buy_rate"] if e["effective_from"] == "2020-07-01")     # by date (audit 11-2)
    assert duty["source"].startswith("https://gstcouncil.gov.in/")


def test_sells_either_side_of_each_sebi_fee_change_date():
    # Rs 10 / crore -> 50% (Rs 5) from 1 Jun 2020 (2020 amendment) -> Rs 10 again from 1 Apr 2021
    assert _part("sell", "2020-05-29", "sebi_fee") == pytest.approx(10.0)
    assert _part("sell", "2020-06-01", "sebi_fee") == pytest.approx(5.0)
    assert _part("sell", "2021-03-31", "sebi_fee") == pytest.approx(5.0)
    assert _part("sell", "2021-04-01", "sebi_fee") == pytest.approx(10.0)
    assert _part("sell", "2026-06-15", "sebi_fee") == pytest.approx(10.0)


def test_sells_either_side_of_the_exchange_charge_change_date():
    assert _part("sell", "2026-02-27", "exchange_txn") == pytest.approx(297.0)
    # MB-1 (G060): Rs 307 per crore = Rs 306.99 transaction charge + Rs 0.01 IPFT contribution (own key)
    assert _part("sell", "2026-03-02", "exchange_txn") + _part("sell", "2026-03-02", "ipft") == pytest.approx(307.0)


def test_stamp_duty_either_side_of_1_july_2020_and_only_on_buys():
    before = costs_tax.trade_cost("buy", 1e5, "2020-06-30", include_slippage=False)
    after = costs_tax.trade_cost("buy", 1e5, "2020-07-01", include_slippage=False)
    assert after["parts_inr"]["stamp_duty"] == pytest.approx(15.0)
    assert "APPROXIMATE_RATE:stamp_duty_buy_rate" in before["flags"]          # state-wise duty: not sourced
    assert "APPROXIMATE_RATE:stamp_duty_buy_rate" not in after["flags"]
    assert _part("sell", "2020-07-01", "stamp_duty", 1e5) == 0
    assert _part("sell", "2026-06-15", "stamp_duty", 1e5) == 0


def test_round_trip_statutory_cost_still_222_48():
    b = costs_tax.trade_cost("buy", 100000, "2026-06-01", include_slippage=False)
    s = costs_tax.trade_cost("sell", 100000, "2026-06-15", include_slippage=False)
    assert b["total_inr"] + s["total_inr"] - s["parts_inr"]["dp_charge"] - 1.18 * 2 * 20 == pytest.approx(222.4812, abs=1e-3)   # without the broker (P4-3)
