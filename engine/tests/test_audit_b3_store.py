"""Audit batch 3 (9 Dec 2026), price store: DATA-01 (a symbol without a bar on the target session must not keep
the nightly job looping), DATA-17 (a full refetch merges with the stored bars, never replaces them) and the
market_data.yml wiring that goes with them.

Offline. SyntheticMcp (test_universe_store.py) is a SYNTHETIC stand-in for NSE's MCP endpoint; never market
evidence."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ops import schedule_guard as g  # noqa: E402
from universe import backfill, store  # noqa: E402
from test_universe_store import F, LAST, SyntheticMcp, manifest  # noqa: E402

MD = (ENGINE.parent / ".github" / "workflows" / "market_data.yml").read_text(encoding="utf-8")
PREV = dt.date(2026, 12, 3)
QUIET = dict(log=lambda *_: None)


class BondRowOnTarget(SyntheticMcp):
    """Like BRITANNIA / the audit's repro: on some dates the source holds only a bond-series (N3) row for the
    symbol, in every window, so the EQ bar does not exist at the source."""

    def __init__(self, lost, **kw):
        super().__init__(**kw)
        self.lost = set(lost)

    def call(self, tool, a):
        out = super().call(tool, a)
        if tool == "get_stock_history":
            for r in out["data"]:
                if (r["symbol"], dt.date.fromisoformat(r["date"])) in self.lost:
                    r["series"] = "N3"
        return out


def day_before(tmp_path, syms):
    """A store complete through the session before LAST."""
    assert backfill.run(tmp_path, syms, F(SyntheticMcp(last=PREV)), **QUIET) == 0


# ---------------------------------------------------------------- DATA-01: the repro
def test_symbol_without_a_bar_on_the_target_session_is_done_not_pending_forever(tmp_path):
    syms = ["X", "Y"]
    day_before(tmp_path, syms)
    mcp = BondRowOnTarget({("Y", LAST)})
    rc = backfill.run(tmp_path, syms, F(mcp), **QUIET)
    m = manifest(tmp_path)
    assert rc == 0                                           # before the fix: 10 on every pass, for 285 minutes
    assert m["target_session"] == LAST.isoformat() and m["pending"] == []
    assert m["no_bar_for_target"] == ["Y"] and m["no_bar_limit"] >= 1
    y = m["symbols"]["Y"]
    assert y["status"] == "ok" and y["last_date"] == PREV.isoformat() and y["ca_checked_through"] == LAST.isoformat()
    assert y["no_bar_for_target"] == LAST.isoformat() and y["attempted_target"] == LAST.isoformat()
    assert LAST.isoformat() in y["series_unresolved_dates"]  # the cause stays recorded (SOURCE_SERIES_COLLISION)
    assert "no_bar_for_target" not in m["symbols"]["X"] and m["symbols"]["X"]["last_date"] == LAST.isoformat()
    # a second pass (the workflow's next pass, or the 22:00 slot) asks the source nothing about it
    n = len(mcp.log)
    assert backfill.run(tmp_path, syms, F(mcp), **QUIET) == 0
    assert [c[0] for c in mcp.log[n:]] == ["get_index_snapshot"]
    assert manifest(tmp_path)["no_bar_for_target"] == ["Y"]
    # the coverage report names it; verify is clean (the workflow stamps VERIFIED-OK)
    rep = backfill.verify(tmp_path, syms, F(mcp), 2)
    assert rep["no_bar_for_target"] == {"target_session": LAST.isoformat(), "symbols": ["Y"],
                                        "limit": m["no_bar_limit"], "last_stored": {"Y": PREV.isoformat()}}
    assert backfill.verify_failures(rep) == []
    assert json.loads((tmp_path / "coverage_report.json").read_text())["no_bar_for_target"]["symbols"] == ["Y"]


def test_a_bar_that_arrives_late_is_picked_up_by_the_next_session_run(tmp_path):
    syms = ["X", "Y"]
    day_before(tmp_path, syms)
    backfill.run(tmp_path, syms, F(SyntheticMcp(holes={("Y", LAST)})), **QUIET)        # no row at all on LAST
    assert manifest(tmp_path)["no_bar_for_target"] == ["Y"]
    nxt = dt.date(2026, 12, 7)
    assert backfill.run(tmp_path, syms, F(SyntheticMcp(last=nxt)), **QUIET) == 0       # the row exists now
    m = manifest(tmp_path)
    assert m["no_bar_for_target"] == [] and m["pending"] == []
    assert "no_bar_for_target" not in m["symbols"]["Y"]
    assert [b["date"] for b in store.read_bars(store.raw_path(tmp_path, "Y"))][-3:] == \
        [PREV.isoformat(), LAST.isoformat(), nxt.isoformat()]


def test_too_many_symbols_without_a_bar_stay_pending_and_are_retried_after_new_work(tmp_path):
    """More symbols without a bar than the limit = the source has probably not published the session: they stay
    pending (exit 10), and a pass tries every symbol not yet tried for this target BEFORE it retries them."""
    syms = ["A", "B", "C", "D"]
    assert backfill.no_bar_limit(len(syms)) == 1
    day_before(tmp_path, syms)
    late = SyntheticMcp(holes={("A", LAST), ("B", LAST)})
    assert backfill.run(tmp_path, syms, F(late), max_symbols=2, **QUIET) == 10          # pass 1: A, B (no bar)
    m = manifest(tmp_path)
    assert m["no_bar_for_target"] == ["A", "B"] and m["pending"] == ["A", "B", "C", "D"]
    n = len(late.log)
    assert backfill.run(tmp_path, syms, F(late), max_symbols=2, **QUIET) == 10          # pass 2: C, D first
    assert {c[1]["symbol"] for c in late.log[n:] if c[0] == "get_stock_history"} == {"C", "D"}
    assert manifest(tmp_path)["pending"] == ["A", "B"]
    n = len(late.log)
    assert backfill.run(tmp_path, syms, F(late), max_symbols=2, **QUIET) == 10          # pass 3: the retries
    assert {c[1]["symbol"] for c in late.log[n:] if c[0] == "get_stock_history"} == {"A", "B"}
    assert manifest(tmp_path)["pending"] == ["A", "B"]                                 # no progress: workflow stops
    # the source publishes: the same target completes
    assert backfill.run(tmp_path, syms, F(SyntheticMcp()), **QUIET) == 0
    m = manifest(tmp_path)
    assert m["pending"] == [] and m["no_bar_for_target"] == []


def test_retries_are_oldest_attempt_first(tmp_path):
    syms = ["A", "B", "C"]
    day_before(tmp_path, syms)
    late = SyntheticMcp(holes={(s, LAST) for s in syms})
    for want in (["A"], ["B"], ["C"], ["A"], ["B"]):       # one symbol per pass: fresh ones, then round-robin
        n = len(late.log)
        backfill.run(tmp_path, syms, F(late), max_symbols=1, **QUIET)
        assert [c[1]["symbol"] for c in late.log[n:] if c[0] == "get_stock_history"] == want


def test_failed_symbol_is_retried_after_new_work_and_does_not_block_exit_0(tmp_path):
    syms = ["NOSUCH", "X", "Y"]
    mcp = SyntheticMcp()
    assert backfill.run(tmp_path, syms, F(mcp), max_symbols=2, **QUIET) == 10          # NOSUCH fails, X ok
    n = len(mcp.log)
    assert backfill.run(tmp_path, syms, F(mcp), max_symbols=1, **QUIET) == 10          # Y before the NOSUCH retry
    assert {c[1]["symbol"] for c in mcp.log[n:] if c[0] == "get_stock_history"} == {"Y"}
    assert backfill.run(tmp_path, syms, F(mcp), **QUIET) == 0
    assert manifest(tmp_path)["pending"] == ["NOSUCH"]


def test_no_bar_limit_follows_the_engine_coverage_gate():
    model = json.loads((ENGINE / "config" / "model.json").read_text(encoding="utf-8"))
    assert model["min_store_coverage"] == 0.97
    assert backfill.no_bar_limit(500) == 15 and backfill.no_bar_limit(2) == 1 and backfill.no_bar_limit(0) == 1


# ---------------------------------------------------------------- DATA-01: the 22:00 gate
def man(target, pending=(), no_bar=None, limit=None):
    d = {"target_session": target, "pending": list(pending)}
    if no_bar is not None:
        d.update(no_bar_for_target=list(no_bar), no_bar_limit=limit)
    return d


OK_SUBJECT = "market data VERIFIED-OK run 9"


@pytest.mark.parametrize("manifest_doc,runs,why", [
    (man("2026-12-10", [], ["BRITANNIA"], 15), False, "only a no-bar symbol: done"),
    (man("2026-12-10", ["BRITANNIA"], ["BRITANNIA"], 15), False, "an older manifest shape listing it as pending too"),
    (man("2026-12-10", [], [], 15), False, "nothing pending"),
    (man("2026-12-10", ["NTPC"], ["BRITANNIA"], 15), True, "a real symbol is pending"),
    (man("2026-12-10", ["A", "B"], ["A", "B"], 1), True, "more symbols without a bar than the limit"),
    (man("2026-12-10", [], ["A", "B"], 1), True, "over the limit even if not listed as pending"),
    (man("2026-12-10", ["A"], ["A"], None), True, "no limit recorded: not accepted"),
    (man("2026-12-10", ["A"], ["A"], True), True, "a boolean is not a limit"),
    (man("2026-12-09", [], ["BRITANNIA"], 15), True, "store behind the expected session"),
])
def test_md_backup_treats_only_no_bar_symbols_as_done(manifest_doc, runs, why):
    gate = g.market_data_gate("schedule", g.CRON_MD_BACKUP, manifest_doc, OK_SUBJECT,
                              dt.datetime(2026, 12, 10, 22, 3, tzinfo=g.IST))
    assert gate["run"] is runs, why
    assert gate["reason"].startswith("RUN" if runs else "SKIP")


def test_md_backup_reason_names_the_symbols_without_a_bar():
    done, why = g.market_data_published(man("2026-12-10", [], ["BRITANNIA"], 15), OK_SUBJECT, "2026-12-10")
    assert done and "1 symbol(s) have no bar" in why and "BRITANNIA" in why
    done, why = g.market_data_published(man("2026-12-10", ["A", "B"], ["A", "B"], 1), OK_SUBJECT, "2026-12-10")
    assert not done and "more than the limit (1)" in why


def test_backfill_manifest_and_gate_agree_end_to_end(tmp_path):
    syms = ["X", "Y"]
    day_before(tmp_path, syms)
    backfill.run(tmp_path, syms, F(BondRowOnTarget({("Y", LAST)})), **QUIET)
    done, _ = g.market_data_published(manifest(tmp_path), OK_SUBJECT, LAST)
    assert done


# ---------------------------------------------------------------- DATA-01: workflow pass loop
def pass_loop():
    return MD.split("- name: Backfill / incremental update (NSE official MCP)")[1].split("\n      - name:")[0]


def test_market_data_pass_loop_stops_when_a_pass_makes_no_progress():
    loop = pass_loop()
    assert 'MAX_IDLE_PASSES: "2"' in MD
    assert "m=json.load(open('store/manifest.json')); print(len(m.get('pending') or []) + len(m.get('dividend_pending') or []))" in loop
    assert 'if [ "$left" = "$left_before" ]; then idle=$((idle+1)); else idle=0; fi; left_before=$left' in loop
    assert '[ "$idle" -lt "$MAX_IDLE_PASSES" ] || {' in loop and "no progress in $idle pass(es)" in loop
    # order inside the loop: push the pass, stop unless exit 10, then the no-progress stop, then the time budget
    i = [loop.index(x) for x in ('bash /tmp/push.sh store market-data "market data pass',
                                 '[ "$rc" -eq 10 ] || break', '[ "$idle" -lt "$MAX_IDLE_PASSES" ]',
                                 '[ "$(date +%s)" -lt "$end" ]')]
    assert i == sorted(i)
    assert 'BUDGET_MINUTES: "285"' in MD                     # the time budget stays as the outer limit


# ---------------------------------------------------------------- DATA-17: a refetch merges, never replaces
def test_merge_refetch_keeps_stored_bars_the_source_no_longer_returns():
    bar = lambda d, c: {"date": d, "series": "EQ", "close": c}            # noqa: E731
    old = [bar("2021-12-07", 1.0), bar("2021-12-08", 2.0), bar("2021-12-09", 3.0), bar("2021-12-10", 4.0)]
    new = [bar("2021-12-09", 3.5), bar("2021-12-10", 4.0), bar("2021-12-13", 5.0)]     # the window rolled
    merged, kept = store.merge_refetch(old, new)
    assert [(b["date"], b["close"]) for b in merged] == [("2021-12-07", 1.0), ("2021-12-08", 2.0), ("2021-12-09", 3.5),
                                                         ("2021-12-10", 4.0), ("2021-12-13", 5.0)]
    assert kept == 2
    assert store.merge_refetch([], new) == (new, 0) and store.merge_refetch(old, []) == (old, 4)


class RollingWindow(SyntheticMcp):
    """The source's history starts later than the store's oldest bars (NSE MCP cache from 2021-12-09, store
    2021-12-07), and one stored close was revised."""

    def __init__(self, window_start, **kw):
        super().__init__(**kw)
        self.window_start = window_start

    def call(self, tool, a):
        out = super().call(tool, a)
        if tool in ("get_stock_history", "get_index_history"):
            out["data"] = [r for r in out["data"] if dt.date.fromisoformat(r["date"]) >= self.window_start]
        return out


def test_revision_refetch_never_drops_the_oldest_stored_bars(tmp_path):
    backfill.run(tmp_path, ["Y"], F(SyntheticMcp(last=dt.date(2026, 11, 27))), **QUIET)
    old = store.read_bars(store.raw_path(tmp_path, "Y"))
    cut = dt.date(2022, 1, 3)
    older = [b for b in old if b["date"] < cut.isoformat()]
    assert len(older) > 10
    mcp = RollingWindow(cut, last=LAST, revise=("Y", dt.date(2026, 11, 27)))
    backfill.run(tmp_path, ["Y"], F(mcp), **QUIET)
    new = store.read_bars(store.raw_path(tmp_path, "Y"))
    e = manifest(tmp_path)["symbols"]["Y"]
    assert any("REVISION" in n for n in e["notes"]) and any(n.startswith("REFETCH_MERGED") for n in e["notes"])
    assert new[:len(older)] == older                                  # before the fix: these were deleted
    assert e["first_date"] == old[0]["date"] and e["last_date"] == LAST.isoformat()
    revised = next(b for b in new if b["date"] == "2026-11-27")
    assert revised["close"] == pytest.approx(next(b for b in old if b["date"] == "2026-11-27")["close"] + 1.0)


def test_engine_status_shows_the_symbols_without_a_bar(tmp_path):
    """The engine copies the count into pipeline_status; its own coverage gate still decides about new buys."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from decision_helpers import env, run
    import validate_latest_json as vlj
    e = env(tmp_path)
    mf = Path(e["store"]) / "manifest.json"
    m = json.loads(mf.read_text())
    m["no_bar_for_target"], m["no_bar_limit"] = ["SYN001"], 4
    mf.write_text(json.dumps(m))
    doc = run(e)["doc"]
    assert vlj.validate(doc, require_version="2.1") == []
    st = doc["pipeline_status"]["sources"]["market_data_store"]
    assert st["no_bar_for_target"] == 1 and st["status"] == "ok" and st["min_coverage_share"] == 0.97


