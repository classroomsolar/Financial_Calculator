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
  * CA_RESIDUAL_ABOVE_12PCT <date> inside the lookback (G034, B2-3) -> INSUFFICIENT_DATA, reason CA_RESIDUAL_REVIEW,
    flag 'CA_RESIDUAL_REVIEW <date>' (no BUY; a held stock gets WATCH DATA) until a reviewed override row clears it.
  * a DIVIDEND / RIGHTS ex-date (G158, AR-E17; replaces the G140 2% gate): an amount NSE's text gives is ADJUSTED -
    flag 'CASH_EVENT_FACTOR <date> <KIND> <factor>' (dividend 1 - D / T-1 close; rights TERP / P, exact price only)
    for every such ex-date on or before the data date; rules.decide and the browser adjust the entry and the peak. An unread
    amount -> flag 'UNADJUSTED_CASH_EVENT <date> <KIND>' for model.json cash_event_unread_watch_sessions sessions
    (WATCH DATA meanwhile). Still ranked either way (momentum is price-only, NSE's index method).
  * the latest bar in series BE (trade-to-trade) or BZ -> flag 'SURVEILLANCE_SERIES <series>' (batch 6A.7): still
    ranked, but no BUY (the pipeline turns a BUY label into HOLD with the reason SURVEILLANCE_SERIES).
  * more than model.json max_price_gap_sessions_12m store sessions without a bar in the last
    lookback_sessions -> INSUFFICIENT_DATA, PRICE_GAPS_IN_LOOKBACK.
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
from pathlib import Path

from scoring import regime_state
from universe import liquidity, store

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
            out.append({"symbol": sym, "name": (r.get("company_name") or "").strip() or None,
                        "sector": (r.get("sector") or "").strip() or None,
                        "industry": (r.get("industry") or "").strip() or None,
                        "macro_sector": (r.get("macro_sector") or "").strip() or None,
                        "is_financial": fin,
                        "financial_type": (r.get("financial_type") or "").strip() if fin else "none"})
    return out


class PriceStore:
    """Read-only view of a market-data checkout, cached per symbol."""

    def __init__(self, root):
        self.root = Path(root)
        mf = self.root / "manifest.json"
        if not mf.exists():
            raise StoreError(f"no market-data store at {self.root} (manifest.json missing)")
        try:
            self.manifest = store.load_json(mf, {})
        except ValueError as e:
            raise StoreError(f"unreadable manifest.json: {e}") from e
        if not isinstance(self.manifest, dict):
            raise StoreError("unreadable manifest.json: not a JSON object")
        self._raw, self._adj, self._idx = {}, {}, {}
        self._cal = None
        self.unreadable: dict[str, str] = {}       # "raw/SYM" | "adj/SYM" | "index/NAME" -> "ErrorType: text"

    def entry(self, sym) -> dict:
        return (self.manifest.get("symbols") or {}).get(sym) or {}

    def _read(self, kind: str, key: str, path) -> list[dict]:
        bars, err = store.read_bars_checked(path)
        if err:
            self.unreadable[f"{kind}/{key}"] = err
        return bars

    def raw(self, sym) -> list[dict]:
        if sym not in self._raw:
            self._raw[sym] = self._read("raw", sym, store.raw_path(self.root, sym))
        return self._raw[sym]

    def adj(self, sym) -> list[dict]:
        if sym not in self._adj:
            self._adj[sym] = self._read("adj", sym, store.adj_path(self.root, sym))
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
        """NSE sessions seen in the store (store.trading_calendar), cached for the run."""
        if self._cal is None:
            self._cal = store.trading_calendar(self.root, list(symbols), raw=self.raw)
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
    if u["status"] == "changed":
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
    """G141 (B2-3): {symbol: date} of the stocks NSE's fresh Nifty 500 list no longer has, while the store's universe
    status (manifest `universe`, constituents.universe_status) is 'changed' - no new BUY for them until the reviewed
    universe file is merged. date = the day of the check. A removed list shorter than removed_count (a manifest that
    named only some of them) cannot say which stocks left: the key None is added, which blocks every new BUY (fail
    closed) until the next market_data run writes the full list. Any other status -> {} (DATA-06: a warning only)."""
    if not isinstance(u, dict) or u.get("status") != "changed":
        return {}
    day = str(u.get("checked_at_ist") or u.get("last_ok_fetch_ist") or "")[:10] or None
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
    reviewed override row (engine/config/corporate_action_overrides.json) clears it in the store."""
    return sorted({f.split()[1] for f in (entry or {}).get("flags") or []
                   if f.startswith("CA_RESIDUAL_ABOVE_12PCT ") and len(f.split()) > 1})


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


def corporate_actions_block(entry: dict) -> dict | None:
    """latest.json 2.1 watchlist[].corporate_actions from the store manifest (the get_corporate_actions call
    the market-data job made). Omitted unless that lookup was ok: a contradicted or missing factor must not
    let the browser adjust Sir's cost basis (it then shows 'check cost basis')."""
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
        events.append({"ex_date": ex, "kind": kind, "factor": f})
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
    # G134 (B2-3): a demerger the store adjusted with a reviewed price-factor row (G044) is ranked normally, but the
    # row keeps 'DEMERGER_ADJUSTED <ex-date>': the browser keeps the stop-loss and trim off for Sir's lot bought before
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
    # or before the data date, so the browser adjusts Sir's entry (also a lot older than price_history) and the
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
    for d in res:
        flags.append(f"CA_RESIDUAL_REVIEW {d}")
    return dem, res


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
    out.update(ok=True, closes=[b["close"] for b in adj])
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


def liquidity_screen(ps: PriceStore, symbols: list[str], asof: str) -> dict:
    """engine/universe/liquidity.screen on the store's RAW series -> {symbol: status}, summary."""
    res = liquidity.screen(ps.root, symbols, asof, raw=ps.raw)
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
        cut = [d for d in demerger_dates(e) + residual_dates(e) if d <= asof]
        start = max(cut) if cut else bars[0]["date"]
        read = cash_adjustments(ps, sym, e)["read"]
        series = [x for x in cash_adjusted_series(bars, read, asof) if x[0] >= start]
        if not series:
            out["skipped"][sym] = f"SERIES_REVIEW: no bar on or after the flagged date {start}"
            continue
        out["symbols"][sym] = {"from": series[0][0] if not cut else start, "points": staircase(series)}
    return out


def bar_on_or_after(bars: list[dict], day: str, last_allowed: str):
    """First bar dated on/after `day`, provided it is not after `last_allowed` (no look-ahead)."""
    for b in bars:
        if b["date"] >= day:
            return b if b["date"] <= last_allowed else None
    return None
