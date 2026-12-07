# Financial_Calculator - Project Master

Owner: Sir (Jay). Last consolidated: 7 Dec 2026 (IST). Project importance: 10/10.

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

## 1. Status at a glance (7 Dec 2026)

| Area | State |
|---|---|
| Engine (Python, stdlib) | v0.4 modules + `scoring.py`, `costs_tax.py` + Phase 1 data layer (`sources/`, `build_latest.py`, `run_daily.py`, `fundamentals.py`). **185/185 offline tests pass** (`python -m pytest -q` from the repo root; branch `phase1/wp17-fundamentals-bank-model`, 7 Dec 2026). |
| Live daily job (7 Dec 2026) | `daily_run.yml` ran on GitHub and committed a real `website/data/latest.json` (session 4 Dec 2026, NIFTY 50 RISK_ON, NAV for 120716). All 6 stocks show INSUFFICIENT_DATA until sourced fundamentals are added to `engine/inputs/fundamentals.csv`. |
| Website | MarketMind UI v3, a single `website/index.html` with **synthetic demo data only**. Vercel builds `website/` from `main` on every push; SSO protection is on. |
| Privacy | All personal data purged from the repo and its history (6 Dec 2026). The repo is private. |
| Research | Completed and accepted 6 Dec 2026 (RESEARCH_UPGRADE_SPEC.md). |
| Claude tooling | 6 skills, NSE official MCP connectors and a 07:45 IST weekday scheduled digest (section 6). |
| Next phase | Phase 1 remainder (securities master, 3-5 years of stored prices, fundamentals, digest -> red_flags.json), then `backtest.py` and the dashboard (section 7). |
| Cloud tests (7 Dec) | On GitHub Actions: Python and the 97 tests run; NSE MCP, AMFI and MFapi download; NSE archive files and Business Standard RSS are BLOCKED (spec section 2.0). |

## 2. Goal and principles

**Goal:** a private, India-only, daily and auditable decision-support system for Sir's money.
It covers:
* idle cash, FD, PPF, NPS, mutual funds/SIPs and NSE stocks
* a morning brief before the 9:15 AM open
* a stock model that is trusted with real money only after it proves itself

Principles (from Sir's decisions, October and December 2026):
1. **Index funds by SIP are the core.** The rules-based stock model is a satellite: at most 20%
   of equity, starting at 5%, and only after an auditor-confirmed backtest PASS (section 7).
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

### 3.1 How the pieces fit

```
NSE official MCP endpoint (prices, indices, corporate actions), AMFI NAVAll, MFapi.in
        |  (GitHub Actions, 07:30 IST and 23:30 IST, weekdays)          [TARGET]
        |  tested working from GitHub Actions on 7 Dec 2026; NSE archive files and BS RSS are BLOCKED there
        v
engine/ (Python): ingest -> immutable SQLite store -> scoring -> website/data/latest.json (public-safe)
        |
        v
website/index.html in Sir's browser + holdings.csv / user_profile.json via FileReader (private, local)
        |  1-click prompt export                                         [TARGET]
        v
Claude: 07:45 digest (scheduled) -> 08:00 brief (Sir pastes digest + FE/ET/Mint articles)
```

### 3.2 Architecture decisions

| # | Decision | Why |
|---|---|---|
| AD1 | Core scope first (scorer, planner, triage, daily latest.json, 8 AM brief). Other register items are phased, not dropped. | Decision value soonest |
| AD2 | Daily end-of-day pipeline on GitHub Actions in the private repo. No server to run. | Free, auditable; Sir never runs Python |
| AD3 | Zero private data on any server. Holdings stay in the browser; an optional encrypted vault file (WebCrypto) is a target. Vercel SSO is the access layer. The Node login wrapper was retired 7 Dec 2026. | Privacy by design |
| AD4 | Python is the source of truth for maths. Browser JS does only private-data maths and must match shared test vectors. | Stops Python/JS drift |
| AD5 | Daily, not hourly. Intraday only with a licensed feed Sir approves. | Free intraday data is not licensed for this use |
| AD6 | AI proposes, code decides. Deterministic code computes every number. A separate fresh agent does the independent audits. | Reproducible numbers |
| AD7 | News = RSS headlines + NSE filings + articles Sir pastes. Telegram/newspaper PDFs parked until publisher rights exist (`engine/pdf_pipeline.py` kept for that day). | Publisher terms |
| AD8 | No order execution in this project. | SEBI retail algo framework; Sir's rule |
| AD9 | Evolve the v3 design. Never restart the website. | Requirement V010 |
| AD10 (Dec) | Data for CI only from NSE archives, AMFI and MFapi. No yfinance, bfinance, financeindia or live `www.nseindia.com/api/` in CI. | 403/429 from cloud IPs; robots.txt; scraping risk |
| AD11 (Dec) | Model = 50% quality + 50% volatility-adjusted momentum, rank-based. News veto. NIFTY 50 below its 200-EMA = no new buys. Semi-annual rebalance. | NSE factor-index evidence (spec section 3) |
| AD12 (Dec) | Claude replaces Google AI Studio and the ChatGPT automations. | Sir's decision, 6 Dec 2026 |
| AD13 (7 Dec) | Cron data = NSE official MCP endpoint (primary) + AMFI + MFapi. News and filings are read by Claude (07:45 digest). If the cron fails, the digest still reads prices through the NSE connector, and a manual browser download is the last resort. | Probe on GitHub Actions: archives and BS blocked, MCP/AMFI/MFapi work (spec section 2.0) |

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
                           banks/NBFCs, D16 PROPOSED); PEER_GROUP_TOO_SMALL below model.json min_peer_group (5)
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
  inputs/red_flags.json    written by the 07:45 digest; adverse events veto BUY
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

