"""Audit 22 Dec 2026, findings 11-5, 11-7, 11-8, 11-9: rules that worked but could be broken with every test green.
Each test was seen to fail with its rule broken (the mutation id stands beside the test). SYNTHETIC data, no network."""
import datetime as dt
import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
import backtest as bt  # noqa: E402
import intraday_probe as ip  # noqa: E402
from news import filings_fetch as ff, link_filings  # noqa: E402
from ops import benchmarks_refresh as br  # noqa: E402
from redflags import archive, output as rf_output, sources as rf_sources  # noqa: E402
from sources import mf_nav, mf_tracking, net, nse_mcp  # noqa: E402
from tests import test_b6c_money as money, test_m2_benchmarks_weekly as weekly  # noqa: E402
from universe import backfill, past_members, renames, store, symbol_master  # noqa: E402

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


# ------------------------------------------------------------------ red flags
def _flag_group(level):
    e = {"source_kind": "newspaper", "source": "SYNTH", "paper": "ET", "page": 3, "source_ref": "ET p.3",
         "published_ist": "2026-12-21T09:00:00+05:30"}
    return {"symbol": "SYNTHCO", "type": "auditor_resignation", "level": level, "hard_event": True, "reasons": [],
            "evidence": [e]}


@pytest.mark.parametrize("level,says,never", [("SUSPECTED", "no new buys", "sell"), ("CONFIRMED", "sell at next open", "no new buys")])
def test_only_a_confirmed_flag_text_says_sell(level, says, never):                                          # OU1
    doc = rf_output.build_document({"groups": [_flag_group(level)], "counts": {}, "unresolved": [], "ignored": []},
                                   now=dt.datetime(2026, 12, 21, 10, 0, tzinfo=IST), cfg={}, source_status={},
                                   universe_info={})
    text = doc["newspaper_only"][0]["summary"].lower()
    assert says in text and never not in text


def _official_rss(link):
    return ('<rss version="2.0"><channel><item><title>Order in the matter of SYNTHCO</title>'
            f'<link>{link}</link><pubDate>Mon, 21 Dec 2026 10:00:00 +0530</pubDate></item></channel></rss>')


def test_official_feed_whose_items_are_all_unreadable_is_failed():                                          # SO1
    cfg = {"id": "sebi_rss", "enabled": True, "format": "rss", "url": "https://www.sebi.gov.in/rss",
           "allowed_hosts": ["www.sebi.gov.in"]}
    read = lambda link: rf_sources.read_source(cfg, http=lambda url: (200, {}, _official_rss(link)))  # noqa: E731
    items, st = read("https://www.sebi.gov.in/a.html")
    assert len(items) == 1 and st["status"] == "ok"
    items, st = read("https://elsewhere.invalid/a.html")
    assert items == [] and st["status"] == "failed" and "bad link 1" in st["error"]


def _archived(link="https://www.sebi.gov.in/a.html", n=0):
    return {"source": "sebi", "title": f"SYNTHCO order {n}", "link": link, "published_ist": "2026-12-21T10:00:00+05:30"}


def test_archived_link_must_be_the_regulators_own_site():                                                   # AR2
    allowed = {"sebi": ["sebi.gov.in"]}
    for ok in ("https://sebi.gov.in/a", "https://www.sebi.gov.in/a"):
        assert archive.clean_item(_archived(ok), allowed)["link"] == ok
    for bad in ("https://evilsebi.gov.in/a", "https://sebi.gov.in.evil.invalid/a"):
        assert archive.clean_item(_archived(bad), allowed) is None


def test_oversize_archive_day_is_refused_whole(tmp_path, monkeypatch):                                      # AR3
    monkeypatch.setattr(archive, "MAX_ITEMS_PER_DAY", 2)
    p = archive.day_file(tmp_path, "2026-12-21")
    p.parent.mkdir(parents=True)
    for n, want in ((2, 2), (3, 0)):
        p.write_text(json.dumps({"kind": archive.KIND, "schema_version": archive.SCHEMA, "date": "2026-12-21",
                                 "items": [_archived(n=i) for i in range(n)]}), encoding="utf-8")
        items, err = archive.load_day(tmp_path, "2026-12-21", {"sebi": ["sebi.gov.in"]})
        assert len(items) == want and (err is None) == (n == 2)


