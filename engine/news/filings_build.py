"""NSE filings on the GitHub runner (plan item RU-2; gaps G013, G119, G133; register D82 #1 (a), R.1b). Stdlib only.

What it does, three times a weekday (G119: NSE's Announcements feed keeps only the current day's items, so filings
made after the close would be lost by a single morning fetch):
  evening  daily_run mode evening (after the market-data run), before the data-branch checkout
  late     .github/workflows/filings_fetch.yml, cron 23:43 IST Mon-Fri (or a workflow_dispatch; the outside timer's
           `filingsLate` trigger is added when OH-2 brings the timer into the repo)
  morning  daily_run mode morning, before the data-branch checkout
Each fetch serves ONE file, the next morning's: evening / late -> the next NSE session; morning -> today. Window: from
15:30 IST of the session before that date (as the Claude filings step, D30).

Steps: fetch the six feeds with engine/news/filings_fetch.py (the NF-1 feed states; the undated Reason For
Encumbrance items are told apart by the seen-set of the earlier fetches, D98 (4)) -> the DETERMINISTIC builder turns
every item that shows a red-flag type into a filings fact in exactly the schema of the Claude route
(engine/redflags/filings.py, mode "runner_rss"):
  type     the engine's own red-flag keyword table (redflags.rules.classify, the table filing_evidence checks with)
           on "<feed title> - <description>"; a negated mention or a trade "in the scrip of" others gives nothing;
           every item of the Reason For Encumbrance feed is pledge_increase (the feed is the disclosure itself)
  symbol   news.resolver.from_config (NF-2: the one resolver, with the NSE equity list of NF-3 when installed);
           EXACT routes only, never FUZZY - a wrong company could get a CONFIRMED sell; unresolved = listed, not guessed
  level    NOT decided here: the engine's rules.filing_evidence (D20 / Dec21) gives CONFIRMED only for a hard event or
           a strong cue in the title on the filing's own link; a pledge, a feed link or a fetch-time date = SUSPECTED
  summary  own words, 40 or fewer; the title keeps NSE's own words cut to 200 characters (keyword kept)
-> merged with the facts already published for that date (so a filing NSE has dropped stays) -> published to branch
filings-facts (never main), with retries from a fresh fetch when another publisher pushed first.

PROOF vs SOURCE (engine/config/nse_filings_feeds.json runner_route.mode; anything else = proof, fail safe):
  proof   (RU-2, until gate P4 passes) files only under runner/: runner/<D>/filings_<D>.json, runner/state.json
          (seen-set ids of the undated feeds + the last fetch time; no filing text), runner/proof.log (one JSON line
          per fetch: each feed's state, item counts, new items, published). The engine (redflags.filings.load_window
          reads only top-level <D>/ folders) and the health check (top-level runs.log) keep reading the Claude
          edition, so nothing is counted twice. A fault is a ::warning::, exit 0, never a red run.
  source  (RU-3 flips it when P4 passes) the top-level <D>/filings_<D>.json + a runs.log line "D STATUS runner_rss
          items=N TS" (the Claude step stops publishing then); runner/state.json and runner/proof.log as above; a
          publish that fails exits 1.
The raw fetch output (with NSE's description text) is never published; only facts with own-words summaries.

  python engine/news/filings_build.py run --slot evening|late|morning --publish [--run-id ID] [--remote origin]
  python engine/news/filings_build.py run --slot morning --out DIR          (no git; files written to DIR)
  python engine/news/filings_build.py proof-check --log runner/proof.log [--now ISO]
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
import urllib.request
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))
REPO = ENGINE.parent

from decision import calendar  # noqa: E402
from news import filings_fetch as ff  # noqa: E402
from ops import nodeploy  # noqa: E402
from redflags import filings, rules  # noqa: E402

IST = filings.IST
BRANCH = filings.BRANCH
SLOTS = ("evening", "late", "morning")
MODES = ("proof", "source")
PROOF_DIR = "runner"
STATE_PATH = f"{PROOF_DIR}/state.json"
PROOF_LOG = f"{PROOF_DIR}/proof.log"
STATE_SCHEMA = "filings-runner-state-1.0"
# resolver routes a runner fact may use: exact only (resolver.py routes 1-3c); FUZZY never, UNRESOLVED gives nothing
EXACT_ROUTES = frozenset({"EXACT_SYMBOL", "EXACT_NAME", "ALIAS", "SHORT_NAME", "ALL_NSE_NAME", "ALL_NSE_SYMBOL"})
# a feed whose every item is one event type (the feed is the disclosure itself)
TYPE_BY_FEED = {"Reason For Encumbrance": "pledge_increase"}
WINDOW_FROM = dt.time(15, 30)          # 15:30 IST of the session before the file date (D30)
MORNING_FROM = dt.time(9, 0)           # an evening / late fetch that starts after midnight but before 09:00 serves today
PUSH_TRIES = 5
PUSH_RETRY_SLEEP_S = 15
TITLE_MAX, COMPANY_MAX, KW_MAX = 200, 120, 60
OK_STATES_DEFAULT = ("ok", "quiet", "undated", "stale_source")


# ---------------------------------------------------------------- config and dates
def runner_mode(cfg: dict) -> str:
    """runner_route.mode -> 'proof' | 'source'. Anything missing or unknown = 'proof' (never the source by accident)."""
    m = ((cfg or {}).get("runner_route") or {}).get("mode")
    return m if m in MODES else "proof"


def target_date(slot: str, now: dt.datetime, holidays: dict | None) -> dt.date:
    """The file date a fetch serves: morning -> today (or the next session); evening / late -> the next session (an
    evening / late fetch that GitHub starts after midnight but before 09:00 IST serves that day)."""
    if slot not in SLOTS:
        raise ValueError(f"slot {slot!r} is not one of {list(SLOTS)}")
    now = now.astimezone(IST)
    d = now.date()
    if slot == "morning" or now.time() < MORNING_FROM:
        return d if calendar.is_session(d, holidays) else calendar.next_session(d, holidays)
    return calendar.next_session(d, holidays)


def window_start(target: dt.date, holidays: dict | None) -> dt.datetime:
    """15:30 IST of the NSE session before `target`."""
    d = target - dt.timedelta(days=1)
    while not calendar.is_session(d, holidays):
        d -= dt.timedelta(days=1)
    return dt.datetime.combine(d, WINDOW_FROM, IST)


# ---------------------------------------------------------------- the deterministic builder
def company_of(title: str) -> str:
    """'Bosch Limited - Ex-Date: 23-Dec-2026' -> 'Bosch Limited' (NSE puts the company first in every feed title)."""
    return " ".join((title or "").split(" - ")[0].split())[:COMPANY_MAX]


def _word_span(text: str, kw: str) -> tuple[int, int] | None:
    i = text.lower().find((kw or "").lower())
    if not kw or i < 0:
        return None
    j = i + len(kw)
    while i > 0 and text[i - 1].isalnum():
        i -= 1
    while j < len(text) and text[j].isalnum():
        j += 1
    return i, j


def keyword_phrase(text: str, kw: str) -> str:
    """The classifier's match widened to whole words ('pledg' -> 'pledge')."""
    sp = _word_span(text, kw)
    return text[sp[0]:sp[1]] if sp else (kw or "")


