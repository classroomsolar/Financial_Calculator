"""Audit batch 3 (9 Dec 2026), paper ledger: CODE-07 (weekly orders lost after a missed Friday evening run; ledger
written and pushed before latest.json), CODE-08 (tail deletion and re-hash detected by an anchor; atomic append;
a half-written line says what it means), CODE-09 (a dry run never touches a real folder), CODE-14 (a pending TRIM
is not ordered again). SYNTHETIC data only; the ledger is the MODEL portfolio, never Jay's holdings."""
import datetime as dt
import hashlib
import json
import random
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from decision_helpers import HOLIDAYS, IST, NOW, env, run  # noqa: E402

import run_daily  # noqa: E402
import validate_latest_json as vlj  # noqa: E402
from decision import ledger as led  # noqa: E402
from decision import pipeline, rules  # noqa: E402
from test_decision_rules import ASOF, EX, FakeStore, S, ctx, flat, pos, row  # noqa: E402

DAILY = (ENGINE.parent / ".github" / "workflows" / "daily_run.yml").read_text(encoding="utf-8")
FRIDAY = "2026-12-04"
ON = {"ledger_catch_up_after_missed_evening": True}      # model.json value since Jay's decision 19 (10 Dec 2026)


def T(day, hh, mm=0):
    return dt.datetime.fromisoformat(f"{day}T{hh:02d}:{mm:02d}:00").replace(tzinfo=IST)


def valid(res):
    errs = vlj.validate(res["doc"], require_version="2.1")
    assert not errs, errs[:10]
    return res["doc"]


def orders_of(res):
    return [ev for ev in res["ledger_events"] if ev["event"] == "ORDER"]


def persist(e, res):
    """What run_daily does after a PASS: ledger first, then the side files (anchor, ranks ...)."""
    recs = led.Ledger(e["ledger"], allow_synthetic=True).append(res["ledger_events"]) if res["ledger_events"] else []
    for rel, obj in res["side_files"].items():
        p = Path(e["ledger"]) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj), encoding="utf-8")
    return recs


# ---------------------------------------------------------------- CODE-07: the missed Friday evening run
def test_missed_friday_evening_run_is_caught_up_by_the_monday_morning_run(tmp_path):
    """The audit's case I: no evening run on the Friday close. Before: Monday morning showed the BUYs and the rank
    exits but recorded only D22c, and no later run ever recorded them (the next evening run is not a weekly
    check)."""
    e = env(tmp_path, evening_ran=False)
    res = run(e, mode="morning", persist=True, model=ON)                      # Monday 07:30 IST, data = Friday 4 Dec
    doc = valid(res)
    shown = {(a["action"], a["symbol"]) for a in doc["actions"] if a["action"] in ("BUY", "SELL", "TRIM")}
    recorded = {(o["side"], o["symbol"]) for o in orders_of(res)}
    assert recorded == shown and {"BUY", "SELL"} <= {s for s, _ in recorded}
    assert {o["rule"] for o in orders_of(res)} >= {"D21", "D22a"}
    for o in orders_of(res):
        assert o["signal_date"] == FRIDAY and o["recorded_by"] == "morning"
        assert o["execute_date"] == "2026-12-07"                    # 07:30 is before Monday's open: that open
        assert dt.datetime.fromisoformat(o["recorded_ist"]) < dt.datetime.combine(
            dt.date.fromisoformat(o["execute_date"]), dt.time(9, 15), IST)          # never back-dated (S9)
        if o["rule"] == "D22c":
            assert "catch_up" not in o                              # the morning run's own job
        else:
            assert o["catch_up"] == f"no evening run recorded on the {FRIDAY} close (weekly check)"
    mode = doc["pipeline_status"]["sources"]["engine_mode"]
    assert mode["catch_up"] and mode["orders_recorded"] == len(recorded) and mode["weekly_check"] is True
    note = doc["actions_valid_from"]["paper_orders_note"]
    assert "Catch-up: no evening run recorded on this close." in note and len(note) <= 300
    # the run leaves its line in the anchor, and a second morning run records nothing more
    persist(e, res)
    again = run(e, mode="morning", persist=True, model=ON)
    assert orders_of(again) == [] and valid(again)["pipeline_status"]["sources"]["engine_mode"]["catch_up"] is None
    runs = json.loads((Path(e["ledger"]) / led.ANCHOR).read_text())["runs"]
    assert runs[-1] == {"data_asof": FRIDAY, "mode": "morning", "recorded_ist": "2026-12-07T07:30:00+05:30",
                        "orders": len(recorded), "fills": runs[-1]["fills"], "catch_up": True}


def test_catch_up_is_on_by_sirs_decision_and_off_without_the_switch(tmp_path):
    """Jay's decision 19 (10 Dec 2026): model.json ledger_catch_up_after_missed_evening is true. With the
    switch off, S9 as written still holds: the morning run records only red-flag exits even when the Friday
    evening run was missed."""
    cfg = json.loads((ENGINE / "config" / "model.json").read_text(encoding="utf-8"))
    assert cfg["ledger_catch_up_after_missed_evening"] is True
    e = env(tmp_path, evening_ran=False)
    res = run(e, mode="morning", persist=True, model={"ledger_catch_up_after_missed_evening": False})  # switch off
    doc = valid(res)
    assert all(o["rule"] == "D22c" and "catch_up" not in o for o in orders_of(res))
    assert doc["pipeline_status"]["sources"]["engine_mode"]["catch_up"] is None


