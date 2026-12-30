"""Batch 6C part A - store repairs (steps 6.2, 6.3, 6.4). Offline tests, no network.

Every price below is a SYNTHETIC test bar (labelled), never a real price. Symbol names (KENNAMET, KIRLFER,
CONCORDBIO, NSLNISP, TVSMOTOR) only name the real case each test stands for; their numbers are invented.
"""
import datetime as dt
import json
from pathlib import Path

import pytest

from sources.nse_mcp import SourceDataError
from universe import backfill, ca_overrides, membership_check as mc, past_members as pm, store

TARGET = "2026-12-08"


def weekdays(a, z):
    d, out = dt.date.fromisoformat(a), []
    while d <= dt.date.fromisoformat(z):
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def chain(days, start=100.0, step=1.0, series="EQ"):
    """SYNTHETIC store bars whose prev_close is the previous bar's close (a stock that traded every listed day)."""
    out, prev = [], start - step
    for i, d in enumerate(days):
        c = round(start + step * (i % 9), 2)
        out.append({"date": d, "series": series, "open": c, "high": c + 1, "low": c - 1, "close": c,
                    "prev_close": prev, "volume": 1000.0, "traded_value": 100000.0})
        prev = c
    return out


# ------------------------------------------------------------------ 6.2 gap check (DATA-04, DATA-03)
def test_a_session_without_a_trade_is_not_a_gap():
    cal = weekdays("2024-01-01", "2024-01-31")
    bars = chain(cal)
    hole = bars[10:13]
    kept = bars[:10] + bars[13:]
    kept[10] = dict(kept[10], prev_close=kept[9]["close"])        # SYNTHETIC: nothing traded in the hole
    g = store.gaps([b["date"] for b in kept], cal, bars=kept)
    assert g["missing_sessions"] == 0 and g["not_traded_sessions"] == 3
    assert g["not_traded_ranges"] == [[hole[0]["date"], hole[-1]["date"]]]
    assert store.gaps([b["date"] for b in kept], cal)["missing_sessions"] == 3      # the old rule counted 3


def test_a_lost_bar_is_proven_by_the_next_bars_previous_close():
    cal = weekdays("2024-01-01", "2024-01-31")
    bars = chain(cal)
    kept = bars[:10] + bars[13:]                                  # prev_close of bar 13 = close of the lost bar 12
    g = store.gaps([b["date"] for b in kept], cal, bars=kept)
    assert g["missing_sessions"] == 3 and g["not_traded_sessions"] == 0 and g["unproven_missing_sessions"] == 0


def test_unknown_previous_close_counts_as_missing_fail_closed():
    cal = weekdays("2024-01-01", "2024-01-31")
    bars = chain(cal)
    kept = bars[:10] + bars[13:]
    kept[10] = dict(kept[10], prev_close=None)
    g = store.gaps([b["date"] for b in kept], cal, bars=kept)
    assert g["missing_sessions"] == 3 and g["unproven_missing_sessions"] == 3


def test_the_seven_special_sessions_are_found_by_the_previous_close():
    # SYNTHETIC: Sat 2024-01-20 was an NSE session; the source has no bar for anyone, so the store calendar lacks it
    cal = weekdays("2024-01-15", "2024-01-26")
    bars = chain(cal)
    i = cal.index("2024-01-22")
    bars[i] = dict(bars[i], prev_close=bars[i - 1]["close"] + 3.5)   # the special session traded at another close
    g = store.gaps([b["date"] for b in bars], cal, bars=bars, extra_sessions=["2024-01-20", "2023-11-12"])
    assert g["missing_sessions"] == 0 and g["sessions_without_source_bars"] == ["2024-01-20"]
    same = chain(cal)                                                 # no trade on it -> not listed for this stock
    assert store.gaps([b["date"] for b in same], cal, bars=same,
                      extra_sessions=["2024-01-20"])["sessions_without_source_bars"] == []


def _ok_entry(bars, **kw):
    e = {"status": "ok", "first_date": bars[0]["date"], "last_date": bars[-1]["date"], "rows": len(bars),
         "corporate_actions": {"status": "ok", "applied": [], "other_events": []}, "flags": []}
    e.update(kw)
    return e


