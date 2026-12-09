"""The newspaper reader (mode claude_session, the only reader; Sir's decision, 8 Dec 2026; full read 9 Dec 2026).

A daily Claude scheduled task ("India 09:30 newspaper reader") reads the newspapers itself. No AI API key
and no service account: the task downloads today's PDFs from Sir's Drive folder with its Google Drive
connector (his own login) into a folder under /tmp, then uses these strict tools before and after its own
reading:

  python engine/news/session_mode.py prepare  --pdf-dir /tmp/news_pdfs_D --date D [--work-dir DIR]
  python engine/news/session_mode.py print-rules [--paper CODE --date D]     # CODE = one sub-agent's paper
  python engine/news/session_mode.py check    --facts-in FILE --work-dir DIR  # a part or the merged file
  python engine/news/session_mode.py merge-parts --parts-glob '/tmp/news_parts_D/*.json' --date D --out /tmp/facts_in_D.json
  python engine/news/session_mode.py finalize --facts-in /tmp/facts_in_D.json --work-dir DIR --date D --out /tmp/news_out_D
  python engine/news/session_mode.py publish  --out /tmp/news_out_D --date D
  python engine/news/session_mode.py dry-run  [--date D] [--out DIR]      # offline, SYNTHETIC papers

FULL READ, NO TIME BOX (Sir, 9 Dec 2026): every page of every paper and extra source is read; nothing in
this code or in the printed rules stops reading at a clock time. PARTIAL/FAILED only for a real failure
(unreadable file or page, session limit), with the reason, after one retry of that paper. Papers are read in
parallel, one sub-agent per paper or extra source: `prepare` prints one self-contained PAPER BLOCK per
source, `print-rules --paper CODE` the rules for that sub-agent, each sub-agent writes its own part file,
and `merge-parts` joins them (a code in two parts is refused) before `check`, `finalize` and `publish`.

prepare   identifies FE / ET / Mint / BS (name patterns, date in the name, else upload time in IST)
          and reads EVERY file of a paper for the day (parts, supplements) in upload order. Any other PDF
          of the day (a magazine, a special report) is an EXTRA SOURCE with its own code MAG1..MAG9 (files
          with the same name slug are its parts), read and reported like a paper (contract C1 keeps exactly
          FE, ET, Mint, BS for the newspapers). Only exact duplicates are skipped (same size AND same page
          count AND same first-page text hash). Pages of several files are numbered on continuously; the
          manifest lists each part with its page range. Page text goes to a work folder OUTSIDE the repo
          (default /tmp/news_work_<date>) with manifest.json (paper, parts, page, characters, scanned flag),
          and the reading plan is printed. A missing paper or a damaged file is a status, not a crash.
          TEXT ROUTE (Sir's direction, 9 Dec 2026): the Drive connector refuses downloads over 10 MB,
          so for such a file the session saves the connector's plain text as `<Drive file name>.txt`
          (e.g. `BS Delhi 09-12-2026.pdf.txt`) in the same folder. A `.pdf.txt` file is identified
          exactly like its PDF, split at line boundaries into text sections of about
          session.text_section_chars characters, and the sections are numbered on in the paper's page
          sequence like PDF pages (unit text_section, no page image). If the PDF itself is also there,
          the PDF is read and the text is ignored. A paper with a text-route file is never READ. The
          text route works the same for extra sources (MAG1..MAG9) and inside per-paper parts.
print-rules  prints the extraction rules and the JSON schema the session must write.
check     validates a facts file (one sub-agent's part, or the merged file) without deleting anything.
merge-parts  joins the per-paper part files into one session_input.
finalize  validates again (any invalid item = exit 1), runs the copy check against the extracted
          page text, resolves NSE symbols, lets code decide hard_event (D20), writes
          facts_<date>.json and run_report_<date>.json (engine/news/output.py) and, in a `finally`
          block, deletes every PDF, every `.pdf.txt` text file and the work folder (recorded in the
          report). A paper is READ only when every file was read as a PDF and every page reported;
          otherwise PARTIAL with a note naming the file(s) not read or read on the text route (C2).
          It prints a short READER SUMMARY block (counts per paper and extra source, red flags, expert
          stocks, themes) for the task's reply; the full expert/theme table goes only into the run report.
publish   commits ONLY those two files (+ runs.log and the fixed no-deploy marker website/vercel.json,
          engine/ops/nodeploy.py, WEB-03) to the orphan branch news-facts
          (<date>/facts_<date>.json, <date>/run_report_<date>.json) and pushes, retrying on HTTP 429.
          It refuses if anything else (a PDF, page text, a .txt file) would be staged, and refuses
          SYNTHETIC output.
dry-run   the whole path (prepare -> SYNTHETIC session facts -> check -> finalize) on in-memory
          SYNTHETIC PDFs (and one SYNTHETIC text-route file) in a temp folder; never publishes.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))
REPO = ENGINE.parent

from news import copycheck, facts, output, papers as paperlib, themes, validate  # noqa: E402
from news.resolver import Resolver, SectorMap  # noqa: E402
from ops import nodeploy  # noqa: E402

IST = paperlib.IST
PAPERS = paperlib.PAPERS
MODE = "claude_session"


class SessionError(Exception):
    pass


# ---------------------------------------------------------------- helpers
def outside_repo(path, what: str, repo: Path = REPO) -> Path:
    """Resolve `path`; refuse anything inside the repository (PDFs and page text must never be committable)."""
    p = Path(path).expanduser().resolve()
    r = Path(repo).resolve()
    if p == r or r in p.parents:
        raise SessionError(f"{what} {p} is inside the repository; use a folder under /tmp")
    return p


def _iso_utc(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _chunks(first: int, last: int, step: int) -> list[list[int]]:
    return [[a, min(a + step - 1, last)] for a in range(first, last + 1, step)]


def _short(name: str, n: int = 50) -> str:
    return name if len(name) <= n else name[:n - 3] + "..."


TEXT_SUFFIX = ".pdf.txt"
TEXT_ROUTE_NOTE = "text route (Drive file over 10 MB): page = text section, not printed page; pictures/charts not read"


def is_text_route(name: str) -> bool:
    """A Drive PDF's plain text saved by the session as `<Drive file name>.txt` (only `.pdf.txt` counts)."""
    return name.lower().endswith(TEXT_SUFFIX)


