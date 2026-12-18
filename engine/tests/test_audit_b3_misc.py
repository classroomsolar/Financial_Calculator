"""Audit batch 3 (9 Dec 2026), smaller findings: CODE-11 / DATA-15 (next year's NSE holiday list missing -> a loud
note, never a guessed date), CODE-15 (tax constants say when they expire), CODE-18 (wording, fy_tax date, temp
folder, coverage_check), DATA-06 (universe status), DATA-09 (verify runs have their own concurrency group).
SYNTHETIC data only where the engine runs."""
import datetime as dt
import json
import re
import sys
import tempfile
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from decision_helpers import COSTS, HOLIDAYS, IST, NOW, env, run  # noqa: E402

import loaders as bl  # noqa: E402  (OH-3: the texts moved from build_latest)
import costs_tax  # noqa: E402
import validate_latest_json as vlj  # noqa: E402
from decision import calendar as cal  # noqa: E402
from decision import latest21, prices  # noqa: E402
from universe import backfill, constituents  # noqa: E402

REPO = ENGINE.parent
MD = (REPO / ".github" / "workflows" / "market_data.yml").read_text(encoding="utf-8")
APP = (REPO / "website" / "assets" / "app.js").read_text(encoding="utf-8")
GLOSSARY = json.loads((REPO / "website" / "data" / "glossary.json").read_text(encoding="utf-8"))["terms"]
CONTRACT = json.loads((REPO / "website" / "data" / "contract_latest_2_1.json").read_text(encoding="utf-8"))


def valid(res):
    errs = vlj.validate(res["doc"], require_version="2.1")
    assert not errs, errs[:10]
    return res["doc"]


# ---------------------------------------------------------------- CODE-11 / DATA-15: the holiday list
def test_committed_holiday_file_still_lists_2026_only_no_date_was_invented():
    # AUD-B-01: the FROZEN copy (11 Dec 2026) is the 2026 list only; the LIVE file may gain the 2027 list from NSE's
    # own circular (runbook 5.2 C) - its rules (circular cited, weekdays of their own year) are in
    # test_audit_b_f1_config_rules.py
    import frozen_config
    doc = frozen_config.doc("nse_holidays.json")
    assert sorted(doc["years"]) == ["2026"] and doc["status"] == "VERIFIED"       # batch 3 added NO 2027 date
    assert HOLIDAYS["years"] == {2026}


@pytest.mark.parametrize("day,code", [
    ("2026-11-15", None),                                   # 46 days before 31 Dec: not yet
    ("2026-11-16", "HOLIDAY_LIST_MISSING_2027"),            # 45 days before: the reminder starts
    ("2026-12-09", "HOLIDAY_LIST_MISSING_2027"),
    ("2026-12-31", "HOLIDAY_LIST_MISSING_2027"),
    ("2027-01-01", "HOLIDAY_LIST_MISSING_2027"),            # inside the year without a list
    ("2027-01-26", "HOLIDAY_LIST_MISSING_2027"),
    ("2028-03-01", "HOLIDAY_LIST_MISSING_2028"),
    ("2026-06-01", None),
])
def test_holiday_list_note_starts_45_days_before_the_year_ends(day, code):
    n = cal.holiday_list_note(day, HOLIDAYS)
    assert (n["code"] if n else None) == code
    if n:
        assert n["year"] == int(code[-4:]) and str(n["year"]) in n["text"] and len(n["text"]) <= 300
        assert "engine/config/nse_holidays.json" in n["text"] and "NSE's own circular" in n["text"]


def test_holiday_list_note_goes_away_when_the_list_is_there_and_never_guesses():
    with_2027 = {**HOLIDAYS, "years": {2026, 2027}}
    assert cal.holiday_list_note("2026-12-09", with_2027) is None
    assert cal.holiday_list_note("2027-06-01", with_2027) is None
    assert cal.holiday_list_note("2027-12-01", with_2027)["code"] == "HOLIDAY_LIST_MISSING_2028"
    for unusable in (None, {}, {"status": "disabled", "years": set()}, {"status": "failed", "years": {2026}}):
        assert cal.holiday_list_note("2026-12-09", unusable) is None                  # those have their own status
    # the engine still treats an unlisted year as weekdays only (documented), it does not make dates up
    assert cal.is_session("2027-01-26", HOLIDAYS) is True
    assert not any(d.year != 2026 for d in HOLIDAYS["dates"])


