"""GR-2 (plan item 4, gap G169; register D95, D96, D100): the Gemini reader's facts files -> branch news-facts.

The Gemini reader (tools/apps_script/gemini_reader.gs, Jay's own Apps Script) writes one `<file>.gemini.json` per
newspaper PDF and, when its timer stops, a day manifest `gemini_day_<date>.json`. It shares those files VIEW-ONLY
by link and dispatches the `gemini-import` workflow with the manifest's file ID. This module, run by that
workflow on the GitHub runner:

  download  fetches the manifest and every facts file it names through the public share link
            (https://drive.google.com/uc?export=download&id=<file id>; the redirect host drive.usercontent.google.com
            is the only other host accepted). No Drive API, no key, no sign-in: a file that is not shared by link
            answers with a sign-in page and is reported "not shared", never guessed.
  convert   turns them into the news-facts schema (engine/news/schema.json facts_file, mode gemini_script):
            every item is checked against the schema one by one (facts.check_chunk), names are resolved to NSE
            symbols (aliases.csv + the symbol master; unknown stays UNRESOLVED), printed numbers parsed, every
            item labelled source.reader = "gemini" (D96). Pages that were not read (unread blocks, a file that
            did not download, a TOO_BIG file) are listed as not read - nothing is guessed.
  copy check  page text never reaches the runner (the PDFs stay in Jay's Drive), so the 12-word run check
            against the paper cannot be done here. What can be done is done (D100): a QUOTED run of more than
            12 words is taken as copied paper text and the summary is removed (a short field is cut to 12
            words); a summary is at most 40 words. The status is NO_PAPER_TEXT, which never counts as grounded:
            engine/redflags/rules.py keeps every Gemini red flag SUSPECTED until an NSE filing confirms it.
  publish   to branch news-facts. Until the switch (GR-4, news_reader.json mode gemini_script) the files go to
            gemini/<date>/ with gemini/runs.log, beside the Claude reader's edition, which stays untouched for
            the GR-3 comparison; after the switch they are the edition (<date>/facts_<date>.json, runs.log).
  run       all of the above; writes morning_dispatch=yes|no for the workflow. The morning run is dispatched
            only after the switch - until then the Claude reader dispatches it (D100).

  python engine/news/gemini_import.py run --date D --manifest-id ID --out DIR [--publish] [--github-output F]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))
REPO = ENGINE.parent

from news import branch_fetch, facts, number_checks, output, papers as paperlib, themes, validate  # noqa: E402
from news.resolver import Resolver, SectorMap, from_config as resolver_from_config, norm  # noqa: E402
from decision import calendar as cal  # noqa: E402
from ops import nodeploy  # noqa: E402
from ops.day_times import T  # noqa: E402
from sources import net  # noqa: E402

IST = paperlib.IST
PAPERS = paperlib.PAPERS
MODE = "gemini_script"
READER = "gemini"
SHARE_URL = "https://drive.google.com/uc?export=download&id="
ALLOWED_HOSTS = {"drive.google.com", "drive.usercontent.google.com"}
FILE_ID = re.compile(r"[A-Za-z0-9_-]{20,120}")
MAX_BYTES = 8_000_000
TIMEOUT_S = 60
# 05-4: a network error, HTTP 429 / 5xx or the 'not shared yet' web page is tried again after these waits; all the
# downloads of a day together stop retrying after DOWNLOAD_BUDGET_S (the job is stopped at 15 minutes).
RETRY_WAITS_S = (5, 15, 30)
DOWNLOAD_BUDGET_S = 420
PRE_SWITCH_DIR = "gemini"
QUOTE_RE = re.compile(r"\"([^\"]+)\"|“([^”]+)”|‘([^’]+)’|«([^»]+)»")
SHORT_REQUIRED = ("market_text", "subject_text", "company_text", "action_text", "name", "value_text")
NO_TEXT_NOTE = "Gemini reader: no stored page text, so copied runs are checked only inside quotes"
# AR-N43 (Check 2, D100 (3)): limits for the day manifest. GS_MAX_PAGES = `var MAX_PAGES` in
# tools/apps_script/gemini_reader.gs (a test reads the script and keeps the two equal); a file's total_pages above
# twice that (an over-50 MB PDF cut in parts) is not believed.
GS_MAX_PAGES = 1000
MAX_TOTAL_PAGES = 2 * GS_MAX_PAGES
MAX_FILE_INDEX = 99
# RU-1 G258: a paper the script left unread because the Gemini server was busy (5xx / high demand / timeout)
BUSY_CODE = "GEMINI_BUSY"


class GeminiImportError(Exception):
    pass


# ---------------------------------------------------------------- download (share link only)
def download_url(file_id: str) -> str:
    if not isinstance(file_id, str) or not FILE_ID.fullmatch(file_id):
        raise GeminiImportError(f"not a Drive file ID: {str(file_id)[:40]!r}")
    return SHARE_URL + file_id


def http_get(url: str) -> tuple[str, bytes]:
    """GET through the share link; follows redirects. -> (final URL, body bytes, at most MAX_BYTES + 1)."""
    req = urllib.request.Request(url, headers={"User-Agent": "MarketMind-gemini-import"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:          # noqa: S310 - https share link only
        return r.geturl(), r.read(MAX_BYTES + 1)


class _NotShared(GeminiImportError):
    """Drive answered with a web page: not shared by link, or the sharing has not taken effect yet."""


def fetch_json(file_id: str, *, http=None, sleep=None, deadline: float | None = None) -> dict:
    """One shared file as JSON. A fault that can pass by itself is tried again (05-4); every failure that is left
    is a GeminiImportError, so one bad file costs one paper and never the whole import."""
    url = download_url(file_id)
    for wait in (*RETRY_WAITS_S, None):
        try:
            return _fetch_once(file_id, url, http or http_get)
        except urllib.error.HTTPError as e:
            err: Exception = GeminiImportError(f"file {file_id[:8]}... HTTP {e.code} from Drive")
            if e.code != 429 and e.code < 500:
                raise err from e
        except _NotShared as e:
            err = e
        except net.TRANSIENT as e:
            err = GeminiImportError(f"file {file_id[:8]}... {type(e).__name__}: {str(e)[:120]}")
        if wait is None or (deadline is not None and time.monotonic() + wait > deadline):
            raise err
        (sleep or time.sleep)(wait)
    raise AssertionError("not reached")


def _fetch_once(file_id: str, url: str, http) -> dict:
    final, body = http(url)
    host = (urllib.parse.urlsplit(final).hostname or "").lower()
    if urllib.parse.urlsplit(final).scheme != "https" or host not in ALLOWED_HOSTS:
        raise GeminiImportError(f"the share link went to {host or '?'}, which is not a Google Drive download host")
    if len(body) > MAX_BYTES:
        raise GeminiImportError(f"file {file_id[:8]}... is larger than {MAX_BYTES // 1_000_000} MB")
    text = body.decode("utf-8", errors="replace").lstrip("﻿")
    if text.lstrip()[:1] == "<":
        raise _NotShared(f"file {file_id[:8]}... is not shared by link (Drive answered with a web page)")
    try:
        doc = json.loads(text)
    except ValueError:
        raise GeminiImportError(f"file {file_id[:8]}... is not JSON") from None
    if not isinstance(doc, dict):
        raise GeminiImportError(f"file {file_id[:8]}... is not a JSON object")
    return doc


def download_day(manifest_id: str, date: str, out_dir, *, http=None) -> tuple[dict, dict, list[str]]:
    """-> (manifest, {facts file id: doc}, errors). A manifest that cannot be read raises GeminiImportError;
    a facts file that cannot be read is an error line (its paper is then FAILED, never guessed)."""
    deadline = time.monotonic() + DOWNLOAD_BUDGET_S
    man = fetch_json(manifest_id, http=http, deadline=deadline)
    if man.get("kind") != "gemini_day_manifest" or man.get("date") != date:
        raise GeminiImportError(f"the manifest is not the Gemini day manifest of {date} "
                                f"(kind {man.get('kind')!r}, date {man.get('date')!r})")
    if not isinstance(man.get("papers"), list):
        raise GeminiImportError("the manifest has no papers list")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"gemini_day_{date}.json").write_text(json.dumps(man, indent=1, ensure_ascii=False), encoding="utf-8")
    docs, errors = {}, []
    for p in man["papers"]:
        fid = p.get("facts_file_id") if isinstance(p, dict) else None
        if not fid:
            continue
        try:
            docs[fid] = fetch_json(fid, http=http, deadline=deadline)
        except GeminiImportError as e:
            errors.append(f"{p.get('code')} #{p.get('file_index')}: {e}")
    return man, docs, errors


# ---------------------------------------------------------------- copy check without page text (D100)
def _words(text: str) -> list[str]:
    return str(text or "").split()


def quoted_run(text: str | None, max_run: int) -> int:
    """The longest quoted span (in words) inside text; 0 when none."""
    best = 0
    for m in QUOTE_RE.finditer(str(text or "")):
        span = next(g for g in m.groups() if g is not None)
        best = max(best, len(_words(span)))
    return best


JSON_DEBRIS = re.compile(r'\s*(?:"?\s*\}\s*[{,\]]|\{\s*"|"\s*,\s*"[a-z_]+"\s*:).*$', re.S)      # 05-23


def cut_debris(text: str) -> str:
    """'CPI (YoY)}{"unused":null}' -> 'CPI (YoY)': broken answer syntax is not printed text (same rule in the script)."""
    return JSON_DEBRIS.sub("", text)


def copy_check(fact: dict, cfg: dict) -> dict:
    """Apply the copy rules that are possible without page text to one fact IN PLACE; -> its copy_check record."""
    max_words = int(cfg.get("max_summary_words", 40))
    max_run = int(cfg.get("max_run_words", 12))
    notes = []
    for k, v in list(fact.items()):
        if isinstance(v, str) and (c := cut_debris(v)) != v:
            fact[k] = c or ("?" if k in SHORT_REQUIRED else None)
            notes.append(f"{k}: broken JSON text cut")
    for k, v in list(fact.items()):
        if k == "summary" or not isinstance(v, str):
            continue
        n = quoted_run(v, max_run)
        if n > max_run:
            fact[k] = " ".join(_words(v)[:max_run]) if k in SHORT_REQUIRED else None
            notes.append(f"{k} shortened: quoted run of {n} words")
    s = fact.get("summary")
    if not s:
        return {"status": "NO_SUMMARY", "words": 0, "detail": "; ".join(notes)[:200] or None}
    n = quoted_run(s, max_run)
    if n > max_run:
        fact["summary"] = None
        notes.append(f"summary removed: a quoted run of {n} words (more than {max_run}) is taken as copied paper text")
        return {"status": "REMOVED_COPY_RUN", "words": 0, "detail": "; ".join(notes)[:200]}
    w = _words(s)
    if len(w) > max_words:
        fact["summary"] = " ".join(w[:max_words]).rstrip(",;:-")
        notes.append(f"summary trimmed from {len(w)} to {max_words} words")
    notes.append(NO_TEXT_NOTE)
    return {"status": "NO_PAPER_TEXT", "words": min(len(w), max_words), "detail": "; ".join(notes)[:200]}


# ---------------------------------------------------------------- convert
def _csv_rows(path: Path) -> list[dict]:
    import csv
    with Path(path).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def make_resolver(cfg: dict, repo: Path = REPO) -> Resolver:
    """NF-2: the one resolver of every reader path (news.resolver.from_config)."""
    return resolver_from_config(cfg, repo)


def _ranges(nums) -> str:
    nums = sorted(set(nums))
    out, i = [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(str(nums[i]) if i == j else f"{nums[i]}-{nums[j]}")
        i = j + 1
    return ", ".join(out)


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _entry_problem(e: dict) -> str | None:
    """AR-N43: one manifest paper entry's types and keys (as dayManifest_ writes them). -> reason or None."""
    fi = e.get("file_index")
    if not _is_int(fi) or not 1 <= fi <= MAX_FILE_INDEX:
        return f"file_index {str(fi)[:20]!r} is not a whole number from 1 to {MAX_FILE_INDEX}"
    for k in ("file_name", "status", "error", "facts_file_id"):
        if e.get(k) is not None and not isinstance(e.get(k), str):
            return f"{k} is not text"
    tp = e.get("total_pages")
    if tp is not None and (not _is_int(tp) or not 0 <= tp <= MAX_TOTAL_PAGES):
        return f"total_pages {str(tp)[:20]} is not a whole number from 0 to {MAX_TOTAL_PAGES}"
    return None


