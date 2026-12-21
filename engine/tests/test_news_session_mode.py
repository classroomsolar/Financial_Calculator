"""Step 2B claude_session mode: prepare / check / finalize / publish (offline, temp folders and a temp git repo).

PDFs are SYNTHETIC and built in memory by news.synthetic.make_pdf; nothing touches the real remote.
"""
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from news import output, papers as paperlib, session_mode, validate  # noqa: E402
from news.resolver import Resolver  # noqa: E402
from news.synthetic import SYNTHETIC_MASTER, make_pdf  # noqa: E402

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
# these tests are the Claude reader's own path, so the mode is fixed here (05-10: they hold before and after GR-4)
CFG = {**output.load_config(ENGINE / "config" / "news_reader.json"), "mode": "claude_session"}
DATE = "2026-12-07"
NOW = dt.datetime(2026, 12, 7, 7, 20, tzinfo=paperlib.IST)
TEXT = ("SYNTHETIC TEST PAGE - NOT A REAL NEWSPAPER. Alpha Steel said on Monday that its board had approved a plan "
        "to double the capacity of the rolling mill in the eastern region by 2028 at a cost the company did not "
        "disclose. Brokers at Example Securities recommend buying Alpha Steel with a target of Rs 1,250 and a stop "
        "loss of Rs 1,080 over three months.")


def make_day(tmp_path, papers=("FE",)):
    pdfs = tmp_path / "pdfs"
    pdfs.mkdir()
    for p in papers:
        (pdfs / f"{p}_07122026.pdf").write_bytes(make_pdf([TEXT + f" ({p})", "p2"]))   # page 2 = near-empty scan
    return pdfs


def item_call(page=1, summary="Broker suggests buying the steelmaker with a stated target and stop."):
    return {"page": page, "company_text": "Alpha Steel", "ticker_text": None, "action_text": "Buy", "action": "BUY",
            "entry_text": None, "target_text": "Rs 1,250", "stop_loss_text": "Rs 1,080", "horizon_text": "three months",
            "expert_name": None, "firm": "Example Securities", "call_type": "fundamental", "summary": summary}


def facts_in(tmp_path, chunk_changes=None, date=DATE):
    chunk = {"page_notes": [{"page": 1, "status": "READ"}, {"page": 2, "status": "NO_RELEVANT_CONTENT"}],
             "market_views": [], "views": [], "stock_calls": [item_call()], "company_news": [], "red_flags": [],
             "macro_figures": []}
    chunk.update(chunk_changes or {})
    f = tmp_path / "facts_in.json"
    f.write_text(json.dumps({"date": date, "papers": {"FE": chunk}}))
    return f


def prepared(tmp_path, papers=("FE",)):
    pdfs = make_day(tmp_path, papers)
    m = session_mode.prepare(pdfs, DATE, CFG, tmp_path / "work", now=NOW)
    return pdfs, m


def fin(tmp_path, fi):
    return session_mode.finalize(fi, tmp_path / "work", DATE, tmp_path / "out", CFG, now=NOW,
                                 resolver=Resolver(SYNTHETIC_MASTER, []))


# ---------------------------------------------------------------- prepare
def test_prepare_manifest_scanned_flag_and_missing_papers(tmp_path):
    pdfs, m = prepared(tmp_path)
    fe = next(e for e in m["papers"] if e["paper"] == "FE")
    assert fe["status"] == "FOUND" and fe["pages_total"] == 2 and fe["chunks"] == [[1, 2]]
    assert [(x["file_name"], x["first_page"], x["last_page"]) for x in fe["parts"]] == [("FE_07122026.pdf", 1, 2)]
    assert [(x["page"], x["scanned"]) for x in fe["pages"]] == [(1, False), (2, True)]
    assert fe["pages"][0]["chars"] > 200 and Path(fe["pages"][0]["text_file"]).read_text().startswith("SYNTHETIC")
    assert {e["paper"]: e["status"] for e in m["papers"]} == {"FE": "FOUND", "ET": "MISSING", "Mint": "MISSING",
                                                              "BS": "MISSING"}
    assert (tmp_path / "work" / "manifest.json").exists()
    plan = session_mode.plan_text(m)
    assert "SCANNED pages [2]" in plan and "ET (Economic Times): MISSING" in plan


def test_prepare_with_no_papers_is_a_status_not_a_crash(tmp_path):
    (tmp_path / "pdfs").mkdir()
    m = session_mode.prepare(tmp_path / "pdfs", DATE, CFG, tmp_path / "work", now=NOW)
    assert all(e["status"] == "MISSING" for e in m["papers"])


def test_prepare_uses_drive_listing_upload_time(tmp_path):
    pdfs = tmp_path / "pdfs"
    pdfs.mkdir()
    (pdfs / "mint.pdf").write_bytes(make_pdf([TEXT]))
    (pdfs / "drive_files.json").write_text(json.dumps([{"name": "mint.pdf", "createdTime": "2026-12-05T01:00:00Z"}]))
    m = session_mode.prepare(pdfs, DATE, CFG, tmp_path / "work", now=NOW)
    assert next(e for e in m["papers"] if e["paper"] == "Mint")["status"] == "MISSING"      # uploaded 5 Dec
    assert any("not today" in i["reason"] for i in m["ignored_files"])


@pytest.mark.parametrize("which", ["work", "pdf"])
def test_prepare_refuses_folders_inside_the_repo(tmp_path, which):
    pdfs = make_day(tmp_path)
    with pytest.raises(session_mode.SessionError, match="inside the repository"):
        if which == "work":
            session_mode.prepare(pdfs, DATE, CFG, REPO / "engine" / "reports" / "news_work", now=NOW)
        else:
            session_mode.prepare(REPO / "engine", DATE, CFG, tmp_path / "work", now=NOW)
    assert not (REPO / "engine" / "reports" / "news_work").exists()


def test_prepare_refuses_a_foreign_existing_work_dir(tmp_path):
    pdfs = make_day(tmp_path)
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "precious.txt").write_text("keep")
    with pytest.raises(session_mode.SessionError, match="not an earlier news work folder"):
        session_mode.prepare(pdfs, DATE, CFG, tmp_path / "work", now=NOW)
    assert (tmp_path / "work" / "precious.txt").exists()


def test_print_rules_contains_rules_and_schema(capsys):
    assert session_mode.main(["print-rules"]) == 0
    out = capsys.readouterr().out
    for needle in ("EVERY page", "40 words or fewer", "12 consecutive words", "auditor_resignation",
                   "stop_loss_text", '"additionalProperties":false', "Unknown stays unknown"):
        assert needle in out, needle


