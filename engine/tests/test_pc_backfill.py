"""MB-5 (G042, G211): the PC bhavcopy backfill script and rights-issue price factors in the store.

Offline. Every bhavcopy file here is SYNTHETIC (made-up prices; only the HEADER rows follow NSE's two CM bhavcopy
formats as Claude knows them [Medium - not re-read from NSE on 17 Dec 2026]). The PNBHOUSING-shape rights numbers
are the raw bars quoted in engine/config/series_review.json (market-data bbf7a36); the face-value text in the
fixture purpose is SYNTHETIC (NSE's own text prints only the premium). Never market evidence."""
import socket
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from universe import backfill, pc_backfill, store  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "pc_backfill_synthetic"
LEGACY_FILE = FIX / "SYNTHETIC_cm05JUL2024bhav.csv"
UDIFF_FILE = FIX / "SYNTHETIC_BhavCopy_NSE_CM_0_0_0_20240708_F_0000.csv"


# =============================================================== G211: rights-issue factor (store)
def _bar(d, close, prev, open_=None):
    o = close if open_ is None else open_
    return {"date": d, "series": "EQ", "open": o, "high": max(o, close), "low": min(o, close), "close": close,
            "prev_close": prev, "volume": 1000.0, "traded_value": close * 1000.0}


def _pnb_raw():
    """PNBHOUSING 2023-04-05 shape (raw closes from the series_review.json evidence; other bars SYNTHETIC)."""
    return [_bar("2023-03-31", 538.00, 535.00), _bar("2023-04-03", 540.90, 538.00),
            _bar("2023-04-05", 463.15, 540.90, open_=447.05), _bar("2023-04-06", 465.00, 463.15)]


PNB_TEXT_WITH_FV = "Rights 29:54 @ Premium Rs 265/- (Face Value Rs 10/-)"     # SYNTHETIC: NSE prints no face value
PNB_TEXT_NSE = "Rights 29:54 @ Premium Rs 265/-"


def test_rights_text_is_parsed_strictly_not_any_text_with_the_word_right():
    for t in ("Rights 29:54 @ Premium Rs 265/-", "Rights Issue", "RIGHTS 1:4 @ Rs 20/-", "Right Issue Of Equity Shares",
              "Bonus 1:1/Rights 1:5 @ Rs 10/-", "Rights @ Rs 20/-", "Rights"):
        assert store.is_rights_text(t), t
    for t in ("Buy Back", "Demerger", "Scheme Of Arrangement - copyright transfer", "Rights Entitlement listing",
              "Demerger with rights to shareholders", "Interim Dividend - Rs 5 Per Share", None):
        assert not store.is_rights_text(t), t
    assert store.is_rights_event({"actionType": "RIGHTS", "purpose": "anything"})
    assert store.is_rights_event({"actionType": "OTHER", "purpose": "Rights 3:8 @ Premium Rs 267/-"})
    assert not store.is_rights_event({"actionType": "OTHER", "purpose": "Reduction of capital - rights of holders"})


def test_rights_terms_reads_ratio_and_issue_price_only_when_complete():
    t = store.rights_terms(PNB_TEXT_WITH_FV)
    assert (t["new"], t["held"], t["issue_price"], t["price_basis"]) == (29, 54, 275.0, "PREMIUM_PLUS_FACE_VALUE")
    t = store.rights_terms("Rights 1:4 @ Rs 20/-")
    assert (t["new"], t["held"], t["issue_price"], t["price_basis"]) == (1, 4, 20.0, "ISSUE_PRICE")
    t = store.rights_terms(PNB_TEXT_NSE)                     # premium only: issue price unknown, never guessed
    assert t["issue_price"] is None and "face_value" in t["missing"]
    t = store.rights_terms("Rights Issue")
    assert t["issue_price"] is None and "ratio" in t["missing"]
    assert store.rights_terms("Interim Dividend - Rs 5 Per Share") is None
    assert store.rights_terms("Rights 3:8 @ Premium Rs 267 FV Re 1")["issue_price"] == 268.0
    assert store.rights_terms("Rights 1:5 @ Premium of Rs 40/- Face Value of Rs 2")["issue_price"] == 42.0
    # review M-6: two different face values in one text (old and new) -> no issue price
    t = store.rights_terms("Rights 1:5 @ Premium Rs 40/- (Face Value Rs 10 split to Face Value Rs 2)")
    assert t["issue_price"] is None and any("face_value" in m for m in t["missing"])