# ------------------------------------------------------------------ NSE filings
SINCE = dt.datetime(2026, 12, 21, 15, 30, tzinfo=IST)
NOW = dt.datetime(2026, 12, 22, 9, 35, tzinfo=IST)
FEED = {"name": "Announcements", "url": "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml"}
FCFG = {"feeds": [FEED], "user_agent": "test", "retries": 0}


def _nse_rss(*items):
    return ('<rss version="2.0"><channel>' + "".join(
        f"<item><title>{t}</title><link>https://nsearchives.nseindia.com/corporate/{t}.pdf</link>"
        f"<description>d</description><pubDate>{p}</pubDate></item>" for t, p in items) + "</channel></rss>").encode()


def _fetch(body, prev=None):
    def opener(req, timeout=None):
        if isinstance(body, Exception):
            raise body
        return io.BytesIO(body)
    return ff.run("2026-12-22", SINCE, FCFG, opener=opener, sleep=lambda s: None, prev=prev, now=NOW)


def test_filing_at_the_exact_window_start_is_read():                                                        # FF2
    out = _fetch(_nse_rss(("AtStart", "21-Dec-2026 15:30:00"), ("Before", "21-Dec-2026 15:29:59")))
    assert [i["title"] for i in out["items"]] == ["AtStart"]


def test_only_earlier_items_inside_the_window_are_merged():                                                 # FF4
    prev = {"seen": {}, "items": [{"id": "in", "published_ist": "2026-12-21T15:30:00+05:30"},
                                  {"id": "old", "published_ist": "2026-12-21T15:29:00+05:30"}]}
    out = _fetch(_nse_rss(("New", "22-Dec-2026 09:00:00")), prev)
    assert {i["id"] for i in out["items"][1:]} == {"in"} and out["merged_from_prev"] == 1


def test_the_feeds_own_address_is_not_a_filing_link():                                                      # FF5
    assert ff.link_kind("https://nsearchives.nseindia.com/corporate/a.pdf") == "filing"
    assert ff.link_kind(FEED["url"]) == "feed"


def test_a_failed_feed_keeps_what_the_earlier_fetch_knew():                                                 # FF6
    out = _fetch(TimeoutError("timed out"), {"seen": {"Announcements": ["a", "b"]}, "items": []})
    assert out["feeds"] == {"Announcements": "failed"} and out["seen"] == {"Announcements": ["a", "b"]}


def test_the_nearest_filing_is_the_one_cited():                                                             # LF2
    f = lambda day: {"symbol": "SYNTHCO", "type": "x", "published_ist": f"2026-12-{day}T10:00:00+05:30",  # noqa: E731
                     "link": f"https://nsearchives.nseindia.com/{day}.pdf"}
    r = link_filings.link_one({"symbol": "SYNTHCO", "type": "x", "date": "2026-12-21"}, [f("18"), f("20")])
    assert r["filing_match"] == "MATCH" and r["filing_ref"]["date"] == "2026-12-20"


# ------------------------------------------------------------------ NSE prices, transport
def test_incomplete_corporate_action_list_is_refused():                                                     # NM1
    c = nse_mcp.NseMcpClient()
    reply = {"actions": [{"actionType": "SPLIT", "exDate": "2026-12-01", "adjustmentFactor": 0.2}]}
    c.call = lambda tool, args: reply
    assert c.corporate_actions("SYNTHCO", "2026-01-01", "2026-12-21") == reply["actions"]
    reply = {"actions": [], "warning": "partial result"}
    with pytest.raises(nse_mcp.SourceDataError, match="incomplete"):
        c.corporate_actions("SYNTHCO", "2026-01-01", "2026-12-21")


