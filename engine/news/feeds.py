"""Daily headline RSS feeds (ET, Mint, CNBC-TV18, BusinessLine), each read directly from the publisher, and since D261 (6) GDELT's free
index of headlines (feed `format` gdelt, parse_gdelt): only the newsrooms under its `domains`, each headline with the newsroom's name.

Jay's instruction, 9 Dec 2026: the daily news from these publishers every day, from correct sources, real data
only. The free GitHub runner reads them (probe run 48233071849, 9 Dec 2026: HTTP 200 valid RSS); the feeds and
their proof are in engine/config/news_feeds.json. Business Standard and Financial Express block GitHub (HTTP 403).
Their Google News site-search route (and Moneycontrol's) was dropped on 19 Dec 2026 (G255 (a), register D144):
news.google.com/robots.txt disallows /rss/search for every bot and Google's terms forbid automated access against
robots.txt. load_config refuses (ValueError) any feed on news.google.<any TLD> or any subdomain of it (host lower-cased,
IDNA-mapped, trailing dot stripped), on a route other than "direct", or whose id is listed in dropped_feeds; http_get
re-checks the host before following every redirect (G278, AR-N46). So the route cannot come back silently. BS and FE
are still read as newspapers (reader facts); Moneycontrol has no route.

  python engine/news/feeds.py fetch --out <dir> --date YYYY-MM-DD            # live (GitHub runner)
  python engine/news/feeds.py fetch --out <dir> --date YYYY-MM-DD --fixtures <dir>   # offline: <dir>/<feed id>.xml
        [--now ISO time with offset]  [--config path]  [--universe csv]

Output <out>/news_feeds_<date>.json (schema news-feeds-1.0). Per item it stores ONLY: source (all source tags
after de-duplication), feed id(s), title (the headline as published, max 200 characters), link, published time
in IST, NSE symbol (or null) and red-flag type (or null). Never article text: the RSS description is never stored.

Window: from 15:30 IST of the previous NSE trading session (the last session strictly before --date; weekends and
engine/config/nse_holidays.json holidays skipped) until the run time.
De-duplication: engine/news_dedupe.py (same canonical link, or near-identical title inside 36 hours) -> one item
with every source tag.
Symbol: conservative headline mapping against the Nifty 500 symbol master (engine/config/universe/nifty500.csv)
and the sourced aliases (engine/news/aliases.csv): exactly one company found, not on the ambiguity list
(engine/news/ambiguous.csv), no related-party / other-company cue (redflags/company_map.related_party) -> symbol;
anything else -> null. Never guessed. Audit of 9 Dec 2026 (OPS-04), HeadlineMapper.map:
  * the name must be written as a name: every word capitalised ("Power grid failure" is not Power Grid,
    "Indian bank branches" is not Indian Bank);
  * a match that is part of a LONGER name is refused: another capitalised name word directly before or after
    it ("SBI Life", "L&T Tech", "Reserve Bank of India"), unless that longer name is itself a listed company
    in the master (then it is matched first, as a whole);
  * audit 1 (P9-4): also the short names the papers are read with (news/resolver.py, same block list), but not in a Title Case
    headline right before another capitalised word, where they may be plain words;
  * audit 1 (P9-15): an NSE symbol the press prints as the name (SYMBOL_NAMES: "HAL", "SAIL"), in capitals, when no other company is named;
  * a broker or research house that only gives a view ("downgrade from JM Financial") is the actor, not the
    subject, like the rating agencies; a "rival" / "peer" next to the name is a related-party cue.
Red flag: engine/redflags/rules.headline_types on the headline (same event words and negation as official items,
plus the headline-only cues "no impact", "unlikely to", "clears the air"; a broker's rating of the shares is not a
debt downgrade: rules.headline_credit_event).
A headline is a SUSPECTED red flag only (no new buys, check before deciding), never CONFIRMED.
Links: only https is stored; an http:// link is upgraded to https:// (latest.json accepts https links only).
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
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))
REPO = ENGINE.parent

from decision import calendar as cal  # noqa: E402
from news.resolver import Resolver, light_norm, norm  # noqa: E402
from news_dedupe import canonical_url, dedupe  # noqa: E402
from redflags import company_map, rules, subject  # noqa: E402
from sources import net  # noqa: E402

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SCHEMA = "news-feeds-1.0"
KIND = "news_feeds"
CONFIG = ENGINE / "config" / "news_feeds.json"
HOLIDAYS = ENGINE / "config" / "nse_holidays.json"
UNIVERSE = ENGINE / "config" / "universe" / "nifty500.csv"
ALIASES = ENGINE / "news" / "aliases.csv"
AMBIGUOUS = ENGINE / "news" / "ambiguous.csv"
ROUTES = ("direct",)
# G255 (a), register D144 (19 Dec 2026): news.google.com/robots.txt disallows /rss/search for every bot and Google's
# terms forbid automated access against robots.txt. Host-based (plus the route check), not verdict-based: Mint's
# direct feeds carry verdict FORBIDS for a site-wide clause and stay listed by D32.
# G278 (AR-N46): every spelling is refused - news.google.<any TLD> (.com, .co.in, .com.au ...) and every subdomain of
# it (www.news.google.com), after the host is normalised by _host (lower case, IDNA, trailing dot stripped).
FORBIDDEN_HOSTS = frozenset({"news.google.com"})
FORBIDDEN_LABELS = ("news", "google")      # these two labels in a row, followed by at least one more label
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
    # G278: a dropped feed stays dropped - its id cannot come back under any route or URL
    dropped = {str(d.get("id") or "").strip().casefold() for d in cfg.get("dropped_feeds") or [] if isinstance(d, dict)}
    dropped.discard("")
    for f in cfg.get("feeds") or []:
        for k in ("id", "publisher", "url", "route", "proven_by"):
            if not f.get(k):
                raise ValueError(f"news_feeds.json feed {f.get('id')!r} lacks {k!r}")
        if f["route"] not in ROUTES:
            raise ValueError(f"news_feeds.json feed {f['id']}: route must be one of {ROUTES} (the google_news "
                             "route was dropped, G255 (a), D144)")
        if not f["url"].startswith("https://"):
            raise ValueError(f"news_feeds.json feed {f['id']}: url must be https")
        if forbidden_host(f["url"]):
            raise ValueError(f"news_feeds.json feed {f['id']}: host {_host(f['url'])} is refused - news.google.* "
                             "robots.txt disallows the feed path for every bot (G255 (a), D144, G278)")
        if str(f["id"]).strip().casefold() in dropped:
            raise ValueError(f"news_feeds.json feed {f['id']}: this id is listed in dropped_feeds and is refused - a "
                             "dropped feed cannot be re-added (G278, D144)")
        if f.get("format") not in (None, "gdelt") or (f.get("format") == "gdelt") != bool(f.get("domains")):
            raise ValueError(f"news_feeds.json feed {f['id']}: format is 'gdelt' with its domains, or not there (RSS)")
        if f["id"] in ids:
            raise ValueError(f"news_feeds.json: duplicate feed id {f['id']}")
        ids.add(f["id"])
    if not ids:
        raise ValueError("news_feeds.json lists no feeds")
    return cfg


def load_holidays(path=HOLIDAYS) -> dict:
    from decision.calendar import load_holidays   # local import: only needed for the holiday file
    return load_holidays(path)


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
class GuardedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """G278 (AR-N46): before a 30x is followed, the new URL's host is checked; a refused host raises FeedError, so
    the forbidden page is never requested (the 30x body is closed unread)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        if forbidden_host(target):
            try:
                fp.close()
            except Exception:  # noqa: BLE001 - closing the unread 30x body is best effort
                pass
            raise FeedError(f"HTTP {code} redirect to refused host {_host(target)} not followed (G255 (a), D144, "
                            "G278)")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def guarded_opener(*extra) -> urllib.request.OpenerDirector:
    """urllib's default opener (proxy from the environment, https) with the redirect host check. `extra` handlers
    are for tests (a fake https handler; no network)."""
    return urllib.request.build_opener(GuardedRedirectHandler, *extra)


