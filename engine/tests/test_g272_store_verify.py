"""G272 (AR-O30, Check 3, D145): a list or algo-stats run never uses an unverified market-data store without saying so.

Sat 19 Dec 2026: the weekly run 50439071257 and algo-stats 50439248792 used market-data `7ee4c3e`
('market data VERIFY-FAILED exit 4 run 50386696955') with no marker. Only the evening run was gated (it starts only
after a successful market-data run). Now:
  * engine/ops/store_verify.py decides 'verified' from the market-data commit subjects, the same formats the
    evening gate (schedule_guard.STORE_VERIFIED_RE) and past_members.push_message use;
  * daily_run.yml (morning, weekly) falls back to market-data-prev (the last verified store) with a ::warning::,
    and writes .data/store_check.json for the engine; no verified store at all -> the head is kept and the engine
    sets freshness.no_new_buys STORE_NOT_VERIFIED;
  * run_daily.py --store-check: STORE_FALLBACK_PREV / STORE_NOT_VERIFIED freshness notes; schema stays 2.1;
  * algo_stats.yml skips the computation and the commit on an unverified store (job still success).
Offline: local git repos only, no network."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(ENGINE))
from ops import schedule_guard, store_verify as sv  # noqa: E402
from universe import past_members  # noqa: E402

WF = REPO / ".github" / "workflows"
DAILY = (WF / "daily_run.yml").read_text(encoding="utf-8")
ALGO = (WF / "algo_stats.yml").read_text(encoding="utf-8")

# Real subjects (market_data.yml line 326 / 278, past_members.push_message; 7ee4c3e and 9850781 are the live heads
# of market-data and market-data-prev on 20 Dec 2026)
OK = "market data VERIFIED-OK run 50064530119"
FAILED = "market data VERIFY-FAILED exit 4 run 50386696955"
PASS = "market data pass 3 run 50386696955"
PM_OK = past_members.push_message(2, "50500000001", "9850781aaaa", OK)
PM_BAD = past_members.push_message(1, "50500000002", "7ee4c3ebbbb", FAILED)
PM_DIV_OK = past_members.push_message(1, "50500000003", "9850781aaaa", OK, dividends_only=True)


# ---------------------------------------------------------------- 1. the rule on the real formats
def test_verified_ok_head_is_verified():
    r = sv.verify_subjects([OK])
    assert r["status"] == "VERIFIED" and "VERIFIED-OK" in r["reason"]


def test_verify_failed_head_is_not_verified_with_the_exit_code():
    r = sv.verify_subjects([FAILED])
    assert r["status"] == "NOT_VERIFIED"
    assert "exit 4" in r["reason"]


def test_a_pass_commit_head_is_a_store_never_verified():
    """'market data pass N run M' = pushed after a pass, before the final verify (a run stopped or still running)."""
    r = sv.verify_subjects([PASS, OK])
    assert r["status"] == "NOT_VERIFIED" and "pass 3" in r["reason"]


def test_past_members_on_top_of_a_verified_store_is_verified():
    assert PM_OK.endswith("(VERIFIED-OK)")
    assert sv.verify_subjects([PM_OK])["status"] == "VERIFIED"              # depth-1 clone: the carried tag
    assert sv.verify_subjects([PM_OK, OK])["status"] == "VERIFIED"          # deeper log: the parent decides too
    assert sv.verify_subjects([PM_DIV_OK, PM_OK, OK])["status"] == "VERIFIED"


def test_past_members_on_top_of_a_failed_store_is_not_verified():
    assert PM_BAD.endswith("(parent-not-verified)")
    for log in ([PM_BAD], [PM_BAD, FAILED], [PM_OK, PM_BAD, FAILED]):
        r = sv.verify_subjects(log)
        assert r["status"] == "NOT_VERIFIED", log


def test_a_carried_tag_never_overrides_a_failed_parent():
    """A past-members subject that claims VERIFIED-OK over a VERIFY-FAILED parent is a contradiction: fail closed."""
    assert sv.verify_subjects([PM_OK, FAILED])["status"] == "NOT_VERIFIED"


@pytest.mark.parametrize("log", [[], [""], ["initial commit"], ["market data VERIFIED-OK"],
                                 ["xmarket data VERIFIED-OK run 1"], ["past_members pass 1 run 2 (VERIFIED-OK)"]])
def test_unknown_or_empty_subjects_fail_closed(log):
    assert sv.verify_subjects(log)["status"] == "NOT_VERIFIED"


def test_same_verified_marker_as_the_evening_gate():
    """'Verified' is decided as the evening gate does (AUD-A-02b): the same regex for market_data.yml's final commit."""
    assert sv.STORE_VERIFIED_RE.pattern == schedule_guard.STORE_VERIFIED_RE.pattern
    assert sv.MARKER == past_members.MARKER


