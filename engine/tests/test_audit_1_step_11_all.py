"""Audit 1, step 11 (31 Dec 2026), the part on branch all-companies: P6-4 and P7-2 companies with a new NSE symbol, P6-7 a first load that
asked not every quarter, P7-3 and P7-4 who lends, P7-7 a member of the 500 outside NSE's segment. Prices are SYNTHETIC unless a test
says "real". No network."""
from __future__ import annotations

import csv
import datetime as dt
import json

import pytest

from sources.nse_mcp import SourceDataError
from test_all_companies import STRUCT, detail, five, nse
from test_b6_renames import QUIET, RENAME_FIRST, ROW, F, RenameMcp, use_renames
from test_universe_store import LAST, SyntheticMcp, manifest
from universe import all_companies as ac
from universe import all_prices as ap
from universe import backfill, renames, store


# ---------------------------------------------------------------- P6-4: the reviewed rows
def test_the_renamed_companies_of_the_audit_and_the_others_have_a_row():
    rows = renames.load()
    assert rows["rejected"] == []
    for new, old in (("GUJENERGY", "GUJGASLTD"), ("CCAVENUE", "INFIBEAM"), ("VIYASH", "SEQUENT"), ("SETL", "SGLTL"), ("SIGMAADV", "MEGASOFT"),
                     ("BOSCH-HCIL", "JCHAC"), ("JSWDULUX", "AKZOINDIA"), ("BAJAJNIV", "MAHSCOOTER"), ("ALIVUS", "GLS"), ("LMW", "LAXMIMACH"),
                     ("EMBDL", "IBREALEST"), ("AEROPLANE", "AMIRCHAND"), ("ADOR", "ADORWELD"), ("RBA", "BURGERKING")):
        assert rows["accepted"][new]["old"] == old
    doc = json.loads(renames.RENAMES_FILE.read_text(encoding="utf-8"))
    listed = {r["symbol"] for r in ac.read_rows()}
    mine = [r for r in doc["renames"] if r["checked_on"] == "2026-12-31" and "Audit 1, P6-4" in r["basis"]]
    assert len(mine) == 89 and all(r["new"] in listed and r["old"] not in listed for r in mine)
    assert not {r["new"] for r in doc["renames"]} & {r["new"] for r in doc["not_joined"]}


def test_a_holiday_before_the_holiday_list_is_proven_by_nses_trading_days(tmp_path):
    hol, years = renames.load_holidays()
    assert {2021, 2022, 2023, 2024, 2025, 2026, 2027} <= years
    assert renames.sessions_between("2025-04-09", "2025-04-11", hol, years) == (0, 0)        # 10 Apr 2025, a holiday (ADORWELD -> ADOR)
    assert renames.sessions_between("2025-11-03", "2025-11-10", hol, years) == (3, 0)        # YAARI -> IBULLSLTD: not joined
    days = tmp_path / "d.csv"
    days.write_text("date\n2024-01-01\n2024-03-01\n")
    assert 2024 not in renames.load_holidays(trading_days=days)[1]                              # a part year proves nothing
    assert renames.load_holidays(tmp_path / "none.json", tmp_path / "none.csv") == (set(), set())


