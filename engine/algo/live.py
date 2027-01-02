"""The daily run's latest.json `algo` section (schema 2.1, additive) and open-signal tracking (W5).

What it publishes (no quantity, no personal data - the browser sizes the order from Jay's private profile):
  strategies[]   every strategy of engine/config/algo.json with its status (ACTIVE / INFORMATION_ONLY from
                 engine/config/algo_stats.json, design choice 9 Dec 2026), its rules, its backtest stats and its R1
                 evidence numbers (G067: t-stat, deflated Sharpe, placebo percentile, bootstrap range, label - shown,
                 information only, never a change of status)
  signals[]      today's signals at the close of data_asof: symbol, strategy, side BUY | EXIT, status, actionable,
                 blocked_by, entry rule ("at next open"), stop-loss, target / trailing rule, risk per share, the
                 sizing rule, reasons and the stats reference
  open_signals[] every actionable BUY signal of an ACTIVE strategy still being tracked, each with its own stop, also a second
                 one of the same strategy on the same stock (LA05-1): VALID until the close hits the
                 stop (STOPPED), the target (TARGET_HIT), a signal reversal (EXITED) or the time exit (EXPIRED);
                 a next open at or below the signal's own stop is no entry: state CANCELLED, reason
                 AT_OR_BELOW_STOP (AS-46; shown on the page as STOPPED with that reason);
                 an unadjusted demerger ex-date inside the window ends tracking as DEMERGER_UNADJUSTED (G125);
                 a split / bonus moves the stored levels with the store's own factor, and a factor that is not
                 known shows DATA (blocked_by DATA_CHECK): no stop or exit decided until it is (04-1); a dividend
                 or rights ex-date lowers the levels by the payout as the model's stop-loss does (G158, 04-2)
  exit_signals[] the newest exit signal of an ACTIVE exit rule on each stock, for 250 sessions: a holding marked as an algo
                 position and bought on or before that day keeps its SELL until it is sold (LA05-2)
The evening run also tracks the signals that the list before it showed as actionable and no evening run had taken up (LA05-3:
a strategy can pass its mark in the weekly test, or a stop on new buys can end, between an evening and the next morning).
An evening run that did not happen is caught up from the stored closes on the next run (04-4): its signals are
tracked with late = true (blocked_by LATE_SIGNAL - never an entry) and booked in the sub-ledgers marked late.
Hard rules (validator-checked): a BUY is actionable only for an ACTIVE strategy with regime RISK_ON, no
freshness.no_new_buys, not paused, no red flag (SUSPECTED or CONFIRMED) on the stock and no EXIT signal of an ACTIVE
strategy on it at the same close (ALGO_EXIT_ACTIVE, Dec25, 04-5); otherwise its status stays
and blocked_by says why. Persistence: the evening run (--persist) writes paper-ledger algo/open_signals.json; the
morning run reads it, never writes it, and adds the morning's red-flag blocks. A failure here never stops the run:
the section becomes status NOT_AVAILABLE with the reason (fail closed: nothing actionable).
"""
from __future__ import annotations

import json
from pathlib import Path

from . import rebase as RB
from . import subledger as SL
from .data import AlgoData
from .signals import SignalEngine

ENGINE = Path(__file__).resolve().parents[1]
CONFIG = ENGINE / "config" / "algo.json"
STATS = ENGINE / "config" / "algo_stats.json"
# batch B2 (BT-06): the weekly algo-stats job (.github/workflows/algo_stats.yml, Saturday) refreshes the stats; stats
# whose window ends more than this many calendar days before the signal date are STALE: every strategy is shown
# "Information only" (reason STATS_STALE) until the job runs again (one missed Saturday run + slack).
STATS_STALE_DAYS = 10


def stats_staleness(stats: dict | None, asof: str | None) -> dict:
    """-> {"stale": bool, "age_days": int | None, "window_to": str | None, "limit_days": int, "label": str | None}.
    No stats or no asof = not judged here (the section is NOT_AVAILABLE or carries NO_STATS). LA05-9: statistics that do not say
    where their window ends, or whose end lies more than the same limit after the signal day, are not known to be fresh: stale."""
    to = ((stats or {}).get("data_window") or {}).get("to")
    out = {"stale": False, "age_days": None, "window_to": to, "limit_days": STATS_STALE_DAYS, "label": None}
    if not stats or not asof:
        return out
    import datetime as _dt
    try:
        out["age_days"] = age = (_dt.date.fromisoformat(str(asof)[:10]) - _dt.date.fromisoformat(str(to)[:10])).days
    except ValueError:
        age = None
    if age is None or abs(age) > STATS_STALE_DAYS:
        out["stale"] = True
        what = ("the strategy statistics do not say on which day their window ends" if age is None else
                f"the strategy statistics end {to}, {abs(age)} days {'before' if age > 0 else 'after'} {asof} (limit {STATS_STALE_DAYS})")
        out["label"] = f"STATS_STALE: {what}; every strategy is Information only until the weekly algo-stats job runs"
    return out


OPEN_FILE = "algo/open_signals.json"
OPEN_SCHEMA = "algo-open-signals-1.0"
SUBLEDGER_FILE = SL.FILE                      # RN-3 (G068): paper-ledger algo/subledgers.json, evening run only
STAT_KEYS_BUY = ("trades", "win_rate_pct", "avg_win_pct", "avg_loss_pct", "profit_factor", "expectancy_inr",
                 "expectancy_pct", "trades_per_year", "exposure_pct", "cagr_pct_pre_tax", "cagr_pct_post_tax",
                 "max_drawdown_pct_post_tax", "tax_paid_inr", "losing_streak")
STAT_KEYS_EXIT = ("events", "mean_fwd_return_pct", "mean_universe_pct", "mean_excess_pct", "share_below_universe_pct",
                  "horizon_sessions")
