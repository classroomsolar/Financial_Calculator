"""Audit A fixes, data / backtest part (12 Dec 2026): AUD-A-05, -06, -08, -09, -10, -12.

Offline. Price bars and dividend rows below are SYNTHETIC stand-ins (labelled), except the NSE purpose strings of
AUD-A-09, which are copied exactly from the market-data manifest (NSE MCP get_corporate_actions)."""
import datetime as dt
import json
import math
import re
import statistics
from pathlib import Path

import pytest

import backtest
from research import backtest_evidence as be, evidence as ev
from universe import backfill, past_members as pm, store
from test_past_members import FakeMcp, synth, TARGET

REPO = Path(__file__).resolve().parents[2]
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


# ------------------------------------------------------------------ AUD-A-05: dividend-only refresh of past members
class DivFake(FakeMcp):
    """SYNTHETIC: every symbol has two dividend rows; symbols in `fail` get a failed corporate-action lookup."""

    def __init__(self, bars, fail=()):
        super().__init__(bars)
        self.fail = set(fail)

    def call(self, tool, args):
        if tool == "get_corporate_actions":
            self.calls.append((tool, dict(args)))
            if args["symbol"] in self.fail:
                return {"error": "NSE lookup failed"}
            return {"actions": [
                {"exDate": "2023-03-01", "actionType": "DIVIDEND", "adjustmentFactor": 1.0,
                 "purpose": "Interim Dividend - Rs 5 Per Share"},
                {"exDate": "2023-09-01", "actionType": "DIVIDEND", "adjustmentFactor": 1.0,
                 "purpose": "Dividend - Rs 2.50 Per Sh"}]}
        return super().call(tool, args)


LISTING = {"symbols": ["GONE", "NIM"], "spans": {"GONE": [["2022-12-16", "2024-02-01"]],
                                                 "NIM": [["2022-12-16", "2024-02-01"]]}}


def _walk_pre_b2(tmp_path):
    """Walk GONE (SYNTHETIC bars) and NIM (no rows: NOT_IN_MCP), then strip the dividend fields as an entry walked
    before batch B2 looks."""
    fake = DivFake({"GONE": synth("GONE", "2021-12-07", "2024-01-30")})
    pm.run(tmp_path, LISTING, backfill.Fetcher(fake, pause=0), log=lambda *_: None, calendar=[])
    m = json.loads((tmp_path / "manifest.json").read_text())
    for e in m["symbols"].values():
        (e.get("corporate_actions") or {}).pop("dividend_events", None)
        (e.get("corporate_actions") or {}).pop("dividend_lookup", None)
    (tmp_path / "manifest.json").write_text(json.dumps(m))
    return m


def _man(tmp_path):
    return json.loads((tmp_path / "manifest.json").read_text())


def test_past_member_without_dividend_rows_gets_one_dividend_only_read(tmp_path):
    m0 = _walk_pre_b2(tmp_path)
    assert backtest.dividend_events(m0["symbols"]["GONE"])["status"] == "MISSING"     # the AUD-A-05 state
    raw_before = store.raw_path(tmp_path, "GONE").read_bytes()
    fake = DivFake({"GONE": synth("GONE", "2021-12-07", "2024-01-30")})
    rc = pm.run_dividends(tmp_path, LISTING, backfill.Fetcher(fake, pause=0), log=lambda *_: None)
    tools = [c[0] for c in fake.calls]
    assert rc == 0 and "get_stock_history" not in tools                             # no price re-fetch
    ca_calls = [c[1] for c in fake.calls if c[0] == "get_corporate_actions"]
    assert ca_calls == [{"symbol": "GONE", "fromDate": "2021-12-07", "toDate": "2024-01-30"}]   # full window, once
    assert store.raw_path(tmp_path, "GONE").read_bytes() == raw_before
    e = _man(tmp_path)["symbols"]["GONE"]
    assert e["status"] == "OK" and "ca_checked_through" not in e
    assert e["corporate_actions"]["dividend_lookup"] == {"status": "ok", "target": "2024-01-30"}
    dv = backtest.dividend_events(e)
    assert dv["status"] == "OK" and dv["through"] == "2024-01-30"
    assert [(x[0], x[1]) for x in dv["events"]] == [("2023-03-01", 5.0), ("2023-09-01", 2.5)]
    assert _man(tmp_path)["symbols"]["NIM"]["status"] == "NOT_IN_MCP"               # nothing to read: skipped
    fake2 = DivFake({})
    assert pm.run_dividends(tmp_path, LISTING, backfill.Fetcher(fake2, pause=0), log=lambda *_: None) == 0
    assert [c[0] for c in fake2.calls] == ["get_index_snapshot"]                     # complete now: no read


