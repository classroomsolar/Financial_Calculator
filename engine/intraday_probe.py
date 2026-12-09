"""W3.6 intraday probe: does a free, allowed source give live NSE prices to GitHub Actions?

Source probed: NSE's official cash-market live MCP endpoint https://mcp.nseindia.in/cmmkt/mcp (the
same JSON-RPC 2.0 protocol as the bhavcopy endpoint engine/sources/nse_mcp.py uses; no key, no login,
honest User-Agent from sources/net.py). Tools used: cm_get_data_status, cm_get_index_quote,
cm_get_stock_quote. No other source, no live www.nseindia.com/api call, no impersonation.

What "yes" means (all must hold, measured on the runner's own clock):
  * the run is inside NSE market hours (Mon-Fri 09:15-15:30 IST, not an NSE holiday);
  * every sample answered (index + stock quotes);
  * the NIFTY 50 nseTimestamp is at most MAX_DELAY_S behind the runner clock in every sample;
  * the NIFTY 50 value or a stock LTP changed between the first and the last sample.
Outside market hours the verdict is NOT_MARKET_HOURS (nothing proven either way).

Plain functions; the client is injectable so tests run offline with recorded replies.

CLI:  python engine/intraday_probe.py --samples 4 --interval 90 --out DIR
Exit: 0 = probe ran (any verdict), 3 = endpoint unreachable on every call.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from sources import net  # noqa: E402
from sources.nse_mcp import IST, McpError, NseMcpClient, SourceDataError  # noqa: E402

CM_URL = "https://mcp.nseindia.in/cmmkt/mcp"
SYMBOLS = ("RELIANCE", "HDFCBANK", "INFY")
INDEX = "NIFTY 50"
MAX_DELAY_S = 300            # 5 minutes: the server says index values refresh every minute
OPEN, CLOSE = dt.time(9, 15), dt.time(15, 30)
HOLIDAYS_FILE = ENGINE / "config" / "nse_holidays.json"


def load_holidays(path: Path = HOLIDAYS_FILE) -> set[str]:
    """Trading holidays (ISO dates) from the VERIFIED config, same reading as universe/backfill.py."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        return {h["date"] for y in doc.get("years", {}).values() for h in y}
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def market_open(now_utc: dt.datetime, holidays: set[str] | None = None) -> bool:
    t = now_utc.astimezone(IST)
    if t.weekday() >= 5 or t.date().isoformat() in (holidays or set()):
        return False
    return OPEN <= t.time() <= CLOSE


