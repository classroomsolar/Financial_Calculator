# MarketMind - the one plan (from 14 Dec 2026, register D91; Gemini reader 16 Dec 2026, D93-D97; re-planned 16 Dec 2026, D104-D106)

This is the plan of record: everything still to build, in the order real dependencies allow. It combines what is left of
`plan/Development_SoFar.md` (the correction plan), `plan/Future_development.md` (the future plan, sections 1-12) and
Jay's additions S1-S17 (`plan/Future_development.md` section 13, register D85). The two old files stay the **detailed
specs** (files, functions and test-first lines per gap ID); gap IDs never change, so every item points to its spec
through its gap IDs. Old batch names (B0-B8, A1-A4, F1-F4, A5-A6, "step 13", "step 14") appear only in section 5.
Open gap rows: 121 after batch 2 (part 1: MB-6, MB-4, SW-2, RN-2, MB-4b, NR-2; part 2: DH-2, the long TRI files, DH-3) on 16 Dec 2026 - 6 closed, 9 new (`plan/Gaps_list.md` section 17). All times IST.

**How the order works (D104, 16 Dec 2026; Jay: "it should be driven by me, not by a date").** No dates on build items
and no daily cap. Section 3 is a **queue**: Jay drives the pace - the next build session takes the next ready items, as
many as he runs that day; when one batch is done, the next starts at once. An item waits only for a real reason: another
item it builds on, or an outside event that happens on its own day (a live run, a 5-weekday proof, a published list,
Jay's PC or paste). Those outside events are the **gates** in section 2 - the only dated things in this plan, each with a
rule decided in advance. Items in one batch touch separate files and run in parallel (one sub-agent per branch, Claude
reviews every diff) and merge one after another. **Re-plan check (D105):** whenever a decision is added or changed,
every remaining item is re-checked against it (reason, waits-for, order, scope) and this file is updated before any
further build.

**Rules for every item (each a decided rule):** test written first; a fresh clone passes `python -m pytest -q` and
`python engine/run_daily.py --dry-run` (validator PASS, schema 2.1) and the GitHub checks are green before a merge
(AD16, D59); an independent audit after about every two stages (D46); no build work 09:15-11:15 IST on weekdays until the weekday after GR-4 (planned: the last window is Wed 23 Dec 2026; from Thu 24 Dec 2026 build runs at any hour, D74);
Rs 0 spending (D37, D81); no order execution, ever (AD8); paper first for every new rule (D85). Every item starts by
sorting its parts into dead work / waiting / buildable now (D105). The newspapers are read by the Gemini reader from
GR-4 on (D93). Before a batch starts Claude checks every item's files in its spec: two items that share a file run one
after the other, never in parallel. After each batch Claude reports in a short table and waits for Jay's "go" (Project
rule); the next batch is ready to start at once, the same day.

## 1. Done so far