def test_engine_publishes_the_note_in_three_places(tmp_path):
    res = run(env(tmp_path))                                 # NOW = 7 Dec 2026: 24 days before the year ends
    doc = valid(res)
    notes = doc["freshness"]["notes"]
    assert [n["code"] for n in notes] == ["HOLIDAY_LIST_MISSING_2027"] and set(notes[0]) == {"code", "text"}
    hol = doc["pipeline_status"]["sources"]["nse_holiday_calendar"]
    assert hol["status"] == "stale" and hol["reason"] == "HOLIDAY_LIST_MISSING_2027" and hol["listed_years"] == [2026]
    assert hol["error"] == notes[0]["text"]
    assert any(n.startswith("HOLIDAY_LIST_MISSING_2027: ") for n in res["notes"])     # the run log (NOTE line)
    # a note blocks nothing
    assert "HOLIDAY_LIST_MISSING_2027" not in doc["freshness"]["no_new_buys_reasons"]
    assert doc["freshness"]["is_stale"] is False and any(a["action"] == "BUY" for a in doc["actions"])


def test_no_note_in_the_middle_of_a_listed_year(tmp_path):
    now = dt.datetime(2026, 6, 8, 7, 30, tzinfo=IST)
    doc = valid(run(env(tmp_path, now=now, asof=dt.date(2026, 6, 5)), now=now))
    assert doc["freshness"]["notes"] == []
    assert doc["pipeline_status"]["sources"]["nse_holiday_calendar"] == {"status": "ok", "error": None}


def test_validator_ties_the_note_to_the_calendar_reason(tmp_path):
    doc = run(env(tmp_path))["doc"]
    bad = json.loads(json.dumps(doc))
    bad["freshness"]["notes"] = []
    assert any("is not in freshness.notes" in e for e in vlj.validate(bad, "2.1"))
    bad = json.loads(json.dumps(doc))
    del bad["pipeline_status"]["sources"]["nse_holiday_calendar"]["reason"]
    assert any("without the same reason" in e for e in vlj.validate(bad, "2.1"))
    bad = json.loads(json.dumps(doc))
    bad["freshness"]["notes"] *= 2
    assert any("appears more than once" in e for e in vlj.validate(bad, "2.1"))
    bad = json.loads(json.dumps(doc))
    bad["freshness"]["notes"][0]["code"] = "lower case"
    assert any("freshness" in e and "contract" in e for e in vlj.validate(bad, "2.1"))
    old = json.loads(json.dumps(doc))                         # a file written before batch 3 stays valid
    del old["freshness"]["notes"]
    del old["pipeline_status"]["sources"]["nse_holiday_calendar"]["reason"]
    assert vlj.validate(old, "2.1") == []


def test_website_shows_the_note_and_explains_it():
    assert "'HOLIDAY_LIST_MISSING_': 'code_holiday_list_missing'" in APP
    assert "fr.v.notes" in APP and "tm(codeTerm(n.code) || 'engine_note')" in APP and "Note from the engine" in APP
    for k in ("engine_note", "code_holiday_list_missing"):
        t = GLOSSARY[k]
        assert t["plain"] and t["definition"] and t["example"].startswith("Illustration") and t["why"]
    assert "never guesses a holiday" in GLOSSARY["code_holiday_list_missing"]["definition"]
    notes = CONTRACT["properties"]["freshness"]["properties"]["notes"]
    assert "HOLIDAY_LIST_MISSING_<year>" in notes["description"] and notes["items"]["required"] == ["code", "text"]
    assert "notes" not in CONTRACT["properties"]["freshness"]["required"]             # additive


