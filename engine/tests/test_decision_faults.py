"""Step 3 stage 6: fault injection (PROJECT_MASTER section 8 'Pipeline' row): source down, missing facts
file, holiday, duplicate day, stale data, kill switch, broken ledger, market-hours and after-close runs. Every case must still give
a VALID latest.json 2.1 (fail closed) with the right status and no new buys where data is missing.
SYNTHETIC data only."""
import datetime as dt
import json

import pytest

from decision_helpers import ENGINE, NOW, by_symbol, env, run
import run_daily
import validate_latest_json as v
from decision import ledger as led
from sources.nse_mcp import IST


def valid(res):
    errs = v.validate(res["doc"], require_version="2.1")
    assert errs == [], errs[:5]
    return res["doc"]


def no_buys(doc):
    return not any(a["action"] == "BUY" for a in doc["actions"]) and \
        not any(w["decision"] == "BUY" for w in doc["watchlist"])


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    return env(tmp_path_factory.mktemp("faults"))


def test_one_official_source_down_is_a_status(base):
    doc = valid(run(base, fail=("sebi_rss",)))
    st = doc["pipeline_status"]["sources"]
    assert st["red_flags_sebi_rss"]["status"] == "failed" and st["red_flags_official"]["status"] == "ok"
    assert not any(r["symbol"] == "SYN099" for r in doc["red_flags"])      # its only evidence was SEBI
    assert "RED_FLAG_CHECK_INCOMPLETE" not in doc["freshness"]["no_new_buys_reasons"]


def test_every_red_flag_source_down_and_no_papers_means_no_new_buys(base):
    doc = valid(run(base, fail=("sebi_rss", "rbi_press_releases", "ibbi_public_announcements"), news=False))
    assert doc["freshness"]["no_new_buys"] and "RED_FLAG_CHECK_INCOMPLETE" in doc["freshness"]["no_new_buys_reasons"]
    assert no_buys(doc)
    assert {p["status"] for p in doc["newspapers"]["papers"]} == {"NOT_RUN"}
    assert by_symbol(doc["actions"])["SYNCRASH"]["rule"] == "D22b"           # protective sells still shown


def test_missing_facts_file_is_not_run_never_a_crash(tmp_path):
    e = env(tmp_path, facts=False)
    doc = valid(run(e))
    assert [p["status"] for p in doc["newspapers"]["papers"]] == ["NOT_RUN"] * 4
    assert "no facts file for 2026-12-07" in doc["newspapers"]["papers"][0]["note"]
    assert doc["pipeline_status"]["sources"]["newspaper_reader"]["status"] == "failed"
    # market_outlook is always written (audit 9 Dec 2026, WEB-05): null with the reason, never a missing key
    assert doc["newspaper_views"] == [] and doc["market_outlook"] is None
    assert "No newspaper facts for 2026-12-07" in doc["market_outlook_reason"]
    assert not any(r["symbol"] == "SYNFLAG" for r in doc["red_flags"])      # no paper -> no newspaper flag


def test_corrupt_facts_file_is_a_status(tmp_path):
    e = env(tmp_path)
    (e["news"] / "2026-12-07" / "facts_2026-12-07.json").write_text("{not json")
    doc = valid(run(e))
    assert doc["pipeline_status"]["sources"]["newspaper_reader"]["status"] == "failed"


def test_nse_holiday(tmp_path):
    now = dt.datetime(2026, 12, 25, 23, 30, tzinfo=IST)                      # Christmas, NSE holiday (circular)
    e = env(tmp_path, now=now, asof=dt.date(2026, 12, 24))
    doc = valid(run(e, now=now, mode="evening"))
    ps = doc["pipeline_status"]
    assert doc["data_asof"] == "2026-12-24" and ps["market_open"] is False and "2026-12-25" in ps["market_closed_reason"]
    assert all(a["execute_at"] == "next open 2026-12-28" for a in doc["actions"])
    assert ps["sources"]["engine_mode"]["weekly_check"] is True              # Thursday = last session of the week
    assert doc["freshness"]["is_stale"] is False