def test_terp_function_pnbhousing_shape_is_about_0828_and_would_leave_no_residual():
    """The PURE TERP function (not called by the store - flag-only ruling): 29:54 rights at premium 265 + face value
    10 (as given in the fixture text) -> TERP (54 x 540.90 + 29 x 275) / 83 = 448.00, factor 0.8282; with that factor
    the ex-date would show no residual (close 463.15 vs 448.00 -> +3.4%)."""
    raw = _pnb_raw()
    ev = [{"exDate": "2023-04-05", "actionType": "OTHER", "purpose": PNB_TEXT_WITH_FV}]
    events, rows = store.rights_factor_events(raw, ev)
    assert len(events) == 1 and events[0]["actionType"] == "RIGHTS_PRICE_FACTOR"
    assert events[0]["factor"] == pytest.approx(0.8282, abs=0.0005)
    assert rows[0]["status"] == "ADJUSTED" and rows[0]["terp"] == pytest.approx(448.00, abs=0.01)
    assert store.residuals(raw, events, ev) == []


def test_store_applies_no_rights_factor_and_flags_every_rights_ex_date(tmp_path, monkeypatch):
    """Lead's ruling (MB-5 review): flag-only. Even a text with every input (ratio, premium, face value) gets no
    factor: prices unchanged, nothing in price_factors, RIGHTS_UNADJUSTED <date> flagged; the store never calls the
    TERP function."""
    monkeypatch.setattr(store, "rights_factor_events", lambda *a, **k: (_ for _ in ()).throw(AssertionError("called")))
    raw = _pnb_raw()
    for text in (PNB_TEXT_WITH_FV, PNB_TEXT_NSE):
        entry = {}
        acts = [{"exDate": "2023-04-05", "actionType": "OTHER", "purpose": text, "adjustmentFactor": 1.0}]
        backfill._adjusted(tmp_path, "PNBX", raw, acts, entry, {"checked_from": raw[0]["date"]}, raw[-1]["date"])
        assert "RIGHTS_UNADJUSTED 2023-04-05" in entry["flags"]
        assert "CA_RESIDUAL_ABOVE_12PCT 2023-04-05" in entry["flags"]          # the fall stays unadjusted
        assert store.read_bars(store.adj_path(tmp_path, "PNBX"))[1]["close"] == 540.90
        assert not entry["corporate_actions"].get("price_factors")
        assert entry["corporate_actions"]["rights"] == [{"ex_date": "2023-04-05", "status": "UNADJUSTED",
                                                         "purpose": text}]


def test_every_rights_ex_date_is_flagged_not_only_residuals_above_12pct(tmp_path):
    """A small rights (fall far below 12%) is flagged all the same; a non-rights OTHER text is not."""
    raw = [_bar("2026-03-05", 100.0, 100.0), _bar("2026-03-06", 99.0, 100.0), _bar("2026-03-09", 99.0, 99.0)]
    acts = [{"exDate": "2026-03-06", "actionType": "OTHER", "purpose": "Rights 1:10 @ Premium Rs 95/-",
             "adjustmentFactor": 1.0},
            {"exDate": "2026-03-09", "actionType": "OTHER", "purpose": "Buy Back", "adjustmentFactor": 1.0}]
    entry = {}
    backfill._adjusted(tmp_path, "SMALL", raw, acts, entry, {"checked_from": raw[0]["date"]}, raw[-1]["date"])
    assert entry["flags"] == ["RIGHTS_UNADJUSTED 2026-03-06"]


def test_decision_cash_adjustment_still_reads_a_rights_issue_the_store_flags(tmp_path):
    """Review I-2 / M-5: with flag-only, the live stop-loss reader keeps reading an exact-price rights issue
    (actionType RIGHTS) - the browser still gets its CASH_EVENT_FACTOR - because the store put no date in
    price_factors."""
    from decision import prices
    raw = [_bar("2026-03-05", 100.0, 100.0), _bar("2026-03-06", 90.0, 100.0)]
    acts = [{"exDate": "2026-03-06", "actionType": "RIGHTS", "purpose": "Rights 1:4 @ Rs 20/-", "adjustmentFactor": 1.0},
            {"exDate": "2026-03-06", "actionType": "DIVIDEND", "purpose": "Dividend - Rs 5 Per Share",
             "adjustmentFactor": 1.0}]
    entry = {}
    backfill._adjusted(tmp_path, "RX", raw, acts, entry, {"checked_from": raw[0]["date"]}, raw[-1]["date"])

    class PS:
        def raw(self, sym):
            return raw
    out = prices.cash_adjustments(PS(), "RX", entry)
    kinds = {(r["kind"], r["factor"]) for r in out["read"]}
    assert any(k == "RIGHTS" and abs(f - 0.84) < 1e-6 for k, f in kinds)
    assert any(k == "DIVIDEND" for k, _ in kinds)                              # the same-day dividend is kept


