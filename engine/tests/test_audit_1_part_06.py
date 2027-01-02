"""Audit 1, Part 06, first step (P6-1, P6-3, P6-5): the share prices of My money. AARTISURF and FMGOETZE: NSE's own rows, read 30 Dec 2026."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "engine" / "tests"))
from sources import nse_mcp, own_prices as op  # noqa: E402
from test_own_prices import HOL, Client, at, closes, q, run  # noqa: E402

D1, D2, D3, D4 = "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"
RULES = json.loads((REPO / "engine" / "config" / "model.json").read_text(encoding="utf-8"))["sell_rules"]


def step(doc, day, quotes, client):
    doc, log = op.update_closes(doc, Client.see(quotes), client, now=at(day), holidays=HOL)
    assert op.check_closes(doc) == [], op.check_closes(doc)
    assert json.loads(op.dump(doc)) == doc
    return doc, log


def site(doc, sym, buy, cost, today):
    """The alerts of the site's own rules for ten shares bought on `buy`."""
    a, b = (json.dumps(str(REPO / "website" / "assets" / f)) for f in ("wealth_core.js", "groww.js"))
    js = f"""const W = globalThis.WealthCore = require({a}), G = require({b}), d = {json.dumps(doc)};
      const h = {{type:'STOCK', id:{json.dumps(sym)}, quantity:10, avg_cost:{cost}, buy_date:'{buy}', file_asof:'{buy}'}};
      const row = G.outsideRow(d, h.id, '{today}'), high = G.outsideHigh(d, h.id, h.buy_date);
      const l = W.sellAlerts(h, row, row.components.price.close, {{today:'{today}', highest:high, rules:{json.dumps(RULES)}, redFlags:[]}});
      const all = l.concat(W.basisAlerts(h, row));
      console.log(JSON.stringify({{sell: l.filter(x => x.severity === 'SELL').map(x => x.code), all: all.map(x => x.code), v: W.holdingVerdict(all, {{holdingType:'STOCK'}}).verdict,
        text: l.map(x => x.text).join(' | ')}}));"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    return json.loads(r.stdout)


# ---------------------------------------------------------------- P6-1: NSE's one row is another paper
AARTI = [("2026-06-24", "EQ", 367.8, 378.95, 366.9), ("2026-06-25", "EQ", 372.0, 373.75, 378.95), ("2026-06-29", "P1", 244.35, 244.35, 244.35),
         ("2026-06-30", "EQ", 375.15, 379.05, 370.5), ("2026-07-01", "EQ", 378.0, 379.85, 379.05)]
JUNE = {"dates": {op.dt.date(2026, 6, 26): "Muharram"}}


def aarti(upto, client):
    doc, out = None, []
    for day, _, o, c, pc in AARTI:
        if day <= upto:
            doc, log = op.update_closes(doc, Client.see({"AARTISURF": q(c, day, pc, o), "AAA": q(100, day)}), client, now=at(day), holidays=JUNE)
            assert op.check_closes(doc) == []
            out.append((doc, log))
    return out


def test_p6_1_the_preference_share_is_no_close_of_the_share():
    c = Client(other={("AARTISURF", d): s for d, s, *_ in AARTI if s != "EQ"})
    doc, log = aarti("2026-06-29", c)[-1]
    assert closes(doc, "AARTISURF") == [("2026-06-24", 378.95), ("2026-06-25", 373.75)] and log["other_paper"] == ["AARTISURF"]
    assert "ask_again" not in doc and "e" not in doc["stocks"]["AARTISURF"] and not log["unexplained"]
    assert site(doc, "AARTISURF", "2026-06-24", 373.75, "2026-06-30")["sell"] == []
    again, log = op.update_closes(doc, {"AARTISURF": q(244.35, "2026-06-29"), "AAA": q(100, "2026-06-29")}, c, now=at("2026-06-29"), holidays=JUNE)
    assert again["stocks"] == doc["stocks"]                                                     # the second run of the same night
    end, log = aarti("2026-07-01", c)[-1]
    assert closes(end, "AARTISURF") == [("2026-07-01", 379.85)] and end["stocks"]["AARTISURF"]["f"] == 0 and "e" not in end["stocks"]["AARTISURF"]


def test_p6_1_a_paper_near_the_price_of_the_share_is_seen_by_its_previous_close():
    c = Client(other={("AAA", D2): "BL"})
    doc, _ = run([(D1, {"AAA": q(100, D1), "BBB": q(50, D1)})], c)
    doc, log = step(doc, D2, {"AAA": q(96, D2, 97), "BBB": q(50, D2)}, c)
    assert closes(doc, "AAA") == [(D1, 100)] and log["other_paper"] == ["AAA"] and [h[0] for h in c.history] == ["AAA"]


def test_p6_1_a_true_fall_stays_a_fall_and_the_history_decides_the_close():
    c = Client()
    doc, _ = run([(D1, {"AAA": q(100, D1)})], c)
    doc, log = step(doc, D2, {"AAA": q(78, D2, 100, 90)}, c)
    assert closes(doc, "AAA") == [(D1, 100), (D2, 78)] and not log["other_paper"]
    assert site(doc, "AAA", D1, 100, D3)["sell"] == ["STOP_LOSS_ENTRY", "STOP_LOSS_TRAIL"]


def test_p6_1_no_answer_of_the_history_is_by_hand_and_healed_without_the_other_paper():
    doc, _ = run([(D1, {"AAA": q(100, D1)}), (D2, {"AAA": q(98, D2, 100)})])
    doc, log = step(doc, D3, {"AAA": q(70, D3, 70)}, Client(silent=("AAA",)))
    assert log["unexplained"] == ["AAA"] and doc["ask_again"]["AAA"]["n"] == [2, 70.0]
    assert site(doc, "AAA", D1, 100, D4)["v"] == "WATCH"
    same, _ = step(doc, D3, {"AAA": q(70, D3, 70)}, Client(other={("AAA", D3): "P1"}))          # the run of the next morning
    assert closes(same, "AAA") == [(D1, 100), (D2, 98)] and "ask_again" not in same and "e" not in same["stocks"]["AAA"]
    late, _ = step(doc, D4, {"AAA": q(99, D4, 97)}, Client(other={("AAA", D3): "P1"}))          # or the next night
    assert closes(late, "AAA") == [(D1, 100), (D4, 99)] and "ask_again" not in late and late["stocks"]["AAA"]["f"] == 0


def test_p6_1_a_split_answered_late_on_a_day_of_another_paper_is_applied_once():
    acts = {"AAA": [{"exDate": D2, "actionType": "SPLIT", "adjustmentFactor": 0.5}, {"exDate": D3, "actionType": "SPLIT", "adjustmentFactor": 0.5}]}
    doc, _ = run([(D1, {"AAA": q(100, D1)})])
    doc, _ = step(doc, D2, {"AAA": q(50, D2, 100, 50)}, Client(fail=("AAA",)))
    c = Client(acts, other={("AAA", D3): "P1"})
    doc, _ = step(doc, D3, {"AAA": q(244, D3, 244)}, c)
    assert closes(doc, "AAA") == [(D2, 50)] and doc["stocks"]["AAA"]["e"] == [[D2, 0.5]] and "ask_again" not in doc
    doc, _ = step(doc, D4, {"AAA": q(25, D4, 25, 25)}, c)
    assert closes(doc, "AAA") == [(D4, 25)] and doc["stocks"]["AAA"]["e"] == [[D2, 0.5], [D4, 0.5]]      # LA10-2: the first day on which the share itself is traded


def test_p6_1_no_answer_about_the_actions_never_shows_the_price_of_the_other_paper():
    doc, _ = run([(D1, {"AAA": q(100, D1)})])
    doc, _ = step(doc, D2, {"AAA": q(80, D2, 100, 82)}, Client(fail=("AAA",)))
    doc, _ = step(doc, D3, {"AAA": q(244, D3, 244)}, Client(fail=("AAA",), other={("AAA", D3): "P1"}))
    assert closes(doc, "AAA") == [(D2, 80)] and doc["ask_again"]["AAA"]["n"] == [1, 80]


def test_p6_1_a_new_share_does_not_begin_with_another_paper():
    c = Client(other={("NEW", D2): "P1"}, silent=("MUTE",))
    doc, _ = run([(D1, {"AAA": q(100, D1)})], c)
    doc, log = step(doc, D2, {"AAA": q(100, D2), "NEW": q(244, D2), "GOOD": q(7, D2), "MUTE": q(9, D2)}, c)
    assert sorted(doc["stocks"]) == ["AAA", "GOOD"] and log["new"] == 1
    doc, _ = step(doc, D3, {"AAA": q(100, D3), "NEW": q(373, D3), "GOOD": q(7, D3), "MUTE": q(9, D3)}, Client())
    assert closes(doc, "NEW") == [(D3, 373)] and closes(doc, "MUTE") == [(D3, 9)]


def test_p6_1_a_night_without_a_run_does_not_ask_about_every_share():
    c, few, many = Client(), [f"S{i}" for i in range(20)], [f"S{i}" for i in range(op.MAX_OTHER_PREV + 1)]
    run([(D1, {s: q(100, D1) for s in few}), (D3, {s: q(102, D3, 101) for s in few})], c)        # D2 was missed: the calendar says so
    assert c.history == []
    run([(D1, {s: q(100, D1) for s in many}), (D2, {s: q(102, D2, 101) for s in many})], c)      # nearly all differ: a special session
    assert c.history == []


# ---------------------------------------------------------------- P6-3: an error beside an empty list
def client_that_says(reply):
    c = nse_mcp.NseMcpClient(post=lambda url, payload, headers: (200, {}, json.dumps(
        {"jsonrpc": "2.0", "id": payload.get("id"), "result": {"content": [{"type": "text", "text": json.dumps(reply)}]}})))
    c._initialised = True
    return c


@pytest.mark.parametrize("reply", [{"symbol": "AAA", "count": 0, "actions": [], "error": "could not be fetched, try again"}, {"symbol": "AAA", "error": "x"},
                                   {"symbol": "AAA", "actions": [], "warning": "incomplete"}, {"symbol": "AAA", "count": 0}, {"symbol": "AAA", "actions": None}])
def test_p6_3_a_failed_lookup_is_no_empty_list(reply):
    with pytest.raises(nse_mcp.SourceDataError):
        client_that_says(reply).corporate_actions("AAA", D1, D2)


def test_p6_3_a_true_empty_list_is_an_answer():
    assert client_that_says({"symbol": "AAA", "count": 0, "actions": []}).corporate_actions("AAA", D1, D2) == []


def test_p6_3_a_bonus_on_a_night_with_a_failed_lookup_is_by_hand_and_asked_again():
    c = Client()
    c.corporate_actions = client_that_says({"symbol": "AAA", "count": 0, "actions": [], "error": "try again shortly"}).corporate_actions
    doc, _ = run([(D1, {"AAA": q(100, D1)})])
    doc, log = step(doc, D2, {"AAA": q(79.5, D2, 100, 80)}, c)
    assert "AAA" in doc["ask_again"] and log["ca_failed"] == ["AAA: SourceDataError"]
    s = site(doc, "AAA", D1, 100, D3)
    assert s["sell"] == [] and s["v"] == "WATCH"
    doc, _ = step(doc, D2, {"AAA": q(79.5, D2, 100, 80)}, Client({"AAA": [{"exDate": D2, "actionType": "BONUS", "adjustmentFactor": 0.8}]}))
    assert closes(doc, "AAA") == [(D1, 80), (D2, 79.5)] and "ask_again" not in doc


# ---------------------------------------------------------------- P6-5: a payout is no loss
SPECIAL = "Interim Dividend - Rs 7.50 Per Share & Special Dividend Rs 86.50 Per Share"


def paid(purpose, ex=D2, sym="AAA"):
    return {sym: [{"exDate": ex, "actionType": "DIVIDEND", "purpose": purpose, "adjustmentFactor": 1.0}]}


def test_p6_5_fmgoetze_the_payout_of_94_rupees_is_no_loss():
    """Bought at 602.05; Rs 94 on 4 Sep 2026 (close before 613.7), close 482.05 on 7 Sep: 19.93% lower, 5.4% with the money."""
    c = Client(paid(SPECIAL, D3))
    doc, _ = run([(D1, {"AAA": q(602.05, D1)}), (D2, {"AAA": q(613.7, D2, 602.05)}), (D3, {"AAA": q(520, D3, 613.7, 521)}), (D4, {"AAA": q(482.05, D4, 520, 519)})], c)
    f = round(1 - round(94 / 613.7, 6), 6)
    assert doc["stocks"]["AAA"]["c"] == [[D3, f]] and "e" not in doc["stocks"]["AAA"]
    assert closes(doc, "AAA")[0] == (D3, 520) and closes(run([(D1, {"AAA": q(613.7, D1)}), (D3, {"AAA": q(500, D3, 613.7, 519)})], c)[0], "AAA")[0][1] == pytest.approx(613.7 * f)
    s = site(doc, "AAA", D1, 602.05, D4)
    assert s["sell"] == [] and s["v"] == "HOLD"
    assert site(doc, "AAA", D3, 602.05, D4)["sell"] == ["STOP_LOSS_ENTRY"]                       # bought on the ex-date: no payout came to him


def test_p6_5_a_payout_never_hides_a_true_fall():
    c = Client(paid("Dividend - Rs 5 Per Share"))
    doc, _ = run([(D1, {"AAA": q(100, D1)}), (D2, {"AAA": q(75, D2, 100, 95)})], c)
    s = site(doc, "AAA", D1, 100, D3)
    assert doc["stocks"]["AAA"]["c"] == [[D2, 0.95]] and s["sell"] == ["STOP_LOSS_ENTRY", "STOP_LOSS_TRAIL"] and "dividend/rights adjusted" in s["text"]


def test_p6_5_an_amount_nse_does_not_give_is_watched_for_a_few_weeks():
    c = Client(paid("Interim Dividend"))
    doc, log = run([(D1, {"AAA": q(100, D1)}), (D2, {"AAA": q(78, D2, 100, 80)})], c)
    assert doc["stocks"]["AAA"]["c"] == [[D2, None]] and log["dividends"] == [f"AAA {D2} amount not read"]
    s = site(doc, "AAA", D1, 100, D3)
    assert "CASH_EVENT_CHECK" in s["all"] and s["v"] == "WATCH"
    doc["dates"], doc["asof"] = [D1, "2027-01-29"], "2027-01-29"
    assert "CASH_EVENT_CHECK" not in site(doc, "AAA", D1, 100, "2027-01-30")["all"]


def test_p6_5_a_payout_of_nearly_half_the_price_is_explained():
    """SETCO, June 2026: 45% of the price in one dividend."""
    doc, log = run([(D1, {"AAA": q(100, D1)}), (D2, {"AAA": q(55, D2, 100, 55)})], Client(paid("Special Dividend - Rs 45 Per Share")))
    assert closes(doc, "AAA") == [(D2, 55)] and doc["stocks"]["AAA"]["f"] == 0 and not log["unexplained"]


def test_p6_5_a_split_and_a_dividend_on_one_day():
    acts = {"AAA": paid("Dividend - Rs 10 Per Share")["AAA"] + [{"exDate": D2, "actionType": "SPLIT", "adjustmentFactor": 0.5}]}
    doc, _ = run([(D1, {"AAA": q(100, D1)}), (D2, {"AAA": q(44, D2, 100, 45)})], Client(acts))
    assert closes(doc, "AAA") == [(D1, 45), (D2, 44)] and doc["stocks"]["AAA"]["e"] == [[D2, 0.5]] and doc["stocks"]["AAA"]["c"] == [[D2, 0.9]]


def test_p6_5_the_dividends_stay_when_a_later_jump_is_by_hand():
    c = Client(paid("Dividend - Rs 10 Per Share"))
    doc, _ = run([(D1, {"AAA": q(100, D1)}), (D2, {"AAA": q(90, D2, 100, 90)}), (D3, {"AAA": q(30, D3, 90, 30)})], c)
    assert doc["stocks"]["AAA"]["c"] == [[D2, 0.9]] and doc["stocks"]["AAA"]["e"] == [[D3, None]]


@pytest.mark.parametrize("bad", [[["soon", 0.9]], [[D2, 1.2]], [[D2, 0.9], [D2, 0.9]], [[D2, 0]], "x"])
def test_p6_5_a_damaged_list_of_dividends_is_named(bad):
    doc, _ = run([(D1, {"AAA": q(100, D1)}), (D2, {"AAA": q(99, D2, 100)})])
    doc["stocks"]["AAA"]["c"] = bad
    assert op.check_closes(doc)


# ---------------------------------------------------------------- P6-6: a failed or short answer is no "no price that day"
import datetime as dt  # noqa: E402

import test_universe_store as tus  # noqa: E402
from sources.nse_mcp import McpError, SourceDataError  # noqa: E402
from universe import backfill, store  # noqa: E402

PREV, LAST = dt.date(2026, 12, 3), dt.date(2026, 12, 4)
QUIET = {"log": lambda *_: None}


class Nse(tus.SyntheticMcp):
    """SYNTHETIC. error: {symbol: text} for the history; short: the history lacks the day although the quote has it."""
    def __init__(self, error=None, short=(), answers=99, quote_down=None, beside=False, **kw):
        super().__init__(holes={(s, LAST) for s in short}, **kw)
        self.error, self.short, self.answers, self.quote_down, self.beside, self.asked = error or {}, set(short), answers, quote_down, beside, []

    def call(self, tool, a):
        if tool == "get_stock_history":
            sym = a["symbol"]
            if sym in self.error and self.answers > 0:
                self.answers -= 1
                if self.beside:
                    return {"error": self.error[sym], "data": []}
                raise SourceDataError(f"{tool}{a}: {self.error[sym]}")
            if sym in self.short:
                self.answers -= 1
                if self.answers <= 0:
                    self.holes = set()
        if tool == "get_bulk_quote":
            self.asked.append(list(a["symbols"]))
            if self.quote_down:
                raise self.quote_down
            return {"quotes": [{"symbol": s, "close": 100.0, "date": (LAST if s in self.short else PREV).isoformat()} if s != "GONE"
                               else {"symbol": s, "error": "not found"} for s in a["symbols"]]}
        return super().call(tool, a)


def evening(st, mcp, syms=("X", "Y", "Z"), run_id="2"):
    return backfill.run(st, list(syms), tus.F(mcp), run_id=run_id, **QUIET), tus.manifest(st)


@pytest.fixture
def stored(tmp_path):
    assert backfill.run(tmp_path, ["X", "Y", "Z"], tus.F(tus.SyntheticMcp(last=PREV)), run_id="1", **QUIET) == 0
    return tmp_path


@pytest.mark.parametrize("beside", [False, True])
def test_p6_6_an_error_is_a_failed_lookup_and_is_asked_again(stored, beside):
    rc, m = evening(stored, Nse(error={"Y": "temporary fault, try again"}, beside=beside))
    assert rc == 10 and m["pending"] == ["Y"] and m["no_bar_for_target"] == [] and m["symbols"]["Y"]["status"] == "failed"
    assert len(store.read_bars(store.raw_path(stored, "Y"))) > 1000                                    # nothing stored is lost
    rc, m = evening(stored, Nse(error={"Y": "temporary fault, try again"}, beside=beside))
    assert rc == 0 and m["pending"] == ["Y"]                          # twice in one evening, then the next slot of the evening
    rc, m = evening(stored, Nse(), run_id="3")
    assert rc == 0 and m["pending"] == [] and m["symbols"]["Y"]["status"] == "ok" and m["symbols"]["Y"]["last_date"] == LAST.isoformat()


@pytest.mark.parametrize("text", ["Symbol not found: Y", "No data for index 'Y' between 2021-12-14 and 2022-12-14"])
def test_p6_6_nse_saying_that_there_is_nothing_is_an_answer(stored, text):
    rc, m = evening(stored, Nse(error={"Y": text}))
    assert rc == 0 and m["no_bar_for_target"] == ["Y"] and m["pending"] == [] and m["symbols"]["Y"]["status"] == "ok"


def test_p6_6_a_day_that_the_quote_has_and_the_history_lacks_stays_open(stored):
    """MANCREDIT, 24 to 29 Dec 2026: NSE's quote had 269.95 of 29 Dec, the stored history ended on 23 Dec with status ok."""
    n = Nse(short=["Y"])
    rc, m = evening(stored, n)
    assert rc == 10 and m["pending"] == ["Y"] and m["no_bar_for_target"] == [] and m["short_answers"] == ["Y"] and n.asked == [["Y"]]
    rc, m = evening(stored, n)
    assert rc == 0 and m["pending"] == ["Y"] and m["symbols"]["Y"]["status"] == "ok"          # the loop of the job ends
    from ops import schedule_guard as sg
    done, why = sg.market_data_published(m, "market data VERIFIED-OK run 1", LAST)
    assert not done and "still pending" in why                                                 # so the next slot asks again
    rc, m = evening(stored, tus.SyntheticMcp(), run_id="3")
    assert rc == 0 and m["pending"] == m["short_answers"] == [] and m["symbols"]["Y"]["last_date"] == LAST.isoformat()


