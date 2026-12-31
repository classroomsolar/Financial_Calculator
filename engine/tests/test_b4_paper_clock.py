"""Batch B4, step L.1: the forward paper clock (engine/decision/paper_clock.py; PROJECT_MASTER 10.18 B4-3..B4-6)."""
import copy
import datetime as dt
import hashlib
import json
from pathlib import Path

import pytest

import frozen_config as frozen
from decision import paper_clock as pc
import validate_latest_json as vlj

ENGINE = Path(__file__).resolve().parents[1]
COSTS = json.loads((ENGINE / "config" / "costs_tax.json").read_text(encoding="utf-8"))
# the clock below runs into 2027: the fund charges are taken as renewed by then (audit #2 B3: past review_by they are missing)
for _f in [*COSTS["index_fund_tax_shadow"]["funds"].values(), COSTS["index_fund_tax_shadow"].get("scheme_ter") or {}]:
    for _e in _f.values():
        if isinstance(_e, dict) and _e.get("review_by"):
            _e["review_by"] = "2030-12-31"
CFG = pc.load_config()
CAL = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"]
N50, MOM, QUAL = pc.N50_KEY, pc.MOM_KEY, pc.QUAL_KEY


def levels(days=CAL, skip=()):
    out = {N50: {}, MOM: {}, QUAL: {}}
    for i, d in enumerate(days):
        if d in skip:
            continue
        out[N50][d] = 40000.0 * (1 + 0.01 * i)
        out[MOM][d] = 39000.0 * (1 + 0.02 * i)
        out[QUAL][d] = 30000.0 * (1 + 0.005 * i)
    return out


def nav(d):
    return 1_000_000.0 * (1 + 0.001 * CAL.index(d)) if d in CAL else None


def run(tmp_path, asof, persist=True, lv=None, cal=CAL, costs=COSTS, navf=nav, cfg=CFG):
    return pc.build(ledger_dir=tmp_path, calendar=cal, asof=asof, persist=persist, costs=costs, bench_dir=None,
                    nav_at=navf, config=cfg, levels=levels() if lv is None else lv, level_notes={},
                    now=dt.datetime(2026, 12, 14, 20, 0, tzinfo=dt.timezone(dt.timedelta(hours=5, minutes=30))))


def line(public, key):
    return next(x for x in public["lines"] if x["key"] == key)


def write_side(tmp_path, res):
    (tmp_path / pc.FILE).write_text(json.dumps(res["side"]), encoding="utf-8")


def test_config_start_and_lines():
    assert CFG["start_not_before"] == "2026-12-14"
    assert set(CFG["lines"]) == {N50, MOM, QUAL}


def test_not_started_before_the_start_date(tmp_path):
    res = run(tmp_path, "2026-12-11")
    assert res["side"] is None
    assert res["public"]["status"] == "NOT_STARTED" and "2026-12-14" in res["public"]["reason"]


def test_a_non_persisted_run_never_records_the_start(tmp_path):
    res = run(tmp_path, "2026-12-15", persist=False)
    assert res["side"] is None and res["public"]["status"] == "NOT_STARTED"


def test_first_persisted_run_records_the_start_and_it_is_never_moved(tmp_path):
    res = run(tmp_path, "2026-12-15")
    assert res["side"]["start_session"] == "2026-12-15"
    write_side(tmp_path, res)
    cfg = copy.deepcopy(CFG)
    cfg["start_not_before"] = "2026-12-17"            # a later config change does not move a recorded start
    res2 = run(tmp_path, "2026-12-18", cfg=cfg)
    assert res2["side"]["start_session"] == "2026-12-15"
    assert res2["side"]["start_recorded_ist"] == res["side"]["start_recorded_ist"]
    assert [s["date"] for s in res2["side"]["sessions"]] == CAL[1:]


def test_returns_since_start_from_the_levels(tmp_path):
    write_side(tmp_path, run(tmp_path, "2026-12-14"))
    pub = run(tmp_path, "2026-12-18")["public"]
    assert pub["status"] == "RUNNING" and pub["sessions"] == 5
    assert line(pub, N50)["return_since_start_pct"] == pytest.approx(4.0)
    assert line(pub, MOM)["return_since_start_pct"] == pytest.approx(8.0)
    assert line(pub, pc.MODEL_KEY)["return_since_start_pct"] == pytest.approx(0.4)
    b = line(pub, pc.BLEND_KEY)["return_since_start_pct"]
    assert b == pytest.approx(0.5 * 8.0 + 0.5 * 2.0)        # one month, no reset inside the window


def test_a_missing_level_is_missing_never_filled(tmp_path):
    write_side(tmp_path, run(tmp_path, "2026-12-14"))
    pub = run(tmp_path, "2026-12-18", lv=levels(skip=("2026-12-18",)))["public"]
    for k in (N50, MOM, QUAL, pc.BLEND_KEY, "SHADOW " + N50):
        assert line(pub, k)["status"] == "MISSING" and line(pub, k)["return_since_start_pct"] is None
    side = run(tmp_path, "2026-12-18", lv=levels(skip=("2026-12-18",)))["side"]
    assert side["sessions"][-1]["levels"][N50] is None       # stored as missing, not carried forward
    # the start level missing -> every later mark of that line is missing too
    pub2 = run(tmp_path, "2026-12-18", lv=levels(skip=("2026-12-14",)))["public"]
    assert line(pub2, N50)["status"] == "MISSING" and "start" in line(pub2, N50)["reason"]


def test_model_value_missing_is_missing(tmp_path):
    write_side(tmp_path, run(tmp_path, "2026-12-14"))
    pub = run(tmp_path, "2026-12-18", navf=lambda d: None)["public"]
    assert line(pub, pc.MODEL_KEY)["status"] == "MISSING"


def test_valuation_error_never_crashes(tmp_path):
    def boom(d):
        raise ValueError("bad bar")
    res = run(tmp_path, "2026-12-14", navf=boom)
    assert res["side"]["sessions"][0]["model_nav_inr"] is None


