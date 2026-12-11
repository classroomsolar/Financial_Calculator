"""Batch O, step O.4: every hand-maintained constant has a dated valid_until / review_by in its own config; after it
the value is out of date (amber note) and every number it feeds is blocked (missing), never a stale silent value.
One test per constant family. No value is changed by O.4."""
import copy
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(ENGINE))
import costs_tax  # noqa: E402
from decision import latest21, rules  # noqa: E402
from ops import expiry  # noqa: E402
import validate_latest_json as v  # noqa: E402
import frozen_config as frozen  # noqa: E402

# AUD-B-01 / AUD-B-02: behaviour is tested on the FROZEN config (main 298ca24, 11 Dec 2026), so a routine new dated
# entry in the live files (runbook 5.2 C) never turns these tests red. Live-file rules: test_audit_b_f1_config_rules.py
COSTS = frozen.costs()
LIVE_COSTS = costs_tax.load_constants()
TODAY = dt.date(2026, 12, 10)


@pytest.fixture(autouse=True)
def _frozen_config(monkeypatch):
    frozen.use(monkeypatch)


def rows(day=TODAY):
    return {r["key"]: r for r in expiry.report(day, config=frozen.FROZEN)}


def test_every_constant_in_force_has_an_end_date_today():
    rs = expiry.report(TODAY)
    assert {r["family"] for r in rs} == {"trading_fees", "tax_rates", "other_rates", "cash_yield", "holiday_list",
                                         "benchmarks", "quality_lists"}
    assert [r["key"] for r in rs if r["end"] is None] == []
    assert not any(r["expired"] for r in rs)                       # nothing is out of date on 10 Dec 2026
    assert expiry.main(["--today", "2026-12-10"]) == 0


def test_o4_changed_no_value():
    """Only end dates (valid_until / review_by / expiry_basis) were added: every value is what it was.
    Batch 6C: later batches may ADD dated entries, notes and (6.7) primary citations, so the check is that every
    dated value of the base commit is still there unchanged (same key, same effective_from, same value)."""
    old = json.loads(subprocess.run(["git", "show", "2d049aa:engine/config/costs_tax.json"], cwd=REPO,
                                    capture_output=True, text=True).stdout or "null")
    if old is None:
        pytest.skip("base commit not in this clone")

    def strip(x):
        if isinstance(x, dict):
            return {k: strip(y) for k, y in x.items() if k not in ("valid_until", "review_by", "expiry_basis", "_expiry")}
        if isinstance(x, list):
            return [strip(y) for y in x]
        return x
    def dated(doc):
        out = {}
        for sec, block in doc.items():
            if not isinstance(block, dict):
                continue
            for key, entries in block.items():
                if isinstance(entries, list):
                    for e in entries:
                        if isinstance(e, dict) and "effective_from" in e:
                            out[(sec, key, e["effective_from"])] = e.get("value")
        return out
    now, base = dated(LIVE_COSTS), dated(old)                     # the LIVE file: an old value is never edited (O-7)
    assert base and all(now.get(k, "MISSING") == v for k, v in base.items())
    assert strip(LIVE_COSTS)["index_fund_tax_shadow"] == strip(old)["index_fund_tax_shadow"]


# ---------------------------------------------------------------- family: tax rates (FY end)
def test_tax_rates_end_with_the_financial_year_and_are_blocked_after_it():
    r = rows()
    for k in ("stcg_rate", "ltcg_rate", "ltcg_annual_exemption_inr", "health_education_cess"):
        assert r[k]["family"] == "tax_rates" and r[k]["kind"] == "valid_until" and r[k]["end"] == "2027-03-31"
    _, info = costs_tax.rate_on(COSTS["capital_gains_listed_equity_and_equity_mf"]["stcg_rate"], "2027-03-31")
    assert info["expired"] is False
    _, info = costs_tax.rate_on(COSTS["capital_gains_listed_equity_and_equity_mf"]["stcg_rate"], "2027-04-01")
    assert info["expired"] is True and info["expired_since"] == "2027-03-31"
    tc = latest21.tax_constants_for("2027-04-01", COSTS)["values"]["stcg_rate"]
    assert tc["expired"] is True and tc["valid_until"] == "2027-03-31" and tc["value"] == 0.2   # value kept, flagged
    # historical dates (the backtest) are never touched: the superseded 15% entry ends at the next entry
    _, info = costs_tax.rate_on(COSTS["capital_gains_listed_equity_and_equity_mf"]["stcg_rate"], "2023-06-01")
    assert info["expired"] is False


