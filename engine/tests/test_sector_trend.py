"""DH-3 (plan item 6; gap G166, Jay's addition S16, register D85): sector trend - the NSE sectoral price indices in the
store, the industry -> index map, and the "sector against" tag on a BUY whose sector is FALLING. Display only: the tag
never blocks, sizes or reorders a BUY (the quantity effect comes only through S17's grade, DH-4). SYNTHETIC numbers
only, except the recorded NSE MCP replies named in each test.
"""
from __future__ import annotations

import copy
import csv
import datetime as dt
import json
from pathlib import Path

import pytest

import decision_helpers as H
import validate_latest_json as V
from decision import sector_trend as st
from decision import todays_list as tl
from universe import backfill, store

ENGINE = H.ENGINE
MAP_FILE = ENGINE / "config" / "sector_index_map.json"
ASOF = "2026-12-04"

FALLING = [120.0] * 20 + [100.0] * 49 + [90.0]   # avg now (49x100+90)/50 = 99.8; 20 sessions earlier (20x120+30x100)/50 = 108
UP = [80.0] * 20 + [100.0] * 49 + [110.0]        # avg now 100.2; 20 sessions earlier 92
DIP_IN_RISING = [80.0] * 20 + [100.0] * 49 + [90.0]   # close below a RISING average -> FLAT, never "against"


def days(n, end=ASOF):
    out, d = [], dt.date.fromisoformat(end)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= dt.timedelta(days=1)
    return out[::-1]


def bars(closes, end=ASOF):
    return [{"date": d, "open": None, "high": None, "low": None, "close": c} for d, c in zip(days(len(closes), end), closes)]


# ---------------------------------------------------------------- the spec's three tests (G166)
def test_falling_known_answer():
    assert st.sector_trend(FALLING) == "FALLING"
    d = st.trend_detail(FALLING)
    assert d["close"] == 90.0 and d["average"] == 99.8 and d["average_prev"] == 108.0 and d["sessions"] == 70
    assert st.sector_trend(UP) == "UP"
    assert st.sector_trend(DIP_IN_RISING) == "FLAT"
    assert st.sector_trend([100.0] * 70) == "FLAT"
    # the settings are the registered ones (D85: registered before any use, never tuned)
    assert st.SETTINGS["ma"] == 50 and st.SETTINGS["slope_sessions"] == 20


def test_short_history_never_guessed():
    assert st.sector_trend(FALLING[1:]) == "SHORT_HISTORY"             # 69 closes: 50 + 20 needed
    assert st.sector_trend([]) == "SHORT_HISTORY"
    m = {"map": {"Automobile and Auto Components": {"index": "Nifty Auto", "basis": "x"}}}
    # an index series that stops before the data date (a failed evening fetch keeps yesterday's bars) is no data
    stale = bars(FALLING, end="2026-12-03")
    t = st.build({"Nifty Auto": stale}, {"Automobile and Auto Components": []}, {}, ASOF, m)
    v = t["sectors"]["Automobile and Auto Components"]
    assert v["state"] == "NO_DATA" and "2026-12-03" in v["reason"] and v["close"] is None
    short = st.build({"Nifty Auto": bars(FALLING[5:])}, {"Automobile and Auto Components": []}, {}, ASOF, m)
    s = short["sectors"]["Automobile and Auto Components"]
    assert s["state"] == "SHORT_HISTORY" and "65" in s["reason"] and s["average"] is None
    none = st.build({}, {"Automobile and Auto Components": []}, {}, ASOF, m)
    assert none["sectors"]["Automobile and Auto Components"]["state"] == "NO_DATA"
    # no tag on any of them
    for tr in (t, short, none):
        assert st.row_view("Automobile and Auto Components", tr)["tag"] is None


def test_unmapped_industry_uses_labelled_proxy():
    m = {"map": {"Textiles": {"index": None, "basis": "no NSE sectoral index for this industry"}}}
    members = {f"T{i}": bars([120.0] * 20 + [100.0] * 49 + [90.0]) for i in range(3)}
    t = st.build({}, {"Textiles": list(members), "Brand New Industry": list(members)}, members, ASOF, m)
    v = t["sectors"]["Textiles"]
    assert v["kind"] == "PROXY" and v["index"] is None and "PROXY" in v["source"] and v["members"] == 3
    assert v["state"] == "FALLING"                    # every member falls the same way: the average does too
    assert v["date"] == ASOF and v["close"] < v["average"] < v["average_prev"]
    # an industry missing from the map is a PROXY too, and says so
    u = t["sectors"]["Brand New Industry"]
    assert u["kind"] == "PROXY" and "not in engine/config/sector_index_map.json" in u["basis"]
    # fewer members than the registered minimum -> no data, never a two-stock "sector"
    few = st.build({}, {"Textiles": ["T0", "T1"]}, members, ASOF, m)
    assert few["sectors"]["Textiles"]["state"] == "NO_DATA" and "2 member" in few["sectors"]["Textiles"]["reason"]


