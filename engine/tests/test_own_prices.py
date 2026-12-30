"""G381, G382 (D212): the two public price files of the browser's My money page. SYNTHETIC data; AMFI rows recorded 7 Dec 2026."""
import datetime as dt
import json
from pathlib import Path

import pytest
import yaml

from sources import own_prices as op

REPO = Path(__file__).resolve().parents[2]
REC = REPO / "engine" / "tests" / "fixtures" / "recorded_2026_12_07"
HOL = {"dates": {dt.date(2026, 12, 25): "Christmas"}}


def at(day, hour=23):
    return dt.datetime.fromisoformat(f"{day}T{hour:02d}:40:00+05:30")


class Client:
    """NSE's two answers. SEEN = the quotes given so far, so the history says the same as the quotes (audit 1, P6-1); `other` =
    {(symbol, day): series} of the days on which NSE's one row is another paper; `silent` = shares whose history does not answer."""
    SEEN: dict = {}

    def __init__(self, actions=None, fail=(), other=None, silent=()):
        self.actions, self.fail, self.asked, self.other, self.silent, self.history = actions or {}, set(fail), [], other or {}, set(silent), []

    @classmethod
    def see(cls, quotes):
        cls.SEEN.update({(s, x["date"]): x for s, x in quotes.items()})
        return quotes

    def series_rows(self, sym, months, end):
        self.history.append((sym, months, end))
        if sym in self.silent:
            raise OSError("no answer")
        return [{"date": d, "series": self.other.get((s, d), "EQ"), "open": x["open"], "close": x["close"], "prevClose": x["prev_close"]}
                for (s, d), x in sorted(self.SEEN.items()) if s == sym and d <= end]

    def corporate_actions(self, sym, a, b):
        self.asked.append((sym, a, b))
        if sym in self.fail:
            raise OSError("no answer")
        return self.actions.get(sym, [])


def q(close, day, prev=None, open_=None):
    return {"close": close, "date": day, "prev_close": prev if prev is not None else close, "open": open_ if open_ is not None else (prev or close)}


def run(days, client=None):
    doc = None
    for day, quotes in days:
        doc, log = op.update_closes(doc, Client.see(quotes), client or Client(), now=at(day), holidays=HOL)
        assert op.check_closes(doc) == [], op.check_closes(doc)
    return doc, log


def closes(doc, sym):
    p = doc["stocks"][sym]["p"]
    return [(doc["dates"][i], v) for i, v in zip(p[::2], p[1::2])]


def test_the_highest_close_since_any_day_and_the_last_close():
    doc, _ = run([("2026-12-21", {"AAA": q(100, "2026-12-21")}), ("2026-12-22", {"AAA": q(120, "2026-12-22", 100)}), ("2026-12-23", {"AAA": q(110, "2026-12-23", 120)}),
                  ("2026-12-24", {"AAA": q(105, "2026-12-24", 110)})])
    assert closes(doc, "AAA") == [("2026-12-22", 120), ("2026-12-23", 110), ("2026-12-24", 105)]
    assert doc["asof"] == "2026-12-24" and doc["since"] == "2026-12-21" and doc["stocks"]["AAA"]["f"] == 0


def test_a_second_run_on_the_same_day_changes_nothing():
    days = [("2026-12-23", {"AAA": q(100, "2026-12-23")}), ("2026-12-24", {"AAA": q(90, "2026-12-24", 100)})]
    one, _ = run(days)
    two, _ = op.update_closes(one, days[-1][1], Client(), now=at("2026-12-24"), holidays=HOL)
    assert two["stocks"] == one["stocks"] and two["dates"] == one["dates"]


