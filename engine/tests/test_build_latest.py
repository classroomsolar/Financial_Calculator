"""build_latest.py + run_daily.py: SYNTHETIC end-to-end, gates, red-flags file, failure exits."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
import build_latest as bl  # noqa: E402
import run_daily  # noqa: E402
import validate_latest_json as v  # noqa: E402
from sources.nse_mcp import IST, NseMcpClient  # noqa: E402
from sources.synthetic_mcp import SyntheticNse, synthetic_nav_get, write_red_flags  # noqa: E402

NOW = dt.datetime(2026, 12, 7, 7, 30, tzinfo=IST)          # Monday 07:30 IST -> expected session Fri 4 Dec
ASOF = dt.date(2026, 12, 4)
SAMPLES = ENGINE / "samples"


def _build(tmp_path, *, model=None, red=True, index_drift=0.0006, post=None, watch="SYNTHETIC_ONLY_watchlist.csv"):
    m = {**bl.load_model(ENGINE / "config" / "model.json"), **(model or {})}
    rf = tmp_path / "rf.json"
    if red:
        write_red_flags(rf, NOW)
    fund, prob, fres = bl.load_fundamentals_files(
        [SAMPLES / "SYNTHETIC_ONLY_fundamentals.csv", SAMPLES / "SYNTHETIC_ONLY_fundamentals_financials.csv"],
        today=NOW.date())
    client = NseMcpClient(post=post or SyntheticNse(ASOF, index_drift=index_drift))
    return bl.build(client, watchlist=bl.load_watchlist(SAMPLES / watch), mf_codes=["100001"],
                    fundamentals=fund, fundamentals_problems=prob, red_flags_path=rf, model=m, now=NOW,
                    nav_get=synthetic_nav_get(ASOF), synthetic=True, fundamentals_results=fres,
                    holidays=bl.load_holidays())


def _rows(doc):
    return {w["symbol"]: w for w in doc["watchlist"]}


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


def test_gates_veto_bonus_universe_and_missing(tmp_path):
    doc = _build(tmp_path)
    r = _rows(doc)
    assert r["SYNTH_EPSILON"]["decision"] == "HOLD"
    assert "NEWS_VETO_REVIEW_REQUIRED" in r["SYNTH_EPSILON"]["reasons"]
    assert r["SYNTH_EPSILON"]["triage_inputs"]["red_flags"] == ["auditor_resignation"]
    assert "UNIVERSE_TOO_SMALL" in r["SYNTH_ALPHA"]["reasons"]            # 11 ranked < 100
    assert not any(w["decision"] == "BUY" for w in doc["watchlist"])
    assert r["SYNTH_BONUS"]["corporate_actions_applied"][0]["actionType"] == "BONUS"
    assert r["SYNTH_BONUS"]["triage_inputs"]["return_12m_pct"] > 0          # raw prices would show about -37%
    # D16 (proposed): banks are ranked in their own quality peer group instead of SECTOR_MODEL_MISSING
    assert r["SYNTH_BANK"]["rank"] is not None and r["SYNTH_BANK"]["components"]["peer_group"] == "financial"
    assert r["SYNTH_DELTA"]["reasons"] == ["COMPLETENESS_GATE"]
    assert r["SYNTH_MISSING"]["reasons"] == ["PRICE_SOURCE_FAILED"]
    assert doc["pipeline_status"]["sources"]["nse_mcp_prices"]["status"] == "stale"
    assert doc["pipeline_status"]["sources"]["amfi_nav"]["status"] == "failed"
    assert doc["mf_navs"][0]["source"].endswith("mfapi")
    assert len(doc["news"]) == 2                                            # duplicate headline merged


def test_buy_allowed_only_when_universe_big_enough_and_risk_on(tmp_path):
    doc = _build(tmp_path, model={"min_universe_for_buy": 1})
    r = _rows(doc)
    assert r["SYNTH_ALPHA"]["decision"] == "BUY"
    assert r["SYNTH_GAMMA"]["decision"] == "HOLD" and "BELOW_OWN_EMA200" in r["SYNTH_GAMMA"]["reasons"]
    assert v.validate(doc) == []
    down = _build(tmp_path, model={"min_universe_for_buy": 1}, index_drift=-0.0008)
    assert down["regime"]["state"] == "RISK_OFF"
    assert not any(w["decision"] == "BUY" for w in down["watchlist"])
    assert "REGIME_NO_NEW_BUYS" in _rows(down)["SYNTH_ALPHA"]["reasons"]


def test_no_red_flags_file_means_news_unavailable_flag(tmp_path):
    doc = _build(tmp_path, red=False)
    assert doc["pipeline_status"]["sources"]["red_flags_digest"]["status"] == "disabled"
    assert "NEWS_UNAVAILABLE" in _rows(doc)["SYNTH_ALPHA"]["flags"]
    assert doc["news"] == []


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
    by_sym, news, st = bl.load_red_flags(rf, NOW, 96)
    assert st["status"] == "stale" and "1 item(s) skipped" in st["error"] and "new_contract_win" in st["error"]
    assert by_sym["SYNTH_ALPHA"] == [{"type": "sebi_or_regulator_order"}] and len(news) == 2


def test_nse_down_raises_and_main_keeps_previous_file(tmp_path, monkeypatch, capsys):
    def down(url, payload, headers):
        raise bl.McpError("connection refused")
    with pytest.raises(bl.NseUnavailable):
        _build(tmp_path, post=down)
    out = tmp_path / "latest.json"
    out.write_text("PREVIOUS")
    # Step 3: no price store at all (market-data branch missing) -> exit 3, previous file kept
    monkeypatch.setattr(run_daily.pipeline, "run",
                        lambda **k: (_ for _ in ()).throw(run_daily.prices.StoreError("no market-data store")))
    assert run_daily.main(["--dry-run", "--now", NOW.isoformat(), "--out", str(out)]) == 3
    assert out.read_text() == "PREVIOUS"
    assert "previous" in capsys.readouterr().out


def test_validator_fail_writes_nothing(tmp_path, monkeypatch):
    good = _build(tmp_path)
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
    wl = bl.load_watchlist(ENGINE / "config" / "watchlist.csv")
    assert [w["symbol"] for w in wl][:3] == ["RELIANCE", "TCS", "INFY"]
    assert {w["symbol"] for w in wl if w["is_financial"]} == {"HDFCBANK", "SBIN"}
    codes = bl.load_mf_codes(ENGINE / "config" / "mf_watchlist.csv")        # SW-1 (G071): 14 verified codes
    assert codes[0] == "120716" and len(codes) == 14 and len(set(codes)) == 14
    fund, prob = bl.load_fundamentals(ENGINE / "inputs" / "fundamentals.csv")
    assert fund == {} and prob == []                                     # header only until Sir supplies data
    _, _, st = bl.load_red_flags(ENGINE / "inputs" / "red_flags.json", NOW, 96)
    assert st["status"] == "disabled"


def test_fundamentals_row_without_source_rejected(tmp_path):
    p = tmp_path / "f.csv"
    p.write_text("symbol,roe_pct,roce_pct,ocf_to_pat,debt_to_equity,promoter_pledge_pct,pe,pe_5y_median,source,asof\n"
                 "SYNTH_ALPHA,22,24,1.1,0.1,0,20,26,,\n")
    fund, prob = bl.load_fundamentals(p)
    assert fund == {} and "no source/asof" in prob[0]


def test_regime_uses_longer_index_history_than_stocks(tmp_path):
    seen = []
    base = SyntheticNse(ASOF, sessions=600)

    def spy(url, payload, headers):
        if payload.get("method") == "tools/call" and payload["params"]["name"] == "get_index_history":
            seen.append(payload["params"]["arguments"]["months"])
        return base(url, payload, headers)
    doc = _build(tmp_path, post=spy)
    assert sum(seen) == 24                                   # model.json index_history_months
    assert doc["regime"]["sessions"] > 450                   # ~24 months of weekdays, EMA past its seed


def test_quote_history_mismatch_excludes_symbol(tmp_path):
    base = SyntheticNse(ASOF)

    def off_by_one(url, payload, headers):
        status, h, body = base(url, payload, headers)
        if payload.get("method") == "tools/call" and payload["params"]["name"] == "get_bulk_quote":
            msg = json.loads(body)
            data = json.loads(msg["result"]["content"][0]["text"])
            for q in data["quotes"]:
                if q.get("symbol") == "SYNTH_ALPHA":
                    q["close"] += 1.0
            msg["result"]["content"][0]["text"] = json.dumps(data)
            body = json.dumps(msg)
        return status, h, body
    doc = _build(tmp_path, post=off_by_one)
    row = _rows(doc)["SYNTH_ALPHA"]
    assert row["decision"] == "INSUFFICIENT_DATA" and row["reasons"] == ["QUOTE_HISTORY_MISMATCH"]
    assert doc["pipeline_status"]["sources"]["nse_mcp_quotes"]["status"] == "failed"
    assert v.validate(doc) == []


def test_quotes_unavailable_is_reported_but_not_fatal(tmp_path):
    base = SyntheticNse(ASOF)

    def no_quotes(url, payload, headers):
        if payload.get("method") == "tools/call" and payload["params"]["name"] == "get_bulk_quote":
            raise bl.McpError("bulk quote down")
        return base(url, payload, headers)
    doc = _build(tmp_path, post=no_quotes)
    assert doc["pipeline_status"]["sources"]["nse_mcp_quotes"]["status"] == "failed"
    assert _rows(doc)["SYNTH_ALPHA"]["rank"] is not None   # cross-check only: ranking still runs


def test_quotes_ok_when_they_match(tmp_path):
    doc = _build(tmp_path)
    assert doc["pipeline_status"]["sources"]["nse_mcp_quotes"]["status"] in ("ok", "stale")
