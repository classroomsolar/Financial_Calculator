"""One engine run -> latest.json schema 2.1 (+ ledger events and side files to persist).

Daily timeline (Jay, 9 Dec 2026; PROJECT_MASTER section 7 / master prompt section 3):
  evening  after the market_data job has stored today's close: ranks, sell rules and buys on that close. It is
           the run that RECORDS the paper ledger's buys, sells and trims (fills of earlier orders too); they
           fill at the next NSE open after recording (D24 T+1 open, S9 never back-dated).
  morning  before 09:00 IST (D215; again when a paper comes late), dispatched by the newspaper reader: same close, plus today's
           news-facts and official red flags -> the final list. It records ONLY red-flag exits (D22c SELL
           orders not already in the ledger); they fill at the next open after recording (today's 09:15 when recorded before it).
           It also saves the rank snapshot used for prev_rank.
           CATCH-UP (audit 9 Dec 2026, CODE-07): when the close is the week's last session (weekly check) and no
           evening run recorded on it - the ledger has no ORDER with that signal date and the anchor's run list
           shows no evening run for it - the weekly BUYs and rank exits would never be recorded (the next evening
           run is on another close, where the weekly check is false). The morning run then records every order
           of its list, marked catch_up; they fill at the next open AFTER recording like every order (S9).
           Since D250 (audit 1, P12-1) the same for the sells and trims of any other close without an evening run; and both
           runs check the stop-loss of every older close that no run recorded (missed_closes). Buys stay weekly.
           Since D273 (last audit 1, LA03-3) the same for one held stock whose price of a day came after its evening run
           (late_prices); and a week's last close on which too few stocks can be ranked is no weekly check (LA03-7).
  weekly   Saturday: rank-exit list for Monday (signal = the week's last close), expert scorecard and ledger
           summary saved to branch paper-ledger (weekly/<date>.json); no ledger orders or fills (unchanged).
actions_valid_from.reason says when the run finished relative to the planned session (the session after the
signal close): PRE_OPEN (before its 09:15 open: the normal morning list), MARKET_HOURS (09:15-15:30 of it: a later list, valid
today at live prices) or AFTER_CLOSE (after its 15:30 close or on a later non-session day: valid from the next open).
Fail closed: a failing source is a status + banner + "no new buys", never a crash. Only a missing price
store (no prices at all) stops the run (StoreError -> exit 3, previous latest.json kept).
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import tempfile
from pathlib import Path

import company_figures
import fundamentals as fund_mod
import loaders
import quality_lists
from decision import calendar as cal
from decision import latest21, ledger as led, newsfeed, order_size, prices, redfeed, rules, scorecard
from decision import todays_list as tl
from ops import expiry
from news import feeds as news_feeds
from scoring import rank_universe
from universe import companies as companies_mod
from sources import mf_nav, mf_tracking
from sources.nse_mcp import IST, check_session

SCHEMA_VERSION = "2.1"
MODES = ("morning", "evening", "weekly")
OUT_BY_TRADING = {"DROP_BOTTOM_10PCT": "LIQUIDITY_BOTTOM_10PCT",      # too little traded: AVOID, no rank (D12)
                  "BELOW_TRADING_LIMIT": "BELOW_TRADING_LIMIT"}       # the limit in rupees (D240), from Batch 9 on
GATE_REASONS = {"BELOW_OWN_EMA200", "NEWS_VETO_REVIEW_REQUIRED", "REGIME_NO_NEW_BUYS", "REGIME_UNKNOWN_NO_NEW_BUYS"}


def default_mode(now: dt.datetime) -> str:
    now = now.astimezone(IST)
    if now.weekday() >= 5:
        return "weekly"
    return "morning" if 4 <= now.hour < 13 else "evening"


def _excluded(sym, meta, reasons, missing, source, asof=None, decision="INSUFFICIENT_DATA", flags=(), close=None):
    """An unranked watchlist row. close = the stock's latest adjusted close dated `asof` (prices.symbol_prices
    last_close), published as components.price.close so the website's My Portfolio still shows P&L and the
    D22b stop-loss distances for a held stock the model cannot rank (e.g. LIQUIDITY_BOTTOM_10PCT). No close is
    known -> components stays empty (the website shows NEEDS_DATA); a price is never invented."""
    comp = {"price": {"close": round(close, 4)}} if isinstance(close, (int, float)) and close > 0 else {}
    return {"symbol": sym, **meta, "rank": None, "score": None, "decision": decision, "missing": list(missing),
            "reasons": list(reasons), "flags": list(flags), "components": comp, "real_trading_authorized": False,
            "source": source, "asof": asof}


def _relabel(rows: list[dict], tilts: dict, cfg: dict, regime_state: str) -> None:
    """Apply D18 rank tilts (already capped) and re-derive BUY/HOLD/AVOID with the same gates as scoring."""
    ranked = [r for r in rows if r["rank"] is not None]
    # a tilted stock takes the place it moved to (ties go to the stock that moved, so the move is the full +/-n)
    order = sorted(ranked, key=lambda r: (r["rank"] - tilts.get(r["symbol"], 0), -tilts.get(r["symbol"], 0), r["rank"]))
    for i, r in enumerate(order, start=1):
        t = tilts.get(r["symbol"])
        if t:
            r["flags"].append(f"SCORECARD_TILT_{t:+d}")
        r["rank"] = i
        r["reasons"] = [x for x in r["reasons"] if x not in GATE_REASONS]
        d = "BUY" if i <= cfg["top_n"] else "HOLD" if i <= cfg["hold_rank"] else "AVOID"
        if d == "BUY":
            price = (r.get("components") or {}).get("price") or {}
            if not price.get("above_ema200"):
                d = "HOLD"
                r["reasons"].append("BELOW_OWN_EMA200")
            if any(str(f).startswith("ADVERSE_EVENT:") for f in r["flags"]):
                d = "HOLD"
                r["reasons"].append("NEWS_VETO_REVIEW_REQUIRED")
            if d == "BUY" and regime_state != "RISK_ON":
                d = "HOLD"
                r["reasons"].append("REGIME_NO_NEW_BUYS" if regime_state == "RISK_OFF" else "REGIME_UNKNOWN_NO_NEW_BUYS")
        r["decision"] = d


NSE_OPEN = dt.time(9, 15)
NSE_CLOSE = dt.time(15, 30)
VALID_REASONS = ("PRE_OPEN", "MARKET_HOURS", "AFTER_CLOSE")
# Paper-ledger orders each persisted run mode records (Jay, 9 Dec 2026). None = every rule.
LEDGER_ORDER_RULES = {"evening": None, "morning": ("D22c",), "weekly": ()}
MARKET_HOURS_NOTE = ("Signals use the close of {close}; published {time} while the market is open; prices have "
                     "moved since - check the live price before ordering.")


def next_open_after(t: dt.datetime, holidays: dict) -> dt.date:
    """The first NSE session whose 09:15 IST open is strictly after t (weekends and engine/config/nse_holidays.json
    holidays skipped): today's open if today is a session and t is before 09:15, else the next session."""
    t = t.astimezone(IST)
    d = t.date()
    return d if (cal.is_session(d, holidays) and t.time() < NSE_OPEN) else cal.next_session(d, holidays)


def actions_valid_from(finished: dt.datetime, planned_session: str, holidays: dict, signal_close: str | None = None) -> dict:
    """When the published actions are valid (latest.json 2.1 actions_valid_from; Step 4A, timing of 9 Dec 2026).

    planned_session = the session after the signal close (D24), i.e. the first open the actions were worked out for.
      PRE_OPEN      finished before 09:15 IST of planned_session (the evening, weekly and normal morning run):
                    valid from that open.
      MARKET_HOURS  finished 09:15-15:30 IST of planned_session (a morning run after a late paper): valid today at
                    live prices; the note tells Jay the signals use an earlier close and prices have moved.
      AFTER_CLOSE   finished after 15:30 IST of planned_session, or on any later day (session or not, e.g. the
                    Saturday after a Friday session): valid from the next NSE open after the run (next_open_after).
    session_date is never a session whose trading day has ended."""
    finished = finished.astimezone(IST)
    planned = dt.date.fromisoformat(planned_session)
    open_at, close_at = (dt.datetime.combine(planned, NSE_OPEN, IST), dt.datetime.combine(planned, NSE_CLOSE, IST))
    sig = signal_close or "the previous session"
    if finished < open_at:
        session, reason = planned, "PRE_OPEN"
        note = (f"Signals use the close of {sig}; published {finished:%Y-%m-%d %H:%M} IST, before the "
                f"{session.isoformat()} 09:15 open; valid from that open.")
    elif finished <= close_at:
        session, reason = planned, "MARKET_HOURS"
        note = MARKET_HOURS_NOTE.format(close=sig, time=f"{finished:%H:%M} IST")
    else:
        session, reason = next_open_after(finished, holidays), "AFTER_CLOSE"
        note = (f"Signals use the close of {sig}; published {finished:%Y-%m-%d %H:%M} IST, after the "
                f"{planned.isoformat()} session had closed; valid from the next open, {session.isoformat()} 09:15 IST.")
    return {"session_date": session.isoformat(),
            "open_ist": dt.datetime.combine(session, NSE_OPEN, IST).isoformat(timespec="seconds"),
            "reason": reason, "planned_session": planned.isoformat(),
            "run_finished_ist": finished.isoformat(timespec="seconds"),
            "signal_close": signal_close, "note": note}


def _within_slots(new: list[dict], ledger, fills, sell_rules: dict | None, skipped: list | None) -> list[dict]:
    """01-2: a repeat run on a close that already has orders decides again with that close's own orders taken out of the
    state, so with changed ranks, prices or flags its BUYs could come on top of the BUYs still waiting (22 positions, 6
    in one sector). Here each new BUY must find a free slot of the 20 (and of its sector's 5) counted WITH every
    waiting order; the others are not recorded (added to `skipped`). Exits are never held back."""
    signal = {o["signal_date"] for o in new}
    if not any(e["event"] == "ORDER" and e.get("signal_date") in signal for e in ledger.events):
        return new                                  # the first run on this close: decide() counted everything
    max_pos, max_sector = order_size.position_limits(sell_rules)
    st = led.replay((ledger.current() if hasattr(ledger, "current") else ledger.events) + list(fills), 0.0)
    leaving = {o["symbol"] for o in st["pending"] + new if o["side"] == "SELL"}
    taken = [p.get("sector") for s, p in st["positions"].items() if s not in leaving]
    taken += [o.get("sector") for o in st["pending"] if o["side"] == "BUY"]
    out = []
    for o in new:
        if o["side"] == "BUY":
            if len(taken) >= max_pos or taken.count(o.get("sector")) >= max_sector:
                if skipped is not None:
                    skipped.append(o)
                continue
            taken.append(o.get("sector"))
        out.append(o)
    return out


def orders_to_record(mode: str, orders: list[dict], ledger, finished: dt.datetime, holidays: dict,
                     catch_up: str | None = None, *, fills=(), sell_rules: dict | None = None,
                     skipped: list | None = None, late: set = frozenset()) -> list[dict]:
    """Paper-ledger ORDER events this run records (Jay, 9 Dec 2026; S9; D24).

    evening: every new order (BUY / SELL / TRIM, any rule). morning: only red-flag exits (D22c SELL) - unless
    catch_up (a text saying why; see missed_evening_run) is given: then every order, each marked with it (a stop-loss of
    an older close carries its own text, rules.missed_stops).
    late (LA03-3): held stocks whose price of this close came only after the evening run: the morning run records their sells and trims.
    weekly: none. An order already in the ledger (same order_id = signal date + side + symbol, e.g. a re-run, or a
    morning red-flag exit the evening run had already recorded as a stop-loss SELL) is not recorded again.
    Each recorded order fills at the next NSE open AFTER the recording time (never at an open that has passed):
    execute_date = max(planned next open after the signal close, next_open_after(finished)). recorded_ist and
    recorded_by make that checkable in the ledger.
    A repeat run on the same close never records a BUY beyond the free slots and the sector cap (_within_slots, 01-2;
    `fills` = this run's fills, `skipped` collects the BUYs left out)."""
    rules_ok = LEDGER_ORDER_RULES.get(mode, ())
    if rules_ok == ():
        return []
    if catch_up and mode == "morning":
        rules_ok = None
    finished = finished.astimezone(IST)
    fill_at = next_open_after(finished, holidays).isoformat()
    out = []
    for o in orders:
        by_price = rules_ok is not None and mode == "morning" and o["symbol"] in late and o["side"] != "BUY" and o["rule"] not in rules_ok
        made_up = by_price or (rules_ok is None and mode == "morning" and o["rule"] not in LEDGER_ORDER_RULES["morning"])
        if rules_ok is not None and o["rule"] not in rules_ok and not by_price and not o.get("catch_up"):
            continue
        if ledger.has_order(o["order_id"]):
            continue
        out.append({**o, "execute_date": max(o["execute_date"], fill_at),
                    "recorded_ist": finished.isoformat(timespec="seconds"), "recorded_by": mode,
                    **({"catch_up": o.get("catch_up") or catch_up or rules.made_up_for(rules.LATE_PRICE, o["signal_date"])} if made_up else {})})
    return _within_slots(out, ledger, fills, sell_rules, skipped)


def _same_run_noted(runs: list[dict], asof: str, mode: str, did_weekly: bool, caught_up: bool = False) -> bool:
    """AUD-A-02: does the anchor's run list already say what this run would add? audit #4 A10: a run that made the weekly
    check is not noted yet when the earlier run of its kind on this close did not make it; nor (P12-1) one that made up for
    a lost evening run."""
    return any(r.get("data_asof") == asof and r.get("mode") == mode
               and not (did_weekly and r.get("weekly_check") is False)
               and not (caught_up and not r.get("catch_up")) for r in runs)


def missed_evening_run(mode: str, weekly: bool, ledger, asof: str) -> str | None:
    """CODE-07 (audit 9 Dec 2026): the reason a MORNING run must also record the orders of the evening, or None.

    P12-1 (D250): on every close, not only on the week's last one (off the weekly check these orders are sells and trims
    only). Only when nothing shows that an evening run recorded on this close: no ORDER in the ledger carries signal_date ==
    asof AND the anchor's run list (written by every persisted run) has no evening run for it. A Friday evening run that ran and found nothing to order
    leaves its line in the run list, so the Monday morning run does not second-guess it.
    01-3: a red-flag exit an earlier MORNING run recorded on this close is no sign of an evening run; nor is an evening
    run that did not know its close ended the week (run list weekly_check false: a holiday announced late)."""
    if mode != "morning" or ledger is None:
        return None
    did_check = led.evening_recorded(ledger.anchor, asof)
    if did_check or (not weekly and (did_check is False or led.last_recorded_close(ledger.anchor) == asof)):
        return None
    mine = [e for e in ledger.events if e["event"] == "ORDER" and e.get("signal_date") == asof]
    if any(e.get("catch_up") for e in mine) or (did_check is None and
                                                any(e.get("recorded_by") != "morning" for e in mine)):
        return None
    if did_check is False:                          # LA03-7: it ran, but with nothing to rank (or it did not know that the week was over)
        return f"the evening run on the {asof} close made no weekly check"
    return f"no evening run recorded on the {asof} close" + (" (weekly check)" if weekly else "")