def _write_store(st, by_sym, entries, target):
    for s, bars in by_sym.items():
        store.write_gz(store.raw_path(st, s), store.to_csv_bytes(bars, store.RAW_COLUMNS))
        adj = store.adjust(bars, [])
        store.write_gz(store.adj_path(st, s), store.to_csv_bytes(adj, store.ADJ_COLUMNS))
    store.save_json(st / "manifest.json", {"target_session": target, "symbols": entries, "indices": {}})


def test_verify_lists_source_collisions_as_gated_not_as_an_error(tmp_path, monkeypatch):
    cal = weekdays("2024-01-01", "2024-03-29")
    a = chain(cal)
    lost = cal[20:25]                                     # SYNTHETIC: a bond series was stored on these dates
    b = [x for x in chain(cal, 50.0) if x["date"] not in set(lost)]
    pre = ["2023-12-28", "2023-12-29"]                    # and before the first EQ date
    entries = {"AAA": _ok_entry(a), "BBB": _ok_entry(b, series_unresolved_dates=pre + lost)}
    _write_store(tmp_path, {"AAA": a, "BBB": b}, entries, cal[-1])
    ref = tmp_path / "ref.csv"
    ref.write_text("date,open,high,low,close\n" + "".join(f"{d},1,1,1,1\n" for d in cal + ["2024-01-20"]),
                   encoding="utf-8")
    monkeypatch.setattr(backfill, "REFERENCE_CALENDAR", ref)
    rep = backfill.verify(tmp_path, ["AAA", "BBB"], None)
    g = rep["gated"]
    assert g["symbols"] == 1 and g["sessions"] == 7
    assert g["rows"][0] == {"symbol": "BBB", "SOURCE_SERIES_COLLISION": 7, "NO_ROW_FROM_SOURCE": 0, "sessions": 7}
    assert g["status"].startswith("GATED")
    assert rep["sessions_without_source_bars"]["dates"] == ["2024-01-20"]
    assert backfill.verify_failures(rep) == []            # gated is information, never a job failure
    assert rep["gap_summary"]["missing_sessions_by_cause"]["SOURCE_SERIES_COLLISION"] == 5


def test_verify_does_not_count_not_traded_sessions_in_coverage(tmp_path):
    cal = weekdays("2024-01-01", "2024-03-29")
    a = chain(cal)
    b = chain(cal, 50.0)
    b = b[:20] + b[30:]
    b[20] = dict(b[20], prev_close=b[19]["close"])        # SYNTHETIC suspension of 10 sessions, no trade
    _write_store(tmp_path, {"AAA": a, "BBB": b}, {"AAA": _ok_entry(a), "BBB": _ok_entry(b)}, cal[-1])
    rep = backfill.verify(tmp_path, ["AAA", "BBB"], None)
    assert rep["gaps"]["BBB"]["missing_sessions"] == 0 and rep["gaps"]["BBB"]["not_traded_sessions"] == 10
    assert rep["coverage_check"]["red"] == [] and rep["gated"]["symbols"] == 0


# ------------------------------------------------------------------ 6.3 past members (DATA-05, DATA-14)
class FakeMcp:
    def __init__(self, rows_by_symbol):
        self.rows = rows_by_symbol
        self.calls = []

    def call(self, tool, args):
        self.calls.append((tool, dict(args)))
        if tool == "get_index_snapshot":
            return {"date": TARGET, "indices": []}
        if tool == "get_corporate_actions":
            return {"actions": []}
        sym, end = args["symbol"], args["endDate"]
        lo = backfill.months_back(dt.date.fromisoformat(end), args["months"]).isoformat()
        rows = [r for r in self.rows.get(sym, []) if lo < r["date"] <= end]
        if not rows:
            raise SourceDataError(f"get_stock_history{args}: Symbol not found: {sym}")
        return {"symbol": sym, "data": rows, "next_end_date": lo}


def mcp_rows(sym, days, start=100.0):
    """SYNTHETIC NSE MCP rows (test only)."""
    return [{"symbol": sym, "series": "EQ", "open": b["open"], "high": b["high"], "low": b["low"],
             "close": b["close"], "prevClose": b["prev_close"], "volume": 1000, "totalTradedValue": 1e5,
             "date": b["date"]} for b in chain(days, start)]


