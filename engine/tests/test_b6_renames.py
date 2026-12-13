"""Batch 6, step 6.1 (audit DATA-02): reviewed symbol renames and the stitch of the old symbol's history.

Offline. RenameMcp is a SYNTHETIC stand-in for NSE's MCP endpoint (never market evidence): OLDS trades until
RENAME_LAST, NEWS from the next session with prev close = OLDS's last close."""
import datetime as dt
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from universe import backfill, renames, store  # noqa: E402
from test_universe_store import LAST, SyntheticMcp, manifest, weekdays  # noqa: E402

QUIET = dict(log=lambda *_: None)
RENAME_LAST, RENAME_FIRST = dt.date(2025, 4, 8), dt.date(2025, 4, 9)        # Tuesday -> Wednesday
SPLIT_OLD = dt.date(2023, 6, 1)                                                  # SYNTHETIC split in the old span


def price(d):
    return round(200.0 + (d - dt.date(2021, 1, 1)).days * 0.02, 2)


ROW = {"new": "NEWS", "old": "OLDS", "last_old_session": RENAME_LAST.isoformat(),
       "first_new_session": RENAME_FIRST.isoformat(), "old_last_close": price(RENAME_LAST),
       "new_first_prev_close": price(RENAME_LAST), "checked_on": "2026-12-10", "basis": "synthetic"}


class RenameMcp(SyntheticMcp):
    def __init__(self, break_price=False, split_both=False, **kw):
        super().__init__(**kw)
        self.break_price, self.split_both = break_price, split_both

    def call(self, tool, a):
        if tool == "get_stock_history" and a["symbol"] in ("OLDS", "NEWS"):
            self.log.append((tool, dict(a)))
            end = self.last if a["endDate"] == "today" else min(dt.date.fromisoformat(a["endDate"]), self.last)
            start = backfill.months_back(end, a["months"])
            lo, hi = (dt.date(2021, 1, 1), RENAME_LAST) if a["symbol"] == "OLDS" else (RENAME_FIRST, self.last)
            rows = []
            for d in weekdays(max(start + dt.timedelta(days=1), lo), min(end, hi)):
                c = price(d)
                prev = price(d - dt.timedelta(days=1 if d.weekday() else 3))
                if a["symbol"] == "NEWS" and d == RENAME_FIRST and self.break_price:
                    prev += 5.0
                rows.append({"symbol": a["symbol"], "series": "EQ", "open": c, "high": c, "low": c, "close": c,
                             "prevClose": prev, "volume": 1000, "totalTradedValue": c * 1000,
                             "date": d.isoformat()})
            if not rows:
                from sources.nse_mcp import SourceDataError
                raise SourceDataError(f"no data for {a['symbol']}")
            return {"data": rows, "next_end_date": start.isoformat()}
        if tool == "get_corporate_actions" and a["symbol"] in ("OLDS", "NEWS"):
            self.log.append((tool, dict(a)))
            acts = []
            if self.split_both and a["fromDate"] <= SPLIT_OLD.isoformat() <= a["toDate"]:
                acts.append({"exDate": SPLIT_OLD.isoformat(), "actionType": "SPLIT", "purpose": "Split 10 to 5",
                             "adjustmentFactor": 0.5})
            return {"symbol": a["symbol"], "actions": acts}
        return super().call(tool, a)


def write_cfg(tmp_path, rows, tol=0.01):
    p = tmp_path / "symbol_renames.json"
    p.write_text(json.dumps({"tolerance_inr": tol, "renames": rows}), encoding="utf-8")
    return p


def use_renames(monkeypatch, tmp_path, rows):
    monkeypatch.setattr(backfill, "_RENAMES", renames.load(write_cfg(tmp_path, rows)))


def F(mcp):
    return backfill.Fetcher(mcp, pause=0)


# ---------------------------------------------------------------- the reviewed file
def test_repo_rename_file_rows_are_all_accepted():
    got = renames.load()
    assert not got["rejected"], got["rejected"]
    assert set(got["accepted"]) >= {"ETERNAL", "LTM", "ICICILIFE"}
    for r in got["accepted"].values():
        assert r["old_last_close"] == r["new_first_prev_close"] and r.get("basis") and r.get("checked_on")


def test_row_rejected_on_price_break_gap_or_duplicates(tmp_path):
    bad_price = dict(ROW, new="A1", old="B1", new_first_prev_close=ROW["old_last_close"] + 1)
    gap = dict(ROW, new="A2", old="B2", first_new_session="2026-03-12", last_old_session="2026-03-10")
    dup1, dup2 = dict(ROW, new="A3", old="B3"), dict(ROW, new="A3", old="B4")
    got = renames.load(write_cfg(tmp_path, [bad_price, gap, dup1, dup2]))
    reasons = {x["row"]["new"] + x["row"]["old"]: x["reason"] for x in got["rejected"]}
    assert got["accepted"] == {}
    assert "price break" in reasons["A1B1"]
    assert "trading session" in reasons["A2B2"]
    assert "more than one row" in reasons["A3B3"] and "more than one row" in reasons["A3B4"]


