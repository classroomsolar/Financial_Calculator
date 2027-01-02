"""Last Audit 1, Block 2 of the fixes (2 Jan 2027): prices, dividends, highest close - LA06-1 to LA06-6, LA06-9, LA06-10, LA14-7.
SYNTHETIC data unless a line says "real" (NSE's own rows, read 1 and 2 Jan 2027). No network."""
import datetime as dt
import json
import subprocess

import pytest
import test_universe_store as tus
import yaml
from test_audit_1_part_06 import LAST, PREV, QUIET, REPO, RULES, Nse, evening, step, stored  # noqa: F401 - stored is a fixture
from test_own_prices import Client, at, closes, q, run

from decision import prices, rules
from sources import nse_mcp, own_prices as op
from sources.nse_mcp import SourceDataError
from universe import backfill, store

D1, D2, D3, D4 = "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"
MM = [{"exDate": d, "actionType": "DIVIDEND", "purpose": f"Dividend - Rs {rs} Per Share", "adjustmentFactor": 1.0}            # real, M&M
      for d, rs in (("2022-07-14", 11.55), ("2023-07-14", 16.25), ("2024-07-05", 21.10), ("2025-07-04", 25.30), ("2026-07-03", 33))]


def page(doc, sym, buy, cost, today):
    """What the site says of ten shares, with a holdings file of the day of the prices."""
    js = f"""const W=globalThis.WealthCore=require({json.dumps(str(REPO / 'website/assets/wealth_core.js'))}),G=require({json.dumps(str(REPO / 'website/assets/groww.js'))});
      const d={json.dumps(doc)},h={{type:'STOCK',id:{json.dumps(sym)},quantity:10,avg_cost:{cost},buy_date:'{buy}',file_asof:d.asof}},row=G.outsideRow(d,h.id,'{today}');
      const a=W.sellAlerts(h,row,row.components.price.close,{{today:'{today}',highest:G.outsideHigh(d,h.id,h.buy_date),rules:{json.dumps(RULES)},redFlags:[]}});
      console.log(W.holdingVerdict(a.concat(W.basisAlerts(h,row)),{{holdingType:'STOCK'}}).verdict)"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-600:]
    return r.stdout.strip()


def manifest_edit(st, change):
    m = tus.manifest(st)
    change(m["symbols"])
    store.save_json(st / "manifest.json", m)


# ---------------------------------------------------------------- LA06-1: symbols with "&"
def server(answers, asked):
    """NSE's service behind the program's own client: what is really sent is seen."""
    def post(url, payload, headers):
        if "id" not in payload:
            return 202, {}, ""
        res = {}
        if payload["method"] == "tools/call":
            a = payload["params"]["arguments"]
            asked.append((payload["params"]["name"], a.get("symbol") or a.get("symbols")))
            got = {"quotes": []} if "symbols" in a else answers.get(a["symbol"], {"actions": []})
            res = {"content": [{"type": "text", "text": json.dumps(got)}]}
        return 200, {}, json.dumps({"jsonrpc": "2.0", "id": payload["id"], "result": res})
    return nse_mcp.NseMcpClient(post=post)


def test_ampersand_symbols_get_their_events():
    """Real: asked as "M&M" NSE's tool gives an empty list without an error, as "M%26M" all five dividends."""
    asked = []
    c = server({"M%26M": {"actions": MM}}, asked)
    assert c.corporate_actions("M&M", "2021-12-07", "2027-01-02") == MM
    assert backfill._corporate_actions(tus.F(c), "M&M", "2021-12-07", "2027-01-02") == MM
    assert c.corporate_actions("BAJAJ-AUTO", "2021-12-07", "2027-01-02") == []
    c.bulk_quote(["M&M"])                                                    # prices and quotes know the plain symbol
    assert asked == [("get_corporate_actions", "M%26M")] * 2 + [("get_corporate_actions", "BAJAJ-AUTO"), ("get_bulk_quote", ["M&M"])]


def test_the_day_nse_mends_its_tool_the_plain_symbol_still_finds_them():
    assert server({"M&M": {"actions": MM}}, []).corporate_actions("M&M", "2021-12-07", "2027-01-02") == MM


@pytest.mark.parametrize("reply", [{"error": "busy", "actions": []}, {"symbol": "M&M"}, {"warning": "part of it", "actions": MM[:1]}])
def test_no_list_is_no_answer_in_both_programs(reply):
    c = server({"M%26M": reply, "TCS": reply}, [])
    for s in ("M&M", "TCS"):
        for ask in (c.corporate_actions, lambda *a: backfill.corporate_events(c.call, *a)):
            with pytest.raises(SourceDataError):
                ask(s, "2021-12-07", "2027-01-02")