def text_sections(text: str, size: int) -> list[str]:
    """Consecutive sections of about `size` characters, cut at line boundaries (a single longer line is cut
    at its last space before `size`, else at `size`). Whitespace-only sections are dropped."""
    size = max(int(size), 1)
    out: list[str] = []
    cur = ""
    for line in text.splitlines(keepends=True):
        while len(line) > size:                     # an over-long line on its own
            if cur:
                out.append(cur)
                cur = ""
            cut = line.rfind(" ", 0, size) + 1 or size
            out.append(line[:cut])
            line = line[cut:]
        if cur and len(cur) + len(line) > size:
            out.append(cur)
            cur = ""
        cur += line
    if cur:
        out.append(cur)
    return [s for s in out if s.strip()]


def parts_note(entry: dict) -> str | None:
    """Names the parts of a paper with their page ranges (and any file not read). None for one clean PDF."""
    parts = entry.get("parts") or []
    failed = [x for x in parts if x["status"] == "FAILED"]
    if len(parts) <= 1 and not failed:
        return None

    def rng(x):
        unit = "text sections " if x.get("route") == "text" else "p."
        return f"{unit}{x['first_page']}-{x['last_page']}"
    bits = [f"'{_short(x['file_name'])}' " + (rng(x) if x["status"] == "OPENED"
                                               else "NOT READ (" + (x["note"] or "failed") + ")") for x in parts]
    return f"{len(parts)} files in upload order: " + "; ".join(bits)


def has_text_route(entry: dict) -> bool:
    """True when a file of the paper was read on the text route (a FAILED text file is already PARTIAL)."""
    return any(x.get("route") == "text" and x["status"] == "OPENED" for x in entry.get("parts") or [])


