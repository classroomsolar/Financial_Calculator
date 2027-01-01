"""The case against each BUY (plan item DH-1; gap G145; Jay's addition S2, register D85). Stdlib only, pure.

One or two plain lines on why a BUY could go wrong, so the reasons for a pick are never shown alone. Since BL-2 (D196,
Jay, 25 Dec 2026: Buy means no "but") six of the points take the Buy away: BUY_BLOCKERS below. A stock that passes every
hard rule but has one of them is a WATCH row "not good enough" with every one of these lines (todays_list.build). Every
other point (a red flag has its own hard rule; expert SELL call, market near its line, crowded sector, market fall) is
display only: it never blocks, sizes or reorders a BUY. The paper portfolio does not follow the stricter rule (D196).

case_against(row, ctx, max_lines=2) -> [line]; each line {code, check, text, number, source, asof}. The checks run in
a FIXED order and the first `max_lines` that apply are shown:
  1 RED_FLAG / EXPERT_SELL   a red flag of either level on the symbol (red_flags[], D20), else an expert SELL /
                             REDUCE call in the stock's news window (stock_news, with paper, page and date)
  2 RESULTS_SOON             results or a board meeting on the day of the close (number 0) or within RESULTS_SESSIONS sessions after it (dated events from the
                             NSE Board Meetings feed, NR-2 / G173; a notice without a date, a missing record or one
                             shorter than events_cover_days -> skipped with the reason, never guessed)
  3 STRETCHED                the close's distance above its 50-day average is in the top 5% of the stock's own
                             history in the store (5 years at most: the store's limit)
  4 HIGH_VOLATILITY          ATR(14) / close in the top fifth of the universe on the same close, with the rupee
                             distance to the D22b stop
  5 REGIME_NEAR              NIFTY 50 within 2% of its 200-day EMA (the no-new-buys rule may switch on)
  6 NEGATIVE_NEWS            a NEGATIVE company-news fact on the symbol in the news window (paper, page, date)
  7 SECTOR_AGAINST           DH-3 (G166, S16): the stock's sector index (or its labelled PROXY) is FALLING - the
                             close below its 50-session average and that average lower than 20 sessions earlier
                             (engine/decision/sector_trend.py); the row's sector_trend tag shows it even when the
                             two-line cap leaves the line out
  8 SECTOR_CROWDED           3 or more of the day's BUY rows in one sector (the "driver" half of the check needs
                             G152's driver map, plan item DH-5)
  9 MOMENTUM_ONLY            in none of the NSE quality lists that apply (quality score 0): the rank is momentum; with the own
                             quality score (D237): its quality percentile is below the middle (scoring.momentum_only, D260 (4))
Order of 6-9 (DH-3b, Jay's delegated choice of 16 Dec 2026, register D120 (7) revised): only two lines show per BUY
row, so the stock-specific and sector facts (negative news, sector against) come before the weaker concentration /
model-structure notes (crowded sector, momentum-only). The order of the lines, nothing else; checks 1-5 keep their
numbers. What takes a Buy away is read from EVERY check that applied, never from the two lines (D198 (4)).
None applies -> MARKET_FALL: "Main risk: a broad market fall; stop-loss at Rs X (D22b)" (X = the row's
stop_reference; "not available" when the row has no close - never a made-up number).

A check whose data is missing is SKIPPED with its reason (case_against_detail -> skipped[]), never treated as clear
and never filled in; a skipped check does not take a Buy away, it is named (D198 (3)). The thresholds are
fixed settings, registered here before any use (D85), never tuned after.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

_ENGINE = Path(__file__).resolve().parents[1]
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))
from scoring import momentum_only  # noqa: E402
from decision import newsfeed  # noqa: E402  (P9-12: the word behind a futures idea)


# The fixed order (DH-3b, 16 Dec 2026): only two lines show per BUY row, so the stock-specific and sector facts
# (6 NEGATIVE_NEWS, 7 SECTOR_AGAINST) come before the weaker concentration / model-structure notes (8 SECTOR_CROWDED,
# 9 MOMENTUM_ONLY). Checks 1-5 unchanged; MARKET_FALL (0) is the fallback when none applies.
CODES = ("RED_FLAG", "EXPERT_SELL", "RESULTS_SOON", "STRETCHED", "HIGH_VOLATILITY", "REGIME_NEAR", "NEGATIVE_NEWS",
         "SECTOR_AGAINST", "SECTOR_CROWDED", "MOMENTUM_ONLY", "MARKET_FALL")
# audit 1 (P2-3): not one of the nine checks, only named when it could not be made: a stock with an active exit signal is kept out of
# Buy before the case against is asked (todays_list.algo_exits), so when the algo engine fails nobody has looked
ALGO_CODE = "ALGO_EXIT"
SKIP_CODES = CODES + (ALGO_CODE,)
CHECK_OF = {"RED_FLAG": 1, "EXPERT_SELL": 1, "RESULTS_SOON": 2, "STRETCHED": 3, "HIGH_VOLATILITY": 4,
            "REGIME_NEAR": 5, "NEGATIVE_NEWS": 6, "SECTOR_AGAINST": 7, "SECTOR_CROWDED": 8, "MOMENTUM_ONLY": 9,
            "MARKET_FALL": 0, ALGO_CODE: 10}
# D196 (Jay, 25 Dec 2026): the six points that take the Buy away, in the fixed order of the checks. STRETCHED uses the
# registered line below (top 5% of the stock's own history), the number Jay fixed on 25 Dec 2026 after BL-1.
BUY_BLOCKERS = ("RESULTS_SOON", "STRETCHED", "HIGH_VOLATILITY", "NEGATIVE_NEWS", "SECTOR_AGAINST", "MOMENTUM_ONLY")
SELL_CALLS = ("SELL", "REDUCE")
MAIN_PAPERS = ("BS", "FE")          # D213: the two papers Jay uploads on every trading day
# Fixed settings (G145 spec values; D85: registered before use, never tuned after)
SETTINGS = {"results_sessions": 5, "stretch_ma": 50, "stretch_top_share": 0.05, "stretch_history_max": 1260,
            "stretch_history_min": 250, "atr_n": 14, "atr_top_share": 0.20, "atr_universe_min": 20,
            "regime_near_pct": 2.0, "sector_min_picks": 3,
            # NR-2 (G173): the board-meeting record must cover this many calendar days of sessions without a gap before "no
            # notice" counts as clear. Audit 1 (P2-2): 60 in place of 30, because companies file up to 52 days before the
            # meeting (Hindalco, 22 Dec 2026 for 12 Feb 2027); a dated notice is kept for events_keep_days, until its meeting
            "events_cover_days": 60, "events_keep_days": 180}
RULE = ("Case against each BUY (G145, Jay's addition S2, D85; D196): checks 2, 3, 4, 6, 7 and 9 of the nine checks "
        "take the Buy away; such a stock is under WATCH as not good enough, with every reason. The other checks are "
        "display only. A BUY row shows one or two lines on why the pick could go wrong - the "
        "first two of nine checks in a fixed order: (1) a red flag or an expert SELL call on the stock; (2) results "
        "or a board meeting on the day of the close or within 5 sessions after it; (3) price stretched - its distance above the 50-day average in the top "
        "5% of its own history in the store (at most 5 years); (4) high volatility - ATR(14) / close in the top fifth "
        "of the universe (where the list has a trading limit in rupees: of the stocks above it), with the rupee distance to the D22b stop; (5) NIFTY 50 within 2% of its 200-day EMA; (6) a "
        "negative news fact on the stock; (7) sector against - the sector's NSE index (or the average of its stocks, "
        "PROXY) below a falling 50-day average (G166, S16); (8) 3 or more BUY rows in one sector (the same-driver check "
        "uses the sector in latest.json, DH-5; a cross-sector driver map does not exist yet); (9) a momentum-only pick (in no NSE quality list). Stock and sector facts come before the "
        "concentration and model notes because only two lines show. None applies -> 'Main risk: a broad market fall' with "
        "the D22b stop. A check whose data is missing is skipped and named under case_against_skipped, never guessed; it "
        "does not take the Buy away (D198). The same list names the algo exit signals when the algo engine failed.")


# ---------------------------------------------------------------- small helpers
def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


def _rs(x) -> str:
    return f"Rs {x:,.2f}"


def _line(code, text, number, source, asof) -> dict:
    return {"code": code, "check": CHECK_OF[code], "text": text, "number": number, "source": source, "asof": asof}


def _skip(code, reason) -> dict:
    return {"code": code, "check": CHECK_OF[code], "reason": reason}


def _partly(code, papers: list, what: str) -> dict:
    """Last audit 1 (LA02-5): the check was made, but not with every paper: partly_checked tells it from a check not made at all."""
    return {**_skip(code, f"checked only in part: {', '.join(papers)}; {what} cannot be ruled out"), "partly_checked": True}


def papers_not_read(news: dict) -> list[str]:
    """['Financial Express not read', 'Business Standard read only in part (12 of 20 pages)'] of today's edition. Business Standard and
    Financial Express always count (D213); every other paper or magazine only when it was there and was not read in full: one that was
    not uploaded is no gap."""
    out = []
    for s in news.get("sources") or []:
        if not isinstance(s, dict) or s.get("kind") not in ("paper", "magazine") or s.get("status") == "READ":
            continue
        if s.get("source") not in MAIN_PAPERS and s.get("reader_status") in (None, "MISSING", "NOT_RUN"):
            continue
        name, n, of = s.get("name") or s.get("source"), s.get("pages_read"), s.get("pages_total")
        out.append(f"{name} not read" if s.get("status") != "PARTIAL" else
                   f"{name} read only in part" + (f" ({n} of {of} pages)" if n is not None and of else ""))
    return out


def _cite(x: dict) -> str:
    return " ".join(str(v) for v in (x.get("paper"), x.get("page_label"), x.get("date")) if v)


def _cited(x) -> bool:
    return isinstance(x, dict) and bool(x.get("paper")) and bool(x.get("date"))


def _rank_value(values: list, share_top: float):
    """Nearest-rank cut-off of the top `share_top` share: the value at rank ceil((1 - share_top) x n)."""
    v = sorted(values)
    k = max(1, math.ceil((1.0 - share_top) * len(v) - 1e-9))
    return v[k - 1]


# ---------------------------------------------------------------- the checks (fixed order)
def _check1(sym, c, out, skipped):
    flags = (c.get("red_flags") or {}).get(sym) or []
    if flags:
        lvl = "CONFIRMED" if any(f.get("level") == "CONFIRMED" for f in flags) else "SUSPECTED"
        types = ", ".join(sorted({str(f.get("type") or "unknown type") for f in flags}))
        out.append(_line("RED_FLAG", f"Red flag {lvl} on the stock: {types} ({len(flags)} row(s)); check it before "
                                     "deciding (D20).", len(flags), "red_flags[] (D20)", c.get("asof")))
        return
    sn = c.get("stock_news")
    if sn is None:
        skipped.append(_skip("EXPERT_SELL", "the per-stock news layer is not available in this run"))
        return
    calls = [x for x in ((sn.get(sym) or {}).get("expert_calls") or []) if (x.get("call") in SELL_CALLS or x.get("action") == "AVOID") and _cited(x)]     # audit 02-11: AVOID too
    if calls:
        x = sorted(calls, key=lambda k: (str(k.get("date") or ""), _cite(k)), reverse=True)[0]
        who = (f" by {x['expert']}" if x.get("expert") else "") + (f" ({x['firm']})" if x.get("firm") else "")
        out.append(_line("EXPERT_SELL", f"Expert {x.get('call') or x.get('action')} call{newsfeed.futures_text(x)}{who} on the stock ({len(calls)} SELL / REDUCE / AVOID "
                                        "call(s) in the news window); a call is information only (D18).",
                         len(calls), "branch news-facts: " + _cite(x), x.get("date")))
    elif c.get("news_overall") == "MISSING":
        skipped.append(_skip("EXPERT_SELL", "today's newspapers were not read, so a SELL call cannot be ruled out"))
    elif c.get("papers_not_read"):
        skipped.append(_partly("EXPERT_SELL", c["papers_not_read"], "a SELL call in them"))


def _check2(sym, row, c, out, skipped):
    """NR-2 (G173): events = {symbol: [{kind, date, source} | {kind, date None, reason, feed_date, link}]} from the
    NSE Board Meetings feed (redfeed.load_events); events_note = why the record cannot rule a meeting out (missing,
    or shorter than events_cover_days) - then a stock with no notice is skipped with that reason, never "clear"."""
    ev, nxt, note = c.get("events"), c.get("next_sessions"), c.get("events_note")
    if ev is None:
        skipped.append(_skip("RESULTS_SOON", note or "the NSE filings facts carry no results or board-meeting dates "
                                                     "yet"))
        return
    n = SETTINGS["results_sessions"]
    if not isinstance(nxt, list) or len(nxt) < n:
        skipped.append(_skip("RESULTS_SOON", f"the next {n} NSE sessions are not known (holiday list missing)"))
        return
    window = list(nxt[:n])
    # audit 1 (P2-1): every day after the signal close up to the last session of the window, also a Saturday, a Sunday or a
    # holiday: many banks meet on a Saturday. The number is the first session on which the price can answer
    # last audit 1 (LA02-4): and the day of the signal close itself. Many companies speak after 15:30, then the price answers on the next
    # session, which is the day of this list. Its number is 0
    after = str(c.get("asof") or "")[:10]
    hits = sorted((e for e in ev.get(sym) or [] if isinstance(e, dict) and isinstance(e.get("date"), str)
                   and (e["date"] in window or after and after <= e["date"] <= window[-1])), key=lambda e: e["date"])
    if hits:
        e = hits[0]
        what = "Results" if e.get("kind") == "RESULTS" else "Board meeting"
        if e["date"] == after:
            out.append(_line("RESULTS_SOON", f"{what} on {after}, the day of this close: if the news came after 15:30 IST, the price answers only on "
                                             f"{window[0]}, and it can jump either way.", 0, str(e.get("source") or "NSE filings"), c.get("asof")))
            return
        k = next(i for i, d in enumerate(window, 1) if d >= e["date"])
        when = (f"{what} on {e['date']}, {k} session(s) after the signal close: the price can jump either way on the day."
                if e["date"] in window else
                f"{what} on {e['date']}, a day without trading; the price can jump either way on {window[k - 1]}, {k} session(s) "
                "after the signal close.")
        out.append(_line("RESULTS_SOON", when, k, str(e.get("source") or "NSE filings"), c.get("asof")))
        return
    # an undated notice filed the same day as a dated one of the stock is its twin (NSE lists a PDF and an XBRL item)
    dated_days = {e.get("feed_date") for e in ev.get(sym) or [] if isinstance(e, dict) and e.get("date")}
    undated = sorted((e for e in ev.get(sym) or [] if isinstance(e, dict) and e.get("date") is None
                      and not (e.get("feed_date") and e.get("feed_date") in dated_days)),
                     key=lambda e: str(e.get("feed_date") or ""), reverse=True)
    if undated:
        u = undated[0]
        skipped.append(_skip("RESULTS_SOON", f"an NSE board-meeting notice of {u.get('feed_date') or 'an unknown date'} "
                                             f"gives no meeting date in its text ({u.get('reason') or 'no date'}); "
                                             f"check it on NSE: {u.get('link') or 'NSE Board Meetings feed'}"))
    elif note:
        skipped.append(_skip("RESULTS_SOON", note))


def _stats_of(sym, c, code, key, skipped):
    st = c.get("stats")
    if not isinstance(st, dict):
        skipped.append(_skip(code, "the store's price statistics were not passed to the list in this run"))
        return None, None
    s = ((st.get("symbols") or {}).get(sym) or {}).get(key)
    if not isinstance(s, dict):
        skipped.append(_skip(code, "no price statistics for this stock in the store"))
        return st, None
    if s.get("skip"):
        skipped.append(_skip(code, str(s["skip"])))
        return st, None
    return st, s


def _check3(sym, c, out, skipped):
    st, s = _stats_of(sym, c, "STRETCHED", "stretch", skipped)
    if s is None:
        return
    pct, p95 = _num(s.get("pct")), _num(s.get("p95"))
    if pct is None or p95 is None:
        skipped.append(_skip("STRETCHED", "the stretch numbers are incomplete"))
        return
    if pct > 0 and pct >= p95:
        out.append(_line("STRETCHED", f"Price stretched: the close is {pct:.2f}% above its 50-day average "
                                      f"({_rs(s['sma50']) if _num(s.get('sma50')) is not None else 'n/a'}), in the top "
                                      f"5% of its own history (95th percentile {p95:.2f}% over {s.get('n')} sessions "
                                      f"from {s.get('from')}; store history, not all-time): a pullback is common.",
                         pct, str(st.get("source")), st.get("asof")))


def _check4(sym, row, c, out, skipped):
    st, s = _stats_of(sym, c, "HIGH_VOLATILITY", "atr", skipped)
    if s is None:
        return
    cut = _num(st.get("atr_cut_pct"))
    if cut is None:
        skipped.append(_skip("HIGH_VOLATILITY", str(st.get("atr_reason") or "no universe cut-off")))
        return
    pct, atr = _num(s.get("pct")), _num(s.get("atr"))
    if pct is None or atr is None:
        skipped.append(_skip("HIGH_VOLATILITY", "the ATR numbers are incomplete"))
        return
    if pct >= cut:
        close, stop = _num(row.get("close")), _num(row.get("stop_reference"))
        if close is not None and stop is not None and atr > 0:
            d = close - stop
            tail = (f"; the D22b stop {_rs(stop)} is {_rs(d)} below the close, about {d / atr:.1f} days' average range")
        else:
            tail = "; the D22b stop is not available (no close)"
        out.append(_line("HIGH_VOLATILITY", f"High volatility: ATR(14) {_rs(atr)} = {pct:.2f}% of the close, in the "
                                            f"top fifth of {st.get('atr_group') or 'the universe'} (cut-off {cut:.2f}%, {st.get('atr_n')} "
                                            f"stocks){tail}.", pct, str(st.get("source")), st.get("asof")))


def _check5(c, out, skipped):
    r = c.get("regime") or {}
    close, ema = _num(r.get("close")), _num(r.get("ema200"))
    if close is None or ema is None or ema <= 0:
        skipped.append(_skip("REGIME_NEAR", "the NIFTY 50 close or its 200-day EMA is missing"))
        return
    dist = round((close / ema - 1.0) * 100.0, 2)
    if abs(dist) <= SETTINGS["regime_near_pct"]:
        out.append(_line("REGIME_NEAR", f"Market near its line: NIFTY 50 {close:,.2f} is {dist:.2f}% "
                                        f"{'above' if dist >= 0 else 'below'} its 200-day EMA {ema:,.2f}; a small fall "
                                        "switches on the no-new-buys rule (AD11).", dist,
                         str(r.get("source") or "regime"), r.get("asof") or c.get("asof")))


def _check_sector_crowded(row, c, out, skipped):
    sec = row.get("sector")
    if not sec:
        skipped.append(_skip("SECTOR_CROWDED", "the stock's sector is not known"))
        return
    n = int((c.get("sector_counts") or {}).get(sec) or 0)
    if n >= SETTINGS["sector_min_picks"]:
        out.append(_line("SECTOR_CROWDED", f"Crowded sector: {n} of today's BUY rows are in {sec}; one sector-wide "
                                           "fall would hit them together (the D21 sector cap still applies).", n,
                         "todays_list.buy[] sector", c.get("asof")))


def _check_momentum_only(sym, c, out, skipped):
    w = (c.get("watchlist") or {}).get(sym)
    comp = (w or {}).get("components") or {}
    q = _num(comp.get("quality_score"))
    if q is None:
        skipped.append(_skip("MOMENTUM_ONLY", "the stock's quality score is missing"))
        return
    number = momentum_only(comp)
    if number is not None:
        m = _num(comp.get("momentum_pct"))
        out.append(_line("MOMENTUM_ONLY", "Momentum-only pick: " + (
                                              f"weaker company figures than half of the ranked stocks (quality percentile {number:.2f})"
                                              if comp.get("quality_parts") else
                                              "in none of the NSE quality lists that apply (quality score 0 of 1)")
                                          + "; the rank comes from momentum"
                                          + (f" (percentile {m:.2f})" if m is not None else "")
                                          + ", which can turn fast.", number,
                         str(comp.get("quality_source") or "NSE Indices quality lists"),
                         comp.get("quality_asof") or c.get("asof")))


def _check_negative_news(sym, c, out, skipped):
    sn = c.get("stock_news")
    if sn is None:
        skipped.append(_skip("NEGATIVE_NEWS", "the per-stock news layer is not available in this run"))
        return
    neg = [x for x in ((sn.get(sym) or {}).get("company_news") or []) if x.get("polarity") == "NEGATIVE" and _cited(x)]
    if neg:
        x = sorted(neg, key=lambda k: (str(k.get("date") or ""), _cite(k)), reverse=True)[0]
        what = str(x.get("category") or "news").replace("_", " ").lower()
        summ = " ".join(str(x.get("summary") or "").split()[:20])
        out.append(_line("NEGATIVE_NEWS", f"Negative news ({len(neg)} item(s) in the news window): {what}"
                                          + (f" - {summ}" if summ else "") + ".", len(neg),
                         "branch news-facts: " + _cite(x), x.get("date")))
    elif c.get("news_overall") == "MISSING":
        skipped.append(_skip("NEGATIVE_NEWS", "today's newspapers were not read, so negative news cannot be ruled out"))
    elif c.get("papers_not_read"):
        skipped.append(_partly("NEGATIVE_NEWS", c["papers_not_read"], "negative news in them"))


def _check_sector_against(row, c, out, skipped):
    """DH-3 (G166): sector_trends = sector_trend.build(...) of the run (None = not computed -> skipped)."""
    from decision import sector_trend as st
    tr = c.get("sector_trends")
    if tr is None:
        skipped.append(_skip("SECTOR_AGAINST", "the sector trends were not worked out in this run"))
        return
    sec = row.get("sector")
    # the row's own published view when todays_list attached it (so the line and the row's tag never disagree), else
    # the stock's view: a bank follows the bank sub-map by its symbol (DH-3b, G181)
    v = row["sector_trend"] if isinstance(row.get("sector_trend"), dict) else st.row_view(sec, tr, row.get("symbol"))
    if v is None:
        skipped.append(_skip("SECTOR_AGAINST", f"no sector trend for the stock's sector ({sec or 'not known'})"))
        return
    if v["state"] in ("SHORT_HISTORY", "NO_DATA"):
        skipped.append(_skip("SECTOR_AGAINST", f"{v.get('index') or sec}: {v.get('reason') or v['state']}"))
        return
    if v["tag"] == st.TAG:
        name = v.get("index") or f"{sec} (PROXY: average of {v.get('members')} member stocks)"
        gap = st.gap_pct(v.get("close"), v.get("average"))
        out.append(_line("SECTOR_AGAINST", f"Sector against: {name} below a falling 50-day average - close "
                                           f"{v['close']:,.2f} vs average {v['average']:,.2f}, which was "
                                           f"{v['average_prev']:,.2f} 20 sessions earlier; a weak sector can pull the "
                                           "stock down with it.", gap, str(v.get("source")), v.get("date")))


def evaluate(row: dict, ctx: dict) -> tuple[list[dict], list[dict]]:
    """-> (every line that applies, in the fixed order; the checks skipped for missing data, with their reasons)."""
    sym = row.get("symbol")
    out, skipped = [], []
    _check1(sym, ctx, out, skipped)
    _check2(sym, row, ctx, out, skipped)
    _check3(sym, ctx, out, skipped)
    _check4(sym, row, ctx, out, skipped)
    _check5(ctx, out, skipped)
    _check_negative_news(sym, ctx, out, skipped)       # 6
    _check_sector_against(row, ctx, out, skipped)      # 7
    _check_sector_crowded(row, ctx, out, skipped)      # 8
    _check_momentum_only(sym, ctx, out, skipped)       # 9
    if ctx.get("algo_missing"):
        skipped.append(_skip(ALGO_CODE, ctx["algo_missing"]))
    return out, skipped


def fallback(row: dict, ctx: dict) -> dict:
    stop, pct = _num(row.get("stop_reference")), _num(ctx.get("stop_pct"))
    if stop is None:
        return _line("MARKET_FALL", "Main risk: a broad market fall; stop-loss reference not available (no close on "
                                    "the data date) - see the D22b rule.", None, "sell_rules (D22b)",
                     row.get("close_asof") or ctx.get("asof"))
    return _line("MARKET_FALL", f"Main risk: a broad market fall; stop-loss at {_rs(stop)} (D22b"
                                + (f", {pct:g}% below the last close" if pct is not None else "") + ").", stop,
                 "sell_rules.stop_loss_from_entry_pct (D22b) on the last close", row.get("close_asof") or ctx.get("asof"))


def case_against_detail(row: dict, ctx: dict, max_lines: int = 2) -> dict:
    """-> {lines (the first max_lines that apply, else MARKET_FALL), skipped, applied, applied_lines}. `applied` = the
    codes of EVERY check that applied, before the two-line cap (DH-4: the setup grade reads each check's own result, never
    the capped display list); applied_lines = the same checks as full lines (D196: blockers() reads them). Neither is
    published as such - a BUY row carries lines and skipped, a "not good enough" row its blocking lines."""
    lines, skipped = evaluate(row, ctx)
    return {"lines": lines[:max(1, int(max_lines))] if lines else [fallback(row, ctx)], "skipped": skipped,
            "applied": [x["code"] for x in lines], "applied_lines": lines}


def blockers(applied_lines: list[dict]) -> list[dict]:
    """D196: the full lines of every point that takes the Buy away, in the fixed order of BUY_BLOCKERS. [] = the Buy
    stays. Only a check that applied counts; a skipped one never does (D198 (3))."""
    return sorted((x for x in applied_lines or [] if x.get("code") in BUY_BLOCKERS), key=lambda x: BUY_BLOCKERS.index(x["code"]))


def sector_counts(rows: list[dict]) -> dict:
    """{sector: number of rows} - check 8 counts the BUY rows that are left after the blockers (D196)."""
    counts: dict = {}
    for r in rows:
        if r.get("sector"):
            counts[r["sector"]] = counts.get(r["sector"], 0) + 1
    return counts


def recount_sectors(rows: list[dict], buy: list[dict], doc: dict) -> None:
    """Last audit 1 (LA02-6): check 8 again on published rows after the live-price guard took a Buy away (or a later price brought it
    back); in place. Only the crowded-sector line changes, with the fallback line when nothing else is left. A row without lines (its
    check faulted) stays as it is."""
    ctx = {"asof": doc.get("data_asof"), "sector_counts": sector_counts(buy),
           "stop_pct": _num((doc.get("sell_rules") or {}).get("stop_loss_from_entry_pct"))}
    for r in rows:
        lines = r.get("case_against")
        if not isinstance(lines, list) or any(k.get("code") == "SECTOR_CROWDED" for k in r.get("case_against_skipped") or []):
            continue
        new: list[dict] = []
        _check_sector_crowded(r, ctx, new, [])
        rest = [x for x in lines if x.get("code") not in ("SECTOR_CROWDED", "MARKET_FALL")]
        r["case_against"] = sorted(rest + new, key=lambda x: x["check"])[:2] or [fallback(r, ctx)]


def case_against(row: dict, ctx: dict, max_lines: int = 2) -> list[dict]:
    """The first `max_lines` lines that apply, in the fixed order; the MARKET_FALL line when none applies."""
    return case_against_detail(row, ctx, max_lines)["lines"]


# ---------------------------------------------------------------- DH-4: the setup grade's trend check (1)
TREND_SMA = 200          # G167 / S17 check (1): close above its 200-day simple average (registered before use, D85)
TREND_NEAR_PCT = 0.10    # trend_filter near_pct as the grade replay reads it (only LONG_DOWNTREND is read here)


def trend_stat(dates: list, closes: list, asof: str, start: str | None = None) -> dict:
    """DH-4 (G167) check (1) inputs, the same arithmetic as research/grade_replay.Universe.checks: the G147 monthly
    trend state (research/trend_filter, 10-month average) and the close vs its 200-session simple average, on closes
    dated on or before asof and on or after the series_cut date `start`. -> {state, close, sma200, months, n} (close and
    sma200 rounded to 2 decimals - the grade reads the rounded numbers, so the validator re-derives the same) or
    {skip: reason} (fewer than 200 closes, or SHORT_HISTORY months)."""
    from research import trend_filter
    k = sum(1 for d in dates if d <= asof)
    d_, c_ = dates[:k], closes[:k]
    short = (f"SERIES_REVIEW: unadjusted corporate action on {start} - short history after it " if start
             else "short history ")
    mc = trend_filter.monthly_closes(d_, c_, asof)
    st = trend_filter.trend_state(mc, TREND_NEAR_PCT)
    if len(c_) < TREND_SMA:
        return {"skip": f"{short}({len(c_)} of {TREND_SMA} sessions needed for the 200-day average)"}
    if st == "SHORT_HISTORY":
        return {"skip": f"{short}({len(mc)} month-end closes; 11 needed for the 10-month average)"}
    return {"state": st, "close": round(c_[-1], 2), "sma200": round(sum(c_[-TREND_SMA:]) / TREND_SMA, 2),
            "months": len(mc), "n": len(c_)}


# ---------------------------------------------------------------- inputs
def algo_missing(doc: dict) -> str | None:
    """audit 1 (P2-3): why today's algo exit signals are not known, or None. A file without an algo section says nothing."""
    algo = doc.get("algo")
    if not isinstance(algo, dict) or algo.get("status") == "OK":
        return None
    return f"the algo engine gave no signals today, so an exit signal cannot be ruled out ({algo.get('reason') or algo.get('status')})"[:240]


