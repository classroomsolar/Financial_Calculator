"""Red flags for the daily runs (evening, morning, weekly): official sources (SEBI RSS, RBI press releases, IBBI) + newspaper facts,
levelled by engine/redflags (D20 as amended 8 Dec 2026, contract C3/C4).

* Newspaper facts: every facts file on branch news-facts inside the red-flag lookback (30 days,
  engine/config/redflag_sources.json) goes through the C4 adapter, so a one-paper flag keeps blocking
  buys for the whole lookback, and two papers on different days still confirm a serious event type (D20 b, Dec3).
* newspaper_link_mode is forced to "nse_quote" here (Step 3 switch agreed in 2D): newspaper-only flags get
  the company's official NSE quote page as link, so they reach loaders.load_red_flags and the
  SUSPECTED level really blocks new buys.
* NSE exchange-filing facts (W6): when branch filings-facts is checked out (default .data/filings-facts,
  written by the 09:30 reader task's filings step with engine/news/filings_mode.py), every filings file inside the
  red-flag lookback is read (engine/redflags/filings.py) and levelled by rules.filing_evidence (D20:
  CONFIRMED only for a hard event or a strong-action cue, else SUSPECTED). Without the branch the status is
  MISSING and everything else works unchanged (the engine never needs Claude, W9).
* Extra sources (W6, magazines MAG1..MAG9) count like a paper (rules.EXTRA_CODE, design choice W6-E1); in
  latest.json their evidence carries extra_source = the code instead of `paper` (the 2.1 contract allows only
  FE, ET, Mint, BS in evidence.paper).
* NR-2 (G019, G173): attach_filing_match / attach_to_stock_news add filing_match / filing_ref / filing_match_reason
  (engine/news/link_filings.py) to news-based red flags and company news - evidence only, never a level change;
  load_events reads the dated board-meeting events for the case against's check 2 (runner/ in proof mode, events
  only; top-level in source mode). Both are display only: a fault is a status, never a stopped run.
* A source that fails is a status, never a crash. If every official source failed AND no newspaper was
  read, the check is incomplete: the caller blocks new buys (fail closed).
* clean_doc() (audit 9 Dec 2026, CODE-04 / CODE-05): the red-flag document is made public-safe and
  contract-valid ONCE, right after it is built or read, and the pipeline uses only the cleaned rows (latest.json
  red_flags, actions evidence, news, the veto). A row is never dropped for a bad field - a flagged stock must
  stay flagged (no new buys): a PAN-like code, e-mail or long digit run in a title is redacted; an http:// link
  becomes https://, any other non-https link is removed, and so is a link the privacy check refuses (AS-45); a time
  without a zone is read as IST (the field is published_ist), an unreadable time becomes null.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from decision import latest21
from redflags import archive as rf_archive
from redflags import filings as rf_filings
from redflags import news_adapter, output
from redflags import run as rf_run
from redflags import sources as rf_sources
from validate_latest_json import REGULATOR_LINK, percent_decoded

LINK_MODE = "nse_quote"
REPO = Path(__file__).resolve().parents[2]
FILINGS_DEFAULT = REPO / ".data" / rf_filings.BRANCH
ARCHIVE_DEFAULT = REPO / ".data" / rf_archive.BRANCH
_DEFAULT = object()
C1 = ("FE", "ET", "Mint", "BS")


def build(cfg: dict, *, now: dt.datetime, universe_csv, facts_docs: list[dict], http=None,
          read_official=True, filings_root=_DEFAULT, headline_items=(), archive_root=_DEFAULT) -> tuple[dict, dict]:
    """-> (2D red_flags document, status summary).

    archive_root: the redflag-archive checkout (audit 9 Dec 2026, OPS-10; engine/redflags/archive.py). The official
    items of the lookback window that the live feeds no longer show are evaluated together with the live items, so
    an official flag lasts the 30 days D20 sets, not the 2-4 days the publishers' feeds keep it. Default:
    .data/redflag-archive for a real run (http is None); with an injected http (tests, the SYNTHETIC dry run) the
    archive is read only when archive_root is passed. summary["archive_files"] = the day files this run adds
    (the caller writes them only when it persists). Only sources that answered THIS run count as official_ok (S7).

    headline_items: engine/news/feeds.redflag_items (daily headline feeds, 9 Dec 2026) - SUSPECTED-only
    evidence, never CONFIRMED.

    filings_root: the filings-facts checkout. Default: .data/filings-facts for a real run (http is None);
    a run with an injected http (tests, the SYNTHETIC dry run) reads filings facts only when filings_root is
    passed, so a local checkout can never change a test or dry-run result."""
    cfg = {**cfg, "newspaper_link_mode": LINK_MODE}
    facts, pre_ignored, bad = [], [], []
    for doc in facts_docs:
        try:
            f, ig = news_adapter.from_news_facts(doc)
            facts += f
            pre_ignored += ig
        except ValueError as e:
            bad.append(str(e)[:120])
    universe, uinfo = rf_run.load_universe(cfg, universe_csv)
    if read_official:
        items, status = rf_sources.read_all(cfg, http=http, now=now)
    else:
        items, status = [], {s["id"]: {"status": "disabled", "error": "not read in this run mode", "items": 0}
                             for s in cfg.get("sources", [])}
    if filings_root is _DEFAULT:
        filings_root = FILINGS_DEFAULT if http is None else None
    if archive_root is _DEFAULT:
        archive_root = ARCHIVE_DEFAULT if http is None else None
    lookback = float(cfg.get("lookback_days", 30))
    if read_official:
        archived, astatus = rf_archive.load_window(archive_root, now, lookback, cfg)
        all_items, added = rf_archive.combine(items, archived, cfg)
        archive_files = rf_archive.merge_live(archive_root, items, now, cfg) if archive_root is not None else {}
    else:
        all_items, added, archive_files = items, 0, {}
        astatus = {"state": "MISSING", "files": 0, "items": 0, "latest": None, "rejected": [],
                   "error": "official sources not read in this run mode"}
    if read_official:
        for sid, gone in rf_archive.never_read(all_items, cfg).items():      # audit 1 (P1-12): said on the page, never silent
            if gone and (status.get(sid) or {}).get("status") == "ok":
                why = (f"{len(gone)} release(s) between the first and the last known one were never read (the list holds only the newest "
                       f"{status[sid].get('items', 0)}): {', '.join(map(str, gone[-5:]))}" + (" and earlier ones" if len(gone) > 5 else ""))
                status[sid] = {**status[sid], "error": "; ".join(x for x in (status[sid].get("error"), why) if x)[:300]}
    astatus = {**astatus, "added_to_live": added, "live_items": len(items)}
    fdocs, fstatus = rf_filings.load_window(filings_root, now, lookback)
    doc = rf_run.build(cfg, now=now, official_items=all_items, source_status=status, newspaper_facts=facts,
                       universe=universe, universe_info=uinfo, pre_ignored=pre_ignored,
                       filing_items=rf_filings.items_from(fdocs), headline_items=headline_items)
    doc["filings_facts"] = fstatus
    doc["official_archive"] = astatus
    enabled = [k for k, v in status.items() if v.get("status") != "disabled"]
    ok = [k for k in enabled if status[k].get("status") == "ok"]
    summary = {"official_enabled": enabled, "official_ok": ok, "newspaper_files": len(facts_docs),
               "bad_facts_files": bad, "counts": doc["counts"], "filings": fstatus, "archive": astatus,
               "archive_files": archive_files, "archive_root": archive_root,
               # the filings-facts checkout this run read (None = none): the per-stock news layer reads the same one
               "filings_root": filings_root}
    return doc, summary


# ---------------------------------------------------------------- NR-2 (G019): news vs NSE filings, evidence only
NEWS_KINDS = ("newspaper", "headline")
_ORDER = {"MATCH": 0, "RELATED": 1, "NONE": 2}


def _news_dates(row: dict) -> list[str]:
    """The dates of a red-flag row's news evidence (newspaper edition date, headline publish date), newest first."""
    out = set()
    for e in row.get("evidence") or []:
        if isinstance(e, dict) and e.get("source_kind") in NEWS_KINDS:
            d = e.get("edition_date") if e.get("source_kind") == "newspaper" else None
            d = d or (str(e.get("published_ist"))[:10] if e.get("published_ist") else None)
            if d:
                out.add(d)
    return sorted(out, reverse=True)


