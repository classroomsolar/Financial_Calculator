"""Batch 7 (point 6; D218, D237, D238, D260; G388): the own quality score from profit, equity and debt, its figures and the switch.
Made-up figures, except the examples of D237, which are read from the saved figures (a saved number never changes, D237 (8))."""
from __future__ import annotations

import csv
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import decision_helpers as H  # noqa: E402

import company_figures as cf  # noqa: E402
import run_daily  # noqa: E402
import scoring  # noqa: E402
import validate_latest_json as V  # noqa: E402
from decision import case_against, synthetic  # noqa: E402
from ops import expiry  # noqa: E402
from universe import all_companies  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TODAY = dt.date(2027, 1, 1)
OWN = {"quality_source": "own_score"}


def year(end, profit, equity, debt=0.0, eps=None, shares=None, months=12, sym="A", source="s"):
    return {"symbol": sym, "year_end": end, "months": months, "basis": "consolidated", "net_profit_cr": profit, "eps_rs": eps, "equity_cr": equity,
            "borrowings_cr": debt, "shares_cr": shares, "source": source}


def years(profits, equity=1000, last=2026, **kw):
    n = len(profits)
    return [year(f"{last - n + 1 + i}-03-31", p, equity, **kw) for i, p in enumerate(profits)]


def saved(tmp_path, rows, **man):
    cf.write(rows, {"sources": {"s": {"read_on": "2026-12-29"}}, **man}, tmp_path)
    return tmp_path


# ---------------------------------------------------------------- the three questions
def test_the_examples_of_d237():
    """The 500 of 29 Dec 2026 with the lenders of that day (the groups of D254 came two days later)."""
    rows, _ = cf.read()
    n500 = {r["symbol"] for r in rows if r["source"] == "connector 2026-12-29"}
    groups = set(all_companies.read_lending_groups())
    lenders = {s: "no" if s in groups else v for s, v in cf.lender_marks().items()}
    day, by = dt.date(2026, 12, 29), {}
    for r in rows:
        if r["symbol"] in n500 and r["source"] == "connector 2026-12-29":
            by.setdefault(r["symbol"], []).append(r)
    for sym, want in {"INOXINDIA": (29.7, 25.9, 0.07), "VOLTAS": (5.7, 2.5, 0.16), "HDFCBANK": (15.0, 13.7, None)}.items():
        a = cf.answers(by[sym], day)
        assert (round(a["profit"], 1), round(a["weak"], 1)) == want[:2] and a["asof"] == "2026-03-31", sym
        assert want[2] is None or round(a["debt"], 2) == want[2], sym
    got = cf.score_universe(n500, today=day, lenders=lenders)
    assert {s: round(100 * got[s]["score"]) for s in ("INOXINDIA", "VOLTAS", "HDFCBANK", "BAJAJFINSV")} == {
        "INOXINDIA": 85, "VOLTAS": 30, "HDFCBANK": 59, "BAJAJFINSV": 34}
    marks = {"INOXINDIA": (88, 94, 71), "VOLTAS": (13, 22, 55), "HDFCBANK": (47, 71)}
    for s, want in marks.items():
        assert all(abs(got[s]["parts"][q][1] - m) <= 1 for q, m in zip(("profit", "weak", "debt"), want)), s
    assert "debt" not in got["HDFCBANK"]["parts"] and got["ENRIN"]["status"] == got["TMCV"]["status"] == cf.FEW


def test_middle_of_three_weakest_of_five_debt_of_the_last():
    a = cf.answers(years([10, 300, 100, 120, 500, 140], debt=250.0), TODAY)
    assert (a["profit"], a["weak"], a["debt"], a["years"], a["asof"]) == (14.0, 10.0, 0.25, 5, "2026-03-31")          # the year of 10 is the sixth
    first, second = years([100, 100, 100])[:2]
    grown = [first, second, year("2026-03-31", 150, 2000)]
    assert cf.answers(grown, TODAY)["weak"] == 10.0 and cf.answers(grown, TODAY)["profit"] == 10.0                    # 150 on (1000 + 2000) / 2


