"""D96 / D106 (3): a stock call read by Gemini is shown with price_status UNVERIFIED and never reaches the scorecard
until news_reader.json gemini_trust.call_prices_verified_from is set."""
import json
from pathlib import Path

import pytest

from decision import newsfeed
from news import stock_layer, themes


def _doc(day="2026-12-24", reader="gemini"):
    src = {"paper": "ET", "date": day, "page": 18, "unit": "pdf_page"}
    if reader:
        src["reader"] = reader
    num = lambda v: {"text": str(v), "parse": "SINGLE", "value": float(v), "low": None, "high": None}
    call = {"id": "ET-p18-call-1", "source": src, "copy_check": {"status": "NO_PAPER_TEXT"},
            "fact": {"company_text": "SYNTHETIC", "action": "BUY", "expert_name": "A", "firm": "B", "summary": "x",
                     "page": 18, "call_type": "technical"},
            "derived": {"resolution": {"status": "EXACT_NAME", "nse_symbol": "SBIN"}, "entry": num(917),
                        "target": num(980), "stop_loss": num(875)}}
    items = {k: [] for k in ("market_views", "views", "stock_calls", "company_news", "red_flags", "macro_figures")}
    items["stock_calls"] = [call]
    return {"kind": "newspaper_facts", "schema_version": "news-facts-1.1", "date": day, "papers": [],
            "generated_at_ist": f"{day}T10:22:00+05:30", "items": items}


@pytest.fixture
def trust(tmp_path, monkeypatch):
    f = tmp_path / "news_reader.json"
    monkeypatch.setattr(newsfeed, "GEMINI_TRUST_FILE", f)
    return lambda v: f.write_text(json.dumps({"gemini_trust": {"call_prices_verified_from": v}}), encoding="utf-8")


@pytest.mark.parametrize("value", [None, "", "yes", True, "2026-12-25"])
def test_gemini_call_is_unverified_and_not_scored(trust, value):
    trust(value)
    calls = newsfeed.calls_from([("2026-12-24", _doc())])
    assert [c["price_status"] for c in calls] == ["UNVERIFIED"]
    assert newsfeed.scorable_calls(calls) == ([], 1)
    (row,) = newsfeed.views_for_day(_doc(), {})
    assert row["price_status"] == "UNVERIFIED" and row["tracked_from"] is None and row["target"] == 980.0


def test_missing_config_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(newsfeed, "GEMINI_TRUST_FILE", tmp_path / "absent.json")
    assert newsfeed.scorable_calls(newsfeed.calls_from([("2026-12-24", _doc())]))[1] == 1


def test_claude_calls_and_verified_gemini_calls_are_scored(trust):
    trust(None)
    c = newsfeed.calls_from([("2026-12-21", _doc("2026-12-21", reader=None))])
    assert newsfeed.scorable_calls(c)[1] == 0
    trust("2026-12-24")
    assert newsfeed.scorable_calls(newsfeed.calls_from([("2026-12-24", _doc())]))[1] == 0
    assert newsfeed.scorable_calls(newsfeed.calls_from([("2026-12-23", _doc("2026-12-23"))]))[1] == 1


def test_the_mark_reaches_the_stock_page_and_the_expert_table(trust):
    trust(None)
    lay = stock_layer.build([_doc()], [{"symbol": "SBIN", "company_name": "x"}], asof="2026-12-24", red_flag_rows=[])
    assert lay["symbols"]["SBIN"]["expert_calls"][0]["price_status"] == "UNVERIFIED"
    assert themes.expert_rows([_doc()])[0]["price_status"] == "UNVERIFIED"


def test_the_repo_ships_with_gemini_calls_held_back():
    p = Path(__file__).resolve().parents[1] / "config" / "news_reader.json"
    assert json.loads(p.read_text(encoding="utf-8"))["gemini_trust"]["call_prices_verified_from"] is None
