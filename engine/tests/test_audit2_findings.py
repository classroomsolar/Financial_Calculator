"""AI Studio audit #2 of 25 Dec 2026 (parts A to D, checked by Claude): one test per fixed finding. A-F1 = part A, F1.
All data is SYNTHETIC. The numbers and the findings that were no fault: plan/Audit_report.md section 15."""
import copy
import datetime as dt
import json
import re
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import backtest as bt  # noqa: E402
import costs_tax  # noqa: E402
import news_dedupe  # noqa: E402
import test_backtest as tb  # noqa: E402
import test_decision_rules as td  # noqa: E402
import validate_latest_json as v  # noqa: E402
from algo import strategies  # noqa: E402
from decision import ledger as led  # noqa: E402
from decision import live_quotes, prices, redfeed, scorecard  # noqa: E402
from news import feeds, filings_build, number_checks, papers, web_articles  # noqa: E402
from news.resolver import Resolver  # noqa: E402
from ops import expiry, health_report, secret_scan, weekly_chain  # noqa: E402
from redflags import rules  # noqa: E402
from redflags import run as rf_run  # noqa: E402
from sources import mf_tracking  # noqa: E402
from universe import backfill, past_members, pc_backfill, store  # noqa: E402

NAMES = ("Synthex Limited", "Synthex")
DEBT, ORDER, NCLT = "debt_default_or_downgrade", "sebi_or_regulator_order", "insolvency_or_nclt"


def _resolve(**_):
    return {"status": "resolved", "symbols": ["SYNTHEX"], "how": "x", "names": {"SYNTHEX": "Synthex Limited"}}


def _filing(typ, title):
    ev, _un, ig = rules.filing_evidence({"type": typ, "title": title, "summary": "", "text_status": "plain", "symbol": "SYNTHEX",
                                         "company": "Synthex Limited", "published_ist": "2026-12-24T18:00:00+05:30",
                                         "link": "https://nsearchives.nseindia.com/corporate/x.pdf"}, _resolve)
    return rules.level_for(ev)[0] if ev else "ignored: " + ig[0]["reason"]


def _official(title, raw=""):
    ev, _un, _ig = rules.official_evidence({"source": "sebi_rss", "title": title, "raw_text": raw, "subject": "Synthex Limited",
                                            "link": "https://www.sebi.gov.in/enforcement/orders/x.html",
                                            "published_ist": "2026-12-24T18:00:00+05:30"}, _resolve)
    return rules.level_for(ev)[0]


def _paper(typ, summary, paper="ET", **k):
    return rules.newspaper_evidence({"type": typ, "company": "Synthex Limited", "symbol": "SYNTHEX", "hard_event": True, "paper": paper,
                                     "page": 3, "edition_date": "2026-12-24", "summary": summary, "copy_check_status": "PASS", **k}, _resolve)


# ---------------------------------------------------------------- red flags
@pytest.mark.parametrize("title,level", [
    ("Synthex Limited - ICRA downgrades Synthex Limited to [ICRA]BBB- from [ICRA]BB+", "SUSPECTED"),
    ("Synthex Limited - Credit rating revised from CARE BB+ to CARE A-; earlier downgrade removed", "SUSPECTED"),
    ("Synthex Limited - rating downgraded from CARE BB+ to CARE D", "CONFIRMED"),
    ("Synthex Limited - CARE downgrades Synthex Limited to CARE B from CARE BB+", "CONFIRMED")])
def test_a_f1_the_old_grade_proves_nothing(title, level):
    assert _filing(DEBT, title) == level


def test_a_f2_an_order_against_a_person_named_in_the_next_sentence():
    t = "Final Order in the matter of Synthex Limited"
    assert _official(t, "SEBI passes final order against Mr. John Doe for violating insider trading norms") == "SUSPECTED"
    assert _official(t) == "SUSPECTED"                                                       # last audit 1, LA01-16
    assert _official(t, "SEBI passes final order against Synthex Limited and Mr. John Doe") == "CONFIRMED"