class Amp(tus.SyntheticMcp):
    def call(self, tool, a):
        r = super().call(tool, a)
        if tool == "get_corporate_actions":
            r = {"symbol": a["symbol"], "actions": [x for x in MM if x["exDate"] <= a["toDate"]] if a["symbol"] == "M%26M" else []}
        return r


def test_a_stored_ampersand_symbol_is_read_once_more_without_a_price_call(tmp_path):
    assert backfill.run(tmp_path, ["M&M", "TCS"], tus.F(Amp()), run_id="1", **QUIET) == 0

    def as_before(syms):                                                     # the store of 1 Jan 2027: 0 events, status ok
        ca = syms["M&M"]["corporate_actions"]
        ca.pop("asked_as")
        ca["dividend_events"] = []
    manifest_edit(tmp_path, as_before)
    n = Amp()
    assert backfill.run(tmp_path, ["M&M", "TCS"], tus.F(n), run_id="2", **QUIET) == 0
    assert [a["symbol"] for t, a in n.log if t != "get_index_snapshot"] == ["M%26M"]
    ca = tus.manifest(tmp_path)["symbols"]["M&M"]["corporate_actions"]
    assert len(ca["dividend_events"]) == 5 and ca["asked_as"] == "M%26M" and ca["status"] == "ok"
    n = Amp()
    backfill.run(tmp_path, ["M&M", "TCS"], tus.F(n), run_id="3", **QUIET)
    assert [t for t, _ in n.log] == ["get_index_snapshot"]                   # once, not every night


def test_a_bonus_of_an_ampersand_share_is_no_fall_on_my_money():
    bonus = [{"exDate": D2, "actionType": "BONUS", "purpose": "Bonus 1:4", "adjustmentFactor": 0.8}]

    class C(Client):
        corporate_actions = nse_mcp.NseMcpClient.corporate_actions

        def call(self, tool, a):
            return {"actions": bonus if a["symbol"] == "M%26M" else []}
    doc, _ = run([(D1, {"M&M": q(3480, D1)})], C())
    doc, log = step(doc, D2, {"M&M": q(2770, D2, 3480, 2780)}, C())
    assert log["events"] == [f"M&M {D2} x0.8"] and page(doc, "M&M", D1, 3480, D3) != "SELL"        # the old code: SELL


# ---------------------------------------------------------------- LA06-4: known events never vanish
class Lists(tus.SyntheticMcp):
    """give(symbol, NSE's list) -> what the service answers that night."""
    def __init__(self, give, **kw):
        super().__init__(**kw)
        self.give = give

    def call(self, tool, a):
        r = super().call(tool, a)
        return {**r, "actions": self.give(a["symbol"], r["actions"])} if tool == "get_corporate_actions" else r


def nothing(sym, acts):
    return []


def test_known_events_never_vanish(stored):  # noqa: F811
    before = tus.manifest(stored)["symbols"]["X"]
    assert [x["factor"] for x in before["corporate_actions"]["applied"]] == [0.5]
    peak = max(b["close"] for b in store.read_bars(store.adj_path(stored, "X")))
    rc, m = evening(stored, Lists(nothing))
    e, ca = m["symbols"]["X"], m["symbols"]["X"]["corporate_actions"]
    assert [x["factor"] for x in ca["applied"]] == [0.5] and ca["dividend_events"] and ca["status"] == "ok"
    assert max(b["close"] for b in store.read_bars(store.adj_path(stored, "X"))) == pytest.approx(peak, rel=0.02)
    assert ca["events_kept"]["answer"] == "none of them" and ca["events_kept"]["since"] == LAST.isoformat()
    assert rc == 10 and "X" in m["pending"] and "X" in m["short_answers"] and e["last_date"] == LAST.isoformat()      # asked again tonight
    assert evening(stored, Lists(nothing))[0] == 0                                                                    # ... once
    rep = backfill.verify(stored, ["X", "Y", "Z"], None)
    assert any(x.startswith("EVENTS_KEPT X: since 2026-12-04 NSE's list lacks 2 event(s)") for x in backfill.verify_warnings(rep))
    rc, m = evening(stored, tus.SyntheticMcp(), run_id="3")                                                           # the next slot: NSE answers
    assert rc == 0 and m["pending"] == [] and "events_kept" not in m["symbols"]["X"]["corporate_actions"]