def _without_exit_loads():
    """G267 filled the exit loads from each SID (20 Dec 2026); a copy with them null again = a fund still missing one."""
    costs = copy.deepcopy(COSTS)
    for f in costs["index_fund_tax_shadow"]["funds"].values():
        for k in ("exit_load_pct", "exit_load_within_days"):
            f[k].update(value=None, status="MISSING")
    return costs


def test_shadow_not_computed_while_costs_inputs_are_null(tmp_path):
    costs = _without_exit_loads()
    write_side(tmp_path, run(tmp_path, "2026-12-14", costs=costs))
    pub = run(tmp_path, "2026-12-18", costs=costs)["public"]
    sh = line(pub, "SHADOW " + N50)
    assert sh["status"] == "NOT_COMPUTED" and sh["return_since_start_pct"] is None
    assert "exit_load_pct" in sh["reason"]        # an exit load missing -> NOT_COMPUTED (missing, never zero)


def test_shadow_computed_from_the_live_config_once_every_input_is_verified(tmp_path):
    write_side(tmp_path, run(tmp_path, "2026-12-14"))
    pub = run(tmp_path, "2026-12-18")["public"]
    assert line(pub, "SHADOW " + N50)["status"] == "ok"      # G267: TER (AMFI) + exit load (SID) all VERIFIED


def test_shadow_computed_when_inputs_are_filled(tmp_path):
    costs = copy.deepcopy(COSTS)
    for f in costs["index_fund_tax_shadow"]["funds"].values():
        f["expense_ratio_pct"]["value"] = 0.2
        f["exit_load_pct"]["value"] = 0.0
        f["exit_load_within_days"]["value"] = 0
    write_side(tmp_path, run(tmp_path, "2026-12-14", costs=costs))
    pub = run(tmp_path, "2026-12-18", costs=costs)["public"]
    sh = line(pub, "SHADOW " + N50)
    assert sh["status"] == "ok"
    assert 0 < sh["return_since_start_pct"] < 4.0            # below the TRI's 4%: fund cost and investor tax


def test_marks_due_dates_and_reached_mark(tmp_path):
    write_side(tmp_path, run(tmp_path, "2026-12-14"))
    pub = run(tmp_path, "2026-12-18")["public"]
    assert [(m["months"], m["due_on_or_after"], m["state"]) for m in pub["marks"]] == \
        [(12, "2027-12-14", "NOT_REACHED"), (24, "2028-12-14", "NOT_REACHED")]
    cal = CAL + ["2027-12-13", "2027-12-15"]
    lv = levels(days=cal)
    res = pc.build(ledger_dir=tmp_path, calendar=cal, asof="2027-12-15", persist=False, costs=COSTS, bench_dir=None,
                   nav_at=lambda d: 1_000_000.0, config=CFG, levels=lv, level_notes={})
    m12 = res["public"]["marks"][0]
    assert m12["state"] == "REACHED" and m12["session"] == "2027-12-15"     # first session on or after the due date
    assert m12["test2"]["status"] == "TOO_EARLY"          # MB-3: judged at the 24-month mark (main: NOT_COMPUTED)
    assert m12["test2"]["interim"]["status"] == "NOT_COMPUTED"      # no after-tax value given here
    assert res["public"]["marks"][1]["state"] == "NOT_REACHED"


def test_public_block_has_no_levels_no_rupees_and_no_private_keys(tmp_path):
    write_side(tmp_path, run(tmp_path, "2026-12-14"))
    pub = run(tmp_path, "2026-12-18")["public"]
    text = json.dumps(pub)
    assert '"levels"' not in text and "nav_inr" not in text and "40000" not in text
    errors = []
    vlj._walk({"performance": {"paper_clock": pub}}, "", errors)
    assert errors == []