def test_todays_prices_are_expected_only_from_18_00():                                                      # NM3
    at = lambda h, m: nse_mcp.expected_session(dt.datetime(2026, 12, 22, h, m, tzinfo=IST))  # noqa: E731
    assert at(17, 59) == dt.date(2026, 12, 21) and at(18, 0) == dt.date(2026, 12, 22)


def test_prices_more_than_four_days_old_are_failed():                                                       # NM6
    exp = dt.date(2026, 12, 22)
    assert nse_mcp.check_session("2026-12-18", exp)[0] == "stale"
    assert nse_mcp.check_session("2026-12-17", exp)[0] == "failed"


@pytest.mark.parametrize("code,tries", [(403, 1), (404, 1), (429, 3), (503, 3)])
def test_only_429_and_5xx_are_asked_again(code, tries):                                                     # NE1 NE2
    calls = []

    def opener(req, timeout):
        calls.append(1)
        raise urllib.error.HTTPError(req.full_url, code, "x", {}, None)
    with pytest.raises(net.HttpError):
        net.request("https://x.invalid", opener=opener, retries=2, sleep=lambda s: None)
    assert len(calls) == tries


def test_index_value_more_than_five_minutes_behind_is_no():                                                 # IP1
    s = lambda delay, last: {"index": {"delay_s": delay, "last": last},  # noqa: E731
                             "stocks": {x: {"ltp": 1.0, "delay_s": 0} for x in ip.SYMBOLS}}
    assert ip.verdict([s(10, 1.0), s(300, 2.0)], True)["verdict"] == "YES"
    assert ip.verdict([s(10, 1.0), s(301, 2.0)], True)["verdict"] == "NO"


# ------------------------------------------------------------------ price store
def test_a_split_inside_a_data_gap_is_not_judged_by_the_price():                                            # UT1
    ev = [{"exDate": "2026-12-14", "actionType": "BONUS", "factor": 0.5}]
    bars = lambda first: [{"date": first, "close": 100.0}, {"date": "2026-12-15", "close": 100.0}]  # noqa: E731
    keep, bad, unchecked = store.check_factors(bars("2026-12-08"), ev)               # 7 days apart: judged
    assert keep == [] and len(bad) == 1
    keep, bad, unchecked = store.check_factors(bars("2026-12-07"), ev)               # 8 days: NSE's factor stays
    assert bad == [] and len(keep) == len(unchecked) == 1


def test_one_stray_bar_cannot_create_a_session(tmp_path):                                                   # UT3
    days = ["2026-12-17", "2026-12-18", "2026-12-21"]
    bars = {f"S{i}": [{"date": d} for d in days] for i in range(4)}
    bars["S0"].insert(2, {"date": "2026-12-19"})                                      # a Saturday
    assert store.trading_calendar(tmp_path, list(bars), raw=bars.get) == days
    bars["S1"].insert(2, {"date": "2026-12-19"})                                      # half of the stocks: a session
    assert "2026-12-19" in store.trading_calendar(tmp_path, list(bars), raw=bars.get)


RENAME = {"old": "OLDCO", "new": "NEWCO", "last_old_session": "2026-12-17", "first_new_session": "2026-12-18",
          "old_last_close": 100.0, "new_first_prev_close": 100.0}


def test_rename_needs_the_reviewed_old_close():                                                             # RN2
    go = lambda c: renames.stitch([{"date": "2026-12-17", "close": c}],  # noqa: E731
                                  [{"date": "2026-12-18", "close": c, "prev_close": c}], RENAME)
    bars, why = go(100.0)
    assert why is None and len(bars) == 2
    bars, why = go(104.0)                                          # the two series agree, the reviewed row does not
    assert "differs from config" in why and len(bars) == 1