def test_a_night_with_empty_lists_for_many_shares_is_no_verified_store(tmp_path):
    syms = [f"S{i}" for i in range(40)]                                      # the engine can lose one of 40
    backfill.run(tmp_path, syms, tus.F(tus.SyntheticMcp(last=PREV)), run_id="1", **QUIET)
    for _ in range(2):
        backfill.run(tmp_path, syms, tus.F(Lists(nothing)), run_id="2", **QUIET)
    fails = backfill.verify_failures(backfill.verify(tmp_path, syms, None))
    assert fails and fails[0].startswith("TOO_MANY_BAD_SYMBOLS 40")


def test_a_corrected_list_is_believed_after_a_week_an_empty_one_never(stored):  # noqa: F811
    def no_split(sym, acts):
        return [x for x in acts if x["actionType"] != "SPLIT"]
    later = LAST + dt.timedelta(days=10)
    evening(stored, Lists(no_split))
    m = evening(stored, Lists(no_split), run_id="3")[1]["symbols"]["X"]["corporate_actions"]
    assert m["events_kept"]["answer"] == "others are there" and len(m["applied"]) == 1
    rc, m = evening(stored, Lists(no_split, last=later), run_id="4")
    assert rc == 0 and m["pending"] == [] and m["symbols"]["X"]["corporate_actions"]["applied"] == []
    rc, m = evening(stored, Lists(nothing, last=later + dt.timedelta(days=1)), run_id="5")
    evening(stored, Lists(nothing, last=later + dt.timedelta(days=14)), run_id="6")
    rc, m = evening(stored, Lists(nothing, last=later + dt.timedelta(days=14)), run_id="7")
    ca = m["symbols"]["X"]["corporate_actions"]
    assert ca["dividend_events"] and not ca["events_kept"]["ask_again"] and m["pending"] == [] and rc == 0


def test_a_failed_lookup_does_not_make_the_next_empty_list_believable(stored):  # noqa: F811
    for r in ("2", "2"):
        rc, m = evening(stored, tus.SyntheticMcp(ca_fail=["X"]), run_id=r)
    assert m["symbols"]["X"]["corporate_actions"]["status"] == "CORPORATE_ACTIONS_UNVERIFIED"
    rc, m = evening(stored, Lists(nothing), run_id="3")
    assert [x["factor"] for x in m["symbols"]["X"]["corporate_actions"]["applied"]] == [0.5]


def test_a_symbol_that_ended_keeps_its_events_and_holds_nothing_up(stored):  # noqa: F811
    """Real, TCIEXP: from the first day of its new symbol on NSE gives an empty list for the old one, and there is no price to come."""
    n = Lists(lambda s, acts: [] if s == "X" else acts, holes={("X", LAST)})
    rc, m = evening(stored, n)
    ca = m["symbols"]["X"]["corporate_actions"]
    assert rc == 0 and m["pending"] == [] and m["no_bar_for_target"] == ["X"] and len(ca["applied"]) == 1 and ca["events_kept"]


def test_events_are_compared_by_their_day_and_what_they_do():
    d = {"exDate": "2026-06-01", "actionType": "DIVIDEND", "purpose": "Dividend - Rs 3 Per Share"}
    ca = {"split_bonus_events": [], "dividend_events": [d], "other_events": [{"exDate": "2026-07-01", "actionType": "OTHER", "purpose": "Annual General Meeting"}]}
    now = [{"exDate": "2026-06-01", "actionType": "OTHER", "purpose": "Interim Divdend - Rs 3 Per Share"}]
    assert backfill._with_known_events(now, ca, "2021-12-07", "2026-12-04") == (now, None)         # another spelling; a meeting does nothing
    got, kept = backfill._with_known_events([], ca, "2021-12-07", "2026-12-04")
    assert got == [d] and len(kept["events"]) == 1
    assert backfill._with_known_events([], ca, "2026-06-01", "2026-12-04") == ([], None)           # outside the window


