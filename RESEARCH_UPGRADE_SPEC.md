# RESEARCH_UPGRADE_SPEC.md - research facts

Research facts only: data-source probes, factor evidence, the backtest design, tax and cost rules,
sources. **Status, plan and decisions are not written here**: they live in the `plan/` files (Jay's workflow
of 12 Dec 2026: `plan/Development_Report.md`, `plan/Decision_Register.md`, `plan/Audit_report.md`, `plan/Gaps_list.md`, `plan/Development_SoFar.md`,
`plan/Future_development.md`; `PROJECT_MASTER.md` is the old record). Where a
fact below led to a decision, the decision ID is cited.

Research rounds: round 1 completed and accepted 6 Dec 2026; rounds 2 and 3 on 7 Dec 2026
(sections 11 and 12); GitHub probes 7-9 Dec 2026 (section 2.0); round 4 (evidence review for
batches 6-9, with primary-source checks) on 10 Dec 2026 (section 13). Each claim is tagged [Verified]
(primary source), [Secondary] or [Assumption]. Open research items are in section 9.

## 0. Original brief (Jay)

1. Verify reliable $0 Python libraries/APIs for NSE/BSE stocks (BSE later dropped: NSE only,
   D28) and Indian mutual funds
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

* Data: the NSE archive files are BLOCKED from GitHub (section 2.0); the daily job uses the NSE
  official MCP endpoint and AMFI/MFapi.in. Do not call the live `www.nseindia.com/api/` or Yahoo
  Finance from GitHub Actions: they return 403/429 to cloud IPs and NSE's robots.txt disallows
  `/api/`.
* Strategy: index funds via SIP are the core. The stock model is a capped satellite (at most
  10-20% of equity). The research view is that it should get real money only after it beats the
  Nifty 50 TRI after costs and taxes in an honest backtest; how the verdict is used is Jay's
  decision D13.
* Model: 50% Quality / 50% volatility-adjusted Momentum, both as percentile ranks; the quality half
  is the NSE Indices quality-list score (section 3; AD11). News is a veto with 0% weight.
  BUY/HOLD/AVOID come from rank, not fixed score cut-offs. The regime filter means "no new buys",
  never "sell everything".
* Tax: the Income-tax Act, 2025 replaced the 1961 Act from 1 April 2026. Section numbers changed
  but equity rates did not: STCG 20%, LTCG 12.5% above Rs 1.25 lakh, 4% cess.

## 2. Data sources

### 2.0 Tested from GitHub Actions (probes of 7-9 Dec 2026)

`.github/workflows/probe_sources.yml` ran on GitHub's servers with an honest User-Agent, no
browser impersonation and no live NSE API. Results:

| Source | Result | Use |
|---|---|---|
| NSE official MCP `https://mcp.nseindia.in/bhavcopy/cm/mcp` (get_bulk_quote, get_index_snapshot) | **WORKS** (HTTP 200, real 4 Dec 2026 closes) | **PRIMARY for prices, indices and corporate actions in the daily job** |
| AMFI `NAVAll.txt` (portal. and www.) | **WORKS** (HTTP 200, 1.5 MB) | Primary for MF NAVs |
| MFapi.in | **WORKS** (HTTP 200) | NAV history, fallback |
| NSE archive files (`nsearchives.nseindia.com`: UDiFF bhavcopy, sec_bhavdata_full, ind_close_all, filings RSS) | **BLOCKED** (connection reset over HTTP/2, timeout over HTTP/1.1) | Not usable from the cloud job. Manual browser download stays as the last-resort fallback |
| Business Standard RSS | **BLOCKED** (HTTP 403) | Not usable from the cloud job. Claude's own fetcher can read it, but it is no longer used: the 10:30 digest that read it is retired and its BS RSS part dropped (Jay's decision 9 Dec 2026; the reader task reads the BS paper) |
| Engine tests on GitHub's Python 3.11 | 97 passed (needs `pip install pytest pypdf`) | CI works |

Therefore: prices, indices and corporate actions come from the NSE MCP endpoint. Fund NAVs come
from AMFI, with MFapi as backup. NSE filings and the newspapers are read on the Claude side by the
one scheduled task (D17, D30), which publishes facts to branches `news-facts` and `filings-facts`
that the morning run reads. NSE's terms for the MCP: "for information and learning", not for
real-time trading, investment advice or commercial products. This personal research use stays
within that. Re-run the probe (Actions -> probe-sources -> Run workflow) whenever a source starts
failing.

Red-flag source probe (runs from the draft Step 2 pull requests, 7 Dec 2026): SEBI RSS, RBI press
releases RSS and IBBI public announcements answered in 4 of 4 runs and are the enabled official
red-flag sources (D20); NSE RSS failed in 4 of 4 runs and stays disabled; niftyindices.com
constituent CSVs answered (HTTP 200) and are a cron source (AD13).

**Fundamentals probe (Step 3A, 4 GitHub runs on 8 Dec 2026: 47990780359, 47991564929,
47992174694 and its re-run; honest User-Agent, no impersonation, proxy or login, no BSE, no
live `www.nseindia.com/api`).** Result: **no free official source of company ratios (ROE,
ROCE, D/E, OCF/PAT, PE, 5-year PE), bank ratios (ROA, ROE, gross/net NPA %, CRAR, P/B) or
promoter pledge is reachable from GitHub.** [Verified: probe log on branch
`fundamentals-probe-log`]

| Source (official) | HTTP | Gives |
|---|---|---|
| RBI List of Scheduled Commercial Banks (HTML page) | 200, parsed 4/4 | lender type = bank only |
| RBI SCB list PDF and NBFC registry XLSX (rbidocs) | 200, parsed 0/4 | nothing: human-check page |
| RBI NBFC list page | 200 | only the link to the XLSX |
| RBI STRBI page, RBI DBIE portal | 200 | no ratio table or download URL |
| nsearchives.nseindia.com (XBRL results, shareholding/pledge) | timeout / reset | nothing |
| MCA portal | 403 | nothing |
| NSE MCP (bhavcopy, cmmkt) | 200 | prices; index-level PE/PB only, no per-stock PE, EPS or pledge |

So both fundamentals files stay header-only (legacy path) and every field would be
INSUFFICIENT_DATA with its reason; nothing was guessed. Lender types: the 23 unresolved
financial stocks were resolved from RBI lists (4 bank via the GitHub-readable SCB page; 12
nbfc and 7 other_financial from one read of the RBI NBFC XLSX through the Firecrawl connector,
VERIFY by Jay; the connector is not used again).

