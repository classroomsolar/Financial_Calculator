"""G086 / AR-O31 (Check 3, 19 Dec 2026): benchmarks-weekly ran three times on Sat 19 Dec because every run found no
new rows (NO_CHANGE), so manifest.json `retrieved_at_ist` - the same-day gate's key - stayed at 18 Dec.

Fix tested here (offline, tmp_path fixtures):
  * every COMPLETED guard run (UPDATED or NO_CHANGE) with --stamp writes manifest `last_checked_ist` (IST date-time);
    the gate keys on it (and still on `retrieved_at_ist`, whichever is newer); a refused run writes no stamp;
  * two same-day runs with no new rows -> the second is gated out; a run on the next day runs;
  * a change of mf_tracking.json that is ONLY its `computed_at_ist` line is dropped, so it causes no commit;
  * the commit message is built from THIS run's guard result (--result), never from stale manifest values.
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ops import benchmarks_refresh as br  # noqa: E402
from ops import weekly_chain as wc  # noqa: E402
import test_m2_benchmarks_weekly as fx  # noqa: E402  (the guard's fixture builders)

REPO = ENGINE.parent
WF = (REPO / ".github" / "workflows" / "benchmarks_weekly.yml").read_text(encoding="utf-8")
SAT = dt.date(2026, 12, 26)
NOW = "2026-12-26T09:20:00+05:30"
NEW_PRICE = [("2026-12-09", "72.00", "72.60", "71.90", "72.40")]


def _setup(tmp_path, tri_new, price_new, stale_refresh=True):
    st, fe = tmp_path / "stored", tmp_path / "fetched"
    extra = {"retrieved_at_ist": "2026-12-18T21:36:22+05:30"}
    if stale_refresh:                                   # what 19 Dec's message printed: an old run's 5 rows each
        extra["refresh"] = {"appended_rows": {n: 5 for n in fx.TRI_FILES}}
    fx.make_dir(st, fx.TRI_OLD, fx.PRICE_OLD, extra_manifest=extra)
    fx.make_dir(fe, tri_new, price_new)
    vp = tmp_path / "validate.json"
    vp.write_text(json.dumps(fx.VALID))
    return st, fe, vp


def _guard(tmp_path, st, fe, vp, now=NOW, stamp=True, result=None):
    args = ["--stored", str(st), "--fetched", str(fe), "--validation", str(vp), "--today", now[:10],
            "--holidays", str(fx._hol(tmp_path)), "--now", now]
    if stamp:
        args.append("--stamp")
    if result:
        args += ["--result", str(result)]
    return br.main(args)


def _man(st):
    return json.loads((st / "manifest.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- the stamp
def test_no_change_run_writes_only_the_stamp(tmp_path, capsys):
    st, fe, vp = _setup(tmp_path, fx.TRI_OLD, fx.PRICE_OLD)
    before = {p.name: p.read_bytes() for p in st.iterdir()}
    old_man = _man(st)
    assert _guard(tmp_path, st, fe, vp) == 0
    out = capsys.readouterr().out
    assert "NO_CHANGE" in out and "last_checked_ist" in out
    man = _man(st)
    assert man.pop("last_checked_ist") == NOW
    assert man == old_man                                              # nothing else in the manifest changed
    after = {p.name: p.read_bytes() for p in st.iterdir()}
    assert {n for n in after if after[n] != before[n]} == {"manifest.json"}       # the CSVs are untouched


def test_updated_run_also_writes_the_stamp(tmp_path):
    st, fe, vp = _setup(tmp_path, fx.TRI_OLD + [("2026-12-09", "103.00")], fx.PRICE_OLD + NEW_PRICE)
    assert _guard(tmp_path, st, fe, vp) == 0
    man = _man(st)
    assert man["last_checked_ist"] == NOW and man["files"]["nifty50_tri.csv"]["last_date"] == "2026-12-09"
    for n, e in man["files"].items():                                   # the sha256 read-back still holds
        assert fx.sha((st / n).read_bytes()) == e["sha256"]


def test_refused_run_writes_no_stamp(tmp_path):
    st, fe, vp = _setup(tmp_path, fx.TRI_OLD + [("2026-12-09", "119.00")], fx.PRICE_OLD + NEW_PRICE)
    before = {p.name: p.read_bytes() for p in st.iterdir()}
    assert _guard(tmp_path, st, fe, vp) == br.REFUSED_RC
    assert {p.name: p.read_bytes() for p in st.iterdir()} == before
    assert "last_checked_ist" not in _man(st)


def test_two_same_day_no_change_runs_the_second_is_gated_out(tmp_path):
    st, fe, vp = _setup(tmp_path, fx.TRI_OLD, fx.PRICE_OLD)
    mp = st / "manifest.json"
    # before the first run the manifest says 18 Dec: the first start of Sat 26 Dec runs
    assert wc.decide("benchmarks-weekly", mp, "workflow_run", SAT)["run"] is True
    assert _guard(tmp_path, st, fe, vp) == 0                            # NO_CHANGE, stamp written
    assert _man(st)["retrieved_at_ist"].startswith("2026-12-18")        # the old key alone would let it through
    for ev in ("workflow_run", "schedule"):
        d = wc.decide("benchmarks-weekly", mp, ev, SAT)
        assert d["run"] is False and "already" in d["reason"], ev
    assert wc.decide("benchmarks-weekly", mp, "workflow_dispatch", SAT)["run"] is True    # by hand: never skipped
    assert wc.decide("benchmarks-weekly", mp, "schedule", SAT + dt.timedelta(days=1))["run"] is True


def test_gate_takes_the_newer_of_the_stamp_and_retrieved_at(tmp_path):
    m = tmp_path / "manifest.json"
    m.write_text(json.dumps({"retrieved_at_ist": "2026-12-26T21:00:00+05:30",
                             "last_checked_ist": "2026-12-19T09:20:00+05:30"}))
    assert wc.decide("benchmarks-weekly", m, "schedule", SAT)["run"] is False      # a hand probe run today counts
    m.write_text(json.dumps({"last_checked_ist": "2026-12-26T09:20:00+05:30"}))
    assert wc.decide("benchmarks-weekly", m, "schedule", SAT)["run"] is False
    m.write_text(json.dumps({"last_checked_ist": "garbage"}))
    assert wc.decide("benchmarks-weekly", m, "schedule", SAT)["run"] is True       # fail open


def test_stamp_without_the_flag_is_not_written(tmp_path):
    st, fe, vp = _setup(tmp_path, fx.TRI_OLD, fx.PRICE_OLD)
    before = {p.name: p.read_bytes() for p in st.iterdir()}
    assert _guard(tmp_path, st, fe, vp, stamp=False) == 0
    assert {p.name: p.read_bytes() for p in st.iterdir()} == before


# ---------------------------------------------------------------- this run's result -> the commit message
def test_result_and_message_for_a_no_change_run_ignore_stale_values(tmp_path):
    st, fe, vp = _setup(tmp_path, fx.TRI_OLD, fx.PRICE_OLD)
    res = tmp_path / "guard_result.json"
    assert _guard(tmp_path, st, fe, vp, result=res) == 0
    r = json.loads(res.read_text(encoding="utf-8"))
    assert r["status"] == "NO_CHANGE" and r["checked_at_ist"] == NOW and r["last_date"] == "2026-12-08"
    assert r["appended_rows"] == {n: 0 for n in (*fx.TRI_FILES, "nifty50_price.csv")}
    msg = wc.commit_message(r, "777")
    assert msg.startswith("data: benchmarks weekly NO_CHANGE") and "run 777" in msg
    assert "2026-12-08" in msg and "5" not in msg.replace("2026-12-08", "").replace("777", "")
    assert "\n" not in msg


def test_result_and_message_for_an_updated_run(tmp_path):
    st, fe, vp = _setup(tmp_path, fx.TRI_OLD + [("2026-12-09", "103.00")], fx.PRICE_OLD + NEW_PRICE)
    res = tmp_path / "guard_result.json"
    assert _guard(tmp_path, st, fe, vp, result=res) == 0
    r = json.loads(res.read_text(encoding="utf-8"))
    assert r["status"] == "UPDATED" and r["last_date"] == "2026-12-09"
    assert r["appended_rows"] == {n: 1 for n in (*fx.TRI_FILES, "nifty50_price.csv")}
    msg = wc.commit_message(r, "778")
    assert msg.startswith("data: benchmarks weekly UPDATED to 2026-12-09") and "+4 rows" in msg and "run 778" in msg


def test_commit_message_cli(tmp_path, capsys):
    res = tmp_path / "r.json"
    res.write_text(json.dumps({"status": "NO_CHANGE", "last_date": "2026-12-24", "appended_rows": {"a.csv": 0},
                               "checked_at_ist": NOW}))
    assert wc.main(["commit-message", "--result", str(res), "--run-id", "9"]) == 0
    assert capsys.readouterr().out.strip() == wc.commit_message(json.loads(res.read_text()), "9")
    # an unreadable result never gives a message built from old values
    assert wc.main(["commit-message", "--result", str(tmp_path / "missing.json"), "--run-id", "9"]) == 0
    assert "result unreadable" in capsys.readouterr().out


# ---------------------------------------------------------------- mf_tracking.json: timestamp-only change dropped
TRACK = {"schema": 1, "computed_at_ist": "2026-12-19T09:13:00+05:30", "source": "MFapi.in",
         "funds": {"1": {"status": "OK", "pct": -0.12, "computed_on": "2026-12-19"}}}


def _txt(d):
    return json.dumps(d, indent=1) + "\n"


def test_only_key_changed():
    new = {**TRACK, "computed_at_ist": "2026-12-19T15:10:00+05:30"}
    assert wc.only_key_changed(_txt(TRACK), _txt(new), "computed_at_ist") is True
    other = json.loads(_txt(new))
    other["funds"]["1"]["pct"] = -0.13
    assert wc.only_key_changed(_txt(TRACK), _txt(other), "computed_at_ist") is False
    assert wc.only_key_changed(_txt(TRACK), _txt(TRACK), "computed_at_ist") is True       # no change at all
    assert wc.only_key_changed(None, _txt(new), "computed_at_ist") is False                # new file
    assert wc.only_key_changed("{", _txt(new), "computed_at_ist") is False                 # unreadable old
    assert wc.only_key_changed(_txt(TRACK), _txt({k: v for k, v in TRACK.items() if k != "source"}),
                               "computed_at_ist") is False                                 # a key removed


def test_keep_if_only_stamp_restores_the_committed_bytes(tmp_path, capsys):
    old, f = tmp_path / "old.json", tmp_path / "mf_tracking.json"
    old.write_text(_txt(TRACK))
    f.write_text(_txt({**TRACK, "computed_at_ist": "2026-12-19T16:31:00+05:30"}))
    assert wc.main(["keep-if-only-stamp", "--file", str(f), "--old", str(old), "--key", "computed_at_ist"]) == 0
    assert f.read_bytes() == old.read_bytes()                       # git now sees no change: no commit, no deploy
    assert "only computed_at_ist changed" in capsys.readouterr().out
    changed = json.loads(_txt(TRACK))
    changed["funds"]["1"]["pct"] = 0.5
    f.write_text(_txt(changed))
    assert wc.main(["keep-if-only-stamp", "--file", str(f), "--old", str(old), "--key", "computed_at_ist"]) == 0
    assert json.loads(f.read_text())["funds"]["1"]["pct"] == 0.5    # a real change is kept
    # no committed copy (a new file) -> kept
    assert wc.main(["keep-if-only-stamp", "--file", str(f), "--old", str(tmp_path / "none.json"),
                    "--key", "computed_at_ist"]) == 0
    assert json.loads(f.read_text())["funds"]["1"]["pct"] == 0.5


def test_old_cli_still_works_for_algo_stats(tmp_path):
    a = tmp_path / "algo_stats.json"
    a.write_text(json.dumps({"run_date": "2026-12-26"}))
    out = tmp_path / "o"
    assert wc.main(["--kind", "algo-stats", "--file", str(a), "--event", "schedule", "--today", "2026-12-26",
                    "--github-output", str(out)]) == 0
    assert out.read_text().strip() == "run=false"


# ---------------------------------------------------------------- the workflow text
def _commit_job():
    return WF.split("\n  commit:\n", 1)[1].split("\n  index_lists:\n")[0]


def test_workflow_guard_writes_stamp_and_result():
    c = _commit_job()
    guard = c.split("- name: Append-only guard")[1].split("- name:")[0]
    assert "--stamp" in guard and "--result /tmp/guard_result.json" in guard


def test_workflow_drops_a_timestamp_only_tracking_change_before_git_add():
    step = _commit_job().split("- name: Commit engine/config/benchmarks/ to main (those files only)")[1]
    keep = ("python3 engine/ops/weekly_chain.py keep-if-only-stamp --file engine/config/benchmarks/mf_tracking.json "
            "--key computed_at_ist")
    assert keep in step and step.index(keep) < step.index("git add engine/config/benchmarks")


def test_workflow_message_comes_from_this_runs_guard_result():
    step = _commit_job().split("- name: Commit engine/config/benchmarks/ to main (those files only)")[1]
    assert "weekly_chain.py commit-message --result /tmp/guard_result.json" in step
    assert 'm["refresh"]["appended_rows"]' not in step and "appended_rows" not in step
    assert re.search(r'git commit -qm "\$msg"', step)