def test_p6_6_a_share_that_did_not_trade_is_done_and_asked_about_once(stored):
    n = Nse()
    n.holes = {("Y", LAST), ("GONE", LAST)}
    rc, m = evening(stored, n)
    assert rc == 0 and m["no_bar_for_target"] == ["Y"] and m["pending"] == [] and n.asked == [["Y"]]
    rc, m = evening(stored, n)
    assert rc == 0 and n.asked == [["Y"]]


@pytest.mark.parametrize("down", [SourceDataError("x"), McpError("x")])
def test_p6_6_no_quote_is_said_and_the_evening_goes_on(stored, down):
    """Changed 2 Jan 2027 (LA06-6): no answer of the quote is no "did not trade": Y stays open for the next slot, the others are done."""
    lines = []
    n = Nse(quote_down=down)
    n.holes = {("Y", LAST)}
    for want in (10, 0):                                     # one more attempt in the same run, then the evening goes on
        rc = backfill.run(stored, ["X", "Y", "Z"], tus.F(n), run_id="2", log=lines.append)
        m = tus.manifest(stored)
        assert rc == want and m["no_bar_for_target"] == [] and m["pending"] == m["short_answers"] == ["Y"]
    assert any("::warning::" in x and "Y" in x for x in lines)


def test_p6_6_another_paper_on_the_day_is_no_short_answer(stored):
    """The day of a debenture or block-deal row (DATA-03): the quote shows that row too, there is no close of the share to wait for."""
    n = Nse(short=["Y"])
    n.holes = set()

    class Bond(type(n)):
        def call(self, tool, a):
            r = super().call(tool, a)
            if tool == "get_stock_history" and a["symbol"] == "Y":
                r = {**r, "data": [{**q, "series": "N3"} if q["date"] == LAST.isoformat() else q for q in r["data"]]}
            return r
    n.__class__ = Bond
    rc, m = evening(stored, n)
    assert rc == 0 and m["no_bar_for_target"] == ["Y"] and m["pending"] == [] and n.asked == []


