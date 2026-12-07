# RESEARCH_UPGRADE_SPEC.md - research findings and accepted decisions

Status: research completed 6 Dec 2026; Sir accepted the recommendations the same day.
Each claim is tagged [Verified] (primary source), [Secondary] or [Assumption]. Open items
Sir chose to leave are listed at the end and do not block work.

## 0. Original brief (Sir)

1. Verify reliable $0 Python libraries/APIs for NSE/BSE stocks and Indian mutual funds
   (`bfinance`, `financeindia`, `yfinance`, `MFapi.in`, Screener CSV, BS/FE RSS) and find what
   fails on GitHub Actions IPs.
2. Review Indian factor evidence (NSE Quality, Momentum, Low Volatility, Value) to check the
   target 50% Quality & Valuation + 40% volatility-adjusted Momentum + 10% News/Event + 200-EMA
   regime filter against the old 50/25/25 starter formula.
3. Design a 3-to-5-year NSE backtest (`engine/backtest.py`) measuring win rate, CAGR and max
   drawdown after India costs and taxes.
4. Confirm FY 2026-27 tax rules for FD, arbitrage funds, liquid funds, PPF, NPS, equity/MF
   STCG and LTCG, plus objective Turnaround-vs-Exit rules for holdings more than 15% underwater.

## 1. Bottom line

* Data: build the daily job on NSE's public archive files (`nsearchives.nseindia.com`) and
  AMFI/MFapi.in. Do not call the live `www.nseindia.com/api/` or Yahoo Finance from GitHub
  Actions. They return 403/429 to cloud IPs and NSE's robots.txt disallows `/api/`.
* Strategy: index funds via SIP are the core. The stock model is a capped satellite (at most
  10-20% of equity). It gets real money only after it beats the Nifty 50 TRI after costs and
  taxes in an honest backtest.
* Model: 50% Quality / 50% volatility-adjusted Momentum. News becomes a veto with 0% weight.
  BUY/HOLD/AVOID come from rank, not fixed score cut-offs. The regime filter means
  "no new buys", never "sell everything".
* Tax: the Income-tax Act, 2025 replaced the 1961 Act from 1 April 2026. Section numbers changed
  but equity rates did not: STCG 20%, LTCG 12.5% above Rs 1.25 lakh, 4% cess.

## 2. Data sources

### 2.0 TESTED FROM GITHUB ACTIONS, 7 Dec 2026 (overrides the table below where they differ)

`.github/workflows/probe_sources.yml` ran on GitHub's servers with an honest User-Agent, no
browser impersonation and no live NSE API. Results:

| Source | Result | Use |
|---|---|---|
| NSE official MCP `https://mcp.nseindia.in/bhavcopy/cm/mcp` (get_bulk_quote, get_index_snapshot) | **WORKS** (HTTP 200, real 4 Dec 2026 closes) | **PRIMARY for prices, indices and corporate actions in the daily job** |
| AMFI `NAVAll.txt` (portal. and www.) | **WORKS** (HTTP 200, 1.5 MB) | Primary for MF NAVs |
| MFapi.in | **WORKS** (HTTP 200) | NAV history, fallback |
| NSE archive files (`nsearchives.nseindia.com`: UDiFF bhavcopy, sec_bhavdata_full, ind_close_all, filings RSS) | **BLOCKED** (connection reset over HTTP/2, timeout over HTTP/1.1) | Not usable from the cloud job. Manual browser download stays as the last-resort fallback |
| Business Standard RSS | **BLOCKED** (HTTP 403) | Not usable from the cloud job. Claude's own fetcher can read it (the 07:45 digest) |
| Engine tests on GitHub's Python 3.11 | 97 passed (needs `pip install pytest pypdf`) | CI works |

Therefore: prices, indices and corporate actions come from the NSE MCP endpoint. Fund NAVs
come from AMFI, with MFapi as backup. News and filings are read on the Claude side by the
07:45 digest, not by the cron. NSE's terms for the MCP: "for information and learning", not
for real-time trading, investment advice or commercial products. This personal research use
stays within that. Re-run the probe (Actions -> probe-sources -> Run workflow) whenever a
source starts failing.


