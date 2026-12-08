"""claude_session mode (primary): a daily Claude scheduled task reads the newspapers itself.

No AI API key and no service account. The scheduled Claude session downloads today's PDFs from
Sir's Drive folder with its Google Drive connector (Sir's own login) into a folder under /tmp,
then uses these strict tools before and after its own reading:

  python engine/news/session_mode.py prepare  --pdf-dir /tmp/news_pdfs --date 2026-12-08 [--work-dir DIR]
  python engine/news/session_mode.py print-rules
  python engine/news/session_mode.py check    --facts-in /tmp/facts_in.json --work-dir DIR
  python engine/news/session_mode.py finalize --facts-in /tmp/facts_in.json --work-dir DIR --date 2026-12-08 --out /tmp/news_out
  python engine/news/session_mode.py publish  --out /tmp/news_out --date 2026-12-08

prepare   identifies FE / ET / Mint / BS (same name patterns and IST fallback as the API mode),
          extracts each page's text with pypdf into a work folder OUTSIDE the repo (default
          /tmp/news_work_<date>), writes manifest.json (paper, page, characters, scanned flag) and
          prints the reading plan. A scanned page (too little text) must be read from the page
          image (the Read tool shows PDF pages as images). A missing paper is a status, not a crash.
print-rules  prints the extraction rules and the JSON schema the session must write.
check     validates the session's facts file without deleting anything (use it until it passes).
finalize  validates again (any invalid item = exit 1), runs the copy check against the extracted
          page text, resolves NSE symbols, lets code decide hard_event (D20), writes
          facts_<date>.json and run_report_<date>.json in exactly the shapes run_reader.py writes,
          and in a `finally` block deletes every PDF and the work folder (recorded in the report).
publish   commits ONLY those two files (+ runs.log) to the orphan branch news-facts
          (<date>/facts_<date>.json, <date>/run_report_<date>.json) and pushes, retrying on HTTP 429.
          It refuses if anything else (a PDF, page text) would be staged.
"""
from __future__ import annotations

import argparse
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

from news import copycheck, drive, facts, reader, run_reader, validate  # noqa: E402
from news.resolver import Resolver, SectorMap  # noqa: E402

IST = run_reader.IST
PAPERS = run_reader.PAPERS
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


