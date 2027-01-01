"""NSE filings on the GitHub runner (plan item RU-2; gaps G013, G119, G133; register D82 #1 (a), R.1b). Stdlib only.

What it does, three times a weekday (Jay, 22 Dec 2026, D159; G119: NSE's Announcements feed keeps only the current day's items, so filings
made after the close would be lost by a single morning fetch):
  evening, late  .github/workflows/filings_fetch.yml at about 21:30 and 23:45 IST (outside timer, GitHub crons as
           the fallback), whatever the price job does (audit findings 08-2, 10-1)
  morning  daily_run mode morning, before the data-branch checkout
Each fetch serves ONE file, the next morning's: evening / late -> the next NSE session; morning -> today. Window: from
the morning fetch of the session before that date (runner/proof.log), else morning_from of that session, so a filing made
in market hours is in the next file (06-4, audit 21 Dec 2026; before: from 15:30, and it was in no file). A filing seen
twice is merged by its link.

Steps: fetch the six feeds with engine/news/filings_fetch.py (the NF-1 feed states; the undated Reason For
Encumbrance items are told apart by the seen-set of the earlier fetches, D98 (4)) -> the DETERMINISTIC builder turns
every item that shows a red-flag type into a filings fact in exactly the schema of the Claude route
(engine/redflags/filings.py, mode "runner_rss"):
  type     the engine's own red-flag keyword table (redflags.rules.classify, the table filing_evidence checks with)
           on "<feed title> - <description>"; a negated mention or a trade "in the scrip of" others gives nothing;
           every item of the Reason For Encumbrance feed is pledge_increase (the feed is the disclosure itself)
  symbol   news.resolver.from_config (NF-2: the one resolver, with the NSE equity list of NF-3 when installed);
           EXACT routes only, never FUZZY - a wrong company could get a CONFIRMED sell; unresolved = listed, not guessed
  level    NOT decided here: the engine's rules.filing_evidence (D20 / Dec21) gives CONFIRMED only for an exact event
           on the company itself (rules.FILING_CONFIRMS) on the filing's own link; a pledge, a feed link or a
           fetch-time date = SUSPECTED. The full description is read here (06-3) and only the answer is stored
           (text_status, confirms), because the title is cut to 200 characters
  summary  own words, 40 or fewer; the title keeps NSE's own words cut to 200 characters (keyword kept)
  events   NR-2 (G173): every Board Meetings feed item also gives a DATED EVENT (results / board meeting, the meeting
           date read from the item's own text, its link and the feed date) in doc["events"], or a skip with its
           reason in doc["events_skipped"] when the text gives no usable date - never a red flag, never guessed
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
import urllib.parse
import urllib.request
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))
REPO = ENGINE.parent

from decision import calendar, latest21  # noqa: E402
from news import branch_fetch  # noqa: E402
from news import filings_fetch as ff  # noqa: E402
from ops import nodeploy  # noqa: E402
from ops.day_times import T  # noqa: E402
from redflags import filings, rules, subject  # noqa: E402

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
WINDOW_FROM = T["morning_from"]        # 06-4: the session before the file date, when its morning fetch is not recorded (never later than that fetch)
MORNING_FROM = dt.time(9, 0)           # an evening / late fetch that starts after midnight but before 09:00 serves today
PUSH_TRIES = 5
PUSH_RETRY_SLEEP_S = 15
SECOND_TRY_MAX_SPENT_S = 90            # a first round longer than this leaves no room for a second try (G349)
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


def previous_session(target: dt.date, holidays: dict | None) -> dt.date:
    d = target - dt.timedelta(days=1)
    while not calendar.is_session(d, holidays):
        d -= dt.timedelta(days=1)
    return d


def proof_records(text: str | None) -> list[dict]:
    """The readable lines of runner/proof.log."""
    out = []
    for ln in (text or "").splitlines():
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if isinstance(r, dict):
            out.append(r)
    return out


def _fetched(r: dict) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(r["fetched_at_ist"]).astimezone(IST)
    except (KeyError, TypeError, ValueError):
        return None


def _failed_in(r: dict) -> list[str]:
    return sorted(n for n, f in (r.get("feeds") or {}).items() if (f or {}).get("state") == "failed")


def window_start(target: dt.date, holidays: dict | None, records=()) -> dt.datetime:
    """The first morning fetch made on the NSE session before `target` that read every feed (runner/proof.log), else
    WINDOW_FROM of that session (06-4): what was filed after that fetch is in no earlier file."""
    d = previous_session(target, holidays)
    times = [t for r in records if r.get("slot") == "morning" and r.get("target_date") == d.isoformat()
             and r.get("published") is True and not _failed_in(r) for t in [_fetched(r)] if t and t.date() == d]
    return min(times) if times else dt.datetime.combine(d, WINDOW_FROM, IST)


def _over_the_last_try(before: dict | None, at: str, feeds: dict) -> dict:
    """One slot's coverage entry after a new try at `at` (G349, see coverage). before = the entry so far, or None."""
    new = {"fetched_at_ist": at, "feeds": feeds}
    if not before or before["fetched_at_ist"][:10] != at[:10]:       # NSE's feed starts again at midnight
        return new
    was = (before.get("failed_try") or {}).get("read_until") or {}
    until = {n: was.get(n, before["fetched_at_ist"]) for n, st in feeds.items()
             if st == "failed" and before["feeds"].get(n) not in (None, "failed")}
    if not until:
        return new
    if all(st == "failed" for st in feeds.values()):                 # nothing was read: the earlier fetch stands
        new["fetched_at_ist"] = before["fetched_at_ist"]
    new["feeds"] = {n: before["feeds"][n] if n in until else st for n, st in feeds.items()}
    new["failed_try"] = {"fetched_at_ist": at, "read_until": until}
    return new


def standing_feeds(target: dt.date, cov: dict, raw: dict) -> dict:
    """`raw` with the feed states and notes that stand for the file (G349): a feed this fetch could not read, but an
    earlier fetch of the same morning did, keeps that state, and its note says until when it was read. Only the
    morning of the date itself: after an evening fetch the feed goes on until midnight, so there a failure stays."""
    m = cov.get("morning") or {}
    ft = m.get("failed_try") or {}
    if ft.get("fetched_at_ist") != raw.get("fetched_at_ist") or ft["fetched_at_ist"][:10] != target.isoformat():
        return raw
    feeds, notes = dict(raw["feeds"]), dict(raw.get("feed_notes") or {})
    for n, t in ft["read_until"].items():
        feeds[n] = m["feeds"][n]
        notes[n] = (f"read until {t[11:16]} IST; the try at {ft['fetched_at_ist'][11:16]} IST failed: "
                    f"{notes.get(n, 'no reason given')}")[:ff.NOTE_CAP]
    return {**raw, "feeds": feeds, "feed_notes": notes}