def test_failed_dividend_read_is_missing_never_zero_and_tried_once_per_target(tmp_path):
    _walk_pre_b2(tmp_path)
    before = _man(tmp_path)["symbols"]["GONE"]
    adj_before = store.adj_path(tmp_path, "GONE").read_bytes()
    fake = DivFake({}, fail={"GONE"})
    rc = pm.run_dividends(tmp_path, LISTING, backfill.Fetcher(fake, pause=0), log=lambda *_: None)
    m = _man(tmp_path)
    e = m["symbols"]["GONE"]
    assert rc == 0 and e["status"] == before["status"] and e["rows"] == before["rows"]
    assert e["corporate_actions"]["dividend_lookup"]["status"] == "FAILED"
    assert e["dividend_refresh_tried_for"] == TARGET and "dividend_events" not in e["corporate_actions"]
    assert store.adj_path(tmp_path, "GONE").read_bytes() == adj_before
    assert backtest.dividend_events(e)["status"] == "MISSING"
    assert m["dividend_refresh"]["failed_lookups"] == ["GONE"] and m["dividend_refresh"]["pending"] == []
    fake2 = DivFake({}, fail={"GONE"})
    pm.run_dividends(tmp_path, LISTING, backfill.Fetcher(fake2, pause=0), log=lambda *_: None)
    assert not [c for c in fake2.calls if c[0] == "get_corporate_actions"]          # one try per target


def test_dividend_only_batch_limit_returns_10_until_done(tmp_path):
    bars = {s: synth(s, "2021-12-07", "2024-01-30") for s in ("A1", "A2")}
    listing = {"symbols": ["A1", "A2"], "spans": {s: [["2022-12-16", "2024-02-01"]] for s in ("A1", "A2")}}
    pm.run(tmp_path, listing, backfill.Fetcher(DivFake(bars), pause=0), log=lambda *_: None, calendar=[])
    m = _man(tmp_path)
    for e in m["symbols"].values():
        e["corporate_actions"].pop("dividend_events")
    (tmp_path / "manifest.json").write_text(json.dumps(m))
    assert pm.run_dividends(tmp_path, listing, backfill.Fetcher(DivFake({}), pause=0), max_symbols=1,
                            log=lambda *_: None) == 10
    assert pm.run_dividends(tmp_path, listing, backfill.Fetcher(DivFake({}), pause=0), max_symbols=1,
                            log=lambda *_: None) == 0


def test_cli_and_workflow_offer_the_dividend_only_run():
    wf = (REPO / ".github" / "workflows" / "past_members.yml").read_text(encoding="utf-8")
    assert "dividends_only:" in wf and "type: boolean" in wf
    assert "mode=(--dividends-only)" in wf and '"${mode[@]}"' in wf
    assert "--refresh" not in wf.split("Fetch past members")[1]                     # never a full re-walk by default
    src = (REPO / "engine" / "universe" / "past_members.py").read_text(encoding="utf-8")
    assert '"--dividends-only"' in src


# ------------------------------------------------------------------ AUD-A-08: marker carried, weekends only
ROOT_MANIFEST = {"target_session": "2026-12-11", "pending": [], "no_bar_for_target": []}


