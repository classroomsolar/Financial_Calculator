"""AI Studio audit #4 (Audit 0) of 28 Dec 2026, part D (news) and finding A7: one test or more per finding.
All data is SYNTHETIC. The findings of the website (D1 to D5, D7 to D12, D16, D17): website/tests/test_groww.mjs and
playwright_check.py."""
import datetime as dt
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_audit2_findings as t2  # noqa: E402
import test_case_against as tc  # noqa: E402
import test_filings_build as tf  # noqa: E402
import test_gemini_import as tg  # noqa: E402
from decision import redfeed  # noqa: E402
from news import feeds, filings_build as fb, gemini_import as gi, number_checks  # noqa: E402

repo, remote = tg.repo, tf.remote            # fixtures
FEED_DAY = dt.date(2026, 12, 28)
OLD, NEW = "2026-12-30", "2027-01-05"


# ---------------------------------------------------------------- D6: cancelled and moved meetings inside one notice
@pytest.mark.parametrize("text,date,why,off", [
    ("The board meeting rescheduled to 05-Jan-2027 has been cancelled.", None, "MEETING_CANCELLED", [NEW]),
    ("The meeting rescheduled from 30-Dec-2026 to 05-Jan-2027 has been cancelled.", None, "MEETING_CANCELLED", [OLD, NEW]),
    ("Deferred tax liability update: the board meeting will be held on 30-Dec-2026 and is postponed to 05-Jan-2027.", NEW, None, [OLD]),
    ("Board meeting of 30-Dec-2026 is postponed; the record date is changed to 05-Jan-2027.", None, "MEETING_POSTPONED", [OLD]),
    # a new date in its place is a date
    ("The board meeting of 30-Dec-2026 has been cancelled and rescheduled to 05-Jan-2027.", NEW, None, [OLD]),
    ("The board meeting on 30-Dec-2026 is cancelled. The meeting will now be held on 05-Jan-2027.", NEW, None, [OLD]),
    ("The Board Meeting to be held on 30-Dec-2026 has been postponed. The revised date is 05-Jan-2027", NEW, None, [OLD]),
    ("Board meeting postponed to 05-Jan-2027 and hence meeting of 30-Dec-2026 stands cancelled", NEW, None, [OLD]),
    ("Postponement of Board Meeting scheduled for 30-Dec-2026 to Tuesday, 05-Jan-2027", NEW, None, [OLD]),
    ("The board meeting was to be held on 30-Dec-2026. The meeting has been cancelled.", None, "MEETING_CANCELLED", [OLD]),
    ("Cancellation of board meeting|BOARD MEETING DATE: 30-Dec-2026|PURPOSE: Results", None, "MEETING_CANCELLED", [OLD])])
def test_d6_a_cancelled_or_moved_meeting(text, date, why, off):
    assert fb.meeting_date(text, FEED_DAY)[:2] == (date, why)
    assert fb.dates_off(text, FEED_DAY) == off


@pytest.mark.parametrize("text,date", [
    # something else is cancelled, moved or deferred: the results day stays
    ("The board meeting will be held on 30-Dec-2026 and the record date is cancelled", OLD),
    ("The board meeting on 30-Dec-2026 has not been cancelled", OLD),
    ("The board meeting will be held on 30-Dec-2026 to consider deferred tax", OLD),
    ("Board meeting on 30-Dec-2026 and record date for dividend falls on 05-Jan-2027", OLD),
    ("Board meeting postponed to 05-Jan-2027, the earlier notice stands cancelled", NEW),
    ("Meeting on 05-Jan-2027 of the board, and the meeting of the audit committee has been cancelled", NEW),
    ("Board meeting on 05-Jan-2027; the annual general meeting of 30-Dec-2026 is cancelled", NEW),
    ("Board Meeting to be held on 05-Jan-2027 to consider financial statements for the period ended 31-Dec-2026", NEW),
    ("Cancellation of board meeting, now rescheduled to 05-Jan-2027", NEW)])
def test_d6_in_doubt_the_date_stays(text, date):
    assert fb.meeting_date(text, FEED_DAY)[:2] == (date, None)
    assert fb.dates_off(text, FEED_DAY) == []