def test_only_the_owners_part_of_the_profit_counts():
    half = cf.answers(years([100] * 4, eps=5.0, shares=10), TODAY)
    assert half["profit"] == 5.0 and half["outside"] == "taken off"
    assert cf.answers(years([100] * 4, eps=10.0, shares=10), TODAY)["outside"] == "none"
    for kw in ({"eps": None, "shares": 10}, {"eps": 0, "shares": 10}, {"eps": 20.0, "shares": 10}):                    # no EPS, or fewer shares then
        a = cf.answers(years([100] * 4, **kw), TODAY)
        assert a["profit"] == 10.0 and a["outside"] == "not known"
    assert cf.answers(years([1] * 4, eps=0.0, shares=300), TODAY)["profit"] == 0.1                                     # a rounded EPS proves nothing
    assert cf.answers(years([-50] * 4, eps=-1.0, shares=10), TODAY)["profit"] == -5.0
    with_file = years([100] * 3, last=2026, eps=5.0, shares=10) + [year("2027-03-31", 100, 1000, eps=5.0)]             # a file has no number of shares
    assert cf.answers(with_file, dt.date(2027, 7, 1))["profit"] == 5.0


def test_equity_of_zero_or_less_is_the_lowest_answer(tmp_path):
    bad = cf.answers([year("2024-03-31", 50, 100), year("2025-03-31", 50, -10), year("2026-03-31", 50, -5, 20)], TODAY)
    assert bad["weak"] == cf.LOWEST and bad["debt"] == float("inf")
    d = saved(tmp_path, years([10] * 3) + years([20] * 3, sym="B") + [year(f"{y}-03-31", 50, -5, 20, sym="C") for y in (2024, 2025, 2026)])
    got = cf.score_universe("ABC", today=TODAY, lenders=dict.fromkeys("ABC", "no"), folder=d)
    assert got["C"]["score"] == 0 and got["C"]["parts"]["profit"] == [None, 0] and got["C"]["parts"]["debt"] == [None, 0]
    assert got["B"]["score"] > got["A"]["score"] > 0
    json.dumps(got, allow_nan=False)


@pytest.mark.parametrize("rows,status", [
    ([], cf.MISSING), (years([10, 10]), cf.FEW), (years([10] * 4, last=2024), cf.OLD),
    ([year(f"{y}-03-31", None, 1000) for y in (2024, 2025, 2026)], cf.MISSING),
    (years([10, 10]) + [year("2026-12-31", 10, 1000, months=9)], cf.FEW),                                              # nine months are no full year
    ([year(f"{y}-03-31", 10, 1000) for y in (2012, 2013, 2026)], cf.FEW),                                              # years of long ago do not help
    (years([10] * 3), cf.OK), ([year(f"{y}-03-31", 10, 1000) for y in (2022, 2024, 2026)], cf.OK)])                    # one missing year does no harm
def test_who_gets_no_score(rows, status):
    assert cf.answers(rows, TODAY)["status"] == status


def test_a_year_counts_for_24_months_to_the_day():
    rows = years([10] * 3, last=2025)
    assert cf.answers(rows, dt.date(2027, 3, 31))["status"] == cf.OK and cf.answers(rows, dt.date(2027, 4, 1))["status"] == cf.OLD
    leap = [year(f"{y}-02-28", 10, 1000) for y in (2022, 2023)] + [year("2024-02-29", 10, 1000)]
    assert cf.answers(leap, dt.date(2026, 2, 28))["status"] == cf.OK and cf.answers(leap, dt.date(2026, 3, 1))["status"] == cf.OLD