# ---------------------------------------------------------------- G044 (B2-3): the demerger price-factor cure
from universe import ca_overrides  # noqa: E402

# The TATAMOTORS -> TMPV demerger of 2025-10-14 (NSE official MCP, nse-bhavcopy, read by the lead 13 Dec 2026):
# T-1 close 2025-10-13 660.75; ex-date open 2025-10-14 400.0 (prevClose 660.75); factor 400.0 / 660.75 = 0.605373.
# The bars around it below are a SYNTHETIC fixture (only these three numbers are real).
TMPV_ROW = {"symbol": "TMPV", "event": "DEMERGER_PRICE_FACTOR", "ex_date": "2025-10-14", "factor": 0.605373,
            "t1_close": 660.75, "ex_open": 400.0, "source_url": "https://mcp.nseindia.in/bhavcopy/cm/mcp",
            "checked_on": "2026-12-13", "reviewer_note": "test row (fixture)"}
DEMERGER_EVENT = {"exDate": "2025-10-14", "actionType": "OTHER", "purpose": "Demerger", "adjustmentFactor": 1.0}


def _tmpv_raw():
    days = ["2025-10-08", "2025-10-09", "2025-10-10", "2025-10-13", "2025-10-14", "2025-10-15", "2025-10-16"]
    closes = [655.0, 658.0, 662.0, 660.75, 402.0, 405.0, 407.0]
    out, prev = [], 650.0
    for d, c in zip(days, closes):
        o = 400.0 if d == "2025-10-14" else c
        out.append({"date": d, "series": "EQ", "open": o, "high": max(o, c) + 1, "low": min(o, c) - 1, "close": c,
                    "prev_close": prev, "volume": 5000.0, "traded_value": c * 5000.0})
        prev = c
    return out


