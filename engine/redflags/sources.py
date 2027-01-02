"""Readers for official red-flag sources (config: engine/config/redflag_sources.json).

Every reader returns normalised items:
  {"source": id, "source_name": str, "source_kind": "official", "title": str,
   "link": "https://...", "published_ist": ISO string with +05:30, "date_only": bool,
   "raw_text": short plain text (<= 300 chars, PAN-like codes removed),
   "category": str | None, "subject": str | None}

Formats handled with the standard library only:
  rss       RSS 2.0 (and Atom) via xml.etree - SEBI, NSE filings RSS
  ibbi_html the IBBI public-announcement table via html.parser
  rbi_html  the list on RBI's website of 1 Jan 2027, page by page (last audit 1, Block 4)

Recorded shapes (7 Dec 2026, from the publishers' own feeds):
  SEBI  pubDate "04 Dec, 2026 +0530" (date only); some links carry a doubled
        "https://www.sebi.gov.in/https://www.sebi.gov.in/..." prefix, which is repaired.
  RBI   date "January 01, 2027" above each title (date only), links "/press-releases/<words>-<number>"; the
        number follows no order; some rows link to a PDF only, or to nothing. Its RSS feed (until 31 Dec 2026) leads to
        the home page since the new website.
  IBBI  date "04-12-2026" (dd-mm-yyyy, date only); PDF links like "https://ibbi.gov.in//uploads/...".

A reader never raises for one bad item: the item is skipped and counted in the status.
"""
from __future__ import annotations

import datetime as dt
import email.utils
import html
import re
import time
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit

from sources import net

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
RAW_TEXT_MAX = 300
TITLE_MAX = 240
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
# Indian PAN format (5 letters, 4 digits, 1 letter). SEBI recovery items print PANs of individuals:
# they are removed from the text this package stores, in any letter case (AS-81; the validator's pattern). The item's
# link is not changed: SEBI's own address would no longer open.
PAN_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{5}[0-9]{4}[A-Za-z](?![A-Za-z0-9])")


class ReaderError(Exception):
    """The source answered, but the reply could not be read as the expected format."""


# ---------- small helpers ----------
def redact(text: str) -> str:
    return PAN_RE.sub("[PAN removed]", text or "")


def plain_text(fragment: str) -> str:
    """HTML/escaped text -> one line of plain text."""
    if not fragment:
        return ""
    s = html.unescape(fragment)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).replace("​", "").strip()


def short(text: str, limit: int) -> str:
    text = redact(plain_text(text))
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def parse_date(text: str, naive_is_ist: bool = True) -> tuple[dt.datetime, bool]:
    """-> (aware datetime in IST, date_only). Raises ValueError if the text is not a date we know.

    Accepts RFC 822 ("Mon, 07 Dec 2026 11:40:00 +0530", zone optional), SEBI's
    "04 Dec, 2026 +0530", "07 Dec 2026 10:00:04", ISO 8601, and dd-mm-yyyy.
    A time without a zone is read as IST only when naive_is_ist is True."""
    s = (text or "").strip()
    if not s:
        raise ValueError("empty date")
    m = re.fullmatch(r"(\d{1,2})-(\d{1,2})-(\d{4})", s)
    if m:
        d, mo, y = map(int, m.groups())
        return dt.datetime(y, mo, d, tzinfo=IST), True
    m = re.fullmatch(r"([A-Za-z]{3,9}) (\d{1,2}), (\d{4})", s)               # RBI's list: "January 01, 2027"
    if m and m[1][:3].lower() in MONTHS:
        return dt.datetime(int(m[3]), MONTHS[m[1][:3].lower()], int(m[2]), tzinfo=IST), True
    m = re.fullmatch(r"(?:[A-Za-z]{3},\s*)?(\d{1,2})[ -]([A-Za-z]{3})[a-z]*,?[ -](\d{4})"
                     r"(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?\s*(GMT|UTC|IST|[+-]\d{4})?", s)
    if m:
        d, mon, y, hh, mm, ss, zone = m.groups()
        if mon.lower() not in MONTHS:
            raise ValueError(f"unknown month in {s!r}")
        if zone in (None, "IST"):
            if zone is None and not naive_is_ist:
                raise ValueError(f"date without time zone: {s!r}")
            tz = IST
        elif zone in ("GMT", "UTC"):
            tz = dt.timezone.utc
        else:
            sign = 1 if zone[0] == "+" else -1
            tz = dt.timezone(sign * dt.timedelta(hours=int(zone[1:3]), minutes=int(zone[3:5])))
        t = dt.datetime(int(y), MONTHS[mon.lower()], int(d), int(hh or 0), int(mm or 0), int(ss or 0), tzinfo=tz)
        return t.astimezone(IST), hh is None
    pm = re.fullmatch(r"(.*?\d{1,2}:\d{2}(?::\d{2})?)\s*([AP])\.?M\.?(.*)", s, re.I)
    if pm:                                      # audit 1 (R2): Python's reader drops "PM" without a word: 12 hours early
        t, date_only = parse_date((pm[1] + pm[3]).strip(), naive_is_ist)
        hh = int(re.findall(r"(\d{1,2}):\d{2}", pm[1])[0])
        if not 1 <= hh <= 12:
            raise ValueError(f"unknown date format: {s!r}")
        return t + dt.timedelta(hours=(12 if pm[2].upper() == "P" else 0) - (12 if hh == 12 else 0)), date_only
    try:
        t = email.utils.parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        t = None
    if t is None:
        try:
            t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError as e:
            raise ValueError(f"unknown date format: {s!r}") from e
    if t.tzinfo is None:
        if not naive_is_ist:
            raise ValueError(f"date without time zone: {s!r}")
        t = t.replace(tzinfo=IST)
    return t.astimezone(IST), False


