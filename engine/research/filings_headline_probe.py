"""Filings headline probe (Batch R step R.3 + a GitHub-side recheck for R.1; 10 Dec 2026). Standard library only.

RESEARCH ONLY. Question: after 6 Jan 2027 (no Claude reader), can free sources that a GitHub Actions runner reaches
stand in for the NSE exchange-filing feed? For 5 weekdays the workflow .github/workflows/filings_headline_probe.yml
runs this once a day and keeps one JSON per run on branch `probe-results` (folder filings_headline_probe/):

  (a) Google News search RSS for a small fixed list of queries aimed at filing red-flag events
      (engine/config/filings_headline_probe.json; that config is NOT an allowed daily source). SKIPPED since
      19 Dec 2026 (G255 (a), register D144): news.google.com/robots.txt disallows /rss/search for every bot, so run()
      never fetches it and records google_news_state SKIPPED_FORBIDS with the reason (fail closed, whatever the
      config says); the workflow has no schedule any more (manual start only);
  (b) the six NSE filings RSS URLs of engine/config/nse_filings_feeds.json, re-tried from the runner with the reader's
      own request (expected: blocked; the HTTP status and byte count are recorded as they are).

Each query/feed record: id or name, url, http_status (null = no HTTP answer), bytes, state ok|empty|failed, error,
attempts, item_count (items in the feed) and items [{title, link, source, pub_date}] - headlines and links ONLY,
never the description or any article text; titles cut to max_title_chars (200). A failure is written as a failure;
nothing is guessed. engine/research/filings_headline_compare.py then compares the runs with the reader's real
filings files (branch filings-facts) offline.

  python engine/research/filings_headline_probe.py --check-window      # prints run=true|false (stop date, IST)
  python engine/research/filings_headline_probe.py --out /tmp/p.json   # skips (writes nothing) after stop_after
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
CONFIG = ENGINE / "config" / "filings_headline_probe.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SCHEMA_VERSION = "filings-headline-probe-1.0"
ITEM_FIELDS = ("title", "link", "source", "pub_date")
MAX_ERROR_CHARS = 200
GOOGLE_NEWS_STATE = "SKIPPED_FORBIDS"
GOOGLE_NEWS_SKIP_REASON = ("G255 (a), register D144 (19 Dec 2026): news.google.com/robots.txt disallows /rss/search "
                           "for every bot and Google's terms forbid automated access against robots.txt (verdict "
                           "FORBIDS, probe run 50200208220); the Google News part is never fetched.")


def _now() -> dt.datetime:
    return dt.datetime.now(IST)


def load_config(path=CONFIG) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def window_open(cfg: dict, now: dt.datetime) -> bool:
    """True up to and including the stop_after day (IST); the probe must not run for ever."""
    return now.astimezone(IST).date() <= dt.date.fromisoformat(cfg["stop_after"])


def query_url(cfg: dict, q: str) -> str:
    full = f"{q} {cfg.get('recency', '')}".strip()
    return cfg["google_news_url"].replace("{q}", urllib.parse.quote_plus(full))


def _pub(text: str | None) -> str | None:
    """RFC 822 (Google News) or NSE's '10-Dec-2026 09:05:00' (IST) -> ISO IST; unreadable -> None."""
    if not text:
        return None
    t = " ".join(text.split())
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y"):
        try:
            return dt.datetime.strptime(t, fmt).replace(tzinfo=IST).isoformat(timespec="seconds")
        except ValueError:
            pass
    try:
        d = parsedate_to_datetime(t)
    except (TypeError, ValueError, IndexError):
        return None
    return (d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)).astimezone(IST).isoformat(timespec="seconds")


def _cut(text: str, n: int) -> str:
    t = " ".join((text or "").split())
    return t if len(t) <= n else t[: n - 1] + "…"


def parse_rss(body: bytes, max_items: int, max_title: int) -> tuple[str, str | None, int, list[dict]]:
    """-> (state, note, item_count, items). Only title, link, source name and pubDate are kept."""
    if not body:
        return "failed", "empty body", 0, []
    try:
        root = ET.fromstring(body)
    except ET.ParseError as e:
        return "failed", f"not RSS (XML parse error: {str(e)[:80]})", 0, []
    if root.tag.split("}")[-1].lower() != "rss" or root.find("channel") is None:
        return "failed", f"not RSS (root <{root.tag[:40]}>)", 0, []
    raw = list(root.iter("item"))
    items = [{"title": _cut(it.findtext("title") or "", max_title),
              "link": (it.findtext("link") or "").strip(),
              "source": " ".join((it.findtext("source") or "").split())[:80],
              "pub_date": _pub(it.findtext("pubDate"))} for it in raw[:max_items]]
    return ("ok" if raw else "empty"), None, len(raw), items


