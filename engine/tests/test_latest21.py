"""SW-2 (B4-2): the published blocks of latest.json 2.1 - peak staircase (G073 builder), switch-on block (G070 block)
and the separate website/data/price_history.json (G082 part 2). SYNTHETIC data only; every block is additive and a
fault in any of them never stops the run."""
from __future__ import annotations

import copy
import json
import random

import pytest

import decision_helpers as H
import jsonschema_lite
import run_daily
import validate_latest_json as V
from decision import latest21, pipeline, prices
from decision import rules

CONTRACT = json.loads((H.ENGINE.parent / "website" / "data" / "contract_latest_2_1.json").read_text(encoding="utf-8"))


def _dates(n, start=0):
    import datetime as dt
    d0 = dt.date(2022, 1, 3)
    out, d = [], d0
    while len(out) < n + start:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out[start:]


# ---------------------------------------------------------------- G073: the staircase itself
def test_peak_staircase_matches_bruteforce():
    """Random SYNTHETIC series: for EVERY since-date the first staircase point on or after it is the highest close
    since that date (suffix maximum identity), and the points are few."""
    rng = random.Random(20261216)
    for trial in range(60):
        n = rng.randint(1, 400)
        dates = _dates(n)
        level, series = 100.0, []
        for d in dates:
            level *= 1 + rng.gauss(0.0, 0.02) - (0.01 if trial % 7 == 0 else 0.0)   # some trials trend down
            series.append((d, round(max(level, 0.05), 2)))
        if trial % 5 == 0 and n > 3:                                  # ties on purpose
            series[1] = (series[1][0], series[-2][1])
        pts = prices.staircase(series)
        assert [d for d, _ in pts] == sorted(d for d, _ in pts)
        assert all(a[1] > b[1] for a, b in zip(pts, pts[1:]))       # strictly falling: each beats every later one
        assert pts[-1][0] == series[-1][0]                            # the last close is always a point
        for i, (d, _) in enumerate(series):
            want = max(v for _, v in series[i:])
            assert prices.highest_since(pts, d) == want, (trial, d)
        assert prices.highest_since(pts, "2099-01-01") is None


def test_peak_series_applies_read_cash_factors_like_the_engine():
    """G158: each close x the read dividend / rights factors whose ex-date is after it (up to the data date) - the
    same product rules._factor_after uses for the engine's own trailing peak."""
    dates = _dates(6)
    bars = [{"date": d, "close": c} for d, c in zip(dates, [100.0, 104.0, 103.0, 98.0, 99.0, 97.0])]
    read = [{"ex_date": dates[3], "kind": "DIVIDEND", "factor": 0.95}, {"ex_date": dates[5], "kind": "DIVIDEND",
                                                                        "factor": 0.98}]
    s = prices.cash_adjusted_series(bars, read, dates[-1])
    for (d, v), b in zip(s, bars):
        assert v == round(b["close"] * rules._factor_after(read, d, dates[-1]), 2)
    # a later ex-date than the data date is not applied
    s2 = prices.cash_adjusted_series(bars, read, dates[4])
    assert s2[0][1] == round(100.0 * 0.95, 2)


class FakeStore:
    """SYNTHETIC store: entry() flags + adj() bars, the two things the staircase reads."""

    def __init__(self, series: dict, flags: dict | None = None, status: dict | None = None):
        self.series, self.flags, self.status = series, flags or {}, status or {}
        self.unreadable = {}

    def entry(self, sym):
        return {"status": self.status.get(sym, "ok"), "flags": self.flags.get(sym, [])}

    def adj(self, sym):
        return [{"date": d, "close": c} for d, c in self.series.get(sym, [])]

    def raw(self, sym):
        return []

    def file_unreadable(self, sym):
        return None


def test_peak_staircase_skips_flagged_series():
    """G001: an unadjusted demerger or a corporate-action residual starts the staircase at that date (no peak from
    before the false fall); unverified corporate actions or a failed source -> no staircase, reason given."""
    d = _dates(10)
    up = [(x, 100.0 + i) for i, x in enumerate(d)]
    fall = [(x, (200.0 if i < 5 else 100.0) - i) for i, x in enumerate(d)]
    ps = FakeStore({"OK": up, "DEM": fall, "RES": fall, "UNV": up, "BAD": up},
                   flags={"DEM": [f"DEMERGER_UNADJUSTED {d[5]}"], "RES": [f"CA_RESIDUAL_ABOVE_12PCT {d[5]}"],
                          "UNV": ["CORPORATE_ACTIONS_UNVERIFIED"]},
                   status={"BAD": "failed"})
    st = prices.peak_staircases(ps, ["OK", "DEM", "RES", "UNV", "BAD", "NONE"], d[-1])
    assert st["symbols"]["OK"]["from"] == d[0] and st["symbols"]["OK"]["points"] == [(d[-1], 109.0)]
    for sym in ("DEM", "RES"):
        s = st["symbols"][sym]
        assert s["from"] == d[5] and all(p[0] >= d[5] for p in s["points"])
        assert prices.highest_since(s["points"], d[5]) == 95.0          # never the 200 from before the event
    assert set(st["skipped"]) == {"UNV", "BAD", "NONE"}
    assert "CORPORATE_ACTIONS_UNVERIFIED" in st["skipped"]["UNV"]


