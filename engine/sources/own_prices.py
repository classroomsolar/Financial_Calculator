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
  stocks  {SYMBOL: {"f": first session, "p": [session, close, session, close, ...], "e": [[ex-date, factor | null], ...]}}
          p = the closes that are higher than every later close (so p's first pair at or after a buying day is the highest close
          since then) and, last, the newest close itself. Prices before a split / bonus are multiplied by its factor.
          e = splits and bonuses since the file began. factor null = a price jump nobody explains: the old closes are dropped
          and the site asks for a check by hand - never a false Sell.
fund_navs.json
  funds   [[scheme code, name, "D" | "R", kind | null, NAV, date], ...]; kind = equity | debt | liquid | commodity where AMFI's
          own category says so, else null (index funds, hybrids, funds of funds: the holder's file or Jay decides)

NSE's previous close is NOT adjusted on an ex-date (BOSCHLTD 23 Dec 2026: 54,735 -> open 2,815), so a split is asked for: a share
that opens 5% lower, or closes 12% away from its last close, is looked up in NSE's corporate actions.

FAIL CLOSED, per file: a source that does not answer, too few rows, or a file that fails its own check = the old file stays, exit 3.

CLI: python engine/sources/own_prices.py run --symbols FILE [--out-dir website/data] [--only closes|funds]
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

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from decision import calendar as cal  # noqa: E402
from sources import mf_nav  # noqa: E402
from sources.nse_mcp import BULK_MAX, DEFAULT_URL, NseMcpClient  # noqa: E402

REPO = ENGINE.parent
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
CLOSES, FUNDS = "nse_closes.json", "fund_navs.json"
CLOSES_SCHEMA, FUNDS_SCHEMA = "nse-closes-1", "fund-navs-1"
SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9&_.\-]{0,19}$")
MIN_SHARE = 0.80            # of the asked symbols must have a close (some never trade); fewer = a broken reply
MIN_SYMBOLS, MIN_FUNDS = 2000, 1500
ASK_OPEN, ASK_CLOSE = 0.95, 0.12        # when NSE's corporate actions are asked (see the module text)
JUMP_LOW, JUMP_HIGH = 0.65, 1.5         # a move past these without a split or bonus is nobody's normal day (NSE's widest band is 20%)
MAX_CA_CALLS = 400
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
    if bad:
        raise OwnPricesError(f"symbol list: {bad[:3]} not NSE-style")
    return syms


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


def _split_factor(client, symbol: str, after: str, upto: str):
    """Product of NSE's SPLIT / BONUS factors with after < ex-date <= upto. -> (factor | None, ex-date | None); (1.0, None) = none."""
    f, ex = 1.0, None
    for a in client.corporate_actions(symbol, after, upto):
        d, x = _iso(a.get("exDate")), _num(a.get("adjustmentFactor"))
        if d is None or not after < d <= upto:
            continue
        if a.get("actionType") not in ("SPLIT", "BONUS"):
            if a.get("actionType") != "DIVIDEND" and NO_FACTOR.search(str(a.get("purpose") or "")):
                return None, d                    # a demerger, rights issue ...: the price falls and nobody publishes a factor
            continue
        if x is None:
            return None, d
        f, ex = f * x, max(ex or d, d)
    return f, ex


def _push(p: list, i: int, c: float) -> list:
    """Suffix maxima: every close that is not higher than the new one goes; the new one stands last."""
    p = list(p)
    while p and p[-1] <= c:
        p = p[:-2]
    return p + [i, c]


