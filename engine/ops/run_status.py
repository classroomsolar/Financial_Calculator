"""Batch O, step O.2 (decision 18 as Jay worded it): a failed morning run says so on the website and retries once.

When a daily-run in mode morning fails (a step went red) or is killed (timeout, runner lost, cancelled), job
`on-failure` of .github/workflows/daily_run.yml runs this helper. It writes the small public-safe status file
website/data/run_status.json, which the Today page reads (wealth_core.js runStatusView), and says whether the
workflow should dispatch the one automatic retry:

  {"schema": "run_status 1", "status": "FAILED", "mode": "morning", "failed_step": "Build latest.json (real sources,
   schema 2.1)", "failed_at_ist": "2026-12-11T10:36+05:30", "retry_at_ist": "2026-12-11T10:41+05:30" | null,
   "attempt": 1, "max_attempts": 2, "note": "..."}

Nothing personal is ever written: only these keys (ALLOWED_KEYS), a step name cleaned to plain characters, IST
times and small integers. The file never holds a holding, an amount or an account.

Retry rules (no loop is possible):
  * attempt 1 failed -> one retry (trigger retry, attempt 2) RETRY_WAIT_MIN minutes later, when that time is still
    inside the morning window (morning_from of day_times.json to 15:30 IST, the same window as the backup slot, schedule_guard); outside it there
    is no retry: the evening run publishes the next list.
  * attempt 2 failed -> no retry. The outside timer's backup slot and its look at `watch`, and GitHub's fallback crons
    (often hours late; one that arrives by 15:30 counts, 08-1) still run if no morning run succeeded today (their gate counts only successful morning runs).
The retry itself goes through the same gate as the backup: it skips when a morning run has succeeded meanwhile.

Audit 1 (P12-4): the failed run holds the queue `daily-run` until its pause is over. When another morning run waits in that
queue (waiting_run), it is the second try: no pause, no retry, and the page names it. If it fails too, its own job
`on-failure` waits and starts the retry.

CLI:
  python engine/ops/run_status.py failure --mode morning --failed-step TEXT --result failure|cancelled
         --attempt N [--now ISO] [--run-id ID] --out website/data/run_status.json
  python engine/ops/run_status.py wait --seconds N --run-id ID      -> the pause; prints the ID of a run that waits, or nothing
         (--run-id and wait ask the Actions API with GH_TOKEN and GITHUB_REPOSITORY; no answer = nobody waits)
  -> failure prints key=value lines for $GITHUB_OUTPUT: retry=true|false, retry_wait_s=N, retry_at_ist=..., failed_step=...
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from ops.day_times import T  # noqa: E402 - one switch for the morning's times (D215)

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SCHEMA = "run_status 1"
MAX_ATTEMPTS = 2
RETRY_WAIT_MIN = 5
WINDOW_FROM = T["morning_from"]       # = schedule_guard.MORNING_COUNTS_FROM
WINDOW_UNTIL = dt.time(15, 30)    # = schedule_guard.MORNING_BACKUP_UNTIL
ALLOWED_KEYS = ("schema", "status", "mode", "failed_step", "failed_at_ist", "retry_at_ist", "attempt",
                "max_attempts", "note")
STEP_MAX = 80
LOOK_EVERY_S = 15                 # P12-4: how often the pause looks into the queue
# A run asked for by the reader, the timer or Jay that has not started yet. GitHub's own late clock is left out (its gate may send it
# away), and so is a retry (it was asked for with a pause before it).
_WAITING = re.compile(r"\bmode morning trigger (?:reader|timer|manual) attempt 1\b")
_NOT_STARTED = ("queued", "pending", "waiting", "requested")
KILLED = "run killed or cancelled (timeout or runner lost)"
UNKNOWN = "unknown step (see the run log)"


class StatusError(ValueError):
    pass


def clean_step(text: str | None, result: str = "failure") -> str:
    """The failed step's name as plain public text: letters, digits, spaces and . , : ( ) / + - only, at most 80
    characters. Empty -> KILLED for a cancelled / killed run, else UNKNOWN. A PAN-like code or a digit run of 6 or
    more (an account- or phone-like number) is never kept."""
    t = re.sub(r"[^A-Za-z0-9 .,:()/+\-]", " ", str(text or ""))
    t = re.sub(r"(?<![A-Za-z0-9])[A-Za-z]{5}[0-9]{4}[A-Za-z](?![A-Za-z0-9])", "#", t)     # PAN-like
    t = re.sub(r"\d{6,}", "#", t)
    t = re.sub(r"\s+", " ", t).strip()[:STEP_MAX].strip()
    if t:
        return t
    return KILLED if (result or "").strip() == "cancelled" else UNKNOWN


def _iso(t: dt.datetime) -> str:
    return t.astimezone(IST).isoformat(timespec="minutes")


def waiting_run(doc, run_id) -> str | None:
    """The ID of another morning run on main that waits in the queue (P12-4), or None. doc = the Actions API's answer."""
    for r in (doc.get("workflow_runs") or []) if isinstance(doc, dict) else []:
        if (isinstance(r, dict) and r.get("status") in _NOT_STARTED and str(r.get("id")) != str(run_id)
                and r.get("head_branch") == "main" and _WAITING.search(str(r.get("display_title") or ""))):
            return str(r["id"])
    return None


def github_runs(repo: str, fetch=None):
    """The newest runs of daily_run.yml. Raises when GitHub does not answer."""
    path = f"repos/{repo}/actions/workflows/daily_run.yml/runs?per_page=30"
    if fetch:
        return fetch(path)
    req = urllib.request.Request("https://api.github.com/" + path, headers={
        "Authorization": "Bearer " + os.environ.get("GH_TOKEN", ""), "Accept": "application/vnd.github+json",
        "User-Agent": "marketmind-run-status"})
    with urllib.request.urlopen(req, timeout=20) as r:        # noqa: S310 - fixed https host
        return json.loads(r.read().decode("utf-8"))