def test_proxy_average_return_known_answer():
    # audit 02-2: three members, two sessions: returns +10%, 0%, -50% -> average -13.333% (before: median 0% -> 100)
    a = [{"date": "2026-12-03", "close": 100.0}, {"date": "2026-12-04", "close": 110.0}]
    b = [{"date": "2026-12-03", "close": 50.0}, {"date": "2026-12-04", "close": 50.0}]
    c = [{"date": "2026-12-03", "close": 10.0}, {"date": "2026-12-04", "close": 5.0}]
    lv = st.proxy_levels({"A": a, "B": b, "C": c}, ASOF, min_members=3)
    assert lv == [("2026-12-03", 100.0), ("2026-12-04", 86.666667)]


def test_proxy_has_no_drift():
    """Audit 02-2: each day one member jumps 6% and the other four slip 1%; each member's own price rises over any 5 days
    (1.06 x 0.99^4 = 1.018), so the sector line must rise too. The chained median fell 1% a day for ever."""
    dd = days(300)
    series = {}
    for k in range(5):
        p, rows = 100.0, []
        for i, d in enumerate(dd):
            p *= 1.06 if i % 5 == k else 0.99
            rows.append({"date": d, "close": p})
        series[f"S{k}"] = rows
    assert all(r[-1]["close"] > 250 for r in series.values())
    lv = st.proxy_levels(series, dd[-1])
    assert lv[-1][1] > 100 and st.sector_trend([v for _, v in lv]) == "UP"


def test_proxy_step_uses_only_members_with_both_closes():
    """The members of one step are the stocks with a close on both days: a stock that joins, leaves or misses a day
    never moves the line by its price level."""
    d = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
    flat = {s: [{"date": x, "close": 10.0} for x in d] for s in "ABC"}
    flat["NEW"] = [{"date": x, "close": 9000.0} for x in d[2:]]
    flat["GONE"] = [{"date": x, "close": 5.0} for x in d[:2]]
    flat["GAP"] = [{"date": d[0], "close": 1.0}, {"date": d[3], "close": 7.0}]
    assert [v for _, v in st.proxy_levels(flat, d[-1])] == [100.0] * 4


# ---------------------------------------------------------------- the map (reviewed like theme_map.json)
def test_map_covers_every_universe_industry_with_a_basis_line():
    m = st.load_map()
    assert m["schema"] == "sector-index-map-1.0"
    with open(ENGINE / "config" / "universe" / "nifty500.csv", encoding="utf-8", newline="") as fh:
        sectors = {r["sector"] for r in csv.DictReader(fh) if r.get("sector")}
    assert sectors <= set(m["map"]), sorted(sectors - set(m["map"]))
    for k, v in m["map"].items():
        assert v.get("basis"), k
        assert v.get("index") is None or isinstance(v["index"], str)
    names = st.index_names(m)
    assert len(names) == len(set(names)) and "Nifty Metal" in names and "Nifty Power" in names
    assert not set(names) & set(backfill.INDICES)        # never fetched twice under two lists


# ---------------------------------------------------------------- store: back-fill and one call per evening
class Mcp:
    """SYNTHETIC stand-in for NSE's MCP (reply shapes of the recorded get_index_history replies of 16 Dec 2026)."""

    def __init__(self, last=dt.date(2026, 12, 4), fail=()):
        self.last, self.fail, self.log = last, set(fail), []

    def call(self, tool, a):
        self.log.append((tool, dict(a)))
        if tool == "get_index_snapshot":
            return {"date": self.last.isoformat(), "indices": [{"indexName": "Nifty 50"}]}
        if tool in ("get_index_history", "get_stock_history"):
            name = a.get("indexName") or a.get("symbol")
            if name in self.fail:
                from sources.nse_mcp import McpError
                raise McpError("HTTP 503")
            end = self.last if a["endDate"] == "today" else min(dt.date.fromisoformat(a["endDate"]), self.last)
            start = backfill.months_back(end, a["months"])
            rows, d = [], start + dt.timedelta(days=1)
            while d <= end:
                if d.weekday() < 5:
                    rows.append({"indexName": name, "close": 1000.0 + d.toordinal() % 97, "date": d.isoformat()})
                d += dt.timedelta(days=1)
            return {"data": rows, "next_end_date": start.isoformat()}
        raise AssertionError(tool)