def _adjusted_tmpv(tmp_path, monkeypatch, rows):
    monkeypatch.setattr(backfill, "_OVERRIDES", {"accepted": {"TMPV": rows} if rows else {}, "rejected": []})
    raw = _tmpv_raw()
    entry, ca = {}, {"checked_from": raw[0]["date"], "checked_to": raw[-1]["date"], "source": "test"}
    backfill._adjusted(tmp_path, "TMPV", raw, [dict(DEMERGER_EVENT)], entry, ca, raw[-1]["date"])
    return entry, raw


def test_demerger_price_factor_row_adjusts_series(tmp_path, monkeypatch):
    """G044: a reviewed DEMERGER_PRICE_FACTOR row is accepted, the store checks it against the ex-date open / T-1
    close (within 0.5%), multiplies every pre-ex open / high / low / close by it (adjusted 2025-10-13 close =
    660.75 x 0.605373), never touches the volume, and the DEMERGER_UNADJUSTED flag gives way to DEMERGER_ADJUSTED."""
    assert ca_overrides.check_row(TMPV_ROW, dt.date(2026, 12, 13)) is None
    entry, raw = _adjusted_tmpv(tmp_path, monkeypatch, [TMPV_ROW])
    ca = entry["corporate_actions"]
    assert ca["overrides"][0]["status"] == "APPLIED", ca["overrides"]
    assert ca["price_factors"] == [{"exDate": "2025-10-14", "actionType": "DEMERGER_PRICE_FACTOR",
                                    "factor": 0.605373}]
    adj = {b["date"]: b for b in store.read_bars(store.adj_path(tmp_path, "TMPV"))}
    assert adj["2025-10-13"]["close"] == pytest.approx(660.75 * 0.605373, abs=1e-6)
    assert adj["2025-10-13"]["open"] == pytest.approx(660.75 * 0.605373, abs=1e-6)
    assert adj["2025-10-13"]["high"] == pytest.approx(661.75 * 0.605373, abs=1e-6)
    assert adj["2025-10-14"]["close"] == 402.0 and adj["2025-10-14"]["adj_factor"] == 1.0
    raw_by = {b["date"]: b for b in raw}
    for d, b in adj.items():                                    # pre-ex volume unchanged after the factor row
        assert b["volume"] == raw_by[d]["volume"], d
    assert adj["2025-10-13"]["adj_factor"] == pytest.approx(0.605373)
    assert "DEMERGER_ADJUSTED 2025-10-14" in entry["flags"]
    assert not any(f.startswith("DEMERGER_UNADJUSTED") for f in entry["flags"])


