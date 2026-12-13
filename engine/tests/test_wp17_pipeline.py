"""Pipeline changes of the WP 1.7 branch: fundamentals status, financials path, NSE holidays,
data-ready hour, quote-date gap, real-mode --out. SYNTHETIC data only (the holiday list is
NSE's own, copied from its circulars)."""
import datetime as dt
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
import build_latest as bl  # noqa: E402
import run_daily  # noqa: E402
import validate_latest_json as v  # noqa: E402
from sources.nse_mcp import IST, NseMcpClient, expected_session  # noqa: E402
from sources.synthetic_mcp import SyntheticNse, synthetic_nav_get  # noqa: E402

SAMPLES = ENGINE / "samples"
NOW = dt.datetime(2026, 12, 7, 7, 30, tzinfo=IST)          # Monday 07:30 -> Friday 4 Dec
ASOF = dt.date(2026, 12, 4)
FILES = [SAMPLES / "SYNTHETIC_ONLY_fundamentals.csv", SAMPLES / "SYNTHETIC_ONLY_fundamentals_financials.csv"]


def build(now=NOW, asof=ASOF, post=None, files=FILES, holidays="real", watch=None, model=None):
    m = {**bl.load_model(ENGINE / "config" / "model.json"), **(model or {})}
    fund, prob, fres = bl.load_fundamentals_files(files, today=now.date())
    hol = bl.load_holidays() if holidays == "real" else holidays
    return bl.build(NseMcpClient(post=post or SyntheticNse(asof)),
                    watchlist=watch or bl.load_watchlist(SAMPLES / "SYNTHETIC_ONLY_watchlist.csv"),
                    mf_codes=["100001"], fundamentals=fund, fundamentals_problems=prob, red_flags_path=None,
                    model=m, now=now, nav_get=synthetic_nav_get(asof), synthetic=True,
                    fundamentals_results=fres, holidays=hol)


def rows(doc):
    return {w["symbol"]: w for w in doc["watchlist"]}


# ---- fundamentals status + financials path ----
def test_fundamentals_status_entries_and_financials_ranked():
    doc = build()
    st = doc["pipeline_status"]["sources"]
    assert st["fundamentals_file"] == {"status": "ok", "error": None, "rows": 7, "symbols_missing": ["SYNTH_MISSING"]}
    assert st["fundamentals_financials_file"]["status"] == "ok" and st["fundamentals_financials_file"]["rows"] == 5
    r = rows(doc)
    for s in ("SYNTH_BANK", "SYNTH_BANK_B", "SYNTH_BANK_C", "SYNTH_NBFC_D", "SYNTH_NBFC_E"):
        assert r[s]["rank"] is not None and r[s]["components"]["peer_group"] == "financial"
        assert "debt_to_equity" not in r[s]["components"]["quality_inputs"]
    assert doc["model"]["financials_model"] is True and doc["model"]["min_peer_group"] == 5
    assert v.validate(doc) == []


def test_real_header_only_files_report_disabled_with_missing_symbols():
    wl = bl.load_watchlist(ENGINE / "config" / "watchlist.csv")
    _, _, fres = bl.load_fundamentals_files([ENGINE / "inputs" / "fundamentals.csv",
                                             ENGINE / "inputs" / "fundamentals_financials.csv"])
    entries = {r["kind"]: bl.fund_mod.status_entry(r, wl) for r in fres}
    assert entries["non_financial"]["status"] == "disabled" and "no sourced rows yet" in entries["non_financial"]["error"]
    assert entries["non_financial"]["symbols_missing"] == ["RELIANCE", "TCS", "INFY", "ITC"]
    assert entries["financial"]["status"] == "disabled" and entries["financial"]["symbols_missing"] == ["HDFCBANK", "SBIN"]


def test_small_financial_peer_group_in_pipeline(tmp_path):
    p = tmp_path / "fin.csv"
    lines = FILES[1].read_text().splitlines()
    p.write_text("\n".join(lines[:3]) + "\n")                     # header + 2 banks only
    doc = build(files=[FILES[0], p])
    r = rows(doc)
    assert r["SYNTH_BANK"]["reasons"] == ["PEER_GROUP_TOO_SMALL"] and r["SYNTH_BANK"]["rank"] is None
    assert r["SYNTH_BANK_C"]["reasons"] == ["COMPLETENESS_GATE"]  # no row at all
    assert v.validate(doc) == []


def test_stale_fundamentals_row_flagged(tmp_path):
    p = tmp_path / "f.csv"
    p.write_text(FILES[0].read_text().replace("SYNTH_ALPHA,22,24,1.1,0.1,0,20,26,SYNTHETIC_TEST_ONLY,2026-11-30",
                                              "SYNTH_ALPHA,22,24,1.1,0.1,0,20,26,SYNTHETIC_TEST_ONLY,2025-06-30"))
    doc = build(files=[p, FILES[1]])
    assert "FUNDAMENTALS_STALE" in rows(doc)["SYNTH_ALPHA"]["flags"]
    st = doc["pipeline_status"]["sources"]["fundamentals_file"]
    assert st["status"] == "stale" and "SYNTH_ALPHA" in st["error"]
    assert v.validate(doc) == []


