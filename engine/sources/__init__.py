"""Cron-safe data sources (tested from GitHub Actions on 7 Dec 2026).

nse_mcp - NSE official MCP endpoint: quotes, index snapshot/history, stock history,
          corporate actions.
mf_nav  - AMFI NAVAll.txt (primary) with MFapi.in fallback.

Every fetcher takes an injectable transport so tests never touch the network.
"""