def run_pm(tmp_path, listing, fake, **kw):
    f = backfill.Fetcher(fake, pause=0)
    kw.setdefault("calendar", [])
    rc = pm.run(tmp_path, listing, f, log=lambda *_: None, **kw)
    return rc, json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))


def test_KENNAMET_walk_goes_past_a_source_hole_into_the_member_span(tmp_path):
    # SYNTHETIC shape of the real case: bars in 2023 (inside the member span), "Symbol not found" for
    # 2023-12..2026-04, bars again from 2026-04-20. The old walker stopped after 3 empty windows.
    rows = mcp_rows("KENNAMET", weekdays("2022-06-01", "2023-11-30")) + \
        mcp_rows("KENNAMET", weekdays("2026-04-20", TARGET), 300.0)
    listing = {"symbols": ["KENNAMET"], "spans": {"KENNAMET": [["2023-03-31", "2023-09-29"]]}}
    rc, man = run_pm(tmp_path, listing, FakeMcp({"KENNAMET": rows}))
    e = man["symbols"]["KENNAMET"]
    assert e["status"] == "OK", e
    assert e["first_date"] == "2022-06-01" and e["last_date"] == TARGET and e["walk_rev"] == pm.WALK_REV
    f = backfill.Fetcher(FakeMcp({"KENNAMET": rows}), pause=0)
    old_rows, _, _ = pm.walk_history(f, "KENNAMET", TARGET, "2021-12-08")     # the old rule: stops in the hole
    assert min(r["date"] for r in old_rows) == "2026-04-20"


def test_walk_still_stops_early_once_past_the_member_spans():
    rows = mcp_rows("X", weekdays("2025-01-01", TARGET))
    f = backfill.Fetcher(FakeMcp({"X": rows}), pause=0)
    got, notes, n = pm.walk_history(f, "X", TARGET, "2021-12-08", need_from="2025-06-30")
    assert any("listing reached" in x for x in notes) and n < 20


def test_KIRLFER_old_partial_entry_is_walked_again_and_gains_its_older_bars(tmp_path):
    # SYNTHETIC: the old walker stored only 2026 bars and marked the stock PARTIAL (walk_rev absent)
    late = chain(weekdays("2026-04-20", TARGET), 300.0)
    store.write_gz(store.raw_path(tmp_path, "KIRLFER"), store.to_csv_bytes(late, store.RAW_COLUMNS))
    store.save_json(tmp_path / "manifest.json", {"symbols": {"KIRLFER": {"status": "PARTIAL", "rows": len(late)}}})
    rows = mcp_rows("KIRLFER", weekdays("2023-06-01", "2024-06-28"))       # the source now answers only 2023-24
    listing = {"symbols": ["KIRLFER"], "spans": {"KIRLFER": [["2023-09-29", "2024-03-28"]]}}
    rc, man = run_pm(tmp_path, listing, FakeMcp({"KIRLFER": rows}))
    e = man["symbols"]["KIRLFER"]
    assert e["status"] == "OK" and e["first_date"] == "2023-06-01" and e["last_date"] == TARGET
    assert e["earlier_bars_gained"] == len(rows)
    raw = store.read_bars(store.raw_path(tmp_path, "KIRLFER"))
    assert [b["date"] for b in raw if b["date"] >= "2026-04-20"] == [b["date"] for b in late]   # stored kept
    fake = FakeMcp({"KIRLFER": rows})
    rc, man = run_pm(tmp_path, listing, fake)                               # OK now: never walked again
    assert [c[0] for c in fake.calls] == ["get_index_snapshot"]


def test_past_member_history_is_kept_when_the_source_returns_nothing(tmp_path):
    rows = mcp_rows("GONE", weekdays("2022-01-03", "2024-01-30"))
    listing = {"symbols": ["GONE"], "spans": {"GONE": [["2022-12-16", "2024-01-30"]]}}
    run_pm(tmp_path, listing, FakeMcp({"GONE": rows}))
    before = store.raw_path(tmp_path, "GONE").read_bytes()
    rc, man = run_pm(tmp_path, listing, FakeMcp({}), refresh=True)          # the MCP window rolled: empty
    assert store.raw_path(tmp_path, "GONE").read_bytes() == before
    assert man["symbols"]["GONE"]["status"] == "OK"


