"""RB-1 (G286; register D147, D181): README.md 5.2 (until 29 Dec 2026 in PROJECT_MASTER.md) is what Jay follows from his phone after 6 Jan 2027. It must not need
Claude, not say that the newspapers stop, name the steps that the daily health e-mail names, and its paste-ready entries must
pass the engine's own checks. Values in the entries are replaced by placeholders here (TEST PLACEHOLDER, never a real rate)."""
import datetime as dt
import json
import re
import sys
from pathlib import Path

import pytest

import frozen_config as frozen
from test_audit_b_f1_config_rules import costs_rule_errors, holiday_rule_errors

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(ENGINE))
from ops import expiry  # noqa: E402
from universe import ca_overrides  # noqa: E402

DOC = REPO / "README.md"
BOOK = DOC.read_text(encoding="utf-8").split("\n### 5.2 ", 1)[1].split("\n### 5. ", 1)[0]
HS = (REPO / "tools" / "apps_script" / "health_summary.gs").read_text(encoding="utf-8")
LETTERS = "ABCDEFG"


def part(letter):
    m = re.search(rf"^\*\*{letter}\. .*?(?=^\*\*[A-Z]\. |\Z)", BOOK, re.S | re.M)
    assert m, f"part {letter} is missing"
    return m.group(0)


def row(text, name):
    rows = [ln for ln in text.splitlines() if re.match(rf"^\| `{re.escape(name)}`", ln)]
    assert len(rows) == 1, f"{name}: {len(rows)} rows"
    return rows[0]


def test_the_parts_keep_their_letters():
    assert re.findall(r"^\*\*([A-Z])\. ", BOOK, re.M) == list(LETTERS)


def test_nothing_in_it_needs_claude():
    for ln in BOOK.splitlines():
        if "Claude" in ln:
            assert re.search(r"[Ww]ithout Claude", ln), ln
    assert not re.search(r"CLAUDE_FREE|09:30 (?:reader|task)|usage limit|Scheduled tasks", BOOK)


def test_it_never_says_that_the_newspapers_stop():
    assert not re.search(r"(?i)MISSING[^.|\n]{0,80}newspaper|newspaper[^.|\n]{0,80}(?:MISSING|dormant)|stop uploading", BOOK)
    a = part("A")
    assert "Gemini reader" in a and "07:30" in a and "upload" in a and "before 08:00" in a


def test_every_job_with_a_clock_is_in_part_a():
    a = part("A")
    for f in sorted((REPO / ".github" / "workflows").glob("*.yml")):
        t = f.read_text(encoding="utf-8")
        name = re.search(r"^name: *(\S+)", t, re.M).group(1)
        if re.search(r"^ +- cron:", t, re.M):
            assert f"`{name}`" in a, name
    assert "`gemini-import`" in a and "Vercel" in a and "HS-1" in a


def test_part_a_has_the_timers_real_times():
    a = part("A")
    timer = (REPO / ".github" / "scripts" / "outside_timer.gs").read_text(encoding="utf-8")
    for h, m in re.findall(r"\.atHour\((\d+)\)\.nearMinute\((\d+)\)", timer):
        assert f"{int(h):02d}:{int(m):02d}" in a, f"{h}:{m}"
    t = json.loads((REPO / "website" / "data" / "day_times.json").read_text(encoding="utf-8"))
    for k in ("reader_start", "reminder", "first_facts", "backup", "reader_alert", "watch", "health_check", "health_mail"):
        assert t["sets"]["early"][k] in a, k                              # D215: the runbook names the times in force
    assert t["active"] == "early" and '"active": "old"' in a


def test_a_bad_reader_morning_has_the_steps_in_order():
    b = part("B")
    at = [b.index(x) for x in ("restartToday", "BOTH models", "reader_prompt_manual.md", "aistudio.google.com", "hand_ET_24-12-2026.txt", "sendHandAnswer")]
    assert at == sorted(at), at
    for x in ("gemini-helium", "gemini-4-hydrogen", "thinking level", "REFUSED", "SUSPECTED", "13:30"):
        assert x in b, x
    reader = (REPO / "tools" / "apps_script" / "gemini_reader.gs").read_text(encoding="utf-8")
    for fn in ("restartToday", "sendHandAnswer", "checkSetup"):
        assert re.search(rf"^function {fn}\(", reader, re.M), fn


def test_what_jay_asked_for_is_there():
    c, g = part("C"), part("G")
    for x in ("check for a split or bonus", "14 days and 3 days", "March, June, September and December", "nse_holidays.json", "nothing to press"):
        assert x in c, x
    assert "60 days" in part("D") and "Enable workflow" in part("D")
    assert "Antigravity" in g and "Gemini key" in g and "3 separate" in g and "AI Studio" in g


def test_every_hand_kept_number_is_in_part_c():
    c = part("C")
    for r in expiry.report(dt.date(2026, 12, 11), config=frozen.FROZEN):
        if r["family"] in ("holiday_list", "benchmarks", "quality_lists"):
            continue
        assert f"`{r['key']}`" in c, r["key"]


