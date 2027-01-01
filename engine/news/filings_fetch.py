"""Fetch the six NSE filings RSS feeds for the reader task's filings step (plan v2 Step 0 / batch R, 10 Dec 2026;
feed states rewritten in plan item NF-1, 16 Dec 2026: gaps G006, G119, G120, G121, G138).

Why: the web-fetch agent could not read NSE's feeds on 10 Dec 2026. The reader now runs in the cloud environment
"MarketMind reader (NSE)", which reaches nsearchives.nseindia.com directly. This tool downloads each feed once
(stdlib urllib, no browser impersonation), keeps the items inside the window and marks the ones whose title or
description contains a red-flag word. It DECIDES NOTHING: the filings sub-agent still picks the red flags, confirms
each symbol and writes /tmp/filings_in_<D>.json for filings_mode check/publish.

  python engine/news/filings_fetch.py --date D --since "YYYY-MM-DDTHH:MM+05:30" --out /tmp/filings_raw_D.json
                                      [--prev /tmp/filings_raw_<earlier>.json]

Output (kept under /tmp, never committed; filing text is never published):
  {"date", "since", "fetched_at_ist", "feeds": {name: STATE}, "feed_notes": {name: reason},
   "items": [{id, feed, title, link, link_kind, published_ist, date_kind, description, flag_words[],
              new_by?, merged_from?}],
   "seen": {name: [id, ...]}, "truncated": [names], "merged_from_prev": n, "duplicates": {name: n}, "prev_note"?}
Identical raw items (same id) inside one feed are listed once; the copies dropped are counted in "duplicates" and
in the feed's note ("duplicates dropped: N", AR-N44).
Feed STATE (G006; only "failed" is a fault, so only it makes the published file PARTIAL):
  ok            at least one item in the window
  quiet         a valid feed with 0 items, or every item older than the window (note: the newest time)
  undated       a valid feed whose items carry no pubDate (Reason For Encumbrance): new items are found with the
                seen-set of the previous fetch (--prev) and dated by the fetch time (date_kind "fetched", G120)
  stale_source  on a weekday the newest item is more than 7 days old (the Financial Results feed served the same
                3 items of 3 Nov 2026 on 11, 12 and 15 Dec 2026, G121): results flags come from Announcements
  failed        HTTP error or timeout, a body that is not RSS, or an RSS body cut before its end (15 Dec 2026:
                the Announcements XML stopped at column 287,706); the complete items of a cut body are still listed
A feed with more items than max_items_per_feed (2,000) is cut to the cap with the note "truncated N>2000" (G138).
link_kind (G120): "filing" = the filing's own file on an NSE archive host; "feed" = no own link (the feed URL is
cited) or an NSE listing page. A "feed" link or a "fetched" date can only give a SUSPECTED flag (rules.py).
--prev (G119): the raw output of an earlier fetch (the evening run). Its seen-set marks the undated items already
known, and its items still inside the window are merged back (NSE's Announcements feed keeps only the current day's
items, 12 Dec 2026: all 179 from 00:03), so a filing made after the close is not lost. Each item is listed once.
NSE-only (AD10). Config: engine/config/nse_filings_feeds.json. A GitHub runner got HTTP 200 on all six feeds on
11 and 12 Dec 2026; since plan item RU-2 (Jay's choice #1 (a), D82) the runner runs this tool too, through
engine/news/filings_build.py (about 21:30 and 23:45 IST, and the morning fetch; facts built by code).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlparse

ENGINE = Path(__file__).resolve().parents[1]
CONFIG = ENGINE / "config" / "nse_filings_feeds.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
# The red-flag words of the reader prompt's step 7 (india-745-morning-digest rules); a hit is a CANDIDATE only.
FLAG_WORDS = ("fraud", "sebi", "order", "auditor", "resignation", "resign", "qualified", "qualification",
              "default", "downgrade", "pledge", "encumbrance", "promoter", "insolvency", "nclt", "ibc",
              "shutdown", "closure", "guidance", "forensic", "investigation", "penalty", "show cause",
              "suspension", "lock-out", "lockout", "strike", "delay in payment", "cirp")


def load_config(path=CONFIG) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def parse_pubdate(text: str | None) -> dt.datetime | None:
    """NSE prints '20-Feb-2026 17:01:35' (IST, no zone); also accept RFC 822 dates."""
    if not text:
        return None
    t = " ".join(text.split())
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y", "%d-%b-%Y %I:%M:%S %p", "%d %b %Y %I:%M:%S %p"):
        try:
            return dt.datetime.strptime(t, fmt).replace(tzinfo=IST)
        except ValueError:
            pass
    if re.search(r"\d\s*[AP]\.?M\b", t, re.I):
        return None                    # audit 1 (R3): Python's reader drops "PM" without a word: no time is better than 12 hours off
    try:
        d = parsedate_to_datetime(t)
        return (d if d.tzinfo else d.replace(tzinfo=IST)).astimezone(IST)
    except (TypeError, ValueError, IndexError):
        return None


def flag_words(text: str) -> list[str]:
    low = text.lower()
    return sorted({w for w in FLAG_WORDS if re.search(r"\b" + re.escape(w) + r"\b", low)})


STALE_SOURCE_DAYS = 7          # G121: newest item older than this on a weekday = stale_source (frozen feed)
SEEN_CAP = 5000                # ids kept per feed in the seen-set (newest fetch first)
DESC_MAX = 4000                # characters of a description kept for the builder (/tmp only; was 300, which cut "denies")
NOTE_CAP = 300                 # = redflags.filings.MAX_NOTE_CHARS (the published feed_notes limit)
# NSE hosts that serve the filing files themselves (G120); a link elsewhere on an NSE host is a listing page.
ARCHIVE_HOSTS = {"nsearchives.nseindia.com", "nsearchives.nseindia.in", "archives.nseindia.com"}
NSE_HOSTS = ARCHIVE_HOSTS | {"www.nseindia.com", "nseindia.com", "www.nseindia.in"}
_FIELDS = ("title", "link", "pubDate", "description")


def item_id(feed: str, r: dict) -> str:
    """Seen-set key of one raw feed item: hash of feed + title + description + link (whitespace folded)."""
    key = "\x1f".join([feed] + [" ".join((r.get(k) or "").split()) for k in ("title", "description", "link")])
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def link_kind(link: str) -> str:
    """'filing' = a file on an NSE archive host (not the RSS feed itself); 'feed' = anything else (G120)."""
    u = urlparse(link or "")
    host = (u.hostname or "").lower()
    if u.scheme == "https" and host in ARCHIVE_HOSTS and not re.sub(r"/+", "/", u.path.lower()).startswith("/content/rss/"):
        return "filing"
    return "feed"


_XML_REF = re.compile(r"&(?:(amp|lt|gt|quot|apos)|#(\d{1,7})|#x([0-9A-Fa-f]{1,6}));")
_XML_NAMES = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'"}


def _xml_text(s: str) -> str:
    """AS-36: the text of one scanned element as the strict parser gives it: XML's own references decoded once, CDATA
    as written. Anything XML does not know (a bare &, &nbsp;, a forbidden character) stays (html.unescape would turn
    the &copy=1 of a link into a copyright sign)."""
    def ref(m):
        if m[1]:
            return _XML_NAMES[m[1]]
        n = int(m[2]) if m[2] else int(m[3], 16)
        ok = n in (9, 10, 13) or 0x20 <= n <= 0xD7FF or 0xE000 <= n <= 0xFFFD or 0x10000 <= n <= 0x10FFFF
        return chr(n) if ok else m[0]
    return "".join(p[9:-3] if p.startswith("<![CDATA[") and p.endswith("]]>") else
                   _XML_REF.sub(ref, re.sub(r"<!\[CDATA\[|\]\]>", "", p))
                   for p in re.split(r"(<!\[CDATA\[.*?\]\]>)", s, flags=re.S)).strip()


def _scan(body: bytes) -> tuple[list[dict] | None, str | None, bool]:
    """-> (raw items | None when not RSS, note, cut). Tolerates NSE's loose XML with a regex item scan."""
    try:
        root = ET.fromstring(body)
    except ET.ParseError as e:
        text = body.decode("utf-8", "replace")
        if "<item" not in text.lower():
            return None, f"not RSS (no <item>; XML error {str(e)[:60]})", False
        raw = []
        for blk in re.findall(r"<item(?:\s[^>]*)?>(.*?)</item>", text, flags=re.S | re.I):
            g = lambda tag: (re.search(rf"<{tag}>(.*?)</{tag}>", blk, re.S | re.I) or [None, ""])[1]  # noqa: E731
            raw.append({k: _xml_text(g(k)) for k in _FIELDS})
        if not re.search(r"</rss>\s*$", text, flags=re.I):
            return raw, (f"body cut before its end ({len(body):,} bytes, XML error {str(e)[:60]}): "
                         f"{len(raw)} complete item(s) read by item scan, the rest unread"), True
        return raw, f"loose XML ({str(e)[:60]}): read by item scan", False
    if root.tag.startswith("{"):           # audit 1 (R3): a default namespace on <rss> changes no name
        ns = root.tag.split("}")[0] + "}"
        for el in root.iter():
            if isinstance(el.tag, str) and el.tag.startswith(ns):
                el.tag = el.tag[len(ns):]
    if root.tag.split("}")[-1].lower() not in ("rss", "rdf", "feed") or root.find(".//channel") is None:
        return None, f"not RSS (root <{root.tag}>, e.g. an Access Denied page)", False
    return [{k: (it.findtext(k) or "").strip() for k in _FIELDS} for it in root.iter("item")], None, False


