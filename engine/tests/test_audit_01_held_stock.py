"""01-1 (audit 22 Dec 2026): a stock the MODEL holds that leaves the Nifty 500 list keeps its price and every sell rule;
a stock renamed by a reviewed engine/config/symbol_renames.json row is followed under its new symbol. SYNTHETIC data."""
import csv
import datetime as dt
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from decision_helpers import IST, env, run  # noqa: E402

import validate_latest_json as vlj  # noqa: E402
from decision import ledger as led  # noqa: E402
from decision import synthetic  # noqa: E402
from universe import backfill, store  # noqa: E402

FRIDAY = dt.datetime(2026, 12, 4, 19, 30, tzinfo=IST)


def edit_universe(e, change):
    p = Path(e["universe"])
    rows = list(csv.DictReader(p.open(encoding="utf-8")))
    fields = list(rows[0])
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fields)
        w.writeheader()
        w.writerows(r for r in map(change, rows) if r)


def without(*syms):
    return lambda r: None if r["symbol"] in syms else r


def rows_of(res, sym):
    return [(a["action"], a["rule"]) for a in res["doc"]["actions"] if a["symbol"] == sym]


def orders(res, sym):
    return [(o["side"], o["rule"]) for o in res["ledger_events"] if o["event"] == "ORDER" and o["symbol"] == sym]


def test_held_stock_out_of_the_list_keeps_the_rank_stop_and_red_flag_exits(tmp_path):
    """Its bars go on (the price job fetches held model stocks), so the weekly check sells it: D22a. A stop-loss and a
    confirmed red flag on such a stock work too."""
    e = env(tmp_path, now=FRIDAY, evening_ran=False)
    edit_universe(e, without("SYNWEAK", "SYNCRASH", "SYNFLAG"))
    res = run(e, now=FRIDAY, mode="evening", persist=True)
    assert not vlj.validate(res["doc"], require_version="2.1")
    assert orders(res, "SYNWEAK") == [("SELL", "D22a")] and rows_of(res, "SYNWEAK") == [("SELL", "D22a")]
    assert orders(res, "SYNCRASH") == [("SELL", "D22b")]
    assert orders(res, "SYNFLAG") == [("SELL", "D22c")]


def test_held_stock_out_of_the_list_without_a_price_says_so_and_is_never_sold_blind(tmp_path):
    e = env(tmp_path, now=FRIDAY, evening_ran=False)
    edit_universe(e, without("SYNWEAK"))
    root, cut = Path(e["store"]), e["sessions"][-6]
    for p, cols in ((store.raw_path(root, "SYNWEAK"), store.RAW_COLUMNS), (store.adj_path(root, "SYNWEAK"), store.ADJ_COLUMNS)):
        store.write_gz(p, store.to_csv_bytes([b for b in store.read_bars(p) if b["date"] <= cut], cols))
    res = run(e, now=dt.datetime(2026, 12, 5, 9, 5, tzinfo=IST), mode="weekly", persist=True)
    assert not vlj.validate(res["doc"], require_version="2.1")
    a, = [a for a in res["doc"]["actions"] if a["symbol"] == "SYNWEAK"]
    assert (a["action"], a["rule"]) == ("WATCH", "DATA")
    for words in ("no longer in the Nifty 500 list", "rank exit", "cannot be checked", "by hand"):
        assert words in a["reason"]
    assert "SYNWEAK" in {g["symbol"] for g in res["side_files"]["weekly/2026-12-04.json"]["data_gap_list"]}


def _rename(e, old, new):
    """The universe file and the store as they are after the reviewed rename PR: the new symbol with the stitched bars."""
    edit_universe(e, lambda r: {**r, "symbol": new} if r["symbol"] == old else r)
    root = Path(e["store"])
    for f in (store.raw_path, store.adj_path):
        f(root, old).rename(f(root, new))
    m = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    m["symbols"][new] = m["symbols"].pop(old)
    (root / "manifest.json").write_text(json.dumps(m), encoding="utf-8")


def test_a_renamed_holding_is_followed_and_the_ledger_is_not_rewritten(tmp_path, monkeypatch):
    e = env(tmp_path, now=FRIDAY, evening_ran=False)
    _rename(e, "SYNWEAK", "SYNNEWNAME")
    monkeypatch.setattr(led, "rename_map", lambda symbols=None, path=None: {"SYNWEAK": "SYNNEWNAME"})
    before = (Path(e["ledger"]) / led.FILE).read_bytes()
    q = synthetic.quality_scores([r["symbol"] for r in synthetic.universe_rows()], FRIDAY.date())
    q["SYNNEWNAME"] = q.pop("SYNWEAK")
    res = run(e, now=FRIDAY, mode="evening", persist=True, quality_scores=q)
    assert not vlj.validate(res["doc"], require_version="2.1")
    assert rows_of(res, "SYNWEAK") == [] and orders(res, "SYNNEWNAME") == [("SELL", "D22a")]
    assert "rank" in next(a["reason"] for a in res["doc"]["actions"] if a["symbol"] == "SYNNEWNAME")
    assert (Path(e["ledger"]) / led.FILE).read_bytes() == before
    lg = led.Ledger(e["ledger"], allow_synthetic=True)
    lg.renames = {"SYNWEAK": "SYNNEWNAME"}
    assert "SYNWEAK" in {x["symbol"] for x in lg.events} and "SYNNEWNAME" in led.replay(lg.current(), 1e6)["positions"]