def _block_problem(b: dict) -> str | None:
    """AR-N43: one unread block (listUnread_: first and last both null for a whole file, else both page numbers)."""
    f, last = b.get("first"), b.get("last")
    for k in ("file", "reason"):
        if b.get(k) is not None and not isinstance(b.get(k), str):
            return f"unread block {k} is not text"
    if f is None and last is None:
        return None
    if not (_is_int(f) and _is_int(last)):
        return f"unread block first/last {str(f)[:12]}/{str(last)[:12]} are not both page numbers"
    if not 1 <= f <= last <= MAX_TOTAL_PAGES:
        return f"unread block pages {f}-{last} are not within 1-{MAX_TOTAL_PAGES}"
    return None


def _doc_problem(doc: dict, entry: dict, date: str) -> str | None:
    if doc.get("kind") != "gemini_paper_facts" or doc.get("source") != READER:
        return "not a Gemini facts file"
    if doc.get("date") != date:
        return f"facts file is for {doc.get('date')}, not {date}"
    if doc.get("paper_code") != entry.get("code") or doc.get("file_index") != entry.get("file_index"):
        return f"facts file is for {doc.get('paper_code')} #{doc.get('file_index')}, not {entry.get('code')} #{entry.get('file_index')}"
    if not isinstance(doc.get("chunk"), dict):
        return "facts file has no chunk"
    n = doc.get("total_pages")
    if _is_int(n) and n > MAX_TOTAL_PAGES:            # AR-N43: never range() over an unbounded page count
        return f"facts file total_pages {n} is over {MAX_TOTAL_PAGES}"
    return None


def _printed(doc: dict, offset: int, last: int) -> dict:
    """G113 (RU-1): the facts file's printed_pages {"<file page>": n | null} -> {paper page: n | None}. A printed
    number is kept only as a whole number from 1 to 2000 (else None, never guessed); a key outside the file is dropped."""
    raw = doc.get("printed_pages")
    out: dict = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        if not (isinstance(k, str) and k.isdigit()):
            continue
        page = int(k)
        if not 1 <= page <= last:
            continue
        out[page + offset] = v if _is_int(v) and 1 <= v <= 2000 else None
    return out