def test_d6_a_date_that_is_not_surely_the_old_one_is_not_off():
    assert fb.dates_off("Rescheduling of board meeting|BOARD MEETING DATE: 05-Jan-2027", FEED_DAY) == []
    assert fb.dates_off("Board meeting of 30-Dec-2026 is postponed to 05-Jan-2027 or to 07-Jan-2027", FEED_DAY) == []


# ---------------------------------------------------------------- A7: the same across notices and days
def _off(sym, meeting, feed):
    return {"symbol": sym, "company": f"{sym} Limited", "meeting_date": meeting, "link": f"https://nsearchives.nseindia.in/corporate/{sym}_off.pdf",
            "feed_date": feed}


def _file(root, day, events=(), off=None, skipped=()):
    p = tc._events_file(root, day, events, skipped)
    if off is not None:
        d = json.loads(p.read_text(encoding="utf-8"))
        d["events_off"] = off
        p.write_text(json.dumps(d), encoding="utf-8")


def _dates(root):
    ev, info = redfeed.load_events(root, tc.NOW_EV, mode="proof", holidays=tc.H.HOLIDAYS)
    assert info["bad"] == []
    return {s: [e["date"] for e in es] for s, es in ev.items()}


def test_a7_a_later_notice_takes_the_old_date_away(tmp_path):
    _file(tmp_path, "2026-12-02", [tc._ev(s, "2026-12-09", "2026-12-02") for s in ("MOVED", "CALLEDOFF", "OTHER")]
          + [tc._ev("MOVED", "2026-12-09", "2026-12-02", kind="BOARD_MEETING")])
    _file(tmp_path, "2026-12-04", [tc._ev("MOVED", "2026-12-15", "2026-12-04")],
          [_off("MOVED", "2026-12-09", "2026-12-04T17:00:00+05:30"), _off("CALLEDOFF", "2026-12-09", "2026-12-04T17:00:00+05:30"),
           _off("OTHER", "2026-12-10", "2026-12-04T17:00:00+05:30")])
    assert _dates(tmp_path) == {"MOVED": ["2026-12-15"], "OTHER": ["2026-12-09"]}


def test_a7_a_date_named_again_after_that_counts_again(tmp_path):
    _file(tmp_path, "2026-12-02", [tc._ev("ACME", "2026-12-09", "2026-12-02")])
    _file(tmp_path, "2026-12-03", off=[_off("ACME", "2026-12-09", "2026-12-03T17:00:00+05:30")])
    _file(tmp_path, "2026-12-04", [tc._ev("ACME", "2026-12-09", "2026-12-04")])
    assert _dates(tmp_path) == {"ACME": ["2026-12-09"]}


def test_a7_the_same_second_keeps_the_date_and_old_files_stay_readable(tmp_path):
    _file(tmp_path, "2026-12-02", [tc._ev("ACME", "2026-12-09", "2026-12-02")], [_off("ACME", "2026-12-09", "2026-12-02T17:00:00+05:30")])
    _file(tmp_path, "2026-12-03", [tc._ev("OLDFILE", "2026-12-10", "2026-12-03")])
    assert _dates(tmp_path) == {"ACME": ["2026-12-09"], "OLDFILE": ["2026-12-10"]}


def _build(items, **kw):
    doc, rep = fb.build(tf.raw_board(*items), "2026-12-17", resolve=tf.resolve, names=tf.NAMES, now=tf.EVENING, **kw)
    assert rep["rejected"] == [] and fb.check_events(doc) == [] and tf.rf_filings.check_doc(doc) == []
    return doc


BETA = "Synthbeta Limited"
FIRST = tf.bm(BETA, "Board Meeting to be held on 22-Dec-2026 to consider financial results", "16-Dec-2026 17:20:00", 1)
CALLED_OFF = tf.bm(BETA, "The board meeting scheduled on 22-Dec-2026 has been cancelled.", "16-Dec-2026 18:20:00", 2)
AGAIN = tf.bm(BETA, "Board Meeting to be held on 22-Dec-2026 to consider financial results", "16-Dec-2026 19:20:00", 3)


