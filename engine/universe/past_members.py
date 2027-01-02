"""W3.2 survivorship: price history for PAST Nifty 500 members (NSE official MCP, GitHub Actions only).

Why: the market-data store holds only TODAY's Nifty 500. The Step 4 backtest report (branch backtest-log,
backtest_2026-12-04_6f83063c5c_f5a2065b.json, `survivorship.fetch_list_for_follow_up_job`) lists 184
stocks that were members inside the backtest window but are not in today's list; without their prices the
backtest is survivorship-biased. The list and each stock's member spans are copied, unchanged, into
engine/config/universe/past_members_2026-12-04.json.

What it writes, under DIR (= `past_members/` in a checkout of branch market-data), in the store's own
formats (universe/store.py, same code):
  raw/<SYM>.csv.gz   unadjusted daily bars, normal-market series only (store.NORMAL_SERIES = EQ, BE, BZ, RR,
                     IV), exactly the store's raw/ columns
  adj/<SYM>.csv.gz   split/bonus back-adjusted with NSE's factor after the store's price check (same code as
                     the store, universe/backfill.py `_adjusted`); absent when the factors are unverified
  manifest.json      per symbol: status OK / PARTIAL / NOT_IN_MCP / FAILED, rows, first/last date, member
                     spans, series counts (rows of other series that NSE's MCP returned and that were dropped,
                     e.g. W3 warrants or N1..N9 bond series on older dates), calls used, notes

How it fetches: NSE MCP `get_stock_history` in 3-month windows, walking back from the latest session over 60
months. A delisted or merged stock has EMPTY recent windows ("Symbol not found" - seen 9 Dec 2026 for HDFC,
whose 2023 windows still answer), so empty windows never stop the walk before data is found; after data
was found, 3 empty windows in a row (9 months) mean the listing date is reached. Then the store's
series repair (1-month re-queries of dates that came back in another series, capped per symbol), then
corporate actions. Polite: one call at a time, a pause between calls, the client's retries (sources/net.py).

Status rules (code, not judgement):
  NOT_IN_MCP  no normal-series row in any window (non-normal rows are counted in series_counts)
  OK          normal-series rows cover every member span inside the MCP history window (first date within
              7 days of the span start or of the 60-month window start, last date within 7 days of the
              span end or of the stock's last listed day) and no unresolved series collision
  PARTIAL     some rows, but a span is not covered or some sessions stayed in another series
  FAILED      the MCP did not answer (network / protocol); retried by the next run

Append-only: a symbol already recorded OK / PARTIAL / NOT_IN_MCP is not fetched again (unless --refresh);
an existing raw file only ever gains later dates (store.merge_bars). The live store files (raw/, adj/,
index/, manifest.json at the branch root) are never touched; the workflow refuses to push otherwise.

CLI:  python engine/universe/past_members.py run --dir DIR [--list JSON] [--max-symbols N]
                                                 [--budget-minutes M] [--refresh] [--dividends-only]
      python engine/universe/past_members.py push-message --pass N --run ID --base SHA --parent-subject S
      python engine/universe/past_members.py weekend-check [--allow-weekday true]
Exit: 0 = every listed symbol has a final status; 10 = symbols left (run again); 3 = NSE MCP unreachable;
      weekend-check 4 = weekday (skip).
--dividends-only (Audit A, AUD-A-05): entries walked before batch B2 have no corporate_actions.dividend_events; each
gets ONE full-window corporate-action read per target session, no price call (contract 6C-M1 / B2-1).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from sources import net  # noqa: E402
from sources.nse_mcp import McpError, NseMcpClient, SourceDataError  # noqa: E402
from universe import backfill, store  # noqa: E402

LIST_FILE = ENGINE / "config" / "universe" / "past_members_2026-12-04.json"
CALENDAR_FILE = ENGINE / "config" / "benchmarks" / "nifty50_price.csv"   # NSE Indices NIFTY 50 trading days (W3.3)
HISTORY_MONTHS = backfill.HISTORY_MONTHS          # 60, as the live store
CHUNK_MONTHS = 3                                  # get_stock_history returns at most 3 months per call
EMPTY_AFTER_DATA = 3                              # 3 empty windows in a row after data = listing date reached
COVER_DAYS = 7
FINAL = ("OK", "PARTIAL", "NOT_IN_MCP")


def load_list(path: Path = LIST_FILE) -> dict:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    syms = doc["symbols"]
    if len(set(syms)) != len(syms):
        raise ValueError("duplicate symbols in the past-members list")
    return doc


def walk_history(f: backfill.Fetcher, sym: str, target: str, start: str,
                 need_from: str | None = None) -> tuple[list[dict], list[str], int]:
    """All rows of every 3-month window from `target` back to `start`. -> (rows, notes, windows called).

    Batch 6C step 6.3 (audit DATA-05): NSE's MCP can answer "Symbol not found" for a stretch of windows and still
    hold older bars (KENNAMET and KIRLFER: empty windows 2025-09..2026-03, EQ bars again in 2023 inside their member
    spans). So "3 empty windows after data = listing reached" may stop the walk only once it is already before
    `need_from` (the earliest member-span start, not before `start`); until then every window is asked."""
    rows, notes = [], []
    cur = dt.date.fromisoformat(target)
    stop = dt.date.fromisoformat(start)
    need = max(dt.date.fromisoformat(need_from), stop) if need_from else None
    seen_data, empty_after, windows = False, 0, 0
    while cur >= stop:
        windows += 1
        try:
            data = f.call("get_stock_history", {"symbol": sym, "months": CHUNK_MONTHS, "endDate": cur.isoformat()})
            got = [r for r in (data.get("data") or []) if r.get("date")]
        except SourceDataError as e:
            data, got = {}, []
            if not notes or str(e)[:60] not in notes[-1]:
                notes.append(f"window ending {cur}: {str(e)[:160]}")
        if got:
            seen_data, empty_after = True, 0
            rows.extend(got)
        elif seen_data:
            empty_after += 1
            if empty_after >= EMPTY_AFTER_DATA and (need is None or cur < need):
                notes.append(f"stopped at {cur}: {EMPTY_AFTER_DATA} empty windows in a row after data (listing reached)")
                break
        nxt = data.get("next_end_date") if isinstance(data, dict) else None
        nxt_d = dt.date.fromisoformat(nxt) if nxt else backfill.months_back(cur, CHUNK_MONTHS)
        if nxt_d >= cur:
            nxt_d = backfill.months_back(cur, CHUNK_MONTHS)
        cur = nxt_d
    return rows, notes, windows


def coverage(bars: list[dict], spans: list[list[str]], window_start: str) -> list[dict]:
    """Per member span: is it covered by the stored bars? Span end '' = still a member at the window end."""
    out = []
    if not bars:
        return [{"span": s, "covered": False, "reason": "no rows"} for s in spans]
    first, last = bars[0]["date"], bars[-1]["date"]
    for a, z in spans:
        need_from = max(a, window_start)
        need_to = z or last
        ok_from = (dt.date.fromisoformat(first) - dt.date.fromisoformat(need_from)).days <= COVER_DAYS
        # a stock delisted inside its span (merger) cannot have bars after delisting: the last bar counts
        ok_to = (dt.date.fromisoformat(need_to) - dt.date.fromisoformat(last)).days <= COVER_DAYS or not z
        out.append({"span": [a, z], "need_from": need_from, "need_to": need_to, "covered": ok_from and ok_to,
                    "first": first, "last": last})
    return out


def fetch_symbol(d: Path, man: dict, f: backfill.Fetcher, sym: str, spans: list, target: str) -> dict:
    start = backfill.months_back(dt.date.fromisoformat(target), HISTORY_MONTHS).isoformat()
    calls0 = f.calls
    need_from = min((a for a, _ in spans), default=None) if spans else None
    rows, notes, windows = walk_history(f, sym, target, start, need_from)
    all_bars = store.bars_from_mcp(rows)
    series_all: dict[str, int] = {}
    for r in rows:
        series_all[r.get("series") or ""] = series_all.get(r.get("series") or "", 0) + 1
    e = {"symbol": sym, "member_spans": spans, "history_window_from": start, "target_session": target,
         "windows_called": windows, "series_counts_returned": series_all,
         "non_normal_rows_returned": sum(v for k, v in series_all.items() if (k or "EQ") not in store.NORMAL_SERIES),
         "source": store.SOURCE + " tool get_stock_history", "updated_at_ist": backfill.now_ist(), "notes": notes[-6:]}
    old = store.read_bars(store.raw_path(d, sym))
    entry = man["symbols"].get(sym, {})
    merged, repairs = backfill._repair_series(f, sym, all_bars, entry)
    merged = [b for b in merged if b["date"] <= target]
    if old:                                        # append-only: a stored bar is never changed or dropped
        merged, revisions, gained = merge_keep(old, merged)
        if revisions:
            e["revisions_seen"] = revisions[:5]
        if gained:
            e["earlier_bars_gained"] = gained
    e.update({k: v for k, v in repairs.items() if k != "flags_series"})
    if not merged:
        e.update(status="NOT_IN_MCP", rows=0, first_date=None, last_date=None, calls=f.calls - calls0,
                 reason=("NSE MCP returned no normal-series row in any window" +
                         (f" (it returned {e['non_normal_rows_returned']} rows of other series: "
                          f"{sorted(k for k in series_all if (k or 'EQ') not in store.NORMAL_SERIES)})"
                          if e["non_normal_rows_returned"] else "")))
        man["symbols"][sym] = e
        return e
    raw_bytes = store.to_csv_bytes(merged, store.RAW_COLUMNS)
    store.write_gz(store.raw_path(d, sym), raw_bytes)
    kept: dict[str, int] = {}
    for b in merged:
        kept[b.get("series") or ""] = kept.get(b.get("series") or "", 0) + 1
    cov = coverage(merged, spans, start)
    e.update(rows=len(merged), first_date=merged[0]["date"], last_date=merged[-1]["date"],
             raw_sha256=store.sha256(raw_bytes), series_counts=kept, span_coverage=cov,
             traded_value_missing=sum(1 for b in merged if b.get("traded_value") is None))
    ca = {"checked_from": merged[0]["date"], "checked_to": merged[-1]["date"],
          "source": store.SOURCE + " tool get_corporate_actions"}
    try:
        actions = backfill._corporate_actions(f, sym, merged[0]["date"], merged[-1]["date"])
        # LA06-4: after a change of symbol the old one's list is empty: what the store knows stays
        actions, kept = backfill._with_known_events(actions, entry.get("corporate_actions") or {}, merged[0]["date"], merged[-1]["date"])
        ca.update({"events_kept": kept} if kept else {})
    except (SourceDataError, McpError, net.HttpError) as ex:
        actions = None
        ca.update(status="CORPORATE_ACTIONS_UNVERIFIED", error=str(ex)[:300])
    backfill._adjusted(d, sym, merged, actions, e, ca, merged[-1]["date"])
    e.pop("ca_checked_through", None)
    problems = [c for c in cov if not c["covered"]]
    if repairs.get("series_unresolved_dates"):
        problems.append({"series_unresolved_dates": len(repairs["series_unresolved_dates"])})
    if repairs.get("series_repair_pending"):
        problems.append({"series_repair_pending": len(repairs["series_repair_pending"])})
    ca_status = (e.get("corporate_actions") or {}).get("status")
    if ca_status != "ok":                              # audit #2 C7: without an adjusted series the member is not OK
        problems.append({"corporate_actions": ca_status or "missing"})
    e.update(status="PARTIAL" if problems else "OK", problems=problems, calls=f.calls - calls0, walk_rev=WALK_REV)
    man["symbols"][sym] = e
    return e


def merge_keep(old: list[dict], new: list[dict]) -> tuple[list[dict], list[str], int]:
    """6C step 6.3 (DATA-05): keep every stored bar as it is (an empty or shorter answer never removes history);
    add the new answer's dates that are not stored - later ones AND earlier ones (a second walk that reaches past
    a source hole). -> (bars by date, revisions seen on stored dates, earlier dates gained)."""
    by = {b["date"]: b for b in old}
    revisions = [f"{b['date']}: stored close {by[b['date']]['close']} vs new {b['close']}" for b in new
                 if b["date"] in by and by[b["date"]].get("close") != b.get("close")]
    first = old[0]["date"] if old else None
    gained = 0
    for b in new:
        if b["date"] not in by:
            by[b["date"]] = b
            gained += 1 if first and b["date"] < first else 0
    return [by[d] for d in sorted(by)], revisions, gained


def load_calendar(path: Path = CALENDAR_FILE) -> list[str]:
    """Weekday NIFTY 50 sessions from the reviewed niftyindices file (weekend special sessions such as Diwali
    Muhurat are left out: NSE's MCP has no bars for them, so they would count as a gap for every stock). audit #3 C12: a
    special session on a weekday (Muhurat on Fri 29 Oct 2027) is left out too, by engine/config/nse_holidays.json."""
    from decision import calendar as cal
    try:
        import csv
        with open(path, encoding="utf-8", newline="") as fh:
            ds = [r["date"] for r in csv.DictReader(fh)]
    except (OSError, KeyError):
        return []
    special = {d.isoformat() for d in cal.load_holidays().get("special") or {}}
    return [d for d in ds if dt.date.fromisoformat(d).weekday() < 5 and d not in special]


def add_gaps(d: Path, man: dict, calendar: list[str]) -> None:
    """Missing sessions between each stored symbol's first and last bar (store.gaps), and inside its member
    spans. Information for the backtest (its own S4 gap gate decides); the status is not changed."""
    if not calendar:
        man["gap_check"] = {"calendar": None, "note": f"{CALENDAR_FILE.name} not found: gaps not counted"}
        return
    total = 0
    for sym, e in man["symbols"].items():
        bars = store.read_bars(store.raw_path(d, sym))
        if not bars:
            continue
        dates = [b["date"] for b in bars]
        g = store.gaps(dates, calendar, bars=bars)           # 6C step 6.2: NOT_TRADED sessions are no gap
        nt = set(store.prev_close_gaps(bars, calendar)["not_traded"]) if g.get("not_traded_sessions") else set()
        have = set(dates) | nt
        in_span = 0
        for a, z in e.get("member_spans") or []:
            lo, hi = max(a, dates[0]), min(z or dates[-1], dates[-1])
            in_span += sum(1 for c in calendar if lo <= c < hi and c not in have)
        e["missing_sessions"] = g["missing_sessions"]
        e["missing_ranges"] = g["ranges"][:20]
        e["missing_sessions_in_member_spans"] = in_span
        e["not_traded_sessions"] = g.get("not_traded_sessions", 0)
        total += g["missing_sessions"] or 0
    man["gap_check"] = {"calendar": f"engine/config/benchmarks/{CALENDAR_FILE.name} weekday sessions "
                        f"({calendar[0]}..{calendar[-1]}, {len(calendar)} sessions)",
                        "missing_sessions_total": total,
                        "symbols_with_missing_sessions_in_spans": sorted(
                            s for s, e in man["symbols"].items() if e.get("missing_sessions_in_member_spans"))}


WALK_REV = 2     # 2 = batch 6C walker (DATA-05): no early stop before the member spans; stored bars never dropped


def _rewalk(e: dict) -> bool:
    """A PARTIAL entry written by the old walker (rev < 2) gets ONE new walk (KENNAMET, KIRLFER ...). One whose corporate
    actions could not be read or checked is asked again in every run (audit #2 C7): it has no adjusted prices."""
    return e.get("status") == "PARTIAL" and (int(e.get("walk_rev") or 1) < WALK_REV or any(
        "corporate_actions" in p for p in e.get("problems") or [] if isinstance(p, dict)))


def new_manifest(listing: dict) -> dict:
    return {"schema": 1, "what": "price history of past Nifty 500 members (W3.2 survivorship)",
            "source": store.SOURCE, "list_source": listing.get("source"), "list_file": str(LIST_FILE.name),
            "normal_series_kept": list(store.NORMAL_SERIES), "history_months": HISTORY_MONTHS,
            "adjusted_status": store.ADJUSTED_STATUS, "symbols": {}}


def summary(man: dict, symbols: list[str]) -> dict:
    st = {s: man["symbols"].get(s, {}).get("status", "NOT_FETCHED") for s in symbols}
    counts: dict[str, int] = {}
    for v in st.values():
        counts[v] = counts.get(v, 0) + 1
    return {"listed": len(symbols), "counts": dict(sorted(counts.items())),
            "not_in_mcp": sorted(s for s, v in st.items() if v == "NOT_IN_MCP"),
            "partial": sorted(s for s, v in st.items() if v == "PARTIAL"),
            "failed": sorted(s for s, v in st.items() if v == "FAILED"),
            "pending": sorted(s for s, v in st.items() if v not in FINAL)}


def _ca_status_kept(e: dict) -> None:
    """audit #3 C7: after the adjusted series was made again from the stored bars, status and problems follow its result: a
    member without a checked adjusted series is PARTIAL (and asked again, _rewalk), one whose check passes now is not."""
    ca_status = (e.get("corporate_actions") or {}).get("status")
    problems = [p for p in e.get("problems") or [] if not (isinstance(p, dict) and "corporate_actions" in p)]
    had = len(problems) != len(e.get("problems") or [])
    if ca_status != "ok":
        e.update(status="PARTIAL", problems=problems + [{"corporate_actions": ca_status or "missing"}])
    elif had:
        e.update(status="PARTIAL" if problems else "OK", problems=problems)


def _override_pending(sym: str, e: dict) -> bool:
    """07-7: a stored, verified entry for which engine/config/corporate_action_overrides.json now holds a reviewed row
    inside its bars that its adjusted series was built without."""
    ca = e.get("corporate_actions") or {}
    used = {(r.get("ex_date"), r.get("event")) for r in ca.get("overrides") or []}
    return (e.get("status") in ("OK", "PARTIAL") and ca.get("status") == "ok" and "dividend_events" in ca
            and any((r["ex_date"], r["event"]) not in used and e["first_date"] < r["ex_date"] <= e["last_date"]
                    for r in backfill._ca_override_rows(sym)))


def apply_new_overrides(d: Path, man: dict, symbols: list[str], log=print) -> None:
    """07-7: a walked symbol is never fetched again, so a row added later never reached it. Rebuild its adjusted series
    from the stored raw bars and the saved events (no call; the store's own price check still decides)."""
    for sym in symbols:
        e = man["symbols"].get(sym) or {}
        if not _override_pending(sym, e):
            continue
        ca = e["corporate_actions"]
        bars = store.read_bars(store.raw_path(d, sym))
        backfill._adjusted(d, sym, bars, backfill.saved_actions(ca), e,
                           {k: ca[k] for k in ("checked_from", "checked_to", "source") if k in ca}, bars[-1]["date"])
        e.pop("ca_checked_through", None)          # past members carry no live-store field (as fetch_symbol)
        _ca_status_kept(e)
        e["override_rebuilt_at_ist"] = backfill.now_ist()
        log(f"{sym}: adjusted series rebuilt with the reviewed override row(s): "
            f"{[(r['ex_date'], r['status']) for r in e['corporate_actions'].get('overrides') or []]} flags {e['flags']}")


def run(d: Path, listing: dict, f: backfill.Fetcher, *, max_symbols: int | None = None,
        budget_s: float | None = None, refresh: bool = False, clock=time.monotonic, log=print,
        calendar: list[str] | None = None) -> int:
    d = Path(d)
    man = store.load_json(d / "manifest.json", new_manifest(listing))
    man.setdefault("symbols", {})
    t0 = clock()
    target = backfill.latest_session(f)
    man["run_started_at_ist"] = backfill.now_ist()
    man["target_session"] = target
    symbols, spans = listing["symbols"], listing.get("spans", {})
    apply_new_overrides(d, man, symbols, log)
    done = 0
    for sym in symbols:
        prev = man["symbols"].get(sym, {})
        if not refresh and prev.get("status") in FINAL and not _rewalk(prev):
            continue
        if (max_symbols is not None and done >= max_symbols) or (budget_s is not None and clock() - t0 > budget_s):
            break
        try:
            e = fetch_symbol(d, man, f, sym, spans.get(sym, []), target)
            log(f"{sym}: {e['status']} {e.get('first_date')}..{e.get('last_date')} rows {e.get('rows')} "
                f"non-normal rows {e.get('non_normal_rows_returned')} calls {e.get('calls')}")
        except (McpError, net.HttpError) as ex:
            # audit #2 C10: what was stored before (dates, sha256, corporate actions) stays in the manifest
            man["symbols"].setdefault(sym, {}).update(symbol=sym, status="FAILED", error=str(ex)[:300],
                                                      member_spans=spans.get(sym, []), updated_at_ist=backfill.now_ist())
            log(f"{sym}: FAILED {ex}")
        done += 1
        man["summary"] = summary(man, symbols)
        man["updated_at_ist"] = backfill.now_ist()
        store.save_json(d / "manifest.json", man)
    man["summary"] = summary(man, symbols)
    add_gaps(d, man, calendar if calendar is not None else load_calendar())
    man["updated_at_ist"] = backfill.now_ist()
    store.save_json(d / "manifest.json", man)
    s = man["summary"]
    log(f"SUMMARY target {target}: {json.dumps(s['counts'])} | NOT_IN_MCP {s['not_in_mcp']} | pending {len(s['pending'])}")
    return 0 if not s["pending"] else 10


# ---------------------------------------------------------------- Audit A (AUD-A-05): dividend-only refresh
def _dividends_pending(e: dict, target: str) -> bool:
    """A past-member entry with stored bars (OK / PARTIAL) whose manifest has no dividend list yet (walked before
    batch B2 kept dividend rows) and that has not been re-read for this target. A failed re-read is not retried for
    the same target (contract 6C-M1 / B2-1: the backtest shows it as DIVIDENDS_NOT_INCLUDED, never as no dividends)."""
    ca = e.get("corporate_actions") or {}
    return (e.get("status") in ("OK", "PARTIAL") and bool(e.get("rows")) and "dividend_events" not in ca
            and e.get("dividend_refresh_tried_for") != target)


def refresh_dividends(d: Path, man: dict, f: backfill.Fetcher, sym: str, target: str) -> dict:
    """ONE full-window corporate-action read (first to last stored bar) for an entry without dividend_events, with no
    price call: the stored raw bars are reused as they are. Success: dividend_events + dividend_lookup {ok} and the
    adjusted series rebuilt by the store's own code from the same read (universe/backfill.py `_adjusted`, as the walk
    does). Failure: the entry is left as it was (bars, adjusted series and status kept) and the failed lookup is
    recorded; dividends stay missing."""
    e = man["symbols"][sym]
    e["dividend_refresh_tried_for"] = target
    bars = store.read_bars(store.raw_path(d, sym))
    if not bars:
        e["dividend_refresh_note"] = "no stored raw bars: nothing to read dividends for"
        return e
    calls0 = f.calls
    try:
        actions = backfill._corporate_actions(f, sym, bars[0]["date"], bars[-1]["date"])
    except (SourceDataError, McpError, net.HttpError) as ex:
        e.setdefault("corporate_actions", {})["dividend_lookup"] = {
            "status": "FAILED", "target": target, "error": str(ex)[:300]}
        e["dividend_refresh_calls"] = f.calls - calls0
        return e
    ca = {"checked_from": bars[0]["date"], "checked_to": bars[-1]["date"],
          "source": store.SOURCE + " tool get_corporate_actions"}
    backfill._adjusted(d, sym, bars, actions, e, ca, bars[-1]["date"])
    e.pop("ca_checked_through", None)              # past members carry no live-store field (as fetch_symbol)
    _ca_status_kept(e)
    e["dividend_refresh_calls"] = f.calls - calls0
    e["dividends_refreshed_at_ist"] = backfill.now_ist()
    return e


def run_dividends(d: Path, listing: dict, f: backfill.Fetcher, *, max_symbols: int | None = None,
                  budget_s: float | None = None, clock=time.monotonic, log=print) -> int:
    """Dividend-only pass over the listed past members (workflow input dividends_only). Exit 0 = no entry waits for
    its one re-read for this target; 10 = entries left (batch limit or time budget: run again)."""
    d = Path(d)
    man = store.load_json(d / "manifest.json", new_manifest(listing))
    man.setdefault("symbols", {})
    t0 = clock()
    target = backfill.latest_session(f)
    done = 0
    for sym in listing["symbols"]:
        e = man["symbols"].get(sym)
        if not e or not _dividends_pending(e, target):
            continue
        if (max_symbols is not None and done >= max_symbols) or (budget_s is not None and clock() - t0 > budget_s):
            break
        e = refresh_dividends(d, man, f, sym, target)
        lk = (e.get("corporate_actions") or {}).get("dividend_lookup") or {}
        log(f"{sym}: dividends {lk.get('status', 'not read')} "
            f"rows {len((e.get('corporate_actions') or {}).get('dividend_events') or [])}")
        done += 1
        man["updated_at_ist"] = backfill.now_ist()
        store.save_json(d / "manifest.json", man)
    left = [s for s in listing["symbols"] if _dividends_pending(man["symbols"].get(s) or {}, target)]
    failed = [s for s in listing["symbols"]
              if ((man["symbols"].get(s) or {}).get("corporate_actions") or {}).get("dividend_lookup", {}).get("status")
              == "FAILED" and "dividend_events" not in (man["symbols"][s].get("corporate_actions") or {})]
    man["dividend_refresh"] = {"target": target, "pending": left, "failed_lookups": failed,
                               "rule": "Audit A AUD-A-05: one full-window corporate-action read per entry and target, "
                                       "no price call; a failed read = dividends missing, never zero"}
    man["updated_at_ist"] = backfill.now_ist()
    store.save_json(d / "manifest.json", man)
    log(f"DIVIDENDS target {target}: read {done} | still pending {len(left)} | failed lookups {len(failed)}")
    return 0 if not left else 10


# ---------------------------------------------------------------- Audit A (AUD-A-08): commit marker and run days
MARKER = "VERIFIED-OK"


def push_message(pass_no: int, run_id: str, base_sha: str, parent_subject: str, dividends_only: bool = False) -> str:
    """Commit subject of a past-members push. It only adds files under past_members/ on top of the cloned head (the
    push script refuses anything else), so the live store is the parent's: the parent's VERIFIED-OK marker is carried
    exactly when the parent had it (engine/ops/schedule_guard.market_data_published and health_report read the
    head subject), else 'parent-not-verified'."""
    tag = MARKER if MARKER in (parent_subject or "") else "parent-not-verified"
    what = "past_members dividends" if dividends_only else "past_members"
    return f"{what} pass {pass_no} run {run_id}; live store files unchanged from {base_sha} ({tag})"


def weekend_check(now: dt.datetime | None = None, allow_weekday: bool = False) -> tuple[bool, str]:
    """Past-members runs are for weekends (IST): the job shares the market-data concurrency group (a weekday run can
    hold the 19:05 / 19:27 / 22:05 store slots for hours) and its push moves the market-data head time that the
    daily-run evening gate compares with. A weekday run needs the explicit allow_weekday input."""
    now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone(dt.timedelta(hours=5, minutes=30)))
    if now.weekday() >= 5:
        return True, f"RUN: {now:%a %Y-%m-%d %H:%M} IST is a weekend"
    if allow_weekday:
        return True, f"RUN: {now:%a %Y-%m-%d %H:%M} IST is a weekday, allowed by the allow_weekday input"
    return False, (f"SKIP: {now:%a %Y-%m-%d %H:%M} IST is a weekday; past-members runs are for weekends "
                   "(dispatch again on Saturday/Sunday, or set allow_weekday)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="past Nifty 500 members: NSE MCP price history")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--dir", required=True)
    r.add_argument("--list", default=str(LIST_FILE))
    r.add_argument("--max-symbols", type=int, default=None)
    r.add_argument("--budget-minutes", type=float, default=None)
    r.add_argument("--refresh", action="store_true")
    r.add_argument("--dividends-only", action="store_true",
                   help="AUD-A-05: only the one-time dividend re-read of entries without dividend_events (no prices)")
    m = sub.add_parser("push-message")
    m.add_argument("--pass", dest="pass_no", type=int, required=True)
    m.add_argument("--run", required=True)
    m.add_argument("--base", required=True)
    m.add_argument("--parent-subject", default="")
    m.add_argument("--dividends-only", action="store_true")
    w = sub.add_parser("weekend-check")
    w.add_argument("--allow-weekday", default="false")
    a = ap.parse_args(argv)
    if a.cmd == "push-message":
        print(push_message(a.pass_no, a.run, a.base, a.parent_subject, a.dividends_only))
        return 0
    if a.cmd == "weekend-check":
        ok, why = weekend_check(allow_weekday=str(a.allow_weekday).lower() == "true")
        print(why)
        return 0 if ok else 4
    listing = load_list(Path(a.list))
    f = backfill.Fetcher(NseMcpClient())
    try:
        if a.dividends_only:
            return run_dividends(Path(a.dir), listing, f, max_symbols=a.max_symbols,
                                 budget_s=a.budget_minutes * 60 if a.budget_minutes else None)
        return run(Path(a.dir), listing, f, max_symbols=a.max_symbols, refresh=a.refresh,
                   budget_s=a.budget_minutes * 60 if a.budget_minutes else None)
    except (McpError, net.HttpError) as e:
        print(f"NSE MCP unreachable: {e}")
        return 3


if __name__ == "__main__":
    sys.exit(main())
