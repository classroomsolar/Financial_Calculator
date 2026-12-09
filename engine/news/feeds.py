"""Daily headline RSS feeds (ET, Mint, CNBC-TV18, Moneycontrol, BusinessLine, FT; BS and FE via Google News).

Sir's instruction, 9 Dec 2026: the daily news from these publishers every day, from correct sources, real data
only. The free GitHub runner reads them (probe run 48233071849, 9 Dec 2026: HTTP 200 valid RSS); the feeds and
their proof are in engine/config/news_feeds.json. Business Standard and Financial Express block GitHub (HTTP 403),
so they come only through Google News site search, labelled "BS via Google News" / "FE via Google News".

  python engine/news/feeds.py fetch --out <dir> --date YYYY-MM-DD            # live (GitHub runner)
  python engine/news/feeds.py fetch --out <dir> --date YYYY-MM-DD --fixtures <dir>   # offline: <dir>/<feed id>.xml
        [--now ISO time with offset]  [--config path]  [--universe csv]

Output <out>/news_feeds_<date>.json (schema news-feeds-1.0). Per item it stores ONLY: source (all source tags
after de-duplication), feed id(s), title (the headline as published, max 200 characters), link, published time
in IST, NSE symbol (or null) and red-flag type (or null). Never article text: the RSS description is read only to
find an original article link for Google News items and is then dropped.

Window: from 15:30 IST of the previous NSE trading session (the last session strictly before --date; weekends and
engine/config/nse_holidays.json holidays skipped) until the run time.
De-duplication: engine/news_dedupe.py (same canonical link, or near-identical title inside 36 hours) -> one item
with every source tag.
Symbol: conservative headline mapping against the Nifty 500 symbol master (engine/config/universe/nifty500.csv)
and the sourced aliases (engine/news/aliases.csv): exactly one company found, not on the ambiguity list
(engine/news/ambiguous.csv), no related-party / other-company cue (redflags/company_map.related_party) -> symbol;
anything else -> null. Never guessed.
Red flag: engine/redflags/rules.classify on the headline (same event words and negation as official items).
A headline is a SUSPECTED red flag only (no new buys, check before deciding), never CONFIRMED.
Status per feed: ok | empty (answered, nothing in the window) | failed (error). Every feed failed -> status
MISSING with no items (never fake data). Exit code 0 even then: a failed fetch never fails the engine run.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import email.utils
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))
REPO = ENGINE.parent

from decision import calendar as cal  # noqa: E402
from news.resolver import light_norm, norm  # noqa: E402
from news_dedupe import dedupe  # noqa: E402
from redflags import company_map, rules  # noqa: E402

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SCHEMA = "news-feeds-1.0"
KIND = "news_feeds"
CONFIG = ENGINE / "config" / "news_feeds.json"
HOLIDAYS = ENGINE / "config" / "nse_holidays.json"
UNIVERSE = ENGINE / "config" / "universe" / "nifty500.csv"
ALIASES = ENGINE / "news" / "aliases.csv"
AMBIGUOUS = ENGINE / "news" / "ambiguous.csv"
ROUTES = ("direct", "google_news")
FEED_STATES = ("ok", "empty", "failed")
ITEM_KEYS = ("source", "sources", "feed_id", "feed_ids", "title", "link", "published_ist", "symbol", "redflag_type")
# Rating agencies are the ACTOR in rating headlines ("CRISIL downgrades X"): never mapped as the subject.
ACTOR_SYMBOLS = {"CRISIL", "ICRA", "CARERATING"}
NOTE = ("Headlines and links only, as published by each feed (no article text is stored). Research only; not "
        "investment advice; no orders. A headline can only raise a SUSPECTED red flag (no new buys, check before "
        "deciding), never CONFIRMED.")


class FeedError(Exception):
    pass


# ------------------------------------------------------------------ config + window
def load_config(path=CONFIG) -> dict:
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    ids = set()
    for f in cfg.get("feeds") or []:
        for k in ("id", "publisher", "url", "route", "proven_by"):
            if not f.get(k):
                raise ValueError(f"news_feeds.json feed {f.get('id')!r} lacks {k!r}")
        if f["route"] not in ROUTES:
            raise ValueError(f"news_feeds.json feed {f['id']}: route must be one of {ROUTES}")
        if not f["url"].startswith("https://"):
            raise ValueError(f"news_feeds.json feed {f['id']}: url must be https")
        if f["id"] in ids:
            raise ValueError(f"news_feeds.json: duplicate feed id {f['id']}")
        ids.add(f["id"])
    if not ids:
        raise ValueError("news_feeds.json lists no feeds")
    return cfg


def load_holidays(path=HOLIDAYS) -> dict:
    import build_latest   # local import: heavy module, only needed for the holiday file
    return build_latest.load_holidays(path)


def window(date: dt.date, now: dt.datetime, holidays: dict, close: str = "15:30") -> dict:
    """From the close of the last NSE session strictly before `date` until min(now, end of `date`), in IST."""
    d = date - dt.timedelta(days=1)
    while not cal.is_session(d, holidays):
        d -= dt.timedelta(days=1)
    hh, mm = (int(x) for x in close.split(":"))
    start = dt.datetime.combine(d, dt.time(hh, mm), IST)
    end = min(now.astimezone(IST), dt.datetime.combine(date, dt.time(23, 59, 59), IST))
    return {"from_ist": start.isoformat(timespec="seconds"), "to_ist": end.isoformat(timespec="seconds"),
            "previous_session": d.isoformat(), "rule": f"from {close} IST of the previous NSE session until the run time"}


# ------------------------------------------------------------------ fetch
def http_get(url: str, *, user_agent: str, timeout: float, retries: int = 1, sleep_s: float = 5,
             opener=None, sleep=time.sleep) -> bytes:
    """GET -> raw bytes (the XML declaration names the encoding). One retry for network errors, 429 and 5xx;
    any other 4xx (e.g. 403 blocked) fails at once. Raises FeedError."""
    open_ = opener or urllib.request.urlopen
    last = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "application/rss+xml, "
                                                   "application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5"})
        try:
            with open_(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if e.code != 429 and e.code < 500:
                raise FeedError(last) from e
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            last = f"{type(e).__name__}: {str(e)[:120]}"
        if attempt < retries:
            sleep(sleep_s)
    raise FeedError(f"failed after {retries + 1} attempts ({last})")


# ------------------------------------------------------------------ parse
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")
_HREF = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _child(el, name):
    for c in el:
        if _local(c.tag) == name:
            return c
    return None


def _text(el) -> str:
    return "".join(el.itertext()) if el is not None else ""


def clean_title(raw: str, max_chars: int = 200) -> str:
    t = html.unescape(_TAG.sub(" ", html.unescape(raw or "")))
    t = _WS.sub(" ", t).strip()
    if len(t) > max_chars:
        t = t[:max_chars - 1].rstrip() + "…"
    return t


def parse_rss(data: bytes) -> list[dict]:
    """RSS 2.0 bytes -> [{"title", "link", "pubdate", "source_url", "source_name", "description"}].
    xml.etree reads the encoding from the XML declaration (Moneycontrol: ISO-8859-1). Raises FeedError when the
    body is not RSS (e.g. an HTML block page)."""
    body = data.lstrip(b"\xef\xbb\xbf \t\r\n") if isinstance(data, bytes) else data
    try:
        root = ET.fromstring(body)
    except ET.ParseError as e:
        start = body[:60] if isinstance(body, (bytes, str)) else b""
        raise FeedError(f"not XML ({e}); starts {start!r}") from e
    if _local(root.tag) != "rss":
        raise FeedError(f"not RSS 2.0 (root <{_local(root.tag)}>)")
    channel = _child(root, "channel")
    if channel is None:
        raise FeedError("RSS without <channel>")
    out = []
    for it in channel:
        if _local(it.tag) != "item":
            continue
        src = _child(it, "source")
        out.append({"title": _text(_child(it, "title")), "link": _text(_child(it, "link")).strip(),
                    "pubdate": _text(_child(it, "pubDate")).strip(),
                    "source_url": (src.get("url") if src is not None else None),
                    "source_name": _text(src).strip() if src is not None else None,
                    "description": _text(_child(it, "description"))})
    return out


def parse_pubdate(s: str) -> dt.datetime | None:
    """RFC 822 (or ISO 8601) date -> aware datetime in IST. A zone written 'IST' is +05:30; a date with no zone
    at all is read as UTC (RFC 822 default). Unreadable -> None (the item is dropped and counted)."""
    s = (s or "").strip()
    if not s:
        return None
    ist_named = bool(re.search(r"\bIST\b", s))
    try:
        t = email.utils.parsedate_to_datetime(re.sub(r"\bIST\b", "+0530", s))
    except (TypeError, ValueError, IndexError):
        t = None
    if t is None:
        try:
            t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=IST if ist_named else dt.timezone.utc)
    return t.astimezone(IST)


def _host(url: str) -> str:
    return (urllib.parse.urlsplit(url or "").hostname or "").lower()


def _on_site(url: str, site: str) -> bool:
    h = _host(url)
    return h == site or h.endswith("." + site)


def google_news_item(raw: dict, site: str) -> tuple[str | None, str | None, str]:
    """Google News item -> (title without the ' - Publisher' suffix, link, reason when dropped).
    The link is the original article when the item carries one on `site` (in <link> or the description's
    anchor), else the Google News link."""
    if raw.get("source_url") and not _on_site(raw["source_url"], site):
        return None, None, f"off-site source {_host(raw['source_url'])}"
    title = raw.get("title") or ""
    name = (raw.get("source_name") or "").strip()
    if name and title.rstrip().endswith(" - " + name):
        title = title.rstrip()[: -len(" - " + name)]
    else:
        title = re.sub(r"\s+-\s+[^-]{2,60}$", "", title.rstrip())
    link = raw.get("link") or ""
    if not _on_site(link, site):
        for href in _HREF.findall(html.unescape(raw.get("description") or "")):
            if _on_site(href, site):
                link = href
                break
    return title, link, ""


# ------------------------------------------------------------------ symbol mapping
_TOKEN = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z]+)*|&")


def _tok_forms(tok: str) -> set[str]:
    """Normalised forms of one headline token (same rules as news.resolver.norm, word by word)."""
    t = tok.lower().replace("’", "'")
    if t == "&":
        return {"and"}
    forms = {t.replace("'", "")}
    if t.endswith("'s"):
        forms.add(t[:-2].replace("'", ""))       # possessive: "Infosys's" -> infosys; "Reddy's" -> reddys too
    forms = {{"company": "co", "corporation": "corp"}.get(f, f) for f in forms}
    return forms


class HeadlineMapper:
    """Headline -> one NSE symbol or None. Conservative: a wrong symbol could block buys of the wrong stock."""

    def __init__(self, master_rows: list[dict] | None, alias_rows: list[dict], ambiguous_rows: list[dict]):
        self.symbols = set()
        names: dict[tuple, set] = {}
        for r in master_rows or []:
            sym = (r.get("symbol") or "").strip().upper()
            n = norm(r.get("company_name") or "")
            if sym and n:
                self.symbols.add(sym)
                names.setdefault(tuple(n.split()), set()).add(sym)
        for r in alias_rows:
            if not r.get("source") or "bare first word" in (r.get("note") or ""):
                continue                             # bare words are only for exact printed text (aliases.csv)
            sym, n = (r.get("symbol") or "").strip().upper(), norm(r.get("alias") or "")
            if sym and n:
                names.setdefault(tuple(n.split()), set()).add(sym)
        self.ambiguous = {tuple(norm(r.get("text") or "").split()) for r in ambiguous_rows if r.get("text")}
        self.ambiguous |= {tuple(light_norm(r.get("text") or "").split()) for r in ambiguous_rows if r.get("text")}
        self.names = sorted(names.items(), key=lambda kv: -len(kv[0]))     # longest first
        self.available = master_rows is not None

    @classmethod
    def from_files(cls, universe=UNIVERSE, aliases=ALIASES, ambiguous=AMBIGUOUS) -> "HeadlineMapper":
        def rows(p, enc="utf-8"):
            with Path(p).open(newline="", encoding=enc) as fh:
                return [{(k or "").strip().lower(): (v or "") for k, v in r.items()} for r in csv.DictReader(fh)]
        master = rows(universe, "utf-8-sig") if universe and Path(universe).exists() else None
        return cls(master, rows(aliases), rows(ambiguous))

    def map(self, title: str) -> tuple[str | None, str]:
        """-> (symbol or None, how)."""
        toks = list(_TOKEN.finditer(title or ""))
        forms = [_tok_forms(t.group()) for t in toks]
        taken, matches, why_not = [], [], []
        for words, syms in self.names:
            n = len(words)
            for i in range(len(toks) - n + 1):
                if any(a < i + n and i < b for a, b in taken):
                    continue
                if not all(words[j] in forms[i + j] for j in range(n)):
                    continue
                orig = toks[i].group()
                if n == 1 and not (orig[:1].isupper() and (len(orig) > 4 or orig.isupper())):
                    continue                         # one-word names: capitalised; short ones only in CAPITALS
                taken.append((i, i + n))
                if words in self.ambiguous:
                    why_not.append(f"AMBIGUOUS: {' '.join(words)}")
                    continue
                if len(syms) != 1:
                    why_not.append(f"name matches {len(syms)} symbols")
                    continue
                sym = next(iter(syms))
                if sym in ACTOR_SYMBOLS:
                    continue
                matches.append({"symbol": sym, "name": " ".join(words), "start": toks[i].start(),
                                "end": toks[i + n - 1].end()})
        found = sorted({m["symbol"] for m in matches})
        if why_not:
            return None, why_not[0]
        if len(found) != 1:
            return None, "no company in headline" if not found else f"{len(found)} companies in headline"
        rel = company_map.related_party(title, matches)
        if rel:
            return None, rel
        return found[0], "name in headline"


# ------------------------------------------------------------------ red flags
def redflag_type(title: str) -> str | None:
    """First adverse event type in the headline that is not negated (redflags/rules.py event words and negation).
    Trading by others "in the scrip of" a company and market operations are not company red flags."""
    if re.search(rules.SCRIP_OF, title or "", re.IGNORECASE):
        return None
    for pat, _why in rules.SKIP_TITLES:
        if re.search(pat, title or "", re.IGNORECASE):
            return None
    found = rules.classify(title or "")
    for typ in rules.KEYWORDS:              # fixed order, so the result never depends on dict order
        f = found.get(typ)
        if f and not f["negated"]:
            return typ
    return None


# ------------------------------------------------------------------ run
def items_from_feed(feed: dict, data: bytes, win: dict, mapper: HeadlineMapper, cfg: dict) -> tuple[list, dict]:
    """One feed's bytes -> (items in the window, counts). Raises FeedError for a body that is not RSS."""
    raw = parse_rss(data)
    lo, hi = dt.datetime.fromisoformat(win["from_ist"]), dt.datetime.fromisoformat(win["to_ist"])
    counts = {"parsed": len(raw), "in_window": 0, "no_date": 0, "outside_window": 0, "no_link": 0, "dropped": 0}
    out = []
    for r in raw[: int(cfg.get("max_items_per_feed", 200))]:
        if feed["route"] == "google_news":
            title, link, why = google_news_item(r, feed.get("site") or "")
            if why:
                counts["dropped"] += 1
                continue
        else:
            title, link = r["title"], r["link"]
        title = clean_title(title, int(cfg.get("max_title_chars", 200)))
        link = (link or "").strip()
        if not title or not link.startswith(("https://", "http://")):
            counts["no_link"] += 1
            continue
        t = parse_pubdate(r["pubdate"])
        if t is None:
            counts["no_date"] += 1
            continue
        if not (lo <= t <= hi):
            counts["outside_window"] += 1
            continue
        counts["in_window"] += 1
        sym, _how = mapper.map(title)
        out.append({"source": feed["publisher"], "feed_id": feed["id"], "title": title, "link": link,
                    "published_ist": t.isoformat(timespec="seconds"), "symbol": sym,
                    "redflag_type": redflag_type(title)})
    return out, counts