CLOSED_KEEP_SESSIONS = 10                     # open_signals: a closed signal is listed in full for this many sessions
# audit 1 (P5-2): after them it stays in closed_signals, in short, so that a holding marked with algo_strategy that was not
# sold yet keeps its SELL. A newer signal of the same strategy does not take it away: the exit belongs to the shares bought.
CLOSED_SHORT_SESSIONS = 250
CLOSED_SHORT_KEYS = ("symbol", "strategy", "state", "signal_at", "since")
EXIT_KEYS = ("symbol", "strategy", "since")   # exit_signals (LA05-2): stock, exit rule, close of the signal; kept as long as a closed signal
# Decision 4 (batch 6A.3): the user-facing label of each internal status. The value stays "ACTIVE" in the file
# (schema 2.1 enum); every page and text shows the label.
STATUS_LABELS = {"ACTIVE": "Passed screen (not proven)", "INFORMATION_ONLY": "Information only"}
STATE_TERM = {"STOPPED", "TARGET_HIT", "EXITED", "EXPIRED"}


def load_ledger_file(path, schema: str) -> tuple[dict | None, str | None]:
    """audit 1 (P5-3): (document, None); (None, None) only when there is no file yet; (None, why) for a damaged one, which
    is never taken for an empty one and never written over."""
    p = Path(path)
    if not p.exists():
        return None, None
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return None, f"{p.name} not readable ({type(e).__name__})"
    if not isinstance(doc, dict) or doc.get("schema") != schema:
        return None, f"{p.name} is not a file of schema {schema}"
    return doc, None


def load_ledger_files(ledger_dir) -> tuple[dict | None, str | None, dict | None, str | None]:
    """(open_signals document, why not, paper books document, why not). LA05-8: the evening run writes both files together, so one of
    them alone means that the other was lost: damaged, not "no file yet". Neither = a first run."""
    (o, o_why), (s, s_why) = (load_ledger_file(Path(ledger_dir) / f, k) for f, k in ((OPEN_FILE, OPEN_SCHEMA), (SUBLEDGER_FILE, SL.SCHEMA)))
    if o is None and o_why is None and (s or s_why):
        o_why = f"{Path(OPEN_FILE).name} is gone ({Path(SUBLEDGER_FILE).name} is there)"
    elif s is None and s_why is None and (o or o_why):
        s_why = f"{Path(SUBLEDGER_FILE).name} is gone ({Path(OPEN_FILE).name} is there)"
    return o, o_why, s, s_why


def kept_exits(prev: list[dict], rows: list[dict], cal: list[str], asof: str) -> list[dict]:
    """LA05-2: [{symbol, strategy, since}] = the newest exit signal of an ACTIVE exit rule on each stock, not older than
    CLOSED_SHORT_SESSIONS. The newest is enough: who bought on or before an older one bought before the newest too. prev = the list
    of the run before; rows = signal rows (any day, any list)."""
    n = sum(1 for d in cal if d <= asof)
    cut = cal[max(0, n - CLOSED_SHORT_SESSIONS)] if cal else asof
    new = [{"symbol": r["symbol"], "strategy": r["strategy"], "since": r["signal_at"]} for r in rows
           if r.get("side") == "EXIT" and r.get("status") == "ACTIVE"]
    best: dict = {}
    for r in sorted([{k: r.get(k) for k in EXIT_KEYS} for r in prev] + new, key=lambda r: r["strategy"]):
        if cut <= r["since"] <= asof and (r["symbol"] not in best or r["since"] > best[r["symbol"]]["since"]):
            best[r["symbol"]] = r
    return [best[s] for s in sorted(best)]


def add_exits(section: dict, side: dict, rows: list[dict], cal: list[str]) -> None:
    """More exit rows of this close (the stocks outside the liquidity screen, 04-6) into the kept list, on the page and in the file."""
    if (section.get("open_signals_status") or {}).get("status") != "ok":
        return
    section["exit_signals"] = kept_exits(section["exit_signals"], rows, cal, section["asof"])
    if OPEN_FILE in side:
        side[OPEN_FILE]["exits"] = section["exit_signals"]


def tracked_symbols(ledger_dir) -> tuple[set[str], list[str]]:
    """audit 1 (P5-1): (the shares whose prices the tracker and the paper books still need, why a file was not read), under
    the names in the files. The price job fetches them also when they are not in the universe file any more."""
    o, o_why, s, s_why = load_ledger_files(ledger_dir)
    return ({q.get("symbol") for q in (o or {}).get("open") or []} | SL.symbols(s)) - {None}, [w for w in (o_why, s_why) if w]


def load_json(path, default=None):
    p = Path(path)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def _r(x, n=2):
    return None if x is None else round(float(x), n)


BASIS = {"trades": "after costs, pre-tax", "cagr_pct_pre_tax": "pre-tax, after costs",
         "cagr_pct_post_tax": "post-tax, after costs", "max_drawdown_pct_post_tax": "post-tax, after costs",
         "last_12m_return_pct": "pre-tax, after costs, with the interest on idle cash",
         "last_12m_without_interest_pct": "pre-tax, after costs, without the interest on idle cash: the figure the 12-month mark reads (D273)",
         "excess_return_pct": "pre-tax, after costs",
         "excess_return_pct_post_tax": "post-tax, after costs",
         "exit": "event study on prices: no costs, no tax (nothing is traded)"}


BASIS_VIEW_BUY = {k: BASIS[k] for k in ("trades", "cagr_pct_pre_tax", "cagr_pct_post_tax", "max_drawdown_pct_post_tax",
 "last_12m_return_pct", "last_12m_without_interest_pct",
                                         "excess_return_pct", "excess_return_pct_post_tax")}


