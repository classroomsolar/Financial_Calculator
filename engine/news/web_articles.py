"""Web articles (plan item NR-1, old F1-1; gaps G015, G130, G131; register D51, D93, ST9-1, ST9-3, AD7, D32).

An OPTIONAL last-resort backup to the newspaper readers (D93). For each news site in
`engine/config/web_sources.json` it decides, article by article, whether the body may be read at all:

* ST9-1 site gate (`site_gate`): the site's terms of use, read and dated by Claude, must say ALLOWS. FORBIDS and
  NOT_VERIFIED (terms never read, or not readable) are both TERMS_BLOCKED - fail closed, nothing of the site is
  fetched. Only then robots.txt (urllib.robotparser, our own user agent): disallowed path -> ROBOTS_DISALLOWED;
  no robots.txt read -> NOT_CHECKED (also no body).
* A body that may be read is read once, in memory, and only FACTS are kept (AD7, CLAUDE.md rule 5): url, site,
  the feed title, published time, symbols (the headline resolver), red-flag event types, expert-call hits
  (buy/sell + target number), numbers beside a named company. No article text is ever stored: no field copies
  12 consecutive body words (`engine/news/copycheck.words`). A paywall marker in the page = PAYWALLED (title
  + link only, no bypass); HTTP 401/403 = BLOCKED.
* ST9-3: `scheduled` is true only while at least one site's terms ALLOW bodies; with none, the job does not run
  (`main` exits 0 at once, the workflow has no cron) and titles keep coming from the D32 headline feeds.

A web red flag is SUSPECTED only, like a headline (D32): `red_flags` never gives CONFIRMED.
Status per site: OK / EMPTY / TERMS_BLOCKED / ROBOTS_DISALLOWED / PAYWALLED / BLOCKED / FAILED; the run is
MISSING when every site that was tried failed (exit 0 - never a failed run).
"""
from __future__ import annotations

import argparse
import datetime as dt
import html as html_lib
import json
import re
import sys
import urllib.robotparser
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from news import feeds  # noqa: E402  (parse_rss, parse_pubdate, redflag_type, HeadlineMapper, http_get)
from news.copycheck import words  # noqa: E402

SCHEMA = "web-facts-1.0"
SOURCES = ENGINE / "config" / "web_sources.json"
IST = feeds.IST
TERMS_VERDICTS = ("ALLOWS", "FORBIDS", "NOT_VERIFIED")
GATES = ("BODY_ALLOWED", "ROBOTS_DISALLOWED", "TERMS_BLOCKED", "NOT_CHECKED")
SITE_STATES = ("OK", "EMPTY", "TERMS_BLOCKED", "ROBOTS_DISALLOWED", "PAYWALLED", "BLOCKED", "FAILED")
COPY_RUN = 12            # AD7: never 12 or more consecutive source words in a stored field
MAX_TITLE = 200


class FetchError(Exception):
    """A getter failure; `code` is the HTTP status when there was one."""

    def __init__(self, msg: str, code: int | None = None):
        super().__init__(msg)
        self.code = code


# ------------------------------------------------------------------ config
def load_sources(path=SOURCES) -> dict:
    """web_sources.json -> dict with `body_allowed` derived per site (terms verdict ALLOWS) and `scheduled`
    derived for the whole file (ST9-3). An unknown verdict is treated as NOT_VERIFIED (fail closed)."""
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    for s in cfg["sites"]:
        terms = s.setdefault("terms", {})
        if terms.get("verdict") not in TERMS_VERDICTS:
            terms["verdict"] = "NOT_VERIFIED"
        if terms["verdict"] == "ALLOWS" and not s.get("paywall_markers") and not s.get("no_paywall"):
            terms["verdict"] = "NOT_VERIFIED"       # a body-allowed site must say how its paywall shows (no bypass)
        s["body_allowed"] = terms["verdict"] == "ALLOWS"
    cfg["scheduled"] = any(s["body_allowed"] for s in cfg["sites"])
    return cfg


# ------------------------------------------------------------------ ST9-1 gate
def site_gate(site: dict, robots_txt: str | None, path: str, user_agent: str) -> str:
    """Terms first, then robots.txt. -> BODY_ALLOWED / TERMS_BLOCKED / ROBOTS_DISALLOWED / NOT_CHECKED."""
    if (site.get("terms") or {}).get("verdict") != "ALLOWS":
        return "TERMS_BLOCKED"
    if robots_txt is None:
        return "NOT_CHECKED"
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(robots_txt.splitlines())
    return "BODY_ALLOWED" if rp.can_fetch(user_agent, path) else "ROBOTS_DISALLOWED"


# ------------------------------------------------------------------ window
def window_start(now: dt.datetime, last_success: dt.datetime | None = None) -> dt.datetime:
    """Start of the window: the last successful run; with none, the same time on the previous weekday
    (so a Monday run covers Friday, Saturday and Sunday)."""
    if last_success is not None:
        return last_success
    d = now - dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


