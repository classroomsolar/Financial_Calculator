"""W2 reliable scheduling (Jay, 9 Dec 2026): which mode a daily-run trigger means, and whether a backup slot
should skip itself because the work it protects has already been done.

Timeline (PROJECT_MASTER section 3.1 and 5; GitHub cron is UTC, IST = UTC + 05:30). Batch O (D41, 10 Dec 2026):
the OUTSIDE TIMER (Google Apps Script in Jay's own Google account) dispatches each slot first, with input
trigger=timer; GitHub's own cron fires about 20 minutes later on an odd minute as the idempotent fallback. Both go
through the same gate, so two triggers for one slot do the work once (the second skips with success):
  slot                     timer (IST)      GitHub cron (UTC)   = IST
  market-data main         19:05 Mon-Fri    "57 13 * * 1-5"     19:27   skips when the expected session is published
  market-data retry        22:05 Mon-Fri    "57 16 * * 1-5"     22:27   same check
  market-data early        06:30 Mon-Fri    -                           same check (audit 1, P12-3): one more try before the
                                                                        list when all four of the evening failed
  market-data weekend      -                "33 2 * * 6", "27 13 * * 0", "3 2 * * 1" = Sat 08:03, Sun 18:57, Mon 07:33
                                                                        same check (07-1): work only when the week's last
                                                                        session is not VERIFIED-OK; outside the weekend
                                                                        span (up to the next session's 09:00) they skip
  daily-run morning backup `backup` Mon-Fri "25 3 * * 1-5"      08:55   skips when a morning run succeeded today (IST)
                                                                        or when it starts outside cron_from-15:30 IST
                                                                        (timer and retry: morning_from-15:30)
    more morning fallbacks (audit finding 08-1)  MORNING_FALLBACK_CRONS: 10:53, 11:07, 11:37, 12:07, 12:27 IST, and every
                           3 hours from 13:57 the day before to 07:57, because GitHub delivers a cron 6 to 20 hours late;
                           the same gate, so whichever arrives first inside the window builds a missing list
    The times named backup, morning_from and cron_from stand in website/data/day_times.json (Batch 1, D215): one
    switch there moves the whole morning chain (ops/day_times.py).
  daily-run weekly         09:05 Saturday   "57 3 * * 6"        09:27   skips when a weekly run succeeded this weekend,
                                                                        and outside Sat 00:00-Mon morning_from (AUD-B-07)
  daily-run    workflow_run     after every completed market-data run on main (success only) -> evening;
                                skips when an evening run already succeeded on the same store (same data_asof),
                                and when it starts inside morning_from-15:30 IST on an NSE session (AUD-A-03)
  market-data  gated triggers (both crons, timer) skip inside morning_from-15:30 IST on an NSE session (AUD-A-03);
               Jay's manual dispatch always runs. A manual evening dispatch in market hours runs but prints
               publish_latest=false: daily_run.yml then keeps latest.json (never replaces the morning list).
  daily-run    workflow_dispatch  input trigger: manual (Jay, default) and reader (gemini-import, after the
                                newspaper facts, D36; only reader_start-15:30 on a session, 05-12, LA09-13) never skip because of an earlier run; timer = the outside timer (gated like the cron of its
                                slot); retry = the automatic retry of a failed morning run (O.2, input attempt; gated
                                like the morning backup, so it never repeats a morning run that already succeeded).

How "already ran" is detected (both fail OPEN: when the evidence cannot be read, the run goes ahead - a second
run is harmless because the paper ledger de-duplicates order ids and fills, a missed run is not):
  * morning: the GitHub Actions API lists this workflow's runs (a success older than today's newest failed morning run does
    not count, audit 1, P3-2); every daily-run carries its mode in
    its run name ("daily-run mode morning", workflow `run-name:`), so a successful run named "mode morning"
    created today in IST at or after morning_from means the morning list is out. (A backup slot that GitHub
    delivers many hours late, e.g. at 02:00, must not count as the next day's morning run.)
  * evening: an evening run uses the market-data store as it is when it starts. A successful run named
    "mode evening" that STARTED after the store's last "market data VERIFIED-OK run N" commit (committer time;
    AUD-A-02b: later past-members or "market data pass N" commits on top do not count) has therefore used exactly
    the current store, i.e. the same data_asof -> skip. The 22:00 market-data backup that skips pushes nothing,
    so the evening run it triggers finds the earlier evening run and skips too.
  * market-data (both crons and the timer's dispatches, batch O): the store's head commit message carries VERIFIED-OK, its manifest target_session is on
    or after the expected session (engine definition: sources.nse_mcp.expected_session with the VERIFIED NSE
    holiday list and model.json data_ready_hour_ist, so a holiday expects the previous session) and nothing is
    pending -> skip. Symbols listed in the manifest's `no_bar_for_target` (fetched, but the source has no bar
    for them on that session) are done, up to the manifest's `no_bar_limit` (DATA-01). Anything else (verify
    failed, store behind, symbols pending, too many symbols without a bar, unreadable) -> run again; the
    backfill is resumable, so a re-run costs only what is missing.

CLI (used by .github/workflows/daily_run.yml and market_data.yml; prints key=value lines for $GITHUB_OUTPUT):
  python engine/ops/schedule_guard.py daily-gate --event E --schedule S --input-mode M --run-id ID
         [--trigger T] [--attempt N] [--runs runs.json] [--store-commit-time ISO] [--store-log FILE] [--now ISO]
  python engine/ops/schedule_guard.py market-data-gate --event E --schedule S [--trigger T]
         [--manifest manifest.json] [--head-subject TEXT] [--now ISO]
  python engine/ops/schedule_guard.py weekly-followup --manifest FILE --store-log FILE --runs runs.json [--now ISO]
         -> dispatch=true|false (07-1: market_data.yml job weekly-followup)
  python engine/ops/schedule_guard.py own-closes-check --file FILE [--now ISO]   -> keep=true|false (own_prices.yml)
  python engine/ops/schedule_guard.py publish-check --mode M [--now ISO] [--live-latest FILE --new-latest FILE]
         -> publish=true|false (AUD-B-04 market hours, G029 weekend + live FINAL close, G095 morning window; commit time)
  python engine/ops/schedule_guard.py needs-evidence --workflow daily|market-data --event E --schedule S
         [--trigger T] [--input-mode M]   -> prints yes / no (does the gate need the run list / the store head)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from ops.day_times import T  # noqa: E402 - the morning chain's clock times, one switch (D215)

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
MODES = ("morning", "evening", "weekly")

# daily_run.yml schedules (the strings must match the workflow exactly; test_schedule_guard checks it). Batch O:
# odd minutes, about 20 minutes AFTER the outside timer's slot (Apps Script nearMinute fires within +-15 minutes).
CRON_MORNING_BACKUP = "25 3 * * 1-5"   # 08:55 IST Mon-Fri (the timer comes first)
CRON_WEEKLY = "57 3 * * 6"             # 09:27 IST Saturday (timer 09:05)
# Audit finding 08-1 (21 Dec 2026): the 11:07 cron came 5h57 to 19h52 late on all 7 days (12-21 Dec), never inside the
# window, so the list hung on the outside timer's token alone. These slots together put at least one arrival inside
# cron_from-15:30 IST for ANY delay from none to 24 hours (test_schedule_guard); all skip when the list is already there.
MORNING_FALLBACK_CRONS = ("23,37 5 * * 1-5",            # 10:53, 11:07 IST Mon-Fri
                          "7,37,57 6 * * 1-5",          # 11:37, 12:07, 12:27 IST Mon-Fri
                          "27 2 * * 1-5",               # 07:57 IST Mon-Fri (arrives late)
                          "27 8,11,14,17,20,23 * * 0-4")  # 13:57, 16:57, 19:57, 22:57 IST the day before, 01:57, 04:57
DAILY_CRONS = {CRON_MORNING_BACKUP: "morning", CRON_WEEKLY: "weekly", **{c: "morning" for c in MORNING_FALLBACK_CRONS}}
# market_data.yml schedules
CRON_MD_MAIN = "57 13 * * 1-5"         # 19:27 IST Mon-Fri (timer 19:05)
CRON_MD_BACKUP = "57 16 * * 1-5"       # 22:27 IST Mon-Fri (timer 22:05)
# 07-1 (audit 22 Dec 2026): tries again only while the week's last session is not published VERIFIED-OK (GitHub cron only)
CRON_MD_SAT = "33 2 * * 6"             # 08:03 IST Saturday
CRON_MD_SUN = "27 13 * * 0"            # 18:57 IST Sunday
CRON_MD_MON = "3 2 * * 1"              # 07:33 IST Monday
MD_WEEKEND_CRONS = (CRON_MD_SAT, CRON_MD_SUN, CRON_MD_MON)
MD_CRONS = (CRON_MD_MAIN, CRON_MD_BACKUP) + MD_WEEKEND_CRONS
# The outside timer's slots (IST, D41); .github/scripts/outside_timer.gs (OH-2, G108) uses the same times.
TIMER_SLOTS = {"market_data.yml": [("Mon-Fri", "19:05"), ("Mon-Fri", "22:05"), ("Mon-Fri", "06:30")],
               "daily_run.yml": [("Mon-Fri", f"{T['backup']:%H:%M}", "morning"), ("Sat", "09:05", "weekly")]}
# workflow_dispatch input `trigger` (daily_run.yml: all four; market_data.yml: manual | timer)
TRIGGERS = ("manual", "reader", "timer", "retry")
MD_TRIGGERS = ("manual", "timer")
MAX_ATTEMPTS = 2                       # O.2: a failed morning run is retried once (attempt 2 never retries)

MORNING_COUNTS_FROM = T["morning_from"]   # IST; see module docstring
# LA09-13: the run that brings the newspaper facts may make the list as soon as the reader can send some (reader_start; in the old set
# morning_from). Everything else keeps morning_from: the price jobs, and what counts as "today's list is out", so the timer's run at `backup`
# still makes a fresh one with the filings and headlines that came after such an early list.
READER_RUN_FROM = min(T["reader_start"], T["morning_from"])
MORNING_CRON_FROM = T["cron_from"]      # a GitHub cron never builds the list before the newspaper facts were due (08-1)
MORNING_BACKUP_UNTIL = dt.time(15, 30)  # the close: a backup slot delivered later than this skips
RUN_NAME_RE = re.compile(r"\bmode (morning|evening|weekly)\b")


MARKET_GUARD_FROM = T["morning_from"]    # AUD-A-03: no market-data fetch or evening chain from the morning list on (IST)
MARKET_GUARD_UNTIL = dt.time(15, 30)


def market_hours_now(now: dt.datetime, holidays=None) -> str | None:
    """AUD-A-03 (audit A, 12 Dec 2026): a text when `now` is inside morning_from-15:30 IST on an NSE session (weekday not
    in the VERIFIED holiday list), else None. A late GitHub cron or the outside timer must not run the evening
    chain mid-session: its evening list would replace the morning list with BUY rows that never passed the
    live-price guard and record paper orders in market hours."""
    t = now.astimezone(IST)
    if holidays is None:
        try:
            from decision.calendar import load_holidays
            holidays = set((load_holidays().get("dates") or {}).keys())
        except Exception:  # noqa: BLE001 - no list: weekdays count as sessions (the safe side: skip)
            holidays = set()
    if t.weekday() >= 5 or t.date().isoformat() in {str(h) for h in holidays}:
        return None
    if MARKET_GUARD_FROM <= t.time() <= MARKET_GUARD_UNTIL:
        return (f"started {t.isoformat(timespec='minutes')}, inside the morning list's and NSE's market hours "
                f"({MARKET_GUARD_FROM:%H:%M}-{MARKET_GUARD_UNTIL:%H:%M} IST on a session)")
    return None


class GuardError(ValueError):
    """A trigger the workflow does not know: the run must go red, never guess a mode."""


# ---------------------------------------------------------------- mode
def resolve_mode(event: str, schedule: str = "", input_mode: str = "") -> str:
    """The mode a daily-run trigger means. Follows the trigger (the cron slot that fired), never the clock: GitHub
    delivers scheduled runs hours late (8 Dec 2026: 11-12 h)."""
    event, schedule, input_mode = (event or "").strip(), (schedule or "").strip(), (input_mode or "").strip()
    if event == "workflow_dispatch":
        if input_mode not in MODES:
            raise GuardError(f"workflow_dispatch input mode {input_mode!r} is not one of {MODES}")
        return input_mode
    if event == "workflow_run":
        return "evening"
    if event == "schedule":
        if schedule not in DAILY_CRONS:
            raise GuardError(f"unknown daily-run schedule {schedule!r}")
        return DAILY_CRONS[schedule]
    raise GuardError(f"daily-run does not run on event {event!r}")


def norm_trigger(trigger: str = "", allowed=TRIGGERS) -> str:
    """The dispatch input `trigger`; empty = manual (older callers, e.g. a reader prompt that sends only mode)."""
    t = (trigger or "").strip() or "manual"
    if t not in allowed:
        raise GuardError(f"workflow_dispatch input trigger {t!r} is not one of {allowed}")
    return t


def skip_check_for(event: str, schedule: str = "", trigger: str = "", mode: str = "") -> str | None:
    """Which "already ran" check a trigger needs. Checked: every morning fallback cron, the Saturday weekly cron, the
    market-data-triggered evening run, and the outside timer's / the retry's dispatches of those slots. Never
    checked: Jay's manual dispatch and the reader's mode=morning dispatch (D36); the reader's still needs a session morning
    (daily_gate, 05-12)."""
    if event == "schedule" and schedule in DAILY_CRONS:
        return DAILY_CRONS[schedule]
    if event == "workflow_run":
        return "evening"
    if event == "workflow_dispatch":
        t = norm_trigger(trigger)
        if t == "timer":
            if mode not in ("morning", "weekly"):
                raise GuardError(f"the outside timer dispatches only morning and weekly, not {mode!r}")
            return mode
        if t == "retry":
            if mode != "morning":
                raise GuardError(f"only a morning run is retried, not {mode!r}")
            return "morning"
    return None


def norm_attempt(attempt) -> int:
    s = str(attempt if attempt is not None else "").strip() or "1"
    if not s.isdigit() or not 1 <= int(s) <= MAX_ATTEMPTS:
        raise GuardError(f"workflow_dispatch input attempt {attempt!r} is not 1..{MAX_ATTEMPTS}")
    return int(s)


# ---------------------------------------------------------------- Actions API runs
def _t(x) -> dt.datetime | None:
    if not x:
        return None
    try:
        t = dt.datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else None


def run_mode(run: dict) -> str | None:
    m = RUN_NAME_RE.search(str(run.get("display_title") or run.get("name") or ""))
    return m.group(1) if m else None


def _successful(runs, mode: str, current_run_id) -> list[dict]:
    cur = str(current_run_id or "")
    return [r for r in runs or [] if isinstance(r, dict) and r.get("conclusion") == "success"
            and str(r.get("id")) != cur and run_mode(r) == mode]


def last_failed_morning(runs, start: dt.datetime, now: dt.datetime, current_run_id=None) -> dt.datetime | None:
    """When the newest morning run of today that ended red (or was killed) was asked for, or None."""
    cur = str(current_run_id or "")
    red = [c for r in runs or [] if isinstance(r, dict) and r.get("conclusion") in ("failure", "timed_out", "cancelled", "startup_failure")
           and str(r.get("id")) != cur and r.get("head_branch") in (None, "main") and run_mode(r) == "morning"
           and (c := _t(r.get("created_at"))) and start <= c.astimezone(IST) <= now]
    return max(red, default=None)


def morning_already_ran(runs, now: dt.datetime, current_run_id=None) -> tuple[bool, str]:
    """True when a successful morning run was created today (IST) at or after morning_from. A GitHub cron created before
    cron_from does not count: its gate skipped it (MORNING_CRON_FROM), and a skipped run ends green with the same title.
    Audit 1 (P3-2): a run that is older than today's newest failed one does not count either. The failed one was asked for because
    there was something new (the papers), so its retry and the later slots must build that list."""
    now = now.astimezone(IST)
    start = dt.datetime.combine(now.date(), MORNING_COUNTS_FROM, IST)
    red = last_failed_morning(runs, start, now, current_run_id)
    for r in _successful(runs, "morning", current_run_id):
        c = _t(r.get("created_at"))
        if r.get("event") == "schedule" and c and c.astimezone(IST).time() < MORNING_CRON_FROM:
            continue
        if c and red and c <= red:
            continue
        if c and start <= c.astimezone(IST) <= now:
            return True, (f"morning run {r.get('id')} succeeded today (created "
                          f"{c.astimezone(IST).isoformat(timespec='minutes')}, event {r.get('event')})")
    if red:
        return False, f"no successful morning run after the failed one of {red.astimezone(IST).isoformat(timespec='minutes')}"
    return False, f"no successful morning run since {start.isoformat(timespec='minutes')}"


def morning_slot_out_of_window(now: dt.datetime, cron: bool = False, reader: bool = False) -> str | None:
    """The backup slot is only worth running on its own market day: from morning_from to the close
    (15:30 IST). GitHub can deliver a cron slot many hours late (on 9 Dec 2026 the 10:45 IST slot arrived at
    00:28 IST the next day and published a "morning" file for a day whose papers nobody had read yet). Outside
    the window the slot skips: after the close the evening run publishes the next file, and the next morning has
    its own reader run and its own backup slot. This needs no API, so it is checked before the fail-open path.
    cron = a GitHub schedule (08-1): its window starts at cron_from (never before the reader) and it never runs on a
    Saturday or Sunday, where a slot of the day before can arrive. reader = the run that brings newspaper facts (READER_RUN_FROM)."""
    t = now.astimezone(IST)
    start = MORNING_CRON_FROM if cron else READER_RUN_FROM if reader else MORNING_COUNTS_FROM
    if start <= t.time() <= MORNING_BACKUP_UNTIL and not (cron and t.weekday() >= 5):
        return None
    return (f"the morning backup slot was delivered at {t.isoformat(timespec='minutes')}, outside its window "
            f"({start:%H:%M}-{MORNING_BACKUP_UNTIL:%H:%M} IST{', Mon-Fri' if cron else ''}): early or late slot, "
            "nothing to do")


def weekly_window_start(now: dt.datetime) -> dt.datetime | None:
    """AUD-B-07 (Audit B, 12 Dec 2026): the Saturday weekly slot belongs to its own weekend - from Saturday 00:00 IST
    to Monday morning_from (GitHub can deliver a cron slot hours late). -> that Saturday 00:00 IST, or None outside the
    window (a weekly slot delivered on a weekday must never run: it would replace the morning list in market hours)."""
    t = now.astimezone(IST)
    back = {5: 0, 6: 1}.get(t.weekday())
    if back is None and t.weekday() == 0 and t.time() < MORNING_COUNTS_FROM:
        back = 2
    if back is None:
        return None
    return dt.datetime.combine(t.date() - dt.timedelta(days=back), dt.time(0, 0), IST)


def weekly_slot_out_of_window(now: dt.datetime) -> str | None:
    if weekly_window_start(now) is not None:
        return None
    return (f"the Saturday weekly slot was delivered at {now.astimezone(IST).isoformat(timespec='minutes')}, outside "
            f"its window (Saturday 00:00 to Monday {MORNING_COUNTS_FROM:%H:%M} IST): late slot, nothing to do "
            f"(AUD-B-07)")


def weekly_already_ran(runs, now: dt.datetime, current_run_id=None) -> tuple[bool, str]:
    """True when a successful weekly run was created in this weekend's window (from Saturday 00:00 IST; on a day
    outside the window: today): the timer's 09:05 dispatch, the 09:27 cron and any late delivery of the same
    Saturday's slot do the weekly work once (AUD-B-07)."""
    now = now.astimezone(IST)
    start = weekly_window_start(now) or dt.datetime.combine(now.date(), dt.time(0, 0), IST)
    for r in _successful(runs, "weekly", current_run_id):
        c = _t(r.get("created_at"))
        if c and start <= c.astimezone(IST) <= now:
            return True, (f"weekly run {r.get('id')} succeeded this weekend (created "
                          f"{c.astimezone(IST).isoformat(timespec='minutes')}, event {r.get('event')})")
    return False, f"no successful weekly run since {start.isoformat(timespec='minutes')}"


