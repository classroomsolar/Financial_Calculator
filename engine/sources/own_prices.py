"""Prices for the browser's "My money" page (gaps G381, G382; register D212): two public files beside latest.json.

  website/data/nse_closes.json   the last official close of EVERY share of NSE's equity list, with the highest close since this
                                 file began and the splits / bonuses seen since then (shares outside the Nifty 500 have no row in
                                 latest.json, so the stop-loss of such a holding could not be checked)
  website/data/fund_navs.json    the last NAV of every growth plan in AMFI's NAVAll file, with its name and kind

Both hold the whole market, never a list of what Jay owns: his file stays in his browser, which picks its own rows out of them
(CLAUDE.md rule 5). They feed no ranking, no Buy list and no paper trade, and the daily run does not wait for them.

Sources (CLAUDE.md rule 3): NSE's official MCP endpoint (get_bulk_quote, get_corporate_actions) for the symbols of the
market-data job's nse_equity_symbols.csv; AMFI NAVAll.txt. No other source, no key.

nse_closes.json
  dates   the sessions seen, oldest first; every number below that is a date is a place in this list
  stocks  {SYMBOL: {"f": first session, "p": [session, close, session, close, ...], "e": [[ex-date, factor | null], ...], "c": [...]}}
          p = the closes that are higher than every later close (so p's first pair at or after a buying day is the highest close
          since then) and, last, the newest close itself. Prices before a split, bonus or dividend are multiplied by its factor.
          e = splits and bonuses since the file began; the day is the first one on which the share is traded in the new number of
          shares: after a merger of shares it stands still for days after the ex-date, and his broker shows the old shares that
          long (LA10-2). factor null = a price jump nobody explains, or a demerger or rights issue without a number: the old closes
          are dropped and the site asks for a check by hand - never a false Sell, however old the jump is (LA10-6).
          c = dividends, [[ex-date, factor | null], ...], factor = 1 - dividend / last close before it, read as for the 500
          (store.unadjusted_cash_events, G158); null = NSE's text gives no amount. The site takes them off the buying price, so a
          payout is no loss (ST13-B2-6; audit 1, P6-5). Every night the ones that the two price stores know and this file lacks are put in
          (fill_dividends; LA06-2): those from before the file began, from before a change of symbol, and the small ones nobody asked about.
  renamed  {OLD SYMBOL: symbol now}, the reviewed rows of engine/config/symbol_renames.json (LA06-5): the row of the old symbol is carried
          over to the new one, and the site reads his old symbol as the new one. A symbol that is traded again under its old name is left out.
  ask_again  {SYMBOL: its row before a question NSE did not answer, + "n": the closes since}. The share itself stands under stocks as
          "check by hand" meanwhile; the next run asks again and puts the true row back (audit #4 B5). The site does not read this part.
fund_navs.json
  funds   [[scheme code, name, "D" | "R", kind | null, NAV, date], ...]; kind = equity | debt | liquid | commodity where AMFI's
          own category says so, else null (index funds, hybrids, funds of funds: the holder's file or Jay decides)

NSE's previous close is NOT adjusted on an ex-date (BOSCHLTD 23 Dec 2026: 54,735 -> open 2,815), so a split is asked for: a share
that opens 2% lower than the whole market opened, or closes 12% away from its last close, is looked up in NSE's corporate actions
(after a night without a run: 5% lower than its last close in the file). A smaller bonus or dividend is not looked for: it moves the
highest close by about 2%. Measured on the 59 dividends of 3% or more in 2026: 53 are found (43 with a limit of 3%).

NSE keeps ONE row per symbol and day, and on some days that is not the share but its preference share or a block deal (AARTISURF 29 Jun
2026: series P1 at 244.35, the share stood at 373.75). The quote does not say its series, the history does. So before a corporate action
is asked for, and when the quote's previous close is not the last close of this file, the history is asked: a day on which it holds only
another paper is a day without a close, and the old one stays with its date (audit 1, P6-1). After a night without a run nearly every
previous close differs, so only a quote with one single price (open = high = low = close, as a block deal has) is asked as well; and when
the history shows that the last close of the file was another paper, that one goes and the closes since the one before it are read (LA06-9).

A session the file never saw - a night without a run, a special session on a weekend - gets its day in `dates`, and the quote's previous
close is the close of that day (LA14-7): it can be the highest one.

FAIL CLOSED, per file: a source that does not answer, too few rows, or a file that fails its own check = the old file stays, exit 3.
A damaged nse_closes.json is never replaced by a new one: the highest closes stand nowhere else. The message says how to repair it.

CLI: python engine/sources/own_prices.py run --symbols FILE [--out-dir website/data] [--only closes|funds] [--store DIR ...]
     python engine/sources/own_prices.py hand-over --from DIR [--out-dir website/data]     copies the files that are not older (LA06-10)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from statistics import median

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from decision import calendar as cal  # noqa: E402
from decision.ledger import rename_map  # noqa: E402
from sources import mf_nav  # noqa: E402
from sources.nse_mcp import BULK_MAX, DEFAULT_URL, NseMcpClient, SourceDataError  # noqa: E402
from universe import store  # noqa: E402

REPO = ENGINE.parent
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
CLOSES, FUNDS = "nse_closes.json", "fund_navs.json"
CLOSES_SCHEMA, FUNDS_SCHEMA = "nse-closes-1", "fund-navs-1"
SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9&_.\-]{0,19}$")
MIN_SHARE = 0.80            # of the asked symbols must have a close (some never trade); fewer = a broken reply
MIN_SYMBOLS, MIN_FUNDS = 2000, 1500
ASK_OPEN, ASK_CLOSE = 0.98, 0.12        # when NSE's corporate actions are asked (see the module text); against the market's own move
ASK_MISSED = 0.95           # ... and for the whole move when sessions are missing between the file and today
MIN_MARKET = 500            # shares needed to say how the market itself opened and moved
JUMP_LOW, JUMP_HIGH = 0.65, 1.5         # a move past these without a split or bonus is nobody's normal day (NSE's widest band is 20%)
# audit #4 B11, price store Dec 2021 - Dec 2026 scaled to all shares: about 18 a night, one night in five years above 400
MAX_CA_CALLS = 400          # shares asked about in one night (two questions each)
MAX_OTHER_PREV = 100        # more quotes than this whose previous close is not the file's last close = a session the file never saw
CA_GIVE_UP = 5              # so many calls in a row without an answer = the tool is down: the rest is asked next time
MAX_BAD_ROWS = 20           # own rows that fail the file's rule: one share is set to "check by hand", many = a fault of the program
KEEP_DAYS = 45              # a share without a new close (suspended, renamed, delisted) leaves the file after this
MAX_NAV_AGE_DAYS = 30       # an older NAV = a closed plan
MAX_BYTES = 3_000_000
NO_FACTOR = re.compile(r"demerg|spin.?off|arrangement|amalgam|reduction of capital|capital reduction|rights", re.I)
KINDS = ("equity", "debt", "liquid", "commodity")


class OwnPricesError(Exception):
    """The new file cannot be trusted; the old one stays."""


def _num(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0 else None


def _iso(s):
    try:
        return dt.date.fromisoformat(str(s)[:10]).isoformat()
    except ValueError:
        return None


# ---------------------------------------------------------------- shares
def read_symbols(path) -> list[str]:
    with open(path, encoding="utf-8", newline="") as fh:
        syms = sorted({(r.get("symbol") or "").strip().upper() for r in csv.DictReader(fh)} - {""})
    bad = [s for s in syms if not SYMBOL_RE.match(s)]
    if len(bad) > MAX_BAD_ROWS:
        raise OwnPricesError(f"symbol list: {len(bad)} names not NSE-style, {bad[:3]}")
    if bad:                                      # one odd line never stops the closes of all others (audit #4 B2)
        print(f"OWN_PRICES closes: left out, not NSE-style: {bad}")
    return [s for s in syms if s not in bad]


def fetch_quotes(symbols: list[str], client) -> tuple[dict, list[str]]:
    """-> ({symbol: quote}, errors). A chunk that fails is asked once more; what is missing then is only counted."""
    quotes, errors = {}, []
    chunks = [symbols[i:i + BULK_MAX] for i in range(0, len(symbols), BULK_MAX)]
    for attempt in (1, 2):
        again = []
        for c in chunks:
            try:
                got, _ = client.bulk_quote(c)
            except Exception as e:  # noqa: BLE001 - a transport or tool fault of one chunk
                again.append(c)
                if attempt == 2:
                    errors.append(f"{c[0]}..{c[-1]}: {type(e).__name__}: {str(e)[:120]}")
                continue
            quotes.update({s: q for s, q in got.items() if s in c})
        chunks = again
        if not chunks:
            break
    return quotes, errors


def _share_rows(client, symbol: str, base_day: str, asof: str) -> dict:
    """{day: {"c", "o", "pc"} | None} from base_day to asof, from NSE's history: None = that day's row is another paper of the company."""
    months = (dt.date.fromisoformat(asof) - dt.date.fromisoformat(base_day)).days // 28 + 1
    out = {}
    for b in store.bars_from_mcp(client.series_rows(symbol, months, asof)):
        if base_day <= b["date"] <= asof:
            c = _num(b["close"])
            if store.series_rank(b) and c is None:
                continue                              # the share's own row without a price says nothing
            out[b["date"]] = {"c": c, "o": _num(b["open"]), "pc": _num(b["prev_close"])} if store.series_rank(b) else None
    return out


def _actions(client, symbol: str, after: str, upto: str, closes: list) -> tuple[list | None, list, str | None]:
    """NSE's corporate actions with after < ex-date <= upto. closes: [(day, close as traded), ...] of the same days, oldest first.
    -> (splits and bonuses [(ex-date, factor), ...], dividends [(ex-date, factor | None), ...], None); (None, [], ex-date) = one
    that changes the price and has no factor."""
    by: dict[str, float] = {}
    cash = []
    for a in client.corporate_actions(symbol, after, upto):
        d, x = _iso(a.get("exDate")), _num(a.get("adjustmentFactor"))
        if d is None or not after < d <= upto:
            continue
        if a.get("actionType") not in ("SPLIT", "BONUS"):
            if a.get("actionType") != "DIVIDEND" and NO_FACTOR.search(str(a.get("purpose") or "")):
                return None, [], d                # a demerger, rights issue ...: the price falls and nobody publishes a factor
            cash.append(a)
            continue
        if x is None:
            return None, [], d
        by[d] = by.get(d, 1.0) * x
    paid = []
    for c in store.unadjusted_cash_events([{"date": d, "close": v} for d, v in closes], cash, None, 0.0):
        f = None if c["share"] is None else round(1 - c["share"], 6)
        paid.append((c["ex_date"], f if f is not None and 0 < f <= 1 else None))
    return sorted((d, f) for d, f in by.items() if f != 1.0), paid, None


def _own(base: dict) -> dict:
    return {k: base[k] for k in ("f", "p", "e", "c") if k in base}


def _push(p: list, i: int, c: float) -> list:
    """Suffix maxima: every close that is not higher than the new one goes; the new one stands last."""
    p = list(p)
    while p and p[-1] <= c:
        p = p[:-2]
    return p + [i, c]


def _scaled(p: list, dates: list, factors: list) -> list:
    """The closes p in today's shares. audit #4 B2: not rounded to paise (two peaks became one number, and a file with two equal
    peaks was refused every night), and pushed one by one, so two that are equal all the same become the later one."""
    out: list = []
    for i, v in zip(p[::2], p[1::2]):
        k = math.prod(f for ex, f in factors if ex > dates[i])
        out = _push(out, i, v if k == 1.0 else float(f"{v * k:.10g}"))
    return out


def _row_ok(s, r, n_dates: int, keys: frozenset = frozenset("fpec")) -> bool:
    if not (isinstance(s, str) and SYMBOL_RE.match(s) and isinstance(r, dict) and set(r) <= keys and isinstance(r.get("p"), list)):
        return False
    p = r["p"]
    idx, val = p[::2], p[1::2]
    ok = len(p) >= 2 and len(p) % 2 == 0 and all(isinstance(i, int) and not isinstance(i, bool) and 0 <= i < n_dates for i in idx)
    ok = ok and all(_num(v) is not None for v in val) and idx == sorted(set(idx)) and all(a > b for a, b in zip(val, val[1:]))
    ok = ok and isinstance(r.get("f"), int) and 0 <= r["f"] <= idx[0] and isinstance(r.get("e", []), list) and isinstance(r.get("c", []), list)
    ok = ok and all(isinstance(e, list) and len(e) == 2 and _iso(e[0]) == e[0] and (e[1] is None or _num(e[1]) is not None)
                    for e in r.get("e", []) + r.get("c", []))
    days = [e[0] for e in r.get("c", [])] if ok else []
    return ok and days == sorted(set(days)) and all(e[1] is None or e[1] <= 1 for e in r.get("c", []))      # one payout is never taken off twice


def _wait_ok(s, r, n_dates: int) -> bool:
    """A row of ask_again: a normal row + "n", every close since then in the order of the days."""
    n = r.get("n") if isinstance(r, dict) else None
    if not _row_ok(s, r, n_dates, frozenset("fpecn")) or not isinstance(n, list) or len(n) % 2:
        return False
    idx = [r["p"][-2]] + n[::2]
    return (all(isinstance(i, int) and not isinstance(i, bool) and 0 <= i < n_dates for i in idx) and idx == sorted(set(idx))
            and all(_num(v) is not None for v in n[1::2]))


def _empty(d) -> bool:
    """The starting file (no day, no share yet)."""
    return isinstance(d, dict) and d.get("schema") == CLOSES_SCHEMA and not d.get("dates") and not d.get("stocks") and d.get("asof") is None


def _damaged(why: str) -> OwnPricesError:
    # audit #4 B9: a new file in place of a damaged one would lose every highest close for ever, with a green job
    return OwnPricesError(f"{CLOSES} on disk is damaged ({why[:120]}) and holds the only highest closes, so nothing is written over it. Repair: "
                          f"git log -- website/data/{CLOSES}, then git checkout <last good commit> -- website/data/{CLOSES}, and commit. Only to begin "
                          'again from today: write {"schema":"' + CLOSES_SCHEMA + '","asof":null,"since":null,"dates":[],"stocks":{}} into it.')


def update_closes(old: dict | None, quotes: dict, client, *, now: dt.datetime, holidays=None, source: str = "", names: dict | None = None) -> tuple[dict, dict]:
    """The next nse_closes.json. -> (doc, log). Pure but for the client's two questions. old: None or the starting file = begin today."""
    today = now.astimezone(IST).date().isoformat()
    rows = {}
    for s, q in quotes.items():
        c, d = _num(q.get("close")), _iso(q.get("date"))
        if c is not None and d is not None and d <= today:
            rows[s] = {"c": c, "d": d, "pc": _num(q.get("prev_close")), "o": _num(q.get("open")),
                       "flat": _num(q.get("open")) == _num(q.get("high")) == _num(q.get("low")) == c}
    if not rows:
        raise OwnPricesError("no usable close in the replies")
    asof = Counter(r["d"] for r in rows.values()).most_common(1)[0][0]
    if not cal.is_session(dt.date.fromisoformat(asof), holidays):
        raise OwnPricesError(f"most closes are of {asof}, which is no NSE session")
    if old is None or _empty(old):
        dates, stocks, waiting = [], {}, {}
    else:
        bad = check_closes(old)
        if bad:
            raise _damaged("; ".join(bad[:2]))
        dates, stocks, waiting = list(old["dates"]), old["stocks"], old.get("ask_again") or {}
    log = {"asof": asof, "ca_asked": 0, "ca_failed": [], "events": [], "unexplained": [], "bad_rows": [], "new": 0, "dropped": [],
           "older_than_file": 0, "other_paper": [], "dividends": [], "renamed": [], "wrong_close": []}
    if dates and asof < dates[-1]:
        raise OwnPricesError(f"the replies are of {asof}, older than the file ({dates[-1]})")
    stocks, names, log["renamed"] = follow_renames(stocks, waiting, dates, names or {}, {s for s, r in rows.items() if r["d"] == asof})
    lost = []
    if not dates:
        dates.append(asof)
    elif asof > dates[-1]:
        # a close of an earlier day (a share that did not trade) keeps its own date when it is known
        odd = sum(1 for s, r in rows.items() if r["d"] == asof and s in stocks and stocks[s]["p"][-2] == len(dates) - 1 and r["pc"]
                  and abs(r["pc"] / stocks[s]["p"][-1] - 1) > 1e-4)
        lost = _lost_days(dates[-1], asof, odd > MAX_OTHER_PREV, holidays)
        dates += lost + [asof]
    at = {d: i for i, d in enumerate(dates)}
    n = len(dates) - 1

    def too_old(day: str) -> bool:
        return (dt.date.fromisoformat(asof) - dt.date.fromisoformat(day)).days > KEEP_DAYS

    def by_hand(o, last, ex=None):
        """A jump nobody explains: the old closes go, the site asks for a check by hand. last: [session, close]."""
        return {"f": last[0], "p": list(last), "e": list(o.get("e") or []) + [[ex or asof, None]]} | ({"c": o["c"]} if o.get("c") else {})

    # how the market itself opened and moved: on 7 Apr 2025 four shares of five opened 5% lower, and none of them was a split
    traded = [(r, stocks[s]["p"]) for s, r in rows.items() if r["d"] == asof and s in stocks and stocks[s]["p"][-2] < n]
    opens = [r["o"] / r["pc"] for r, _ in traded if r["o"] and r["pc"]]
    moves = [r["c"] / p[-1] for r, p in traded]
    m_open = median(opens) if len(opens) >= MIN_MARKET else 1.0
    m_move = median(moves) if len(moves) >= MIN_MARKET else 1.0
    wild = sum(not JUMP_LOW <= x <= JUMP_HIGH for x in moves)
    if wild > MAX_CA_CALLS:
        raise OwnPricesError(f"{wild} shares moved like a split in one night: the replies are not believed")
    # quotes whose previous close is not the last close of the file: another paper, or a session the file never saw (then nearly all)
    other_prev = {s for s, r in rows.items() if r["d"] == asof and s in stocks and stocks[s]["p"][-2] < n and r["pc"]
                  and abs(r["pc"] / stocks[s]["p"][-1] - 1) > 1e-4}
    if lost or len(other_prev) > MAX_OTHER_PREV:
        other_prev = {s for s in other_prev if rows[s]["flat"]} if lost else set()                    # LA06-9
    out, again, silent = {}, {}, 0

    def share_rows(s, base_day):
        """NSE's history of one share, inside the budget of the night."""
        if silent >= CA_GIVE_UP or log["ca_asked"] >= MAX_CA_CALLS:
            raise OwnPricesError("not asked")
        log["ca_asked"] += 1
        return _share_rows(client, s, base_day, asof)

    def read_closes(s, base):
        """NSE's history against a row of the file -> (the row without last closes that were another paper | None when none is left, the closes
        of the share after it [session, close, ...], the history). Closes stand in the shares of the file's last day."""
        p, back = base["p"], [(d, f) for d, f in (base.get("e") or []) + (base.get("c") or []) if f is not None]
        seen = share_rows(s, dates[p[-2]])
        while p and seen.get(dates[p[-2]], 0) is None:            # LA06-9
            log["wrong_close"].append(f"{s} {dates[p[-2]]} {p[-1]:g}")
            p = p[:-2]
            seen = share_rows(s, dates[p[-2] if p else base["f"]])
        i0, c0, closes = (p[-2], p[-1], []) if p else (-1, None, [])
        for d, x in sorted(seen.items()):
            i = at.get(d)
            if not x or i is None or i <= i0:
                continue
            k = math.prod(f for ex, f in back if ex > d)
            if c0 and x["pc"] and i0 < i - 1 and abs(x["pc"] * k / c0 - 1) > 1e-4 and JUMP_LOW <= x["pc"] * k / c0 <= JUMP_HIGH:
                closes += [i - 1, x["pc"] * k]                   # LA14-7: a day for which NSE's service has no row of the share
            i0, c0 = i, x["c"] * k
            closes += [i0, c0]
        return ({**base, "p": p} if p else None), closes, seen

    def first_close(s, r):
        """May this quote begin a row? On the first day of the file nothing is asked. No answer = no row yet, the next run asks again."""
        nonlocal silent
        if len(dates) == 1:
            return True
        try:
            ok = bool(share_rows(s, r["d"]).get(r["d"]))
            silent = 0
        except Exception as e:  # noqa: BLE001 - as below
            silent += not isinstance(e, (SourceDataError, OwnPricesError))
            log["ca_failed"].append(f"{s}: {type(e).__name__}")
            return False
        if not ok:
            log["other_paper"].append(s)
        return ok

    # today's questions first; those left open by an earlier run take what is left of the budget
    for s in sorted(set(stocks) | set(rows), key=lambda s: (s in waiting, s)):
        o, r, w = stocks.get(s), rows.get(s), waiting.get(s)
        if w and too_old(dates[w["p"][-2]]):                     # never answered: it stays "check by hand"
            w = None
        if r is None or r["d"] != asof:                          # no close of this session: the last known one stays, with its date
            if o and not too_old(dates[o["p"][-2]]):
                out[s] = o
                if w:
                    again[s] = w
            elif o:
                log["dropped"].append(s)
            continue
        if o is None:
            if first_close(s, r):
                log["new"] += 1
                out[s] = {"f": n, "p": [n, r["c"]]}
            continue
        if o["p"][-2] == n and not w:                            # the same session again: a second run changes nothing
            out[s] = o
            continue
        base = _own(w or o)
        since = list(w["n"]) if w else []                        # the closes after base, as traded
        if not since or since[-2] < n:
            since += [n, r["c"]]
        last_i, last_c = base["p"][-2], base["p"][-1]
        # the move since the last close in the file; days without one (a run that failed, a share that did not trade) are one long move
        move = r["c"] / last_c
        opened = (r["o"] or r["c"]) / (r["pc"] or last_c)
        missed = r["pc"] is not None and abs(r["pc"] / last_c - 1) > 1e-4        # sessions the file never saw: their opens are not known
        splits, paid, ex = [], [], None
        worth = opened / m_open < ASK_OPEN or abs(move / m_move - 1) > ASK_CLOSE or (missed and move / m_move < ASK_MISSED)
        if w or worth or s in other_prev:
            try:
                good, closes, seen = read_closes(s, base)
                if any(dates[i] not in seen for i in since[::2]):
                    raise SourceDataError("the history does not reach the day of the quote")
                if any(seen[dates[i]] is None for i in since[::2]):
                    log["other_paper"].append(s)
                    since = [x for i, c in zip(since[::2], since[1::2]) if seen[dates[i]] for x in (i, c)]
                base = good or base
                if closes and closes[-2] > last_i:
                    splits, paid, ex = _actions(client, s, dates[last_i], dates[closes[-2]],
                                                ([(dates[last_i], last_c)] if good else []) + [(d, x["c"]) for d, x in sorted(seen.items()) if x])
                    done = {x[0] for x in (base.get("e") or []) + (base.get("c") or [])}        # no event is taken twice
                    splits, paid = splits and [x for x in splits if x[0] not in done], [x for x in paid if x[0] not in done]
                silent = 0
            except Exception as e:  # noqa: BLE001 - audit #4 B5: no answer is not "nothing happened": by hand now, asked again next run
                silent += not isinstance(e, (SourceDataError, OwnPricesError))    # = an answer about one share, or no call at all
                log["ca_failed"].append(f"{s}: {type(e).__name__}")
                log["unexplained"].append(s)
                out[s] = by_hand(base, (since or base["p"])[-2:])
                again[s] = base | {"n": since}
                continue
            if good is None and not closes:                      # not one close of the share is known: no row until it has one
                continue
            if good is None:                                     # the row begins again with the first one
                good, closes = {**base, "f": closes[0], "p": closes[:2]}, closes[2:]
            base, since = good, closes                           # since may be empty: then the last close stays, with its date
            move = (since or base["p"])[-1] / base["p"][-1]
        elif lost and missed and last_i < n - 1 and JUMP_LOW <= r["pc"] / last_c <= JUMP_HIGH:
            since = [n - 1, r["pc"], n, r["c"]]                  # LA14-7: the close of the last day the file never saw
        days = [dates[i] for i in since[::2]]
        splits = splits and [(next((t for t in days if t >= d), d), f) for d, f in splits]                # LA10-2
        known = [(d, f) for d, f in paid if f is not None]
        if splits is None or not JUMP_LOW <= move / math.prod(f for _, f in splits + known) <= JUMP_HIGH:
            log["unexplained"].append(s)
            out[s] = by_hand(base, (since or base["p"])[-2:], ex)
            continue
        e = list(base.get("e") or []) + [[d, round(f, 6)] for d, f in splits]
        c = list(base.get("c") or []) + [[d, f] for d, f in paid]
        log["events"] += [f"{s} {d} x{f:g}" for d, f in splits]
        log["dividends"] += [f"{s} {d} " + (f"x{f:g}" if f else "amount not read") for d, f in paid]
        row = {"f": base["f"], "p": _scaled(base["p"] + since, dates, splits + known)} | ({"e": e} if e else {}) | ({"c": c} if c else {})
        if not _row_ok(s, row, n + 1):                           # audit #4 B2: one bad share never stops the file for all others
            log["bad_rows"].append(s)
            row = by_hand(base, (since or base["p"])[-2:])
        out[s] = row
    for s, r in rows.items():
        # audit #4 B4: a share that left must not come back, this night or the next, with its old close and without its highest one
        if r["d"] != asof and s not in out and s not in stocks and r["d"] in at and not too_old(r["d"]):
            if first_close(s, r):
                out[s] = {"f": at[r["d"]], "p": [at[r["d"]], r["c"]]}
        elif r["d"] != asof and s not in out:
            log["older_than_file"] += 1
    if len(log["bad_rows"]) > MAX_BAD_ROWS:
        raise OwnPricesError(f"{len(log['bad_rows'])} rows fail the file's own rule: {log['bad_rows'][:5]}")
    doc = {"schema": CLOSES_SCHEMA, "asof": asof, "since": dates[0],
           "updated_at_ist": now.astimezone(IST).isoformat(timespec="seconds"), "source": source or f"NSE official MCP endpoint {DEFAULT_URL}",
           "note": "Every share of NSE's equity list; nobody's holdings. Official closes, splits, bonuses and dividends applied.",
           "dates": dates} | ({"renamed": dict(sorted(names.items()))} if names else {}) | ({"ask_again": dict(sorted(again.items()))} if again else {}) | {"stocks": dict(sorted(out.items()))}
    return doc, log