# ---------------------------------------------------------------- 2. decide (head, optional prev) and the CLI
def _git(*a, cwd):
    subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"})


def _store(path: Path, *subjects) -> Path:
    """A local git repo with one commit per subject, OLDEST first (the last subject is the head)."""
    path.mkdir(parents=True)
    _git("init", "-q", cwd=path)
    for i, s in enumerate(subjects):
        (path / "manifest.json").write_text(json.dumps({"i": i}))
        _git("add", "-A", cwd=path)
        _git("commit", "-q", "-m", s, cwd=path)
    return path


def test_decide_verified_head_uses_the_head(tmp_path):
    d = sv.decide(_store(tmp_path / "h", OK))
    assert (d["state"], d["use"]) == ("VERIFIED", "head") and d["head_subject"] == OK


def test_decide_failed_head_with_verified_prev_falls_back(tmp_path):
    d = sv.decide(_store(tmp_path / "h", FAILED), _store(tmp_path / "p", OK))
    assert (d["state"], d["use"]) == ("FALLBACK_PREV", "prev")
    assert d["head_subject"] == FAILED and d["used_subject"] == OK
    assert "exit 4" in d["reason"]
    assert d["head_sha"] in d["message"] and d["used_sha"] in d["message"]    # the warning names both heads


def test_decide_failed_head_and_unverified_prev_keeps_the_head(tmp_path):
    """market_data.yml's first run copies the head to prev unverified: such a prev is no fallback."""
    d = sv.decide(_store(tmp_path / "h", FAILED), _store(tmp_path / "p", PASS))
    assert (d["state"], d["use"]) == ("NOT_VERIFIED", "head") and d["used_subject"] == FAILED


def test_decide_failed_head_without_prev_keeps_the_head(tmp_path):
    d = sv.decide(_store(tmp_path / "h", FAILED), None)
    assert (d["state"], d["use"]) == ("NOT_VERIFIED", "head")
    d = sv.decide(_store(tmp_path / "h2", FAILED), tmp_path / "missing")
    assert (d["state"], d["use"]) == ("NOT_VERIFIED", "head")


def test_decide_missing_head_uses_a_verified_prev(tmp_path):
    d = sv.decide(tmp_path / "nohead", _store(tmp_path / "p", OK))
    assert (d["state"], d["use"]) == ("FALLBACK_PREV", "prev")


def test_cli_writes_the_check_file_and_prints_key_values(tmp_path, capsys):
    out = tmp_path / "store_check.json"
    rc = sv.main(["decide", "--head", str(_store(tmp_path / "h", FAILED)), "--prev", str(_store(tmp_path / "p", OK)),
                  "--out", str(out)])
    lines = capsys.readouterr().out.splitlines()
    assert rc == 0
    assert "verified=false" in lines and "use=prev" in lines and "state=FALLBACK_PREV" in lines
    assert any(x.startswith("message=") for x in lines)
    doc = json.loads(out.read_text())
    assert doc["state"] == "FALLBACK_PREV" and doc["head_subject"] == FAILED and doc["used_subject"] == OK
    rc = sv.main(["decide", "--head", str(_store(tmp_path / "h2", OK))])
    assert rc == 0 and "verified=true" in capsys.readouterr().out.splitlines()


# ---------------------------------------------------------------- 3. the engine: freshness fields, validator PASS
def _dry(tmp_path, check, mode="weekly"):
    import run_daily
    out = tmp_path / "latest.json"
    args = ["--dry-run", "--out", str(out), "--mode", mode, "--now", "2026-12-19T09:10:00+05:30"]
    if check is not None:
        cf = tmp_path / "store_check.json"
        cf.write_text(json.dumps(check) if isinstance(check, dict) else check)
        args += ["--store-check", str(cf)]
    rc = run_daily.main(args)
    return rc, json.loads(out.read_text()) if out.exists() else None


def _check(state):
    return {"state": state, "use": "prev" if state == "FALLBACK_PREV" else "head",
            "head_sha": "7ee4c3e", "head_subject": FAILED, "used_sha": "9850781" if state == "FALLBACK_PREV" else "7ee4c3e",
            "used_subject": OK if state == "FALLBACK_PREV" else FAILED,
            "reason": "market-data head failed its own verification (VERIFY-FAILED exit 4)"}