def test_g296_the_tbill_row_says_where_the_number_is_and_which_dates_to_write():
    """Job 5 (D183): the step by hand is the only way the yield is renewed, so it must be complete."""
    ln = next(x for x in part("C").splitlines() if "`tbill_91d_cutoff_yield`" in x)
    for x in ("Treasury Bills: Full Auction Result", "91-day column", "START_DATE", "END_DATE", "91 days later"):
        assert x in ln, x


def test_part_f_has_every_check_of_the_health_mail_and_the_same_step():
    f = part("F")
    words = HS.split("var HS_WORDS = {")[1].split("\n};")[0]
    checks = re.findall(r"^  (\w+): \[(.*?)\](?:,)?$", words, re.M | re.S)
    assert len(checks) >= 14
    for name, body in checks:
        r = row(f, name)
        step = re.findall(r"'((?:[^'\\]|\\.)*)'", body)[-1]
        for word in re.findall(r"\b(?:market-data|daily-run|health-check|mode evening|mode morning|mode weekly|slot daily|Re-run failed jobs|Re-run all jobs|restartToday|part C|nseindia\.com|15:30)", step):
            assert word in r, f"{name}: the e-mail says '{word}', part F does not"
    assert "part F: each check, part C: dated numbers" in HS


def test_a_phone_can_find_everything_by_its_link():
    for url in ("https://script.google.com", "https://github.com/classroomsolar/financial_calculator/actions", "https://aistudio.google.com"):
        assert url in BOOK, url
    assert not re.search(r"\b(?:PT|PST|UTC|GMT)\b", BOOK)


# ---------------------------------------------------------------- the paste-ready entries pass the engine's own checks
PLACE = {"NEW_RATE": "0.0123", "START_DATE": "2099-01-01", "END_DATE": "2099-03-31", "LINK": "https://example.invalid/test", "SYMBOL": "SYNTEST",
         "OLD_BY_NEW": "0.5", "JUMP_DATE": "2099-01-02", "TODAY": "2099-01-05", "WHAT_YOU_SAW": "TEST PLACEHOLDER", "YEAR": "2099", "HOLIDAY_DATE": "2099-01-26", "NAME": "TEST PLACEHOLDER"}


def entries():
    out = []
    for b in re.findall(r"^```json\n(.*?)\n```$", part("C"), re.S | re.M):
        for k in sorted(PLACE, key=len, reverse=True):
            b = b.replace(k, PLACE[k])
        out.append(json.loads(b))
    return out


def test_the_rate_entry_passes_the_rules():
    e = next(x for x in entries() if "effective_from" in x)
    costs = frozen.costs()
    costs["other_instruments"]["ppf_rate"].append(e)
    assert costs_rule_errors(costs) == []


def test_the_two_answers_to_a_price_jump_pass_the_rules(tmp_path):
    split = next(x for x in entries() if x.get("event") == "EQUITY_FACTOR")
    assert ca_overrides.check_row(split) is None
    real = next(x for x in entries() if x.get("flag") == "UNEXPLAINED_MOVE")
    p = tmp_path / "series_review.json"
    p.write_text(json.dumps({"rows": [real]}), encoding="utf-8")
    assert ca_overrides.cleared_moves(p) == {("SYNTEST", "2099-01-02")}


def test_the_holiday_entries_pass_the_rules():
    circ = next(x for x in entries() if "source_title" in x)
    day = next(x for x in entries() if set(x) == {"date", "description"})
    circ["source_url"] = "https://nsearchives.nseindia.com/content/circulars/TEST.pdf"
    h = json.loads((frozen.FROZEN / "nse_holidays.json").read_text(encoding="utf-8"))
    h.setdefault("amendments", []).append(circ)
    h["years"]["2099"], h["valid_until"]["2099"] = [day], "2099-12-31"
    assert holiday_rule_errors(h) == []


@pytest.mark.parametrize("name", ["reader_prompt_manual.md", "gemini_reader.gs", "health_summary.gs"])
def test_the_files_it_names_exist(name):
    assert (REPO / "tools" / "apps_script" / name).is_file()


# ---------------------------------------------------------------- D147: the one extra .md file
def test_only_the_allowed_md_files_are_in_the_repo():
    import subprocess
    r = subprocess.run(["git", "ls-files", "*.md"], cwd=REPO, capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        pytest.skip("not a git checkout")
    names = set(r.stdout.split())
    rule = (REPO / "CLAUDE.md").read_text(encoding="utf-8").split("\n10. Documentation:")[1].split("\n11. ")[0]
    assert "tools/apps_script/reader_prompt_manual.md" in rule
    assert names <= {"README.md", "CLAUDE.md", "PROJECT_MASTER.md", "RESEARCH_UPGRADE_SPEC.md", "tools/apps_script/reader_prompt_manual.md",
                     "plan/Decision_Register.md", "plan/Plan.md", "plan/Development_Report.md", "plan/Audit_report.md", "plan/Gaps_list.md",
                     "plan/Development_SoFar.md", "plan/Future_development.md"}, names
