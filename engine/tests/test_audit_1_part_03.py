"""Audit 1, Part 03 (30 Dec 2026): findings P3-1 to P3-11, and P1-12 of Part 01 (the job files). No network."""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

import decision_helpers as H
import run_daily
import validate_latest_json as V
from decision import paper_clock
from decision import todays_list as tl
from news import feeds
from ops import schedule_guard
from redflags import archive
from redflags import company_map as cm
from redflags import rules

ROOT = Path(__file__).resolve().parents[2]
UNI = cm.Universe.load(ROOT / "engine/config/universe/nifty500.csv")
MAPPER = feeds.HeadlineMapper.from_files()
LINK = "https://example.invalid/x"


def flag(title):
    """The whole way of a headline: mapping -> type -> the engine's own second look -> (symbol, type) or None."""
    sym = MAPPER.map(title)[0]
    doc = {"items": [{"symbol": sym, "redflag_type": feeds.redflag_type(title, sym), "title": title, "link": LINK, "source": "SYNTHETIC",
                      "published_ist": "2026-12-29T10:00:00+05:30"}]}
    out = [e for it in feeds.redflag_items([doc]) for e in rules.headline_evidence(it, lambda **k: cm.resolve(UNI, **k))[0]]
    return (out[0]["symbol"], out[0]["type"]) if out else None


# ---------------------------------------------------------------- P3-1: a longer name in capitals
@pytest.mark.parametrize("title", [
    "35% Crash in Three Sessions: Cyient DLM shares extend losses after guidance cut",
    "Cyient DLM cuts FY27 revenue growth guidance to 20-25%, lowers EBITDA margin outlook",
    "Cyient DLM Shares Tank After Guidance Cut As JPMorgan Sees More Downside",
    "Tata Steel XYZ defaults on loan", "Sun Pharma Advanced Research Shares Tumble After Guidance Cut",
    "Emami Paper Mills Shares Tumble After Guidance Cut", "Indigo Paints Shares Tumble After Sharp Guidance Cut"])
def test_another_companys_name_in_capitals_is_not_this_company(title):
    assert MAPPER.map(title)[0] is None and flag(title) is None


@pytest.mark.parametrize("title,symbol", [
    ("Cyient shares extend losses after guidance cut", "CYIENT"), ("Cyient CEO quits after guidance cut", "CYIENT"),
    ("Cyient Q3 guidance cut worries investors", "CYIENT"), ("Infosys ADRs jump over 4% after AI-led technology deal", "INFY"),
    ("City Union Bank FD interest rates changed: What depositors can earn now", "CUB"),
    ("Wipro US business wins a large deal", "WIPRO"),
    ("Juniper Green Energy signs SJVN PPA for 300 MW project", "SJVN"), ("SBI UPI, YONO services hit by technical glitch", "SBIN"),
    ("Hyundai Motor India CFO Wangdo Hur resigns", "HYUNDAI"), ("Adani Enterprises NCD issue subscribed 3 times on Day 1", "ADANIENT"),
    ("CYIENT CUTS GUIDANCE AGAIN, SHARES FALL", "CYIENT")])
def test_a_known_abbreviation_still_leaves_the_name_as_it_is(title, symbol):
    assert MAPPER.map(title)[0] == symbol, MAPPER.map(title)


def test_a_flag_stored_by_the_older_rules_is_read_again():
    doc = {"items": [{"symbol": "CYIENT", "redflag_type": "guidance_cut", "title": "Cyient DLM shares fall after guidance cut", "link": LINK,
                      "source": "SYNTHETIC", "feed_id": "syn", "published_ist": "2026-12-29T10:00:00+05:30"}]}
    assert feeds.redflag_items([doc]) == [] and feeds.news_rows(doc)[0]["symbol"] is None and feeds.news_rows(doc)[0]["type"] is None


# ---------------------------------------------------------------- P3-5: the company only speaks
@pytest.mark.parametrize("title", [
    "Banks may tighten transaction security with OTPs as cyber fraud risks rise in 2027: IndusInd Bank",
    "Banks see more loan fraud this year: IndusInd Bank CEO Rajiv Anand", "IndusInd Bank says lenders face rising digital frauds",
    "Indian banks reported fewer frauds in FY27, says Yes Bank", "NBFCs may see more defaults in microfinance: Yes Bank"])
def test_the_company_that_only_speaks_of_all_banks_has_no_flag(title):
    assert flag(title) is None