def parse_feed(name: str, body: bytes, since: dt.datetime, max_items: int, *, date: str | None = None,
               fetched_at: dt.datetime | None = None, seen: set | None = None,
               feed_url: str = "", counts: dict | None = None) -> tuple[str, str | None, list[dict], list[str]]:
    """-> (state, note, items in the window, ids of every distinct raw item read). States: see the module docstring.
    seen = ids already known from the previous fetch (None = no previous fetch: every undated item counts as new,
    and the note says so). counts (optional dict) gets {"duplicates": N}: identical raw items (same id) dropped."""
    raw, scan_note, cut = _scan(body)
    if raw is None:
        return "failed", scan_note, [], []
    notes = [scan_note] if scan_note else []
    # AR-N44 (Check 2, D108 (8), D98 (4)): NSE can serve the same item more than once in one feed (Reason For
    # Encumbrance: 20 items, 6 distinct ids). Keep the first of each id, so every count below is of distinct items.
    keep, dropped = {}, 0
    for r in raw:
        i = item_id(name, r)
        if i in keep:
            dropped += 1
        else:
            keep[i] = r
    if dropped:
        raw = list(keep.values())
        notes.append(f"duplicates dropped: {dropped}")
    if counts is not None:
        counts["duplicates"] = dropped
    if len(raw) > max_items:                                     # G138: cut, never silently
        notes.append(f"truncated {len(raw)}>{max_items}: only the first {max_items} items read")
        raw = raw[:max_items]
    fetched_at = (fetched_at or dt.datetime.now(IST)).astimezone(IST)
    ids = [item_id(name, r) for r in raw]
    dated = [(parse_pubdate(r["pubDate"]), r, i) for r, i in zip(raw, ids)]
    stamps = [d for d, _, _ in dated if d]
    items, undated_new, undated_all = [], 0, 0
    for d, r, i in dated:
        if d is None:
            undated_all += 1
            if seen is not None and i in seen:
                continue
            undated_new += 1
            pub, dkind = fetched_at, "fetched"
        elif d < since:
            continue
        else:
            pub, dkind = d, "published"
        desc = " ".join(r["description"].split())[:DESC_MAX]
        lk = link_kind(r["link"])
        u = urlparse(r["link"])
        on_nse = u.scheme == "https" and (u.hostname or "").lower() in NSE_HOSTS
        item = {"id": i, "feed": name, "title": " ".join(r["title"].split())[:300],
                "link": r["link"] if on_nse else feed_url,          # no usable own link: cite the feed (G120)
                "link_kind": lk, "published_ist": pub.isoformat(timespec="seconds"), "date_kind": dkind,
                "description": desc, "flag_words": flag_words(r["title"] + " " + desc)}
        if dkind == "fetched":
            item["new_by"] = "seen_set" if seen is not None else "no_previous_fetch"
        items.append(item)
    if undated_all:
        notes.append(f"{undated_all} item(s) without pubDate: " +
                     (f"{undated_new} new by the seen-set, dated by the fetch time" if seen is not None else
                      f"no previous fetch (--prev), so all {undated_new} treated as new, dated by the fetch time"))
    weekday = dt.date.fromisoformat(date).weekday() < 5 if date else True
    newest = max(stamps) if stamps else None
    if cut:
        state = "failed"
    elif newest and weekday and (fetched_at.date() - newest.date()).days > STALE_SOURCE_DAYS:
        state = "stale_source"
        notes.append(f"newest item {newest.isoformat(timespec='minutes')} is more than {STALE_SOURCE_DAYS} days old "
                     "(frozen feed); results flags come from the Announcements feed")
    elif not stamps and raw:
        state = "undated"
    elif items:
        state = "ok"
    elif not raw:
        state = "quiet"
        notes.append("0 items in the feed")
    else:
        state = "quiet"
        notes.append(f"newest item {newest.isoformat(timespec='minutes')} is before the window")
    note = "; ".join(notes) or None
    if note and len(note) > NOTE_CAP:                            # filings.check_feed_notes takes 300 characters
        note = note[:NOTE_CAP - 3] + "..."
    return state, note, items, ids