def test_a_split_is_applied_and_is_no_fall():
    """The shape of BOSCHLTD on 23 Dec 2026: NSE's previous close stays the old one, two actions on one day."""
    acts = [{"exDate": "2026-12-23", "actionType": "SPLIT", "adjustmentFactor": 0.2}, {"exDate": "2026-12-23", "actionType": "BONUS", "adjustmentFactor": 0.25}]
    c = Client({"AAA": acts})
    doc, log = run([("2026-12-22", {"AAA": q(54735, "2026-12-22")}), ("2026-12-23", {"AAA": q(2736, "2026-12-23", 54735, 2815)})], c)
    assert closes(doc, "AAA") == [("2026-12-22", 2736.75), ("2026-12-23", 2736)]
    assert doc["stocks"]["AAA"]["e"] == [["2026-12-23", 0.05]] and c.asked == [("AAA", "2026-12-22", "2026-12-23")] and not log["unexplained"]


@pytest.mark.parametrize("act,fail", [([], ()), ([{"exDate": "2026-12-23", "actionType": "OTHER", "purpose": "Demerger", "adjustmentFactor": 1.0}], ()),
                                      ([{"exDate": "2026-12-23", "actionType": "SPLIT", "adjustmentFactor": None}], ()), ([], ("AAA",))])
def test_a_jump_nobody_explains_starts_again_and_asks_for_a_check(act, fail):
    doc, log = run([("2026-12-22", {"AAA": q(1000, "2026-12-22")}), ("2026-12-23", {"AAA": q(500, "2026-12-23", 1000, 505)})], Client({"AAA": act}, fail))
    assert closes(doc, "AAA") == [("2026-12-23", 500)] and doc["stocks"]["AAA"]["f"] == 1
    assert doc["stocks"]["AAA"]["e"] == [["2026-12-23", None]] and log["unexplained"] == ["AAA"]


def test_a_mild_demerger_is_found_too():
    act = [{"exDate": "2026-12-23", "actionType": "OTHER", "purpose": "Scheme Of Arrangement", "adjustmentFactor": 1.0}]
    doc, _ = run([("2026-12-22", {"AAA": q(1000, "2026-12-22")}), ("2026-12-23", {"AAA": q(830, "2026-12-23", 1000, 840)})], Client({"AAA": act}))
    assert doc["stocks"]["AAA"]["e"] == [["2026-12-23", None]]


def test_a_bad_day_without_an_action_is_a_real_fall():
    act = [{"exDate": "2026-12-23", "actionType": "DIVIDEND", "purpose": "Interim Dividend", "adjustmentFactor": 1.0}]
    doc, log = run([("2026-12-22", {"AAA": q(1000, "2026-12-22")}), ("2026-12-23", {"AAA": q(810, "2026-12-23", 1000, 900)})], Client({"AAA": act}))
    assert closes(doc, "AAA") == [("2026-12-22", 1000), ("2026-12-23", 810)] and "e" not in doc["stocks"]["AAA"] and log["ca_asked"] == 1


def test_a_quiet_share_asks_nothing_and_a_share_that_did_not_trade_keeps_its_date():
    c = Client()
    doc, _ = run([("2026-12-23", {"AAA": q(100, "2026-12-23"), "BBB": q(50, "2026-12-23"), "CCC": q(5, "2026-12-23")}),
                  ("2026-12-24", {"AAA": q(98, "2026-12-24", 100), "BBB": q(50, "2026-12-23"), "CCC": q(5, "2026-12-24")})], c)
    assert c.asked == [] and closes(doc, "BBB") == [("2026-12-23", 50)]


def test_a_share_without_a_close_leaves_after_45_days():
    doc, _ = run([("2026-10-30", {"AAA": q(100, "2026-10-30"), "BBB": q(50, "2026-10-30")}), ("2026-12-11", {"AAA": q(100, "2026-12-11")})])
    assert "BBB" in doc["stocks"]
    doc, log = op.update_closes(doc, {"AAA": q(100, "2026-12-24")}, Client(), now=at("2026-12-24"), holidays=HOL)
    assert "BBB" not in doc["stocks"] and log["dropped"] == ["BBB"]