**TARGET (not built yet):**
1. Securities master and a stored 3-5 year price history (needed by the backtest)
2. Manual-file parsers for `sec_bhavdata_full` / legacy `cm..bhav` (archives are blocked from GitHub)
3. `engine/backtest.py`
4. `engine/triage.py` (local only)
5. `verification/TEST_CASES.md`
6. Dashboard: FileReader import, cash planner, triage view, prompt exporter, reading data/latest.json
7. The 07:45 digest writing `engine/inputs/red_flags.json` to the repo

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
* **Backtest history (Phase 4, before any real money): human-reviewed only.** The rest of this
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
| india-quant-engine | engine work: ingest, scoring, costs/tax constants, backtest, run_daily, cron, latest.json |
| india-wealth-dashboard | website: FileReader import, cash planner, triage view, prompt exporter, privacy, Vercel |
| daily-8am-premarket-advisor | the 8:00 AM IST brief before the 9:15 open |
| india-745-morning-digest | the 7:45 AM IST weekday digest: NSE closes, filings, Business Standard headlines |
| india-backtest-auditor | independent re-check of every backtest before real money |
| india-tax-year-end | January-March checklist: loss and gain harvesting, PPF/NPS, deadlines |

Shared contracts that must change together:
* `latest.json` schema 2.0: engine, dashboard, advisor.
* Triage rule table and vectors TV1-TV10: engine, dashboard.
* Backtest report contract 1.0: engine, auditor.
* `engine/config/costs_tax.json`: engine, plus dated copies in the auditor and tax skills.

Connectors:
* **nse-bhavcopy** (`https://mcp.nseindia.in/bhavcopy/cm/mcp`): about 5 years of end-of-day data.
* **NSE_cm-market** (`https://mcp.nseindia.in/cmmkt/mcp`): 1-3 minutes delayed.
* NSE terms for both: "for information and learning", not trading or investment advice.
* GitHub (this repo) and Vercel.
* Not fetchable by Claude (tested 6-7 Dec 2026): Financial Express, Economic Times, Mint,
  Moneycontrol, BusinessLine, and all e-papers (login). For a deep read, Sir uploads today's
  e-paper PDFs or screenshots (or pastes article text) into the 8 AM chat. The advisor skill
  scans every page and analyses only what touches holdings, watchlist, sectors, rates or policy.

Scheduled task:
* **India 7:45 AM market digest**: Mon-Fri 07:45 IST (`CRON_TZ=Asia/Kolkata 45 7 * * 1-5`).
* Runs in the cloud with a push notification, on the public watchlist RELIANCE, TCS, INFY,
  HDFCBANK, ITC, SBIN. It never uses holdings.