def merge(items: list[dict]) -> list[dict]:
    """news_dedupe clusters -> one item per story with every source tag and feed id (newest first)."""
    out = []
    for c in dedupe(items):
        group = [c["head"]] + c["duplicates"]
        head = c["head"]
        sym = head.get("symbol") or next((g["symbol"] for g in group if g.get("symbol")), None)
        syms = {g["symbol"] for g in group if g.get("symbol")}
        if len(syms) > 1:
            sym = None                                # copies disagree on the company: not mapped
        rf = head.get("redflag_type") or next((g["redflag_type"] for g in group if g.get("redflag_type")), None)
        out.append({"source": head["source"], "sources": sorted({g["source"] for g in group}),
                    "feed_id": head["feed_id"], "feed_ids": sorted({g["feed_id"] for g in group}),
                    "title": head["title"], "link": head["link"], "published_ist": head["published_ist"],
                    "symbol": sym, "redflag_type": rf})
    return out


def run(cfg: dict, *, date: dt.date, now: dt.datetime, holidays: dict, mapper: HeadlineMapper, get) -> dict:
    """get(feed) -> bytes (raises FeedError / OSError). -> the news_feeds document."""
    win = window(date, now, holidays, cfg.get("window_close_ist", "15:30"))
    feeds, items = [], []
    pause = float(cfg.get("pause_between_feeds_s", 0))
    for i, f in enumerate(cfg["feeds"]):
        rec = {"id": f["id"], "publisher": f["publisher"], "route": f["route"], "url": f["url"],
               "proven_by": f["proven_by"], "status": None, "error": None, "items_parsed": 0, "items_in_window": 0}
        try:
            data = get(f)
            got, counts = items_from_feed(f, data, win, mapper, cfg)
            rec.update(status="ok" if got else "empty", items_parsed=counts["parsed"],
                       items_in_window=counts["in_window"], skipped={k: v for k, v in counts.items()
                                                                     if k not in ("parsed", "in_window") and v})
            items += got
        except (FeedError, OSError, ValueError) as e:
            rec.update(status="failed", error=f"{type(e).__name__}: {e}"[:200])
        feeds.append(rec)
        if pause and i < len(cfg["feeds"]) - 1:
            time.sleep(pause)
    merged = merge(items) if items else []
    n_failed = sum(1 for f in feeds if f["status"] == "failed")
    status = "MISSING" if n_failed == len(feeds) else ("partial" if n_failed else "ok")
    if status == "MISSING":
        merged = []
    return {"schema_version": SCHEMA, "kind": KIND, "date": date.isoformat(),
            "generated_at_ist": now.astimezone(IST).isoformat(timespec="seconds"), "status": status,
            "synthetic": False,
            "window": win, "config": {"file": "engine/config/news_feeds.json", "asof": cfg.get("asof")},
            "symbol_master": "engine/config/universe/nifty500.csv" if mapper.available else None,
            "feeds": feeds,
            "counts": {"feeds": len(feeds), "ok": sum(1 for f in feeds if f["status"] == "ok"),
                       "empty": sum(1 for f in feeds if f["status"] == "empty"), "failed": n_failed,
                       "items_in_window": len(items), "items": len(merged),
                       "with_symbol": sum(1 for m in merged if m["symbol"]),
                       "suspected_red_flags": sum(1 for m in merged if m["symbol"] and m["redflag_type"])},
            "items": merged, "note": NOTE}