def _chunks(n: int, step: int) -> list[list[int]]:
    return [[a, min(a + step - 1, n)] for a in range(1, n + 1, step)]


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

    # Upload times: the session may save the Drive listing as drive_files.json ([{name, createdTime}]).
    # Without it the local file time is used (a file downloaded today counts as today).
    listing = {}
    side = pdf_dir / "drive_files.json"
    if side.exists():
        try:
            listing = {x["name"]: x.get("createdTime") for x in json.loads(side.read_text(encoding="utf-8"))}
        except (ValueError, KeyError, TypeError):
            listing = {}
    files = []
    for f in sorted(pdf_dir.iterdir()):
        if f.is_file() and f.suffix.lower() == ".pdf":
            blob = f.read_bytes()
            files.append({"id": f.name, "name": f.name, "path": str(f), "size": str(len(blob)),
                          "md5Checksum": hashlib.md5(blob).hexdigest(),
                          "createdTime": listing.get(f.name) or _iso_utc(f.stat().st_mtime),
                          "time_source": "drive" if listing.get(f.name) else "local file time"})
    found = drive.identify(files, day, cfg["papers"])
    step = int(scfg.get("pages_per_chunk", 4))
    min_chars = int(scfg.get("scanned_min_chars", 200))
    papers = []
    for p in PAPERS:
        rec = found["papers"][p]
        entry = {"paper": p, "name": cfg["papers"][p]["name"], "status": rec["status"], "file_name": None,
                 "pdf_path": None, "pages_total": None, "pages": [], "chunks": [], "note": rec["note"]}
        if rec["status"] == "FOUND":
            f = rec["files"][0]
            entry.update(file_name=f["name"], pdf_path=f["path"])
            if f["date_basis"] == "upload time":
                entry["note"] = f"identified by upload time ({f['time_source']}); no date in the file name"
            try:
                texts = reader.page_texts(Path(f["path"]).read_bytes())
            except Exception as e:      # a damaged PDF is a status, not a crash
                entry.update(status="FAILED", note=f"PDF could not be opened: {type(e).__name__}")
                papers.append(entry)
                continue
            (work / p).mkdir()
            for n, text in texts.items():
                tf = work / p / f"page_{n:03d}.txt"
                tf.write_text(text, encoding="utf-8")
                chars = len(text.strip())
                entry["pages"].append({"page": n, "chars": chars, "scanned": chars < min_chars, "text_file": str(tf)})
            entry["pages_total"] = len(texts)
            entry["chunks"] = _chunks(len(texts), step)
        elif rec["status"] == "MISSING" and not entry["note"]:
            entry["note"] = "no file for today in the folder"
        papers.append(entry)
    manifest = {"schema_version": "news-session-manifest-1.0", "date": date, "mode": MODE,
                "created_at_ist": (now or dt.datetime.now(IST)).astimezone(IST).isoformat(timespec="seconds"),
                "pdf_dir": str(pdf_dir), "work_dir": str(work), "papers": papers, "ignored_files": found["ignored"]}
    (work / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def plan_text(m: dict) -> str:
    lines = [f"Reading plan for {m['date']} (work folder {m['work_dir']}):"]
    for e in m["papers"]:
        if e["status"] != "FOUND":
            lines.append(f"- {e['paper']}: {e['status']} - {e['note'] or ''}".rstrip(" -"))
            continue
        scanned = [x["page"] for x in e["pages"] if x["scanned"]]
        lines.append(f"- {e['paper']} ({e['file_name']}): {e['pages_total']} pages; chunks "
                     + ", ".join(f"{a}-{b}" for a, b in e["chunks"])
                     + (f"; SCANNED pages {scanned}: read these from the page image" if scanned else ""))
        lines.append(f"    PDF {e['pdf_path']} | page text {m['work_dir']}/{e['paper']}/page_NNN.txt")
    for i in m["ignored_files"]:
        lines.append(f"- ignored: {i['name']} ({i['reason']})")
    lines.append("Next: python engine/news/session_mode.py print-rules, read every chunk, write the facts file, "
                 "then check, finalize and publish.")
    return "\n".join(lines)


# ---------------------------------------------------------------- rules
RULES = """NEWSPAPER READING RULES (claude_session mode) - follow exactly.
1. Read EVERY page of every paper in the plan, chunk by chunk. Use the page text file AND the PDF page
   (Read the PDF with its page range). A page marked SCANNED has little or no text: read its page image.
2. Report every page in page_notes: READ, NO_RELEVANT_CONTENT or UNREADABLE. Page numbers are the PDF's
   own page numbers (1 = first page of that file).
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

FILE TO WRITE (e.g. /tmp/facts_in.json): one JSON object
  {{"date": "YYYY-MM-DD", "papers": {{"FE": <chunk>, "ET": <chunk>, "MINT": <chunk>, "BS": <chunk>}}}}
Leave out a paper that was not in the plan. Each <chunk> covers ALL pages of that paper:
  {{"page_notes": [...], "market_views": [...], "views": [...], "stock_calls": [...],
    "company_news": [...], "red_flags": [...], "macro_figures": [...]}}
Every item has exactly the fields in the schema below (all required; use null when not printed).
Run `check` until it says PASS, then `finalize`, then `publish`.

FIELDS PER ITEM (all required, in this exact naming):
{fields}

JSON SCHEMA of one <chunk> (ai_chunk, every $ref expanded; the file is session_input in engine/news/schema.json):
{schema}
"""


def rules_text() -> str:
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
    return RULES.format(types=", ".join(validate.RED_FLAG_TYPES[:-1]), fields="\n".join(fields),
                        schema=json.dumps(chunk, separators=(",", ":")))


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
        kept, drops, confirmed = reader.check_chunk(chunk, 1, e["pages_total"])
        problems.extend(f"{p} {d}" for d in drops)
        results[p] = (kept, drops, confirmed)
    return problems, results


# ---------------------------------------------------------------- finalize
def _delete(manifest: dict | None, work: Path | None, report: dict) -> None:
    pdf_dir = Path(manifest["pdf_dir"]) if manifest and manifest.get("pdf_dir") else None
    if pdf_dir and pdf_dir.is_dir():
        for f in list(pdf_dir.rglob("*")):
            if f.is_file() and (f.suffix.lower() == ".pdf" or f.name == "drive_files.json"):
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
        f.suffix.lower() == ".pdf" for f in pdf_dir.rglob("*")))
    report["temp_dir_removed"] = not (work is not None and work.exists())


