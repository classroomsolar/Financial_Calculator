"""Batch B3, step H: the daily health check (free, runs on GitHub without Claude).

.github/workflows/health_check.yml runs this after every completed market-data and daily-run workflow (and by hand).
It reads ONLY copies the workflow fetched read-only: the daily-log branch (run logs), the head commit subject and
manifest.json of branch market-data, news-facts runs.log, filings-facts runs.log (AUD-A-07), main's website/data/latest.json and run_status.json, and
the list of `ledger-*` tags. It writes ONE record per trigger, appended to health/<IST date>.json on the daily-log
branch (never main; a log branch never deploys). Nothing personal is read or written.

Each check has a state: OK, PENDING (not due yet), NOT_A_SESSION, UNCONFIRMED_SESSION (AUD-B-05: a weekday of a year
the holiday list does not cover, so maybe an unlisted holiday - a note), or a problem. Every problem is classed:
  DEV_GAP      a feature that is not built or not live yet (e.g. NSE filings MISSING on a day no filings route is
               expected, nse_filings_feeds.json route_expected, NF-1 G012) - shown, never red;
  OPERATIONAL  something that should have worked and did not (market data not published, a run failed or did not
               run, no ledger tag, an expired constant, the reader did not run) - the job goes red, so GitHub
               e-mails Jay.
The NSE holiday list is never OPERATIONAL (B4-7): a past year's list is history; the current year's list missing
(HOLIDAY_LIST_MISSING_<year>) is a note.
Claude-free mode (B4-8, D37): after news_reader.json reader_expected.last_expected_day (9999-12-31 = no end since GR-4), or with
claude_free true, a missing/FAILED/NO_PAPERS reader run is a note (state CLAUDE_FREE), never OPERATIONAL.
Due times are judgement (PROJECT_MASTER 10.15, B3-8): a check is a problem only after its due time.

OH-2 (G008, G085, G089):
  slot reader_1030  the outside timer's readerAlert (a one-off trigger at `reader_alert`, weekdays) runs ONLY the
                    newspaper check: no line for today in news-facts runs.log (from either reader: the Claude 09:30
                    task, or the Gemini reader after GR-4) or a FAILED line = OPERATIONAL (D64 item 7); NO_PAPERS = note.
  timer_slots       (--timer-slots) every outside-timer slot's latest closed window must hold a run titled
                    "... trigger timer" of its workflow (Actions API, actions: read); a missing one is a note, never red
                    (G281: the note says an older timer script may be installed and asks for the re-paste).
  minutes           (G092 / G280) month-to-date Actions minutes; priced against the $12 allowance only for a PRIVATE
                    repo (visibility from the REST repo endpoint); public (D87) = one 'free' line, unknown = no hold.
  strategy_streaks  (G153 health part) AMBER on any AMBER/RED algo.streak_alarms row in latest.json; watch only.
  review            every NEW OPERATIONAL problem opens one issue in review/issues.jsonl (in the --append-to folder =
                    the daily-log clone); Claude closes it with investigate / fix / verify (close-issue below); open
                    issues older than 1 day are a note in every record (D53: no scheduled task).

CLI:
  python engine/ops/health_report.py --daily-log DIR --news-facts-runs FILE --filings-runs FILE --md-manifest FILE --md-subject FILE
      --latest FILE --run-status FILE --tags FILE [--now ISO] [--trigger TEXT] [--reader-config FILE]
      [--filings-config FILE] [--slot daily|reader_1030] [--timer-slots] [--run-id ID] --append-to FOLDER
  python engine/ops/health_report.py close-issue --root DAILY_LOG_CLONE --id ID --investigate TEXT --fix "PR #N"|SHA
      --verify "run <run id> ..." [--now ISO]
  exit 1 = an OPERATIONAL problem that Jay has not been told about today, 0 = none, or only ones he has (08-7: the record
  and its HEALTH line stay RED while a problem is open), 2 = bad arguments. The record is written either way.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import sys
import urllib.error
import urllib.request
from decimal import Decimal
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from ops.day_times import T, plus  # noqa: E402 - one switch for the morning's times (D215)
from ops import open_check  # noqa: E402

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SCHEMA = "health 1"
# Due times (IST; B3-8), from website/data/day_times.json (D215, one switch). The store and the evening run of session
# S are due when the next morning's list may start (runs have finished as late as 03:27 IST after GitHub cron delays);
# the newspaper facts when the timer looks for them (G008, D64 item 7: slot reader_1030, which keeps its old name), the
# morning list at list_due of a session day. GitHub's own fallback crons can arrive until 15:30 IST (08-1): a list they
# build after list_due is good, and the record says that it was late.
STORE_DUE = T["morning_from"]
READER_DUE = READER_ALERT_DUE = T["reader_alert"]
MORNING_DUE = T["list_due"]
FINAL_DUE = T["final_list"]     # D236: a second morning list (papers read by last_reading) is on time until now
SLOTS = ("daily", "reader_1030")
# NSE filings facts (NF-1 G012): the reader reached nsearchives on 10-12 Dec 2026 and a GitHub runner got HTTP 200 on
# all six feeds on 11 and 12 Dec 2026. Whether a filings fault is red is read from the dated block route_expected of
# nse_filings_feeds.json (Claude filings step until 2026-12-23; the GitHub runner from 2026-12-24). Outside every
# route it is a DEV_GAP note. A missing or unreadable block fails safe: filings stay expected.
FILINGS_ROUTE_FILE = ENGINE / "config" / "nse_filings_feeds.json"
READER_OK = ("READ", "OK", "PARTIAL")
READER_NOTE_ONLY = ("NO_PAPERS",)           # Jay uploaded no paper: a note, not a fault of the system
# B4-8 / D37: the paid Claude plan ends 6 Jan 2027 and the reader task is then disabled. The dated switch lives in
# news_reader.json "reader_expected"; after its last_expected_day (or with claude_free true) a missing reader run is a
# note, never OPERATIONAL. A missing or unreadable switch fails safe: the reader stays expected.
READER_SWITCH_FILE = ENGINE / "config" / "news_reader.json"

# Audit 1 (P8-3): the market brake is a rule that worked, and the pause is Jay's own switch; every other code that closes Buy is a fault.
BUY_RULE, BUY_PAUSE = "REGIME_RISK_OFF", "PAUSED"
BUY_PRICE_FAULTS = {"STALE_DATA", "STORE_INCOMPLETE", "STORE_NOT_VERIFIED"}      # one problem with check market_data, not two
PAPERS_FOR_THE_MORNING_UNTIL = dt.time(13, 30)      # = news.gemini_import.MORNING_UNTIL: later facts start no morning run
LIST_COUNTS_UNTIL = dt.time(15, 30)                 # after the close nobody buys from the morning list any more
PAPERS_LIST_MINUTES = 30                            # from the facts to the list that holds them, the queue included

_LOG_HEAD = re.compile(r"^daily-run (\w+) \| mode (\w+)")
_LOG_AT = re.compile(r"\| (\d{4}-\d{2}-\d{2}T[\d:]+Z)$")
_EVENING_RED = re.compile(r"\bdaily-run mode evening\b.*\b(failure|timed_out|startup_failure)\b")
_ASOF = re.compile(r"^data_asof (\d{4}-\d{2}-\d{2})", re.M)
_HOLIDAY_KEY = re.compile(r"^nse_holidays(?:_(\d{4}))?$")
_RUNS_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\S+)(?: (\S+))?(?: (\S+))?")


# ---------------------------------------------------------------- readers (all tolerant: missing = None)
def read_text(path) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8") if path else None
    except OSError:
        return None


def read_json(path):
    t = read_text(path)
    try:
        return json.loads(t) if t else None
    except ValueError:
        return None


def daily_logs(folder) -> list[dict]:
    """daily-log logs/<IST date>_<run id>[_aN].txt -> [{date, run_id, status, mode, data_asof, at}] (oldest first;
    at = when the run ended, from the log's first line, or None)."""
    out = []
    d = Path(folder) / "logs" if folder else None
    if not d or not d.is_dir():
        return out
    for f in sorted(d.glob("*.txt")):
        m = re.match(r"^(\d{4}-\d{2}-\d{2})_(\d+|local)", f.name)
        text = read_text(f) or ""
        h = _LOG_HEAD.match(text)
        if not m or not h:
            continue
        a, end = _ASOF.search(text), _LOG_AT.search(text.split("\n", 1)[0])
        out.append({"date": m.group(1), "run_id": m.group(2), "file": f.name, "status": h.group(1),
                    "mode": h.group(2), "data_asof": a.group(1) if a else None,
                    "at": end.group(1) if end else None})
    return out


# AS-20: a key=value field after the names (session=..., run=...) is not part of the last feed's name
_FILINGS_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2}) (OK|PARTIAL|FAILED)\b(?:.* failed=(.+?)(?: \w+=\S*)*$)?")


def filings_runs(text: str | None) -> list[dict] | None:
    """filings-facts runs.log lines (engine/news/filings_mode.py publish: 'D STATUS claude_digest items=N TS
    [failed=A|B] [session=ID]') -> [{date, status, failed}] oldest first; None when the file was not readable (AUD-A-07)."""
    if text is None:
        return None
    out = []
    for line in text.splitlines():
        m = _FILINGS_LINE.match(line.strip())
        if m:
            u = re.search(r" read_until=(\d{2}:\d{2})\b", line)            # G349: a later try of the morning failed
            out.append({"date": m.group(1), "status": m.group(2),
                        "failed": [x for x in (m.group(3) or "").split("|") if x.strip()],
                        **({"read_until": u.group(1)} if u else {})})
    return out


def load_reader_switch(path=None) -> dict:
    """The B4-8 switch from news_reader.json "reader_expected": {"ok", "last_expected_day" (date or None),
    "claude_free" (bool), "note" (None, or why it failed safe)}. Never raises: any fault = reader expected."""
    path = Path(path) if path else READER_SWITCH_FILE
    try:
        blk = json.loads(path.read_text(encoding="utf-8")).get("reader_expected")
        if not isinstance(blk, dict):
            raise ValueError("no 'reader_expected' block")
        last = dt.date.fromisoformat(str(blk["last_expected_day"]))
        cf = blk.get("claude_free", False)
        if not isinstance(cf, bool):
            raise ValueError("'claude_free' is not true/false")
        return {"ok": True, "last_expected_day": last, "claude_free": cf, "note": None}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return {"ok": False, "last_expected_day": None, "claude_free": False,
                "note": f"reader switch ({path.name} reader_expected) not readable: {e}; failing safe - "
                        "the reader is expected as before (B4-8)"}


def _day_or_none(v):
    return None if v is None else dt.date.fromisoformat(str(v))


def load_filings_route(path=None) -> dict:
    """NF-1 G012: nse_filings_feeds.json "route_expected" -> {"ok", "routes": [{name, first_day, last_expected_day}],
    "note"}. A route with first_day null is not live yet; last_expected_day null = no end. Never raises: any fault =
    filings expected every session day (fail safe), with a note."""
    path = Path(path) if path else FILINGS_ROUTE_FILE
    try:
        blk = json.loads(path.read_text(encoding="utf-8")).get("route_expected")
        if not isinstance(blk, dict):
            raise ValueError("no 'route_expected' block")
        routes = []
        for name, r in blk.items():
            if name.startswith("_") or name == "why":
                continue
            if not isinstance(r, dict) or "first_day" not in r:
                raise ValueError(f"route {name!r} has no first_day")
            routes.append({"name": name, "first_day": _day_or_none(r.get("first_day")),
                           "last_expected_day": _day_or_none(r.get("last_expected_day"))})
        if not routes:
            raise ValueError("no route listed")
        return {"ok": True, "routes": routes, "note": None}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return {"ok": False, "routes": [], "note": f"filings route switch ({path.name} route_expected) not readable: "
                                                   f"{e}; failing safe - NSE filings are expected (NF-1 G012)"}


def filings_route_today(switch: dict, today: dt.date) -> tuple[bool, str | None]:
    """-> (expected today, the route's name). Fail safe: an unreadable switch = expected."""
    if not switch.get("ok"):
        return True, None
    for r in switch.get("routes") or []:
        first, last = r.get("first_day"), r.get("last_expected_day")
        if first is not None and first <= today and (last is None or today <= last):
            return True, r["name"]
    return False, None


def claude_free_today(switch: dict, today: dt.date) -> bool:
    """True when the reader is NOT expected today: claude_free set, or today is after last_expected_day."""
    if not switch.get("ok"):
        return False
    last = switch.get("last_expected_day")
    return bool(switch.get("claude_free")) or (last is not None and today > last)


def reader_runs(text: str | None) -> list[dict]:
    out = []
    for line in (text or "").splitlines():
        m = _RUNS_LINE.match(line.strip())
        if m:
            out.append({"date": m.group(1), "status": m.group(2), "kind": m.group(3), "at": m.group(4)})
    return out