def _lost_days(last: str, asof: str, unseen: bool, holidays) -> list[str]:
    """The sessions between the last day of the file and this one: by the calendar; when it knows none and the market's previous closes are not
    those of the file (`unseen`), a special session: the day before."""
    d, out = cal.next_session(dt.date.fromisoformat(last), holidays), []
    while d.isoformat() < asof:
        out.append(d.isoformat())
        d = cal.next_session(d, holidays)
    eve = (dt.date.fromisoformat(asof) - dt.timedelta(days=1)).isoformat()
    return out or ([eve] if unseen and eve > last else [])


def follow_renames(stocks: dict, waiting: dict, dates: list, names: dict, live: set) -> tuple[dict, dict, list]:
    """LA06-5: a row under an old symbol is carried over to the new one. names {old: now}; live = symbols with a price of this session.
    -> (stocks, {old: now} without the old symbols that are traded again, ["OLD -> NEW", ...])"""
    stocks, done = dict(stocks), []
    names = {o: n for o, n in names.items() if o not in live}
    for old, new in names.items():
        o, n = stocks.get(old), stocks.get(new)
        if o is None or old in waiting or new in waiting or (n and n["f"] <= o["p"][-2]):      # both on one day: no change of symbol
            continue
        row = _own(o)
        if n:
            e, c = n.get("e") or [], n.get("c") or []
            done_e, done_c = {x[0] for x in o.get("e") or []}, {x[0] for x in o.get("c") or []}        # the old row's closes hold these
            e, c = [x for x in e if x[0] not in done_e], [x for x in c if x[0] not in done_c]
            row = {"f": o["f"], "p": _scaled(o["p"] + n["p"], dates, [(d, f) for d, f in e + c if f is not None]),
                   "e": (o.get("e") or []) + e, "c": sorted((o.get("c") or []) + c)}
            if any(f is None for _, f in e):                      # a jump nobody explains: the closes before it stay out
                row.update(f=n["f"], p=list(n["p"]))
            row = {k: v for k, v in row.items() if v != []}
        del stocks[old]
        stocks[new] = row
        done.append(f"{old} -> {new}")
    return stocks, names, done


