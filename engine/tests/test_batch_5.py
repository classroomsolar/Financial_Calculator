"""Batch 5 (points 5 and 8; D217, D220, D240, D256; G387, G390): the daily check for all companies - one switch, two price stores, the
trading limit, the list made new every night, and the gates that ask for both stores. All prices SYNTHETIC unless a test says "real"."""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import run_daily
import scoring
from decision import pipeline, prices
from decision_helpers import MODEL, env, run
from ops import nodeploy, schedule_guard, store_verify
from test_universe_store import F, SyntheticMcp
from universe import all_companies as ac
from universe import backfill, companies, constituents, store

REPO = Path(__file__).resolve().parents[2]
WF = {n: (REPO / ".github" / "workflows" / f"{n}.yml").read_text(encoding="utf-8") for n in ("market_data", "daily_run", "open_check", "ci")}
NIGHT = REPO / ".github" / "scripts" / "all_companies_night.sh"
quiet = lambda *_: None  # noqa: E731


# ---------------------------------------------------------------- the switch
def test_the_live_engine_still_follows_the_500_and_one_word_changes_it(tmp_path):
    assert companies.active() == "nifty500" == MODEL["companies"]["active"]                  # Batch 9 turns it, together with this line
    five = companies.choice(MODEL)
    assert (five["universe_csv"].name, five["more_stores"], five["min_value_rs"], five["status"], five["text"]) == \
        ("nifty500.csv", [], None, None, MODEL["universe"])
    every = companies.choice({**MODEL, "companies": {**MODEL["companies"], "active": "all"}}, second_store=tmp_path)
    assert every["min_value_rs"] == 5e7 and every["more_stores"] == [tmp_path] and every["universe_csv"] == ac.OUT
    assert every == companies.choice(MODEL, "all", tmp_path)
    for bad in ({"companies": {"active": "al"}}, {"companies": {"active": "ALL"}}):
        with pytest.raises(ValueError, match="expected one of"):
            companies.active(bad)


def _night_list(folder, asof, change=None):
    rows = ac.read_rows()
    if change:
        change(rows)
    folder.mkdir(exist_ok=True)
    with open(folder / "all_companies.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=ac.COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    man = {**json.loads(ac.MANIFEST.read_text(encoding="utf-8")), "asof": asof, "companies": len(rows),
           "sha256": constituents.sha256((folder / "all_companies.csv").read_bytes())}
    (folder / "all_companies_manifest.json").write_text(json.dumps(man), encoding="utf-8")
    return man


def test_the_list_of_the_night_counts_only_when_it_is_whole_and_newer(tmp_path):
    f = tmp_path / "s"
    _night_list(f, "2026-12-30", lambda rows: rows.pop())
    day = dt.date(2026, 12, 31)
    c = companies.choice(MODEL, "all", f, day)
    assert c["universe_csv"] == f / "all_companies.csv" and c["status"]["status"] == "ok" and c["status"]["companies"] == len(ac.read_rows()) - 1
    late = companies.choice(MODEL, "all", f, dt.date(2027, 1, 20))                             # still used, and said to be old
    assert late["universe_csv"] == f / "all_companies.csv" and "not made new for more than 10 days" in late["status"]["error"]
    _night_list(f, "2026-12-01")
    old = companies.choice(MODEL, "all", f, day)
    assert old["universe_csv"] == ac.OUT and old["status"]["status"] == "stale" and "older than the committed one" in old["status"]["error"]
    _night_list(f, "2026-12-30")
    with open(f / "all_companies.csv", "a", encoding="utf-8") as fh:
        fh.write("X")
    assert companies.choice(MODEL, "all", f, day)["universe_csv"] == ac.OUT                    # not the file its manifest speaks of
    assert companies.choice(MODEL, "all", tmp_path / "nowhere", day)["universe_csv"] == ac.OUT


# ---------------------------------------------------------------- two price stores
def _bars(last, close=10.0, n=30):
    d, out = dt.date.fromisoformat(last), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append({"date": d.isoformat(), "series": "EQ", "open": close, "high": close, "low": close, "close": close, "prev_close": close,
                        "volume": 1, "traded_value": 1e8})
        d -= dt.timedelta(days=1)
    return out[::-1]