def _post_tax_excess(v: dict, doc: dict | None) -> tuple[float | None, str | None]:
    """excess_return_pct_post_tax of a BUY strategy (batch 6A.5), exact or missing (G127, AR-A07):
      1. the stats file's own field (runs after 6A);
      2. else the file's post-tax comparison vs_benchmark_post_tax.excess_return_pct (the same number, same window
         and sessions as the field);
      3. else worked out from the file's own numbers ONLY when the pre-tax comparison spans exactly the stats window
         (same first and last session): end_value_inr_post_tax / the post-tax curve's first value - 1 minus
         vs_benchmark.index_return_pct; the first value is start_value_inr_post_tax, or capital_inr in a file without
         it (the curve starts at capital: no fill and no interest on the first session).
    Otherwise None (missing, never a guess: an end value at the window end over a comparison that ends earlier gave
    -2.5223 for ma_cross_20_50 against the file's own -3.6947 on the 13 Dec record)."""
    if isinstance(v.get("excess_return_pct_post_tax"), (int, float)):
        return v["excess_return_pct_post_tax"], "algo_stats.json excess_return_pct_post_tax"
    vp = v.get("vs_benchmark_post_tax") or {}
    if vp.get("status") == "OK" and isinstance(vp.get("excess_return_pct"), (int, float)):
        return vp["excess_return_pct"], "algo_stats.json vs_benchmark_post_tax.excess_return_pct"
    vb, dw = v.get("vs_benchmark") or {}, (doc or {}).get("data_window") or {}
    start = v.get("start_value_inr_post_tax")
    if not isinstance(start, (int, float)):
        start = (doc or {}).get("capital_inr")
    end, idx = v.get("end_value_inr_post_tax"), vb.get("index_return_pct")
    if vb.get("status") != "OK" or not vb.get("covers_whole_window") or vb.get("from") != dw.get("from") \
            or vb.get("to") != dw.get("to") or not isinstance(start, (int, float)) or start <= 0 \
            or not isinstance(end, (int, float)) or not isinstance(idx, (int, float)):
        return None, None
    return (round(100 * (end / start - 1) - idx, 4),
            "derived from algo_stats.json: end_value_inr_post_tax / the post-tax curve's first value - 1 minus "
            "vs_benchmark.index_return_pct (comparison = the whole stats window)")


EVIDENCE_KEYS = ("status", "label", "effect", "basis", "months", "years", "t_stat", "t_needed", "dsr",
                 "sharpe_per_month", "sr0", "n_trials", "placebo_percentile", "placebo_runs", "placebo_pass_share_pct",
                 "bootstrap_range_yearly_excess", "mean_excess_annual", "years_beaten_share", "max_single_year_share",
                 "min_track_record_years", "tier", "tests", "reason")


def _evidence_view(rec: dict | None, doc: dict | None = None) -> dict | None:
    """G067 (OH-5): the R1 evidence numbers of one strategy for latest.json algo.strategies[].evidence (the stats
    file's evidence block without the placebo values and the per-year rows). Information only: R1 failing any test
    = information only; the row's status is the activation rule's, never this label. None for a stats file written
    before OH-5 (missing, never a stand-in)."""
    e = (rec or {}).get("evidence")
    if not isinstance(e, dict):
        return None
    out = {k: e.get(k) for k in EVIDENCE_KEYS}
    pl = ((doc or {}).get("evidence") or {}).get("placebos") or {}
    out["placebos_reused_from_cache"] = pl.get("reused_from_cache")
    out["source"] = f"engine/config/algo_stats.json strategies.<id>.evidence (run {(doc or {}).get('run_date') or 'n/a'})"
    return out


def _stats_view(rec: dict | None, variant: str, side: str, doc: dict | None = None) -> dict | None:
    if not rec or not rec.get(variant):
        return None
    v = rec[variant]
    keys = STAT_KEYS_BUY if side == "BUY" else STAT_KEYS_EXIT
    out = {k: v.get(k) for k in keys}
    l12 = v.get("last_12m") or {}
    out["last_12m_return_pct" if side == "BUY" else "last_12m_mean_excess_pct"] = (
        l12.get("net_return_pct") if side == "BUY" else l12.get("mean_excess_pct"))
    if side == "BUY":
        out["last_12m_without_interest_pct"] = l12.get("net_return_without_interest_pct")       # LA05-4; None for an older stats file
        for key in ("vs_benchmark", "vs_nifty500_price"):
            vb = v.get(key) or {}
            out[key] = {k: vb.get(k) for k in ("index", "kind", "from", "to", "strategy_return_pct",
                                               "index_return_pct", "excess_return_pct", "strategy_cagr_pct",
                                               "index_cagr_pct")}
            out[key]["basis"] = vb.get("basis") or BASIS["excess_return_pct"]
        out["excess_return_pct_post_tax"], out["excess_post_tax_source"] = _post_tax_excess(v, doc)
        out["basis"] = dict(BASIS_VIEW_BUY)
    else:
        # batch 6A.5: the EXIT strategies' own numbers - events, mean 20-session relative return, last 12 months,
        # sample count, and whether the sample reaches the activation minimum ("too few events" below it)
        rule_min = ((doc or {}).get("activation") or {}).get("exit_min_events")
        mn = v.get("min_events") if isinstance(v.get("min_events"), int) else rule_min
        n, n12 = v.get("events"), l12.get("events")
        out["last_12m_events"] = n12
        out["min_events"] = mn
        out["enough_events"] = (n >= mn) if isinstance(n, int) and isinstance(mn, int) else None
        out["last_12m_enough_events"] = (n12 >= mn) if isinstance(n12, int) and isinstance(mn, int) else None
        out["basis"] = v.get("basis") or BASIS["exit"]
    return out


def stop_text(stop: dict) -> str | None:
    """The initial stop rule in words, one text per type of strategies.stop_level (AS-40: the two Turtle types too)."""
    if stop.get("type") == "max_of":
        return "the higher of: " + "; ".join(str(stop_text(q)) for q in stop.get("rules") or ())
    return {"atr": f"close - {stop.get('mult')} x ATR(14)", "swing_low": f"lowest low of the last {stop.get('lookback')} sessions",
            "day_low": "the signal day's low", "gap_fill": "the close before the gap (gap filled)",
            "channel_low": f"lowest low of the {stop.get('lookback', 20)} sessions before the signal day"}.get(stop.get("type"))