def fill_dividends(doc: dict, stores) -> list[str]:
    """LA06-2: the dividends that a price store (a checkout of market-data or market-data-all) knows and the file lacks go in, as
    unadjusted_cash_events reads them for the 500; closes of the file before such an ex-date are multiplied by its factor. An amount the
    file could not read is replaced. A store that cannot be read is named and changes nothing. -> ["SYMBOL ex-date", ...]"""
    dates, out = doc["dates"], []
    for root in map(Path, stores):
        man = (_load(root / "manifest.json") or {}).get("symbols") or {}
        if not man:
            print(f"OWN_PRICES dividends: {root.name} cannot be read; nothing taken from it")
        for s, e in man.items():
            ca = e.get("corporate_actions") or {}
            if not (ca.get("dividend_events") or ca.get("other_events")) or s not in doc["stocks"]:
                continue
            paid = None
            for row in (doc["stocks"][s], doc.get("ask_again", {}).get(s)):
                if row is None:
                    continue
                if paid is None:
                    bars, _ = store.read_bars_checked(store.raw_path(root, s))          # a damaged file gives no dividend, and stops nothing
                    paid = {c["ex_date"]: None if c["share"] is None or not 0 <= c["share"] < 1 else round(1 - c["share"], 6) for c in
                            store.unadjusted_cash_events(bars, ca.get("dividend_events"), ca.get("other_events"), 0.0) if c["kind"] == "DIVIDEND"}
                mine = dict(row.get("c") or [])
                new = {d: f for d, f in paid.items() if d <= dates[row["p"][-2]] and (d not in mine or (mine[d] is None and f is not None))}
                if new:
                    row["c"] = [[d, f] for d, f in sorted({**mine, **new}.items())]
                    row["p"] = _scaled(row["p"], dates, [(d, f) for d, f in new.items() if f is not None])
                    out += [f"{s} {d}" for d in sorted(new)]
    return out


