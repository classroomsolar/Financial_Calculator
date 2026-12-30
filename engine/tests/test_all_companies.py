"""Batch 3 (points 4 and 5; D216, D237 (4), D240; G386, G399): the list of every company of NSE's main market, its industry, who is
a bank, lender or insurer, and the trading limit in rupees. The small cases are SYNTHETIC; the committed list is real."""
from __future__ import annotations

import csv
import json

import pytest

from universe import all_companies as ac
from universe import classify, liquidity, store

STRUCT = classify.load_structure()


def nse(*rows):
    return [{"symbol": s, "name": "", "series": x} for s, x in rows]


def detail(sym, basic="", lender="no", name=None, source="mcapital.in connector 2026-12-29"):
    return {"symbol": sym, "company_name": name or f"{sym} Ltd", "industry_name": basic, "lender": lender, "source": source}


def five(sym, sector, ftype="none", industry="", basic=""):
    return {"symbol": sym, "company_name": f"{sym} Limited", "isin": "INE000A01011", "series": "EQ", "nifty_industry": sector,
            "macro_sector": STRUCT["sector_macro"][sector], "sector": sector, "industry": industry, "basic_industry": basic,
            "is_financial": "yes" if sector == "Financial Services" else "no", "financial_type": ftype,
            "classification_source": "sector: niftyindices", "asof": "2026-12-16"}


def make(symbols, details=(), n500=(), market=(), not_companies=()):
    rows, rep = ac.build(symbols, list(n500), list(market), list(details), STRUCT, asof="2026-12-28",
                         not_companies=not_companies)
    return {r["symbol"]: r for r in rows}, rep


# ---------------------------------------------------------------- who is on the list
def test_only_a_symbol_a_source_knows_as_a_company_is_on_the_list():
    rows, rep = make(nse(("AAA", "EQ"), ("BBB", "BE"), ("GOLDX", "EQ"), ("NEWCO", "EQ")),
                     [detail("AAA"), detail("BBB"), detail("ONLYBSE")], not_companies=["GOLDX"])
    assert sorted(rows) == ["AAA", "BBB"]                       # ONLYBSE is not in NSE's list, GOLDX is a fund
    assert rep["left_out"] == {"not_a_company": ["GOLDX"], "waiting": ["NEWCO"]}     # nobody knows NEWCO yet: named, not guessed


def test_the_500_stay_on_the_list_even_with_units_outside_nses_equity_segment():
    rows, _ = make(nse(("AAA", "EQ")), [detail("AAA")], n500=[{**five("TRUST", "Realty"), "series": "RR"}])
    assert rows["TRUST"]["series"] == "RR" and rows["TRUST"]["in_nifty500"] == "yes" and rows["AAA"]["in_nifty500"] == "no"


def test_a_double_symbol_stops_the_build():
    with pytest.raises(ac.CompanyListError, match="twice"):
        make(nse(("AAA", "EQ"), ("AAA", "EQ")), [detail("AAA")])


# ---------------------------------------------------------------- industry
def test_the_basic_industry_gives_all_four_levels():
    rows, _ = make(nse(("AAA", "EQ")), [detail("AAA", "Road AssetsToll, Annuity, Hybrid-Annuity")])      # their spelling
    r = rows["AAA"]
    assert (r["sector"], r["industry"]) == ("Services", "Transport Infrastructure")
    assert r["basic_industry"] == "Road Assets-Toll, Annuity, Hybrid-Annuity"                                # the guideline's
    assert r["macro_sector"] == STRUCT["sector_macro"]["Services"] and r["is_financial"] == "no" and r["financial_type"] == "none"


def test_only_the_industry_above_is_known():
    rows, _ = make(nse(("AAA", "EQ")), [detail("AAA", "Consumable Fuels")])
    assert (rows["AAA"]["sector"], rows["AAA"]["industry"], rows["AAA"]["basic_industry"]) == \
        ("Oil, Gas & Consumable Fuels", "Consumable Fuels", "")


