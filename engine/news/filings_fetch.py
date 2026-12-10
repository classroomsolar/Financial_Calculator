"""Fetch the six NSE filings RSS feeds for the reader task's filings step (plan v2 Step 0 / batch R, 10 Dec 2026).

Why: the web-fetch agent could not read NSE's feeds on 10 Dec 2026, so every feed failed. The reader now runs in
the cloud environment "MarketMind reader (NSE)", which reaches nsearchives.nseindia.com directly. This tool
downloads each feed once (stdlib urllib, no browser impersonation), keeps the items inside the window and marks
the ones whose title or description contains a red-flag word. It DECIDES NOTHING: the filings sub-agent still
picks the red flags, confirms each symbol and writes /tmp/filings_in_<D>.json for filings_mode check/publish.

  python engine/news/filings_fetch.py --date D --since "YYYY-MM-DDTHH:MM+05:30" --out /tmp/filings_raw_D.json

Output (kept under /tmp, never committed; filing text is never published):
  {"date", "since", "fetched_at_ist", "feeds": {name: "ok"|"failed"|"empty"},
   "feed_notes": {name: reason}, "items": [{feed, title, link, published_ist, description, flag_words[]}]}
"ok" = fetched and at least one item in the window; "empty" = fetched, nothing in the window; "failed" = HTTP
error, timeout, not RSS, or the newest item is older than the window start (stale feed).
NSE-only (AD10). Config: engine/config/nse_filings_feeds.json. Not used by CI or the daily job (NSE blocks
GitHub).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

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
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y"):
        try:
            return dt.datetime.strptime(t, fmt).replace(tzinfo=IST)
        except ValueError:
            pass
    try:
        d = parsedate_to_datetime(t)
        return (d if d.tzinfo else d.replace(tzinfo=IST)).astimezone(IST)
    except (TypeError, ValueError, IndexError):
        return None


def flag_words(text: str) -> list[str]:
    low = text.lower()
    return sorted({w for w in FLAG_WORDS if re.search(r"\b" + re.escape(w) + r"\b", low)})


def parse_feed(name: str, body: bytes, since: dt.datetime, max_items: int) -> tuple[str, str | None, list[dict]]:
    """-> (state, note, items in window). Tolerates NSE's loose XML (falls back to a regex item scan)."""
    raw = []
    try:
        root = ET.fromstring(body)
        if root.tag.split("}")[-1].lower() not in ("rss", "rdf", "feed") or root.find(".//channel") is None:
            return "failed", f"not RSS (root <{root.tag}>, e.g. an Access Denied page)", []
        for it in root.iter("item"):
            raw.append({k: (it.findtext(k) or "").strip() for k in ("title", "link", "pubDate", "description")})
    except ET.ParseError:
        text = body.decode("utf-8", "replace")
        if "<item" not in text:
            return "failed", "not RSS (no <item>)", []
        for blk in re.findall(r"<item>(.*?)</item>", text, flags=re.S | re.I):
            g = lambda tag: (re.search(rf"<{tag}>(.*?)</{tag}>", blk, re.S | re.I) or [None, ""])[1]  # noqa: E731
            raw.append({k: re.sub(r"<!\[CDATA\[|\]\]>", "", g(k)).strip()
                        for k in ("title", "link", "pubDate", "description")})
    raw = raw[:max_items]
    dated = [(parse_pubdate(r["pubDate"]), r) for r in raw]
    stamps = [d for d, _ in dated if d]
    if raw and not stamps:
        return "failed", "no readable pubDate in any item", []
    if stamps and max(stamps) < since:
        return "failed", f"stale: newest item {max(stamps).isoformat(timespec='minutes')} is before the window", []
    items = []
    for d, r in dated:
        if d is None or d < since:
            continue
        desc = " ".join(r["description"].split())[:300]
        items.append({"feed": name, "title": " ".join(r["title"].split())[:300], "link": r["link"],
                      "published_ist": d.isoformat(timespec="seconds"), "description": desc,
                      "flag_words": flag_words(r["title"] + " " + desc)})
    return ("ok" if items else "empty"), None, items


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


def run(date: str, since: dt.datetime, cfg: dict, opener=urllib.request.urlopen, sleep=time.sleep) -> dict:
    out = {"date": date, "since": since.isoformat(timespec="minutes"),
           "fetched_at_ist": dt.datetime.now(IST).isoformat(timespec="seconds"),
           "feeds": {}, "feed_notes": {}, "items": []}
    for f in cfg["feeds"]:
        try:
            body = fetch(f["url"], cfg, opener, sleep)
        except Exception as e:  # noqa: BLE001
            out["feeds"][f["name"]] = "failed"
            out["feed_notes"][f["name"]] = f"fetch failed: {type(e).__name__}: {str(e)[:120]}"
            continue
        state, note, items = parse_feed(f["name"], body, since, int(cfg.get("max_items_per_feed", 2000)))
        out["feeds"][f["name"]] = state
        if note:
            out["feed_notes"][f["name"]] = note
        out["items"].extend(items)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="fetch the NSE filings RSS feeds (reader task only)")
    ap.add_argument("--date", required=True)
    ap.add_argument("--since", required=True, help='window start, e.g. "2026-12-10T15:30+05:30"')
    ap.add_argument("--out", required=True)
    ap.add_argument("--config", default=str(CONFIG))
    a = ap.parse_args(argv)
    since = dt.datetime.fromisoformat(a.since)
    if since.tzinfo is None:
        since = since.replace(tzinfo=IST)
    res = run(a.date, since, load_config(a.config))
    Path(a.out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    flagged = sum(1 for i in res["items"] if i["flag_words"])
    print("fetch: " + ", ".join(f"{k}={v}" for k, v in res["feeds"].items()))
    for k, v in res["feed_notes"].items():
        print(f"fetch: note {k}: {v}")
    print(f"fetch: {len(res['items'])} item(s) in the window, {flagged} with a red-flag word -> {a.out}")
    return 0 if any(v != "failed" for v in res["feeds"].values()) else 2


if __name__ == "__main__":
    sys.exit(main())
