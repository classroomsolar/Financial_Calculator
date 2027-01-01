"""Check 2 fixes in engine/run_daily.py at publish time. SYNTHETIC data only.

AR-E19 (part 2): a validator FAIL whose every error touches only an OPTIONAL DISPLAY field (sector_trend, case_against,
filing_match, live_prices) drops those fields with a WARNING line and validates again; any other error still fails
the run with no latest.json written.
AR-W18: price_history.json never sits beside a latest.json of another data date - deleted before each write and on
any fault, and removed at publish when its data_asof differs from latest.json's.
"""
from __future__ import annotations

import copy
import datetime as dt
import json

import pytest

import decision_helpers as H
import run_daily
import validate_latest_json as V
from decision import todays_list as tl

NOW = dt.datetime(2026, 12, 7, 10, 35, tzinfo=H.IST)


@pytest.fixture(scope="module")
def res(tmp_path_factory):
    e = H.env(tmp_path_factory.mktemp("publish_env"), now=NOW)
    r = H.run(e, now=NOW, mode="morning", clock=lambda: NOW)
    assert r["doc"]["todays_list"]["buy"] and V.validate(r["doc"], "2.1") == []
    return r


def _rehash(doc):
    doc["todays_list"]["list_hash"] = tl.recompute_hash(doc["todays_list"])
    return doc


def _bad_sector_trend(doc):
    """A published sector_trend whose state disagrees with its own numbers (the AR-E19 symptom). UP, not FALLING: since BL-2
    (D196) a BUY row with a falling sector is a core error, never only a display error."""
    r = doc["todays_list"]["buy"][0]
    r["sector_trend"] = {"state": "UP", "tag": None, "kind": "INDEX", "index": "Nifty Auto", "basis": "b",
                         "close": 100.0, "average": 100.0, "average_prev": 100.0, "sessions": 70,
                         "date": doc["data_asof"], "source": "SYNTHETIC store", "reason": None}
    return _rehash(doc)


def _broken_action(doc):
    """A core error: an action row without its reason."""
    doc["actions"][0]["reason"] = ""
    return doc


def _main(res, tmp_path, monkeypatch, tamper):
    """run_daily.main (real mode, output in tmp_path) on the fixture's doc after `tamper`; pipeline.run is replaced so
    nothing is read from or written to a data folder (no ledger events, no side files)."""
    doc = tamper(copy.deepcopy(res["doc"]))
    fake = {"doc": doc, "red_flags_doc": res.get("red_flags_doc"), "ledger_events": [], "side_files": {},
            "notes": [], "archive_root": None, "archive_files": {}}
    monkeypatch.setattr(run_daily.pipeline, "run", lambda **kw: fake)
    out = tmp_path / "latest.json"
    rc = run_daily.main(["--mode", "evening", "--now", NOW.isoformat(), "--out", str(out)])
    return rc, out


# ---------------------------------------------------------------- AR-E19 part 2
def test_classify_names_each_display_field_and_leaves_core_errors_unnamed():
    c = run_daily.display_field_of
    assert c("FAIL todays_list row X: sector_trend: state FALLING but close 100.0 ... give FLAT") == "sector_trend"
    assert c("FAIL todays_list.watch X: sector_trend only on BUY candidates (G166)") == "sector_trend"
    assert c("FAIL todays_list row X: case_against SECTOR_AGAINST -1.0 without a sector_trend tag") == "case_against"
    assert c("FAIL todays_list row X: case_against_skipped: each entry needs a known code") == "case_against"
    assert c("FAIL todays_list.buy X: no case_against while rules.case_against is set") == "case_against"
    assert c("FAIL red_flags[0] X: filing_ref must be null when filing_match is NONE") == "filing_match"
    assert c("FAIL stock_news X company_news[0]: filing_match_reason only with NONE") == "filing_match"
    assert c("FAIL live_prices.prices X: quote too old - a stale price is never published as live") == "live_prices"
    assert c("FAIL contract $.live_prices.status: 'X' not in [...]") == "live_prices"
    assert c("FAIL contract $.todays_list.buy[0].sector_trend.state: 'X' not in [...]") == "sector_trend"
    assert c("FAIL actions[0] X needs rule, reason and evidence") is None
    assert c("FAIL todays_list.list_hash does not match its content") is None
    assert c("FAIL todays_list row X: BUY with a confirmed red flag") is None