def item_types(it: dict) -> list[tuple[str, str | None]]:
    """[(event type, keyword or None)] for one raw feed item; [] = not a red-flag candidate."""
    feed = it.get("feed") or ""
    if feed in TYPE_BY_FEED:
        return [(TYPE_BY_FEED[feed], None)]
    desc = it.get("description") or ""
    text = f"{it.get('title') or ''} - {desc}" if desc else (it.get("title") or "")
    if re.search(rules.SCRIP_OF, text, re.I):
        return []                       # trading in the company's shares by other people (rules.filing_evidence)
    found = rules.classify(text)
    return [(t, keyword_phrase(text, v["keyword"])) for t, v in sorted(found.items()) if not v["negated"]]


def title_for(company: str, description: str, feed: str, kw: str | None) -> str:
    """'<company> - <NSE's description>' cut to 200 characters, keeping the keyword inside the cut."""
    desc = " ".join((description or "").split())
    if feed in TYPE_BY_FEED:
        desc = f"{feed}: {desc}" if desc else feed
    full = f"{company} - {desc}" if desc else company
    if len(full) <= TITLE_MAX:
        return full
    sp = _word_span(desc, kw) if kw else None
    head = f"{company} - "
    if sp and sp[1] > TITLE_MAX - len(head) - 3:
        room = TITLE_MAX - len(head) - 6
        start = max(0, min(sp[0] - 30, sp[1] - room))
        snippet = desc[start:start + room]
        return (head + "..." + snippet + ("..." if start + room < len(desc) else ""))[:TITLE_MAX]
    return full[:TITLE_MAX - 3] + "..."