# ---------------------------------------------------------------- check + finalize
def test_check_passes_and_does_not_delete(tmp_path, capsys):
    pdfs, _ = prepared(tmp_path)
    fi = facts_in(tmp_path)
    assert session_mode.main(["check", "--facts-in", str(fi), "--work-dir", str(tmp_path / "work")]) == 0
    assert "check: PASS" in capsys.readouterr().out
    assert list(pdfs.glob("*.pdf")) and (tmp_path / "work").exists()


def test_finalize_happy_path(tmp_path):
    pdfs, _ = prepared(tmp_path)
    code, rep = fin(tmp_path, facts_in(tmp_path))
    assert code == 0 and rep["status"] == "PARTIAL" and rep["mode"] == "claude_session"
    assert {p["paper"]: p["status"] for p in rep["papers"]} == {"FE": "READ", "ET": "MISSING", "Mint": "MISSING",
                                                                "BS": "MISSING"}
    doc = json.loads((tmp_path / "out" / f"facts_{DATE}.json").read_text())
    assert validate.validate_def(doc, "facts_file") == []
    call = doc["items"]["stock_calls"][0]
    assert call["derived"]["resolution"]["nse_symbol"] == "SYNALPHA"
    assert call["derived"]["target"]["value"] == 1250.0 and call["source"] == {"paper": "FE", "date": DATE, "page": 1, "unit": "pdf_page", "printed_page": None}
    assert set(rep) == set(output.new_report(DATE, "claude_session", NOW))
    assert rep["pdfs_deleted"] is True and rep["temp_dir_removed"] is True
    assert not list(pdfs.glob("*.pdf")) and not (tmp_path / "work").exists()


def test_finalize_copy_check_trim_remove_and_scanned(tmp_path):
    prepared(tmp_path)
    copied = "Alpha Steel said on Monday that its board had approved a plan to double the capacity"
    long_ = " ".join(f"word{i}" for i in range(50))
    calls = [item_call(1, copied), item_call(1, long_), item_call(2, " ".join(f"w{i}" for i in range(30)))]
    code, rep = fin(tmp_path, facts_in(tmp_path, {"stock_calls": calls}))
    assert code == 0
    doc = json.loads((tmp_path / "out" / f"facts_{DATE}.json").read_text())
    got = [(c["copy_check"]["status"], c["fact"]["summary"]) for c in doc["items"]["stock_calls"]]
    assert got[0] == ("REMOVED_COPY_RUN", None)
    assert got[1][0] == "TRIMMED" and len(got[1][1].split()) == 40
    assert got[2][0] == "UNVERIFIABLE_SCANNED" and len(got[2][1].split()) == 25


def test_scanned_paper_without_ocr_is_not_read(tmp_path):
    """B1-2 (G002 phase 1, Step 12): a PDF paper with more than half its pages without a text layer (and no OCR)
    is PARTIAL with reason SCANNED_NO_TEXT_LAYER, never READ (12 Dec 2026: FE READ 20/20 while 81 of 82 items
    were UNVERIFIABLE_SCANNED). Exactly half scanned stays READ (test_finalize_happy_path: 1 of 2 pages)."""
    pdfs = tmp_path / "pdfs"
    pdfs.mkdir()
    (pdfs / "FE_07122026.pdf").write_bytes(make_pdf([TEXT + " (FE)", None, None]))   # pages 2-3: no text layer
    m = session_mode.prepare(pdfs, DATE, CFG, tmp_path / "work", now=NOW)
    fe = next(e for e in m["papers"] if e["paper"] == "FE")
    assert [x["scanned"] for x in fe["pages"]] == [False, True, True]
    notes = [{"page": 1, "status": "READ"}, {"page": 2, "status": "READ"}, {"page": 3, "status": "NO_RELEVANT_CONTENT"}]
    code, rep = fin(tmp_path, facts_in(tmp_path, {"page_notes": notes,
                                                  "stock_calls": [item_call(2, "Broker suggests buying the steelmaker.")]}))
    assert code == 0
    fe_rep = next(p for p in rep["papers"] if p["paper"] == "FE")
    assert fe_rep["status"] == "PARTIAL" and fe_rep["partial_reasons"] == ["SCANNED_NO_TEXT_LAYER"]
    assert "2 of 3 page(s) have no text layer" in fe_rep["note"]
    doc = json.loads((tmp_path / "out" / f"facts_{DATE}.json").read_text())
    assert validate.validate_def(doc, "facts_file") == []
    assert next(p for p in doc["papers"] if p["paper"] == "FE")["partial_reasons"] == ["SCANNED_NO_TEXT_LAYER"]


def test_finalize_schema_failure_exits_nonzero_and_still_deletes(tmp_path):
    """Privacy rule 12.5 (Jay's rule): finalize deletes the papers even when the facts file fails validation.
    `check` is the place to fix a file - it deletes nothing."""
    pdfs, _ = prepared(tmp_path)
    bad = item_call()
    bad["action"] = "STRONG_BUY"
    code, rep = fin(tmp_path, facts_in(tmp_path, {"stock_calls": [bad]}))
    assert code == 1 and rep["status"] == "FAILED"
    assert any("STRONG_BUY" in d or "allowed values" in d for d in rep["items_dropped"])
    assert not (tmp_path / "out" / f"facts_{DATE}.json").exists()
    assert (tmp_path / "out" / f"run_report_{DATE}.json").exists()
    assert rep["pdfs_deleted"] is True and not list(pdfs.glob("*.pdf")) and not (tmp_path / "work").exists()
    assert rep.get("papers_kept") is None


def test_finalize_keep_for_fix_is_opt_in_keeps_papers_then_the_fixed_run_deletes(tmp_path):
    """OPS-19 (audit 9 Dec 2026), only with keep_for_fix=True (off until Jay decides): a validation failure
    publishes nothing and KEEPS the papers and the work folder under /tmp; the fixed run deletes them."""
    pdfs, _ = prepared(tmp_path)
    bad = item_call()
    bad["action"] = "STRONG_BUY"
    code, rep = session_mode.finalize(facts_in(tmp_path, {"stock_calls": [bad]}), tmp_path / "work", DATE,
                                      tmp_path / "out", CFG, now=NOW, resolver=Resolver(SYNTHETIC_MASTER, []),
                                      keep_for_fix=True)
    assert code == 1 and rep["status"] == "FAILED"
    assert not (tmp_path / "out" / f"facts_{DATE}.json").exists()
    assert rep["pdfs_deleted"] is False and rep["temp_dir_removed"] is False and "validation" in rep["papers_kept"]
    assert list(pdfs.glob("*.pdf")) and (tmp_path / "work" / "manifest.json").exists()
    assert any("KEPT under /tmp" in e for e in rep["errors"])
    code, rep = fin(tmp_path, facts_in(tmp_path))                     # the fixed file: published and cleaned up
    assert code == 0 and rep["pdfs_deleted"] is True and not list(pdfs.glob("*.pdf")) and not (tmp_path / "work").exists()