@pytest.mark.parametrize("title,want", [
    ("Received SEBI show-cause notice, will reply in time: Yes Bank", ("YESBANK", "sebi_or_regulator_order")),
    ("Fraud of Rs 50 crore found at Pune branch: IndusInd Bank", ("INDUSINDBK", "fraud_or_forensic")),
    ("Banks tighten checks after fraud in our microfinance book: IndusInd Bank", ("INDUSINDBK", "fraud_or_forensic")),
    ("IndusInd Bank says auditors found fraud in microfinance book", ("INDUSINDBK", "fraud_or_forensic")),
    ("Lenders in shock: IndusInd Bank fraud widens", ("INDUSINDBK", "fraud_or_forensic"))])
def test_a_company_that_speaks_of_itself_keeps_its_flag(title, want):
    assert flag(title) == want


# ---------------------------------------------------------------- P3-2: a run that waited behind another one still publishes
LIST = "website/data/latest.json"
DAILY = (ROOT / ".github/workflows/daily_run.yml").read_text(encoding="utf-8")
GIT_ENV = {**os.environ, "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "commit.gpgsign", "GIT_CONFIG_VALUE_0": "false",
           "GIT_CONFIG_KEY_1": "push.negotiate", "GIT_CONFIG_VALUE_1": "false", "PUBLISH_SLEEP_S": "0", "PUBLISH_TRIES": "2"}


def git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True, env=GIT_ENV).stdout.strip()


@pytest.fixture
def two_runs(tmp_path):
    """A bare main and two checkouts of the same commit: two runs that were asked for before the first one had published."""
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "o.git")
    seed = tmp_path / "seed"
    git(tmp_path, "clone", "-q", str(tmp_path / "o.git"), "seed")
    for rel, text in ((LIST, '{"n": 0}'), ("website/data/price_history.json", "{}"), ("other.txt", "x"),
                      ("engine/ops/schedule_guard.py", (ROOT / "engine/ops/schedule_guard.py").read_text(encoding="utf-8"))):
        (seed / rel).parent.mkdir(parents=True, exist_ok=True)
        (seed / rel).write_text(text)
    git(seed, "config", "user.name", "t"), git(seed, "config", "user.email", "t@example.invalid")
    git(seed, "checkout", "-q", "-B", "main"), git(seed, "add", "-A"), git(seed, "commit", "-q", "-m", "seed"), git(seed, "push", "-q", "origin", "HEAD:main")
    for c in ("a", "b"):
        git(tmp_path, "clone", "-q", "--depth", "1", f"file://{tmp_path}/o.git", c)
        git(tmp_path / c, "config", "user.name", "t"), git(tmp_path / c, "config", "user.email", "t@example.invalid")
    return tmp_path


def publish(repo, text, live, mode="morning", history="{}"):
    (repo / LIST).write_text(text)
    h = repo / "website/data/price_history.json"
    h.write_text(history) if history is not None else h.unlink(missing_ok=True)
    # the guard itself is tested in test_schedule_guard.py: here it answers what the test says
    (repo / "engine/ops/schedule_guard.py").write_text(f"print('publish={live}'); print('reason=test')")
    return subprocess.run(["bash", str(ROOT / ".github/scripts/publish_main.sh"), mode, "data: list", "body", LIST, "website/data/price_history.json"],
                          cwd=repo, capture_output=True, text=True, env={**GIT_ENV, "LIVE_COPY": str(repo / "live.json")})


def test_the_second_run_puts_its_list_on_top_of_the_first(two_runs):
    a, b, o = two_runs / "a", two_runs / "b", two_runs / "o.git"
    assert publish(a, '{"n": 1}', "true").returncode == 0
    git(two_runs / "seed", "pull", "-q", "origin", "main")
    (two_runs / "seed/other.txt").write_text("y")                                  # somebody else's commit stays
    git(two_runs / "seed", "commit", "-qam", "other"), git(two_runs / "seed", "push", "-q", "origin", "HEAD:main")
    r = publish(b, '{"n": 2}', "true", history=None)
    assert r.returncode == 0, r.stdout + r.stderr
    assert git(o, "show", f"main:{LIST}") == '{"n": 2}' and git(o, "show", "main:other.txt") == "y"
    assert "price_history" not in git(o, "ls-tree", "-r", "--name-only", "main")      # AR-W18: gone with the run that had none
    assert git(o, "rev-list", "--count", "main") == "4" and "schedule_guard" not in git(o, "log", "--name-only", "--format=", "-3", "main")