def _transient(man: dict, report: dict) -> dict | None:
    """G258 (RU-1): the day's busy-server answers from the manifest -> the run report's gemini_transient block, or
    None on a day without any. outage_only: every paper not READ was left unread only because Gemini was busy (a
    Google outage, not a reading fault - GR-3 can tell the two apart)."""
    entries = [e for e in man.get("papers") or [] if isinstance(e, dict) and isinstance(e.get("code"), str)]
    busy = list(dict.fromkeys(e["code"] for e in entries if e.get("reason_code") == BUSY_CODE))
    raw = man.get("transient")
    if raw is None and not busy:
        return None
    out = {"requests": None, "uploads": None, "by_kind": {}, "busy_at_stop": False}
    ok = (isinstance(raw, dict) and all(_is_int(raw.get(k)) and 0 <= raw[k] <= 10000 for k in ("requests", "uploads"))
          and isinstance(raw.get("by_kind"), dict) and len(raw["by_kind"]) <= 20
          and all(isinstance(k, str) and len(k) <= 12 and _is_int(v) and 0 <= v <= 10000
                  for k, v in raw["by_kind"].items())
          and isinstance(raw.get("busy_at_stop"), bool))
    if raw is not None and not ok:
        report["errors"].append("the manifest's transient block is not valid: ignored")
    elif ok:
        out.update(requests=raw["requests"], uploads=raw["uploads"], by_kind=dict(raw["by_kind"]),
                   busy_at_stop=raw["busy_at_stop"])
    out["papers_unread_busy"] = busy
    out["outage_only"] = bool(busy) and all(e.get("status") == "READ" or e.get("reason_code") == BUSY_CODE
                                            for e in entries)
    if busy:
        kinds = ", ".join(f"{k} x {v}" for k, v in sorted(out["by_kind"].items())) or "count not known"
        report["errors"].append(f"Gemini server busy (busy answers today: {kinds}): {', '.join(busy)} not fully read "
                                "- a Google outage, not a reading fault (G258)")
    return out


def _flag_look(man: dict) -> dict | None:
    """G348: the script's own count of its second look for red flags {blocks, done, added} at the time the facts were
    sent, for the run report; None when it was off, the script is older than R7 or the block is not valid."""
    raw = man.get("red_flag_look")
    keys = ("blocks", "done", "added")
    if not isinstance(raw, dict) or not all(_is_int(raw.get(k)) and 0 <= raw[k] <= 10000 for k in keys):
        return None
    return {k: raw[k] for k in keys}


# LA09-8: on a paper's row when the second look for red flags was left out; health_report.main_papers_read reads it from there
LOOK_MISSING = "second look for red flags: {done} of {parts} parts done, so a red flag may be missing"


def _looks(raw) -> tuple[int, int] | None:
    """red_flag_look of one paper in the manifest (script R15 on) -> (parts done, parts); None when it is off or not valid."""
    if not isinstance(raw, dict) or not all(_is_int(raw.get(k)) and 0 <= raw[k] <= 1000 for k in ("blocks", "done")):
        return None
    return raw["done"], raw["blocks"]


def _shift(chunk: dict, offset: int) -> dict:
    out = {}
    for k, v in chunk.items():
        if isinstance(v, list):
            out[k] = [({**it, "page": it["page"] + offset} if isinstance(it, dict) and isinstance(it.get("page"), int)
                       and not isinstance(it.get("page"), bool) else it) for it in v]
        else:
            out[k] = v
    return out


# G265 (D96): facts name NSE companies. A company that this reviewed list names, or whose name ends in a foreign legal form,
# is foreign. The list never holds a parent with a listed Indian arm (a test compares it with the Nifty 500).
FOREIGN_LIST = "engine/news/foreign_companies.csv"
_FOREIGN_FORM = re.compile(r"\b(?:inc|plc|llc|gmbh|n\.?v|a\.?g|s\.?p\.?a)\.?$", re.I)
_FORM_TAIL = re.compile(r"\s+(?:inc|corp|plc|nv|ag|se)$")


def foreign_names(repo: Path = REPO) -> set[str]:
    p = Path(repo) / FOREIGN_LIST
    return {norm(r["name"]) for r in _csv_rows(p) if r.get("name")} if p.exists() else set()


def is_foreign(text: str | None, resolution: dict, names: set[str]) -> bool:
    """True only when the company has no NSE symbol and every company the text names is known to be foreign. A name that
    merely did not resolve, could be several NSE companies, or says India / Indian is never foreign: it stays unresolved."""
    text = str(text or "").strip()
    if resolution.get("nse_symbol") or resolution.get("status") != "UNRESOLVED" or not text \
            or str(resolution.get("detail") or "").startswith("AMBIGUOUS") or re.search(r"\bindian?\b", text, re.I):
        return False
    whole = _FORM_TAIL.sub("", norm(text))
    if whole in names or _FOREIGN_FORM.search(text):
        return True
    parts = [_FORM_TAIL.sub("", norm(x)) for x in re.split(r",|/|&|\band\b|\(|\)", text) if x.strip()]
    return len(parts) > 1 and all(p in names for p in parts)


def _edition_problem(code: str, doc: dict, entry: dict, date: str) -> tuple[str, str | None]:
    """05-3: papers.edition_check for one file (its name, and the issue dates the reader read on its pages)."""
    name = entry.get("file_name") or doc.get("file_name") or ""
    printed = doc.get("edition_dates") if isinstance(doc.get("edition_dates"), list) else []
    return paperlib.edition_check(name, printed, date,
                                  extra=paperlib.is_extra_code(code) or bool(paperlib.SUPPLEMENT_RE.search(name)))


def _empty_blocks(doc: dict, kept: dict, pages, offset: int) -> tuple[set, list]:
    """05-2: a block whose pages were noted READ but gave no item at all is not read. -> (those pages, the page ranges
    of 8 or more pages that the reader says hold nothing for the lists - accepted, but named in the note)."""
    have = {it["page"] for k in facts.LISTS for it in kept[k]}
    empty, nothing = set(), []
    for b in doc.get("blocks") or []:
        f, last = (b.get("first"), b.get("last")) if isinstance(b, dict) else (None, None)
        if not (_is_int(f) and _is_int(last)) or b.get("status") != "READ" or not 1 <= f <= last <= MAX_TOTAL_PAGES:
            continue
        rng = {p for p in pages.reported if f + offset <= p <= last + offset}
        if not rng or rng & have:
            continue
        said_read = {p for p in rng if pages.status.get(p) == "READ"}
        empty |= said_read
        if not said_read and len(rng) >= 8:
            nothing.append(_ranges(rng))
    return empty, nothing


def _second_readings(doc: dict, offset: int) -> list[dict]:
    """The script's second look at pages with stock calls (doc.call_rechecks), in paper pages; bad rows are left out."""
    out = []
    for r in doc.get("call_rechecks") or [] if isinstance(doc.get("call_rechecks"), list) else []:
        if isinstance(r, dict) and _is_int(r.get("first")) and _is_int(r.get("last")) and isinstance(r.get("calls"), list):
            out.append({"first": r["first"] + offset, "last": r["last"] + offset,
                        "calls": [{**c, "page": c["page"] + offset} for c in r["calls"]
                                  if isinstance(c, dict) and _is_int(c.get("page"))]})
    return out


