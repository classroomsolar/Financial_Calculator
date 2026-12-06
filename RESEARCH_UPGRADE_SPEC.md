Run deep online research to produce `RESEARCH_UPGRADE_SPEC.md` for upgrading `Financial_Calculator` so its recommendations work reliably most of the time in India:
1. Verify reliable $0 Python libraries/APIs for NSE/BSE stocks and Indian Mutual Funds (`bfinance`, `financeindia`, `yfinance`, `MFapi.in`, Screener CSV, BS/FE RSS) and identify what fails on GitHub Actions IPs.
2. Review published Indian equity factor evidence (NSE Quality, Momentum, Low Volatility, Value) to validate our target 50% Quality & Valuation + 40% Volatility-Adjusted Momentum + 10% News/Event Gate + 200-EMA Market Regime Filter against our old 50/25/25 starter formula.
3. Design a practical 3-to-5-year NSE historical backtest (`engine/backtest.py`) measuring win rate, CAGR, and max drawdown after India costs/taxes.
4. Confirm current FY 2026-27 India tax rules for FD, Arbitrage Funds, Liquid Funds, PPF, NPS, and Equity/MF STCG & LTCG plus objective Turnaround-vs-Exit rules for >15% underwater holdings.
