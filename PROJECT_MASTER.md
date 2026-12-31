# Financial_Calculator - Project Master (short since 29 Dec 2026)

**The operations runbook moved: [README.md, "Operations runbook"](README.md#operations-runbook).** Part 5.2 with its parts A to G is there, under the same numbers.
If a link in the daily e-mail brought you here, go there.

This file was the one big document until 12 Dec 2026. The files in `plan/` took over; on 29 Dec 2026 (D49, G107, G108, G136) everything that another file
holds was taken out. What is left is what no other file holds. Where this file and a `plan/` file differ, the `plan/` file wins.

**The last full text** (2,781 lines): `git show c107f56:PROJECT_MASTER.md`. It is a record of its day, with statements that are no longer true.

## Where each old section is now

Comments in the code, the configs and the records cite the old numbers ("PROJECT_MASTER section 10.15", "PM 10.5"). They mean:

| Old section | Was | Now |
|---|---|---|
| 1, 7, 14 | status, development plan, history | `plan/Development_Report.md`; what is open: `plan/Plan.md` 3z and 4.2 |
| 2 | goal and principles | `plan/Decision_Register.md`, section H (G1, P1 to P9) |
| 3 | architecture, daily timeline | the timeline: README.md, runbook 5.2 part A; decisions AD1 to AD17: register, section D |
| 4 | repository map | `git ls-files`; what each part does: `plan/Development_Report.md` 3A to 3C |
| 5, 5.1, 5.2 | how to run things, health check, runbook | README.md, "Operations runbook", same numbers |
| 6 | skills, connectors, the 09:30 Claude reader | `plan/Development_Report.md` 3B.1, 3B.2 and 3B.10 (the Claude reader ended on 23 Dec 2026, D142, D160); contracts C1 to C6: register, section H; what must change together: below |
| 7.1 | audit of 9 Dec 2026 and Jay's decisions 1 to 28 | register, sections F (Dec1 to Dec28) and I.2; `plan/Audit_report.md` |
| 7.2 | batches 6A to Z | register, sections E (D36 to D46), I.3 to I.6 and J |
| 8 | how numbers are checked, audits A1 to A9 | below |
| 9 | the 22 deliverables | register, row DL-01..22 |
| 10.1, 10.2, 10.9 | decisions AD and D | register, sections D and E |
| 10.3, 10.4 | choices S1 to S12, B1 to B8 | register, section I.1 |
| 10.5 | results and choices W3 to W5, audit batches 1 to 6 | register, sections I.1 and I.2; data facts: `RESEARCH_UPGRADE_SPEC.md`, "Store facts"; results: the reports on branch `backtest-log` |
| 10.6 | checks of 7 and 8 Dec 2026 | the `source` lines of the configs; what is still an assumption: `RESEARCH_UPGRADE_SPEC.md` section 9 |
| 10.7, 10.8 | R1 to R12, decisions 1 to 28 | register, sections F and G |
| 10.10, 10.12 to 10.18, 10.20 | choices of batches 6A, O, 6C, B3, B2, B4, audits A and B | register, sections I.3 to I.6 |
| 10.11 | rules in force | `CLAUDE.md` and the register |
| 10.19 | audit of the backtest report of 11 Dec 2026 | register, section I.6 (BA rows); newer: D158, D169 |
| 11 | requirement notes | below |
| 12 | security and privacy | register, section H (PR1 to PR9); `CLAUDE.md` rules 4 and 5 |
| 13 | risks | below |
| 15 | where the documents of October 2026 went | all in the history: `git log --all -- <path>` |
| 16 | links | below |

## 6. What must change together

| Contract | Who uses it |
|---|---|
| `latest.json` schema 2.1 (`website/data/contract_latest_2_1.json`, `engine/validate_latest_json.py`) | engine, website, skill daily-8am-premarket-advisor |
| Triage table and its vectors TV1 to TV10 (`website/data/test_vectors.json`) | engine, website |
| Backtest report format | engine, skill india-backtest-auditor |
| `engine/config/costs_tax.json` | engine, website; dated copies in the auditor and tax skills |
| Newspaper facts format (`engine/news/schema.json`) | Gemini reader, engine, website |

## 8. Verification and audits

Every number passes three checks: an example worked by hand, an independent second calculation, and a comparison with a real figure where one exists.

| Layer | Method | Pass when |
|---|---|---|
| Worked examples | Hand or published references (Excel XIRR, Wilder RSI/ATR, tax examples) | Exact (money to Rs 0.01, rates to 1e-6) |
| Shared vectors | One JSON of inputs and outputs, run by Python and by the browser code | Same answers |
| Independent recalculation | Second implementation (for example the auditor skill) | Within tolerance; differences looked into, never averaged |
| Property tests | Size never above cash; no BUY with missing data or a regime other than RISK_ON; NPV at the XIRR = 0 | 0 counter-examples |
| Reconciliation | Bhavcopy close vs NSE; MFapi vs AMFI; adjusted series vs known split dates; TRI vs NSE Indices | Differences logged, none silent |
| Look-ahead tests | Change future data; past signals must not move | 0 changed signals |
| Backtest sanity | No trade = cash yield; buy and hold = TRI less costs; same hash when run again | All pass before a number is reported |
| Cost and tax | Worked trades vs a real (redacted) contract note and the rule texts | To the rupee |
| Pipeline | Planned faults: source down, bad file, holiday, same day twice; `--dry-run` | Fails closed; still writes a valid list |
| Website | Headless browser, network log, CSP, axe | 0 script errors, 0 foreign requests, 0 serious accessibility issues |

**Audits of the first plan** (the names are still used; open parts: gaps G076, G084, G090):

| Audit | What | Pass when |
|---|---|---|
| A1 | Privacy and repo | 0 personal data in the repo or its history (6 Dec 2026; since then `engine/ops/secret_scan.py` in every check) |
| A2 | Data and sources | Every source ok, or off with a reason; 10 corporate actions checked by hand |
| A3 | Calculations | All layers above pass |
| A4 | Tax, costs, regulation | Every rule with source and date; worked examples match |
| A5 | Web security and privacy | 0 foreign requests; no private data on a server |
| A6 | Use and accessibility | WCAG 2.1 AA; Jay's routine under 5 minutes |
| A7 | Model and backtest | the auditor skill and checks by hand; a quality score that Jay reads, not a lock (D13) |
| A8 | Operations | first 10 live days: every run ok or alerted |
| A9 | Final acceptance | every requirement and register row with a true status |

Since 20 Dec 2026 audits are Google AI Studio chats that Jay runs (D148, D228 to D231).

## 11. Requirements notes that must stay visible

All 140 requirements, in Jay's words, are in `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv`. O042, V069, V070, V072 and V074 were withdrawn on 6 Dec 2026; the IDs of the
others are unchanged. New wishes are new dated rows; the first six columns are never changed. These notes settle conflicts in the original wording:

* **0.033% per calendar day** is the final stock goal; it replaced 0.021%. About 0.99% in 30 days. Compounded, (1 + 0.00033)^n - 1: 30 days = 0.99475%, a year = about 12.8%.
  Simple: a year = 12.04%. Jay did not settle which, so both are shown. It is a threshold to watch, never a promised return, and it is judged after all costs and tax.
* **Market timing:** 09:30 or 10:00 were wished refresh times, not market hours. NSE trades 09:15 to 15:30 IST.
* **Expert opinions:** Jay said not to question experts, and also asked for a check against filings and no blind agreement. So expertise is evidence, not proof (D18, D19): every view is
  shown with its source and earns weight only through the scorecard.
* **Selling at a loss:** Jay showed reluctance but set no ban. An unfinished sentence is not a rule; the triage rules (`RESEARCH_UPGRADE_SPEC.md` section 6) apply.
* **Bots:** parallel workers were asked for, not a fixed number.
* **Storage:** the "20 GB" was never confirmed as a real quota.
* **Privacy and reach:** the address may be reachable from everywhere, the holdings must never be readable by others.
* **Advice and orders:** serious, specific guidance, but the system never places an order (O038, V058).
* **Account moves:** nothing may depend on an old AI account.

## 13. Risks and assumptions

Only what is true on 29 Dec 2026. What ended with the private repo, the service account, the Claude reader or the first data repairs is in the last full text.

| Risk | What is done about it |
|---|---|
| **The model has no proven edge** (22 Dec 2026, D158): 11.78% a year after costs and capital-gains tax against 10.41% for the NIFTY 50 TRI, but t 0.18 where 3 is needed, and random picks with the same rules did better in about two of three runs | 0% real money in own stock picks until the switch-on rule is met (D39); index funds stay the core; the paper clock is the forward test, with an end rule after 24 months |
| Momentum falls harder than the market (Sep 2024 to Apr 2025) | "No new buys" regime, stop-loss (D22b), index funds as the core |
| The quality half is coarse and changes only in June and December: membership in NSE's lists, not our own ratios; most stocks share one value | Lists older than 7 months = no new buys (S3); own score decided (D218) |
| A pledge can go unreported: it is no gate (D12), and NSE's pledge data has no free table | A rise counts as a red flag when a filing, SEBI, RBI, IBBI or a paper reports it |
| The list speaks of the last close: it comes out before the open (D215), or during market hours after a late paper, when prices have moved | The list says so; live-price check from 09:15 on; the backtest also shows a purchase at the day's average price |
| Algo strategies overfit | ACTIVE only with a measured edge after costs; shown as research |
| Price gaps: NSE's price service gives a bond row instead of the share on some days (107 stocks) | Marked, never guessed; the backfill by hand is stopped (D210) |
| GitHub's own clock is hours late or silent | The Apps Script timer starts every job; GitHub's clock is only the fallback; the health check reports what is missing |
| The timer's GitHub token ends | HTTP 401 and a mail; runbook part C says how to renew it |
| Tax or cost rules change | Dated entries with an end date; mail 14 and 3 days before |
| The reader misreads a call or a name | Fixed form, check against the page, own list of names, SUSPECTED until a filing confirms it; prices from calls stay UNVERIFIED |
| Newspaper tips have weak, short-lived value | Priced at the next open; a view alone never makes a BUY |
| Small official actions (for example an RBI penalty on a large bank) block buys for 30 days | Decided (D20); the length is a design choice |
| Where the newspaper PDFs come from | Jay's own subscriptions; only facts are kept |
| A key file was committed on 7 Dec 2026; old commits still show it | The key was deleted at Google on 12 Dec 2026; accepted by Jay (D75); never a key file again |

Assumptions: Jay does not run code; free official sources stay available; the tool never places an order.

## 16. Links

| Topic | Link |
|---|---|
| NSE all reports (bhavcopy) | https://www.nseindia.com/all-reports |
| NSE historical archives | https://www.nseindia.com/static/resources/historical-reports-capital-market-daily-monthly-archives |
| NSE corporate filings / actions | https://www.nseindia.com/companies-listing/corporate-filings-actions |
| NSE MCP (terms) | https://www.nseindia.com/nse-mcp |
| SEBI retail algo framework (NSE summary) | https://www.nseindia.com/static/trade/platform-services-non-neat-decision-support-tools-algorithm-trading |
| Nifty TRI history | https://www.niftyindices.com/reports/historical-data |
| AMFI NAV download | https://www.amfiindia.com/net-asset-value/nav-download |
| RBI | https://www.rbi.org.in/ |
| Groww trade API (paid; not used) | https://groww.in/trade-api |
| Other tools (ideas only) | https://www.screener.in/features/ ; https://trendlyne.com/features/matrix/ ; https://in.tradingview.com/features/ ; https://web.stockedge.com/plans ; https://primeinvestor.in/reports/whats-changing-at-primeinvestor-faq/ ; https://www.portfolio-performance.info/en/ ; https://zerodha.com/products/console ; https://github.com/ghostfolio/ghostfolio ; https://legacy.portfoliovisualizer.com/ ; https://portfoliocharts.com/charts/ ; https://www.backtrader.com/docu/slippage/slippage/ ; https://www.quantconnect.com/docs/v2/lean-engine/getting-started ; https://vectorbt.dev/ |
| First website look (ideas only) | https://jimo.ai/product/ai ; https://www.awwwards.com/websites/ui-design/ |