def test_one_old_symbol_cannot_feed_two_new_ones(tmp_path):                                                 # RN4
    rows = [{**{k: "x" for k in renames.REQUIRED}, **RENAME, "new": n} for n in ("NEWCO", "OTHER")]
    p, h = tmp_path / "r.json", tmp_path / "h.json"
    h.write_text(json.dumps({"status": "VERIFIED", "years": {"2026": []}}), encoding="utf-8")
    p.write_text(json.dumps({"renames": rows[:1]}), encoding="utf-8")
    assert list(renames.load(p, h)["accepted"]) == ["NEWCO"]
    p.write_text(json.dumps({"renames": rows}), encoding="utf-8")
    doc = renames.load(p, h)
    assert doc["accepted"] == {} and len(doc["rejected"]) == 2


def test_member_span_is_covered_only_within_seven_days():                                                   # PM1
    bars = [{"date": "2026-01-08"}, {"date": "2026-06-30"}]
    cov = lambda a, z: past_members.coverage(bars, [[a, z]], "2022-01-01")[0]["covered"]  # noqa: E731
    assert cov("2026-01-01", "2026-07-07") is True
    assert cov("2025-12-31", "2026-07-07") is False and cov("2026-01-01", "2026-07-08") is False


def test_no_past_member_bar_after_the_target_day_is_stored(tmp_path):                                       # PM3
    row = lambda d: {"symbol": "GONE", "series": "EQ", "open": 100.0, "high": 101.0, "low": 99.0,  # noqa: E731
                     "close": 100.0, "prevClose": 100.0, "volume": 10, "totalTradedValue": 1000.0, "date": d}

    class Mcp:
        def call(self, tool, args):
            if tool == "get_stock_history" and args["endDate"] == "2026-12-08":
                return {"data": [row("2026-12-07"), row("2026-12-08"), row("2026-12-09")], "next_end_date": "2026-09-08"}
            return {"actions": [], "data": []}
    man = past_members.new_manifest({})
    past_members.fetch_symbol(tmp_path, man, backfill.Fetcher(Mcp(), pause=0), "GONE", [["2026-12-01", ""]], "2026-12-08")
    assert [b["date"] for b in store.read_bars(store.raw_path(tmp_path, "GONE"))] == ["2026-12-07", "2026-12-08"]


def test_a_short_symbol_list_is_not_installed(tmp_path):                                                    # SM2
    now = dt.datetime(2026, 12, 21, 20, 0, tzinfo=IST)
    (tmp_path / symbol_master.STATUS_NAME).write_text(json.dumps({"status": "OK", "last_ok_at_ist": now.isoformat()}))
    dest = tmp_path / "out.csv"
    for n, ok in ((symbol_master.MIN_ROWS - 1, False), (symbol_master.MIN_ROWS, True)):
        (tmp_path / symbol_master.CSV_NAME).write_text(
            ",".join(symbol_master.COLUMNS) + "\n" + "".join(f"S{i},,EQ\n" for i in range(n)), encoding="utf-8")
        assert symbol_master.install(tmp_path, dest, now=now)[0] is ok and dest.exists() is ok


def test_symbol_reply_of_another_segment_is_refused():                                                      # SM3
    call = lambda seg: lambda tool, args: {"segment": seg, "stocks": [{"symbol": "SYNTHCO", "series": "EQ"}]}  # noqa: E731
    assert symbol_master.fetch_all(call("EQUITY"))[0] == {"SYNTHCO": "EQ"}
    with pytest.raises(symbol_master.MasterError, match="expected EQUITY"):
        symbol_master.fetch_all(call("SME"))


# ------------------------------------------------------------------ mutual funds
WANT = {"scheme_code": "101", "expect": "Synth Index Fund", "plan": "Direct Plan", "option": "Growth"}
HEAD = "Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date"


def _navs(option="Growth", nav="150.5", mfapi=None, name="Synth Index Fund", today=None):
    asked = []

    def get(url):
        if url.startswith(mf_nav.MFAPI_BASE):
            asked.append(url)
            return json.dumps(mfapi or {"status": "ERROR"})
        return f"{HEAD}\n101;-;-;{name};Direct Plan;{option};{nav};18-Dec-2026\n"
    rows, st = mf_nav.fetch_navs([WANT], get=get, today=today)
    return rows, st, asked