| Data need | Primary (cron-safe) | Fallback | Works from GitHub Actions? |
|---|---|---|---|
| EOD stock prices | NSE UDiFF bhavcopy `nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip` (from Jan 2024) | `sec_bhavdata_full_DDMMYYYY.csv` (same host; seen back to 2020); legacy `cmDDMONYYYYbhav.csv.zip` (until Jul 2024) for history | Yes [Secondary] |
| Index levels | `nsearchives.nseindia.com/content/indices/ind_close_all_DDMMYYYY.csv` | niftyindices.com downloads (manual) | Yes [Secondary] |
| Company filings / red flags | NSE RSS on the archive host: `content/RSS/Online_announcements.xml`, `Financial_Results.xml`, `Corporate_action.xml`, `Board_Meetings.xml`, `Shareholding_Pattern.xml`, `Sast_ReasonForEncumbrance.xml` (pledge), `InsiderTrading.xml` | Manual check on nseindia.com | Same host as bhavcopy; not yet tested from a runner [Verified list: nseindia.in/static/rss-feed] |
| Corporate actions | Detect jumps in bhavcopy + `Corporate_action.xml`; confirm by human review (existing `corporate_actions.py`) | jugaad-data on a laptop | Detection yes |
| Index constituents | niftyindices.com constituent CSV, archived at each semi-annual review into the repo | Rebuild "top 200 by value traded" from bhavcopy | Store snapshots in repo |
| Fundamentals (ROE, ROCE, OCF, D/E, PE history) | Annual reports / results (manual), Screener export with Sir's own login, for personal use | none free from the cloud | No (manual, offline) |
| Promoter pledge | Shareholding pattern / encumbrance filings | - | Manual or RSS headline only |
| MF NAV | AMFI `NAVAll.txt` | MFapi.in `/latest` | Yes |
| MF NAV history | MFapi.in `/mf/{code}` | AMFI NAV history | Yes |
| News headlines | Business Standard RSS `business-standard.com/rss/markets-106.rss` (confirmed working 6 Dec 2026, items dated in IST) | Sir pastes FE / ET / Mint / e-paper text | BS: not yet tested from a runner |

Library verdicts [Secondary unless noted]:

* `yfinance`: frequent `YFRateLimitError`/429 from cloud runners (issues #2289, #2422, #2480).
  Laptop only.
* `nsepython`, `NseIndiaApi`, `financeindia`: depend on live NSE pages behind Akamai.
  nsepython's own docs say it does not work from cloud servers. Laptop only.
* `bfinance` (PyPI 0.1.3, Sep 2026): appears to scrape Screener/Trendlyne. Do not use in the
  public cron.
* `jugaad-data`: maintained. Open issue #131: on holidays it can return the previous day's file
  silently.
* Screener.in: no API; export needs login. Personal manual use only.
* NSE official MCP server [Verified: nseindia.in/nse-mcp]: `https://mcp.nseindia.in/bhavcopy/cm/mcp`
  (5 years of EOD) and `https://mcp.nseindia.in/cmmkt/mcp` (intraday, 1-3 minutes delayed).
  It needs no key. NSE says it is "for information and learning", not for real-time trading
  or investment advice. Best use: add it as a Claude connector for the 8 AM brief.
* Claude's web fetcher could not reach Financial Express, Economic Times or Livemint on
  6 Dec 2026 (site blocked). Their articles and e-papers come in by Sir pasting them.

Traps:

1. Holiday trap: always check the trade date inside the file, not just the file name.
   `nse_pipeline.ingest_udiff` already checks `expected_day`; keep that.
2. History gap: UDiFF starts in Jan 2024. A 3-5-year backtest needs the legacy or
   `sec_bhavdata_full` parser.
3. GitHub disables schedules after 60 days without activity in PUBLIC repos only
   [Verified: GitHub Docs]. The repo is private, so this does not apply.
4. Most fund NAVs reach AMFI by 11 PM. The 07:30 IST run uses the previous evening's data, so
   always print the as-of date.

## 3. Factor evidence and the scoring model

How NSE builds the indices [Verified: NSE methodology and 2026 momentum whitepaper]:

* Nifty200 Momentum 30 takes each stock's 6-month and 12-month return and divides each by its
  volatility. Each is turned into a z-score, and the two are averaged 50/50. It holds the top
  30 and rebalances semi-annually. Buffer: a new stock enters only if it ranks in the top 20,
  and an existing stock leaves only if it falls below rank 45. Promoter pledge above 20% makes
  a stock ineligible.
* Nifty200 Quality 30 uses z-scores of ROE, Debt/Equity and 5-year EPS growth variability.
  It also rebalances semi-annually.

| Evidence | Number | Tag |
|---|---|---|
| Momentum 30 vs Nifty 200, Apr 2005 - Feb 2026 | 19.19% vs 15.08% a year | Verified |
| 2008 drawdown | -67.7% vs -63.7% | Verified |
| Calendar 2025 | Momentum 30 -4.57%, 14.13 points behind Nifty 200 | Verified |
| Sep 2024 - Apr 2025 | Momentum 30 -23.5% vs parent -9.8% | Secondary (Value Research) |
| Rebalance | Quarterly rebalancing caused 20-50% more turnover; semi-annual was slightly better over the long run | Verified |
| IIMA factor library, Jan 1994 - Dec 2025 | Momentum 10.65% a year, value 6.61%, size -3.71% | Verified |
| IIMA original paper, 1993-2013 | Momentum about 21.9% a year | Secondary |

What this means: momentum and quality have paid in India over long periods, but the momentum
premium has roughly halved. Momentum also crashes harder than the market, so a year like 2025
is normal behaviour, not a broken model. No India study was found showing that a 200-day
market filter or daily news scores add value after costs. Both stay hypotheses that the
backtest must prove.

Decisions (accepted):

| Part | Old target | New rule |
|---|---|---|
| Quality block | 50%: ROE, ROCE, OCF/PAT, D/E, 0% pledge, PE vs 5-year median | 50%: z-scores of ROE, ROCE, OCF/PAT, D/E (lower better), PE vs own 5-year median (lower better, optional). Pledge is a hard gate (Sir's 0%; NSE uses 20%). Completeness gate: at least 80% of quality inputs. |
| Momentum block | 40% | 50% by default: NSE-style 6M and 12M return divided by volatility, z-scored, averaged 50/50. The stock must be above its own 200-EMA to be a BUY. |
| News | 10% score | 0% weight. Veto only: auditor resignation, qualified opinion, SEBI/ED order, default/downgrade, pledge increase, insolvency and similar events block a BUY and trigger a review. |
| Regime | NIFTY 50 200-EMA gate | "No new BUY" when NIFTY 50 is below its 200-EMA or the data is missing. No forced sells. |
| Labels | Score >=75 BUY, 55-74 HOLD, <55 AVOID | Rank in the Nifty 200 universe: top 20 BUY, 21-40 HOLD, below 40 AVOID. |
| Variants allowed in the backtest | - | Exactly three: 50Q/50M (default), 50Q/40M/10 low-vol, 50Q/40M/10 news. Report all three. |
| Old 50/25/25 | definition unknown | Assumed to be 50 fundamentals / 25 momentum / 25 news. Superseded. |

Implemented 6 Dec 2026: `engine/scoring.py` (`rank_universe`, `regime_state`, `WEIGHT_VARIANTS`)
with tests in `engine/tests/test_scoring_costs_tax.py`.

Index fund versus doing it yourself: NSE's factor indices already run this strategy with
buffers and liquidity rules. If the DIY model does not beat the Momentum 30 and Quality 30 TRI
after Sir's own costs and taxes, buy the index fund instead.

## 4. Backtest design (`engine/backtest.py`, target deliverable)

* Universe: use the constituents valid on each rebalance date, not today's list. Archive
  niftyindices CSVs from now on. Until then, rebuild the past as "top 200 by traded value"
  from bhavcopy, and label it as an approximation.
* Point-in-time data: annual figures become usable on the later of the filing date or 60 days
  after year-end. Quarterly figures become usable 45-60 days after quarter-end
  [Assumption: conservative lag].
* No look-ahead: compute signals on day T's close and trade at T+1.
* Rebalance semi-annually (quarterly as a test variant). Check monthly for red-flag exits only.
* Hold the top 20 at equal weight, max 5% per stock. Idle cash earns a liquid-fund proxy.
* Costs come from `engine/config/costs_tax.json` via `costs_tax.trade_cost`. A round trip
  costs about 0.22% plus the DP charge and slippage.
* Tax is calculated through a yearly ledger (`costs_tax.fy_tax`):
  * STCG 15% before 23 Jul 2024 and 20% from then; LTCG 10% then 12.5%.
  * Exemption Rs 1 lakh, rising to Rs 1.25 lakh from FY 2024-25.
  * STCL offsets STCG then LTCG; LTCL offsets only LTCG; losses carry forward 8 years.
  * Tax is paid from portfolio cash at year end.
* Metrics:
  * CAGR, volatility, max drawdown, Sharpe/Sortino, turnover and tax paid.
  * Trade win rate (closed trades profitable after costs).
  * Period hit rate (rebalance periods that beat the Nifty 50 TRI).
  * Rolling 1- and 3-year excess return against the Nifty 50, Momentum 30 and Quality 30 TRI.
  * All results pre-tax and post-tax.
* Overfitting guards: freeze the rules first, test only the 3 variants, report all of them,
  and keep the last 12 months out-of-sample.

Pass criteria before any real money (all must hold after costs and tax):

1. CAGR >= Nifty 50 TRI + 2 percentage points.
2. CAGR >= the better of the Momentum 30 / Quality 30 TRI - 1 point (otherwise buy that fund).
3. Max drawdown no worse than the Nifty 50 TRI drawdown + 10 points.
4. Rolling 1-year excess return positive in at least 50% of windows.
5. All three variants within 2 points of each other (no single lucky variant).

If it passes: start at 5% of equity. Scale to at most 20% after 12 months of live tracking that
stays inside the backtest's range.

## 5. Tax, FY 2026-27 (tax year 2026-27 under the Income-tax Act, 2025)

| Item | Rule | Tag |
|---|---|---|
| Listed equity / equity MF | STCG 20% (held 12 months or less), LTCG 12.5% above Rs 1.25 lakh, + 4% cess, surcharge on these gains capped at 15%, STT 0.1% each side on delivery | Rates Verified (incometaxindia s.111A/112A history); new s.196/s.198 Secondary |
| Rebate (old 87A, now s.156) | Not available against special-rate STCG/LTCG tax | Secondary |
| Bank FD | Interest taxed at slab rate; TDS threshold Rs 50,000 (Rs 1,00,000 senior) per bank from 1 Apr 2025 | Verified |
| PPF | 7.1% for Oct-Dec 2026; EEE; Rs 1.5 lakh a year; deduction only in the old regime | Secondary; recheck on 1 Jan 2027 |
| Arbitrage funds | Taxed like equity funds | Not re-verified |
| Liquid / debt funds | Slab rate whatever the holding period (since 1 Apr 2023) | Not re-verified |
| NPS | Employer contribution deduction 14% under the new regime; Rs 50,000 extra deduction only in the old regime; 60% lump sum at 60 tax-free | Not re-verified |
| Budget 2026 | F&O STT up; buybacks taxed as capital gains; SGB maturity exemption only for original subscribers | Secondary |
| Section map | 111A->196, 112->197, 112A->198, 115BAC->202, 87A->156, 80C->123, 194A->393 | Secondary |

Tax-loss harvesting: tax saved = loss x rate x 1.04. That is 20.8% against STCG and 13% against
LTCG above the exemption. It saves Rs 0 this year if there are no gains to offset. India has
no written wash-sale rule, but rebuying the same day is risky, so switch to a similar but
different holding or wait.

## 6. Underwater holding triage (trigger: more than 15% below cost OR loss above Rs 3 lakh)

| Step | Test | Action |
|---|---|---|
| 1 | Red flag: auditor resignation, qualified opinion, SEBI/ED action, pledge rising or above 20%, default/downgrade | EXIT (harvest the loss) |
| 2 | Below its 200-day average AND 12-month return negative AND rank outside the top 40 | EXIT / harvest |
| 3 | Fresh-money test: would the model buy it today (top 40 and gates pass)? | No -> EXIT. Yes -> TURNAROUND HOLD until the next rebalance |
| 4 | Held 12 months or less and exiting anyway | Prefer selling before the 12-month mark: STCL offsets both STCG and LTCG |
| 5 | Gains available this year? | Show harvest value in rupees (step above) |
| 6 | Opportunity cost | No edge versus a Nifty 50 index fund -> move the money there |

These are design rules. No India disposition-effect or stop-loss study was retrieved.

## 7. What works for retail investors in India

* SPIVA India Mid-Year 2026 [Verified]: 80%, 85% and 74% of large-cap funds lagged their
  benchmark over 3, 5 and 10 years.
* SEBI F&O studies [Secondary]: 89% of individual traders lost money in FY22 and 93% over
  FY22-FY24. In FY26, 87.7% lost a total of Rs 91,685 crore (Press Release 50/2026).
* Nifty 50 TRI returned 14.04% a year from June 1999 to June 2025 [Verified]. Fifteen-year
  CAGR swings from 10.4% to 18.05% depending on the start date. Plan on about 10-12% nominal,
  with some years of -20% or worse.
* Layered plan:
  1. Emergency fund (6 months) in a liquid fund or sweep FD.
  2. Allocation such as 60-70% equity / 20-30% debt (PPF, EPF/NPS) / 5-10% gold.
  3. Core equity (at least 80% of equity): Nifty 50 + Nifty Next 50 or broad index SIP.
  4. Satellite (at most 10-20% of equity, only after a backtest pass): max 5% per stock,
     20 stocks; no F&O, leverage or intraday.
  5. Rebalance yearly, or when any asset is more than 5 points off target, using new SIP money
     first.
  6. March tax housekeeping: harvest up to Rs 1.25 lakh of LTCG and any losses where gains
     exist, and file the ITR on time.

## 8. Recommended changes - status (see also PROJECT_MASTER.md sections 6-7)

| Change | Status (6 Dec 2026) |
|---|---|
| Cost/tax constants with dates and sources (`engine/config/costs_tax.json`) | DONE |
| `engine/costs_tax.py`: trade cost, holding period, FY tax ledger, harvest value | DONE, tested |
| `engine/scoring.py`: 50Q/50M rank model, gates, news veto, regime no-new-buys | DONE, tested |
| `pytest` runs from the repo root (`engine/conftest.py`) | DONE |
| `engine/backtest.py` per section 4, with legacy bhavcopy parser and index-close loader | TARGET |
| `engine/run_daily.py` + `.github/workflows/daily_run.yml` writing `website/data/latest.json` (NSE MCP + AMFI/MFapi) | DONE 7 Dec 2026, first real run on GitHub passed |
| Evening run about 23:30 IST for MF NAVs | DONE (cron `0 18 * * 1-5`) |
| NSE filings RSS red-flag reader | Engine side DONE (`engine/inputs/red_flags.json`); the 07:45 digest must still write the file |
| CI on every push (pytest + dry run) | DONE 7 Dec 2026 (`.github/workflows/ci.yml`) |
| Dashboard: FileReader import, allocator, triage table, prompt exporter | TARGET |
| 8 AM brief: as-of date, news as veto for held stocks, NSE MCP connector | DONE (skill updated; NSE MCP connected 6 Dec 2026) |
| 7:45 AM IST weekday digest (NSE MCP + filings RSS + BS RSS) | DONE 7 Dec 2026 (skill + scheduled task) |
| Independent backtest auditor + report contract 1.0 | DONE as a skill; runs once backtest.py exists |
| March tax year-end checklist | DONE as a skill |

## 9. Open items (Sir: leave unless they become blocking)

Methodology of the other NSE factor indices; India evidence on 200-day filters and daily news;
the primary text of the new Act sections and NPS, debt-fund and arbitrage-fund rules; a free
point-in-time fundamentals source; whether FE/ET/Mint RSS works from a runner; the PPF rate for
Jan-Mar 2027 (check on 1 Jan 2027).

## 10. Sources

* NSE archive bhavcopy guide (secondary): https://hikmahtechnologies.com/blog/nse-bhavcopy-python/
* nsepython cloud limitation: https://unofficed.com/nse-python/documentation/ ; https://forum.unofficed.com/t/update-nsepython-not-working-in-aws-google-cloud-and-webservers/670
* GitHub Actions 403 from NSE API: https://github.com/teljothomas/premarket-alert ; https://github.com/BennyThadikaran/NseIndiaApi/issues/36
* yfinance rate limits: https://github.com/ranaroussi/yfinance/issues/2289 ; /2422 ; /2480
* jugaad-data issues: https://github.com/jugaad-py/jugaad-data/issues
* bfinance: https://pypi.org/project/bfinance/ ; pnsea: https://pypi.org/project/pnsea
* NSE MCP: https://www.nseindia.in/nse-mcp ; NSE RSS list: https://www.nseindia.in/static/rss-feed
* Business Standard markets RSS: https://www.business-standard.com/rss/markets-106.rss
* NSE momentum whitepaper 2026: https://www.niftyindices.com/docs/default-source/indices/nifty200-momentum-30/momentum-strategy-whitepaper_2026.pdf
* NSE methodology: https://www.niftyindices.com/Methodology/Method_NIFTY_Equity_Indices.pdf
* Nifty200 Quality 30 factsheet: https://www.niftyindices.com/Factsheet/Factsheet_NIFTY200_Quality30.pdf
* Value Research factor fund review: https://www.valueresearchonline.com/stories/224244/factor-funds-performance-review-market-downturn/
* IIMA factor library: https://faculty.iima.ac.in/iffm/Indian-Fama-French-Momentum/ ; SSRN: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2334482
* Zerodha charges: https://zerodha.com/charges/ ; DP charges: https://support.zerodha.com/category/account-opening/resident-individual/ri-charges/articles/what-do-dp-charges-mean
* NSE transaction charge circular: https://nsearchives.nseindia.com/content/circulars/FA73061.pdf
* Income Tax Dept, s.111A/112A history: https://www.incometaxindia.gov.in/w/section-111a-21 ; https://www.incometaxindia.gov.in/w/section-112a-59
* Surcharge: https://wm.incometaxindia.gov.in/web/guest/w/what-is-surcharge-and-how-it-is-computed-
* Budget brief (TDS): https://wm.incometaxindia.gov.in/w/brief-on-budget
* Capital gains reckoner: https://freefincal.com/wp-content/uploads/2024/08/Capital-Gains-Taxation-Rules-Ready-Reckoner.pdf
* Deloitte FAQ on 2024 changes: https://www2.deloitte.com/content/dam/Deloitte/in/Documents/tax/in-tax-gbt-faqs-on-capital-gains-regime-as-proposed-in-union-budget-2024-25-noexp.pdf
* Section map: https://taxgarden.in/blog/old-vs-new-income-tax-sections-2026-mapping-table
* 87A and special-rate gains: https://taxguru.in/income-tax/rebate-section-87a-tax-benefits-updates-fy-2025-26.html
* Budget 2026: https://www.business-standard.com/budget/news/how-budget-2026-impacts-your-investments-stocks-gold-and-mutual-funds-126020200254_1.html ; https://assets.kpmg.com/content/dam/kpmgsites/in/pdf/2026/02/financial-services-pov-union-budget-2026-27.pdf
* PPF Oct-Dec 2026: https://www.business-standard.com/amp/finance/personal-finance/ppf-rate-unchanged-at-7-1-what-investors-need-to-know-this-quarter-126100200411_1.html
* SPIVA: https://www.spglobal.com/spdji/en/research-insights/spiva/spiva-library/
* Nifty 50 whitepapers: https://www.niftyindices.com/docs/default-source/indices/nifty-50/nifty-50-whitepaper_2025.pdf ; https://www.niftyindices.com/docs/default-source/indices/nifty-50/nifty-50-whitepaper_2023.pdf
