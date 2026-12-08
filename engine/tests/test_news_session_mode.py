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
from news import run_reader, session_mode, validate  # noqa: E402
from news.resolver import Resolver  # noqa: E402
from news.synthetic import SYNTHETIC_MASTER, make_pdf  # noqa: E402

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
CFG = run_reader.load_config(ENGINE / "config" / "news_reader.json")
DATE = "2026-12-07"
NOW = dt.datetime(2026, 12, 7, 7, 20, tzinfo=run_reader.IST)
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
    assert [(x["page"], x["scanned"]) for x in fe["pages"]] == [(1, False), (2, True)]
    assert fe["pages"][0]["chars"] > 200 and Path(fe["pages"][0]["text_file"]).read_text().startswith("SYNTHETIC")
    assert {e["paper"]: e["status"] for e in m["papers"]} == {"FE": "FOUND", "ET": "MISSING", "MINT": "MISSING",
                                                              "BS": "MISSING"}
    assert (tmp_path / "work" / "manifest.json").exists()
    plan = session_mode.plan_text(m)
    assert "SCANNED pages [2]" in plan and "ET: MISSING" in plan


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
    assert next(e for e in m["papers"] if e["paper"] == "MINT")["status"] == "MISSING"      # uploaded 5 Dec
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


def test_finalize_happy_path_same_shapes_as_run_reader(tmp_path):
    pdfs, _ = prepared(tmp_path)
    code, rep = fin(tmp_path, facts_in(tmp_path))
    assert code == 0 and rep["status"] == "PARTIAL" and rep["mode"] == "claude_session"
    assert {p["paper"]: p["status"] for p in rep["papers"]} == {"FE": "READ", "ET": "MISSING", "MINT": "MISSING",
                                                                "BS": "MISSING"}
    doc = json.loads((tmp_path / "out" / f"facts_{DATE}.json").read_text())
    assert validate.validate_def(doc, "facts_file") == []
    call = doc["items"]["stock_calls"][0]
    assert call["derived"]["resolution"]["nse_symbol"] == "SYNALPHA"
    assert call["derived"]["target"]["value"] == 1250.0 and call["source"] == {"paper": "FE", "date": DATE, "page": 1}
    api_keys = set(run_reader.new_report(DATE, "real", NOW, {}))
    assert set(rep) == api_keys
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


def test_finalize_schema_failure_exits_nonzero_and_still_deletes(tmp_path):
    pdfs, _ = prepared(tmp_path)
    bad = item_call()
    bad["action"] = "STRONG_BUY"
    code, rep = fin(tmp_path, facts_in(tmp_path, {"stock_calls": [bad]}))
    assert code == 1 and rep["status"] == "FAILED"
    assert any("STRONG_BUY" in d or "allowed values" in d for d in rep["items_dropped"])
    assert not (tmp_path / "out" / f"facts_{DATE}.json").exists()
    assert (tmp_path / "out" / f"run_report_{DATE}.json").exists()
    assert rep["pdfs_deleted"] is True and not list(pdfs.glob("*.pdf")) and not (tmp_path / "work").exists()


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
    assert sorted(remote_files(remote)) == [f"{DATE}/facts_{DATE}.json", f"{DATE}/run_report_{DATE}.json", "runs.log"]
    assert "README.txt" not in remote_files(remote)                                 # orphan: main's files not there
    # a second publish appends to the existing branch
    rep = json.loads((out / f"run_report_{DATE}.json").read_text())
    rep["errors"].append("second run")
    (out / f"run_report_{DATE}.json").write_text(json.dumps(rep))
    assert session_mode.publish(out, DATE, CFG, repo=clone, sleep=lambda s: None) == 0
    log = subprocess.run(["git", "log", "--oneline", "news-facts"], cwd=str(remote), capture_output=True, text=True)
    assert len(log.stdout.splitlines()) == 2


@pytest.mark.parametrize("planted", ["page.pdf", "FE/page_001.txt"])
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
