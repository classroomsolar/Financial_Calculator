"""NSE exchange-filing facts (branch `filings-facts`, W6, Sir's decision 9 Dec 2026). Stdlib only.

Why: NSE filings RSS is blocked from GitHub Actions (probe 7 Dec 2026). The filings step of the Claude 09:30 reader task (D30; the 10:30 market digest task is retired)
web-fetches the NSE filings RSS feeds, and from W6 publishes its filing red flags as FACTS to the no-deploy
branch `filings-facts` with engine/news/filings_mode.py (same pattern as the newspaper reader). The engine's
red-flag loader (engine/decision/redfeed.py) reads them here when the branch is checked out (.data/filings-facts)
and keeps working without them (status MISSING): the engine never needs Claude (W9).

Branch layout:  <D>/filings_<D>.json  (+ runs.log)
Input the digest writes (filings_mode check / publish --in FILE):
  {"date": "YYYY-MM-DD", "items": [ITEM, ...], "feeds": {"<feed>": "ok" | "failed" | "empty", ...} (optional)}
ITEM (exactly these fields):
  symbol         NSE symbol as printed by NSE (e.g. "M&M", "BAJAJ-AUTO")
  company        company name as in the filing
  type           one of scoring.ADVERSE_EVENT_TYPES (the digest's red-flag type)
  title          the filing title, shortened (200 characters or fewer)
  link           https link on nsearchives.nseindia.com or www.nseindia.com (the filing itself)
  published_ist  "YYYY-MM-DDTHH:MM[:SS]+05:30"
  summary        own words, 40 words or fewer (never pasted filing text)
  source         "NSE-RSS <feed>" (e.g. "NSE-RSS Announcements")
Published file (filings-facts-1.0): {schema_version, kind "nse_filing_facts", date, generated_at_ist, mode
  "claude_digest", synthetic false, status "OK" | "PARTIAL" | "FAILED", feeds, items[], note}.
  status PARTIAL = at least one listed feed failed (AUD-A-01): the items of the feeds that were read are used, and
  Today's list says "NSE filings partly checked: <failed feeds> failed" (never "checked today").
  status FAILED = every listed feed failed (Step 0, 10 Dec 2026): published so the engine shows "NSE filings: not
  checked", never a false quiet day; a FAILED file carries no items. At least one feed must be listed then.
Levels are decided by engine/redflags/rules.filing_evidence (D20): CONFIRMED only for a hard event or a
strong-action cue; otherwise SUSPECTED (blocks buys only).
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
BRANCH = "filings-facts"
ITEM_FIELDS = ("symbol", "company", "type", "title", "link", "published_ist", "summary", "source")
# NSE hosts a filing link may point to. NSE now serves filing PDFs from nsearchives.nseindia.in and redirects
# www.nseindia.com to www.nseindia.in (probe runs 48830738108 / 48938092591; step 7 gap G124, Sir's yes 13 Dec 2026):
# the same NSE source on its new .in hosts, so both are allowed (CLAUDE.md rule 3 / AD13 note).
ALLOWED_HOSTS = {"nsearchives.nseindia.com", "www.nseindia.com", "nseindia.com", "archives.nseindia.com",
                 "nsearchives.nseindia.in", "www.nseindia.in"}
FEED_STATES = {"ok", "failed", "empty"}
STATUSES = ("OK", "PARTIAL", "FAILED")
MAX_ITEMS = 500
MAX_AGE_DAYS = 10          # an item published more than 10 days before the file date is refused (window error)
SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9&\-]{0,19}$")
IST_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?\+05:30$")
SOURCE_RE = re.compile(r"^NSE-RSS [A-Za-z][A-Za-z0-9 _/&\-]{0,40}$")
NOTE = ("NSE exchange-filing red flags as facts, published by the filings step of the Claude 09:30 reader task (the NSE filings RSS "
        "is blocked from GitHub). Own-words summaries; verify every item on its NSE link. Research only; no orders.")


def check_item(it, date: str) -> list[str]:
    """Problems with one item (empty list = valid)."""
    if not isinstance(it, dict):
        return ["not an object"]
    errs = []
    extra = sorted(set(it) - set(ITEM_FIELDS))
    if extra:
        errs.append(f"unexpected field(s) {extra}")
    for k in ITEM_FIELDS:
        if not isinstance(it.get(k), str) or not it.get(k).strip():
            errs.append(f"{k} missing or empty")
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
    if u.scheme != "https" or (u.hostname or "").lower() not in ALLOWED_HOSTS:
        errs.append("link must be https on an NSE host (nsearchives.nseindia.com / .in, www.nseindia.com / .in)")
    if not IST_RE.match(it["published_ist"]):
        errs.append("published_ist must look like 2026-12-09T10:05:00+05:30")
    else:
        pub = dt.datetime.fromisoformat(it["published_ist"]).date()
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
    if a and (a == b or a.startswith(b + " ") or (b.startswith(a + " ") and (len(a.split()) >= 2 or len(a) >= 5))):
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
        return ["input is not a JSON object {date, items, feeds?}"], []
    extra = sorted(set(doc) - {"date", "items", "feeds"})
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
        key = (it["symbol"], it["type"], it["link"])
        if key in seen:
            continue                       # the same filing listed twice: kept once
        seen.add(key)
        items.append({k: it[k].strip() for k in ITEM_FIELDS})
    return problems, items


def failed_feeds(feeds: dict | None) -> list[str]:
    """Names of the feeds the filings step could not read (sorted; [] when none failed or no feed is listed)."""
    return sorted(k for k, v in (feeds or {}).items() if v == "failed") if isinstance(feeds, dict) else []


def run_status(feeds: dict | None, items: list) -> str:
    """FAILED when every listed feed failed and nothing was found; PARTIAL when at least one listed feed failed
    (audit A, AUD-A-01, 12 Dec 2026: before, a run with e.g. the pledge and results feeds failed was OK, and the
    NSE_FILINGS pill said "checked today"); otherwise OK. The failed names stay in `feeds`."""
    if feeds and all(v == "failed" for v in feeds.values()) and not items:
        return "FAILED"
    return "PARTIAL" if failed_feeds(feeds) else "OK"


def build_doc(date: str, items: list[dict], feeds: dict | None, now: dt.datetime) -> dict:
    items = sorted(items, key=lambda x: (x["published_ist"], x["symbol"], x["type"], x["link"]))
    return {"schema_version": SCHEMA_VERSION, "kind": KIND, "date": date,
            "generated_at_ist": now.astimezone(IST).isoformat(timespec="seconds"), "mode": MODE, "synthetic": False,
            "status": run_status(feeds, items), "feeds": dict(sorted((feeds or {}).items())), "items": items,
            "note": NOTE}


def check_doc(doc) -> list[str]:
    """A published filings_<D>.json (what the engine reads)."""
    if not isinstance(doc, dict) or doc.get("kind") != KIND or doc.get("schema_version") != SCHEMA_VERSION:
        return [f"not a {SCHEMA_VERSION} {KIND} file"]
    if doc.get("synthetic") is not False or doc.get("mode") != MODE:
        return ["not real reader-task output (mode 'claude_digest' = the filings step of the 09:30 reader task)"]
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
    if doc.get("status") == "PARTIAL" and not failed_feeds(doc.get("feeds")):
        return ["a PARTIAL file must name at least one failed feed in feeds"]
    probs = []
    for i, it in enumerate(doc["items"]):
        probs.extend(f"items[{i}]: {e}" for e in check_item(it, doc["date"]))
    return probs


# ---------------------------------------------------------------- engine side
def file_path(root, day: str) -> Path:
    return Path(root) / day / f"filings_{day}.json"


def load_window(root, now: dt.datetime, lookback_days: float) -> tuple[list[dict], dict]:
    """Every valid filings file with date in (now - lookback, now] -> (docs, status).

    status: {"state": OK | PARTIAL | STALE | MISSING | FAILED, "latest": date or None, "files": n, "items": n,
             "bad": [...], "failed_feeds": [...]}  PARTIAL = today's file lists at least one failed feed (AUD-A-01).
      MISSING = no branch checkout or no file in the window (the digest did not publish: news-only gap, never
      "no red flags"); STALE = the newest file is older than today's date; FAILED = files exist but none is valid."""
    if root is None or not Path(root).is_dir():
        return [], {"state": "MISSING", "latest": None, "files": 0, "items": 0, "bad": [],
                    "error": "filings-facts branch not available to this run (the reader task's filings step did "
                             "not publish, or the branch is not checked out)"}
    today = now.astimezone(IST).date()
    lo = today - dt.timedelta(days=lookback_days)
    docs, bad, seen_files, failed_days = [], [], 0, []
    for d in sorted(p.name for p in Path(root).iterdir()
                    if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name)):
        day = dt.date.fromisoformat(d)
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
    today_failed = today.isoformat() in failed_days
    if today_failed and (not docs or docs[-1]["date"] != today.isoformat()):
        return docs, {"state": "FAILED", "latest": docs[-1]["date"] if docs else None, "files": len(docs),
                      "items": sum(len(x["items"]) for x in docs), "bad": bad, "failed_days": failed_days,
                      "error": "the filings step ran today but every NSE feed failed (filings not checked)"}
    if not docs:
        state = "FAILED" if seen_files else "MISSING"
        return [], {"state": state, "latest": None, "files": 0, "items": 0, "bad": bad, "failed_days": failed_days,
                    "error": ("no valid filings-facts file in the red-flag lookback" if seen_files else
                              "no filings-facts file in the red-flag lookback (the reader task's filings step did "
                              "not publish)")}
    latest = docs[-1]["date"]
    state = "OK" if latest == today.isoformat() else "STALE"
    failed = failed_feeds(docs[-1].get("feeds")) if state == "OK" else []
    error = None if state == "OK" else f"newest filings-facts file is {latest}"
    if failed:                         # AUD-A-01: today's file was read, but not every feed (read from `feeds`,
                                       # so a file published OK before the fix with a failed feed is PARTIAL too)
        state, error = "PARTIAL", f"NSE filings partly checked today: {', '.join(failed)} failed"
    return docs, {"state": state, "latest": latest, "files": len(docs), "items": sum(len(d["items"]) for d in docs),
                  "bad": bad, "failed_days": failed_days, "failed_feeds": failed, "error": error}


def items_from(docs: list[dict]) -> list[dict]:
    """Flat filing items for rules.evaluate(filing_items=...), oldest file first (each file's own order)."""
    return [dict(it) for d in docs for it in d["items"]]
