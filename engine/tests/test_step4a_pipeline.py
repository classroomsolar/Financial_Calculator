"""Step 4A in the decision engine: closes on unranked watchlist rows, actions_valid_from (PRE_OPEN / MARKET_HOURS /
AFTER_CLOSE, timing decided by Jay 9 Dec 2026), which run records which paper-ledger orders, the quality-list snapshot
fields of pipeline_status, and the model.json note. SYNTHETIC data only."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from decision_helpers import HOLIDAYS, IST, env, run  # noqa: E402

import quality_lists as ql  # noqa: E402
import validate_latest_json as vlj  # noqa: E402
from decision import ledger as led  # noqa: E402
from decision import pipeline  # noqa: E402
from decision import prices  # noqa: E402


def valid(res):
    errs = vlj.validate(res["doc"], require_version="2.1")
    assert not errs, errs[:10]
    return res["doc"]


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    e = env(tmp_path_factory.mktemp("s4a"))
    return e, valid(run(e))


# ---------------------------------------------------------------- 3. closes on unranked rows
def test_liquidity_dropped_rows_carry_the_close_and_history(base):
    e, doc = base
    ps = prices.PriceStore(e["store"])
    rows = [w for w in doc["watchlist"] if w["reasons"] == ["LIQUIDITY_BOTTOM_10PCT"]]
    assert len(rows) == 15
    for w in rows:
        assert w["decision"] == "AVOID" and w["rank"] is None
        last = [b for b in ps.adj(w["symbol"]) if b["date"] <= doc["data_asof"]][-1]
        assert w["components"]["price"]["close"] == round(last["close"], 4)     # the store's own adjusted close
        assert w["asof"] == last["date"] == doc["data_asof"]                   # close date for the website
        assert set(w["components"]) == {"price"} and set(w["components"]["price"]) == {"close"}
        hist = doc["price_history"]["closes"][w["symbol"]]                     # highest close since entry (D22b)
        assert hist[-1] == round(last["close"], 2)


def test_other_unranked_rows_get_a_close_only_when_it_is_trustworthy(base):
    _, doc = base
    by = {w["symbol"]: w for w in doc["watchlist"]}
    assert by["SYNCAUNV"]["components"] == {} and "SYNCAUNV" not in doc["price_history"]["closes"]   # never invented
    stale = by["SYNSTALE"]
    assert stale["reasons"] == ["STALE_PRICES"] and stale["components"]["price"]["close"] > 0
    assert stale["asof"] < doc["data_asof"]                                    # its own (older) close date
    for s in ("SYNGAPPY", "SYNLENDX"):
        assert by[s]["decision"] == "INSUFFICIENT_DATA" and by[s]["components"]["price"]["close"] > 0
    # nothing else changes on unranked rows: no EMA, no triage below_200dma guess
    assert all(by[s]["triage_inputs"]["below_200dma"] is None for s in ("SYNSTALE", "SYNGAPPY", "SYNILQ01"))


def test_contract_documents_unranked_closes():
    c = json.loads((ENGINE.parent / "website" / "data" / "contract_latest_2_1.json").read_text())
    d = c["properties"]["watchlist"]["items"]["properties"]["components"]["description"]
    assert "LIQUIDITY_BOTTOM_10PCT" in d and "never invented" in d
    assert "watchlist[].components.price.close" in c["x-website-reads"]["My Portfolio"]


# ---------------------------------------------------------------- 4. actions valid from (Jay, 9 Dec 2026)
def T(day, hh, mm=0, ss=0):
    return dt.datetime.fromisoformat(f"{day}T{hh:02d}:{mm:02d}:{ss:02d}").replace(tzinfo=IST)


@pytest.mark.parametrize("finished, planned, session, reason", [
    # PRE_OPEN: finished before 09:15 IST of the planned session
    (T("2026-12-04", 20, 0), "2026-12-07", "2026-12-07", "PRE_OPEN"),       # Friday evening run for Monday
    (T("2026-12-07", 7, 30), "2026-12-07", "2026-12-07", "PRE_OPEN"),
    (T("2026-12-07", 9, 14, 59), "2026-12-07", "2026-12-07", "PRE_OPEN"),
    (T("2026-12-12", 9, 0), "2026-12-14", "2026-12-14", "PRE_OPEN"),        # Saturday weekly run for Monday
    (T("2026-12-25", 8, 0), "2026-12-28", "2026-12-28", "PRE_OPEN"),        # on the 25 Dec holiday, before Mon open
    # MARKET_HOURS: 09:15-15:30 IST of the planned session = the normal ~10:30 morning run
    (T("2026-12-07", 9, 15), "2026-12-07", "2026-12-07", "MARKET_HOURS"),   # at the open
    (T("2026-12-07", 10, 35), "2026-12-07", "2026-12-07", "MARKET_HOURS"),
    (T("2026-12-07", 15, 30), "2026-12-07", "2026-12-07", "MARKET_HOURS"),  # at the close
    # AFTER_CLOSE: after 15:30 of the planned session or a later day -> the next open after the run
    (T("2026-12-07", 15, 30, 1), "2026-12-07", "2026-12-08", "AFTER_CLOSE"),
    (T("2026-12-07", 23, 30), "2026-12-07", "2026-12-08", "AFTER_CLOSE"),
    (T("2026-12-08", 8, 0), "2026-12-07", "2026-12-08", "AFTER_CLOSE"),     # next day before its open: that open
    (T("2026-12-08", 10, 0), "2026-12-07", "2026-12-09", "AFTER_CLOSE"),    # a session later, market open: next one
    (T("2026-12-12", 10, 0), "2026-12-11", "2026-12-14", "AFTER_CLOSE"),    # weekend (non-session day) -> Monday
    (T("2026-12-24", 16, 0), "2026-12-24", "2026-12-28", "AFTER_CLOSE"),    # Thu; Fri 25 Dec NSE holiday, weekend
    (T("2026-12-25", 10, 0), "2026-12-24", "2026-12-28", "AFTER_CLOSE"),    # on the holiday itself (non-session day)
])
def test_actions_valid_from_rule(finished, planned, session, reason):
    v = pipeline.actions_valid_from(finished, planned, HOLIDAYS, signal_close="2026-12-04")
    assert (v["session_date"], v["reason"], v["planned_session"]) == (session, reason, planned)
    assert v["open_ist"] == f"{session}T09:15:00+05:30" and v["signal_close"] == "2026-12-04"
    assert v["run_finished_ist"] == finished.isoformat(timespec="seconds")
    close = dt.datetime.combine(dt.date.fromisoformat(session), dt.time(15, 30), IST)
    assert finished <= close                                                   # never a session that has ended
    if reason != "MARKET_HOURS":
        assert dt.datetime.fromisoformat(v["open_ist"]) > finished             # valid from an open still ahead


def test_market_hours_note_is_the_decided_text():
    v = pipeline.actions_valid_from(T("2026-12-07", 10, 36), "2026-12-07", HOLIDAYS, signal_close="2026-12-04")
    assert v["note"] == ("Signals use the close of 2026-12-04; published 10:36 IST while the market is open; prices "
                         "have moved since - check the live price before ordering.")
    pre = pipeline.actions_valid_from(T("2026-12-04", 20, 5), "2026-12-07", HOLIDAYS, signal_close="2026-12-04")
    assert "prices have moved" not in pre["note"] and "valid from that open" in pre["note"]
    aft = pipeline.actions_valid_from(T("2026-12-12", 10, 0), "2026-12-11", HOLIDAYS, signal_close="2026-12-10")
    assert "valid from the next open, 2026-12-14 09:15 IST" in aft["note"]


@pytest.mark.parametrize("t, nxt", [
    (T("2026-12-04", 20, 0), "2026-12-07"), (T("2026-12-07", 9, 14), "2026-12-07"), (T("2026-12-07", 9, 15), "2026-12-08"),
    (T("2026-12-07", 10, 35), "2026-12-08"), (T("2026-12-24", 10, 35), "2026-12-28"), (T("2026-12-26", 9, 0), "2026-12-28"),
])
def test_next_open_after(t, nxt):
    assert pipeline.next_open_after(t, HOLIDAYS).isoformat() == nxt


def test_pre_open_morning_run(tmp_path):
    e = env(tmp_path)
    doc = valid(r := run(e, persist=True))                                    # Monday 07:30, data Fri 4 Dec
    v = doc["actions_valid_from"]
    assert v["reason"] == "PRE_OPEN" and v["session_date"] == v["planned_session"] == "2026-12-07"
    assert v["signal_close"] == doc["data_asof"] == "2026-12-04"
    assert {a["execute_at"] for a in doc["actions"]} == {"next open 2026-12-07"}
    orders = [ev for ev in r["ledger_events"] if ev["event"] == "ORDER"]
    assert orders and {(o["rule"], o["side"]) for o in orders} == {("D22c", "SELL")}   # morning: red-flag exits only
    assert v["paper_orders_session"] == "2026-12-07" == orders[0]["execute_date"]       # 07:30 -> today's open


def test_market_hours_morning_run_is_the_normal_mode(tmp_path):
    e = env(tmp_path)
    res = run(e, now=T("2026-12-07", 10, 35), persist=True)
    doc = valid(res)
    v = doc["actions_valid_from"]
    assert (v["reason"], v["session_date"], v["planned_session"]) == ("MARKET_HOURS", "2026-12-07", "2026-12-07")
    assert v["note"] == ("Signals use the close of 2026-12-04; published 10:35 IST while the market is open; prices "
                         "have moved since - check the live price before ordering.")
    assert doc["actions"] and all(a["execute_at"] == "today 2026-12-07 at live prices (market open; signal close "
                                  "2026-12-04)" for a in doc["actions"])
    assert not any(n.startswith(("LATE", "AFTER_CLOSE")) for n in res["notes"])      # not a late run
    orders = [ev for ev in res["ledger_events"] if ev["event"] == "ORDER"]
    assert [(o["symbol"], o["rule"]) for o in orders] == [("SYNFLAG", "D22c")]        # only the red-flag exit
    assert orders[0]["execute_date"] == "2026-12-08" == v["paper_orders_session"]     # next open AFTER recording
    assert orders[0]["recorded_ist"] == "2026-12-07T10:35:00+05:30" and orders[0]["recorded_by"] == "morning"
    assert any(ev["event"] == "FILL" for ev in res["ledger_events"])                  # fills of earlier orders


def test_after_close_run_and_a_holiday_week(tmp_path):
    # a morning run that GitHub delivers after the 15:30 close: valid from the next open, banner on the site
    e = env(tmp_path / "c")
    res = run(e, now=T("2026-12-07", 16, 0), persist=True)
    doc = valid(res)
    v = doc["actions_valid_from"]
    assert (v["reason"], v["session_date"]) == ("AFTER_CLOSE", "2026-12-08")
    assert all(a["execute_at"] == "open 2026-12-08 (published after the 2026-12-07 close)" for a in doc["actions"])
    assert any(n.startswith("AFTER_CLOSE") for n in res["notes"])
    # stale data (Wed 23 Dec), run on the Fri 25 Dec NSE holiday (a non-session day) after the planned Thu 24 Dec
    # session: valid from the next open, Mon 28 Dec
    now = T("2026-12-25", 10, 0)
    e = env(tmp_path / "h", now=now, asof=dt.date(2026, 12, 23))
    doc = valid(run(e, now=now, persist=True))
    v = doc["actions_valid_from"]
    assert doc["data_asof"] == "2026-12-23"
    assert (v["reason"], v["planned_session"], v["session_date"]) == ("AFTER_CLOSE", "2026-12-24", "2026-12-28")
    # stale data (Thu 10 Dec), run on Saturday 12 Dec (weekend): planned Fri 11 Dec has passed -> Mon 14 Dec
    now = T("2026-12-12", 10, 0)
    e = env(tmp_path / "s", now=now, asof=dt.date(2026, 12, 10))
    v = valid(run(e, now=now, persist=True))["actions_valid_from"]
    assert (v["reason"], v["planned_session"], v["session_date"]) == ("AFTER_CLOSE", "2026-12-11", "2026-12-14")
    # an on-time run on the holiday itself (data Thu 24 Dec, planned Mon 28 Dec) is still PRE_OPEN
    now = T("2026-12-25", 10, 0)
    e = env(tmp_path / "p", now=now, asof=dt.date(2026, 12, 24))
    v = valid(run(e, now=now, mode="evening", persist=True))["actions_valid_from"]
    assert (v["reason"], v["planned_session"], v["session_date"]) == ("PRE_OPEN", "2026-12-28", "2026-12-28")


def test_weekly_run_records_no_orders(tmp_path):
    now = T("2026-12-12", 9, 0)
    e = env(tmp_path / "w", now=now, asof=dt.date(2026, 12, 11))
    res = run(e, now=now, mode="weekly", persist=True)
    doc = valid(res)
    v = doc["actions_valid_from"]
    assert (v["reason"], v["session_date"], v["paper_orders_session"]) == ("PRE_OPEN", "2026-12-14", None)
    assert "weekly job records no orders" in v["paper_orders_note"] and res["ledger_events"] == []


def test_clock_is_the_recording_time(tmp_path):
    """run_daily passes the real clock: a run that starts 09:14 but finishes 09:16 is MARKET_HOURS and its
    red-flag exit fills at the NEXT open, not the one that has just passed."""
    e = env(tmp_path)
    res = run(e, now=T("2026-12-07", 9, 14), persist=True, clock=lambda: T("2026-12-07", 9, 16))
    doc = valid(res)
    assert doc["actions_valid_from"]["reason"] == "MARKET_HOURS"
    assert doc["actions_valid_from"]["run_finished_ist"] == "2026-12-07T09:16:00+05:30"
    orders = [ev for ev in res["ledger_events"] if ev["event"] == "ORDER"]
    assert orders and all(o["execute_date"] == "2026-12-08" for o in orders)


# ---------------------------------------------------------------- 4b. paper ledger: evening vs morning (S9, D24)
def _append(e, res):
    return led.Ledger(e["ledger"]).append(res["ledger_events"])


def _open(day):
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(9, 15), IST)


def test_evening_run_records_buys_sells_and_trims_for_the_next_open(tmp_path):
    e = env(tmp_path)
    res = run(e, now=T("2026-12-04", 20, 0), mode="evening", persist=True)   # Friday close, weekly check
    doc = valid(res)
    orders = [ev for ev in res["ledger_events"] if ev["event"] == "ORDER"]
    assert {o["side"] for o in orders} == {"BUY", "SELL", "TRIM"}
    assert {o["rule"] for o in orders} >= {"D21", "D22a", "D22b", "D22d"}
    assert all(o["execute_date"] == "2026-12-07" and o["signal_date"] == "2026-12-04" for o in orders)   # D24 T+1
    assert all(o["recorded_by"] == "evening" and _open(o["execute_date"]) > dt.datetime.fromisoformat(o["recorded_ist"])
               for o in orders)                                                # never back-dated (S9)
    v = doc["actions_valid_from"]
    assert (v["reason"], v["paper_orders_session"]) == ("PRE_OPEN", "2026-12-07")
    assert f"{len(orders)} paper order(s) recorded by this evening run" in v["paper_orders_note"]
    # rank snapshot: morning / weekly and every run on a week's last close (D250); W5 algo tracker: evening only; ledger anchor: every persisted run (CODE-08)
    assert set(res["side_files"]) <= {"algo/open_signals.json", "algo/subledgers.json", "ledger_anchor.json", "ranks/2026-12-04.json"}


def test_morning_after_evening_records_only_new_red_flag_exits(tmp_path):
    e = env(tmp_path)
    eve = run(e, now=T("2026-12-04", 20, 0), mode="evening", persist=True)
    _append(e, eve)
    mor = run(e, now=T("2026-12-07", 10, 35), mode="morning", persist=True)
    valid(mor)
    new = [ev for ev in mor["ledger_events"] if ev["event"] == "ORDER"]
    assert all(o["rule"] == "D22c" and o["side"] == "SELL" for o in new)    # never a buy, trim or other sell
    # SYNFLAG: the evening run already recorded its stop-loss SELL (same order id) -> not recorded twice
    assert not any(o["symbol"] == "SYNFLAG" for o in new)
    eve_actions = {(a["symbol"], a["action"]) for a in eve["doc"]["actions"] if a["action"] in ("BUY", "TRIM")}
    mor_actions = {(a["symbol"], a["action"]) for a in mor["doc"]["actions"] if a["action"] in ("BUY", "TRIM")}
    assert eve_actions & mor_actions                                           # same close: the list is still shown
    assert mor["doc"]["actions_valid_from"]["paper_orders_session"] is None
    assert "only red-flag exits" in mor["doc"]["actions_valid_from"]["paper_orders_note"]


def test_evening_orders_fill_at_the_next_open_and_never_earlier(tmp_path):
    """Friday-evening orders fill at Monday's open, seen by Monday's evening run (store up to Mon 7 Dec)."""
    e = env(tmp_path, now=T("2026-12-07", 20, 0), asof=dt.date(2026, 12, 7))
    fri = run(e, now=T("2026-12-04", 20, 0), mode="evening", persist=True)
    assert fri["doc"]["data_asof"] == "2026-12-04"
    assert not any(ev["event"] == "FILL" and ev["date"] > "2026-12-04" for ev in fri["ledger_events"])  # no look-ahead
    recs = _append(e, fri)
    fri_orders = {r["order_id"]: r for r in recs if r["event"] == "ORDER"}
    mon = run(e, now=T("2026-12-07", 20, 0), mode="evening", persist=True)
    valid(mon)
    fills = [ev for ev in mon["ledger_events"] if ev["event"] == "FILL" and ev["order_id"] in fri_orders]
    assert fills and all(f["date"] == "2026-12-07" for f in fills)            # the next open after recording
    assert {f["side"] for f in fills} >= {"BUY", "SELL"}
    _append(e, mon)
    again = run(e, now=T("2026-12-07", 21, 0), mode="evening", persist=True)   # re-run: nothing new
    assert again["ledger_events"] == []


def test_late_evening_run_fills_at_the_open_after_recording(tmp_path):
    """GitHub delivers Friday's evening run at 10:00 on Monday: its orders are recorded for Tuesday's open, never
    for the Monday open that had already passed (S9 never back-dated)."""
    e = env(tmp_path)
    res = run(e, now=T("2026-12-07", 10, 0), mode="evening", persist=True)
    doc = valid(res)
    orders = [ev for ev in res["ledger_events"] if ev["event"] == "ORDER"]
    assert orders and {o["execute_date"] for o in orders} == {"2026-12-08"}
    assert all(_open(o["execute_date"]) > dt.datetime.fromisoformat(o["recorded_ist"]) for o in orders)
    assert doc["actions_valid_from"]["reason"] == "MARKET_HOURS"
    assert doc["actions_valid_from"]["paper_orders_session"] == "2026-12-08"


def test_unpersisted_runs_record_nothing(tmp_path):
    e = env(tmp_path)
    for mode in ("evening", "morning"):
        res = run(e, now=T("2026-12-07", 10, 35), mode=mode, persist=False)
        assert res["ledger_events"] == [] and "not persisted" in valid(res)["actions_valid_from"]["paper_orders_note"]


# ---------------------------------------------------------------- 4c. validator accept / reject
def _vf(doc, **kw):
    bad = json.loads(json.dumps(doc))
    bad["actions_valid_from"].update(kw)
    return vlj.validate(bad, require_version="2.1")


@pytest.fixture(scope="module")
def market_doc(tmp_path_factory):
    e = env(tmp_path_factory.mktemp("s4a_mh"))
    return valid(run(e, now=T("2026-12-07", 10, 35), persist=True))


def test_validator_accepts_each_reason(base, market_doc, tmp_path):
    base = base[1]
    assert base["actions_valid_from"]["reason"] == "PRE_OPEN" and not vlj.validate(base, require_version="2.1")
    assert market_doc["actions_valid_from"]["reason"] == "MARKET_HOURS"
    assert not vlj.validate(market_doc, require_version="2.1")
    after = valid(run(env(tmp_path), now=T("2026-12-07", 16, 0), persist=True))["actions_valid_from"]
    assert after["reason"] == "AFTER_CLOSE"
    old = json.loads(json.dumps(base))
    del old["actions_valid_from"]                                              # additive: an older 2.1 file passes
    assert not vlj.validate(old, require_version="2.1")


def test_validator_rejects_wrong_reasons_and_past_opens(base, market_doc):
    base = base[1]
    # unknown or retired codes
    for code in ("SOMETIMES", "ON_TIME", "LATE_RUN"):
        assert any("contract" in x for x in _vf(base, reason=code)), code
    # PRE_OPEN that finished after the open
    assert any("PRE_OPEN needs" in x for x in _vf(base, run_finished_ist="2026-12-07T10:00:00+05:30"))
    # MARKET_HOURS outside 09:15-15:30, or without the note
    assert any("MARKET_HOURS needs" in x for x in _vf(base, reason="MARKET_HOURS", note=market_doc[
        "actions_valid_from"]["note"]))                                       # base finished 07:30
    assert any("note must" in x for x in _vf(market_doc, note="Valid today."))
    assert any("after the close of session_date" in x for x in
               _vf(market_doc, run_finished_ist="2026-12-07T16:00:00+05:30"))
    # AFTER_CLOSE naming the planned (past) session
    assert any("AFTER_CLOSE needs" in x for x in _vf(market_doc, reason="AFTER_CLOSE"))
    # actions naming an open before session_date
    assert any("names an open before" in x for x in _vf(base, reason="AFTER_CLOSE", session_date="2026-12-08",
                                                         open_ist="2026-12-08T09:15:00+05:30",
                                                         run_finished_ist="2026-12-07T16:00:00+05:30"))
    # paper orders that would fill at an open that had passed when recorded (S9)
    assert any("never back-dated" in x for x in _vf(market_doc, paper_orders_session="2026-12-07"))
    assert any("never back-dated" in x for x in _vf(market_doc, paper_orders_session="2026-12-12"))   # Saturday
    # signal_close must be data_asof
    assert any("signal_close" in x for x in _vf(market_doc, signal_close="2026-12-03"))


# ---------------------------------------------------------------- 1. quality-list status in latest.json
def test_pipeline_status_names_the_snapshot_and_its_verification(tmp_path):
    now = T("2027-01-01", 7, 30)                                              # after the committed snapshot date
    e = env(tmp_path, now=now, asof=dt.date(2026, 12, 31))
    doc = valid(run(e, now=now, quality_scores=None))                         # real committed snapshot, no store
    q = doc["pipeline_status"]["sources"]["quality_lists"]
    newest = ql.latest_snapshot_dir().name
    assert q["status"] == "ok" and q["snapshot"] == newest and q["location"] == "config" and q["verified_on"] is None
    # the market-data checkout has an index.json verifying the same bytes: verified_on is published
    man = json.loads((ql.latest_snapshot_dir() / "manifest.json").read_text())
    store_ql = Path(e["store"]) / ql.STORE_SUBDIR
    store_ql.mkdir()
    idx = ql._empty_index()
    ql._record(idx, ql.fingerprint(man), f"config/{newest}", T("2026-12-31", 19, 5), "77", "UNCHANGED")
    ql._write_index(store_ql, idx)
    q = valid(run(e, now=now, quality_scores=None))["pipeline_status"]["sources"]["quality_lists"]
    assert q["status"] == "ok" and q["verified_on"] == "2026-12-31" and q["location"] == "config"


# ---------------------------------------------------------------- 2. model.json note
def test_model_json_notes_are_not_stale():
    m = json.loads((ENGINE / "config" / "model.json").read_text())
    note = m["quality_source_note"]
    assert "build_latest.py must forward" not in note and "Step 3B integration" not in note
    assert "engine/decision/pipeline.py" in note and "model.quality_source" in note
    src = (ENGINE / "decision" / "pipeline.py").read_text()
    assert 'model.get("quality_source"' in src                                # the claim is true
    assert "top_100 assumption" not in m["paper_ledger"]["note"]
    assert "until Step 3B forwards" not in (ENGINE / "scoring.py").read_text()
