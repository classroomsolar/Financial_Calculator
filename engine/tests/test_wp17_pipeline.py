"""Pipeline changes of the WP 1.7 branch: fundamentals status, NSE holidays, data-ready hour, real-mode --out.
SYNTHETIC data only (the holiday list is NSE's own, copied from its circulars).

OH-3 (G098, D57): the tests that only exercised the retired legacy schema 2.0 builder (build_latest.build:
fundamentals status in its doc, small peer group, stale row flag, holiday market_closed_reason, quote-date gap)
went with it; the 2.1 engine covers those rules in test_peer_groups.py, test_decision_rules.py,
test_fundamentals.py, test_decision_faults.py and test_audit_b3_misc.py."""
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
from decision import calendar as cal  # noqa: E402
from sources import mf_nav  # noqa: E402
from sources.nse_mcp import IST, expected_session  # noqa: E402

SAMPLES = ENGINE / "samples"
NOW = dt.datetime(2026, 12, 7, 7, 30, tzinfo=IST)          # Monday 07:30 -> Friday 4 Dec
ASOF = dt.date(2026, 12, 4)


def rows(doc):
    return {w["symbol"]: w for w in doc["watchlist"]}


# ---- fundamentals status + financials path ----
def test_real_header_only_files_report_disabled_with_missing_symbols():
    # OH-3: the retired 6-stock list is gone; the SYNTHETIC sample list stands in for it
    wl = fund_mod.load_watchlist(SAMPLES / "SYNTHETIC_ONLY_watchlist.csv")
    _, _, fres = loaders.load_fundamentals_files([ENGINE / "inputs" / "fundamentals.csv",
                                                  ENGINE / "inputs" / "fundamentals_financials.csv"])
    entries = {r["kind"]: fund_mod.status_entry(r, wl) for r in fres}
    assert entries["non_financial"]["status"] == "disabled" and "no sourced rows yet" in entries["non_financial"]["error"]
    assert entries["non_financial"]["symbols_missing"] == [w["symbol"] for w in wl if not w["is_financial"]]
    assert entries["financial"]["status"] == "disabled"
    assert entries["financial"]["symbols_missing"] == ["SYNTH_BANK", "SYNTH_BANK_B", "SYNTH_BANK_C", "SYNTH_NBFC_D",
                                                       "SYNTH_NBFC_E"]


# ---- 3a data-ready hour ----
def test_data_ready_hour_is_configuration():
    t = dt.datetime(2026, 12, 8, 17, 30, tzinfo=IST)
    assert cal.session_dates(t, {"data_ready_hour_ist": 18}, None)[0] == dt.date(2026, 12, 7)
    assert cal.session_dates(t, {"data_ready_hour_ist": 17}, None)[0] == dt.date(2026, 12, 8)
    assert cal.session_dates(t, {}, None)[0] == dt.date(2026, 12, 7)                  # default 18
    assert loaders.load_model(ENGINE / "config" / "model.json")["data_ready_hour_ist"] == 18


# ---- 3d holidays ----
def test_real_holiday_file_is_verified_and_weekdays():
    h = cal.load_holidays()                                  # the LIVE file: rules only (AUD-B-01)
    assert h["status"] == "ok" and h["source_url"].startswith("https://nsearchives.nseindia.com/content/circulars/")
    assert all(d.weekday() < 5 for d in h["dates"])
    assert h["dates"][dt.date(2026, 12, 25)] == "Christmas"               # a past year's list is never edited
    import frozen_config                                    # the 2026 list as copied on 7 Dec 2026: 16 weekdays
    assert len(frozen_config.holidays()["dates"]) == 16
    assert {d: t for d, t in h["dates"].items() if d.year == 2026} == frozen_config.holidays()["dates"]


def test_expected_session_skips_listed_holidays():
    hol = {dt.date(2026, 12, 25)}
    mon = dt.datetime(2026, 12, 28, 7, 30, tzinfo=IST)
    assert expected_session(mon) == dt.date(2026, 12, 25)
    assert expected_session(mon, holidays=hol) == dt.date(2026, 12, 24)
    xmas_evening = dt.datetime(2026, 12, 25, 20, 0, tzinfo=IST)
    assert expected_session(xmas_evening, holidays=hol) == dt.date(2026, 12, 24)


def test_unverified_holiday_file_is_not_used(tmp_path):
    p = tmp_path / "h.json"
    p.write_text(json.dumps({"source_url": None, "fetched_on": None, "status": "VERIFY",
                             "years": {"2026": [{"date": "2026-12-25", "description": "x"}]}}))
    h = cal.load_holidays(p)
    assert h["dates"] == {} and h["status"] == "disabled"
    mon = dt.datetime(2026, 12, 28, 7, 30, tzinfo=IST)
    assert cal.session_dates(mon, {}, h) == (dt.date(2026, 12, 25), dt.date(2026, 12, 25))   # old behaviour
    assert cal.session_dates(mon, {}, cal.load_holidays())[0] == dt.date(2026, 12, 24)