@pytest.mark.parametrize("label", ["(Issuer Not Cooperating)", "ISSUER NOT CO-OPERATING*", "(Issuer Non-Cooperating)"])
def test_a_f3_the_agencies_label_is_no_negation(label):
    assert _filing(DEBT, f"Synthex Limited - CARE downgrades Synthex Limited to CARE D {label}") == "CONFIRMED"
    assert _filing(DEBT, f"Synthex Limited - rating not downgraded to CARE D {label}") != "CONFIRMED"


@pytest.mark.parametrize("what,level", [
    ("Rating downgrade of ABC Finance on NCDs to CARE D", "SUSPECTED"), ("default on interest by ABC Capital", "SUSPECTED"),
    ("Rating downgrade of Long Term Bank Facilities to CARE D", "CONFIRMED"),
    ("Rating downgrade of Working Capital Loan to CARE D", "CONFIRMED"),
    ("Rating downgrade of Non Convertible Debentures to CARE D", "CONFIRMED")])
def test_a_f4_another_firm_without_limited_in_its_name(what, level):
    assert _filing(DEBT, "Synthex Limited - " + what) == level


def test_a_f6_a_paper_that_names_the_person_the_order_is_against():
    s = "SEBI passes order in respect of Mr. John Doe in the matter of Synthex Limited"
    one, two = _paper(ORDER, s)[0], _paper(ORDER, s, paper="BS")[0]
    assert rules.level_for(one)[0] == rules.level_for(one + two)[0] == "SUSPECTED"
    direct = _paper(ORDER, "SEBI passes order against Synthex Limited for fraud")[0]
    assert rules.level_for(direct)[0] == "CONFIRMED"


@pytest.mark.parametrize("words", ["SEBI order restraining Synthex Limited from accessing the securities market",
                                   "SEBI has restrained the Company from accessing the securities market"])
def test_a_f8_a_restraint_that_names_the_company_is_seen(words):
    assert filings_build.item_types({"feed": "Announcements", "title": "Synthex Limited", "description": words})[0][0] == ORDER
    assert _filing(ORDER, "Synthex Limited - " + words) == "CONFIRMED"


def test_a_f8_a_court_that_restrains_a_rival_is_no_red_flag():
    assert ORDER not in rules.classify("Synthex Limited: High Court restrains a rival firm from using its trademark", names=NAMES)


def test_a_f9_a_feed_that_is_empty_once_forgets_nothing():
    n = "Reason For Encumbrance"
    s1 = filings_build.next_state({"feeds": {n: "undated"}, "items": [], "seen": {n: ["x"]}, "fetched_at_ist": "a"}, None, "evening")
    s2 = filings_build.next_state({"feeds": {n: "quiet"}, "items": [], "seen": {n: ["x"]}, "fetched_at_ist": "b"}, s1, "late")
    assert s1["seen"] == s2["seen"] == {n: ["x"]}


def test_a_f14_the_company_asks_for_the_insolvency_of_another():
    for s in ("Synthex Limited moves NCLT seeking liquidation of vendor ABC Ltd", "Synthex Limited files plea for insolvency of ABC Ltd"):
        assert not _paper(NCLT, s)[0], s
    assert _paper(NCLT, "Synthex Limited files for insolvency")[0]


def test_d24_an_unrelated_file_is_refused():
    with pytest.raises(ValueError):
        rf_run.read_newspaper_facts({"wrong": 1})
    assert rf_run.read_newspaper_facts({"red_flags": []}) == ([], [])


# ---------------------------------------------------------------- privacy (A-F7, C5)
PAN_LINK = "https://www.sebi.gov.in/enforcement/recovery/notice-" + "abcde" + "1234f.pdf"


def test_a_f7_a_live_regulator_link_with_a_pan_is_never_published():
    doc = {k: [] for k in ("items", "newspaper_only", "ignored", "newspaper_unresolved")}
    for link in (PAN_LINK, PAN_LINK.replace("1234f", "%31234f")):
        out, n = redfeed.clean_doc({**doc, "unresolved": [{"link": link, "title": "x", "published_ist": "2026-12-24T18:00:00+05:30"}]})
        assert out["unresolved"][0]["link"] is None and n["links_removed"] == 1
    errs = []
    v._walk({"red_flags": [{"link": PAN_LINK}], "news": [{"link": "https://news.example/story-" + "abcde" + "1234f"}]}, "", errs)
    assert len(errs) == 1 and "red_flags" in errs[0]                      # a news slug of the same shape never stops the list