def coverage(target: dt.date, records: list[dict], holidays: dict | None = None) -> tuple[dict, list[str]]:
    """What the fetches made for `target` read -> ({slot: {fetched_at_ist, feeds {name: state}}}, gaps) (06-5).
    records = the proof.log records of that date (published ones), this fetch included, oldest first. Gaps:
      "<slot> fetch"        no such fetch (the morning one must be made on the date itself; it is a gap until then). A
                            late fetch on the evening's own day also covers the evening: NSE's feed keeps the whole day
      "<feed> on <date>"    the feed's last read on that calendar day failed: what was filed that day may be lost
      "fetch of <date>"     no fetch on a day without trading between the last session and the file date (audit 1, P1-10)
    An earlier day's failure is never repaired by a later day's fetch, because the feed then no longer holds it.
    G349: a failed try never replaces a good one of the same slot and calendar day. The good state stays, and
    "failed_try" {fetched_at_ist, read_until {feed: time of its last good read}} says until when it holds."""
    recs = sorted((r for r in records if r.get("target_date") == target.isoformat() and r.get("slot") in SLOTS
                   and r.get("published") is True and _fetched(r)), key=_fetched)
    # audit 1 (R3): an evening or late fetch that GitHub started after midnight saw only the new day's feed: what NSE filed that
    # evening is in no file, so it does not count as that fetch (the same rule as judge_proof)
    # audit 1 (P1-10): and it must be the evening of the last session: Saturday's fetch does not hold Friday's filings
    eve = previous_session(target, holidays)
    seen_on = {_fetched(r).date() for r in recs if _fetched(r).time() >= MORNING_FROM}
    by_night = {r["slot"] for r in recs if _fetched(r).date() == eve and _fetched(r).time() >= MORNING_FROM}
    cov, days = {}, {}
    for r in recs:
        feeds = {n: (f or {}).get("state") for n, f in (r.get("feeds") or {}).items()}
        cov[r["slot"]] = _over_the_last_try(cov.get(r["slot"]), r["fetched_at_ist"], feeds)
        for n, st in feeds.items():
            days.setdefault(_fetched(r).date(), {})[n] = st
    gaps = []
    if not by_night & {"evening", "late"}:
        gaps.append("evening fetch")
    if "late" not in by_night:
        gaps.append("late fetch")
    d = eve + dt.timedelta(days=1)
    while d < target:
        if d not in seen_on:
            gaps.append(f"fetch of {d.isoformat()}")
        d += dt.timedelta(days=1)
    if not any(r["slot"] == "morning" and _fetched(r).date() == target for r in recs):
        gaps.append("morning fetch")
    last_day = max(days, default=None)
    for d in sorted(days):
        if d != last_day:                      # the last day's failures are the file's own feed states
            gaps += [f"{n} on {d.isoformat()}" for n, st in sorted(days[d].items()) if st == "failed"]
    return {s: cov[s] for s in SLOTS if s in cov}, gaps


def cut_feeds(target: dt.date, records: list[dict]) -> list[str]:
    """G138: the feeds cut at the item cap (filings_fetch `truncated`) in the fetches made for `target`. NSE's feed starts
    again at midnight, so the last good read of each calendar day counts: a cut evening is not hidden by the small
    morning feed, and a later full read of the same day clears it. A failed try changes nothing."""
    last = {}
    for r in sorted((r for r in records if r.get("target_date") == target.isoformat() and r.get("slot") in SLOTS
                     and r.get("published") is True and _fetched(r)), key=_fetched):
        for n, f in (r.get("feeds") or {}).items():
            if (f or {}).get("state") != "failed":
                last[(_fetched(r).date(), n)] = (f or {}).get("truncated") is True
    return sorted({n for (_, n), cut in last.items() if cut})


# ---------------------------------------------------------------- the deterministic builder
def company_of(title: str) -> str:
    """'Bosch Limited - Ex-Date: 23-Dec-2026' -> 'Bosch Limited' (NSE puts the company first in every feed title)."""
    return " ".join((title or "").split(" - ")[0].split())[:COMPANY_MAX]


# "https://nsearchives.nseindia.com/corporate/JKCEMENT_29122026181500_Notice.pdf": NSE's own file name begins with the symbol,
# mostly; some firms' files carry a user name ("jessydenny_..."), so the name must agree
_LINK_SYMBOL = re.compile(r"/corporate/([A-Z0-9&-]+?)(\d*)_\d{8,}")


def resolve_filing(resolve, company: str, link: str | None, names: dict) -> dict:
    """audit 1 (P1-5): the company of an NSE feed item. The resolver first; when it finds nothing: the listed name itself (the list of
    names that papers use for two companies is not for NSE's own titles), then the symbol in NSE's file name, when the name agrees."""
    if not company:
        return {"status": "UNRESOLVED", "nse_symbol": None, "detail": "no name"}
    try:
        rec = resolve(company)
    except Exception as e:  # noqa: BLE001 - a resolver fault never makes a symbol
        rec = {"status": "UNRESOLVED", "nse_symbol": None, "detail": f"resolver error {type(e).__name__}"}
    if rec.get("nse_symbol"):
        return rec
    from news.resolver import GENERIC_TAIL, SHORT_BLOCK, norm
    mine = norm(company)
    same = [s for s, n in names.items() if norm(n) == mine]
    if len(same) == 1:
        return {"status": "EXACT_NAME", "nse_symbol": same[0], "detail": "listed name"}
    m = _LINK_SYMBOL.search(link or "")
    for sym in ((m[1] + m[2], m[1]) if m else ()):
        if sym in names:
            a, b = ([w for w in norm(t).split() if w not in GENERIC_TAIL] for t in (company, names[sym]))
            if a and b and a[0] == b[0] and (a[0] not in SHORT_BLOCK or len(set(a) & set(b)) >= 2):
                return {"status": "EXACT_SYMBOL", "nse_symbol": sym, "by_link": True,
                        "detail": "symbol in NSE's file name, the name agrees"}
            break
    return rec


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
    names = subject.names_of(None, company_of(it.get("title") or ""))
    found = rules.classify(text, names=names)
    for t in found:                          # last audit 1 (LA01-6): "there is no default: the earlier intimation is withdrawn" is kept too
        if found[t]["negated"] and rules.takes_back(t, text, names):
            found[t]["negated"] = False
    # audit #4 A1: judged for each event, as in rules.filing_evidence; an order on the company itself is stored
    return [(t, keyword_phrase(text, v["keyword"])) for t, v in sorted(found.items())
            if not v["negated"] and not rules.traded_by_others(t, text, names)]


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


def facts_from_raw(raw: dict, *, resolve, names: dict | None = None) -> tuple[list[dict], dict]:
    """Raw fetch output -> (fact items, report {flagged, unresolved, skipped})."""
    out, unresolved, skipped = [], [], 0
    names = filings.universe_names() if names is None else names
    for it in raw.get("items") or []:
        types = item_types(it)
        if not types:
            skipped += 1
            continue
        feed = it["feed"]
        company = company_of(it.get("title") or "")
        rec = resolve_filing(resolve, company, it.get("link"), names)
        sym = rec.get("nse_symbol")
        if not sym or rec.get("status") not in EXACT_ROUTES:
            unresolved.append({"feed": feed, "company": company, "types": [t for t, _ in types],
                               "why": str(rec.get("detail") or rec.get("status") or "unresolved")[:200]})
            continue
        desc = " ".join((it.get("description") or "").split())
        full = f"{company} - {desc}" if desc else company
        whole = len(desc) < ff.DESC_MAX          # 06-3: a description the fetch had to cut can never confirm
        for typ, kw in types:
            sure = feed not in TYPE_BY_FEED and whole and rules.filing_confirms(typ, full, subject.names_of(sym, company))
            # audit 1 (P1-14): the branch is public: no PAN, e-mail address or telephone number out of NSE's text (D174)
            out.append({"symbol": sym, "company": latest21._clean(names.get(sym, company) if rec.get("by_link") else company), "type": typ,
                        "title": latest21._clean(title_for(company, it.get("description") or "", feed, kw))[:TITLE_MAX],
                        "link": it["link"], "published_ist": it["published_ist"],
                        "summary": summary_for(feed, typ, kw), "source": f"NSE-RSS {feed}",
                        "link_kind": it.get("link_kind", "feed"), "date_kind": it.get("date_kind", "published"),
                        "text_status": "over" if whole and rules.takes_back(typ, full, subject.names_of(sym, company)) else rules.filing_text_status(full), **({"confirms": "full_text"} if sure else {})})
    return out, {"flagged": len(out), "unresolved": unresolved, "skipped": skipped}