STORE_VERIFIED_RE = re.compile(r"^market data VERIFIED-OK run \S+")   # market_data.yml's final store commit only


def store_time_from_log(text: str | None) -> tuple[str, str]:
    """market-data `git log --format=%cI%x09%s` (newest first) -> (commit time, why) of the newest commit made by
    market_data.yml's final step with "market data VERIFIED-OK run N" (AUD-A-02b, 12 Dec 2026). Later pushes on
    top of the store - past-members commits (their subject also carries the parent's VERIFIED-OK tag) or
    market_data.yml's own "market data pass N" commits - do not change the data an evening run uses, so they must
    not make a later evening trigger run again. No such commit in the log -> the head's time (the old rule: run
    when unsure); unreadable / empty -> ""."""
    lines = [ln.split("\t", 1) for ln in (text or "").splitlines() if "\t" in ln]
    for t, subj in lines:
        if STORE_VERIFIED_RE.match(subj.strip()):
            return t.strip(), f"last verified store commit: {subj.strip()[:60]}"
    if lines:
        return lines[0][0].strip(), "no 'market data VERIFIED-OK' commit in the log: head time used"
    return "", "market-data log not readable"


def evening_already_ran(runs, store_commit_time, current_run_id=None) -> tuple[bool, str]:
    """True when a successful evening run started at or after the market-data head commit, i.e. on the same store
    (same data_asof). Unknown commit time -> False (run)."""
    head = _t(store_commit_time) if not isinstance(store_commit_time, dt.datetime) else store_commit_time
    if head is None:
        return False, "market-data head commit time unknown: run"
    for r in _successful(runs, "evening", current_run_id):
        s = _t(r.get("run_started_at")) or _t(r.get("created_at"))
        if s and s >= head:
            return True, (f"evening run {r.get('id')} succeeded on the same store (started "
                          f"{s.astimezone(IST).isoformat(timespec='minutes')}, store head "
                          f"{head.astimezone(IST).isoformat(timespec='minutes')})")
    return False, f"no successful evening run since the store head {head.astimezone(IST).isoformat(timespec='minutes')}"


