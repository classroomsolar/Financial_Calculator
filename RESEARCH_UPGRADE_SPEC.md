# RESEARCH_UPGRADE_SPEC.md - research findings and accepted decisions

Status: research round 1 completed 6 Dec 2026 and accepted the same day. Rounds 2 and 3
(7 Dec 2026: no-subscription pipeline; system design and borrowed ideas) are in sections
11 and 12; the decisions taken from them are D2-D30 in PROJECT_MASTER.md section 10.
Where a later round changed a round-1 decision, the round-1 text below is marked
"Amended 7 Dec". Sir's decisions of 8 Dec 2026 (no paid API or paid data tool; Screener
dropped; newspaper reader = Claude scheduled task; Drive under his own login) are marked
"Amended 8 Dec 2026"; the older text is kept as history. Step 3 (8 Dec 2026, evening):
Sir's decisions after the fundamentals probe (quality = NSE Indices quality lists; pledge
not a required input) are marked "amended 8 Dec 2026, Sir's yes"; build choices taken from
them are marked "design choice 8 Dec 2026, backtest tests it". 9 Dec 2026: Step 4 backtest
merged (build choices B1-B8 in section 4, "design choice 9 Dec 2026, Step 4"); Sir's
decisions of 9 Dec 2026 (new daily timeline, algo trading engine, D13 reworded) are marked
"Sir's decision 9 Dec 2026"; build plan = workstreams W0-W14 in PROJECT_MASTER.md section 7.
Each claim is tagged [Verified] (primary source), [Secondary] or [Assumption]. Open items
Sir chose to leave are listed at the end and do not block work.

## 0. Original brief (Sir)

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

* Data (Amended 7 Dec): the archive files turned out to be BLOCKED from GitHub (section 2.0);
  the daily job uses the NSE official MCP endpoint and AMFI/MFapi.in. Do not call the live `www.nseindia.com/api/` or Yahoo Finance from GitHub
  Actions. They return 403/429 to cloud IPs and NSE's robots.txt disallows `/api/`.
* Strategy: index funds via SIP are the core. The stock model is a capped satellite (at most
  10-20% of equity). It should get real money only after it beats the Nifty 50 TRI after costs
  and taxes in an honest backtest (research view; D13 reworded 9 Dec 2026: the backtest and
  audit are a quality score Sir reads, and Sir decides his own real-money amounts).
* Model: 50% Quality / 50% volatility-adjusted Momentum. News becomes a veto with 0% weight.
  (Amended 8 Dec 2026, Sir's yes: the quality half is the NSE Indices quality-list score, and
  both halves are percentile ranks; section 3.)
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
| Business Standard RSS | **BLOCKED** (HTTP 403) | Not usable from the cloud job. Claude's own fetcher can read it, but it is no longer used: the 10:30 digest that read it is retired and its BS RSS part dropped (Sir's decision 9 Dec 2026; the reader task reads the BS paper) |
| Engine tests on GitHub's Python 3.11 | 97 passed (needs `pip install pytest pypdf`) | CI works |

Therefore: prices, indices and corporate actions come from the NSE MCP endpoint. Fund NAVs
come from AMFI, with MFapi as backup. News and filings are read on the Claude side by the
07:45 digest, not by the cron (amended 9 Dec 2026, Sir's decision: both are read by the one
Claude task "India 09:30 newspaper reader + filings scan"; the digest is retired). NSE's terms for the MCP: "for information and learning", not
for real-time trading, investment advice or commercial products. This personal research use
stays within that. Re-run the probe (Actions -> probe-sources -> Run workflow) whenever a
source starts failing.

