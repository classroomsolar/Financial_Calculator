"""Which uploaded PDF is which paper, for which day (claude_session mode, stdlib + pypdf).

The daily Claude scheduled task downloads the PDFs from Jay's Drive folder with its Google Drive
connector (his own login) into a folder under /tmp. No code here talks to Drive or any network.

Paper codes (contract C1): FE = Financial Express, ET = Economic Times, Mint = Mint,
BS = Business Standard. "MINT" is retired.

Extra sources (Jay, 9 Dec 2026): any other PDF of the day in the same folder (a magazine, a special
report) is read too. It is NOT one of the four newspapers (contract C1 keeps exactly FE, ET, Mint, BS
for them); it gets its own code MAG1 .. MAG9, assigned in upload order of each source's first file.
Files whose names give the same slug (the name with dates, numbers, part/edition words and the
extension removed, e.g. "Business Today 07-12-2026 part 2.pdf" -> "business-today") are parts of one
extra source and are numbered on in upload order, like the parts of a paper. An extra code never
collides with a paper code (pattern ^MAG[1-9]$). A tenth extra source is listed as ignored.

identify(): a file belongs to today when the date in its name is today; a name without a date
falls back to the upload time (Drive createdTime, else the local file time) in IST. A name that
matches two papers is AMBIGUOUS. EVERY file of a paper for the day is kept (parts, supplements),
in upload order; exact duplicates are removed later by session_mode.prepare, once the PDFs are
opened (same size AND same page count AND same first-page text hash).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import re

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
PAPERS = ["FE", "ET", "Mint", "BS"]
DISPLAY = {"FE": "Financial Express", "ET": "Economic Times", "Mint": "Mint", "BS": "Business Standard"}
MAX_EXTRA = 9
EXTRA_CODES = [f"MAG{i}" for i in range(1, MAX_EXTRA + 1)]
EXTRA_CODE_RE = re.compile(r"^MAG[1-9]$")
# a supplement of a main paper (same pattern as SUPPLEMENT_RE in tools/apps_script/gemini_reader.gs; a test compares)
SUPPLEMENT_RE = re.compile(r"\b(wealth|magazine|supplement|weekend|lounge|brunch|panache|pullout|special edition)\b", re.I)
SOURCE_CODE_RE = re.compile(r"^(?:FE|ET|Mint|BS|MAG[1-9])$")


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


def _created_ist(f: dict) -> dt.date | None:
    t = f.get("createdTime")
    try:
        return dt.datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone(IST).date() if t else None
    except ValueError:
        return None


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


def upload_order(f: dict):
    return (f.get("createdTime") or "", f.get("name") or "")


def identify(files: list[dict], today: dt.date, papers_cfg: dict, *, extras: bool = True) -> dict:
    """-> {"papers": {FE: {"status": FOUND|MISSING|AMBIGUOUS, "files": [...], "note"}...},
           "extras": [{"code": "MAG1", "slug", "name", "files": [...]}...], "ignored": [{name, reason}]}.

    files: [{"name", "createdTime", ...}]. Every file of a paper for today is kept, in upload order.
    A PDF of today that matches no paper pattern is an extra source (extras=False lists it as ignored)."""
    pats = {p: [re.compile(x, re.I) for x in c["patterns"]] for p, c in papers_cfg.items()}
    out = {p: {"status": "MISSING", "files": [], "note": None} for p in papers_cfg}
    ignored = []
    groups: dict = {}                                  # slug -> extra source (insertion = upload order)
    for f in sorted(files, key=upload_order):
        name = f.get("name") or ""
        hits = [p for p, ps in pats.items() if any(r.search(name) for r in ps)]
        ds = dates_in_name(name)
        if not hits:
            if not extras:
                ignored.append({"name": name[:80], "reason": "no paper name pattern matched"})
                continue
            if len(ds) > 1:
                ignored.append({"name": name[:80], "reason": "more than one date in the name (not a paper; extra "
                                                            "source not read)"})
                continue
            day = next(iter(ds)) if ds else _created_ist(f)
            basis = "name" if ds else "upload time"
            if day != today:
                ignored.append({"name": name[:80], "reason": f"no paper name pattern matched and not today "
                                                            f"({basis} date {day})"})
                continue
            slug = extra_slug(name)
            if slug not in groups:
                if len(groups) >= MAX_EXTRA:
                    ignored.append({"name": name[:80], "reason": f"more than {MAX_EXTRA} extra sources today"})
                    continue
                groups[slug] = {"code": EXTRA_CODES[len(groups)], "slug": slug, "name": extra_display(slug),
                                "files": []}
            groups[slug]["files"].append({**f, "date_basis": basis})
            continue
        if len(ds) > 1:
            ignored.append({"name": name[:80], "reason": "more than one date in the name"})
            continue
        day = next(iter(ds)) if ds else _created_ist(f)
        basis = "name" if ds else "upload time"
        if day != today:
            ignored.append({"name": name[:80], "reason": f"not today ({basis} date {day})"})
            continue
        if len(hits) > 1:
            for p in hits:
                if out[p]["status"] == "MISSING":
                    out[p]["status"] = "AMBIGUOUS"
                    out[p]["note"] = f"a file name matched {'+'.join(hits)}; not read - rename it"
            ignored.append({"name": name[:80], "reason": "matches " + "+".join(hits)})
            continue
        p = hits[0]
        out[p]["status"] = "FOUND"
        out[p]["files"].append({**f, "date_basis": basis})
    return {"papers": out, "extras": list(groups.values()), "ignored": ignored}


# ---------------------------------------------------------------- PDF helpers (pypdf)
def page_texts(pdf_bytes: bytes) -> dict[int, str]:
    """1-based page number -> extracted text ('' when the page is a scanned image or unreadable).
    Raises when the file itself cannot be opened as a PDF."""
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(pdf_bytes))
    out = {}
    for i, page in enumerate(reader.pages, start=1):
        try:
            out[i] = page.extract_text() or ""
        except Exception:      # a broken page must not stop the run; it counts as no text
            out[i] = ""
    if not out:
        raise ValueError("PDF has no pages")
    return out


def duplicate_key(pdf_bytes: bytes, texts: dict[int, str]) -> tuple:
    """Exact-duplicate test: same size AND same page count AND same first-page text hash."""
    first = " ".join((texts.get(1) or "").split())
    return (len(pdf_bytes), len(texts), hashlib.sha256(first.encode("utf-8")).hexdigest())