def test_c5_the_ci_scan_reads_regulator_links():
    assert [f["rule"] for f in secret_scan.scan_text("website/data/x.json", json.dumps({"link": PAN_LINK}))] == ["PAN_ANY_CASE"]
    assert not secret_scan.scan_text("website/data/x.json", '{"link": "https://news.example/a-' + "abcde" + '1234f"}')


# ---------------------------------------------------------------- paper model and backtest
def _power(s):
    return "Power" if s in ("H00", "H01", "H02", "H03", "H04") else "X" + s


def test_a_f5_a_sell_cancelled_in_an_earlier_run_leaves_its_sector_full():
    ser, evs = td._full_model(18, last={"H00": td.S[-7]}, sector=_power)
    ser["PWR"] = [(d, 50.0, 50.0) for d in td.S[-7:]]
    evs += [td._sell("H00", td.S[-6]), td._buy("PWR", 1, td.S[-3], td.S[-4], sector="Power")]
    done = []
    for day in td.S[-4:]:                                                 # one run an evening, as live
        done += td._fills(evs + done, td.FakeStore(ser), 1_000_000.0, asof=day)
        held = led.replay(evs + done, 1_000_000.0)["positions"].values()
        assert sum(p["sector"] == "Power" for p in held) == 5, day
    assert any(e["event"] == "CANCEL" and e["symbol"] == "H00" for e in done)


def test_b2_the_backtest_keeps_the_sector_cap_after_a_sell_expired(tmp_path, monkeypatch):
    eng, info = tb.make_engine(tmp_path, name="cap", n_sessions=300, n_syms=24)
    s, d = info["symbols"], eng.cal[-10:]
    tb._suspend(eng, s[0], d[3:])
    eng.set_window(d[0], d[-1])
    tb._planned(monkeypatch, {d[0]: tb._full(eng, info, sector=lambda i: "Power" if i < 5 else f"X{i}", n=18),
                              d[2]: [{"kind": "sell", "symbol": s[0], "rank": None, "reason": "rank_buffer"}],
                              d[5]: [tb._b(s[20], 1, sector="Power")]})
    assert s[20] not in {x[2] for x in tb._fills_of(eng.simulate(tb.settings()))}


FUND = {"value": 0.2, "status": "VERIFIED", "source": "S", "review_by": "2027-01-31"}


def _shadow_costs():
    c = copy.deepcopy(costs_tax.load_constants())
    c["index_fund_tax_shadow"] = {"funds": {"X": {"expense_ratio_pct": FUND, "exit_load_pct": {**FUND, "value": 0},
                                                  "exit_load_within_days": {**FUND, "value": 0}}}, "scheme_ter": {"1": FUND}}
    return c


def test_b3_an_index_fund_charge_past_its_date_is_missing():
    c = _shadow_costs()
    ok = bt.index_fund_shadow([["2026-01-01", 100], ["2027-01-31", 110]], index_key="X", costs=c)
    old = bt.index_fund_shadow([["2026-01-01", 100], ["2027-02-01", 110]], index_key="X", costs=c)
    assert ok["status"] == "ok" and old["status"] == "NOT_COMPUTED" and "out of date since 2027-01-31" in old["reason"]
    assert mf_tracking.scheme_ter("1", c, dt.date(2027, 1, 31))[0] == 0.2
    assert mf_tracking.scheme_ter("1", c, dt.date(2027, 2, 1))[0] is None
    row = next(r for r in expiry.report("2027-02-01", costs=c) if r["key"] == "index_fund_charges")
    assert row["expired"] and row["end"] == "2027-01-31"                   # so the reminder and the amber note come in time


def test_b4_no_long_term_delay_on_an_out_of_date_holding_period():
    held = {**tb._held(), "entry_date": "2026-04-15"}
    kw = dict(day="2027-04-01", nxt="2027-04-02", total=1_000_000.0, view={"P": held}, rows=tb._rows({"P": 45}), is_check=True,
              st=tb.settings(), pending=[], regime_ok=True, sector_of=lambda s: "S")
    c = copy.deepcopy(tb.COSTS)
    e = c["capital_gains_listed_equity_and_equity_mf"]["long_term_if_held_more_than_months"][-1]
    e.update(valid_until="2028-03-31", review_by=None)
    assert not [o for o in bt.decide(costs=c, **kw) if o["kind"] == "sell"]                 # in date: it waits for LTCG
    e["valid_until"] = "2027-03-31"
    assert [o["reason"] for o in bt.decide(costs=c, **kw) if o["kind"] == "sell"] == ["rank_buffer"]