def http_fetch(url: str, ua: str, timeout: float, opener=urllib.request.urlopen):
    """-> (http_status or None, body bytes, error text or None). Never raises."""
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "application/rss+xml, application/xml, */*"})
    try:
        with opener(req, timeout=timeout) as r:
            return getattr(r, "status", 200), r.read(), None
    except urllib.error.HTTPError as e:
        try:
            body = e.read() or b""
        except Exception:  # noqa: BLE001
            body = b""
        return e.code, body, f"HTTPError: {e.code} {e.reason}"
    except Exception as e:  # noqa: BLE001 - recorded, never raised
        return None, b"", f"{type(e).__name__}: {e}"


def probe_one(url: str, ua: str, cfg: dict, fetch=None, sleep=time.sleep, max_items: int | None = None) -> dict:
    fetch = fetch or http_fetch
    retries = int(cfg.get("retries", 1))
    attempts = 0
    while True:
        attempts += 1
        code, body, err = fetch(url, ua, cfg.get("timeout_s", 30))
        retryable = code is None or code == 429 or (code is not None and code >= 500)
        if not retryable or attempts > retries:
            break
        sleep(cfg.get("retry_sleep_s", 5))
    rec = {"url": url, "http_status": code, "bytes": len(body or b""), "attempts": attempts, "state": "failed",
           "error": (err or "")[:MAX_ERROR_CHARS] or None, "item_count": 0, "items": []}
    if code != 200:
        if not rec["error"]:
            rec["error"] = f"HTTP {code}"
        return rec
    state, note, n, items = parse_rss(body, max_items or int(cfg.get("max_items_per_query", 100)),
                                      int(cfg.get("max_title_chars", 200)))
    rec.update(state=state, item_count=n, items=items, error=(note[:MAX_ERROR_CHARS] if note else None))
    return rec


def run(cfg: dict, nse: dict, fetch=None, sleep=time.sleep, now: dt.datetime | None = None) -> dict:
    now = (now or _now()).astimezone(IST)
    pause = cfg.get("pause_between_requests_s", 1)
    out = {"schema_version": SCHEMA_VERSION, "kind": "filings_headline_probe", "research_only": True,
           "note": "Research probe (Batch R.3). Headlines and links only; no article text. Not a daily source.",
           "run_time_ist": now.isoformat(timespec="seconds"), "date_ist": now.date().isoformat(),
           "config": "engine/config/filings_headline_probe.json", "google_news": [], "nse_feeds": [],
           # G255 (a): the Google News queries are never sent (robots.txt FORBIDS); recorded, not silently empty
           "google_news_state": GOOGLE_NEWS_STATE, "google_news_skip_reason": GOOGLE_NEWS_SKIP_REASON}
    for f in nse["feeds"]:
        rec = probe_one(f["url"], nse["user_agent"], cfg, fetch, sleep,
                        max_items=int(cfg.get("max_items_per_nse_feed", 300)))
        for it in rec["items"]:
            it["source"] = it["source"] or ""
        out["nse_feeds"].append({"name": f["name"], **rec})
        sleep(pause)
    s = {}
    for key, rows in (("google_news", out["google_news"]), ("nse_feeds", out["nse_feeds"])):
        for st in ("ok", "failed", "empty"):
            s[f"{key}_{st}"] = sum(1 for r in rows if r["state"] == st)
        if key == "google_news":
            s["google_news_items"] = sum(len(r["items"]) for r in rows)
    s["google_news_state"] = GOOGLE_NEWS_STATE
    out["summary"] = {k: s[k] for k in ("google_news_state", "google_news_ok", "google_news_failed", "google_news_empty", "google_news_items",
                                        "nse_feeds_ok", "nse_feeds_failed", "nse_feeds_empty")}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="filings headline probe (research only)")
    ap.add_argument("--out")
    ap.add_argument("--check-window", action="store_true", help="print run=true|false and exit")
    ap.add_argument("--config", default=str(CONFIG))
    a = ap.parse_args(argv)
    cfg = load_config(a.config)
    now = _now()
    if a.check_window:
        print(f"run={'true' if window_open(cfg, now) else 'false'}")
        return 0
    if not a.out:
        ap.error("--out is required")
    if not window_open(cfg, now):
        print(f"SKIP: research probe ended on {cfg['stop_after']} (IST); nothing written")
        return 0
    nse = json.loads((REPO / cfg["nse_feeds_config"]).read_text(encoding="utf-8"))
    res = run(cfg, nse, fetch=lambda u, ua, t: http_fetch(u, ua, t), sleep=time.sleep, now=now)
    Path(a.out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"gnews: {res['google_news_state']} ({res['google_news_skip_reason']})")
    for r in res["google_news"]:
        print(f"gnews {r['id']}: HTTP {r['http_status']} {r['bytes']} bytes {r['state']} items={r['item_count']}"
              + (f" ({r['error']})" if r["error"] else ""))
    for r in res["nse_feeds"]:
        print(f"nse {r['name']}: HTTP {r['http_status']} {r['bytes']} bytes {r['state']} items={r['item_count']}"
              + (f" ({r['error']})" if r["error"] else ""))
    print(f"summary {json.dumps(res['summary'])} -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