def test_catch_up_in_market_hours_fills_at_the_next_open_never_today(tmp_path):
    e = env(tmp_path, evening_ran=False)
    res = run(e, now=T("2026-12-07", 10, 35), mode="morning", persist=True, model=ON)
    doc = valid(res)
    assert orders_of(res) and {o["execute_date"] for o in orders_of(res)} == {"2026-12-08"}
    assert doc["actions_valid_from"]["reason"] == "MARKET_HOURS"
    assert doc["actions_valid_from"]["paper_orders_session"] == "2026-12-08"


def test_normal_timeline_morning_run_still_records_only_red_flag_exits(tmp_path):
    """S9 unchanged: the anchor's run list shows the evening run on this close, so nothing is caught up."""
    e = env(tmp_path)                                               # evening_ran=True (default)
    res = run(e, mode="morning", persist=True, model=ON)
    doc = valid(res)
    assert any(a["action"] == "BUY" for a in doc["actions"])        # the list is still shown
    assert all(o["rule"] == "D22c" and "catch_up" not in o for o in orders_of(res))
    assert doc["pipeline_status"]["sources"]["engine_mode"]["catch_up"] is None
    assert "Catch-up" not in doc["actions_valid_from"]["paper_orders_note"]


def test_an_evening_run_that_recorded_orders_is_seen_even_without_an_anchor(tmp_path):
    e = env(tmp_path, evening_ran=False)
    eve = run(e, now=T(FRIDAY, 20, 0), mode="evening", persist=True)
    led.Ledger(e["ledger"]).append(eve["ledger_events"])            # the ledger has the orders; no anchor written
    assert not (Path(e["ledger"]) / led.ANCHOR).exists()
    mor = run(e, mode="morning", persist=True, model=ON)
    assert all(o["rule"] == "D22c" for o in orders_of(mor))
    assert pipeline.missed_evening_run("morning", True, led.Ledger(e["ledger"]), FRIDAY) is None


def test_an_evening_run_that_ordered_nothing_is_not_second_guessed(tmp_path):
    """Friday evening ran (paused: no orders) and left its line in the anchor: Monday morning records no buys."""
    e = env(tmp_path, evening_ran=False)
    eve = run(e, now=T(FRIDAY, 20, 0), mode="evening", persist=True, model={"paused": True})
    assert orders_of(eve) == []
    persist(e, eve)
    assert led.evening_recorded(led.load_anchor(e["ledger"]), FRIDAY)
    mor = run(e, mode="morning", persist=True, model=ON)
    assert all(o["rule"] == "D22c" for o in orders_of(mor))


def test_catch_up_off_the_weekly_check_records_no_buy_and_other_modes_have_none(tmp_path):
    """Since D250 (audit 1, P12-1) a lost evening run of any day is made up for: its sells and trims, never a buy."""
    e = env(tmp_path, now=T("2026-12-03", 7, 30), asof=dt.date(2026, 12, 2), evening_ran=False)
    res = run(e, now=T("2026-12-03", 7, 30), mode="morning", persist=True, model=ON)          # Wednesday close: not weekly
    assert valid(res)["pipeline_status"]["sources"]["engine_mode"]["weekly_check"] is False
    assert {o["side"] for o in orders_of(res)} <= {"SELL", "TRIM"} and {"D22b", "D22c"} <= {o["rule"] for o in orders_of(res)}
    assert all(o["catch_up"] == "no evening run recorded on the 2026-12-02 close" for o in orders_of(res) if o["rule"] != "D22c")
    e2 = env(tmp_path / "w", evening_ran=False)
    wk = run(e2, now=T("2026-12-05", 9, 0), mode="weekly", persist=True)            # Jay: the weekly job records none
    assert wk["ledger_events"] == []
    lg = led.Ledger(e2["ledger"])
    assert pipeline.missed_evening_run("weekly", True, lg, FRIDAY) is None
    assert pipeline.missed_evening_run("evening", True, lg, FRIDAY) is None
    assert pipeline.missed_evening_run("morning", False, lg, FRIDAY) == f"no evening run recorded on the {FRIDAY} close"
    assert pipeline.missed_evening_run("morning", True, None, FRIDAY) is None
    assert pipeline.missed_evening_run("morning", True, lg, FRIDAY)
    assert orders_of(run(e2, mode="morning", persist=False)) == []                   # not persisted: nothing recorded