# ---------------------------------------------------------------- the report (pure)
def _prob(cls: str, check: str, text: str) -> dict:
    return {"class": cls, "check": check, "text": text}


def part2_check(latest: dict, part2) -> dict:
    """G400: does the second part of the list hold the highest closes of the same run? part2 = the file, or {} when it is not there."""
    src = ((latest.get("pipeline_status") or {}).get("sources") or {}).get("peak_staircase") or {}
    p2 = part2 if isinstance(part2, dict) else {}
    if isinstance(latest.get("peak_staircase"), dict):
        why = None                                      # a list from before Batch 6 carries the block itself
    elif src.get("status") != "ok":
        why = f"has no highest closes ({str(src.get('error') or 'not built')[:160]})"
    elif not p2:
        why = "is missing or cannot be read"
    elif any(p2.get(k) != latest.get(k) for k in ("generated_at_ist", "data_asof")):
        why = f"is of another run ({p2.get('generated_at_ist')}, the list {latest.get('generated_at_ist')})"
    else:
        why = None if isinstance(p2.get("peak_staircase"), dict) else "has no highest closes"
    return {"state": "PROBLEM" if why else "OK", "reason": why}


def unread_note(what: str) -> str:
    return f"{what} could not be read from GitHub in 3 tries: not checked this time; the next health run checks it (08-13)"


LOOK_RE = re.compile(r"second look for red flags: (\d+) of (\d+) parts done")          # news/gemini_import.LOOK_MISSING (a test keeps both equal)


def main_papers_read(latest, now: dt.datetime) -> dict:
    """D261: the papers the morning waits for (day_times.json wait_for: BS and FE) in the last list of the day, from `final_list` on. In Drive
    but not read in full = a named warning with its pages; on 31 Dec 2026 FE had no page read and the check said OK. Not in Drive = it
    stands in the record only, no reminder (Jay uploads them himself). -> {"not_read": [codes], "not_in_drive": [codes], "notes": [...]}"""
    now, out = now.astimezone(IST), {"not_read": [], "not_in_drive": [], "notes": []}
    np = latest.get("newspapers") if isinstance(latest, dict) else None
    if not isinstance(np, dict) or str(np.get("date"))[:10] != now.date().isoformat() or now.time() < T["final_list"]:
        return out
    rows = {p.get("paper"): p for p in np.get("papers") or [] if isinstance(p, dict)}
    for code in T["wait_for"]:
        p = rows.get(code) or {}
        name, read, total = p.get("name") or code, p.get("pages_read") or 0, p.get("pages_total")
        if p.get("status") in (None, "MISSING", "NOT_RUN"):
            out["not_in_drive"].append(code)
        elif p.get("status") != "READ" or (total and read < total):
            out["not_read"].append(code)
            out["notes"].append(f"WARNING {name} of {now.date()} was in Drive but not read in full: {read} of {total or 'an unknown number of'} pages"
                                + (f" ({str(p['note'])[:200]})" if p.get("note") else ""))
        elif look := LOOK_RE.search(str(p.get("note") or "")):          # last audit 1, LA09-8: read in full, but not looked at twice
            out["notes"].append(f"the second look for red flags in {name} of {now.date()} was left out in part ({look[1]} of {look[2]} parts done), because "
                                "Gemini was busy or the time was over: the list may miss a red flag of this paper")
    return out


def is_session(day: dt.date, holidays: set) -> bool:
    return day.weekday() < 5 and day not in holidays