def test_block_round_trip_and_validator():
    d = _dates(30)
    rng = random.Random(7)
    ser = {s: [(x, round(100 + rng.uniform(-20, 20), 2)) for x in d] for s in ("AAA", "BBB", "CCC")}
    ps = FakeStore(ser)
    block = latest21.peak_staircase_block(prices.peak_staircases(ps, sorted(ser), d[-1]), d[-1])
    assert jsonschema_lite.check(block, CONTRACT["properties"]["peak_staircase"]) == []
    for sym, s in ser.items():
        for i, (x, _) in enumerate(s):
            assert latest21.staircase_highest(block, sym, x) == max(v for _, v in s[i:])
    assert latest21.staircase_highest(block, "AAA", "2000-01-01") is None   # before the store: not checked
    doc = {"data_asof": d[-1], "peak_staircase": block}
    assert V._check_sw2(doc) == []
    bad = copy.deepcopy(doc)
    pts = bad["peak_staircase"]["symbols"]["AAA"]["p"]
    if len(pts) >= 2:
        pts[0][1] = pts[1][1]                                          # not strictly falling
        assert any("strictly falling" in e for e in V._check_sw2(bad))
    bad = copy.deepcopy(doc)
    bad["peak_staircase"]["asof"] = d[-2]
    assert any("data_asof" in e for e in V._check_sw2(bad))
    bad = copy.deepcopy(doc)
    bad["peak_staircase"]["symbols"]["BBB"]["p"].pop()                 # last close missing
    assert any("last point" in e for e in V._check_sw2(bad))


def test_size_cap_is_enforced():
    big = {"asof": "2026-12-04", "basis": "x", "cash_factors_applied": True, "rule": "r", "dates": ["2026-12-04"],
           "symbols": {f"S{i:05d}": {"from": "2026-12-04", "p": [[0, 1.0]]} for i in range(30000)}, "skipped": {}}
    errs = V._check_sw2({"data_asof": "2026-12-04", "peak_staircase": big})
    assert any("size cap" in e for e in errs)


# ---------------------------------------------------------------- engine output
@pytest.fixture(scope="module")
def morning(tmp_path_factory):
    e = H.env(tmp_path_factory.mktemp("sw2"))
    return e, H.run(e)


def test_engine_publishes_the_staircase_for_ranked_and_held_rows(morning):
    e, res = morning
    doc = res["doc"]
    block = doc["peak_staircase"]
    assert block["asof"] == doc["data_asof"] and block["cash_factors_applied"] is True
    ps = prices.PriceStore(e["store"])
    # exact against the store for every published symbol and a spread of since-dates
    for sym in list(block["symbols"])[:8]:
        bars = [b for b in ps.adj(sym) if b["date"] <= doc["data_asof"] and b.get("close")]
        read = prices.cash_adjustments(ps, sym, ps.entry(sym))["read"]
        ser = prices.cash_adjusted_series(bars, read, doc["data_asof"])
        for i in range(0, len(ser), 37):
            assert latest21.staircase_highest(block, sym, ser[i][0]) == max(v for _, v in ser[i:])
    assert set(block["symbols"]) | set(block["skipped"]) >= set(doc["price_history"]["closes"])
    assert doc["pipeline_status"]["sources"]["peak_staircase"]["status"] == "ok"
    assert V.validate(doc, "2.1") == [] and jsonschema_lite.check(doc, CONTRACT) == []