def test_run_daily_writes_the_ledger_before_latest_json(tmp_path, monkeypatch, capsys):
    """If the ledger cannot be appended, latest.json is not written (it would claim orders that do not exist)."""
    out, ledger = tmp_path / "latest.json", tmp_path / "ledger"
    seen = {}

    real_append = led.Ledger.append

    def spy_append(self, events):
        if self.folder != ledger:                       # the dry run's own SYNTHETIC seed ledger
            return real_append(self, events)
        seen["latest_exists_when_ledger_is_written"] = out.exists()
        raise led.LedgerError("ledger file changed since it was loaded; nothing appended")
    monkeypatch.setattr(led.Ledger, "append", spy_append)
    rc = run_daily.main(["--dry-run", "--now", T(FRIDAY, 20, 0).isoformat(), "--out", str(out), "--ledger",
                         str(ledger), "--mode", "evening"])
    assert rc == 1 and seen == {"latest_exists_when_ledger_is_written": False} and not out.exists()
    assert "RESULT FAIL paper ledger not appended" in capsys.readouterr().out


def test_workflow_pushes_the_ledger_before_it_commits_latest_json():
    i_val = DAILY.index("- name: Validate again before commit")
    i_led = DAILY.index("- name: Push paper ledger (evening, morning, weekly)")
    i_com = DAILY.index("- name: Commit latest.json only")
    assert i_val < i_led < i_com
    blk = DAILY[i_led:i_com]
    assert 'echo "::error::paper-ledger push failed"; exit 1' in blk and "continue-on-error" not in blk
    assert "if: always()" not in blk and "if: always()" not in DAILY[i_com:i_com + 200]     # a failed push stops the run
    # CODE-08: the anchor travels in the commit message
    assert "json.load(open('ledger_anchor.json'))" in blk and "events=%s head_sha=%s" in blk
    assert 'git commit -q -m "paper ledger $MODE $(date -u +%FT%TZ) run $GITHUB_RUN_ID $anchor"' in blk


# ---------------------------------------------------------------- CODE-08: the anchor
EV = [{"event": "ORDER", "order_id": f"2026-12-0{i}:BUY:S{i}", "side": "BUY", "symbol": f"S{i}", "signal_date":
       f"2026-12-0{i}"} for i in range(1, 8)]


def ledger_with_anchor(folder, n=7):
    lg = led.Ledger(folder)
    lg.append(EV[:n])
    (folder / led.ANCHOR).write_text(json.dumps({"schema": 1, **lg.anchor_after([])}))
    return folder / led.FILE


def test_tail_deletion_is_detected(tmp_path):
    f = ledger_with_anchor(tmp_path)
    lines = f.read_bytes().splitlines(keepends=True)
    f.write_bytes(b"".join(lines[:-3]))                             # the audit's H1: loaded as 4 valid events
    with pytest.raises(led.LedgerError, match="has 4 event.*anchor recorded 7.*deleted from the end"):
        led.Ledger(tmp_path)


def test_full_rewrite_with_fresh_hashes_is_detected(tmp_path):
    f = ledger_with_anchor(tmp_path)
    forged = tmp_path / "forged"
    evs = [dict(e) for e in EV]
    evs[2]["symbol"] = "FORGED"
    led.Ledger(forged).append(evs)                                  # a complete, internally valid chain
    f.write_bytes((forged / led.FILE).read_bytes())
    with pytest.raises(led.LedgerError, match="written again"):
        led.Ledger(tmp_path)


def test_anchor_is_a_floor_a_longer_ledger_and_no_anchor_are_fine(tmp_path):
    ledger_with_anchor(tmp_path, n=4)
    lg = led.Ledger(tmp_path)
    assert lg.anchor["events"] == 4 and len(lg.events) == 4
    lg.append(EV[4:])                                               # appended, anchor not yet rewritten (a crash)
    assert len(led.Ledger(tmp_path).events) == 7
    first = tmp_path / "first"
    assert led.Ledger(first).anchor is None and led.Ledger(first).events == []      # first run: accepted
    (first / led.ANCHOR).parent.mkdir(exist_ok=True)
    (first / led.ANCHOR).write_text(json.dumps({"events": 0, "head_sha": ""}))
    assert led.Ledger(first).events == []
    (first / led.ANCHOR).write_text(json.dumps({"events": 1, "head_sha": "x"}))     # anchor says 1, ledger is empty
    with pytest.raises(led.LedgerError, match="deleted from the end"):
        led.Ledger(first)


@pytest.mark.parametrize("text", ["{not json", "[]", '{"events": "7", "head_sha": "x"}', '{"events": 7}',
                                  '{"events": true, "head_sha": "x"}', '{"events": -1, "head_sha": "x"}'])
def test_unreadable_anchor_fails_closed(tmp_path, text):
    ledger_with_anchor(tmp_path)
    (tmp_path / led.ANCHOR).write_text(text)
    with pytest.raises(led.LedgerError, match="ledger_anchor.json unreadable"):
        led.Ledger(tmp_path)


def test_half_written_last_line_says_what_it_means(tmp_path):
    f = ledger_with_anchor(tmp_path)
    f.write_bytes(f.read_bytes() + b'{"seq": 8, "prev": "abc", "event": "ORD')
    with pytest.raises(led.LedgerError) as ei:
        led.Ledger(tmp_path)
    msg = str(ei.value)
    assert "line 8: not JSON" in msg and "LAST line is cut off" in msg
    assert "no model-portfolio actions (sells and trims included)" in msg