def parse_nse_ts(s: str | None) -> dt.datetime | None:
    """NSE timestamps seen: '09-Dec-2026 09:08:32' (index) and '2026-12-08 16:00:27' (stock), both IST."""
    if not s:
        return None
    for fmt in ("%d-%b-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%d-%b-%Y %H:%M"):
        try:
            return dt.datetime.strptime(s.strip(), fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    return None


def sample(client, now=lambda: dt.datetime.now(dt.timezone.utc)) -> dict:
    """One round of calls -> {runner_utc, index{...}, stocks{...}, status{...}, errors[]}."""
    out = {"runner_utc": now().isoformat(timespec="seconds"), "errors": []}
    try:
        out["data_status"] = client.call("cm_get_data_status", {})
    except (McpError, SourceDataError, net.HttpError) as e:
        out["errors"].append(f"cm_get_data_status: {str(e)[:200]}")
    try:
        q = client.call("cm_get_index_quote", {"indexName": INDEX})
        idx = q.get("index") or {}
        ts = parse_nse_ts(q.get("nseTimestamp"))
        out["index"] = {"name": idx.get("indexName"), "last": idx.get("last"), "nseTimestamp": q.get("nseTimestamp"),
                        "updatedAt": q.get("updatedAt"),
                        "delay_s": None if ts is None else round((dt.datetime.fromisoformat(out["runner_utc"]) - ts).total_seconds())}
    except (McpError, SourceDataError, net.HttpError) as e:
        out["errors"].append(f"cm_get_index_quote: {str(e)[:200]}")
    out["stocks"] = {}
    for s in SYMBOLS:
        try:
            q = client.call("cm_get_stock_quote", {"symbol": s})
            st = q.get("stock") or {}
            ts = parse_nse_ts(st.get("latestTimestamp"))
            out["stocks"][s] = {"ltp": st.get("lastTradedPrice"), "series": st.get("series"),
                                "latestTimestamp": st.get("latestTimestamp"), "updatedAt": q.get("updatedAt"),
                                "volume": st.get("volume"),
                                "delay_s": None if ts is None else round((dt.datetime.fromisoformat(out["runner_utc"]) - ts).total_seconds())}
        except (McpError, SourceDataError, net.HttpError) as e:
            out["errors"].append(f"cm_get_stock_quote {s}: {str(e)[:200]}")
    return out


def verdict(samples: list[dict], in_market: bool, max_delay_s: int = MAX_DELAY_S) -> dict:
    calls_ok = [s for s in samples if "index" in s and len(s.get("stocks", {})) == len(SYMBOLS)]
    if not samples or not any("index" in s or s.get("stocks") for s in samples):
        return {"verdict": "UNREACHABLE", "reason": "no call answered"}
    if not in_market:
        return {"verdict": "NOT_MARKET_HOURS",
                "reason": "the run was outside NSE market hours (Mon-Fri 09:15-15:30 IST); reachability only"}
    problems = []
    if len(calls_ok) != len(samples):
        problems.append(f"{len(samples) - len(calls_ok)} of {len(samples)} samples incomplete")
    delays = [s["index"]["delay_s"] for s in samples if s.get("index")]
    if any(d is None for d in delays):
        problems.append("an index sample had no parseable nseTimestamp")
    elif delays and max(delays) > max_delay_s:
        problems.append(f"index data up to {max(delays)} s behind the runner clock (limit {max_delay_s} s)")
    first, last = samples[0], samples[-1]
    moved = (first.get("index", {}).get("last") != last.get("index", {}).get("last")) or any(
        first.get("stocks", {}).get(s, {}).get("ltp") != last.get("stocks", {}).get(s, {}).get("ltp") for s in SYMBOLS)
    if len(samples) > 1 and not moved:
        problems.append("no value changed between the first and the last sample")
    stock_delays = [v["delay_s"] for s in samples for v in s.get("stocks", {}).values() if v.get("delay_s") is not None]
    return {"verdict": "NO" if problems else "YES", "problems": problems,
            "index_delay_s": {"min": min(delays) if delays and None not in delays else None,
                              "max": max(delays) if delays and None not in delays else None},
            "stock_delay_s": {"min": min(stock_delays) if stock_delays else None,
                              "max": max(stock_delays) if stock_delays else None},
            "values_moved": moved}


def run(client, samples: int, interval_s: float, *, now=lambda: dt.datetime.now(dt.timezone.utc),
        sleep=time.sleep, holidays: set[str] | None = None) -> dict:
    tools = None
    try:
        client.initialize()
        listed = client._rpc("tools/list", {})
        tools = sorted(t.get("name") for t in listed.get("tools", []) if isinstance(t, dict))
    except (McpError, SourceDataError, net.HttpError, AttributeError) as e:
        tools = f"tools/list failed: {str(e)[:200]}"
    rows = []
    for i in range(samples):
        if i:
            sleep(interval_s)
        rows.append(sample(client, now))
    start = dt.datetime.fromisoformat(rows[0]["runner_utc"])
    end = dt.datetime.fromisoformat(rows[-1]["runner_utc"])
    in_market = market_open(start, holidays) and market_open(end, holidays)
    return {"probe": "W3.6 intraday", "source": CM_URL, "user_agent": net.USER_AGENT,
            "server_info": getattr(client, "server_info", None), "tools_listed": tools,
            "market_hours_ist": "Mon-Fri 09:15-15:30", "in_market_hours": in_market,
            "samples": rows, **verdict(rows, in_market)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--samples", type=int, default=4)
    ap.add_argument("--interval", type=float, default=90.0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--url", default=CM_URL)
    a = ap.parse_args(argv)
    client = NseMcpClient(a.url, retries=2, backoff=3.0)
    rep = run(client, a.samples, a.interval, holidays=load_holidays())
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "intraday_probe.json").write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    print(f"VERDICT {rep['verdict']} in_market_hours={rep['in_market_hours']} problems={rep.get('problems')}")
    for s in rep["samples"]:
        print(f"  runner {s['runner_utc']} | NIFTY 50 {s.get('index', {}).get('last')} nseTimestamp "
              f"{s.get('index', {}).get('nseTimestamp')} delay {s.get('index', {}).get('delay_s')} s | "
              + " | ".join(f"{k} {v.get('ltp')} @ {v.get('latestTimestamp')} ({v.get('delay_s')} s)"
                           for k, v in s.get("stocks", {}).items())
              + (f" | errors {s['errors']}" if s["errors"] else ""))
    return 3 if rep["verdict"] == "UNREACHABLE" else 0


if __name__ == "__main__":
    sys.exit(main())
