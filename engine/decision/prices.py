"""Universe (Nifty 500, Step 2A) + the market-data price store -> what the ranker needs.

Inputs
  engine/config/universe/nifty500.csv   symbol, company_name, sector, industry, is_financial, financial_type
  a checkout of branch `market-data`     engine/universe/store.py layout: raw/, adj/, index/, manifest.json

Rules (Step 3, PROJECT_MASTER section 7; D12, D15, D16):
  * momentum, 200-EMA and price_history use the ADJUSTED series (adj/<SYM>.csv.gz);
    the liquidity screen uses the RAW series (liquidity.screen reads raw/).
  * bottom 10% by 6-month average traded value -> AVOID, reason LIQUIDITY_BOTTOM_10PCT (not ranked);
    no liquidity figure -> INSUFFICIENT_DATA, LIQUIDITY_DATA_MISSING.
  * manifest flag CORPORATE_ACTIONS_UNVERIFIED (or no adj file) -> INSUFFICIENT_DATA, not ranked.
  * DEMERGER_UNADJUSTED inside the lookback (no reviewed price-factor row yet) -> INSUFFICIENT_DATA, reason
    DEMERGER_UNADJUSTED_REVIEW, flag 'DEMERGER_UNADJUSTED_REVIEW <ex-date>', missing demerger_price_factor: not
    ranked, so the false fall of the unadjusted series never moves any percentile (G001 phase 1, B1-1).
  * DEMERGER_ADJUSTED <ex-date> (a reviewed price-factor row was applied by the store, G044), any ex-date on or before
    the data date (G159, no window) -> ranked normally, flag 'DEMERGER_ADJUSTED <ex-date>' kept on the row (G134: the
    browser checks old lots' cost basis until holdings.csv says cost_basis_checked=yes).
  * the flag 'DEMERGER_UNADJUSTED_REVIEW <ex-date>' is published while the ex-date is inside the last
    max(lookback_sessions, price_history_sessions) sessions (G159); the ranking exclusion only inside the lookback.
    An older one is published as 'DEMERGER_UNADJUSTED_OLD <ex-date>', without a limit (LA10-7): the rank is right again,
    but the buying price of a lot from before that day still holds the part that was given away (ITC, 6 Jan 2025).
  * CA_RESIDUAL_ABOVE_12PCT <date> inside the lookback (G034, B2-3) -> INSUFFICIENT_DATA, reason CA_RESIDUAL_REVIEW,
    flag 'CA_RESIDUAL_REVIEW <date>' (no BUY; a held stock gets WATCH DATA) until a reviewed override row adjusts the
    series, or a CLEARED row in engine/config/series_review.json says the move was real (03-5: the backtest's own review
    file, read by PriceStore.entry; an EXCLUDE row, no row or an unreadable file keeps the block).
  * UNEXPLAINED_MOVE <date> (07-2: a jump no listed corporate action explains - a split or bonus NSE's list leaves out,
    or a real crash) is treated exactly like CA_RESIDUAL_ABOVE_12PCT (same reason and row flag) until a CLEARED row in
    series_review.json or a reviewed EQUITY_FACTOR row settles it.
  * a DIVIDEND / RIGHTS ex-date (G158, AR-E17; replaces the G140 2% gate): an amount NSE's text gives is ADJUSTED -
    flag 'CASH_EVENT_FACTOR <date> <KIND> <factor>' (dividend 1 - D / T-1 close; rights TERP / P, exact price only)
    for every such ex-date on or before the data date; rules.decide and the browser adjust the entry and the peak. An unread
    amount -> flag 'UNADJUSTED_CASH_EVENT <date> <KIND>' for model.json cash_event_unread_watch_sessions sessions
    (WATCH DATA meanwhile). Still ranked either way (momentum is price-only, NSE's index method).
  * the latest bar in series BE (trade-to-trade) or BZ -> flag 'SURVEILLANCE_SERIES <series>' (batch 6A.7): still
    ranked, but no BUY (the pipeline turns a BUY label into HOLD with the reason SURVEILLANCE_SERIES).
  * more than model.json max_price_gap_sessions_12m store sessions without a bar in the last
    lookback_sessions -> INSUFFICIENT_DATA, PRICE_GAPS_IN_LOOKBACK.
  * a pause of more than model.json max_pause_sessions sessions without any trade inside the last lookback_sessions BARS (D257): the
    history begins again after it, as for a newly listed company (missing price_history_sessions until 253 bars are there). The
    not-traded rule proves only that no bar was lost; a 12-month return that starts on a price of 2023 is still none.
  * a stock whose last bar is before the data date -> INSUFFICIENT_DATA, STALE_PRICES.
  * store coverage (audit 9 Dec 2026, CODE-01): store_coverage() counts the universe symbols that have a RAW bar
    on the data date; the pipeline marks the data stale (STORE_INCOMPLETE, no new buys) when the share is below
    model.json min_store_coverage. The store calendar alone calls a date a session when half the symbols have it.
  * regime (CODE-02): the NIFTY 50 series must end on the data date and may miss at most
    max_price_gap_sessions_12m of the store's last lookback_sessions sessions (the S4 limit), else UNKNOWN
    (no new buys) with a reason - never RISK_ON on an index series that is stale or has a hole.
  * financial_type empty for a Financial Services stock (lender type unresolved by 2A) ->
    INSUFFICIENT_DATA, LENDER_TYPE_UNRESOLVED (section 7: until an official regulator list fixes it).
  * a damaged store file (audit 9 Dec 2026, CODE-10: one truncated .gz gave an EOFError traceback and no file at
    all): PriceStore reads through store.read_bars_checked; the symbol is PRICE_SOURCE_FAILED (the known
    code; no new flag), does not count towards store coverage, and the run goes on. A damaged index file reads
    as empty (regime UNKNOWN: no new buys). PriceStore.unreadable lists every such file; the pipeline puts the
    list in pipeline_status.sources.market_data_store (unreadable_files, error).
Nothing here fetches anything or invents a number.
"""
from __future__ import annotations

import bisect
import csv
import datetime as dt
import json
from pathlib import Path

from scoring import regime_state
from universe import ca_overrides, liquidity, store

REGIME_INDEX_FILE = "Nifty 50"
BENCHMARK_INDEX_FILE = "Nifty 500"


class StoreError(Exception):
    """The price store is missing or unreadable: no prices at all (caller keeps the old file)."""


# Batch 6A.7: NSE series of a latest bar that means surveillance - no new buy (BE trade-to-trade, BZ Z group).
SURVEILLANCE_SERIES = ("BE", "BZ")