def test_b9_old_benchmark_files_are_refused_and_an_old_end_date_is_stale(tmp_path):
    from test_mf_nav import _bench
    b = _bench(tmp_path, [("2026-12-18", 100.0)])                          # review_by 2027-01-15
    assert mf_tracking.tri_series(b, "NIFTY200 Momentum 30", dt.date(2027, 1, 15))[0]
    got, info = mf_tracking.tri_series(b, "NIFTY200 Momentum 30", dt.date(2027, 1, 16))
    assert got is None and "out of date since 2027-01-15" in info["error"]
    navs = [{"scheme_code": "1", "tracks": "X"}, {"scheme_code": "2", "tracks": "X"}]
    f = {"status": "OK", "computed_on": "2027-01-09", "pct": 0.1}
    mf_tracking.attach(navs, {"funds": {"1": {**f, "to": "2027-01-08"}, "2": {**f, "to": "2026-12-04"}}}, today=dt.date(2027, 1, 11))
    assert [n["tracking_diff_1y"]["stale"] for n in navs] == [False, True]


def test_b12_a_run_without_a_number_fails_its_criteria():
    ok = {"status": "ok", "cagr": 0.1, "max_drawdown": -0.2}
    main = {k: {"metrics": {"post_tax": {"cagr": None, "max_drawdown": None}}} for k in ("default_50q_50m",)}
    r = bt.verdict(main, {k: ok for k in bt.BENCH_KEYS}, [])
    assert r["result"] == "FAIL" and {1, 2, 3} <= set(r["failed_criteria"])


def test_b7_b10_the_sell_row_and_the_run_id_use_the_right_inputs():
    src = (ENGINE / "backtest.py").read_text(encoding="utf-8")
    assert '"quantity": round(value / raw_price, 6)' in src and "book_sale(s, value, raw_open, day" in src and '"cash_yield_history_sha256"' in src
    c = costs_tax.load_constants()
    assert (ENGINE / "config" / c["risk_free_and_cash_yield"]["_history_file"]).exists()


def test_b11_the_squeeze_needs_126_real_values():
    class X:
        c = [100 + (k % 7) * 0.5 for k in range(200)]
        h, l, v = [x + 1 for x in c], [x - 1 for x in c], [1000] * 200  # noqa: E741
    mn = strategies.build_indicators(X)["bw_prior_min126"]
    assert all(x is None for x in mn[:145]) and mn[145] is not None


def test_b1_a_demerger_date_stays_out_for_the_whole_lookback():
    from algo.data import AlgoData, Series
    entry = {"flags": ["DEMERGER_UNADJUSTED 2025-01-06"], "status": "ok"}
    d = AlgoData({"A": Series("A", [], [], entry)}, {}, fixed_universe=["A"], model={}, bcfg={}, calendar_symbols=[])
    assert prices.residual_dates(entry) == [] and d.jump_dates["A"] == ["2025-01-06"]


# ---------------------------------------------------------------- price store
def test_c1_a_block_deal_row_never_replaces_the_share_price():
    old = [{"date": "2026-12-18", "series": "EQ", "close": 101.0}, {"date": "2026-12-19", "series": "EQ", "close": 102.0}]
    new = [{"date": "2026-12-19", "series": "BL", "close": 99.0}, {"date": "2026-12-22", "series": "EQ", "close": 103.0}]
    assert store.merge_bars(old, new)[1] == []
    merged, kept = store.merge_refetch(old, new)
    assert [b["close"] for b in merged] == [101.0, 102.0, 103.0] and kept == 2
    real = [{"date": "2026-12-19", "series": "EQ", "close": 104.0}]                          # NSE's own correction still wins
    assert store.merge_bars(old, real)[1] and store.merge_refetch(old, real)[0][1]["close"] == 104.0