def test_merge_keep_never_changes_a_stored_bar():
    old = chain(["2024-01-02", "2024-01-03"])
    new = [dict(old[0], close=999.0)] + chain(["2023-12-29"])
    merged, rev, gained = pm.merge_keep(old, new)
    assert [b["date"] for b in merged] == ["2023-12-29", "2024-01-02", "2024-01-03"]
    assert merged[1]["close"] == old[0]["close"] and len(rev) == 1 and gained == 1


class FakeMembership:
    """SYNTHETIC rebuilt membership: CONCORDBIO is a member from the start although it listed later."""

    def __init__(self, base, extra, sizes):
        self.base, self.extra, self._sizes = base, extra, sizes

    def members(self, idx, day):
        return set(self.base) | set(self.extra)

    def sizes(self):
        return {"nifty500": self._sizes}


def test_CONCORDBIO_member_rows_before_listing_are_pre_listing_and_explain_the_size():
    cal = weekdays("2023-08-14", "2023-08-25")
    entries = {"CONCORDBIO": {"status": "ok", "first_date": "2023-08-18", "history_starts_late": True},
               "OLD": {"status": "ok", "first_date": "2021-12-07", "history_starts_late": False}}
    listed = mc.listing_dates(entries)
    assert listed == {"CONCORDBIO": "2023-08-18"}
    m = FakeMembership([f"S{i}" for i in range(499)] + ["OLD"], ["CONCORDBIO"], [("0000-00-00", 501)])
    rep = mc.report(m, entries, cal, ("nifty500",), {"nifty500": 500})["indices"]["nifty500"]
    assert rep["pre_listing"] == [{"symbol": "CONCORDBIO", "listed_on": "2023-08-18", "member_from": "2023-08-14",
                                   "member_to": "2023-08-17", "sessions": 4}]
    assert rep["sizes_off"] == ["0000-00-00"] and rep["sizes_off_without_pre_listing"] == []
    assert "CONCORDBIO" not in mc.clip(m.members("nifty500", "2023-08-17"), "2023-08-17", listed)
    assert "CONCORDBIO" in mc.clip(m.members("nifty500", "2023-08-18"), "2023-08-18", listed)


def test_NSLNISP_listing_is_proven_only_without_earlier_rows_stitch_or_rename():
    e = {"status": "ok", "first_date": "2023-02-20", "history_starts_late": True,
         "series_unresolved_dates": ["2025-04-04"]}
    assert mc.listing_date(e) == "2023-02-20"                       # later collisions do not matter
    assert mc.listing_date(dict(e, series_unresolved_dates=["2023-01-10"])) is None   # cut history, not a listing
    assert mc.listing_date(dict(e, history_starts_late=False)) is None
    assert mc.listing_date(dict(e, stitched_from={"old": "X"})) is None
    assert mc.listing_dates({"NSLNISP": e}, not_listings={"NSLNISP"}) == {}
    assert {"LTM", "TMPV", "PIRAMALFIN"} <= mc.renamed_symbols()    # committed rename file: never listings


# ------------------------------------------------------------------ 6.4 corporate actions (DATA-07, DATA-08)
TVS_ROW = {"symbol": "TVSMOTOR", "event": "NOT_AN_EQUITY_ADJUSTMENT", "ex_date": "2024-03-11", "factor": 1.0,
           "nse_purpose": "Bonus Ncrps", "source_url": "https://example.invalid/disclosure.pdf",
           "checked_on": "2026-12-11", "reviewer_note": "SYNTHETIC test row"}
NCRPS = {"exDate": "2024-03-11", "actionType": "BONUS", "purpose": "Scheme Of Arrangement - Bonus Ncrps 4:1",
         "adjustmentFactor": 0.2}


def _run_adjusted(tmp_path, raw, actions, rows, monkeypatch):
    monkeypatch.setattr(backfill, "_OVERRIDES", {"accepted": {"TVSMOTOR": rows} if rows else {}, "rejected": []})
    entry, ca = {}, {"checked_from": raw[0]["date"], "checked_to": raw[-1]["date"], "source": "test"}
    backfill._adjusted(tmp_path, "TVSMOTOR", raw, actions, entry, ca, raw[-1]["date"])
    return entry


