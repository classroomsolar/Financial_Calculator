"""Probe NSE's official MCP server (https://www.nseindia.in/nse-mcp) from GitHub Actions.

Official, no-key, documented for programmatic AI clients. Honest User-Agent, no scraping.
Prints one line per step; never raises, so the report always gets written.
"""
import json
import urllib.request

URL = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
UA = "Financial_Calculator-research/1.0 (private personal research; GitHub Actions)"


def post(payload, session=None):
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
               "User-Agent": UA}
    if session:
        headers["Mcp-Session-Id"] = session
    req = urllib.request.Request(URL, data=json.dumps(payload).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=40) as r:
        body = r.read().decode("utf-8", "replace")
        sid = r.headers.get("Mcp-Session-Id") or session
        status = r.status
    # streamable HTTP may answer as SSE: take the last "data:" line
    if body.lstrip().startswith("event:") or "\ndata:" in body or body.startswith("data:"):
        data = [ln[5:].strip() for ln in body.splitlines() if ln.startswith("data:")]
        body = data[-1] if data else body
    return status, sid, body


def main():
    try:
        st, sid, body = post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "financial-calculator-probe", "version": "1.0"}}})
        print(f"NSE_MCP_INITIALIZE | HTTP {st} | session={'yes' if sid else 'no'} | {body[:100]}")
        try:
            post({"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
        except Exception as e:  # some servers answer 202 with no body
            print(f"NSE_MCP_INITIALIZED_NOTE | {type(e).__name__}: {e}")
        st, _, body = post({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
            "name": "get_bulk_quote", "arguments": {"symbols": ["RELIANCE", "TCS", "INFY"]}}}, sid)
        print(f"NSE_MCP_BULK_QUOTE | HTTP {st} | {body[:220]}")
        st, _, body = post({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
            "name": "get_index_snapshot", "arguments": {"date": "today", "filter": "nifty 50"}}}, sid)
        print(f"NSE_MCP_INDEX_SNAPSHOT | HTTP {st} | {body[:220]}")
        # MG-2 (G114): confirm the two market-context tools on THIS endpoint (tools/list), then record one
        # answer shape of each (display-only market context; public market data, 3 calls, nothing stored)
        st, _, body = post({"jsonrpc": "2.0", "id": 4, "method": "tools/list", "params": {}}, sid)
        try:
            tools = json.loads(body).get("result", {}).get("tools", [])
            names = [t.get("name") for t in tools]
            print(f"NSE_MCP_TOOLS_LIST | HTTP {st} | {len(names)} tools | {names}")
            for t in tools:
                if t.get("name") in ("get_market_mood", "get_index_valuation"):
                    print(f"NSE_MCP_TOOL_SCHEMA | {t['name']} | {json.dumps(t.get('inputSchema'), separators=(',', ':'))[:400]}")
        except Exception as e:
            print(f"NSE_MCP_TOOLS_LIST | HTTP {st} | unparsed {type(e).__name__} | {body[:300]}")
        for rid, name, args in ((5, "get_market_mood", {"date": "today"}),
                                (6, "get_index_valuation", {"indexName": "Nifty 50", "months": 0, "date": "today"})):
            try:
                st, _, body = post({"jsonrpc": "2.0", "id": rid, "method": "tools/call",
                                    "params": {"name": name, "arguments": args}}, sid)
                print(f"NSE_MCP_{name.upper()} | HTTP {st} | {body[:3500]}")
            except Exception as e:
                print(f"NSE_MCP_{name.upper()} | FAILED | {type(e).__name__}: {e}")
    except Exception as e:
        print(f"NSE_MCP | FAILED | {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