def test_duplicate_day_appends_nothing_the_second_time(tmp_path):
    """The evening run records the paper orders (Jay, 9 Dec 2026); a second run on the same close appends nothing,
    and the morning run on that close adds only red-flag exits the ledger does not have yet."""
    ledger = tmp_path / "ledger"
    out = tmp_path / "latest.json"
    fri_eve = dt.datetime(2026, 12, 4, 20, 0, tzinfo=IST)
    args = ["--dry-run", "--now", fri_eve.isoformat(), "--out", str(out), "--ledger", str(ledger), "--mode", "evening"]
    assert run_daily.main(args) == 0
    first, doc1 = (ledger / led.FILE).read_bytes(), json.loads(out.read_text())
    assert first and any(e["event"] == "ORDER" for e in led.Ledger(ledger, allow_synthetic=True).events)
    assert run_daily.main(args) == 0
    assert (ledger / led.FILE).read_bytes() == first                          # same session -> nothing appended
    assert json.loads(out.read_text())["actions"] == doc1["actions"]
    morning = ["--dry-run", "--now", NOW.isoformat(), "--out", str(out), "--ledger", str(ledger), "--mode", "morning"]
    assert run_daily.main(morning) == 0
    added = led.Ledger(ledger, allow_synthetic=True).events[len(first.splitlines()):]
    assert all(e["event"] != "ORDER" or e["rule"] == "D22c" for e in added)
    assert run_daily.main(morning) == 0
    assert len(led.Ledger(ledger, allow_synthetic=True).events) == len(first.splitlines()) + len(added)   # morning re-run: nothing
    assert (ledger / "ranks" / "2026-12-04.json").exists()


def test_prev_rank_comes_from_the_last_saved_snapshot(tmp_path):
    ledger = tmp_path / "ledger"
    (ledger / "ranks").mkdir(parents=True)
    (ledger / "ranks" / "2026-12-03.json").write_text(json.dumps({"asof": "2026-12-03", "ranks": {"SYN001": 7}}))
    (ledger / "ranks" / "2026-12-04.json").write_text(json.dumps({"asof": "2026-12-04", "ranks": {"SYN001": 99}}))
    out = tmp_path / "latest.json"
    assert run_daily.main(["--dry-run", "--now", NOW.isoformat(), "--out", str(out), "--ledger", str(ledger)]) == 0
    w = {r["symbol"]: r for r in json.loads(out.read_text())["watchlist"]}
    assert w["SYN001"]["prev_rank"] == 7                                      # snapshot strictly before the data date


def test_stale_store_means_no_new_buys(tmp_path):
    e = env(tmp_path, asof=dt.date(2026, 12, 2))                             # store two sessions behind
    doc = valid(run(e))
    fr = doc["freshness"]
    assert fr["is_stale"] and fr["no_new_buys"] and "STALE_DATA" in fr["no_new_buys_reasons"]
    assert fr["data_asof"] == "2026-12-02" and fr["expected_session"] == "2026-12-04"
    assert no_buys(doc) and doc["pipeline_status"]["sources"]["market_data_store"]["status"] == "stale"
    assert any("STALE_DATA_NO_NEW_BUYS" in w["reasons"] for w in doc["watchlist"])


def test_kill_switch_paused(tmp_path):
    e = env(tmp_path)
    res = run(e, model={"paused": True, "paused_reason": "Jay paused the model (test)"}, persist=True)
    doc = valid(res)
    assert doc["paused"] is True and doc["paused_reason"] == "Jay paused the model (test)"
    assert no_buys(doc) and not any(a["action"] in ("SELL", "TRIM") for a in doc["actions"])
    crash = by_symbol(doc["actions"])["SYNCRASH"]
    assert (crash["action"], crash["blocked_by"]) == ("WATCH", ["PAUSED"])
    assert not any(ev["event"] == "ORDER" for ev in res["ledger_events"])   # fills of old orders only


def test_broken_ledger_fails_closed(tmp_path):
    e = env(tmp_path)
    f = e["ledger"] / led.FILE
    lines = f.read_text().splitlines()
    f.write_text("\n".join(lines[1:]) + "\n")                                # a line deleted
    doc = valid(run(e))
    assert doc["pipeline_status"]["sources"]["paper_ledger"]["status"] == "failed"
    assert "LEDGER_INVALID" in doc["freshness"]["no_new_buys_reasons"] and doc["actions"] == []


def test_morning_run_in_market_hours_never_back_dates_a_paper_trade(tmp_path):
    e = env(tmp_path)
    late = dt.datetime(2026, 12, 7, 10, 0, tzinfo=IST)                       # after the 09:15 open of 7 Dec
    res = run(e, now=late, persist=True)
    valid(res)
    orders = [ev for ev in res["ledger_events"] if ev["event"] == "ORDER"]
    assert orders and all(o["rule"] == "D22c" and o["execute_date"] == "2026-12-08" for o in orders)   # next open
    assert any(ev["event"] == "FILL" for ev in res["ledger_events"])         # fills of earlier orders still recorded