def _mfapi(**kw):
    return {"status": "SUCCESS", "meta": {"scheme_code": 101, "scheme_name": "Synth Index Fund - Direct Plan - Growth"},
            "data": [{"date": "18-12-2026", "nav": "151.0"}], **kw}


def test_fund_price_older_than_five_days_is_stale():                                                        # MN1
    for day, stale in ((23, False), (24, True)):
        rows, st, _ = _navs(today=dt.date(2026, 12, day))
        assert rows[0]["stale"] is stale and ("nav_stale" in st) is stale


@pytest.mark.parametrize("nav", ["0", "0.0000", "-3.2", "N.A."])
def test_zero_or_negative_fund_price_is_missing(nav):                                                       # MN2
    rows, st, _ = _navs(nav=nav)
    assert rows == [] and st["nav_missing"]["status"] == "failed"


def test_dividend_option_is_never_published_as_growth():                                                    # MN3
    assert _navs(option="Growth")[0][0]["nav"] == 150.5
    rows, st, _ = _navs(option="IDCW (ex Growth)")
    assert rows == [] and "NAME_MISMATCH" in st["nav_mismatch"]["error"]


def test_a_wrong_name_at_amfi_is_not_taken_from_the_backup():                                               # MN4
    rows, st, asked = _navs(name="Another Fund", mfapi=_mfapi())
    assert rows == [] and asked == [] and "AMFI" in st["nav_mismatch"]["error"]


def test_backup_reply_without_success_is_refused():                                                         # MN5
    assert _navs(nav="N.A.", mfapi=_mfapi())[0][0]["nav"] == 151.0
    rows, st, _ = _navs(nav="N.A.", mfapi=_mfapi(status="ERROR"))
    assert rows == [] and st["mfapi"]["status"] == "failed"


def test_weekly_fund_figures_older_than_14_days_are_stale():                                                # MT1
    doc = {"funds": {"101": {"computed_on": "2026-12-05", "fund_check": {}}}}
    stale = lambda day: mf_tracking.review_block([{"scheme_code": "101", "tracks": "SYNTH"}], doc,  # noqa: E731
                                                 today=dt.date(2026, 12, day), snapshot={"status": "none"})["stale"]
    assert stale(19) is False and stale(20) is True


def test_tracking_start_is_at_most_seven_days_off_one_year():                                               # MT4
    go = lambda start: mf_tracking.tracking_diff(  # noqa: E731
        [{"date": "2025-01-01", "nav": 90.0}, {"date": start, "nav": 100.0}, {"date": "2026-12-18", "nav": 110.0}],
        {start: 100.0, "2026-12-18": 112.0})
    assert go("2025-12-11")["pct"] == -2.0                          # 7 days before 18 Dec 2025
    assert go("2025-12-10")["status"] == "NO_COMMON_DATE" and go("2025-12-10")["pct"] is None


# ------------------------------------------------------------------ Saturday index files
NEW_TRI = weekly.TRI_OLD + [("2026-12-09", "103.10")]
NEW_PRICE = weekly.PRICE_OLD + [("2026-12-09", "72.00", "72.60", "71.90", "72.40")]


def test_failed_download_of_a_needed_index_stops_the_refresh(tmp_path, capsys):                             # BR3
    rc, st, before = weekly.run(tmp_path, NEW_TRI, NEW_PRICE, failures={"nifty50_tri": "cut reply"})
    assert rc != 0 and weekly.unchanged(st, before)
    assert "nifty50_tri" in "".join(capsys.readouterr())


def test_index_files_are_read_back_and_restored_on_a_mismatch(tmp_path):                                    # BR4
    st, fe = tmp_path / "s", tmp_path / "f"
    weekly.make_dir(st, weekly.TRI_OLD, weekly.PRICE_OLD)
    weekly.make_dir(fe, NEW_TRI, NEW_PRICE)
    before = {p.name: p.read_bytes() for p in st.iterdir()}
    p = br.plan(st, fe, weekly.VALID, weekly.TODAY, weekly.HOL)
    p["files"]["nifty50_tri.csv"] += b"2026-12-10,999\n"            # not what the manifest promises
    with pytest.raises(br.Refused, match="nifty50_tri.csv"):
        br.write(st, p)
    assert weekly.unchanged(st, before)