def check_closes(d) -> list[str]:
    """The file's own rules -> problems ([] = good)."""
    if not isinstance(d, dict) or d.get("schema") != CLOSES_SCHEMA:
        return ["not a nse-closes-1 file"]
    dates, stocks = d.get("dates"), d.get("stocks")
    if not isinstance(dates, list) or not dates or any(_iso(x) != x for x in dates) or dates != sorted(set(dates)):
        return ["dates are not a rising list of days"]
    if d.get("asof") != dates[-1] or d.get("since") != dates[0]:
        return ["asof / since do not match dates"]
    if not isinstance(stocks, dict) or not stocks:
        return ["no stocks"]
    out = [f"{s}: bad row {json.dumps(r)[:80]}" for s, r in stocks.items() if not _row_ok(s, r, len(dates))]
    waiting = d.get("ask_again", {})
    if not isinstance(waiting, dict):
        return out + ["ask_again is no list of shares"]
    ren = d.get("renamed", {})
    if not isinstance(ren, dict) or any(not (isinstance(n, str) and SYMBOL_RE.match(o) and SYMBOL_RE.match(n)) or o == n or n in ren for o, n in ren.items()):
        out.append("renamed is no list of symbols")
    return out + [f"{s}: bad waiting row {json.dumps(r)[:80]}" for s, r in waiting.items() if s not in stocks or not _wait_ok(s, r, len(dates))]