# ---------------------------------------------------------------- family: trading fees (review_by, judgement)
def test_trading_fees_have_a_review_date_and_an_out_of_date_fee_cancels_the_paper_fill():
    r = rows()
    for k in ("brokerage_rate", "exchange_txn_rate", "sebi_fee_rate", "stamp_duty_buy_rate", "gst_rate"):
        assert r[k]["kind"] == "review_by" and r[k]["end"] == "2027-12-06" and "judgement" in r[k]["basis"]
    assert r["stt_buy_rate"]["kind"] == "valid_until" and r["stt_buy_rate"]["end"] == "2027-03-31"
    ok = costs_tax.trade_cost("buy", 100000, "2026-12-10", constants=COSTS)
    assert not [f for f in ok["flags"] if f.startswith("EXPIRED_RATE")]
    late = costs_tax.trade_cost("buy", 100000, "2027-12-07", constants=COSTS)
    assert "EXPIRED_RATE:sebi_fee_rate:2027-12-06" in late["flags"] and "EXPIRED_RATE:stt_buy_rate:2027-03-31" in late["flags"]
    why = rules._expired_cost(late)
    assert why.startswith("CONSTANT_OUT_OF_DATE ") and "sebi_fee_rate since 2027-12-06" in why
    assert rules._expired_cost(ok) is None
    # the ledger code books a CANCEL with that reason instead of a BUY fill at an old cost; an exit fills and carries
    # the reason as cost_note (AUD-B-08, test_audit_b_f3_money.py)
    src = (ENGINE / "decision" / "rules.py").read_text(encoding="utf-8")
    assert src.count("if _expired_cost(tc):") == 1 and "stale = _expired_cost(tc)" in src


# ---------------------------------------------------------------- family: PPF / FD threshold
def test_ppf_rate_blocks_after_its_quarter():
    r = rows()
    assert r["ppf_rate"]["end"] == "2026-12-31" and r["fd_tds_threshold_inr"]["end"] == "2027-03-31"
    after = rows(dt.date(2027, 1, 5))["ppf_rate"]
    assert after["expired"] is True and after["out_of_date_since"] == "2026-12-31"
    assert expiry.note_code(after) == "CONSTANT_OUT_OF_DATE_PPF_RATE"
    assert "out of date since 2026-12-31" in expiry.note_text(after)


# ---------------------------------------------------------------- family: idle-cash yield (T-bill tenor)
def test_tbill_yield_is_none_after_its_tenor():
    # batch 6C (6.6): the in-force entry is now the 2026-12-09 auction (6.1449%), valid 91 days to 2027-03-10
    assert costs_tax.cash_yield_on("2027-03-10", COSTS)[0] == pytest.approx(0.061449)
    val, info = costs_tax.cash_yield_on("2027-03-11", COSTS)
    assert val is None and info["status"] == "EXPIRED" and info["expired_since"] == "2027-03-10"
    r = rows()["tbill_91d_cutoff_yield"]
    assert r["end"] == "2027-03-10" and r["expired"] is False


# ---------------------------------------------------------------- family: holiday list
def test_holiday_list_valid_until_31_december_of_its_year():
    r = rows()["nse_holidays_2026"]
    assert r["family"] == "holiday_list" and r["end"] == "2026-12-31" and r["expired"] is False
    # B4-7: once 2026 is over its list is history, never expired (this line asserted `expired is True` - the bug)
    late = rows(dt.date(2027, 1, 4))
    assert late["nse_holidays_2026"]["expired"] is False and late["nse_holidays_2026"]["history"] is True
    assert late["nse_holidays_2027"]["missing"] is True and late["nse_holidays_2027"]["expired"] is False