def test_rights_exact_price_and_no_discount_and_missing_bars():
    raw = [_bar("2026-03-05", 100.0, 100.0), _bar("2026-03-06", 90.0, 100.0)]
    ev, rows = store.rights_factor_events(raw, [{"exDate": "2026-03-06", "actionType": "RIGHTS",
                                                 "purpose": "Rights 1:4 @ Rs 20/-"}])
    assert ev[0]["factor"] == pytest.approx((4 * 100 + 1 * 20) / 5 / 100)          # 0.84
    # issue price at or above the T-1 close: the rights take nothing off the price -> no factor, no flag
    ev, rows = store.rights_factor_events(raw, [{"exDate": "2026-03-06", "actionType": "RIGHTS",
                                                 "purpose": "Rights 1:4 @ Rs 120/-"}])
    assert ev == [] and rows[0]["status"] == "NO_DISCOUNT"
    # the ex-date bar's own previous close does not join the T-1 close (a lost session between): no factor
    gap = [_bar("2026-03-05", 100.0, 100.0), _bar("2026-03-06", 90.0, 97.0)]
    ev, rows = store.rights_factor_events(gap, [{"exDate": "2026-03-06", "actionType": "RIGHTS",
                                                 "purpose": "Rights 1:4 @ Rs 20/-"}])
    assert ev == [] and rows[0]["status"] == "UNADJUSTED" and "adjacent" in rows[0]["reason"]
    # two different texts for one ex-date: ambiguous -> unadjusted
    ev, rows = store.rights_factor_events(raw, [{"exDate": "2026-03-06", "purpose": "Rights 1:4 @ Rs 20/-"},
                                                {"exDate": "2026-03-06", "purpose": "Rights 1:5 @ Rs 20/-"}])
    assert ev == [] and rows[0]["status"] == "UNADJUSTED"
    # outside the stored bars: nothing to adjust, nothing listed
    assert store.rights_factor_events(raw, [{"exDate": "2026-04-01", "purpose": "Rights 1:4 @ Rs 20/-"}]) == ([], [])


# =============================================================== G042: bhavcopy parsing
def test_legacy_fixture_maps_to_store_columns_and_eq_wins_over_bond_series():
    """NTPC-style collision: the same symbol and date carries an EQ row and a bond (N-series) row; NSE's MCP kept
    the bond row (SOURCE_SERIES_COLLISION). The bhavcopy holds both; the store's own series rule keeps EQ."""
    day = pc_backfill.read_path(LEGACY_FILE)[0]
    assert day["format"] == "LEGACY_CM_BHAVCOPY" and day["date"] == "2024-07-05"
    bars = pc_backfill.pick_bars(day["rows"])
    ntpc = bars["NTPC"]
    assert ntpc == {"date": "2024-07-05", "series": "EQ", "open": 100.5, "high": 102.0, "low": 99.5, "close": 101.25,
                    "prev_close": 100.0, "volume": 12345.0, "traded_value": 1249931.25}
    assert set(ntpc) == set(store.RAW_COLUMNS)
    assert "BLKONLY" not in bars                          # a block-deal (BL) row alone is not a session bar
    assert bars["BEONLY"]["series"] == "BE"               # a normal-market series other than EQ is kept (store rule)


def test_udiff_fixture_maps_to_store_columns_and_eq_wins_over_bond_series():
    day = pc_backfill.read_path(UDIFF_FILE)[0]
    assert day["format"] == "UDIFF_CM_BHAVCOPY" and day["date"] == "2024-07-08"
    ntpc = pc_backfill.pick_bars(day["rows"])["NTPC"]
    assert ntpc == {"date": "2024-07-08", "series": "EQ", "open": 101.0, "high": 103.0, "low": 100.75, "close": 102.5,
                    "prev_close": 101.25, "volume": 23456.0, "traded_value": 2404240.0}