def missed_closes(ledger, calendar: list[str], asof: str) -> list[str]:
    """P12-1 (D250): the sessions before `asof` on whose close no run recorded paper orders: those after the newest recorded
    one of the anchor's run list. No such run in the list -> [] (not known: nothing is claimed)."""
    last = led.last_recorded_close(ledger.anchor) if ledger is not None else None
    return [d for d in calendar if last < d < asof] if last else []


def late_prices(ledger, asof: str) -> dict:
    """LA03-3 (D273): {close: held stocks whose price of that day no evening run of it had}, from the anchor's run list (`no_close`,
    written by every run that records the stop-losses of a close). Asked again on every run: a stop that did not fire then does not fire
    now, and a stock that was sold is held no more."""
    out: dict = {}
    for r in (ledger.anchor or {}).get("runs") or [] if ledger is not None else []:
        if isinstance(r, dict) and isinstance(r.get("data_asof"), str) and r["data_asof"] <= asof and (r.get("mode") == "evening" or r.get("catch_up")):
            new = ledger.renames if hasattr(ledger, "renames") else {}
            gone = {new.get(s, s) for s in r.get("no_close") or []}
            out[r["data_asof"]] = out[r["data_asof"]] & gone if r["data_asof"] in out else gone
    return {d: s for d, s in out.items() if s}


def _closes_text(days: list[str]) -> str:
    return f"the close of {days[0]}" if len(days) == 1 else f"{len(days)} closes, {days[0]} to {days[-1]}"


def data_gap_weeks(ledger_dir, asof: str) -> dict:
    """G033 (B2-3): {symbol: earlier weekly checks in a row with a data gap} from the paper-ledger weekly files
    (weekly/<date>.json data_gap_list, written by the weekly run) dated before `asof`, newest first; a weekly file
    without the stock ends its run of weeks. No ledger checkout or no file -> {} (the counter starts at 1)."""
    if ledger_dir is None:
        return {}
    d = Path(ledger_dir) / "weekly"
    files = sorted((p for p in d.glob("*.json") if p.stem < asof), reverse=True) if d.exists() else []
    out, alive = {}, None
    for p in files:
        try:
            syms = {str(x.get("symbol")) for x in json.loads(p.read_text(encoding="utf-8")).get("data_gap_list") or []
                    if isinstance(x, dict)}
        except (OSError, ValueError, AttributeError):
            break                                   # an unreadable week ends every run (counts low, never high)
        alive = syms if alive is None else alive & syms
        if not alive:
            break
        for sym in alive:
            out[sym] = out.get(sym, 0) + 1
    return out


UNIVERSE_LISTS = Path(__file__).resolve().parents[1] / "config" / "universe"


def _public_pending(pend: dict | None) -> dict | None:
    """G401: the waiting quality-list snapshot as latest.json shows it, its hash written in letters. In hex, about 28 of 100
    hashes hold nine digits in a row and the privacy check stops the whole list (28 Dec 2026). The store keeps plain hex."""
    fp = (pend or {}).get("fingerprint")
    return {**pend, "fingerprint": tl.letters_hash(fp)} if fp else pend


def _held_outside(ledger_dir, syms: list[str], synthetic: bool) -> dict:
    """01-1: {symbol: {"name", "sector", "industry"}} of every stock the model holds or has ordered that is not in the
    universe file. Name and NSE industry come from the committed niftyindices lists (newest first: Nifty 500, then Total
    Market); not found -> None, never typed. A broken ledger gives {} (its status is reported where it is loaded)."""
    if ledger_dir is None:
        return {}
    try:
        held = [s for s in led.open_symbols(ledger_dir, syms, allow_synthetic=synthetic) if s not in set(syms)]
    except led.LedgerError:
        return {}
    out = {s: {"name": None, "sector": None, "industry": None} for s in held}
    if out:
        for name in ("ind_nifty500list.csv", "ind_niftytotalmarket_list.csv"):
            for p in sorted(UNIVERSE_LISTS.glob(f"lists_*/{name}"), reverse=True):
                with p.open(encoding="utf-8-sig", newline="") as fh:
                    for r in csv.DictReader(fh):
                        s = (r.get("Symbol") or "").strip().upper()
                        if s in out and out[s]["name"] is None and (r.get("Company Name") or "").strip():
                            out[s].update(name=r["Company Name"].strip(), sector=(r.get("Industry") or "").strip() or None)
    return out


def _with_outside(universe_csv, outside: dict, folder):
    """The company list the red-flag engine matches against: the universe file, plus the held stocks outside it (01-1).
    A stock without a known name is matched by its NSE symbol only (its placeholder name can never appear in a text)."""
    if not outside:
        return universe_csv
    p = Path(folder) / "universe_and_held.csv"
    with open(universe_csv, encoding="utf-8-sig", newline="") as fh:
        rows = [(r.get("symbol"), r.get("company_name")) for r in csv.DictReader(fh)]
    rows += [(s, m["name"] or f"{s} NSE symbol only, name not known") for s, m in sorted(outside.items())]
    with p.open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([("symbol", "company_name")] + rows)
    return p


def _prev_ranks(ledger_dir, asof: str) -> dict:
    if ledger_dir is None:
        return {}
    d = Path(ledger_dir) / "ranks"
    files = sorted(p for p in d.glob("*.json") if p.stem < asof) if d.exists() else []
    if not files:
        return {}
    try:
        return json.loads(files[-1].read_text(encoding="utf-8")).get("ranks") or {}
    except (OSError, ValueError):
        return {}


def weekly_ranks(ledger_dir, today: str, holidays) -> tuple[dict | None, dict]:
    """P12-2 (D250; Jay, 30 Dec 2026): the ranks of the last weekly check, so that its rank sells stay on every list, with their
    date, until the next check -> (latest.json weekly_ranks or None, its status). Read from the newest rank file of a week's last
    session on branch paper-ledger (written by every run on such a close). no_rank = stocks a gate had taken out of the ranking on
    that day (a rank sell too, D22a); a stock whose data was missing is in neither list: it was not checked."""
    d = Path(ledger_dir) / "ranks" if ledger_dir is not None else None
    days = sorted(p.stem for p in d.glob("*.json") if p.stem <= today and _week_end(p.stem, holidays)) if d and d.exists() else []
    if not days:
        return None, {"status": "disabled", "asof": None, "error": "no ranks of a weekly check are stored yet"}
    try:
        doc, new = json.loads((d / f"{days[-1]}.json").read_text(encoding="utf-8")), led.rename_map()
        out = {"date": days[-1], "sale_day": cal.next_session(days[-1], holidays).isoformat(),
               "ranks": {new.get(s, s): int(r) for s, r in doc["ranks"].items()},
               "no_rank": sorted(new.get(s, s) for s in doc.get("no_rank") or [])}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return None, {"status": "failed", "asof": days[-1], "error": f"the ranks of the weekly check of {days[-1]} are unreadable "
                                                                     f"({type(e).__name__}): its rank sells are not on this list"}
    return out, {"status": "ok", "asof": days[-1], "error": None}


def _week_end(day: str, holidays) -> bool:
    try:
        return cal.is_week_end_session(day, holidays)
    except ValueError:
        return False