Amended 8 Dec 2026 (probe runs from the draft Step 2 pull requests, 7 Dec 2026; nothing merged
yet): SEBI RSS, RBI press releases RSS and IBBI public announcements answered in 4 of 4 runs
and are the enabled official red-flag sources (D20); NSE RSS failed in 4 of 4 runs and stays
disabled; niftyindices.com constituent CSVs answered (HTTP 200) and are a cron source (AD13).
News is no longer read by the digest in the target design: the Claude scheduled newspaper
reader writes facts to branch `news-facts`, which the morning run reads. **Amended 9 Dec 2026
(Sir's decision):** the reader runs at 09:30 IST and dispatches the morning run (~10:30-10:40
IST). **Amended 9 Dec 2026 again (Sir's decision, D30):** one Claude scheduled task only,
"India 09:30 newspaper reader + filings scan": its filings sub-agent web-fetches the NSE filings
RSS feeds and publishes the filing red flags as facts to branch `filings-facts` (with
`engine/news/filings_mode.py`) before it dispatches the morning run; the 10:30 market digest is
retired (PROJECT_MASTER.md section 6).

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
VERIFY by Sir; the connector is not used again).

**NSE Indices quality lists (amended 8 Dec 2026, Sir's yes; [Verified]: GitHub run
47993552449, attempts 1 and 2, all 7 lists HTTP 200 with identical sha256):** Nifty500
Quality 50 (50 rows), NIFTY200 Quality 30 (30), Nifty Midcap150 Quality 50 (50), Nifty
Smallcap250 Quality 50 (50) and the parent lists Nifty 200 (200), Nifty Midcap 150 (150) and
Nifty Smallcap 250 (250), from `https://www.niftyindices.com/IndexConstituent/...` (URLs taken
from each index's own page; `engine/config/quality_lists.json`). Stored as exact bytes in
`engine/config/quality_lists/2026-12-08/` with `manifest.json` (sha256, rows,
`retrieved_at_ist`, `github_run_id`, `effective_from` 2026-12-08). The quality indices are
reconstituted semi-annually (June and December per the index pages).

**News RSS probe, 9 Dec 2026 (Sir's instruction: the daily news from ET, Mint, CNBC-TV18,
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


| Data need | Primary (cron-safe) | Fallback | Works from GitHub Actions? |
|---|---|---|---|
| EOD stock prices | NSE UDiFF bhavcopy `nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip` (from Jan 2024) | `sec_bhavdata_full_DDMMYYYY.csv` (same host; seen back to 2020); legacy `cmDDMONYYYYbhav.csv.zip` (until Jul 2024) for history | Yes [Secondary] |
| Index levels | `nsearchives.nseindia.com/content/indices/ind_close_all_DDMMYYYY.csv` (amended 7 Dec: blocked from GitHub) | niftyindices.com historical data (TRI and price; W3.3, 9 Dec 2026: GitHub job first, then Claude in Chrome on Sir's PC, then Sir's manual download) | Archive: No; niftyindices: to be probed in W3.3 |
| Company filings / red flags | NSE RSS on the archive host: `content/RSS/Online_announcements.xml`, `Financial_Results.xml`, `Corporate_action.xml`, `Board_Meetings.xml`, `Shareholding_Pattern.xml`, `Sast_ReasonForEncumbrance.xml` (pledge), `InsiderTrading.xml` | Manual check on nseindia.com | Same host as bhavcopy; not yet tested from a runner [Verified list: nseindia.in/static/rss-feed] |
| Corporate actions | Detect jumps in bhavcopy + `Corporate_action.xml`; confirm by human review (existing `corporate_actions.py`) | jugaad-data on a laptop | Detection yes |
| Index constituents | niftyindices.com constituent CSV, archived at each semi-annual review into the repo | Rebuild "top 200 by value traded" from bhavcopy | Store snapshots in repo |
| Fundamentals (ROE, ROCE, OCF, D/E, PE history) | Annual reports / results (manual), Screener export with Sir's own login, for personal use. **Amended 8 Dec 2026: Screener dropped (its export is paid). Step 3A probe: no free official source reachable from GitHub (section 2.0); quality = NSE Indices quality lists instead (amended 8 Dec 2026, Sir's yes)** | none free from the cloud | No |
| Quality (model input since 8 Dec 2026) | niftyindices.com quality-list and parent-list constituent CSVs, dated snapshot with manifest | - | **Yes** (section 2.0) |
| Promoter pledge | Shareholding pattern / encumbrance filings. **Amended 8 Dec 2026, Sir's yes: not a required input; a reported pledge rise is the `pledge_increase` red flag** | - | No (nsearchives blocked); red flags from SEBI/RBI/IBBI and the papers |
| MF NAV | AMFI `NAVAll.txt` | MFapi.in `/latest` | Yes |
| MF NAV history | MFapi.in `/mf/{code}` | AMFI NAV history | Yes |
| News headlines | **Amended 9 Dec 2026 (D32):** the 13 feeds in `engine/config/news_feeds.json` (ET, Mint, CNBC-TV18, Moneycontrol, BusinessLine, FT direct; BS and FE via Google News site search). Was: Business Standard RSS (403 from GitHub) | Newspaper facts from the 09:30 reader (D17) | **Yes** (probe 9 Dec 2026, section 2.0) | BS: not yet tested from a runner |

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
  6 Dec 2026 (site blocked). Their articles and e-papers come in by Sir pasting them.

Traps:

1. Holiday trap: always check the trade date inside the file, not just the file name.
   `sources.nse_mcp.expected_session` (used by `engine/ops/schedule_guard.py` and the freshness check) gives the session date to check.
2. History gap: UDiFF starts in Jan 2024. A 3-5-year backtest needs the legacy or
   `sec_bhavdata_full` parser.
3. GitHub disables schedules after 60 days without activity in PUBLIC repos only
   [Verified: GitHub Docs]. The repo is private, so this does not apply.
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

Decisions (accepted):

| Part | Old target | New rule |
|---|---|---|
| Quality block | 50%: ROE, ROCE, OCF/PAT, D/E, 0% pledge, PE vs 5-year median | 50%: z-scores of ROE, ROCE, OCF/PAT, D/E (lower better), PE vs own 5-year median (lower better, optional). Pledge is a hard gate (Sir's 0%; NSE uses 20%). Completeness gate: at least 80% of quality inputs. **Superseded 8 Dec 2026 (Sir's yes): quality = NSE Indices quality lists, below; no peer-group fundamentals model is live.** |
| Momentum block | 40% | 50% by default: NSE-style 6M and 12M return divided by volatility, z-scored, averaged 50/50. The stock must be above its own 200-EMA to be a BUY. |
| News | 10% score | 0% weight. Veto only: auditor resignation, qualified opinion, SEBI/ED order, default/downgrade, pledge increase, insolvency and similar events block a BUY and trigger a review. Amended 7 Dec: the newspapers are read in full every day; expert stock calls may earn a capped rank tilt only through the scorecard gate (D18); market/sector views are reasons, never a BUY on their own (D19); a CONFIRMED red flag is a sell (D20). |
| Regime | NIFTY 50 200-EMA gate | "No new BUY" when NIFTY 50 is below its 200-EMA or the data is missing. No forced sells. |
| Labels | Score >=75 BUY, 55-74 HOLD, <55 AVOID | Rank in the universe: top 20 BUY, 21-40 HOLD, below 40 AVOID. Amended 7 Dec: universe = Nifty 500 minus the bottom 10% by 6-month average traded value (D12). |
| Variants allowed in the backtest | - | Exactly three: 50Q/50M (default), 50Q/40M/10 low-vol, 50Q/40M/10 news. Report all three. |
| Old 50/25/25 | definition unknown | Assumed to be 50 fundamentals / 25 momentum / 25 news. Superseded. |

Implemented 6 Dec 2026: `engine/scoring.py` (`rank_universe`, `regime_state`, `WEIGHT_VARIANTS`)
with tests in `engine/tests/test_scoring_costs_tax.py`.

**Amended 8 Dec 2026, Sir's yes - quality half = NSE Indices quality lists** (supersedes the
quality-block row above, the D16 lender block and the pledge hard gate):
* `quality_score` = quality lists the stock belongs to / applicable quality lists (0 to 1).
  Applicable: Nifty500 Quality 50 for every stock; NIFTY200 Quality 30 if the stock is in the
  Nifty 200; Midcap150 Quality 50 if in the Midcap 150; Smallcap250 Quality 50 if in the
  Smallcap 250. Lenders and insurers are scored the same way (`engine/quality_lists.py`;
  `model.json` `quality_source` = `nse_quality_lists`).
