"""Price data for the algo engine (W5): per-symbol OHLCV arrays from the market-data store, the store's own trading
calendar, and the point-in-time eligibility screen used by both the strategy backtest and the daily signals.

Series (engine/universe/store.py layout, branch market-data):
  * signals use the split/bonus-ADJUSTED series adj/<SYM>.csv.gz (open, high, low, close, volume);
  * VWAP = traded_value / volume from the RAW series raw/<SYM>.csv.gz (Jay, 9 Dec 2026), put on the adjusted scale
    with the bar's adj_factor (VWAP_adj = VWAP_raw x adj_factor) so it is comparable with the adjusted open;
  * past Nifty 500 members (W3.2, market-data past_members/raw/ and, when present, past_members/adj/) are loaded
    when that folder exists; without it the run is survivorship-biased and says so (SURVIVORSHIP_BIASED).

Eligibility on day T uses only data up to T (same rules as engine/backtest.py and the live rank model):
  Nifty 500 member on T (engine/index_history.py rebuild, or a fixed list for the live run) -> bar on T ->
  manifest status ok and corporate actions verified -> liquidity screen (bottom 10% by 6-month average traded
  value dropped; engine/universe/liquidity.screen rule) -> no price jump that nothing recorded explains inside the
  253-session lookback (CA_RESIDUAL_ABOVE_12PCT, UNEXPLAINED_MOVE; G034, 07-2, as the live gate; from the jump's own
  close on, never before) -> S4 price-gap gate (more than max_price_gap_sessions_12m
  sessions without a bar in the last 253 store sessions = out) -> not inside a demerger window (W3.4,
  backtest.json demerger_window: 20 sessions before to 20 after each DEMERGER_UNADJUSTED ex-date) and no such ex-date
  inside the 253-session lookback (rule S12).
"""
from __future__ import annotations

import bisect
import datetime as dt
import json
import math
import sys
from pathlib import Path

_ENGINE = Path(__file__).resolve().parents[1]
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))

from decision import prices  # noqa: E402
from decision.prices import SURVEILLANCE_SERIES, GapCounter, cash_adjustments  # noqa: E402  (batch B2: not-traded gap rule; G158; 6A.7)
from universe import ca_overrides, store  # noqa: E402
from universe.backfill import months_back  # noqa: E402

GAP_KEYS = ("series_unresolved_dates", "series_repair_pending", "source_gap_dates")
PAST_MEMBERS = "past_members"


class _Raw:
    """The raw bars of one symbol as decision/prices.cash_adjustments reads them."""

    def __init__(self, bars):
        self.bars = bars

    def raw(self, _sym):
        return self.bars