# ---------------------------------------------------------------- LA06-3, LA06-6: no price is not "did not trade"
def test_many_symbols_without_a_bar_fail_verify_alone(tmp_path):
    syms = [f"S{i}" for i in range(40)]
    backfill.run(tmp_path, syms, tus.F(tus.SyntheticMcp(last=PREV)), run_id="1", **QUIET)
    for _ in range(2):
        backfill.run(tmp_path, syms, tus.F(tus.SyntheticMcp(holes={(s, LAST) for s in syms})), run_id="2", **QUIET)
    rep = backfill.verify(tmp_path, syms, None)
    assert rep["symbols_missing_or_failed"] == [] and backfill.verify_failures(rep) == [
        "TOO_MANY_BAD_SYMBOLS 40 (not ok or no bar on the target session), limit 1"]
    for bad, limit, want in ((1, 1, 0), (2, 1, 1)):
        r = {"universe_symbols": 40, "no_bar_for_target": {"symbols": syms[:bad]}}
        assert len(backfill.verify_failures(r)) == want
    assert backfill.verify_failures({"universe_symbols": 5, "no_bar_for_target": {"symbols": ["A"]}}) == []      # a small list: one is accepted


@pytest.mark.parametrize("reply, open_", [
    ({"error": "service busy", "quotes": []}, True), ({"quotes": []}, True), ({"quotes": [{"symbol": "Y", "error": "timeout"}]}, True),
    (SourceDataError("x"), True), ({"quotes": [{"symbol": "Y", "error": "not found"}]}, False),
    ({"quotes": [{"symbol": "Y", "close": 1, "date": PREV.isoformat()}]}, False)])
def test_quote_without_an_answer_keeps_the_share_open(stored, reply, open_):  # noqa: F811
    class Q(Nse):
        def call(self, tool, a):
            if tool == "get_bulk_quote":
                if isinstance(reply, Exception):
                    raise reply
                return reply
            return super().call(tool, a)
    lines = []
    n = Q()
    n.holes = {("Y", LAST)}
    backfill.run(stored, ["X", "Y", "Z"], tus.F(n), run_id="2", log=lines.append)
    m = tus.manifest(stored)
    assert (m["pending"], m["no_bar_for_target"]) == ((["Y"], []) if open_ else ([], ["Y"]))
    assert any("::warning::" in x and "Y" in x for x in lines) == open_


# ---------------------------------------------------------------- LA06-2: the dividends of the two price stores
def a_store(root, sym, bars, dividends):
    rows = [{"date": d, "series": "EQ", "open": c, "high": c, "low": c, "close": c, "prev_close": c, "volume": 1, "traded_value": 1} for d, c in bars]
    store.write_gz(store.raw_path(root, sym), store.to_csv_bytes(rows, store.RAW_COLUMNS))
    m = store.load_json(root / "manifest.json", {"symbols": {}})
    m["symbols"][sym] = {"corporate_actions": {"status": "ok", "dividend_events": [
        {"exDate": d, "actionType": "DIVIDEND", "purpose": t} for d, t in dividends], "other_events": []}}
    store.save_json(root / "manifest.json", m)
    return root


def test_every_dividend_of_the_stores_is_in_the_closes_file(tmp_path, capsys):
    """Real case: BAJAJNIV (was MAHSCOOTER) bought 13 Aug 2025 at 15,677: "19.58% below entry" = Sell, with its dividends no Sell."""
    st = a_store(tmp_path / "market-data-all", "OUT", [("2025-06-01", 1000), ("2026-06-01", 1000), (D1, 830), (D2, 825), (D3, 818)], [
        ("2025-07-01", "Dividend - Rs 10 Per Share"), ("2026-06-01", "Dividend - Rs 60 Per Share"), (D2, "Dividend - Rs 8.3 Per Share"), (D3, "Dividend")])
    doc, _ = run([(D1, {"OUT": q(830, D1), "NONE": q(5, D1)}), (D2, {"OUT": q(825, D2, 830), "NONE": q(5, D2)}), (D3, {"OUT": q(818, D3, 825), "NONE": q(5, D3)})])
    assert page(doc, "OUT", "2025-06-15", 1000, D4) == "SELL"
    added = op.fill_dividends(doc, [tmp_path / "gone", st])
    assert op.check_closes(doc) == [] and "gone cannot be read" in capsys.readouterr().out
    assert doc["stocks"]["OUT"]["c"] == [["2025-07-01", 0.99], ["2026-06-01", 0.94], [D2, 0.99], [D3, None]] and len(added) == 4
    assert closes(doc, "OUT") == [(D2, 825), (D3, 818)]                      # the close of D1 in today's shares is 821.70 and no highest one
    assert page(doc, "OUT", "2025-06-15", 1000, D4) != "SELL" and "c" not in doc["stocks"]["NONE"]
    assert op.fill_dividends(doc, [st]) == []                                # nothing twice