def fetch(url: str, cfg: dict, opener=urllib.request.urlopen, sleep=time.sleep) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": cfg["user_agent"], "Accept": "application/rss+xml, */*"})
    last = None
    for i in range(int(cfg.get("retries", 1)) + 1):
        try:
            with opener(req, timeout=cfg.get("timeout_s", 30)) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001 - reported per feed
            last = e
            if i < int(cfg.get("retries", 1)):
                sleep(cfg.get("retry_sleep_s", 5))
    raise last


def run(date: str, since: dt.datetime, cfg: dict, opener=urllib.request.urlopen, sleep=time.sleep, *,
        prev: dict | None = None, now: dt.datetime | None = None) -> dict:
    """Fetch every feed. prev = the raw output of an earlier fetch (G119 seen-set and merge; None = none)."""
    fetched_at = (now or dt.datetime.now(IST)).astimezone(IST)
    out = {"date": date, "since": since.isoformat(timespec="minutes"),
           "fetched_at_ist": fetched_at.isoformat(timespec="seconds"),
           "feeds": {}, "feed_notes": {}, "items": [], "seen": {}, "truncated": [], "merged_from_prev": 0,
           "duplicates": {}}
    prev_seen = (prev or {}).get("seen") if isinstance((prev or {}).get("seen"), dict) else None
    for f in cfg["feeds"]:
        name = f["name"]
        known = list((prev_seen or {}).get(name) or [])
        try:
            body = fetch(f["url"], cfg, opener, sleep)
        except Exception as e:  # noqa: BLE001
            out["feeds"][name] = "failed"
            out["feed_notes"][name] = f"fetch failed: {type(e).__name__}: {str(e)[:120]}"
            out["seen"][name] = known[:SEEN_CAP]                 # keep what the previous fetch knew
            continue
        pc = {}
        state, note, items, ids = parse_feed(name, body, since, int(cfg.get("max_items_per_feed", 2000)),
                                             date=date, fetched_at=fetched_at,
                                             seen=set(known) if prev_seen is not None else None, feed_url=f["url"],
                                             counts=pc)
        out["feeds"][name] = state
        if pc.get("duplicates"):                                     # AR-N44: copies dropped inside this feed
            out["duplicates"][name] = pc["duplicates"]
        if note:
            out["feed_notes"][name] = note
            if note.startswith("truncated") or "; truncated" in note:
                out["truncated"].append(name)
        out["items"].extend(items)
        out["seen"][name] = list(dict.fromkeys(ids + known))[:SEEN_CAP]
    have = {i["id"] for i in out["items"]}
    for it in (prev or {}).get("items") or []:                    # G119: filings NSE has already dropped
        try:
            inside = dt.datetime.fromisoformat(it["published_ist"]) >= since
        except (KeyError, TypeError, ValueError):
            continue
        if inside and it.get("id") and it["id"] not in have:
            out["items"].append({**it, "merged_from": it.get("merged_from") or (prev or {}).get("fetched_at_ist")})
            have.add(it["id"])
            out["merged_from_prev"] += 1
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="fetch the NSE filings RSS feeds (reader task filings step; the runner uses filings_build.py)")
    ap.add_argument("--date", required=True)
    ap.add_argument("--since", required=True, help='window start, e.g. "2026-12-10T15:30+05:30"')
    ap.add_argument("--out", required=True)
    ap.add_argument("--prev", help="raw output of an earlier fetch (seen-set + merge, G119); optional")
    ap.add_argument("--config", default=str(CONFIG))
    a = ap.parse_args(argv)
    since = dt.datetime.fromisoformat(a.since)
    if since.tzinfo is None:
        since = since.replace(tzinfo=IST)
    prev, prev_note = None, None
    if a.prev:
        try:
            prev = json.loads(Path(a.prev).read_text(encoding="utf-8"))
            if not isinstance(prev, dict):
                raise ValueError("not a JSON object")
        except (OSError, ValueError) as e:
            prev, prev_note = None, (f"--prev {a.prev} unreadable ({type(e).__name__}): no seen-set, every undated "
                                     "item treated as new, nothing merged")
    res = run(a.date, since, load_config(a.config), prev=prev)
    if prev_note:
        res["prev_note"] = prev_note
        print("fetch: WARN " + prev_note)
    Path(a.out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    flagged = sum(1 for i in res["items"] if i["flag_words"])
    print("fetch: " + ", ".join(f"{k}={v}" for k, v in res["feeds"].items()))
    for k, v in res["feed_notes"].items():
        warn = res["feeds"].get(k) == "failed" or k in res.get("truncated", [])
        print(f"fetch: {'WARN' if warn else 'note'} {k}: {v}")
    print(f"fetch: {len(res['items'])} item(s) in the window ({res.get('merged_from_prev', 0)} merged from --prev), "
          f"{flagged} with a red-flag word -> {a.out}")
    return 0 if any(v != "failed" for v in res["feeds"].values()) else 2


if __name__ == "__main__":
    sys.exit(main())