class Series:
    """One symbol's bars (adjusted for signals, raw for traded value / VWAP)."""

    __slots__ = ("sym", "dates", "pos", "o", "h", "l", "c", "v", "vwap", "raw_dates", "raw_tv", "raw_tv_prefix",
                 "first", "entry", "past_member", "adj_from_raw", "raw_pc", "surveillance", "_cash")

    def __init__(self, sym: str, adj: list[dict], raw: list[dict], entry: dict | None, *, past_member=False,
                 adj_from_raw=False):
        self.sym, self.entry, self.past_member, self.adj_from_raw = sym, entry or {}, past_member, adj_from_raw
        bars = [b for b in adj if b.get("close") and b.get("open") and b.get("high") and b.get("low")]
        self.dates = [b["date"] for b in bars]
        self.pos = {d: i for i, d in enumerate(self.dates)}
        self.o = [float(b["open"]) for b in bars]
        self.h = [float(b["high"]) for b in bars]
        self.l = [float(b["low"]) for b in bars]
        self.c = [float(b["close"]) for b in bars]
        self.v = [float(b.get("volume") or 0.0) for b in bars]
        raw_by = {b["date"]: b for b in raw}
        self.vwap = []
        for b in bars:
            r = raw_by.get(b["date"]) or {}
            tv, vol = r.get("traded_value"), r.get("volume")
            f = b.get("adj_factor") if isinstance(b.get("adj_factor"), (int, float)) else 1.0
            self.vwap.append(float(tv) / float(vol) * float(f) if tv and vol else None)
        self.raw_dates = [b["date"] for b in raw]
        # batch B2: what the not-traded gap rule needs (decision/prices.GapCounter)
        self.raw_pc = [{"date": b["date"], "close": b.get("close"), "prev_close": b.get("prev_close")} for b in raw]
        # 6A.7, P5-4: the days on which its bar was in series BE / BZ (trade-to-trade), as Data.surveillance in backtest.py
        self.surveillance = {b["date"] for b in raw if str(b.get("series") or "").strip().upper() in SURVEILLANCE_SERIES}
        self.raw_tv, pre, tot = [], [0.0], 0.0
        for b in raw:
            tv = b.get("traded_value")
            if tv is None:
                tv = b["close"] * b["volume"] if b.get("close") is not None and b.get("volume") is not None else 0.0
            self.raw_tv.append(tv)
            tot += tv
            pre.append(tot)
        self.raw_tv_prefix = pre
        self.first = raw[0]["date"] if raw else (self.dates[0] if self.dates else None)
        self._cash = None

    @property
    def cash_events(self) -> dict:
        """04-2: the dividend / rights ex-dates of this symbol, read exactly as the model's stop-loss reads them (G158,
        decision/prices.cash_adjustments): {"read": [{ex_date, kind, share, factor}], "unread": [{ex_date, ...}]}."""
        if self._cash is None or self._cash[0] is not self.entry:
            self._cash = (self.entry, cash_adjustments(_Raw(self.raw_pc), self.sym, self.entry))
        return self._cash[1]

    def index_on_or_before(self, day: str) -> int:
        return bisect.bisect_right(self.dates, day) - 1


def trading_calendar(raw_by_sym: dict[str, list[str]], min_share: float = 0.5) -> list[str]:
    """store.trading_calendar on in-memory dates: a date is a session when at least min_share of the symbols whose
    stored range covers it have a bar."""
    counts: dict[str, int] = {}
    spans = []
    for dates in raw_by_sym.values():
        if not dates:
            continue
        spans.append((dates[0], dates[-1]))
        for d in dates:
            counts[d] = counts.get(d, 0) + 1
    starts = sorted(a for a, _ in spans)
    ends = sorted(z for _, z in spans)
    cal = []
    for d in sorted(counts):
        alive = bisect.bisect_right(starts, d) - bisect.bisect_left(ends, d)
        if alive and counts[d] >= min_share * alive:
            cal.append(d)
    return cal