def http_get(url: str, *, user_agent: str, timeout: float, retries: int = 1, sleep_s: float = 5,
             opener=None, sleep=time.sleep) -> bytes:
    """GET -> raw bytes (the XML declaration names the encoding). One retry for network errors, 429 and 5xx;
    any other 4xx (e.g. 403 blocked) fails at once. Raises FeedError.
    G278: a URL on a refused host is never requested; the default opener re-checks the host before it follows any
    redirect (GuardedRedirectHandler), and the final URL of any opener is checked before the body is read."""
    if forbidden_host(url):
        raise FeedError(f"refused host {_host(url)} (G255 (a), D144, G278): not requested")
    open_ = opener or guarded_opener().open
    last = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "application/rss+xml, "
                                                   "application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5"})
        try:
            with open_(req, timeout=timeout) as r:
                final = r.geturl() if hasattr(r, "geturl") else None
                if final and forbidden_host(final):
                    raise FeedError(f"redirect to refused host {_host(final)} (G255 (a), D144, G278): body not read")
                return r.read()
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if e.code != 429 and e.code < 500:
                raise FeedError(last) from e
        except net.TRANSIENT as e:                 # incl. a body cut off part-way (IncompleteRead), CODE-10
            last = f"{type(e).__name__}: {str(e)[:120]}"
        if attempt < retries:
            sleep(sleep_s)
    raise FeedError(f"failed after {retries + 1} attempts ({last})")


# ------------------------------------------------------------------ parse
_TAG = re.compile(r"</?[A-Za-z!][^>]*>")      # audit #2 D25: "< Rs 100 cr ... >" is text, not a tag
_WS = re.compile(r"\s+")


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


def parse_gdelt(data: bytes, domains: dict) -> list[dict]:
    """D261 (6): the article list of GDELT's news index (JSON) -> the rows of parse_rss plus "publisher". Only the business newsrooms in the
    feed's `domains` {domain: name}; the index writes a space round every comma, point and sign, which goes. Raises FeedError."""
    try:
        rows = json.loads(data)["articles"] if data.strip() != b"{}" else []
    except (ValueError, KeyError, TypeError) as e:
        raise FeedError(f"not GDELT's article list; starts {data[:60]!r}") from e
    out = []
    for r in rows if isinstance(rows, list) else []:
        name = domains.get(str((r or {}).get("domain")).removeprefix("www.")) if isinstance(r, dict) else None
        if not name:
            continue
        t = str(r.get("title") or "")
        t = re.sub(r"(?<=\d) ([.,]) (?=\d)", r"\1", t)                       # 24 . 36 and 3 , 400
        t = re.sub(r" +([,.;:?!%)’])", r"\1", re.sub(r"([(₹‘]) +", r"\1", t))
        seen = re.fullmatch(r"(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d)(\d\d)Z", str(r.get("seendate")))
        day = dt.datetime(*map(int, seen.groups()), tzinfo=dt.timezone.utc) if seen else None
        out.append({"title": t, "link": str(r.get("url") or ""), "pubdate": day.strftime("%a, %d %b %Y %H:%M:%S +0000") if day else "", "publisher": name})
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
            # audit #2 D23: "2026-12-22 10:00:00 IST" - without the name the date reads, and IST is put on below
            t = dt.datetime.fromisoformat(re.sub(r"\s*\bIST\b", "", s).replace("Z", "+00:00"))
        except ValueError:
            return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=IST if ist_named else dt.timezone.utc)
    return t.astimezone(IST)


_IDNA_DOTS = re.compile("[\u002e\u3002\uff0e\uff61]")


def _host(url: str) -> str:
    """The URL's host, normalised (G278): percent-decoded, IDNA-mapped (full-width letters and the ideographic full
    stops become ASCII), lower case, trailing dot(s) stripped. A URL urllib cannot split gives ""."""
    try:
        host = urllib.parse.urlsplit(url or "").hostname or ""
    except ValueError:
        return ""
    host = urllib.parse.unquote(host)
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:                          # e.g. an empty label ("a..b"): map by hand, still fail closed
        host = _IDNA_DOTS.sub(".", unicodedata.normalize("NFKC", host))
    return host.lower().rstrip(".")


def forbidden_host(url_or_host: str) -> bool:
    """True for news.google.<any TLD> and every subdomain of it (G255 (a), D144, G278). Accepts a URL or a bare
    host; the host is normalised by _host first."""
    s = url_or_host or ""
    host = _host(s) if "://" in s else _host("https://" + s)
    labels = [x for x in host.split(".") if x]
    n = len(FORBIDDEN_LABELS)
    return host in FORBIDDEN_HOSTS or any(tuple(labels[i:i + n]) == FORBIDDEN_LABELS and len(labels) > i + n
                                          for i in range(len(labels)))