def rules_summary(st: dict) -> dict:
    tr = st.get("trailing") or {}
    tg = st.get("target") or {}
    return {"entry": st["entry"], "price_rule": "at next open" if st.get("price_rule") == "next_open" else st.get("price_rule"),
            "stop": stop_text(st.get("stop") or {}), "target": f"close + {tg['r']} x risk per share" if tg.get("type") == "r_multiple" else None,
            "trailing": f"highest close since entry - {tr['mult']} x ATR(14)" if tr.get("type") == "atr_from_highest_close" else None,
            "time_exit_sessions": st.get("time_exit_sessions"), "exit": st["exit"], "check": st.get("check"),
            "max_positions": st.get("max_positions")}


def trailing_text(st: dict) -> str | None:
    tr = st.get("trailing") or {}
    parts = []
    if tr.get("type") == "atr_from_highest_close":
        parts.append(f"trailing stop = highest close since entry - {tr['mult']} x ATR(14)")
    if st.get("time_exit_sessions"):
        parts.append(f"time exit after {st['time_exit_sessions']} sessions")
    parts.append("exit: " + st["exit"])
    return "; ".join(parts)


def _f2(v):
    return "n/a" if v is None else f"{float(v):,.2f}"


def blocks_for(sym: str, *, regime_state: str, no_new_buys: bool, paused: bool, flags: dict, extra: dict) -> list[str]:
    out = []
    if regime_state != "RISK_ON":
        out.append("REGIME_" + (regime_state or "UNKNOWN"))
    if paused:
        out.append("PAUSED")
    if no_new_buys:
        out.append("NO_NEW_BUYS")
    lvl = flags.get(sym)
    if lvl:
        out.append("RED_FLAG_" + ("CONFIRMED" if lvl == "CONFIRMED" else "SUSPECTED"))
    out += list(extra.get(sym) or ())
    return sorted(set(out))


def _signal_row(h: dict, st: dict, status: str, *, asof, blocked, label, stats_date) -> dict:
    side = st["side"]
    close = h["close"]
    row = {"symbol": h["symbol"], "strategy": st["id"], "strategy_name": st["name"], "side": side,
           "status": status, "signal_at": asof, "reference_close": _r(close, 4),
           "entry_rule": "at next open" if st.get("price_rule") == "next_open" else st.get("price_rule"),
           "entry_price": None,
           "reasons": [str(r) for r in h.get("reasons") or []],
           "stats_ref": f"engine/config/algo_stats.json strategies.{st['id']}.next_open (run {stats_date or 'n/a'})",
           "source": f"{label} market-data store, split/bonus-adjusted close of {asof}",
           "real_trading_authorized": False}
    if side == "BUY":
        stop = h["stop"]
        rps = close - stop
        row.update(stop_loss=_r(stop, 2), target=_r(h.get("target"), 2), trailing_rule=trailing_text(st),
                   risk_per_share=_r(rps, 2), risk_pct_of_close=_r(100 * rps / close, 3),
                   sizing_rule="quantity = floor(capital x risk % / risk_per_share), capped at max position weight; "
                               "computed in your browser from your private profile",
                   regime_ok="REGIME_RISK_OFF" not in blocked and "REGIME_UNKNOWN" not in blocked,
                   red_flag_block=any(b.startswith("RED_FLAG_") for b in blocked),
                   blocked_by=blocked, actionable=status == "ACTIVE" and not blocked)
    else:
        row.update(stop_loss=None, target=None, trailing_rule=None, risk_per_share=None, risk_pct_of_close=None,
                   sizing_rule=None, regime_ok=None, red_flag_block=False,
                   blocked_by=["PAUSED"] if "PAUSED" in blocked else [],
                   actionable=status == "ACTIVE" and "PAUSED" not in blocked)
    return row


# audit 1 (P5-7): the stop and the target are kept in full, as in the backtest and the paper books; open_row rounds them
LEVELS_FULL, LEVELS_4 = ("stop_loss", "effective_stop", "raised_stop", "target"), ("entry_ref", "last_close", "high_close")


def _scale(o: dict, k: float, note: str) -> None:
    """04-1: every stored rupee level of a tracked signal x k; the note tells Jay why his numbers moved."""
    for f in LEVELS_FULL + LEVELS_4:
        if o.get(f) is not None:
            o[f] = o[f] * k if f in LEVELS_FULL else _r(o[f] * k, 4)
    o["state_reason"] = "; ".join(t for t in (o.get("state_reason"), note) if t)