class AlgoData:
    """All series + calendar + eligibility. Build with from_store() (backtest, tests) or from_pricestore()
    (the daily pipeline, which already has the bars cached)."""

    def __init__(self, series: dict[str, Series], manifest: dict, *, sectors: dict | None = None,
                 membership=None, fixed_universe: list[str] | None = None, model: dict | None = None,
                 bcfg: dict | None = None, index_series: dict | None = None, past_members_found: bool = False,
                 calendar_symbols: list[str] | None = None):
        self.series = series
        self.manifest = manifest or {}
        self.sectors = sectors or {}
        self.membership = membership
        self.fixed_universe = sorted(fixed_universe) if fixed_universe is not None else None
        self.model = model or {}
        self.bcfg = bcfg or {}
        self.index = index_series or {}
        self.past_members_found = past_members_found
        cal_syms = calendar_symbols if calendar_symbols is not None else [s for s, x in series.items() if not x.past_member]
        self.calendar = trading_calendar({s: series[s].raw_dates for s in cal_syms if s in series})
        self.cal_pos = {d: i for i, d in enumerate(self.calendar)}
        self.max_gaps = int(self.model.get("max_price_gap_sessions_12m", 5))
        self.lookback = int(self.model.get("lookback_sessions", 253))
        # S4 helper: per symbol, sessions (on/after its first bar) without a bar, minus the sessions proven
        # NOT_TRADED by a bar known on the day (batch B2, 6C-S1 not-traded rule; decision/prices.GapCounter)
        self._gaps = {s: GapCounter(self.calendar, x.pos, x.raw_pc, x.dates[0] if x.dates else None)
                      for s, x in series.items()}
        self._known_gaps = {}
        for s, x in series.items():
            g = {d for k in GAP_KEYS for d in (x.entry.get(k) or [])}
            raw_have = set(x.raw_dates)
            self._known_gaps[s] = sorted(d for d in g if d not in raw_have and d in self.cal_pos)
        dw = (self.bcfg.get("demerger_window") or {})
        self.dem_before, self.dem_after = int(dw.get("sessions_before", 20)), int(dw.get("sessions_after", 20))
        self.demerger_windows = {}
        for s, x in series.items():
            for f in x.entry.get("flags") or []:
                parts = f.split()
                if parts and parts[0] == "DEMERGER_UNADJUSTED" and len(parts) > 1 and self.calendar:
                    ex = parts[1]
                    k = bisect.bisect_left(self.calendar, ex)
                    lo = self.calendar[max(0, k - self.dem_before)]
                    hi_k = k + self.dem_after
                    hi = self.calendar[hi_k] if hi_k < len(self.calendar) else "9999-12-31"
                    self.demerger_windows.setdefault(s, []).append({"ex_date": ex, "from": lo, "to": hi})
        # audit #2 B1 (rule S12): an unadjusted demerger date is such a jump too - past its 20-session window the averages and
        # returns still held the prices from before it for 232 sessions; the rank model leaves the stock out for all 253
        self.jump_dates = {s: sorted({*prices.residual_dates(x.entry), *prices.demerger_dates(x.entry)}) for s, x in series.items()}
        self.past_members_skipped: list[dict] = []
        self._liq_cache: dict[str, dict] = {}
        self._elig_cache: dict[str, dict] = {}

    # ---------------------------------------------------------------- construction
    @classmethod
    def from_store(cls, root, *, symbols=None, sectors=None, membership=None, fixed_universe=None, model=None,
                   bcfg=None, bench: dict | None = None, past_members: bool = True):
        root = Path(root)
        mf = root / "manifest.json"
        if not mf.exists():
            raise FileNotFoundError(f"no market-data store at {root} (manifest.json missing)")
        manifest = json.loads(mf.read_text(encoding="utf-8"))
        # 03-5, 07-2: a jump the series review CLEARED is a real move - as PriceStore.entry reads the store
        done = {(s, f"{prices.RESIDUAL_FLAG} {d}") for s, d in prices.cleared_residuals()} | \
            {(s, f"{ca_overrides.UNEXPLAINED_MOVE} {d}") for s, d in ca_overrides.cleared_moves()}

        def reviewed(sym, e):
            return {**e, "flags": [f for f in e.get("flags") or [] if (sym, f) not in done]} if e else e
        ent = {s: reviewed(s, e) for s, e in (manifest.get("symbols") or {}).items()}
        syms = sorted(symbols if symbols is not None else ent)
        series = {}
        for s in syms:
            adj = store.read_bars(store.adj_path(root, s))
            raw = store.read_bars(store.raw_path(root, s))
            if adj:
                series[s] = Series(s, adj, raw, ent.get(s))
        found = False
        self_skips: list[dict] = []
        pm = root / PAST_MEMBERS
        if past_members and (pm / "raw").is_dir():
            found = True
            pman = {}
            if (pm / "manifest.json").exists():
                pman = (json.loads((pm / "manifest.json").read_text(encoding="utf-8")).get("symbols") or {})
            for p in sorted((pm / "raw").glob("*.csv.gz")):
                s = store.unslug(p.name[: -len(".csv.gz")])
                if s in series:
                    continue
                ap = pm / "adj" / p.name
                e = dict(reviewed(s, pman.get(s)) or {})
                pm_status = e.get("status")
                skipped = None
                if pm_status not in ("OK", "PARTIAL"):
                    skipped = f"status {pm_status}"
                elif not ap.exists():          # factors unverified: past_members.py writes no adj file
                    skipped = "no adj file (corporate actions unverified)"
                if skipped:
                    self_skips.append({"symbol": s, "reason": skipped})
                    continue
                raw, adj = store.read_bars(p), store.read_bars(ap)
                if adj:
                    # past_members/manifest.json status OK / PARTIAL -> usable ("ok"); PARTIAL is counted and
                    # labelled. Its series_unresolved_dates are known source gaps like the live store's.
                    e["past_member_status"], e["status"] = pm_status, "ok"
                    series[s] = Series(s, adj, raw, e, past_member=True)
        idx = {}
        for name in ("Nifty 500", "Nifty 50"):
            bars = [b for b in store.read_bars(store.index_path(root, name)) if b.get("close")]
            idx[name] = {"dates": [b["date"] for b in bars], "close": [float(b["close"]) for b in bars],
                         "source": "market-data store index/ (NSE MCP get_index_history, price index)",
                         "kind": "PRICE"}
        idx = merge_benchmarks(idx, bench)
        obj = cls(series, manifest, sectors=sectors, membership=membership, fixed_universe=fixed_universe,
                  model=model, bcfg=bcfg, index_series=idx, past_members_found=found,
                  calendar_symbols=[s for s in syms if s in series])
        obj.past_members_skipped = self_skips
        return obj

    @classmethod
    def from_pricestore(cls, ps, symbols, *, sectors=None, model=None, bcfg=None, bench=None, universe=None):
        """symbols: everything to load (universe + tracked open signals); universe: the member list used for the
        liquidity screen (default: symbols)."""
        series = {}
        for s in sorted(symbols):
            adj = ps.adj(s)
            if adj:
                series[s] = Series(s, adj, ps.raw(s), ps.entry(s))
        idx = {}
        for name in ("Nifty 500", "Nifty 50"):
            bars = [b for b in ps.index(name) if b.get("close")]
            idx[name] = {"dates": [b["date"] for b in bars], "close": [float(b["close"]) for b in bars],
                         "source": "market-data store index/ (NSE MCP get_index_history, price index)",
                         "kind": "PRICE"}
        idx = merge_benchmarks(idx, bench)
        return cls(series, ps.manifest, sectors=sectors, fixed_universe=list(universe or symbols), model=model,
                   bcfg=bcfg, index_series=idx)

    # ---------------------------------------------------------------- helpers
    def members(self, day: str) -> list[str]:
        if self.fixed_universe is not None:
            return self.fixed_universe
        if self.membership is None:
            return sorted(self.series)
        return sorted(self.membership.members("nifty500", day) or ())

    def in_demerger_window(self, s: str, day: str) -> dict | None:
        for w in self.demerger_windows.get(s) or ():
            if w["from"] <= day <= w["to"]:
                return w
        return None

    def in_surveillance(self, s: str, day: str) -> bool:
        """6A.7 (audit 1, P5-4): was the stock in series BE or BZ on `day`? Then it may signal, but is never bought."""
        x = self.series.get(s)
        return x is not None and day in x.surveillance

    def gaps_in_lookback(self, s: str, day: str) -> int:
        g = self._gaps.get(s)
        return g.count(day, self.lookback) if g else self.lookback

    def jump_in_lookback(self, s: str, day: str) -> bool:
        ds = self.jump_dates.get(s)
        if not ds:
            return False
        k = bisect.bisect_right(self.calendar, day)
        lo = self.calendar[max(0, k - self.lookback)] if k else day
        return any(lo <= d <= day for d in ds)

    def liquidity(self, day: str) -> dict:
        """engine/universe/liquidity.screen rule on data up to `day` for the members of `day`:
        {sym: {"status": KEEP|DROP_BOTTOM_10PCT|LIQUIDITY_DATA_MISSING, "rank": int|None}}."""
        if day in self._liq_cache:
            return self._liq_cache[day]
        start = months_back(dt.date.fromisoformat(day), 6).isoformat()
        lo, hi = bisect.bisect_right(self.calendar, start), bisect.bisect_right(self.calendar, day)
        window = self.calendar[lo:hi]
        figs, out = {}, {}
        for s in self.members(day):
            x = self.series.get(s)
            if x is None or not x.raw_dates:
                out[s] = {"status": "LIQUIDITY_DATA_MISSING", "rank": None}
                continue
            a, b = bisect.bisect_right(x.raw_dates, start), bisect.bisect_right(x.raw_dates, day)
            if b <= a:
                out[s] = {"status": "LIQUIDITY_DATA_MISSING", "rank": None}
                continue
            w0 = bisect.bisect_left(window, x.first) if window else 0
            span = len(window) - w0
            kg = self._known_gaps.get(s) or []
            if kg:
                n_ex = bisect.bisect_right(kg, day) - bisect.bisect_right(kg, start)
                n_ex -= sum(1 for g in kg if start < g < x.first)      # before the first bar: not in the span anyway
                span -= n_ex
            if span <= 0:
                out[s] = {"status": "LIQUIDITY_DATA_MISSING", "rank": None}
                continue
            figs[s] = (x.raw_tv_prefix[b] - x.raw_tv_prefix[a]) / span
        ranked = sorted(figs, key=lambda q: (-figs[q], q))
        n_drop = math.ceil(0.10 * len(ranked)) if ranked else 0
        for i, s in enumerate(ranked, start=1):
            out[s] = {"status": "DROP_BOTTOM_10PCT" if i > len(ranked) - n_drop else "KEEP", "rank": i}
        self._liq_cache[day] = out
        return out

    def eligible(self, day: str) -> dict[str, int]:
        """{symbol: bar index of `day`} for every symbol that passes the screen on `day` (module docstring)."""
        if day in self._elig_cache:
            return self._elig_cache[day]
        liq = self.liquidity(day)
        out = {}
        for s in self.members(day):
            x = self.series.get(s)
            if x is None:
                continue
            i = x.pos.get(day)
            if i is None:
                continue
            e = x.entry
            if e.get("status") not in (None, "ok") or "CORPORATE_ACTIONS_UNVERIFIED" in (e.get("flags") or []):
                continue
            if (liq.get(s) or {}).get("status") != "KEEP":
                continue
            if self.gaps_in_lookback(s, day) > self.max_gaps:
                continue
            if self.in_demerger_window(s, day) or self.jump_in_lookback(s, day):
                continue
            out[s] = i
        self._elig_cache[day] = out
        return out

    def liquidity_bucket(self, s: str, day: str) -> str:
        """rules.liquidity_bucket: top_100 for liquidity rank <= 100, else rank_101_200 (also ranks 201-500)."""
        r = (self.liquidity(day).get(s) or {}).get("rank")
        return "top_100" if isinstance(r, int) and r <= 100 else "rank_101_200"

    def index_close(self, name: str, day: str, back: int = 0):
        """Close of index `name` `back` index sessions before its last bar on/before `day`; None if unknown."""
        ix = self.index.get(name) or {}
        d = ix.get("dates") or []
        k = bisect.bisect_right(d, day) - 1 - back
        return ix["close"][k] if 0 <= k < len(d) else None