# ------------------------------------------------------------------ symbol mapping
_TOKEN = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z]+)*|&")
# --- "written as a name" and "part of a longer name" (audit 9 Dec 2026, OPS-04) ---
# lower-case words allowed inside a company name ("Bank of India", "Procter & Gamble Hygiene and Health Care")
NAME_CONNECTORS = {"of", "and", "the", "for", "in", "de"}
# A capitalised word right AFTER the matched name that makes it a different, longer name - refused even in a
# Title Case headline ("SBI Life", "L&T Tech", "HDFC AMC", "Tata Steel Europe" is caught by the general rule).
NAME_EXTENDERS = {
    "life", "tech", "technologies", "technology", "cards", "card", "general", "mutual", "mf", "amc", "securities",
    "capital", "finance", "financial", "finserv", "fincorp", "housing", "home", "insurance", "pension", "fund",
    "funds", "bank", "payments", "power", "green", "energy", "renewables", "renewable", "ports", "enterprises",
    "wilmar", "total", "gas", "transmission", "steel", "motors", "consumer", "chemicals", "chemical",
    "communications", "elxsi", "investment", "investments", "infotech", "infra", "infrastructure", "realty",
    "retail", "ventures", "foods", "pharma", "pharmaceuticals", "labs", "laboratories", "healthcare", "hospitals",
    "logistics", "digital", "electric", "electronics", "semiconductors", "industries", "holdings", "foundation",
    "trust", "group", "international", "global", "overseas", "sons", "projects", "properties", "hotels", "cement",
    "cements", "aluminium", "zinc", "copper", "resources", "minerals", "petroleum", "petrochemicals", "oil",
    "lombard", "prudential", "pru", "ergo", "aia", "hfl", "autos", "auto", "agro", "airways", "airlines",
    "aviation", "media", "entertainment", "telecom", "towers", "networks", "solutions", "services", "systems",
    "software", "engineering", "construction", "shipping", "shipyard", "defence", "aerospace", "solar", "wind",
    "mining", "metals", "lifesciences", "biotech", "diagnostics", "wellness", "europe", "uk", "usa", "africa",
}
# A capitalised word right BEFORE the matched name that makes it a longer name ("Reserve Bank of India",
# "Export-Import Bank of India") - refused even when it is the first word of the headline or in Title Case.
NAME_PRECEDERS = {
    "reserve", "state", "central", "union", "national", "export", "import", "exim", "development", "cooperative",
    "operative", "south", "north", "east", "west", "new", "royal", "united", "first", "standard", "grameen",
    "gramin", "rural", "urban", "mercantile", "commercial", "industrial", "international", "world", "asian",
}
# Capitalised words that are NOT part of a company name when they follow one (roles, results tags, "India", Ltd).
NOT_NAME_AFTER = {
    "ltd", "limited", "inc", "corp", "india", "chairman", "chairperson", "chief", "managing", "director", "board",
    "founder", "promoter", "promoters", "shares", "share", "stock", "stocks", "results", "earnings",
}
# ... or when they come before one (question words, order words, regulators): the name still starts there.
NOT_NAME_BEFORE = {
    "why", "how", "what", "when", "where", "who", "which", "will", "can", "could", "should", "would", "is", "are",
    "was", "were", "does", "do", "did", "has", "have", "had", "after", "before", "as", "on", "in", "at", "for",
    "from", "with", "by", "to", "the", "a", "an", "and", "but", "or", "not", "no", "now", "then", "buy", "sell",
    "hold", "accumulate", "reduce", "add", "avoid", "stocks", "stock", "shares", "share", "top", "watch", "amid",
    "despite", "vs", "versus", "sebi", "rbi", "nclt", "nclat", "sat", "cci", "ed", "cbi", "sfio", "irdai", "trai",
    "dgca", "usfda", "fda", "govt", "government", "centre", "court", "sc", "hc", "crisil", "icra", "care",
}
# a place name between the company and one of these is the company's own site ("Tata Steel Jamshedpur plant")
_SITE_WORDS = {"plant", "unit", "factory", "facility", "refinery", "mine", "mines", "campus", "office", "site",
               "mill", "works", "warehouse", "store", "branch"}
# audit 1 (P3-1): the only words in capitals that are no part of the name before them. Any other one is ("Cyient DLM" is not Cyient):
# roles, issues of shares and bonds, figures, countries, regulators and plain terms, all seen after a name in the stored headlines
_ABBREVIATIONS = frozenset("""ceo cfo coo cto cio cmd md evp vp chro ipo fpo ofs qip ncd ncds adr adrs gdr gdrs fd fds etf esop esops esg agm egm
    drhp rhp ebitda pat eps aum nim npa npas gnpa nnpa casa roe arpu gmv pe us usa uk uae eu ai it ev evs suv suvs upi otp atm atms lng lpg cng png
    ppa ppas jv jvs mou mous sebi rbi nclt nclat sat ed cbi cci sfio gst nse bse fpi fpis fii fiis dii diis usfda fda irdai trai dgca r&d
    rs inr usd bess epc oem capex hq lcv hcv cv""".split())
# audit 1 (P3-1): companies of NSE's main market whose name begins with or holds the name of one of the 500, and that a headline In Title
# Case would give away (every name of all_companies.csv tried, 30 Dec 2026). Batch 9 matches against all names and takes this list away
_OTHER_LISTED = re.compile(r"\b(?:cyient dlm|beml land|dalmia bharat sugar|deepak builders(?: (?:and|&) engineers(?: india)?)?|"
                           r"eih associated|emami paper|indigo paints|jay bharat maruti|"
                           r"shipping corporation of india land|sun pharma(?:ceutical)? advanced|usha martin education)\b", re.IGNORECASE)
_PERIOD_TAG = re.compile(r"^(?:Q[1-4](?:FY\d{2,4})?|[1-4]Q(?:FY\d{2,4})?|FY\d{2,4}|H[12](?:FY\d{2,4})?|CY\d{2,4})$")
# Public institutions whose name CONTAINS a listed company's name ("Reserve Bank of India" holds "Bank of India").
# They are the regulator or a state body in a headline, never the listed company, and never "another company" that
# would make the headline ambiguous: the inner match is simply dropped.
_INSTITUTIONS = re.compile(r"\b(?:reserve bank of india|export[- ]import bank of india|exim bank of india|"
                           r"small industries development bank of india|industrial development bank of india)\b",
                           re.IGNORECASE)