def _codes(doc):
    return [n["code"] for n in doc["freshness"].get("notes") or []]


def test_engine_without_store_check_is_unchanged(tmp_path):
    rc, doc = _dry(tmp_path, None)
    assert rc == 0
    assert "STORE_NOT_VERIFIED" not in doc["freshness"]["no_new_buys_reasons"]
    assert not {"STORE_FALLBACK_PREV", "STORE_NOT_VERIFIED"} & set(_codes(doc))
    assert doc["todays_list"]["buy"], "the SYNTHETIC weekly dry run has BUY rows (baseline of the next tests)"


def test_engine_fallback_prev_says_so_and_still_passes(tmp_path):
    rc, doc = _dry(tmp_path, _check("FALLBACK_PREV"))
    assert rc == 0
    note = [n for n in doc["freshness"]["notes"] if n["code"] == "STORE_FALLBACK_PREV"]
    assert len(note) == 1 and sv.public_subject(FAILED) in note[0]["text"] and len(note[0]["text"]) <= 400
    assert "run ...6955" in note[0]["text"] and "50386696955" not in json.dumps(doc)    # privacy scan: no 9+ digits
    assert "STORE_NOT_VERIFIED" not in doc["freshness"]["no_new_buys_reasons"]       # a verified store: buys allowed
    st = doc["pipeline_status"]["sources"]["market_data_verify"]
    assert st["status"] == "stale" and st["state"] == "FALLBACK_PREV"
    assert st["rejected_head"] == sv.public_subject(FAILED) and st["used"] == sv.public_subject(OK)


def test_engine_not_verified_blocks_new_buys_and_passes_the_validator(tmp_path):
    rc, doc = _dry(tmp_path, _check("NOT_VERIFIED"))
    assert rc == 0                                                   # the validator PASSed and the file was written
    fr = doc["freshness"]
    assert fr["no_new_buys"] is True and "STORE_NOT_VERIFIED" in fr["no_new_buys_reasons"]
    note = [n for n in fr["notes"] if n["code"] == "STORE_NOT_VERIFIED"]
    assert len(note) == 1 and "no new buys" in note[0]["text"].lower() and sv.public_subject(FAILED) in note[0]["text"]
    assert doc["todays_list"]["buy"] == [] and "STORE_NOT_VERIFIED" in doc["todays_list"]["buy_blocked_reasons"]
    assert not [a for a in doc["actions"] if a["action"] == "BUY"]
    assert not [w for w in doc["watchlist"] if w["decision"] == "BUY"]
    assert doc["pipeline_status"]["sources"]["market_data_verify"]["status"] == "failed"


def test_engine_unreadable_store_check_fails_closed(tmp_path):
    rc, doc = _dry(tmp_path, "{not json")
    assert rc == 0 and "STORE_NOT_VERIFIED" in doc["freshness"]["no_new_buys_reasons"]


def test_validator_requires_the_reason_with_the_note():
    import validate_latest_json as v
    doc = {"freshness": {"no_new_buys": False, "no_new_buys_reasons": [],
                         "notes": [{"code": "STORE_NOT_VERIFIED", "text": "x"}]}}
    errs = v.check_store_verify(doc)
    assert errs and "STORE_NOT_VERIFIED" in errs[0]
    doc["freshness"].update(no_new_buys=True, no_new_buys_reasons=["STORE_NOT_VERIFIED"])
    assert v.check_store_verify(doc) == []


# ---------------------------------------------------------------- 4. the workflows
def _steps(text, job):
    yaml = pytest.importorskip("yaml")
    return yaml.safe_load(text)["jobs"][job]["steps"]


def _idx(steps, needle):
    for i, s in enumerate(steps):
        if needle in (s.get("name") or ""):
            return i
    raise AssertionError(f"no step named like {needle!r}")


def test_daily_run_store_check_runs_after_checkout_and_before_the_engine():
    steps = _steps(DAILY, "run")
    i_branches, i_check = _idx(steps, "Check out data branches"), _idx(steps, "verified market-data store")
    i_sm, i_build = _idx(steps, "NSE equity symbol master"), _idx(steps, "Build latest.json")
    assert i_branches < i_check < i_sm < i_build
    s = steps[i_check]
    # every mode: the evening run waits in its own queue (group daily-run) and can check the store out while a second
    # price run (group market-data) is pushing "market data pass N" (audit round 2, the late price-job crons)
    assert "if" not in s
    run = s["run"]
    assert "python engine/ops/store_verify.py decide" in run and "market-data-prev" in run
    assert "::warning::" in run and ".data/store_check.json" in run
    assert "--store-check .data/store_check.json" in steps[i_build]["run"]


