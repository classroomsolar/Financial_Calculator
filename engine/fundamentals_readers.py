"""Small standard-library readers for the Step 3A fundamentals / lender-type sources.

Plain words: the official sources come as an HTML page, a PDF or an Excel (.xlsx) file. These
helpers turn each reply into plain text, links or table rows, and match company names in them,
without any third-party package. They never invent a value: a reply they cannot read gives an
explicit error, and a name they cannot match stays unmatched.

Used by engine/fundamentals_build.py (CLI); the GitHub probe that used it too was deleted on 24 Dec 2026 (G295).
"""
from __future__ import annotations

import html
import io
import re
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile

HUMAN_CHECK = re.compile(r"testing whether you are a human|what code is in the image|captcha|"
                         r"unauthori[sz]ed access|request rejected|access denied", re.I)


class ReadError(Exception):
    """The reply is not what the source should give (human-check page, wrong format, empty)."""


# ---------------------------------------------------------------- names
_SUFFIXES = re.compile(r"\b(ltd|limited|pvt|private|co|corp|corporation|company|the)\b")


def norm_name(name: str) -> str:
    """'Jammu & Kashmir Bank Ltd.' -> 'jammu and kashmir bank'. For matching only, never for display.
    Keeps 'corporation' distinctions out on purpose: RBI and niftyindices spell suffixes differently."""
    s = html.unescape(name or "").lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = _SUFFIXES.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


def find_names(text_or_rows, names: list[str]) -> dict[str, list]:
    """Exact match of normalised names.
    text_or_rows: a plain text (str) -> {name: [matched line]} where the normalised name occurs as
    a whole-word run in a normalised line; or a list of rows (list[list[str]]) -> {name: [row]}
    where some cell normalises to exactly the name. Unmatched names are absent from the result."""
    want = {n: norm_name(n) for n in names if norm_name(n)}
    out: dict[str, list] = {}
    if isinstance(text_or_rows, str):
        for line in text_or_rows.splitlines():
            nl = " " + norm_name(line) + " "
            for n, k in want.items():
                if f" {k} " in nl:
                    out.setdefault(n, []).append(line.strip()[:200])
        return out
    for row in text_or_rows:
        cells = {norm_name(str(c)) for c in row if c not in (None, "")}
        for n, k in want.items():
            if k in cells:
                out.setdefault(n, []).append(row)
    return out


# ---------------------------------------------------------------- HTML
def check_not_human_check(body: str) -> None:
    head = body[:20000]
    if HUMAN_CHECK.search(head):
        raise ReadError("human-check / access-denied page instead of data")


def html_text(body: str) -> str:
    """Visible text of an HTML page, one block per line."""
    check_not_human_check(body)
    s = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", body)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d|td|th|table)>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    lines = [re.sub(r"[ \t\r\f\v\xa0]+", " ", ln).strip() for ln in s.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def html_links(body: str, base_url: str, pattern: str | None = None) -> list[dict]:
    """[{url, text}] of <a href> links (absolute https URLs), filtered by a regex on the URL path."""
    check_not_human_check(body)
    rx = re.compile(pattern) if pattern else None
    out, seen = [], set()
    for m in re.finditer(r"(?is)<a\b[^>]*href\s*=\s*[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", body):
        href = html.unescape(m.group(1)).strip()
        if href.lower().startswith(("javascript:", "mailto:", "#")):
            continue
        url = urllib.parse.urljoin(base_url, href)
        if not url.startswith("https://"):
            continue
        path = urllib.parse.urlsplit(url).path
        if rx and not rx.search(path):
            continue
        if url in seen:
            continue
        seen.add(url)
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))).strip()
        out.append({"url": url, "text": text[:160]})
    return out


# ---------------------------------------------------------------- PDF / XLSX
def is_pdf(data: bytes) -> bool:
    return data[:5] == b"%PDF-"


_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _col_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref or "A").group(0)
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def xlsx_sheets(data: bytes, max_rows: int | None = None) -> dict[str, list[list[str]]]:
    """{sheet name: rows of cell strings} from an .xlsx file (Office Open XML), stdlib only.
    Numbers are returned as their stored text (no float conversion: callers check units)."""
    if data[:2] != b"PK":
        raise ReadError("not an .xlsx file (no ZIP signature)")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise ReadError(f"broken .xlsx: {e}") from e
    names = set(z.namelist())
    shared: list[str] = []
    if "xl/sharedStrings.xml" in names:
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in root.findall("m:si", _NS):
            shared.append("".join(t.text or "" for t in si.iter(f"{{{_NS['m']}}}t")))
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = {}
    if "xl/_rels/workbook.xml.rels" in names:
        for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")):
            rels[r.get("Id")] = r.get("Target")
    out = {}
    for i, sh in enumerate(wb.findall("m:sheets/m:sheet", _NS), start=1):
        target = rels.get(sh.get(_REL)) or f"worksheets/sheet{i}.xml"
        target = target.lstrip("/")
        path = target if target.startswith("xl/") else "xl/" + target
        if path not in names:
            continue
        rows = []
        root = ET.fromstring(z.read(path))
        for row in root.iter(f"{{{_NS['m']}}}row"):
            cells: dict[int, str] = {}
            for c in row.findall("m:c", _NS):
                t = c.get("t")
                v = c.find("m:v", _NS)
                if t == "s" and v is not None:
                    val = shared[int(v.text)]
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(f"{{{_NS['m']}}}t"))
                else:
                    val = v.text if v is not None and v.text is not None else ""
                cells[_col_index(c.get("r"))] = val.strip()
            if cells:
                width = max(cells) + 1
                rows.append([cells.get(j, "") for j in range(width)])
            if max_rows and len(rows) >= max_rows:
                break
        out[sh.get("name")] = rows
    if not out:
        raise ReadError(".xlsx has no readable sheet")
    return out


def header_row(rows: list[list[str]], must_have: tuple[str, ...]) -> int | None:
    """Index of the first row whose cells contain every word in must_have (case-insensitive)."""
    for i, r in enumerate(rows[:50]):
        joined = " | ".join(r).lower()
        if all(w.lower() in joined for w in must_have):
            return i
    return None