def _store(root, last_by_symbol, **man):
    syms = {}
    for s, (last, close) in last_by_symbol.items():
        b = _bars(last, close)
        store.write_gz(store.raw_path(root, s), store.to_csv_bytes(b, store.RAW_COLUMNS))
        store.write_gz(store.adj_path(root, s), store.to_csv_bytes(b, store.RAW_COLUMNS))
        syms[s] = {"status": "ok", "first_date": b[0]["date"], "last_date": last, "flags": []}
    store.save_json(root / "manifest.json", {"symbols": syms, **man})
    return root


def test_both_stores_are_read_and_the_first_one_gives_the_day(tmp_path):
    a = _store(tmp_path / "a", {"BIG": ("2026-12-29", 5.0), "BIG2": ("2026-12-29", 5.0), "MOVED": ("2026-12-10", 7.0)},
               target_session="2026-12-29", pending=["BIG"], universe={"status": "ok"})
    b = _store(tmp_path / "b", {**{f"S{i}": ("2026-12-30", 9.0) for i in range(6)}, "MOVED": ("2026-12-30", 8.0), "BIG": ("2026-12-28", 6.0)},
               target_session="2026-12-30", pending=["S1"], no_bar_for_target=["S2"])
    ps = prices.PriceStore(a, more=[b])
    assert ps.adj("BIG")[-1]["close"] == 5.0 and ps.adj("S1")[-1]["close"] == 9.0
    assert ps.adj("MOVED")[-1]["close"] == 8.0 and ps.entry("MOVED")["last_date"] == "2026-12-30"          # where its price is newer
    assert ps.root == a and ps.target_session() == "2026-12-29" and ps.manifest["pending"] == ["BIG", "S1"] and ps.manifest["no_bar_for_target"] == ["S2"]
    assert ps.calendar(["BIG", "BIG2", "MOVED"] + [f"S{i}" for i in range(6)])[-1] == "2026-12-29"          # six stocks of the second store do not make the day
    assert prices.PriceStore(a).manifest["symbols"].keys() == {"BIG", "BIG2", "MOVED"}                      # the 500 alone: as before
    gone = prices.PriceStore(a, more=[tmp_path / "none"])
    assert list(gone.bad_stores) == ["none"] and str(tmp_path) not in gone.bad_stores["none"] and gone.adj("BIG")
    with pytest.raises(prices.StoreError):
        prices.PriceStore(tmp_path / "none", more=[b])


# ---------------------------------------------------------------- the daily run
def _split_env(tmp_path, outside_share=3):
    """The made-up market of the engine's tests, cut in two: every third company goes into a second store and is not one of the 500."""
    e = env(tmp_path)
    first, second = Path(e["store"]), tmp_path / "second"
    rows = list(csv.DictReader(open(e["universe"], encoding="utf-8")))
    man = json.loads((first / "manifest.json").read_text())
    out = [r["symbol"] for i, r in enumerate(rows) if i % outside_share == 1]
    moved = {}
    for s in out:
        moved[s] = man["symbols"].pop(s, None)
        for path in (store.raw_path, store.adj_path):
            if path(first, s).exists():
                path(second, s).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(path(first, s), path(second, s))
    store.save_json(first / "manifest.json", man)
    store.save_json(second / "manifest.json", {**man, "symbols": {k: v for k, v in moved.items() if v}})
    listing = tmp_path / "all.csv"
    with open(listing, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=[*rows[0], "in_nifty500"], lineterminator="\n")
        w.writeheader()
        w.writerows({**r, "in_nifty500": "no" if r["symbol"] in out else "yes"} for r in rows)
    return {**e, "universe": listing}, second, set(out)


def _all(second, limit, **status):
    st = {"status": "ok", "error": None, "asof": "2026-12-04", "companies": 1, "not_known_yet": [], "not_known_yet_count": 0,
          "without_industry": 0, "left_tonight": [], "rename_to_review": [], **status}
    return {"name": "all", "more_stores": [second], "min_value_rs": limit, "text": "every company", "status": st}