def test_a_dividend_after_the_last_close_waits_and_an_unread_amount_is_replaced(tmp_path):
    st = a_store(tmp_path / "s", "OUT", [(D1, 100), (D2, 99), (D3, 98)], [(D2, "Dividend - Rs 5 Per Share"), (D3, "Dividend - Rs 1 Per Share")])
    doc, _ = run([(D1, {"OUT": q(100, D1), "AAA": q(5, D1)}), (D2, {"OUT": q(99, D2, 100), "AAA": q(5, D2)}), (D3, {"AAA": q(5, D3)})])
    doc["stocks"]["OUT"]["c"] = [[D2, None]]
    assert op.fill_dividends(doc, [st]) == [f"OUT {D2}"] and doc["stocks"]["OUT"]["c"] == [[D2, 0.95]]


# ---------------------------------------------------------------- LA06-5: a share with a new symbol
def test_my_money_follows_a_renamed_share():
    """TCIEXP -> TCIEXG on 30 Dec 2026, real closes."""
    days = ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"]
    doc, _ = run([(days[0], {"TCIEXP": q(344.5, days[0]), "AAA": q(5, days[0])}), (days[1], {"TCIEXP": q(336.6, days[1], 344.5), "AAA": q(5, days[1])}),
                  (days[2], {"TCIEXG": q(331, days[2], 336.6), "AAA": q(5, days[2])})], Client())
    assert sorted(doc["stocks"]) == ["AAA", "TCIEXG", "TCIEXP"]
    doc["stocks"]["TCIEXP"]["c"] = [["2026-02-06", 0.98]]
    names = {"TCIEXP": "TCIEXG", "AAA": "BBB"}                               # AAA is still traded: that row is not used
    new, log = op.update_closes(doc, Client.see({"TCIEXG": q(333.55, days[3], 331), "AAA": q(5, days[3])}), Client(), now=at(days[3]), names=names)
    assert op.check_closes(new) == [] and new["renamed"] == {"TCIEXP": "TCIEXG"} and log["renamed"] == ["TCIEXP -> TCIEXG"]
    assert closes(new, "TCIEXG") == [(days[0], 344.5), (days[1], 336.6), (days[3], 333.55)] and "TCIEXP" not in new["stocks"]
    assert new["stocks"]["TCIEXG"]["c"] == [["2026-02-06", 0.98]] and new["stocks"]["TCIEXG"]["f"] == 0
    csv = ("Stock name,ISIN,Quantity,Buy date,Buy price,Buy value,Closing date,Closing price,Closing value,Unrealised P&L,Remark\\n"
           "TCI EXPRESS LIMITED,INZSMPL00029,10,05-06-2025,400,4000,31-12-2026,333.55,3335.5,-664.5,")
    old = "type,id,name,quantity,avg_cost,buy_date,cost_basis_checked,isin\\nSTOCK,TCIEXP,TCI EXPRESS LIMITED,10,400,2025-06-05,yes,INZSMPL00029\\n"
    js = f"""const W=globalThis.WealthCore=require({json.dumps(str(REPO / 'website/assets/wealth_core.js'))}),G=require({json.dumps(str(REPO / 'website/assets/groww.js'))});
      const d={json.dumps(new)}, g=G.readGroww(W.csvRows('{csv}').rows,{{isinMap:{{}},closes:d,today:'2027-01-01',known:G.knownShares('{old}')}});
      console.log(JSON.stringify({{id:g.rows.map(x=>x.id),ask:g.ask.length,now:[G.symbolNow(d,'TCIEXP'),G.symbolNow(d,'AAA'),G.symbolNow(null,'TCIEXP'),G.symbolNow(d,'constructor')],
        text:G.mergeHoldings('{old}',[g],d).text, high:G.outsideHigh(d,G.symbolNow(d,'TCIEXP'),'2026-12-28').value}}))"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-600:]
    r = json.loads(r.stdout)
    assert r["id"] == ["TCIEXG"] and r["ask"] == 0 and r["now"] == ["TCIEXG", "AAA", "TCIEXP", "CONSTRUCTOR"] and r["high"] == 344.5
    assert r["text"].splitlines()[1].startswith("STOCK,TCIEXG,") and "yes" in r["text"]            # his own note stays with the lot


def test_a_rename_that_was_written_down_before_keeps_one_row():
    doc, _ = run([(D1, {"OLD": q(100, D1), "AAA": q(5, D1)}), (D2, {"OLD": q(90, D2, 100), "AAA": q(5, D2)})])
    doc, _ = op.update_closes(doc, Client.see({"NEW": q(91, D3, 90), "AAA": q(5, D3)}), Client(), now=at(D3), names={"OLD": "NEW"})
    assert closes(doc, "NEW") == [(D1, 100), (D3, 91)] and sorted(doc["stocks"]) == ["AAA", "NEW"]


def test_the_closes_before_an_unexplained_jump_of_the_new_symbol_stay_out():
    stocks = {"OLD": {"f": 0, "p": [0, 100.0]}, "NEW": {"f": 2, "p": [2, 20.0], "e": [[D3, None]]}}
    got, _, done = op.follow_renames(stocks, {}, [D1, D2, D3], {"OLD": "NEW"}, {"NEW"})
    assert got == {"NEW": {"f": 2, "p": [2, 20.0], "e": [[D3, None]]}} and done and stocks["OLD"]          # the rows given are not changed
    both = {"OLD": {"f": 0, "p": [0, 95.0, 1, 90.0], "c": [[D2, 0.95]]}, "NEW": {"f": 2, "p": [2, 80.0], "c": [[D2, 0.95], [D3, 0.9]]}}
    assert op.follow_renames(both, {}, [D1, D2, D3], {"OLD": "NEW"}, {"NEW"})[0]["NEW"] == {
        "f": 0, "p": [0, 85.5, 1, 81.0, 2, 80.0], "c": [[D2, 0.95], [D3, 0.9]]}                          # no dividend is taken off twice
    got, _, done = op.follow_renames(stocks, {"NEW": {}}, [D1, D2, D3], {"OLD": "NEW"}, {"NEW"})
    assert sorted(got) == ["NEW", "OLD"] and not done                                                      # an open question is answered first


# ---------------------------------------------------------------- LA06-9 and LA14-7 on My money
DIVI = {"2026-12-28": ("EQ", 12929, 12954, 12929), "2026-12-29": ("EQ", 12900, 13253, 12954), "2026-12-30": ("BL", 12655.97, 12655.97, 12888),
        "2026-12-31": ("BL", 12575.47, 12575.47, 12655.97), "2027-01-01": ("EQ", 13000, 13097, 13080)}             # real, DIVISLAB


class Divi(Client):
    def __init__(self, rows):
        super().__init__()
        self.rows = rows

    def series_rows(self, sym, months, end):
        return [{"date": d, "series": s, "open": o, "close": c, "prevClose": p} for d, (s, o, c, p) in self.rows.items() if d <= end] if sym == "DIVISLAB" else \
            super().series_rows(sym, months, end)


def divi(rows, days):
    doc = None
    for d in days:
        s, o, c, p = rows[d]
        quote = {"close": c, "date": d, "prev_close": p, "open": o, "high": c if s == "BL" else max(o, c) + 5, "low": c if s == "BL" else min(o, c) - 5}
        doc, log = op.update_closes(doc, {"DIVISLAB": quote, **Client.see({"AAA": q(5, d)})}, Divi(rows), now=at(d), holidays={"dates": {}})
        assert op.check_closes(doc) == [], op.check_closes(doc)
    return doc, log


def test_a_block_deal_after_a_missed_night():
    doc, log = divi(DIVI, ["2026-12-28", "2026-12-30"])                       # the night of 29 Dec did not run
    assert closes(doc, "DIVISLAB") == [("2026-12-29", 13253)] and log["other_paper"] == ["DIVISLAB"]
    doc, _ = divi(DIVI, ["2026-12-28", "2026-12-30", "2026-12-31", "2027-01-01"])
    assert closes(doc, "DIVISLAB") == [("2026-12-29", 13253), ("2027-01-01", 13097)]


def test_a_wrong_last_close_goes_when_the_history_shows_another_paper():
    """The file holds the block deal of 30 Dec as a close (made so by the older program); the closes after it are lower."""
    rows = {**DIVI, "2026-12-29": ("EQ", 12500, 12500, 12954), "2027-01-01": ("EQ", 12300, 12300, 12350)}
    doc, _ = divi(rows, ["2026-12-28"])
    doc["dates"] += ["2026-12-29", "2026-12-30"]
    doc.update(asof="2026-12-30")
    for s, p in (("DIVISLAB", [0, 12954, 2, 12655.97]), ("AAA", [2, 5])):
        doc["stocks"][s]["p"] = p
    for d in ("2026-12-31", "2027-01-01"):
        s, o, c, p = rows[d]
        doc, log = op.update_closes(doc, {"DIVISLAB": {"close": c, "date": d, "prev_close": p, "open": o}, **Client.see({"AAA": q(5, d)})}, Divi(rows), now=at(d),
                                    holidays={"dates": {}})
        assert op.check_closes(doc) == []
    assert log["wrong_close"] == ["DIVISLAB 2026-12-31 12575.5", "DIVISLAB 2026-12-30 12656"]
    assert closes(doc, "DIVISLAB") == [("2026-12-28", 12954), ("2026-12-29", 12500), ("2026-12-31", 12350), ("2027-01-01", 12300)]


def test_when_every_close_was_another_paper_the_row_begins_again():
    rows = {"2026-12-30": ("BL", 90, 90, 90), "2026-12-31": ("EQ", 70, 70, 71), "2027-01-01": ("EQ", 69, 69, 70)}
    doc = {"schema": op.CLOSES_SCHEMA, "asof": "2026-12-30", "since": "2026-12-30", "dates": ["2026-12-30"], "stocks": {"DIVISLAB": {"f": 0, "p": [0, 90]}, "AAA": {"f": 0, "p": [0, 5]}}}
    doc, log = op.update_closes(doc, {"DIVISLAB": q(70, "2026-12-31", 71), **Client.see({"AAA": q(5, "2026-12-31")})}, Divi(rows), now=at("2026-12-31"))
    assert op.check_closes(doc) == [] and closes(doc, "DIVISLAB") == [("2026-12-31", 70)] and log["wrong_close"]


def test_the_close_of_a_session_the_file_never_saw_counts():
    """A special session on a Sunday: no run, no row, and Monday's previous close is its close (real pattern: FINCABLES, 8 Nov 2026)."""
    hol = {"dates": {}}
    fri, mon = "2026-11-06", "2026-11-09"
    shares = {f"S{i}": q(100, fri) for i in range(op.MAX_OTHER_PREV + 5)}
    c = Client()
    doc, _ = op.update_closes(None, Client.see({**shares, "FINCABLES": q(1270, fri)}), c, now=at(fri), holidays=hol)
    doc, _ = op.update_closes(doc, Client.see({**{s: q(101, mon, 103) for s in shares}, "FINCABLES": q(1250, mon, 1309)}), c, now=at(mon), holidays=hol)
    assert op.check_closes(doc) == [] and doc["dates"] == [fri, "2026-11-08", mon] and c.history == []
    assert closes(doc, "FINCABLES") == [("2026-11-08", 1309), (mon, 1250)]
    doc, _ = op.update_closes(None, Client.see({"AAA": q(100, D1)}), c, now=at(D1), holidays=hol)
    doc, _ = op.update_closes(doc, Client.see({"AAA": q(103, D3, 110)}), c, now=at(D3), holidays=hol)            # a night without a run
    assert doc["dates"] == [D1, D2, D3] and closes(doc, "AAA") == [(D2, 110), (D3, 103)]