def test_an_unknown_industry_stays_empty_and_is_counted():
    rows, rep = make(nse(("AAA", "EQ"), ("BBB", "EQ")), [detail("AAA"), detail("BBB", "Space Mining")])
    for s in ("AAA", "BBB"):
        assert rows[s]["sector"] == rows[s]["industry"] == rows[s]["is_financial"] == rows[s]["financial_type"] == ""
    assert rep["no_industry"] == ["AAA", "BBB"] and rep["unknown_industry_names"] == {"Space Mining": ["BBB"]}


def test_nse_indices_wins_over_the_second_source_and_the_difference_is_named():
    rows, rep = make(nse(("AAA", "EQ"), ("BBB", "EQ")), [detail("AAA", "Civil Construction"), detail("BBB", "Civil Construction")],
                     n500=[five("AAA", "Services")], market=[five("BBB", "Services")])
    for s in ("AAA", "BBB"):
        assert rows[s]["sector"] == "Services" and rows[s]["industry"] == ""
    assert [c["symbol"] for c in rep["conflicts"]] == ["AAA", "BBB"]


# ---------------------------------------------------------------- banks, lenders, insurers (D237 (4))
@pytest.mark.parametrize("basic, lender, ftype, answer", [
    ("Private Sector Bank", "yes", "bank", "yes"), ("Housing Finance Company", "yes", "nbfc", "yes"),
    ("Life Insurance", "no", "insurer", "yes"),                 # the second source files insurers as ordinary companies
    ("Holding Company", "no", "other_financial", "no"), ("Investment Company", "yes", "nbfc", "yes"),
    ("Residential, Commercial Projects", "yes", "none", "yes"), ("Pharmaceuticals", "no", "none", "no"),
    ("Pharmaceuticals", "", "none", "no"), ("Holding Company", "", "other_financial", ""),
    ("", "yes", "", "yes"), ("", "no", "", "")])                 # no industry: it could be an insurer
def test_who_is_a_bank_lender_or_insurer(basic, lender, ftype, answer):
    rows, _ = make(nse(("AAA", "EQ")), [detail("AAA", basic, lender)])
    assert (rows["AAA"]["financial_type"], rows["AAA"]["lender_or_insurer"]) == (ftype, answer)


def test_our_own_checked_list_wins_for_the_500():
    rows, _ = make(nse(("HOLD", "EQ")), [detail("HOLD", "Holding Company", "no")], n500=[five("HOLD", "Financial Services", "nbfc")])
    assert rows["HOLD"]["financial_type"] == "nbfc" and rows["HOLD"]["lender_or_insurer"] == "yes"


# ---------------------------------------------------------------- the trading limit
def _store(tmp_path, values):
    days = [f"2026-12-{d:02d}" for d in range(1, 11)]
    for sym, v in values.items():
        store.write_gz(store.raw_path(tmp_path, sym), store.to_csv_bytes(
            [{"date": d, "series": "EQ", "open": 10, "high": 10, "low": 10, "close": 10, "volume": 1, "traded_value": v} for d in days],
            store.RAW_COLUMNS))
    store.save_json(tmp_path / "manifest.json", {"symbols": {}})


def test_a_limit_in_rupees_takes_the_place_of_the_lowest_ten_percent(tmp_path):
    _store(tmp_path, {"BIG": 9e7, "EDGE": 5e7, "THIN": 4.99e7})
    r = liquidity.screen(tmp_path, ["BIG", "EDGE", "THIN", "NONE"], min_value_rs=5e7)
    assert r["eligible"] == ["BIG", "EDGE"] and r["min_value_rs"] == 5e7 and r["drop_fraction"] is None
    assert {x["symbol"]: x["status"] for x in r["rows"]} == {"BIG": "KEEP", "EDGE": "KEEP", "THIN": "BELOW_TRADING_LIMIT",
                                                             "NONE": "LIQUIDITY_DATA_MISSING"}
    old = liquidity.screen(tmp_path, ["BIG", "EDGE", "THIN"])                    # today's rule is untouched
    assert old["dropped"] == 1 and old["rows"][-1]["status"] == "DROP_BOTTOM_10PCT" and "min_value_rs" not in old