def _has_news(row: dict) -> bool:
    return any(isinstance(e, dict) and e.get("source_kind") in NEWS_KINDS for e in row.get("evidence") or [])


def _public_ref(match: dict) -> dict:
    """AS-45: a filing whose own link the privacy check refuses is not cited (filing_ref needs its link):
    NONE / LINKER_FAILED for this one item. Evidence only, the level is never touched."""
    from news import link_filings as lf
    link = (match.get("filing_ref") or {}).get("link")
    return lf.none("LINKER_FAILED") if link and latest21.refused_text(link) else match


def attach_filing_match(rows: list[dict], filing_items: list[dict] | None, *,
                        filings_latest: str | None = None) -> list[dict]:
    """latest.json red_flags[] -> copies; every row with news evidence (newspaper, headline) gets filing_match /
    filing_ref / filing_match_reason (engine/news/link_filings.py) over its news dates - the best result wins (MATCH,
    then RELATED). A row built from a filing or an official source alone is the official record itself: unchanged.
    Evidence only (D20): the level, reasons and effect are never touched. A fault -> NONE / LINKER_FAILED."""
    from news import link_filings as lf
    out = []
    for r in rows:
        r = dict(r)
        if _has_news(r):
            try:
                got = [lf.link_one({"symbol": r.get("symbol"), "type": r.get("type"), "date": d}, filing_items,
                                   filings_latest=filings_latest) for d in _news_dates(r)] \
                    or [lf.none("NO_NEWS_DATE" if filing_items is not None else "FILINGS_MISSING")]
                best = sorted(enumerate(got), key=lambda x: (_ORDER[x[1]["filing_match"]], x[0]))[0][1]
                best = _public_ref(best)
            except Exception:  # noqa: BLE001 - display only: never stops the run, never changes a level
                best = lf.none("LINKER_FAILED")
            r.update(best)
        out.append(r)
    return out