# ---------------------------------------------------------------- CODE-15: tax constants that expire
def test_ppf_rate_is_published_with_its_end_date_and_expired_flag():
    entry = COSTS["other_instruments"]["ppf_rate"][-1]
    assert entry["valid_until"] == "2026-12-31"                                       # the committed, sourced entry
    before = latest21.tax_constants_for("2026-12-09", COSTS)["values"]["ppf_rate"]
    assert before["valid_until"] == "2026-12-31" and before["expired"] is False and before["value"] == entry["value"]
    after = latest21.tax_constants_for("2027-01-05", COSTS)["values"]["ppf_rate"]     # the audit's date
    assert after["expired"] is True and after["valid_until"] == "2026-12-31" and after["value"] == entry["value"]
    assert costs_tax.rate_on(COSTS["other_instruments"]["ppf_rate"], "2027-01-05")[1]["expired"] is True
    last_day = latest21.tax_constants_for("2026-12-31", COSTS)["values"]["ppf_rate"]
    assert last_day["expired"] is False
    # batch O (O.4): every entry in force now has an end date (valid_until or review_by) and an expired flag; on
    # 2027-01-05 only the PPF rate has run out (FY rates end 31 Mar 2027, fee reviews 6 Dec 2027)
    vals = latest21.tax_constants_for("2027-01-05", COSTS)["values"]
    assert all((("valid_until" in v) or ("review_by" in v)) == ("expired" in v) for v in vals.values())
    assert vals["stcg_rate"]["valid_until"] == "2027-03-31"
    assert [k for k, v in vals.items() if v.get("expired")] == ["ppf_rate"]


def test_validator_refuses_an_expired_rate_that_looks_current(tmp_path):
    doc = run(env(tmp_path))["doc"]
    assert vlj.validate(doc, "2.1") == []
    bad = json.loads(json.dumps(doc))
    bad["tax_constants"]["values"]["ppf_rate"]["expired"] = True                      # resolved 2026-12-04: not expired
    assert any("ppf_rate: expired is True" in e for e in vlj.validate(bad, "2.1"))
    bad = json.loads(json.dumps(doc))
    bad["tax_constants"]["resolved_for"] = "2027-01-05"                               # now it must say expired
    assert any("ppf_rate: expired is False" in e for e in vlj.validate(bad, "2.1"))
    bad = json.loads(json.dumps(doc))
    del bad["tax_constants"]["values"]["ppf_rate"]["expired"]
    assert any("must come together" in e for e in vlj.validate(bad, "2.1"))
    old = json.loads(json.dumps(doc))                                                 # a pre-batch-3 file stays valid
    del old["tax_constants"]["values"]["ppf_rate"]["expired"], old["tax_constants"]["values"]["ppf_rate"]["valid_until"]
    assert vlj.validate(old, "2.1") == []
    props = CONTRACT["properties"]["tax_constants"]["properties"]["values"]["properties"]["ppf_rate"]["properties"]
    assert props["expired"]["type"] == "boolean" and "valid_until" in props


# ---------------------------------------------------------------- CODE-18: hygiene
def test_published_texts_no_longer_name_the_retired_digest():
    assert "07:45" not in bl.BLOCKED_FROM_CI and "09:30 reader task's filings step" in bl.BLOCKED_FROM_CI
    for rel in ("loaders.py", "decision/redfeed.py", "news/filings_mode.py", "redflags/filings.py", "redflags/rules.py"):
        src = (ENGINE / rel).read_text(encoding="utf-8")
        for old in ("07:45 digest", "the 07:30 run", "Claude 10:30 digest", "via the 10:30 digest"):
            assert old not in src, (rel, old)
    from redflags import filings
    assert filings.MODE == "claude_digest" and filings.BRANCH == "filings-facts"       # the keys are unchanged


def test_engine_status_carries_the_new_wording(tmp_path):
    doc = valid(run(env(tmp_path)))
    src = doc["pipeline_status"]["sources"]
    assert src["nse_filings_rss"]["error"] == bl.BLOCKED_FROM_CI
    assert src["red_flags_nse_filings_facts"]["source"] == "branch filings-facts (09:30 reader task, filings step)"