def build(now: dt.datetime, *, expected: dt.date, holidays: set, logs: list[dict], runs: list[dict],
          manifest, md_subject: str | None, latest, run_status, tags: set[str], trigger: str | None = None,
          filings: list[dict] | None = None, reader_switch: dict | None = None, filings_route: dict | None = None,
          list_years: set | None = None, session_note: str | None = None, index_dates=None,
          actions_minutes: dict | None = None, timer_runs: list[dict] | None = None,
          timer_reason: str | None = None, constants: list[dict] | None = None, unread=(),
          own_prices: dict | None = None, part2: dict | None = None) -> dict:
    """The health record for `now`. expected = the session whose close should be in the store at now (the engine's
    own definition, schedule_guard.expected_session). filings = filings_runs(filings-facts runs.log) or None (not
    readable): the NSE filings check reads TODAY's line there (AUD-A-07), not whatever list latest.json holds.
    reader_switch = load_reader_switch(...) (B4-8); None reads the repo's news_reader.json.
    filings_route = load_filings_route(...) (NF-1 G012); None reads the repo's nse_filings_feeds.json.
    list_years = the years the VERIFIED holiday list covers (None: not known, every year treated as covered). AUD-B-05:
    on a weekday of a year it does not cover, today may be an unlisted holiday, so a missing reader or morning run is
    UNCONFIRMED_SESSION (a note), never OPERATIONAL, until the verified store itself holds today's session (08-6); the market-data, evening and tag checks use the expected session
    the NSE MCP confirms (schedule_guard.expected_session_info; its note = session_note).
    G088: in such a year the PREVIOUS weekday is checked too (checks.previous_session): when the store shows it was a
    session (manifest target_session, or a NIFTY 50 index bar in index_dates) and its morning run is missing, the next
    record is OPERATIONAL. actions_minutes = the month-to-date Actions minutes block (G092; None = not collected).
    timer_runs = the workflow_dispatch runs of the last days from the Actions API (G085, collect_timer_runs); None with a
    timer_reason = asked for but not read (a note); both None = not asked for (no timer_slots check). constants = the rows
    of engine/ops/expiry.py report(today) (08-12: a warning before a constant ends); None = not asked for. unread = the copies GitHub did not give after 3 tries
    ("market-data", "tags", "news-facts", "filings-facts"; 08-13): what hangs on one is NOT_CHECKED, a note. own_prices = the
    `asof` of the two price files of My money (audit #4 C5, own_prices_check); part2 = the second part of the list (part2_check); None = not asked for."""
    from ops.schedule_guard import market_data_published
    now = now.astimezone(IST)
    today = now.date()
    S = expected.isoformat()
    store_due = dt.datetime.combine(expected + dt.timedelta(days=1), STORE_DUE, IST)
    problems, notes, checks = [], [], {}
    if session_note:
        notes.append(session_note)

    # 1. market data for the expected session
    pub, why = market_data_published(manifest, md_subject or "", expected)
    # 08-9: a price job that has just failed, or a failed store head of this very session, is said at once (a later slot
    # may still repair it); "not due yet" holds only while nothing has failed
    md_target = str((manifest or {}).get("target_session") or "")[:10] if isinstance(manifest, dict) else ""
    md_failed = bool(re.search(r"\bmarket-data (failure|timed_out|startup_failure)\b", trigger or "")) or (
        "VERIFY-FAILED" in (md_subject or "") and md_target >= S)
    st = "OK" if pub else ("PENDING" if now < store_due and not md_failed else "PROBLEM")
    if "market-data" in unread and st != "OK" and not md_failed:
        st = "NOT_CHECKED"
        notes.append(unread_note("market-data"))
    checks["market_data"] = {"state": st, "session": S, "verified_ok": "VERIFIED-OK" in (md_subject or ""),
                             "target_session": (manifest or {}).get("target_session") if isinstance(manifest, dict) else None,
                             "detail": why}
    if st == "PROBLEM":
        problems.append(_prob("OPERATIONAL", "market_data", f"market data for {S} not published by "
                                                             f"{store_due:%Y-%m-%d %H:%M} IST: {why}" if now >= store_due
                              else f"the price job for {S} failed (a later slot may still repair it): {why}"))

    # 2. the evening run on that close
    ev = [x for x in logs if x["mode"] == "evening" and x["data_asof"] == S]
    ev_ok = [x for x in ev if x["status"] == "success"]
    # P8-6: a run that ended before the close of S was made for an earlier session (GitHub's late clock, after midnight)
    close = dt.datetime.combine(expected, dt.time(15, 30), IST)
    ev_fail = [x for x in logs if x["mode"] == "evening" and x["status"] != "success" and x["date"] >= S
               and (_ts(x.get("at")) or close) >= close]
    # audit 1 (P8-6): as for the prices (08-9), a run that has failed is said at once; "not due yet" only while nothing has.
    # The trigger names a run that was killed before it could write its log
    ev_red = bool(ev_fail) or (now >= close and bool(_EVENING_RED.search(trigger or "")))
    st = "OK" if ev_ok else ("PENDING" if now < store_due and not ev_red else "PROBLEM")
    checks["evening_run"] = {"state": st, "session": S, "ran": bool(ev or ev_fail), "succeeded": bool(ev_ok),
                             "runs": [x["run_id"] for x in (ev_ok or ev_fail)][-3:]}
    if st == "PROBLEM":
        problems.append(_prob("OPERATIONAL", "evening_run", f"no successful evening run on the close of {S}"
                              + (f" ({len(ev_fail)} failed run(s))" if ev_fail else " (it did not run)") if now >= store_due
                              else f"the evening run on the close of {S} failed (a later run may still repair it)"))

    # 3. the ledger tag of that session (O-11)
    tag = f"ledger-{S}"
    st = "OK" if tag in tags else ("PENDING" if (now < store_due or not ev_ok) else "PROBLEM")
    if "tags" in unread and st == "PROBLEM":
        st = "NOT_CHECKED"
        notes.append(unread_note("tags"))
    checks["ledger_tag"] = {"state": st, "tag": tag}
    if st == "PROBLEM":
        problems.append(_prob("OPERATIONAL", "ledger_tag", f"tag {tag} missing after a successful evening run"))
    elif st == "PENDING" and not ev_ok and now >= store_due:
        checks["ledger_tag"]["state"] = "PROBLEM_UPSTREAM"           # already counted under evening_run

    # 4. this morning: reader, filings, morning run, the published list
    session_today = is_session(today, holidays)
    unconfirmed = (session_today and list_years is not None and today.year not in {int(y) for y in list_years}
                   and not store_confirms_session(today, manifest, md_subject, index_dates))        # 08-6
    unconfirmed_text = (f"{today} is a weekday of {today.year}, which the VERIFIED NSE holiday list does not cover: it "
                        f"may be an unlisted holiday, so this is not counted as a failure (AUD-B-05)")
    t = (latest or {}).get("todays_list") if isinstance(latest, dict) else None
    t = t if isinstance(t, dict) else {}
    if not session_today:
        for k in ("reader", "morning_run"):
            checks[k] = {"state": "NOT_A_SESSION", "date": today.isoformat()}
    else:
        rr = [x for x in runs if x["date"] == today.isoformat()]
        last = rr[-1]["status"] if rr else None
        reader_due = dt.datetime.combine(today, READER_DUE, IST)
        sw = reader_switch if isinstance(reader_switch, dict) else load_reader_switch()
        if sw.get("note"):
            notes.append(sw["note"])
        claude_free = claude_free_today(sw, today)
        main_papers = main_papers_read(latest, now)
        if last in READER_OK:
            st = "NOT_READ_IN_FULL" if main_papers["not_read"] else "OK"        # a warning, no failure of the chain (D261)
            notes.extend(main_papers["notes"])
        elif claude_free:                                   # B4-8 / D37: no reader expected; never OPERATIONAL
            st = "CLAUDE_FREE"
            notes.append(f"reader {today}: Claude-free mode (D37) - newspapers MISSING, expected"
                         + (f" (last status {last})" if last else " (no run recorded)")
                         + (" [claude_free switch on]" if sw.get("claude_free") else
                            f" [reader last expected {sw.get('last_expected_day')}]"))
        elif last in READER_NOTE_ONLY:
            st = "NO_PAPERS"
            notes.append(f"reader {today}: NO_PAPERS (no newspaper uploaded to Drive; news shows MISSING)")
        elif now < reader_due:
            st = "PENDING"
        elif last is None and "news-facts" in unread:
            st = "NOT_CHECKED"
            notes.append(unread_note("news-facts"))
        elif unconfirmed:
            st = "UNCONFIRMED_SESSION"
            notes.append(f"reader {today}: " + (f"last status {last}" if last else "no run recorded") + "; "
                         + unconfirmed_text)
        else:
            st = "PROBLEM"
            problems.append(_prob("OPERATIONAL", "reader", f"newspaper reader {today}: "
                                  + (f"last status {last}" if last else "no run recorded in news-facts runs.log")))
        checks["reader"] = {"state": st, "date": today.isoformat(), "last_status": last, "not_read_in_full": main_papers["not_read"],
                            "not_in_drive": main_papers["not_in_drive"],
                            "runs": [x["status"] for x in rr][-5:], "claude_free": claude_free,
                            "last_expected_day": (sw.get("last_expected_day").isoformat()
                                                  if sw.get("last_expected_day") else None)}
        mo = [x for x in logs if x["mode"] == "morning" and x["date"] == today.isoformat()]
        mo_ok = [x for x in mo if x["status"] == "success"]
        morning_due = dt.datetime.combine(today, MORNING_DUE, IST)
        published = t.get("built_by_mode") == "morning" and str(t.get("published_ist") or "")[:10] == today.isoformat()
        # after the close the evening run replaces the morning list: a later list counts as "the morning list was
        # published" when the morning run itself succeeded
        gen = str((latest or {}).get("generated_at_ist") or "") if isinstance(latest, dict) else ""
        superseded = t.get("built_by_mode") in ("evening", "weekly") and gen >= f"{today.isoformat()}T15:30"
        st = "OK" if (mo_ok and (published or superseded)) else ("PENDING" if now < morning_due else "PROBLEM")
        if st == "PROBLEM" and unconfirmed:
            st = "UNCONFIRMED_SESSION"
            notes.append(f"morning list of {today} not published; " + unconfirmed_text)
        pub_at = _ts(t.get("published_ist")) if published else None
        # one good run: its list is due at list_due; with a second one the first list was out and this is the last one
        due = FINAL_DUE if len(mo_ok) > 1 else MORNING_DUE
        late = pub_at is not None and pub_at > dt.datetime.combine(today, due, IST)
        if late:
            notes.append(f"morning list of {today} was LATE: published {pub_at.astimezone(IST):%H:%M} IST, due by "
                         f"{due:%H:%M} IST - the outside timer or the first run did not deliver it (08-1)")
        # audit 1 (P2-6): a list from before the open gets its live prices about 5 minutes after it (open-check), or until `open_check_until`
        without, missing = open_check.needed(latest, now) if published else (False, "")
        prices_missing = without and now >= dt.datetime.combine(today, T["open_check_until"], IST) + dt.timedelta(minutes=10)
        if prices_missing:
            notes.append(f"the list of {today} has rows without a live price after the open (open-check did not run or NSE gave none): {missing}")
        elif without and now >= dt.datetime.combine(today, T["open_check"], IST) + dt.timedelta(minutes=15):
            notes.append(f"the list of {today} has rows without a live price: {missing}; asked for again until {T['open_check_until']:%H:%M} IST (D261)")
        checks["morning_run"] = {"state": st, "prices_after_open_missing": prices_missing, "date": today.isoformat(), "ran": bool(mo), "succeeded": bool(mo_ok),
                                 "published_late": late,
                                 "list_published": published, "replaced_by_a_later_list": superseded and not published,
                                 "runs": [x["run_id"] for x in mo][-3:]}
        if st == "PROBLEM":
            problems.append(_prob("OPERATIONAL", "morning_run", f"morning list of {today} not published"
                                  + (f" ({len(mo) - len(mo_ok)} failed run(s))" if mo and not mo_ok else
                                     " (no morning run)" if not mo else " (run green but latest.json is not today's morning list)")))

    # 4a. audit 1 (P8-3): why Buy is closed, and whether the papers that were read are in the list
    morning = t if session_today and published else None
    st, extra, text = buy_closed_check(t, now, morning is not None, checks["market_data"]["state"])
    checks["buy_closed"] = {"state": st, **extra}
    if st == "PROBLEM":
        problems.append(_prob("OPERATIONAL", "buy_closed", text))
    elif text:
        notes.append(text)
    st, extra, text = papers_in_list_check(morning, _ts(latest.get("generated_at_ist")) if morning else None,
                                           [x for x in runs if x["date"] == today.isoformat()], now)
    checks["papers_in_list"] = {"state": st, **extra}
    if st == "PROBLEM":
        problems.append(_prob("OPERATIONAL", "papers_in_list", text))

    # 4b. G088 (AUD-B-05 next-day promotion): in a year the holiday list does not cover, "maybe an unlisted holiday" is
    # only good for the day itself. The next day the store knows: when it holds the previous weekday as a session and
    # that day's morning run is missing, the record is OPERATIONAL.
    checks["previous_session"] = previous_session_check(today, holidays=holidays, list_years=list_years, logs=logs,
                                                        runs=runs, manifest=manifest, md_subject=md_subject,
                                                        index_dates=index_dates, reader_switch=reader_switch)
    ps_chk = checks["previous_session"]
    if ps_chk["state"] == "PROBLEM":
        problems.append(_prob("OPERATIONAL", "previous_session", ps_chk["detail"]))
    if ps_chk.get("note"):
        notes.append(ps_chk["note"])

    # 5. NSE filings facts of TODAY from filings-facts runs.log (AUD-A-07); red only while a route is expected (G012)
    ps = ((latest or {}).get("pipeline_status") or {}).get("sources") or {} if isinstance(latest, dict) else {}
    list_fstate = (t.get("news_status") or {}).get("filings_state") or (ps.get("red_flags_nse_filings_facts") or {}).get("state")
    fr = [x for x in (filings or []) if x["date"] == today.isoformat()]
    failed = fr[-1]["failed"] if fr else []
    if fr:
        fstate = fr[-1]["status"]                       # OK / PARTIAL / FAILED as the reader published it
        if fstate == "PARTIAL" and failed == ["morning fetch"] and now < dt.datetime.combine(today, MORNING_DUE, IST):
            fstate = "PENDING"                          # G402: the evening before starts the file; the morning is still to come
    elif not session_today:
        fstate = "NOT_A_SESSION"
    elif now < dt.datetime.combine(today, READER_DUE, IST):
        fstate = "PENDING"
    else:
        fstate = "MISSING"
    fsw = filings_route if isinstance(filings_route, dict) else load_filings_route()
    if fsw.get("note"):
        notes.append(fsw["note"])
    route_on, route_name = filings_route_today(fsw, today)
    checks["nse_filings"] = {"state": fstate, "date": today.isoformat(), "failed_feeds": failed,
                             "source": "filings-facts runs.log" if filings is not None else
                             "filings-facts runs.log not readable", "list_filings_state": list_fstate,
                             "route_expected": route_on, "route": route_name}
    if fr and fr[-1].get("read_until"):
        notes.append(f"NSE filings of {today} read until {fr[-1]['read_until']} IST; a later try the same morning failed (G349)")
    if fstate == "MISSING" and "filings-facts" in unread:
        checks["nse_filings"]["state"] = "NOT_CHECKED"
        notes.append(unread_note("filings-facts"))
    elif fstate == "MISSING" and unconfirmed:          # AUD-B-05: maybe an unlisted holiday - a note, as for the reader
        checks["nse_filings"]["state"] = "UNCONFIRMED_SESSION"
        notes.append(f"NSE filings facts of {today} not published; " + unconfirmed_text)
    elif fstate in ("PARTIAL", "FAILED", "MISSING"):
        problems.append(_prob("OPERATIONAL" if route_on else "DEV_GAP", "nse_filings",
                              f"NSE filings facts {today} {fstate}"
                              + (f" ({', '.join(failed)} failed)" if failed else "")
                              + (f" (route {route_name} expected)" if route_name else "" if route_on else
                                 " (no filings route is expected today: nse_filings_feeds.json route_expected)")))

    # 5b. last audit 1 (LA08-3): the other red-flag sources
    checks["official_lists"], text, o_notes = official_lists_check(latest, today)
    if text:
        problems.append(_prob("OPERATIONAL", "official_lists", text))
    notes.extend(o_notes)

    # 6. the published file
    counts = t.get("counts") or {}
    checks["latest"] = {"generated_at_ist": (latest or {}).get("generated_at_ist") if isinstance(latest, dict) else None,
                        "data_asof": (latest or {}).get("data_asof") if isinstance(latest, dict) else None,
                        "list_mode": t.get("built_by_mode"), "list_status": t.get("status"),
                        "buy": counts.get("buy"), "watch": counts.get("watch"), "list_hash": t.get("list_hash"),
                        "live_guard": (t.get("live_guard") or {}).get("status"),
                        "red_flags": len((latest or {}).get("red_flags") or []) if isinstance(latest, dict) else None}
    if not isinstance(latest, dict):
        problems.append(_prob("OPERATIONAL", "latest", "website/data/latest.json not readable on main"))
    # 6b. G400 (P3-3): the second part of the list; without it the site checks the stop from the highest close only in part
    elif part2 is not None:
        checks["part2"] = part2_check(latest, part2)
        if checks["part2"]["state"] != "OK":
            problems.append(_prob("OPERATIONAL", "latest", f"latest_part2.json {checks['part2']['reason']}: a Sell from the stop 20% "
                                                          "below the highest close can be missing on the website"))

    # 7. the run_status banner (O-5)
    rs = run_status if isinstance(run_status, dict) else {}
    # audit #2 A-F16: the website's own rule (wealth_core.js runStatusView): the banner goes only when a list newer than the
    # failure is there, not because an earlier run of the day had published one
    failed_at = str(rs.get("failed_at_ist") or "")
    made_at = str(latest.get("generated_at_ist") or "") if isinstance(latest, dict) else ""
    showing = rs.get("status") == "FAILED" and failed_at[:10] == today.isoformat() and not made_at[:16] > failed_at[:16]
    checks["run_status"] = {"status": rs.get("status"), "failed_step": rs.get("failed_step"),
                            "failed_at_ist": rs.get("failed_at_ist"), "banner_showing": showing}

    # 8. constants past their date (O-7 / O-8) and the holiday list
    # B4-7: the NSE holiday list is never OPERATIONAL. A past year's list is history (ignored even if an older
    # latest.json still lists it as expired); the current year's list missing or past its date is an amber note
    # (sessions are then confirmed from the NSE MCP data alone, O.3).
    ce = ps.get("constants_expiry") or {}
    expired, holiday, optional = [], [], []
    for x in ce.get("expired") or []:
        k = str(x.get("key") if isinstance(x, dict) else x)
        fam = x.get("family") if isinstance(x, dict) else None
        hy = _HOLIDAY_KEY.match(k)
        if fam == "holiday_list" or hy:
            if not (hy and hy.group(1) and int(hy.group(1)) < today.year):
                holiday.append(k)
            continue
        if fam == OPTIONAL_FAMILY:
            optional.append((k, str(x.get("since") or "")))
            continue
        expired.append(k)
    hol_missing = ce.get("holiday_list_missing")
    checks["constants"] = {"expired": expired + [k for k, _ in optional], "next_end": ce.get("next_end"),
                           "holiday_list": hol_missing or (f"out of date: {', '.join(holiday)}" if holiday else "ok")}
    for k in expired:
        problems.append(_prob("OPERATIONAL", "constants", f"CONSTANT_OUT_OF_DATE_{k.upper()}: a hand-kept constant "
                                                          "is past its date and blocks the numbers it feeds"))
    for k, since in optional:            # LA08-8: two weeks, then the page alone says it
        if since and (today - dt.date.fromisoformat(since)).days <= max(CONSTANT_WARN_DAYS):
            notes.append(f"optional: {k} ended on {since}; only the line on fund fees is blank")
    if hol_missing:
        notes.append(f"{hol_missing}: the NSE holiday list for this year is not in engine/config/nse_holidays.json; "
                     "sessions are confirmed from the NSE MCP data alone. Add it from NSE's own circular.")
    e_probs, e_notes = constants_ending(constants, today)
    problems.extend(e_probs)
    notes.extend(e_notes)
    for k in holiday:
        notes.append(f"NSE holiday list {k} is past its date; sessions are confirmed from the NSE MCP data alone.")

    # 9. G001 phase 1 (B1-1): a MODEL holding (a WATCH DATA action in latest.json) whose watchlist row carries
    # DEMERGER_UNADJUSTED_REVIEW <ex-date> for more than DEMERGER_AMBER_WEEKLY_CHECKS weekly checks - its rank exit
    # has been off that long and the cure (a reviewed price-factor row, B2-3 G044) is overdue. Amber note only.
    checks["demerger_flags"] = demerger_flags(latest, holidays)
    for h in checks["demerger_flags"]["held"]:
        if h["weekly_checks"] > DEMERGER_AMBER_WEEKLY_CHECKS:
            notes.append(f"{h['symbol']}: unadjusted demerger {h['ex_date']} flagged for {h['weekly_checks']} weekly "
                         f"checks (more than {DEMERGER_AMBER_WEEKLY_CHECKS}): its rank exit is not checked until a "
                         "reviewed price-factor row adjusts the series (G044)")

    # 9b. G063 (AUD-B-08): paper-ledger exits booked at an out-of-date cost constant - amber note only
    odf = (ps.get("paper_ledger") or {}).get("out_of_date_fills") or {}
    n_odf = odf.get("count") if isinstance(odf.get("count"), int) and not isinstance(odf.get("count"), bool) else 0
    checks["paper_ledger"] = {"state": "AMBER" if n_odf > 0 else "OK", "out_of_date_fills": n_odf,
                              "last_date": odf.get("last_date")}
    if n_odf > 0:
        notes.append(f"{n_odf} paper-ledger exit(s) booked at an out-of-date cost constant (last {odf.get('last_date')}): "
                     "the exit filled with the last value in force (AUD-B-08); add the new dated entry to "
                     "engine/config/costs_tax.json")

    # 9b-2. last audit 1 (LA12-8): a list that is no weekly check itself carries the ranks of the last one (D250). Not there = the branch is
    # gone, new or damaged, and the rank sells of the week are missing without a word
    wr = ps.get("weekly_ranks")
    if isinstance(wr, dict):
        checks["weekly_ranks"] = {"status": wr.get("status"), "asof": wr.get("asof")}
        if wr.get("status") != "ok":
            problems.append(_prob("OPERATIONAL", "weekly_ranks", f"the ranks of the last weekly check are not in the list ({wr.get('error')}): its rank sells "
                                  "show as Wait. Look whether branch paper-ledger is there and whole (README.md section 5, Paper portfolio)"))

    # 9c. SW-2 (G040, ST8-4): a newer quality-list snapshot waits for its copy PR, or the one in use is unreviewed
    # (ST7-10, D163) - amber note only, never OPERATIONAL (the engine keeps scoring)
    checks["quality_snapshot"], q_notes = quality_snapshot_check(latest)
    notes.extend(q_notes)

    # 9d. G153 health part (AR-A10): a strategy's live paper losing streak above its backtest p95 / worst - amber note
    # only (watch: never a problem, never a hold, never a strategy status change)
    checks["strategy_streaks"], s_notes = streak_check(latest)
    notes.extend(s_notes)

    # 9e. audit #4 C5: the two price files of My money - a note only (job own-prices is no part of the daily list)
    if own_prices is not None:
        checks["own_prices"], o_notes = own_prices_check(own_prices, expected, today, holidays)
        notes.extend(o_notes)

    # 10. G092: month-to-date GitHub Actions minutes (never a problem: a note at 75% / 90% of the allowance)
    if actions_minutes is not None:
        notes.extend(minutes_notes(actions_minutes))

    # 11. G085: did the outside timer start each slot? (never a problem: GitHub's cron fallback still runs)
    if timer_runs is not None:
        checks["timer_slots"], t_notes = timer_slots_check(now, timer_runs)
        notes.extend(t_notes)
    elif timer_reason:
        checks["timer_slots"] = {"state": "NOT_CHECKED", "reason": timer_reason}
        notes.append(f"timer slots not checked: {timer_reason}")

    ops = [p for p in problems if p["class"] == "OPERATIONAL"]
    return {"schema": SCHEMA, "checked_ist": now.isoformat(timespec="seconds"), "trigger": trigger, "slot": "daily",
            "expected_session": S, "session_today": session_today, "checks": checks, "problems": problems,
            "notes": notes, "operational": len(ops), "dev_gaps": len(problems) - len(ops), "ok": not ops,
            "actions_minutes": ({k: v for k, v in actions_minutes.items() if k != "by_run"}
                                if actions_minutes is not None else None)}