def test_the_guard_is_asked_again_when_the_live_list_changed(two_runs):
    assert publish(two_runs / "a", '{"n": 1}', "true").returncode == 0
    r = publish(two_runs / "b", '{"n": 2}', "false", mode="evening")
    assert r.returncode == 0 and "latest.json kept" in r.stdout
    assert git(two_runs / "o.git", "show", f"main:{LIST}") == '{"n": 1}'


def test_a_push_that_never_works_is_red(two_runs):
    hook = two_runs / "o.git/hooks/pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n"), hook.chmod(0o755)
    r = publish(two_runs / "a", '{"n": 1}', "true")
    assert r.returncode == 1 and "::error::" in r.stdout and git(two_runs / "o.git", "show", f"main:{LIST}") == '{"n": 0}'


def test_the_jobs_that_write_start_from_the_newest_main():
    jobs = yaml.safe_load(DAILY)["jobs"]
    for name in ("run", "on-failure"):
        co = next(s for s in jobs[name]["steps"] if str(s.get("uses", "")).startswith("actions/checkout@"))
        assert co["with"]["ref"] == "main", name
    step = next(s for s in jobs["run"]["steps"] if s.get("name") == "Commit latest.json only")
    assert "publish_main.sh" in step["run"] and "--rebase" not in step["run"]


def _run(i, h, m, conclusion, event="workflow_dispatch"):
    t = dt.datetime(2026, 12, 30, h, m, tzinfo=rules.IST).astimezone(dt.timezone.utc)
    return {"id": i, "display_title": "daily-run mode morning trigger x attempt 1", "event": event, "conclusion": conclusion, "head_branch": "main",
            "created_at": t.strftime("%Y-%m-%dT%H:%M:%SZ")}


@pytest.mark.parametrize("runs,done", [
    ([_run(1, 8, 46, "success")], True), ([_run(1, 8, 46, "success"), _run(2, 8, 48, "failure")], False),
    ([_run(1, 8, 46, "failure"), _run(2, 8, 48, "success")], True), ([_run(1, 8, 46, "success"), _run(2, 8, 48, "cancelled")], False),
    ([_run(1, 8, 46, "success"), _run(2, 8, 48, "failure"), _run(3, 8, 56, "success")], True),
    ([_run(1, 8, 46, "success"), {**_run(2, 8, 48, "failure"), "head_branch": "all-companies"}], True), ([], False)])
def test_a_retry_is_skipped_only_by_a_success_after_the_failure(runs, done):
    now = dt.datetime(2026, 12, 30, 9, 10, tzinfo=rules.IST)
    for trigger in ("retry", "timer"):
        g = schedule_guard.daily_gate("workflow_dispatch", "", "morning", "99", runs, None, now, trigger=trigger, attempt="2" if trigger == "retry" else "1")
        assert g["run"] is (not done), g["reason"]


# ---------------------------------------------------------------- P3-10: the last check before the commit can fail
def test_a_failed_last_check_stops_the_job(tmp_path):
    step = next(s for s in yaml.safe_load(DAILY)["jobs"]["run"]["steps"] if s.get("name") == "Validate again before commit")
    (tmp_path / "python").write_text("#!/bin/sh\necho FAIL\nexit 1\n"), (tmp_path / "python").chmod(0o755)
    r = subprocess.run(["bash", "-e", "-c", step["run"]], cwd=tmp_path, env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}, capture_output=True, text=True)
    assert r.returncode == 1 and (tmp_path / "run.txt").read_text() == "FAIL\n"


# ---------------------------------------------------------------- P1-12: RBI's list holds only 10 releases
CFG = json.loads((ROOT / "engine/config/redflag_sources.json").read_text(encoding="utf-8"))


def _rbi(n, hour=17):
    return {"source": "rbi_press_releases", "source_name": "RBI", "title": f"SYNTHETIC release {n}", "raw_text": "", "date_only": False,
            "link": f"https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid={n}", "published_ist": f"2026-12-28T{hour:02d}:00:00+05:30"}


def test_a_release_no_read_has_seen_is_named():
    got = archive.never_read([_rbi(n) for n in (64256, 64257, 64262, 64263)], CFG)
    assert got == {"rbi_press_releases": [64258, 64259, 64260, 64261]}
    assert archive.never_read([_rbi(64256), _rbi(64257)], CFG) == {"rbi_press_releases": []} and archive.never_read([], CFG) == {}