def test_past_members_push_keeps_a_verified_head_published():
    from ops.schedule_guard import market_data_published
    exp = dt.date(2026, 12, 11)
    parent = "market data VERIFIED-OK run 48814721699"
    assert market_data_published(ROOT_MANIFEST, parent, exp)[0]
    msg = pm.push_message(1, "999", "4f9cccb", parent)
    assert "VERIFIED-OK" in msg and msg.startswith("past_members pass 1 run 999")
    assert market_data_published(ROOT_MANIFEST, msg, exp)[0]                         # health check stays OK
    msg_d = pm.push_message(2, "999", "4f9cccb", parent, dividends_only=True)
    assert msg_d.startswith("past_members dividends pass 2") and market_data_published(ROOT_MANIFEST, msg_d, exp)[0]
    # an unverified parent is never upgraded by a past-members push
    for p in ("market data pass 2 run 48814721699", "market data VERIFY-FAILED exit 1 run 5", ""):
        m = pm.push_message(1, "999", "4f9cccb", p)
        assert "VERIFIED-OK" not in m and "parent-not-verified" in m
        assert not market_data_published(ROOT_MANIFEST, m, exp)[0]


def test_past_members_runs_are_for_weekends():
    sat = dt.datetime(2026, 12, 12, 10, 0, tzinfo=IST)
    fri = dt.datetime(2026, 12, 11, 21, 0, tzinfo=IST)
    fri_utc_sat_ist = dt.datetime(2026, 12, 11, 19, 0, tzinfo=dt.timezone.utc)      # = Sat 00:30 IST
    assert pm.weekend_check(sat)[0] and pm.weekend_check(fri_utc_sat_ist)[0]
    ok, why = pm.weekend_check(fri)
    assert not ok and why.startswith("SKIP") and "weekend" in why
    assert pm.weekend_check(fri, allow_weekday=True)[0]
    wf = (REPO / ".github" / "workflows" / "past_members.yml").read_text(encoding="utf-8")
    assert "weekend-check" in wf and "allow_weekday:" in wf
    # every step after the check is gated on it (the always() Result step too)
    tail = wf.split("id: when")[1]
    names = re.findall(r"- name: (.+)", tail)
    assert names == ["Offline tests of the module", "Check out market-data (depth 1) and keep the rollback copy",
                     "Fetch past members (NSE official MCP)", "Result"]
    assert tail.count("steps.when.outputs.run == 'true'") == 4
    assert 'push-message --pass "$pass"' in wf and 'bash /tmp/push_pm.sh "$msg"' in wf


# ------------------------------------------------------------------ AUD-A-09: dividend amount texts
@pytest.mark.parametrize("purpose,amount", [
    ("Interim Dividend Rs - 20 Per Share", 20.0),        # 360ONE 2022-06-01
    ("Interim Dividend - Rs 30 Per Sh", 30.0),           # ALKEM 2022-02-10
    ("Interim Dividend - Rs 0.75 Per Sh", 0.75),         # ANURAS 2025-07-21
    ("Dividend - Re 1 Per Sh", 1.0),                     # AXISBANK 2025-07-04
    ("Interim Dividend - Rs 6.25 Per Share", 6.25),      # unchanged
    ("Special Dividend - Rs 8 Per Share /Dividend - Rs 20 Per Share", 28.0),
])
def test_dividend_amount_reads_the_nse_short_forms(purpose, amount):
    assert backtest.dividend_amount(purpose) == pytest.approx(amount)