# ---------------------------------------------------------------- funds
def fund_kind(category: str | None, name: str) -> str | None:
    """AMFI's own category line -> the holdings file's mf_kind, only where it is certain."""
    # audit #4 B10: a fund of mining companies ("DSP World Gold Mining Overseas Equity Omni FoF") holds shares, no metal; and AMFI's newer
    # category of the gold and silver funds of funds is "Fund of Funds Scheme (Domestic)" (MFapi, scheme 120473, read 28 Dec 2026)
    c, n = (category or "").lower(), name.lower()
    metal = re.search(r"\b(gold|silver)\b", n) and not re.search(r"\b(mining|miners?|equity|overseas|global|world)\b", n)
    if "equity scheme" in c or "elss" in c:
        return "equity"
    if "liquid fund" in c or "overnight fund" in c:
        return "liquid"
    if "debt scheme" in c or "income" in c or "gilt" in c or "money market" in c:
        return "debt"
    if "gold etf" in c or (metal and "overseas" not in c and any(x in c for x in ("other scheme", "etf", "fof", "fund of funds"))):
        return "commodity"
    return None


def build_funds(text: str, *, now: dt.datetime, source: str) -> dict:
    today = now.astimezone(IST).date()
    rows = []
    for r in mf_nav.parse_navall(text).values():
        # the older AMFI layout has no Plan / Option column: both then stand in the name
        words = " ".join(x for x in (r["scheme_name"], r["plan"], r["option"]) if x).lower()
        if r["nav"] is None or not r["nav_date"] or not re.search(r"\bgrowth\b", words) or re.search(r"\b(idcw|dividend)\b", (r["option"] or "").lower()):
            continue
        age = (today - dt.date.fromisoformat(r["nav_date"])).days
        if not 0 <= age <= MAX_NAV_AGE_DAYS:
            continue
        plan = "D" if re.search(r"\bdirect\b", words) else "R"
        rows.append([r["scheme_code"], " ".join(r["scheme_name"].split()), plan, fund_kind(r["category"], r["scheme_name"]), r["nav"], r["nav_date"]])
    rows.sort(key=lambda x: int(x[0]))
    return {"schema": FUNDS_SCHEMA, "asof": max((x[5] for x in rows), default=None),
            "updated_at_ist": now.astimezone(IST).isoformat(timespec="seconds"), "source": source,
            "note": "Every growth plan in AMFI's file; nobody's holdings. Columns: scheme code, name, D = direct / R = regular, kind, NAV, date of the NAV.",
            "funds": rows}