def update_closes(old: dict | None, quotes: dict, client, *, now: dt.datetime, holidays=None, source: str = "") -> tuple[dict, dict]:
    """The next nse_closes.json. -> (doc, log). Pure but for client.corporate_actions."""
    today = now.astimezone(IST).date().isoformat()
    rows = {}
    for s, q in quotes.items():
        c, d = _num(q.get("close")), _iso(q.get("date"))
        if c is not None and d is not None and d <= today:
            rows[s] = {"c": c, "d": d, "pc": _num(q.get("prev_close")), "o": _num(q.get("open"))}
    if not rows:
        raise OwnPricesError("no usable close in the replies")
    asof = Counter(r["d"] for r in rows.values()).most_common(1)[0][0]
    if not cal.is_session(dt.date.fromisoformat(asof), holidays):
        raise OwnPricesError(f"most closes are of {asof}, which is no NSE session")
    old = old if isinstance(old, dict) and old.get("schema") == CLOSES_SCHEMA and not check_closes(old) else None
    dates, stocks = (list(old["dates"]), old["stocks"]) if old else ([], {})
    log = {"asof": asof, "ca_asked": 0, "events": [], "unexplained": [], "new": 0, "dropped": [], "older_than_file": 0}
    if dates and asof < dates[-1]:
        raise OwnPricesError(f"the replies are of {asof}, older than the file ({dates[-1]})")
    # only this run's session is added: a close of an earlier day (a share that did not trade) keeps its own date when it is known
    if not dates or asof > dates[-1]:
        dates.append(asof)
    at = {d: i for i, d in enumerate(dates)}
    n = len(dates) - 1
    out = {}
    for s in sorted(set(stocks) | set(rows)):
        o, r = stocks.get(s), rows.get(s)
        if r is None or r["d"] != asof:                          # no close of this session: the last known one stays, with its date
            if o and (dt.date.fromisoformat(asof) - dt.date.fromisoformat(dates[o["p"][-2]])).days <= KEEP_DAYS:
                out[s] = o
            elif o:
                log["dropped"].append(s)
            continue
        if o is None:
            log["new"] += 1
            out[s] = {"f": n, "p": [n, r["c"]]}
            continue
        last_i, last_c = o["p"][-2], o["p"][-1]
        if last_i == n:                                          # the same session again: a second run changes nothing
            out[s] = o
            continue
        # the move since the last close in the file; days without one (a run that failed, a share that did not trade) are one long move
        move = r["c"] / last_c
        opened = (r["o"] or r["c"]) / (r["pc"] or last_c)
        f, ex = 1.0, None
        if opened < ASK_OPEN or abs(move - 1) > ASK_CLOSE:
            log["ca_asked"] += 1
            if log["ca_asked"] > MAX_CA_CALLS:
                raise OwnPricesError(f"more than {MAX_CA_CALLS} shares moved like a split: the replies are not believed")
            try:
                f, ex = _split_factor(client, s, dates[last_i], asof)
            except Exception as e:  # noqa: BLE001 - not answered: a fall that could be a split needs a check by hand
                f, ex = (1.0, None) if JUMP_LOW <= move <= JUMP_HIGH and min(move, opened) >= 0.80 else (None, None)
                log.setdefault("ca_failed", []).append(f"{s}: {type(e).__name__}")
        if f is None or not JUMP_LOW <= move / f <= JUMP_HIGH:
            log["unexplained"].append(s)
            out[s] = {"f": n, "p": [n, r["c"]], "e": (o.get("e") or []) + [[ex or asof, None]]}
            continue
        p, e = list(o["p"]), list(o.get("e") or [])
        if f != 1.0:
            p = [round(v * f, 2) if k % 2 else v for k, v in enumerate(p)]
            e.append([ex, round(f, 6)])
            log["events"].append(f"{s} {ex} x{f:g}")
        out[s] = {"f": o["f"], "p": _push(p, n, r["c"])} | ({"e": e} if e else {})
    for s, r in rows.items():
        if r["d"] != asof and s not in out and r["d"] in at:
            out[s] = {"f": at[r["d"]], "p": [at[r["d"]], r["c"]]}
        elif r["d"] != asof and s not in out:
            log["older_than_file"] += 1
    doc = {"schema": CLOSES_SCHEMA, "asof": asof, "since": dates[0],
           "updated_at_ist": now.astimezone(IST).isoformat(timespec="seconds"), "source": source or f"NSE official MCP endpoint {DEFAULT_URL}",
           "note": "Every share of NSE's equity list; nobody's holdings. Official closes, splits and bonuses applied, dividends not.",
           "dates": dates, "stocks": out}
    return doc, log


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
    out = []
    for s, r in stocks.items():
        ok = bool(SYMBOL_RE.match(s)) and isinstance(r, dict) and set(r) <= {"f", "p", "e"} and isinstance(r.get("p"), list)
        p = r["p"] if ok else []
        idx, val = p[::2], p[1::2]
        ok = ok and len(p) >= 2 and len(p) % 2 == 0 and all(isinstance(i, int) and not isinstance(i, bool) and 0 <= i < len(dates) for i in idx)
        ok = ok and all(_num(v) is not None for v in val) and idx == sorted(set(idx)) and all(a > b for a, b in zip(val, val[1:]))
        ok = ok and isinstance(r.get("f"), int) and 0 <= r["f"] <= idx[0]
        ok = ok and all(isinstance(e, list) and len(e) == 2 and _iso(e[0]) == e[0] and (e[1] is None or _num(e[1]) is not None)
                        for e in r.get("e", []))
        if not ok:
            out.append(f"{s}: bad row {json.dumps(r)[:80]}")
    return out