def attach_to_stock_news(section: dict | None, filing_items: list[dict] | None, *,
                         filings_latest: str | None = None) -> dict | None:
    """stock_news section -> a copy whose company_news items carry the three fields (G019). Company news has no
    red-flag type, so the best is RELATED. A fault -> every item NONE / LINKER_FAILED (never a crash)."""
    from news import link_filings as lf
    if not isinstance(section, dict):
        return section
    out = {**section, "symbols": {}}
    for sym, s in (section.get("symbols") or {}).items():
        if not isinstance(s, dict):
            out["symbols"][sym] = s
            continue
        items = []
        for n in s.get("company_news") or []:
            n = dict(n)
            try:
                n.update(_public_ref(lf.link_one({"symbol": sym, "type": None, "date": n.get("date")}, filing_items,
                                                 filings_latest=filings_latest)))
            except Exception:  # noqa: BLE001
                n.update(lf.none("LINKER_FAILED"))
            items.append(n)
        out["symbols"][sym] = {**s, "company_news": items} if "company_news" in s else dict(s)
    return out


# ---------------------------------------------------------------- NR-2 (G173): dated board-meeting events
# AR-N36 (Check 2, D118 (9)): the only Board Meetings feed states that make a day 'read' for check 2's coverage.
COVER_STATES = ("ok", "quiet")


def events_route(mode: str) -> tuple[str, str]:
    """(sub-folder, label) of branch filings-facts the dated events are read from. Proof mode (RU-2 until gate P4)
    -> the runner's own files under runner/ (only their `events`, never their red-flag `items`); source mode (RU-3)
    -> the top-level edition the runner then writes (NR-2 design choice, records note NR-2); for a day whose top-level
    file has no events (the Claude edition, before the switch) load_events reads that day's runner/ file (06-7)."""
    return ("runner", "runner/") if mode != "source" else ("", "top-level")


