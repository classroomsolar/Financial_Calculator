"""Step 2A: niftyindices constituent lists (constituents.py) and the industry map (classify.py).
Offline. SYNTHETIC_* fixtures are made up; REAL_HEAD_* is the real file's header and first rows."""
import csv
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from universe import classify, constituents  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "universe"
CFG = Path(__file__).resolve().parents[1] / "config" / "universe"


def synthetic_rows():
    return constituents.parse((FIX / "SYNTHETIC_ind_list.csv").read_bytes())


# ---------------- constituents ----------------
def test_real_header_and_rows_parse():
    rows = constituents.parse((FIX / "REAL_HEAD_ind_nifty500list_2026-12-07.csv").read_bytes())
    assert len(rows) == 6
    assert rows[0]["symbol"] == "360ONE" and rows[0]["nifty_industry"] == "Financial Services"
    v = constituents.validate(rows)
    assert v["ok"], v["problems"]


def test_bom_and_crlf_accepted():
    data = ("﻿Company Name,Industry,Symbol,Series,ISIN Code\r\nA Ltd.,Power,AAA,EQ,INE000A01011\r\n").encode()
    rows = constituents.parse(data)
    assert rows[0]["symbol"] == "AAA"


@pytest.mark.parametrize("text, msg", [
    ("<!DOCTYPE html><html>blocked</html>", "HTML"),
    ("Company,Industry,Symbol,Series,ISIN\nA,B,C,EQ,INE000A01011\n", "unexpected header"),
    ("", "empty"),
    ("Company Name,Industry,Symbol,Series,ISIN Code\nA Ltd.,Power,AAA,EQ\n", "cells"),
])
def test_bad_files_refused(text, msg):
    with pytest.raises(constituents.ConstituentError, match=msg):
        constituents.parse(text.encode())


def test_validate_catches_duplicates_bad_isin_and_count():
    rows = synthetic_rows()
    rows.append(dict(rows[0], line=99))                      # duplicate symbol and ISIN
    rows.append({"company_name": "X", "nifty_industry": "Power", "symbol": "XX", "series": "EQ",
                 "isin": "US0000000001", "line": 100})       # not an Indian ISIN
    v = constituents.validate(rows, min_rows=480, max_rows=520)
    text = " ".join(v["problems"])
    assert not v["ok"]
    assert "duplicate symbol ALPHABANK" in text and "duplicate ISIN" in text
    assert "not a 12-character Indian ISIN" in text and "expected 480..520" in text


def test_non_ine_indian_isin_is_a_note_not_a_rejection():
    rows = synthetic_rows()
    rows[0]["isin"] = "INF000A01011"
    v = constituents.validate(rows)
    assert v["ok"] and any("does not start with INE" in n for n in v["notes"])


def test_manifest_fields():
    data = (FIX / "SYNTHETIC_ind_list.csv").read_bytes()
    m = constituents.manifest(data, constituents.parse(data), source_url="https://example.invalid/x.csv",
                              retrieved_how="test", retrieved_at_ist="2026-12-07T10:00:00+05:30", file_name="x.csv")
    assert m["rows"] == 8 and m["sha256"] == constituents.sha256(data) and m["columns"] == constituents.EXPECTED_HEADER


def test_fetch_all_records_each_list_and_never_raises(tmp_path):
    good = (FIX / "SYNTHETIC_ind_list.csv").read_bytes()

    def fake_get(url):
        if "nifty500" in url:
            return 200, good
        if "Insurance" in url:
            return 200, b"<html>blocked</html>"
        raise constituents.net.HttpError(f"{url}: HTTP 403")

    log = constituents.fetch_all(tmp_path, request=fake_get, now=constituents.dt.datetime(2026, 12, 18, 10, 0, tzinfo=constituents.IST))
    assert log["lists"]["nifty500"]["status"] == "ok" and (tmp_path / "ind_nifty500list.csv").read_bytes() == good
    assert log["lists"]["nifty_insurance"]["status"] == "failed" and "HTML" in log["lists"]["nifty_insurance"]["error"]
    assert log["lists"]["nifty_bank"]["status"] == "failed"
    assert json.loads((tmp_path / "fetch_log.json").read_text())["user_agent"].startswith("Financial_Calculator")


def test_sources_config_urls_are_niftyindices_only():
    src = constituents.load_sources()
    for k, spec in src["lists"].items():
        assert spec["url"].startswith("https://www.niftyindices.com/IndexConstituent/"), k
        assert "page_url" in spec


