# Financial_Calculator - Project Master

Owner: Sir (Jay). Last consolidated: 7 Dec 2026 (IST), plan rewritten the same evening;
decisions amended 8 Dec 2026 after the Step 2 reviews (D3, D8, D14, D17, D20, D30, AD7,
AD10, AD13-AD15; each marked "amended 8 Dec 2026, Sir's yes"). Project importance: 10/10.

This is one of the two master documents for the repo:

* **PROJECT_MASTER.md** (this file): what the project is, how it is built, what exists, what
  is next, how it is verified, the decisions, the privacy rules and the history.
* **RESEARCH_UPGRADE_SPEC.md**: the research findings and accepted decisions on data
  sources, the scoring model, the backtest design, tax and costs.

Two other files are short pointers only: `README.md` (the GitHub landing page) and `CLAUDE.md`
(read automatically by Claude Code). The 140 requirements, in Sir's own words, live in
`requirements/COMPLETE_REQUIREMENTS_REGISTER.csv`. Section 15 maps every older document to
the section of this file that now holds its content.

---

## 1. Status at a glance (7 Dec 2026, evening IST; updated 8 Dec 2026)

| Area | State |
|---|---|
| Engine (Python, stdlib) | v0.4 modules + `scoring.py` (incl. D16 bank/NBFC peer groups), `costs_tax.py`, Phase 1 data layer (`sources/`, `build_latest.py`, `run_daily.py`, `fundamentals.py`, NSE holiday calendar). **185/185 offline tests pass** on `main` (`python -m pytest -q` from the repo root). |
| Live daily job | `daily_run.yml` runs 07:30 + 23:30 IST and commits `website/data/latest.json`. Last real run 7 Dec 2026 (session 4 Dec, NIFTY 50 RISK_ON). Every stock still shows INSUFFICIENT_DATA: the fundamentals files are header-only and the universe is still the retired 6-stock list (replaced in Step 3). |
| Website | MarketMind UI v3, a single `website/index.html` with **synthetic demo data only**. v4 is Step 2C. Vercel builds `website/` from `main` on every push; SSO protection is on. Vercel Root Directory = `website` (Sir confirmed 8 Dec 2026). |
| Privacy | All personal data purged from the repo and its history (6 Dec 2026). The repo is private. |
| Research | Round 1 accepted 6 Dec 2026; rounds 2 and 3 done 7 Dec 2026 (RESEARCH_UPGRADE_SPEC.md sections 11-12). |
| Plan | **Rewritten 7 Dec 2026** to Sir's vision (section 7): automatic daily system that reads all four newspapers + NSE data and publishes buy/sell actions with reasons. Steps 1-7, built this week. |
| Step 2 (8 Dec) | Four draft pull requests, reviewed by Claude Code, fixes in progress, **none merged**: #5 red flags (2D), #6 data (2A), #7 newspaper reader (2B), #8 website v4 (2C). Each waits for Sir's yes. Sir's decisions of 8 Dec 2026 are recorded in sections 3.2 and 10. |
| Claude tooling | 6 skills, NSE official MCP connectors, a 07:45 IST weekday scheduled digest (interim until Step 7, section 6). Target: a permanent 07:00 IST weekday newspaper reader task (D17 amended 8 Dec 2026); its code is in draft PR #7. |
| Cloud tests (7 Dec) | From GitHub Actions: NSE MCP, AMFI and MFapi work; NSE archive files, NSE filings RSS and Business Standard RSS are BLOCKED (spec section 2.0). Draft PR probes: SEBI RSS, RBI press releases RSS, IBBI public announcements and niftyindices.com constituent lists answer from GitHub; NSE RSS does not. |

## 2. Goal and principles

**Goal:** a private, India-only, daily and auditable decision-support system for Sir's money.
It covers:
* idle cash, FD, PPF, NPS, mutual funds/SIPs and NSE stocks
* a website that each morning, before the 9:15 AM open, says which NSE stocks to buy and
  which to sell, with reasons, from NSE data and the expert views in the four newspapers
  Sir uploads
* a stock model that is trusted with real money only after it proves itself