def load_events(root, now: dt.datetime, *, mode: str, holidays: dict | None, lookback_days: float | None = None,
                cover_days: int | None = None) -> tuple[dict | None, dict]:
    """Dated results / board-meeting events for the case against's check 2 -> (events by symbol or None, info).

    events {symbol: [{kind, date, source, link, feed_date}]} - a notice whose text gave no meeting date is listed
    with date None and its reason (check 2 then names it, never guesses); unresolved notices are left out (no
    symbol). info {status ok | disabled, route, files, events, undated, bad, cover_from, cover_to, complete, note}:
    complete = every NSE session of the last `cover_days` (case_against SETTINGS events_cover_days) up to the latest
    session has a valid file whose Board Meetings feed was read; otherwise note says what is missing, and a stock
    with no notice is skipped with that note (a notice is filed days before the meeting).
    lookback_days (default: case_against SETTINGS events_keep_days): how far back dated notices are read, so that one stays until
    its meeting is over (audit 1, P2-2). A notice without a date is named for cover_days."""
    from decision import calendar as cal
    from decision import case_against
    from news import filings_build as fb
    cover_days = int(cover_days if cover_days is not None else case_against.SETTINGS["events_cover_days"])
    lookback_days = float(lookback_days if lookback_days is not None else case_against.SETTINGS["events_keep_days"])
    sub, label = events_route(mode)
    info = {"status": "disabled", "route": label, "files": 0, "events": 0, "undated": 0, "bad": [],
            "cover_from": None, "cover_to": None, "complete": False, "note": None}
    base = (Path(root) / sub if sub else Path(root)) if root is not None else None
    if base is None or not base.is_dir():
        info["note"] = (f"no NSE board-meeting record in this run (branch filings-facts {label} not available), so "
                        "results or a board meeting soon cannot be ruled out")
        return None, info
    today = now.astimezone(IST).date()
    lo = today - dt.timedelta(days=lookback_days)
    docs = {}
    # 06-7: in source mode the days before the switch are read from runner/ (a top-level file with events wins)
    bases = [base] + ([base / "runner"] if not sub and (base / "runner").is_dir() else [])
    for base, p in [(b, p) for b in bases for p in sorted(b.iterdir())]:
        if not (p.is_dir() and len(p.name) == 10 and p.name[4] == "-" and p.name[7] == "-"):
            continue
        try:
            day = dt.date.fromisoformat(p.name)
        except ValueError:
            continue
        f = rf_filings.file_path(base, p.name)
        if not (lo < day <= today) or not f.exists():
            continue
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            info["bad"].append(f"{p.name}: unreadable ({type(e).__name__})")
            continue
        errs = rf_filings.check_doc(doc) + fb.check_events(doc)
        if errs or doc.get("date") != p.name:
            info["bad"].append(f"{p.name}: " + ("; ".join(errs[:2]) if errs else "date differs from its folder"))
            continue
        if isinstance((docs.get(day) or {}).get("events"), list) and base is not bases[0]:
            continue
        docs[day] = doc
    if not docs:
        info["note"] = (f"no NSE board-meeting record ({label}) in the last {int(lookback_days)} days, so results "
                        "or a board meeting soon cannot be ruled out")
        return None, info
    by: dict = {}
    seen = set()
    # audit #4 A7: a later notice that cancels or moves a meeting takes the date of the earlier notices away; a notice that names
    # the date again after that brings it back
    gone = fb.last_off(o for d in docs.values() for o in d.get("events_off") or [])
    for day in sorted(docs):
        for e in docs[day].get("events") or []:
            k = (e["symbol"], e["kind"], e["meeting_date"])
            if k in seen or e["feed_date"] < gone.get((e["symbol"], e["meeting_date"]), ""):
                continue
            seen.add(k)
            by.setdefault(e["symbol"], []).append(
                {"kind": e["kind"], "date": e["meeting_date"], "link": e["link"], "feed_date": e["feed_date"][:10],
                 "source": f"{fb.EVENT_SOURCE}, notice of {e['feed_date'][:10]}"})
            info["events"] += 1
        for s in (docs[day].get("events_skipped") or []) if day > today - dt.timedelta(days=cover_days) else []:
            # audit 1 (R3): a meeting that is called off is no meeting whose date is missing; an earlier date that the notice
            # does not name stays and goes on blocking
            if not s.get("symbol") or s.get("reason") in ("UNRESOLVED", "MEETING_CANCELLED"):
                continue
            k = (s["symbol"], s.get("link"), "undated")
            if k in seen:
                continue
            seen.add(k)
            by.setdefault(s["symbol"], []).append(
                {"kind": "BOARD_MEETING", "date": None, "reason": s["reason"],
                 "feed_date": str(s.get("feed_date") or "")[:10] or None, "link": s.get("link"),
                 "source": fb.EVENT_SOURCE})
            info["undated"] += 1
    info["files"] = len(docs)

    def why_not(d):
        """None when the day's Board Meetings feed was read, else the reason in a few words. AR-N36 (Check 2, D118
        (9)): read = state `ok` or `quiet` AND the file carries an `events` list; `stale_source` (a frozen feed),
        `failed`, a missing or unknown state, or a pre-NR-2 file without `events` is not read - never 'clear'."""
        doc = docs.get(d)
        if doc is None:
            return "no valid file"
        if doc.get("status") == "FAILED":
            return "file status FAILED"
        state = (doc.get("feeds") or {}).get(fb.EVENT_FEED)
        if state not in COVER_STATES:
            return f"Board Meetings feed {state or 'missing'}"
        if not isinstance(doc.get("events"), list):
            return "no events list (file made before NR-2)"
        # audit 1 (R2): what no fetch of the file read. "morning fetch" loses nothing: the evening's feed holds the whole day
        lost = [g for g in doc.get("coverage_gaps") or [] if g.startswith((fb.EVENT_FEED, "fetch of ")) or g in ("evening fetch", "late fetch")]
        if lost:
            return f"not read: {', '.join(lost)}"
        return None

    def covered(d):
        return why_not(d) is None
    last = today if cal.is_session(today, holidays) else None
    if last is None:
        last = today - dt.timedelta(days=1)
        while not cal.is_session(last, holidays):
            last -= dt.timedelta(days=1)
    need_from = today - dt.timedelta(days=cover_days)
    d, first = last, None
    while d > need_from and covered(d):
        first = d
        d -= dt.timedelta(days=1)
        while not cal.is_session(d, holidays) and d > need_from:
            d -= dt.timedelta(days=1)
    info.update(status="ok", cover_to=last.isoformat() if first else None,
                cover_from=first.isoformat() if first else None, complete=first is not None and d <= need_from)
    if first is None:
        info["note"] = (f"no NSE board-meeting record for {last.isoformat()} ({label}: {why_not(last)}), so results "
                        "or a board meeting soon cannot be ruled out")
    elif not info["complete"]:
        info["note"] = (f"the NSE board-meeting record ({label}) runs without a gap only from {first.isoformat()} to "
                        f"{last.isoformat()} (needs {cover_days} days; {d.isoformat()}: {why_not(d)}), so an earlier "
                        "notice could be missing")
    return by, info