def validate_doc(doc) -> list[str]:
    """Shape check used before writing and by the engine loader (never trusts a file blindly)."""
    errs = []
    if not isinstance(doc, dict) or doc.get("kind") != KIND or doc.get("schema_version") != SCHEMA:
        return [f"not a {SCHEMA} {KIND} document"]
    if doc.get("status") not in ("ok", "partial", "MISSING"):
        errs.append(f"bad status {doc.get('status')!r}")
    for f in doc.get("feeds") or []:
        if f.get("status") not in FEED_STATES:
            errs.append(f"feed {f.get('id')}: bad status {f.get('status')!r}")
    for i, it in enumerate(doc.get("items") or []):
        extra = set(it) - set(ITEM_KEYS)
        if extra:
            errs.append(f"items[{i}] has fields other than the allowed ones: {sorted(extra)}")
        if not it.get("title") or len(it["title"]) > 200:
            errs.append(f"items[{i}] title missing or longer than 200 characters")
        if not str(it.get("link") or "").startswith(("https://", "http://")):
            errs.append(f"items[{i}] link missing")
        try:
            t = dt.datetime.fromisoformat(it["published_ist"])
            if t.utcoffset() != dt.timedelta(hours=5, minutes=30):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            errs.append(f"items[{i}] published_ist must be IST (+05:30)")
        if it.get("redflag_type") is not None and it["redflag_type"] not in rules.LABELS:
            errs.append(f"items[{i}] unknown redflag_type {it['redflag_type']!r}")
    return errs


