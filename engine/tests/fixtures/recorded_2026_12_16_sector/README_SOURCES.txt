Recorded replies (real, not edited) of NSE's MCP tool get_index_history (server "NSE Bhavcopy MCP" - the same tool
set as https://mcp.nseindia.in/bhavcopy/cm/mcp that engine/sources/nse_mcp.py calls), read through Claude's
nse-bhavcopy connector on 16 Dec 2026 between about 20:20 and 20:40 IST (after the 15:30 close; DH-3 build, gap G166).
Each file is the TOOL RESULT TEXT exactly as returned. The runner receives the same text inside a JSON-RPC envelope
{"jsonrpc":"2.0","id":N,"result":{"content":[{"type":"text","text":<this text>}]}} and NseMcpClient.call returns
json.loads of the text; engine/tests/test_nse_mcp.py adds only that envelope (sector_reply). The envelope of the
runner's own reply was recorded on 7 Dec 2026 (recorded_2026_12_07/mcp_index_history.txt, Nifty 50).
  get_index_history_Nifty_Auto_1m_2026-12-16.txt             {"indexName": "Nifty Auto", "months": 1, "endDate": "2026-12-16"}
  get_index_history_Nifty_Capital_Goods_1m_today.txt         {"indexName": "Nifty Capital Goods", "months": 1, "endDate": "today"}
                                                             (close-only rows: no open / high / low for this index)
  get_index_history_Nifty_Capital_Goods_no_data_2022-01-31.txt {"indexName": "Nifty Capital Goods", "months": 1, "endDate": "2022-01-31"}
                                                             (tool-level "No data" reply; this index's MCP history starts mid-2026)
Copy check done on writing: row count = trading_days, first / last close = summary, every pointsChange = the close
difference (0 mismatches). Index names: get_index_snapshot (date "today" = 2026-12-16, 153 names) and
cm_get_live_indices group "sectoral" (21 names) of the same session; the map engine/config/sector_index_map.json uses
the get_index_snapshot spelling. Never quote these levels as anything but fixtures.
