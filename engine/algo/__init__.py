"""W5 algo trading engine (manual execution): engine/algo/.

indicators.py  standard indicators (SMA, EMA, Wilder RSI/ATR, Bollinger 20/2, Donchian)
strategies.py  the strategy library (entry, stop, target, trailing, reversal, time exit)
data.py        store loader + point-in-time eligibility (Nifty 500, liquidity, S4 gaps, demerger windows)
signals.py     one day's signals (shared by the backtest and the daily run)
algo_backtest.py  per-strategy backtest -> engine/config/algo_stats.json
live.py        the evening/morning run's latest.json `algo` section and open-signal tracking
subledger.py   per-strategy paper sub-ledgers (RN-3: G068, G153 streak alarm), evening run only
No order is ever sent: every signal is an order ticket Jay places himself (AD8).
"""