def write(doc: dict, out_dir) -> Path:
    errs = validate_doc(doc)
    if errs:
        raise ValueError("news_feeds document failed its check: " + "; ".join(errs[:5]))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"news_feeds_{doc['date']}.json"
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(p)
    return p


# ------------------------------------------------------------------ engine side (read the data branch)
def find_file(root, date: str) -> Path | None:
    """news_feeds_<date>.json directly in root or in root/<date>/ (branch news-feeds layout)."""
    if root is None:
        return None
    r = Path(root)
    for p in (r / date / f"news_feeds_{date}.json", r / f"news_feeds_{date}.json"):
        if p.exists():
            return p
    return None


def load_day(root, date: str, allow_synthetic: bool = False) -> tuple[dict | None, str | None]:
    """-> (document, error). A missing, unreadable or malformed file is an error, never data; a SYNTHETIC file
    is refused unless allow_synthetic (the dry run)."""
    p = find_file(root, date)
    if p is None:
        return None, f"MISSING: no news_feeds_{date}.json" + ("" if root else " (no news-feeds checkout)")
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return None, f"unreadable {p.name}: {type(e).__name__}"
    errs = validate_doc(doc)
    if errs:
        return None, f"{p.name} rejected: " + "; ".join(errs[:3])
    if doc.get("synthetic") and not allow_synthetic:
        return None, f"{p.name} rejected: SYNTHETIC data in a real run"
    return doc, None