**NSE Indices quality lists (amended 8 Dec 2026, Jay's yes; [Verified]: GitHub run
47993552449, attempts 1 and 2, all 7 lists HTTP 200 with identical sha256):** Nifty500
Quality 50 (50 rows), NIFTY200 Quality 30 (30), Nifty Midcap150 Quality 50 (50), Nifty
Smallcap250 Quality 50 (50) and the parent lists Nifty 200 (200), Nifty Midcap 150 (150) and
Nifty Smallcap 250 (250), from `https://www.niftyindices.com/IndexConstituent/...` (URLs taken
from each index's own page; `engine/config/quality_lists.json`). Stored as exact bytes in
`engine/config/quality_lists/2026-12-08/` with `manifest.json` (sha256, rows,
`retrieved_at_ist`, `github_run_id`, `effective_from` 2026-12-08). The quality indices are
reconstituted semi-annually (June and December per the index pages).

**News RSS probe, 9 Dec 2026 (Jay's instruction: the daily news from ET, Mint, CNBC-TV18,
Moneycontrol, BusinessLine, FT, Business Standard and Financial Express every day, real data
only).** GitHub run 48233071849, 05:05 UTC, `probe_sources.yml` (honest User-Agent, curl, 30 s
timeout, no impersonation, proxy or login). [Verified: `probe_report.txt` on branch
`probe-results`]

| Source (feed) | Result from GitHub | Use (D32) |
|---|---|---|
| ET markets `economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms` | **200**, valid RSS (48,663 bytes) | daily feed `et_markets` |
| ET stocks `.../markets/stocks/rssfeeds/2146842.cms` | **200**, RSS (44,803 bytes) | `et_stocks` |
| ET top stories `.../rssfeedsdefault.cms` | **200**, RSS (58,631 bytes) | `et_default` |
| Mint markets / companies `livemint.com/rss/markets`, `/rss/companies` | **200**, RSS (37,737 / 37,733 bytes) | `mint_markets`, `mint_companies` |
| CNBC-TV18 market / latest `cnbctv18.com/commonfeeds/v1/cne/rss/market.xml`, `latest.xml` | **200**, RSS (223,134 / 217,514 bytes) | `cnbctv18_market`, `cnbctv18_latest` |
| Moneycontrol latest / market reports `moneycontrol.com/rss/latestnews.xml`, `marketreports.xml` | **200**, RSS, encoding ISO-8859-1 (15,347 / 4,979 bytes) | `moneycontrol_latest`, `moneycontrol_marketreports` |
| BusinessLine markets `thehindubusinessline.com/markets/feeder/default.rss` | **200**, RSS (46,816 bytes) | `businessline_markets` |
| FT markets `ft.com/markets?format=rss` | **200**, RSS (11,746 bytes) | `ft_markets` |
| Google News site search `news.google.com/rss/search?q=site:livemint.com+when:1d` and `site:economictimes.indiatimes.com` (hl=en-IN, gl=IN, ceid=IN:en) | **200**, RSS (255,420 / 212,260 bytes) | the route for BS and FE: `gnews_bs` (q=site:business-standard.com), `gnews_fe` (q=site:financialexpress.com), labelled "BS via Google News" / "FE via Google News"; these two exact queries are probed by name from 9 Dec 2026 (GNEWS_BS_1D, GNEWS_FE_1D) |
| Business Standard RSS (markets-106, companies-101, latest; HTTP/2 and HTTP/1.1) | **403** Access Denied | not used directly |
| Financial Express `/feed/`, `/market/feed/`, `/business/feed/` | **403** | not used directly |
| NSE archive RSS (announcements, corporate actions, results, encumbrance, insider) | **timeout / connection reset** | not used (unchanged) |

Built 9 Dec 2026 (`engine/news/feeds.py`, `engine/config/news_feeds.json`, D32): the daily job's
morning and evening runs read these 13 feeds (30 s timeout, one retry), keep items from 15:30
IST of the previous NSE session until the run, de-duplicate (`engine/news_dedupe.py`), map a
headline to an NSE symbol only when exactly one Nifty 500 company is named, and store titles
and links only (no article text) on the no-deploy branch `news-feeds`. Headline red flags are
SUSPECTED only. Every feed failed -> `news_feeds` MISSING; the run still passes. Claude's cloud
fetcher stays blocked by most of these sites (unchanged; this sandbox's proxy also returns
403 for every feed host, 9 Dec 2026), so the GitHub runner is the reader.

**Source register (current; the decision is AD10/AD13, D32):**

| Data need | Source in use | Works from GitHub Actions? |
|---|---|---|
| EOD stock prices, index levels, corporate actions | NSE official MCP `https://mcp.nseindia.in/bhavcopy/cm/mcp` (about 5 years) | Yes [Verified, section 2.0]. Known limit: on some dates it returns a bond or T0 row instead of the EQ row (PROJECT_MASTER.md section 10.5, W3a notes) |
| Intraday quotes (used by the live-price guard, batch B3 L.2) | NSE cm-market MCP `https://mcp.nseindia.in/cmmkt/mcp` (1-3 minutes delayed) | Yes in market hours [Verified: run 48222758178] |
| Benchmarks: NIFTY 50 TRI, NIFTY200 Momentum 30 TRI, NIFTY200 Quality 30 TRI, NIFTY 50 price | niftyindices.com historical data, saved with a sha256 manifest in `engine/config/benchmarks/` | Yes [Verified, W3b] |
| Index and quality-list constituents | niftyindices.com constituent CSVs, dated snapshots with manifest | Yes [Verified] |
| Past index membership | NSE Indices reconstitution press releases (`engine/index_history.py`) | Yes |
| Fundamentals (ROE, ROCE, OCF, D/E, PE history), promoter pledge | None free and official (section 2.0); the quality half uses the quality lists instead (D3); a pledge rise acts only as a red flag (D12, D20) | No |
| Company filings / red flags | NSE filings RSS read by the Claude task's filings step -> facts on `filings-facts`; SEBI RSS, RBI press releases RSS, IBBI public announcements read by the GitHub job | NSE RSS: No (blocked); SEBI / RBI / IBBI: Yes |
| Newspapers | Jay's PDFs in Drive, read by the Claude task -> facts on `news-facts` | Not a GitHub source (facts branch only) |
| News headlines | The 13 feeds in `engine/config/news_feeds.json` (ET, Mint, CNBC-TV18, Moneycontrol, BusinessLine, FT direct; BS and FE via Google News site search) | Yes [Verified: probe 9 Dec 2026] |
| MF NAV and NAV history | AMFI `NAVAll.txt`; MFapi.in `/mf/{code}` as fallback and history | Yes |
| Last-resort price files | NSE archive bhavcopies (`nsearchives.nseindia.com`: UDiFF from Jan 2024, `sec_bhavdata_full`, legacy `cm..bhav`) by manual browser download | No (blocked from GitHub); possible from Jay's PC |

Library verdicts [Secondary unless noted]:

* `yfinance`: frequent `YFRateLimitError`/429 from cloud runners (issues #2289, #2422, #2480).
  Laptop only.
* `nsepython`, `NseIndiaApi`, `financeindia`: depend on live NSE pages behind Akamai.
  nsepython's own docs say it does not work from cloud servers. Laptop only.
* `bfinance` (PyPI 0.1.3, Sep 2026): appears to scrape Screener/Trendlyne. Do not use in the
  public cron.
* `jugaad-data`: maintained. Open issue #131: on holidays it can return the previous day's file
  silently.
* Screener.in: no API; export needs login. Personal manual use only. Amended 8 Dec 2026: not
  used (its export is paid; D3).
* NSE official MCP server [Verified: nseindia.in/nse-mcp]: `https://mcp.nseindia.in/bhavcopy/cm/mcp`
  (5 years of EOD) and `https://mcp.nseindia.in/cmmkt/mcp` (intraday, 1-3 minutes delayed).
  It needs no key. NSE says it is "for information and learning", not for real-time trading
  or investment advice. Best use: a Claude connector (done 6 Dec 2026; used by the chat
  brief and by the Claude digest until it was retired on 9 Dec 2026) and the daily job's price source (section 2.0).
* Claude's web fetcher could not reach Financial Express, Economic Times or Livemint on
  6 Dec 2026 (site blocked). Their articles and e-papers come in by Jay pasting them.

Traps:

1. Holiday trap: always check the trade date inside the file, not just the file name.
   `sources.nse_mcp.expected_session` (used by `engine/ops/schedule_guard.py` and the freshness check) gives the session date to check.
2. History gap (archive-file route only; the price store uses the NSE MCP's 5 years): UDiFF
   starts in Jan 2024. A 3-5-year backtest from archive files needs the legacy or
   `sec_bhavdata_full` parser.
3. GitHub disables schedules after 60 days without activity in PUBLIC repos only
   [Verified: GitHub Docs]. The repo is public since 14 Dec 2026 (D87), so this DOES apply. The daily
   commits keep it active; after 60 days without any, enable the workflows again on the Actions page.
4. Most fund NAVs reach AMFI by 11 PM. The morning run (~10:30 IST since 9 Dec 2026) uses the
   previous session's closes, so always print the as-of date.

## 3. Factor evidence and the scoring model

How NSE builds the indices [Verified: NSE methodology and 2026 momentum whitepaper]:

* Nifty200 Momentum 30 takes each stock's 6-month and 12-month return and divides each by its
  volatility. Each is turned into a z-score, and the two are averaged 50/50. It holds the top
  30 and rebalances semi-annually. Buffer: a new stock enters only if it ranks in the top 20,
  and an existing stock leaves only if it falls below rank 45. Promoter pledge above 20% makes
  a stock ineligible.
* Nifty200 Quality 30 uses z-scores of ROE, Debt/Equity and 5-year EPS growth variability.
  It also rebalances semi-annually. (8 Dec 2026: it stays a benchmark, D25, and is now also a
  model input through the quality-list score.)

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

Model definition taken from this evidence (the decision is AD11 with S1-S5; what it replaced is in
PROJECT_MASTER.md section 14.2):

| Part | Rule |
|---|---|
| Quality half (50%) | NSE Indices quality-list score, below |
| Momentum half (50%) | NSE-style 6-month and 12-month return, each divided by volatility, averaged 50/50; the stock must be above its own 200-EMA to be a BUY |
| News | 0% weight. Veto only: auditor resignation, qualified opinion, SEBI/ED order, default/downgrade, pledge increase, insolvency and similar events block a BUY and trigger a review. The newspapers are read in full every day; expert stock calls may earn a capped rank tilt only through the scorecard gate (D18); market/sector views are reasons, never a BUY on their own (D19); a CONFIRMED red flag is a sell (D20) |
| Regime | "No new BUY" when NIFTY 50 is below its 200-EMA or the data is missing. No forced sells |
| Labels | Rank in the universe: top 20 BUY, 21-40 HOLD, below 40 AVOID. Universe = Nifty 500 minus the bottom 10% by 6-month average traded value (D12) |
| Variants allowed in the backtest | Exactly three: 50Q/50M (default), 50Q/40M/10 low-vol, 50Q/40M/10 news. Report all three |

Implemented in `engine/scoring.py` (`rank_universe`, `regime_state`, `WEIGHT_VARIANTS`).

**Quality half = NSE Indices quality lists** (Jay's yes, 8 Dec 2026):
* `quality_score` = quality lists the stock belongs to / applicable quality lists (0 to 1).
  Applicable: Nifty500 Quality 50 for every stock; NIFTY200 Quality 30 if the stock is in the
  Nifty 200; Midcap150 Quality 50 if in the Midcap 150; Smallcap250 Quality 50 if in the
  Smallcap 250. Lenders and insurers are scored the same way (`engine/quality_lists.py`;
  `model.json` `quality_source` = `nse_quality_lists`).
* No 80%-completeness gate and no known-pledge gate. A supplied pledge above `max_pledge_pct`
  (0%, Jay's rule) still gives AVOID; otherwise pledge acts only through the `pledge_increase` red flag (D20).
  Every other gate is unchanged: 253 sessions of prices, own 200-EMA, regime, news veto,
  liquidity screen, UNIVERSE_TOO_SMALL.
* The legacy fundamentals block (and the D16 lender peer groups) stays in code for a future
  free source (`quality_source` = `fundamentals`, `financials_model`).

**Rank method (design choice 8 Dec 2026, backtest tests it):** `rank_method` = `percentile`.
Both halves become percentile ranks (0..1, ties share the average rank) across the eligible
universe; composite = 0.5 x quality_pct + 0.5 x momentum_pct; ties broken by momentum_pct, then
symbol (`scoring.percentile_ranks`). Why: z-scoring the near-0/1 quality score gave members
about +2.85 and non-members about -0.52, so momentum barely counted. `zscore` is kept as a
backtest variant. Observation on the 8 Dec real-data research run (not a real run, not
advice): 378 non-members share one quality percentile (0.38), so a non-member's best composite
is about 0.69 and all top-20 ranks were list members (section 4).
Tests: `engine/tests/test_quality_lists.py` (19), `engine/tests/test_scoring_percentile.py` (8).

Index fund versus doing it yourself: NSE's factor indices already run this strategy with
buffers and liquidity rules. If the DIY model does not beat the Momentum 30 and Quality 30 TRI
after Jay's own costs and taxes, buy the index fund instead.

## 4. Backtest design (`engine/backtest.py`)

This section is the design specification. The build choices B1-B8, the results of the W4 re-run and
of the algo-strategy backtests, and the data notes are in PROJECT_MASTER.md (sections 10.4 and
10.5; status in section 1). How the verdict is used is decision D13.

**Execution variant T+1 VWAP (Jay's decision 9 Dec 2026):** next to the default "trade at the T+1
open", a variant buys and sells at the T+1 VWAP, where VWAP = traded_value / volume from the raw
store. It models Jay placing his orders during the day from the ~10:40 list.

**Algo strategies (W5).** Each algo strategy is backtested **as a strategy**, not only as an event
study: 5-year store, point-in-time, past members, next-open and T+1 VWAP fills, costs and tax;
CAGR, max drawdown, win rate, average win/loss, profit factor, expectancy per trade, trades per
year, exposure, the benchmark comparison and the last-12-months result, stored in
`engine/config/algo_stats.json` with the run date. Only a strategy passing the fixed activation
rule (PROJECT_MASTER.md section 10.5, W5 choices) gives ACTIVE signals; the others are "information
only". Five years is about one cycle, so ACTIVE means "no obvious flaw after costs", not proof.

**Design (7-8 Dec 2026; the specification):**
* **Quality look-ahead rule (amended 8 Dec 2026):** today's quality-list membership must never
  be used for past dates. Use point-in-time membership from NSE Indices' semi-annual
  reconstitution press releases, or apply each snapshot only from its `effective_from` (the
  first is 2026-12-08). Report `rank_method` `percentile` and `zscore` side by side, and examine
  that all top-20 ranks are list members (non-member ceiling composite about 0.69).
* Universe (Amended 7 Dec: Nifty 500 + liquidity screen): use the constituents valid on each
  rebalance date, not today's list. Archive
  niftyindices CSVs from now on. Until then, rebuild the past as "top 200 by traded value"
  from bhavcopy, and label it as an approximation.
* Point-in-time data: annual figures become usable on the later of the filing date or 60 days
  after year-end. Quarterly figures become usable 45-60 days after quarter-end
  [Assumption: conservative lag].
* No look-ahead: compute signals on day T's close and trade at T+1.
* Rebalance semi-annually (quarterly as a test variant). Check monthly for red-flag exits only.
  Amended 7 Dec (D21-D24): rank check WEEKLY with the buffer (buy top 20, sell when rank is
  worse than 40); stop-loss (18% below entry or 20% below the highest close since entry) and
  confirmed red flags act at the next open; trim above 10% weight back to 5%; sector cap 25%;
  tax-aware delay for rank exits ranked 41-50 within 30 days of 12 months. Semi-annual and
  quarterly checks stay as test variants. Robustness grid reported in full: buffer 30/40/50,
  stop 15/18/20%, positions 15/20/25.
* Hold the top 20 at equal weight, max 5% per stock. Idle cash earns a liquid-fund proxy
  (B4: 0 until a sourced value exists, W3.5).
* Costs come from `engine/config/costs_tax.json` via `costs_tax.trade_cost`. A round trip
  costs about 0.22% plus the DP charge and slippage.
* Tax is calculated through a yearly ledger (`costs_tax.fy_tax`):
  * STCG 15% before 23 Jul 2024 and 20% from then; LTCG 10% then 12.5%.
  * Exemption Rs 1 lakh, rising to Rs 1.25 lakh from FY 2024-25.
  * STCL offsets STCG then LTCG; LTCL offsets only LTCG; losses carry forward 8 years.
  * Tax is paid from portfolio cash at year end (B6: the last, partial FY at the end date; B7:
    even if cash goes negative, reported).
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
| 1 | Red flag: auditor resignation, qualified opinion, SEBI/ED action, pledge rising or above 20%, default/downgrade | EXIT (harvest the loss). **Amended 8 Dec 2026 (D14 with D20):** EXIT only for a CONFIRMED red flag; a SUSPECTED or unlevelled flag does not end triage and adds the note "SUSPECTED red flag: check before deciding; no new buys" (vectors TV2, TV2b, TV2c) |
| 2 | Below its 200-day average AND 12-month return negative AND rank outside the top 40 | EXIT / harvest |
| 3 | Fresh-money test: would the model buy it today (top 40 and gates pass)? | No -> EXIT. Yes -> TURNAROUND HOLD until the next weekly rank check (Amended 7 Dec) |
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
  4. Satellite (at most 10-20% of equity, after a backtest pass in the research view; Jay
     decides, D13 reworded 9 Dec 2026): max 5% per stock,
     20 stocks; no F&O, leverage or intraday.
  5. Rebalance yearly, or when any asset is more than 5 points off target, using new SIP money
     first.
  6. March tax housekeeping: harvest up to Rs 1.25 lakh of LTCG and any losses where gains
     exist, and file the ITR on time.

## 8. (moved)

The status table that was here is now PROJECT_MASTER.md sections 1, 7 and 9.

## 9. Open research items (do not block the build)

* Data-ready time of NSE end-of-day data (18:00 IST assumed; VERIFY with a timed connector check).
* The 12 nbfc and 7 other_financial lender types from the one Firecrawl read of the RBI NBFC
  XLSX: Jay confirms in a browser (VERIFY).
* Reader accuracy on Jay's real papers (measured in the dress rehearsal, W10).
* PPF rate for Jan-Mar 2027 (check on 1 Jan 2027); NSE 2027 holiday list when published.
* Primary text of the new Income-tax Act sections; NPS, debt-fund and arbitrage-fund rules
  (section 5 rows marked "Not re-verified").
* Whether a 200-day market filter or daily news scores add value in India after costs: no study
  found (section 3); the backtest and the scorecard measure it.

Answered since round 1 (answers in section 2.0 and in PROJECT_MASTER.md section 10): official
red-flag sources reachable from GitHub; free fundamentals sources (none); point-in-time Nifty 500
and quality-list membership (rebuilt from press releases); percentile vs zscore ranks and the
all-members top 20 (W4); the quality-list refresh job (weekly, W1); TRI benchmarks (W3b); a free
intraday source (W3.6).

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

* Step 3 sources (8 Dec 2026): NSE Indices quality-list pages, e.g.
  https://www.niftyindices.com/indices/equity/strategy-indices/nifty500-quality-50 and
  https://www.niftyindices.com/indices/equity/strategy-indices/nifty200-quality-30 (all 7 list
  URLs in `engine/config/quality_lists.json`); RBI List of Scheduled Commercial Banks
  https://www.rbi.org.in/Scripts/bs_viewcontent.aspx?Id=3657 ; RBI "List of NBFCs registered
  with the RBI" XLSX (as on 30 Sep 2026; evidence in `engine/config/fundamentals_sources.json`).

* Research round 2 and 3 sources (7 Dec 2026): GitHub Actions runner sizes and minutes
  https://docs.github.com/en/billing/managing-billing-for-github-actions/about-billing-for-github-actions ;
  PyMuPDF FAQ https://pymupdf.readthedocs.io/en/latest/faq/index.html ; NSE Indices industry
  classification 2023 https://www.niftyindices.com/docs/default-source/default-document-library/nse-indices_industry-classification-guideline-2023-07.pdf ;
  SEBI RSS https://www.sebi.gov.in/rss.html ; Novy-Marx & Velikov, A Taxonomy of Anomalies and
  Their Trading Costs https://www.nber.org/system/files/working_papers/w20721/w20721.pdf ;
  Han, Zhou & Zhu, Taming Momentum Crashes https://smallake.kr/wp-content/uploads/2017/03/SSRN-id2407199.pdf ;
  Copyright Act s.52 https://indiankanoon.org/doc/1013176/ ; FINSABER https://github.com/waylonli/FINSABER ;
  TradingAgents https://github.com/TauricResearch/TradingAgents ; ai-hedge-fund https://github.com/virattt/ai-hedge-fund ;
  FinRobot https://github.com/AI4Finance-Foundation/FinRobot ; Nifty200 Momentum 30 SID
  https://portal.amfiindia.com/spages/13869.pdf ; Screener Premium https://www.screener.in/premium/ ;
  Anthropic PDF support https://platform.claude.com/docs/en/build-with-claude/pdf-support

## 11. Research round 2 (7 Dec 2026): can the daily newspaper analysis run without a chat subscription?

Question: run the whole pipeline, including reading FE, ET, Mint and BS, on free cloud
computing with no paid AI. Findings [Secondary unless noted]:

* The free GitHub runner for a private repo is 2 vCPU / 8 GB, with 2,000 free minutes a month
  [Verified: GitHub Docs]. Reading 80-160 newspaper pages a day with a local AI model on that
  CPU would take hours, so it does not fit. A keyword/regex reader fits but misses most calls
  written in prose and needs constant tuning.
* Conclusion (D17, AD14): the reading is done by a Claude scheduled task on Jay's existing plan
  (mode `claude_session`), not by an AI API: `engine/news/session_mode.py` enforces the schema,
  copy check, resolver and PDF deletion and publishes only facts to branch `news-facts`, which the
  morning run reads. The cron never calls an AI; it only reads the facts file.
* Drive size limit [Verified in use, 9 Dec 2026]: the Drive connector refuses downloads over 10 MB
  and every paper is 15-52 MB, so such a file is read through the connector's plain-text export
  (`read_file_content`; no page markers, no images). The paper is PARTIAL at best; pictures and
  charts are not read (decision D33).
* PDF handling: scanned pages need OCR; multi-column pages need column-aware reading. Sending
  the PDF pages to an AI that accepts PDF input avoids most of this.
* NSE's MCP endpoint has no announcements, shareholding or pledge tools; NSE filings RSS and
  archive files are blocked from GitHub. Red flags therefore need another official source
  reachable from GitHub (probed in Step 2D: SEBI, RBI and IBBI answer, section 2.0) plus the
  newspapers.
* Newspaper and TV tips in studies (Business Standard buy calls, Indian finfluencers, Jim
  Cramer) show most of the effect around publication, fading or reversing within 1-4 weeks.
  Hence next-open pricing and a scorecard before any weight (D18, D24).
* Sell-rule evidence: a buy/hold buffer (enter in the top N, leave below about 2N) is the most
  effective simple cost control (Novy-Marx & Velikov, RFS 2016); NSE's Momentum 30 uses a rank
  buffer. A stop-loss cut momentum crash losses sharply in US data (Han, Zhou & Zhu: worst
  month -49.79% to -11.36%, equal-weighted, 1926-2013); expect less for an Indian long-only
  portfolio, so the level is tested in the backtest. No evidence was found for fixed
  take-profit targets on momentum portfolios (D23).
* Costs and tax: about 0.22% statutory per delivery round trip; STCG 20% (12 months or less),
  LTCG 12.5% above Rs 1.25 lakh. Frequent trading must beat that hurdle.
* Universe: Nifty 500 covers about 92% of NSE free-float market cap; with a liquidity screen it
  gives momentum more breadth than Nifty 200 at the same data effort (D12).
* Drive access: the scheduled reader task reads the folder through the Claude Google Drive
  connector under Jay's own login; no service account (AD15).
* Copyright: Copyright Act s.52(1)(a)(i) allows fair dealing for private or personal use;
  storing only extracted facts and own-words summaries fits best; republishing text does not.
  Subscription terms were not reviewed.

## 12. Research round 3 (7 Dec 2026): design of a working system, borrowed ideas

* Open-source AI trading agents are design references, not proven money-makers. TradingAgents
  and ai-hedge-fund are the most popular; ai-hedge-fund calls itself a proof of concept. The
  FINSABER study (KDD 2026) found earlier LLM-strategy advantages largely disappear over 20
  years and a broad universe. Real-money LLM contests (Alpha Arena 2025) were mostly losses.
* LLM backtests suffer look-ahead (models remember the period they were trained on), so the
  newspaper layer is validated forward through the scorecard, never by backtest.
* What we borrow (AD17): NSE Momentum 30 formula, buffer, pledge and liquidity screens;
  separate reader / judge / risk roles and a written reason per decision (TradingAgents);
  kill switch, approval step and append-only paper ledger (ai-hedge-fund); schema-validated AI
  output (FinRobot); signal at close, execution and call pricing at the next open (FINSABER);
  per-expert scorecard (TipRanks).
* Fundamentals: no free clean API. Screener has no API and its export is paid, so it is not
  used; the Step 3A probe found no free official source reachable from GitHub (section 2.0), so
  the quality half uses the NSE Indices quality lists (section 3; D3) - the NSE screen this round
  already borrowed from. Missing fields stay INSUFFICIENT_DATA, never guessed.
* Website: Today, My Portfolio, Rankings, Stock detail, Experts & Market, Performance vs index
  fund, Learn; one glossary file drives the "i" popovers; a test fails the build if any item
  lacks help text.
* Honest limits: momentum has losing years (NSE names 2008 and 2018); five years of history
  is about one cycle, so the backtest is a "no obvious flaw" test, not proof; if the strategy
  trails a Nifty 50 index fund after tax over a rolling 12-24 months, the website says so.

## 13. Research round 4 (10 Dec 2026): evidence review for batches 6-9

Asked: which algorithmic and systematic ideas have real evidence for a long-only, weekly,
hand-executed NSE investor after Indian costs and tax, and how to measure the tool honestly.
Sources checked on 10 Dec 2026 are tagged [Verified]; the rest come from the research report
(papers and NSE documents it cites) and are [Secondary] until re-read. Plan and decisions taken
from it: PROJECT_MASTER section 7.2 (steps) and 10.7 (R1-R12).

### 13.1 Main findings

* The rank model is a weaker, costlier cousin of free NSE factor indices: over the W4 window
  NIFTY200 Momentum 30 TRI returned 12.57% a year against the model's 9.22% after tax and NIFTY
  50 TRI's 10.45% [Secondary: research report from the W4 benchmark files].
* Four years cannot settle skill. With 9% tracking error, a real 3% a year edge needs about 24
  years to reach 95% confidence by the minimum-track-record formula (Bailey and Lopez de Prado)
  [Verified: arithmetic, `engine/research/evidence.py`]. The FAIL means "no evidence of beating
  cheaper choices", not "the idea is dead".
* Best Indian evidence: momentum scaled by volatility (6 and 12 months), nearness to the 52-week
  high (Raju, Indian data Oct 2004 - Aug 2023), low volatility (Raju 2023, about 4,400 firms over
  19 years: better risk-adjusted, not higher raw, returns) and momentum mixed with quality or low
  volatility [Secondary]. Most of the NSE index history before each launch is back-calculated, so
  treat it as optimistic.
* Momentum crashes, in India too: NSE's April 2026 white paper (TR, 1 Apr 2005 - 27 Feb 2026)
  gives Nifty200 Momentum 30 19.19% a year vs Nifty 200 15.08%; Midcap150 Momentum 50 23.00% vs
  17.24%; Nifty500 Momentum 50 21.94% vs 18.85%; maximum falls -67.7%, -72.5% and -70.2%
  (2008-09); calendar 2025 -4.57%, -3.46% and -7.61% [Verified 10 Dec 2026]. Parent-index
  calendar-year returns are only implied there (the paper prints the excess), and its two
  statements on quarterly churn disagree (20-50% vs 20-70% more than semi-annual).
* Classic technical rules (moving-average crosses, RSI, Bollinger, gaps, squeeze) show no
  reliable out-of-sample edge once data mining and costs are counted (Bajgrowicz and Scaillet,
  JFE 2012; Zakamulin, SSRN 2677212) [Secondary]. Published edges shrink: about 26% lower out of
  sample and 58% lower after publication (McLean and Pontiff, JF 2016); a new factor should clear
  t = 3.0, not 2.0 (Harvey, Liu and Zhu, RFS 2016) [Secondary]. The audit already found random
  entries pass the algo ACTIVE screen 15-55% of the time (BT-02).
* Stops and the regime filter: the well-known momentum stop-loss result is for a long-short book;
  on the long (winner) side a 15% stop did slightly worse than none (Alpha Architect's reading of
  Han, Zhou and Zhu) [Secondary]. Moving-average timing helps mainly in bear markets (Zakamulin).
  Both are risk controls, not sources of return.
* Weekly rebalancing pays costs and short-term tax many times a year; NSE's momentum indices
  rebalance twice a year with a buffer.
* Newspaper tips: the one Indian study found (Economic Times intraday recommendations; Kolte et
  al., IJBG 2024) shows no significant returns [Secondary]. News never creates a buy alone (D19).

### 13.2 NSE's momentum rule, as written (checked 10 Dec 2026)

Source: NSE Indices, Methodology Document for Equity Indices, February 2022, section NIFTY200
Momentum 30 (copy hosted by AMFI) [Verified]:
* 12-month return = Price(M-1) / Price(M-13) - 1; 6-month return = Price(M-1) / Price(M-7) - 1,
  prices on the last trading day of each month, M = rebalance month. **The window ends at the
  last month-end before rebalancing; NSE does not skip a month** (the research report's "12-1"
  wording was wrong).
* Each return is divided by the annualised standard deviation of daily log returns over 1 year,
  Z-scored across the eligible stocks, and the two Z-scores averaged 50/50. Normalised Momentum
  Score = 1 + Z when Z >= 0, else 1 / (1 - Z). Top 30; weight = free-float market cap x score,
  capped at the lower of 5% or 5 times the free-float weight; June and December.
* Buffer: the top 15 are always included; a member ranked beyond 45 is always excluded. How
  members ranked 16-45 are treated is not written out; `engine/research/nse_momentum.py` keeps them
  by rank and fills the rest with the best non-members (stated as a choice).
* Eligibility changed since 2022 (then: F&O stocks only). The April 2026 white paper (Exhibit 1)
  allows non-F&O stocks but drops those hitting a price circuit on 20% or more of days; promoter
  pledge above 20% and the bottom 10% by 6-month turnover and by turnover ratio are ineligible
  [Verified]. Read the current methodology before copying eligibility.

### 13.3 Costs and tax (checked 10 Dec 2026)

* NSE cash-market transaction charge Rs 306.99 + Rs 0.01 IPFT = Rs 307 per crore each side from
  1 Mar 2026 (circular NSE/FA/73061, 27 Feb 2026) [Verified] - already the dated entry in
  `costs_tax.json`. With that file's rates, a Rs 1,00,000 buy and sell costs Rs 222.48 in
  statutory charges (STT 200, stamp 15, exchange 6.14, SEBI 0.20, GST 1.14) before brokerage and
  the DP charge (test `test_one_lakh_round_trip_statutory_cost_matches_research`). SEBI fee and
  stamp duty are still SECONDARY in that file (step 6.7).

### 13.4 Strategy verdicts (research view; decisions R2-R6 are Jay's)

| Strategy or rule | Evidence | Research proposal |
|---|---|---|
| Relative strength 6-12 months; rank model's momentum half | Medium-High | Test NSE's exact score as a variant (6.10a) |
| 52-week-high breakout | Medium as a continuous "nearness" score; weak as an event | Nearness as an input (6.10e); event information only |
| Sector rotation | Weak-Medium | Information only |
| 200-EMA trend, 50/200 and 20/50 crosses, 55-day Donchian | Weak / none out of sample | Information only (20/50 none) |
| RSI and Bollinger mean reversion, 50-EMA pullback, volume surge | None after costs | Information only |
| Volatility squeeze, gap-up continuation (`gap_up_hold`; its stop type is `gap_fill` - there is no gap-fill strategy) | None found | Drop |
| Exits: trend break, 52-week-low breakdown, gap-down | Weak / none | Review prompts, not automatic sells |
| Quality-list half | Medium (weak 5 years to Aug 2026) | Keep |
| Weekly rebalance, sell at rank worse than 40 | Weak (costly) | Test monthly and half-yearly with a buffer (6.10b) |
| 18% / 20% stops; NIFTY 50 200-EMA filter | Risk control, not an edge | Keep; report with and without (6.10c-d) |

Rejected as signals: short-term reversal, RSI and Bollinger as buy triggers (daily scale, costs);
value (no free fundamentals); post-earnings drift (no surprise data); gaps and squeeze; anything
intraday, derivative, broker-API or paid. ("Gaps" here = gap-up continuation and gap-down exits; wording fixed 10 Dec 2026, D38 #6.) Not found by the research: mid-cap impact cost, primary
documents for the SEBI fee and GST, terms of the NSE bhavcopy archive and of the IIMA factor
library, limits of outside schedulers, FD / NPS / debt-fund tax rules.

### 13.5 Evidence bar (proposal R1) and its tools

All tests on returns after costs and tax, against the matching TRI: t-statistic at least 3.0
(2.0 for an exact copy of a published NSE rule, Jay's choice); deflated Sharpe ratio at least 0.95
with every trial counted (54 grid settings + 17 strategies + variants); placebo percentile at least
95 out of 1,000 random-entry portfolios with the same holding rules; 90% block-bootstrap interval
of the yearly excess above 0; at least 10 years of data, else "insufficient history"; beats its TRI
in at least 60% of calendar years with no single year more than half the total excess. Show the
90% block-bootstrap range of the yearly excess as the realistic range (D38 #7; the earlier publication-decay
multiplier is no longer shown, PROJECT_MASTER 14.2). Failing tests 1-6 = "information only".
Thresholds marked judgment calls are the research's, not sourced. Code: `engine/research/evidence.py`
(standard library; known-answer tests in `engine/tests/test_research_kit.py`).

### 13.7 Probe of 10 Dec 2026: the reader's cloud network

A new Claude Code cloud environment "MarketMind reader (NSE)" with network access to `www.nseindia.com`,
`nsearchives.nseindia.com`, `economictimes.indiatimes.com`, `www.financialexpress.com`,
`www.business-standard.com`, `www.livemint.com` and `www.cnbctv18.com` [Verified by the probe run, 10 Dec 2026]:

| Target | Result |
|---|---|
| NSE filings RSS feed 1 | HTTP 200, 190,991 bytes |
| NSE filings RSS feed 2 | HTTP 200, 4,690 bytes |
| ET, FE, BS, Mint, CNBC-TV18 home pages | HTTP 200 (all five) |
| `www.nseindia.com` home page | HTTP 403 (NSE's bot block; the RSS feeds do not use it) |

The reader task's filings step needs this environment; Jay switches the task to it (PROJECT_MASTER section 1).

### 13.6 Sources (round 4)

* NSE momentum white paper, April 2026: https://www.niftyindices.com/docs/default-source/indices/nifty500-momentum-50/momentum-strategy-whitepaper_2026.pdf
* NSE methodology for equity indices (Feb 2022, AMFI copy): https://www.amfiindia.com/Themes/Theme1/downloads/circulars/SEBI/14a.%20Method_NIFTY_Equity_Indices.pdf
* NIFTY200 Momentum 30 white paper (Sep 2020): https://www.niftyindices.com/docs/default-source/indices/nifty200-momentum-30/nifty200_momentum_30_index_whitepaper_sep_20.pdf
* NSE multi-factor white paper: https://archives.nseindia.com/content/indices/NIFTY_Multi-Factor_Indices_whitepaper.pdf
* MQVLv 50 white paper: https://www.niftyindices.com/docs/default-source/indices/nifty500-multifactor-mqvlv-50/nifty500-multifactor-mqvlv-50-whitepaper_2024.pdf
* NSE circulars FA73061 and FA64232: https://nsearchives.nseindia.com/content/circulars/FA73061.pdf, https://nsearchives.nseindia.com/content/circulars/FA64232.pdf
* Harvey, Liu, Zhu: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2249314
* Bailey, Lopez de Prado (deflated Sharpe ratio): https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2460551
* McLean, Pontiff: https://onlinelibrary.wiley.com/doi/abs/10.1111/jofi.12365
* Bajgrowicz, Scaillet: https://archive-ouverte.unige.ch/unige:79889
* Zakamulin: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2677212
* Raju, 52-week high in India: https://www.researchgate.net/publication/374825583_The_52-Week_High_Effect_and_Momentum_Investing_Evidence_from_India
* Raju, low-risk anomaly in India: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4398656
* IIMA India factor library: https://faculty.iima.ac.in/iffm/Indian-Fama-French-Momentum/
* Economic Times tips study: https://ideas.repec.org/a/ids/ijbglo/v37y2024i1p111-127.html
* GitHub Actions schedule delays: https://docs.github.com/en/enterprise-server@3.15/actions/how-tos/monitoring-and-troubleshooting-workflows/troubleshooting-workflows

## 14. Batch R research (started 10 Dec 2026)

Question (PROJECT_MASTER 7.2.2 Batch R, D37): can the NSE-filing red flags be fetched free and Claude-free after 6 Jan 2027?

* **R.2 result [Verified 10 Dec 2026 from this session's connector tool lists]:** the NSE MCP tools (nse-bhavcopy and
  NSE cm-market) have `get_corporate_actions` but no announcements, board-meeting, encumbrance/pledge or
  insider-trading tool. So R.2 gives dividends and corporate actions only, not red-flag filings.
* **R.3 probe design (research only, branch `batch-r-probes`):** `.github/workflows/filings_headline_probe.yml` runs
  weekdays at 17:43 IST (cron `13 12 * * 1-5`, 12:13 UTC) and by hand. `engine/research/filings_headline_probe.py`
  (stdlib) reads Google News search RSS for 8 fixed filing red-flag queries (`engine/config/filings_headline_probe.json`,
  marked "research probe only, not an allowed daily source") and re-tries the six NSE filings RSS URLs of
  `nse_filings_feeds.json` from the runner with the reader's exact request (the GitHub-side recheck for R.1; expected
  blocked). One JSON per run: HTTP status, bytes, state, item count, and headlines and links only (title cut to 200
  characters, source name, pubDate); no article text; failures written as failures. Saved to branch `probe-results`
  as `filings_headline_probe/<IST date>_<run id>.json` through `push_log.sh` (never deploys). The job skips itself
  after 2026-12-24 IST. `engine/research/filings_headline_compare.py` then measures offline how many filing red-flag
  items on `filings-facts` (company name or exact NSE symbol) appear in a headline within -24 h / +72 h.
  Results come 11-17 Dec 2026 (5 weekdays, once merged). Headlines can only ever give SUSPECTED (D32).
* **R.1** (Google Apps Script fetching the NSE filings RSS from Google's servers) waits for Jay's Apps Script probe (O.1).

### 14.1 Batch R report (batch B4, written 11-12 Dec 2026; due to Jay by 24 Dec)

Facts only; the decision for Jay is in PROJECT_MASTER 7.2.2 (Batch R status) and 10.18.

* **R.1 - waits for Jay's one-time Apps Script probe.** Nothing can be measured from here: this sandbox and GitHub's
  runners are both blocked by NSE's archive host. What Jay does (no token needed for the probe): in the `MarketMind
  timer` Apps Script project (PROJECT_MASTER section 5, O.1 steps 2-3), choose `probeNseFilingsRss` -> Run, then
  `probeNseSurveillanceLists` -> Run, open **Execution log**, and paste every log line to Claude. The expected shape
  (one line per feed, names from `engine/config/nse_filings_feeds.json`):
  `Announcements | HTTP <code> | <n> bytes | lastBuildDate <date>` for Announcements, Financial Results, Corporate
  Actions, Board Meetings, Reason For Encumbrance and Insider Trading, then
  `ASM/GSM probe: not configured (no URL from NSE's own page yet)`. A line `<feed> | ERROR <text>` is pasted as it is.
  Best on two different weekdays after 18:00 IST. Reading rule: all six HTTP 200 with a lastBuildDate of that day on
  both days -> R.1 is feasible (build only after Jay's yes, because the script then needs a second fine-grained
  token with Contents: write, which GitHub cannot limit to one branch); HTTP 403 / 429 / 0 bytes / ERROR on any core
  feed (Announcements, Board Meetings, Reason For Encumbrance, Insider Trading) -> not feasible, NSE filings stay
  MISSING after 6 Jan (NSE_FILINGS pill NOT_CHECKED). A Drive-only variant (script writes to Jay's Drive) is not
  readable by GitHub without a key file, which rule 12.4 forbids.
* **R.1 probe result, 11 Dec 2026 (Jay ran it 10:53 PT = 00:23 IST 12 Dec) [Verified from Jay's pasted Execution
  log]:** `probeNseFilingsRss` -> `Announcements | ERROR Exception: Timeout: https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml`
  after about 6 minutes, then `Exceeded maximum execution time` (Apps Script's 6-minute limit), so the other five
  feeds were never tried. Reading (rule above): ERROR on a core feed -> **the Apps Script route is not feasible** on
  this evidence [Medium - one run; UrlFetchApp has no shorter timeout, so a retry costs another 6 minutes].
  `probeNseSurveillanceLists` needs no run (no ASM/GSM URL configured).
* **GitHub-side recheck contradicts "runners blocked" [Verified from branch `probe-results`,
  `filings_headline_probe/2026-12-11_48830738108.json`, run 11 Dec 2026 22:27 IST by hand]:** all six feeds answered
  HTTP 200 from a GitHub runner (items: Announcements 1,871, Financial Results 3, Corporate Actions 3, Board Meetings 17,
  Reason For Encumbrance 20, Insider Trading 101). One run only; the probe repeats each weekday to 24 Dec. If the
  runner keeps getting HTTP 200, a GitHub-side filings fetch (no Apps Script, no second token) becomes the R.1
  alternative - a new daily source, so it is Jay's decision in the Batch R report (CLAUDE.md rule 3), not built now.
* **Reader filings step, 11 Dec 2026 [Verified from branch `filings-facts`, file `2026-12-11/filings_2026-12-11.json`
  and `runs.log`]:** the 09:30 task in the environment "MarketMind reader (NSE)" reached NSE this time for part of
  the feeds: Announcements ok, Corporate Actions ok, Board Meetings empty, Insider Trading empty, Financial Results
  failed, Reason For Encumbrance failed; 0 red-flag items; published `OK` (before the AUD-A-01 fix, which now marks
  such a day PARTIAL). This route ends with the Claude plan on 6 Jan 2027.
* **R.2 - answered [Verified 10 Dec 2026; re-checked 11 Dec 2026 from this session's connector tool lists]:** the NSE
  cm-market MCP tools are gainers / losers, stock quotes, equity / SME / bond / call-auction lists, live indices,
  index quote, market wrap and data status; nse-bhavcopy has `get_corporate_actions`, history, breadth and movers.
  Neither has an announcements, board-meeting, pledge / encumbrance or insider-trading tool. R.2 gives dividends and
  corporate actions only (already used, 6C-M1), not red-flag filings.
* **R.3 - no results yet [Verified 11 Dec 2026 ~22:30 IST with the GitHub Actions API and the branch]:** workflow
  `filings-headline-probe` has **0 runs**. PR #44 merged on 10 Dec 2026 at 13:30 UTC (19:00 IST), after that day's
  17:43 IST slot; GitHub did not deliver the 11 Dec 17:43 IST cron. Branch `probe-results` has no
  `filings_headline_probe/` folder (head `40f33fc`, 9 Dec 2026). This matches the wider cron loss of 10-11 Dec
  (PROJECT_MASTER section 13). Weekdays left before the probe stops itself (24 Dec): 9 (14-18 and 21-24 Dec); 5 are
  needed. If the cron keeps dropping, the probe must be started by hand (Actions -> filings-headline-probe -> Run
  workflow) on 5 of those days; the compare tool (`engine/research/filings_headline_compare.py`) then needs filing
  items on `filings-facts` to compare against (11 Dec had 0). Headlines can only give SUSPECTED (D32).
* **R.4 - Jay's decision** (options and recommendation unchanged from PROJECT_MASTER 7.2.2): (a) a free-tier AI API
  reads the papers - breaks Jay's rules (no AI API key, AD12 / D9; free tiers may keep the text), so only Jay can
  choose it; (b) a keyword reader on GitHub - weak (research round 2);
  (c) nothing - the newspaper layer goes dormant (news MISSING). Recommendation: (c), dormant after 6 Jan unless Jay
  chooses (a).

## Store facts found in batch 6C part A (11 Dec 2026)

* NSE MCP special sessions: the 7 weekend/holiday sessions in the niftyindices NIFTY 50 file (2023-11-12,
  2024-01-20, 2024-03-02, 2024-05-18, 2025-02-01, 2026-02-01, 2026-11-08) have no MCP bar for any stock; the next
  bar's PREVCLOSE is the special session's close (e.g. TCS 2024-01-19 close 3943.05, 2024-01-23 prevClose 3860.65).
* NSE MCP PREVCLOSE is NOT adjusted on split/bonus ex-dates (it equals the stored previous close on all 100+
  ex-dates checked), so it proves lost bars but says nothing about corporate actions.
* NSE MCP holes: KENNAMET and KIRLFER answer "Symbol not found" for windows ending 2025-09..2026-03 yet hold EQ bars
  in 2023 (KENNAMET 2023-05-30..2023-06-30: 23 EQ rows, read 11 Dec 2026).
* TVSMOTOR 2025-08-25: NSE lists "Scheme Of Arrangement - Bonus Ncrps 4:1", BONUS, factor 0.2; equity close
  3294.6 (2025-08-22) -> 3284.7 (2025-08-25). The company's letter of 11 Aug 2026
  (https://www.tvsmotor.com/-/media/ED9004F126FD4AB3B93A72752C8F30D6.ashx) calls the instruments 6% cumulative
  non-convertible redeemable preference shares of Rs 10 (190,03,48,456 listed from 10 Mar 2026; redemption record
  date 21-08-2026).
* Tata Motors demerger: notice of 9 Oct 2025 (company copy, tata.cars) - 1 TMLCV share per TML share, record date
  14 Oct 2025, effective 1 Oct 2025; cost guidance "in due course". The cost-apportionment letter itself was not
  found in a company or NSE copy (only secondary sites).
* Point-in-time membership rebuild: CONCORDBIO (first bar 2023-08-18) and NSLNISP (first bar 2023-02-20) and 7
  more 2022-23 listings are Nifty 500 members from the window start; the rebuilt Nifty 500 has 502 members until
  2023-09-29 and 501 until 2025-03-21.

## 15. Batch 6C money facts (11 Dec 2026)

Facts behind PROJECT_MASTER 10.14 (6C-M1..M9). Read with WebFetch / the NSE MCP on 11 Dec 2026 IST; nothing estimated.

* **91-day T-bill history [Verified, RBI pages].** 221 weekly auctions 2022-08-03 .. 2026-12-02 in
  `engine/config/tbill_91d_history.json`, copied as printed from: RBI Handbook of Statistics on Indian Economy, table
  "Auctions of 91-Day Government of India Treasury Bills" - editions released 15 Sep 2023 (Table 213,
  https://www.rbi.org.in/Scripts/PublicationsView.aspx?id=22019), 13 Sep 2024 (Table 213, id=22687), 29 Aug 2025
  (Table 217, id=23391), 31 Jul 2026 (Table 218, id=24043); RBI Bulletin Current Statistics table 26 of 25 Sep, 23 Oct
  and 25 Nov 2026 (BS_ViewBulletin Id=24478, 24549, 24620; Jul-Sep 2026 rows); RBI auction-result press releases of
  7, 14, 28 Oct, 4, 18, 25 Nov, 2 Dec 2026 (prid 63747, 63804, 63877, 63918, 63995, 64040, 64103). Checks: every row's
  price reproduces its yield ((100/P - 1) x 365/91, within the price's rounding); rows printed in two editions are
  identical; each table was transcribed twice and both copies agree. Yield ranges: 6.71-7.05% (auctions of FY
  2023-24), 5.21-5.56% (Jun-Sep 2026), 5.57-6.11% (Oct-2 Dec 2026), then 6.14% on 9 Dec 2026.
* **Gaps [Verified as printed].** No 91-day auction printed 11 Sep - 3 Oct 2024 and 24 Dec 2025 - 7 Jan 2026; '-'
  (no result) on 29 Mar 2023, 20 Feb 2025, 25 Mar 2026. Not found on RBI's site: the 21 Oct and 11 Nov 2026 results
  (to fill from the December 2026 Bulletin). Every gap is under 91 days.
* **In-force constant [Verified].** 9 Dec 2026 auction: cut-off Rs 98.4911, YTM 6.1449%, notified Rs 8,000 crore,
  Press Release 2026-2027/1678, https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=64156; valid to
  10 Mar 2027 (O-7). The 2 Dec 2026 result (98.5000, 6.1081%) explains the "6.1081%" the RBI home page showed earlier.
* **PPF [Checked, not announced].** The Jan-Mar 2027 small-savings rates were not on dea.gov.in when searched on
  11 Dec 2026 (latest Q4 page found: FY 2025-26). The 7.1% entry expires 31 Dec 2026 as planned.
* **SEBI turnover fee [Verified, sebi.gov.in].** Rs 10 per crore (0.00010%) cash segment: SEBI (Payment of Fees)
  (Amendment) Regulations 2019, No. SEBI/L.A.D.-N.R.O./G.N./2019/03, 22 Mar 2019, in force 1 Apr 2019
  (https://www.sebi.gov.in/sebi_data/attachdocs/may-2019/1558953962673.pdf). 50% of it from 1 Jun 2020 to 31 Mar 2021:
  2020 amendment, No. SEBI/LAD-NRO/GN/2020/011, 8 May 2020
  (https://www.sebi.gov.in/sebi_data/attachdocs/may-2020/1589196249922.pdf). Same Rs 10 per crore in the SEBI (Stock
  Brokers) Regulations 2026, No. SEBI/LAD-NRO/GN/2026/291, 7 Jan 2026, reg. 41(1); they repeal the 1992 regulations
  (https://www.sebi.gov.in/sebi_data/attachdocs/jan-2026/1767852346757.pdf).
* **Stamp duty [Verified].** Finance Act 2019 (No. 7 of 2019, 21 Feb 2019), Chapter IV Part I, s.21: Indian Stamp
  Act Schedule I Article 56A(b) "transfer of security other than debenture on delivery basis" 0.015%; new s.9A(1)(a):
  collected by the exchange or clearing corporation "from its buyer"
  (https://gstcouncil.gov.in/sites/default/files/2024-04/finance_act_2019.pdf). In force 1 Jul 2020: Ministry of
  Finance, PIB 30 Jun 2020 (https://pib.gov.in/PressReleasePage.aspx?PRID=1635399), "vide notifications dated 30th
  March, 2020" (S.O. number not read). No later change found.
* **Dividend rows and reconciliation [Verified, NSE MCP get_corporate_actions and get_ltp_by_date, 11 Dec 2026].**
  Purpose texts look like "Interim Dividend - Rs 6.25 Per Share"; one ex-date can carry two amounts ("Special
  Dividend - Rs 8 Per Share /Dividend - Rs 20 Per Share", INFY 31 May 2024). Plausibility check (6C-M4) against the
  NIFTY 50 TRI-minus-price gap of the committed niftyindices files (2024: TRI 31933.93 -> 35155.77, price 21731.40 ->
  23644.80, gap 1.18%; 2025: TRI -> 39333.55, price -> 26129.60, gap 1.24%), band G/4 .. 4G:

  | Stock | Year | Ex-dates (Rs per share; close before ex) | Sum Rs | Stock gap | Ratio to index gap | Verdict |
  |---|---|---|---|---|---|---|
  | ITC | 2024 | 08 Feb 6.25 (431.80); 04 Jun 7.50 (430.35) | 13.75 | 3.22% | 2.72 | CONSISTENT |
  | ITC | 2025 | 12 Feb 6.50 (418.30); 28 May 7.85 (433.90) | 14.35 | 3.39% | 2.73 | CONSISTENT |
  | INFY | 2024 | 31 May 8+20 (1427.45); 29 Oct 21 (1865.35) | 49.00 | 3.11% | 2.63 | CONSISTENT |
  | INFY | 2025 | 30 May 22 (1585.60); 27 Oct 23 (1525.40) | 45.00 | 2.92% | 2.34 | CONSISTENT |
  | HDFCBANK | 2024 | 10 May 19.50 (1447.50) | 19.50 | 1.35% | 1.14 | CONSISTENT |
  | HDFCBANK | 2025 | 27 Jun 22 (2021.80); 25 Jul 5 special (2014.20) | 27.00 | 1.34% | 1.08 | CONSISTENT |

  A band, not an equality: a single stock is not the index. The NSE MCP lookup failed twice before it answered
  ("could not be fetched from NSE right now"); the backfill must treat that as missing, never as "no dividends".

## 16. Batch B2 facts: re-run, evidence, sources (11 Dec 2026)

Facts behind PROJECT_MASTER 10.16 (B2-1..B2-12). Nothing estimated; every number below is copied from the named file.

* **Index membership releases [Verified, niftyindices.com PDFs read 11 Dec 2026].**
  https://www.niftyindices.com/Press_Release/ind_prs17102023.pdf (17 Oct 2023, effective 26 Oct 2023): Nifty 500 and
  Nifty Smallcap 250 exclude Kirloskar Ferrous Industries (KIRLFER, withdrawal of dealings under Permitted to Trade),
  include Concord Biotech (CONCORDBIO). https://niftyindices.com/Press_Release/ind_prs15092025_1.pdf (15 Sep 2025,
  effective 23 Sep 2025): Nifty 500 and Smallcap 250 exclude Piramal Enterprises (PEL), include Reliance
  Infrastructure (RELINFRA). https://niftyindices.com/Press_Release/ind_prs23082024_1.pdf (23 Aug 2024, effective
  30 Aug 2024): TATAMTRDVR excluded from 14 indices incl. Nifty 200 and Nifty 500 (scheme of arrangement, record date
  1 Sep 2024), no replacement named. With these, the rebuild has 0 anomalies; Nifty 500 = 501 and Nifty 200 = 201
  only while the DVR class was a constituent [Medium - the size is inferred from the releases' in/out counts].
* **Factor TRI files [Verified, existing].** `engine/config/benchmarks/` (niftyindices backend, retrieved
  9 Dec 2026 by the benchmarks-probe job, manifest sha256 per file) already hold NIFTY200 Momentum 30 TRI and NIFTY200
  Quality 30 TRI 2021-12-01..2026-12-08. niftyindices.com is not reachable from this session (proxy 403), so the
  optional NIFTY Alpha Low-Volatility 30 TRI waits for the next benchmarks-probe run on GitHub.
* **Index-fund factsheets [Not read].** Web search returned only aggregator pages for the candidate funds (e.g. UTI
  Nifty200 Momentum 30 Index Fund); the AMC's own factsheet was not reachable. TER and exit load stay null (6A-8).
* **Re-run of 11 Dec 2026 [Verified, local run].** Same config as W4 (`--grid full`, window 2022-12-16..2026-12-08,
  benchmarks as committed), store = branch market-data at b888530 (tonight's run in progress, `--end 2026-12-08`), code
  = this branch. Report `backtest_2026-12-08_3285c29fea_a6f08d69.json` (report_sha256 8dd942cf...): verdict FAIL on
  C1, C2, C3; model 9.85%/yr after tax (pre-tax 10.47%), max drawdown -25.89%; NIFTY 50 TRI 10.45% (-15.43%),
  Momentum 30 TRI 12.57% (-31.56%), Quality 30 TRI 11.04% (-22.36%), 50/50 blend 11.96% (-26.86%); index-fund shadow
  NOT_COMPUTED. Flag `DIVIDENDS_NOT_INCLUDED:112` (no dividend rows in the store yet: B2-1 fills them at the next
  market-data run after merge).
* **Change vs W4 (9.22% -> 9.85%, +0.63 pt), by cause** (cumulative switch-off on the same store, default
  setting, post-tax): T-bill cash history (6C-M5; idle cash earned 0 before 30 Sep 2026 in W4) +0.69 pt; surveillance
  no-buy (BT-07) +0.07 pt; three membership releases -0.01 pt; not-traded gap rule 0.00; pre-listing clip 0.00
  (only NSLNISP, 45 member-days, in the window); remaining -0.12 pt = data and tax-basis changes between the W4
  store and today's (6C store repairs: 29 renames stitched, past-member re-walk, TVSMOTOR override; 6A.1 STT out of
  the tax basis) - not separable without the W4 store snapshot. Buys 204 (W4 205), turnover 2.18 (2.18), tax paid
  Rs 34,666 (Rs 29,522).
* **Evidence (B2-5..B2-9) [Verified, local run].** Monthly excess vs NIFTY 50 TRI: mean -0.17%/yr, t-statistic
  -0.02 (needed 3.0); deflated Sharpe 0.03 with 370 trials (242 runs in this report, 111 in the Step 4 report, 17 algo
  strategies); placebo percentile 24.2 of 1,000 random-entry runs (placebo median CAGR 12.80%, middle 90% of the
  placebo excess -3.06% .. +7.18%/yr); 90% block-bootstrap range of the yearly excess -8.33% .. +10.02%; per year
  2023 +16.3%, 2024 +6.9%, 2025 -21.3%, 2026 -0.9% (Dec 2022 -1.2%), 40% of years beaten; minimum track record
  infinite (no positive excess Sharpe). Label: Insufficient history. Tier PROVISIONAL_LT_10Y_NOT_PASSED (3.98 years <
  4; the NIFTY 50 TRI fall of -15.43% 26 Sep 2024 - 4 Mar 2025 and up-leg of +61.2% are present). **Switch-on test 1:
  NOT MET** (beats NIFTY 50 TRI: no, 9.85% vs 10.45%; beats blend: no, vs 11.96%; drawdown -25.89% within the blend's
  -26.86% - 5 points: yes; tier: not passed).

### 16.1 Audit A fixes, data / backtest part (12 Dec 2026)

* **NSE cash market transaction charge before 1 Oct 2024 [Verified, primary].** NSE circular NSE/FA/56129
  (Circular 1/2023, 24 Mar 2023, https://nsearchives.nseindia.com/content/circulars/FA56129.pdf, read 12 Dec 2026):
  cash market, Rs per lakh of traded value, each side, by the member's monthly traded value - existing (set by the
  circular of 18 Dec 2020) 3.45 / 3.40 / 3.35 / 3.30 / 3.25 / 3.20, revised from 1 Apr 2023 3.25 / 3.20 / 3.15 /
  3.10 / 3.05 / 3.00 (slabs up to Rs 1,250 crore, then incremental to 2,500, 5,000, 10,000, 15,000 and above). NSE
  press release of 24 Mar 2023 (https://nsearchives.nseindia.com/web/sites/default/files/inline-files/PR%20NSE%20rolls%20back%20increase%20in%20transaction%20charges.pdf):
  the 6% increase rolled back from 1 Apr 2023 had taken effect on 1 Jan 2021; the Investor Protection Fund Trust
  contribution in cash equities rose from Rs 0.01 to Rs 10 per crore at the same time (not modelled: not in
  costs_tax.json). Entered: 3.45e-05 from 2021-01-01, 3.25e-05 from 2023-04-01 (first slab).
* **1 Apr 2024 change [Partly verified].** NSE board disclosure of 11 Mar 2024
  (https://nsearchives.nseindia.com/web/sites/default/files/inline-files/Disclosure_11.03.2024_Clean.pdf): overall
  transaction charges in cash equity and equity derivatives cut by 1% from 1 Apr 2024 (about Rs 130 crore a year); no
  rate printed. The per-slab circular NSE/FA/61137 was not readable from this session (the fetch was not permitted),
  so no value is entered for 1 Apr - 30 Sep 2024 (flagged in the backtest; at most about 1% of this charge).
* **Dividend purpose texts [Verified, store].** market-data head 4f9cccb (11 Dec 2026): 658 NSE DIVIDEND rows in the
  live store manifest; 25 were unread by the old amount pattern - 8 equity rows in the `Rs - <n> Per Share` / `Per Sh`
  forms (360ONE 2022-06-01 Rs 20, ALKEM 2022-02-10 Rs 30, ANURAS 2025-07-21 Rs 0.75, APOLLOHOSP 2026-02-16 and
  2026-08-14 Rs 10, AXISBANK 2025-07-04 Re 1, BSE 2023-08-04 Rs 12, MAHABANK 2026-06-05 Rs 1.20; now read) and 17 REIT /
  InvIT `Per Unit` distributions (BAGMANE, BIRET; left unread on purpose). No previously read amount changed.
* **Past-members commit subject [Verified, code].** `past_members.yml` already wrote "... ($PARENT_TAG)" =
  "(VERIFIED-OK)" when the parent head was verified, so the health check's VERIFIED-OK test still passed after a
  past-members push; the finding's PROBLEM case needs an unverified parent. The real weekday costs: the shared
  market-data concurrency group (up to 350 minutes) and the moved head commit time, which
  `schedule_guard.evening_already_ran` compares with (a later evening dispatch on the same session would run again).

### 16.2 Final 6D.2 re-run with dividends (11 Dec 2026, 22:00 IST)

* **Inputs [Verified].** Code `main` 8356ac0 (B2 + Audit A fixes); store = branch market-data 07f151e (live files
  VERIFIED-OK, dividend rows for 500/500 live symbols; past members' dividend refresh, run 48824150296); same W4
  config (`--grid full`, window 2022-12-16..2026-12-08, committed benchmark files). Report
  `backtest_2026-12-08_8000129623_8356ac04.json` (report_sha256 54756a20...) with its evidence and 1,000 placebo runs
  on branch `backtest-log`, commit fd5e0ba.
* **Result.** Verdict FAIL on C1, C2, C3. Model 10.97%/yr after tax (pre-tax 11.45%), max drawdown -26.36%, 204
  buys; NIFTY 50 TRI 10.45%, Momentum 30 TRI 12.57%, Quality 30 TRI 11.04%, 50/50 blend 11.96% (-26.86%); index-fund
  shadow NOT_COMPUTED. Dividends: Rs 68,164 credited (117 credits, before slab tax), `DIVIDENDS_NOT_INCLUDED` 0
  (was 112), no unparsed amount.
* **Change, by cause.** vs the first B2 re-run (9.85%): dividends +1.12 pt (same store and code with the dividend
  rows emptied: 9.85%); Audit A's dated exchange charge and the other fixes -0.00 pt (costs Rs 58,391 vs Rs 56,670).
  vs W4 (9.22%): +1.75 pt = dividends +1.12, T-bill cash history +0.69, surveillance no-buy +0.07, membership releases
  -0.01, W4-store data and tax-basis changes -0.12 (section 16 above).
* **Evidence.** Mean monthly excess vs NIFTY 50 TRI +0.87%/yr; t-statistic 0.13 (3.0 needed); deflated Sharpe 0.19
  (370 trials; per-month excess Sharpe 0.018 vs luck threshold 0.148); placebo percentile 26.7 (placebo median CAGR
  13.62%); 90% block-bootstrap range of the yearly excess -7.58% .. +11.43%; per year 2023 +18.9%, 2024 +7.6%,
  2025 -21.5%, 2026 +0.5% (Dec 2022 -1.2%); minimum track record infinite. Label: Insufficient history. Tier
  PROVISIONAL_LT_10Y_NOT_PASSED (3.98 years). **Switch-on test 1: NOT MET** - beats NIFTY 50 TRI yes (10.97% vs
  10.45%); beats the blend no (vs 11.96%); drawdown -26.36% within -31.86% yes; tier not passed.

### 16.3 Independent audit of the 6D.2 report (11 Dec 2026)

* **Inputs [Verified].** Report file from `backtest-log` fd5e0ba (file sha256 5b644d0b..., its own `report_sha256`
  field 54756a20...); costs file from commit 8356ac0 (sha256 474d46c2...); store `market-data` 07f151e.
* **Re-run [Verified].** `python engine/backtest.py --store .data/market-data --out <dir> --grid full --end
  2026-12-08` at commit 8356ac0: 53 s, `inputs_sha256` 8000129623de... (identical), post-tax CAGR default
  0.10968355, low-vol 0.11228698, news 0.11295736 (identical), failed criteria [1, 2, 3]. A run without `--end`
  uses the store's last session (2026-12-11) and gives 10.98% - not the same window.
* **Auditor script.** AUDIT_CONFIRMED, independent verdict FAIL, 0 findings, real money false.
* **Dividend slab-tax sensitivity [Computed by the audit].** Final post-tax value less dividends x (slab x 1.04):
  10.90% / 10.71% / 10.57% a year at the 5% / 20% / 30% slab (3.978 years). Ignores the interest lost on the tax.

## 17. Facts for the 14 points of 28 Dec 2026 (register D213-D227)

Read on 28 Dec 2026 (IST). Nothing here is a decision; the decisions are in the register.

**Quality data for companies outside the 500**
* NSE's four quality lists in use (from the Nifty 500, 200, Midcap 150 and Smallcap 250) choose only from inside the 500. They cannot score any other company.
* NSE, page "Integrated Filing" (nseindia.in, quarter to 30 Sep 2026): 4,674 filings of 2,409 companies. The table has no figures, only a file per filing; quarters go back to
  31 Dec 2022. NSE's terms forbid automated collection, so no program downloads these files. The debt/equity ratio inside one checked file was wrong (0.0006 against 0.055 worked out from its own balance sheet).
* mcapital.in, one file "one row per company" (branch `data/mcapital-statements-7rj2mp`): 4,715 rows, 21 of them doubles, 1,938 without an NSE symbol. All 500 of our list and
  2,356 of the 2,409 NSE symbols are in it.

| What the file holds | Companies |
|---|---|
| profit, equity and debt for every March 2021 to 2025 | 2,118 |
| profit, equity and debt for March 2025 | 2,322 |
| profit for March 2026 (rows with an NSE symbol) | 2,721 |
| equity and debt for March 2026 and September 2026 | almost none |

* Check against the companies' own published results, March 2025: 27 of 28 agree (largest gap 2.4%); 2 more were not found; March 2022 and 2023 were not checked. After a merger the older years are
  restated. Debt for March 2020 and 2021 differs in about half of the sample, mostly because loan parts due within a year were then filed elsewhere [inferred]. The label "consolidated" was wrong for 5 companies of the sample.
* Lenders: the file uses "Borrowing" for them and gives no debt/equity [about 145 companies]. The file has no industry column.
* Companies that have left the market are probably missing [inferred], so a past test on this file looks a little too good.
* The site allows research and education use and asks for credit when its data is shared.

**Prices and size**
* NSE's daily price service gives five years, from 27 Dec 2021, not adjusted for splits and bonuses. How many of the 2,400 companies have all five years was not counted.
* About 20 calls for five years of one company, 41 calls in 22 seconds measured on 16 Dec 2026: about 38,000 calls and about 6 hours for about 1,900 companies [Low - one measurement].
* Price store: 28.7 MB for 500 companies, about 140 MB for 2,400 [scaled]. `latest.json`: 2.1 MB for 500, about 6 to 7 MB for 2,400 [scaled]; ceiling in the validator 5.0 MB.
* Traded value: the lowest 10% of the 500 lie below about Rs 25.9 crore a day; the smallest of the 500 trades about Rs 8.8 crore a day.

**Newspapers**
* Financial Express e-paper, Delhi edition of 28 Dec 2026: free, no sign-in, 22 pages, file made at 03:41 IST, print sharp, text cannot be copied (garbled). One day only; the site's terms were not read.
* News services with an account: none is used (D214).
