"""Live quotes for the publish-time live-price guard (batch B3, step L.2).

Source: NSE's official cash-market live MCP endpoint https://mcp.nseindia.in/cmmkt/mcp, tool cm_get_stock_quote
(the same JSON-RPC client as the bhavcopy endpoint, engine/sources/nse_mcp.py; no key, honest User-Agent, no proxy).
Reachability from the GitHub runner in market hours is proven by the W3.6 intraday probe (run 48222758178, verdict
YES, 10-139 s behind). No other source is ever asked; www.nseindia.com/api is never called.

fetch(symbols, cfg) -> {symbol: {ltp, prev_close_quote, quote_ts, upper_band, series, error}}. It never raises: a
failed call is an "error" entry, and the guard then says "price not checked" for that row.

SW-2 (B4-2, G074; PLAN-V057): fetch_bulk(symbols, cfg) takes the live prices of the whole universe from the same
endpoint's bulk tool cm_get_equity_stocks(limit, symbolFilter): a symbol-PREFIX filter, at most 500 rows a call (tool
description; reply recorded 16 Dec 2026, engine/tests/fixtures/recorded_2026_12_16). Paging: one call per first
letter of the asked symbols; a full page whose asked symbols are not all in it is split into longer prefixes (only the
prefixes of the missing asked symbols), breadth first. Caps from live_guard.json: bulk_max_calls calls, bulk_budget_s
seconds in all, timeout_s per call; whatever is left is 'price not checked'. A row outside its prefix is never used.
live_prices(doc, cfg, checked_ist) builds latest.json live_prices (morning run, market hours only) with
cm_get_stock_quote as the fallback for the list's BUY rows and the model's SELL / TRIM rows (max_symbols). It never
raises and never blocks the list.
"""
from __future__ import annotations

import math
import re
import sys
import time
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from sources import net  # noqa: E402
from sources.nse_mcp import McpError, NseMcpClient, SourceDataError  # noqa: E402

CM_URL = "https://mcp.nseindia.in/cmmkt/mcp"
CFG_FILE = ENGINE / "config" / "live_guard.json"
TOOL = "cm_get_stock_quote"
BULK_TOOL = "cm_get_equity_stocks"
BUDGET_S = 120.0          # the whole guard; after this the rest of the rows say "price not checked"
BULK_PAGE_LIMIT = 500     # the tool's own maximum rows per call
NOT_CHECKED_EXAMPLES = 20