def test_all_companies_are_ranked_together_with_the_limit_in_rupees(tmp_path):
    e, second, out = _split_env(tmp_path)
    values = {s: r["avg_daily_traded_value_rs"] for s, r in
              prices.liquidity_screen(prices.PriceStore(e["store"], more=[second]), [r["symbol"] for r in prices.load_universe(e["universe"])],
                                      "2026-12-04")["by_symbol"].items() if r["avg_daily_traded_value_rs"]}
    limit = sorted(values.values())[len(values) // 4]
    doc = run(e, companies=_all(second, limit, rename_to_review=[{"old": "OLDCO", "new": "NEWCO", "first_new_session": "2026-12-04"}]))["doc"]
    rows = {w["symbol"]: w for w in doc["watchlist"]}
    assert len(rows) == len(prices.load_universe(e["universe"]))
    ranked = {s for s, w in rows.items() if w["rank"] is not None}
    assert ranked & out and ranked - out and all(values[s] >= limit for s in ranked)
    thin = {s for s, w in rows.items() if w["reasons"] == ["BELOW_TRADING_LIMIT"]}
    assert thin == {s for s, v in values.items() if v < limit} and all(rows[s]["decision"] == "AVOID" and rows[s]["rank"] is None for s in thin)
    assert not any("LIQUIDITY_BOTTOM_10PCT" in w["reasons"] for w in rows.values())
    st = doc["pipeline_status"]["sources"]["company_list"]
    young = {s for s, w in rows.items() if "price_history_sessions" in w["missing"]}
    assert (st["ranked"], st["below_trading_limit"], st["waiting_for_history"], st["sessions_needed"]) == (len(ranked), len(thin), len(young), 253)
    note = next(n for n in doc["freshness"]["notes"] if n["code"] == "RENAME_TO_REVIEW")
    assert "OLDCO is now NEWCO" in note["text"] and doc["model"]["universe"] == "every company"
    import validate_latest_json
    doc.pop("price_history")
    assert not [x for x in validate_latest_json.validate(doc, require_version="2.1") if "price_history" not in x]


def test_a_stock_outside_the_500_can_be_a_buy(tmp_path):
    e, second, out = _split_env(tmp_path)
    doc = run(e, companies=_all(second, 1.0))["doc"]
    top = {w["symbol"] for w in doc["watchlist"] if w["decision"] == "BUY"}
    assert top & out and top - out                                                             # D220: one rule for every company
    listed = {r["symbol"] for r in doc["todays_list"]["buy"] + doc["todays_list"]["watch"]}
    assert top & out <= listed
    import validate_latest_json                                                                    # a Buy below the trading limit is refused
    buy = doc["todays_list"]["buy"][0]["symbol"]
    next(w for w in doc["watchlist"] if w["symbol"] == buy)["reasons"].append("BELOW_TRADING_LIMIT")
    assert any(buy in x and "BELOW_TRADING_LIMIT" in x for x in validate_latest_json.validate(doc, require_version="2.1"))


def test_a_second_store_that_stayed_behind_stops_new_buys_and_no_sell_rule(tmp_path):
    e, second, out = _split_env(tmp_path)
    for s in out:                                                                               # the night of the others did not run
        for path in (store.raw_path, store.adj_path):
            bars = store.read_bars(path(second, s))
            if bars:
                cols = store.RAW_COLUMNS if path is store.raw_path else list(bars[0])
                store.write_gz(path(second, s), store.to_csv_bytes([b for b in bars if b["date"] < "2026-12-04"], cols))
    doc = run(e, companies=_all(second, 1.0))["doc"]
    assert doc["data_asof"] == "2026-12-04" and "STORE_INCOMPLETE" in doc["freshness"]["no_new_buys_reasons"]
    assert not doc["todays_list"]["buy"] and not [a for a in doc["actions"] if a["action"] == "BUY"]
    rows = {w["symbol"]: w for w in doc["watchlist"]}
    assert all(rows[s]["reasons"] != ["STALE_PRICES"] for s in set(rows) - out) and any(rows[s]["reasons"] == ["STALE_PRICES"] for s in out)
    lost = run(e, companies=_all(tmp_path / "none", 1.0))["doc"]                                # not readable at all: the same
    assert "STORE_INCOMPLETE" in lost["freshness"]["no_new_buys_reasons"]
    assert "second price store not readable" in lost["pipeline_status"]["sources"]["market_data_store"]["error"]


def test_the_algo_part_and_the_average_of_a_sector_stay_on_the_500(tmp_path, monkeypatch):
    e, second, out = _split_env(tmp_path)
    seen = {}
    real = pipeline._algo_section
    monkeypatch.setattr(pipeline, "_algo_section", lambda **kw: seen.update(kw) or real(**kw))
    from decision import sector_trend
    built = sector_trend.build
    monkeypatch.setattr(sector_trend, "build", lambda idx, members, bars, *a, **kw: seen.update(bars=set(bars), members=members) or built(idx, members, bars, *a, **kw))
    run(e, companies=_all(second, 1.0))
    assert set(seen["universe"]) and not set(seen["universe"]) & out and not {r["symbol"] for r in seen["scored"]} & out      # D256 (3)
    low = {s for s, r in prices.liquidity_screen(prices.PriceStore(e["store"]), seen["universe"], "2026-12-04")["by_symbol"].items() if r["status"] != "KEEP"}
    assert low and not {r["symbol"] for r in seen["scored"]} & low                               # their own screen, as with the 500 alone
    averaged = {sec: set(syms) & seen["bars"] for sec, syms in seen["members"].items() if set(syms) & seen["bars"]}
    assert averaged and any(set(syms) & out for syms in seen["members"].values())
    for sec, used in averaged.items():                                                           # D256 (4)
        if len(set(seen["members"][sec]) - out) >= sector_trend.SETTINGS["proxy_min_members"]:
            assert used == set(seen["members"][sec]) - out, sec


def test_a_bank_outside_the_500_still_follows_its_own_bank_index(tmp_path):
    five = {f"F{i}": 10.0 for i in range(3)}
    root = _store(tmp_path, {s: ("2026-12-29", c) for s, c in {**five, "SMALLBANK": 10.0}.items()})
    listing = tmp_path / "l.csv"
    listing.write_text("symbol,industry,basic_industry,financial_type\nSMALLBANK,Banks,Private Sector Bank,bank\n")
    store.write_gz(store.index_path(root, "Nifty Private Bank"), store.to_csv_bytes(_bars("2026-12-29", n=120), store.RAW_COLUMNS))
    meta = {s: {"sector": "Financial Services"} for s in [*five, "SMALLBANK"]}
    status = {}
    got = pipeline._sector_trends(prices.PriceStore(root), meta, "2026-12-29", status, universe_csv=listing, average_of=(set(five), set(five)))
    assert status["sector_trend"]["banks"] == 1 and "SMALLBANK" in got["symbol_group"] and got["sectors"]["Financial Services"]["members"] == 3


def test_leaving_the_500_is_no_reason_any_more(tmp_path):
    e, second, _ = _split_env(tmp_path)
    man = json.loads((Path(e["store"]) / "manifest.json").read_text())
    top = [w["symbol"] for w in run(e, companies=_all(second, 1.0))["doc"]["watchlist"] if w["decision"] == "BUY"][0]
    man["universe"] = {"status": "changed", "removed": [top], "removed_count": 1, "checked_at_ist": "2026-12-04T19:00:00+05:30"}
    store.save_json(Path(e["store"]) / "manifest.json", man)
    for who, word in ((_all(second, 1.0), False), (None, True)):
        rows = {w["symbol"]: w for w in run(e, companies=who)["doc"]["watchlist"]}
        if top in rows and rows[top]["rank"] is not None:
            assert ("UNIVERSE_REMOVED_PENDING_REVIEW" in rows[top]["flags"]) is word


def test_the_run_takes_list_and_stores_from_the_switch(tmp_path, monkeypatch):
    got = {}

    def stop(**kw):
        got.update(kw)
        raise prices.StoreError("stop here")
    monkeypatch.setattr(pipeline, "run", stop)
    assert run_daily.main(["--companies", "all", "--store-all", str(tmp_path), "--out", str(tmp_path / "x.json"), "--now", "2026-12-31T08:40:00+05:30"]) == 3
    assert got["universe_csv"] == ac.OUT and got["companies"]["more_stores"] == [tmp_path] and got["companies"]["min_value_rs"] == 5e7
    assert run_daily.main(["--out", str(tmp_path / "x.json")]) == 3
    assert got["universe_csv"].name == "nifty500.csv" and got["companies"]["name"] == "nifty500"


# ---------------------------------------------------------------- the night: new symbols, SME shares, the list
def test_a_first_quote_is_asked_once_and_a_failure_again():
    asked = []

    def history(s):
        asked.append(s)
        if s == "DOWN":
            raise RuntimeError("no answer")
        return [] if s == "EMPTY" else [{"date": "2026-12-31", "prevClose": 9.0}, {"date": "2026-12-30", "prevClose": 336.6}]
    known = {"OLD": {"date": "2026-12-01", "prev_close": 5.0}, "LISTED": {"date": "2026-11-01", "prev_close": 1.0}}
    got = companies.first_quotes(["OLD", "NEW", "DOWN", "EMPTY"], known, history, log=quiet)
    assert got == {"OLD": known["OLD"], "NEW": {"date": "2026-12-30", "prev_close": 336.6}} and asked == ["NEW", "DOWN", "EMPTY"]


def _sme_call(n=30, **bad):
    def call(tool, a):
        assert tool == "cm_get_sme_stocks"
        c = a["symbolFilter"]
        if c == "Q":
            return {"segment": "SME", "returned": 0}                                             # no share with this letter
        return {"segment": "SME", "updatedAt": "t", "stocks": [{"symbol": f"{c}{i}", "series": "SM"} for i in range(n)], **bad}
    return call


def test_the_sme_list_is_whole_or_not_used(tmp_path, capsys):
    got = companies.sme_shares(_sme_call())
    assert len(got["stocks"]) == 35 * 30 and got["stocks"]["A1"] == "SM" and got["read_at"] == "t"
    for bad in (_sme_call(n=500), _sme_call(n=2), _sme_call(segment="EQUITY"), _sme_call(stocks=None)):
        with pytest.raises(ValueError):
            companies.sme_shares(bad)
    assert companies.main(["sme", "--out", str(tmp_path / "s.json")], call=_sme_call(n=2)) == 1 and not (tmp_path / "s.json").exists()


def test_the_symbol_change_of_30_december_is_real_and_reviewed():
    """Real: NSE circular CML/78160. The night check named it from TCIEXP's last close and TCIEXG's first previous close, both 336.60."""
    from universe import renames
    pair = renames.candidates({"TCIEXP": ("2026-12-29", 336.6)}, {"TCIEXG": ("2026-12-30", 336.6), "KBUILD": ("2026-12-30", 136.0)})
    row = renames.load()["accepted"]["TCIEXG"]
    assert len(pair) == 1 and {k: row[k] for k in pair[0]} == pair[0]


def test_the_industry_of_a_new_company_comes_from_tonights_total_market_list(tmp_path):
    rows, where = ac.total_market_rows()
    assert where.startswith("lists_") and len(rows) > 700
    f = tmp_path / "ind_niftytotalmarket_list.csv"
    f.write_bytes(ac.TOTAL_MARKET.read_bytes().rstrip() + b"\nNewcomer Ltd.,Textiles,NEWCOMER,EQ,INE000Z01019\n")
    fresh, where = ac.total_market_rows(f)
    assert where.endswith("of tonight") and fresh[-1]["symbol"] == "NEWCOMER"
    built, rep = ac.build([{"symbol": "NEWCOMER", "name": "", "series": "EQ"}, {"symbol": "NOBODY", "name": "", "series": "EQ"}], asof="2027-01-04",
                          **{**ac.committed_inputs(), "nifty500": [], "total_market": fresh})
    assert [(r["symbol"], r["sector"], r["is_financial"]) for r in built] == [("NEWCOMER", "Textiles", "no")] and rep["left_out"]["waiting"] == ["NOBODY"]
    f.write_text("<html>blocked</html>")
    assert ac.total_market_rows(f)[1].startswith("lists_") and ac.total_market_rows(tmp_path / "none")[1].startswith("lists_")


SHIM = '''"""python with a made-up NSE for the test of the night script."""
import json, runpy, sys
sys.path[:0] = [{engine!r}, {tests!r}]
from test_universe_store import SyntheticMcp
from sources import nse_mcp
mcp = SyntheticMcp()
class Fake:
    def __init__(self, *a, **k): pass
    def call(self, tool, a):
        if tool == "cm_get_sme_stocks":
            return {{"segment": "SME", "updatedAt": "t", "stocks": [{{"symbol": a["symbolFilter"] + "SME%d" % i, "series": "SM"}} for i in range(20)]}}
        return mcp.call(tool, a)
    def series_rows(self, s, months, end):
        return self.call("get_stock_history", {{"symbol": s, "months": months, "endDate": end}})["data"]
nse_mcp.NseMcpClient = Fake
from universe import backfill
backfill.CALL_PAUSE_S = 0
backfill.Fetcher.__init__.__defaults__ = (0,) + backfill.Fetcher.__init__.__defaults__[1:]
sys.argv = sys.argv[1:]
if sys.argv[0] == "-c":
    code = sys.argv[1]; sys.argv = ["-c"] + sys.argv[2:]; exec(code)
else:
    if {down!r} and sys.argv[1] == "run":
        sys.exit(3)
    try:
        runpy.run_path(sys.argv[0], run_name="__main__")
    except SystemExit as e:
        if e.code: raise
    if sys.argv[1] == "outside":                          # three companies are enough here
        lines = open(sys.argv[-1]).read().splitlines(); open(sys.argv[-1], "w").write("\\n".join(lines[:4]) + "\\n")
'''


def _night(tmp_path, down=False):
    remote, work = tmp_path / "r.git", tmp_path / f"w{down}"
    work.mkdir()
    shim = work / "shim.py"
    shim.write_text(SHIM.format(engine=str(REPO / "engine"), tests=str(REPO / "engine" / "tests"), down=down), encoding="utf-8")
    py = work / "py"
    py.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{shim}" "$@"\n')
    py.chmod(0o755)
    first = tmp_path / "first"
    if not first.exists():
        backfill.run(first, ["BIGCO"], F(SyntheticMcp()), log=quiet)
        listed = [r for r in ac.read_rows() if r["series"] in ac.SERIES]
        (first / "nse_equity_symbols.csv").write_text("symbol,name,series\n" + "".join(f"{r['symbol']},,{r['series']}\n" for r in listed) + "NEWCO,,EQ\n")
        (first / "nse_equity_symbols.json").write_text(json.dumps({"last_ok_at_ist": "2026-12-30T19:11:04+05:30"}))
    r = subprocess.run(["bash", str(NIGHT), str(first), str(tmp_path / "lists")], cwd=work, capture_output=True, text=True,
                       env={**os.environ, "PYTHON": str(py), "STORE_REMOTE": str(remote), "STORE_SLEEP_S": "0", "BRANCH_SLEEP_S": "0", "BRANCH_TRIES": "1",
                            "CHECKS": "3", "GITHUB_RUN_ID": "77", "GITHUB_RUN_ATTEMPT": "1"})
    return r, remote


def test_the_night_script_from_start_to_push(tmp_path):
    r, remote = _night(tmp_path)
    assert r.returncode == 1 and "cannot be read" in r.stdout + r.stderr                            # no such remote: nothing is made up
    shutil.rmtree(tmp_path / "wFalse")
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    seed = tmp_path / "seed"
    subprocess.run(["git", "init", "-q", str(seed)], check=True)
    store.save_json(seed / "manifest.json", backfill.new_manifest())
    git = ["git", "-C", str(seed), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "market data VERIFIED-OK run 1"], check=True)
    subprocess.run([*git, "push", "-q", str(remote), "HEAD:refs/heads/market-data-all"], check=True)

    def head(what):
        return subprocess.run(["git", "-C", str(remote), *what], capture_output=True, text=True).stdout.strip()
    r, _ = _night(tmp_path, down=True)                                                                  # NSE does not answer: the old store stays
    assert r.returncode == 1 and head(["log", "-1", "--format=%s", "market-data-all"]) == "market data VERIFIED-OK run 1"
    r, _ = _night(tmp_path)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    subject = head(["log", "-1", "--format=%s", "market-data-all"])
    assert subject == "market data VERIFIED-OK run 77" and store_verify.verify_subjects([subject])["status"] == "VERIFIED"
    assert head(["rev-list", "--count", "market-data-all"]) == "1" and head(["for-each-ref", "--format=%(refname)"]) == "refs/heads/market-data-all"
    show = lambda f: head(["show", f"market-data-all:{f}"])  # noqa: E731
    assert show(nodeploy.VERCEL_PATH) == nodeploy.VERCEL_TEXT.strip()
    man = json.loads(show("all_companies_manifest.json"))
    assert man["asof"] == "2026-12-30" and man["left_out"]["waiting"] == ["NEWCO"] and man["sme_check"]["nse_sme_shares"] == 720
    assert list(json.loads(show("first_quotes.json"))) == ["NEWCO"]
    assert sum(e["status"] == "ok" for e in json.loads(show("manifest.json"))["symbols"].values()) == 3
    assert len(show("coverage.csv").splitlines()) == man["companies"] - 500 + 1 and "run 77: VERIFIED-OK" in show("verify.txt")


