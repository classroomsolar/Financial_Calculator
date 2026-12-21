"""G271 (AR-D39, D145): the market-data spot check draws only inside NSE's lookup window, and a None /
unreadable answer is UNVERIFIABLE (a replacement is drawn), never a price mismatch.

Offline. Every price here is SYNTHETIC (made up); the NSE lookup (get_ltp_by_date) is a fake. Never market
evidence. Background: on Fri 18 Dec 2026 all four market-data slots failed on 'SPOT_CHECK_MISMATCH APARINDS
2021-12-13: stored 721.45 vs NSE None' because get_ltp_by_date serves only a rolling ~5-year window."""
import datetime as dt
import hashlib
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sources.nse_mcp import McpError  # noqa: E402
from universe import backfill, store  # noqa: E402

TARGET = "2026-12-18"
NSE_WINDOW_FROM = "2021-12-18"       # the fake lookup answers None before this date (~5 years, like NSE on 18 Dec)
N_SYMS = 20


def px(sym: str, d: str) -> float:
    """SYNTHETIC close for a symbol and date."""
    return round(100.0 + int(sym[1:]) + (dt.date.fromisoformat(d) - dt.date(2021, 1, 1)).days * 0.01, 2)


def _weekdays(a: dt.date, b: dt.date, step: int = 1):
    d = a
    while d <= b:
        if d.weekday() < 5:
            yield d.isoformat()
        d += dt.timedelta(days=step)


def _write(st: Path, sym: str, dates: list[str]) -> None:
    bars = [{"date": d, "series": "EQ", "open": px(sym, d), "high": px(sym, d), "low": px(sym, d),
             "close": px(sym, d), "prev_close": px(sym, d), "volume": 1.0, "traded_value": 1.0} for d in dates]
    store.write_gz(store.raw_path(st, sym), store.to_csv_bytes(bars, store.RAW_COLUMNS))


def _store(st: Path, old_heavy: bool = True) -> dict:
    """20 SYNTHETIC symbols. old_heavy: each has 30 bars older than NSE's window (Jun-Dec 2021) and 10 inside it,
    so the OLD draw over all bars almost surely picks an old bar; else every bar is inside the window."""
    syms = [f"S{i:02d}" for i in range(N_SYMS)]
    for s in syms:
        recent = list(_weekdays(dt.date(2025, 1, 6), dt.date(2025, 1, 17)))            # 10 bars, inside
        old = list(_weekdays(dt.date(2021, 6, 1), dt.date(2021, 7, 13)))[:30] if old_heavy else []
        _write(st, s, old + recent)
    return {"target_session": TARGET, "symbols": {s: {"status": "ok"} for s in syms}}


class FakeNse:
    """SYNTHETIC get_ltp_by_date: the stored close inside the window, None before it (like NSE's rolling window).
    wrong: symbols answered 1.00 off; none_for: (sym, date) pairs answered None; raise_all: every call raises."""

    def __init__(self, wrong=(), none_for=(), all_none=False, raise_all=False):
        self.wrong, self.none_for, self.all_none, self.raise_all = set(wrong), set(none_for), all_none, raise_all
        self.asked = []

    def call(self, tool, a):
        assert tool == "get_ltp_by_date"
        self.asked.append((a["symbol"], a["date"]))
        if self.raise_all:
            raise McpError("HTTP 503")
        if self.all_none or a["date"] < NSE_WINDOW_FROM or (a["symbol"], a["date"]) in self.none_for:
            return None
        return px(a["symbol"], a["date"]) + (1.0 if a["symbol"] in self.wrong else 0.0)


def _old_draw(st: Path, man: dict, n: int, seed: str) -> list[tuple[str, str]]:
    """The draw of main 6e319fd (before G271), copied here: sample n symbols, then one bar of ALL stored bars each."""
    rng = random.Random(int(hashlib.sha256(seed.encode()).hexdigest(), 16))
    syms = sorted(s for s, e in man["symbols"].items() if e.get("status") == "ok")
    out = []
    for sym in rng.sample(syms, min(n, len(syms))):
        out.append((sym, rng.choice(store.read_bars(store.raw_path(st, sym)))["date"]))
    return out