def test_only_a_display_error_drops_the_field_and_publishes(res, tmp_path, monkeypatch, capsys):
    """(a) the only error is a sector_trend mismatch -> latest.json written without sector_trend, WARNING names it."""
    assert any("sector_trend" in e for e in V.validate(_bad_sector_trend(copy.deepcopy(res["doc"])), "2.1"))
    rc, out = _main(res, tmp_path, monkeypatch, _bad_sector_trend)
    text = capsys.readouterr().out
    assert rc == 0 and out.exists(), text
    doc = json.loads(out.read_text(encoding="utf-8"))
    t = doc["todays_list"]
    assert all("sector_trend" not in r for r in t["buy"] + t["watch"])
    assert "sector_trend" not in (t.get("rules") or {})
    assert t["list_hash"] == tl.recompute_hash(t)
    assert doc["pipeline_status"]["sources"]["sector_trend"]["status"] == "failed"
    assert V.validate(doc, "2.1") == []
    warn = [ln for ln in text.splitlines() if ln.startswith("WARNING optional display field sector_trend dropped")]
    assert warn and "give FLAT" in warn[0], text
    assert text.rstrip().splitlines()[-1].startswith("PASS ")


def test_a_core_error_still_writes_nothing(res, tmp_path, monkeypatch, capsys):
    """(b) a broken action row -> exit 1, no latest.json (as before AR-E19)."""
    rc, out = _main(res, tmp_path, monkeypatch, _broken_action)
    text = capsys.readouterr().out
    assert rc == 1 and not out.exists()
    assert "needs rule, reason and evidence" in text and "dropped" not in text


def test_a_core_error_mixed_with_a_display_error_still_fails(res, tmp_path, monkeypatch, capsys):
    """(c) a core error beside a display error -> nothing dropped, exit 1, no latest.json."""
    rc, out = _main(res, tmp_path, monkeypatch, lambda d: _bad_sector_trend(_broken_action(d)))
    text = capsys.readouterr().out
    assert rc == 1 and not out.exists()
    assert "needs rule, reason and evidence" in text and "sector_trend" in text and "dropped" not in text


def test_drop_display_fields_cascades_and_recomputes_the_hash(res):
    """Dropping sector_trend leaves a grade whose sector check has no trend behind it: that is a setup_grade error, so the
    next round drops the grade too (display only); the final doc passes the full validator."""
    doc = copy.deepcopy(res["doc"])
    r = doc["todays_list"]["buy"][0]
    asof = doc["data_asof"]
    assert r["sector_trend"]["state"] == "UP" and r["setup_grade"]["checks"]["sector"]["state"] == "PASS"
    r["sector_trend"] = {"state": "UP", "tag": None, "kind": "INDEX", "index": "Nifty Auto", "basis": "b",
                         "close": 110.0, "average": 99.8, "average_prev": 107.0, "sessions": 70, "date": asof,
                         "source": "SYNTHETIC store", "reason": None}       # state UP on numbers that give FLAT
    _rehash(doc)
    errors, lines = run_daily.publish_gate(doc)
    assert errors == []
    assert any("sector_trend dropped" in ln for ln in lines) and not any("case_against dropped" in ln for ln in lines)
    t = doc["todays_list"]
    assert all("sector_trend" not in x for x in t["buy"] + t["watch"]) and all("case_against" in x for x in t["buy"])
    # DH-4: the grade re-derived from the dropped fields is dropped too (display only), never a core error
    assert any("setup_grade dropped" in ln for ln in lines)
    assert all("setup_grade" not in x for x in t["buy"] + t["watch"]) and "setup_grade" not in t["rules"]
    assert V.validate(doc, "2.1") == []


