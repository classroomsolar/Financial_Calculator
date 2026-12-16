"""Check 2 (D46) fixes on the paper-ledger income path at the PIPELINE level. SYNTHETIC data only.

AR-D32: a dividend row with no readable amount for a held stock is counted in
        pipeline_status.sources.paper_ledger.model_cash_income (flag + unparsed_count), never left out silently.
AR-D35: a fault in the model income source (rules.store_income) AND in the paper clock (paper_clock.build) never
        stops the run: the list is still built, valid, and the run notes say what failed (D112 (11), D116 (3))."""
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from decision_helpers import env, run  # noqa: E402

import validate_latest_json as vlj  # noqa: E402
from decision import pipeline  # noqa: E402
from decision import paper_clock  # noqa: E402


def test_unparsed_dividend_of_a_held_stock_is_counted_in_model_cash_income(tmp_path, monkeypatch):
    """AR-D32: SYNCRASH is held (seed entry 80 sessions back) and has an NSE DIVIDEND row on 2026-12-03 with no
    'Rs <n> Per Share' amount -> DIVIDEND_AMOUNT_UNPARSED:SYNCRASH and unparsed_count 1. SYN093 fills only at the
    2026-12-04 open, so its row ex 2026-12-04 (bought ex-dividend, nothing due) stays silent."""
    real = pipeline.rules.store_income
    rows = {"SYNCRASH": {"exDate": "2026-12-03", "purpose": "Distribution"},
            "SYN093": {"exDate": "2026-12-04", "purpose": "Distribution"}}

    def store_income(ps, calendar, costs, asof):
        inc = real(ps, calendar, costs, asof)
        base = inc.dividends

        def dividends(sym):
            if sym in rows:
                return {"status": "OK", "through": asof, "events": [], "unparsed": [rows[sym]]}
            return base(sym)
        inc.dividends = dividends
        return inc
    monkeypatch.setattr(pipeline.rules, "store_income", store_income)
    res = run(env(tmp_path))
    mci = res["doc"]["pipeline_status"]["sources"]["paper_ledger"]["model_cash_income"]
    assert "DIVIDEND_AMOUNT_UNPARSED:SYNCRASH" in mci["flags"]
    assert not any(f.startswith("DIVIDEND_AMOUNT_UNPARSED:SYN093") for f in mci["flags"])
    assert mci["unparsed_count"] == 1
    assert not vlj.validate(res["doc"], require_version="2.1")


def test_income_source_and_paper_clock_faults_never_stop_the_list(tmp_path, monkeypatch, capsys):
    """AR-D35: both guards hold at once - the run finishes, today's list is built and the doc passes the 2.1
    validator; the notes carry PAPER_CLOCK_FAILED and MODEL_INCOME_FAILED; model_cash_income says INCOME_ERROR
    (missing, never a silent Rs 0); performance.paper_clock is FAILED with its reason."""
    def boom_income(*a, **k):
        raise RuntimeError("store income exploded")

    def boom_clock(*a, **k):
        raise RuntimeError("clock exploded")
    monkeypatch.setattr(pipeline.rules, "store_income", boom_income)
    monkeypatch.setattr(paper_clock, "build", boom_clock)
    res = run(env(tmp_path))
    doc = res["doc"]
    assert isinstance(doc.get("todays_list"), dict) and doc["todays_list"].get("status")
    assert not vlj.validate(doc, require_version="2.1")
    notes = res["notes"]
    assert any(n.startswith("PAPER_CLOCK_FAILED: ") and "clock exploded" in n for n in notes), notes
    assert any(n.startswith("MODEL_INCOME_FAILED: ") and "store income exploded" in n for n in notes), notes
    assert doc["performance"]["paper_clock"]["status"] == "FAILED"
    mci = doc["pipeline_status"]["sources"]["paper_ledger"]["model_cash_income"]
    assert mci["flags"] == ["INCOME_ERROR"] and mci["dividends_credited"] == 0
    assert "model income source failed" in capsys.readouterr().out