def test_prepare_again_swaps_the_work_folder_in_and_keeps_paths(tmp_path):
    """A second prepare (more files arrived) builds beside the old folder and swaps it in: the manifest and every
    page file point at the SAME work folder, nothing is left beside it, and the first run's part still checks."""
    pdfs, m1 = prepared(tmp_path)
    work = tmp_path / "work"
    first = {x["text_file"] for e in m1["papers"] for x in e.get("pages", [])}
    m2 = session_mode.prepare(pdfs, DATE, CFG, work, now=NOW)
    assert m2["work_dir"] == str(work) == json.loads((work / "manifest.json").read_text())["work_dir"]
    second = {x["text_file"] for e in m2["papers"] for x in e.get("pages", [])}
    assert second == first and all(Path(f).exists() and str(work) + "/" in f for f in second)
    assert ".rebuild" not in (work / "manifest.json").read_text()
    assert not (tmp_path / "work.rebuild").exists() and not (tmp_path / "work.old").exists()
    assert session_mode.main(["check", "--facts-in", str(facts_in(tmp_path)), "--work-dir", str(work)]) == 0
    (tmp_path / "work.old").mkdir()                                  # a side folder left by a crash is removed
    code, rep = fin(tmp_path, facts_in(tmp_path))
    assert code == 0 and not work.exists() and not (tmp_path / "work.old").exists()


def test_finalize_out_of_range_page_and_wrong_date_fail(tmp_path):
    prepared(tmp_path)
    code, rep = fin(tmp_path, facts_in(tmp_path, {"stock_calls": [item_call(page=9)]}))
    assert code == 1 and any("outside chunk" in d for d in rep["items_dropped"])
    prepared_again = tmp_path / "again"
    prepared_again.mkdir()
    prepared(prepared_again)
    code, rep = fin(prepared_again, facts_in(prepared_again, date="2026-12-06"))
    assert code == 1 and any("differs from the manifest" in d for d in rep["items_dropped"])


def test_finalize_deletes_in_finally_on_unexpected_crash(tmp_path, monkeypatch):
    pdfs, _ = prepared(tmp_path)

    def boom(*a, **k):
        raise RuntimeError("unexpected")
    monkeypatch.setattr(session_mode.facts, "build_items", boom)
    with pytest.raises(RuntimeError):
        fin(tmp_path, facts_in(tmp_path))
    assert not list(pdfs.glob("*.pdf")) and not (tmp_path / "work").exists()


def test_finalize_paper_planned_but_not_read_is_failed(tmp_path):
    prepared(tmp_path, papers=("FE", "ET"))
    code, rep = fin(tmp_path, facts_in(tmp_path))
    st = {p["paper"]: p["status"] for p in rep["papers"]}
    assert code == 0 and st["FE"] == "READ" and st["ET"] == "FAILED"


def test_finalize_without_manifest_fails(tmp_path):
    (tmp_path / "work").mkdir()
    code, rep = fin(tmp_path, facts_in(tmp_path))
    assert code == 1 and "run prepare first" in rep["errors"][0]


def test_finalize_cli_prints_status_line(tmp_path, capsys, monkeypatch):
    prepared(tmp_path)
    rc = session_mode.main(["finalize", "--facts-in", str(facts_in(tmp_path)), "--work-dir", str(tmp_path / "work"),
                            "--date", DATE, "--out", str(tmp_path / "out")])
    assert rc == 0 and "news_reader STATUS=PARTIAL exit=0" in capsys.readouterr().out


# ---------------------------------------------------------------- publish (temp git repo, never the real remote)
def git(*args, cwd):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=str(cwd),
                          capture_output=True, text=True, check=True)


@pytest.fixture
def repo(tmp_path):
    remote = tmp_path / "remote.git"
    git("init", "-q", "--bare", str(remote), cwd=tmp_path)
    clone = tmp_path / "clone"
    git("clone", "-q", str(remote), str(clone), cwd=tmp_path)
    (clone / "README.txt").write_text("synthetic")
    git("add", "README.txt", cwd=clone)
    git("commit", "-qm", "init", cwd=clone)
    git("push", "-q", "origin", "HEAD", cwd=clone)
    return remote, clone


def finalized_out(tmp_path):
    prepared(tmp_path)
    code, _ = fin(tmp_path, facts_in(tmp_path))
    assert code == 0
    return tmp_path / "out"


def remote_files(remote, branch="news-facts"):
    r = subprocess.run(["git", "ls-tree", "-r", "--name-only", branch], cwd=str(remote), capture_output=True, text=True)
    return r.stdout.split()


def test_publish_creates_orphan_branch_with_only_facts_and_report(tmp_path, repo):
    remote, clone = repo
    out = finalized_out(tmp_path)
    assert session_mode.publish(out, DATE, CFG, repo=clone, sleep=lambda s: None) == 0
    # + the fixed no-deploy marker website/vercel.json (audit 9 Dec 2026, WEB-03; engine/ops/nodeploy.py)
    assert sorted(remote_files(remote)) == [f"{DATE}/facts_{DATE}.json", f"{DATE}/run_report_{DATE}.json", "runs.log",
                                            "website/vercel.json"]
    marker = subprocess.run(["git", "show", "news-facts:website/vercel.json"], cwd=str(remote), capture_output=True,
                            text=True).stdout
    assert json.loads(marker) == {"git": {"deploymentEnabled": False}}
    assert "README.txt" not in remote_files(remote)                                 # orphan: main's files not there
    # a second publish appends to the existing branch
    rep = json.loads((out / f"run_report_{DATE}.json").read_text())
    rep["errors"].append("second run")
    (out / f"run_report_{DATE}.json").write_text(json.dumps(rep))
    assert session_mode.publish(out, DATE, CFG, repo=clone, sleep=lambda s: None) == 0
    log = subprocess.run(["git", "log", "--oneline", "news-facts"], cwd=str(remote), capture_output=True, text=True)
    assert len(log.stdout.splitlines()) == 2