def load_universe(path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        raise StoreError(f"universe file {p} not found")
    out, seen = [], set()
    with open(p, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            sym = (r.get("symbol") or "").strip().upper()
            if not sym:
                continue
            if sym in seen:
                raise ValueError(f"duplicate symbol {sym} in {p}")
            seen.add(sym)
            fin = (r.get("is_financial") or "").strip().lower() in ("yes", "true", "1")
            out.append({"symbol": sym, "isin": (r.get("isin") or "").strip().upper() or None,
                        "name": (r.get("company_name") or "").strip() or None,
                        "sector": (r.get("sector") or "").strip() or None,
                        "industry": (r.get("industry") or "").strip() or None,
                        "macro_sector": (r.get("macro_sector") or "").strip() or None,
                        "in_nifty500": (r.get("in_nifty500") or "yes").strip().lower() == "yes",      # the list of the 500 has no such column
                        "lender_or_insurer": r.get("lender_or_insurer"),                     # None: the list of the 500 has no such column
                        "is_financial": fin,
                        "financial_type": (r.get("financial_type") or "").strip() if fin else "none"})
    return out


SERIES_REVIEW = Path(__file__).resolve().parents[1] / "config" / "series_review.json"
RESIDUAL_FLAG = "CA_RESIDUAL_ABOVE_12PCT"


def cleared_residuals(path=None) -> set[tuple[str, str]]:
    """03-5: (symbol, date) of every CA_RESIDUAL_ABOVE_12PCT date the D15 series review CLEARED (the price series is
    right, the move was real) - the rows engine/backtest.py obeys. A date that also has a row with another decision
    stays blocked; a missing or unreadable file clears nothing (fail closed)."""
    try:
        rows = json.loads(Path(path or SERIES_REVIEW).read_text(encoding="utf-8")).get("rows") or []
        mine = [r for r in rows if r.get("flag") == RESIDUAL_FLAG and r.get("symbol") and r.get("date")]
    except (OSError, ValueError, AttributeError, TypeError):
        return set()
    keep = {(r["symbol"], r["date"]) for r in mine if r.get("decision") != "CLEARED"}
    return {(r["symbol"], r["date"]) for r in mine} - keep


def _read_manifest(root: Path) -> dict:
    mf = root / "manifest.json"
    if not mf.exists():
        raise StoreError(f"no market-data store at {root} (manifest.json missing)")
    try:
        man = store.load_json(mf, {})
    except ValueError as e:
        raise StoreError(f"unreadable manifest.json: {e}") from e
    if not isinstance(man, dict):
        raise StoreError("unreadable manifest.json: not a JSON object")
    return man


class PriceStore:
    """Read-only view of a market-data checkout, cached per symbol.

    more (Batch 5, D217): further stores, for the list of all companies the one of branch market-data-all. `root`, the indices, the
    trading days and the data date stay those of the first store: when the second one was not brought up to date, its stocks have no
    price of the day (STALE_PRICES, no new buys through min_store_coverage) and the 500 keep their sell rules. A stock that stands in
    both (it joined or left the 500) is read where its last price is newer. A further store that cannot be read is empty (`bad_stores`)."""

    def __init__(self, root, more=()):
        self._cleared = cleared_residuals()
        self.root = Path(root)
        self.manifest = _read_manifest(self.root)
        self.bad_stores: dict[str, str] = {}
        self._elsewhere: dict[str, Path] = {}      # symbols read from another store than the first
        if more:
            self._join([Path(r) for r in more])
        self._drop_cleared_moves()
        self._raw, self._adj, self._idx = {}, {}, {}
        self._cal = None
        self.unreadable: dict[str, str] = {}       # "raw/SYM" | "adj/SYM" | "index/NAME" -> "ErrorType: text"

    def _join(self, roots: list[Path]) -> None:
        man = self.manifest = {**self.manifest, "symbols": dict(self.manifest.get("symbols") or {})}
        self._first_symbols = set(man["symbols"])
        for key in ("pending", "no_bar_for_target"):
            man[key] = list(man.get(key) or [])
        for root in roots:
            try:
                other = _read_manifest(root)
            except StoreError as e:
                self.bad_stores[root.name] = str(e).replace(str(root), root.name)
                continue
            for sym, e in (other.get("symbols") or {}).items():
                have = man["symbols"].get(sym)
                if have is None or str(e.get("last_date") or "") > str(have.get("last_date") or ""):
                    man["symbols"][sym], self._elsewhere[sym] = e, root
            for key in ("pending", "no_bar_for_target"):
                man[key] += [s for s in other.get(key) or [] if s not in man[key]]

    def root_of(self, sym) -> Path:
        return self._elsewhere.get(sym, self.root)

    def _drop_cleared_moves(self) -> None:
        """07-2: a reviewed (CLEARED) UNEXPLAINED_MOVE is a real move: its flag is not seen by any reader of the store."""
        cleared = ca_overrides.cleared_moves()
        for sym, day in cleared:
            e = (self.manifest.get("symbols") or {}).get(sym)
            if e and e.get("flags"):
                e["flags"] = [f for f in e["flags"] if f != f"{ca_overrides.UNEXPLAINED_MOVE} {day}"]

    def entry(self, sym) -> dict:
        """The symbol's manifest entry; a residual flag the series review CLEARED (03-5) is left out of its flags."""
        e = (self.manifest.get("symbols") or {}).get(sym) or {}
        done = {f"{RESIDUAL_FLAG} {d}" for s, d in self._cleared if s == sym}
        return {**e, "flags": [f for f in e["flags"] if f not in done]} if done and e.get("flags") else e

    def _read(self, kind: str, key: str, path) -> list[dict]:
        bars, err = store.read_bars_checked(path)
        if err:
            self.unreadable[f"{kind}/{key}"] = err
        return bars

    def raw(self, sym) -> list[dict]:
        if sym not in self._raw:
            self._raw[sym] = self._read("raw", sym, store.raw_path(self.root_of(sym), sym))
        return self._raw[sym]

    def adj(self, sym) -> list[dict]:
        if sym not in self._adj:
            self._adj[sym] = self._read("adj", sym, store.adj_path(self.root_of(sym), sym))
        return self._adj[sym]

    def index(self, name) -> list[dict]:
        if name not in self._idx:
            self._idx[name] = self._read("index", name, store.index_path(self.root, name))
        return self._idx[name]

    def file_unreadable(self, sym) -> str | None:
        """Why a symbol's raw or adjusted file could not be read (both are read first), or None."""
        self.raw(sym)
        self.adj(sym)
        errs = [f"{k} {self.unreadable[f'{k}/{sym}']}" for k in ("raw", "adj") if f"{k}/{sym}" in self.unreadable]
        return "; ".join(errs) or None

    def calendar(self, symbols) -> list[str]:
        """NSE sessions seen in the (first) store (store.trading_calendar), cached for the run."""
        if self._cal is None:
            symbols = list(symbols)
            if self._elsewhere or self.bad_stores:
                symbols = [s for s in symbols if s in self._first_symbols and s not in self._elsewhere] or symbols
            self._cal = store.trading_calendar(self.root, symbols, raw=self.raw)
        return self._cal

    def target_session(self) -> str | None:
        return self.manifest.get("target_session")


def universe_status_entry(u) -> dict:
    """pipeline_status.sources.universe_list from the store manifest's `universe` block (audit 9 Dec 2026, DATA-06;
    written by the market_data job, engine/universe/constituents.universe_status). A WARNING only: the engine
    keeps ranking the committed, reviewed universe file whatever this says.
      ok       tonight's niftyindices Nifty 500 list has the same symbols as the committed file
      stale    the list changed (+n -m, symbols named) or no fresh list could be fetched (last fetch date given)
      disabled the store has no universe block yet (written from the first market_data run after this change)"""
    if not isinstance(u, dict) or u.get("status") not in ("ok", "changed", "stale"):
        return {"status": "disabled", "error": "the market_data job has not written a universe status yet",
                "asof": None}
    names = ""
    if u["status"] in ("changed", "stale"):
        names = "".join(f"; {k} " + ", ".join(str(x) for x in (u.get(k) or [])[:10])
                        for k in ("added", "removed") if u.get(k))
    return {"status": "ok" if u["status"] == "ok" else "stale",
            "error": None if u["status"] == "ok" else (f"UNIVERSE_{u['status'].upper()}: " + str(u.get("detail") or "")
                                                        + names)[:400],
            "asof": str(u.get("last_ok_fetch_ist") or "")[:10] or None, "state": u["status"],
            "committed_symbols": u.get("committed_symbols"), "fresh_symbols": u.get("fresh_symbols"),
            "added_count": u.get("added_count", 0), "removed_count": u.get("removed_count", 0),
            "checked_at_ist": u.get("checked_at_ist")}


def universe_removed(u) -> dict:
    """G141 (B2-3): {symbol: date} of the stocks NSE's fresh Nifty 500 list no longer has, by the store's universe
    status (manifest `universe`, constituents.universe_status), 'changed' or 'stale' - no new BUY for them until the reviewed
    universe file is merged; an evening without a download takes nothing back (last audit 1, LA07-1). date = the day NSE's
    list was read. A removed list shorter than removed_count (a manifest that named only some of them) cannot say which
    stocks left: the key None is added, which blocks every new BUY (fail closed) until the next market_data run writes the full list. Any other status -> {} (DATA-06: a warning only)."""
    if not isinstance(u, dict) or u.get("status") not in ("changed", "stale"):
        return {}
    day = str(u.get("last_ok_fetch_ist") or u.get("checked_at_ist") or "")[:10] or None
    names = [str(x).strip().upper() for x in u.get("removed") or [] if str(x).strip()]
    out = {s: day for s in names}
    try:
        short = int(u.get("removed_count") or 0) > len(names)
    except (TypeError, ValueError):
        short = True
    if short:
        out[None] = day
    return out


def _demergers(entry: dict) -> list[str]:
    return [f.split()[1] for f in entry.get("flags") or [] if f.startswith("DEMERGER_UNADJUSTED ") and len(f.split()) > 1]


def adjusted_demerger_dates(entry: dict) -> list[str]:
    """Ex-dates of demergers the store DID adjust with a reviewed price-factor row (manifest flag 'DEMERGER_ADJUSTED
    <date>', G044 / G134): the series is right; only a cost basis from before the date needs a check."""
    return sorted({f.split()[1] for f in (entry or {}).get("flags") or []
                   if f.startswith("DEMERGER_ADJUSTED ") and len(f.split()) > 1})


def demerger_dates(entry: dict) -> list[str]:
    """Ex-dates of demergers the store could NOT adjust for (manifest flag 'DEMERGER_UNADJUSTED <date>': NSE's
    MCP gives factor 1.0 and no ratio, W3a). The adjusted series drops on such a date without any loss to the
    holder, so a price comparison across it (stop-loss, weight) is not valid (engine/decision/rules.py)."""
    return sorted(_demergers(entry or {}))


def residual_dates(entry: dict) -> list[str]:
    """G034 (B2-3): ex-dates of the store flag 'CA_RESIDUAL_ABOVE_12PCT <date>' (a corporate-action ex-date whose
    close move is still above 12% after the applied factor, 6C-S6): the series is not trusted across it until a
    reviewed override row (engine/config/corporate_action_overrides.json) clears it in the store, or a CLEARED row in
    engine/config/series_review.json takes the flag out of PriceStore.entry (03-5). 07-2: the dates of
    unexplained_dates() count the same way."""
    return sorted({f.split()[1] for f in (entry or {}).get("flags") or []
                   if f.startswith("CA_RESIDUAL_ABOVE_12PCT ") and len(f.split()) > 1} | set(unexplained_dates(entry)))


def unexplained_dates(entry: dict) -> list[str]:
    """07-2: dates of the store flag 'UNEXPLAINED_MOVE <date>' (store.unexplained_moves: a jump like a split or bonus with
    no such event in NSE's list), without the ones a reviewer CLEARED (PriceStore drops those)."""
    return sorted({f.split()[1] for f in (entry or {}).get("flags") or []
                   if f.startswith(f"{ca_overrides.UNEXPLAINED_MOVE} ") and len(f.split()) > 1})


def break_dates(entry: dict) -> list[str]:
    """audit #3 A6: every date across which the adjusted series is not one series (unadjusted demerger, residual or
    unexplained jump). A one-day return over such a date is no return of the stock (sector_trend.proxy_levels)."""
    return sorted({*demerger_dates(entry), *residual_dates(entry)})


def without_cleared(sym: str, entry: dict | None) -> dict:
    """audit #3 B4: a store entry without the jump flags the series review CLEARED, as PriceStore.entry gives it (for a
    reader of the plain manifest)."""
    e = entry or {}
    done = {f"{RESIDUAL_FLAG} {d}" for s, d in cleared_residuals() if s == sym} | \
        {f"{ca_overrides.UNEXPLAINED_MOVE} {d}" for s, d in ca_overrides.cleared_moves() if s == sym}
    return {**e, "flags": [f for f in e["flags"] if f not in done]} if done and e.get("flags") else e


def series_cut(entry: dict, asof: str) -> str | None:
    """G001: the latest unadjusted-demerger or corporate-action-residual date on or before asof (None when there is
    none). The adjusted series is not trusted ACROSS that date, so every reader of the series (peak_staircases,
    month_end_closes, order_helper_data) starts there. One helper for all three (Q1 audit I1, 17 Dec 2026)."""
    cut = [d for d in demerger_dates(entry) + residual_dates(entry) if d <= asof]
    return max(cut) if cut else None


CASH_EVENT_UNREAD_WATCH_SESSIONS_DEFAULT = 20   # G158: model.json cash_event_unread_watch_sessions when missing


def cash_adjustments(ps, sym: str, entry: dict | None = None) -> dict:
    """G158 (AR-E17, D83: ADJUST, don't gate): every DIVIDEND / RIGHTS ex-date the series is not adjusted for
    (store.unadjusted_cash_events with min_share 0 - the single reader of NSE's corporate-action text).
      read   [{"ex_date", "kind", "share", "factor"}]: a dividend with a read amount (factor 1 - D / T-1 raw close) or a
             rights issue whose every text gives the ratio and the exact price (store.rights_issue_exact; factor
             TERP / P); only 0 < factor <= 1 counts as read. The stop-loss and the peak are adjusted with it.
      unread [{"ex_date", "kind", "purpose"}]: no amount in the text, a premium-only rights price, or a factor outside
             (0, 1]: WATCH DATA for model.json cash_event_unread_watch_sessions sessions (rules.decide).
    Dates a reviewed price-factor row already adjusted (corporate_actions.price_factors) are left out. A store entry
    without the corporate-action lists gives none (nothing to read)."""
    if entry is None:
        entry_of = getattr(ps, "entry", None)
        entry = entry_of(sym) if entry_of else {}
    out = {"read": [], "unread": []}
    ca = (entry or {}).get("corporate_actions") or {}
    if not ca.get("dividend_events") and not ca.get("other_events"):
        return out
    raw_of = getattr(ps, "raw", None)
    raw = raw_of(sym) if raw_of else []
    done = {str(e.get("exDate")) for e in ca.get("price_factors") or []}
    for c in store.unadjusted_cash_events(raw, ca.get("dividend_events"), ca.get("other_events"), 0.0, done):
        share = c["share"]
        exact = c["kind"] != "RIGHTS" or all(store.rights_issue_exact(x) for x in c.get("purposes") or [c["purpose"]])
        factor = None if share is None or not exact else round(1 - share, 6)
        if factor is not None and 0 < factor <= 1:
            out["read"].append({"ex_date": c["ex_date"], "kind": c["kind"], "share": share, "factor": factor})
        else:
            out["unread"].append({"ex_date": c["ex_date"], "kind": c["kind"], "purpose": c["purpose"]})
    return out


def corporate_actions_block(entry: dict, days: list[str] = ()) -> dict | None:
    """latest.json 2.1 watchlist[].corporate_actions from the store manifest (the get_corporate_actions call
    the market-data job made). Omitted unless that lookup was ok: a contradicted or missing factor must not
    let the browser adjust Jay's cost basis (it then shows 'check cost basis'). days = the days with a close, oldest
    first: an event whose share is traded again only later carries that day as traded_from (LA10-2: after a merger of
    shares MITTAL stood still from 15 to 28 Dec 2026, and his broker shows the old shares that long)."""
    ca = entry.get("corporate_actions") or {}
    if ca.get("status") != "ok" or not ca.get("checked_from") or not ca.get("checked_to"):
        return None
    events = []
    for a in ca.get("split_bonus_events") or []:
        ex, kind = a.get("exDate"), a.get("actionType")
        if kind not in ("SPLIT", "BONUS") or not ex or not (ca["checked_from"] < ex <= ca["checked_to"]):
            continue
        f = a.get("adjustmentFactor")
        f = float(f) if isinstance(f, (int, float)) and not isinstance(f, bool) and f > 0 else None
        i = bisect.bisect_left(days, ex)
        again = {"traded_from": days[i]} if i < len(days) and days[i] > ex else {}
        events.append({"ex_date": ex, "kind": kind, "factor": f} | again)
    return {"checked_from": ca["checked_from"], "checked_to": ca["checked_to"],
            "events": sorted(events, key=lambda e: e["ex_date"])}


def not_traded_map(bars: list[dict], calendar: list[str], tol: float = store.PREV_CLOSE_TOL) -> dict[str, str]:
    """Batch B2: the not-traded gap rule of batch 6C (6C-S1, store.prev_close_gaps) with its proof date.

    For two stored raw bars p -> c with calendar sessions between them, the sessions are NOT_TRADED (no bar lost:
    nothing traded) when c's own previous close (NSE PREVCLOSE) equals p's close within `tol`. -> {session: c's
    date}: the date of the bar that proves it. A caller replaying the past (backtest, algo statistics) may use a
    session as not-traded on `day` only when its proof date is on or before `day` (no look-ahead). An unknown
    previous close proves nothing (the session stays missing: fail closed)."""
    cal = list(calendar)
    out: dict[str, str] = {}
    for p, c in zip(bars, bars[1:]):
        lo, hi = bisect.bisect_right(cal, p["date"]), bisect.bisect_left(cal, c["date"])
        if lo >= hi:
            continue
        pc, pclose = store._num(c.get("prev_close")), store._num(p.get("close"))
        if pc is not None and pclose is not None and abs(pc - pclose) <= tol:
            for d in cal[lo:hi]:
                out[d] = c["date"]
    return out


class GapCounter:
    """S4 price-gap count over a replayed calendar with the not-traded rule and no look-ahead (batch B2).

    count(day, n) = sessions among the last n calendar sessions up to `day`, on or after the symbol's first bar,
    without a bar - minus the sessions proven NOT_TRADED by a bar dated on or before `day`. O(log n) per call."""

    def __init__(self, calendar: list[str], have: set | dict, raw_bars: list[dict], first: str | None = None):
        self.cal = list(calendar)
        self.raw_dates = [b["date"] for b in raw_bars]
        self.nt = not_traded_map(raw_bars, self.cal) if raw_bars else {}
        first = first if first is not None else (min(have) if have else None)
        pre, n = [0], 0
        for d in self.cal:
            if first is not None and d >= first and d not in have and d not in self.nt:
                n += 1
            pre.append(n)
        self.pre = pre
        self.empty = first is None

    def count(self, day: str, n: int) -> int:
        k = bisect.bisect_right(self.cal, day)                 # sessions <= day
        lo = max(0, k - n)
        if self.empty:
            return k - lo
        base = self.pre[k] - self.pre[lo]
        # sessions after the last bar on/before `day` whose proof is a LATER bar: not known on `day` -> missing
        j = bisect.bisect_right(self.raw_dates, day) - 1
        if 0 <= j and j + 1 < len(self.raw_dates):
            c = self.raw_dates[j + 1]
            a = max(lo, bisect.bisect_right(self.cal, self.raw_dates[j]))
            base += sum(1 for d in self.cal[a:k] if self.nt.get(d) == c)
        return base


def _event_flags(ps, sym: str, e: dict, adj: list[dict], asof: str, window: list[str], calendar: list[str],
                 cfg: dict, flags: list[str]) -> tuple[list[str], list[str]]:
    """G157 (AR-E16): the row flags of the corporate-action events and the series (demerger unadjusted / adjusted, cash
    events, corporate-action residual, source-series collision, surveillance series), appended to `flags`. Called
    before any gap-count gate, so every row the stock gets (stale, gappy, liquidity, lender type) carries them.
    -> (unadjusted demerger dates, residual dates) inside the window: the caller's later reason gates."""
    mflags = e.get("flags") or []
    upto = [d for d in calendar if d <= asof]
    # the ranking exclusion (reason DEMERGER_UNADJUSTED_REVIEW) stays tied to the lookback window; G159 (AR-W17): the
    # row flag is published for max(lookback, price_history) sessions, so the browser's trailing peak (260 sessions)
    # never holds the unadjusted pre-ex closes without a DEMERGER_CHECK
    dem = [ex for ex in _demergers(e) if window and window[0] <= ex <= asof]
    span = upto[-max(len(window), int(cfg.get("price_history_sessions", 260))):]
    for ex in _demergers(e):
        if span and span[0] <= ex <= asof:
            flags.append(f"DEMERGER_UNADJUSTED_REVIEW {ex}")
        elif span and ex < span[0]:                 # LA10-7: a word of its own, so the rank exit and the algo exits stay on
            flags.append(f"DEMERGER_UNADJUSTED_OLD {ex}")
    # G134 (B2-3): a demerger the store adjusted with a reviewed price-factor row (G044) is ranked normally, but the
    # row keeps 'DEMERGER_ADJUSTED <ex-date>': the browser keeps the stop-loss and trim off for Jay's lot bought before
    # it until his holdings.csv marks that lot's cost basis checked. G159 (AR-W17): no window - every such ex-date on
    # or before the data date, so the guard lasts as long as an unchecked old lot can be held
    for ex in adjusted_demerger_dates(e):
        if ex <= asof:
            flags.append(f"DEMERGER_ADJUSTED {ex}")
    if any(f.startswith("SOURCE_SERIES_COLLISION") for f in mflags):
        flags.append("SOURCE_SERIES_COLLISION")
    # batch 6A.7: the latest bar in a surveillance series (BE = trade-to-trade, BZ = Z group) - the stock is still
    # ranked, but no new buy (engine/decision/pipeline.py, todays_list.SURVEILLANCE_SERIES)
    ser = str(adj[-1].get("series") or "").strip().upper()
    if ser in SURVEILLANCE_SERIES:
        flags.append(f"SURVEILLANCE_SERIES {ser}")
    # G158 (AR-E17): a read dividend / rights amount is published as its factor for every ex-date the store knows on
    # or before the data date, so the browser adjusts Jay's entry (also a lot older than price_history) and the
    # trailing peak exactly as rules.decide does; an unread amount is flagged UNADJUSTED_CASH_EVENT only
    # for cash_event_unread_watch_sessions sessions (stop-loss and trim off meanwhile). Momentum stays price-only
    # (NSE's index method): the stock is ranked either way.
    recent = upto[-int(cfg.get("cash_event_unread_watch_sessions", CASH_EVENT_UNREAD_WATCH_SESSIONS_DEFAULT)):]
    cadj = cash_adjustments(ps, sym, e)
    for c in cadj["read"]:
        if c["ex_date"] <= asof:                    # every read event the store knows (lead ruling: old lots too)
            flags.append(f"CASH_EVENT_FACTOR {c['ex_date']} {c['kind']} {c['factor']:.6f}")
    for c in cadj["unread"]:
        if recent and recent[0] <= c["ex_date"] <= asof:
            flags.append(f"UNADJUSTED_CASH_EVENT {c['ex_date']} {c['kind']}")
    # G034 (B2-3): a corporate-action residual above 12% inside the lookback (a demerger date is the demerger gate's)
    res = [d for d in residual_dates(e) if window and window[0] <= d <= asof and d not in dem]
    # 07-2: older dates too, as a row flag only (the ranking looks at the lookback alone): the browser compares Jay's own
    # buy price with today's close, and a lot bought before such a jump must not show a false stop-loss SELL. A demerger
    # has its own flag above, adjusted or not: its jump is explained
    done = set(adjusted_demerger_dates(e)) | set(_demergers(e))
    for d in [d for d in residual_dates(e) if window and d < window[0] and d not in done] + res:
        flags.append(f"CA_RESIDUAL_REVIEW {d}")
    return dem, res


def after_last_pause(dates: list[str], calendar: list[str], n: int, limit: int) -> int:
    """Index in `dates` (the days with a bar, oldest first) of the first bar after the latest pause of more than `limit` store
    sessions inside the last n bars; 0 = no such pause. A pause that lies further back does not touch any number of the rank."""
    for i in range(len(dates) - 1, max(0, len(dates) - n), -1):
        if bisect.bisect_left(calendar, dates[i]) - bisect.bisect_right(calendar, dates[i - 1]) > limit:
            return i
    return 0


def symbol_prices(ps: PriceStore, sym: str, asof: str, calendar: list[str], cfg: dict) -> dict:
    """-> {"ok": bool, "closes", "reasons", "missing", "flags", "last", "last_close", "gaps"} for one symbol.

    last_close: the stock's latest split/bonus-adjusted NSE close on or before the data date (its date = "last"),
    set whenever the adjusted series is usable (corporate actions verified), even when a later gate excludes
    the stock (STALE_PRICES, PRICE_GAPS_IN_LOOKBACK, liquidity). None for PRICE_SOURCE_FAILED and
    CORPORATE_ACTIONS_UNVERIFIED: no trustworthy close, so none is published (never invented)."""
    e = ps.entry(sym)
    out = {"ok": False, "closes": [], "reasons": [], "missing": [], "flags": [], "last": None, "last_close": None,
           "gaps": None}
    if not e or e.get("status") != "ok":
        out.update(reasons=["PRICE_SOURCE_FAILED"], missing=["price_history"])
        return out
    if ps.file_unreadable(sym):
        # a damaged raw or adjusted file: no trustworthy close, the symbol is left out (never a crash, CODE-10)
        out.update(reasons=["PRICE_SOURCE_FAILED"], missing=["price_history"])
        return out
    flags = e.get("flags") or []
    adj = [b for b in ps.adj(sym) if b["date"] <= asof and b.get("close")]
    if "CORPORATE_ACTIONS_UNVERIFIED" in flags or not adj:
        out.update(reasons=["CORPORATE_ACTIONS_UNVERIFIED"], missing=["corporate_actions"])
        out["last"] = adj[-1]["date"] if adj else None
        return out
    out["last"] = adj[-1]["date"]
    out["last_close"] = adj[-1]["close"]
    n = int(cfg.get("lookback_sessions", 253))
    upto = [d for d in calendar if d <= asof]
    window = upto[-n:]
    # G157 (AR-E16): every flag that does not depend on the gap count is built HERE, before the STALE_PRICES and
    # PRICE_GAPS returns - the browser reads only the row, so a stale or gappy demerger stock must keep its flag
    dem, res = _event_flags(ps, sym, e, adj, asof, window, calendar, cfg, out["flags"])
    if out["last"] < asof:
        out.update(reasons=["STALE_PRICES"], missing=["price_history_current"])
        return out
    have = {b["date"] for b in adj}
    first = adj[0]["date"]
    gaps = [d for d in window if d >= first and d not in have]
    if gaps:
        # batch B2 (6C-S1): a session proven NOT_TRADED by the next bar's own previous close is no lost bar
        raw = [b for b in ps.raw(sym) if b["date"] <= asof]
        nt = not_traded_map(raw[-(n + len(gaps) + 2):], upto) if raw else {}
        out["not_traded_sessions"] = sum(1 for d in gaps if d in nt)
        gaps = [d for d in gaps if d not in nt]
    out["gaps"] = len(gaps)
    limit = int(cfg.get("max_price_gap_sessions_12m", 5))
    if len(gaps) > limit:
        out.update(reasons=["PRICE_GAPS_IN_LOOKBACK"], missing=["price_history_gaps"])
        out["flags"].append(f"PRICE_GAPS_{len(gaps)}_OF_{len(window)}")
        return out
    if gaps:
        out["flags"].append(f"PRICE_GAPS_{len(gaps)}_OF_{len(window)}")
    if dem:
        # G001 phase 1 (B1-1, D79): the adjusted series falls on an unadjusted demerger ex-date without a loss to
        # the holder; inside the lookback that false fall drives momentum. Fail closed: out of the percentile pool
        # (it can neither be pushed below rank 40 nor shift other stocks' percentiles) until a reviewed
        # price-factor row adjusts the series (phase 2, B2-3 G044). last_close stays: a held stock keeps its close.
        out.update(reasons=["DEMERGER_UNADJUSTED_REVIEW"], missing=["demerger_price_factor"])
        return out
    if res:
        # G034: the series is not trusted across a large unexplained move at a corporate-action date: out of the
        # percentile pool (no BUY), the close kept, until a reviewed override row clears it in the store
        out.update(reasons=["CA_RESIDUAL_REVIEW"], missing=["reviewed_corporate_action_row"])
        return out
    start = after_last_pause([b["date"] for b in adj], upto, n, int(cfg.get("max_pause_sessions", 20)))
    out.update(ok=True, closes=[b["close"] for b in adj[start:]])
    return out


def store_coverage(ps: PriceStore, symbols: list[str], asof: str) -> dict:
    """How many universe symbols have a RAW bar dated `asof` (audit 9 Dec 2026, CODE-01).
    -> {"with_bar": n, "universe": N, "share": n / N}. A symbol with no file, or whose last bar on or before
    `asof` is older, does not count. N = every symbol of the universe file (never only the ones in the store)."""
    n = 0
    for sym in symbols:
        if ps.file_unreadable(sym):
            continue                      # a damaged raw or adjusted file counts against coverage (CODE-10)
        for b in reversed(ps.raw(sym)):
            if b["date"] <= asof:
                n += b["date"] == asof
                break
    total = len(symbols)
    return {"with_bar": n, "universe": total, "share": (n / total) if total else 0.0}


def regime(ps: PriceStore, asof: str, ema_span: int, label: str, calendar: list[str] | None = None,
           cfg: dict | None = None) -> dict:
    """NIFTY 50 close vs its 200-EMA on the data date `asof` (no bar after it is read).

    Fail closed (audit 9 Dec 2026, CODE-02; spec: no new BUY when the index data is missing): the state is UNKNOWN,
    with a `reason`, when the index series has no bar, does not end on `asof`, or - when the store calendar is
    given - misses more than cfg max_price_gap_sessions_12m (default 5, the S4 limit) of the store's last
    cfg lookback_sessions (default 253) sessions up to `asof`. close / ema200 / asof still describe the last index
    bar read, so the page can show what the stale figure was."""
    bars = [b for b in ps.index(REGIME_INDEX_FILE) if b["date"] <= asof and b.get("close")]
    if not bars:
        return {"state": "UNKNOWN", "close": None, "ema200": None, "index": "Nifty 50", "asof": None,
                "sessions": 0, "source": f"{label} index/{REGIME_INDEX_FILE} (missing)",
                "reason": f"no NIFTY 50 bar on or before {asof} in the store"}
    r = regime_state([b["close"] for b in bars], ema_span)
    r.update(index="Nifty 50", source=f"{label} get_index_history (market-data store)",
             asof=bars[-1]["date"], sessions=len(bars))
    why = None
    if bars[-1]["date"] != asof:
        why = f"NIFTY 50 series ends {bars[-1]['date']}, before the data date {asof}"
    elif calendar is not None:
        cfg = cfg or {}
        n = int(cfg.get("lookback_sessions", 253))
        limit = int(cfg.get("max_price_gap_sessions_12m", 5))
        window = [d for d in calendar if d <= asof][-n:]
        have = {b["date"] for b in bars}
        missing = [d for d in window if d not in have]
        r["gaps"] = len(missing)
        if len(missing) > limit:
            why = (f"NIFTY 50 series misses {len(missing)} of the store's last {len(window)} sessions "
                   f"(limit {limit}); first missing {missing[0]}, last missing {missing[-1]}")
    if why:
        r.update(state="UNKNOWN", reason=why)
    elif r["state"] == "UNKNOWN":
        r["reason"] = f"NIFTY 50 history too short for a {ema_span}-EMA ({len(bars)} sessions)"
    return r


def liquidity_screen(ps: PriceStore, symbols: list[str], asof: str, min_value_rs: float | None = None) -> dict:
    """engine/universe/liquidity.screen on the store's RAW series -> {symbol: status}, summary. min_value_rs: the trading limit
    of the list of all companies (D240); None = the lowest 10% go (the 500)."""
    res = liquidity.screen(ps.root, symbols, asof, raw=ps.raw, min_value_rs=min_value_rs, calendar=ps.calendar(symbols),
                           gaps=liquidity.known_gaps(ps.root, ps.manifest))
    return {"by_symbol": {r["symbol"]: r for r in res["rows"]},
            "summary": {k: res[k] for k in ("asof", "window_from", "window_sessions", "ranked", "dropped",
                                            "missing", "eligible_count", "method")}}


def price_history(ps: PriceStore, symbols: list[str], calendar: list[str], asof: str, n: int) -> dict:
    dates = [d for d in calendar if d <= asof][-n:]
    closes = {}
    for sym in symbols:
        by = {b["date"]: b["close"] for b in ps.adj(sym)}
        if not by:
            continue
        row = [round(by[d], 2) if by.get(d) is not None else None for d in dates]
        if any(v is not None for v in row):
            closes[sym] = row
    return {"dates": dates, "closes": closes,
            "note": f"Split/bonus-adjusted closes (NSE factors, D15) for the last {len(dates)} sessions; "
                    "null = no bar that day."}


# ---------------------------------------------------------------- G073 (SW-2): the peak staircase
# The trailing stop (D22b) needs the highest close since Jay's buy date, which can be older than the ~260 sessions of
# price_history. The staircase is the list of closes that are higher than EVERY later close (suffix maxima), oldest
# first: the highest close since any date d = the first staircase point dated on or after d. Exact over the whole
# store, a few dozen points per stock (real store 16 Dec 2026: 500 symbols, mean 30, max 127 points).
def staircase(series: list[tuple[str, float]]) -> list[tuple[str, float]]:
    """[(date, value)] oldest first -> the points whose value is STRICTLY higher than every later value, oldest first
    (values strictly falling). On a tie the later date is kept, so the answer is the same and the list is shorter."""
    out, best = [], None
    for d, v in reversed(series):
        if v is None:
            continue
        if best is None or v > best:
            out.append((d, v))
            best = v
    out.reverse()
    return out


def highest_since(points: list[tuple[str, float]], since: str) -> float | None:
    """The highest value dated on or after `since` from a staircase (its first point on or after it); None when no
    point is (since is after the last bar)."""
    for d, v in points:
        if d >= since:
            return v
    return None


TRADING_DAYS = Path(__file__).resolve().parents[1] / "config" / "benchmarks" / "nifty50_price.csv"      # NSE Indices, made longer every week
_DAYS: dict = {}


def _trading_days() -> tuple[set[str], str, dict]:
    """-> (the days of that file and the announced special sessions, the last day of the file, the holiday list), read once."""
    if not _DAYS:
        from decision import calendar as cal
        try:
            with open(TRADING_DAYS, encoding="utf-8", newline="") as fh:
                days = {r["date"] for r in csv.DictReader(fh)}
        except (OSError, KeyError, csv.Error):
            days = set()
        hol = cal.load_holidays()
        _DAYS["x"] = (days | {d.isoformat() for d in hol.get("special") or {}}, max(days, default=""), hol)
    return _DAYS["x"]


def lost_closes(bars: list[dict], entry: dict, asof: str) -> list[dict]:
    """Last Audit 1, LA14-7: the closes of trading days the store has no row for, as [{"date", "close"}] in the prices of `bars` (the
    split/bonus-adjusted series). NSE's service has no row for its special sessions on a weekend (Muhurat trading, the budget), and on some days
    only one of another paper of the company; but the next row says the close before it (NSE PREVCLOSE). Where that is not the close of the
    row before, a day is lost, and the highest close of a holder (D22b) may lie on it. Used for the highest close alone, never for a rank.
    The day = the last trading day between the two rows; no trading day between them, a factor or a flagged jump between them: nothing."""
    from decision import calendar as cal
    days, end, hol = _trading_days()
    breaks, out = break_dates(entry), []
    rows = [b for b in bars if b.get("date") and b["date"] <= asof and b.get("close")]
    for p, c in zip(rows, rows[1:]):
        pc, f = c.get("prev_close"), p.get("adj_factor")
        if not _good(pc) or f != c.get("adj_factor") or abs(pc - p["close"]) <= store.PREV_CLOSE_TOL * (f or 1.0) + 1e-6 \
                or any(p["date"] < d <= c["date"] for d in breaks):
            continue
        a, z = dt.date.fromisoformat(p["date"]), dt.date.fromisoformat(c["date"])
        between = [(z - dt.timedelta(days=k)).isoformat() for k in range(1, (z - a).days)]           # newest first
        day = next((d for d in between if d in days), None)
        if day is None and c["date"] > end:            # younger than the file: the holiday list, else the day before the row
            day = next((d for d in between if cal.is_session(d, hol)), between[0] if between else None)
        if day:
            out.append({"date": day, "close": pc})
    return out


def cash_adjusted_series(bars: list[dict], read: list[dict], asof: str) -> list[tuple[str, float]]:
    """G158: each split/bonus-adjusted close x the read dividend / rights factors with day < ex-date <= asof (the
    product rules._factor_after takes for the engine's own peak and wealth_core.js highestCloseSince for the
    browser's), rounded to 2 decimals like price_history. Bars after asof or without a close are left out."""
    out = []
    for b in bars:
        d, c = b.get("date"), b.get("close")
        if not d or d > asof or not isinstance(c, (int, float)) or isinstance(c, bool) or c <= 0:
            continue
        f = 1.0
        for e in read or []:
            if d < e["ex_date"] <= asof:
                f *= e["factor"]
        out.append((d, round(c * f, 2)))
    return out


def peak_staircases(ps: PriceStore, symbols: list[str], asof: str) -> dict:
    """-> {"symbols": {sym: {"from", "points": [(date, value)]}}, "skipped": {sym: reason}}.

    G001: an unadjusted demerger (store flag DEMERGER_UNADJUSTED <date>) or a corporate-action residual above 12%
    (CA_RESIDUAL_ABOVE_12PCT <date>) on or before asof makes the series untrustworthy ACROSS that date, so the
    staircase starts on the latest such date (`from`): a buy date before it gets no staircase answer (the browser
    says the trail is only partly checked), never a peak from before a false fall. A reviewed DEMERGER_ADJUSTED
    series is right and is used whole. No staircase for a failed or unreadable source or unverified corporate
    actions (no trustworthy close, the same rule as symbol_prices). Unread cash events (UNADJUSTED_CASH_EVENT) are
    not adjusted, exactly like price_history and the engine; the stop is gated for their watch window elsewhere."""
    out = {"symbols": {}, "skipped": {}}
    for sym in symbols:
        e = ps.entry(sym) or {}
        if e.get("status") != "ok" or ps.file_unreadable(sym):
            out["skipped"][sym] = "PRICE_SOURCE_FAILED: no trustworthy close in the store"
            continue
        flags = e.get("flags") or []
        if "CORPORATE_ACTIONS_UNVERIFIED" in flags:
            out["skipped"][sym] = "CORPORATE_ACTIONS_UNVERIFIED: the adjusted series is not verified"
            continue
        bars = [b for b in ps.adj(sym) if b.get("date") and b["date"] <= asof and b.get("close")]
        if not bars:
            out["skipped"][sym] = "PRICE_SOURCE_FAILED: no bar on or before the data date"
            continue
        cut = series_cut(e, asof)
        start = cut or bars[0]["date"]
        read = cash_adjustments(ps, sym, e)["read"]
        bars = sorted(bars + lost_closes(bars, e, asof), key=lambda b: b["date"])              # LA14-7
        series = [x for x in cash_adjusted_series(bars, read, asof) if x[0] >= start]
        if not series:
            out["skipped"][sym] = f"SERIES_REVIEW: no bar on or after the flagged date {start}"
            continue
        out["symbols"][sym] = {"from": start if cut else series[0][0], "points": staircase(series)}
    return out


# ---------------------------------------------------------------- DH-2b order-helper data (G146, G149, G150)
# Display data for the website's order helpers; nothing here changes a label, a rank or an order (AD8).
ORDER_HELPER_SOURCE = "NSE official MCP get_stock_history (market-data store)"
LOWS_N = 10           # G149 / S6: the 10-session low (D116 (6), backtest.swing_atr_stop lookback)
ATR_N = 14            # ATR(14), Wilder (engine/algo/indicators.atr, the same code as backtest family 3 swing_atr)
# M1 (Q1 audit, 17 Dec 2026): ATR(14) is worked out over the last ATR_WINDOW bars only, so only the bars the value
# depends on are checked. Wilder smoothing gives the seed a weight of (13/14)^(250-14) ~ 3e-8, so the value equals the
# whole-series ATR to the paisa; 250 bars = about one NSE trading year, short enough that an old bad bar (or a
# 2022 gap) no longer removes the ATR for ever, long enough that the start never shows in the 2-decimal value.
ATR_WINDOW = 250


def _month_add(ym: str, k: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7])
    t = y * 12 + (m - 1) + k
    return f"{t // 12:04d}-{t % 12 + 1:02d}"


def _last_weekday(ym: str) -> str:
    import datetime as dt
    y, m = int(ym[:4]), int(ym[5:7])
    d = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d.isoformat()


def _good(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and x > 0


def _last_session(ym: str, holidays: dict | None) -> str:
    """G217: the last NSE session of month ym - the last weekday that is not an NSE holiday (engine/config/
    nse_holidays.json via decision.calendar.is_session). Without a holiday list: the last weekday (the safe side)."""
    import datetime as dt
    from decision import calendar as cal
    y, m = int(ym[:4]), int(ym[5:7])
    d = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
    while not cal.is_session(d, holidays):
        d -= dt.timedelta(days=1)
    return d.isoformat()


def month_end_series(bars: list[dict], asof: str, months: int = 60, start: str | None = None,
                     holidays: dict | None = None) -> dict | None:
    """G146: from split/bonus-adjusted bars, the close of the last bar of each month for the `months` months ending
    with asof's month (bars dated after asof are never read), and the highest daily close in that window.
    start (a flagged cut date) begins the window there. -> {"months": [(YYYY-MM, close, date)], "last_partial",
    "high": (close, date), "from", "gaps", "early"} or None when no bar is in the window. Closes rounded to 2 decimals.
    G216: every month keeps the date of its close; "gaps" = months between the first and the last month with no bar
    at all (shown as missing, never as an earlier close); "early" = complete months (not the last) whose close is from
    before that month's last NSE session (the stock did not trade at the month end). G217: the month's last session
    skips NSE holidays (holidays = decision.calendar.load_holidays), so a holiday on the last weekday is not partial."""
    first_month = _month_add(asof[:7], -(months - 1))
    lo = max(first_month + "-01", start or "")
    use = [b for b in bars if isinstance(b, dict) and lo <= str(b.get("date") or "") <= asof and _good(b.get("close"))]
    if not use:
        return None
    by: dict = {}
    for b in use:
        by[b["date"][:7]] = (b["date"][:7], round(b["close"], 2), b["date"])
    out = [by[k] for k in sorted(by)]
    hi = max(use, key=lambda b: (b["close"], b["date"]))
    last = out[-1]
    gaps, k = [], out[0][0]
    while k < last[0]:
        if k not in by:
            gaps.append(k)
        k = _month_add(k, 1)
    early = [m for m, _, d in out[:-1] if d < _last_session(m, holidays)]
    # last_partial (M4, lead review): the last month's close is from before that month's last session - the month is
    # still running (data date inside it) or the stock did not trade at its end
    return {"months": out, "last_partial": last[2] < _last_session(last[0], holidays),
            "high": (round(hi["close"], 2), hi["date"]), "from": use[0]["date"], "gaps": gaps, "early": early}


def month_end_closes(ps: PriceStore, symbols: list[str], asof: str, months: int = 60, holidays: dict | None = None) -> dict:
    """G146 for each symbol (the BUY rows) -> {"symbols": {sym: month_end_series}, "skipped": {sym: reason}}. The same
    trust rules as peak_staircases: no series for a failed / unreadable source or unverified corporate actions; an
    unadjusted demerger or a corporate-action residual on or before asof starts the window at that date (G001)."""
    out = {"symbols": {}, "skipped": {}}
    for sym in sorted(set(symbols)):
        e = ps.entry(sym) or {}
        if e.get("status") != "ok" or ps.file_unreadable(sym):
            out["skipped"][sym] = "PRICE_SOURCE_FAILED: no trustworthy close in the store"
            continue
        if "CORPORATE_ACTIONS_UNVERIFIED" in (e.get("flags") or []):
            out["skipped"][sym] = "CORPORATE_ACTIONS_UNVERIFIED: the adjusted series is not verified"
            continue
        s = month_end_series(ps.adj(sym), asof, months, start=series_cut(e, asof), holidays=holidays)
        if s is None:
            out["skipped"][sym] = "PRICE_SOURCE_FAILED: no bar in the last 60 months up to the data date"
            continue
        out["symbols"][sym] = s
    return out


def lows_and_atr(bars: list[dict], asof: str, start: str | None = None) -> dict:
    """G149: from split/bonus-adjusted bars dated on or before asof, the last 10 daily lows (oldest -> newest) and the
    Wilder ATR(14) over the last ATR_WINDOW bars (engine/algo/indicators.atr, as backtest.swing_atr_stop's input).
    start (series_cut: an unadjusted demerger / CA residual, G001) drops every bar before it; too few bars after it
    skips the field with a SERIES_REVIEW reason naming the date (I1). -> {"lows_10", "atr14", "store_date"} with a
    key left out and its reason in "skipped" {field: reason}."""
    # M2 (lead review): a bar with a bad close is kept, never silently dropped: it skips lows_10 when it is one of the
    # last 11 bars (the 10 lows and the close before them) and atr14 when it is in the ATR window (true range needs
    # each close)
    use = [b for b in bars if isinstance(b, dict) and b.get("date") and (start or "") <= str(b["date"]) <= asof]
    short = (f"SERIES_REVIEW: unadjusted corporate action on {start} - short history after it, " if start
             else "short history ")
    out: dict = {"skipped": {}}
    if not use or use[-1]["date"] != asof or not _good(use[-1].get("close")):
        why = f"no adjusted bar on the data date {asof} in the store"
        out["skipped"] = {"lows_10": why, "atr14": why}
        return out
    out["store_date"] = asof
    lows = [b.get("low") for b in use[-LOWS_N:]]
    if len(lows) < LOWS_N:
        out["skipped"]["lows_10"] = f"{short}({len(lows)} of {LOWS_N} sessions)"
    elif not all(_good(x) for x in lows):
        out["skipped"]["lows_10"] = "a low is missing in the last 10 adjusted bars"
    elif not all(_good(b.get("close")) for b in use[-(LOWS_N + 1):]):
        out["skipped"]["lows_10"] = "a close is missing in the last 11 adjusted bars"
    else:
        out["lows_10"] = [round(x, 2) for x in lows]
    a, why = atr_window(use, start, ATR_N)
    if why is None:
        out["atr14"] = round(a, 2)
    else:
        out["skipped"]["atr14"] = why
    return out


def atr_window(use: list[dict], start: str | None = None, n: int = ATR_N) -> tuple[float | None, str | None]:
    """M1 / I1 (Q1 audit): the one Wilder ATR(n) rule for the store's adjusted bars, used by lows_and_atr (order
    helpers) and case_against.price_stats (check 4). `use` = the bars already limited to <= asof and >= start (the
    series_cut date, G001; start only names it in the reason). Only the last ATR_WINDOW bars are read and checked.
    -> (unrounded ATR, None) or (None, reason)."""
    from algo import indicators as I
    short = (f"SERIES_REVIEW: unadjusted corporate action on {start} - short history after it, " if start
             else "short history ")
    win = use[-ATR_WINDOW:]
    hl = [(b.get("high"), b.get("low")) for b in win]
    if len(win) <= n:
        return None, f"{short}({len(win)} bars; {n + 1} needed for ATR({n}))"
    if not all(_good(h) and _good(lo) for h, lo in hl):
        return None, f"high / low missing on a bar in the last {ATR_WINDOW} bars of the store"
    if not all(_good(b.get("close")) for b in win):
        return None, f"a close is missing on a bar in the last {ATR_WINDOW} bars of the store"
    a = I.atr([h for h, _ in hl], [lo for _, lo in hl], [b["close"] for b in win], n)[-1]
    return (a, None) if _good(a) else (None, "ATR could not be worked out")


def tick_basis(raw_bars: list[dict], calendar: list[str], asof: str, order_day: str) -> tuple[tuple[str, float] | None, str | None]:
    """G150: NSE sets a stock's tick for a month from its close on the PREVIOUS month's last trading day. order_day =
    the next NSE session after the signal close asof (holiday list), the day the order is for. -> ((date, raw close),
    None) or (None, reason). The month before order_day is complete in the store calendar up to asof (order_day is
    the very next session), so its last session is the calendar's last session of that month on or before asof. The
    RAW (traded) close on that day is required - never an adjusted price, never a nearby day's close."""
    if not order_day or order_day <= asof:
        return None, "the next NSE session after the signal close is not known"
    prev = _month_add(order_day[:7], -1)
    days = [d for d in calendar if d[:7] == prev and d <= asof]
    if not days:
        return None, f"no store session in {prev} (the month before the order day {order_day})"
    last = days[-1]
    bar = next((b for b in raw_bars if isinstance(b, dict) and b.get("date") == last), None)
    if bar is None or not _good(bar.get("close")):
        return None, f"no raw close on {last} (the last session of {prev}) in the store"
    return (last, round(bar["close"], 2)), None


def universe_ticks(ps: PriceStore, symbols: list[str], asof: str, calendar: list[str], order_day: str | None,
                   costs: dict | None) -> dict:
    """G245 (D129 (3)): the DH-2b NSE tick for every universe symbol, so a SELL / TRIM ticket (any held stock) can be
    rounded on the stock's own tick - the same rule as buy[].nse_tick (tick_basis: the raw close on the last session of
    the month before order_day, the costs_tax.json table in force on order_day). -> {sym: nse_tick dict}; a symbol
    without a trustworthy raw close is left out (its ticket stays in paise, with a note)."""
    import costs_tax
    if not order_day:
        return {}
    table, tinfo = costs_tax.nse_tick_table_on(order_day, costs)
    if table is None:
        return {}
    out = {}
    for sym in sorted(set(symbols)):
        e = ps.entry(sym) or {}
        if e.get("status") != "ok" or ps.file_unreadable(sym):
            continue
        basis, _why = tick_basis(ps.raw(sym), calendar, asof, order_day)
        if basis is None:
            continue
        out[sym] = {"tick": costs_tax.nse_tick_for(basis[1], table), "basis_close": basis[1], "basis_date": basis[0],
                    "source": tinfo["source"], "effective_from": tinfo["effective_from"], "for_month": order_day[:7]}
    return out


def order_helper_data(ps: PriceStore, symbols: list[str], asof: str, calendar: list[str], order_day: str | None,
                      costs: dict | None) -> dict:
    """DH-2b: per symbol {"lows_10", "atr14", "store_date", "nse_tick", "skipped": {field: reason}} for the BUY rows.
    nse_tick = {tick, basis_close, basis_date, source}: the tick in force on order_day from the raw close on the last
    session of the month before it (tick table: costs_tax.json nse_tick_size in force on order_day)."""
    import costs_tax
    table, tinfo = (None, {"reason": "the next NSE session after the signal close is not known (holiday list)"}) \
        if not order_day else costs_tax.nse_tick_table_on(order_day, costs)
    out = {}
    for sym in sorted(set(symbols)):
        e = ps.entry(sym) or {}
        if e.get("status") != "ok" or ps.file_unreadable(sym) or "CORPORATE_ACTIONS_UNVERIFIED" in (e.get("flags") or []):
            why = "no trustworthy series in the store (failed, unreadable or unverified corporate actions)"
            out[sym] = {"skipped": {"lows_10": why, "atr14": why, "nse_tick": why}}
            continue
        r = lows_and_atr(ps.adj(sym), asof, start=series_cut(e, asof))   # I1: never across a G001 cut
        if table is None:
            r["skipped"]["nse_tick"] = tinfo["reason"]
        else:
            basis, why = tick_basis(ps.raw(sym), calendar, asof, order_day)
            if basis is None:
                r["skipped"]["nse_tick"] = why
            else:
                r["nse_tick"] = {"tick": costs_tax.nse_tick_for(basis[1], table), "basis_close": basis[1],
                                 "basis_date": basis[0], "source": tinfo["source"], "effective_from": tinfo["effective_from"],
                                 "for_month": order_day[:7]}
        out[sym] = r
    return out