def filings_link_status(filing_items: list[dict] | None, fstate: str | None, linked_rows: list[dict]) -> dict:
    """pipeline_status.sources.filings_link (G019)."""
    counts = {k: 0 for k in _ORDER}
    for r in linked_rows:
        if r.get("filing_match") in counts:
            counts[r["filing_match"]] += 1
    if filing_items is None:
        return {"status": "disabled", "error": f"FILINGS_MISSING: no NSE filings facts in this run ({fstate or 'MISSING'})",
                "asof": None, "red_flags": counts}
    return {"status": "ok", "error": None, "asof": None, "red_flags": counts,
            "source": "branch filings-facts, top-level edition (window 3 days before to 1 day after the news)"}


def write(doc: dict, path) -> None:
    output.write(doc, path)


IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def _https(link):
    """https link as is; http:// upgraded; anything else -> None (the contract allows https links only)."""
    if not isinstance(link, str):
        return None
    link = link.strip()
    if link.lower().startswith("http://"):
        link = "https://" + link[len("http://"):]
    return link if link.startswith("https://") and len(link) > len("https://") else None


def _ist(value):
    """A published_ist value as an IST ISO time (+05:30). No zone -> read as IST (the field is *_ist);
    another zone -> converted; unreadable -> None. Never a made-up time."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        t = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    t = t.replace(tzinfo=IST) if t.tzinfo is None else t.astimezone(IST)
    return t.isoformat(timespec="seconds")


def clean_doc(doc: dict) -> tuple[dict, dict]:
    """-> (cleaned copy of a 2D red_flags document, {"links_fixed", "links_removed", "times_fixed",
    "times_removed", "rows"}). See the module docstring. The input is not modified."""
    counts = {"links_fixed": 0, "links_removed": 0, "times_fixed": 0, "times_removed": 0, "rows": 0}

    def fix(obj: dict) -> dict:
        obj = dict(obj)
        if obj.get("link") is not None:
            good = _https(obj["link"])
            # AS-45: private-looking text in the link; G354: a link the archive took a PAN out of. The flag stays
            # audit #2 A-F7: a live link that still holds a PAN, in small letters too, is taken out like the archived one
            # audit #3 A9: the search in small letters is for SEBI, RBI and IBBI links only (D188 (2)); an NSE file name or a
            # news address of that shape by chance keeps its link. The mark of the archive counts in every link
            # audit #4 A13: read without its %XX codes, however often it was coded
            plain = percent_decoded(good) if good else ""
            if good and (latest21.refused_text(good) or rf_archive.PAN_MARK in plain
                         or (REGULATOR_LINK.match(plain) and rf_archive.PAN_MARK in rf_archive.without_pan(good))):
                good = None
            if good != obj["link"]:
                counts["links_fixed" if good else "links_removed"] += 1
                obj["link"] = good
        if obj.get("published_ist") is not None:
            good = _ist(obj["published_ist"])
            if good != obj["published_ist"]:
                counts["times_fixed" if good else "times_removed"] += 1
                obj["published_ist"] = good
        return obj

    out = dict(doc)
    for key in ("items", "newspaper_only", "unresolved", "ignored", "newspaper_unresolved"):
        rows = []
        for r in doc.get(key) or []:
            if not isinstance(r, dict):
                continue
            r = fix(r)
            if isinstance(r.get("evidence"), list):
                r["evidence"] = [fix(e) for e in r["evidence"] if isinstance(e, dict)]
            rows.append(r)
            counts["rows"] += key in ("items", "newspaper_only")
        if key in doc:
            out[key] = latest21.sanitize(rows, latest21.TEXT_LIMITS)
    return out, counts


def rows_for_latest(doc: dict) -> list[dict]:
    """2D items[] + newspaper_only[] -> latest.json 2.1 red_flags[] (field for field, contract C3)."""
    keep = ("symbol", "type", "level", "hard_event", "reasons", "summary", "evidence", "source_ref", "title",
            "link", "source", "published_ist")
    out = []
    for r in list(doc.get("items") or []) + list(doc.get("newspaper_only") or []):
        if not isinstance(r, dict) or not r.get("symbol") or not r.get("type"):
            continue                 # no stock or no event type: nothing it could veto (never built by this engine)
        row = {k: r[k] for k in keep if k in r}
        if row.get("level") not in ("CONFIRMED", "SUSPECTED"):
            row["level"] = "SUSPECTED"       # a row without a valid level blocks buys and never forces a sale
        if "evidence" in row:
            row["evidence"] = [_evidence_c1(e) for e in row["evidence"]]
        row["effect"] = ("SELL at the next open (D20, D22c)" if r.get("level") == "CONFIRMED"
                         else "No new buys until confirmed or cleared (D20)")
        out.append(row)
    return sorted(out, key=lambda r: (r["level"] != "CONFIRMED", r["symbol"], r["type"]))


UNRESOLVED_MAX = 40          # rows of latest.json red_flags_unresolved (the rest is counted, never dropped silently)


def unresolved_for_latest(doc: dict, limit: int = UNRESOLVED_MAX) -> tuple[list[dict], int]:
    """latest.json 2.1 red_flags_unresolved[] (audit 9 Dec 2026, OPS-12) -> (rows, total before the cap).

    Newspaper red flags about a company with no NSE symbol in the universe (e.g. a listed company outside the
    Nifty 500). SHOWN ONLY: the model portfolio holds Nifty 500 stocks, so nothing is vetoed or sold; Jay checks
    whether he holds the company. would_be_level is the D20 level the same rules would give with a symbol."""
    keep = ("company_text", "type", "would_be_level", "hard_event", "reasons", "papers", "refs", "edition_date",
            "summary", "why_unresolved", "mentions")
    rows = []
    for r in doc.get("newspaper_unresolved") or []:
        if not isinstance(r, dict) or not r.get("company_text") or not r.get("type"):
            continue
        row = {k: r[k] for k in keep if k in r}
        row["would_be_level"] = row.get("would_be_level") if row.get("would_be_level") in ("CONFIRMED", "SUSPECTED") \
            else "SUSPECTED"
        extra = [p for p in row.get("papers") or [] if p not in C1]
        row["papers"] = [p for p in row.get("papers") or [] if p in C1]
        if extra:
            row["extra_sources"] = extra
        row["note"] = ("Not in the Nifty 500 list the model uses: no model action. If you hold this company, check "
                       "the news before deciding." + (" Reported as a confirmed-level event."
                                                      if row["would_be_level"] == "CONFIRMED" else ""))
        rows.append(row)
    return rows[:limit], len(rows)


def _evidence_c1(e: dict) -> dict:
    """latest.json 2.1 evidence.paper allows only FE, ET, Mint, BS: an extra source keeps its code as extra_source."""
    if isinstance(e, dict) and e.get("paper") is not None and e.get("paper") not in C1:
        e = dict(e)
        e["extra_source"] = e.pop("paper")
    return e


def filings_status(summary: dict) -> dict:
    """pipeline_status entry for the filings facts (validator states: MISSING -> disabled, with state MISSING)."""
    f = summary.get("filings") or {"state": "MISSING", "error": "not read in this run"}
    # PARTIAL (AUD-A-01: some of today's feeds failed) is "failed" for the source table, with the feed names kept
    st = {"OK": "ok", "PARTIAL": "failed", "STALE": "stale", "FAILED": "failed", "MISSING": "disabled"}[f["state"]]
    until, tried = f.get("read_until") or (None, None)         # G349
    cut = [str(x) for x in f.get("truncated_feeds") or []] if f["state"] in ("OK", "PARTIAL") else []       # G138
    notes = ([f"NSE filings read until {until} IST; the try at {tried} IST failed."] if until else []) \
        + ([f"NSE filings feed cut today (more items than the tool reads): {', '.join(cut)}."] if cut else [])
    return {"status": st, "state": f["state"], "error": f.get("error"), "asof": f.get("latest"),
            **({"note": " ".join(notes)} if notes else {}),
            "files": f.get("files", 0), "items": f.get("items", 0),
            "failed_feeds": list(f.get("failed_feeds") or []) if f["state"] == "PARTIAL" else [], "truncated_feeds": cut,
            "source": ("branch filings-facts (09:30 reader task, filings step)" if f.get("mode") == rf_filings.MODE else
                       # last audit 1 (LA01-5): NSE's feed drops the day at midnight, and the last fetch comes before it
                       "branch filings-facts (GitHub runner)" + (f"; the evening before read until {f['evening_until']} IST, a filing between then and "
                                                                 "midnight is not seen" if f.get("evening_until") else ""))}


def levels_by_symbol(rows: list[dict]) -> dict[str, list[dict]]:
    by = {}
    for r in rows:
        by.setdefault(r["symbol"], []).append(r)
    return by


OFFICIAL_NAMES = {"sebi_rss": "SEBI", "rbi_press_releases": "RBI", "ibbi_public_announcements": "IBBI"}


def pipeline_entries(doc: dict, summary: dict) -> dict:
    """pipeline_status.sources entries: one per official source + newspapers-as-red-flag input."""
    out = {}
    for k, v in (doc.get("sources") or {}).items():
        out[f"red_flags_{k}"] = {"status": v.get("status") if v.get("status") in ("ok", "failed", "disabled")
                                 else "failed", "error": v.get("error"), "items": v.get("items", 0)}
    c = doc.get("counts") or {}
    st = "ok" if summary["official_ok"] else ("failed" if summary["official_enabled"] else "disabled")
    out["red_flags_official"] = {"status": st, "error": None if st == "ok" else
                                 "no official red-flag source answered this run",
                                 "confirmed": c.get("confirmed", 0), "suspected": c.get("suspected", 0),
                                 "unresolved": c.get("unresolved", 0),
                                 "newspaper_unresolved_flags": len(doc.get("newspaper_unresolved") or []),
                                 "newspaper_files_read": summary["newspaper_files"]}
    out["red_flags_official"]["ignored"] = c.get("ignored", 0)
    # audit 02-5: rule S7 needs only one official source, but the page must say which ones did not answer
    ok_ids = set(summary.get("official_ok") or [])
    out["red_flags_official"]["failed_feeds"] = [OFFICIAL_NAMES.get(k, k) for k in summary.get("official_enabled") or []
                                                 if k not in ok_ids]
    out["red_flags_nse_filings_facts"] = filings_status(summary)
    out["red_flags_archive"] = archive_status(summary)
    return out


def archive_status(summary: dict) -> dict:
    """pipeline_status entry for the official-item archive (branch redflag-archive, OPS-10). MISSING -> disabled:
    the engine works without it (the flags then last only as long as the live feeds show them)."""
    a = summary.get("archive") or {"state": "MISSING", "error": "not read in this run"}
    st = {"OK": "ok", "FAILED": "failed", "MISSING": "disabled"}.get(a.get("state"), "failed")
    return {"status": st, "state": a.get("state"), "error": a.get("error"), "asof": a.get("latest"),
            "files": a.get("files", 0), "items": a.get("items", 0), "added_to_live": a.get("added_to_live", 0),
            "new_day_files": len(summary.get("archive_files") or {}),
            "source": "branch redflag-archive (official items of the last 30 days)"}


def lookback_status(unread: dict, summary: dict, today: str) -> dict:
    """last audit 1 (LA03-1): pipeline_status entry for the stored days the red flags of the last 30 days (headlines: 7) come from. A day
    whose file is there and cannot be read takes its flags with it: it is named, and no stock is then "clear" (todays_list.checks_passed).
    unread: {kind: ["... <YYYY-MM-DD> ...", ...]}; the filings and the official lists name theirs in `summary`."""
    every = {**unread, "NSE filings": (summary.get("filings") or {}).get("bad") or [],
             "SEBI, RBI and IBBI lists": (summary.get("archive") or {}).get("rejected") or []}
    days = {k: sorted({m[0] for x in v for m in [re.search(r"\d{4}-\d{2}-\d{2}", x)] if m}) for k, v in every.items()}
    said = [f"{k} of {', '.join(f'{dt.date.fromisoformat(d):%d %b %Y}' for d in v)}" for k, v in days.items() if v]
    return {"status": "failed" if said else "ok", "asof": today, "unread": said,
            "error": "the stored file cannot be read, so its red flags are missing: " + "; ".join(said) if said else None}


def load_cfg(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