def test_two_writers_of_the_archive_lose_nothing(tmp_path):
    git(tmp_path, "init", "-q", "--bare", "-b", archive.BRANCH, "o.git")
    git(tmp_path, "clone", "-q", str(tmp_path / "o.git"), "s")
    git(tmp_path / "s", "config", "user.name", "t"), git(tmp_path / "s", "config", "user.email", "t@example.invalid")
    (tmp_path / "s/README").write_text("x"), git(tmp_path / "s", "checkout", "-q", "-B", archive.BRANCH)
    git(tmp_path / "s", "add", "-A"), git(tmp_path / "s", "commit", "-q", "-m", "seed"), git(tmp_path / "s", "push", "-q", "origin", archive.BRANCH)
    now = dt.datetime(2026, 12, 28, 18, 0, tzinfo=rules.IST)
    url = str(tmp_path / "o.git")
    for items in ([_rbi(1), _rbi(2)], [_rbi(2), _rbi(3)]):
        assert archive.push_items(url, items, now, CFG, message="t", pause_s=0).startswith("pushed: 2026-12-28/official_2026-12-28.json")
    assert archive.push_items(url, [_rbi(3)], now, CFG, message="t", pause_s=0) == "nothing new"
    doc = json.loads(git(tmp_path / "o.git", "show", f"{archive.BRANCH}:2026-12-28/official_2026-12-28.json"))
    assert [i["title"][-1] for i in doc["items"]] == ["1", "2", "3"]
    assert "deploymentEnabled" in git(tmp_path / "o.git", "show", f"{archive.BRANCH}:website/vercel.json")       # Vercel never builds it
    with pytest.raises(RuntimeError, match="not pushed after 2 tries"):
        archive.push_items(str(tmp_path / "none.git"), [_rbi(4)], now, CFG, message="t", tries=2, pause_s=0)


def test_every_start_of_the_filings_job_reads_rbi_and_never_turns_it_red():
    job = yaml.safe_load((ROOT / ".github/workflows/filings_fetch.yml").read_text(encoding="utf-8"))["jobs"]["rbi"]
    assert job["continue-on-error"] is True and "needs" not in job and "if" not in job
    assert "archive.py read --source rbi_press_releases" in job["steps"][-1]["run"]


# ---------------------------------------------------------------- P3-4: a missed weekly check also means: no rank sells were checked
def test_a_missed_weekly_check_names_the_rank_sells_and_its_date():
    text = tl.weekly_check_text("2026-12-17", "2026-12-21")
    assert tl.missed_weekly_check(text) == "2026-12-18" and "rank sells" in text
    assert tl.missed_weekly_check(tl.weekly_check_text("2026-12-29", "2026-12-30")) is None and tl.missed_weekly_check(None) is None


# ---------------------------------------------------------------- P3-6: a lost or damaged clock never starts again
EVENTS = [{"event": "ORDER", "signal_date": "2026-12-11"}, {"event": "ORDER", "signal_date": "2026-12-18"}]


def clock(folder, asof, events=EVENTS):
    return paper_clock.build(ledger_dir=folder, calendar=["2026-12-14", "2026-12-18", asof], asof=asof, persist=True, costs=None, bench_dir=None, events=events,
                             nav_at=lambda d: 1e6, after_tax_at=lambda d: None, start_value=1e6)


@pytest.mark.parametrize("text", ["{", "[]", '{"start_session": "soon"}', '{"start_session": null}'])
def test_a_damaged_clock_stops_with_its_reason(tmp_path, text):
    (tmp_path / paper_clock.FILE).write_text(text)
    with pytest.raises(ValueError, match="is damaged"):                         # the pipeline shows it as FAILED and writes no file
        clock(tmp_path, "2027-03-01")


def test_a_missing_clock_beside_a_running_portfolio_writes_no_new_start(tmp_path):
    r = clock(tmp_path, "2027-03-01")
    assert r["side"] is None and r["public"]["status"] == "FAILED" and "2026-12-18" in r["public"]["reason"]
    assert clock(tmp_path, "2026-12-14", EVENTS[:1])["side"]["start_session"] == "2026-12-14"      # the real first start: only older events


# ---------------------------------------------------------------- P3-7, P3-9, P3-11: the whole engine on made-up data
@pytest.fixture(scope="module")
def env(tmp_path_factory):
    return H.env(tmp_path_factory.mktemp("p03"))