def test_c2_the_factor_never_counts_twice():
    adj = {"traded_value": 1e8, "volume": 200000, "adj_factor": 0.5, "high": 510, "low": 490, "close": 500}
    assert scorecard.entry_vwap(adj, None)[:2] == (500.0, "TYPICAL_PRICE")
    assert scorecard.entry_vwap(adj, {"traded_value": 1e8, "volume": 100000})[:2] == (500.0, "VWAP")


@pytest.mark.parametrize("text,exact,price", [
    ("Rights 1:4 @ Rs 10/- + Premium Rs 190/-", False, None), ("Rights 1:4 @ Rs 10/- Per Share At A Premium Of Rs 190/-", False, None),
    ("Rights 1:4 @ Rs 200/-", True, 200.0), ("Rights 1:4 @ Rs 200/- (Including Premium Of Rs 190)", True, 200.0)])
def test_c3_a_rights_price_in_two_parts_is_not_read_as_the_face_value(text, exact, price):
    assert store.rights_issue_exact(text) is exact and store.rights_terms(text)["issue_price"] == price
    assert (store.rights_price_effect(text, 250.0) is not None) is exact


@pytest.mark.parametrize("share", [1.0, 1.2])
def test_c4_a_payout_as_big_as_the_price_never_stops_the_job(share):
    raw = [{"date": "a", "close": 100.0}, {"date": "b", "prev_close": 100.0, "close": 100.0}]
    adj = [{"date": "a", "close": 100.0}, {"date": "b", "open": 100.0, "close": 100.0}]
    assert store.unexplained_moves(raw, adj, (), {"b": share}) == []


def test_c6_a_wrong_bar_from_before_a_rename_is_asked_under_the_old_symbol():
    asked = []

    class F:
        def chunks(self, _tool, _key, name, _n, end, _stop):
            asked.append((name, end))
            return ([{"date": "2025-04-08", "series": "EQ", "close": 215.19}] if name == "ZOMATO" else
                    [{"date": "2025-04-09", "series": "EQ", "close": 216.0}]), []
    old = [{"date": "2025-04-08", "series": "EQ", "close": 210.0}, {"date": "2025-04-09", "series": "EQ", "close": 216.0}]
    e = {"stitched_from": {"old": "ZOMATO", "last_old_session": "2025-04-08"}}
    got = backfill._full_refetch(F(), "ETERNAL", "2026-12-24", "2021-12-24", old, e, [], "2025-04-08")
    assert [b["close"] for b in got] == [215.19, 216.0] and asked == [("ETERNAL", "2026-12-24"), ("ZOMATO", "2025-04-08")]
    asked.clear()
    backfill._full_refetch(F(), "ETERNAL", "2026-12-24", "2021-12-24", old, e, [], "2025-04-09")
    assert asked == [("ETERNAL", "2026-12-24")]                             # no extra call for a bar after the rename


def test_c7_a_past_member_without_an_adjusted_series_is_asked_again():
    assert past_members._rewalk({"status": "PARTIAL", "walk_rev": 99, "problems": [{"corporate_actions": "CORPORATE_ACTIONS_UNVERIFIED"}]})
    assert not past_members._rewalk({"status": "PARTIAL", "walk_rev": 99, "problems": [{"covered": False}]})


def test_c10_a_failed_second_walk_keeps_what_was_stored(tmp_path):
    import test_audit_a_data_fixes as ta
    from test_past_members import FakeMcp, synth

    class Down(FakeMcp):
        def call(self, tool, args):
            if tool in ("get_stock_history", "get_corporate_actions"):
                raise backfill.McpError("down")
            return super().call(tool, args)
    bars = {"GONE": synth("GONE", "2021-12-07", "2024-01-30")}
    listing = {"symbols": ["GONE"], "spans": {"GONE": ta.LISTING["spans"]["GONE"]}}
    run = lambda mcp, **k: past_members.run(tmp_path, listing, backfill.Fetcher(mcp, pause=0), log=lambda *_: None, calendar=[], **k)  # noqa: E731
    run(ta.DivFake(bars))
    one = store.load_json(tmp_path / "manifest.json", {})["symbols"]["GONE"]
    run(Down(bars), refresh=True)
    two = store.load_json(tmp_path / "manifest.json", {})["symbols"]["GONE"]
    assert two["status"] == "FAILED" and "down" in two["error"] and one["raw_sha256"]
    assert {k: two[k] for k in ("raw_sha256", "rows", "first_date", "corporate_actions")} == \
           {k: one[k] for k in ("raw_sha256", "rows", "first_date", "corporate_actions")}