def summary_for(feed: str, typ: str, kw: str | None) -> str:
    """Own words (40 or fewer), never the filing's text beyond the keyword."""
    if feed in TYPE_BY_FEED:
        return (f"Built by code from NSE's {feed} feed: a promoter encumbrance disclosure. The feed gives no date, "
                "size or link of its own, so it may be an older filing. Verify on NSE.")
    label = rules.LABELS.get(typ, typ)
    k = " ".join((kw or "").split()[:6])[:KW_MAX]
    s = (f"Built by code from NSE's {feed} feed: the filing text shows a {label} (keyword \"{k}\"). The engine's "
         "rules set the level; verify on the NSE link.")
    if len(s.split()) > 40:
        s = f"Built by code from NSE's {feed} feed: the filing text shows a {label}. Verify on the NSE link."
    return s


def facts_from_raw(raw: dict, *, resolve) -> tuple[list[dict], dict]:
    """Raw fetch output -> (fact items, report {flagged, unresolved, skipped})."""
    out, unresolved, skipped = [], [], 0
    for it in raw.get("items") or []:
        types = item_types(it)
        if not types:
            skipped += 1
            continue
        feed = it["feed"]
        company = company_of(it.get("title") or "")
        try:
            rec = resolve(company) if company else {"status": "UNRESOLVED", "nse_symbol": None, "detail": "no name"}
        except Exception as e:  # noqa: BLE001 - a resolver fault never makes a symbol
            rec = {"status": "UNRESOLVED", "nse_symbol": None, "detail": f"resolver error {type(e).__name__}"}
        sym = rec.get("nse_symbol")
        if not sym or rec.get("status") not in EXACT_ROUTES:
            unresolved.append({"feed": feed, "company": company, "types": [t for t, _ in types],
                               "why": str(rec.get("detail") or rec.get("status") or "unresolved")[:200]})
            continue
        for typ, kw in types:
            out.append({"symbol": sym, "company": company, "type": typ,
                        "title": title_for(company, it.get("description") or "", feed, kw),
                        "link": it["link"], "published_ist": it["published_ist"],
                        "summary": summary_for(feed, typ, kw), "source": f"NSE-RSS {feed}",
                        "link_kind": it.get("link_kind", "feed"), "date_kind": it.get("date_kind", "published")})
    return out, {"flagged": len(out), "unresolved": unresolved, "skipped": skipped}


def build(raw: dict, date: str, *, resolve, names: dict | None, now: dt.datetime, old_items=(),
          mode: str = filings.RUNNER_MODE) -> tuple[dict, dict]:
    """Raw fetch output (+ the facts already published for `date`) -> (filings_<date>.json document, report).
    Every item goes through filings.check_input (the Claude route's own checks, incl. the company-name test)."""
    new, rep = facts_from_raw(raw, resolve=resolve)
    old = list(old_items)
    problems, valid = filings.check_input({"date": date, "items": old + new}, date, names=names or {},
                                          resolve=resolve)
    rep["rejected"] = problems
    old_keys = {_key(i) for i in old}
    rep["facts_new"] = sum(1 for i in valid if _key(i) not in old_keys)
    doc = filings.build_doc(date, valid, raw.get("feeds"), now, feed_notes=raw.get("feed_notes") or None, mode=mode)
    return doc, rep


def _key(it: dict) -> tuple:
    return (it["symbol"], it["type"], it["link"], it["title"] if it.get("link_kind") == "feed" else "")


