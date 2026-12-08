"""Step 4A in the decision engine: closes on unranked watchlist rows, the late-run actions_valid_from field, the
quality-list snapshot fields of pipeline_status, and the model.json note. SYNTHETIC data only."""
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


# ---------------------------------------------------------------- 4. actions valid from
def T(day, hh, mm=0):
    return dt.datetime.fromisoformat(f"{day}T{hh:02d}:{mm:02d}:00").replace(tzinfo=IST)


@pytest.mark.parametrize("finished, planned, session, reason", [
    (T("2026-12-07", 7, 30), "2026-12-07", "2026-12-07", "ON_TIME"),        # 07:30 Monday, planned Monday open
    (T("2026-12-07", 9, 14), "2026-12-07", "2026-12-07", "ON_TIME"),
    (T("2026-12-07", 9, 15), "2026-12-07", "2026-12-08", "LATE_RUN"),       # at the open = late
    (T("2026-12-07", 10, 0), "2026-12-07", "2026-12-08", "LATE_RUN"),       # 10:00 on a session day
    (T("2026-12-07", 16, 0), "2026-12-07", "2026-12-08", "LATE_RUN"),       # after the close
    (T("2026-12-12", 10, 0), "2026-12-11", "2026-12-14", "LATE_RUN"),       # finished on a Saturday -> Monday
    (T("2026-12-24", 10, 0), "2026-12-24", "2026-12-28", "LATE_RUN"),       # Thu; Fri 25 Dec NSE holiday, weekend
    (T("2026-12-25", 8, 0), "2026-12-24", "2026-12-28", "LATE_RUN"),        # finished on the holiday itself
    (T("2026-12-12", 9, 0), "2026-12-14", "2026-12-14", "ON_TIME"),         # Saturday weekly run for Monday
    (T("2026-12-08", 6, 2), "2026-12-08", "2026-12-08", "ON_TIME"),         # evening slot 7 h late, before the open
])
def test_actions_valid_from_rule(finished, planned, session, reason):
    v = pipeline.actions_valid_from(finished, planned, HOLIDAYS)
    assert (v["session_date"], v["reason"], v["planned_session"]) == (session, reason, planned)
    assert v["open_ist"] == f"{session}T09:15:00+05:30"
    assert v["run_finished_ist"] == finished.isoformat(timespec="seconds")
    assert dt.datetime.fromisoformat(v["open_ist"]) > finished                 # never a past open


def test_on_time_morning_run(tmp_path):
    e = env(tmp_path)
    doc = valid(r := run(e, persist=True))
    v = doc["actions_valid_from"]
    assert v["reason"] == "ON_TIME" and v["session_date"] == v["planned_session"] == "2026-12-07"
    assert v["paper_orders_session"] == "2026-12-07" and "recorded for the 2026-12-07 open" in v["paper_orders_note"]
    assert any(ev["event"] == "ORDER" for ev in r["ledger_events"])
    assert {a["execute_at"] for a in doc["actions"]} == {"next open 2026-12-07"}


def test_morning_run_at_ten_on_a_session_day(tmp_path):
    e = env(tmp_path)
    res = run(e, now=T("2026-12-07", 10, 0), persist=True)
    doc = valid(res)
    v = doc["actions_valid_from"]
    assert v["reason"] == "LATE_RUN" and v["session_date"] == "2026-12-08" and v["planned_session"] == "2026-12-07"
    assert v["paper_orders_session"] is None and "NOT recorded" in v["paper_orders_note"] and "S9" in v["paper_orders_note"]
    assert not any(ev["event"] == "ORDER" for ev in res["ledger_events"])     # S9 unchanged
    assert doc["actions"] and all(a["execute_at"].startswith("open 2026-12-08 (late run") for a in doc["actions"])
    assert any(n.startswith("LATE_RUN") for n in res["notes"])


def test_late_run_on_a_holiday_week(tmp_path):
    """Data Wed 23 Dec, run Thu 24 Dec 10:00: Fri 25 Dec is an NSE holiday, so the next open is Mon 28 Dec."""
    asof = dt.date(2026, 12, 23)
    now = T("2026-12-24", 10, 0)
    e = env(tmp_path, now=now, asof=asof)
    doc = valid(run(e, now=now, persist=True))
    v = doc["actions_valid_from"]
    assert doc["data_asof"] == "2026-12-23"
    assert (v["reason"], v["planned_session"], v["session_date"]) == ("LATE_RUN", "2026-12-24", "2026-12-28")