@pytest.mark.parametrize("planted", ["page.pdf", "FE/page_001.txt", "BS Delhi 07-12-2026.pdf.txt"])
def test_publish_refuses_pdf_or_page_text(tmp_path, repo, planted):
    remote, clone = repo
    out = finalized_out(tmp_path)

    def runner(cmd, cwd, **kw):
        if cmd[1:3] == ["add", "-A"]:
            f = Path(cwd) / DATE / planted
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"%PDF-1.4 SYNTHETIC" if planted.endswith(".pdf") else b"page text")
        return subprocess.run(cmd, cwd=cwd, **kw)
    assert session_mode.publish(out, DATE, CFG, repo=clone, runner=runner, sleep=lambda s: None) == 1
    assert remote_files(remote) == []


def test_publish_retries_push_on_429(tmp_path, repo):
    remote, clone = repo
    out = finalized_out(tmp_path)
    state = {"pushes": 0}
    sleeps = []

    def runner(cmd, cwd, **kw):
        if "push" in cmd:
            state["pushes"] += 1
            if state["pushes"] == 1:
                return subprocess.CompletedProcess(cmd, 1, "", "error: RPC failed; HTTP 429 curl 22")
        return subprocess.run(cmd, cwd=cwd, **kw)
    assert session_mode.publish(out, DATE, CFG, repo=clone, runner=runner, sleep=sleeps.append) == 0
    assert state["pushes"] == 2 and sleeps == [CFG["session"]["push_retry_sleep_s"]]
    assert f"{DATE}/facts_{DATE}.json" in remote_files(remote)


def test_publish_refuses_invalid_facts(tmp_path, repo):
    remote, clone = repo
    out = finalized_out(tmp_path)
    (out / f"facts_{DATE}.json").write_text(json.dumps({"schema_version": "news-facts-1.0"}))
    assert session_mode.publish(out, DATE, CFG, repo=clone, sleep=lambda s: None) == 1
    assert remote_files(remote) == []


def test_no_papers_by_seven_records_missing_and_exits_zero(tmp_path):
    """The scheduled prompt's 'no paper found' path: empty folder, empty facts file -> NO_PAPERS, all MISSING."""
    (tmp_path / "pdfs").mkdir()
    session_mode.prepare(tmp_path / "pdfs", DATE, CFG, tmp_path / "work", now=NOW)
    fi = tmp_path / "facts_in.json"
    fi.write_text(json.dumps({"date": DATE, "papers": {}}))
    code, rep = fin(tmp_path, fi)
    assert code == 0 and rep["status"] == "NO_PAPERS"
    doc = json.loads((tmp_path / "out" / f"facts_{DATE}.json").read_text())
    assert [p["status"] for p in doc["papers"]] == ["MISSING"] * 4
    assert rep["pdfs_deleted"] is True and not (tmp_path / "work").exists()


# ---------------------------------------------------------------- several files per paper (parts, supplements)
P1 = TEXT + " (Mint main edition)"
P2 = ("SYNTHETIC TEST PAGE - NOT A REAL NEWSPAPER. Supplement: Omega Cement plans a new grinding unit in the west, "
      "the company told the exchange on Monday; the unit is to start next year according to the filing made today. ")


def multi_day(tmp_path, files):
    """files: [(name, pages or raw bytes, createdTime)] written in that upload order."""
    pdfs = tmp_path / "pdfs"
    pdfs.mkdir()
    listing = []
    for name, content, created in files:
        (pdfs / name).write_bytes(content if isinstance(content, bytes) else make_pdf(content))
        listing.append({"name": name, "createdTime": created})
    (pdfs / "drive_files.json").write_text(json.dumps(listing))
    return pdfs


def mint_chunk(pages):
    return {"page_notes": [{"page": n, "status": "READ"} for n in range(1, pages + 1)], "market_views": [],
            "views": [], "stock_calls": [item_call(1)], "company_news": [
                {"page": pages, "company_text": "Omega Cement", "ticker_text": None, "category": "CAPEX_EXPANSION",
                 "sentiment": "POSITIVE", "summary": "Cement maker plans another grinding unit."}],
            "red_flags": [], "macro_figures": []}


def test_two_parts_are_both_read_with_continuous_page_numbers(tmp_path):
    pdfs = multi_day(tmp_path, [("Mint 07122026.pdf", [P1, P1 + " page two"], "2026-12-07T00:40:00Z"),
                                ("Mint supplement 07122026.pdf", [P2], "2026-12-07T00:50:00Z")])
    m = session_mode.prepare(pdfs, DATE, CFG, tmp_path / "work", now=NOW)
    e = next(x for x in m["papers"] if x["paper"] == "Mint")
    assert e["status"] == "FOUND" and e["pages_total"] == 3 and e["pages_readable"] == 3
    assert [(x["file_name"], x["status"], x["first_page"], x["last_page"]) for x in e["parts"]] == [
        ("Mint 07122026.pdf", "OPENED", 1, 2), ("Mint supplement 07122026.pdf", "OPENED", 3, 3)]
    assert e["pages"][2] == {**e["pages"][2], "page": 3, "file_name": "Mint supplement 07122026.pdf", "file_page": 1}
    assert e["chunks"] == [[1, 2], [3, 3]] and "Supplement" in Path(e["pages"][2]["text_file"]).read_text()
    plan = session_mode.plan_text(m)
    assert "file 2 'Mint supplement 07122026.pdf' = paper pages 3-3 (its own PDF pages 1-1)" in plan
    fi = tmp_path / "facts_in.json"
    fi.write_text(json.dumps({"date": DATE, "papers": {"Mint": mint_chunk(3)}}))
    code, rep = fin(tmp_path, fi)
    mint = next(p for p in rep["papers"] if p["paper"] == "Mint")
    assert code == 0 and mint["status"] == "READ" and mint["pages_read"] == 3 and mint["pages_total"] == 3
    assert "Mint 07122026.pdf' p.1-2" in mint["note"] and "Mint supplement 07122026.pdf' p.3-3" in mint["note"]
    doc = json.loads((tmp_path / "out" / f"facts_{DATE}.json").read_text())
    news = doc["items"]["company_news"][0]
    assert news["id"] == "Mint-p3-news-1" and news["source"] == {"paper": "Mint", "date": DATE, "page": 3, "unit": "pdf_page", "printed_page": None}
    assert rep["pdfs_downloaded"] == 2 and not list(pdfs.glob("*.pdf"))


def test_exact_duplicate_upload_is_skipped_once(tmp_path):
    same = [P1, "p2"]
    pdfs = multi_day(tmp_path, [("Mint 07122026.pdf", same, "2026-12-07T00:40:00Z"),
                                ("Mint 07122026 (1).pdf", same, "2026-12-07T00:45:00Z")])
    m = session_mode.prepare(pdfs, DATE, CFG, tmp_path / "work", now=NOW)
    e = next(x for x in m["papers"] if x["paper"] == "Mint")
    assert len(e["parts"]) == 1 and e["pages_readable"] == 2 and e["note"] is None
    assert [i["reason"] for i in m["ignored_files"] if i["name"] == "Mint 07122026 (1).pdf"] == [
        "exact duplicate of Mint 07122026.pdf (same size, page count and first-page text)"]