def test_live_prices_and_filing_match_are_droppable(res):
    doc = copy.deepcopy(res["doc"])
    doc["live_prices"] = {"status": "NOPE"}
    doc["pipeline_status"]["sources"]["live_prices"] = {"status": "ok", "error": None, "asof": None}
    rf = next((x for x in doc.get("red_flags") or [] if isinstance(x, dict)), None)
    if rf is not None:
        rf.update(filing_match="NONE", filing_ref={"feed": "x"}, filing_match_reason="nope")
    errors, lines = run_daily.publish_gate(doc)
    assert errors == [] and "live_prices" not in doc
    assert doc["pipeline_status"]["sources"]["live_prices"]["status"] == "failed"
    assert any("live_prices dropped" in ln for ln in lines)
    if rf is not None:
        assert not any(k in rf for k in ("filing_match", "filing_ref", "filing_match_reason"))
        assert any("filing_match dropped" in ln for ln in lines)


def test_a_clean_doc_passes_untouched(res):
    doc = copy.deepcopy(res["doc"])
    assert run_daily.publish_gate(doc) == ([], []) and doc == res["doc"]


def test_optional_display_fields_constant_cites_the_audit():
    assert set(run_daily.OPTIONAL_DISPLAY_FIELDS) == {"sector_trend", "case_against", "filing_match", "live_prices",
                                                      "nse_tick_size", "order_helpers", "month_end_closes", "mf_review",
                                                      "setup_grade",      # DH-4 (G167)
                                                      "new_mark",         # BL-2 (D195)
                                                      "market_context",   # MG-2 (G114)
                                                      # audit 02-9 / 02-12: facts next to the list (each one is
                                                      # exercised in test_validator_mutations.py)
                                                      "scorecard", "call_levels", "mf_navs", "paper_clock",
                                                      "peak_staircase", "headline_link", "news_basis", "filings_basis",
                                                      "weekly_ranks",     # P12-2 (D250), test_audit_1_step_7.py
                                                      "tax_constants", "honesty", "hard_rules", "unknown_section", "one_value"}
    src = (H.ENGINE / "run_daily.py").read_text(encoding="utf-8")
    i = src.index("OPTIONAL_DISPLAY_FIELDS =")
    assert "AR-E19" in src[max(0, i - 600):i] and "Check 2" in src[max(0, i - 600):i]


def test_malformed_order_helper_data_and_month_end_block_are_dropped_and_the_list_publishes(res):
    """DH-2b (lead review I1): a validator error on the order-helper fields, the month-end block or the tick table
    drops only them (WARNING line each); the doc then passes the full validator."""
    doc = copy.deepcopy(res["doc"])
    t = doc["todays_list"]
    assert t["buy"] and "month_end_closes" in doc
    r = t["buy"][0]
    r["lows_10"] = [1.0] * 9                                       # one low short
    r["nse_tick"] = {"tick": 0.37}                                 # no source, no basis
    r.pop("order_helper_skipped", None)
    sym = next(iter(doc["month_end_closes"]["symbols"]))
    doc["month_end_closes"]["symbols"][sym]["c"].reverse()         # months not increasing
    doc["tax_constants"]["values"]["nse_tick_size"] = {"value": {"bands": "x"}, "effective_from": "2025-04-15",
                                                       "status": "VERIFIED", "source": "s", "review_by": "2027-06-17",
                                                       "expired": "no"}
    _rehash(doc)
    errors, lines = run_daily.publish_gate(doc)
    assert errors == [], errors[:3]
    for f in ("order_helpers", "month_end_closes", "nse_tick_size"):
        assert any(f"{f} dropped" in ln for ln in lines), (f, lines)
    assert "month_end_closes" not in doc and "nse_tick_size" not in doc["tax_constants"]["values"]
    assert all(not {"lows_10", "atr14", "store_date", "nse_tick", "order_helper_skipped"} & set(x)
               for x in t["buy"] + t["watch"]) and "order_helpers" not in t["rules"]
    st = doc["pipeline_status"]["sources"]
    assert st["order_helpers"]["status"] == "failed" and st["month_end_closes"]["status"] == "failed"
    assert V.validate(doc, "2.1") == []


def test_public_files_are_never_written_with_nan(tmp_path):
    """Audit 02-3: Python writes NaN, a browser refuses the file. A public (compact) file raises before the old file is
    replaced; the private ledger side files keep their format."""
    p = tmp_path / "latest.json"
    p.write_text("old", encoding="utf-8")
    with pytest.raises(ValueError):
        run_daily._write_json(p, {"close": float("nan")}, compact=True)
    assert p.read_text(encoding="utf-8") == "old"
    run_daily._write_json(p, {"close": 1.5}, compact=True)
    assert json.loads(p.read_text(encoding="utf-8")) == {"close": 1.5}