def test_weekend_and_after_close_runs(tmp_path):
    # Saturday weekly job on time: actions for Monday's open, no paper orders in weekly mode
    now = T("2026-12-12", 9, 0)
    e = env(tmp_path / "w", now=now, asof=dt.date(2026, 12, 11))
    doc = valid(run(e, now=now, mode="weekly", persist=True))
    v = doc["actions_valid_from"]
    assert (v["reason"], v["session_date"], v["paper_orders_session"]) == ("ON_TIME", "2026-12-14", None)
    assert "weekly" in v["paper_orders_note"]
    # a morning run that GitHub delivers after the close (16:00): next day's open
    e = env(tmp_path / "c")
    doc = valid(run(e, now=T("2026-12-07", 16, 0)))
    assert doc["actions_valid_from"]["reason"] == "LATE_RUN" and doc["actions_valid_from"]["session_date"] == "2026-12-08"


def test_clock_decides_finish_time_and_ledger_deadline(tmp_path):
    """run_daily passes the real clock: a run that starts 09:14 but finishes 09:16 records no order."""
    e = env(tmp_path)
    res = run(e, now=T("2026-12-07", 9, 14), persist=True, clock=lambda: T("2026-12-07", 9, 16))
    doc = valid(res)
    assert doc["actions_valid_from"]["reason"] == "LATE_RUN"
    assert doc["actions_valid_from"]["run_finished_ist"] == "2026-12-07T09:16:00+05:30"
    assert not any(ev["event"] == "ORDER" for ev in res["ledger_events"])


def test_validator_refuses_a_past_open(base):
    _, doc = base
    bad = json.loads(json.dumps(doc))
    bad["actions_valid_from"].update(reason="LATE_RUN", session_date="2026-12-08",
                                     open_ist="2026-12-08T09:15:00+05:30")
    errs = vlj.validate(bad, require_version="2.1")
    assert any("names an open before" in e for e in errs)                     # actions still say 2026-12-07
    bad = json.loads(json.dumps(doc))
    bad["actions_valid_from"]["run_finished_ist"] = "2026-12-07T10:00:00+05:30"   # after the open it names
    assert any("at or after the open" in e for e in vlj.validate(bad, require_version="2.1"))
    bad = json.loads(json.dumps(doc))
    bad["actions_valid_from"]["reason"] = "SOMETIMES"
    assert any("contract" in e for e in vlj.validate(bad, require_version="2.1"))
    old = json.loads(json.dumps(doc))
    del old["actions_valid_from"]                                              # additive: an older 2.1 file passes
    assert not vlj.validate(old, require_version="2.1")


# ---------------------------------------------------------------- 1. quality-list status in latest.json
def test_pipeline_status_names_the_snapshot_and_its_verification(tmp_path):
    now = T("2026-12-09", 7, 30)                                              # after the committed snapshot date
    e = env(tmp_path, now=now, asof=dt.date(2026, 12, 8))
    doc = valid(run(e, now=now, quality_scores=None))                         # real committed snapshot, no store
    q = doc["pipeline_status"]["sources"]["quality_lists"]
    newest = ql.latest_snapshot_dir().name
    assert q["status"] == "ok" and q["snapshot"] == newest and q["location"] == "config" and q["verified_on"] is None
    # the market-data checkout has an index.json verifying the same bytes: verified_on is published
    man = json.loads((ql.latest_snapshot_dir() / "manifest.json").read_text())
    store_ql = Path(e["store"]) / ql.STORE_SUBDIR
    store_ql.mkdir()
    idx = ql._empty_index()
    ql._record(idx, ql.fingerprint(man), f"config/{newest}", T("2026-12-08", 19, 5), "77", "UNCHANGED")
    ql._write_index(store_ql, idx)
    q = valid(run(e, now=now, quality_scores=None))["pipeline_status"]["sources"]["quality_lists"]
    assert q["status"] == "ok" and q["verified_on"] == "2026-12-08" and q["location"] == "config"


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