def _paper_from_files(code: str, files: list[dict], docs: dict, date: str, unread_blocks: list, report: dict,
                      fail_share: float, readings: list, editions: list) -> tuple[dict, dict, list[str], dict]:
    """One paper (or extra source) from its files in file_index order.
    -> (paper_rec, kept items, drop lines, {paper page: printed page number or None} (G113))."""
    kept_all = {k: [] for k in facts.LISTS}
    printed: dict = {}
    drops: list[str] = []
    offset, read, unreadable, total, total_known = 0, set(), set(), 0, True
    empty_pages: set = set()
    lost: list[str] = []                               # AS-25: the list of every item dropped with its unreadable page
    seen_files: dict = {}
    reasons, notes, ranges = [], [], []
    too_big = attempted = old = 0
    name = None
    starts: dict = {}                                  # LA09-10: file name -> the page before its first one; a file that is not used is not in it
    use = report.setdefault("files_use", {}).setdefault(code, {"used": [], "failed": [], "old": []})      # P9-3
    for e in files:
        name = name or e.get("file_name")
        fid = e.get("facts_file_id")
        doc = docs.get(fid) if fid else None
        st = e.get("status")
        if st == "TOO_BIG" or (doc or {}).get("status") == "TOO_BIG":
            too_big += 1
            notes.append(f"{e.get('file_name')}: TOO_BIG ({(doc or e).get('error') or 'over the size limit'}) - not "
                         "read; nothing guessed")
            reasons.append("FILE_NOT_READ")
            continue
        if doc is not None and _is_int(doc.get("size_bytes")) and _is_int(doc.get("total_pages")):
            key = (doc["size_bytes"], doc["total_pages"])             # 05-13: the same PDF uploaded twice counts once
            if key in seen_files:
                notes.append(f"{e.get('file_name')}: the same PDF as {seen_files[key]} (size and pages) - not counted again")
                continue
            seen_files[key] = e.get("file_name")
        edition = _edition_problem(code, doc, e, date) if doc is not None else ("OK", None)
        if edition[0] == "OLD":
            old += 1
            use["old"].append(e.get("file_name"))
            notes.append(f"{e.get('file_name')}: not today's edition ({edition[1]}) - its facts are not used")
            continue
        attempted += 1
        starts.setdefault(e.get("file_name"), offset)
        if doc is None:
            use["failed"].append(e.get("file_name"))
            # LA09-12: no file is named = the reader has read nothing of this paper yet; only a named one can fail to come
            notes.append(f"{e.get('file_name')}: " + ("facts file not downloaded" if fid else "not read yet" if report.get("gemini_state") == "SO_FAR" else "not read")
                         + (f" ({e.get('error')})" if e.get("error") else ""))
            reasons.append("FILE_NOT_READ")
            total_known = False
            continue
        bad = _doc_problem(doc, e, date)
        if bad:
            use["failed"].append(e.get("file_name"))
            notes.append(f"{e.get('file_name')}: {bad}")
            report["errors"].append(f"{code} #{e.get('file_index')}: {bad}")
            reasons.append("FILE_NOT_READ")
            total_known = False
            continue
        n = doc.get("total_pages")
        n = n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else None
        kept, dr, pages = facts.check_chunk(_shift(doc["chunk"], offset), offset + 1, offset + (n or MAX_TOTAL_PAGES))
        drops += [f"{code} {d}" for d in dr]
        for k in facts.LISTS:                          # the same item twice on one page is one item
            uniq = list({json.dumps(it, sort_keys=True): it for it in kept[k]}.values())
            if len(uniq) < len(kept[k]):
                drops.append(f"{code} {k}: {len(kept[k]) - len(uniq)} exact repeat(s) dropped")
            kept[k] = uniq
        if edition[0] == "DOUBT":
            reasons.append("EDITION_NOT_PROVEN")
            notes.insert(0, f"{e.get('file_name')}: not proven to be today's edition ({edition[1]})")
        if (doc.get("reason_code") or e.get("reason_code")) == "PAGES_UNPROVEN":
            reasons.append("PAGES_UNPROVEN")
            notes.append(f"{e.get('file_name')}: {doc.get('error') or 'the page count is not proven'}")
        none_back, nothing = _empty_blocks(doc, kept, pages, offset)
        empty_pages |= none_back
        notes += [f"pages {r}: reported as holding nothing for the lists" for r in nothing]
        for k in facts.LISTS:                          # AS-25: text the reader could not read is no evidence
            for it in [x for x in kept[k] if x["page"] in pages.unreadable]:
                kept[k].remove(it)
                lost.append(k)
                what = next((it[f] for f in SHORT_REQUIRED if it.get(f)), "item")
                drops.append(f"{code} {k}: '{str(what)[:40]}' on p.{it['page']}, a page the reader marked UNREADABLE - not used (AS-25)")
        log = doc.get("page_log")
        if isinstance(log, dict):                      # 05-17: the reader's own page count beside the import's
            report.setdefault("page_logs", {})[f"{code} #{e.get('file_index')}"] = log
            mine = len(pages)
            theirs = [log.get(k) for k in ("pages_read", "pages_no_content")]
            if all(_is_int(x) for x in theirs) and sum(theirs) != mine:
                report["errors"].append(f"{code} #{e.get('file_index')}: the reader's page log counts {sum(theirs)} "
                                        f"pages read, the facts file {mine}")
        for k in facts.LISTS:
            kept_all[k] += kept[k]
        if code in PAPERS and not paperlib.SUPPLEMENT_RE.search(str(e.get("file_name") or "")):
            editions.append(offset + 1)
        read |= set(pages) - none_back
        readings += _second_readings(doc, offset)
        unreadable |= set(pages.unreadable)
        printed.update(_printed(doc, offset, n or MAX_TOTAL_PAGES))
        use["used" if pages else "failed"].append(e.get("file_name"))
        if doc.get("status") == "FAILED" and not pages:
            notes.append(f"{e.get('file_name')}: FAILED ({doc.get('error') or 'no block read'})")
            reasons.append("FILE_NOT_READ")
        if n is None:
            total_known = False
            seen = [p for p in pages.reported] or [offset]
            n_here = max(seen) - offset
            notes.append(f"{e.get('file_name')}: total pages not known (later pages of this file not read)")
        else:
            n_here = n
            total += n
        if len(files) > 1:
            ranges.append(f"{e.get('file_name')} pages {offset + 1}-{offset + n_here}")
        offset += n_here
    names = {e.get("file_name") for e in files}
    for b in unread_blocks:
        if b.get("code") == code and b.get("first") is not None:
            # LA09-10: the block counts the pages of its own file; a file that is not used (an older day, a copy) says nothing about today's
            if b.get("file") in names and b["file"] not in starts:
                continue
            at = starts.get(b.get("file"), 0)
            f, last = b["first"] + at, b["last"] + at
            why = str(b.get("reason") or "")
            if why.startswith("EMPTY_PAGES"):          # 05-2: asked twice, no fact came back
                empty_pages |= set(range(f, last + 1))
                continue
            notes.append(f"pages {f}-{last} not read ({why[:60]})")
    if (too_big or old) and not attempted:
        return output.paper_rec(code, "MISSING", None, 0, [], "; ".join(notes), name=name), kept_all, drops, printed
    unconfirmed = [p for p in range(1, total + 1) if p not in read and p not in unreadable] if total_known else []
    if empty_pages:
        reasons.append("EMPTY_PAGES")
        notes.insert(0, f"pages {_ranges(empty_pages)}: no fact came back - not counted as read")
    if set(unconfirmed) - empty_pages or not total_known:
        reasons.append("PAGES_NOT_REPORTED")
    if unreadable:
        reasons.append("PAGES_UNREADABLE")
        gone = f", {len(lost)} item(s) on them not used ({lost.count('red_flags')} red flag(s))" if lost else ""
        notes.insert(0, f"{len(unreadable)} page(s) UNREADABLE ({_ranges(unreadable)}){gone}")
    if set(unconfirmed) - empty_pages:
        silent = set(unconfirmed) - empty_pages
        notes.append(f"{len(silent)} page(s) not reported read ({_ranges(silent)})")
    looks = [x for e in files if (x := _looks(e.get("red_flag_look"))) and e.get("file_name") in use["used"]]
    done, parts = sum(x[0] for x in looks), sum(x[1] for x in looks)
    notes = ([LOOK_MISSING.format(done=done, parts=parts)] if done < parts else []) + ranges + notes
    pages_total = total if total_known else None
    denom = total if total_known else max([*read, *unreadable, 0])
    if not read and attempted:
        status = "FAILED"
    elif denom and len(unreadable) / denom > fail_share:
        status = "FAILED"
    else:
        status = "PARTIAL" if reasons else "READ"
    rec = output.paper_rec(code, status, pages_total, len(read), unconfirmed, "; ".join(dict.fromkeys(notes)) or None,
                           name=name, pages_unreadable=len(unreadable), verify=None,
                           partial_reasons=list(dict.fromkeys(reasons))[:5] if status == "PARTIAL" else [],
                           uploaded_at_ist=None, unit="pages")
    return rec, kept_all, drops, printed