# ---------------------------------------------------------------- state and the proof record
def feed_counts(raw: dict, state: dict | None) -> dict:
    """Per feed {state, window_items, new_items}. New = published after the previous fetch (dated items), or new by
    the seen-set (undated items); with no previous fetch every window item is new."""
    last = None
    try:
        last = dt.datetime.fromisoformat(state["last_fetch_ist"]) if state else None
    except (KeyError, TypeError, ValueError):
        last = None
    out = {}
    for name, st in (raw.get("feeds") or {}).items():
        its = [i for i in raw.get("items") or [] if i.get("feed") == name]
        new = sum(1 for i in its if i.get("date_kind") == "fetched" or last is None
                  or dt.datetime.fromisoformat(i["published_ist"]) > last)
        out[name] = {"state": st, "window_items": len(its), "new_items": new}
    return out


def next_state(raw: dict, prev: dict | None, slot: str) -> dict:
    """runner/state.json: the seen-set of the feeds that need it (undated items) and the last fetch time. Ids only
    (hashes), never filing text; dated feeds need no seen-set (the window and the merge with the published facts
    keep their items)."""
    prev_seen = (prev or {}).get("seen") or {}
    seen = {}
    for name, ids in (raw.get("seen") or {}).items():
        st = (raw.get("feeds") or {}).get(name)
        has_undated = any(i.get("feed") == name and i.get("date_kind") == "fetched" for i in raw.get("items") or [])
        if st == "undated" or has_undated or (st == "failed" and prev_seen.get(name)):
            seen[name] = list(ids)
    return {"schema_version": STATE_SCHEMA, "last_fetch_ist": raw.get("fetched_at_ist"), "last_slot": slot,
            "seen": dict(sorted(seen.items()))}


def merge_state(ours: dict, theirs: dict | None) -> dict:
    """A state another publisher pushed meanwhile: union of the ids (ours first), the later fetch time."""
    if not isinstance(theirs, dict) or theirs.get("schema_version") != STATE_SCHEMA:
        return ours
    seen = {k: list(v) for k, v in ours["seen"].items()}
    for k, v in (theirs.get("seen") or {}).items():
        seen[k] = list(dict.fromkeys(seen.get(k, []) + list(v)))[:ff.SEEN_CAP]
    last = max(x for x in (ours.get("last_fetch_ist"), theirs.get("last_fetch_ist")) if x) \
        if (ours.get("last_fetch_ist") or theirs.get("last_fetch_ist")) else None
    return {**ours, "last_fetch_ist": last, "seen": dict(sorted(seen.items()))}


def judge_proof(records: list[dict], *, holidays: dict | None, now: dt.datetime, days: int = 5,
                ok_states=OK_STATES_DEFAULT, morning_due: dt.time = dt.time(12, 0)) -> dict:
    """Gate P4's rule (decided in RU-2, nse_filings_feeds.json runner_route.proof_rule). A proof day = one NSE session
    (target date) from the first one with an evening fetch: ok when the evening, late and morning fetches each ran
    and published and none of their records names a feed outside ok_states; a record that failed or a fetch still
    missing after `morning_due` on that day = the day fails and the count restarts; still missing before it =
    pending. PASS at `days` ok days in a row."""
    by: dict[str, dict[str, list]] = {}
    for r in records:
        if isinstance(r, dict) and r.get("slot") in SLOTS and r.get("target_date"):
            by.setdefault(r["target_date"], {}).setdefault(r["slot"], []).append(r)
    starts = sorted(d for d, s in by.items() if "evening" in s)
    res = {"verdict": "NOT_STARTED", "streak": 0, "restarts": 0, "passed_days": [], "days": [], "needed": days}
    if not starts:
        return res
    now = now.astimezone(IST)
    d = dt.date.fromisoformat(starts[0])
    last = max(now.date(), max(dt.date.fromisoformat(x) for x in by))
    streak, passed = 0, []
    while d <= last:
        if calendar.is_session(d, holidays):
            iso = d.isoformat()
            slots = by.get(iso, {})
            bad = []
            for s in SLOTS:
                for r in slots.get(s, []):
                    if r.get("published") is not True:
                        bad.append(f"{s} fetch not published")
                    failed = sorted(n for n, f in (r.get("feeds") or {}).items()
                                    if (f or {}).get("state") not in ok_states)
                    if failed:
                        bad.append(f"{s}: {', '.join(failed)} failed")
            missing = [s for s in SLOTS if s not in slots]
            if bad:
                ok, why = False, "; ".join(bad)
            elif missing:
                if now < dt.datetime.combine(d, morning_due, IST):
                    ok, why = None, f"pending: no {', '.join(missing)} fetch yet"
                else:
                    ok, why = False, f"no {', '.join(missing)} fetch"
            else:
                ok, why = True, "3 fetches, every feed read"
            res["days"].append({"date": iso, "ok": ok, "why": why})
            if ok is True:
                streak += 1
                passed.append(iso)
                if streak >= days:
                    res.update(verdict="PASS", streak=streak, passed_days=passed)
                    return res
            elif ok is False:
                res["restarts"] += 1
                streak, passed = 0, []
        d += dt.timedelta(days=1)
    res.update(verdict="IN_PROGRESS", streak=streak, passed_days=passed)
    return res


