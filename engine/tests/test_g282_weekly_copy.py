"""G282 (AR-O35, D141 (2), G081): the Saturday weekly list is kept as a dated copy on history-log.

The weekly run builds and validates a list but never publishes it (D62 keeps Friday's list on weekends). Before G282
the MG-1 copy covered morning and evening only, so the weekly BUY list could never be read again. Now a weekly run
writes history/<IST date>_weekly.json.gz - the mode is in the file name, so it never overwrites the same day's morning
or evening copy - in the same window (newest KEEP) and monthly reset as the other two. The copy is a record only: the
workflow step stays after the publish step, never pushes to main, and a failed copy never fails the run."""
import gzip
import json
import re
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from ops import history_log as hl, nodeploy  # noqa: E402

REPO = ENGINE.parent
DAILY = (REPO / ".github" / "workflows" / "daily_run.yml").read_text(encoding="utf-8")


def doc(tag):
    return {"schema_version": "2.1", "data_asof": "2026-12-18", "tag": tag,
            "price_history": {"RELIANCE": [[1, 2]]}, "news": {"items": [{"summary": "n"}]},
            "watchlist": [{"symbol": "RELIANCE", "rank": 1, "components": {"quality": 0.9}}],
            "todays_list": {"buy": [{"symbol": "RELIANCE"}], "signal_close": "2026-12-18"}}


def write(tmp_path, tag):
    p = tmp_path / f"latest_{tag}.json"
    p.write_text(json.dumps(doc(tag)), encoding="utf-8")
    return p


def read_gz(p):
    return json.loads(gzip.decompress(Path(p).read_bytes()).decode("utf-8"))


# ---------------------------------------------------------------- history_log.py
def test_weekly_run_writes_a_dated_copy_whose_name_carries_the_mode(tmp_path):
    info = hl.add(write(tmp_path, "weekly"), tmp_path / "b", "weekly", "2026-12-19")
    assert info["file"] == "history/2026-12-19_weekly.json.gz"
    got = read_gz(tmp_path / "b" / info["file"])
    assert got["tag"] == "weekly" and got["todays_list"]["buy"] == [{"symbol": "RELIANCE"}]
    assert "price_history" not in got and "news" not in got and "components" not in got["watchlist"][0]
    assert hl.privacy_errors(got) == []
    # the same no-deploy markers as the morning / evening copies
    assert (tmp_path / "b" / nodeploy.VERCEL_PATH).read_text() == nodeploy.VERCEL_TEXT
    assert (tmp_path / "b" / "vercel.json").read_text() == nodeploy.VERCEL_TEXT


def test_weekly_copy_never_overwrites_the_same_days_morning_or_evening_copy(tmp_path):
    b = tmp_path / "b"
    for mode in ("morning", "evening", "weekly"):
        hl.add(write(tmp_path, mode), b, mode, "2026-12-19")
    names = sorted(p.name for p in (b / "history").iterdir())
    assert names == ["2026-12-19_evening.json.gz", "2026-12-19_morning.json.gz", "2026-12-19_weekly.json.gz"]
    for mode in ("morning", "evening", "weekly"):
        assert read_gz(b / "history" / f"2026-12-19_{mode}.json.gz")["tag"] == mode


def test_morning_and_evening_names_are_unchanged():
    assert hl.file_name("2026-12-18", "morning") == "2026-12-18_morning.json.gz"
    assert hl.file_name("2026-12-18", "evening") == "2026-12-18_evening.json.gz"
    assert hl.file_name("2026-12-19", "weekly") == "2026-12-19_weekly.json.gz"


@pytest.mark.parametrize("mode", ["intraday", "", "Weekly", "weekly "])
def test_other_modes_are_still_refused(mode):
    with pytest.raises(ValueError):
        hl.file_name("2026-12-19", mode)


def test_window_counts_weekly_copies_and_never_drops_them_as_stray(tmp_path):
    h = tmp_path / "history"
    h.mkdir()
    for n in ("2026-12-18_morning.json.gz", "2026-12-18_evening.json.gz", "2026-12-19_weekly.json.gz",
              "2026-12-21_morning.json.gz", "2026-12-12_weekly.json.gz"):
        (h / n).write_bytes(b"x")
    gone = hl.prune(h, keep=3)
    # oldest first by date; the 12 Dec weekly and the 18 Dec morning go, the 19 Dec weekly stays
    assert set(gone) == {"2026-12-12_weekly.json.gz", "2026-12-18_morning.json.gz"}
    assert sorted(p.name for p in h.iterdir()) == ["2026-12-18_evening.json.gz", "2026-12-19_weekly.json.gz",
                                                   "2026-12-21_morning.json.gz"]


def test_on_one_date_weekly_sorts_after_morning_and_evening():
    names = ["2026-12-19_weekly.json.gz", "2026-12-19_evening.json.gz", "2026-12-19_morning.json.gz"]
    assert sorted(names, key=hl._key) == ["2026-12-19_morning.json.gz", "2026-12-19_evening.json.gz",
                                          "2026-12-19_weekly.json.gz"]


def test_cli_accepts_weekly(tmp_path, capsys):
    rc = hl.main(["add", "--latest", str(write(tmp_path, "weekly")), "--branch-dir", str(tmp_path / "b"),
                  "--mode", "weekly", "--date", "2026-12-19"])
    assert rc == 0 and "history/2026-12-19_weekly.json.gz" in capsys.readouterr().out


# ---------------------------------------------------------------- the workflow step
def _copy_step():
    blk = re.split(r"\n(?=      - (?:name|uses):)", DAILY)
    step = [b for b in blk if b.lstrip().startswith("- name: Push the dated list copy to history-log")]
    assert len(step) == 1
    return step[0]


def test_workflow_copy_step_runs_for_weekly_too():
    s = _copy_step()
    cond = re.search(r"^\s*if: (.+)$", s, re.M).group(1)
    for mode in ("morning", "evening", "weekly"):
        assert f"env.MODE == '{mode}'" in cond
    assert "steps.validate.outcome == 'success'" in cond and cond.startswith("always() &&")


def test_workflow_copy_never_fails_the_run_never_publishes_never_deploys():
    s = _copy_step()
    assert "continue-on-error: true" in s
    assert '|| echo "::warning::history-log copy not pushed' in s
    assert "bash .github/scripts/push_history.sh website/data/latest.json \"$MODE\"" in s
    # a record only: no push to main, no secret, and the step sits after the publish step (D62 decides publishing)
    assert "origin main" not in s and "HEAD:main" not in s and "secrets." not in s
    at = DAILY.index(s)
    assert DAILY.index("- name: Commit latest.json only") < at < DAILY.index("- name: Record the failed step")
    assert "history-log" in nodeploy.NO_DEPLOY_BRANCHES