def test_algo_stats_skips_computation_and_commit_on_an_unverified_store():
    steps = _steps(ALGO, "stats")
    i_clone, i_bt, i_commit = (_idx(steps, "Read-only clone of market-data"), _idx(steps, "Algo backtest"),
                               _idx(steps, "Commit algo_stats.json"))
    clone = steps[i_clone]
    assert clone.get("id") == "md" and "python3 engine/ops/store_verify.py decide" in clone["run"]
    assert "::notice::" in clone["run"] and "GITHUB_OUTPUT" in clone["run"]
    for i in (i_bt, i_commit):
        assert steps[i]["if"] == "steps.md.outputs.verified == 'true'", steps[i]["name"]


def _run_store_step(tmp_path, head_subjects, prev_subjects, mode="morning"):
    """Run the real daily_run.yml store-check step with bash against local repos (the remote URL line is pointed at a
    local bare repo; nothing else in the script is changed)."""
    steps = _steps(DAILY, "run")
    script = steps[_idx(steps, "verified market-data store")]["run"]
    remote = tmp_path / "remote.git"
    _git("init", "-q", "--bare", str(remote), cwd=tmp_path)
    if prev_subjects:
        src = _store(tmp_path / "prevsrc", *prev_subjects)
        _git("push", "-q", str(remote), "HEAD:refs/heads/market-data-prev", cwd=src)
    work = tmp_path / "work"
    (work / "engine").mkdir(parents=True)
    os.symlink(ENGINE / "ops", work / "engine" / "ops")
    os.symlink(ENGINE.parent / ".github", work / ".github")          # the step asks branch_state.sh (audit #3 C2)
    (work / ".data").mkdir()
    if head_subjects:
        _store(work / ".data" / "market-data", *head_subjects)
    lines = script.splitlines()
    url_lines = [i for i, ln in enumerate(lines) if ln.strip().startswith('URL="https://x-access-token:')]
    assert len(url_lines) == 1
    lines[url_lines[0]] = f'URL="file://{remote}"'
    env = {**os.environ, "MODE": mode, "TOKEN": "x", "GITHUB_REPOSITORY": "o/r",
           "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md")}
    p = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", "\n".join(lines)], cwd=work, env=env,
                       capture_output=True, text=True)
    md = work / ".data" / "market-data"
    head = subprocess.run(["git", "-C", str(md), "log", "-1", "--format=%s"], capture_output=True,
                          text=True).stdout.strip() if md.exists() else None
    chk = work / ".data" / "store_check.json"
    return p, head, (json.loads(chk.read_text()) if chk.exists() else None)


def test_store_step_falls_back_to_prev_with_a_warning(tmp_path):
    p, head, chk = _run_store_step(tmp_path, [FAILED], [OK])
    assert p.returncode == 0, p.stdout + p.stderr
    assert head == OK and chk["state"] == "FALLBACK_PREV"
    assert "::warning::" in p.stdout and FAILED in p.stdout and OK in p.stdout


def test_store_step_keeps_a_verified_head(tmp_path):
    p, head, chk = _run_store_step(tmp_path, [OK, PM_OK], [OK])
    assert p.returncode == 0, p.stdout + p.stderr
    assert head == PM_OK and chk["state"] == "VERIFIED" and "::warning::" not in p.stdout


def test_store_step_without_prev_keeps_the_head_and_marks_not_verified(tmp_path):
    p, head, chk = _run_store_step(tmp_path, [FAILED], None)
    assert p.returncode == 0, p.stdout + p.stderr
    assert head == FAILED and chk["state"] == "NOT_VERIFIED"
    assert "::warning::" in p.stdout and "STORE_NOT_VERIFIED" in p.stdout


def test_public_subject_masks_a_long_number_before_a_full_stop():
    """Audit finding 08-5: '(?![\\\\d.])' was meant for decimals, but a number that ends a sentence passed too."""
    for tail in (".", ",", ")", "", ". Next"):
        assert sv.public_subject("run 48656626142" + tail) == "run ...6142" + tail
    assert sv.public_subject("1234567890.55 and 0.123456789") == "1234567890.55 and 0.123456789"      # decimals stay