def test_engine_status_text_for_a_broken_ledger_says_sells_are_not_checked(tmp_path):
    e = env(tmp_path)
    f = Path(e["ledger"]) / led.FILE
    f.write_bytes(f.read_bytes() + b'{"seq": 99, "prev": "abc", "event": "ORD')
    doc = valid(run(e))
    st = doc["pipeline_status"]["sources"]["paper_ledger"]
    assert st["status"] == "failed" and st["error"].startswith("LEDGER_INVALID: line ")
    assert "cut off" in st["error"] and "sells and trims included" in st["error"]
    assert doc["actions"] == [] and "LEDGER_INVALID" in doc["freshness"]["no_new_buys_reasons"]      # fail closed
    assert not any(w["decision"] == "BUY" for w in doc["watchlist"])


def test_engine_refuses_a_ledger_shortened_since_the_previous_run(tmp_path):
    """End to end: evening run (ledger + anchor written), three lines deleted, next run -> LEDGER_INVALID."""
    e = env(tmp_path)
    eve = run(e, now=T(FRIDAY, 20, 0), mode="evening", persist=True)
    recs = persist(e, eve)
    st = valid(eve)["pipeline_status"]["sources"]["paper_ledger"]
    anchor = json.loads((Path(e["ledger"]) / led.ANCHOR).read_text())
    assert (anchor["events"], anchor["head_sha"]) == (recs[-1]["seq"], recs[-1]["sha"])
    assert st["events"] == anchor["events"] and st["head_sha"] == led.grouped(anchor["head_sha"])
    assert st["anchor"] == "checked" and anchor["written_by"] == "evening" and anchor["data_asof"] == FRIDAY
    assert valid(run(e))["pipeline_status"]["sources"]["paper_ledger"]["status"] == "ok"
    f = Path(e["ledger"]) / led.FILE
    f.write_bytes(b"".join(f.read_bytes().splitlines(keepends=True)[:-3]))
    doc = valid(run(e))
    st = doc["pipeline_status"]["sources"]["paper_ledger"]
    assert st["status"] == "failed" and "deleted from the end" in st["error"] and doc["actions"] == []


def test_append_is_atomic(tmp_path, monkeypatch):
    lg = led.Ledger(tmp_path)
    lg.append(EV[:2])
    before = (tmp_path / led.FILE).read_bytes()
    assert not list(tmp_path.glob("*.tmp"))
    real = led.os.replace

    def crash(src, dst):
        raise OSError("disk full (simulated crash before the swap)")
    monkeypatch.setattr(led.os, "replace", crash)
    with pytest.raises(OSError):
        led.Ledger(tmp_path).append(EV[2:4])
    assert (tmp_path / led.FILE).read_bytes() == before             # the old file, whole: never half a line
    monkeypatch.setattr(led.os, "replace", real)
    lg2 = led.Ledger(tmp_path)
    assert len(lg2.events) == 2
    lg2.append(EV[2:4])
    assert [e["seq"] for e in led.Ledger(tmp_path).events] == [1, 2, 3, 4]
    assert (tmp_path / led.FILE).read_bytes().startswith(before)    # append-only: the old bytes are a prefix


def test_anchor_after_matches_what_append_writes(tmp_path):
    lg = led.Ledger(tmp_path)
    assert lg.anchor_after([]) == {"events": 0, "head_sha": ""}
    want = lg.anchor_after(EV[:3])
    recs = lg.append(EV[:3])
    assert want == {"events": 3, "head_sha": recs[-1]["sha"]} == lg.anchor_after([])


def test_grouped_hash_never_trips_the_public_file_privacy_check():
    """Why the hash is published in groups of 4: a plain hex hash often holds a run of 9+ digits, which the
    validator (rightly) reads as an account number and the whole file fails."""
    rng = random.Random(7)
    plain_fail = 0
    for _ in range(3000):
        h = hashlib.sha256(str(rng.random()).encode()).hexdigest()
        errs = []
        vlj._walk({"head_sha": led.grouped(h)}, "", errs)
        assert errs == [], (h, errs)
        assert led.grouped(h).replace("-", "") == h
        errs = []
        vlj._walk({"head_sha": h}, "", errs)
        plain_fail += bool(errs)
    assert plain_fail > 100                                          # roughly 1 in 4: not a risk to leave to chance
    assert led.grouped("") == ""


# ---------------------------------------------------------------- CODE-09: the dry run is synthetic end to end
def outside_tmp(monkeypatch, tmp_path):
    """Make the pytest folder look like a real folder: the 'system temporary folder' is somewhere else."""
    other = tmp_path / "the_temp_folder"
    other.mkdir()
    monkeypatch.setattr(run_daily.tempfile, "gettempdir", lambda: str(other))


