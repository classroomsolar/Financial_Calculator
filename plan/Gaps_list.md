# MarketMind - Gaps list (what was discussed or decided vs what was built)

**Workflow step 6 (Sir, 12 Dec 2026).** Read `plan/Decision_Register.md` first. This file puts side by side what Sir
decided (and what was discussed and accepted) and what exists on `main` now, one row per gap. It uses files 3-5 of the
workflow: `plan/Development_Report.md`, `plan/Decision_Register.md`, `plan/Audit_report.md`, plus
`requirements/COMPLETE_REQUIREMENTS_REGISTER.csv` and Project doc `claude/HANDOVER_2026-12-12.md` (sections A-E).
**No fixes and no research here** - how each gap is solved is step 7; the correction plan is step 8
(`plan/Development_SoFar.md`). All times IST.

## 0. How to read this list

* **Step 7 PART A (12 Dec 2026, `main` `85519af`):** an independent check of handover sections C and D corrected wording and evidence in
  many rows, closed G078 and G083 with evidence (Vercel API) and added no row (every item already had one) - section 16.
* **Checked on:** `main` `848b344` (12 Dec 2026). The audit report's code evidence was taken on `4058743`; the three
  later commits (`671e650`, `571e542`, `848b344`) changed only documents and the requirements CSV, so every code line
  cited there still holds. `848b344` (#74) closed AR-O03 while this list was in review: its row G094 stays as a
  closed placeholder so the IDs do not move (G078 and G083 likewise since step 7 PART A).
* **Coverage rules (Sir's step 6 instruction and D78).**
  * Every register row that is PARTIAL, NOT DONE or INVESTIGATE (105 rows on `848b344`, plus Dec2 set DONE -> PARTIAL and the new row PLAN-7, both in this step) is linked to at least one gap row - checked by the table in section 11.
  * Every requirement whose triage is not Done (63 rows, the 8 cut with Sir's own yes left out) is linked to a gap
    row - section 12.
  * Every item cut WITHOUT Sir's own yes is in - section 10.
  * Every open audit issue of `plan/Audit_report.md` (107) has its own gap row; AR-E01 and AR-N01 are at the top,
    marked **build batch 1** (D79).
  * D78: items cut with Sir's own yes are left out (REQ-1: O002, O005, O037, O039, O040, V060, V061, V026; Dec12;
    D38-4; D38-5; D9; R16).
* **Columns:** ID | what was decided (plain words) | what exists now | the gap | type | severity | evidence |
  register row | audit ID.
* **Type:** *wrong build* = built against a decision; *not built* = decided, nothing built; *partly built* = some of
  it built; *unacted decision* = a decided operation, check or record that was never done (no code needed, or code
  exists but was never run); *audit issue* = a bug or a document/record fault found by an audit that no single
  decision covers; *my choice needed* = cannot move until Sir chooses (options in section 13).
* **Severity** (same scale as `plan/Audit_report.md` section 0): *critical* = can give a wrong BUY / SELL / EXIT or a
  wrong published number today, or leak private data; *high* = breaks or silently weakens the daily chain, or live
  output goes against a decision Sir made; *medium* = wrong or missing behaviour with limited effect, or a decided
  feature only partly built; *low* = docs, wording, hygiene, a missing test for code that works.
* **Evidence:** `file:line` on `main`, a commit, a run id or a data-branch file. "DevRep obs N" =
  `plan/Development_Report.md` section 5; "HO C12" = handover section C row 12.
* Rows are grouped by area; inside an area, highest severity first. Gap IDs (G001...) are fixed from now on and are
  never renumbered; step 7 and step 8 cite them.

## 1. Build batch 1 - the two critical issues (D79: first batch of `plan/Development_SoFar.md`, built first in step 13 with a reproducing test)

| ID | What was decided | What exists now | The gap | Type | Severity | Evidence | Register row | Audit ID |
|---|---|---|---|---|---|---|---|---|
| G001 | **BUILD BATCH 1.** A stock whose demerger is not yet adjusted must never get a SELL from the false price drop: the backtest keeps such a stock out of ranking from 20 sessions before to 20 after the ex-date (W3a-2); the real cure is a reviewed demerger ratio (Dec16); held stocks get WATCH DATA (AB1-5). | The live engine still ranks the stock on the series with the false drop; only its BUY is blocked and stop-loss / trim are switched off across the ex-date. The weekly rank exit (D22a) still applies, in the paper ledger and in Sir's holdings verdict (the browser suppresses only STOP_LOSS / TRIM). Live file: HINDUNILVR rank 116, HEGAM 342, VEDL 399, each flagged `DEMERGER_UNADJUSTED_REVIEW`. | A held stock can get a false rank-exit SELL. No test reproduces it. | wrong build | critical | `engine/decision/prices.py:292-295`; `engine/decision/rules.py:274-279`, `:296-307`; `website/assets/wealth_core.js:1043, 1113-1114`; live `website/data/latest.json` watchlist | AB1-5, W3a-2, Dec16, D22a, D79 | AR-E01 |
| G002 | **BUILD BATCH 1.** A red flag is CONFIRMED only on solid evidence (D20); every newspaper item is checked against the cited page before publishing (D31, AB4-2 grounding); fix every 12 Dec reader failure incl. FE scanned pages (D64). | Scanned pages (no text layer) skip the grounding and copy checks; only the keyword test on the reader's own summary runs. No red-flag code reads `UNVERIFIABLE_SCANNED`, so one paper's "hard event" read from a page image can become CONFIRMED and give SELL / EXIT. 12 Dec: 81 of 82 FE items UNVERIFIABLE_SCANNED (the 82nd had no summary); FE gave 11 of the 20 red flags (all unresolved to a symbol that day, so no live false SELL yet). | A red flag from a scanned page alone can become CONFIRMED. No downgrade rule, no OCR, no reproducing test. | audit issue | critical | `engine/news/copycheck.py:87`; `engine/news/session_mode.py:730-736`; grep `UNVERIFIABLE_SCANNED` in `engine/redflags/` = 0 hits; `origin/news-facts:2026-12-12/run_report_2026-12-12.json` | D64, D31, AB4-2, D20, D79 | AR-N01 |

## 2. News engine, reader, NSE filings, red flags

| ID | What was decided | What exists now | The gap | Type | Severity | Evidence | Register row | Audit ID |
|---|---|---|---|---|---|---|---|---|
| G003 | Every page of every paper read every weekday (D8, AD7, D17, WR4); fix the 12 Dec failures (D64). | No check compares the last page read with the paper's page count, and a text-route file records no PDF page count (its `pages` = text sections). 12 Dec: BS text ends at printed page 14 (highest printed page in its facts; the run report still counts BS 31 of 31 text sections read; the 20-page total is in the handover only); ET shows 14 page markers for about 26 pages (cut not proven). | Pages can go missing with no alarm; the page count needed to prove it is not captured. | audit issue | high | `origin/news-facts:2026-12-12/run_report_2026-12-12.json` (BS `printed_page_headers` 14); `engine/news/session_mode.py:293-316`; DevRep obs 18 | D64, D8, AD7, D17, WR4, D33 | AR-N02 |
| G004 | Claude builds a PDF splitter (Google Apps Script in Sir's Drive, parts under 10 MB before 09:30); Sir never splits papers (Dec8, re-affirmed 12 Dec; WR4). | Nothing: no splitter in the repo. Every file over 10 MB goes by the text route and is PARTIAL at best (ET, Mint, BS PARTIAL on 12 Dec). | Splitter not built (cut inside D43 without Sir's own yes; Sir reversed the cut). | not built | high | `git ls-files` (no splitter); `engine/config/news_reader.json:16`; `engine/news/session_mode.py:134` | Dec8, D8, AD7, D33 | AR-N03 |
| G005 | Reader publishes facts every weekday; use the paid plan to the full until 6 Jan (D55, AD14, D17, D72). | Facts on 1 of 3 weekdays 9-11 Dec (10 Dec NO_PAPERS; 11 Dec no run - shared usage limit), plus Saturday 12 Dec. | Daily delivery not reliable; causes of the misses not fixed (WR3). | unacted decision | high | `origin/news-facts:runs.log` (no 11 Dec line; 10 Dec NO_PAPERS); DevRep 3B.4 | D55, AD14, D17, D72, AD7 | AR-N05 |
| G006 | NSE filings fetched and published every weekday by the reader (D30); failures fixed (D64). | 3 of 6 feeds counted FAILED on 12 Dec (2 of 6 on 11 Dec). A feed is counted failed both when it is quiet (newest item older than the window) and when its pubDate cannot be read; the reason per feed is never published (`engine/redflags/filings.py:147` rejects extra keys). The runner fetched all 3 "failed" feeds with HTTP 200 at 11:17 the same day (run 48938092591). 0 red-flag filings published so far. | Real failures and quiet feeds are not told apart; pledge and results flags are missed. | audit issue | high | `origin/filings-facts:runs.log` (12 Dec `failed=Corporate Actions\|Financial Results\|Reason For Encumbrance`); `engine/news/filings_fetch.py:86-91`; `engine/redflags/filings.py:147`; run 48938092591; DevRep obs 21 | D64, D30 | AR-N10 |
| G007 | Every page read; completeness provable (D64, D33). | Mint text has no page markers; 10 of 16 sections were Lounge. | Mint completeness cannot be proven. | audit issue | medium | `origin/news-facts:2026-12-12/run_report_2026-12-12.json` (Mint `printed_page_headers` 0); `engine/config/news_reader.json:25-26` | D64, D33 | AR-N04 |
| G008 | Alert when a weekday has no news-facts by 10:30 (D64); daily monitoring (PLAN-MON). | Health check due time for the reader is 10:45; it is scheduled at 11:41 (cron) and about 11:45 (timer), after the list, and neither slot has run yet (first slot Mon 14 Dec; the first alarm for the missing 11 Dec run came at 19:48). | No 10:30 alert. | not built | medium | `engine/ops/health_report.py:46`; `.github/workflows/health_check.yml:20` | D64, PLAN-MON | AR-N06 |
| G009 | Reader runs weekdays only and its record matches the work (D17). | The Mon-Fri task fired on Saturday 12 Dec 09:49, its record says FAILED at 09:50, yet filings (09:52), facts (10:03) and the morning dispatch (10:04) followed; which session did the work is unknown. | Run record wrong; schedule fired on a Saturday; cause not found. | audit issue | medium | DevRep obs 15; `origin/news-facts:runs.log` (12 Dec PARTIAL 10:03:53) | D17 | AR-N07 |
| G010 | Fix the run that stopped mid-way (D64). | Restart was clean once; cause not recorded; no stage is restart-safe by test. | No resume / checkpoint; cause unknown. | audit issue | medium | handover D8 only (no trace in any log; may be the same event as G009); `engine/news/session_mode.py` (grep "resume" = 0 hits) | D64, D17 | AR-N08 |
| G011 | Full read of every page, no time box; facts spot-checked against the PDFs in Z.1 (D31, PLAN-Z1). | 95 pages / sections with four verifiers read in about 14 minutes; no spot-check has been done. | "Full read" not proven against the PDFs. | unacted decision | medium | DevRep obs 17 | D31, PLAN-Z1 | AR-N09 |
| G012 | A missing or failed filings day turns the health check red once the filings route is live (B3-9). | `FILINGS_ROUTE_LIVE = False`: a failed filings day is only a DEV_GAP note. | Filings failures never go red. | partly built | medium | `engine/ops/health_report.py:50, 291-294` | B3-9, R.1b | AR-N11 |
| G013 | Keep NSE-filing red flags free after 6 Jan (D37); GitHub-side fetch is a new daily source, so Sir decides (R.1b). | Runner got HTTP 200 on all 6 feeds (11 Dec, and again 12 Dec 11:17 IST, run 48938092591, incl. the 3 feeds the reader called failed that morning); `filings_fetch.py` exists; the daily job reads only branch `filings-facts`. After 6 Jan only SEBI / RBI / IBBI can CONFIRM a flag. | Free filings route not decided and not built. | my choice needed | medium | `.github/workflows/daily_run.yml:238-245`; `RESEARCH_UPGRADE_SPEC.md:688-701`; `engine/news/filings_fetch.py`; runs 48938092591 and the 11 Dec probe | R.1b, D30, D37, D20 | AR-N12 |
| G014 | Newspaper layer after 6 Jan at Rs 0 is Sir's choice; without a choice news is MISSING (R.4, D37). | No choice recorded; GitHub Models dropped (D54). | Choice not made. | my choice needed | medium | register R.4 INVESTIGATE; `RESEARCH_UPGRADE_SPEC.md:719-723` | R.4, D37 | AR-N13 |
| G015 | A free daily runner job reads EVERY LINE of every article on newspaper and big Indian financial-media websites since its last run (Monday covers the weekend); paywalled = headline, PAYWALLED; now and after 6 Jan (D51). | Headline feeds only: titles and links (D32). | Full-article job not built; allowed-source list not extended. | not built | medium | `engine/news/feeds.py:12-15`; `engine/config/news_feeds.json` | D51 | AR-N14 |
| G016 | Analyse EVERY stock that experts recommend, even outside the rank band, plus stocks linked to goods and services mentioned (D65). | Every expert call is listed with only the stock's rank and decision; Today's list rows (gates, news signal) come from the rank band only, so a called stock outside the band is never analysed; 12 Dec only 3 calls (all Blue Star), 0 from ET / FE / Mint; no recall check against the PDFs. | Called stocks outside the band are not analysed; recall unknown. | partly built | medium | `engine/decision/todays_list.py:363-372`, `:1030` (`_in_band`); `origin/news-facts:2026-12-12/run_report_2026-12-12.json` (`items_kept.stock_calls` 3) | D65 | AR-N15 |
| G017 | Theme map: add companies to themes from NSE's industry classification when it improves the list (Dec23; old step 7.11). | 33 themes, 10 companies added by name; 357 of 500 universe rows have no industry. | Theme expansion not built (cut in D43 without Sir's own yes); industry data missing. | partly built | medium | `engine/config/theme_map.json`; `engine/config/universe/nifty500.csv` (`industry` on 143 of 500 rows, `basic_industry` on 44) | Dec23, D65 | AR-N16 |
| G018 | Red flags outside the list are matched to NSE symbols (D64: SpiceJet). | Resolver knows only Nifty 500 names and aliases; SpiceJet (11 items, 9 of them red flags) and 23 other names unresolved on 12 Dec (34 items in all). | No lookup against the full NSE equity list. | audit issue | medium | `engine/config/news_reader.json:116`; `engine/news/session_mode.py:1197`; `engine/news/resolver.py:9`; `engine/news/aliases.csv` (no SpiceJet) | D64, AB4-4 | AR-N17 |
| G019 | Cross-check news against NSE filings by symbol and date (requirement O014). | Filings and newspaper items are only pooled per symbol for red-flag levels and listed together per stock; nothing checks that a news fact agrees or conflicts with a filing of the same symbol and date. | Agreement / conflict check not built. | not built | medium | `engine/redflags/rules.py:594-689` (pooling only); `engine/news/stock_layer.py` | PLAN-O014 | AR-N18 |
| G020 | R.3 filings-headline probe: 5 weekday runs, then a comparison. | 2 of 5 runs by 12 Dec (one hand dispatch; one was Friday's cron delivered on Saturday, so only one ran on a weekday); probe stops on 24 Dec. | Probe incomplete; comparison not made. | unacted decision | medium | `gh api .../workflows/filings_headline_probe.yml/runs` total_count 2 (12 Dec) | R.3 | AR-N20 |
| G021 | Reader prompt says "read every line of every page, not headings", extended for splitter parts and web facts, pasted ONCE at the end of the build (D52, D53). | Draft only (Project doc `claude/READER_TASK_PROMPT_v2_2026-12-12.txt`). | Prompt not extended and not pasted; the one-time change is still to come. | partly built | medium | register D52 NOT DONE | D52, D53 | AR-N25 |
| G022 | ASM / GSM / ESM surveillance lists probed from GitHub and Apps Script; dropped only if reachable from neither (PLAN-C2-2). | No URL configured; never probed. | Probe not done. | unacted decision | low | no ASM/GSM URL in `engine/config/redflag_sources.json` or any workflow (grep); `RESEARCH_UPGRADE_SPEC.md:682` | PLAN-C2-2 | AR-N19 |
| G023 | Headline feeds work (D32). | Both Moneycontrol feeds empty on all four days 9-12 Dec. | Two feeds dead; not fixed or dropped on record. | audit issue | low | `engine/config/news_feeds.json:29-30`; DevRep obs 25 | D32 | AR-N21 |
| G024 | Unneeded files removed from branches (D57); news layer counts only real editions. | `news-facts` still holds the retired 7 Dec SECRETS_MISSING files; 2026-12-07 counted as an edition. | Stale data counted. | audit issue | low | `origin/news-facts:2026-12-07/run_report_2026-12-07.json`; `engine/decision/newsfeed.py:183-190` | D57 | AR-N22 |
| G025 | Dispatch input `trigger` tells reader / timer / manual starts apart (O-4); reader prompt change (D52). | Morning runs started by the reader are logged "trigger manual". | Reader starts cannot be told from hand starts. | audit issue | low | `.github/workflows/daily_run.yml:10-12, 75`; run of 12 Dec 04:34Z "trigger manual" | O-4, D52 | AR-N23 |
| G026 | Reader task connectors = Google Drive, GitHub, NSE cm-market, nse-bhavcopy, Claude Code Remote; the other 17 off (Dec6); docs match the task (D52, D53). | Task has 4 connectors (no Claude Code Remote); prompt allows 3; PM 6 lists 2; prompt installs `pypdf` unpinned (CI pins 7.3.0); 12 Dec the reader wrongly said no website check exists. | Task, prompt and docs disagree. | partly built | low | DevRep obs 23, 28; `PROJECT_MASTER.md:42`, `:813`, `:1032`; `.github/workflows/ci.yml:39`, `:134` | Dec6, D52, D53 | AR-N24 |
| G027 | Texts tell the truth about NSE access (AD13 note; P7). | Code and config still say NSE blocks GitHub, though a runner got HTTP 200 on all six feeds. | Wrong texts. | audit issue | low | `engine/redflags/filings.py:3, 55`; `engine/news/filings_mode.py:4`; `engine/news/filings_fetch.py:16`; `engine/config/nse_filings_feeds.json:2`; `RESEARCH_UPGRADE_SPEC.md:676` ("both blocked"), `:712` ("0 runs") | AD13, R.1b, P7 | AR-N26 |

## 3. Decision engine, sell rules, Today's list, expert scorecard

| ID | What was decided | What exists now | The gap | Type | Severity | Evidence | Register row | Audit ID |
|---|---|---|---|---|---|---|---|---|
| G028 | The FINAL list carries the same morning's news (AB5-1); one merged list using the morning's papers (G1). | `edition_date` maps Saturday / Sunday to Friday: on 12 Dec the runs ignored that day's facts (published 10:03) and so all 20 of its newspaper red flags (2 resolved to a symbol: YESBANK, VEDL; 18 unresolved, 9 of them SpiceJet); the weekend list went out with news MISSING and only the 2 FORTIS flags of the 9 Dec window. | Weekend edition bug. | audit issue | high | `engine/decision/calendar.py:80-86`; `engine/decision/pipeline.py:332`; `origin/daily-log:daily_log.txt` (12 Dec 12:23); run 48931440147 | AB5-1, G1 | AR-E02 |
| G029 | Weekends: Friday's list stays live; a new list comes on Monday (D62); jobs as in S10 with D62. | Sat 12 Dec: weekly (09:13), morning (10:05, FINAL) and catch-up evening (12:23, PROVISIONAL) each committed `latest.json`; `publish_check` blocks only market hours; a test asserts a Saturday evening list publishes. | Weekend runs replace Friday's list; the lock-in test says the opposite of D62. | wrong build | high | commits `5994a01`, `bba13a7`, `e612b62`; `engine/ops/schedule_guard.py:332-347`; `engine/tests/test_audit_b_f2_ops.py:95` | D62, S10, AB5-1 | AR-E03 |
| G030 | Expert scorecard price = the day's average traded price after publication, not the open (Dec10; batch 7 step 7.7 OPS-18). | Price = OPEN of the edition date, which passes before the 09:30 reader publishes; the docstring says "read before the 09:15 open" and the glossary "tracked from Monday's 9:15 open". | Wrong pricing point. | wrong build | high | `engine/decision/scorecard.py:3-4, 35-38, 124`; `website/data/glossary.json:2089` | Dec10, D24, D18, PLAN-4 | AR-E04 |
| G031 | An expert's hit rate is shown only after 20 calls (R9). | Hit rates (raw and shrunk) always rendered. | No 20-call gate (parked without Sir's own yes). | wrong build | high | `website/assets/app.js:1216-1217`; live `latest.json` scorecard shows a 100% raw hit rate from 1 resolved call | R9 | AR-E05 |
| G032 | Trim above 10% (D22d); weekly buys (S5, D21). | When one held position cannot be valued, TRIM and all weekly BUYs are skipped with no row or note. | Rules skip silently. | audit issue | high | `engine/decision/rules.py:74`, `:310`, `:343` | D22d, S5, D21 | AR-E06 |
| G033 | Weekly rank exit for every held stock (D22a). | A held INSUFFICIENT_DATA stock is never rank-exited and gets no WATCH row. | Silent skip, no row. | audit issue | medium | `engine/decision/rules.py:277` | D22a, S5 | AR-E07 |
| G034 | Corporate-action residual above 12% is flagged (6C-S6) so a mis-adjusted series is not trusted. | Store writes `CA_RESIDUAL_ABOVE_12PCT` (15 symbols); nothing reads it. | Flag unused: ranks and stops use the series unchecked. | wrong build | medium | `engine/universe/backfill.py:406` (only writer) | 6C-S6 | AR-E08 |
| G035 | Profit-taking: a profit alert / sell-review on a holding, no forced sale (D22e; requirement V050). | Browser shows an INFO "ahead of goal" chip; engine emits nothing ("nothing is emitted"); no sell-review prompt. | Engine alert and sell-review prompt missing. | wrong build | medium | `engine/decision/rules.py:21`; `website/assets/app.js:808` | D22e | AR-E09 |
| G036 | Quality score for overlapping index lists: run the comparison, then Sir decides (Dec11; CODE-12). | A stock in both Nifty 200 and Midcap 150 lists scores 0.333 vs 0.5 (about 35 momentum places); comparison never run. | Comparison not run; Sir's choice waits on it. | my choice needed | medium | `engine/quality_lists.py:7-11, 482-501`; `engine/scoring.py:12` | Dec11, PLAN-4 | AR-E10 |
| G037 | An expert source moves a rank by AT MOST +/-5 places (D18). | Every qualifying source gets the full +/-5. | Code reads "at most" as "always". | wrong build | low | `engine/decision/scorecard.py:135-142` | D18 | AR-E11 |
| G038 | Clear run notes (S9). | Evening note says "no rule fired" when the orders were already recorded by an earlier run on the same close. | Misleading note. | audit issue | low | `engine/decision/pipeline.py:576-582` | S9 | AR-E12 |
| G039 | Momentum half "NSE-index style" (AD11); fix CODE-16 (PLAN-4); R3 decides the live formula. | Each window's return divided by that window's own volatility (NSE uses one 1-year volatility). | Code and its label disagree. | audit issue | low | `engine/scoring.py:1, 8-10, 111-118, 132-135` | PLAN-4, R3, AD11 | AR-E13 |
| G040 | Quality lists refreshed after each June / December reconstitution (S3); the 9 Dec audit (CODE-17, accepted with the batch plan) asked that a new snapshot be reviewed before use. | A newer quality-list snapshot in the store is adopted automatically (integrity checks only). | No review gate. | wrong build | low | `engine/quality_lists.py:327-341` | S3 | AR-E14 |

## 4. Data store, backtest, paper ledger, paper clock, costs and tax

| ID | What was decided | What exists now | The gap | Type | Severity | Evidence | Register row | Audit ID |
|---|---|---|---|---|---|---|---|---|
| G041 | Paper clock marks compare the model with TRIs fairly (B4-4, D39 switch-on test 2); ledger rules as the backtest (S9). | Ledger and clock credit no dividends and no T-bill interest on idle cash; the TRIs include dividends. | D39 marks (from 14 Dec) will understate the model. | wrong build | high | `engine/decision/rules.py:68-77`; `engine/decision/paper_clock.py:99-112` | S9, B4-4, D39 | AR-D01 |
| G042 | One-time backfill of the 106 gated symbols / 7,913 sessions from NSE archive files on Sir's PC (PLAN-PC; D69 allows the PC). | Recorded as gated, not repaired; 102 of 500 live rows carry `SOURCE_SERIES_COLLISION` (sessions with no EQ row, left as gaps within the S4 limit), incl. NTPC, PFC, IRFC and 4 of the 20 BUY rows (PETRONET, MAHABANK, COFORGE, PERSISTENT). | Backfill not done (D45's "no PC backfill" was not Sir's own yes). | not built | medium | register AB6-2, 6C-S3; live `website/data/latest.json` | PLAN-PC, AB6-2, D69 | AR-D02 |
| G043 | Past-member walker fixed and re-run (6C-S4). | Rule built and tested; never re-run: 15 past members (incl. HDFC, PEL) still PARTIAL; report flags SURVIVORSHIP_PARTIAL. | Re-walk not dispatched. | unacted decision | medium | `engine/universe/past_members.py:191, 255-260`; no manifest entry with `walk_rev`; `PROJECT_MASTER.md:2091` | 6C-S4, PLAN-PC | AR-D03 |
| G044 | Demerger cost basis by a reviewed ratio, TATAMOTORS -> TMPV first (Dec16); renames joined (AB6-1). | No ratio row type; TMPV unresolved; SAMMAANCAP and TMPV renames not joined. | Ratio row type and first row missing. | partly built | medium | `engine/universe/ca_overrides.py:22, 35`; `engine/config/corporate_action_overrides.json` (1 row) | Dec16, AB6-1 | AR-D04 |
| G045 | Fixed verdict basis; every run reported (B8). | Backtest keeps its own copy of the ranking maths; its news variant uses a constant news score, so criterion C5 compares only two weightings. | Duplicate maths; C5 meaningless. | wrong build | medium | `engine/backtest.py:456-482` (news = 1.0 at :474) | B8 | AR-D05 |
| G046 | Backtest history is human-reviewed (D15). | Store labels its series "daily-use adjusted, not backtest-approved", yet the backtest reads it. | No review step; the backtest reads unreviewed series. | wrong build | medium | `engine/universe/store.py:33`; `engine/backtest.py:1991` | D15 | AR-D06 |
| G047 | Switch-on tests 2 and 3, sunset rule at 24 months, 12-month warning; model after-tax value incl. dividend slab tax (D39, B4-6, BA-1). | Test 1 evaluated; test 2 NOT_COMPUTED; test 3, sunset, warning and after-tax value not built. At the 30% slab the backtest lead falls from 0.52 to about 0.1 point. | Not built. | partly built | medium | `engine/decision/paper_clock.py:235-238`; `engine/backtest.py:1759`; `website/data/performance_evidence.json:90` | D39, B4-6, BA-1, P1 | AR-D07 |
| G048 | Lists published during market hours; the backtest also reports a T+1 VWAP variant (D76); fix BT-05 fill label (PLAN-4). | Published verdict fills at the next open, which Sir cannot get from a ~10:40 list; T+1 VWAP result exists but is not labelled "your execution" or shown. | Not shown. | partly built | medium | `engine/backtest.py:87`; `engine/config/backtest.json:42`; `engine/config/backtest_verdict.json` | PLAN-4, D76 | AR-D10 |
| G049 | Performance page shows one table, bootstrap range, audit line, switch-on test 1 (B2-10) with per-year rows (BT-03). | Error band shown; no per-year table; nothing tests the Performance-page table. | Per-year rows and the page test missing. | partly built | medium | `website/data/performance_evidence.json`; `website/assets/app.js:1225-1250` | B2-10 | AR-D12 |
| G050 | Index-fund tax-shadow benchmark from dated TER / exit load (D38-8, 6A-8, B4-10); Performance compares with a Nifty 50 index fund after costs and tax (D25). | Code built; inputs null and no fund chosen (AMC web pages read 11 Dec; factsheet PDFs never tried) -> NOT_COMPUTED. | Inputs not filled. | partly built | medium | `engine/config/costs_tax.json:293-313`; `PROJECT_MASTER.md:2075` | D38-8, 6A-8, B4-10, D25 | AR-D13 |
| G051 | Benchmarks: Nifty500 Multifactor MQVLv 50 and a long-history Momentum 30 / Quality 30 blend (PLAN-2). | Manifest has 4 files; no MQVL; blend on 5-year files only; optional Alpha Low-Vol 30 never fetched. | Not fetched (cut without Sir's own yes). | partly built | medium | `engine/config/benchmarks/manifest.json` | PLAN-2 | AR-D14 |
| G052 | 2027 NSE holiday list and Jan-Mar 2027 PPF rate from official sources by 31 Dec (PLAN-REN, AUD-B-11). | 2026 list only; PPF entry valid to 2026-12-31; live note HOLIDAY_LIST_MISSING_2027. | Renewals not done (due 31 Dec). | unacted decision | medium | `engine/config/nse_holidays.json`; `engine/decision/calendar.py:67-73`; `engine/config/costs_tax.json:316-322` | PLAN-REN, AUD-B-11 | AR-D15 |
| G053 | 3-5 pre-registered research variants on the paper clock (D67). | `research_variants` []; `paper_clock.json` note still says "at most 2". | Not registered; stale note. | not built | medium | `engine/config/paper_clock.json:12-13` | D67, B4-5 | AR-D22 |
| G054 | 6E research families (D44), R3, R4, R8 (6.12 circuit-hit list, PLAN-C2-1), the one-time IIMA download during the paid cycle (D45); walk-forward validation (requirement O034, deliverable D-03). | None run; IIMA window closes 6 Jan; walk-forward only in the legacy engine. | Not scheduled or run. | not built | medium | register D44, D45, R3, R4, R8; `engine/market_engine.py:442` | D44, D45, R3, R4, R8, PLAN-C2-1, RES-2, DL-01..22 | AR-D23 |
| G055 | FY tax with negative cash: sell the needed amount or charge the T-bill rate (BA-2). | Tax paid from cash even when cash goes negative (FY2023-24: Rs 20,390.90 from Rs 293.04); flag only. | Tax paid from negative cash; flag only, no rule applied. | wrong build | low | `engine/backtest.py:2062, 2087` | BA-2 | AR-D08 |
| G056 | Backtest read as in-sample (BA-3). | Report still names its last year "out_of_sample". | Wrong label. | audit issue | low | `engine/backtest.py:1278, 1396-1397, 1700` | BA-3 | AR-D09 |
| G057 | Fix BT-10 promised metrics (PLAN-4). | Docs promise Sortino, a rolling 3-year view and an index-fund comparison the report does not give. | Promise not kept. | not built | low | `RESEARCH_UPGRADE_SPEC.md:305`; grep `sortino` in `engine/backtest.py` = 0 | PLAN-4 | AR-D11 |
| G058 | Every number has a source and a date (P5); the PPF rate renewed from the official notification (AUD-B-11); 9 Dec audit DATA-16 asked for primary sources. | STT, GST sourced to zerodha.com; LTCG exemption to freefincal; 87A to taxguru; PPF to Business Standard (SECONDARY); stamp-duty S.O. number not read. | Secondary sources. | audit issue | low | `engine/config/costs_tax.json:24, 35, 139, 231, 264, 322` | P5, AUD-B-11 | AR-D16 |
| G059 | Pre-Oct-2024 NSE charge from the circular (AUD-A-12). | 1 Apr - 30 Sep 2024 uses the 2023 rate (APPROXIMATE); `costs_tax.trade_cost` does not read `verified_until`. | Value and flag gaps. | partly built | low | `engine/config/costs_tax.json:56`; `engine/costs_tax.py:164-172` vs `engine/backtest.py:1345-1352` | AUD-A-12 | AR-D17 |
| G060 | Every cost has a source and date (P5). | Investor Protection Fund contribution (Rs 10 per crore from 1 Jan 2021) not in pre-Oct-2024 entries. | Not modelled; no recorded reason. | not built | low | `RESEARCH_UPGRADE_SPEC.md:850-852` | P5 | AR-D18 |
| G061 | Weekly T-bill history, missing results not estimated (6C-M6). | 21 Oct and 11 Nov 2026 results not entered. | Two entries missing. | audit issue | low | `engine/config/tbill_91d_history.json:11-14` | 6C-M6 | AR-D19 |
| G062 | Tax helpers flag out-of-date constants (AUD-B-09); Audit B's reading: every caller carries the flag. | Backtest, algo backtest and index-fund shadow drop them (no effect until 31 Mar 2027). | Flags dropped. | wrong build | low | `engine/backtest.py:725, 1016-1019, 1587-1592`; `engine/algo/algo_backtest.py:142-144` | AUD-B-09 | AR-D20 |
| G063 | Exits at an out-of-date cost marked OUT_OF_DATE (AUD-B-08). | Marker written; nothing reads it. | Not counted anywhere. | audit issue | low | `engine/decision/rules.py:141-149`; `engine/decision/ledger.py:19` | AUD-B-08 | AR-D21 |
| G064 | Dividend check as planned: 3 stocks x 2 years equality (plan C2, HO C46); Claude built a plausibility band instead (6C-M4). | Built as a plausibility band (changed without Sir's yes). | Changed without Sir's yes; Sir's view is due in step 12. | wrong build | low | `engine/backtest.py:161-192` | 6C-M4 | AR-D24 |
| G065 | Backtest choices B3 (semi-annual days), B5 (ranks 201-500 slippage), B7 (TAX_EXCEEDED_CASH) each tested. | Code works; no test pins any of the three. | Three tests missing. | partly built | low | `engine/backtest.py:779-784`, `:677-679`, `:2062, 2087` | B3, B5, B7 | AR-D25 |

## 5. Algo engine

| ID | What was decided | What exists now | The gap | Type | Severity | Evidence | Register row | Audit ID |
|---|---|---|---|---|---|---|---|---|
| G066 | Weekly job re-runs the algo statistics; stale stats -> Information only (B2-12, W5-1). | Job never ran; `algo_stats.json` from 8 Dec (before the STT, gap-rule and dividend fixes); every strategy STATS_STALE from data date 19 Dec. | Job never run. | unacted decision | medium | `gh api .../workflows/algo_stats.yml/runs` total_count 0; `engine/config/algo_stats.json`; `engine/algo/live.py:32, 48` | B2-12, W5-1 | AR-A01 |
| G067 | Evidence bar (R1) applied to every strategy; every strategy's measured strength shown (Dec24). | Model-level evidence only; `algo_stats.json` has win rate, PF, CAGR. | Per-strategy evidence not computed or shown (cut without Sir's own yes). | not built | medium | `engine/config/algo_stats.json`; `engine/research/backtest_evidence.py:214` | R1, Dec24 | AR-A02 |
| G068 | Per-strategy algo paper trading / sub-ledgers (PLAN-5; O035, W11). | Model ledger only. | Not built (cut by D43 without Sir's own yes). | not built | medium | grep in `engine/` (no sub-ledger code) | PLAN-5 | AR-A04 |
| G069 | Demote about 12 strategies, drop gap-up continuation and squeeze after each one's numbers are shown (R2). | Waits for G067. | Not done. | not built | low | register R2 NOT DONE | R2 | AR-A03 |

## 6. Website, planner, mutual funds

| ID | What was decided | What exists now | The gap | Type | Severity | Evidence | Register row | Audit ID |
|---|---|---|---|---|---|---|---|---|
| G070 | Planner: recommended DIY stock amount 0%; satellite shown as "passive factor index fund until the switch-on rule is met" (D39); Momentum 30 + Quality 30 index-fund core (D66, P1). | Planner says "start with 25% in the stock model", no switch-on check; MF list has only UTI Nifty 50. | Live planner contradicts D39 / D66. | wrong build | high | `website/assets/wealth_core.js:275-276, 339, 352-355`; `website/assets/app.js:958`; `engine/config/mf_watchlist.csv` | D39, D66, P1 | AR-W01 |
| G071 | Cover mutual funds, FD, PPF, NPS (G1); MF review and NAV list, factor funds first (PLAN-MF; O024, O025, V037). | One NAV published; MF review not planned. | Thin MF coverage. | partly built | medium | `engine/config/mf_watchlist.csv`; `origin/daily-log:daily_log.txt` ("MF NAVs 1") | PLAN-MF, G1, D66 | AR-W02 |
| G072 | Trim total = stocks + equity funds (Dec2); weight and trim per holding (AB2-5). | Weight and trim per holdings ROW: two lots of one stock are not added. | A stock above 10% in total can show no TRIM. | wrong build | medium | `website/assets/wealth_core.js:726-730`; `PROJECT_MASTER.md:1623-1625` | Dec2, AB2-5, D22d | AR-W03 |
| G073 | Trailing stop on holdings uses each stock's all-store highest close (AB2-7, D22b). | About 260 sessions published; amber "partly checked" chip. | Older peaks missed. | partly built | medium | `engine/config/model.json:37`; `website/assets/wealth_core.js:573-583`; `website/assets/app.js:864-865` | AB2-7, D22b | AR-W04 |
| G074 | Positions checked against fresh prices (V057). | Live guard quotes BUY rows only; SELL / TRIM tickets print no limit. | Holdings never get a live price. | partly built | medium | `engine/decision/todays_list.py:768`; `PROJECT_MASTER.md:2040` | PLAN-V057 | AR-W05 |
| G075 | An "i" help popup on EVERY option with definition, formula, example (D29). | 7 Planner tool inputs and the 2 inputs of every XIRR row have none; 336 of 394 glossary terms have no formula. | Help incomplete (narrowed to 5 pages without Sir's own yes). | partly built | medium | `website/index.html:215-220, 240`; `website/assets/tools.js:37`; `website/data/glossary.json` (58 of 394 with formula) | D29 | AR-W06 |
| G076 | axe accessibility check in CI and an A6 UX / accessibility audit (PLAN-3). | None; PM 8 lists axe with a "0 serious accessibility issues" pass criterion, but no axe run exists. | Not built (cut without Sir's own yes). | not built | medium | `.github/workflows/ci.yml`; `website/tests/playwright_check.py`; `PROJECT_MASTER.md:1314` | PLAN-3 | AR-W07 |
| G077 | Batch T tax features: idle-cash vs debt vs FD post-tax, per-demat FIFO, Feb-Mar harvest preview, each rule checked in the Act first (PLAN-T; requirement O027). | None of the three (the triage gives a per-holding tax-harvest value, `website/assets/wealth_core.js:437-448`, not a Feb-Mar preview). | Not built. | not built | medium | register PLAN-T NOT DONE | PLAN-T | AR-W08 |
| G078 | Vercel with SSO; production address and `/data/latest.json` protected (D4, AD3, PLAN-C3-2). | **CLOSED in step 7 (PART A, 12 Dec 2026):** Vercel API `get_project` shows Vercel Authentication on with deployment type "all" (all deployments incl. the production domains; password protection off); one project only. A signed-out browser check by Sir stays an optional extra proof. | None. Kept so the gap IDs stay stable; not counted. | closed | - | Vercel API 12 Dec 2026 (project `indian-market-intelligence-private`, `ssoProtection.deploymentType` = all); register D4, AD3, PLAN-C3-2 DONE | D4, AD3, PLAN-C3-2 | AR-W12 (closed) |
| G079 | Batch 7 "honest numbers on the site" items of the round-4 step plan not covered by another row: per-regime tables (7.1), worst rolling 5-year gap (7.5), the 6.10 variant table on the site (7.6), scorecard TRI-relative returns at 3, 6 and 12 months with a minimum sample (7.7), "risk control, not an edge" labels on the stop-loss and regime filter with the 6.10 numbers (7.10). Also the 6.11 factor TRIs (Low Volatility 50 / 30, Multicap Momentum Quality 50, Nifty500 Momentum 50; kept as 6D.5 in plan v3) beside the model. From the round-4 batch 6-9 step plan (PM 14.12, 10 Dec morning). **New register row PLAN-7.** | None of these on the site or in the reports (scorecard has the 30-session resolution only; glossary calls the regime filter a risk control in words only); benchmark manifest has 4 files, none of the 6.11 TRIs. | Not built ("batch 7 heavy UI" cut by plan v2 / D43 without Sir's own yes). | not built | medium | `PROJECT_MASTER.md:2633`, `:2641-2656`, `:2608`, `:1203`, `:1251`; `engine/config/benchmarks/manifest.json`; grep `regime_table\|per_regime\|worst_rolling` in `engine/research`, `engine/backtest.py`, `website/assets` = 0 hits; `engine/decision/scorecard.py:3-6` | PLAN-7 | none (found in step 6) |
| G080 | Groww statement -> holdings.csv mapping (O001, D6). | Loader built; never tested on a real export. | Mapping unproven. | partly built | low | register PLAN-O001 PARTIAL | PLAN-O001, D6 | AR-W09 |
| G081 | 5-minute morning guide (D-17) and dated latest.json history (D-08) among the 22 deliverables (DL-01..22). | Neither exists. | Not built. | not built | low | `git ls-files` (no guide, no history path) | DL-01..22 | AR-W10 |
| G082 | latest.json kept small, revalidated, with no runner path (PLAN-6, WEB-20). | 2.1 MB, `no-store` on every visit, publishes the runner's absolute folder path. | Hygiene items open. | not built | low | `website/data/latest.json` (2,121,104 bytes); `website/assets/app.js:1573-1574`; `website/vercel.json`; `engine/quality_lists.py:487` | PLAN-6 | AR-W11 |
| G083 | Delete the 29 old Vercel previews and the placeholder (Dec5; D71 old deployments removed). | **CLOSED in step 7 (PART A, 12 Dec 2026):** Vercel API lists one project with 28 deployments, the oldest from the #57 merge of 11 Dec (23:18 IST); the 29 old previews and the placeholder project are gone (who removed them is not recorded). | None. Kept so the gap IDs stay stable; not counted. | closed | - | Vercel API `list_projects` / `list_deployments` 12 Dec 2026; register Dec5, D71 DONE | Dec5, D71 | AR-W13 (closed) |

## 7. Operations, workflows, schedules, security

| ID | What was decided | What exists now | The gap | Type | Severity | Evidence | Register row | Audit ID |
|---|---|---|---|---|---|---|---|---|
| G084 | One list every weekday by ~10:40 with news (G1); engine operational in December incl. the Z.1 real-weekday rehearsal (D68, PLAN-Z1, D46). | 0 of 3 weekdays (9, 10, 11 Dec) ran the full automatic chain (10 Dec reader NO_PAPERS, news MISSING; 11 Dec no reader run and no morning list); Saturday 12 Dec's list also went out with news MISSING; Z.1 never run. | Daily chain not proven; rehearsal not done. | unacted decision | high | DevRep 4.3, obs 31; `origin/daily-log:health/2026-12-11.json`; register PLAN-Z1 | G1, D68, PLAN-Z1, D46 | AR-O01 |
| G085 | Outside timer = Sir's Google Apps Script with all weekday triggers (D41, O-1, Dec7, R12); 5 triggers incl. the health check after Sir re-pastes the script (AUD-B-03). | Only one timer run (Saturday weekly, run 48926632365); no weekday run titled "timer"; re-paste and `install()` not verified; GitHub crons ran 10-17 hours late. | Timer half proven. | unacted decision | high | `gh api .../daily_run.yml/runs`; `.github/workflows/market_data.yml:82-83`; `daily_run.yml:60-61`; DevRep obs 32, 33 | D41, O-1, Dec7, R12, AUD-B-03 | AR-O02 |
| G086 | Weekly benchmarks refresh (B4-9); Performance block reads current TRIs (B2-10). | Never ran; TRI files end 2026-12-08; texts say "no refresh job yet". | Job never run; paper clock index lines will go MISSING. | unacted decision | medium | `gh api .../benchmarks_weekly.yml/runs` total_count 0; `engine/config/benchmarks/manifest.json`; `engine/decision/latest21.py:36, 136, 160, 172`; `engine/universe/backfill.py:58-65` | B4-9, B2-10 | AR-O04 |
| G087 | Without a VERIFIED holiday list the NSE MCP decides sessions, and a missing run still goes red where it should (AUD-B-05). | When the holiday file is not VERIFIED or unreadable, `list_years` is an empty set (not None): every missing run becomes an UNCONFIRMED_SESSION note, never red. | Health check fails open. | audit issue | medium | `engine/ops/health_report.py:391`, `:400`, `:213`; docstring `:168` | AUD-B-05 | AR-O05 |
| G088 | Same rule (AUD-B-05). | In a year the holiday list does not cover (all 2027 until G052), a missing reader or morning run is only a note every weekday. | Nothing turns it red once the store shows the day was a session. | wrong build | medium | `engine/ops/health_report.py:213-215, 242-245, 263-265`; `engine/ops/schedule_guard.py:360-404` | AUD-B-05 | AR-O06 |
| G089 | Daily monitoring: review the health record, record investigate -> fix -> verify on `daily-log` (PLAN-MON, D46 workstream B); no new scheduled task (D53). | No review record; 11 Dec failures have no investigate / fix entry. | Not built. | not built | medium | `origin/daily-log` (only `daily_log.txt`, `health/`, `logs/`, `website/vercel.json`); `origin/daily-log:health/2026-12-11.json` | PLAN-MON, D46 | AR-O09 |
| G090 | Audits A2-A5 end to end by an independent agent (DL-01..22 D-19; PLAN-Z1; D46), plus A8 (first 10 live days) and A9 (W11), listed as not done in DL-01..22. | Audit B checked code only. | Not run. | unacted decision | medium | register DL-01..22, PLAN-Z1 | DL-01..22, PLAN-Z1, D46 | AR-O10 |
| G091 | Live-price guard in market hours (B3-3); failed-run banner and automatic retry (Dec18, O-5). | Neither has run live (`run_status.json` NONE). | Not proven live. | unacted decision | medium | DevRep 3A.15 item 13, obs 35; `website/data/run_status.json` | B3-3, Dec18, O-5 | AR-O11 |
| G092 | GitHub $0 spending limit set (Sir's task, PLAN-C3-1); Rs 0 core (D37). | Not confirmed; billable minutes unknown (API shows 0). | Unconfirmed. | unacted decision | medium | DevRep obs 36; register PLAN-C3-1 INVESTIGATE | PLAN-C3-1, D37 | AR-O12 |
| G093 | The 6 project skills updated in step 13 and delivered as skill cards (D63). | At least two skill descriptions describe the old timeline (india-quant-engine: 07:00 reader; india-745-morning-digest: 10:30 digest publishing filings, retired by `engine/redflags/filings.py:3`); DevRep obs 27 names four; skill bodies are outside the repo. | Not done (planned for step 13). | not built | medium | DevRep obs 27 | D63 | AR-O13 |
| G094 | No Drive service account (AD15); no key file (PR4); old key risk accepted (D75). | **CLOSED before this list merged** (#74, 12 Dec 2026): key already deleted ("No keys"); the unused service account `newspaper-reader` deleted with Sir's yes; AD15 DONE; audit AR-O03 moved to the closed section. | None. The row is kept only so that the gap IDs stay stable; it is not counted. | closed | - | `plan/Audit_report.md` section 9 (AR-O03); register AD15 DONE | AD15, PR4, D75 | AR-O03 (closed) |
| G095 | Morning list published only for its morning (AUD-B-04). | A morning list publishes at any hour: a re-run after the evening list replaces it. | Wrong-time publish possible. | wrong build | low | `engine/ops/schedule_guard.py:339-340` | AUD-B-04 | AR-O07 |
| G096 | Sessions decided correctly without a holiday list (AUD-B-05). | A slow NSE MCP at 22:05 on a real session is read as a holiday. | False holiday possible. | wrong build | low | `engine/ops/schedule_guard.py:356, 376-377, 400-402` | AUD-B-05 | AR-O08 |
| G097 | Workflow actions pinned by full commit SHA (PLAN-6, OPS-20). | Pinned by tag (`@v7`, `@v4`). | Not pinned. | not built | low | `.github/workflows/ci.yml:28-29, 91, 115`; `.github/workflows/benchmarks_weekly.yml:70, 109` | PLAN-6 | AR-O14 |
| G098 | Remove unneeded files (D57). | Live paths still import legacy modules (`build_latest.py`, `market_engine.ema`). | Legacy code in the live path. | audit issue | low | `engine/run_daily.py:59-62`; `engine/scoring.py:63`; `engine/ops/health_report.py:386`; `engine/ops/schedule_guard.py:104, 392` | D57 | AR-O15 |
| G099 | Accurate texts after AUD-B-07 / AUD-B-04. | Three stale workflow comments. | Wording. | audit issue | low | `.github/workflows/daily_run.yml:21-23, 61, 302` | AUD-B-07 | AR-O16 |
| G100 | Frozen-fixture tests as described (AUD-B-01). | Helper claims a non-existent "never overlap" rule; "unedited" test checks 4 fields, not a hash; no plausibility range on live costs. | Test gaps. | partly built | low | `engine/tests/frozen_config.py:8`; `engine/tests/test_audit_b_f1_config_rules.py:38-72, 133-141` | AUD-B-01 | AR-O17 |
| G101 | Honest test counts (P7). | CI says 2144 passed, 3 skipped; 2160 collected locally; not reconciled. | Unreconciled. | audit issue | low | DevRep obs 41 | P7 | AR-O18 |
| G102 | Every change through a PR (AD16). | Some work went straight to `main` (e.g. `9b7cdb6`); branch protection unavailable on this plan (HTTP 403). | Rule not enforceable by GitHub; kept by discipline only. | audit issue | low | commit `9b7cdb6`; `gh api .../branches/main/protection` -> 403 | AD16 | AR-O19 |
| G103 | 19 VERIFY lender rows listed for Sir to confirm in the RBI NBFC XLSX (PLAN-C3-11; D16, D34 notes). | Not given to Sir; not confirmed. | Not done. | unacted decision | low | register PLAN-C3-11; `PROJECT_MASTER.md` 10.6 | PLAN-C3-11 | AR-O20 |
| G104 | A requirement is cut only with Sir's own yes (B4-2, HO A8): V022 hourly refresh, V028 / V029 studies to be built or cut by Sir (REQ-2); V019 / V071 closed only with Sir's yes (REQ-3). | All five marked Cut by Claude in the CSV. | Restored in scope; not built; Sir's yes missing for V019 / V071. | my choice needed | low | `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv` rows V022, V028, V029, V019, V071 | REQ-2, REQ-3, B4-2, D10 | AR-O21 |

## 8. Documents and records

| ID | What was decided | What exists now | The gap | Type | Severity | Evidence | Register row | Audit ID |
|---|---|---|---|---|---|---|---|---|
| G105 | Batch R report to Sir by 24 Dec with the R.1b / R.4 options (R.5). | Spec 14.1 written; decisions open. | Report not finished. | partly built | medium | `RESEARCH_UPGRADE_SPEC.md:671` | R.5 | AR-G05 |
| G106 | Every audit finding recorded (D47 every decision; P7). | AUD-A-11 recorded nowhere (grep = 0 hits). | Possibly an unfixed finding. | audit issue | low | `grep -rn AUD-A-11` on main = 0; `PROJECT_MASTER.md:2028-2055` | none | AR-G01 |
| G107 | Honest status (P7). | "first real run 9 Dec" wrong; PM 1 cites `caf51a4` and branch `samples`; PM 13 says the key is "still in git history"; D36-D45 dated "10 Dec evening"; PM 1 still asks Sir to upload papers in parts under 10 MB (against Dec8: Sir never splits papers); PM 9 still calls the W8 order tickets "Planned" (built in PR #50). | Wrong texts in the old record. | audit issue | low | `PROJECT_MASTER.md:35-38, 47-48, 51, 1000, 2254`; DevRep obs 37, 40, 41, 42 | P7 | AR-G03 |
| G108 | Old records trimmed once their content moves into `plan/` (D49). | Tests and a workflow read PROJECT_MASTER section 5 (Apps Script text, runbook). | No `plan/` home named yet for them. | audit issue | low | `engine/tests/test_audit_b_f2_ops.py:312-325`; `engine/tests/test_batch_o_timer.py:19, 194`; `.github/workflows/daily_run.yml:14` | D49 | AR-G04 |
| G109 | Blocked requirement rows re-classed with true evidence (REQ-4). | O006 / O014 still say "NSE blocks" (false); O012 now = D51; O010 / O011 / V031 / V032 / V034 / V062 wait on R.4; O007 / O008 blocked by D3. | CSV not re-classed (the audit planned it for step 6; Sir's step 6 rule "no fixes" moves it to the step 13 doc fixes). | audit issue | low | register REQ-4; `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv:7, 15` | REQ-4 | AR-G06 |

## 9. Gaps from register rows that no audit issue names

| ID | What was decided | What exists now | The gap | Type | Severity | Evidence | Register row | Audit ID |
|---|---|---|---|---|---|---|---|---|
| G110 | Fix every gap, bug and suggestion; every cut made without Sir's own yes is restored (D50, HO A8). | This list. | Closes only when every row of this list is closed or decided by Sir in step 12. | unacted decision | high | HO A8; this file | D50 | all |
| G111 | ChatGPT-era requirements V012-V019, V079-V083 marked "superseded", wording kept (D10). | Wording kept; the word "superseded" not used; V019 marked Cut by Claude; V079-V083 Keep. | Marking not done. | partly built | low | `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv` Triage_B4 rows V012-V019, V079-V083 | D10 | none |
| G112 | Running the daily job on Sir's PC is tried only after the cloud system is complete (D70, W13). | Not started, by Sir's own timing. | Waits for the cloud system (future plan, steps 9-10). | unacted decision | low | `PROJECT_MASTER.md` 7.2.2 "Cut or parked" (W13 later) | D70 | none |
| G113 | Printed page numbers from the papers' own headers (research adopted 9 Dec) - replaced by Claude with Drive page markers = PDF page numbers (AB4-3). | PDF page numbers ("p.N") only. | Replacement not approved by Sir. | my choice needed | low | register AB4-3, RES-1 | RES-1, AB4-3 | none |
| G114 | Extra NSE MCP tools (market mood, index P/E, stock vs index, delivery quantity) rejected by Claude, except a session check (RES-3). | Session check built (O-6, AUD-B-05); the rest not used. | Rejection not approved by Sir. | my choice needed | low | PM 7.2.1 C2; PM 7.2.2 "Cut or parked" | RES-3 | none |
| G115 | Requirements that are standing rules (process, honesty, privacy, NSE only, no orders) are kept in force. | The rules are in force (CLAUDE.md, Project instructions, memory, code checks), but the CSV still marks 25 of them "Keep" (open; O051, V087, V089 also carry the real gaps named beside them in section 12) and O051 still says "Audit B still to come" (Audit B ran 12 Dec). | Status record does not show they are met; one stale text. | audit issue | low | `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv` Triage_B4 (rows in section 12 marked G115) | none | none (found in step 6) |

## 10. Every item cut without Sir's own yes (all back in scope, D50 / HO A8)

| Item cut | Cut where, by whom | Register row | Gap rows |
|---|---|---|---|
| PDF splitter (old step 6.14) | D43 bundle, Claude | Dec8 | G004 |
| Per-strategy sub-ledgers for the 17 algos (old 9.3) | D43 bundle, Claude | PLAN-5 | G068 |
| Batch 7 statistics "only as JSON with one simple table"; old 7.4 per-strategy verdict UI | D43 bundle, Claude | Dec24, R1 | G067 |
| The rest of the batch 7 heavy UI (per-regime tables, worst rolling 5-year gap, variant table, 3/6/12-month scorecard returns, risk-control labels) | D43 bundle, Claude | PLAN-7 (new) | G079 |
| Theme expansion (old step 7.11) | D43 bundle, Claude | Dec23 | G017 |
| "i" help narrowed to 5 pages | D43 bundle, Claude | D29 | G075 |
| Research variants "at most 2" (Sir agreed 3-5) | D43 / B4-5, Claude | D67 | G053 |
| One-time NSE-archive backfill from Sir's PC | D45 bundle, Claude | PLAN-PC | G042 |
| Old 7.7 scorecard rework: day's average price (decision 10) and the 20-call hit-rate gate (R9), parked "only if time remains" | PM 7.2.2, Claude | Dec10, R9 | G030, G031 |
| MQVLv 50 benchmark and long-history blend | PM 7.2.2, Claude | PLAN-2 | G051 |
| axe check in CI and the A6 UX / accessibility audit | PM 7.2.2, Claude | PLAN-3 | G076 |
| Batch 7 findings BT-05, BT-10, CODE-12, CODE-16, OPS-18 | orphaned with batch 7, Claude | PLAN-4 | G048, G057, G036, G039, G030 |
| R2 demotion and decision 11 overlap choice (both waited on batch 7) | orphaned with batch 7, Claude | R2, Dec11 | G069, G036 |
| D22e profit alert: "nothing is emitted" | S12, Claude (quiet cut) | D22e | G035 |
| V022 hourly refresh; V028 / V029 studies of other sites and calculators | B4-2, Claude | REQ-2 | G104 |
| V019 and V071 called moot | B4-2, Claude | REQ-3 | G104, G111 |
| 3 stocks x 2 years dividend equality check became a plausibility band | 6C-M4, Claude | 6C-M4 | G064 |
| Printed page numbers from the papers' headers replaced by PDF page numbers | AB4-3, Claude | RES-1 | G113 |
| Walk-forward optimisation / validation, volatility-scaled and residual momentum, Frog-in-the-Pan, segment quotas, new backtest libraries, more strategies, chart libraries | PM 7.1 "Rejected", D44, PM 7.2.2, Claude | RES-2, D44 | G054 |
| Extra NSE MCP tools (market mood, index P/E, stock vs index, delivery quantity) | PM 7.2.1 C2, Claude | RES-3 | G114 |
| Website full articles: requirement O012 "Blocked", R.4 recommended "nothing" | B4-1 triage / spec 14.1, Claude | D51, REQ-4 | G015, G109 |

## 11. Every open register row and its gaps (coverage check)

Every register row with status PARTIAL, NOT DONE or INVESTIGATE (105 rows on `848b344`, plus Dec2 set DONE -> PARTIAL and the new row PLAN-7 in step 6 = 107; minus D4, AD3, PLAN-C3-2, Dec5, D71 set DONE in step 7 PART A = 102) and the gap rows that carry it.

| Register row | Status | Gap rows |
|---|---|---|
| D50 | NOT DONE | G110 |
| D51 | NOT DONE | G015 |
| D52 | NOT DONE | G021, G025, G026 |
| D53 | PARTIAL | G021, G026 |
| D55 | PARTIAL | G005 |
| D57 | PARTIAL | G024, G098 |
| D62 | NOT DONE | G029 |
| D63 | NOT DONE | G093 |
| D64 | NOT DONE | G002, G003, G006, G007, G008, G010, G018 |
| D79 | NOT DONE | G001, G002 |
| D65 | PARTIAL | G016, G017 |
| D66 | NOT DONE | G070, G071 |
| D67 | NOT DONE | G053 |
| D68 | PARTIAL | G084 |
| D70 | NOT DONE | G112 |
| D72 | PARTIAL | G005 |
| AD7 | PARTIAL | G003, G004, G005 |
| AD14 | PARTIAL | G005 |
| D8 | PARTIAL | G003, G004 |
| D10 | PARTIAL | G104, G111 |
| D17 | PARTIAL | G003, G005, G009, G010 |
| D22e | PARTIAL | G035 |
| D25 | PARTIAL | G050 |
| D29 | PARTIAL | G075 |
| D30 | PARTIAL | G006, G013 |
| D31 | PARTIAL | G002, G011 |
| D37 | PARTIAL | G013, G014, G092 |
| D38-8 | PARTIAL | G050 |
| D39 | NOT DONE | G041, G047, G070 |
| D41 | PARTIAL | G085 |
| D44 | NOT DONE | G054 |
| D45 | PARTIAL | G054 |
| D46 | PARTIAL | G084, G089, G090 |
| Dec2 | PARTIAL | G072 |
| Dec6 | PARTIAL | G026 |
| Dec7 | PARTIAL | G085 |
| Dec8 | NOT DONE | G004 |
| Dec10 | NOT DONE | G030 |
| Dec11 | NOT DONE | G036 |
| Dec16 | PARTIAL | G001, G044 |
| Dec23 | PARTIAL | G017 |
| Dec24 | NOT DONE | G067 |
| R1 | PARTIAL | G067 |
| R2 | NOT DONE | G069 |
| R3 | NOT DONE | G039, G054 |
| R4 | NOT DONE | G054 |
| R8 | NOT DONE | G054 |
| R9 | NOT DONE | G031 |
| R12 | PARTIAL | G085 |
| R.1b | INVESTIGATE | G012, G013, G027 |
| R.3 | PARTIAL | G020 |
| R.4 | INVESTIGATE | G014 |
| R.5 | PARTIAL | G105 |
| G1 | PARTIAL | G028, G071, G084 |
| P1 | PARTIAL | G047, G070 |
| P7 | PARTIAL | G027, G101, G107 |
| S10 | PARTIAL | G029 |
| B3 | PARTIAL | G065 |
| B5 | PARTIAL | G065 |
| B7 | PARTIAL | G065 |
| AB2-7 | PARTIAL | G073 |
| AB5-1 | PARTIAL | G028, G029 |
| 6A-8 | PARTIAL | G050 |
| O-1 | PARTIAL | G085 |
| 6C-S4 | PARTIAL | G043 |
| B2-10 | PARTIAL | G049, G086 |
| B2-12 | PARTIAL | G066 |
| B4-2 | PARTIAL | G104 |
| B4-5 | PARTIAL | G053 |
| B4-6 | PARTIAL | G047 |
| B4-9 | PARTIAL | G086 |
| B4-10 | PARTIAL | G050 |
| BA-1 | NOT DONE | G047 |
| BA-2 | NOT DONE | G055 |
| AUD-B-03 | PARTIAL | G085 |
| AUD-B-11 | NOT DONE | G052, G058 |
| PLAN-2 | NOT DONE | G051 |
| PLAN-3 | NOT DONE | G076 |
| PLAN-4 | NOT DONE | G030, G036, G039, G048, G057 |
| PLAN-5 | NOT DONE | G068 |
| PLAN-6 | PARTIAL | G082, G097 |
| PLAN-7 | NOT DONE | G079 |
| PLAN-PC | NOT DONE | G042, G043 |
| PLAN-C2-1 | NOT DONE | G054 |
| PLAN-C2-2 | NOT DONE | G022 |
| PLAN-C3-1 | INVESTIGATE | G092 |
| PLAN-C3-11 | NOT DONE | G103 |
| PLAN-T | NOT DONE | G077 |
| PLAN-Z1 | NOT DONE | G011, G084, G090 |
| PLAN-MON | NOT DONE | G008, G089 |
| PLAN-REN | NOT DONE | G052 |
| PLAN-MF | NOT DONE | G071 |
| PLAN-V057 | PARTIAL | G074 |
| PLAN-O001 | PARTIAL | G080 |
| PLAN-O014 | NOT DONE | G019 |
| DL-01..22 | PARTIAL | G054, G081, G090 |
| REQ-2 | NOT DONE | G104 |
| REQ-3 | INVESTIGATE | G104 |
| REQ-4 | INVESTIGATE | G109 |
| RES-1 | INVESTIGATE | G113 |
| RES-2 | INVESTIGATE | G054 |
| RES-3 | INVESTIGATE | G114 |

## 12. Every requirement not Done and its gaps

From `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv` (Triage_B4 Keep, Blocked, or Cut by Claude). The 8 rows cut with Sir's own yes (REQ-1) are left out (D78).

| Requirement | Triage now | Requirement (short) | Gap rows |
|---|---|---|---|
| O001 | Keep | Complete portfolio database | G080 |
| O006 | Blocked | Official financial data integration | G013, G109 |
| O007 | Blocked | Company fundamental analysis | G109 |
| O008 | Blocked | Bank-specific analysis | G109 |
| O010 | Blocked | Online stock analyst research | G014, G109 |
| O011 | Blocked | Analyst recommendation comparison | G014, G109 |
| O012 | Blocked | Daily financial newspaper analysis | G015, G014, G109 |
| O014 | Blocked | Financial news verification | G019, G013, G109 |
| O015 | Keep | News impact assessment | G014 |
| O024 | Keep | Mutual fund analysis | G071 |
| O025 | Keep | Mutual fund rebalancing | G071 |
| O027 | Keep | Short-term cash management | G077 |
| O034 | Keep | Walk-forward validation | G054 |
| O035 | Keep | Algo paper trading | G068 |
| O038 | Keep | Real trading controls | G115 |
| O048 | Keep | Local/cloud automation | G085 |
| O049 | Keep | Use relevant connected plugins | G115 |
| O050 | Keep | Security, privacy and permissions | G078, G082 |
| O051 | Keep | Comprehensive testing and auditing | G090, G011, G100, G115 |
| O055 | Keep | Make the final system dependable and auditable | G067, G084 |
| V009 | Keep | Maintain polished, easy-to-use UX/UI and keep all financial functions ... | G079, G076 |
| V011 | Keep | Allow me to introduce further ideas and features later without discarding ... | G115 |
| V019 | Cut (by Claude) | Deliver as much functional and verifiable progress as possible before 27 ... | G104, G111 |
| V022 | Cut (by Claude) | Fetch fresh market information again approximately every hour during the day. | G104 |
| V027 | Keep | Keep India as the market/security universe, even when borrowing capabilities ... | G115 |
| V028 | Cut (by Claude) | Study functional ideas from US, UK, Europe, Australia, New Zealand and other ... | G104 |
| V029 | Cut (by Claude) | Study and compare other online/downloadable/spreadsheet financial ... | G104 |
| V030 | Keep | Use Groww as my actual Demat/broker account; evaluate other broker apps as ... | G115 |
| V031 | Blocked | Collect and study important news on individual stocks daily from many ... | G014, G109 |
| V032 | Blocked | Read and analyse expert conclusions and price/trend expectations, rather ... | G014, G109 |
| V034 | Blocked | Compare and synthesise the views of different human analysts and publications. | G014, G109 |
| V035 | Keep | Treat qualified human expert work seriously; I said I prefer their advice to ... | G016 |
| V037 | Keep | Provide similarly concrete mutual fund buy/invest, hold, reduce or exit ... | G071 |
| V042 | Keep | Use the disciplined, value-aware research approach associated with Warren ... | G115 |
| V043 | Keep | Understand that I intend to use real money based on your analysis; be ... | G115, G047 |
| V044 | Keep | Challenge my assumptions or bad ideas rather than agree blindly; explain why ... | G115 |
| V045 | Keep | I specifically asked you not to question the experts; this preference must ... | G115 |
| V046 | Keep | An earlier daily target of 0.021% was discussed, but I subsequently replaced ... | G115 |
| V050 | Keep | Provide a suggested SELL / sell-review prompt when the objective has been ... | G035 |
| V051 | Keep | The target is a decision threshold, not a requirement that every stock must ... | G115 |
| V052 | Keep | Consider practical platform alert delivery; explain candidly when unattended ... | G115 |
| V057 | Keep | Analyse positions and target conditions as fresh prices become available so ... | G074, G104 |
| V058 | Keep | Give me clear signal/risk/price/quantity proposals; actual orders must still ... | G074 |
| V059 | Keep | Use realistic algorithms and tests, not a claim that AI or a 0.033% target ... | G067 |
| V062 | Blocked | Read/process newspaper PDFs fully, extracting company, finance and ... | G014, G109 |
| V065 | Keep | Never delete the originals from Telegram itself. | G115 |
| V068 | Keep | You referred to approximately 20 GB of cloud storage; this is your assumed ... | G115 |
| V071 | Cut (by Claude) | Research ChatGPT/OpenAI capabilities and documentation to choose the most ... | G104 |
| V073 | Keep | I may connect my Google account/Gmail/Drive/other Google apps, Telegram and ... | G115 |
| V075 | Keep | Delegate suitable activities to multiple small bots/workers that can work in ... | G115 |
| V076 | Keep | I did not specify a fixed number of bots; the number and allocation should ... | G115 |
| V077 | Keep | Use relevant already-installed plugins, each for what it does best; do not ... | G115 |
| V078 | Keep | If a genuinely helpful missing plugin, website account, connection or ... | G115 |
| V079 | Keep | Minimise use of Work mode because I do not want the project blocked by ... | G111 |
| V080 | Keep | Keep ordinary-chat and connected-tool execution productive where possible ... | G111 |
| V081 | Keep | Speak English, not Hindi, and do not imitate an Indian accent. | G111 |
| V082 | Keep | Use a British accent in voice responses as specifically requested. | G111 |
| V083 | Keep | Do not interrupt when I am speaking; wait until I finish before responding. | G111 |
| V085 | Keep | Do not make me repeatedly correct the same mistakes or repeat previous ... | G115 |
| V086 | Keep | Do not claim that an unpublished/broken Replit editor link is a functioning ... | G115 |
| V087 | Keep | Be straightforward about what is possible, what requires permission and what ... | G107, G115 |
| V088 | Keep | Make proactive technical and financial suggestions rather than requiring me ... | G115 |
| V089 | Keep | Work through the list methodically; no endless replacement plans or ... | G107, G115 |

## 13. Decisions only Sir can make (options as known today; researched in step 7, put to Sir in the step 7/8 plans)

| # | Decision | Options known today | Gap rows | Register row |
|---|---|---|---|---|
| 1 | Free NSE-filings route after 6 Jan: add the 6 NSE filings RSS feeds as a new daily source fetched by the GitHub runner? | (a) Yes: runner fetch + deterministic input builder + publish to `filings-facts` (the allowed-source list changes in the same PR); (b) No: after 6 Jan filings are MISSING and only SEBI / RBI / IBBI can CONFIRM a flag | G013, G012, G027 | R.1b |
| 2 | Newspaper layer after 6 Jan 2027 at Rs 0 | As recorded in spec 14.1: (a) a free-tier AI API reads the papers - breaks Sir's rules (no AI API key, AD12 / D9), so only Sir can choose it (the GitHub Models form of it is dropped, D54); (b) a keyword reader on GitHub - weak; (c) nothing - news MISSING after 6 Jan (the spec's recommendation and the default of D37). Known since: the free website-articles job (D51) runs after 6 Jan either way; Sir's own subscription stays his decision (WR8) | G014, G105 | R.4 |
| 3 | Quality score for a stock in two overlapping index lists (after the comparison run) | (a) keep "share of applicable lists" (0.333 for 1 of 3); (b) "member of any list" counts as 1 | G036 | Dec11 |
| 4 | A held stock with INSUFFICIENT_DATA at the weekly check | (a) WATCH DATA only, never an automatic rank exit; (b) rank exit after a fixed number of weekly checks (number for Sir) | G033 | D22a |
| 5 | Backtest history "human-reviewed" | (a) add a review step that marks series backtest-approved; (b) reword D15 to accept the daily-adjusted series | G046 | D15 |
| 6 | Dividend reconciliation | (a) keep the plausibility band (built); (b) the planned 3 stocks x 2 years equality check | G064 | 6C-M4 |
| 7 | Which 3-5 research variants go on the paper clock | Claude proposes them from the D44 families; Sir approves the list before the clock's first mark | G053 | D67 |
| 8 | Close V019 (27 Oct deadline) and V071 (ChatGPT research) | (a) yes, close both; (b) keep either | G104, G111 | REQ-3 |
| 9 | V022 hourly refresh and V028 / V029 studies (cut by Claude) | (a) build within the free GitHub minutes (D37); (b) Sir's own yes to cut | G104 | REQ-2 |
| 10 | Page numbers on newspaper facts | (a) accept PDF page numbers ("p.N"); (b) build printed page numbers from the papers' headers | G113 | RES-1 |
| 11 | Each research item Claude rejected (walk-forward optimisation, volatility-scaled / residual momentum, Frog-in-the-Pan, segment quotas, new backtest libraries, more strategies, chart libraries) | For each: (a) accept the rejection; (b) plan it (broker basket links stay out under AD8) | G054 | RES-2, D44 |
| 12 | Extra NSE MCP tools (market mood, index P/E, stock vs index, delivery quantity) | (a) accept the rejection; (b) plan them | G114 | RES-3 |
| 13 | ~~If the Vercel check finds the production address or `/data/latest.json` open to anyone~~ | **Answered in step 7 PART A:** the Vercel API shows protection on all deployments incl. production; nothing to decide | G078 (closed) | D4, PLAN-C3-2 |
| 14 | Later, once the numbers exist (not answerable today) | R2 strategy demotions (after G067); R3 NSE momentum score, R4 rebalance cadence, R8 circuit-hit rule, D44 families (after the variant runs, G054); D70 running on Sir's PC (after the cloud system is complete) | G069, G054, G112 | R2, R3, R4, R8, D44, D70 |

## 14. Sir's own manual tasks (only he can do them; Claude prepares each one and drives Chrome on his laptop where it can)

| # | Task | When | Gap rows | Register row |
|---|---|---|---|---|
| 1 | Delete the merged branches `step6-gaps-list` and the step 7 branches in his laptop Chrome (Claude in Chrome) - branch deletion is refused from the cloud session | After each PR merges | - | D59 |
| 2 | ~~Delete the 29 old Vercel preview deployments and the placeholder~~ - done (Vercel API 12 Dec 2026) | - | G083 (closed) | Dec5, D71 |
| 3 | Optional: open the production address signed out once to see the Vercel login page (settings already confirmed by the Vercel API, 12 Dec 2026) | Any time | G078 (closed) | D4, PLAN-C3-2 |
| 4 | Confirm the GitHub $0 spending limit on the Billing page | Any time | G092 | PLAN-C3-1 |
| 5 | Re-paste the Apps Script timer and run `install()` (5 triggers); confirm on the Triggers page | Any time | G085 | AUD-B-03, D41 |
| 6 | Confirm the 19 VERIFY lender rows in the RBI NBFC XLSX (list from Claude) | After Claude gives the list | G103 | PLAN-C3-11 |
| 7 | Approve the PDF splitter script once at his Google sign-in | When the splitter is built (step 13) | G004 | Dec8 |
| 8 | Paste the final reader prompt once into the 09:30 task (or let Claude in Chrome do it), incl. any schedule correction that step 7 finds for G009 | End of the build | G021, G009, G025, G026 | D52, D53 |
| 9 | Upload FE, ET, Mint, BS (and any magazine) to the Drive folder by about 09:10 each weekday | Every weekday | G005 | D8 |
| 10 | Allow the one-time PC backfill and sign in himself where a page asks | When planned (step 13) | G042 | PLAN-PC, D69 |
| 11 | Load a Groww export in his own browser for the mapping test (the file never leaves his device) | When the guide exists | G080 | PLAN-O001 |
| 12 | Have both plans reviewed independently in AI Studio (workflow step 11; no personal data in what he gives it, D77) | Step 11 | G110 | D48, D77 |

## 15. Register changes made with this list (same PR)

* New row **PLAN-7** (NOT DONE): the batch 7 "honest numbers on the site" items of the round-4 step plan (and the 6.11
  factor TRIs), cut by plan v2 inside the D43 bundle without Sir's own yes and not covered by any other row (gap G079).
* **Dec2** DONE -> PARTIAL: weight and trim are worked out per holdings row, so two lots of one stock are not added
  (gap G072, audit AR-W03).
* D48 note: steps 1-6 done; the step 6 file is `plan/Gaps_list.md`.
* D49 evidence: `plan/Gaps_list.md` is the workflow's step 6 file (named in CLAUDE.md step 6); 8 tracked `.md` files.
* REQ-4 note: listed as gap G109; the CSV re-class moves to the step 13 document fixes (no fixes in step 6).
* Counts table updated after merging `848b344` (DONE 278, PARTIAL 56, NOT DONE 41, INVESTIGATE 10, CUT 2; total 387).

Pointers to this file: CLAUDE.md (workflow step 6), README.md, the header table of `PROJECT_MASTER.md` (the part
above section 1 that Sir calls "section 0"), `RESEARCH_UPGRADE_SPEC.md` header.

## 16. Verification

Two independent verifier agents that did not write this list checked it against `main` `571e542` (12 Dec 2026; the
later `848b344` closed AR-O03 only, handled by the lead as described in section 0):
one checked sections 0-5 (G001-G069: every evidence line, commit, run count and data-branch fact, register IDs,
audit IDs, severities, types, D78, D79); the other checked sections 6-17 (G070-G115, coverage of every open register
row, every requirement not Done, every audit issue of sections 6-8, the cut-without-yes list, Sir's decisions and
tasks, the counts and this PR's register and pointer edits). Together they confirmed all 108 audit IDs open at the time have exactly
one row with the audit's severity, all register IDs exist, coverage is complete and no D78 item appears.
They found 23 problems, all fixed before the merge: G079 / PLAN-7 source (round-4 step plan, not plan v2) and the
missing 6.11 factor TRIs; Dec2 is a wrong build left DONE (now PARTIAL); 10 requirements wrongly mapped only to the
standing-rule row G115 (O050, O051, O055, V035, V058, V059, V087, V089 now carry their real gaps; V079-V083 moved to
G111); R.4 options restated as recorded in spec 14.1; the D18 "at most" question removed from Sir's decisions (Claude
takes it from D18's wording in step 7); types corrected on G021, G035, G051, G055, G061, G063, G064, G069, G082,
G097, G104; decided-text wording on G040, G058, G062, G064; two rows that hinted at a fix (G033, G046) and one
task (section 14 item 8) reworded; G018 counts (24 distinct names, 34 items); evidence on G015, G076, G089; missing
register IDs on G003, G027, G039, G042, G072; the `.md` file count (8). Not checkable by the verifiers: the
handover-only facts (HO C, HO D), which the lead checked against the handover itself.

## 16a. Step 7 PART A - independent check of handover sections C and D (12 Dec 2026)

Two independent verifier agents (they wrote neither this list nor the audit report) checked all 49 rows of handover
section C and all 9 items of section D against primary evidence on `main` `85519af`: code (file:line), the data
branches `news-facts`, `filings-facts`, `daily-log`, GitHub runs (API) and the Vercel API. For each item: is it true
today, which gap row and audit row carry it, and are wording, severity and type right.

| Result | Items |
|---|---|
| True | 47 |
| Partly true (a number or detail wrong) | 9 (C1, C8, C24, C43, C44, D1, D2, D5, D9) |
| Now fixed | 1 (C39 - old Vercel previews gone) |
| Not checkable (handover is the only record) | 1 (D8 - run stopped mid-way) |
| Missing from the lists | 0 (two stale old-record texts folded into G107 / AR-G03) |

Fixed in this PR: G002 / AR-N01 (81 of 82 FE items); G003 / AR-N02 (the 20-page total is handover-only, the page count
is not captured); G006 / AR-N10 (two reasons for "failed", reason never published, runner fetched the 3 feeds at 11:17);
G008 / AR-N06 (health slots not run yet); G010 / AR-N08 (handover-only); G013 / AR-N12 (second probe run 48938092591);
G016 (calls listed with rank, not analysed); G017 (`basic_industry` 44); G019 / AR-N18 (pooling exists, no agreement
check); G020 / AR-N20 (only one weekday probe run); G027 / AR-N26 (spec lines 676, 712); G028 / AR-E02 (all 20 red
flags ignored, not 18); G030 / AR-E04 (glossary wording, `scorecard.py:35-38`); G031 (1-call 100% live example); G042 /
AR-D02 (102 rows with `SOURCE_SERIES_COLLISION`, 4 BUY rows; gaps within the S4 limit, so severity unchanged); G050 /
AR-D13 (lines, no fund chosen); AR-D15 (PPF expiry date); G075 / AR-W06 (XIRR inputs); G077; G084 / AR-O01 (Saturday
is not a weekday); G090 / AR-O10 (A8, A9); G093 / AR-O13 (two skills confirmed); G107 / AR-G03 (PM 1 "upload in parts",
PM 9 W8 "Planned"); AR-N14 (line). Closed with evidence: **G078 / AR-W12** (Vercel Authentication on all deployments
incl. production) and **G083 / AR-W13** (old previews and placeholder gone); register D4, AD3, PLAN-C3-2, Dec5, D71
DONE. Notes for step 7: G028 is planned together with G029 and G009; D64's "free OCR on the runner" must be reconciled
with the rule that newspaper PDFs never leave the reader session.

## 17. Counts

Open gap rows (G078, G083 and G094 are closed placeholders and are not counted):

| Severity | Gap rows |
|---|---|
| critical | 2 |
| high | 14 |
| medium | 52 |
| low | 44 |
| **Total** | **112** |

| Type | Gap rows |
|---|---|
| audit issue | 30 |
| partly built | 21 |
| not built | 20 |
| wrong build | 19 |
| unacted decision | 16 |
| my choice needed | 6 |

Coverage: 105 of 105 open audit issues (one row each); 102 of 102 open register rows; 63 of 63 requirements not
Done; 21 cut-without-yes items (section 10); 13 open decisions for Sir (section 13; #13 answered); 11 open manual
tasks (section 14; #2 done, #3 optional).