* No 80%-completeness gate and no known-pledge gate. A supplied pledge above `max_pledge_pct`
  (0%, Sir's rule) still gives AVOID; otherwise pledge acts only through the `pledge_increase` red flag (D20).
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
after Sir's own costs and taxes, buy the index fund instead.

## 4. Backtest design (`engine/backtest.py`, built: Step 4 merged 9 Dec 2026)

**Status 9 Dec 2026.** Built and merged (`engine/backtest.py`, `engine/index_history.py`,
`engine/config/backtest.json`, `engine/config/index_membership_history.json`; report contract
1.1). First real report on the no-deploy branch `backtest-log` (commit 69ccd3f, engine
f5a2065b): **verdict FAIL only because the benchmarks are missing** (fail-closed, flag
`BENCHMARKS_MISSING`). It is re-run in W4 after the W3 data fixes below; then the Step 5 audit
(india-backtest-auditor, fresh chat) gives a quality score shown on the Performance page (D13
reworded 9 Dec 2026).

**Build choices B1-B8 (design choice 9 Dec 2026, Step 4; full text PROJECT_MASTER.md section
10):** B1 a quality list counts only from its launch date; B2 grid sizing 1/N, sector cap
floor(0.25N), tax-aware delay band [hold+1, hold+10]; B3 semi-annual check = the last weekly
check of March and September; B4 cash yield and risk-free rate point-in-time from costs_tax.json (first sourced entry RBI 91-day T-bill 5.5199%, 30 Sep 2026; 0 before it, W3.5);
B5 ranks 201-500 use the 101-200 slippage rate; B6 the last, partial FY's tax is accrued at the
end date; B7 tax is paid even if cash goes negative, and reported; B8 fixed verdict basis
(post-tax default 50Q/50M, point-in-time quality, percentile, weekly check, regime on).

**Execution variant T+1 VWAP (Sir's decision 9 Dec 2026; added in W4):** next to the default
"trade at the T+1 open", a variant buys and sells at the T+1 VWAP, where VWAP = traded_value /
volume from the raw store. It models Sir placing his orders during the day from the ~10:40 list.

**Data fixes before the W4 re-run (W3, 9 Dec 2026; numbers from the first report):**
* W3.1 price gaps: 99 symbols miss 3,963 bars (NTPC, PFC, RECLTD, IRFC, HUDCO, BRITANNIA,
  M&MFIN miss 225-402 each). Find why, re-fetch, and add a coverage check to market_data (a gap
  above 5 sessions is red in the log); show how many live-ranked stocks the S4 gap gate excludes
  before and after. **Done 9 Dec 2026 (W3a):** cause = MCP series collision (bond/NCD or T0 row
  instead of EQ); not re-fetchable; coverage check built; gate excludes 2 (IDEA, M&MFIN) before and
  after.
* (Done 9 Dec 2026, W3b: 184 past members fetched - OK 169, PARTIAL 15, NOT_IN_MCP 0; benchmarks TRI + NIFTY 50 price from niftyindices.com in engine/config/benchmarks/; intraday cm-market MCP reachable from GitHub in market hours.)
* W3.2 survivorship: fetch history for the 184 past Nifty 500 members listed in the report
  (`survivorship.fetch_list_for_follow_up_job`) with the NSE MCP `get_stock_history` into
  `market-data` `past_members/`; record which ones NSE MCP lacks.
* W3.3 benchmarks: NIFTY 50 TRI, NIFTY200 MOMENTUM 30 TRI and NIFTY200 QUALITY 30 TRI from
  01-Dec-2021, and NIFTY 50 price from 01-Jan-2021 (for the regime before 2024-10-07, where the
  store's index history starts), all from niftyindices.com (NSE Indices Ltd), saved with a
  manifest (sha256, source URL, retrieved_at) in `engine/config/benchmarks/`.
* W3.4 (done 9 Dec 2026): all 10 demergers excluded +-20 sessions (the MCP gives no ratio, factor
  1.0); W3.5 (done): RBI 91-day T-bill cut-off YTM 5.5199% (press release 2026-2027/1218, 30 Sep 2026)
  as the first dated entry in `costs_tax.json`, used point-in-time (PROJECT_MASTER B4).

**Algo strategies (W5, Sir's decision 9 Dec 2026).** Each algo strategy (section 2 of
PROJECT_MASTER.md) is backtested **as a strategy**, not only as an event study: 5-year store,
point-in-time, past members once W3.2 is done, next-open and T+1 VWAP fills, costs and tax;
CAGR, max drawdown, win rate, average win/loss, profit factor, expectancy per trade, trades
per year, exposure, vs Nifty 500, and the last-12-months result, stored in
`engine/config/algo_stats.json` with the run date. Only a strategy with a measured edge
(positive expectancy after costs, enough trades, acceptable drawdown, still positive in the
last 12 months) gives ACTIVE signals; the others are "information only".

**Original design (7-8 Dec 2026; still the specification):**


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

Use of the verdict (D13 reworded 9 Dec 2026, Sir's decision): the verdict, the auditor's
result and the live rehearsal are a quality score Sir reads on the Performance page, not a lock
on his own decisions; Sir decides his own real-money amounts. The planner's suggestion stays:
start with 25% of the amount he assigns, the rest in a Nifty 50 index fund, add 25% a quarter
while live results stay inside the backtest range. Was (7 Dec): real money only after an
auditor-confirmed PASS and one clean live rehearsal.

**W4 re-run (9 Dec 2026):** with real NIFTY 50 history, past members, TRI benchmarks and cash yield, the 50/50
quality-momentum model made 9.22%/yr after tax vs NIFTY 50 TRI 10.45% over 2022-12-16..2026-12-08: verdict FAIL
(C1-C3); 0 of 54 regime-on grid cells pass C1-C4. Honest reading: in this window the model did not beat a NIFTY 50
index fund after tax; the index-fund core (principle 1) stays the default (PROJECT_MASTER section 10, W4).

**Algo strategies (W5, 9 Dec 2026):** each of 17 traditional strategies is backtested as a strategy on the
5-year store, point-in-time with past members, regime gate on, next-open and T+1 VWAP fills, costs and tax, cash yield,
vs NIFTY 50 TRI (`engine/algo/algo_backtest.py`, results `engine/config/algo_stats.json`). Only strategies passing the
fixed activation rule (PROJECT_MASTER section 10, W5 choices) give ACTIVE signals; five years is about one cycle, so
ACTIVE means "no obvious flaw after costs", not proof.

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
  4. Satellite (at most 10-20% of equity, after a backtest pass in the research view; Sir
     decides, D13 reworded 9 Dec 2026): max 5% per stock,
     20 stocks; no F&O, leverage or intraday.
  5. Rebalance yearly, or when any asset is more than 5 points off target, using new SIP money
     first.
  6. March tax housekeeping: harvest up to Rs 1.25 lakh of LTCG and any losses where gains
     exist, and file the ITR on time.

## 8. Recommended changes - status (updated 9 Dec 2026; build plan = workstreams W0-W14 in PROJECT_MASTER.md section 7)

| Change | Status |
|---|---|
| Cost/tax constants with dates and sources (`engine/config/costs_tax.json`) | DONE |
| `engine/costs_tax.py`: trade cost, holding period, FY tax ledger, harvest value | DONE, tested |
| `engine/scoring.py`: 50Q/50M rank model, gates, news veto, regime no-new-buys; quality half = NSE Indices quality lists (the D16 bank/NBFC peer-group block is inactive legacy code) | DONE, tested |
| `engine/run_daily.py` + `daily_run.yml` writing `latest.json` | DONE 7 Dec 2026; first real run 9 Dec 2026 (07:04 IST, schema 2.1 on `main`); still on the old 07:30 / 23:30 crons until W2 (evening run on `workflow_run`, morning run dispatched by the reader + 10:45 IST backup cron) |
| CI on every push + live check on pull requests | DONE 7 Dec 2026 |
| Fundamentals files + validator (`engine/fundamentals.py`) | Engine DONE; Step 3A probe: no free official source reachable from GitHub, files stay header-only (legacy path) |
| Quality half from NSE Indices quality lists (`engine/quality_lists.py`, dated snapshot) | DONE 8 Dec 2026 (PR #10); weekly refresh by market_data built in Step 4A, merged 9 Dec 2026 (W1) |
| NSE holiday calendar 2026 | DONE, verified against NSE circulars and NSE trading days |
| Nifty 500 universe, industry map, 5-year price store, liquidity screen | DONE Step 2A (PR #6, merged 8 Dec 2026); price gaps: cause found 9 Dec 2026 (MCP returns a bond/T0 row instead of EQ on some dates; 106 symbols / 5,313 store sessions); not re-fetchable from GitHub; gated, flagged in the backtest, RED coverage check (PROJECT_MASTER W3a notes) |
| Newspaper reader (Claude scheduled task "India 09:30 newspaper reader", renamed "India 09:30 newspaper reader + filings scan" 9 Dec 2026 - the only Claude task, also publishes NSE-filing facts to `filings-facts`, independent verify step per part (D30, D31); mode `claude_session`, Drive connector, whole paper) | DONE in code Step 2B (PR #7); first real run 9 Dec 2026 (all 4 papers MISSING: no PDFs by 07:00); moved to 09:30 with full parallel read, no time box, magazines (Sir's decision 9 Dec 2026; code in W6.0); text route for Drive files over 10 MB built 9 Dec 2026 (branch `news-text-route`; paper PARTIAL, page = text section) |
| Website v4 with "i" help and Learn | DONE Step 2C (PR #8, merged 8 Dec 2026); reads 2.1 codes (PR #13) |
| Official red-flag readers + SUSPECTED/CONFIRMED rules (D20 amended 8 Dec 2026) | DONE Step 2D (PR #5, merged 8 Dec 2026) |
| Decision engine: sell rules, expert scorecard, paper ledger, latest.json 2.1, percentile ranks | DONE Step 3B (PR #11); `695 passed, 1 skipped` on `main` 6b46663 (9 Dec 2026); ledger orders in the evening run and `actions_valid_from` PRE_OPEN / MARKET_HOURS / AFTER_CLOSE in W1 |
| `engine/backtest.py` per section 4 | DONE Step 4 (merged 9 Dec 2026); first report FAIL only for missing benchmarks; benchmarks, past members (184) and T+1 VWAP variant in W3/W4 |
| Independent backtest audit | Skill DONE; runs in W4 (old Step 5); result shown as a quality score |
| Algo trading engine (`engine/algo/`, strategies backtested as strategies) | TARGET W5 |
| Today's list (`todays_list`) and browser order tickets | TARGET W7, W8 |
| 10:30 AM market digest (Claude scheduled task, renamed from 7:45 on 9 Dec 2026) | **RETIRED 9 Dec 2026** (Sir's decision, D30): its NSE-filing red flags are published as facts to `filings-facts` by the 09:30 reader task's filings step (code W6, merged 9 Dec 2026); its BS RSS part is dropped |
| March tax year-end checklist | DONE as a skill |

## 9. Open items (do not block the build)

* Data-ready time of NSE end-of-day data (18:00 IST assumed; VERIFY with a timed connector check).
* Point-in-time Nifty 500 membership history: rebuilt in Step 4 from NSE Indices press releases
  (`engine/index_history.py`); prices for the 184 past members that left the index are W3.2
  (until then the report flags `SURVIVORSHIP_PARTIAL`).
* Which official red-flag sources answer from GitHub (Step 2D probe). Answered 8 Dec 2026:
  SEBI RSS, RBI press releases RSS, IBBI public announcements yes; NSE RSS no.
* Which free official sources give fundamentals and the bank/NBFC fields (Step 3 probe;
  VERIFY). Amended 8 Dec 2026: replaces "whether Sir's Screener export carries every
  bank/NBFC field". Answered 8 Dec 2026: none is reachable from GitHub; quality = NSE Indices
  quality lists (section 3).
* Point-in-time quality-list membership: answered in Step 4 (rebuilt from press releases; a
  list counts only from its launch date, B1).
* Percentile vs zscore ranks, and the all-members top 20 (non-member ceiling about 0.69):
  reported in the W4 re-run.
* Which job refreshes the quality-list snapshot after each reconstitution: the weekly
  market_data refresh in Step 4A (merged in W1); stale after 7 months = no new buys.
* Benchmarks (TRI) and NIFTY 50 price history from niftyindices.com: W3.3.
* Free, allowed intraday or live NSE prices for GitHub Actions: W3.6 probe; until proven, algo
  strategies use daily bars only.
* The 12 nbfc and 7 other_financial lender types from the one Firecrawl read of the RBI NBFC
  XLSX: Sir confirms in a browser (VERIFY).
* Reader accuracy on Sir's real papers (measured in Step 2B and Step 6).
* PPF rate for Jan-Mar 2027 (check on 1 Jan 2027); NSE 2027 holiday list when published.
* Primary text of the new Income-tax Act sections; NPS, debt-fund and arbitrage-fund rules.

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
* Conclusion taken (D17, AD14): an AI reader called through an API from GitHub Actions. It is
  not a chat subscription; the cron calls it directly. Sir decides his own subscription.
  **Amended 8 Dec 2026 (Sir's yes):** no AI API and no paid API. The reader is a Claude
  scheduled task on Sir's existing plan (weekdays 07:00 IST, mode `claude_session`,
  permanent); `engine/news/session_mode.py` enforces the schema, copy check, resolver and PDF
  deletion and publishes only facts to branch `news-facts`, which the morning run reads. So
  the cron never calls an AI; it only reads the facts file (PROJECT_MASTER.md D17, AD14).
  **Amended 9 Dec 2026 (Sir's decision):** the task runs at 09:30 IST ("India 09:30 newspaper
  reader"), reads every page with no time box, and dispatches the morning run itself.
  **Text route (9 Dec 2026, Sir's direction):** the Drive connector refuses downloads over 10 MB
  and every paper is 15-52 MB, so the task reads such a file through the connector's plain-text
  export (`read_file_content`; no page markers, no images) saved as `<name>.pdf.txt` under `/tmp`.
  `session_mode.py` splits it into text sections of about 12000 characters numbered like pages;
  the paper is PARTIAL at best, `page` means the text section, and pictures/charts are not read
  (PROJECT_MASTER.md section 10).
* PDF handling: scanned pages need OCR; multi-column pages need column-aware reading. Sending
  the PDF pages to an AI that accepts PDF input avoids most of this.
* NSE's MCP endpoint has no announcements, shareholding or pledge tools; NSE filings RSS and
  archive files are blocked from GitHub. Red flags therefore need another official source
  reachable from GitHub (SEBI feeds to be probed in Step 2D) plus the newspapers.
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
* Drive access: a service account with read-only scope, folder shared as Viewer (AD15).
  **Amended 8 Dec 2026 (Sir's yes):** no service account; the scheduled reader task reads the
  folder through the Claude Google Drive connector under Sir's own login (AD15).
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
* Fundamentals: no free clean API; Screener has no API and its terms allow personal viewing,
  so a manual quarterly export by Sir is the lawful simple route (D3).
  **Amended 8 Dec 2026 (Sir's yes):** Screener is dropped (its export is paid). Fundamentals
  and quality data come from free official sources, chosen and probed in Step 3 (VERIFY);
  missing fields stay INSUFFICIENT_DATA, never guessed (D3). **Amended again 8 Dec 2026
  (Sir's yes):** the Step 3A probe found none reachable from GitHub; the quality half uses the
  NSE Indices quality lists (section 3), the NSE screen this round already borrowed from.
* Website: Today, My Portfolio, Rankings, Stock detail, Experts & Market, Performance vs index
  fund, Learn; one glossary file drives the "i" popovers; a test fails the build if any item
  lacks help text.
* Honest limits: momentum has losing years (NSE names 2008 and 2018); five years of history
  is about one cycle, so the backtest is a "no obvious flaw" test, not proof; if the strategy
  trails a Nifty 50 index fund after tax over a rolling 12-24 months, the website says so.