def test_TVSMOTOR_without_the_override_has_no_adjusted_series(tmp_path, monkeypatch):
    raw = chain(weekdays("2024-03-01", "2024-03-22"))                # SYNTHETIC: equity price did not fall 80%
    e = _run_adjusted(tmp_path, raw, [dict(NCRPS)], None, monkeypatch)
    assert e["corporate_actions"]["status"] == "CORPORATE_ACTIONS_UNVERIFIED"
    assert not store.adj_path(tmp_path, "TVSMOTOR").exists()


def test_TVSMOTOR_override_drops_the_preference_share_factor(tmp_path, monkeypatch):
    raw = chain(weekdays("2024-03-01", "2024-03-22"))
    e = _run_adjusted(tmp_path, raw, [dict(NCRPS)], [TVS_ROW], monkeypatch)
    ca = e["corporate_actions"]
    assert ca["status"] == "ok" and store.adj_path(tmp_path, "TVSMOTOR").exists()
    assert ca["overrides"][0]["status"] == "APPLIED" and ca["applied"] == []
    assert ca["split_bonus_events"] == []                            # Jay's cost basis is not divided by 5
    assert ca["nse_split_bonus_events"][0]["adjustmentFactor"] == 0.2    # NSE's own record is kept beside it
    assert ca["other_events"][0]["override"].startswith("NOT_AN_EQUITY_ADJUSTMENT")
    adj = store.read_bars(store.adj_path(tmp_path, "TVSMOTOR"))
    assert [b["close"] for b in adj] == [b["close"] for b in raw]


def test_override_is_not_applied_when_the_price_shows_a_real_equity_change(tmp_path, monkeypatch):
    raw = chain(weekdays("2024-03-01", "2024-03-22"))
    i = next(k for k, b in enumerate(raw) if b["date"] >= "2024-03-11")
    raw = raw[:i] + [dict(b, close=b["close"] / 5, open=b["open"] / 5, high=b["high"] / 5, low=b["low"] / 5,
                          prev_close=raw[i - 1]["close"] if k == i else b["prev_close"] / 5)
                     for k, b in enumerate(raw) if k >= i]            # SYNTHETIC 5-for-1 drop
    e = _run_adjusted(tmp_path, raw, [dict(NCRPS)], [TVS_ROW], monkeypatch)
    ca = e["corporate_actions"]
    assert ca["overrides"][0]["status"] == "NOT_APPLIED" and "price check failed" in ca["overrides"][0]["detail"]
    assert ca["status"] == "ok" and ca["applied"][0]["factor"] == 0.2    # NSE's factor fits the prices: kept


def test_override_needs_the_matching_nse_event(tmp_path, monkeypatch):
    raw = chain(weekdays("2024-03-01", "2024-03-22"))
    other = dict(NCRPS, purpose="Bonus 1:4")
    e = _run_adjusted(tmp_path, raw, [other], [TVS_ROW], monkeypatch)
    assert e["corporate_actions"]["overrides"][0]["status"] == "NOT_APPLIED"
    assert e["corporate_actions"]["status"] == "CORPORATE_ACTIONS_UNVERIFIED"


@pytest.mark.parametrize("change, why", [
    ({"source_url": ""}, "missing source_url"),
    ({"source_url": "http://x"}, "https"),
    ({"checked_on": "2099-01-01"}, "future"),
    ({"factor": 0.5}, "factor 1.0"),
    ({"nse_purpose": ""}, "nse_purpose"),
    ({"event": "DEMERGER_COST_RATIO"}, "unknown event"),
    ({"ex_date": "11-03-2024"}, "bad ex_date"),
])
def test_a_row_with_a_missing_or_bad_field_is_ignored_and_reported(tmp_path, change, why):
    p = tmp_path / "o.json"
    p.write_text(json.dumps({"rows": [dict(TVS_ROW, **change)]}), encoding="utf-8")
    doc = ca_overrides.load(p, today=dt.date(2026, 12, 11))
    assert doc["accepted"] == {} and why in doc["rejected"][0]["reason"]


def test_two_rows_for_one_event_are_both_ignored(tmp_path):
    p = tmp_path / "o.json"
    p.write_text(json.dumps({"rows": [TVS_ROW, dict(TVS_ROW, reviewer_note="other")]}), encoding="utf-8")
    doc = ca_overrides.load(p)
    assert doc["accepted"] == {} and len(doc["rejected"]) == 2


