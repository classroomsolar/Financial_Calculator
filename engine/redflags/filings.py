"""NSE exchange-filing facts (branch `filings-facts`, W6, Jay's decision 9 Dec 2026). Stdlib only.

Why: the filings step of the Claude 09:30 reader task (D30; the 10:30 market digest task is retired) reads the six
NSE filings RSS feeds (engine/news/filings_fetch.py) and publishes its filing red flags as FACTS to the no-deploy
branch `filings-facts` with engine/news/filings_mode.py (same pattern as the newspaper reader). A GitHub runner got
HTTP 200 on all six feeds on 11 and 12 Dec 2026; the runner route (Jay's choice #1 (a), D82) is built in plan item
RU-2. The engine's red-flag loader (engine/decision/redfeed.py) reads the facts here when the branch is checked out
(.data/filings-facts) and keeps working without them (status MISSING): the engine never needs Claude (W9).

Branch layout:  <D>/filings_<D>.json  (+ runs.log)
Input the filings step writes (filings_mode check / publish --in FILE):
  {"date": "YYYY-MM-DD", "items": [ITEM, ...], "feeds": {"<feed>": STATE, ...} (optional),
   "feed_notes": {"<feed>": "reason", ...} (optional; copied from filings_fetch.py, NF-1 G006)}
  STATE: "ok" | "quiet" | "undated" | "stale_source" | "failed" (filings_fetch.py, NF-1) or "empty" (older files).
ITEM (these fields, plus the two optional ones):
  symbol         NSE symbol as printed by NSE (e.g. "M&M", "BAJAJ-AUTO")
  company        company name as in the filing
  type           one of scoring.ADVERSE_EVENT_TYPES (the digest's red-flag type)
  title          the filing title, shortened (200 characters or fewer)
  link           https link on an NSE host. With link_kind "filing" (the default) it is the filing's own file on an
                 NSE archive host (nsearchives.nseindia.com / .in); an NSE listing page or the RSS feed itself needs
                 link_kind "feed"
  published_ist  "YYYY-MM-DDTHH:MM[:SS]+05:30"
  summary        own words, 40 words or fewer (never pasted filing text)
  source         "NSE-RSS <feed>" (e.g. "NSE-RSS Announcements")
  link_kind      optional, "filing" | "feed" (NF-1 G120): "feed" = the item has no link of its own (Reason For
                 Encumbrance: 20 of 20 items on 12 Dec 2026) or only a listing page; the feed URL is cited and the
                 company + title identify the filing
  date_kind      optional, "published" | "fetched" (NF-1 G120): "fetched" = the feed gives no date, so
                 published_ist is the fetch time
  text_status    optional, runner only (audit 21 Dec 2026, 06-3): "plain" | "over" | "clarification" | "denied", read from the
                 FULL description (the title is cut to 200 characters); not "plain" = SUSPECTED at most. "over" (last audit 1,
                 LA01-6) = the filing ends or withdraws an earlier event of its type (rules.takes_back)
  confirms       optional, runner only: "full_text" = the full description matches rules.FILING_CONFIRMS
  A "feed" link or a "fetched" date can only give a SUSPECTED flag (rules.filing_evidence).
Published file (filings-facts-1.0): {schema_version, kind "nse_filing_facts", date, generated_at_ist, mode
  "claude_digest" (the reader task's filings step) | "runner_rss" (the GitHub runner, RU-2), synthetic false, status "OK" | "PARTIAL" | "FAILED", feeds, truncated_feeds?, feed_notes?, items[], note}.
  status PARTIAL = at least one listed feed failed (AUD-A-01): the items of the feeds that were read are used, and
  Today's list says "NSE filings partly checked: <failed feeds> failed" (never "checked today"). Since NF-1 a quiet,
  undated or stale_source feed is not a failure (G006), so PARTIAL means a real fault.
  coverage, coverage_gaps (runner only, audit 21 Dec 2026, 06-5): {slot: {fetched_at_ist, feeds}} of the fetches made
  for the date, and what none of them read ("evening fetch", "Announcements on 2026-12-23"). A gap = PARTIAL: before,
  a missed or failed evening fetch was shown as "NSE filings checked today".
  coverage.morning.failed_try (G349, 24 Dec 2026): {fetched_at_ist, read_until {feed: time}} = a later try of the same
  morning failed; the good read before it stands (status OK stays OK) and its time is named on the list.
  status FAILED = every listed feed failed (Step 0, 10 Dec 2026): published so the engine shows "NSE filings: not
  checked", never a false quiet day; a FAILED file carries no items. At least one feed must be listed then.
Levels are decided by engine/redflags/rules.filing_evidence (D20): CONFIRMED only for an exact event on
the company itself (rules.FILING_CONFIRMS, audit 21 Dec 2026); otherwise SUSPECTED (blocks buys only).
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from scoring import ADVERSE_EVENT_TYPES

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SCHEMA_VERSION = "filings-facts-1.0"
KIND = "nse_filing_facts"
MODE = "claude_digest"
# RU-2 (G013, D82 #1 a): the GitHub runner's own fetch + deterministic builder (engine/news/filings_build.py) publishes
# the same schema with mode "runner_rss". Until gate P4 passes it writes only under runner/ on the branch (proof mode,
# nse_filings_feeds.json runner_route), which load_window never reads.
RUNNER_MODE = "runner_rss"
MODES = (MODE, RUNNER_MODE)
BRANCH = "filings-facts"
ITEM_FIELDS = ("symbol", "company", "type", "title", "link", "published_ist", "summary", "source")
# NSE hosts a filing link may point to. NSE now serves filing PDFs from nsearchives.nseindia.in and redirects
# www.nseindia.com to www.nseindia.in (probe runs 48830738108 / 48938092591; step 7 gap G124, Jay's yes 13 Dec 2026):
# the same NSE source on its new .in hosts, so both are allowed (CLAUDE.md rule 3 / AD13 note).
ALLOWED_HOSTS = {"nsearchives.nseindia.com", "www.nseindia.com", "nseindia.com", "archives.nseindia.com",
                 "nsearchives.nseindia.in", "www.nseindia.in"}
# NF-1 (G006, G121): quiet / undated / stale_source are not failures; "empty" stays valid for files before NF-1.
FEED_STATES = {"ok", "failed", "empty", "quiet", "undated", "stale_source"}
OPTIONAL_ITEM_FIELDS = {"link_kind": ("filing", "feed"), "date_kind": ("published", "fetched"),
                        "text_status": ("plain", "over", "clarification", "denied"), "confirms": ("full_text",)}
# read by code from the filing's full description (06-3): believed only from the runner's own files
RUNNER_ONLY_FIELDS = ("text_status", "confirms")
# Hosts that serve the filing files themselves (a link_kind "filing" must point here, not to a listing page).
ARCHIVE_HOSTS = {"nsearchives.nseindia.com", "nsearchives.nseindia.in", "archives.nseindia.com"}
MAX_NOTE_CHARS = 300
STATUSES = ("OK", "PARTIAL", "FAILED")
MAX_ITEMS = 500
MAX_AGE_DAYS = 10          # an item published more than 10 days before the file date is refused (window error)
SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9&\-]{0,19}\Z")          # \Z: "$" lets a line break through
IST_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?\+05:30\Z")
SOURCE_RE = re.compile(r"^NSE-RSS [A-Za-z][A-Za-z0-9 _/&\-]{0,40}\Z")
NOTE = ("NSE exchange-filing red flags as facts, published by the filings step of the Claude 09:30 reader task. A GitHub "
        "runner got HTTP 200 on all six NSE feeds on 11 and 12 Dec 2026; the runner route is plan item RU-2. "
        "Own-words summaries; verify every item on its NSE link. Research only; no orders.")
RUNNER_NOTE = ("NSE exchange-filing red flags as facts, fetched from NSE's six filings RSS feeds by the GitHub runner and "
               "built by code (plan item RU-2, engine/news/filings_build.py; type by the red-flag keyword table, level "
               "by the engine's rules). Own-words summaries; verify every item on its NSE link. Research only; no orders.")


def check_item(it, date: str) -> list[str]:
    """Problems with one item (empty list = valid)."""
    if not isinstance(it, dict):
        return ["not an object"]
    errs = []
    extra = sorted(set(it) - set(ITEM_FIELDS) - set(OPTIONAL_ITEM_FIELDS))
    if extra:
        errs.append(f"unexpected field(s) {extra}")
    for k in ITEM_FIELDS:
        if not isinstance(it.get(k), str) or not it.get(k).strip():
            errs.append(f"{k} missing or empty")
    for k, allowed in OPTIONAL_ITEM_FIELDS.items():
        if k in it and it[k] not in allowed:
            errs.append(f"{k} {str(it[k])[:20]!r} is not one of {list(allowed)}")
    if errs:
        return errs
    if not SYMBOL_RE.match(it["symbol"]):
        errs.append(f"symbol {it['symbol'][:24]!r} is not an NSE symbol (upper case, digits, & or -)")
    if len(it["company"]) > 120:
        errs.append("company longer than 120 characters")
    if it["type"] not in ADVERSE_EVENT_TYPES:
        errs.append(f"type {it['type'][:40]!r} is not one of {sorted(ADVERSE_EVENT_TYPES)}")
    if len(it["title"]) > 200:
        errs.append("title longer than 200 characters (shorten it)")
    u = urlparse(it["link"])
    host = (u.hostname or "").lower()
    if u.scheme != "https" or host not in ALLOWED_HOSTS:
        errs.append("link must be https on an NSE host (nsearchives.nseindia.com / .in, www.nseindia.com / .in)")
    elif it.get("link_kind", "filing") == "filing" and (host not in ARCHIVE_HOSTS
                                                         or re.sub(r"/+", "/", u.path.lower()).startswith("/content/rss/")):
        errs.append("link is an NSE listing page or the RSS feed, not the filing itself: set link_kind 'feed' "
                    "(the flag then stays SUSPECTED) or give the filing's own link (NF-1 G120)")
    try:                                  # audit #4 A12: "2026-13-45T..." has the right shape and is no date
        pub = dt.datetime.fromisoformat(it["published_ist"]).date() if IST_RE.match(it["published_ist"]) else None
    except ValueError:
        pub = None
    if pub is None:
        errs.append("published_ist must look like 2026-12-09T10:05:00+05:30 and be a real date")
    else:
        day = dt.date.fromisoformat(date)
        if pub > day:
            errs.append(f"published {pub} is after the file date {date}")
        elif (day - pub).days > MAX_AGE_DAYS:
            errs.append(f"published {pub} is more than {MAX_AGE_DAYS} days before {date} (outside the filings window)")
    if len(it["summary"].split()) > 40:
        errs.append("summary longer than 40 words (own words, 40 or fewer)")
    if not SOURCE_RE.match(it["source"]):
        errs.append("source must be 'NSE-RSS <feed>' (e.g. 'NSE-RSS Announcements')")
    return errs


def universe_names(path=None) -> dict:
    """SYMBOL -> company name from the universe list (engine/config/universe/nifty500.csv); {} when unreadable."""
    import csv
    p = Path(path) if path else Path(__file__).resolve().parents[1] / "config" / "universe" / "nifty500.csv"
    try:
        with p.open(newline="", encoding="utf-8-sig") as f:
            return {(r.get("symbol") or "").strip().upper(): (r.get("company_name") or "").strip()
                    for r in csv.DictReader(f) if (r.get("symbol") or "").strip()}
    except OSError:
        return {}


def _name_norm(text: str) -> str:
    t = re.sub(r"[^a-z0-9]+", " ", (text or "").lower().replace("&", " and ")).strip()
    t = re.sub(r"\bcompany\b", "co", re.sub(r"\bcorporation\b", "corp", t))
    t = re.sub(r"\b([a-z]) (?=[a-z]\b)", r"\1", t)
    return re.sub(r"(\s+(?:ltd|limited))+$", "", t).strip()


def name_matches(company: str, symbol: str, names: dict, resolve=None) -> tuple[bool | None, str]:
    """Does the filing's company name belong to its NSE symbol (audit 9 Dec 2026, OPS-15: a symbol was accepted
    without looking at the name, so a typo or a mix-up of two filings could flag the wrong stock)?
    -> (True | False | None, why). None = the symbol is not in the universe list, so there is no name to compare
    (the engine cannot use such an item anyway: it stays unresolved there). resolve: the newspaper resolver's
    resolve(company) -> record, used as the second test (same aliases and short names)."""
    listed = names.get(symbol.upper())
    if listed is None:
        return None, f"{symbol} is not in the universe list: name not checked"
    a, b = _name_norm(company), _name_norm(listed)
    # audit 1 (R2): a short form counts only when one listed company begins so ("Torrent" is two), and a longer name only when it
    # adds nothing but the old name or the country ("HDFC Bank Financial Services" is a subsidiary)
    longer = a.startswith(b + " ") and re.match(r"(?:formerly|erstwhile|earlier|previously|known|india|ltd|limited)\b", a[len(b) + 1:])
    if a and (a == b or longer or (b.startswith(a + " ") and (len(a.split()) >= 2 or len(a) >= 5)
                                   and sum(_name_norm(n).startswith(a + " ") or _name_norm(n) == a for n in names.values()) == 1)):
        return True, "name matches the universe list"
    if resolve is not None:
        try:
            rec = resolve(company)
        except Exception:  # noqa: BLE001 - a resolver fault must not pass a wrong name
            rec = {}
        if rec.get("nse_symbol") == symbol.upper():
            return True, f"resolver: {rec.get('status')}"
        if rec.get("nse_symbol"):
            return False, (f"company '{company[:60]}' is {rec['nse_symbol']} in the universe list, not {symbol} "
                           f"({symbol} = '{listed}')")
    return False, f"company '{company[:60]}' does not match NSE symbol {symbol} (= '{listed}' in the universe list)"


def check_input(doc, date: str, *, names: dict | None = None, resolve=None) -> tuple[list[str], list[dict]]:
    """The filings step's input file -> (problems, valid items, duplicates removed). No problems = publishable.
    names (SYMBOL -> listed company name) switches the name check on (filings_mode check / publish pass it)."""
    problems, items, seen = [], [], set()
    if not isinstance(doc, dict):
        return ["input is not a JSON object {date, items, feeds?, feed_notes?}"], []
    extra = sorted(set(doc) - {"date", "items", "feeds", "feed_notes"})
    if extra:
        problems.append(f"unexpected top-level field(s) {extra}")
    if doc.get("date") != date:
        problems.append(f"date {doc.get('date')!r} is not {date}")
    if not isinstance(doc.get("items"), list):
        return problems + ["items must be a list (an empty list on a quiet day)"], []
    if len(doc["items"]) > MAX_ITEMS:
        problems.append(f"more than {MAX_ITEMS} items")
    feeds = doc.get("feeds", {})
    if not isinstance(feeds, dict) or any(not isinstance(k, str) or v not in FEED_STATES for k, v in feeds.items()):
        problems.append(f"feeds must map a feed name to one of {sorted(FEED_STATES)}")
    notes_err = check_feed_notes(doc.get("feed_notes"))
    if notes_err:
        problems.append(notes_err)
    if isinstance(feeds, dict) and feeds and all(v == "failed" for v in feeds.values()) and doc["items"]:
        problems.append("every feed is 'failed' but items are listed - a FAILED run carries no items")
    for i, it in enumerate(doc["items"]):
        errs = check_item(it, date)
        if not errs and names:
            ok, why = name_matches(it["company"], it["symbol"], names, resolve)
            if ok is False:
                errs = [why + " - fix the symbol or the company (one item = one filing)"]
        if errs:
            problems.extend(f"items[{i}] ({str((it or {}).get('symbol') if isinstance(it, dict) else '?')[:20]}): {e}"
                            for e in errs)
            continue
        # a feed-level link is shared by every item of the feed: the title tells two filings apart (G120)
        key = _dup_key(it)
        if key in seen:                    # the same filing listed twice: kept once, with the more careful status (audit 1, R2)
            kept = next(x for x in items if _dup_key(x) == key)
            if _CARE.get(it.get("text_status"), 0) > _CARE.get(kept.get("text_status"), 0):
                kept["text_status"] = it["text_status"]
                kept.pop("confirms", None)
            continue
        seen.add(key)
        items.append({**{k: it[k].strip() for k in ITEM_FIELDS},
                      **{k: it[k] for k in OPTIONAL_ITEM_FIELDS if k in it}})
    return problems, items


_CARE = {"plain": 1, "over": 2, "clarification": 3, "denied": 4}


def _dup_key(it: dict) -> tuple:
    return (it["symbol"], it["type"], it["link"].strip(), it["title"].strip() if it.get("link_kind") == "feed" else "")


def check_feed_notes(notes) -> str | None:
    """The optional per-feed reasons (G006): {feed name: text of 300 characters or fewer}; None = valid."""
    if notes is None:
        return None
    if not isinstance(notes, dict) or any(not isinstance(k, str) or not isinstance(v, str) or len(v) > MAX_NOTE_CHARS
                                          for k, v in notes.items()):
        return f"feed_notes must map a feed name to a text of {MAX_NOTE_CHARS} characters or fewer"
    return None


def failed_feeds(feeds: dict | None) -> list[str]:
    """Names of the feeds the filings step could not read (sorted; [] when none failed or no feed is listed)."""
    return sorted(k for k, v in (feeds or {}).items() if v == "failed") if isinstance(feeds, dict) else []


def run_status(feeds: dict | None, items: list, gaps=()) -> str:
    """FAILED when every listed feed failed and nothing was found; PARTIAL when at least one listed feed failed
    (audit A, AUD-A-01, 12 Dec 2026: before, a run with e.g. the pledge and results feeds failed was OK, and the
    NSE_FILINGS pill said "checked today") or when a fetch the day needs is missing or lost a feed (gaps, 06-5);
    otherwise OK. The failed names stay in `feeds`, the gaps in `coverage_gaps`."""
    if feeds and all(v == "failed" for v in feeds.values()) and not items:
        return "FAILED"
    return "PARTIAL" if failed_feeds(feeds) or gaps else "OK"


def build_doc(date: str, items: list[dict], feeds: dict | None, now: dt.datetime,
              feed_notes: dict | None = None, mode: str = MODE, coverage: dict | None = None, gaps=(), truncated=()) -> dict:
    if mode not in MODES:
        raise ValueError(f"mode {mode!r} is not one of {list(MODES)}")
    items = sorted(items, key=lambda x: (x["published_ist"], x["symbol"], x["type"], x["link"], x["title"]))
    doc = {"schema_version": SCHEMA_VERSION, "kind": KIND, "date": date,
           "generated_at_ist": now.astimezone(IST).isoformat(timespec="seconds"), "mode": mode, "synthetic": False,
           "status": run_status(feeds, items, gaps), "feeds": dict(sorted((feeds or {}).items()))}
    if coverage is not None:           # 06-5: what each fetch of the day read, and what no fetch read
        doc["coverage"], doc["coverage_gaps"] = coverage, list(gaps)
    if truncated:                      # G138: feeds cut at the item cap in a fetch of the day; no fault, the page warns
        doc["truncated_feeds"] = sorted(truncated)
    if feed_notes:                     # G006: the reason per feed is published, not thrown away
        doc["feed_notes"] = dict(sorted(feed_notes.items()))
    doc.update(items=items, note=RUNNER_NOTE if mode == RUNNER_MODE else NOTE)
    return doc


def read_until(doc: dict) -> tuple[str | None, str | None]:
    """G349: (HH:MM IST until which today's file was read, HH:MM of the later try that failed), or (None, None) when
    the last try of the morning read every feed. The earliest time counts when the feeds differ."""
    ft = ((doc.get("coverage") or {}).get("morning") or {}).get("failed_try") if isinstance(doc.get("coverage"), dict) else None
    try:
        return min(ft["read_until"].values())[11:16], ft["fetched_at_ist"][11:16]
    except (AttributeError, KeyError, TypeError, ValueError):
        return None, None


def check_doc(doc) -> list[str]:
    """A published filings_<D>.json (what the engine reads)."""
    if not isinstance(doc, dict) or doc.get("kind") != KIND or doc.get("schema_version") != SCHEMA_VERSION:
        return [f"not a {SCHEMA_VERSION} {KIND} file"]
    if doc.get("synthetic") is not False or doc.get("mode") not in MODES:
        return ["not real filings output (mode 'claude_digest' = the filings step of the 09:30 reader task, "
                "'runner_rss' = the GitHub runner's own fetch, RU-2)"]
    try:
        dt.date.fromisoformat(str(doc.get("date")))
    except ValueError:
        return ["bad date"]
    if not isinstance(doc.get("items"), list):
        return ["items must be a list"]
    if doc.get("status", "OK") not in STATUSES:
        return [f"status {doc.get('status')!r} is not one of {list(STATUSES)}"]
    if doc.get("status") == "FAILED" and doc["items"]:
        return ["a FAILED file carries no items"]
    feeds = doc.get("feeds")
    if feeds is not None and (not isinstance(feeds, dict) or any(v not in FEED_STATES for v in feeds.values())):
        return [f"feeds must map a feed name to one of {sorted(FEED_STATES)}"]
    if doc["mode"] == RUNNER_MODE and not feeds:          # audit 1 (R2): a runner file that names no feed read nothing
        return ["the runner's file names no feed"]
    gaps = doc.get("coverage_gaps", [])
    if not isinstance(gaps, list) or any(not isinstance(g, str) or not g for g in gaps):
        return ["coverage_gaps must be a list of texts"]
    if doc.get("status") == "PARTIAL" and not failed_feeds(doc.get("feeds")) and not gaps:
        return ["a PARTIAL file must name at least one failed feed in feeds (or a gap in coverage_gaps)"]
    cut = doc.get("truncated_feeds", [])
    if not isinstance(cut, list) or any(not isinstance(c, str) or not c for c in cut):
        return ["truncated_feeds must be a list of texts"]
    notes_err = check_feed_notes(doc.get("feed_notes"))
    if notes_err:
        return [notes_err]
    probs = []
    for i, it in enumerate(doc["items"]):
        probs.extend(f"items[{i}]: {e}" for e in check_item(it, doc["date"]))
    return probs


def evening_until(doc: dict) -> str | None:
    """last audit 1 (LA01-5): HH:MM IST of the last fetch of the evening before; None when there was none before midnight."""
    cov = doc.get("coverage") if isinstance(doc.get("coverage"), dict) else {}
    times = [str((cov.get(s) or {}).get("fetched_at_ist") or "")[11:16] for s in ("evening", "late")]
    return max((t for t in times if t >= "15:30"), default=None)


# ---------------------------------------------------------------- engine side
def file_path(root, day: str) -> Path:
    return Path(root) / day / f"filings_{day}.json"


def load_window(root, now: dt.datetime, lookback_days: float) -> tuple[list[dict], dict]:
    """Every valid filings file with date in (now - lookback, now] -> (docs, status).

    status: {"state": OK | PARTIAL | STALE | MISSING | FAILED, "latest": date or None, "files": n, "items": n,
             "bad": [...], "failed_feeds": [...], "truncated_feeds": [...]}  PARTIAL = today's file lists at least one
             failed feed (AUD-A-01). truncated_feeds (G138) = today's feeds that were cut at the item cap; the state stays.
      MISSING = no branch checkout or no file in the window (the digest did not publish: news-only gap, never
      "no red flags"); STALE = the newest file is older than today's date; FAILED = files exist but none is valid."""
    if root is None or not Path(root).is_dir():
        return [], {"state": "MISSING", "latest": None, "files": 0, "items": 0, "bad": [],
                    "error": "filings-facts branch not available to this run (nothing was published by the "
                             "reader task's filings step or the GitHub runner, or the branch is not checked out)"}
    today = now.astimezone(IST).date()
    lo = today - dt.timedelta(days=lookback_days)
    docs, bad, seen_files, failed_days = [], [], 0, []
    for d in sorted(p.name for p in Path(root).iterdir()
                    if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name)):
        try:
            day = dt.date.fromisoformat(d)
        except ValueError:                # audit #4 A12: a folder whose name is no date
            continue
        if not (lo < day <= today) or not file_path(root, d).exists():
            continue
        seen_files += 1
        try:
            doc = json.loads(file_path(root, d).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            bad.append(f"{d}: unreadable ({type(e).__name__})")
            continue
        errs = check_doc(doc)
        if errs or doc.get("date") != d:
            bad.append(f"{d}: " + ("; ".join(errs[:3]) if errs else "date in the file differs from its folder"))
            continue
        if doc.get("status") == "FAILED":
            failed_days.append(d)      # the step ran but every NSE feed failed: not a quiet day
            continue
        docs.append(doc)
    # the runner's own files from before it became the source (23 Dec 2026) stand under runner/ only (last audit 1, LA01-7)
    early = _before_the_switch(Path(root), lo, today, {d["date"] for d in docs if d.get("mode") == RUNNER_MODE})
    first = _first_seen(Path(root), lo, lookback_days)
    today_failed = today.isoformat() in failed_days
    if today_failed and (not docs or docs[-1]["date"] != today.isoformat()):
        return docs, {"state": "FAILED", "latest": docs[-1]["date"] if docs else None, "files": len(docs),
                      "items": sum(len(x["items"]) for x in docs), "bad": bad, "failed_days": failed_days,
                      "error": "the filings step ran today but every NSE feed failed (filings not checked)"}
    if not docs:
        state = "FAILED" if seen_files else "MISSING"
        return [], {"state": state, "latest": None, "files": 0, "items": 0, "bad": bad, "failed_days": failed_days,
                    "error": ("no valid filings-facts file in the red-flag lookback" if seen_files else
                              "no filings-facts file in the red-flag lookback (nothing was published by the reader "
                              "task's filings step or the GitHub runner)")}
    latest = docs[-1]["date"]
    state = "OK" if latest == today.isoformat() else "STALE"
    # 06-5: a fetch that never ran, or lost a feed, is named next to the failed feeds ("evening fetch")
    failed = failed_feeds(docs[-1].get("feeds")) + list(docs[-1].get("coverage_gaps") or []) if state == "OK" else []
    error = None if state == "OK" else f"newest filings-facts file is {latest}"
    if failed:                         # AUD-A-01: today's file was read, but not every feed (read from `feeds`,
                                       # so a file published OK before the fix with a failed feed is PARTIAL too)
        state, error = "PARTIAL", f"NSE filings partly checked today: {', '.join(failed)} failed"
    last, files = docs[-1], len(docs)
    docs = _keep_first_day(_merge_early(docs, early), first)
    return docs, {"state": state, "latest": latest, "files": files, "items": sum(len(d["items"]) for d in docs),
                  "bad": bad, "evening_until": evening_until(last) if state in ("OK", "PARTIAL") else None, "failed_days": failed_days, "failed_feeds": failed, "error": error,
                  "truncated_feeds": list(last.get("truncated_feeds") or []) if state in ("OK", "PARTIAL") else [],
                  # G349: read until when, if a later try of the same morning failed (state OK stays OK)
                  "read_until": read_until(last) if state in ("OK", "PARTIAL") else (None, None),
                  "mode": last.get("mode")}      # 06-7: who published the newest file


def _read_valid(p: Path, day: str) -> dict | None:
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if not check_doc(doc) and doc.get("date") == day and doc.get("status") != "FAILED" else None


def _days(root: Path, lo: dt.date, hi: dt.date) -> list[str]:
    """The day folders with lo < day <= hi, oldest first."""
    return sorted(p.name for p in root.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name)
                  and lo.isoformat() < p.name <= hi.isoformat()) if root.is_dir() else []