def test_same_first_page_but_different_page_count_is_not_a_duplicate(tmp_path):
    pdfs = multi_day(tmp_path, [("Mint 07122026.pdf", [P1, "p2"], "2026-12-07T00:40:00Z"),
                                ("Mint 07122026 v2.pdf", [P1, "p2", "p3"], "2026-12-07T00:45:00Z")])
    m = session_mode.prepare(pdfs, DATE, CFG, tmp_path / "work", now=NOW)
    e = next(x for x in m["papers"] if x["paper"] == "Mint")
    assert len(e["parts"]) == 2 and e["pages_readable"] == 5


def test_one_unreadable_part_makes_the_paper_partial_and_names_the_file(tmp_path):
    pdfs = multi_day(tmp_path, [("Mint 07122026.pdf", [P1, "p2"], "2026-12-07T00:40:00Z"),
                                ("Mint supplement 07122026.pdf", b"%PDF-1.4 SYNTHETIC broken file", "2026-12-07T00:50:00Z")])
    m = session_mode.prepare(pdfs, DATE, CFG, tmp_path / "work", now=NOW)
    e = next(x for x in m["papers"] if x["paper"] == "Mint")
    assert e["status"] == "FOUND" and e["pages_readable"] == 2 and e["pages_total"] is None
    assert [x["status"] for x in e["parts"]] == ["OPENED", "FAILED"]
    assert "NOT READ" in session_mode.plan_text(m)
    fi = tmp_path / "facts_in.json"
    chunk = mint_chunk(2)
    chunk["company_news"] = []
    fi.write_text(json.dumps({"date": DATE, "papers": {"Mint": chunk}}))
    code, rep = fin(tmp_path, fi)
    mint = next(p for p in rep["papers"] if p["paper"] == "Mint")
    assert code == 0 and mint["status"] == "PARTIAL" and mint["pages_total"] is None and mint["pages_read"] == 2
    assert "file(s) not read: 'Mint supplement 07122026.pdf'" in mint["note"]
    doc = json.loads((tmp_path / "out" / f"facts_{DATE}.json").read_text())
    assert validate.validate_def(doc, "facts_file") == []
    assert not list(pdfs.glob("*.pdf"))


def test_every_file_of_a_paper_unreadable_is_failed(tmp_path):
    pdfs = multi_day(tmp_path, [("Mint 07122026.pdf", b"%PDF-1.4 broken", "2026-12-07T00:40:00Z")])
    m = session_mode.prepare(pdfs, DATE, CFG, tmp_path / "work", now=NOW)
    assert next(x for x in m["papers"] if x["paper"] == "Mint")["status"] == "FAILED"
    fi = tmp_path / "facts_in.json"
    fi.write_text(json.dumps({"date": DATE, "papers": {}}))
    code, rep = fin(tmp_path, fi)
    mint = next(p for p in rep["papers"] if p["paper"] == "Mint")
    assert code == 1 and mint["status"] == "FAILED" and "Mint 07122026.pdf" in mint["note"]


def test_publish_refuses_synthetic_dry_run_output(tmp_path, repo):
    remote, clone = repo
    code, _ = session_mode.dry_run(DATE, tmp_path / "dry", CFG, now=NOW, tmp_root=str(tmp_path))
    assert code == 0
    assert session_mode.publish(tmp_path / "dry", DATE, CFG, repo=clone, sleep=lambda s: None) == 1
    assert remote_files(remote) == []


# ---------------------------------------------------------------- TEXT ROUTE (Drive file over 10 MB; Jay, 9 Dec 2026)
SMALL = {**CFG, "session": {**CFG["session"], "text_section_chars": 200}}
TLINE = "SYNTHETIC TEXT ROUTE LINE - NOT A REAL NEWSPAPER. Omega Cement plans a unit. "      # 77 characters


def text_day(tmp_path, files, listing=None):
    """files: {name: str or bytes}; listing: drive_files.json entries (the Drive PDF names)."""
    pdfs = tmp_path / "pdfs"
    pdfs.mkdir()
    for name, content in files.items():
        (pdfs / name).write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    if listing is not None:
        (pdfs / "drive_files.json").write_text(json.dumps(listing))
    return pdfs


def test_text_sections_cut_at_line_boundaries():
    text = "".join(f"{TLINE}{i}\n" for i in range(10))                                    # 10 lines of 79 chars
    secs = session_mode.text_sections(text, 200)
    assert [len(s) for s in secs] == [158] * 5 and "".join(secs) == text                 # 2 lines each
    assert all(s.endswith("\n") for s in secs)
    long_line = "word " * 100                                                             # one 500-char line
    secs = session_mode.text_sections(long_line, 200)
    assert "".join(secs) == long_line and all(len(s) <= 200 for s in secs) and len(secs) == 3
    assert session_mode.text_sections("\n \n\t\n", 200) == []


def test_prepare_text_route_file_is_identified_numbered_and_planned(tmp_path):
    name = "Business Standard Delhi.pdf"                                       # no date in the name: upload time
    text = "".join(f"{TLINE}{i}\n" for i in range(10))
    pdfs = text_day(tmp_path, {name + ".txt": text},
                    [{"name": name, "createdTime": "2026-12-07T03:40:00Z", "route": "text"}])
    m = session_mode.prepare(pdfs, DATE, SMALL, tmp_path / "work", now=NOW)
    assert m["schema_version"] == "news-session-manifest-1.3" and m["pdf_files"] == 0 and m["text_files"] == 1
    bs = next(e for e in m["papers"] if e["paper"] == "BS")
    assert bs["status"] == "FOUND" and bs["pages_readable"] == 5 and bs["pages_total"] == 5
    part = bs["parts"][0]
    assert (part["file_name"], part["route"], part["status"], part["first_page"], part["last_page"]) == (
        name, "text", "OPENED", 1, 5)
    assert part["pdf_path"] is None and part["text_path"].endswith(".pdf.txt")
    assert part["date_basis"] == "upload time" and part["time_source"] == "drive"     # createdTime of the PDF name
    assert [(x["page"], x["unit"], x["scanned"], x["file_page"]) for x in bs["pages"]] == [
        (n, "text_section", False, n) for n in range(1, 6)]
    assert "".join(Path(x["text_file"]).read_text() for x in bs["pages"]) == text
    plan = session_mode.plan_text(m)
    assert (f"file 1 '{name}' (TEXT ROUTE: Drive file over 10 MB, text only, no page images) = sections 1-5"
            in plan)
    assert "BS (Business Standard): 5 text sections in 1 file(s)" in plan and "page_NNN.txt = text section NNN" in plan
    assert "no PDF Read" in plan