def F(m):
    return backfill.Fetcher(m, pause=0)


def test_backfill_fetches_the_sector_indices_then_one_call_each_evening(tmp_path):
    names = ["Nifty Auto", "Nifty Capital Goods"]
    mcp = Mcp()
    backfill.run(tmp_path, [], F(mcp), sector_indices=names, log=lambda *_: None)
    man = json.loads((tmp_path / "manifest.json").read_text())
    for n in names:
        e = man["indices"][n]
        assert e["status"] == "ok" and e["kind_group"] == "sectoral" and e["first_date"] <= "2021-12-07"
        assert store.read_bars(store.index_path(tmp_path, n))[-1]["date"] == "2026-12-04"
    # the next evening: one history call per sector index (incremental), none on a second pass of the same evening
    nxt = Mcp(last=dt.date(2026, 12, 7))
    backfill.run(tmp_path, [], F(nxt), sector_indices=names, log=lambda *_: None)
    calls = [a["indexName"] for t, a in nxt.log if t == "get_index_history" and a["indexName"] in names]
    assert sorted(calls) == sorted(names)
    again = Mcp(last=dt.date(2026, 12, 7))
    backfill.run(tmp_path, [], F(again), sector_indices=names, log=lambda *_: None)
    assert not [a for t, a in again.log if t == "get_index_history" and a["indexName"] in names]


def test_a_failed_sector_index_keeps_yesterdays_bars_and_never_fails_the_run(tmp_path):
    names = ["Nifty Auto"]
    backfill.run(tmp_path, [], F(Mcp()), sector_indices=names, log=lambda *_: None)
    before = store.read_bars(store.index_path(tmp_path, "Nifty Auto"))
    logs = []
    bad = Mcp(last=dt.date(2026, 12, 7), fail={"Nifty Auto"})
    rc = backfill.run(tmp_path, [], F(bad), sector_indices=names, log=logs.append)
    assert rc == 0                                                    # the run's own result is untouched
    assert store.read_bars(store.index_path(tmp_path, "Nifty Auto")) == before
    man = json.loads((tmp_path / "manifest.json").read_text())
    e = man["indices"]["Nifty Auto"]
    assert e["status"] == "failed" and e["last_date"] == "2026-12-04" and e["attempted_target"] == "2026-12-07"
    assert any(x.startswith("SECTOR_INDEX_FAILED Nifty Auto") for x in logs)
    # a second pass of the same evening does not call it again (one call per index per evening)
    again = Mcp(last=dt.date(2026, 12, 7), fail={"Nifty Auto"})
    backfill.run(tmp_path, [], F(again), sector_indices=names, log=lambda *_: None)
    assert not [a for t, a in again.log if t == "get_index_history"]
    # a damaged stored file of a sector index is a warning too, never a crash of the market-data job
    store.index_path(tmp_path, "Nifty Auto").write_bytes(b"not a gzip")
    rc = backfill.run(tmp_path, [], F(Mcp(last=dt.date(2026, 12, 8))), sector_indices=names, log=lambda *_: None)
    assert rc == 0


def test_backfill_cli_reads_the_sector_indices_from_the_map(tmp_path, monkeypatch):
    seen = {}

    def fake_run(st_, syms, f, **kw):
        seen.update(kw)
        return 0
    monkeypatch.setattr(backfill, "run", fake_run)
    monkeypatch.setattr(backfill, "NseMcpClient", lambda: None)
    u = tmp_path / "u.csv"
    u.write_text("symbol,company_name\nAAA,a\n", encoding="utf-8")
    assert backfill.main(["run", "--store", str(tmp_path / "st"), "--universe", str(u)]) == 0
    assert seen["sector_indices"] == st.index_names(st.load_map())
    # a broken map never stops the store run: no sector indices, a warning
    monkeypatch.setattr(backfill, "SECTOR_MAP", tmp_path / "missing.json")
    assert backfill.main(["run", "--store", str(tmp_path / "st"), "--universe", str(u)]) == 0
    assert seen["sector_indices"] == []


