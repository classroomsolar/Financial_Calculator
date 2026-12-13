"""Batch B3, step H: the daily health check (free, runs on GitHub without Claude).

.github/workflows/health_check.yml runs this after every completed market-data and daily-run workflow (and by hand).
It reads ONLY copies the workflow fetched read-only: the daily-log branch (run logs), the head commit subject and
manifest.json of branch market-data, news-facts runs.log, filings-facts runs.log (AUD-A-07), main's website/data/latest.json and run_status.json, and
the list of `ledger-*` tags. It writes ONE record per trigger, appended to health/<IST date>.json on the daily-log
branch (never main; a log branch never deploys). Nothing personal is read or written.

Each check has a state: OK, PENDING (not due yet), NOT_A_SESSION, UNCONFIRMED_SESSION (AUD-B-05: a weekday of a year
the holiday list does not cover, so maybe an unlisted holiday - a note), or a problem. Every problem is classed:
  DEV_GAP      a feature that is not built or not live yet (e.g. NSE filings MISSING while the free route is
               pending) - shown, never red;
  OPERATIONAL  something that should have worked and did not (market data not published, a run failed or did not
               run, no ledger tag, an expired constant, the reader did not run) - the job goes red, so GitHub
               e-mails Sir.
The NSE holiday list is never OPERATIONAL (B4-7): a past year's list is history; the current year's list missing
(HOLIDAY_LIST_MISSING_<year>) is a note.
Claude-free mode (B4-8, D37): after news_reader.json reader_expected.last_expected_day (2027-01-05), or with
claude_free true, a missing/FAILED/NO_PAPERS reader run is a note (state CLAUDE_FREE), never OPERATIONAL.
Due times are judgement (PROJECT_MASTER 10.15, B3-8): a check is a problem only after its due time.

CLI:
  python engine/ops/health_report.py --daily-log DIR --news-facts-runs FILE --filings-runs FILE --md-manifest FILE --md-subject FILE
      --latest FILE --run-status FILE --tags FILE [--now ISO] [--trigger TEXT] [--reader-config FILE] --append-to FILE
  exit 0 = no OPERATIONAL problem, 1 = at least one (the record is written either way), 2 = bad arguments.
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

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SCHEMA = "health 1"
# Due times (IST, judgement; B3-8). The store and the evening run of session S are due by 09:00 on the next calendar
# day (runs have finished as late as 03:27 IST after GitHub cron delays); the reader by 10:45 and the morning run by
# 11:20 of a session day (after the 10:45 timer backup and the 11:07 fallback).
STORE_DUE = dt.time(9, 0)
READER_DUE = dt.time(10, 45)
MORNING_DUE = dt.time(11, 20)
# NSE filings facts: the reader's cloud network blocks NSE's sites, and the free route is research (batch R): any
# state but OK is a DEV_GAP until this is switched on.
FILINGS_ROUTE_LIVE = False
READER_OK = ("READ", "OK", "PARTIAL")
READER_NOTE_ONLY = ("NO_PAPERS",)           # Sir uploaded no paper: a note, not a fault of the system
# B4-8 / D37: the paid Claude plan ends 6 Jan 2027 and the reader task is then disabled. The dated switch lives in
# news_reader.json "reader_expected"; after its last_expected_day (or with claude_free true) a missing reader run is a
# note, never OPERATIONAL. A missing or unreadable switch fails safe: the reader stays expected.
READER_SWITCH_FILE = ENGINE / "config" / "news_reader.json"

_LOG_HEAD = re.compile(r"^daily-run (\w+) \| mode (\w+)")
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
    """daily-log logs/<IST date>_<run id>[_aN].txt -> [{date, run_id, status, mode, data_asof}] (oldest first)."""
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
        a = _ASOF.search(text)
        out.append({"date": m.group(1), "run_id": m.group(2), "file": f.name, "status": h.group(1),
                    "mode": h.group(2), "data_asof": a.group(1) if a else None})
    return out


_FILINGS_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2}) (OK|PARTIAL|FAILED)\b(?:.* failed=(.+))?")


def filings_runs(text: str | None) -> list[dict] | None:
    """filings-facts runs.log lines (engine/news/filings_mode.py publish: 'D STATUS claude_digest items=N TS
    [failed=A|B]') -> [{date, status, failed}] oldest first; None when the file was not readable (AUD-A-07)."""
    if text is None:
        return None
    out = []
    for line in text.splitlines():
        m = _FILINGS_LINE.match(line.strip())
        if m:
            out.append({"date": m.group(1), "status": m.group(2),
                        "failed": [x for x in (m.group(3) or "").split("|") if x.strip()]})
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


def is_session(day: dt.date, holidays: set) -> bool:
    return day.weekday() < 5 and day not in holidays


def build(now: dt.datetime, *, expected: dt.date, holidays: set, logs: list[dict], runs: list[dict],
          manifest, md_subject: str | None, latest, run_status, tags: set[str], trigger: str | None = None,
          filings: list[dict] | None = None, reader_switch: dict | None = None,
          list_years: set | None = None, session_note: str | None = None) -> dict:
    """The health record for `now`. expected = the session whose close should be in the store at now (the engine's
    own definition, schedule_guard.expected_session). filings = filings_runs(filings-facts runs.log) or None (not
    readable): the NSE filings check reads TODAY's line there (AUD-A-07), not whatever list latest.json holds.
    reader_switch = load_reader_switch(...) (B4-8); None reads the repo's news_reader.json.
    list_years = the years the VERIFIED holiday list covers (None: not known, every year treated as covered). AUD-B-05:
    on a weekday of a year it does not cover, today may be an unlisted holiday, so a missing reader or morning run is
    UNCONFIRMED_SESSION (a note), never OPERATIONAL; the market-data, evening and tag checks use the expected session
    the NSE MCP confirms (schedule_guard.expected_session_info; its note = session_note)."""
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
    st = "OK" if pub else ("PENDING" if now < store_due else "PROBLEM")
    checks["market_data"] = {"state": st, "session": S, "verified_ok": "VERIFIED-OK" in (md_subject or ""),
                             "target_session": (manifest or {}).get("target_session") if isinstance(manifest, dict) else None,
                             "detail": why}
    if st == "PROBLEM":
        problems.append(_prob("OPERATIONAL", "market_data", f"market data for {S} not published by "
                                                             f"{store_due:%Y-%m-%d %H:%M} IST: {why}"))

    # 2. the evening run on that close
    ev = [x for x in logs if x["mode"] == "evening" and x["data_asof"] == S]
    ev_ok = [x for x in ev if x["status"] == "success"]
    ev_fail = [x for x in logs if x["mode"] == "evening" and x["status"] != "success" and x["date"] >= S]
    st = "OK" if ev_ok else ("PENDING" if now < store_due else "PROBLEM")
    checks["evening_run"] = {"state": st, "session": S, "ran": bool(ev or ev_fail), "succeeded": bool(ev_ok),
                             "runs": [x["run_id"] for x in (ev_ok or ev_fail)][-3:]}
    if st == "PROBLEM":
        problems.append(_prob("OPERATIONAL", "evening_run", f"no successful evening run on the close of {S}"
                              + (f" ({len(ev_fail)} failed run(s))" if ev_fail else " (it did not run)")))

    # 3. the ledger tag of that session (O-11)
    tag = f"ledger-{S}"
    st = "OK" if tag in tags else ("PENDING" if (now < store_due or not ev_ok) else "PROBLEM")
    checks["ledger_tag"] = {"state": st, "tag": tag}
    if st == "PROBLEM":
        problems.append(_prob("OPERATIONAL", "ledger_tag", f"tag {tag} missing after a successful evening run"))
    elif st == "PENDING" and not ev_ok and now >= store_due:
        checks["ledger_tag"]["state"] = "PROBLEM_UPSTREAM"           # already counted under evening_run

    # 4. this morning: reader, filings, morning run, the published list
    session_today = is_session(today, holidays)
    unconfirmed = session_today and list_years is not None and today.year not in {int(y) for y in list_years}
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
        if last in READER_OK:
            st = "OK"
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
        elif unconfirmed:
            st = "UNCONFIRMED_SESSION"
            notes.append(f"reader {today}: " + (f"last status {last}" if last else "no run recorded") + "; "
                         + unconfirmed_text)
        else:
            st = "PROBLEM"
            problems.append(_prob("OPERATIONAL", "reader", f"newspaper reader {today}: "
                                  + (f"last status {last}" if last else "no run recorded in news-facts runs.log")))
        checks["reader"] = {"state": st, "date": today.isoformat(), "last_status": last,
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
        checks["morning_run"] = {"state": st, "date": today.isoformat(), "ran": bool(mo), "succeeded": bool(mo_ok),
                                 "list_published": published, "replaced_by_a_later_list": superseded and not published,
                                 "runs": [x["run_id"] for x in mo][-3:]}
        if st == "PROBLEM":
            problems.append(_prob("OPERATIONAL", "morning_run", f"morning list of {today} not published"
                                  + (f" ({len(mo) - len(mo_ok)} failed run(s))" if mo and not mo_ok else
                                     " (no morning run)" if not mo else " (run green but latest.json is not today's morning list)")))

    # 5. NSE filings facts of TODAY from filings-facts runs.log (AUD-A-07; DEV_GAP until the free route is live)
    ps = ((latest or {}).get("pipeline_status") or {}).get("sources") or {} if isinstance(latest, dict) else {}
    list_fstate = (t.get("news_status") or {}).get("filings_state") or (ps.get("red_flags_nse_filings_facts") or {}).get("state")
    fr = [x for x in (filings or []) if x["date"] == today.isoformat()]
    failed = fr[-1]["failed"] if fr else []
    if fr:
        fstate = fr[-1]["status"]                       # OK / PARTIAL / FAILED as the reader published it
    elif not session_today:
        fstate = "NOT_A_SESSION"
    elif now < dt.datetime.combine(today, READER_DUE, IST):
        fstate = "PENDING"
    else:
        fstate = "MISSING"
    checks["nse_filings"] = {"state": fstate, "date": today.isoformat(), "failed_feeds": failed,
                             "source": "filings-facts runs.log" if filings is not None else
                             "filings-facts runs.log not readable", "list_filings_state": list_fstate}
    if fstate in ("PARTIAL", "FAILED", "MISSING"):
        problems.append(_prob("OPERATIONAL" if FILINGS_ROUTE_LIVE else "DEV_GAP", "nse_filings",
                              f"NSE filings facts {today} {fstate}"
                              + (f" ({', '.join(failed)} failed)" if failed else "")
                              + ("" if FILINGS_ROUTE_LIVE else " (the free filings route is pending, batch R)")))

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

    # 7. the run_status banner (O-5)
    rs = run_status if isinstance(run_status, dict) else {}
    showing = rs.get("status") == "FAILED" and str(rs.get("failed_at_ist") or "")[:10] == today.isoformat() and not (
        checks.get("morning_run", {}).get("list_published"))
    checks["run_status"] = {"status": rs.get("status"), "failed_step": rs.get("failed_step"),
                            "failed_at_ist": rs.get("failed_at_ist"), "banner_showing": showing}

    # 8. constants past their date (O-7 / O-8) and the holiday list
    # B4-7: the NSE holiday list is never OPERATIONAL. A past year's list is history (ignored even if an older
    # latest.json still lists it as expired); the current year's list missing or past its date is an amber note
    # (sessions are then confirmed from the NSE MCP data alone, O.3).
    ce = ps.get("constants_expiry") or {}
    expired, holiday = [], []
    for x in ce.get("expired") or []:
        k = str(x.get("key") if isinstance(x, dict) else x)
        fam = x.get("family") if isinstance(x, dict) else None
        hy = _HOLIDAY_KEY.match(k)
        if fam == "holiday_list" or hy:
            if not (hy and hy.group(1) and int(hy.group(1)) < today.year):
                holiday.append(k)
            continue
        expired.append(k)
    hol_missing = ce.get("holiday_list_missing")
    checks["constants"] = {"expired": expired, "next_end": ce.get("next_end"),
                           "holiday_list": hol_missing or (f"out of date: {', '.join(holiday)}" if holiday else "ok")}
    for k in expired:
        problems.append(_prob("OPERATIONAL", "constants", f"CONSTANT_OUT_OF_DATE_{k.upper()}: a hand-kept constant "
                                                          "is past its date and blocks the numbers it feeds"))
    if hol_missing:
        notes.append(f"{hol_missing}: the NSE holiday list for this year is not in engine/config/nse_holidays.json; "
                     "sessions are confirmed from the NSE MCP data alone. Add it from NSE's own circular.")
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

    ops = [p for p in problems if p["class"] == "OPERATIONAL"]
    return {"schema": SCHEMA, "checked_ist": now.isoformat(timespec="seconds"), "trigger": trigger,
            "expected_session": S, "session_today": session_today, "checks": checks, "problems": problems,
            "notes": notes, "operational": len(ops), "dev_gaps": len(problems) - len(ops), "ok": not ops}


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
    lines = [f"HEALTH {'OK' if rec['ok'] else 'RED'}: {rec['operational']} operational problem(s), {rec['dev_gaps']} "
             f"dev gap(s); expected session {rec['expected_session']}; checked {rec['checked_ist']}"]
    for k, v in rec["checks"].items():
        lines.append(f"  {k}: " + ", ".join(f"{a}={b}" for a, b in v.items() if b not in (None, [], "")))
    for p in rec["problems"]:
        lines.append(f"  {p['class']} {p['check']}: {p['text']}")
    for n in rec["notes"]:
        lines.append(f"  NOTE {n}")
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--daily-log")
    ap.add_argument("--news-facts-runs")
    ap.add_argument("--filings-runs", help="runs.log of branch filings-facts (read-only copy; AUD-A-07)")
    ap.add_argument("--md-manifest")
    ap.add_argument("--md-subject")
    ap.add_argument("--latest")
    ap.add_argument("--run-status")
    ap.add_argument("--tags")
    ap.add_argument("--now")
    ap.add_argument("--trigger")
    ap.add_argument("--reader-config", help="news_reader.json with the B4-8 reader_expected switch (default: repo copy)")
    ap.add_argument("--append-to", required=True, help="folder: the record goes to <folder>/health/<IST date>.json")
    a = ap.parse_args(argv)
    from build_latest import load_holidays
    from ops.schedule_guard import expected_session_info
    now = dt.datetime.fromisoformat(a.now).astimezone(IST) if a.now else dt.datetime.now(IST)
    hdoc = load_holidays()
    hol = set((hdoc.get("dates") or {}).keys())
    years = {int(y) for y in (hdoc.get("years") or ())} if hdoc.get("status") == "ok" else set()
    tags = {x.strip().split("refs/tags/")[-1].removesuffix("^{}") for x in (read_text(a.tags) or "").splitlines() if x.strip()}
    manifest, subject = read_json(a.md_manifest), (read_text(a.md_subject) or "").strip() or None
    expected, note = expected_session_info(now, manifest, subject or "", hdoc)
    rec = build(now, expected=expected, holidays=hol, logs=daily_logs(a.daily_log),
                runs=reader_runs(read_text(a.news_facts_runs)), manifest=manifest,
                md_subject=subject, latest=read_json(a.latest),
                run_status=read_json(a.run_status), tags=tags, trigger=a.trigger,
                filings=filings_runs(read_text(a.filings_runs)), reader_switch=load_reader_switch(a.reader_config),
                list_years=years, session_note=note)
    out = Path(a.append_to) / "health" / f"{now.date().isoformat()}.json"
    doc = append(out, rec)
    print("\n".join(summary(rec)))
    print(f"health record {len(doc['records'])} appended to {out}")
    return 0 if rec["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