def test_no_weekly_file_from_a_refused_ledger(tmp_path):
    e = H.env(tmp_path)
    res = H.run(e, mode="weekly", persist=True)
    assert any(k.startswith("weekly/") for k in res["side_files"])
    Path(e["ledger"]).mkdir(parents=True, exist_ok=True)
    (Path(e["ledger"]) / "ledger.jsonl").write_text("{broken\n")
    res = H.run(e, mode="weekly", persist=True)
    assert "LEDGER_INVALID" in res["doc"]["freshness"]["no_new_buys_reasons"]
    assert not any(k.startswith("weekly/") for k in res["side_files"]) and any("WEEKLY_FILE_NOT_WRITTEN" in n for n in res["notes"])


THREE = ("sebi_rss", "rbi_press_releases", "ibbi_public_announcements")


def _contradiction(doc):
    doc["newspapers"]["papers"][0].update(status="READ", pages_read=0, pages_total=27)
    return doc


def test_a_refused_reading_record_with_no_official_source_gives_a_list_without_buys(env):
    d = H.run(env, fail=THREE)["doc"]
    assert d["todays_list"]["buy"]
    errors, lines = run_daily.publish_gate(_contradiction(d))
    assert errors and run_daily.rebuild_without(d, errors, lines) == {"papers"}
    d = H.run(env, fail=THREE, leave_out=("papers",))["doc"]
    assert run_daily.publish_gate(d) == ([], []) and d["todays_list"]["buy"] == []
    assert "RED_FLAG_CHECK_INCOMPLETE" in d["freshness"]["no_new_buys_reasons"]


def test_the_daily_run_builds_the_list_again(tmp_path, monkeypatch):
    seen, real = [], run_daily.pipeline.run

    def once_wrong(**kw):
        seen.append(kw["leave_out"])
        kw["redflag_http"] = H.synthetic.official_http(kw["now"], fail=THREE)
        res = real(**kw)
        return res if kw["leave_out"] else {**res, "doc": _contradiction(res["doc"])}
    monkeypatch.setattr(run_daily.pipeline, "run", once_wrong)
    out = tmp_path / "latest.json"
    assert run_daily.main(["--dry-run", "--mode", "morning", "--now", H.NOW.isoformat(), "--out", str(out)]) == 0
    assert seen == [(), ("papers",)] and json.loads(out.read_text())["todays_list"]["buy"] == []


def test_ranks_moved_by_a_refused_scorecard_are_worked_out_again(env):
    line = ["WARNING optional display field scorecard dropped (AR-E19): 1 validator error(s), first: x"]
    d = H.run(env)["doc"]
    assert run_daily.rebuild_without(d, [], line) == set() and run_daily.rebuild_without(d, [], []) == set()
    d["watchlist"][0]["flags"].append("SCORECARD_TILT_+5")
    assert run_daily.rebuild_without(d, [], line) == {"scorecard"} and run_daily.rebuild_without(d, [], []) == set()
    d = H.run(env, leave_out=("scorecard",))["doc"]
    assert d["scorecard"] == [] and not any(str(f).startswith("SCORECARD_TILT") for w in d["watchlist"] for f in w["flags"])


# ---------------------------------------------------------------- P3-8: the validator works the rank exit and the sector limit out again
def _acts(env, *acts, weekly=True):
    d = H.run(env)["doc"]
    d["pipeline_status"]["sources"]["engine_mode"]["weekly_check"] = weekly
    rows = [w for w in d["watchlist"] if w["rank"]]
    d["actions"] = [{"symbol": w["symbol"], "name": w["name"], "sector": sec or w["sector"], "rank": w["rank"], "action": act, "rule": rule}
                    for act, rule, pick, sec in acts for w in [rows[pick]]]
    return [e for e in V._check_actions_and_flags(d) if "D22" in e and "rule" in e or "sector limit" in e]


def test_the_rank_exit_is_checked_a_second_time(env):
    ranks = [w["rank"] for w in H.run(env)["doc"]["watchlist"] if w["rank"]]
    good, bad = ranks.index(min(ranks)), ranks.index(max(ranks))
    if max(ranks) > 40:
        assert _acts(env, ("SELL", "D22a", bad, None)) == []
    assert any("not worse than the hold rank" in e for e in _acts(env, ("SELL", "D22a", good, None)))
    assert any("only at the weekly check" in e for e in _acts(env, ("SELL", "D22a", bad, None), weekly=False))


def test_more_buys_in_one_sector_than_the_limit_allows_are_refused(env):
    assert _acts(env, *[("BUY", "D21", i, "Power") for i in range(5)]) == []
    assert any("6 BUY rows of 5% each in Power" in e for e in _acts(env, *[("BUY", "D21", i, "Power") for i in range(6)]))
