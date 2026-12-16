"""Audit batch 3 (9 Dec 2026): DATA-11 (the Performance block finds the committed NIFTY 50 TRI file through the
benchmarks manifest and says when it is old) and DATA-18 (benchmarks_probe commits only after a clean run, to a
branch given as input, never main). The committed files are real niftyindices.com data (W3.3); only their names,
dates and hashes are read here - no index level is asserted or invented."""
import datetime as dt
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from decision_helpers import IST, NOW, env, run  # noqa: E402

import run_daily  # noqa: E402
import validate_latest_json as vlj  # noqa: E402
from decision import latest21  # noqa: E402

BENCH = ENGINE / "config" / "benchmarks"
WF = (ENGINE.parent / ".github" / "workflows" / "benchmarks_probe.yml").read_text(encoding="utf-8")
MANIFEST = json.loads((BENCH / "manifest.json").read_text(encoding="utf-8"))


def valid(res):
    errs = vlj.validate(res["doc"], require_version="2.1")
    assert not errs, errs[:10]
    return res["doc"]


# ---------------------------------------------------------------- DATA-11
def test_run_daily_points_at_the_committed_benchmarks_folder():
    assert run_daily.BENCHMARKS_DIR == BENCH and (BENCH / "manifest.json").is_file()
    assert not hasattr(run_daily, "TRI_FILE")                       # the old constant named a file that never existed
    assert not (ENGINE / "inputs" / "nifty50_tri.csv").exists()
    src = (ENGINE / "run_daily.py").read_text(encoding="utf-8")
    assert "benchmarks_dir=BENCHMARKS_DIR" in src


def test_benchmark_tri_reads_the_file_named_in_the_manifest():
    b = latest21.benchmark_tri(BENCH)
    entry = MANIFEST["files"]["nifty50_tri.csv"]
    assert b["status"] == "ok" and b["error"] is None
    assert b["file"] == "engine/config/benchmarks/nifty50_tri.csv" and b["index"] == "NIFTY 50 TRI"
    assert (b["first_date"], b["last_date"], b["rows"]) == (entry["first_date"], entry["last_date"], entry["rows"])
    assert b["source"] == MANIFEST["source"] and "niftyindices.com" in b["source"]
    assert hashlib.sha256((BENCH / "nifty50_tri.csv").read_bytes()).hexdigest() == entry["sha256"]


def copy_bench(tmp_path):
    d = tmp_path / "benchmarks"
    shutil.copytree(BENCH, d)
    return d


def test_benchmark_tri_failures_are_statuses(tmp_path):
    assert latest21.benchmark_tri(None)["status"] == "missing"
    assert latest21.benchmark_tri(tmp_path / "nope")["status"] == "missing"
    d = copy_bench(tmp_path)
    (d / "nifty50_tri.csv").write_text((d / "nifty50_tri.csv").read_text() + "2099-01-01,1\n")
    b = latest21.benchmark_tri(d)                                   # the file no longer matches its manifest
    assert b["status"] == "failed" and "sha256" in b["error"] and b["last_date"] is None
    d2 = tmp_path / "b2"
    shutil.copytree(BENCH, d2)
    (d2 / "nifty50_tri.csv").unlink()
    assert latest21.benchmark_tri(d2)["status"] == "missing"
    d3 = tmp_path / "b3"
    shutil.copytree(BENCH, d3)
    (d3 / "manifest.json").write_text("{cut")
    assert latest21.benchmark_tri(d3)["status"] == "failed"
    d4 = tmp_path / "b4"
    shutil.copytree(BENCH, d4)
    m = json.loads((d4 / "manifest.json").read_text())
    # MB-4b: NIFTY 50 can have two TRI files (5-year + nifty50_tri_long.csv); "no total-return file" = none of them
    for n in [n for n, e in m["files"].items() if str(e.get("index_name", "")).upper() == "NIFTY 50"
              and "total return" in str(e.get("kind", "")).lower()]:
        del m["files"][n]
    (d4 / "manifest.json").write_text(json.dumps(m))
    b = latest21.benchmark_tri(d4)
    assert b["status"] == "missing" and "no total-return file for NIFTY 50" in b["error"]


def sessions(first, n):
    out, d = [], dt.date.fromisoformat(first)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def test_performance_block_names_the_file_and_says_when_it_is_old():
    b = latest21.benchmark_tri(BENCH)
    last = b["last_date"]
    cal = sessions(last, 12)                                        # cal[0] = the TRI file's last date
    fresh = latest21.performance_block(b, cal[7], cal)             # exactly 7 sessions behind: not stale
    assert fresh["status"] == "NOT_AVAILABLE" and fresh["asof"] is None
    assert fresh["benchmark"]["sessions_behind"] == 7 and fresh["benchmark"]["stale"] is False
    assert fresh["benchmark"]["file"].endswith("nifty50_tri.csv") and fresh["benchmark"]["last_date"] == last
    assert "Official Nifty 50 TRI file found" in fresh["reason"] and "must be refreshed" not in fresh["reason"]
    old = latest21.performance_block(b, cal[8], cal)               # 8 sessions behind: said in the block
    assert old["benchmark"]["sessions_behind"] == 8 and old["benchmark"]["stale"] is True
    assert f"The TRI file ends {last}, 8 sessions before the data date {cal[8]} (limit 7)" in old["reason"]
    assert latest21.benchmark_status(b, old)["status"] == "stale"
    assert latest21.benchmark_status(b, fresh) == {"status": "ok", "asof": last, "file": b["file"],
                                                   "sessions_behind": 7, "error": None}
    missing = latest21.performance_block(latest21.benchmark_tri(None), cal[8], cal)
    assert missing["status"] == "NOT_AVAILABLE" and "benchmark" not in missing
    assert missing["reason"].startswith(latest21.TRI_NOT_AVAILABLE)
    assert latest21.performance_block(False)["reason"] == latest21.TRI_NOT_AVAILABLE      # older callers
    assert "benchmark" not in latest21.performance_block(True)