def load_window(root, date: str, days: int, allow_synthetic: bool = False) -> list[dict]:
    """Valid documents for `date` and the `days` calendar days before it (for the headline red-flag lookback)."""
    d0 = dt.date.fromisoformat(date)
    out = []
    for k in range(int(days) + 1):
        doc, _err = load_day(root, (d0 - dt.timedelta(days=k)).isoformat(), allow_synthetic)
        if doc is not None and doc.get("status") != "MISSING":
            out.append(doc)
    return out


def status_entry(doc: dict | None, err: str | None, date: str) -> dict:
    """latest.json pipeline_status.sources.news_feeds (status ok | stale | failed | disabled)."""
    if doc is None:
        return {"status": "failed", "error": err, "asof": None, "date": date, "items": 0, "feeds": {}}
    st = {"ok": "ok", "partial": "ok", "MISSING": "failed"}[doc["status"]]
    failed = [f for f in doc["feeds"] if f["status"] == "failed"]
    error = None
    if doc["status"] == "MISSING":
        error = "MISSING: every headline feed failed"
    elif failed:
        error = f"{len(failed)} of {len(doc['feeds'])} feeds failed: " + ", ".join(f["id"] for f in failed)
    return {"status": st, "error": error[:300] if error else None, "asof": doc["generated_at_ist"], "date": doc["date"],
            "feeds_status": doc["status"], "window_from_ist": doc["window"]["from_ist"],
            "window_to_ist": doc["window"]["to_ist"], "items": len(doc["items"]),
            "feeds": {f["id"]: {"status": f["status"], "publisher": f["publisher"], "items": f["items_in_window"],
                                **({"error": f["error"]} if f.get("error") else {})} for f in doc["feeds"]}}


