"""Daily archive of the official red-flag items (audit 9 Dec 2026, OPS-10). Stdlib only, no network.

Why: D20 sets a 30-day lookback, but the official feeds show an item only for a short time (SEBI RSS: 30 items,
about 4 business days; RBI press releases: 10 items, about 2 days; IBBI: the current page). The engine read only
the live feed, so an official flag stopped blocking buys - or stopped being a CONFIRMED sell - as soon as the
publisher's feed rolled on, days instead of 30.

What: every run that persists merges the normalised items it read (engine/redflags/sources.py: title, link, IST
time, the short PAN-free description, category, subject - nothing else is fetched or kept) into one JSON file per
PUBLICATION date on the no-deploy branch `redflag-archive`:

    <YYYY-MM-DD>/official_<YYYY-MM-DD>.json     items published that day (merged by source + link + title)
    <run date>/run_<run date>_<mode>.json       that run's counts and its unresolved / ignored lists (audit trail;
                                                before, they stayed on the runner)

The engine then evaluates the live items PLUS the archived items of the lookback window (a live copy wins). The
levels are worked out again each run by the same rules (engine/redflags/rules.py); the archive stores evidence,
never a level. Fail safe: no checkout, an unreadable or malformed day file, or an item that fails its checks is a
status ("rejected"), never a crash, and never data. The S7 rule is unchanged: only sources that ANSWERED this
run count as "the official check ran"; archived items never make a failed check look complete.

Text is redacted once more on the way in (latest21: PAN in any case, e-mail, long digit runs, spaced mobile and
Aadhaar-style numbers) and links must be https on a host the source's config allows. A PAN inside a link (SEBI puts
it there itself) is replaced by PAN_MARK (G354, Jay 24 Dec 2026): such a link is evidence of which notice it was, it
no longer opens, so engine/decision/redfeed.py shows no link for it.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from decision import latest21
from ops import nodeploy
from redflags import sources as rf_sources
from validate_latest_json import percent_decoded

BRANCH = "redflag-archive"
KIND = "official_redflag_items"
RUN_KIND = "redflag_run_report"
SCHEMA = 1
IST = rf_sources.IST
ITEM_KEYS = ("source", "source_name", "source_kind", "title", "link", "published_ist", "date_only", "raw_text",
             "category", "subject")
DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
PAN_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{5}[0-9]{4}[A-Za-z](?![A-Za-z0-9])")   # as in latest21 / the validator
PAN_MARK = "panremoved"
MAX_ITEMS_PER_DAY = 2000          # a day file larger than this is not a regulator's feed: rejected
NOTE = ("Official red-flag items as the publishers listed them (SEBI RSS, RBI press releases RSS, IBBI public "
        "announcements), normalised by engine/redflags/sources.py. Evidence only: levels are worked out by the "
        "engine each run. Research labels only; no orders.")


def without_pan(node):
    """G354: the same value with every PAN-shaped part replaced, in links and in any other text, at any depth."""
    if isinstance(node, dict):
        return {k: without_pan(v) for k, v in node.items()}
    if isinstance(node, list):
        return [without_pan(v) for v in node]
    if not isinstance(node, str):
        return node
    if "%" in node:                                  # audit #3 A12: a PAN written with %XX codes, encoded twice too
        plain = percent_decoded(node)
        if PAN_RE.search(plain):
            node = plain
    return PAN_RE.sub(PAN_MARK, node)


def _public_link(link: str) -> str:
    """audit 1 (R2): the branch is public: a link that holds an e-mail address or the like keeps only its page address."""
    link = without_pan(link)
    if latest21.refused_text(link):
        link = link.split("?")[0].split("#")[0]
        if latest21.refused_text(link):
            p = urlsplit(link)
            link = f"https://{p.hostname}/"
    return link


def item_key(it: dict) -> str:
    return f"{it.get('source')}|{without_pan(it.get('link'))}|{it.get('title')}"


def day_file(root, day: str) -> Path:
    return Path(root) / day / f"official_{day}.json"


def run_file_rel(day: str, mode: str) -> str:
    return f"{day}/run_{day}_{mode}.json"


def allowed_sources(cfg: dict) -> dict:
    """{source id: allowed hosts} for the ENABLED official sources (a disabled source's old items are not used)."""
    return {s["id"]: [h.lower() for h in s.get("allowed_hosts") or []] for s in cfg.get("sources", [])
            if s.get("enabled") and s.get("kind", "official") == "official"}


def clean_item(it, allowed: dict) -> dict | None:
    """One archived or live item -> the item the rules may read, or None when it fails a check."""
    if not isinstance(it, dict) or it.get("source") not in allowed:
        return None
    title, link = it.get("title"), it.get("link")
    if not isinstance(title, str) or not title.strip() or len(title) > rf_sources.TITLE_MAX:
        return None
    if not isinstance(link, str) or not link.startswith("https://"):
        return None
    host = (urlsplit(link).hostname or "").lower()
    hosts = allowed[it["source"]]
    if hosts and not any(host == h or host.endswith("." + h) for h in hosts):
        return None
    try:
        when = dt.datetime.fromisoformat(str(it.get("published_ist")))
        if when.tzinfo is None:
            return None
    except ValueError:
        return None
    raw = it.get("raw_text")
    if raw is not None and (not isinstance(raw, str) or len(raw) > rf_sources.RAW_TEXT_MAX):
        return None
    out = {"source": it["source"], "source_name": it.get("source_name") if isinstance(it.get("source_name"), str) else it["source"],
           "source_kind": "official", "title": latest21._clean(title), "link": _public_link(link),
           "published_ist": when.astimezone(IST).isoformat(), "date_only": bool(it.get("date_only")),
           "raw_text": latest21._clean(raw or ""),
           "category": it.get("category") if isinstance(it.get("category"), str) else None,
           "subject": latest21._clean(it["subject"]) if isinstance(it.get("subject"), str) else None}
    return out


def _day_of(it: dict) -> str:
    return dt.datetime.fromisoformat(it["published_ist"]).astimezone(IST).date().isoformat()


def load_day(root, day: str, allowed: dict) -> tuple[list[dict], str | None]:
    """-> (items, error). No file = ([], None). A file that is not a valid archive document, or holds an item of
    another date, is rejected whole (error text), never partly used."""
    p = day_file(root, day)
    if not p.exists():
        return [], None
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [], f"{p.name}: unreadable ({type(e).__name__})"
    if not isinstance(doc, dict) or doc.get("kind") != KIND or doc.get("schema_version") != SCHEMA \
            or doc.get("date") != day or not isinstance(doc.get("items"), list):
        return [], f"{p.name}: not a {KIND} document for {day}"
    if len(doc["items"]) > MAX_ITEMS_PER_DAY:
        return [], f"{p.name}: {len(doc['items'])} items (more than {MAX_ITEMS_PER_DAY})"
    out, skipped = [], 0
    for it in doc["items"]:
        c = clean_item(it, allowed)
        if c is None:
            skipped += 1                       # e.g. an item of a source that is disabled today: left out
            continue
        if _day_of(c) != day:
            return [], f"{p.name}: holds an item published on {_day_of(c)}"
        out.append(c)
    return out, None


def load_window(root, now: dt.datetime, lookback_days: float, cfg: dict) -> tuple[list[dict], dict]:
    """Archived items of the lookback window (publication dates now - lookback_days - 1 .. now + 1 day).
    -> (items, status {"state": OK | MISSING | FAILED, "files", "items", "latest", "rejected": [...], "error"})."""
    if root is None or not Path(root).is_dir():
        return [], {"state": "MISSING", "files": 0, "items": 0, "latest": None, "rejected": [],
                    "error": f"branch {BRANCH} not available to this run (first run, or not checked out)"}
    allowed = allowed_sources(cfg)
    today = now.astimezone(IST).date()
    items, rejected, files, latest = [], [], 0, None
    for k in range(int(lookback_days) + 2, -2, -1):
        day = (today - dt.timedelta(days=k)).isoformat()
        got, err = load_day(root, day, allowed)
        if err:
            rejected.append(err)
            continue
        if day_file(root, day).exists():
            files += 1
            latest = day
        items += got
    # audit 1 (R2): a day that could not be read is a day whose flags are lost: said as a fault, never "OK"
    state = "OK" if not rejected else "PARTIAL" if files else "FAILED"
    return items, {"state": state, "files": files, "items": len(items), "latest": latest, "rejected": rejected[:10],
                   "error": (f"{len(rejected)} day file(s) not readable: " + "; ".join(rejected[:3]) if rejected else None)}


def combine(live: list[dict], archived: list[dict], cfg: dict) -> tuple[list[dict], int]:
    """Live items first (as read), then the archived items the live feeds no longer show.
    -> (items, added from archive). A live item is matched to its archived copy by the key of its cleaned form."""
    allowed = allowed_sources(cfg)
    seen = {item_key(clean_item(i, allowed) or i) for i in live} | {item_key(i) for i in live}
    extra = []
    for a in archived:
        k = item_key(a)
        if k not in seen:
            seen.add(k)
            extra.append(a)
    return list(live) + extra, len(extra)


def never_read(items: list[dict], cfg: dict) -> dict[str, list[int]]:
    """audit 1 (P1-12): {source id: numbers between the first and the last known one that no read has seen}, for a source that numbers
    its items (number_in_link). Its list is short, so on a busy day some fall out between two reads."""
    out = {}
    for s in cfg.get("sources", []):
        if not s.get("enabled") or not s.get("number_in_link"):
            continue
        known = {int(m[1]) for i in items if i.get("source") == s["id"] and (m := re.search(s["number_in_link"], i.get("link") or ""))}
        if known:
            out[s["id"]] = [n for n in range(min(known), max(known)) if n not in known]
    return out


def merge_live(root, live: list[dict], now: dt.datetime, cfg: dict) -> dict:
    """The day files this run must write: {relative path: document}, only for days whose content changes.
    An existing day file that is unreadable is left alone (never overwritten with less)."""
    allowed = allowed_sources(cfg)
    by_day: dict[str, list[dict]] = {}
    for it in live:
        c = clean_item(it, allowed)
        if c is not None:
            by_day.setdefault(_day_of(c), []).append(c)
    out = {}
    stamp = now.astimezone(IST).isoformat(timespec="seconds")
    for day, new in sorted(by_day.items()):
        old, err = load_day(root, day, allowed) if root is not None else ([], None)
        if err:
            continue
        first_seen, raw_items = {}, []
        p = day_file(root, day) if root is not None else None
        if p is not None and p.exists():
            try:
                raw_items = [i for i in json.loads(p.read_text(encoding="utf-8"))["items"] if isinstance(i, dict)]
                first_seen = {item_key(i): i.get("first_seen_ist") for i in raw_items}
            except (OSError, ValueError, KeyError, TypeError):
                first_seen = {}
        merged, seen = [], set()
        for it in old + new:                    # an archived item keeps its place; a new one is added after it
            k = item_key(it)
            if k in seen:
                continue
            seen.add(k)
            merged.append({**it, "first_seen_ist": first_seen.get(k) or stamp})
        stored = json.dumps(raw_items, ensure_ascii=False)
        if len(merged) == len(old) and without_pan(stored) == stored:           # audit 1 (R2): an old PAN link is written anew
            continue                            # nothing new for that day: no rewrite, no git diff
        merged.sort(key=lambda i: (i["published_ist"], i["source"], i["link"], i["title"]))
        out[f"{day}/official_{day}.json"] = {
            "schema_version": SCHEMA, "kind": KIND, "date": day, "updated_at_ist": stamp,
            "counts": {"items": len(merged), "by_source": _by_source(merged)}, "items": merged, "note": NOTE}
    return out


def _by_source(items: list[dict]) -> dict:
    out: dict[str, int] = {}
    for i in items:
        out[i["source"]] = out.get(i["source"], 0) + 1
    return dict(sorted(out.items()))


def run_report(doc: dict, mode: str, now: dt.datetime, archive_status: dict, added: int) -> tuple[str, dict]:
    """The run's own audit trail for the archive branch: counts + the unresolved and ignored lists of the
    (already cleaned) red-flag document. -> (relative path, document)."""
    day = now.astimezone(IST).date().isoformat()
    rep = {"schema_version": SCHEMA, "kind": RUN_KIND, "date": day, "mode": mode,
           "generated_at_ist": now.astimezone(IST).isoformat(timespec="seconds"),
           "counts": doc.get("counts") or {}, "sources": {k: {"status": v.get("status"), "items": v.get("items", 0),
                                                              "error": v.get("error")}
                                                          for k, v in (doc.get("sources") or {}).items()},
           "archive": {"state": archive_status.get("state"), "files": archive_status.get("files"),
                       "items_in_window": archive_status.get("items"), "added_to_live": added,
                       "rejected": archive_status.get("rejected") or []},
           "unresolved": doc.get("unresolved") or [], "ignored": doc.get("ignored") or [],
           "note": "unresolved = adverse items whose company could not be matched to one NSE symbol; ignored = "
                   "outside the lookback, not adverse for a listed company, or set aside by a rule. Lists are cut "
                   "at 200 rows each; counts give the full numbers."}
    return run_file_rel(day, mode), without_pan(rep)


def write_files(root, files: dict) -> list[str]:
    """Write {relative path: document} under root (temp file + replace). -> the paths written."""
    done = []
    for rel, doc in sorted(files.items()):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}/(official_\d{4}-\d{2}-\d{2}|run_\d{4}-\d{2}-\d{2}_[a-z]+)\.json", rel):
            raise ValueError(f"not an archive path: {rel}")
        p = Path(root) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(p)
        done.append(rel)
    return done