def test_a_staircase_fault_does_not_stop_the_run(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("SYNTHETIC fault")
    monkeypatch.setattr(prices, "peak_staircases", boom)
    doc = H.run(H.env(tmp_path))["doc"]
    assert "peak_staircase" not in doc
    st = doc["pipeline_status"]["sources"]["peak_staircase"]
    assert st["status"] == "failed" and "SYNTHETIC fault" in st["error"]
    assert V.validate(doc, "2.1") == []


# ---------------------------------------------------------------- G070: the switch-on block
EVIDENCE = {"schema": "performance-evidence-1.0", "report": "backtest_SYNTHETIC.json",
            "window": {"from": "2022-12-16", "to": "2026-12-08"},
            "switch_on_test1": {"status": "NOT_MET", "parts": {"beats_nifty50_tri": True, "beats_blend": False}}}


def _clock(t2=None, t3=None, reached=True):
    marks = [{"months": 12, "due_on_or_after": "2027-12-14", "session": "2027-12-14" if reached else None,
              "state": "REACHED" if reached else "NOT_REACHED"},
             {"months": 24, "due_on_or_after": "2028-12-14", "session": "2028-12-14" if reached else None,
              "state": "REACHED" if reached else "NOT_REACHED"}]
    if reached:
        marks[1]["test2"] = t2 or {"status": "PASS"}
        marks[1]["test3"] = t3 or {"status": "PASS"}
    return {"schema": "paper-clock-1", "status": "RUNNING", "start_session": "2026-12-14", "marks": marks}


def test_switch_on_not_met_today():
    b = latest21.switch_on_block(EVIDENCE, _clock(reached=False), "2026-12-04")
    assert b["status"] == "NOT_MET"
    t = {x["id"]: x for x in b["tests"]}
    assert t[1]["status"] == "NOT_MET" and "performance_evidence.json" in t[1]["source"]
    assert t[2]["status"] == "TOO_EARLY" and "2028-12-14" in t[2]["reason"]
    assert t[3]["status"] == "TOO_EARLY"                     # judged with test 2: switch-on cannot come earlier
    assert b["satellite_until_met"] == "EQUITY_SATELLITE_FACTOR_INDEX"
    assert jsonschema_lite.check(b, CONTRACT["properties"]["switch_on"]) == []
    assert V._check_sw2({"data_asof": "2026-12-04", "switch_on": b}) == []


def test_switch_on_met_only_when_all_three_tests_are_met():
    ev = copy.deepcopy(EVIDENCE)
    ev["switch_on_test1"]["status"] = "MET"
    assert latest21.switch_on_block(ev, _clock(), "2028-12-15")["status"] == "MET"
    for t2, t3 in (({"status": "FAIL"}, None), (None, {"status": "FAIL"}), ({"status": "NOT_COMPUTED"}, None)):
        assert latest21.switch_on_block(ev, _clock(t2, t3), "2028-12-15")["status"] == "NOT_MET"
    # missing inputs fail closed (the planner keeps 0% DIY stocks)
    for e2, c2 in ((None, _clock()), (ev, None), ({"schema": "x"}, _clock())):
        b = latest21.switch_on_block(e2, c2, "2028-12-15")
        assert b["status"] == "NOT_MET"


def test_validator_rejects_a_met_status_the_tests_do_not_give():
    b = latest21.switch_on_block(EVIDENCE, _clock(reached=False), "2026-12-04")
    bad = dict(b, status="MET")
    assert any("switch_on.status MET" in e for e in V._check_sw2({"data_asof": "2026-12-04", "switch_on": bad}))
    ev = copy.deepcopy(EVIDENCE)
    ev["switch_on_test1"]["status"] = "MET"
    good = latest21.switch_on_block(ev, _clock(), "2028-12-15")
    doc = {"data_asof": "2028-12-15", "switch_on": good, "performance": {"paper_clock": _clock(reached=False)}}
    assert any("test 2 MET" in e for e in V._check_sw2(doc))


def test_engine_writes_switch_on_and_a_fault_does_not_stop_the_run(morning, tmp_path, monkeypatch):
    doc = morning[1]["doc"]
    b = doc["switch_on"]
    assert b["status"] == "NOT_MET" and [t["id"] for t in b["tests"]] == [1, 2, 3]

    def boom(*a, **k):
        raise RuntimeError("SYNTHETIC fault")
    monkeypatch.setattr(latest21, "switch_on_block", boom)
    d2 = H.run(H.env(tmp_path))["doc"]
    assert d2["switch_on"]["status"] == "NOT_MET" and "not worked out" in d2["switch_on"]["reason"]
    assert V.validate(d2, "2.1") == []


# ---------------------------------------------------------------- G082 part (2): website/data/price_history.json
def test_price_history_file_path():
    from pathlib import Path
    assert run_daily.price_history_path(Path("website/data/latest.json")) == Path("website/data/price_history.json")
    assert run_daily.price_history_path(Path("/tmp/x.json")) == Path("/tmp/x.price_history.json")


def test_dry_run_writes_a_valid_price_history_file_and_drops_the_copy(tmp_path, capsys):
    out = tmp_path / "latest.json"
    assert run_daily.main(["--dry-run", "--now", H.NOW.isoformat(), "--out", str(out)]) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    ph_file = tmp_path / "price_history.json"
    ph = json.loads(ph_file.read_text(encoding="utf-8"))
    assert ph["schema"] == latest21.PRICE_HISTORY_SCHEMA and ph["data_asof"] == doc["data_asof"]
    assert "price_history" not in doc                                 # SW-3d (G082 part 2): the side file is the only copy
    assert ph["generated_at_ist"] == doc["generated_at_ist"]          # the pair key the site checks
    assert ph["price_history"]["dates"] and ph["price_history"]["closes"]
    assert ph["synthetic"] is True
    assert V.validate_price_history(ph, latest=doc) == []
    assert capsys.readouterr().out.rstrip().splitlines()[-1].startswith("PASS ")


def test_validator_rejects_a_bad_price_history_file(tmp_path):
    out = tmp_path / "latest.json"
    assert run_daily.main(["--dry-run", "--now", H.NOW.isoformat(), "--out", str(out)]) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    ph = json.loads((tmp_path / "price_history.json").read_text(encoding="utf-8"))
    bad = copy.deepcopy(ph)
    sym = next(iter(bad["price_history"]["closes"]))
    bad["price_history"]["closes"][sym] = bad["price_history"]["closes"][sym][:-1]
    assert any("one close per date" in e for e in V.validate_price_history(bad))
    bad = dict(ph, data_asof="2026-11-30")
    assert any("data_asof" in e for e in V.validate_price_history(bad, latest=doc))
    bad = dict(ph, generated_at_ist="2026-12-04T10:40:00+05:30")       # SW-3d: another run's file
    assert any("generated_at_ist" in e for e in V.validate_price_history(bad, latest=doc))
    older = dict(doc, price_history=ph["price_history"])               # an older latest.json with its own copy
    assert V.validate_price_history(ph, latest=older) == []
    older = dict(doc, price_history={"dates": [], "closes": {}})
    assert any("differs" in e for e in V.validate_price_history(ph, latest=older))
    bad = copy.deepcopy(ph)
    bad["holdings"] = [{"qty": 5}]
    assert V.validate_price_history(bad)                                # privacy walk
    # the CLI
    p = tmp_path / "ph.json"
    p.write_text(json.dumps(ph), encoding="utf-8")
    assert V.main(["--price-history", str(p), "--latest", str(out)]) == 0
    p.write_text(json.dumps(dict(ph, schema="nope")), encoding="utf-8")
    assert V.main(["--price-history", str(p)]) == 1


def test_a_price_history_write_fault_does_not_stop_the_run(tmp_path, monkeypatch, capsys):
    def boom(*a, **k):
        raise OSError("SYNTHETIC disk full")
    monkeypatch.setattr(latest21, "price_history_doc", boom)
    out = tmp_path / "latest.json"
    assert run_daily.main(["--dry-run", "--now", H.NOW.isoformat(), "--out", str(out)]) == 0
    assert out.exists() and not (tmp_path / "price_history.json").exists()
    text = capsys.readouterr().out
    assert "WARNING price_history.json not written" in text and text.rstrip().splitlines()[-1].startswith("PASS ")


def test_contract_names_the_new_blocks():
    props = CONTRACT["properties"]
    for k in ("peak_staircase", "switch_on", "live_prices"):
        assert k in props and k not in CONTRACT["required"]           # optional, additive: schema stays 2.1
    assert "peak_staircase" in CONTRACT["x-website-reads"]["My Portfolio"]
    assert "live_prices" in CONTRACT["x-website-reads"]["My Portfolio"]
    assert "switch_on" in CONTRACT["x-website-reads"]["Planner"]
    assert "x-price-history-file" in CONTRACT
    assert jsonschema_lite.check({"schema": "nope"}, CONTRACT["x-price-history-file"])


def test_playwright_check_serves_and_checks_price_history(tmp_path):
    """website/tests/playwright_check.py serves the price_history.json the run wrote beside the served latest.json
    and validates it (SW-3d: the page fetches and pairs it - price_history_scenarios in the browser check)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("pwc", H.ENGINE.parent / "website" / "tests" / "playwright_check.py")
    pwc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pwc)
    out = tmp_path / "latest.json"
    assert run_daily.main(["--dry-run", "--now", H.NOW.isoformat(), "--out", str(out)]) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    ph_doc, how = pwc.price_history_for(doc, out)
    assert how == str(tmp_path / "price_history.json") and ph_doc["generated_at_ist"] == doc["generated_at_ist"]
    assert pwc.price_history_for(dict(doc), tmp_path / "other.json")[0] is None          # no side file -> none served
    older, how2 = pwc.price_history_for(dict(doc, price_history=ph_doc["price_history"]), tmp_path / "x.json")
    assert older["price_history"] == ph_doc["price_history"] and "own copy" in how2
    ph = json.dumps(ph_doc).encode()
    srv, base = pwc.serve(json.dumps(doc).encode(), price_history=ph)
    try:
        problems = []
        line = pwc.check_price_history(base, doc, problems)
        assert problems == [] and line.endswith("OK")
        other = copy.deepcopy(doc)
        other["data_asof"] = "2026-11-30"
        assert pwc.check_price_history(base, other, problems).endswith("FAIL") and problems
    finally:
        srv.shutdown()