def context(doc: dict, *, buy_rows: list[dict], stock_news: dict | None, news: dict, case_stats: dict | None = None,
            events: dict | None = None, next_sessions: list | None = None, events_note: str | None = None,
            sector_trends: dict | None = None) -> dict:
    """The ctx for case_against from the assembled latest.json 2.1 doc and the day's BUY rows. stock_news = the
    stock_news section (None when the news layer failed); case_stats = price_stats() of the store (None when the
    run did not pass it); events = {symbol: [{kind: RESULTS | BOARD_MEETING, date, source}]} (None = no dated
    filings events in this run)."""
    rf: dict = {}
    for r in doc.get("red_flags") or []:
        if isinstance(r, dict) and r.get("symbol"):
            rf.setdefault(r["symbol"], []).append({"type": r.get("type"), "level": r.get("level")})
    overall = news.get("overall")
    if news.get("layer") == "FAILED" or overall not in ("READ", "PARTIAL"):
        overall = "MISSING"
    return {"asof": doc.get("data_asof"), "red_flags": rf,
            "stock_news": None if stock_news is None else (stock_news.get("symbols") or {}),
            "news_overall": overall, "papers_not_read": papers_not_read(news), "edition": news.get("edition"), "events": events, "events_note": events_note,
            "next_sessions": next_sessions, "regime": doc.get("regime") or {}, "sector_counts": sector_counts(buy_rows),
            "watchlist": {w["symbol"]: w for w in doc.get("watchlist") or [] if isinstance(w, dict) and w.get("symbol")},
            "algo_missing": algo_missing(doc), "stats": case_stats, "sector_trends": sector_trends, "stop_pct": _num((doc.get("sell_rules") or {}).get("stop_loss_from_entry_pct"))}