def simulate_decision(event: str, mode: str, trigger: str, attempt: int, requested) -> tuple[bool, str]:
    """PF-1 (G091): is the rehearsal's planted failure honoured? Only for Jay's own manual dispatch (trigger manual),
    attempt 1, mode morning (the only mode with the banner and retry path). Everything else is refused: the answer
    is (False, note) and the note is logged by the workflow. Not requested -> (False, "")."""
    if str(requested if requested is not None else "").strip().lower() not in ("true", "1", "yes"):
        return False, ""
    if attempt != 1:
        return False, f"planted failure ignored: attempt {attempt} (only attempt 1 may plant it; a retry never fails on purpose)"
    if event != "workflow_dispatch":
        return False, f"planted failure refused: trigger {event} (only a manual dispatch may plant it)"
    if trigger != "manual":
        return False, f"planted failure refused: trigger {trigger} (only a manual dispatch may plant it)"
    if mode != "morning":
        return False, f"planted failure refused: mode {mode} (only a morning run has the banner and retry path)"
    return True, "planted failure requested: the first step of job run will fail before any write (PF-1 rehearsal)"


def daily_gate(event, schedule, input_mode, run_id, runs, store_commit_time, now, trigger="", attempt="1",
               simulate_failure="") -> dict:
    """-> {"mode", "run": bool, "reason", "trigger", "attempt", "publish_latest", "simulate", "simulate_note"}. runs=None means the API could not be read: fail open
    (run). Only a dispatch carries trigger / attempt; other events report trigger = the event name, attempt 1."""
    mode = resolve_mode(event, schedule, input_mode)
    if event == "workflow_dispatch":
        trig, att = norm_trigger(trigger), norm_attempt(attempt)
    else:
        trig, att = event, 1
    check = skip_check_for(event, schedule, trig if event == "workflow_dispatch" else "", mode)
    sim, sim_note = simulate_decision(event, mode, trig, att, simulate_failure)
    extra = {"trigger": trig, "attempt": att, "publish_latest": True, "simulate": sim, "simulate_note": sim_note}
    if mode in ("evening", "weekly"):
        inside = market_hours_now(now)
        if inside and check == mode:
            # AUD-A-03 / AUD-B-07: an automatic evening or weekly run never starts in market hours
            return {"mode": mode, "run": False, "reason": f"SKIP: {mode} run " + inside + "; "
                    + ("the evening run follows the next market-data run after the close (AUD-A-03)"
                       if mode == "evening" else "the weekly run belongs to its Saturday (AUD-B-07)"), **extra}
        if inside:
            # Jay's manual evening / weekly dispatch runs (paper ledger, run log) but never replaces the published
            # list in market hours: the commit step keeps latest.json (AUD-A-03, AUD-B-07; simplest safe rule)
            extra["publish_latest"] = False
            return {"mode": mode, "run": True, "reason": f"{event} {mode} ({trig}): always runs; " + inside
                    + ": latest.json is NOT replaced (AUD-A-03)", **extra}
    if mode == "morning" and trig != "manual":
        # 05-12 / G273: the second lock (gemini_import.morning_dispatch is the first). A morning run writes the paper ledger.
        lock = morning_slot_out_of_window(now, reader=trig == "reader") or (None if _is_session_day(now.astimezone(IST).date(), _holiday_set()) else
                                                   f"{now.astimezone(IST):%Y-%m-%d} is not an NSE session day")
        if lock:
            return {"mode": mode, "run": False, "reason": f"SKIP: {trig} morning run: {lock} (05-12)", **extra}
    if check is None:
        return {"mode": mode, "run": True, "reason": f"{event} {mode} ({trig}): always runs", **extra}
    late = (morning_slot_out_of_window(now, cron=event == "schedule") if check == "morning" else
            weekly_slot_out_of_window(now) if check == "weekly" else None)
    if late:
        return {"mode": mode, "run": False, "reason": "SKIP: " + late, **extra}
    if runs is None:
        return {"mode": mode, "run": True, "reason": "Actions run list not readable: run (fail open)", **extra}
    if check == "morning":
        done, why = morning_already_ran(runs, now, run_id)
    elif check == "weekly":
        done, why = weekly_already_ran(runs, now, run_id)
    else:
        done, why = evening_already_ran(runs, store_commit_time, run_id)
    return {"mode": mode, "run": not done, "reason": ("SKIP: " if done else "RUN: ") + why, **extra}


