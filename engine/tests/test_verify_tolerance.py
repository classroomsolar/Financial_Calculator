"""07-1 (audit 22 Dec 2026): one bad symbol or one doubtful old close no longer stops the evening; a wrong store still does.

Offline. Every price is SYNTHETIC (made up); FakeNse stands in for NSE's MCP. Background: on Fri 18 Dec 2026 all four
market-data slots failed on the same single spot check although the stored closes were right, so Monday's list had no BUY."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sources.nse_mcp import McpError, SourceDataError  # noqa: E402
from universe import backfill, store  # noqa: E402

TARGET = "2026-12-18"
N = 100                    # bad_symbol_limit(100) = 3; the limit tests use the real 500


def _days(first=dt.date(2026, 11, 30), last=dt.date(2026, 12, 18)):
    d = first
    while d <= last:
        if d.weekday() < 5:
            yield d.isoformat()
        d += dt.timedelta(days=1)


DAYS = list(_days())
PREV = {d: p for p, d in zip(["2026-11-27"] + DAYS, DAYS)}


def px(sym: str, day: str) -> float:
    """SYNTHETIC close: another one for every symbol and day."""
    return round(100.0 + int(sym[1:]) + dt.date.fromisoformat(day).toordinal() % 97 * 0.35, 2)


def row(sym, day, close=None):
    c = px(sym, day) if close is None else close
    return {"date": day, "series": "EQ", "open": c, "high": c, "low": c, "close": c, "prev_close": px(sym, PREV[day]),
            "volume": 1000.0, "traded_value": 1e5}


class FakeNse:
    """get_ltp_by_date and get_stock_history answer the true px(); lookup / history override one (sym, day) answer."""

    def __init__(self, lookup=None, history=None, history_down=False):
        self.lookup, self.history, self.history_down = lookup or {}, history or {}, history_down
        self.asked, self.hist_calls = [], []

    def call(self, tool, a):
        if tool == "get_ltp_by_date":
            self.asked.append((a["symbol"], a["date"]))
            return self.lookup.get((a["symbol"], a["date"]), px(a["symbol"], a["date"]))
        if tool == "get_stock_history":
            self.hist_calls.append((a["symbol"], a["months"], a["endDate"]))
            if self.history_down:
                raise McpError("HTTP 503")
            rows = []
            for d in DAYS:
                if d <= a["endDate"]:
                    c = self.history.get((a["symbol"], d), px(a["symbol"], d))
                    if c is not None:
                        rows.append({"date": d, "series": "EQ", "open": c, "high": c, "low": c, "close": c,
                                     "prevClose": px(a["symbol"], PREV[d]), "volume": 1000, "totalTradedValue": 1e5})
            if not rows:
                raise SourceDataError("no data")
            return {"data": rows, "next_end_date": "2026-11-01"}
        if tool == "get_corporate_actions":
            return {"actions": [{"exDate": "2026-12-02", "actionType": "DIVIDEND", "purpose": "Dividend - Rs 1 Per Share"}]}
        if tool == "get_index_snapshot":
            return {"date": TARGET, "indices": [{"indexName": "Nifty 50"}]}
        raise SourceDataError(tool)


def make(st: Path, n: int = N, wrong=None, shift=False) -> list[str]:
    """A full SYNTHETIC store. wrong: {(sym, day): close}; shift: every bar sits on the next day's date."""
    syms, man = [f"S{i}" for i in range(n)], {}
    for s in syms:
        bars = [row(s, d, (wrong or {}).get((s, d))) for d in DAYS]
        if shift:
            bars = [dict(b, date=d) for b, d in zip(bars, DAYS[1:])]
        store.write_gz(store.raw_path(st, s), store.to_csv_bytes(bars, store.RAW_COLUMNS))
        store.write_gz(store.adj_path(st, s), store.to_csv_bytes(store.adjust(bars, []), store.ADJ_COLUMNS))
        man[s] = {"status": "ok", "first_date": bars[0]["date"], "last_date": TARGET, "rows": len(bars), "flags": [],
                  "store_rev": backfill.STORE_REV, "ca_checked_through": TARGET,
                  "corporate_actions": {"status": "ok", "checked_from": bars[0]["date"], "checked_to": TARGET, "source": "x",
                                        "applied": [], "split_bonus_events": [], "other_events": [],
                                        "dividend_events": []}}
    store.save_json(st / "manifest.json", {"target_session": TARGET, "symbols": man, "indices": {}})
    return syms


def man_of(st):
    return json.loads((st / "manifest.json").read_text())