def test_market_data_job_warns_on_a_failed_sector_index_and_runs_on_a_map_change():
    y = (ENGINE.parent / ".github" / "workflows" / "market_data.yml").read_text(encoding="utf-8")
    lines = [ln for ln in y.splitlines() if "SECTOR_INDEX_FAILED" in ln and not ln.strip().startswith("#")]
    assert any("::warning::" in ln for ln in lines)
    assert '"engine/config/sector_index_map.json"' in y


# ---------------------------------------------------------------- Today's list: the tag (display only)
@pytest.fixture(scope="module")
def base(tmp_path_factory):
    now = dt.datetime(2026, 12, 7, 10, 35, tzinfo=H.IST)
    e = H.env(tmp_path_factory.mktemp("dh3_env"), now=now)
    doc = H.run(e, now=now, mode="morning", clock=lambda: now)["doc"]
    assert doc["todays_list"]["buy"], "the fixture needs BUY rows"
    return doc


def trends_for(doc, state_closes=FALLING):
    """SYNTHETIC trends: every sector of the list's rows gets an index series ending on the signal close."""
    asof = doc["data_asof"]
    secs = {r["sector"] for r in doc["todays_list"]["buy"] + doc["todays_list"]["watch"] if r.get("sector")}
    m = {"map": {s: {"index": f"SYNTHETIC {s} index", "basis": "test"} for s in secs}}
    return st.build({f"SYNTHETIC {s} index": bars(state_closes, end=asof) for s in secs},
                    {s: [] for s in secs}, {}, asof, m, source="SYNTHETIC store index/")


def kw(doc):
    t = doc["todays_list"]
    return dict(mode="morning", finished_ist=t["published_ist"], stock_news=doc.get("stock_news"),
                themes_by_symbol={r["symbol"]: [] for r in t["buy"] + t["watch"]}, news=t["news_status"],
                verdict=tl.load_verdict())


def test_a_stock_in_a_falling_sector_gets_the_against_tag_and_is_not_good_enough(base):
    plain = tl.build(base, **kw(base))
    tagged = tl.build(base, sector_trends=trends_for(base), **kw(base))

    # D196: every sector falls here, so every stock that passed the rules is off the Buy list, with this one reason
    off = [r for r in tagged["watch"] if r.get("not_good_enough")]
    assert tagged["buy"] == [] and tagged["buy_status"] == "OPEN" and [r["symbol"] for r in off] == [r["symbol"] for r in plain["buy"]]
    assert all(r["blocked_by"] == ["SECTOR_AGAINST"] for r in off)
    for r in off:
        s = r["sector_trend"]
        assert s["tag"] == "against" and s["state"] == "FALLING"
        assert s["close"] == 90.0 and s["average"] == 99.8 and s["average_prev"] == 108.0
        assert s["date"] == base["data_asof"] and s["index"] and s["source"]
    for r in tagged["watch"]:
        assert ("sector_trend" in r) == bool(r.get("not_good_enough"))
    d = copy.deepcopy(base)
    d["todays_list"] = tagged
    d["todays_list"]["list_hash"] = tl.recompute_hash(tagged)
    assert V.validate(d, "2.1") == []
    up = tl.build(base, sector_trends=trends_for(base, UP), **kw(base))
    assert all(r["sector_trend"]["tag"] is None and r["sector_trend"]["state"] == "UP" for r in up["buy"])
    assert all(not any(x["code"] == "SECTOR_AGAINST" for x in r["case_against"]) for r in up["buy"])


def test_a_fault_in_sector_trend_never_stops_the_list(base, monkeypatch, capsys):
    plain = tl.build(base, **kw(base))

    def boom(*a, **k):
        raise RuntimeError("bad trend input")
    monkeypatch.setattr(tl.sector_trend, "row_view", boom)
    broken = tl.build(base, sector_trends=trends_for(base), **kw(base))
    assert [r["symbol"] for r in broken["buy"]] == [r["symbol"] for r in plain["buy"]]
    assert all("sector_trend" not in r for r in broken["buy"])
    assert "sector_trend failed" in capsys.readouterr().out