# ------------------------------------------------------------------ facts
_SCRIPT = re.compile(r"<(script|style|noscript)\b.*?</\1\s*>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")
_SENT = re.compile(r"(?<=[.!?])\s+")
_NUM = re.compile(r"(?:Rs\.?|INR|₹)\s?[\d,]+(?:\.\d+)?(?:\s?(?:crore|cr|lakh|bn|billion|mn|million))?"
                  r"|[-+]?\d+(?:\.\d+)?\s?(?:%|per cent|percent)", re.I)
_CALL = re.compile(r"\b(buy|sell|accumulate|reduce|add|hold)\b[^.]{0,80}?\btarget(?:\s+price)?\b[^.\d]{0,20}?"
                   r"((?:Rs\.?|₹)?\s?[\d,]+(?:\.\d+)?)", re.I)


def page_text(html: str) -> str:
    """HTML -> plain text, in memory only (never stored)."""
    t = _TAG.sub(" ", _SCRIPT.sub(" ", html or ""))
    return re.sub(r"\s+", " ", html_lib.unescape(t)).strip()


def is_paywalled(html: str, markers: list[str]) -> bool:
    low = (html or "").lower()
    return any(m.lower() in low for m in markers or [])


def extract_facts(html: str, url: str, mapper, *, site: str = "", title: str = "", published: str | None = None,
                  paywall_markers: list[str] | None = None) -> dict:
    """One article page -> facts only. The title is the feed's own title (D32); everything else is structured:
    symbols, event types, expert-call hits (action + target number), numbers beside a named company."""
    base = {"url": url, "site": site, "title": feeds.clean_title(title, MAX_TITLE), "published": published}
    if is_paywalled(html, paywall_markers or []):
        return {**base, "status": "PAYWALLED"}
    text = page_text(html)
    symbols: list[str] = []
    events: list[str] = []
    flags: list[dict] = []                     # audit #2 D3: {symbol, type} only when one sentence names both
    numbers: list[dict] = []
    calls: list[dict] = []
    for sent in _SENT.split(text):
        if not sent:
            continue
        sym, _why = mapper.map(sent) if mapper else (None, "")
        typ = feeds.redflag_type(sent, sym)
        if typ and typ not in events:
            events.append(typ)
        if sym and typ and {"symbol": sym, "type": typ} not in flags:
            flags.append({"symbol": sym, "type": typ})
        if sym:
            if sym not in symbols:
                symbols.append(sym)
            for m in _NUM.finditer(sent):
                n = re.sub(r"\s+", " ", m.group(0)).strip()
                if len(numbers) < 20 and {"symbol": sym, "number": n} not in numbers:
                    numbers.append({"symbol": sym, "number": n})
            for m in _CALL.finditer(sent):
                if len(calls) < 10:
                    calls.append({"symbol": sym, "action": m.group(1).upper(), "target": m.group(2).strip()})
    return {**base, "status": "OK", "symbols": symbols, "redflag_types": events, "red_flags": flags, "expert_calls": calls,
            "numbers": numbers}


def copies_body(value: str, body_text: str, run: int = COPY_RUN) -> bool:
    """True when `value` holds `run` or more consecutive words of `body_text` (AD7 copy check)."""
    v = words(value)
    if len(v) < run:
        return False
    grams = {tuple(v[i:i + run]) for i in range(len(v) - run + 1)}
    b = words(body_text)
    return any(tuple(b[i:i + run]) in grams for i in range(len(b) - run + 1))


def red_flags(doc: dict) -> list[dict]:
    """Web facts -> red-flag candidates for the engine: SUSPECTED only (like headlines, D32), never CONFIRMED."""
    out = []
    for site in doc.get("sites", []):
        for it in site.get("items", []):
            if it.get("status") != "OK":
                continue
            for f in it.get("red_flags") or []:
                out.append({"symbol": f["symbol"], "redflag_type": f["type"], "level": "SUSPECTED",
                            "source": f"web:{site['id']}", "url": it["url"], "published": it.get("published")})
    return out


# ------------------------------------------------------------------ run
Getter = Callable[[str], bytes]


def _status_of(e: Exception) -> str:
    return "BLOCKED" if isinstance(e, FetchError) and e.code in (401, 403) else "FAILED"


