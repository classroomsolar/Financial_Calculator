"""Step 3 stage 4: latest.json schema 2.1 (website contract), validator 2.1, tax constants, assembly.
SYNTHETIC data only."""
import copy
import importlib.util
import json

import pytest

from decision_helpers import ASOF, COSTS, ENGINE, MODEL, NOW, by_symbol, env, run
import jsonschema_lite
import run_daily
import validate_latest_json as v
from decision import latest21, pipeline

SITE = ENGINE.parent / "website"
CONTRACT = json.loads((SITE / "data" / "contract_latest_2_1.json").read_text())
# FIXTURE: the schema-2.0 latest.json committed at a440352 (7 Dec 2026), copied byte for byte. The live
# website/data/latest.json is rewritten by the daily job, so no test may assume its schema or content.
LATEST_2_0_FIXTURE = ENGINE / "tests" / "fixtures" / "latest_2_0" / "FIXTURE_latest_2_0_from_a440352.json"


@pytest.fixture(scope="module")
def morning(tmp_path_factory):
    e = env(tmp_path_factory.mktemp("l21"))
    return e, run(e)


def test_engine_output_validates_against_the_website_contract(morning):
    e, res = morning
    doc = res["doc"]
    assert jsonschema_lite.check(doc, CONTRACT) == []
    assert v.validate(doc, require_version="2.1") == []
    for k in CONTRACT["required"]:
        assert k in doc


def test_dry_run_output_validates_against_the_website_contract(tmp_path, capsys):
    out = tmp_path / "latest.json"
    assert run_daily.main(["--dry-run", "--now", NOW.isoformat(), "--out", str(out)]) == 0
    doc = json.loads(out.read_text())
    assert jsonschema_lite.check(doc, CONTRACT) == []
    assert doc["schema_version"] == "2.1" and doc["synthetic"] is True
    assert capsys.readouterr().out.rstrip().splitlines()[-1].startswith("PASS ")


def test_sample_file_passes_the_lite_checker_too():
    s = json.loads((SITE / "data" / "sample_latest_2_1.json").read_text())
    assert jsonschema_lite.check(s, CONTRACT) == []