# ---------------------------------------------------------------- reads between the daily runs (audit 1, P1-12)
def push_items(remote: str, items: list[dict], now: dt.datetime, cfg: dict, *, runs: dict | None = None, message: str,
               tries: int = 5, pause_s: float = 10) -> str:
    """Put items (and run reports {relative path: text}) on top of the newest state of the branch and push it, without force. Every
    try starts from a fresh copy, so two jobs that write at the same time lose nothing. -> what was done; raises after the last try."""
    def git(cwd, *a):
        return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout
    last = None
    for k in range(tries):
        if k:
            time.sleep(pause_s)
        with tempfile.TemporaryDirectory() as t:
            try:
                git(t, "clone", "-q", "--depth", "1", "--branch", BRANCH, remote, "b")
                b = Path(t) / "b"
                write_files(b, merge_live(b, items, now, cfg))
                for rel, text in (runs or {}).items():
                    (b / rel).parent.mkdir(parents=True, exist_ok=True)
                    (b / rel).write_text(text, encoding="utf-8")
                nodeploy.write(b)
                git(b, "add", "-A")
                if not git(b, "status", "--porcelain"):
                    return "nothing new"
                git(b, "-c", "user.name=redflag-bot", "-c", "user.email=redflag-bot@users.noreply.github.com", "commit", "-q", "-m", message)
                git(b, "push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}")
                return "pushed: " + ", ".join(git(b, "show", "--name-only", "--format=", "HEAD").split())
            except subprocess.CalledProcessError as e:
                last = (e.stderr or "").strip().splitlines()[-1:] or [str(e.returncode)]
    raise RuntimeError(f"branch {BRANCH} not pushed after {tries} tries: {re.sub(r'//[^@/]*@', '//', last[0])[:200]}")