def _bench(tmp_path, body=b"date,tri\n2026-12-14,100.0\n2026-12-15,101.0\n", sha=None, review_by="2027-06-08"):
    d = tmp_path / "bench"
    d.mkdir()
    (d / "n50.csv").write_bytes(body)
    man = {"review_by": review_by, "source": "niftyindices.com",
           "files": {"n50.csv": {"index_name": "NIFTY 50", "kind": "total return index (TRI)",
                                 "sha256": sha or hashlib.sha256(body).hexdigest()}}}
    (d / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    return d


def test_load_levels_reads_the_committed_file_with_its_sha(tmp_path):
    lv, notes = pc.load_levels(_bench(tmp_path), {N50: CFG["lines"][N50], MOM: CFG["lines"][MOM]}, "2026-12-15")
    assert lv[N50] == {"2026-12-14": 100.0, "2026-12-15": 101.0}
    assert lv[MOM] == {} and "no total-return file" in notes[MOM]


def test_load_levels_refuses_a_sha_mismatch_and_an_out_of_date_manifest(tmp_path):
    lv, notes = pc.load_levels(_bench(tmp_path, sha="0" * 64), {N50: CFG["lines"][N50]})
    assert lv[N50] == {} and "sha256" in notes[N50]
    lv2, notes2 = pc.load_levels(tmp_path / "bench", {N50: CFG["lines"][N50]}, "2027-07-01")
    assert lv2[N50] == {} and "out of date" in notes2[N50]


def test_committed_benchmark_files_load():
    lv, notes = pc.load_levels(ENGINE / "config" / "benchmarks", CFG["lines"], "2026-12-08")
    for k in CFG["lines"]:
        assert lv[k].get("2026-12-08"), notes[k]


# ---------------- G126 (B2-3): the model NAV is never hit by an unadjusted demerger ----------------
class _DemStore:
    """SYNTHETIC store: {sym: [(date, open, close)]} plus manifest flags {sym: [...]} (rules.nav reads ps.entry)."""

    def __init__(self, series, flags=None):
        self.s = {k: [{"date": d, "open": o, "close": c, "adj_factor": 1.0} for d, o, c in v] for k, v in series.items()}
        self.flags = flags or {}

    def adj(self, sym):
        return self.s.get(sym, [])

    raw = adj

    def entry(self, sym):
        return {"status": "ok", "flags": list(self.flags.get(sym, []))}


DEM_DAYS = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-14"]
DEM_EX = "2026-12-10"


def _dem_case(flag):
    from decision import rules
    aaa = [(d, 100.0 if d < DEM_EX else 40.0, 100.0 if d < DEM_EX else 40.0) for d in DEM_DAYS]   # false fall
    bbb = [(d, 100.0, 100.0) for d in DEM_DAYS]
    ps = _DemStore({"AAA": aaa, "BBB": bbb}, {"AAA": [f"{flag} {DEM_EX}"]})
    state = {"cash": 780_000.0, "pending": [], "positions": {
        "AAA": {"entry_date": "2026-12-07", "invested_inr": 100_000.0, "fraction": 1.0, "order_id": "a", "sector": "X"},
        "BBB": {"entry_date": "2026-12-07", "invested_inr": 120_000.0, "fraction": 1.0, "order_id": "b", "sector": "Y"}}}
    return rules, ps, state


def test_nav_not_hit_by_unadjusted_demerger():
    """G126: a holding across an unadjusted demerger (no reviewed price-factor row) is valued at its last pre-ex
    close (ESTIMATED_DEMERGER) INSIDE the total, so the false fall is no NAV loss; the paper clock gets the same
    value; another holding's D22d weight = its value / the total including the estimated holding; the gated holding
    itself is never trimmed."""
    rules, ps, state = _dem_case("DEMERGER_UNADJUSTED")
    total, marks = rules.nav(state, ps, "2026-12-14")
    assert total == pytest.approx(780_000.0 + 100_000.0 + 120_000.0)          # main: 940,000 (AAA at 40)
    assert marks["AAA"]["value"] == pytest.approx(100_000.0)
    assert marks["AAA"]["estimated"] == f"ESTIMATED_DEMERGER {DEM_EX}"
    assert "estimated" not in marks["BBB"]
    events = [{"event": "FILL", "order_id": s, "symbol": s, "side": "BUY", "date": "2026-12-07",
               "value_inr": p["invested_inr"], "cost_inr": 0.0, "fraction": 1.0, "adj_open": 100.0,
               "raw_open": 100.0}
              for s, p in state["positions"].items()]
    assert pc.default_nav_at(events, ps, 1_000_000.0)("2026-12-14") == pytest.approx(1_000_000.0)
    sr = json.loads((ENGINE / "config" / "model.json").read_text(encoding="utf-8"))["sell_rules"]
    acts, orders = rules.decide({"asof": "2026-12-14", "execute_at": "2026-12-15", "weekly": False, "paused": False,
                                 "no_new_buys": False, "rows": {}, "flags": {}, "state": state, "ps": ps,
                                 "sell_rules": sr, "start_value": 1_000_000.0, "costs": COSTS,
                                 "label": "SYNTHETIC_TEST_ONLY", "sector_views": [], "calls": {}})
    trims = {o["symbol"]: o for o in orders if o["side"] == "TRIM"}
    assert "AAA" not in trims                                                 # no TRIM on the gated holding
    w = 100 * 120_000.0 / 1_000_000.0                                         # 12% of the total incl. AAA at 100
    assert trims["BBB"]["fraction"] == pytest.approx(round(1 - sr["trim_to_weight_pct"] / w, 6))


def test_nav_with_a_reviewed_factor_row_values_the_adjusted_series_exactly():
    """G126 / G044: once the price-factor row has adjusted the series (flag DEMERGER_ADJUSTED), entry and closes
    move together, so the value is exact - no estimate."""
    rules, ps, state = _dem_case("DEMERGER_ADJUSTED")
    total, marks = rules.nav(state, ps, "2026-12-14")
    assert "estimated" not in marks["AAA"] and marks["AAA"]["value"] == pytest.approx(40_000.0)


# ---------------- MB-3 (B5-3): ledger income (G041), after-tax value and test 2 (G047), variants (G053) ----------------
INC_CAL = ["2026-12-15", "2026-12-22"]
RATE = 0.061449                       # costs_tax.json tbill_91d_cutoff_yield in force from 2026-12-09 (RBI, VERIFIED)


class _IncStore:
    """SYNTHETIC store with manifest entries: {sym: [(date, open, close, adj_factor)]}, dividends {sym: [(ex, Rs)]}."""

    def __init__(self, series, dividends=None, through="2026-12-22", lists=None, flags=None):
        self.s = {k: [{"date": d, "open": o, "close": c, "adj_factor": f} for d, o, c, f in v] for k, v in series.items()}
        self.div = dividends or {}
        self.through = through
        self.lists = set(series) if lists is None else set(lists)   # symbols whose dividend list was fetched
        self.flags = flags or {}

    def adj(self, sym):
        return self.s.get(sym, [])

    def raw(self, sym):
        return [{**b, "open": b["open"] / b["adj_factor"], "close": b["close"] / b["adj_factor"]} for b in self.s.get(sym, [])]

    def entry(self, sym):
        e = {"status": "ok", "flags": list(self.flags.get(sym, [])), "ca_checked_through": self.through}
        if sym in self.lists:
            e["corporate_actions"] = {"status": "ok", "dividend_lookup": {"status": "ok", "target": self.through},
                                      "dividend_events": [{"actionType": "DIVIDEND", "exDate": ex,
                                                           "purpose": f"Dividend - Rs {amt} Per Share"}
                                                          for ex, amt in self.div.get(sym, [])]}
        return e


def _fill(sym, side, date, value, open_=100.0, cost=0.0, fraction=1.0, seq=0, **kw):
    return {"event": "FILL", "order_id": f"{date}:{side}:{sym}", "symbol": sym, "side": side, "date": date,
            "value_inr": value, "cost_inr": cost, "fraction": fraction, "adj_open": open_, "raw_open": open_,
            "seq": seq, **kw}


def _income_case():
    """A: 100 shares, Rs 10 ex 2026-12-20. B: bought before a 1:1 bonus (adj factor 0.5 at the fill, 1.0 after),
    10,000 at adj 100 = 50 raw shares -> 100 raw shares on the ex-date, Rs 10 ex 2026-12-20. C: sold at the 2026-12-22
    open, its Rs 5 ex-date (credited: held at the record date). D: bought at the 2026-12-22 open, its ex-date
    (bought ex-dividend: nothing). Cash after the buys 1,00,000 for 7 calendar days."""
    from decision import ledger as led, rules
    bars = {s: [("2026-12-15", 100.0, 100.0, 1.0), ("2026-12-22", 100.0, 100.0, 1.0)] for s in ("A", "C", "D")}
    bars["B"] = [("2026-12-15", 100.0, 100.0, 0.5), ("2026-12-22", 100.0, 100.0, 1.0)]
    ps = _IncStore(bars, {"A": [("2026-12-20", 10)], "B": [("2026-12-20", 10)], "C": [("2026-12-22", 5)],
                          "D": [("2026-12-22", 7)]})
    events = [_fill("A", "BUY", "2026-12-15", 10_000.0, seq=1), _fill("B", "BUY", "2026-12-15", 10_000.0, seq=2),
              _fill("C", "BUY", "2026-12-15", 10_000.0, seq=3), _fill("C", "SELL", "2026-12-22", 10_000.0, seq=4),
              _fill("D", "BUY", "2026-12-22", 10_000.0, seq=5)]
    return led, rules, ps, events


def test_nav_includes_dividend_and_cash_yield():
    """G041 (with the Step 12 rule): every DIVIDEND row with buy fill < ex-date <= exit fill (or the as-of date) is
    credited per raw share x the split / bonus factor between entry and ex-date; positive idle cash earns the in-force
    91-day T-bill yield for the calendar days from the previous session (backtest W3.5 / 6C-M5). Main: no income."""
    led, rules, ps, events = _income_case()
    inc = rules.store_income(ps, INC_CAL, COSTS, "2026-12-22")
    state = led.replay(events, 130_000.0, income=inc)
    plain = led.replay(events, 130_000.0)
    interest = 100_000.0 * RATE * 7 / 365
    assert interest == pytest.approx(117.85, abs=0.005)
    i = state["income"]
    assert i["interest_inr"] == pytest.approx(interest, abs=1e-6)
    assert i["dividends_inr"] == pytest.approx(1_000.0 + 1_000.0 + 500.0)       # A, B (2x raw shares), C; not D
    assert {(c["symbol"], c["ex_date"]) for c in i["credits"]} == {("A", "2026-12-20"), ("B", "2026-12-20"),
                                                                    ("C", "2026-12-22")}
    b = next(c for c in i["credits"] if c["symbol"] == "B")
    assert b["raw_shares"] == pytest.approx(100.0)                              # 50 at the fill x the 1:1 bonus
    assert state["cash"] - plain["cash"] == pytest.approx(2_500.0 + interest, abs=1e-6)
    total, _ = rules.nav(state, ps, "2026-12-22")
    total0, _ = rules.nav(plain, ps, "2026-12-22")
    assert total - total0 == pytest.approx(2_617.85, abs=0.01)
    # the paper clock gets the same value
    nav_at = pc.default_nav_at(events, ps, 130_000.0, calendar=INC_CAL, costs=COSTS)
    assert nav_at("2026-12-22") == pytest.approx(total)
    assert nav_at("2026-12-15") == pytest.approx(rules.nav(led.replay(events[:3], 130_000.0), ps, "2026-12-15")[0])


def test_income_without_data_is_flagged_never_guessed():
    """A held stock with no dividend list (or a list that ends before the session) -> DIVIDENDS_NOT_INCLUDED, no
    credit; no sourced T-bill yield on a day -> CASH_YIELD_NOT_SOURCED, no interest (missing, never a guess)."""
    led, rules, ps, events = _income_case()
    ps.lists = {"B", "C", "D"}                                                  # A: no dividend list in the store
    costs = json.loads(json.dumps(COSTS))
    costs["risk_free_and_cash_yield"]["tbill_91d_cutoff_yield"] = []
    costs["risk_free_and_cash_yield"]["_history_file"] = None
    inc = rules.store_income(ps, INC_CAL, costs, "2026-12-22")
    i = led.replay(events, 130_000.0, income=inc)["income"]
    assert i["interest_inr"] == 0.0
    assert i["dividends_inr"] == pytest.approx(1_500.0)
    assert "DIVIDENDS_NOT_INCLUDED:A" in i["flags"] and "CASH_YIELD_NOT_SOURCED" in i["flags"]
    assert i["dividends_missing"]["A"]["reason"] == "no dividend rows in the store"
    ps.lists, ps.through = {"A", "B", "C", "D"}, "2026-12-15"                  # the lookup ends before the session
    i2 = led.replay(events, 130_000.0, income=rules.store_income(ps, INC_CAL, COSTS, "2026-12-22"))["income"]
    assert i2["dividends_inr"] == 0.0 and "DIVIDENDS_NOT_INCLUDED:A" in i2["flags"]


def _with_unparsed_rows(ps, extra):
    """Add NSE DIVIDEND rows whose purpose prints no 'Rs <n> Per Share' amount ({sym: [(ex, purpose)]})."""
    base = ps.entry

    def entry(sym):
        e = base(sym)
        for ex, purpose in extra.get(sym, ()):
            e["corporate_actions"]["dividend_events"].append({"actionType": "DIVIDEND", "exDate": ex,
                                                              "purpose": purpose})
        return e
    ps.entry = entry
    return ps


def test_unparsed_dividend_of_a_held_stock_is_flagged_never_silent():
    """AR-D32 (Check 2; D112 (1), G041): a dividend row the replay cannot read for a HELD stock is flagged
    DIVIDEND_AMOUNT_UNPARSED:<sym> (one per symbol, the row kept once per symbol / ex-date), as the backtest does;
    a row for a stock NOT held on its ex-date stays silent (no income is due on it)."""
    led, rules, ps, events = _income_case()
    _with_unparsed_rows(ps, {"A": [("2026-12-18", "Distribution"), ("2026-12-18", "Distribution")],   # held, twice
                             "D": [("2026-12-18", "Distribution")]})          # D is bought only on 2026-12-22
    i = led.replay(events, 130_000.0, income=rules.store_income(ps, INC_CAL, COSTS, "2026-12-22"))["income"]
    assert "DIVIDEND_AMOUNT_UNPARSED:A" in i["flags"]
    assert not any(f.startswith("DIVIDEND_AMOUNT_UNPARSED:D") for f in i["flags"])
    assert i["unparsed"] == [{"symbol": "A", "exDate": "2026-12-18", "purpose": "Distribution"}]
    assert i["dividends_inr"] == pytest.approx(2_500.0)                         # the readable rows still credited


def test_replay_without_income_is_unchanged():
    led, rules, ps, events = _income_case()
    st = led.replay(events, 130_000.0)
    assert "income" not in st and st["cash"] == pytest.approx(100_000.0 + 10_000.0 - 10_000.0)


def test_dividend_helpers_live_in_one_shared_module():
    """G041: the dividend reading (6C-M1) and the share-basis factor rule are one shared module, used by the backtest
    and the ledger replay."""
    from universe import dividends
    import backtest
    assert backtest.dividend_events is dividends.dividend_events
    assert backtest.dividend_amount is dividends.dividend_amount
    fac = {"2026-12-15": 0.5, "2026-12-22": 1.0}
    ds = sorted(fac)
    assert dividends.factor_on(fac, ds, "2026-12-15") == 0.5          # the day's bar
    assert dividends.factor_on(fac, ds, "2026-12-20") == 1.0          # else the first bar after (post-ex basis)
    assert dividends.factor_on(fac, ds, "2026-12-30") == 1.0          # else the last bar before
    assert dividends.factor_on(fac, ds, "2026-12-01") == 0.5
    assert dividends.factor_on({}, [], "2026-12-01") == 1.0


def _tc(side, value, day, bucket="top_100"):
    import costs_tax
    return costs_tax.trade_cost(side, value, day, liquidity_bucket=bucket, constants=COSTS)


def test_after_tax_value_known_answer():
    """G047 / ST7-9 / BA-1: model after-tax value = pre-tax NAV - sell charges of redeeming the open lots at the mark
    (conservative slippage bucket rank_101_200) - capital-gains tax (costs_tax.fy_tax) - slab tax on dividends and
    idle-cash interest (slab + surcharge, + cess). Default slab 30%, surcharge 0, cess 4% (costs_tax.json)."""
    from decision import ledger as led, rules
    bars = {"A": [("2026-12-15", 100.0, 100.0, 1.0), ("2026-12-22", 110.0, 110.0, 1.0)]}
    ps = _IncStore(bars, {"A": [("2026-12-20", 10)]})
    buy = _tc("buy", 100_000.0, "2026-12-15")
    events = [_fill("A", "BUY", "2026-12-15", 100_000.0, cost=round(buy["total_inr"], 2), seq=1)]
    start = 200_000.0
    at = pc.default_after_tax_at(events, ps, start, calendar=INC_CAL, costs=COSTS)
    res = at("2026-12-22")
    cash = start - 100_000.0 - round(buy["total_inr"], 2)
    interest = cash * RATE * 7 / 365
    # 1,00,000 at Rs 100 = 1,000 shares -> Rs 10 x 1,000 = Rs 10,000 of dividends
    nav = cash + interest + 10_000.0 + 110_000.0
    sell = _tc("sell", 110_000.0, "2026-12-22", "rank_101_200")
    gain = 110_000.0 - (sell["total_inr"] - sell["stt_inr"]) - (100_000.0 + round(buy["total_inr"], 2) - buy["stt_inr"])
    cg_tax = gain * 0.20 * 1.04                                # short-term (held 7 days), 20% from 23 Jul 2024, cess 4%
    income_tax = (10_000.0 + interest) * 0.30 * 1.04
    assert res["status"] == "ok"
    assert res["pre_tax_nav_inr"] == pytest.approx(nav, abs=0.01)
    assert res["redemption_charges_inr"] == pytest.approx(sell["total_inr"], abs=0.01)
    assert res["capital_gains_tax_inr"] == pytest.approx(cg_tax, abs=0.01)
    assert res["income_tax_inr"] == pytest.approx(income_tax, abs=0.01)
    assert res["value_inr"] == pytest.approx(nav - sell["total_inr"] - cg_tax - income_tax, abs=0.02)


def test_after_tax_value_carries_losses_forward_to_the_redemption():
    """G047 Step 12: FY taxes chained with carry-forward (fy_tax carried_stcl / carried_ltcl) through the redemption
    at the mark. A short-term loss realised in FY 2026-27 lowers the tax on redeeming an open lot in FY 2027-28."""
    from decision import ledger as led, rules
    cal = ["2026-12-15", "2027-01-15", "2027-05-03"]
    bars = {"L": [("2026-12-15", 100.0, 100.0, 1.0), ("2027-01-15", 80.0, 80.0, 1.0), ("2027-05-03", 80.0, 80.0, 1.0)],
            "W": [("2026-12-15", 100.0, 100.0, 1.0), ("2027-01-15", 100.0, 100.0, 1.0), ("2027-05-03", 150.0, 150.0, 1.0)]}
    ps = _IncStore(bars, {}, through="2027-05-03")
    events = [_fill("L", "BUY", "2026-12-15", 100_000.0, seq=1), _fill("W", "BUY", "2026-12-15", 100_000.0, seq=2),
              _fill("L", "SELL", "2027-01-15", 80_000.0, open_=80.0, seq=3)]
    costs = json.loads(json.dumps(frozen.costs()))             # the rates that end on 31 Mar 2027, not renewed (P8-1)
    for k in ("tbill_91d_cutoff_yield",):
        costs["risk_free_and_cash_yield"][k] = []
    costs["risk_free_and_cash_yield"]["_history_file"] = None
    at = pc.default_after_tax_at(events, ps, 300_000.0, calendar=cal, costs=costs)
    res = at("2027-05-03")
    import costs_tax
    s1 = costs_tax.trade_cost("sell", 80_000.0, "2027-01-15", constants=costs)
    b = costs_tax.trade_cost("buy", 100_000.0, "2026-12-15", constants=costs)
    loss = 80_000.0 - (0.0 - s1["stt_inr"]) - (100_000.0 + 0.0 - b["stt_inr"])     # fills booked with cost 0 here
    s2 = costs_tax.trade_cost("sell", 150_000.0, "2027-05-03", liquidity_bucket="rank_101_200", constants=costs)
    gain = 150_000.0 - (s2["total_inr"] - s2["stt_inr"]) - (100_000.0 + 0.0 - b["stt_inr"])
    assert loss < 0
    # FY 2027-28 rates: the 2027-03-31 entries are past their date -> flagged, still the last value in force
    assert res["capital_gains_tax_inr"] == pytest.approx((gain + loss) * 0.20 * 1.04, abs=0.01)
    assert any(f.startswith("EXPIRED_RATE:") for f in res["flags"])
    assert res["fy"]["FY2026-27"]["carry_forward_stcl"] == pytest.approx(-loss, abs=0.01)


# ---- D39 test 2, test 3, 12-month warning, 24-month sunset (G047) ----
def _months(start, n):
    return [pc.add_months(dt.date.fromisoformat(start), i).isoformat() for i in range(n + 1)]


LONG_CAL = _months("2026-12-14", 24)


def _filled_costs():
    costs = copy.deepcopy(COSTS)
    for f in costs["index_fund_tax_shadow"]["funds"].values():
        f["expense_ratio_pct"]["value"] = 0.3
        f["exit_load_pct"]["value"] = 0.0
        f["exit_load_within_days"]["value"] = 0
    return costs


def _long_levels(growth_mom=0.01, growth_qual=0.01):
    out = {N50: {}, MOM: {}, QUAL: {}}
    for i, d in enumerate(LONG_CAL):
        out[N50][d] = 20000.0 * (1.008 ** i)
        out[MOM][d] = 30000.0 * ((1 + growth_mom) ** i)
        out[QUAL][d] = 25000.0 * ((1 + growth_qual) ** i)
    return out


def _long_run(tmp_path, at_growth, costs=None, asof=None, crit=None, reviewed=None):
    cfg = copy.deepcopy(CFG)
    if crit is not None:
        cfg["switch_on"]["test3"]["critical_bugs"] = crit
    cfg["switch_on"]["test3"]["reviewed_on"] = reviewed
    navf = lambda d: 1_000_000.0 * (1.012 ** LONG_CAL.index(d)) if d in LONG_CAL else None
    atf = lambda d: {"status": "ok", "value_inr": 1_000_000.0 * ((1 + at_growth) ** LONG_CAL.index(d)), "flags": []} \
        if d in LONG_CAL else None
    (tmp_path / pc.FILE).write_text(json.dumps({"start_session": LONG_CAL[0], "start_recorded_ist": "x"}),
                                    encoding="utf-8")
    return pc.build(ledger_dir=tmp_path, calendar=LONG_CAL, asof=asof or LONG_CAL[-1], persist=False,
                    costs=costs or _filled_costs(), bench_dir=None, nav_at=navf, after_tax_at=atf, config=cfg,
                    levels=_long_levels(), level_notes={})["public"]


def test_test2_computed_with_after_tax_value(tmp_path):
    """G047: D39 test 2 at the 24-month mark compares the model's after-tax value with the 50/50 Momentum 30 +
    Quality 30 index-fund tax shadow (bought at the model's start value, held, redeemed once): PASS needs an excess
    of at least +1.5% a year AND ahead in at least 5 of 8 quarters (main: status NOT_COMPUTED)."""
    pub = _long_run(tmp_path, at_growth=0.02)                       # ~26.8%/yr after tax vs the shadow's ~12%
    m24 = next(m for m in pub["marks"] if m["months"] == 24)
    t2 = m24["test2"]
    assert t2["status"] == "PASS", t2
    assert t2["excess_pct_per_year"] >= 1.5 and t2["quarters_ahead"] == 8 and len(t2["quarters"]) == 8
    assert m24["sunset"]["status"] == "NOT_TRIGGERED"
    weak = _long_run(tmp_path, at_growth=0.005)                     # trails the shadow
    w24 = next(m for m in weak["marks"] if m["months"] == 24)
    assert w24["test2"]["status"] == "FAIL" and w24["test2"]["quarters_ahead"] == 0
    assert w24["sunset"]["status"] == "RETIRE_RECOMMENDED"
    m12 = next(m for m in weak["marks"] if m["months"] == 12)
    assert m12["early_warning"]["state"] == "BEHIND" and m12["early_warning"]["gap_pct_points"] < 0
    assert m12["test2"]["status"] == "TOO_EARLY"


def test_lines_at_the_last_common_session(tmp_path):
    """Audit 02-7: the index files are refreshed weekly, so on 9 of 10 published lists every comparison line was MISSING.
    The last session with all levels is published with its date, the model's return of the same day beside it."""
    write_side(tmp_path, run(tmp_path, "2026-12-14"))
    pub = run(tmp_path, "2026-12-18", lv=levels(days=CAL[:3]))["public"]       # levels only up to 16 Dec
    assert line(pub, pc.MODEL_KEY)["status"] == "ok" and line(pub, N50)["status"] == "MISSING"
    assert line(pub, N50)["return_since_start_pct"] is None                     # never carried forward
    lc = pub["lines_common"]
    assert lc["session"] == "2026-12-16"
    got = {x["key"]: x["return_since_start_pct"] for x in lc["lines"]}
    assert got[N50] == pytest.approx(2.0) and got[pc.MODEL_KEY] == pytest.approx(0.2)
    assert line(pub, N50)["reason"].startswith("last comparison, 2026-12-16: +2.00% (model +0.20% on that day); ")
    # every level there: the common session is the last one and no reason is added
    full = run(tmp_path, "2026-12-18")["public"]
    assert full["lines_common"]["session"] == "2026-12-18" and line(full, N50)["reason"] is None
    # no session with every level: nothing to show, nothing invented
    none = run(tmp_path, "2026-12-18", lv={N50: {}, MOM: {}, QUAL: {}})["public"]
    assert none["lines_common"] is None and "last comparison" not in str(none["lines"])


def test_quarter_one_uses_the_same_start_basis(tmp_path):
    """Audit 02-10: the model's first quarter is measured from its start NAV, the value the shadow funds were bought
    with. An after-tax value that already starts 1% lower (selling charges) must show that 1% in quarter 1."""
    cfg = copy.deepcopy(CFG)
    navf = lambda d: 1_000_000.0 if d in LONG_CAL else None
    atf = lambda d: {"status": "ok", "value_inr": 990_000.0, "flags": []} if d in LONG_CAL else None
    (tmp_path / pc.FILE).write_text(json.dumps({"start_session": LONG_CAL[0], "start_recorded_ist": "x"}), encoding="utf-8")
    pub = pc.build(ledger_dir=tmp_path, calendar=LONG_CAL, asof=LONG_CAL[-1], persist=False, costs=_filled_costs(),
                   bench_dir=None, nav_at=navf, after_tax_at=atf, config=cfg, levels=_long_levels(), level_notes={})["public"]
    t2 = next(m for m in pub["marks"] if m["months"] == 24)["test2"]
    assert t2["quarters"][0]["model_after_tax_pct"] == pytest.approx(-1.0)
    assert t2["quarters"][1]["model_after_tax_pct"] == pytest.approx(0.0)


def test_test2_not_computed_while_the_shadow_inputs_are_null(tmp_path):
    pub = _long_run(tmp_path, at_growth=0.02, costs=_without_exit_loads())
    t2 = next(m for m in pub["marks"] if m["months"] == 24)["test2"]
    assert t2["status"] == "NOT_COMPUTED" and "exit_load_pct" in t2["reason"]     # an exit load missing (G267 copy)


def test_test3_needs_a_reviewed_critical_bug_list(tmp_path):
    """D39 test 3: no critical bug open or fixed in the trailing 90 days, from the dated list in paper_clock.json;
    a list not reviewed on or after the mark session gives NOT_COMPUTED (fail closed, never a silent pass)."""
    pub = _long_run(tmp_path, at_growth=0.02)
    assert next(m for m in pub["marks"] if m["months"] == 24)["test3"]["status"] == "NOT_COMPUTED"
    ok = _long_run(tmp_path, at_growth=0.02, crit=[], reviewed=LONG_CAL[-1])
    assert next(m for m in ok["marks"] if m["months"] == 24)["test3"]["status"] == "PASS"
    bad = _long_run(tmp_path, at_growth=0.02, reviewed=LONG_CAL[-1],
                    crit=[{"id": "G999", "opened": "2028-09-01", "fixed": "2028-10-01", "source": "test"}])
    t3 = next(m for m in bad["marks"] if m["months"] == 24)["test3"]
    assert t3["status"] == "FAIL" and t3["within_90_days"] == ["G999"]


def test_after_tax_lines_in_the_public_block(tmp_path):
    """The public block gets the model's after-tax return and the 50/50 shadow's (percent only, no rupees)."""
    pub = _long_run(tmp_path, at_growth=0.02, asof=LONG_CAL[3])
    keys = {x["key"]: x for x in pub["lines"]}
    assert keys[pc.MODEL_AFTER_TAX_KEY]["return_since_start_pct"] == pytest.approx(100 * (1.02 ** 3 - 1), abs=1e-3)
    assert keys[pc.SHADOW_PAIR_KEY]["status"] == "ok"
    assert "value_inr" not in json.dumps(pub) and "nav_inr" not in json.dumps(pub)


def test_shadow_lines_are_valued_at_the_model_start_value(tmp_path):
    """The index-fund shadow is worked out on the model's own start value (about Rs 10 lakh), so the yearly LTCG
    exemption has its real weight (on a start of 100 it swallowed every long-term gain)."""
    pub = _long_run(tmp_path, at_growth=0.02)
    keys = {x["key"]: x for x in pub["lines"]}
    tri = keys[MOM]["return_since_start_pct"]
    sh = keys["SHADOW " + MOM]["return_since_start_pct"]
    assert sh < tri - 1.0          # fund cost + LTCG above the exemption at the Rs 10 lakh scale


def test_variants_registered_and_marked(tmp_path):
    """G053 (D67, D82 #7): the five approved research variants are registered in paper_clock.json with their
    registration date; the clock lists each one and marks it MISSING until its own replay exists (RN-2)."""
    vs = CFG["research_variants"]
    assert 3 <= len(vs) <= 5
    assert [v["family"] for v in vs] == [1, 2, 3, 4, 5]
    for v in vs:
        assert v["registered_on"] == "2026-12-16" and v["approved"].startswith("D82 #7")
        assert v["id"] and v["rule"] and v["status"] == "REGISTERED"
    assert "at most 2" not in json.dumps(CFG)
    write_side(tmp_path, run(tmp_path, "2026-12-14"))
    pub = run(tmp_path, "2026-12-18")["public"]
    marks = {v["id"]: v for v in pub["research_variants"]}
    assert set(marks) == {v["id"] for v in vs}
    for v in marks.values():          # RN-2: no market-data store given to this build -> no replay, MISSING
        assert v["mark_status"] == "MISSING" and "RN-2" in v["reason"] and "store" in v["reason"]


def test_a_fault_in_income_never_stops_the_replay(capsys):
    """Lead review (MB-3): an exception while deriving income gives the plain replay plus INCOME_ERROR, never a
    failed daily run."""
    led, rules, ps, events = _income_case()

    class Broken:
        asof = "2026-12-22"
        sessions = property(lambda self: (_ for _ in ()).throw(RuntimeError("bad store")))
    st = led.replay(events, 130_000.0, income=Broken())
    plain = led.replay(events, 130_000.0)
    assert st["cash"] == plain["cash"] and st["positions"].keys() == plain["positions"].keys()
    assert st["income"]["flags"] == ["INCOME_ERROR"] and st["income"]["dividends_inr"] == 0.0
    assert "model income replay failed" in capsys.readouterr().out


# ---------------- RN-2 (G053 engines): each registered variant replayed with its own rule from registered_on ----------
def _variant_engine(tmp_path):
    import backtest as bt
    import costs_tax
    import index_history
    from tests import backtest_fixtures as fx
    root = tmp_path / "store"
    info = fx.write_store(root, n_syms=30, n_sessions=420, start="2025-06-02")
    uni = fx.write_universe(tmp_path / "universe.csv", info["symbols"])
    data = bt.Data(root, universe_csv=uni)
    cur = fx.current_sets(info["symbols"])
    mem = index_history.Membership(fx.membership_doc(None), cur, "2099-12-31")
    model = json.loads(bt.MODEL.read_text(encoding="utf-8"))
    bcfg = json.loads(bt.CONFIG.read_text(encoding="utf-8"))
    eng = bt.Engine(data, mem, model, bcfg, fx.costs_without_tbill_history(costs_tax.load_constants()),
                    bt.load_benchmarks(None), start_value=1_000_000.0, today_sets=cur,
                    overrides={"min_universe": 1, "regime": "off"})
    return eng, info


def _cfg_with(reg_dates):
    cfg = copy.deepcopy(CFG)
    for v, d in zip(cfg["research_variants"], reg_dates):
        v["registered_on"] = d
    return cfg


def test_variants_marked_from_registration_date(tmp_path):
    import backtest as bt
    eng, info = _variant_engine(tmp_path)
    cal = info["sessions"]
    reg = cal[300]
    later = (dt.date.fromisoformat(cal[350]) + dt.timedelta(days=1)).isoformat()    # a weekend-safe later date
    asof = cal[380]
    cfg = _cfg_with([reg, reg, reg, later, "2099-01-01"])
    marks = {m["id"]: m for m in pc.mark_variants({"asof": asof}, cfg["research_variants"], eng)}
    v1 = marks["V1_NSE_EXACT_MOMENTUM"]
    assert v1["mark_status"] == "RUNNING" and v1["start_session"] == reg and v1["last_session"] == asof
    first_later = next(d for d in cal if d >= later)
    assert marks["V4_QUALITY_GATE_CONTINUOUS"]["start_session"] == first_later
    assert marks["V5_ALPHA_LOWVOL_PRICE_ONLY"]["mark_status"] == "NOT_STARTED"
    assert marks["V5_ALPHA_LOWVOL_PRICE_ONLY"]["return_since_start_pct"] is None
    # the mark is the variant's own replay (pre-tax, after costs) on [registration session, as-of] - same engine
    st = bt.Settings({**bt.default_settings(eng.model), **eng.overrides, **bt.FAMILIES["f3_no_stop"]["settings"]})
    eng.set_window(reg, asof)
    c = eng.simulate(st, pay_tax=False, record_trades=False)["curve"]
    v3 = marks["V3_NO_FIXED_STOP"]
    assert v3["return_since_start_pct"] == round(100 * (c[-1][1] / c[0][1] - 1), 4)
    assert v3["model_replay_return_pct"] is not None and v3["excess_pct_points"] == round(
        v3["return_since_start_pct"] - v3["model_replay_return_pct"], 4)
    assert v3["research_only"] is True and "never a ledger order" in v3["note"]
    assert not list(tmp_path.glob("**/ledger.jsonl"))                     # no ledger file is ever written


def test_variant_settings_match_the_backtest_families():
    import backtest as bt
    by_id = {f["variant_id"]: k for k, f in bt.FAMILIES.items() if f.get("variant_id")}
    for v in CFG["research_variants"]:
        assert v["family"] == bt.FAMILIES[by_id[v["id"]]]["family"]
        assert v["replay"] == {"backtest_family": by_id[v["id"]]}


def test_a_fault_in_the_variant_replay_never_stops_the_clock(tmp_path):
    """Lead review: an exception while building or running the variant replay marks every variant MISSING with the
    reason; the clock still runs and the daily run is never stopped."""
    def broken():
        raise RuntimeError("store unreadable")
    write_side(tmp_path, run(tmp_path, "2026-12-14"))
    res = pc.build(ledger_dir=tmp_path, calendar=CAL, asof="2026-12-18", persist=False, costs=COSTS, bench_dir=None,
                   nav_at=nav, config=CFG, levels=levels(), level_notes={}, variant_engine=broken)
    pub = res["public"]
    assert pub["status"] == "RUNNING"
    for v in pub["research_variants"]:
        assert v["mark_status"] == "MISSING" and "store unreadable" in v["reason"]
    marks = pc.mark_variants({"asof": "2026-12-18"}, CFG["research_variants"], broken)
    assert all(m["mark_status"] == "MISSING" for m in marks)