def test_new_pairs_are_found_and_only_named(tmp_path, capsys, monkeypatch):
    def put(root, sym, bars):
        store.write_gz(store.raw_path(root, sym), store.to_csv_bytes([{"date": d, "series": "EQ", "close": c, "prev_close": p} for d, c, p in bars],
                                                                       store.RAW_COLUMNS))
        return {"first_date": bars[0][0], "last_date": bars[-1][0], "status": "ok"}
    a, b = tmp_path / "a", tmp_path / "b"
    store.save_json(a / "manifest.json", {"symbols": {
        "STAYS": put(a, "STAYS", [("2025-01-01", 5.0, 5.0), ("2026-12-29", 6.0, 6.0)]),
        "ENDED": put(a, "ENDED", [("2025-01-01", 40.0, 40.0), ("2026-12-24", 50.5, 50.0)]),
        "OTHER": put(a, "OTHER", [("2025-01-01", 40.0, 40.0), ("2026-12-23", 77.0, 50.0)])}})
    store.save_json(b / "manifest.json", {"symbols": {
        "OLDER": put(b, "OLDER", [("2025-01-01", 5.0, 5.0), ("2026-12-29", 6.0, 6.0)]),
        "FRESH": put(b, "FRESH", [("2026-12-28", 51.0, 50.5), ("2026-12-29", 6.0, 6.0)]),       # Fri 25 Dec 2026 was a holiday
        "LATER": put(b, "LATER", [("2026-12-28", 78.0, 77.0), ("2026-12-29", 6.0, 6.0)])}})     # a session lies between: no pair
    monkeypatch.setattr(renames, "RENAMES_FILE", tmp_path / "none.json")
    assert renames.main(["find", "--store", str(a), "--store", str(b)]) == 0
    out = capsys.readouterr().out
    assert out.count("RENAME TO REVIEW") == 1 and '"new": "FRESH", "old": "ENDED"' in out and "1 pair(s)" in out
    two = renames.candidates({"P": ("2026-12-28", 9.0), "Q": ("2026-12-28", 9.0)}, {"N": ("2026-12-29", 9.0)})
    assert len(two) == 2 and all(r["more_than_one"] for r in two)                                 # the price alone does not decide


def _override(sym, day, factor):
    return {"symbol": sym, "event": "EQUITY_FACTOR", "ex_date": day, "factor": factor, "source_url": "https://example.invalid/x",
            "checked_on": "2026-12-31", "reviewer_note": "synthetic"}


def test_a_reviewed_event_of_the_old_symbol_counts_for_the_new_one(tmp_path, monkeypatch):
    before, after = "2023-06-01", RENAME_FIRST.isoformat()
    monkeypatch.setattr(backfill, "_OVERRIDES", {"accepted": {"OLDS": [_override("OLDS", before, 0.5), _override("OLDS", after, 0.2)]}})
    sf = {"old": "OLDS", "last_old_session": ROW["last_old_session"]}
    assert [r["ex_date"] for r in backfill._ca_override_rows("NEWS", sf)] == [before]              # not a row from after the rename
    assert backfill._ca_override_rows("NEWS") == backfill._ca_override_rows("NEWS", {"old": None}) == []
    backfill._OVERRIDES["accepted"]["NEWS"] = [_override("NEWS", before, 0.25)]
    assert [r["factor"] for r in backfill._ca_override_rows("NEWS", sf)] == [0.25]                 # its own row wins
    del backfill._OVERRIDES["accepted"]["NEWS"]
    use_renames(monkeypatch, tmp_path, [ROW])
    backfill.run(tmp_path / "st", ["NEWS"], F(RenameMcp()), **QUIET)
    e = manifest(tmp_path / "st")["symbols"]["NEWS"]
    assert [r["ex_date"] for r in e["corporate_actions"]["overrides"]] == [before]


def test_ccavenue_keeps_the_bonus_of_infibeam_and_its_own_merger_of_shares(monkeypatch):
    """The committed rows (real)."""
    monkeypatch.setattr(backfill, "_OVERRIDES", None)
    row = renames.load()["accepted"]["CCAVENUE"]
    got = backfill._ca_override_rows("CCAVENUE", {"old": row["old"], "last_old_session": row["last_old_session"]})
    assert {r["ex_date"]: r["factor"] for r in got} == {"2022-03-14": 0.5, "2026-10-13": 10.0}


# ---------------------------------------------------------------- P6-7: every quarter is asked
class Away(SyntheticMcp):
    """Z was away from NSE from 26 Oct 2023 to 19 Apr 2026 (as KENNAMET); W is simply new."""
    def __init__(self, **kw):
        super().__init__(listing={"W": dt.date(2026, 8, 3)}, **kw)

    def call(self, tool, a):
        out = super().call(tool, a)
        if tool == "get_stock_history" and a["symbol"] == "Z":
            out["data"] = [r for r in out["data"] if not "2023-10-26" <= r["date"] <= "2026-04-19"]
            if not out["data"]:
                raise SourceDataError("Symbol not found: Z")
        return out