def price_stats(bars_by_symbol: dict, asof: str, *, source: str, cuts: dict | None = None, cut_base=None) -> dict:
    """Checks 3 and 4 from the store's split/bonus-adjusted bars ({symbol: [{date, high, low, close}]}), on bars
    dated on or before `asof` only (no look-ahead). Per symbol: stretch {pct, p95, sma50, n, from} and atr {atr, pct,
    close}, or {skip: reason} when the last bar is not dated `asof`, the history is short or high / low is missing.
    atr_cut_pct = the top-fifth cut-off of ATR(14) / close over the symbols that have one (None with atr_reason when
    fewer than SETTINGS['atr_universe_min']). cut_base (audit 1, P2-4; Jay, D244) = the symbols the cut-off is taken over,
    None = all: with the list of all companies only those above the trading limit of D240, because the thinly traded ones swing
    more and would lift the line until it stops hardly anything. Every stock is still measured against it. cuts = {symbol: prices.series_cut date or None} (Q1 audit, 17 Dec 2026):
    the ATR starts on that date (an unadjusted demerger / CA residual, G001) and reads only the last prices.ATR_WINDOW
    bars - the same rule as the order helpers (prices.atr_window); too few bars after the cut -> {skip: SERIES_REVIEW
    reason naming the date}, shown as a skipped HIGH_VOLATILITY check. G225 (DH-4): the stretch of check 3 starts on
    the same cut date (the 50-day average and its history are read only after it); too little history after the cut
    -> {skip: SERIES_REVIEW reason naming the date}. DH-4 (G167): trend {state, close, sma200, months, n} for the setup
    grade's check (1) - research/trend_filter.trend_state of the monthly closes (G147) and the 200-session simple
    average, both after the cut; too few closes -> {skip: reason}."""
    from decision import prices
    ma, hmax, hmin = SETTINGS["stretch_ma"], SETTINGS["stretch_history_max"], SETTINGS["stretch_history_min"]
    out: dict = {}
    atr_vals = []
    for sym in sorted(bars_by_symbol):
        bars = [b for b in bars_by_symbol[sym] or [] if isinstance(b, dict) and str(b.get("date") or "") <= asof
                and _num(b.get("close")) is not None and b["close"] > 0]
        if not bars or bars[-1]["date"] != asof:
            why = f"no bar on {asof} in the store"
            out[sym] = {"stretch": {"skip": why}, "atr": {"skip": why}}
            continue
        closes = [b["close"] for b in bars]
        rec: dict = {}
        start = (cuts or {}).get(sym)
        cbars = [b for b in bars if b["date"] >= (start or "")]
        ccl = [b["close"] for b in cbars]
        dist, s = [], 0.0
        for i, x in enumerate(ccl):
            s += x
            if i >= ma:
                s -= ccl[i - ma]
            if i >= ma - 1:
                dist.append((x / (s / ma) - 1.0, cbars[i]["date"], s / ma))
        hist = dist[-hmax:]
        if len(hist) < hmin:
            short = (f"SERIES_REVIEW: unadjusted corporate action on {start} - short history after it "
                     if start else "short history ")
            rec["stretch"] = {"skip": f"{short}({len(hist)} of {hmin} sessions needed)"}
        else:
            vals = [d for d, _, _ in hist]
            rec["stretch"] = {"pct": round(hist[-1][0] * 100, 2),
                              "p95": round(_rank_value(vals, SETTINGS["stretch_top_share"]) * 100, 2),
                              "sma50": round(hist[-1][2], 2), "n": len(hist), "from": hist[0][1]}
        rec["trend"] = trend_stat([b["date"] for b in cbars], ccl, asof, start)
        # audit #4 A14: the ATR gets the bars without a good close too, as in prices.lows_and_atr: it is then skipped, never
        # worked out across the hole
        every = [b for b in bars_by_symbol[sym] if isinstance(b, dict) and (start or "") <= str(b.get("date") or "") <= asof]
        a, why = prices.atr_window(every, start, SETTINGS["atr_n"])
        if why is not None:
            rec["atr"] = {"skip": why}
        else:
            pct = round(a / closes[-1] * 100, 2)
            rec["atr"] = {"atr": round(a, 2), "pct": pct, "close": closes[-1]}
            if cut_base is None or sym in cut_base:
                atr_vals.append(pct)
        out[sym] = rec
    need = SETTINGS["atr_universe_min"]
    cut = _rank_value(atr_vals, SETTINGS["atr_top_share"]) if len(atr_vals) >= need else None
    return {"asof": asof, "source": source, "symbols": out, "atr_cut_pct": cut, "atr_n": len(atr_vals),
            "atr_group": "the universe" if cut_base is None else "the stocks with enough daily trading",       # last audit 1 (LA02-9)
            "atr_reason": None if cut is not None else f"too few stocks with an ATR ({len(atr_vals)} of {need})",
            "settings": dict(SETTINGS)}