def clean_link(link: str, allowed_hosts) -> str:
    """Return a https link on one of the source's own hosts, or raise ValueError.

    Repairs two recorded publisher quirks: SEBI's doubled "https://www.sebi.gov.in/https://..." prefix
    and IBBI's "//" inside the path. http:// is upgraded to https:// only for the source's own hosts."""
    s = (link or "").strip()
    m = re.match(r"https?://[^/]+/(https?://.*)$", s)
    if m:
        s = m.group(1)
    parts = urlsplit(s)
    host = (parts.hostname or "").lower()
    if host not in {h.lower() for h in allowed_hosts}:
        raise ValueError(f"link host {host!r} is not an official host of this source")
    if parts.scheme not in ("https", "http"):
        raise ValueError(f"not a web link: {s!r}")
    path = re.sub(r"/{2,}", "/", parts.path)
    # without a user name or password in front of the host (audit 1, R2)
    return urlunsplit(("https", host + (f":{parts.port}" if parts.port else ""), path, parts.query, ""))


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(el, name):
    for c in el:
        if _local(c.tag) == name:
            return "".join(c.itertext()).strip()         # audit 1 (R2): "Order on <b>Acme</b> Limited" whole
    return ""


def _category_from_link(link: str) -> str | None:
    """SEBI and RBI put the kind of document in the path (e.g. /enforcement/orders/)."""
    path = urlsplit(link).path.lower()
    for key in ("enforcement/orders", "enforcement/recovery-proceedings", "media-and-notifications/press-releases",
                "legal/circulars", "legal/regulations", "sebi_data/attachdocs", "pressreleasedisplay"):
        if key in path:
            return key
    return None