def _holiday_set(holidays=None) -> set:
    """The listed NSE holidays as ISO date strings. None = read the VERIFIED list; unreadable = empty (weekdays then
    count as sessions, the same safe side as market_hours_now)."""
    if holidays is None:
        try:
            from decision.calendar import load_holidays
            holidays = (load_holidays().get("dates") or {}).keys()
        except Exception:  # noqa: BLE001
            holidays = ()
    return {str(h) for h in holidays}


def _is_session_day(d: dt.date, hol: set) -> bool:
    return d.weekday() < 5 and d.isoformat() not in hol


def _stretch_has_weekend(d: dt.date, hol: set) -> bool:
    """`d` is a day without a session: does the run of consecutive days without a session around it include a
    Saturday or Sunday? (A lone mid-week holiday does not; a Friday or Monday holiday joins its weekend.)"""
    lo = d
    for _ in range(10):
        if _is_session_day(lo - dt.timedelta(days=1), hol):
            break
        lo -= dt.timedelta(days=1)
    hi = d
    for _ in range(10):
        if _is_session_day(hi + dt.timedelta(days=1), hol):
            break
        hi += dt.timedelta(days=1)
    return any((lo + dt.timedelta(days=k)).weekday() >= 5 for k in range((hi - lo).days + 1))