def test_a_misread_price_and_an_own_holding_sentence_never_stop_the_list(tmp_path):
    """Lead, 22 Dec 2026: a stock call read as 'target 25,00,00,000' and a summary or headline that says 'I have 5,000
    shares' come from the papers, so they go through the real run: the sentence is redacted before the validator, the
    one price is left out with a WARNING, a macro flow figure stays text, and the list is published."""
    from decision import pipeline
    e = H.env(tmp_path, now=NOW)
    f = next(p for p in (e["news"]).rglob("facts_2026-12-07.json"))
    d = json.loads(f.read_text(encoding="utf-8"))
    d["items"]["stock_calls"][0]["derived"]["target"] = {"parse": "SINGLE", "value": 250000000}
    d["items"]["stock_calls"][0]["fact"]["summary"] = "He says I have 5,000 shares of X and the target is far away."
    d["items"]["company_news"][0]["fact"]["summary"] = "The owner said we hold 7,500 shares and call 98765-43210 for more."
    d["items"]["macro_figures"][0]["fact"].update(name="FII net flow", value_text="250000000 rupees")
    f.write_text(json.dumps(d), encoding="utf-8")
    doc = H.run(e, now=NOW, mode="morning", clock=lambda: NOW)["doc"]
    call = next(v for v in doc["newspaper_views"] if v["kind"] == "STOCK_CALL" and v["target"] is not None)
    assert call["target"] == 250000000                                     # it really reached the file
    errors, lines = run_daily.publish_gate(doc)
    assert errors == [], errors[:3]
    assert call["target"] is None and any("one_value dropped" in ln for ln in lines)
    text = json.dumps(doc)
    assert "5,000 shares" not in text and "7,500 shares" not in text and "43210" not in text and "[removed]" in text
    assert "250000000" not in text and doc["todays_list"]["buy"]
    # the headline route: redacted, the row stays
    rows = [{"title": "I have 5,000 shares of X, says investor", "link": "https://x.example/a", "source": "ET",
             "published_ist": "2026-12-07T09:00:00+05:30"}]
    mp = pytest.MonkeyPatch()
    mp.setattr(pipeline.news_feeds, "news_rows", lambda _doc: rows)
    try:
        got = pipeline._headline_rows({"date": "2026-12-07"})
    finally:
        mp.undo()
    assert [r["title"] for r in got] == ["[removed] of X, says investor"]


def test_one_bad_fund_nav_leaves_the_others(res):
    doc = copy.deepcopy(res["doc"])
    good = {**doc["mf_navs"][0], "scheme_code": "100002"}
    doc["mf_navs"] = [{**doc["mf_navs"][0], "nav": -1.0}, good]
    errors, lines = run_daily.publish_gate(doc)
    assert errors == [] and doc["mf_navs"] == [good] and any("mf_navs dropped" in ln for ln in lines)


# ---------------------------------------------------------------- AR-W18
def _old_price_history(tmp_path, asof="2026-12-01"):
    p = tmp_path / "price_history.json"
    p.write_text(json.dumps({"schema": "price-history-1.0", "data_asof": asof, "price_history": {}}), encoding="utf-8")
    return p


def test_a_bad_doc_removes_the_old_price_history_file(res, tmp_path, monkeypatch):
    """AR-W18: before, write_side() with a bad doc said 'not written' and the old file (data_asof
    2026-12-01) stayed beside the new latest.json."""
    old = _old_price_history(tmp_path)
    bad = copy.deepcopy(res["doc"])
    sym = next(iter(bad["price_history"]["closes"]))
    bad["price_history"]["closes"][sym] = bad["price_history"]["closes"][sym][:-1]   # one close short
    line = run_daily.write_side(tmp_path / "latest.json", bad, "price_history")
    assert line.startswith("WARNING price_history.json not written") and not old.exists()
    # a write fault: the same
    _old_price_history(tmp_path)

    def boom(*a, **k):
        raise OSError("SYNTHETIC disk full")
    monkeypatch.setattr(run_daily, "_write_json", boom)
    line = run_daily.write_side(tmp_path / "latest.json", res["doc"], "price_history")
    assert line.startswith("WARNING price_history.json not written") and not old.exists()