def _report(st: Path, man: dict, fake: FakeNse, n: int = N_SYMS) -> dict:
    rows = backfill.spot_checks(st, man, fake, n, TARGET)
    return {"symbols_missing_or_failed": [], "spot_checks": backfill.spot_check_summary(rows, n)}


# (a) ------------------------------------------------------------------------------------------------------------
def test_out_of_window_bar_is_never_drawn_and_the_check_passes(tmp_path):
    man = _store(tmp_path)
    assert any(d < NSE_WINDOW_FROM for _, d in _old_draw(tmp_path, man, N_SYMS, TARGET))   # old code drew one
    fake = FakeNse()
    rep = _report(tmp_path, man, fake)
    assert backfill.verify_failures(rep) == []
    window_from = backfill.months_back(dt.date.fromisoformat(TARGET), backfill.SPOT_CHECK_WINDOW_MONTHS).isoformat()
    assert all(d >= window_from for _, d in fake.asked)                  # nothing older than the window is asked
    assert window_from > NSE_WINDOW_FROM                                 # the window sits inside NSE's ~5 years
    sc = rep["spot_checks"]
    assert sc["window_from"] == window_from and sc["matches"] == N_SYMS and sc["unverifiable"] == []


def test_none_inside_window_is_unverifiable_replaced_and_reported(tmp_path):
    man = _store(tmp_path, old_heavy=False)
    first = _old_draw(tmp_path, man, N_SYMS, TARGET)[0]                   # in-window draw = old draw
    fake = FakeNse(none_for={first})
    rep = _report(tmp_path, man, fake)
    assert backfill.verify_failures(rep) == []                           # one None of 20: a replacement, no failure
    sc = rep["spot_checks"]
    assert sc["unverifiable"] == [f"{first[0]} {first[1]}"]              # shown in the run log
    assert sc["replacements"] == 1 and sc["verified"] == N_SYMS and sc["unverifiable_end"] == 0
    bad = next(r for r in sc["rows"] if (r["symbol"], r["date"]) == first)
    assert bad["status"] == "UNVERIFIABLE" and bad["match"] is False
    repl = [r for r in sc["rows"] if r.get("replaces")]
    assert len(repl) == 1 and repl[0]["replaces"] == f"{first[0]} {first[1]}" and repl[0]["status"] == "MATCH"
    assert (repl[0]["symbol"], repl[0]["date"]) not in set(_old_draw(tmp_path, man, N_SYMS, TARGET))


# (b) ------------------------------------------------------------------------------------------------------------
def test_one_real_price_difference_still_fails(tmp_path):
    man = _store(tmp_path)
    rep = _report(tmp_path, man, FakeNse(wrong={"S07"}))
    out = backfill.verify_failures(rep)
    assert len(out) == 1 and out[0].startswith("SPOT_CHECK_MISMATCH S07 ")   # only the real difference, no None
    assert "vs NSE" in out[0]


# (c) ------------------------------------------------------------------------------------------------------------
def test_too_many_unverifiable_fails_with_the_unverifiable_reason(tmp_path):
    man = _store(tmp_path)
    for fake in (FakeNse(all_none=True), FakeNse(raise_all=True)):
        rep = _report(tmp_path, man, fake)
        out = backfill.verify_failures(rep)
        assert not any(o.startswith("SPOT_CHECK_MISMATCH") for o in out)
        assert len(out) == 1 and out[0].startswith("SPOT_CHECK_UNVERIFIABLE "), out
        sc = rep["spot_checks"]
        assert sc["replacements"] == backfill.SPOT_CHECK_MAX_REPLACEMENTS
        assert len(fake.asked) == N_SYMS + backfill.SPOT_CHECK_MAX_REPLACEMENTS        # calls are capped