BENCH_NAMES = {"NIFTY 50": "Nifty 50", "NIFTY 500": "Nifty 500", "NIFTY200 MOMENTUM 30": "Nifty200 Momentum 30",
               "NIFTY200 QUALITY 30": "NIFTY200 Quality 30"}


def load_benchmark_dir(folder) -> dict:
    """engine/config/benchmarks/ (W3.3, niftyindices.com) -> {"TRI": {INDEX: {"points": {date: level}}}, "PRICE": ...,
    "problems": [...], "weekend_sessions": [...], "manifest_sha256"}. Reads the W3b manifest ("files": {name: {index_name,
    kind, sha256, ...}}); every file's sha256 must match the manifest or it is not used (listed in problems). A manifest
    in the Step 4 format ("files": [...]) goes through backtest.load_benchmarks."""
    import csv
    import hashlib
    folder = Path(folder)
    out = {"TRI": {}, "PRICE": {}, "problems": [], "weekend_sessions": [], "manifest_sha256": None,
           "source": None}
    mp = folder / "manifest.json"
    if not mp.exists():
        out["problems"].append("no benchmark manifest")
        return out
    raw = mp.read_bytes()
    out["manifest_sha256"] = hashlib.sha256(raw).hexdigest()
    man = json.loads(raw.decode("utf-8"))
    files = man.get("files")
    if isinstance(files, list):
        import backtest as bt
        return {**bt.load_benchmarks(folder), "weekend_sessions": []}
    out["source"] = man.get("page") or man.get("source")
    out["weekend_sessions"] = list(((man.get("validation") or {}).get("weekend_sessions_consistent") or {})
                                   .get("sessions") or [])
    refused_primary = set()          # MB-4b: (kind, index) whose 5-year (non-long) file was refused
    for name, f in (files or {}).items():
        p = folder / name
        f_kind = "TRI" if "TRI" in str((f or {}).get("kind", "")).upper() else "PRICE"
        f_idx = str((f or {}).get("index_name", "")).upper()
        try:
            if not p.exists():
                raise ValueError("file missing")
            if hashlib.sha256(p.read_bytes()).hexdigest() != f.get("sha256"):
                raise ValueError("sha256 differs from the manifest")
            kind = "TRI" if "TRI" in str(f.get("kind", "")).upper() else "PRICE"
            col = "tri" if kind == "TRI" else "close"
            pts = {}
            with open(p, encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh):
                    v = float(r[col])
                    if not math.isfinite(v) or v <= 0:
                        raise ValueError("non-positive level")
                    pts[r["date"]] = v
            idx = str(f.get("index_name", "")).upper()
            book = out[kind].get(idx)
            if book is None:
                out[kind][idx] = {"points": pts, "file": name, "sha256": f.get("sha256"),
                                  "files": [{"file": name, "sha256": f.get("sha256")}]}
                continue
            # G051 reading (MB-2): a second file for the same index (e.g. the long-history TRI next to the 5-year
            # one) is MERGED, never overwrites; overlapping dates must agree within 0.01% or the file is refused
            bad = [d for d, v in pts.items() if d in book["points"] and abs(book["points"][d] / v - 1) > 1e-4]
            if bad:
                raise ValueError(f"overlapping date {bad[0]} disagrees with {book['file']}")
            book["points"] = dict(sorted({**book["points"], **pts}.items()))
            book["files"].append({"file": name, "sha256": f.get("sha256")})
        except (ValueError, KeyError, OSError) as e:
            out["problems"].append(f"{name}: {e}")
            if (f or {}).get("history") != "long":
                refused_primary.add((f_kind, f_idx))
    # MB-4b: a long-history file only ADDS history to its index's 5-year file (the one the weekly refresh extends);
    # when that file is refused the index is not used at all - never on the long file alone (it stops where its probe
    # run ended). A refused long file only drops itself (problem listed); the 5-year file stays in use.
    for kind, idx in sorted(refused_primary):
        if out[kind].pop(idx, None) is not None:
            out["problems"].append(f"{idx}: its 5-year file was refused, so its long-history file is not used alone")
    return out