def load_cfg(path=CFG_FILE) -> dict:
    """engine/config/live_guard.json; {} when missing or unreadable (the guard then says "guard settings missing"
    for every row and blocks nothing)."""
    import json
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def _num(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


def why(e: BaseException) -> str:
    """The kind of the error and what the server said, short, for the public list: no address in it (D261; before only the kind, so
    the cause of 31 Dec 2026 is not known)."""
    text = re.sub(r"https?://\S+|(?:/[\w.-]+){2,}", "", str(e))
    return f"{type(e).__name__} {' '.join(text.split())[:70]}".strip(" :")


def parse_quote(reply: dict, band_fields: list[str] | None = None) -> dict:
    """One cm_get_stock_quote reply -> the guard's raw record (only the fields the guard uses)."""
    st = (reply or {}).get("stock") or {}
    band = None
    for f in band_fields or []:
        if _num(st.get(f)) is not None:
            band = _num(st.get(f))
            break
    return {"ltp": _num(st.get("lastTradedPrice")), "prev_close_quote": _num(st.get("preClosePrice")),
            "quote_ts": st.get("latestTimestamp"), "upper_band": band, "series": st.get("series"), "error": None}


def fetch(symbols: list[str], cfg: dict, *, client=None, clock=time.monotonic) -> dict:
    out: dict[str, dict] = {}
    try:
        timeout = float(cfg.get("timeout_s") or 20)
        if client is None:
            client = NseMcpClient((cfg.get("source") or {}).get("url") or CM_URL, retries=1, backoff=2.0,
                                  timeout=timeout)
        client.initialize()
    except (McpError, SourceDataError, net.HttpError, OSError, ValueError) as e:
        return {s: {"error": f"cm-market MCP not reachable: {why(e)}"} for s in symbols}
    start = clock()
    for s in symbols:
        if clock() - start > BUDGET_S:
            out[s] = {"error": "time budget used up"}
            continue
        try:
            out[s] = parse_quote(client.call(TOOL, {"symbol": s}), cfg.get("upper_band_fields") or [])
        except (McpError, SourceDataError, net.HttpError, OSError, ValueError, TypeError, AttributeError) as e:
            out[s] = {"error": f"{TOOL} failed: {why(e)}"}
    return out


# ---------------------------------------------------------------- SW-2 (G074): the bulk snapshot
def _row_record(st: dict, tool: str) -> dict:
    return {"ltp": _num(st.get("lastTradedPrice")), "prev_close_quote": _num(st.get("preClosePrice")),
            "quote_ts": st.get("latestTimestamp"), "upper_band": None, "series": st.get("series"), "error": None,
            "tool": tool}


def parse_bulk(reply: dict, prefix: str = "", limit: int | None = None) -> dict:
    """One cm_get_equity_stocks reply -> {"rows": {symbol: record}, "returned", "full", "bad", "updated_at"}.
    full = the page holds `limit` rows (more may exist). bad = symbols outside the asked prefix or seen twice (never
    used). The record has the same keys as parse_quote plus tool."""
    rows, bad, seen = {}, [], set()
    stocks = (reply or {}).get("stocks") or []
    for st in stocks:
        sym = (st or {}).get("symbol") if isinstance(st, dict) else None
        if not isinstance(sym, str) or not sym.startswith(prefix or ""):
            bad.append(str(sym))
            continue
        if sym in seen:
            rows.pop(sym, None)
            bad.append(sym)
            continue
        seen.add(sym)
        rows[sym] = _row_record(st, BULK_TOOL)
    n = len(stocks)
    return {"rows": rows, "returned": n, "full": bool(limit) and n >= int(limit), "bad": bad,
            "updated_at": (reply or {}).get("updatedAt")}


def fetch_bulk(symbols: list[str], cfg: dict, *, client=None, clock=time.monotonic) -> dict:
    """-> {"quotes": {symbol: record}, "missing": {symbol: why}, "calls", "error"}. Never raises."""
    want = list(dict.fromkeys(s for s in symbols if isinstance(s, str) and s))
    out = {"quotes": {}, "missing": {}, "calls": 0, "error": None}
    try:
        timeout = float(cfg.get("timeout_s") or 20)
        limit = int(cfg.get("bulk_page_limit") or BULK_PAGE_LIMIT)
        max_calls = int(cfg.get("bulk_max_calls") or 60)
        budget = float(cfg.get("bulk_budget_s") or 90)
        tool = cfg.get("bulk_tool") or BULK_TOOL
        if client is None:
            client = NseMcpClient((cfg.get("source") or {}).get("url") or CM_URL, retries=1, backoff=2.0,
                                  timeout=timeout)
        client.initialize()
    except (McpError, SourceDataError, net.HttpError, OSError, ValueError, TypeError) as e:
        out["error"] = f"cm-market MCP not reachable: {why(e)}"
        out["missing"] = {s: out["error"] for s in want}
        return out
    left = set(want)
    queue = list(dict.fromkeys(s[0] for s in want))
    done = set()
    start = clock()
    while queue and left:
        p = queue.pop(0)
        if p in done:
            continue
        done.add(p)
        mine = [s for s in left if s.startswith(p)]
        if not mine:
            continue
        if out["calls"] >= max_calls:
            for s in mine:
                out["missing"][s] = f"call cap used up (bulk_max_calls {max_calls})"
                left.discard(s)
            continue
        if clock() - start > budget:
            for s in mine:
                out["missing"][s] = f"time budget used up (bulk_budget_s {budget:g})"
                left.discard(s)
            continue
        out["calls"] += 1
        try:
            page = parse_bulk(client.call(tool, {"limit": limit, "symbolFilter": p}), prefix=p, limit=limit)
        except (McpError, SourceDataError, net.HttpError, OSError, ValueError, TypeError, AttributeError) as e:
            for s in mine:
                out["missing"][s] = f"{tool} failed: {why(e)}"
                left.discard(s)
            continue
        for s in mine:
            if s in page["rows"]:
                out["quotes"][s] = page["rows"][s]
                left.discard(s)
        rest = [s for s in mine if s in left]
        if not rest:
            continue
        if page["full"]:
            longer = [s[:len(p) + 1] for s in rest if len(s) > len(p)]
            queue += [x for x in dict.fromkeys(longer) if x not in done]
            for s in rest:
                if len(s) <= len(p):
                    out["missing"][s] = "page full and the prefix cannot be split"
                    left.discard(s)
        else:
            for s in rest:
                out["missing"][s] = "not in the reply (not an NSE equity-segment symbol today)"
                left.discard(s)
    for s in left:
        out["missing"].setdefault(s, "not asked")
    return out


def _uniq(xs):
    return list(dict.fromkeys(x for x in xs if isinstance(x, str) and x))


def live_prices(doc: dict, cfg: dict, checked_ist: str, *, fetch_bulk=None, fetch=None,
                dry_run: bool = False, ticks: dict | None = None, earlier: dict | None = None) -> tuple[dict, dict]:
    """-> (latest.json live_prices block, raw quotes {symbol: record} for the BUY guard). Never raises.
    ticks (G245, D129 (3)): {symbol: nse_tick} from the evening price store (prices.universe_ticks, the DH-2b rule);
    a priced symbol with a tick carries it as nse_tick so the browser rounds its SELL / TRIM limit on it.
    earlier (last audit 1, LA02-1): the latest.json that was live before; a price of its check of the same morning stands for a symbol that
    has no newer one, with checked_ist = the time of that check."""
    from decision import todays_list as tl
    cfg = cfg if isinstance(cfg, dict) else {}
    lp = cfg.get("limit_price") or {}
    block = {"status": "NOT_APPLICABLE", "reason": None,
             "source": f"NSE cm-market MCP {CM_URL} ({cfg.get('bulk_tool') or BULK_TOOL}, paged by symbol prefix; "
                       f"fallback {TOOL})",
             "checked_ist": checked_ist, "signal_close": None, "asked": 0, "calls": 0, "not_checked_count": 0,
             "not_checked_examples": {},
             "config": {"basis": cfg.get("basis") if cfg.get("basis") == "judgement" else "judgement",
                        "as_of": cfg.get("as_of"), "review_by": cfg.get("review_by"),
                        "max_quote_age_s": _num(cfg.get("max_quote_age_s"))},
             "sell_limit": {"basis": "judgement", "sell_live_factor": _num(lp.get("sell_live_factor")),
                            "rule": str(lp.get("sell_rule") or "limit not set - check the live price")},
             "prices": {},
             "note": "Live prices at the time of the check (checked_ist), for Jay's SELL / TRIM tickets in the browser. "
                     "Prices move: check the live price in your broker app before ordering."}
    raw: dict = {}
    try:
        t = doc.get("todays_list") if isinstance(doc, dict) else None
        if dry_run:
            block["reason"] = "dry run (SYNTHETIC data): no live price is asked for"
            return block, {}
        if not isinstance(t, dict) or t.get("built_by_mode") not in (None, "morning") \
                or not tl.prices_checkable(t, checked_ist):
            why = t.get("valid_reason") if isinstance(t, dict) else "no list"
            block["reason"] = f"published outside market hours ({why}): no live price"
            return block, {}
        block["signal_close"] = t.get("signal_close")
        syms = _uniq(w.get("symbol") for w in doc.get("watchlist") or [] if isinstance(w, dict))
        block["asked"] = len(syms)
        if not syms:
            block.update(status="NOT_CHECKED", reason="no universe symbol to price")
            return block, {}
        try:
            bulk = fetch_bulk(syms, cfg) if fetch_bulk is not None else {"quotes": {}, "missing": {}, "calls": 0,
                                                                         "error": "no bulk source in this run"}
        except Exception as e:                       # noqa: BLE001
            bulk = {"quotes": {}, "missing": {}, "calls": 0, "error": f"bulk call error ({type(e).__name__})"}
        raw = {s: r for s, r in (bulk.get("quotes") or {}).items() if isinstance(r, dict)}
        block["calls"] = int(bulk.get("calls") or 0)

        def usable(r):
            return isinstance(r, dict) and not r.get("error") and (_num(r.get("ltp")) or 0) > 0 and \
                tl.quote_fresh(r.get("quote_ts"), cfg, checked_ist)[0]
        prio = _uniq([r.get("symbol") for r in t.get("buy") or [] if isinstance(r, dict)]
                     + [a.get("symbol") for a in doc.get("actions") or []
                        if isinstance(a, dict) and a.get("action") in ("SELL", "TRIM")])
        # audit #2 C12: a SELL / TRIM of a stock outside the watch list is published and counted too, not asked and thrown away
        syms = _uniq(syms + prio)
        block["asked"] = len(syms)
        need = [s for s in prio if not usable(raw.get(s))]
        cap = int(_num(cfg.get("max_symbols")) or 0)
        need = need[:cap] if cap else need
        used_fallback = False
        if need and fetch is not None:
            try:
                got = fetch(need, cfg) or {}
            except Exception:                        # noqa: BLE001
                got = {}
            block["calls"] += len(need)
            for s, r in got.items():
                if isinstance(r, dict) and not r.get("error") and s in need:
                    raw[s] = dict(r, tool=TOOL)
                    used_fallback = True
        miss = dict(bulk.get("missing") or {})
        nc, n_kept = {}, 0
        old = ((earlier or {}).get("live_prices") or {}) if tl.same_morning(earlier, t) else {}
        for s in syms:
            was = (old.get("prices") or {}).get(s)
            if not usable(raw.get(s)) and isinstance(was, dict):
                block["prices"][s] = {**was, "checked_ist": was.get("checked_ist") or old.get("checked_ist")}
                n_kept += 1
                continue
            r = raw.get(s)
            ltp = _num((r or {}).get("ltp"))
            if not isinstance(r, dict) or r.get("error") or ltp is None or ltp <= 0:
                nc[s] = str((r or {}).get("error") or miss.get(s) or "no live price in the reply")[:120]
                continue
            ok, why = tl.quote_fresh(r.get("quote_ts"), cfg, checked_ist)
            if not ok:
                nc[s] = why
                continue
            prev = _num(r.get("prev_close_quote"))
            block["prices"][s] = {"ltp": ltp, "prev_close": prev if prev is not None and prev > 0 else None,
                                  "quote_ts": r.get("quote_ts"), "series": r.get("series"),
                                  "tool": r.get("tool") or TOOL}
            nt = (ticks or {}).get(s) if isinstance(ticks, dict) else None
            if isinstance(nt, dict):
                block["prices"][s]["nse_tick"] = dict(nt)
        block["not_checked_count"] = len(nc)
        block["not_checked_examples"] = dict(list(sorted(nc.items()))[:NOT_CHECKED_EXAMPLES])
        fb = (f" (fallback {TOOL} for the BUY / SELL / TRIM rows: {bulk.get('error') or 'bulk snapshot incomplete'})"
              if used_fallback else "")
        if not block["prices"]:
            block.update(status="NOT_CHECKED", reason="no live price could be used: check the live price yourself"
                                                      + (f" ({bulk.get('error')})" if bulk.get("error") else ""))
        elif not nc:
            block.update(status="CHECKED", reason="every universe symbol has a live price" + fb)
        else:
            block.update(status="PARTIAL", reason=f"{len(nc)} of {len(syms)} symbols without a usable live price: "
                                                  "their tickets say price not checked" + fb)
        if n_kept:
            block["reason"] += f"; {n_kept} price(s) of an earlier check this morning kept, no newer one came"
        return block, raw
    except Exception as e:                           # noqa: BLE001 - never stop or block the list
        block.update(status="NOT_CHECKED", prices={}, asked=0, not_checked_count=0, not_checked_examples={},
                     reason=f"live prices error ({type(e).__name__}): check the live price yourself")
        return block, {}