def test_pipeline_sector_trend_status_and_a_fault_is_a_status_never_a_crash(tmp_path, monkeypatch):
    from decision import pipeline
    doc = H.run(H.env(tmp_path))["doc"]
    s = doc["pipeline_status"]["sources"]["sector_trend"]
    assert s["status"] in ("ok", "stale") and s["sectors"] >= 1
    assert V.validate(doc, require_version="2.1") == []
    # until the back-fill lands every mapped index is NO_DATA: BUY rows show it as "not checked", never a tag
    for r in (doc.get("todays_list") or {}).get("buy") or []:
        assert r.get("sector_trend", {}).get("tag") is None

    class PS:
        def index(self, name):
            raise OSError("store unreadable")

        def adj(self, sym):
            raise OSError("store unreadable")
    status = {}
    assert pipeline._sector_trends(PS(), {"AAA": {"sector": "Information Technology"}}, "2026-12-04", status) is None
    assert status["sector_trend"]["status"] == "failed" and status["sector_trend"]["error"]


def test_pipeline_tags_a_buy_when_the_store_holds_a_falling_sector_index(tmp_path):
    """End to end on the SYNTHETIC store: write a FALLING series for every mapped index of the BUY rows' sectors
    into index/ (as the evening job's back-fill will), run the pipeline, see the tag and the case-against line."""
    now = dt.datetime(2026, 12, 7, 10, 35, tzinfo=H.IST)
    e = H.env(tmp_path, now=now)
    first = H.run(e, now=now, mode="morning", clock=lambda: now)["doc"]
    m = st.load_map()
    secs = {r["sector"] for r in first["todays_list"]["buy"]}
    mapped = {s: m["map"][s]["index"] for s in secs if (m["map"].get(s) or {}).get("index")}
    assert mapped, "the fixture needs a BUY row in a mapped sector"
    for name in set(mapped.values()):
        data = store.to_csv_bytes(bars(FALLING, end=first["data_asof"]), store.INDEX_COLUMNS)
        store.write_gz(store.index_path(Path(e["store"]), name), data)
    doc = H.run(e, now=now, mode="morning", clock=lambda: now)["doc"]
    assert V.validate(doc, require_version="2.1") == []
    assert not [r for r in doc["todays_list"]["buy"] if r["sector"] in mapped]          # D196: a falling sector takes the Buy away
    rows = [r for r in doc["todays_list"]["watch"] if r["sector"] in mapped and r.get("not_good_enough")]
    assert rows
    for r in rows:
        assert r["sector_trend"]["tag"] == "against" and r["sector_trend"]["index"] == mapped[r["sector"]]
        assert "SECTOR_AGAINST" in r["blocked_by"]                                      # every point is listed, no two-line cap


# ---------------------------------------------------------------- DH-3b (G181): the bank sub-map (Jay, 16 Dec 2026)
BANK_IDX = ("Nifty PSU Bank", "Nifty Private Bank", "Nifty Bank")


def _fs_index_map():
    """The live map with Financial Services still on Nifty Financial Services (its row before G246, D133): the bank
    fallback mechanics below are tested against a sector that HAS an index. The live map's PROXY row is tested in
    test_g246_live_map_*."""
    m = st.load_map()
    m["map"]["Financial Services"] = {"index": "Nifty Financial Services", "basis": "fixture: the row before G246"}
    return m


def _bank_trends(banks, bars_by_index=None):
    """FS index UP; PSU Bank FALLING; Private Bank UP; Nifty Bank DIP_IN_RISING (FLAT). SYNTHETIC levels."""
    shapes = {"Nifty Financial Services": UP, "Nifty PSU Bank": FALLING, "Nifty Private Bank": UP,
              "Nifty Bank": DIP_IN_RISING}
    idx = bars_by_index if bars_by_index is not None else {k: bars(v) for k, v in shapes.items()}
    members = {"Financial Services": ["SBIN", "HDFCBANK", "OTHB", "CUB", "BAJFINANCE"]}
    return st.build(idx, members, {}, ASOF, _fs_index_map(), banks=banks)


BANKS = {"SBIN": "Public Sector Bank", "HDFCBANK": "Private Sector Bank", "OTHB": "Other Bank", "CUB": None}


def test_bank_sub_map_names_and_basis_lines():
    m = st.load_map()
    b = m["bank_sub_map"]
    assert b["sector"] == "Financial Services"
    assert b["rows"]["Public Sector Bank"]["index"] == "Nifty PSU Bank"
    assert b["rows"]["Private Sector Bank"]["index"] == "Nifty Private Bank"
    assert b["other_bank"]["index"] == "Nifty Bank"
    assert all(r.get("basis") for r in list(b["rows"].values()) + [b["other_bank"], b["no_sub_class"]])
    assert "2026-12-16" in b["index_names_source"]
    assert set(BANK_IDX) <= set(st.index_names(m))
    assert not set(st.index_names(m)) & set(backfill.INDICES)