# "rival" / "peer" next to the name: the news is about another company (headlines only)
_HEADLINE_RELATION = re.compile(r"\b(?:rivals?|peers?|competitors?)\b", re.IGNORECASE)


# 05-20 (audit 22 Dec 2026): a short name that is also something else needs a word of the company beside it.
# symbol -> (one of these must be in the headline, none of these may be)
CONTEXT_RULES = {"ACC": (re.compile(r"\b(?:cements?|ltd|limited|shares?|stocks?|adani|ambuja|q[1-4]|quarter)\b", re.I),
                         re.compile(r"\b(?:cricket\w*|cup|trophy|asian?|u-?19|t20i?|odi|bcci|pcb|naqvi|match(?:es)?)\b", re.I)),
                 # audit 1 (P9-4): "Infosys, TITAN Group enter strategic collaboration": in capitals it is a firm abroad
                 "TITAN": (re.compile(""), re.compile(r"\bTITAN\b")),
                 # audit 1 (P9-15): MCX is also the place where gold trades, TCS also tax collected at source, and FACT a word in capitals
                 "MCX": (re.compile(r"\b(?:ltd|limited|shares?|stocks?|broker|buy\)|sell\)|sebi|board|q[1-4]|results|dividend|launch(?:es|ed)?|to launch)\b", re.I),
                         re.compile(r"\b(?:gold|silver|bullion|rates?|holidays?)\b", re.I)),
                 "TCS": (re.compile(""), re.compile(r"\b(?:tds|income[- ]tax|tax deadlines?|collected at source|lrs|remittances?|foreign tours?|tcs rates?)\b", re.I)),
                 "PNB": (re.compile(""), re.compile(r"\b(?:choksi|nirav modi)\b", re.I)),       # the fraud on the bank of 2018, still in court
                 "FACT": (re.compile(r"\b(?:ltd|limited|shares?|stocks?|fertili[sz]ers?|psu|q[1-4]|recommends?)\b", re.I), re.compile(r"\bfact(?:[- ]?check|s| is)\b", re.I))}
# audit 1 (P9-15): NSE symbols that the headlines print as the company's name, in capitals. Every symbol of the 500 was looked through:
# left out are those nobody prints, and those that mean something else too (BSE, BLS, OIL, SCI, NH, IKS, CUB, LT, IIFL the broker).
# They count only when the headline names no other company of the list by its name: such a headline keeps its company
SYMBOL_NAMES = frozenset("""AWL BDL BEL BHEL BPCL CAMS CDSL CONCOR FACT GRSE HAL HUDCO IEX IGL IOB IRB IRCTC IREDA IRFC JSL KPIL LTTS MCX MGL MRPL
    NIACL OFSS ONGC PFC PGEL PNB POWERGRID RVNL SAIL TCS TMCV TMPV UBL VBL""".split())
# "bags BHEL project", "loses two SAIL contracts", "HUDCO funding for Dharavi": the symbol is the customer or the lender of somebody else
_CUSTOMER_AFTER = re.compile(r"^\s+(?:[\w-]+\s+){0,1}(?:orders?|contracts?|projects?|tenders?|funding|loans?)\b", re.I)
# audit 1 (P9-4): short names of the papers (resolver.short) that a headline does not use: the feeds carry world news, and a bare
# "Nestle" there may be the Swiss parent. The research houses (rules.BROKER_ACTORS) are left out too: they are the ones who speak,
# unless the headline names no other company and says what was done to them ("SEBI fines Motilal Oswal", "Nuvama gets a notice")
NOT_IN_HEADLINES = {"nestle"}
_DONE_TO_BEFORE = re.compile(r"\b(?:fine[sd]?|penali[sz]e[sd]?|(?:de)?bar(?:s|red)?|raid(?:s|ed)?|search(?:es|ed)|suspends?|censures?|warns|pulls up|"
                             r"(?:order|notice|penalty|action|case|probe|complaint|fir) (?:against|on|to))\s+$", re.I)
_DONE_TO_AFTER = re.compile(r"^\s+(?:is |was |has been )?(?:gets?|got|receives?|faces?|fined|penali[sz]ed|(?:de)?barred|raided|suspended)\b", re.I)
# "orders from Adani Cement and Ambuja Cements": the names after it are the customers, not the subject
_CUSTOMER_BEFORE = re.compile(r"\b(?:orders?|contracts?|work order)\s+(?:worth\s+\S+(?:\s+\S+){0,2}\s+)?(?:from|by)\b[^,;:|]*$", re.I)
# a broker's own forecast ("even as JM Financial projects 35% upside"), beside rules.ANALYST_VERBS
_BROKER_FORECAST = re.compile(r"\b(?:projects|estimates|forecasts)\b", re.I)


def _is_cap(tok: str) -> bool:
    """Written like a name word: starts with a capital or a digit, or has a capital inside ("eClerx")."""
    return tok == "&" or tok[:1].isdigit() or any(c.isupper() for c in tok)


def _is_name_word(tok: str) -> bool:
    """A capitalised word (starts with a capital letter) - a candidate for being part of a longer name."""
    return tok[:1].isupper()


def _possessive(tok: str) -> bool:
    return tok.lower().replace("’", "'").endswith("'s")


def _title_case(toks: list, skip: range) -> bool:
    """True when the headline is written In Title Case (then capitals say nothing about names)."""
    words = [t.group() for k, t in enumerate(toks) if k not in skip and k > 0 and t.group().isalpha()
             and len(t.group()) >= 4]
    return len(words) >= 2 and sum(1 for w in words if w[:1].isupper()) >= 0.6 * len(words)