* To change the watchlist, edit the task's prompt and the skill's `references/watchlist.md`
  together.

**Daily routine (IST):**
1. 07:30: engine builds `latest.json` [TARGET].
2. 07:45: digest arrives on Sir's phone.
3. 08:00: Sir exports the dashboard prompt [TARGET], pastes the digest, uploads today's
   FE/BS/ET/Mint e-paper PDFs or screenshots, and gets the brief.
4. 09:15: market opens. Model ranks change only at the semi-annual rebalance. Red flags are
   verified on the exchange filing first.

## 7. Development plan

Each phase ends at an audit gate (section 8). No phase builds on a failed gate. A trustworthy
BUY label needs 8-12 elapsed weeks of paper tracking after the backtest passes.

**Phase 0 - Stabilise and secure: DONE (6-7 Dec 2026)**
* Personal data purged and history reset.
* `code_review/` and the ZIPs deleted.
* Docs consolidated into the two masters.
* Requirements cut to 140 after 5 withdrawals.
* Not done yet: CI on push (moved to Phase 1) and register status columns (moved to Phase 5).

**Phase 1 - Data foundation (in progress; WP 1.2, 1.5, 1.6 input side and 1.8 DONE 7 Dec 2026; WP 1.7 engine side DONE on branch `phase1/wp17-fundamentals-bank-model`, data rows pending D3)**

| WP | Work | Output |
|---|---|---|
| 1.1 | Securities master: symbol, ISIN, series, listing and delisting, symbol changes | Universe beyond the fixed default list |
| 1.2 | Price ingest from the NSE MCP endpoint (`engine/sources/nse_mcp.py`): bulk quotes, index snapshot/history, stock history and corporate actions; trade date checked; retry; every day stored. The existing UDiFF parser stays for manually downloaded files | 3-5 years of prices |
| 1.3 | Corporate actions from bhavcopy jumps + NSE `Corporate_action.xml`, with human review | Adjusted series |
| 1.4 | Index closes (`ind_close_all`) + NIFTY TRI files with manifests | Regime gate + benchmark |
| 1.5 | AMFI NAVAll + MFapi history | NAVs |
| 1.6 | News veto inputs: the cron cannot reach NSE filings RSS or BS RSS, so the 07:45 digest supplies red flags; the engine accepts a `red_flags` file the brief can paste | News veto inputs |
| 1.7 | Fundamentals: `engine/inputs/fundamentals.csv` and `fundamentals_financials.csv` (public figures, committed) from annual reports / exchange filings, with source + asof per row. **Engine side DONE (7 Dec 2026):** `engine/fundamentals.py` validates every row and `python engine/fundamentals.py check` lists problems and watchlist symbols without a row; `pipeline_status.fundamentals_file` / `fundamentals_financials_file` say ok, stale, failed or disabled (header only = disabled, "no sourced rows yet"). **Data rows PENDING (D3):** both files are header only, so every stock stays INSUFFICIENT_DATA | Quality inputs (no free cloud source exists) |
| 1.8 | `build_latest.py`, validator, `run_daily.py --dry-run`, `.github/workflows/daily_run.yml` (07:30 + 23:30 IST), CI on push | The live daily job |

**Phase 2 - Analytics core**
* Already built: scoring model and cost/tax engine.
* Remaining:
  * bank/NBFC model: engine code written as D16 (PROPOSED, awaiting Sir); needs Sir's yes and sourced rows
  * ledger from broker exports (FIFO lots, XIRR with a multi-root guard, TWR)
  * cash planner and triage in Python, matching the JS
  * 0.033%/day goal monitor (section 11)
  * fund lab (rolling returns, TER, exit loads, overlap)
  * shared Python/JS test vectors

**Phase 3 - Website v4**
* Split v3 into modules with a strict CSP.
* Add the FileReader import and an optional encrypted vault.
* Pages: Today, Portfolio, Triage, Planner, Watchlist, Fund lab, Backtests, Paper journal,
  Decision log, Register.
* Add the 8 AM prompt exporter.
* Playwright tests at 1440 px and 390 px, plus an accessibility scan.