def test_psu_bank_row_reads_nifty_psu_bank():
    tr = _bank_trends(BANKS)
    v = st.row_view("Financial Services", tr, "SBIN")
    assert v["index"] == "Nifty PSU Bank" and v["kind"] == "INDEX"
    assert v["state"] == "FALLING" and v["tag"] == st.TAG and v["close"] == 90.0 and v["date"] == ASOF
    assert "Public Sector Bank" in v["basis"]


def test_private_bank_row_reads_nifty_private_bank_and_any_other_bank_reads_nifty_bank():
    tr = _bank_trends(BANKS)
    v = st.row_view("Financial Services", tr, "HDFCBANK")
    assert v["index"] == "Nifty Private Bank" and v["state"] == "UP" and v["tag"] is None
    o = st.row_view("Financial Services", tr, "OTHB")
    assert o["index"] == "Nifty Bank" and o["state"] == "FLAT"


def test_bank_without_sub_class_keeps_the_financial_services_mapping_and_says_why():
    tr = _bank_trends(BANKS)
    v = st.row_view("Financial Services", tr, "CUB")
    assert v["index"] == "Nifty Financial Services" and v["state"] == "UP"
    assert "no NSE basic-industry sub-class" in v["basis"]


def test_non_bank_financial_services_row_is_unchanged():
    old = st.build({"Nifty Financial Services": bars(UP)}, {"Financial Services": ["BAJFINANCE"]}, {}, ASOF,
                   _fs_index_map())
    tr = _bank_trends(BANKS)
    assert st.row_view("Financial Services", tr, "BAJFINANCE") == st.row_view("Financial Services", old)
    assert st.row_view("Financial Services", tr) == st.row_view("Financial Services", old)
    # no bank sub-classes passed (an older caller) -> today's mapping for every row, banks included
    tr0 = _bank_trends(None)
    assert st.row_view("Financial Services", tr0, "SBIN") == st.row_view("Financial Services", old)


def test_a_bank_index_without_a_value_on_the_signal_close_falls_back_to_financial_services_with_its_reason():
    idx = {"Nifty Financial Services": bars(UP), "Nifty Private Bank": bars(UP),
           "Nifty PSU Bank": bars(FALLING, end="2026-12-03")}           # ends a session early; Nifty Bank absent
    tr = _bank_trends(BANKS, idx)
    v = st.row_view("Financial Services", tr, "SBIN")
    assert v["index"] == "Nifty Financial Services" and v["state"] == "UP" and v["tag"] is None
    assert "Nifty PSU Bank" in v["basis"] and "2026-12-03" in v["basis"]
    o = st.row_view("Financial Services", tr, "OTHB")
    assert o["index"] == "Nifty Financial Services" and "Nifty Bank" in o["basis"]
    assert st.row_view("Financial Services", tr, "HDFCBANK")["index"] == "Nifty Private Bank"


def test_a_fault_in_the_bank_lookup_never_stops_the_trends(monkeypatch):
    m = _fs_index_map()
    m["bank_sub_map"] = {"sector": "Financial Services", "rows": "broken"}
    tr = st.build({"Nifty Financial Services": bars(UP)}, {"Financial Services": ["SBIN"]}, {}, ASOF, m,
                  banks={"SBIN": "Public Sector Bank"})
    v = st.row_view("Financial Services", tr, "SBIN")
    assert v["index"] == "Nifty Financial Services" and v["state"] == "UP"
    assert tr.get("bank_error")


def test_bank_sub_classes_read_from_the_universe_classification(tmp_path):
    banks, err = st.bank_sub_classes()
    assert err is None
    assert banks["SBIN"] == "Public Sector Bank" and banks["HDFCBANK"] == "Private Sector Bank"
    assert banks["CUB"] is None and banks["AUBANK"] is None          # banks with no sub-class in the file
    assert "BAJFINANCE" not in banks and "TCS" not in banks
    # only the symbols asked for
    assert set(st.bank_sub_classes(symbols={"SBIN", "TCS"})[0]) == {"SBIN"}
    # a file without the classification columns -> no banks, no error; a missing file -> no banks, the error
    p = tmp_path / "u.csv"
    p.write_text("symbol,company_name,sector\nSYNA,a,Financial Services\n", encoding="utf-8")
    assert st.bank_sub_classes(p) == ({}, None)
    b, e = st.bank_sub_classes(tmp_path / "missing.csv")
    assert b == {} and e