def _all_capitals(toks: list) -> bool:
    """True when the whole headline is written IN CAPITALS (then capitals say nothing about names)."""
    words = [t.group() for t in toks if t.group().isalpha() and len(t.group()) >= 4]
    return len(words) >= 3 and sum(1 for w in words if w.isupper()) >= 0.8 * len(words)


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
        self.houses: dict[tuple, str] = {}
        for r in alias_rows:
            if not r.get("source") or "bare first word" in (r.get("note") or ""):
                continue                             # bare words are only for exact printed text (aliases.csv)
            sym, n = (r.get("symbol") or "").strip().upper(), norm(r.get("alias") or "")
            if sym and n and self._research_house(n):
                self.houses[tuple(n.split())] = sym
            elif sym and n:
                names.setdefault(tuple(n.split()), set()).add(sym)
        # audit 1 (P9-4): the short names the papers are read with (same block list): "Bharat Petroleum" is BPCL here too
        self.short = set()
        for n, sym in Resolver(master_rows, alias_rows, ambiguous_rows=ambiguous_rows).short.items():
            if self._research_house(n):
                self.houses[tuple(n.split())] = sym
            elif n not in NOT_IN_HEADLINES and tuple(n.split()) not in names:
                names[tuple(n.split())] = {sym}
                self.short.add(tuple(n.split()))
        self.ambiguous = {tuple(norm(r.get("text") or "").split()) for r in ambiguous_rows if r.get("text")}
        self.ambiguous |= {tuple(light_norm(r.get("text") or "").split()) for r in ambiguous_rows if r.get("text")}
        self.names = sorted(names.items(), key=lambda kv: -len(kv[0]))     # longest first
        self.available = master_rows is not None

    @staticmethod
    def _research_house(name: str) -> bool:
        """An alias or short name that is just the name of a research house ("Nuvama", "Motilal Oswal"): in a headline it gives a view."""
        return re.fullmatch(rules.BROKER_ACTORS, name, re.IGNORECASE) is not None

    @classmethod
    def from_files(cls, universe=UNIVERSE, aliases=ALIASES, ambiguous=AMBIGUOUS) -> "HeadlineMapper":
        def rows(p, enc="utf-8"):
            with Path(p).open(newline="", encoding=enc) as fh:
                return [{(k or "").strip().lower(): (v or "") for k, v in r.items()} for r in csv.DictReader(fh)]
        master = rows(universe, "utf-8-sig") if universe and Path(universe).exists() else None
        return cls(master, rows(aliases), rows(ambiguous))

    @staticmethod
    def _longer_name(title: str, toks: list, i: int, n: int) -> str | None:
        """The matched words toks[i:i+n] are part of a longer name -> why; None when the match can stand.
        A capitalised word directly before or after the match (only spaces between, no possessive) extends the
        name ("SBI Life", "L&T Tech", "Reserve Bank of India"). Not an extension: a role, a results tag, "India",
        "Ltd", a known abbreviation (_ABBREVIATIONS: CEO, IPO, ADRs), a place before "plant"/"unit", a question or order word or a regulator
        before the name, the first word of the headline, and any other word in a Title Case headline - unless the
        word is on the fixed lists NAME_EXTENDERS / NAME_PRECEDERS, which always refuse."""
        name = title[toks[i].start():toks[i + n - 1].end()]
        for m in _OTHER_LISTED.finditer(title):
            if m.start() < toks[i + n - 1].end() and toks[i].start() < m.end():
                return f"LONGER_NAME: '{m.group(0)}' is not {name}"
        title_case = _title_case(toks, range(i, i + n))
        last = toks[i + n - 1]
        if i + n < len(toks) and not _possessive(last.group()):
            nxt = toks[i + n]
            gap = title[last.end():nxt.start()]
            w = nxt.group()
            if gap and not gap.strip() and _is_name_word(w):
                low = w.lower().replace("’", "'")
                base = low[:-2] if low.endswith("'s") else low
                if base in NAME_EXTENDERS:
                    return f"LONGER_NAME: '{name} {w}' is not {name}"
                known = base in _ABBREVIATIONS or len(w) == 1 or _all_capitals(toks)      # one letter: "Infosys U.S."
                if w.isupper() and not (base in NOT_NAME_AFTER or known or _PERIOD_TAG.match(w)):
                    return f"LONGER_NAME: '{name} {w}' is not {name}"                      # also in a Title Case headline
                site = i + n + 1 < len(toks) and toks[i + n + 1].group().lower() in _SITE_WORDS
                if not (base in NOT_NAME_AFTER or known or _PERIOD_TAG.match(w) or site or title_case):
                    return f"LONGER_NAME: '{name} {w}' is not {name}"
        if i > 0:
            prv = toks[i - 1]
            gap = title[prv.end():toks[i].start()]
            w = prv.group()
            if gap and not gap.strip() and _is_name_word(w) and not _possessive(w):
                low = w.lower()
                if low in NAME_PRECEDERS:
                    return f"LONGER_NAME: '{w} {name}' is not {name}"
                if not (i - 1 == 0 or low in NOT_NAME_BEFORE or title_case):
                    return f"LONGER_NAME: '{w} {name}' is not {name}"
        return None

    def _order_on_a_house(self, title: str, toks: list, forms: list) -> str | None:
        """The research house to which the headline says something was done, or None. Asked only when no other company is named."""
        for words, sym in self.houses.items():
            n = len(words)
            for i in range(len(toks) - n + 1):
                if all(words[j] in forms[i + j] and _is_name_word(toks[i + j].group()) for j in range(n)) and (
                        _DONE_TO_BEFORE.search(title[:toks[i].start()]) or _DONE_TO_AFTER.match(title[toks[i + n - 1].end():])) \
                        and not self._longer_name(title, toks, i, n) and redflag_type(title, sym):
                    return sym
        return None

    def _by_symbol(self, title: str, toks: list) -> tuple[list[dict], str | None]:
        """audit 1 (P9-15): "HAL bags Rs 650 crore contract": the one company of SYMBOL_NAMES the headline is about, asked only when it
        names no company by its name. -> (matches, why not)."""
        if _all_capitals(toks):
            return [], None
        hits, others = {}, False
        for i, t in enumerate(toks):
            sym = re.sub(r"['’]s$", "", t.group())
            others = others or (_is_cap(t.group()) and sym.lower() != "bse" and (norm(sym),) in self.ambiguous)
            if sym != sym.upper() or sym not in self.symbols or sym == "BSE":
                continue
            need, never = CONTEXT_RULES.get(sym, (None, None))
            if need is not None and (not need.search(title) or never.search(title)):
                continue
            if sym in SYMBOL_NAMES and i and _CUSTOMER_AFTER.match(title[t.end():]):
                continue
            hits.setdefault(sym, (i, t))
        if len(hits) != 1 or others:                 # "Reliance, ONGC sign ...": a group word stands for a company of its own
            return [], f"{len(hits) + others} companies in headline" if hits else None
        sym, (i, t) = next(iter(hits.items()))
        if sym not in SYMBOL_NAMES or _CUSTOMER_BEFORE.search(title[:t.start()]):
            return [], None
        longer = self._longer_name(title, toks, i, 1)
        return ([], longer) if longer else ([{"symbol": sym, "name": sym.lower(), "start": t.start(), "end": t.end()}], None)

    @staticmethod
    def _plain_words(title: str, toks: list, i: int, n: int) -> bool:
        """audit 1 (P9-4): a short name in a Title Case headline with a capitalised word right behind it may be plain words or a person
        ("Oil and Natural Gas Prices Rise", "Gabriel Attal Wins"): it counts only before a word that is no part of a name."""
        if i + n >= len(toks) or _possessive(toks[i + n - 1].group()) or not _title_case(toks, range(i, i + n)):
            return False
        gap, w = title[toks[i + n - 1].end():toks[i + n].start()], toks[i + n].group()
        low = w.lower().replace("’", "'")
        return bool(gap and not gap.strip() and _is_name_word(w)
                    and not (low in NOT_NAME_AFTER or low in _ABBREVIATIONS or _PERIOD_TAG.match(w) or _all_capitals(toks)))

    @staticmethod
    def _broker_actor(title: str, start: int, end: int) -> bool:
        """The matched company is a broker / research house that only gives a view in this headline
        ("... 'double downgrade' from JM Financial", "Motilal Oswal sees ..."): the actor, not the subject."""
        if not re.match(rules.BROKER_ACTORS, title[start:end], re.IGNORECASE):      # the name starts with a broker's name
            return False
        before = title[:start].rstrip()
        after = " ".join(re.findall(r"[\w'’-]+", title[end:])[:3])
        return bool(re.search(r"(?:\bfrom|\bby|\bsays|\bat|\bof|:)$", before, re.IGNORECASE)
                    and re.search(rules.STOCK_RATING_CUE + r"|\b(?:downgrad\w*|upgrad\w*|ideas?|picks?|view|call)\b",
                                  title, re.IGNORECASE)) or \
            bool(re.search(rules.ANALYST_VERBS, after, re.IGNORECASE)) or bool(_BROKER_FORECAST.match(after))

    def _listed_beside(self, title: str, m: dict) -> str | None:
        """05-20: another company named only by its NSE symbol in the same list as the match ("HAL, BEML top defence
        stock picks") -> that symbol. A symbol outside a list ("PTC Industries wins HAL order") is not one."""
        pos = 0
        for seg in re.split(r"([:;|?!–—])", title):
            if pos <= m["start"] < pos + len(seg):
                for piece in re.split(r",|&|\band\b", seg):
                    p = piece.strip()
                    if len(p) >= 3 and p.isupper() and p in self.symbols and p != m["symbol"]:
                        return p
            pos += len(seg)
        return None

    def map(self, title: str) -> tuple[str | None, str]:
        """-> (symbol or None, how)."""
        title = title or ""
        toks = list(_TOKEN.finditer(title))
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
                if n > 1 and not all(_is_cap(toks[i + j].group()) or words[j] in NAME_CONNECTORS for j in range(n)):
                    continue                         # "Power grid failure", "Indian bank branches": not a name
                taken.append((i, i + n))
                if words in self.ambiguous:
                    why_not.append(f"AMBIGUOUS: {' '.join(words)}")
                    continue
                need, never = CONTEXT_RULES.get(next(iter(syms)), (None, None))
                if need is not None and n == 1 and (not need.search(title) or never.search(title)):
                    continue                         # "ACC chief Naqvi": the Asian Cricket Council
                if words in self.short and self._plain_words(title, toks, i, n):
                    continue
                longer = self._longer_name(title, toks, i, n)
                if longer:
                    around = title[toks[max(i - 3, 0)].start():toks[i + n - 1].end()]
                    if not _INSTITUTIONS.search(around):
                        why_not.append(longer)       # the headline is about that other (longer-named) entity
                    continue
                if len(syms) != 1:
                    why_not.append(f"name matches {len(syms)} symbols")
                    continue
                sym = next(iter(syms))
                if sym in ACTOR_SYMBOLS:
                    continue
                if _CUSTOMER_BEFORE.search(title[:toks[i].start()]):
                    continue                         # the customer of an order, not the subject
                if self._broker_actor(title, toks[i].start(), toks[i + n - 1].end()):
                    continue                         # a broker giving a view is the actor, never the subject
                matches.append({"symbol": sym, "name": " ".join(words), "start": toks[i].start(),
                                "end": toks[i + n - 1].end()})
        found = sorted({m["symbol"] for m in matches})
        if why_not:
            return None, why_not[0]
        if not found and (house := self._order_on_a_house(title, toks, forms)):
            return house, "name in headline"
        if not found:
            matches, why = self._by_symbol(title, toks)
            if why:
                return None, why
            found = [m["symbol"] for m in matches]
        if len(found) != 1:
            return None, "no company in headline" if not found else f"{len(found)} companies in headline"
        other = next((s for s in (self._listed_beside(title, m) for m in matches) if s), None)
        if other:
            return None, f"2 companies in headline ({found[0]}, {other})"
        rel = company_map.related_party(title, matches)
        if rel:
            return None, rel
        for m in matches:
            near = " ".join(re.findall(r"[\w'’-]+", title[:m["start"]])[-company_map.RELATION_WINDOW:] + ["|"]
                            + re.findall(r"[\w'’-]+", title[m["end"]:])[:company_map.RELATION_WINDOW])
            cue = _HEADLINE_RELATION.search(near)
            if cue:
                return None, f"RELATED_PARTY_CUE: '{cue.group(0)}' next to {m['name'].title()}"
        return found[0], "name in headline"