# ---------------------------------------------------------------- the gates
def _man(target, **kw):
    return {"target_session": target, "pending": [], "no_bar_for_target": [], "no_bar_limit": 5, **kw}


def test_the_evening_slot_is_done_only_when_both_stores_hold_the_day():
    now = dt.datetime(2026, 12, 30, 22, 5, tzinfo=schedule_guard.IST)
    ok = "market data VERIFIED-OK run 5"

    def gate(**kw):
        return schedule_guard.market_data_gate("workflow_dispatch", "", _man("2026-12-30"), ok, now, trigger="timer", **kw)
    assert gate()["run"] is False                                                                    # the 500 alone, as today
    assert gate(second=(_man("2026-12-30"), ok))["run"] is False
    for second in ((_man("2026-12-29"), ok), (_man("2026-12-30"), "market data VERIFY-FAILED exit 4 run 5"), (None, ""), (_man("2026-12-30", pending=["X"]), ok)):
        got = gate(second=second)
        assert got["run"] is True and "outside the Nifty 500" in got["reason"]


def _repo(path, subject):
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", subject], check=True)
    return path


def test_a_second_store_that_failed_its_check_gives_no_new_buys(tmp_path):
    good, bad = _repo(tmp_path / "g", "market data VERIFIED-OK run 5"), _repo(tmp_path / "b", "market data VERIFY-FAILED exit 4 run 6")
    assert store_verify.decide(good)["state"] == store_verify.decide(good, also=good)["state"] == "VERIFIED"
    d = store_verify.decide(good, also=bad)
    assert d["state"] == "NOT_VERIFIED" and "outside the Nifty 500" in d["reason"]
    v = store_verify.engine_view(d)
    assert v["no_new_buys"] is True and "VERIFY-FAILED" in v["note"]["text"]
    assert store_verify.decide(good, also=tmp_path / "none")["state"] == "NOT_VERIFIED"
    assert store_verify.main(["decide", "--head", str(good), "--also", str(bad), "--out", str(tmp_path / "o.json")]) == 0
    assert store_verify.load_check(tmp_path / "o.json")["state"] == "NOT_VERIFIED"