def drawn(st, syms, n=20, run_id=""):
    """The pairs verify will ask for (same seed)."""
    f = FakeNse()
    backfill.spot_checks(st, man_of(st), f, n, TARGET + (f":{run_id}" if run_id else ""))
    return f.asked


def check(st, syms, f, **kw):
    rep = backfill.verify(st, syms, fetcher(f), 20, **kw)
    return backfill.verify_failures(rep), backfill.verify_warnings(rep), rep


def fetcher(f):
    return backfill.Fetcher(f, pause=0, sleep=lambda s: 0)


# ---------------------------------------------------------------- the engine's own 3% tolerance
def test_bad_symbols_up_to_the_engine_limit_only_warn(tmp_path):
    syms = make(tmp_path, 500)
    assert backfill.bad_symbol_limit(500) == 15 == backfill.no_bar_limit(500) and backfill.bad_symbol_limit(2) == 0
    m = man_of(tmp_path)
    for s in syms[:15]:
        m["symbols"][s].update(status="failed", error="tool error")
    store.save_json(tmp_path / "manifest.json", m)
    bad, warn, _ = check(tmp_path, syms, FakeNse())
    assert bad == [] and sum(w.startswith("SYMBOL_NOT_OK") for w in warn) == 15 and "limit 15" in warn[0]


def test_a_store_missing_16_symbols_fails(tmp_path):
    syms = make(tmp_path, 500)
    m = man_of(tmp_path)
    for s in syms[:16]:
        del m["symbols"][s]
        store.raw_path(tmp_path, s).unlink()
    store.save_json(tmp_path / "manifest.json", m)
    bad, _, _ = check(tmp_path, syms, FakeNse())
    assert bad[0].startswith("TOO_MANY_BAD_SYMBOLS 16 ") and "SYMBOL_NOT_OK S0 (not fetched)" in bad[1]


def test_failed_and_no_bar_symbols_share_one_limit(tmp_path):
    syms = make(tmp_path, 500)
    m = man_of(tmp_path)
    m["symbols"]["S0"].update(status="failed", error="x")
    m["no_bar_for_target"] = syms[1:15]
    store.save_json(tmp_path / "manifest.json", m)
    assert check(tmp_path, syms, FakeNse())[0] == []                       # 1 + 14 = 15
    m["no_bar_for_target"] = syms[1:16]
    store.save_json(tmp_path / "manifest.json", m)
    assert check(tmp_path, syms, FakeNse())[0][0].startswith("TOO_MANY_BAD_SYMBOLS 16 ")


# ---------------------------------------------------------------- a truly wrong store still fails
def test_a_store_shifted_by_one_day_fails(tmp_path):
    syms = make(tmp_path, shift=True)
    bad, _, rep = check(tmp_path, syms, FakeNse())
    assert sum(b.endswith("[STORE_WRONG]") for b in bad) == 20
    assert not any(r.get("resolution") == "REPAIRED" for r in rep["spot_checks"]["rows"])
    # the same store again after the next slot refetched the 20 found symbols: other pairs, still red
    backfill.run(tmp_path, syms, fetcher(FakeNse()), log=lambda *_: None, run_id="2")
    bad, _, rep = check(tmp_path, syms, FakeNse(), run_id="2")
    assert len(rep["quarantine_released"]) == 20 and len(bad) >= 15


def test_a_store_with_every_close_5_percent_wrong_fails(tmp_path):
    syms = make(tmp_path, wrong={(f"S{i}", d): round(px(f"S{i}", d) * 1.05, 2) for i in range(N) for d in DAYS})
    assert len(check(tmp_path, syms, FakeNse())[0]) >= 20