def test_c8_a_replacement_check_makes_up_for_the_one_it_replaced():
    rows = [{"symbol": f"P{i}", "date": "d", "status": "MATCH", "match": True} for i in range(20)]
    rows += [{"symbol": f"C{i}", "date": "d", "confirm": True, "status": "UNVERIFIABLE" if i < 6 else "MATCH", "match": i >= 6}
             for i in range(20)]
    five = [{"symbol": f"R{i}", "date": "d", "confirm": True, "replaces": "x", "status": "MATCH", "match": True} for i in range(6)]
    assert backfill.spot_check_summary(rows + five, 20)["confirm"] == {"n": 20, "matches": 20, "unverifiable": 0, "max_unverifiable": 4}
    assert backfill.spot_check_summary(rows, 20)["confirm"]["unverifiable"] == 6


@pytest.mark.parametrize("status", ["CORPORATE_ACTIONS_UNVERIFIED", "ok"])
def test_c9_the_pc_backfill_invents_no_dividend_answer(tmp_path, status):
    import test_universe_store as tu
    st = tmp_path / "store"
    backfill.run(st, ["X", "Z"], tu.F(tu.PcCollide()), log=lambda *_: None)
    m = tu.manifest(st)
    ca = m["symbols"]["Z"]["corporate_actions"]
    if status == "ok":                                                    # a store row from before dividends were read
        ca.pop("dividend_events", None), ca.pop("dividend_lookup", None)
    else:                                                                 # the lookup never answered; one saved dividend row
        for k in ("split_bonus_events", "other_events", "applied"):
            ca.pop(k, None)
        ca.update(status=status, error="lookup failed", dividend_events=[{"exDate": "2024-08-01", "actionType": "DIVIDEND", "purpose": "Dividend - Rs 5 Per Share"}])
    store.save_json(st / "manifest.json", m)
    pc_backfill.main(["apply", "--store", str(st), "--files", str(tu._bhav_files(tmp_path / "bhav"))])
    e = tu.manifest(st)["symbols"]["Z"]
    assert e["pc_backfill"]["dates"]                                      # the bars were filled
    got = e["corporate_actions"]
    if status == "ok":
        assert got["status"] == "ok" and "dividend_events" not in got     # MISSING, not "no dividends"
    else:
        assert (got["status"], got["error"]) == (status, "lookup failed") and len(got["dividend_events"]) == 1


def test_c12_a_sell_outside_the_watch_list_is_priced_and_counted():
    stamp = "2026-12-24T10:30:00+05:30"
    cfg = live_quotes.load_cfg()
    doc = {"todays_list": {"built_by_mode": "morning", "valid_reason": "MARKET_HOURS", "signal_close": "2026-12-23", "buy": []},
           "watchlist": [{"symbol": "AAA"}], "actions": [{"symbol": "OUT", "action": "SELL"}]}
    q = {"ltp": 10.0, "prev_close_quote": 9.9, "quote_ts": "2026-12-24 10:29:00", "series": "EQ"}
    b, _ = live_quotes.live_prices(doc, cfg, stamp, fetch_bulk=lambda s, c: {"quotes": {"AAA": q}, "missing": {}, "calls": 1, "error": None},
                                   fetch=lambda need, c: {"OUT": q})
    assert set(b["prices"]) == {"AAA", "OUT"} and b["asked"] == 2 and b["not_checked_count"] == 0, b
    assert not [e for e in v._check_live_prices({**doc, "live_prices": b})]
    assert live_quotes.live_prices(doc, {}, stamp, fetch_bulk=None, fetch=None)[0]["sell_limit"]["sell_live_factor"] is None              # C11: never 0


def test_c14_an_isin_change_shows_both_isins():
    got = weekly_chain._changes({"n": {("AAA", "INE999A01010")}}, {"n": {("AAA", "INE001A01010")}})
    assert got == {"n": {"added": ["AAA (INE999A01010)"], "removed": ["AAA (INE001A01010)"]}}


