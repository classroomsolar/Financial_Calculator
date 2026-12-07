"""Regression tests for bugs found in the 7 Dec 2026 review of the Phase 1 files on main.
SYNTHETIC data only."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
import build_latest as bl  # noqa: E402
import run_daily  # noqa: E402
from sources import mf_nav  # noqa: E402
from sources.nse_mcp import IST, NseMcpClient, SourceDataError, adjust_for_corporate_actions  # noqa: E402
from sources.synthetic_mcp import SyntheticNse, synthetic_nav_get, write_red_flags  # noqa: E402

NOW = dt.datetime(2026, 12, 7, 7, 30, tzinfo=IST)
ASOF = dt.date(2026, 12, 4)
SAMPLES = ENGINE / "samples"


def bars(dates_closes):
    return [{"date": d, "close": c, "open": c, "high": c, "low": c, "volume": 100} for d, c in dates_closes]


# ---- nse_mcp.adjust_for_corporate_actions ----
def test_event_after_last_bar_does_not_rescale_the_series():
    b = bars([("2026-12-02", 100.0), ("2026-12-03", 101.0), ("2026-12-04", 102.0)])
    adj, applied = adjust_for_corporate_actions(b, [{"exDate": "2026-12-07", "actionType": "BONUS",
                                                     "adjustmentFactor": 0.5}])
    assert [x["close"] for x in adj] == [100.0, 101.0, 102.0] and applied == []


def test_event_on_or_before_first_bar_is_ignored():
    b = bars([("2026-12-02", 100.0), ("2026-12-03", 101.0)])
    adj, applied = adjust_for_corporate_actions(b, [{"exDate": "2026-12-02", "actionType": "SPLIT",
                                                     "adjustmentFactor": 0.2}])
    assert [x["close"] for x in adj] == [100.0, 101.0] and applied == []


def test_consolidation_factor_above_one_is_applied():
    b = bars([("2026-12-02", 10.0), ("2026-12-03", 100.0)])          # 10:1 consolidation on 3 Dec
    adj, applied = adjust_for_corporate_actions(b, [{"exDate": "2026-12-03", "actionType": "SPLIT",
                                                     "adjustmentFactor": 10.0}])
    assert [x["close"] for x in adj] == [100.0, 100.0] and applied[0]["factor"] == 10.0


def test_split_without_usable_factor_raises():
    b = bars([("2026-12-02", 10.0), ("2026-12-03", 100.0)])
    with pytest.raises(SourceDataError):
        adjust_for_corporate_actions(b, [{"exDate": "2026-12-03", "actionType": "BONUS", "adjustmentFactor": None}])


# ---- nse_mcp history row validation ----
class OneShot:
    """SyntheticNse, but get_stock_history for SYNTH_ALPHA is replaced by `rows`."""

    def __init__(self, rows):
        self.base, self.rows = SyntheticNse(ASOF), rows

    def __call__(self, url, payload, headers):
        p = payload.get("params") or {}
        if p.get("name") == "get_stock_history" and p["arguments"]["symbol"] == "SYNTH_ALPHA":
            return 200, {}, json.dumps({"jsonrpc": "2.0", "id": payload["id"], "result": {"content": [
                {"type": "text", "text": json.dumps({"symbol": "SYNTH_ALPHA", "data": self.rows})}]}})
        return self.base(url, payload, headers)


def _build(post):
    m = bl.load_model(ENGINE / "config" / "model.json")
    fund, prob = bl.load_fundamentals(SAMPLES / "SYNTHETIC_ONLY_fundamentals.csv")
    return bl.build(NseMcpClient(post=post), watchlist=bl.load_watchlist(SAMPLES / "SYNTHETIC_ONLY_watchlist.csv"),
                    mf_codes=[], fundamentals=fund, fundamentals_problems=prob, red_flags_path=None,
                    model=m, now=NOW, synthetic=True)


def test_history_with_only_non_eq_series_excludes_symbol_instead_of_crashing():
    doc = _build(OneShot([{"symbol": "SYNTH_ALPHA", "series": "BE", "close": 10.0, "date": "2026-12-04"}]))
    row = {w["symbol"]: w for w in doc["watchlist"]}["SYNTH_ALPHA"]
    assert row["reasons"] == ["PRICE_SOURCE_FAILED"]


def test_history_bar_without_close_is_dropped_not_crashing():
    good = [{"symbol": "SYNTH_ALPHA", "series": "EQ", "close": 10.0, "date": "2026-12-03"},
            {"symbol": "SYNTH_ALPHA", "series": "EQ", "close": None, "date": "2026-12-04"}]
    doc = _build(OneShot(good))
    row = {w["symbol"]: w for w in doc["watchlist"]}["SYNTH_ALPHA"]
    assert row["decision"] == "INSUFFICIENT_DATA"           # short history; no TypeError


# ---- mf_nav staleness ----
def test_old_nav_is_marked_stale():
    def get(url):
        if "amfiindia" in url:
            raise OSError("down")
        return json.dumps({"meta": {"scheme_code": 118347, "scheme_name": "old fund"},
                           "data": [{"date": "27-07-2023", "nav": "39.40420"}], "status": "SUCCESS"})
    rows, st = mf_nav.fetch_navs(["118347"], get=get, today=dt.date(2026, 12, 7))
    assert rows[0]["stale"] is True
    assert st["nav_stale"]["status"] == "stale" and "118347" in st["nav_stale"]["error"]


def test_fresh_nav_not_stale():
    rows, st = mf_nav.fetch_navs(["100001"], get=synthetic_nav_get(ASOF), today=dt.date(2026, 12, 7))
    assert rows[0]["stale"] is False and "nav_stale" not in st


# ---- red flags: links must be https ----
def test_red_flag_with_non_https_link_is_skipped(tmp_path):
    p = tmp_path / "rf.json"
    p.write_text(json.dumps({"generated_at_ist": NOW.isoformat(), "items": [
        {"symbol": "X", "type": "auditor_resignation", "title": "t", "link": "javascript:alert(1)",
         "source": "s", "published_ist": NOW.isoformat()}]}))
    by, news, st = bl.load_red_flags(p, NOW, 96)
    assert by == {} and news == [] and "skipped" in st["error"]


# ---- run_daily: a dry run must never write the public file ----
def test_dry_run_refuses_website_path(capsys):
    target = run_daily.REPO / "website" / "data" / "latest.json"
    before = target.read_bytes() if target.exists() else None
    assert run_daily.main(["--dry-run", "--now", NOW.isoformat(), "--out", str(target)]) == 2
    assert (target.read_bytes() if target.exists() else None) == before
    assert "REFUSED" in capsys.readouterr().out
