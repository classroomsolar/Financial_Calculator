"""Batch B4, step L.1: the forward paper clock (engine/decision/paper_clock.py; PROJECT_MASTER 10.18 B4-3..B4-6)."""
import copy
import datetime as dt
import hashlib
import json
from pathlib import Path

import pytest

from decision import paper_clock as pc
import validate_latest_json as vlj

ENGINE = Path(__file__).resolve().parents[1]
COSTS = json.loads((ENGINE / "config" / "costs_tax.json").read_text(encoding="utf-8"))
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


def test_config_start_and_no_research_variants():
    assert CFG["start_not_before"] == "2026-12-14"
    assert CFG["research_variants"] == []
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


def test_shadow_not_computed_while_costs_inputs_are_null(tmp_path):
    write_side(tmp_path, run(tmp_path, "2026-12-14"))
    pub = run(tmp_path, "2026-12-18")["public"]
    sh = line(pub, "SHADOW " + N50)
    assert sh["status"] == "NOT_COMPUTED" and sh["return_since_start_pct"] is None
    assert "expense_ratio_pct" in sh["reason"]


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
    assert m12["test2"]["status"] == "NOT_COMPUTED"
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
