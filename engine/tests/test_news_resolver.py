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


# ---------------------------------------------------------------- NF-2 (plan item 7, G018): the NSE equity list
# The second master (engine/config/universe/nse_equity_symbols.csv: symbol,name,series) comes from the market-data
# job in NF-3; these rows are a FIXTURE shaped like it. Names outside the Nifty 500 resolve only by an exact route
# (exact name, printed ticker, one-word text == symbol), never by short form or fuzzy. Register D102.
EQUITY = [
    {"symbol": "HDFCBANK", "name": "HDFC Bank Limited", "series": "EQ"},
    {"symbol": "OMAXE", "name": "Omaxe Limited", "series": "EQ"},
    {"symbol": "JPPOWER", "name": "Jaiprakash Power Ventures Limited", "series": "BE"},
    {"symbol": "KAVERI", "name": "Kaveri Seed Company Limited", "series": "EQ"},
    {"symbol": "KAVERITEL", "name": "Kaveri Telecom Products Limited", "series": "EQ"},
    {"symbol": "TMPV", "name": "Tata Motors Passenger Vehicles Limited", "series": "EQ"},
]


def ambiguous():
    with (NEWS / "ambiguous.csv").open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def re_():
    return Resolver(MASTER, aliases(), ambiguous_rows=ambiguous(), equity_rows=EQUITY)


def test_omaxe_resolves_outside_universe(re_):
    for text in ("Omaxe", "Omaxe Ltd", "Omaxe Limited"):
        x = re_.resolve(text)
        assert (x["status"], x["nse_symbol"], x["in_master"], x["matched_name"]) == \
            ("ALL_NSE_NAME", "OMAXE", False, "Omaxe Limited"), text
    assert re_.resolve("JPPOWER")["status"] == "ALL_NSE_SYMBOL"
    assert "series BE" in re_.resolve("Jaiprakash Power Ventures")["detail"]
    x = re_.resolve("Omaxe group", "NSE: OMAXE")
    assert (x["status"], x["nse_symbol"], x["detail"]) == ("ALL_NSE_SYMBOL", "OMAXE",
                                                          "printed ticker; outside the Nifty 500 (NSE equity list, series EQ)")


def test_spicejet_gets_not_in_nse_equity_list(re_):
    """SpiceJet (12 Dec 2026: 11 items, 9 red flags): aliases.csv names SPICEJET (NSE bhavcopy history, last
    trading day 2023-04-28), but it is not in today's NSE equity list -> no symbol, the reason shown."""
    x = re_.resolve("SpiceJet")
    assert x["status"] == "NOT_IN_NSE_EQUITY_LIST" and x["nse_symbol"] is None
    assert "SPICEJET" in x["detail"] and "not in the NSE equity list" in x["detail"]


def test_without_the_equity_list_nothing_changes():
    r0 = Resolver(MASTER, aliases(), ambiguous_rows=ambiguous())
    assert r0.equity_available is False
    x = r0.resolve("SpiceJet")
    assert (x["status"], x["nse_symbol"], x["in_master"]) == ("ALIAS", "SPICEJET", False)
    assert r0.resolve("Omaxe")["status"] == "UNRESOLVED"


def test_outside_names_never_resolve_loosely(re_):
    assert re_.resolve("Omaxee")["status"] == "UNRESOLVED"                 # no fuzzy outside the Nifty 500
    assert re_.resolve("Jaiprakash Power")["status"] == "UNRESOLVED"       # no short form outside
    assert re_.resolve("Kaveri")["status"] == "UNRESOLVED"                 # another listed name starts with it
    assert re_.resolve("Tata Motors")["detail"].startswith("AMBIGUOUS")   # the ambiguity list still wins


def test_universe_routes_still_win_with_the_equity_list(re_):
    x = re_.resolve("HDFC Bank")
    assert (x["status"], x["nse_symbol"], x["in_master"]) == ("EXACT_NAME", "HDFCBANK", True)
    assert re_.resolve("Bajaj Finance")["nse_symbol"] == "BAJFINANCE"