def test_market_hours_morning_run_reads_news_and_red_flags(tmp_path):
    """The normal morning run lands during market hours (~10:30 IST, Jay 9 Dec 2026; GitHub crons can also be hours
    late). It must read today's news-facts and the official red flags and publish the same research as a pre-open
    run; only the validity wording and the paper ledger differ (red-flag exits fill at the next open)."""
    e = env(tmp_path)
    pre = run(e, persist=True)
    mh = run(e, now=dt.datetime(2026, 12, 7, 11, 32, tzinfo=IST), persist=True)
    a, b = valid(pre), valid(mh)
    st = b["pipeline_status"]["sources"]
    assert [p["status"] for p in b["newspapers"]["papers"]] == [p["status"] for p in a["newspapers"]["papers"]]
    assert "NOT_RUN" not in {p["status"] for p in b["newspapers"]["papers"]}
    assert st["red_flags_official"]["status"] == "ok" and st["engine_mode"]["mode"] == "morning"
    assert b["red_flags"] == a["red_flags"] and b["newspaper_views"] == a["newspaper_views"]
    assert {(x["symbol"], x["level"]) for x in b["red_flags"]} >= {("SYNFLAG", "CONFIRMED"), ("SYNSUSP", "SUSPECTED")}
    strip = lambda acts: [{k: v for k, v in x.items() if k != "execute_at"} for x in acts]  # noqa: E731
    assert strip(b["actions"]) == strip(a["actions"])
    assert {x["execute_at"] for x in a["actions"]} == {"next open 2026-12-07"}     # signal Fri 4 Dec close
    assert {x["execute_at"] for x in b["actions"]} == {"today 2026-12-07 at live prices (market open; signal close 2026-12-04)"}
    assert a["actions_valid_from"]["reason"] == "PRE_OPEN" and b["actions_valid_from"]["reason"] == "MARKET_HOURS"
    assert b["actions_valid_from"]["session_date"] == "2026-12-07"
    assert all(x["real_trading_authorized"] is False for x in b["actions"])
    o_pre = [ev for ev in pre["ledger_events"] if ev["event"] == "ORDER"]
    o_mh = [ev for ev in mh["ledger_events"] if ev["event"] == "ORDER"]
    assert [o["execute_date"] for o in o_pre] == ["2026-12-07"] and [o["execute_date"] for o in o_mh] == ["2026-12-08"]


def test_evening_records_orders_weekly_never(tmp_path):
    """Jay, 9 Dec 2026: the evening run records the paper ledger's buys/sells/trims; the weekly job records none
    (it keeps its rank snapshot and weekly summary side files)."""
    e = env(tmp_path)
    eve = run(e, mode="evening", persist=True)
    valid(eve)
    assert {ev["side"] for ev in eve["ledger_events"] if ev["event"] == "ORDER"} >= {"BUY", "SELL"}
    # W5: the algo open-signal tracker; audit batch 3 (CODE-08): the ledger anchor of every persisted run; D250: the ranks of
    # the week's last close
    assert set(eve["side_files"]) <= {"algo/open_signals.json", "algo/subledgers.json", "ledger_anchor.json", "ranks/2026-12-04.json"}
    sat = dt.datetime(2026, 12, 5, 9, 0, tzinfo=IST)
    wk = run(e, now=sat, mode="weekly", persist=True)
    valid(wk)
    assert wk["ledger_events"] == []
    w = wk["side_files"]["weekly/2026-12-04.json"]
    assert w["execute_at"] == "2026-12-07" and {a["symbol"] for a in w["rank_exit_list"]} >= {"SYNWEAK"}
    assert w["scorecard"] and w["model_portfolio"]["positions"] >= 8


def test_no_price_store_keeps_the_previous_file(tmp_path, capsys):
    out = tmp_path / "latest.json"
    out.write_text("PREVIOUS")
    assert run_daily.main(["--now", NOW.isoformat(), "--out", str(out), "--store", str(tmp_path / "none"),
                           "--ledger", str(tmp_path / "l")]) == 3
    assert out.read_text() == "PREVIOUS" and "NO PRICE STORE" in capsys.readouterr().out
