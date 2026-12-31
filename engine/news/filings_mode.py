"""Filing facts publisher for the filings step of the Claude 09:30 reader task (W6; D30: the separate 10:30 market
digest task is retired, 9 Dec 2026). Stdlib only.

The reader task's filings sub-agent (red-flag rules: india-745-morning-digest skill) reads the NSE filings RSS feeds
with engine/news/filings_fetch.py and publishes the red-flag filings it found as FACTS, with the same pattern as the
newspaper reader (removed on 29 Dec 2026). A GitHub runner got HTTP 200 on all six feeds on 11 and
12 Dec 2026; the runner route (Jay's choice #1 (a), D82) is built in plan item RU-2.

  python engine/news/filings_mode.py check   --in /tmp/filings_in_D.json --date D
  python engine/news/filings_mode.py publish --in /tmp/filings_in_D.json --date D [--remote origin]

Input (shape and field rules: engine/redflags/filings.py):
  {"date": "D", "items": [{symbol, company, type, title, link, published_ist, summary, source, link_kind?,
   date_kind?}], "feeds": {...}, "feed_notes": {...}}   (copy feeds / feed_notes from the filings_fetch output)
  An empty items list is valid (a quiet morning is still published, so the engine sees the digest ran).
  Feed states quiet / undated / stale_source are not failures (NF-1 G006): only "failed" makes the file PARTIAL.
publish commits ONLY <D>/filings_<D>.json, runs.log and the fixed no-deploy marker website/vercel.json
(engine/ops/nodeploy.py, WEB-03) to the orphan branch `filings-facts` (never `main`, never any other branch),
refuses anything else that would be staged, and retries the push on HTTP 429. The engine
reads the branch from .data/filings-facts (engine/decision/redfeed.py) and works without it (status MISSING).
No PDF, no page text, no article text: own-words summaries of 40 words or fewer only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))
REPO = ENGINE.parent

from news import branch_fetch  # noqa: E402
from ops import nodeploy  # noqa: E402
from redflags import filings  # noqa: E402

IST = filings.IST
BRANCH = filings.BRANCH
PUSH_RETRIES = 6
PUSH_RETRY_SLEEP_S = 15


def _git(args, cwd, runner=subprocess.run):
    return runner(["git", *args], cwd=str(cwd), capture_output=True, text=True)


def load_input(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check(path, date: str) -> tuple[int, list[dict]]:
    """-> (exit code, valid items). Prints every problem; exit 0 only when the file is publishable."""
    try:
        dt.date.fromisoformat(date)
        doc = load_input(path)
    except (OSError, ValueError) as e:
        print(f"check: FAIL - input unreadable or bad date ({type(e).__name__}: {str(e)[:120]})")
        return 1, []
    names = filings.universe_names()
    resolve = None
    try:                                    # the newspaper resolver (aliases, short names) as the second name test
        from news import output as news_output, resolver as news_resolver
        resolve = news_resolver.from_config(news_output.load_config(ENGINE / "config" / "news_reader.json")).resolve
    except Exception as e:  # noqa: BLE001
        print(f"check: note the resolver could not be loaded ({type(e).__name__}); names are compared directly")
    if not names:
        print("check: note the universe list could not be read; company names are NOT checked against symbols")
    problems, items = filings.check_input(doc, date, names=names, resolve=resolve)
    for it in items:
        if it.get("link_kind") == "feed" or it.get("date_kind") == "fetched":
            print(f"check: note {it['symbol']} {it['type']}: feed-level link or fetch-time date - the engine keeps it "
                  "SUSPECTED (blocks new buys, never a forced sale; NF-1 G120)")
        if names and it["symbol"].upper() not in names:
            print(f"check: note {it['symbol']} is not in the universe list (name not checked; the engine will "
                  "list it as unresolved)")
    for p in problems[:50]:
        print("check:", p)
    if problems:
        print(f"check: FAIL ({len(problems)} problem(s)) - fix the input and run check again")
        return 1, []
    print(f"check: PASS - {len(items)} filing red flag(s) for {date}")
    return 0, items


SESSION_ID = re.compile(r"[A-Za-z0-9_.-]{1,80}")     # G009


def publish(path, date: str, *, repo: Path = REPO, remote: str = "origin", now: dt.datetime | None = None,
            runner=subprocess.run, sleep=time.sleep, session: str | None = None) -> int:
    if session is not None and not SESSION_ID.fullmatch(session):
        print("publish: REFUSED - --session may hold only letters, digits, '_', '.' and '-' (max 80)")
        return 1
    code, items = check(path, date)
    if code:
        print("publish: REFUSED - the input does not pass check")
        return 1
    raw_in = load_input(path)
    doc = filings.build_doc(date, items, raw_in.get("feeds"), now or dt.datetime.now(IST),
                            feed_notes=raw_in.get("feed_notes"))
    errs = filings.check_doc(doc)
    if errs:
        print("publish: REFUSED - built file is not valid: " + "; ".join(errs[:3]))
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="filings_pub_"))
    wt = tmp / "wt"
    try:
        state = branch_fetch.fetch(repo, remote, BRANCH, runner=runner, sleep=sleep)
        if state == "error":                 # audit #4 D15: no answer is not "no such branch"
            print(f"publish: branch {BRANCH} could not be read - nothing published")
            return 1
        if state == "ok":
            r = _git(["worktree", "add", "-q", "-B", BRANCH, str(wt), "FETCH_HEAD"], repo, runner)
        else:
            _git(["branch", "-D", BRANCH], repo, runner)
            r = _git(["worktree", "add", "-q", "--detach", str(wt)], repo, runner)
            if r.returncode == 0:
                for args in (["checkout", "-q", "--orphan", BRANCH], ["rm", "-rqf", "--ignore-unmatch", "."],
                             ["clean", "-fdqx"]):
                    r = _git(args, wt, runner)
                    if r.returncode != 0:
                        break
        if r.returncode != 0:
            print(f"publish: git worktree failed: {r.stderr.strip()[:200]}")
            return 1
        (wt / date).mkdir(exist_ok=True)
        dest = wt / date / f"filings_{date}.json"
        if dest.exists():
            try:
                prev = json.loads(dest.read_text(encoding="utf-8"))
            except ValueError:
                prev = None
            if isinstance(prev, dict) and prev.get("mode") == filings.RUNNER_MODE:      # 06-7
                print(f"publish: {date} already holds the GitHub runner's edition (runner_route.mode source): kept, "
                      "nothing published")
                return 0
            strip = lambda d: {k: v for k, v in (d or {}).items() if k != "generated_at_ist"}  # noqa: E731
            if prev is not None and strip(prev) == strip(doc):
                print(f"publish: {date} is already on {BRANCH} with the same content - nothing to do (idempotent)")
                return 0
        (wt / date / f"filings_{date}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n",
                                                        encoding="utf-8")
        with (wt / "runs.log").open("a", encoding="utf-8") as fh:
            failed = filings.failed_feeds(doc["feeds"])     # AUD-A-01: PARTIAL lines name the failed feeds
            fh.write(f"{date} {doc['status']} {filings.MODE} items={len(items)} "
                     f"{(now or dt.datetime.now(IST)).astimezone(IST).isoformat(timespec='seconds')}"
                     + (f" failed={'|'.join(failed)}" if failed else "")
                     + (f" session={session}" if session else "") + "\n")
        nodeploy.write(wt)          # WEB-03: this branch must never start a Vercel build
        _git(["add", "-A"], wt, runner)
        staged = [s for s in _git(["diff", "--cached", "--name-only"], wt, runner).stdout.splitlines() if s.strip()]
        allowed = {f"{date}/filings_{date}.json", "runs.log", nodeploy.VERCEL_PATH}
        bad = [s for s in staged if s not in allowed]
        if bad:
            print(f"publish: REFUSED - would stage files other than the filings facts: {bad[:5]}")
            return 1
        if not staged:
            print("publish: nothing changed")
            return 0
        c = _git(["-c", "user.name=filings-digest-bot", "-c",
                  "user.email=filings-digest-bot@users.noreply.github.com",
                  "commit", "-qm", f"filings facts {date} ({doc['status']}, {len(items)} item(s))"], wt, runner)
        if c.returncode != 0:
            print(f"publish: commit failed: {c.stderr.strip()[:200]}")
            return 1
        for i in range(PUSH_RETRIES):
            p = _git(["-c", "push.negotiate=true", "push", "-q", remote, f"{BRANCH}:{BRANCH}"], wt, runner)
            if p.returncode == 0:
                print(f"publish: pushed {date}/filings_{date}.json to {BRANCH} ({doc['status']}, {len(items)} item(s))"
                      + (f"; failed feed(s): {', '.join(filings.failed_feeds(doc['feeds']))}" if doc["status"] == "PARTIAL" else ""))
                return 0
            if "429" not in (p.stderr + p.stdout) or i == PUSH_RETRIES - 1:
                print(f"publish: push failed: {p.stderr.strip()[:200]}")
                return 1
            sleep(PUSH_RETRY_SLEEP_S)
        return 1
    finally:
        _git(["worktree", "remove", "--force", str(wt)], repo, runner)
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="filing-facts tools of the 09:30 reader task's filings step (branch filings-facts)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check", "publish"):
        a = sub.add_parser(name)
        a.add_argument("--in", dest="inp", required=True)
        a.add_argument("--date", required=True)
        if name == "publish":
            a.add_argument("--remote", default="origin")
            a.add_argument("--session", help="the Claude session id that did the work; written to runs.log")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        return check(a.inp, a.date)[0]
    return publish(a.inp, a.date, remote=a.remote, session=a.session)


if __name__ == "__main__":
    sys.exit(main())
