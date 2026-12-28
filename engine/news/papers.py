"""Paper codes, the date rules for file names, and the names of extra sources (stdlib only).

Paper codes (contract C1): FE = Financial Express, ET = Economic Times, Mint = Mint, BS = Business Standard.
Any other PDF of the day (a magazine, a special report) is an extra source with a code MAG1 .. MAG9; files whose
names give the same slug are parts of one source. The Gemini reader (tools/apps_script/gemini_reader.gs) finds the
files in Drive; gemini_import.py uses the rules here to check that a file is of the day it claims.
"""
from __future__ import annotations

import datetime as dt
import re

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
PAPERS = ["FE", "ET", "Mint", "BS"]
EXTRA_CODE_RE = re.compile(r"^MAG[1-9]$")
# a supplement of a main paper (same pattern as SUPPLEMENT_RE in tools/apps_script/gemini_reader.gs; a test compares)
SUPPLEMENT_RE = re.compile(r"\b(wealth|magazine|supplement|weekend|lounge|brunch|panache|pullout|special edition)\b", re.I)


def is_extra_code(code) -> bool:
    return isinstance(code, str) and bool(EXTRA_CODE_RE.match(code))

_MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
_SEP = r"[-_. ]?"
# audit #2 D14: a real month name only ("12 Market 26" is no date in March); the same list runs in gemini_reader.gs
_MONTH_NAME = (r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|"
               r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?![a-z])")


def _mk(y, m, d):
    try:
        y = int(y)
        y = y + 2000 if y < 100 else y
        out = dt.date(y, int(m), int(d))
        return out if 2020 <= out.year <= 2099 else None
    except ValueError:
        return None


def dates_in_name(name: str) -> set[dt.date]:
    n = name.lower()
    found = set()
    for y, m, d in re.findall(rf"(?<!\d)(20\d\d){_SEP}(\d\d){_SEP}(\d\d)(?!\d)", n):
        found.add(_mk(y, m, d))
    for d, m, y in re.findall(rf"(?<!\d)(\d\d){_SEP}(\d\d){_SEP}(20\d\d)(?!\d)", n):
        found.add(_mk(y, m, d))
    mon = _MONTH_NAME
    for d, m, y in re.findall(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?{_SEP}{mon}[-_., ]*(20\d\d|\d\d)(?!\d)", n):
        found.add(_mk(y, _MONTHS[m[:3]], d))
    for m, d, y in re.findall(rf"(?<![a-z]){mon}{_SEP}(\d{{1,2}})(?:st|nd|rd|th)?[-_., ]*(20\d\d)(?!\d)", n):
        found.add(_mk(y, _MONTHS[m[:3]], d))
    found.discard(None)
    return found


def edition_dates(name: str, today: dt.date) -> set[dt.date]:
    """05-3: the dates in a file name as Jay's sources really write them: any signs between the numbers
    ('21<12<2026' with odd brackets, '19--12') and, when no full date is there, day and month alone ('ET-Delhi 20-12.pdf' = the
    year that brings it nearest to today). The same rule runs in tools/apps_script/gemini_reader.gs (editionDates_)."""
    n = re.sub(r"[^a-z0-9]+", "-", re.sub(r"\.pdf$", "", (name or "").lower()))
    ds = dates_in_name(n)
    if ds:
        return ds
    pairs = [(d, m) for d, m in re.findall(r"(?<!\d)(\d\d)-(\d\d)(?!-?\d)", n)]
    pairs += [(d, _MONTHS[m[:3]]) for d, m in re.findall(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th)?-?" + _MONTH_NAME + r"(?!-?\d)", n)]
    out = set()
    for d, m in pairs:
        near = [x for y in (today.year - 1, today.year, today.year + 1) if (x := _mk(y, m, d))]
        if near:
            out.add(min(near, key=lambda x: abs((x - today).days)))
    return out


def edition_check(name: str, printed: list, date: str, *, extra: bool = False) -> tuple[str, str | None]:
    """05-3: is this file today's edition? -> ("OK" | "OLD" | "DOUBT", why). printed = the issue dates the reader read
    on the pages (YYYY-MM-DD). OLD = the file name, or without a date in the name the page headers, say an earlier
    day: not today's edition, its facts are not used. DOUBT = PARTIAL with the reason. extra = a supplement or
    magazine: its issue date may lie ahead (ET Wealth 21-27 Dec), so only an earlier date counts against it."""
    today = dt.date.fromisoformat(date)
    ds = edition_dates(name, today)
    pr = sorted({x for x in printed or [] if isinstance(x, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", x)})
    if ds and max(ds) < today:
        return "OLD", f"the file name says {max(ds)}"
    if extra:
        if ds:
            return "OK", None
        if not pr:
            return "DOUBT", "no date in the file name and none read on the pages"
        return ("DOUBT", f"the pages say {pr[-1]}") if pr[-1] < date else ("OK", None)
    named = ds == {today}
    if not pr:
        return ("OK", None) if named else ("DOUBT", "no date of today in the file name and none read on the pages")
    if pr == [date] or (named and date in pr):
        return "OK", None
    if not named and pr[-1] < date:
        return "OLD", f"the page headers say {pr[-1]}"
    return "DOUBT", "the page headers say " + ", ".join(pr)


_MONTH_WORDS = {"jan", "january", "feb", "february", "mar", "march", "apr", "april", "may", "jun", "june", "jul",
                "july", "aug", "august", "sep", "sept", "september", "oct", "october", "nov", "november", "dec",
                "december"}
_NOISE_WORDS = {"pdf", "part", "pt", "edition", "ed", "issue", "vol", "volume", "no", "copy", "page", "pages",
                "supplement", "final", "new", "telegram"}


def extra_slug(name: str) -> str:
    """File name -> the slug that groups the files of one extra source ('extra' when nothing is left)."""
    stem = re.sub(r"\.pdf$", "", name or "", flags=re.I).lower()
    toks = re.split(r"[^a-z0-9]+", stem)
    keep = [t for t in toks if t and not re.fullmatch(r"\d+(?:st|nd|rd|th)?", t) and t not in _MONTH_WORDS
            and t not in _NOISE_WORDS and not re.fullmatch(r"(?:p|pt|part|v|vol|no)\d+", t)]
    return "-".join(keep)[:40].strip("-") or "extra"


def extra_display(slug: str) -> str:
    return " ".join(w.capitalize() for w in slug.split("-"))[:60]