# ---------------------------------------------------------------- the command line and the committed list
def _symbols_of_the_committed_list():
    """NSE's list of that day, put together again from the list and what was left out of it."""
    man = json.loads(ac.MANIFEST.read_text(encoding="utf-8"))
    rows = [{"symbol": r["symbol"], "name": "", "series": r["series"]} for r in ac.read_rows() if r["series"] in ac.SERIES]
    return man, rows + [{"symbol": s, "name": "", "series": "EQ"} for part in man["left_out"].values() for s in part]


def _csv(path, rows):
    path.write_text("symbol,name,series\n" + "".join(f"{r['symbol']},,{r['series']}\n" for r in rows), encoding="utf-8")
    return str(path)


def test_the_committed_list_comes_out_of_its_sources_again(tmp_path):
    man, symbols = _symbols_of_the_committed_list()
    out = tmp_path / "again.csv"
    assert ac.main(["build", "--symbols", _csv(tmp_path / "s.csv", symbols), "--asof", man["asof"], "--out", str(out),
                    "--manifest", str(tmp_path / "m.json")]) == 0
    assert out.read_bytes() == ac.OUT.read_bytes()
    assert ac.constituents.sha256(ac.OUT.read_bytes()) == man["sha256"]


def test_an_sme_share_or_a_short_list_is_refused_and_the_old_list_stays(tmp_path, capsys):
    man, symbols = _symbols_of_the_committed_list()
    out, sme = tmp_path / "l.csv", tmp_path / "sme.json"
    args = ["--asof", man["asof"], "--out", str(out), "--manifest", str(tmp_path / "m.json")]
    sme.write_text(json.dumps({"read_at": "x", "stocks": {"20MICRONS": "SM"}}))
    assert ac.main(["build", "--symbols", _csv(tmp_path / "s.csv", symbols), "--sme", str(sme), *args]) == 1
    assert ac.main(["build", "--symbols", _csv(tmp_path / "t.csv", symbols[:900]), *args]) == 1
    assert not out.exists() and "SME shares on the list: ['20MICRONS']" in capsys.readouterr().out


def test_the_committed_list_holds_what_jay_decided():
    man, rows = json.loads(ac.MANIFEST.read_text(encoding="utf-8")), ac.read_rows()
    by = {r["symbol"]: r for r in rows}
    five_hundred = {r["symbol"]: r for r in classify.read_universe(ac.CONFIG_DIR / "nifty500.csv")}
    assert len(rows) == len(by) == man["companies"] > 2500 and set(five_hundred) <= set(by)              # D216: the 500 are part of it
    assert man["sme_check"]["nse_sme_shares"] > 500 and man["sme_check"]["on_this_list"] == 0             # D216: no SME company
    # no fund and no second share class; the first 19 are the ones Jay named on 29 Dec 2026
    assert not set("BANK10BETF BIRLATOTAL CEMNTGROWW EMETAL ENERGYAXIS FARBEES HDFCNIMEG INSUREIETF IVZSENSEX LIQUIDBETA MIDBANKADD "
                   "MOMETAL MOMMIDCAP NIFTYJBLK NXT100CASE PVTBANK QGOLDHALF SBIDEFETF SILVER001 NIFTYBEES GOLDBEES "
                   "JISLDVREQS GATECHDVR".split()) & set(by)
    assert {"SUDARSHAN", "ANJALILAB"} <= set(by) and not man["left_out"]["waiting"]
    # only shares of the last weeks have no industry; they wait for 253 sessions anyway (D217)
    with open(ac.CONFIG_DIR / "trading_2026-12-28.csv", encoding="utf-8", newline="") as fh:
        first = {r["symbol"]: r["first_day"] for r in csv.DictReader(fh)}
    assert len(man["no_industry"]) == 13 and all(first[s] >= "2026-11-01" for s in man["no_industry"])
    assert by["DOLLEX"]["series"] == "BE" and "VOEPL" in by            # came from the SME platform to the main board (Jay, 29 Dec 2026)
    for s, r in five_hundred.items():                                  # what is reviewed for the 500 is never changed here
        assert (by[s]["sector"], by[s]["financial_type"], by[s]["isin"]) == (r["sector"], r["financial_type"], r["isin"])
    assert all(r["classification_source"] or r["lender_or_insurer"] == "" for r in rows)
    ask = {s: by[s]["lender_or_insurer"] for s in ("HDFCBANK", "LICI", "BAJFINANCE", "VOLTAS", "INOXINDIA", "CRISIL")}
    assert ask == {"HDFCBANK": "yes", "LICI": "yes", "BAJFINANCE": "yes", "VOLTAS": "no", "INOXINDIA": "no", "CRISIL": "no"}
    from decision import prices
    assert len(prices.load_universe(ac.OUT)) == len(rows)              # the engine's own reader can read the file


