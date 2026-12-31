"""Step 4 backtest of the live 50% quality / 50% momentum model (report contract 1.1). Standard library only.

Plain words: we replay the past day by day. Every Friday close (the weekly check) we rank the Nifty 500 the
way the daily job does, using ONLY data known on that day, and buy the top names at the next open; every
day we check stop-losses and trims; at each financial-year end we pay capital-gains tax from the cash. The
result is compared with what the money would have done in the official NSE benchmark indices.

What makes it honest (PROJECT_MASTER section 7 Step 4, spec section 4):
  * signals at the close of T, trades at the open of the next session (D24); look-ahead tests in the suite.
  * universe = the Nifty 500 AS IT WAS on T (engine/index_history.py rebuilds it from NSE Indices press
    releases), minus the bottom 10% by 6-month traded value computed from data up to T only.
    W4: names that left the index are priced from market-data past_members/ (W3.2) on the dates they were
    members (PARTIAL labelled); member-days still without a price are counted (SURVIVORSHIP_PARTIAL).
  * quality half = the NSE quality lists AS THEY WERE on T (same rebuild; a list is used only after its
    launch date). A "today's lists applied to the past" run is reported as LOOK_AHEAD_BIASED and is never
    the verdict basis.
  * scoring reuses engine/scoring.py (_zscores, percentile_ranks, WEIGHT_VARIANTS, regime_state) and the
    sell rules mirror engine/decision/rules.py (tests prove both agree on the same inputs).
  * costs from costs_tax.trade_cost, FY tax from costs_tax.fy_tax (STCG/LTCG rates by date, exemption,
    set-off, carry-forward), paid from portfolio cash at each FY end (the last, partial FY at the end date).
    STT is cash cost only: it is kept out of the tax basis and the sale deductions (batch 6A.1,
    costs_tax.STT_TAX_RULE; before 6A.1 the basis and the gain carried it).
  * data windows (W3a, 9 Dec 2026): a session with no EQ bar is not tradable (a buy into it is cancelled; a
    held stock is valued at its last close and listed); each unadjusted demerger is excluded from 20 sessions
    before to 20 after its ex-date (backtest.json demerger_window); idle cash earns, and Sharpe deducts, the
    dated RBI 91-day T-bill cut-off yield from costs_tax.json and its weekly history file tbill_91d_history.json
    (batch 6C, 6.6), 0 before the first sourced date or beyond a 91-day tenor (flagged).
  * dividends (batch 6C, 6.5): NSE MCP DIVIDEND rows stored in the manifest (corporate_actions.dividend_events)
    are credited in cash on the ex-date per raw share held at the previous close, before the investor's slab tax
    (label DIVIDEND_LABEL); a held stock without rows is flagged DIVIDENDS_NOT_INCLUDED, never zero.
  * every grid run is reported; the verdict basis is fixed: post-tax default_50q_50m, PIT quality,
    percentile ranks, weekly check, regime gate on, model.json sell rules.
  * benchmarks only from niftyindices.com files in engine/config/benchmarks/ with a manifest (W3b format: every
    file's sha256 must match or it is refused); without them the run fails closed: verdict FAIL with criteria
    1-4 failed (BENCHMARKS_MISSING). The NIFTY 50 PRICE file (from 2021-01-01) gives the regime over the whole
    window; niftyindices' special weekend sessions are index-only dates (trades use store sessions).
  * execution variant T+1 VWAP (W4): the same orders filled at the next session's VWAP = traded_value / volume
    (raw store), next to the default T+1 open; reported for the three variants and the full grid.

CLI:
  python engine/backtest.py --store .data/market-data --out engine/reports/ [--grid full|default]
         [--benchmarks engine/config/benchmarks]
"""
from __future__ import annotations

import argparse
import bisect
import csv
import datetime as dt
import gzip
import hashlib
import json
import math
import re
import statistics
import subprocess
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

import costs_tax  # noqa: E402
import index_history  # noqa: E402
import scoring  # noqa: E402
from decision import prices as live_prices  # noqa: E402  (audit #4 B3: the live dividend / rights stop rule, G158)
from decision.prices import SURVEILLANCE_SERIES, GapCounter  # noqa: E402  (batch B2: gap rule, BT-07)
from decision.order_size import min_order_inr, too_small  # noqa: E402  (G174: one minimum order for both engines)
from market_engine import ema  # noqa: E402
from universe import dividends, membership_check, store  # noqa: E402
from universe.backfill import months_back  # noqa: E402

ROOT = ENGINE.parent
CONFIG = ENGINE / "config" / "backtest.json"
MODEL = ENGINE / "config" / "model.json"
UNIVERSE_CSV = ENGINE / "config" / "universe" / "nifty500.csv"
COSTS = ENGINE / "config" / "costs_tax.json"
SERIES_REVIEW = ENGINE / "config" / "series_review.json"
# G046: flags that need their own reviewed row (or are excluded); 07-2: UNEXPLAINED_MOVE, a jump no listed event explains
REVIEW_FLAGS = ("CA_RESIDUAL_ABOVE_12PCT", "UNEXPLAINED_MOVE")
NIFTY_HIST_URL = "https://www.niftyindices.com/reports/historical-data"
BENCH_KEYS = ("NIFTY 50 TRI", "NIFTY200 MOMENTUM 30 TRI", "NIFTY200 QUALITY 30 TRI")
QUALITY_KEYS = ("nifty500_quality50", "nifty200_quality30", "midcap150_quality50", "smallcap250_quality50")
PARENT_OF = {"nifty500_quality50": None, "nifty200_quality30": "nifty200", "midcap150_quality50": "midcap150",
             "smallcap250_quality50": "smallcap250"}
GAP_KEYS = ("series_unresolved_dates", "series_repair_pending", "source_gap_dates")
PAST_MEMBERS_DIR = "past_members"
PAST_MEMBER_INDUSTRY_DIRS = (ENGINE / "config" / "universe" / "lists_2026-12-07",
                             ENGINE / "config" / "quality_lists" / "2026-12-08")
UNCLASSIFIED_PAST_MEMBER = "UNCLASSIFIED_PAST_MEMBER"
EXECUTIONS = ("next_open", "t1_vwap")
NIFTYINDICES_HOST = "https://www.niftyindices.com/"


def vwap_of(bar: dict) -> float | None:
    """Session VWAP of one RAW bar = traded_value / volume (Jay, 9 Dec 2026). None when either is missing or 0."""
    tv, vol = bar.get("traded_value"), bar.get("volume")
    try:
        tv, vol = float(tv), float(vol)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(tv) and math.isfinite(vol)) or tv <= 0 or vol <= 0:
        return None
    return tv / vol


def _sha_file(p: Path) -> str | None:
    p = Path(p)
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


def canon_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _r(x, n=6):
    return None if x is None else round(float(x), n)


# =====================================================================================  dividends (batch 6C, 6.5)
# G041 (MB-3): the dividend reading lives in universe/dividends.py (one rule for the backtest and the paper-ledger
# replay); re-exported here unchanged.
DIVIDEND_LABEL = dividends.DIVIDEND_LABEL
_DIV_AMOUNT = dividends.DIV_AMOUNT_RE
dividend_amount = dividends.dividend_amount
dividend_events = dividends.dividend_events


def investor_surcharge(day: str, costs: dict) -> float:
    """audit #3 B11: the surcharge of Jay's own setting on `day` (0 today), for the capital-gains tax as well."""
    rows = (costs.get("investor_income_tax_assumption") or {}).get("surcharge_rate")
    return float(costs_tax.rate_on(rows, day)[0]) if rows else 0.0


def slab_tax_rate(day: str, costs: dict, flags: set | None = None) -> float:
    """04-2 / 03-1: the rate dividends and idle-cash interest are taxed at on `day` = slab x (1 + surcharge) x (1 + cess)
    from costs_tax.json investor_income_tax_assumption (Jay's own setting, ASSUMPTION; the paper clock's rule, G047). A
    missing slab entry raises: never a silent zero. flags (audit #3 B11): a set that collects EXPIRED_RATE of the cess."""
    inv = costs["investor_income_tax_assumption"]
    slab, _ = costs_tax.rate_on(inv["slab_rate"], day)
    surcharge = investor_surcharge(day, costs)
    cess, info = costs_tax.rate_on(costs["capital_gains_listed_equity_and_equity_mf"]["health_education_cess"], day)
    if flags is not None:
        flags.update(costs_tax._expired_flag("health_education_cess", info))
    return float(slab) * (1 + surcharge) * (1 + float(cess))


AFTER_ALL_TAX_BASIS = ("after costs, capital-gains tax and slab tax on dividends and idle-cash interest (costs_tax.json "
                       "investor_income_tax_assumption, Jay's setting: {rate:.1%} of the income), paid from the account "
                       "at each financial-year end, the last part-year at the end of the window; the pass criteria stay on "
                       "the capital-gains-tax figure they were registered on")


IF_SOLD_BASIS = ("the same, and every share still held is sold at the last close: sale costs and the capital-gains tax on the "
                 "open gains taken off too, as the index-fund line beside it (D255)")


def after_all_tax(curve: list, income: list, costs: dict, flags: set | None = None, closing: dict | None = None) -> dict:
    """03-1: the post-tax curve with the slab tax of its dividends and idle-cash interest taken out too. income =
    [(day, rupees)]. At each FY end the account gives up the share t / value of itself, so later growth on the tax money
    is lost as well.
    closing (P4-5): {shares, open_gains_inr, open_gains_tax_inr, sale_costs_inr} of selling all holdings on the last day ->
    block if_sold, a line of its own; the curve and the other figures stay without that sale."""
    if len(curve) < 2:
        return {"status": "MISSING", "reason": "no equity curve"}
    last = {costs_tax.financial_year(d): (d, v) for d, v in curve}
    keep, total, by_fy, out, due = 1.0, 0.0, {}, [], {}
    before = 1.0                                             # the share kept before the last day's own slab tax
    for d, g in income:
        fy = costs_tax.financial_year(d)
        due[fy] = due.get(fy, 0.0) + g * slab_tax_rate(d, costs, flags)
    for d, v in curve:
        fy, before = costs_tax.financial_year(d), keep
        if d == last[fy][0] and due.get(fy):
            tax = due[fy] * keep
            keep *= 1 - due[fy] / v
            total += tax
            by_fy[fy] = round(tax, 2)
        out.append([d, v * keep])
    m = curve_metrics(out, 0.0)
    sold = {}
    if closing is not None:
        end = out[-1][1] - before * (closing["sale_costs_inr"] + closing["open_gains_tax_inr"])
        sold = {"if_sold": {**closing, "end_value_inr": round(end, 2), "cagr": curve_metrics(out[:-1] + [[out[-1][0], end]], 0.0)["cagr"],
                            "basis": IF_SOLD_BASIS}}
    return {"status": "ok", "cagr": m["cagr"], "max_drawdown": m["max_drawdown"], "end_value_inr": round(out[-1][1], 2),
            "income_inr": round(sum(g for _, g in income), 2), "slab_tax_inr": round(total, 2), "slab_tax_by_fy": by_fy, **sold,
            "basis": AFTER_ALL_TAX_BASIS.format(rate=slab_tax_rate(curve[-1][0], costs))}


def dividend_gap_check(stock_years: list[dict], index_gap: dict, *, band: float = 4.0) -> dict:
    """Plausibility check of the MCP dividend rows against the index TRI-minus-price gap (batch 6C, 6.5).

    stock_years: [{"symbol", "year", "events": [{"exDate", "amount_inr", "close_before_ex_inr"}]}]
    index_gap:   {"<year>": {"tri_start", "tri_end", "price_start", "price_end"}} (same index, same dates)

    For each stock-year the dividend part of a total-return series is g = prod(1 + D / close before the ex-date) - 1
    (dividends reinvested at the close before the ex-date). The index gap is G = (TRI_end / TRI_start) /
    (PRICE_end / PRICE_start) - 1. One stock is not the index, so this is a band, not an equality: the row is
    CONSISTENT when G / band <= g <= G x band, else REVIEW (a missing row gives g near 0, a rupee amount read 100x
    too big gives g far above the band). A stock-year without any event is REVIEW (NO_DIVIDEND_ROWS)."""
    out, gaps = [], {}
    for y, v in index_gap.items():
        gaps[str(y)] = (v["tri_end"] / v["tri_start"]) / (v["price_end"] / v["price_start"]) - 1
    for row in stock_years:
        G = gaps.get(str(row["year"]))
        g, total = 1.0, 0.0
        for e in row.get("events") or []:
            g *= 1 + float(e["amount_inr"]) / float(e["close_before_ex_inr"])
            total += float(e["amount_inr"])
        g -= 1
        if G is None:
            verdict = "NO_INDEX_GAP"
        elif not row.get("events"):
            verdict = "REVIEW (NO_DIVIDEND_ROWS)"
        else:
            verdict = "CONSISTENT" if G / band <= g <= G * band else "REVIEW"
        out.append({"symbol": row["symbol"], "year": row["year"], "events": len(row.get("events") or []),
                    "dividends_inr_per_share": round(total, 4), "stock_dividend_gap": round(g, 6),
                    "index_tri_minus_price_gap": None if G is None else round(G, 6),
                    "ratio": None if not G else round(g / G, 3), "verdict": verdict})
    return {"band": band, "rows": out, "all_consistent": all(r["verdict"] == "CONSISTENT" for r in out)}


STOPPED_TRADING_SESSIONS = 20     # P4-2 (D255): a held stock without a price for so many sessions running has stopped trading
DIVIDEND_SUSPECT_GAP = 0.25       # P4-6: dividends of one year above 25% of the price: named, an amount read wrong looks like this


def held_stock_years(trades: list, end: str) -> list[tuple[str, int]]:
    """(symbol, calendar year) of every year in which the run held the stock."""
    held, out = {}, set()
    for t in trades:
        if t["side"] == "buy":
            held.setdefault(t["symbol"], t["trade_date"])
        elif t["exit_reason"] not in ("trim", "scale_out_1r") and t["symbol"] in held:
            a = held.pop(t["symbol"])
            out |= {(t["symbol"], y) for y in range(int(a[:4]), int(t["trade_date"][:4]) + 1)}
    for s, a in held.items():
        out |= {(s, y) for y in range(int(a[:4]), int(end[:4]) + 1)}
    return sorted(out)


def dividend_band_block(data, bench: dict, trades: list, end: str) -> tuple[dict, list[str]]:
    """P4-6 (D82 #6 (b'), G064): dividend_gap_check on every report, for the stocks the verdict run held, year by year ->
    (report block, flags). The index gap is NIFTY 50 TRI against PRICE on the same dates; a stock whose prices start inside the
    year is measured from that day. Nothing is changed by it: rows outside the band are for a person to look at, largest first."""
    tri, price = (((bench.get(k) or {}).get("NIFTY 50") or {}).get("points") or {} for k in ("TRI", "PRICE"))
    days = [d for d in sorted(set(tri) & set(price)) if d <= end]
    basis = ("dividends of the calendar year against the price before each ex-date, beside the same year's gap between the NIFTY 50 "
             "TRI and the NIFTY 50 (D82 #6): one stock is not the index, so this names rows to look at, it proves no fault")
    if not days:
        return {"status": "MISSING", "basis": basis, "reason": "no NIFTY 50 TRI and PRICE file on the same dates"}, ["DIVIDEND_BAND_NOT_CHECKED"]

    def at(d):
        return days[max(0, bisect.bisect_right(days, d) - 1)]
    rows, gaps = [], {}
    for s, y in held_stock_years(trades, end):
        first = data.adj_dates[s][0]
        late = first > f"{y}-01-15"
        a, b = at(first if late else f"{y - 1}-12-31"), at(f"{y}-12-31")
        label = f"{y} from {first}" if late else str(y)
        gaps[label] = {"tri_start": tri[a], "tri_end": tri[b], "price_start": price[a], "price_end": price[b]}
        ev = []
        for ex, amt, _ in (data.dividends.get(s) or {}).get("events") or ():
            k = bisect.bisect_left(data.adj_dates[s], ex)
            if ex[:4] == str(y) and ex <= end and k:
                ev.append({"exDate": ex, "amount_inr": amt,
                           "close_before_ex_inr": data.adj_close[s][k - 1] / data.factor_on(s, ex)})
        rows.append({"symbol": s, "year": label, "events": ev})
    chk = dividend_gap_check(rows, gaps)
    review = sorted((r for r in chk["rows"] if r["verdict"] != "CONSISTENT"), key=lambda r: (-r["stock_dividend_gap"], r["symbol"], r["year"]))
    above = [r for r in review if (r["ratio"] or 0) > chk["band"]]
    suspect = [r for r in above if r["stock_dividend_gap"] > DIVIDEND_SUSPECT_GAP]
    flags = [f"DIVIDEND_YEARS_ABOVE_BAND:{len(above)}"] if above else []
    if len(review) > len(above):
        flags.append(f"DIVIDEND_YEARS_BELOW_BAND:{len(review) - len(above)}")
    flags += [f"DIVIDEND_AMOUNT_SUSPECT:{r['symbol']}:{r['year'][:4]}" for r in suspect]
    return {"status": "ok", "basis": basis, "band": chk["band"], "stock_years": len(rows), "above_band": len(above),
            "below_band_or_none": len(review) - len(above), "suspect_above_pct_of_price": 100 * DIVIDEND_SUSPECT_GAP,
            "review": review}, flags


# =====================================================================================  data
def official_industries(dirs=None) -> dict[str, tuple[str, str]]:
    """{symbol: (Industry, file)} from every committed niftyindices constituent CSV (the 'Industry' column is the
    same field the universe CSV calls 'sector'). Used only for past Nifty 500 members (W4), which are not in
    today's nifty500.csv; first file in sorted order wins."""
    out = {}
    for d in dirs if dirs is not None else PAST_MEMBER_INDUSTRY_DIRS:
        for p in sorted(Path(d).glob("*.csv")):
            try:
                with open(p, encoding="utf-8-sig", newline="") as fh:
                    for r in csv.DictReader(fh):
                        s, ind = (r.get("Symbol") or "").strip().upper(), (r.get("Industry") or "").strip()
                        if s and ind and s not in out:
                            out[s] = (ind, f"{Path(d).name}/{p.name}")
            except (OSError, UnicodeDecodeError, csv.Error):
                continue
    return out


class _RawBars:
    """The raw bars of one symbol as decision/prices.cash_adjustments reads them."""

    def __init__(self, bars):
        self.bars = bars

    def raw(self, _sym):
        return self.bars


class Data:
    """Everything the backtest reads from a market-data checkout, loaded once.

    W4 (9 Dec 2026): past Nifty 500 members (market-data past_members/raw + adj, W3.2) are loaded next to the live
    store when present, so a stock that left the index is in the universe on the dates it was a member
    (engine/index_history.py rebuild). Status OK and PARTIAL are used (PARTIAL is labelled); a past member without
    an adj file is skipped and listed. The trading calendar stays the live store's own (past members never add or
    remove a session). A past member gets its sector from a committed niftyindices list when one has it, else the
    single bucket UNCLASSIFIED_PAST_MEMBER (one sector under the same cap; flag PAST_MEMBER_SECTOR_UNCLASSIFIED)."""

    def __init__(self, store_dir: Path, universe_csv: Path = UNIVERSE_CSV, symbols: list[str] | None = None,
                 past_members: bool = True, industry_dirs=None):
        self.root = Path(store_dir)
        self.universe_csv = Path(universe_csv)              # DH-4: the bank sub-classes of the family 8 sector replay
        mf = self.root / "manifest.json"
        if not mf.exists():
            raise FileNotFoundError(f"no market-data store at {self.root} (manifest.json missing)")
        self.manifest_sha = _sha_file(mf)
        self.manifest = json.loads(mf.read_text(encoding="utf-8"))
        ent = self.manifest.get("symbols") or {}
        live = sorted(symbols if symbols is not None else ent)
        self.entry = {s: ent.get(s) or {} for s in live}
        self.sector = {}
        if Path(universe_csv).exists():
            with open(universe_csv, encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh):
                    self.sector[(r.get("symbol") or "").strip().upper()] = (r.get("sector") or "").strip() or None
        # ---- past members (W3.2 data, W4 use)
        self.past_member_status: dict[str, str] = {}          # symbol -> OK | PARTIAL
        self.past_members_skipped: list[dict] = []
        self.past_member_sector_source: dict[str, str] = {}
        self.past_manifest_sha = None
        paths = {s: (store.raw_path(self.root, s), store.adj_path(self.root, s)) for s in live}
        pm = self.root / PAST_MEMBERS_DIR
        self.past_members_found = bool(past_members and (pm / "raw").is_dir())
        if self.past_members_found:
            pmf = pm / "manifest.json"
            self.past_manifest_sha = _sha_file(pmf)
            pman = (json.loads(pmf.read_text(encoding="utf-8")).get("symbols") or {}) if pmf.exists() else {}
            inds = None
            for p in sorted((pm / "raw").glob("*.csv.gz")):
                s = store.unslug(p.name[: -len(".csv.gz")])
                if s in self.entry:
                    continue
                e = dict(pman.get(s) or {})
                ap = pm / "adj" / p.name
                why = None
                if e.get("status") not in ("OK", "PARTIAL"):
                    why = f"past_members manifest status {e.get('status')}"
                elif not ap.exists():
                    why = "no adj file (corporate actions unverified)"
                if why:
                    self.past_members_skipped.append({"symbol": s, "reason": why})
                    continue
                self.past_member_status[s] = e["status"]
                e["past_member_status"], e["status"] = e["status"], "ok"
                self.entry[s] = e
                paths[s] = (p, ap)
                if not self.sector.get(s):
                    if inds is None:
                        inds = official_industries(industry_dirs)
                    hit = inds.get(s)
                    self.sector[s] = hit[0] if hit else UNCLASSIFIED_PAST_MEMBER
                    self.past_member_sector_source[s] = hit[1] if hit else "none (no committed niftyindices list has it)"
        self.symbols = sorted(self.entry)
        self.live_symbols = live
        self.adj_dates, self.adj_close, self.adj_open = {}, {}, {}
        self.adj_high, self.adj_low = {}, {}
        self._atr: dict[str, list] = {}                       # RN-2: ATR(14) series per symbol (lazy)
        self._month_last: dict[str, dict[int, int]] = {}     # RN-2: month index -> last bar index (lazy)
        self.adj_by_date: dict[str, dict[str, tuple]] = {}
        self.raw_dates, self.raw_tv_prefix, self.raw_first, self.raw_open = {}, {}, {}, {}
        self.vwap: dict[str, dict[str, tuple]] = {}           # symbol -> {date: (raw VWAP, adjusted VWAP)}
        self.adj_factor: dict[str, dict[str, float]] = {}    # symbol -> {date: adj_factor of the adjusted bar}
        self.dividends: dict[str, dict] = {}                  # symbol -> dividend_events() (batch 6C, 6.5)
        self._raw_pc: dict[str, list] = {}                     # batch B2: raw date/close/prev_close (gap rule)
        # audit #4 B3: symbol -> dividend / rights ex-dates as the live stop rule reads them (decision/prices.cash_adjustments, G158):
        # {"read": [{ex_date, kind, share, factor}], "unread": [{ex_date, ...}]}
        self.cash_events: dict[str, dict] = {}
        self._gapc: dict = {}                                  # symbol -> decision.prices.GapCounter (lazy)
        self.surveillance: dict[str, set] = {}                # symbol -> dates of BE/BZ bars (BT-07, 6A.7)
        for s in self.symbols:
            rp, ap = paths[s]
            adj = [b for b in store.read_bars(ap) if b.get("close")]
            self.adj_dates[s] = [b["date"] for b in adj]
            self.adj_close[s] = [float(b["close"]) for b in adj]
            self.adj_open[s] = [b.get("open") for b in adj]
            # RN-2: high / low of the adjusted bars (ATR, swing low, 52-week-high nearness; close when absent)
            self.adj_high[s] = [float(b["high"]) if isinstance(b.get("high"), (int, float)) else float(b["close"])
                                for b in adj]
            self.adj_low[s] = [float(b["low"]) if isinstance(b.get("low"), (int, float)) else float(b["close"])
                               for b in adj]
            self.adj_by_date[s] = {b["date"]: (b.get("open"), float(b["close"])) for b in adj}
            raw = store.read_bars(rp)
            self.raw_dates[s] = [b["date"] for b in raw]
            self._raw_pc[s] = [{"date": b["date"], "close": b.get("close"), "prev_close": b.get("prev_close")}
                               for b in raw]
            # BT-07 (batch B2): the live 6A.7 rule - a bar in series BE / BZ (surveillance) on the check day = no buy
            self.surveillance[s] = {b["date"] for b in raw
                                    if str(b.get("series") or "").strip().upper() in SURVEILLANCE_SERIES}
            self.raw_first[s] = raw[0]["date"] if raw else None
            self.raw_open[s] = {b["date"]: b.get("open") for b in raw}
            fac = {b["date"]: (b.get("adj_factor") if isinstance(b.get("adj_factor"), (int, float)) else 1.0)
                   for b in adj}
            vw = {}
            for b in raw:
                w = vwap_of(b)
                if w is not None and b["date"] in fac:
                    vw[b["date"]] = (w, w * float(fac[b["date"]]))
            self.vwap[s] = vw
            self.adj_factor[s] = fac
            self.dividends[s] = dividend_events(self.entry[s])
            self.cash_events[s] = live_prices.cash_adjustments(_RawBars(raw), s, self.entry[s])
            pre, tot = [0.0], 0.0
            for b in raw:
                tv = b.get("traded_value")
                if tv is None:
                    tv = b["close"] * b["volume"] if b.get("close") is not None and b.get("volume") is not None else 0.0
                tot += tv
                pre.append(tot)
            self.raw_tv_prefix[s] = pre
        self.known_gaps = {s: {d for k in GAP_KEYS for d in (self.entry[s].get(k) or [])} for s in self.symbols}
        self.calendar = store.trading_calendar(self.root, live)
        self.cal_pos = {d: i for i, d in enumerate(self.calendar)}
        idx = [b for b in store.read_bars(store.index_path(self.root, "Nifty 50")) if b.get("close")]
        self.nifty50_store = [(b["date"], float(b["close"])) for b in idx]
        # derived per-symbol series for O(1) features
        self._ema, self._s1, self._s2 = {}, {}, {}
        for s in self.symbols:
            c = self.adj_close[s]
            self._ema[s] = ema(c, 200) if len(c) >= 200 else [None] * len(c)
            s1, s2 = [0.0], [0.0]
            for a, b in zip(c, c[1:]):
                r = math.log(b / a)
                s1.append(s1[-1] + r)
                s2.append(s2[-1] + r * r)
            self._s1[s], self._s2[s] = s1, s2

    # ---------- features (scoring.price_features, O(1) per call) ----------
    def features(self, s: str, day: str) -> tuple[dict | None, str | None]:
        k = bisect.bisect_right(self.adj_dates[s], day)
        need = 253
        if k < need:
            return None, "price_history_sessions"
        c, e = self.adj_close[s], k - 1

        def var(w):
            a = self._s1[s][e] - self._s1[s][e - w]
            q = self._s2[s][e] - self._s2[s][e - w]
            m = a / w
            return max(q / w - m * m, 0.0)

        v6, v12 = var(126), var(252)
        if v6 <= 0 or v12 <= 0:
            return None, "price_history_zero_volatility"
        vol6, vol12 = math.sqrt(v6) * math.sqrt(252), math.sqrt(v12) * math.sqrt(252)
        m6 = (c[e] / c[e - 126] - 1.0) / vol6
        m12 = (c[e] / c[e - 252] - 1.0) / vol12
        em = self._ema[s][e]
        return {"close": c[e], "ema200": em, "above_ema200": c[e] >= em, "mom_6m": m6, "mom_12m": m12,
                "vol_12m": vol12}, None

    # ---------- RN-2 research inputs (no look-ahead: bars dated on or before `day` only) ----------
    def atr(self, s: str, day: str, n: int = 14) -> float | None:
        """Wilder ATR(n) (engine/algo/indicators.atr) of the adjusted bars at the last bar on or before `day`."""
        if s not in self._atr:
            from algo import indicators as I
            self._atr[s] = I.atr(self.adj_high[s], self.adj_low[s], self.adj_close[s], n)
        k = bisect.bisect_right(self.adj_dates[s], day)
        return self._atr[s][k - 1] if k else None

    def lows_upto(self, s: str, day: str) -> list[float]:
        return self.adj_low[s][:bisect.bisect_right(self.adj_dates[s], day)]

    def near_high(self, s: str, day: str, sessions: int = 252) -> float | None:
        """close / highest high of the last `sessions` bars up to `day` (1.0 = at the high; nse_momentum rule)."""
        k = bisect.bisect_right(self.adj_dates[s], day)
        if k < sessions:
            return None
        hi = max(self.adj_high[s][k - sessions:k])
        return self.adj_close[s][k - 1] / hi if hi > 0 else None

    def monthly_closes(self, s: str, day: str) -> list[float]:
        from research import trend_filter
        return trend_filter.monthly_closes(self.adj_dates[s], self.adj_close[s], day)

    def nse_inputs(self, s: str, day: str, year: int, month: int, sessions: int = 252):
        """research/nse_momentum.momentum_inputs on the closes up to `day` (same rule, O(1) with prefix sums):
        12m / 6m returns to the last close of month M-1 from M-13 / M-7, sigma = annualised SAMPLE standard deviation
        of the 252 log returns ending at the M-1 month-end. -> (dict, None) or (None, reason)."""
        if s not in self._month_last:
            ml = {}
            for i, d in enumerate(self.adj_dates[s]):
                ml[int(d[:4]) * 12 + int(d[5:7]) - 1] = i
            self._month_last[s] = ml
        k = bisect.bisect_right(self.adj_dates[s], day)
        if not k:
            return None, "MISSING_MONTH_END"
        m = year * 12 + (month - 1)
        cur = int(day[:4]) * 12 + int(day[5:7]) - 1
        ml = self._month_last[s]

        def last_idx(mi):
            if mi > cur:
                return None
            if mi == cur:
                i = k - 1
                d = self.adj_dates[s][i]
                return i if int(d[:4]) * 12 + int(d[5:7]) - 1 == mi else None
            return ml.get(mi)

        i1, i7, i13 = last_idx(m - 1), last_idx(m - 7), last_idx(m - 13)
        if i1 is None or i7 is None or i13 is None:
            return None, "MISSING_MONTH_END"
        c = self.adj_close[s]
        p1, p7, p13 = c[i1], c[i7], c[i13]
        if p7 <= 0 or p13 <= 0 or p1 <= 0:
            return None, "NON_POSITIVE_PRICE"
        if i1 + 1 < sessions + 1:
            return None, "SHORT_HISTORY"
        w = sessions
        a = self._s1[s][i1] - self._s1[s][i1 - w]
        q = self._s2[s][i1] - self._s2[s][i1 - w]
        var = (q - a * a / w) / (w - 1)
        if var <= 0:
            return None, "ZERO_VOLATILITY"
        return {"r12": p1 / p13 - 1.0, "r6": p1 / p7 - 1.0, "sigma": math.sqrt(var) * math.sqrt(252),
                "asof": self.adj_dates[s][i1]}, None

    def unread_cash(self, s: str, since: str, day: str, n: int) -> bool:
        """rules.decide (G158): a payout after `since` whose amount NSE's text does not give, inside the stock's last n bars."""
        k = bisect.bisect_right(self.adj_dates[s], day)
        lo = self.adj_dates[s][max(0, k - n)] if k else day
        return any(since < c["ex_date"] <= day and c["ex_date"] >= lo for c in self.cash_events[s]["unread"])

    def closes_upto(self, s: str, day: str) -> list[float]:
        return self.adj_close[s][:bisect.bisect_right(self.adj_dates[s], day)]

    def last_bar_date(self, s: str, day: str) -> str | None:
        k = bisect.bisect_right(self.adj_dates[s], day)
        return self.adj_dates[s][k - 1] if k else None

    def factor_on(self, s: str, day: str) -> float:
        """adj_factor (adjusted price / raw price) of the share basis on `day`: the day's bar, else the first bar
        after it (the post-ex basis), else the last bar before it, else 1.0. Raw shares = adjusted shares x factor
        (rule shared with the paper-ledger replay: universe/dividends.factor_on, G041)."""
        return dividends.factor_on(self.adj_factor.get(s) or {}, self.adj_dates.get(s) or [], day)

    def gaps_in_lookback(self, s: str, day: str, n: int = 253) -> int:
        """S4 gap count on `day` (batch B2): sessions without a bar in the last n sessions, minus the sessions proven
        NOT_TRADED (6C-S1) by a bar dated on or before `day` (decision/prices.GapCounter; no look-ahead)."""
        if not self.adj_dates[s]:
            i = bisect.bisect_right(self.calendar, day)
            return i - max(0, i - n)
        g = self._gapc.get(s)
        if g is None:
            g = self._gapc[s] = GapCounter(self.calendar, self.adj_by_date[s], self._raw_pc.pop(s, []),
                                           self.adj_dates[s][0])
        return g.count(day, n)

    def demerger_in_window(self, s: str, day: str, n: int = 253) -> bool:
        i = bisect.bisect_right(self.calendar, day) - 1
        if i < 0:
            return False
        lo = self.calendar[max(0, i - n + 1)]
        for f in self.entry[s].get("flags") or []:
            if f.startswith("DEMERGER_UNADJUSTED ") and len(f.split()) > 1 and lo <= f.split()[1] <= day:
                return True
        return False

    # ---------- liquidity screen (engine/universe/liquidity.screen on data up to `day`) ----------
    def liquidity(self, members: list[str], day: str, months: int = 6, drop_fraction: float = 0.10) -> dict:
        start = months_back(dt.date.fromisoformat(day), months).isoformat()
        lo = bisect.bisect_right(self.calendar, start)
        hi = bisect.bisect_right(self.calendar, day)
        window = self.calendar[lo:hi]
        figures, out = {}, {}
        for s in members:
            if s not in self.raw_dates:
                out[s] = {"status": "LIQUIDITY_DATA_MISSING", "rank": None}
                continue
            dates = self.raw_dates[s]
            a, b = bisect.bisect_right(dates, start), bisect.bisect_right(dates, day)
            if b <= a:
                out[s] = {"status": "LIQUIDITY_DATA_MISSING", "rank": None}
                continue
            first = self.raw_first[s]
            have = set(dates[a:b])
            gaps = self.known_gaps.get(s) or set()
            span = [d for d in window if d >= first and not (d in gaps and d not in have)]
            if not span:
                out[s] = {"status": "LIQUIDITY_DATA_MISSING", "rank": None}
                continue
            pre = self.raw_tv_prefix[s]
            figures[s] = round((pre[b] - pre[a]) / len(span), 2)
        ranked = sorted(figures, key=lambda x: (-figures[x], x))
        n_drop = math.ceil(drop_fraction * len(ranked)) if ranked else 0
        for i, s in enumerate(ranked, start=1):
            out[s] = {"status": "DROP_BOTTOM_10PCT" if i > len(ranked) - n_drop else "KEEP", "rank": i,
                      "avg": figures[s]}
        return out


