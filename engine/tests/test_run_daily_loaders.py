"""run_daily.py end to end (SYNTHETIC dry run, failure exits) and the input loaders of engine/loaders.py.

OH-3 (G098, D57): this file was test_build_latest.py. The tests that only exercised the retired legacy schema 2.0
builder (build_latest.build: gates, quote cross-check, regime history length) went with it; the 2.1 decision
engine has its own tests for those rules (test_decision_*, test_peer_groups, test_audit_b3_misc). The loader and
run_daily tests stay here."""
import datetime as dt
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
import fundamentals as fund_mod  # noqa: E402
import loaders  # noqa: E402
import run_daily  # noqa: E402
import validate_latest_json as v  # noqa: E402
from sources import mf_nav  # noqa: E402
from sources.nse_mcp import IST  # noqa: E402

NOW = dt.datetime(2026, 12, 7, 7, 30, tzinfo=IST)          # Monday 07:30 IST -> expected session Fri 4 Dec


def _dry_doc(tmp_path) -> dict:
    out = tmp_path / "dry.json"
    assert run_daily.main(["--dry-run", "--now", NOW.isoformat(), "--out", str(out)]) == 0
    return json.loads(out.read_text())


def test_dry_run_end_to_end_writes_valid_file(tmp_path, capsys):
    out = tmp_path / "latest.json"
    assert run_daily.main(["--dry-run", "--now", NOW.isoformat(), "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "PASS" in text and "regime RISK_ON" in text
    doc = json.loads(out.read_text())
    # Step 3: the dry run is the 2.1 decision engine on the SYNTHETIC store (engine/decision/synthetic.py)
    assert doc["schema_version"] == "2.1" and doc["synthetic"] is True
    assert doc["data_asof"] == "2026-12-04" and doc["pipeline_status"]["market_open"] is True
    assert v.validate(doc, require_version="2.1") == []
    assert doc["disclaimer"].startswith(loaders.DISCLAIMER)


def test_stale_red_flags_still_veto_and_bad_items_skipped(tmp_path):
    rf = tmp_path / "rf.json"
    old = NOW - dt.timedelta(days=6)
    rf.write_text(json.dumps({"generated_at_ist": old.isoformat(), "items": [
        {"symbol": "SYNTH_ALPHA", "type": "sebi_or_regulator_order", "title": "SYNTHETIC order",
         "link": "https://example.invalid/x", "source": "S", "published_ist": old.isoformat()},
        {"symbol": "SYNTH_BETA", "type": "guidance_cut", "title": "no timezone",
         "link": "https://example.invalid/y", "source": "S", "published_ist": "2026-12-01T09:00:00"},
        {"symbol": "SYNTH_BETA", "type": "new_contract_win", "title": "SYNTHETIC win",
         "link": "https://example.invalid/z", "source": "S", "published_ist": old.isoformat()}]}))
    by_sym, news, st = loaders.load_red_flags(rf, NOW, 96)
    assert st["status"] == "stale" and "1 item(s) skipped" in st["error"] and "new_contract_win" in st["error"]
    assert by_sym["SYNTH_ALPHA"] == [{"type": "sebi_or_regulator_order"}] and len(news) == 2


def test_no_red_flags_file_is_disabled_not_an_error():
    assert loaders.load_red_flags(None, NOW, 96) == ({}, [], {"status": "disabled",
                                                             "error": "no red-flags file for this run"})


def test_news_section_merges_duplicate_headlines():
    t = NOW.isoformat()
    items = [{"title": "SYNTHETIC Alpha auditor resigns", "link": "https://example.invalid/a", "source": "A",
              "published_ist": t, "symbol": "SYNTH_ALPHA", "type": "auditor_resignation"},
             {"title": "SYNTHETIC Alpha auditor resigns", "link": "https://example.invalid/b", "source": "B",
              "published_ist": t, "symbol": "SYNTH_ALPHA", "type": "auditor_resignation"}]
    rows = loaders.news_section(items)
    assert len(rows) == 1 and rows[0]["duplicates"] == 1 and loaders.news_section([]) == []


def test_store_missing_exits_3_and_keeps_previous_file(tmp_path, monkeypatch, capsys):
    out = tmp_path / "latest.json"
    out.write_text("PREVIOUS")
    # Step 3: no price store at all (market-data branch missing) -> exit 3, previous file kept
    monkeypatch.setattr(run_daily.pipeline, "run",
                        lambda **k: (_ for _ in ()).throw(run_daily.prices.StoreError("no market-data store")))
    assert run_daily.main(["--dry-run", "--now", NOW.isoformat(), "--out", str(out)]) == 3
    assert out.read_text() == "PREVIOUS"
    assert "previous" in capsys.readouterr().out


def test_validator_fail_writes_nothing(tmp_path, monkeypatch):
    good = _dry_doc(tmp_path)
    bad = json.loads(json.dumps(good))
    bad["watchlist"][0]["holdings"] = 10
    ledger_events = [{"event": "CANCEL", "order_id": "x", "symbol": "X", "reason": "test"}]
    monkeypatch.setattr(run_daily.pipeline, "run", lambda **k: {"doc": bad, "ledger_events": ledger_events,
                                                                "side_files": {"ranks/x.json": {}}, "notes": [],
                                                                "red_flags_doc": {}})
    out = tmp_path / "latest.json"
    led_dir = tmp_path / "ledger"
    assert run_daily.main(["--dry-run", "--now", NOW.isoformat(), "--out", str(out), "--ledger", str(led_dir)]) == 1
    assert not out.exists()
    assert not led_dir.exists()                    # a FAIL never touches the paper ledger


def test_real_config_files_load_and_are_public():
    codes = [r["scheme_code"] for r in mf_nav.load_watchlist(ENGINE / "config" / "mf_watchlist.csv")]
    assert codes[0] == "120716" and len(codes) == 14 and len(set(codes)) == 14   # SW-1 (G071): 14 verified codes
    fund, prob, _ = loaders.load_fundamentals_files([ENGINE / "inputs" / "fundamentals.csv"])
    assert fund == {} and prob == []                                     # header only until Jay supplies data
    _, _, st = loaders.load_red_flags(ENGINE / "inputs" / "red_flags.json", NOW, 96)
    assert st["status"] == "disabled"
    assert loaders.load_model(ENGINE / "config" / "model.json")["regime_index"]


def test_fundamentals_row_without_source_rejected(tmp_path):
    p = tmp_path / "f.csv"
    p.write_text("symbol,roe_pct,roce_pct,ocf_to_pat,debt_to_equity,promoter_pledge_pct,pe,pe_5y_median,source,asof\n"
                 "SYNTH_ALPHA,22,24,1.1,0.1,0,20,26,,\n")
    fund, prob, _ = loaders.load_fundamentals_files([p])
    assert fund == {} and "no source/asof" in prob[0]


def test_all_fund_fields_cover_both_kinds_in_file_order():
    assert loaders.ALL_FUND_FIELDS == tuple(dict.fromkeys(fund_mod.NON_FINANCIAL_FIELDS + fund_mod.FINANCIAL_FIELDS))