@pytest.mark.parametrize("seed", range(3))
def test_a_store_with_5_percent_of_its_closes_wrong_fails_whatever_is_drawn(tmp_path, seed):
    import random
    rng = random.Random(seed)
    cells = [(f"S{i}", d) for i in range(N) for d in DAYS]
    syms = make(tmp_path, wrong={c: round(px(*c) * 1.03, 2) for c in rng.sample(cells, len(cells) // 20)})
    for run_id in ("a", "b"):
        bad, _, _ = check(tmp_path, syms, FakeNse(), run_id=run_id)
        assert any(b.startswith("PREV_CLOSE_CHAIN ") for b in bad), run_id


def test_wrong_source_history_fails_when_the_lookup_contradicts_it_often(tmp_path):
    """The store and NSE's history agree, NSE's lookup does not: 2 of 20 = a lookup fault (warning), 3 = fail."""
    syms = make(tmp_path)
    pairs = drawn(tmp_path, syms)
    two = {p: 1240.0 for p in pairs[:2]}
    bad, warn, _ = check(tmp_path, syms, FakeNse(lookup=two))
    assert bad == [] and sum(w.startswith("SPOT_CHECK_LOOKUP_DISAGREES") for w in warn) == 2
    bad, _, _ = check(tmp_path, syms, FakeNse(lookup={p: 1240.0 for p in pairs[:3]}))
    assert len(bad) == 3 and all(b.endswith("[LOOKUP_DISAGREES]") for b in bad)
    assert all(e["status"] == "ok" for e in man_of(tmp_path)["symbols"].values())


# ---------------------------------------------------------------- one doubtful close
def test_a_collision_date_is_confirmed_by_the_next_bars_previous_close(tmp_path):
    """NSE's MCP holds a bond row for the date (history without an EQ row, lookup = the bond price)."""
    syms = make(tmp_path)
    p = next(x for x in drawn(tmp_path, syms) if x[1] != TARGET)
    bad, warn, rep = check(tmp_path, syms, FakeNse(lookup={p: 1240.0}, history={p: None}))
    assert bad == [] and len(warn) == 1 and "LOOKUP_DISAGREES" in warn[0]
    r = next(r for r in rep["spot_checks"]["rows"] if (r["symbol"], r["date"]) == p)
    assert r["history_close"] is None and r["next_prev_close"] == r["stored_close"]


def test_one_wrong_stored_close_is_refetched_and_checked_again(tmp_path):
    make(tmp_path)
    p = drawn(tmp_path, [])[0]
    syms = make(tmp_path, wrong={p: 1.23})
    f = FakeNse()
    bad, warn, rep = check(tmp_path, syms, f)
    assert bad == [] and any("REPAIRED" in w and w.startswith("SPOT_CHECK_STORE_WRONG") for w in warn)
    assert {b["date"]: b["close"] for b in store.read_bars(store.raw_path(tmp_path, p[0]))}[p[1]] == px(*p)
    assert {b["date"]: b["close"] for b in store.read_bars(store.adj_path(tmp_path, p[0]))}[p[1]] == px(*p)
    assert man_of(tmp_path)["symbols"][p[0]]["status"] == "ok"
    assert rep["spot_checks"]["confirm"]["n"] >= 18 and len(f.asked) >= 38      # 20 more pairs were asked first


def test_a_second_wrong_close_in_the_confirming_draw_fails(tmp_path):
    make(tmp_path)
    first = drawn(tmp_path, [])
    f = FakeNse()
    backfill.spot_checks(tmp_path, man_of(tmp_path), f, 20, TARGET + ":confirm")
    q = next(x for x in f.asked if x[0] not in {s for s, _ in first})
    syms = make(tmp_path, wrong={first[0]: 1.23, q: 4.56})
    bad, _, _ = check(tmp_path, syms, FakeNse())
    assert len(bad) == 2 and all("STORE_WRONG" in b for b in bad)
    m = man_of(tmp_path)["symbols"]
    assert m[first[0][0]]["status"] == m[q[0]]["status"] == backfill.QUARANTINED     # the next run refetches both


def test_a_close_nobody_confirms_quarantines_the_symbol_until_nse_confirms_it(tmp_path):
    syms = make(tmp_path)
    p = drawn(tmp_path, syms)[0]
    odd = dict(lookup={p: 50.0}, history={p: 60.0})
    bad, warn, _ = check(tmp_path, syms, FakeNse(**odd))
    e = man_of(tmp_path)["symbols"][p[0]]
    assert bad == [] and any("UNRESOLVED" in w and "QUARANTINED" in w for w in warn)
    assert e["status"] == backfill.QUARANTINED and e["quarantine"]["date"] == p[1]
    assert not store.adj_path(tmp_path, p[0]).exists()
    # the engine: no price, no close (a held stock is WATCH DATA, never a stop-loss on a doubtful price)
    from decision import prices
    cfg = {"lookback_sessions": 10}
    out = prices.symbol_prices(prices.PriceStore(tmp_path), p[0], TARGET, DAYS, cfg)
    assert out["reasons"] == ["PRICE_SOURCE_FAILED"] and out["last_close"] is None
    # next slot, still odd: refetched once, still quarantined, not pending, not red, the loop ends
    f = FakeNse(**odd)
    assert backfill.run(tmp_path, syms, fetcher(f), log=lambda *_: None, run_id="2") == 0
    assert {s for s, _, _ in f.hist_calls} == {p[0]}
    n_calls = len(f.hist_calls)
    assert backfill.run(tmp_path, syms, fetcher(f), log=lambda *_: None, run_id="2") == 0 and len(f.hist_calls) == n_calls
    m = man_of(tmp_path)
    assert m["symbols"][p[0]]["status"] == backfill.QUARANTINED and m["pending"] == []
    assert not store.adj_path(tmp_path, p[0]).exists()
    bad, warn, _ = check(tmp_path, syms, FakeNse(**odd), run_id="2")
    assert bad == [] and any(w.startswith(f"SYMBOL_NOT_OK {p[0]} (quarantined") for w in warn)
    # NSE is right again: refetched and released, adjusted series back, dividends kept
    backfill.run(tmp_path, syms, fetcher(FakeNse()), log=lambda *_: None, run_id="3")
    bad, warn, _ = check(tmp_path, syms, FakeNse(), run_id="3")
    e = man_of(tmp_path)["symbols"][p[0]]
    assert bad == [] and e["status"] == "ok" and "quarantine" not in e and "error" not in e
    assert store.adj_path(tmp_path, p[0]).exists() and any(w.startswith(f"QUARANTINE_RELEASED {p[0]} ") for w in warn)
    assert [d["exDate"] for d in e["corporate_actions"]["dividend_events"]] == ["2026-12-02"]


def test_an_unreadable_history_answer_never_counts_as_confirmed(tmp_path):
    syms = make(tmp_path)
    pairs = drawn(tmp_path, syms)
    bad, warn, _ = check(tmp_path, syms, FakeNse(lookup={pairs[0]: 50.0}, history_down=True))
    assert bad == [] and any("UNRESOLVED" in w for w in warn)
    make(tmp_path)
    bad, _, _ = check(tmp_path, syms, FakeNse(lookup={p: 50.0 for p in pairs[:2]}, history_down=True))
    assert len(bad) == 2


# ---------------------------------------------------------------- the draw and the second attempt
def test_every_job_run_draws_other_pairs_and_the_seed_is_reported(tmp_path):
    syms = make(tmp_path)
    a, b = FakeNse(), FakeNse()
    ra, rb = check(tmp_path, syms, a, run_id="111.1")[2], check(tmp_path, syms, b, run_id="222.1")[2]
    assert set(a.asked) != set(b.asked) and ra["spot_checks"]["seed"] == TARGET + ":111.1"
    c = FakeNse()
    check(tmp_path, syms, c, run_id="111.1")
    assert c.asked == a.asked and rb["spot_checks"]["seed"].endswith("222.1")


class OneFault(FakeNse):
    """A transient fault on EEE's first n history calls."""

    def __init__(self, n):
        super().__init__()
        self.left = n

    def call(self, tool, a):
        if tool == "get_stock_history" and a["symbol"] == "S9" and self.left:
            self.left -= 1
            raise McpError("tools/call: JSON-RPC error")
        return super().call(tool, a)


def test_a_symbol_that_failed_in_the_last_pass_gets_one_more_attempt(tmp_path):
    syms = [f"S{i}" for i in range(10)]
    f = fetcher(OneFault(1))
    assert backfill.run(tmp_path, syms, f, log=lambda *_: None, run_id="7") == 10
    assert backfill.run(tmp_path, syms, f, log=lambda *_: None, run_id="7") == 0
    assert man_of(tmp_path)["symbols"]["S9"]["status"] == "ok"


def test_a_symbol_that_always_fails_ends_the_loop_after_two_attempts(tmp_path):
    syms = [f"S{i}" for i in range(10)]
    f = fetcher(OneFault(99))
    rcs = [backfill.run(tmp_path, syms, f, log=lambda *_: None, run_id="7") for _ in range(2)]
    assert rcs == [10, 0]
    assert [backfill.run(tmp_path, syms, f, log=lambda *_: None, run_id="8") for _ in range(2)] == [10, 0]


def test_the_workflow_passes_the_run_and_shows_the_warnings():
    wf = (Path(__file__).resolve().parents[2] / ".github" / "workflows" / "market_data.yml").read_text(encoding="utf-8")
    lines = [ln for ln in wf.splitlines() if "backfill.py run" in ln or "backfill.py verify" in ln]
    assert len(lines) == 3 and all('--run-id "$GITHUB_RUN_ID.$GITHUB_RUN_ATTEMPT"' in ln for ln in lines)
    assert "^VERIFY_WARNING" in wf and "::warning::$ln" in wf