def test_replies_that_cannot_be_right_are_refused():
    doc, _ = run([("2026-12-24", {"AAA": q(100, "2026-12-24")})])
    with pytest.raises(op.OwnPricesError, match="older than the file"):
        op.update_closes(doc, {"AAA": q(100, "2026-12-23")}, Client(), now=at("2026-12-26"), holidays=HOL)
    with pytest.raises(op.OwnPricesError, match="no NSE session"):
        op.update_closes(None, {"AAA": q(100, "2026-12-25")}, Client(), now=at("2026-12-26"), holidays=HOL)
    with pytest.raises(op.OwnPricesError, match="no usable close"):
        op.update_closes(None, {"AAA": q(100, "2026-12-29")}, Client(), now=at("2026-12-26"), holidays=HOL)     # a day that has not been


@pytest.mark.parametrize("change", [lambda d: d["stocks"]["AAA"].update(p=[0, 100, 0, 90]), lambda d: d["stocks"]["AAA"].update(p=[0, 90, 1, 100]),
                                    lambda d: d["stocks"]["AAA"].update(p=[0, 100, 9, 90]), lambda d: d["stocks"]["AAA"].update(p=[]), lambda d: d.update(dates=["2026-12-24", "2026-12-23"]),
                                    lambda d: d["stocks"]["AAA"].update(e=[["soon", 0.5]]), lambda d: d["stocks"]["AAA"].update(owner="x"), lambda d: d.update(stocks={})])
def test_a_damaged_file_is_named(change):
    doc, _ = run([("2026-12-23", {"AAA": q(100, "2026-12-23")}), ("2026-12-24", {"AAA": q(90, "2026-12-24", 100)})])
    change(doc)
    assert op.check_closes(doc)


# ---------------------------------------------------------------- funds
NAV = """Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date

Open Ended Schemes(Equity Scheme - ELSS)

Synthetic Mutual Fund

900001;INFSYN000001;-;Synthetic ELSS Fund;Direct Plan;Growth Option;102.5;24-Dec-2026
900002;INFSYN000002;-;Synthetic ELSS Fund;Direct Plan;IDCW Option;20.5;24-Dec-2026
900003;INFSYN000003;-;Synthetic ELSS Fund;Regular Plan;Growth;99.5;24-Dec-2026

Open Ended Schemes(Other Scheme - FoF Domestic)

900004;INFSYN000004;-;Synthetic Gold ETF Fund of Fund;Direct Plan;Growth;33.1;23-Dec-2026
900005;INFSYN000005;-;Synthetic Nifty FoF;Direct Plan;Growth;11;24-Dec-2026

Open Ended Schemes(Debt Scheme - Liquid Fund)

900006;INFSYN000006;-;Synthetic Liquid Fund;Direct Plan;Growth;2500.1234;24-Dec-2026
900007;INFSYN000007;-;Synthetic Old Fund;Direct Plan;Growth;10;01-Jan-2024
900008;INFSYN000008;-;Synthetic No Price Fund;Direct Plan;Growth;N.A.;24-Dec-2026
"""


def test_growth_plans_with_name_plan_kind_and_nav():
    d = op.build_funds(NAV, now=at("2026-12-26"), source="test")
    assert op.check_funds(d) == [] and d["asof"] == "2026-12-24"
    assert d["funds"] == [["900001", "Synthetic ELSS Fund", "D", "equity", 102.5, "2026-12-24"], ["900003", "Synthetic ELSS Fund", "R", "equity", 99.5, "2026-12-24"],
                          ["900004", "Synthetic Gold ETF Fund of Fund", "D", "commodity", 33.1, "2026-12-23"], ["900005", "Synthetic Nifty FoF", "D", None, 11.0, "2026-12-24"],
                          ["900006", "Synthetic Liquid Fund", "D", "liquid", 2500.1234, "2026-12-24"]]


def test_the_real_amfi_layout_is_read():
    d = op.build_funds((REC / "amfi_navall_head.txt").read_text(encoding="utf-8"), now=at("2026-12-07"), source="test")
    by = {x[0]: x for x in d["funds"]}
    assert op.check_funds(d) == [] and by["129008"][1:5] == ["Franklin India Banking & PSU Debt Fund", "D", "debt", 25.4706] and "129009" not in by


# ---------------------------------------------------------------- the job
def write_symbols(tmp_path, n):
    p = tmp_path / "s.csv"
    p.write_text("symbol,name,series\n" + "".join(f"S{i:04d},,EQ\n" for i in range(n)), encoding="utf-8")
    return p