# ---- 3c real-mode --out never touches the public file ----
def test_real_mode_out_elsewhere_leaves_website_file_untouched(tmp_path, monkeypatch, capsys):
    target = run_daily.REPO / "website" / "data" / "latest.json"
    before = (target.read_bytes(), target.stat().st_mtime_ns) if target.exists() else None
    # Step 3: the real mode reads the data-branch checkouts; here a SYNTHETIC store stands in for them
    from decision import synthetic
    from redflags import sources as rf_sources
    import costs_tax
    syn = synthetic.build_all(tmp_path / "branches", NOW, cal.load_holidays(), start_value=1_000_000,
                              costs=costs_tax.load_constants(), asof=ASOF)
    real_read_all = rf_sources.read_all
    monkeypatch.setattr(rf_sources, "read_all", lambda cfg, http=None, **k: real_read_all(cfg, http=synthetic.official_http(NOW), **k))
    monkeypatch.setattr(mf_nav, "fetch_navs", lambda codes, **k: ([], {}))      # no network in tests
    from sources import market_context
    monkeypatch.setattr(market_context, "live_call", lambda *a, **k: None)     # MG-2: no live NSE call in tests
    out = tmp_path / "live_latest.json"
    assert run_daily.main(["--now", NOW.isoformat(), "--out", str(out), "--store", str(syn["store"]),
                           "--news-facts", str(syn["news"]), "--ledger", str(syn["ledger"]),
                           "--universe", str(syn["universe"])]) == 0
    assert out.exists() and "PASS" in capsys.readouterr().out
    after = (target.read_bytes(), target.stat().st_mtime_ns) if target.exists() else None
    assert after == before
    doc = json.loads(out.read_text())
    assert "synthetic" not in doc and v.validate(doc) == []


# ---- G001 phase 1 (B1-1): an unadjusted demerger end to end ----
def test_pipeline_run_demerger_end_to_end(tmp_path):
    """store -> scoring -> rules -> todays_list -> validator, SYNTHETIC: the held model position SYNWEAK (bought 100
    sessions ago, the synthetic weekly rank-exit demo) gets an unadjusted demerger 40 sessions ago - manifest flag
    DEMERGER_UNADJUSTED <ex> and a false -60% fall of its series from that date. The weekly run must give no SELL
    D22a / D22b for it, one WATCH DATA row instead, no paper-ledger SELL order, and an unranked watchlist row."""
    import decision_helpers as H
    from universe import store as st
    e = H.env(tmp_path / "e")
    root = Path(e["store"])
    ex = e["sessions"][-40]
    man = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    man["symbols"]["SYNWEAK"]["flags"] = [f"DEMERGER_UNADJUSTED {ex}"]
    (root / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    cols = {"raw": st.RAW_COLUMNS, "adj": st.ADJ_COLUMNS}

    def fall(b):
        if b["date"] < ex:
            return b
        out = dict(b)
        for k in ("open", "high", "low", "close", "prev_close"):
            if isinstance(out.get(k), (int, float)) and not (k == "prev_close" and b["date"] == ex):
                out[k] = round(out[k] * 0.4, 2)
        return out
    for kind, path in (("raw", st.raw_path(root, "SYNWEAK")), ("adj", st.adj_path(root, "SYNWEAK"))):
        st.write_gz(path, st.to_csv_bytes([fall(b) for b in st.read_bars(path)], cols[kind]))

    for mode, now, persist in (("morning", H.NOW, False),
                               ("evening", dt.datetime(2026, 12, 4, 23, 30, tzinfo=IST), True)):
        res = H.run(e, now=now, mode=mode, persist=persist)
        doc = res["doc"]
        assert v.validate(doc, require_version="2.1") == [], mode
        mine = [a for a in doc["actions"] if a["symbol"] == "SYNWEAK"]
        assert [(a["action"], a["rule"]) for a in mine] == [("WATCH", "DATA")], (mode, mine)   # main: SELL D22a
        assert mine[0]["reason"].startswith(f"Rank exit not checked: unadjusted demerger {ex}")
        w = rows(doc)["SYNWEAK"]
        assert w["rank"] is None and w["decision"] == "INSUFFICIENT_DATA"
        assert w["reasons"] == ["DEMERGER_UNADJUSTED_REVIEW"] and f"DEMERGER_UNADJUSTED_REVIEW {ex}" in w["flags"]
        tl = doc["todays_list"]
        assert "SYNWEAK" not in {r["symbol"] for r in tl.get("buy") or []}
        assert not [x for x in res["ledger_events"] if x.get("symbol") == "SYNWEAK" and x.get("side") == "SELL"]
    # the evening run did record orders for the other rules (the check above is not vacuous)
    assert any(x["event"] == "ORDER" and x.get("side") == "SELL" for x in res["ledger_events"])