def _extra_name(file_name: str | None, code: str) -> str:
    try:
        return paperlib.extra_display(paperlib.extra_slug(file_name or code))[:60] or code
    except Exception:          # a display name is a convenience only
        return code


def build_items(code: str, date: str, kept: dict, *, resolver, sectors, copy_cfg: dict, counters: dict,
                printed: dict | None = None) -> tuple[dict, list]:
    """printed (G113): {paper page: printed page or None}; a page in it gets source.printed_page beside the PDF page
    (unit stays pdf_page - `page` is the key, `printed_page` the paper's own number, null = none printed)."""
    out = {k: [] for k in facts.LISTS}
    log = []
    for kind in facts.LISTS:
        for fact in kept.get(kind, []):
            fact = dict(fact)
            page = fact["page"]
            cc = copy_check(fact, copy_cfg)
            if cc["status"] not in ("NO_PAPER_TEXT",) or "broken JSON" in (cc["detail"] or ""):
                log.append({"paper": code, "page": page, "kind": kind, "status": cc["status"], "detail": cc["detail"]})
            key = (code, page, kind)
            counters[key] = counters.get(key, 0) + 1
            src = {"paper": code, "date": date, "page": page, "unit": "pdf_page", "reader": READER}
            if printed and page in printed:
                src["printed_page"] = printed[page]
            out[kind].append({"id": f"{code}-p{page}-{facts.KIND_TAG[kind]}-{counters[key]}",
                              "source": src,
                              "fact": fact, "derived": facts.derive(kind, fact, resolver, sectors), "copy_check": cc})
    return out, log


def _calls_once(calls: list[dict], editions: list[int]) -> list[str]:
    """LA09-11: two files of one main paper that are no supplement (two cities, a piece and the whole) print the same recommendations. The same
    share, word, numbers, expert and firm in two of these files is one call, or it would count twice in the experts' record.
    editions = the first page of each such file. Changes `calls` in place, the first one stays. -> a line for each one dropped."""
    seen, gone = {}, []
    for it in list(calls) if len(editions) > 1 else []:
        f = it["fact"]
        file = sum(x <= f["page"] for x in editions)
        who = (it["derived"]["resolution"] or {}).get("nse_symbol") or norm(f.get("company_text") or "")
        key = (who, f.get("action"), *(tuple(number_checks._numbers(f.get(k))) for _, k in number_checks.PRICE_FIELDS),
               norm(f.get("expert_name") or ""), norm(f.get("firm") or ""))
        if seen.setdefault(key, (file, f["page"]))[0] != file:
            calls.remove(it)
            gone.append(f"stock_calls: '{str(f.get('company_text'))[:40]}' on p.{f['page']} is the same call as on p.{seen[key][1]} in another "
                        "file of this paper - counted once")
    return gone


def day_status(rows) -> str:
    """The day's status from the rows of its papers and extra sources."""
    rows = list(rows)
    attempted = [r["status"] for r in rows if r["status"] in ("READ", "PARTIAL", "FAILED")]
    if not attempted:
        return "NO_PAPERS"
    if all(s == "FAILED" for s in attempted):
        return "FAILED"
    return "OK" if all(r["status"] == "READ" for r in rows) else "PARTIAL"