def merge_benchmarks(idx: dict, bench: dict | None) -> dict:
    """Prefer an official niftyindices file from engine/config/benchmarks/ where it exists: PRICE 'NIFTY 50' /
    'NIFTY 500' fill the dates before the store's index history (store from where the file ends). TRI files are kept
    apart as '<name> TRI' (performance comparison only)."""
    out = {k: dict(v) for k, v in idx.items()}
    if not bench:
        return out
    for key, name in BENCH_NAMES.items():
        pts = ((bench.get("PRICE") or {}).get(key) or {}).get("points") or {}
        if pts:
            merged = dict(sorted(pts.items()))
            last = max(merged)
            cur = out.get(name) or {"dates": [], "close": []}
            for d, c in zip(cur["dates"], cur["close"]):
                if d > last:
                    merged[d] = c
            out[name] = {"dates": sorted(merged), "close": [merged[d] for d in sorted(merged)],
                         "source": "niftyindices.com PRICE file (engine/config/benchmarks) + market-data store",
                         "kind": "PRICE"}
        tri = ((bench.get("TRI") or {}).get(key) or {}).get("points") or {}
        if tri:
            out[name + " TRI"] = {"dates": sorted(tri), "close": [tri[d] for d in sorted(tri)],
                                  "source": "niftyindices.com TRI file (engine/config/benchmarks)", "kind": "TRI"}
    return out