def test_prepare_pdf_and_text_part_are_numbered_on(tmp_path):
    pdfs = text_day(tmp_path, {"Mint 07122026.pdf": make_pdf([P1, "p2"]),
                               "Mint supplement 07122026.pdf.txt": "".join(f"{TLINE}{i}\n" for i in range(4))})
    m = session_mode.prepare(pdfs, DATE, SMALL, tmp_path / "work", now=NOW)
    e = next(x for x in m["papers"] if x["paper"] == "Mint")
    assert [(x["route"], x["first_page"], x["last_page"]) for x in e["parts"]] == [("pdf", 1, 2), ("text", 3, 4)]
    assert [x["unit"] for x in e["pages"]] == ["pdf_page", "pdf_page", "text_section", "text_section"]
    assert "'Mint supplement 07122026.pdf' text sections 3-4" in e["note"]
    assert "Mint (Mint): 4 pages + text sections in 2 file(s)" in session_mode.plan_text(m)


def test_pdf_and_its_text_both_present_reads_the_pdf(tmp_path):
    pdfs = text_day(tmp_path, {"FE_07122026.pdf": make_pdf([TEXT]), "FE_07122026.pdf.txt": TLINE * 10})
    m = session_mode.prepare(pdfs, DATE, CFG, tmp_path / "work", now=NOW)
    fe = next(e for e in m["papers"] if e["paper"] == "FE")
    assert [(x["file_name"], x["route"]) for x in fe["parts"]] == [("FE_07122026.pdf", "pdf")]
    assert [x["unit"] for x in fe["pages"]] == ["pdf_page"]
    assert [i for i in m["ignored_files"] if i["name"] == "FE_07122026.pdf.txt"][0]["reason"].startswith(
        "text of a PDF that is also in the folder; the PDF is read")


def test_only_pdf_txt_counts_as_text_route(tmp_path):
    pdfs = text_day(tmp_path, {"FE_07122026.txt": TLINE * 10, "FE_07122026.pdf.TXT": TLINE * 10})
    m = session_mode.prepare(pdfs, DATE, CFG, tmp_path / "work", now=NOW)
    fe = next(e for e in m["papers"] if e["paper"] == "FE")
    assert [x["file_name"] for x in fe["parts"]] == ["FE_07122026.pdf"] and m["text_files"] == 1   # case-insensitive


@pytest.mark.parametrize("content,note", [(" \n\n ", "text file is empty"),
                                          (b"\xff\xfe\x00 not utf-8 \xc3", "text file could not be read: UnicodeDecodeError")])
def test_empty_or_unreadable_text_file_is_a_failed_part(tmp_path, content, note):
    pdfs = text_day(tmp_path, {"Mint 07122026.pdf.txt": content})
    m = session_mode.prepare(pdfs, DATE, CFG, tmp_path / "work", now=NOW)
    e = next(x for x in m["papers"] if x["paper"] == "Mint")
    assert e["status"] == "FAILED" and [(x["status"], x["route"], x["note"]) for x in e["parts"]] == [
        ("FAILED", "text", note)]
    fi = tmp_path / "facts_in.json"
    fi.write_text(json.dumps({"date": DATE, "papers": {}}))
    code, rep = fin(tmp_path, fi)
    mint = next(p for p in rep["papers"] if p["paper"] == "Mint")
    assert code == 1 and mint["status"] == "FAILED" and "'Mint 07122026.pdf'" in mint["note"]
    assert rep["pdfs_deleted"] is True and not list(pdfs.glob("*.pdf.txt"))


def test_text_route_paper_is_partial_with_the_note_and_text_is_deleted(tmp_path):
    pdfs = text_day(tmp_path, {"BS 07122026.pdf.txt": "".join(f"{TLINE}{i}\n" for i in range(10))})
    session_mode.prepare(pdfs, DATE, SMALL, tmp_path / "work", now=NOW)
    chunk = {"page_notes": [{"page": n, "status": "READ"} for n in range(1, 6)], "market_views": [], "views": [],
             "stock_calls": [], "company_news": [
                 {"page": 5, "company_text": "Omega Cement", "ticker_text": None, "category": "CAPEX_EXPANSION",
                  "sentiment": "POSITIVE", "summary": "Cement maker plans another unit."}],
             "red_flags": [], "macro_figures": []}
    fi = tmp_path / "facts_in.json"
    fi.write_text(json.dumps({"date": DATE, "papers": {"BS": chunk}}))
    code, rep = session_mode.finalize(fi, tmp_path / "work", DATE, tmp_path / "out", SMALL, now=NOW,
                                      resolver=Resolver(SYNTHETIC_MASTER, []))
    bs = next(p for p in rep["papers"] if p["paper"] == "BS")
    assert code == 0 and bs["status"] == "PARTIAL" and bs["pages_read"] == 5 and bs["pages_unconfirmed"] == []
    assert bs["note"].startswith(session_mode.TEXT_ROUTE_NOTE) and len(bs["note"]) <= 300
    assert rep["pdfs_downloaded"] == 1 and rep["pdfs_deleted"] is True and rep["temp_dir_removed"] is True
    assert not list(pdfs.glob("*.pdf.txt")) and not (tmp_path / "work").exists()
    doc = json.loads((tmp_path / "out" / f"facts_{DATE}.json").read_text())
    assert validate.validate_def(doc, "facts_file") == []
    assert doc["items"]["company_news"][0]["source"] == {"paper": "BS", "date": DATE, "page": 5, "unit": "text_section", "printed_page": None}


def test_text_route_unreported_sections_stay_unconfirmed(tmp_path):
    pdfs = text_day(tmp_path, {"BS 07122026.pdf.txt": "".join(f"{TLINE}{i}\n" for i in range(10))})
    session_mode.prepare(pdfs, DATE, SMALL, tmp_path / "work", now=NOW)
    chunk = {"page_notes": [{"page": 1, "status": "READ"}], "market_views": [], "views": [], "stock_calls": [],
             "company_news": [], "red_flags": [], "macro_figures": []}
    fi = tmp_path / "facts_in.json"
    fi.write_text(json.dumps({"date": DATE, "papers": {"BS": chunk}}))
    code, rep = session_mode.finalize(fi, tmp_path / "work", DATE, tmp_path / "out", SMALL, now=NOW,
                                      resolver=Resolver(SYNTHETIC_MASTER, []))
    bs = next(p for p in rep["papers"] if p["paper"] == "BS")
    assert code == 0 and bs["status"] == "PARTIAL" and bs["pages_unconfirmed"] == [2, 3, 4, 5]
    assert bs["note"].startswith(session_mode.TEXT_ROUTE_NOTE) and "4 section(s) not reported" in bs["note"]