def test_fy_tax_uses_the_sale_date_not_todays_date_for_the_surcharge_cap(monkeypatch):
    lots = [{"buy_date": "2025-06-01", "sell_date": "2025-12-01", "gain_inr": 100000}]
    base = costs_tax.fy_tax(lots, surcharge_rate=0.25, constants=COSTS)

    class Frozen(dt.date):
        @classmethod
        def today(cls):
            raise AssertionError("fy_tax must not read today's date when there is a sale")
    monkeypatch.setattr(costs_tax.dt, "date", Frozen)
    again = costs_tax.fy_tax(lots, surcharge_rate=0.25, constants=COSTS)
    assert again["tax_inr"] == base["tax_inr"]
    assert costs_tax.fy_tax(lots, surcharge_rate=0.25, constants=COSTS, on="2025-12-01")["tax_inr"] == base["tax_inr"]
    # a cap that changes later must not change a past year's tax: the cap in force on the sale date is used
    k = json.loads(json.dumps(COSTS))
    caps = k["capital_gains_listed_equity_and_equity_mf"]["surcharge_cap_on_these_gains"]
    caps.append({**caps[-1], "value": 0.0, "effective_from": "2026-06-01", "status": "ASSUMPTION",
                 "source": "SYNTHETIC test entry"})
    assert costs_tax.fy_tax(lots, surcharge_rate=0.25, constants=k)["tax_inr"] == base["tax_inr"]


def test_pipeline_leaves_no_temp_folder_behind(tmp_path, monkeypatch):
    made = tmp_path / "tmp"
    made.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(made))
    valid(run(env(tmp_path / "env")))
    assert list(made.iterdir()) == []                         # before: one mkdtemp folder with red_flags.json per run


def test_verify_writes_coverage_check_and_the_no_bar_block(tmp_path):
    """CODE-18: the stored coverage_report.json of 9 Dec 2026 has no coverage_check because the last market_data
    run (48194235795, commit 9305f83) started before the W3a code that writes it (21d45f1) was merged. The current
    code writes it; this pins that."""
    from test_universe_store import F, SyntheticMcp
    backfill.run(tmp_path, ["X", "Y"], F(SyntheticMcp()), log=lambda *_: None)
    backfill.verify(tmp_path, ["X", "Y"], None)
    rep = json.loads((tmp_path / "coverage_report.json").read_text())
    assert set(rep["coverage_check"]) == {"rule", "cause_text", "red", "s4_excluded", "rows"}
    assert rep["no_bar_for_target"]["symbols"] == []


# ---------------------------------------------------------------- DATA-06: universe status
HEADER = "Company Name,Industry,Symbol,Series,ISIN Code\n"


def raw_list(symbols):
    return HEADER + "".join(f"Synthetic Co {i},Capital Goods,{s},EQ,INE{i:06d}01{i % 10}\n"      # 12 characters
                            for i, s in enumerate(symbols, start=1))


def contract_list(symbols):
    return "symbol,company_name,isin\n" + "".join(f"{s},Synthetic Co,INE000000000\n" for s in symbols)


SYMS = [f"SYN{i:03d}" for i in range(1, 501)]