def test_the_workflows_ask_the_switch_and_write_only_their_own_branch():
    jobs = yaml.safe_load(WF["market_data"])["jobs"]
    night = jobs["all-companies"]
    assert "needs.gate.outputs.companies == 'all'" in night["if"] and "refs/heads/main" in night["if"] and "pull_request" in night["if"]
    assert night["continue-on-error"] is True and night["needs"] == ["gate", "data"] and "all-companies" in jobs["weekly-followup"]["needs"]
    for name in ("daily_run", "open_check", "ci", "market_data"):
        assert "engine/universe/companies.py active" in WF[name] and "market-data-all" in WF[name], name
    text = NIGHT.read_text(encoding="utf-8")
    assert "BRANCH=market-data-all\n" in text and text.count("git push") == 1 and "market-data-all" in nodeploy.NO_DEPLOY_BRANCHES


def test_the_trial_writes_nothing_that_is_live():
    text = (REPO / ".github" / "workflows" / "all_companies_trial.yml").read_text(encoding="utf-8")
    wf = yaml.safe_load(text)
    on = wf.get("on") or wf.get(True)
    assert set(on) == {"workflow_dispatch"} and not (REPO / ".github" / "all_companies_trial.txt").exists()      # by hand, from main (D262)
    q = on["workflow_dispatch"]["inputs"]["quality"]
    assert q["options"] == ["own_score", "nse_quality_lists"] and q["default"] == "own_score"
    steps = wf["jobs"]["trial"]["steps"]
    assert '[ "$GITHUB_REF" = refs/heads/main ]' in steps[0]["run"] and "companies.py active)\" = nifty500 ]" in text
    assert '--companies all --quality "$QUALITY" --mode $m' in text and wf["jobs"]["trial"]["env"]["QUALITY"] == "${{ inputs.quality }}"
    assert "--persist" not in text and "git push" not in text and "daily_run.yml" not in text and "--out /tmp/" in text