# ---------------------------------------------------------------- LA14-7 on the list and in the paper portfolio
def bar(d, c, pc, f=1.0):
    return {"date": d, "open": c, "high": c, "low": c, "close": c, "prev_close": pc, "adj_factor": f, "series": "EQ"}


ELECTHERM = [bar("2026-11-05", 660.0, 655.0), bar("2026-11-06", 669.2, 660.0), bar("2026-11-09", 650.0, 709.9), bar("2026-12-31", 544.7, 650.0)]


class PS:
    manifest = {"symbols": {}}

    def __init__(self, bars, **entry):
        self.bars, self.e = bars, {"status": "ok", "flags": [], "corporate_actions": {}, **entry}

    def entry(self, sym):
        return self.e

    def adj(self, sym):
        return self.bars
    raw = adj

    def file_unreadable(self, sym):
        return False


def test_the_high_of_a_lost_day_counts():
    """Real: ELECTHERM closed the special session of Sunday 8 Nov 2026 at 709.90; the store has no row of it, the next one says so."""
    s = prices.peak_staircases(PS(ELECTHERM), ["ELECTHERM"], "2026-12-31")["symbols"]["ELECTHERM"]
    assert prices.highest_since(s["points"], "2026-11-06") == 709.9 and ("2026-11-08", 709.9) in s["points"]
    assert prices.highest_since(s["points"], "2026-11-09") == 650.0 and s["points"][-1] == ("2026-12-31", 544.7)
    assert prices.highest_since(prices.peak_staircases(PS(ELECTHERM), ["E"], "2026-11-06")["symbols"]["E"]["points"], "2026-11-05") == 669.2        # not known yet
    pos = {"entry_date": "2026-11-06", "invested_inr": 50000, "fraction": 1.0}
    by = {b["date"]: b for b in ELECTHERM}
    lost = rules.lost_closes(PS(ELECTHERM), "ELECTHERM", "2026-12-31")
    assert rules.position_marks(pos, by, "2026-12-31", lost)["high"] == 709.9
    assert rules.position_marks({**pos, "entry_date": "2026-11-09"}, by, "2026-12-31", lost)["high"] == 650.0
    assert rules.nav({"cash": 0.0, "positions": {"ELECTHERM": pos}}, PS(ELECTHERM), "2026-12-31")[1]["ELECTHERM"]["high"] == 709.9