def check_funds(d, minimum: int = 1) -> list[str]:
    if not isinstance(d, dict) or d.get("schema") != FUNDS_SCHEMA or not isinstance(d.get("funds"), list):
        return ["not a fund-navs-1 file"]
    f = d["funds"]
    if len(f) < minimum:
        return [f"only {len(f)} funds"]
    bad = [x for x in f if not (isinstance(x, list) and len(x) == 6 and re.fullmatch(r"\d{3,7}", str(x[0])) and isinstance(x[1], str) and x[1]
                                and x[2] in ("D", "R") and (x[3] is None or x[3] in KINDS) and _num(x[4]) is not None and _iso(x[5]) == x[5])]
    out = [f"bad fund row {json.dumps(x)[:100]}" for x in bad[:3]]
    if len({x[0] for x in f if isinstance(x, list) and x}) != len(f):
        out.append("a scheme code stands twice")
    if not bad and d.get("asof") != max(x[5] for x in f):
        out.append("asof does not match the rows")
    return out


# ---------------------------------------------------------------- files and CLI
def _load_closes(path: Path):
    """None = there is no file yet. A file that cannot be read is damaged, not missing (audit #4 B9)."""
    if not path.exists():
        return None
    d = _load(path)
    if d is None:
        raise _damaged("it cannot be read as JSON")
    return d


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def dump(doc: dict) -> str:
    """One row a line, so a day's change stays small in git."""
    key = "stocks" if "stocks" in doc else "funds"
    head = {k: v for k, v in doc.items() if k != key}
    comp = {"ensure_ascii": False, "separators": (",", ":")}
    body = doc[key]
    rows = ([json.dumps(k, **comp) + ":" + json.dumps(v, **comp) for k, v in body.items()] if isinstance(body, dict)
            else [json.dumps(v, **comp) for v in body])
    a, b = ("{", "}") if isinstance(body, dict) else ("[", "]")
    return json.dumps(head, **comp)[:-1] + f',\n"{key}":{a}\n' + ",\n".join(rows) + f"\n{b}}}\n"