def test_backfill_picks_up_the_three_bank_indices():
    names, err = backfill.load_sector_indices()
    assert err is None
    assert set(BANK_IDX) <= set(names)
    assert len(names) == len(set(names))


def _bank_env(tmp_path, now):
    """SYNTHETIC env whose first Financial Services BUY row is marked a Public Sector Bank in the run's own universe
    file (financial_type bank, basic_industry Public Sector Bank); -> (env, first doc, that symbol)."""
    e = H.env(tmp_path, now=now)
    first = H.run(e, now=now, mode="morning", clock=lambda: now)["doc"]
    fs = [r["symbol"] for r in first["todays_list"]["buy"] if r["sector"] == "Financial Services"]
    assert fs, "the fixture needs a Financial Services BUY row"
    p = Path(e["universe"])
    with open(p, encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        cols, rows = rd.fieldnames, list(rd)
    for r in rows:
        if r["symbol"] == fs[0]:
            r.update(industry="Banks", basic_industry="Public Sector Bank", is_financial="yes", financial_type="bank")
    with open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    return e, first, fs[0]


def _write_index(e, name, closes, asof):
    store.write_gz(store.index_path(Path(e["store"]), name),
                   store.to_csv_bytes(bars(closes, end=asof), store.INDEX_COLUMNS))


def test_pipeline_tags_a_psu_bank_buy_by_nifty_psu_bank(tmp_path):
    """DH-3b (G181) end to end: the store holds a FALLING Nifty PSU Bank and a rising Nifty Financial Services; the
    PSU-bank BUY row is tagged 'against' with index Nifty PSU Bank; another Financial Services BUY row reads Nifty
    Financial Services (UP, no tag)."""
    now = dt.datetime(2026, 12, 7, 10, 35, tzinfo=H.IST)
    e, first, bank = _bank_env(tmp_path, now)
    asof = first["data_asof"]
    _write_index(e, "Nifty PSU Bank", FALLING, asof)
    _write_index(e, "Nifty Financial Services", UP, asof)
    doc = H.run(e, now=now, mode="morning", clock=lambda: now)["doc"]
    assert V.validate(doc, require_version="2.1") == []
    buy = {r["symbol"]: r for r in doc["todays_list"]["buy"] + [r for r in doc["todays_list"]["watch"] if r.get("not_good_enough")]}
    v = buy[bank]["sector_trend"]
    assert v["index"] == "Nifty PSU Bank" and v["state"] == "FALLING" and v["tag"] == "against"
    assert any(x["code"] == "SECTOR_AGAINST" and "Nifty PSU Bank" in x["text"] for x in buy[bank]["not_good_enough"])
    others = [r for s, r in buy.items() if r["sector"] == "Financial Services" and s != bank]
    for r in others:                     # G246 (D133): Financial Services is a PROXY row; never the index again
        assert r["sector_trend"]["kind"] == "PROXY" and r["sector_trend"]["index"] is None
    s = doc["pipeline_status"]["sources"]["sector_trend"]
    assert s["banks"] >= 1 and s["bank_error"] is None           # every bank of the universe gets a group
    # D196: only the bank in the falling index leaves the Buy list
    assert [r["symbol"] for r in doc["todays_list"]["buy"]] == [r["symbol"] for r in first["todays_list"]["buy"] if r["symbol"] != bank]


def test_pipeline_fault_reading_a_bank_index_keeps_financial_services_with_its_reason(tmp_path, monkeypatch):
    from decision import pipeline, prices
    now = dt.datetime(2026, 12, 7, 10, 35, tzinfo=H.IST)
    e, first, bank = _bank_env(tmp_path, now)
    asof = first["data_asof"]
    _write_index(e, "Nifty PSU Bank", FALLING, asof)
    _write_index(e, "Nifty Financial Services", UP, asof)
    real = prices.PriceStore.index

    def index(self, name):
        if name in BANK_IDX:
            raise OSError("damaged index file")
        return real(self, name)
    monkeypatch.setattr(prices.PriceStore, "index", index)
    doc = H.run(e, now=now, mode="morning", clock=lambda: now)["doc"]
    assert V.validate(doc, require_version="2.1") == []
    v = {r["symbol"]: r for r in doc["todays_list"]["buy"]}[bank]["sector_trend"]
    # G246 (D133): the fallback is the Financial Services view, now the PROXY average, never a guessed index
    assert v["kind"] == "PROXY" and v["index"] is None and v.get("tag") is None
    assert "Nifty PSU Bank" in v["basis"] and "not read" in v["basis"]
    s = doc["pipeline_status"]["sources"]["sector_trend"]
    assert s["status"] in ("ok", "stale") and "damaged index file" in (s["bank_error"] or "")


# ---------------------------------------------------------------- AR-E19 (Check 2): one rounding helper
def _published_row(d: dict, date=ASOF) -> dict:
    """A BUY row carrying the engine's trend_detail exactly as the list publishes it (SYNTHETIC)."""
    return {"symbol": "SYNAUTO", "sector_trend": {
        "state": d["state"], "tag": st.TAG if d["state"] == "FALLING" else None, "kind": "INDEX",
        "index": "Nifty Auto", "basis": "b", "close": d["close"], "average": d["average"],
        "average_prev": d["average_prev"], "sessions": d["sessions"], "date": date,
        "source": "market-data store index/ (NSE MCP get_index_history)", "reason": None}}


def test_rounding_tie_engine_and_validator_agree():
    """AR-E19: closes [100]*69 + [99.999] gave FALLING on the unrounded numbers but published 100.0 / 100.0 / 100.0,
    which the validator re-derives as FLAT -> validator FAIL -> no latest.json. The state is now decided on the same
    rounded numbers that are published, so the two can never disagree."""
    d = st.trend_detail([100.0] * 69 + [99.999])
    assert (d["close"], d["average"], d["average_prev"]) == (100.0, 100.0, 100.0)
    assert d["state"] == "FLAT"
    row = _published_row(d)
    assert V._check_sector_trend({"data_asof": ASOF}, {"signal_close": ASOF}, [row], []) == []


def test_one_state_helper_used_by_engine_and_validator(monkeypatch):
    """AR-E19: the validator re-derives the state through sector_trend.state_of (no copy of the arithmetic)."""
    assert st.state_of(90.0, 99.8, 108.0) == "FALLING"
    assert st.state_of(110.0, 100.2, 92.0) == "UP"
    assert st.state_of(90.0, 99.8, 92.0) == "FLAT"
    assert st.state_of(99.999, 100.0, 100.001) == "FLAT"          # rounded first: 100.0 / 100.0 / 100.0
    row = _published_row(st.trend_detail(FALLING))
    calls = []
    real = st.state_of
    monkeypatch.setattr(st, "state_of", lambda *a: calls.append(a) or real(*a))
    assert V._check_sector_trend({"data_asof": ASOF}, {"signal_close": ASOF}, [row], []) == []
    assert calls == [(90.0, 99.8, 108.0)]


def test_build_docstring_names_sector_against_check_7():
    """AR-E20 (D121 (1)): since DH-3b the sector check is case-against check 7, not 9."""
    doc = tl.build.__doc__
    assert "case-against check 7" in doc and "check 9" not in doc


# ---------------------------------------------------------------- G246 (D133): the registered one-half rule applied
G246_PROXY = {"Automobile and Auto Components": "Nifty Auto", "Financial Services": "Nifty Financial Services",
              "Healthcare": "Nifty Healthcare Index", "Information Technology": "Nifty IT"}


def test_g246_live_map_proxy_rows_name_the_check_and_the_old_index():
    m = st.load_map()
    for sector, old in G246_PROXY.items():
        row = m["map"][sector]
        assert row["index"] is None and "50125640617" in row["basis"] and f"Before: index {old}." in row["basis"]
        assert old not in st.index_names(m)
    assert "50125640617" in m["check"] and m["asof"] == "2026-12-17"
    kept = {k for k, v in m["map"].items() if v["index"]}
    assert len(kept) == 13 and {"Capital Goods", "Power", "Telecommunication", "Metals & Mining"} <= kept
    assert "PROXY average" in m["bank_sub_map"]["no_sub_class"]["basis"]


def test_g246_live_map_bank_without_sub_class_reads_the_financial_services_proxy():
    members = {"Financial Services": ["CUB", "BAJFINANCE", "F2", "F3"]}
    mb = {s: bars(UP) for s in members["Financial Services"]}
    tr = st.build({"Nifty Financial Services": bars(FALLING)}, members, mb, ASOF, st.load_map(), banks={"CUB": None})
    v = st.row_view("Financial Services", tr, "CUB")
    assert v["kind"] == "PROXY" and v["index"] is None and v["tag"] is None       # the old index is no longer read
    assert "no NSE basic-industry sub-class" in v["basis"]