# ---------------------------------------------------------------- family: benchmark files
def test_benchmark_files_are_blocked_after_review_by(tmp_path):
    r = rows()["benchmark_files"]                                  # frozen manifest (AUD-B-02)
    assert r["kind"] == "review_by" and r["end"] == "2027-06-08"
    # the mechanism on a copy of the live files with the frozen review_by (a weekly refresh moves the live date;
    # its rule - oldest last_date + 35 days - is checked in test_audit_b_f1_config_rules.py)
    import shutil
    folder = tmp_path / "benchmarks"
    shutil.copytree(ENGINE / "config" / "benchmarks", folder)
    man = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    man["review_by"] = "2027-06-08"
    (folder / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    assert latest21.benchmark_tri(folder, "2026-12-10")["status"] == "ok"
    late = latest21.benchmark_tri(folder, "2027-06-09")
    assert late["status"] == "failed" and "out of date since 2027-06-08" in late["error"]
    assert latest21.performance_block(late)["status"] == "NOT_AVAILABLE"           # the comparison is not computed
    src = (ENGINE / "benchmarks.py").read_text(encoding="utf-8")
    assert 'man["review_by"]' in src                                                  # a re-fetch keeps the date


# ---------------------------------------------------------------- family: quality-list snapshot
def test_quality_snapshot_review_by_matches_the_7_month_rule():
    r = rows()["quality_list_snapshot"]
    cfg = json.loads((ENGINE / "config" / "quality_lists.json").read_text(encoding="utf-8"))
    snap = expiry.newest_quality_snapshot(frozen.FROZEN / "quality_lists")
    eff = json.loads(snap.read_text(encoding="utf-8"))["effective_from"]
    y, m, d = (int(x) for x in eff.split("-"))
    m += cfg["max_age_months"]
    assert r["end"] == f"{y + (m - 1) // 12:04d}-{(m - 1) % 12 + 1:02d}-{d:02d}" == "2027-07-08"


# ---------------------------------------------------------------- latest.json + website
def test_review_by_is_published_and_validated_like_valid_until():
    tc = latest21.tax_constants_for("2027-12-07", COSTS)
    sebi = tc["values"]["sebi_fee_rate"]
    assert sebi["review_by"] == "2027-12-06" and sebi["expired"] is True and "valid_until" not in sebi
    doc = {"tax_constants": tc}
    assert not [e for e in v._check_batch3(doc) if "tax_constants" in e]
    bad = copy.deepcopy(doc)
    bad["tax_constants"]["values"]["sebi_fee_rate"]["expired"] = False
    assert [e for e in v._check_batch3(bad) if "sebi_fee_rate" in e]
    del bad["tax_constants"]["values"]["sebi_fee_rate"]["expired"]
    assert [e for e in v._check_batch3(bad) if "must come together" in e]


def test_dry_run_on_a_later_date_shows_amber_notes_and_blocks(tmp_path):
    import run_daily
    out = tmp_path / "d.json"
    assert run_daily.main(["--dry-run", "--now", "2027-01-05T19:30:00+05:30", "--out", str(out)]) == 0
    doc = json.loads(out.read_text())
    codes = [n["code"] for n in doc["freshness"]["notes"]]
    assert "CONSTANT_OUT_OF_DATE_PPF_RATE" in codes
    ce = doc["pipeline_status"]["sources"]["constants_expiry"]
    assert ce["status"] == "stale" and {"key": "ppf_rate", "since": "2026-12-31", "family": "other_rates",
                                        "kind": "valid_until"} in ce["expired"]
    assert doc["tax_constants"]["values"]["ppf_rate"]["expired"] is True
    app = (REPO / "website" / "assets" / "app.js").read_text(encoding="utf-8")
    assert "'CONSTANT_OUT_OF_DATE': 'code_constant_out_of_date'" in app
    core = (REPO / "website" / "assets" / "wealth_core.js").read_text(encoding="utf-8")
    assert "if (e.expired === true) return null;" in core