def test_check_validates_pages_against_text_sections(tmp_path, capsys):
    pdfs = text_day(tmp_path, {"FE 07122026.pdf.txt": "".join(f"{TLINE}{i}\n" for i in range(4))})
    session_mode.prepare(pdfs, DATE, SMALL, tmp_path / "work", now=NOW)                 # 2 text sections
    ok = facts_in(tmp_path, {"stock_calls": []})                                         # pages 1 and 2
    assert session_mode.main(["check", "--facts-in", str(ok), "--work-dir", str(tmp_path / "work")]) == 0
    bad = facts_in(tmp_path, {"stock_calls": [item_call(page=3)]})
    assert session_mode.main(["check", "--facts-in", str(bad), "--work-dir", str(tmp_path / "work")]) == 1
    assert "outside chunk" in capsys.readouterr().out
    assert list(pdfs.glob("*.pdf.txt"))                                                  # check deletes nothing


def test_delete_removes_text_files_and_reports_a_survivor(tmp_path, monkeypatch):
    pdfs = text_day(tmp_path, {"a.pdf.txt": "x", "b.PDF.TXT": "y", "keep.txt": "z"})
    rep = {}
    session_mode._delete({"pdf_dir": str(pdfs)}, None, rep)
    assert sorted(f.name for f in pdfs.iterdir()) == ["keep.txt"] and rep["pdfs_deleted"] is True
    (pdfs / "c.pdf.txt").write_text("page text")
    real_unlink = Path.unlink

    def stuck(self, *a, **k):
        if self.name == "c.pdf.txt":
            raise OSError("locked")
        return real_unlink(self, *a, **k)
    monkeypatch.setattr(Path, "unlink", stuck)
    rep = {}
    session_mode._delete({"pdf_dir": str(pdfs)}, None, rep)
    assert rep["pdfs_deleted"] is False


def test_print_rules_has_the_text_route_rule(capsys):
    assert session_mode.main(["print-rules"]) == 0
    out = capsys.readouterr().out
    assert "11. TEXT ROUTE" in out and "TEXT SECTION number" in out and "no page image" in out


def test_publish_twice_with_identical_files_makes_one_commit(tmp_path, repo):
    """Step 0, 10 Dec 2026: the reader published NO_PAPERS twice (two identical commits)."""
    remote, clone = repo
    out = finalized_out(tmp_path)
    assert session_mode.publish(out, DATE, CFG, repo=clone, sleep=lambda s: None) == 0
    assert session_mode.publish(out, DATE, CFG, repo=clone, sleep=lambda s: None) == 0
    log = subprocess.run(["git", "log", "--oneline", "news-facts"], cwd=str(remote), capture_output=True, text=True)
    assert len(log.stdout.splitlines()) == 1


def test_publish_writes_session_id(tmp_path, repo):
    """G009 (B2-4): `publish --session <id>` writes `session=<id>` at the end of the runs.log line, so the session that
    did the work is known; without it the line is exactly as before. The CLI takes the option."""
    remote, clone = repo
    out = finalized_out(tmp_path)
    assert session_mode.publish(out, DATE, CFG, repo=clone, sleep=lambda s: None, session="session_01TEST") == 0
    log = subprocess.run(["git", "show", "news-facts:runs.log"], cwd=str(remote), capture_output=True, text=True).stdout
    line = log.strip().splitlines()[-1]
    assert line.startswith(f"{DATE} ") and line.endswith(" session=session_01TEST")
    # an old-format reader of the line (health_report) still reads date, status, kind and time
    from ops import health_report
    run = health_report.reader_runs(log)[-1]
    assert run["date"] == DATE and run["kind"] == session_mode.MODE
    # no --session: the line has no session field
    rep = json.loads((out / f"run_report_{DATE}.json").read_text())
    rep["errors"].append("second run")
    (out / f"run_report_{DATE}.json").write_text(json.dumps(rep))
    assert session_mode.publish(out, DATE, CFG, repo=clone, sleep=lambda s: None) == 0
    log = subprocess.run(["git", "show", "news-facts:runs.log"], cwd=str(remote), capture_output=True, text=True).stdout
    assert "session=" not in log.strip().splitlines()[-1]
    import re
    assert "--session" in subprocess.run([sys.executable, str(ENGINE / "news" / "session_mode.py"), "publish", "-h"],
                                         capture_output=True, text=True).stdout


def test_publish_refuses_a_session_id_that_would_break_the_log_line(tmp_path, repo):
    """G009: only letters, digits, _ . - are allowed in --session."""
    remote, clone = repo
    out = finalized_out(tmp_path)
    assert session_mode.publish(out, DATE, CFG, repo=clone, sleep=lambda s: None, session="a b\nc") == 1
    assert remote_files(remote) == []


# ---------------------------------------------------------------- NF-2 (plan item 7): page proof on the text route
# G003 (marker check): Drive writes `| [**Page N**]() |` at the start of every PDF page of a text-route file; the
# markers must run 1..last, a hole is PAGES_MISSING a-b. G007 (interim) + G003 step 12: a text-route file has no
# page count, so its last page can never be proven - reason PAGES_UNPROVEN, never READ. Register D102.
def marker_text(pages, lines=3):
    return "Sample daily title line\n" + "".join(
        f"| [**Page {n}**]() |\n" + "".join(f"{TLINE}page {n} line {i}.\n" for i in range(lines)) for n in pages)


def finalize_text(tmp_path, body, code="BS", cfg=CFG, name=None):
    pdfs = text_day(tmp_path, {name or f"{code} 07122026.pdf.txt": body})
    m = session_mode.prepare(pdfs, DATE, cfg, tmp_path / "work", now=NOW)
    e = next(x for x in m["papers"] if x["paper"] == code)
    chunk = {"page_notes": [{"page": n, "status": "READ"} for n in range(1, e["pages_readable"] + 1)],
             "market_views": [], "views": [], "stock_calls": [], "company_news": [], "red_flags": [], "macro_figures": []}
    fi = tmp_path / "facts_in.json"
    fi.write_text(json.dumps({"date": DATE, "papers": {code: chunk}}))
    code_, rep = session_mode.finalize(fi, tmp_path / "work", DATE, tmp_path / "out", cfg, now=NOW,
                                       resolver=Resolver(SYNTHETIC_MASTER, []))
    assert code_ == 0
    doc = json.loads((tmp_path / "out" / f"facts_{DATE}.json").read_text())
    assert validate.validate_def(doc, "facts_file") == []
    return next(p for p in rep["papers"] if p["paper"] == code), next(p for p in doc["papers"] if p["paper"] == code), m