def test_a_share_that_was_away_for_years_keeps_its_older_prices(tmp_path):
    assert backfill.run(tmp_path, ["Z", "W"], F(Away()), **QUIET) == 0
    m = manifest(tmp_path)["symbols"]
    dates = [b["date"] for b in store.read_bars(store.raw_path(tmp_path, "Z"))]
    assert dates[0] < "2022-01-01" and "2023-10-25" in dates and m["Z"]["history_starts_late"] is False
    assert m["W"]["first_date"] == "2026-08-03" and m["W"]["walk_rev"] == m["Z"]["walk_rev"] == backfill.WALK_REV
    assert any("without data" in n for n in m["W"]["notes"])


def test_the_older_first_loads_are_walked_once_more_and_only_when_asked(tmp_path):
    backfill.run(tmp_path, ["Z", "W", "Y"], F(Away()), **QUIET)
    m = manifest(tmp_path)                                    # as the first load of 29 Dec 2026 left it
    bars = [b for b in store.read_bars(store.raw_path(tmp_path, "Z")) if b["date"] >= "2026-04-20"]
    store.write_gz(store.raw_path(tmp_path, "Z"), store.to_csv_bytes(bars, store.RAW_COLUMNS))
    m["symbols"]["Z"].update(first_date="2026-04-20", history_starts_late=True, rows=len(bars))
    for s in m["symbols"].values():
        s.pop("walk_rev")
    store.save_json(tmp_path / "manifest.json", m)
    syms = ["Y", "Z", "W"]
    assert ap.left(syms, ap.manifest(tmp_path)) == ["Z", "W"] and ap.in_order(syms, ap.manifest(tmp_path)) == ["Z", "W", "Y"]
    mcp = Away()
    assert backfill.run(tmp_path, syms, F(mcp), **QUIET) == 0 and not [x for x in mcp.log if x[0] == "get_stock_history"]     # the evening job
    assert backfill.run(tmp_path, syms, F(Away()), whole_walk=True, **QUIET) == 0
    m = ap.manifest(tmp_path)
    assert m["symbols"]["Z"]["first_date"] < "2022-01-01" and any(n.startswith("EARLIER_BARS") for n in m["symbols"]["Z"]["notes"])
    assert ap.left(syms, m) == []
    mcp = Away()
    assert backfill.run(tmp_path, syms, F(mcp), whole_walk=True, **QUIET) == 0 and not [x for x in mcp.log if x[0] == "get_stock_history"]


def test_the_load_goes_on_for_a_new_rename_row_and_a_newer_day(tmp_path, monkeypatch):
    use_renames(monkeypatch, tmp_path, [])
    backfill.run(tmp_path / "st", ["NEWS", "Y"], F(RenameMcp()), **QUIET)
    m = ap.manifest(tmp_path / "st")
    assert ap.left(["Y", "NEWS"], m) == []
    use_renames(monkeypatch, tmp_path, [ROW])
    assert ap.left(["Y", "NEWS"], m) == ["NEWS"] and ap.in_order(["Y", "NEWS"], m) == ["NEWS", "Y"]
    backfill.run(tmp_path / "st", ["Y", "NEWS"], F(RenameMcp()), whole_walk=True, **QUIET)
    m = ap.manifest(tmp_path / "st")
    assert m["symbols"]["NEWS"]["stitched_from"]["old"] == "OLDS" and ap.left(["Y", "NEWS"], m) == []
    m["target_session"] = (LAST + dt.timedelta(days=1)).isoformat()
    assert ap.left(["Y", "NEWS"], m) == ["Y", "NEWS"]