def test_store_csv_bytes_equal_the_mcp_bar_of_the_same_numbers():
    """The bar from a bhavcopy row writes exactly the bytes the MCP bar of the same numbers writes."""
    b = pc_backfill.pick_bars(pc_backfill.read_path(LEGACY_FILE)[0]["rows"])["NTPC"]
    mcp = store.bars_from_mcp([{"date": "2024-07-05", "series": "EQ", "open": 100.5, "high": 102.0, "low": 99.5,
                                "close": 101.25, "prevClose": 100.0, "volume": 12345,
                                "totalTradedValue": 1249931.25}])
    assert store.to_csv_bytes([b], store.RAW_COLUMNS) == store.to_csv_bytes(mcp, store.RAW_COLUMNS)


def test_format_is_detected_by_the_header_row_never_by_the_file_name(tmp_path):
    p = tmp_path / "BhavCopy_NSE_CM_0_0_0_20240705_F_0000.csv"         # UDiFF-style name, legacy content
    p.write_bytes(LEGACY_FILE.read_bytes())
    assert pc_backfill.read_path(p)[0]["format"] == "LEGACY_CM_BHAVCOPY"


def test_unknown_header_is_refused_and_the_header_seen_is_printed(tmp_path):
    text = LEGACY_FILE.read_text().replace("TOTTRDVAL", "TOTTRDVALUE", 1)
    p = tmp_path / "cm05JUL2024bhav.csv"
    p.write_text(text)
    with pytest.raises(pc_backfill.BhavcopyError) as ei:
        pc_backfill.read_path(p)
    assert "TOTTRDVALUE" in str(ei.value) and "header" in str(ei.value).lower()


def test_one_file_with_two_dates_is_refused(tmp_path):
    text = LEGACY_FILE.read_text().rstrip("\n").splitlines()
    text.append(text[1].replace("05-JUL-2024", "04-JUL-2024"))
    p = tmp_path / "x.csv"
    p.write_text("\n".join(text) + "\n")
    with pytest.raises(pc_backfill.BhavcopyError, match="dates"):
        pc_backfill.read_path(p)


def test_zip_files_are_read_without_extracting(tmp_path):
    z = tmp_path / "cm05JUL2024bhav.csv.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("cm05JUL2024bhav.csv", LEGACY_FILE.read_text())
    days = pc_backfill.read_path(z)
    assert len(days) == 1 and days[0]["date"] == "2024-07-05" and days[0]["file"].endswith("cm05JUL2024bhav.csv")


def test_the_script_makes_no_network_call(tmp_path, monkeypatch):
    """No network at all: reading files and planning must work with sockets blocked."""
    def boom(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(socket, "socket", boom)
    monkeypatch.setattr(socket, "create_connection", boom)
    assert pc_backfill.read_path(UDIFF_FILE)[0]["rows"]
    src = (Path(pc_backfill.__file__)).read_text()
    for bad in ("urllib.request", "http.client", "requests", "NseMcpClient", "Fetcher("):
        assert bad not in src


def test_verify_report_lists_every_rights_ex_date_for_review(tmp_path):
    """Ruling 5: RIGHTS_UNADJUSTED has no live or backtest consumer yet (a recorded choice for Jay); the store's
    verify report lists every such date so the D15 human review sees them."""
    raw = [_bar("2026-03-05", 100.0, 100.0), _bar("2026-03-06", 99.0, 100.0)]
    entry = {"status": "ok", "first_date": raw[0]["date"], "last_date": raw[-1]["date"], "rows": 2}
    acts = [{"exDate": "2026-03-06", "actionType": "OTHER", "purpose": "Rights 1:10 @ Premium Rs 95/-",
             "adjustmentFactor": 1.0}]
    store.write_gz(store.raw_path(tmp_path, "RSYM"), store.to_csv_bytes(raw, store.RAW_COLUMNS))
    backfill._adjusted(tmp_path, "RSYM", raw, acts, entry, {"checked_from": raw[0]["date"]}, raw[-1]["date"])
    store.save_json(tmp_path / "manifest.json", {"symbols": {"RSYM": entry}})
    rep = backfill.verify(tmp_path, ["RSYM"], None)
    assert rep["rights_unadjusted"]["count"] == 1
    assert rep["rights_unadjusted"]["rows"] == [{"symbol": "RSYM", "ex_date": "2026-03-06", "status": "UNADJUSTED",
                                                 "purpose": "Rights 1:10 @ Premium Rs 95/-"}]