# ---------------- classification ----------------
def test_guideline_structure_counts_match_the_pdf():
    s = classify.load_structure()
    doc = s["doc"]
    assert doc["counts_in_this_file"] == {"macro_economic_sectors": 12, "sectors": 22, "industries": 59,
                                          "basic_industries": 197}
    assert s["sector_macro"]["Capital Goods"] == "Industrials"
    assert s["aliases"]["Oil Gas & Consumable Fuels"] == "Oil, Gas & Consumable Fuels"


def _lists(**members):
    src = constituents.load_sources()["lists"]
    return {k: {"spec": src[k], "symbols": set(v), "file": src[k]["url"].rsplit("/", 1)[-1]} for k, v in members.items()}


def test_build_classifies_only_from_sourced_inputs():
    lists = _lists(nifty_psu_bank={"ALPHABANK"}, nifty_bank={"ALPHABANK"}, nifty_nbfc={"BETAFIN"},
                   nifty_insurance={"GAMMALIFE"}, nifty_fin_services_ex_bank={"BETAFIN", "GAMMALIFE"})
    out, cov = classify.build(synthetic_rows(), lists, classify.load_structure(), asof="2026-12-07",
                              universe_file="SYNTHETIC_ind_list.csv")
    by = {r["symbol"]: r for r in out}
    assert list(out[0]) == classify.OUTPUT_COLUMNS
    a = by["ALPHABANK"]
    assert (a["is_financial"], a["financial_type"], a["industry"], a["basic_industry"]) == \
        ("yes", "bank", "Banks", "Public Sector Bank")
    assert (by["BETAFIN"]["financial_type"], by["BETAFIN"]["industry"], by["BETAFIN"]["basic_industry"]) == ("nbfc", "Finance", "")
    assert by["GAMMALIFE"]["financial_type"] == "insurer"
    d = by["DELTACAP"]                                   # Financial Services, in no list: left empty
    assert d["is_financial"] == "yes" and d["financial_type"] == "" and d["industry"] == ""
    assert any(g["symbol"] == "DELTACAP" for g in cov["gaps"]["financial_type"])
    e = by["EPSPOWER"]                                   # single-child rule: Power -> Power, basic unknown
    assert (e["macro_sector"], e["sector"], e["industry"], e["basic_industry"], e["financial_type"]) == \
        ("Utilities", "Power", "Power", "", "none")
    z = by["ZETAOIL"]                                    # comma-less CSV name restored
    assert z["sector"] == "Oil, Gas & Consumable Fuels" and z["macro_sector"] == "Energy" and z["industry"] == ""
    assert by["ETAREIT"]["industry"] == "Realty" and by["ETAREIT"]["series"] == "RR"
    assert cov["filled"]["sector"] == 8 and cov["financial"]["by_type"]["bank"] == 1
    assert all(r["asof"] == "2026-12-07" and r["classification_source"] for r in out)


def test_conflicting_lists_leave_type_empty():
    lists = _lists(nifty_bank={"BETAFIN"}, nifty_nbfc={"BETAFIN"}, nifty_fin_services_ex_bank={"ALPHABANK"},
                   nifty_private_bank={"ALPHABANK", "EPSPOWER"})
    out, cov = classify.build(synthetic_rows(), lists, classify.load_structure(), asof="2026-12-07",
                              universe_file="f.csv")
    by = {r["symbol"]: r for r in out}
    assert by["BETAFIN"]["financial_type"] == ""          # bank AND nbfc lists
    assert by["ALPHABANK"]["financial_type"] == ""        # bank list but also in "ex-bank" list
    assert by["EPSPOWER"]["financial_type"] == "none"     # a bank list cannot make a power company a bank
    issues = " ".join(c["issue"] for c in cov["conflicts"])
    assert "different types" in issues and "ex_bank" in issues and "sector is 'Power'" in issues


def test_unknown_sector_is_reported_not_mapped():
    rows = synthetic_rows()
    rows[4]["nifty_industry"] = "Space Mining"
    out, cov = classify.build(rows, {}, classify.load_structure(), asof="2026-12-07", universe_file="f.csv")
    r = next(r for r in out if r["symbol"] == "EPSPOWER")
    assert r["sector"] == "" and r["macro_sector"] == "" and r["is_financial"] == ""
    assert cov["unknown_sectors"] == {"Space Mining": ["EPSPOWER"]}