def test_a7_the_file_says_which_date_is_off(tmp_path):
    doc = _build([FIRST, CALLED_OFF])
    assert [(o["symbol"], o["meeting_date"], o["feed_date"]) for o in doc["events_off"]] == [("SYNBETA", "2026-12-22", "2026-12-16T18:20:00+05:30")]
    # a second fetch of the day that no longer sees the notices keeps them
    kept = _build([], old_events=doc["events"], old_skipped=doc["events_skipped"], old_off=doc["events_off"])
    assert kept["events_off"] == doc["events_off"] and kept["events"] == doc["events"]
    # nothing cancelled: the file has the form it always had
    assert "events_off" not in _build([FIRST])


def _loaded(tmp_path, doc):
    p = tmp_path / "2026-12-17" / "filings_2026-12-17.json"
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(doc), encoding="utf-8")
    ev, info = redfeed.load_events(tmp_path, dt.datetime(2026, 12, 17, 10, tzinfo=tf.IST), mode="source", holidays=tf.HOL)
    assert info["bad"] == []
    return [e["date"] for e in ev.get("SYNBETA", []) if e["date"]]


def test_a7_from_the_feed_to_the_list(tmp_path):
    assert _loaded(tmp_path, _build([FIRST])) == ["2026-12-22"]
    assert _loaded(tmp_path, _build([FIRST, CALLED_OFF])) == []
    assert _loaded(tmp_path, _build([FIRST, CALLED_OFF, AGAIN])) == ["2026-12-22"]      # the later notice wins inside one file too


def test_a7_the_runner_keeps_the_dates_that_are_off_over_its_fetches(remote):
    rem, clone = remote
    b = tf.bodies((tf.AUD,))
    b[tf.URL["Board Meetings"]] = tf.rss(FIRST, CALLED_OFF)
    assert tf.run_slot(clone, "evening", tf.EVENING, b)[0] == 0
    assert tf.run_slot(clone, "morning", tf.MORNING, tf.bodies(()))[0] == 0
    doc = json.loads(tf.show(rem, "runner/2026-12-17/filings_2026-12-17.json"))
    assert [o["meeting_date"] for o in doc["events_off"]] == ["2026-12-22"]


@pytest.mark.parametrize("bad", [{}, "x", [1], [{"symbol": "A"}], [_off("ACME", "soon", "2026-12-16T18:20:00+05:30")],
                                 [_off("ACME", "2026-12-22", "2026-12-18T18:20:00+05:30")], [_off("ACME", ["2026-12-22"], "2026-12-16T18:20:00+05:30")]])
def test_a7_a_damaged_list_is_refused_not_a_crash(bad):
    doc = {**_build([FIRST]), "events_off": bad}
    assert fb.check_events(doc)


# ---------------------------------------------------------------- D13: damaged headline files
ITEM = {"source": "x", "title": "A headline", "link": "https://example.com/a", "published_ist": "2026-12-28T10:00:00+05:30", "redflag_type": None}


@pytest.mark.parametrize("field,value", [("title", 123), ("title", ["a"]), ("title", {"a": 1}), ("title", True), ("title", None), ("title", ""),
                                         ("redflag_type", []), ("redflag_type", {}), ("redflag_type", 5), ("redflag_type", "no_such_type")])
def test_d13_a_wrong_type_is_refused_with_its_reason(tmp_path, field, value):
    doc = {"schema_version": feeds.SCHEMA, "kind": feeds.KIND, "status": "ok", "feeds": [], "items": [{**ITEM, field: value}]}
    (tmp_path / "news_feeds_2026-12-28.json").write_text(json.dumps(doc), encoding="utf-8")
    got, err = feeds.load_day(tmp_path, "2026-12-28")
    assert got is None and field in err


def test_d13_a_good_file_still_passes():
    base = {"schema_version": feeds.SCHEMA, "kind": feeds.KIND, "status": "ok", "feeds": []}
    assert feeds.validate_doc({**base, "items": [ITEM, {**ITEM, "redflag_type": "auditor_resignation"}]}) == []