def test_universe_status_ok_changed_stale(tmp_path):
    committed = tmp_path / "nifty500.csv"
    committed.write_text(contract_list(SYMS))
    fresh = tmp_path / "ind_nifty500list.csv"
    fresh.write_text(raw_list(SYMS))
    now = dt.datetime(2026, 12, 9, 19, 5, tzinfo=IST)
    ok = constituents.universe_status(committed, fresh, None, now)
    assert ok["status"] == "ok" and ok["committed_symbols"] == ok["fresh_symbols"] == 500
    assert ok["last_ok_fetch_ist"] == "2026-12-09T19:05:00+05:30" and ok["added"] == ok["removed"] == []
    fresh.write_text(raw_list(SYMS[:-2] + ["NEWONE", "NEWTWO", "NEWTHREE"]))
    ch = constituents.universe_status(committed, fresh, ok, now + dt.timedelta(days=1))
    assert ch["status"] == "changed" and ch["detail"].startswith("+3 -2:")
    assert ch["added"] == ["NEWONE", "NEWTHREE", "NEWTWO"] and ch["removed"] == ["SYN499", "SYN500"]
    assert (ch["added_count"], ch["removed_count"]) == (3, 2)
    later = now + dt.timedelta(days=5)
    st = constituents.universe_status(committed, tmp_path / "not_fetched.csv", ch, later)
    assert st["status"] == "stale" and "2026-12-10T19:05:00+05:30" in st["detail"]       # the last fetch date is kept
    assert st["last_ok_fetch_ist"] == ch["last_ok_fetch_ist"] and st["checked_at_ist"].startswith("2026-12-14")
    fresh.write_bytes(b"<html>blocked</html>")
    bad = constituents.universe_status(committed, fresh, ch, later)
    assert bad["status"] == "stale" and "not usable" in bad["detail"]
    fresh.write_text(raw_list(SYMS[:50]))                                                 # a cut-off download
    assert constituents.universe_status(committed, fresh, ch, later)["status"] == "stale"
    never = constituents.universe_status(committed, None, None, later)
    assert never["status"] == "stale" and "never recorded" in never["detail"]


def test_universe_status_on_the_real_committed_file_matches_itself():
    """The committed contract file against its own symbols (no network): the reader of both formats agrees."""
    committed = ENGINE / "config" / "universe" / "nifty500.csv"
    syms = constituents._symbols_of(committed)
    assert len(syms) == 500 and syms == backfill.read_universe_symbols(committed)


def test_universe_status_cli_writes_the_manifest_and_never_fails_the_job(tmp_path, capsys):
    committed = tmp_path / "nifty500.csv"
    committed.write_text(contract_list(SYMS))
    fresh = tmp_path / "fresh.csv"
    fresh.write_text(raw_list(SYMS[1:] + ["ADDED"]))
    man = tmp_path / "manifest.json"
    man.write_text(json.dumps({"schema": 1, "symbols": {}, "target_session": "2026-12-09"}))
    args = ["universe-status", "--committed", str(committed), "--fresh", str(fresh), "--manifest", str(man)]
    assert constituents.main(args) == 0
    out = capsys.readouterr().out
    assert out.startswith("UNIVERSE changed: +1 -1:") and "added ADDED" in out and "removed SYN001" in out
    m = json.loads(man.read_text())
    assert m["universe"]["status"] == "changed" and m["target_session"] == "2026-12-09" and m["symbols"] == {}
    assert constituents.main(["universe-status", "--committed", str(committed), "--manifest", str(man)]) == 0
    assert json.loads(man.read_text())["universe"]["status"] == "stale"
    # a store without a manifest is left alone
    assert constituents.main(["universe-status", "--committed", str(committed), "--manifest", str(tmp_path / "x.json")]) == 0
    assert not (tmp_path / "x.json").exists()


def test_backfill_run_keeps_the_universe_block_in_the_manifest(tmp_path):
    from test_universe_store import F, SyntheticMcp, manifest
    backfill.run(tmp_path, ["X"], F(SyntheticMcp()), log=lambda *_: None)
    m = manifest(tmp_path)
    m["universe"] = {"status": "ok", "detail": "kept"}
    (tmp_path / "manifest.json").write_text(json.dumps(m))
    backfill.run(tmp_path, ["X"], F(SyntheticMcp()), log=lambda *_: None)
    assert manifest(tmp_path)["universe"] == {"status": "ok", "detail": "kept"}