def convert(man: dict, docs: dict, date: str, cfg: dict, *, resolver=None, sectors=None, now: dt.datetime | None = None,
            repo: Path = REPO, store=None) -> tuple[int, dict, dict | None]:
    """-> (exit code, run report, facts doc or None). Same status rules as the Claude reader's finalize.
    store = a checkout of branch market-data for the number checks (05-1, 05-18), or None (then only the checks that
    need no price are made)."""
    now = now or dt.datetime.now(IST)
    report = output.new_report(date, MODE, now)
    report["reader"] = READER
    report["gemini_state"] = man.get("state")
    v = man.get("script_version")                    # which paste of the script read the papers (None = before R1)
    report["script_version"] = v[:40] if isinstance(v, str) else None
    report["gemini_requests"] = {"used": man.get("requests_used"), "budget": man.get("budget")}
    report["gemini_transient"] = _transient(man, report)
    report["red_flag_look"] = _flag_look(man)
    # AR-N43: every unread block is checked; a bad one makes its paper FAILED (below), one with no paper code is
    # dropped and named - never a crash.
    raw_blocks = man.get("unread_blocks") or []
    if not isinstance(raw_blocks, list):
        report["errors"].append("the manifest's unread_blocks is not a list: ignored")
        raw_blocks = []
    report["unread_blocks"], bad_blocks = [], {}
    for b in raw_blocks:
        if not isinstance(b, dict) or not isinstance(b.get("code"), str):
            report["errors"].append(f"unread block without a paper code dropped: {str(b)[:60]}")
            continue
        why = _block_problem(b)
        if why:
            bad_blocks.setdefault(b["code"], []).append(why)
        elif len(report["unread_blocks"]) < 200:
            report["unread_blocks"].append(b)
    items = output.empty_items()
    papers = {p: output.paper_rec(p, "MISSING", note="no PDF of this paper in the Drive folder today") for p in PAPERS}
    if resolver is None:
        resolver = make_resolver(cfg, repo)
    sectors = sectors or themes.attach_router(SectorMap.from_file(repo / cfg["sector_map"]))
    report["resolver"]["master_loaded"] = resolver.master_available
    report["resolver"]["equity_list_loaded"] = getattr(resolver, "equity_available", False)
    fail_share = float((cfg["session"].get("unreadable_text") or {}).get("failed_above_share", 0.5))
    groups: dict = {}
    for e in man.get("papers") or []:
        if isinstance(e, dict) and (e.get("code") in PAPERS or paperlib.is_extra_code(e.get("code"))):
            groups.setdefault(e["code"], []).append(e)
        elif isinstance(e, dict):
            report["ignored_files"].append({"name": str(e.get("file_name"))[:80], "reason": f"no paper code ({e.get('error')})"})
    report["files"] = [{"name": str(e.get("file_name"))[:80], "paper": c, "file_index": e.get("file_index"),
                        "status": e.get("status")} for c, lst in groups.items() for e in lst]
    report["pdfs_downloaded"] = 0                     # the runner never sees a PDF (D95)
    report["pdfs_deleted"] = True                     # nothing to delete: no PDF ever reached this run
    report["temp_dir_removed"] = True
    counters: dict = {}
    foreign = foreign_names(repo)
    report["foreign_dropped"] = {"count": 0, "items": []}
    for b_code in [c for c in bad_blocks if c not in groups]:
        report["errors"].append(f"unread block of {b_code[:12]!r}, a paper not in the manifest, dropped: "
                                + "; ".join(bad_blocks[b_code])[:120])
    for code in sorted(groups, key=lambda c: (paperlib.is_extra_code(c), PAPERS.index(c) if c in PAPERS else int(c[3:]))):
        probs = [f"#{str(e.get('file_index'))[:12]}: {w}" for e in groups[code] if (w := _entry_problem(e))]
        probs += bad_blocks.get(code, [])
        if probs:                                     # AR-N43: that paper FAILED with its reason; others go on
            why = "manifest entry rejected: " + "; ".join(probs)
            report["errors"].append(f"{code}: {why}"[:300])
            name = next((e.get("file_name") for e in groups[code] if isinstance(e.get("file_name"), str)), None)
            papers[code] = output.paper_rec(code, "FAILED", None, 0, [], why, name=name, pages_unreadable=0,
                                            verify=None, partial_reasons=[], uploaded_at_ist=None, unit="pages")
            if paperlib.is_extra_code(code):
                papers[code]["name"] = _extra_name(name, code)
            continue
        files = sorted(groups[code], key=lambda e: e["file_index"])
        readings: list = []
        editions: list = []
        rec, kept, drops, printed = _paper_from_files(code, files, docs, date, report["unread_blocks"], report,
                                                      fail_share, readings, editions)
        if paperlib.is_extra_code(code):
            rec["name"] = _extra_name(files[0].get("file_name"), code)
        papers[code] = rec
        report["items_dropped"].extend(drops[:200])
        built, cclog = build_items(code, date, kept, resolver=resolver, sectors=sectors, copy_cfg=cfg["copy_check"],
                                   counters=counters, printed=printed)
        gone = []
        for k, what in (("red_flags", "red flag"), ("stock_calls", "call")):
            for it in [x for x in built[k] if is_foreign(x["fact"]["company_text"], x["derived"]["resolution"], foreign)]:
                built[k].remove(it)
                gone.append(it["fact"]["company_text"])
                report["foreign_dropped"]["items"].append(
                    f"{code} p.{it['source']['page']} {what}: {it['fact']['company_text']} - foreign company, no NSE symbol: "
                    "not used (G265)")
        report["foreign_dropped"]["count"] += len(gone)
        if gone:
            line = (f"{len(gone)} red flag(s) / call(s) about foreign companies not used (" +
                    ", ".join(dict.fromkeys(gone))[:80] + ")")
            rec["note"] = "; ".join(x for x in (line, rec["note"]) if x)[:300]
        for line in _calls_once(built["stock_calls"], editions):
            report["items_dropped"].append(f"{code} {line}")
        for it in built["stock_calls"]:
            number_checks.apply_call_checks(it, store, date, readings, lambda t: resolver.resolve(t)["nse_symbol"])
        for k in facts.LISTS:
            items[k].extend(built[k])
        report["copy_check"]["log"].extend(cclog)
        report["pages_read"] += rec["pages_read"]
        report["pages_unreadable"] += rec.get("pages_unreadable") or 0
    checks = [it["derived"]["price_check"] | {"id": it["id"]} for it in items["stock_calls"] if "price_check" in it["derived"]]
    report["number_checks"] = {
        "price_store": "read" if number_checks.last_bar(store, "Nifty 50", date, "index") else "not available",
        "calls_checked": len(checks), "calls_second_reading": sum(c["second_reading"] is not None for c in checks),
        "calls_rejected": [f"{c['id']}: " + "; ".join(c["reasons"]) for c in checks if c["status"] == "REJECTED"],
        "figures_not_shown": number_checks.check_macro(items["macro_figures"], store, date)}
    res_counts: dict = {}
    for k in ("stock_calls", "company_news", "red_flags"):
        for it in items[k]:
            s = it["derived"]["resolution"]["status"]
            res_counts[s] = res_counts.get(s, 0) + 1
    report["resolver"]["counts"] = res_counts
    status = day_status(papers.values())
    code = 1 if status == "FAILED" else 0
    if code:
        report["errors"].append("every paper the Gemini reader attempted failed or could not be downloaded")
    with tempfile.TemporaryDirectory(prefix="gemini_conv_") as td:
        code, report = output.write_outputs(report, papers, items, status, code, Path(td))
        fp = Path(td) / f"facts_{date}.json"
        doc = json.loads(fp.read_text(encoding="utf-8")) if fp.exists() else None
    return code, report, doc