@pytest.mark.parametrize("why, bars, flags", [
    ("a split between the rows", [bar("2026-11-06", 50.0, 49.0, 0.5), bar("2026-11-09", 48.0, 96.0)], []),
    ("a flagged jump", [bar("2026-11-06", 50.0, 49.0), bar("2026-11-09", 48.0, 96.0)], ["UNEXPLAINED_MOVE 2026-11-09"]),
    ("an unadjusted demerger", [bar("2026-11-06", 50.0, 49.0), bar("2026-11-09", 48.0, 60.0)], ["DEMERGER_UNADJUSTED 2026-11-09"]),
    ("no trading day between", [bar("2026-11-04", 50.0, 49.0), bar("2026-11-05", 48.0, 60.0)], []),
    ("nothing lost", [bar("2026-11-06", 50.0, 49.0), bar("2026-11-09", 48.0, 50.0)], []),
    ("no previous close", [bar("2026-11-06", 50.0, 49.0), bar("2026-11-09", 48.0, None)], [])])
def test_where_no_day_is_lost_nothing_is_added(why, bars, flags):
    assert prices.lost_closes(bars, {"flags": flags}, "2026-12-31") == [], why


def test_a_day_younger_than_the_list_of_trading_days(monkeypatch):
    monkeypatch.setattr(prices, "_DAYS", {"x": (set(), "2026-12-31", {"dates": {dt.date(2027, 1, 26): "Republic Day"}})})
    got = [prices.lost_closes([bar(a, 50.0, 49.0), bar(b, 48.0, 51.0)], {}, "2027-03-01") for a, b in (
        ("2027-01-25", "2027-01-28"), ("2027-01-29", "2027-02-01"), ("2027-01-28", "2027-01-29"))]
    assert got == [[{"date": "2027-01-27", "close": 51.0}], [{"date": "2027-01-31", "close": 51.0}], []]      # a weekday, a special Sunday, none