def test_unverifiable_share_threshold(tmp_path):
    """At most SPOT_CHECK_MAX_UNVERIFIABLE_SHARE of the planned checks may end without an NSE answer."""
    lim = int(backfill.SPOT_CHECK_MAX_UNVERIFIABLE_SHARE * 20)
    rows = [{"symbol": f"A{i}", "date": "2026-01-02", "status": "MATCH", "match": True} for i in range(20 - lim)]
    rows += [{"symbol": f"B{i}", "date": "2026-01-02", "status": "UNVERIFIABLE", "match": False}
             for i in range(lim)]
    ok = {"symbols_missing_or_failed": [], "spot_checks": backfill.spot_check_summary(rows, 20)}
    assert backfill.verify_failures(ok) == []
    rows[0] = {"symbol": "A0", "date": "2026-01-02", "status": "UNVERIFIABLE", "match": False}
    bad = {"symbols_missing_or_failed": [], "spot_checks": backfill.spot_check_summary(rows, 20)}
    assert backfill.verify_failures(bad)[0].startswith(f"SPOT_CHECK_UNVERIFIABLE {lim + 1} of 20")


# (d) ------------------------------------------------------------------------------------------------------------
def test_in_window_draw_is_unchanged(tmp_path):
    """Regression guard: when every bar is inside the window the seeded draw is the same as before G271
    (this test passes on the old code by design; it must keep passing after the fix)."""
    man = _store(tmp_path, old_heavy=False)
    for seed_target in (TARGET, "2026-12-21", "2026-12-24"):
        man["target_session"] = seed_target
        fake = FakeNse()
        rows = backfill.spot_checks(tmp_path, man, fake, N_SYMS, seed_target)
        assert [(r["symbol"], r["date"]) for r in rows] == _old_draw(tmp_path, man, N_SYMS, seed_target)
    for n in (1, 5):
        rows = backfill.spot_checks(tmp_path, man, FakeNse(), n, TARGET)
        man["target_session"] = TARGET
        assert [(r["symbol"], r["date"]) for r in rows] == _old_draw(tmp_path, man, n, TARGET)


# 07-3 ---------------------------------------------------------------------------------------------------------
def test_dates_filled_from_the_pc_files_are_never_drawn(tmp_path):
    """07-3 (audit 22 Dec 2026): NSE's MCP holds a BOND row on the sessions pc_backfill.py fills, so its lookup answers
    the bond price there (NTPC 2023-03-15 -> 1240.0). Those bars were checked against NSE's own bhavcopy file."""
    man = _store(tmp_path, old_heavy=False)
    days = [b["date"] for b in store.read_bars(store.raw_path(tmp_path, "S00"))]
    filled = days[:8]
    for e in man["symbols"].values():
        e["pc_backfill"] = {"dates": filled + ["2021-06-01"]}

    class Bond(FakeNse):
        def call(self, tool, a):
            v = super().call(tool, a)
            return 1240.0 if a["date"] in filled else v
    for seed in (TARGET, TARGET + ":2", TARGET + ":3"):
        fake = Bond()
        rows = backfill.spot_checks(tmp_path, man, fake, N_SYMS, seed)
        assert len(rows) == N_SYMS and not {d for _, d in fake.asked} & set(filled) and all(r["match"] for r in rows)
    man["symbols"]["S01"]["pc_backfill"] = {"dates": days}                 # nothing left to draw: no guess, a replacement
    fake = Bond()
    backfill.spot_checks(tmp_path, man, fake, N_SYMS, TARGET)
    assert fake.asked and not {d for _, d in fake.asked} & set(filled)
    assert backfill.pc_filled_in_window(man, TARGET) == 19 * 8 + 10


# CLI log ----------------------------------------------------------------------------------------------------
def test_verify_output_lists_unverifiable_pairs(tmp_path, monkeypatch, capsys):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_universe_store as tus

    class NoS1(tus.SyntheticMcp):               # SYNTHETIC: the lookup answers None for every S1 date
        def call(self, tool, a):
            if tool == "get_ltp_by_date" and a["symbol"] == "S1":
                return None
            return super().call(tool, a)
    syms = ["X", "S1", "S2", "S3", "S4"]         # --checks 5: every symbol is drawn, S1 among them
    assert tus._verify_cli(tmp_path, monkeypatch, NoS1(), syms) == 0
    out = capsys.readouterr().out
    doc = json.loads(out[out.index("{"):out.rindex("}") + 1])
    assert doc["verify_failures"] == []
    assert doc["spot_checks_unverifiable"] and all(p.startswith("S1 ") for p in doc["spot_checks_unverifiable"])