# =====================================================================================  quality + ranking
QUALITY_SCORE_MODES = ("share", "any", "count")


def pit_quality_scores(symbols, sets: dict, available: set, mode: str = "share") -> dict[str, float | None]:
    """quality_lists.score() rule on given list sets; a quality list not yet launched is not applicable.
    sets: {key: set} for the 4 quality lists and 3 parents. No applicable list -> None (INSUFFICIENT_DATA).
    mode (G036, comparison for Jay's #3 / D82 #3; the live rule stays "share" until RN-1 adopts another):
      share - (a) member lists / applicable lists, 0..1 (live today: 1 of 3 overlapping lists = 0.333)
      any   - (b) 1.0 when the stock is in ANY applicable quality list, else 0.0
      count - (c) the number of quality lists the stock is in (0..4)"""
    if mode not in QUALITY_SCORE_MODES:
        raise ValueError(f"unknown quality score mode {mode!r}")
    out = {}
    for s in symbols:
        app = []
        for k in QUALITY_KEYS:
            if k not in available:
                continue
            parent = PARENT_OF[k]
            if parent is None or s in (sets.get(parent) or ()) or s in sets[k]:
                app.append(k)
        mem = [k for k in app if s in sets[k]]
        if not app:
            out[s] = None
        elif mode == "any":
            out[s] = 1.0 if mem else 0.0
        elif mode == "count":
            out[s] = len(mem)
        else:
            out[s] = round(len(mem) / len(app), 6)
    return out


def rank_eligible(feats: dict, qscore: dict, weights: dict, method: str, qtransform: str = "percentile") -> list:
    """Ordered symbols from precomputed features with THE live formula (G045, MB-2): scoring.composite_order, the
    one function scoring.rank_universe also calls - so the backtest can never keep its own copy of the maths.
    No historical news exists, so no stock is adverse (the news component is the same constant for every stock).
    qtransform 'nonmember_neutral' (member-ceiling study only): see scoring.composite_order."""
    if not feats:
        return []
    return scoring.composite_order(feats, qscore, weights, method, qtransform=qtransform)[0]