def _remote() -> str:
    if os.environ.get("ARCHIVE_REMOTE"):
        return os.environ["ARCHIVE_REMOTE"]
    if os.environ.get("TOKEN") and os.environ.get("GITHUB_REPOSITORY"):
        return f"https://x-access-token:{os.environ['TOKEN']}@github.com/{os.environ['GITHUB_REPOSITORY']}.git"
    raise SystemExit("set ARCHIVE_REMOTE, or TOKEN and GITHUB_REPOSITORY")


def main(argv=None, *, http=None) -> int:
    ap = argparse.ArgumentParser(description="read a short official list between the daily runs, or join a run's archive to the newest one")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("read")
    r.add_argument("--source", required=True)
    m = sub.add_parser("merge")
    m.add_argument("--from", dest="src", required=True)
    a = ap.parse_args(argv)
    cfg = json.loads((Path(__file__).resolve().parents[1] / "config" / "redflag_sources.json").read_text(encoding="utf-8"))
    now = dt.datetime.now(IST)
    runs = {}
    if a.cmd == "read":
        src = next(s for s in cfg["sources"] if s["id"] == a.source)
        items, st = rf_sources.read_source(src, http=http)
        print(f"{a.source}: {st['status']}, {len(items)} items" + (f" ({st['error']})" if st.get("error") else ""))
        if st["status"] != "ok":
            return 1
    else:
        root, items = Path(a.src), []
        for p in sorted(root.glob("*/official_*.json")):
            items += load_day(root, p.parent.name, allowed_sources(cfg))[0]
        runs = {str(p.relative_to(root)): p.read_text(encoding="utf-8") for p in root.glob("*/run_*.json")
                if p.parent.name >= (now - dt.timedelta(days=2)).date().isoformat()}
    try:
        print(push_items(_remote(), items, now, cfg, runs=runs, message=f"red-flag archive {a.cmd} {now.isoformat(timespec='seconds')}",
                         pause_s=float(os.environ.get("ARCHIVE_SLEEP_S", 10))))
    except RuntimeError as e:
        print(f"::warning::{e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
