"""Step 3 stage 5: the GitHub workflows run the decision engine (morning, evening, Saturday weekly)."""
from pathlib import Path

WF = Path(__file__).resolve().parents[2] / ".github" / "workflows"
DAILY = (WF / "daily_run.yml").read_text()
CI = (WF / "ci.yml").read_text()


def test_three_schedules_in_utc_with_ist_comments():
    assert '- cron: "0 2 * * 1-5"      # 07:30 IST Mon-Fri  -> morning' in DAILY
    assert '- cron: "0 18 * * 1-5"     # 23:30 IST Mon-Fri  -> evening' in DAILY
    assert '- cron: "30 3 * * 6"       # 09:00 IST Saturday -> weekly' in DAILY
    for sched, mode in (('"0 2 * * 1-5")  MODE=morning', "morning"), ('"0 18 * * 1-5") MODE=evening', "evening"),
                        ('"30 3 * * 6")   MODE=weekly', "weekly")):
        assert sched in DAILY, mode



def test_mode_comes_from_the_cron_slot_not_the_clock():
    """GitHub may deliver a scheduled run hours late (run 47998882691: the "0 18 * * 1-5" evening slot of Mon
    7 Dec arrived at 06:02 UTC Tue 8 Dec). The mode must follow the slot that fired (github.event.schedule),
    never the wall-clock time, so a late 07:30 slot is still a morning run, and run_daily gets --mode
    explicitly (its clock default, pipeline.default_mode, would call a morning run after 13:00 IST evening)."""
    mode_step = DAILY.split("- name: Mode")[1].split("- name:")[0]
    assert 'case "${{ github.event.schedule }}" in' in mode_step
    assert "date" not in mode_step and "TZ=" not in mode_step
    assert 'python engine/run_daily.py --mode "$MODE" $PERSIST' in DAILY

def test_no_secrets_and_only_latest_json_and_data_branches_written():
    assert "secrets." not in DAILY and "secrets." not in CI
    assert "git add website/data/latest.json" in DAILY and "git add -A" in DAILY.split("Push paper ledger")[1]
    assert "permissions:\n  contents: write" in DAILY
    # Sir, 9 Dec 2026: the EVENING run records the paper ledger's buys/sells/trims, the morning run only red-flag
    # exits, the weekly job its rank/weekly side files: every mode persists and pushes branch paper-ledger
    # (which orders each mode records is engine/decision/pipeline.py orders_to_record, tested in test_step4a_pipeline)
    assert 'PERSIST="--persist"' in DAILY and 'PERSIST=""' not in DAILY
    assert "- name: Push paper ledger (evening, morning, weekly)" in DAILY
    assert "if: env.MODE != 'evening'" not in DAILY


def test_validator_requires_2_1_before_any_commit():
    assert DAILY.index("validate_latest_json.py --require 2.1") < DAILY.index("git add website/data/latest.json")
    assert "validate_latest_json.py --require 2.1 /tmp/live_latest.json" in CI
    assert "--persist" not in CI                                                 # a live check never writes the ledger


def test_data_branches_are_read_with_the_workflow_token():
    for b in ("market-data news-facts paper-ledger",):
        assert b in DAILY
    assert "news-facts" in CI and "market-data" in CI and "PUSH-DISABLED-live-check" in CI