def test_p6_6_a_fault_while_asking_for_the_other_series_is_tried_again(stored):
    class Fault(tus.SyntheticMcp):
        down = True

        def call(self, tool, a):
            if tool == "get_stock_history" and a["symbol"] == "Y":
                if a["months"] == 1 and self.down:
                    raise SourceDataError("temporary fault")
                r = super().call(tool, a)
                return r if a["months"] == 1 else {**r, "data": [{**q, "series": "BL"} if q["date"] == LAST.isoformat() else q for q in r["data"]]}
            if tool == "get_bulk_quote":
                raise SourceDataError("down too")
            return super().call(tool, a)
    f = Fault()
    rc, m = evening(stored, f)
    assert rc == 10 and m["pending"] == m["short_answers"] == ["Y"] and m["symbols"]["Y"]["series_unresolved_dates"] == []
    f.down = False
    rc, m = evening(stored, f)
    assert rc == 0 and m["pending"] == [] and m["symbols"]["Y"]["last_date"] == LAST.isoformat()


def test_p6_6_short_answers_share_the_limit_of_the_bad_symbols():
    rep = {"universe_symbols": 500, "symbols_missing_or_failed": [{"symbol": "S0", "status": "failed"}], "no_bar_for_target": {"symbols": ["S1"]},
           "short_answers": [f"S{i}" for i in range(2, 16)]}
    assert backfill.verify_failures(rep)[0].startswith("TOO_MANY_BAD_SYMBOLS 16 ")
    assert backfill.verify_failures({**rep, "short_answers": rep["short_answers"][1:]}) == []