def test_overrides_need_source_and_review(tmp_path):
    p = tmp_path / "ov.csv"
    p.write_text("symbol,industry,basic_industry,financial_type,source,reviewed_by,reviewed_on\n"
                 "DELTACAP,Capital Markets,Asset Management Company,other_financial,"
                 "Annual Report FY2025-26 p.12,Jay,2026-12-07\n"
                 "BETAFIN,Finance,,nbfc,,Jay,2026-12-07\n"
                 "EPSPOWER,Banks,Space Bank,bank,Annual Report p.1,Jay,2026-12-07\n", encoding="utf-8")
    s = classify.load_structure()
    ov, problems = classify.load_overrides(p, s, {r["symbol"] for r in synthetic_rows()})
    assert set(ov) == {"DELTACAP"}
    assert any("BETAFIN" in x and "source" in x for x in problems)
    assert any("EPSPOWER" in x and "Space Bank" in x for x in problems)
    out, _ = classify.build(synthetic_rows(), {}, s, asof="2026-12-07", universe_file="f.csv", overrides=ov)
    d = next(r for r in out if r["symbol"] == "DELTACAP")
    assert (d["industry"], d["basic_industry"], d["financial_type"]) == \
        ("Capital Markets", "Asset Management Company", "other_financial")
    assert "override (reviewed by Jay 2026-12-07)" in d["classification_source"]


def test_committed_overrides_file_has_the_exact_header():
    # Step 3A filled the file with reviewed lender-type rows, so it is checked against the real
    # committed universe (was: header-only, checked against an empty universe). Every row must be
    # accepted: exact header, known symbol, valid source, reviewer and date.
    s = classify.load_structure()
    p = CFG / "classification_overrides.csv"
    assert p.read_text(encoding="utf-8").splitlines()[0] == ",".join(classify.OVERRIDE_COLUMNS)
    universe = {r["symbol"] for r in classify.read_universe(CFG / "nifty500.csv")}
    ov, problems = classify.load_overrides(p, s, universe)
    assert problems == []
    data_lines = [ln for ln in p.read_text(encoding="utf-8").splitlines()[1:] if ln.strip()]
    assert len(ov) == len(data_lines)


def test_committed_universe_file_matches_contract_if_present():
    p = CFG / "nifty500.csv"
    if not p.exists():
        pytest.skip("nifty500.csv not committed yet")
    rows = classify.read_universe(p)
    assert 480 <= len(rows) <= 520
    assert len({r["symbol"] for r in rows}) == len(rows)
    for r in rows:
        assert r["is_financial"] in ("yes", "no")
        assert r["financial_type"] in ("", "none") + classify.FINANCIAL_TYPES
        assert (r["is_financial"] == "no") == (r["financial_type"] == "none")
    man = json.loads((CFG / "nifty500_manifest.json").read_text(encoding="utf-8"))
    for k in ("source_url", "retrieved_at_ist", "retrieved_how", "sha256", "rows", "columns"):
        assert man[k], k
    raw = CFG / man["file"]
    assert constituents.sha256(raw.read_bytes()) == man["sha256"]
    assert man["rows"] == len(rows) and man["columns"] == constituents.EXPECTED_HEADER
    with open(p, encoding="utf-8") as fh:
        assert [r["symbol"] for r in csv.DictReader(fh)] == [r["symbol"] for r in constituents.parse(raw.read_bytes())]