def _weekend_gap(t: dt.datetime, hol: set) -> str | None:
    """D62 / G029: a text when `t` lies between the last session before a weekend (its 15:30 close) and the next
    session's morning_from - the span in which Friday's list must stay live - else None. Market hours are asked by the
    caller first."""
    d = t.date()
    if not _is_session_day(d, hol):
        return (f"{d.isoformat()} has no NSE session and belongs to a weekend (D62)"
                if _stretch_has_weekend(d, hol) else None)
    if t.time() < MARKET_GUARD_FROM:
        prev = d - dt.timedelta(days=1)
        if not _is_session_day(prev, hol) and _stretch_has_weekend(prev, hol):
            return f"{t:%Y-%m-%d %H:%M} IST is before the first session's {MARKET_GUARD_FROM:%H:%M} after a weekend (D62)"
        return None
    if t.time() > MARKET_GUARD_UNTIL:
        nxt = d + dt.timedelta(days=1)
        if not _is_session_day(nxt, hol) and _stretch_has_weekend(nxt, hol):
            return f"{t:%Y-%m-%d %H:%M} IST is after the week's last session closed at {MARKET_GUARD_UNTIL:%H:%M} (D62)"
    return None


def last_closed_session(now: dt.datetime, hol: set) -> dt.date:
    """The newest session whose close (15:30 IST) has passed at `now`."""
    t = now.astimezone(IST)
    d = t.date()
    if not (_is_session_day(d, hol) and t.time() >= MARKET_GUARD_UNTIL):
        d -= dt.timedelta(days=1)
    for _ in range(14):
        if _is_session_day(d, hol):
            return d
        d -= dt.timedelta(days=1)
    return d


def latest_list_facts(doc) -> tuple[str | None, str | None]:
    """latest.json -> (todays_list.status, the close the list was built on: todays_list.signal_close, else data_asof
    as a YYYY-MM-DD text); (None, None) for anything unreadable. Used by the commit step (G029)."""
    if not isinstance(doc, dict):
        return None, None
    t = doc.get("todays_list") if isinstance(doc.get("todays_list"), dict) else {}
    status = str(t.get("status")) if t.get("status") else None
    close = str(t.get("signal_close") or doc.get("data_asof") or "")[:10] or None
    return status, close


def publish_check(mode: str, now: dt.datetime, holidays=None, live_status=None, live_close=None,
                  new_close=None, live_unreadable: bool = False) -> dict:
    """AUD-B-04 / G029 / G095 (checked by daily_run.yml's commit step at COMMIT time; fails closed there).
    "Re-run failed jobs" re-uses the gate job's outputs (publish_latest=true from the evening), so the rules are asked
    again with the clock of the commit:
      * morning list: publishes only from READER_RUN_FROM (07:30 in the early set) to 15:30 IST on an NSE session day; at any other time (after the
        close, before the open, a weekend or holiday) the live list is kept (G095, D62).
      * any list: never on an older close than the live list's (05-12; a run on the last verified store, G272).
      * evening / weekly list: never inside market hours (AUD-B-04); never from the close of the week's last
        session until the next session's morning_from - Friday's list stays live all weekend (G029, D62; the span covers
        a Friday or Monday holiday too); and never when the list already live is a FINAL list built on the same
        close (live_status FINAL, live_close = its close date; new_close = the new list's close date, by default the
        last session closed at `now`).
    G162 (AR-O29): live_unreadable = the live copy was asked for but is missing or not JSON (the workflow removes it
    when the fetch of main fails). An evening / weekly list then counts it as a FINAL list on the same close: kept.
    live_status / live_close = the live latest.json's todays_list.status and signal close; None = unknown."""
    if mode not in MODES:
        raise GuardError(f"mode {mode!r} is not one of {MODES}")
    hol = _holiday_set(holidays)
    t = now.astimezone(IST)
    inside = market_hours_now(t, hol)
    if mode == "morning" and not inside and _is_session_day(t.date(), hol) and READER_RUN_FROM <= t.time() < MARKET_GUARD_FROM:
        inside = "before morning_from, with newspaper facts"           # LA09-13: only the reader's run gets this far (daily_gate)
    if live_close and new_close and str(new_close)[:10] < str(live_close)[:10]:
        return {"publish": False, "reason": f"{mode} commit: the new list is on an older close ({str(new_close)[:10]}) than the "
                                            f"live one ({str(live_close)[:10]}): kept (05-12)"}
    if mode == "morning":
        if inside:
            return {"publish": True, "reason": "morning list: publishes in its own hours by design"}
        return {"publish": False, "reason": f"morning commit at {t:%Y-%m-%d %H:%M} IST is outside {READER_RUN_FROM:%H:%M}-"
                                            f"{MARKET_GUARD_UNTIL:%H:%M} on an NSE session day: latest.json kept (G095, D62)"}
    if inside:
        return {"publish": False, "reason": f"{mode} commit {inside}: latest.json kept (AUD-B-04); re-run after "
                                            f"{MARKET_GUARD_UNTIL:%H:%M} IST"}
    gap = _weekend_gap(t, hol)
    if gap:
        return {"publish": False, "reason": f"{mode} commit: {gap}: Friday's list stays live until the next "
                                            "session (G029)"}
    close = str(new_close or last_closed_session(t, hol).isoformat())[:10]
    if live_unreadable:
        return {"publish": False, "reason": f"{mode} commit: LIVE_COPY_UNREADABLE - the live list on main could not be "
                                            f"read, so it is treated as FINAL on the same close ({close}): kept (G162)"}
    if str(live_status or "").upper() == "FINAL" and str(live_close or "")[:10] == close:
        return {"publish": False, "reason": f"{mode} commit: the live list is FINAL on the same close ({close}): "
                                            "kept (G029)"}
    return {"publish": True, "reason": f"{mode} commit outside the morning list's and NSE's hours and the weekend span"}