def buy_closed_check(t: dict, now: dt.datetime, morning: bool, market_state: str) -> tuple[str, dict, str | None]:
    """Audit 1 (P8-3): "0 Buy" because a check failed must not look like the market's answer. -> (state, fields, text).
      OK                no code, or only the market brake (a rule, no fault);
      PROBLEM           a fault on today's morning list, from the hour the last list is due (final_list) to the close;
      PROBLEM_UPSTREAM  only old or unverified prices, and check market_data already says so;
      NOTED             a note: before that hour (the list with the papers can still open Buy), after the close and on an evening
                        list (the next morning builds a new one), and for Jay's own pause."""
    codes = [str(c) for c in t.get("buy_blocked_reasons") or []]
    named = [c for c in codes if c != BUY_RULE]
    if not named:
        return "OK", {"reasons": codes}, None
    faults = [c for c in named if c != BUY_PAUSE]
    why = str(t.get("buy_blocked_text") or "").split(". Every candidate")[0].removeprefix("No new buys today: ")
    text = (f"Buy is closed on the list of {str(t.get('published_ist') or '')[11:16]} IST, not by the market: "
            f"{why or 'no words given'} ({', '.join(named)})")
    if faults and market_state == "PROBLEM" and set(faults) <= BUY_PRICE_FAULTS:
        return "PROBLEM_UPSTREAM", {"reasons": codes}, None
    if faults and morning and FINAL_DUE <= now.time() < LIST_COUNTS_UNTIL:
        return "PROBLEM", {"reasons": codes}, text
    return "NOTED", {"reasons": codes}, text


def papers_in_list_check(t: dict | None, made: dt.datetime | None, runs: list[dict], now: dt.datetime) -> tuple[str, dict, str | None]:
    """Audit 1 (P8-3): newspaper facts that were read this morning (news-facts runs.log) and are not in the list on the site,
    because the run that should have used them failed or never came. t = today's morning list, or None (then nothing is
    asked: a later list has its own rules; after the close the evening list has them). Before the last list is due, and for
    half an hour after the facts: PENDING."""
    read = [a.astimezone(IST) for x in runs if x["status"] in READER_OK and (a := _ts(x.get("at"))) and a.tzinfo]
    read = [a for a in read if a.time() < PAPERS_FOR_THE_MORNING_UNTIL]
    if t is None or made is None or not read or now.time() >= LIST_COUNTS_UNTIL:
        return "NOT_APPLICABLE", {}, None
    last, made = max(read), made.astimezone(IST)
    news = t.get("news_status") if isinstance(t.get("news_status"), dict) else {}
    seen = news.get("reader_published") is not False and str(news.get("edition") or now.date()) == now.date().isoformat()
    out = {"facts_at": last.isoformat(timespec="minutes"), "list_made_at": made.isoformat(timespec="minutes")}
    if made >= last and seen:
        return "OK", out, None
    if now < max(dt.datetime.combine(now.date(), FINAL_DUE, IST), last + dt.timedelta(minutes=PAPERS_LIST_MINUTES)):
        return "PENDING", out, None
    return "PROBLEM", out, (f"the newspapers read by {last:%H:%M} IST are not in the list on the website (made {made:%H:%M} IST): the run "
                            "that should have used them failed or never came")


OWN_PRICES_MAX_BEHIND = 1        # one missed night is made good by the next run (06:43 or 23:43 IST); two sessions are a fault
OWN_PRICES_FILES = {"closes": "the closes of all NSE shares", "navs": "the NAVs of the funds"}


def own_prices_check(asof: dict, expected: dt.date, today: dt.date, holidays: set) -> tuple[dict, list[str]]:
    """audit #4 C5: the job own-prices has two GitHub crons and no timer, and nobody saw when neither came. -> ({"state": OK |
    AMBER, "closes_asof", "closes_behind", "navs_asof", "navs_behind"}, notes): behind = NSE sessions after the file's date up
    to the expected session (weekends and holidays do not count); None = no usable date in the file."""
    out, notes = {"state": "OK"}, []
    for key, what in OWN_PRICES_FILES.items():
        try:
            d = dt.datetime.strptime(asof.get(key), "%Y-%m-%d").date()
        except (TypeError, ValueError):
            d = None
        if d is not None and d > today:
            d = None
        n = None if d is None else sum(is_session(d + dt.timedelta(days=i), holidays) for i in range(1, (expected - d).days + 1))
        out[f"{key}_asof"], out[f"{key}_behind"] = d.isoformat() if d else None, n
        if n is None or n > OWN_PRICES_MAX_BEHIND:
            out["state"] = "AMBER"
            notes.append(f"My money: {what} are " + (f"of {d.isoformat()}, {n} trading days old" if d else
                         "not readable or without a date")
                         + ". The daily list is not affected. Cure: GitHub, Actions, own-prices, Run workflow on main")
    return out, notes


def _sources(latest) -> dict:
    """pipeline_status.sources of latest.json, {} when it is not there."""
    return ((latest.get("pipeline_status") or {}).get("sources") or {}) if isinstance(latest, dict) else {}


OFFICIAL_LISTS = {"red_flags_sebi_rss": "SEBI", "red_flags_rbi_press_releases": "RBI", "red_flags_ibbi_public_announcements": "IBBI"}


def official_lists_check(latest, today: dt.date) -> tuple[dict, str | None, list[str]]:
    """Last audit 1, LA08-3: did SEBI, RBI, IBBI and the headline feeds answer for the list of today? -> (check, problem text, notes). One
    that did not answer, or not in full, is a note with its name; all three together are a problem: rule S7 leaves Buy open as long as a
    paper was read, and an order of a regulator would then be seen by nobody."""
    if str((latest or {}).get("generated_at_ist") or "")[:10] != today.isoformat():
        return {"state": "NO_LIST_TODAY"}, None, []
    src = _sources(latest)
    rows = {n: src[k] for k, n in OFFICIAL_LISTS.items() if isinstance(src.get(k), dict) and src[k].get("status") != "disabled"}
    down = [n for n, r in rows.items() if r.get("status") != "ok"]
    part = {n: str(r["error"])[:160] for n, r in rows.items() if r.get("status") == "ok" and r.get("error")}
    heads = src.get("news_feeds") or {}
    no_heads = heads.get("status") == "failed"
    notes, problem = [], None
    if down and len(down) == len(rows):
        problem = (f"none of the official lists ({', '.join(down)}) answered for the list of {today}: an order of a regulator since the last "
                   "good read is not on it")
    else:
        notes += [f"the official list of {n} did not answer for the list of {today} ({str(rows[n].get('error'))[:160]}): a new order of {n} is not on it"
                  for n in down]
    notes += [f"the official list of {n} was read only in part for the list of {today}: {why}" for n, why in part.items()]
    if no_heads:
        notes.append(f"no headline feed answered for the list of {today}: a red flag that only a news website has is not on it")
    return {"state": "PROBLEM" if problem else "AMBER" if notes else "OK", "down": down, "in_part": sorted(part), "headlines": not no_heads}, problem, notes


QUALITY_OLD_DAYS = 35            # five weekly downloads in a row that did not work


def quality_snapshot_check(latest) -> tuple[dict, list[str]]:
    """SW-2 (G040): -> ({"state": OK | AMBER, "pending_review", "unreviewed"}, notes) from latest.json
    pipeline_status.sources.quality_lists (pending_review / unreviewed, written by the engine's select_snapshot)."""
    q = _sources(latest).get("quality_lists")
    q = q if isinstance(q, dict) else {}
    pend = q.get("pending_review") if isinstance(q.get("pending_review"), dict) else None
    unrev = q.get("unreviewed") is True
    notes = []
    if unrev:
        notes.append("QUALITY_SNAPSHOT_UNREVIEWED: a changed quality list passed every check and is in use without a review "
                     "- 7 days passed (D163) or the reviewed one went stale (ST7-10); merging its copy PR removes the mark")
    if pend and not unrev:
        notes.append(f"NEW_QUALITY_SNAPSHOT_PENDING_REVIEW: {pend.get('snapshot')} (effective "
                     f"{pend.get('effective_from')}) waits for review (merging its copy PR, ST8-4); the reviewed "
                     "snapshot stays in use until then, or for 7 days (D163)")
    # last audit 1, LA08-4: the weekly download says in its own log only that it failed; five months later the Buys would stop
    seen, made = str(q.get("verified_on") or q.get("snapshot") or "")[:10], _ts((latest or {}).get("generated_at_ist")) if q else None
    old = (made.astimezone(IST).date() - dt.date.fromisoformat(seen)).days if seen and made else 0
    if old > QUALITY_OLD_DAYS:
        notes.append(f"QUALITY_LISTS_NOT_RENEWED: the last good download of NSE's quality lists is of {seen}, {old} days ago; seven months "
                     "after it no share has a rank and there is no Buy")
    return {"state": "AMBER" if notes else "OK", "pending_review": (pend or {}).get("snapshot"),
            "unreviewed": unrev, "last_download": seen or None}, notes


