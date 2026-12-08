"""Step 2B: company -> NSE symbol resolver and sector -> NSE industry map (offline).

The symbol master here is a SYNTHETIC fixture shaped like Step 2A's engine/config/universe/nifty500.csv
(symbol,company_name,isin); the names are real company names only so near-name traps are realistic.
"""
import csv
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from news.resolver import Resolver, SectorMap, norm  # noqa: E402

NEWS = Path(__file__).resolve().parents[1] / "news"
MASTER = [  # SYNTHETIC fixture rows (ISINs left out on purpose)
    {"symbol": "BAJFINANCE", "company_name": "Bajaj Finance Limited"},
    {"symbol": "BAJAJFINSV", "company_name": "Bajaj Finserv Ltd."},
    {"symbol": "HDFCBANK", "company_name": "HDFC Bank Limited"},
    {"symbol": "HDFCLIFE", "company_name": "HDFC Life Insurance Company Limited"},
    {"symbol": "TATASTEEL", "company_name": "Tata Steel Limited"},
    {"symbol": "TATAPOWER", "company_name": "Tata Power Co. Ltd."},
    {"symbol": "ICICIBANK", "company_name": "ICICI Bank Ltd."},
    {"symbol": "DRREDDY", "company_name": "Dr. Reddy's Laboratories Ltd."},
    {"symbol": "MARUTI", "company_name": "Maruti Suzuki India Ltd."},
    {"symbol": "TCS", "company_name": "Tata Consultancy Services Ltd."},
    {"symbol": "M&M", "company_name": "Mahindra & Mahindra Ltd."},
]


def aliases():
    with (NEWS / "aliases.csv").open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def r():
    return Resolver(MASTER, aliases())


def test_exact_symbol_from_printed_ticker(r):
    res = r.resolve("Tata Consultancy", ticker_text="TCS")
    assert res["status"] == "EXACT_SYMBOL" and res["nse_symbol"] == "TCS" and res["in_master"] is True


def test_capitals_company_text_is_a_symbol_but_mixed_case_is_not(r):
    assert r.resolve("TCS")["nse_symbol"] == "TCS"
    assert r.resolve("Tcs")["status"] == "UNRESOLVED"


def test_exact_name_normalised(r):
    for text, sym in [("Bajaj Finance", "BAJFINANCE"), ("HDFC Bank Ltd", "HDFCBANK"),
                      ("Dr Reddy's Laboratories", "DRREDDY"), ("Mahindra and Mahindra", "M&M"),
                      ("Tata Power Company", "TATAPOWER"), ("the ICICI Bank Limited", "ICICIBANK")]:
        res = r.resolve(text)
        assert (res["status"], res["nse_symbol"]) == ("EXACT_NAME", sym), text


def test_alias_in_master_and_outside_master(r):
    assert r.resolve("Maruti") == {"status": "ALIAS", "nse_symbol": "MARUTI", "matched_name": "Maruti Suzuki India Ltd.",
                                   "in_master": True, "detail": "aliases.csv"}
    sbi = r.resolve("SBI")
    assert sbi["status"] == "ALIAS" and sbi["nse_symbol"] == "SBIN" and sbi["in_master"] is False


def test_fuzzy_single_clear_winner(r):
    res = r.resolve("Tata Steels")
    assert res["status"] == "FUZZY" and res["nse_symbol"] == "TATASTEEL"


@pytest.mark.parametrize("text", ["Bajaj Fin", "HDFC", "HDFC Life Bank", "Tata", "Tata Steel Power",
                                  "ICICI Prudential", "Bajaj Finserve Ltd Insurance", "Reliance"])
def test_no_false_match_on_near_names(r, text):
    res = r.resolve(text)
    assert res["status"] == "UNRESOLVED" and res["nse_symbol"] is None, (text, res)


def test_near_names_never_cross(r):
    assert r.resolve("Bajaj Finserv")["nse_symbol"] == "BAJAJFINSV"
    assert r.resolve("Bajaj Finance")["nse_symbol"] == "BAJFINANCE"
    assert r.resolve("HDFC Life Insurance")["nse_symbol"] in (None, "HDFCLIFE")


def test_numbers_must_match_for_fuzzy():
    rr = Resolver([{"symbol": "ABC360", "company_name": "Alpha 360 Systems"},
                   {"symbol": "ZZZ", "company_name": "Unrelated Name"}], [])
    assert rr.resolve("Alpha 365 Systems")["status"] == "UNRESOLVED"


def test_without_master_only_aliases_resolve():
    rr = Resolver(None, aliases())
    assert rr.resolve("L&T")["nse_symbol"] == "LT" and rr.resolve("L&T")["in_master"] is None
    res = rr.resolve("Larsen & Toubro Limited")
    assert res["status"] == "UNRESOLVED" and "no symbol master" in res["detail"]


def test_from_files_missing_master(tmp_path):
    rr = Resolver.from_files(tmp_path / "nifty500.csv", NEWS / "aliases.csv")
    assert rr.master_available is False