# ---------------------------------------------------------------- market-data crons + outside timer
# AUD-B-05 (Audit B, 12 Dec 2026): in a year the VERIFIED holiday list does not cover, an unlisted weekday holiday
# looked like a session, so the health check went red and the market-data slots re-ran. For such a year the NSE MCP
# is asked instead, as calendar.session_check does: a VERIFIED-OK store whose target_session (the MCP's own latest
# session, from the NIFTY 50 index snapshot, so no single symbol's outage can fake it) is earlier than the day means
# the MCP says that day had no session. Never a guessed holiday: without that evidence the day stays expected.
# G096 (B2-2): the evidence must come from a store run that STARTED on the day after (D+1 00:00 IST or later).
# A slow MCP at 22:05 on a real session D (target still D-1) was read as "D is a holiday"; by the next day the MCP
# has caught up, and a true unlisted holiday is confirmed by the next evening's run. Evidence B: a store run
# started on D+1 or later whose target_session is AFTER D, and whose NIFTY 50 index file (index_dates, read by the
# caller) holds no bar dated D, also says D had no session.
HOLIDAY_EVIDENCE_FROM = dt.time(0, 0)          # on the NEXT day (D+1) at this time or later
HOLIDAY_EVIDENCE_MAX_GAP_DAYS = 7


def mcp_no_session_evidence(day: dt.date, manifest, head_subject: str, list_years=(), list_dates=(),
                            index_dates=None):
    """-> (the session before `day`, why) when the store says `day` had no session (rules above), else None. Every
    weekday in between must be in a year the list does not cover (a listed session the MCP skipped is not a
    holiday: that stays a problem). index_dates = the dates of the NIFTY 50 index bars in the store (None: not read,
    evidence B is then not available)."""
    if not isinstance(manifest, dict) or "VERIFIED-OK" not in (head_subject or ""):
        return None
    try:
        tgt = dt.date.fromisoformat(str(manifest.get("target_session") or "")[:10])
        started = dt.datetime.fromisoformat(str(manifest.get("run_started_at_ist") or ""))
    except ValueError:
        return None
    started = (started if started.tzinfo else started.replace(tzinfo=IST)).astimezone(IST)
    if started < dt.datetime.combine(day + dt.timedelta(days=1), HOLIDAY_EVIDENCE_FROM, IST):
        return None                                  # G096: the same evening proves nothing
    years, dates = {int(y) for y in list_years or ()}, set(list_dates or ())

    def listed_session_between(first: dt.date) -> bool:
        d = first
        while d <= day:
            if d.weekday() < 5 and d.year in years and d not in dates:
                return True
            d += dt.timedelta(days=1)
        return False

    if tgt < day:                                    # evidence A: the MCP's latest session is before the day
        if not (day - dt.timedelta(days=HOLIDAY_EVIDENCE_MAX_GAP_DAYS) <= tgt):
            return None
        if listed_session_between(tgt + dt.timedelta(days=1)):
            return None
        return tgt, (f"the NSE MCP's latest session at {started:%Y-%m-%d %H:%M} IST was {tgt.isoformat()}: "
                     f"{day.isoformat()} had no session (MCP data; no VERIFIED holiday list for {day.year})")
    if index_dates is None:
        return None
    bars = set()
    for x in index_dates:
        try:
            bars.add(dt.date.fromisoformat(str(x)[:10]))
        except ValueError:
            continue
    before = [x for x in bars if day - dt.timedelta(days=HOLIDAY_EVIDENCE_MAX_GAP_DAYS) <= x < day]
    if day in bars or tgt not in bars or tgt <= day or not before:
        return None
    prev = max(before)
    if listed_session_between(prev + dt.timedelta(days=1)):
        return None
    return prev, (f"the NSE MCP store's NIFTY 50 index has no bar dated {day.isoformat()} but one on "
                  f"{tgt.isoformat()} (no NIFTY 50 index bar dated {day.isoformat()}): that day had no session "
                  f"(MCP data; no VERIFIED holiday list for {day.year})")


def expected_session_info(now: dt.datetime, manifest=None, head_subject: str = "", holidays=None,
                          index_dates=None):
    """-> (expected session, note or None). The engine's own definition (sources.nse_mcp.expected_session with the
    VERIFIED holiday list and model.json data_ready_hour_ist); in a year the list does not cover, the NSE MCP's
    evidence in the store manifest (AUD-B-05, G096: mcp_no_session_evidence) moves it back over a day without a
    session."""
    from sources.nse_mcp import expected_session as nse_expected
    if holidays is None:
        from decision.calendar import load_holidays
        holidays = load_holidays()
    model = json.loads((ENGINE / "config" / "model.json").read_text(encoding="utf-8"))
    dates = set(holidays.get("dates") or {})
    years = {int(y) for y in (holidays.get("years") or ())} if holidays.get("status") == "ok" else set()
    exp = nse_expected(now.astimezone(IST), int(model.get("data_ready_hour_ist", 18)), dates)
    if exp.year in years:
        return exp, None
    ev = mcp_no_session_evidence(exp, manifest, head_subject, years, dates, index_dates)
    if ev:
        return ev[0], ev[1]
    return exp, (f"no VERIFIED NSE holiday list for {exp.year}: {exp.isoformat()} is expected as a session until "
                 f"the NSE MCP data shows otherwise (AUD-B-05)")


def expected_session(now: dt.datetime, manifest=None, head_subject: str = "") -> dt.date:
    """The session whose closes should be in the store at `now` - the engine's own definition (see
    expected_session_info)."""
    return expected_session_info(now, manifest, head_subject)[0]