def test_demerger_price_factor_row_contradicted_by_the_open_is_not_applied(tmp_path, monkeypatch):
    """G044 fail closed: a factor more than 0.5% away from ex-date open / T-1 close changes nothing - the series
    stays unadjusted and keeps its DEMERGER_UNADJUSTED flag (the B1 gate stays shut)."""
    bad = dict(TMPV_ROW, factor=0.62, ex_open=409.665)               # 409.665 / 660.75 = 0.62, 2.4% off the open
    assert ca_overrides.check_row(bad, dt.date(2026, 12, 13)) is None
    entry, raw = _adjusted_tmpv(tmp_path, monkeypatch, [bad])
    line = entry["corporate_actions"]["overrides"][0]
    assert line["status"] == "NOT_APPLIED" and "0.5%" in line["detail"]
    adj = {b["date"]: b for b in store.read_bars(store.adj_path(tmp_path, "TMPV"))}
    assert adj["2025-10-13"]["close"] == 660.75
    assert "DEMERGER_UNADJUSTED 2025-10-14" in entry["flags"]


@pytest.mark.parametrize("change, why", [
    ({"factor": 1.2}, "between 0 and 1"),
    ({"factor": 0.5}, "ex_open / t1_close"),
    ({"t1_close": None}, "t1_close"),
])
def test_bad_demerger_price_factor_row_is_rejected(tmp_path, change, why):
    p = tmp_path / "o.json"
    p.write_text(json.dumps({"rows": [dict(TMPV_ROW, **change)]}), encoding="utf-8")
    doc = ca_overrides.load(p, today=dt.date(2026, 12, 13))
    assert doc["accepted"] == {} and why in doc["rejected"][0]["reason"]