Principles (from Sir's decisions, October and December 2026):
1. **Index funds by SIP stay the core of Sir's wealth plan, and the stock system is staged in.**
   The planner keeps the core/satellite split as its default (stock model at most 20% of
   equity unless Sir sets another amount in his private profile). Real money goes into the
   stock model only after a backtest PASS confirmed by the independent auditor and one clean
   live rehearsal, starting with 25% of the amount Sir assigns and adding 25% a quarter while
   live results stay inside the backtest range (D13).
2. **No order execution, ever.** Every output is a research label. Sir places every real order
   himself. There is no leverage, F&O, intraday or automatic trading.
3. **Missing data shows as missing.** It is never a guessed number: no BUY with missing
   inputs, and no fabricated prices or holdings.
4. **Private data never reaches a server.** Holdings and personal profile are read in the
   browser only.
5. **Every number has a source and a date.** Costs and tax rates are dated data, not code.
6. **Honest status.** Every feature is labelled planned, built, verified or blocked, and is
   never claimed early.
7. **Sir does not run code.** Claude builds and runs it. The website works in a browser.
8. **Plain language.** Every answer is simple and step by step, with the technical rigour
   kept intact.

## 3. Architecture and decisions

### 3.1 How the pieces fit (target after Step 3; decided 7 Dec 2026, amended 8 Dec 2026, Sir's yes)

Nothing below is live yet: the Step 2 pull requests are drafts (section 1).

```
Sir (phone, before 07:00 IST): uploads FE, ET, Mint, BS PDFs -> his Google Drive folder
        |
        v  07:00 IST weekdays - Claude scheduled task "India 07:00 newspaper reader"
           (mode claude_session, on Sir's existing plan; Google Drive connector under Sir's
           own login; GitHub connector). Reads every page -> market / sector / stock calls /
           company news / red flags / macro. engine/news/session_mode.py checks the schema,
           runs the copy check and the NSE symbol resolver, deletes the PDFs, then publishes
           ONLY the facts files to branch news-facts (never PDFs, never page text).
        |
        v  GitHub Actions (private repo)
   19:00 IST  market_data job: NSE MCP prices -> 5-year raw + adjusted store on branch
              market-data (previous head kept in market-data-prev); niftyindices.com
              (NSE Indices Ltd) constituent lists
   23:30 IST  prices -> ranks -> stop-loss / rank-exit checks -> provisional list
   07:30 IST  reads facts from branch news-facts + official red flags (SEBI RSS, RBI press
              releases RSS, IBBI public announcements) + NSE MCP | AMFI NAVAll | MFapi.in
              -> red-flag levels (D20) -> decision engine -> action list with reasons
              -> validator -> commit website/data/latest.json
        |
        v  Vercel (private, SSO; Root Directory = website; only main deploys) ~08:00 IST
website v4: Today | My Portfolio (holdings read in the browser only) | Planner | Rankings |
            Stock | Experts & Market | Performance | Learn, with an "i" help popup on every item
        |
        v
Sir reads before 09:15 and places any order himself (no order execution, ever)
```

No AI API key, no paid API and no Google service account anywhere in this flow (Sir,
8 Dec 2026).

### 3.2 Architecture decisions

| # | Decision | Why |
|---|---|---|
| AD1 | Core scope first. Other register items are phased, not dropped. | Decision value soonest |
| AD2 | Daily end-of-day pipeline on GitHub Actions in the private repo. No server to run. | Free, auditable; Sir never runs Python |
| AD3 | Zero private data on any server. Holdings stay in the browser; Vercel SSO is the access layer. | Privacy by design |
| AD4 | Python is the source of truth for maths. Browser JS does only private-data maths and must match shared test vectors. | Stops Python/JS drift |
| AD5 | Daily, not hourly. Intraday only with a licensed feed Sir approves. | Free intraday data is not licensed for this use |
| AD6 | AI proposes, code decides. Deterministic code computes every number and every label. The AI reader only extracts what the newspapers say. A separate fresh agent does the independent audits. | Reproducible numbers |
| AD7 (rewritten 7 Dec; amended 8 Dec 2026, Sir's yes) | News = all four newspapers Sir uploads daily (FE, ET, Mint, BS), read in full by the Claude scheduled newspaper reader (AD14; was: an AI reader on GitHub Actions), plus official red-flag sources reachable from GitHub. Only extracted facts and own-words summaries (40 words or fewer, never more than 12 consecutive words of the source) are stored; PDFs are deleted after each run and never committed. Sir is responsible for the source of the PDFs (his own subscriptions). | Sir's plan; copyright: personal use, facts only |
| AD8 | No order execution in this project. | SEBI retail algo framework; Sir's rule |
| AD9 | Evolve the design; v4 reuses v3's tested parts. | Requirement V010 |
| AD10 (amended 8 Dec 2026, Sir's yes) | Data for CI only from the NSE official MCP endpoint, AMFI, MFapi, niftyindices.com (NSE Indices Ltd) constituent lists, newspaper facts on branch `news-facts` (written by the Claude scheduled reader) and official sources proven reachable by a probe (was: also Sir's Drive folder and the AI reader API). No paid API or paid data tool. No yfinance, bfinance, financeindia, nsepython or live `www.nseindia.com/api/`. No BSE. | 403/429 from cloud IPs; robots.txt; Sir: NSE only, no spending |
| AD11 (amended 7 Dec) | Model = 50% quality + 50% volatility-adjusted momentum, rank-based, on Nifty 500 with a liquidity filter. Ranks are checked weekly with a buffer (buy top 20, sell below 40); stop-losses and confirmed red flags act daily. NIFTY 50 below its 200-EMA = no new buys. | NSE factor-index evidence + Sir: no fixed holding period |
| AD12 | Claude replaces Google AI Studio and the ChatGPT automations. | Sir's decision, 6 Dec 2026 |
| AD13 (amended 7 Dec; amended 8 Dec 2026, Sir's yes) | Cron data = NSE official MCP endpoint + AMFI + MFapi + niftyindices.com (NSE Indices Ltd) constituent lists. Newspaper facts come from the Claude scheduled reader through branch `news-facts` (AD14). Red flags come from the official sources enabled after the Step 2D probe: SEBI RSS, RBI press releases RSS, IBBI public announcements (NSE RSS disabled: blocked from GitHub). Was: newspapers read by an automatic reader on GitHub. | Probe 7 Dec: archives, NSE RSS and BS RSS blocked from GitHub; SEBI, RBI, IBBI and niftyindices answer |
| AD14 (7 Dec; amended 8 Dec 2026, Sir's yes) | Newspaper reader = a Claude scheduled task on Sir's existing plan, weekdays 07:00 IST, mode `claude_session`, **permanent**. `engine/news/session_mode.py` enforces the schema, the copy check, the NSE symbol resolver and PDF deletion, and publishes only the facts files to the orphan branch `news-facts`. No AI API key and no paid API. Every extracted item must pass the fixed JSON schema before use; anything unresolved is shown as unresolved, never guessed. Was: an AI API called from GitHub Actions with a key in GitHub Secrets. | Sir: no paid API and no more spending (8 Dec 2026); the reading is done on the plan he already has |
| AD15 (7 Dec; amended 8 Dec 2026, Sir's yes) | Google Drive is read through the Claude Google Drive connector under Sir's own login, inside the scheduled reader task. No service account. Folder general access stays Restricted. Was: a read-only service account with its key in GitHub Secrets. | No key to leak or rotate; the folder was "anyone with the link" |
| AD16 (7 Dec) | Build process: AI sub-agents in this Project's chat, one branch and one pull request each, parallel only on separate files; Claude Code reviews pull requests and only comments; Claude verifies in a fresh copy and pastes the exact test output; Sir approves every merge. | One writer per file; independent review |
| AD17 (7 Dec) | Borrowed designs: NSE Nifty200 Momentum 30 (formula, buffer, liquidity and pledge screens), ai-hedge-fund (kill switch, approval step, append-only paper ledger), FinRobot (schema-validated agent output), FINSABER (signal at close, execution and expert-call pricing at the next open), TipRanks (per-expert scorecard), TradingAgents (separate reader, judge and risk roles; written reason for every decision). | Research round 3 (spec section 12) |

## 4. Repository map - built vs target

```
/                          README.md, CLAUDE.md, PROJECT_MASTER.md, RESEARCH_UPGRADE_SPEC.md, COPYRIGHT.txt, .gitignore
engine/                    Python engine (stdlib only; pypdf only for the parked PDF pipeline)
  cli.py                   portfolio-audit, portfolio-risk-v04, daily-report, indicators, backtest, walk-forward,
                           market-store-audit, nifty-tri-compare, pdf-register / pdf-validate-and-purge / pdf-overdue
  market_engine.py         ema/sma/rsi/atr/macd, indicators, WAIT research gate, position sizing,
                           prototype backtests (trend_200d_atr, quality_valuation_momentum, earnings_event), walk-forward
  nse_pipeline.py          NSE UDiFF bhavcopy download/attest/import; ISIN, series, OHLC and trade-date checks; SHA-256 receipts
  nse_daily.py             daily ingest with 7-day lookback; --fetch opt-in
  market_store.py          immutable SQLite EOD store: import, export, audit
  corporate_actions.py     split/bonus back-adjustment only from a human-reviewed JSON
  benchmark_pipeline.py    genuine NIFTY TRI CSV + manifest, strategy comparison
  backtest_quality_gate.py refuses unreviewed real history
  portfolio_analytics_v04.py  XIRR, TWR, concentration HHI, scenario shocks, MF overlap
  pdf_pipeline.py          parked: licensed-PDF register / validate / local purge
  scoring.py               50Q/50M rank model with gates; quality z-scores within peer groups (non-financials vs
                           banks/NBFCs, D16 accepted); PEER_GROUP_TOO_SMALL below model.json min_peer_group (5)
  fundamentals.py          NEW (WP 1.7): loads + validates both fundamentals files (source, asof, ranges, typos,
                           duplicates; >15 months old = FUNDAMENTALS_STALE); `python engine/fundamentals.py check`
  sources/                 nse_mcp.py (NSE official MCP client: quotes, index/stock history, corporate actions,
                           session-date check, split/bonus adjustment), mf_nav.py (AMFI NAVAll + MFapi fallback),
                           net.py (retries, honest UA; expect_json/validate retries a non-JSON 200 reply),
                           synthetic_mcp.py (SYNTHETIC server for --dry-run/tests)
  build_latest.py          builds latest.json schema 2.0 (regime on 24 months of NIFTY so the 200-EMA settles; stocks
                           cross-checked against NSE bulk quotes, mismatch -> QUOTE_HISTORY_MISMATCH)
  run_daily.py             --dry-run | real run (--out elsewhere never touches website/data/latest.json); validator
                           gates the write; exit 1 FAIL, exit 3 NSE down (old file kept)
  validate_latest_json.py  schema 2.0 + privacy validator (copy of the india-quant-engine skill script)
  news_dedupe.py           headline clustering (copy of the skill script)
  config/watchlist.csv, mf_watchlist.csv, model.json   public run settings (model.json: data_ready_hour_ist,
                           financials_model, min_peer_group)
  config/nse_holidays.json NEW: NSE 2026 CM trading holidays from NSE circulars, status VERIFIED (section 10)
  inputs/fundamentals.csv  sourced quality inputs, one row per stock with source + asof (header only today)
  inputs/fundamentals_financials.csv  NEW: banks/NBFCs - ROA, ROE, GNPA, NNPA, CRAR, pledge, P/B (header only today)
  inputs/red_flags.json    red-flag input read by build_latest (empty; filled from Step 3 by the reader + official sources)
  costs_tax.py             NEW: NSE delivery costs, holding period, FY tax ledger, harvest value
  config/costs_tax.json    NEW: every rate with effective date, source, status
  run_daily.ps1            Windows local runner (offline by default; -FetchNSE opt-in)
  tests/                   185 tests; fixtures/recorded_2026_12_07 = real NSE MCP/AMFI/MFapi replies; samples/ = SYNTHETIC_ONLY fixtures (never market evidence)
website/                   index.html (MarketMind v3, synthetic demo data); data/latest.json written by daily_run.yml
.github/workflows/         daily_run.yml (07:30 + 23:30 IST, log on branch daily-log), ci.yml (every push: pytest +
                           dry run, log on branch ci-log; pull requests also run job live-check: a REAL run into
                           /tmp, never committed, NSE outage = warning), probe_sources.yml (weekly source-health
                           check). All use actions/checkout@v7 and actions/setup-python@v7 (Node 24).
.github/scripts/           probe_nse_mcp.py: minimal NSE MCP client used by the probe (basis for engine/sources/nse_mcp.py)
requirements/              COMPLETE_REQUIREMENTS_REGISTER.csv (140 rows, Sir's wording, verbatim)
```

**TARGET (not built yet; build steps in section 7; items 1-4 are in draft PRs #5-#8, not merged):**
1. Nifty 500 universe, industry map, 5 years of stored prices, liquidity filter (Step 2A; no Screener import, D3 amended 8 Dec 2026)
2. Newspaper reader `engine/news/` (`session_mode.py` for the Claude scheduled task: schema, copy check, resolver, PDF deletion, publish to branch `news-facts`) (Step 2B)
3. Website v4 with "i" help and Learn (Step 2C)
4. Official red-flag readers and confirmation rules `engine/redflags/`, incl. the 2B -> 2D adapter `news_adapter.py` (Step 2D)
5. Decision engine: sell rules, expert scorecard, paper ledger, latest.json 2.1, kill switch; fundamentals from free official sources (Step 3)
6. `engine/backtest.py` (Step 4)
7. `engine/triage.py` (local only) and shared Python/JS triage vectors
8. Manual-file parsers for `sec_bhavdata_full` / legacy `cm..bhav` (only if Step 2A needs history the MCP lacks)
9. Test case list: kept in section 8 (no separate .md file)

Never describe a TARGET item as existing.

## 5. How to run things (Claude runs these; Sir does not need to)

```
python -m pytest -q                                   # all engine tests, from the repo root
python engine/run_daily.py --dry-run                  # offline SYNTHETIC end-to-end run, ends with the validator PASS line
python engine/run_daily.py                            # real run (GitHub Actions only: this sandbox cannot reach NSE/AMFI)
python engine/fundamentals.py check                   # validate both fundamentals files; lists watchlist symbols without a row
cd engine
python cli.py portfolio-audit --portfolio samples/SYNTHETIC_ONLY_portfolio_snapshot.json --output reports/pa.json
python cli.py daily-report    --portfolio samples/SYNTHETIC_ONLY_portfolio_snapshot.json --output reports/dr.json
python cli.py market-store-audit --output reports/market_store_quality.json
python cli.py indicators --csv samples/SYNTHETIC_ONLY_TESTONLY_adjusted.csv --output reports/x.json --synthetic-test
python cli.py backtest --csv samples/SYNTHETIC_ONLY_TESTONLY_adjusted.csv --strategy trend_200d_atr --output reports/x.json --synthetic-test
python cli.py portfolio-risk-v04 --output reports/portfolio_risk_v04.json
```

* `engine/data/` and `engine/reports/` are git-ignored. A real portfolio snapshot, if ever used
  locally, goes in `engine/data/` and is never committed.
* Non-synthetic backtests need `--history-review` (`backtest_quality_gate.py`).
  Synthetic fixtures need `--synthetic-test`.
* Synthetic results must never be quoted as performance.

**NSE bhavcopy (manual or fetched):**
* Source page: https://www.nseindia.com/all-reports, file "CM-UDiFF Common Bhavcopy Final".
* File URL: `https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip`.
* The old CM bhavcopy CSV format was discontinued in July 2024.

```
python nse_pipeline.py attest   --file FILE.zip --date YYYY-MM-DD --reviewed-by "operator" --source-url "<nsearchives URL>"
python nse_pipeline.py download --date YYYY-MM-DD --out data/nse_archives/<file>.zip
python nse_pipeline.py import   --file FILE.zip --date YYYY-MM-DD --store data/nse_raw_unadjusted
python nse_daily.py [--fetch]
```

* `import` rejects a wrong ISIN, duplicate EQ rows, bad OHLC, a wrong date, ZIP-bomb risk,
  altered receipts and contradictory same-date bars.
* A file without a receipt is tagged `USER_SUPPLIED_UNVERIFIED_ORIGIN`.
* An attestation is the operator's statement that the file came from NSE. The SHA-256 only
  detects later changes; it does not prove where the file came from.

**Corporate actions (rule D15, Sir, 7 Dec 2026):**
* **Daily `latest.json`: automatic.** `nse_mcp.adjust_for_corporate_actions` applies NSE's own
  `adjustmentFactor` from `get_corporate_actions` for SPLIT/BONUS events inside the price window
  (1:1 bonus = 0.5, 10->2 split = 0.2, 1-for-10 consolidation = 10). Every applied event is listed in
  the row's `corporate_actions_applied`. A SPLIT/BONUS without a usable factor, or a failed lookup,
  excludes the stock (CORPORATE_ACTIONS_UNVERIFIED). The bulk-quote cross-check
  (QUOTE_HISTORY_MISMATCH) catches a raw series that disagrees with NSE's own close.
* **Backtest history (Step 4, before any real money): human-reviewed only.** The rest of this
  block applies to every series `backtest.py` uses.
* Prices stay unadjusted until a human-reviewed JSON covers the whole date range:
  `{symbol, isin, status: "HUMAN_REVIEWED_APPROVED", covered_from_date, reviewed_through_date, official_source_url, events: [{type: SPLIT|BONUS, ex_date, shares_after_per_share_before, official_source_url}]}`.
* An empty `events` list means someone checked the period, not that software proved there
  were no events.
* For a 2-for-1 split, prices before the ex-date are divided by 2 and volumes multiplied by 2.
  Dividends, rights, mergers and demergers need separate handling for total-return series.

**NIFTY TRI benchmark:**
* Download the Total Returns Index from https://www.niftyindices.com/reports/historical-data.
* Save a manifest with it: `{sha256, attested_source_url, reviewed_by, expected_index: "NIFTY 50"}`.
* Then run: `python cli.py nifty-tri-compare --tri-csv ... --manifest ... --strategy-report ... --output ...`

**Price CSV input for indicators and prototype backtests** (one symbol per file):
`date,symbol,open,high,low,close,volume,adjusted,corporate_actions_checked,source_url,synthetic`.
* `date` is YYYY-MM-DD. OHLC must be positive and consistent. Volume is a whole number of 0
  or more.
* Set `adjusted=true` and `corporate_actions_checked=true` only after the splits, bonuses and
  volumes have really been reconciled. Changing the flags without adjusting the values
  corrupts the backtest.
* `source_url` must point to the permitted original source. Synthetic rows set
  `synthetic=true` and are accepted only with `--synthetic-test`.
* Keep raw and adjusted histories separately.

**Parked PDF pipeline** (`engine/pdf_pipeline.py`, needs `pip install pypdf`; only with publisher rights):
```
python cli.py pdf-register --file C:\Temp\licensed.pdf --publisher "Publisher" --source "Issue YYYY-MM-DD" --rights-approved
python cli.py pdf-validate-and-purge --hash <SHA256> --extraction checked_facts.json --output reports/issue_facts_<date>.json
python cli.py pdf-overdue
```
* The extraction JSON has exactly one `page_index` per page (1..N).
* Each page has `status` `EXTRACTED` or `NO_RELEVANT_ARTICLES`.
* Each fact has `claim`, `source_page`, `source_url` and `verified_status: "VERIFIED"`.
* It deletes the local PDF ONLY when every page is covered. Its receipt records
  `local_path_absent=true` and says remote deletion is not applicable.
* Anything missing keeps the file and logs the failure.

**Other behaviours to keep:**
* XIRR, TWR and fund overlap print `NOT CALCULABLE` when dated inputs are missing.
* Mutual-fund folios are shown as pseudonyms (`MF-01`), and repeated folios of one scheme
  are kept, not merged away.
* The NSE daily job writes `reports/nse_eod_pipeline_status.json`.
* The old prototype `quality_valuation_momentum` strategy expects ready-made `quality_score`
  and `valuation_score` inputs with untested 70/55/45 thresholds. It is a hypothesis only;
  `scoring.py` replaces it for new work.

## 6. Claude skills, connectors and scheduled tasks

| Skill | Use it for |
|---|---|
| india-quant-engine | engine work: data, universe, newspaper reader integration, red flags, scoring, sell rules, backtest, run_daily, cron, latest.json |
| india-wealth-dashboard | website v4: pages, "i" help and Learn, browser-only holdings, planner, triage, goal monitor, privacy, Vercel |
| india-745-morning-digest | (a) the interim 07:45 digest until Step 7; (b) its red-flag list and source-tagging rules are the rules the 07:00 newspaper reader task follows |
| daily-8am-premarket-advisor | optional chat brief: Sir asks questions about the day's actions on the website |
| india-backtest-auditor | independent re-check of every backtest before real money (fresh chat) |
| india-tax-year-end | January-March checklist: loss and gain harvesting, PPF/NPS, deadlines |

Shared contracts that must change together:
* `latest.json` schema: engine, website, advisor (schema 2.x; new sections arrive in Step 3).
* Triage rule table and vectors TV1-TV10: engine, website. Amended 8 Dec 2026 (D14 with
  D20): TV2 = CONFIRMED red flag -> EXIT; new TV2b and TV2c = SUSPECTED or unlevelled flag ->
  triage continues with the note "SUSPECTED red flag: check before deciding; no new buys"
  (draft PR #8).
* Backtest report contract (1.1 from Step 4): engine, auditor.
* `engine/config/costs_tax.json`: engine, plus dated copies in the auditor and tax skills.
* Newspaper facts schema (`engine/news/schema.json`, Step 2B): reader, engine, website.
* latest.json 2.1 `watchlist[].corporate_actions` = `{checked_from, checked_to,
  events[{ex_date, kind, factor}]}` (draft PR #8; decided 8 Dec 2026): the browser adjusts
  the entry stop-loss for a split or bonus after Sir's buy date, and otherwise shows "check
  cost basis" instead of a stop-loss signal. Step 3 must publish this field.
* Step 2 contract C1-C4 (decided 8 Dec 2026; binding for PRs #5-#8 and Step 3):
  **C1** paper codes are exactly `FE`, `ET`, `Mint`, `BS` everywhere (`MINT` is retired; only
  the 2D adapter accepts it on input and turns it into `Mint`). **C2** paper status is one of
  `READ`, `PARTIAL`, `MISSING`, `AMBIGUOUS`, `FAILED`, `NOT_RUN`; `pages_total` may be null; a
  paper uploaded as several files is `READ` only when every file was read, otherwise `PARTIAL`
  with a note naming the unread file(s). **C3** a red-flag row has `symbol`, `type` (from
  `scoring.ADVERSE_EVENT_TYPES`), `level` (`SUSPECTED` or `CONFIRMED`) and an `evidence[]` list
  (never `sources`), each evidence item with `source_kind` (`official` or `newspaper`) and
  `source`; the same row shape is used in `red_flags.json` and latest.json 2.1 `red_flags[]`.
  A held stock with a red flag but no level (latest.json 2.0 `triage_inputs.red_flags`) is
  SUSPECTED (WATCH), never SELL. **C4** the 2B -> 2D adapter `engine/redflags/news_adapter.py`
  reads the 2B facts file (`kind` = `newspaper_facts`) and maps each `items.red_flags[]` entry
  to the 2D input (type, company, symbol, hard_event, paper, page, edition_date, summary, id);
  `type` = `other` is not a flag. 2B keeps those field paths stable and tests them.

Connectors:
* **nse-bhavcopy** (`https://mcp.nseindia.in/bhavcopy/cm/mcp`): about 5 years of end-of-day data.
* **NSE_cm-market** (`https://mcp.nseindia.in/cmmkt/mcp`): 1-3 minutes delayed.
* NSE terms for both: "for information and learning", not trading or investment advice.
* GitHub (this repo), Vercel, Google Drive (the newspaper folder; read by the 07:00 reader
  task under Sir's own login, AD15).

Scheduled tasks (Claude, on Sir's existing plan; not GitHub):
* **India 07:00 newspaper reader** (target; amended D17 and D30, 8 Dec 2026, Sir's yes):
  Mon-Fri 07:00 IST, mode `claude_session`, **permanent**. Connectors: Google Drive and GitHub.
  Its standalone prompt is in draft PR #7. It reads today's papers from the Drive folder,
  runs `engine/news/session_mode.py` (prepare, print-rules, check, finalize, publish) and
  publishes only facts files to branch `news-facts`. It can run only after PR #7 is merged
  (it uses `session_mode.py` from `main`).
* **India 7:45 AM market digest** (interim): Mon-Fri 07:45 IST. Its prompt no longer uses the
  retired 6-stock watchlist (7 Dec 2026). It is switched off at Step 7 (D30). Sir removes its
  unused connectors in the task's settings (only nse-bhavcopy and NSE_cm-market are needed).

**Daily routine after Step 7 (IST, weekdays):**
1. 19:00 (previous evening): GitHub `market_data` job - NSE MCP prices into branch
   `market-data` (previous head kept in `market-data-prev`), niftyindices constituent lists.
2. 23:30 (previous evening): GitHub job - ranks, stop-loss and rank-exit checks.
3. Before 07:00: Sir uploads FE, ET, Mint and BS PDFs to the Drive folder (file names may
   carry the paper name and date; the reader also uses the upload time).
4. 07:00: Claude newspaper reader task - reads every page, publishes facts to `news-facts`,
   deletes the PDFs it downloaded.
5. 07:30: GitHub job - reads `news-facts` + official red flags (SEBI, RBI, IBBI), decisions;
   writes `latest.json`.
6. About 08:00: website ready (Today page: market outlook, SELL / BUY / TRIM / WATCH with
   reasons, sector views, red flags, which papers were read).
7. Before 09:15: Sir decides and places any order himself.
8. Saturday: weekly job - rank-exit list for Monday, expert scorecard, performance vs index fund.

## 7. Development plan (rewritten 7 Dec 2026 - replaces Phases 0-6)

Sir's plan: a website that each morning says which NSE stocks to buy and which to sell, with
reasons, from NSE data plus expert views in the four newspapers he uploads; everything except
his daily upload runs automatically; built this week. Every coding step: sub-agent branch ->
Claude Code review (comments only) -> Claude verifies in a fresh copy and pastes the exact
`pytest` and dry-run lines -> Sir says yes -> merge.

Done before this plan: Phase 0 (privacy purge, docs consolidation), Phase 1 data layer
(NSE MCP client, AMFI/MFapi, `build_latest.py`, `run_daily.py`, CI, daily job), PR #2 (24-month
regime, quote cross-check, D15), PR #3 (fundamentals files, D16 bank model, holidays, JSON
retry, live PR check, actions v7).

**Step 1 - Documents and skills (this pull request).** All 7 Dec decisions recorded here and in
RESEARCH_UPGRADE_SPEC.md; skills updated. Sir: approve the merge, save the skill files.

**Step 2 - Four parallel builds (sub-agents, separate branches and files)**

| Track | Builds | Done when |
|---|---|---|
| 2A Data | Nifty 500 list (official niftyindices CSV, dated manifest); industry map per stock (macro sector -> sector -> industry -> basic industry, is_financial with bank/NBFC/insurer type); 5 years of raw and split/bonus-adjusted prices from the NSE MCP for all members plus NIFTY 50, NIFTY 500, NIFTY200 MOMENTUM 30 and NIFTY200 QUALITY 30 (TRI where NSE publishes it), stored on branch `market-data`; incremental daily update; liquidity filter (drop the bottom 10% by 6-month average traded value). Amended 8 Dec 2026 (Sir's yes, D3): no Screener import (was: fundamentals import from Sir's Screener export); fundamentals move to Step 3 | 20 random symbol-dates match NSE closes; no false +/-50% jumps on split/bonus days; coverage report lists every gap; survivorship limit written down if past membership cannot be sourced |
| 2B Newspaper reader | Amended 8 Dec 2026 (Sir's yes, D17): the reader is the Claude 07:00 scheduled task in mode `claude_session` (was: an AI API from GitHub Actions); `engine/news/session_mode.py` gives it prepare / print-rules / check / finalize / publish. Drive pickup through the Google Drive connector (today's four PDFs, missing paper = status, not a crash; several files per paper all read, else PARTIAL, C2); every page read; strict JSON schema: market view, sector/commodity/policy/macro views (whatever the papers discuss), stock calls (action, entry, target, stop-loss, horizon, expert, firm, type), company news, red flags (ADVERSE_EVENT_TYPES + other), macro figures; own-words summaries; copy check; company -> NSE symbol resolver (exact, alias, conservative fuzzy, else unresolved); sector text -> NSE industries; PDFs deleted after the run; only facts files published to branch `news-facts` | Schema-valid output on Sir's real papers; Claude checks one full day of output against the PDFs: 9 of 10 extracted calls real, red flags not missed |
| 2C Website v4 | Today, My Portfolio (browser-only holdings, P&L, STCG/LTCG status, stop distance, sell alerts, triage D14, 0.033%/day goal monitor D7), Planner (idle cash waterfall), Rankings, Stock detail, Experts & Market (today's views + scorecard), Performance (vs Nifty 50 index fund after tax), Learn; `glossary.json` (60+ terms) and an accessible "i" popover on every number, header, badge and option; kill-switch banner; sample data clearly labelled until Step 3; data contract file for the engine | 390 px and 1440 px with no overflow; zero external requests; every `data-term` has a glossary entry; CSP on every page |
| 2D Red flags | Probe from GitHub of official sources (SEBI feeds, NSE MCP tool list, NSE RSS re-test); readers for those that work (enabled after the probe: SEBI RSS, RBI press releases RSS, IBBI public announcements; NSE RSS disabled); keyword rules with negation; SUSPECTED / CONFIRMED levels per D20 as amended 8 Dec 2026; 2B -> 2D adapter (C4); output loads through `build_latest.load_red_flags` | Probe table over 2+ runs; synthetic cases give the expected level |

**Step 3 - Integration and decision engine (one sub-agent; needs Step 2)**
* Universe from 2A replaces the 6-stock watchlist.
* Fundamentals and quality data (amended 8 Dec 2026, D3): from free official sources, chosen
  and probed in this step (VERIFY: no source is proven yet). Missing fields stay
  INSUFFICIENT_DATA, never guessed. The 23 financial-sector stocks whose lender type (bank,
  NBFC, ...) 2A left unresolved get it from official regulator lists (VERIFY which), with the source
  recorded; until then they stay INSUFFICIENT_DATA.
* Reader facts (2B, from branch `news-facts`) and red flags (2D) feed the 07:30 run;
  newspaper-only red flags get the agreed link handling (2D proposal), so that a one-paper
  SUSPECTED flag really blocks new buys.
* Rules D18-D24 (section 10): buy rules, rank-buffer exit, stop-loss, red-flag exit, trim,
  profit alert, tax-aware delay, sector cap, regime; expert scorecard priced from the next open;
  append-only paper ledger; Saturday weekly job.
* `latest.json` schema 2.1 (actions, newspaper views, scorecard, performance, tax constants)
  with the validator and the website contract; kill switch (`paused` flag in config).
* Workflows: 07:30 run reads the facts on branch `news-facts` (no secrets; was: the run called
  the reader with secrets), 23:30 run includes stop/rank checks, Saturday job.
  Done when the dry run and a real run both pass the validator.

**Step 4 - Backtest (`engine/backtest.py`, one sub-agent)**
* Spec section 4 as amended: 5 years, Nifty 500 + liquidity filter, signal at T close and
  trade at T+1 open, costs and FY tax, the 3 weight variants, robustness grid (buffer 30/40/50,
  stop 15/18/20%, positions 15/20/25, weekly vs semi-annual rank check), all runs reported.
* Five pass criteria (spec section 4). Report to contract 1.1.

**Step 5 - Independent audit (fresh chat, india-backtest-auditor).** CONFIRMED or NOT CONFIRMED.

**Step 6 - Dress rehearsal and audits.** One full real morning on Sir's papers; Claude checks
the reader output against the PDFs; audits A2 (data), A3/A4 (calculations, tax), A5 (privacy);
failure alerts (GitHub failure email + "stale data - no new buys" banner); runbook section in
this file.

**Step 7 - Live.** Daily schedule on; Claude 07:45 task switched off (the 07:00 newspaper
reader task stays, D30); requirements register
marked row by row (A9); staged real money per D13.

Not in scope unless Sir asks: intraday prices (D2), broker order execution (never), BSE.

## 8. Verification and audits

Every number passes three checks: a hand-worked example, an independent recalculation, and a
reconciliation against a real figure where one exists.

| Layer | Method | Pass when |
|---|---|---|
| Worked examples | Hand or published references (Excel XIRR, Wilder RSI/ATR, tax examples) | Exact (money to Rs 0.01, rates to 1e-6) |
| Shared vectors | One JSON of inputs/outputs run by Python and JS | Same answers |
| Independent recalculation | Second implementation (e.g. the auditor skill) | Within tolerance; differences investigated, never averaged |
| Property tests | Sizing never exceeds cash; no BUY with missing data or a non-RISK_ON regime; NPV at the XIRR = 0 | 0 counter-examples |
| Reconciliation | Bhavcopy close vs NSE; MFapi vs AMFI; adjusted series vs known split dates; TRI vs NSE Indices | Differences logged, none silent |
| Look-ahead tests | Change future data; past signals must not move | 0 changed signals |
| Backtest sanity | No-trade = cash yield; buy-and-hold = TRI less costs; identical re-run hash | All pass before any number is reported |
| Cost and tax | Worked trades vs a real (redacted) contract note and rule texts | Match to the rupee |
| Pipeline | Fault injection: source down, bad file, holiday, duplicate day; `--dry-run` | Fails closed; still writes a valid latest.json |
| Website | Playwright, network log, CSP, axe | 0 JS errors, 0 foreign requests, 0 serious accessibility issues |

**Audits:**

| Audit | Gate | Pass when |
|---|---|---|
| A1 Privacy and repo baseline | done | 0 personal-data hits in the repo or its history. Done 6 Dec 2026; CI scanner still to add. |
| A2 Data and sources | Step 6 | Every source ok or disabled with a reason; 10 corporate-action spot checks |
| A3 Calculations | Step 6 | All verification layers pass (independent agent) |
| A4 Tax, costs, regulation | Step 6 | Every rule sourced and dated; worked examples match (independent agent; Sir's CA optional) |
| A5 Web security and privacy | Step 6 | 0 foreign requests; no private data on a server |
| A6 UX and accessibility | Step 6 | WCAG 2.1 AA; Sir's routine under 5 minutes |
| A7 Model and backtest validity | Step 5 | india-backtest-auditor AUDIT_CONFIRMED + manual checks M1-M12 |
| A8 Operations | first 10 live days | 10/10 scheduled runs ok or alerted; restore works |
| A9 Final acceptance | Step 7 | Every register row Verified, Live, Superseded or Blocked-with-reason |

Acceptance rule for any code task: paste the exact `pytest` summary and a dry run of
`engine/run_daily.py`. Until that file exists, use the Python steps of `run_daily.ps1` on the
synthetic snapshot.

## 9. Deliverables (22)

| # | Deliverable | Status |
|---|---|---|
| D-01 | Engine v1: data layer, securities master, corporate actions, scorer, regime, cost and tax, ledger, planner, triage, fund lab | Partly built (scorer, cost/tax) |
| D-02 | `run_daily.py` + latest.json builder/validator | Built (7 Dec 2026); schema 2.1 in Step 3 |
| D-03 | Portfolio backtester + walk-forward + benchmark reports | Target |
| D-04 | Website v4 | Target (v3 live with demo data) |
| D-05 | GitHub Actions: CI + daily job + alerts | CI + daily job built; reader, weekly job, alerts in Steps 3 and 6 |
| D-06 | Test suites (unit, vectors, property, reconciliation, look-ahead, e2e) | Unit tests: 185 (7 Dec 2026) |
| D-07 | Canonical SQLite store with raw and adjusted series | Store built; data not loaded |
| D-08 | Public-safe latest.json + history | Target |
| D-09 | Private-file templates (holdings.csv, user_profile.json), synthetic | In the dashboard skill |
| D-10 | README + status | Done (README + this file) |
| D-11 | Architecture decision records | Section 3 |
| D-12 | Requirements register with status/evidence | CSV exists; status columns target |
| D-13 | Model card | Spec section 3; finalised after backtest |
| D-14 | Data source register | Spec section 2 |
| D-15 | Tax and cost table, dated | `engine/config/costs_tax.json` |
| D-16 | Runbook | Target |
| D-17 | Sir's 5-minute morning guide | Section 6 routine; full guide target |
| D-18 | Test case list | Kept in section 8 (no new .md file) |
| D-19 | Audit reports A1-A9 | A1 done |
| D-20 | Paper ledger + expert scorecard | Target (Step 3) |
| D-21 | Claude skills in step with the code | 6 skills, current |
| D-22 | Project Instructions updated | Sir is updating them |

## 10. Decisions

**Closed:**
* D1: core first.
* D4: Vercel with SSO, no private data on it.
* D5: personal data removed.
* D9: AI Studio dropped.
* D14: triage triggers on a loss above 15% OR above Rs 3 lakh (kept for Sir's holdings,
  alongside the sell rules D22). Amended 8 Dec 2026 (Sir's yes), aligned with amended D20: in
  underwater triage only a CONFIRMED red flag gives EXIT. A SUSPECTED or unlevelled flag does
  not end triage; it adds the note "SUSPECTED red flag: check before deciding; no new buys".
  Was: any red flag gave EXIT (spec section 6, step 1).
* R16: old 50/25/25 formula superseded.
* Model, data and schedule: AD10-AD17.
* D15 (7 Dec 2026): split/bonus adjustment is automatic (NSE's adjustmentFactor) for the daily
  `latest.json`, and human-reviewed for backtest history (section 5). Accepted risk: a wrong NSE
  factor distorts one stock's score for a day; the bulk-quote cross-check catches most such cases.
* D16 (7 Dec 2026, accepted with PR #3): bank/NBFC model (details below).

**Decisions of 7 Dec 2026 (Sir explained his plan; Claude took the design decisions from it,
the documents and research rounds 1-3):**

| ID | Decision |
|---|---|
| D2 | End-of-day data only. No intraday feed. |
| D3 (amended 8 Dec 2026, Sir's yes) | Fundamentals: **Screener is dropped** (its export is paid; Sir will not pay). Fundamentals and quality data come from free official sources, chosen and probed in Step 3 (VERIFY: no source is proven yet). The engine validates every row with source + asof. Any missing field (e.g. a bank ratio) stays INSUFFICIENT_DATA, never guessed. Was: a quarterly Screener export by Sir, imported in Step 2A. |
| D6 | Broker transaction exports are optional; holdings CSV in the browser is enough to start. |
| D7 | 0.033%/day goal: the Portfolio page shows a per-holding after-cost check and the annual hurdle, both simple and compound (section 11). A monitor, never a promise. |
| D8 (amended 8 Dec 2026, Sir's yes) | Newspapers: Sir uploads FE, ET, Mint and BS PDFs to the Drive folder before 07:00 IST on weekdays; the 07:00 Claude newspaper reader task (D17) reads every page; facts only are kept, on branch `news-facts` (AD7). Was: upload before 07:30 for a reader on GitHub. |
| D10 | ChatGPT-era requirements (V012-V019, V079-V080, V081-V083) marked superseded, wording kept. |
| D11 | Sir fills his private profile once, in the browser only (planner inputs). |
| D12 | Universe: Nifty 500 minus the bottom 10% by 6-month average traded value (NSE Momentum 30 screen). The 6-stock watchlist (RELIANCE, TCS, INFY, HDFCBANK, ITC, SBIN) is retired; it came from old statements. |
| D13 | Real money: after backtest PASS + auditor CONFIRMED + one clean live rehearsal. Start with 25% of the amount Sir assigns to the stock model; the rest waits in a Nifty 50 index fund; add 25% a quarter while live results stay inside the backtest range. Replaces "8-12 weeks paper, then 5%". |
| D17 (amended 8 Dec 2026, Sir's yes) | Newspaper reader = a Claude scheduled task on Sir's existing plan, weekdays 07:00 IST, mode `claude_session`, **permanent** (AD14). `engine/news/session_mode.py` enforces the schema, copy check, resolver and PDF deletion and publishes only facts files to branch `news-facts`. No AI API key, no paid API; no model names or cost figures in the documents. Was: an AI API from GitHub Actions. |
| D18 | Expert stock calls: shown from day 1 with source, date and own-words summary; each is tracked in the scorecard from the next open (default expiry 30 trading days). A source may move a stock's rank by at most +/-5 places, only for stocks already ranked 1-60, and only after it has 30 or more resolved calls, positive average excess return vs Nifty 500 after 0.22% costs, and a shrunk hit rate (Beta(10,10) prior) above 50%. |
| D19 | Market, sector, commodity, policy and macro views from the newspapers: mapped to NSE industries and shown as reasons and context; they never create a BUY on their own (themes tracked in the scorecard, expiry 60 trading days). |
| D20 (amended 8 Dec 2026, Sir's yes) | Red flags: official sources + newspapers. Official sources enabled after the Step 2D probe: SEBI RSS, RBI press releases RSS, IBBI public announcements; NSE RSS disabled (blocked from GitHub). **CONFIRMED -> sell at the next open** = (a) an official item that is a hard or strong action (e.g. debarment, interim order, fraud finding, insolvency admission or filing, auditor resignation, default or downgrade below investment grade), or (b) two different papers reporting the same event type for the same symbol, or (c) one paper reporting a hard event. **SUSPECTED -> blocks new buys only, never forces a sale** = one paper; a small official action (settlement order, monetary penalty, adjudication/penalty order, show-cause notice, compounding, an order against a person "in the matter of" a company) unless a strong cue is present; an unverified report (e.g. the exchange seeks clarification). Lookback 30 days (design choice, tested in Steps 4 and 6). Note: RBI penalties on large banks may block buys of those banks; measure how often in Step 6. Was: every official item = CONFIRMED. |
| D21 | Portfolio: 20 positions, equal weight 5% at cost, at most 25% in one NSE sector. |
| D22 | Sells: (a) rank worse than 40 at the weekly check (Saturday list, Monday open); (b) stop-loss: close 18% or more below entry, or 20% or more below the highest close since entry -> next open; (c) confirmed red flag -> next open; (d) trim back to 5% when a holding grows above 10% of the portfolio; (e) profit alert shown on the holding (no forced sale); (f) tax-aware delay: a rank exit for a stock ranked 41-50 within 30 days of its 12-month mark waits for LTCG; never for (b) or (c). |
| D23 | No fixed take-profit target (no evidence for momentum portfolios; research rounds 1-3). |
| D24 | Signals at the close; execution and all expert-call pricing at the next open (FINSABER). |
| D25 | Benchmarks: Nifty 50 TRI (main), NIFTY200 Momentum 30 and Quality 30 TRI (pass criterion 2); the Performance page compares with a Nifty 50 index fund after costs and tax, and says so when the index fund is better. |
| D26 | Alerts: GitHub's failure e-mail plus a "stale data - no new buys" banner; kill switch = `paused` flag in config (site shows "paused: hold, no new buys"). |
| D27 | Builder: AD16. Claude Code reviews only. |
| D28 | BSE not used, for trading or data. |
| D29 | Website v4 pages and "i" help as in Step 2C; holdings read with FileReader only (an opt-in save button only if Sir asks). |
| D30 (amended 8 Dec 2026, Sir's yes) | The Claude 07:45 digest stays interim and is switched off at Step 7. The 07:00 newspaper reader task (D17) is separate and permanent. |

**Sir's decisions of 8 Dec 2026 (after the Claude Code reviews of draft PRs #5-#8):**
D3, D8, D14, D17, D20 and D30 above and AD7, AD10, AD13, AD14 and AD15 (section 3.2) are
amended as marked. Also decided that day:
* No paid API, no paid data tool and no more spending; no AI API key; no service account.
* Vercel Root Directory = `website` (Sir confirmed 8 Dec 2026).
* The service-account key file committed to `main` on 7 Dec 2026 was deleted (commit
  `899585c`); it stays in git history and the key itself is Sir's accepted risk (section 13).
* The shared Step 2 contract C1-C4 (section 6).

**Still open:** none that blocks the build. Items marked VERIFY in the notes below stay
assumptions until checked.

**D16 details (accepted 7 Dec 2026):**
  * Why: ROCE and Debt/Equity mean nothing for a lender (borrowing is its raw material), so
    HDFCBANK and SBIN used to be parked as SECTOR_MODEL_MISSING.
  * What: lenders (`is_financial=yes`) get their own quality block from
    `engine/inputs/fundamentals_financials.csv`: ROA and ROE (higher better), gross NPA % and
    net NPA % (lower better), CRAR (higher better), P/B vs its own 5-year median (lower better,
    optional, like PE). Same gates as everyone else: at least 80% of these inputs, 253 sessions
    of prices, a known pledge (any pledge -> AVOID), own 200-EMA, news veto, regime,
    UNIVERSE_TOO_SMALL.
  * How it is scored: quality z-scores are worked out only among peers (non-financials with
    non-financials, lenders with lenders), so a bank is never compared on D/E or ROCE.
    Momentum and the final ranking stay one list for the whole universe.
  * Small groups: with fewer than 5 eligible members (`min_peer_group` in model.json) a peer
    group's quality z is noise, so those stocks show INSUFFICIENT_DATA / PEER_GROUP_TOO_SMALL
    and are not ranked. The Nifty 500 universe (D12) gives the lender group well over 5 members.
  * Sanity ranges on the inputs (typing-error guards, not quality judgements): ROA -20..20,
    ROE -100..200, NPA and CRAR 0..100, net NPA % never above gross NPA %, P/B > 0 or blank.
  * Switch: `financials_model` in `engine/config/model.json` (true). Setting it to false sends
    lenders back to SECTOR_MODEL_MISSING; nothing else changes.
  * Not yet evidence-based for India: the backtest (Step 4) must test it like everything else.

**Verification notes (7 Dec 2026):**
* Data-ready time (`data_ready_hour_ist`, default 18 IST in `engine/config/model.json`):
  **VERIFY - not confirmed.** NSE's MCP page (https://www.nseindia.in/nse-mcp) says only that
  end-of-day data is "Updated after market hours on every trading day with that day's final
  numbers"; NSE's EOD data page gives no publication time; the bhavcopy connector's
  `get_cache_status` shows dates, not times (at 11:48 IST on Mon 7 Dec it held data to Fri 4
  Dec). 18:00 stays an assumption until a timed check of the connector is logged.
* NSE trading holidays (`engine/config/nse_holidays.json`): **VERIFIED** for 2026 from NSE's
  own circulars: NSE/CMTR/71775 (12 Dec 2025, 15 weekday holidays)
  https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf and NSE/CMTR/72260 (12 Jan
  2026, adds 15 Jan 2026, Maharashtra municipal elections)
  https://nsearchives.nseindia.com/content/circulars/CMTR72260.pdf. NSE's holiday web page
  (https://www.nseindia.com/resources/exchange-communication-holidays) loads its table by
  script and showed no list to Claude's fetcher. Later NSE amendments, if any, must be added by
  hand; the 2027 list must be added when NSE publishes it (the pipeline reports
  `nse_holiday_calendar` stale for a year that is not listed).

## 11. Requirements notes that must stay visible

All 140 requirements, in Sir's words, are in the CSV. O042, V069, V070, V072 and V074 were
withdrawn on 6 Dec 2026, and the remaining IDs are unchanged. Add future instructions as new
dated rows; never overwrite the baseline. These conflicts and clarifications from the
original register must not be lost:

* **0.033% per calendar day** is the final stock goal; it replaced 0.021%.
  * It is about 0.99% over 30 days. Compounded: (1 + 0.00033)^n - 1, so 30 days = 0.99475%
    and a year = about 12.8%. Simple: n x 0.00033, so 30 days = 0.99% and a year = 12.04%.
  * Sir did not settle simple vs compound; show both.
  * It is a monitoring threshold, never a promised return.
  * Judge it after brokerage, levies, slippage and tax. A small position may not cover costs
    at that size of move.
* **Market timing:** 09:30 or 10:00 were requested refresh times, not market hours. NSE trades
  09:15-15:30 IST.
* **Expert opinions:** Sir said not to question experts, and also asked for verification
  against filings and no blind agreement. Treat expertise as evidence, not as infallible.
  Resolved 7 Dec 2026 by D18-D19: every expert view is shown with its source, and each
  expert earns weight only through the tracked scorecard.
* **Selling at a loss:** Sir showed reluctance but set no absolute ban. Do not turn an
  unfinished sentence into a rule. The triage rules (spec section 6) apply.
* **Bots:** parallel workers were asked for, not a fixed number.
* **Storage:** the "20 GB" mentioned was never confirmed as a real quota.
* **Privacy vs reachability:** a publicly reachable address with owner-only data. Holdings
  must never be publicly readable.
* **Advice vs execution:** serious, specific guidance, but no order is ever executed by the
  system (O038, V058).
* **Account moves:** nothing may depend on an old AI account. That is now moot: Claude is the
  tool.

## 12. Security and privacy rules

1. No personal data in the repo: broker statements, holdings, PAN, phone numbers, addresses,
   account, client or folio numbers. Private files stay on Sir's device, encrypted.
   `.gitignore` blocks `holdings*.csv`, `user_profile*.json`, `engine/data/`, `owner_private/`,
   `*.xlsx` and `.env`.
2. `website/data/latest.json` is public-safe. The validator blocks holdings, quantities, cost,
   P&L, folio, PAN, account IDs, emails and phone numbers.
3. Vercel deploys every push to `main` with SSO on; Root Directory = `website` (Sir confirmed
   8 Dec 2026). Only `main` is meant to deploy: the data and log branches (`market-data`,
   `news-facts`, `*-log`) must not start Vercel builds (the branch rule belongs in the Vercel
   project settings; VERIFY). Run the privacy checklist (dashboard skill) before pushing
   anything under `website/`.
4. No broker, Sheets, Telegram or AI API secrets anywhere in the repo. **Never add any key
   file to the repo** (amended 8 Dec 2026, Sir's yes; a service-account key file was committed
   on 7 Dec 2026, see section 13). Secrets go only in GitHub Secrets, if one is ever needed.
   No AI API key and no Drive service account are used (AD14, AD15 amended 8 Dec 2026; was:
   both keys in GitHub Secrets). There is no real-order capability. Never assume consent to
   connect a whole Google account.
5. Raw newspaper PDFs are never stored in the repo or on the website. The 07:00 reader task
   downloads them to a temporary folder (`/tmp`, outside the repo) and `session_mode.py
   finalize` deletes them at the end of the run, even when a step fails (amended 8 Dec 2026;
   was: a temporary folder on the GitHub runner). Only extracted facts and own-words summaries
   (40 words or fewer; never more than 12 consecutive words of the source) are stored, on
   branch `news-facts`. The Drive folder's general access stays Restricted.
6. Scheduled cloud tasks and GitHub jobs see public data and the newspapers only, never holdings.
7. Never store private amounts in Claude memory or in this repo.

## 13. Risks and assumptions

| Risk | Mitigation |
|---|---|
| No free point-in-time fundamentals (half the score) | Free official sources chosen and probed in Step 3 (D3 amended 8 Dec 2026; Screener dropped); label gaps INSUFFICIENT_DATA; re-weight only after the backtest |
| NSE blocks cloud downloads (archives ARE blocked, tested 7 Dec 2026) | Use the official MCP endpoint (works); cache everything; stale data = no new buys; manual browser download + attest as last resort; weekly probe-sources run as an early warning |
| Scheduled runs start late | Run at 07:30; the brief flags STALE |
| Overfitting | 3 frozen variants, out-of-sample year, independent auditor, paper tracking |
| Tax or cost rules change | Dated entries in `costs_tax.json`; check every April, after each Budget, and each quarter for PPF |
| Privacy slip | `.gitignore`, latest.json validator, CI scanner (target), audits A1/A5 |
| Scope creep from 140 items | Phase gates; register shows what is deferred |
| Momentum crashes (e.g. Sep 2024 - Apr 2025) | Satellite cap; regime "no new buys"; stop-loss D22; core in index funds |
| Newspaper reader misreads a call or a company name | Fixed schema, copy check, resolver with an unresolved bucket, Claude spot-check in Step 6, expert weight only via the scorecard (D18) |
| Newspaper tips have weak, fast-fading value (research rounds 1-3) | Next-open pricing, scorecard gate before any weight, views never create a BUY alone |
| Source of the newspaper PDFs | Sir's responsibility (own subscriptions); facts only, PDFs deleted, folder Restricted |
| No official red-flag feed reachable from GitHub | Step 2D probe (4 runs, 7 Dec 2026, draft PR #5): SEBI RSS, RBI press releases RSS and IBBI public announcements answer; NSE RSS does not. Newspapers stay the second channel; SUSPECTED still blocks buys |
| Small official actions (e.g. RBI monetary penalties on large banks) block buys of those stocks for 30 days each time (D20 amended 8 Dec 2026) | Measure how often in Step 6; lookback and cue lists are design choices tested in Steps 4 and 6 |
| The 07:00 reader task fails, runs late or finds no paper (it runs on Sir's Claude plan, not on GitHub) | Every paper gets a status (C2: READ, PARTIAL, MISSING, AMBIGUOUS, FAILED, NOT_RUN) shown on the site; a missing facts file must never be read as "no red flags" |
| A Google service-account key file was committed to `main` on 7 Dec 2026; deleted in commit `899585c` but still in git history | Sir's accepted risk (8 Dec 2026). The plan no longer uses any service account (AD15 amended); rule 12.4: never add any key file. Deleting the key in Google Cloud removes the risk at any time |

Assumptions: the repo stays private; Sir does not run code; free official sources remain
available; no order is ever placed by the system.

## 14. History (what happened before Dec 2026)

* **22-25 Oct 2026, ChatGPT era.**
  * v0.2 (22 Oct): NSE UDiFF pipeline, immutable store and corporate-action gate (30 tests).
  * v0.3: transactional raw store, TRI parser and history audit gates (50 tests).
  * v0.4 (23 Oct): XIRR/TWR, HHI, scenario shocks, MF overlap and a competitor gap audit (64 tests).
  * UI v3 (25 Oct): original Jimo/Awwwards-inspired clean-white, electric blue and violet
    design; command palette (Ctrl/Cmd+K); help drawer; mobile bottom navigation; no external
    fonts or libraries.
  * Local Chromium QA passed at 1440x900 and 390x844 that day. A Dec 2026 run found
    horizontal overflow at 390 px: to be fixed by website v4 (Step 2C).
  * The Node login wrapper passed 10 local checks (401 for anonymous users, session cookies,
    logout). It was retired 7 Dec 2026, since Vercel SSO does that job.
  * A Replit project (`DeepGiftedFormat`) was never published. Google Sheets tracker tabs
    existed but were never synced. Neither is part of this project now.
* **Known limits recorded then, still true until Steps 2-4:**
  * no real adjusted history loaded
  * no point-in-time fundamentals
  * single-stock prototype backtests with flat costs (now replaced by `costs_tax.py` for new work)
  * prototype score thresholds unvalidated
  * holidays detected only by failure
  * earnings-event timestamps not reconciled to sessions
* **Competitor audit (23 Oct 2026)**, features worth building independently, never copying
  proprietary formulas or data:
  * long financial timelines and screens (Screener.in)
  * a transparent quality/valuation/momentum score and corporate-action calendar (Trendlyne)
  * strategy diagnostics (TradingView)
  * sector rotation and breadth (StockEdge)
  * MF rolling returns and overlap (PrimeInvestor)
  * full event-ledger accounting with XIRR/TWR (Portfolio Performance, Ghostfolio)
  * tax P&L and fee breakdown (Zerodha Console)
  * start-date sensitivity and drawdowns (Portfolio Charts)
  * realistic fills and costs (Backtrader, QuantConnect LEAN)
  * parameter robustness (VectorBT)

  Its P0 list (dated ledger, point-in-time prices, total-return series, MF NAV/TER/holdings,
  XIRR/TWR, the India charges and tax engine, WAIT on unverified inputs) is the backbone of
  Phases 1-2.
* **Sources noted then:**
  * Groww trade API: paid, Rs 499 + taxes a month; not used, and no order API will be connected.
  * SEBI retail-algo rules (NSE summary page).
  * BSE and RBI official sites.
  * Moneycontrol, Screener, Trendlyne and TradingView: none is a licensed bulk feed.
* **6 Dec 2026:**
  * Personal data and AI Studio material purged; history reset to one clean commit.
  * Research completed and accepted.
  * NSE MCP connected; Vercel Git-connected.
  * Old deployments with personal data deleted.
  * Skills rebuilt.
* **7 Dec 2026 (evening):** Sir set out the full vision; plan rewritten (section 7), decisions
  D2-D30 recorded (section 10), research rounds 2-3 added to the spec.
* **7 Dec 2026:** three new skills, the 07:45 digest scheduled, and docs consolidated into
  the two masters.
* **8 Dec 2026:** Claude Code reviewed draft PRs #5-#8 (Step 2). Sir decided: no paid API or
  paid data tool, Screener dropped, the newspaper reader is a permanent Claude scheduled task,
  Drive read under his own login, small official actions are SUSPECTED, Vercel Root Directory
  = `website`, triage EXIT only on a CONFIRMED red flag. D3, D8, D14, D17, D20, D30, AD7,
  AD10, AD13-AD15 amended; contract C1-C4 and `watchlist[].corporate_actions` recorded.
  The service-account key file committed on 7 Dec was deleted from `main` (commit `899585c`).
  The four PRs stay drafts until Sir says yes.

## 15. Where the old documents went (coverage map, 7 Dec 2026)

| Retired file | Content now in |
|---|---|
| `01_FINAL_USER_DECISIONS.md` | Sections 2, 3, 10, 11 (all October decisions plus the Dec update) |
| `02_IMPLEMENTATION_REALITY_CHECK.md` | Sections 1, 4, 14 |
| `documentation/TECHNICAL_ARCHITECTURE_AND_DECISIONS.md` | Section 3 (current), 11 (0.033% maths), 14 (October design, superseded) |
| `documentation/SECURITY_AND_DATA_HANDLING.md` | Section 12 |
| `documentation/2026-10-25_UI_V3_RELEASE.md` | Section 14 (UI v3) and 7 (Step 2C) |
| `documentation/CLAUDE_SKILLS_AND_AUTOMATIONS.md` | Section 6 |
| `verification/QA_EVIDENCE.md` | Section 14 (October QA) |
| `engine/README.md` | Sections 4, 5, 12 |
| `engine/docs/NSE_PIPELINE_GUIDE.md`, `engine/docs/EXCHANGE_DATA_INPUTS.md` | Section 5 |
| `engine/docs/RELEASE_NOTES_v04.md`, `engine/docs/VERIFICATION_NOTES.md` | Section 14 |
| `engine/docs/COMPETITOR_GAP_AUDIT_v04.md` | Section 14 (competitor features + P0 list) and 7 |
| `engine/docs/SOURCE_REGISTER.csv` | RESEARCH_UPGRADE_SPEC.md section 2 + section 14 here |
| `requirements/COMPLETE_REQUIREMENTS_USER_MESSAGES.md` | The CSV holds all 140 rows word for word (checked: 140/140 identical); its conflicts list is section 11 |
| Claude Doc "Review and Development Strategy" | Sections 3, 7, 8, 9, 10, 13 (updated to the Dec decisions) |
| `website/server.mjs`, `test_auth.mjs`, `package.json`, `.env.example` | Retired (AD3): Vercel SSO replaces the Node login wrapper; history in section 14 |

All of these remain in git history if ever needed: `git log --all -- <path>`.

## 16. Reference links (kept from the retired documents)

| Topic | Link |
|---|---|
| NSE all reports (bhavcopy) | https://www.nseindia.com/all-reports |
| NSE historical archives | https://www.nseindia.com/static/resources/historical-reports-capital-market-daily-monthly-archives |
| NSE corporate filings / actions | https://www.nseindia.com/companies-listing/corporate-filings-actions |
| NSE MCP (terms) | https://www.nseindia.com/nse-mcp |
| SEBI retail algo framework (NSE summary) | https://www.nseindia.com/static/trade/platform-services-non-neat-decision-support-tools-algorithm-trading |
| Nifty TRI history | https://www.niftyindices.com/reports/historical-data |
| AMFI NAV download | https://www.amfiindia.com/net-asset-value/nav-download |
| BSE / RBI | https://www.bseindia.com/ ; https://www.rbi.org.in/ |
| Groww trade API (paid; not used) | https://groww.in/trade-api |
| Competitors (feature ideas only) | https://www.screener.in/features/ ; https://trendlyne.com/features/matrix/ ; https://in.tradingview.com/features/ ; https://web.stockedge.com/plans ; https://primeinvestor.in/reports/whats-changing-at-primeinvestor-faq/ ; https://www.portfolio-performance.info/en/ ; https://zerodha.com/products/console ; https://github.com/ghostfolio/ghostfolio ; https://legacy.portfoliovisualizer.com/ ; https://portfoliocharts.com/charts/ ; https://www.backtrader.com/docu/slippage/slippage/ ; https://www.quantconnect.com/docs/v2/lean-engine/getting-started ; https://vectorbt.dev/ |
| News sites (no licensed bulk feed) | https://www.moneycontrol.com/ |
| UI v3 visual inspiration (no code copied) | https://jimo.ai/product/ai ; https://www.awwwards.com/websites/ui-design/ |