def news_rows(doc: dict | None) -> list[dict]:
    """latest.json news[] rows (kind "headline"): source, IST time and link for every headline."""
    if not doc:
        return []
    out = []
    for it in doc.get("items") or []:
        row = {"kind": "headline", "title": it["title"], "link": it["link"], "source": it["source"],
               "published_ist": it["published_ist"], "symbol": it.get("symbol"),
               "type": it.get("redflag_type") if it.get("symbol") else None,
               "also_reported_by": it.get("sources") or [it["source"]], "feed_ids": it.get("feed_ids") or [it["feed_id"]],
               "duplicates": max(0, len(it.get("feed_ids") or [it["feed_id"]]) - 1)}
        if row["type"]:
            row["redflag_level"] = "SUSPECTED"
        out.append(row)
    return out


def redflag_items(docs: list[dict]) -> list[dict]:
    """Headlines with an NSE symbol and a red-flag type -> rules.evaluate headline inputs (SUSPECTED only)."""
    seen, out = set(), []
    for doc in docs:
        for it in doc.get("items") or []:
            if not (it.get("symbol") and it.get("redflag_type")):
                continue
            key = (it["link"], it["symbol"], it["redflag_type"])
            if key in seen:
                continue
            seen.add(key)
            out.append({"symbol": it["symbol"], "type": it["redflag_type"], "title": it["title"], "link": it["link"],
                        "source": it["source"], "sources": it.get("sources") or [it["source"]],
                        "feed_id": it.get("feed_id"), "published_ist": it["published_ist"]})
    return out