# ---- 3a data-ready hour ----
def test_data_ready_hour_is_configuration():
    t = dt.datetime(2026, 12, 8, 17, 30, tzinfo=IST)
    assert bl.session_dates(t, {"data_ready_hour_ist": 18}, None)[0] == dt.date(2026, 12, 7)
    assert bl.session_dates(t, {"data_ready_hour_ist": 17}, None)[0] == dt.date(2026, 12, 8)
    assert bl.session_dates(t, {}, None)[0] == dt.date(2026, 12, 7)                  # default 18
    assert bl.load_model(ENGINE / "config" / "model.json")["data_ready_hour_ist"] == 18


# ---- 3d holidays ----
def test_real_holiday_file_is_verified_and_weekdays():
    h = bl.load_holidays()                                  # the LIVE file: rules only (AUD-B-01)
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


def test_holiday_moves_expected_back_and_market_closed():
    doc = build(now=dt.datetime(2026, 12, 28, 7, 30, tzinfo=IST), asof=dt.date(2026, 12, 24))
    ps = doc["pipeline_status"]
    assert ps["expected_session"] == "2026-12-24" and ps["market_open"] is False
    assert "Christmas" in ps["market_closed_reason"] and "2026-12-25" in ps["market_closed_reason"]
    assert ps["sources"]["nse_mcp_index"]["status"] == "ok"             # 24 Dec data is current, not stale
    assert ps["sources"]["nse_holiday_calendar"]["status"] == "ok"
    assert v.validate(doc) == []


def test_old_data_on_a_normal_day_keeps_stale_behaviour():
    doc = build(asof=dt.date(2026, 12, 3))                             # Fri 4 Dec is NOT a listed holiday
    ps = doc["pipeline_status"]
    assert ps["expected_session"] == "2026-12-04" and ps["market_open"] is None
    assert "market_closed_reason" not in ps and ps["sources"]["nse_mcp_index"]["status"] == "stale"


def test_unverified_holiday_file_is_not_used(tmp_path):
    p = tmp_path / "h.json"
    p.write_text(json.dumps({"source_url": None, "fetched_on": None, "status": "VERIFY",
                             "years": {"2026": [{"date": "2026-12-25", "description": "x"}]}}))
    h = bl.load_holidays(p)
    assert h["dates"] == {} and h["status"] == "disabled"
    doc = build(now=dt.datetime(2026, 12, 28, 7, 30, tzinfo=IST), asof=dt.date(2026, 12, 24), holidays=h)
    ps = doc["pipeline_status"]
    assert ps["expected_session"] == "2026-12-25" and ps["market_open"] is None        # old behaviour
    assert ps["sources"]["nse_holiday_calendar"]["status"] == "disabled"


def test_holiday_list_missing_next_year_is_stale():
    import frozen_config                                    # AUD-B-01: the list as on 11 Dec 2026 (no 2027 list)
    doc = build(now=dt.datetime(2027, 1, 5, 20, 0, tzinfo=IST), asof=dt.date(2027, 1, 5),
                holidays=frozen_config.holidays())
    st = doc["pipeline_status"]["sources"]["nse_holiday_calendar"]
    assert st["status"] == "stale" and "2027" in st["error"]


# ---- 3f quote date differs from history date ----
def test_quote_on_other_date_is_reported_not_compared():
    base = SyntheticNse(ASOF)

    def older_quote(url, payload, headers):
        status, h, body = base(url, payload, headers)
        if payload.get("method") == "tools/call" and payload["params"]["name"] == "get_bulk_quote":
            msg = json.loads(body)
            data = json.loads(msg["result"]["content"][0]["text"])
            for q in data["quotes"]:
                if q.get("symbol") == "SYNTH_ALPHA":
                    q["date"] = "2026-12-03"
            msg["result"]["content"][0]["text"] = json.dumps(data)
            body = json.dumps(msg)
        return status, h, body
    doc = build(post=older_quote, watch=[w for w in bl.load_watchlist(SAMPLES / "SYNTHETIC_ONLY_watchlist.csv")
                                         if w["symbol"] != "SYNTH_MISSING"])
    st = doc["pipeline_status"]["sources"]["nse_mcp_quotes"]
    assert st["status"] == "stale"
    assert "SYNTH_ALPHA: quote date 2026-12-03 vs history date 2026-12-04, not compared" in st["error"]
    assert rows(doc)["SYNTH_ALPHA"]["rank"] is not None
    ok = build(watch=[w for w in bl.load_watchlist(SAMPLES / "SYNTHETIC_ONLY_watchlist.csv")
                      if w["symbol"] != "SYNTH_MISSING"])
    assert ok["pipeline_status"]["sources"]["nse_mcp_quotes"] == {"status": "ok", "error": None}


# ---- 3c real-mode --out never touches the public file ----
def test_real_mode_out_elsewhere_leaves_website_file_untouched(tmp_path, monkeypatch, capsys):
    target = run_daily.REPO / "website" / "data" / "latest.json"
    before = (target.read_bytes(), target.stat().st_mtime_ns) if target.exists() else None
    # Step 3: the real mode reads the data-branch checkouts; here a SYNTHETIC store stands in for them
    from decision import synthetic
    from redflags import sources as rf_sources
    import costs_tax
    syn = synthetic.build_all(tmp_path / "branches", NOW, bl.load_holidays(), start_value=1_000_000,
                              costs=costs_tax.load_constants(), asof=ASOF)
    real_read_all = rf_sources.read_all
    monkeypatch.setattr(rf_sources, "read_all", lambda cfg, http=None: real_read_all(cfg, http=synthetic.official_http(NOW)))
    monkeypatch.setattr(bl, "fetch_navs", lambda codes, **k: ([], {}))      # no network in tests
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