# ------------------------------------------------------------------ red flags
def redflag_type(title: str, symbol: str | None = None) -> str | None:
    """First adverse event type in the headline that is not negated (redflags/rules.py event words and negation).
    symbol: the mapped company, so a headline in which it is only the claimant or lender gives none (subject.py).
    Trading by others "in the scrip of" a company and market operations are not company red flags."""
    for pat, _why in rules.SKIP_TITLES:
        if re.search(pat, title or "", re.IGNORECASE):
            return None
    # headline cues; a broker's stock rating is not a credit event
    names = subject.names_of(symbol) if symbol else ()
    found = rules.headline_types(title or "", names)
    for typ in rules.KEYWORDS:              # fixed order, so the result never depends on dict order
        f = found.get(typ)
        if f and not f["negated"] and not rules.traded_by_others(typ, title or "", names):      # audit #4 A1: each event by itself
            return typ
    return None


def redflag_type_holds(title: str, typ: str, symbol: str | None = None) -> bool:
    """Does the headline still carry this un-negated red-flag type under today's rules? (A stored file may have
    been written by older rules; rules.headline_evidence makes the same re-check for the red flags.)"""
    names = subject.names_of(symbol) if symbol else ()
    if rules.traded_by_others(typ, title or "", names) or any(
            re.search(pat, title or "", re.IGNORECASE) for pat, _why in rules.SKIP_TITLES):      # audit #2 D13
        return False
    found = rules.headline_types(title or "", names)
    return typ in found and not found[typ]["negated"]