@pytest.mark.parametrize("flag", ["--ledger", "--store", "--news-facts", "--news-feeds"])
def test_dry_run_refuses_a_folder_outside_the_temporary_folder(tmp_path, monkeypatch, capsys, flag):
    real = tmp_path / "real_checkout"
    (real / "ranks").mkdir(parents=True)
    (real / "ranks" / "2026-12-04.json").write_text("{}")
    before = sorted(str(p) for p in real.rglob("*"))
    outside_tmp(monkeypatch, tmp_path)
    out = tmp_path / "the_temp_folder" / "dry.json"
    rc = run_daily.main(["--dry-run", "--mode", "evening", "--now", T(FRIDAY, 20, 0).isoformat(), "--out", str(out),
                         flag, str(real)])
    text = capsys.readouterr().out
    assert rc == 2 and "REFUSED: a dry run (SYNTHETIC data) never reads or writes a real data folder" in text
    assert flag in text and "outside the temporary folder" in text
    assert sorted(str(p) for p in real.rglob("*")) == before and not out.exists()     # nothing written anywhere


def test_dry_run_refuses_a_temp_folder_that_holds_a_ledger_it_did_not_write(tmp_path, capsys):
    real_copy = tmp_path / "ledger_copy"                             # e.g. a copy of the real branch under /tmp
    led.Ledger(real_copy).append(EV[:3])
    before = (real_copy / led.FILE).read_bytes()
    rc = run_daily.main(["--dry-run", "--mode", "evening", "--now", T(FRIDAY, 20, 0).isoformat(), "--out",
                         str(tmp_path / "dry.json"), "--ledger", str(real_copy)])
    assert rc == 2 and "holds a ledger.jsonl that no dry run wrote" in capsys.readouterr().out
    assert (real_copy / led.FILE).read_bytes() == before


def test_dry_run_marks_its_ledger_folder_and_a_real_run_refuses_it(tmp_path):
    """The audit's case G on a folder with only ranks/ (what branch paper-ledger holds today): the dry run may use
    it inside the temporary folder, but marks it, and no real run will ever read those made-up orders."""
    folder = tmp_path / "ledger"
    (folder / "ranks").mkdir(parents=True)
    args = ["--dry-run", "--mode", "evening", "--now", T(FRIDAY, 20, 0).isoformat(), "--out",
            str(tmp_path / "dry.json"), "--ledger", str(folder)]
    assert run_daily.main(args) == 0
    assert (folder / led.SYNTHETIC_MARK).exists() and "SYNTHETIC" in (folder / led.SYNTHETIC_MARK).read_text()
    assert len(led.Ledger(folder, allow_synthetic=True).events) > 0
    assert run_daily.main(args) == 0                                 # a second dry run may use its own folder
    with pytest.raises(led.LedgerError, match="SYNTHETIC dry-run orders"):
        led.Ledger(folder)
    # a REAL engine run (synthetic=False) pointed at that folder: LEDGER_INVALID, nothing read, nothing written
    from decision import synthetic as syn
    from decision_helpers import COSTS, MODEL, RF_CFG
    e = env(tmp_path / "env")
    res = pipeline.run(now=NOW, mode="morning", model=MODEL, holidays=HOLIDAYS, universe_csv=e["universe"],
                       store_dir=e["store"], news_dir=e["news"], ledger_dir=folder,
                       fundamentals_files=e["fundamentals"], costs=COSTS, mf_codes=[], nav_get=None,
                       redflag_cfg=RF_CFG, redflag_http=syn.official_http(NOW), persist=True, synthetic=False,
                       quality_scores=syn.quality_scores([r["symbol"] for r in syn.universe_rows()], NOW.date()))
    st = res["doc"]["pipeline_status"]["sources"]["paper_ledger"]
    assert st["status"] == "failed" and "SYNTHETIC dry-run orders" in st["error"]
    assert res["doc"]["actions"] == [] and res["ledger_events"] == [] and led.ANCHOR not in res["side_files"]


