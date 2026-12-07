"""Step 2A data layer: Nifty 500 universe, industry map, 5-year NSE price store, liquidity screen.

constituents - read, validate and fingerprint official niftyindices constituent CSVs
classify     - industry map (macro sector -> sector -> industry -> basic industry) + financial type
store        - the price store on branch `market-data` (raw and split/bonus-adjusted gzip CSVs)
backfill     - fills / updates the store from the NSE official MCP endpoint (resumable)
liquidity    - 6-month average daily traded value; drops the bottom 10% (decision D12)

Nothing here invents a number: a value we cannot source stays empty with a reason.
"""