# ---------------------------------------------------------------- a company that came from the SME platform (Batch 4)
class FromSme(SyntheticMcp):
    """X traded on the SME platform (series SM) until `until`, then on the main market."""
    until = dt.date(2025, 6, 30)

    def call(self, tool, a):
        out = super().call(tool, a)
        if tool == "get_stock_history" and a["symbol"] == "X":
            for r in out.get("data") or []:
                if r["date"] <= self.until.isoformat():
                    r["series"] = "SM"
        return out


def test_the_sme_time_of_a_company_does_not_count_and_is_not_asked_again(tmp_path):
    plain, sme = F(SyntheticMcp()), F(FromSme())
    backfill.run(tmp_path / "a", ["X"], plain, log=quiet)
    backfill.run(tmp_path / "b", ["X"], sme, log=quiet)
    e = store.load_json(tmp_path / "b" / "manifest.json", {})["symbols"]["X"]
    bars = store.read_bars(store.raw_path(tmp_path / "b", "X"))
    assert e["status"] == "ok" and bars[0]["date"] > "2025-06-30" and {b["series"] for b in bars} == {"EQ"}
    assert e["sme_sessions"]["last"] <= "2025-06-30" and e["sme_sessions"]["rows"] > 200
    assert sme.calls == plain.calls                                    # not one repair call
    assert e["series_unresolved_dates"] == [] and not [f for f in e["flags"] if "COLLISION" in f]


