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
SOURCE_CODE_RE = re.compile(r"^(?:FE|ET|Mint|BS|MAG[1-9])$")


def is_extra_code(code) -> bool:
    return isinstance(code, str) and bool(EXTRA_CODE_RE.match(code))

_MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
_SEP = r"[-_. ]?"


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
    mon = "(" + "|".join(_MONTHS) + ")[a-z]*"
    for d, m, y in re.findall(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?{_SEP}{mon}[-_., ]*(20\d\d|\d\d)(?!\d)", n):
        found.add(_mk(y, _MONTHS[m], d))
    for m, d, y in re.findall(rf"(?<![a-z]){mon}{_SEP}(\d{{1,2}})(?:st|nd|rd|th)?[-_., ]*(20\d\d)(?!\d)", n):
        found.add(_mk(y, _MONTHS[m], d))
    found.discard(None)
    return found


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