# ------------------------------------------------------------------ run
def https_link(link: str | None) -> str | None:
    """The link as stored: https only. An http:// link is upgraded to https:// (every feed in news_feeds.json is
    an https site; latest.json and the red-flag loader accept https links only, so a stored http:// link made the
    validator refuse the whole file - audit 9 Dec 2026, CODE-04). Anything else (no link, another scheme) -> None."""
    link = (link or "").strip()
    if link.lower().startswith("http://"):
        link = "https://" + link[len("http://"):]
    return link if link.startswith("https://") and len(link) > len("https://") else None


def items_from_feed(feed: dict, data: bytes, win: dict, mapper: HeadlineMapper, cfg: dict) -> tuple[list, dict]:
    """One feed's bytes -> (items in the window, counts). Raises FeedError for a body that is not RSS."""
    raw = parse_gdelt(data, feed["domains"]) if feed.get("format") == "gdelt" else parse_rss(data)
    lo, hi = dt.datetime.fromisoformat(win["from_ist"]), dt.datetime.fromisoformat(win["to_ist"])
    counts = {"parsed": len(raw), "in_window": 0, "no_date": 0, "outside_window": 0, "no_link": 0, "dropped": 0}
    out = []
    for r in raw[: int(cfg.get("max_items_per_feed", 200))]:
        title, link = r["title"], r["link"]
        title = clean_title(title, int(cfg.get("max_title_chars", 200)))
        link = https_link(link)
        if not title or not link:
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
        out.append({"source": r.get("publisher") or feed["publisher"], "feed_id": feed["id"], "title": title, "link": link,
                    "published_ist": t.isoformat(timespec="seconds"), "symbol": sym,
                    "redflag_type": redflag_type(title, sym)})
    return out, counts


