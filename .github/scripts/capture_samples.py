"""One-off: record real response samples from the cron-safe sources (run on GitHub Actions).

Saves small, public-data samples into ./samples_out so the engine's offline test fixtures
match the real formats. Honest User-Agent; official endpoints only.
"""
import json
import os
import urllib.request

UA = "Financial_Calculator-research/1.0 (private personal research; GitHub Actions)"
MCP = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
OUT = "samples_out"
os.makedirs(OUT, exist_ok=True)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def mcp(payload, sid=None):
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "User-Agent": UA}
    if sid:
        h["Mcp-Session-Id"] = sid
    req = urllib.request.Request(MCP, data=json.dumps(payload).encode(), headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace"), dict(r.headers)


def save(name, text):
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        f.write(text)


def main():
    log = []
    try:
        nav = get("https://portal.amfiindia.com/spages/NAVAll.txt")
        lines = nav.splitlines()
        keep = lines[:40] + ["...SNIP..."] + [ln for ln in lines if "Nifty 50" in ln or "NIFTY 50" in ln][:15]
        save("amfi_navall_head.txt", "\n".join(keep))
        log.append(f"amfi ok {len(lines)} lines")
    except Exception as e:
        log.append(f"amfi FAILED {e}")
    for name, url in [("mfapi_search.json", "https://api.mfapi.in/mf/search?q=nifty%2050%20index"),
                      ("mfapi_latest_120716.json", "https://api.mfapi.in/mf/120716/latest"),
                      ("mfapi_history_120716.json", "https://api.mfapi.in/mf/120716")]:
        try:
            t = get(url)
            if name.startswith("mfapi_history"):
                d = json.loads(t)
                d["data"] = d.get("data", [])[:5]
                t = json.dumps(d)
            save(name, t)
            log.append(f"{name} ok")
        except Exception as e:
            log.append(f"{name} FAILED {e}")
    try:
        body, hdr = mcp({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "financial-calculator-capture", "version": "1.0"}}})
        save("mcp_initialize.txt", "HEADERS " + json.dumps(hdr) + "\nBODY " + body)
        sid = hdr.get("Mcp-Session-Id") or hdr.get("mcp-session-id")
        calls = [
            ("mcp_tools_list.txt", {"method": "tools/list", "params": {}}),
            ("mcp_bulk_quote.txt", {"method": "tools/call", "params": {"name": "get_bulk_quote", "arguments": {"symbols": ["RELIANCE", "TCS", "NOSUCHSYMBOL"]}}}),
            ("mcp_stock_history.txt", {"method": "tools/call", "params": {"name": "get_stock_history", "arguments": {"symbol": "TCS", "months": 3, "endDate": "today"}}}),
            ("mcp_index_history.txt", {"method": "tools/call", "params": {"name": "get_index_history", "arguments": {"indexName": "Nifty 50", "months": 3, "endDate": "today"}}}),
            ("mcp_index_snapshot.txt", {"method": "tools/call", "params": {"name": "get_index_snapshot", "arguments": {"date": "today", "filter": "nifty 50"}}}),
            ("mcp_corporate_actions.txt", {"method": "tools/call", "params": {"name": "get_corporate_actions", "arguments": {"symbol": "INFY", "fromDate": "2018-01-01", "toDate": "2026-12-07"}}}),
            ("mcp_bad_symbol_history.txt", {"method": "tools/call", "params": {"name": "get_stock_history", "arguments": {"symbol": "NOSUCHSYMBOL", "months": 3, "endDate": "today"}}}),
        ]
        for i, (fname, p) in enumerate(calls, start=2):
            try:
                b, _ = mcp({"jsonrpc": "2.0", "id": i, **p}, sid)
                save(fname, b)
                log.append(f"{fname} ok {len(b)} bytes")
            except Exception as e:
                log.append(f"{fname} FAILED {e}")
    except Exception as e:
        log.append(f"mcp FAILED {e}")
    save("capture_log.txt", "\n".join(log))
    print("\n".join(log))


if __name__ == "__main__":
    main()
