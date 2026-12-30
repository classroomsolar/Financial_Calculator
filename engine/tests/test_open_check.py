"""The price check after the open (audit 1, P2-6; D244): a list from before 09:15 IST gets its live prices at `open_check` of
day_times.json, by the rule of the morning run; nothing else of it changes. SYNTHETIC lists and quotes, no network."""
from __future__ import annotations

import copy
import datetime as dt
import json
import re

import pytest

import decision_helpers as H
import run_daily
import validate_latest_json as V
from decision import live_quotes
from decision import todays_list as tl
from ops import day_times, open_check as oc

EARLY = dt.datetime(2026, 12, 7, 8, 40, tzinfo=H.IST)            # Monday, a weekly-check morning list from before the open
OPEN = dt.datetime(2026, 12, 7, 9, 20, 30, tzinfo=H.IST)
WF = (H.ENGINE.parent / ".github" / "workflows" / "open_check.yml").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def early(tmp_path_factory):
    doc = H.run(H.env(tmp_path_factory.mktemp("open"), now=EARLY), now=EARLY, mode="morning")["doc"]
    run_daily.check_prices(doc, EARLY.isoformat(timespec="seconds"))       # as the morning run does it
    doc.pop("synthetic", None)
    assert doc["todays_list"]["valid_reason"] == "PRE_OPEN" and len(doc["todays_list"]["buy"]) >= 3
    return doc


def close_of(doc):
    return {r["symbol"]: r["close"] for r in doc["todays_list"]["buy"] + doc["todays_list"]["watch"]}


def quotes(doc, moves=None, ts="2026-12-07 09:19:40"):
    return {s: {"ltp": round(c * (1 + (moves or {}).get(s, 0.4) / 100), 2), "prev_close_quote": c, "quote_ts": ts,
                "upper_band": None, "series": "EQ", "error": None, "tool": "cm_get_equity_stocks"}
            for s, c in close_of(doc).items()}


def source(monkeypatch, q):
    monkeypatch.setattr(live_quotes, "fetch_bulk", lambda syms, cfg: {"quotes": {s: q[s] for s in syms if s in q}, "missing": {},
                                                                      "calls": 1, "error": None})
    monkeypatch.setattr(live_quotes, "fetch", lambda syms, cfg: {})


def test_the_morning_run_leaves_the_prices_open(early):
    assert early["todays_list"]["live_guard"]["status"] == "NOT_APPLICABLE" and early["live_prices"]["prices"] == {}
    assert oc.needed(early, EARLY)[0] and oc.needed(early, OPEN)[0]
    assert oc.wait_seconds(EARLY) == 40 * 60 and oc.wait_seconds(OPEN) == 0


def test_a_buy_that_moved_too_far_goes_under_watch_and_nothing_else_changes(early, monkeypatch):
    up, down = [r["symbol"] for r in early["todays_list"]["buy"][:2]]
    source(monkeypatch, quotes(early, {up: 4.0, down: -6.0}))
    new = oc.check(early, lambda: OPEN)
    t, old = new["todays_list"], early["todays_list"]
    moved = {r["symbol"] for r in t["watch"] if r["blocked_by"] == [tl.PRICE_MOVED_CODE]}
    assert moved == {up, down} and t["live_guard"]["status"] == "CHECKED"
    assert [r["symbol"] for r in t["buy"]] == [r["symbol"] for r in old["buy"] if r["symbol"] not in moved]
    assert t["valid_reason"] == "PRE_OPEN" and t["published_ist"] == old["published_ist"] and t["list_hash"] != old["list_hash"]
    assert new["live_prices"]["prices"][up]["ltp"] and new["generated_at_ist"] == early["generated_at_ist"]
    same = [k for k in early if k not in ("todays_list", "live_prices", "pipeline_status")]
    assert all(new[k] == early[k] for k in same)
    assert not [e for e in V.validate({**new, "synthetic": True}, require_version="2.1")]
    assert not oc.needed(new, OPEN)[0]                              # done once
    assert early["todays_list"]["live_guard"]["status"] == "NOT_APPLICABLE"      # the old document is not touched