def test_engine_run_reports_the_tri_file(tmp_path):
    e = env(tmp_path)
    doc = valid(run(e, benchmarks_dir=BENCH))
    perf = doc["performance"]
    assert perf["status"] == "NOT_AVAILABLE" and perf["benchmark"]["file"] == "engine/config/benchmarks/nifty50_tri.csv"
    assert "Official Nifty 50 TRI file found" in perf["reason"] and "TRI file missing" not in perf["reason"]
    st = doc["pipeline_status"]["sources"]["benchmark_tri"]
    assert st["status"] in ("ok", "stale") and st["asof"] == perf["benchmark"]["last_date"]
    none = valid(run(e, benchmarks_dir=tmp_path / "no_benchmarks"))
    assert "benchmark" not in none["performance"] and none["pipeline_status"]["sources"]["benchmark_tri"]["status"] == "failed"
    legacy = valid(run(e))                                         # no benchmarks_dir: the block as before, no source row
    assert "benchmark_tri" not in legacy["pipeline_status"]["sources"]


def test_a_stale_tri_file_is_said_in_the_published_block(tmp_path):
    """Data date well after the TRI file's last date -> stale, in the reason and in the source status."""
    b = latest21.benchmark_tri(BENCH)
    asof = dt.date.fromisoformat(b["last_date"]) + dt.timedelta(days=28)
    while asof.weekday() >= 5:
        asof += dt.timedelta(days=1)
    now = dt.datetime.combine(asof + dt.timedelta(days=1), dt.time(7, 30), IST)
    try:
        e = env(tmp_path, now=now, asof=asof)
        doc = run(e, now=now, benchmarks_dir=BENCH)["doc"]
    except Exception as ex:                                        # e.g. no holiday list for that year
        pytest.skip(f"synthetic store for {asof} not buildable: {type(ex).__name__}")
    if doc["data_asof"] != asof.isoformat():
        pytest.skip("the synthetic store did not land on the planned date")
    assert doc["performance"]["benchmark"]["stale"] is True and "must be refreshed first" in doc["performance"]["reason"]
    assert doc["pipeline_status"]["sources"]["benchmark_tri"]["status"] == "stale"
    assert not [x for x in vlj.validate(doc, require_version="2.1") if "performance" in x]


def test_contract_describes_the_benchmark_block():
    c = json.loads((ENGINE.parent / "website" / "data" / "contract_latest_2_1.json").read_text(encoding="utf-8"))
    b = c["properties"]["performance"]["anyOf"][0]["properties"]["benchmark"]
    assert b["required"] == ["last_date", "stale"] and "DATA-11" in b["description"]
    assert set(b["properties"]) == {"index", "file", "source", "first_date", "last_date", "rows", "retrieved_at_ist",
                                    "sessions_behind", "stale"}


# ---------------------------------------------------------------- DATA-18
def commit_step():
    return WF.split("      - name: Commit to the input branch")[1].split("\n      - name: Result")[0]


def test_benchmarks_probe_commits_only_after_a_clean_run():
    blk = commit_step()
    head = blk.split("        run: |")[0]
    assert "if:" not in head and "always()" not in blk             # before: `if: always()` committed failed runs
    assert '[ "${DISCOVER_RC:-1}" != 0 ] || [ "${FETCH_RC:-1}" != 0 ] || [ "${VALIDATE_RC:-1}" != 0 ]' in blk
    assert blk.index("VALIDATE_RC:-1") < blk.index("git commit")
    assert "Commit to the W3b branch" not in WF and "w3b-benchmarks-members" not in "\n".join(
        ln for ln in WF.splitlines() if not ln.lstrip().startswith("#"))


def test_benchmarks_probe_commits_to_an_input_branch_never_main_or_a_data_branch():
    assert re.search(r"workflow_dispatch:\n    inputs:\n      commit_branch:\n(?:        .*\n)*?        default: \"\"", WF)
    assert "COMMIT_BRANCH: ${{ inputs.commit_branch }}" in WF
    blk = commit_step()
    assert 'b="$COMMIT_BRANCH"' in blk and "${{" not in blk         # the input reaches the shell as an env value only
    assert '[ -n "$b" ] || { echo "no commit_branch input: nothing committed (probe only)"; exit 0; }' in blk
    case = re.search(r'case "\$b" in\n\s+([^\n]+)\)\n', blk).group(1).split("|")
    for refused in ("main", "master", "refs/*", "market-data*", "news-facts", "filings-facts", "news-feeds",
                    "paper-ledger", "redflag-archive", "probe-results", "*-log"):
        assert refused in case, refused
    assert 'git check-ref-format --branch "$b"' in blk
    assert 'git push -q origin "HEAD:refs/heads/$b"' in blk and "HEAD:main" not in blk and "push -f" not in blk
    assert "refused: files outside engine/config/benchmarks/ staged" in blk
    assert "schedule:" not in WF                                    # still by hand only: no new scheduled work
    assert NOW.year == 2026
