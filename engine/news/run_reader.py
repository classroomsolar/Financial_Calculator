"""Newspaper reader, API mode (optional fallback): Drive PDFs -> AI API -> checked facts + run report.

The PRIMARY mode is claude_session (engine/news/session_mode.py): a daily Claude scheduled task reads
the papers itself, with no API key and no service account. This API mode runs only when both GitHub
secrets exist; without them it stops cleanly with status SECRETS_MISSING (exit 0).

  python engine/news/run_reader.py --dry-run                 # offline, SYNTHETIC papers, no secrets
  python engine/news/run_reader.py --date 2026-12-08 --out DIR   # real run (GitHub Actions)

Writes DIR/facts_YYYY-MM-DD.json (schema-valid, facts only, every item tagged paper/date/page) and
DIR/run_report_YYYY-MM-DD.json (papers found/missing, pages read, items kept/dropped with reasons,
copy-check results, PDFs deleted). PDFs live only in a temporary folder and are deleted in a
`finally` block, whatever happens.

Exit codes: 0 done (also: secrets not set yet -> status SECRETS_MISSING; no paper uploaded today ->
status NO_PAPERS; some papers missing -> PARTIAL) | 1 failed closed (bad config, Drive/API refused
the credentials, every paper failed, output not schema-valid, or a PDF could not be deleted).
The last line printed always starts with "news_reader STATUS=".
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))
REPO = ENGINE.parent

from news import copycheck, drive, facts, netio as http, reader, validate  # noqa: E402
from news.resolver import Resolver, SectorMap  # noqa: E402

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
PAPERS = ["FE", "ET", "MINT", "BS"]
SECRETS = ["ANTHROPIC_API_KEY", drive.SECRET_NAME]
NOTE = ("Facts and own-words summaries extracted from newspapers Sir uploads; no newspaper text or PDF is stored. "
        "Research only; not investment advice; no orders.")


def load_config(path: Path) -> dict:
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    for k in ("drive", "papers", "ai", "copy_check", "resolver", "sector_map"):
        if k not in cfg:
            raise ValueError(f"news_reader.json lacks '{k}'")
    if sorted(cfg["papers"]) != sorted(PAPERS):
        raise ValueError("news_reader.json papers must be exactly FE, ET, MINT, BS")
    return cfg


class RealDrive:
    """Drive v3 with the service account from the secret (token fetched once per run)."""

    def __init__(self, cfg: dict, secret_value: str):
        self.cfg = cfg
        info = drive.load_service_account(secret_value)
        self.token = drive.get_access_token(info, cfg)

    def list_files(self) -> list[dict]:
        return drive.list_pdfs(self.cfg["folder_id"], self.token, self.cfg)

    def download(self, file: dict, dest_dir: Path) -> Path:
        return drive.download(file, self.token, dest_dir, self.cfg)


def write_outputs(report: dict, papers: dict, items: dict, status: str, code: int, out_dir: Path) -> tuple[int, dict]:
    """Fill the report totals, validate and write facts_<date>.json (only when code == 0) and
    run_report_<date>.json. Shared by run_reader (API mode) and session_mode (claude_session)."""
    date, mode = report["date"], report["mode"]
    report["status"] = status
    report["papers"] = [papers[p] for p in PAPERS]
    report["items_kept"] = {k: len(v) for k, v in items.items()}
    cc = {}
    for k in items:
        for it in items[k]:
            cc[it["copy_check"]["status"]] = cc.get(it["copy_check"]["status"], 0) + 1
    report["copy_check"]["counts"] = cc
    out_dir = Path(out_dir)
    if code == 0:
        doc = {"schema_version": "news-facts-1.0", "kind": "newspaper_facts", "date": date,
               "generated_at_ist": report["generated_at_ist"], "mode": mode, "synthetic": mode == "dry_run",
               "status": status, "papers": report["papers"], "items": items, "note": NOTE}
        errs = validate.validate_def(doc, "facts_file")
        if errs:
            report["errors"].append("facts file failed the schema: " + "; ".join(errs[:5]))
            report["status"], code = "FAILED", 1
        else:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / f"facts_{date}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n",
                                                        encoding="utf-8")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"run_report_{date}.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n",
                                                     encoding="utf-8")
    return code, report


def new_report(date: str, mode: str, now: dt.datetime, env: dict) -> dict:
    return {"schema_version": "news-run-report-1.0", "date": date,
            "generated_at_ist": now.astimezone(IST).isoformat(timespec="seconds"), "mode": mode,
            "synthetic": mode == "dry_run", "status": None, "secrets_present": {s: bool(env.get(s)) for s in SECRETS},
            "papers": [], "ignored_files": [], "requests": 0, "pages_read": 0,
            "items_kept": {}, "items_dropped": [], "copy_check": {"counts": {}, "log": []},
            "resolver": {}, "pdfs_downloaded": 0, "pdfs_deleted": None, "temp_dir_removed": None, "errors": []}


def _empty_items() -> dict:
    return {k: [] for k in reader.LISTS}


def _paper_rec(p, status, pages_total=None, pages_read=0, unconfirmed=None, note=None) -> dict:
    return {"paper": p, "status": status, "pages_total": pages_total, "pages_read": pages_read,
            "pages_unconfirmed": unconfirmed or [], "note": (note or None) and str(note)[:300]}


def _delete_pdfs(tmp: Path | None, report: dict) -> None:
    """Delete every downloaded PDF and the temp folder; record the result in the report."""
    if tmp is None:
        report["pdfs_deleted"] = True
        report["temp_dir_removed"] = True
        return
    for pdf in tmp.glob("**/*"):
        if pdf.is_file():
            try:
                pdf.unlink()
            except OSError:
                pass
    shutil.rmtree(tmp, ignore_errors=True)
    left = [p for p in tmp.glob("**/*")] if tmp.exists() else []
    report["pdfs_deleted"] = not any(str(p).lower().endswith(".pdf") for p in left)
    report["temp_dir_removed"] = not tmp.exists()


def run(day: dt.date, out_dir: Path, cfg: dict, *, mode: str, env: dict, now: dt.datetime,
        drive_api=None, ai_call=None, resolver=None, sectors=None, tmp_root: str | None = None) -> tuple[int, dict]:
    date = day.isoformat()
    report = new_report(date, mode, now, env)
    items = _empty_items()
    papers = {p: _paper_rec(p, "NOT_RUN") for p in PAPERS}

    def finish(status: str, code: int) -> tuple[int, dict]:
        return write_outputs(report, papers, items, status, code, out_dir)

    if mode == "real":
        missing = [s for s in SECRETS if not env.get(s)]
        if missing:
            report["errors"].append("API fallback not configured, secrets not set: " + ", ".join(missing)
                                  + f" (primary mode is {cfg.get('mode', 'claude_session')}; nothing to do here)")
            for p in PAPERS:
                papers[p]["note"] = "not run: secrets not set"
            _delete_pdfs(None, report)          # nothing was downloaded: recorded as deleted
            return finish("SECRETS_MISSING", 0)

    tmp = None
    try:
        if drive_api is None:
            drive_api = RealDrive(cfg["drive"], env.get(drive.SECRET_NAME, ""))
        if ai_call is None:
            key = env["ANTHROPIC_API_KEY"]
            ai_call = lambda req: reader.call_api(req, key, cfg["ai"])  # noqa: E731
        if resolver is None:
            r = cfg["resolver"]
            resolver = Resolver.from_files(REPO / r["symbol_master"], REPO / r["aliases"],
                                           fuzzy_min_ratio=r["fuzzy_min_ratio"], fuzzy_min_margin=r["fuzzy_min_margin"])
        if sectors is None:
            sectors = SectorMap.from_file(REPO / cfg["sector_map"])
        report["resolver"]["master_loaded"] = resolver.master_available
        if not resolver.master_available:
            report["errors"].append(f"symbol master {cfg['resolver']['symbol_master']} not found: only aliases resolve")

        found = drive.identify(drive_api.list_files(), day, cfg["papers"])
        report["ignored_files"] = found["ignored"]
        tmp = Path(tempfile.mkdtemp(prefix="news_pdfs_", dir=tmp_root))
        budget = reader.Budget(cfg["ai"])
        counters: dict = {}
        for p in PAPERS:
            rec = found["papers"][p]
            if rec["status"] != "FOUND":
                papers[p] = _paper_rec(p, rec["status"], note=rec["note"] or "no file for today in the Drive folder")
                continue
            f = rec["files"][0]
            try:
                path = drive_api.download(f, tmp)
                report["pdfs_downloaded"] += 1
                pdf = path.read_bytes()
                texts = reader.page_texts(pdf)
            except (drive.DriveError, OSError, ValueError) as e:
                papers[p] = _paper_rec(p, "FAILED", note=f"download/open failed: {str(e)[:200]}")
                continue
            except Exception as e:   # pypdf raises its own errors on a damaged file
                papers[p] = _paper_rec(p, "FAILED", note=f"PDF could not be opened: {type(e).__name__}")
                continue
            res = reader.read_paper(pdf, paper=p, paper_name=cfg["papers"][p]["name"], date=date,
                                    ai_cfg=cfg["ai"], budget=budget, call=ai_call)
            del pdf
            report["requests"] += res["requests"]
            report["pages_read"] += res["pages_read"]
            report["items_dropped"].extend(f"{p} {d}" for d in res["drops"])
            report["errors"].extend(f"{p} {e}" for e in res["errors"])
            paper_text = copycheck.PaperText(texts, cfg["copy_check"].get("max_run_words", 12))
            built, cclog = facts.build_items(p, date, res["items"], paper_text, resolver=resolver, sectors=sectors,
                                             copy_cfg=cfg["copy_check"], counters=counters)
            for k in reader.LISTS:
                items[k].extend(built[k])
            report["copy_check"]["log"].extend(cclog)
            if res["ok_chunks"] == 0:
                status = "FAILED"
            elif res["pages_unconfirmed"] or res["errors"]:
                status = "PARTIAL"
            else:
                status = "READ"
            note = "; ".join(res["errors"]) or None
            if f["date_basis"] == "upload time":
                note = "; ".join(filter(None, [note, "identified by upload time (no date in the file name)"]))
            papers[p] = _paper_rec(p, status, res["pages_total"], res["pages_read"], res["pages_unconfirmed"], note)
    except drive.CredentialsError as e:
        report["errors"].append(str(e))
        _delete_pdfs(tmp, report)
        return finish("FAILED", 1)
    except (drive.DriveError, http.HttpError) as e:
        report["errors"].append(f"stopped: {str(e)[:200]}")
        _delete_pdfs(tmp, report)
        return finish("FAILED", 1)
    finally:
        if report["pdfs_deleted"] is None:
            _delete_pdfs(tmp, report)

    res_counts: dict = {}
    for k in ("stock_calls", "company_news", "red_flags"):
        for it in items[k]:
            s = it["derived"]["resolution"]["status"]
            res_counts[s] = res_counts.get(s, 0) + 1
    report["resolver"]["counts"] = res_counts
    if not report["pdfs_deleted"]:
        report["errors"].append("a PDF could not be deleted from the temporary folder")
        return finish("FAILED", 1)
    statuses = [papers[p]["status"] for p in PAPERS]
    attempted = [s for s in statuses if s in ("READ", "PARTIAL", "FAILED")]
    if not attempted:
        return finish("NO_PAPERS", 0)
    if all(s == "FAILED" for s in attempted):
        report["errors"].append("every paper found today failed")
        return finish("FAILED", 1)
    return finish("OK" if statuses.count("READ") == 4 else "PARTIAL", 0)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="offline run on SYNTHETIC papers (no network, no secrets)")
    ap.add_argument("--date", help="paper date YYYY-MM-DD (default: today in IST)")
    ap.add_argument("--out", help="output folder (default engine/reports/news, dry run engine/reports/news_dry_run)")
    ap.add_argument("--config", default=str(ENGINE / "config" / "news_reader.json"))
    a = ap.parse_args(argv)
    now = dt.datetime.now(IST)
    try:
        day = dt.date.fromisoformat(a.date) if a.date else now.date()
        cfg = load_config(Path(a.config))
    except (ValueError, OSError) as e:
        print(f"news_reader STATUS=FAILED config/date error: {e}")
        return 1
    if a.dry_run:
        from news import synthetic
        out = Path(a.out or ENGINE / "reports" / "news_dry_run")
        code, rep = run(day, out, cfg, mode="dry_run", env={}, now=now,
                        drive_api=synthetic.SyntheticDrive(day), ai_call=synthetic.SyntheticAI(),
                        resolver=Resolver(synthetic.SYNTHETIC_MASTER, _alias_rows(cfg)))
    else:
        out = Path(a.out or ENGINE / "reports" / "news")
        code, rep = run(day, out, cfg, mode="real", env=dict(os.environ), now=now)
    papers = " ".join(f"{p['paper']}={p['status']}" for p in rep["papers"])
    for e in rep["errors"][:10]:
        print("note:", e)
    print(f"papers: {papers} | pages read {rep['pages_read']} | requests {rep['requests']} | "
          f"items {sum(rep['items_kept'].values())} kept, {len(rep['items_dropped'])} dropped | "
          f"copy check {rep['copy_check']['counts']} | PDFs deleted {rep['pdfs_deleted']}")
    print(f"news_reader STATUS={rep['status']} exit={code} out={out}")
    return code


def _alias_rows(cfg) -> list[dict]:
    import csv
    with (REPO / cfg["resolver"]["aliases"]).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


if __name__ == "__main__":
    sys.exit(main())