# ---------- parsers ----------
def parse_rss(body: str, cfg: dict) -> tuple[list[dict], dict]:
    """RSS 2.0 <item> or Atom <entry> -> (items, counts)."""
    text = (body or "").lstrip("﻿ \r\n\t")
    if not text.startswith("<"):
        raise ReaderError(f"not XML (starts {text[:40]!r})")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise ReaderError(f"XML parse error: {e}") from e
    if _local(root.tag) not in ("rss", "feed", "rdf"):
        raise ReaderError(f"not an RSS/Atom document (root <{_local(root.tag)}>)")
    nodes = [el for el in root.iter() if _local(el.tag) in ("item", "entry")]
    counts = {"items_total": len(nodes), "bad_date": 0, "bad_link": 0, "no_title": 0}
    items = []
    for el in nodes:
        title = plain_text(_child_text(el, "title"))
        if not title:
            counts["no_title"] += 1
            continue
        link = _child_text(el, "link")
        if not link:
            hrefs = [(c.get("rel") or "alternate", c.get("href")) for c in el if _local(c.tag) == "link" and c.get("href")]
            link = next((h for rel, h in hrefs if rel == "alternate"), hrefs[0][1] if hrefs else "")    # not the enclosure (R2)
        date_txt = _child_text(el, "pubdate") or _child_text(el, "updated") or _child_text(el, "published") \
            or _child_text(el, "date")
        try:
            link = clean_link(link, cfg.get("allowed_hosts", []))
        except ValueError:
            counts["bad_link"] += 1
            continue
        try:
            when, date_only = parse_date(date_txt, cfg.get("naive_dates_are_ist", False))
        except ValueError:
            counts["bad_date"] += 1
            continue
        desc = _child_text(el, "description") or _child_text(el, "summary") or _child_text(el, "content")
        items.append({
            "source": cfg["id"], "source_name": cfg.get("name", cfg["id"]), "source_kind": cfg.get("kind", "official"),
            "title": short(title, TITLE_MAX), "link": link, "published_ist": when.isoformat(),
            "date_only": date_only, "raw_text": short(desc, RAW_TEXT_MAX), "category": _category_from_link(link),
            "subject": None})
    return items, counts