def streak_check(latest) -> tuple[dict, list[str]]:
    """G153 health part (AR-A10, D139 (2)): reads latest.json algo.streak_alarms (written by engine/algo/subledger.py
    view(): one STRATEGY_STREAK row per sub-ledger whose streak level is AMBER (above the backtest p95) or RED (above
    the backtest worst)). -> ({"state", "alarms" | "reason"}, notes).
      NOT_APPLICABLE  no algo.streak_alarms block, or no paper sub-ledger started yet (today's state);
      NOT_CHECKED     the sub-ledgers failed this run (algo.subledgers_status failed) - an empty list proves nothing;
      AMBER           any AMBER or RED alarm (the alarm's own level is kept per row);
      OK              sub-ledgers running, no alarm.
    Watch only: never a problem (never red, never a hold); the strategy's status is never touched (Jay decides)."""
    algo = latest.get("algo") if isinstance(latest, dict) else None
    al = algo.get("streak_alarms") if isinstance(algo, dict) else None
    if not isinstance(al, list):
        return {"state": "NOT_APPLICABLE", "reason": "no algo.streak_alarms block in latest.json "
                                                     "(no paper sub-ledger written yet)"}, []
    sst = algo.get("subledgers_status") if isinstance(algo.get("subledgers_status"), dict) else {}
    if sst.get("status") == "failed":
        why = f"the paper sub-ledgers failed this run: {sst.get('error') or 'no reason given'}"
        return {"state": "NOT_CHECKED", "reason": why}, [f"strategy losing streaks not checked: {why} (G153)"]
    subs = [s for s in algo.get("subledgers") or [] if isinstance(s, dict)]
    rows = [{"strategy": a.get("strategy"), "level": a.get("level"),
             "current_losing_streak": a.get("current_losing_streak"),
             "backtest_p95_losing_streak": a.get("backtest_p95_losing_streak"),
             "backtest_max_losing_streak": a.get("backtest_max_losing_streak")}
            for a in al if isinstance(a, dict) and a.get("code") == "STRATEGY_STREAK" and a.get("level") in ("AMBER", "RED")]
    if not rows and not any(s.get("status") not in (None, "NOT_STARTED") for s in subs):
        return {"state": "NOT_APPLICABLE", "reason": "no paper sub-ledger started yet"}, []
    notes = [f"STRATEGY_STREAK {r['level']} {r['strategy']}: {r['current_losing_streak']} losing paper trades in a row "
             f"(backtest p95 {r['backtest_p95_losing_streak']}, worst {r['backtest_max_losing_streak']}) - watch only: "
             "the strategy's status is unchanged, no hold; Jay decides (G153)" for r in rows]
    return {"state": "AMBER" if rows else "OK", "alarms": rows}, notes


DEMERGER_AMBER_WEEKLY_CHECKS = 4


def weekly_checks_since(ex: dt.date, asof: dt.date, holidays: set) -> int:
    """Weekly checks (the last NSE session of each week) dated on or after `ex` and on or before `asof`."""
    n, d = 0, ex
    while d <= asof:
        if is_session(d, holidays):
            nxt, last = d + dt.timedelta(days=1), True
            while nxt.isocalendar()[:2] == d.isocalendar()[:2]:
                if is_session(nxt, holidays):
                    last = False
                    break
                nxt += dt.timedelta(days=1)
            n += last
        d += dt.timedelta(days=1)
    return n


def demerger_flags(latest, holidays: set) -> dict:
    """-> {"state": OK | AMBER, "held": [{symbol, ex_date, weekly_checks}]} from latest.json: model holdings (a WATCH
    DATA action) whose watchlist row carries 'DEMERGER_UNADJUSTED_REVIEW <ex-date>' (G001 phase 1)."""
    doc = latest if isinstance(latest, dict) else {}
    try:
        asof = dt.date.fromisoformat(str(doc.get("data_asof") or "")[:10])
    except ValueError:
        return {"state": "OK", "held": []}
    held_data = {a.get("symbol") for a in doc.get("actions") or [] if isinstance(a, dict)
                 and a.get("action") == "WATCH" and a.get("rule") == "DATA"}
    out = []
    for w in doc.get("watchlist") or []:
        if not isinstance(w, dict) or w.get("symbol") not in held_data:
            continue
        for f in w.get("flags") or []:
            parts = str(f).split()
            if parts and parts[0] == "DEMERGER_UNADJUSTED_REVIEW" and len(parts) > 1:
                try:
                    ex = dt.date.fromisoformat(parts[1])
                except ValueError:
                    continue
                out.append({"symbol": w["symbol"], "ex_date": parts[1],
                            "weekly_checks": weekly_checks_since(ex, asof, holidays)})
    out.sort(key=lambda h: (h["symbol"], h["ex_date"]))
    amber = any(h["weekly_checks"] > DEMERGER_AMBER_WEEKLY_CHECKS for h in out)
    return {"state": "AMBER" if amber else "OK", "held": out}


# ---------------------------------------------------------------- 08-12: a hand-kept constant that is about to end
CONSTANT_WARN_DAYS = (14, 3)                 # Jay is mailed once at each of these many days before the end date
OPTIONAL_FAMILY = "fund_charges"             # last audit 1, LA08-8: Jay may leave it alone (README.md 5.2 part C), so it never turns a day red


def constants_ending(rows, today: dt.date) -> tuple[list[dict], list[str]]:
    """(problems, notes) for the constants of engine/ops/expiry.py report() whose last day is at most 14 days away: one
    problem per end date, naming its keys. The NSE holiday list is only a note (B4-7), while next year's is missing, and so are
    the optional fund charges (LA08-8)."""
    ends: dict[str, list] = {}
    keys, notes = {str(x.get("key")) for x in rows or []}, []
    for x in rows or []:
        if not x.get("end") or x.get("expired") or x.get("history"):
            continue
        if not 0 <= (dt.date.fromisoformat(x["end"]) - today).days <= max(CONSTANT_WARN_DAYS):
            continue
        if x.get("family") == OPTIONAL_FAMILY:
            notes.append(f"optional: {x['key']} ends on {x['end']}; after that day only the line on fund fees is blank")
        elif x.get("family") != "holiday_list":
            ends.setdefault(x["end"], []).append(x)
        elif f"nse_holidays_{int(x['end'][:4]) + 1}" not in keys:
            notes.append(f"the NSE holiday list for {int(x['end'][:4]) + 1} is not in engine/config/nse_holidays.json yet; "
                         "add it from NSE's own circular (08-12, G052)")
    probs = []
    for end, xs in sorted(ends.items()):
        files = ", ".join(sorted({str(x.get("source_file")) for x in xs}))
        probs.append({**_prob("OPERATIONAL", "constants_ending", f"renew by {dt.date.fromisoformat(end):%-d %b %Y}: "
                              f"{', '.join(sorted(str(x['key']) for x in xs))} ({files}); after that day the numbers they "
                              "feed are blocked until a new dated entry from the official source is added"),
                      "end": end, "level": min(d for d in CONSTANT_WARN_DAYS
                                               if (dt.date.fromisoformat(end) - today).days <= d)})
    return probs, notes


# ---------------------------------------------------------------- G088: the previous weekday in a year the list does not cover
def store_confirms_session(day: dt.date, manifest, md_subject, index_dates=None) -> bool:
    """The VERIFIED-OK price store proves that `day` was an NSE session: its target_session is that day, or it holds a
    NIFTY 50 index bar dated that day (G088; the same day too since audit finding 08-6)."""
    if "VERIFIED-OK" not in (md_subject or ""):
        return False
    tgt = str(manifest.get("target_session") or "")[:10] if isinstance(manifest, dict) else ""
    return tgt == day.isoformat() or (index_dates is not None and day.isoformat() in {str(x)[:10] for x in index_dates})


def previous_session_check(today: dt.date, *, holidays: set, list_years, logs: list[dict], runs: list[dict], manifest,
                           md_subject, index_dates=None, reader_switch=None) -> dict:
    """-> {"state", "date", "detail", "note"} for the weekday before `today` (listed holidays skipped).
    NOT_APPLICABLE  the year is covered by the VERIFIED list (or list_years is None: every year treated as covered,
                    G087) - the day's own morning check already ruled on it.
    OK              the store shows it was a session and its morning run succeeded.
    PROBLEM         the store shows it was a session (VERIFIED-OK head with target_session = that day, or a NIFTY 50
                    index bar dated that day) and no morning run succeeded that day.
    NOT_A_SESSION   the NSE MCP evidence (schedule_guard.mcp_no_session_evidence) says it had no session.
    UNCONFIRMED_SESSION  the store neither shows a session nor a holiday for it: still only a note."""
    from ops.schedule_guard import mcp_no_session_evidence
    prev = today - dt.timedelta(days=1)
    for _ in range(10):
        if is_session(prev, holidays):
            break
        prev -= dt.timedelta(days=1)
    out = {"state": "NOT_APPLICABLE", "date": prev.isoformat(), "detail": "", "note": None}
    if list_years is None or prev.year in {int(y) for y in list_years}:
        return out
    if store_confirms_session(prev, manifest, md_subject, index_dates):
        mo_ok = [x for x in logs if x["mode"] == "morning" and x["status"] == "success" and x["date"] == prev.isoformat()]
        out["state"] = "OK" if mo_ok else "PROBLEM"
        out["detail"] = (f"morning list of {prev} " + ("published" if mo_ok else
                         f"missing (session confirmed by the NSE MCP store; no VERIFIED NSE holiday list for "
                         f"{prev.year}) (G088)"))
        sw = reader_switch if isinstance(reader_switch, dict) else load_reader_switch()
        rr = [x["status"] for x in runs if x["date"] == prev.isoformat()]
        if not any(st in READER_OK + READER_NOTE_ONLY for st in rr) and not claude_free_today(sw, prev):
            out["note"] = (f"reader {prev}: " + (f"last status {rr[-1]}" if rr else "no run recorded")
                           + " (session confirmed by the NSE MCP store, G088)")
        return out
    ev = mcp_no_session_evidence(prev, manifest, md_subject or "", {int(y) for y in list_years},
                                 {d for d in holidays}, index_dates=index_dates)
    if ev:
        out.update(state="NOT_A_SESSION", detail=ev[1])
    else:
        out.update(state="UNCONFIRMED_SESSION",
                   detail=f"{prev} may be an unlisted holiday: the store neither shows it as a session nor says it was not")
    return out


# ---------------------------------------------------------------- G092: month-to-date GitHub Actions minutes
# GitHub Free: $12 a month of included Actions usage. Every job's time is rounded UP to a whole minute, then priced
# by its runner: ubuntu-slim $0.002 a minute (SKU actions_linux_slim), every other Linux label $0.006 (actions_linux);
# an unknown label uses the higher $0.006 (fail-safe for the guard). Source: docs.github.com/en/billing/reference/
# actions-runner-pricing, read 13 Dec 2026; plan/Gaps_list.md G092 / G116, register D81. The per-run timing API
# returns billable 0 (GitHub closed the workflow usage endpoints), so the minutes come from the jobs API. The
# billing month is GitHub's own calendar month (UTC). Money is kept in whole thousandths of a dollar (no float drift).
ACTIONS_RATE_MILLI_USD = {"ubuntu-slim": 2}
ACTIONS_DEFAULT_RATE_MILLI_USD = 6
ACTIONS_BUDGET_USD = Decimal("12")
ACTIONS_NOTE_PERCENTS = (75, 90)
ACTIONS_MAX_NEW_RUNS_PER_CHECK = 60          # jobs-API calls per health record; the cache catches up on the next one
ACTIONS_API_TIMEOUT_S = 20
ACTIONS_CACHE_DIR = "actions_minutes"


def job_rate_milli_usd(job: dict) -> int:
    """Thousandths of a dollar per billable minute for a job, from its runner labels."""
    labels = job.get("labels") if isinstance(job, dict) else None
    for lab, rate in ACTIONS_RATE_MILLI_USD.items():
        if isinstance(labels, list) and lab in labels:
            return rate
    return ACTIONS_DEFAULT_RATE_MILLI_USD


def _ts(x) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def job_billable_minutes(job: dict) -> int | None:
    """Whole minutes GitHub bills for one job: its duration rounded UP, at least 1 for a job that ran. None for a job
    that never ran (skipped, or no start / end time)."""
    if not isinstance(job, dict) or job.get("conclusion") == "skipped":
        return None
    s, e = _ts(job.get("started_at")), _ts(job.get("completed_at"))
    if s is None or e is None or e < s:
        return None
    return max(1, math.ceil((e - s).total_seconds() / 60))


def month_of(t: dt.datetime) -> str:
    """The billing month 'YYYY-MM' (UTC) a timestamp belongs to."""
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m")


def month_to_date_minutes(jobs, month: str, budget: Decimal = ACTIONS_BUDGET_USD) -> dict:
    """Pure (offline-testable): jobs = job objects as the Actions jobs API returns them (id, run_id, labels,
    conclusion, started_at, completed_at; any runs). Every job that started in `month` and ran counts its own
    duration rounded UP to a whole minute, priced by its runner label. -> totals_from_runs(...) plus "jobs_counted"
    and "jobs_not_run"."""
    by_run: dict[str, dict] = {}
    counted = skipped = 0
    for j in jobs or []:
        m = job_billable_minutes(j)
        st = _ts(j.get("started_at")) if isinstance(j, dict) else None
        if m is None or st is None:
            skipped += 1
            continue
        if month_of(st) != month:
            continue
        counted += 1
        e = by_run.setdefault(str(j.get("run_id")), {"minutes": 0, "milli_usd": 0})
        e["minutes"] += m
        e["milli_usd"] += m * job_rate_milli_usd(j)
    return totals_from_runs(by_run, month, budget, jobs_counted=counted, jobs_not_run=skipped)


