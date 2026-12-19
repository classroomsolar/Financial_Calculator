"""G280 (AR-O33, D87): the health record prices Actions minutes against the $12 allowance ONLY for a private repo.
The repo is public since 14 Dec 2026 (D87): standard runners are free there, so the money note (and the ST8-3 75%
hold it could trip) must not appear. The visibility comes from the REST repo endpoint the job already reads with its
own token (`private` / `visibility`); unknown visibility = say so, no money note, no hold. Offline: fake fetch only."""
from __future__ import annotations

import datetime as dt

from ops import health_report as H

IST = H.IST
NOW = dt.datetime(2026, 12, 19, 11, 46, tzinfo=IST)
# the real figure of daily-log health/2026-12-19.json (AR-O33): 4776 minutes, $26.51 of $12
BIG = H.totals_from_runs({"1": {"minutes": 4776, "milli_usd": 26510}}, "2026-12", complete=True)


def _with(vis, **extra):
    return dict(BIG, repo_visibility=vis, **extra)


def _money(notes):
    return [n for n in notes if "$" in n or "allowance" in n or "Actions stop" in n or "over 75%" in n]


# ---------------------------------------------------------------- reading the visibility
def test_visibility_read_from_the_repo_endpoint():
    calls = []

    def api(path):
        calls.append(path)
        return {"full_name": "o/r", "private": False, "visibility": "public"}
    assert H.repo_visibility("o/r", api) == ("public", None)
    assert calls == ["repos/o/r"]
    assert H.repo_visibility("o/r", lambda p: {"private": True, "visibility": "private"}) == ("private", None)
    # only the boolean (older API answer): still read
    assert H.repo_visibility("o/r", lambda p: {"private": False}) == ("public", None)
    assert H.repo_visibility("o/r", lambda p: {"private": True}) == ("private", None)
    # GitHub Enterprise 'internal' is billed like private
    assert H.repo_visibility("o/r", lambda p: {"private": True, "visibility": "internal"}) == ("private", None)


def test_visibility_unknown_on_fault_or_no_field_and_the_token_never_leaks():
    def boom(path):
        raise OSError("HTTP 403 for token sekrit-123")
    vis, why = H.repo_visibility("o/r", boom, token="sekrit-123")
    assert vis == "unknown" and "sekrit-123" not in why and "OSError" in why
    vis, why = H.repo_visibility("o/r", lambda p: {"workflow_runs": []})
    assert vis == "unknown" and why
    vis, why = H.repo_visibility("o/r", lambda p: {"private": "no", "visibility": "odd"})
    assert vis == "unknown"
    assert H.repo_visibility("", lambda p: {"private": False})[0] == "unknown"


def test_block_carries_the_visibility_from_the_same_fetch(tmp_path):
    def api(path):
        if path == "repos/o/r":
            return {"private": False, "visibility": "public"}
        if "/jobs?" in path:
            return {"jobs": []}
        return {"workflow_runs": []}
    b = H.actions_minutes_block(NOW, tmp_path, repo="o/r", token="t", fetch=api)
    assert b["repo_visibility"] == "public" and b["budget_applies"] is False
    b = H.actions_minutes_block(NOW, tmp_path, repo="o/r", token="",)          # no token: not counted, unknown
    assert b["minutes"] is None and b["repo_visibility"] == "unknown" and b["budget_applies"] is False


# ---------------------------------------------------------------- the three notes
def test_public_repo_no_money_note_and_one_free_line():
    """Fails on main: the note says '$26.51 of $12, 220.9% ... Actions stop when it is used up'."""
    notes = H.minutes_notes(_with("public"))
    assert len(notes) == 1
    assert "public repo - standard runners are free (D87)" in notes[0]
    assert "4776 minutes" in notes[0]
    assert _money(notes) == []


def test_private_repo_keeps_todays_note():
    notes = H.minutes_notes(_with("private"))
    assert any("over 90% of the included allowance" in n and "$26.51 of $12" in n and "Actions stop" in n
               for n in notes)


def test_unknown_visibility_says_unknown_and_no_hold():
    notes = H.minutes_notes(_with("unknown", visibility_reason="OSError: HTTP 500"))
    assert len(notes) == 1 and "visibility unknown" in notes[0] and "OSError: HTTP 500" in notes[0]
    assert "no hold" in notes[0] and _money(notes) == []
    # a block without the field (an older caller) is unknown too: never priced
    notes = H.minutes_notes(BIG)
    assert len(notes) == 1 and "visibility unknown" in notes[0] and _money(notes) == []


def test_not_counted_note_unchanged():
    assert H.minutes_notes({"month": "2026-12", "minutes": None, "reason": "no token", "repo_visibility": "public"}) \
        == ["Actions minutes not counted this time: no token"]


def test_summary_line_prices_only_a_private_repo():
    rec = {"ok": True, "operational": 0, "dev_gaps": 0, "expected_session": "2026-12-18", "checked_ist": "x",
           "checks": {}, "problems": [], "notes": []}
    line = [x for x in H.summary(dict(rec, actions_minutes=_with("public", budget_applies=False)))
            if "actions_minutes" in x][0]
    assert "4776 min this month" in line and "public repo - standard runners are free (D87)" in line and "$" not in line
    line = [x for x in H.summary(dict(rec, actions_minutes=_with("unknown", budget_applies=False)))
            if "actions_minutes" in x][0]
    assert "visibility unknown" in line and "$" not in line
    line = [x for x in H.summary(dict(rec, actions_minutes=_with("private", budget_applies=True)))
            if "actions_minutes" in x][0]
    assert "$26.51 of $12" in line


def test_public_record_has_no_money_note_and_is_never_red():
    import frozen_config as frozen
    from ops import schedule_guard as g
    h = frozen.holidays()
    exp, _ = g.expected_session_info(NOW, None, "", h)
    rec = H.build(NOW, expected=exp, holidays=set(h["dates"]), logs=[], runs=[], manifest=None, md_subject=None,
                  latest={}, run_status={}, tags=set(), reader_switch={"last_expected_day": dt.date(2027, 1, 5),
                                                                        "claude_free": False},
                  list_years=h["years"], actions_minutes=_with("public", budget_applies=False))
    assert _money(rec["notes"]) == []
    assert any("public repo - standard runners are free (D87)" in n for n in rec["notes"])
    assert not any(p["check"] == "actions_minutes" for p in rec["problems"])