def run(*, now: dt.datetime, mode: str, model: dict, holidays: dict, universe_csv, store_dir, news_dir,
        ledger_dir, fundamentals_files, costs: dict, mf_codes=(), nav_get=None,
        redflag_cfg: dict, redflag_http=None, red_flags_file=None, persist: bool = False, synthetic: bool = False,
        tri_file=None, quality_scores: dict | None = None, clock=None, algo_stats_file=None,
        news_feeds_dir=None, news_feeds_cfg: dict | None = None, benchmarks_dir=None,
        redflag_archive_dir="default", filings_dir="default", verdict_file=None, evidence_file=None,
        market_context_call="default", store_check: dict | None = None, prev_doc: dict | None = None,
        leave_out: tuple = (), companies: dict | None = None) -> dict:
    """-> {"doc", "ledger_events", "side_files": {relative path: obj}, "notes": [...]}

    companies (Batch 5; universe/companies.choice): the list of all companies - further price stores, the trading limit in rupees in
    place of the lowest 10%, the state of the list. None = the 500. Three things stay on the 500 or on the well traded part of the list:
    the algo strategies (their edge is measured on the 500 only, D256 (3)), the average that stands in for a sector without an NSE index
    (D256 (4)), and the line for high volatility (above the trading limit, D244 (1)). Leaving the Nifty 500 is then no reason against a Buy.

    leave_out (audit 1, P3-9, P3-11): parts the publish gate refused, "papers" (today's reading record), "scorecard" or "algo" (last audit 1, LA02-3). The list is
    then worked out from the start as if they were not there, so nothing in it still rests on them.

    quality_scores: {symbol: engine/quality_lists.score() entry}; default = the newest committed NSE Indices
    quality-list snapshot (quality_lists.score_universe). With quality_source = own_score (D218, Batch 7):
    company_figures.score_universe() entries, default = the committed yearly figures. Used when model quality_source = nse_quality_lists
    (Jay, 8 Dec 2026): a stale or missing snapshot -> every stock INSUFFICIENT_DATA, no new buys.
    clock: optional () -> aware datetime, read once before the paper-ledger step; that time is the recording time
    of this run's paper orders (they fill at the next open after it) and actions_valid_from.run_finished_ist
    (default: now).
    store_check: G272 (AR-O30) - ops/store_verify.engine_view() of the workflow's market-data check (None = not
    asked: dry run). FALLBACK_PREV -> freshness note STORE_FALLBACK_PREV (the last verified store is used);
    NOT_VERIFIED -> no_new_buys STORE_NOT_VERIFIED and its note; either way sources.market_data_verify.
    algo_stats_file: W5 strategy stats (default engine/config/algo_stats.json); missing -> latest.json algo.status
    NOT_AVAILABLE, no strategy ACTIVE, the run still passes.
    news_feeds_dir: checkout of branch news-feeds (engine/news/feeds.py output, 9 Dec 2026). Today's headlines go
    to news[] (kind "headline": source, IST time, link); headlines with a symbol and a red-flag type inside
    news_feeds_cfg headline_redflag_lookback_days are SUSPECTED-only red flags. Missing -> pipeline_status
    news_feeds failed ("MISSING"), never a crash and never invented headlines.
    redflag_archive_dir: checkout of branch redflag-archive (OPS-10; engine/redflags/archive.py): the official
    items of the 30-day lookback that the live feeds no longer show are evaluated too. "default" = .data/redflag-
    archive for a real run, nothing for a run with an injected reader (tests, dry run); None = not read. The day
    files and the run report this run would add come back in result["archive_files"]; the caller writes them
    only when it persists. Missing -> pipeline_status red_flags_archive disabled, the run is unchanged.
    filings_dir: checkout of branch filings-facts (NSE filing facts of the reader task's filings step, D30).
    "default" = .data/filings-facts for a real run, nothing for a run with an injected reader (tests, dry run);
    None = not read. Missing -> pipeline_status red_flags_nse_filings_facts MISSING and Today's list says so; the
    run and the list are otherwise unchanged (W9: the engine never needs Claude).
    evidence_file: the backtest evidence with switch-on test 1 (default website/data/performance_evidence.json,
    read only) for the SW-2 switch_on block (G070); missing -> test 1 NOT_COMPUTED, status NOT_MET.
    market_context_call: MG-2 (G114) - "default" = the live NSE MCP endpoint for a real run (synthetic False and no
    injected redflag_http), not asked otherwise (block MISSING); a test passes its own call(tool, arguments).
    prev_doc: the latest.json that was live before this run (run_daily reads it before it is overwritten), only for the
    "New" marks of Today's list (D195; todays_list.previous_list); None -> previous_list MISSING, no mark.
    verdict_file: the dated backtest verdict the list quotes (default engine/config/backtest_verdict.json);
    missing -> the list says "verdict not available", never a typed number.
    Today's list (W7, audit batch 5): step 10 adds the additive 2.1 sections stock_news, experts_themes and
    todays_list (engine/decision/todays_list.py). They never stop the run: a failure there is a status
    (pipeline_status news_layer / todays_list failed) and the website says the list is not published.
    benchmarks_dir: engine/config/benchmarks (manifest.json + the niftyindices TRI files, W3.3). The Performance
    block names the NIFTY 50 TRI file found through the manifest and says when it is more than 7 sessions behind
    the data date (DATA-11). tri_file (older callers): a path whose existence alone is reported."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    now = now.astimezone(IST)
    label = "SYNTHETIC_TEST_ONLY" if synthetic else "NSE official MCP"
    status, notes = {}, []
    expected, naive = cal.session_dates(now, model, holidays)
    market_note = None
    if naive != expected and naive in (holidays or {}).get("dates", {}):
        market_note = (f"NSE trading holiday on {naive.isoformat()} ({holidays['dates'][naive]}); "
                       f"expected session moved back to {expected.isoformat()}")

    # ---------- 1. universe + store ----------
    universe = prices.load_universe(universe_csv)
    meta = {u["symbol"]: {"name": u["name"], "sector": u["sector"], "industry": u["industry"]} for u in universe}
    every = companies if companies and companies["name"] == "all" else None
    ps = prices.PriceStore(store_dir, more=every["more_stores"] if every else ())      # StoreError -> caller (exit 3)
    syms = [u["symbol"] for u in universe]
    calendar = ps.calendar(syms)
    upto = [d for d in calendar if d <= expected.isoformat()]
    if not upto:
        raise prices.StoreError("the price store has no session on or before the expected session")
    asof = upto[-1]
    st, msg = check_session(asof, expected)
    stale_reasons = []
    if st != "ok":
        stale_reasons.append(f"STALE_DATA: {msg}")
    # Batch O (O.3): confirm the sessions from the NSE MCP data itself (store calendar + the MCP's own latest
    # session) and cross-check the hand-kept holiday list. A mismatch on the day being published fails closed:
    # no new buys here, and run_daily refuses to publish it (exit 5) in a real run.
    sess = cal.session_check(asof, calendar, ps.target_session(), holidays, upto=naive)
    if sess["blocking"]:
        stale_reasons.append(f"SESSION_MISMATCH: {sess['text']}")
    # Store coverage (audit 9 Dec 2026, CODE-01): the store calendar calls a date a session when half the symbols
    # have a bar, so a half-finished market_data job looked complete and the engine ranked half a universe.
    # Fail closed: below model.json min_store_coverage the data is stale and there are no new buys. A non-empty
    # manifest `pending` alone does not block (one suspended stock stays pending by design); it is only reported.
    cov = prices.store_coverage(ps, syms, asof)
    min_cov = float(model.get("min_store_coverage", 0.97))
    store_incomplete = cov["share"] < min_cov
    cov_msg = None
    if store_incomplete:
        cov_msg = f"STORE_INCOMPLETE: {cov['with_bar']} of {cov['universe']} symbols have the {asof} bar"
        stale_reasons.append(cov_msg)
    store_state = "ok" if st == "ok" else ("stale" if st == "stale" else "failed")
    if store_incomplete and store_state == "ok":
        store_state = "stale"
    pending = ps.manifest.get("pending")
    bad_files = dict(sorted(ps.unreadable.items()))          # CODE-10: damaged store files seen so far (raw, adj)
    if ps.bad_stores:
        cov_msg = "; ".join(x for x in (cov_msg, "second price store not readable: " + "; ".join(ps.bad_stores.values())) if x)
    bad_msg = (f"{len(bad_files)} store file(s) unreadable, their symbols are left out: "
               + ", ".join(f"{k} ({v.split(':')[0]})" for k, v in list(bad_files.items())[:5])) if bad_files else None
    status["market_data_store"] = {"status": store_state,
                                   "error": "; ".join(x for x in (None if st == "ok" else msg, cov_msg, bad_msg)
                                                      if x) or None,
                                   "unreadable_files": len(bad_files),
                                   # DATA-01: symbols the store job fetched for its target session but that have
                                   # no bar on it (bond-series row, suspension ...); they count against coverage
                                   "no_bar_for_target": len(ps.manifest.get("no_bar_for_target") or []),
                                   "asof": asof, "target_session": ps.target_session(),
                                   "symbols": len(ps.manifest.get("symbols") or {}),
                                   "coverage_symbols": cov["with_bar"], "coverage_universe": cov["universe"],
                                   "coverage_share": round(cov["share"], 4), "min_coverage_share": min_cov,
                                   "pending": len(pending) if isinstance(pending, (list, dict)) else None}
    status["universe_list"] = prices.universe_status_entry(ps.manifest.get("universe"))     # DATA-06: a warning only
    if every:
        status["company_list"] = dict(every["status"])
    execute_at = cal.next_session(asof, holidays).isoformat()
    weekly = cal.is_week_end_session(asof, holidays)
    sr = model["sell_rules"]

    # ---------- 2. liquidity + per-symbol prices ----------
    liq = prices.liquidity_screen(ps, syms, asof, every["min_value_rs"] if every else None)
    status["liquidity_screen"] = {"status": "ok", "error": None, "asof": asof,
                                  **{k: liq["summary"][k] for k in ("ranked", "dropped", "missing", "eligible_count")}}
    liq_rank = {s: r.get("liquidity_rank") for s, r in liq["by_symbol"].items()}
    fund_rows, fprob, fres = loaders.load_fundamentals_files(fundamentals_files, today=now.date())
    quality_source = model.get("quality_source", "fundamentals")
    qsc, q_note = {}, None
    if quality_source == "nse_quality_lists":
        # newest valid snapshot of the market-data store (weekly refresh, quality_lists/) or engine/config
        qsc = quality_scores if quality_scores is not None else quality_lists.score_universe(
            syms, today=now.date(), store_root=Path(store_dir) / quality_lists.STORE_SUBDIR,
            isins={u["symbol"]: u.get("isin") for u in universe}, renames=led.rename_map())      # audit 1, P7-1
        any_q = next(iter(qsc.values()), {}) if qsc else {}
        q_state = any_q.get("status") or "QUALITY_LISTS_MISSING"
        status["quality_lists"] = {"status": "ok" if q_state == "ok" else
                                   ("stale" if q_state == "QUALITY_LISTS_STALE" else "failed"),
                                   "error": any_q.get("error") if q_state != "ok" else None,
                                   "asof": any_q.get("asof"), "source": any_q.get("source"),
                                   "scored": sum(1 for v in qsc.values() if v.get("score") is not None),
                                   "non_zero": sum(1 for v in qsc.values() if v.get("score")),
                                   # additive (Step 4A): which snapshot, where from, last verified (S3 age base)
                                   "snapshot": any_q.get("asof"), "effective_from": any_q.get("effective_from"),
                                   "location": any_q.get("location"), "verified_on": any_q.get("verified_on"),
                                   # SW-2 (G040, ST8-4, ST7-10): a newer store snapshot waiting for Claude's copy PR,
                                   # and whether the one in use is unreviewed (7 days passed, D163, or the reviewed one went stale)
                                   "pending_review": _public_pending(any_q.get("pending_review")),
                                   "unreviewed": bool(any_q.get("unreviewed")),
                                   # P7-1: members of the quality lists that no row of the company file stands for
                                   "members_without_row": list(any_q.get("members_without_row") or [])}
        if any_q.get("members_without_row"):
            notes.append(f"QUALITY_MEMBER_WITHOUT_ROW: {', '.join(any_q['members_without_row'])} - on a quality list, but in no row "
                         "of the company file: gone from the Nifty 500, or a new symbol without a row in symbol_renames.json")
        q_note = any_q.get("note") if isinstance(any_q.get("note"), dict) else None
    elif quality_source == "own_score":
        qsc = quality_scores if quality_scores is not None else company_figures.score_universe(
            syms, today=now.date(), lenders=company_figures.lender_marks(universe), renamed=led.rename_map())
        status["company_figures"] = company_figures.state(qsc)
    for res in fres:
        status[fund_mod.KINDS[res["kind"]]["status_key"]] = fund_mod.status_entry(
            res, [{"symbol": u["symbol"], "is_financial": u["is_financial"]} for u in universe])

    # 01-1: stocks the model holds that are no longer in the universe file keep their red-flag exit (and their name)
    outside = _held_outside(ledger_dir, syms, synthetic)

    # ---------- 3. newspapers + red flags ----------
    edition = cal.edition_date(now.date(), newsfeed.available_days(news_dir), holidays).isoformat()
    fdoc, frep, ferr = newsfeed.load_day(news_dir, edition)
    if "papers" in leave_out:
        fdoc, frep, ferr = None, None, "today's reading record contradicted itself, so no paper of today counts as read"
    papers = newsfeed.newspapers_section(edition, fdoc, frep, ferr)
    status["newspaper_reader"] = newsfeed.status_entry(edition, fdoc, frep, ferr)
    lookback = float(redflag_cfg.get("lookback_days", 30))
    unread = {"newspapers": [], "headlines": []}              # LA03-1: stored days whose file is there and cannot be read
    window_docs = newsfeed.load_window(news_dir, edition, int(lookback) + 1, bad=unread["newspapers"])
    # daily headline feeds (engine/news/feeds.py; branch news-feeds): SUSPECTED-only red flags + news[] rows
    today = now.date().isoformat()
    nf_doc, nf_err = news_feeds.load_today(news_feeds_dir, today, allow_synthetic=synthetic)
    status["news_feeds"] = news_feeds.status_entry(nf_doc, nf_err, today)
    if nf_doc is None and mode == "weekly":
        status["news_feeds"].update(status="disabled", error="weekly run: the headline feeds are fetched by the "
                                    "morning and evening runs (" + str(nf_err) + ")")
    head_days = int((news_feeds_cfg or {}).get("headline_redflag_lookback_days", 7))
    head_flags = news_feeds.redflag_items(news_feeds.load_window(news_feeds_dir, today, head_days,
                                                                 allow_synthetic=synthetic, bad=unread["headlines"]))
    if red_flags_file:
        rf_doc = json.loads(Path(red_flags_file).read_text(encoding="utf-8"))
        rf_summary = {"official_enabled": ["file"], "official_ok": ["file"], "newspaper_files": len(window_docs),
                      "bad_facts_files": [], "counts": rf_doc.get("counts") or {}}
    else:
        with tempfile.TemporaryDirectory(prefix="fc_uni_") as td:
            rf_doc, rf_summary = redfeed.build(redflag_cfg, now=now,
                                               universe_csv=_with_outside(universe_csv, outside, td),
                                               facts_docs=[d for _, d in window_docs], http=redflag_http,
                                               headline_items=head_flags,
                                               **({} if redflag_archive_dir == "default" else
                                                  {"archive_root": redflag_archive_dir}),
                                               **({} if filings_dir == "default" else {"filings_root": filings_dir}))
    # One cleaning step for every later use (audit 9 Dec 2026, CODE-04 / CODE-05): text redacted, links https only,
    # times in IST. A row with a bad field stays a red flag; it is never dropped.
    rf_doc, rf_cleaned = redfeed.clean_doc(rf_doc)
    status.update(redfeed.pipeline_entries(rf_doc, rf_summary))
    status["red_flags_lookback"] = redfeed.lookback_status(unread, rf_summary, today)
    # OPS-10: what this run adds to branch redflag-archive (written by the caller only when it persists): the day
    # files with newly seen official items + this run's counts and unresolved / ignored lists (cleaned text).
    archive_files = dict(rf_summary.get("archive_files") or {})
    if rf_summary.get("archive_root") is not None and not synthetic:
        rel, rep = redfeed.rf_archive.run_report(rf_doc, mode, now, rf_summary.get("archive") or {},
                                                 (rf_summary.get("archive") or {}).get("added_to_live", 0))
        archive_files[rel] = rep
    rf_rows = redfeed.rows_for_latest(rf_doc)
    # NR-2 (G019): each news-based red flag checked against the NSE filings of the stock - evidence only (D20), set
    # after the levels are final; a fault marks the news rows NONE / LINKER_FAILED, never a stopped run
    link_items, link_latest = None, None
    try:
        link_items, link_latest = _filing_items_for_link(rf_summary, now, lookback)
        rf_rows = redfeed.attach_filing_match(rf_rows, link_items, filings_latest=link_latest)
        status["filings_link"] = redfeed.filings_link_status(link_items, (rf_summary.get("filings") or {}).get("state"),
                                                             rf_rows)
    except Exception as e:  # noqa: BLE001 - display only
        from news import link_filings as _lf
        link_items = None
        rf_rows = [({**r, **_lf.none("LINKER_FAILED")} if redfeed._has_news(r) else r) for r in rf_rows]
        status["filings_link"] = {"status": "failed", "asof": None,
                                  "error": f"LINKER_FAILED: {type(e).__name__}: {e}"[:200]}
    rf_unresolved, rf_unresolved_total = redfeed.unresolved_for_latest(rf_doc)
    # flags_by is THE red-flag veto: every row of the run's red flags, either level. The BUY label (step 6), the
    # BUY action (rules.decide), the algo engine and the SELL / WATCH rules all read it. The older loader below
    # (loaders.load_red_flags) only feeds the rank model's news events and news[]; a row it skips is still a veto.
    flags_by = redfeed.levels_by_symbol(rf_rows)
    with tempfile.TemporaryDirectory(prefix="fc_rf_") as td:        # removed again (was left behind every run)
        tmp = Path(td) / "red_flags.json"
        tmp.write_text(json.dumps(rf_doc), encoding="utf-8")
        red_events, red_news, status["red_flags_loader"] = loaders.load_red_flags(
            tmp, now, float(model.get("red_flags_max_age_hours", 96)))
    fixed = {k: v for k, v in rf_cleaned.items() if k != "rows" and v}
    if fixed:
        status["red_flags_loader"]["cleaned"] = fixed
    feed_ok = bool(rf_summary["official_ok"]) or newsfeed.any_paper_read(papers)

    # ---------- 4. rank ----------
    reg = prices.regime(ps, asof, int(model.get("ema_span", 200)), label, calendar=calendar, cfg=model)
    idx_ok = reg.get("asof") == asof and not reg.get("reason")
    status["nse_mcp_index"] = {"status": "ok" if idx_ok else "failed",
                               "error": None if idx_ok else (reg.get("reason") or f"NIFTY 50 last bar {reg.get('asof')}"),
                               "asof": reg.get("asof")}
    scored, excluded, closes_by, price_flags, history_syms = [], [], {}, {}, set()
    data_gate = {}               # 04-6: {symbol: why its price data is not clean}, [] = clean (whatever the liquidity screen)
    for u in universe:
        sym, m = u["symbol"], meta[u["symbol"]]
        lr = liq["by_symbol"].get(sym) or {}
        p = prices.symbol_prices(ps, sym, asof, calendar, model)
        price_flags[sym] = p["flags"]
        data_gate[sym] = [] if p["ok"] else [str(x) for x in p["reasons"]] or ["PRICE_DATA_NOT_CLEAN"]
        if p["closes"]:
            closes_by[sym] = p["closes"]
        lc = p.get("last_close")
        if lc is not None:
            history_syms.add(sym)          # price_history also for unranked rows with a usable close (D22b trail)
        src = f"{label} get_stock_history (market-data store, split/bonus adjusted)"
        if lr.get("status") in OUT_BY_TRADING:
            # G157 (AR-E16): every excluded row keeps the price flags (demerger, cash event...) the browser reads
            excluded.append(_excluded(sym, m, [OUT_BY_TRADING[lr["status"]]], [], src, p["last"], "AVOID",
                                      [f"LIQUIDITY_RANK_{lr.get('liquidity_rank')}"] + p["flags"], close=lc))
            continue
        if lr.get("status") != "KEEP":
            excluded.append(_excluded(sym, m, ["LIQUIDITY_DATA_MISSING"], ["liquidity"], src, p["last"],
                                      flags=p["flags"], close=lc))
            continue
        if not p["ok"]:
            excluded.append(_excluded(sym, m, p["reasons"], p["missing"], src, p["last"], flags=p["flags"], close=lc))
            continue
        if u["is_financial"] and u["financial_type"] == "":
            excluded.append(_excluded(sym, m, ["LENDER_TYPE_UNRESOLVED"], ["financial_type"], src, p["last"],
                                      flags=p["flags"], close=lc))
            continue
        f = fund_rows.get(sym, {})
        scored.append({"symbol": sym, "is_financial": u["is_financial"],
                       "quality": qsc.get(sym) or {"score": None, "status": None},
                       "fundamentals": {k: f.get(k) for k in loaders.ALL_FUND_FIELDS}, "closes": p["closes"],
                       "news": {"feed_available": feed_ok, "events": red_events.get(sym, [])}})
    cfg = {"top_n": int(model["top_n"]), "hold_rank": int(model["hold_rank"]), "ema_span": int(model.get("ema_span", 200)),
           "quality_source": quality_source, "rank_method": model.get("rank_method", "zscore"),
           "financials_model": bool(model.get("financials_model", False)),
           "min_peer_group": int(model.get("min_peer_group", 1))}
    ranked = rank_universe(scored, regime=reg, weights=model["weights"], cfg=cfg) if scored else []

    # ---------- 5. scorecard (D18) + tilt ----------
    gone = []
    all_days = newsfeed.load_window(news_dir, edition, 36500, bad=gone)
    if gone:                                                    # LA03-1
        notes.append("SCORECARD_DAYS_MISSING: the expert calls of these days cannot be read: " + "; ".join(gone)[:400])
    # G030 (Dec10, ST7-3): each call is priced from the first session that starts after its facts file was published
    # (the file's generated_at_ist); the VWAP takes the raw volume (ps.raw) and the adjusted bar's adj_factor
    published = {d: doc.get("generated_at_ist") for d, doc in all_days}
    sc_calls = [{**c, "published_ist": published.get(c["edition_date"])} for c in newsfeed.calls_from(all_days)]
    sc_calls, sc_held = newsfeed.scorable_calls(sc_calls)       # D96: Gemini calls wait for the pass mark
    sc = scorecard.build(sc_calls, bars_adj=ps.adj, bars_raw=ps.raw,
                         index_bars=ps.index(prices.BENCHMARK_INDEX_FILE), calendar=calendar, asof=asof,
                         cfg=model["scorecard"])
    sc["rules"]["calls_held_back_unverified"] = sc_held
    if "scorecard" in leave_out:
        sc["rows"] = []
    tilts = {} if "scorecard" in leave_out else scorecard.rank_tilts(sc, {r["symbol"]: r["rank"] for r in ranked}, model["scorecard"])
    if tilts:
        _relabel(ranked, tilts, cfg, reg["state"])

    # ---------- 6. freshness / kill switch ----------
    paused = bool(model.get("paused"))
    nnb = []
    if paused:
        nnb.append("PAUSED")
    if stale_reasons:
        nnb.append("STALE_DATA")
    if store_incomplete:
        nnb.append("STORE_INCOMPLETE")
    if reg["state"] != "RISK_ON":
        nnb.append("REGIME_" + reg["state"])
    if not feed_ok:
        nnb.append("RED_FLAG_CHECK_INCOMPLETE")
    if sess["blocking"]:
        nnb.append("SESSION_MISMATCH")
    if quality_source == "nse_quality_lists" and status["quality_lists"]["status"] != "ok":
        nnb.append("QUALITY_LISTS_STALE" if status["quality_lists"]["status"] == "stale" else "QUALITY_LISTS_MISSING")
    if quality_source == "own_score" and status["company_figures"]["status"] != "ok":
        nnb.append("QUALITY_FIGURES_MISSING")
    try:
        ledger = led.Ledger(ledger_dir, allow_synthetic=synthetic) if ledger_dir is not None else None
        if ledger:
            ledger.renames = led.rename_map(syms)               # 01-1: a renamed holding under its current symbol
        status["paper_ledger"] = {"status": "ok" if ledger else "disabled",
                                  "error": None if ledger else "no paper-ledger checkout", "events": len(ledger.events) if ledger else 0}
    except led.LedgerError as e:
        # fail closed (S9): no ledger = no model-portfolio actions at all, sells included, and no new buys. The
        # status text says so (CODE-08: a half-written last line used to make the sells vanish without a word).
        ledger = None
        status["paper_ledger"] = {"status": "failed", "error": ("LEDGER_INVALID: " + str(e))[:400]}
        nnb.append("LEDGER_INVALID")
    if store_check:
        # G272 (AR-O30): the workflow's market-data check; NOT_VERIFIED = neither the head nor market-data-prev is a
        # verified store -> no new buys (FALLBACK_PREV = a verified older store is used: a note only, further down)
        status["market_data_verify"] = dict(store_check["source"])
        if store_check.get("no_new_buys"):
            nnb.append("STORE_NOT_VERIFIED")

    n_ranked = sum(1 for r in ranked if r["rank"] is not None)
    min_u = int(model.get("min_universe_for_buy", 100))
    if weekly and n_ranked < min_u:
        # last audit 1 (LA03-7): a check that can rank nothing is no check. The rank sells of the one before stay, a later run of this
        # close makes it (CODE-07), and the run list says that this one did not (weekly_check false)
        weekly = False
        notes.append(f"WEEKLY_CHECK_NOT_MADE: only {n_ranked} stocks could be ranked on the close of {asof} (at least {min_u}); the rank sells of the "
                     "check before stay")
    prev = _prev_ranks(ledger_dir, asof)
    removed = {} if every else prices.universe_removed(ps.manifest.get("universe"))      # G141 (B2-3)
    stale_buy_reason = {"PAUSED": "PAUSED_NO_NEW_BUYS", "STALE_DATA": "STALE_DATA_NO_NEW_BUYS",
                        "RED_FLAG_CHECK_INCOMPLETE": "RED_FLAG_CHECK_INCOMPLETE", "LEDGER_INVALID": "LEDGER_INVALID",
                        "STORE_NOT_VERIFIED": "STORE_NOT_VERIFIED"}
    for r in ranked:
        sym = r["symbol"]
        r.update(meta[sym])
        r["prev_rank"] = prev.get(sym)
        if r["decision"] == "BUY" and n_ranked < min_u:
            r["decision"] = "HOLD"
            r["reasons"].append("UNIVERSE_TOO_SMALL")
        if flags_by.get(sym):
            # the veto comes from the run's own red-flag rows, not from a second loader (CODE-04)
            for t in sorted({f["type"] for f in flags_by[sym] if f.get("type")}):
                if f"ADVERSE_EVENT:{t}" not in r["flags"]:
                    r["flags"].append(f"ADVERSE_EVENT:{t}")
            if r["decision"] == "BUY":
                r["decision"] = "HOLD"
                if "NEWS_VETO_REVIEW_REQUIRED" not in r["reasons"]:
                    r["reasons"].append("NEWS_VETO_REVIEW_REQUIRED")
        for fl in price_flags.get(sym, []):
            r["flags"].append(fl)
            # G001 phase 1 (B1-1): prices.symbol_prices already leaves such a stock unranked (INSUFFICIENT_DATA,
            # DEMERGER_UNADJUSTED_REVIEW); this guard stays as a second line in case a ranked row ever carries it
            if fl.startswith("DEMERGER_UNADJUSTED_REVIEW") and r["decision"] == "BUY":
                r["decision"] = "HOLD"
                r["reasons"].append("DEMERGER_UNADJUSTED_REVIEW")
            if fl.startswith("SURVEILLANCE_SERIES") and r["decision"] == "BUY":
                # batch 6A.7: latest bar in series BE / BZ -> no new buy (the paper ledger does not buy it either)
                r["decision"] = "HOLD"
                r["reasons"].append("SURVEILLANCE_SERIES")
        if sym in removed or (None in removed and r["decision"] == "BUY"):
            # G141 (B2-3): NSE's fresh Nifty 500 list no longer has the stock (or the removed list was not complete):
            # no new BUY until the reviewed universe file is merged; a held stock keeps its sell rules
            r["flags"].append("UNIVERSE_REMOVED_PENDING_REVIEW")
            if r["decision"] == "BUY":
                r["decision"] = "HOLD"
                r["reasons"].append("UNIVERSE_REMOVED_PENDING_REVIEW")
        if r["decision"] == "BUY":
            for k in nnb:
                if k in stale_buy_reason:
                    r["decision"] = "HOLD"
                    r["reasons"].append(stale_buy_reason[k])
        f = fund_rows.get(sym)
        if f and f.get("stale"):
            r["flags"].append("FUNDAMENTALS_STALE")
        price = r["components"].setdefault("price", {})
        price.setdefault("close", round(closes_by[sym][-1], 4) if closes_by.get(sym) else None)
        e = ps.entry(sym)
        r.update(source=f"{label} get_stock_history (market-data store, split/bonus adjusted)", asof=asof,
                 fundamentals_source=(f or {}).get("source") or r["components"].get("quality_source"),
                 fundamentals_asof=(f or {}).get("asof") or r["components"].get("quality_asof"),
                 corporate_actions_applied=list((e.get("corporate_actions") or {}).get("applied") or []))
    for r in ranked + excluded:
        sym = r["symbol"]
        c = closes_by.get(sym) or []
        price = (r.get("components") or {}).get("price") or {}
        r["triage_inputs"] = {"rank": r["rank"],
                              "below_200dma": None if "above_ema200" not in price else not price["above_ema200"],
                              "return_12m_pct": round(100 * (c[-1] / c[-253] - 1), 2) if len(c) >= 253 else None,
                              "red_flags": sorted({e["type"] for e in red_events.get(sym, [])}
                                                  | {f["type"] for f in flags_by.get(sym, []) if f.get("type")})}
        r.setdefault("prev_rank", prev.get(sym))
        ca = prices.corporate_actions_block(ps.entry(sym), [b["date"] for b in ps.adj(sym) if b["date"] <= asof and b.get("close")])
        if ca:
            r["corporate_actions"] = ca
    watch = sorted(ranked, key=lambda r: (r["rank"] is None, r["rank"] or 0, r["symbol"])) + \
        sorted(excluded, key=lambda r: r["symbol"])

    # ---------- 7. ledger, fills, decisions ----------
    start_value = float(model["paper_ledger"]["start_value_inr"])
    actions, orders, fills, to_persist, catch_up = [], [], [], [], None
    stopped = []                                    # LA12-5: waiting BUYs cancelled before the open
    lost, late, late_now = [], {}, set()            # P12-1: closes no run recorded, and the stop-losses that fired on them; LA03-3
    no_slot = []                                    # 01-2: BUYs of a repeat run left out, the slots are taken
    data_gaps = []                                  # G033: this weekly check's data-gap WATCH DATA rows
    finished = (clock() if clock else now).astimezone(IST)
    valid = actions_valid_from(finished, execute_at, holidays, signal_close=asof)
    # G041 (MB-3): NSE dividends and idle-cash T-bill interest are derived in every replay that feeds the model's
    # cash (fills, decide, NAV) - never written as events, so nothing is back-dated
    income_error = None
    try:
        income = rules.store_income(ps, calendar, costs, asof)
    except Exception as e:  # noqa: BLE001  (lead review: income must never stop the run)
        print(f"::warning::model income source failed ({type(e).__name__}: {e}); NAV without income")
        income = None
        # AR-D35 (Check 2; D112 (11)): the failure is a run note and INCOME_ERROR below - missing, never a silent Rs 0
        income_error = f"model income source failed ({type(e).__name__}: {str(e)[:160]}); NAV without income"
        notes.append("MODEL_INCOME_FAILED: " + income_error)
    if ledger is not None:
        fills = rules.process_fills(ledger.current(), ps, asof, holidays, start_value=start_value,
                                    liq_rank=liq_rank, costs=costs, income=income, sell_rules=sr, calendar=calendar)
        # last audit 1 (LA12-5): a BUY that waits for today's open and that this morning list blocks by a flag or the pause
        stopped = rules.cancel_blocked_buys(led.replay(ledger.current() + fills, start_value)["pending"], flags_by, paused,
                                            finished) if persist and mode == "morning" else []
        fills = fills + stopped
        # orders already recorded for THIS signal session (the evening run's, or a re-run's) are decided again and
        # de-duplicated by order id, so the morning run on the same close publishes the same actions and appends
        # only red-flag exits the evening run did not have
        state = led.replay([e for e in ledger.current() + fills
                            if not (e["event"] == "ORDER" and e.get("signal_date") == asof)], start_value,
                           income=income)
        inc = state.get("income") or {}
        status["paper_ledger"].update(
            out_of_date_fills=led.out_of_date_fills(ledger.events + fills),                       # G063
            estimated_fills=led.estimated_fills(ledger.events + fills),                           # G156
            model_cash_income={"rule": "NSE DIVIDEND rows (store manifest, NSE MCP get_corporate_actions) per raw share held "
                            "on the ex-date, and the in-force 91-day T-bill yield on idle cash (costs_tax.json), "
                            "derived in the replay from the first fill (G041)",
                    "dividends_credited": len(inc.get("credits") or []),
                    "from": inc.get("from"), "to": inc.get("to"),
                    # AR-D32 (Check 2; D112 (1), G041): held-stock dividend rows with no readable amount, counted as
                    # the backtest's DIVIDEND_AMOUNT_UNPARSED:n (the flags name each symbol)
                    "unparsed_count": len(inc.get("unparsed") or []),
                    "flags": list(inc.get("flags") or (["INCOME_ERROR"] if income_error else [])),
                    **({"error": income_error} if income_error else {})})
        try:        # DH-4 (G167): closed lots of the model ledger per setup grade (fills tagged since DH-4)
            from decision import setup_grade as _sg
            status["paper_ledger"]["grade_split"] = _sg.ledger_split(state)
        except Exception as e:  # noqa: BLE001 - information only
            status["paper_ledger"]["grade_split"] = {"status": "failed", "error": f"{type(e).__name__}: {e}"[:160]}
        rows_by = {r["symbol"]: r for r in watch}
        views_today = newsfeed.views_for_day(fdoc, holidays)
        calls = {}
        for v in views_today:
            if v["kind"] == "STOCK_CALL" and v.get("symbol"):
                calls.setdefault(v["symbol"], []).append(v)
        sv = newsfeed.sector_views(all_days,
                                   int(model["scorecard"].get("theme_expiry_trading_days", 60)),
                                   lambda day: sum(1 for d in calendar if day < d <= asof))
        ctx = {
            "asof": asof, "execute_at": execute_at, "weekly": weekly, "paused": paused,
            "no_new_buys": bool(nnb), "rows": rows_by, "outside": outside,
            "flags": flags_by, "state": state, "ps": ps, "sell_rules": sr, "start_value": start_value,
            "costs": costs, "label": label, "sector_views": sv, "calls": calls,
            "notes": notes,               # G032 PARTLY_ESTIMATED / G126 ESTIMATED_DEMERGER run notes
            "cash_event_unread_watch_sessions": model.get("cash_event_unread_watch_sessions"),   # G158
            "price_history_sessions": model.get("price_history_sessions"),                       # G159 review M1
            "universe_removed": removed,                                                      # G141
            "profit_review": model.get("profit_review"), "liq_rank": liq_rank,                # D22e (G035)
            "data_gap_weeks": data_gap_weeks(ledger_dir, asof), "data_gaps": data_gaps}
        # CODE-07 catch-up changes S9 in one case; ON by Jay's decision 19 of 10 Dec 2026 (model.json
        # ledger_catch_up_after_missed_evening; PROJECT_MASTER section 10.8), for every close since D250 (P12-1).
        # 01-3: a morning run never does it on an unverified store - the orders then wait for the verified one; an evening
        # run records its sells on such a store anyway, and is the last one that sees these closes
        make_up = model.get("ledger_catch_up_after_missed_evening") is True and mode in ("evening", "morning")
        unchecked = make_up and mode == "morning" and bool((store_check or {}).get("no_new_buys"))
        if make_up and not unchecked:
            lost, by_price = missed_closes(ledger, calendar, asof), late_prices(ledger, asof)
            late = rules.missed_stops(ctx, lost, {d: s for d, s in by_price.items() if d < asof})
            late_now = by_price.get(asof, set()) - set(rules.without_close(state, ps, asof))
        actions, orders = rules.decide({**ctx, "missed_stops": late})
        if persist and mode in ("evening", "morning"):
            # fills of earlier orders are observed opens (date <= asof): either run may record them, once
            catch_up = missed_evening_run(mode, weekly, ledger, asof) if make_up and not unchecked else None
            to_persist = fills + orders_to_record(mode, orders, ledger, finished, holidays, catch_up=catch_up,
                                                  fills=fills, sell_rules=sr, skipped=no_slot, late=late_now)
            if no_slot:
                notes.append("RERUN_BUY_NOT_RECORDED: " + ", ".join(o["symbol"] for o in no_slot) + f" - an earlier run "
                             f"already recorded orders on the close of {asof} and they fill the model's free slots (01-2)")
    else:
        views_today = newsfeed.views_for_day(fdoc, holidays)
        sv = []

    # ---------- 7b. when the actions are valid; which open the paper orders fill at ----------
    new_orders = [e for e in to_persist if e["event"] == "ORDER"]
    if new_orders:
        fill_at = sorted({e["execute_date"] for e in new_orders})
        valid["paper_orders_session"] = fill_at[0]
        valid["paper_orders_note"] = (
            f"{len(new_orders)} paper order(s) recorded by this {mode} run at {finished:%Y-%m-%d %H:%M} IST; they fill "
            f"at the {' / '.join(fill_at)} open, the next open after recording (model portfolio, branch "
            "paper-ledger; S9 never back-dated)."
            + (f" Catch-up: {catch_up if 'made no' in catch_up else 'no evening run recorded on this close'}." if catch_up and any(e.get("catch_up") and e["signal_date"] == asof
                                                                                       for e in new_orders) else "")
            + (f" Late price: {', '.join(came)[:60]}." if (came := sorted({e["symbol"] for e in new_orders if str(e.get("catch_up") or "").startswith(rules.LATE_PRICE)}))
               else "")
            + (f" {len(no_slot)} BUY(s) not recorded: no free slot." if no_slot else ""))
    else:
        valid["paper_orders_session"] = None
        why = ("not persisted" if not persist else
               "no paper ledger" if ledger is None else
               "the weekly job records no orders; the evening run records buys, sells and trims" if mode == "weekly" else
               catch_up + ", so its sells and trims were checked too; no rule fired" if catch_up else
               "the morning run records only red-flag exits (D22c); none were new today" if mode == "morning" else
               "no rule fired")
        valid["paper_orders_note"] = f"No paper orders recorded by this {mode} run ({why})."
        # G038: orders were decided but every one is already in the ledger (a re-run, or the other run recorded it)
        if (persist and ledger is not None and mode in ("evening", "morning") and orders
                and all(ledger.has_order(o["order_id"]) for o in orders)):
            first = next((e for e in ledger.events if e["event"] == "ORDER" and e["order_id"] == orders[0]["order_id"]),
                         {})
            when = str(first.get("recorded_ist") or "")[:16].replace("T", " ")
            by = first.get("recorded_by")
            already = (f"the {len(orders)} order(s) for this close were already recorded"
                       + (f" by the {by} run" if by else "") + (f" at {when} IST" if when else "") + ".")
            if mode == "morning":      # keep the morning rule's own meaning (red-flag exits only), add the fact
                valid["paper_orders_note"] += " Also: " + already[0].upper() + already[1:]
            else:                      # evening: "no rule fired" would be untrue, so the fact replaces it
                valid["paper_orders_note"] = f"No new paper orders from this {mode} run: {already}"
        elif no_slot:
            valid["paper_orders_note"] = (f"No new paper orders from this {mode} run: {len(no_slot)} BUY(s) of this later "
                                          "list not recorded, the orders an earlier run recorded for this close already "
                                          "fill the model's free slots.")
    if stopped:
        names = ", ".join(e["symbol"] for e in stopped[:4]) + (f" and {len(stopped) - 4} more" if len(stopped) > 4 else "")
        valid["paper_orders_note"] = (f"Cancelled before the open: BUY {names} (a red flag or the pause blocks new buys). "
                                      + valid["paper_orders_note"])[:300]
        notes.extend(f"PAPER_BUY_CANCELLED: {e['symbol']}: {e['reason']}" for e in stopped)
    if ledger is not None and persist and mode in ("evening", "morning"):
        # P12-1 (D250): a lost evening run is said on the page and in the log, also when nothing had to be sold
        hit = sorted(s for s, x in late.items() if x["why"] == rules.NO_RUN)
        said = lost and (f"No evening run was recorded on {_closes_text(lost)}: the stop-losses of "
                         f"{'that close' if len(lost) == 1 else 'those closes'} were checked now, "
                         f"{(', '.join(hit) if len(hit) < 4 else f'{len(hit)} stocks') or 'none'} hit.")
        if unchecked:
            wait = missed_closes(ledger, calendar, asof) + ([asof] if missed_evening_run(mode, weekly, ledger, asof) else [])
            said = wait and f"No evening run was recorded on {_closes_text(wait)}: its sells wait for a checked price store."
        if said:
            text = valid["paper_orders_note"] + " " + said
            valid["paper_orders_note"] = (text if len(text) <= 300 else text.replace(
                " (model portfolio, branch paper-ledger; S9 never back-dated)", ""))[:300]
            notes.append("LOST_EVENING_RUN: " + said)
    if ledger is not None and weekly and mode != "evening" and not nnb and not catch_up and any(a["action"] == "BUY" for a in actions):
        # last audit 1 (LA03-9): the buys of the week are decided by the evening run of its last close (D250 (6)); blocked then = lost, and said
        mine = [r for r in (ledger.anchor or {}).get("runs") or [] if isinstance(r, dict) and r.get("data_asof") == asof
                and (r.get("mode") == "evening" or r.get("catch_up")) and r.get("weekly_check") is not False]
        if mine and all(r.get("buys_blocked") for r in mine):
            codes = mine[-1]["buys_blocked"]
            why = "; ".join(tl.BLOCK_TEXT.get(c, c) for c in codes[:2]) + (f" and {len(codes) - 2} more" if len(codes) > 2 else "")
            text = f"The paper portfolio buys nothing this week: new buys were blocked at its weekly check on the close of {asof} ({why})."
            valid["paper_orders_note"] = (text + " " + valid["paper_orders_note"] if new_orders else text)[:300]
            notes.append("WEEKLY_BUYS_LOST: " + text)
    if valid["reason"] == "MARKET_HOURS":
        for a in actions:
            a["execute_at"] = f"today {valid['session_date']} at live prices (market open; signal close {asof})"
    elif valid["reason"] == "AFTER_CLOSE":
        for a in actions:
            a["execute_at"] = f"open {valid['session_date']} (published after the {execute_at} close)"
        notes.append(f"AFTER_CLOSE: finished {valid['run_finished_ist']}, after the {execute_at} 15:30 close; "
                     f"actions valid from the {valid['session_date']} open")

    # ---------- 7c. W5 algo engine: today's strategy signals + open-signal tracking (fail closed) ----------
    in_500 = [u["symbol"] for u in universe if u["in_nifty500"]]
    algo_scored = scored
    if every:                                         # the algo part as with the 500: its own screen too (the lowest 10% of them go)
        kept = {s for s, r in prices.liquidity_screen(ps, in_500, asof)["by_symbol"].items() if r["status"] == "KEEP"}
        algo_scored = [r for r in scored if r["symbol"] in kept]
    from algo import live as algo_live
    algo_sec, algo_side, status["algo_engine"] = algo_live.not_available(
        asof, "its part of the list failed the list's own check, so it was left out") if "algo" in leave_out else _algo_section(
        ps=ps, asof=asof, scored=algo_scored, universe=in_500, meta=meta, model=model, regime_state=reg["state"],
        nnb=nnb, paused=paused, flags_by=flags_by, price_flags=price_flags, ledger_dir=ledger_dir, mode=mode,
        persist=persist, label=label, stats_file=algo_stats_file, data_gate=data_gate, removed=removed,
        prev_algo=(prev_doc or {}).get("algo"))
    notes += [f"ALGO_FILE_DAMAGED: {why}; it is not written over (README section 5)" for why in status["algo_engine"].get("damaged_files") or []]

    # ---------- 8. side files ----------
    side = dict(algo_side)
    if ledger is not None:
        # CODE-08: the ledger's length and head hash once this run's events are appended. Published in the status
        # (hash in groups of 4: the public file refuses long digit runs) and, for a persisted run, written to
        # ledger_anchor.json so the next run can see a shortened or rewritten ledger.
        after = ledger.anchor_after(to_persist)
        status["paper_ledger"].update(events=after["events"], head_sha=led.grouped(after["head_sha"]) or None,
                                      anchor="checked" if ledger.anchor is not None else "none (first run)")
        prev_runs = [r for r in (ledger.anchor or {}).get("runs") or [] if isinstance(r, dict)]
        # AUD-A-02 (audit A, 12 Dec 2026): a repeat run of the same mode on the same close that appends no event
        # leaves ledger_anchor.json as it is (a rewrite with only a new time and an extra 'runs' row made the
        # evening ledger tag fail with "same name, other content").
        # 01-3: read by missed_evening_run. audit #3 A8: a morning run on a weekly close that did not catch up made no
        # weekly check either, so the missed-check line must still come
        note = {} if weekly and (mode != "morning" or catch_up) else {"weekly_check": False}
        repeat_no_event = (not to_persist and ledger.anchor is not None
                           and ledger.anchor.get("events") == after["events"]
                           and ledger.anchor.get("head_sha") == after["head_sha"]
                           and _same_run_noted(prev_runs, asof, mode, did_weekly=not note, caught_up=bool(catch_up)))
        if repeat_no_event and persist:
            notes.append(f"PAPER_LEDGER_ANCHOR_KEPT: a repeat {mode} run on the close of {asof} added no ledger event; "
                         "ledger_anchor.json is not rewritten (AUD-A-02)")
        if persist and not repeat_no_event:
            runs = list(prev_runs)
            runs.append({"data_asof": asof, "mode": mode, "recorded_ist": finished.isoformat(timespec="seconds"),
                         "orders": sum(1 for e in to_persist if e["event"] == "ORDER"),
                         "fills": sum(1 for e in to_persist if e["event"] != "ORDER"),
                         **note,
                         **({"no_close": gone} if (mode == "evening" or catch_up) and (gone := rules.without_close(state, ps, asof)) else {}),
                         **({"buys_blocked": list(nnb)} if nnb and weekly and (mode == "evening" or catch_up) else {}),
                         **({"catch_up": True} if catch_up or any(e.get("catch_up") for e in to_persist) else {})})
            # Batch O (O.8): the MODEL portfolio's value on this close, for the daily ledger tag (engine/ops/
            # ledger_tag.py). None when one position cannot be valued (never a guess).
            nav_now, _ = rules.nav(led.replay(ledger.current() + to_persist, start_value, income=income), ps, asof)
            side[led.ANCHOR] = {"schema": 1, **after, "written_ist": finished.isoformat(timespec="seconds"),
                                "written_by": mode, "data_asof": asof,
                                "nav_inr": round(nav_now, 2) if nav_now is not None else None,
                                "runs": runs[-led.ANCHOR_RUNS_KEPT:],
                                "note": "Paper ledger anchor (MODEL portfolio only): a ledger shorter than `events`, "
                                        "or whose line `events` has another hash, is refused (LEDGER_INVALID)."}
    if (mode in ("morning", "weekly") or weekly) and persist and n_ranked < min_u:
        notes.append(f"RANK_FILE_NOT_WRITTEN: only {n_ranked} stocks could be ranked on the close of {asof}")       # LA03-7
    elif (mode in ("morning", "weekly") or weekly) and persist:
        # P12-2 (D250): the evening run of the week's last close stores its ranks too, so the check does not hang on Monday's list
        side[f"ranks/{asof}.json"] = {"asof": asof, "ranks": {r["symbol"]: r["rank"] for r in ranked if r["rank"]},
                                      "no_rank": sorted(r["symbol"] for r in watch if r["rank"] is None
                                                        and r["decision"] == "AVOID" and r.get("asof") == asof)}
    if mode == "weekly" and persist and "LEDGER_INVALID" in nnb:
        # audit 1 (P3-7): a weekly file of an empty portfolio would look real and start the count of weeks without data again
        notes.append("WEEKLY_FILE_NOT_WRITTEN: the paper ledger failed its check")
    elif mode == "weekly" and persist and not weekly:
        # last audit 1 (LA03-6): without the week's last close there was no check, and the count of weeks with a data gap must not start again
        notes.append(f"WEEKLY_FILE_NOT_WRITTEN: no weekly check was made on the close of {asof}")
    elif mode == "weekly" and persist:
        state_now = led.replay((ledger.current() if ledger else []) + fills, start_value, income=income)
        total, _ = rules.nav(state_now, ps, asof)
        side[f"weekly/{asof}.json"] = {
            "signal_session": asof, "execute_at": execute_at,
            "rank_exit_list": [a for a in actions if a["rule"] in ("D22a", "D22f")],
            # G033: held stocks whose rank exit was not checked (data gap); the next weekly runs count from it
            "data_gap_list": data_gaps,
            "buy_list": [a for a in actions if a["action"] == "BUY"],
            "scorecard": sc["rows"],
            "model_portfolio": {"value_inr": round(total, 2) if total is not None else None,
                                "start_value_inr": start_value, "positions": len(state_now["positions"]),
                                "return_pct_pre_tax_after_costs":
                                    round(100 * (total / start_value - 1), 3) if total is not None else None,
                                "note": "Paper ledger only; tax and the Nifty 50 TRI comparison come in Steps 4/6."}}

    # Batch B4 (L.1, 10.18 B4-3..B4-6): the forward paper clock - MODEL value + the official TRI levels, the 50/50
    # blend and the index-fund tax shadow from its start session; side file paper_clock.json on paper-ledger and
    # latest.json performance.paper_clock (returns only). Never stops the run.
    clock_block = None
    if ledger is not None:
        try:
            from decision import paper_clock
            pc = paper_clock.build(ledger_dir=ledger_dir, calendar=calendar, asof=asof, persist=persist, costs=costs,
                                   bench_dir=benchmarks_dir, events=ledger.current() + to_persist, ps=ps,
                                   start_value=start_value, now=finished)
            if pc["side"] is not None:
                side[paper_clock.FILE] = pc["side"]
            clock_block = pc["public"]
        except Exception as e:                       # noqa: BLE001 - the clock must never stop the list
            clock_block = {"schema": "paper-clock-1", "status": "FAILED", "asof": asof,
                           "reason": f"paper clock not worked out ({type(e).__name__}: {str(e)[:160]})"}
            notes.append("PAPER_CLOCK_FAILED: " + clock_block["reason"])

    # ---------- 9. assemble ----------
    navs, nav_status = mf_nav.fetch_navs(list(mf_codes), get=nav_get, today=now.date()) if mf_codes else ([], {})
    status.update(nav_status)
    mf_doc = None
    if benchmarks_dir is not None and any(n.get("tracks") for n in navs):
        # G071: the weekly 1-year tracking difference (benchmarks-weekly -> engine/config/benchmarks/mf_tracking.json)
        mf_doc = mf_tracking.load(Path(benchmarks_dir) / mf_tracking.FILE)
        mf_tracking.attach(navs, mf_doc, today=now.date())
    if synthetic:
        for n in navs:
            n["source"] = "SYNTHETIC_TEST_ONLY " + n["source"]
    hol = {"status": (holidays or {}).get("status", "disabled"), "error": (holidays or {}).get("error")}
    if hol["status"] == "ok" and expected.year not in holidays["years"]:
        hol = {"status": "stale", "error": f"no NSE holiday list for {expected.year} yet"}
    # CODE-11 / DATA-15: next year's list missing = a loud note (source status, freshness.notes, the run log). The
    # dates themselves are never guessed.
    fresh_notes = []
    hol_note = cal.holiday_list_note(now.date(), holidays)
    if hol_note:
        hol.update(status="stale", reason=hol_note["code"], error=hol_note["text"],
                   listed_years=sorted(holidays.get("years") or []))
        fresh_notes.append({"code": hol_note["code"], "text": hol_note["text"]})
        notes.append(f"{hol_note['code']}: {hol_note['text']}")
    status["nse_holiday_calendar"] = hol
    if store_check and store_check.get("note"):
        # G272: STORE_FALLBACK_PREV (older verified store used) or STORE_NOT_VERIFIED (no new buys) - amber line
        fresh_notes.append({"code": store_check["note"]["code"], "text": store_check["note"]["text"][:400]})
        notes.append(f"{store_check['note']['code']}: {store_check['note']['text']}")
    # Batch O (O.4): every hand-maintained constant's end date (engine/ops/expiry.py). Each expired one is an
    # amber note "out of date since <date>"; the numbers it feeds are blocked where they are computed (costs_tax,
    # latest21.benchmark_tri, the website's tcv). The holiday list has its own HOLIDAY_LIST_MISSING note; a quality
    # snapshot kept fresh by the weekly refresh (S3 verified_on) is not out of date.
    if q_note and q_note.get("code") and q_note.get("text"):
        fresh_notes.append({"code": str(q_note["code"]), "text": str(q_note["text"])[:400]})
        notes.append(f"{q_note['code']}: {q_note['text']}")
    exp_rows = expiry.report(asof, costs=costs, quality=status.get("quality_lists"))
    status["constants_expiry"] = expiry.summary(exp_rows, asof)
    for r in exp_rows:
        if not r["expired"] or r["family"] == "holiday_list":
            continue
        if r["family"] == "quality_lists" and status.get("quality_lists", {}).get("status") == "ok":
            continue
        fresh_notes.append({"code": expiry.note_code(r), "text": expiry.note_text(r)})
        notes.append(f"{expiry.note_code(r)}: {expiry.note_text(r)}")
    status["session_check"] = {"status": {"ok": "ok", "unchecked": "stale"}.get(sess["status"],
                                                                        "failed" if sess["blocking"] else "stale"),
                               "error": None if sess["status"] == "ok" else sess["text"][:400],
                               **{k: sess[k] for k in ("blocking", "asof", "mcp_session", "checked_from",
                                                       "mismatches", "special_sessions_seen", "unchecked_years")},
                               "state": sess["status"]}
    if sess["status"] == "mismatch":
        fresh_notes.append({"code": "SESSION_MISMATCH", "text": sess["text"][:400]})
        notes.append(f"SESSION_MISMATCH: {sess['text']}")
    elif sess["status"] == "unchecked" and (holidays or {}).get("status") == "ok":
        fresh_notes.append({"code": "SESSION_CHECK_UNCHECKED", "text": sess["text"][:400]})
    status["rss_business_standard"] = {"status": "disabled", "error": "direct RSS blocked from GitHub Actions (HTTP "
                                       "403, probe 9 Dec 2026); the Google News route was dropped on 19 Dec 2026 "
                                       "(G255 (a), D144: robots.txt disallows it), so no BS headlines are read"}
    status["nse_filings_rss"] = {"status": "disabled", "error": loaders.BLOCKED_FROM_CI}
    status["engine_mode"] = {"status": "ok", "error": None, "mode": mode, "weekly_check": weekly,
                             "orders_recorded": sum(1 for e in to_persist if e["event"] == "ORDER"),
                             "fills_recorded": sum(1 for e in to_persist if e["event"] in ("FILL", "CANCEL")),
                             "catch_up": next((e["catch_up"] for e in to_persist if e.get("catch_up")), None)}
    bench = latest21.benchmark_tri(benchmarks_dir, asof) if benchmarks_dir is not None else \
        {"status": "ok" if (tri_file and Path(tri_file).exists()) else "missing", "error": None}
    perf = latest21.performance_block(bench, asof, calendar)
    if clock_block is not None and isinstance(perf, dict):
        perf["paper_clock"] = clock_block
    if benchmarks_dir is not None:
        status["benchmark_tri"] = latest21.benchmark_status(bench, perf)
    if every:
        need = int(model.get("lookback_sessions", 253))
        status["company_list"].update(
            ranked=n_ranked, below_trading_limit=sum(1 for r in excluded if r["reasons"] == ["BELOW_TRADING_LIMIT"]),
            waiting_for_history=sum(1 for r in watch if "price_history_sessions" in r["missing"]), sessions_needed=need)
        text = companies_mod.rename_note(every["status"])
        if text:
            fresh_notes.append({"code": "RENAME_TO_REVIEW", "text": text})
            notes.append(f"RENAME_TO_REVIEW: {text}")
        if every["status"]["error"]:
            notes.append(f"COMPANY_LIST: {every['status']['error']}")
    doc = {
        "schema_version": SCHEMA_VERSION,
        "model": {k: model[k] for k in ("name", "weights", "top_n", "hold_rank", "min_universe_for_buy", "universe",
                                         "ema_span", "quality_source", "rank_method", "financials_model", "min_peer_group") if k in model}
                 | {"ranked_count": n_ranked} | ({"universe": every["text"]} if every else {}),
        "generated_at_ist": now.isoformat(timespec="seconds"),
        "data_asof": asof,
        "paused": paused,
        "paused_reason": (model.get("paused_reason") or "Kill switch on: hold, no new buys") if paused else None,
        "freshness": {"expected_session": expected.isoformat(), "data_asof": asof, "is_stale": bool(stale_reasons),
                      "stale_reasons": stale_reasons, "no_new_buys": bool(nnb), "no_new_buys_reasons": nnb,
                      # amber notes that block nothing (additive in 2.1): [{code, text}], e.g. HOLIDAY_LIST_MISSING_2027
                      "notes": fresh_notes},
        "regime": reg,
        "actions": actions,
        "actions_valid_from": valid,
        "algo": algo_sec,
        "red_flags": rf_rows,                      # cleaned once by redfeed.clean_doc (step 3)
        # OPS-12 (additive in 2.1): newspaper flags with no NSE symbol in the universe - shown, never acted on
        "red_flags_unresolved": rf_unresolved,
        "red_flags_unresolved_total": rf_unresolved_total,
        "newspapers": latest21.sanitize(papers, latest21.TEXT_LIMITS),
        "newspaper_views": latest21.sanitize(views_today, latest21.TEXT_LIMITS),
        "sector_views": latest21.sanitize(sv, latest21.TEXT_LIMITS),
        "scorecard": latest21.sanitize(sc["rows"], latest21.TEXT_LIMITS),
        "scorecard_rules": sc["rules"],
        "performance": perf,
        "sell_rules": latest21.sell_rules(model),
        "tax_constants": latest21.tax_constants_for(asof, costs, order_day=(_case_sessions(asof, holidays, n=1) or [None])[0]),
        "watchlist": watch,
        "price_history": prices.price_history(ps, sorted(set(closes_by) | history_syms), calendar, asof,
                                              int(model.get("price_history_sessions", 260))),
        "mf_navs": navs,
        "news": loaders.news_section(red_news) + _headline_rows(nf_doc, status.get("news_feeds"), notes),
        "pipeline_status": {"expected_session": expected.isoformat(),
                            "market_open": False if market_note else (True if asof == expected.isoformat() else None),
                            **({"market_closed_reason": market_note} if market_note else {}),
                            "sources": status},
        "disclaimer": loaders.DISCLAIMER + " Actions are for a MODEL (paper) portfolio, never Jay's holdings.",
    }
    # market_outlook is ALWAYS written (audit 9 Dec 2026, WEB-05): null with a reason when no paper gave a market
    # view, so the website can say "not available today" instead of ever showing SAMPLE text for a missing section.
    mo = newsfeed.market_outlook(fdoc)
    doc["market_outlook"] = latest21.sanitize(mo, latest21.TEXT_LIMITS) if mo else None
    doc["market_outlook_reason"] = None if mo else latest21.market_outlook_reason(edition, fdoc is not None)
    if synthetic:
        doc["synthetic"] = True
    if not weekly:
        block, status["weekly_ranks"] = weekly_ranks(ledger_dir, now.date().isoformat(), holidays)
        if block is not None:
            doc["weekly_ranks"] = block
        else:
            notes.append("WEEKLY_RANKS_MISSING: " + status["weekly_ranks"]["error"])
            # last audit 1 (LA12-8): without them a rank sell of the week is only Wait: said on the list, whatever the reason
            fresh_notes.append({"code": "WEEKLY_RANKS_MISSING", "text": "The ranks of the last weekly check are not there. A stock of yours that was worse than your limit at "
                                "that check says Wait on this list, not Sell, until the next weekly check."})
    _sw2_blocks(doc, ps=ps, symbols=sorted(set(closes_by) | history_syms), asof=asof, status=status,
                evidence_file=evidence_file, notes=notes)
    _mf_review(doc, navs, mf_doc, benchmarks_dir, now, status, notes, store_dir)

    # ---------- 10. news sections + Today's list (additive 2.1; W7 / W9; never stops the run) ----------
    _todays_list(doc, mode=mode, finished=finished, edition=edition, facts_doc=fdoc, news_dir=news_dir,
                 universe_csv=universe_csv, scorecard_rows=sc["rows"], rf_rows=rf_rows, now=now,
                 filings_root=rf_summary.get("filings_root"), lookback=lookback, status=status,
                 link_items=link_items, link_latest=link_latest, linker_failed=status["filings_link"]["status"] == "failed",
                 verdict=tl.load_verdict(verdict_file) if verdict_file else tl.load_verdict(),
                 case_stats=_case_stats(ps, doc.get("watchlist") or [], asof, status),
                 case_events=_case_events(rf_summary.get("filings_root"), now, holidays, status),
                 case_sessions=_case_sessions(asof, holidays),
                 sector_trends=_sector_trends(ps, meta, asof, status, universe_csv=universe_csv, average_of=None if not every else
                                              (set(in_500), {s for s, r in liq["by_symbol"].items() if r.get("status") == "KEEP"})),
                 order_data=_order_data(ps, doc, asof, holidays, costs, status),
                 weekly_runs=(ledger.anchor or {}).get("runs") if ledger is not None else None,    # 10-6: a missed weekly check
                 prev_doc=prev_doc)                       # D195: the New marks
    _month_end_closes(doc, ps, asof, status, holidays)    # G146 (DH-2b): after the list, for its BUY rows
    _market_context(doc, status, market_context_call if market_context_call != "default" else
                    (None if synthetic or redflag_http is not None else "live"), now)    # MG-2 (G114): display only
    _surveillance_series(doc, ps)                         # NR-3 (G022 rest): BE / BZ symbols outside the store
    _tag_grade_orders(doc, to_persist, ledger, side, status)    # DH-4 (G167): BUY orders carry the list's grade
    return {"doc": doc, "live_ticks": _live_ticks(ps, doc, asof, holidays, costs, status), "ledger_events": to_persist, "side_files": side, "notes": notes,
            "red_flags_doc": rf_doc, "archive_files": archive_files if not synthetic else {},
            "archive_root": rf_summary.get("archive_root")}


def _tag_grade_orders(doc, events, ledger, side, status):
    """DH-4 (G167, S17 scorecard): each new BUY ORDER of this run carries the setup grade of its row on today's list
    (additive field `setup_grade` = setup_grade.ledger_tag; the FILL copies it, rules.process_fills). D198 (7): the row is
    read from buy[] and from the "not good enough" rows of watch[] - the paper portfolio does not follow the stricter rule
    of D196, so its order of such a stock carries the same tag as before. The order itself -
    symbol, value, dates - is never changed (D85 paper-first). The tag changes the events' hashes, so the anchor of
    this run (status paper_ledger events / head_sha and ledger_anchor.json) is worked out again. A BUY with no row on
    today's list (or a list that failed) gets no tag (counted UNGRADED). Never stops the run: on a fault every tag of
    this call is taken off again and a ::warning:: says why."""
    from decision import setup_grade
    done = []
    try:
        t = doc.get("todays_list") or {}
        grades = {r.get("symbol"): r.get("setup_grade") for r in (t.get("buy") or [])
                  + [r for r in t.get("watch") or [] if isinstance(r, dict) and r.get("not_good_enough")]
                  if isinstance(r, dict)}
        for e in events or []:
            if e.get("event") == "ORDER" and e.get("side") == "BUY" and "setup_grade" not in e:
                tag = setup_grade.ledger_tag(grades.get(e.get("symbol")))
                if tag:
                    e["setup_grade"] = tag
                    done.append(e)
        if done and ledger is not None:
            after = ledger.anchor_after(events)
            status["paper_ledger"].update(events=after["events"], head_sha=led.grouped(after["head_sha"]) or None)
            if isinstance(side.get(led.ANCHOR), dict):
                side[led.ANCHOR].update(events=after["events"], head_sha=after["head_sha"])
    except Exception as e:  # noqa: BLE001 - the tag is information only; the orders go in untagged
        for ev in done:
            ev.pop("setup_grade", None)
        print(f"::warning::setup-grade tag on the paper orders failed ({type(e).__name__}: {e}); orders recorded "
              "without it")


def _sw2_blocks(doc, *, ps, symbols, asof, status, evidence_file, notes):
    """SW-2 (B4-2) additive blocks. Each is guarded on its own: a fault leaves that block out (peak_staircase, with
    pipeline_status.sources.peak_staircase failed) or makes it NOT_MET (switch_on, fail closed) - never a crash."""
    # G073: the peak staircase over the whole store, for the same symbols as price_history
    try:
        st = prices.peak_staircases(ps, symbols, asof)
        block = latest21.peak_staircase_block(st, asof)
        doc["peak_staircase"] = block          # run_daily.py moves it into latest_part2.json (G400); no size leaves it out (P3-3)
        status["peak_staircase"] = {"status": "ok", "error": None, "asof": asof, "symbols": len(block["symbols"]),
                                    "skipped": len(block["skipped"]), "bytes": latest21.compact_size(block)}
    except Exception as e:                           # noqa: BLE001 - a display block must never stop the list
        doc.pop("peak_staircase", None)
        status["peak_staircase"] = {"status": "failed", "asof": None,
                                    "error": f"peak staircase not built ({type(e).__name__}: {str(e)[:160]})"}
        notes.append("PEAK_STAIRCASE_FAILED: " + status["peak_staircase"]["error"])
    # G070: the D39 switch-on block (test 1 evidence file, tests 2-3 from the paper clock)
    try:
        ev = latest21.load_evidence(evidence_file or (Path(__file__).resolve().parents[2] / latest21.EVIDENCE_FILE_REL))
        pc = (doc.get("performance") or {}).get("paper_clock") if isinstance(doc.get("performance"), dict) else None
        doc["switch_on"] = latest21.switch_on_block(ev, pc, asof)
    except Exception as e:                           # noqa: BLE001 - fail closed: NOT_MET
        doc["switch_on"] = latest21.switch_on_failed(asof, e)
        notes.append("SWITCH_ON_FAILED: " + doc["switch_on"]["reason"])


def _mf_review(doc, navs, mf_doc, benchmarks_dir, now, status, notes, store_dir=None):
    """RN-5 (G155 S12, G071 page, G132 overlap (a)): the optional display block `mf_review` - the weekly fund check
    of the published index funds and the committed constituent lists. Only when the run has a benchmarks folder and
    a NAV row with `tracks`. Never stops the list: a fault leaves the block out, sources.mf_review failed."""
    if benchmarks_dir is None or not any(n.get("tracks") for n in navs):
        return
    try:
        # G229 (MB-1b): the same snapshot choice as the ranker (select_snapshot over the market-data store copy)
        block = mf_tracking.review_block(navs, mf_doc, today=now.date(), store_root=(
            Path(store_dir) / quality_lists.STORE_SUBDIR) if store_dir else None)
        size = latest21.compact_size(block)
        if size > mf_tracking.REVIEW_MAX_BYTES:
            raise ValueError(f"block is {size} bytes, over the cap {mf_tracking.REVIEW_MAX_BYTES}")
        doc["mf_review"] = block
        status["mf_review"] = {"status": "ok" if block["status"] == "OK" and not block["stale"] else "stale",
                               "error": block["reason"],
                               "asof": block["computed_on"], "funds": len(block["funds"]), "bytes": size}
    except Exception as e:                           # noqa: BLE001 - a display block must never stop the list
        doc.pop("mf_review", None)
        status["mf_review"] = {"status": "failed", "asof": None,
                               "error": f"mf_review not built ({type(e).__name__}: {str(e)[:160]})"}
        notes.append("MF_REVIEW_FAILED: " + status["mf_review"]["error"])


def _order_data(ps, doc, asof, holidays, costs, status):
    """DH-2b wiring (G149, G150): lows_10 / atr14 / nse_tick for every rank-model candidate (watchlist rows inside the
    buy band; the list copies them onto its BUY rows only). The order day = the next NSE session after the signal
    close (holiday list); its month's tick comes from the previous month's last-session close. Display only; never
    stops the run: on any fault the status says failed and the rows get no order-helper fields."""
    try:
        top_n = (doc.get("model") or {}).get("top_n")
        syms = sorted(w["symbol"] for w in doc.get("watchlist") or [] if isinstance(w, dict) and w.get("symbol")
                      and isinstance(w.get("rank"), int) and not isinstance(w.get("rank"), bool)
                      and isinstance(top_n, int) and w["rank"] <= top_n)
        nxt = _case_sessions(asof, holidays, n=1)
        order_day = nxt[0] if nxt else None
        # ps.calendar is cached from the whole universe earlier in run() (the argument is then ignored), so one
        # stock's missing bar can never remove a session from the month-end search
        data = prices.order_helper_data(ps, syms, asof, ps.calendar(syms), order_day, costs)
        status["order_helpers"] = {"status": "ok", "error": None, "asof": asof, "order_day": order_day,
                                   "symbols": len(data), "with_tick": sum(1 for d in data.values() if "nse_tick" in d)}
        return data
    except Exception as e:  # noqa: BLE001
        status["order_helpers"] = {"status": "failed", "error": f"{type(e).__name__}: {e}"[:200], "asof": None}
        return None


def _live_ticks(ps, doc, asof, holidays, costs, status):
    """G245 (D129 (3)): the DH-2b NSE tick of every universe symbol for the morning run's live_prices rows (SELL / TRIM
    tickets of any held stock). Not in latest.json by itself: run_daily copies a tick onto each live price it publishes.
    Never stops the run: a fault -> {} (the tickets stay in paise with a note) and the reason in order_helpers."""
    try:
        syms = sorted({w["symbol"] for w in doc.get("watchlist") or [] if isinstance(w, dict) and w.get("symbol")})
        nxt = _case_sessions(asof, holidays, n=1)
        return prices.universe_ticks(ps, syms, asof, ps.calendar(syms), nxt[0] if nxt else None, costs)
    except Exception as e:  # noqa: BLE001
        oh = status.get("order_helpers")
        if isinstance(oh, dict):
            oh["live_ticks_error"] = f"{type(e).__name__}: {e}"[:200]
        return {}


def _month_end_closes(doc, ps, asof, status, holidays=None):
    """G146 (DH-2b): latest.json month_end_closes for the list's BUY rows. A fault (or a block over its size cap)
    leaves the block out with the status failed - never a crash."""
    try:
        buy = [r["symbol"] for r in (doc.get("todays_list") or {}).get("buy") or []]
        blk = latest21.month_end_block(prices.month_end_closes(ps, buy, asof, latest21.MONTH_END_MONTHS,
                                                               holidays=holidays), asof)
        size = latest21.compact_size(blk)
        if size > latest21.MONTH_END_MAX_BYTES:
            raise ValueError(f"block is {size} bytes, over the cap {latest21.MONTH_END_MAX_BYTES}")
        doc["month_end_closes"] = blk
        status["month_end_closes"] = {"status": "ok", "error": None, "asof": asof, "symbols": len(blk["symbols"]),
                                      "skipped": len(blk["skipped"]), "bytes": size}
    except Exception as e:  # noqa: BLE001
        doc.pop("month_end_closes", None)
        status["month_end_closes"] = {"status": "failed", "asof": None,
                                      "error": f"month-end closes not built ({type(e).__name__}: {str(e)[:160]})"}


def _market_context(doc, status, call, now):
    """MG-2 (G114, D82 #12): latest.json market_context - Nifty 50 P/E and the market mood from the NSE official MCP
    endpoint (engine/sources/market_context.py), DISPLAY ONLY: written after every rule and the list, read by nothing
    in the engine. call: "live" (a real run: at most 2 tool calls), a test's own caller, or None (a SYNTHETIC dry run
    or a test with an injected reader: not asked, the block says MISSING). A fault -> MISSING with the reason."""
    from sources import market_context as mc
    checked = now.astimezone(IST).isoformat(timespec="seconds")      # the run's own clock: a re-run is identical
    try:
        blk = mc.build(mc.live_call() if call == "live" else call, signal_close=doc.get("data_asof"),
                       checked_ist=checked)
    except Exception as e:  # noqa: BLE001 - a display block never stops the run
        blk = mc.build(None, signal_close=doc.get("data_asof"), checked_ist=checked,
                       reason_if_not_asked=f"market context not built ({type(e).__name__}: {str(e)[:120]})")
    doc["market_context"] = blk
    status["market_context"] = mc.status_entry(blk)


def _surveillance_series(doc, ps, master=None):
    """NR-3 (G022 rest): latest.json surveillance_series - NSE symbols OUTSIDE the market-data store whose NF-3
    symbol-master series is BE / BZ (engine/decision/surveillance.py). The store's own symbols (and every watchlist
    row) are left out: they carry the row flag SURVEILLANCE_SERIES instead (6A.7). No master or a fault -> the list is
    absent and surveillance_series_reason says why; never a guessed list, never stops the run."""
    from decision import surveillance
    doc.pop("surveillance_series", None)
    doc.pop("surveillance_series_reason", None)
    m = master or surveillance.MASTER
    try:
        in_store = set((getattr(ps, "manifest", None) or {}).get("symbols") or {})
        in_store |= {w["symbol"] for w in doc.get("watchlist") or [] if isinstance(w, dict) and w.get("symbol")}
        rows = surveillance.surveillance_series(m, in_store)
    except Exception as e:  # noqa: BLE001
        doc["surveillance_series_reason"] = f"surveillance series not built ({type(e).__name__}: {str(e)[:160]})"
        return
    if rows is None:
        doc["surveillance_series_reason"] = surveillance.reason_absent(m)
    else:
        doc["surveillance_series"] = rows


def _case_stats(ps, watch, asof, status):
    """DH-1 wiring (G145): the store's price statistics for the case against each BUY (checks 3 and 4: price stretched,
    high volatility). Never stops the run: on any fault the two checks are skipped with their reason."""
    from decision import case_against, prices
    try:
        syms = [w["symbol"] for w in watch if w.get("symbol")]
        # audit 1 (P2-4): with a trading limit in rupees the line for high volatility comes from the stocks above it
        thin = {w["symbol"] for w in watch if {"BELOW_TRADING_LIMIT", "LIQUIDITY_DATA_MISSING"} & set(w.get("reasons") or [])}
        limit = any("BELOW_TRADING_LIMIT" in (w.get("reasons") or []) for w in watch)
        # Q1 audit (17 Dec 2026): check 4's ATR starts after an unadjusted demerger / CA residual (G001)
        st = case_against.price_stats({s: ps.adj(s) for s in syms}, asof,
                                      source="NSE official MCP get_stock_history (market-data store, split/bonus adjusted)",
                                      cuts={s: prices.series_cut(ps.entry(s) or {}, asof) for s in syms},
                                      cut_base=set(syms) - thin if limit else None)
        status["case_against_stats"] = {"status": "ok", "error": None, "asof": asof, "atr_n": st.get("atr_n")}
        return st
    except Exception as e:  # noqa: BLE001
        status["case_against_stats"] = {"status": "failed", "error": f"{type(e).__name__}: {e}"[:200], "asof": None}
        return None


def _sector_trends(ps, meta, asof, status, universe_csv=None, average_of=None):
    """DH-3 (G166): the trend of every universe sector on the signal close - the mapped NSE sectoral index from the
    store's index/ folder, or the PROXY average (chained) of the industry's member stocks (engine/decision/sector_trend.py).
    Display only; never stops the run: on any fault the status says failed and the list gets no sector_trend field
    (case-against check 7 skipped with its reason). DH-3b (G181): banks follow the map's bank_sub_map by the NSE basic
    industry in the run's own universe file; average_of (the list of all companies) = (the 500, the
    stocks above the trading limit): the average that stands in for a missing NSE index is taken over the sector's members of the 500, as
    NSE's own sector indices are, and over the well traded ones only where the 500 have fewer than three (D256 (4)); a fault reading the sub-classes or a bank index leaves the banks on the
    Financial Services view with the reason in their basis line (bank_error in the status), never a crash."""
    from decision import sector_trend as st_
    try:
        m = st_.load_map()
        rows = m.get("map") or {}
        members: dict = {}
        for sym, x in (meta or {}).items():
            if (x or {}).get("sector"):
                members.setdefault(x["sector"], []).append(sym)
        names = sorted({(rows.get(sec) or {}).get("index") for sec in members} - {None})
        idx = {n: ps.index(n) for n in names}
        # DH-3b (G181): the banks' NSE sub-classes (never raises) and their three bank indices, each read in its own
        # try - a bank index that cannot be read is left out of idx, so those banks keep the Financial Services view
        banks, bank_err = st_.bank_sub_classes(universe_csv, symbols=set(meta or {}))
        if banks:
            for n in st_.bank_index_names(m):
                if n in idx:
                    continue
                try:
                    idx[n] = ps.index(n)
                    names.append(n)
                except Exception as e:  # noqa: BLE001 - display only
                    bank_err = bank_err or f"{n}: {type(e).__name__}: {e}"[:200]
        proxy = [sec for sec in members if not (rows.get(sec) or {}).get("index")]
        counted = {sec: members[sec] for sec in proxy}
        if average_of is not None:                      # only the prices are left out: every bank still finds its own bank index
            for sec in proxy:
                five, traded = ([s for s in members[sec] if s in part] for part in average_of)
                counted[sec] = five if len(five) >= st_.SETTINGS["proxy_min_members"] else traded
        mb = {sym: ps.adj(sym) for sec in proxy for sym in counted[sec]}
        breaks = {sym: prices.break_dates(ps.entry(sym)) for sym in mb}       # audit #3 A6
        tr = st_.build(idx, members, mb, asof, m, banks=banks, breaks=breaks)
        secs = tr["sectors"]
        no_data = sorted(k for k, v in secs.items() if v["state"] == "NO_DATA")
        short = sorted(k for k, v in secs.items() if v["state"] == "SHORT_HISTORY")
        falling = sorted(k for k, v in secs.items() if v["state"] == "FALLING")
        err = None
        if no_data:
            first = secs[no_data[0]]
            err = (f"{len(no_data)} of {len(secs)} sector(s) without a value on {asof} (first: {no_data[0]} - "
                   f"{first.get('reason')})")[:300]
        status["sector_trend"] = {"status": "stale" if no_data else "ok", "error": err, "asof": asof,
                                  "sectors": len(secs), "falling": falling, "short_history": short,
                                  "no_data": no_data, "indices": len(names), "proxy": sorted(proxy),
                                  "banks": len(tr.get("symbol_group") or {}),
                                  "bank_error": bank_err or tr.get("bank_error"),
                                  "source": "market-data store index/ (NSE official MCP get_index_history) + "
                                            "engine/config/sector_index_map.json"}
        return tr
    except Exception as e:  # noqa: BLE001 - display only
        status["sector_trend"] = {"status": "failed", "error": f"{type(e).__name__}: {e}"[:200], "asof": None}
        return None


def _case_sessions(asof, holidays, n: int | None = None) -> list[str] | None:
    """NR-2 (G173): the next n NSE sessions after the signal close (check 2's window, case_against SETTINGS
    results_sessions). None when the holiday list is not usable or the window reaches a year it does not list
    (those sessions are unknown, never guessed)."""
    from decision import case_against
    n = n or case_against.SETTINGS["results_sessions"]
    h = holidays or {}
    years = {int(y) for y in (h.get("years") or [])}
    if not asof or h.get("status") != "ok" or not years:
        return None
    out, d = [], dt.date.fromisoformat(str(asof)[:10])
    for _ in range(n):
        d = cal.next_session(d, holidays)
        if d.year not in years:
            return None
        out.append(d.isoformat())
    return out


def _case_events(filings_root, now, holidays, status) -> tuple[dict | None, str | None]:
    """NR-2 (G173): dated results / board-meeting events for check 2 -> (events by symbol or None, note). Read from
    the runner's files under runner/ while nse_filings_feeds.json runner_route.mode is "proof" (events only, never
    its red-flag items - the engine's red flags stay on the top-level edition until gate P4 / RU-3, D108), from the
    top-level edition in "source" mode. Never stops the run: a fault -> status failed, check 2 skipped with it."""
    try:
        from news import filings_build as fb
        from news import filings_fetch as ff
        mode = fb.runner_mode(ff.load_config())
        ev, info = redfeed.load_events(filings_root, now, mode=mode, holidays=holidays)
        status["case_against_events"] = {k: info.get(k) for k in ("status", "route", "files", "events", "undated",
                                                                  "cover_from", "cover_to", "complete")}
        status["case_against_events"].update(error=info.get("note"), asof=info.get("cover_to"),
                                             bad=list(info.get("bad") or [])[:5],
                                             source=f"branch filings-facts {info.get('route')} (NSE Board Meetings "
                                                    "feed, runner fetch)")
        return ev, info.get("note")
    except Exception as e:  # noqa: BLE001 - display only
        err = f"{type(e).__name__}: {e}"[:200]
        status["case_against_events"] = {"status": "failed", "error": err, "asof": None}
        return None, f"the NSE board-meeting record could not be read in this run ({err})"


def _filing_items_for_link(rf_summary: dict, now, lookback) -> tuple[list[dict] | None, str | None]:
    """The NSE filing items the news-vs-filings linker (G019) checks against: the TOP-LEVEL edition of branch
    filings-facts the red-flag engine read (the runner's runner/ proof files join it only when gate P4 passes, D108).
    None = no filings facts in this run (FILINGS_MISSING)."""
    from redflags import filings as rf_filings
    fs = rf_summary.get("filings") or {}
    root = rf_summary.get("filings_root")
    if root is None or fs.get("state") in (None, "MISSING", "FAILED"):
        return None, None
    docs = rf_filings.load_window(root, now, lookback)[0]
    if not docs:
        return None, None
    return rf_filings.items_from(docs), fs.get("latest")


def _todays_list(doc, *, mode, finished, edition, facts_doc, news_dir, universe_csv, scorecard_rows, rf_rows, now,
                 filings_root, lookback, status, verdict, case_stats=None, link_items=None, link_latest=None,
                 linker_failed=False, case_events=(None, None), case_sessions=None, sector_trends=None,
                 order_data=None, weekly_runs=None, prev_doc=None) -> None:
    """Adds latest.json stock_news, experts_themes (W6 wiring) and todays_list (W7) to doc, in place.

    Morning run: built from that morning's facts (section status OK, todays_list FINAL). Evening / weekly run: the
    same functions on the edition already read (CARRIED_FORWARD, todays_list PROVISIONAL). No paper or magazine of
    the edition read (no news-facts checkout, no facts file for the edition, every paper FAILED) -> news MISSING:
    the list is built from the quant rank (algo signals are research only since batch 6A), every row shows the
    pill 'Newspapers: not read today', and the sections say MISSING (W9, Claude-free mode). Items of EARLIER editions inside the 5-edition window are still
    shown, each with its own date. A failure in the news layer is a status (news_layer failed), never a crash: the
    list is then built without news. A failure in the list itself leaves todays_list out (status failed); the
    website then says it is not published. No holdings or profile data exist anywhere in this process."""
    from news import stock_layer, themes
    from redflags import filings as rf_filings
    src = status
    news = tl.news_status(doc.get("newspapers"), facts_doc, src.get("red_flags_nse_filings_facts"),
                          src.get("red_flags_official"), src.get("news_feeds"), src.get("red_flags_lookback"))
    sec_status = "MISSING" if news["overall"] == "MISSING" else ("OK" if mode == "morning" else "CARRIED_FORWARD")
    sn, themes_by = None, {}
    try:
        docs = [d for _, d in newsfeed.load_window(news_dir, edition, 7)] if news_dir else []
        fdocs = rf_filings.load_window(filings_root, now, lookback)[0] if filings_root is not None else []
        universe = themes.load_universe(universe_csv)
        layer = stock_layer.build(docs, universe, scorecard_rows, asof=edition, sessions=stock_layer.SESSIONS,
                                  filings_docs=fdocs, red_flag_rows=rf_rows)
        sn = tl.stock_news_section(layer, status=sec_status, mode=mode, edition=edition)
        # NR-2 (G019): company news vs the NSE filings of the stock (evidence only; a fault -> NONE / LINKER_FAILED)
        sn = redfeed.attach_to_stock_news(sn, None if linker_failed else link_items, filings_latest=link_latest)
        if linker_failed:
            from news import link_filings as _lf
            for s_ in (sn.get("symbols") or {}).values():
                for n_ in (s_.get("company_news") or []) if isinstance(s_, dict) else []:
                    n_.update(_lf.none("LINKER_FAILED"))
        sn = latest21.sanitize(sn, latest21.TEXT_LIMITS)
        analysis = themes.analyse(docs, universe, latest=doc, scorecard=scorecard_rows)
        themes_by = tl.theme_index(analysis)
        et = latest21.sanitize(tl.experts_themes_section(analysis, status=sec_status, mode=mode, edition=edition,
                                                         sessions=layer.get("sessions") or []), latest21.TEXT_LIMITS)
        doc["stock_news"], doc["experts_themes"] = sn, et
        status["news_layer"] = {"status": {"OK": "ok", "CARRIED_FORWARD": "ok", "MISSING": "disabled"}[sec_status],
                                "state": sec_status,
                                "error": None if sec_status != "MISSING" else
                                f"no paper or magazine of the {edition} edition was read (news MISSING)",
                                "asof": edition, "editions": list(layer.get("sessions") or []),
                                "symbols": len(sn["symbols"]), "experts": len(et["experts"]),
                                "themes": len(et["themes"])}
    except Exception as e:  # noqa: BLE001 - fail closed: the list is still built, without news
        sn, themes_by = None, {}
        err = f"news layer error: {type(e).__name__}: {e}"[:200]
        why = f"The per-stock news layer failed in this run ({err}); the list was built without news."
        doc.pop("stock_news", None)
        doc.pop("experts_themes", None)
        doc["stock_news_reason"] = doc["experts_themes_reason"] = why
        status["news_layer"] = {"status": "failed", "state": "FAILED", "error": err, "asof": None}
        news = {**news, "layer": "FAILED", "note": (news["note"] + " " + why)[:600]}
    try:
        built = latest21.sanitize(tl.build(doc, mode=mode, finished_ist=finished.isoformat(timespec="seconds"),
                                           stock_news=sn, themes_by_symbol=themes_by, news=news, verdict=verdict,
                                           case_stats=case_stats, case_events=case_events[0],
                                           case_events_note=case_events[1], case_sessions=case_sessions,
                                           sector_trends=sector_trends, order_data=order_data, weekly_runs=weekly_runs,
                                           prev_doc=prev_doc))
        built["list_hash"] = tl.recompute_hash(built)           # after redaction (the same when nothing changed)
        doc["todays_list"] = built
        status["todays_list"] = {"status": "ok", "error": None, "asof": doc["data_asof"], "state": built["status"],
                                 "buy": built["counts"]["buy"], "watch": built["counts"]["watch"],
                                 "news": news["overall"], "list_hash": built["list_hash"]}
    except Exception as e:  # noqa: BLE001 - never stop the daily run; the page says the list is not published
        err = f"{type(e).__name__}: {e}"[:200]
        doc.pop("todays_list", None)
        doc["todays_list_reason"] = f"Today's list could not be built in this run ({err}); the other sections are unchanged."
        status["todays_list"] = {"status": "failed", "error": err, "asof": None}


def _headline_rows(nf_doc, st: dict | None = None, notes: list | None = None) -> list[dict]:
    """Today's headlines -> latest.json news[] rows (kind "headline"). Text is sanitised like every other text;
    a row that would still trip the privacy validator (e.g. a link with an e-mail address) is left out and counted
    in st = pipeline_status.sources.news_feeds (rows_left_out, error) and the run notes, without its text (AS-45)."""
    import validate_latest_json
    out, left = [], 0
    for row in latest21.sanitize(news_feeds.news_rows(nf_doc), latest21.TEXT_LIMITS):
        errs = []
        validate_latest_json._walk(row, "", errs)
        if not errs and row.get("link"):
            out.append(row)
        else:
            left += 1
    if left and st is not None:
        why = (f"{left} headline(s) left out: private-looking text in the link (an e-mail address, a PAN or a UPI id), "
               "not repeated here")
        st.update(rows_left_out=left, error="; ".join(x for x in (st.get("error"), why) if x))
        if notes is not None:
            notes.append(f"NEWS_FEEDS: {why}")
    return out


def _lists_flag(asof: str) -> str | None:
    """audit 1 (P5-5): D154 (6) for the daily run, with the rule of the weekly test. Lists that cannot be read are not current."""
    import index_history
    try:
        return index_history.stale_flag(index_history.current_sets()[1], asof)
    except Exception:  # noqa: BLE001 - fail closed: no algo BUY, the exit warnings stay
        return "MEMBERSHIP_STALE:not readable"


def _algo_section(*, ps, asof, scored, universe, meta, model, regime_state, nnb, paused, flags_by, price_flags,
                  ledger_dir, mode, persist, label, stats_file=None, data_gate=None, removed=None, prev_algo=None):
    """latest.json `algo` (W5, engine/algo/live.py). Same screen as the rank model: only symbols that passed its
    liquidity screen and price gates (incl. S4) can signal; a DEMERGER_UNADJUSTED_REVIEW flag blocks an algo BUY
    like a rank BUY (S12), and so does UNIVERSE_REMOVED_PENDING_REVIEW (AS-41, G141; removed = prices.universe_removed;
    its key None = an incomplete list: every algo BUY). Any error -> status NOT_AVAILABLE, nothing actionable, the run continues.
    04-6: an EXIT is a warning for a stock Jay may hold, so the EXIT strategies also run on the universe stocks outside
    that screen (_outside_signals; data_gate = the stocks whose price data is not clean: named in exit_not_checked)."""
    from algo import live as algo_live
    try:
        stats, stats_err = None, None
        sp = Path(stats_file) if stats_file else algo_live.STATS
        try:
            stats = algo_live.load_json(sp)
            if stats is None:
                stats_err = f"{sp.name} missing: no strategy can pass its screen (run engine/algo/algo_backtest.py)"
        except (OSError, ValueError) as e:
            stats_err = f"{sp.name} unreadable ({type(e).__name__}): no strategy can pass its screen"
        # audit 1 (P5-3): a damaged file is no empty file
        open_doc, open_err, sub_doc, sub_err = algo_live.load_ledger_files(ledger_dir) if ledger_dir is not None else (None,) * 4
        levels = {}
        for sym, rows in (flags_by or {}).items():
            levels[sym] = "CONFIRMED" if any(r.get("level") == "CONFIRMED" for r in rows) else "SUSPECTED"
        extra = {}
        for sym, fl in (price_flags or {}).items():
            codes = [c for c in ("DEMERGER_UNADJUSTED_REVIEW", "SURVEILLANCE_SERIES")     # 6A.7: BE/BZ series too
                     if any(str(f).startswith(c) for f in fl)]
            if codes:
                extra[sym] = codes
        for sym in (universe if None in (removed or {}) else removed or ()):
            extra[sym] = extra.get(sym, []) + ["UNIVERSE_REMOVED_PENDING_REVIEW"]
        bcfg = json.loads((Path(__file__).resolve().parents[1] / "config" / "backtest.json").read_text(encoding="utf-8"))
        out = algo_live.build(store_ps=ps, asof=asof, eligible={r["symbol"] for r in scored}, universe=list(universe),
                              sectors={s: m.get("sector") for s, m in meta.items() if m.get("sector")}, model=model,
                              bcfg=bcfg, regime_state=regime_state, no_new_buys=bool(nnb), paused=paused,
                              red_flags=levels, extra_blocks=extra, open_doc=open_doc, mode=mode, persist=persist,
                              label=label, stats=stats, stats_error=stats_err, subledger_doc=sub_doc,
                              renames=led.rename_map(universe), lists_flag=_lists_flag(asof), open_error=open_err,
                              subledger_error=sub_err, prev_algo=prev_algo)
        if data_gate is not None and out[0].get("strategies"):
            _add_outside_exits(out[0], out[2], ps=ps, asof=asof, inside={r["symbol"] for r in scored},
                               universe=universe, data_gate=data_gate, model=model, bcfg=bcfg, paused=paused, label=label)
            algo_live.add_exits(out[0], out[1], [r for r in out[0]["signals"] if r.get("outside_screen")], ps.calendar(list(universe)))
        return out
    except Exception as e:  # noqa: BLE001 - fail closed, never stop the daily run
        return algo_live.not_available(asof, f"algo engine error: {type(e).__name__}: {e}")


def _outside_signals(*, ps, asof, symbols, strategies, model, bcfg, paused, label, stats_date) -> tuple[list[dict], list[str]]:
    """04-6: today's EXIT signal rows (outside_screen true) of `symbols`, worked out by the same engine and rules as the
    screened stocks, and the symbols it could not check (no bar on the close, or inside a demerger window). The three EXIT
    rules read the stock's own bars only, so nothing here depends on the liquidity screen."""
    from algo import live as algo_live
    from algo.data import AlgoData
    from algo.signals import SignalEngine
    cfg = algo_live.load_json(algo_live.CONFIG)
    exits = {st["id"]: st for st in cfg["strategies"] if st["side"] == "EXIT"}
    data = AlgoData.from_pricestore(ps, symbols, model=model, bcfg=bcfg)
    use = {s: data.series[s].pos[asof] for s in symbols
           if s in data.series and asof in data.series[s].pos and not data.in_demerger_window(s, asof)}
    data._elig_cache[asof] = use                    # these stocks failed the liquidity screen: it is not applied again
    status = {st["id"]: st["status"] for st in strategies}
    rows = [algo_live._signal_row(h, exits[h["strategy"]], status[h["strategy"]], asof=asof,
                                  blocked=["PAUSED"] if paused else [], label=label, stats_date=stats_date)
            | {"outside_screen": True}
            for h in SignalEngine(data, cfg).signals_on(asof, list(exits))] if use else []
    return rows, [s for s in symbols if s not in use]


def _add_outside_exits(section, pstat, *, ps, asof, inside, universe, data_gate, model, bcfg, paused, label) -> None:
    """04-6: put the outside-screen EXIT rows into latest.json algo.signals and name every universe stock whose exits were
    not checked (algo.exit_not_checked [{symbol, reasons}]). A fault names them all and never stops the section."""
    outside = [s for s in universe if s not in inside]
    clean = sorted(s for s in outside if not data_gate.get(s))
    skipped = {s: list(data_gate[s]) for s in outside if data_gate.get(s)}
    try:
        rows, unchecked = _outside_signals(ps=ps, asof=asof, symbols=clean, strategies=section["strategies"], model=model,
                                           bcfg=bcfg, paused=paused, label=label,
                                           stats_date=section.get("stats_run_date"))
        skipped.update({s: ["NO_BAR_OR_DEMERGER_WINDOW"] for s in unchecked})
    except Exception as e:  # noqa: BLE001 - a warning layer never stops the algo section
        rows = []
        pstat["outside_screen_error"] = f"{type(e).__name__}: {e}"[:200]
        skipped.update({s: ["OUTSIDE_SCREEN_CHECK_FAILED"] for s in clean})
    if rows:
        section["signals"] = sorted(section["signals"] + rows, key=lambda r: (
            not r["actionable"], r["status"] != "ACTIVE", r["side"] != "BUY", r["strategy"], r["symbol"]))
    n = section["counts"]
    n["signals"], n["exit"] = n["signals"] + len(rows), n["exit"] + len(rows)
    section["exit_not_checked"] = [{"symbol": s, "reasons": skipped[s]} for s in sorted(skipped)]
    pstat.update(signals=n["signals"], exit_outside_screen=len(rows), exit_not_checked=len(skipped))