def test_demerger_cost_split_row_stays_unreviewed_and_never_reaches_the_store():
    """G044: the TATAMOTORS / TMPV tax cost split is a separate DEMERGER_COST_SPLIT row, NOT VERIFIED (no ratio
    typed until the company's own letter is read); the store never applies it."""
    doc = ca_overrides.load()                                    # today's rules on today's file: a row added later is no fault (P8-1)
    assert doc["rejected"] == []
    (split,) = doc["cost_splits"]["TMPV"]
    assert split["status"] == "NOT_VERIFIED" and split.get("parent_cost_share") is None
    assert all(r["event"] != "DEMERGER_COST_SPLIT" for rows in doc["accepted"].values() for r in rows)
    rows = {(s, r["ex_date"]): r for s, rs in doc["accepted"].items() for r in rs}
    want = {("VEDL", "2026-04-30"): (0.374224, 773.6, 289.5), ("HINDUNILVR", "2025-12-05"): (0.983673, 2462.2, 2422.0),
            ("HEGAM", "2026-09-07"): (0.35702, 728.25, 260.0), ("TMPV", "2025-10-14"): (0.605373, 660.75, 400.0)}
    for k, (f, c, o) in want.items():
        r = rows[k]
        assert r["event"] == "DEMERGER_PRICE_FACTOR" and (r["factor"], r["t1_close"], r["ex_open"]) == (f, c, o), k
        assert r["checked_on"] == "2026-12-13" and r["nse_record"] and r["price_record"], k
