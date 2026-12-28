# MarketMind - Future development: the researched plan for the future steps (workflow steps 9-10)

> **Build order and names: `plan/Plan.md` (D91, 14 Dec 2026; re-planned 16 Dec 2026 as a queue Jay drives plus dated gates, D104).** This file is now the detailed spec per gap ID; its batch names are old names (mapping: `plan/Plan.md` section 5).

> **28 Dec 2026 (D213-D227):** the 14 points of the new plan are in `plan/Plan.md` 3y, the order of work in 3z (D228; gaps G383-G400). They come before everything in this file. Batch F1-1 (full articles from websites, G015) is parked by D214 until Jay asks again.

**Workflow steps 9-10 (Jay, 13 Dec 2026).** Read `plan/Decision_Register.md` first. This file is the researched build plan
for every gap whose "Goes to" in `plan/Gaps_list.md` section 18.1 is 9-10 (12 rows: G014, G015, G019, G054, G068, G069,
G077, G079, G081, G112, G113, G114), the future part of the 5 split rows (G022 series rule, G053 variant engines, G071 MF
review page, G104 builds, G110 coverage), the G036 adoption, and the new rows found in this step (G130, G131, G132; G133
goes to step 8). What `plan/Development_SoFar.md` already plans is NOT planned again here; it is only named as a
dependency. **Nothing here is built before step 14** (CLAUDE.md, D48): step 14 starts after step 13 has finished
`plan/Development_SoFar.md` (its final audit A4 closed), and then builds this file batch by batch, in this order, one
batch at a time. All times IST.

* **Checked on:** `main` `2b43513` (13 Dec 2026). Fresh clone on that commit: see section 12 for the pytest and dry-run
  lines. Every batch below must keep both green and add its own tests.
* **Sources:** `plan/Gaps_list.md` section 18 (18.1 rows: solution, files, test, size, dependencies - not repeated
  here; read the 18.1 row of each gap ID), `plan/Decision_Register.md` (incl. I.7 ST7-1..ST7-10, I.8 ST8-1..ST8-4, D79,
  D80, D81, and the new I.9 ST9-1..ST9-5), `plan/Development_SoFar.md` (batches B0a-B8, audit slots A1-A4, minutes
  section 3, order changes section 8, coverage section 11), `plan/Audit_report.md`, `plan/Development_Report.md`,
  `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv`, CLAUDE.md; outside sources in section 5 (each with the date read).
  `PROJECT_MASTER.md` and `RESEARCH_UPGRADE_SPEC.md` are short since 29 Dec 2026 (D234); their last full texts: `git show c107f56:<file>`.
* **How it was made (skills):** superpowers:writing-plans (this plan); india-quant-engine (engine rows),
  india-wealth-dashboard (website rows); web search / fetch for the outside facts (no Firecrawl, D34); file:line checks on
  `main` by the lead; superpowers:verification-before-completion and one independent verifier agent (section 12) before
  the merge. No engine code changed.

## 0. Global constraints (every batch; each is a decided rule)

All of `plan/Development_SoFar.md` section 0 applies unchanged (no order execution; no fabricated numbers; allowed
sources only; privacy; one Claude scheduled task; weekday quiet window 09:15-11:15 IST - no build session, merge or
dispatch in it; build process AD16 / rule 9; audit after every 2 batches, D46; Actions money Rs 0, D81; new gaps get a
new row, next free ID now G168; no new `.md` file; Jay deletes merged branches, D59). Added for step 14:

* **Site terms gate (ST9-1, from D51 "no bypass" and CLAUDE.md rule 3).** A news site's article body is fetched only
  when its robots.txt allows the path AND its terms of use, read and dated by Claude, do not forbid automated reading.
  Otherwise the item is the title and link only, marked `TERMS_BLOCKED` or `ROBOTS_DISALLOWED`, exactly like `PAYWALLED`.
  Terms are re-read every 6 months (dated in `engine/config/web_sources.json`).
* **Research runs cost no Actions minutes (ST9-2).** Variant, walk-forward and comparison backtests run in the Claude
  build session on a checkout of `market-data`; only the result files are pushed to `backtest-log` (a data-branch push
  starts no CI).
* **The reader prompt is pasted once (D53).** No step-14 batch changes the 09:30 reader prompt. G113's prompt line rides
  in B7-3 if Jay answers #10 by step 12 (ST9-4); otherwise it needs Jay's own yes to a second paste.
* **Jay's "now" for G015 (D51).** F1-1 needs only B2-1 (G116) and B3 (G018, G023). If Jay wants it before step 14,
  step 12 can move F1-1 into step 13 right after A2 (no code conflict once B4 has merged). This plan keeps it first in
  step 14, as 18.2 orders.

## 1. Summary

| Batch | What it builds (plain words) | Gap rows | Size | Code PRs | Est. Actions minutes (build) | Waits for |
|---|---|---|---|---|---|---|
| **F1** | Web articles where the site allows it; news-vs-filings check; surveillance-series note for holdings outside the store; the after-6-Jan newspaper decision recorded | 6 (G015, G019, G022 series rule, G014; new G130, G131) | L | 3 + 1 docs | ~90 | #18 (G015 site list), #2 (G014), #1 (G019 after 6 Jan - works either way) |
| **F2** | Quality-score adoption; the research variant engines, D44 families, walk-forward, circuit-hit list; per-strategy paper sub-ledgers and the R2 change; honest numbers on the site; MF review page; tax features | 9 (G036 adoption, G053 engines, G054, G068, G069, G079, G071 page, G077; new G132) | L | 6 (+1 after R2) | ~150-180 | #3 (G036), #7 (G053 list), #11 (extra variants), #14/R2 (G069), #19 (G132) |
| A5 | Independent audit of everything built in steps 13-14 so far (D46) | - | - | 0-1 | ~25 | - |
| **F3** | Morning guide + dated latest.json history; market context; printed page numbers; V022 / V028 / V029; the PC fallback runner plan | 5 (G081, G114, G113, G104 builds, G112) | M | 2-4 | ~55-110 | #12 (G114), #10 (G113), #9 (G104), D46 "operational" + D70 (G112) |
| A6 | Final independent audit; G110 coverage re-run; closes step 14 and D50 | G110 | - | 0-1 | ~25 | - |
| **Total** | | **20 rows + G110** | | **~13** | **~345-455** | |
| *F4 (proposed, D85)* | *Jay's additions S1-S17 (section 13): case against, chart / GTT / risk-sized quantity helpers, sector trend, setup grade, portfolio check, sector checks; the other S-items fold into F2-2 / F2-3 / F2-4 / F2-5* | *16 (G144-G155, G164-G167; S15 rewrites G151)* | *M* | *5-6* | *~134-160 (+6-24 in F2)* | *Jay's order (D85); G148 probe* |

A row split across batches is counted where its part is built. The full mapping is section 11 (G110 coverage table).
Once everything runs, the new daily jobs add about 90-180 Actions minutes a month (about 200-400 with V022 option (a)) on
top of the daily chain - section 3.

## 2. Open choices for Jay (listed once; each batch works whichever option he picks, or is marked "waits for #N")

**Answered 13 Dec 2026 (register D82): Jay accepted every recommendation below (with the `plan/Gaps_list.md` 18.4 "Step 12" changes); each batch builds the recommended option. Later choices follow D83; no completion dates, build as soon as possible (D84).**