def look(run_id, repo: str, fetch=None) -> str | None:
    """waiting_run, with "no answer" = nobody waits: the pause and the retry then go on as before P12-4."""
    try:
        return waiting_run(github_runs(repo, fetch), run_id)
    except Exception as e:  # noqa: BLE001 - the retry must never hang on this look
        print(f"the queue could not be read ({type(e).__name__})", file=sys.stderr)
        return None


def wait_for_retry(seconds: float, run_id, repo: str, fetch=None, *, sleep=time.sleep, clock=time.monotonic) -> str | None:
    """The pause before the retry. Ends at once with the ID of a run that waits, or after `seconds` with None."""
    end = clock() + seconds
    while (left := end - clock()) > 0:
        if (other := look(run_id, repo, fetch)):
            return other
        sleep(min(LOOK_EVERY_S, left))
    return None


def failure_status(mode: str, failed_step: str | None, result: str, attempt, now: dt.datetime,
                   wait_min: int = RETRY_WAIT_MIN, waiting: str | None = None) -> tuple[dict, bool]:
    """-> (status document, retry?). waiting = the ID of a run that waits already (P12-4): it starts now, no retry is needed."""
    if mode != "morning":
        raise StatusError(f"only a morning run writes run_status.json, not {mode!r}")
    s = str(attempt if attempt is not None else "").strip() or "1"
    if not s.isdigit() or not 1 <= int(s) <= MAX_ATTEMPTS:
        raise StatusError(f"attempt {attempt!r} is not 1..{MAX_ATTEMPTS}")
    att = int(s)
    now = now.astimezone(IST)
    retry_at = now if waiting else now + dt.timedelta(minutes=wait_min)
    in_window = WINDOW_FROM <= retry_at.time() <= WINDOW_UNTIL and retry_at.date() == now.date()
    next_waits = bool(waiting) and in_window
    retry = att < MAX_ATTEMPTS and in_window and not waiting
    if next_waits:
        note = ("Another run was already waiting: it starts now and is the next try. "
                "The list below is the last one published.")
    elif retry:
        note = (f"One automatic retry (attempt {att + 1} of {MAX_ATTEMPTS}) starts about {_iso(retry_at)[11:16]} IST. "
                "The list below is the last one published.")
    elif att >= MAX_ATTEMPTS:
        note = ("The automatic retry failed too; no more automatic retries. The timer looks again at "
                f"{T['watch']:%H:%M} IST, and GitHub's own fallback runs (often late; until 15:30 IST) still try if no "
                "morning run succeeded today. The list below is the last one published.")
    else:
        note = ("No automatic retry: it would start outside the morning window ("
                f"{WINDOW_FROM:%H:%M}-{WINDOW_UNTIL:%H:%M} IST). The evening run "
                "publishes the next list. The list below is the last one published.")
    doc = {"schema": SCHEMA, "status": "FAILED", "mode": mode, "failed_step": clean_step(failed_step, result),
           "failed_at_ist": _iso(now), "retry_at_ist": _iso(retry_at) if retry or next_waits else None, "attempt": att,
           "max_attempts": MAX_ATTEMPTS, "note": note}
    check_public_safe(doc)
    return doc, retry


def check_public_safe(doc: dict) -> None:
    """The file goes to the public website folder: only the known keys, and no PAN-, e-mail- or account-like text."""
    extra = set(doc) - set(ALLOWED_KEYS)
    if extra:
        raise StatusError(f"run_status.json: keys not allowed: {sorted(extra)}")
    text = json.dumps(doc)
    for pat in (r"[A-Z]{5}[0-9]{4}[A-Z]", r"[\w.+-]+@[\w-]+\.[\w.]+", r"(?<![\d-])\d{9,}(?!\d)"):
        if re.search(pat, text):
            raise StatusError(f"run_status.json: text matches a private-data pattern ({pat})")


def write(doc: dict, out) -> Path:
    check_public_safe(doc)
    p = Path(out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    return p


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("failure")
    f.add_argument("--mode", required=True)
    f.add_argument("--failed-step", default="")
    f.add_argument("--result", default="failure")
    f.add_argument("--attempt", default="1")
    f.add_argument("--now")
    f.add_argument("--wait-min", type=int, default=RETRY_WAIT_MIN)
    f.add_argument("--run-id", help="look for another morning run in the queue (P12-4)")
    f.add_argument("--out", required=True)
    w = sub.add_parser("wait")
    w.add_argument("--seconds", type=float, required=True)
    w.add_argument("--run-id", required=True)
    a = ap.parse_args(argv)
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if a.cmd == "wait":
        other = wait_for_retry(a.seconds, a.run_id, repo)
        if other:
            print(other)
        return 0
    now = dt.datetime.fromisoformat(a.now).astimezone(IST) if a.now else dt.datetime.now(IST)
    try:
        doc, retry = failure_status(a.mode, a.failed_step, a.result, a.attempt, now, a.wait_min,
                                    look(a.run_id, repo) if a.run_id else None)
    except StatusError as e:
        print(f"::error::{e}", file=sys.stderr)
        return 2
    write(doc, a.out)
    print(f"retry={'true' if retry else 'false'}")
    print(f"retry_wait_s={a.wait_min * 60 if retry else 0}")
    print(f"retry_at_ist={doc['retry_at_ist'] or ''}")
    print(f"failed_step={doc['failed_step']}")
    print(f"attempt={doc['attempt']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