# 01-4 (audit 22 Dec 2026): NSE prints "Per Share" (or "Rs") only once in some texts with two amounts - every one of the
# 7 texts of this kind in the store (market-data 21 Dec 2026)
@pytest.mark.parametrize("purpose,amount", [
    ("Dividend - Rs 19/ Special Dividend - Rs 3 Per Share", 22.0),                       # CDSL 2024-07-16
    ("Final Dividend - Rs  194/ Special Dividend - Rs 183 Per Share", 377.0),            # SANOFI 2023-04-28
    ("Dividend - Rs 160 Per Share & Special Dividend - Rs 375", 535.0),                  # 3MINDIA 2025-07-25
    ("Dividend - Rs 35 Per Share & Special Dividend Of Rs 100 Per Share/ Special Dividend Of Rs 30", 165.0),   # PFIZER
    ("Annual General Meeting/Dividend - Rs 145 Per Share/Special Dividend- 130 Per Share", 275.0),   # ABBOTINDIA
    ("Dividend - Rs 4 Per Share/Special Dividend - 8 Per Share", 12.0),                  # LINDEINDIA 2026-08-06
    ("Dividend - Rs 2.50 Per Share/Special Dividend - 1.25 Per Share", 3.75),            # KANSAINER 2025-06-23
    ("Dividend - Rs.2.50/- Per Share", 2.5),
    # an extra rupee amount that is not plainly one more dividend: unread (WATCH DATA), never a smaller guess
    ("Dividend - Rs 12 Per Share Of Face Value Rs 10", None),
    ("Dividend - Rs 12 Per Share/ Face Value Rs 10", None),
    ("Dividend - Rs 2 Per Share/ Interest Amount - Rs 3 Per Unit", None),
])
def test_dividend_amount_adds_every_amount_of_the_text_or_stays_unread(purpose, amount):
    assert backtest.dividend_amount(purpose) == (None if amount is None else pytest.approx(amount))


def test_per_unit_distributions_and_unprinted_amounts_stay_unparsed():
    assert backtest.dividend_amount("Distribution - Rs 1.50 Per Unit Consists Of Rs 1.3748 Per Unit As Dividend") is None
    assert backtest.dividend_amount("Dividend") is None
    assert backtest.dividend_amount("Dividend - Rs 12 Per Shipment") is None


# ------------------------------------------------------------------ AUD-A-06: deflated Sharpe on one basis
def _curve(months, f, start=100.0):
    """SYNTHETIC month-end curve from 2022-12-30 with monthly returns f(i)."""
    d, v, out = dt.date(2022, 12, 30), start, [["2022-12-30", start]]
    for i in range(months):
        y, mth = divmod(d.month, 12)
        d = dt.date(d.year + y, mth + 1, 28)
        v *= 1 + f(i)
        out.append([d.isoformat(), v])
    return out


def _report(n_months=36):
    n50 = _curve(n_months, lambda i: 0.01 * math.sin(i))
    model = _curve(n_months, lambda i: 0.01 * math.sin(i) + 0.004 + 0.01 * math.cos(3 * i))
    grid = []
    for k in range(4):
        c = _curve(n_months, lambda i, k=k: 0.01 * math.sin(i) + 0.001 * k + 0.008 * math.cos((k + 2) * i))
        grid.append({"label": f"g{k}", "post_tax": {"cagr": 0.1 + k / 100, "sharpe": 9.0 + k},   # absolute: unused
                     "monthly_return_post_tax": backtest.monthly_returns_of(c)})
    grid.append({"label": "old row, no series", "post_tax": {"cagr": 0.2, "sharpe": 1.5}})
    return {"variants": {"default_50q_50m": {"equity_curve_post_tax": model, "metrics": {
                "post_tax": {"cagr": be.cagr(model), "max_drawdown": be.max_drawdown(model), "sharpe": 0.7}}}},
            "studies": {"verdict_config": {"robustness": grid}},
            "benchmarks": {be.N50: {"equity_curve": n50, "cagr": be.cagr(n50), "max_drawdown": -0.1, "status": "ok"}},
            "config": {"start": model[0][0], "end": model[-1][0]}, "flags": [],
            "verdict": {"result": "FAIL", "failed_criteria": [1]}}