def merge(items: list[dict]) -> list[dict]:
    """news_dedupe clusters -> one item per story with every source tag and feed id (newest first)."""
    out = []
    for c in dedupe(items):
        group = [c["head"]] + c["duplicates"]
        head = c["head"]
        # OPS-21 (audit 9 Dec 2026): the company and the red-flag type come from ONE headline of the cluster,
        # never the symbol of one copy joined to the event word of another. Order: a copy that has both (the head
        # first), else the copy that names the company (its own type, possibly none), else a type without a company
        # (shown as a headline; it can veto nothing).
        both = next((g for g in group if g.get("symbol") and g.get("redflag_type")), None)
        named = both or next((g for g in group if g.get("symbol")), None)
        sym = named["symbol"] if named else None
        rf = (named.get("redflag_type") if named else
              next((g["redflag_type"] for g in group if g.get("redflag_type")), None))
        syms = {g["symbol"] for g in group if g.get("symbol")}
        if len(syms) > 1:
            sym = rf = None                           # copies disagree on the company: not mapped, and no flag of either
        # audit #2 D2: the headline shown is the one that carries the flag, so the title and the red flag always agree
        # (audit #3 D12: also when no copy names a company)
        show = named if sym and rf else next((g for g in group if g.get("redflag_type") == rf), head) if rf else head
        out.append({"source": show["source"], "sources": sorted({g["source"] for g in group}),
                    "feed_id": show["feed_id"], "feed_ids": sorted({g["feed_id"] for g in group}),
                    "title": show["title"], "link": show["link"], "published_ist": show["published_ist"],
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
    extra = {f["id"] for f in cfg["feeds"] if f.get("extra")}        # D261 (6): GDELT refuses many requests; its silence is no fault of the day
    status = "MISSING" if n_failed == len(feeds) else ("partial" if any(f["status"] == "failed" and f["id"] not in extra for f in feeds) else "ok")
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
    # audit #2 D21, audit #3 D2: a damaged file is refused with a reason, never a crash; false, 0, {} and "" are no list
    for k in ("feeds", "items"):
        if not isinstance(doc.get(k), list) or any(not isinstance(x, dict) for x in doc[k]):
            errs.append(f"{k}: not a list of objects")
    if errs:
        return errs
    for f in doc.get("feeds") or []:
        if f.get("status") not in FEED_STATES:
            errs.append(f"feed {f.get('id')}: bad status {f.get('status')!r}")
    for i, it in enumerate(doc.get("items") or []):
        extra = set(it) - set(ITEM_KEYS)
        if extra:
            errs.append(f"items[{i}] has fields other than the allowed ones: {sorted(extra)}")
        # audit #4 D13: a number or a list in place of a text is refused with its reason, never a crash
        if not isinstance(it.get("title"), str) or not it["title"] or len(it["title"]) > 200:
            errs.append(f"items[{i}] title missing or longer than 200 characters")
        if not str(it.get("link") or "").startswith("https://"):
            errs.append(f"items[{i}] link missing or not https")
        try:
            t = dt.datetime.fromisoformat(it["published_ist"])
            if t.utcoffset() != dt.timedelta(hours=5, minutes=30):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            errs.append(f"items[{i}] published_ist must be IST (+05:30)")
        if it.get("redflag_type") is not None and not (isinstance(it["redflag_type"], str) and it["redflag_type"] in rules.LABELS):
            errs.append(f"items[{i}] unknown redflag_type {it['redflag_type']!r}")
    return errs


def merge_with_existing(new: dict, old) -> dict:
    """One day file holds the whole day (audit 9 Dec 2026, OPS-11). The archive is one file per date and the
    evening run used to overwrite the morning run's file; a feed lists only its newest 20-50 items, so the
    morning's headlines - and the SUSPECTED flags they carried inside the 7-day lookback - were lost.

    new = this run's document; old = what is already in the day file (any value). When old is a valid document of
    the same date and kind (and not SYNTHETIC unless new is), its headlines are kept: one item per canonical link
    (news_dedupe.canonical_url), this run's copy wins, source tags and feed ids are joined; newest first. The
    window is the union of both; `feeds` describes this run's fetch; `runs` lists every fetch of the day. If
    every feed failed now but earlier headlines exist, the status is "partial" (not MISSING), and the feed list
    still shows the failures. Anything else about old -> new is returned unchanged (never a crash)."""
    if not isinstance(old, dict) or validate_doc(old) or old.get("date") != new.get("date") \
            or bool(old.get("synthetic")) != bool(new.get("synthetic")):
        return new
    by, order = {}, []
    for it in list(new.get("items") or []) + list(old.get("items") or []):     # this run first: its copy wins
        k = canonical_url(it["link"])
        if k not in by:
            by[k] = dict(it)
            order.append(k)
            continue
        kept = by[k]
        kept["sources"] = sorted(set(kept.get("sources") or [kept["source"]]) | set(it.get("sources") or [it["source"]]))
        kept["feed_ids"] = sorted(set(kept.get("feed_ids") or [kept["feed_id"]]) | set(it.get("feed_ids") or [it["feed_id"]]))
    items = sorted((by[k] for k in order), key=lambda i: dt.datetime.fromisoformat(i["published_ist"]), reverse=True)
    new_links = {canonical_url(i["link"]) for i in new.get("items") or []}
    kept_old = sum(1 for k in order if k not in new_links)
    runs = [r for r in old.get("runs") or [] if isinstance(r, dict)] or [
        {"generated_at_ist": old.get("generated_at_ist"), "status": old.get("status"), "items": len(old.get("items") or [])}]
    runs.append({"generated_at_ist": new.get("generated_at_ist"), "status": new.get("status"),
                 "items": len(new.get("items") or [])})
    out = dict(new)
    out["items"] = items
    out["runs"] = runs[-20:]
    out["window"] = {**new["window"],
                     "from_ist": min(new["window"]["from_ist"], old["window"]["from_ist"],
                                     key=dt.datetime.fromisoformat),
                     "to_ist": max(new["window"]["to_ist"], old["window"]["to_ist"], key=dt.datetime.fromisoformat)}
    if new.get("status") == "MISSING" and items:
        out["status"] = "partial"
    out["counts"] = {**(new.get("counts") or {}), "items": len(items),
                     "with_symbol": sum(1 for m in items if m.get("symbol")),
                     "suspected_red_flags": sum(1 for m in items if m.get("symbol") and m.get("redflag_type")),
                     "kept_from_earlier_runs": kept_old}
    return out


def write(doc: dict, out_dir, merge_existing: bool = False) -> Path:
    """Write news_feeds_<date>.json (temp file + replace). merge_existing: first merge with the day file already
    there (merge_with_existing), so a later run of the same day adds to the file instead of replacing it."""
    out = Path(out_dir)
    p = out / f"news_feeds_{doc['date']}.json"
    if merge_existing and p.exists():
        try:
            old = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = None                          # an unreadable day file cannot be merged: this run's file replaces it
        doc = merge_with_existing(doc, old)
    errs = validate_doc(doc)
    if errs:
        raise ValueError("news_feeds document failed its check: " + "; ".join(errs[:5]))
    out.mkdir(parents=True, exist_ok=True)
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
    # a file written before 9 Dec 2026 may still hold http:// links (audit #3 D2: a damaged list is left to validate_doc)
    if isinstance(doc, dict) and isinstance(doc.get("items"), list):
        for it in doc["items"]:
            if isinstance(it, dict) and str(it.get("link") or "").lower().startswith("http://"):
                it["link"] = https_link(it["link"])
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
        sym = it.get("symbol") if symbol_holds(it["title"], it.get("symbol")) else None
        typ = it.get("redflag_type") if sym else None
        if typ and redflag_type_holds(it["title"], typ, sym) is False:
            typ = None                        # code decides at the time of use (AD6): same re-check as the red-flag rules
        row = {"kind": "headline", "title": it["title"], "link": it["link"], "source": it["source"],
               "published_ist": it["published_ist"], "symbol": sym,
               "type": typ,
               "also_reported_by": it.get("sources") or [it["source"]], "feed_ids": it.get("feed_ids") or [it["feed_id"]],
               "duplicates": max(0, len(it.get("feed_ids") or [it["feed_id"]]) - 1)}
        if row["type"]:
            row["redflag_level"] = "SUSPECTED"
        out.append(row)
    return out


@lru_cache(maxsize=1)
def _mapper_now() -> HeadlineMapper:
    return HeadlineMapper.from_files()


def symbol_holds(title: str, symbol: str | None) -> bool:
    """Does the headline still belong to this company under today's rules (audit 1, P3-1)? A stored file may have been written by
    older ones. Only a clear No counts: the headline names a longer name, another company or several. A symbol that is not in the
    symbol master is left as it is."""
    m = _mapper_now()
    if not symbol or symbol not in m.symbols:
        return True
    now, how = m.map(title)
    return now == symbol or (now is None and how == "no company in headline")


def redflag_items(docs: list[dict]) -> list[dict]:
    """Headlines with an NSE symbol and a red-flag type -> rules.evaluate headline inputs (SUSPECTED only)."""
    seen, out = set(), []
    for doc in docs:
        for it in doc.get("items") or []:
            if not (it.get("symbol") and it.get("redflag_type")) or not symbol_holds(it["title"], it["symbol"]):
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
    p = write(doc, a.out, merge_existing=True)      # the day file holds the whole day (OPS-11)
    doc = json.loads(p.read_text(encoding="utf-8"))
    c = doc["counts"]
    print(f"news feeds {doc['status']}: {c['ok']} ok, {c['empty']} empty, {c['failed']} failed of {c['feeds']}; "
          f"{c['items']} headlines ({c['items_in_window']} before de-duplication), {c['with_symbol']} with an NSE "
          f"symbol, {c['suspected_red_flags']} SUSPECTED red-flag headlines -> {p}")
    print(f"window {doc['window']['from_ist']} .. {doc['window']['to_ist']}"
          + (f" | {c['kept_from_earlier_runs']} headline(s) kept from earlier run(s) today" if c.get("kept_from_earlier_runs") else ""))
    for fd in doc["feeds"]:
        print(f"  {fd['id']}: {fd['status']} ({fd['items_in_window']} in window of {fd['items_parsed']})"
              + (f" - {fd['error']}" if fd["error"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