# =====================================================================================  benchmarks
def _read_csv_rows(p: Path) -> list[dict]:
    with open(p, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _date_any(v: str) -> str:
    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d %b %Y", "%d-%m-%Y", "%d/%m/%Y", "%d-%B-%Y", "%d %B %Y"):
        try:
            return dt.datetime.strptime(v.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"unrecognised date {v!r}")


def load_benchmarks(folder: Path | None) -> dict:
    """engine/config/benchmarks/manifest.json:
      {"files": [{"file": "x.csv", "index": "NIFTY 50", "kind": "TRI"|"PRICE", "sha256": "...",
                  "attested_source_url": "https://www.niftyindices.com/reports/historical-data",
                  "reviewed_by": "Jay", "downloaded_on": "YYYY-MM-DD"}, ...]}
    Several files per index (one per date range) are merged; overlapping dates must agree within 0.01%.
    -> {"TRI": {index: {"points": {date: level}, "files": [...]}}, "PRICE": {...}, "problems": [...]}"""
    out = {"TRI": {}, "PRICE": {}, "problems": [], "manifest_sha256": None, "folder": str(folder) if folder else None}
    if not folder or not (Path(folder) / "manifest.json").exists():
        out["problems"].append("no benchmark manifest")
        return out
    mp = Path(folder) / "manifest.json"
    out["manifest_sha256"] = _sha_file(mp)
    man = json.loads(mp.read_text(encoding="utf-8"))
    if isinstance(man.get("files"), dict):
        return _load_w3b_benchmarks(Path(folder), man, out)
    for f in man.get("files") or []:
        p = Path(folder) / f["file"]
        try:
            if not p.exists():
                raise ValueError("file missing")
            if _sha_file(p) != f.get("sha256"):
                raise ValueError("sha256 differs from the manifest")
            if f.get("attested_source_url") != NIFTY_HIST_URL or not f.get("reviewed_by"):
                raise ValueError("attested_source_url must be the niftyindices historical-data page, reviewed_by set")
            kind = f.get("kind")
            if kind not in ("TRI", "PRICE"):
                raise ValueError("kind must be TRI or PRICE")
            rows = _read_csv_rows(p)
            if not rows:
                raise ValueError("empty file")
            cols = {c.strip().casefold(): c for c in rows[0]}
            dc = next((cols[c] for c in ("date", "trade date", "index date") if c in cols), None)
            names = (("total returns index", "total return index", "tri") if kind == "TRI"
                     else ("close", "closing index value"))
            vc = next((cols[c] for c in names if c in cols), None)
            nc = next((cols[c] for c in ("index name", "indexname") if c in cols), None)
            if not dc or not vc:
                raise ValueError(f"columns not found ({list(rows[0])})")
            pts = {}
            for r in rows:
                if not any((v or "").strip() for v in r.values()):
                    continue
                if nc and (r.get(nc) or "").strip() and r[nc].strip().upper() != f["index"].upper() \
                        and r[nc].strip().upper() != (f["index"] + " TRI").upper():
                    raise ValueError(f"index name {r[nc]!r} is not {f['index']!r}")
                v = float(str(r[vc]).replace(",", "").strip())
                if not math.isfinite(v) or v <= 0:
                    raise ValueError("non-positive level")
                pts[_date_any(r[dc])] = v
            book = out[kind].setdefault(f["index"].upper(), {"points": {}, "files": []})
            for d, v in pts.items():
                if d in book["points"] and abs(book["points"][d] / v - 1) > 1e-4:
                    raise ValueError(f"overlapping date {d} disagrees with another file")
                book["points"][d] = v
            book["files"].append({"file": f["file"], "sha256": f["sha256"], "reviewed_by": f["reviewed_by"],
                                  "downloaded_on": f.get("downloaded_on")})
        except (ValueError, KeyError, OSError) as e:
            out["problems"].append(f"{f.get('file')}: {e}")
    return out


def _load_w3b_benchmarks(folder: Path, man: dict, out: dict) -> dict:
    """W3b manifest ({"files": {name: {index_name, kind, sha256, source_url, ...}}}, written by the GitHub job
    benchmarks-probe from niftyindices.com). Parsing and the sha256 refusal are the W5 loader's
    (algo.data.load_benchmark_dir, reused); on top, a file whose source_url is not on niftyindices.com is refused,
    and each kept file is listed with its sha256, source URL and retrieval time for the report. The 7 special
    weekend sessions niftyindices publishes (and the NSE MCP store has no bars for) are kept as index-only dates:
    benchmark curves and trades use store sessions only, the regime EMA uses the index's own sessions."""
    from algo.data import load_benchmark_dir      # lazy: algo.data imports this module for the old format
    res = load_benchmark_dir(folder)
    out["problems"] = list(res.get("problems") or [])
    out["weekend_sessions"] = list(res.get("weekend_sessions") or [])
    out["source"] = man.get("page") or man.get("source")
    out["retrieved_at_ist"] = man.get("retrieved_at_ist")
    out["validation_ok"] = (man.get("validation") or {}).get("ok")
    files = man.get("files") or {}
    for kind in ("TRI", "PRICE"):
        for idx, book in (res.get(kind) or {}).items():
            parts = book.get("files") or [{"file": book.get("file"), "sha256": book.get("sha256")}]
            metas = [(p_, files.get(p_["file"]) or {}) for p_ in parts]
            off = [p_["file"] for p_, meta in metas if not str(meta.get("source_url") or "").startswith(NIFTYINDICES_HOST)]
            if off:
                out["problems"] += [f"{f_}: source_url is not on niftyindices.com" for f_ in off]
                continue
            # G051 reading (MB-2): several files per index (5-year + long history) arrive merged; each is listed
            out[kind][idx] = {"points": book["points"], "files": [{
                "file": p_["file"], "sha256": p_["sha256"], "source_url": meta.get("source_url"),
                "retrieved_at_ist": meta.get("retrieved_at_ist"), "first_date": meta.get("first_date"),
                "last_date": meta.get("last_date"), "rows": meta.get("rows"), "kind": meta.get("kind")}
                for p_, meta in metas]}
    return out


# =====================================================================================  metrics
def rf_scalar(curve: list, rf) -> float:
    """The risk-free rate used in Sharpe for one curve: a number as given, or, for a point-in-time rate
    (callable date -> annual decimal or None), the average over the curve's steps of the rate in force on
    the step's start date (None = not sourced = 0). Contract 1.1 keeps Sharpe =
    (mean daily return x 252 - risk_free_rate) / volatility with this one number."""
    if not callable(rf):
        return float(rf)
    steps = [rf(a) or 0.0 for (a, _), _b in zip(curve, curve[1:])]
    return round(statistics.fmean(steps), 8) if steps else 0.0


def curve_metrics(curve: list, rf) -> dict:
    """Contract definitions: CAGR by 365.25 days, max drawdown (negative), population stdev x sqrt(252); Sortino on
    the same daily basis (G057).
    rf: annual risk-free rate, or a point-in-time callable (see rf_scalar)."""
    rf = rf_scalar(curve, rf)
    pts = [(dt.date.fromisoformat(a), float(b)) for a, b in curve]
    if len(pts) < 3 or any(v <= 0 for _, v in pts):
        return {"cagr": None, "max_drawdown": None, "volatility": None, "sharpe": None, "sortino": None}
    days = (pts[-1][0] - pts[0][0]).days
    cagr = (pts[-1][1] / pts[0][1]) ** (365.25 / days) - 1
    peak, mdd = pts[0][1], 0.0
    for _, v in pts:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    rets = [b[1] / a[1] - 1 for a, b in zip(pts, pts[1:])]
    vol = statistics.pstdev(rets) * math.sqrt(252)
    sharpe = (statistics.fmean(rets) * 252 - rf) / vol if vol else None
    # G057 (MB-2): Sortino on the Sharpe's own daily basis - downside deviation = sqrt(mean over ALL days of
    # min(r, 0)^2) x sqrt(252), target 0 per day, the same in-force risk-free number; null when no day is negative
    dd = math.sqrt(sum(min(r, 0.0) ** 2 for r in rets) / len(rets)) * math.sqrt(252)
    sortino = (statistics.fmean(rets) * 252 - rf) / dd if dd else None
    return {"cagr": _r(cagr, 8), "max_drawdown": _r(mdd, 8), "volatility": _r(vol, 8),
            "sharpe": _r(sharpe, 6), "sortino": _r(sortino, 6)}


def sub_curve(curve, start, end=None):
    return [p for p in curve if p[0] >= start and (end is None or p[0] <= end)]


def rolling_excess_share(curve, bench: dict, n=252):
    vals = [(d, v) for d, v in curve if d in bench]
    if len(vals) <= n:
        return None, 0
    wins = []
    for i in range(n, len(vals)):
        d0, v0 = vals[i - n]
        d1, v1 = vals[i]
        wins.append((v1 / v0 - 1) - (bench[d1] / bench[d0] - 1) > 0)
    return round(sum(wins) / len(wins), 6), len(wins)


# =====================================================================================  simulation
class Settings(dict):
    """positions, hold_rank, stop_entry, stop_high, rank_check, refill, regime, tax, slippage, sector_cap,
    trim_above, s4 (price-gap gate), variant, method, qmode, qtransform, execution (next_open | t1_vwap, W4),
    past_members (True = past Nifty 500 members' prices used, W4; False = Step 4 survivorship comparison)"""


def default_settings(model: dict) -> Settings:
    sr = model["sell_rules"]
    return Settings(positions=int(sr["positions"]), hold_rank=int(sr["hold_rank"]),
                    stop_entry=sr["stop_loss_from_entry_pct"] / 100, stop_high=sr["stop_loss_from_high_pct"] / 100,
                    rank_check="weekly", refill="weekly", regime="nifty50_ema200", slippage=1.0,
                    sector_cap=sr["sector_cap_pct"] / 100, trim_above=sr["trim_above_weight_pct"] / 100,
                    delay_days=int(sr["ltcg_delay_days"]), s4=True, variant="default_50q_50m",
                    method=model.get("rank_method", "percentile"), qmode="pit", qtransform="percentile",
                    min_universe=int(model.get("min_universe_for_buy", 100)), execution="next_open",
                    past_members=True,
                    # RN-2 research settings (D44 families, S4 / S6 / S11 / S14); these defaults ARE the model
                    score="model", buy_top=None, stop_mode="fixed", atr_mult=3.0, trend="off", near_pct=0.10,
                    trim_to=sr["trim_to_weight_pct"] / 100, trim_check_only=False, winner="today",
                    # DH-4 (S16 part 5, G166): family 8 sector-against buys - "ignore" (full size) IS the model
                    sector_against="ignore",
                    # MB-1 (G174): model.json min_order_value_inr, the same rule as the live rules
                    min_order_inr=min_order_inr(model))


# =====================================================================================  RN-2: research families
# Fixed settings registered 16 Dec 2026 before any run on the real store (D44 "every trial counted"; D85: registered
# before the run, never tuned after). Research only: no family changes the live model or the paper ledger.
# Settings not listed keep the model's values (weights, 20 positions, 5% each, 25% sector cap, weekly check, regime,
# trim above 10% back to 10% since D125).
FAMILIES = {
    "f1_nse_exact": {
        "family": 1, "settings": {"score": "nse_exact"}, "variant_id": "V1_NSE_EXACT_MOMENTUM",
        "label": "family 1: NSE's exact momentum score as the momentum half",
        "rule": "momentum half = percentile of NSE's Normalised Momentum Score (research/nse_momentum.py: 12m / 6m "
                "returns to the last completed month-end, 1-year log-return sigma, Z 50/50); quality half unchanged"},
    "f2_monthly_15_45": {
        "family": 2, "settings": {"rank_check": "monthly", "buy_top": 15, "hold_rank": 45},
        "variant_id": "V2_MONTHLY_15_45", "label": "family 2: monthly check, buy top 15, sell worse than 45",
        "rule": "rank check on the last store session of each month; buys from the top 15; rank exit worse than 45"},
    "f2_quarterly_15_45": {
        "family": 2, "settings": {"rank_check": "quarterly", "buy_top": 15, "hold_rank": 45},
        "label": "family 2: quarterly check (Mar / Jun / Sep / Dec), 15 / 45",
        "rule": "rank check on the last session of March, June, September, December; 15 / 45 buffer"},
    "f2_half_yearly_15_45": {
        "family": 2, "settings": {"rank_check": "half_yearly", "buy_top": 15, "hold_rank": 45},
        "label": "family 2: half-yearly check (Jun / Dec, NSE momentum months), 15 / 45",
        "rule": "rank check on the last session of June and December; 15 / 45 buffer"},
    "f3_no_stop": {
        "family": 3, "settings": {"stop_mode": "none"}, "variant_id": "V3_NO_FIXED_STOP",
        "label": "family 3: no fixed stop-loss", "rule": "no D22b stop; rank exits and trims unchanged"},
    "f3_atr_trailing_3x": {
        "family": 3, "settings": {"stop_mode": "atr_trailing", "atr_mult": 3.0},
        "label": "family 3: ATR trailing stop (highest close - 3 x ATR14)",
        "rule": "stop = highest close since entry - 3 x ATR(14) (the trailing rule of engine/config/algo.json "
                "trend strategies, mult 3.0), at the close, sold at the next open; no 18% / 20% stop"},
    "f3_catastrophe_25_30": {
        "family": 3, "settings": {"stop_entry": 0.25, "stop_high": 0.30},
        "label": "family 3: catastrophe stop 25% from entry / 30% from the high",
        "rule": "the D22b mechanics with 25% / 30% in place of 18% / 20%"},
    "f3_swing_atr": {
        "family": 3, "settings": {"stop_mode": "swing_atr"},
        "label": "family 3: swing-low stop (S6): lowest low of 10 sessions - 1 x ATR14",
        "rule": "G149 / S6: stop = lowest low of the last 10 sessions before the buy signal minus 1 x ATR(14), never "
                "closer than 1 x ATR below the entry; fixed from the fill; no 18% / 20% stop"},
    "f4_quality_gate_continuous": {
        "family": 4, "settings": {"score": "gate_continuous"}, "variant_id": "V4_QUALITY_GATE_CONTINUOUS",
        "label": "family 4: quality-list gate + continuous score",
        "rule": "only members of at least one applicable NSE quality list are ranked, by the mean of three "
                "percentiles: momentum (the model's), low volatility, 52-week-high nearness (close / 252-session "
                "high); a held non-member is sold at the next check"},
    "f5_alpha_lowvol": {
        "family": 5, "settings": {"score": "alpha_lowvol"}, "variant_id": "V5_ALPHA_LOWVOL_PRICE_ONLY",
        "label": "family 5: Alpha + Low-Volatility price-only score",
        "rule": "NSE Nifty Alpha Low-Volatility 30 method (whitepaper 2020, read 16 Dec 2026): Jensen's alpha over "
                "1 year of daily returns vs the NIFTY 50 and the inverse of the 1-year daily log-return volatility, "
                "Z-scored, 50 / 50; on the model's universe (not NSE's 150 stocks); rf = the 91-day T-bill yield in "
                "costs_tax.json / 365 in place of 3-month MIBOR (not sourced); no quality half"},
    "f6_skip_downtrend": {
        "family": 6, "settings": {"trend": "skip_downtrend"},
        "label": "family 6 (S4): no new BUY in a long downtrend (monthly close below a falling 10-month average)",
        "rule": "research/trend_filter.trend_state on monthly closes; LONG_DOWNTREND -> no new BUY"},
    "f6_prefer_near_high_10": {
        "family": 6, "settings": {"trend": "prefer_near_high", "near_pct": 0.10},
        "label": "family 6 (S4): skip long downtrends + prefer stocks within 10% of their 5-year monthly high",
        "rule": "as f6_skip_downtrend; among the top-N candidates NEAR_HIGH ones are bought first (5-year high, store "
                "limit, not all-time)"},
    # "f7_trim_to_10" retired 17 Dec 2026 (TR-1, D125): Jay chose 'trim back to 10%', so it is now the base rule
    # (default_settings trim_to = model.json trim_to_weight_pct) and the variant would repeat the base run.
    "f7_half_at_1r": {
        "family": 7, "settings": {"winner": "half_at_1r"},
        "label": "family 7 (S14) setting (4): sell half at 1R (18% of entry), trail the rest up-only",
        "rule": "G165 model setting, paper only (the core rule 'no fixed take-profit' is unchanged until Jay "
                "decides): close >= entry x 1.18 -> sell 50% at the next open; then stop = max(previous stop, entry, "
                "highest close - 2 x ATR14), never lowered, in place of 18% / 20%"},
    # DH-4 (S16 part 5, G166; registered 17 Dec 2026 before any real-store run, D85): family 8 - a buy whose sector view
    # (decision/sector_trend: the mapped NSE sectoral index or PROXY, the same map and bank sub-map as the live tag) is
    # FALLING on the signal day, read only from bars up to that day. 'ignore' = full size = the model (no entry here).
    "f8_sector_half": {
        "family": 8, "settings": {"sector_against": "half"},
        "label": "family 8 (S16): sector-against buys at half size",
        "rule": "a BUY whose sector index (or PROXY) closed below a falling 50-session average on the signal day is "
                "bought at half the usual position value (5% -> 2.5% of the book); every other buy unchanged"},
    "f8_sector_skip": {
        "family": 8, "settings": {"sector_against": "skip"},
        "label": "family 8 (S16): sector-against buys skipped",
        "rule": "a BUY whose sector index (or PROXY) closed below a falling 50-session average on the signal day is "
                "not bought; the next candidate in rank order takes the slot (as the family 6 trend filter does)"},
    "s610f_cap_5pct": {
        "family": "6.10f", "settings": {"trim_above": 0.05, "trim_to": 0.05, "trim_check_only": True},
        "label": "setting 6.10f: 5% single-stock cap at each rank check",
        "rule": "at each rank check a holding above 5% of the book is trimmed back to 5%"},
}
RANK_CHECK_MONTHS = {"monthly": None, "quarterly": ("03", "06", "09", "12"), "half_yearly": ("06", "12")}
SECTOR_AGAINST_MODES = ("ignore", "half", "skip")          # DH-4 family 8 (S16 part 5); "ignore" = the model


def nse_rebalance_month(cal: list, day: str) -> tuple[int, int]:
    """(year, month) of NSE's rebalance month M for a check on `day`: M - 1 = the latest COMPLETED month - the
    day's own month when `day` is the last store session of its month, else the month before."""
    i = bisect.bisect_right(cal, day) - 1
    month_end = i >= 0 and i + 1 < len(cal) and cal[i + 1][:7] != day[:7]
    y, m = int(day[:4]), int(day[5:7])
    if month_end:
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return y, m


def _pz(values: dict) -> dict:
    """Population Z-scores (nse_momentum._z rule); zero spread -> 0."""
    if not values:
        return {}
    mu = statistics.fmean(values.values())
    sd = statistics.pstdev(values.values())
    return {k: ((v - mu) / sd if sd > 0 else 0.0) for k, v in values.items()}


def nse_exact_order(nse_score: dict, quality: dict) -> list:
    """Family 1: composite = 0.5 x quality percentile + 0.5 x percentile of NSE's normalised momentum score; ties by
    the momentum percentile, then symbol (the model's tie rule)."""
    syms = sorted(nse_score)
    qp = scoring.percentile_ranks({s: quality[s] for s in syms})
    mp = scoring.percentile_ranks({s: nse_score[s] for s in syms})
    comp = {s: 0.5 * qp[s] + 0.5 * mp[s] for s in syms}
    return sorted(syms, key=lambda s: (-round(comp[s], 12), -mp[s], s))


def gate_continuous_order(feats: dict, quality: dict, near: dict) -> tuple[list, dict]:
    """Family 4: members of at least one applicable quality list (score > 0) with a nearness value, ranked by the
    mean of the momentum percentile (scoring.composite_order, the model's momentum term), the low-volatility
    percentile and the 52-week-high nearness percentile. -> (order, {symbol: score})."""
    elig = {s: f for s, f in feats.items() if (quality.get(s) or 0) > 0 and near.get(s) is not None}
    if not elig:
        return [], {}
    _, comp = scoring.composite_order(elig, {s: 1.0 for s in elig}, {"momentum": 1.0}, "percentile")
    mp = {s: comp[s]["momentum_pct"] for s in elig}
    lv = scoring.percentile_ranks({s: -elig[s]["vol_12m"] for s in elig})
    nh = scoring.percentile_ranks({s: near[s] for s in elig})
    sc = {s: (mp[s] + lv[s] + nh[s]) / 3.0 for s in elig}
    return sorted(elig, key=lambda s: (-round(sc[s], 12), -mp[s], s)), sc


def jensen_alpha(rs: list, rm: list, rf_daily: float) -> tuple[float | None, float | None]:
    """Jensen's alpha (NSE Alpha Low-Vol 30 whitepaper): alpha = mean(rs) - [rf + beta x (mean(rm) - rf)],
    beta = cov(rs, rm) / var(rm) (population). -> (alpha, beta); (None, None) when var(rm) = 0 or < 2 points."""
    n = len(rs)
    if n < 2 or n != len(rm):
        return None, None
    ms, mm = statistics.fmean(rs), statistics.fmean(rm)
    var = sum((x - mm) ** 2 for x in rm) / n
    if var <= 0:
        return None, None
    beta = sum((a - ms) * (b - mm) for a, b in zip(rs, rm)) / n / var
    return ms - (rf_daily + beta * (mm - rf_daily)), beta


def alpha_lowvol_order(alpha: dict, vol: dict) -> tuple[list, dict]:
    """Family 5: score = 0.5 x Z(alpha) + 0.5 x Z(1 / volatility) (population Z); ties by symbol."""
    syms = sorted(s for s in alpha if alpha[s] is not None and vol.get(s))
    za = _pz({s: alpha[s] for s in syms})
    zv = _pz({s: 1.0 / vol[s] for s in syms})
    sc = {s: 0.5 * za[s] + 0.5 * zv[s] for s in syms}
    return sorted(syms, key=lambda s: (-round(sc[s], 12), s)), sc


def swing_atr_stop(lows: list, atr_value, entry: float, lookback: int = 10) -> float | None:
    """G149 / S6: lowest low of the last `lookback` sessions minus 1 x ATR(14), and never closer than 1 x ATR below
    the entry. None (no stop guessed) with fewer lows or no ATR."""
    if atr_value is None or len(lows) < lookback or not entry:
        return None
    return round(min(min(lows[-lookback:]) - float(atr_value), float(entry) - float(atr_value)), 10)


def scale_out_trail(prev, *, entry: float, high: float, atr) -> float:
    """G165 / S14: after the half sale the stop = max(previous stop, entry, highest close - 2 x ATR(14)); never
    lowered. Without an ATR the previous stop (or the entry) stays."""
    cands = [float(entry)] + ([float(prev)] if prev is not None else [])
    if atr is not None and high is not None:
        cands.append(float(high) - 2.0 * float(atr))
    return round(max(cands), 10)


def fill_price(data: Data, s: str, day: str, execution: str = "next_open") -> tuple[float, float] | None:
    """(adjusted price, raw price) an order signalled at the previous close fills at on `day`, or None (not
    tradable that session: no EQ bar, or no open / no VWAP).
      next_open (default, D24): the session's open.
      t1_vwap (W4, Jay 9 Dec 2026 - he places orders during market hours from the ~10:40 list): the session VWAP
        = traded_value / volume of the RAW bar; adjusted VWAP = raw VWAP x the bar's adj_factor, so it is on the
        same scale as the adjusted open and closes used for stops and marks."""
    bar = data.adj_by_date[s].get(day)
    if bar is None:
        return None
    if execution == "t1_vwap":
        vw = data.vwap.get(s, {}).get(day)
        return (vw[1], vw[0]) if vw else None
    if execution != "next_open":
        raise ValueError(f"unknown execution {execution!r}")
    if not bar[0]:
        return None
    aopen = float(bar[0])
    return aopen, (data.raw_open[s].get(day) or aopen)


def cash_accrual(cash: float, rate: float | None, days: int) -> float:
    """Simple interest on the cash balance for `days` calendar days at the annual `rate` (/365): positive cash
    earns the idle-cash yield; a NEGATIVE balance (only after an FY tax bill larger than the cash, B7) pays the
    same in-force 91-day T-bill rate (G055, BA-2 / ST7-6). rate None (not sourced) or 0 -> 0."""
    if not rate or not cash:
        return 0.0
    return cash * float(rate) * days / 365.0


def _bucket(rank):
    """rules.liquidity_bucket: top_100 for liquidity rank <= 100, else rank_101_200 (also for ranks 201-500)."""
    return "top_100" if isinstance(rank, int) and rank <= 100 else "rank_101_200"


def decide(*, day, nxt, total, view, rows, is_check, st, pending, costs, regime_ok, sector_of, today_ok=None,
           excluded=None, cash=None, rate_flags=None, trend_of=None, against_of=None, against_hits=None) -> list:
    """Orders at the close of `day` for the next open (mirror of engine/decision/rules.decide, tested against it).

    view: {symbol: {entry_date, entry_open, high, value, close, fresh, sector}} (rupees / adjusted prices); raw_close = the
    close as it was that day (one share, P4-8)
    rows: Engine.rows() of the latest check date (rank, order, feats, insuff, avoid, liq, qasof, n_ranked)
    Order per held stock (rules.decide): data not fresh -> nothing; stop-loss (D22b, entry or trailing);
    at a rank check: rank exit (D22a) unless the tax-aware delay applies (D22f); trim above trim_above (D22d).
    Buys (D21, S5): only on a rank-check day (or every day with refill 'on_day'), regime RISK_ON, at least
    min_universe ranked, top-N with own close >= 200-EMA, no unadjusted demerger in the lookback, a free
    slot of N, sector cap floor(sector_cap x N) counting held-after-sells and pending buys.
    excluded(symbol, day) (backtest only, W3.4): True -> no buy (the fill day is inside a demerger window).
    cash (backtest only, G055): a negative balance after an FY tax bill -> no new buy until cash is back above 0.
    rate_flags (set, G062): EXPIRED_RATE flags of the holding-period constant used by the tax-aware delay go here.
    RN-2 research settings (defaults = the model, so the mirror of rules.decide is unchanged): buy_top (buy from the
    top N, family 2), stop_mode none / atr_trailing (view atr) / swing_atr (view stop_px) (family 3), trim_to /
    trim_check_only (family 7, 6.10f), winner half_at_1r (view scaled / trail, S14), trend skip_downtrend /
    prefer_near_high with trend_of(symbol, day) -> research/trend_filter state (family 6); sector_against half / skip
    with against_of(symbol, day) -> True when the stock's sector view is FALLING on `day` (family 8, DH-4; every buy it
    left out is appended to against_hits; a halved order carries halved=True and is counted when it fills); "ignore"
    (default) never calls it."""
    n_pos = int(st["positions"])
    stop_mode = st.get("stop_mode", "fixed")
    winner = st.get("winner", "today")
    trim_to = st.get("trim_to")
    weight = 1.0 / n_pos
    hold = int(st["hold_rank"])
    band = (hold + 1, hold + 10)
    cap_n = int(math.floor(st["sector_cap"] / weight + 1e-9))
    liq = (rows or {}).get("liq") or {}
    rank = (rows or {}).get("rank") or {}
    pend_sym = {o["symbol"] for o in pending}
    out, selling = [], set()

    def order(kind, sym, reason, **kw):
        out.append({"kind": kind, "symbol": sym, "signal": day, "reason": reason, "waited": 0,
                    "bucket": _bucket((liq.get(sym) or {}).get("rank")), "rank": rank.get(sym), **kw})

    leaving = {o["symbol"] for o in pending if o["kind"] == "sell"}
    for s in sorted(view):
        if s in pend_sym:
            if s in leaving:          # 01-5, as rules.decide: an exit waiting for its fill counts its slot as free (01-9:
                selling.add(s)        # the BUY then waits for that fill)
            continue
        p = view[s]
        if not p["fresh"]:
            continue
        if p.get("cash_unread"):
            pass                      # audit #4 B3 (G158): a payout without an amount: no stop and no trim across it for 20 bars
        elif winner == "half_at_1r" and p.get("scaled"):
            # S14: after the half sale the up-only trail replaces the 18% / 20% stops
            tr = p.get("trail")
            if tr is not None and p["close"] <= tr + 1e-9:
                order("sell", s, "scale_out_trailing_stop")
                selling.add(s)
                continue
        elif stop_mode == "fixed":
            e_stop = p["entry_open"] * (1 - st["stop_entry"])
            t_stop = p["high"] * (1 - st["stop_high"])
            if p["close"] <= e_stop + 1e-9 or p["close"] <= t_stop + 1e-9:
                order("sell", s, "stop_loss" if p["close"] <= e_stop + 1e-9 else "trailing_stop")
                selling.add(s)
                continue
        elif stop_mode == "atr_trailing":
            a = p.get("atr")
            if a is not None and p["close"] <= p["high"] - float(st.get("atr_mult", 3.0)) * a + 1e-9:
                order("sell", s, "atr_trailing_stop")
                selling.add(s)
                continue
        elif stop_mode == "swing_atr":
            sp = p.get("stop_px")
            if sp is not None and p["close"] <= sp + 1e-9:
                order("sell", s, "swing_atr_stop")
                selling.add(s)
                continue
        elif stop_mode != "none":
            raise ValueError(f"unknown stop_mode {stop_mode!r}")
        if is_check:
            rk = rank.get(s)
            listed = rk is not None or s in rows["insuff"] or s in rows["avoid"]
            if not listed or (s not in rows["insuff"] and (rk is None or rk > hold)):
                months = costs_tax.rate_on(costs["capital_gains_listed_equity_and_equity_mf"][
                    "long_term_if_held_more_than_months"], dt.date.fromisoformat(nxt))[0]
                lt_from = costs_tax.add_months(dt.date.fromisoformat(p["entry_date"]), months) + dt.timedelta(days=1)
                lt, lt_flags = costs_tax.is_long_term_info(p["entry_date"], nxt, costs)
                # audit #2 B4: no delay on an out-of-date holding period, as in the live rule (AUD-B-09)
                short = not lt and not any(f.startswith("EXPIRED_RATE:") for f in lt_flags)
                if rate_flags is not None:
                    rate_flags.update(lt_flags)
                days_lt = (lt_from - dt.date.fromisoformat(nxt)).days
                if rk is not None and band[0] <= rk <= band[1] and short and 0 < days_lt <= st["delay_days"]:
                    continue
                order("sell", s, "rank_buffer")
                selling.add(s)
                continue
        if p.get("cash_unread"):
            continue
        if winner == "half_at_1r" and not p.get("scaled") and \
                p["close"] >= p["entry_open"] * (1 + st["stop_entry"]) - 1e-9:
            order("trim", s, "scale_out_1r", fraction=0.5)          # S14: 1R = entry x stop_entry (18%, D22b)
            continue
        if (is_check or not st.get("trim_check_only")) and total > 0 and p["value"] / total > st["trim_above"]:
            keep_w = weight if trim_to is None else float(trim_to)       # base: model.json trim_to_weight_pct (D125)
            frac = round(1 - keep_w / (p["value"] / total), 6)
            # audit Q1B M4 + G174 (MB-1): the same guard as live rules.py - one share and the minimum order
            # P4-8: one share at the price paid that day; `close` is adjusted for splits that came later
            if not too_small(p["value"] * frac, p.get("raw_close") or p["close"], float(st.get("min_order_inr") or 0.0)):
                order("trim", s, "trim", fraction=frac)
    if regime_ok and rows is not None and rows["n_ranked"] >= st["min_universe"] and (cash is None or cash > 0):
        held_after = [s for s in view if s not in selling]
        pend_buys = [o for o in pending if o["kind"] == "buy"]
        free = n_pos - len(held_after) - len(pend_buys)
        sectors = {}
        for s in held_after:
            sectors[view[s]["sector"]] = sectors.get(view[s]["sector"], 0) + 1
        for o in pend_buys:
            sectors[o["sector"]] = sectors.get(o["sector"], 0) + 1
        value = round(total * weight, 2)
        cands = list(rows["order"][:int(st.get("buy_top") or n_pos)])
        trend = st.get("trend", "off")
        if trend != "off" and trend_of is not None:
            states = {s: trend_of(s, day) for s in cands}
            cands = [s for s in cands if states[s] != "LONG_DOWNTREND"]
            if trend == "prefer_near_high":
                cands.sort(key=lambda s: states[s] != "NEAR_HIGH")       # stable: rank order inside each group
        for s in cands:
            if free <= 0:
                break
            f = rows["feats"][s]
            if s in view or s in pend_sym or not f["above_ema200"] or f["demerger"] or f.get("surveillance"):
                continue
            if not is_check and (today_ok is None or not today_ok(s)):
                continue
            if excluded is not None and excluded(s, nxt):
                continue
            sec = sector_of(s)
            if sec is None or sectors.get(sec, 0) + 1 > cap_n:
                continue
            v_, halved = value, False
            mode = st.get("sector_against", "ignore")
            if mode != "ignore":
                if mode not in SECTOR_AGAINST_MODES:
                    raise ValueError(f"unknown sector_against {mode!r}")
                if against_of is not None and against_of(s, day):
                    if mode == "skip":
                        if against_hits is not None:
                            against_hits.append((s, day))
                        continue
                    v_ = round(value / 2.0, 2)
                    halved = True                # audit #3 B9: counted when it is bought, not when it is ordered
            order("buy", s, None, value=v_, sector=sec, qasof=rows["qasof"], **({"halved": True} if halved else {}))
            sectors[sec] = sectors.get(sec, 0) + 1
            free -= 1
    return out


class Engine:
    def __init__(self, data: Data, membership: index_history.Membership | None, model: dict, bcfg: dict,
                 costs: dict, bench: dict, *, start_value: float, today_sets: dict | None = None,
                 force_universe: list[str] | None = None, overrides: dict | None = None):
        self.overrides = dict(overrides or {})      # tests only (e.g. min_universe for a 30-stock SYNTHETIC store)
        self.d, self.m, self.model, self.bcfg, self.costs, self.bench = data, membership, model, bcfg, costs, bench
        self.start_value = float(start_value)
        self.today_sets = today_sets
        self.force_universe = force_universe        # tests: fixed universe, no membership history
        # batch B2 (6C-S5, DATA-14): member rows before a stock's PROVEN listing date are dropped (membership_check)
        self.listed = membership_check.listing_dates(data.entry, membership_check.renamed_symbols()) \
            if force_universe is None else {}
        self.cal = data.calendar
        self.weekly_days = [d for i, d in enumerate(self.cal)
                            if i + 1 == len(self.cal) or
                            dt.date.fromisoformat(self.cal[i + 1]).isocalendar()[:2] != dt.date.fromisoformat(d).isocalendar()[:2]]
        months = set(bcfg.get("semi_annual_months", [3, 9]))
        last_in_month = {}
        for d in self.weekly_days:
            if int(d[5:7]) in months:
                last_in_month[d[:7]] = d
        self.semi_days = sorted(last_in_month.values())
        # RN-2 family 2: the last store session of each month (the store's last session counts as one)
        self.month_end_days = [d for i, d in enumerate(self.cal) if i + 1 == len(self.cal) or self.cal[i + 1][:7] != d[:7]]
        self._rank_cache, self._base_cache = {}, {}
        self._regime_cache = {}
        self.weights = {**scoring.WEIGHT_VARIANTS, **(bcfg.get("control_weights") or {})}
        # regime series: official PRICE file first (if supplied), then the store from where the file ends
        price = (bench.get("PRICE") or {}).get("NIFTY 50", {}).get("points") or {}
        merged = dict(sorted(price.items()))
        last = max(merged) if merged else ""
        for dd, c in data.nifty50_store:
            if dd > last:
                merged[dd] = c
        self.regime_dates = sorted(merged)
        rc = [merged[x] for x in self.regime_dates]
        self.regime_ema = ema(rc, 200) if len(rc) >= 200 else [None] * len(rc)
        self.regime_close = rc
        self.regime_source = ("niftyindices PRICE file + market-data store" if price else
                              "market-data store only (NSE MCP index history from 2024-10-07)")
        # W3.5: idle-cash yield and risk-free rate (annual decimals) by date; None = not sourced (0 is used)
        self.cash_rate = self._rate_fn(bcfg.get("cash_yield", 0.0))
        self.rf_rate = self._rate_fn(bcfg.get("risk_free_rate", 0.0))
        # W3.4: demerger windows (ex-date - N sessions .. ex-date + M sessions) excluded from the backtest
        dw = bcfg.get("demerger_window") or {}
        self.dem_before = int(dw.get("sessions_before", 20))
        self.dem_after = int(dw.get("sessions_after", 20))
        self.demerger_windows = {}
        for sym in data.symbols:
            for f in data.entry[sym].get("flags") or []:
                parts = f.split()
                if parts[0] != "DEMERGER_UNADJUSTED" or len(parts) < 2:
                    continue
                ex = parts[1]
                k = bisect.bisect_left(self.cal, ex)           # first store session on/after the ex-date
                if not self.cal:
                    continue
                lo = self.cal[max(0, k - self.dem_before)]
                hi = self.cal[min(len(self.cal) - 1, k + self.dem_after)]
                self.demerger_windows.setdefault(sym, []).append({"ex_date": ex, "from": lo, "to": hi})
        self._init_series_review()

    # ---------- G046 / D15 / ST7-7: review-by-exception of flagged history ----------
    def _init_series_review(self):
        """Every flagged symbol-date of the store needs a reviewed row in engine/config/series_review.json or is
        EXCLUDED. A CA_RESIDUAL_ABOVE_12PCT date T (the adjusted series still jumps by more than 12% at a corporate
        action) without a CLEARED row is excluded FROM T ON, never before (AR-D30, D122: the jump is known only at
        T's close): unranked from T's close while T is inside the lookback (SERIES_REVIEW_PENDING), a stock held at
        T's close sold at the open of T+1 (series_review_window_exit, never by a stop read off the jump; the same for an
        UNEXPLAINED_MOVE date, 07-2), no buy from T+1 to T+demerger_window
        sessions_after (SERIES_REVIEW_WINDOW_EXCLUDED). A date that is also an unadjusted
        demerger is already excluded by that rule. Other flags are cleared by their own existing rule (listed)."""
        doc = self.overrides.get("series_review")
        self.series_review_sha = None
        if doc is None:
            raw = SERIES_REVIEW.read_bytes() if SERIES_REVIEW.exists() else b'{"rows": []}'
            self.series_review_sha = hashlib.sha256(raw).hexdigest() if SERIES_REVIEW.exists() else None
            doc = json.loads(raw.decode("utf-8"))
        else:
            self.series_review_sha = hashlib.sha256(canon_json(doc).encode()).hexdigest()
        rows = {(r.get("symbol"), r.get("date"), r.get("flag")): r for r in doc.get("rows") or []}
        self.series_review_batches = list(doc.get("batches") or [])
        self.review_pending, self.review_cleared, self.review_covered = [], [], []
        for sym in self.d.symbols:
            fl = self.d.entry[sym].get("flags") or []
            dem = {f.split()[1] for f in fl if f.startswith("DEMERGER_UNADJUSTED ") and len(f.split()) > 1}
            for f in fl:
                parts = f.split()
                if parts[0] not in REVIEW_FLAGS or len(parts) < 2:
                    continue
                key = (sym, parts[1], parts[0])
                r = rows.get(key)
                item = {"symbol": sym, "date": parts[1], "flag": parts[0]}
                if parts[1] in dem:
                    self.review_covered.append({**item, "treatment": "excluded by the unadjusted-demerger rule (W3.4, G001)"})
                elif r is not None and r.get("decision") == "CLEARED":
                    self.review_cleared.append({**item, "reviewed_by": r.get("reviewed_by"),
                                                "reviewed_on": r.get("reviewed_on"), "evidence": r.get("evidence")})
                else:
                    self.review_pending.append({**item, "treatment": "excluded from the residual date on "
                                                "(unranked from T's close, sold at T+1's open, no buy T+1..T+N, lookback)",
                                                # AR-D30 / D15: a reviewed EXCLUDE row (data error) is labelled reviewed
                                                **({"review": {k_: r.get(k_) for k_ in ("decision", "reviewed_by",
                                                                                        "reviewed_on", "evidence")}}
                                                   if r is not None and r.get("decision") == "EXCLUDE" else {})})
                    # AR-D30 (Check 2, D122): a residual is a price jump, known only at the close of its own session
                    # T (the first store session on / after the flagged date) - never act before it. The window
                    # starts at T+1 (the earliest open after the jump is knowable) and ends dem_after sessions
                    # after T; from T's close the stock is unranked by the lookback rule (review_in_lookback).
                    # The unadjusted-DEMERGER window above (an announced ex-date) keeps its before / after window.
                    k = bisect.bisect_left(self.cal, parts[1])
                    if k + 1 >= len(self.cal):
                        continue                               # no session after T in the store: nothing to sell into
                    lo = self.cal[k + 1]
                    hi = self.cal[min(len(self.cal) - 1, k + self.dem_after)]
                    self.demerger_windows.setdefault(sym, []).append(
                        {"ex_date": parts[1], "from": lo, "to": hi, "kind": "series_review"})
        self.review_dates = {}
        for it in self.review_pending:
            self.review_dates.setdefault(it["symbol"], []).append(it["date"])
        self._init_pc_backfill_review()

    def _init_pc_backfill_review(self):
        """ST7-7 / G042 (MB-5): bars rebuilt from Jay's PC bhavcopy files (manifest pc_backfill.dates) are cleared by
        ONE reviewed batch row in series_review.json `batches` - kind PC_BACKFILL with verify_report,
        store_manifest_sha256, reviewed_by and reviewed_on all filled, reviewed on or after the apply date
        (pc_backfill.applied_at_ist). Without such a row the rebuilt dates count as unreviewed: the symbol is unranked
        while one is in the lookback (review_in_lookback -> SERIES_REVIEW_PENDING); report flag
        PC_BACKFILL_UNREVIEWED:<sessions>. No sell window: a rebuilt bar is not a price jump known at a date."""
        need = ("verify_report", "store_manifest_sha256", "reviewed_by", "reviewed_on")
        batches = [b for b in self.series_review_batches
                   if isinstance(b, dict) and b.get("kind") == "PC_BACKFILL" and all(b.get(k) for k in need)]
        self.pc_review = {"cleared": [], "pending": []}
        for sym in self.d.symbols:
            pcb = self.d.entry[sym].get("pc_backfill") or {}
            dates = sorted(pcb.get("dates") or [])
            if not dates:
                continue
            applied = str(pcb.get("applied_at_ist") or "")[:10]
            b = next((b for b in batches if applied and applied <= str(b["reviewed_on"])[:10]), None)
            item = {"symbol": sym, "sessions": len(dates), "first": dates[0], "last": dates[-1],
                    "applied_at_ist": pcb.get("applied_at_ist")}
            if b is not None:
                self.pc_review["cleared"].append({**item, "batch": {k: b.get(k) for k in need}})
            else:
                self.pc_review["pending"].append(item)
                self.review_dates.setdefault(sym, []).extend(dates)

    def review_in_lookback(self, s: str, day: str, n: int = 253) -> bool:
        """G046: an unreviewed flagged date of `s` inside the n-session lookback ending on `day`."""
        ds = self.review_dates.get(s)
        if not ds:
            return False
        i = bisect.bisect_right(self.cal, day) - 1
        if i < 0:
            return False
        lo = self.cal[max(0, i - n + 1)]
        return any(lo <= d <= day for d in ds)

    def series_review_status(self) -> dict:
        e = self.d.entry
        coll = {s: e[s].get("series_unresolved_dates") for s in self.d.symbols if e[s].get("series_unresolved_dates")}
        return {
            "rule": "D15 / ST7-7 (G046): review-by-exception - every flagged symbol-date needs a reviewed row in "
                    "engine/config/series_review.json or is excluded; unflagged series pass automatically",
            "review_file": "engine/config/series_review.json", "review_file_sha256": self.series_review_sha,
            "store_manifest_sha256": self.d.manifest_sha,
            "pending": self.review_pending, "cleared": self.review_cleared, "covered_by_demerger_rule": self.review_covered,
            "batches": self.series_review_batches,
            "cleared_by_existing_rules": {
                "DEMERGER_UNADJUSTED": "excluded: demerger window + 253-session lookback (W3.4, G001)",
                "DEMERGER_ADJUSTED": "cleared by its reviewed price-factor row (engine/config/corporate_action_overrides.json)",
                "CORPORATE_ACTIONS_UNVERIFIED": "excluded: no adjusted series, never ranked",
                "SOURCE_SERIES_COLLISION": "no wrong price is stored - the date is a gap (no EQ bar), not tradable "
                                           "(W3.1d) and counted by the S4 gap gate",
                "PC_BACKFILL": "one reviewed batch row (kind PC_BACKFILL: G042 verify report + store manifest sha, "
                               "reviewed on or after the apply) - see pc_backfill; without it unranked while a "
                               "rebuilt date is in the lookback"},
            "pc_backfill": self.pc_review,
            "series_collision_symbols": len(coll),
        }

    def _rate_fn(self, spec):
        """A number -> that constant rate. "costs_tax" -> the point-in-time value from costs_tax.json
        (costs_tax.cash_yield_on: None before the first sourced entry)."""
        if spec == "costs_tax":
            cache = {}

            def f(day):
                if day not in cache:
                    cache[day] = costs_tax.cash_yield_on(day, self.costs)[0]
                return cache[day]
            return f
        v = float(spec)
        return lambda day: v

    def in_demerger_window(self, s: str, day: str | None) -> dict | None:
        if day is None:
            return None
        for w in self.demerger_windows.get(s) or ():
            if w["from"] <= day <= w["to"]:
                return w
        return None

    # ---------- regime ----------
    def regime(self, day: str, mode: str) -> str:
        if mode == "off":
            return "RISK_ON"
        return regime_at(self.regime_dates, self.regime_close, self.regime_ema, day)

    def regime_series(self, days: list[str]) -> list[list[str]]:
        """G079 (MB-1b): the regime gate's label on every window session, as change points [[first day, label], ...]
        (the label holds until the next point) - what backtest_evidence.per_regime reads from config.regime_series."""
        return change_points(days, lambda d: self.regime(d, "nifty50_ema200"))

    def regime_detail(self, days: list[str], checks: list[str], end: str | None = None) -> dict:
        """W4: what the regime gate saw over the window (NIFTY 50 close vs its 200-EMA on the index's own
        sessions: niftyindices PRICE file from 2021-01-01, then the store after the file's last date).
        AR-D37: the closes listed stop at `end` (default: the window's last day), never after the run's --end."""
        cal = set(self.cal)
        end = end if end is not None else (days[-1] if days else None)
        rdates = [d for d in self.regime_dates if end is None or d <= end]
        st = {d: self.regime(d, "nifty50_ema200") for d in checks}
        sess = [self.regime(d, "nifty50_ema200") for d in days]
        changes, prev = [], None
        for d in checks:
            if st[d] != prev:
                changes.append([d, st[d]])
                prev = st[d]
        file_pts = (self.bench.get("PRICE") or {}).get("NIFTY 50", {}).get("points") or {}
        n_file = sum(1 for d in file_pts if end is None or d <= end)
        return {"source": self.regime_source, "closes": len(rdates),
                "first_close": rdates[0] if rdates else None,
                "last_close": rdates[-1] if rdates else None,
                "closes_from_price_file": n_file,
                "closes_from_store": len(rdates) - n_file,
                "first_session_with_known_regime": rdates[200] if len(rdates) > 200 else None,
                "index_only_closes_in_ema": [d for d in rdates if d not in cal and d >= self.cal[0]]
                if self.cal else [],
                "check_days": len(checks),
                "risk_on_check_days": sum(1 for v in st.values() if v == "RISK_ON"),
                "risk_off_check_days": sum(1 for v in st.values() if v == "RISK_OFF"),
                "unknown_check_days": sum(1 for v in st.values() if v == "UNKNOWN"),
                "risk_on_share_of_sessions": round(sum(1 for v in sess if v == "RISK_ON") / len(sess), 6) if sess else None,
                "changes_on_check_days": changes}

    def cal_index(self, day):
        return self.d.cal_pos.get(day, bisect.bisect_right(self.cal, day) - 1)

    # ---------- universe + base rows for one check date ----------
    def members(self, day: str, past: bool = True) -> list[str]:
        """Nifty 500 members in force on `day`. past=False (survivorship comparison only): past members' prices are
        ignored, as in the Step 4 report (they stay members without prices)."""
        if self.force_universe is not None:
            mem = list(self.force_universe)
        else:
            mem = sorted(membership_check.clip(self.m.members("nifty500", day), day, self.listed))
        if not past:
            mem = [s for s in mem if s not in self.d.past_member_status]
        return mem

    def base(self, day: str, s4: bool, past: bool = True) -> dict:
        key = (day, s4, past)
        if key in self._base_cache:
            return self._base_cache[key]
        mem = self.members(day, past)
        have = [s for s in mem if s in self.d.adj_dates]
        liq = self.d.liquidity(mem, day)
        feats, insuff, avoid = {}, {}, set()
        for s in have:
            lq = liq.get(s) or {}
            if lq.get("status") == "DROP_BOTTOM_10PCT":
                avoid.add(s)
                continue
            if lq.get("status") != "KEEP":
                insuff[s] = "LIQUIDITY_DATA_MISSING"
                continue
            e = self.d.entry[s]
            if e.get("status") not in (None, "ok") or "CORPORATE_ACTIONS_UNVERIFIED" in (e.get("flags") or []):
                insuff[s] = "CORPORATE_ACTIONS_UNVERIFIED"
                continue
            last = self.d.last_bar_date(s, day)
            if last is None:
                insuff[s] = "CORPORATE_ACTIONS_UNVERIFIED"
                continue
            w = self.in_demerger_window(s, day)
            if w:
                insuff[s] = "SERIES_REVIEW_WINDOW_EXCLUDED" if w.get("kind") == "series_review" \
                    else "DEMERGER_WINDOW_EXCLUDED"
                continue
            if self.d.demerger_in_window(s, day, int(self.model.get("lookback_sessions", 253))):
                # G001 phase 1 parity with engine/decision/prices.py: the unadjusted ex-date is inside the lookback,
                # so the false fall would drive momentum -> not ranked (the pre-ex exit above is kept)
                insuff[s] = "DEMERGER_UNADJUSTED_REVIEW"
                continue
            if self.review_in_lookback(s, day, int(self.model.get("lookback_sessions", 253))):
                insuff[s] = "SERIES_REVIEW_PENDING"            # G046: unreviewed flagged date in the lookback
                continue
            if last < day:
                insuff[s] = "STALE_PRICES"
                continue
            if s4 and self.d.gaps_in_lookback(s, day) > int(self.model.get("max_price_gap_sessions_12m", 5)):
                insuff[s] = "PRICE_GAPS_IN_LOOKBACK"
                continue
            f, why = self.d.features(s, day)
            if f is None:
                insuff[s] = why
                continue
            f["demerger"] = self.d.demerger_in_window(s, day) or self.review_in_lookback(s, day)
            f["surveillance"] = day in self.d.surveillance.get(s, ())
            feats[s] = f
        out = {"day": day, "members": len(mem), "members_with_prices": len(have),
               "missing_members": sorted(set(mem) - set(have)), "liq": liq, "feats": feats, "insuff": insuff,
               "avoid": avoid}
        self._base_cache[key] = out
        return out

    QMODES = {"pit": "share", "pit_any": "any", "pit_count": "count"}     # G036: point-in-time lists, 3 score rules

    def quality(self, day: str, qmode: str, symbols) -> tuple[dict, str | None]:
        if qmode == "today_lookahead":
            sets = self.today_sets
            return pit_quality_scores(symbols, sets, set(QUALITY_KEYS)), "2026-12-08"
        if qmode == "none":
            return {s: 0.0 for s in symbols}, None
        sets, avail = {}, set()
        for k in QUALITY_KEYS + ("nifty200", "midcap150", "smallcap250"):
            v = self.m.members(k, day)
            sets[k] = set(v) if v is not None else set()
            if k in QUALITY_KEYS and v is not None:
                avail.add(k)
        if qmode not in self.QMODES:
            raise ValueError(f"unknown qmode {qmode!r}")
        return (pit_quality_scores(symbols, sets, avail, self.QMODES[qmode]),
                self.m.last_change_on_or_before(day, QUALITY_KEYS))

    def rows(self, day: str, st: Settings) -> dict:
        past = st.get("past_members", True)
        score = st.get("score", "model")
        key = (day, st["variant"], st["method"], st["qmode"], st["qtransform"], st["s4"], past, score)
        if key in self._rank_cache:
            return self._rank_cache[key]
        b = self.base(day, st["s4"], past)
        q, qasof = self.quality(day, st["qmode"], list(b["feats"]))
        feats = {s: f for s, f in b["feats"].items() if q.get(s) is not None}
        insuff = dict(b["insuff"])
        for s in b["feats"]:
            if q.get(s) is None:
                insuff[s] = "QUALITY_LISTS_MISSING"
        extra = {}
        if score == "model":
            order = rank_eligible(feats, q, self.weights[st["variant"]], st["method"], st["qtransform"]) if feats else []
        else:
            order, extra = self._research_order(day, score, feats, q, insuff)
        rank = {s: i for i, s in enumerate(order, start=1)}
        out = {"rank": rank, "order": order, "feats": feats, "insuff": insuff, "avoid": b["avoid"], "q": q,
               "qasof": qasof, "liq": b["liq"], "n_ranked": len(order), **extra}
        self._rank_cache[key] = out
        return out

    def _research_order(self, day: str, score: str, feats: dict, q: dict, insuff: dict) -> tuple[list, dict]:
        """RN-2 families 1, 4, 5: the order of the eligible stocks under a research score (the model's gates and
        eligibility unchanged). A stock without the score's inputs is INSUFFICIENT (kept if held, never bought)."""
        if score == "nse_exact":
            from research import nse_momentum
            y, m = nse_rebalance_month(self.cal, day)
            inp = {}
            for s in sorted(feats):
                v, why = self.d.nse_inputs(s, day, y, m)
                if v is None:
                    insuff[s] = "NSE_MOMENTUM_" + why
                else:
                    inp[s] = v
            if len(inp) < 2:
                return [], {"nse_inputs": inp}
            sc = nse_momentum.scores(inp)
            return nse_exact_order({s: sc[s]["score"] for s in inp}, q), {"nse_inputs": inp, "rebalance_month": [y, m]}
        if score == "gate_continuous":
            near = {s: self.d.near_high(s, day) for s in feats}
            for s, v in near.items():
                if v is None:
                    insuff[s] = "NEAR_HIGH_HISTORY_SHORT"
            order, sc = gate_continuous_order(feats, q, near)
            return order, {"research_score": sc}
        if score == "alpha_lowvol":
            k = bisect.bisect_right(self.regime_dates, day)
            idx = dict(zip(self.regime_dates[max(0, k - 400):k], self.regime_close[max(0, k - 400):k]))
            rf = self.rf_rate(day)
            rf_daily = (float(rf) if rf is not None else 0.0) / 365.0
            alpha = {}
            for s in sorted(feats):
                j = bisect.bisect_right(self.d.adj_dates[s], day)
                ds, cs = self.d.adj_dates[s][max(0, j - 253):j], self.d.adj_close[s][max(0, j - 253):j]
                rs, rm = [], []
                for a in range(1, len(ds)):
                    i0, i1 = idx.get(ds[a - 1]), idx.get(ds[a])
                    if i0 and i1 and cs[a - 1] > 0:
                        rs.append(cs[a] / cs[a - 1] - 1.0)
                        rm.append(i1 / i0 - 1.0)
                al, _ = jensen_alpha(rs, rm, rf_daily) if len(rs) >= 200 else (None, None)
                if al is None:
                    insuff[s] = "ALPHA_INPUTS_MISSING"
                else:
                    alpha[s] = al
            order, sc = alpha_lowvol_order(alpha, {s: feats[s]["vol_12m"] for s in alpha})
            return order, {"research_score": sc, "rf_sourced": rf is not None}
        raise ValueError(f"unknown score {score!r}")

    # ---------- the day loop ----------
    def check_days(self, st) -> list[str]:
        rc = st["rank_check"]
        if rc == "weekly":
            days = self.weekly_days
        elif rc in RANK_CHECK_MONTHS:
            months = RANK_CHECK_MONTHS[rc]
            days = [d for d in self.month_end_days if months is None or d[5:7] in months]
        elif rc == "semi-annual":
            days = self.semi_days
        else:
            raise ValueError(f"unknown rank_check {rc!r}")
        return [d for d in days if self.start <= d <= self.end]

    def set_window(self, start: str, end: str):
        self.start, self.end = start, end

    def simulate(self, st: Settings, *, pay_tax: bool = True, record_trades: bool = True) -> dict:
        d_, costs = self.d, self.costs
        days = [x for x in self.cal if self.start <= x <= self.end]
        checks = set(self.check_days(st))
        cash = self.start_value
        pos: dict[str, dict] = {}
        pending: list[dict] = []
        trades, curve, tax_by_fy, realised = [], [], {}, []
        cf_st = cf_lt = 0.0
        last_rows = None
        member_share, tax_shortfalls = [], []
        slip = float(st["slippage"])
        execution = st.get("execution", "next_open")
        stop_mode, winner = st.get("stop_mode", "fixed"), st.get("winner", "today")
        need_atr = stop_mode == "atr_trailing" or winner == "half_at_1r"
        trend_of = None
        if st.get("trend", "off") != "off":
            from research import trend_filter
            near_pct = float(st.get("near_pct", 0.10))

            def trend_of(sym, d):
                return trend_filter.trend_state(d_.monthly_closes(sym, d), near_pct)
        against_of, against_hits = None, []
        if st.get("sector_against", "ignore") != "ignore":       # DH-4 family 8: the live sector rule, no look-ahead
            past = bool(st.get("past_members", True))       # audit #3 B8: one replay per kind of membership
            cache = self.__dict__.setdefault("_sector_replays", {})
            if past not in cache:
                from research import grade_replay
                cache[past] = grade_replay.SectorReplay.from_data(d_, members_on=lambda day: self.members(day, past))   # G374
            against_of = cache[past].against
        interest = overdraft_interest = 0.0
        income: list[tuple[str, float]] = []    # 03-1: dividends and interest by day (slab tax, after_all_tax)
        rate_flags: set[str] = set()            # G062: EXPIRED_RATE flags of every cost / tax constant used
        dividends_inr, div_credits = 0.0, []
        div_missing: dict[str, dict] = {}       # symbol -> {"sessions", "from", "to", "reason"} held without dividend data
        div_unparsed: dict[tuple, dict] = {}
        gap_open: dict[str, dict] = {}          # symbol -> open episode of a held stock with no bar
        held_gaps, buys_cancelled, expired, dem_exits, no_slot = [], [], [], [], []
        stop_n, stopped, closing = STOPPED_TRADING_SESSIONS, [], None
        n_unread = int(self.model.get("cash_event_unread_watch_sessions", live_prices.CASH_EVENT_UNREAD_WATCH_SESSIONS_DEFAULT))
        n_pos = int(st["positions"])                # 01-9: the live limits, 20 positions and 5 per sector (D21)
        cap_n = int(math.floor(st["sector_cap"] * n_pos + 1e-9))
        buys_below_min = []              # G174 (MB-1): buys not placed, smaller than one share / the minimum order

        def mark(s, day):
            p = pos[s]
            k = bisect.bisect_right(d_.adj_dates[s], day)
            c = d_.adj_close[s][k - 1]
            return p["invested"] * p["fraction"] * c / p["entry_open"], c, d_.adj_dates[s][k - 1] == day

        def nav(day):
            return cash + sum(mark(s, day)[0] for s in pos)

        def sale_of(s, value, day, bucket, frac=1.0):
            """(cost dict, gain for the tax) of selling `frac` of the holding for `value`; books nothing."""
            cs = costs_tax.trade_cost("sell", value, day, liquidity_bucket=bucket, slippage_multiplier=slip, constants=costs)
            rate_flags.update(f for f in cs.get("flags") or [] if f.startswith("EXPIRED_RATE:"))
            return cs, value - cs["tax_deductible_inr"] - pos[s]["basis"] * pos[s]["fraction"] * frac    # STT out (6A.1)

        def book_sale(s, value, raw_price, day, *, signal, bucket, reason, qasof=None, rank=None, frac=1.0):
            nonlocal cash
            cs, gain = sale_of(s, value, day, bucket, frac)
            cash += value - cs["total_inr"]
            realised.append({"buy_date": pos[s]["entry_date"], "sell_date": day, "gain_inr": gain})
            if record_trades:
                trades.append({"symbol": s, "side": "sell", "signal_date": signal, "trade_date": day,
                               "price": round(raw_price, 4),
                               "quantity": round(value / raw_price, 6),           # audit #2 B7: shares of that day
                               "value_inr": round(value, 2), "cost_inr": round(cs["total_inr"], 4),
                               "liquidity_bucket": bucket, "fundamentals_asof": qasof,
                               "buy_date": pos[s]["entry_date"], "realised_gain_inr": round(gain, 2),
                               "exit_reason": reason, "rank": rank})

        def pay_fy(fy, day):
            nonlocal cash, cf_st, cf_lt
            rows = [r for r in realised if costs_tax.financial_year(r["sell_date"]) == fy]
            if not rows and not cf_st and not cf_lt:
                return
            res = costs_tax.fy_tax(rows, carried_stcl=cf_st, carried_ltcl=cf_lt, constants=costs,
                                   surcharge_rate=investor_surcharge(day, costs))
            rate_flags.update(f for f in res.get("flags") or [] if f.startswith("EXPIRED_RATE:"))
            cf_st, cf_lt = res["carry_forward_stcl"], res["carry_forward_ltcl"]
            tax_by_fy[fy] = {"tax_inr": res["tax_inr"], "carry_forward_stcl": res["carry_forward_stcl"],
                             "carry_forward_ltcl": res["carry_forward_ltcl"], "paid_on": day}
            if pay_tax and res["tax_inr"] > 0:
                if res["tax_inr"] > cash:
                    tax_shortfalls.append({"fy": fy, "tax_inr": res["tax_inr"], "cash_inr": round(cash, 2)})
                cash -= res["tax_inr"]

        for i, day in enumerate(days):
            # 0. idle cash earns the sourced yield in force on the previous session (W3.5; 0 when not sourced)
            #    G055 (BA-2 / ST7-6): a negative balance (FY tax larger than the cash) pays the same in-force rate
            if i and cash:
                gain = cash_accrual(cash, self.cash_rate(days[i - 1]),
                                    (dt.date.fromisoformat(day) - dt.date.fromisoformat(days[i - 1])).days)
                cash += gain
                if gain > 0:
                    interest += gain
                    income.append((day, gain))
                else:
                    overdraft_interest += gain
            # 0b. cash dividends (batch 6C, 6.5): a stock held at the previous close earns every NSE MCP DIVIDEND row
            #     whose ex-date is after the previous session and on/before today, per raw share held, credited on
            #     the ex-date BEFORE today's fills (a buy at today's open is ex-dividend; a sell at today's open still
            #     had the shares at the record date). Pre-tax: the investor's slab tax is not known to the engine.
            if i:
                prev = days[i - 1]
                for s in sorted(pos):
                    dv = d_.dividends.get(s) or {"status": "MISSING", "through": None, "events": [], "unparsed": []}
                    why = None
                    if dv["status"] != "OK":
                        why = "no dividend rows in the store"
                    elif not dv["through"] or day > dv["through"]:
                        why = f"dividend lookup covers only to {dv['through']}"
                    if why:
                        m = div_missing.setdefault(s, {"symbol": s, "sessions": 0, "from": day, "to": day,
                                                        "reason": why})
                        m["sessions"], m["to"] = m["sessions"] + 1, day
                    for u in dv.get("unparsed") or ():
                        if prev < u["exDate"] <= day:
                            div_unparsed[(s, u["exDate"])] = {"symbol": s, **u}
                    p = pos[s]
                    # audit #4 B3: the live stop rule (G158) - a payout is no loss, so every level set before its ex-date (entry,
                    # highest close, a fixed or trailing stop) moves down with it; money, shares and tax basis do not change
                    for c in d_.cash_events[s]["read"]:
                        if prev < c["ex_date"] <= day:
                            p["cash_k"] *= c["factor"]
                            for lv in ("high", "stop_px", "trail"):
                                if p.get(lv) is not None:
                                    p[lv] *= c["factor"]
                    for ex, amt, purpose in dv.get("events") or ():
                        if prev < ex <= day:
                            raw_shares = p["invested"] * p["fraction"] / p["entry_open"] * d_.factor_on(s, ex)
                            cr = raw_shares * amt
                            cash += cr
                            dividends_inr += cr
                            income.append((day, cr))
                            if record_trades:
                                div_credits.append({"symbol": s, "ex_date": ex, "credited_on": day,
                                                    "inr_per_share": amt, "raw_shares": round(raw_shares, 6),
                                                    "amount_inr": round(cr, 2), "purpose": purpose})
            # 1. fills at the open (sells first, then trims, then buys)
            # 01-8 / 01-9 (rules.process_fills): BUYs fill oldest close first, then in the order their list was written -
            # rank order - so short cash cuts the worst rank; a BUY whose slot is still held waits for that fill
            keep = []
            wait_max = int(self.bcfg.get("max_fill_wait_sessions", 5))
            place = {id(o): k for k, o in enumerate(pending)}
            for o in sorted(pending, key=lambda o: ({"sell": 0, "trim": 1, "buy": 2}[o["kind"]],
                                                    (o["signal"], place[id(o)], "") if o["kind"] == "buy" else
                                                    ("", 0, o["symbol"]))):
                s = o["symbol"]
                bar = d_.adj_by_date[s].get(day)
                px = fill_price(d_, s, day, execution)
                if o["kind"] == "buy" and s not in pos and (o["waited"] or px is not None):
                    # 01-9: one of the N positions free, and room in its sector (audit #2 B2: a full sector stays full
                    # after its waiting SELL expired, as in rules.process_fills)
                    full = [q for q in pos if o["sector"] and pos[q]["sector"] == o["sector"]]
                    slot = len(pos) < n_pos and len(full) < cap_n
                    if not slot or px is None:                # once waiting, it takes the first open with a free slot
                        o["waited"] += 1
                        if o["waited"] < wait_max:
                            keep.append(o)
                        else:
                            no_slot.append({"symbol": s, "signal_date": o["signal"], "last_try": day})
                        continue
                if bar is None or px is None:
                    if o["kind"] == "buy":
                        # W3.1d: no entry into a window without an EQ bar - the buy is cancelled, never
                        # carried across the gap to a later price
                        buys_cancelled.append({"symbol": s, "signal_date": o["signal"], "fill_date": day})
                        continue
                    o["waited"] += 1
                    if o["waited"] < wait_max:
                        keep.append(o)
                    else:
                        expired.append({"symbol": s, "kind": o["kind"], "reason": o["reason"],
                                        "signal_date": o["signal"], "last_try": day})
                    continue
                aopen, raw_open = px          # adjusted / raw fill price: T+1 open (default) or T+1 VWAP
                if o["kind"] == "buy":
                    if s in pos:
                        continue
                    want = min(o["value"], cash)
                    if want <= 0:
                        continue
                    c = costs_tax.trade_cost("buy", want, day, liquidity_bucket=o["bucket"],
                                             slippage_multiplier=slip, constants=costs)["total_inr"]
                    invest = want - c if want + c > cash else want
                    if too_small(invest, raw_open, float(st.get("min_order_inr") or 0.0)):
                        # G174 (MB-1): no leftover-cash dust buy (RN-2: PRAJIND Rs 0.41); the cash stays cash
                        buys_below_min.append({"symbol": s, "signal_date": o["signal"], "fill_date": day,
                                               "value_inr": round(invest, 2)})
                        continue
                    cb = costs_tax.trade_cost("buy", invest, day, liquidity_bucket=o["bucket"],
                                              slippage_multiplier=slip, constants=costs)
                    rate_flags.update(f for f in cb.get("flags") or [] if f.startswith("EXPIRED_RATE:"))
                    c = cb["total_inr"]
                    cash -= invest + c               # the cash cost includes STT
                    # tax basis WITHOUT STT (6A.1, costs_tax.STT_TAX_RULE): purchase value + the other buy charges
                    pos[s] = {"entry_date": day, "entry_open": aopen, "invested": invest, "fraction": 1.0,
                              "basis": invest + cb["tax_deductible_inr"], "high": None, "sector": o["sector"],
                              "qty": invest / raw_open, "raw_open": raw_open, "cash_k": 1.0}
                    if o.get("halved"):
                        against_hits.append((s, o["signal"]))
                    if stop_mode == "swing_atr":            # RN-2 / S6: fixed from the fill, bars up to the signal
                        k_ = math.prod(c["factor"] for c in d_.cash_events[s]["read"] if o["signal"] < c["ex_date"] <= day)
                        pos[s]["stop_px"] = swing_atr_stop([x * k_ for x in d_.lows_upto(s, o["signal"])], d_.atr(s, o["signal"]), aopen)
                    if record_trades:
                        trades.append({"symbol": s, "side": "buy", "signal_date": o["signal"], "trade_date": day,
                                       "price": round(raw_open, 4), "quantity": round(invest / raw_open, 6),
                                       "value_inr": round(invest, 2), "cost_inr": round(c, 4),
                                       "liquidity_bucket": o["bucket"], "fundamentals_asof": o.get("qasof"),
                                       "exit_reason": None, "rank": o.get("rank")})
                else:
                    p = pos.get(s)
                    if p is None:
                        continue
                    frac = 1.0 if o["kind"] == "sell" else o["fraction"]
                    value = p["invested"] * p["fraction"] * frac * aopen / p["entry_open"]
                    book_sale(s, value, raw_open, day, signal=o["signal"], bucket=o["bucket"], reason=o["reason"],
                              qasof=o.get("qasof"), rank=o.get("rank"), frac=frac)
                    p["fraction"] = p["fraction"] * (1 - frac)
                    if o["reason"] == "scale_out_1r":
                        p["scaled"] = True                   # RN-2 / S14: the up-only trail starts at this close
                    if o["kind"] == "sell" or p["fraction"] <= 1e-9:
                        del pos[s]
            pending = keep
            # 2. marks at the close (a held stock with no bar today is valued at its last close: flagged)
            for s, p in pos.items():
                bar = d_.adj_by_date[s].get(day)
                if bar is not None and day >= p["entry_date"]:
                    p["high"] = bar[1] if p["high"] is None else max(p["high"], bar[1])
                if bar is None and day > p["entry_date"]:
                    ep = gap_open.setdefault(s, {"symbol": s, "from": day, "to": day, "sessions": 0,
                                                 "valued_at_close_of": d_.last_bar_date(s, day)})
                    ep["to"], ep["sessions"] = day, ep["sessions"] + 1
                elif s in gap_open:
                    held_gaps.append(gap_open.pop(s))
            # P4-2: no price for stop_n sessions running = the stock has stopped trading (merged, delisted, suspended). It is
            # closed at its last price less the sale costs, its place is free. What comes later is not looked at here.
            for s in sorted(x for x, ep in gap_open.items() if x in pos and ep["sessions"] >= stop_n):
                ep, (value, close, _) = gap_open[s], mark(s, day)
                raw = close / d_.factor_on(s, ep["valued_at_close_of"])
                book_sale(s, value, raw, day, signal=day, reason="stopped_trading",
                          bucket=_bucket((((last_rows or {}).get("liq") or {}).get(s) or {}).get("rank")))
                stopped.append({"symbol": s, "last_price_of": ep["valued_at_close_of"], "closed_on": day,
                                "sessions_without_price": ep["sessions"], "price": round(raw, 4), "value_inr": round(value, 2)})
                pending = [o for o in pending if o["symbol"] != s]
                del pos[s]
            for s in [x for x in gap_open if x not in pos]:
                held_gaps.append(gap_open.pop(s))
            total = nav(day)
            # 3. FY end: tax from cash (post-tax run) / ledger only (pre-tax run)
            nxt = days[i + 1] if i + 1 < len(days) else None
            fy = costs_tax.financial_year(day)
            if nxt is not None and costs_tax.financial_year(nxt) != fy:
                pay_fy(fy, day)
                total = nav(day)
            if nxt is None:
                carried = (cf_st, cf_lt)
                pay_fy(fy, day)                  # last, partial FY: accrued at the end date
                total = nav(day)
                if pay_tax and record_trades:    # P4-5: what selling every holding today would cost, nothing is booked
                    sales = {s: sale_of(s, mark(s, day)[0], day, _bucket((((last_rows or {}).get("liq") or {}).get(s) or {}).get("rank")))
                             for s in sorted(pos)}
                    tax = costs_tax.fy_tax([r for r in realised if costs_tax.financial_year(r["sell_date"]) == fy]
                                           + [{"buy_date": pos[s]["entry_date"], "sell_date": day, "gain_inr": g} for s, (_, g) in sales.items()],
                                           carried_stcl=carried[0], carried_ltcl=carried[1], constants=costs,
                                           surcharge_rate=investor_surcharge(day, costs))["tax_inr"]
                    closing = {"shares": len(sales), "open_gains_inr": round(sum(g for _, g in sales.values()), 2),
                               "sale_costs_inr": round(sum(c["total_inr"] for c, _ in sales.values()), 2),
                               "open_gains_tax_inr": round(tax - (tax_by_fy.get(fy) or {}).get("tax_inr", 0.0), 2)}
            curve.append([day, round(total, 2)])
            if nxt is None:
                break
            # 4. signals at the close of `day`
            is_check = day in checks
            if is_check:
                last_rows = self.rows(day, st)
                if pos:
                    member_share.append((day, round(sum(1 for s in pos if (last_rows["q"].get(s) or 0) > 0) / len(pos), 4)))
            rows = last_rows
            view = {}
            for sym in pos:
                val, close, fresh = mark(sym, day)
                e_now = pos[sym]["entry_open"] * pos[sym]["cash_k"]       # the entry as the stop rules read it (G158)
                lv = {"raw_close": close / d_.factor_on(sym, day), "entry_open": e_now, "cash_unread": d_.unread_cash(sym, pos[sym]["entry_date"], day, n_unread)}
                if need_atr:
                    a = d_.atr(sym, day)
                    if pos[sym].get("scaled") and pos[sym]["high"] is not None:
                        pos[sym]["trail"] = scale_out_trail(pos[sym].get("trail"), entry=e_now,
                                                            high=pos[sym]["high"], atr=a)
                    view[sym] = {**pos[sym], **lv, "value": val, "close": close, "fresh": fresh, "atr": a}
                else:
                    view[sym] = {**pos[sym], **lv, "value": val, "close": close, "fresh": fresh}
            buy_day = is_check or (st["refill"] == "on_day" and rows is not None)
            regime_ok = buy_day and rows is not None and self.regime(day, st["regime"]) == "RISK_ON"

            def today_ok(sym, _day=day):
                ff, _ = d_.features(sym, _day)
                return ff is not None and ff["above_ema200"] and d_.adj_by_date[sym].get(_day) is not None

            # W3.4: a stock held when its demerger window starts is sold at the window's first open (20 sessions
            # before the ex-date, so the unadjusted ex-date drop never enters the result)
            # audit #3 B7: a waiting trim sells a part only; the full exit takes its place
            pend_sell = {o["symbol"] for o in pending if o["kind"] == "sell"}
            for sym in sorted(pos):
                w = self.in_demerger_window(sym, nxt)
                if w and sym not in pend_sell:
                    pending = [o for o in pending if o["symbol"] != sym]
                    why = "series_review_window_exit" if w.get("kind") == "series_review" else "demerger_window_exit"
                    pending.append({"kind": "sell", "symbol": sym, "signal": day, "reason": why,
                                    "waited": 0, "bucket": _bucket(((rows or {}).get("liq") or {}).get(sym, {}).get("rank")),
                                    "rank": ((rows or {}).get("rank") or {}).get(sym)})
                    dem_exits.append({"symbol": sym, "signal_date": day, "ex_date": w["ex_date"],
                                      **({"reason": why} if why != "demerger_window_exit" else {})})
            pending += decide(day=day, nxt=nxt, total=total, view=view, rows=rows, is_check=is_check, st=st,
                              pending=pending, costs=costs, regime_ok=regime_ok, sector_of=d_.sector.get,
                              today_ok=today_ok, excluded=lambda sym, d: self.in_demerger_window(sym, d) is not None,
                              cash=cash, rate_flags=rate_flags, trend_of=trend_of, against_of=against_of,
                              against_hits=against_hits)
        held_gaps += list(gap_open.values())
        for x in stopped:                                   # P4-2: said openly when it traded again after all
            k = bisect.bisect_right(d_.adj_dates[x["symbol"]], x["closed_on"])
            again = d_.adj_dates[x["symbol"]][k] if k < len(d_.adj_dates[x["symbol"]]) else None
            x["traded_again_on"] = again if again and again <= self.end else None
        st_g = lt_g = 0.0                                   # RN-2 family 2: STCG / LTCG of the realised sales
        for r in realised:
            lt, _ = costs_tax.is_long_term_info(r["buy_date"], r["sell_date"], costs)
            if lt:
                lt_g += r["gain_inr"]
            else:
                st_g += r["gain_inr"]
        all_tax = {"after_all_tax": after_all_tax(curve, income, costs, rate_flags, closing)} if pay_tax and record_trades else {}
        return {"curve": curve, "trades": trades, "tax_by_fy": tax_by_fy,
                "gains_split": {"short_term_gain_inr": round(st_g, 2), "long_term_gain_inr": round(lt_g, 2)},
                "cash_interest_inr": round(interest, 2), "overdraft_interest_inr": round(overdraft_interest, 2),
                "rate_flags": sorted(rate_flags),
                "held_across_gaps": held_gaps, "stopped_trading": stopped,
                "dividends_inr": round(dividends_inr, 2), "dividend_credits": div_credits,
                **all_tax,
                "dividends_not_included": sorted(div_missing.values(), key=lambda m: m["symbol"]),
                "dividend_amount_unparsed": [div_unparsed[k] for k in sorted(div_unparsed)],
                "buys_cancelled_no_bar": buys_cancelled, "buys_cancelled_no_slot": no_slot, "orders_expired_unfilled": expired,
                "buys_below_min_order": buys_below_min,
                "demerger_window_exits": dem_exits,
                "member_share_avg": round(statistics.fmean(v for _, v in member_share), 4) if member_share else None,
                "member_share_series": member_share,
                "tax_shortfalls": tax_shortfalls, "open_positions": len(pos),
                **({"sector_against_buys": len(against_hits)} if st.get("sector_against", "ignore") != "ignore" else {})}


# =====================================================================================  regime series (G079)
REGIME_SERIES_BASIS = ("NIFTY 50 close vs its 200-session EMA on the index's own sessions (niftyindices PRICE file, then "
                       "the store after the file's last date); the label on each window session, kept as change points "
                       "[[first day, label]] - the label holds until the next point")


def regime_at(dates: list[str], closes: list[float], emas: list, day: str) -> str:
    """The regime gate on `day` (Engine.regime): the last index close on or before the day against its 200-EMA;
    UNKNOWN before 201 closes (scoring.regime_state needs span + 1)."""
    k = bisect.bisect_right(dates, day)
    if k < 201:
        return "UNKNOWN"
    return "RISK_ON" if closes[k - 1] >= emas[k - 1] else "RISK_OFF"


def change_points(days: list[str], label_of) -> list[list[str]]:
    out, prev = [], None
    for d in days:
        lab = label_of(d)
        if lab != prev:
            out.append([d, lab])
            prev = lab
    return out


def regime_series_from_points(points: dict, days: list[str], end: str) -> list[list[str]]:
    """The same series from a {date: close} map of the NIFTY 50 price index (closes after `end` are never read):
    used by research/backtest_evidence.py for a report written before config.regime_series existed."""
    dates = sorted(d for d in points if d <= end)
    closes = [float(points[d]) for d in dates]
    emas = ema(closes, 200) if len(closes) >= 200 else [None] * len(closes)
    return change_points([d for d in days if d <= end], lambda d: regime_at(dates, closes, emas, d))


# =====================================================================================  run summaries
def trade_stats(trades, curve, years):
    sells = [t for t in trades if t["side"] == "sell"]
    buys = [t for t in trades if t["side"] == "buy"]
    wr = round(sum(1 for t in sells if t["realised_gain_inr"] > 0) / len(sells), 6) if sells else None
    navs = [v for _, v in curve]
    avg = statistics.fmean(navs) if navs else 0
    turn = ((sum(t["value_inr"] for t in buys) + sum(t["value_inr"] for t in sells)) / 2 / avg / years) \
        if avg and years > 0 else None
    reasons = {}
    for t in sells:
        reasons[t["exit_reason"]] = reasons.get(t["exit_reason"], 0) + 1
    return {"trade_win_rate": wr, "annual_turnover": _r(turn, 6), "buys": len(buys), "sells": len(sells),
            "exit_reasons": dict(sorted(reasons.items())),
            "costs_inr": round(sum(t["cost_inr"] for t in trades), 2)}


def period_hit_rate(curve, bench, checks):
    pts = dict(curve)
    cs = [c for c in checks if c in pts and c in bench]
    if len(cs) < 2:
        return None
    wins = [(pts[b] / pts[a] - 1) > (bench[b] / bench[a] - 1) for a, b in zip(cs, cs[1:])]
    return round(sum(wins) / len(wins), 6)


def git_commit() -> str:
    try:
        return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _years(curve):
    if len(curve) < 2:
        return 0.0
    return (dt.date.fromisoformat(curve[-1][0]) - dt.date.fromisoformat(curve[0][0])).days / 365.25


def run_pair(eng: Engine, st: Settings, rf: float, bench_tri: dict, *, record_trades=True) -> dict:
    post = eng.simulate(st, pay_tax=True, record_trades=record_trades)
    pre = eng.simulate(st, pay_tax=False, record_trades=False)
    years = _years(post["curve"])
    out = {"pre": pre, "post": post,
           "metrics": {"pre_tax": curve_metrics(pre["curve"], rf), "post_tax": curve_metrics(post["curve"], rf),
                       **trade_stats(post["trades"], post["curve"], years),
                       "tax_paid_inr": round(sum(v["tax_inr"] for v in post["tax_by_fy"].values()), 2),
                       "member_share_of_holdings": post["member_share_avg"]}}
    n50 = (bench_tri.get("NIFTY 50") or {}).get("points")
    if n50:
        share, n = rolling_excess_share(post["curve"], n50)
        out["metrics"]["rolling_1y_excess_positive_share"] = share
        out["metrics"]["rolling_1y_windows"] = n
        out["metrics"]["period_hit_rate"] = period_hit_rate(post["curve"], n50, eng.check_days(st))
    else:
        out["metrics"]["rolling_1y_excess_positive_share"] = None
        out["metrics"]["period_hit_rate"] = None
    return out


def variant_block(res, oos_start, rf) -> dict:
    """One weight variant in the contract 1.1 shape (curves, trades, tax_by_fy, metrics, last 12 months - in-sample)."""
    m = res["metrics"]
    return {"equity_curve_pre_tax": res["pre"]["curve"], "equity_curve_post_tax": res["post"]["curve"],
            "trades": res["post"]["trades"],
            "tax_by_fy": {k: {kk: vv for kk, vv in x.items() if kk != "paid_on"} | {"paid_on": x["paid_on"]}
                          for k, x in res["post"]["tax_by_fy"].items()},
            "metrics": {"pre_tax": m["pre_tax"], "post_tax": m["post_tax"],
                        "trade_win_rate": m["trade_win_rate"], "period_hit_rate": m.get("period_hit_rate"),
                        "annual_turnover": m["annual_turnover"],
                        "rolling_1y_excess_positive_share": m.get("rolling_1y_excess_positive_share"),
                        "tax_paid_inr": m["tax_paid_inr"], "buys": m["buys"], "sells": m["sells"],
                        "exit_reasons": m["exit_reasons"], "costs_inr": m["costs_inr"],
                        "member_share_of_holdings": m["member_share_of_holdings"]},
            "last_12_months_in_sample": split_metrics(res, oos_start, rf),
            "after_all_tax": res["post"].get("after_all_tax"),
            "tax_shortfalls": res["post"]["tax_shortfalls"],
            "overdraft_interest_inr": res["post"].get("overdraft_interest_inr", 0.0),
            "rate_flags": res["post"].get("rate_flags", [])}


def cell_criteria(row: dict, bench: dict) -> dict:
    """Pass criteria 1-4 (spec section 4) for ONE run on its post-tax curve. Criterion 5 compares the three weight
    variants with each other, so it exists only for the verdict basis (and the VWAP information verdict)."""
    if any((bench.get(k) or {}).get("status") != "ok" for k in BENCH_KEYS):
        return {"pass_1_4": None, "failed": None, "why": "BENCHMARKS_MISSING"}
    n50, mom, qual = (bench[k] for k in BENCH_KEYS)
    post = row["post_tax"]
    share = row.get("rolling_1y_excess_positive_share")
    failed = []
    if post["cagr"] is None or not post["cagr"] >= n50["cagr"] + 0.02:
        failed.append(1)
    if post["cagr"] is None or not post["cagr"] >= max(mom["cagr"], qual["cagr"]) - 0.01:
        failed.append(2)
    if post["max_drawdown"] is None or not post["max_drawdown"] >= n50["max_drawdown"] - 0.10:
        failed.append(3)
    if share is None or share < 0.5:
        failed.append(4)
    return {"pass_1_4": not failed, "failed": failed,
            "excess_cagr_vs_nifty50_tri": _r(post["cagr"] - n50["cagr"], 6) if post["cagr"] is not None else None}


def grid_summary(rows: list[dict]) -> dict:
    """How many of the grid runs pass criteria 1-4, the best and worst cell, and weekly vs semi-annual per cell."""
    def key(r):
        return r["post_tax"]["cagr"] if r["post_tax"]["cagr"] is not None else -9.0
    ok = [r for r in rows if (r.get("criteria") or {}).get("pass_1_4")]
    best, worst = (max(rows, key=key), min(rows, key=key)) if rows else (None, None)
    pairs = {}
    for r in rows:
        st = r["settings"]
        pairs.setdefault((st["hold_rank"], st["stop_entry"], st["positions"]), {})[st["rank_check"]] = r
    cmp_ = []
    for (h, se, p), d in sorted(pairs.items()):
        if "weekly" in d and "semi-annual" in d:
            w, sa = d["weekly"]["post_tax"], d["semi-annual"]["post_tax"]
            if w["cagr"] is None or sa["cagr"] is None:
                continue
            cmp_.append({"cell": f"hold{h}/stop{int(round(se * 100))}/pos{p}",
                         "weekly_post_tax_cagr": w["cagr"], "semi_annual_post_tax_cagr": sa["cagr"],
                         "semi_minus_weekly_cagr": _r(sa["cagr"] - w["cagr"], 6),
                         "weekly_max_drawdown": w["max_drawdown"], "semi_annual_max_drawdown": sa["max_drawdown"]})
    diffs = [c["semi_minus_weekly_cagr"] for c in cmp_]

    def brief(r):
        return None if r is None else {"label": r["label"], "post_tax_cagr": r["post_tax"]["cagr"],
                                       "post_tax_max_drawdown": r["post_tax"]["max_drawdown"],
                                       "criteria": r.get("criteria")}
    return {"runs": len(rows), "pass_criteria_1_4": len(ok), "passing_labels": [r["label"] for r in ok],
            "best_post_tax_cagr": brief(best), "worst_post_tax_cagr": brief(worst),
            "median_post_tax_cagr": _r(statistics.median(key(r) for r in rows), 6) if rows else None,
            "weekly_vs_semi_annual": {
                "cells": len(cmp_), "semi_annual_better_cells": sum(1 for x in diffs if x > 0),
                "semi_annual_better_in_every_cell": bool(diffs) and all(x > 0 for x in diffs),
                "mean_semi_minus_weekly_cagr": _r(statistics.fmean(diffs), 6) if diffs else None,
                "min_semi_minus_weekly_cagr": _r(min(diffs), 6) if diffs else None,
                "max_semi_minus_weekly_cagr": _r(max(diffs), 6) if diffs else None,
                "by_cell": cmp_}}


def exchange_rate_flags(costs: dict, start: str, end: str) -> list[str]:
    """APPROXIMATE flags of the NSE transaction charge over a backtest window, read from the dated entries of
    costs_tax.json (Audit A, AUD-A-12): 'APPROXIMATE_RATE:exchange_txn_rate' when the window starts before the earliest
    entry (that entry is used), and 'APPROXIMATE_RATE:exchange_txn_rate:<from>..<to>' for each stretch after an entry's
    `verified_until` while it is still the entry in force (a known later change whose value was not readable)."""
    ents = sorted((costs.get("trading_costs_equity_delivery_nse") or {}).get("exchange_txn_rate") or [],
                  key=lambda e: e["effective_from"])
    if not ents:
        return ["APPROXIMATE_RATE:exchange_txn_rate"]
    out = ["APPROXIMATE_RATE:exchange_txn_rate"] if str(start) < ents[0]["effective_from"] else []
    for i, e in enumerate(ents):
        vu = e.get("verified_until")
        if not vu:
            continue
        a = (dt.date.fromisoformat(vu) + dt.timedelta(days=1)).isoformat()
        z = (dt.date.fromisoformat(ents[i + 1]["effective_from"]) - dt.timedelta(days=1)).isoformat() \
            if i + 1 < len(ents) else str(end)
        lo, hi = max(a, str(start)), min(z, str(end))
        if lo <= hi:
            out.append(f"APPROXIMATE_RATE:exchange_txn_rate:{a}..{z}")
    return out


def monthly_returns_of(curve: list) -> dict:
    """Calendar-month returns {YYYY-MM: r} of an equity curve [[date, value], ...]: each month's last value over the
    previous month's last value; the first month is measured from the curve's first point (the same rule as
    research/backtest_evidence.monthly_returns)."""
    out, prev, last_m, last_v = {}, None, None, None
    for d, v in curve or []:
        m, v = str(d)[:7], float(v)
        if prev is None:
            prev = v
        if last_m is not None and m != last_m:
            out[last_m] = round(last_v / prev - 1.0, 10) if prev else None
            prev = last_v
        last_m, last_v = m, v
    if last_m is not None:
        out[last_m] = round(last_v / prev - 1.0, 10) if prev else None
    return out


def short_metrics(res, oos_start=None):
    m = res["metrics"]
    out = {"pre_tax": m["pre_tax"], "post_tax": m["post_tax"], "trade_win_rate": m["trade_win_rate"],
           "annual_turnover": m["annual_turnover"], "tax_paid_inr": m["tax_paid_inr"], "buys": m["buys"],
           "sells": m["sells"], "exit_reasons": m["exit_reasons"], "costs_inr": m["costs_inr"],
           "member_share_of_holdings": m["member_share_of_holdings"],
           "rolling_1y_excess_positive_share": m.get("rolling_1y_excess_positive_share")}
    return out


LAST_12M_CAVEAT = ("not unseen data (BA-3): the whole window, its last 12 months included, was seen while the model "
                   "and its rules were chosen; the paper clock is the real test")


def split_metrics(res, oos_start, rf):
    """G056 (BA-3): metrics before and over the last 12 months - both IN-SAMPLE (never called out-of-sample)."""
    out = {"caveat": LAST_12M_CAVEAT, "last_12_months_from": oos_start}
    for side, key in (("pre_tax", "pre"), ("post_tax", "post")):
        c = res[key]["curve"]
        out[side] = {"before_last_12_months": curve_metrics([p for p in c if p[0] <= oos_start], rf),
                     "last_12_months": curve_metrics([p for p in c if p[0] >= oos_start], rf)}
    return out


# =====================================================================================  data review
def overnight_moves(data: Data, threshold: float) -> list[dict]:
    """Bars whose open or close is more than `threshold` away from the previous stored close. `sessions_skipped`
    = store sessions between the two bars with no bar (a long source gap explains a jump; an adjacent jump
    with no split/bonus/demerger is unexplained and needs a human look)."""
    out = []
    for s in data.symbols:
        ds, cs, os_ = data.adj_dates[s], data.adj_close[s], data.adj_open[s]
        dem = {f.split()[1] for f in data.entry[s].get("flags") or [] if f.startswith("DEMERGER_UNADJUSTED ")}
        for k in range(1, len(ds)):
            for kind, v in (("open", os_[k]), ("close", cs[k])):
                if v and abs(v / cs[k - 1] - 1) > threshold:
                    skipped = data.cal_pos.get(ds[k], 0) - data.cal_pos.get(ds[k - 1], 0) - 1
                    why = ("DEMERGER_UNADJUSTED" if ds[k] in dem else
                           "SOURCE_GAP" if skipped > 0 else "UNEXPLAINED_REVIEW")
                    out.append({"symbol": s, "date": ds[k], "prev_bar_date": ds[k - 1], "prev_close": cs[k - 1],
                                kind: v, "move": round(v / cs[k - 1] - 1, 4), "kind": kind,
                                "sessions_skipped": skipped, "explanation": why})
                    break
    return out


def gap_summary(data: Data, start: str, end: str) -> dict:
    """Store sessions in [start, end] after a stock's first bar with no adjusted bar (top 25)."""
    days = [d for d in data.calendar if start <= d <= end]
    res = {}
    for s in data.symbols:
        if not data.adj_dates[s]:
            continue
        first, have = data.adj_dates[s][0], data.adj_by_date[s]
        n = sum(1 for d in days if d >= first and d not in have)
        if n:
            res[s] = n
    top = dict(sorted(res.items(), key=lambda kv: (-kv[1], kv[0]))[:25])
    return {"symbols_with_gaps": len(res), "total_missing_bars": sum(res.values()), "top25": top}


def live_rank_agreement(eng: "Engine", st: "Settings", ranks_dir: Path | None, end: str) -> dict:
    """03-6: the backtest's own ranks against the ranks the live evening job RECORDED on the same day (branch paper-ledger
    ranks/<date>.json {asof, ranks: {symbol: rank}}). formula_agreement feeds both sides the same stocks and prices, so
    it proves the arithmetic only; this one shows a stock that only one side ranks. Information only."""
    if ranks_dir is None:
        return {"status": "NOT_COMPARED", "reason": "no recorded live ranks given (--live-ranks <paper-ledger>/ranks)"}
    rows = []
    for p in sorted(Path(ranks_dir).glob("????-??-??.json")):
        live = {s: r for s, r in (json.loads(p.read_text(encoding="utf-8")).get("ranks") or {}).items() if r}
        if not live or p.stem > end or p.stem not in eng.cal:
            continue
        mine = eng.rows(p.stem, st)
        order = sorted(live, key=lambda s: (live[s], s))
        both = set(live) & set(mine["rank"])
        rows.append({"date": p.stem, "live_ranked": len(live), "backtest_ranked": len(mine["rank"]),
                     "only_live": sorted(set(live) - both), "only_backtest": sorted(set(mine["rank"]) - both),
                     "same_top20_names": set(order[:20]) == set(mine["order"][:20]),
                     "same_top20_order": order[:20] == mine["order"][:20],
                     "largest_rank_gap": max((abs(live[s] - mine["rank"][s]) for s in both), default=None)})
    if not rows:
        return {"status": "NOT_COMPARED", "reason": f"no recorded live ranks up to {end} in {Path(ranks_dir).name}/"}
    same = [r for r in rows if not r["only_live"] and not r["only_backtest"] and not r["largest_rank_gap"]]
    return {"status": "IDENTICAL" if len(same) == len(rows) else "DIFFERENT", "dates": len(rows),
            "dates_identical": len(same), "rows": rows,
            "note": "the store can have been repaired since a live run, so an older date may differ for that reason too"}


MANY_UNRANKED_SHARE = 0.10     # 03-8: a check with more members than this without a launched quality list is flagged


def ranked_universe(eng: "Engine", st: "Settings", check_days: list[str]) -> dict:
    """03-8: how much of the Nifty 500 each weekly check could rank, per year, and the checks where many members had no
    quality list yet (an index not launched on that day is never used earlier - no look-ahead - but it must be said)."""
    years: dict[str, list] = {}
    short = []
    for day in check_days:
        r = eng.rows(day, st)
        no_list = sum(1 for w in r["insuff"].values() if w == "QUALITY_LISTS_MISSING")
        n = len(eng.members(day))
        years.setdefault(day[:4], []).append((r["n_ranked"], n, no_list))
        if n and no_list > MANY_UNRANKED_SHARE * n:
            short.append([day, r["n_ranked"], n, no_list])
    mean = lambda rows, i: round(statistics.fmean(x[i] for x in rows), 1)  # noqa: E731
    return {"by_year": {y: {"checks": len(v), "mean_ranked": mean(v, 0), "mean_members": mean(v, 1),
                            "mean_without_a_launched_list": mean(v, 2)} for y, v in sorted(years.items())},
            "checks_partly_unranked": {"rule": f"more than {100 * MANY_UNRANKED_SHARE:g}% of the members had no quality "
                                               "list launched on that day", "checks": len(short),
                                       "from": short[0][0] if short else None, "to": short[-1][0] if short else None,
                                       "columns": ["date", "ranked", "members", "without_a_launched_list"], "rows": short}}


# =====================================================================================  main run
def build_engine(store_dir, bench_dir, *, membership=None, symbols=None, force_universe=None,
                 history_path=None):
    model = json.loads(MODEL.read_text(encoding="utf-8"))
    bcfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    costs = costs_tax.load_constants(COSTS)
    data = Data(store_dir, symbols=symbols)
    cur, asof = index_history.current_sets()
    if membership is None and force_universe is None:
        membership = index_history.Membership(index_history.load_history(history_path), cur, asof,
                                              index_history.list_dates())
    bench = load_benchmarks(Path(bench_dir) if bench_dir else None)
    eng = Engine(data, membership, model, bcfg, costs, bench,
                 start_value=float(model["paper_ledger"]["start_value_inr"]), today_sets=cur,
                 force_universe=force_universe)
    return eng


def first_signal_day(eng: Engine) -> str:
    """First weekly check with a ranked universe of at least min_universe stocks (momentum needs 253 sessions)."""
    st = Settings({**default_settings(eng.model), **eng.overrides})
    for d in eng.weekly_days:
        if eng.base(d, True)["feats"] and len(eng.base(d, True)["feats"]) >= st["min_universe"]:
            return d
    raise ValueError("no check date with a full ranking")


def bench_section(eng: Engine, start: str, end: str, rf: float) -> tuple[dict, list[str]]:
    tri, flags, out = eng.bench.get("TRI") or {}, [], {}
    names = {"NIFTY 50 TRI": "NIFTY 50", "NIFTY200 MOMENTUM 30 TRI": "NIFTY200 MOMENTUM 30",
             "NIFTY200 QUALITY 30 TRI": "NIFTY200 QUALITY 30"}
    days = [d for d in eng.cal if start <= d <= end]
    for key, idx in names.items():
        book = tri.get(idx)
        pts = (book or {}).get("points") or {}
        cover = [d for d in days if d in pts]
        if not book or len(cover) < 0.95 * len(days) or days[0] not in pts or days[-1] not in pts:
            out[key] = {"source": None, "manifest_sha256": None, "status": "MISSING",
                        "note": "no reviewed niftyindices TRI file covering the window (engine/config/benchmarks)",
                        "equity_curve": []}
            flags.append(f"BENCHMARK_MISSING:{key}")
            continue
        base = pts[cover[0]]
        curve = [[d, round(eng.start_value * pts[d] / base, 2)] for d in cover]
        m = curve_metrics(curve, rf)
        folder = eng.bench.get("folder") or ""
        try:
            folder = Path(folder).resolve().relative_to(ROOT).as_posix()
        except ValueError:
            pass
        urls = sorted({f.get("source_url") for f in book["files"] if f.get("source_url")})
        out[key] = {"source": f"{folder} ({', '.join(f['file'] for f in book['files'])})"
                              + (f" from {', '.join(urls)}" if urls else ""),
                    "manifest_sha256": eng.bench.get("manifest_sha256"), "status": "ok",
                    "files": book["files"], "cagr": m["cagr"], "max_drawdown": m["max_drawdown"],
                    "coverage_sessions": len(cover), "window_sessions": len(days), "equity_curve": curve}
        # 6A.8: the index-fund tax shadow next to the TRI (NOT_COMPUTED until 6.9 fills costs_tax.json)
        sh = index_fund_shadow(curve, index_key=key, costs=eng.costs, start_value=eng.start_value)
        out[key]["index_fund_shadow"] = {k: v for k, v in sh.items() if k != "equity_curve"}
        if sh["status"] != "ok":
            flags.append(f"INDEX_FUND_SHADOW_NOT_COMPUTED:{key}")
        flags += sh.get("rate_flags") or []                  # G062: expired tax constants of the shadow
    # batch B2 (6D.5, D39 test 1): the 50/50 NIFTY200 Momentum 30 + Quality 30 TRI blend, rebalanced monthly
    mom, qual = out.get("NIFTY200 MOMENTUM 30 TRI") or {}, out.get("NIFTY200 QUALITY 30 TRI") or {}
    if mom.get("status") == "ok" and qual.get("status") == "ok":
        curve = blend_curve(mom["equity_curve"], qual["equity_curve"], start_value=eng.start_value)
        m = curve_metrics(curve, rf)
        out[BLEND_KEY] = {"source": "computed from the two niftyindices TRI files above", "status": "ok",
                          "rule": BLEND_RULE, "cagr": m["cagr"], "max_drawdown": m["max_drawdown"],
                          "coverage_sessions": len(curve), "window_sessions": len(days), "equity_curve": curve}
    else:
        out[BLEND_KEY] = {"source": None, "status": "MISSING", "rule": BLEND_RULE, "equity_curve": [],
                          "note": "needs both factor TRI files"}
        flags.append(f"BENCHMARK_MISSING:{BLEND_KEY}")
    return out, flags


def long_history_benchmarks(bench: dict, rf, end: str | None = None) -> dict:
    """G051 reading (MB-2): the benchmark TRIs over the LONGEST history their niftyindices files give (not cut to the
    backtest window), and the same B2-4 blend rule on the common span of the two factor TRIs. Information only: the
    verdict compares over the backtest window (bench_section). The long files are on main since #127 (MB-4).
    end (AR-D37): no point after the run's --end date (the report never changes on a later re-run)."""
    tri = (bench or {}).get("TRI") or {}
    out = {"note": "information only - each index over its longest file history (the 5-year file joined with its "
                   "long-history file, engine/config/benchmarks); the verdict uses the backtest window (benchmarks)"}
    curves = {}
    for key, idx in (("NIFTY 50 TRI", "NIFTY 50"), ("NIFTY200 MOMENTUM 30 TRI", "NIFTY200 MOMENTUM 30"),
                     ("NIFTY200 QUALITY 30 TRI", "NIFTY200 QUALITY 30")):
        pts = ((tri.get(idx) or {}).get("points")) or {}
        if end is not None:
            pts = {d: v for d, v in pts.items() if d <= end}
        if len(pts) < 3:
            out[key] = {"status": "MISSING", "note": "no niftyindices TRI file"}
            continue
        ds = sorted(pts)
        curve = [[d, round(100.0 * pts[d] / pts[ds[0]], 6)] for d in ds]
        curves[key] = curve
        m = curve_metrics(curve, rf)
        out[key] = {"status": "ok", "first_date": ds[0], "last_date": ds[-1], "sessions": len(ds),
                    "years": _r(_years(curve), 4), "cagr": m["cagr"], "max_drawdown": m["max_drawdown"],
                    "files": [f.get("file") for f in (tri.get(idx) or {}).get("files") or []]}
    a, b = curves.get("NIFTY200 MOMENTUM 30 TRI"), curves.get("NIFTY200 QUALITY 30 TRI")
    if a and b:
        bl = blend_curve(a, b, start_value=100.0)
        m = curve_metrics(bl, rf)
        out[BLEND_KEY] = {"status": "ok", "rule": BLEND_RULE, "first_date": bl[0][0], "last_date": bl[-1][0],
                          "sessions": len(bl), "years": _r(_years(bl), 4), "cagr": m["cagr"],
                          "max_drawdown": m["max_drawdown"]}
    else:
        out[BLEND_KEY] = {"status": "MISSING", "rule": BLEND_RULE, "note": "needs both factor TRI files"}
    return out


BLEND_KEY = "BLEND 50/50 MOMENTUM 30 + QUALITY 30 TRI"
BLEND_RULE = ("50% NIFTY200 Momentum 30 TRI + 50% NIFTY200 Quality 30 TRI, reset to 50/50 at the close of the "
              "last common session of each calendar month (batch B2 design choice B2-4); no costs, no tax - an index "
              "line like the TRIs; the index-fund shadow is the after-cost, after-tax comparison")


def blend_curve(a: list, b: list, *, start_value: float, weight: float = 0.5) -> list:
    """Two TRI equity curves [[date, value]] -> the blend curve on their common dates, rebalanced to `weight` /
    1 - weight at the last common session of every calendar month (BLEND_RULE)."""
    pa, pb = {d: float(v) for d, v in a}, {d: float(v) for d, v in b}
    days = sorted(set(pa) & set(pb))
    if len(days) < 2:
        return []
    va, vb = start_value * weight, start_value * (1 - weight)
    out = [[days[0], round(va + vb, 2)]]
    for i in range(1, len(days)):
        prev, d = days[i - 1], days[i]
        va *= pa[d] / pa[prev]
        vb *= pb[d] / pb[prev]
        out.append([d, round(va + vb, 2)])
        if i + 1 == len(days) or days[i + 1][:7] != d[:7]:
            tot = va + vb
            va, vb = tot * weight, tot * (1 - weight)
    return out


SHADOW_FIELDS = ("expense_ratio_pct", "exit_load_pct", "exit_load_within_days")


def shadow_config(index_key: str, costs: dict | None) -> dict:
    """The dated index_fund_tax_shadow block of costs_tax.json for one benchmark key ({field: entry}), or {}."""
    return ((((costs or {}).get("index_fund_tax_shadow") or {}).get("funds") or {}).get(index_key) or {})


def index_fund_shadow(tri_curve: list, *, index_key: str, costs: dict | None, fund: dict | None = None,
                      start_value: float | None = None) -> dict:
    """Batch 6A.8 (review C1 #8): the index-fund tax shadow of one TRI equity curve [[date, value], ...].

    shadow NAV(t) = start x TRI(t) / TRI(0) x (1 - expense_ratio)^(calendar days since start / 365)   (daily
    accrual of the expense ratio); no tax while the fund holds (the scheme pays none on its own rebalancing);
    at the end the investor redeems everything once: exit load (if within its days), then capital-gains tax on
    the gain by holding period with costs_tax.fy_tax (STCG / LTCG rates, the yearly LTCG exemption, cess - all
    from costs_tax.json). fund = {field: value} overrides the config values (tests); otherwise the values come
    from costs_tax.json index_fund_tax_shadow. Any value missing (null) -> status NOT_COMPUTED with the reason:
    missing, never zero and never guessed. G267: a config value counts only when its entry's status is VERIFIED
    (read from a dated primary document); a number with any other status is treated as missing (fail closed)."""
    cfg = shadow_config(index_key, costs)
    vals, unverified, expired = {}, [], []
    # audit #2 B3: a charge past its review_by / valid_until on the curve's last day is missing, never used (O.4)
    last_day = max((dt.date.fromisoformat(str(d)[:10]) for d, _ in tri_curve or []), default=None)
    for k in SHADOW_FIELDS:
        if fund is not None and k in fund:
            v = fund.get(k)
        else:
            entry = cfg.get(k) or {}
            v = entry.get("value")
            if v is not None and entry.get("status") != "VERIFIED":
                unverified.append(k)
                v = None
            end = costs_tax.entry_end(entry)
            if v is not None and end and last_day and last_day > end:
                expired.append(f"{k} (out of date since {end.isoformat()})")
                v = None
        vals[k] = v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0 else None
    src = {k: ("test input" if fund is not None and k in fund else (cfg.get(k) or {}).get("source")) for k in SHADOW_FIELDS}
    out = {"index": index_key, "status": "NOT_COMPUTED", "reason": None, "inputs": vals, "sources": src,
           "rule": "TRI less the expense ratio (daily accrual); investor tax only on redemption at the end "
                   "(costs_tax.fy_tax by holding period); no tax on the fund's internal rebalancing (6A.8)",
           "equity_curve": [], "end_value_before_tax": None, "exit_load_inr": None, "gain_inr": None,
           "term": None, "tax_inr": None, "end_value_after_tax": None, "cagr_after_tax": None}
    missing = [k for k in SHADOW_FIELDS if vals[k] is None]
    if missing:
        out["reason"] = ("not computed: " + ", ".join(missing) + " missing in engine/config/costs_tax.json "
                         "index_fund_tax_shadow (to fill at step 6.9: TER from AMFI's TER page, exit load from the "
                         "scheme's SID)"
                         + (" - " + ", ".join(unverified) + " has a value that is not VERIFIED" if unverified else "")
                         + (" - " + ", ".join(expired) if expired else ""))
        return out
    pts = [(str(d), float(v)) for d, v in tri_curve or [] if isinstance(v, (int, float)) and v > 0]
    if len(pts) < 2:
        out["reason"] = "not computed: the TRI curve has fewer than two points"
        return out
    d0, v0 = pts[0]
    start = float(start_value if start_value is not None else v0)
    day0 = dt.date.fromisoformat(d0)
    keep = 1.0 - vals["expense_ratio_pct"] / 100.0
    curve = [[d, round(start * v / v0 * keep ** ((dt.date.fromisoformat(d) - day0).days / 365.0), 2)] for d, v in pts]
    d1, end_val = curve[-1][0], float(curve[-1][1])
    held_days = (dt.date.fromisoformat(d1) - day0).days
    load = end_val * vals["exit_load_pct"] / 100.0 if held_days <= vals["exit_load_within_days"] else 0.0  # SIDs: "on or before N days"
    gain = end_val - load - start
    tax = costs_tax.fy_tax([{"buy_date": d0, "sell_date": d1, "gain_inr": gain}], constants=costs, surcharge_rate=investor_surcharge(d1, costs))
    lt, lt_flags = costs_tax.is_long_term_info(d0, d1, costs)
    after = end_val - load - tax["tax_inr"]
    yrs = held_days / 365.25
    out.update(status="ok", reason=None, equity_curve=curve, end_value_before_tax=round(end_val, 2),
               exit_load_inr=round(load, 2), gain_inr=round(gain, 2),
               term="LONG_TERM" if lt else "SHORT_TERM",
               rate_flags=sorted({*lt_flags, *(f for f in tax.get("flags") or [] if f.startswith("EXPIRED_RATE:"))}),
               tax_inr=tax["tax_inr"], ltcg_exemption_used=tax.get("ltcg_exemption_used"),
               end_value_after_tax=round(after, 2),
               cagr_after_tax=_r((after / start) ** (1 / yrs) - 1, 8) if yrs > 0 and after > 0 else None)
    return out


def bench_index_only(eng: "Engine", start: str, end: str) -> dict:
    """Dates niftyindices publishes that the store has no session for (the 7 special weekend sessions, W3b) and
    store sessions a benchmark file lacks. Index-only dates never become trading days: the benchmark curve is
    read on store sessions (the TRI on the next store session includes the weekend move)."""
    cal = set(eng.cal)
    days = [d for d in eng.cal if start <= d <= end]
    out = {"weekend_sessions_in_manifest": list(eng.bench.get("weekend_sessions") or []),
           "index_only_sessions_in_window": [], "store_sessions_missing_in_file": {}}
    seen = set()
    for kind in ("TRI", "PRICE"):
        for idx, book in (eng.bench.get(kind) or {}).items():
            pts = book.get("points") or {}
            seen |= {d for d in pts if start <= d <= end and d not in cal}
            miss = [d for d in days if d not in pts]
            if miss:
                out["store_sessions_missing_in_file"][f"{idx} {kind}"] = miss
    out["index_only_sessions_in_window"] = sorted(seen)
    return out


# BT-07 (batch B2): which rules of the LIVE model the backtest replays. TESTED = the same rule runs in the replay;
# NOT_TESTABLE = no dated history exists for its input; NOT_IN_MODEL_TEST = a live rule outside the stock-model verdict.
MODEL_COVERAGE = [
    ("universe_pit_nifty500", "TESTED", "Nifty 500 in force on T (index_history), pre-listing rows clipped (B2)"),
    ("liquidity_bottom_10pct", "TESTED", "6-month average traded value on data up to T"),
    ("corporate_actions_unverified", "TESTED", "no adjusted series -> not ranked"),
    ("stale_prices", "TESTED", "last bar before T -> not ranked"),
    ("s4_price_gap_gate", "TESTED", "max_price_gap_sessions_12m with the not-traded rule (6C-S1, B2), no look-ahead"),
    ("demerger_review", "TESTED", "unadjusted demerger window excluded / no buy"),
    ("surveillance_series_no_buy", "TESTED", "6A.7: a BE/BZ bar on T -> no buy (added in B2, BT-07)"),
    ("quality_pit_lists", "TESTED", "NSE quality lists in force on T, launch dates respected"),
    ("momentum_volatility_adjusted", "TESTED", "scoring.price_features, 253 sessions"),
    ("percentile_rank_50q_50m", "TESTED", "scoring.percentile_ranks, WEIGHT_VARIANTS"),
    ("regime_nifty50_ema200", "TESTED", "NIFTY 50 price history (niftyindices + store): no new buys below the 200-EMA"),
    ("weekly_check_d40", "TESTED", "ranks acted on only at the week's last session (D40: midweek = WATCH)"),
    ("buy_top_n_hold_rank", "TESTED", "model.json sell_rules buy_top_n / hold_rank"),
    ("stop_loss_entry_and_high", "TESTED", "18% from entry, 20% from high, on the close, filled at the next open"),
    ("stop_loss_dividend_rights", "TESTED", "G158: a dividend / rights amount NSE's text gives moves the entry and the peak by its "
                                            "factor on the ex-date; without an amount no stop or trim for 20 sessions (audit #4 B3)"),
    ("trim_above_weight", "TESTED", "trim above trim_above_weight_pct back to trim_to_weight_pct (10%, D125), default_settings"),
    ("sector_cap", "TESTED", "25% of positions per sector"),
    ("ltcg_delay_band", "TESTED", "ranks 41-50 wait up to 30 days for LTCG"),
    ("costs_and_fy_tax", "TESTED", "costs_tax.trade_cost on every fill, fy_tax at each FY end"),
    ("dividends_cash", "TESTED", "NSE MCP DIVIDEND rows (6C-M1); missing rows flagged DIVIDENDS_NOT_INCLUDED"),
    ("idle_cash_tbill", "TESTED", "RBI 91-day T-bill history (6C-M5)"),
    ("red_flag_exit_and_block", "NOT_TESTABLE", "no dated historical SEBI/RBI/IBBI/newspaper red-flag feed"),
    ("news_and_expert_calls", "NOT_TESTABLE", "no historical newspaper facts (the reader started 9 Dec 2026)"),
    ("news_weight", "NOT_TESTABLE", "variant_50q_40m_10news runs with a constant news score (no historical news); "
                                    "reported, left out of criterion 5 (G045)"),
    ("data_freshness_no_new_buys", "NOT_TESTABLE", "live operations guard (store coverage, stale feeds)"),
    ("live_price_guard", "NOT_TESTABLE", "live quote at order time (B3 step L.2)"),
    ("algo_exit_blocks_buy", "NOT_IN_MODEL_TEST", "decision 25: algo strategies are research-only (6A.3)"),
]
MODEL_JSON_KEYS_USED = ("buy_top_n", "hold_rank", "positions", "position_weight_pct", "sector_cap_pct",
                        "stop_loss_from_entry_pct", "stop_loss_from_high_pct", "trim_above_weight_pct", "trim_to_weight_pct",
                        "ltcg_delay_rank_band", "ltcg_delay_days")


def model_coverage() -> dict:
    rows = [{"rule": r, "status": st, "how": how} for r, st, how in MODEL_COVERAGE]
    return {"rule": "BT-07 (batch B2): every live-model rule and whether this backtest replays it",
            "rows": rows, "tested": sum(1 for r in rows if r["status"] == "TESTED"),
            "not_testable": [r["rule"] for r in rows if r["status"] == "NOT_TESTABLE"],
            "not_in_model_test": [r["rule"] for r in rows if r["status"] == "NOT_IN_MODEL_TEST"],
            "model_json_sell_rule_keys_used": list(MODEL_JSON_KEYS_USED)}


C5_EXCLUDED = ("variant_50q_40m_10news",)


def verdict(main: dict, bench: dict, flags: list[str]) -> dict:
    d0 = main["default_50q_50m"]["metrics"]
    missing = any(bench[k].get("status") != "ok" for k in BENCH_KEYS)
    failed, why = [], {}
    post = {v: main[v]["metrics"]["post_tax"]["cagr"] for v in main}
    if missing:
        failed += [1, 2, 3, 4]
        why = {str(c): "BENCHMARKS_MISSING" for c in (1, 2, 3, 4)}
    else:
        n50, mom, qual = (bench[k] for k in BENCH_KEYS)
        c, dd = d0["post_tax"]["cagr"], d0["post_tax"]["max_drawdown"]      # audit #2 B12: no number = not passed
        if c is None or not c >= n50["cagr"] + 0.02:
            failed.append(1)
        if c is None or not c >= max(mom["cagr"], qual["cagr"]) - 0.01:
            failed.append(2)
        if dd is None or not dd >= n50["max_drawdown"] - 0.10:
            failed.append(3)
        share = d0.get("rolling_1y_excess_positive_share")
        if share is None or share < 0.5:
            failed.append(4)
    # G045 (MB-2): criterion 5 compares only weightings the data can tell apart - the news variant has no
    # historical news (a constant score), so it is reported but left out of C5 (news weight NOT_TESTABLE)
    c5 = [v for v in post if v not in C5_EXCLUDED]
    if any(post[v] is None or abs(post[v] - post["default_50q_50m"]) > 0.02 for v in c5):
        failed.append(5)
    return {"result": "PASS" if not failed else "FAIL", "failed_criteria": sorted(failed),
            "failed_because": why, "basis": "post_tax default_50q_50m",
            "criterion_5_variants": c5,
            "criterion_5_rule": "post-tax CAGR of each weighting within 2 points of the default; the news variant is "
                                "left out (NEWS_VARIANT_NO_HISTORY: constant news score, G045)",
            "basis_settings": "PIT quality lists, percentile ranks, weekly check, regime gate on (NIFTY 50 200-EMA), "
                              "model.json sell rules"}


QUALITY_MODE_RUNS = (("pit_share_a", "pit", "(a) share of applicable lists (live rule today)"),
                     ("pit_any_b", "pit_any", "(b) member of any list = 1"),
                     ("pit_count_c", "pit_count", "(c) count of member lists"))


def quality_modes_study(eng: "Engine", S, regime: str, pit_row: dict, summarize) -> dict:
    """G036 (MB-2): the quality-score comparison for Jay's #3 (D82 #3) on the verdict configuration - (a) / (b) / (c),
    same window, costs, PIT lists, weekly check, regime. Every run is a trial in the deflated Sharpe (its monthly
    returns are kept). Research only: the verdict basis stays (a). A no-harm check for RN-1, decided on method first,
    never on the best CAGR (Step 12): post-tax CAGR, drawdown, Sharpe, turnover, costs, tax, top-20 overlap with (a)
    and the sector mix of the top 20 are reported side by side."""
    runs = {"pit_share_a": pit_row}
    for key, qm, label in QUALITY_MODE_RUNS[1:]:
        runs[key] = summarize(f"quality mode {label}", S(qmode=qm, regime=regime))
    st_a = S(regime=regime)
    checks = eng.check_days(st_a)
    overlap, sectors = {}, {}
    tops = {}
    for key, qm, _ in QUALITY_MODE_RUNS:
        st = S(qmode=qm, regime=regime)
        tops[key] = {d: eng.rows(d, st)["order"][:20] for d in checks}
    for key, _, _ in QUALITY_MODE_RUNS:
        shares, maxsec, nsec, members = [], [], [], []
        for d in checks:
            a, b = tops["pit_share_a"][d], tops[key][d]
            if a and b:
                shares.append(len(set(a) & set(b)) / max(len(a), len(b)))
            if b:
                cnt = {}
                for x in b:
                    sec_ = eng.d.sector.get(x) or "UNKNOWN"
                    cnt[sec_] = cnt.get(sec_, 0) + 1
                maxsec.append(max(cnt.values()) / len(b))
                nsec.append(len(cnt))
                q = eng.rows(d, S(qmode="pit", regime=regime))["q"]
                members.append(sum(1 for x in b if (q.get(x) or 0) > 0) / len(b))
        overlap[key] = {"avg_share": _r(statistics.fmean(shares), 4) if shares else None,
                        "min_share": _r(min(shares), 4) if shares else None, "check_dates": len(shares)}
        sectors[key] = {"avg_largest_sector_share_top20": _r(statistics.fmean(maxsec), 4) if maxsec else None,
                        "avg_sectors_in_top20": _r(statistics.fmean(nsec), 4) if nsec else None,
                        "avg_quality_list_members_in_top20": _r(statistics.fmean(members), 4) if members else None}
    table = {}
    for key, qm, label in QUALITY_MODE_RUNS:
        r = runs[key]
        table[key] = {"label": label, "qmode": qm, "post_tax_cagr": r["post_tax"]["cagr"],
                      "post_tax_max_drawdown": r["post_tax"]["max_drawdown"], "post_tax_sharpe": r["post_tax"]["sharpe"],
                      "post_tax_sortino": r["post_tax"].get("sortino"), "annual_turnover": r["annual_turnover"],
                      "costs_inr": r["costs_inr"], "tax_paid_inr": r["tax_paid_inr"], "buys": r["buys"],
                      "sells": r["sells"],
                      "rolling_1y_excess_positive_share": r.get("rolling_1y_excess_positive_share")}
    return {"rule": "G036 / D82 #3: (a) share of applicable lists, (b) member of any list = 1, (c) count of member lists",
            "runs": runs, "table": table, "top20_overlap_with_a": overlap, "top20_sector_mix": sectors,
            "verdict_basis_unchanged": True,
            "note": "research only: the verdict basis stays (a); RN-1 adopts (b) only if this run shows no material "
                    "harm, decided on method first, never on the best CAGR (Step 12, D82 #3)"}


def tri_comparator(eng: "Engine", index: str, start: str, end: str, *, family_cagr: float | None = None) -> dict:
    """AR-D33: a niftyindices TRI over the run's window (same coverage rule as bench_section: at least 95% of the
    store sessions, both ends present), rebased to the start value; MISSING with the reason when the file is not in
    the benchmarks manifest or does not cover the window."""
    book = (eng.bench.get("TRI") or {}).get(index)
    days = [d for d in eng.cal if start <= d <= end]
    if not book:
        return {"status": "MISSING", "index": f"{index} TRI",
                "reason": f"the {index} TRI file is not in engine/config/benchmarks/manifest.json; compared with the "
                          "model only"}
    pts = book.get("points") or {}
    cover = [d for d in days if d in pts]
    if not days or len(cover) < 0.95 * len(days) or days[0] not in pts or days[-1] not in pts:
        return {"status": "MISSING", "index": f"{index} TRI",
                "reason": f"the {index} TRI file does not cover the window {start}..{end} ({len(cover)} of "
                          f"{len(days)} sessions); compared with the model only"}
    curve = [[d, round(eng.start_value * pts[d] / pts[cover[0]], 2)] for d in cover]
    m = curve_metrics(curve, eng.rf_rate)
    return {"status": "ok", "index": f"{index} TRI", "files": [f.get("file") for f in book.get("files") or []],
            "manifest_sha256": eng.bench.get("manifest_sha256"), "window": [start, end],
            "coverage_sessions": len(cover), "window_sessions": len(days),
            "cagr": m["cagr"], "max_drawdown": m["max_drawdown"],
            "family_cagr_minus_tri": _r(family_cagr - m["cagr"], 6)
            if family_cagr is not None and m["cagr"] is not None else None,
            "note": "pre-tax index TRI vs the family's post-tax CAGR (the families table basis); information only"}


def families_study(eng: "Engine", S, regime: str, pit_row: dict, summarize) -> dict:
    """RN-2 (G053 engines, G054; D44 families 1-5, S4 family 6, S11 / S14 family 7, 6.10f): every registered
    setting of FAMILIES run on the same window, costs, PIT lists and regime as the verdict basis; each run is a trial
    in the deflated Sharpe (its monthly returns are kept). Research only: the verdict basis and the live model are
    unchanged; the model itself is family 2 'weekly 20 / 40' and family 3 '18% / 20%'."""
    runs, table = {}, {}
    base = pit_row["post_tax"]
    for key, f in FAMILIES.items():
        r = summarize(f["label"], S(**{**f["settings"], "regime": regime}),
                      extra={"family": f["family"], "family_key": key, "rule": f["rule"]})
        runs[key] = r
        pt = r["post_tax"]
        table[key] = {"family": f["family"], "label": f["label"], "post_tax_cagr": pt["cagr"],
                      "post_tax_cagr_minus_model": _r(pt["cagr"] - base["cagr"], 6)
                      if pt["cagr"] is not None and base["cagr"] is not None else None,
                      "post_tax_max_drawdown": pt["max_drawdown"], "post_tax_sharpe": pt["sharpe"],
                      "annual_turnover": r["annual_turnover"], "costs_inr": r["costs_inr"],
                      "tax_paid_inr": r["tax_paid_inr"], "gains_split": r.get("gains_split"),
                      "buys": r["buys"], "sells": r["sells"], "exit_reasons": r["exit_reasons"],
                      **({"sector_against_buys": r["sector_against_buys"]} if "sector_against_buys" in r else {})}
    # AR-D33 (Check 2, D116 (8)): family 5 is compared with its own TRI when the manifest has it (#127), MISSING only
    # when the file is absent or does not cover the window
    table["f5_alpha_lowvol"]["nifty_alpha_low_volatility_30_tri"] = tri_comparator(
        eng, "NIFTY ALPHA LOW-VOLATILITY 30", eng.start, eng.end, family_cagr=runs["f5_alpha_lowvol"]["post_tax"]["cagr"])
    return {"rule": "D44 families 1-5 + family 6 (S4 trend filter) + family 7 (S11 / S14 winner handling) + 6.10f "
                    "(5% cap); 6.10d regime on / off = the two study sections",
            "runs": runs, "table": table, "trials": len(runs),
            "model_row": {"label": pit_row["label"], "post_tax_cagr": base["cagr"],
                          "post_tax_max_drawdown": base["max_drawdown"], "post_tax_sharpe": base["sharpe"],
                          "annual_turnover": pit_row["annual_turnover"], "gains_split": pit_row.get("gains_split")},
            "not_run": {"f7_profit_review_silent_only": "G154 proposal (1) changes only the D22e WATCH row (no order): "
                                                        "in a simulation it equals today's rules"},
            "note": "research only - every run counted in the deflated Sharpe (research/backtest_evidence."
                    "trial_inventory); no setting is adopted without Jay's decision (D44, R3, R4, D85)"}


def _cagr_of(curve: list) -> float | None:
    yrs = _years(curve)
    if yrs <= 0 or not curve or curve[0][1] <= 0:
        return None
    return (curve[-1][1] / curve[0][1]) ** (1.0 / yrs) - 1.0


def walk_forward(eng, candidates: dict, start: str, end: str, step_years: int = 1) -> dict:
    """O034 / deliverable D-03: expanding-window walk-forward. For each test fold (step_years long, from start +
    step_years), the candidate with the best post-tax CAGR on [start, last session before the fold] is chosen - only
    data up to that session is used - and its result over the fold is the segment of its own continuous post-tax curve
    between the session before the fold and the fold's last session. That curve is ONE run over the whole window (P4-4): a run
    that ends with the fold takes the tax of the unfinished financial year off its last day, and the next fold paid it again.
    A day loop never reads a later day, so the segment knows nothing from after its end. Only the variant CHOICE is
    re-made each year; no parameter is fitted. candidates: {name: Settings}. Research only."""
    cal = [d for d in eng.cal if start <= d <= end]
    bounds = []
    k = 1
    while True:
        due = costs_tax.add_months(dt.date.fromisoformat(start), 12 * step_years * k).isoformat()
        b = next((d for d in cal if d >= due), None)
        if b is None:
            break
        bounds.append(b)
        k += 1
    old = (getattr(eng, "start", None), getattr(eng, "end", None))
    folds, chain, chain_model = [], 1.0, 1.0
    names = sorted(candidates)
    model_name = "model" if "model" in candidates else None
    whole = {}
    for n in names if bounds else ():
        eng.set_window(start, end)
        whole[n] = dict(map(tuple, eng.simulate(candidates[n], pay_tax=True, record_trades=False)["curve"]))
    for i, b in enumerate(bounds):
        train_end = cal[cal.index(b) - 1]
        test_end = cal[cal.index(bounds[i + 1]) - 1] if i + 1 < len(bounds) else cal[-1]
        scores = {}
        for n in names:
            eng.set_window(start, train_end)
            scores[n] = _cagr_of(eng.simulate(candidates[n], pay_tax=True, record_trades=False)["curve"])
        ok = [n for n in names if scores[n] is not None]
        # ties: the model first (a variant must be strictly better to replace it), then name order
        chosen = sorted(ok, key=lambda n: (-scores[n], n != model_name, n))[0] if ok else None

        def seg(n):
            pts = whole[n]
            return pts[test_end] / pts[train_end] - 1.0 if pts.get(train_end) else None

        r = seg(chosen) if chosen else None
        rm = seg(model_name) if model_name else None
        if r is not None:
            chain *= 1 + r
        if rm is not None:
            chain_model *= 1 + rm
        folds.append({"train": [start, train_end], "test": [b, test_end],
                      "train_post_tax_cagr": {n: _r(v, 6) for n, v in scores.items()}, "chosen": chosen,
                      "test_return": _r(r, 6), "model_test_return": _r(rm, 6)})
    if old[0] is not None:
        eng.set_window(*old)
    yrs = (dt.date.fromisoformat(end) - dt.date.fromisoformat(start)).days / 365.25
    return {"rule": "expanding window; the best post-tax CAGR on all data before each fold picks the variant for the "
                    "fold (O034, D-03); only the choice is re-made, nothing is fitted; the fold's result is read from the "
                    "variant's one curve over the whole window, so every tax bill counts once",
            "label": ("under 5 years - low power, information only" if yrs < 5 else "information only"),
            "window_years": round(yrs, 4), "step_years": step_years, "candidates": names, "folds": folds,
            "chained_test_return": _r(chain - 1.0, 6) if folds else None,
            "model_chained_test_return": _r(chain_model - 1.0, 6) if folds else None}


def family8_block(fam: dict | None) -> dict:
    """DH-4 (S16 part 5, G166): family 8 'ignore / half / skip' for sector-against buys, beside each other - the same
    backtest (verdict basis: regime on, PIT lists, next open, all costs and tax), only the sector-against buys differ.
    'ignore' = the model's own row; 'half' / 'skip' = FAMILIES f8_sector_half / f8_sector_skip. Research only."""
    if not isinstance(fam, dict) or not isinstance(fam.get("table"), dict):
        return {"status": "MISSING", "reason": "the families study did not run"}
    m, t = fam.get("model_row") or {}, fam["table"]
    rows = {"ignore": {"label": "sector-against buys at full size (the model)", "post_tax_cagr": m.get("post_tax_cagr"),
                       "post_tax_cagr_minus_model": 0.0, "post_tax_max_drawdown": m.get("post_tax_max_drawdown"),
                       "post_tax_sharpe": m.get("post_tax_sharpe"), "annual_turnover": m.get("annual_turnover")}}
    for mode, key in (("half", "f8_sector_half"), ("skip", "f8_sector_skip")):
        r = t.get(key) or {}
        rows[mode] = {k: r.get(k) for k in ("label", "post_tax_cagr", "post_tax_cagr_minus_model",
                                            "post_tax_max_drawdown", "post_tax_sharpe", "annual_turnover",
                                            "costs_inr", "tax_paid_inr", "buys")}
        # G254 (b): the simulation counts every sector-against candidate the rule touched - in 'half' each one is a
        # buy at half size, in 'skip' each one is a candidate NOT bought (the same stock can be skipped on several
        # check days) - so each variant names what its number counts
        rows[mode][SECTOR_AGAINST_COUNT_FIELD[mode]] = r.get("sector_against_buys")
    return {"status": "ok", "variants": rows, "research_only": True,
            "rule": "sector against = the stock's sector view FALLING on the signal day (decision/sector_trend.build on "
                    "index bars up to that day; the live map incl. bank_sub_map); every run counted in the deflated "
                    "Sharpe; nothing is adopted without Jay's decision (D85)",
            "counts": {"half": "sector_against_buys_at_half_size = buys placed at half size",
                       "skip": "sector_against_candidates_skipped = candidate entries not bought (one stock can be "
                               "skipped on several check days)"},
            "note": FAMILY8_NOTE}


# G254 (a), MB-1b: before the sectoral index back-fill only PROXY sectors (read from the industry's own stocks in the
# backtest data, D131 (6)) can be 'against'; index-mapped sectors give NO_DATA there (the old note said no buy at all)
FAMILY8_NOTE = ("before the sectoral index history in the store (the back-fill, gate P8) only PROXY sectors - read "
                "from the industry's own index members of that day (D131 (6), G374) - can be 'against'; index-mapped sectors "
                "give NO_DATA there, so the three variants differ mostly from the back-fill's first usable session")
SECTOR_AGAINST_COUNT_FIELD = {"half": "sector_against_buys_at_half_size", "skip": "sector_against_candidates_skipped"}


def research_extras(eng: "Engine", S, start: str, end: str, verdict_trades: list) -> dict:
    """RN-2 report block: walk-forward over the model + every family (regime on), the family 8 grade replay of the
    verdict run's buys, and the 6.12 circuit-hit list on the end date (PROXY unless a band source exists).
    G252 (b): grade_replay also carries split_sector_checked (only buys whose check (2) is PASS or WEAK),
    grade_counts_sector_checked, sector_missing_buys and sector_checked_label; every older key is unchanged."""
    from research import circuit_hits, grade_replay
    cands = {"model": S()}
    cands.update({k: S(**f["settings"]) for k, f in FAMILIES.items()})
    wf = walk_forward(eng, cands, start, end)
    st = S()
    grades = grade_replay.replay(eng, st, verdict_trades)
    sp = grade_replay.split(verdict_trades, grades)
    sp_price = grade_replay.split(verdict_trades, grades, key="grade_price_only")
    # G252 (b): the same split for only the buys with a real sector check (2) - PASS or WEAK; MISSING left out
    sp_sector = grade_replay.split(verdict_trades, grades, include=grade_replay.sector_checked)
    checked = [v for v in grades.values() if grade_replay.sector_checked(v)]
    raw = {}
    for s_ in eng.d.live_symbols:
        bars = store.read_bars(store.raw_path(eng.d.root, s_))
        raw[s_] = [b for b in bars if b.get("date") and b["date"] <= end][-(circuit_hits.SESSIONS_6M + 5):]
    return {"walk_forward": wf,
            "grade_replay": {"label": grade_replay.LABEL, "not_replayed": grade_replay.NOT_REPLAYED,
                             "graded_buys": len(grades),
                             "grade_counts": {g: sum(1 for v in grades.values() if v["grade"] == g)
                                              for g in ("A+", "B", "WATCH", "INCOMPLETE")},
                             "sector_outage_buys": sum(1 for v in grades.values() if v.get("sector_outage")),
                             "split": sp, "split_price_only": sp_price,
                             "grade_counts_price_only": {g: sum(1 for v in grades.values()
                                                                if v["grade_price_only"] == g)
                                                         for g in ("A+", "B", "WATCH")},
                             "split_sector_checked": sp_sector,
                             "grade_counts_sector_checked": {g: sum(1 for v in checked if v["grade"] == g)
                                                             for g in ("A+", "B", "WATCH", "INCOMPLETE")},
                             "sector_missing_buys": sum(1 for v in grades.values()
                                                        if (v.get("checks") or {}).get("sector") == "MISSING"),
                             "sector_checked_label": grade_replay.SECTOR_CHECKED_LABEL,
                             "min_trades_per_grade": 30, "adopt_min_closed_trades_per_grade": 60},
            "circuit_hits": circuit_hits.hit_list(raw, end),
            "research_only": True}


def run(store_dir: Path, out_dir: Path, *, grid: str = "full", bench_dir: Path | None = None,
        history_path: Path | None = None, log=print, end: str | None = None, engine: "Engine | None" = None,
        families: bool = False, trial_history: Path | None = None, algo_stats: Path | None = None,
        live_ranks: Path | None = None) -> tuple[dict, Path]:
    """engine: a pre-built Engine (tests: SYNTHETIC store, fixed membership); default = the real inputs.
    families (RN-2): also run the D44 families (both regime sections), the walk-forward, the grade replay and the
    6.12 circuit-hit list (report key research_rn2)."""
    eng = engine or build_engine(store_dir, bench_dir, history_path=history_path)
    bcfg, model = eng.bcfg, eng.model
    rf = eng.rf_rate                       # point-in-time callable (W3.5); Sharpe uses its window average
    start = first_signal_day(eng)
    end = end or eng.cal[-1]
    eng.set_window(start, end)
    oos_start = next(d for d in eng.cal if d >= costs_tax.add_months(dt.date.fromisoformat(end), -int(bcfg["oos_months"])).isoformat())
    log(f"window {start} .. {end}  (last 12 months from {oos_start}, in-sample); store first session {eng.cal[0]}")
    tri = eng.bench.get("TRI") or {}
    bench, bflags = bench_section(eng, start, end, rf)
    bench_extra = bench_index_only(eng, start, end)
    flags = []
    years = (dt.date.fromisoformat(end) - dt.date.fromisoformat(start)).days / 365.25
    if years < 5:
        flags.append(f"HISTORY_SHORTER_THAN_5Y:{years:.2f}y_signal_window")
    base = Settings({**default_settings(model), **eng.overrides})

    def S(**kw):
        return Settings({**base, **kw})

    # ---------- the three contract variants (verdict config) ----------
    main_runs = {}
    for v in bcfg["variants_main"]:
        log(f"variant {v}")
        main_runs[v] = run_pair(eng, S(variant=v), rf, tri)
    variants = {v: variant_block(res, oos_start, rf) for v, res in main_runs.items()}
    # ---------- W4: execution variant T+1 VWAP (same verdict configuration, fills at the T+1 session VWAP) ----------
    vwap_runs = {}
    for v in bcfg["variants_main"]:
        log(f"variant {v} (t1_vwap)")
        vwap_runs[v] = run_pair(eng, S(variant=v, execution="t1_vwap"), rf, tri)
    vwap_variants = {v: variant_block(res, oos_start, rf) for v, res in vwap_runs.items()}

    demergers = {s: [f for f in eng.d.entry[s].get("flags") or [] if f.startswith("DEMERGER")] for s in eng.d.symbols
                 if any(f.startswith("DEMERGER") for f in eng.d.entry[s].get("flags") or [])}
    dem_dates = {(sym, f.split()[1]) for sym, fl in demergers.items() for f in fl if len(f.split()) > 1}

    # ---------- W3.1d / W3.4 / W3.5 data handling ----------
    d_post = main_runs["default_50q_50m"]["post"]
    if d_post["held_across_gaps"]:
        flags.append(f"POSITIONS_VALUED_AT_LAST_CLOSE_ACROSS_GAP:{len(d_post['held_across_gaps'])}")
    if d_post["stopped_trading"]:
        flags.append(f"POSITIONS_CLOSED_STOPPED_TRADING:{len(d_post['stopped_trading'])}")
    if d_post["buys_cancelled_no_bar"]:
        flags.append(f"BUYS_CANCELLED_NO_EQ_BAR:{len(d_post['buys_cancelled_no_bar'])}")
    if d_post["orders_expired_unfilled"]:
        flags.append(f"ORDERS_EXPIRED_UNFILLED:{len(d_post['orders_expired_unfilled'])}")
    dem_windows = {sym: [w for w in ws if w.get("kind") != "series_review"]
                   for sym, ws in sorted(eng.demerger_windows.items())}
    dem_windows = {sym: ws for sym, ws in dem_windows.items() if any(w["to"] >= start and w["from"] <= end for w in ws)}
    if dem_windows:
        flags.append(f"DEMERGER_WINDOW_EXCLUDED:{sum(len(v) for v in dem_windows.values())}")
    days_w = [x for x in eng.cal if start <= x <= end]
    cy_first = next((x for x in days_w if eng.cash_rate(x) is not None), None)
    rf_first = next((x for x in days_w if eng.rf_rate(x) is not None), None)
    if cy_first is None:
        flags.append("CASH_YIELD_ZERO")
    elif cy_first > start:
        flags.append(f"CASH_YIELD_ZERO_BEFORE:{cy_first}")
    cy_missing = [x for x in days_w if cy_first is not None and x > cy_first and eng.cash_rate(x) is None]
    if cy_missing:
        # batch 6C (6.6): a session after the first sourced one with no yield in force (past the 91-day tenor of the
        # last auction, or before a later entry) earns 0 and is counted here - never a silent zero
        flags.append(f"CASH_YIELD_NOT_SOURCED_SESSIONS:{len(cy_missing)}")
    # batch 6C (6.5): dividends
    if d_post["dividends_not_included"]:
        flags.append(f"DIVIDENDS_NOT_INCLUDED:{len(d_post['dividends_not_included'])}")
    if d_post["dividends_inr"]:
        flags.append("DIVIDENDS_CREDITED_PRE_SLAB_TAX")
    if d_post["dividend_amount_unparsed"]:
        flags.append(f"DIVIDEND_AMOUNT_UNPARSED:{len(d_post['dividend_amount_unparsed'])}")
    if rf_first is None:
        flags.append("RISK_FREE_RATE_ASSUMPTION")
    elif rf_first > start:
        flags.append(f"RISK_FREE_RATE_ZERO_BEFORE:{rf_first}")
    rf_main = rf_scalar(d_post["curve"], rf)
    rate_flags_all: set[str] = set()                   # G062: EXPIRED_RATE flags of every run, never dropped
    for r_ in list(main_runs.values()) + list(vwap_runs.values()):
        rate_flags_all.update(r_["post"].get("rate_flags") or [])

    def summarize(label, st, extra=None):
        res = run_pair(eng, st, rf, tri, record_trades=True)
        row = {"label": label, "settings": {k: st[k] for k in ("variant", "method", "qmode", "qtransform", "positions",
                                                                 "hold_rank", "stop_entry", "stop_high", "rank_check",
                                                                 "refill", "regime", "s4", "slippage",
                                                                 "execution", "past_members")},
               **short_metrics(res), "last_12_months_in_sample": split_metrics(res, oos_start, rf),
               "sells_on_unadjusted_demerger_date": [
                   {k: t[k] for k in ("symbol", "signal_date", "exit_reason", "realised_gain_inr")}
                   for t in res["post"]["trades"] if t["side"] == "sell" and (t["symbol"], t["signal_date"]) in dem_dates]}
        row["criteria"] = cell_criteria(row, bench)
        row["past_member_buys"] = sum(1 for t in res["post"]["trades"]
                                      if t["side"] == "buy" and t["symbol"] in eng.d.past_member_status)
        if extra:
            row.update(extra)
        # Audit A (AUD-A-06): every run keeps its calendar-month post-tax returns, so the deflated Sharpe ratio can put
        # every trial on the observed basis (monthly excess vs the NIFTY 50 TRI; research/backtest_evidence.py)
        row["monthly_return_post_tax"] = monthly_returns_of(res["post"]["curve"])
        row["gains_split"] = res["post"].get("gains_split")                 # RN-2: STCG / LTCG shown
        if "sector_against_buys" in res["post"]:                             # DH-4 family 8: buys the rule touched
            row["sector_against_buys"] = res["post"]["sector_against_buys"]
        rate_flags_all.update(res["post"].get("rate_flags") or [])          # G062
        row["_series"] = res["post"]["member_share_series"]
        return row

    sections = {}
    for regime in bcfg["regime_modes"]:
        tag = "verdict_config" if regime == "nifty50_ema200" else "DIAGNOSTIC_NOT_FOR_VERDICT_regime_off"
        log(f"studies with regime={regime}")
        sec = {}
        # rank methods side by side
        sec["rank_methods"] = [summarize(f"{v}/{meth}", S(variant=v, method=meth, regime=regime))
                               for v in bcfg["variants_main"] for meth in ("percentile", "zscore")]
        # PIT quality vs today's lists applied to the past (look-ahead) vs momentum-only
        q = {}
        for qm, label in (("pit", "PIT quality (verdict basis)"),
                          ("today_lookahead", "LOOK_AHEAD_BIASED: today's lists applied to past dates")):
            q[qm] = summarize(label, S(qmode=qm, regime=regime))
        q["momentum_only"] = summarize("control: momentum only (no quality)",
                                       S(variant="control_momentum_only", regime=regime))
        bias = {}
        for side in ("pre_tax", "post_tax"):
            a, b = q["today_lookahead"][side], q["pit"][side]
            bias[side] = {"cagr_difference": _r((a["cagr"] or 0) - (b["cagr"] or 0), 6) if a["cagr"] is not None and b["cagr"] is not None else None,
                          "max_drawdown_difference": _r(a["max_drawdown"] - b["max_drawdown"], 6) if a["max_drawdown"] is not None and b["max_drawdown"] is not None else None}
        q["look_ahead_bias_today_minus_pit"] = bias
        sec["quality_pit"] = q
        sec["quality_modes"] = quality_modes_study(eng, S, regime, q["pit"], summarize)
        if families:
            log(f"RN-2 families with regime={regime}")
            sec["families"] = families_study(eng, S, regime, q["pit"], summarize)
        # non-member ceiling study
        def nonmembers_top20(st):
            vals = []
            for day in eng.check_days(st):
                rw = eng.rows(day, st)
                vals.append(sum(1 for x in rw["order"][:20] if not rw["q"].get(x)))
            return {"avg": _r(statistics.fmean(vals), 4) if vals else None, "max": max(vals) if vals else None,
                    "check_dates": len(vals)}

        sec["member_ceiling"] = {
            "non_members_in_top20_ranks": {
                "default_percentile": nonmembers_top20(S(regime=regime)),
                "zscore": nonmembers_top20(S(method="zscore", regime=regime)),
                "nonmember_neutral": nonmembers_top20(S(qtransform="nonmember_neutral", regime=regime)),
                "control_momentum_only": nonmembers_top20(S(variant="control_momentum_only", regime=regime))},
            "share_of_holdings_that_are_quality_list_members_by_check_date": {
                "default_percentile": q["pit"]["_series"], "control_momentum_only": q["momentum_only"]["_series"]},
            "default_percentile": q["pit"],
            "control_momentum_only": q["momentum_only"],
            "zscore": next(r for r in sec["rank_methods"] if r["label"] == "default_50q_50m/zscore"),
            "nonmember_neutral": summarize("alternative: non-members quality 0.5, members 0.5 + 0.5 x pct among members",
                                           S(qtransform="nonmember_neutral", regime=regime)),
        }
        # Step 3 design choices
        sec["design_choices"] = {
            "S4_price_gap_gate_on": q["pit"],
            "S4_price_gap_gate_off": summarize("S4 off: no price-gap gate", S(s4=False, regime=regime)),
            "S5_buys_only_at_weekly_check": q["pit"],
            "S5_refill_on_the_day": summarize("S5 alternative: a freed slot is refilled at the same close "
                                              "(last weekly ranks, today's 200-EMA test)", S(refill="on_day", regime=regime)),
            "stress_slippage_x2": summarize("stress: slippage x 2 (auditor M11)",
                                            S(slippage=float(bcfg["stress_slippage_multiplier"]), regime=regime)),
        }
        # robustness grid
        g = bcfg["grid"]
        combos = [(h, se, p, rc) for h in g["hold_rank"] for se in g["stop_from_entry"] for p in g["positions"]
                  for rc in g["rank_check"]]
        if grid == "default":
            combos = [(base["hold_rank"], base["stop_entry"], base["positions"], "weekly")]
        sec["robustness"] = [summarize(f"hold{h}/stop{int(round(se * 100))}/pos{p}/{rc}",
                                       S(hold_rank=h, stop_entry=se, positions=p, rank_check=rc, regime=regime))
                             for h, se, p, rc in combos]
        # W4: the same grid with T+1 VWAP fills
        sec["robustness_t1_vwap"] = [summarize(f"hold{h}/stop{int(round(se * 100))}/pos{p}/{rc}/t1_vwap",
                                               S(hold_rank=h, stop_entry=se, positions=p, rank_check=rc, regime=regime,
                                                 execution="t1_vwap"))
                                     for h, se, p, rc in combos]
        sec["grid_summary"] = {"next_open": grid_summary(sec["robustness"]),
                               "t1_vwap": grid_summary(sec["robustness_t1_vwap"])}
        # W4: survivorship comparison - the verdict basis with past members' prices ignored (Step 4 behaviour)
        sec["survivorship_comparison"] = {
            "with_past_members": q["pit"],
            "without_past_members_step4_behaviour": summarize(
                "survivorship comparison: past members' prices ignored (Step 4 report behaviour)",
                S(regime=regime, past_members=False))}
        sec["label"] = tag
        sections[tag] = sec

    def _strip(o):
        if isinstance(o, dict):
            return {k: _strip(v) for k, v in o.items() if k != "_series"}
        if isinstance(o, list):
            return [_strip(v) for v in o]
        return o
    sections = _strip(sections)

    # ---------- the ranking formula against scoring.rank_universe on sample dates (same inputs), then the backtest's
    # ranks against the ranks the live job really recorded (03-6) ----------
    agree = []
    cds = eng.check_days(base)
    for day in [cds[0], cds[len(cds) // 2], cds[-1]]:
        rws = eng.rows(day, base)
        stocks = [{"symbol": s, "quality": {"score": rws["q"][s]}, "closes": eng.d.closes_upto(s, day),
                   "news": {"feed_available": True, "events": []}} for s in rws["feats"]]
        cfg = {"quality_source": "nse_quality_lists", "rank_method": "percentile", "top_n": 20, "hold_rank": 40}
        live = scoring.rank_universe(stocks, regime={"state": "RISK_ON"}, weights=scoring.WEIGHT_VARIANTS["default_50q_50m"], cfg=cfg)
        live_order = [r["symbol"] for r in live if r["rank"] is not None]
        agree.append({"date": day, "ranked": len(live_order), "identical_order": live_order == rws["order"],
                      "first_difference": next((i for i, (a, b) in enumerate(zip(live_order, rws["order"])) if a != b), None)})
    if not all(a["identical_order"] for a in agree):
        flags.append("LIVE_ENGINE_RANK_DISAGREEMENT")

    live_agree = live_rank_agreement(eng, base, live_ranks, end)
    if live_agree["status"] != "IDENTICAL":
        flags.append(f"LIVE_RANKS_{live_agree['status']}" + (f":{live_agree['dates'] - live_agree['dates_identical']}_OF_"
                                                              f"{live_agree['dates']}" if live_agree.get("dates") else ""))
    ranked = ranked_universe(eng, base, cds)
    if ranked["checks_partly_unranked"]["checks"]:
        flags.append(f"UNIVERSE_PARTLY_UNRANKED:{ranked['checks_partly_unranked']['from']}.."
                     f"{ranked['checks_partly_unranked']['to']}")

    # ---------- survivorship / membership (W4: past members' prices loaded from market-data past_members/) ----------
    m = eng.m
    win_days = [x for x in eng.cal if start <= x <= end]
    if eng.force_universe is None:
        cov = index_history.price_coverage(m, "nifty500", win_days,
                                           {s: (ds[0], ds[-1]) for s, ds in eng.d.adj_dates.items() if ds},
                                           past=set(eng.d.past_member_status), listed=eng.listed,
                                           bars=eng.d.adj_by_date)
        ever = m.ever_members("nifty500", start, end)
        pre_listing = membership_check.pre_listing(lambda d_: m.members("nifty500", d_), win_days, eng.listed)
    else:
        cov = {"member_days": 0, "member_days_with_prices": 0, "member_days_without_prices": 0,
               "member_days_with_prices_from_past_members": 0, "symbols_without_prices": {}}
        ever = {}
        pre_listing = []
    member_days, missing_days = cov["member_days"], cov["member_days_without_prices"]
    not_today = {s: spans for s, spans in sorted(ever.items()) if s not in eng.d.live_symbols}
    still_missing = sorted(s for s in not_today if s not in eng.d.adj_dates or s in cov["symbols_without_prices"])
    inferred = [e for e in m.history["events"] if e.get("kind") == "inferred"] if m is not None else []
    sizes = {k: [x for x in v if x[1] != index_history.EXPECTED_SIZE[k]] for k, v in m.sizes().items()} \
        if m is not None else {}
    partial = sorted(s for s, st_ in eng.d.past_member_status.items() if st_ == "PARTIAL")
    unclassified = sorted(s for s in eng.d.past_member_status if eng.d.sector.get(s) == UNCLASSIFIED_PAST_MEMBER)
    wop = cov["symbols_without_prices"]
    live_late = {s: n for s, n in wop.items() if s in eng.d.live_symbols}
    past_wop = {s: n for s, n in wop.items() if s not in eng.d.live_symbols}
    sc = sections.get("verdict_config", {}).get("survivorship_comparison") or {}
    without_days = missing_days + cov["member_days_with_prices_from_past_members"]
    survivorship = {
        "universe_source": "niftyindices_press_release_reconstruction",
        "pre_listing_clipped": {"rule": "batch B2 (6C-S5, DATA-14): a Nifty 500 member row before the stock's "
                                        "proven listing date (universe/membership_check) is not a member that day",
                                "rows": pre_listing,
                                "member_days": cov.get("pre_listing_member_days", 0)},
        "member_days": member_days, "member_days_without_prices": missing_days,
        "share_without_prices": round(missing_days / member_days, 6) if member_days else None,
        "share_without_prices_basis": "days outside a member's first-to-last bar only; the holes inside it are in "
                                      "member_days_without_a_bar (03-7)",
        "member_days_without_a_bar": cov.get("without_a_bar"),
        "member_days_with_prices_from_past_members": cov["member_days_with_prices_from_past_members"],
        "member_days_without_prices_split": {
            "past_members": sum(past_wop.values()), "live_store_symbols": sum(live_late.values()),
            "live_store_symbols_by_symbol": live_late,
            "live_store_note": "today's members whose store history starts after (or has no adjusted bars for) part "
                               "of their member span: renamed symbols whose NSE MCP history starts at the rename "
                               "(e.g. ICICILIFE, TMPV, ETERNAL, LTM; earlier history sits under the old symbol, not "
                               "fetched), recent listings, or CORPORATE_ACTIONS_UNVERIFIED (no adjusted series). "
                               "Not survivorship from leaving the index; a follow-up can fetch old-symbol history."},
        "without_past_members": {"member_days_without_prices": without_days,
                                 "member_days_not_in_store_at_all": without_days - sum(live_late.values()),
                                 "share_not_in_store_at_all": round((without_days - sum(live_late.values()))
                                                                    / member_days, 6) if member_days else None,
                                 "share_without_prices": round(without_days / member_days, 6) if member_days else None,
                                 "note": "the Step 4 situation (store held today's list only)"},
        "members_in_window_not_in_todays_list": {
            s: {"spans": sp, "prices": ("PAST_MEMBER_" + eng.d.past_member_status[s]) if s in eng.d.past_member_status
                else "MISSING"} for s, sp in not_today.items()},
        "fetch_list_for_follow_up_job": still_missing,
        "past_members": {
            "source": f"market-data {PAST_MEMBERS_DIR}/ (raw + adj, W3.2: NSE official MCP get_stock_history)",
            "manifest_sha256": eng.d.past_manifest_sha, "found": eng.d.past_members_found,
            "loaded": len(eng.d.past_member_status), "partial_labelled": partial,
            "skipped": eng.d.past_members_skipped,
            "member_days_without_prices_by_symbol": past_wop,
            "sector_from_committed_niftyindices_lists": {s: [eng.d.sector[s], src] for s, src in
                                                         sorted(eng.d.past_member_sector_source.items())
                                                         if eng.d.sector.get(s) != UNCLASSIFIED_PAST_MEMBER},
            "sector_unclassified": unclassified,
            "sector_rule": "W4: a past member's sector = the 'Industry' column of a committed niftyindices list that "
                           "still has it, else the single bucket UNCLASSIFIED_PAST_MEMBER, which counts as one sector "
                           "under the same sector cap (floor(0.25 x N) positions).",
            "verdict_basis_with_vs_without": {
                k: {"post_tax_cagr": (sc.get(k) or {}).get("post_tax", {}).get("cagr"),
                    "post_tax_max_drawdown": (sc.get(k) or {}).get("post_tax", {}).get("max_drawdown"),
                    "buys": (sc.get(k) or {}).get("buys"), "past_member_buys": (sc.get(k) or {}).get("past_member_buys")}
                for k in ("with_past_members", "without_past_members_step4_behaviour")}},
        "note": "W4: members in the window that are not in today's Nifty 500 are priced from market-data past_members/ "
                "on the dates they were members (PARTIAL ones labelled: series collisions, gaps or history starting "
                "after the member span). A member-day without any price (e.g. HDFC: the MCP returns series W3) is "
                "counted as a member that cannot be ranked or bought.",
    }
    flags += ["UNIVERSE_APPROXIMATION"]
    stale = index_history.stale_flag(getattr(m, "asof", None), end) if m is not None else None
    if stale:                                     # 03-4: new months judged on lists from before their review
        flags.append(stale)
    if missing_days:
        flags.append("SURVIVORSHIP_PARTIAL")
    if eng.d.past_member_status:
        flags.append(f"PAST_MEMBERS_LOADED:{len(eng.d.past_member_status)}")
    if partial:
        flags.append(f"PAST_MEMBERS_PARTIAL:{len(partial)}")
    if unclassified:
        flags.append(f"PAST_MEMBER_SECTOR_UNCLASSIFIED:{len(unclassified)}")
    if not eng.d.past_members_found and eng.force_universe is None:
        flags.append("PAST_MEMBERS_NOT_FOUND")

    # ---------- data review ----------
    om = overnight_moves(eng.d, float(bcfg["overnight_move_review_threshold"]))
    hit = []
    for v in variants:
        for t in variants[v]["trades"]:
            if t["side"] == "sell" and (t["symbol"], t["signal_date"]) in dem_dates:
                hit.append({"variant": v, **{k: t[k] for k in ("symbol", "signal_date", "exit_reason", "realised_gain_inr")}})
    review = {"adjusted_status": eng.d.manifest.get("adjusted_status"),
              "sells_signalled_on_an_unadjusted_demerger_date": hit,
              "d15_rule": "D15 / ST7-7 (G046): backtest history is approved by review-by-exception - the store alone is "
                          "'daily-use adjusted, not backtest-approved'; every flagged symbol-date is cleared by a "
                          "reviewed row in engine/config/series_review.json or excluded (data_review.series_review).",
              "overnight_moves_over_threshold": om, "threshold": bcfg["overnight_move_review_threshold"],
              "missing_bars_in_window": gap_summary(eng.d, start, end),
              "demerger_unadjusted": demergers,
              "corporate_actions_unverified": [s for s in eng.d.symbols
                                               if "CORPORATE_ACTIONS_UNVERIFIED" in (eng.d.entry[s].get("flags") or [])]}
    review["source_gap_handling"] = {
        "rule": "W3.1d: a session with no EQ bar is not tradable - a buy whose fill session has no bar is cancelled "
                "(never carried across the gap); a held stock with no bar is valued at its last close and listed here; "
                "a sell/trim waits up to max_fill_wait_sessions and is listed as expired if still unfilled. P4-2: after "
                f"{STOPPED_TRADING_SESSIONS} sessions without a price the holding is closed at its last price less the sale costs "
                "(stopped_trading; traded_again_on is filled when it traded again later).",
        "default_50q_50m_post_tax": {k: d_post[k] for k in ("held_across_gaps", "stopped_trading", "buys_cancelled_no_bar", "buys_cancelled_no_slot",
                                                             "orders_expired_unfilled")}}
    review["demerger_windows"] = {
        "rule": f"W3.4: no official demerger ratio / cost split from the NSE MCP get_corporate_actions (actionType OTHER, "
                f"adjustmentFactor 1.0), so each demerger window ({eng.dem_before} sessions before to {eng.dem_after} "
                "after the ex-date, engine/config/backtest.json demerger_window) is EXCLUDED: not ranked, not bought "
                "(reason DEMERGER_WINDOW_EXCLUDED); a stock held when its window starts is sold at the window's first "
                "open (exit_reason demerger_window_exit). After the window the stock stays unranked while the ex-date "
                "is inside its 253-session lookback (reason DEMERGER_UNADJUSTED_REVIEW, G001 phase 1: the live gate in "
                "engine/decision/prices.py).",
        "windows": dem_windows,
        "default_50q_50m_post_tax_exits": d_post["demerger_window_exits"]}
    review["cash_yield"] = {
        "source": bcfg.get("cash_yield"), "first_sourced_session_in_window": cy_first,
        "default_50q_50m_post_tax_interest_inr": d_post["cash_interest_inr"],
        "default_50q_50m_post_tax_overdraft_interest_inr": d_post.get("overdraft_interest_inr", 0.0),
        "overdraft_rule": "G055 (BA-2 / ST7-6): after an FY tax bill larger than the cash the negative balance pays the "
                          "same in-force 91-day T-bill rate (simple interest per calendar day) and no new buy is placed "
                          "until cash is back above zero; flag TAX_EXCEEDED_CASH kept",
        "risk_free_rate_window_average": rf_main, "risk_free_first_sourced_session_in_window": rf_first,
        "note": "costs_tax.json risk_free_and_cash_yield (RBI 91-day T-bill cut-off yield, dated entries); a session "
                "before the first sourced entry earns 0 and adds 0 to the risk-free average (never a later rate "
                "applied to an earlier date). In-sample / OOS Sharpe use the average over their own sessions."}
    review["cash_yield"]["sessions_without_sourced_yield_after_first"] = cy_missing[:50]
    review["cash_yield"]["history_file"] = "engine/config/tbill_91d_history.json (batch 6C, 6.6)"
    review["dividends"] = {
        "label": DIVIDEND_LABEL,
        "rule": "batch 6C (6.5): NSE MCP get_corporate_actions DIVIDEND rows as stored in the market-data manifest "
                "(corporate_actions.dividend_events); rupees per share from the purpose text; a stock held at the "
                "previous close gets amount x raw shares held, in cash on the ex-date, before that day's fills. "
                "Credited BEFORE the investor's slab tax (the engine does not know the slab; no rate is assumed). "
                "A held stock without dividend rows (or past the lookup date) is listed under not_included and "
                "flagged DIVIDENDS_NOT_INCLUDED - never counted as zero dividends.",
        "default_50q_50m_post_tax_dividends_inr": d_post["dividends_inr"],
        "default_50q_50m_post_tax_credits": len(d_post["dividend_credits"]),
        "not_included": d_post["dividends_not_included"],
        "amount_unparsed": d_post["dividend_amount_unparsed"]}
    review["dividends"]["band"], band_flags = dividend_band_block(eng.d, eng.bench, d_post["trades"], end)     # P4-6
    flags += band_flags
    # G046 (D15, ST7-7): review-by-exception replaces the old blanket flag ADJUSTED_SERIES_NOT_HUMAN_REVIEWED
    review["series_review"] = eng.series_review_status()
    unreviewed = [p for p in eng.review_pending if "review" not in p]
    if unreviewed:
        flags.append(f"SERIES_REVIEW_PENDING:{len(unreviewed)}")
    if len(unreviewed) < len(eng.review_pending):           # AR-D30 / D15: reviewed EXCLUDE rows (data errors)
        flags.append(f"SERIES_REVIEW_EXCLUDED:{len(eng.review_pending) - len(unreviewed)}")
    if eng.pc_review["pending"]:                             # ST7-7 / G042: PC-rebuilt bars without a batch row
        flags.append(f"PC_BACKFILL_UNREVIEWED:{sum(r['sessions'] for r in eng.pc_review['pending'])}")
    unexplained = [o for o in om if o["explanation"] == "UNEXPLAINED_REVIEW"]
    if unexplained:
        flags.append(f"UNEXPLAINED_OVERNIGHT_MOVES_OVER_{int(100 * bcfg['overnight_move_review_threshold'])}PCT:{len(unexplained)}")
    if any(o["explanation"] == "SOURCE_GAP" for o in om):
        flags.append("SOURCE_GAPS_IN_PRICE_HISTORY")
    if demergers:
        flags.append("DEMERGER_UNADJUSTED_IN_HISTORY")
    if hit:
        flags.append(f"SELLS_ON_UNADJUSTED_DEMERGER_DATE:{len(hit)}")


    flags += ["RED_FLAGS_NOT_BACKTESTED", "NEWS_VARIANT_NO_HISTORY",
              "SLIPPAGE_IS_ASSUMPTION", "SLIPPAGE_BUCKET_201_500_USES_101_200",
              "QUALITY_PIT_RECONSTRUCTED_VERIFY", "SECTOR_IS_TODAYS_CLASSIFICATION",
              "REGIME_SOURCE:" + ("PRICE_FILE" if (eng.bench.get("PRICE") or {}).get("NIFTY 50") else "STORE_FROM_2024-10-07")]
    flags += exchange_rate_flags(eng.costs, start, end)      # Audit A (AUD-A-12): from the dated entries, not fixed
    flags += costs_tax.assumed_broker_rates(eng.costs, start, end)       # P4-3: Groww's charge of today in past years
    regime_detail = eng.regime_detail(win_days, eng.check_days(base))
    if regime_detail["unknown_check_days"]:
        flags.append(f"REGIME_UNKNOWN_CHECK_DAYS:{regime_detail['unknown_check_days']}")
    if bench_extra.get("index_only_sessions_in_window"):
        flags.append(f"BENCHMARK_INDEX_ONLY_SESSIONS:{len(bench_extra['index_only_sessions_in_window'])}")
    for pr in eng.bench.get("problems") or []:
        if pr != "no benchmark manifest":
            flags.append("BENCHMARK_FILE_PROBLEM")
    flags += bflags
    if any(bench[k].get("status") != "ok" for k in BENCH_KEYS):
        flags.append("BENCHMARKS_MISSING")
    for v in variants:
        if variants[v]["tax_shortfalls"]:
            flags.append(f"TAX_EXCEEDED_CASH:{v}")
    ver = verdict(variants, bench, flags)
    # W4: the same verdict rule on the T+1 VWAP runs - information only; the verdict basis stays next_open (B8)
    vwap_ver = verdict(vwap_variants, bench, flags)
    d_open, d_vwap = variants["default_50q_50m"]["metrics"], vwap_variants["default_50q_50m"]["metrics"]
    execution_variants = {
        "basis": "next_open",
        "note": "B8: the verdict basis fills at the T+1 open (D24). t1_vwap fills the same orders at the T+1 session "
                "VWAP = traded_value / volume of the raw bar (x adj_factor on the adjusted scale), modelling Jay "
                "ordering during market hours from the ~10:40 list (Jay, 9 Dec 2026). Same costs, tax, stops "
                "(checked on closes) and sell rules. A buy whose fill session has no bar or no VWAP is cancelled.",
        "t1_vwap": {"variants": vwap_variants, "verdict_information_only": vwap_ver,
                    "tax_shortfalls": {v: x["tax_shortfalls"] for v, x in vwap_variants.items() if x["tax_shortfalls"]}},
        "default_50q_50m_post_tax": {
            "next_open": {"cagr": d_open["post_tax"]["cagr"], "max_drawdown": d_open["post_tax"]["max_drawdown"],
                          "sharpe": d_open["post_tax"]["sharpe"], "costs_inr": d_open["costs_inr"],
                          "trade_win_rate": d_open["trade_win_rate"], "buys": d_open["buys"]},
            "t1_vwap": {"cagr": d_vwap["post_tax"]["cagr"], "max_drawdown": d_vwap["post_tax"]["max_drawdown"],
                        "sharpe": d_vwap["post_tax"]["sharpe"], "costs_inr": d_vwap["costs_inr"],
                        "trade_win_rate": d_vwap["trade_win_rate"], "buys": d_vwap["buys"]},
            "vwap_minus_open_cagr": _r(d_vwap["post_tax"]["cagr"] - d_open["post_tax"]["cagr"], 6)
            if d_vwap["post_tax"]["cagr"] is not None and d_open["post_tax"]["cagr"] is not None else None},
    }
    for v, x in vwap_variants.items():
        if x["tax_shortfalls"]:
            flags.append(f"TAX_EXCEEDED_CASH:t1_vwap:{v}")
    flags += sorted(rate_flags_all)                      # G062 (AUD-B-09): tax / cost constants past their end date
    if d_post.get("overdraft_interest_inr"):
        flags.append("OVERDRAFT_INTEREST_CHARGED")       # G055: tax larger than cash, interest debited
    flags = sorted(set(flags))

    inputs = {"store_manifest_sha256": eng.d.manifest_sha,
              "quality_snapshot_manifest_sha256": _sha_file(index_history.QUALITY_SNAPSHOT / "manifest.json"),
              "nifty500_list_sha256": _sha_file(index_history.NIFTY500_TODAY),
              "membership_history_sha256": _sha_file(history_path or index_history.HISTORY),
              "costs_file_sha256": _sha_file(COSTS), "backtest_config_sha256": _sha_file(CONFIG),
              # audit #2 B10: the weekly T-bill yields sit in their own file; another file = another run id
              "cash_yield_history_sha256": _sha_file(COSTS.parent / str(eng.costs["risk_free_and_cash_yield"].get("_history_file") or "-")),
              "model_config_sha256": _sha_file(MODEL), "universe_csv_sha256": _sha_file(UNIVERSE_CSV),
              "benchmarks_manifest_sha256": eng.bench.get("manifest_sha256"),
              "past_members_manifest_sha256": eng.d.past_manifest_sha, "grid": grid,
              "series_review_sha256": eng.series_review_sha}
    inputs_hash = hashlib.sha256(canon_json(inputs).encode()).hexdigest()
    commit = git_commit()
    run_id = f"{end}_{inputs_hash[:10]}_{commit[:8]}"
    sr = model["sell_rules"]
    report = {
        "contract_version": "1.1", "run_id": run_id, "engine_commit": commit,
        "synthetic": bool(eng.d.manifest.get("synthetic")),
        "config": {"start": start, "end": end, "oos_start": oos_start, "rank_check": "weekly",
                   "top_n": int(sr["buy_top_n"]), "hold_rank": int(sr["hold_rank"]),
                   "max_weight": sr["position_weight_pct"] / 100,
                   "stop_loss": {"from_entry": sr["stop_loss_from_entry_pct"] / 100,
                                 "trailing_from_high": sr["stop_loss_from_high_pct"] / 100},
                   "trim_above_weight": sr["trim_above_weight_pct"] / 100,
                   "trim_to_weight": sr["trim_to_weight_pct"] / 100, "sector_cap": sr["sector_cap_pct"] / 100,
                   "tax_delay_ranks": sr["ltcg_delay_rank_band"], "tax_delay_days": sr["ltcg_delay_days"],
                   "liquidity_screen": "drop bottom 10% by 6-month average traded value (point-in-time, data up to T)",
                   "universe_source": "niftyindices_press_release_reconstruction",
                   "pit_lag_days": {"annual": None, "quarterly": None,
                                    "note": "no fundamentals are used; quality = NSE quality-list membership in force on T"},
                   "costs_file": "engine/config/costs_tax.json", "slippage_multiplier": 1.0,
                   "risk_free_rate": rf_main, "risk_free_rate_basis": "average over the verdict curve's sessions of "
                   "the point-in-time rate (costs_tax.json risk_free_and_cash_yield; 0 where not sourced)"
                   if callable(rf) else "constant from engine/config/backtest.json",
                   "initial_capital": eng.start_value, "rank_method": base["method"],
                   "quality_mode": "pit", "regime": "nifty50_ema200", "regime_source": eng.regime_source,
                   "regime_detail": regime_detail,
                   # G079 (MB-1b): the label on every window session, so the per-regime table has its series
                   "regime_series": eng.regime_series(win_days), "regime_series_basis": REGIME_SERIES_BASIS,
                   "execution": "next_open", "execution_variants": list(EXECUTIONS),
                   "past_members": "market-data past_members/ (W3.2), point-in-time by Nifty 500 member spans",
                   "cash_yield": bcfg["cash_yield"], "store_first_session": eng.cal[0],
                   "signal_window_years": round(years, 4),
                   "first_signal_note": "Momentum needs 253 sessions of prices; the store starts "
                                        f"{eng.cal[0]}, so the first full ranking is {start}."},
        "benchmarks": bench,
        "benchmarks_long_history": long_history_benchmarks(eng.bench, rf, end=end),
        "benchmark_sessions": bench_extra,
        "variants": variants,
        "flags": sorted(set(flags)),
        "verdict": ver,
        "studies": sections,
        "execution_variants": execution_variants,
        "formula_agreement": agree,
        "live_engine_agreement": live_agree,
        "ranked_universe": ranked,
        "survivorship": survivorship,
        "membership_history": {"file": "engine/config/index_membership_history.json",
                                "anomalies": m.anomalies, "inferred_events": inferred,
                                "size_deviations": sizes, "launches": m.launch,
                                "forward_replay_matches_today": all(m.forward_replay()[k] == m.today[k]
                                                                    for k in index_history.INDEX_KEYS)},
        "data_review": review,
        "model_coverage": model_coverage(),
        "not_testable": {
            "S20_D20_red_flag_lookback": "NOT_TESTABLE_IN_PRICE_BACKTEST: no dated historical red-flag feed exists "
                                         "(SEBI/RBI/IBBI readers started Dec 2026); red-flag exits (D22c) cannot be replayed.",
            "S8_scorecard_resolution": "NOT_TESTABLE_IN_PRICE_BACKTEST: no historical newspaper expert calls exist "
                                       "(the reader starts 9 Dec 2026) and LLM reading of old papers would leak hindsight.",
            "news_variant": "NEWS_VARIANT_NO_HISTORY: news score neutral for every stock on every date.",
        },
        "inputs": inputs, "inputs_sha256": inputs_hash,
        "real_trading_authorized": False,
    }
    if families:
        log("RN-2 walk-forward, grade replay, circuit-hit list")
        report["research_rn2"] = research_extras(eng, S, start, end, d_post["trades"])
        report["research_rn2"]["family8_sector_against"] = family8_block(
            (sections.get("verdict_config") or {}).get("families"))
    # AR-D31 (Check 2, D44 'every trial'): the cumulative trial inventory - this report's distinct runs + every earlier
    # report in --trial-history (identical monthly series once) + the Step 4 floor (only without its file) + the 17
    # algo strategies. Information for the deflated Sharpe; it never changes the verdict above.
    from research import backtest_evidence as be
    hist = be.load_trial_history(trial_history) if trial_history else None
    ti = be.trial_inventory(json.loads(json.dumps(report)), history=hist,     # G067: every algo run when given
                            algo_stats=be.load_algo_stats(algo_stats) if algo_stats else None)
    report["trial_inventory"] = {k: v for k, v in ti.items() if k != "runs"}
    if ti["history"]["flag"]:
        report["flags"] = sorted(set(report["flags"]) | {ti["history"]["flag"]})
    report["report_sha256"] = hashlib.sha256(canon_json(report).encode()).hexdigest()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"backtest_{run_id}.json"
    path.write_text(json.dumps(report, indent=1, sort_keys=True), encoding="utf-8")
    return report, path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--store", required=True)
    ap.add_argument("--out", default=str(ENGINE / "reports"))
    ap.add_argument("--grid", choices=("full", "default"), default="full")
    ap.add_argument("--benchmarks", default=str(ENGINE / "config" / "benchmarks"))
    ap.add_argument("--end", help="last session to use (default: the store's last session)")
    ap.add_argument("--families", action="store_true", help="RN-2: D44 families, walk-forward, grade replay, 6.12 list")
    ap.add_argument("--trial-history", help="AR-D31: folder of every earlier report (branch backtest-log); their "
                                            "distinct runs count in the report's trial_inventory (D44 'every trial')")
    ap.add_argument("--algo-stats", help="G067 (OH-5): an algo_stats.json written since OH-5 (engine/config/algo_stats.json); "
                                         "its every run replaces the flat 17-strategy row of trial_inventory")
    ap.add_argument("--live-ranks", help="03-6: folder of the ranks the live job recorded (branch paper-ledger ranks/)")
    a = ap.parse_args(argv)
    t0 = dt.datetime.now()
    rep, path = run(Path(a.store), Path(a.out), grid=a.grid, bench_dir=Path(a.benchmarks), end=a.end,
                    families=a.families, trial_history=Path(a.trial_history) if a.trial_history else None,
                    algo_stats=Path(a.algo_stats) if a.algo_stats else None,
                    live_ranks=Path(a.live_ranks) if a.live_ranks else None)
    d0 = rep["variants"]["default_50q_50m"]["metrics"]
    print(f"report {path}")
    print(f"report_sha256 {rep['report_sha256']}  inputs_sha256 {rep['inputs_sha256']}")
    print(f"default_50q_50m post-tax CAGR {d0['post_tax']['cagr']}  max DD {d0['post_tax']['max_drawdown']}")
    ti = rep["trial_inventory"]
    print(f"trials {ti['n_trials']} (this report {ti['runs_in_this_report']}, history {ti['runs_from_history']} from "
          f"{len(ti['history']['files'])} files, Step 4 floor {'used' if ti['earlier'][0]['floor_used'] else 'not used'})")
    print(f"VERDICT {rep['verdict']['result']} failed {rep['verdict']['failed_criteria']} "
          f"{rep['verdict']['failed_because']}  flags {len(rep['flags'])}  ({(dt.datetime.now() - t0).seconds}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