def test_the_trading_limit_is_the_measured_one():
    model = json.loads((ac.ENGINE / "config" / "model.json").read_text(encoding="utf-8"))["trading_limit"]
    path = ac.CONFIG_DIR / "trading_2026-12-28.csv"
    man = json.loads(path.with_name("trading_2026-12-28_manifest.json").read_text(encoding="utf-8"))
    assert ac.constituents.sha256(path.read_bytes()) == man["sha256"] and ac.ENGINE.parent / model["list"] == ac.OUT
    with open(path, encoding="utf-8", newline="") as fh:
        value = {r["symbol"]: float(r["avg_daily_value_rs"] or 0) for r in csv.DictReader(fh)}
    lst = {r["symbol"]: r for r in ac.read_rows()}
    assert set(value) == set(lst)
    enough = [s for s, v in value.items() if v >= model["min_avg_daily_value_rs"]]
    row = next(x for x in man["limits"] if x["limit_crore"] * 1e7 == model["min_avg_daily_value_rs"])
    assert len(enough) == row["companies"] and all(s in enough for s, r in lst.items() if r["in_nifty500"] == "yes")


def test_a_stock_below_the_trading_limit_gets_its_own_reason_in_the_list(tmp_path, monkeypatch):
    """Audit 1, P2-8: the screen says BELOW_TRADING_LIMIT with the limit in rupees (D240). The pipeline knew only the old
    word, so about 950 thinly traded companies would have stood in the list as 'data missing'."""
    from decision_helpers import env, run
    from decision import prices, todays_list
    real, limit = liquidity.screen, {}

    def in_rupees(root, symbols, asof, **kw):
        seen = sorted((r["avg_daily_traded_value_rs"], r["symbol"]) for r in real(root, symbols, asof, **kw)["rows"]
                      if r["avg_daily_traded_value_rs"] is not None)
        limit.update(rs=seen[2][0], thin={s for v, s in seen if v < seen[2][0]})
        return real(root, symbols, asof, min_value_rs=limit["rs"], **kw)

    monkeypatch.setattr(prices.liquidity, "screen", in_rupees)
    from decision import case_against
    stats, seen_base = case_against.price_stats, []
    monkeypatch.setattr(case_against, "price_stats", lambda bars, asof, **kw: seen_base.append((set(bars), kw["cut_base"])) or stats(bars, asof, **kw))
    doc = run(env(tmp_path))["doc"]
    rows = {w["symbol"]: w for w in doc["watchlist"]}
    # P2-4: the line for high volatility is taken over the stocks above the limit only (today, without a limit, over all: None)
    asked, base = seen_base[0]
    assert base == {s for s in asked if not {"BELOW_TRADING_LIMIT", "LIQUIDITY_DATA_MISSING"} & set(rows[s]["reasons"])} < asked
    assert limit["thin"] and limit["thin"] <= set(rows)
    for s in limit["thin"]:
        assert (rows[s]["decision"], rows[s]["rank"], rows[s]["reasons"], rows[s]["missing"]) == \
            ("AVOID", None, ["BELOW_TRADING_LIMIT"], [])
        i = todays_list.check_inputs(doc, s, None)
        assert i["liquidity"] == "BELOW_LIMIT"
        assert {p["id"]: p["state"] for p in todays_list.checks_passed(i)["pills"]}["LIQUIDITY_SERIES"] == "FAIL"
    assert not any(s in rows and rows[s]["reasons"] == ["BELOW_TRADING_LIMIT"] for s in set(rows) - limit["thin"])