# ---------------------------------------------------------------- P7-2, P7-7: who is on the list
def make(symbols, details=(), n500=(), **kw):
    rows, rep = ac.build(symbols, list(n500), [], list(details), STRUCT, asof="2026-12-30", **kw)
    return {r["symbol"]: r for r in rows}, rep


def test_a_reviewed_rename_carries_everything_over_to_the_new_symbol():
    kw = dict(details=[detail("OLDONE", "Housing Finance Company", "yes", name="Old One Ltd"), detail("OLD500", "Pharmaceuticals")],
              n500=[five("OLD500", "Healthcare", industry="Pharmaceuticals & Biotechnology", basic="Pharmaceuticals")])
    before, _ = make(nse(("OLDONE", "EQ"), ("OLD500", "EQ")), **kw)
    rows, rep = make(nse(("NEWONE", "BE"), ("NEW500", "EQ")), renamed={"OLDONE": "NEWONE", "OLD500": "NEW500", "NOTHERE": "X"}, **kw)
    assert sorted(rows) == ["NEW500", "NEWONE"] and rep["left_out"]["waiting"] == rep["not_in_segment"] == []
    assert rep["renamed"] == {"OLDONE": "NEWONE", "OLD500": "NEW500"}
    assert rows["NEWONE"] == {**before["OLDONE"], "symbol": "NEWONE", "series": "BE"} and rows["NEW500"] == {**before["OLD500"], "symbol": "NEW500"}
    same, rep = make(nse(("OLDONE", "EQ"), ("OLD500", "EQ")), renamed={"OLDONE": "NEWONE"}, **kw)       # NSE has not changed it yet
    assert same == before and rep["renamed"] == {}


def test_a_rename_without_a_row_is_named_and_the_company_stays_under_its_old_symbol():
    kw = dict(details=[detail("OLDONE", "Pharmaceuticals"), detail("GONE", "Pharmaceuticals")])
    days = dict(ended={"OLDONE": ("2026-12-28", 33.3), "GONE": ("2026-12-28", 50.0), "NOBODY": ("2026-12-28", 33.3)})
    rows, rep = make(nse(("NEWONE", "EQ"), ("IPO", "EQ")), began={"NEWONE": ("2026-12-29", 33.3), "IPO": ("2026-12-29", 100.0)}, **days, **kw)
    assert [(r["new"], r["old"]) for r in rep["rename_to_review"]] == [("NEWONE", "OLDONE")]
    assert list(rows) == ["OLDONE"] and rows["OLDONE"]["series"] == "" and rep["not_in_segment"] == ["OLDONE"]
    assert rep["left_out"]["waiting"] == ["IPO", "NEWONE"]
    rows, rep = make(nse(("NEWONE", "EQ")), **kw)                                                  # no prices given: as before
    assert rows == {} and rep["rename_to_review"] == [] and rep["left_out"]["waiting"] == ["NEWONE"]


def test_the_command_line_warns_about_a_rename(tmp_path, capsys):
    man = json.loads(ac.MANIFEST.read_text(encoding="utf-8"))
    syms, first, last = tmp_path / "s.csv", tmp_path / "q.json", tmp_path / "st"
    rows = [r for r in ac.read_rows() if r["series"] in ac.SERIES]
    syms.write_text("symbol,name,series\n" + "".join(f"{'NEWNAME' if r['symbol'] == '20MICRONS' else r['symbol']},,{r['series']}\n" for r in rows))
    for s, days in (("20MICRONS", ("2026-12-24", "2026-12-28")), ("OTHER", ("2026-12-24", "2026-12-29"))):
        store.write_gz(store.raw_path(last, s), store.to_csv_bytes([{"date": d, "series": "EQ", "close": 210.0} for d in days], store.RAW_COLUMNS))
    store.save_json(last / "manifest.json", {"symbols": {"20MICRONS": {"first_date": "2026-12-24", "last_date": "2026-12-28"},
                                                         "OTHER": {"first_date": "2026-12-24", "last_date": "2026-12-29"}}})
    first.write_text(json.dumps({"NEWNAME": {"date": "2026-12-29", "prev_close": 210.0}}))
    assert ac.main(["build", "--symbols", str(syms), "--asof", "2026-12-29", "--store", str(last), "--first-quotes", str(first),
                    "--out", str(tmp_path / "o.csv"), "--manifest", str(tmp_path / "m.json")]) == 0
    assert "::warning::NEWNAME looks like the new symbol of 20MICRONS" in capsys.readouterr().out
    got = {r["symbol"]: r for r in ac.read_rows(tmp_path / "o.csv")}
    assert len(got) == man["companies"] and got["20MICRONS"]["series"] == "" and "NEWNAME" not in got