def run(cfg: dict, *, since: dt.datetime, now: dt.datetime, get: Getter, mapper, feeds_cfg: dict,
        headlines: list[dict] | None = None) -> dict:
    """One pass over every site. Sites whose terms do not ALLOW bodies are never fetched: their items are the
    day's D32 headlines (title + link) marked TERMS_BLOCKED. `get(url) -> bytes` raises FetchError."""
    ua = feeds_cfg.get("user_agent", "")
    feed_by_id = {f["id"]: f for f in feeds_cfg.get("feeds", [])}
    sites_out = []
    for site in cfg["sites"]:
        sid = site["id"]
        rec = {"id": sid, "publisher": site.get("publisher"), "terms_verdict": site["terms"]["verdict"],
               "items": []}
        if site_gate(site, "", "/", ua) == "TERMS_BLOCKED":
            ids = set(site.get("rss_feed_ids", []))
            rec["items"] = [{"title": feeds.clean_title(h.get("title", ""), MAX_TITLE), "url": h.get("link"),
                             "status": "TERMS_BLOCKED"} for h in (headlines or [])
                            if ids & set(h.get("feed_ids") or [h.get("feed_id")])]
            rec["status"] = "TERMS_BLOCKED"
            sites_out.append(rec)
            continue
        try:
            robots = get(site["robots_url"]).decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001 - per-site status, never a failed run
            rec["status"], rec["reason"] = _status_of(e), f"robots.txt: {str(e)[:120]}"
            sites_out.append(rec)
            continue
        entries = []
        for fid in site.get("rss_feed_ids", []):
            f = feed_by_id.get(fid)
            if not f or f.get("route") != "direct":
                continue
            try:
                entries += feeds.parse_rss(get(f["url"]))
            except Exception as e:  # noqa: BLE001
                rec.setdefault("feed_errors", []).append(f"{fid}: {_status_of(e)} {str(e)[:80]}")
        seen = set()
        for raw in entries:
            link, pub = raw.get("link"), feeds.parse_pubdate(raw.get("pubdate", ""))
            if not link or link in seen or pub is None or not (since < pub <= now):
                continue
            seen.add(link)
            base = {"title": feeds.clean_title(raw.get("title", ""), MAX_TITLE), "url": link,
                    "published": pub.isoformat()}
            gate = site_gate(site, robots, urlsplit(link).path or "/", ua)
            if gate != "BODY_ALLOWED":
                rec["items"].append({**base, "status": gate})
                continue
            try:
                page = get(link).decode("utf-8", "replace")
            except Exception as e:  # noqa: BLE001
                rec["items"].append({**base, "status": _status_of(e)})
                continue
            rec["items"].append(extract_facts(page, link, mapper, site=sid, title=base["title"],
                                              published=base["published"],
                                              paywall_markers=site.get("paywall_markers")))
        states = [i["status"] for i in rec["items"]]
        if not states:
            rec["status"] = "FAILED" if rec.get("feed_errors") and not entries else "EMPTY"
        elif "OK" in states:
            rec["status"] = "OK"
        else:
            rec["status"] = max(set(states), key=states.count)
        sites_out.append(rec)
    tried = [s for s in sites_out if s["status"] != "TERMS_BLOCKED"]
    if not tried:
        status = "TITLES_ONLY"
    elif all(s["status"] in ("FAILED", "BLOCKED") for s in tried):
        status = "MISSING"
    else:
        status = "OK"
    return {"schema_version": SCHEMA, "kind": "web_facts", "status": status, "scheduled": cfg.get("scheduled"),
            "window": {"since": since.isoformat(), "until": now.isoformat()}, "sites": sites_out,
            "note": "Facts only (no article text, AD7); web red flags are SUSPECTED only (D32). Bodies are read "
                    "only where the site's terms ALLOW and robots.txt allows the path (ST9-1)."}


def write(doc: dict, out_dir) -> Path:
    """-> <out_dir>/<date>/web_facts_<date>.json (date = the window end, IST)."""
    day = doc["window"]["until"][:10]
    p = Path(out_dir) / day / f"web_facts_{day}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=".data/web-facts")
    ap.add_argument("--last-success", default=None, help="ISO time of the last successful run (window start)")
    ap.add_argument("--check-scheduled", action="store_true", help="print scheduled=true/false and exit 0")
    a = ap.parse_args(argv)
    cfg = load_sources()
    if a.check_scheduled:
        print(f"scheduled={'true' if cfg['scheduled'] else 'false'}")
        return 0
    if not cfg["scheduled"]:
        print("web_articles: NOT_SCHEDULED - no site's terms allow article bodies (ST9-3); titles come from the "
              "D32 headline feeds. Nothing fetched.")
        return 0
    fcfg = feeds.load_config()
    now = dt.datetime.now(IST)
    last = dt.datetime.fromisoformat(a.last_success) if a.last_success else None

    def get(url: str) -> bytes:
        try:
            return feeds.http_get(url, user_agent=fcfg["user_agent"], timeout=fcfg.get("timeout_s", 30),
                                  retries=fcfg.get("retries", 1), sleep_s=fcfg.get("retry_sleep_s", 5))
        except Exception as e:  # noqa: BLE001
            m = re.search(r"HTTP (\d{3})", str(e))
            raise FetchError(str(e), int(m.group(1)) if m else None) from e

    doc = run(cfg, since=window_start(now, last), now=now, get=get, mapper=feeds.HeadlineMapper.from_files(),
              feeds_cfg=fcfg)
    p = write(doc, a.out)
    print(f"web_articles: {doc['status']} -> {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