# ------------------------------------------------------------------ SYNTHETIC (dry run only)
def synthetic_rss(titles_times: list[tuple[str, str, dt.datetime]], encoding: str = "UTF-8") -> bytes:
    """[(title, link, time)] -> RSS 2.0 bytes. SYNTHETIC test input only (never market evidence)."""
    items = "".join(f"<item><title>{html.escape(t)}</title><link>{html.escape(link)}</link>"
                    f"<pubDate>{email.utils.format_datetime(when)}</pubDate>"
                    "<description>SYNTHETIC body text that must never be stored</description></item>"
                    for t, link, when in titles_times)
    xml = (f'<?xml version="1.0" encoding="{encoding}"?><rss version="2.0"><channel><title>SYNTHETIC</title>'
           f"{items}</channel></rss>")
    return xml.encode(encoding.lower().replace("iso-8859-1", "latin-1"))


def synthetic_doc(cfg: dict, *, date: dt.date, now: dt.datetime, holidays: dict) -> dict:
    """The dry run's news_feeds document: two SYNTHETIC headlines on one feed, every other feed 'failed' with a
    plain reason. No symbol, no red flag (the dry run must not change any decision)."""
    when = now.astimezone(IST) - dt.timedelta(minutes=30)
    first = cfg["feeds"][0]["id"]
    body = synthetic_rss([("SYNTHETIC: dry-run headline about the market", "https://example.invalid/synthetic-1", when),
                          ("SYNTHETIC: second dry-run headline", "https://example.invalid/synthetic-2", when)])

    def get(feed):
        if feed["id"] != first:
            raise FeedError("SYNTHETIC dry run: feed not read")
        return body
    doc = run({**cfg, "pause_between_feeds_s": 0}, date=date, now=now, holidays=holidays,
              mapper=HeadlineMapper(None, [], []), get=get)
    doc["synthetic"] = True
    doc["note"] = "SYNTHETIC dry-run data - not real headlines. " + doc["note"]
    return doc


# ------------------------------------------------------------------ CLI
def _fixture_get(folder: Path):
    def get(feed):
        p = folder / f"{feed['id']}.xml"
        if not p.exists():
            raise FeedError(f"fixture {p.name} not found")
        return p.read_bytes()
    return get


def _live_get(cfg: dict):
    def get(feed):
        return http_get(feed["url"], user_agent=cfg["user_agent"], timeout=float(cfg.get("timeout_s", 30)),
                        retries=int(cfg.get("retries", 1)), sleep_s=float(cfg.get("retry_sleep_s", 5)))
    return get


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="read every feed in engine/config/news_feeds.json")
    f.add_argument("--out", required=True, help="folder for news_feeds_<date>.json")
    f.add_argument("--date", required=True, help="run date YYYY-MM-DD (IST)")
    f.add_argument("--fixtures", help="offline: read <dir>/<feed id>.xml instead of the network")
    f.add_argument("--now", help="ISO time with offset (default: now in IST)")
    f.add_argument("--config", default=str(CONFIG))
    f.add_argument("--universe", default=str(UNIVERSE))
    a = ap.parse_args(argv)
    date = dt.date.fromisoformat(a.date)
    now = dt.datetime.fromisoformat(a.now).astimezone(IST) if a.now else dt.datetime.now(IST)
    cfg = load_config(a.config)
    get = _fixture_get(Path(a.fixtures)) if a.fixtures else _live_get(cfg)
    doc = run(cfg, date=date, now=now, holidays=load_holidays(), mapper=HeadlineMapper.from_files(a.universe), get=get)
    p = write(doc, a.out)
    c = doc["counts"]
    print(f"news feeds {doc['status']}: {c['ok']} ok, {c['empty']} empty, {c['failed']} failed of {c['feeds']}; "
          f"{c['items']} headlines ({c['items_in_window']} before de-duplication), {c['with_symbol']} with an NSE "
          f"symbol, {c['suspected_red_flags']} SUSPECTED red-flag headlines -> {p}")
    print(f"window {doc['window']['from_ist']} .. {doc['window']['to_ist']}")
    for fd in doc["feeds"]:
        print(f"  {fd['id']}: {fd['status']} ({fd['items_in_window']} in window of {fd['items_parsed']})"
              + (f" - {fd['error']}" if fd["error"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