def test_a_good_doc_replaces_the_old_price_history_file(res, tmp_path):
    old = _old_price_history(tmp_path)
    run_daily.write_side(tmp_path / "latest.json", res["doc"], "price_history")
    assert json.loads(old.read_text(encoding="utf-8"))["data_asof"] == res["doc"]["data_asof"]


def test_publish_check_removes_a_price_history_of_another_data_date(res, tmp_path):
    out = tmp_path / "latest.json"
    p = _old_price_history(tmp_path)
    line = run_daily.check_side_asof(out, res["doc"], "price_history")
    assert line.startswith("WARNING price_history.json removed") and "2026-12-01" in line and not p.exists()
    p = _old_price_history(tmp_path, asof=res["doc"]["data_asof"])
    assert run_daily.check_side_asof(out, res["doc"], "price_history") is None and p.exists()
    p.write_text("{not json", encoding="utf-8")                                       # unreadable -> removed too
    assert run_daily.check_side_asof(out, res["doc"], "price_history").startswith("WARNING") and not p.exists()
    assert run_daily.check_side_asof(out, res["doc"], "price_history") is None                # no file: nothing to say


def test_run_daily_never_publishes_beside_a_stale_price_history(res, tmp_path, monkeypatch, capsys):
    """End to end: the price-history write fails -> latest.json is written and the old file is gone."""
    old = _old_price_history(tmp_path)
    monkeypatch.setattr(run_daily.latest21, "price_history_doc", lambda d: (_ for _ in ()).throw(OSError("SYNTHETIC")))
    rc, out = _main(res, tmp_path, monkeypatch, lambda d: d)
    assert rc == 0 and out.exists() and not old.exists()
    assert "WARNING price_history.json not written" in capsys.readouterr().out


def test_path_inside_a_todays_list_row_is_scrubbed_and_the_list_still_publishes(res):
    """Audit Q1B I1: the path scrub runs before validation; it used to leave todays_list.list_hash stale, so one
    exception text with a path in a row blocked the whole list. The hash is recomputed after the scrub."""
    doc = copy.deepcopy(res["doc"])
    r = (doc["todays_list"]["buy"] or doc["todays_list"]["watch"])[0]
    r["reason"] = str(r.get("reason") or "x") + " (FileNotFoundError: No such file: '/tmp/tmpab12/sector.json')"
    _rehash(doc)
    errors, lines = run_daily.publish_gate(doc)
    assert errors == [] and any("absolute file path" in ln for ln in lines)
    assert "/tmp/tmpab12" not in json.dumps(doc) and "<path>" in json.dumps(doc["todays_list"])
    assert doc["todays_list"]["list_hash"] == tl.recompute_hash(doc["todays_list"])
    st_tl = ((doc.get("pipeline_status") or {}).get("sources") or {}).get("todays_list")
    if isinstance(st_tl, dict) and "list_hash" in st_tl:
        assert st_tl["list_hash"] == doc["todays_list"]["list_hash"]


def test_a_url_with_a_path_in_its_query_survives_the_scrub(res):
    """Audit Q1B M1: '?u=/home/x' inside a link is not a runner path; the scrub leaves a URL untouched."""
    doc = copy.deepcopy(res["doc"])
    r = (doc["todays_list"]["buy"] or doc["todays_list"]["watch"])[0]
    url = "https://example.com/go?u=/home/x&v=/tmp/y"
    r["reason"] = "see " + url + " for detail"
    _rehash(doc)
    errors, lines = run_daily.publish_gate(doc)
    assert errors == [], errors
    assert url in json.dumps(doc["todays_list"])
    assert not any("absolute file path" in ln for ln in lines)
    d = {"t": url + " and /tmp/z/file.json"}
    assert V.scrub_absolute_paths(d, "/nonexistent-root") == 1
    assert url in d["t"] and "/tmp/z" not in d["t"]