def test_a_year_without_a_length_counts_when_the_one_before_ended_twelve_months_earlier():
    rows = [year(e, 10, 1000, months=None) for e in ("2022-12-31", "2024-03-31", "2025-03-31", "2026-03-31")]
    assert cf.answers(rows, TODAY) == {"status": cf.FEW, "asof": "2026-03-31", "years": 2, "source": "s"}              # 2022 and the 15 months are out


def test_lenders_are_not_asked_about_debt_and_an_unknown_one_gets_no_score(tmp_path):
    rows = [r for i, s in enumerate("ABCD") for r in years([10 * (i + 1)] * 3, sym=s, debt=100.0 * (4 - i))]
    for r in rows:
        if r["symbol"] in "AD":
            r["borrowings_cr"] = None
    got = cf.score_universe("ABCD", today=TODAY, lenders={"A": "yes", "B": "no", "C": "", "D": "no"}, folder=saved(tmp_path, rows))
    assert [got[s]["status"] for s in "ABCD"] == [cf.OK, cf.OK, cf.LENDER, cf.MISSING]
    assert set(got["A"]["parts"]) == {"profit", "weak", "years", "outside"} and "debt" in got["B"]["parts"]
    assert got["B"]["source"] == "mcapital.in, 2026-12-29" and got["B"]["asof"] == "2026-03-31"


def test_the_list_in_use_wins_only_when_it_knows():
    known = cf.lender_marks()
    got = cf.lender_marks([{"symbol": "SVATANTRA", "lender_or_insurer": ""}, {"symbol": "INOXINDIA", "lender_or_insurer": "yes"}, {"symbol": "HDFCBANK"}])
    assert (got["SVATANTRA"], got["INOXINDIA"], got["HDFCBANK"]) == ("yes", "yes", known["HDFCBANK"]) and known["INOXINDIA"] == "no"


def test_a_renamed_company_keeps_its_figures(tmp_path):
    d = saved(tmp_path, years([10] * 3, sym="OLD") + years([20] * 3, sym="B"))
    got = cf.score_universe(["NEW", "B"], today=TODAY, lenders={"NEW": "no", "B": "no"}, renamed={"OLD": "NEW"}, folder=d)
    assert got["NEW"]["status"] == cf.OK


# ---------------------------------------------------------------- unreadable figures
def test_broken_figures_give_no_score_and_say_so(tmp_path):
    d = saved(tmp_path, years([10] * 3))
    with open(d / "figures.csv", "a", encoding="utf-8") as fh:
        fh.write("\n")
    for folder in (d, tmp_path / "nowhere"):
        got = cf.score_universe("AB", today=TODAY, lenders={}, folder=folder)
        s = cf.state(got, folder)
        assert {v["status"] for v in got.values()} == {cf.MISSING} and s["status"] == "failed" and s["error"]


def test_too_few_companies_with_a_score_is_a_fault(tmp_path):
    d = saved(tmp_path, years([10] * 3))
    got = cf.score_universe("ABC", today=TODAY, lenders=dict.fromkeys("ABC", "no"), folder=d)
    assert cf.state(got, d)["status"] == "failed" and "only 1 of 3" in cf.state(got, d)["error"]


def test_a_row_twice_or_without_a_source_is_refused(tmp_path):
    for rows in (years([10]) * 2, years([10], source="nobody")):
        with pytest.raises(cf.FiguresError):
            cf.read(saved(tmp_path, rows))


def test_the_saved_figures():
    rows, man = cf.read()
    listed = {r["symbol"] for r in all_companies.read_rows()}
    have = {r["symbol"] for r in rows}
    assert len(have & listed) > 0.95 * len(listed) and not have & set(man["held_back"])
    assert all(r["borrowings_cr"] is None for r in rows if r["year_end"] < cf.DEBT_FROM)
    assert all(s["read_on"] and s["what"] for s in man["sources"].values()) and man["companies"] == len(have)
    got = cf.score_universe(listed, today=TODAY, lenders=cf.lender_marks())
    assert cf.state(got)["status"] == "ok" and cf.state(got)["scored"] > 0.95 * len(listed)
    assert all(v["source"] and v["asof"] for v in got.values() if v["score"] is not None)
    lent = cf.lender_marks()
    assert [lent[s] for s in ("SVATANTRA", "INCRDFIN", "JMFINANCIL", "MOTILALOFS", "NUVAMA", "360ONE")] == ["yes", "yes", "no", "no", "no", "no"]