class Full(Client):
    def __init__(self, day, answer=1.0, broken=()):
        super().__init__()
        self.day, self.answer, self.broken, self.calls = day, answer, set(broken), 0

    def bulk_quote(self, syms):
        self.calls += 1
        if self.calls in self.broken:
            raise OSError("reset")
        assert len(syms) <= 50
        return {s: q(100, self.day) for s in syms[:int(len(syms) * self.answer)]}, {}


def test_the_run_writes_both_files_and_a_fault_of_one_keeps_only_its_old_file(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(op, "MIN_FUNDS", 3)
    monkeypatch.setattr(op.run_funds, "__defaults__", (3,))
    syms = write_symbols(tmp_path, 2100)
    args = ["run", "--symbols", str(syms), "--out-dir", str(tmp_path / "o")]
    assert op.main(args, client=Full("2026-12-23", broken=(3,)), get=lambda u: NAV, now=at("2026-12-24", 6)) == 0         # one lost chunk is asked again
    first = (tmp_path / "o" / op.CLOSES).read_text(encoding="utf-8")
    assert len(json.loads(first)["stocks"]) == 2100 and len(json.loads((tmp_path / "o" / op.FUNDS).read_text(encoding="utf-8"))["funds"]) == 5
    assert op.main(args, client=Full("2026-12-24", answer=0.5), get=lambda u: NAV, now=at("2026-12-24")) == 3
    assert (tmp_path / "o" / op.CLOSES).read_text(encoding="utf-8") == first
    out = capsys.readouterr().out
    assert "closes FAILED, the old file stays" in out and out.count("funds OK") == 2


def test_too_short_a_symbol_list_is_refused(tmp_path):
    with pytest.raises(op.OwnPricesError, match="fewer than 2000"):
        op.run_closes(tmp_path, op.read_symbols(write_symbols(tmp_path, 40)), Full("2026-12-24"), at("2026-12-24"), HOL)


def test_the_workflow_writes_two_files_only_and_never_on_a_pull_request():
    text = (REPO / ".github" / "workflows" / "own_prices.yml").read_text(encoding="utf-8")
    wf = yaml.safe_load(text)
    job = wf["jobs"]["commit"]                                           # audit #4 C1, C6: the only job that may write
    commit = next(s for s in job["steps"] if "Commit" in s.get("name", ""))
    assert job["if"] == "github.event_name != 'pull_request' && github.ref == 'refs/heads/main'"
    assert "website/data/nse_closes.json website/data/fund_navs.json" in commit["run"] and "refused: other files changed" in commit["run"]
    assert "daily-run" not in str(wf.get(True) or wf.get("on")) and "secrets." not in text


def test_the_files_on_main_are_good_or_still_empty():
    for name, check, body in ((op.CLOSES, op.check_closes, "stocks"), (op.FUNDS, op.check_funds, "funds")):
        d = json.loads((REPO / "website" / "data" / name).read_text(encoding="utf-8"))
        assert (d["asof"] is None and not d[body]) or check(d) == [], name


def test_the_first_run_starts_from_the_empty_file(tmp_path):
    (tmp_path / op.CLOSES).write_text((REPO / "website" / "data" / op.CLOSES).read_text(encoding="utf-8"), encoding="utf-8")
    old = {"schema": op.CLOSES_SCHEMA, "asof": None, "since": None, "dates": [], "stocks": {}}
    doc, _ = op.update_closes(old, {"AAA": q(100, "2026-12-24")}, Client(), now=at("2026-12-24"), holidays=HOL)
    assert op.check_closes(doc) == [] and doc["since"] == "2026-12-24"


def test_nothing_in_the_engine_reads_the_two_files():
    for p in (REPO / "engine").rglob("*.py"):
        if p.name != "own_prices.py" and "tests" not in p.parts:
            assert op.CLOSES not in p.read_text(encoding="utf-8") and op.FUNDS not in p.read_text(encoding="utf-8"), p