def test_from_config_loads_the_equity_list_when_the_file_exists(tmp_path):
    from news import output
    from news.resolver import from_config
    cfg = output.load_config(NEWS.parent / "config" / "news_reader.json")
    assert cfg["resolver"]["nse_equity_list"] == "engine/config/universe/nse_equity_symbols.csv"
    eq = tmp_path / "nse_equity_symbols.csv"
    eq.write_text("symbol,name,series\nOMAXE,Omaxe Limited,EQ\n", encoding="utf-8")
    on = from_config({**cfg, "resolver": {**cfg["resolver"], "nse_equity_list": str(eq)}})
    off = from_config({**cfg, "resolver": {**cfg["resolver"], "nse_equity_list": str(tmp_path / "absent.csv")}})
    assert on.equity_available is True and on.resolve("Omaxe")["nse_symbol"] == "OMAXE"
    assert off.equity_available is False and off.resolve("Omaxe")["nse_symbol"] is None


def test_every_reader_path_uses_one_resolver(tmp_path):
    """The Claude reader (session_mode), the Gemini import, the engine's re-resolve (newsfeed via session_mode) and
    the filings step build the resolver from one function, so both readers - and the GR-3 comparison of their
    facts - name a company the same way."""
    from news import gemini_import, output, session_mode
    cfg = output.load_config(NEWS.parent / "config" / "news_reader.json")
    eq = tmp_path / "nse_equity_symbols.csv"
    eq.write_text("symbol,name,series\nOMAXE,Omaxe Limited,EQ\n", encoding="utf-8")
    c2 = {**cfg, "resolver": {**cfg["resolver"], "nse_equity_list": str(eq)}}
    for make in (session_mode.make_resolver, gemini_import.make_resolver):
        assert make(c2).resolve("Omaxe Ltd")["nse_symbol"] == "OMAXE", make.__module__
    src = (NEWS / "gemini_import.py").read_text() + (NEWS / "session_mode.py").read_text()
    assert "Resolver.from_files(" not in src


def test_spicejet_alias_row_is_sourced():
    row = next(r for r in aliases() if r["alias"] == "SpiceJet")
    assert row["symbol"] == "SPICEJET" and "2023-04-28" in row["source"] and "16 Dec 2026" in row["source"]


# ---------------------------------------------------------------- 05-9 (audit 22 Dec 2026): ticker against name
TICKER_MASTER = MASTER + [
    {"symbol": "HAL", "company_name": "Hindustan Aeronautics Ltd."}, {"symbol": "CUB", "company_name": "City Union Bank Ltd."},
    {"symbol": "ADANIENT", "company_name": "Adani Enterprises Ltd."},
    {"symbol": "ADANIPORTS", "company_name": "Adani Ports and Special Economic Zone Ltd."}]
TICKER_EQUITY = [{"symbol": "RBA", "name": "", "series": "EQ"}, {"symbol": "HITECHCORP", "name": "", "series": "EQ"}]


@pytest.mark.parametrize("text,ticker", [("Halliburton", "HAL"), ("Cubic Corp", "CUB"), ("RB Global", "RBA"),
                                         ("Adani Enterprises", "ADANIPORTS"), ("Tata Sons", "TCS")])
def test_a_ticker_that_contradicts_the_name_is_unresolved(text, ticker):
    rr = Resolver(TICKER_MASTER, aliases(), equity_rows=TICKER_EQUITY)
    res = rr.resolve(text, ticker)
    assert res["status"] == "UNRESOLVED" and res["nse_symbol"] is None
    assert ticker in res["detail"] and "disagree" in res["detail"]


@pytest.mark.parametrize("text,ticker", [("Hindustan Aeronautics", "HAL"), ("HAL", "HAL"), ("Hindustan Aero", "NSE:HAL"),
                                         ("City Union", "CUB"), ("Hitech Corporation Limited", "HITECHCORP")])
