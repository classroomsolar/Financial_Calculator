"""Last Audit 1, Block 3 of the fixes (2 Jan 2027): wrong Sell and wrong words on his own shares - LA10-2, LA10-6, LA10-7 on the side of the
engine, and the lines of the page. The rules in the browser: website/tests/test_wealth_core.mjs and test_groww.mjs, "Block 3".
NSE's rows marked real were read on 31 Dec 2026 and 1 Jan 2027 (branches market-data and market-data-all). No network."""
import datetime as dt
import json
import re

import pytest
from test_a1_fixes import HR, _names
from test_decision_prices import ASOF, MODEL, _store_with, syn  # noqa: F401 - syn is a fixture

from decision import prices, todays_list
from sources import own_prices as op

REPO = op.REPO
APP = (REPO / "website/assets/app.js").read_text(encoding="utf-8")


# ---------------------------------------------------------------- LA10-7: an old demerger that nobody adjusted
def row_of(syn, back, flags):  # noqa: F811
    e, _, _, calendar = syn
    asof = ASOF.isoformat()
    day = [d for d in calendar if d <= asof][-back]
    ps = _store_with(e, "SYNDEMRG", lambda ent: ent.update(flags=[f.format(d=day) for f in flags]))
    return day, prices.symbol_prices(ps, "SYNDEMRG", asof, calendar, MODEL)


def test_unadjusted_demerger_has_no_window_for_the_price_rules(syn):  # noqa: F811
    """ITC, 6 Jan 2025 (real case): on 31 Dec 2026 its row said nothing about the demerger. Ranked as before, and marked."""
    day, p = row_of(syn, 300, ["DEMERGER_UNADJUSTED {d}", "DEMERGER_UNADJUSTED 2026-12-07"])
    assert p["ok"] and p["reasons"] == []
    assert [f for f in p["flags"] if f.startswith("DEMERGER")] == [f"DEMERGER_UNADJUSTED_OLD {day}"]


@pytest.mark.parametrize("back,word", [(200, "REVIEW"), (256, "REVIEW"), (260, "REVIEW"), (261, "OLD"), (262, "OLD")])
def test_one_mark_for_every_demerger_date(syn, back, word):  # noqa: F811
    day, p = row_of(syn, back, ["DEMERGER_UNADJUSTED {d}"])
    assert [f for f in p["flags"] if f.startswith("DEMERGER")] == [f"DEMERGER_UNADJUSTED_{word} {day}"]


def test_the_jump_of_a_known_demerger_is_no_unexplained_jump(syn):  # noqa: F811
    """SIEMENS, 7 Apr 2025 (real case): "a split or bonus may be missing" was the wrong reason, the company was split up."""
    day, p = row_of(syn, 300, ["DEMERGER_UNADJUSTED {d}", "CA_RESIDUAL_ABOVE_12PCT {d}"])
    assert f"DEMERGER_UNADJUSTED_OLD {day}" in p["flags"] and not [f for f in p["flags"] if f.startswith("CA_RESIDUAL")]
    day, p = row_of(syn, 300, ["CA_RESIDUAL_ABOVE_12PCT {d}"])                # PNBHOUSING: no demerger, so the jump stays one
    assert f"CA_RESIDUAL_REVIEW {day}" in p["flags"]


def test_the_vector_is_the_row_of_the_engine(syn):  # noqa: F811
    _, p = row_of(syn, 300, ["DEMERGER_UNADJUSTED {d}"])
    assert _names(HR["holding_verdict_old_unadjusted_demerger"]["row"]["flags"]) <= _names(p["flags"])


@pytest.mark.parametrize("vid", [k for k in HR if "old_unadjusted_demerger" in k])
def test_the_engine_reads_the_mark_as_the_browser_does(vid):
    v = HR[vid]
    a = todays_list.demerger_alert(v["holding"], v["row"])
    assert (a is not None) == ("DEMERGER_CHECK" in v["expect"]["alert_codes"])
    assert a is None or (a["price_only"] is True and "without a loss to you" in a["text"])


# ---------------------------------------------------------------- LA10-2: a merger of shares stands still for days
MERGER = {"status": "ok", "checked_from": "2021-12-07", "checked_to": "2026-12-31",
          "split_bonus_events": [{"exDate": "2026-12-15", "actionType": "SPLIT", "adjustmentFactor": 10.0}]}


def test_an_event_carries_the_day_on_which_the_share_is_traded_again():
    ev = lambda days: prices.corporate_actions_block({"corporate_actions": MERGER}, days)["events"][0]  # noqa: E731
    assert ev(["2026-12-11", "2026-12-14", "2026-12-28", "2026-12-29"]) == {"ex_date": "2026-12-15", "kind": "SPLIT", "factor": 10.0, "traded_from": "2026-12-28"}      # MITTAL, real days
    for days in (["2026-12-14", "2026-12-15", "2026-12-16"], ["2026-12-14"], []):
        assert ev(days) == {"ex_date": "2026-12-15", "kind": "SPLIT", "factor": 10.0}