def test_holiday_and_weekend_gaps_are_consecutive_but_unknown_years_fail_closed():
    hol, years = {"2026-01-26"}, {2026}
    assert renames.sessions_between("2026-01-23", "2026-01-27", hol, years) == (0, 0)   # Fri -> Tue over R-Day
    assert renames.sessions_between("2024-05-02", "2024-05-06", set(), {2026}) == (0, 1)  # Friday 3 May unknown
    row = dict(ROW, last_old_session="2024-05-02", first_new_session="2024-05-06")
    assert "cannot prove" in renames.check_row(row, 0.01, hol, years)


# ---------------------------------------------------------------- stitch on fetched bars
def bars(sym, a, b, break_price=False):
    out = []
    for d in weekdays(a, b):
        prev = price(d - dt.timedelta(days=1 if d.weekday() else 3))
        if break_price and sym == "NEWS" and d == RENAME_FIRST:
            prev += 5
        out.append({"date": d.isoformat(), "series": "EQ", "close": price(d), "prev_close": prev})
    return out


def test_stitch_joins_with_no_gap_and_no_price_jump():
    old = bars("OLDS", dt.date(2025, 3, 1), RENAME_LAST)
    new = bars("NEWS", RENAME_FIRST, dt.date(2025, 5, 1))
    merged, why = renames.stitch(old, new, ROW)
    assert why is None
    dates = [b["date"] for b in merged]
    assert dates == sorted(set(dates)) and dates[0] == old[0]["date"] and dates[-1] == new[-1]["date"]
    i = dates.index(RENAME_FIRST.isoformat())
    assert merged[i]["prev_close"] == merged[i - 1]["close"]


def test_stitch_refuses_a_price_break_or_wrong_end_date():
    old = bars("OLDS", dt.date(2025, 3, 1), RENAME_LAST)
    new = bars("NEWS", RENAME_FIRST, dt.date(2025, 5, 1), break_price=True)
    merged, why = renames.stitch(old, new, ROW)
    assert "price break" in why and merged == new
    short = [b for b in old if b["date"] < "2025-04-08"]
    merged, why = renames.stitch(short, bars("NEWS", RENAME_FIRST, dt.date(2025, 5, 1)), ROW)
    assert "ends 2025-04-07" in why


# ---------------------------------------------------------------- the nightly backfill
def test_backfill_stitches_once_and_is_idempotent(tmp_path, monkeypatch):
    use_renames(monkeypatch, tmp_path, [ROW])
    st = tmp_path / "store"
    st.mkdir()
    assert backfill.run(st, ["NEWS"], F(RenameMcp()), **QUIET) == 0
    e = manifest(st)["symbols"]["NEWS"]
    raw = store.read_bars(store.raw_path(st, "NEWS"))
    start = backfill.months_back(LAST, backfill.HISTORY_MONTHS).isoformat()
    assert e["stitched_from"]["old"] == "OLDS" and e["first_date"] <= "2021-12-10"
    assert e["history_starts_late"] is False and raw[0]["date"] >= start
    i = [b["date"] for b in raw].index(RENAME_FIRST.isoformat())
    assert raw[i]["prev_close"] == raw[i - 1]["close"]
    assert e["corporate_actions"].get("also_checked_old_symbol") == "OLDS"
    mcp = RenameMcp()
    assert backfill.run(st, ["NEWS"], F(mcp), **QUIET) == 0                 # complete: no new history call
    assert not [x for x in mcp.log if x[0] == "get_stock_history" and x[1]["symbol"] == "OLDS"]
    assert store.read_bars(store.raw_path(st, "NEWS")) == raw


def test_backfill_keeps_the_new_history_when_the_stitch_fails(tmp_path, monkeypatch):
    use_renames(monkeypatch, tmp_path, [ROW])
    st = tmp_path / "store"
    st.mkdir()
    backfill.run(st, ["NEWS"], F(RenameMcp(break_price=True)), **QUIET)
    e = manifest(st)["symbols"]["NEWS"]
    assert e["status"] == "ok" and e["stitched_from"] is None and "price break" in e["stitch_error"]
    assert e["first_date"] == RENAME_FIRST.isoformat() and e["history_starts_late"] is True
    mcp = RenameMcp(break_price=True)
    backfill.run(st, ["NEWS"], F(mcp), **QUIET)                              # same target: not tried again
    assert not [x for x in mcp.log if x[0] == "get_stock_history" and x[1]["symbol"] == "OLDS"]