def _write(path: Path, doc: dict) -> int:
    text = dump(doc)
    if json.loads(text) != doc:
        raise OwnPricesError(f"{path.name}: the written text does not read back")
    if len(text.encode()) > MAX_BYTES:
        raise OwnPricesError(f"{path.name}: {len(text.encode())} bytes, more than {MAX_BYTES}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
    return len(text.encode())


def run_closes(out_dir: Path, symbols: list[str], client, now: dt.datetime, holidays=None, min_symbols: int = MIN_SYMBOLS, stores=()) -> str:
    if len(symbols) < min_symbols:
        raise OwnPricesError(f"symbol list has {len(symbols)} rows, fewer than {min_symbols}")
    path = out_dir / CLOSES
    old = _load_closes(path)
    quotes, errors = fetch_quotes(symbols, client)
    if len(quotes) < MIN_SHARE * len(symbols):
        raise OwnPricesError(f"closes for {len(quotes)} of {len(symbols)} symbols; {errors[:2]}")
    doc, log = update_closes(old, quotes, client, now=now, holidays=holidays, names=rename_map())
    filled = fill_dividends(doc, stores)
    bad = check_closes(doc)
    if bad:
        raise OwnPricesError(f"{len(bad)} bad row(s): {bad[:2]}")
    size = _write(path, doc)
    return (f"closes of {doc['asof']} for {len(doc['stocks'])} shares (asked {len(symbols)}, answered {len(quotes)}), highest close since "
            f"{doc['since']}, {size} bytes | splits and bonuses {log['events'] or 'none'} | dividends {log['dividends'] or 'none'} | "
            f"dividends taken from the price stores {len(filled)} {filled[:5] if filled else ''} | new symbols {log['renamed'] or 'none'} | "
            f"unexplained jumps {log['unexplained'] or 'none'} | last closes that were another paper {log['wrong_close'] or 'none'} | not the share but another paper {log['other_paper'] or 'none'} | "
            f"new {log['new']} dropped {len(log['dropped'])} | corporate actions asked {log['ca_asked']}, not answered {log['ca_failed'][:3]} | "
            f"check by hand until answered {len(doc.get('ask_again', {}))} | rows reset {log['bad_rows'] or 'none'}")


def run_funds(out_dir: Path, get, now: dt.datetime, min_funds: int = MIN_FUNDS) -> str:
    err = None
    for url in mf_nav.AMFI_URLS:
        try:
            doc = build_funds(get(url), now=now, source=url)
            bad = check_funds(doc, min_funds)
            if bad:
                raise OwnPricesError("; ".join(bad))
            old = _load(out_dir / FUNDS)
            if old and not check_funds(old) and old["asof"] > doc["asof"]:
                raise OwnPricesError(f"NAVs of {doc['asof']}, older than the file ({old['asof']})")
            size = _write(out_dir / FUNDS, doc)
            kinds = Counter(str(x[3]) for x in doc["funds"])
            return f"NAVs of {doc['asof']} for {len(doc['funds'])} growth plans, {size} bytes, kinds {dict(sorted(kinds.items()))}"
        except Exception as e:  # noqa: BLE001 - the second address is asked, then the old file stays
            err = f"{type(e).__name__}: {str(e)[:200]}"
    raise OwnPricesError(err)


def hand_over(src: Path, out_dir: Path) -> int:
    """LA06-10: "Re-run failed jobs" on a run of some days ago brings its old files back: one that is older than the file on main (its day, then
    the time it was made) is not copied, or the highest closes of the days between are gone. -> 0, or 1 when a file cannot be read."""
    for name in (CLOSES, FUNDS):
        new, old = _load(src / name), _load(out_dir / name)
        if not isinstance(new, dict):
            print(f"::error::{name}: what the run handed over cannot be read")
            return 1
        age = [(str((d or {}).get("asof") or ""), str((d or {}).get("updated_at_ist") or "")) for d in (new, old)]
        if age[0] < age[1]:
            print(f"::warning::{name} of this run ({' '.join(age[0])}) is older than the one on main ({' '.join(age[1])}): not copied")
            continue
        (out_dir / name).write_bytes((src / name).read_bytes())
    return 0


def main(argv=None, *, client=None, get=None, now=None) -> int:
    ap = argparse.ArgumentParser(description="Closes of every NSE share and NAVs of every growth fund, for the browser")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--symbols", required=True)
    r.add_argument("--out-dir", default=str(REPO / "website" / "data"))
    r.add_argument("--only", choices=["closes", "funds"])
    r.add_argument("--store", action="append", default=[], help="a checkout of market-data or market-data-all: its dividends go in too")
    h = sub.add_parser("hand-over")
    h.add_argument("--from", dest="src", required=True)
    h.add_argument("--out-dir", default=str(REPO / "website" / "data"))
    a = ap.parse_args(argv)
    if a.cmd == "hand-over":
        return hand_over(Path(a.src), Path(a.out_dir))
    now, out, rc = now or dt.datetime.now(IST), Path(a.out_dir), 0
    jobs = {"closes": lambda: run_closes(out, read_symbols(a.symbols), client or NseMcpClient(), now, cal.load_holidays(), stores=a.store),
            "funds": lambda: run_funds(out, get or mf_nav._default_get, now)}
    for name, job in jobs.items():
        if a.only and a.only != name:
            continue
        try:
            print(f"OWN_PRICES {name} OK: {job()}")
        except Exception as e:  # noqa: BLE001 - one file's fault never stops the other
            rc = 3
            print(f"OWN_PRICES {name} FAILED, the old file stays: {type(e).__name__}: {str(e)[:700]}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