# ---------------------------------------------------------------- the file of June and December
HEAD = ["Company", "NSE symbol", "Basis"]
WHAT = (("Annual profit & loss", "Net Profit"), ("Annual profit & loss", "EPS in Rs"), ("Balance sheet", "Equity Capital"),
        ("Balance sheet", "Reserves"), ("Balance sheet", "Borrowings"))


def june_file(tmp_path, companies, ends=("Mar 2026", "Mar 2027"), name="june.csv"):
    """companies {symbol: {end: (profit, eps, capital, reserves, debt)}}"""
    cols = [f"{a}: {b} {e}" for a, b in WHAT for e in ends] + ["Balance sheet: Borrowing Mar 2019"]
    with open(tmp_path / name, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(HEAD + cols)
        for s, y in companies.items():
            w.writerow([s, s, "consolidated"] + [y.get(e, ("",) * 5)[i] for i in range(5) for e in ends] + [""])
    return tmp_path / name


@pytest.fixture()
def june(tmp_path, monkeypatch):
    monkeypatch.setattr(cf, "MIN_COMPANIES", 2)
    d = saved(tmp_path / "figures", years([100] * 3, sym="A", debt=50.0) + years([100] * 3, sym="B") + years([100] * 3, sym="C"), held_back=["HELD"])
    (tmp_path / "list.csv").write_text("symbol\n", encoding="utf-8")
    monkeypatch.setattr(all_companies, "read_rows", lambda p=None: [{"symbol": s} for s in ("A", "B", "C", "NEW", "HELD")])

    def load(companies, **kw):
        return cf.main(["add-file", "--from", str(june_file(tmp_path, companies, **kw)), "--date", "2027-06-25", "--list", str(tmp_path / "list.csv")], d)
    return load, d


SAME = (100, "", 10, 990, 0)


def test_the_file_adds_only_newer_full_years_and_never_changes_a_saved_one(june, capsys):
    load, d = june
    before = cf.read(d)[0]
    assert load({"A": {"Mar 2026": (100, "", 10, 990, 50), "Mar 2027": (120, 1, 10, 1090, 40)}, "B": {"Mar 2026": SAME, "Mar 2027": (1, 1, 1, 1, 1)},
                 "C": {"Mar 2026": SAME}, "NEW": {"Mar 2026": SAME, "Mar 2027": SAME}, "HELD": {"Mar 2027": SAME}, "STRANGER": {"Mar 2027": SAME}}) == 0
    rows, man = cf.read(d)
    assert [r for r in rows if r["source"] == "s"] == before
    new = {(r["symbol"], r["year_end"]): r for r in rows if r["source"] == "file 2027-06-25"}
    assert set(new) == {("A", "2027-03-31"), ("B", "2027-03-31"), ("NEW", "2026-03-31"), ("NEW", "2027-03-31")}
    assert new["A", "2027-03-31"]["equity_cr"] == 1100 and new["A", "2027-03-31"]["borrowings_cr"] == 40
    assert man["review_by"] == "2027-12-31" and json.loads(capsys.readouterr().out)["new_years"] == 4
    assert load({"A": {"Mar 2027": SAME}, "B": {"Mar 2027": SAME}}) == 1                                                  # the same day a second time
    assert "REFUSED" in capsys.readouterr().out


def test_a_restated_year_is_named_and_not_taken(june):
    load, d = june
    many = {"A": {"Mar 2026": (100, "", 10, 990, 50)}, "B": {"Mar 2026": SAME}, "C": {"Mar 2026": SAME}}
    cf.write(cf.read(d)[0] + [r for i in range(9) for r in years([100] * 3, sym=f"X{i}")], cf.read(d)[1], d)
    all_companies.read_rows = lambda p=None: [{"symbol": s} for s in ("A", "B", "C", *(f"X{i}" for i in range(9)))]     # undone with the fixture
    many.update({f"X{i}": {"Mar 2026": SAME} for i in range(9)})
    many["B"] = {"Mar 2026": (140, "", 10, 990, 0), "Mar 2027": SAME}
    assert load(many) == 0
    rows, man = cf.read(d)
    assert [r["net_profit_cr"] for r in rows if r["symbol"] == "B"] == [100] * 4
    assert man["sources"]["file 2027-06-25"]["restated_not_taken"] == [{"symbol": "B", "year_end": "2026-03-31", "what": ["net_profit_cr"]}]


def test_a_file_in_other_units_a_part_of_a_file_or_another_file_changes_nothing(june, tmp_path, capsys):
    load, d = june
    raw = (d / "figures.csv").read_bytes()
    lakh = {s: {"Mar 2026": (10000, "", 1000, 99000, 0), "Mar 2027": SAME} for s in "ABC"}
    assert load(lakh) == 1 and "other units" in capsys.readouterr().out
    assert load({"A": {"Mar 2027": SAME}}) == 1 and "only 1 companies" in capsys.readouterr().out
    (tmp_path / "x.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    assert cf.main(["add-file", "--from", str(tmp_path / "x.csv"), "--date", "2027-06-25"], d) == 1
    assert (d / "figures.csv").read_bytes() == raw


def test_a_file_without_equity_and_debt_changes_nothing(june, capsys):
    """D238 (3): the last full year goes on counting."""
    load, d = june
    raw = (d / "figures.csv").read_bytes()
    assert load({s: {"Mar 2026": SAME if s != "A" else (100, "", 10, 990, 50), "Mar 2027": (150, 1, "", "", "")} for s in "ABC"}) == 0
    assert (d / "figures.csv").read_bytes() == raw and "nothing new" in capsys.readouterr().out


def test_a_year_of_odd_length_and_a_standalone_year_in_the_file(tmp_path):
    p = tmp_path / "f.csv"
    cols = [f"{a}: {b} {e}" for e in ("Mar 2026 15m", "Mar 2025 (S)") for a, b in WHAT[:1]] + [f"{a}: {b} {e}" for e in ("Mar 2026", "Mar 2025 (S)") for a, b in WHAT[2:]]
    with open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(HEAD + cols + ["Balance sheet: Borrowing Mar 2019"])
        w.writerow(["a", "A", "consolidated", 10, 7, 1, 2, 3, 4, 5, 6, ""])
        w.writerow(["b", "B", "standalone", 10, 7, 1, 2, 3, 4, 5, 6, ""])
    got = cf.read_file(p)
    assert [(r["year_end"], r["months"]) for r in got["A"]] == [("2026-03-31", 15)]
    assert [(r["year_end"], r["months"], r["equity_cr"]) for r in got["B"]] == [("2025-03-31", 12, 9), ("2026-03-31", 15, 3)]


# ---------------------------------------------------------------- the switch
def test_the_switch_stands_on_the_lists_until_batch_9():
    assert H.MODEL["quality_source"] == "nse_quality_lists"


def own_run(tmp_path, **kw):
    syms = [r["symbol"] for r in synthetic.universe_rows()]
    return H.run(H.env(tmp_path), model=OWN, quality_scores=kw.pop("scores", None) or synthetic.own_scores(syms, H.NOW.date()), **kw)["doc"]


def test_a_list_with_the_own_score(tmp_path):
    d = own_run(tmp_path)
    assert V.validate(d, "2.1") == [] and d["model"]["quality_source"] == "own_score"
    assert d["pipeline_status"]["sources"]["company_figures"]["status"] == "ok" and "quality_lists" not in d["pipeline_status"]["sources"]
    short = sorted(w["symbol"] for w in d["watchlist"])[0]
    rows = {w["symbol"]: w for w in d["watchlist"]}
    assert cf.FEW in rows[short]["reasons"] and rows[short]["rank"] is None
    ranked = [w for w in d["watchlist"] if w["rank"]]
    assert ranked and all(w["components"]["quality_parts"] and "quality_members" not in w["components"] and w["components"]["quality_asof"] for w in ranked)


def test_without_figures_there_is_no_new_buy(tmp_path):
    syms = [r["symbol"] for r in synthetic.universe_rows()]
    gone = cf.score_universe(syms, today=H.NOW.date(), lenders={}, folder=tmp_path / "nowhere")
    d = own_run(tmp_path / "e", scores=gone)
    assert V.validate(d, "2.1") == [] and not [a for a in d["actions"] if a["action"] == "BUY"]
    assert "QUALITY_FIGURES_MISSING" in json.dumps(d["freshness"]) and not [w for w in d["watchlist"] if w["rank"]]


def test_weak_figures_take_the_buy_away():
    """D260 (4): with the lists the point means "in none of them", with the own score "below the middle of the ranked stocks"."""
    own = {"quality_parts": {"profit": [1, 1]}}
    assert scoring.momentum_only({"quality_score": 0, "quality_pct": 0.3}) == 0
    assert scoring.momentum_only({"quality_score": 0.2, "quality_pct": 0.3}) is None
    assert scoring.momentum_only({"quality_score": 0.2, "quality_pct": 0.3, **own}) == 0.3
    assert scoring.momentum_only({"quality_score": 0, "quality_pct": 0.5, **own}) is None
    assert scoring.momentum_only(None) is None
    assert "scoring.momentum_only" in case_against.__doc__


def test_one_run_with_the_own_score_from_the_command_line(tmp_path, capsys):
    out = tmp_path / "latest.json"
    assert run_daily.main(["--dry-run", "--quality", "own_score", "--now", H.NOW.isoformat(), "--out", str(out)]) == 0
    assert capsys.readouterr().out.rstrip().splitlines()[-1].startswith("PASS ")
    assert json.loads(out.read_text(encoding="utf-8"))["model"]["quality_source"] == "own_score"


def test_the_mail_asks_for_the_next_file_only_when_the_score_is_in_use(tmp_path):
    import shutil
    cfg = tmp_path / "config"
    shutil.copytree(ROOT / "engine" / "config", cfg, ignore=shutil.ignore_patterns("universe", "quality_lists"))
    rows = lambda: [r for r in expiry.report(dt.date(2027, 7, 1), cfg) if r["family"] == "company_figures"]  # noqa: E731
    assert rows() == []
    m = json.loads((cfg / "model.json").read_text(encoding="utf-8"))
    (cfg / "model.json").write_text(json.dumps({**m, **OWN}), encoding="utf-8")
    man = json.loads((cfg / "company_figures" / "manifest.json").read_text(encoding="utf-8"))
    (cfg / "company_figures" / "manifest.json").write_text(json.dumps({**man, "review_by": "2027-06-30"}), encoding="utf-8")
    assert [r["expired"] for r in rows()] == [True]


# ---------------------------------------------------------------- the job for the file of June and December
def test_the_job_takes_an_upload_and_the_big_file_never_reaches_main():
    wf = (ROOT / ".github" / "workflows" / "company_figures.yml").read_text(encoding="utf-8")
    assert "branches-ignore: [main, all-companies]" in wf and 'paths: ["mcapital*.csv"]' in wf and "ref: main" in wf
    take, pr, gone = wf.split("- name: ")[1:]
    assert "add-file --from" in take and "git add engine/config/company_figures\n" in pr and "HEAD:main" not in wf
    assert "if: always()" in gone and "--delete" in gone
    book = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "`company-figures`" in book and "*Company figures.*" in book and "see \"Company figures\" below" in book