# ---------------------------------------------------------------- git publish (branch filings-facts only)
def _git(args, cwd, runner=subprocess.run):
    return runner(["git", *args], cwd=str(cwd), capture_output=True, text=True)


def read_branch(repo: Path, remote: str, paths, runner=subprocess.run) -> dict:
    """{path: text or None} from the remote filings-facts head (None = branch or file not there)."""
    out = {p: None for p in paths}
    if _git(["fetch", "-q", remote, BRANCH], repo, runner).returncode != 0:
        return out
    for p in paths:
        r = _git(["show", f"FETCH_HEAD:{p}"], repo, runner)
        if r.returncode == 0:
            out[p] = r.stdout
    return out


def publish_files(compose, *, allowed: set, message: str, repo: Path, remote: str = "origin",
                  runner=subprocess.run, sleep=time.sleep) -> tuple[bool, str]:
    """compose(worktree) -> {relative path: text}, run on a fresh copy of the branch at every try, so a push that
    lost the race (another publisher pushed first) is merged again and retried. Refuses any other staged file."""
    why = "not tried"
    for attempt in range(PUSH_TRIES):
        tmp = Path(tempfile.mkdtemp(prefix="filings_runner_"))
        wt = tmp / "wt"
        try:
            if _git(["fetch", "-q", remote, BRANCH], repo, runner).returncode == 0:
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
                why = f"git worktree failed: {r.stderr.strip()[:200]}"
            else:
                for rel, text in compose(wt).items():
                    p = wt / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(text, encoding="utf-8")
                nodeploy.write(wt)          # WEB-03: this branch must never start a Vercel build
                _git(["add", "-A"], wt, runner)
                staged = [s for s in _git(["diff", "--cached", "--name-only"], wt, runner).stdout.splitlines()
                          if s.strip()]
                bad = [s for s in staged if s not in allowed | {nodeploy.VERCEL_PATH}]
                if bad:
                    return False, f"REFUSED - would stage files other than the runner's filings files: {bad[:5]}"
                if not staged:
                    return True, "nothing changed"
                c = _git(["-c", "user.name=filings-runner-bot", "-c",
                          "user.email=filings-runner-bot@users.noreply.github.com", "commit", "-qm", message],
                         wt, runner)
                if c.returncode != 0:
                    return False, f"commit failed: {c.stderr.strip()[:200]}"
                p = _git(["-c", "push.negotiate=true", "push", "-q", remote, f"{BRANCH}:{BRANCH}"], wt, runner)
                if p.returncode == 0:
                    return True, f"pushed to {BRANCH}"
                why = f"push failed: {(p.stderr or p.stdout).strip()[:200]}"
        finally:
            _git(["worktree", "remove", "--force", str(wt)], repo, runner)
            shutil.rmtree(tmp, ignore_errors=True)
        if attempt < PUSH_TRIES - 1:
            sleep(PUSH_RETRY_SLEEP_S)
    return False, why


# ---------------------------------------------------------------- one fetch
def _json_or_none(text):
    try:
        v = json.loads(text) if text else None
        return v if isinstance(v, dict) else None
    except ValueError:
        return None


def _default_resolver():
    from news import resolver
    cfg = json.loads((ENGINE / "config" / "news_reader.json").read_text(encoding="utf-8"))
    return resolver.from_config(cfg).resolve