def totals_from_runs(by_run: dict, month: str, budget: Decimal = ACTIONS_BUDGET_USD, **extra) -> dict:
    """by_run = {run id: {"minutes", "milli_usd"}} -> the month's totals: rounded minutes, dollars, % of the $12."""
    minutes = sum(int(v["minutes"]) for v in by_run.values())
    milli = sum(int(v["milli_usd"]) for v in by_run.values())
    cost = Decimal(milli) / 1000
    return {"month": month, "minutes": minutes, "cost_usd": float(cost), "budget_usd": float(budget),
            "percent_of_budget": float(round(cost / budget * 100, 1)), "runs_counted": len(by_run),
            **extra, "by_run": {k: dict(v) for k, v in by_run.items()}}


PUBLIC_FREE_TEXT = "public repo - standard runners are free (D87)"


def minutes_notes(block: dict) -> list[str]:
    """Amber notes (never a problem) at 75% and 90% of the monthly allowance; one note, the highest level reached.
    G280 (AR-O33): the allowance applies ONLY to a private repo. Public (D87) = one line, no money note (so the ST8-3
    75% hold can never be tripped); visibility unknown (or not in the block) = say so, not priced, no hold."""
    if not isinstance(block, dict):
        return []
    if block.get("minutes") is None:
        return [f"Actions minutes not counted this time: {block.get('reason') or 'unknown reason'}"]
    vis = block.get("repo_visibility")
    if vis == "public":
        return [f"GitHub Actions: {block['minutes']} minutes this month; {PUBLIC_FREE_TEXT}"]
    if vis != "private":
        why = block.get("visibility_reason")
        return [f"GitHub Actions: {block['minutes']} minutes this month; repository visibility unknown"
                + (f" ({why})" if why else "") + " - not priced, no hold (G280)"]
    cost, budget = Decimal(str(block["cost_usd"])), Decimal(str(block["budget_usd"]))
    hit = [p for p in ACTIONS_NOTE_PERCENTS if cost * 100 >= budget * p]
    out = []
    if hit:
        out.append(f"GitHub Actions: {block['minutes']} minutes this month (${cost:.2f} of ${budget:.0f}, "
                   f"{block['percent_of_budget']}%): over {max(hit)}% of the included allowance - Actions stop when it "
                   f"is used up (no payment method, D81)")
    if block.get("complete") is False:
        out.append("Actions minutes are still being counted run by run; the figure is a floor until the next record")
    return out


def _attempt(d: dict) -> int:
    """G161: the run_attempt of a run / job / cache entry (the cache stores "attempt"); missing or bad = 1."""
    try:
        return max(int(d.get("run_attempt") or d.get("attempt") or 1), 1)
    except (TypeError, ValueError):
        return 1


def collect_actions_minutes(now: dt.datetime, repo: str, fetch, cache: dict | None, token: str = "") -> tuple[dict, dict]:
    """Month-to-date minutes by the jobs API with an incremental cache. fetch(path) -> parsed JSON (raises on any
    fault); cache = {"month", "runs": {run id: minutes}} from actions_minutes/<month>.json (None / other month =
    start again). -> (block, cache to write). Fails soft: any fault gives minutes None + reason (the cache keeps what
    was counted); the token never appears in the text."""
    month = month_of(now)
    runs_c = dict(cache.get("runs") or {}) if isinstance(cache, dict) and cache.get("month") == month else {}
    new_cache = {"schema": "actions_minutes 1", "month": month, "runs": runs_c}
    try:
        first = dt.datetime.strptime(month + "-01", "%Y-%m-%d").date() - dt.timedelta(days=1)
        new_runs, page, more = [], 1, True
        while more and page <= 20:
            doc = fetch(f"repos/{repo}/actions/runs?per_page=100&page={page}&created=%3E%3D{first.isoformat()}")
            batch = doc.get("workflow_runs") or []
            # G161 (AR-O28): a run is read again when its run_attempt grew past the cached one (no attempt = 1)
            new_runs += [r for r in batch if r.get("status") == "completed"
                         and (str(r.get("id")) not in runs_c or _attempt(r) > _attempt(runs_c[str(r.get("id"))]))]
            more = len(batch) == 100
            page += 1
        complete, done = True, 0
        for r in sorted(new_runs, key=lambda x: str(x.get("created_at"))):
            if done >= ACTIONS_MAX_NEW_RUNS_PER_CHECK:
                complete = False
                break
            jobs, jp = [], 1
            while jp <= 5:
                jd = fetch(f"repos/{repo}/actions/runs/{r['id']}/jobs?per_page=100&filter=all&page={jp}")
                jobs += jd.get("jobs") or []
                if len(jd.get("jobs") or []) < 100:
                    break
                jp += 1
            old = runs_c.get(str(r["id"]))
            if old:        # only the jobs of the attempts not counted yet (filter=all lists every attempt)
                jobs = [j for j in jobs if _attempt(j) > _attempt(old)]
            t = month_to_date_minutes(jobs, month)
            entry = {"minutes": t["minutes"] + (int(old["minutes"]) if old else 0),
                     "milli_usd": round(t["cost_usd"] * 1000) + (int(old["milli_usd"]) if old else 0)}
            if _attempt(r) > 1:
                entry["attempt"] = _attempt(r)       # kept only above 1: an old entry without it = attempt 1
            runs_c[str(r["id"])] = entry
            done += 1
        block = totals_from_runs(runs_c, month, complete=complete)
        block["source"] = "GitHub Actions jobs API, each job rounded up to a whole minute"
        return block, new_cache
    except Exception as e:  # noqa: BLE001 - fail soft: the health check must never break on this
        why = f"{type(e).__name__}: {e}"[:200]
        if token:
            why = why.replace(token, "***")
        return ({"month": month, "minutes": None, "reason": why, "runs_counted": len(runs_c)}, new_cache)


def github_json_fetcher(token: str):
    """-> fetch(path) for api.github.com with the workflow's own token (actions: read). The token only goes into the
    Authorization header, never into a URL or a message."""
    def fetch(path: str):
        req = urllib.request.Request("https://api.github.com/" + path.lstrip("/"), headers={
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "marketmind-health-check"})
        with urllib.request.urlopen(req, timeout=ACTIONS_API_TIMEOUT_S) as r:        # noqa: S310 - fixed https host
            return json.loads(r.read().decode("utf-8"))
    return fetch


def repo_visibility(repo: str, fetch, token: str = "") -> tuple[str, str | None]:
    """G280: 'public' | 'private' | 'unknown' from the REST repo endpoint (GET repos/<owner>/<repo>, readable with the
    job's own token; `visibility` first, else the `private` boolean; GitHub Enterprise 'internal' is billed like
    private). -> (visibility, reason when unknown). Never raises; the token never appears in the reason."""
    if not repo:
        return "unknown", "no repository name"
    try:
        doc = fetch(f"repos/{repo}")
        v = doc.get("visibility") if isinstance(doc, dict) else None
        if v in ("public", "private"):
            return v, None
        if v == "internal":
            return "private", None
        p = doc.get("private") if isinstance(doc, dict) else None
        if isinstance(p, bool):
            return ("private" if p else "public"), None
        return "unknown", "the repo endpoint gave no visibility field"
    except Exception as e:  # noqa: BLE001 - fail soft: unknown visibility = no money note, no hold
        why = f"{type(e).__name__}: {e}"[:200]
        return "unknown", (why.replace(token, "***") if token else why)