def finalize(facts_in, work_dir, date: str, out_dir, cfg: dict, *, now: dt.datetime | None = None,
             resolver=None, sectors=None, repo: Path = REPO) -> tuple[int, dict]:
    now = now or dt.datetime.now(IST)
    report = run_reader.new_report(date, MODE, now, {})
    items = run_reader._empty_items()
    papers = {p: run_reader._paper_rec(p, "NOT_RUN") for p in PAPERS}
    manifest, work, status, code = None, None, "FAILED", 1
    try:
        work = outside_repo(work_dir, "--work-dir", repo)
        manifest = load_manifest(work, repo)
        if manifest["date"] != date:
            raise SessionError(f"manifest is for {manifest['date']}, not {date}")
        report["ignored_files"] = manifest["ignored_files"]
        report["pdfs_downloaded"] = sum(1 for e in manifest["papers"] if e["status"] in ("FOUND", "FAILED"))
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
            r = cfg["resolver"]
            resolver = Resolver.from_files(repo / r["symbol_master"], repo / r["aliases"],
                                           fuzzy_min_ratio=r["fuzzy_min_ratio"], fuzzy_min_margin=r["fuzzy_min_margin"])
        sectors = sectors or SectorMap.from_file(repo / cfg["sector_map"])
        report["resolver"]["master_loaded"] = resolver.master_available
        if not resolver.master_available:
            report["errors"].append(f"symbol master {cfg['resolver']['symbol_master']} not found: only aliases resolve")
        counters: dict = {}
        for e in manifest["papers"]:
            p = e["paper"]
            if e["status"] != "FOUND":
                papers[p] = run_reader._paper_rec(p, e["status"], note=e["note"])
                continue
            if p not in results:
                papers[p] = run_reader._paper_rec(p, "FAILED", e["pages_total"], 0, list(range(1, e["pages_total"] + 1)),
                                                  "in today's plan but not read by the session")
                continue
            kept, _, confirmed = results[p]
            # copy check against the extracted text; scanned pages count as having no text
            texts = {x["page"]: ("" if x["scanned"] else Path(x["text_file"]).read_text(encoding="utf-8"))
                     for x in e["pages"]}
            built, cclog = facts.build_items(p, date, kept, copycheck.PaperText(texts, cfg["copy_check"]["max_run_words"]),
                                             resolver=resolver, sectors=sectors, copy_cfg=cfg["copy_check"],
                                             counters=counters)
            for k in reader.LISTS:
                items[k].extend(built[k])
            report["copy_check"]["log"].extend(cclog)
            unconfirmed = [n for n in range(1, e["pages_total"] + 1) if n not in confirmed]
            report["pages_read"] += len(confirmed)
            papers[p] = run_reader._paper_rec(p, "PARTIAL" if unconfirmed else "READ", e["pages_total"], len(confirmed),
                                              unconfirmed, e["note"] if not unconfirmed else
                                              f"{len(unconfirmed)} page(s) not reported in page_notes")
        res_counts: dict = {}
        for k in ("stock_calls", "company_news", "red_flags"):
            for it in items[k]:
                s = it["derived"]["resolution"]["status"]
                res_counts[s] = res_counts.get(s, 0) + 1
        report["resolver"]["counts"] = res_counts
        statuses = [papers[p]["status"] for p in PAPERS]
        attempted = [s for s in statuses if s in ("READ", "PARTIAL", "FAILED")]
        if not attempted:
            status, code = "NO_PAPERS", 0
        elif all(s == "FAILED" for s in attempted):
            report["errors"].append("every paper in the plan failed")
        else:
            status, code = ("OK" if statuses.count("READ") == 4 else "PARTIAL"), 0
    except SessionError as e:
        report["errors"].append(str(e))
    finally:
        _delete(manifest, work, report)
    if not report["pdfs_deleted"] or not report["temp_dir_removed"]:
        report["errors"].append("a PDF or the work folder could not be deleted")
        status, code = "FAILED", 1
    return run_reader.write_outputs(report, papers, items, status, code, Path(out_dir))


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
    status = json.loads(rep_f.read_text(encoding="utf-8")).get("status", "?")
    if facts_f.exists():
        errs = validate.validate_def(json.loads(facts_f.read_text(encoding="utf-8")), "facts_file")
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
        _git(["add", "-A"], wt, runner)
        staged = [s for s in _git(["diff", "--cached", "--name-only"], wt, runner).stdout.splitlines() if s.strip()]
        allowed = {f"{date}/facts_{date}.json", f"{date}/run_report_{date}.json", "runs.log"}
        bad = [s for s in staged if s.lower().endswith(".pdf") or s not in allowed]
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
    ap = argparse.ArgumentParser(description="claude_session mode tools for the newspaper reader")
    ap.add_argument("--config", default=str(ENGINE / "config" / "news_reader.json"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    a1 = sub.add_parser("prepare")
    a1.add_argument("--pdf-dir", required=True)
    a1.add_argument("--date", required=True)
    a1.add_argument("--work-dir")
    sub.add_parser("print-rules")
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
    a = ap.parse_args(argv)
    try:
        cfg = run_reader.load_config(Path(a.config))
        if getattr(a, "date", None):
            dt.date.fromisoformat(a.date)
    except (ValueError, OSError) as e:
        print(f"session_mode: config/date error: {e}")
        return 1
    try:
        if a.cmd == "prepare":
            m = prepare(a.pdf_dir, a.date, cfg, a.work_dir)
            print(plan_text(m))
            return 0
        if a.cmd == "print-rules":
            print(rules_text())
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
                total = next(e["pages_total"] for e in m["papers"] if e["paper"] == p)
                missing = [n for n in range(1, total + 1) if n not in confirmed]
                if missing:
                    print(f"check: note {p} pages not in page_notes: {missing}")
            print("check: PASS")
            return 0
        if a.cmd == "finalize":
            code, rep = finalize(a.facts_in, a.work_dir, a.date, a.out, cfg)
            print(" ".join(f"{p['paper']}={p['status']}" for p in rep["papers"]) +
                  f" | pages read {rep['pages_read']} | items {sum(rep['items_kept'].values())} | "
                  f"copy check {rep['copy_check']['counts']} | PDFs deleted {rep['pdfs_deleted']} | "
                  f"work folder removed {rep['temp_dir_removed']}")
            for e in rep["errors"][:10]:
                print("note:", e)
            for d in rep["items_dropped"][:20]:
                print("problem:", d)
            print(f"news_reader STATUS={rep['status']} exit={code} out={a.out}")
            return code
        if a.cmd == "publish":
            return publish(a.out, a.date, cfg, remote=a.remote)
    except SessionError as e:
        print(f"session_mode {a.cmd}: {e}")
        return 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