# ---------------------------------------------------------------- NR-2 / G173: dated board-meeting events
# A dated event fact (results / board meeting) for the case against's check 2 (D111 (11)): the meeting date read from
# the NSE Board Meetings feed item's own text, with its link and the feed date. Written SEPARATE from the red-flag
# items (doc["events"], never a red flag on its own); a meeting date the text does not give is skipped with its
# reason (doc["events_skipped"]), never guessed. Only the date words are kept from NSE's text (date_text).
EVENT_FEED = "Board Meetings"
EVENT_SOURCE = f"NSE-RSS {EVENT_FEED}"
EVENT_KINDS = ("RESULTS", "BOARD_MEETING")
SKIP_REASONS = ("NO_DESCRIPTION", "NO_DATE_IN_TEXT", "DATE_NOT_TIED_TO_MEETING", "AMBIGUOUS_MEETING_DATE",
                "MEETING_DATE_OUT_OF_RANGE", "MEETING_CANCELLED", "MEETING_POSTPONED", "UNRESOLVED")
EVENT_FIELDS = ("symbol", "company", "kind", "meeting_date", "date_text", "link", "feed_date", "source", "summary")
# audit #4 A7: a notice that cancels or moves a meeting also says which date is off; redfeed.load_events takes that date of an
# earlier notice away. Optional list doc["events_off"]: files made before it stay valid.
OFF_FIELDS = ("symbol", "company", "meeting_date", "link", "feed_date")
EVENT_RANGE_DAYS = (60, 120)      # a meeting date more than 60 days before / 120 days after the feed date is refused
EVENTS_MAX = 500
_MON = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                    "dec"), start=1)}
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_ORD = r"(?:st|nd|rd|th)?"
_DATE_PATTERNS = (
    (re.compile(rf"\b(\d{{1,2}}){_ORD}[\s\-/.]*{_MONTH}[\s\-/.,]*(\d{{4}})\b", re.I), ("d", "m", "y")),
    (re.compile(rf"\b{_MONTH}\s+(\d{{1,2}}){_ORD},?\s+(\d{{4}})\b", re.I), ("m", "d", "y")),
    (re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b"), ("y", "n", "d")),
    (re.compile(r"\b(\d{1,2})[\-/.](\d{1,2})[\-/.](\d{4})\b"), ("d", "n", "y")),      # Indian order: day first
)
# the words just before a date that make it the meeting date ("held on", "scheduled on", "meeting date:")
_DAY = r"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s*)?(?:the\s+)?"       # "on Tuesday, the 12th January" (audit 1, R3)
_TIED = re.compile(r"(?:meeting\b[^.;|]{0,160}?(?:\bon|\bdate\s*[:\-]?)|\bdate of (?:the )?(?:board )?meeting(?:\s+is|\s*[:\-])?)\s*"
                   + _DAY + "$", re.I)
# a date right after these words is a period end, a record date or the letter's own date, never the meeting date
_NOT_MEETING = re.compile(r"\b(?:ended|ending|period|quarter|year|half|record|ex-?date|closure|dated|letter|"
                          r"intimation|submitted|published)\b(?:[^.;|]{0,12}|\s+(?:on\s+)?" + _DAY + ")$", re.I)
_RESULTS = re.compile(r"\bresults?\b", re.I)
# audit #3 D3: the meeting itself is called off or moved ("cancellation of shares", "deferred tax" are other things)
# audit #4 D6: "deferred tax" and "deferred revenue" are items of the accounts, nobody moves a meeting with them
_MOVED_WORD = (r"(?:postponed|pre-?poned|re-?scheduled|adjourned|deferred(?! (?:tax|revenue|income|payment|consideration|"
               r"compensation|liabilit|asset|annuit|premium|expen|share|stock)))")
# the words from the LAST "meeting" up to the word that calls it off: a date in between is a date that is off
_CANCELLED = re.compile(r"\bmeeting\b(?P<mid>(?:(?!\bmeeting\b)[^.;|]){0,160}?)\b(?:cancell?ed|called off|withdrawn)\b", re.I)
_CANCELLING = re.compile(r"\bcancell?(?:ation|ed|ing)(?: of)?(?: the| its)?(?: \w+){0,3} meeting\b", re.I)
# "... 30-Dec-2026 and the record date is cancelled": something else is off, not the meeting (in doubt the date stays, it blocks)
_OTHER_OFF = re.compile(r"(?:,|\b(?:and|but|while|hence))\s+(?:\w+\s+){0,3}(?:notice|intimation|letter|announcement|record|ex-?date|"
                        r"closure|window|issue|dividend|buy-?back|bonus|split|agm|egm|committee|proposal)\b|\bnot (?:been )?$", re.I)
# the meeting of somebody else: "the audit committee meeting", "the meeting of the creditors"
_NOT_BOARD = re.compile(r"\b(?:committee|general|members|shareholders|creditors|lenders)\W+$", re.I)
_NOT_BOARD_OF = re.compile(r"\s*of (?:the )?(?:\w+ ){0,4}(?:committee|members|shareholders|creditors|lenders)\b", re.I)
# the words before the date of the meeting that takes the place of a cancelled one
_INSTEAD = re.compile(r"\b(?:will|shall|now|new date|revised date)\b[^.;|\d]{0,60}$", re.I)
# audit 1 (P1-17): "change in date of Board Meeting from ... to ...", "will now be held on", "advanced from ... to ..."
_MOVED = re.compile(rf"\bchange (?:in|of) (?:the )?date of(?: the| its)?(?: \w+){{0,3}} meeting\b|\bmeeting\b[^.;|]{{0,160}}?\b(?:will|shall) now be held\b|"
                    rf"\bmeeting\b[^.;|]{{0,160}}?\badvanced\b|\bmeeting\b[^.;|]{{0,160}}?\b{_MOVED_WORD}\b|\b{_MOVED_WORD}(?: the| its)?(?: \w+){{0,3}} meeting\b|"
                    r"\b(?:postponement|pre-?ponement|re-?scheduling|adjournment) of(?: the| its)?(?: \w+){0,3} meeting\b", re.I)
# the words before a date that is the OLD one in such a notice, and before the new one
_OLD_DATE = re.compile(r"\b(?:from|instead of|earlier|originally|previously|in place of|in lieu of)\b[^.;|\d]{0,40}$|"
                       r"(?<!re-)(?<!now )\bscheduled (?:for|on|to be held on)\s*$", re.I)
_NEW_DATE = re.compile(r"\b(?:to|till|until|on|for|now)\s*(?:be held on\s*)?" + _DAY + "$", re.I)
# audit 1 (R3): "to be held on 12-Jan-2027 instead of 05-Jan-2027": moved, without a word for it
_INSTEAD_OF = re.compile(r"\b(?:instead of|in place of|in lieu of|and not)\s*(?:on\s+)?" + _DAY + "$", re.I)


# audit #4 D6: "the record date is changed to 05-Jan-2027": a date these words speak of, up to the next "meeting"
_OTHER_DATE = re.compile(r"\b(?:record date|ex-?date|book closure|trading window|cut-?off date|payment date)\b"
                         r"(?:(?!\bmeeting\b)[^.;|]){0,60}$", re.I)
_NAMED = re.compile(r"\bmeeting\b[^.;|]{0,80}?(?<!\bas )(?:\b(?:on|of|for|from)|\bdate\s*[:\-]?)\s*"
                    + _DAY + "$", re.I)


def _other(before: str) -> bool:
    return bool(_NOT_MEETING.search(before) or _OTHER_DATE.search(before))


def _moved_to(text: str, dates: list) -> dict:
    """The new date(s) of a postponed or preponed meeting: the ones after the word that moves it, never the old one."""
    end = _MOVED.search(text).end()             # audit #4 D6: the word that moves the MEETING, not the first such word
    out = {}
    for s, _e, d, words in dates:
        before = text[max(0, s - 120):s]
        if s > end and _NEW_DATE.search(before) and not _OLD_DATE.search(before) and not _other(before):
            out.setdefault(d, words)
    return out or _in_its_place(text, dates, end)


def _in_its_place(text: str, dates: list, end: int) -> dict:
    """The date(s) after `end` that the text gives for the meeting that takes the place: "will now be held on", "new date:"."""
    out = {}
    for s, _e, d, words in dates:
        before = text[max(0, s - 120):s]
        if s > end and _INSTEAD.search(before) and not _OLD_DATE.search(before) and not _other(before):
            out.setdefault(d, words)
    return out


def _cancelled(text: str, dates: list) -> tuple[bool, set, dict]:
    """Is the meeting called off -> (yes or no, the dates that are off, the date(s) of a meeting in its place)."""
    off, end = set(), None
    for m in _CANCELLED.finditer(text):
        inside = [x for x in dates if m.start() < x[0] < m.end()]
        tail = text[inside[-1][1]:m.end("mid")] if inside else m.group("mid")
        if _NOT_BOARD.search(text[:m.start()]) or _NOT_BOARD_OF.match(m.group("mid")) or _OTHER_OFF.search(tail):
            continue
        end = m.end() if end is None else end
        off |= {d for s, _e, d, _w in inside if not _other(text[max(0, s - 120):s])}
    for m in _CANCELLING.finditer(text):
        end = m.end() if end is None else end
        if not re.search(r"schedul|pone|adjourn", m.group(0), re.I):      # "cancellation and rescheduling of ... to <new date>"
            off |= {d for s, _e, d, _w in dates if s >= m.end() and re.fullmatch(r"[^.,;|\d]{0,60}", text[m.end():s])
                    and not _other(text[max(0, s - 120):s])}
    if end is None:
        return False, set(), {}
    return True, off, {d: w for d, w in _in_its_place(text, dates, end).items() if d not in off}


def _dates_in(text: str) -> list[tuple[int, int, dt.date | None, str]]:
    """[(start, end, date or None when not a calendar date, the matched words)], no overlaps, in text order."""
    found = []
    for rx, order in _DATE_PATTERNS:
        for m in rx.finditer(text):
            if any(m.start() < e and s < m.end() for s, e, _, _ in found):
                continue
            parts = dict(zip(order, m.groups()))
            try:
                mon = _MON[parts["m"][:3].lower()] if "m" in parts else int(parts["n"])
                d = dt.date(int(parts["y"]), mon, int(parts["d"]))
            except (ValueError, KeyError):
                d = None
            found.append((m.start(), m.end(), d, m.group(0)))
    return sorted(found)


def meeting_date(text: str, feed_date: dt.date | None = None) -> tuple[str | None, str | None, str | None]:
    """The board-meeting date one Board Meetings feed item's text gives -> (ISO date or None, skip reason or None,
    the date words as written). Rules: a calendar date tied to the word "meeting" ("held on", "scheduled on",
    "meeting date:") counts; a date right after a period / record / letter word never does; two different tied dates
    = ambiguous; none = skipped with its reason. Never guessed (D111 (11), G173)."""
    return _read_meeting(text, feed_date)[0]


def dates_off(text: str, feed_date: dt.date | None = None) -> list[str]:
    """The meeting date(s) this notice itself names as cancelled or moved away from (audit #4 D6, A7). In doubt none: a date
    that stays only blocks a Buy, a date wrongly taken away would hide a results day."""
    return _read_meeting(text, feed_date)[1]


def _read_meeting(text: str, feed_date: dt.date | None) -> tuple[tuple, list[str]]:
    text = " ".join((text or "").split())
    if not text:
        return (None, "NO_DESCRIPTION", None), []
    dates = [x for x in _dates_in(text) if x[2] is not None]
    tied, named = {}, {}
    plain, swapped = set(), set()                       # dates of no other thing; dates another one takes the place of
    for s, _e, d, words in dates:
        before = text[max(0, s - 120):s]
        if _other(before):
            continue
        plain.add(d)
        if _INSTEAD_OF.search(before) and tied:
            swapped.add(d)
            continue
        if _TIED.search(text[max(0, s - 220):s]):
            tied.setdefault(d, words)
        if _NAMED.search(before) or _OLD_DATE.search(before):
            named[d] = named.get(d, True) and bool(re.search(r"\bdate\s*[:\-]?\s*$", before, re.I))
    moved = _moved_to(text, dates) if _MOVED.search(text) else None
    called_off, off, instead = _cancelled(text, dates)
    if called_off:                                       # audit #3 D3: no meeting, so no date
        # audit #4 D6: also when the meeting that is off was moved before; only a date given in its place counts
        tied = {d: w for d, w in {**(moved or {}), **instead}.items() if d not in off}
        if not off and len(plain) == 1:                  # audit 1 (R3): the date of the company's own letter does not count
            off = set(named)                             # "The meeting was to be held on ... . The meeting has been cancelled."
    elif moved is not None:                              # never the old date: the new one, or none when it is not given
        # a bare "MEETING DATE: ..." field of a moved meeting can be the old or the new one: not known, so it is not off
        tied, off = moved, {d for d, field in named.items() if not field}
    elif swapped:
        off = swapped
    off = sorted(d.isoformat() for d in off - set(tied))
    if not tied:
        why = "MEETING_CANCELLED" if called_off else "NO_DATE_IN_TEXT" if not dates else \
            "MEETING_POSTPONED" if moved is not None else "DATE_NOT_TIED_TO_MEETING"
        return (None, why, None), off
    if len(tied) > 1:
        return (None, "AMBIGUOUS_MEETING_DATE", None), []
    d, words = next(iter(tied.items()))
    if feed_date is not None and not (-EVENT_RANGE_DAYS[0] <= (d - feed_date).days <= EVENT_RANGE_DAYS[1]):
        return (None, "MEETING_DATE_OUT_OF_RANGE", words[:40]), []
    return (d.isoformat(), None, words[:40]), off


# ---------------------------------------------------------------- G175 (NR-3): masked shape of a description
# A wider net than the rule: any run of 2-3 number / month-word parts with at least one digit, that has a month word
# or three number parts (so "10.30 hrs" is not date-like), or an 8-digit number. Only the SHAPE of each token
# (digits -> 9, capitals -> A, small letters -> a) and the one word before it (letters only, lower case, at most 20)
# are kept, plus the rule's own verdict - never any other text of NSE's description (D108 (5), D118 (7)).
_SHAPE_NUM = r"\d{1,4}(?:st|nd|rd|th)?"
_SHAPE_MON = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_SHAPE_PART = rf"(?:{_SHAPE_NUM}|{_SHAPE_MON})"
_SHAPE_SPAN = re.compile(rf"\b{_SHAPE_PART}(?:(?:\s*[\-/.,]\s*|\s+)(?:of\s+)?{_SHAPE_PART}){{1,2}}\b|\b\d{{8}}\b",
                         re.I)
_SHAPE_MON_RE = re.compile(rf"\b{_SHAPE_MON}", re.I)
SHAPE_MAX_ITEMS = 60


def _token_shape(s: str) -> str:
    return re.sub(r"[a-z]", "a", re.sub(r"[A-Z]", "A", re.sub(r"\d", "9", s)))


def masked_shape(text: str, feed_date: dt.date | None = None) -> dict:
    """One Board Meetings description -> {len, tokens [{before, shape, rule_reads, tied}], verdict, kind}. verdict =
    PARSED or the rule's skip reason (meeting_date); rule_reads = the rule's date patterns read this token as a
    calendar date; tied = the rule ties it to the meeting. No other text of the description is kept (G175)."""
    text = " ".join((text or "").split())
    day, why, _words = meeting_date(text, feed_date)
    rule_dates = [x for x in _dates_in(text) if x[2] is not None]
    tokens = []
    for m in _SHAPE_SPAN.finditer(text):
        tok = m.group(0)
        if not re.search(r"\d", tok):
            continue
        parts = re.findall(r"\d+", tok)
        if not (_SHAPE_MON_RE.search(tok) or len(parts) >= 3 or re.fullmatch(r"\d{8}", tok)):
            continue
        prev = text[:m.start()].split()
        before = re.sub(r"[^a-z]", "", prev[-1].lower())[:20] if prev else ""
        reads = [x for x in rule_dates if x[0] < m.end() and m.start() < x[1]]
        tied = False
        for s, _e, _d, _w in reads:
            ctx = text[max(0, s - 120):s]
            tied = tied or bool(_TIED.search(ctx) and not _other(ctx))
        tokens.append({"before": before, "shape": _token_shape(tok), "rule_reads": bool(reads), "tied": tied})
    out = {"len": len(text), "tokens": tokens, "verdict": "PARSED" if day else why}
    if day:
        out["kind"] = "RESULTS" if _RESULTS.search(text) else "BOARD_MEETING"
    return out


SHAPE_MAX_RECORD = 20


def board_shapes(raw: dict) -> list[dict]:
    """The masked shapes of the Board Meetings items of one fetch (at most SHAPE_MAX_RECORD), for runner/proof.log."""
    out = []
    for it in raw.get("items") or []:
        if it.get("feed") != EVENT_FEED:
            continue
        try:
            fd = dt.date.fromisoformat(str(it.get("published_ist"))[:10])
        except ValueError:
            fd = None
        out.append(masked_shape(it.get("description") or "", fd))
    return out[:SHAPE_MAX_RECORD]


def shape_report(*, now: dt.datetime, cfg: dict | None = None, opener=urllib.request.urlopen, sleep=time.sleep,
                 days: int = 30) -> list[str]:
    """Fetch NSE's Board Meetings feed once (the runner's own plain request, as RU-2) and return printable lines:
    one summary line, then one masked shape per item (at most SHAPE_MAX_ITEMS). No title, link or other text."""
    cfg = cfg if cfg is not None else ff.load_config()
    feed = next((f for f in cfg.get("feeds") or [] if f.get("name") == EVENT_FEED), None)
    if feed is None:
        return [f"BOARD_MEETINGS_SHAPE | FAILED | no '{EVENT_FEED}' feed in nse_filings_feeds.json"]
    try:
        body = ff.fetch(feed["url"], cfg, opener, sleep)
        state, note, items, _ids = ff.parse_feed(EVENT_FEED, body, now - dt.timedelta(days=days),
                                                 int(cfg.get("max_items_per_feed", 2000)), fetched_at=now)
    except Exception as e:  # noqa: BLE001 - a probe line, never a red run
        return [f"BOARD_MEETINGS_SHAPE | FAILED | {type(e).__name__}: {str(e)[:160]}"]
    shapes = []
    for it in items:
        try:
            fd = dt.date.fromisoformat(str(it.get("published_ist"))[:10])
        except ValueError:
            fd = None
        shapes.append(masked_shape(it.get("description") or "", fd))
    verdicts = {}
    for s in shapes:
        verdicts[s["verdict"]] = verdicts.get(s["verdict"], 0) + 1
    lines = [f"BOARD_MEETINGS_SHAPE | {state} | {len(items)} items | verdicts "
             f"{json.dumps(verdicts, sort_keys=True, separators=(',', ':'))} | note {note or '-'}"]
    lines += [f"BOARD_MEETINGS_SHAPE_ITEM | {json.dumps(s, separators=(',', ':'))}" for s in shapes[:SHAPE_MAX_ITEMS]]
    return lines


def event_summary(kind: str, day: str) -> str:
    what = "a board meeting to consider financial results" if kind == "RESULTS" else "a board meeting"
    return (f"Built by code from NSE's Board Meetings feed: the company notified {what} on {day}. A dated event for "
            "the case against (results soon), never a red flag. Verify on the NSE link.")


def events_from_raw(raw: dict, *, resolve, names: dict | None = None) -> tuple[list[dict], list[dict], list[dict]]:
    """The Board Meetings feed items of one fetch -> (dated events, skipped [{symbol|None, company, link,
    feed_date, reason}], dates that are off [{OFF_FIELDS}]). EXACT resolver routes only (as the red-flag facts, D108 (6))."""
    events, skipped, off = [], [], []
    names = filings.universe_names() if names is None else names
    for it in raw.get("items") or []:
        if it.get("feed") != EVENT_FEED:
            continue
        company = company_of(it.get("title") or "")
        rec = resolve_filing(resolve, company, it.get("link"), names)
        sym = rec.get("nse_symbol") if rec.get("status") in EXACT_ROUTES else None
        base = {"symbol": sym, "company": company, "link": it.get("link"), "feed_date": it.get("published_ist")}
        if sym is None:
            skipped.append({**base, "reason": "UNRESOLVED"})
            continue
        try:
            fd = dt.date.fromisoformat(str(it.get("published_ist"))[:10])
        except ValueError:
            fd = None
        desc = it.get("description") or ""
        day, why, words = meeting_date(desc, fd)
        off += [{**base, "meeting_date": d} for d in dates_off(desc, fd)]
        if day is None:
            skipped.append({**base, "reason": why})
            continue
        kind = "RESULTS" if _RESULTS.search(desc) else "BOARD_MEETING"
        events.append({"symbol": sym, "company": company, "kind": kind, "meeting_date": day, "date_text": words,
                       "link": it.get("link"), "feed_date": it.get("published_ist"), "source": EVENT_SOURCE,
                       "summary": event_summary(kind, day)})
    return events, skipped, off


def last_off(rows) -> dict:
    """{(symbol, meeting date): the time of the last notice that took this date away}."""
    out = {}
    for o in rows:
        k = (o["symbol"], o["meeting_date"])
        out[k] = max(out.get(k, ""), o["feed_date"])
    return out


def _merge_events(old: list, new: list, off: list = ()) -> list[dict]:
    """Old (already published) first, then new; one row per (symbol, kind, meeting date), the earliest notice kept - but one
    that names the date again after it was called off comes before the ones older than that (audit #4 A7)."""
    out, gone = {}, last_off(off)
    for e in list(old) + list(new):
        k = (e["symbol"], e["kind"], e["meeting_date"])
        rank = (str(e["feed_date"]) < gone.get((e["symbol"], e["meeting_date"]), ""), str(e["feed_date"]))
        if k not in out or rank < out[k][0]:
            out[k] = (rank, e)
    out = {k: e for k, (_r, e) in out.items()}
    return sorted(out.values(), key=lambda e: (e["meeting_date"], e["symbol"], e["kind"]))[:EVENTS_MAX]


def _merge_skipped(old: list, new: list) -> list[dict]:
    out = {}
    for s in list(old) + list(new):
        out.setdefault((s.get("company"), s.get("link")), s)
    return sorted(out.values(), key=lambda s: (str(s.get("feed_date")), str(s.get("company"))))[:EVENTS_MAX]


def _merge_off(old: list, new: list) -> list[dict]:
    out = {(o["symbol"], o["meeting_date"], o["link"], o["feed_date"]): o for o in list(old) + list(new)}
    return sorted(out.values(), key=lambda o: (o["feed_date"], o["symbol"], o["meeting_date"]))[-EVENTS_MAX:]


def _is_date(text: str) -> bool:
    try:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", text)) and dt.date.fromisoformat(text) is not None
    except ValueError:
        return False


def check_events(doc: dict) -> list[str]:
    """Problems with the optional events / events_skipped / events_off of a filings file ([] = valid; a file without them, e.g.
    the Claude edition, is valid)."""
    probs = []
    if not isinstance(doc, dict):
        return ["not an object"]
    day = str(doc.get("date"))
    ev, sk = doc.get("events", []), doc.get("events_skipped", [])
    if not isinstance(ev, list) or not isinstance(sk, list) or len(ev) > EVENTS_MAX or len(sk) > EVENTS_MAX:
        return [f"events / events_skipped must be lists of {EVENTS_MAX} or fewer"]
    for i, e in enumerate(ev):
        p = f"events[{i}]"
        if not isinstance(e, dict) or set(e) != set(EVENT_FIELDS) or not all(isinstance(e[k], str) and e[k]
                                                                              for k in EVENT_FIELDS):
            probs.append(f"{p}: needs exactly the fields {list(EVENT_FIELDS)}, each a text")
            continue
        if not filings.SYMBOL_RE.match(e["symbol"]):
            probs.append(f"{p}: symbol {e['symbol'][:24]!r} is not an NSE symbol")
        if e["kind"] not in EVENT_KINDS:
            probs.append(f"{p}: kind {e['kind'][:20]!r} is not one of {list(EVENT_KINDS)}")
        if e["source"] != EVENT_SOURCE:
            probs.append(f"{p}: source must be {EVENT_SOURCE!r}")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", e["meeting_date"]):
            probs.append(f"{p}: meeting_date must be YYYY-MM-DD")
        else:
            try:
                dt.date.fromisoformat(e["meeting_date"])
            except ValueError:
                probs.append(f"{p}: meeting_date is not a calendar date")
        u = urllib.parse.urlparse(e["link"])
        if u.scheme != "https" or (u.hostname or "").lower() not in filings.ALLOWED_HOSTS:
            probs.append(f"{p}: link must be https on an NSE host")
        if not filings.IST_RE.match(e["feed_date"]) or e["feed_date"][:10] > day:
            probs.append(f"{p}: feed_date must be an IST time on or before the file date {day}")
        if len(e["summary"].split()) > 40 or len(e["date_text"]) > 40 or len(e["company"]) > COMPANY_MAX:
            probs.append(f"{p}: summary over 40 words, date_text over 40 or company over {COMPANY_MAX} characters")
    off = doc.get("events_off", [])
    if not isinstance(off, list) or len(off) > EVENTS_MAX:
        return probs + [f"events_off must be a list of {EVENTS_MAX} or fewer"]
    for i, o in enumerate(off):
        if not isinstance(o, dict) or set(o) != set(OFF_FIELDS) or not all(isinstance(x, str) and x for x in o.values()) \
                or not filings.SYMBOL_RE.match(o["symbol"]) or not _is_date(o["meeting_date"]) \
                or not filings.IST_RE.match(o["feed_date"]) or o["feed_date"][:10] > day:
            probs.append(f"events_off[{i}]: needs exactly the fields {list(OFF_FIELDS)}: an NSE symbol, a date and an IST time "
                         f"on or before {day}")
    for i, s in enumerate(sk):
        if not isinstance(s, dict) or s.get("reason") not in SKIP_REASONS or not s.get("company"):
            probs.append(f"events_skipped[{i}]: needs company and a reason from {list(SKIP_REASONS)}")
        elif s.get("symbol") is not None and not filings.SYMBOL_RE.match(str(s["symbol"])):
            probs.append(f"events_skipped[{i}]: symbol is not an NSE symbol")
    return probs


def build(raw: dict, date: str, *, resolve, names: dict | None, now: dt.datetime, old_items=(),
          mode: str = filings.RUNNER_MODE, old_events=(), old_skipped=(), old_off=(), covered=None, truncated=()) -> tuple[dict, dict]:
    """Raw fetch output (+ the facts already published for `date`) -> (filings_<date>.json document, report).
    Every item goes through filings.check_input (the Claude route's own checks, incl. the company-name test).
    NR-2 (G173): the Board Meetings items also give dated events (doc["events"]) and their skips
    (doc["events_skipped"]), merged with those already published for the date; never red-flag items."""
    new, rep = facts_from_raw(raw, resolve=resolve)
    old = list(old_items)
    problems, valid = filings.check_input({"date": date, "items": old + new}, date, names=names or {},
                                          resolve=resolve)
    rep["rejected"] = problems
    old_keys = {_key(i) for i in old}
    rep["facts_new"] = sum(1 for i in valid if _key(i) not in old_keys)
    doc = filings.build_doc(date, valid, raw.get("feeds"), now, feed_notes=raw.get("feed_notes") or None, mode=mode, truncated=truncated,
                            **({"coverage": covered[0], "gaps": covered[1]} if covered else {}))
    ev, sk, off = events_from_raw(raw, resolve=resolve)
    note = doc.pop("note")
    off = _merge_off(old_off, off)
    doc["events"] = _merge_events(old_events, ev, off)
    doc["events_skipped"] = _merge_skipped(old_skipped, sk)
    if off:
        doc["events_off"] = off
    doc["note"] = note
    bad = check_events(doc)
    if bad:                       # never publish a bad event row: drop the events, keep the red-flag facts
        rep["rejected"] = rep["rejected"] + [f"events: {b}" for b in bad[:10]]
        doc["events"], doc["events_skipped"] = [], []
        doc.pop("events_off", None)
    rep["events"], rep["events_skipped"] = len(doc["events"]), len(doc["events_skipped"])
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
        dup = (raw.get("duplicates") or {}).get(name)
        if dup:                       # AR-N44 (Check 2): identical raw items dropped by the fetch; never a proof fault
            out[name]["duplicates_dropped"] = dup
        if name in (raw.get("truncated") or []):      # G138: cut at the item cap
            out[name]["truncated"] = True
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
        # audit #2 A-F9: a feed that is empty once ("quiet") keeps its ids too, else its old filings come back as new ones
        # audit #3 D8: in every other state as well, as long as the feed has ids (one dated item had wiped them)
        if st == "undated" or has_undated or prev_seen.get(name):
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


def judge_proof(records: list[dict], *, holidays: dict | None, now: dt.datetime, days: int = 3,
                ok_states=OK_STATES_DEFAULT, morning_due: dt.time = dt.time(12, 0)) -> dict:
    """Gate P4's rule (decided in RU-2, nse_filings_feeds.json runner_route.proof_rule). A proof day = one NSE session
    (target date) from the first one with an evening fetch: ok when the evening, late and morning fetches each ran
    and published and none of their records names a feed outside ok_states; a record that failed or a fetch still
    missing after `morning_due` on that day = the day fails and the count restarts; still missing before it =
    pending. An evening or late fetch counts only when it ran before midnight on the evening of the session before the
    target date: NSE's feed drops that evening's filings at 00:00 (audit findings 08-2, 10-1). PASS at `days` ok days in a row (3 since Jay's fast track of 18 Dec 2026, D135; was 5)."""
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
            eve = window_start(d, holidays).date().isoformat()
            missing = [s for s in SLOTS if not any(s == "morning" or str(r.get("fetched_at_ist") or "")[:10] == eve
                                                   for r in slots.get(s, []))]
            too_late = [s for s in missing if s in slots]
            if bad:
                ok, why = False, "; ".join(bad)
            elif missing:
                if now < dt.datetime.combine(d, morning_due, IST):
                    ok, why = None, f"pending: no {', '.join(missing)} fetch yet"
                else:
                    ok, why = False, f"no {', '.join(missing)} fetch" + (
                        f" (no {', '.join(too_late)} fetch before midnight: NSE had dropped the evening's filings)"
                        if too_late else "")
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


class BranchUnreadable(RuntimeError):
    """The remote gave no answer: not the same as "no such branch"."""


def read_branch(repo: Path, remote: str, paths, runner=subprocess.run, sleep=time.sleep) -> dict:
    """{path: text or None} from the remote filings-facts head (None = branch or file not there)."""
    out = {p: None for p in paths}
    # audit #4 D15: asked again after a network fault - without the seen ids the old undated filings come back as new
    state = branch_fetch.fetch(repo, remote, BRANCH, runner=runner, sleep=sleep)
    if state == "error":                   # audit 1 (R3): still no answer after every try
        raise BranchUnreadable(BRANCH)
    if state != "ok":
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
            state = branch_fetch.fetch(repo, remote, BRANCH, runner=runner, sleep=sleep, tries=1)
            if state == "error":             # audit #4 D15: no answer is not "no such branch"; the next round asks again
                why = "the branch could not be read"
                if attempt < PUSH_TRIES - 1:
                    sleep(PUSH_RETRY_SLEEP_S)
                continue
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


def second_try(raw: dict, first, cfg: dict, sleep, spent_s: float) -> dict:
    """One plain second try, `second_try_after_s` seconds later, for the feeds the fetch could not read (G349: a 403 on
    all six feeds on 24 Dec 2026 after 18 good fetches). The same request once more, no way around a refusal
    (CLAUDE.md rule 3); still refused = still failed. Not when the first round already took long: the step has 5 minutes."""
    wait, bad = cfg.get("second_try_after_s"), [n for n, st in raw["feeds"].items() if st == "failed"]
    if not wait or not bad or spent_s > SECOND_TRY_MAX_SPENT_S:
        return raw
    print(f"filings-runner: {len(bad)} feed(s) failed ({', '.join(bad)}); one second try in {wait} s")
    sleep(wait)
    again = first({**cfg, "retries": 0, "feeds": [f for f in cfg["feeds"] if f["name"] in bad]})
    read = {n for n, st in again["feeds"].items() if st != "failed"}
    out = {**raw, "items": [i for i in raw["items"] if i["feed"] not in read] + [i for i in again["items"] if i["feed"] in read],
           "truncated": [n for n in raw["truncated"] if n not in read] + [n for n in again["truncated"] if n in read]}
    for k in ("feeds", "feed_notes", "seen", "duplicates"):
        out[k] = {**{n: v for n, v in raw[k].items() if n not in read}, **{n: v for n, v in again[k].items() if n in read}}
    return out


def run(slot: str, *, now: dt.datetime | None = None, cfg: dict | None = None, opener=urllib.request.urlopen,
        repo: Path = REPO, remote: str = "origin", publish: bool = True, out_dir: Path | None = None,
        runner=subprocess.run, sleep=time.sleep, holidays: dict | None = None, resolve=None,
        names: dict | None = None, run_id: str | None = None, clock=time.monotonic) -> tuple[int, dict]:
    """One fetch: -> (exit code, report). Proof mode always exits 0 (a fault is a ::warning::); source mode exits 1
    when nothing was published."""
    cfg = cfg if cfg is not None else ff.load_config()
    mode = runner_mode(cfg)
    now = (now or dt.datetime.now(IST)).astimezone(IST)
    if holidays is None:
        from decision.calendar import load_holidays
        holidays = load_holidays(ENGINE / "config" / "nse_holidays.json")
    resolve = resolve or _default_resolver()
    names = names if names is not None else filings.universe_names()
    target = target_date(slot, now, holidays)
    day = target.isoformat()
    facts_path = (f"{PROOF_DIR}/{day}/filings_{day}.json" if mode == "proof" else f"{day}/filings_{day}.json")
    if publish:
        try:
            got = read_branch(repo, remote, [STATE_PATH, PROOF_LOG], runner, sleep)
        except BranchUnreadable:
            # without the seen ids every old undated filing would come back as a new red flag: nothing is published, the run is
            # red, and the next fetch reads the same feeds again
            why = f"branch {BRANCH} could not be read (no answer from the remote)"
            print(f"{'::warning::' if mode == 'proof' else '::error::'}NSE filings runner ({mode} mode) not published: {why}")
            return (0 if mode == "proof" else 1), {"slot": slot, "mode": mode, "target_date": day, "published": False, "publish_note": why}
        state, past = _json_or_none(got[STATE_PATH]), proof_records(got[PROOF_LOG])
    else:
        out_dir = Path(out_dir or tempfile.mkdtemp(prefix="filings_runner_out_"))
        state = _json_or_none((out_dir / STATE_PATH).read_text(encoding="utf-8")) \
            if (out_dir / STATE_PATH).exists() else None
        past = proof_records((out_dir / PROOF_LOG).read_text(encoding="utf-8")) if (out_dir / PROOF_LOG).exists() else []
    since = window_start(target, holidays, past)
    if state is not None and state.get("schema_version") != STATE_SCHEMA:
        state = None
    def fetch_all(c: dict) -> dict:
        return ff.run(day, since, c, opener, sleep, prev={"seen": state.get("seen") or {}} if state else None, now=now)
    t0 = clock()
    raw = fetch_all(cfg)
    raw = second_try(raw, fetch_all, cfg, sleep, clock() - t0)
    counts = feed_counts(raw, state)
    rep = {"slot": slot, "mode": mode, "target_date": day, "since": since.isoformat(timespec="minutes"),
           "feeds": counts, "published": False}

    def compose(root: Path) -> dict:
        def published(rel: str) -> dict | None:
            return _json_or_none((root / rel).read_text(encoding="utf-8")) if (root / rel).exists() else None

        def good(d) -> bool:
            return d is not None and d.get("date") == day and not filings.check_doc(d)
        old_doc = published(facts_path)
        old_items = old_doc["items"] if good(old_doc) else []
        if good(old_doc) and old_doc["mode"] != filings.RUNNER_MODE:     # only the runner's code may set these
            old_items = [{k: v for k, v in i.items() if k not in filings.RUNNER_ONLY_FIELDS} for i in old_items]
        proof_doc = None
        if mode == "source" and not (good(old_doc) and old_doc["mode"] == filings.RUNNER_MODE):
            # 06-7: the switch was made after some of this date's fetches; what they published under runner/ is kept
            proof_doc = published(f"{PROOF_DIR}/{day}/filings_{day}.json")
            proof_doc = proof_doc if good(proof_doc) and not check_events(proof_doc) else None
            old_items = old_items + (proof_doc["items"] if proof_doc else [])
        if old_doc and not old_items and old_doc.get("items"):
            rep["note"] = "the published file for this date was not valid; rebuilt from this fetch only"
        ok_old = old_doc is not None and old_doc.get("date") == day and not filings.check_doc(old_doc) \
            and not check_events(old_doc)
        log_old = (root / PROOF_LOG).read_text(encoding="utf-8") if (root / PROOF_LOG).exists() else ""
        this = {"target_date": day, "slot": slot, "fetched_at_ist": raw["fetched_at_ist"], "feeds": counts,
                "published": True}
        made = proof_records(log_old) + [this]
        covered = coverage(target, made, holidays)
        doc, brep = build(standing_feeds(target, covered[0], raw), day, covered=covered, truncated=cut_feeds(target, made), resolve=resolve, names=names, now=now, old_items=old_items,
                          old_events=[e for d in (old_doc if ok_old else None, proof_doc) if d for e in d.get("events") or []],
                          old_skipped=[e for d in (old_doc if ok_old else None, proof_doc) if d
                                       for e in d.get("events_skipped") or []],
                          old_off=[e for d in (old_doc if ok_old else None, proof_doc) if d for e in d.get("events_off") or []])
        rep.update(flagged=brep["flagged"], unresolved=brep["unresolved"], rejected=brep["rejected"],
                   facts_items=len(doc["items"]), facts_new=brep["facts_new"], status=doc["status"])
        on_branch = (root / STATE_PATH).read_text(encoding="utf-8") if (root / STATE_PATH).exists() else None
        st = merge_state(next_state(raw, state, slot), _json_or_none(on_branch))
        record = {"target_date": day, "slot": slot, "mode": mode, "fetched_at_ist": raw["fetched_at_ist"],
                  "run_id": run_id, "since": rep["since"], "feeds": counts,
                  "window_items": len(raw.get("items") or []), "flagged": brep["flagged"],
                  "unresolved": len(brep["unresolved"]), "rejected": len(brep["rejected"]),
                  "facts_items": len(doc["items"]), "facts_new": brep["facts_new"], "status": doc["status"],
                  "events": brep["events"], "events_skipped": brep["events_skipped"],
                  "board_shapes": board_shapes(raw),               # NR-3 (G175): masked shapes only
                  "published": True}
        files = {facts_path: json.dumps(doc, indent=1, ensure_ascii=False) + "\n",
                 STATE_PATH: json.dumps(st, indent=1) + "\n",
                 PROOF_LOG: log_old + json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"}
        if mode == "source":
            runs_old = (root / "runs.log").read_text(encoding="utf-8") if (root / "runs.log").exists() else ""
            failed = filings.failed_feeds(doc["feeds"]) + doc["coverage_gaps"]
            files["runs.log"] = runs_old + (f"{day} {doc['status']} {filings.RUNNER_MODE} items={len(doc['items'])} "
                                            f"{now.isoformat(timespec='seconds')} slot={slot}"
                                            + (f" run={run_id}" if run_id else "")
                                            + (f" read_until={hm}" if (hm := filings.read_until(doc)[0]) else "")
                                            # last: health_report reads the names to the end of the line
                                            + (f" failed={'|'.join(failed)}" if failed else "") + "\n")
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
    # a GitHub annotation, never a red run by itself; ::error:: once the engine reads this file (06-5)
    warn = "::warning::" if mode == "proof" else "::error::"
    print(f"filings-runner: {slot} -> {day} (mode {mode}, window from {rep['since']})")
    print("filings-runner: feeds " + ", ".join(f"{k}={v['state']}" for k, v in counts.items()))
    for k, v in counts.items():
        if v["state"] == "failed":
            print(f"{warn}NSE filings feed {k} failed ({mode} mode): {raw['feed_notes'].get(k, '')[:160]}")
        if v.get("truncated"):                           # G138: a warning, never a red run
            print(f"::warning::NSE filings feed {k} cut: {raw['feed_notes'].get(k, '')[:160]}")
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
def main(argv=None, *, opener=urllib.request.urlopen, sleep=time.sleep) -> int:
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
    sh = sub.add_parser("shape", help="G175 (NR-3): print the masked shape of the Board Meetings descriptions")
    sh.add_argument("--days", type=int, default=30)
    sh.add_argument("--now")
    a = ap.parse_args(argv)
    now = dt.datetime.fromisoformat(a.now) if getattr(a, "now", None) else dt.datetime.now(IST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=IST)
    if a.cmd == "shape":
        for ln in shape_report(now=now, opener=opener, sleep=sleep, days=a.days):
            print(ln)
        return 0
    if a.cmd == "proof-check":
        from decision.calendar import load_holidays
        cfg = ff.load_config()
        rule = (cfg.get("runner_route") or {}).get("proof_rule") or {}
        recs = []
        for ln in Path(a.log).read_text(encoding="utf-8").splitlines():
            try:
                recs.append(json.loads(ln))
            except ValueError:
                continue
        v = judge_proof(recs, holidays=load_holidays(ENGINE / "config" / "nse_holidays.json"), now=now,
                        days=int(rule.get("days", 3)), ok_states=tuple(rule.get("ok_states", OK_STATES_DEFAULT)))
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
        print(f"::{'warning' if mode == 'proof' else 'error'}::NSE filings runner ({mode} mode) stopped: {type(e).__name__}: {str(e)[:200]}")
        if mode == "proof":
            return 0
        raise


if __name__ == "__main__":
    sys.exit(main())
