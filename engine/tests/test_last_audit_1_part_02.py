"""Last Audit 1, Part 02 (fixed 2 Jan 2027, register D266): sell rules, the case against a Buy, Today's list. The price check after the open
(LA02-1, LA02-2, LA02-6) is tested in test_open_check.py, the price range of a Buy (LA02-7) in website/tests/test_wealth_core.mjs.
SYNTHETIC lists and stocks, no network."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import decision_helpers as H  # noqa: E402
import run_daily  # noqa: E402
import test_case_against as C  # noqa: E402
import test_decision_rules as T  # noqa: E402
import validate_latest_json as V  # noqa: E402
from algo import live  # noqa: E402
from decision import case_against as ca  # noqa: E402
from decision import rules  # noqa: E402
from decision import todays_list as tl  # noqa: E402
from test_algo import fx  # noqa: E402,F401
from test_audit_1_part_02 import _check, _event, _record  # noqa: E402
from test_audit_1_part_05 import _closed, build  # noqa: E402


# ---------------- LA02-3 (LA12-9): the store ends before the evening run that wrote the books ----------------
def test_an_older_store_than_the_last_evening_still_gives_a_list(tmp_path):
    """A whole morning run: a short row whose day falls back into the last 10 sessions never stands among the full ones."""
    e, day = H.env(tmp_path), T.S[-8]
    short = {"symbol": "SYN001", "strategy": "ma_cross_20_50", "state": "STOPPED", "signal_at": T.S[-9], "since": day}
    f = Path(e["ledger"]) / live.OPEN_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"schema": live.OPEN_SCHEMA, "asof": T.ASOF, "open": [], "closed": [short]}), encoding="utf-8")
    d = H.run(e, mode="morning")["doc"]
    assert run_daily.publish_gate(d) == ([], [])
    assert all(r["side"] for r in d["algo"]["open_signals"]) and d["algo"]["closed_signals"] == [short]        # a marked holding keeps its SELL


def test_a_short_row_keeps_its_sell_and_a_full_one_its_place(fx):
    cal = fx["cal"]
    short = {k: v for k, v in _closed("AAA", cal[-10], cal[-12]).items() if k in live.CLOSED_SHORT_KEYS}
    sec, side, _ = build(fx, open_doc={"asof": cal[-2], "open": [], "closed": [short, _closed("BBB", cal[-10], cal[-12])]})
    assert [r["symbol"] for r in sec["open_signals"] if r["state"] != "VALID"] == ["BBB"]
    assert sec["closed_signals"] == [short] and {r["symbol"] for r in side[live.OPEN_FILE]["closed"]} == {"AAA", "BBB"}


def test_a_fault_in_the_algo_part_costs_the_algo_part_and_not_the_list(tmp_path, monkeypatch):
    seen, real = [], run_daily.pipeline.run

    def broken(**kw):
        seen.append(kw["leave_out"])
        res = real(**kw)
        if not kw["leave_out"]:
            res["doc"]["algo"]["open_signals"] = [{"symbol": "SYN001", "strategy": "ma_cross_20_50", "state": "STOPPED", "side": None}]
        return res
    monkeypatch.setattr(run_daily.pipeline, "run", broken)
    out = tmp_path / "latest.json"
    assert run_daily.main(["--dry-run", "--mode", "morning", "--now", H.NOW.isoformat(), "--out", str(out)]) == 0
    d = json.loads(out.read_text())
    assert seen == [(), ("algo",)] and d["algo"]["status"] == "NOT_AVAILABLE" and d["todays_list"]["buy"]
    assert all("ALGO_EXIT" in {k["code"] for k in r["case_against_skipped"]} for r in d["todays_list"]["buy"])      # nobody looked at the exits, and it says so


def test_only_a_fault_of_the_algo_part_alone_leaves_it_out():
    algo = ["FAIL contract $.algo.open_signals[1].side: expected string, got NoneType", "FAIL algo.signals[0] X y: strategy not in algo.strategies"]
    assert run_daily.rebuild_without({}, algo, []) == {"algo"}
    assert run_daily.rebuild_without({}, algo + ["FAIL todays_list.buy X: y"], []) == set() == run_daily.rebuild_without({}, [], [])


# ---------------- LA02-4: results on the day of the close ----------------
@pytest.mark.parametrize("asof, number", [("2027-01-06", 1), ("2027-01-07", 0), ("2027-01-08", None), ("2026-12-30", None), ("2026-12-31", 5)])
def test_results_on_the_day_of_the_close_still_count(tmp_path, asof, number):
    """ANANDRATHI, results on Thu 7 Jan 2027: the list of Fri 8 Jan is made from that close."""
    root = _record(tmp_path, "2026-11-02", "2027-01-08", [_event("ANANDRATHI", "2027-01-07", "2026-12-28")])
    out, _sk, _info = _check(root, "ANANDRATHI", asof)
    assert [x["number"] for x in out] == ([] if number is None else [number])
    if number == 0:
        assert "the day of this close" in out[0]["text"] and "2027-01-08" in out[0]["text"] and ca.blockers(out) == out


@pytest.mark.parametrize("number, good", [(0, True), (5, True), (6, False), (-1, False), (1.5, False)])
def test_the_validator_takes_the_day_of_the_close(tmp_path, number, good):
    d = H.run(H.env(tmp_path))["doc"]
    r = d["todays_list"]["buy"][0]
    r["case_against"] = [{"code": "RESULTS_SOON", "check": 2, "text": "x", "number": number, "source": "s", "asof": "2026-12-04"}]
    errors = V._check_case_against(d, d["todays_list"], [r], [], {})
    assert any("RESULTS_SOON" in e for e in errors) is not good


# ---------------- LA02-5: a check made without every paper ----------------
def _news(**papers):
    names = {"FE": "Financial Express", "BS": "Business Standard", "ET": "Economic Times", "Mint": "Mint", "MAG1": "A magazine"}
    rows = [{"source": k, "name": names[k], "kind": "magazine" if k == "MAG1" else "paper", "status": s, "reader_status": r, "pages_read": n, "pages_total": of}
            for k, (s, r, n, of) in papers.items()]
    return {"overall": "PARTIAL", "layer": "OK", "edition": "2026-12-31", "sources": rows + [{"source": "HEADLINES", "kind": "headlines", "status": "MISSING"}]}


READ, NOT_THERE, FAILED = ("READ", "READ", 20, 20), ("MISSING", "MISSING", 0, None), ("MISSING", "FAILED", 0, 22)


@pytest.mark.parametrize("papers, want", [
    (dict(FE=FAILED, ET=NOT_THERE, Mint=NOT_THERE, BS=READ), ["Financial Express not read"]),                     # the real list of 31 Dec 2026
    (dict(FE=READ, ET=NOT_THERE, Mint=NOT_THERE, BS=READ), []),                                                   # D213: ET and Mint only when uploaded
    (dict(FE=READ, BS=NOT_THERE), ["Business Standard not read"]),
    (dict(FE=READ, BS=("PARTIAL", "PARTIAL", 12, 20), Mint=FAILED, MAG1=("PARTIAL", "PARTIAL", 3, None)),
     ["Business Standard read only in part (12 of 20 pages)", "Mint not read", "A magazine read only in part"])])
def test_partly_read_papers_are_named_on_a_buy(papers, want):
    assert ca.papers_not_read(_news(**papers)) == want
    cx = ca.context({"data_asof": "2026-12-30"}, buy_rows=[], stock_news={"symbols": {}}, news=_news(**papers))
    sk = {x["code"]: x for x in ca.evaluate(C.row(), cx)[1] if x["code"] in ("EXPERT_SELL", "NEGATIVE_NEWS")}
    assert set(sk) == (set() if not want else {"EXPERT_SELL", "NEGATIVE_NEWS"})
    for x in sk.values():
        assert x["partly_checked"] is True and x["reason"].startswith(f"checked only in part: {', '.join(want)}; ")


def test_bad_news_that_was_found_is_a_point_and_no_gap():
    news = _news(FE=FAILED, BS=READ)
    sn = {"symbols": {"SYNA": {"company_news": [{"polarity": "NEGATIVE", "paper": "BS", "date": "2026-12-31", "page_label": "p.1", "category": "ORDER"}]}}}
    out, sk = ca.evaluate(C.row(), ca.context({"data_asof": "2026-12-30"}, buy_rows=[], stock_news=sn, news=news))
    assert "NEGATIVE_NEWS" in C.codes(out) and "NEGATIVE_NEWS" not in C.codes(sk) and "EXPERT_SELL" in C.codes(sk)


# ---------------- LA02-9: the sentence names the group the line is taken over ----------------
def test_the_sentences_name_the_right_group():
    bars = {f"S{i:02d}": C._bars([100.0 + (j % 7) * (1 + i / 10) for j in range(300)], spread=0.01 + i / 1000) for i in range(40)}
    day = bars["S00"][-1]["date"]
    for base, want, not_want in ((None, "the universe", "enough daily trading"), (set(list(bars)[:25]), "the stocks with enough daily trading", "universe")):
        st = ca.price_stats(bars, day, source="t", cut_base=base)
        out = []
        ca._check4("S39", {}, {"stats": st}, out, [])
        assert f"top fifth of {want} (" in out[0]["text"] and not_want not in out[0]["text"] and st["atr_n"] == (40 if base is None else 25)
    assert not any("still in NSE's fresh Nifty 500 list" in r for r in tl.HARD_RULES)


# ---------------- LA02-8: the tax delay says what was not looked at ----------------
@pytest.mark.parametrize("flags, named", [(["UNEXPLAINED_MOVE 2026-11-20"], "unexplained jump 2026-11-20"), (["DEMERGER_UNADJUSTED 2026-11-20"], "demerger 2026-11-20"), ([], None)])
def test_the_tax_delay_names_an_unchecked_stop(flags, named):
    """Rank 45, a few days before twelve months, and a fall of 15% on 20 Nov that nobody explains."""
    class Store(T.FakeStore):
        def entry(self, _sym):
            return {"status": "ok", "flags": flags}
    entry = next(d for d in T.S if d >= "2025-12-20")
    n = len(T.S) - T.S.index(entry)
    ps = Store({"AAA": T.flat(n, lambda i, k: 100.0 if T.S[len(T.S) - k + i] < "2026-11-20" else 85.0)})
    st = {"cash": 880000.0, "pending": [], "positions": {"AAA": {"entry_date": entry, "invested_inr": 50000.0, "fraction": 1.0, "order_id": "x",
                                                                "raw_open": None, "sector": "Power"}}}
    acts, orders = rules.decide(T.ctx(ps=ps, rows={"AAA": T.row("AAA", 45)}, state=st, weekly=True))
    row = next(a for a in acts if a["rule"] in ("D22f", "DATA"))
    assert orders == [] and ("not checked" in row["reason"]) is (named is not None)
    if named:
        assert named in row["reason"] and len(row["reason"]) <= 240