def test_committed_override_file_has_the_reviewed_TVSMOTOR_row():
    doc = ca_overrides.load()                                    # today's rules on today's file: a row added later is no fault (P8-1)
    assert doc["rejected"] == []
    (row,) = doc["accepted"]["TVSMOTOR"]
    assert row["ex_date"] == "2025-08-25" and row["factor"] == 1.0 and row["event"] == "NOT_AN_EQUITY_ADJUSTMENT"
    assert row["source_url"].startswith("https://www.tvsmotor.com/")
    # G044 (B2-3): the demerger PRICE factors from NSE's bhavcopy; still no tax cost ratio without a primary source
    # 07-7 (21 Dec 2026): INFIBEAM's 1:1 bonus of March 2022, missing from NSE's list, from the company's own letters
    assert [(r["event"], r["factor"]) for r in doc["accepted"]["INFIBEAM"]] == [("EQUITY_FACTOR", 0.5)]
    assert set(doc["accepted"]) >= {"TVSMOTOR", "INFIBEAM", "VEDL", "HINDUNILVR", "HEGAM", "TMPV"}
    assert all(r["event"] == "DEMERGER_PRICE_FACTOR" for s in ("VEDL", "HINDUNILVR", "HEGAM", "TMPV")
               for r in doc["accepted"][s])
    assert all(r.get("parent_cost_share") is None for rs in doc["cost_splits"].values() for r in rs)


def test_residual_above_12pct_after_the_factor_is_flagged():
    raw = chain(weekdays("2024-03-01", "2024-03-22"), 100.0, 0.0)            # SYNTHETIC flat 100
    i = next(k for k, b in enumerate(raw) if b["date"] >= "2024-03-11")
    raw[i] = dict(raw[i], close=40.0)                                        # 1:1 bonus but the price fell 60%
    for k in range(i + 1, len(raw)):
        raw[k] = dict(raw[k], close=40.0, prev_close=40.0)
    applied = [{"exDate": "2024-03-11", "actionType": "BONUS", "factor": 0.5, "purpose": "Bonus 1:1"}]
    (r,) = store.residuals(raw, applied)
    assert r["status"] == "RESIDUAL_ABOVE_LIMIT" and r["residual_pct"] == -20.0 and r["kind"] == "BONUS"
    raw2 = [dict(b, close=50.0) if b["date"] >= "2024-03-11" else b for b in raw]
    raw2 = [dict(b, prev_close=50.0) if b["date"] > "2024-03-11" else b for b in raw2]
    assert store.residuals(raw2, applied) == []                              # fully explained by the factor
    dem = [{"exDate": "2024-03-11", "actionType": "OTHER", "purpose": "Demerger"}]
    assert store.residuals(raw, [], dem)[0]["kind"] == "OTHER"               # an unadjusted demerger is flagged


def test_residual_across_a_lost_bar_is_unchecked_not_guessed():
    raw = chain(weekdays("2024-03-01", "2024-03-22"))
    raw = [b for b in raw if b["date"] != "2024-03-08"]                      # prev_close of 03-11 = lost close
    applied = [{"exDate": "2024-03-11", "actionType": "SPLIT", "factor": 0.5}]
    assert store.residuals(raw, applied)[0]["status"] == "UNCHECKED_GAP"


def test_adjusted_writes_the_residual_flag_into_the_manifest(tmp_path, monkeypatch):
    raw = chain(weekdays("2024-03-01", "2024-03-22"), 100.0, 0.0)
    i = next(k for k, b in enumerate(raw) if b["date"] >= "2024-03-11")
    raw = raw[:i] + [dict(b, close=70.0, prev_close=100.0 if k == i else 70.0) for k, b in enumerate(raw) if k >= i]
    dem = {"exDate": "2024-03-11", "actionType": "OTHER", "purpose": "Demerger"}
    e = _run_adjusted(tmp_path, raw, [dem], None, monkeypatch)
    assert "CA_RESIDUAL_ABOVE_12PCT 2024-03-11" in e["flags"]
    assert e["corporate_actions"]["residual_check"]["flagged"][0]["residual_pct"] == -30.0
