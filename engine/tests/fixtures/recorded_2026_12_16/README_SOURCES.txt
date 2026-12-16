Recorded replies (real, not edited) of NSE's official cash-market MCP tool cm_get_equity_stocks
(server "NSE Capital Market Live Data", the same tool set as https://mcp.nseindia.in/cmmkt/mcp), read through
Claude's NSE cm-market connector on 16 Dec 2026 at 18:52 IST (after the 15:30 close, so the prices are the day's
last prices; latestTimestamp 2026-12-16 16:00:27). Each file is the tool result's text content exactly as returned
(the runner's NseMcpClient.call returns json.loads of the same text).
  cm_get_equity_stocks_RELI_limit2.txt      arguments {"limit": 2, "symbolFilter": "RELI"} (returned == limit: page full)
  cm_get_equity_stocks_RELIANCE_limit5.txt  arguments {"limit": 5, "symbolFilter": "RELIANCE"} (returned < limit)
Same session: cm_get_allstocks_status segmentCounts.EQUITY 3175, crawlIntervalMinutes 1.
The runner's own reply is recorded by probe_sources.yml (probe_nse_mcp.py, CM_EQUITY_STOCKS lines) after merge.
Used by engine/tests/test_live_quotes.py. Never quote these prices as anything but fixtures.