def market_data_published(manifest, head_subject: str, expected) -> tuple[bool, str]:
    exp = expected.isoformat() if isinstance(expected, dt.date) else str(expected)
    if not isinstance(manifest, dict):
        return False, "market-data manifest not readable"
    if "VERIFIED-OK" not in (head_subject or ""):
        return False, f"market-data head is not VERIFIED-OK ({(head_subject or 'no commit')[:80]})"
    tgt = str(manifest.get("target_session") or "")
    if not tgt or tgt < exp:
        return False, f"store target_session {tgt or 'none'} is before the expected session {exp}"
    # Symbols that were fetched for the target session but have no bar on it (a bond-series row, a suspension, a
    # rename, a delisting) are done for that session: there is nothing more to fetch today (audit 9 Dec 2026,
    # DATA-01; engine/universe/backfill.py). Only when more of them than the manifest's own limit are missing is the
    # source probably late, and the backup slot runs.
    pending = [s for s in manifest.get("pending") or []]
    no_bar = [s for s in manifest.get("no_bar_for_target") or []]
    limit = manifest.get("no_bar_limit")
    real = [s for s in pending if s not in set(no_bar)]
    if real:
        return False, f"{len(real)} symbol(s) still pending for {tgt}"
    if no_bar and not (isinstance(limit, int) and not isinstance(limit, bool) and len(no_bar) <= limit):
        return False, (f"{len(no_bar)} symbol(s) have no bar for {tgt}, more than the limit "
                       f"({limit if isinstance(limit, int) else 'none recorded'}): the source may be late")
    extra = f"; {len(no_bar)} symbol(s) have no bar for it: {', '.join(sorted(no_bar)[:5])}" if no_bar else ""
    return True, f"session {tgt} already published and VERIFIED-OK (expected {exp}){extra}"


def market_data_gated(event, schedule="", trigger="") -> bool:
    """Batch O: the GitHub crons (19:27 and 22:27 IST, and since 07-1 the three weekend ones) and the outside timer's dispatches (19:05, 22:05, 06:30) skip when
    the expected session is already published; Jay's manual dispatch and pull_request verify runs always run."""
    if event == "schedule":
        return schedule in MD_CRONS
    if event == "workflow_dispatch":
        return norm_trigger(trigger, MD_TRIGGERS) == "timer"
    return False


def market_data_gate(event, schedule, manifest, head_subject, now, trigger="", second=None) -> dict:
    """second = (manifest, head subject) of market-data-all when the list of all companies is in use (Batch 5): the slot is done only
    when both stores hold the session. The 500 are then checked again in two minutes, which starts a new evening run."""
    if not market_data_gated(event, schedule, trigger):
        what = f"{event} {schedule or ''}".strip() + (f" ({trigger or 'manual'})" if event == "workflow_dispatch" else "")
        return {"run": True, "reason": what + ": always runs"}
    inside = market_hours_now(now)
    if inside:                          # AUD-A-03: a late cron / timer slot never fetches the store mid-session
        return {"run": False, "reason": "SKIP: market-data " + inside + " (AUD-A-03); the next slot after the "
                "close runs it"}
    if event == "schedule" and schedule in MD_WEEKEND_CRONS and _weekend_gap(now.astimezone(IST), _holiday_set()) is None:
        return {"run": False, "reason": f"SKIP: weekend retry slot delivered at {now.astimezone(IST):%a %Y-%m-%d %H:%M} IST, "
                "after the weekend: late slot, the weekday slots do the work (07-1)"}
    exp, note = expected_session_info(now, manifest, head_subject)
    done, why = market_data_published(manifest, head_subject, exp)
    if done and second is not None:
        done, why = market_data_published(second[0], second[1], exp)
        why = "companies outside the Nifty 500: " + why
    out = {"run": not done, "reason": ("SKIP: " if done else "RUN: ") + why, "expected_session": exp.isoformat()}
    if note:
        out["session_note"] = note
    return out


WEEKLY_SLOTS_DONE = dt.time(9, 30)      # Saturday: the 09:05 timer and the 09:27 cron have had their turn


def _weekly_worked(runs, run: dict) -> bool:
    """audit #4 C2: did this successful weekly run make a list? A timer or cron run ends green too when its gate skipped it because
    an earlier weekly run of that weekend had succeeded: the gate's own rule is asked again for the moment it was created. When
    the earlier run ended only after that, this says "skipped" for a run that worked: one harmless repeat, never a missing one."""
    if "trigger manual" in str(run.get("display_title") or ""):
        return True
    return not weekly_already_ran(runs, _t(run.get("created_at")), run.get("id"))[0]


def weekly_followup(now: dt.datetime, manifest, store_log: str | None, runs) -> dict:
    """07-1: must market_data.yml start one more weekly daily-run? Asked at the end of every market-data run between the
    week's last close and the next session's morning_from. -> {"dispatch": bool, "reason"}. Yes only when the store is
    VERIFIED-OK on that last session and either every successful weekly run since its close started before the store was
    verified (it used an older store), or none succeeded although Saturday's own slots are over. A repeat is harmless
    (the weekly run records no orders and publishes nothing, D62); without proof the answer is no."""
    t, hol = now.astimezone(IST), _holiday_set()

    def no(why):
        return {"dispatch": False, "reason": "NO: " + why}
    if _weekend_gap(t, hol) is None:
        return no(f"not between the week's last close and the next session's {MARKET_GUARD_FROM:%H:%M}")
    head = next((ln.split("\t", 1)[1] for ln in (store_log or "").splitlines() if "\t" in ln), "")
    if "VERIFIED-OK" not in head:
        return no(f"market-data head is not VERIFIED-OK ({head[:60] or 'not readable'})")
    last = last_closed_session(t, hol)
    tgt = (manifest or {}).get("target_session") if isinstance(manifest, dict) else None
    if tgt != last.isoformat():
        return no(f"store session {tgt} is not the week's last session {last}")
    if runs is None:
        return no("Actions run list not readable")
    verified = _t(store_time_from_log(store_log)[0])
    since = dt.datetime.combine(last, MARKET_GUARD_UNTIL, IST)
    done = [c for r in _successful(runs, "weekly", None) for c in [_t(r.get("created_at"))]
            if c and c >= since and _weekly_worked(runs, r)]
    if verified is None:
        return no("time of the verified store commit not readable")
    if any(c >= verified for c in done):
        return no("a weekly run already used this store")
    if done:
        return {"dispatch": True, "reason": f"RUN: the weekly run of {max(done).astimezone(IST):%a %H:%M} IST used an older "
                                            f"store; {last} was verified at {verified.astimezone(IST):%a %H:%M} IST"}
    sat = last + dt.timedelta(days=(5 - last.weekday()) % 7)
    if t < dt.datetime.combine(sat, WEEKLY_SLOTS_DONE, IST):
        return no("Saturday's own weekly slots follow")
    return {"dispatch": True, "reason": f"RUN: no successful weekly run since the {last} close"}