def test_a_member_of_the_500_outside_the_segment_stays_without_a_series_and_is_named():
    rows, rep = make(nse(("AAA", "EQ")), [detail("AAA")], n500=[five("MOVED", "Healthcare"), {**five("TRUST", "Realty"), "series": "RR"}])
    assert rows["MOVED"]["series"] == "" and rows["MOVED"]["sector"] == "Healthcare" and rep["not_in_segment"] == ["MOVED"]
    assert rows["TRUST"]["series"] == "RR"                                                          # a property trust has a segment of its own


# ---------------------------------------------------------------- P7-3, P7-4: who lends
def test_a_group_that_lends_is_marked_apart_from_the_type_of_its_parent():
    own = five("HOLD", "Financial Services", "other_financial", "Finance", "Holding Company")
    rows, rep = make(nse(("HOLD", "EQ"), ("APP", "EQ"), ("PLAIN", "EQ")), [detail("HOLD", "Holding Company"), detail("APP", "Other Financial Services"),
                     detail("PLAIN", "Holding Company")], n500=[own], lending_groups={"HOLD", "APP", "AWAY"})
    assert {s: (r["financial_type"], r["lender_or_insurer"]) for s, r in rows.items()} == \
        {"HOLD": ("other_financial", "yes"), "APP": ("other_financial", "yes"), "PLAIN": ("other_financial", "no")}
    assert "lending_groups.csv" in rows["HOLD"]["classification_source"] and rep["lending_groups_not_on_the_list"] == ["AWAY"]


def test_the_committed_marks(tmp_path):
    by = {r["symbol"]: r for r in ac.read_rows()}
    eight = {"BAJAJFINSV", "TVSHLTD", "EDELWEISS", "CENTRUM", "PNBGILTS", "KISSHT", "FIBE", "MONEYVIEW"}
    assert ac.read_lending_groups() == eight and all(by[s]["lender_or_insurer"] == "yes" for s in eight | {"CHOLAHLDNG"})
    assert {by[s]["lender_or_insurer"] for s in ("JMFINANCIL", "MOTILALOFS", "NUVAMA", "360ONE")} == {"no"}       # open until Batch 7
    p = tmp_path / "l.csv"
    with open(p, "w", newline="") as fh:
        csv.writer(fh).writerows([["symbol", "why", "source", "reviewed_by", "reviewed_on"], ["AAA", "lends", "", "x", "2026-12-31"]])
    with pytest.raises(ac.CompanyListError, match="without a reason, a source or a date"):
        ac.read_lending_groups(p)


@pytest.mark.parametrize("industry, lender, ftype, answer", [
    ("Insurance", "no", "insurer", "yes"), ("Banks", "no", "bank", "yes"), ("Finance", "no", "", ""), ("Finance", "yes", "nbfc", "yes"),
    ("Capital Markets", "no", "", ""), ("Capital Markets", "", "", ""), ("Insurance Distributors", "no", "other_financial", "no"),
    ("Consumable Fuels", "no", "none", "no")])
def test_only_the_industry_above_is_known(industry, lender, ftype, answer):
    rows, _ = make(nse(("AAA", "EQ")), [detail("AAA", industry, lender)])
    assert (rows["AAA"]["financial_type"], rows["AAA"]["lender_or_insurer"]) == (ftype, answer)
