"""Step 3 stage 5: the GitHub workflows run the decision engine at 07:30 / 23:30 IST and Saturday."""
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


def test_no_secrets_and_only_latest_json_and_data_branches_written():
    assert "secrets." not in DAILY and "secrets." not in CI
    assert "git add website/data/latest.json" in DAILY and "git add -A" in DAILY.split("Push paper ledger")[1]
    assert "permissions:\n  contents: write" in DAILY
    assert 'PERSIST=""; [ "$MODE" = evening ] || PERSIST="--persist"' in DAILY     # evening persists nothing
    assert "if: env.MODE != 'evening'" in DAILY


def test_validator_requires_2_1_before_any_commit():
    assert DAILY.index("validate_latest_json.py --require 2.1") < DAILY.index("git add website/data/latest.json")
    assert "validate_latest_json.py --require 2.1 /tmp/live_latest.json" in CI
    assert "--persist" not in CI                                                 # a live check never writes the ledger


def test_data_branches_are_read_with_the_workflow_token():
    for b in ("market-data news-facts paper-ledger",):
        assert b in DAILY
    assert "news-facts" in CI and "market-data" in CI and "PUSH-DISABLED-live-check" in CI