def test_lite_checker_catches_what_matters():
    assert jsonschema_lite.check(True, {"type": "integer"})                     # a bool is not an integer
    assert not jsonschema_lite.check(None, {"type": ["integer", "null"]})
    assert jsonschema_lite.check({"a": 1}, {"type": "object", "additionalProperties": False})
    assert jsonschema_lite.check("x", {"anyOf": [{"type": "integer"}, {"type": "null"}]})
    assert jsonschema_lite.check([1], {"type": "array", "minItems": 2})
    assert jsonschema_lite.check("2026-1-1", {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"})


def test_tax_constants_are_resolved_like_the_website_sample():
    spec = importlib.util.spec_from_file_location("make_sample_data", SITE / "tests" / "make_sample_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    import costs_tax                                  # both sides read the LIVE file (the helper's COSTS is frozen)
    live = costs_tax.load_constants()
    for day in ("2024-07-22", "2024-07-23", "2026-02-27", "2026-03-02", "2026-12-04", "2027-01-04"):
        assert latest21.tax_constants_for(day, live) == mod.tax_constants_for(day), day
    assert latest21.TAX_KEYS == mod.TAX_KEYS


def test_sections_the_website_reads(morning):
    e, res = morning
    doc = res["doc"]
    assert doc["tax_constants"]["resolved_for"] == ASOF.isoformat()
    assert doc["sell_rules"] == {**{k: MODEL["sell_rules"][k] for k in latest21.SELL_RULE_KEYS},
                                 "profit_review_goal_daily_pct": MODEL["profit_review"]["goal_daily_pct"],
                                 "min_order_value_inr": MODEL["min_order_value_inr"]["value"]}      # P10-6
    assert doc["performance"]["status"] == "NOT_AVAILABLE" and "TRI" in doc["performance"]["reason"]
    assert doc["paused"] is False and doc["paused_reason"] is None
    fresh = dict(doc["freshness"])
    notes = fresh.pop("notes")                       # additive (audit batch 3, CODE-11): amber notes, block nothing
    assert fresh == {"expected_session": "2026-12-04", "data_asof": "2026-12-04", "is_stale": False,
                     "stale_reasons": [], "no_new_buys": False, "no_new_buys_reasons": []}
    assert [n["code"] for n in notes] == ["HOLIDAY_LIST_MISSING_2027"]      # 7 Dec 2026: no 2027 list yet
    ph = doc["price_history"]
    assert len(ph["dates"]) == MODEL["price_history_sessions"] and "SYN001" in ph["closes"]
    w = {r["symbol"]: r for r in doc["watchlist"]}
    assert w["SYN010"]["corporate_actions"]["events"] == [{"ex_date": w["SYN010"]["corporate_actions"]["events"][0]["ex_date"],
                                                           "kind": "BONUS", "factor": 0.5}]
    assert "corporate_actions" not in w["SYNCAUNV"]
    assert w["SYNILQ01"]["decision"] == "AVOID" and w["SYNILQ01"]["reasons"] == ["LIQUIDITY_BOTTOM_10PCT"]
    assert w["SYNLENDX"]["reasons"] == ["LENDER_TYPE_UNRESOLVED"]
    assert w["SYNFLAG"]["triage_inputs"]["red_flags"] == ["auditor_resignation"]
    assert w["SYN001"]["name"] == "Synthetic Co 001 Ltd" and w["SYN001"]["sector"]
    assert doc["market_outlook"]["stance"] == "POSITIVE" and doc["newspapers"]["date"] == "2026-12-07"
    assert {r["symbol"] for r in doc["red_flags"]} == {"SYNFLAG", "SYNSUSP", "SYN099", "SYN105", "SYN100"}
    assert doc["pipeline_status"]["sources"]["paper_ledger"]["status"] == "ok"


def test_all_action_kinds_appear_in_the_synthetic_morning(morning):
    e, res = morning
    a = by_symbol(res["doc"]["actions"])
    assert (a["SYNCRASH"]["action"], a["SYNCRASH"]["rule"]) == ("SELL", "D22b")
    assert (a["SYNFLAG"]["action"], a["SYNFLAG"]["rule"]) == ("SELL", "D22c")
    assert (a["SYNWEAK"]["action"], a["SYNWEAK"]["rule"]) == ("SELL", "D22a")
    assert (a["SYNROCKT"]["action"], a["SYNROCKT"]["rule"]) == ("TRIM", "D22d")
    assert (a["SYN099"]["action"], a["SYN099"]["blocked_by"]) == ("WATCH", ["CONFIRMED_RED_FLAG"])
    buys = [x for x in res["doc"]["actions"] if x["action"] == "BUY"]
    assert buys and all(x["symbol"] not in {r["symbol"] for r in res["doc"]["red_flags"]} for x in buys)
    assert not res["ledger_events"]                                             # persist=False: nothing recorded


def test_validator_2_1_invariants(morning):
    e, res = morning
    good = res["doc"]
    buy = next(a for a in good["actions"] if a["action"] == "BUY")

    def fails(mut, text):
        d = copy.deepcopy(good)
        mut(d)
        errs = v.validate(d, require_version="2.1")
        assert any(text in x for x in errs), errs[:5]

    fails(lambda d: d.update(paused=True), "BUY while paused")
    fails(lambda d: d["freshness"].update(is_stale=True), "is_stale without no_new_buys")
    fails(lambda d: d["red_flags"].append({**d["red_flags"][0], "symbol": buy["symbol"]}), "BUY despite a red flag")
    fails(lambda d: d["actions"].append({**buy, "action": "SELL", "rule": "D22c"}), "D22c SELL without a CONFIRMED")
    fails(lambda d: d["newspapers"]["papers"][2].update(paper="MINT"), "contract")
    fails(lambda d: d["newspaper_views"][0].update(summary="word " * 41), "longer than 40 words")
    fails(lambda d: d["actions"][0].update(evidence=[]), "needs rule, reason and evidence")
    fails(lambda d: d.pop("tax_constants"), "missing 2.1 key 'tax_constants'")
    fails(lambda d: d["watchlist"][0].update(holdings=5), "private key")
    fails(lambda d: d.update(schema_version="2.0"), "requires '2.1'")


def test_sanitize_redacts_private_looking_text_and_clips():
    d = latest21.sanitize({"summary": "Owner ABCDE1234F wrote a@b.co about 123456789012", "link": "https://x.in/123456789012",
                           "reason": "y" * 300}, latest21.TEXT_LIMITS)
    assert "ABCDE1234F" not in d["summary"] and "a@b.co" not in d["summary"] and "123456789012" not in d["summary"]
    assert d["link"] == "https://x.in/123456789012" and len(d["reason"]) == 240


def test_validator_cli_require_flag(tmp_path, morning):
    e, res = morning
    p = tmp_path / "l.json"
    p.write_text(json.dumps(res["doc"]))
    assert v.main(["--require", "2.1", str(p)]) == 0
    old = json.loads(LATEST_2_0_FIXTURE.read_text())              # a fixed 2.0 FIXTURE, never the live file
    assert old["schema_version"] == "2.0"
    p.write_text(json.dumps(old))
    assert v.main([str(p)]) == 0 and v.main(["--require", "2.1", str(p)]) == 1


def test_validator_tests_never_read_the_live_latest_json():
    """The daily job rewrites website/data/latest.json on main (8 Dec 2026: a real 2.1 file replaced the 2.0
    one and broke a test that assumed 2.0). Tests that need a particular schema use a fixture."""
    import pathlib
    here = pathlib.Path(__file__).resolve().parent
    live = "latest" + ".json"                                     # split so this test does not match itself
    banned = (f'(SITE / "data" / "{live}").read_text', f'_load("{live}")', f'data/{live}").read_text')
    for f in sorted(here.glob("test_*.py")):
        src = f.read_text(encoding="utf-8")
        for b in banned:
            assert b not in src, (f.name, b)


def test_relabel_after_tilt_keeps_the_gates():
    cfg = {"top_n": 20, "hold_rank": 40}
    rows = [{"symbol": f"R{i}", "rank": i, "decision": None, "reasons": [], "flags": [], "components": {"price": {"above_ema200": True}}} for i in range(1, 31)]
    rows[23]["components"]["price"]["above_ema200"] = False                  # R24, below its EMA
    pipeline._relabel(rows, {"R22": 5, "R24": 5, "R5": -5}, cfg, "RISK_ON")
    by = {r["symbol"]: r for r in rows}
    assert by["R22"]["rank"] == 17 and by["R22"]["decision"] == "BUY" and "SCORECARD_TILT_+5" in by["R22"]["flags"]
    assert by["R24"]["decision"] == "HOLD" and "BELOW_OWN_EMA200" in by["R24"]["reasons"]
    assert by["R5"]["rank"] == 10 and by["R24"]["rank"] == 20       # R22 also moved ahead of it
    assert sorted(r["rank"] for r in rows) == list(range(1, 31))


# ---------------- quality half from NSE Indices quality lists (Jay 8 Dec 2026, PR #10) ----------------
def test_quality_lists_give_ranks_and_buys_on_synthetic(morning):
    e, res = morning
    doc = res["doc"]
    assert doc["model"]["quality_source"] == "nse_quality_lists"
    assert doc["pipeline_status"]["sources"]["quality_lists"]["status"] == "ok"
    ranked = [w for w in doc["watchlist"] if w["rank"] is not None]
    assert len(ranked) >= 100 and doc["model"]["ranked_count"] == len(ranked)
    assert all(w["components"]["quality_score"] is not None and 0 <= w["components"]["quality_score"] <= 1
               for w in ranked)
    w = {r["symbol"]: r for r in doc["watchlist"]}
    assert w["SYNINSUR"]["rank"] is not None and w["SYN108"]["rank"] is not None   # insurers / lenders scored the same way
    assert w["SYN008"]["rank"] is not None             # missing ROE etc. no longer gates (lists, not fundamentals)
    assert w["SYN007"]["reasons"] == ["PLEDGE_GATE"]   # a supplied pledge number above 0% still gives AVOID
    buys = [a for a in doc["actions"] if a["action"] == "BUY"]
    assert buys and all("NSE quality lists" in a["evidence"][0]["text"] for a in buys)


@pytest.mark.parametrize("state,status", [("QUALITY_LISTS_STALE", "stale"), ("QUALITY_LISTS_MISSING", "failed")])
def test_stale_or_missing_quality_lists_mean_no_buy(tmp_path, state, status):
    e = env(tmp_path)
    doc = run(e, quality=state)["doc"]
    assert v.validate(doc, require_version="2.1") == []
    assert doc["pipeline_status"]["sources"]["quality_lists"]["status"] == status
    assert state in doc["freshness"]["no_new_buys_reasons"]
    assert not any(a["action"] == "BUY" for a in doc["actions"])
    gated = [w for w in doc["watchlist"] if w["reasons"][:2] == ["COMPLETENESS_GATE", state]]
    assert len(gated) >= 100 and doc["model"]["ranked_count"] == 0
    assert by_symbol(doc["actions"])["SYNCRASH"]["rule"] == "D22b"         # protective sells still work


# ---------------------------------------------------------------- DH-2b (G150 tick table, G146 month-end block)
def test_tax_constants_carry_the_nse_tick_table_when_the_file_has_it():
    import costs_tax
    live = costs_tax.load_constants()
    tc = latest21.tax_constants_for("2026-12-17", live)["values"]["nse_tick_size"]
    assert tc["value"]["bands"][-1] == {"up_to": None, "tick": 5.0}
    assert tc["effective_from"] == "2025-04-15" and "CMTR67133" in tc["source"]
    assert tc["review_by"] and tc["expired"] is False
    assert latest21.tax_constants_for("2099-01-01", live)["values"]["nse_tick_size"]["expired"] is True
    assert "nse_tick_size" not in latest21.tax_constants_for("2025-04-14", live)["values"]   # before the circular
    # the frozen 11 Dec 2026 copy has no tick entry: the key is simply absent (optional), never invented
    assert "nse_tick_size" not in latest21.tax_constants_for("2026-12-04", COSTS)["values"]
    assert "nse_tick_size" in latest21.OPTIONAL_TAX_KEYS


def _bars(spec):
    """[(date, close)] -> store-like adjusted bars (high / low 1% around the close)."""
    return [{"date": d, "open": c, "high": round(c * 1.01, 2), "low": round(c * 0.99, 2), "close": c} for d, c in spec]


def _weekdays(start, end):
    import datetime as dt
    d, e, out = dt.date.fromisoformat(start), dt.date.fromisoformat(end), []
    while d <= e:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def test_month_end_series_known_answer():
    from decision import prices
    days = _weekdays("2020-06-01", "2026-12-17")
    bars = _bars([(d, 100.0 + i * 0.01) for i, d in enumerate(days)])
    bars[days.index("2024-03-14")]["close"] = 999.0                   # the 5-year high, not a month end
    s = prices.month_end_series(bars, "2026-12-17", months=60)
    assert len(s["months"]) == 60
    assert s["months"][0][0] == "2022-01" and s["months"][-1][0] == "2026-12"
    # each month's close = the close of its last bar; December 2026 is partial (17 Dec is before 31 Dec)
    nov = [b for b in bars if b["date"].startswith("2026-11")][-1]
    assert s["months"][-2] == ("2026-11", round(nov["close"], 2), nov["date"])
    assert s["last_partial"] is True and s["months"][-1][2] == "2026-12-17"
    assert s["high"] == (999.0, "2024-03-14")
    # a full last month is not partial; a bar after asof is never read (no look-ahead)
    s2 = prices.month_end_series(bars, "2026-11-30", months=60)
    assert s2["last_partial"] is False and s2["months"][-1][0] == "2026-11"
    assert prices.month_end_series(bars, "2026-11-30", months=3)["months"][0][0] == "2026-09"
    # a flagged cut date (unadjusted demerger) starts the window there: nothing older is read
    s3 = prices.month_end_series(bars, "2026-12-17", months=60, start="2024-06-10")
    assert s3["months"][0][0] == "2024-06" and s3["high"][1] >= "2024-06-10"


def test_month_end_series_gaps_early_and_holidays():
    """G216: a month with no bar is a gap (never an earlier close); a complete month whose last bar is before its last
    session is early. G217: a holiday on the last weekday does not make the month partial or early."""
    import datetime as dt
    from decision import prices
    days = _weekdays("2026-01-01", "2026-12-17")
    days = [d for d in days if not d.startswith("2026-05")]                      # no bar at all in May
    days = [d for d in days if not ("2026-08-25" <= d <= "2026-08-31")]          # suspended at the August end
    days = [d for d in days if d != "2026-03-31"]                                # 31 Mar 2026: an NSE holiday
    bars = _bars([(d, 100.0 + i) for i, d in enumerate(days)])
    s = prices.month_end_series(bars, "2026-12-17", months=12)
    assert s["gaps"] == ["2026-05"] and "2026-05" not in [m for m, _, _ in s["months"]]
    assert "2026-08" in s["early"] and "2026-03" in s["early"]                   # no holiday list: the safe side
    hol = {"dates": {dt.date(2026, 3, 31): "holiday (SYNTHETIC)"}}
    s2 = prices.month_end_series(bars, "2026-12-17", months=12, holidays=hol)
    assert "2026-03" not in s2["early"] and "2026-08" in s2["early"]
    s3 = prices.month_end_series(bars, "2026-03-31", months=3, holidays=hol)
    assert s3["last_partial"] is False and s3["months"][-1][2] == "2026-03-30"   # last session = 30 Mar
    assert prices.month_end_series(bars, "2026-03-31", months=3)["last_partial"] is True
    blk = latest21.month_end_block({"symbols": {"AAA": s2}, "skipped": {}}, "2026-12-17")
    assert v.check_month_end_block({"data_asof": "2026-12-17", "month_end_closes": blk}, {"AAA"}) == []
    bad = json.loads(json.dumps(blk))
    bad["symbols"]["AAA"]["gaps"] = ["2026-06"]                                  # June has a close
    assert any("gaps" in e for e in v.check_month_end_block({"data_asof": "2026-12-17", "month_end_closes": bad}, {"AAA"}))
    bad = json.loads(json.dumps(blk))
    bad["symbols"]["AAA"]["c"][1][2] = "2026-03-30"                               # a February row dated in March
    assert any("close date" in e for e in v.check_month_end_block({"data_asof": "2026-12-17", "month_end_closes": bad}, {"AAA"}))


def test_month_end_block_shape_and_size():
    from decision import prices
    days = _weekdays("2020-06-01", "2026-12-17")
    bars = _bars([(d, 100.0 + i * 0.01) for i, d in enumerate(days)])
    st = {"symbols": {"AAA": prices.month_end_series(bars, "2026-12-17")}, "skipped": {"BBB": "PRICE_SOURCE_FAILED: x"}}
    blk = latest21.month_end_block(st, "2026-12-17")
    a = blk["symbols"]["AAA"]
    assert blk["asof"] == "2026-12-17" and blk["months_max"] == 60 and "adjusted" in blk["basis"]
    assert a["c"][0] == ["2022-01", a["c"][0][1], "2022-01-31"] and len(a["c"]) == 60     # G216: the close's date
    assert a["gaps"] == [] and a["early"] == []
    assert a["last_partial"] is True and a["last_date"] == "2026-12-17"
    assert a["high_5y"][0] >= max(x[1] for x in a["c"])
    assert blk["skipped"] == {"BBB": "PRICE_SOURCE_FAILED: x"}
    assert latest21.compact_size(a) < 2100                            # one stock: about 2.0 kB compact (60 dated months)
    assert v.check_month_end_block({"data_asof": "2026-12-17", "month_end_closes": blk}, {"AAA"}) == []