# ---------------------------------------------------------------- funds
def fund_kind(category: str | None, name: str) -> str | None:
    """AMFI's own category line -> the holdings file's mf_kind, only where it is certain."""
    c, n = (category or "").lower(), name.lower()
    metal = re.search(r"\b(gold|silver)\b", n) is not None
    if "equity scheme" in c or "elss" in c:
        return "equity"
    if "liquid fund" in c or "overnight fund" in c:
        return "liquid"
    if "debt scheme" in c or "income" in c or "gilt" in c or "money market" in c:
        return "debt"
    if "gold etf" in c or (metal and ("other scheme" in c or "etf" in c or "fof" in c)):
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


def run_closes(out_dir: Path, symbols: list[str], client, now: dt.datetime, holidays=None, min_symbols: int = MIN_SYMBOLS) -> str:
    if len(symbols) < min_symbols:
        raise OwnPricesError(f"symbol list has {len(symbols)} rows, fewer than {min_symbols}")
    quotes, errors = fetch_quotes(symbols, client)
    if len(quotes) < MIN_SHARE * len(symbols):
        raise OwnPricesError(f"closes for {len(quotes)} of {len(symbols)} symbols; {errors[:2]}")
    path = out_dir / CLOSES
    doc, log = update_closes(_load(path), quotes, client, now=now, holidays=holidays)
    bad = check_closes(doc)
    if bad:
        raise OwnPricesError(f"{len(bad)} bad row(s): {bad[:2]}")
    size = _write(path, doc)
    return (f"closes of {doc['asof']} for {len(doc['stocks'])} shares (asked {len(symbols)}, answered {len(quotes)}), highest close since "
            f"{doc['since']}, {size} bytes | splits and bonuses {log['events'] or 'none'} | unexplained jumps {log['unexplained'] or 'none'} | "
            f"new {log['new']} dropped {len(log['dropped'])} | corporate actions asked {log['ca_asked']}, failed {log.get('ca_failed', [])[:3]}")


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


def main(argv=None, *, client=None, get=None, now=None) -> int:
    ap = argparse.ArgumentParser(description="Closes of every NSE share and NAVs of every growth fund, for the browser")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--symbols", required=True)
    r.add_argument("--out-dir", default=str(REPO / "website" / "data"))
    r.add_argument("--only", choices=["closes", "funds"])
    a = ap.parse_args(argv)
    now, out, rc = now or dt.datetime.now(IST), Path(a.out_dir), 0
    jobs = {"closes": lambda: run_closes(out, read_symbols(a.symbols), client or NseMcpClient(), now, cal.load_holidays()),
            "funds": lambda: run_funds(out, get or mf_nav._default_get, now)}
    for name, job in jobs.items():
        if a.only and a.only != name:
            continue
        try:
            print(f"OWN_PRICES {name} OK: {job()}")
        except Exception as e:  # noqa: BLE001 - one file's fault never stops the other
            rc = 3
            print(f"OWN_PRICES {name} FAILED, the old file stays: {type(e).__name__}: {str(e)[:300]}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