def test_text_route_marker_hole_is_pages_missing(tmp_path):
    rec, pub, _ = finalize_text(tmp_path, marker_text(list(range(1, 7)) + list(range(9, 15))))
    assert rec["status"] == "PARTIAL" and "PAGES_MISSING" in rec["partial_reasons"]
    assert "PAGES_MISSING p.7-8" in rec["note"] and rec["note"].startswith(session_mode.TEXT_ROUTE_NOTE)
    assert rec["pages_missing"] == [7, 8] and pub["pages_missing"] == [7, 8] and len(rec["note"]) <= 300
    from decision import newsfeed
    assert newsfeed.only_text_route(pub) is False            # a hole is a fault: the reader status is not "ok"


def test_text_route_leading_marker_hole_is_pages_missing(tmp_path):
    rec, _, _ = finalize_text(tmp_path, marker_text(range(3, 11)))
    assert "PAGES_MISSING p.1-2" in rec["note"] and rec["pages_missing"] == [1, 2]


def test_text_route_no_markers_pages_unproven(tmp_path):
    """G007 (Mint on 12 Dec 2026: 0 page markers): the reason is recorded, never READ."""
    rec, pub, _ = finalize_text(tmp_path, "".join(f"{TLINE}{i}\n" for i in range(10)), code="Mint", cfg=SMALL)
    assert rec["status"] == "PARTIAL" and rec["partial_reasons"] == ["TEXT_ROUTE", "PAGES_UNPROVEN"]
    assert "no page markers" in rec["note"] and "pages_missing" not in rec
    from decision import newsfeed
    assert newsfeed.only_text_route(pub) is True             # the normal text-route state, as before NF-2


def test_text_route_without_sidecar_is_pages_unproven(tmp_path):
    """G003 step 12: markers 1..14 with no hole still cannot prove the last page (no page count on the text
    route; the splitter sidecar is RU-1)."""
    rec, pub, _ = finalize_text(tmp_path, marker_text(range(1, 15)))
    assert rec["partial_reasons"] == ["TEXT_ROUTE", "PAGES_UNPROVEN"] and "PAGES_MISSING" not in rec["note"]
    assert "last page not provable" in rec["note"] and "pages_missing" not in rec


def test_plain_page_lines_never_make_a_hole(tmp_path):
    """Only Drive's own marker line counts: a bare 'Page 9' line (a header or a stray line) never makes a hole."""
    body = "".join(f"Page {n}\n" + "".join(f"{TLINE}{n}-{i}\n" for i in range(3)) for n in (1, 2, 3, 9))
    rec, _, _ = finalize_text(tmp_path, body)
    assert "PAGES_MISSING" not in rec["partial_reasons"] and "pages_missing" not in rec


def test_prepare_tells_the_lead_which_marker_pages_are_missing(tmp_path):
    pdfs = text_day(tmp_path, {"BS 07122026.pdf.txt": marker_text(list(range(1, 7)) + list(range(9, 15)))})
    m = session_mode.prepare(pdfs, DATE, CFG, tmp_path / "work", now=NOW)
    e = next(x for x in m["papers"] if x["paper"] == "BS")
    assert e["parts"][0]["printed_pages"]["holes"] == [[7, 8]]
    block = session_mode.paper_block(m, e)
    assert "MISSING p.7-8" in block and "fetch the file's text again" in block


def test_add_chunk_twice_same_result(tmp_path):
    """G010: a chunk added again (a re-run inside the session) leaves the part exactly as one add did."""
    pdfs = text_day(tmp_path, {"BS 07122026.pdf.txt": "".join(f"{TLINE}{i}\n" for i in range(10))})
    m = session_mode.prepare(pdfs, DATE, SMALL, tmp_path / "work", now=NOW)
    ch = tmp_path / "BS_1-2.json"
    ch.write_text(json.dumps({"page_notes": [{"page": 1, "status": "READ"}, {"page": 2, "status": "READ"}],
                              "market_views": [], "views": [], "stock_calls": [], "company_news": [],
                              "red_flags": [], "macro_figures": []}))
    part = tmp_path / "parts" / "BS.json"
    assert session_mode.add_chunk(part, "BS", DATE, ch, m)[0] == []
    once = part.read_bytes()
    assert session_mode.add_chunk(part, "BS", DATE, ch, m)[0] == []
    assert part.read_bytes() == once


# ---------------------------------------------------------------- 05-10 (audit 22 Dec 2026): the switch by mode only
@pytest.mark.parametrize("mode", ["claude_session", "gemini_script"])
def test_load_config_accepts_both_reader_modes(tmp_path, mode):
    p = tmp_path / "news_reader.json"
    p.write_text(json.dumps({**CFG, "mode": mode}), encoding="utf-8")
    assert output.load_config(p)["mode"] == mode
    # the offline dry run (CI, news_reader.yml) works in both modes
    assert session_mode.main(["--config", str(p), "dry-run", "--date", DATE, "--out", str(tmp_path / "dry")]) == 0


def test_the_claude_reader_cannot_publish_after_the_switch(tmp_path, repo, capsys):
    remote, clone = repo
    out = finalized_out(tmp_path)
    cfg = {**CFG, "mode": "gemini_script"}
    assert session_mode.publish(out, DATE, cfg, repo=clone, sleep=lambda s: None) == 1
    assert "REFUSED" in capsys.readouterr().out and remote_files(remote) == []


@pytest.mark.parametrize("mode", ["claude_session", "gemini_script"])
def test_the_engine_upgrade_works_in_both_modes(monkeypatch, tmp_path, mode):
    from decision import newsfeed
    p = tmp_path / "news_reader.json"
    p.write_text(json.dumps({**CFG, "mode": mode}), encoding="utf-8")
    monkeypatch.setattr(newsfeed, "_UPGRADE", {})
    monkeypatch.setattr(output, "load_config", lambda _p, real=output.load_config: real(p))
    doc = {"items": {"red_flags": [{"fact": {"company_text": "SBI", "ticker_text": None},
                                    "derived": {"resolution": {"nse_symbol": None}}}]}}
    assert newsfeed.upgrade_doc(doc)["resolved"] == 1 and "error" not in doc["_engine_upgrade"]