def _before_the_switch(root: Path, lo: dt.date, today: dt.date, have: set) -> list[dict]:
    """LA01-7: the valid files under runner/ of the days whose top-level file is not the runner's own. redfeed.load_events reads
    the board meetings of these days the same way (06-7)."""
    out = [_read_valid(file_path(root / "runner", d), d) for d in _days(root / "runner", lo, today) if d not in have]
    return [d for d in out if d and d.get("mode") == RUNNER_MODE]


def _merge_early(docs: list[dict], early: list[dict]) -> list[dict]:
    """The early runner files with the items that no other file holds, in the order of their days."""
    seen = {_dup_key(i) for d in docs for i in d["items"]}
    return sorted(docs + [{**d, "items": [i for i in d["items"] if _dup_key(i) not in seen]} for d in early], key=lambda d: d["date"])


def _undated(it: dict) -> tuple | None:
    return (it["symbol"], it["type"], it["title"]) if it.get("date_kind") == "fetched" else None


def _first_seen(root: Path, lo: dt.date, lookback_days: float) -> dict:
    """LA01-14: {undated item: the time it was first read} out of the files of the time before the window."""
    out = {}
    for d in _days(root, lo - dt.timedelta(days=lookback_days), lo):
        for it in (_read_valid(file_path(root, d), d) or {"items": []})["items"]:
            if _undated(it):
                out.setdefault(_undated(it), it["published_ist"])
    return out


def _keep_first_day(docs: list[dict], first: dict) -> list[dict]:
    """LA01-14: an item without a date of its own was given the day of each file that read it, and so never grew old."""
    first, out = dict(first), []
    for d in docs:
        items = [it if _undated(it) is None else {**it, "published_ist": min(first.setdefault(_undated(it), it["published_ist"]), it["published_ist"])} for it in d["items"]]
        out.append({**d, "items": items})
    return out


def items_from(docs: list[dict]) -> list[dict]:
    """Flat filing items for rules.evaluate(filing_items=...), oldest file first (each file's own order). The fields
    only the runner's code may set are dropped from any other file (AI proposes, code decides, AD6)."""
    return [{k: v for k, v in it.items() if d.get("mode") == RUNNER_MODE or k not in RUNNER_ONLY_FIELDS}
            for d in docs for it in d["items"]]