class Nse:
    """NSE's history and corporate actions of one share. rows: (day, open, close, previous close)."""
    def __init__(self, rows, actions):
        self.rows, self.actions = rows, actions

    def series_rows(self, sym, months, end):
        return [{"date": d, "series": "EQ", "open": o, "close": c, "prevClose": p} for d, o, c, p in self.rows if d <= end]

    def corporate_actions(self, sym, a, b):
        return [x for x in self.actions if a < x["exDate"] <= b]


def nights(sym, rows, actions):
    doc = None
    for d, o, c, p in rows:
        doc, _ = op.update_closes(doc, {sym: {"close": c, "date": d, "prev_close": p, "open": o}}, Nse(rows, actions),
                                  now=dt.datetime.fromisoformat(d + "T23:45:00+05:30"), holidays={"dates": {}})
    assert op.check_closes(doc) == []
    return doc["stocks"][sym], doc


MITTAL = [("2026-12-11", 0.88, 0.90, 0.88), ("2026-12-14", 0.90, 0.89, 0.90), ("2026-12-28", 9.41, 8.87, 8.9), ("2026-12-29", 8.9, 8.95, 8.87)]


def test_my_money_counts_from_the_first_day_of_the_new_shares():
    """Prices of 14 and 28 Dec real. How NSE names such an event is not known: here it is a SPLIT with factor 10."""
    r, _ = nights("MITTAL", MITTAL, [{"exDate": "2026-12-15", "actionType": "SPLIT", "adjustmentFactor": 10.0}])
    assert r["e"] == [["2026-12-28", 10.0]] and r["p"][1] == pytest.approx(9.0)          # the closes before it in the new shares


def test_a_split_of_an_ordinary_day_keeps_its_day():
    rows = [("2026-12-21", 100, 100, 100), ("2026-12-22", 20, 20.2, 100), ("2026-12-23", 20, 20.4, 20.2)]
    assert nights("S", rows, [{"exDate": "2026-12-22", "actionType": "SPLIT", "adjustmentFactor": 0.2}])[0]["e"] == [["2026-12-22", 0.2]]


# ---------------------------------------------------------------- LA10-6: a demerger outside the list
GLYCO = [("2026-08-31", 1180.0, 1147.3, 1178.3), ("2026-09-01", 1149.8, 1111.7, 1147.3), ("2026-09-02", 225.0, 236.2, 1111.7), ("2026-09-03", 248.0, 248.0, 236.2),
         ("2026-09-04", 260.4, 260.4, 248.0), ("2026-09-07", 273.4, 273.4, 260.4), ("2026-09-08", 274.7, 287.0, 273.4), ("2026-09-18", 250.1, 263.7, 248.7)]        # INDIAGLYCO, real


def test_a_demerger_outside_the_list_never_ends_by_the_calendar():
    import subprocess
    _, doc = nights("INDIAGLYCO", GLYCO, [{"exDate": "2026-09-02", "actionType": "OTHER", "purpose": "Demerger", "adjustmentFactor": 1.0}])
    js = f"""const W=globalThis.WealthCore=require({json.dumps(str(REPO / 'website/assets/wealth_core.js'))}),G=require({json.dumps(str(REPO / 'website/assets/groww.js'))});
      const d={json.dumps(doc)},row=G.outsideRow(d,'INDIAGLYCO',d.asof);
      console.log(['2026-09-01','2026-09-07','2026-09-08','2026-09-18'].map(f=>{{const h={{type:'STOCK',id:'INDIAGLYCO',quantity:100,avg_cost:1111.7,buy_date:'2026-08-28',file_asof:f}};
        return W.holdingVerdict(W.sellAlerts(h,row,row.components.price.close,{{today:d.asof,highest:G.outsideHigh(d,h.id,h.buy_date),rules:{{stop_loss_from_entry_pct:18,stop_loss_from_high_pct:20}},redFlags:[]}}),{{holdingType:'STOCK'}}).verdict}}).join())"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-600:]
    assert r.stdout.strip() == "WATCH,WATCH,WATCH,WATCH"


# ---------------------------------------------------------------- the page
def test_the_first_sentence_gets_what_it_needs():
    """LA10-3, LA11-3, LA11-11: the numbers behind the sentence (the sentence itself is tested in node)."""
    call = re.search(r"W\.todaySentence\(\{.*?asof: asof \}\)", APP, re.S).group(0)
    for bit in ("part: part.length", "closed: closed", "unread: notLoaded().length", "unread_stocks: notLoadedStocks().length"):
        assert bit in call, bit
    assert "x.unchecked === 'PART'" in APP and "W.marketClosed(S.real, nowIst())" in APP


def test_no_word_calls_a_share_outside_the_list_a_fault_of_the_file():
    """LA11-4, and D225: no "500" in the words."""
    assert "list of 500" not in APP and "W.unreadHelp(list, symbolAsked())" in APP
    assert APP.count("W.heldStockCost(S.holdings, notLoadedStocks())") == 3 and "W.heldStockCost(S.holdings, S.holdSkipped)" not in APP
