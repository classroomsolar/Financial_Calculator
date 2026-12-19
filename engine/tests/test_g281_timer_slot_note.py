"""G281 (AR-O34, G085, D128 (4)): a MISSING timer slot's note must not say 'the outside timer did not start it' -
Jay's installed (older) timer script dispatches health_check untitled at 11:46, so that sentence is false. The note
now names the likely cause and the cure. The MISSING state rule itself is unchanged."""
from __future__ import annotations

import datetime as dt

from ops import health_report as H

IST = H.IST
NOW = dt.datetime(2026, 12, 19, 12, 30, tzinfo=IST)          # Saturday: Friday's weekday slots are the latest


def _utc(d, h, m):
    return dt.datetime.combine(d, dt.time(h, m), IST).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_missing_slot_note_names_an_older_script_and_the_re_paste():
    fri = dt.date(2026, 12, 18)
    # the older script's real behaviour: health_check dispatched at 11:46 IST, but without the 'trigger timer' title
    untitled = {"id": 50238617698, "path": ".github/workflows/health_check.yml@refs/heads/main",
                "display_title": "health-check trigger manual slot daily", "created_at": _utc(fri, 11, 46)}
    chk, notes = H.timer_slots_check(NOW, [untitled])
    hc = [r for r in chk["slots"] if r["slot"] == "health_check"][0]
    assert hc["state"] == "MISSING" and chk["state"] == "AMBER"            # the state rule is unchanged
    n = [x for x in notes if x.startswith("timer slot health_check ")]
    assert len(n) == 1
    assert "no run titled '... trigger timer slot daily'" in n[0]
    assert "an older timer script may be installed" in n[0]
    assert "re-paste .github/scripts/outside_timer.gs" in n[0]
    assert "did not start it" not in n[0]                                  # the false sentence is gone (fails on main)
    assert "MarketMind timer" in n[0] and "G085" in n[0]
    assert not any("did not start it" in x for x in notes)


def test_titled_run_in_the_window_still_ok():
    fri = dt.date(2026, 12, 18)
    ok = {"id": 1, "path": ".github/workflows/health_check.yml@refs/heads/main",
          "display_title": "health-check trigger timer slot daily", "created_at": _utc(fri, 11, 46)}
    chk, notes = H.timer_slots_check(NOW, [ok])
    assert [r for r in chk["slots"] if r["slot"] == "health_check"][0]["state"] == "OK"
    assert not any(x.startswith("timer slot health_check ") for x in notes)