class _TableParser(HTMLParser):
    """Collect every <tr> as a list of (cell text, [hrefs])."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self._row, self._cell, self._links = [], None, None, None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell, self._links = [], []
        elif tag == "a" and self._links is not None:
            href = dict(attrs).get("href")
            if href:
                self._links.append(href)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._row is not None and self._cell is not None:
            self._row.append((re.sub(r"\s+", " ", "".join(self._cell)).strip(), self._links))
            self._cell, self._links = None, None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


IBBI_COLUMNS = {"type": "type of pa", "date": "date of announcement", "debtor": "name of corporate debtor",
                "pa": "public announcement"}


def parse_ibbi_html(body: str, cfg: dict) -> tuple[list[dict], dict]:
    """IBBI public-announcement table -> (items, counts). Only the corporate debtor is used as the subject;
    applicant and insolvency-professional names (often private persons) are not stored."""
    p = _TableParser()
    p.feed(body or "")
    header_i, cols = None, {}
    for i, row in enumerate(p.rows):
        names = [c[0].lower() for c in row]
        if IBBI_COLUMNS["debtor"] in names and IBBI_COLUMNS["date"] in names:
            header_i = i
            cols = {k: names.index(v) for k, v in IBBI_COLUMNS.items() if v in names}
            break
    if header_i is None or set(cols) != set(IBBI_COLUMNS):
        raise ReaderError("IBBI table header not found (columns changed?)")
    rows = [r for r in p.rows[header_i + 1:] if len(r) > max(cols.values())]
    counts = {"items_total": len(rows), "bad_date": 0, "bad_link": 0, "no_title": 0}
    items = []
    for r in rows:
        typ, debtor = r[cols["type"]][0], r[cols["debtor"]][0]
        if not debtor or not typ:
            counts["no_title"] += 1
            continue
        try:
            when, date_only = parse_date(r[cols["date"]][0], True)
        except ValueError:
            counts["bad_date"] += 1
            continue
        hrefs = r[cols["pa"]][1]
        try:
            link = clean_link(urljoin(cfg.get("url") or "", hrefs[0]) if hrefs else cfg["url"], cfg.get("allowed_hosts", []))
        except ValueError:
            counts["bad_link"] += 1
            continue
        items.append({
            "source": cfg["id"], "source_name": cfg.get("name", cfg["id"]), "source_kind": cfg.get("kind", "official"),
            "title": short(f"{typ}: {debtor}", TITLE_MAX), "link": link, "published_ist": when.isoformat(),
            "date_only": date_only, "raw_text": short(f"{typ}. Corporate debtor: {debtor}.", RAW_TEXT_MAX),
            "category": typ.lower(), "subject": debtor})
    return items, counts


LONG_DATE = re.compile(r"[A-Z][a-z]{2,8} \d{1,2}, \d{4}")
VOID_TAGS = frozenset("area base br col embed hr img input link meta source track wbr".split())


class _ReleaseParser(HTMLParser):
    """RBI's list: one <li class="results__row"> for each release, with its date (class card__date) and its title (class card__title). The
    title is a link to the page of the release, or to a PDF, or no link at all (3 of the 50 rows of 2 Jan 2027). What the page holds only for
    screen readers (class sr-only) repeats the title in other words and is left out, and so is the size of a file (card__file-note)."""
    PARTS = {"card__date": "date", "card__title": "title"}
    SKIP = {"sr-only", "card__file-note"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self._open = [], []          # _open: [tag, what it is] of every element of the row that is open

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if tag == "li" and "results__row" in classes:
            self.rows.append({"date": "", "title": "", "href": None})
            self._open = []
        elif not self.rows or tag in VOID_TAGS:
            return
        part = "skip" if self.SKIP & set(classes) else next((self.PARTS[c] for c in classes if c in self.PARTS), None)
        self._open.append([tag, part])
        if tag == "a" and a.get("href") and any(p == "title" for _t, p in self._open):
            self.rows[-1]["href"] = a["href"]

    def handle_endtag(self, tag):
        at = next((n for n in range(len(self._open) - 1, -1, -1) if self._open[n][0] == tag), None)
        if at is not None:
            del self._open[at:]

    def handle_data(self, data):
        parts = [p for _t, p in self._open if p]
        if parts and "skip" not in parts:
            self.rows[-1][parts[-1]] += data


def parse_rbi_html(body: str, cfg: dict) -> tuple[list[dict], dict]:
    """One page of RBI's list of press releases -> (items, counts), in the order of the page. It gives a title and a date, no text. Every row
    is counted: one that cannot be read shows in the status. A release without a usable address of its own gets the address of the list."""
    p = _ReleaseParser()
    p.feed(body or "")
    if not p.rows:
        raise ReaderError("no press release found on RBI's list (page changed?)")
    counts = {"items_total": len(p.rows), "bad_date": 0, "bad_link": 0, "no_title": 0}
    items, hosts = [], cfg.get("allowed_hosts", [])
    for row in p.rows:
        title = plain_text(row["title"])
        if not title:
            counts["no_title"] += 1
            continue
        try:
            when, date_only = parse_date(row["date"].strip() if LONG_DATE.fullmatch(row["date"].strip()) else "", True)
        except ValueError:
            counts["bad_date"] += 1
            continue
        link = clean_link(cfg["url"].partition("?")[0], hosts)
        try:
            link = clean_link(urljoin(cfg["url"], row["href"] or link), hosts)
        except ValueError:
            pass
        items.append({
            "source": cfg["id"], "source_name": cfg.get("name", cfg["id"]), "source_kind": cfg.get("kind", "official"),
            "title": short(title, TITLE_MAX), "link": link, "published_ist": when.isoformat(),
            "date_only": date_only, "raw_text": "", "category": None, "subject": None})
    return items, counts


PARSERS = {"rss": parse_rss, "ibbi_html": parse_ibbi_html, "rbi_html": parse_rbi_html}


def parse(body: str, cfg: dict) -> tuple[list[dict], dict]:
    fmt = cfg.get("format")
    if fmt not in PARSERS:
        raise ReaderError(f"no parser for format {fmt!r}")
    return PARSERS[fmt](body, cfg)


# ---------- fetching ----------
MAX_PAGES = 12                    # 600 releases of RBI: about two months
SINCE_DAYS = 3                    # how far back a list in pages is read when nobody says what is stored


def _read_pages(cfg: dict, http, since: dt.date) -> tuple[list[dict], dict, str | None]:
    """A list in pages, newest first (cfg["page_url"] with {page}), read until a page ends with an item older than `since`: so nothing
    between the last read and this one is left out, however long the pause was. One page that fails fails the read: half a list would
    look like a whole one. -> (items, counts, note)."""
    out, seen, total, page, last = [], set(), {"items_total": 0, "bad_date": 0, "bad_link": 0, "no_title": 0}, 1, None
    while True:
        items, counts = parse(http(cfg["url"] if page == 1 else cfg["page_url"].format(page=page))[2], cfg)
        new = [i for i in items if (i["link"], i["title"], i["published_ist"]) not in seen]
        seen |= {(i["link"], i["title"], i["published_ist"]) for i in new}
        if page > 1 and not new:
            raise ReaderError(f"page {page} of the list holds nothing new (page changed?)")
        out += new
        total = {k: total[k] + counts[k] for k in total}
        if items:
            last = dt.datetime.fromisoformat(items[-1]["published_ist"]).date()
        if last and last < since:
            return [i for i in out if i["published_ist"][:10] >= since.isoformat()] or out, total, None
        if page == MAX_PAGES:
            return out, total, f"read back to {last} only, not to {since}: older releases may be missing"
        page += 1


def read_source(cfg: dict, *, http=None, clock=time.monotonic, now: dt.datetime | None = None, since: dt.date | None = None) -> tuple[list[dict], dict]:
    """Fetch and parse one configured source. Never raises: failures come back in the status. since: how far back a list in pages must
    be read (archive.read_since).

    status: {"status": ok|failed|disabled, "error", "items", "newest_ist", "elapsed_s", counts...}"""
    if not cfg.get("enabled"):
        return [], {"status": "disabled", "error": cfg.get("status_note") or "disabled in config", "items": 0}
    http = http or (lambda url: net.request(url, timeout=30, retries=1, backoff=3.0))
    t0, short_of = clock(), None
    today = (now or dt.datetime.now(IST)).astimezone(IST).date()
    try:
        if cfg.get("page_url"):
            items, counts, short_of = _read_pages(cfg, http, since or today - dt.timedelta(days=SINCE_DAYS))
        else:
            _status, _headers, body = http(cfg["url"])
            items, counts = parse(body, cfg)
    except (net.HttpError, ReaderError, *net.TRANSIENT, UnicodeDecodeError) as e:
        # whatever the transport raised (an injected reader may not wrap its errors): a status, never a crash
        return [], {"status": "failed", "error": f"{type(e).__name__}: {e}"[:300] if not isinstance(
            e, (net.HttpError, ReaderError)) else str(e)[:300], "items": 0, "elapsed_s": round(clock() - t0, 2)}
    newest = max((i["published_ist"] for i in items), default=None,
                 key=lambda s: dt.datetime.fromisoformat(s))
    skipped = counts["bad_date"] + counts["bad_link"] + counts["no_title"]
    err = None
    if skipped:
        err = (f"{skipped} item(s) skipped (bad date {counts['bad_date']}, bad link {counts['bad_link']}, "
               f"no title {counts['no_title']})")
    if not counts["items_total"]:               # audit 1 (R2): these lists are never empty: nothing was read, and the page says so
        err = "the source answered with an empty list"
    if not items:
        return [], {"status": "failed", "error": err, "items": 0, **counts, "elapsed_s": round(clock() - t0, 2)}
    err = "; ".join(x for x in (short_of, err) if x) or None
    # last audit 1 (LA01-15): a list whose newest item is old may stand still, and nobody would see the new ones
    limit = cfg.get("still_after_days")
    age = (today - dt.datetime.fromisoformat(newest).astimezone(IST).date()).days
    if limit and age > limit:
        err = "; ".join(x for x in (f"the newest item is of {newest[:10]}, {age} days old: the list may stand still, newer orders would be missing", err) if x)
    return items, {"status": "ok", "error": err, "items": len(items), "newest_ist": newest, **counts,
                   "elapsed_s": round(clock() - t0, 2)}


def read_all(config: dict, *, http=None, now: dt.datetime | None = None, since: dict | None = None) -> tuple[list[dict], dict]:
    """Read every configured source -> (all items, {source id: status}). since: {source id: day} for the lists in pages."""
    out, status = [], {}
    for cfg in config.get("sources", []):
        items, st = read_source(cfg, http=http, now=now, since=(since or {}).get(cfg["id"]))
        out.extend(items)
        status[cfg["id"]] = st
    return out, status
