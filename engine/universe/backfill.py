"""Fill and update the price store from NSE's official MCP endpoint (GitHub Actions only).

One code path for both jobs:
  * backfill: a symbol with nothing stored gets ~5 years (60 months) in 3-month chunks;
  * daily update: a symbol already stored gets only the sessions after its last stored date.
Resumable and idempotent: the manifest is saved after every symbol, a symbol already at the
latest session costs no history call, and a re-run never duplicates a date. Polite: one call at
a time, a small pause between calls, retries with back-off (sources/net.py).

CLI (store = a checkout of the `market-data` branch):
  python engine/universe/backfill.py run    --store DIR --universe CSV [--max-symbols N] [--budget-minutes M]
  python engine/universe/backfill.py verify --store DIR --universe CSV [--checks 20]
Exit codes of `run`: 0 = every symbol and index is at the latest session (or failed with a recorded
reason this run, or has no bar for the target session - see NO BAR below); 10 = symbols still pending (run
again); 3 = NSE MCP unreachable, or its snapshot answered a session before the stored one (07-9: nothing changed).

NO BAR FOR THE TARGET SESSION (audit 9 Dec 2026, DATA-01): a symbol can have no normal-series bar on the target
session (a bond-series row stored instead, a suspension, a rename, a delisting; 28 of 253 sessions had one). It
was fetched, its corporate actions are checked through the target, and there is nothing more to get today, so it
counts as DONE for this target and is listed in the manifest (`no_bar_for_target`) and the coverage report. Up to
`no_bar_limit` symbols (the share the engine's own `min_store_coverage` gate tolerates) are accepted; more than
that means the source has probably not published the session yet, so they stay `pending` and are retried - after
every symbol not yet tried for this target, oldest attempt first. The next session's run fetches from the last
stored date, so a bar that arrives late is still picked up. The engine's `min_store_coverage` gate (model.json)
still protects the ranking.
FAILED OR SHORT ANSWER (audit 1, P6-6): only NSE's own "Symbol not found" / "No data" means that there is nothing; any other
error fails the symbol, and it is asked again. Before a symbol counts as having no bar, NSE's quote is asked once: when the
quote has a price of the target session, the history was short, and the symbol stays `pending` (manifest `short_answers`).
Exit codes of `verify` (audit 22 Dec 2026, 07-1): 0 = clean, or only faults the engine itself tolerates (printed as
VERIFY_WARNING lines); 4 = the store as a whole is not trusted:
  * more bad symbols (failed / not fetched / quarantined + no bar on the target session) than the engine's own
    min_store_coverage tolerance (bad_symbol_limit, 15 of 500) - up to it the engine leaves them out one by one;
  * 2 or more spot checks where the STORED close is wrong or cannot be confirmed (one = that symbol is refetched, or
    quarantined, after a second set of draws found nothing else), or a mismatch that was never asked again;
  * more than 10% of the planned checks where NSE's lookup contradicts NSE's own history row;
  * more symbols than that same limit with a stored close that is not the next bar's own previous close (NSE PREVCLOSE);
  * more than 20% of the planned spot checks ending with no NSE answer (G271: one None / unreadable answer is
    UNVERIFIABLE and replaced; only bars inside NSE's ~5-year lookup window are drawn).
3 = NSE MCP unreachable. The lines behind a 4 are printed as `verify_failures`.
QUARANTINED: a symbol with one close nobody can confirm. Its adjusted series is withheld and its status is not "ok",
so the engine reads PRICE_SOURCE_FAILED (no BUY, a held stock WATCH DATA). Every later run refetches it in full and
verify asks for that close again; it is released only when NSE confirms it.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import random
import re
import sys
import time
from calendar import monthrange
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from sources import net  # noqa: E402
from sources.nse_mcp import (BULK_MAX, IST, McpError, NseMcpClient, SourceDataError,  # noqa: E402
                             adjust_for_corporate_actions, corporate_events, event_symbols)
from universe import ca_overrides, constituents, renames, store  # noqa: E402

HISTORY_MONTHS = 60
INDICES = ["Nifty 50", "Nifty 500", "Nifty200 Momentum 30", "NIFTY200 Quality 30"]
CALENDAR_INDEX = "Nifty 50"
# DH-3 (G166): the NSE sectoral PRICE indices of the industry -> index map, fetched like INDICES but never able to fail
# the job: a failed call keeps the stored bars (log line SECTOR_INDEX_FAILED, a warning in market_data.yml), and each
# index is tried at most once per target session (one call per index per evening after the one-time back-fill).
SECTOR_MAP = ENGINE / "config" / "sector_index_map.json"
CALL_PAUSE_S = 0.25
STORE_REV = 4             # 2 = other series dropped; 3 = month-window repair; 4 = factor price check
MAX_REPAIR_CALLS = 40      # 1-month re-queries per symbol per run (covers ~3 years of affected dates)
RETRY_UNRESOLVED_MONTHS, RETRY_UNRESOLVED_DAYS = 3, 7     # 07-8: recent collision dates are asked again once a week
MAX_ATTEMPTS_PER_RUN = 2   # 07-1: a failed symbol is tried once more in the same job run (run id), then left
QUARANTINED = "quarantined"
WALK_REV = 2               # audit 1, P6-7: 2 = every quarter back to the start was asked (before: it stopped after two empty ones)
SURVIVORSHIP_LIMIT = (
    "The universe is TODAY's Nifty 500 list (niftyindices ind_nifty500list.csv, dated snapshot). Past "
    "Nifty 500 membership is NOT point-in-time: no official historical constituent file was found on "
    "niftyindices.com or in the NSE MCP tools (checked 7 Dec 2026; niftyindices publishes only the current "
    "list and semi-annual change press releases). Stocks that left the index or were delisted in the last "
    "5 years are missing, so any backtest on this store is survivorship-biased. Step 4 must use the "
    "approximation in RESEARCH_UPGRADE_SPEC section 4 (rebuild past membership by traded value) and label it, "
    "and dated snapshots of the list are archived from now on.")


def months_back(d: dt.date, months: int) -> dt.date:
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    return dt.date(y, m + 1, min(d.day, monthrange(y, m + 1)[1]))       # 04-9: the 29th to 31st were read as the 28th


def now_ist() -> str:
    return dt.datetime.now(IST).isoformat(timespec="seconds")


def today_ist(now: dt.datetime | None = None) -> dt.date:
    """Today's date in India (Asia/Kolkata, +05:30). GitHub runners use UTC, whose date is a day
    behind IST between 00:00 and 05:30 IST."""
    return (now or dt.datetime.now(dt.timezone.utc)).astimezone(IST).date()


NOTHING_THERE = re.compile(r"\b(symbol not found|no data)\b", re.I)       # NSE's two answers for "there are no rows"


class Fetcher:
    """Thin wrapper around NseMcpClient.call with a polite pause and a call counter."""

    def __init__(self, client, pause: float = CALL_PAUSE_S, sleep=time.sleep):
        self.client, self.pause, self.sleep, self.calls = client, pause, sleep, 0

    def call(self, tool, args):
        if self.calls and self.pause:
            self.sleep(self.pause)
        self.calls += 1
        return self.client.call(tool, args)

    def rows(self, tool: str, args: dict) -> tuple[dict, str | None]:
        """-> (reply with its `data` rows, NSE's words when it says that there are none). audit 1 (P6-6): any other error, also
        one beside an empty list, is a failed lookup: SourceDataError, never "no price that day"."""
        try:
            data = self.call(tool, args)
            if data.get("error") or not isinstance(data.get("data"), list):
                raise SourceDataError(f"{tool}{args}: {data.get('error') or 'the reply holds no list'}")
            return data, None
        except SourceDataError as e:
            if NOTHING_THERE.search(str(e)):
                return {"data": []}, str(e)
            raise

    def chunks(self, tool: str, key: str, name: str, chunk_months: int, end: str, stop_at: str) -> tuple[list, list]:
        """Walk back in chunks from `end` until a row on/before `stop_at` is seen or the window is exhausted. Every chunk is
        asked, also after empty ones: a share can be away from NSE for years and come back (audit 1, P6-7; DATA-05: KENNAMET
        and KIRLFER, no rows from Oct 2023 to Apr 2026). -> (rows, notes); SourceDataError: see rows()."""
        rows, notes, empty = [], [], []
        cur = end
        stop = dt.date.fromisoformat(stop_at)
        for _ in range(HISTORY_MONTHS // chunk_months + 2):
            data, none = self.rows(tool, {key: name, "months": chunk_months, "endDate": cur})
            got = [r for r in data["data"] if r.get("date")]
            if none:
                empty.append(cur)
                words = none
            if got:
                rows.extend(got)
                earliest = min(r["date"] for r in got)
                if earliest <= stop_at:
                    break
            nxt = data.get("next_end_date")
            cur_d = dt.date.fromisoformat(cur) if cur != "today" else today_ist()
            nxt_d = dt.date.fromisoformat(nxt) if nxt else months_back(cur_d, chunk_months)
            if nxt_d >= cur_d:
                nxt_d = months_back(cur_d, chunk_months)
            if nxt_d < stop:
                break
            cur = nxt_d.isoformat()
        if empty:
            notes.append(f"{len(empty)} chunk(s) without data, ending {empty[0]}" + (f" to {empty[-1]}" if len(empty) > 1 else "")
                         + f": {words[:160]}")
        return rows, notes


def read_universe_symbols(path: Path) -> list[str]:
    """Accept either the classified contract file (nifty500.csv) or a raw niftyindices list."""
    data = Path(path).read_bytes()
    head = data.decode("utf-8-sig").splitlines()[0] if data else ""
    if head.startswith("symbol,"):
        with open(path, encoding="utf-8", newline="") as fh:
            return [r["symbol"].strip().upper() for r in csv.DictReader(fh) if r.get("symbol")]
    return [r["symbol"] for r in constituents.parse(data)]


def held_model_symbols(ledger_dir, symbols: list[str], log=print) -> list[str]:
    """01-1: the stocks the paper MODEL, the algo tracker or a paper book holds, tracks or has ordered (branch paper-ledger,
    under their current names) that are not in the universe file - an index change must not stop their prices, or their
    stop-loss and exits stop too. Only
    `run` fetches them (verify judges the universe). No or a broken ledger: none, with a warning - never a failed job."""
    if not ledger_dir:
        return []
    from algo import live as algo_live
    from decision import ledger as led
    names: set[str] = set()
    try:
        names |= set(led.open_symbols(ledger_dir, symbols))
    except (led.LedgerError, OSError, KeyError, ValueError) as e:
        log(f"::warning::paper ledger not read ({type(e).__name__}: {str(e)[:160]}); held stocks outside the universe "
            "file are not fetched this run")
    try:                                          # audit 1 (P5-1): the tracked algo signals and the paper books need theirs too
        ren = led.rename_map(symbols)
        tracked, bad = algo_live.tracked_symbols(ledger_dir)
        names |= {ren.get(s, s) for s in tracked}
    except (AttributeError, TypeError) as e:      # a file of the right schema with something else inside
        bad = [f"{type(e).__name__}: {str(e)[:120]}"]
    for why in bad:
        log(f"::warning::algo files of the paper ledger: {why}; their stocks outside the universe file are not fetched this run")
    extra = sorted(names - set(symbols))
    if extra:
        log(f"held, ordered or tracked stocks outside the universe file, fetched too: {', '.join(extra)}")
    return extra


def _rev_ok(e: dict) -> bool:
    """Entry written by the current store logic."""
    return e.get("store_rev") == STORE_REV


def _events_open(e: dict, target: str) -> bool:
    """LA06-4: NSE's answer for `target` lacked events the store knows, and the share is asked again."""
    kept = (e.get("corporate_actions") or {}).get("events_kept") or {}
    return bool(kept.get("ask_again")) and e.get("last_date") == target and e.get("ca_checked_through") != target


def _complete(e: dict, target: str) -> bool:
    """The symbol has its bar for `target` and its corporate actions are checked through it."""
    return e.get("last_date") == target and e.get("ca_checked_through") == target and _rev_ok(e)


def _no_bar(e: dict, target: str) -> bool:
    """Fetched for `target` (marker written by run), corporate actions checked through it, but the newest stored
    normal-series bar is older: the source has no bar for this symbol on the target session."""
    return (e.get("no_bar_for_target") == target and e.get("status") in ("ok", QUARANTINED) and _rev_ok(e)
            and e.get("ca_checked_through") == target and bool(e.get("last_date")) and e["last_date"] < target)


def bad_symbol_limit(n_symbols: int) -> int:
    """07-1: how many symbols the engine itself can lose before it calls the store incomplete (model.json
    min_store_coverage, 0.97 -> 15 of 500; 0 for a very small list)."""
    try:
        cov = float(json.loads((ENGINE / "config" / "model.json").read_text(encoding="utf-8"))
                    .get("min_store_coverage", 0.97))
    except (OSError, ValueError, TypeError):
        cov = 0.97
    return int(n_symbols * (1.0 - cov) + 1e-9)


def no_bar_limit(n_symbols: int) -> int:
    """How many universe symbols may have no bar on the target session and still count as done: bad_symbol_limit, at
    least 1. Above it the symbols stay pending (the source has probably not published the session yet)."""
    return max(1, bad_symbol_limit(n_symbols))


def _offline_upgrade(e: dict, target: str) -> bool:
    """A complete entry from rev 2/3 whose corporate actions were fetched for `target`: its adjusted
    series can be rebuilt from the events saved in the manifest, without any call."""
    ca = e.get("corporate_actions") or {}
    return (e.get("store_rev") == 3 or (e.get("store_rev") == 2 and not e.get("series_unresolved_dates"))) \
        and e.get("ca_checked_through") == target and ca.get("status") == "ok" and "split_bonus_events" in ca


def _walk_pending(e: dict) -> bool:
    """audit 1, P6-7: a stored symbol that starts late and whose first load may have stopped at two empty quarters."""
    return e.get("status") == "ok" and bool(e.get("history_starts_late")) and int(e.get("walk_rev") or 1) < WALK_REV


def update_symbol(st: Path, man: dict, f: Fetcher, sym: str, target: str, whole_walk: bool = False) -> dict:
    """Bring one symbol up to `target`. Returns its manifest entry (also stored in man). whole_walk: a late starter of an older
    first load (_walk_pending) is asked for every quarter once more."""
    entry = man["symbols"].get(sym, {})
    old = store.read_bars(store.raw_path(st, sym))
    start = months_back(dt.date.fromisoformat(target), HISTORY_MONTHS).isoformat()
    notes = []
    ren = _rename_row(sym)
    if ren and _stitch_pending(entry, ren, start, target):         # DATA-02: join the old symbol's history once
        return _stitch_symbol(st, man, f, sym, target, start, old, entry, ren)
    if entry.get("quarantine") and old:                            # 07-1: every bar is asked again, once per job run
        notes = [f"QUARANTINE_REFETCH: {entry['quarantine'].get('date')} not confirmed; refetched in full"]
        merged = _full_refetch(f, sym, target, start, old, entry, notes, entry["quarantine"].get("date"))
        merged, repairs = _repair_series(f, sym, [b for b in merged if b["date"] <= target], entry)
        return _store_and_adjust(st, man, f, sym, target, start, merged, entry, notes, repairs)
    if whole_walk and old and _walk_pending(entry):
        merged = [b for b in _full_refetch(f, sym, target, start, old, entry, notes) if b["date"] <= target]
        merged, repairs = _repair_series(f, sym, merged, entry)
        entry["walk_rev"] = WALK_REV
        if merged[0]["date"] < old[0]["date"]:
            notes.append(f"EARLIER_BARS: {sum(1 for b in merged if b['date'] < old[0]['date'])} session(s) before {old[0]['date']} found")
        return _store_and_adjust(st, man, f, sym, target, start, merged, entry, notes, repairs)
    if old and old[-1]["date"] >= target and _dividends_pending(entry, target, sym):
        # batch B2 (contract 6C-M1): an entry stored before dividend rows were kept gets ONE full-window
        # corporate-action re-read, so the next market-data run fills dividend_events for every symbol
        return _dividend_refresh(st, man, f, sym, target, [b for b in old if b["date"] <= target], entry)
    if old and old[-1]["date"] >= target and entry.get("ca_checked_through") == target \
            and _rev_ok(entry):
        return entry                                       # already complete: no call at all
    if old and old[-1]["date"] >= target and _offline_upgrade(entry, target):
        ca = entry["corporate_actions"]
        actions = [dict(a) for a in ca.get("nse_split_bonus_events", ca["split_bonus_events"])] + \
            [dict(a) for a in ca.get("other_events", []) if not a.get("override")]
        entry["store_rev"] = STORE_REV
        _adjusted(st, sym, old, actions, entry, {k: ca[k] for k in ("checked_from", "checked_to", "source")}, target)
        man["symbols"][sym] = entry
        return entry
    if old and old[-1]["date"] < target:
        rows, notes = f.chunks("get_stock_history", "symbol", sym, 3, target, old[-1]["date"])
        merged, revisions = store.merge_bars(old, store.bars_from_mcp(rows))
        late = store.late_dates(old, store.bars_from_mcp(rows))
        if late:
            notes.append(f"LATE_BAR: NSE now has {len(late)} session(s) the store missed: {', '.join(late[:10])}")
        if revisions:
            notes.append(f"REVISION: NSE data changed for stored dates ({revisions[:3]}); refetched in full")
            merged = _full_refetch(f, sym, target, start, old, entry, notes)
    elif not old:
        rows, notes = f.chunks("get_stock_history", "symbol", sym, 3, target, start)
        merged = store.bars_from_mcp(rows)
        entry["walk_rev"] = WALK_REV
    else:
        merged = old
    merged = [b for b in merged if b["date"] <= target]
    merged, repairs = _repair_series(f, sym, merged, entry)
    return _store_and_adjust(st, man, f, sym, target, start, merged, entry, notes, repairs)


def _full_refetch(f: Fetcher, sym: str, target: str, start: str, old: list[dict], entry: dict, notes: list,
                  wrong_date: str | None = None) -> list[dict]:
    """The whole 60-month window asked again and merged over the stored bars (the new answer wins on every date).
    wrong_date (audit #2 C6): the bar to repair; before a rename NSE has it under the OLD symbol only, so that one is asked
    as well for the sessions up to the rename."""
    rows, n2 = f.chunks("get_stock_history", "symbol", sym, 3, target, start)
    notes += n2
    sf = entry.get("stitched_from") or {}
    last_old = sf.get("last_old_session")
    if wrong_date and sf.get("old") and last_old and wrong_date <= last_old:
        orows, n3 = f.chunks("get_stock_history", "symbol", sf["old"], 3, last_old, start)
        rows = [r for r in rows if str(r.get("date") or "") > last_old] + \
            [r for r in orows if start <= str(r.get("date") or "") <= last_old]
        notes += n3 + [f"OLD_SYMBOL_REFETCH: {sf['old']} asked again up to {last_old} for the close of {wrong_date}"]
    # never replace: NSE's MCP window rolls, so the refetch may not reach the oldest stored bars (DATA-17)
    merged, kept = store.merge_refetch(old, store.bars_from_mcp(rows))
    if kept:
        notes.append(f"REFETCH_MERGED: {kept} stored bar(s) the refetch did not return were kept")
    return _keep_pc_backfill(old, merged, entry)


def _keep_pc_backfill(old: list[dict], merged: list[dict], entry: dict) -> list[dict]:
    """G042 (MB-5): a date rebuilt from Jay's PC bhavcopy files (manifest pc_backfill.dates) keeps its stored bar when
    a full refetch brings back no normal-series row for it (NSE's MCP still holds only the bond / T0 row there), so a
    revision refetch never undoes the backfill. A normal-series row from the refetch still wins (NSE's own data)."""
    pcd = set((entry.get("pc_backfill") or {}).get("dates") or [])
    if not pcd:
        return merged
    by = {b["date"]: b for b in merged}
    stored = {b["date"]: b for b in old}
    for d in pcd:
        if d in stored and (d not in by or (by[d].get("series") or "EQ") not in store.NORMAL_SERIES):
            by[d] = stored[d]
    return [by[d] for d in sorted(by)]


def _dividends_pending(entry: dict, target: str, sym: str) -> bool:
    """A stored, adjusted entry whose manifest has no dividend list yet (written before batch B2), or whose symbol has an "&" and whose
    events were never asked for in the way NSE's tool understands (LA06-1, no `asked_as`), and that has not
    been re-read for this target: it needs one corporate-action lookup (6C-M1). A failed lookup is not retried for
    the same target (the backtest shows it as DIVIDENDS_NOT_INCLUDED, never as 'no dividends')."""
    ca = entry.get("corporate_actions") or {}
    never = "dividend_events" not in ca or (len(event_symbols(sym)) > 1 and "asked_as" not in ca)
    return (entry.get("status") == "ok" and bool(ca) and never
            and entry.get("dividend_refresh_tried_for") != target)


def _dividend_refresh(st: Path, man: dict, f: Fetcher, sym: str, target: str, bars: list[dict],
                      entry: dict) -> dict:
    """One full-window corporate-action re-read for an entry without dividend_events. Success: the entry is rebuilt
    exactly as a daily update would (same split/bonus checks, dividend rows kept). Failure: the entry is left as it
    was (adjusted series kept) and the failed lookup is recorded; dividends stay missing."""
    entry["dividend_refresh_tried_for"] = target
    if not bars:
        man["symbols"][sym] = entry
        return entry
    try:
        actions = _corporate_actions(f, sym, bars[0]["date"], target)
    except (SourceDataError, McpError, net.HttpError) as e:
        entry.setdefault("corporate_actions", {})["dividend_lookup"] = {
            "status": "FAILED", "target": target, "error": str(e)[:300]}
        man["symbols"][sym] = entry
        return entry
    # the lookup answered: rebuild the entry on the normal path with these rows (no second call for the symbol)
    return _store_and_adjust(st, man, f, sym, target, months_back(dt.date.fromisoformat(target), HISTORY_MONTHS)
                             .isoformat(), bars, entry, list(entry.get("notes") or [])[-5:], {}, actions_main=actions)


def _store_and_adjust(st: Path, man: dict, f: Fetcher, sym: str, target: str, start: str, merged: list[dict],
                      entry: dict, notes: list, repairs: dict, actions_main: list | None = None) -> dict:
    """Write the raw series, its manifest fields and the adjusted series (one path for update and stitch)."""
    if not merged:
        entry.update(status="failed", error="no history rows", notes=notes[-5:], updated_at_ist=now_ist())
        man["symbols"][sym] = entry
        return entry
    raw_bytes = store.to_csv_bytes(merged, store.RAW_COLUMNS)
    store.write_gz(store.raw_path(st, sym), raw_bytes)
    series = {}
    for b in merged:
        series[b.get("series") or ""] = series.get(b.get("series") or "", 0) + 1
    entry.update(first_date=merged[0]["date"], last_date=merged[-1]["date"], rows=len(merged),
                 raw_sha256=store.sha256(raw_bytes), source=store.SOURCE + " tool get_stock_history",
                 series_counts=series, history_complete_from=start,
                 history_starts_late=merged[0]["date"] > start, notes=notes[-5:],
                 traded_value_missing=sum(1 for b in merged if b.get("traded_value") is None),
                 updated_at_ist=now_ist(), status="ok", store_rev=STORE_REV, **repairs)
    # ---- corporate actions -> adjusted series (D15) ----
    ca = {"checked_from": merged[0]["date"], "checked_to": target, "source": store.SOURCE + " tool get_corporate_actions"}
    if len(event_symbols(sym)) > 1:
        ca["asked_as"] = event_symbols(sym)[0]
    before, kept = entry.get("corporate_actions") or {}, None
    try:
        actions = actions_main if actions_main is not None else _corporate_actions(f, sym, merged[0]["date"], target)
        sf = entry.get("stitched_from")
        if sf and merged[0]["date"] <= sf["last_old_session"]:
            # the old symbol's own split/bonus rows cover the stitched span (DATA-02)
            both = list(actions) + list(_corporate_actions(f, sf["old"], merged[0]["date"], sf["last_old_session"]))
            seen, actions = set(), []
            for a in both:          # NSE may list one event under both symbols: count it once
                k = (a.get("exDate"), a.get("actionType"), (a.get("purpose") or a.get("subject") or "").strip().lower())
                if k not in seen:
                    seen.add(k)
                    actions.append(a)
            ca["also_checked_old_symbol"] = sf["old"]
        actions, kept = _with_known_events(actions, before, merged[0]["date"], target)
    except (SourceDataError, McpError, net.HttpError) as e:
        actions = None
        ca.update(status="CORPORATE_ACTIONS_UNVERIFIED", error=str(e)[:300])
    _adjusted(st, sym, merged, actions, entry, ca, target)
    if kept:
        ca["events_kept"] = kept
        if kept["ask_again"] and merged[-1]["date"] == target:
            entry["ca_checked_through"] = None               # not answered: asked again in this run and at the next slot
    if ca.get("status") != "ok":
        ca["last_known"] = known_events(before)              # a failed lookup must not make the next empty list believable
    man["symbols"][sym] = entry
    return entry


KEPT_EVENT_DAYS = 7
PRICE_EVENT_TEXT = re.compile(r"demerg|spin.?off|arrangement|amalgam|reduction|consolidation", re.I)


def _event_class(a: dict) -> str | None:
    """What an event does to the price: F = split or bonus, D = dividend, R = rights, O = demerger and the like; None = nothing (a meeting)."""
    kind = a.get("actionType")
    if kind in ("SPLIT", "BONUS"):
        return "F"
    if store.is_dividend_event(a):
        return "D"
    if kind == "RIGHTS" or store.is_rights_event(a):
        return "R"
    return "O" if PRICE_EVENT_TEXT.search(str(a.get("purpose") or "")) else None


def known_events(ca: dict) -> list[dict]:
    """NSE's events as the store last knew them, also after a night on which the lookup failed."""
    return saved_actions(ca) or [dict(a) for a in ca.get("last_known") or []]


def _with_known_events(actions: list[dict], before: dict, frm: str, to: str) -> tuple[list[dict], dict | None]:
    """Last Audit 1, LA06-4: NSE answered an empty list for a share whose events it had given before (TCIEXP on 30 Dec 2026, from the day
    of its new symbol on), and every split and dividend was gone. An event does not un-happen: one that the store knows and the answer lacks
    (same ex-date, same effect on the price) is kept and named, and the share is asked again (`ask_again`) for KEPT_EVENT_DAYS. After
    that NSE's list is believed when it still holds other known events of the share (then it was corrected); an empty one never is.
    -> (events to use, {"since", "answer", "ask_again", "events"} | None)"""
    key = lambda a: (str(a.get("exDate") or "")[:10], _event_class(a))  # noqa: E731
    have = {key(a) for a in actions}
    known = [a for a in known_events(before) if _event_class(a) and frm < key(a)[0] <= to]
    gone = [a for a in known if key(a) not in have]
    if not gone:
        return actions, None
    was = before.get("events_kept") or {}
    same = {key(a) for a in was.get("events") or []} & {key(a) for a in gone}
    since = was["since"] if same else to
    old = (dt.date.fromisoformat(to) - dt.date.fromisoformat(since)).days >= KEPT_EVENT_DAYS
    some = len(gone) < len(known)
    if old and some:
        return actions, None
    return list(actions) + gone, {"since": since, "answer": "others are there" if some else "none of them", "ask_again": not old,
                                  "events": [{k: a.get(k) for k in ("exDate", "actionType", "purpose")} for a in gone]}


_RENAMES: dict | None = None
_OVERRIDES: dict | None = None


def _ca_override_rows(sym: str, stitched_from: dict | None = None) -> list[dict]:
    """The ACCEPTED reviewed corporate-action override rows of `sym` (engine/config/corporate_action_overrides.json). A company
    whose history under its old symbol is joined (manifest stitched_from) keeps the rows of the old symbol up to its last
    session (audit 1, P6-4: the bonus of INFIBEAM of 2022 is one of CCAVENUE); a row of its own on the same day wins."""
    global _OVERRIDES
    if _OVERRIDES is None:
        _OVERRIDES = ca_overrides.load()
    rows = list(_OVERRIDES["accepted"].get(sym) or [])
    sf = stitched_from or {}
    if sf.get("old") and sf.get("last_old_session"):
        own = {r["ex_date"] for r in rows}
        rows += [r for r in _OVERRIDES["accepted"].get(sf["old"]) or [] if r["ex_date"] <= sf["last_old_session"] and r["ex_date"] not in own]
    return rows


def _rename_row(sym: str) -> dict | None:
    """The ACCEPTED rename row whose new symbol is `sym` (engine/config/symbol_renames.json), else None."""
    global _RENAMES
    if _RENAMES is None:
        _RENAMES = renames.load()
    return _RENAMES["accepted"].get(sym)


def _stitch_pending(entry: dict, row: dict, start: str, target: str) -> bool:
    """True until the old symbol's history has been joined once (only when it reaches into the window; a failed
    stitch is tried again at the next target session, never twice for the same one)."""
    if row["last_old_session"] < start or entry.get("stitch_failed_target") == target:
        return False
    return (entry.get("stitched_from") or {}).get("old") != row["old"]


def _stitch_symbol(st: Path, man: dict, f: Fetcher, sym: str, target: str, start: str, old: list[dict],
                   entry: dict, row: dict) -> dict:
    """Fetch the OLD symbol up to its last session, join it in front of the new symbol's bars (the stored ones,
    or a fresh fetch when nothing is stored) and rebuild the adjusted series. The join is checked on the
    fetched bars (renames.stitch); if it fails nothing changes except a note, and the normal update runs."""
    new_bars = old
    notes: list = []
    if not new_bars or new_bars[-1]["date"] < target:
        rows, notes = f.chunks("get_stock_history", "symbol", sym, 3, target,
                               new_bars[-1]["date"] if new_bars else start)
        new_bars, _ = store.merge_refetch(new_bars, store.bars_from_mcp(rows)) if new_bars \
            else (store.bars_from_mcp(rows), 0)
    orows, onotes = f.chunks("get_stock_history", "symbol", row["old"], 3, row["last_old_session"], start)
    old_bars = [b for b in store.bars_from_mcp(orows) if b["date"] >= start]
    merged, why = renames.stitch(old_bars, new_bars, row, _RENAMES["tolerance_inr"] if _RENAMES else 0.01)
    if why:
        entry["stitch_error"] = why[:300]
        entry["stitch_failed_target"] = target
        entry["stitched_from"] = None
        man["symbols"][sym] = entry
        notes.append(f"STITCH_FAILED {row['old']}->{sym}: {why}")
        if not new_bars:
            entry.update(status="failed", error="no history rows", notes=notes[-5:], updated_at_ist=now_ist())
            return entry
        merged = new_bars
    else:
        entry.pop("stitch_error", None)
        entry.pop("stitch_failed_target", None)
        entry["stitched_from"] = {"old": row["old"], "last_old_session": row["last_old_session"],
                                  "old_rows": sum(1 for b in merged if b["date"] <= row["last_old_session"]),
                                  "basis": "engine/config/symbol_renames.json (prev close = old last close)"}
        notes.append(f"STITCHED {row['old']} up to {row['last_old_session']} into {sym}")
    merged = [b for b in merged if b["date"] <= target]
    merged, repairs = _repair_series(f, sym, merged, entry)
    return _store_and_adjust(st, man, f, sym, target, start, merged, entry, notes + onotes, repairs)


def _adjusted(st: Path, sym: str, raw: list[dict], actions: list[dict] | None, entry: dict, ca: dict,
              target: str) -> None:
    """Write adj/<sym> from NSE's split/bonus factors after the price check, or withhold it and flag
    CORPORATE_ACTIONS_UNVERIFIED (lookup failed, factor unusable, or factor contradicted by prices)."""
    flags = []
    if actions is not None:
        # batch B2 (contract 6C-M1): the NSE MCP DIVIDEND rows of the whole window, read by
        # backtest.dividend_events(); kept even when a split/bonus factor fails its price check below
        ca["dividend_events"] = [{k: a.get(k) for k in ("exDate", "actionType", "purpose")}
                                 for a in actions if a.get("actionType") == "DIVIDEND"]
        ca["dividend_lookup"] = {"status": "ok", "target": target}
        # batch 6C step 6.4 (decision 9, DATA-07): reviewed overrides first; NSE's own list is kept beside them
        rows = _ca_override_rows(sym, entry.get("stitched_from"))
        if rows:
            nse_actions = [dict(a) for a in actions]
            actions, ov_report = ca_overrides.apply(sym, actions, raw, rows)
            ca["overrides"] = ov_report
            if any(r["status"] == "APPLIED" for r in ov_report):
                ca["nse_split_bonus_events"] = [{k: a.get(k) for k in ("exDate", "actionType", "purpose", "adjustmentFactor")}
                                                for a in nse_actions if a.get("actionType") in ("SPLIT", "BONUS")]
        try:
            bars = [{"date": b["date"], "open": b["open"], "high": b["high"], "low": b["low"], "close": b["close"],
                     "prevClose": b["prev_close"], "volume": b["volume"]} for b in raw]
            _, applied = adjust_for_corporate_actions(bars, actions)
            keep, bad, unchecked = store.check_factors(raw, applied)
            ca.update(applied=keep,
                      split_bonus_events=[{k: a.get(k) for k in ("exDate", "actionType", "purpose", "adjustmentFactor")}
                                          for a in actions if a.get("actionType") in ("SPLIT", "BONUS")],
                      other_events=[{k: a.get(k) for k in ("exDate", "actionType", "purpose", "override") if a.get(k) is not None}
                                    for a in actions if a.get("actionType") not in ("SPLIT", "BONUS", "DIVIDEND")],
                      unchecked_factors=[a["exDate"] for a in unchecked])
            if bad:
                raise SourceDataError("NSE factor contradicted by the prices: " + "; ".join(
                    f"{b['exDate']} {b['actionType']} factor {b['factor']} ({b.get('purpose')}) but raw close moved "
                    f"x{b['raw_move']} ({b['from']}->{b['to']})" for b in bad))
            ca["status"] = "ok"
        except SourceDataError as e:
            ca.update(status="CORPORATE_ACTIONS_UNVERIFIED", error=str(e)[:400])
    first, last = raw[0]["date"], raw[-1]["date"]
    # G044 (B2-3): reviewed DEMERGER_PRICE_FACTOR rows that passed the open / T-1 close check (ca_overrides.apply)
    pf = [{"exDate": r["ex_date"], "actionType": r["event"], "factor": r["factor"]}
          for r in ca.get("overrides") or [] if r.get("event") in ca_overrides.PRICE_FACTOR_EVENTS
          and r.get("status") == "APPLIED" and ca.get("status") == "ok"]
    if ca.get("overrides") is not None:
        ca["price_factors"] = pf
    pf_dates = {e["exDate"] for e in pf}
    demergers = sorted({a["exDate"] for a in ca.get("other_events", [])
                        if "demerger" in (a.get("purpose") or "").lower() and first < a["exDate"] <= last} | pf_dates)
    # an adjusted demerger keeps a flag of its own (G134: the browser still checks Jay's cost basis of an old lot)
    flags += [f"DEMERGER_ADJUSTED {d}" if d in pf_dates else f"DEMERGER_UNADJUSTED {d}" for d in demergers]
    if ca.get("status") == "ok":
        # G211 (MB-5, D15; lead's flag-only ruling 17 Dec 2026): every rights ex-date is flagged for review; NO rights
        # factor is applied and nothing goes into price_factors (store.rights_factor_events stays unused here)
        rights_rows = store.rights_ex_dates(raw, ca.get("other_events"))
        if rights_rows:
            ca["rights"] = rights_rows
        flags += [f"RIGHTS_UNADJUSTED {r['ex_date']}" for r in rights_rows]
        # DATA-08: an ex-date whose move is still above 12% after the applied factor is flagged for a human
        res = store.residuals(raw, ca["applied"] + pf, ca.get("other_events"))
        ca["residual_check"] = {"limit_pct": store.RESIDUAL_LIMIT * 100,
                                "flagged": [r for r in res if r["status"] == "RESIDUAL_ABOVE_LIMIT"],
                                "unchecked_gap": [r["ex_date"] for r in res if r["status"] == "UNCHECKED_GAP"]}
        flags += [f"CA_RESIDUAL_ABOVE_12PCT {r['ex_date']}" for r in ca["residual_check"]["flagged"]]
        adj = store.adjust(raw, ca["applied"] + pf)
        # 07-2, P6-2: a jump no listed event explains (a split, bonus or merger of shares NSE's list leaves out, a real crash): the engine gives
        # no BUY and no stop-loss SELL across it until it is reviewed (series_review.json CLEARED or an EQUITY_FACTOR row)
        shares = {c["ex_date"]: c["share"] for c in store.unadjusted_cash_events(raw, ca.get("dividend_events"), [], 0.0)
                  if c["share"]}
        moves = store.unexplained_moves(raw, adj, set(demergers) | {r["ex_date"] for r in ca["residual_check"]["flagged"]}, shares,
                                        other_series={*(entry.get("series_unresolved_dates") or []), *(entry.get("series_repair_pending") or [])})
        if moves:
            ca["unexplained_moves"] = moves
        flags += [f"{ca_overrides.UNEXPLAINED_MOVE} {m['date']}" for m in moves]
        adj_bytes = store.to_csv_bytes(adj, store.ADJ_COLUMNS)
        store.write_gz(store.adj_path(st, sym), adj_bytes)
        entry.update(adj_sha256=store.sha256(adj_bytes), adjusted_status=store.ADJUSTED_STATUS)
    else:
        store.adj_path(st, sym).unlink(missing_ok=True)
        entry.update(adj_sha256=None, adjusted_status="not written")
        flags.insert(0, "CORPORATE_ACTIONS_UNVERIFIED")
    entry["flags"] = flags + list(entry.get("flags_series") or [])
    entry["corporate_actions"] = ca
    entry["ca_checked_through"] = target if ca.get("status") == "ok" or ca.get("applied") is not None else None


def _hold_quarantined(st: Path, sym: str, entry: dict) -> None:
    """07-1: while the entry carries `quarantine` its adjusted series is withheld and its status is not ok, whatever an
    update wrote (engine: PRICE_SOURCE_FAILED; a held stock has no close to compare, so no stop-loss on a doubtful price)."""
    if entry.get("quarantine") and entry.get("status") in ("ok", QUARANTINED):
        store.adj_path(st, sym).unlink(missing_ok=True)
        entry.update(status=QUARANTINED, adj_sha256=None, adjusted_status="withheld (quarantined)",
                     error=entry["quarantine"].get("why"))


def saved_actions(ca: dict) -> list[dict]:
    """NSE's own event list rebuilt from what the manifest keeps of it (splits / bonuses, other events, dividends), before
    any reviewed override: for rebuilding an adjusted series without a call."""
    return [dict(a) for a in ca.get("nse_split_bonus_events", ca.get("split_bonus_events") or [])] + \
        [dict(a) for a in ca.get("other_events") or [] if not a.get("override")] + \
        [dict(a) for a in ca.get("dividend_events") or []]


def _release_quarantined(st: Path, sym: str, entry: dict, target: str) -> None:
    """The doubtful close is confirmed: status ok and the adjusted series rebuilt from the saved events (no call)."""
    entry.pop("quarantine", None)
    entry.pop("error", None)
    entry["status"] = "ok"
    ca = entry.get("corporate_actions") or {}
    if ca.get("status") == "ok":
        base = {k: ca[k] for k in ("checked_from", "checked_to", "source", "also_checked_old_symbol", "asked_as", "events_kept") if k in ca}
        _adjusted(st, sym, store.read_bars(store.raw_path(st, sym)), saved_actions(ca), entry, base, target)


def _repair_series(f: Fetcher, sym: str, bars: list[dict], entry: dict) -> tuple[list[dict], dict]:
    """Drop rows of non-normal series (BL block deals, T0, N1/N3 debentures, ...) and re-query those
    dates in 1-month windows (one call covers every such date in the month before its end date).
    A date whose window still has no normal-series row is recorded in series_unresolved_dates and
    not retried, except (07-8) the ones of the last 3 months, once a week (NSE's MCP keeps one row per symbol and date, so the EQ row is lost at the source:
    e.g. BRITANNIA 2021-12..2024-05 holds only its N3 debenture rows). Dates left over when the
    per-run call cap is reached go to series_repair_pending and are tried on the next run."""
    keep, dropped = store.normal_series(bars)
    have = {b["date"] for b in keep}
    tried = set(entry.get("series_unresolved_dates") or [])
    carried = set(entry.get("series_repair_pending") or [])
    last = bars[-1]["date"] if bars else None
    asked_on = entry.get("unresolved_asked_on")
    recent = {d for d in tried if last and d >= months_back(dt.date.fromisoformat(last), RETRY_UNRESOLVED_MONTHS).isoformat()}
    if recent and (not asked_on or (dt.date.fromisoformat(last) - dt.date.fromisoformat(asked_on)).days
                   >= RETRY_UNRESOLVED_DAYS):
        carried, tried, asked_on = carried | recent, tried - recent, last
    if entry.get("store_rev") == 2:          # rev 2 marked dates unresolved without trying them all
        carried, tried = carried | tried, set()
    # Batch 4 (D240): a row from the company's SME time is no row that hides an EQ one: not asked again, no gap, only counted
    sme = sorted(b["date"] for b in dropped if b.get("series") in store.SME_SERIES)
    todo = sorted(({b["date"] for b in dropped} | carried) - have - tried - set(sme), reverse=True)
    fixed, unresolved, pending, faults, calls = [], [], [], [], 0
    left = list(todo)
    sf = entry.get("stitched_from") or {}
    while left:
        end = left[0]
        if calls >= MAX_REPAIR_CALLS:
            pending = sorted(left)
            break
        calls += 1
        lo = months_back(dt.date.fromisoformat(end), 1).isoformat()
        # audit #3 C11: before a rename NSE has the bars under the OLD symbol only (as _full_refetch and _spot_ask)
        old_name = bool(sf.get("old") and sf.get("last_old_session")) and end <= sf["last_old_session"]
        if sf.get("last_old_session") and not old_name:
            lo = max(lo, sf["last_old_session"])
        window = [d for d in left if lo < d <= end]
        try:
            data, _ = f.rows("get_stock_history", {"symbol": sf["old"] if old_name else sym, "months": 1, "endDate": end})
            rows = [r for r in data["data"] if r.get("date") in set(window)]
        except SourceDataError:                       # P6-6: not an answer about these dates: they are asked again
            faults += window
            left = [d for d in left if d not in set(window)]
            continue
        good, _ = store.normal_series(store.bars_from_mcp(rows))
        got = {b["date"]: b for b in good}
        for d in window:
            if d in got:
                keep.append(got[d])
                fixed.append(d)
            else:
                unresolved.append(d)
        left = [d for d in left if d not in set(window)]
    keep.sort(key=lambda b: b["date"])
    # a date NSE gave back meanwhile is no gap any more (a bar from the PC files stays listed: NSE still lacks it)
    all_unresolved = sorted((tried | set(unresolved)) - ({b["date"] for b in keep} - _pc_dates(entry)))
    info = {"series_rows_dropped": [{"date": b["date"], "series": b.get("series")} for b in dropped][:50],
            "series_dates_repaired": sorted(set(entry.get("series_dates_repaired") or []) | set(fixed)),
            "series_unresolved_dates": all_unresolved, "series_repair_pending": sorted({*pending, *faults})}
    if sme:
        info["sme_sessions"] = {"first": sme[0], "last": sme[-1], "rows": len(sme)}
    if all_unresolved and last:
        info["unresolved_asked_on"] = asked_on or last
    info["flags_series"] = []
    if all_unresolved:
        info["flags_series"] = [f"SOURCE_SERIES_COLLISION: {len(all_unresolved)} session(s) have no normal-series "
                                "row in NSE's MCP (another series stored instead); left as gaps"]
    return keep, info


CA_RETRY_WAITS = (20, 60)  # NSE's MCP fetches corporate actions live from NSE and sometimes answers
                           # "could not be fetched from NSE right now ... try again shortly"


def _corporate_actions(f: Fetcher, sym: str, frm: str, to: str) -> list[dict]:
    for wait in CA_RETRY_WAITS + (None,):
        try:
            return corporate_events(f.call, sym, frm, to)
        except SourceDataError as e:
            if wait is None or "try again" not in str(e).lower():
                raise
            f.sleep(wait)
    raise AssertionError("unreachable")


def update_index(st: Path, man: dict, f: Fetcher, name: str, target: str) -> dict:
    entry = man["indices"].get(name, {})
    old = store.read_bars(store.index_path(st, name))
    if old and old[-1]["date"] >= target:
        return entry
    start = months_back(dt.date.fromisoformat(target), HISTORY_MONTHS).isoformat()
    stop = old[-1]["date"] if old else start
    rows, notes = f.chunks("get_index_history", "indexName", name, 12, target, stop)
    new = store.bars_from_mcp(rows, store.MCP_INDEX_FIELDS)
    merged, revisions = store.merge_bars(old, new)
    if revisions:
        rows, notes = f.chunks("get_index_history", "indexName", name, 12, target, start)
        merged, kept = store.merge_refetch(old, store.bars_from_mcp(rows, store.MCP_INDEX_FIELDS))   # DATA-17
        notes.append(f"REVISION refetch: {revisions[:3]}" + (f"; {kept} stored bar(s) kept" if kept else ""))
    merged = [b for b in merged if b["date"] <= target]
    if not merged:
        entry.update(status="failed", notes=notes[-5:], updated_at_ist=now_ist())
        man["indices"][name] = entry
        return entry
    data = store.to_csv_bytes(merged, store.INDEX_COLUMNS)
    store.write_gz(store.index_path(st, name), data)
    entry.update(status="ok", first_date=merged[0]["date"], last_date=merged[-1]["date"], rows=len(merged),
                 sha256=store.sha256(data), source=store.SOURCE + " tool get_index_history",
                 kind="price index (not TRI)", notes=notes[-5:], updated_at_ist=now_ist(),
                 history_starts_late=merged[0]["date"] > start)
    if merged[0]["date"] > start:
        entry["history_limit"] = (f"NSE MCP index history starts {merged[0]['date']} (checked 7 Dec 2026: 'No data' "
                                  "for earlier windows under every listed name). Older index levels and all TRI "
                                  "must come from niftyindices manual downloads (PROJECT_MASTER section 5).")
    man["indices"][name] = entry
    return entry


def load_sector_indices(path: Path | None = None) -> tuple[list[str], str | None]:
    """-> (the distinct index names of engine/config/sector_index_map.json minus INDICES, error or None). A missing or
    broken map gives ([], reason): the store run goes on without sector indices."""
    try:
        from decision import sector_trend
        names = sector_trend.index_names(sector_trend.load_map(path or SECTOR_MAP))
        return [n for n in names if n not in INDICES], None
    except Exception as e:  # noqa: BLE001 - display data only; never stops the store run
        return [], f"{type(e).__name__}: {str(e)[:200]}"


def update_sector_indices(st: Path, man: dict, f: Fetcher, names: list[str], target: str, log=print) -> None:
    """DH-3 (G166): back-fill / update each sectoral index once per target session. Any fault (source, network, a
    damaged stored file) is caught: the stored bars stay as they were, the entry says failed, and a
    SECTOR_INDEX_FAILED line is logged. Never raises."""
    for name in names or []:
        if name in INDICES:
            continue
        e0 = man["indices"].get(name) or {}
        if e0.get("attempted_target") == target:
            continue                                   # one call per index per evening
        try:
            update_index(st, man, f, name, target)
        except Exception as ex:  # noqa: BLE001 - a sector index must never fail the market-data job
            man["indices"].setdefault(name, {}).update(status="failed", error=f"{type(ex).__name__}: {str(ex)[:250]}",
                                                       updated_at_ist=now_ist())
        e = man["indices"].setdefault(name, {})
        e["kind_group"] = "sectoral"
        e["attempted_target"] = target
        if e.get("status") == "ok" and e.get("last_date") == target:
            e.pop("error", None)
            log(f"sector index {name}: ok {e.get('first_date')}..{e.get('last_date')} rows {e.get('rows')}")
        else:
            why = e.get("error") or (f"no bar for {target}" if e.get("status") == "ok" else "no usable rows")
            log(f"SECTOR_INDEX_FAILED {name}: {why}; stored bars kept (last {e.get('last_date') or 'none'})")


def new_manifest() -> dict:
    return {"schema": 1, "source": store.SOURCE, "adjusted_status": store.ADJUSTED_STATUS,
            "survivorship_limit": SURVIVORSHIP_LIMIT, "history_months": HISTORY_MONTHS,
            "symbols": {}, "indices": {}}


def _quoted_on(f: Fetcher, symbols: list[str], target: str) -> tuple[set[str], dict[str, str]]:
    """P6-6: did these symbols trade on the target session? NSE's quote is asked (one call for 50 of them). -> (symbols with a price of that
    day, {symbol: why it is not known}). LA06-6: "did not trade" is only a quote with an older date, or NSE's own "not found"; an error,
    a symbol that is missing in the answer and a call that failed say nothing."""
    traded, open_ = set(), {}
    for i in range(0, len(symbols), BULK_MAX):
        part = symbols[i:i + BULK_MAX]
        try:
            got = f.call("get_bulk_quote", {"symbols": part})
            why, rows = str(got.get("error") or "not in the answer"), {q.get("symbol"): q for q in got.get("quotes") or []}
        except (McpError, net.HttpError, SourceDataError) as ex:
            why, rows = str(ex), {}
        for s in part:
            q = rows.get(s) or {}
            if q.get("error"):
                if not re.search(r"not found|no data", str(q["error"]), re.I):        # NSE's quote says "not found"
                    open_[s] = str(q["error"])[:120]
            elif q.get("date") == target and q.get("close"):
                traded.add(s)
            elif not q.get("date") or q["date"] >= target:
                open_[s] = why[:120]
    return traded, open_


def latest_session(f: Fetcher) -> str:
    snap = f.call("get_index_snapshot", {"date": "today", "filter": "Nifty 50"})
    d = snap.get("date")
    if not d:
        raise McpError("index snapshot without a date")
    return d


def run(st: Path, symbols: list[str], f: Fetcher, *, max_symbols: int | None = None,
        budget_s: float | None = None, clock=time.monotonic, log=print, sector_indices: list[str] | None = None,
        run_id: str = "", whole_walk: bool = False) -> int:
    st = Path(st)
    man = store.load_json(st / "manifest.json", new_manifest())
    man.setdefault("symbols", {})
    man.setdefault("indices", {})
    t0 = clock()
    man["run_started_at_ist"] = now_ist()
    target = latest_session(f)
    stored = str(man.get("target_session") or "")
    if target < stored <= today_ist().isoformat():
        # 07-9: an older answer would cut the newer stored bars off, and the short store would then pass as verified
        log(f"SNAPSHOT_WENT_BACK: NSE's index snapshot says {target}, the store already holds {stored}; nothing changed")
        return 3
    man["target_session"] = target
    run_key = f"{target}|{run_id}"                 # 07-1: attempts are counted per job run (all its passes)
    for name in INDICES:
        try:
            e = update_index(st, man, f, name, target)
            log(f"index {name}: {e.get('status')} {e.get('first_date')}..{e.get('last_date')} rows {e.get('rows')}")
        except (McpError, net.HttpError, SourceDataError) as e:
            man["indices"].setdefault(name, {}).update(status="failed", error=str(e)[:300])
            log(f"index {name}: FAILED {e}")
    update_sector_indices(st, man, f, sector_indices or [], target, log=log)
    store.save_json(st / "manifest.json", man)
    # New work first, retries after (DATA-01): a symbol already tried for this target (failed, corporate actions
    # not verified, or no bar while more than the limit have none) must not use up the batch before the others.
    limit = no_bar_limit(len(symbols))
    marked = [s for s in symbols if _no_bar(man["symbols"].get(s, {}), target)]
    fresh, retry = [], []
    start = months_back(dt.date.fromisoformat(target), HISTORY_MONTHS).isoformat()
    for sym in symbols:
        e = man["symbols"].get(sym, {})
        ren = _rename_row(sym)
        if ren and _stitch_pending(e, ren, start, target):
            pass                                   # DATA-02: a complete symbol still gets its rename stitch once
        elif e.get("quarantine") and (e.get("tries") or {}).get("key") != run_key:
            pass                                   # 07-1: a quarantined symbol is refetched once per job run
        elif whole_walk and _walk_pending(e):
            pass                                   # P6-7: the quarters behind two empty ones were never asked
        elif (_complete(e, target) or (len(marked) <= limit and _no_bar(e, target))) \
                and not _dividends_pending(e, target, sym):
            continue                               # batch B2: an entry without dividend rows is read once more
        (retry if e.get("attempted_target") == target else fresh).append(sym)
    retry.sort(key=lambda s: int(man["symbols"].get(s, {}).get("attempt_seq") or 0))     # oldest attempt first
    seq0 = int(man.get("attempt_seq") or 0)       # attempts are numbered across runs (timestamps tie within a second)
    done_now = 0
    for sym in fresh + retry:
        if (max_symbols is not None and done_now >= max_symbols) or (budget_s is not None and clock() - t0 > budget_s):
            break
        try:
            e = update_symbol(st, man, f, sym, target, whole_walk)
            log(f"{sym}: {e.get('status')} {e.get('first_date')}..{e.get('last_date')} rows {e.get('rows')} "
                f"ca {e.get('corporate_actions', {}).get('status')} calls {f.calls}")
        except (McpError, net.HttpError, SourceDataError) as ex:
            man["symbols"].setdefault(sym, {}).update(status="failed", error=str(ex)[:300], updated_at_ist=now_ist())
            log(f"{sym}: FAILED {ex}")
        e = man["symbols"].setdefault(sym, {})
        man["attempt_seq"] = int(man.get("attempt_seq") or 0) + 1
        e["attempted_target"], e["attempt_seq"] = target, man["attempt_seq"]
        t = e.get("tries") or {}
        e["tries"] = {"key": run_key, "n": int(t.get("n") or 0) + 1 if t.get("key") == run_key else 1}
        _hold_quarantined(st, sym, e)
        e.pop("short_answer_for", None)
        if (target in (e.get("series_repair_pending") or []) and e.get("last_date") != target) or _events_open(e, target):
            e["short_answer_for"] = target         # P6-6: the lookup of the share's own row of the day failed; LA06-4: of its events
        if e.get("short_answer_for"):
            e.pop("no_bar_for_target", None)
        elif (e.get("status") in ("ok", QUARANTINED) and _rev_ok(e) and e.get("ca_checked_through") == target
                and e.get("last_date") and e["last_date"] < target):
            e["no_bar_for_target"] = target
            log(f"{sym}: NO BAR for {target} (last stored {e['last_date']}); corporate actions checked through "
                f"{target}; counted as done for this target if at most {limit} symbols have none")
        else:
            e.pop("no_bar_for_target", None)
        done_now += 1
        store.save_json(st / "manifest.json", man)
    # "starts late" = more than a week after the 60-month start (NSE's MCP history begins 2021-12-07,
    # 3 days after a 60-month window from 2026-12-04 would start); refreshed for every entry each run
    late_after = (dt.date.fromisoformat(months_back(dt.date.fromisoformat(target), HISTORY_MONTHS).isoformat())
                  + dt.timedelta(days=7)).isoformat()
    for e in list(man["symbols"].values()) + list(man["indices"].values()):
        if e.get("first_date"):
            e["history_starts_late"] = e["first_date"] > late_after
    for name, e in man["indices"].items():
        if e.get("history_starts_late") and not e.get("history_limit"):
            e["history_limit"] = (f"NSE MCP index history starts {e['first_date']} (checked 7 Dec 2026: 'No data' "
                                  "for earlier windows under every listed name). Older index levels and all TRI "
                                  "must come from niftyindices manual downloads (PROJECT_MASTER section 5).")
    man["universe_symbols"] = len(symbols)
    # P6-6: "no price that day" is NSE's word only when its quote has none either. A day whose row is another paper
    # (series_unresolved_dates) is known already; a symbol is asked about in the pass that fetched it, never twice for nothing.
    ask = [s for s in symbols if _no_bar(e := man["symbols"].get(s, {}), target) and int(e.get("attempt_seq") or 0) > seq0
           and target not in (e.get("series_unresolved_dates") or [])]
    traded, not_known = _quoted_on(f, ask, target)
    for s in sorted({*traded, *not_known}):
        man["symbols"][s].pop("no_bar_for_target")
        man["symbols"][s]["short_answer_for"] = target
        log(f"{s}: SHORT ANSWER: " + (f"NSE's quote has a price of {target}, its history ends {man['symbols'][s]['last_date']}; asked again"
                                      if s in traded else f"not known whether it traded on {target} ({not_known[s]}); asked again"))
    if not_known:
        log(f"::warning::NSE's quote did not say whether {', '.join(sorted(not_known)[:20])} traded on {target}: "
            f"{next(iter(not_known.values()))}")
    no_bar = [s for s in symbols if _no_bar(man["symbols"].get(s, {}), target)]
    accepted = len(no_bar) <= limit
    pending = [s for s in symbols if not _complete(man["symbols"].get(s, {}), target)
               and not (accepted and s in set(no_bar))]
    short = man["short_answers"] = [s for s in pending if man["symbols"].get(s, {}).get("short_answer_for") == target]
    failed_this_target = [s for s in pending if (man["symbols"].get(s, {}).get("status") == "failed" or s in short)
                          and int(man["symbols"][s].get("attempt_seq") or 0) > seq0]      # tried in THIS run
    man["pending"] = pending
    # symbols with no bar on the target session: done for this target when at most no_bar_limit (else also pending)
    man["no_bar_for_target"] = no_bar
    man["no_bar_limit"] = limit
    man["updated_at_ist"] = now_ist()
    store.save_json(st / "manifest.json", man)
    log(f"target {target}: {len(symbols) - len(pending)}/{len(symbols)} complete, {len(pending)} pending, "
        f"{len(no_bar)} without a bar for the target (limit {limit}"
        + ("" if accepted else "; over the limit: kept pending") + f"), {f.calls} calls this run")
    # symbols that failed in this pass do not keep the loop alive forever; 07-1: with a run id each gets one more
    # attempt in the same job run (a single transient fault on the last symbol used to end the evening)
    again = [s for s in failed_this_target if run_id and man["symbols"][s]["tries"]["n"] < MAX_ATTEMPTS_PER_RUN]
    if again:
        log(f"target {target}: {len(again)} symbol(s) with a failed or short answer get one more attempt in this run: {', '.join(again[:10])}")
    left = [s for s in pending if s not in failed_this_target or s in again]
    # 11 Dec 2026 fix: the one-time dividend re-read (batch B2) must also keep the pass loop alive, else only the
    # first batch of a run gets it (the run of 11 Dec filled 40 of 500). Kept apart from `pending` (the skip gate and
    # VERIFIED-OK read that); an entry whose re-read failed is marked tried for this target, so this list ends.
    div_left = [s for s in symbols if _dividends_pending(man["symbols"].get(s, {}), target, s)]
    man["dividend_pending"] = div_left
    store.save_json(st / "manifest.json", man)
    if div_left:
        log(f"target {target}: {len(div_left)} symbol(s) still waiting for the one-time dividend re-read")
    return 10 if (left or div_left) else 0


# ---------------- verification / coverage report ----------------
VERIFY_FAILED_EXIT = 4
COVERAGE_WINDOW_SESSIONS = 260   # W3.1c: look at the last 260 store sessions ...
COVERAGE_RED_RUN = 5             # ... a run of MORE than 5 consecutive missing sessions is RED (report only)
S4_WINDOW_SESSIONS = 253         # the live S4 gate (model.json lookback_sessions / max_price_gap_sessions_12m)
S4_MAX_GAPS = 5
GAP_CAUSES = ("SOURCE_SERIES_COLLISION", "REPAIR_PENDING", "NO_ROW_FROM_SOURCE")
GAP_CAUSE_TEXT = {
    "SOURCE_SERIES_COLLISION": "NSE's MCP keeps one row per symbol and date; for these dates get_stock_history returned "
                               "a row of another series (bond/NCD series such as N3/ND/N7/NB, or T0) and a 1-month "
                               "re-query had no EQ row either (manifest series_unresolved_dates)",
    "REPAIR_PENDING": "a non-EQ row was seen and the 1-month re-query is still queued (series_repair_pending)",
    "NO_ROW_FROM_SOURCE": "get_stock_history returned no row at all for the date (no other series seen)",
}


def gap_causes(entry: dict, dates: list[str], calendar: list[str], not_traded=()) -> dict:
    """Why a stored symbol misses store sessions (W3.1b), from what the market_data job itself recorded in the
    manifest - nothing is guessed. Counts missing sessions inside [first, last] by cause, plus the non-EQ rows
    seen BEFORE the first stored EQ date (a 'late start' that may be collision-truncated history, not a
    listing: VERIFY the listing date) -> {"counts", "cause", "pre_first_date_collision_sessions"}."""
    counts = {c: 0 for c in GAP_CAUSES}
    if not dates:
        return {"counts": counts, "cause": None, "pre_first_date_collision_sessions": 0}
    have, first, last = set(dates) | set(not_traded), dates[0], dates[-1]   # 6C step 6.2: NOT_TRADED is no gap
    unresolved = set(entry.get("series_unresolved_dates") or [])
    pending = set(entry.get("series_repair_pending") or [])
    for d in calendar:
        if first <= d <= last and d not in have:
            counts["SOURCE_SERIES_COLLISION" if d in unresolved else
                   "REPAIR_PENDING" if d in pending else "NO_ROW_FROM_SOURCE"] += 1
    pre = sum(1 for d in unresolved | pending if d < first)
    main = max(GAP_CAUSES, key=lambda c: (counts[c], -GAP_CAUSES.index(c))) if any(counts.values()) else None
    return {"counts": counts, "cause": main, "pre_first_date_collision_sessions": pre}


def coverage_check(dates: list[str], calendar: list[str], window: int = COVERAGE_WINDOW_SESSIONS,
                   red_run: int = COVERAGE_RED_RUN, not_traded=()) -> dict:
    """W3.1c: missing store sessions of one symbol inside the last `window` sessions (only from its first stored
    date on, so a new listing is not a gap; sessions after its last stored date DO count). RED when the
    longest run of consecutive missing sessions is more than `red_run`. Also the live S4 count (missing sessions
    in the last 253). Report only - never fails a job."""
    win = calendar[-window:] if window else list(calendar)
    have = set(dates) | set(not_traded)        # 6C step 6.2: a session proven NOT_TRADED is not missing
    first = dates[0] if dates else None
    longest, run, best, cur_from = 0, 0, (None, None), None
    missing = 0
    for d in win:
        miss = first is not None and d >= first and d not in have
        if miss:
            missing += 1
            if run == 0:
                cur_from = d
            run += 1
            if run > longest:
                longest, best = run, (cur_from, d)
        else:
            run = 0
    s4_win = calendar[-S4_WINDOW_SESSIONS:]
    s4 = sum(1 for d in s4_win if first is not None and d >= first and d not in have)
    return {"missing_in_window": missing, "longest_run": longest, "longest_from": best[0], "longest_to": best[1],
            "red": longest > red_run, "s4_missing_253": s4, "s4_excluded": s4 > S4_MAX_GAPS}


GATED_CAUSES = ("SOURCE_SERIES_COLLISION", "NO_ROW_FROM_SOURCE")
GATED_RULE = ("DATA-03 (confirmed 10 Dec 2026): NSE's MCP keeps one row per symbol and date and returns a bond/NCD or T0 "
              "series instead of EQ on these dates (SOURCE_SERIES_COLLISION: manifest series_unresolved_dates, inside "
              "the stored span and before the first EQ date), or returns no row at all although the next bar's own "
              "previous close proves a trade (NO_ROW_FROM_SOURCE). Every MCP tool reads the same cache, so nothing can "
              "be re-fetched from GitHub; the route is NSE archive bhavcopies from Jay's PC later (W13).")


def gated_sessions(entry: dict, causes: dict | None) -> dict | None:
    """Batch 6C step 6.2 (DATA-03): the sessions of one symbol that the allowed source cannot give back."""
    coll = len(set(entry.get("series_unresolved_dates") or []))
    no_row = ((causes or {}).get("counts") or {}).get("NO_ROW_FROM_SOURCE", 0)
    if not coll and not no_row:
        return None
    return {"SOURCE_SERIES_COLLISION": coll, "NO_ROW_FROM_SOURCE": no_row, "sessions": coll + no_row}


def _membership_check(man: dict, cal: list[str]) -> dict:
    """6C step 6.3 (DATA-14): pre-listing member rows and index sizes; report only, never fails the job."""
    try:
        import index_history
        from universe import membership_check
        m = index_history.build()
        return membership_check.report(m, man.get("symbols") or {}, cal, ("nifty500", "nifty200", "smallcap250"),
                                       index_history.EXPECTED_SIZE, membership_check.renamed_symbols())
    except Exception as e:          # noqa: BLE001 - a report block must never break verify
        return {"error": f"{type(e).__name__}: {str(e)[:200]}"}


REFERENCE_CALENDAR = ENGINE / "config" / "benchmarks" / "nifty50_price.csv"


def sessions_without_source_bars(cal: list[str], path: Path | None = None) -> list[str]:
    """Official NSE Indices NIFTY 50 trading days inside the store calendar's range that the store calendar lacks
    (no stored symbol has a bar on them). [] when the file is missing (nothing is proven)."""
    if not cal:
        return []
    try:
        with open(path or REFERENCE_CALENDAR, encoding="utf-8", newline="") as fh:
            ref = {r["date"] for r in csv.DictReader(fh) if r.get("date")}
    except (OSError, KeyError, csv.Error):
        return []
    have = set(cal)
    return sorted(d for d in ref if cal[0] <= d <= cal[-1] and d not in have)


def _bad_symbols(rep: dict) -> tuple[list[dict], int, int | None]:
    """-> (symbols not ok, bad symbols in all = those + no bar on the target session or a short answer, the limit or None when the report
    does not say how many symbols the universe has: then any bad symbol fails, as before 07-1)."""
    rows = rep.get("symbols_missing_or_failed") or []
    no_bar = {*((rep.get("no_bar_for_target") or {}).get("symbols") or []), *(rep.get("short_answers") or [])}
    n = rep.get("universe_symbols")
    return rows, len({m["symbol"] for m in rows} | no_bar), bad_symbol_limit(n) if isinstance(n, int) else None


def _symbol_line(m: dict) -> str:
    return f"SYMBOL_NOT_OK {m['symbol']} ({m.get('status')}{': ' + str(m['error'])[:120] if m.get('error') else ''})"


def _mismatch_line(c: dict) -> str:
    return (f"{c.get('symbol')} {c.get('date')}: stored {c.get('stored_close')} vs NSE {c.get('nse_close')}"
            + (f", NSE history {c['history_close']}" if "history_close" in c else "")
            + (f" ({c['error']})" if c.get("error") else "") + (f" -> {c['resolution']}" if c.get("resolution") else ""))


def verify_failures(rep: dict) -> list[str]:
    """Reasons a verify report must fail the job (07-1; the module text lists the rules). The bad-symbol limit is the
    engine's own min_store_coverage tolerance. A spot check with status MISMATCH was not asked again (or is a report
    written before 07-1) and fails alone; STORE_WRONG / UNRESOLVED rows fail from the second on, repaired or not - a
    second wrong close out of 20 means a wrong store, not a wrong bar. A row without a `status` (before G271) keeps the
    old rule: not matched = mismatch. An offline report has no spot checks."""
    bad, n_bad, limit = _bad_symbols(rep)
    # LA06-3: an evening on which no share at all has a price of the day has no "failed" symbol, only days without a bar
    over = bool(bad) if limit is None else n_bad > (limit if bad else max(1, limit))
    out = [_symbol_line(m) for m in bad] if over else []
    if over and limit is not None:
        out.insert(0, f"TOO_MANY_BAD_SYMBOLS {n_bad} (not ok or no bar on the target session), limit {limit}")
    sc = rep.get("spot_checks") or {}
    rows = sc.get("rows") or []
    out += ["SPOT_CHECK_MISMATCH " + _mismatch_line(c) for c in rows
            if not c.get("match") and c.get("status") not in ("UNVERIFIABLE", "LOOKUP_DISAGREES") + STORE_ERRORS]
    wrong = [c for c in rows if c.get("status") in STORE_ERRORS]
    if len(wrong) > 1:
        out += ["SPOT_CHECK_MISMATCH " + _mismatch_line(c) + f" [{c['status']}]" for c in wrong]
    odd = [c for c in rows if c.get("status") == "LOOKUP_DISAGREES"]
    if len(odd) > int(SPOT_CHECK_MAX_LOOKUP_DISAGREES_SHARE * (sc.get("n") or 0)):
        out += ["SPOT_CHECK_MISMATCH " + _mismatch_line(c) + " [LOOKUP_DISAGREES]" for c in odd]
    if sc.get("unverifiable_end", 0) > sc.get("max_unverifiable", 0):
        out.append(f"SPOT_CHECK_UNVERIFIABLE {sc['unverifiable_end']} of {sc.get('n')} spot checks ended without an "
                   f"NSE answer after {sc.get('replacements')} replacement draw(s) (limit {sc.get('max_unverifiable')}"
                   f"): " + ", ".join(sc.get("unverifiable") or []))
    cf = sc.get("confirm") or {}
    if cf and cf["unverifiable"] > cf["max_unverifiable"]:
        out.append(f"SPOT_CHECK_UNVERIFIABLE {cf['unverifiable']} of the {cf['n']} confirming checks after a wrong close "
                   f"had no NSE answer (limit {cf['max_unverifiable']})")
    ch = rep.get("prev_close_chain") or {}
    if limit is not None and len(ch.get("symbols") or []) > limit:
        out.append(f"PREV_CLOSE_CHAIN {len(ch['symbols'])} symbol(s) hold a close that is not the next bar's own "
                   f"previous close (limit {limit}): " + ", ".join(ch["symbols"][:20]))
    return out


def verify_warnings(rep: dict) -> list[str]:
    """07-1: the faults that did not fail the job (market_data.yml shows them as ::warning::)."""
    out = []
    bad, n_bad, limit = _bad_symbols(rep)
    if bad and limit is not None and n_bad <= limit:
        out += [_symbol_line(m) + f"; left out by the engine ({n_bad} bad symbol(s), limit {limit})" for m in bad]
    failed = "\n".join(verify_failures(rep))
    for c in (rep.get("spot_checks") or {}).get("rows") or []:
        if c.get("status") in STORE_ERRORS + ("LOOKUP_DISAGREES",) and f" {_mismatch_line(c)}" not in failed:
            out.append(f"SPOT_CHECK_{c['status']} " + _mismatch_line(c))
    out += [f"EVENTS_KEPT {r['symbol']}: since {r['since']} NSE's list lacks {len(r['events'])} event(s) the store knows ({r['answer']}): "
            + ", ".join(f"{a['exDate']} {a['purpose']}" for a in r["events"][:5]) for r in rep.get("events_kept") or []]
    out += [f"QUARANTINE_RELEASED {x}" for x in rep.get("quarantine_released") or []]
    out += [f"UNEXPLAINED_MOVE {m['symbol']} {m['date']}: close {m['prev_close']} on {m['prev_date']} -> open {m['open']}, close {m['close']}; "
            f"NSE's previous close x{m.get('nse_base_move')}; "
            "check for a split, bonus or merger of shares NSE's list leaves out (no BUY, no stop-loss SELL until reviewed)"
            for m in (rep.get("unexplained_moves") or {}).get("open") or []]
    ch = rep.get("prev_close_chain") or {}
    if ch.get("symbols") and "PREV_CLOSE_CHAIN" not in failed:
        out.append("PREV_CLOSE_CHAIN " + ", ".join(f"{r['symbol']} {r['date']} {r['close']} vs {r['next_prev_close']} on "
                                                   f"{r['next_date']}" for r in ch["rows"][:10]))
    return out


# G271 (AR-D39, D145): NSE's get_ltp_by_date serves only a rolling window of about 5 years (18 Dec 2026: APARINDS
# 2021-12-13 None, 2021-12-20 742.1). Spot checks draw only bars on or after target session minus
# SPOT_CHECK_WINDOW_MONTHS: 54 months keeps a 6-month margin inside that window (its exact edge is not published and
# may move by days), yet still covers ~90% of the 60-month store. The manifest's `history_complete_from` is NOT used
# as the start: it is fixed on the day a symbol was first backfilled (target - 60 months), while NSE's window rolls
# forward every session, so it drifts outside the window (that is how APARINDS 2021-12-13 was drawn).
SPOT_CHECK_WINDOW_MONTHS = 54
# A None / unreadable / error answer is UNVERIFIABLE: one replacement pair is drawn for it (same seeded rng, a pair
# not drawn before), at most SPOT_CHECK_MAX_REPLACEMENTS per run - half of the default 20 checks, so a dead lookup
# costs at most 10 extra calls.
SPOT_CHECK_MAX_REPLACEMENTS = 10
# The job fails when more than this share of the planned checks end with no NSE answer (after replacements): at
# least 80% of the planned checks (16 of 20) must be real price comparisons, else the check proves too little.
SPOT_CHECK_MAX_UNVERIFIABLE_SHARE = 0.20
SPOT_CHECK_TOLERANCE = 0.005
# 07-1: what a mismatch turned out to be after NSE's own history row for that date was asked again.
STORE_ERRORS = ("STORE_WRONG", "UNRESOLVED")
# NSE's lookup contradicting NSE's own history (which the store equals) is a fault of the lookup, e.g. a bond price;
# more than this share of the planned checks (2 of 20) proves nothing about the store any more: fail.
SPOT_CHECK_MAX_LOOKUP_DISAGREES_SHARE = 0.10


def _spot_window_from(man: dict, seed: str) -> str | None:
    """First date the spot check may draw (inclusive), from the target session; None when no target date is known
    (then every bar may be drawn, as before)."""
    try:
        target = dt.date.fromisoformat(str(man.get("target_session") or seed))
    except ValueError:
        return None
    return months_back(target, SPOT_CHECK_WINDOW_MONTHS).isoformat()


def _spot_ask(man: dict, f: Fetcher, sym: str, b: dict | None, window_from: str | None) -> dict:
    """Ask NSE for one drawn pair -> row with status MATCH / MISMATCH / UNVERIFIABLE."""
    if b is None:
        return {"symbol": sym, "date": None, "stored_close": None, "tool": "get_ltp_by_date",
                "window_from": window_from, "nse_close": None, "match": False, "status": "UNVERIFIABLE", "error": f"no stored bar on or after {window_from}"}
    row = {"symbol": sym, "date": b["date"], "stored_close": b["close"], "tool": "get_ltp_by_date",
           "window_from": window_from}
    # A stitched rename (step 6.1) stores the OLD symbol's bars under the new symbol; NSE knows those
    # dates only under the old symbol, so the check asks for that one (11 Dec 2026: UNITDSPR 2022-07-05
    # was asked as UNITDSPR, NSE answered None and the job failed on correct data).
    sf = (man["symbols"].get(sym) or {}).get("stitched_from") or {}
    ask = sf["old"] if sf.get("old") and sf.get("last_old_session") and b["date"] <= sf["last_old_session"] else sym
    if ask != sym:
        row["queried_symbol"] = ask
    try:
        got = f.call("get_ltp_by_date", {"symbol": ask, "date": b["date"]})
        val = got if isinstance(got, (int, float)) else (got.get("ltp") or got.get("close") if isinstance(got, dict) else None)
        if isinstance(val, bool) or not isinstance(val, (int, float)) or val != val or val in (float("inf"), float("-inf")):
            row.update(nse_close=None, match=False, status="UNVERIFIABLE",
                       error=f"no readable close from NSE (answer {str(got)[:80]})")
        else:
            ok = abs(val - b["close"]) <= SPOT_CHECK_TOLERANCE
            row.update(nse_close=val, match=ok, status="MATCH" if ok else "MISMATCH")
    except (McpError, net.HttpError, SourceDataError) as e:
        row.update(nse_close=None, match=False, status="UNVERIFIABLE", error=str(e)[:200])
    return row


def _pc_dates(entry: dict) -> set:
    return set((entry.get("pc_backfill") or {}).get("dates") or [])


def pc_filled_in_window(man: dict, seed: str) -> int:
    """07-3: how many stored bars the spot check leaves out because they came from the PC bhavcopy files."""
    lo = _spot_window_from(man, seed) or ""
    return sum(1 for e in man["symbols"].values() if e.get("status") == "ok" for d in _pc_dates(e) if d >= lo)


def spot_checks(st: Path, man: dict, f: Fetcher, n: int, seed: str) -> list[dict]:
    """Pick n random (symbol, date) pairs from the RAW store and compare the close with a DIFFERENT
    NSE MCP tool (get_ltp_by_date). Deterministic for a given seed (the target session).
    G271: only bars inside NSE's lookup window are drawn (_spot_window_from); all n primary pairs are drawn first
    (so the draw is the same as before G271 whenever every bar is inside the window), then asked.
    07-3: a bar filled from Jay's PC bhavcopy files (manifest pc_backfill.dates) is never drawn - NSE's MCP holds another
    series on exactly those sessions, so its lookup answers a bond price; the bar was checked against NSE's own file.
    Each UNVERIFIABLE answer gets one replacement pair from the same rng (a symbol not drawn yet, else any pair not
    drawn yet), at most SPOT_CHECK_MAX_REPLACEMENTS. A replacement row carries `replaces`."""
    rng = random.Random(int(hashlib.sha256(seed.encode()).hexdigest(), 16))
    syms = sorted(s for s, e in man["symbols"].items() if e.get("status") == "ok")
    window_from = _spot_window_from(man, seed)
    cache: dict[str, list[dict]] = {}

    def window_bars(sym: str) -> list[dict]:
        if sym not in cache:
            bars, filled = store.read_bars(store.raw_path(st, sym)), _pc_dates(man["symbols"][sym])
            cache[sym] = [b for b in bars if (window_from is None or b["date"] >= window_from) and b["date"] not in filled]
        return cache[sym]

    primary = []
    for sym in rng.sample(syms, min(n, len(syms))):
        wb = window_bars(sym)
        primary.append((sym, rng.choice(wb) if wb else None))
    drawn = {(s, b["date"]) for s, b in primary if b}
    used = {s for s, _ in primary}

    def replacement() -> tuple[str, dict] | None:
        for _ in range(20):                        # bounded search for a pair not drawn yet
            pool = [s for s in syms if s not in used] or syms
            sym = rng.choice(pool)
            used.add(sym)
            wb = window_bars(sym)
            if not wb:
                continue
            b = rng.choice(wb)
            if (sym, b["date"]) not in drawn:
                drawn.add((sym, b["date"]))
                return sym, b
        return None

    out, left = [], SPOT_CHECK_MAX_REPLACEMENTS
    for sym, b in primary:
        row = _spot_ask(man, f, sym, b, window_from)
        out.append(row)
        while row["status"] == "UNVERIFIABLE" and left > 0:
            nxt = replacement()
            if nxt is None:
                break
            left -= 1
            replaces = f"{row['symbol']} {row['date']}"
            row = _spot_ask(man, f, nxt[0], nxt[1], window_from)
            row["replaces"] = replaces
            out.append(row)
    return out


def _history_close(f: Fetcher, sym: str, day: str) -> tuple[float | None, str | None]:
    """NSE's own normal-series close of `day` from a fresh 1-month get_stock_history -> (close or None, error or None)."""
    try:
        data = f.call("get_stock_history", {"symbol": sym, "months": 1, "endDate": day})
    except (McpError, net.HttpError, SourceDataError) as e:
        return None, str(e)[:200]
    good, _ = store.normal_series(store.bars_from_mcp([r for r in (data.get("data") or []) if r.get("date") == day]))
    return (good[0]["close"], None) if good and good[0].get("close") is not None else (None, None)


def _classify_mismatch(st: Path, f: Fetcher, row: dict) -> None:
    """07-1: ask NSE's history for the drawn date once more and set the row's status.
      LOOKUP_DISAGREES  history = the stored close; or history holds no normal-series row for the date (NSE's MCP keeps
                        one row per date, sometimes a bond) and the next stored bar's own PREVCLOSE = the stored close
      STORE_WRONG       history = the lookup, not the stored close
      UNRESOLVED        anything else: nobody confirms the stored close"""
    def same(a, b):
        return a is not None and b is not None and abs(a - b) <= SPOT_CHECK_TOLERANCE
    hist, err = _history_close(f, row.get("queried_symbol") or row["symbol"], row["date"])
    row["history_close"] = hist
    if err:
        row["error"] = f"history not readable: {err}"
    stored = row["stored_close"]
    nxt = next((b for b in store.read_bars(store.raw_path(st, row["symbol"])) if b["date"] > row["date"]), None)
    row["next_prev_close"] = nxt.get("prev_close") if nxt else None
    if same(hist, stored) or (hist is None and not err and same(row["next_prev_close"], stored)):
        row["status"] = "LOOKUP_DISAGREES"
    else:
        row["status"] = "STORE_WRONG" if same(hist, row["nse_close"]) else "UNRESOLVED"


def _quarantine(st: Path, man: dict, row: dict) -> None:
    e = man["symbols"][row["symbol"]]
    e["quarantine"] = {"date": row["date"], "since_ist": now_ist(), "status": row["status"],
                       "why": f"close of {row['date']} not confirmed by NSE: stored {row['stored_close']}, lookup "
                              f"{row['nse_close']}, history {row.get('history_close')}"}
    _hold_quarantined(st, row["symbol"], e)
    row["resolution"] = QUARANTINED.upper()


def recheck_quarantined(st: Path, man: dict, symbols: list[str], f: Fetcher) -> list[str]:
    """07-1: ask again for the doubtful close of every quarantined symbol (its bars were refetched by `run`). Released
    (status ok, adjusted series rebuilt) only when NSE's lookup gives the stored close, or when the next bar's own
    PREVCLOSE does (history alone proves nothing: the refetch has just copied it into the store). Else it stays."""
    out = []
    for sym in symbols:
        e = man["symbols"].get(sym) or {}
        q = e.get("quarantine")
        if not q or e.get("status") != QUARANTINED:
            continue
        bar = next((b for b in store.read_bars(store.raw_path(st, sym)) if b["date"] == q.get("date")), None)
        row = _spot_ask(man, f, sym, bar, None)
        if row["status"] == "MISMATCH":
            _classify_mismatch(st, f, row)
        npc = row.get("next_prev_close")
        if row["status"] == "MATCH" or (row["status"] == "LOOKUP_DISAGREES" and npc is not None
                                        and abs(npc - row["stored_close"]) <= SPOT_CHECK_TOLERANCE):
            _release_quarantined(st, sym, e, man.get("target_session"))
            out.append(f"{sym} {q['date']}: stored {row['stored_close']} now confirmed ({row['status']})")
    return out


def resolve_mismatches(st: Path, man: dict, f: Fetcher, rows: list[dict], n: int, seed: str) -> list[dict]:
    """07-1: every MISMATCH row is asked again (_classify_mismatch). A single wrong or unconfirmed close brings n more
    draws (`confirm` rows): if they find nothing, STORE_WRONG -> the symbol is refetched in full and the date checked
    again (REPAIRED, else quarantined) and UNRESOLVED -> quarantined. Two or more -> all of them are quarantined (the
    next run refetches them) and verify_failures fails the job. -> rows, the confirming ones appended."""
    for r in rows:
        if r.get("status") == "MISMATCH":
            _classify_mismatch(st, f, r)
    wrong = [r for r in rows if r.get("status") in STORE_ERRORS]
    if len(wrong) == 1:
        done = {(r["symbol"], r["date"]) for r in rows}
        more = [r for r in spot_checks(st, man, f, n, seed + ":confirm") if (r["symbol"], r["date"]) not in done]
        for r in more:
            r["confirm"] = True
            if r["status"] == "MISMATCH":
                _classify_mismatch(st, f, r)
        rows = rows + more
        wrong += [r for r in more if r["status"] in STORE_ERRORS]
    if len(wrong) == 1 and wrong[0]["status"] == "STORE_WRONG":
        r = wrong[0]
        sym, target = r["symbol"], man.get("target_session")
        old, e = store.read_bars(store.raw_path(st, sym)), man["symbols"][sym]
        start = months_back(dt.date.fromisoformat(target), HISTORY_MONTHS).isoformat()
        notes = [f"VERIFY_REFETCH: stored close of {r['date']} was wrong"]
        try:
            merged = [b for b in _full_refetch(f, sym, target, start, old, e, notes, r["date"])
                      if b["date"] <= target]
            merged, repairs = _repair_series(f, sym, merged, e)
            _store_and_adjust(st, man, f, sym, target, start, merged, e, notes, repairs)
            new = next((b["close"] for b in merged if b["date"] == r["date"]), None)
        except (McpError, net.HttpError, SourceDataError) as ex:
            new, r["error"] = None, str(ex)[:200]
        if new is not None and abs(new - r["nse_close"]) <= SPOT_CHECK_TOLERANCE:
            r["resolution"] = "REPAIRED"
    for r in wrong:
        if not r.get("resolution"):
            _quarantine(st, man, r)
    return rows


def spot_check_summary(rows: list[dict], n: int) -> dict:
    """The coverage report's spot_checks block. Planned checks = the primary draws (rows without `replaces`; at most
    n); each ends at its first readable answer, so the checks that ended with no NSE answer = planned - readable."""
    confirm, rows_all = [r for r in rows if r.get("confirm")], rows
    rows = [r for r in rows if not r.get("confirm")]
    planned = min(n, sum(1 for r in rows if not r.get("replaces")))
    window_from = next((r["window_from"] for r in rows if r.get("window_from")), None)
    # audit #2 C8: the confirming checks are counted as the primary ones: a replacement that got its answer makes up for the
    # draw it replaced
    c_planned = sum(1 for r in confirm if not r.get("replaces"))
    c_open = max(c_planned - sum(1 for r in confirm if r.get("status") != "UNVERIFIABLE"), 0)
    verified = sum(1 for r in rows if r.get("status", "MATCH" if r.get("match") else "MISMATCH") != "UNVERIFIABLE")
    return {"n": planned, "matches": sum(1 for r in rows if r.get("match")), "verified": verified,
            "unverifiable": [f"{r.get('symbol')} {r.get('date')}" for r in rows if r.get("status") == "UNVERIFIABLE"],
            "unverifiable_end": max(planned - verified, 0),
            "max_unverifiable": int(SPOT_CHECK_MAX_UNVERIFIABLE_SHARE * planned),
            "replacements": sum(1 for r in rows if r.get("replaces")),
            "window_from": window_from,
            "rule": f"stored raw close vs get_ltp_by_date (a different NSE MCP tool), abs difference <= "
                    f"{SPOT_CHECK_TOLERANCE}; only bars on or after window_from (target session - "
                    f"{SPOT_CHECK_WINDOW_MONTHS} months, inside NSE's ~5-year lookup window, G271); a None / "
                    f"unreadable / error answer = UNVERIFIABLE with a replacement draw (at most "
                    f"{SPOT_CHECK_MAX_REPLACEMENTS}); a difference is asked again in NSE's history (07-1); fail on 2 or "
                    f"more wrong or unconfirmed stored closes, on more than "
                    f"{SPOT_CHECK_MAX_LOOKUP_DISAGREES_SHARE:.0%} lookups that contradict NSE's history, or when more "
                    f"than {SPOT_CHECK_MAX_UNVERIFIABLE_SHARE:.0%} of the planned checks end unverifiable",
            **({"confirm": {"n": c_planned, "matches": sum(1 for r in confirm if r.get("match")), "unverifiable": c_open,
                            "max_unverifiable": int(SPOT_CHECK_MAX_UNVERIFIABLE_SHARE * c_planned)}}
               if confirm else {}),
            "rows": rows_all}


def prev_close_chain(links: dict[str, int], breaks: list[dict]) -> dict:
    """07-1: the whole store checked without a call - every close must equal the next session's own previous close (NSE
    PREVCLOSE, unadjusted). `links` = date -> adjacent bar pairs ending on it; `breaks` = the pairs that do not join. A
    date where at least half of the pairs break follows a session the source has no bars for (Muhurat, budget day) and
    says nothing about a stock. On 21 Dec 2026: 551,239 pairs, 7 such dates, no other break."""
    per: dict[str, int] = {}
    for b in breaks:
        per[b["next_date"]] = per.get(b["next_date"], 0) + 1
    shared = {d for d, k in per.items() if 2 * k >= links.get(d, 0)}
    rows = [b for b in breaks if b["next_date"] not in shared]
    return {"rule": "stored close = the next adjacent session's own prev_close (within half a paisa); dates where at "
                    "least half of the symbols break are left out (a session without source bars before them)",
            "pairs": sum(links.values()), "shared_dates": sorted(shared), "breaks": len(rows),
            "symbols": sorted({b["symbol"] for b in rows}), "rows": rows[:100]}


def verify(st: Path, symbols: list[str], f: Fetcher | None, n_checks: int = 20, run_id: str = "") -> dict:
    """The coverage report (coverage_report.json). With a client it also asks for quarantined closes again and makes the
    spot checks first, which can repair, quarantine or release a symbol (manifest rewritten). run_id: part of the draw's
    seed, so a retry of the same session asks other pairs (07-1: four slots asked the same 20 on 18 Dec 2026)."""
    st = Path(st)
    man = store.load_json(st / "manifest.json", new_manifest())
    checks, released, seed = None, [], None
    if f is not None and man.get("target_session"):
        seed = man["target_session"] + (f":{run_id}" if run_id else "")
        released = recheck_quarantined(st, man, symbols, f)
        checks = resolve_mismatches(st, man, f, spot_checks(st, man, f, n_checks, seed), n_checks, seed)
        if released or any(r.get("resolution") for r in checks):
            store.save_json(st / "manifest.json", man)
    cal = store.trading_calendar(st, symbols)
    idx_cal = [b["date"] for b in store.read_bars(store.index_path(st, CALENDAR_INDEX))]
    hol = _holidays()
    report = {"generated_at_ist": now_ist(), "target_session": man.get("target_session"),
              "calendar": f"sessions seen in the store (date with bars for at least half of the listed symbols): "
                          f"{len(cal)} sessions" + (f", {cal[0]}..{cal[-1]}" if cal else ""),
              "calendar_checks": {
                  "index_dates_missing_from_calendar": [d for d in idx_cal if d not in set(cal)][:50],
                  "calendar_dates_missing_from_index": [d for d in cal if idx_cal and d >= idx_cal[0]
                                                        and d not in set(idx_cal)][:50],
                  "calendar_dates_on_verified_nse_holidays": sorted(set(cal) & hol),
                  "weekend_sessions": [d for d in cal if dt.date.fromisoformat(d).weekday() >= 5]},
              "universe_symbols": len(symbols), "survivorship_limit": SURVIVORSHIP_LIMIT,
              "adjusted_status": store.ADJUSTED_STATUS,
              # DATA-01: symbols fetched for the target session that have no normal-series bar on it
              "no_bar_for_target": {"target_session": man.get("target_session"),
                                    "symbols": list(man.get("no_bar_for_target") or []),
                                    "limit": man.get("no_bar_limit"),
                                    "last_stored": {s: (man["symbols"].get(s) or {}).get("last_date")
                                                    for s in man.get("no_bar_for_target") or []}},
              "short_answers": list(man.get("short_answers") or [])}
    per, jump_rows, missing_syms, unverified, demergers = {}, [], [], [], []
    cov_rows, gated, residual_rows, override_rows, rights_rows = [], [], [], [], []
    extra_sessions = sessions_without_source_bars(cal)
    pos = {d: i for i, d in enumerate(cal)}
    raw_jumps_explained = 0
    links: dict[str, int] = {}
    breaks: list[dict] = []
    moves, cleared = [], ca_overrides.cleared_moves()
    for sym in symbols:
        e = man["symbols"].get(sym)
        if not e or e.get("status") != "ok":
            missing_syms.append({"symbol": sym, "status": (e or {}).get("status", "not fetched"),
                                 "error": (e or {}).get("error")})
            continue
        raw = store.read_bars(store.raw_path(st, sym))
        rdates = [b["date"] for b in raw]
        for p, c in zip(raw, raw[1:]):                       # 07-1: adjacent sessions only
            if pos.get(c["date"], -9) == pos.get(p["date"], -99) + 1:
                links[c["date"]] = links.get(c["date"], 0) + 1
                if c.get("prev_close") is None or p.get("close") is None or \
                        abs(c["prev_close"] - p["close"]) > store.PREV_CLOSE_TOL:
                    breaks.append({"symbol": sym, "date": p["date"], "close": p.get("close"), "next_date": c["date"],
                                   "next_prev_close": c.get("prev_close")})
        g = store.gaps(rdates, cal, bars=raw, extra_sessions=extra_sessions)
        nt = set(store.prev_close_gaps(raw, cal)["not_traded"]) if g.get("not_traded_sessions") else set()
        per[sym] = {"first_date": e["first_date"], "last_date": e["last_date"], "rows": e["rows"], **g}
        if g.get("missing_sessions") or g.get("starts_after_calendar_start"):
            per[sym]["causes"] = gap_causes(e, rdates, cal, nt)
        gated_row = gated_sessions(e, per[sym].get("causes"))
        if gated_row:
            gated.append({"symbol": sym, **gated_row})
        cc = coverage_check(rdates, cal, not_traded=nt)
        if cc["red"] or cc["s4_excluded"]:
            cov_rows.append({"symbol": sym, **cc, "cause": gap_causes(e, rdates, cal, nt)["cause"]})
        for r in (e.get("corporate_actions") or {}).get("residual_check", {}).get("flagged") or []:
            residual_rows.append({"symbol": sym, **r})
        for r in (e.get("corporate_actions") or {}).get("overrides") or []:
            override_rows.append({"symbol": sym, **r})
        for r in (e.get("corporate_actions") or {}).get("unexplained_moves") or []:
            moves.append({"symbol": sym, **r, "cleared": (sym, r["date"]) in cleared})
        for r in (e.get("corporate_actions") or {}).get("rights") or []:
            rights_rows.append({"symbol": sym, **r})
        ca = e.get("corporate_actions", {})
        demergers += [{"symbol": sym, "flag": fl} for fl in e.get("flags") or [] if fl.startswith("DEMERGER")]
        if ca.get("status") != "ok":
            unverified.append({"symbol": sym, "error": ca.get("error")})
            continue
        applied_dates = {a["exDate"] for a in ca.get("applied", [])}
        other = {a["exDate"]: a for a in ca.get("other_events", [])}
        raw_jumps_explained += sum(1 for j in store.jumps(raw) if j["date"] in applied_dates)
        for j in store.jumps(store.read_bars(store.adj_path(st, sym))):
            skipped = pos.get(j["date"], 0) - pos.get(j["prev_date"], 0) - 1
            if skipped > 0:
                status = (f"move across a data gap of {skipped} missing session(s) (see gaps; not a one-day jump)")
            elif j["date"] in applied_dates:
                status = "SPLIT/BONUS applied on this date but jump remains: CHECK the NSE factor"
            elif j["date"] in other:
                status = f"other corporate action on this date ({other[j['date']].get('purpose')}) - not a split/bonus"
            else:
                status = "no corporate action on this date in NSE's list (genuine move or missing event): CHECK"
            jump_rows.append({"symbol": sym, **j, "corporate_action_status": status})
    report["symbols_ok"] = len(per)
    report["quarantine_released"] = released
    report["prev_close_chain"] = prev_close_chain(links, breaks)
    report["demergers_unadjusted"] = demergers
    report["symbols_missing_or_failed"] = missing_syms
    report["corporate_actions_unverified"] = unverified
    report["events_kept"] = [{"symbol": s, **k} for s in symbols
                             if (k := ((man["symbols"].get(s) or {}).get("corporate_actions") or {}).get("events_kept"))]
    report["jump_check"] = {"limit_pct": store.JUMP_LIMIT * 100, "series": "adjusted",
                            "raw_jumps_explained_by_applied_split_bonus": raw_jumps_explained,
                            "adjusted_jumps": jump_rows, "count": len(jump_rows)}
    report["gaps"] = {s: v for s, v in per.items() if v["missing_sessions"] or v["starts_after_calendar_start"]
                      or v["ends_before_calendar_end"] or v.get("not_traded_sessions")}
    report["gap_summary"] = {"symbols_with_missing_sessions": sum(1 for v in per.values() if v["missing_sessions"]),
                             "missing_sessions_total": sum(v["missing_sessions"] or 0 for v in per.values()),
                             "symbols_starting_late": sum(1 for v in per.values() if v["starts_after_calendar_start"]),
                             "symbols_ending_early": sum(1 for v in per.values() if v["ends_before_calendar_end"])}
    report["coverage_check"] = {
        "rule": f"W3.1c: RED = more than {COVERAGE_RED_RUN} consecutive store sessions without a bar inside the last "
                f"{COVERAGE_WINDOW_SESSIONS} sessions (from the symbol's first stored date). Report only: never fails "
                f"the job. s4_excluded = more than {S4_MAX_GAPS} missing sessions in the last {S4_WINDOW_SESSIONS} "
                "(the live S4 gate, PRICE_GAPS_IN_LOOKBACK).",
        "cause_text": GAP_CAUSE_TEXT,
        "red": [r for r in cov_rows if r["red"]],
        "s4_excluded": [r["symbol"] for r in cov_rows if r["s4_excluded"]],
        "rows": cov_rows}
    report["gap_summary"]["gap_rule"] = ("a calendar session counts as missing only when the next bar's own previous "
                                         "close differs from the last stored close (data proves a lost bar); equal "
                                         "closes = NOT_TRADED (batch 6C step 6.2, DATA-04)")
    report["gap_summary"]["not_traded_sessions_total"] = sum(v.get("not_traded_sessions") or 0 for v in per.values())
    report["gap_summary"]["unproven_missing_sessions_total"] = sum(v.get("unproven_missing_sessions") or 0
                                                                    for v in per.values())
    report["sessions_without_source_bars"] = {
        "rule": "official NSE Indices trading days (engine/config/benchmarks/nifty50_price.csv) inside the store's "
                "range with no bar for any stored symbol (special sessions such as Muhurat or budget-day trading); "
                "NSE's MCP has no bars for them, so they are GATED: not re-fetchable, not an error (DATA-04)",
        "dates": extra_sessions, "count": len(extra_sessions),
        "symbols_with_a_proven_lost_bar": sum(1 for v in per.values() if v.get("sessions_without_source_bars"))}
    report["gated"] = {
        "rule": GATED_RULE, "status": "GATED (not re-fetchable from the allowed source; never fails the job)",
        "symbols": len(gated), "sessions": sum(r["sessions"] for r in gated),
        "by_cause": {c: sum(r[c] for r in gated) for c in GATED_CAUSES},
        "rows": sorted(gated, key=lambda r: (-r["sessions"], r["symbol"]))}
    # G042 (MB-5): bars rebuilt from NSE CM bhavcopy files on Jay's PC (engine/universe/pc_backfill.py)
    pcb = [{"symbol": s, "sessions": len((man["symbols"][s].get("pc_backfill") or {}).get("dates") or []),
            "first": min((man["symbols"][s]["pc_backfill"].get("dates") or [None])),
            "last": max((man["symbols"][s]["pc_backfill"].get("dates") or [None])),
            "files": len(man["symbols"][s]["pc_backfill"].get("files") or []),
            "applied_at_ist": man["symbols"][s]["pc_backfill"].get("applied_at_ist")}
           for s in symbols if (man["symbols"].get(s) or {}).get("pc_backfill")]
    report["pc_backfill"] = {
        "provenance": "PC_BACKFILL",
        "rule": "sessions NSE's MCP could not give back (SOURCE_SERIES_COLLISION / NO_ROW_FROM_SOURCE), rebuilt from "
                "NSE CM bhavcopy files Jay downloaded on his PC (G042, PLAN-PC, D69) by engine/universe/pc_backfill.py "
                "after the store's checks (overlap close, prev_close join 0.01, factor check, residuals); per symbol "
                "the dates and files (format, sha256) are in manifest symbols.<SYM>.pc_backfill",
        "symbols": len(pcb), "sessions": sum(r["sessions"] for r in pcb), "rows": pcb}
    report["residual_check"] = {
        "rule": f"corporate-action ex-dates whose close-to-close move after the applied split/bonus factor is still "
                f"above {store.RESIDUAL_LIMIT:.0%} (adjacent bars only; batch 6C step 6.4, DATA-08). Flag for a "
                "human / the reviewed override file; the series is not changed. Moves on dates with no corporate "
                f"action stay in jump_check (limit {store.JUMP_LIMIT:.0%}).",
        "limit_pct": store.RESIDUAL_LIMIT * 100, "count": len(residual_rows), "rows": residual_rows}
    report["unexplained_moves"] = {
        "rule": f"07-2, P6-2: open and close, or NSE's own previous close, below {store.UNEXPLAINED_LOW} or above {store.UNEXPLAINED_HIGH} "
                "of the close before (wider over sessions of which NSE's service holds only another paper), and no listed split, bonus, "
                "demerger or large dividend between the two bars. The engine treats "
                "an open one like a residual (no BUY, WATCH DATA) until series_review.json says CLEARED or a reviewed "
                "EQUITY_FACTOR row adjusts it",
        "open": [m for m in moves if not m["cleared"]], "cleared": [m for m in moves if m["cleared"]]}
    report["rights_unadjusted"] = {
        "rule": "G211 (MB-5, lead's flag-only ruling 17 Dec 2026): every rights ex-date (actionType RIGHTS or a strict "
                "rights text) is left unadjusted (factor 1.0) and flagged RIGHTS_UNADJUSTED <date> for the D15 human "
                "review; no live or backtest gate reads the flag yet (a recorded choice for Jay)",
        "count": len(rights_rows), "rows": rights_rows}
    report["corporate_action_overrides"] = {
        "file": "engine/config/corporate_action_overrides.json", "rows": override_rows,
        "rejected_rows": [{"symbol": (r["row"] or {}).get("symbol") if isinstance(r["row"], dict) else None,
                           "reason": r["reason"]} for r in ca_overrides.load()["rejected"]]}
    report["gap_summary"]["missing_sessions_by_cause"] = {
        c: sum((v.get("causes") or {}).get("counts", {}).get(c, 0) for v in per.values()) for c in GAP_CAUSES}
    report["gap_summary"]["pre_first_date_collision_sessions"] = sum(
        (v.get("causes") or {}).get("pre_first_date_collision_sessions", 0) for v in per.values())
    report["indices"] = man.get("indices", {})
    report["membership_check"] = _membership_check(man, cal)
    if checks is not None:
        report["spot_checks"] = {**spot_check_summary(checks, n_checks), "seed": seed,
                                 "pc_backfill_bars_left_out": pc_filled_in_window(man, seed)}
        try:
            snap = f.call("get_index_snapshot", {"date": "today", "filter": ""})
            names = sorted(i.get("indexName", "") for i in snap.get("indices", []))
            tri = [n for n in names if "TRI" in n.upper().split() or "TOTAL RETURN" in n.upper()]
            report["tri_check"] = {"index_names_listed": len(names), "tri_names_found": tri,
                                   "conclusion": ("TRI series available from the NSE MCP: " + ", ".join(tri)) if tri else
                                   "The NSE MCP lists no Total Return Index (TRI) series. TRI for NIFTY 50 / "
                                   "NIFTY200 MOMENTUM 30 / NIFTY200 QUALITY 30 must come from niftyindices manual "
                                   "downloads (PROJECT_MASTER section 5). The stored index files are PRICE indices.",
                                   "names": names}
        except (McpError, net.HttpError, SourceDataError) as e:
            report["tri_check"] = {"error": str(e)[:200]}
    store.save_json(st / "coverage_report.json", report)
    return report


def coverage_lines(rep: dict) -> list[str]:
    """Log lines for the market_data job (W3.1c): one 'COVERAGE RED' line per RED symbol, then the S4 list."""
    cov = rep.get("coverage_check") or {}
    out = [f"COVERAGE RED: {r['symbol']} {r['longest_run']} consecutive sessions without a bar "
           f"({r['longest_from']}..{r['longest_to']}; {r['missing_in_window']} missing in the last "
           f"{COVERAGE_WINDOW_SESSIONS}; cause {r['cause']})" for r in cov.get("red") or []]
    out.append(f"COVERAGE: {len(cov.get('red') or [])} RED symbol(s) (gap > {COVERAGE_RED_RUN} sessions in the last "
               f"{COVERAGE_WINDOW_SESSIONS}); S4 gate excludes {len(cov.get('s4_excluded') or [])}: "
               + (", ".join(cov.get("s4_excluded") or []) or "none"))
    return out


def _holidays() -> set[str]:
    p = ENGINE / "config" / "nse_holidays.json"
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
        return {h["date"] for y in doc.get("years", {}).values() for h in y}
    except (OSError, ValueError, KeyError):
        return set()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="NSE MCP price store backfill / daily update")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--store", required=True)
    r.add_argument("--universe", required=True)
    r.add_argument("--max-symbols", type=int)
    r.add_argument("--budget-minutes", type=float)
    r.add_argument("--ledger", help="paper-ledger checkout: the model's held stocks outside the universe are fetched too")
    r.add_argument("--whole-walk", action="store_true", help="late starters of an older first load: ask every quarter once more (P6-7)")
    v = sub.add_parser("verify")
    v.add_argument("--store", required=True)
    v.add_argument("--universe", required=True)
    v.add_argument("--checks", type=int, default=20)
    for x in (r, v):
        x.add_argument("--run-id", default="", help="this job run (workflow: run id.attempt): attempts per run, draw seed")
    v.add_argument("--offline", action="store_true", help="no spot checks / TRI check (no network)")
    a = ap.parse_args(argv)
    symbols = read_universe_symbols(Path(a.universe))
    f = None if getattr(a, "offline", False) else Fetcher(NseMcpClient())
    try:
        if a.cmd == "run":
            budget = a.budget_minutes * 60 if a.budget_minutes else None
            sec, err = load_sector_indices(SECTOR_MAP)
            if err:
                print(f"SECTOR_INDEX_FAILED sector_index_map.json not read ({err}); no sectoral indices this run")
            return run(Path(a.store), symbols + held_model_symbols(a.ledger, symbols), f, max_symbols=a.max_symbols, budget_s=budget, sector_indices=sec,
                       run_id=a.run_id, whole_walk=a.whole_walk)
        rep = verify(Path(a.store), symbols, f, a.checks, run_id=a.run_id)
        sc = rep.get("spot_checks", {})
        failures = verify_failures(rep)
        for line in coverage_lines(rep):
            print(line)
        for line in verify_warnings(rep):
            print("VERIFY_WARNING " + line)
        print(json.dumps({"symbols_ok": rep["symbols_ok"], "missing": len(rep["symbols_missing_or_failed"]),
                          "ca_unverified": len(rep["corporate_actions_unverified"]),
                          "adjusted_jumps": rep["jump_check"]["count"], "gap_summary": rep["gap_summary"],
                          "spot_checks": f"{sc.get('matches')}/{sc.get('n')}",
                          "spot_checks_seed": sc.get("seed"),
                          "spot_checks_window_from": sc.get("window_from"),
                          "spot_checks_pc_backfill_left_out": sc.get("pc_backfill_bars_left_out"),
                          "spot_checks_unverifiable": sc.get("unverifiable", []),
                          "tri": rep.get("tri_check", {}).get("tri_names_found"),
                          "coverage_red": [r["symbol"] for r in rep["coverage_check"]["red"]],
                          "s4_excluded": rep["coverage_check"]["s4_excluded"],
                          "verify_failures": failures}, indent=1))
        if failures:
            print(f"VERIFY FAILED: {len(failures)} problem(s); exit {VERIFY_FAILED_EXIT}")
            return VERIFY_FAILED_EXIT
        return 0
    except (McpError, net.HttpError) as e:
        print(f"NSE MCP unavailable: {e}")
        return 3


if __name__ == "__main__":
    sys.exit(main())