def test_a_ticker_that_agrees_with_the_name_is_used(text, ticker):
    rr = Resolver(TICKER_MASTER, aliases(), equity_rows=TICKER_EQUITY)
    assert rr.resolve(text, ticker)["nse_symbol"] == ticker.removeprefix("NSE:")


# ---------------------------------------------------------------- 05-8: a wholly owned unit is its listed parent
COAL_MASTER = MASTER + [{"symbol": "COALINDIA", "company_name": "Coal India Ltd."}]


@pytest.mark.parametrize("text", ["Eastern Coalfields", "Eastern Coalfields Limited", "Eastern Coalfields Ltd (ECL)",
                                  "Central Coalfields Ltd", "Western Coalfields", "South Eastern Coalfields Ltd (SECL)",
                                  "Northern Coalfields Limited", "Coal India (Eastern Coalfields Ltd)"])
def test_coal_india_units_resolve_to_the_listed_parent(text):
    assert Resolver(COAL_MASTER, aliases()).resolve(text)["nse_symbol"] == "COALINDIA"


@pytest.mark.parametrize("text", ["Mahanadi Coalfields", "Bharat Coking Coal", "Central Mine Planning & Design Institute",
                                  "Singareni Collieries", "ECL", "CCL", "NCL"])
def test_a_unit_that_is_listed_itself_or_an_abbreviation_is_not_the_parent(text):
    assert Resolver(COAL_MASTER, aliases()).resolve(text)["nse_symbol"] is None


def test_a_company_and_its_unit_joined_by_a_slash():
    """G265: two red flags of 17 Dec 2026 named "Coal India / Eastern Coalfields" and reached no stock."""
    rr = Resolver(COAL_MASTER, aliases())
    assert rr.resolve("Coal India / Eastern Coalfields")["nse_symbol"] == "COALINDIA"
    for text in ("Coal India / Singareni Collieries", "Eastern Coalfields / Mahanadi Coalfields", "Coal India / Infosys"):
        assert rr.resolve(text)["nse_symbol"] is None, text       # two companies, or one that is not known: not guessed


# ---------------------------------------------------------------- 05-24: two sectors, and words that mean something else
@pytest.fixture(scope="module")
def routed():
    from news import themes
    return themes.attach_router(SectorMap.from_file(NEWS / "sector_map.json"))


@pytest.mark.parametrize("text", ["Power transmission and healthcare sectors",
                                  "India manufacturing, infrastructure, defence and energy transition",
                                  "Financials and consumption", "Bank of Japan interest rates and yen",
                                  "Global central banks", "Last line of defence", "Auto-debit rules"])
def test_two_sectors_or_another_subject_stay_unmapped(routed, text):
    assert routed.map(text)["status"] == "UNMAPPED", text


@pytest.mark.parametrize("text,name", [("Indian steel exports to Canada", "Iron & Steel"), ("Gold-loan NBFCs",
                                       "Non Banking Financial Company (NBFC)"), ("Indian banks", "Banks"),
                                       ("Auto components exports", "Automobile and Auto Components"),
                                       ("Pharma and healthcare", "Healthcare"), ("Defence stocks", "Aerospace & Defense")])
def test_one_sector_is_still_mapped(routed, text, name):
    assert routed.map(text)["name"] == name


def test_two_companies_with_one_bracket_stay_unresolved():
    rr = Resolver(MASTER + [{"symbol": "ONGC", "company_name": "Oil & Natural Gas Corporation Ltd."}], aliases())
    assert rr.resolve("GAIL and Oil and Natural Gas Corporation (ONGC)")["nse_symbol"] is None
    assert rr.resolve("Oil and Natural Gas Corporation (ONGC)")["nse_symbol"] == "ONGC"
    assert rr.resolve("Mahindra and Mahindra (M&M)")["nse_symbol"] == "M&M"
