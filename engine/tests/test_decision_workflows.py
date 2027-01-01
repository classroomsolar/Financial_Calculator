"""Step 3 stage 5: the GitHub workflows run the decision engine (morning, evening, Saturday weekly)."""
from pathlib import Path

WF = Path(__file__).resolve().parents[2] / ".github" / "workflows"
DAILY = (WF / "daily_run.yml").read_text()
PUBLISH = (WF.parent / "scripts" / "publish_main.sh").read_text()      # audit 1 (P3-2); run for real in test_audit_1_part_03.py
CI = (WF / "ci.yml").read_text()


def test_schedules_in_utc_with_ist_comments():
    """W2 (Jay, 9 Dec 2026): evening by workflow_run on market-data, morning by the reader's dispatch plus the
    backup cron, Saturday weekly. The old 07:30 morning and 23:30 evening crons are gone."""
    # batch O (D41): GitHub's crons are the fallback after the outside timer's backup / Saturday 09:05
    assert '- cron: "25 3 * * 1-5"     # 08:55 IST Mon-Fri  -> morning' in DAILY
    assert '- cron: "57 3 * * 6"       # 09:27 IST Saturday -> weekly' in DAILY
    assert '"0 2 * * 1-5"' not in DAILY.split("name: daily-run")[1]
    assert '"0 18 * * 1-5"' not in DAILY.split("name: daily-run")[1]


def test_mode_comes_from_the_trigger_not_the_clock():
    """GitHub may deliver a scheduled run hours late (run 47998882691: the "0 18 * * 1-5" evening slot of Mon
    7 Dec arrived at 06:02 UTC Tue 8 Dec). The mode must follow the trigger (event, cron slot, dispatch input),
    never the wall-clock time, and run_daily gets --mode explicitly (its clock default, pipeline.default_mode,
    would call a morning run after 13:00 IST evening). The resolution is engine/ops/schedule_guard.resolve_mode
    (unit tests: test_schedule_guard.py)."""
    gate = DAILY.split("  gate:")[1].split("\n  on-failure:")[0].split("\n  run:")[0]
    assert 'python engine/ops/schedule_guard.py daily-gate --event "$EVENT" --schedule "$SCHED" --input-mode "$INPUT_MODE"' in gate
    assert "SCHED: ${{ github.event.schedule }}" in gate and "INPUT_MODE: ${{ inputs.mode }}" in gate
    assert "date " not in gate and "TZ=" not in gate
    assert "MODE: ${{ needs.gate.outputs.mode }}" in DAILY
    assert 'python engine/run_daily.py --mode "$MODE" $PERSIST' in DAILY

def test_no_secrets_and_only_latest_json_and_data_branches_written():
    assert "secrets." not in DAILY and "secrets." not in CI
    assert "bash .github/scripts/publish_main.sh" in DAILY and "git add -A" in DAILY.split("Push paper ledger")[1]
    # audit 9 Dec 2026, OPS-20: read-only by default; the gate job reads, only the run job writes
    assert "\npermissions:\n  contents: read\n" in DAILY
    assert "    permissions:\n      contents: read\n      actions: read" in DAILY.split("\n  gate:\n")[1].split("\n  run:\n")[0]
    assert "    permissions:\n      contents: write" in DAILY.split("\n  run:\n")[1]
    # Jay, 9 Dec 2026: the EVENING run records the paper ledger's buys/sells/trims, the morning run only red-flag
    # exits, the weekly job its rank/weekly side files: every mode persists and pushes branch paper-ledger
    # (which orders each mode records is engine/decision/pipeline.py orders_to_record, tested in test_step4a_pipeline)
    assert 'PERSIST: "--persist"' in DAILY and 'PERSIST: ""' not in DAILY and 'PERSIST=""' not in DAILY
    assert "- name: Push paper ledger (evening, morning, weekly)" in DAILY
    assert "if: env.MODE != 'evening'" not in DAILY


def test_validator_requires_2_1_before_any_commit():
    assert DAILY.index("validate_latest_json.py --require 2.1") < DAILY.index("bash .github/scripts/publish_main.sh")
    assert "validate_latest_json.py --require 2.1 --strict-size /tmp/live_latest.json" in CI
    assert "--persist" not in CI                                                 # a live check never writes the ledger


def test_data_branches_are_read_with_the_workflow_token():
    for b in ("market-data news-facts filings-facts paper-ledger",):   # W6: filings-facts added
        assert b in DAILY
    assert "news-facts" in CI and "market-data" in CI and "PUSH-DISABLED-live-check" in CI


def test_price_history_committed_with_latest_json():
    """SW-2 (G082 part 2): price_history.json is written next to latest.json by run_daily; the commit step adds it
    together with latest.json, after the publish gates, and nothing else from website/data."""
    blk = DAILY[DAILY.index("- name: Commit latest.json only"):].split("\n      - name:")[0]
    assert 'FILES="website/data/latest.json website/data/latest_part2.json website/data/price_history.json"' in blk and "$FILES website/data/own_money.json" in blk
    assert blk.index("publish-check") < blk.index("bash .github/scripts/publish_main.sh")
    assert "website/data/*" not in blk and "git add -A" not in blk + PUBLISH


def test_a_removed_price_history_is_removed_on_main_too():
    """AR-W18 (Check 2): run_daily deletes price_history.json when it cannot write a fresh one; the commit step must
    then take it off main too (publish_main.sh), else a tracked file of an older data date stays on main beside the
    new latest.json."""
    blk = DAILY[DAILY.index("- name: Commit latest.json only"):].split("\n      - name:")[0]
    assert blk.index("publish-check") < blk.index("website/data/price_history.json")
    assert 'rm -q --ignore-unmatch -- "$f"' in PUBLISH