def test_no_price_is_asked_again_and_then_said(early, monkeypatch):
    calls, naps = [], []
    monkeypatch.setattr(live_quotes, "fetch_bulk", lambda syms, cfg: calls.append(1) or {"quotes": {}, "missing": {}, "calls": 1,
                                                                                         "error": "not reachable"})
    monkeypatch.setattr(live_quotes, "fetch", lambda syms, cfg: {s: {"error": "down"} for s in syms})
    new = oc.check(early, lambda: OPEN, sleep=naps.append)
    assert len(calls) == oc.TRIES and naps == [oc.PAUSE_S] * (oc.TRIES - 1)
    assert new["todays_list"]["live_guard"]["status"] == "NOT_CHECKED"
    assert [r["symbol"] for r in new["todays_list"]["buy"]] == [r["symbol"] for r in early["todays_list"]["buy"]]
    assert not V.validate({**new, "synthetic": True}, require_version="2.1")


def test_the_validator_refuses_live_prices_from_before_the_open_or_another_day(early, monkeypatch):
    source(monkeypatch, quotes(early))
    good = oc.check(early, lambda: OPEN)
    for when in ("2026-12-07T09:10:00+05:30", "2026-12-07T15:31:00+05:30", "2026-12-08T09:20:00+05:30"):
        assert not tl.prices_checkable(good["todays_list"], when)
        bad = copy.deepcopy({**good, "synthetic": True})
        bad["todays_list"]["live_guard"]["checked_ist"] = bad["live_prices"]["checked_ist"] = when
        errors = V.validate(bad, require_version="2.1")
        assert any("live_guard: live quotes on a list published PRE_OPEN" in e for e in errors), when
        assert any(e.startswith("FAIL live_prices: live prices on a morning list") for e in errors), when


@pytest.mark.parametrize("change, now, why", [
    ({"built_by_mode": "evening"}, OPEN, "not this morning's"), ({"valid_from": "2026-12-08"}, OPEN, "not this morning's"),
    ({"valid_reason": "MARKET_HOURS"}, OPEN, "its own prices"), ({}, OPEN.replace(hour=15, minute=31), "closed")])
def test_other_lists_are_left_alone(early, change, now, why):
    doc = {**early, "todays_list": {**early["todays_list"], **change}}
    todo, reason = oc.needed(doc, now)
    assert not todo and why in reason
    assert not oc.needed({**early, "sample": True}, OPEN)[0] and not oc.needed({}, OPEN)[0]


def test_the_command_writes_only_a_good_list(early, tmp_path, monkeypatch, capsys):
    f = tmp_path / "latest.json"
    f.write_text(json.dumps(early))
    before = f.read_bytes()
    source(monkeypatch, quotes(early))
    assert oc.main(["wait", "--file", str(f), "--now", EARLY.isoformat()]) == 0
    assert capsys.readouterr().out.startswith("todo=true\nseconds=2400\n")
    assert oc.main(["run", "--file", str(f), "--now", EARLY.isoformat()]) == 1 and f.read_bytes() == before      # too early
    monkeypatch.setattr(run_daily, "publish_gate", lambda doc: (["FAIL x"], []))
    assert oc.main(["run", "--file", str(f), "--now", OPEN.isoformat(), "--store", str(tmp_path / "no")]) == 1
    assert f.read_bytes() == before
    monkeypatch.setattr(run_daily, "publish_gate", lambda doc: ([], []))
    assert oc.main(["run", "--file", str(f), "--now", OPEN.isoformat(), "--store", str(tmp_path / "no")]) == 0
    assert "changed=true" in capsys.readouterr().out
    assert json.loads(f.read_text())["todays_list"]["live_guard"]["status"] == "CHECKED"
    assert oc.main(["run", "--file", str(f), "--now", OPEN.isoformat()]) == 0
    assert "changed=false" in capsys.readouterr().out


def test_the_job_starts_from_every_morning_run_and_only_on_the_newest_main():
    assert "workflows: [daily-run]" in WF and "'mode morning'" in WF and "refs/heads/main" in WF
    assert "git fetch -q origin main && git checkout -q --detach FETCH_HEAD" in WF and "--force" not in WF and "push -f" not in WF
    assert re.search(r"cancel-in-progress: true", WF) and "website/data/latest\\.json$" in WF
    longest = (day_times.T["open_check"].hour * 60 + day_times.T["open_check"].minute) - (
        day_times.T["morning_from"].hour * 60 + day_times.T["morning_from"].minute)
    assert longest + 15 <= int(re.search(r"timeout-minutes: (\d+)", WF).group(1))
    for name in ("early", "old"):
        assert dt.time(9, 15) < day_times.load(name=name)["open_check"] < dt.time(9, 30)