# ---------------------------------------------------------------- headlines, papers, numbers
def _head(title, sym, flag, minute, link):
    return {"source": "ET", "feed_id": "et", "title": title, "link": link, "published_ist": f"2026-12-22T10:{minute:02d}:00+05:30",
            "symbol": sym, "redflag_type": flag}


def test_d1_two_companies_are_two_stories():
    a = _head("HDFC Bank faces RBI penalty of Rs 1 crore", "HDFCBANK", ORDER, 0, "https://a.example/1")
    b = _head("ICICI Bank faces RBI penalty of Rs 1 crore", "ICICIBANK", ORDER, 5, "https://a.example/2")
    assert {(x["symbol"], x["redflag_type"]) for x in feeds.merge([a, b])} == {("HDFCBANK", ORDER), ("ICICIBANK", ORDER)}
    assert len(news_dedupe.dedupe([a, {**b, "title": a["title"], "symbol": None}])) == 1       # an unnamed copy still joins
    same = feeds.merge([a, {**b, "link": a["link"]}])
    assert [(x["symbol"], x["redflag_type"]) for x in same] == [(None, None)]


def test_d2_the_title_shown_is_the_one_that_carries_the_flag():
    a = _head("ABC Ltd Q3 profit rises 20% YoY", "ABC", None, 0, "https://a.example/1")
    b = _head("ABC Ltd Q3 profit rises 20%, auditor resigns", "ABC", "auditor_resignation", 30, "https://a.example/1")
    x = feeds.merge([a, b])[0]
    assert x["title"] == b["title"] and x["redflag_type"] == "auditor_resignation" and x["published_ist"] == b["published_ist"]


def test_d3_a_web_article_joins_company_and_event_only_in_one_sentence():
    class M:
        def map(self, s):
            return ("INFY", "") if "Infosys" in s else (None, "")
    p = "<p>Infosys reported growth. Meanwhile, an unlisted rival faced a SEBI penalty. {}</p>"
    flags = lambda t: web_articles.red_flags({"sites": [{"id": "z", "items": [web_articles.extract_facts(p.format(t), "https://a", M())]}]})  # noqa: E731
    assert flags("") == []
    assert [(f["symbol"], f["redflag_type"]) for f in flags("The auditor of Infosys resigned.")] == [("INFY", "auditor_resignation")]


ONE = lambda x: {"parse": "SINGLE", "value": x}  # noqa: E731
BAR = {"date": "2026-12-22", "low": 980.0, "high": 1020.0, "close": 1000.0}


@pytest.mark.parametrize("action,entry,target,stop,bad", [
    ("BUY", ONE(1000.0), ONE(0.0), ONE(900.0), True), ("BUY", ONE(1000.0), ONE(1200.0), ONE(0.0), True),
    ("SELL", ONE(1000.0), ONE(1500.0), ONE(1100.0), True), ("SELL", ONE(1000.0), ONE(900.0), ONE(1100.0), False),
    ("BUY", ONE(1000.0), {"parse": "RANGE", "low": 1100.0, "high": 11000.0}, ONE(900.0), True),
    ("BUY", {"parse": "RANGE", "low": 980.0, "high": 1010.0}, {"parse": "RANGE", "low": 1100.0, "high": 1150.0}, ONE(950.0), False),
    ("BUY", ONE(1000.0), ONE(1200.0), None, False)])
def test_d7_d8_d9_impossible_call_prices_are_refused(action, entry, target, stop, bad):
    got = number_checks.check_call({"action": action, "entry_text": "Rs 1,000"}, {"entry": entry, "target": target, "stop_loss": stop}, BAR)
    assert bool(got) is bad, got


def test_d8_a_sell_call_is_checked_without_a_price_bar_too():
    d = {"entry": ONE(1000.0), "target": None, "stop_loss": ONE(900.0)}
    assert number_checks.check_call({"action": "SELL"}, d, None) and not number_checks.check_call({"action": "BUY"}, d, None)