**Phase 4 - Research validation**
* `backtest.py` per the spec (section 4), on a point-in-time Nifty 200 universe.
* All 3 weight variants, pre- and post-tax, against the NIFTY 50, Momentum 30 and Quality 30 TRI.
* Report written to contract 1.0.
* PASS counts only after **india-backtest-auditor** confirms it in a fresh chat.

**Phase 5 - Operate and paper-track**
* Freshness alerts and a run log.
* Paper portfolio built from BUY labels, with a weekly report.
* Decision log with outcomes.
* Runbook and a backup/restore drill.
* Requirements register status and evidence columns.

**Phase 6 - Optional, only on Sir's decision:** licensed intraday prices,
rights-cleared newspaper PDFs, broker read-only sync, email alerts.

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
| A1 Privacy and repo baseline | end of Phase 0 | 0 personal-data hits in the repo or its history. Done 6 Dec 2026; CI scanner still to add. |
| A2 Data and sources | end of Phase 1 | Every source ok or disabled with a reason; 10 corporate-action spot checks |
| A3 Calculations | end of Phase 2 | All verification layers pass (independent agent) |
| A4 Tax, costs, regulation | end of Phase 2 | Every rule sourced and dated; worked examples match (independent agent; Sir's CA optional) |
| A5 Web security and privacy | end of Phase 3 | 0 foreign requests; no private data on a server |
| A6 UX and accessibility | end of Phase 3 | WCAG 2.1 AA; Sir's routine under 5 minutes |
| A7 Model and backtest validity | end of Phase 4 | india-backtest-auditor AUDIT_CONFIRMED + manual checks M1-M12 |
| A8 Operations | start of Phase 5 | 10/10 scheduled runs ok or alerted; restore works |
| A9 Final acceptance | after paper tracking | Every register row Verified, Live, Superseded or Blocked-with-reason |

Acceptance rule for any code task: paste the exact `pytest` summary and a dry run of
`engine/run_daily.py`. Until that file exists, use the Python steps of `run_daily.ps1` on the
synthetic snapshot.

## 9. Deliverables (22)

| # | Deliverable | Status |
|---|---|---|
| D-01 | Engine v1: data layer, securities master, corporate actions, scorer, regime, cost and tax, ledger, planner, triage, fund lab | Partly built (scorer, cost/tax) |
| D-02 | `run_daily.py` + latest.json builder/validator | Target |
| D-03 | Portfolio backtester + walk-forward + benchmark reports | Target |
| D-04 | Website v4 | Target (v3 live with demo data) |
| D-05 | GitHub Actions: CI + daily job + alerts | Target |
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
| D-18 | `verification/TEST_CASES.md` | Target (template in the engine skill) |
| D-19 | Audit reports A1-A9 | A1 done |
| D-20 | Paper-tracking report | Target |
| D-21 | Claude skills in step with the code | 6 skills, current |
| D-22 | Project Instructions updated | Sir is updating them |

## 10. Decisions

**Closed:**
* D1: core first.
* D4: Vercel with SSO, no private data on it.
* D5: personal data removed.
* D9: AI Studio dropped.
* D14: triage triggers on a loss above 15% OR above Rs 3 lakh.
* R16: old 50/25/25 formula superseded.
* Model, data and schedule: AD10-AD13.
* D15 (7 Dec 2026): split/bonus adjustment is automatic (NSE's adjustmentFactor) for the daily
  `latest.json`, and human-reviewed for backtest history (section 5). Accepted risk: a wrong NSE
  factor distorts one stock's score for a day; the bulk-quote cross-check catches most such cases.

**Proposed (code ready on a draft PR, NOT accepted until Sir says yes):**
* D16 (7 Dec 2026) - bank/NBFC model. PROPOSED, awaiting Sir.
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
    and are not ranked. Today's watchlist has only 2 lenders, so they would stay unranked
    until the Nifty 200 universe (D12) is in place.
  * Sanity ranges on the inputs (typing-error guards, not quality judgements): ROA -20..20,
    ROE -100..200, NPA and CRAR 0..100, net NPA % never above gross NPA %, P/B > 0 or blank.
  * Switch: `financials_model` in `engine/config/model.json` (true on the PR). If Sir says no,
    set it to false and lenders go back to SECTOR_MODEL_MISSING; nothing else changes.
  * Not yet evidence-based for India: the backtest (Phase 4) must test it like everything else.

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

**Open (recommendation used unless Sir decides otherwise):**

| ID | Decision | Recommendation | Needed by |
|---|---|---|---|
| D2 | Hourly intraday prices | End-of-day only until the core is proven | Phase 6 |
| D3 | Fundamentals source/budget | Manual CSV from filings first; paid vendor only if coverage fails | Phase 1 |
| D6 | Broker transaction history (redacted: no PAN or client code) | Provide exports for true returns and tax lots | Phase 2 |
| D7 | Role of the 0.033%/day goal | Show per-lot after-cost alert AND an annual hurdle; compound by default | Phase 2 |
| D8 | Newspaper PDFs | Manual paste + RSS; revisit only with written rights | Phase 6 |
| D10 | ChatGPT-era requirements (V012-V019 account move, V079-V080 Work mode, V081-V083 voice) | Mark superseded, keep the wording | Phase 5 |
| D11 | Personal planner inputs (emergency months, expenses, regime, slab, risk limits) | Sir fills the private profile once | Phase 2 |
| D12 | Universe | Nifty 200 for the model; watchlist for the digest | Phase 1 |
| D13 | When BUY labels may use real money | After auditor PASS + 8-12 weeks paper tracking, start at 5% | Phase 5 |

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
3. Vercel deploys every push to `main` with SSO on. Run the privacy checklist (dashboard
   skill) before pushing anything under `website/`.
4. No broker, Sheets, Telegram or AI API secrets anywhere in the repo. There is no real-order
   capability. Never assume consent to connect a whole Google account.
5. Raw newspaper PDFs are never stored in the repo. If the parked PDF pipeline is ever used,
   it needs rights first and deletes temporary files within 24 hours. Original Telegram posts
   are never touched.
6. Scheduled cloud tasks see public data only (the watchlist), never holdings.
7. Never store private amounts in Claude memory or in this repo.

## 13. Risks and assumptions

| Risk | Mitigation |
|---|---|
| No free point-in-time fundamentals (half the score) | Manual CSV from filings; label gaps INSUFFICIENT_DATA; re-weight only after the backtest |
| NSE blocks cloud downloads (archives ARE blocked, tested 7 Dec 2026) | Use the official MCP endpoint (works); the digest reads prices through the connector if the cron fails; manual browser download + attest as last resort; weekly probe-sources run as an early warning |
| Scheduled runs start late | Run at 07:30; the brief flags STALE |
| Overfitting | 3 frozen variants, out-of-sample year, independent auditor, paper tracking |
| Tax or cost rules change | Dated entries in `costs_tax.json`; check every April, after each Budget, and each quarter for PPF |
| Privacy slip | `.gitignore`, latest.json validator, CI scanner (target), audits A1/A5 |
| Scope creep from 140 items | Phase gates; register shows what is deferred |
| Momentum crashes (e.g. Sep 2024 - Apr 2025) | Satellite cap; regime "no new buys"; core in index funds |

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
    horizontal overflow at 390 px: fix it in Phase 3.
  * The Node login wrapper passed 10 local checks (401 for anonymous users, session cookies,
    logout). It was retired 7 Dec 2026, since Vercel SSO does that job.
  * A Replit project (`DeepGiftedFormat`) was never published. Google Sheets tracker tabs
    existed but were never synced. Neither is part of this project now.
* **Known limits recorded then, still true until Phase 1-4:**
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
* **7 Dec 2026:** three new skills, the 07:45 digest scheduled, and docs consolidated into
  the two masters.

## 15. Where the old documents went (coverage map, 7 Dec 2026)

| Retired file | Content now in |
|---|---|
| `01_FINAL_USER_DECISIONS.md` | Sections 2, 3, 10, 11 (all October decisions plus the Dec update) |
| `02_IMPLEMENTATION_REALITY_CHECK.md` | Sections 1, 4, 14 |
| `documentation/TECHNICAL_ARCHITECTURE_AND_DECISIONS.md` | Section 3 (current), 11 (0.033% maths), 14 (October design, superseded) |
| `documentation/SECURITY_AND_DATA_HANDLING.md` | Section 12 |
| `documentation/2026-10-25_UI_V3_RELEASE.md` | Section 14 (UI v3) and 7 (Phase 3) |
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