Facts and options: `plan/Gaps_list.md` 18.4 (and section 5 below for #18, #19). Recommendations unchanged from step 7 /
step 8 unless marked.

| # | Choice | Recommendation | What in steps 9-10 waits on it |
|---|---|---|---|
| 1 | Free NSE-filings route after 6 Jan (R.1b) | **(a)** runner fetch + deterministic builder [High that it works today; Medium that NSE keeps allowing runners]. **New fact (13 Dec 2026):** NSE's website terms forbid systematic automated collection "on or in relation to" its website; the RSS feeds' own terms were not read - gap G133: Claude reads them before step 12 (so Jay decides with the fact) and records them in B7-2; the same clause also bears on the 09:30 reader's existing NSE filings fetch (D30). | F1-2 (G019) is built either way: with (b) every item gets `filing_match` NONE, reason FILINGS_MISSING, after 6 Jan. **Step 12 (G133 read, 13 Dec 2026):** NSE's RSS page lists 23 feeds on `nsearchives.nseindia.com/content/RSS/` with no feed-specific terms; the site Terms of Use apply. Recommendation stays (a) [Medium on the broad clause]. |
| 2 | Newspaper layer after 6 Jan at Rs 0 (R.4) | **(c)** papers MISSING after 6 Jan; web facts (G015, as far as #18 allows) and filings keep news alive [High] | F1-4 (G014): with (c) a register-only PR; with (d) one config line (`last_expected_day`). **Step 12:** new option (f) - keyword red-flag reader in Jay's own Apps Script (Drive OCR on parts of 2 MB or less) [Low-Medium feasibility]; recommendation stays (c). |
| 3 | Quality score for overlapping index lists (G036) | Run the comparison (B5-2) first; adopt (b) or (c) only if not worse on post-tax CAGR and drawdown [Medium] | F2-1 (adoption). **Step 12:** decide on method; the B5-2 run is only a no-harm check (post-tax CAGR, drawdown, turnover, tax, sector mix) - (b) if no material harm. |
| 7 | Research variants on the paper clock (G053) | Approve the five proposed variants before the clock's first quarterly look [Medium] | F2-2 builds an engine per registered variant; another list = other registry entries, same code. **Step 12:** variant 5 proposed as D44 family 5 (Alpha + Low-Vol 30 price-only), not "quality any-list". |
| 9 | V022 hourly refresh; V028 / V029 studies (G104) | V022 **(b)** cut; V028 / V029 **(a)** desk study [Medium] | F3-4. |
| 10 | Page numbers on newspaper facts (G113) | **(c)** p.N key + optional printed page [Medium]. **New (ST9-4):** answer by step 12 so the prompt line rides the single reader paste in B7-3. | F3-3 (or B7-3). |
| 11 | Research items Claude rejected (G054) | As listed in 18.4 #11 (walk-forward planned - it is requirement O034; residual momentum and Frog-in-the-Pan only if Jay picks (b)) [Medium] | F2-2 (which extra variants are added). **Step 12:** the walk-forward report is labelled "under 5 years - low power, information only". |
| 12 | Extra NSE MCP tools (G114) | **(b)** index P/E and market mood display-only; delivery quantity as a research-variant candidate [Medium] | F3-2. |
| 14 | Later, once numbers exist (R2, R3, R4, R8, D44, D70) | Not answerable today; R2 after G067 (B6-5), R3 / R4 / R8 / D44 after F2-2's report, D70 after D46 "operational" | F2-3 R2 part (G069); F3-5 (G112). |
| 17 | G091's planted failure inside the quiet window | **(b)** Jay presses "Run workflow" himself [Medium] | Nothing in steps 9-10 (step 13 B8 only). |
| **18** | **NEW (step 9-10): D51 full-article reading vs the sites' own terms.** Business Standard's terms forbid robots, spiders and scripts that scrape content and require obeying robots.txt; Mint's owner (HT Digital) bans robots, crawlers and scrapers except public search engines. The other sites' terms and every robots.txt are not verified yet (section 5). | **(a)** fetch the article body only where robots.txt AND the terms allow it; everywhere else title + link, marked TERMS_BLOCKED (ST9-1). Optional with it, **(b)** Jay writes to each publisher asking written permission for private, non-commercial, facts-only reading (Rs 0; a written yes moves that site to body-allowed, with the letter's date). **(c)** drop the full-article part of D51 and keep the D32 headlines. [High that BS and Mint forbid it today; Medium on the other sites until read] | F1-1: the gate and the site list. The workflow is scheduled only if at least one site allows bodies (ST9-3). **Step 12:** (b) stays optional; official government feeds (G139, PIB / CCI) are the lawful supplement; ET and FE terms could not be read (NOT VERIFIED). |
| **19** | **NEW (step 9-10): MF overlap for active funds (G132).** Requirement O024 asks for scheme overlap; no allowed source gives an active fund's holdings (rule 3 lists AMFI NAVAll and MFapi - NAVs only). Index funds are fine: their holdings are the index list from niftyindices (allowed). | **(a)** overlap only for index funds / ETFs; active funds show "overlap: no allowed source" [Medium]. **(b)** add the funds' monthly portfolio disclosure files as a new allowed source (rule 3 change; their terms read first). | F2-5 builds (a) always; (b) adds one loader. **Step 12:** new option **(c)** Jay loads the fund's monthly portfolio file (CSV) in his own browser - overlap in `wealth_core.js`, the file never leaves his device (AD3, no rule 3 change). (b) narrowed to AMFI's portfolio-disclosure files after a probe and a terms read, with rule 3's wording updated in the same PR (AD10 / AD13 allow AMFI and probed official sources; the files are a new dataset). Recommendation: **(a) + (c)** [Medium]. |
| **20** | **NEW (step 12): build F1-1 (web articles, G015) inside step 13 instead of step 14?** D51 says "now"; moving it changes the step order of D48. | **(a)** keep it in step 14 - titles keep coming from the D32 feeds and BS / Mint bodies are TERMS_BLOCKED; revisit only if the terms check finds a body-allowed site [Medium]. (b) build it right after A2 in step 13. | F1-1 timing only. |

## 3. GitHub Actions minutes (D81) - build cost per batch and running cost per month

**Facts** (from `plan/Development_SoFar.md` section 3, read 13 Dec 2026, not re-measured): a code PR costs about 14
minutes after B2-1 (PR run 12 + push run about 2), a fix push about 12, a docs-only PR about 2; the daily chain about
300 a month [Medium - 8 days]; the free allowance is about 2,000 Linux minutes a month ($12 at $0.006); per-job rounding
up to a whole minute (18.5).

**Per batch (build):** code PRs x 14 + one fix push per PR x 12 + verify-only workflows its paths trigger
(market-data about 5, fundamentals-probe about 2, redflag-probe about 2, news-reader about 1 - only when the PR touches
their trigger paths) + named dispatches.

| Batch | Calculation | Minutes |
|---|---|---|
| F1 | F1-1 14 + 12 + probe dispatch 2 + news-reader 1; F1-2 14 + 12 + news-reader 1; F1-3 14 + 12 + market-data 5; F1-4 docs 2 (a code PR of about 27 with #2 (d)) | ~90 (~115 with #2 (d)) |
| F2 | F2-1 2 (option a) or 33 (14 + 12 + market-data 5 + fundamentals-probe 2); F2-2 26 (research runs in the session, ST9-2); F2-3 26 (+14 for the R2 PR later); F2-4 26 + one benchmarks dispatch 2; F2-5 26; F2-6 26 | ~150-180 |
| A5, A6 | one fix PR each | ~25 each |
| F3 | F3-1 26; F3-2 26 + one MCP tools probe 2; F3-3 0 (in B7-3) or 27 (+ news-reader 1); F3-4 0 (#9 b) or 26; F3-5 0 | ~55-110 |

**Running cost once step 14 is done (per month, on top of the daily chain of about 300):**

| Job | Minutes a month | Note |
|---|---|---|
| Runner filings fetch (G013 / G119, built in B7-2 - only with #1 (a)) | ~65 | a step-13 cost, already counted in `plan/Development_SoFar.md` B7; repeated here so the monthly total is complete |
| Web articles (F1-1, G015) | 0-70 | 0 if no site allows bodies (ST9-3); else about 3 a weekday (Monday covers the weekend) |
| Dated latest.json history (F3-1, G081) | ~20-40 | a push step inside the existing morning / evening jobs; adds at most 1 rounded minute to each of about 42 runs |
| Four more TRI files in the weekly benchmarks job (F2-4, G079) | ~4 | about 1 a week |
| Per-strategy sub-ledgers (F2-3, G068) | ~0 | inside the evening run, seconds |
| V022 hourly re-quote (F3-4, only with #9 (a)) | 0 or 110-220 | 5 re-quotes a session, no re-rank |
| **Total new** | **~90-180 (about 200-400 with V022 (a))** | |

With the daily chain the total is about 390-480 a month (about 20-24% of the free allowance; about 500-700, 25-35%, with
V022 (a)) [Medium - daily chain and job sizes estimated, not measured]. The month-to-date minutes line (G092, B2-2)
shows the real figure; at 75% of $12 the next batch waits for the reset (ST8-3).

## 4. What every batch does the same way (acceptance checks)

`plan/Development_SoFar.md` section 4 applies word for word (register first; failing test written and run FIRST and its
output pasted; one sub-agent per branch, separate files only; fresh-clone `python -m pytest -q` and
`python engine/run_daily.py --dry-run` with the validator PASS line and schema 2.1; website PRs also
`node --test website/tests/test_wealth_core.mjs`; GitHub checks green; an additive latest.json field changes
`website/data/contract_latest_2_1.json` and the validator in the same PR; register and gap rows updated in the same PR;
branches listed for Jay to delete; rollback = revert the squash commit; data branches never rewritten). Added:

* A new daily source (F1-1) changes CLAUDE.md rule 3 and AD10 in the SAME PR (D51 says so), and only after the site's
  robots.txt and terms are recorded in `engine/config/web_sources.json` with the date read.
* Test files not on `main` today: `test_latest21.py` (new in B4-2), `test_validate_latest.py` (new in B6-4),
  `test_universe_classify.py` (new in B3-3) come from step 13; `test_web_articles.py`, `test_link_filings.py`,
  `test_circuit_hits.py`, `test_algo_subledger.py`, `test_scorecard.py`, `test_run_daily.py`, `test_live_quotes.py` and
  `test_pc_runner.py` are new files of the step-14 PR that names them.
* A research result (F2-2, F2-4) is a report file on `backtest-log` with the store manifest sha and the trial count; a
  research result never changes a live rule without Jay's decision (D44, D67).

## 5. Outside facts used in this plan (source and date read)

| Fact | Source | Date read |
|---|---|---|
| Business Standard terms: "Prohibited Use" forbids using robots, spiders, scripts or any device to scrape content (1.1(2)); users must obey the Robots Exclusion Protocol (1.1(4)); caching or archiving barred except search-engine indexing; page metadata last modified 5 Oct 2026 | https://www.business-standard.com/terms-conditions (via the fetch tool; its stored copy of 23 Oct 2026) | 13 Dec 2026 |
| HT Digital Streams terms cover Hindustan Times, LiveMint and their RSS feeds; clause 7A bans robots, spiders, crawlers and scrapers (public search engines building indexes in line with robots.txt excepted) and use of content to train AI; clause 7B prohibits automated scraping / crawling / bulk downloading and says separate terms may apply to feeds; version 20260811_rev01 | copy at https://toolongdidnotread.it/companies/hindustan-times/terms/text (original https://www.hindustantimes.com/termsofuse not reachable from this session) | 13 Dec 2026 |
| Terms of ET, FE, Moneycontrol, CNBC-TV18, BusinessLine and FT: NOT VERIFIED (economictimes.indiatimes.com blocked by the fetch tool; the others not reached) | - | 13 Dec 2026 |
| robots.txt of every news site: NOT VERIFIED - the session proxy refuses the news hosts (HTTP 403 connect_rejected for www.livemint.com and www.business-standard.com) | session proxy log | 13 Dec 2026 |
| NSE website terms: "User is prohibited to conduct any systematic or automated data collection activities (including scraping, data mining, data extraction and data harvesting) on or in relation to our Website / Mobile Application" | https://nseindia.com/nse-terms-of-use (search result text) | 13 Dec 2026 |
| Nifty500 Multicap Momentum Quality 50 has a Total Returns Index variant (base date 1 Apr 2005); Nifty500 Momentum 50 and Nifty Low Volatility 50 are NSE strategy indices; Nifty100 Low Volatility 30 is also an NSE strategy index - VERIFIED in step 12 (niftyindices factsheet `Nifty100_LowVolatility30.pdf`, base 1 Apr 2005, launched 8 Jul 2016; NSE cm-market MCP lists `NIFTY100 LOWVOL30`, 13 Dec 2026) | https://www.niftyindices.com/Factsheet/Factsheet_Nifty500MulticapMQ50.pdf ; https://niftyindices.com/indices/equity/strategy-indices/nifty500--momentum--50 ; https://www.nseindia.com/products-services/indices-strategy | 13 Dec 2026 |
| Income-tax Act 2025 in force from 1 Apr 2026; s.198: long-term gains on equity shares / equity-fund units above Rs 1,25,000 taxed at 12.5% (`costs_tax.json` already maps 111A -> 196, 112A -> 198) | https://www.incometaxindia.gov.in/w/section-198-78 ; https://www.incometaxindia.gov.in/documents/d/guest/press-release-income-tax-act-2025-comes-into-force-from-01-april-2026-pdf (CBDT, 1 Apr 2026) | 13 Dec 2026 |
| NSE MCP tools named `get_market_mood` and `get_index_valuation` exist on the nse-bhavcopy server as listed to this session; not yet checked by `tools/list` on the engine's endpoint `https://mcp.nseindia.in/bhavcopy/cm/mcp` | tool list of this session; `engine/sources/nse_mcp.py:24` | 13 Dec 2026 |
| GitHub Actions free allowance and per-job rounding | 18.5 (docs.github.com billing and runner-pricing pages) | 12 Dec 2026 |
| NSE's RSS page: 23 feeds on `nsearchives.nseindia.com/content/RSS/`, offered for feed readers, no feed-specific terms; the site Terms of Use are linked in the footer (G133) | https://www.nseindia.com/rss-feed (-> www.nseindia.in/static/rss-feed) | 13 Dec 2026 |
| AMFI has a portfolio-disclosure page; its file list loads by script (format not seen) | https://www.amfiindia.com/online-center/portfolio-disclosure | 13 Dec 2026 |
| Income-tax Act 2025 s.69 (buy-back consideration = capital gains) and s.76 (specified mutual fund units bought on or after 1 Apr 2023 = short-term) | https://www.incometaxindia.gov.in/w/section-69-127 ; https://www.incometaxindia.gov.in/w/section-76-102 | 13 Dec 2026 |
| PIB publishes RSS feeds (Hindi Delhi feeds seen; ministry filters and reuse terms not verified) | https://pib.gov.in/ViewRss.aspx | 13 Dec 2026 |
| The cm-market tool `cm_get_equity_stocks` lists series EQ, BE, BL, BT, IL, IQ - BZ not listed | NSE cm-market MCP tool description | 13 Dec 2026 |

## 6. Batch F1 - news from the web, filings check, surveillance note, the after-6-Jan decision

**Goal (plain words):** every morning, before the 10:30 run, the runner lists every new article on the big Indian
financial sites since its last good run; where the site's robots.txt and terms allow it, it reads each article in full
in memory and keeps only facts (symbol, red-flag words, expert-call pattern, numbers next to the company - no article
text); where they do not, it keeps the title and link marked TERMS_BLOCKED (BS and Mint today) or PAYWALLED. Every
newspaper and web fact is checked against NSE filings of the same symbol and date (MATCH / RELATED / NONE). The
existing surveillance-series check (BE / BZ: no new buy) reaches Jay's holdings outside the store. The after-6-Jan newspaper decision (#2)
is recorded. Register: D51, R.4, PLAN-O014, PLAN-C2-2, D32, AD10; audit AR-N14, AR-N13, AR-N18, AR-N19, new AR-N31,
AR-N32 close with this batch.

**Code on `main` (checked 13 Dec 2026):** headline feeds only - `engine/news/feeds.py` (titles and links, D32; the RSS
description is dropped), `engine/config/news_feeds.json` (13 feeds, `proven_by` HTTP 200 only, no terms record);
feeds fetched in `.github/workflows/daily_run.yml:270` and archived on `news-feeds` (`:327-345`); data branches checked
out at `:245`; no web article code, no `web-facts` branch; no news-vs-filings linker (`engine/redflags/rules.py:594-689`
pools per symbol only); no ASM / GSM / series rule (`engine/config/redflag_sources.json`); `engine/config/news_reader.json`
`last_expected_day` 2027-01-05 (D36).

| Gap | What changes (files / functions) | Test written FIRST (file::test - what it asserts; fails before the change unless marked lock-in) | Size | Register rows to update |
|---|---|---|---|---|
| G015 + G130 (F1-1) | **Before code (build session):** add each site's robots.txt URL as a named probe in `.github/workflows/probe_sources.yml` and run it once (result on `probe-results`); Claude reads each site's terms page and records `terms_url`, `terms_read_on`, `terms_verdict` (ALLOWS / FORBIDS / NOT_VERIFIED, with the clause) - BS and Mint FORBIDS from section 5, re-read on the day. **Code:** new `engine/news/web_articles.py`: `load_sources(path) -> dict`; `site_gate(site: dict, robots_txt: str \| None, path: str, user_agent: str) -> str` returning `BODY_ALLOWED`, `ROBOTS_DISALLOWED`, `TERMS_BLOCKED` or `NOT_CHECKED` (terms first, then `urllib.robotparser`; NOT_VERIFIED terms = TERMS_BLOCKED, fail closed); `extract_facts(html: str, url: str, mapper) -> dict` (url, site, title <= 200 chars, published, symbols via the resolver, red-flag words, expert-call hits, numbers beside the company; no text field longer than 200 characters); `run(cfg, *, since, now, get, mapper) -> dict` (window = since the last successful run, Monday covers the weekend; per-site status OK / EMPTY / TERMS_BLOCKED / ROBOTS_DISALLOWED / PAYWALLED / BLOCKED (HTTP 403) / FAILED; all failed = MISSING, exit 0); `write(doc, out_dir) -> Path`. New `engine/config/web_sources.json` (site id, publisher, RSS feed ids reused from `news_feeds.json`, robots URL, terms record, paywall markers, `body_allowed` derived, `scheduled` true only if any site is body-allowed - ST9-3). New `.github/workflows/web_articles.yml` (weekday 08:43 IST, cron `13 3 * * 1-5`, plus manual dispatch; timeout 10; concurrency group; writes only `<date>/web_facts_<date>.json` and the no-deploy `website/vercel.json` to new branch `web-facts`). `engine/decision/newsfeed.py` and `engine/decision/redfeed.py` read `web-facts` (a web red flag is SUSPECTED only, like a headline, D32); `engine/run_daily.py` `--web-facts` (missing -> `web_facts` MISSING, never a failed run); `.github/workflows/daily_run.yml:245` adds `web-facts` to the data-branch checkout; contract + validator optional `news.web_facts` status block; `engine/ops/health_report.py` amber when web facts are MISSING on a weekday with the job scheduled. CLAUDE.md rule 3 and register AD10 amended in the same PR. | New `engine/tests/test_web_articles.py`: `::test_terms_forbid_site_never_fetches_body` (fixture site with terms FORBIDS -> the fake getter records no article URL; items title + link only; status TERMS_BLOCKED); `::test_terms_not_verified_fails_closed`; `::test_robots_disallow_skips_article`; `::test_facts_have_no_text_over_200_chars`; `::test_premium_marker_is_paywalled`; `::test_http_403_is_blocked`; `::test_window_since_last_success_monday_covers_weekend`; `::test_all_sites_failed_is_missing_exit_0`. `engine/tests/test_decision_news_redflags.py::test_web_red_flag_is_suspected_only`. `engine/tests/test_audit_b3_workflows.py::test_web_articles_workflow_writes_only_web_facts` (plain-text read: branch, file pattern, no main push, IST cron comment). Contract: `test_validate_latest.py::test_web_facts_block_optional`. Live: one week of `web-facts` files (or, with no body-allowed site, the job unscheduled and the status block saying why). | L | D51 NOT DONE -> PARTIAL (DONE when a week of files exists or #18 (c) changes D51); AD10 amended; REQ O012; new ST9-1, ST9-3 -> DONE |
| G131 (F1-1) | `engine/config/news_feeds.json`: per publisher a `terms` record (url, date read, verdict, clause on feeds); a publisher whose terms forbid feed use is dropped from the list with the reason kept in `_note` (no silent change). | `engine/tests/test_news_feeds.py::test_every_feed_has_terms_record_g131` (fails today: no `terms` key). | S | D32 note "feed terms recorded <date>" |
| G019 (F1-2) | New `engine/news/link_filings.py`: `link(news_items: list[dict], filing_items: list[dict], before_days: int = 3, after_days: int = 1) -> list[dict]` sets `filing_match` MATCH (same symbol, same event type) / RELATED (same symbol, other type) / NONE, plus `filing_ref` (feed, date, link); `engine/decision/redfeed.py` attaches it to red flags and company news; validator optional field; website stock detail shows it (`website/assets/app.js`). Evidence only within D20: the linker never changes a level by itself. | New `engine/tests/test_link_filings.py`: `::test_same_event_same_symbol_is_match` (news pledge + NSE pledge filing same symbol -> MATCH); `::test_other_type_same_symbol_is_related`; `::test_outside_window_is_none`; `::test_linker_never_changes_level` (a SUSPECTED newspaper flag stays SUSPECTED with a MATCH; a filing's own hard event still CONFIRMs through `rules.py`, unchanged); `::test_filings_missing_gives_reason` (no filings file -> NONE, reason FILINGS_MISSING). | M | PLAN-O014 NOT DONE -> DONE; O014 note |
| G022 series rule (F1-3) | **Mostly built already (found in this step):** batch 6A.7 flags a ranked stock whose latest bar is in series BE or BZ - `engine/decision/prices.py:51-52, 298-302` (flag `SURVEILLANCE_SERIES <series>`, no new buy), `engine/decision/todays_list.py:76` (the series constant behind the WATCH row), `website/assets/wealth_core.js:928, 955, 976-983`, validator `engine/validate_latest_json.py:686-687`; tests `engine/tests/test_b6a_review_fixes.py:306` and `:325`, backtest `test_b2_rerun_stats.py:232`. The 18.1 text ("a new rule in `engine/redflags/`") predates that check. **What is left:** symbols outside the store (Jay's holdings outside the ranked universe): `engine/decision/latest21.py` new optional `surveillance_series` list (symbol + series, BE / BZ only) built from the B3-3 symbol master `engine/config/universe/nse_equity_symbols.csv`. B3-3 promises symbols, not a `series` column or the BE / BZ rows (18.1 G018: 3,169 EQUITY rows), so F1-3 extends that module and its `.github/workflows/market_data.yml` step to keep `series` and to page the BE and BZ series too (one probe first that the MCP equity list returns them); contract + validator; `website/assets/wealth_core.js` holding verdict adds a WATCH note for a held symbol on that list (never a SELL). If the B7-3 probe found a static ASM / GSM list file outside `www.nseindia.com/api/`, it is added to the same list (PLAN-C2-2); otherwise the series proxy alone. | Lock-in (existing, stay green): `test_b6a_review_fixes.py::test_a_latest_bar_in_series_be_or_bz_is_never_buy`. New: `engine/tests/test_universe_classify.py::test_symbol_master_keeps_series_and_be_bz_rows` (fixture pages EQ, BE, BZ -> all kept with `series`); `engine/tests/test_latest21.py::test_surveillance_series_list_from_symbol_master` (fixture master with one BE row outside the universe -> listed; EQ rows not listed; missing master -> list absent, never guessed); JS vector `holding_surveillance_series_outside_universe` (held symbol on the list -> WATCH note, no SELL). | S | PLAN-C2-2 (series part) DONE |
| G014 (F1-4) | Waits for #2. With (c): register R.4 INVESTIGATE -> decided, D37 note; no code (`last_expected_day` 2027-01-05 already). With (d): `engine/config/news_reader.json` `last_expected_day` set to Jay's date. | With (c): lock-in `engine/tests/test_m2_reader_claude_free.py` (existing switch stays green). With (d): `test_m2_reader_claude_free.py::test_reader_expected_until_new_date`. | S | R.4, D37 |

* **Order inside the batch:** F1-1, then F1-2, then F1-3 (all three edit the validator; F1-1 and F1-2 also
  `engine/decision/redfeed.py`), one at a time; F1-4 any time after #2 is answered (docs only with (c)).
* **Acceptance:** section 4; plus the probe record of every site's robots.txt on `probe-results`, every site's terms
  record in `web_sources.json` with the date read, and a fresh-clone dry run whose `news.web_facts` block is present
  (status MISSING offline is correct).
* **Size:** L (G015 L, G019 M, G022 rest S, G131 S, G014 S).
* **Risks / rollback:** a site may change its terms or start answering 403 to runners; the gate fails closed (title
  only) and the health record says which site. Rollback: revert the PR; the `web-facts` branch is left as data.
* **Register rows to update:** D51, AD10 (amended), ST9-1, ST9-3, ST9-5, D32, PLAN-O014, PLAN-C2-2, R.4, D37; requirements O012,
  O014; `plan/Audit_report.md` AR-N13, AR-N14, AR-N18, AR-N19, AR-N31, AR-N32 -> section 9 with test names.
* **Skills:** india-quant-engine (web job, linker, red-flag rule); superpowers:test-driven-development;
  india-wealth-dashboard (F1-3 holding verdict).
* **PR split (one sub-agent per branch, separate files):**
  * **F1-1 `feat/f1-web-articles`** (G015, G130, G131): new `engine/news/web_articles.py`, `engine/config/web_sources.json`,
    `.github/workflows/web_articles.yml`; `engine/config/news_feeds.json`, `engine/decision/newsfeed.py`,
    `engine/decision/redfeed.py`, `engine/run_daily.py`, `.github/workflows/daily_run.yml`, `.github/workflows/probe_sources.yml`,
    `engine/ops/health_report.py`, contract + `engine/validate_latest_json.py`, CLAUDE.md rule 3; tests above.
  * **F1-2 `feat/f1-filings-link`** (G019): new `engine/news/link_filings.py`, `engine/decision/redfeed.py`,
    `engine/validate_latest_json.py` + contract, `website/assets/app.js`; new `engine/tests/test_link_filings.py`. After F1-1.
  * **F1-3 `feat/f1-series-outside-store`** (G022 rest): `engine/decision/latest21.py`, contract +
    `engine/validate_latest_json.py`, `website/assets/wealth_core.js`, `website/data/test_vectors.json`, the B3-3 symbol-master
    module + its `market_data.yml` step; tests in `engine/tests/test_latest21.py`, `test_universe_classify.py`. Runs after F1-2
    (both edit the validator).
  * **F1-4 `docs/f1-r4`** (G014): `plan/Decision_Register.md` (or `engine/config/news_reader.json` with #2 (d)).
* **Dates:** none needed (the reader's last expected day 5 Jan 2027 is already in config).
* **Minutes:** about 90 (about 115 with #2 (d)) (section 3).

**Step 12 changes (13 Dec 2026, review decided in `plan/Gaps_list.md` 18.7; they replace the text above where the two differ):**
* **G015 (F1-1):** `web_articles.yml` is dispatched by the outside timer (`webArticles` trigger about 08:45 IST - added to the B6-2 timer paste only if Jay picks #20 (b), else in F1's own paste, so no trigger ever calls a workflow that does not exist yet) with the cron kept as the fallback (GitHub crons arrived hours late, 9-12 Dec). Facts keep no verbatim body text: the title from the feed + structured fields (symbols, numbers, event words) + an own-words fact of 40 words or fewer (AD7, CLAUDE.md rule 5); test `engine/tests/test_web_articles.py::test_no_field_copies_12_consecutive_body_words` (copy check, AD7). The "no text field over 200 characters" rule is replaced.
* **New G139 (F1-1):** probe once the PIB English RSS (Finance, Corporate Affairs, Commerce) and the CCI orders page; if reachable and their terms allow automated reading, add them as official headline sources with a terms record (G131 pattern) - CLAUDE.md rule 3 / AD10 updated in the same PR.
* **RSS descriptions (F1-1, G131):** each feed's terms record also says whether its `<description>` may be used; if yes, an own-words fact of 40 words or fewer (AD7) is kept from it.
* **F1-3 (G022):** B3-3 already keeps `series` in the symbol master (Step 12, G018), so F1-3 only adds `surveillance_series` and the WATCH note; the probe checks whether BZ rows come at all (the tool lists EQ, BE, BL, BT, IL, IQ) - if not, BZ is recorded NOT_AVAILABLE, never guessed.
* **Timing:** F1-1 stays in step 14 unless Jay chooses #20 (b).

## 7. Batch F2 - research engines, algo paper sub-ledgers, honest numbers, MF review, tax features

**Goal (plain words):** adopt Jay's quality-score answer; run the pre-registered research variants on the paper clock
and the D44 families with walk-forward validation in the backtest, plus the 6.12 circuit-hit information list (R8);
keep a paper sub-ledger per algo strategy and, after Jay's R2 answer, demote or drop the weak strategies; show the honest
numbers (per-regime table, worst rolling 5-year gap, variant table, scorecard 3/6/12-month TRI-relative, "risk control,
not an edge" labels, four more factor TRIs); an MF review page on Jay's own MF rows; and the tax features (idle cash
post-tax, per-demat FIFO lots, Feb-Mar harvest preview). Register: Dec11, AD11 (if changed), D67, D44, D45 note, R3, R4,
R8, RES-2, PLAN-C2-1, PLAN-5, R2, PLAN-7, PLAN-MF, D66, PLAN-T; audit AR-E10, AR-D22, AR-D23, AR-A04, AR-A03, AR-W02,
AR-W08, new AR-W15.

**Depends on step 13 (all done before step 14):** G045 shared ranking and the G036 comparison run (B5-2); G053
registration in `paper_clock.json` (B5-3); G042 / G043 / G044 repaired store (B5-5, B5, B2-3); G067 per-strategy
evidence (B6-5); G071 factor-fund NAV list (B4-1); G070 planner (B4); G072 per-instrument weights (B4-3); G080 ISIN
mapping (B8-2; the per-demat `account` column is added by F2-6 itself); G082 latest.json size cap (B6-4).

**Code on `main` (checked 13 Dec 2026):** `engine/config/paper_clock.json` `research_variants` [] (note still "at most
2"); `engine/research/nse_momentum.py` (6.10a score and 15 / 45 buffer, research only); walk-forward only in the legacy
`engine/market_engine.py:442`; no sub-ledger code (`engine/algo/live.py` tracks open signals only); 3 TRI files and the NIFTY 50 price file in
`engine/config/benchmarks/manifest.json`; `engine/decision/scorecard.py:3-6` (30-session resolution only); one MF NAV
(`engine/config/mf_watchlist.csv`); triage tax-harvest value per holding only (`website/assets/wealth_core.js:437-448`).

| Gap | What changes (files / functions) | Test written FIRST (file::test - what it asserts) | Size | Register rows to update |
|---|---|---|---|---|
| G036 adoption (F2-1) | Waits for #3 (after the B5-2 report). (a): register Dec11 decided, no code. (b) / (c): `engine/quality_lists.py:482-501` quality mode set to Jay's answer, `engine/scoring.py:12` text, `website/data/glossary.json` quality term; AD11 row replaced (old wording to History). | (b) / (c): `engine/tests/test_quality_lists.py::test_overlap_stock_scores_as_adopted` (a stock in 1 of 3 applicable lists -> 1.0 with (b), count with (c)); (a): none (register only). | S | Dec11 -> DONE; AD11 (if changed) |
| G053 engines + G054 (F2-2) | `engine/decision/paper_clock.py` new `mark_variants(clock: dict, variants: list[dict], store) -> dict` (each registered variant replayed with its own rule from its `registered_on` date; research only; never a ledger order); `engine/backtest.py` grid entries for the D44 families (1 NSE exact momentum score via `engine/research/nse_momentum.py`; 2 cadence weekly 20/40 vs monthly / quarterly / half-yearly 15/45; 3 stops none / 18-20% / ATR trailing / 25-30% catastrophe; 4 quality gate + continuous score; 5 Alpha + Low-Volatility price-only score; 6.10d regime on/off and 6.10f 5% cap as settings), each counted as a trial in the deflated Sharpe; new `walk_forward(cfg: dict, store, start: str, end: str, step_years: int = 1) -> dict` (expanding window; only the variant choice is re-made each year, using data up to that year - O034, deliverable D-03); new `engine/research/circuit_hits.py` `circuit_hit_share(bars: list[dict], bands: dict \| None) -> dict` (the 6.12 list: share of days at a price band over 6 months; first the build session checks whether the NSE MCP returns a price-band field; without one, the share is computed from close = high / low on a move matching a 2/5/10/20% band and labelled PROXY - information only, R8 waits for Jay). Extra variants (residual momentum, Frog-in-the-Pan) only if Jay picks (b) in #11. Runs in the session (ST9-2); report on `backtest-log`. | `engine/tests/test_b4_paper_clock.py::test_variants_marked_from_registration_date` (marks start at `registered_on`; no ledger file written); `engine/tests/test_backtest.py::test_walk_forward_never_uses_future_data` (synthetic store where the best variant changes in year 3: the choice for year 3 uses only years 1-2); `::test_each_family_counted_in_deflated_sharpe` (trial count = all family settings run); one known-answer test per D44 family on a hand-made store (18.1 'per variant known-answer tests'): `::test_family1_nse_score_known_answer`, `::test_family2_cadence_buffer_known_answer`, `::test_family3_stops_known_answer`, `::test_family4_quality_gate_known_answer`, `::test_family5_alpha_lowvol_known_answer`; new `engine/tests/test_circuit_hits.py::test_hit_share_known_answer`, `::test_no_band_source_is_proxy_labelled`. | L | D67, B4-5 notes; D44, R3, R4, R8, PLAN-C2-1, RES-2 notes (report name); O034, DL-01..22 (D-03 walk-forward) |
| G068 + G069 (F2-3) | G068: new `engine/algo/subledger.py` `book(event: dict, costs: dict, notional: int = 1_000_000) -> dict` (one fill per signal event at the next open, costs from `costs_tax.trade_cost`; hash chain reused from `engine/decision/ledger.py`); `engine/algo/live.py` persist step writes `algo/<strategy_id>/ledger.jsonl` on `paper-ledger` (evening run only); `website/assets/app.js` Algo Lab card shows each sub-ledger beside the backtest numbers. G069: waits for Jay's R2 answer (#14) after G067's numbers; then `engine/config/algo.json` (status INFORMATION_ONLY for each strategy failing the R1 bar; `gap_up_hold`, `squeeze_breakout` removed) in its own small PR. | New `engine/tests/test_algo_subledger.py` (18.1): a SYNTHETIC open signal hitting its stop books exactly one exit fill at the next open with `costs_tax.trade_cost`; `::test_morning_run_never_writes`; `::test_rerun_is_idempotent`. G069: `engine/tests/test_algo.py::test_r2_dropped_strategies_absent` (written with the change). | M + S | PLAN-5 NOT DONE -> DONE; O035; R2 NOT DONE -> DONE (with the table as evidence) |
| G079 (F2-4) | `engine/research/backtest_evidence.py` new `per_regime(curve: list, regime: list) -> dict` and `worst_rolling_gap(model: list, tri: list, years: int = 5) -> dict` (returns MISSING "needs 5 years of model history" while the model curve is shorter - today about 4 years); `engine/decision/scorecard.py` 3 / 6 / 12-month TRI-relative returns with a minimum sample (else "too few calls"); `engine/benchmarks.py` keys + `engine/config/benchmarks/manifest.json` for four more TRIs fetched by the existing weekly job (Nifty500 Multicap Momentum Quality 50, Nifty500 Momentum 50, Nifty Low Volatility 50, and the "Low Volatility 30" index named in PLAN-7 once its exact niftyindices name is confirmed - NOT VERIFIED, section 5); `website/assets/app.js` Performance tables (variant table from F2-2; "risk control, not an edge" labels on the stop-loss and regime filter with the 6.10 numbers); `performance_evidence.json` schema bump. Uses the trial count after G067. | `engine/tests/test_research_kit.py::test_per_regime_known_answer`, `::test_worst_rolling_gap_known_answer`, `::test_worst_rolling_gap_too_short_is_missing`; new `engine/tests/test_scorecard.py::test_min_sample_hides_return`; `engine/tests/test_benchmarks.py::test_manifest_lists_the_611_tris` (after the job's run; a missing index is listed as MISSING, never invented). | L | PLAN-7 NOT DONE -> DONE |
| G071 page + G132 (F2-5) | `website/assets/wealth_core.js` new `mfReview(rows: Array, navs: Object, tris: Object, lists: Object) -> Array` keyed by ISIN (category, return vs its index TRI for index funds, tracking difference from B4-1, overlap between Jay's index funds from the niftyindices constituent lists, hold / reduce / stop guidance against the Momentum 30 + Quality 30 core, D66); active funds: overlap "no allowed source" (#19 (a)); with #19 (b) one more loader in `engine/sources/mf_nav.py` after rule 3 is amended. `website/assets/app.js` MF review card on the Planner page; `website/data/test_vectors.json`; glossary terms. Holdings stay in the browser (rule 5). | `website/tests/test_wealth_core.mjs` vectors `mf_review_index_fund_tracking`, `mf_review_overlap_two_index_funds`, `mf_review_active_fund_no_overlap_source` (shows the reason, never a guessed overlap). | L | PLAN-MF PARTIAL -> DONE; D66 evidence; O024, O025, V037 notes |
| G077 (F2-6) | `website/assets/wealth_core.js`: the holdings parser (`HOLDINGS_ALIASES`, from B8-2) accepts an optional `account` column (demat id, a label Jay chooses; rows without it = one account); new `taxLots(rows: Array) -> Object` (FIFO per demat `account`), `harvestPreview(lots, prices, costsTax, today) -> Object` (losses to book with short / long set-off order, unused part of the Rs 1,25,000 long-term exemption, s.198), idle-cash `idleCashCompare(amount, days, slab, costsTax) -> Object` (liquid vs arbitrage vs FD post-tax); `engine/config/costs_tax.json` new dated, sourced entries only, each rule read in the Income-tax Act 2025 text first (s.196, s.198 and the debt-fund rule; no number from memory); vectors; Planner and Portfolio cards. The `india-tax-year-end` skill's checklist is the logic to port. | `test_wealth_core.mjs` vector `holdings_account_column` (optional column parsed; missing = one account), then vector groups `fifo_two_demats`, `harvest_preview`, `idle_cash_one_month` with hand-worked answers citing the Act section in each vector note. | L | PLAN-T NOT DONE -> DONE; O027 |

* **Order inside the batch:** F2-1 first (if Jay adopts (b), variant 5 of G053 is the live model and is not registered
  as a variant); F2-2 next (F2-4's variant table needs its report); F2-3 in parallel with F2-2 (separate files); F2-4
  after F2-2 and F2-3; F2-5 then F2-6 (both edit `website/assets/wealth_core.js` - one after the other). The G069 PR
  follows Jay's R2 answer whenever it comes.
* **Acceptance:** section 4; plus the F2-2 report on `backtest-log` (store manifest sha, trial count, walk-forward
  table, the 6.12 list labelled PROXY or EXACT); the new vectors pass in node.
* **Size:** L (largest batch).
* **Risks / rollback:** research numbers can tempt a rule change; none is made without Jay's decision (D44, D67). Tax
  rules: a wrong rule would mislead the harvest preview - each entry cites the Act section and a hand-worked vector.
  Rollback: revert the PR; research reports stay as data.
* **Register rows to update:** Dec11, AD11, D67, B4-5, D44, D45, R3, R4, R8, PLAN-C2-1, RES-2, PLAN-5, R2, PLAN-7,
  PLAN-MF, D66, PLAN-T, DL-01..22; requirements O024, O025, O027, O034, O035, V037; audit AR-E10, AR-D22, AR-D23, AR-A04,
  AR-A03, AR-W02, AR-W08, AR-W15 -> section 9.
* **Skills:** india-quant-engine (variants, backtest, sub-ledgers, scorecard, benchmarks); india-backtest-auditor (a
  second check of the F2-2 report before Jay reads it); india-wealth-dashboard (MF review, tax cards); india-tax-year-end
  (G077 logic); superpowers:test-driven-development.
* **PR split:**
  * **F2-1 `feat/f2-quality-adopt`** (G036): `engine/quality_lists.py`, `engine/scoring.py`, glossary; test in
    `test_quality_lists.py` (docs-only with (a)).
  * **F2-2 `feat/f2-variants-walkforward`** (G053 engines, G054): `engine/decision/paper_clock.py`, `engine/backtest.py`,
    `engine/config/backtest.json`, `engine/config/paper_clock.json`, new `engine/research/circuit_hits.py`; tests above.
  * **F2-3 `feat/f2-algo-subledgers`** (G068; G069 later as `feat/f2-r2-demotions`): new `engine/algo/subledger.py`,
    `engine/algo/live.py`, `website/assets/app.js` (Algo Lab card only); new `test_algo_subledger.py`.
  * **F2-4 `feat/f2-honest-numbers`** (G079): `engine/research/backtest_evidence.py`, `engine/decision/scorecard.py`,
    `engine/benchmarks.py`, `engine/config/benchmarks/manifest.json`, `website/assets/app.js` (Performance), contract; tests
    above. After F2-2 and F2-3 (shares `app.js` with F2-3).
  * **F2-5 `feat/f2-mf-review`** (G071 page, G132): `website/assets/wealth_core.js`, `website/assets/app.js` (Planner card),
    `website/data/test_vectors.json`, glossary.
  * **F2-6 `feat/f2-tax-features`** (G077): `website/assets/wealth_core.js`, `engine/config/costs_tax.json`,
    `website/data/test_vectors.json`, `website/assets/app.js`. After F2-5.
* **Dates:** the harvest preview is useful in February-March of a tax year (the year ends 31 March); if F2-6 merges after
  1 Feb, the first full use is the next year. No other outside date.
* **Minutes:** about 150-180 (section 3).

**Step 12 changes (13 Dec 2026, review decided in `plan/Gaps_list.md` 18.7; they replace the text above where the two differ):**
* **F2-1 (G036):** adoption is decided on method (Jay's #3); the B5-2 run is a no-harm check, never a CAGR race.
* **F2-2 (G053):** if Jay approves the Step 12 proposal, variant 5 is D44 family 5 (Alpha + Low-Vol 30 price-only) and does not depend on #3; if he keeps "quality any-list" and adopts #3 (b), variant 5 (registered in B5-3) is closed ADOPTED_AS_MODEL with its marks kept, never deleted.
* **F2-2 (G054):** a circuit-hit PROXY day = close equals high (upper) or low (lower) AND the move from prev_close equals one band (2 / 5 / 10 / 20%) within one price tick; the MCP price-band field is used when present (EXACT); the walk-forward report is labelled "under 5 years - low power, information only".
* **F2-3 (G068):** `subledger.book()` keeps per-strategy cash and `max_positions` as in `algo_backtest.run`; an entry without free cash is recorded `SKIPPED_NO_CASH`, never leveraged (P2); test adds 12 signals on Rs 10 lakh -> fills stop at the cash / max_positions limit (donchian_55 had 29 open signals).
* **F2-4 (G079):** "Nifty100 Low Volatility 30 TRI" named (VERIFIED, section 5); scorecard 3 / 6 / 12-month TRI-relative returns are fixed horizons of 63 / 126 / 252 sessions from the entry price, computed apart from the S8 target / stop / 30-session resolution.
* **F2-5 (G132):** builds option (a) always and, if Jay picks #19 (c), the browser loader for his own fund portfolio CSV (FileReader, never sent anywhere).
* **F2-6 (G077):** scope adds Income-tax Act 2025 s.76 (specified MF / debt funds at slab), s.69 (buy-backs as capital gains from 1 Apr 2026), the loss set-off order before the Rs 1.25 lakh exemption, the pre-31 Jan 2018 FMV grandfathering note, MF STT on sale and exit loads in the idle-cash comparison, surcharge on slab-taxed debt-fund gains (not capped at 15%), and a harvest-preview warning that a same-day sell + rebuy is netted by the broker (no delivery, no loss booked) - each rate and section verified in the Act and dated in `costs_tax.json` first. The DP charge is applied once per ISIN per demat per day (G072).

### A5 - independent audit after F1 + F2 (D46)

A read-only Claude Code agent that wrote none of F1-F2 audits everything built in steps 13-14 so far against
`plan/Gaps_list.md` 18.1, the register and the code on `main` (file:line); re-runs the fresh-clone checks; plants a
TERMS_BLOCKED site and a robots-disallowed path (no body fetched), a web red flag (stays SUSPECTED), a variant mark
(no ledger order) and an active MF row (no guessed overlap). Critical / high findings are fixed in one PR before F3; each
finding gets an `plan/Audit_report.md` row and, if it is a gap, a new gap row. Skills: superpowers:requesting-code-review,
superpowers:verification-before-completion. Minutes: about 25.

## 8. Batch F3 - morning guide and history, market context, page numbers, V022 / V028 / V029, PC fallback

**Goal (plain words):** a 5-minute morning guide on the Learn page and a dated, trimmed latest.json history kept on its
own data branch; index P/E and market mood shown (never used by a rule); printed page numbers where the reader can see
them; Jay's V022 / V028 / V029 answer carried out; the PC fallback runner planned for when the cloud system is
"operational". Register: DL-01..22 (D-08, D-17), RES-3, RES-1, AB4-3, REQ-2, D70; audit AR-W10, AR-O21.

| Gap | What changes (files / functions) | Test written FIRST (file::test - what it asserts) | Size | Register rows to update |
|---|---|---|---|---|
| G081 (F3-1) | (1) Learn page card (HTML in `website/index.html` / `website/assets/app.js`, not a `.md` file - rule 10): open Today -> read the list and the "signals use the close of <date>" line -> check the live price -> place orders yourself -> what each banner means. (2) `engine/run_daily.py` new `trim_for_history(doc: dict) -> dict` (drops `price_history`, `watchlist[].components`, `news`); new `.github/scripts/push_history.sh`; `.github/workflows/daily_run.yml` push step to an orphan branch `history-log` as `history/<date>_<mode>.json`, newest 260 kept, the branch reset monthly (so old copies do not pile up in branch history); no-deploy `website/vercel.json` on that branch. Uses G082's size cap (B6-4). | New `engine/tests/test_run_daily.py::test_history_copy_is_trimmed_and_public_safe` (passes the validator's privacy patterns; no `price_history`); `engine/tests/test_audit_b3_workflows.py::test_history_push_writes_only_history_log`; playwright check: Learn shows the guide card. | S | DL-01..22: D-08, D-17 -> DONE |
| G114 (F3-2) | Waits for #12. With (b): first one `tools/list` call on `https://mcp.nseindia.in/bhavcopy/cm/mcp` through the existing `.github/scripts/probe_nse_mcp.py` (one dispatch) to confirm the two tool names; then `engine/sources/nse_mcp.py` `market_mood() -> dict` and `index_valuation(index: str) -> dict`; `engine/decision/latest21.py` optional `market_context` block; contract + validator; Experts & Market page shows it. Delivery quantity goes only to the research-variant list. With (a): nothing built; RES-3 decided. | `engine/tests/test_latest21.py::test_market_context_contract` (recorded fixture); `engine/tests/test_nse_mcp.py::test_market_mood_parsed`; `engine/tests/test_decision_rules.py::test_no_rule_reads_market_context` (display-only, plain-text check of `engine/decision/`). | S | RES-3 |
| G113 (F3-3) | Waits for #10. If answered by step 12: built in B7-3 with the one reader paste (ST9-4) and nothing is left here. Otherwise: `engine/news/schema.json` / `engine/news/session_mode.py` optional `printed_page` (only when the reader sees the folio, never guessed) and a prompt line that needs Jay's own yes to a second paste (D53). | `engine/tests/test_news_session_mode.py::test_printed_page_optional_and_validated` (18.1: schema accepts and validates `printed_page`). | S | RES-1, AB4-3 |
| G104 builds (F3-4) | Waits for #9. V022 (a): new `.github/workflows/intraday_requote.yml` (5 slots a session, 11:43-15:13 IST - after the quiet window, re-quote held and BUY symbols through `engine/decision/live_quotes.py` - the cm-market MCP, AD5; updates only the live-check block, no re-rank; fails safe to the morning list); V022 (b): nothing (CSV in B8-3). V028 / V029 (a): one desk study by Claude in a session (Rs 0, no Actions minutes), written as a new section 14 "Features considered" at the end of THIS file (section 13 holds Jay's additions S1-S17) - each idea adopted (new gap row) or rejected with a reason; (b): nothing. | V022 (a): `engine/tests/test_audit_b3_workflows.py::test_requote_never_reranks_and_stays_off_the_quiet_window_g104` and `engine/tests/test_live_quotes.py::test_requote_updates_live_check_only`. Study: the section exists and every row names its source and date (doc check in the PR). | S / M | REQ-2 NOT DONE -> DONE |
| G112 (F3-5) | No code until D46's "operational" criteria are met and Jay says go (D70). Then, as an optional fallback only (the cloud stays primary): a Windows Task Scheduler script `engine/ops/pc_runner.ps1` that runs `python engine/run_daily.py --mode morning --dry-run` first, then a real run only if `daily-log` shows no GitHub morning run by 11:15 IST that day; same allowed sources; pushes with Jay's own git login; no secret in the repo. | Later: `engine/tests/test_pc_runner.py::test_fallback_skips_when_github_run_present` (plain-text and logic check of the script's guard). | S | D70 note "planned in Future_development F3-5" |

* **Order:** F3-1 first (needs only B6-4); F3-2 after F3-1 (shared `app.js`); F3-3, F3-4 when their choices are answered; F3-5 last, only after
  D46 "operational".
* **Acceptance:** section 4; plus one week of `history-log` files and the Learn card seen in the playwright check.
* **Size:** M.
* **Risks / rollback:** the history push runs inside the time-critical morning job; it is the last step and its failure
  never fails the run (`|| true`, like the news-feeds push). Rollback: revert; delete the `history-log` branch (Jay, D59).
* **Register rows to update:** DL-01..22, RES-3, RES-1, AB4-3, REQ-2, D70; audit AR-W10, and AR-O21 (with the B8-3 CSV part)
  -> section 9.
* **Skills:** india-wealth-dashboard (Learn card, Market page); india-quant-engine (history, MCP calls, re-quote job);
  superpowers:test-driven-development.
* **PR split:** **F3-1 `feat/f3-guide-history`** (G081); **F3-2 `feat/f3-market-context`** (G114); **F3-3
  `feat/f3-printed-page`** (G113, only if not done in B7-3); **F3-4 `feat/f3-requote`** (G104 V022 (a)) or
  **`docs/f3-features-considered`** (V028 / V029 study); **F3-5 `ops/f3-pc-runner`** (G112, later). F3-1 and F3-2 both edit `website/assets/app.js`, so F3-2 runs after
  F3-1; the others touch separate files.
* **Dates:** none needed.
* **Minutes:** about 55-110 (section 3).

**Step 12 changes (13 Dec 2026, review decided in `plan/Gaps_list.md` 18.7; they replace the text above where the two differ):**
* **F3-1 (G081):** copies are stored as `history/<date>_<mode>.json.gz`; the monthly reset makes one new orphan commit that carries the newest 260 files (only old git history is dropped, never the kept files); test `test_history_reset_keeps_newest_260`.
* **F3-5 (G112, G102):** the script first checks `market-data` freshness - if the last close is missing it runs `backfill.py` + `--mode evening`, then `--mode morning`; it pushes only through a PR or to a data branch, so G102's direct-push check stays meaningful.

### A6 - final independent audit (D46; closes step 14)

As A5, over everything, plus the G110 coverage re-run (section 11): every row DONE (tests + evidence) or decided by Jay
in step 12. Step 14 is complete only when 0 critical / high findings are open. Register D50 -> DONE only then.
Minutes: about 25.

## 9. Order changes against `plan/Gaps_list.md` 18.2 (and why) - 18.2 is corrected in the same PR

The batch order F1, F2, F3 is kept. Research found no dependency conflict with the step-8 batches: every future row's
dependencies (G018 / G023 for G015; G006 / G013 / G018 for G019; G045 / G036 run / G053 registration / G042-G044 for F2;
G067 for G068 / G069 / G079; G072 / G080 for G077; G082 for G081) are built in step 13, which ends before step 14 starts.
Three adjustments:

1. **G113 -> B7-3 when #10 is answered by step 12 (ST9-4).** Option (c) adds a line to the reader prompt, which D53 lets
   Jay paste only once, in B7-3. Left in F3, it would force a second paste. If #10 is still open at step 12, G113 stays
   in F3 and waits for Jay's yes to a second paste.
2. **G022's series part is mostly built (found in this step):** batch 6A.7 already blocks new buys for a stored stock
   whose latest bar is BE / BZ (`engine/decision/prices.py:298-302`); F1-3 only carries it to symbols outside the store.
   The 18.1 G022 row is noted in the same PR and the design change is recorded as ST9-5.
3. **Order inside F2:** G036 adoption first (its answer decides whether G053's variant 5 stays a variant), G053 / G054
   before G079 (the variant table and trial count come from them) - 18.2 listed F2 without an inner order.

Jay's "now" for G015 is noted in section 0 (F1-1 could move into step 13 after A2 by Jay's decision in step 12); not
moved here.

**Step 12 (13 Dec 2026):** order kept; G139 (official government feeds) added to F1-1; F1-1's move into step 13 is Jay's #20 (recommendation: keep it in step 14). G053 now depends only on Jay's #7 (`plan/Gaps_list.md` 18.2 "Step 12").

## 10. New gaps found in steps 9-10 (rows added to `plan/Gaps_list.md`, `plan/Audit_report.md` in this PR)

| ID | Gap | Severity | Audit ID | Register | Batch |
|---|---|---|---|---|---|
| G130 | D51's full-article reading conflicts with the sites' own terms: Business Standard forbids robots / scripts that scrape content and requires obeying robots.txt; HT Digital (Mint) bans robots and scrapers except search engines. The 18.1 G015 design checked only robots.txt, not terms; the other sites' terms and all robots.txt are not verified. | medium | AR-N31 | D51, AD10; new ST9-1 | F1-1 (+ choice #18) |
| G131 | The D32 headline feeds carry no terms record: `news_feeds.json` proves HTTP 200 only; HT's terms list its RSS feeds in scope and say separate feed terms may apply and access can be revoked. | low | AR-N32 | D32 | F1-1 |
| G132 | MF overlap (O024) for active funds has no allowed source: rule 3 allows AMFI NAVAll and MFapi (NAVs only), so the G071 review page can show overlap only for index funds (niftyindices lists). | low | AR-W15 | PLAN-MF | F2-5 (+ choice #19) |
| G133 | R.1b's runner fetch of NSE's RSS feeds (B7-2): NSE's website terms forbid systematic automated collection "on or in relation to" its website; the feeds' own terms were never read (the same clause bears on the 09:30 reader's existing filings fetch, D30). | low | AR-N33 | R.1b, AD13, D30 | before step 12: Claude reads the feed terms (where the NSE hosts are reachable - not from this session) so Jay decides #1 with them; B7-2 records them in config; if they forbid automated fetching, #1 (a) is withdrawn |

**Step 12 (13 Dec 2026):**

| ID | Gap | Severity | Audit ID | Register | Batch |
|---|---|---|---|---|---|
| G139 | Official government news sources (PIB, CCI, MCA) are not probed or used, though AD10 allows probed official sources and they keep lawful full-text news alive after 6 Jan. | medium | AR-N35 | D51, AD10 | F1-1 |

## 11. Coverage table (G110) - every steps 9-10 row and split part, and where it is built

Mechanical check (the step 6 script): every row whose 18.1 "Goes to" contains 9-10 or 12 (G036 adoption), and every
new row of this step going to 9-10, is listed once with its batch and PR. At the end of step 14 each must be DONE (tests +
evidence) or decided by Jay (step 12). Step-8 rows and parts are in `plan/Development_SoFar.md` section 11.

| Gap | Batch / PR | Goes to (18.1) | Step-8 part (Development_SoFar) | Status 13 Dec 2026 |
|---|---|---|---|---|
| G014 | F1-4 | 9-10 | - | open (waits #2) |
| G015 | F1-1 | 9-10 | - | open (#18) |
| G019 | F1-2 | 9-10 | - | open |
| G022 | F1-3 (series rule) | 8 (probe) / 9-10 (series rule) | B7-3 probe | open |
| G036 | F2-1 (adoption) | 8 (run) / 12 (choice) | B5-2 comparison run | open (waits #3) |
| G053 | F2-2 (variant engines) | 8 (register) / 9-10 (variant engines) | B5-3 registration | open (waits #7) |
| G054 | F2-2 | 9-10 | B0a IIMA download | open |
| G068 | F2-3 | 9-10 | - | open |
| G069 | F2-3 (R2 PR) | 9-10 | - | open (waits R2, #14) |
| G071 | F2-5 (review page) | 8 / 9-10 (review page) | B4-1 NAV list | open |
| G077 | F2-6 | 9-10 | - | open |
| G079 | F2-4 | 9-10 | - | open |
| G081 | F3-1 | 9-10 | - | open |
| G104 | F3-4 (builds / study) | 8 (CSV) / 9-10 (builds) | B8-3 CSV | open (waits #9) |
| G110 | all; A6 re-run | 8 and 9-10 | all; A4 re-run | open |
| G112 | F3-5 | 9-10 | - | open (waits D46 operational + D70) |
| G113 | F3-3, or B7-3 (ST9-4) | 9-10 | B7-3 if #10 answered by step 12 | open (waits #10) |
| G114 | F3-2 | 9-10 | - | open (waits #12) |
| G130 | F1-1 | 9-10 (new) | - | open (#18) |
| G131 | F1-1 | 9-10 (new) | - | open |
| G132 | F2-5 | 9-10 (new) | - | open (#19) |
| G139 | F1-1 | 9-10 (added in step 12) | - | open |
| G144 | F2-4 (S1) | 9-10 (D85, proposed) | - | open (waits Jay's order) |
| G145 | F4-1 (S2) | 9-10 (D85, proposed) | - | open (waits Jay's order) |
| G146 | F4-2 (S3) | 9-10 (D85, proposed) | - | open (waits Jay's order) |
| G147 | F2-2 family 6 (S4) | 9-10 (D85, proposed) | - | open (waits Jay's order) |
| G148 | F1-1 probe; F4-4 (S5) | 9-10 (D85, proposed) | - | open (waits probe + Jay's order) |
| G149 | F2-2 family 3; F4-2 info line (S6) | 9-10 (D85, proposed) | - | open (waits Jay's order) |
| G150 | F4-2 (S7) | 9-10 (D85, proposed) | - | open (waits Jay's order) |
| G151 | F4-2 (S8) | 9-10 (D85, proposed) | - | open (waits Jay's order) |
| G152 | F4-3 (S9) | 9-10 (D85, proposed) | - | open (waits Jay's order) |
| G153 | F2-3 (S10) | 9-10 (D85, proposed) | - | open (waits Jay's order) |
| G154 | Jay's decision; F2-2 family 7 (S11) | 9-10 (D85, proposed) | - | open (waits Jay's decision) |
| G155 | F2-5 (S12) | 9-10 (D85, proposed) | - | open (waits Jay's order) |
| G164 | algo backtest + F2-3 sub-ledger (S13) | 9-10 (D85, proposed) | - | open (waits Jay's order) |
| G165 | F2-3 algo exit option; F2-2 family 7 setting (S14) | 9-10 (D85, proposed) | - | open (waits Jay's order; core-rule decision) |
| G166 | F4-5 (S16) | 9-10 (D85, proposed) | - | open (waits Jay's order) |
| G167 | F4-6; F2-2 family 8 (S17) | 9-10 (D85, proposed) | - | open (waits Jay's order) |

Rows listed: 39 after Jay's additions (G144-G155 added 13 Dec 2026, G164-G167 added 14 Dec 2026, D85; S15 rewrote G151); 23 after step 12 (G139 added; the table already held 22 before it) (the 12 rows going only to steps 9-10 + the 5 split rows' future parts + G036 adoption + new G130,
G131, G132; G110 itself is the table). G133 goes to step 8 (B7-2) and is mapped in `plan/Gaps_list.md` 18.2. With
`plan/Development_SoFar.md` section 11 (124 rows after step 12, G133 included) every open gap row G001-G142 (G139 here in F1-1) has a place.

## 12. Verification

* **Fresh clone of `main` `2b43513`, 13 Dec 2026 (no code changed by this step):** `python -m pytest -q` ->
  `2160 passed, 2 skipped in 426.10s (0:07:06)`; `python engine/run_daily.py --dry-run` -> `PASS ... schema 2.1: 29
  actions, 5 red flags, contract OK, todays_list PROVISIONAL: 17 BUY, 3 WATCH, news PARTIAL` (exit 0).
* **Independent verifier (13 Dec 2026):** one read-only agent that wrote none of this (skill
  superpowers:verification-before-completion) checked the commit against `plan/Gaps_list.md` 18.1-18.4, the code on
  `main` `2b43513` (file:line), `plan/Development_SoFar.md` and the register. **Passed:** coverage (all 21 rows in the batch
  tables and section 11, in their 18.2 batches; G133 in B7-2); every file marked NEW absent from `git ls-files`; the other
  cited file:lines and tests; recounts - gaps 127 open (2 / 18 / 56 / 51), audit 120 open (2 / 17 / 55 / 46), register
  live rows matching the counts table; next free IDs; cron `13 3 * * 1-5` = 08:43 IST; no new `.md` file besides this one;
  the open-choice list; no decided question handed back.
* **Must-fix found and fixed:** (1) F3-1 and F3-2 were called parallel but both edit `website/assets/app.js` - now one
  after the other; (2) G077 relied on an `account` column that B8-2 never plans - F2-6 now adds it with its own vector.
* **Should-fix found and fixed:** F1-3 now extends the symbol master to keep `series` and the BE / BZ rows (B3-3 promises
  EQ symbols only); the 18.1 G022 row noted and the design change recorded as ST9-5; G133's feed terms are read before
  step 12 (so Jay decides #1 with them; they bear on the reader's D30 fetch too); B7-2 / B7-3 PR lists in
  `plan/Development_SoFar.md` carry G133's config and test and G113's files; the gaps list's register coverage (section 11)
  gains ST8-1, ST8-2, ST8-4 and ST9-1, ST9-3, ST9-4, ST9-5 (118 of 118); minutes now count fundamentals-probe on F2-1,
  news-reader on F1-2 / F3-3 and F1-4 as a code PR with #2 (d); the allowance share corrected to 20-24% (25-35% with V022
  (a)); V022 slots moved after the quiet window (11:43-15:13); one known-answer test per D44 family restored from 18.1.
* **Nits fixed:** `nse_mcp.py:24`; the `todays_list.py:76` wording; "3 TRI files and the NIFTY 50 price file"; test files
  that arrive in step 13 named; the filings minutes marked as a step-13 cost; the history push at 20-40 minutes; #18 / #19
  placed after #14 in the gaps list; the CBDT release URL added.

## 13. Jay's additions of 13 Dec 2026 (S1-S12) - proposed batch and priority; Jay decides the order (D85)

**What Jay asked (13 Dec 2026, about 22:30 IST):** add 12 items to this plan - plan update only, no code. Rules for all
12 (register D85): **paper-first** (a new rule runs on the paper ledger / paper clock before it can touch a real-money
suggestion); **no paid service, no new API, no automatic order** (AD8, D37); **light on Claude usage and Actions
minutes** (D81); **Jay decides the order** - the batch and priority below are proposals, not a schedule. Nothing here
is built before Jay orders it, and not before step 14 unless he moves an item (D48). Checked on `main` `cf8a02a`
(13 Dec 2026). Gap rows G144-G155 are in `plan/Gaps_list.md` section 19.

**Priority words:** **P1** = small and useful every day, or a decision Jay should take before step 13 builds the code it
touches; **P2** = useful, needs another batch's data or a research run first; **P3** = blocked today on data no allowed
free source gives.

**Merged with what the plan or code already has (8 of 12):** S1 (costs - already in every backtest and ledger number),
S3 (chart - Stock detail already draws one), S6 (ATR stop - F2-2 family 3), S7 and S8 (GTT price and quantity - B3-7
order tickets), S9 (model sector cap, D22d trim, F2-5 fund overlap), S11 (ST7-8 / G035 weekly profit review in B4-1),
S12 (G050 TER in B5-1, tracking difference and MF review in F2-5). Only the part that is missing gets a gap row.
**New (4):** S2, S4, S5, S10.

### 13.1 Summary

| # | Jay's item | Already in the plan or code? | Gap | Proposed batch | Priority | Paper-first route | Extra cost |
|---|---|---|---|---|---|---|---|
| S1 | Count every cost | **Merged.** Already net of costs: Step 4 backtest (`engine/backtest.py:993-1114`, `costs_tax.trade_cost` with slippage x1 and a slippage x2 stress run), algo backtests (`engine/algo/algo_backtest.py:169-204`), paper-ledger fills; `engine/config/costs_tax.json` holds brokerage, STT buy / sell, exchange charge, SEBI fee, stamp duty, GST, DP charge and slippage (status ASSUMPTION). F2-2 variants and F2-3 sub-ledgers already use the same function. **Left:** a lock-in that no figure is ever published gross, every table labelled, and a yearly cost-drag line. | G144 | F2-4 | P2 | reporting only | ~0 (tests in F2-4's PR) |
| S2 | Case against each BUY | New. | G145 | F4-1 (new) | P1 | display only, never a rule | seconds in the morning run; 0 Claude |
| S3 | Check on chart | **Merged in part.** Stock detail already draws an about one-year daily close chart from `price_history` (260 sessions, `engine/decision/prices.py:339`; `website/assets/app.js:1077, 1109`). **Left:** a chart link on every pick, a monthly view (needs about 5 years of monthly closes in `latest.json`, for the BUY rows only - about 20 symbols x 60 months, roughly 10 KB, estimate; never the whole universe), a link to NSE's own quote page. (Corrected 14 Dec 2026: the chart is about one year, not five.) | G146 | F4-2 (new) | P1 | display only | 0 |
| S4 | Trend filter (near high, skip long downtrends) | Partly covered: the momentum half already scores 12-month strength; algo strategy `breakout_52w`. **Left:** the monthly near-high / long-downtrend filter. The store holds about 5 years, so "all-time high" can only be "5-year high" today. | G147 | F2-2 (new family 6) | P2 | registered research variant on the paper clock; never live without Jay | 0 Actions (ST9-2) |
| S5 | Sector checks (banks GNPA / NNPA / NIM; manufacturers volumes) | New. **Blocked today:** D3 - no free official source of company or bank ratios reaches GitHub. | G148 | probe in F1-1's probe dispatch; card in F4-4 only if the probe passes | P3 | display only; never a rank or rule input until an edge after costs is measured (D44, D67) | probe ~2 min; the reader route would use Claude and a prompt paste (D53) |
| S6 | Stop below swing low by about 1 ATR | **Merged** into F2-2 family 3 (stops: none / 18-20% / ATR trailing / 25-30%); algo strategies already use swing-low and ATR stops (`engine/config/algo.json`, `engine/algo/strategies.py:73-76`). **Left:** a "swing low - 1 x ATR(14)" setting in family 3 and an information line beside the D22b stop. | G149 | F2-2 (+ info line in F4-2) | P2 | paper variant; D22b / R5 stays the live stop until Jay decides | 0 |
| S7 | Ready GTT numbers | **Merged** into B3-7 order tickets (built: safe limit, quantity, GTT stop text, `website/assets/wealth_core.js` `orderTicket`). **Left:** exact buy limit and stop trigger on every BUY row, rounded to the NSE tick. | G150 | F4-2 | P1 | display only | 0 |
| S8 | Suggested quantity | **Merged** into B3-7 (quantity = planner stock-model amount / limit). **Method replaced by S15 (Jay, 14 Dec 2026):** size by risk, not by a share of capital - see 13.5 and the G151 row. | G151 | F4-2 | P1 | display only; setting kept in the browser | 0 |
| S9 | Portfolio check (caps, same reason, fund overlap) | **Merged in part:** model sector cap 25% of positions (`engine/backtest.py:692-698`, S12), D22d trim above 10%, F2-5 overlap between Jay's index funds. **Left:** Jay's own caps, the same-driver warning, the overlap flag with Momentum 30 / Quality 30. | G152 | F4-3 (after F2-5) | P2 | warnings only | ~2 (one list fetch inside the weekly benchmarks job) |
| S10 | Losing-streak alarm | New; builds on F2-3's sub-ledgers (G068). | G153 | F2-3 (added part) | P2 | WATCH alarm on the paper sub-ledgers; never switches a strategy off by itself | seconds |
| S11 | Let winners run | **Merged** with ST7-8 / G035 (D22e weekly profit sell-review, planned in B4-1 of step 13) and D22d (trim above 10% back to 5%). | G154 | decision first; research in F2-2 (new family 7) | P1 (the decision; B4-1 is in step 13) | paper variants; no rule changes before Jay sees the result | 0 |
| S12 | Fund check for the index funds | **Merged** with G050 (B5-1: TER from the AMFI TER page, tracking difference) and F2-5 (MF review). **Left:** rolling 3- and 5-year returns and the fall-by-fall comparison with Nifty. | G155 | F2-5 | P2 | display only | ~0-4 a month |

### 13.2 What each item builds (files, test written FIRST, register)

| Gap | What changes (files / functions) | Test written FIRST (file::test - what it asserts) | Size | Register |
|---|---|---|---|---|
| G144 (S1) | `engine/research/backtest_evidence.py`, the algo report meta in `engine/algo/algo_backtest.py:601` and `performance_evidence.json`: every published return carries `costs: "net"` and `slippage_status` (from `costs_tax.json`); new yearly `cost_drag_pct` (total costs / average capital); `website/assets/app.js` Performance and Algo Lab tables say "after all costs (slippage = assumption)". | `engine/tests/test_research_kit.py::test_every_published_return_is_net_of_costs` (fails if any metric lacks `costs: "net"`); `::test_cost_drag_known_answer`; contract test for the label. | S | D85 note; PLAN-7 note |
| G145 (S2) | New `engine/decision/case_against.py` `case_against(row: dict, ctx: dict, max_lines: int = 2) -> list[dict]` (each line: code, text, number, source). Fixed order, first two that apply: (1) SUSPECTED red flag or expert SELL call on the symbol; (2) results or board meeting within 5 sessions (from `filings-facts`; missing -> skipped, never guessed); (3) price stretched - distance above the 50-day average in the top 5% of the stock's own 5-year history; (4) high volatility - ATR(14) / close in the top fifth of the universe, with the rupee distance to the D22b stop; (5) NIFTY 50 within 2% of its 200-EMA (the no-new-buys rule may switch on); (6) 3 or more picks share a sector or driver (G152); (7) momentum-only pick (no quality-list membership); (8) a negative news fact on the symbol. None applies -> "Main risk: a broad market fall; stop-loss at Rs X (D22b)". `engine/decision/todays_list.py` attaches it to BUY rows; contract + validator additive field; `website/assets/app.js` Today row. | New `engine/tests/test_case_against.py`: `::test_red_flag_line_comes_first`, `::test_at_most_two_lines`, `::test_missing_filings_never_guessed`, `::test_fallback_line_always_present`, `::test_every_line_has_number_and_source`; `test_validate_latest.py::test_case_against_optional_field`. | M | D85 |
| G146 (S3) | `website/assets/app.js`: each Today pick links to its Stock detail chart and to NSE's quote page `https://www.nseindia.com/get-quotes/equity?symbol=<SYM>` (URL format checked on the day of build; Jay opens it himself - the tool never fetches it, rule 3 unchanged); Stock detail chart gets a daily / monthly switch, the 5-year-high line and the 10-month average line (shared with G147); the monthly series is a new optional `latest.json` block for the BUY rows only (the daily `price_history` stays 260 sessions), its size measured in the PR. `website/assets/wealth_core.js` new `monthlyCloses(dates: Array, closes: Array) -> Object` (last trading day of each month). | JS vectors `monthly_closes_last_trading_day`, `monthly_closes_partial_month_marked`; playwright check: every BUY row has both links. | S | D85 |
| G147 (S4) | F2-2 adds D44-style family 6 "trend filter": new `engine/research/trend_filter.py` `trend_state(monthly_closes: list, near_pct: float, avg_months: int = 10) -> str` -> `NEAR_HIGH` / `NEUTRAL` / `LONG_DOWNTREND` / `SHORT_HISTORY`. Variant rule: no new BUY when `LONG_DOWNTREND` (close below a falling 10-month average); optional preference for `NEAR_HIGH` (within `near_pct` of the highest monthly close in the store). Settings registered before the run, never tuned after; every setting counted as a trial in the deflated Sharpe. Labelled "5-year high (store limit), not all-time". A true all-time high needs older bars - a store extension is a separate choice, not proposed here. | New `engine/tests/test_trend_filter.py`: `::test_near_high_known_answer`, `::test_falling_average_is_long_downtrend`, `::test_short_history_never_guessed`; `test_backtest.py::test_family6_counted_in_deflated_sharpe`. | S | D85; D44 note |
| G148 (S5) | **Step 1 (probe, one dispatch with F1-1's probes):** are NSE's quarterly financial-results files (XBRL) reachable from the runner on NSE's allowed hosts; are they allowed by NSE's terms (the G133 clause); which fields do they carry - banks: GNPA %, NNPA % (NIM is often not a filed field - check, never assume); manufacturers: production and sales volumes are usually monthly releases, not structured files. **Step 2, only if the probe passes:** `engine/fundamentals.py` (already has `gnpa_pct`, `nnpa_pct` fields) fed from the probed files; new `engine/config/sector_checks.json` (sector -> measures, each with a basis line); a display-only "Sector check" card on Stock detail with source and quarter; CLAUDE.md rule 3 / AD10 updated in the same PR. **If the probe fails:** (b) the 09:30 reader records these numbers as facts when a paper prints them - works only while Claude runs and needs a reader-prompt line, which rides the single B7-3 paste only if Jay says so before B7-3, otherwise a second paste needs his yes (D53); or (c) S5 is left out with the reason recorded. | `engine/tests/test_sector_checks.py::test_bank_measures_from_fixture`, `::test_missing_field_shown_missing`; `engine/tests/test_decision_rules.py::test_no_rule_reads_sector_checks` (display-only, plain-text check of `engine/decision/`). | S (probe) / M | D85; D3 note |
| G149 (S6) | F2-2 family 3 adds setting `swing_atr`: stop = lowest low of the last 10 sessions minus 1 x ATR(14), and never less than 1 x ATR below the entry; reuses the `swing_low` and `atr14` code of `engine/algo/strategies.py:45, 73-76`. F4-2 shows it on BUY rows as information only: "Chart stop Rs X = 10-day low Rs Y - ATR Rs Z; the rule stop stays 18% / 20% (D22b)". | `engine/tests/test_backtest.py::test_family3_swing_atr_known_answer`; JS vector `chart_stop_is_information_only` (never used by the ticket). | S | D85; D22b / R5 note |
| G150 (S7) | `website/assets/wealth_core.js` new `gttNumbers(prevClose, live, limitCfg, stopPct, tick) -> Object` {buy_limit, stop_trigger, basis, note}: buy limit = the existing B3-7 safe limit; stop trigger = buy limit x (1 - 18%) (D22b; the S6 stop only if Jay adopts it); both rounded to the NSE tick size from a new dated, sourced `costs_tax.json`-style entry read from NSE's current circular (never assumed); without a live price, numbers from the previous close marked "check the live price first". Shown on every BUY row with a copy button; the existing "a GTT does not trail" text stays. No broker link or login (AD8). | JS vectors `gtt_numbers_rounded_to_tick`, `gtt_without_live_price_is_marked`. | S | D85; B3-7 note |
| G151 (S8, method replaced by S15 on 14 Dec 2026) | `website/assets/wealth_core.js` `orderTicket` (about line 1296) takes the model BUY quantity from the existing `algoQuantity` (line 922) instead of planner amount / limit: shares = floor(capital x risk % / 100 / (buy limit - stop price)); risk % = profile field `risk_per_trade_pct` (default 1%, Jay's setting, browser only - the existing `algo.risk_per_trade_pct` field reused); capital = the planner stock-model amount. Capped so shares x buy limit <= capital x min(Jay's `max_stock_pct`, 10% (D22d trims above 10%)) / 100, and by free cash; `max_stock_pct` (G152) is moved forward into F4-2 for this cap. **Stop price = the stop the same ticket's GTT uses (G150)**, so the rupee risk shown is the risk Jay really carries: today the D22b 18% / 20% stop; the S6 ATR stop (G149) only after Jay moves the GTT stop to it on the F2-2 family 3 result (Jay asked for the ATR stop - see 13.5.4). For a B grade the quantity is halved once, only after Jay adopts S17's halving (G167). The row shows quantity, rupee risk, % of capital and which cap bit. Unset or invalid input -> no quantity (never a guess). `engine/algo/sizing.py` stays the reference; Python and JS pass the same vectors. D39's note stays (real-money stock share 0% until the switch-on rule is met). | `website/data/test_vectors.json` `algo_sizing` extended (run by the JS and the Python suite): `risk_sizing_known_answer`, `risk_sizing_capped_by_max_stock_pct`, `risk_sizing_capped_by_d22d_10pct`, `risk_sizing_uses_ticket_stop_not_info_stop`, `risk_sizing_b_grade_halved_once`, `risk_sizing_invalid_input_gives_no_quantity`. | S | D85; B3-7 note |
| G152 (S9) | (a) Profile fields `max_stock_pct`, `max_sector_pct` (Jay's numbers); `wealth_core.js` new `capCheck(holdings, picks, prices, caps) -> Array` - warning when a pick at its G151 quantity would break a cap. (b) New `engine/config/driver_map.json` (driver -> NSE Indices industry nodes, each with a basis line, reviewed in the PR like `theme_map.json`; first list proposed by Claude: consumer spending, interest rates, crude oil, metal prices, government capex, export / US demand, rural / monsoon); `sameDriver(picks, holdings, map, minCount) -> Array` (minCount a setting, default 3). (c) Quality 30 members are already stored (`engine/config/index_membership_history.json`); the Momentum 30 constituent list is added from niftyindices (allowed source) inside the weekly benchmarks job; the weight comes from the monthly niftyindices factsheet top-10 only if a probe shows it parses, else "member, weight not available"; the flag uses Jay's own fund value from his MF rows, in the browser. | JS vectors `cap_check_stock_breach`, `cap_check_sector_breach`, `same_driver_three_picks`, `overlap_member_weight_unknown`; `engine/tests/test_benchmarks.py::test_momentum30_members_listed`. | M | D85; S12, D22d notes |
| G153 (S10) | `engine/algo/algo_backtest.py`: per strategy `max_losing_streak` and `p95_losing_streak` (seeded bootstrap of the trade order, 1,000 draws) into `algo_stats.json`; the same for the model backtest's trades; F2-3's `engine/algo/subledger.py` keeps `current_losing_streak`; a WATCH `STRATEGY_STREAK` row and a health-report amber when the live paper streak is above p95 (red above the backtest maximum). It never changes a strategy's status - Jay decides. | `engine/tests/test_algo.py::test_losing_streak_known_answer`; `engine/tests/test_algo_subledger.py::test_streak_alarm_above_p95_only`, `::test_alarm_never_changes_status`. | S | D85; PLAN-5 note |
| G154 (S11) | **The alert today:** ST7-8 (D22e) - a WATCH row at the weekly check when a model holding's net gain beats the 0.033%/day goal (planned in B4-1); plus D22d - a holding above 10% of the model is trimmed back to 5%. A strong winner beats the goal early, so the review keeps asking, and D22d halves a winner. **Proposed rule to show Jay (not built):** (1) the D22e row stays silent while the stock is still a winner on the model's own terms - rank within the top 20 (buy_top_n) AND close above its 200-day average - and appears, with the gain and the reason, when either fails; (2) D22d trims back to 10% instead of 5% (this changes Jay's rule D22d, so paper only). **Paper-first:** F2-2 family 7 "winner handling" (today's rules vs (1) vs (1)+(2)), reported with post-tax CAGR, drawdown, turnover and tax; Jay decides from the report. B4-1 is built as planned meanwhile (D22e is a WATCH row, never an order); if Jay adopts (1), a small follow-up PR changes the D22e branch. | With the variant: `engine/tests/test_backtest.py::test_family7_winner_handling_known_answer`; with the follow-up PR: `engine/tests/test_decision_rules.py::test_profit_review_silent_while_top20_and_above_200dma`. | S | D85; ST7-8, D22d, D23 notes |
| G155 (S12) | Uses G050's TER (B5-1) and the tracking difference (B4-1 / F2-5). Adds: the weekly benchmarks job reads NAV history from MFapi (allowed) for the factor index funds on the public list (`engine/config/mf_watchlist.csv`, B4-1 - no personal data); new `engine/research/fund_check.py` `rolling_returns(navs: list, years: int) -> dict` (min, median, max, share of windows beating the index TRI) and `fall_capture(fund_navs: list, nifty_tri: list, min_fall_pct: float = 10) -> list` (each Nifty 50 TRI fall of 10% or more: Nifty's fall vs the fund's); a fund younger than the window gets the same numbers from its index TRI less TER, labelled PROXY. F2-5's MF review card shows them. | New `engine/tests/test_fund_check.py`: `::test_rolling_3y_known_answer`, `::test_fall_capture_known_answer`, `::test_young_fund_uses_labelled_proxy`. | M | D85; PLAN-MF, D66 notes |

### 13.3 Proposed new batch F4 (only the items that fit no existing batch)

* **F4-1 `feat/f4-case-against`** (G145): `engine/decision/case_against.py`, `engine/decision/todays_list.py`, contract +
  validator, `website/assets/app.js` (Today row).
* **F4-2 `feat/f4-order-helpers`** (G146, G150, G151, G149's information line): `website/assets/app.js`,
  `website/assets/wealth_core.js`, `website/data/test_vectors.json`, glossary, the tick-size entry.
* **F4-3 `feat/f4-portfolio-check`** (G152): `engine/config/driver_map.json`, `engine/benchmarks.py` (Momentum 30 list),
  `website/assets/wealth_core.js`, `website/assets/app.js`. After F2-5 (shares the overlap code) and F4-2.
* **F4-4 `feat/f4-sector-checks`** (G148 step 2): only if the probe passes.
* **F4-5 `feat/f4-sector-trend`** (G166, S16): sectoral price indices in the store, `engine/config/sector_index_map.json`,
  `engine/decision/sector_trend.py`, `engine/decision/todays_list.py`, the case-against line. After F4-1.
* **F4-6 `feat/f4-setup-grade`** (G167, S17): `engine/decision/setup_grade.py`, `todays_list.py`, ledger grade tag,
  scorecard split, Today row, ticket halving switch. After F4-5 and F4-2.
* **Order inside F4:** F4-1, F4-2, F4-5, F4-6, then F4-3; F4-4 last (F4-1 / F4-2 / F4-5 / F4-6 share `todays_list.py`
  or `app.js`). **Proposed place:** after F3 and
  before A6, so the final audit covers it. F4-1 and F4-2 need only step-13 code (B3-7 tickets, B4 Today list), so Jay
  could pull them earlier - that changes D48's order and is his call.
* **Minutes (build):** F4-1 26, F4-2 26, F4-3 28, F4-4 0 or 26, F4-5 28, F4-6 26 -> about 134-160. Items folded into
  F2-2 / F2-3 / F2-4 / F2-5 add tests to those PRs (about 6-24 more with S13 / S14 / S17's replay). **Running:** about
  3-9 a month (G152 list, G155 NAV reads, G166 sector index calls inside existing jobs). **Claude at run time:** 0
  (only G148's option (b) would use the reader).
* **Skills:** india-quant-engine (G144, G145, G147, G148, G149, G153, G154, G155, G164, G165, G166, G167);
  india-wealth-dashboard (G146, G150, G151, G152, G167's Today row); india-backtest-auditor (second check of the
  family 6 / 7 / 8 and S13 / S14 reports); superpowers:test-driven-development.

### 13.4 Facts Jay should know (each said once)

* **S4:** the store holds about 5 years of bars, so "near the all-time high" can only be "near the 5-year high" until
  older history is added [High - AB2-7 publishes 5-year highest closes].
* **S5:** D3 stands - no free official ratio source reaches GitHub today; only a probe can change that [High].
* **S7 / S8:** real money in single stocks stays at 0% until the switch-on rule is met (D39, Jay's 11 Dec decision); the
  GTT numbers and quantities prepare for that day and serve the paper check meanwhile [High].
* **S11:** B4-1 (step 13) may build the D22e row before Jay decides; that is harmless (a WATCH row, never a sale) and
  the follow-up PR changes only its condition [High].

### 13.5 Jay's 5 more items of 14 Dec 2026 (S13-S17) - proposed batch and priority; Jay decides the order (D85)

**What Jay asked (14 Dec 2026, about 06:30 IST):** add 5 items on top of S1-S12 in this same plan PR, same rules (D85):
paper-first; no paid service, no new API, no automatic order; light on Claude usage and Actions minutes; Jay decides
the order; nothing merged without his yes. Checked on `main` `7153894` (14 Dec 2026). New gap rows G164-G167 in
`plan/Gaps_list.md` section 19; S15 gets no new row - as Jay said, it replaces the method of S8 (G151, rewritten above).

**Merged (tell-Jay list):** S13 with the built strategy `donchian_55` (only a 50 / 20 setting is new); S15 into S8 /
G151 and the built algo sizing (`engine/algo/sizing.py`); S16's "half quantity or skip" into S17's grade, so a pick is
never halved twice; S14's trailing stop reuses the ATR-trailing code of F2-2 family 3 and sits beside S11's family 7.
**New rows:** G164 (S13, partly built), G165 (S14), G166 (S16), G167 (S17).

#### 13.5.1 Summary

| # | Jay's item | Already in the plan or code? | Gap | Proposed batch | Priority | Paper-first route | Extra cost |
|---|---|---|---|---|---|---|---|
| S13 | Turtle rule: buy a new 50-day high, exit the whole position on a close below the 20-day low, re-enter on the next 50-day high | **Merged in part.** `donchian_55` is built and ACTIVE: close above the prior 55-day high with volume above its 50-day average, exit below the prior 20-day low or a 2 x ATR stop (`engine/config/algo.json:75`, `engine/algo/strategies.py:177-192`). Net of all costs: 213 trades, win rate 33.3%, profit factor 1.40, post-tax CAGR 11.9%, post-tax max drawdown -24.3% (`engine/config/algo_stats.json`, run 12 Dec 2026, window 22 Dec 2022 - 11 Dec 2026). **Left:** a 50-day entry without the volume filter, Jay's exit, explicit re-entry. | G164 | algo backtest + F2-3 sub-ledger | P1 (small; its paper clock starts sooner) | own paper sub-ledger (F2-3); signals stay INFORMATION_ONLY until the R1 bar is met after costs | seconds inside the existing algo backtest / evening runs |
| S14 | Book half at 1:1, trail the rest with a stop that only moves up | New. The algo engine has whole exits only (stop, `r_multiple` target, trailing, signal); no partial sale. **Touches a core rule:** the model has "no fixed take-profit"; a sale at +1R is a partial fixed take-profit, so for the model it stays a paper setting until Jay changes that rule. | G165 | F2-3 (algo exit option) + F2-2 family 7 (model setting) | P2 | paper variants only; live rules unchanged until Jay decides | 0-2 min a run |
| S15 | Size by risk: shares = floor(capital x risk % / (buy - stop)), default 1%, capped by the per-stock limit | **Merged** into G151 (replaces S8's method). Built for algo tickets: `engine/algo/sizing.py` and `website/assets/wealth_core.js` `algoQuantity` (line 922), default 1% (`algo.json` sizing). **Left:** the same on model BUY tickets, the right stop, Jay's per-stock cap. | G151 (rewritten) | F4-2 | P1 | display only; setting in the browser | 0 |
| S16 | Sector alignment before a BUY | **Partly:** `sector_rotation` ranks sectors by the median 63-session return of their stocks (`engine/algo/signals.py:80`); the store keeps only the Nifty 50 and Nifty 500 price indices (`engine/algo/data.py:197`). **Left:** sectoral price indices, a stock -> index map, the "sector against" tag. | G166 | F4-5 (new) | P2 | tag display only; half / skip only through S17, on paper first | ~1-3 min a month (a few more NSE MCP index calls in the evening job) |
| S17 | Setup grade A+ / B, B at half quantity, scorecard A+ vs B | New. | G167 | F4-6 (new) + F2-2 family 8 (history replay) | P2 | grade shown as information; half quantity on real tickets only after the paper result and Jay's yes | 0 |

#### 13.5.2 What each item builds (files, test written FIRST, register)

| Gap | What changes (files / functions) | Test written FIRST (file::test - what it asserts) | Size | Register |
|---|---|---|---|---|
| G164 (S13) | `engine/algo/strategies.py` `build_indicators` adds `don_high50` = `I.prior_max(h, 50)` beside `don_high55` (line 48); `engine/algo/strategies.py` `e_donchian` / `r_donchian` read the channel lengths and the volume filter from `params` (defaults keep `donchian_55` unchanged); `engine/config/algo.json` new entry `turtle_50_20`: entry = close above the prior 50-day high (no volume filter), exit = close below the prior 20-day low, whole position, checked on the close and filled at the next open like every exit (`algo.json` `exit_checks`). Stop used for sizing and the ticket = the level that really ends the trade (the S15 rule, 13.5.4). Two settings registered before the run, both counted as trials in the deflated Sharpe: (a) "Jay's exact rule" - exit on the 20-day low alone, so sizing uses entry minus the prior 20-day low on the signal day; (b) "with hard stop" - also exit on a close below the S6 ATR stop (G149), so sizing uses entry minus the higher of the two levels. (Corrected 14 Dec 2026: sizing (a) on the ATR stop while the exit is the lower 20-day low would understate the real risk.) Re-entry: a new 50-day-high close after an exit is a new signal (no cool-down); one open position per symbol. Status INFORMATION_ONLY until the R1 bar (`algo.json` activation) is met; its own sub-ledger in F2-3. A setting of a built strategy that Jay asked for, so D82 #11 ("more strategies not planned") is not reopened beyond it. | `engine/tests/test_algo.py::test_turtle_50_20_entry_and_exit_known_answer` (synthetic bars), `::test_turtle_reentry_on_next_50_day_high`, `::test_turtle_exit_sells_whole_position`, `::test_donchian_55_unchanged_by_params` (same signals and stats on the fixture as before); new `engine/tests/test_algo_subledger.py::test_turtle_subledger_net_of_costs`. | S | D85; PLAN-5 note |
| G165 (S14) | `engine/algo/algo_backtest.py`: new optional exit block `scale_out` {`at_r`: 1.0, `fraction`: 0.5, `trail`} in a strategy's config. On a close >= entry + 1 x (entry - initial stop), sell 50% at the next fill (whole shares on the ticket, rounded down; fractional in the backtest as today); from then the stop = max(previous stop, entry price, highest close since entry - 2 x ATR(14)), recomputed each close and never lowered; the rest exits on that stop or the strategy's own exit. Both legs pay `costs_tax.trade_cost` and the FY tax (`costs_tax.fy_tax`). Report per strategy: "whole exit" vs "half at 1R" side by side (post-tax CAGR, drawdown, profit factor, average R, tax paid). Model: F2-2 family 7 gets setting (4) "half at 1R", 1R = entry x 18% (D22b), paper only. `engine/algo/subledger.py` (F2-3) books partial fills; `engine/algo/live.py` ticket text: "Sell X shares at about Rs Y (1R reached); then raise the GTT stop to Rs Z" - the new stop is text each evening, the tool never changes an order (AD8). | `engine/tests/test_algo.py::test_scale_out_sells_half_at_1r_known_answer`, `::test_trailing_stop_never_moves_down`, `::test_scale_out_both_legs_pay_costs_and_tax`; `engine/tests/test_backtest.py::test_family7_half_at_1r_known_answer`; `engine/tests/test_algo_subledger.py::test_partial_fill_booked_once`. | M | D85; ST7-8, D22d, D23 notes; the core rule "no fixed take-profit" unchanged until Jay decides |
| G166 (S16) | (1) Data: the evening market-data job adds the NSE sectoral price indices to the store's `index/` folder through the same NSE MCP `get_index_history` call used for Nifty 50 / Nifty 500 (`engine/sources/nse_mcp.py:179`) - the index names read on the build day from niftyindices' sectoral list; a one-time 5-year back-fill, then one call per index per evening; a failed call keeps yesterday's bars (warning). (2) New `engine/config/sector_index_map.json`: NSE industry (the Nifty 500 list's industry column) -> sectoral index, each with a basis line, reviewed in the PR like `theme_map.json`; an industry with no sectoral index uses the median of its member stocks (the `sector_rank` code), labelled PROXY. (3) New `engine/decision/sector_trend.py` `sector_trend(closes: list, ma: int = 50, slope_sessions: int = 20) -> str` -> `UP` / `FLAT` / `FALLING` / `SHORT_HISTORY`; FALLING = close below its 50-day average AND that average below its value 20 sessions earlier (settings registered before any paper run, never tuned after). (4) `engine/decision/todays_list.py`: a BUY in a FALLING sector gets `sector: "against"` with the index, close, average, date and source, plus a case-against line (G145) "Sector against: <index> below a falling 50-day average"; the quantity effect comes only through S17's grade. (5) F2-2 family 8 compares "ignore", "half" and "skip" for sector-against buys on the paper clock. Contract + validator: additive optional field. | New `engine/tests/test_sector_trend.py::test_falling_known_answer`, `::test_short_history_never_guessed`, `::test_unmapped_industry_uses_labelled_proxy`; `engine/tests/test_case_against.py::test_sector_against_line`; `engine/tests/test_nse_mcp.py::test_sector_index_history_parsed` (recorded fixture); validator test: the `sector` field is optional and checked when present. | M | D85; CLAUDE.md source list unchanged (NSE MCP and niftyindices are already allowed) |
| G167 (S17) | New `engine/decision/setup_grade.py` `grade(row: dict, checks: dict) -> dict` {grade, weak: [codes], basis}. Fixed checks, registered before the paper run, each PASS / WEAK / MISSING: (1) trend clean - G147 `trend_state` not `LONG_DOWNTREND` and close above its 200-day average; (2) sector aligned - G166 not FALLING; (3) not stretched - G145 line 3 not triggered; (4) no results or board meeting within 5 sessions (G145 line 2); (5) volatility not in the universe's top fifth (G145 line 4). The hard rules (regime, red flags, rank) are not grade checks - they already block a BUY. A+ = all PASS; B = exactly one WEAK; two or more WEAK: "WATCH, no quantity" (Jay, 14 Dec 2026, D85 - it also covers S16's "skip"; paper first). A MISSING check is never a PASS: one MISSING check makes the grade at best B; when a check is MISSING for a data outage (its source down for the whole list, not one stock), every pick shows "INCOMPLETE - <check> data missing" instead of WATCH, so an outage never turns the list into WATCH by itself (Jay, 14 Dec 2026, D85). `todays_list.py` attaches the grade to each BUY; the Today row shows it and the weak check; the ticket halves a B quantity (G151) only after Jay's yes. Scorecard: the paper ledger and the F2-3 sub-ledgers tag each fill with its grade; `engine/research/backtest_evidence.py` and the Performance page show A+ and B separately (trades, win rate, average net return, profit factor - after all costs) with the evidence bar and "too few trades" below 30 per grade; halving B quantities on real tickets is proposed for adoption only at 60 or more closed trades per grade (the activation bar of `algo.json`) and Jay's yes (Jay, 14 Dec 2026, D85). History: F2-2 family 8 replays the price-only checks (1), (2), (3), (5) over the store's signal window (store from 7 Dec 2021; after the 260-session warm-up the same window as `algo_stats.json`, 22 Dec 2022 - 11 Dec 2026, about 4 years), labelled "check (4) not replayed - no history of results dates in the store". | New `engine/tests/test_setup_grade.py::test_all_pass_is_a_plus`, `::test_one_weak_is_b`, `::test_two_weak_is_watch`, `::test_missing_counts_as_weak`; `engine/tests/test_research_kit.py::test_grade_split_says_too_few_below_30`; `engine/tests/test_backtest.py::test_family8_grade_replay_known_answer`; JS vector `b_grade_quantity_halved_once`. | M | D85; PLAN-7 note |

#### 13.5.3 Batch placement

S13 and S14 go into the algo work of F2-3 (and S14's model setting into F2-2 family 7); S15 into F4-2; S16 into the new
F4-5; S17 into the new F4-6 plus F2-2 family 8. Order and minutes: 13.3 (updated). Dependencies: S15 needs G150 (the
ticket's stop) and the `max_stock_pct` field; S17 needs S4 (G147), S16 (G166), S2 (G145) and S15 (G151).

#### 13.5.4 Facts Jay should know (each said once)

* **S14 vs a core rule:** "no fixed take-profit" is a model sell rule; selling half at +1R is a partial fixed take-profit,
  so for the model S14 can only run on paper until Jay changes that rule [High - CLAUDE.md core rules].
* **S14 may cost return:** in `donchian_55` (net of costs) the average win is +21.7% and the average loss -7.3%, with a
  33% win rate - the profit comes from a few big winners; booking half at 1R caps half of each of them. The paper
  result decides [Medium - typical of trend-following; not yet measured on this data].
* **S15 stop:** sizing on a closer stop than the GTT stop multiplies the real risk. Example: 1% risk sized on a 6% ATR
  stop while the GTT sits 18% below -> a position of about 16.7% of capital and a loss of about 3% of capital when the GTT triggers (about 1.8% once the 10% per-stock cap applies; still 1.8 x the intended risk). On the D22b 18% stop, 1% risk gives about 5.6% of capital per stock - close to today's 5% equal weight. So the quantity uses the
  ticket's own stop: D22b today, the ATR stop once Jay moves the GTT to it [High - arithmetic]. The formula also needs
  "x capital" (risk % of capital / (buy - stop) alone is not a share count) - written that way here [High].
* **S17 timing:** a month of live picks gives far fewer than 30 trades per grade, too few to judge; the family 8 replay
  gives price-only A+ vs B evidence over about 4 years at once (5-year store minus a one-year warm-up), and the live split keeps building [High].
* **S13:** 50 vs 55 days is close to the built strategy, so similar results are likely; the extra setting is counted as
  a trial so it cannot flatter the evidence [Medium]. `donchian_55`'s last 12 months are weak: net +1.7% on 41 closed
  trades with a negative expectancy (about -Rs 985 a trade, `algo_stats.json` run 12 Dec 2026); its average trade is
  0.43R, which also bears on S14 [High - algo_stats.json].
* **IDs and merge:** G164-G167 are free on `main` `7153894`; if `main` takes them first, they are renumbered when this
  branch is rebased. Rebased onto `main` `7153894` on 14 Dec 2026: G164-G167 and D85 still free (main uses G156-G163,
  D86-D89), next free gap ID G168; counts on that base - open gap rows 119 -> 131 (S1-S12) -> 135 (S13-S17),
  register 432 -> 433 rows (D85, NOT DONE 58 -> 59) [High - counted on the rebased files].

## 14. Features considered (V028 / V029 desk study, MG-4, 18 Dec 2026; register D143)

**What was studied.** V028: functional ideas from investor sites and apps in the US, UK, Europe, Australia and New
Zealand. V029: other online, downloadable and spreadsheet calculators. One desk study by Claude, Rs 0, no Actions
minutes (Jay, D82 #9). V022 (hourly refresh) is not here: Jay cut it with his own yes (D82 #9).

**How each idea was judged.** It is ADOPTED (new gap row) only if all five hold: (1) it helps the Today list or Jay's
own decisions; (2) it needs only allowed data (CLAUDE.md rule 3), no paid data or spending (rule 4); (3) it changes no
rule Jay decided (rule 8); (4) every number it shows has a source - no assumed returns (rule 2); (5) personal data stays
in the browser (rule 5). Otherwise REJECTED with the reason. Pages were read through web search on 18 Dec 2026 from the
vendors' own public pages and help pages; no feature was tried with a login [Medium - features as described by the
vendors, not tested].

| # | Idea (plain words) | Where seen (country; page; read) | What MarketMind has now | Verdict | Why / gap row |
|---|---|---|---|---|---|
| 14.1 | A yearly return of Jay's own money that counts when each buy was made and its size (money-weighted, like XIRR), set beside the index | Sharesight (New Zealand); help.sharesight.com/performance_calculation_method/ and sharesight.com blog "Time-weighted vs. money-weighted"; 18 Dec 2026 | Model CAGR and paper-ledger numbers; My Portfolio shows the gain per lot, no yearly rate for Jay's own holdings | **ADOPT** | **G268** - XIRR of the holdings from `holdings.csv` buy dates, quantities and prices plus the latest close, beside the same rupees on the same dates in the NIFTY 50 TRI (published benchmark file); browser only; dividends counted only when the file has them, else the line says "dividends not counted" |
| 14.2 | The rupee cost of a fund's fees, not just the % | Pew Charitable Trusts fee calculator (US), pew.org "How fees affect retirement savings over time"; Empower Retirement Fee Analyzer (US), support-personalwealth.empower.com; justETF savings-plan calculator (Germany), "cost at fund level" line; 18 Dec 2026 | MF review shows each TER % and the lowest-TER direct plan of the index (MB-1b, AMFI TER page) | **ADOPT** | **G269** - per held fund: (its TER minus the lowest-TER direct plan of the same index) x Jay's current value = rupees a year now; a 10 / 20-year figure only with a growth rate Jay types himself, shown as his assumption (rule 2) |
| 14.3 | A decision journal: what I did with each idea and why, then which choices paid | justETF free version (Germany), "keep track of your investment decisions in a journal", justetf.com free page; TraderSync (North America), setup and mistake tags with results per tag; 18 Dec 2026 | The paper ledger tracks the MODEL; expert calls are tracked; nothing records what Jay did with a Today row | **ADOPT** | **G270** - per Today row: taken / skipped / changed + a short reason, kept in the browser and saved as a CSV Jay keeps (like `holdings.csv`, never committed); the Performance page later shows taken vs skipped rows against the published closes; display only, never a rule or rank input |
| 14.4 | Look through every stock inside your funds plus your own stocks (stock intersection) | Morningstar Portfolio X-Ray, "Stock Intersection" (US / UK); portfolio.morningstar.com X-Ray page; 18 Dec 2026 | `pickFundOverlap`: a pick inside an index your fund tracks (list membership, MB-1b) | REJECT | The weight of each stock in a fund needs the AMC's monthly portfolio files - not an allowed source (rule 3); index funds are already covered by list membership |
| 14.5 | Add a value factor to the rank (Quality + Value + Momentum) | Stockopedia StockRanks (UK); stockopedia.com academy "What are the StockRanks"; 18 Dec 2026 | Rank = 50% NSE quality-list membership + 50% momentum | REJECT | The rank formula is Jay's rule (rule 8); value needs company accounts that no allowed source gives; it could only come back as a research variant (RN-2) with his yes |
| 14.6 | One picture per stock from many pass / fail checks | Simply Wall St "Snowflake" (Australia); support.simplywall.st "How does the Snowflake work"; 18 Dec 2026 | Case against (nine checks per BUY row), red flags, setup grade | REJECT | Already built in our own terms; their valuation and growth checks need analyst forecasts (paid, not allowed) |
| 14.7 | Monte Carlo: "% chance of reaching my goal" | Portfolio Visualizer (US), Monte Carlo tool as described in its reviews (aaii.com, robberger.com); 18 Dec 2026 | Planner and the 0.033%/day goal monitor (Jay's rule) | REJECT | Needs an assumed return and spread (rule 2) or resampling of a short Indian TRI history; a precise-looking % would rest on that guess; adds nothing to the Today list |
| 14.8 | Historical withdrawal success for retirement | FIRECalc (US), firecalc.com FAQ (US history since 1871); cFIREsim (US); 18 Dec 2026 | None | REJECT | Drawing down a corpus is not in this project's scope; the Indian TRI files we hold start far later, too few independent 30-year periods |
| 14.9 | Rebalance-to-target-weights calculator | White Coat Investor rebalancing spreadsheet (US); extraETF rebalancing calculator (Germany); freefincal rebalancing simulator (India, spreadsheet); 18 Dec 2026 | Model sizes and trims by rule (trim above 10%, sell rules); planner core / satellite amounts | REJECT | A free target-weight tool would compete with Jay's decided trim and sell rules |
| 14.10 | Upcoming dividends ("future income") | Sharesight performance report page (New Zealand); 18 Dec 2026 | CASH_EVENT_CHECK alerts from the store's corporate actions | REJECT | Covered where it matters for a decision (ex-dates as alerts); an income forecast gives no buy or sell reason |

**Built 24 Dec 2026 (#253; register D178, D179):** 14.1, 14.2 and 14.3 are on the site. One difference from the table: the journal (14.3) is kept in the open tab and in Jay's CSV only, because the site rule forbids browser storage.

**Coverage.** US: Portfolio Visualizer, FIRECalc / cFIREsim, Empower, Pew, White Coat Investor; UK: Stockopedia,
Morningstar UK; Europe: justETF, extraETF; Australia: Simply Wall St; New Zealand: Sharesight. Calculators and
spreadsheets (V029): Pew, justETF savings plan, FIRECalc, White Coat Investor, extraETF, freefincal.

**Result.** 3 adopted (G268-G270, all low, browser and display only; after Check 3, never on gate P5's path - display
changes may merge during P5), 7 rejected. The requirements CSV rows V022 / V028 / V029 still say "Cut (by Claude)";
PF-3 rewrites them with G104's CSV part (Jay's yes D82 #9 for V022; this section for V028 / V029).