# ---------------------------------------------------------------- D14: number checks
BAR = {"date": "2026-12-24", "low": 95.0, "high": 102.0, "close": 100.0}


@pytest.mark.parametrize("low,high,text,bad", [
    (100.0, 150.0, "CMP Rs 100-150", True), (60.0, 100.0, "CMP Rs 60-100", True), (98.0, 102.0, "CMP Rs 98-102", False),
    (100.0, 150.0, "Rs 100-150", False)])                               # no CMP: a wish price may lie outside the day
def test_d14_both_ends_of_a_printed_price(low, high, text, bad):
    d = {"entry": {"parse": "RANGE", "low": low, "high": high}, "target": t2.ONE(200.0), "stop_loss": t2.ONE(50.0)}
    assert bool(number_checks.check_call({"action": "BUY", "entry_text": text}, d, BAR)) is bad


def test_d14_a_leading_point_is_a_decimal_point():
    n = number_checks._numbers
    assert n("Rs .50") == [0.5] and n("Rs 50") == [50.0]
    assert n("Rs.500") == [500.0] and n("Rs. 24,800.50") == [24800.5] and n("100-150") == [100.0, 150.0] and n("1.2.3") == [1.2, 3.0]


# ---------------------------------------------------------------- D15: publishing when the network fails
class Flaky:
    """git, but the first `n` calls that ask the remote (fetch, ls-remote) get no answer."""
    def __init__(self, n):
        self.n, self.asked = n, 0

    def __call__(self, cmd, **kw):
        if cmd[1] in ("fetch", "ls-remote") and self.asked < self.n:
            self.asked += 1
            return subprocess.CompletedProcess(cmd, 128, "", "fatal: unable to access: Could not resolve host")
        return subprocess.run(cmd, **kw)


@pytest.fixture
def published(tmp_path, repo):
    rem, clone = repo
    out = tg.written(tmp_path)
    assert gi.publish(out, tg.DATE, tg.CFG, repo=clone, sleep=lambda s: None) == 0       # the branch is missing: it is made
    old = tmp_path / "old"
    shutil.copytree(out, old)
    f = old / f"run_report_{tg.DATE}.json"
    f.write_text(json.dumps({**json.loads(f.read_text()), "note_of_the_test": "second import"}), encoding="utf-8")
    return rem, clone, old


def _commits(rem):
    return len(subprocess.run(["git", "log", "--oneline", "news-facts"], cwd=str(rem), capture_output=True, text=True).stdout.splitlines())


def test_d15_one_failed_fetch_is_tried_again(published):
    rem, clone, out = published
    slept = []
    assert gi.publish(out, tg.DATE, tg.CFG, repo=clone, sleep=slept.append, runner=Flaky(2)) == 0
    assert _commits(rem) == 2 and len(slept) == 1


def test_d15_no_answer_at_all_publishes_nothing_and_makes_no_empty_branch(published, capsys):
    rem, clone, out = published
    assert gi.publish(out, tg.DATE, tg.CFG, repo=clone, sleep=lambda s: None, runner=Flaky(999)) == 1
    assert _commits(rem) == 1 and "could not be read" in capsys.readouterr().out
    assert gi.publish(out, tg.DATE, tg.CFG, repo=clone, sleep=lambda s: None) == 0 and _commits(rem) == 2


def test_d15_the_filings_runner_too(remote):
    rem, clone = remote
    assert tf.run_slot(clone, "evening", tf.EVENING, tf.bodies((tf.AUD,)))[0] == 0
    seen = []

    def compose(wt):
        seen.append((wt / "runner" / "state.json").exists())
        return {"runner/state.json": "{}\n"}
    ok, _why = fb.publish_files(compose, allowed={"runner/state.json"}, message="t", repo=clone, runner=Flaky(2), sleep=lambda s: None)
    assert ok and seen == [True]                  # never composed on an empty branch
    assert fb.read_branch(clone, "origin", ["runner/state.json"], Flaky(2), lambda s: None)["runner/state.json"] == "{}\n"