def test_committed_liquidity_snapshot_is_consistent():
    import hashlib
    from universe import liquidity
    files = sorted(CFG.glob("liquidity_*_manifest.json"))
    if not files:
        pytest.skip("no liquidity snapshot committed")
    for mf in files:
        man = json.loads(mf.read_text(encoding="utf-8"))
        data = (CFG / man["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == man["sha256"]
        rows = list(csv.DictReader(data.decode().splitlines()))
        assert list(rows[0]) == liquidity.CSV_COLUMNS
        drop = [r for r in rows if r["status"] == "DROP_BOTTOM_10PCT"]
        keep = [r for r in rows if r["status"] == "KEEP"]
        assert len(drop) == man["dropped"] and len(keep) == man["eligible_count"]
        assert min(float(r["avg_daily_traded_value_rs"]) for r in keep) >= \
            max(float(r["avg_daily_traded_value_rs"]) for r in drop)
        # G300: a dated screen belongs to the first list folder on or after its day, not to today's nifty500.csv
        lists = next(d for d in sorted(CFG.glob("lists_????-??-??")) if d.name[len("lists_"):] >= man["asof"])
        assert {r["symbol"] for r in rows} == {r["symbol"] for r in constituents.parse((lists / "ind_nifty500list.csv").read_bytes())}


# ---------------- 07-4 / 07-5 (audit 22 Dec 2026): NSE Indices' demerger placeholder rows ----------------
REAL_DUMMY = "Dummy Inox Green Ltd.,Construction,DUMMYINXGN,EQ,DUM510W01014"     # ind_niftytotalmarket_list.csv, 16 Dec 2026
LISTS = CFG / "lists_2026-12-16"
NOW_LISTS = dt.datetime(2026, 12, 21, 19, 5, tzinfo=constituents.IST)


def test_the_real_placeholder_row_is_dropped_with_a_note_and_the_list_passes(tmp_path):
    raw = (LISTS / "ind_nifty500list.csv").read_bytes().rstrip(b"\r\n") + b"\n" + REAL_DUMMY.encode() + b"\n"
    assert REAL_DUMMY in (LISTS / "ind_niftytotalmarket_list.csv").read_text(encoding="utf-8")
    rows = constituents.parse(raw)
    v = constituents.validate(rows, 480, 520)
    assert v["ok"] and v["rows"] == 500 and not any(r["symbol"].startswith("DUMMY") for r in rows)
    assert any("placeholder" in n and "DUMMYINXGN" in n for n in v["notes"])
    fresh = tmp_path / "ind_nifty500list.csv"
    fresh.write_bytes(raw)
    st = constituents.universe_status(CFG / "nifty500.csv", fresh, now=NOW_LISTS)
    assert st["status"] in ("ok", "changed") and st["fresh_symbols"] == 500 and "DUMMYINXGN" not in st["added"]
    for p in LISTS.iterdir():
        if p.name != fresh.name:
            (tmp_path / p.name).write_bytes(p.read_bytes())
    assert classify.main(["build", "--nifty500", str(fresh), "--lists-dir", str(tmp_path), "--asof", "2026-12-21",
                          "--out", str(tmp_path / "o.csv"), "--coverage", str(tmp_path / "c.json")]) == 0


@pytest.mark.parametrize("row", ["Dummy Inox Green Ltd.,Construction,INOXGREEN,EQ,DUM510W01014",
                                 "Dummy Inox Green Ltd.,Construction,DUMMYINXGN,EQ,XYZ510W01014"])
def test_only_a_row_with_both_marks_is_a_placeholder(row):
    v = constituents.validate(constituents.parse(("Company Name,Industry,Symbol,Series,ISIN Code\n" + row + "\n").encode()))
    assert not v["ok"] and "not a 12-character Indian ISIN" in v["problems"][0]


def test_total_market_names_are_used_although_the_list_holds_a_placeholder(tmp_path):
    """07-5: the one dummy row marked the whole list failed, so the symbol master held 519 names in place of 749."""
    from universe import symbol_master
    lists = {"lists": {"nifty_total_market": {"url": "https://x/ind_niftytotalmarket_list.csv"}}}
    body = (LISTS / "ind_niftytotalmarket_list.csv").read_bytes()
    log = constituents.fetch_all(tmp_path, lists, request=lambda url: (200, body), now=NOW_LISTS)
    e = log["lists"]["nifty_total_market"]
    assert e["status"] == "ok" and e["rows"] == 750 and any("DUMMYINXGN" in n for n in e["notes"])
    names = symbol_master.load_names([CFG / "nifty500.csv"], [tmp_path])
    assert len(names) >= 749 and names["AARTIPHARM"].startswith("Aarti Pharmalabs") and "DUMMYINXGN" not in names


def test_no_verify_rows_left():
    """G103 (PLAN-C3-11): Jay confirmed the 19 lender rows on 27 Dec 2026 against the RBI list as on 30 Sep 2026. No row
    of the committed overrides waits for a check, and the 19 rows kept the type they had."""
    with open(CFG / "classification_overrides.csv", encoding="utf-8", newline="") as fh:
        rows = {r["symbol"]: r for r in csv.DictReader(fh)}
    assert [s for s, r in rows.items() if "VERIFY" in r["reviewed_by"]] == []
    nbfc = ("ABCAPITAL BAJAJHLDNG CHOLAHLDNG CREDITACC HUDCO IFCI IRFC IREDA JIOFIN PFC RECLTD TATAINVEST").split()
    other = "BAJAJFINSV CHOICEIN CRISIL JMFINANCIL PAYTM PINELABS POLICYBZR".split()
    for want, syms in (("nbfc", nbfc), ("other_financial", other)):
        for s in syms:
            assert (rows[s]["financial_type"], rows[s]["reviewed_on"]) == (want, "2026-12-27"), s
            assert rows[s]["reviewed_by"].startswith("Jay "), s