@pytest.mark.parametrize("block,status,has", [
    (None, "disabled", "has not written a universe status yet"),
    ({"status": "ok", "last_ok_fetch_ist": "2026-12-09T19:05:00+05:30", "committed_symbols": 500, "fresh_symbols": 500}, "ok", None),
    ({"status": "changed", "detail": "+1 -1: differs", "added": ["NEWONE"], "removed": ["OLDONE"], "added_count": 1,
      "removed_count": 1, "last_ok_fetch_ist": "2026-12-09T19:05:00+05:30"}, "stale", "UNIVERSE_CHANGED: +1 -1: differs; added NEWONE; removed OLDONE"),
    ({"status": "stale", "detail": "no fresh niftyindices list this run; last successful fetch 2026-12-01T19:00:00+05:30",
      "last_ok_fetch_ist": "2026-12-01T19:00:00+05:30"}, "stale", "UNIVERSE_STALE: no fresh"),
    ({"status": "weird"}, "disabled", None), ("text", "disabled", None),
])
def test_engine_status_entry_for_the_universe(block, status, has):
    e = prices.universe_status_entry(block)
    assert e["status"] == status
    if has:
        assert has in e["error"]
    if status == "ok":
        assert e["error"] is None and e["asof"] == "2026-12-09"


def test_changed_universe_is_a_warning_never_a_block(tmp_path):
    e = env(tmp_path)
    base = valid(run(e))
    assert base["pipeline_status"]["sources"]["universe_list"]["status"] == "disabled"
    mf = Path(e["store"]) / "manifest.json"
    m = json.loads(mf.read_text())
    m["universe"] = {"status": "changed", "detail": "+2 -2: differs", "added": ["A", "B"], "removed": ["C", "D"],
                     "added_count": 2, "removed_count": 2, "last_ok_fetch_ist": "2026-12-04T19:05:00+05:30"}
    mf.write_text(json.dumps(m))
    doc = valid(run(e))
    st = doc["pipeline_status"]["sources"]["universe_list"]
    assert st["status"] == "stale" and st["state"] == "changed" and "added A, B" in st["error"]
    assert doc["freshness"]["no_new_buys_reasons"] == base["freshness"]["no_new_buys_reasons"]
    assert doc["freshness"]["is_stale"] is False
    assert [(a["action"], a["symbol"]) for a in doc["actions"]] == [(a["action"], a["symbol"]) for a in base["actions"]]


def test_market_data_job_writes_the_universe_status_before_the_final_push():
    blk = MD.split("- name: Verify store, liquidity screen, classification")[1].split("\n      - name:")[0]
    assert 'python engine/universe/constituents.py universe-status --committed "$UNIVERSE"' in blk
    assert "--fresh /tmp/lists/ind_nifty500list.csv --manifest store/manifest.json > universe.txt 2>&1 || urc=$?" in blk
    assert blk.index("universe-status") < blk.index('bash /tmp/push.sh store market-data "market data $tag run')
    assert "|| true" not in blk.split("universe-status")[1].split("\n")[0]
    assert 'echo "--- universe status"; cat universe.txt' in MD
    assert "universe_list: 'Nifty 500 list (universe check)'" in APP


# ---------------------------------------------------------------- DATA-09: concurrency
def test_verify_only_runs_do_not_share_the_real_jobs_concurrency_group():
    m = re.search(r"\nconcurrency:\n  group: (.+)\n  cancel-in-progress: (.+)\njobs:\n", MD)
    assert m, "concurrency block not found"
    group, cancel = m.groups()
    real = "(github.event_name != 'pull_request' && github.ref == 'refs/heads/main')"
    assert group == "${{ " + real + " && 'market-data' || format('market-data-verify-{0}', github.ref) }}"
    assert cancel == "${{ !" + real + " }}"                    # the real job is never cancelled while it runs
    assert "group: market-data\n" not in MD
    # the publish rule uses the same "real run" test (schedule or dispatch on main)
    publish = next(ln for ln in MD.splitlines() if ln.strip().startswith("PUBLISH:"))
    assert "github.ref == 'refs/heads/main'" in publish
    pm = (REPO / ".github" / "workflows" / "past_members.yml").read_text(encoding="utf-8")
    assert "group: market-data " in pm                        # the manual past-members job still waits for the store job
    assert NOW.year == 2026