def update_open(prev: list[dict], eng: SignalEngine, strats: dict, asof: str) -> tuple[list[dict], list[dict]]:
    """Walk each VALID tracked signal forward through every store session after its last_date up to asof.
    -> (still open, newly closed). Idempotent: a signal already at asof is not touched again."""
    keep, closed = [], []
    cal = eng.d.calendar
    for o in prev:
        o = dict(o)
        st = strats.get(o["strategy"])
        x = eng.d.series.get(o["symbol"])
        if o.get("state") != "VALID":
            closed.append(o)
            continue
        if st is None:                       # strategy removed: unchanged, still shown
            keep.append(o)
            continue
        o.pop("data_check", None)            # judged again on every run
        k, note = RB.factor(x, o["last_date"], o.get("last_close"))
        if k is None:                        # 04-1: the stored levels cannot be compared with today's prices
            o["data_check"] = note
            keep.append(o)
            continue
        if k != 1.0:
            _scale(o, k, note)
        dem = sorted(f.split()[1] for f in (x.entry.get("flags") or [])
                     if f.startswith("DEMERGER_UNADJUSTED ") and len(f.split()) > 1)
        for day in [d for d in cal if o["last_date"] < d <= asof]:
            i = x.pos.get(day)
            if i is None:
                continue
            # G125 (B1-1, D79): an unadjusted demerger ex-date inside the signal's window (no reviewed price-factor
            # row: the store still carries the flag) - the adjusted series falls there without any loss, so no
            # stop / exit is decided on it. Tracking ends on that date, state DEMERGER_UNADJUSTED (never STOPPED).
            crossed = [ex for ex in dem if str(o.get("signal_at") or o["last_date"]) < ex <= day]
            if crossed:
                o["state"], o["since"] = "DEMERGER_UNADJUSTED", day
                o["state_reason"] = (f"DEMERGER_UNADJUSTED {crossed[0]}: the price series is not adjusted for the "
                                     "demerger, so the fall on that date is not a loss; tracking stopped, no stop "
                                     "or exit decided across it")
                break
            res_ex = RB.residual_between(x, o["last_date"], day)
            if res_ex:
                o["data_check"] = RB.residual_text(x, res_ex)
                break
            for c in RB.cash_between(x, o["last_date"], day):
                _scale(o, c["factor"], f"{c['kind'].lower()} ex-date {c['ex_date']}: levels x {c['factor']:g}")
            if o.get("entry_ref") is None and x.o[i] <= o["stop_loss"]:
                # AS-46: no entry at or below its own stop, as the sub-ledger and the backtest: never a tracked trade
                o["state"], o["since"] = "CANCELLED", day
                o["state_reason"] = (f"AT_OR_BELOW_STOP: the open of {day} ({_f2(x.o[i])}) was at or below the stop "
                                     f"{_f2(o['stop_loss'])}; not entered, not a trade")
                break
            if o.get("entry_ref") is None:
                o["entry_ref"], o["entry_date"] = _r(x.o[i], 4), day
            o["sessions"] = int(o.get("sessions") or 0) + 1
            o["high_close"] = x.c[i] if o.get("high_close") is None else max(o["high_close"], x.c[i])
            pos = {"stop": o.get("raised_stop") or o["stop_loss"], "stop0": o["stop_loss"], "target": o.get("target"),
                   "high_close": o["high_close"], "sessions": o["sessions"], "entry_price": o.get("entry_ref"),
                   "scaled": bool(o.get("scaled_at"))}
            unread = RB.unread_cash(eng, x, o["signal_at"], day)
            res = None if unread else eng.exit_on(st["id"], o["symbol"], day, pos, strat=st)
            o["effective_stop"] = pos.get("effective_stop") or o.get("effective_stop")
            o["last_close"], o["last_date"] = _r(x.c[i], 4), day
            if o.get("scaled_at"):
                o["raised_stop"] = pos["stop"]
            if res and res[0] == "SCALE_OUT":
                # G165 (S14; research only, D126): the signal stays VALID; the ticket says what to do - the tool never
                # changes an order (AD8). The new stop is stated again each evening (effective_stop).
                so = st.get("scale_out") or {}
                o["scaled_at"] = day
                o["scale_out_note"] = (f"Sell {100 * float(so.get('fraction', 0.5)):g}% of the shares at about the next "
                                       f"open (1R reached: close {_f2(x.c[i])}); then raise the GTT stop to the higher "
                                       f"of the entry {_f2(o.get('entry_ref'))} and the highest close since entry - "
                                       f"{(so.get('trail') or {}).get('mult', 2)} x ATR(14) - shown here each evening")
                continue
            if res:
                o["state"], o["state_reason"], o["since"] = res[0], res[1], day
                break
        unread = RB.unread_cash(eng, x, o["signal_at"], o["last_date"]) if o["state"] == "VALID" else None
        if unread:
            o.setdefault("data_check", f"NSE's text gives no amount for the payout with ex-date {unread}; the levels "
                                       "cannot be adjusted for it yet")
        if o["state"] == "VALID" and o["last_date"] < asof:        # audit 1 (P5-1): never silent about a day without a price
            o.setdefault("data_check", f"the store has no price of {asof} for this stock, the last one is of {o['last_date']}")
        (keep if o["state"] == "VALID" else closed).append(o)
    return keep, closed


def regime_on(data: AlgoData, day: str, span: int = 200) -> str:
    """NIFTY 50 close vs its 200-EMA on a stored past session; UNKNOWN (no entry) when the index has no bar that day."""
    from scoring import regime_state
    ix = data.index.get("Nifty 50") or {}
    c = [v for d, v in zip(ix.get("dates") or [], ix.get("close") or []) if d <= day]
    if not c or day not in ix["dates"]:
        return "UNKNOWN"
    return regime_state(c, span)["state"]


def open_row(o: dict, blocked: list[str]) -> dict:
    """One latest.json algo.open_signals row. A signal whose levels cannot be checked (data_check) stays VALID in the
    contract's enum - no exit was decided - and says so: blocked_by DATA_CHECK, reason 'DATA: ...'."""
    row = {k: o.get(k) for k in ("symbol", "strategy", "side", "state", "since", "signal_at", "entry_ref",
                                 "entry_date", "stop_loss", "effective_stop", "target", "last_close",
                                 "last_date", "sessions", "state_reason")}
    row.update({k: _r(row[k], 2) for k in ("stop_loss", "effective_stop", "target")})
    if o.get("scale_out_note"):
        row["scale_out_note"] = o["scale_out_note"]
    if o.get("data_check") and o.get("state") == "VALID":
        blocked = sorted(set(blocked) | {"DATA_CHECK"})
        row["state_reason"] = (f"DATA: {o['data_check']}. No stop, target or exit is decided on this signal until this "
                               "is cleared; check the stock yourself")
    if o.get("late") and o.get("state") == "VALID":
        blocked = sorted(set(blocked) | {"LATE_SIGNAL"})
        row["state_reason"] = (f"LATE: the evening run of {o.get('signal_at')} did not happen; this signal was worked out "
                               f"afterwards from the stored closes and is not an entry; {row['state_reason']}")
    return row | {"red_flag_block": any(b.startswith("RED_FLAG_") for b in blocked), "blocked_by": blocked}


