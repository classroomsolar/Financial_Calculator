"""Which uploaded PDF is which paper, for which day (claude_session mode, stdlib + pypdf).

The daily Claude scheduled task downloads the PDFs from Sir's Drive folder with its Google Drive
connector (his own login) into a folder under /tmp. No code here talks to Drive or any network.

Paper codes (contract C1): FE = Financial Express, ET = Economic Times, Mint = Mint,
BS = Business Standard. "MINT" is retired.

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


def upload_order(f: dict):
    return (f.get("createdTime") or "", f.get("name") or "")


def identify(files: list[dict], today: dt.date, papers_cfg: dict) -> dict:
    """-> {"papers": {FE: {"status": FOUND|MISSING|AMBIGUOUS, "files": [...], "note"}...}, "ignored": [{name, reason}]}.

    files: [{"name", "createdTime", ...}]. Every file of a paper for today is kept, in upload order."""
    pats = {p: [re.compile(x, re.I) for x in c["patterns"]] for p, c in papers_cfg.items()}
    out = {p: {"status": "MISSING", "files": [], "note": None} for p in papers_cfg}
    ignored = []
    for f in sorted(files, key=upload_order):
        name = f.get("name") or ""
        hits = [p for p, ps in pats.items() if any(r.search(name) for r in ps)]
        if not hits:
            ignored.append({"name": name[:80], "reason": "no paper name pattern matched"})
            continue
        ds = dates_in_name(name)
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
    return {"papers": out, "ignored": ignored}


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
