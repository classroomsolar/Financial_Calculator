"""Step 3 decision engine (PROJECT_MASTER section 7, decisions D18-D26).

prices      universe (Nifty 500) + the market-data price store -> per-stock closes, gates, regime
newsfeed    newspaper facts from branch news-facts -> newspapers, newspaper_views, outlook, sector views
redfeed     official red-flag sources + newspaper facts through engine/redflags -> levelled red flags
scorecard   expert stock calls priced from the next open (D18, D24)
ledger      append-only, hash-chained paper ledger of the MODEL portfolio (never Sir's holdings)
rules       buys, sells, trims, WATCH items with rule id + reason + evidence (D20-D24)
latest21    assembles latest.json schema 2.1 (website/data/contract_latest_2_1.json)
calendar    NSE sessions: next open, week end (holiday list from engine/config/nse_holidays.json)
synthetic   SYNTHETIC store / facts / feeds for --dry-run and tests (never market evidence)

Research labels only. No order is ever placed: every row keeps real_trading_authorized = false.
"""