def build(*, store_ps=None, data: AlgoData | None = None, asof: str, eligible: set | None, universe: list | None = None,
          sectors: dict, model: dict,
          bcfg: dict, regime_state: str, no_new_buys: bool, paused: bool, red_flags: dict, extra_blocks: dict | None = None,
          open_doc: dict | None, mode: str, persist: bool, label: str = "NSE official MCP", cfg: dict | None = None,
          stats: dict | None = None, stats_error: str | None = None, bench: dict | None = None,
          subledger_doc: dict | None = None, costs: dict | None = None, renames: dict | None = None,
          lists_flag: str | None = None, open_error: str | None = None,
          subledger_error: str | None = None, prev_algo: dict | None = None) -> tuple[dict, dict, dict]:
    """-> (latest.json algo section, side files {relative path: obj}, pipeline_status entry).
    red_flags: {symbol: 'SUSPECTED'|'CONFIRMED'}; extra_blocks: {symbol: [codes]} (e.g. DEMERGER_UNADJUSTED_REVIEW).
    subledger_doc: paper-ledger algo/subledgers.json as loaded (RN-3, G068); the evening run advances it to asof
    (written only when persist), the morning run only shows it.
    renames {old symbol: symbol now} (ledger.rename_map): a tracked signal and a paper position follow it (audit 1, P5-1).
    lists_flag (index_history.stale_flag of the signal date): every BUY strategy is Information only (D154 (6), P5-5).
    open_error / subledger_error: that file is damaged - said in the section, never written over (P5-3).
    prev_algo: the algo section of the list that was live before this run (LA05-3): what it showed as actionable is tracked."""
    cfg = cfg or load_json(CONFIG)
    extra_blocks = extra_blocks or {}
    strats = {s["id"]: s for s in cfg["strategies"]}
    srec = (stats or {}).get("strategies") or {}
    stats_date = (stats or {}).get("run_date")
    ren = renames or {}
    if open_doc:
        open_doc = {**open_doc, **{k: [{**o, "symbol": ren.get(o.get("symbol"), o.get("symbol"))} for o in open_doc.get(k) or []]
                                   for k in ("open", "closed", "exits")}}
    if data is None:
        # the whole universe is loaded so the liquidity ranks match the rank model's screen; signals are then
        # restricted to `eligible` (the rank model's own liquidity + S4 survivors); tracked symbols are added
        syms = set(universe or eligible or ()) | {o["symbol"] for o in (open_doc or {}).get("open") or []}
        held = SL.symbols(subledger_doc)                                       # RN-3: sub-ledger positions too
        syms |= held | {ren.get(s, s) for s in held}
        syms.discard(None)
        data = AlgoData.from_pricestore(store_ps, sorted(syms), sectors=sectors, model=model, bcfg=bcfg,
                                        bench=bench, universe=list(universe) if universe else None)
    eng = SignalEngine(data, cfg, restrict=set(eligible) if eligible is not None else None)
    strat_rows = []
    stale = stats_staleness(stats, asof)
    for st in cfg["strategies"]:
        rec = srec.get(st["id"])
        status = rec.get("status") if rec and rec.get("status") in ("ACTIVE", "INFORMATION_ONLY") else "INFORMATION_ONLY"
        reasons = list((rec or {}).get("status_reasons") or (["NO_STATS"] if not rec else []))
        if stale["stale"]:
            status, reasons = "INFORMATION_ONLY", reasons + ["STATS_STALE"]
        if lists_flag and st["side"] == "BUY":                       # audit 1 (P5-5); an EXIT warning keeps its status
            status, reasons = "INFORMATION_ONLY", [r for r in reasons if r != "MEMBERSHIP_STALE"] + ["MEMBERSHIP_STALE"]
        if st.get("research"):           # RN-3 (D126): a research setting is never ACTIVE, whatever the stats file says
            status = "INFORMATION_ONLY"
            reasons = ["RESEARCH_SETTING"] + [r for r in reasons if r != "RESEARCH_SETTING"]
        row = {"id": st["id"], "name": st["name"], "family": st["family"], "side": st["side"],
               "status": status,
               "status_reasons": reasons,
               "rules_summary": rules_summary(st),
               "stats": _stats_view(rec, "next_open", st["side"], stats),
               "stats_vwap": _stats_view(rec, "vwap", st["side"], stats),
               "evidence": _evidence_view(rec, stats),
               "research": bool(st.get("research"))}
        if (rec or {}).get("scale_out_compare"):
            row["scale_out_compare"] = rec["scale_out_compare"]
        strat_rows.append(row)
    status_of = {r["id"]: r["status"] for r in strat_rows}
    levels: dict = {}                     # P5-7: (day, strategy, symbol) -> the full stop and target of that signal

    def blocks_on(day: str) -> dict:
        """LA05-6: the blocks of one close. For a missed evening the trade-for-trade series (BE / BZ) is the one of that day."""
        if day == asof:
            return extra_blocks
        out = {s: [c for c in codes if c != "SURVEILLANCE_SERIES"] for s, codes in extra_blocks.items()}
        for s in data.series:
            if data.in_surveillance(s, day):
                out[s] = out.get(s, []) + ["SURVEILLANCE_SERIES"]
        return out

    def signals_of(day: str, state: str, nnb: bool) -> tuple[list[dict], dict]:
        """(signal rows, RN-3 paper hits = unblocked BUY entry signals per strategy, strongest first) at one close."""
        rows, hits, extra = [], {}, blocks_on(day)
        found = eng.signals_on(day) if day in data.cal_pos else []
        exits: dict = {}                  # 04-5: symbols with an EXIT signal of an ACTIVE strategy at this close
        for h in found:
            if strats[h["strategy"]]["side"] != "BUY" and status_of[h["strategy"]] == "ACTIVE":
                exits.setdefault(h["symbol"], []).append(h["strategy"])
        for h in found:
            st = strats[h["strategy"]]
            ex = exits.get(h["symbol"]) if st["side"] == "BUY" else None
            if ex:                        # Dec25: the same stock says 'avoid' today - no entry, and the row says why
                h = {**h, "reasons": list(h.get("reasons") or []) + [
                    f"no entry today: exit signal of {', '.join(ex)} ({STATUS_LABELS['ACTIVE']}) on the same close"]}
            blocked = blocks_for(h["symbol"], regime_state=state, no_new_buys=nnb, paused=paused,
                                 flags=red_flags, extra=extra)
            if ex:
                blocked = sorted({*blocked, "ALGO_EXIT_ACTIVE"})
            rows.append(_signal_row(h, st, status_of[st["id"]], asof=day, blocked=blocked, label=label,
                                    stats_date=stats_date))
            levels[day, st["id"], h["symbol"]] = (h.get("stop"), h.get("target"))
            if st["side"] == "BUY" and not blocked:
                hits.setdefault(st["id"], []).append({"symbol": h["symbol"], "stop": h["stop"],
                                                      "target": h.get("target"), "reasons": h.get("reasons")})
        return rows, hits

    sigs, paper_hits = signals_of(asof, regime_state, no_new_buys)
    # 04-4: store sessions after the last evening run (either file) whose own run never happened: that session's close
    # and regime, today's red flags and pause (the flags of that evening were not recorded)
    stored = [d for d in ((open_doc or {}).get("asof"), (subledger_doc or {}).get("last_asof")) if d]
    missed = [d for d in data.calendar if min(stored) < d < asof] if stored else []
    late_rows, late_hits = {}, {}
    for day in missed:
        late_rows[day], late_hits[day] = signals_of(day, regime_on(data, day), False)
    sigs.sort(key=lambda r: (not r["actionable"], r["status"] != "ACTIVE", r["side"] != "BUY", r["strategy"], r["symbol"]))
    # ---- open-signal tracking
    prev = list((open_doc or {}).get("open") or [])
    prev_closed = list((open_doc or {}).get("closed") or [])
    still, newly_closed = list(prev), []
    seen_to = (open_doc or {}).get("asof")
    # LA05-1: one tracked row for each signal. A second signal of the strategy on a stock that is still tracked has its own stop, high and
    # time limit; the holding that was bought on it is judged by these
    have = {(o["strategy"], o["symbol"], o.get("signal_at")) for o in prev + prev_closed}

    def track(s: dict, day: str, stop, target, late: bool = False) -> None:
        if (s["strategy"], s["symbol"], day) in have:
            return
        have.add((s["strategy"], s["symbol"], day))
        still.append({"symbol": s["symbol"], "strategy": s["strategy"], "side": "BUY", "state": "VALID",
                      "signal_at": day, "since": day, "entry_ref": None, "entry_date": None,
                      "stop_loss": stop, "effective_stop": stop, "target": target,
                      "last_close": s["reference_close"], "last_date": day, "high_close": None, "sessions": 0,
                      "state_reason": "signal at the close; reference entry = next open"} | ({"late": True} if late else {}))

    # LA05-3: what the list before this run showed as actionable, and no evening run took up
    listed = [{**s, "symbol": ren.get(s["symbol"], s["symbol"])} for s in (prev_algo or {}).get("signals") or []
              if (prev_algo or {}).get("status") == "OK" and str(s.get("signal_at") or "9999") < asof and s.get("strategy") in strats]
    for s in listed if seen_to else ():
        if s["side"] == "BUY" and s["actionable"] and s["signal_at"] in data.cal_pos:
            h = next((h for h in eng.signals_on(s["signal_at"], [s["strategy"]]) if h["symbol"] == s["symbol"]), None)
            if h is not None and abs(h["close"] / s["reference_close"] - 1) < 1e-4:        # the full stop (P5-7), on the same price basis
                track(s, s["signal_at"], h["stop"], h.get("target"))
            else:
                track(s, s["signal_at"], s["stop_loss"], s.get("target"))
    for day in [x for x in missed if seen_to and x > seen_to] + [asof]:      # each missed evening in its own order
        still, done = update_open(still, eng, strats, day)
        newly_closed += done
        for s in (sigs if day == asof else late_rows[day]):
            if s["side"] == "BUY" and s["actionable"]:
                track(s, day, *levels[day, s["strategy"], s["symbol"]], late=day != asof)
    cal = data.calendar
    n_cal = len([d for d in cal if d <= asof])
    cut, cut_short = (cal[max(0, n_cal - n)] if cal else asof for n in (CLOSED_KEEP_SESSIONS, CLOSED_SHORT_SESSIONS))
    closed = [c for c in prev_closed + newly_closed if (c.get("since") or "") >= cut or
              ((c.get("since") or "") >= cut_short and c.get("state") in STATE_TERM | {"CANCELLED"})]
    seen, closed_u = set(), []
    for c in sorted(closed, key=lambda c: (c.get("since") or "", c["strategy"], c["symbol"]), reverse=True):
        k = (c["strategy"], c["symbol"], c.get("signal_at"))
        if k not in seen:
            seen.add(k)
            closed_u.append(c if (c.get("since") or "") >= cut else {q: c.get(q) for q in CLOSED_SHORT_KEYS})
    # last audit 1 (LA02-3 = LA12-9): a row that was already shortened never comes back among the full ones. That happened when the store ends a
    # session before the evening run that wrote the file (the fallback store): the 10 sessions then reach back further, and the whole list was refused
    recent = [c for c in closed_u if c["since"] >= cut and c.get("side")]
    # AS-46 here too: whoever bought on the day of a CANCELLED signal must still see its stop
    closed_rows = [{**{q: c.get(q) for q in CLOSED_SHORT_KEYS}, "state": "STOPPED" if c["state"] == "CANCELLED" else c["state"]}
                   for c in closed_u if c["since"] < cut or not c.get("side")]
    still.sort(key=lambda o: (o["strategy"], o["symbol"], o.get("signal_at") or ""))
    exits = kept_exits((open_doc or {}).get("exits") or [], listed + [r for rows in late_rows.values() for r in rows] + sigs, cal, asof)
    open_rows = []
    for o in [] if open_error else still + recent:
        if o.get("state") == "CANCELLED":        # AS-46: no paper trade, but whoever bought that day must still see the stop:
            o = {**o, "state": "STOPPED"}        # shown as STOPPED with its reason; the tracker's own file says CANCELLED
        blocked = blocks_for(o["symbol"], regime_state="RISK_ON", no_new_buys=False, paused=paused, flags=red_flags,
                             extra={})
        open_rows.append(open_row(o, blocked))
    side = {}
    # ---- RN-3 (G068, G153): per-strategy paper sub-ledgers; the evening run advances them, the morning run shows them
    sub_status = {"status": "ok", "error": None}
    try:
        if subledger_error:                      # P5-3: not started again and not written over
            raise ValueError(subledger_error)
        sub_doc = subledger_doc
        if mode == "evening":
            import costs_tax
            cst = costs or costs_tax.load_constants()
            sub_doc = SL.advance(subledger_doc, eng=eng, cfg=cfg, asof=asof, hits=paper_hits, late_hits=late_hits, costs=cst,
                                 notional=float(model["paper_ledger"]["start_value_inr"]),
                                 cash_rate=lambda d: costs_tax.cash_yield_on(d, cst)[0], mode=mode, renames=ren)
            if persist:
                side[SUBLEDGER_FILE] = sub_doc
        sub_rows, streak_alarms = SL.view(sub_doc, cfg, stats)
    except Exception as e:  # noqa: BLE001 - the sub-ledgers never stop the algo section or the run
        sub_rows, streak_alarms = [], []
        sub_status = {"status": "failed", "error": f"{type(e).__name__}: {str(e)[:160]}"}
    if persist and mode == "evening" and not open_error:
        side[OPEN_FILE] = {"schema": OPEN_SCHEMA, "asof": asof, "written_by": mode,
                           "open": still, "closed": closed_u, "exits": exits,
                           "note": "Tracked actionable BUY signals of algo strategies marked Passed screen (not proven) (engine/algo/live.py). "
                                   "Reference entry = the next open after the signal; never Jay's holdings."}
    n_buy = sum(1 for s in sigs if s["side"] == "BUY")
    section = {
        "status": "OK" if stats else "NOT_AVAILABLE",
        "reason": None if stats else (stats_error or "engine/config/algo_stats.json missing: no strategy can pass its screen"),
        "asof": asof,
        "stats_run_date": stats_date,
        "stats_window": (stats or {}).get("data_window") and {k: stats["data_window"].get(k) for k in ("from", "to")},
        "stats_labels": list((stats or {}).get("labels") or []) + ([stale["label"]] if stale["stale"] else [])
                        + ([f"{lists_flag}: the index lists in use are from before the last review of the index; every BUY strategy is "
                            "Information only until the reviewed lists are added (D154)"] if lists_flag else []),
        "stats_source": "engine/config/algo_stats.json (engine/algo/algo_backtest.py)",
        "sizing": {k: cfg["sizing"][k] for k in ("risk_per_trade_pct", "max_position_weight_pct", "rule")},
        "activation_rule": cfg["activation"]["rule"],
        "fill_variants": cfg["execution"]["fill_variants"],
        "strategies": strat_rows,
        "signals": sigs,
        "open_signals": open_rows,
        "open_signals_source": f"branch paper-ledger {OPEN_FILE} (written by the evening run)",
        "open_signals_status": {"status": "failed" if open_error else "ok", "error": open_error},
        "closed_signals": [] if open_error else closed_rows,
        "exit_signals": [] if open_error else exits,
        "counts": {"signals": len(sigs), "buy": n_buy, "exit": len(sigs) - n_buy,
                   "actionable_buy": sum(1 for s in sigs if s["side"] == "BUY" and s["actionable"]),
                   "active_strategies": sum(1 for r in strat_rows if r["status"] == "ACTIVE"),
                   "open_valid": None if open_error else sum(1 for o in open_rows if o["state"] == "VALID"
                                                             and "DATA_CHECK" not in o["blocked_by"])},
        "status_labels": dict(STATUS_LABELS),
        "subledgers": sub_rows,
        "subledgers_source": f"branch paper-ledger {SUBLEDGER_FILE} (written by the evening run; paper, model only)",
        "subledgers_status": sub_status,
        "streak_alarms": streak_alarms,
        "note": (f"Research only (not proven): signals use the close of {asof}. They are not part of Today's list "
                 "(batch 6A.3). Entry is at the next open (or during the session: check the live price). The tool "
                 "never places an order; quantities are worked out only in your browser."),
    }
    pstat = {"status": "ok" if stats else "failed",
             "error": None if stats else section["reason"], "asof": asof,
             "signals": len(sigs), "active_strategies": section["counts"]["active_strategies"]}
    damaged = [e for e in (open_error, subledger_error) if e]
    if damaged:
        pstat.update(status="failed", damaged_files=damaged, error="; ".join(
            [pstat["error"]] * bool(pstat["error"]) + damaged) + ": not written over; README section 5 says how to put it back")
    return section, side, pstat


def not_available(asof: str | None, reason: str) -> tuple[dict, dict, dict]:
    sec = {"status": "NOT_AVAILABLE", "reason": reason[:300], "asof": asof, "stats_run_date": None,
           "stats_window": None, "stats_labels": [], "stats_source": "engine/config/algo_stats.json",
           "sizing": None, "activation_rule": None, "fill_variants": None, "strategies": [], "signals": [],
           "open_signals": [], "open_signals_source": None,
           "counts": {"signals": 0, "buy": 0, "exit": 0, "actionable_buy": 0, "active_strategies": 0, "open_valid": 0},
           "status_labels": dict(STATUS_LABELS), "subledgers": [], "streak_alarms": [],
           "note": "Algo engine not available today; nothing here is actionable."}
    return sec, {}, {"status": "failed", "error": reason[:200], "asof": asof}