# ---------------------------------------------------------------- a long pause (D257), found with the prices of 30 Dec 2026
@pytest.mark.parametrize("pause, back, closes", [
    (0, 100, 330), (20, 100, 310), (21, 100, 100), (60, 100, 100),      # more than 20 sessions running without a trade: the history begins again
    (60, 252, 252), (60, 253, 270)])                                   # a pause before the 253 bars that are used changes nothing
def test_after_a_long_pause_the_price_history_begins_again(tmp_path, pause, back, closes):
    """NSE's own previous close proves that nothing was traded (no lost bar, S4), so only this rule sees the pause."""
    e = env(tmp_path)
    ps = prices.PriceStore(e["store"])
    cal = ps.calendar([u["symbol"] for u in prices.load_universe(e["universe"])])
    asof = cal[-1]
    gone = set(cal[len(cal) - back - pause:len(cal) - back])
    raw, adj = ([dict(b) for b in f("SYN050") if b["date"] not in gone] for f in (ps.raw, ps.adj))
    for a, b in zip(raw, raw[1:]):
        b["prev_close"] = a["close"]
    ps.raw, ps.adj = (lambda s: raw), (lambda s: adj)
    p = prices.symbol_prices(ps, "SYN050", asof, cal, MODEL)
    assert p["ok"] and p["gaps"] == 0 and len(p["closes"]) == closes and p["closes"] == [b["close"] for b in adj][-closes:]
    feats, missing = scoring.price_features(p["closes"])
    assert (missing == ["price_history_sessions"] and feats["sessions"] == closes) if closes < 253 else (missing == [])
    assert p["last_close"] == adj[-1]["close"]                         # a held share keeps its close and its stop-loss


def test_the_limit_of_a_pause_stands_in_model_json():
    assert MODEL["max_pause_sessions"] == 20 and "D257" in MODEL["max_pause_sessions_note"]