def test_trial_variance_uses_monthly_excess_sharpe_of_every_trial_with_a_series():
    rep = _report()
    t = be.trial_inventory(rep)
    bm = be.monthly_returns(rep["benchmarks"][be.N50]["equity_curve"])
    by_hand = []
    for mon in [be.monthly_returns(rep["variants"]["default_50q_50m"]["equity_curve_post_tax"])] + \
            [g["monthly_return_post_tax"] for g in rep["studies"]["verdict_config"]["robustness"][:4]]:
        full = be.full_months(rep["benchmarks"][be.N50]["equity_curve"])        # 03-10: no stub month at either end
        xs = [mon[m] - bm[m] for m in sorted(set(mon) & set(bm) & full)]
        by_hand.append(statistics.fmean(xs) / statistics.stdev(xs))
    assert t["runs_in_variance"] == 5 and t["var_trial_sharpe_per_month"] == pytest.approx(statistics.pvariance(by_hand))
    # the model's own trial SR equals the observed statistic's basis (excess_series + evidence.sharpe)
    obs = ev.sharpe([x for _, x in be.excess_series(rep["variants"]["default_50q_50m"]["equity_curve_post_tax"],
                                                    rep["benchmarks"][be.N50]["equity_curve"])])
    assert by_hand[0] == pytest.approx(obs)
    # trials without a series: counted in N, not in the variance (1 old row + 111 step-4 floor (AR-D31) + 17 algo)
    assert t["runs_in_this_report"] == 6 and t["n_trials"] == 6 + 111 + 17
    assert t["runs_without_monthly_series"] == 1 + 111 + 17
    # the absolute annual Sharpe numbers no longer move the variance (the old mixed basis)
    for g in rep["studies"]["verdict_config"]["robustness"]:
        g["post_tax"]["sharpe"] *= 0.01
    assert be.trial_inventory(rep)["var_trial_sharpe_per_month"] == pytest.approx(t["var_trial_sharpe_per_month"])


def test_without_same_basis_trials_the_deflated_sharpe_fails_closed():
    rep = _report()
    for g in rep["studies"]["verdict_config"]["robustness"]:
        g.pop("monthly_return_post_tax", None)
    doc = be.build(rep, {"values": [-1.0] * 1000, "cagr_values": [0.0] * 1000})
    assert doc["trials"]["var_trial_sharpe_per_month"] is None
    assert doc["deflated_sharpe"]["dsr"] is None and doc["deflated_sharpe"]["note"].startswith("NOT_COMPUTED")
    assert doc["evidence_bar"]["tests"]["deflated_sharpe"] is False
    assert be.site_json(doc, "loc")["deflated_sharpe"] is None


def test_backtest_rows_carry_monthly_returns_like_the_evidence_tool():
    c = [["2024-01-01", 100.0], ["2024-01-31", 110.0], ["2024-02-29", 99.0], ["2024-03-29", 118.8]]
    assert backtest.monthly_returns_of(c) == pytest.approx(be.monthly_returns(c))
    src = (REPO / "engine" / "backtest.py").read_text(encoding="utf-8")
    assert 'row["monthly_return_post_tax"] = monthly_returns_of(res["post"]["curve"])' in src


# ------------------------------------------------------------------ AUD-A-10: partial years
def test_partial_years_are_shown_but_not_counted_as_years_beaten():
    dated = [("2022-12", 0.05)] + [(f"{y}-{m:02d}", (0.01 if y == 2023 else -0.01))
                                    for y in (2023, 2024) for m in range(1, 13)] + [("2025-01", 0.02)]
    t = ev.per_year_table(dated)
    assert [(r["year"], r["partial"], r["months"]) for r in t["rows"]] == [
        (2022, True, 1), (2023, False, 12), (2024, False, 12), (2025, True, 1)]
    assert t["full_years"] == 2 and t["partial_years"] == [2022, 2025]
    assert t["years_beaten"] == 1 and t["years_beaten_share"] == pytest.approx(0.5)  # 2023 of {2023, 2024}
    assert t["years_beaten_including_partial"] == 3                                  # the old 3/4 count