def needs_evidence(workflow: str, event: str, schedule: str = "", trigger: str = "", input_mode: str = "") -> bool:
    """Does the gate need its evidence (daily: this workflow's run list; market-data: the store head)? Used by the
    workflows so that a run that never skips does not call the API at all. Errors here are the gate's errors."""
    if workflow == "market-data":
        return market_data_gated(event, schedule, trigger)
    if event == "workflow_dispatch":
        mode = (input_mode or "").strip()
        return skip_check_for(event, schedule, trigger, mode) is not None
    return skip_check_for(event, schedule) is not None


def own_closes_check(doc, now: dt.datetime) -> dict:
    """audit #4 C5 (own_prices.yml): may this file of closes be kept? GitHub delivers a cron hours late, also into market hours,
    and the file takes the first price of a session and never changes it. So a session of today counts only from
    data_ready_hour_ist on; last night's closes are fine at any hour. An unreadable file is not kept."""
    t = now.astimezone(IST)
    if not isinstance(doc, dict) or "asof" not in doc:
        return {"keep": False, "reason": "the new file is not readable"}
    asof = str(doc.get("asof") or "")[:10]
    ready = int(json.loads((ENGINE / "config" / "model.json").read_text(encoding="utf-8")).get("data_ready_hour_ist", 18))
    if asof > t.date().isoformat() or (asof == t.date().isoformat() and t.hour < ready):
        return {"keep": False, "reason": f"prices of {asof} at {t:%Y-%m-%d %H:%M} IST: that session's closes are final only from "
                                         f"{ready}:00 IST"}
    return {"keep": True, "reason": f"closes of {asof or 'no session yet'}"}


# ---------------------------------------------------------------- CLI
def _load_json(path):
    if not path:
        return None
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _now(x) -> dt.datetime:
    return dt.datetime.fromisoformat(x).astimezone(IST) if x else dt.datetime.now(IST)


def _emit(d: dict) -> None:
    for k, v in d.items():
        v = ("true" if v else "false") if isinstance(v, bool) else str(v).replace("\n", " ")
        print(f"{k}={v}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("daily-gate")
    d.add_argument("--event", required=True)
    d.add_argument("--schedule", default="")
    d.add_argument("--input-mode", default="")
    d.add_argument("--run-id", default="")
    d.add_argument("--runs", help="JSON from GET /repos/{repo}/actions/workflows/daily_run.yml/runs")
    d.add_argument("--store-commit-time", default="")
    d.add_argument("--store-log", help="market-data `git log --format=%%cI%%x09%%s` (newest first); when readable it "
                                       "decides the store time (store_time_from_log) instead of --store-commit-time")
    d.add_argument("--trigger", default="")
    d.add_argument("--attempt", default="1")
    d.add_argument("--simulate-failure", default="", help="PF-1: the dispatch input simulate_failure (honoured only "
                                                          "for manual + attempt 1 + morning)")
    d.add_argument("--now")
    m = sub.add_parser("market-data-gate")
    m.add_argument("--event", required=True)
    m.add_argument("--schedule", default="")
    m.add_argument("--trigger", default="")
    m.add_argument("--manifest")
    m.add_argument("--head-subject", default="")
    m.add_argument("--second-subject", help="head commit of market-data-all; given only when the list of all companies is in use")
    m.add_argument("--second-manifest")
    m.add_argument("--now")
    wf = sub.add_parser("weekly-followup", help="07-1: one more weekly run after a weekend recovery of the store?")
    wf.add_argument("--manifest")
    wf.add_argument("--store-log", help="market-data `git log --format=%%cI%%x09%%s` (newest first)")
    wf.add_argument("--runs", help="JSON of daily_run.yml's successful runs")
    wf.add_argument("--now")
    oc = sub.add_parser("own-closes-check", help="audit #4 C5: is the new file of closes free of prices of an open market?")
    oc.add_argument("--file", required=True)
    oc.add_argument("--now")
    pc = sub.add_parser("publish-check")
    pc.add_argument("--mode", required=True)
    pc.add_argument("--now")
    pc.add_argument("--live-latest", help="the live website/data/latest.json (a copy; G029: its status and close)")
    pc.add_argument("--new-latest", help="the latest.json about to be committed (G029: its close)")
    n = sub.add_parser("needs-evidence")
    n.add_argument("--workflow", required=True, choices=("daily", "market-data"))
    n.add_argument("--event", required=True)
    n.add_argument("--schedule", default="")
    n.add_argument("--trigger", default="")
    n.add_argument("--input-mode", default="")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "daily-gate":
            doc = _load_json(a.runs)
            runs = doc.get("workflow_runs") if isinstance(doc, dict) else None
            store_time = a.store_commit_time
            if a.store_log:
                try:
                    t, why = store_time_from_log(Path(a.store_log).read_text(encoding="utf-8"))
                except OSError:
                    t, why = "", "market-data log not readable"
                print(f"store_time_source={why}")
                store_time = t or store_time
            a.store_commit_time = store_time
            _emit(daily_gate(a.event, a.schedule, a.input_mode, a.run_id, runs, a.store_commit_time, _now(a.now),
                             trigger=a.trigger, attempt=a.attempt, simulate_failure=a.simulate_failure))
        elif a.cmd == "publish-check":
            live_doc = _load_json(a.live_latest)
            live_status, live_close = latest_list_facts(live_doc)
            new_close = latest_list_facts(_load_json(a.new_latest))[1]
            # G162 (AR-O29): a live copy that was asked for but is missing / not JSON fails closed
            _emit(publish_check(a.mode.strip(), _now(a.now), live_status=live_status, live_close=live_close,
                                new_close=new_close, live_unreadable=bool(a.live_latest) and not isinstance(live_doc, dict)))
        elif a.cmd == "weekly-followup":
            doc = _load_json(a.runs)
            try:
                log = Path(a.store_log).read_text(encoding="utf-8") if a.store_log else ""
            except OSError:
                log = ""
            _emit(weekly_followup(_now(a.now), _load_json(a.manifest), log,
                                  doc.get("workflow_runs") if isinstance(doc, dict) else None))
        elif a.cmd == "own-closes-check":
            _emit(own_closes_check(_load_json(a.file), _now(a.now)))
        elif a.cmd == "needs-evidence":
            print("yes" if needs_evidence(a.workflow, a.event, a.schedule, a.trigger, a.input_mode) else "no")
        else:
            now = _now(a.now)
            _emit(market_data_gate(a.event, a.schedule, _load_json(a.manifest), a.head_subject, now, trigger=a.trigger,
                                   second=None if a.second_subject is None else (_load_json(a.second_manifest), a.second_subject)))
            _emit({"weekend": _weekend_gap(now, _holiday_set()) is not None})        # 07-1: job weekly-followup
    except GuardError as e:
        print(f"::error::{e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
