"""W4 backtest re-run (9 Dec 2026): W3b benchmark loader (sha256 refusal), past Nifty 500 members point-in-time,
T+1 VWAP fills, the regime from the long NIFTY 50 history, grid criteria / summary, determinism.

Offline. Every price here is SYNTHETIC (made-up fixtures, never market evidence), except the test that reads the
committed engine/config/benchmarks files to prove the real manifest loads cleanly."""
from __future__ import annotations

import hashlib
import json
import math

import pytest

import backtest as bt
import costs_tax
import index_history
import scoring
from tests import backtest_fixtures as fx
from universe import store

MODEL = json.loads(bt.MODEL.read_text(encoding="utf-8"))
BCFG = json.loads(bt.CONFIG.read_text(encoding="utf-8"))
COSTS = costs_tax.load_constants()
ENGINE_COSTS = fx.costs_without_tbill_history(COSTS)   # batch 6C: synthetic 2023 dates earn no real RBI history
SMALL = {"min_universe": 1}
PAST = "PASTCO"


def _sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


# ------------------------------------------------------------------ W3b benchmark loader
def _w3b_folder(tmp_path, *, url="https://www.niftyindices.com/BackPage/getTotalReturnIndexString"):
    folder = tmp_path / "bm"
    folder.mkdir()
    (folder / "n50_tri.csv").write_text("date,tri\n2024-01-01,100\n2024-01-02,101\n2024-01-06,101.5\n2024-01-08,102\n",
                                        encoding="utf-8")
    (folder / "n50_price.csv").write_text("date,open,high,low,close\n2024-01-01,10,10,10,10\n2024-01-02,11,11,11,11\n",
                                          encoding="utf-8")
    man = {"schema": 1, "page": "https://www.niftyindices.com/reports/historical-data",
           "files": {"n50_tri.csv": {"index_name": "NIFTY 50", "kind": "total return index (TRI)",
                                     "source_url": url, "sha256": _sha(folder / "n50_tri.csv"),
                                     "retrieved_at_ist": "2026-12-09T09:22:59+05:30", "rows": 4},
                     "n50_price.csv": {"index_name": "NIFTY 50", "kind": "price index",
                                       "source_url": "https://www.niftyindices.com/BackPage/getHistoricaldatatabletoString",
                                       "sha256": _sha(folder / "n50_price.csv")}},
           "validation": {"ok": True, "weekend_sessions_consistent": {"ok": True, "sessions": ["2024-01-06"]}}}
    (folder / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    return folder, man


def test_w3b_manifest_loads_with_sources_and_weekend_sessions(tmp_path):
    folder, _ = _w3b_folder(tmp_path)
    res = bt.load_benchmarks(folder)
    assert res["problems"] == []
    assert res["TRI"]["NIFTY 50"]["points"]["2024-01-08"] == 102.0
    assert res["PRICE"]["NIFTY 50"]["points"] == {"2024-01-01": 10.0, "2024-01-02": 11.0}
    f = res["TRI"]["NIFTY 50"]["files"][0]
    assert f["file"] == "n50_tri.csv" and f["source_url"].startswith(bt.NIFTYINDICES_HOST) and len(f["sha256"]) == 64
    assert res["weekend_sessions"] == ["2024-01-06"] and res["manifest_sha256"] == _sha(folder / "manifest.json")


def test_w3b_file_with_wrong_sha256_is_refused(tmp_path):
    folder, man = _w3b_folder(tmp_path)
    (folder / "n50_tri.csv").write_text("date,tri\n2024-01-01,100\n2024-01-02,999\n", encoding="utf-8")  # tampered
    res = bt.load_benchmarks(folder)
    assert "NIFTY 50" not in res["TRI"]
    assert any("n50_tri.csv" in p and "sha256" in p for p in res["problems"])
    assert "NIFTY 50" in res["PRICE"]                                   # the untouched file still loads


def test_w3b_file_not_from_niftyindices_is_refused(tmp_path):
    folder, _ = _w3b_folder(tmp_path, url="https://example.invalid/tri")
    res = bt.load_benchmarks(folder)
    assert "NIFTY 50" not in res["TRI"] and any("niftyindices" in p for p in res["problems"])


W3B_WEEKEND_SESSIONS = ("2023-11-12", "2024-01-20", "2024-03-02", "2024-05-18", "2025-02-01", "2026-02-01", "2026-11-08")


def test_committed_benchmarks_load_cleanly():
    res = bt.load_benchmarks(bt.ENGINE / "config" / "benchmarks")
    assert res["problems"] == []
    # AUD-B-02: benchmarks-weekly appends rows every Saturday (append-only guard, B4-9), so counts are lower bounds and
    # the files as committed on 9 Dec 2026 (1246 TRI rows to 2026-12-08, 7 weekend sessions) must still be inside
    import csv
    folder = bt.ENGINE / "config" / "benchmarks"
    for idx in ("NIFTY 50", "NIFTY200 MOMENTUM 30", "NIFTY200 QUALITY 30"):
        book = res["TRI"][idx]
        # MB-4b: the index may also have a long-history file (D110 (9): files of one index are merged), so the
        # 9 Dec 2026 history is checked on the 5-year file ITSELF, and the merged series must equal that file on
        # every one of its dates (the long file adds earlier dates, and dates after the 5-year file's last one until the
        # next weekly refresh appends them there)
        five = [f for f in book["files"] if not f["file"].endswith("_long.csv")]
        assert len(five) == 1, book["files"]
        with open(folder / five[0]["file"], encoding="utf-8", newline="") as fh:
            own = {r["date"]: float(r["tri"]) for r in csv.DictReader(fh)}
        assert min(own) == "2021-12-01" and len(own) >= 1246 and max(own) >= "2026-12-08"
        assert len([d for d in own if d <= "2026-12-08"]) == 1246
        pts = book["points"]
        assert all(pts[d] == v for d, v in own.items())
        assert [d for d in pts if "2021-12-01" <= d <= max(own) and d not in own] == []   # no extra date inside its span
        assert min(pts) <= "2021-12-01" and max(pts) >= max(own)
    assert min(res["PRICE"]["NIFTY 50"]["points"]) == "2021-01-01"
    assert set(W3B_WEEKEND_SESSIONS) <= set(res["weekend_sessions"])


# ------------------------------------------------------------------ past members
def _bars(cal, start_price, drift, tv_mult=1.0):
    p, out = start_price, []
    for i, d in enumerate(cal):
        p *= math.exp(drift + 0.01 * math.sin(i))
        c = round(p, 2)
        o = round(p * 0.998, 2)
        v = 120_000 + 7 * i
        out.append({"date": d, "series": "EQ", "open": o, "high": round(max(o, c) * 1.01, 2),
                    "low": round(min(o, c) * 0.99, 2), "close": c, "prev_close": out[-1]["close"] if out else c,
                    "volume": v, "traded_value": round(c * v * tv_mult, 2)})
    return out


def _past_store(tmp_path, *, status="OK", with_adj=True, name="pm"):
    root = tmp_path / name
    info = fx.write_store(root, n_syms=12, n_sessions=330)
    cal = info["sessions"]
    pm = root / bt.PAST_MEMBERS_DIR
    raw = _bars(cal, 150.0, 0.002)
    store.write_gz(pm / "raw" / f"{store.slug(PAST)}.csv.gz", store.to_csv_bytes(raw, store.RAW_COLUMNS))
    if with_adj:
        store.write_gz(pm / "adj" / f"{store.slug(PAST)}.csv.gz",
                       store.to_csv_bytes(store.adjust(raw, []), store.ADJ_COLUMNS))
    store.save_json(pm / "manifest.json", {"symbols": {PAST: {"status": status, "flags": [],
                                                              "series_unresolved_dates": []}}})
    uni = fx.write_universe(tmp_path / f"{name}_universe.csv", info["symbols"])
    return root, uni, info


def _membership(info, leave_date):
    cur = fx.current_sets(info["symbols"])
    cur["nifty500"] = set(info["symbols"][1:])           # today: PASTCO gone, SYN000 joined on leave_date
    ev = [{"id": "x", "index": "nifty500", "effective_date": leave_date, "excluded": [PAST],
           "included": [info["symbols"][0]], "kind": "release"}]
    return index_history.Membership(fx.membership_doc(ev), cur, "2099-12-31"), cur


def test_past_member_is_in_the_universe_only_while_it_was_a_member(tmp_path):
    root, uni, info = _past_store(tmp_path)
    cal = info["sessions"]
    leave = cal[300]
    data = bt.Data(root, universe_csv=uni, industry_dirs=[])
    assert data.past_member_status == {PAST: "OK"} and PAST in data.symbols and PAST not in data.live_symbols
    assert data.sector[PAST] == bt.UNCLASSIFIED_PAST_MEMBER
    assert data.calendar == store.trading_calendar(root, info["symbols"])     # past members add no session
    mem, cur = _membership(info, leave)
    eng = bt.Engine(data, mem, MODEL, BCFG, ENGINE_COSTS, bt.load_benchmarks(None), start_value=1_000_000.0,
                    today_sets=cur, overrides=SMALL)
    before, after = cal[280], cal[310]
    assert PAST in eng.members(before) and PAST not in eng.members(after)
    assert PAST in eng.base(before, True)["feats"]                            # priced, ranked
    assert PAST not in eng.members(before, past=False)                        # Step 4 comparison mode
    assert PAST not in eng.base(before, True, past=False)["feats"]
    cov = index_history.price_coverage(mem, "nifty500", [before, after],
                                       {s: (d[0], d[-1]) for s, d in data.adj_dates.items() if d}, past={PAST})
    assert cov["member_days_with_prices_from_past_members"] == 1 and cov["member_days_without_prices"] == 0


def test_past_member_sector_from_a_committed_list_when_one_has_it(tmp_path):
    root, uni, info = _past_store(tmp_path)
    lists = tmp_path / "lists"
    lists.mkdir()
    (lists / "ind_x.csv").write_text(f"Company Name,Industry,Symbol,Series,ISIN Code\nPast Co,Chemicals,{PAST},EQ,INE0\n",
                                     encoding="utf-8")
    data = bt.Data(root, universe_csv=uni, industry_dirs=[lists])
    assert data.sector[PAST] == "Chemicals" and data.past_member_sector_source[PAST] == "lists/ind_x.csv"


@pytest.mark.parametrize("status,with_adj,why", [("NOT_IN_MCP", True, "status"), ("OK", False, "no adj file")])
def test_unusable_past_member_is_skipped_and_listed(tmp_path, status, with_adj, why):
    root, uni, info = _past_store(tmp_path, status=status, with_adj=with_adj)
    data = bt.Data(root, universe_csv=uni)
    assert PAST not in data.symbols and data.past_member_status == {}
    assert data.past_members_skipped and why in data.past_members_skipped[0]["reason"]


def test_partial_past_member_is_used_and_labelled(tmp_path):
    root, uni, info = _past_store(tmp_path, status="PARTIAL")
    data = bt.Data(root, universe_csv=uni)
    assert data.past_member_status == {PAST: "PARTIAL"} and data.entry[PAST]["past_member_status"] == "PARTIAL"
    assert data.entry[PAST]["status"] == "ok"
    assert bt.Data(root, universe_csv=uni, past_members=False).past_member_status == {}


# ------------------------------------------------------------------ T+1 VWAP
def test_vwap_fill_is_traded_value_over_volume_on_the_adjusted_scale(tmp_path):
    root = tmp_path / "v"
    cal = fx.sessions("2024-01-01", 5)
    raw = [{"date": d, "series": "EQ", "open": 200.0 + i, "high": 230.0, "low": 190.0, "close": 210.0,
            "prev_close": 210.0, "volume": 1000.0, "traded_value": 205_000.0 + 1000 * i} for i, d in enumerate(cal)]
    adj = store.adjust(raw, [{"exDate": cal[3], "factor": 0.5}])                # 1:1 bonus on cal[3]
    store.write_gz(store.raw_path(root, "AAA"), store.to_csv_bytes(raw, store.RAW_COLUMNS))
    store.write_gz(store.adj_path(root, "AAA"), store.to_csv_bytes(adj, store.ADJ_COLUMNS))
    store.save_json(root / "manifest.json", {"symbols": {"AAA": {"status": "ok"}}, "synthetic": True})
    data = bt.Data(root, universe_csv=tmp_path / "none.csv")
    a, r = bt.fill_price(data, "AAA", cal[1], "t1_vwap")
    assert r == pytest.approx(206_000.0 / 1000.0) and a == pytest.approx(206.0 * 0.5)     # before the bonus
    a, r = bt.fill_price(data, "AAA", cal[4], "t1_vwap")
    assert r == pytest.approx(209.0) and a == pytest.approx(209.0)                         # after: factor 1
    assert bt.fill_price(data, "AAA", cal[1], "next_open") == (pytest.approx(201.0 * 0.5), pytest.approx(201.0))
    assert bt.fill_price(data, "AAA", "2030-01-01", "t1_vwap") is None
    assert bt.vwap_of({"traded_value": 0, "volume": 10}) is None and bt.vwap_of({"volume": 10}) is None
    with pytest.raises(ValueError):
        bt.fill_price(data, "AAA", cal[1], "close")


def test_vwap_run_trades_at_the_raw_vwap_and_differs_from_open(tmp_path):
    root = tmp_path / "s"
    info = fx.write_store(root, n_syms=30, n_sessions=420)
    uni = fx.write_universe(tmp_path / "u.csv", info["symbols"])
    data = bt.Data(root, universe_csv=uni)
    cur = fx.current_sets(info["symbols"])
    mem = index_history.Membership(fx.membership_doc(), cur, "2099-12-31")
    eng = bt.Engine(data, mem, MODEL, BCFG, ENGINE_COSTS, bt.load_benchmarks(None), start_value=1_000_000.0,
                    today_sets=cur, overrides=SMALL)
    eng.set_window(eng.weekly_days[55], info["sessions"][-1])
    base = bt.Settings({**bt.default_settings(MODEL), **SMALL, "regime": "off"})
    rv = eng.simulate(bt.Settings({**base, "execution": "t1_vwap"}))
    ro = eng.simulate(base)
    assert rv["trades"] and all(t["trade_date"] > t["signal_date"] for t in rv["trades"])
    for t in rv["trades"]:
        bar = next(b for b in store.read_bars(store.raw_path(root, t["symbol"])) if b["date"] == t["trade_date"])
        assert t["price"] == pytest.approx(bar["traded_value"] / bar["volume"], rel=1e-6)
        if t["side"] == "buy":
            assert t["quantity"] * t["price"] == pytest.approx(t["value_inr"], rel=1e-5)
            exp = costs_tax.trade_cost("buy", t["value_inr"], t["trade_date"], liquidity_bucket=t["liquidity_bucket"],
                                       constants=COSTS)["total_inr"]
            assert t["cost_inr"] == pytest.approx(exp, abs=0.01)
    assert [t["price"] for t in ro["trades"]] != [t["price"] for t in rv["trades"]]
    first_o = next(t for t in ro["trades"] if t["side"] == "buy")
    bar = next(b for b in store.read_bars(store.raw_path(root, first_o["symbol"])) if b["date"] == first_o["trade_date"])
    assert first_o["price"] == pytest.approx(bar["open"])


# ------------------------------------------------------------------ regime from the long NIFTY 50 history
def test_regime_uses_the_long_price_file_before_the_store_index_starts(tmp_path):
    root = tmp_path / "r"
    info = fx.write_store(root, n_syms=10, n_sessions=420, index_sessions=40)     # store index: last 40 only
    cal = info["sessions"]
    uni = fx.write_universe(tmp_path / "u.csv", info["symbols"])
    data = bt.Data(root, universe_csv=uni)
    early = fx.sessions("2022-06-01", 300)                                      # file: 300 closes before the store
    pts = {d: 15000.0 + 10 * i + 400 * math.sin(i / 9) for i, d in enumerate(early)}
    pts["2022-06-04"] = 15100.0                                                 # an index-only weekend session
    pts.update({d: 18000.0 + i for i, d in enumerate(cal) if d <= cal[-41]})   # file runs until the store index starts
    bench = {"TRI": {}, "PRICE": {"NIFTY 50": {"points": pts, "files": []}}, "problems": [],
             "weekend_sessions": ["2022-06-04"]}
    cur = fx.current_sets(info["symbols"])
    eng = bt.Engine(data, index_history.Membership(fx.membership_doc(), cur, "2099-12-31"), MODEL, BCFG, ENGINE_COSTS, bench,
                    start_value=1_000_000.0, today_sets=cur, overrides=SMALL)
    store_only = bt.Engine(data, index_history.Membership(fx.membership_doc(), cur, "2099-12-31"), MODEL, BCFG, ENGINE_COSTS,
                           bt.load_benchmarks(None), start_value=1_000_000.0, today_sets=cur, overrides=SMALL)
    day = cal[100]
    assert store_only.regime(day, "nifty50_ema200") == "UNKNOWN"
    closes = [v for d, v in sorted(pts.items()) if d <= day]
    assert eng.regime(day, "nifty50_ema200") == scoring.regime_state(closes)["state"] != "UNKNOWN"
    last = cal[-1]                                                               # store closes appended after the file
    merged = [v for d, v in sorted(pts.items())] + [c for d, c in data.nifty50_store if d > max(pts)]
    assert eng.regime(last, "nifty50_ema200") == scoring.regime_state(merged)["state"]
    assert "2022-06-04" not in eng.cal and "2022-06-04" in eng.regime_dates      # index-only: never a trading day
    det = eng.regime_detail([d for d in cal if d >= cal[60]], [d for d in eng.weekly_days if d >= cal[60]])
    assert det["unknown_check_days"] == 0 and det["closes_from_price_file"] == len(pts)
    assert "2022-06-04" not in det["index_only_closes_in_ema"]                  # before the store's first session


def test_index_only_sessions_are_reported_not_traded(tmp_path):
    root = tmp_path / "w"
    info = fx.write_store(root, n_syms=8, n_sessions=60)
    cal = info["sessions"]
    data = bt.Data(root, universe_csv=fx.write_universe(tmp_path / "u.csv", info["symbols"]))
    sat = "2023-01-07"                                                           # a Saturday inside the store window
    pts = {d: 100.0 + i for i, d in enumerate(cal)}
    pts[sat] = 105.5
    bench = {"TRI": {"NIFTY 50": {"points": pts, "files": []}}, "PRICE": {}, "weekend_sessions": [sat]}
    cur = fx.current_sets(info["symbols"])
    eng = bt.Engine(data, index_history.Membership(fx.membership_doc(), cur, "2099-12-31"), MODEL, BCFG, ENGINE_COSTS, bench,
                    start_value=1_000_000.0, today_sets=cur, overrides=SMALL)
    out = bt.bench_index_only(eng, cal[0], cal[-1])
    assert out["index_only_sessions_in_window"] == [sat] and out["store_sessions_missing_in_file"] == {}
    assert sat not in eng.cal


# ------------------------------------------------------------------ grid criteria and summary
def _bench(n50=0.10, mom=0.12, qual=0.11, dd=-0.15):
    return {"NIFTY 50 TRI": {"status": "ok", "cagr": n50, "max_drawdown": dd},
            "NIFTY200 MOMENTUM 30 TRI": {"status": "ok", "cagr": mom, "max_drawdown": -0.3},
            "NIFTY200 QUALITY 30 TRI": {"status": "ok", "cagr": qual, "max_drawdown": -0.2}}


def _row(label, cagr, dd, share, rc="weekly", h=40, se=0.18, p=20):
    return {"label": label, "post_tax": {"cagr": cagr, "max_drawdown": dd}, "rolling_1y_excess_positive_share": share,
            "settings": {"hold_rank": h, "stop_entry": se, "positions": p, "rank_check": rc}}


def test_cell_criteria_follow_the_spec_thresholds():
    b = _bench()
    assert bt.cell_criteria(_row("a", 0.1201, -0.25, 0.5), b) == {"pass_1_4": True, "failed": [],
                                                                  "excess_cagr_vs_nifty50_tri": 0.0201}
    assert bt.cell_criteria(_row("b", 0.1199, -0.2501, 0.49), b)["failed"] == [1, 3, 4]
    assert bt.cell_criteria(_row("c", 0.105, -0.1, 0.9), _bench(mom=0.13))["failed"] == [1, 2]
    missing = _bench()
    missing["NIFTY200 QUALITY 30 TRI"]["status"] = "MISSING"
    assert bt.cell_criteria(_row("d", 0.5, -0.1, 1.0), missing)["pass_1_4"] is None


def test_grid_summary_counts_and_compares_weekly_with_semi_annual():
    b = _bench()
    rows = [_row("w1", 0.10, -0.2, 0.4), _row("s1", 0.13, -0.2, 0.6, rc="semi-annual"),
            _row("w2", 0.08, -0.2, 0.4, p=25), _row("s2", 0.07, -0.2, 0.4, rc="semi-annual", p=25)]
    for r in rows:
        r["criteria"] = bt.cell_criteria(r, b)
    g = bt.grid_summary(rows)
    assert g["runs"] == 4 and g["pass_criteria_1_4"] == 1 and g["passing_labels"] == ["s1"]
    assert g["best_post_tax_cagr"]["label"] == "s1" and g["worst_post_tax_cagr"]["label"] == "s2"
    ws = g["weekly_vs_semi_annual"]
    assert ws["cells"] == 2 and ws["semi_annual_better_cells"] == 1 and ws["semi_annual_better_in_every_cell"] is False
    assert ws["mean_semi_minus_weekly_cagr"] == pytest.approx((0.03 - 0.01) / 2)


# ------------------------------------------------------------------ report: determinism, additive sections
def test_report_with_past_members_and_vwap_is_deterministic_and_additive(tmp_path):
    def build(name):
        root, uni, info = _past_store(tmp_path, name=name)
        data = bt.Data(root, universe_csv=uni, industry_dirs=[])
        mem, cur = _membership(info, info["sessions"][300])
        return bt.Engine(data, mem, MODEL, BCFG, ENGINE_COSTS, bt.load_benchmarks(None), start_value=1_000_000.0,
                         today_sets=cur, overrides=SMALL)
    e1, e2 = build("d1"), build("d2")
    r1, p1 = bt.run(e1.d.root, tmp_path / "o1", grid="default", engine=e1, log=lambda *a: None)
    r2, p2 = bt.run(e2.d.root, tmp_path / "o2", grid="default", engine=e2, log=lambda *a: None)
    strip = lambda r: {k: v for k, v in r.items() if k not in ("inputs", "inputs_sha256", "run_id", "report_sha256")}  # noqa: E731
    assert bt.canon_json(strip(r1)) == bt.canon_json(strip(r2))
    r3, p3 = bt.run(e1.d.root, tmp_path / "o3", grid="default", engine=e1, log=lambda *a: None)
    assert r3["report_sha256"] == r1["report_sha256"] and p3.read_bytes() == p1.read_bytes()
    # contract 1.1 keys unchanged; W4 sections additive
    for k in ("contract_version", "engine_commit", "config", "benchmarks", "variants", "verdict"):
        assert k in r1
    assert r1["contract_version"] == "1.1" and r1["config"]["execution"] == "next_open"
    ev = r1["execution_variants"]
    assert ev["basis"] == "next_open" and set(ev["t1_vwap"]["variants"]) == set(r1["variants"])
    sec = r1["studies"]["verdict_config"]
    assert len(sec["robustness_t1_vwap"]) == len(sec["robustness"]) == 1
    assert sec["robustness_t1_vwap"][0]["settings"]["execution"] == "t1_vwap"
    assert set(sec["grid_summary"]) == {"next_open", "t1_vwap"}
    sv = r1["survivorship"]
    assert sv["past_members"]["loaded"] == 1 and "PAST_MEMBERS_LOADED:1" in r1["flags"]
    assert sv["member_days_with_prices_from_past_members"] > 0
    assert "PAST_MEMBER_SECTOR_UNCLASSIFIED:1" in r1["flags"]
    assert sec["survivorship_comparison"]["without_past_members_step4_behaviour"]["settings"]["past_members"] is False