def test_a_rejected_row_never_stitches(tmp_path, monkeypatch):
    use_renames(monkeypatch, tmp_path, [dict(ROW, new_first_prev_close=ROW["old_last_close"] + 9)])
    st = tmp_path / "store"
    st.mkdir()
    mcp = RenameMcp()
    backfill.run(st, ["NEWS"], F(mcp), **QUIET)
    assert not [x for x in mcp.log if x[0] == "get_stock_history" and x[1]["symbol"] == "OLDS"]
    assert "stitched_from" not in manifest(st)["symbols"]["NEWS"]


def test_an_event_listed_under_both_symbols_is_applied_once(tmp_path, monkeypatch):
    use_renames(monkeypatch, tmp_path, [ROW])
    st = tmp_path / "store"
    st.mkdir()
    backfill.run(st, ["NEWS"], F(RenameMcp(split_both=True)), **QUIET)
    e = manifest(st)["symbols"]["NEWS"]
    ca = e["corporate_actions"]
    events = ca.get("split_bonus_events", []) + ca.get("applied", [])
    assert sum(1 for x in ca.get("split_bonus_events", []) if x.get("exDate") == SPLIT_OLD.isoformat()) <= 1
    assert sum(1 for x in ca.get("applied", []) if x.get("exDate") == SPLIT_OLD.isoformat()) <= 1
    assert events, "the split must be seen once"


def test_a_complete_store_gets_the_stitch_when_the_row_is_added_later(tmp_path, monkeypatch):
    """The live case of 10 Dec 2026: the store was already complete for the target when the rename file
    arrived, and run() skipped the symbol before update_symbol - no stitch. A pending stitch must not count
    as complete."""
    st = tmp_path / "store"
    st.mkdir()
    use_renames(monkeypatch, tmp_path, [])
    assert backfill.run(st, ["NEWS"], F(RenameMcp()), **QUIET) == 0
    e = manifest(st)["symbols"]["NEWS"]
    assert e["first_date"] == RENAME_FIRST.isoformat() and "stitched_from" not in e
    use_renames(monkeypatch, tmp_path, [ROW])
    mcp = RenameMcp()
    assert backfill.run(st, ["NEWS"], F(mcp), **QUIET) == 0
    e = manifest(st)["symbols"]["NEWS"]
    assert e["stitched_from"]["old"] == "OLDS" and e["history_starts_late"] is False
    assert [x for x in mcp.log if x[0] == "get_stock_history" and x[1]["symbol"] == "OLDS"]


def test_stitch_refuses_a_boundary_jump_above_10_percent():
    """Plan v2 C2 (10 Dec 2026): prev_close matches, but the first new close is >10% away -> fail-closed."""
    old = bars("OLDS", dt.date(2025, 3, 1), RENAME_LAST)
    new = bars("NEWS", RENAME_FIRST, dt.date(2025, 5, 1))
    i = [b["date"] for b in new].index(RENAME_FIRST.isoformat())
    new[i] = dict(new[i], close=round(new[i]["prev_close"] * 1.11, 2))
    merged, why = renames.stitch(old, new, ROW)
    assert "boundary jump" in why and merged == new
    new[i] = dict(new[i], close=round(new[i]["prev_close"] * 1.09, 2))       # 9% is a normal day: stitched
    merged, why = renames.stitch(old, new, ROW)
    assert why is None


# ---------------------------------------------------------------- G044 (B2-3): TATAMOTORS -> TMPV
def test_tatamotors_tmpv_join():
    """G044 / AB6-1: the reviewed TATAMOTORS -> TMPV rename row (NSE bhavcopy read 13 Dec 2026: TATAMOTORS last bar
    2025-10-23 close 405.85; TMPV first bar 2025-10-24 prevClose 405.85, close 403.3) is accepted and stitches;
    TMPV is no longer in the not-joined list."""
    got = renames.load()
    row = got["accepted"]["TMPV"]
    assert (row["old"], row["last_old_session"], row["first_new_session"]) == ("TATAMOTORS", "2025-10-23", "2025-10-24")
    assert row["old_last_close"] == row["new_first_prev_close"] == 405.85
    doc = json.loads(renames.RENAMES_FILE.read_text(encoding="utf-8"))
    assert "TMPV" not in {r["new"] for r in doc.get("not_joined") or []}
    old = [{"date": "2025-10-21", "series": "EQ", "close": 401.85, "prev_close": 399.75},   # fixture around the
           {"date": "2025-10-23", "series": "EQ", "close": 405.85, "prev_close": 401.85}]  # real boundary bars
    new = [{"date": "2025-10-24", "series": "EQ", "close": 403.3, "prev_close": 405.85}]
    merged, why = renames.stitch(old, new, row)
    assert why is None and [b["date"] for b in merged] == ["2025-10-21", "2025-10-23", "2025-10-24"]