def test_stub_and_unfinished_years_of_a_daily_curve_are_partial():
    """The B2 re-run window 2022-12-16..2026-12-08 (spec 16): Dec 2022 and 2026 (ends 8 Dec) are partial."""
    dated = [(f"{y}-{m:02d}", 0.001) for y, m in [(2022, 12)] + [(y, m) for y in (2023, 2024, 2025, 2026)
                                                                  for m in range(1, 13)]]
    t = ev.per_year_table(dated, span=("2022-12-16", "2026-12-08"))
    assert t["partial_years"] == [2022, 2026] and t["full_years"] == 3 and t["years_beaten"] == 3
    t = ev.per_year_table(dated, span=("2022-12-16", "2026-12-31"))
    assert t["partial_years"] == [2022]
    rep = _report()
    doc = be.build(rep, None)
    assert doc["per_year"]["rows"][0]["year"] == 2022 and doc["per_year"]["rows"][0]["partial"] is True


def test_weekly_dates_need_all_twelve_months():
    start = dt.date(2023, 1, 6)
    dated = [(start + dt.timedelta(weeks=i), 0.001) for i in range(52)]               # Jan 6 .. Dec 29 2023
    t = ev.per_year_table(dated)
    assert t["rows"][0]["partial"] is False and t["years_beaten"] == 1


# ------------------------------------------------------------------ AUD-A-12: pre-Oct-2024 NSE transaction charge
def test_pre_october_2024_nse_charge_comes_from_nse_circular_56129():
    import costs_tax
    c = costs_tax.load_constants()
    ents = {e["effective_from"]: e for e in c["trading_costs_equity_delivery_nse"]["exchange_txn_rate"]}
    for day in ("2021-01-01", "2023-04-01"):
        assert ents[day]["source"] == "https://nsearchives.nseindia.com/content/circulars/FA56129.pdf"
        assert ents[day]["status"] == "VERIFIED" and ents[day]["checked_on"] == "2026-12-12"
    part = lambda day: costs_tax.trade_cost("buy", 1e7, day, include_slippage=False)  # noqa: E731  Rs 1 crore
    assert part("2022-12-22")["parts_inr"]["exchange_txn"] == pytest.approx(345.0)     # Rs 3.45 per lakh
    assert part("2023-03-31")["parts_inr"]["exchange_txn"] == pytest.approx(345.0)
    assert part("2023-04-03")["parts_inr"]["exchange_txn"] == pytest.approx(325.0)     # Rs 3.25 per lakh
    assert part("2024-10-01")["parts_inr"]["exchange_txn"] == pytest.approx(297.0)     # unchanged later entries
    p26 = part("2026-03-02")["parts_inr"]                      # MB-1 (G060): Rs 307 already holds the Rs 0.01 IPFT
    assert p26["exchange_txn"] == pytest.approx(307.0) and p26["ipft"] == 0.0
    assert not [f for f in part("2022-12-22")["flags"] if f.startswith("APPROXIMATE_RATE:exchange")]


def test_backtest_flags_only_the_unread_april_to_september_2024_stretch():
    """MB-1 (G059): the 1 Apr - 30 Sep 2024 stretch now has its own entry (NSE/FA/61137), so no window is flagged;
    the frozen copy of 11 Dec 2026 still shows the old flag (the rule itself is unchanged)."""
    import costs_tax
    import frozen_config
    c = costs_tax.load_constants()
    assert backtest.exchange_rate_flags(c, "2022-12-22", "2026-12-08") == []
    old = costs_tax.load_constants(frozen_config.FROZEN / "costs_tax.json")
    assert backtest.exchange_rate_flags(old, "2022-12-22", "2026-12-08") == [
        "APPROXIMATE_RATE:exchange_txn_rate:2024-04-01..2024-09-30"]
    assert backtest.exchange_rate_flags(c, "2022-12-22", "2024-03-28") == []
    assert backtest.exchange_rate_flags(c, "2020-06-01", "2023-01-31") == ["APPROXIMATE_RATE:exchange_txn_rate"]
    src = (REPO / "engine" / "backtest.py").read_text(encoding="utf-8")
    assert '"APPROXIMATE_RATE:exchange_txn_rate", "QUALITY_PIT' not in src                 # no fixed flag any more