def convert_and_write(man: dict, docs: dict, date: str, cfg: dict, out_dir, *, now=None, resolver=None,
                      repo: Path = REPO, store=None) -> tuple[int, dict, dict | None]:
    code, report, doc = convert(man, docs, date, cfg, resolver=resolver, now=now, repo=repo, store=store)
    if doc is not None:
        _say_unchecked(doc, report)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    if doc is not None:
        (out / f"facts_{date}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / f"run_report_{date}.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return code, report, doc


# ---------------------------------------------------------------- publish and the morning run
# IST. From the minute the reader can send facts (LA09-13: with all papers in Drive at 07:30 they came at 07:47 and no list was started); the
# script sends its last facts by 13:00. = ops/schedule_guard.READER_RUN_FROM (a test keeps both equal)
MORNING_FROM, MORNING_UNTIL = min(T["reader_start"], T["morning_from"]), dt.time(13, 30)


def switched(cfg: dict) -> bool:
    """True after the switch (GR-4 sets news_reader.json mode to gemini_script): the Gemini facts are the edition.
    Until then the Claude reader publishes it and dispatches the morning run itself (D100)."""
    return cfg.get("mode") == MODE


def morning_dispatch(cfg: dict, now: dt.datetime | None = None, date: str | None = None,
                     holidays: dict | None = None) -> tuple[bool, str]:
    """-> (start the morning run?, why). G273 / 05-12: only after the switch, only for today's edition, only on an NSE
    session day and only in the morning - a weekend, holiday or evening import publishes facts and starts nothing
    (a morning run with trigger reader has no skip check of its own and writes the paper ledger)."""
    if not switched(cfg):
        return False, "until the switch (GR-4) the Claude reader dispatches it"
    now = (now or dt.datetime.now(IST)).astimezone(IST)
    if date is not None and date != now.date().isoformat():
        return False, f"the facts are for {date}, not today ({now:%Y-%m-%d})"
    hol = holidays if holidays is not None else cal.load_holidays()
    if not cal.is_session(now.date(), hol):
        return False, f"{now:%Y-%m-%d} is not an NSE session day"
    if not MORNING_FROM <= now.time() < MORNING_UNTIL:
        return False, f"{now:%H:%M} IST is outside {MORNING_FROM:%H:%M}-{MORNING_UNTIL:%H:%M} IST"
    return True, "session day, morning"


def _json_or_none(path: Path):
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _why_keep(was: dict, now: dict | None, used: dict, use: dict) -> str | None:
    """Why the paper as an earlier import of this morning read it (row `was`) stays, or None = the new row counts.
    used / use = files_use of the earlier and of this import for this paper."""
    if was["status"] not in ("READ", "PARTIAL") or not was["pages_read"]:
        return None
    before = used.get("used")
    of_another_day = [f for f in use.get("old") or [] if before is None or f in before]
    if of_another_day:                                  # only now proven: those facts must go
        return None
    if now is None:
        return "not in the later import"
    lost = [f for f in use.get("failed") or [] if before is None or f in before]
    if lost or now["status"] == "FAILED":
        return now.get("note") or "the later import could not read it"
    if now["status"] != "READ" and now["pages_read"] < was["pages_read"]:
        return now.get("note") if now["status"] == "MISSING" else \
            f"the later import read only {now['pages_read']} of {now['pages_total'] or was['pages_total'] or '?'} pages"
    return None


UNCHECKED = "prices of its stock calls not checked (the price store could not be read)"
_CHECKED_BY = {"stock_calls": ("company_text", "action_text"), "company_news": ("company_text", "category"), "red_flags": ("company_text", "type"),
               "macro_figures": ("name", "period_text")}


def _carry_checks(stored: dict, stored_rep: dict | None, doc: dict, rep: dict) -> int:
    """LA09-6: this import had no price store (or no list of NSE symbols), an earlier one of the same morning had: every item that both hold
    stays as it was checked then - a refused price stays away, a symbol found stays. What is new keeps its own reading. Changes doc in
    place; -> the number of items taken over."""
    def had(r, *way):
        for k in way:
            r = (r or {}).get(k) if isinstance(r, dict) else None
        return r
    lost = had(stored_rep, "number_checks", "price_store") == "read" != had(rep, "number_checks", "price_store") \
        or any(had(stored_rep, "resolver", k) and not had(rep, "resolver", k) for k in ("equity_list_loaded", "master_loaded"))
    if not lost:
        return 0
    n = 0
    for k, fields in _CHECKED_BY.items():
        key = lambda it: (it["source"]["paper"], it["source"]["page"], *(it["fact"].get(f) for f in fields))  # noqa: E731
        before: dict = {}
        for it in stored["items"][k]:
            before.setdefault(key(it), []).append(it)
        for i, it in enumerate(doc["items"][k]):
            old = before.get(key(it))
            if old:
                doc["items"][k][i] = {**old.pop(0), "id": it["id"]}
                n += 1
    return n


def _say_unchecked(doc: dict, rep: dict) -> None:
    """The note UNCHECKED on the row of every paper with a printed price that no price of NSE was held against because the store was
    missing; taken off again when an earlier import had checked them all (_carry_checks)."""
    if ((rep.get("number_checks") or {}).get("price_store")) != "not available":
        return
    open_ = {it["source"]["paper"] for it in doc["items"]["stock_calls"] if (it["derived"].get("price_check") or {}).get("status") == "NO_PRICE_BAR"}
    for d in (doc, rep):
        for p in d["papers"] + (d.get("extra_sources") or []):
            rest = str(p.get("note") or "").removeprefix(UNCHECKED).removeprefix("; ")
            p["note"] = "; ".join(x for x in (UNCHECKED if p["paper"] in open_ else "", rest) if x)[:300] or None


def keep_earlier(stored: dict, stored_rep: dict | None, doc: dict | None, rep: dict) -> list[str]:
    """Audit 1 (P9-3): the facts come more than once a morning (first_facts, then what was read by last_reading), and a later
    import can bring less: Drive refuses a file, or fewer pages were read. Facts that stand in the edition must not vanish then
    - a red flag with them. Paper by paper, the better reading stays, with its items and a note that says from when it is.
    Changes doc and rep in place; -> the codes that were kept. doc None (nothing could be read) = only the codes."""
    row = lambda d: {p["paper"]: p for p in d["papers"] + (d.get("extra_sources") or [])}  # noqa: E731
    was, new = row(stored), row(doc if doc is not None else rep)
    used, use = (stored_rep or {}).get("files_use") or {}, rep.get("files_use") or {}
    why = {c: w for c, r in was.items() if (w := _why_keep(r, new.get(c), used.get(c) or {}, use.get(c) or {}))}
    if doc is None or not why:
        return list(why)
    at = stored["generated_at_ist"][11:16]
    for c, w in why.items():
        first = re.match(r"kept from the import of (\d\d:\d\d) IST", str(was[c].get("note") or ""))
        new[c] = {**was[c], "note": f"kept from the import of {first[1] if first else at} IST; the later one: {w}"[:300]}
        rep.setdefault("files_use", {})[c] = used.get(c) or {}
    order = lambda c: (paperlib.is_extra_code(c), PAPERS.index(c) if c in PAPERS else int(c[3:]))  # noqa: E731
    codes = sorted(new, key=order)
    for d in (doc, rep):
        d["papers"] = [new[c] for c in codes if c in PAPERS]
        d["extra_sources"] = [new[c] for c in codes if c not in PAPERS]
        d["status"] = day_status(new.values())
    for k in facts.LISTS:
        doc["items"][k] = sorted([i for i in doc["items"][k] if i["source"]["paper"] not in why]
                                 + [i for i in stored["items"][k] if i["source"]["paper"] in why], key=lambda i: order(i["source"]["paper"]))
    rep["items_kept"] = {k: len(v) for k, v in doc["items"].items()}
    rep["pages_read"] = sum(r["pages_read"] for r in new.values())
    rep["pages_unreadable"] = sum(r.get("pages_unreadable") or 0 for r in new.values())
    rep["kept_from_before"] = [f"{c}: {new[c]['note']}" for c in why]
    return list(why)


def _with_earlier(day_dir: Path, date: str, facts_f: Path, rep_f: Path) -> bool:
    """keep_earlier on the files: compares this import with the edition on the branch and rewrites facts_f and rep_f when an
    earlier reading stays. -> False when this import could read nothing and the edition holds facts: nothing to publish."""
    stored = _json_or_none(day_dir / f"facts_{date}.json")
    if stored is None or stored.get("date") != date or stored.get("mode") != MODE or validate.validate_def(stored, "facts_file"):
        return True
    doc, rep = _json_or_none(facts_f), _json_or_none(rep_f)
    stored_rep = _json_or_none(day_dir / f"run_report_{date}.json")
    checked = _carry_checks(stored, stored_rep, doc, rep) if doc is not None else 0
    if checked:
        rep["checks_kept_from_before"] = checked
        print(f"publish: no price store or no list of NSE symbols this time: {checked} item(s) stay as the import of "
              f"{stored['generated_at_ist'][11:16]} IST checked them")
    kept = keep_earlier(stored, stored_rep, doc, rep)
    if not kept and not checked:
        return True
    if doc is None:
        print(f"publish: this import could read nothing; the edition of {stored['generated_at_ist'][11:16]} IST stays ({', '.join(kept)})")
        return False
    _say_unchecked(doc, rep)
    if (errs := validate.validate_def(doc, "facts_file")):          # must not happen; the new facts then go out as they are
        print("publish: the earlier reading could not be kept: " + "; ".join(errs[:3]))
        return True
    for f, d in ((facts_f, doc), (rep_f, rep)):
        f.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for line in rep.get("kept_from_before") or []:
        print(f"publish: {line}")
    return True


def _git(args, cwd, runner=subprocess.run):
    return runner(["git", *args], cwd=str(cwd), capture_output=True, text=True)


def publish(out_dir, date: str, cfg: dict, *, repo: Path = REPO, remote: str = "origin", runner=subprocess.run,
            sleep=time.sleep) -> int:
    scfg = cfg["session"]
    branch = scfg.get("publish_branch", "news-facts")
    prefix = "" if switched(cfg) else PRE_SWITCH_DIR + "/"
    out = Path(out_dir).resolve()
    rep_f, facts_f = out / f"run_report_{date}.json", out / f"facts_{date}.json"
    if not rep_f.exists():
        print(f"publish: {rep_f} not found")
        return 1
    rep = json.loads(rep_f.read_text(encoding="utf-8"))
    status = rep.get("status", "?")
    if rep.get("mode") != MODE or rep.get("synthetic") is not False:
        print(f"publish: REFUSED - only real {MODE} output is published here (this is mode {rep.get('mode')!r})")
        return 1
    if facts_f.exists():
        fdoc = json.loads(facts_f.read_text(encoding="utf-8"))
        errs = validate.validate_def(fdoc, "facts_file")
        if not errs and (fdoc["mode"] != MODE or fdoc["synthetic"]):
            errs = [f"facts file mode {fdoc['mode']!r} is not {MODE}"]
        if errs:
            print("publish: facts file is not schema-valid: " + "; ".join(errs[:3]))
            return 1
    tmp = Path(tempfile.mkdtemp(prefix="gemini_pub_"))
    wt = tmp / "wt"
    try:
        state = branch_fetch.fetch(repo, remote, branch, runner=runner, sleep=sleep)
        if state == "error":                 # audit #4 D15: no answer is not "no such branch"
            print(f"publish: branch {branch} could not be read - nothing published")
            return 1
        if state == "ok":
            r = _git(["worktree", "add", "-q", "-B", branch, str(wt), "FETCH_HEAD"], repo, runner)
        else:
            _git(["branch", "-D", branch], repo, runner)
            r = _git(["worktree", "add", "-q", "--detach", str(wt)], repo, runner)
            if r.returncode == 0:
                for args in (["checkout", "-q", "--orphan", branch], ["rm", "-rqf", "--ignore-unmatch", "."],
                             ["clean", "-fdqx"]):
                    r = _git(args, wt, runner)
                    if r.returncode != 0:
                        break
        if r.returncode != 0:
            print(f"publish: git worktree failed: {r.stderr.strip()[:200]}")
            return 1
        day_dir = wt / prefix / date
        day_dir.mkdir(parents=True, exist_ok=True)
        if not _with_earlier(day_dir, date, facts_f, rep_f):
            return 0
        status = json.loads(rep_f.read_text(encoding="utf-8")).get("status", "?")
        present = [f for f in (facts_f, rep_f) if f.exists()]
        if present and all((day_dir / f.name).exists() and (day_dir / f.name).read_bytes() == f.read_bytes()
                           for f in present):
            print(f"publish: {prefix}{date} is already on {branch} with identical files - nothing to do")
            return 0
        for f in present:
            shutil.copyfile(f, day_dir / f.name)
        with (wt / prefix / "runs.log").open("a", encoding="utf-8") as fh:
            fh.write(f"{date} {status} {MODE} {dt.datetime.now(IST).isoformat(timespec='seconds')} reader={READER}\n")
        nodeploy.write(wt)
        _git(["add", "-A"], wt, runner)
        staged = [s for s in _git(["diff", "--cached", "--name-only"], wt, runner).stdout.splitlines() if s.strip()]
        allowed = {f"{prefix}{date}/facts_{date}.json", f"{prefix}{date}/run_report_{date}.json", f"{prefix}runs.log",
                   nodeploy.VERCEL_PATH}
        bad = [s for s in staged if s.lower().endswith((".pdf", ".txt")) or s not in allowed]
        if bad:
            print(f"publish: REFUSED - would stage files other than the facts/report: {bad[:5]}")
            return 1
        if not staged:
            print("publish: nothing changed")
            return 0
        c = _git(["-c", "user.name=gemini-import-bot", "-c", "user.email=gemini-import-bot@users.noreply.github.com",
                  "commit", "-qm", f"gemini facts {date} ({MODE}, {status})"], wt, runner)
        if c.returncode != 0:
            print(f"publish: commit failed: {c.stderr.strip()[:200]}")
            return 1
        tries = int(scfg.get("push_retries", 6))
        for i in range(tries):
            p = _git(["-c", "push.negotiate=true", "push", "-q", remote, branch], wt, runner)
            if p.returncode == 0:
                print(f"publish: pushed {prefix}{date}/facts_{date}.json + run_report to {branch} (status {status})")
                return 0
            # a concurrent push (the Claude reader) moved the branch: rebase onto it and try again
            _git(["pull", "-q", "--rebase", remote, branch], wt, runner)
            if i == tries - 1:
                print(f"publish: push failed: {p.stderr.strip()[:200]}")
                return 1
            sleep(float(scfg.get("push_retry_sleep_s", 15)))
        return 1
    finally:
        _git(["worktree", "remove", "--force", str(wt)], repo, runner)
        shutil.rmtree(tmp, ignore_errors=True)


def summary_line(rep: dict) -> str:
    papers = ", ".join(f"{p['paper']} {p['status']}" for p in rep.get("papers") or [])
    extra = ", ".join(f"{p['paper']} {p['status']}" for p in rep.get("extra_sources") or [])
    kept = sum((rep.get("items_kept") or {}).values())
    return (f"gemini import {rep.get('date')}: {rep.get('status')} | {papers}" + (f" | extra {extra}" if extra else "")
            + f" | items {kept} | foreign dropped {(rep.get('foreign_dropped') or {}).get('count', 0)} | unread blocks {len(rep.get('unread_blocks') or [])} | Gemini state {rep.get('gemini_state')}"
            f" | script {rep.get('script_version') or 'older than R1'}")


# ---------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="download, convert, (publish); writes morning_dispatch for the workflow")
    r.add_argument("--date", required=True)
    r.add_argument("--manifest-id", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--publish", action="store_true")
    r.add_argument("--repo", default=str(REPO))
    r.add_argument("--remote", default="origin")
    r.add_argument("--github-output")
    r.add_argument("--store", help="checkout of branch market-data for the number checks (missing = those checks are skipped)")
    r.add_argument("--config", default=str(REPO / "engine" / "config" / "news_reader.json"))
    a = ap.parse_args(argv)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.date):
        print("gemini import: --date must be YYYY-MM-DD")
        return 2
    cfg = output.load_config(Path(a.config))
    out = Path(a.out)
    try:
        man, docs, errors = download_day(a.manifest_id, a.date, out / "in", http=http_get)
    except GeminiImportError as e:
        print(f"gemini import: FAILED - {e}")
        return 1
    for e in errors:
        print(f"gemini import: {e}")
    code, rep, _ = convert_and_write(man, docs, a.date, cfg, out / "out", store=a.store)
    rep_errs = rep.get("errors") or []
    print(summary_line(rep))
    nc = rep.get("number_checks") or {}
    print(f"gemini import: number checks - price store {nc.get('price_store')}, calls checked {nc.get('calls_checked')}, "
          f"prices removed on {len(nc.get('calls_rejected') or [])}, figures not shown {len(nc.get('figures_not_shown') or [])}")
    for e in (rep.get("foreign_dropped") or {}).get("items", []) + (nc.get("calls_rejected") or []) + (nc.get("figures_not_shown") or []):
        print(f"gemini import: {e}"[:300])
    for e in rep_errs[:10]:
        print(f"gemini import: {e}")
    rc = 0 if code == 0 else 1
    if a.publish:
        rc = publish(out / "out", a.date, cfg, repo=Path(a.repo), remote=a.remote) or rc
    go, why = morning_dispatch(cfg, date=a.date)
    send = "yes" if (rc == 0 and code == 0 and go) else "no"
    if send == "no":
        print("gemini import: morning run NOT dispatched - " + (why if not go else "the import failed (see above)"))
    if a.github_output:
        with open(a.github_output, "a", encoding="utf-8") as fh:
            fh.write(f"morning_dispatch={send}\nstatus={rep.get('status')}\n")
    return rc


if __name__ == "__main__":
    sys.exit(main())