def test_an_order_recorded_under_the_old_symbol_is_not_recorded_again(tmp_path):
    lg = led.Ledger(tmp_path)
    lg.append([{"event": "ORDER", "order_id": "2026-12-04:SELL:OLD", "symbol": "OLD", "side": "SELL",
                "signal_date": "2026-12-04", "execute_date": "2026-12-07"}])
    assert not lg.has_order("2026-12-04:SELL:NEW")
    lg.renames = {"OLD": "NEW"}
    assert lg.has_order("2026-12-04:SELL:NEW") and lg.has_order("2026-12-04:SELL:OLD")
    assert lg.current()[0]["symbol"] == "NEW" and lg.events[0]["symbol"] == "OLD"


def test_rename_map_uses_only_accepted_rows_and_follows_a_chain(tmp_path):
    def r(old, new, a, b, close=100.0, prev=100.0):
        return {"old": old, "new": new, "last_old_session": a, "first_new_session": b, "old_last_close": close,
                "new_first_prev_close": prev}
    p = tmp_path / "renames.json"
    p.write_text(json.dumps({"tolerance_inr": 0.01, "renames": [
        r("AAA", "BBB", "2026-03-10", "2026-03-11"), r("BBB", "CCC", "2026-06-10", "2026-06-11"),
        r("XXX", "YYY", "2026-06-10", "2026-06-11", prev=90.0)]}), encoding="utf-8")       # price break: rejected
    assert led.rename_map(["CCC"], path=p) == {"AAA": "CCC", "BBB": "CCC"}
    # the list still has the old symbol and not the new one (the universe PR is not merged): nothing is renamed yet
    assert led.rename_map(["AAA", "BBB"], path=p) == {}
    assert led.rename_map(["ETERNAL"])["ZOMATO"] == "ETERNAL"                  # the committed file


# ---------------------------------------------------------------- the price job
def _ledger(folder):
    fill = {"event": "FILL", "side": "BUY", "date": "2026-12-01", "raw_open": 1.0, "adj_open": 1.0, "value_inr": 1.0,
            "cost_inr": 0.0, "fraction": 1.0}
    led.Ledger(folder).append([
        {**fill, "order_id": "a", "symbol": "INLIST"}, {**fill, "order_id": "b", "symbol": "LEFT"},
        {**fill, "order_id": "c", "symbol": "ZOMATO"}, {**fill, "order_id": "d", "symbol": "SOLD"},
        {**fill, "order_id": "e", "symbol": "SOLD", "side": "SELL", "date": "2026-12-02"},
        {"event": "ORDER", "order_id": "f", "symbol": "WAITING", "side": "BUY", "signal_date": "2026-12-04",
         "execute_date": "2026-12-07", "value_inr": 1.0, "fraction": 1.0}])


def test_price_job_adds_the_held_and_ordered_model_stocks(tmp_path, capsys):
    _ledger(tmp_path)
    assert backfill.held_model_symbols(tmp_path, ["INLIST"]) == ["ETERNAL", "LEFT", "WAITING"]
    assert backfill.held_model_symbols(None, ["INLIST"]) == [] == backfill.held_model_symbols(tmp_path / "none", ["X"])
    (tmp_path / led.FILE).write_text("{broken\n", encoding="utf-8")
    assert backfill.held_model_symbols(tmp_path, ["INLIST"]) == []          # a broken ledger never stops the price job
    assert "::warning::" in capsys.readouterr().out


def test_price_job_run_command_takes_the_ledger(tmp_path, monkeypatch):
    _ledger(tmp_path / "pl")
    uni = tmp_path / "u.csv"
    uni.write_text("symbol,company_name\nINLIST,In List Ltd\n", encoding="utf-8")
    seen = {}
    monkeypatch.setattr(backfill, "NseMcpClient", lambda: None)
    monkeypatch.setattr(backfill, "run", lambda st, symbols, f, **kw: seen.update(symbols=symbols) or 0)
    base = ["run", "--store", str(tmp_path / "s"), "--universe", str(uni)]
    assert backfill.main(base + ["--ledger", str(tmp_path / "pl")]) == 0
    assert seen["symbols"] == ["INLIST", "ETERNAL", "LEFT", "WAITING"]
    assert backfill.main(base) == 0 and seen["symbols"] == ["INLIST"]