def run(slot: str, *, now: dt.datetime | None = None, cfg: dict | None = None, opener=urllib.request.urlopen,
        repo: Path = REPO, remote: str = "origin", publish: bool = True, out_dir: Path | None = None,
        runner=subprocess.run, sleep=time.sleep, holidays: dict | None = None, resolve=None,
        names: dict | None = None, run_id: str | None = None) -> tuple[int, dict]:
    """One fetch: -> (exit code, report). Proof mode always exits 0 (a fault is a ::warning::); source mode exits 1
    when nothing was published."""
    cfg = cfg if cfg is not None else ff.load_config()
    mode = runner_mode(cfg)
    now = (now or dt.datetime.now(IST)).astimezone(IST)
    if holidays is None:
        from build_latest import load_holidays
        holidays = load_holidays(ENGINE / "config" / "nse_holidays.json")
    resolve = resolve or _default_resolver()
    names = names if names is not None else filings.universe_names()
    target = target_date(slot, now, holidays)
    day = target.isoformat()
    since = window_start(target, holidays)
    facts_path = (f"{PROOF_DIR}/{day}/filings_{day}.json" if mode == "proof" else f"{day}/filings_{day}.json")
    if publish:
        got = read_branch(repo, remote, [STATE_PATH], runner)
        state = _json_or_none(got[STATE_PATH])
    else:
        out_dir = Path(out_dir or tempfile.mkdtemp(prefix="filings_runner_out_"))
        state = _json_or_none((out_dir / STATE_PATH).read_text(encoding="utf-8")) \
            if (out_dir / STATE_PATH).exists() else None
    if state is not None and state.get("schema_version") != STATE_SCHEMA:
        state = None
    raw = ff.run(day, since, cfg, opener, sleep, prev={"seen": state.get("seen") or {}} if state else None, now=now)
    counts = feed_counts(raw, state)
    rep = {"slot": slot, "mode": mode, "target_date": day, "since": since.isoformat(timespec="minutes"),
           "feeds": counts, "published": False}

    def compose(root: Path) -> dict:
        old_doc = _json_or_none((root / facts_path).read_text(encoding="utf-8")) if (root / facts_path).exists() else None
        old_items = old_doc["items"] if old_doc and not filings.check_doc(old_doc) and old_doc.get("date") == day else []
        if old_doc and not old_items and old_doc.get("items"):
            rep["note"] = "the published file for this date was not valid; rebuilt from this fetch only"
        doc, brep = build(raw, day, resolve=resolve, names=names, now=now, old_items=old_items)
        rep.update(flagged=brep["flagged"], unresolved=brep["unresolved"], rejected=brep["rejected"],
                   facts_items=len(doc["items"]), facts_new=brep["facts_new"], status=doc["status"])
        on_branch = (root / STATE_PATH).read_text(encoding="utf-8") if (root / STATE_PATH).exists() else None
        st = merge_state(next_state(raw, state, slot), _json_or_none(on_branch))
        record = {"target_date": day, "slot": slot, "mode": mode, "fetched_at_ist": raw["fetched_at_ist"],
                  "run_id": run_id, "since": rep["since"], "feeds": counts,
                  "window_items": len(raw.get("items") or []), "flagged": brep["flagged"],
                  "unresolved": len(brep["unresolved"]), "rejected": len(brep["rejected"]),
                  "facts_items": len(doc["items"]), "facts_new": brep["facts_new"], "status": doc["status"],
                  "published": True}
        log_old = (root / PROOF_LOG).read_text(encoding="utf-8") if (root / PROOF_LOG).exists() else ""
        files = {facts_path: json.dumps(doc, indent=1, ensure_ascii=False) + "\n",
                 STATE_PATH: json.dumps(st, indent=1) + "\n",
                 PROOF_LOG: log_old + json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"}
        if mode == "source":
            runs_old = (root / "runs.log").read_text(encoding="utf-8") if (root / "runs.log").exists() else ""
            failed = filings.failed_feeds(doc["feeds"])
            files["runs.log"] = runs_old + (f"{day} {doc['status']} {filings.RUNNER_MODE} items={len(doc['items'])} "
                                            f"{now.isoformat(timespec='seconds')} slot={slot}"
                                            + (f" failed={'|'.join(failed)}" if failed else "")
                                            + (f" run={run_id}" if run_id else "") + "\n")
        return files

    allowed = {facts_path, STATE_PATH, PROOF_LOG} | ({"runs.log"} if mode == "source" else set())
    if publish:
        ok, why = publish_files(compose, allowed=allowed, repo=repo, remote=remote, runner=runner, sleep=sleep,
                                message=f"filings runner {slot} {day} ({mode}, run {run_id or 'local'})")
    else:
        for rel, text in compose(out_dir).items():
            (out_dir / rel).parent.mkdir(parents=True, exist_ok=True)
            (out_dir / rel).write_text(text, encoding="utf-8")
        ok, why = True, f"written to {out_dir}"
    rep["published"], rep["publish_note"] = ok, why
    warn = "::warning::"       # a GitHub annotation: shown on the run, never a red run by itself
    print(f"filings-runner: {slot} -> {day} (mode {mode}, window from {rep['since']})")
    print("filings-runner: feeds " + ", ".join(f"{k}={v['state']}" for k, v in counts.items()))
    for k, v in counts.items():
        if v["state"] == "failed":
            print(f"{warn}NSE filings feed {k} failed ({mode} mode): {raw['feed_notes'].get(k, '')[:160]}")
    print(f"filings-runner: {sum(v['window_items'] for v in counts.values())} item(s) in the window, "
          f"{rep.get('flagged', 0)} red-flag fact(s) built, {len(rep.get('unresolved') or [])} unresolved, "
          f"{len(rep.get('rejected') or [])} rejected; file {rep.get('facts_items', 0)} item(s) "
          f"({rep.get('facts_new', 0)} new), status {rep.get('status')}")
    for p in (rep.get("rejected") or [])[:10]:
        print(f"filings-runner: rejected {p}")
    if ok:
        print(f"filings-runner: {why}")
        return 0, rep
    print(f"{warn}NSE filings runner ({mode} mode) not published: {why}")
    return (0 if mode == "proof" else 1), rep


# ---------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="NSE filings on the GitHub runner (RU-2): fetch, build, publish")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--slot", required=True, choices=SLOTS)
    g = r.add_mutually_exclusive_group(required=True)
    g.add_argument("--publish", action="store_true", help="publish to branch filings-facts of --remote")
    g.add_argument("--out", help="write the files to this folder instead (no git)")
    r.add_argument("--remote", default="origin")
    r.add_argument("--run-id")
    r.add_argument("--now", help="ISO time (tests / a re-run); default now")
    p = sub.add_parser("proof-check")
    p.add_argument("--log", required=True, help="runner/proof.log (a copy of the branch file)")
    p.add_argument("--now")
    a = ap.parse_args(argv)
    now = dt.datetime.fromisoformat(a.now) if getattr(a, "now", None) else dt.datetime.now(IST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=IST)
    if a.cmd == "proof-check":
        from build_latest import load_holidays
        cfg = ff.load_config()
        rule = (cfg.get("runner_route") or {}).get("proof_rule") or {}
        recs = []
        for ln in Path(a.log).read_text(encoding="utf-8").splitlines():
            try:
                recs.append(json.loads(ln))
            except ValueError:
                continue
        v = judge_proof(recs, holidays=load_holidays(ENGINE / "config" / "nse_holidays.json"), now=now,
                        days=int(rule.get("days", 5)), ok_states=tuple(rule.get("ok_states", OK_STATES_DEFAULT)))
        print(json.dumps(v, indent=1))
        print(f"proof-check: {v['verdict']} ({v['streak']} of {v['needed']} days in a row; {v['restarts']} restart(s))")
        return 0
    cfg = ff.load_config()
    mode = runner_mode(cfg)
    try:
        code, _ = run(a.slot, now=now, cfg=cfg, publish=a.publish, out_dir=Path(a.out) if a.out else None,
                      remote=a.remote, run_id=a.run_id)
        return code
    except Exception as e:  # noqa: BLE001 - proof mode: a WARN, never a red run
        print(f"::warning::NSE filings runner ({mode} mode) stopped: {type(e).__name__}: {str(e)[:200]}")
        if mode == "proof":
            return 0
        raise


if __name__ == "__main__":
    sys.exit(main())