# ------------------------------------------------------------------ backtest
def test_dividend_before_a_bonus_is_paid_on_the_shares_held_then(tmp_path):                                 # BT1
    """11-8 (b): a real simulation. 1:1 bonus after the ex-date: adjusted shares are twice the shares held on it."""
    b, start, info = money._first_buy(tmp_path)
    cal, sym = info["sessions"], b["symbol"]
    ex = cal[cal.index(b["trade_date"]) + 10]
    root = tmp_path / "div"
    money.fx.write_store(root, n_syms=12)
    money._with_dividends(root, {s: [] for s in info["symbols"]}, cal[-1])
    money._with_dividends(root, {sym: [{"exDate": ex, "actionType": "DIVIDEND",
                                        "purpose": "SYNTHETIC Dividend - Rs 5 Per Share"}]}, cal[-1])
    eng = money._engine(tmp_path, root, info)
    eng.d.adj_factor[sym] = {d: 0.5 if d <= ex else 1.0 for d in cal}
    eng.set_window(start, cal[-1])
    cr = eng.simulate(money._settings(**money.HOLD), pay_tax=False)["dividend_credits"]
    assert [c["ex_date"] for c in cr] == [ex]
    assert cr[0]["raw_shares"] == pytest.approx(b["quantity"] / 2, rel=1e-6)
    assert cr[0]["amount_inr"] == pytest.approx(5 * b["quantity"] / 2, abs=0.01)


@pytest.mark.parametrize("cagr,failed", [(0.1401, []), (0.1399, [1])])
def test_verdict_one_needs_two_points_over_nifty(cagr, failed):                                             # BT3
    m = lambda c: {"cagr": c, "max_drawdown": -0.2, "status": "ok"}  # noqa: E731
    main = {"default_50q_50m": {"metrics": {"post_tax": m(cagr), "rolling_1y_excess_positive_share": 0.8}}}
    v = bt.verdict(main, {k: m(0.12) for k in bt.BENCH_KEYS}, [])
    assert v["failed_criteria"] == failed and v["result"] == ("FAIL" if failed else "PASS")


def test_idle_cash_flag_counts_every_session_without_a_yield(tmp_path):                                     # 11-8 (c)
    """test_b6c_money checks this count only 'if "window" in config', a key the report never has."""
    root = tmp_path / "s"
    info = money.fx.write_store(root, n_sessions=420)
    cal = info["sessions"]
    c = json.loads(json.dumps(money.COSTS))
    c["risk_free_and_cash_yield"] = {"tbill_91d_cutoff_yield": [
        {"value": 0.05, "effective_from": cal[300], "valid_until": cal[330], "status": "SYNTHETIC",
         "source": "https://example.invalid/SYNTHETIC"}]}
    eng = money._engine(tmp_path, root, info, c)
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    flag = [f for f in rep["flags"] if f.startswith("CASH_YIELD_NOT_SOURCED_SESSIONS:")]
    n = sum(1 for d in cal if d > cal[330] and rep["config"]["start"] <= d <= rep["config"]["end"])
    assert n > 0 and [int(f.split(":")[1]) for f in flag] == [n]


def test_months_back_keeps_day_29_to_31():                                                                  # 04-9
    from universe.backfill import months_back
    for d, n, want in (("2026-12-31", 6, "2026-06-30"), ("2026-12-29", 6, "2026-06-29"), ("2026-08-31", 6, "2026-02-28"),
                       ("2024-08-31", 6, "2024-02-29"), ("2026-12-28", 6, "2026-06-28")):
        assert months_back(dt.date.fromisoformat(d), n).isoformat() == want