def test_default_dry_run_still_passes_and_touches_no_repo_data(tmp_path, capsys):
    out = tmp_path / "dry.json"
    assert run_daily.main(["--dry-run", "--now", NOW.isoformat(), "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "paper ledger: " in text and "anchor checked" in text and text.strip().splitlines()[-1].startswith("PASS ")
    doc = json.loads(out.read_text())
    st = doc["pipeline_status"]["sources"]["paper_ledger"]
    assert st["status"] == "ok" and st["events"] > 0 and len(st["head_sha"]) == 64 + 15 and st["anchor"] == "checked"
    assert not (run_daily.DATA / "paper-ledger" / led.SYNTHETIC_MARK).exists()


# ---------------------------------------------------------------- CODE-14: a pending TRIM
def trim_ctx(pending, **kw):
    series = {"AAA": flat(50, lambda i, n: 100.0 if i == 0 else 300.0)}          # 50k -> 150k of a 1,000k model = 15%
    state = {"cash": 850_000.0, "positions": {"AAA": pos(50)}, "pending": pending}
    return ctx(ps=FakeStore(series), rows={"AAA": row("AAA", 5)}, state=state, weekly=False, **kw)


def test_a_pending_trim_is_not_ordered_again():
    acts, orders = rules.decide(trim_ctx([]))
    assert [(o["side"], o["rule"]) for o in orders] == [("TRIM", "D22d")]        # no trim pending: ordered once
    waiting = [{"event": "ORDER", "order_id": led.order_id(S[-2], "TRIM", "AAA"), "side": "TRIM", "symbol": "AAA",
                "rule": "D22d", "signal_date": S[-2], "execute_date": ASOF, "fraction": 0.6}]
    acts, orders = rules.decide(trim_ctx(waiting))
    assert orders == [] and not any(a["action"] == "TRIM" for a in acts)         # before: a second TRIM, new order id


def test_a_pending_trim_never_hides_a_sell():
    waiting = [{"event": "ORDER", "order_id": led.order_id(S[-2], "TRIM", "AAA"), "side": "TRIM", "symbol": "AAA",
                "rule": "D22d", "signal_date": S[-2], "execute_date": ASOF, "fraction": 0.6}]
    flag = {"AAA": [{"type": "auditor_resignation", "level": "CONFIRMED", "evidence": []}]}
    acts, orders = rules.decide(trim_ctx(waiting, flags=flag))
    assert [(o["side"], o["rule"]) for o in orders] == [("SELL", "D22c")]
    suspected = {"AAA": [{"type": "auditor_resignation", "level": "SUSPECTED", "evidence": []}]}
    acts, orders = rules.decide(trim_ctx(waiting, flags=suspected))
    assert orders == [] and [(a["action"], a["rule"]) for a in acts] == [("WATCH", "D20")]   # falls through to D20
    assert EX and ASOF


def test_rerun_note_says_already_recorded(tmp_path):
    """G038 (B2-4): a second evening run on the same close decides the same orders; they are already in the ledger,
    so the note says so (it said "no rule fired", which was untrue) and names the run that recorded them."""
    e = env(tmp_path, evening_ran=False)
    first = run(e, now=T(FRIDAY, 20, 0), mode="evening", persist=True)
    assert orders_of(first)
    persist(e, first)
    again = run(e, now=T(FRIDAY, 20, 30), mode="evening", persist=True)
    doc = valid(again)
    assert orders_of(again) == []
    note = doc["actions_valid_from"]["paper_orders_note"]
    assert "already recorded" in note and "evening run" in note and "20:00" in note and "no rule fired" not in note
    assert len(note) <= 300
    # lock-in: a close where no order was decided keeps the old wording
    quiet = run(e, now=T(FRIDAY, 20, 30), mode="evening", persist=True, model={"paused": True})
    assert "no rule fired" in valid(quiet)["actions_valid_from"]["paper_orders_note"]


# ---------------------------------------------------------------- MB-3: G063 out-of-date fills, G156 demerger exits
def test_out_of_date_fill_counted(tmp_path):
    """G063 (AUD-B-08): an exit booked at an out-of-date cost constant (cost_status OUT_OF_DATE) is counted - count +
    last date - in pipeline_status.sources.paper_ledger.out_of_date_fills and in performance.paper_clock (main: the
    marker was written and nothing read it)."""
    evs = [{"event": "FILL", "symbol": "A", "side": "SELL", "date": "2026-11-20", "cost_status": "OUT_OF_DATE"},
           {"event": "FILL", "symbol": "B", "side": "TRIM", "date": "2026-11-27", "cost_status": "OUT_OF_DATE"},
           {"event": "FILL", "symbol": "C", "side": "SELL", "date": "2026-12-01"}]
    assert led.out_of_date_fills(evs) == {"count": 2, "last_date": "2026-11-27"}
    assert led.out_of_date_fills([]) == {"count": 0, "last_date": None}
    e = env(tmp_path)
    L = led.Ledger(e["ledger"], allow_synthetic=True)
    held = led.replay(L.events, 1_000_000.0)["positions"]
    sym = sorted(held)[0] if held else "SYNX"
    L.append([{"event": "FILL", "order_id": "2026-12-02:SELL:" + sym, "symbol": sym, "side": "TRIM",
               "date": "2026-12-03", "raw_open": 100.0, "adj_open": 100.0, "value_inr": 1.0, "cost_inr": 0.0,
               "fraction": 0.0, "cost_status": "OUT_OF_DATE", "cost_note": "test"}])
    doc = valid(run(e, mode="morning"))
    st = doc["pipeline_status"]["sources"]["paper_ledger"]
    assert st["out_of_date_fills"] == {"count": 1, "last_date": "2026-12-03"}


def _dem_fill_case(flag):
    from test_b4_paper_clock import _DemStore, DEM_DAYS, DEM_EX
    aaa = [(d, 100.0 if d < DEM_EX else 40.0, 100.0 if d < DEM_EX else 40.0) for d in DEM_DAYS]   # false fall
    ps = _DemStore({"AAA": aaa}, {"AAA": [f"{flag} {DEM_EX}"]})
    events = [{"event": "ORDER", "order_id": "b", "side": "BUY", "symbol": "AAA", "execute_date": "2026-12-07",
               "signal_date": "2026-12-04", "value_inr": 100_000.0, "seq": 1},
              {"event": "FILL", "order_id": "b", "symbol": "AAA", "side": "BUY", "date": "2026-12-07",
               "raw_open": 100.0, "adj_open": 100.0, "value_inr": 100_000.0, "cost_inr": 0.0, "fraction": 1.0,
               "seq": 2},
              {"event": "ORDER", "order_id": "s", "side": "SELL", "symbol": "AAA", "rule": "D22c",
               "execute_date": "2026-12-14", "signal_date": "2026-12-11", "fraction": 1.0, "seq": 3}]
    from test_decision_rules import COSTS
    return rules.process_fills(events, ps, "2026-12-14", HOLIDAYS, start_value=1_000_000.0, liq_rank={},
                               costs=COSTS)


def test_sell_fill_across_unadjusted_demerger_not_a_false_loss():
    """G156 (AR-D29): a SELL fill (here a D22c red-flag exit) of a holding still gated by an unadjusted demerger is
    valued on the pre-ex basis (its last close before the ex-date, the same value rules.nav gives it, G126) and marked
    ESTIMATED_DEMERGER <ex-date>; main books 40,000 for a 100,000 holding - a false realised loss of 60%."""
    from test_b4_paper_clock import DEM_EX
    fill = next(f for f in _dem_fill_case("DEMERGER_UNADJUSTED") if f["event"] == "FILL")
    assert fill["value_inr"] == pytest.approx(100_000.0)
    assert fill["value_status"] == f"ESTIMATED_DEMERGER {DEM_EX}" and "G156" in fill["value_note"]
    assert fill["adj_open"] == pytest.approx(40.0)                 # the observed open is still recorded
    assert led.estimated_fills([fill]) == {"count": 1, "last_date": "2026-12-14", "symbols": ["AAA"]}
    exact = next(f for f in _dem_fill_case("DEMERGER_ADJUSTED") if f["event"] == "FILL")
    assert exact["value_inr"] == pytest.approx(40_000.0) and "value_status" not in exact   # reviewed row: exact


# ---------------------------------------------------------------- 01-2 (audit 22 Dec 2026): a second evening run on one close
def _slots(events, start=1_000_000.0):
    """(positions not leaving + pending BUYs, the same per sector) of the ledger events."""
    st = led.replay(events, start)
    leaving = {o["symbol"] for o in st["pending"] if o["side"] == "SELL"}
    secs = [p["sector"] for s, p in st["positions"].items() if s not in leaving]
    secs += [o["sector"] for o in st["pending"] if o["side"] == "BUY"]
    return len(secs), {x: secs.count(x) for x in secs}


class _MemLedger:
    def __init__(self):
        self.events, self.anchor = [], None

    def has_order(self, oid):
        return any(e["event"] == "ORDER" and e["order_id"] == oid for e in self.events)


def _evening(lg, order, sector, flags=None, skipped=None):
    rows = {s: row(s, i, sector=sector(s)) for i, s in enumerate(order, 1)}
    state = led.replay([e for e in lg.events if e.get("signal_date") != ASOF], 1_000_000.0)
    _, orders = rules.decide(ctx(rows=rows, flags=flags or {}, state=state))
    new = pipeline.orders_to_record("evening", orders, lg, T(ASOF, 19, 49), HOLIDAYS, skipped=skipped)
    lg.events += new
    return [o["symbol"] for o in new]


def test_second_evening_run_with_changed_ranks_never_overfills_the_model():
    names = [f"P{i:02d}" for i in range(1, 31)]

    def sector(s):
        return "IT" if s in ("P01", "P02", "P03", "P04", "P05", "P21") else "S" + s
    lg = _MemLedger()
    assert _evening(lg, names, sector) == names[:20]
    swapped = names[:]
    swapped[0], swapped[20], swapped[1], swapped[21] = swapped[20], swapped[0], swapped[21], swapped[1]
    skipped = []
    assert _evening(lg, swapped, sector, skipped=skipped) == [] and [o["symbol"] for o in skipped] == ["P21", "P22"]
    n, by_sector = _slots(lg.events)
    assert n == 20 and max(by_sector.values()) == 5


def test_second_evening_run_may_still_fill_a_free_slot_inside_the_sector_cap():
    """The first run bought 18 (two names were blocked by a flag that is gone in the second run): two slots are free, but
    IT is full, so only the other one is recorded."""
    names = [f"P{i:02d}" for i in range(1, 21)]
    it = {"P01", "P02", "P03", "P04", "P05"}
    lg = _MemLedger()
    flag = [{"type": "guidance_cut", "level": "SUSPECTED", "evidence": []}]
    assert len(_evening(lg, names, lambda s: "IT" if s in it else "S" + s, flags={"P19": flag, "P20": flag})) == 18
    assert _evening(lg, names, lambda s: "IT" if s in it | {"P19"} else "S" + s) == ["P20"]
    n, by_sector = _slots(lg.events)
    assert n == 19 and by_sector["IT"] == 5


def test_second_evening_run_in_the_pipeline_keeps_the_20_slots_and_says_so(tmp_path):
    from decision import synthetic
    e = env(tmp_path, evening_ran=False)
    first = run(e, now=T(FRIDAY, 20, 0), mode="evening", persist=True)
    persist(e, first)
    q = synthetic.quality_scores([r["symbol"] for r in synthetic.universe_rows()], dt.date(2026, 12, 4))
    top = {o["symbol"] for o in orders_of(first) if o["side"] == "BUY"}
    q = {s: ({**v, "score": 0.0} if s in top else {**v, "score": 1.0}) if v.get("score") is not None else v
         for s, v in q.items()}
    again = run(e, now=T(FRIDAY, 20, 30), mode="evening", persist=True, quality_scores=q)
    doc = valid(again)
    listed = {a["symbol"] for a in doc["actions"] if a["action"] == "BUY"}
    assert listed - top                                                   # the ranks did change: new names on the list
    n, by_sector = _slots(led.Ledger(e["ledger"], allow_synthetic=True).events + again["ledger_events"])
    assert n <= 20 and max(by_sector.values()) <= 5
    assert any(x.startswith("RERUN_BUY_NOT_RECORDED") for x in again["notes"])
    note = doc["actions_valid_from"]["paper_orders_note"]
    assert "not recorded" in note and "no rule fired" not in note and len(note) <= 300


# ---------------------------------------------------------------- 01-3 (audit 22 Dec 2026): the weekly check of a late store
def _check(state):
    from ops import store_verify
    subject = "market data VERIFIED-OK run 1" if state == "VERIFIED" else "market data VERIFY-FAILED exit 4 run 1"
    return store_verify.engine_view({"state": state, "head_subject": subject, "used_subject": subject,
                                     "reason": "test"})


def test_a_weekend_evening_run_on_the_friday_close_records_the_weekly_orders_for_monday(tmp_path):
    """The Friday price job failed and is repaired on Sunday: that evening run is on Friday's close, so it does the weekly
    check, with its real recording time and Monday's open."""
    e = env(tmp_path, evening_ran=False)
    res = run(e, now=T("2026-12-06", 19, 40), mode="evening", persist=True)
    valid(res)
    assert {"D21", "D22a"} <= {o["rule"] for o in orders_of(res)}
    assert {(o["signal_date"], o["execute_date"], o["recorded_ist"][:10]) for o in orders_of(res)} == \
        {(FRIDAY, "2026-12-07", "2026-12-06")}


def test_catch_up_waits_for_a_verified_store(tmp_path):
    """A morning run on an UNVERIFIED Friday store recorded its exits as the catch-up (without BUYs: no new buys on such a
    store), and the verified store that came later found 'orders on this close' and recorded nothing more: the week's
    BUYs were lost. Now the unverified run records only red-flag exits, and the verified one catches up."""
    e = env(tmp_path, evening_ran=False)
    bad = run(e, now=T("2026-12-07", 7, 10), mode="morning", persist=True, model=ON, store_check=_check("NOT_VERIFIED"))
    assert {o["rule"] for o in orders_of(bad)} == {"D22c"}                    # SYNFLAG's red-flag exit: a morning rule
    persist(e, bad)
    good = run(e, now=T("2026-12-07", 7, 40), mode="morning", persist=True, model=ON, store_check=_check("VERIFIED"))
    valid(good)
    assert {"D21", "D22a"} <= {o["rule"] for o in orders_of(good)}
    assert all(o["catch_up"] and o["execute_date"] == "2026-12-07" for o in orders_of(good))
    persist(e, good)
    assert orders_of(run(e, now=T("2026-12-07", 8, 0), mode="morning", persist=True, model=ON,
                         store_check=_check("VERIFIED"))) == []


def test_catch_up_when_the_week_ended_a_day_early(tmp_path):
    """A Friday holiday announced late: Thursday's evening run did not know its close ended the week, so its line in the
    run list says weekly_check false and it does not stand for the weekly check."""
    lg = _MemLedger()
    lg.anchor = {"runs": [{"data_asof": FRIDAY, "mode": "evening", "weekly_check": False}]}
    lg.events = [{"event": "ORDER", "order_id": f"{FRIDAY}:SELL:AAA", "side": "SELL", "symbol": "AAA", "rule": "D22b",
                  "signal_date": FRIDAY, "recorded_by": "evening"}]
    assert "weekly check" in pipeline.missed_evening_run("morning", True, lg, FRIDAY)
    lg.anchor["runs"].append({"data_asof": FRIDAY, "mode": "evening"})        # an evening run that did the weekly check
    assert pipeline.missed_evening_run("morning", True, lg, FRIDAY) is None
    # the evening run writes the mark on a midweek close only
    e = env(tmp_path, now=T("2026-12-02", 20, 0), asof=dt.date(2026, 12, 2), evening_ran=False)
    mid = run(e, now=T("2026-12-02", 20, 0), mode="evening", persist=True)
    assert mid["side_files"][led.ANCHOR]["runs"][-1]["weekly_check"] is False


def test_another_close_never_stands_in_for_the_weekly_check(tmp_path):
    """D40 / S5 (Jay's rule): the weekly check belongs to the week's last close. A Monday evening run after a lost Friday
    records no BUY and no rank exit (whether it should is Jay's decision)."""
    now = T("2026-12-07", 19, 30)
    e = env(tmp_path, now=now, asof=dt.date(2026, 12, 7), evening_ran=False)
    res = run(e, now=now, mode="evening", persist=True, model=ON)
    assert not {"D21", "D22a"} & {o["rule"] for o in orders_of(res)}