# ---------------------------------------------------------------- prepare
def prepare(pdf_dir, date: str, cfg: dict, work_dir=None, *, now: dt.datetime | None = None,
            repo: Path = REPO) -> dict:
    day = dt.date.fromisoformat(date)
    scfg = cfg["session"]
    pdf_dir = outside_repo(pdf_dir, "--pdf-dir", repo)
    work = outside_repo(work_dir or scfg["work_dir_default"].format(date=date), "--work-dir", repo)
    if not pdf_dir.is_dir():
        raise SessionError(f"--pdf-dir {pdf_dir} does not exist")
    if work.exists():
        if any(work.iterdir()) and not (work / "manifest.json").exists():
            raise SessionError(f"--work-dir {work} exists and is not an earlier news work folder")
        shutil.rmtree(work)
    work.mkdir(parents=True)

    # Upload times: the session saves the Drive listing as drive_files.json ([{name, createdTime}]).
    # Without it the local file time is used (a file downloaded today counts as today).
    listing = {}
    side = pdf_dir / "drive_files.json"
    if side.exists():
        try:
            listing = {x["name"]: x.get("createdTime") for x in json.loads(side.read_text(encoding="utf-8"))}
        except (ValueError, KeyError, TypeError):
            listing = {}
    files, texts_in, early_ignored = [], [], []
    for f in sorted(pdf_dir.iterdir()):
        if not f.is_file():
            continue
        if f.suffix.lower() == ".pdf":
            route, name = "pdf", f.name
        elif is_text_route(f.name):
            route, name = "text", f.name[:-4]       # identified exactly like the Drive PDF it came from
        else:
            continue
        created = listing.get(name) or listing.get(f.name)
        (files if route == "pdf" else texts_in).append(
            {"name": name, "path": str(f), "route": route, "local_name": f.name,
             "createdTime": created or _iso_utc(f.stat().st_mtime),
             "time_source": "drive" if created else "local file time"})
    pdf_names = {x["name"].lower() for x in files}
    for t in texts_in:                              # the PDF wins when both are in the folder
        if t["name"].lower() in pdf_names:
            early_ignored.append({"name": t["local_name"][:80], "reason": "text of a PDF that is also in the folder; "
                                  "the PDF is read (text route only for a Drive file over 10 MB)"})
        else:
            files.append(t)
    found = paperlib.identify(files, day, cfg["papers"])
    text_names = {x["name"][:80]: x["local_name"][:80] for x in files if x["route"] == "text"}
    ignored = early_ignored + [{**i, "name": text_names.get(i["name"], i["name"])} for i in found["ignored"]]
    step = int(scfg.get("pages_per_chunk", 4))
    min_chars = int(scfg.get("scanned_min_chars", 200))
    section_chars = int(scfg.get("text_section_chars", 12000))
    plan = []
    sources = [(p, found["papers"][p], cfg["papers"][p]["name"], False) for p in PAPERS]
    sources += [(x["code"], {"status": "FOUND", "files": x["files"], "note": None}, x["name"], True)
                for x in found.get("extras", [])]
    for p, rec, display, extra in sources:
        entry = {"paper": p, "name": display, "extra": extra, "status": rec["status"], "parts": [],
                 "pages_total": None, "pages_readable": 0, "pages": [], "chunks": [], "note": rec["note"]}
        if rec["status"] != "FOUND":
            if rec["status"] == "MISSING" and not entry["note"]:
                entry["note"] = "no file for today in the folder"
            plan.append(entry)
            continue
        seen: dict = {}
        offset = 0
        for f in rec["files"]:                              # upload order
            text_route = f["route"] == "text"
            part = {"file_name": f["name"], "route": f["route"], "pdf_path": None if text_route else f["path"],
                    "status": "OPENED", "first_page": None, "last_page": None, "pages": 0,
                    "date_basis": f["date_basis"], "time_source": f["time_source"], "note": None}
            if text_route:
                part["text_path"] = f["path"]
            fail = None
            try:
                if text_route:
                    raw = Path(f["path"]).read_text(encoding="utf-8")
                    texts = dict(enumerate(text_sections(raw, section_chars), start=1))
                    key = ("text", len(raw), hashlib.sha256(raw.encode("utf-8")).hexdigest())
                    if not texts:
                        fail = "text file is empty"
                else:
                    blob = Path(f["path"]).read_bytes()
                    texts = paperlib.page_texts(blob)
                    key = paperlib.duplicate_key(blob, texts)
            except Exception as e:      # a damaged file is a status, not a crash
                fail = f"{'text file could not be read' if text_route else 'PDF could not be opened'}: {type(e).__name__}"
            if fail:
                part.update(status="FAILED", note=fail)
                entry["parts"].append(part)
                continue
            if key in seen:
                what = "same length and text" if text_route else "same size, page count and first-page text"
                ignored.append({"name": f["local_name"][:80], "reason": f"exact duplicate of {seen[key][:60]} ({what})"})
                continue
            seen[key] = f["name"]
            (work / p).mkdir(exist_ok=True)
            for n, text in texts.items():
                page = offset + n
                tf = work / p / f"page_{page:03d}.txt"
                tf.write_text(text, encoding="utf-8")
                chars = len(text.strip())
                entry["pages"].append({"page": page, "file_name": f["name"], "file_page": n, "chars": chars,
                                       "scanned": False if text_route else chars < min_chars, "text_file": str(tf),
                                       "unit": "text_section" if text_route else "pdf_page"})
            part.update(first_page=offset + 1, last_page=offset + len(texts), pages=len(texts))
            entry["chunks"].extend(_chunks(offset + 1, offset + len(texts), step))
            offset += len(texts)
            entry["parts"].append(part)
        entry["pages_readable"] = offset
        failed = [x for x in entry["parts"] if x["status"] == "FAILED"]
        entry["pages_total"] = None if failed else offset     # unknown when a file could not be opened
        if offset == 0:
            entry["status"] = "FAILED"
        notes = [parts_note(entry)]
        if extra:
            notes.append("extra source (not one of FE, ET, Mint, BS): read and reported like a paper")
        if any(x["date_basis"] == "upload time" for x in entry["parts"]):
            src = sorted({x["time_source"] for x in entry["parts"] if x["date_basis"] == "upload time"})
            notes.append(f"identified by upload time ({', '.join(src)}); no date in the file name")
        entry["note"] = "; ".join(n for n in notes if n) or None
        plan.append(entry)
    manifest = {"schema_version": "news-session-manifest-1.2", "date": date, "mode": MODE,
                "created_at_ist": (now or dt.datetime.now(IST)).astimezone(IST).isoformat(timespec="seconds"),
                "pdf_dir": str(pdf_dir), "work_dir": str(work),
                "pdf_files": sum(1 for x in files if x["route"] == "pdf"), "text_files": len(texts_in),
                "text_section_chars": section_chars, "papers": plan, "ignored_files": ignored}
    (work / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def _unit(routes) -> str:
    return {frozenset({"text"}): "text sections", frozenset({"pdf", "text"}): "pages + text sections"}.get(
        frozenset(routes), "pages")


def parts_dir_default(date: str) -> str:
    return f"/tmp/news_parts_{date}"


def paper_block(m: dict, e: dict, parts_dir: str | None = None) -> str:
    """The self-contained plan for ONE paper or extra source, for one reading sub-agent."""
    code, date = e["paper"], m["date"]
    parts_dir = parts_dir or parts_dir_default(date)
    kind = "extra source" if e.get("extra") else "paper"
    scanned = [x["page"] for x in e["pages"] if x["scanned"]]
    routes = {x.get("route", "pdf") for x in e["parts"] if x["status"] == "OPENED"}
    lines = [f"=== PAPER BLOCK {code} ({e.get('name') or code}, {kind}) - one reading sub-agent ===",
             f"code: {code} | paper pages 1-{e['pages_readable']} ({e['pages_readable']} {_unit(routes)} in "
             f"{len(e['parts'])} file(s)) | chunks: " + ", ".join(f"{a}-{b}" for a, b in e["chunks"])]
    if scanned:
        lines.append(f"SCANNED pages {scanned}: read these from the page image")
    for i, x in enumerate(e["parts"], start=1):
        if x["status"] == "OPENED" and x.get("route") == "text":
            lines.append(f"file {i} '{x['file_name']}' (TEXT ROUTE: Drive file over 10 MB, text only, no page "
                         f"images) = sections {x['first_page']}-{x['last_page']}: read ONLY the page_NNN.txt files "
                         f"(page_NNN.txt = text section NNN); no PDF Read - rule 11")
        elif x["status"] == "OPENED":
            lines.append(f"file {i} '{x['file_name']}' = paper pages {x['first_page']}-{x['last_page']} "
                         f"(its own PDF pages 1-{x['pages']}): {x['pdf_path']}")
        else:
            lines.append(f"file {i} '{x['file_name']}': NOT READ - {x['note']}")
    lines += [f"page text: {m['work_dir']}/{code}/page_NNN.txt (NNN = paper page"
              + ("; for a TEXT ROUTE file NNN = text section NNN, see rule 11" if "text" in routes else "") + ")",
              f"rules: python engine/news/session_mode.py print-rules --paper {code} --date {date}",
              f"write: {parts_dir}/{code}.json = {{\"date\": \"{date}\", \"papers\": {{\"{code}\": <chunk for ALL "
              f"{e['pages_readable']} pages>}}}}",
              f"self-check: python engine/news/session_mode.py check --facts-in {parts_dir}/{code}.json "
              f"--work-dir {m['work_dir']}   (repeat until PASS)",
              f"=== END {code} ==="]
    return "\n".join(lines)


def plan_text(m: dict, parts_dir: str | None = None) -> str:
    parts_dir = parts_dir or parts_dir_default(m["date"])
    found = [e for e in m["papers"] if e["status"] == "FOUND"]
    lines = [f"Reading plan for {m['date']} (work folder {m['work_dir']}): {len(found)} source(s) to read in full, "
             "one sub-agent each, in parallel. No time box: every page of every source is read."]
    for e in m["papers"]:
        tag = f"{e['paper']} ({e.get('name') or e['paper']}{', extra source' if e.get('extra') else ''})"
        if e["status"] != "FOUND":
            lines.append(f"- {tag}: {e['status']} - {e['note'] or ''}".rstrip(" -"))
            continue
        scanned = [x["page"] for x in e["pages"] if x["scanned"]]
        routes = {x.get("route", "pdf") for x in e["parts"] if x["status"] == "OPENED"}
        unit = _unit(routes)
        lines.append(f"- {tag}: {e['pages_readable']} {unit} in {len(e['parts'])} file(s); chunks "
                     + ", ".join(f"{a}-{b}" for a, b in e["chunks"])
                     + (f"; SCANNED pages {scanned}: read these from the page image" if scanned else "")
                     + ("; TEXT ROUTE file(s): see its paper block and rule 11" if "text" in routes else ""))
    for i in m["ignored_files"]:
        lines.append(f"- ignored: {i['name']} ({i['reason']})")
    lines.append("")
    for e in found:
        lines.append(paper_block(m, e, parts_dir))
        lines.append("")
    lines.append(f"Then (lead): python engine/news/session_mode.py merge-parts --parts-glob '{parts_dir}/*.json' "
                 f"--date {m['date']} --out /tmp/facts_in_{m['date']}.json; check; finalize; publish.")
    return "\n".join(lines)


# ---------------------------------------------------------------- rules
RULES = """NEWSPAPER READING RULES (claude_session mode) - follow exactly.
0. FULL READ, NO TIME BOX. Read every page of every paper and extra source in the plan, completely. There is
   no time limit: if reading is not finished by 10:30 IST, keep reading until every page is done; only then
   merge, check, finalize, publish and dispatch the morning run. Never stop early and never leave pages out
   to save time. PARTIAL or FAILED is allowed only for a real failure (a file that cannot be opened, a page
   that cannot be read, a session limit): write the reason (page_notes UNREADABLE, and in the reply) and
   retry that paper ONCE before reporting it.
1. Read EVERY page of every paper in the plan, chunk by chunk. Use the page text file AND the PDF page
   (Read the PDF with its page range). A page marked SCANNED has little or no text: read its page image.
   Extra sources (codes MAG1..MAG9: magazines or other files Sir added to the folder) are read exactly
   like a paper, with the same rules and fields.
   A file on the TEXT ROUTE has no PDF and no page image: see rule 11.
2. Report every page in page_notes: READ, NO_RELEVANT_CONTENT or UNREADABLE. Page numbers are the PAPER
   page numbers of the plan. A paper uploaded as several files (parts, supplements) is numbered on in
   upload order: if file 1 has 20 pages, page 1 of file 2 is paper page 21. The plan shows each file's range.
3. Numbers exactly as printed, as text: "Rs 1,250", "1,240-1,260", "6.5%". Never compute, round, convert,
   infer or complete a number, a date, a name or a view.
4. summary: your own words, 40 words or fewer, never more than 12 consecutive words copied from the paper
   (aim for no run longer than 8). Code removes copied summaries and trims long ones.
5. Stock calls: one entry per company per recommendation with company_text, ticker_text (only if printed),
   action_text as printed, action (BUY/SELL/HOLD/ACCUMULATE/REDUCE/ADD/BOOK_PROFIT/AVOID, else OTHER),
   entry_text, target_text, stop_loss_text, horizon_text, expert_name, firm, call_type
   (technical/fundamental/derivatives/other), page. A view on a sector or the market is not a stock call.
6. Red flags about a listed company: type must be one of
   {types}
   or "other" with other_text. Set below_investment_grade_or_default / alleged_by_regulator to true or
   false only when the page says so, else null. Code decides hard_event; you do not.
7. Views: record whatever the paper discusses - market/index views (market_views), and sector, commodity,
   policy, macro, currency, rates, global and theme views (views, with kind). Company news that is not a
   red flag goes in company_news. Printed statistics go in macro_figures.
8. Unknown stays unknown: null for anything not printed, empty lists when there is nothing of a kind.
   Never guess an NSE symbol; code resolves company names.
9. No opinions of your own, no recommendations, no orders.
10. Never commit, upload or paste PDFs or page text anywhere. Only finalize's output is published.
11. TEXT ROUTE (a Drive file over the connector's 10 MB limit, saved as its plain text `<name>.pdf.txt`):
   for a paper on the TEXT ROUTE, `page` in every item and in page_notes means the TEXT SECTION number of
   the plan (page_NNN.txt = text section NNN), NOT the printed page number. Read every section fully from
   its text file; there is no PDF and no page image to Read. Tables and stock prices come as plain lines:
   take numbers only where the line makes clear what they belong to, else leave them out (rule 3).
   Such a paper is PARTIAL at best (code sets it); report every section in page_notes as for pages.

PARALLEL READING: one sub-agent per paper or extra source. Each sub-agent gets ONE paper block from
  `prepare` plus these rules (print-rules --paper CODE), reads ALL pages of that source, writes only its
  part file {{"date": "YYYY-MM-DD", "papers": {{"CODE": <chunk>}}}} and runs `check` on it until PASS.
  The lead then runs merge-parts (one part per code), check on the merged file, finalize and publish.
FILE TO WRITE (e.g. /tmp/facts_in.json, or one part file per paper): one JSON object
  {{"date": "YYYY-MM-DD", "papers": {{"FE": <chunk>, "ET": <chunk>, "Mint": <chunk>, "BS": <chunk>, "MAG1": <chunk>}}}}
Paper codes exactly FE, ET, Mint, BS (contract C1); extra sources use the code the plan gives them
  (MAG1..MAG9). Leave out a source that was not in the plan. Each <chunk> covers ALL pages of that source
  (all its files):
  {{"page_notes": [...], "market_views": [...], "views": [...], "stock_calls": [...],
    "company_news": [...], "red_flags": [...], "macro_figures": [...]}}
Every item has exactly the fields in the schema below (all required; use null when not printed).
Run `check` until it says PASS (on each part, then on the merged file), then `finalize`, then `publish`.

FIELDS PER ITEM (all required, in this exact naming):
{fields}

JSON SCHEMA of one <chunk> (ai_chunk, every $ref expanded; the file is session_input in engine/news/schema.json):
{schema}
"""


def rules_text(paper: str | None = None, date: str | None = None, parts_dir: str | None = None) -> str:
    chunk = validate.inline("ai_chunk")
    fields = []
    for k, sub in chunk["properties"].items():
        props = sub["items"]["properties"]
        desc = []
        for name, spec in props.items():
            if "enum" in spec:
                desc.append(f"{name} ({'/'.join(str(x) for x in spec['enum'] if x is not None)})")
            else:
                t = spec.get("type")
                desc.append(f"{name}{' or null' if isinstance(t, list) and 'null' in t else ''}")
        fields.append(f"  {k}: " + ", ".join(desc))
    text = RULES.format(types=", ".join(validate.RED_FLAG_TYPES[:-1]), fields="\n".join(fields),
                        schema=json.dumps(chunk, separators=(",", ":")))
    if paper:
        if not paperlib.SOURCE_CODE_RE.match(paper):
            raise SessionError(f"--paper {paper!r} is not FE, ET, Mint, BS or MAG1..MAG9")
        d = date or "YYYY-MM-DD"
        part = f"{parts_dir or parts_dir_default(d)}/{paper}.json"
        text = (f"YOU ARE THE READING SUB-AGENT FOR {paper} ONLY ({d}). Read every page of {paper} (its paper block "
                f"from `prepare`), write {part} as {{\"date\": \"{d}\", \"papers\": {{\"{paper}\": <chunk>}}}}, run "
                f"`python engine/news/session_mode.py check --facts-in {part} --work-dir <work folder>` until it "
                f"says PASS, then report back: pages read, items per list, any UNREADABLE page with the reason. "
                f"Do not merge, finalize or publish; the lead does that.\n\n") + text
    return text


# ---------------------------------------------------------------- check
def load_manifest(work_dir, repo: Path = REPO) -> dict:
    work = outside_repo(work_dir, "--work-dir", repo)
    mf = work / "manifest.json"
    if not mf.exists():
        raise SessionError(f"no manifest.json in {work}; run prepare first")
    return json.loads(mf.read_text(encoding="utf-8"))


def check_facts_in(doc, manifest: dict) -> tuple[list[str], dict]:
    """-> (problems, per-paper results {paper: (kept, drops, confirmed)}). No problems = usable."""
    problems = validate.validate_def(doc, "session_input")
    results = {}
    if problems:
        return problems, results
    if doc["date"] != manifest["date"]:
        problems.append(f"facts date {doc['date']} differs from the manifest date {manifest['date']}")
    by = {e["paper"]: e for e in manifest["papers"]}
    for p, chunk in doc["papers"].items():
        e = by.get(p)
        if not e or e["status"] != "FOUND":
            problems.append(f"{p}: not in today's plan (status {e['status'] if e else 'unknown'})")
            continue
        kept, drops, confirmed = facts.check_chunk(chunk, 1, e["pages_readable"])
        problems.extend(f"{p} {d}" for d in drops)
        results[p] = (kept, drops, confirmed)
    return problems, results


def _code_order(code: str) -> tuple:
    return (0, PAPERS.index(code)) if code in PAPERS else (1, int(code[3:]) if paperlib.is_extra_code(code) else 99)


def merge_parts(part_files, date: str) -> tuple[dict | None, list[str]]:
    """Per-paper part files (each a session_input with one or more papers) -> one session_input.

    -> (merged doc or None, problems). Every part must be schema-valid and for `date`; a paper code may
    appear in only one part (two parts for one paper = a problem, never a silent overwrite)."""
    problems, merged, owner = [], {}, {}
    files = sorted(Path(f) for f in part_files)
    if not files:
        return None, ["no part files matched"]
    for f in files:
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            problems.append(f"{f.name}: unreadable ({type(e).__name__})")
            continue
        errs = validate.validate_def(doc, "session_input")
        if errs:
            problems.extend(f"{f.name}: {x}" for x in errs[:10])
            continue
        if doc["date"] != date:
            problems.append(f"{f.name}: date {doc['date']} is not {date}")
            continue
        if not doc["papers"]:
            problems.append(f"{f.name}: holds no paper")
        for code, chunk in doc["papers"].items():
            if code in owner:
                problems.append(f"{code} is in two part files ({owner[code]} and {f.name}); keep one")
                continue
            owner[code] = f.name
            merged[code] = chunk
    if problems:
        return None, problems
    return {"date": date, "papers": {c: merged[c] for c in sorted(merged, key=_code_order)}}, []


# ---------------------------------------------------------------- finalize
def _is_paper_file(f: Path) -> bool:
    """A downloaded PDF or a text-route `.pdf.txt` (page text): neither may survive finalize."""
    return f.suffix.lower() == ".pdf" or is_text_route(f.name)


def _delete(manifest: dict | None, work: Path | None, report: dict) -> None:
    pdf_dir = Path(manifest["pdf_dir"]) if manifest and manifest.get("pdf_dir") else None
    if pdf_dir and pdf_dir.is_dir():
        for f in list(pdf_dir.rglob("*")):
            if f.is_file() and (_is_paper_file(f) or f.name == "drive_files.json"):
                try:
                    f.unlink()
                except OSError:
                    pass
        try:
            pdf_dir.rmdir()                      # only when nothing else is left in it
        except OSError:
            pass
    if work is not None:
        shutil.rmtree(work, ignore_errors=True)
    report["pdfs_deleted"] = not (pdf_dir and pdf_dir.exists() and any(
        _is_paper_file(f) for f in pdf_dir.rglob("*")))
    report["temp_dir_removed"] = not (work is not None and work.exists())


def _failed_note(e: dict) -> str:
    names = ", ".join(f"'{_short(x['file_name'])}'" for x in e["parts"] if x["status"] == "FAILED")
    return f"file(s) not read: {names}"


def finalize(facts_in, work_dir, date: str, out_dir, cfg: dict, *, now: dt.datetime | None = None,
             resolver=None, sectors=None, repo: Path = REPO, mode: str = MODE) -> tuple[int, dict]:
    now = now or dt.datetime.now(IST)
    report = output.new_report(date, mode, now)
    items = output.empty_items()
    papers = {p: output.paper_rec(p, "NOT_RUN") for p in PAPERS}
    manifest, work, status, code = None, None, "FAILED", 1
    try:
        work = outside_repo(work_dir, "--work-dir", repo)
        manifest = load_manifest(work, repo)
        if manifest["date"] != date:
            raise SessionError(f"manifest is for {manifest['date']}, not {date}")
        report["ignored_files"] = manifest["ignored_files"]
        report["pdfs_downloaded"] = manifest.get("pdf_files", 0) + manifest.get("text_files", 0)  # PDFs + text-route files
        try:
            doc = json.loads(Path(facts_in).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise SessionError(f"facts file unreadable: {type(e).__name__}") from None
        problems, results = check_facts_in(doc, manifest)
        if problems:
            report["errors"].append(f"facts file failed validation ({len(problems)} problem(s))")
            report["items_dropped"].extend(problems[:200])
            raise SessionError("validation failed")
        if resolver is None:
            resolver = make_resolver(cfg, repo)
        sectors = sectors or SectorMap.from_file(repo / cfg["sector_map"])
        report["resolver"]["master_loaded"] = resolver.master_available
        if not resolver.master_available:
            report["errors"].append(f"symbol master {cfg['resolver']['symbol_master']} not found: only aliases resolve")
        counters: dict = {}
        for e in manifest["papers"]:
            p = e["paper"]
            nm = e.get("name") if e.get("extra") else None
            if e["status"] == "FAILED" and e.get("parts"):
                papers[p] = output.paper_rec(p, "FAILED", note=_failed_note(e), name=nm)
                continue
            if e["status"] != "FOUND":
                papers[p] = output.paper_rec(p, e["status"], note=e["note"], name=nm)
                continue
            n = e["pages_readable"]
            if p not in results:
                papers[p] = output.paper_rec(p, "FAILED", e["pages_total"], 0, list(range(1, n + 1)),
                                             "; ".join(filter(None, ["in today's plan but not read by the session",
                                                                     e["note"]])), name=nm)
                continue
            kept, _, confirmed = results[p]
            # copy check against the extracted text of all the paper's files; scanned pages count as no text
            texts = {x["page"]: ("" if x["scanned"] else Path(x["text_file"]).read_text(encoding="utf-8"))
                     for x in e["pages"]}
            built, cclog = facts.build_items(p, date, kept, copycheck.PaperText(texts, cfg["copy_check"]["max_run_words"]),
                                             resolver=resolver, sectors=sectors, copy_cfg=cfg["copy_check"],
                                             counters=counters)
            for k in facts.LISTS:
                items[k].extend(built[k])
            report["copy_check"]["log"].extend(cclog)
            unconfirmed = [x for x in range(1, n + 1) if x not in confirmed]
            failed_parts = any(x["status"] == "FAILED" for x in e["parts"])
            text_route = has_text_route(e)          # never READ: no printed page numbers, no pictures
            report["pages_read"] += len(confirmed)
            notes = [TEXT_ROUTE_NOTE if text_route else None, _failed_note(e) if failed_parts else None,
                     f"{len(unconfirmed)} page(s) not reported in page_notes" if unconfirmed else None, e["note"]]
            papers[p] = output.paper_rec(p, "PARTIAL" if (unconfirmed or failed_parts or text_route) else "READ",
                                         e["pages_total"], len(confirmed), unconfirmed,
                                         "; ".join(x for x in notes if x) or None, name=nm)
        res_counts: dict = {}
        for k in ("stock_calls", "company_news", "red_flags"):
            for it in items[k]:
                s = it["derived"]["resolution"]["status"]
                res_counts[s] = res_counts.get(s, 0) + 1
        report["resolver"]["counts"] = res_counts
        statuses = [papers[p]["status"] for p in PAPERS]
        extra_st = [v["status"] for k, v in papers.items() if paperlib.is_extra_code(k)]
        attempted = [s for s in statuses + extra_st if s in ("READ", "PARTIAL", "FAILED")]
        if not attempted:
            status, code = "NO_PAPERS", 0
        elif all(s == "FAILED" for s in attempted):
            report["errors"].append("every paper in the plan failed")
        else:
            # OK = all four papers READ and every extra source of the day READ
            status, code = ("OK" if statuses.count("READ") == 4 and all(x == "READ" for x in extra_st)
                            else "PARTIAL"), 0
    except SessionError as e:
        report["errors"].append(str(e))
    finally:
        _delete(manifest, work, report)
    if not report["pdfs_deleted"] or not report["temp_dir_removed"]:
        report["errors"].append("a PDF, a .pdf.txt text file or the work folder could not be deleted")
        status, code = "FAILED", 1
    try:
        report["reader_summary"], report["expert_theme_table"] = reader_summary(date, papers, items, repo=repo)
    except Exception as e:          # the summary is a convenience: it never fails the run
        report["reader_summary"] = {"error": f"summary not built: {type(e).__name__}"}
    return output.write_outputs(report, papers, items, status, code, Path(out_dir))


def reader_summary(date: str, papers: dict, items: dict, *, repo: Path = REPO, theme_map=None,
                   universe=None) -> tuple[dict, dict]:
    """-> (short counts block for the task's reply, full expert/theme table for the run report only).

    Counts per paper and extra source, red flags per source, expert calls and the NSE stocks they name,
    and the themes the views name (engine/config/theme_map.json). Facts only: no rank, no decision."""
    doc = {"kind": "newspaper_facts", "date": date, "items": items,
           "extra_sources": [v for k, v in papers.items() if paperlib.is_extra_code(k)]}
    per = {}
    for k, lst in items.items():
        for it in lst:
            c = it["source"]["paper"]
            per[c] = per.get(c, 0) + 1
    sources = []
    for code in sorted(papers, key=_code_order):
        r = papers[code]
        sources.append({"paper": code, "name": r.get("name") or paperlib.DISPLAY.get(code, code),
                        "status": r["status"], "pages_read": r["pages_read"], "pages_total": r["pages_total"],
                        "items": per.get(code, 0)})
    flags: dict = {}
    for it in items.get("red_flags", []):
        flags[it["source"]["paper"]] = flags.get(it["source"]["paper"], 0) + 1
    experts = themes.expert_rows([doc])
    try:
        tm = theme_map or themes.load_theme_map()
        mentions = themes.theme_mentions([doc], tm)
        uni = universe if universe is not None else themes.load_universe(repo / "engine" / "config" / "universe" /
                                                                         "nifty500.csv")
        struct = themes.load_structure()
        by_id = {t["id"]: t for t in tm["themes"]}
        table_themes = []
        for m in mentions:
            st = themes.theme_stocks(by_id[m["theme"]], uni, struct, tm.get("name_source", ""))
            table_themes.append({**m, "label": by_id[m["theme"]]["label"],
                                 "stocks": [{"symbol": x["symbol"], "match": x["match"]} for x in st]})
        theme_err = None
    except (OSError, ValueError, KeyError) as e:
        mentions, table_themes, theme_err = [], [], f"theme map not usable: {type(e).__name__}"
    summary = {"date": date, "sources": sources,
               "red_flags": {"total": sum(flags.values()), "by_source": flags},
               "expert_calls": len(experts),
               "expert_stocks": len({e["symbol"] for e in experts if e["symbol"]}),
               "expert_calls_unresolved": sum(1 for e in experts if not e["symbol"]),
               "themes": sorted({m["theme"] for m in mentions}), "theme_mentions": len(mentions)}
    if theme_err:
        summary["themes_error"] = theme_err
    table = {"note": "Facts only (paper, page, date); ranks and decisions are added by the morning engine run "
                     "(engine/news/themes.analyse). Not for the chat reply.",
             "experts": experts, "themes": table_themes}
    return summary, table


def summary_block(rep: dict) -> str:
    """The short block the 09:30 task quotes in its reply (the full table stays in the run report)."""
    s = rep.get("reader_summary") or {}
    if not s or "sources" not in s:
        return f"READER SUMMARY {rep.get('date')}: status {rep.get('status')} (no summary: {s.get('error', 'n/a')})"
    lines = [f"READER SUMMARY {s['date']} - status {rep.get('status')}"]
    for x in s["sources"]:
        pages = f"{x['pages_read']}/{x['pages_total'] if x['pages_total'] is not None else '?'} pages"
        lines.append(f"  {x['paper']:<5} {x['name'][:28]:<28} {x['status']:<9} {pages}, {x['items']} items")
    rf = s["red_flags"]
    lines.append(f"  red flags: {rf['total']}" + (" (" + ", ".join(f"{k} {v}" for k, v in
                                                               sorted(rf['by_source'].items(),
                                                                      key=lambda kv: _code_order(kv[0]))) + ")"
                                                  if rf["total"] else ""))
    lines.append(f"  expert calls: {s['expert_calls']} on {s['expert_stocks']} NSE stocks"
                 f" ({s['expert_calls_unresolved']} unresolved)")
    lines.append(f"  themes: {len(s['themes'])}" + (f" ({', '.join(s['themes'][:12])})" if s["themes"] else "")
                 + (f" - {s['themes_error']}" if s.get("themes_error") else ""))
    return "\n".join(lines)


def _csv_rows(path: Path) -> list[dict]:
    with Path(path).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def make_resolver(cfg: dict, repo: Path = REPO, master_rows=None) -> Resolver:
    r = cfg["resolver"]
    amb = _csv_rows(repo / r["ambiguous"])
    if master_rows is not None:
        return Resolver(master_rows, _csv_rows(repo / r["aliases"]), ambiguous_rows=amb,
                        fuzzy_min_ratio=r["fuzzy_min_ratio"], fuzzy_min_margin=r["fuzzy_min_margin"])
    return Resolver.from_files(repo / r["symbol_master"], repo / r["aliases"], repo / r["ambiguous"],
                               fuzzy_min_ratio=r["fuzzy_min_ratio"], fuzzy_min_margin=r["fuzzy_min_margin"])


# ---------------------------------------------------------------- SYNTHETIC dry run
def dry_run(date: str, out_dir, cfg: dict, *, now: dt.datetime | None = None, tmp_root=None) -> tuple[int, dict]:
    """The whole claude_session path on SYNTHETIC in-memory PDFs (temp folder outside the repo), no publish."""
    from news import synthetic
    tmp = outside_repo(tempfile.mkdtemp(prefix="news_dry_", dir=tmp_root), "dry-run temp folder")
    try:
        pdf_dir = tmp / "pdfs"
        synthetic.write_day(pdf_dir, dt.date.fromisoformat(date))
        m = prepare(pdf_dir, date, cfg, tmp / "work", now=now)
        fi = tmp / "facts_in.json"
        fi.write_text(json.dumps(synthetic.session_facts(m)), encoding="utf-8")
        return finalize(fi, tmp / "work", date, out_dir, cfg, now=now, mode="dry_run",
                        resolver=make_resolver(cfg, master_rows=synthetic.SYNTHETIC_MASTER))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def summary_line(rep: dict) -> str:
    return (" ".join(f"{p['paper']}={p['status']}" for p in rep["papers"] + rep.get("extra_sources", [])) +
            f" | pages read {rep['pages_read']} | items {sum(rep['items_kept'].values())} | "
            f"copy check {rep['copy_check']['counts']} | PDFs deleted {rep['pdfs_deleted']} | "
            f"work folder removed {rep['temp_dir_removed']}")


# ---------------------------------------------------------------- publish
def _git(args, cwd, runner=subprocess.run):
    return runner(["git", *args], cwd=str(cwd), capture_output=True, text=True)


def publish(out_dir, date: str, cfg: dict, *, repo: Path = REPO, remote: str = "origin",
            runner=subprocess.run, sleep=time.sleep) -> int:
    scfg = cfg["session"]
    branch = scfg.get("publish_branch", "news-facts")
    out = Path(out_dir).resolve()
    rep_f, facts_f = out / f"run_report_{date}.json", out / f"facts_{date}.json"
    if not rep_f.exists():
        print(f"publish: {rep_f} not found")
        return 1
    rep = json.loads(rep_f.read_text(encoding="utf-8"))
    status = rep.get("status", "?")
    if rep.get("mode") != MODE or rep.get("synthetic") is not False:
        print(f"publish: REFUSED - only real {MODE} output is published (this is mode {rep.get('mode')!r})")
        return 1
    if facts_f.exists():
        fdoc = json.loads(facts_f.read_text(encoding="utf-8"))
        errs = validate.validate_def(fdoc, "facts_file")
        if not errs and (fdoc["mode"] != MODE or fdoc["synthetic"]):
            errs = [f"facts file mode {fdoc['mode']!r} is not {MODE}"]
        if errs:
            print("publish: facts file is not schema-valid: " + "; ".join(errs[:3]))
            return 1
    tmp = Path(tempfile.mkdtemp(prefix="news_pub_"))
    wt = tmp / "wt"
    try:
        if _git(["fetch", "-q", remote, branch], repo, runner).returncode == 0:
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
        (wt / date).mkdir(exist_ok=True)
        for f in (facts_f, rep_f):
            if f.exists():
                shutil.copyfile(f, wt / date / f.name)
        with (wt / "runs.log").open("a", encoding="utf-8") as fh:
            fh.write(f"{date} {status} {MODE} {dt.datetime.now(IST).isoformat(timespec='seconds')}\n")
        nodeploy.write(wt)          # WEB-03: this branch must never start a Vercel build
        _git(["add", "-A"], wt, runner)
        staged = [s for s in _git(["diff", "--cached", "--name-only"], wt, runner).stdout.splitlines() if s.strip()]
        allowed = {f"{date}/facts_{date}.json", f"{date}/run_report_{date}.json", "runs.log", nodeploy.VERCEL_PATH}
        bad = [s for s in staged if s.lower().endswith((".pdf", ".txt")) or s not in allowed]   # no PDF, no page text
        if bad:
            print(f"publish: REFUSED - would stage files other than the facts/report: {bad[:5]}")
            return 1
        if not staged:
            print("publish: nothing changed")
            return 0
        c = _git(["-c", "user.name=news-reader-bot", "-c", "user.email=news-reader-bot@users.noreply.github.com",
                  "commit", "-qm", f"news facts {date} ({MODE}, {status})"], wt, runner)
        if c.returncode != 0:
            print(f"publish: commit failed: {c.stderr.strip()[:200]}")
            return 1
        tries = int(scfg.get("push_retries", 6))
        for i in range(tries):
            p = _git(["-c", "push.negotiate=true", "push", "-q", remote, branch], wt, runner)
            if p.returncode == 0:
                print(f"publish: pushed {date}/facts_{date}.json + run_report to {branch} (status {status})")
                print(summary_block(rep))
                return 0
            if "429" not in (p.stderr + p.stdout) or i == tries - 1:
                print(f"publish: push failed: {p.stderr.strip()[:200]}")
                return 1
            sleep(float(scfg.get("push_retry_sleep_s", 15)))
        return 1
    finally:
        _git(["worktree", "remove", "--force", str(wt)], repo, runner)
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="the newspaper reader's tools (mode claude_session)")
    ap.add_argument("--config", default=str(ENGINE / "config" / "news_reader.json"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    a1 = sub.add_parser("prepare")
    a1.add_argument("--pdf-dir", required=True)
    a1.add_argument("--date", required=True)
    a1.add_argument("--work-dir")
    ar = sub.add_parser("print-rules")
    ar.add_argument("--paper", help="print the rules for ONE reading sub-agent (FE, ET, Mint, BS or MAG1..MAG9)")
    ar.add_argument("--date")
    ar.add_argument("--parts-dir", help="folder of the per-paper part files (default /tmp/news_parts_<date>)")
    am = sub.add_parser("merge-parts")
    am.add_argument("--parts-glob", required=True, help="e.g. '/tmp/news_parts_D/*.json' (quote it)")
    am.add_argument("--date", required=True)
    am.add_argument("--out", required=True)
    a2 = sub.add_parser("check")
    a2.add_argument("--facts-in", required=True)
    a2.add_argument("--work-dir", required=True)
    a3 = sub.add_parser("finalize")
    for k in ("--facts-in", "--work-dir", "--date", "--out"):
        a3.add_argument(k, required=True)
    a4 = sub.add_parser("publish")
    a4.add_argument("--out", required=True)
    a4.add_argument("--date", required=True)
    a4.add_argument("--remote", default="origin")
    a5 = sub.add_parser("dry-run", help="offline run on SYNTHETIC papers (no network, never publishes)")
    a5.add_argument("--date", help="paper date YYYY-MM-DD (default: today in IST)")
    a5.add_argument("--out", help="output folder (default engine/reports/news_dry_run)")
    a = ap.parse_args(argv)
    try:
        cfg = output.load_config(Path(a.config))
        if getattr(a, "date", None):
            dt.date.fromisoformat(a.date)
    except (ValueError, OSError) as e:
        print(f"session_mode: config/date error: {e}")
        print("news_reader STATUS=FAILED exit=1")
        return 1
    try:
        if a.cmd == "prepare":
            m = prepare(a.pdf_dir, a.date, cfg, a.work_dir)
            print(plan_text(m))
            return 0
        if a.cmd == "print-rules":
            print(rules_text(a.paper, a.date, a.parts_dir))
            return 0
        if a.cmd == "merge-parts":
            import glob
            out = outside_repo(a.out, "--out")
            doc, problems = merge_parts(glob.glob(a.parts_glob), a.date)
            for pr in problems[:50]:
                print("merge-parts:", pr)
            if doc is None:
                print(f"merge-parts: FAIL ({len(problems)} problem(s)) - nothing written")
                return 1
            out.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            print(f"merge-parts: PASS - {len(doc['papers'])} source(s) ({', '.join(doc['papers'])}) -> {out}")
            return 0
        if a.cmd == "check":
            m = load_manifest(a.work_dir)
            try:
                doc = json.loads(Path(a.facts_in).read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                print(f"check: FAIL - facts file unreadable ({type(e).__name__}: {str(e)[:120]})")
                return 1
            problems, results = check_facts_in(doc, m)
            for pr in problems[:50]:
                print("check:", pr)
            if problems:
                print(f"check: FAIL ({len(problems)} problem(s)) - fix the facts file and run check again")
                return 1
            for p, (_, _, confirmed) in results.items():
                total = next(e["pages_readable"] for e in m["papers"] if e["paper"] == p)
                missing = [n for n in range(1, total + 1) if n not in confirmed]
                if missing:
                    print(f"check: note {p} pages not in page_notes: {missing}")
            absent = [e["paper"] for e in m["papers"] if e["status"] == "FOUND" and e["paper"] not in results]
            if absent:
                print(f"check: note {', '.join(absent)} in today's plan but not in this file (fine for one "
                      "sub-agent's part; the merged file must hold every source)")
            print(f"check: PASS ({', '.join(results) or 'no paper'})")
            return 0
        if a.cmd in ("finalize", "dry-run"):
            if a.cmd == "finalize":
                out = a.out
                code, rep = finalize(a.facts_in, a.work_dir, a.date, out, cfg)
            else:
                out = a.out or str(ENGINE / "reports" / "news_dry_run")
                code, rep = dry_run(a.date or dt.datetime.now(IST).date().isoformat(), out, cfg)
            print(summary_line(rep))
            print(summary_block(rep))
            for e in rep["errors"][:10]:
                print("note:", e)
            for d in rep["items_dropped"][:20]:
                print("problem:", d)
            print(f"news_reader STATUS={rep['status']} exit={code} out={out}")
            return code
        if a.cmd == "publish":
            return publish(a.out, a.date, cfg, remote=a.remote)
    except SessionError as e:
        print(f"session_mode {a.cmd}: {e}")
        return 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