# ---------------------------------------------------------------- LA06-10: an old run started again
def test_an_older_file_never_replaces_a_newer_one(tmp_path, capsys):
    main_, own = tmp_path / "main", tmp_path / "own"
    for d in (main_, own):
        d.mkdir()

    def put(folder, name, asof, made):
        (folder / name).write_text(json.dumps({"asof": asof, "updated_at_ist": made}))
    put(main_, op.CLOSES, "2027-01-01", "2027-01-02T13:12:42+05:30")
    put(main_, op.FUNDS, "2026-12-31", "2027-01-01T23:50:00+05:30")
    put(own, op.CLOSES, "2026-12-30", "2026-12-30T23:50:00+05:30")
    put(own, op.FUNDS, "2027-01-01", "2026-12-30T23:50:00+05:30")
    args = ["hand-over", "--from", str(own), "--out-dir", str(main_)]
    assert op.main(args) == 0 and "::warning::nse_closes.json of this run" in capsys.readouterr().out
    assert json.loads((main_ / op.CLOSES).read_text())["asof"] == "2027-01-01" == json.loads((main_ / op.FUNDS).read_text())["asof"]
    put(own, op.CLOSES, "2027-01-01", "2027-01-01T23:50:00+05:30")           # the same day, made earlier: a later fill would be lost
    assert op.main(args) == 0 and json.loads((main_ / op.CLOSES).read_text())["updated_at_ist"].startswith("2027-01-02")
    (own / op.CLOSES).write_text("{")
    assert op.main(args) == 1


def test_the_job_reads_both_stores_and_hands_over_by_the_program():
    w = yaml.safe_load((REPO / ".github/workflows/own_prices.yml").read_text())["jobs"]
    text = "\n".join(s.get("run", "") for s in w["prices"]["steps"])
    assert "--store /tmp/stores/market-data --store /tmp/stores/market-data-all" in text and "for b in market-data market-data-all" in text
    commit = "\n".join(s.get("run", "") for s in w["commit"]["steps"])
    assert "hand-over --from \"$OWN\"" in commit and 'cp "$OWN' not in commit