| Work | Old name | Result |
|---|---|---|
| Clean-up, records, plans, AI Studio review (workflow steps 1-12) | steps 1-12 | DONE (register D48-D84) |
| Keep-alive and routine dispatches | B0a, B0b | DONE except G052 (dated item D-1 below) |
| The two critical issues (false SELL on an unadjusted demerger; scanned pages stay SUSPECTED) | B1 | DONE (#91, #92) |
| Daily chain and sell-rule correctness, CI minutes cut | B2 | DONE (#90, #94-#96) |
| Independent audit of B1 + B2 and its fixes | A1 | DONE (#98, #100; G157-G162 closed) |
| Repo public, Actions minutes free | D87 | DONE (#99) |
| Jay's additions S1-S17 as plan items, reviewed | PR #89 | DONE (#89; Jay's choices in D85) |
| NF-1 Filings correct (plan item 2) | B3-1 | DONE (#103, 16 Dec 2026; register D98) |
| GR-1 Gemini reader script (plan item 3) | - | BUILT 16 Dec 2026 (register D99; G168, G172 stay open until the 3-weekday live test and the first file over 50 MB) |
| GR-2 Gemini facts into the engine (plan item 4) | - | BUILT 16 Dec 2026 (register D100; G169 open until the first live import on `news-facts` `gemini/<date>/`) |
| GR-3 Two readers side by side (plan item 5) | - | BUILT 16 Dec 2026 (register D101; G170 open until 5 weekdays with both readers are compared) |
| NF-2 Reader proof and name resolver (plan item 7) | B3-2 | DONE 16 Dec 2026 (register D102; G003 / G007 rest = RU-1, G010 prompt = RU-3, G018 symbol master = NF-3; dead by D93 and skipped: G007 section count, G018 MCP_LOOKUP) |
| NF-3 Universe, feeds, expert rows (plan item 8) | B3-3 | BUILT 16 Dec 2026 (PR #108, register D103): NSE equity symbol master (G018; live with the first market-data publish run), industry lists 143 -> 195 of 500 (G017; committed snapshot refresh after that run), Moneycontrol via Google News (G023), `expert_called[]` rows (G016; rendering SW-3). Nothing of NF-3 dead by D93 |
| RU-2 Filings on the runner | B7-2 | BUILT 16 Dec 2026 (#113 `0cfd65a`, register D108): the runner fetches the six NSE filings RSS feeds (evening, ~23:43 IST, morning) and publishes to `filings-facts` under `runner/` (proof mode); G133 closed (no feed terms of their own); G013 / G119 live proof = gate P4; the switch to source = RU-3 |
| SW-1 Scorecard, profit review, MF list | B4-1 | BUILT 16 Dec 2026 (#114 `32615f9`, register D109): scorecard VWAP after publication (G030), 20-call gate in the engine (G031), evidence-scaled tilt (G037 closed), D22e weekly profit review row (G035), 14-fund NAV list with name guard and weekly tracking difference (G071, G123 closed); live proof: the first daily run ("MF NAVs 14") and the first benchmarks-weekly on Sat 19 Dec 2026; page parts = SW-3 |
| MB-2 Backtest parity | B5-2 | BUILT 16 Dec 2026 (#115 `4eec6a1`, register D110): one ranking formula for backtest and live (G045), overdraft interest (G055), expired-rate flags (G062), label (G056), three lock-in tests (G065) - all closed; review-by-exception (G046; PC_BACKFILL row with MB-5), Sortino (G057; page line MB-4), TRI reading (G051; files MB-4), quality modes run (G036). Real store, end 11 Dec 2026: the verdict basis moved from FAIL [criterion 1] to FAIL [criteria 1, 2] (post-tax CAGR 11.10%, C2 missed by 0.04 points); not yet checked by the india-backtest-auditor |
| RN-1 Quality-score adoption | F2-1 | DONE 16 Dec 2026 - closed as a record, NOT adopted (D82 #3: adopted only if the MB-2 run shows no material harm; it showed harm: "any list = 1" post-tax CAGR 9.71% vs 11.10%, max drawdown -26.00% vs -24.61%, lower Sharpe, higher turnover and costs) [Medium - one 4-year in-sample path]; G036 closed; register Dec11, D110 |
| DH-1 Case against each BUY | F4-1 | BUILT 16 Dec 2026 (#117 `2a4564e` + wiring #119 `a321ec9`, register D111): one or two display-only lines on every BUY row (8 checks in a fixed order, fallback line, skipped checks named); checks 3-4 live from #119 (`pipeline._case_stats`, status `case_against_stats`); check 2 live from NR-2 (#126, D118: 'no notice' counts as clear only after 30 days of runner record, about 15 Jan 2027); check 6's same-driver half with DH-5; G145 open for that |
| MB-3 Ledger and paper clock | B5-3 | BUILT 16 Dec 2026 (#118 `10f415b`, register D112): the replay derives dividends and idle-cash interest (G041 closed), model after-tax value and switch-on tests 2-3, 12-month line, sunset (G047; real test 2 waits for G050 in MB-1, page lines MB-4), five research variants registered (G053; replays RN-2), out-of-date fills counted (G063 closed), SELL fill across a demerger on the pre-ex basis (G156 closed); a fault in the income never stops the run (INCOME_ERROR); G064 = new item MB-6 |
| MB-6 Dividend totals check | - (new, from B5-3) | BUILT 16 Dec 2026 (#121 `6ef655e`, register D113): the six company totals for ITC, INFY, HDFCBANK in 2024 and 2025 read from the companies' own disclosures (ITC / Infosys investor pages and letters, HDFC Bank board letters via SEC Form 6-K; URL, title, date read in the fixture); the store equals them to the paisa in all 6 stock-years (calendar year of the ex-date; HDFCBANK on the pre-bonus basis); G064 closed; the 6C-M4 band stays on every run. Nothing stays open |
| MB-4 Performance page (+ MB-4b TRI long-history fetch) | B5-4 | BUILT 16 Dec 2026 (#122 `ce0dec0`, register D114; MB-4b #125 `5abd155`, register D117): the verdict as it is (audited FAIL [criteria 1, 2, 3] + the MB-2 re-run FAIL [criteria 1, 2] as a hand-entered NOT AUDITED block from D110), your execution (G048 closed), per-year table (G049 closed), Sharpe / Sortino line, in-sample label (BA-3), paper clock with basis column, after-tax line, pair shadow, `ledger_fills` and variants (G047 / G063 / G053 page parts). MB-4b: opt-in long TRI fetch (`benchmarks_probe.yml` input `start`, `merge-long`), the weekly refresh keeps long files. The long TRI files are on main (#127 `3d4dee7`, D117 DONE: 2005-04-01..2026-12-16; long-history blend 17.71% a year, index level). Open: G051's Nifty500 Multifactor MQVLv 50 file (MB-1); G057's rolling 3-year view and index-fund comparison (moved to MB-1); test 2 waits for G050 (MB-1) |
| SW-2 Publish blocks | B4-2 | BUILT 16 Dec 2026 (#123 `e45533f`, register D115): peak staircase over the whole store (G073 engine; 231 kB on the real store, cap 450 kB), `switch_on` block (G070; NOT_MET today, fail closed), universe `live_prices` in market hours (G074 engine; NSE MCP `cm_get_equity_stocks`, runner reply shape confirmed by probe-sources run 49817772008), reviewed-only quality snapshots (G040 closed; ST7-10, ST8-4 done), `price_history.json` committed with latest.json (G082 part 2). Open: the first market-hours morning run (gate P7) and the browser parts (SW-3) |
| RN-2 Research variants | F2-2 | BUILT 16 Dec 2026 (#124 `a04d407`, register D116): D44 families 1-5 + family 6 (S4, G147 closed as research), family 7 (S11 research, S14 model setting), `swing_atr` (S6), 6.10d / 6.10f settings, walk-forward (low power), 6.12 PROXY circuit list, grade replay (S17, price-only); V1..V5 marked from their own replays (RUNNING from 16 Dec 2026). Report on `backtest-log` (`35ca36d`), NOT AUDITED: the independent india-backtest-auditor pass rides Check 2 before Jay reads it. Open: G054 (that audit), G053 (live marks), G149 (info line DH-2), G154 / G165 (Jay's decisions; algo part RN-3), G167 (live grade DH-4). The IIMA download the builder listed as waiting was already done on 13 Dec 2026 (#93, D45) |
| NR-2 News vs filings | F1-2 | BUILT 16 Dec 2026 (#126 `161b0ca`, register D118): linker `filing_match` MATCH / RELATED / NONE on newspaper red flags and company news (G019 engine part; evidence only, never changes a level); dated board-meeting events from the runner's Board Meetings fetch (G173), read from `runner/` (events only) in proof mode, check 2 live with `case_sessions` and a 30-day coverage rule. Open: the live parse of real Board Meetings items (gate P6; NSE's wording never read, G175 in NR-3), the Stock-detail display of `filing_match` (moved to SW-3: `app.js` was being edited by another item) |
| DH-2 Order helpers | F4-2 | BUILT 16 Dec 2026 (#128 `42b1e5e`, register D119): chart link + NSE quote link on every BUY row and Stock detail, a 1-year monthly view with the 10-month average (S3), exact GTT numbers - limit rounded down, stop up (S7), a risk-sized model ticket on its own GTT stop capped by Jay's `caps.max_stock_pct` and the D22d 10% (S15; G151 closed), the S6 chart-stop information line, and the research-variant RUNNING marks on the Performance page (lead fix). Open: the data these still need - a sourced NSE tick table (G150), daily lows + ATR on BUY rows (G149), 5 years of month-end closes (G146) - new item DH-2b; the NSE quote-link format check (DH-2b); the B-grade halving (DH-4) |
| DH-3 Sector trend | F4-5 | BUILT 16 Dec 2026 (#129 `6818a05`, register D120): 17 NSE sectoral indices fetched in the evening market-data job (one-time back-fill of about 85 calls at its first run, then one call each; a failure never changes the run), `engine/config/sector_index_map.json` (17 indices + 3 PROXY industries; names read from NSE's own MCP), the `sector_trend` tag on every BUY row ('against' = below a falling 50-day average) and case-against check 9 SECTOR_AGAINST (last in the fixed order; Jay may move it to 6), display only. Open: the back-fill (gate P8), the family 8 sector replay 'ignore / half / skip' (DH-4), the chip and glossary (SW-3), G181 (bank sub-map, Jay's choice), G182 (constituents check) |
| latest.json size after the dividend factor flags (G158) | first item of this plan | DONE 14 Dec 2026 - see 4.1 |

## 2. Gates - the outside events, each with its date and its rule (decided now)

| Gate | When (IST) | What it proves | Rule if it passes | Rule if it fails |
|---|---|---|---|---|
| **P1** NF-3 live | Wed 16 Dec, market-data run 19:05 (fallback 19:27 / 22:27) | Symbol master on branch `market-data` (G018) | NF-3 follow-ups the same evening after 20:00: snapshot refresh (G017), D103 -> DONE | The next morning run refreshes it (fallback built in NF-3); follow-ups after it |
| **P2** Gemini live, day 1 of 3 | Thu 17 Dec 09:40-10:20, import right after | GR-1 reader and GR-2 import run for real (G168, G169) | Days 2 and 3 on 18 and 21 Dec; G168 / G169 closed on 21 Dec | Cause found and fixed the same afternoon (script fix = Jay re-pastes once); the 3 days restart |
| **P3** GR-3 comparison | 5 weekdays with papers: 17, 18, 21, 22, 23 Dec at the earliest (a day with no upload does not count, so the result moves); result about 12:47 on day 5 | How far Gemini can be trusted (G170) | Pass mark of D106 (3): red flags missed by Gemini 0; stock calls found >= 90%, numbers agree >= 95%; every paper fully read on >= 4 of 5 days -> Jay's one-word yes -> GR-4 the same afternoon | Fix goes into RU-1 (24 Dec), 3 more weekdays (24, 28, 29 Dec), switch then; the Claude reader keeps reading until then (5 Jan at the latest) |
| **P4** RU-2 filings proof | 5 NSE sessions in a row; RU-2 merged 16 Dec -> sessions Thu 17, Fri 18, Mon 21, Tue 22, Wed 23 Dec; judged about 10:40 on Wed 23 Dec, after that morning's fetch | GitHub fetches the NSE filings itself (G013, G119, R.1b): each session has its evening + ~23:43 fetch (on the session before) and its morning fetch, every fetch published, no feed `failed` (ok / quiet / undated / stale_source count as read); judged by `filings_build.py proof-check` on `runner/proof.log` (rule D108 (8)) | RU-3 flips `runner_route.mode` to "source" and sets `route_expected.github_runner.first_day` that day; the runner route is the filings source; the Claude filings scan becomes a cross-check | Feed-level cause fixed; the count restarts at 0; the Claude scan stays the source until it passes (5 Jan at the latest) |
| **P5** PF-3 proof | 5 NSE weekdays, starting the weekday after the last daily-chain change merges (GR-4, RU-1, RU-3 and every engine item). Earliest: Thu 24 Dec, 28, 29, 30, 31 Dec (25 Dec is an NSE holiday) | The full daily chain, every day, before 10:40 (G005 proof, G084, G090, G107-G111) | PF-3 records, Check 6 | Cause fixed, the 5 weekdays restart. During P5 only website / display changes merge, else it restarts; D-1 (data only) is the one exception |
| **P6** NR-2 events live | The first runner fetch after the merge: the ~23:43 fetch of Wed 16 Dec (file for Thu 17 Dec), then the Thu 17 Dec morning fetch; a fetch with no Board Meetings item does not count (the next one decides) | The meeting-date rule reads NSE's real Board Meetings wording (G173, G175) | At least one event parsed (`events` in `runner/<date>/filings_<date>.json`, count in `runner/proof.log`); G173 closed after a week with events; check 2 shows RESULTS_SOON when a notice falls in the window | Every notice in `events_skipped` (DATE_NOT_TIED_TO_MEETING / NO_DATE_IN_TEXT): one live description is read and its masked shape recorded (G175, NR-3), the rule widened in a reviewed PR; check 2 stays a named skip meanwhile (display only, nothing blocks) |
| **P7** SW-2 live prices | Thu 17 Dec morning run (about 10:30), the first in market hours after the merge | The runner's universe snapshot (G074): `live_prices` in latest.json | `live_prices` status CHECKED or PARTIAL and `pipeline_status.sources.live_prices` ok / stale; calls about 26-40; G074's engine part proven (browser part SW-3) | NOT_CHECKED with its error: cause (transport, call budget, prefix spread) fixed in a small PR; the list is never blocked meanwhile; the next market-hours run decides |
| **P8** DH-3 sector back-fill | Thu 17 Dec, market-data run 19:05 (fallback 19:27 / 22:27), the first evening run after the merge | The 17 mapped sectoral indices reach the store (G166): the one-time back-fill of about 85 NSE MCP calls | Market-data manifest `indices.<name>` kind_group sectoral, status ok, last_date = the target session for all 17 (an index whose history starts late, e.g. Nifty Capital Goods from 15 Jun 2026, counts if it has at least 70 sessions); the next list's `pipeline_status.sources.sector_trend` ok; then DH-4 builds the family 8 sector replay | Any index failed or short: `SECTOR_INDEX_FAILED` warning names it; the run, the store push and the list are unaffected (check 9 skipped with its reason); the next evening retries once; a source fault that persists for 3 evenings is fixed in a small PR (or that industry moves to PROXY in a reviewed map change) |
| **D-1** dated | Branch by Thu 31 Dec; merge Fri 1 Jan before 09:15 | 2027 NSE holidays and Jan-Mar PPF rate from official sources (G052) | Merged | Not yet published: stays open, re-checked daily; nothing guessed |
| **6 Jan 2027** | Wed 6 Jan | Jay's paid Claude plan ends (D84) | Everything that needs Claude is done by 5 Jan; the core runs at Rs 0 on Gemini + GitHub + Vercel | Any item left open is listed with its spec in the handover prompt (5 Jan) |

## 3. The queue (Jay sets the pace)

**3a. Ready now - nothing to wait for.** Take them in this order (RU-2, SW-1, MB-2, DH-1 and MB-3 merged 16 Dec 2026, then batch 2 part 1: MB-6, MB-4, SW-2, RN-2, MB-4b, NR-2 - section 1; DH-2, the long TRI files and DH-3 merged in part 2;
items that unlock others first), as many per session as Jay runs. Same-file items go one after another.

| Order | Item | What it does (plain words) | Gap IDs (spec) | Old name | Unlocks |
|---|---|---|---|---|---|
| 1 | **DH-2b Order-helper data (engine)** | The latest.json data DH-2's helpers still need, each an optional additive field (contract + validator + SAMPLE generator in the same PR): a dated, sourced NSE tick-size entry `costs_tax.json` `nse_tick_size` read from NSE's current circular (G150); `lows_10` (last 10 adjusted daily lows) and `atr14` with the store date on `todays_list.buy[]` (G149's number); an optional block of 5 years of month-end closes for the BUY rows, size measured in the PR (G146); one check of the NSE quote-link format on a normal day (D119 (9)). Never in parallel with SW-3 or DH-4 (shared `todays_list.py`, contract and SAMPLE files) | G150 (tick), G149 (number), G146 (monthly block) | - (new, 16 Dec 2026, from DH-2) | - |
| 2 | **SW-3 Website fixes** | Browser parts of SW-1 / SW-2 and NR-2: planner core bucket from the `switch_on` block (G070), `highestCloseSince` uses `peak_staircase` first (G073), SELL / TRIM ticket limit from `live_prices` (G074), `app.js` fetches `price_history.json` and latest.json's copy is dropped with its contract / validator equality check (G082 part 2, about -1.0 MB), Stock-detail `filing_match` / `filing_ref` / reason (G019 display); glossary terms (`switch_on`, `live_prices`, `peak_staircase`, NEW_QUALITY_SNAPSHOT_PENDING_REVIEW, QUALITY_SNAPSHOT_UNREVIEWED, `filing_match`, `case_against_events`); the `live_guard` quote `tool` field described in `make_contract_sections.py` (G176); a SAMPLE paper-clock block (G178); expert rows on Today; the SAMPLE scorecard rows below 20 resolved calls (null + note) and `hit_rate_note` on the scorecard copies if the page needs it (SW-1 notes); the words-only momentum fix (G039). an in-browser Playwright assertion that every BUY row has both links, the GTT numbers and the monthly switch (G146, from DH-2). the DH-3 `sector_trend` chip on the Today BUY row, glossary term `sector_trend` and the `case_against` glossary text from eight to nine checks (DH-3). Never in parallel with DH-2b (shared contract and SAMPLE files) | G070, G072, G073, G074, G075, G031, G035, G030, G016 (render), G039, G019 (display), G082 (part 2), G176, G178 | B4-3 | Check 3 |
| 3 | **DH-4 Setup grade** | A+ / B / WATCH grade on BUY rows, INCOMPLETE on a data outage; scorecard split (S17; D85 choices); check (2) reads `todays_list.buy[].sector_trend.state` (PASS = UP / FLAT, WEAK = FALLING, MISSING = SHORT_HISTORY / NO_DATA; `sources.sector_trend` failed or stale for every sector = INCOMPLETE, D85 choice 2); the price-only history replay is already built (RN-2, D116 (13)) - DH-4 adds the sector check to it and the family 8 'ignore / half / skip' replay of sector-against buys once gate P8 has back-filled the indices (S16 part 5, no look-ahead); the ticket halving switch in `orderTicket`'s risk sizing (DH-2, D119), used only after Jay's yes at 60+ closed trades per grade (D85 choice 1); the one-time constituents check of the sector map (G182) and, on Jay's yes, the bank sub-map (G181). Never in parallel with DH-2b (`todays_list.py`) | G167 (live), G166 (part 5), G182, G181 (if yes) | F4-6 | - |
| 4 | **RN-5 MF review page** | Fund review; adds S12 rolling returns and fall capture | G071 (page), G132, G155 | F2-5 | DH-5 |
| 5 | **NR-1 Web articles** | Optional last-resort backup (D93): article bodies only where robots.txt and terms allow; the G148 probe rides its dispatch | G015, G130, G131 | F1-1 | DH-6 |
| 6 | **PF-1 Rehearsal tools** | Z.1 rehearsal, read times, lender list; built early so the rehearsal is done before P5 | G091, G011, G103 | B8-1 | rehearsal (Jay's 09:20 press) |
| 7 | **MB-1 Costs and config** | Cost constants, TER from AMFI; also G057's rest (rolling 3-year view; the index-fund comparison from G050's shadow inputs, MB-4 left them open) and one minimum order size for the backtest and the live rules (G174, found by RN-2); the Nifty500 Multifactor MQVLv 50 TRI file through `benchmarks_probe.yml` + a reviewed PR (G051's rest, PLAN-2) | G061, G059, G060, G058, G050, G057 (rest), G174, G051 (MQVL) | B5-1 | - |
| 8 | **OH-1 CI hygiene** | Pinned actions, install line (Jay ticks the SHA-pin setting after merge) | G102, G097, G076 (install) | B6-1 | - |
| 9 | **OH-2 Timers and health** | Timer and health-report fixes; adds the optional `filingsLate` timer dispatch of `filings_fetch.yml` (RU-2, D108 (3); the GitHub cron already runs) | G108, G118, G085, G008, G089 | B6-2 | - |
| 10 | **OH-3 Legacy builder** | Old builder retired; watchlist.csv | G098 | B6-3 | - |
| 11 | **OH-4 Contract size and accessibility** | latest.json size budget in the contract; accessibility pass | G082, G100, G076 (axe) | B6-4 | - |
| 12 | **OH-5 Algo evidence** | Algo evidence texts, stats chaining | G067, G086 (chaining), G127, G129 | B6-5 | - |
| 13 | **RN-3 Algo sub-ledgers** | Per-strategy paper sub-ledgers; adds S10 losing-streak alarm, S13 Turtle 50/20 setting, S14 scale-out exit | G068, G153, G164, G165 (algo) | F2-3 | - |
| 14 | **RN-4 Honest numbers** | Every number net of costs and labelled (S1), cost-drag line; the stale `performance.reason` text in `latest21.py` (G177, found by MB-4); the three live benchmark readers skip `_long` manifest entries (G179, found with the TRI files) | G079, G144, G177, G179 | F2-4 | - |
| 15 | **RN-6 Tax features** | Tax features | G077 | F2-6 | - |
| 16 | **NR-3 Holdings outside the store + surveillance probe** | Surveillance-series note for holdings outside the store; ASM / GSM / ESM lists probed from GitHub and Apps Script (G022, moved from RU-3, D106); a masked shape of NSE's Board Meetings descriptions recorded (date tokens + the word before each) so the G173 date rule is checked on real text (G175, found by NR-2; sooner if gate P6 fails) | G022 (rest), G022 (probe), G175 | F1-3 | - |
| 17 | **NR-4 Newspapers after 6 Jan** | Record only: after 6 Jan the papers come from the Gemini reader (D93 replaces D82 #2 'MISSING') | G014 | F1-4 | - |
| 18 | **MG-1 Morning guide and history** | Learn-page guide; dated latest.json history | G081 | F3-1 | - |
| 19 | **MG-2 Market context** | Index P/E and market mood, display only (D82 #12); its MCP tools probe needs market hours (a weekday 11:15-15:30 until the quiet window ends, then 09:15-15:30) | G114 | F3-2 | - |
| 20 | **MG-4 Features considered** | V028 / V029 desk study (section 14 of the future spec); V022 cut | G104 (builds) | F3-4 | - |
| 21 | **PF-2 Groww import** | Jay's Groww export read in his browser (code with a sample; Jay checks with his own export) | G080 | B8-2 | - |
| 22 | **MB-5 PC backfill script** | One-time history backfill from Jay's PC: the script any time, the run whenever Jay is at his PC (task #10) | G042 | B5-5 | - |
| - | **NF-3 follow-ups** | D103 close: market-data proof, G017 snapshot refresh | G017, G018 | B3-3 | needs gate P1 (tonight's 19:05 run) - any time after 20:00 |

**3b. Unlocked by another item** - start the moment the item(s) named are merged.

| Item | What it does (plain words) | Gap IDs (spec) | Old name | Starts after |
|---|---|---|---|---|
| **DH-5 Portfolio check** | Jay's caps, same-driver warning, Momentum 30 / Quality 30 overlap (S9); also the same-driver half of the case against's check 6 (DH-1, D111 (5)); `caps.max_sector_pct` beside DH-2's `caps.max_stock_pct` (D119 (4)) and an optional free-cash field passed to the risk sizing (G180) | G152, G180 | F4-3 | RN-5 (DH-2 merged) |
| **DH-6 Sector measures** | Bank GNPA / NNPA etc. (S5) - built only if the G148 probe passes, else closed with the probe record | G148 | F4-4 | NR-1 (G148 probe) |
| **Check 2** | **DUE now** (Jay, 16 Dec 2026: "The independent audit (D46) is due after this batch"). Independent audit (D46) of everything merged since A1 when it starts: of its old list NF-1, NF-2, NF-3, GR-1, GR-2, GR-3, RU-2, SW-1, SW-2, MB-2, MB-3, MB-4 (+ MB-4b) are merged; also DH-1, MB-6, RN-2, NR-2, DH-2, DH-3 and the long TRI files #127 (merged early; moved here from Check 3) and the independent india-backtest-auditor pass of the MB-2 and RN-2 reports (D110, D116) before Jay reads them; not yet merged and moved to Check 3: SW-3, MB-1, OH-1, OH-2, OH-3; fixes straight after | G054 (audit) | A2 | batch 2 merged (16 Dec 2026, last #129) - starts now |
| **Check 3** | Independent audit (D46) of SW-3, MB-1, OH-1..5, MB-5, RN-3..6, NR-1, NR-3, NR-4, DH-2b, DH-4..6, MG-1, MG-2, MG-4, PF-1, PF-2; fixes straight after | - | A3 | those items merged |

**3c. Tied to a gate** (the only items that really wait for a date).

| Item | What it does (plain words) | Gap IDs (spec) | Old name | Starts after |
|---|---|---|---|---|
| **PF-1 rehearsal (Jay)** | Jay presses "Run workflow" at about 09:20 on a weekday (planted failure, D82 #17 b); the Gemini facts of that day spot-checked against the PDFs after 11:15 (G011) | G091, G011 | B8-1 | PF-1 merged; any weekday **before** P5 starts (a planted failure must not land inside the proof) |
| **GR-4 Switch to the Gemini reader** | Gemini becomes the newspaper reader; the Claude task stops reading PDFs; health check and `news_reader.json` expect the Gemini run; gemini-import publishes the edition and starts the morning run with trigger reader (G025 code); Gemini red flags SUSPECTED until the NSE filing confirms them | G171, G025 (code) | - | gate P3 passes + Jay's one-word yes (earliest Wed 23 Dec afternoon) |
| **RU-1 Gemini script update (re-scoped, D106)** | Dead whatever GR-3 shows: Claude-route splitter, sidecar, PDF route, scanned pages phase 2. Built: one update of `tools/apps_script/gemini_reader.gs` - 09:15 missing-paper e-mail (G005 code), printed page numbers (G113), any fix GR-3 showed; Jay pastes once | G005 (code), G113; dead: G004, G003 (sidecar), G007 (PDF route), G002 (phase 2) | B7-1 | P3 result (same day as GR-4 if Jay has time) |
| **MG-3 Printed page numbers** | Done inside RU-1 | G113 | F3-3 | closed with RU-1 |
| **RU-3 Reader prompt (one paste; reviewer only, D106)** | The 09:30 task stops reading papers; becomes a reviewer until 5 Jan: filings cross-check against the runner route, a sanity check of the day's Gemini files, connectors cut to what it uses; the 6 skill cards delivered; the day gate P4 passes: `runner_route.mode` -> "source" and `route_expected.github_runner.first_day` set (RU-2, D108 (1)-(2)); the 09:30 filings step becomes a cross-check that no longer publishes the top-level edition; the "reader task" source wording in `engine/decision/redfeed.py` and `filing_evidence`'s `read_by` text reworded for the runner; after the flip check 2's events and the news vs filings linker read the top-level file with no code change (NR-2, D118 (3), (8)) | G026, G093; G009 / G010 / G021 closed as dead; G013 (switch to source) | B7-3 | GR-4 and gate P4 |
| **Check 4** | Independent audit (D46) of GR-4, RU-1, RU-3 and the Check 3 fixes; fixes straight after | - | A4 | RU-3 |
| **PF-3 Records** | Proof records over the 5 weekdays | G107, G109, G111, G115, G104 (CSV), G106, G090, G136, G137, G005 (proof), G110 | B8-3 | gate P5 |
| **Check 5** | Independent audit (D46) of everything merged after Check 3, against live runs, while P5 runs; a fix that touches the daily chain waits for the end of P5 (or restarts it) | - | A5 | P5 started |
| **MG-5 PC fallback runner** | Plan only until D46 "operational" and Jay's go (D70) | G112 | F3-5 | P5 started (plan only) |
| **D-1 Dated item** | 2027 NSE holiday list and Jan-Mar 2027 PPF rate from official sources (G052, D82 #15); the 2027 list also ends check 2's HOLIDAY_LIST_MISSING_2027 skip for signal closes from 24 Dec 2026 (NR-2, D118 (10)) | G052 | - | gate D-1: branch by 31 Dec, merge 1 Jan before 09:15 |
| **Check 6** | Final independent audit; coverage re-run (G110); skill cards refreshed | G110 | A6 | P5 passed |
| **Handover** | Fixes from Check 6; Rs 0 runbook re-read; handover prompt for after 6 Jan | - | - | Check 6; before 6 Jan |

Every remaining item of the 14 Dec plan is in 3a, 3b or 3c (items 1-5, 7, 8 are done or built - section 1). If Jay is
fast, everything in 3a and 3b is merged before gate P3, so P5 can start the weekday after RU-3 (earliest Thu 24 Dec).
If P3 fails, GR-4, RU-1, RU-3 and P5 move back by the 3 extra weekdays; nothing else moves.

## 4. Jay's own tasks (only Jay can do them)

| When (IST) | Task | Time | Gap |
|---|---|---|---|
| Every weekday by 09:30 | Upload the papers to the Drive folder (after RU-1, a 09:15 e-mail reminds you if none is there); a day with no papers does not count for gate P3 | 2 min, phone | G005 |
| After OH-1 merges | GitHub: Settings -> Actions -> General -> tick "require actions to be pinned to a full-length commit SHA" (steps in the OH-1 report) | 2 min | G097 |
| Whenever you are at your PC (after the MB-5 script merges) | MB-5: allow the one-time PC backfill; sign in where a page asks (task #10) | about 30 min at the PC | G042 |
| When gate P3 finishes (earliest Wed 23 Dec, about 13:00) | GR-4: one-word yes or no on the GR-3 result, read against the D106 pass mark | 1 min, phone | G171 |
| After RU-1 / RU-3 are built (right after GR-4) | RU-1: paste the new `gemini_reader.gs` over the old one, run `checkSetup`; RU-3: paste the final reader prompt once and set its connectors (task #8) | about 10 min at the PC | G005, G113, G026 |
| Any weekday about 09:20, after PF-1 merges and before P5 starts | PF-1: press "Run workflow" once (daily-run, mode morning, `simulate_failure` on - steps in the PF-1 report); confirm the 19 lender rows (task #6) | 5 min | G091, G103 |
| After PF-2 merges | PF-2: load a Groww export in your browser (task #11) | 5 min | G080 |
| With the batch 2 report | Two one-word answers: keep case-against check 9 SECTOR_AGAINST last, or move it to position 6 (D120 (7)); a bank sub-map (Nifty Bank / PSU Bank / Private Bank) yes or no (G181) | 2 min | G166, G181 |
| After Check 2 confirms the RN-2 report | Read the research family table (research only); decide S11 (G154: keep quiet while a winner is strong / trim to 10%) and S14 (G165: 'half at 1R' touches the core rule 'no fixed take-profit'); R3 / R4 / R8 come as Claude's recommendation under D83 #14 | about 15 min | G154, G165 |
| When asked | Delete merged branches in GitHub (the cloud session is refused; D59) | 2 min | - |

### 4.1 Item 1 result - latest.json growth from the dividend factor flags (14 Dec 2026)

Method: two real evening runs on the same inputs (market-data branch `07f151e`, data date 11 Dec 2026; same news
inputs, `--now 2026-12-11T19:30+05:30`, nothing persisted), code before #100 (`ada11fe`) vs `main` with #100. Both PASS.

| | Before #100 | After #100 | Growth |
|---|---|---|---|
| Size (raw bytes) | 1,822,913 | 1,959,807 | +136,894 (+7.5%) |
| Size (gzip, what the browser downloads) | 442,152 | 464,212 | +22,060 (+5.0%) |
| `CASH_EVENT_FACTOR` flags | 0 | 2,812 | on 420 of 500 watchlist rows; average 6.7, most 20 a row |
| `UNADJUSTED_CASH_EVENT` flags | 44 | 0 | all read amounts are now factors |

All the growth is in `watchlist` row flags. The flags cover every read dividend in the store (no time window, on
purpose: old lots too), so the file grows by about 560 flags (about 27 KB raw, about 4-5 KB gzip, estimate) a year.
Verdict: acceptable now [High - measured]; the size budget and a compact form of the factor list (if ever needed) go
into OH-4 (G082, contract size). No change made.

## 5. Mapping, old name -> new name

B3-1/2/3 -> NF-1/2/3; B4-1/2/3 -> SW-1/2/3; A2 -> Check 2; B5-1..5 -> MB-1..5; B6-1 -> OH-1, B6-2 -> OH-2, B6-3 -> OH-3,
B6-4 -> OH-4, B6-5 -> OH-5; A3 -> Check 3; B7-1/2/3 -> RU-1/2/3; B8-1/2/3 -> PF-1/2/3; A4 -> Check 4; F1-1..4 ->
NR-1..4; F2-1..6 -> RN-1..6; A5 -> Check 5; F3-1..5 -> MG-1..5; F4-1 -> DH-1, F4-2 -> DH-2, F4-5 -> DH-3, F4-6 -> DH-4,
F4-3 -> DH-5, F4-4 -> DH-6; A6 -> Check 6. "Step 13" = items 2-30 (GR-1..GR-4 added after NF-1 on 16 Dec 2026, D93; B7 moved before B4: RU before SW, Jay 14 Dec 2026, D92); "step 14" = items 31-53. Check 1 = the done A1. GR-1..GR-4 are new (no old name; specs in `plan/Gaps_list.md` section 20).
