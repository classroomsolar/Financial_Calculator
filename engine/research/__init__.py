"""Research tools for batches 6-7 (research round 4, 10 Dec 2026; RESEARCH_UPGRADE_SPEC.md section 13).

evidence      the evidence bar of PROJECT_MASTER section 7.2 / decision R1: t-statistic, probabilistic and
              deflated Sharpe ratio, minimum track record length, random-entry placebo percentile, seeded
              moving-block bootstrap (the 90% range of the yearly excess), per-year table, evaluate() -> label
nse_momentum  NSE's Normalised Momentum Score (Methodology Document for Equity Indices), its 15/45 rank
              buffer and weight cap, nearness to the 52-week high, an approximate circuit-hit share
filings_headline_probe / filings_headline_compare
              Batch R.3 probe (10 Dec 2026): Google News filing headlines + NSE filings RSS re-try from the
              GitHub runner, and their offline coverage against the filings-facts files (RESEARCH_UPGRADE_SPEC 14)

Standard library only. Research labels only: nothing here is wired into the live rules (R1-R12 are Sir's).
Costs and tax stay in costs_tax.py + config/costs_tax.json.
"""