def test_from_files_reads_master_csv(tmp_path):
    p = tmp_path / "nifty500.csv"
    p.write_text("symbol,company_name,isin\nSYNTEST,Synthetic Test Ltd,SYNTHETIC\n", encoding="utf-8")
    rr = Resolver.from_files(p, NEWS / "aliases.csv")
    assert rr.resolve("Synthetic Test")["nse_symbol"] == "SYNTEST"


def test_alias_file_is_sourced_and_well_formed():
    rows = aliases()
    assert rows
    seen = set()
    for row in rows:
        assert row["source"] and re.fullmatch(r"[A-Z0-9&-]{1,20}", row["symbol"]), row
        assert norm(row["alias"]) not in seen, row["alias"]
        seen.add(norm(row["alias"]))


# ---------------------------------------------------------------- sector map
@pytest.fixture(scope="module")
def sm():
    return SectorMap.from_file(NEWS / "sector_map.json")


def test_sector_map_has_the_official_counts():
    doc = json.loads((NEWS / "sector_map.json").read_text(encoding="utf-8"))
    levels = [n["level"] for n in doc["nodes"]]
    assert (levels.count("macro_sector"), levels.count("sector"), levels.count("industry"),
            levels.count("basic_industry")) == (12, 22, 59, 197)
    codes = {n["code"] for n in doc["nodes"]}
    assert all(n["parent"] is None or n["parent"] in codes for n in doc["nodes"])


def test_every_synonym_points_at_a_real_node(sm):
    doc = json.loads((NEWS / "sector_map.json").read_text(encoding="utf-8"))
    for word, target in doc["synonyms"].items():
        assert sm.map(word)["status"] == "MAPPED_SYNONYM" or sm.map(word)["status"] == "MAPPED_EXACT", word
        assert any(n["name"] == target["name"] and n["level"] == target["level"] for n in doc["nodes"]), word


def test_sector_exact_synonym_unmapped(sm):
    banks = sm.map("Banks")
    assert banks["status"] == "MAPPED_EXACT" and banks["code"] == "IN050102"
    assert banks["path"] == ["Financial Services", "Financial Services", "Banks"]
    psu = sm.map("PSU Banks")
    assert psu["status"] == "MAPPED_SYNONYM" and psu["name"] == "Public Sector Bank"
    infra = sm.map("Infrastructure")
    assert infra["status"] == "UNMAPPED" and infra["text"] == "Infrastructure" and infra["code"] is None


def test_same_name_on_two_levels_takes_the_more_specific(sm):
    m = sm.map("Cement & Cement Products")
    assert m["level"] == "basic_industry" and m["path"][-2:] == ["Cement & Cement Products", "Cement & Cement Products"]


# ---------------------------------------------------------------- explicit ambiguity list (NIT 7)
AMB_MASTER = MASTER + [  # rows as in Step 2A's nifty500.csv (PR #6)
    {"symbol": "BSE", "company_name": "BSE Ltd."},
    {"symbol": "TMCV", "company_name": "Tata Motors Ltd."},
    {"symbol": "TMPV", "company_name": "Tata Motors Passenger Vehicles Ltd."},
]


def ambiguous_rows():
    with (NEWS / "ambiguous.csv").open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def ra():
    return Resolver(AMB_MASTER, aliases(), ambiguous_rows=ambiguous_rows())


@pytest.mark.parametrize("text,ticker", [("BSE", None), ("bse", None), ("BSE", "BSE"), ("Tata Motors", None),
                                         ("TATA MOTORS", None), ("Tata Motors Ltd", None), ("Tata Motors Ltd.", None),
                                         ("Tata Motors Limited", "TMCV")])
def test_ambiguous_names_never_get_a_symbol(ra, text, ticker):
    res = ra.resolve(text, ticker)
    assert res["status"] == "UNRESOLVED" and res["nse_symbol"] is None
    assert res["detail"].startswith("AMBIGUOUS: ")


def test_without_the_list_the_reviewer_examples_did_resolve():
    plain = Resolver(AMB_MASTER, aliases())
    assert plain.resolve("BSE")["nse_symbol"] == "BSE"
    assert plain.resolve("Tata Motors")["nse_symbol"] == "TMCV"


def test_unambiguous_full_names_still_resolve(ra):
    assert ra.resolve("BSE Ltd")["nse_symbol"] == "BSE"
    assert ra.resolve("Tata Motors Passenger Vehicles")["nse_symbol"] == "TMPV"
    assert ra.resolve("Tata Steel")["nse_symbol"] == "TATASTEEL"


def test_ambiguous_file_is_sourced_and_loaded_from_config(tmp_path):
    rows = ambiguous_rows()
    assert {r["text"] for r in rows} >= {"BSE", "Tata Motors"}
    assert all(r["candidates"].strip() and r["source"].strip() for r in rows)
    cfg = json.loads((NEWS.parent / "config" / "news_reader.json").read_text())
    assert cfg["resolver"]["ambiguous"] == "engine/news/ambiguous.csv"
    m = tmp_path / "m.csv"
    m.write_text("symbol,company_name\nBSE,BSE Ltd.\n")
    r = Resolver.from_files(m, NEWS / "aliases.csv", NEWS / "ambiguous.csv")
    assert r.resolve("BSE")["detail"].startswith("AMBIGUOUS")