def test_d10_d15_the_resolver_keeps_a_contradiction_and_a_related_firm_open():
    r = Resolver.from_files(ENGINE / "config" / "universe" / "nifty500.csv", ENGINE / "config" / "aliases.csv") \
        if (ENGINE / "config" / "aliases.csv").exists() else Resolver.from_files(
            ENGINE / "config" / "universe" / "nifty500.csv", next(ENGINE.rglob("aliases.csv")))
    sym = lambda *a: r.resolve(*a)["nse_symbol"]  # noqa: E731
    assert sym("Coal India / Eastern Coalfields", "TCS") is None and sym("Coal India / Eastern Coalfields") == "COALINDIA"
    assert sym("Subsidiary of Infosys (Infosys)") is None and sym("Infosys (INFY)") == "INFY"


def test_d13_both_flag_checks_skip_the_same_titles():
    t = "RBI money market operations: penalty rate auction"
    assert feeds.redflag_type(t) is None and feeds.redflag_type_holds(t, ORDER) is False


def test_d14_a_word_that_starts_like_a_month_is_no_date():
    d = lambda *a: {dt.date(*a)}  # noqa: E731
    assert papers.dates_in_name("ET 12 Market 2026.pdf") == set()
    assert papers.dates_in_name("ET 2026-12-24 12 Market 26.pdf") == d(2026, 12, 24)
    for n in ("ET 24 December 2026.pdf", "ET 24-Dec-26.pdf", "ET_24Dec2026.pdf", "ET Dec 24, 2026.pdf"):
        assert papers.dates_in_name(n) == d(2026, 12, 24), n
    assert papers.dates_in_name("ET 24 Sept 2026.pdf") == d(2026, 9, 24)
    assert papers.edition_check("ET 01 Market 26.pdf", ["2026-12-24"], "2026-12-24")[0] == "OK"


@pytest.mark.parametrize("period,day", [("Q3 FY26", False), ("Q3 2026", False), ("H1 FY27", False), ("FY27", False), ("Dec 24", True), ("", True)])
def test_d16_a_quarter_is_not_the_days_quote(period, day):
    assert (number_checks.figure_key({"name": "Brent crude", "period_text": period}) == "brent") is day


def test_d21_a_damaged_headline_file_is_refused_not_a_crash():
    base = {"schema_version": feeds.SCHEMA, "kind": feeds.KIND, "status": "ok"}
    for bad in ({"feeds": [], "items": ["x"]}, {"feeds": ["x"], "items": []}, {"feeds": {}, "items": {"a": 1}}):
        assert feeds.validate_doc({**base, **bad})


def test_d23_d25_an_ist_date_and_a_smaller_than_sign_are_read():
    assert feeds.parse_pubdate("2026-12-22 10:00:00 IST").isoformat() == "2026-12-22T10:00:00+05:30"
    assert feeds.clean_title("ABC profit &lt; Rs 100 cr &amp; debt &gt; Rs 50 cr") == "ABC profit < Rs 100 cr & debt > Rs 50 cr"
    assert feeds.clean_title("<b>ABC</b> &lt;i&gt;up&lt;/i&gt;") == "ABC up"


# ---------------------------------------------------------------- workflows, health
def test_the_workflow_fixes_are_in_place():
    wf = lambda n: (REPO / ".github" / "workflows" / n).read_text(encoding="utf-8")  # noqa: E731
    assert "timedelta(minutes=60)" in wf("filings_fetch.yml") and "timedelta(minutes=100)" not in wf("filings_fetch.yml")     # A-F15
    assert "/tmp/engine_now/benchmarks.py merge-long" in wf("benchmarks_probe.yml")                                           # B8
    assert "x.get('status')!='MISSING'" in wf("web_articles.yml")                                                             # D11
    step = wf("redflag_probe.yml").split("- name: Publish to redflag-probe-log branch")[1]
    assert re.search(r"\n\s+if: github\.event_name != 'pull_request' && github\.ref == 'refs/heads/main'\n", step)                                                     # D26


def test_a_f16_the_health_record_uses_the_banner_rule_of_the_website():
    src = (ENGINE / "ops" / "health_report.py").read_text(encoding="utf-8")
    assert "made_at[:16] > failed_at[:16]" in src and 'get("morning_run", {}).get("list_published"))\n    checks["run_status"]' not in src
    assert health_report