def actions_minutes_block(now: dt.datetime, cache_root, repo: str | None = None, token: str | None = None,
                          fetch=None) -> dict | None:
    """The block for the record, with the cache read from and written to <cache_root>/actions_minutes/<month>.json
    (the daily-log clone). None = not requested (no cache_root). No token / repo = minutes None + reason.
    G280: the block also carries repo_visibility (public / private / unknown) and budget_applies (True only for a
    private repo: only there is the $12 allowance a limit; D87)."""
    if not cache_root:
        return None
    repo = repo or os.environ.get("GITHUB_REPOSITORY") or ""
    token = token if token is not None else (os.environ.get("GITHUB_TOKEN") or os.environ.get("TOKEN") or "")
    month = month_of(now)
    path = Path(cache_root) / ACTIONS_CACHE_DIR / f"{month}.json"
    if fetch is None:
        if not token or not repo:
            return {"month": month, "minutes": None, "reason": "no token or repository in the environment",
                    "repo_visibility": "unknown", "budget_applies": False}
        fetch = github_json_fetcher(token)
    vis, vis_why = repo_visibility(repo, fetch, token)
    block, new_cache = collect_actions_minutes(now, repo, fetch, read_json(path), token)
    block["repo_visibility"], block["budget_applies"] = vis, vis == "private"
    if vis_why:
        block["visibility_reason"] = vis_why
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(new_cache, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    except OSError:
        pass
    return block


# ---------------------------------------------------------------- OH-2 G008: the reader slot (`reader_alert`)
def reader_name(kind) -> str | None:
    """runs.log kind -> which reader wrote the line: claude_session = the Claude 09:30 task, gemini_script = the Gemini
    reader (D93; the edition's own runs.log from GR-4)."""
    return {"claude_session": "claude", "gemini_script": "gemini"}.get(kind)


def build_reader_slot(now: dt.datetime, *, runs: list[dict], holidays: set, trigger: str | None = None,
                      reader_switch: dict | None = None, list_years: set | None = None, unread=()) -> dict:
    """G008 (D64 item 7): the record of slot reader_1030 - ONLY today's line in news-facts runs.log (the edition's
    file, whichever reader wrote it). From READER_ALERT_DUE on, on a session day: READ / OK / PARTIAL = OK; NO_PAPERS = a note;
    FAILED or no line = OPERATIONAL (red, GitHub e-mails Jay). Before it = PENDING. Claude-free mode (B4-8) and a
    weekday of a year the holiday list does not cover (AUD-B-05) are notes, as in the daily record's reader check."""
    now = now.astimezone(IST)
    today = now.date()
    problems, notes = [], []
    due = f"{READER_ALERT_DUE:%H:%M}"
    rr = [x for x in runs if x["date"] == today.isoformat()]
    last = rr[-1] if rr else None
    status = last["status"] if last else None
    chk = {"state": None, "date": today.isoformat(), "due_ist": due,
           "last_status": status, "reader": reader_name(last["kind"]) if last else None,
           "runs": [x["status"] for x in rr][-5:]}
    session_today = is_session(today, holidays)
    if not session_today:
        chk["state"] = "NOT_A_SESSION"
    elif status in READER_OK:
        chk["state"] = "OK"
    else:
        sw = reader_switch if isinstance(reader_switch, dict) else load_reader_switch()
        if sw.get("note"):
            notes.append(sw["note"])
        unconfirmed = list_years is not None and today.year not in {int(y) for y in list_years}
        if claude_free_today(sw, today):
            chk["state"] = "CLAUDE_FREE"
            notes.append(f"reader slot {due} {today}: reader not expected (news_reader.json reader_expected) - "
                         "newspapers MISSING, expected")
        elif status in READER_NOTE_ONLY:
            chk["state"] = "NO_PAPERS"
            notes.append(f"reader slot {due} {today}: NO_PAPERS (no newspaper uploaded to Drive; news shows MISSING)")
        elif now < dt.datetime.combine(today, READER_ALERT_DUE, IST):
            chk["state"] = "PENDING"
        elif last is None and "news-facts" in unread:
            chk["state"] = "NOT_CHECKED"
            notes.append(unread_note("news-facts"))
        elif unconfirmed:
            chk["state"] = "UNCONFIRMED_SESSION"
            notes.append(f"reader slot {due} {today}: no news facts; {today} is a weekday of {today.year}, which the "
                         "VERIFIED NSE holiday list does not cover - maybe an unlisted holiday (AUD-B-05)")
        else:
            chk["state"] = "PROBLEM"
            problems.append(_prob("OPERATIONAL", "reader_1030",
                                  f"no news facts by {due} (D64): news-facts runs.log "
                                  + (f"last status {status} for {today}" if status else f"has no line for {today}")
                                  + "; the reader may still be reading, or no paper came in time. The list is published "
                                    "without news facts and again when they come."))
    ops = [x for x in problems if x["class"] == "OPERATIONAL"]
    return {"schema": SCHEMA, "checked_ist": now.isoformat(timespec="seconds"), "trigger": trigger,
            "slot": "reader_1030", "expected_session": None, "session_today": session_today,
            "checks": {"reader_1030": chk}, "problems": problems, "notes": notes, "operational": len(ops),
            "dev_gaps": len(problems) - len(ops), "ok": not ops, "actions_minutes": None}


# ---------------------------------------------------------------- OH-2 G085: did the outside timer start each slot?
# One row per trigger of .github/scripts/outside_timer.gs: (slot, workflow file, run-title marker, days, window start,
# window end) in IST. nearMinute is +/-15 minutes, plus 5 minutes of slack each side; the three morning slots are one-off
# triggers at the exact times of day_times.json (morningPlan), here with 20 minutes of slack. "weekday" = Mon-Fri (the timer does not know NSE holidays; the workflows' gates do).
TIMER_SLOTS = (
    ("market_data_main", "market_data.yml", "market-data trigger timer", "weekday", (18, 45), (19, 25)),
    ("market_data_retry", "market_data.yml", "market-data trigger timer", "weekday", (21, 45), (22, 25)),
    ("market_data_early", "market_data.yml", "market-data trigger timer", "weekday", (6, 10), (6, 50)),        # P12-3
    ("morning_backup", "daily_run.yml", "mode morning trigger timer", "weekday", plus(T["backup"], -2), plus(T["backup"], 20)),
    ("weekly_saturday", "daily_run.yml", "mode weekly trigger timer", "saturday", (8, 45), (9, 25)),
    ("health_check", "health_check.yml", "trigger timer slot daily", "weekday", plus(T["health_check"], -2), plus(T["health_check"], 20)),
    ("reader_alert", "health_check.yml", "trigger timer slot reader_1030", "weekday", plus(T["reader_alert"], -2), plus(T["reader_alert"], 20)),
    ("filings_night", "filings_fetch.yml", "trigger timer", "weekday", (21, 10), (21, 50)),        # 08-2 / 10-1, D159
    ("filings_late", "filings_fetch.yml", "trigger timer", "weekday", (22, 55), (23, 55)),        # 23:45 with the script of 2 Jan 2027, 23:15 before it
)
# The times of these come from day_times.json, which may have changed since an earlier day (LA08-7): such a day only has to have the run.
# On the day itself the window counts.
DAY_TIME_SLOTS = frozenset({"morning_backup", "health_check", "reader_alert"})
TIMER_LOOKBACK_DAYS = 3          # Monday morning still sees Friday's late slots; older occurrences are NOT_RECENT
TIMER_PROJECT = "MarketMind timer"


def _slot_day(days: str, d: dt.date) -> bool:
    return d.weekday() < 5 if days == "weekday" else d.weekday() == 5


def _run_ist(r: dict) -> dt.datetime | None:
    t = _ts(r.get("created_at")) if isinstance(r, dict) else None
    return t.astimezone(IST) if t else None


def timer_slots_check(now: dt.datetime, runs: list[dict]) -> tuple[dict, list[str]]:
    """Pure (G085). For each slot: its latest occurrence (on its own days) whose window has closed by `now`; OK when a
    run of its workflow titled with the slot's marker was created inside the window, MISSING otherwise (a note, never
    red: GitHub's cron fallback still runs), NOT_RECENT when that occurrence is more than TIMER_LOOKBACK_DAYS back."""
    now = now.astimezone(IST)
    rows, notes = [], []
    for slot, wf, marker, days, (h1, m1), (h2, m2) in TIMER_SLOTS:
        for back in range(8):
            d = now.date() - dt.timedelta(days=back)
            start = dt.datetime.combine(d, dt.time(h1, m1), IST)
            end = dt.datetime.combine(d, dt.time(h2, m2), IST)
            if _slot_day(days, d) and end <= now:
                break
        if back and slot in DAY_TIME_SLOTS:
            (h1, m1), (h2, m2) = (0, 0), (23, 59)
            start, end = dt.datetime.combine(d, dt.time(0, 0), IST), dt.datetime.combine(d, dt.time(23, 59, 59), IST)
        row = {"slot": slot, "workflow": wf, "date": d.isoformat(), "window_ist": f"{h1:02d}:{m1:02d}-{h2:02d}:{m2:02d}",
               "state": "NOT_RECENT", "run_id": None}
        if back <= TIMER_LOOKBACK_DAYS:
            hit = [r for r in runs or [] if isinstance(r, dict)
                   and str(r.get("path") or "").split("@")[0].endswith("/" + wf)
                   and marker in str(r.get("display_title") or "")
                   and (_run_ist(r) is not None and start <= _run_ist(r) <= end)]
            row.update(state="OK" if hit else "MISSING", run_id=hit[0].get("id") if hit else None)
            if not hit:
                # G281 (AR-O34): not "the timer did not start it" - an older script dispatches some slots untitled
                notes.append(f"timer slot {slot} ({d} {row['window_ist']} IST, {wf}): no run titled '... {marker}' - an "
                             f"older timer script may be installed; re-paste .github/scripts/outside_timer.gs into the "
                             f"Apps Script project '{TIMER_PROJECT}' and check its Executions page (GitHub's cron "
                             f"fallback still runs) (G085, G281)")
        rows.append(row)
    state = "AMBER" if any(r["state"] == "MISSING" for r in rows) else "OK"
    return {"state": state, "slots": rows}, notes


TIMER_RUNS_PAGE = 100
TIMER_RUNS_MAX_PAGES = 5


def collect_timer_runs(now: dt.datetime, repo: str, fetch) -> tuple[list | None, str | None]:
    """The workflow_dispatch runs created in the last 4 days (the timer only dispatches), read page by page (100 a page,
    at most 5 pages) until a short page; the API's created= filter keeps older runs out (Q1b audit M9).
    -> (runs, None), or (None, reason) on any fault (fail soft)."""
    since = (now.astimezone(IST).date() - dt.timedelta(days=TIMER_LOOKBACK_DAYS + 1)).isoformat()
    runs: list = []
    try:
        for page in range(1, TIMER_RUNS_MAX_PAGES + 1):
            doc = fetch(f"repos/{repo}/actions/runs?event=workflow_dispatch&per_page={TIMER_RUNS_PAGE}"
                        f"&created=%3E%3D{since}" + (f"&page={page}" if page > 1 else ""))
            got = list(doc.get("workflow_runs") or [])
            runs.extend(got)
            if len(got) < TIMER_RUNS_PAGE:
                break
        return runs, None
    except Exception as e:  # noqa: BLE001 - the health check must never break on this
        return None, f"Actions API not readable ({type(e).__name__})"


# ---------------------------------------------------------------- OH-2 G089: the review record on daily-log
REVIEW_FILE = "review/issues.jsonl"
SESSION_CHECKS = ("market_data", "evening_run", "ledger_tag")
KEY_ALIAS = {"reader_1030": "reader"}                # the reader slot and the daily record's reader check: one issue a day
_FIX = re.compile(r"#\d+|\b[0-9a-f]{7,40}\b")        # a PR number or a commit hash
_RUN_ID = re.compile(r"\b\d{8,}\b")                  # a GitHub Actions run id
# G089 backfill (plan/Gaps_list.md G089, 13 Dec 2026): the 11 Dec 2026 failures. Only recorded facts; no verify run id
# is known, so both stay OPEN until Claude closes them with one.
BACKFILL = (
    {"id": "backfill-2026-12-11-ledger_tag", "key": "backfill ledger_tag 2026-12-11", "date": "2026-12-11",
     "check": "ledger_tag", "text": "ledger-tag step red in runs 48809360451 and 48816482014 (11 Dec 2026)",
     "investigate": "G089 backfill: the ledger-tag step failed on 11 Dec 2026", "fix": "PR #54"},
    {"id": "backfill-2026-12-11-morning_run", "key": "backfill morning_run 2026-12-11", "date": "2026-12-11",
     "check": "morning_run", "text": "morning list of 2026-12-11 not published",
     "investigate": "G089 backfill: the 09:30 reader did not run, so no morning run was dispatched (G005)", "fix": None},
)


def issue_key(prob: dict, rec: dict) -> tuple[str, str]:
    """-> (key, date). One issue per key, ever: a session-bound check is keyed by its session, previous_session by its
    day, a constant by its CONSTANT_OUT_OF_DATE_<KEY> name (one issue until renewed), every other check by the record's
    IST date."""
    c = KEY_ALIAS.get(prob.get("check"), prob.get("check"))
    day = str(rec.get("checked_ist") or "")[:10]
    if c in SESSION_CHECKS and rec.get("expected_session"):
        subj = str(rec["expected_session"])
        return f"{c} {subj}", subj
    if c == "previous_session":
        subj = str(((rec.get("checks") or {}).get("previous_session") or {}).get("date") or day)
        return f"{c} {subj}", subj
    if c == "constants_ending":
        return f"{c} {prob.get('end')}", str(prob.get("end"))
    if c == "constants":
        return f"{c} {str(prob.get('text') or '').split(':')[0]}", day
    return f"{c} {day}", day


def _load_review(path: Path) -> list:
    """Lines of review/issues.jsonl: a dict per good line, the raw text for a line that is not JSON (kept as it is)."""
    out = []
    for ln in (read_text(path) or "").splitlines():
        if not ln.strip():
            continue
        try:
            obj = json.loads(ln)
            out.append(obj if isinstance(obj, dict) else ln)
        except ValueError:
            out.append(ln)
    return out


def _write_review(path: Path, items: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join((json.dumps(x) if isinstance(x, dict) else x) + "\n" for x in items), encoding="utf-8")


def _issue(**kw) -> dict:
    base = {"id": None, "key": None, "date": None, "check": None, "text": None, "status": "OPEN", "opened_ist": None,
            "health_run": None, "investigate": None, "fix": None, "verify": None, "closed_ist": None}
    base.update(kw)
    return base


def review_update(root, rec: dict, now: dt.datetime, run_id: str | None = None) -> dict:
    """G089: open one issue per NEW OPERATIONAL problem of `rec` in <root>/review/issues.jsonl (seeding the 11 Dec
    backfill when the file is created), and add a note to `rec` for open issues older than 1 day. Adds rec["review"].
    Never raises: a file fault is a note (the health record itself must still be written)."""
    now = now.astimezone(IST)
    path = Path(root) / REVIEW_FILE
    try:
        existed = path.exists()
        items = _load_review(path)
        if not existed:
            items += [_issue(**b, opened_ist=now.isoformat(timespec="seconds"), backfill=True) for b in BACKFILL]
        keys = {x.get("key") for x in items if isinstance(x, dict)}
        opened = []
        for prob in rec.get("problems") or []:
            if prob.get("class") != "OPERATIONAL":
                continue
            key, day = issue_key(prob, rec)
            if key in keys:
                continue
            prefix = now.date().isoformat() + "-"
            n = 1 + sum(1 for x in items if isinstance(x, dict) and str(x.get("id") or "").startswith(prefix))
            iid = f"{prefix}{n:02d}"
            items.append(_issue(id=iid, key=key, date=day, check=prob.get("check"), text=prob.get("text"),
                                opened_ist=now.isoformat(timespec="seconds"), health_run=run_id))
            keys.add(key)
            opened.append(iid)
        if opened or not existed:
            _write_review(path, items)
    except OSError as e:
        rec.setdefault("notes", []).append(f"review record not written ({type(e).__name__}); G089")
        rec["review"] = {"file": REVIEW_FILE, "opened": [], "open": None, "open_over_1_day": []}
        return rec
    open_ = [x for x in items if isinstance(x, dict) and x.get("status") == "OPEN"]
    old = []
    for x in open_:
        t = _ts(x.get("opened_ist"))
        if t is not None and now - t > dt.timedelta(days=1):
            old.append(x)
    if old:
        rec.setdefault("notes", []).append(
            f"{len(old)} review issue(s) open for more than 1 day in daily-log {REVIEW_FILE}: "
            + "; ".join(f"{x.get('id')} ({x.get('check')} {x.get('date')})" for x in old)
            + " - Claude's next session closes each with investigate / fix (PR or commit) / verify (run id) (G089)")
    rec["review"] = {"file": REVIEW_FILE, "opened": opened, "open": len(open_),
                     "open_over_1_day": [x.get("id") for x in old]}
    return rec


def close_issue(root, iid: str, *, investigate: str, fix: str, verify: str, now: dt.datetime | None = None) -> dict:
    """Claude closes an issue: investigate (what was found), fix (a PR number '#N' or a commit hash), verify (text with
    the GitHub run id that proves it). ValueError on a missing or malformed field or an issue already closed; KeyError
    when the id is not in the file."""
    if not str(investigate or "").strip():
        raise ValueError("investigate is empty")
    if not _FIX.search(str(fix or "")):
        raise ValueError(f"fix must name a PR (#N) or a commit hash: {fix!r}")
    if not _RUN_ID.search(str(verify or "")):
        raise ValueError(f"verify must name the GitHub run id that proves the fix: {verify!r}")
    path = Path(root) / REVIEW_FILE
    items = _load_review(path)
    hit = [x for x in items if isinstance(x, dict) and x.get("id") == iid]
    if not hit:
        raise KeyError(iid)
    x = hit[0]
    if x.get("status") == "CLOSED":
        raise ValueError(f"{iid} is already closed")
    now = (now or dt.datetime.now(IST)).astimezone(IST)
    x.update(status="CLOSED", investigate=investigate.strip(), fix=fix.strip(), verify=verify.strip(),
             closed_ist=now.isoformat(timespec="seconds"))
    _write_review(path, items)
    return x


def alert_key(prob: dict, rec: dict) -> str:
    """08-7: '<check> <day or session>|<what is wrong>' - the same text for the same problem in every record of a day. A
    number in the text (a run id, a count) is no change; another cause is."""
    key, _ = issue_key(prob, rec)
    text = str(prob.get("text") or "")
    if prob.get("check") == "constants_ending":     # mailed once at 14 and once at 3 days before the end, not every day
        return f"{key}|{prob.get('level')} days"
    if key.startswith("reader "):                    # the reader slot and the daily check word one fault differently
        m = re.search(r"last status (\w+)", text)
        return f"{key}|{m.group(1) if m else 'no line'}"
    return key + "|" + re.sub(r"\d+", "#", text)


def alerts_told(root, now: dt.datetime, run_id=None) -> set:
    """The alert keys Jay was mailed today and that have stayed open since (from today's records on daily-log). A record of
    a run GitHub's bot started reached nobody (08-8); one of this same run (a push retried) is not a mail either; a
    check that was OK in between can alert again. A constant's end counts as told for its whole 14 days (08-12)."""
    told: set = set()
    for back in range(1, max(CONSTANT_WARN_DAYS) + 2):
        old = read_json(Path(root) / "health" / f"{(now.date() - dt.timedelta(days=back)).isoformat()}.json")
        for x in (old.get("records") or []) if isinstance(old, dict) else []:
            if isinstance(x, dict) and x.get("alert_mailed") is True:
                told |= {t for t in x.get("alerts") or [] if str(t).startswith("constants_ending ")}
    doc = read_json(Path(root) / "health" / f"{now.date().isoformat()}.json")
    for x in (doc or {}).get("records") or [] if isinstance(doc, dict) else []:
        if not isinstance(x, dict) or (run_id and str(x.get("run_id")) == str(run_id)):
            continue
        ok = {KEY_ALIAS.get(k, k) for k, v in (x.get("checks") or {}).items()
              if isinstance(v, dict) and v.get("state") == "OK"}
        told = {t for t in told if t.split(" ", 1)[0] not in ok}
        if x.get("alert_mailed") is True:
            told |= set(x.get("alerts") or [])
    return told


def mail_reaches_jay(env=None) -> bool:
    """GitHub mails a red run to the account that started it; a run started by a bot mails nobody (08-8)."""
    env = os.environ if env is None else env
    return not any(str(env.get(k) or "").endswith("[bot]") for k in ("GITHUB_ACTOR", "GITHUB_TRIGGERING_ACTOR"))


def append(path: Path, record: dict) -> dict:
    """health/<IST date>.json = {"schema", "date", "records": [...]}: one record per trigger, appended."""
    path = Path(path)
    doc = read_json(path)
    if not isinstance(doc, dict) or not isinstance(doc.get("records"), list):
        doc = {"schema": SCHEMA, "date": record["checked_ist"][:10], "records": []}
    doc["records"].append(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    return doc


def summary(rec: dict) -> list[str]:
    where = (f"expected session {rec['expected_session']}" if rec.get("slot", "daily") == "daily"
             else f"slot {rec['slot']}")
    lines = [f"HEALTH {'OK' if rec['ok'] else 'RED'}: {rec['operational']} operational problem(s), {rec['dev_gaps']} "
             f"dev gap(s); {where}; checked {rec['checked_ist']}"]
    for k, v in rec["checks"].items():
        if k == "timer_slots" and isinstance(v.get("slots"), list):
            lines.append(f"  {k}: state={v['state']}, " + ", ".join(f"{s['slot']}={s['state']}" for s in v["slots"]))
            continue
        if k == "strategy_streaks" and v.get("alarms"):
            lines.append(f"  {k}: state={v['state']}, " + ", ".join(
                f"{s['strategy']}={s['level']} {s['current_losing_streak']} (p95 {s['backtest_p95_losing_streak']}, "
                f"worst {s['backtest_max_losing_streak']})" for s in v["alarms"]))
            continue
        lines.append(f"  {k}: " + ", ".join(f"{a}={b}" for a, b in v.items() if b not in (None, [], "")))
    rv = rec.get("review")
    if isinstance(rv, dict):
        lines.append(f"  review: opened={','.join(rv.get('opened') or []) or 'none'}, open={rv.get('open')}")
    am = rec.get("actions_minutes")
    if isinstance(am, dict):
        vis = am.get("repo_visibility")
        if am.get("minutes") is None:
            txt = f"not counted ({am.get('reason')})"
        elif vis == "private":
            txt = (f"{am['minutes']} min this month (${am['cost_usd']:.2f} of ${am['budget_usd']:.0f}, "
                   f"{am['percent_of_budget']}%)")
        elif vis == "public":                                    # G280: free on a public repo (D87) - no price
            txt = f"{am['minutes']} min this month ({PUBLIC_FREE_TEXT})"
        else:
            txt = f"{am['minutes']} min this month (repository visibility unknown - not priced)"
        lines.append("  actions_minutes: " + txt)
    for p in rec["problems"]:
        lines.append(f"  {p['class']} {p['check']}: {p['text']}")
    for n in rec["notes"]:
        lines.append(f"  NOTE {n}")
    return lines


def close_main(argv) -> int:
    """`close-issue`: Claude closes a review issue in a daily-log clone (then commits and pushes it like any log)."""
    ap = argparse.ArgumentParser(prog="health_report.py close-issue", description="close a G089 review issue")
    ap.add_argument("--root", required=True, help="the daily-log clone (holds review/issues.jsonl)")
    ap.add_argument("--id", required=True)
    ap.add_argument("--investigate", required=True)
    ap.add_argument("--fix", required=True, help="PR number (#N) or commit hash")
    ap.add_argument("--verify", required=True, help="text with the GitHub run id that proves the fix")
    ap.add_argument("--now")
    a = ap.parse_args(argv)
    now = dt.datetime.fromisoformat(a.now).astimezone(IST) if a.now else None
    try:
        x = close_issue(a.root, a.id, investigate=a.investigate, fix=a.fix, verify=a.verify, now=now)
    except (ValueError, KeyError) as e:
        print(f"close-issue refused: {e}")
        return 2
    print(f"closed {x['id']} ({x['check']} {x['date']}): fix {x['fix']}, verify {x['verify']}")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "close-issue":
        return close_main(argv[1:])
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--daily-log")
    ap.add_argument("--news-facts-runs")
    ap.add_argument("--filings-runs", help="runs.log of branch filings-facts (read-only copy; AUD-A-07)")
    ap.add_argument("--md-manifest")
    ap.add_argument("--md-subject")
    ap.add_argument("--latest")
    ap.add_argument("--part2", help="latest_part2.json beside it (G400)")
    ap.add_argument("--run-status")
    ap.add_argument("--tags")
    ap.add_argument("--now")
    ap.add_argument("--trigger")
    ap.add_argument("--reader-config", help="news_reader.json with the B4-8 reader_expected switch (default: repo copy)")
    ap.add_argument("--filings-config", help="nse_filings_feeds.json with the G012 route_expected switch (default: repo copy)")
    ap.add_argument("--md-index-dates", help="file: one date per line, the NIFTY 50 index bars in the market-data store "
                                             "(G096 / G088; missing = not known)")
    ap.add_argument("--actions-minutes-root", help="daily-log clone: month-to-date Actions minutes are counted with the "
                                                    "cache <root>/actions_minutes/<YYYY-MM>.json (G092; needs a token)")
    ap.add_argument("--slot", choices=SLOTS, default="daily",
                    help="daily (the full record) | reader_1030 (G008: only today's news-facts line, red when missing)")
    ap.add_argument("--timer-slots", action="store_true",
                    help="G085: check every outside-timer slot through the Actions API (needs a token; actions: read)")
    ap.add_argument("--own-closes", help="the closes file of My money (audit #4 C5: only its date is read)")
    ap.add_argument("--own-navs", help="the fund NAV file of My money (its date)")
    ap.add_argument("--run-id", help="this health-check run's id, written on each review issue it opens (G089)")
    ap.add_argument("--append-to", required=True, help="folder (the daily-log clone): the record goes to "
                                                       "<folder>/health/<IST date>.json, review issues to "
                                                       "<folder>/review/issues.jsonl")
    a = ap.parse_args(argv)
    from decision.calendar import load_holidays
    from ops import expiry
    from ops.schedule_guard import expected_session_info
    now = dt.datetime.fromisoformat(a.now).astimezone(IST) if a.now else dt.datetime.now(IST)
    hdoc = load_holidays()
    hol = set((hdoc.get("dates") or {}).keys())
    # G087: no readable VERIFIED list -> list_years None (every year treated as covered, a missing run is RED), not
    # an empty set (which read as "no year covered" and turned every missing run into a note)
    years = {int(y) for y in (hdoc.get("years") or ())} if hdoc.get("status") == "ok" else None
    unread = {what for what, path in (("news-facts", a.news_facts_runs), ("filings-facts", a.filings_runs), ("tags", a.tags),
                                      ("market-data", a.md_manifest), ("market-data", a.md_subject))
              if path and not Path(path).exists()}
    if a.slot == "reader_1030":
        rec = build_reader_slot(now, runs=reader_runs(read_text(a.news_facts_runs)), holidays=hol, trigger=a.trigger,
                                reader_switch=load_reader_switch(a.reader_config), list_years=years, unread=unread)
        return _finish(a, now, rec)
    idx_text = read_text(a.md_index_dates)
    index_dates = {ln.strip()[:10] for ln in idx_text.splitlines() if ln.strip()} if idx_text is not None else None
    tags = {x.strip().split("refs/tags/")[-1].removesuffix("^{}") for x in (read_text(a.tags) or "").splitlines() if x.strip()}
    manifest, subject = read_json(a.md_manifest), (read_text(a.md_subject) or "").strip() or None
    expected, note = expected_session_info(now, manifest, subject or "", hdoc, index_dates)
    minutes = actions_minutes_block(now, a.actions_minutes_root)
    timer_runs, timer_reason = None, None
    if a.timer_slots:
        repo = os.environ.get("GITHUB_REPOSITORY") or ""
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("TOKEN") or ""
        if repo and token:
            timer_runs, timer_reason = collect_timer_runs(now, repo, github_json_fetcher(token))
        else:
            timer_reason = "no token or repository in the environment"
    own = None
    if a.own_closes and a.own_navs:
        docs = {"closes": read_json(a.own_closes), "navs": read_json(a.own_navs)}
        own = {k: d.get("asof") if isinstance(d, dict) else None for k, d in docs.items()}
    latest = read_json(a.latest)
    rec = build(now, expected=expected, holidays=hol, logs=daily_logs(a.daily_log),
                runs=reader_runs(read_text(a.news_facts_runs)), manifest=manifest,
                md_subject=subject, latest=latest,
                run_status=read_json(a.run_status), tags=tags, trigger=a.trigger,
                filings=filings_runs(read_text(a.filings_runs)), reader_switch=load_reader_switch(a.reader_config),
                filings_route=load_filings_route(a.filings_config),
                list_years=years, session_note=note, index_dates=index_dates, actions_minutes=minutes,
                timer_runs=timer_runs, timer_reason=timer_reason, constants=expiry.report(now.date(), quality=_sources(latest).get("quality_lists")),
                unread=unread, own_prices=own, part2=(read_json(a.part2) or {}) if a.part2 else None)
    return _finish(a, now, rec)


def _finish(a, now: dt.datetime, rec: dict) -> int:
    """Review issues (G089), then the record appended to health/<IST date>.json, the summary and the exit code (08-7: 1
    only for a problem Jay was not told about today)."""
    review_update(a.append_to, rec, now, run_id=a.run_id)
    told = alerts_told(a.append_to, now, a.run_id)
    for prob in [x for x in rec["problems"] if x["check"] == "constants_ending" and alert_key(x, rec) in told]:
        rec["problems"].remove(prob)                # told: from now on a note, so the record is not red for two weeks
        rec["notes"].append(prob["text"])
        rec["operational"] -= 1
    rec["ok"] = rec["operational"] == 0
    rec["run_id"] = a.run_id
    rec["alerts"] = [k for k in dict.fromkeys(alert_key(p, rec) for p in rec["problems"] if p["class"] == "OPERATIONAL")
                     if k not in told]
    rec["alert_mailed"] = bool(rec["alerts"]) and mail_reaches_jay()
    out = Path(a.append_to) / "health" / f"{now.date().isoformat()}.json"
    doc = append(out, rec)
    print("\n".join(summary(rec)))
    print(f"health record {len(doc['records'])} appended to {out}")
    if not rec["ok"] and not rec["alerts"]:
        print("every open problem was already mailed today: this run stays green (08-7)")
    return 1 if rec["alerts"] else 0


if __name__ == "__main__":
    sys.exit(main())
