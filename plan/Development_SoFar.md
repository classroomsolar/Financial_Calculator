# MarketMind - Development so far: the plan to CORRECT what is already built (workflow step 8)

> **Build order and names: `plan/Plan.md` (D91, 14 Dec 2026; re-planned 16 Dec 2026 as a queue Jay drives plus dated gates, D104).** This file is now the detailed spec per gap ID; its batch names are old names (mapping: `plan/Plan.md` section 5). B7-1 (RU-1) and B7-3 (RU-3) are re-scoped by D106 (`plan/Gaps_list.md` section 21).

> **28 Dec 2026 (D213-D227):** the reader times, the Nifty 500 and the quality lists in this file describe the engine of today. The 14 points that change them are in `plan/Plan.md` 3y, the order of work in 3z (D228); the gaps are G383-G400. The site then has fresh data by 09:00 IST on every NSE working day.

**Workflow step 8 (Jay, 13 Dec 2026).** Read `plan/Decision_Register.md` first. This file is the researched build plan
for every gap whose "Goes to" in `plan/Gaps_list.md` section 18.1 is 8 (106 rows) plus the step-8 part of the 5 split
rows (G022, G053, G071, G104, G110), and the new rows found since (G127; G128 and G129 found in this step). Future items
(steps 9-10) are NOT planned here; they go to `plan/Future_development.md`. **Nothing here is built before step 13**
(CLAUDE.md, D48); step 13 builds this file batch by batch, in this order, one batch at a time. All times IST.

* **Checked on:** `main` `f095e35` (13 Dec 2026). Fresh clone on that commit: `python -m pytest -q` -> `2160 passed, 2
  skipped in 368.74s (0:06:08)`; `python engine/run_daily.py --dry-run` -> `PASS ... schema 2.1: 29 actions, 5 red
  flags, contract OK, todays_list PROVISIONAL: 17 BUY, 3 WATCH, news PARTIAL` (exit 0). Every batch below must keep
  both green and add its own tests.
* **Sources:** `plan/Gaps_list.md` section 18 (how each gap is solved: solution, files, test, size, dependencies,
  interactions - this plan does not repeat the solution text; read the 18.1 row of each gap ID), `plan/Decision_Register.md`
  (incl. I.7 ST7-1..ST7-10, D79, D80, D81), `plan/Audit_report.md`, `plan/Development_Report.md`,
  `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv`, CLAUDE.md; GitHub runs and jobs API (minutes, read 13 Dec 2026).
  `PROJECT_MASTER.md` and `RESEARCH_UPGRADE_SPEC.md` are short since 29 Dec 2026 (D234); their last full texts: `git show c107f56:<file>`.
* **How it was made (skills):** superpowers:writing-plans (this plan); india-quant-engine (engine rows),
  india-wealth-dashboard (website rows); file:line checks on `main` by the lead; superpowers:verification-before-completion
  and one independent verifier agent (section 12) before the merge. Firecrawl not used (D34). No engine code changed.

## 0. Global constraints (every batch; each is a decided rule)

* No order execution, ever; order tickets only; no broker logins or keys (AD8, CLAUDE.md rule 1).
* Never fabricate Indian financial numbers; costs and tax only from `engine/config/costs_tax.json`; every number has a
  source and date; missing data shows as missing (rule 2). Unverified facts stay unreviewed (e.g. the TATAMOTORS / TMPV
  68.85 / 31.15 cost split stays NOT VERIFIED until the company's own letter is read - 18.5).
* Allowed sources only (rule 3, AD10, AD13, D32, D80); NSE only; no `www.nseindia.com/api/`; no paid API, no paid data,
  no new spending, no AI key, no service account, no Firecrawl (rule 4, D34, D81).
* Privacy: holdings and profile only in the browser; newspaper PDFs and page text never stored; OCR text deleted with the
  PDFs (rule 5, ST7-2).
* One Claude scheduled task only (the 09:30 reader); Claude creates no other scheduled task (rule 7, D53). The reader
  prompt is changed ONCE, at the end (D53, batch B7).
* Weekday quiet window 09:15-11:15 IST (until the weekday after GR-4, D74 as amended 16 Dec 2026): no build session, no PR merge and no workflow dispatch in it (D74 says "no heavy build work"; this plan reads it more strictly; the one exception, G091's planted failure, is choice #17).
* Build process (AD16, rule 9, D58): one coding session at a time; one sub-agent per branch, parallel only on separate
  files; Claude reviews every diff; the failing test is written and run FIRST (superpowers:test-driven-development);
  merge only when a FRESH clone passes `python -m pytest -q` and `python engine/run_daily.py --dry-run` (validator PASS
  line, schema 2.1) and GitHub checks are green; paste the exact last lines; report to Jay in a short table.
* After every 2 batches an independent audit of everything built so far; critical / high findings fixed before the next
  batch (D46) - slots A1-A4 below.
* GitHub Actions money stays Rs 0 (D81): no batch may assume minutes beyond the free allowance (section 3).
* Any new gap found at any time gets a NEW row in `plan/Gaps_list.md` (next free ID, now G130), linked to its register row
  and a new audit ID, in the same PR (Jay's standing rule, 13 Dec 2026).
* Docs: no new `.md` file; Jay's branch deletions are listed after each merge (D59: refused from the cloud session).

## 1. Summary

| Batch | What it fixes (plain words) | Gap rows | Size | Code PRs | Est. Actions minutes | Waits for |
|---|---|---|---|---|---|---|
| B0a | Keep-alive items that expire before step 13 (NOT done here - Jay's word needed) | 2 open (G052, G054 IIMA) + G116 done part | S + L | 0-2 | ~25 per PR, after the reset | Jay's word (#15 rest) |
| B0b | Routine dispatches and records (D59) | 5 (G020, G086, G066 closed, G092 Jay part done, G105) | S | 0 | ~2 per dispatch | - |
| **B1** | **The two critical issues (D79): no false SELL from an unadjusted demerger; no CONFIRMED red flag from a scanned page** | **3 (G001, G002 phase 1, G125)** | **M** | **2** | **~70** | - |
| B2 | Daily chain and sell-rule correctness; CI minutes cut first | 15 + G116 rest, G128, G092 code; Step 12: + G117, G101, G134, G140 (gate), G141 | M | 4 | ~117 | #4 (exit half of G033 only) |
| A1 | Independent audit of B1 + B2 (D46) | - | - | 0-1 | ~25 | - |
| B3 | News and filings correctness | 14 (+ G124 done); Step 12: + G138 | M | 3 | ~90 | #1 (G012 after 6 Jan, G027 final words) |
| B4 | Scorecard, planner, website wrong builds | 12 | M-L | 3 | ~90 | - |
| A2 | Independent audit of B1-B4 | - | - | 0-1 | ~25 | - |
| B5 | Money, backtest and data repair | 24; Step 12: + G142, G140 (factor rows) | L | 5 | ~160 | #3 (adoption only), #6, #7 |
| B6 | Operations, CI and hygiene | 17 (G066, G122 closed; G092 code moved to B2) + G127, G129; Step 12: - G117, G101 (to B2-1), + G135 | M-L | 5 | ~155 | - |
| A3 | Independent audit of B1-B6 | - | - | 0-1 | ~25 | - |
| B7 | PDF splitter, OCR and the one-time reader change | 12 | L | 3 | ~85 | #1 (G013, G119 runner route) |
| B8 | Proof (Z.1 rehearsal) and records | 12 + G110; Step 12: + G136, G137, G005 5-weekday proof | M | 3 | ~85 | #8, #9, #17; Jay's broker header |
| A4 | Independent audit of everything (closes step 13) | - | - | 0-1 | ~25 | - |
| **Total** | | **106 + 5 split + G127-G129 + G134-G138, G140-G142 (step 12)** | | **~28** | **~1,060** | |

Gap counts follow `plan/Gaps_list.md` 18.2; a row split across two batches is counted in both. The full mapping is
section 11 (G110 coverage table).

## 2. Open choices for Jay (listed once; each batch is planned to work whichever option he picks)

**Answered 13 Dec 2026 (register D82): Jay accepted every recommendation below (with the `plan/Gaps_list.md` 18.4 "Step 12" changes); each batch builds the recommended option. Later choices follow D83; no completion dates, build as soon as possible (D84).**

Facts and options: `plan/Gaps_list.md` 18.4. Recommendations unchanged from step 7 unless marked.

| # | Choice | Recommendation | What waits on it |
|---|---|---|---|
| 1 | Free NSE-filings route after 6 Jan (R.1b) | **(a)** runner fetches the 6 NSE feeds + deterministic builder [High that it works today; Medium that NSE keeps allowing runners] | B7-2 (G013, G119 evening / 23:40 fetch); G012's after-6-Jan switch and G027's final words (B3 builds the dated switch so either answer is one config line); G109 CSV wording (B8). If decided by step 12, the `filingsLate` timer trigger rides in B6-2 so Jay re-pastes the timer only once. |
| 2 | Newspaper layer after 6 Jan at Rs 0 (R.4) | **(c)** papers MISSING after 6 Jan, with G015 web facts and #1 (a) keeping news alive [High] | Nothing in step 8 (`reader_expected` 2027-01-05 already built); G014 is step 9-10; G109 CSV wording (B8). |
| 3 | Quality score for overlapping index lists (G036) | Run the comparison first; adopt (b) or (c) only if not worse on post-tax CAGR and drawdown [Medium] | Only the adoption (step 12 / F2). The comparison run itself is in B5 and works for any answer. **Step 12:** decide on method (a stock in one of two overlapping lists should not score below a one-list stock); the B5-2 run is only a no-harm check (post-tax CAGR, drawdown, turnover, tax, sector mix not materially worse) - recommendation (b) if no material harm. |
| 4 | Held stock with INSUFFICIENT_DATA at the weekly check (G033) | **(a)** WATCH DATA only + "review by hand" text after 4 weekly checks [Medium] | The exit half of G033 in B2-3. B2-3 always builds the WATCH DATA row and the weekly counter; option (b) adds one guarded branch (never for demerger / residual gates or a systemic outage). |
| 6 | Dividend reconciliation (G064) | **(b')** band on every run + one-time exact check of the 6 stock-years [High on facts] | B5-3's fixture test; with (a) the test is not added. |
| 7 | Research variants on the paper clock (G053) | Approve the five proposed variants before the clock's first quarterly look [Medium] | B5-3 registration in `paper_clock.json`; the stale "at most 2" note is fixed either way. **Step 12:** variant 5 proposed as D44 family 5 (Alpha + Low-Vol 30 price-only) instead of "quality any-list", so no variant depends on #3; registration stays in B5-3. |
| 8 | Close V019 and V071 (G104, G111) | **(a)** close both [High] | B8-3 CSV rows. |
| 9 | V022 hourly refresh; V028 / V029 studies (G104) | V022 **(b)** cut now - with D81's December pause there is no minutes headroom; V028 / V029 **(a)** desk study [Medium] (**updated 13 Dec 2026, D81**: 18.4 said "revisit only if G116 leaves 40% headroom") | B8-3 CSV rows; the study is step 9-10. |
| 10 | Page numbers on newspaper facts (G113) | **(c)** p.N key + optional printed page [Medium] | Nothing in step 8 (G113 is step 9-10). |
| 11 | Research items Claude rejected (G054) | As listed in 18.4 #11 [Medium] | Nothing in step 8 except the IIMA download (B0a). |
| 12 | Extra NSE MCP tools (G114) | **(b)** display-only index P/E and market mood; delivery quantity as a research variant [Medium] | Nothing in step 8 (G114 is step 9-10). |
| 14 | Later, once numbers exist (R2, R3, R4, R8, D44, D70) | Not answerable today | Nothing in step 8. |
| 15 rest | Keep-alive before step 13: G052 renewals (by 31 Dec), G054 IIMA download (before 6 Jan) | **Yes to both**, done right after the minutes reset (about 1 Jan) - see B0a [High on the dates] (**updated 13 Dec 2026, D81**: 18.4 said "(a) allow now"; Actions are paused from about 17-18 Dec, so a PR could not get green checks before the reset) | B0a only. **Step 12:** G052 branch ready by 31 Dec, merged 1 Jan before 09:15 IST; IIMA download in a Claude session on Jay's yes (no minutes). |
| **17** | **NEW (step 8): G091's planted failure (proves the red banner + automatic retry live) must run at about 09:20 on a Z.1 day, before the reader's dispatch - inside the 09:15-11:15 IST quiet window (D74). Planting it after a successful morning run would leave a red banner all day.** | **(b)** Jay presses "Run workflow" himself on the GitHub Actions page (daily-run, mode morning, trigger manual, `simulate_failure` on) at about 09:20 on one Z.1 day - a GitHub run, no Claude usage in the window. Other options: (a) Claude dispatches it once inside the window; (c) no live proof, unit test only. [Medium] | The live part of G091 in B8 (the code and its test are built either way). |

**Step 12 (13 Dec 2026):** #1 now has its G133 fact (NSE's RSS page: 23 feeds, no feed-specific terms; the site Terms of Use apply); #2 gains option (f) and #19 option (c); new #20 (F1-1 in step 13?) - all in `plan/Gaps_list.md` 18.4 "Step 12" and `plan/Future_development.md` section 2. #9, #10, #12: the review's alternatives were rejected; recommendations unchanged.

## 3. GitHub Actions minutes (D81) - the budget every batch is planned against

**Facts (GitHub runs and jobs API, read 13 Dec 2026; each job rounded up to a whole minute, GitHub's billing rule):**

* Since 5 Dec the repo used about 1,780 job-minutes (re-runs included): `ci` about 1,270 (on pull requests about 725,
  on pushes to main 544); the four verify-only workflows that also run on matching pull requests 248 (market-data 175,
  redflag-probe 32, fundamentals-probe 24, news-reader 17); the daily chain (market-data, daily-run, health-check) about
  170-175 incl. setup dispatches; the rest probes. [High - computed from every run's jobs; checked by the verifier]
* One code PR today costs about 23 minutes: the PR run 12 (changes 1, test 9, website 1, live-check 1; run 49032203235)
  plus the push-to-main run 11 (changes 1, test 8, website 1, log 1; run 49033168399). Each extra push to an open PR
  costs about 12 more. A docs-only PR costs about 1 (run 49036092867: only the `changes` job), about 2 with its push-to-main
  run. [High]
* The daily chain needs about 12-15 minutes a weekday, about 300 a month with the Saturday jobs. [Medium - from 8 days]
* The free allowance is $12 a month (about 2,000 Linux minutes at $0.006); $10.51 was used by 12 Dec (D81), so Actions
  stop about 17-18 Dec until the reset about 1 Jan.

**What this means for step 13:**

* Step 13 starts only after steps 9-12, so in practice after the reset (about 1 Jan). No build PR is planned in December.
* Fresh-clone checks run in the Claude session (no Actions minutes). A PR branch is pushed only after the local fresh-clone
  checks pass, so each PR normally runs CI once (ST8-3).
* The first PR of B2 (B2-1) cuts the push-to-main repeat test run and cancels superseded verify-only PR runs (G116 rest,
  G128): a code PR then costs about 14 instead of 23 (PR run 12 + push run about 2). It is not put before B1 because D79
  makes B1 the first batch.
* Expected total for step 13: about 1,000 minutes (section 1) + about 300 a month for the daily chain. This fits one
  month's allowance with about 700 to spare only if nothing is re-run; spread over two months it is comfortable. From B2
  on, the month-to-date minutes line in every health record (G092) shows the figure; at 75% of $12 the next batch waits
  for the reset rather than risk pausing the daily list.
* Per-batch minutes = code PRs x 14 (x 23 before B2-1) + one fix push per PR (x 12) + the verify-only workflows its
  paths trigger (market-data about 5, redflag-probe about 2, news-reader about 1) + named dispatches.

## 4. What every batch does the same way (acceptance checks)

1. Read the register and this file; take every design choice from the register; ask Jay only for the open choices of
   section 2, spending, anything irreversible or a change to a rule he decided (AD16, rule 8).
2. For each gap: write the test named in the batch table FIRST, run it, paste the failing output (a lock-in test for
   code that already works is marked "lock-in"), then build the fix, then run it green
   (superpowers:test-driven-development).
3. One sub-agent per branch, separate files only, as the batch's PR split says; Claude reviews every diff
   (superpowers:subagent-driven-development, superpowers:requesting-code-review).
4. **Acceptance (every PR):** a FRESH clone of the PR branch passes `python -m pytest -q` (count = previous count + the
   new tests, 0 failed) and `python engine/run_daily.py --dry-run` (the validator PASS line, schema 2.1); for a website
   PR also `node --test website/tests/test_wealth_core.mjs` and the CI website job; GitHub checks green (`ci`: changes,
   test, website, live-check, plus any verify-only workflow its paths trigger). Paste the exact last lines
   (superpowers:verification-before-completion). Merge under Jay's standing yes (D59), outside 09:15-11:15 IST.
5. An additive `latest.json` field changes `website/data/contract_latest_2_1.json` and the validator in the SAME PR as the
   code that writes it (G016, G031, G035, G047, G060, G063, G070, G073, G074, G080), so no run can emit a field or rule
   code the contract does not know yet.
6. Update the register rows the batch names (status and evidence: test name, PR, run id) and the gap rows'
   status in `plan/Gaps_list.md` in the same PR; a new gap gets a new row (G130 onwards) and a new audit ID.
7. After the merge: list the merged branches for Jay to delete in his laptop Chrome (D59); report in a short table
   (gaps closed, tests added, pytest count, minutes used); wait for Jay's "go" before the next batch.
8. **Rollback (every PR):** each PR is one squash commit on `main`; `git revert <sha>` restores the previous behaviour.
   Data branches (`market-data`, `paper-ledger`, `news-facts`, `filings-facts`, `daily-log`) are never rewritten by a
   correction PR; a data-branch clean-up is a normal commit, restorable from history.

## 5. Batch B0a - keep-alive items that need Jay's word (listed, NOT done in step 8)

**Goal:** items with an outside date that would expire before step 13. D80 allowed two of them early (both done); the
rest still need Jay's word (#15 rest).

| Gap | Item | Date | Plan once Jay says yes | Minutes |
|---|---|---|---|---|
| G116 | CI minutes cut | done in part (D80, 13 Dec 2026: docs-only PRs skip the heavy jobs) | The rest (skip the repeat test on the push to main; light jobs on `ubuntu-slim`) is PR B2-1 (ST8-1); the minutes line moves to B2-2 (G092). | - |
| G052 | 2027 NSE holiday list and Jan-Mar 2027 PPF rate | by 31 Dec (neither published on 12 Dec) | Add both as dated, sourced entries the day each is published (`engine/config/nse_holidays.json`; `engine/config/costs_tax.json` new `ppf_rate` entry 2027-01-01..2027-03-31, status VERIFIED with the circular / office-memorandum URL). Test: `HOLIDAY_LIST_MISSING_2027` note gone (existing `calendar.holiday_list_note` test); health not red on 5 Jan. One small config PR. Actions are paused from about 17-18 Dec, so the PR merges right after the reset (about 1 Jan) - before the first 2027 run, since the daily chain is paused too. If either source is still unpublished then, the existing MISSING note stays (honest) and the entry follows the day it appears. | ~25 |
| G054 | One-time IIMA factor-data download | before 6 Jan (D45 "during the paid cycle") | In a Claude session: read IIMA's terms first; if they allow it, fetch once and keep a dated file under `engine/config/research/` with source and date (no engine code). Committed after the reset with the G052 PR (one CI run for both). If the terms forbid it: record "not allowed" on the register (D45 note). | shared with G052 |

**Step 12 changes (13 Dec 2026, review decided in `plan/Gaps_list.md` 18.7; they replace the text above where the two differ):**
* **G052 (#15):** the config branch is prepared and fresh-clone tested in a Claude session by 31 Dec (each entry added the day DEA / NSE publish it) and merged on 1 Jan as soon as Actions run again, before 09:15 IST, so no 2027 run sees an expired `ppf_rate` (an expired constant turns health red, `engine/ops/health_report.py:332-334`). The exact reset hour is not verified (D81: "about 1 Jan").
* **G054 (#15):** the IIMA download (terms read first) runs in a Claude session as soon as Jay says yes - it needs no Actions minutes; only its commit waits for the reset.
* **Built 13 Dec 2026 (step 13 B0a):** G054 IIMA download DONE - terms read (data page + FAQ: no licence or redistribution terms, citation asked); the cloud workspace cannot reach faculty.iima.ac.in (proxy 403), so the three survivorship-bias-adjusted files of release 2025-12 were fetched in Jay's PC browser, checked against the SHA-256 of IIMA's own response and committed on branch `b0a-iima-factor-data` (`engine/config/research/iima_four_factors_2025-12/` + `manifest.json`, test `engine/tests/test_research_iima_data.py`); PR after the minutes reset (92% of $12 used, ST8-3 75% guard). G052: neither the NSE 2027 holiday circular nor the DEA Jan-Mar 2027 small-savings memorandum is published (checked 13 Dec 2026); each entry is added the day it appears.

## 6. Batch B0b - routine dispatches and records (no new yes needed, D59)

**Goal:** keep the daily data fresh until the pause, without code.

| Gap | Action | When | Status / minutes |
|---|---|---|---|
| G020 | `filings_headline_probe.yml` runs by its own weekday cron (17:43 IST); hand-dispatch only a weekday whose cron did not arrive, outside 09:15-11:15 IST. 5 weekday runs are needed; 11 Dec counts; 14, 15 and 16 Dec can run before the pause, so 4 is the likely total. With 4, the comparison (B3) is run on 4 days and says so; the probe ends 24 Dec by its own date guard. | 14-17 Dec | ~2 per run |
| G086 | One `benchmarks-weekly` dispatch before 17 Dec (TRIs end 2026-12-08; stale from about 17-18 Dec). The chaining to the weekly run is B6-5. | before 17 Dec | ~2 |
| G066 | **Closed 13 Dec 2026** (the weekly algo-stats job ran on its own and committed fresh statistics). No dispatch. | - | 0 |
| G092 | Jay's billing check: **done 13 Dec 2026** (D81: no card, $10.51 / $12 used). The code part (minutes line) is B2-2. | - | 0 |
| G105 | The Batch R report = section 2 #1 and #2 of this file plus 18.4. R.5 closes when Jay answers #1 and #2. | with this report | 0 |

**Step 12 changes (13 Dec 2026, review decided in `plan/Gaps_list.md` 18.7; they replace the text above where the two differ):**
* **G085 (observe only, no new yes needed):** Mon 14 Dec - record the timer-started run ids (market-data and daily-run gate logs showing `TRIGGER: timer`) before the pause; this proves the current triggers. B6-2's own proof is the run titles of the first 2 weekdays after Jay's re-paste.
* **Built 13 Dec 2026 (step 13 B0b):** G009 fact-finding done (run page read; records corrected). G086's dispatch NOT sent: the first benchmarks-weekly run failed on a code bug (new gap G143) - fix on branch `b0b-benchmarks-optional-fix` (fresh-clone checked); Claude held the PR for the reset (75% guard, ST8-3), Jay overruled it the same day, so the PR, merge and G086 dispatch are done in B0b: PR #87 merged 14:24 IST; dispatch run 49089630081 green, commit `20da745` (TRIs to 2026-12-11). G020 probe runs 14-16 Dec and the G085 run-id record on Mon 14 Dec are left to their weekday crons / the next session (outside 09:15-11:15 IST).
* The review's B0b point is REJECTED: 4 probe runs (11, 14, 15, 16 Dec), G066 closed and the G086 dispatch before 17 Dec are already here; only the 18.1 G020 text was stale (synced in 18.1).

## 7. Build batches B1-B8

### B1 - the two critical issues (D79), built first in step 13

**Goal (plain words):** (1) a stock whose demerger is not yet adjusted can never be ranked on the false price fall, and
a held one never gets a rank-exit or algo-stop SELL from it - only WATCH DATA - in the engine, its Python verdict mirror,
the browser and the backtest's ranking; (2) a newspaper red flag read only from a scanned page (or with no copy check at
all) stays SUSPECTED: it blocks buys, never forces a sale, never counts as a hard event or toward "two papers".
Register: ST7-1, ST7-2. Audit issues AR-E01, AR-N01 (critical) close with this batch.

**Code on `main` (checked 13 Dec 2026):** the flag is added but the stock stays ranked - `engine/decision/prices.py:292-295`;
the weekly rank exit runs before the demerger WATCH branch - `engine/decision/rules.py:275-297` (SELL D22a at `:291`), the
WATCH branch at `:298-310` still says "the weekly rank exit (D22a) still apply" (`:307`); the lock-in test of the bug -
`engine/tests/test_audit_b1_engine.py:306-312` (`test_code03_confirmed_flag_and_weekly_rank_exit_still_sell_across_a_demerger`,
D22a half at `:311-312`); browser `holdingVerdict` - `website/assets/wealth_core.js:1109` (`SELL_RULE_CODES` with
`RANK_EXIT` at `:1041`); Python mirror `todays_list.holding_verdict` - `engine/decision/todays_list.py:1249`; algo open
signals `update_open` - `engine/algo/live.py:207` (called at `:288`); backtest pre-ex exit kept - `engine/backtest.py:1183`
(`demerger_window_exit`). Scanned pages: `engine/news/copycheck.py:87` returns `UNVERIFIABLE_SCANNED`, but
`engine/redflags/news_adapter.py:92-95` does not carry `copy_check.status` and `engine/redflags/rules.py:554-563` decides
"unverified" only from the summary's words, so a scanned item can be hard and CONFIRMED.

| Gap | What changes (files / functions on `main`) | Test written FIRST (file::test - what it asserts; fails on `main` unless marked lock-in) | Size | Register rows to update |
|---|---|---|---|---|
| G001 (B1-1) | `engine/decision/prices.py:290-300` (gate + override lookup); `engine/decision/rules.py:7-9, 274-307` (WATCH DATA in place of D22a; docstring and evidence text); `engine/decision/pipeline.py:489`; `engine/decision/todays_list.py:1182-1186, 1249-1278` (Python verdict mirror); `engine/backtest.py:395, 919` (ranking exclusion while the ex-date is in the lookback; pre-ex exit kept at `:1176-1188`); `website/assets/wealth_core.js:1043, 1080-1114` (incl. texts `:1083, 1099`); `website/data/glossary.json:3924`; `website/data/test_vectors.json`; `engine/ops/health_report.py` (amber after 4 weekly checks); `engine/tests/test_audit_b1_engine.py:308-312` (flip the D22a half to WATCH DATA, keep the D22c half). Phase 2 (`ca_overrides.py`, override rows) = B2-3 (G044). | Fails on main: `engine/tests/test_decision_rules.py::test_unadjusted_demerger_never_gives_rank_exit_sell` - rules-level: held model position, weekly check, watchlist row rank 399 / AVOID passed by the caller, store entry flag DEMERGER_UNADJUSTED 2026-04-30 inside the window -> one WATCH DATA row, no SELL D22a, no ledger SELL order (main emits SELL D22a, as the existing lock-in test `test_audit_b1_engine.py:308-312` proves). Pipeline-level `test_decision_prices.py::test_demerger_in_lookback_is_insufficient_data` (synthetic 253+ bars). JS vector `holding_verdict_demerger_rank_exit` (RANK_EXIT + flag -> WATCH), which must also pass the Python mirror test `test_audit_b5_todays_list.py:576-596`. Backtest: `test_backtest.py::test_unadjusted_demerger_still_exits_before_ex_date`. Phase 2: `test_audit_b3_store.py::test_demerger_price_factor_row_adjusts_series`. | M | AB1-5, W3a-2 (note), Dec16, D22a (note), D79; new ST7-1 |
| G002 (B1-2) | `engine/redflags/news_adapter.py:93`; `engine/redflags/rules.py:540-566` (+ `level_for` 673-690 unchanged logic, new unverified reason). Phase 2 (OCR) = B7-1. | Fails on main: `engine/tests/test_redflags_rules.py::test_scanned_page_hard_event_stays_suspected` - one FE item, resolved symbol, hard-event keywords in the summary, `copy_check.status` UNVERIFIABLE_SCANNED -> level SUSPECTED, hard False (main: CONFIRMED, 'hard event reported by FE'); `::test_scanned_plus_text_paper_is_one_paper` (FE scanned + ET text on the same event -> one paper). Phase 2: `test_news_session_mode.py::test_scanned_page_ocr_text_grounds_fact` with a recorded OCR text fixture. Also `::test_newspaper_item_without_copy_check_is_unverified` (fails on main). | M | D64 (note: OCR in the reader session), D20 (note), AB4-2, D31, D79; new ST7-2 |
| G125 (B1-1) | `engine/algo/live.py:207-238` (`update_open`: the stop is decided there, state set at `:236`; called at `:288`); `website/assets/wealth_core.js:1113-1115`; `engine/decision/todays_list.py:1258-1260`; test vectors (18.1 cites `live.py:280-300`, the call site) | `test_algo.py::test_open_signal_across_unadjusted_demerger_not_stopped` and JS vector `holding_verdict_demerger_algo_stop` (both fail on main) | S | D79, AB1-5 (notes) |

The three test rows above are copied word for word from `plan/Gaps_list.md` 18.1 (verifier-fixed versions). The
phase-2 parts they name (G001 `test_demerger_price_factor_row_adjusts_series`; G002
`test_scanned_page_ocr_text_grounds_fact`) are built in B2 (G044) and B7 (G002 phase 2).

* **Order inside the batch:** write all B1 tests, run them, paste the failures; then fix. B1-2 must merge before B3's
  resolver change (G018): once outside names resolve, scanned FE flags would reach live symbols (18.3).
* **Acceptance:** section 4, plus: the JS vectors `holding_verdict_demerger_rank_exit` and
  `holding_verdict_demerger_algo_stop` pass in node AND in the Python mirror test (`test_audit_b5_todays_list.py:576-596`);
  the flipped lock-in test keeps its D22c half (a CONFIRMED red flag still sells across a demerger); dry run PASS 2.1.
* **Size:** M (G001 M, G002 phase 1 M, G125 S).
* **Risks / rollback:** removing flagged stocks from the percentile pool shifts other stocks' percentiles slightly
  (intended - their false momentum no longer distorts the pool); the live file today flags HINDUNILVR, HEGAM and VEDL. The
  backtest keeps its pre-ex exit, so no verdict number moves until the B5 re-run. Rollback: revert the PR(s).
* **Register rows to update:** ST7-1, ST7-2 (NOT DONE -> PARTIAL: phase 1 built; DONE after B2 G044 / B7 OCR), D79 (evidence:
  both reproducing tests), AB1-5, W3a-2, Dec16, D22a, D64, D20, AB4-2, D31 (notes); `plan/Audit_report.md` AR-E01, AR-N01
  -> section 9 (closed, with test names).
* **Skills:** india-quant-engine (engine, backtest, algo), india-wealth-dashboard (`wealth_core.js`, vectors, glossary),
  superpowers:test-driven-development, superpowers:subagent-driven-development.
* **PR split (one sub-agent per branch, separate files):**
  * **B1-1 `fix/b1-demerger-fail-closed`** (G001 phase 1 + G125): `engine/decision/prices.py`, `rules.py`, `pipeline.py`,
    `todays_list.py`, `engine/backtest.py`, `engine/algo/live.py`, `engine/ops/health_report.py`,
    `website/assets/wealth_core.js`, `website/data/glossary.json`, `website/data/test_vectors.json` and their tests. One
    sub-agent, because the browser verdict and its Python mirror must change together.
  * **B1-2 `fix/b1-scanned-pages-suspected`** (G002 phase 1): `engine/redflags/news_adapter.py`,
    `engine/redflags/rules.py`, `engine/tests/test_redflags_rules.py`. Parallel with B1-1 (no shared file); its path
    also triggers the verify-only redflag-probe on the PR.
* **Minutes:** 2 PRs x 23 + 2 fix pushes x 12 + redflag-probe 2 = about 70.

**Step 12 changes (13 Dec 2026, review decided in `plan/Gaps_list.md` 18.7; they replace the text above where the two differ):**
* **G001 (B1-1) extra tests:** `engine/tests/test_wp17_pipeline.py::test_pipeline_run_demerger_end_to_end` (store -> scoring -> rules -> todays_list -> validator: no SELL D22a / D22b, WATCH DATA) and lock-in `engine/tests/test_decision_rules.py::test_post_ex_entry_still_gets_stop_loss` (a position bought after the ex-date keeps its D22b check). The review's "paper ledger books a false -62.6% stop" is REJECTED: `position_marks` uses the adjusted entry open (`engine/decision/rules.py:48-63`), so a factor row moves entry and closes together.
* **G002 (B1-2) extra:** `engine/news/session_mode.py` `finalize` marks a PDF paper whose pages mostly have no text layer and no OCR PARTIAL with reason `SCANNED_NO_TEXT_LAYER`, never READ (12 Dec: FE READ 20/20 with 81 of 82 items UNVERIFIABLE_SCANNED); tests `engine/tests/test_news_session_mode.py::test_scanned_paper_without_ocr_is_not_read` and `engine/tests/test_redflags_rules.py::test_unresolved_scanned_item_would_be_level_suspected`. B1-2's files gain `engine/news/session_mode.py` and `engine/tests/test_news_session_mode.py` (still no file shared with B1-1).
* **Merged 14 Dec 2026 (D86):** #91 B1-2 `dd9d301`, #92 B1-1 `c10066d`; checked in audit A1 (both planted cases stay closed in the engine; browser path AR-E16 open).
* **Built 13 Dec 2026 (step 13 B1):** B1-1 on `fix/b1-demerger-fail-closed` (commit 49b2c5d) - G001 phase 1 + G125: 13 pytest and 5 node tests failed first (lock-in: `test_post_ex_entry_still_gets_stop_loss`, `test_unadjusted_demerger_still_exits_before_ex_date`); design choices taken: algo state `DEMERGER_UNADJUSTED` added to the contract's `open_signals.state` list (STOPPED / EXITED would read as a sale); the browser alert `DEMERGER_CHECK` with `rank_only: true` when every ex-date is on or before the buy date (rank and algo exits off, stop-loss and trim on); health amber counts the model portfolio (the engine cannot see Jay's holdings). B1-2 on `fix/b1-scanned-pages-suspected` (commit 2bc680b) - G002 phase 1: 11 tests failed first; grounded = copy check PASS / TRIMMED (`GROUNDED_COPY_STATUSES`, B7 adds OCR_PASS); "mostly scanned" = more than half of a paper's PDF pages (`news_reader.json` `session.scanned_partial_above_share` 0.5); `engine/news/schema.json` gains reason `SCANNED_NO_TEXT_LAYER`. Both branches pass fresh-clone checks (pasted in the B1 report). Actions minutes at about 92% of $12 (ST8-3 75% guard), so both PRs open after the reset; B1-2 merges first.

### B2 - daily chain and sell-rule correctness (CI minutes first)

**Goal:** cut the CI minutes before the bigger batches (ST8-1); stop weekend runs from replacing Friday's list (D62);
make the health check fail closed; never skip buys or rank exits silently; the shared unadjusted-event gate for residual
flags; the demerger CURE (reviewed price-factor rows for VEDL, HEGAM, HINDUNILVR); the paper NAV never hit by an unadjusted
demerger; Saturday's newspaper edition used; duplicate-order note; the session id in `runs.log`.

| Gap | What changes (files / functions on `main`) | Test written FIRST (file::test - what it asserts; fails on `main` unless marked lock-in) | Size | Register rows to update |
|---|---|---|---|---|
| G116 (B2-1) | `.github/workflows/ci.yml`: on a push to main, job `changes` skips `test` / `website` only when a green `ci` pull_request run tested exactly the pushed tree (tree hash recorded by that run and read back through the Actions API; anything unknown = run everything, fail safe); `changes` and `log` on `ubuntu-slim`; on such a push the `log` job copies the PR run's pytest and dry-run tail into ci-log (needs `actions: read`), so ci-log keeps the test evidence G117 / G101 rely on. (The docs-only part is done, D80.) | NEW test (the 18.1 name `test_ci_paths.py::...` was never built; D80 built `test_audit_b3_workflows.py::test_ci_skips_heavy_jobs_for_documents_only_changes_g116`): `engine/tests/test_audit_b3_workflows.py::test_push_to_main_skips_tests_already_run_on_the_pr_tree_g116` - plain-text read of `ci.yml`: the push-run skip needs the recorded-tree match; a pull_request run never skips; on a skipped push the `log` job copies the PR run's pytest / dry-run tail into ci-log; `changes` / `log` on `ubuntu-slim` (fails on main). | S | G116 rest; D37, D81 (notes); ST8-1 |
| G128 (B2-1) | `.github/workflows/redflag_probe.yml`, `fundamentals_probe.yml` (a pull_request run cancels its superseded run; schedule / dispatch runs keep `cancel-in-progress: false` so the cumulative logs never race), `news_reader.yml` (same, new group); market-data already does this (`market_data.yml:91-93`). | `engine/tests/test_audit_b3_workflows.py::test_pr_verify_workflows_cancel_superseded_runs_g128` - the four verify-only workflows cancel a superseded pull_request run and never a run on main (fails on main for redflag-probe, fundamentals-probe, news-reader). | S | D81, D37, PLAN-C3-1 (notes); AR-O25 |
| G029 (B2-2) | `engine/ops/schedule_guard.py:332-347` (`publish_check(mode, now, holidays, live_status=None, live_close=None)`), `.github/workflows/daily_run.yml` commit step passes the live file's `todays_list.status` / data date. | flip `engine/tests/test_audit_b_f2_ops.py:95` (Sat 11:30 evening) to `False`; add Fri 19:30 evening -> False, Sun 10:05 morning -> False, Mon 15:31 evening -> True, evening with same close as a live FINAL -> False. | S | D62 -> DONE after the test + one real weekend; S10 note; AUD-B-04 note (weekend extension). |
| G095 (B2-2) | `engine/ops/schedule_guard.py:339-340` (use `market_hours_now`). | `test_audit_b_f2_ops.py::test_morning_commit_after_close_or_on_saturday_keeps_list` (2026-12-14 19:00 and 2026-12-12 10:05 -> publish False; fails on main: True). | S | AUD-B-04 note. |
| G099 (B2-2) | `.github/workflows/daily_run.yml:21-23, 61` (18.1 also named `:302`, an unrelated AUD-A-03 notice - not changed). | `test_batch_o_timer.py` text assert: `"skips if a weekly run succeeded today" not in DAILY` (fails on main). | S | AUD-B-07 note. |
| G087 (B2-2) | `engine/ops/health_report.py:391` (`... if hdoc.get("status") == "ok" else None`). | `test_audit_b_f2_ops.py::test_unreadable_holiday_list_keeps_missing_morning_red` - monkeypatch `build_latest.load_holidays` -> `{"status":"unreadable"}`, weekday 2026-12-14 11:41, no morning log -> assert an OPERATIONAL `morning_run` problem (fails on main: UNCONFIRMED_SESSION note). | S | AUD-B-05 note "fail-open edge fixed". |
| G088 (B2-2) | `engine/ops/health_report.py` build(): a `previous_session` check using `expected_session_info` and the manifest's `target_session`. | `test_audit_b_f2_ops.py::test_unlisted_year_missing_morning_turns_red_next_day` (2027-01-04 session in store, no morning log, now 2027-01-05 11:41 -> problem; fails on main). | S | AUD-B-05 evidence. |
| G096 (B2-2) | `engine/ops/schedule_guard.py` `mcp_no_session_evidence` (start-time rule; `HOLIDAY_EVIDENCE_FROM` becomes next-day). | `test_audit_b_f2_ops.py::test_same_evening_mcp_lag_is_not_a_holiday` (manifest started 2027-01-04 22:10, target 2027-01-01 -> None; fails on main) and `::test_unlisted_holiday_confirmed_next_evening` (D = 2027-01-04, store target 2027-01-05, no 01-04 bar -> holiday evidence) | S | AUD-B-05 evidence. |
| G092 (B2-2) | `engine/ops/health_report.py` + `.github/workflows/health_check.yml` (`actions: read`; month-to-date minutes from the jobs API, each job rounded up, x $0.006; note at 75% / 90% of $12; incremental cache `actions_minutes/<YYYY-MM>.json` on `daily-log`). Jay's billing check: done (D81). | `engine/tests/test_health_minutes.py::test_month_to_date_minutes_rounds_each_job_up` (new file; fails on main - absent). | S | PLAN-C3-1 -> DONE (D81 check + minutes line); D37 evidence |
| G044 (B2-3) | `engine/universe/ca_overrides.py:22, 35` (EVENTS + checks; price-factor row must match the ex-date open within 0.5%), `engine/universe/store.py` adjust, `engine/config/corporate_action_overrides.json`, `engine/config/symbol_renames.json`, `website/assets/wealth_core.js` cost helper. | `engine/tests/test_b6_renames.py::test_tatamotors_tmpv_join` and `test_audit_b3_store.py::test_demerger_price_factor_row_adjusts_series` (row accepted, adjusted 2025-10-13 close = 660.75 x 0.60537). | M | Dec16 -> PARTIAL->DONE when rows reviewed; AB6-1 note (TMPV joined); W3a-2 note (window not needed for a stock with a reviewed factor). |
| G034 (B2-3) | `engine/decision/prices.py:290-300` (next to the DEMERGER_UNADJUSTED_REVIEW block); `engine/decision/rules.py` WATCH DATA reason; `todays_list` pill DATA = FAIL. | `engine/tests/test_decision_prices.py::test_residual_flag_in_window_blocks_buy` (fixture manifest flag in window -> flag in output, decision not BUY). | S | 6C-S6 -> note "flag read by prices.py". |
| G032 (B2-3) | `engine/decision/rules.py:68-77` (`nav` returns estimated parts), `:310`, `:343`; `engine/decision/pipeline.py` notes. | `engine/tests/test_decision_rules.py::test_unvalued_holding_does_not_silently_skip_buys` - one position with no bars at a weekly check -> either BUY rows present with note, or WATCH DATA + note; main returns neither. | S | D22d, S5 notes -> evidence the test. new ST7-5 |
| G033 (B2-3) | `engine/decision/rules.py:277`; counter from the ledger/clock history. | `test_decision_rules.py::test_insufficient_data_holding_gets_watch_row` - weekly check, held stock decision INSUFFICIENT_DATA -> one WATCH DATA row. | S | D22a note + Jay's answer (new decision row). |
| G126 (B2-3) | `engine/decision/rules.py:68-77` (`nav`); `engine/decision/paper_clock.py:99-112` | `test_b4_paper_clock.py::test_nav_not_hit_by_unadjusted_demerger` (fails on main) | S | B4-4, D39, S9 (notes) |
| G028 (B2-4) | `engine/decision/calendar.py:80-86` (`edition_date(today, available=None)`); `engine/decision/pipeline.py:332` and `engine/decision/synthetic.py:411` pass `newsfeed.available_days(news_dir)`. | `engine/tests/test_decision_news_redflags.py::test_saturday_facts_are_the_edition` - fixture facts dir with 2026-12-11 and 2026-12-12; run at Sat 12 Dec 12:23 -> `newspaper_reader.edition == "2026-12-12"` and the YES Bank flag is present (main gives 2026-12-11). | S | AB5-1 note "edition = newest published edition <= today"; G1 evidence after a real Saturday. |
| G038 (B2-4) | `engine/decision/pipeline.py:576-582`. | `engine/tests/test_audit_b3_ledger.py::test_rerun_note_says_already_recorded` (ledger holds the same order_id -> note contains "already recorded"). | S | S9 note. |
| G024 (B2-4) | `engine/decision/newsfeed.py:183-190`; branch `news-facts` clean-up commit | `test_w6_news_engine.py::test_secrets_missing_day_not_an_edition` (fails on main) | S | D57 evidence |
| G009 (B2-4) | `engine/news/session_mode.py publish` + `engine/news/filings_mode.py publish` (optional `--session` written to runs.log); `plan/Development_Report.md` obs 15 correction. Prompt part (weekend exit unless hand-started) = B7-3. | `test_news_session_mode.py::test_publish_writes_session_id` (fails on main); ops: next weekend has no scheduled reader line | S | D17 note (cron verified; Saturday fire = errored scheduled run, work by another session) |

* **Order:** B2-1 merges first (cheaper CI for everything after). G087 before G088 / G096 (one PR). G044 before G126
  (one PR). B2-4 after B2-3 (both edit `engine/decision/pipeline.py`).
* **G033 and choice #4:** B2-3 builds the always-on part (WATCH DATA "data gap - rank exit not checked (reason)", a
  weekly counter, "review by hand" text after 4 checks) and its tests, including
  `test_demerger_gated_holding_never_rank_exits_after_n_weeks`. Only if Jay picks (b): one more branch "rank exit after N
  weekly checks", never for DEMERGER_UNADJUSTED_REVIEW, CA_RESIDUAL_REVIEW or a systemic outage (stale quality lists),
  with its own test.
* **G044 values:** VEDL 30 Apr 2026 (773.60 -> open 289.50, factor 0.3742) and HINDUNILVR 5 Dec 2025 (2,462.20 -> 2,422.00,
  0.9837) from the NSE official MCP (18.5); HEGAM 7 Sep 2026 is read from its NSE MCP bars and the NSE Indices press
  release in the build session and recorded with source and date. The TATAMOTORS / TMPV cost split stays a separate
  `DEMERGER_COST_SPLIT` row and stays unreviewed until the company letter is read (never invented).
* **Data-branch clean-up (G024):** delete folder `2026-12-07/` on `news-facts` (two files, SECRETS_MISSING; restorable from
  history; D57).
* **Acceptance:** section 4; plus the flipped `test_audit_b_f2_ops.py:95` (Saturday evening list must NOT publish) and
  one real weekend after the merge with Friday's list still live on Monday 09:00 (D62 evidence); the next code PR after
  B2-1 shows a push-to-main run of about 2 minutes (G116 evidence).
* **Size:** M.
* **Risks / rollback:** G029 / G095 are commit-time refusals: a wrong clock rule could block a weekday list - the tests
  cover Mon 15:31 (allowed) and the live FINAL-close rule; rollback by revert. G044 changes stored prices: the store
  checks the factor against the ex-date open within 0.5% and keeps the raw bars; reverting the override row restores the
  old series.
* **Register rows to update:** D62, S10, AUD-B-04, AUD-B-05, AUD-B-07, D17, D22d, S5, ST7-5, D22a (+ Jay's #4 answer), 6C-S6,
  Dec16, AB6-1, W3a-2, B4-4, D39, S9, D57, AB5-1, PLAN-C3-1, D37; new ST8-1 evidence.
* **Skills:** india-quant-engine; india-wealth-dashboard (G044 cost helper only); superpowers:test-driven-development;
  superpowers:dispatching-parallel-agents (B2-1, B2-2, B2-3 in parallel).
* **PR split:**
  * **B2-1 `ci/b2-minutes`** (G116 rest, G128): `.github/workflows/ci.yml` (skip the push-to-main test job when the
    pushed tree equals the tree a green PR run already tested, and then copy that PR run's pytest / dry-run tail into
    ci-log - `actions: read`; `changes` and `log` jobs on `ubuntu-slim`),
    `.github/workflows/redflag_probe.yml`, `fundamentals_probe.yml`, `news_reader.yml` (cancel a superseded PR run; non-PR
    runs stay one at a time); tests in `engine/tests/test_audit_b3_workflows.py`.
  * **B2-2 `fix/b2-schedule-health`** (G029, G095, G099, G087, G088, G096, G092 code): `engine/ops/schedule_guard.py`,
    `engine/ops/health_report.py`, `.github/workflows/daily_run.yml`, `.github/workflows/health_check.yml` (`actions:
    read`); tests `test_audit_b_f2_ops.py`, `test_batch_o_timer.py`, new `test_health_minutes.py`.
  * **B2-3 `fix/b2-demerger-cure-gates`** (G044, G034, G032, G033, G126): `engine/universe/ca_overrides.py`,
    `engine/universe/store.py`, `engine/config/corporate_action_overrides.json`, `engine/config/symbol_renames.json`,
    `engine/decision/prices.py`, `rules.py` (`nav`), `paper_clock.py`, `pipeline.py` (notes), `todays_list.py` (DATA pill),
    `website/assets/wealth_core.js` (cost helper); tests `test_audit_b3_store.py`, `test_b6_renames.py`,
    `test_decision_prices.py`, `test_decision_rules.py`, `test_b4_paper_clock.py`.
  * **B2-4 `fix/b2-edition-notes`** (G028, G038, G024, G009 code): `engine/decision/calendar.py`, `pipeline.py`,
    `synthetic.py`, `newsfeed.py`, `engine/news/session_mode.py` (`publish --session`), `engine/news/filings_mode.py`;
    tests `test_decision_news_redflags.py`, `test_audit_b3_ledger.py`, `test_w6_news_engine.py`,
    `test_news_session_mode.py`; the `plan/Development_Report.md` obs 15 correction rides along (docs).
* **Minutes:** B2-1 23 + 3 x 14 + 4 fix pushes x 12 + market-data verify (B2-3) 5 + news-reader 1 = about 120; about 105 if
  B2-1 merges first and needs no fix push.

**Step 12 changes (13 Dec 2026, review decided in `plan/Gaps_list.md` 18.7; they replace the text above where the two differ):**
* **B2-1 also takes G117 + G101** (moved from B6-1): `ci.yml` installs a pinned `pyyaml`; `engine/tests/test_workflows_parse.py` fails instead of skipping when `CI=true`; `pytest -rs`; CLAUDE.md rule 9 install list updated - so every workflow PR from B2 on runs the 14 workflow-file tests in CI (ST8-1).
* **G116 mechanism (B2-1):** after green tests the PR run uploads a 1-byte artifact `tested-tree-<git rev-parse HEAD^{tree}>` (retention 3 days); the push-to-main run looks it up with `GET /repos/{owner}/{repo}/actions/artifacts?name=...` and skips the test job only if it belongs to a successful `ci` pull_request run; any doubt = run everything. Test asserts both steps. (The runs API's `head_commit.tree_id` is the PR head, not the tested merge tree, so it is not used.)
* **G044 (B2-3):** a `DEMERGER_PRICE_FACTOR` row scales open, high, low and close only - never volume (a separate event path in `engine/universe/store.py` `adjust`, `:208-225`); test adds "pre-ex volume unchanged after the factor row". Non-F&O stocks have no special pre-open session, so their factor uses the normal opening price (ST7-1).
* **G126 (B2-3):** the gated holding is valued at its last pre-ex close INSIDE the portfolio total and the D22d weight base (never excluded); no TRIM on the gated holding itself; `test_nav_not_hit_by_unadjusted_demerger` also asserts another holding's weight = its value / the total including the estimated holding.
* **New G134 (B2-3, with G044):** the engine keeps a row flag `DEMERGER_ADJUSTED <ex-date>` after a factor row clears the demerger flag; the browser keeps stop-loss and trim off for a lot bought before the ex-date, with WATCH "check cost basis", until `holdings.csv` marks the lot's cost basis checked (fail closed). B2-3's files gain `website/assets/wealth_core.js`, `website/data/test_vectors.json`, `website/data/glossary.json`, `website/data/contract_latest_2_1.json`, `engine/decision/latest21.py`.
* **New G140 (B2-3, with G034):** the shared unadjusted-event gate also flags a DIVIDEND or RIGHTS ex-date whose amount (from NSE's corporate-action row, never the price move) is at least the configured share of the T-1 close (default 2%), so stop-loss and peak are not checked across it (WATCH DATA) until a reviewed factor row exists (factor rows in B5).
* **New G141 (B2-3):** while `universe_status` is `changed`, a stock in its `removed` list gets no new BUY (WATCH) until the reviewed config PR.
* **G028 (B2-4):** "weekday" reads "NSE session day": on a session day with no file `edition_date` returns today (news MISSING); on a non-session day the newest edition on or before today; test adds a weekday-holiday case.
* **G009:** the code part (B2-4) depends on nothing; the prompt part rides G021 in B7-3 (the 18.1 cycle is removed).
* **G032:** the review point is REJECTED (an unvalued holding never reaches TRIM: `engine/decision/rules.py:248-251`); a lock-in test `engine/tests/test_decision_rules.py::test_unvalued_holding_is_never_trimmed` is added in B2-3.
* **Minutes:** about +12 for the extra files in B2-1 / B2-3 (no new PR).


**Step 13 B2 build (13 Dec 2026):** built on branches `ci/b2-minutes` (from `main`), `fix/b2-schedule-health`, `fix/b2-demerger-cure-gates` and `fix/b2-edition-notes` (stacked on the unmerged B1 branches, ST13-B2-1), each with its tests written first and a fresh-clone `pytest` + dry-run PASS 2.1; records in `docs/b2-records`. Choices taken under D83: register I.11 (ST13-B2-1..10). New gap G156 (AR-D29) goes to B5. PR order planned for after the reset; merged instead on 14 Dec 2026 under D86 in that order: #91 B1-2, #92 B1-1, #93 B0a, #90 B2-1, #94 B2-2, #95 B2-3, #96 B2-4 (`news-facts` folder 2026-12-07 deleted, `20f3ca1`), #97 docs; checked in audit A1.

### A1 - independent audit after B1 + B2 (D46)

A read-only Claude Code agent that wrote none of B1-B2 audits everything built so far against `plan/Gaps_list.md` 18.1,
the register and the code on `main` (file:line), re-runs the fresh-clone checks and plants the B1 failure cases (an
unadjusted demerger held at a weekly check; a scanned hard-event item) to confirm they stay closed. Critical / high
findings are fixed in one PR before B3; each finding gets an `plan/Audit_report.md` row and, if it is a gap, a new gap row.
Skills: superpowers:requesting-code-review, superpowers:verification-before-completion. Minutes: about 25 (one fix PR).

**Done 14 Dec 2026 (main `bd27eb3`):** fresh-clone `pytest -q` 2278 passed, 2 skipped; dry run PASS schema 2.1; both B1 planted cases stay closed in the engine; new issues AR-E16 (critical: the browser can still give a false SELL when an earlier gate drops the demerger flag), AR-E17 (high), AR-W17, AR-G09 (medium), AR-E18, AR-O28, AR-O29 (low) - gaps G157-G163, fixed in D86 step 2 (one PR, critical / high first); G163 (repo public, D87) is its own step after Jay's confirmation.

**Fixes done 14 Dec 2026 (D86 step 2, #100):** G157 (critical) first, then G158, G159, G160, G161, G162 - one PR, each fix test-first (the new tests failed on `main` ada11fe); ST13-B2-6 re-decided under D83 (read dividend / rights amounts adjusted, unread ones gated for 20 sessions); choices D88-D90. 0 critical / high findings of A1 open. Next: D86 step 3 (PR #89).

### B3 - news and filings correctness

**Goal:** tell quiet feeds from failed ones; keep undated / link-less NSE filings as SUSPECTED instead of rejecting
them; treat the frozen Financial Results feed as a stale source; health red only for real filings faults; prove every
newspaper page was read (marker check) or say PAGES_MISSING / PAGES_UNPROVEN; restart-safe reader stages; resolve
outside names against the full NSE equity list (SpiceJet -> NOT_IN_NSE_EQUITY_LIST); drop the stale Moneycontrol
feeds; correct the false "NSE blocks GitHub" texts; fill industries and themes from official sectoral lists; an analysed
row for every expert-called stock outside the rank band.

| Gap | What changes (files / functions on `main`) | Test written FIRST (file::test - what it asserts; fails on `main` unless marked lock-in) | Size | Register rows to update |
|---|---|---|---|---|
| G124 (B3-1) | **Done 13 Dec 2026 (D80):** `engine/redflags/filings.py` `ALLOWED_HOSTS` has `nsearchives.nseindia.in` and `www.nseindia.in`. | `engine/tests/test_w6_news_engine.py::test_filings_check_accepts_nse_in_hosts_g124` (`:636`, on `main`, green) - verify only. | - | done (D80) |
| G006 (B3-1) | `engine/news/filings_fetch.py:80-100`; `engine/redflags/filings.py` (`FEED_STATES` add quiet/undated, `run_status`, `failed_feeds`); `engine/news/filings_mode.py`; allow an item without its own link to cite the feed URL only if `filings.check_item` gets an explicit `link_kind: feed` (else Encumbrance pledge items can never pass `check` - see new gap G120) | `test_filings_fetch.py::test_valid_rss_all_old_is_quiet_not_failed` and `::test_no_pubdate_feed_uses_seen_set` (both fail on main: lines 86-91 return "failed"); `test_redflags_output.py::test_quiet_feed_status_ok` | M | D30 evidence; D64 item 5 |
| G119 (B3-1) | `engine/news/filings_fetch.py` (seen-set merge). The evening and ~23:40 fetch = B7-2, after Jay's #1 (a). | `test_filings_fetch.py::test_seen_set_merges_evening_and_morning` (fails on main) | S | D30, R.1b (notes) |
| G120 (B3-1) | `engine/redflags/filings.py:79-89` (`check_item`: link_kind, date_kind); `engine/news/filings_fetch.py:88-94` (undated items kept, link extraction) | `test_redflags_output.py::test_undated_feed_item_is_suspected_not_rejected` (fails on main: rejected for no link and no `published_ist`) | S | D30, D20 (notes) |
| G121 (B3-1) | `engine/news/filings_fetch.py`; `engine/redflags/filings.py` (states) | `test_filings_fetch.py::test_frozen_feed_is_stale_source` (fails on main) | S | D30 (note) |
| G012 (B3-1) | `engine/ops/health_report.py:50, 291-294`; `engine/config/nse_filings_feeds.json` (`route_expected` block) | `test_b3_health_report.py::test_filings_partial_is_operational_when_expected` (fails on main: always DEV_GAP) | S | B3-9 note; R.1b evidence |
| G027 (B3-1) | `engine/redflags/filings.py:3, 58-59` (18.1: `:55`, stale); `engine/news/filings_mode.py:4`; `engine/news/filings_fetch.py:16`; `engine/config/nse_filings_feeds.json:2`; `engine/ops/health_report.py:48-49` comment ("reader's cloud network blocks NSE's sites" - also false: the reader reached nsearchives on 10-12 Dec) | `test_redflags_output.py::test_no_false_nse_blocks_text` greps those files for "blocks GitHub"/"blocked from GitHub" (fails on main) | S | AD13 note; P7 evidence |
| G003 (B3-2) | `engine/news/session_mode.py` (`prepare`, `printed_sections`, paper status in `finalize`): the Drive page markers must run 1..last, a hole = `PAGES_MISSING a-b`; `engine/news/output.py` (partial_reasons); `engine/config/news_reader.json` (`completeness` block). The sidecar comparison = B7-1. | `engine/tests/test_news_session_mode.py::test_text_route_marker_hole_is_pages_missing` - text file with markers 1..6 and 9..14 -> paper PARTIAL, reason `PAGES_MISSING 7-8` (fails on main: no such reason). The 18.1 test (markers 1..14 + sidecar pages=20 -> `PAGES_MISSING 15-20`) needs the splitter sidecar and is written in B7-1. | M | D64 note (item 1), D8 evidence when live; D33 note "completeness check added" |
| G007 (B3-2) | Interim rule: `session_mode.py` (reason `PAGES_UNPROVEN` when `printed_page_headers == 0`, plus a section-type count); `output.py`. The PDF route for Mint = B7-1. | `test_news_session_mode.py::test_text_route_no_markers_pages_unproven` (fails on main: no reason recorded) | S | D64 item 2; D33 note |
| G010 (B3-2) | `session_mode.py` (`add-chunk` idempotence, `publish` duplicate guard); prompt (G021) | `test_news_session_mode.py::test_add_chunk_twice_same_result` and `::test_publish_twice_refuses_second` (fail on main: grep "resume"/duplicate guard = 0) | S | D64 item 8 |
| G018 (B3-2 + B3-3) | `engine/news/resolver.py` (new routes), `engine/config/news_reader.json:116` (second master), market-data job step, `engine/news/aliases.csv` (SpiceJet row with source) - resolver, alias row and `news_reader.json` in B3-2; the market-data symbol-master step in B3-3 (the resolver fails closed to UNRESOLVED until the file exists). | `test_news_resolver.py::test_spicejet_gets_not_in_nse_equity_list` (fails on main: UNRESOLVED) and `::test_omaxe_resolves_outside_universe` - both on a FIXTURE symbol list in B3-2 (the real `nse_equity_symbols.csv` comes from B3-3, built in parallel); a listed name resolves, a non-match does not (fails on main). | M | D64 item 6; AB4-4 note |
| G017 (B3-3) | `engine/config/universe/sources.json` (lists), `engine/universe/classify.py`, `engine/config/theme_map.json`, `engine/news/themes.py` | `test_universe_classify.py` (new file)`::test_sectoral_list_fills_industry` (fixture list -> industry filled); coverage file shows industry > 143/500 | M | Dec23 PARTIAL -> DONE when measured |
| G023 (B3-3) | `engine/config/news_feeds.json:29-30`; `probe_sources.yml` (GNEWS_MC_1D) | `test_news_feeds.py::test_config_has_no_stale_feed` (asserts the two dead URLs are gone; fails on main); probe log | S | D32 note |
| G016 (B3-3) | `engine/decision/todays_list.py:363-372, 990-1030`; schema 2.1 optional field (validator); website Today page (later, india-wealth-dashboard) | `test_audit_b5_todays_list.py::test_expert_call_outside_band_gets_row` (fails on main: only `_in_band` rows) | M | D65 PARTIAL evidence |
| G020 (B3 (ops)) | None (ops): after B3-1, run `engine/research/filings_headline_compare.py` on the probe runs (4 or 5 weekdays, B0b) in the Claude session; record recall. | Comparison JSON on `probe-results`; the recall line in section 2 #1 of this file and register R.3. | S | R.3 PARTIAL evidence |

* **Order:** G124 is already done (D80: `engine/redflags/filings.py` `ALLOWED_HOSTS` has the NSE `.in` hosts; test
  `test_filings_check_accepts_nse_in_hosts_g124`) - verify only. G006 first inside B3-1 (G012, G119, G120, G121 build on
  its states). G018 only after B1-2 is on `main` (18.3). G020: the comparison is run in the Claude session after B3-1
  (`engine/research/filings_headline_compare.py` on the `probe-results` runs, no Actions minutes); the recall result is
  recorded in this file's section 2 #1 note and the register R.3 row.
* **G012 and choice #1:** B3-1 builds a dated `route_expected` block in `engine/config/nse_filings_feeds.json`: filings
  OPERATIONAL while the Claude filings step is expected (until 2027-01-05); with #1 (a) the runner-route start date is
  added in B7-2 (one line); with (b) the block ends on 2027-01-05 and the health check shows filings as a DEV_GAP after
  that. G027's texts say "a GitHub runner got HTTP 200 on all six NSE feeds on 11 and 12 Dec 2026; the runner route is
  Jay's decision R.1b" until he answers; B7-2 (or B8-3) puts the final words.
* **G027 test:** the grep normalises whitespace (`filings_fetch.py:16-17` splits "NSE blocks / GitHub" over two lines) and
  also looks for "blocks NSE's sites" (`health_report.py:48`).
* **G018 test data:** B3-2's resolver tests use a fixture symbol list; the real `nse_equity_symbols.csv` arrives with B3-3.
* **Acceptance:** section 4; plus `engine/research/filings_headline_compare.py` output recorded; a real reader run after the
  merge shows per-paper `PAGES_MISSING` / `PAGES_UNPROVEN` reasons where pages are short (D64 items 1, 2 evidence).
* **Size:** M.
* **Risks / rollback:** G018 widens what resolves: a wrong one-word match could attach a red flag to the wrong listed
  company - the route needs name == symbol exactly and the test includes a non-match; red flags from outside the universe
  are SUSPECTED only. G017's new lists must be scope-fixed (`classify.py:12-14`); coverage is measured, not assumed.
* **Register rows to update:** D30, D64 (items 1, 2, 5, 6, 8), D20, B3-9, R.1b, R.3, AB4-4, D33, D8, D32, AD13, P7, Dec23,
  D65.
* **Skills:** india-quant-engine (news, filings, resolver, universe); india-745-morning-digest red-flag rules (they bind the
  reader); superpowers:dispatching-parallel-agents.
* **PR split (all three in parallel, separate files):**
  * **B3-1 `fix/b3-filings`** (G006, G119 seen-set merge, G120, G121, G012, G027): `engine/news/filings_fetch.py`,
    `engine/news/filings_mode.py`, `engine/redflags/filings.py`, `engine/config/nse_filings_feeds.json`,
    `engine/ops/health_report.py`; tests `test_filings_fetch.py`, `test_redflags_output.py`, `test_b3_health_report.py`.
  * **B3-2 `fix/b3-reader-resolver`** (G003 marker check, G007 interim rule, G010, G018 resolver): `engine/news/session_mode.py`,
    `engine/news/output.py`, `engine/news/resolver.py`, `engine/news/aliases.csv`, `engine/config/news_reader.json`; tests
    `test_news_session_mode.py`, `test_news_resolver.py`.
  * **B3-3 `fix/b3-universe-feeds-expert`** (G017, G018 symbol-master step, G023, G016): `engine/config/universe/sources.json`,
    `engine/universe/classify.py` (+ the universe module that writes `engine/config/universe/nse_equity_symbols.csv` from
    `cm_get_equity_stocks`, prefix-paged), `.github/workflows/market_data.yml` (that step), `engine/config/theme_map.json`,
    `engine/news/themes.py`, `engine/config/news_feeds.json`, `.github/workflows/probe_sources.yml`,
    `engine/decision/todays_list.py`, `engine/validate_latest_json.py`; tests `test_universe_classify.py`,
    `test_news_feeds.py`, `test_audit_b5_todays_list.py`.
* **Minutes:** 3 x 14 + 3 fix pushes x 12 + news-reader 2 + redflag-probe 2 + market-data verify 5 + one probe-sources run 2
  + news-reader (B3-3) 1 = about 90.

**Step 12 changes (13 Dec 2026, review decided in `plan/Gaps_list.md` 18.7; they replace the text above where the two differ):**
* **B3-1 adds G138:** `parse_feed` marks a feed `truncated` (note + WARN) when it holds more items than `max_items_per_feed` (2,000); test `engine/tests/test_filings_fetch.py::test_feed_over_cap_is_marked_truncated`. The review's G119 "300-item cap" is REJECTED: 300 is the research probe's cap (`engine/config/filings_headline_probe.json:16`), the fetcher's is 2,000.
* **G003 (B3-2):** a text-route paper with no splitter sidecar also gets reason `PAGES_UNPROVEN` (its last page cannot be proven), never READ, besides the marker-hole check; test `engine/tests/test_news_session_mode.py::test_text_route_without_sidecar_is_pages_unproven`.
* **B3-3 file list adds `website/data/contract_latest_2_1.json`** (section 4 rule 5, `expert_called[]` of G016); the Today-page rendering of `expert_called[]` moves to B4-3; G016 depends on G011 only for the recall count.
* **G018 (B3-3):** a prefix that returns 500 rows is split into two-letter prefixes (recursively) until each reply is under 500; `nse_equity_symbols.csv` keeps `symbol,name,series`; test `engine/tests/test_universe_classify.py::test_symbol_master_splits_full_prefix`. `cm_get_equity_stocks` is a tool of the cm-market endpoint (`mcp.nseindia.in/cmmkt/mcp`), proven from GitHub only in market hours: a probe at the market-data time runs first; if it fails, the master refreshes in the morning run.

### B4 - scorecard, planner and website wrong builds

**Goal:** expert calls priced at the VWAP after publication; hit rates hidden below 20 resolved calls; the rank tilt
scaled to evidence; the D22e profit review as a WATCH row; the factor index funds in the MF list with a name guard; the
planner's satellite = factor index funds until the switch-on rule is met; weights and TRIM per instrument; the trailing
stop over the whole store (peak staircase); live-price limits on Jay's SELL / TRIM tickets; an "i" and a formula for
every control; quality snapshots used only when reviewed.

| Gap | What changes (files / functions on `main`) | Test written FIRST (file::test - what it asserts; fails on `main` unless marked lock-in) | Size | Register rows to update |
|---|---|---|---|---|
| G030 (B4-1) | `engine/decision/scorecard.py:3-4, 30-40, 124` (`entry = vwap(by[entry_day])`, `rules.pricing` text); pipeline passes facts `published_ist`; `website/data/glossary.json:2089`. | `engine/tests/test_decision_rules.py::test_scorecard_entry_is_vwap_after_publication` - bar open 100, traded_value/volume 103, publication 10:03 -> entry 103 on T+1. | S | Dec10 -> DONE; D24 note (scorecard leaves "next open"); PLAN-4 OPS-18 part done. new ST7-3 |
| G031 (B4-1) | `engine/decision/scorecard.py` build() rows; `engine/config/model.json` scorecard; `website/assets/app.js:1216-1217`; contract field additive. | `engine/tests/test_decision_rules.py::test_hit_rate_hidden_below_20_resolved` (19 resolved -> None; 20 -> number); `engine/tests/test_website_v4.py` checks the note renders. | S | R9 -> DONE. |
| G037 (B4-1) | `engine/decision/scorecard.py:135-142` (`rank_tilts`), `model.json` scorecard `step_rule`. | `test_decision_rules.py::test_tilt_scales_with_evidence` (one source at 56% shrunk -> +3; two sources at 60% -> +5, the cap; main gives +5 for both). | S | D18 note "move = evidence step, capped". new ST7-4 |
| G035 (B4-1) | `engine/decision/rules.py:21` + new branch after D22d; `engine/config/model.json`; `website/data/contract_latest_2_1.json` rule enum + `D22e` (additive); `website/assets/app.js:808` prompt text; glossary. | `test_decision_rules.py::test_profit_review_watch_row` (holding +30% in 60 days -> WATCH D22e, no order); node vector in `website/tests/test_wealth_core.mjs`. | M | D22e -> DONE after test. new ST7-8 |
| G071 (B4-1) | Step-8 part: `engine/config/mf_watchlist.csv` (scheme_code,label,tracks,expect; 8 Momentum 30 + 5 Quality 30 direct-growth codes verified in AMFI NAVAll, 18.5); `engine/sources/mf_nav.py` (name guard); `engine/run_daily.py:220` loader; `mf_navs[]` adds `tracks`, `tracking_diff_1y` (contract in B4-2; Planner card in B4-3). The MF review page = F2. | `engine/tests/test_mf_nav.py::test_watchlist_has_factor_funds` (>= 1 row tracking each of the two indices, all `Direct Plan` + `Growth`); `::test_name_mismatch_is_missing` (a code whose NAVAll name lacks the expected index phrase -> nav None, reason NAME_MISMATCH). | S (NAV list) / L (review page) | PLAN-MF NOT DONE -> PARTIAL (NAV list), D66 evidence; G1 note "MF NAVs 14". |
| G123 (B4-1) | `engine/config/mf_watchlist.csv`; `engine/sources/mf_nav.py` | `test_mf_nav.py::test_name_mismatch_is_missing` (fails on main) | S | PLAN-MF, D66 (notes) |
| G070 (B4-2 + B4-3) | `website/assets/wealth_core.js:275-276, 339-355` (`SATELLITE_STAGE_PCT` removed; new bucket; `opts.switchOn`); `website/assets/app.js:950-960` (labels, staged text); `engine/decision/latest21.py` (new small `switch_on` block: status, tests 1-3, source, asof); `website/data/test_vectors.json` new group `planner_switch_on`; glossary `satellite`, `switch_on_rule`. | `website/tests/test_wealth_core.mjs` vector `planner_switch_on/not_met` - with satellite_pct 20 and switch_on NOT_MET, buckets contain `EQUITY_SATELLITE_FACTOR_INDEX`, no `EQUITY_SATELLITE_STOCK_MODEL`, no `staged`; `engine/tests/test_website_v4.py::test_planner_text_has_no_stock_model_start` greps app.js for "in the stock model and keep" = 0 hits. | M | D39 NOT DONE -> PARTIAL (planner done; tests 2-3 still open), D66 NOT DONE -> DONE when G071 NAVs publish, P1 PARTIAL -> DONE with D39. |
| G072 (B4-3) | `website/assets/wealth_core.js:718-740` (`portfolioTotals` -> `weights_by_instrument`), the trim function that reads `o.weights`, `website/assets/app.js` My Portfolio table (weight shown on the first row of a group); vectors `trim_two_lots`. | `test_wealth_core.mjs` vector `trim_two_lots` - two rows of one symbol at 6% + 6% of the base -> one TRIM to 5% total; main gives no TRIM. | S | Dec2 PARTIAL -> DONE; AB2-5 note "per instrument from <PR>"; D22d note closed. |
| G073 (B4-2 + B4-3) | `engine/decision/latest21.py` (new optional `peak_staircase` section, contract + validator size cap), `engine/decision/prices.py` (builder from adjusted closes), `website/assets/wealth_core.js:572-585` (`highestCloseSince` uses staircase first), `website/data/contract_latest_2_1.json`. | `test_wealth_core.mjs` vector `trailing_old_peak` - entry 400 sessions ago, peak 300 sessions ago, close now 22% below that peak -> STOP_LOSS (trailing), not partial; main returns partial and no trigger. Python: `engine/tests/test_latest21.py (new file)::test_peak_staircase_matches_bruteforce` (random series, every since-date). | M | AB2-7 PARTIAL -> DONE; D22b note closed; WEB-09. |
| G074 (B4-2 + B4-3) | `engine/decision/live_quotes.py` (bulk fetch + parser), `engine/decision/todays_list.py:768` (quote set), `engine/config/live_guard.json` (`bulk_tool`), latest.json `live_prices` (contract), `website/assets/wealth_core.js` SELL/TRIM ticket limit (`sellLimit` from `live_guard.json:25` rule). | `test_wealth_core.mjs` vector `sell_ticket_live_limit` - a held symbol with SELL and a `live_prices` entry prints a limit inside the band; main prints none. Python `test_live_quotes.py::test_bulk_reply_parsed` on a recorded reply (recorded in the probe, not invented). | M | PLAN-V057 PARTIAL -> DONE; AA AUD-A-04 remainder closed. |
| G075 (B4-3) | `website/index.html:215-242` (+ other pages' inputs/selects/buttons), `website/tests/make_glossary.py` (formula required), `website/data/glossary.json` (336 entries filled), `website/tests/playwright_check.py` (control coverage), `engine/tests/test_website_v4.py`. | `engine/tests/test_website_v4.py::test_every_term_has_definition_formula_example` (58 of 394 have formula today -> fails); `::test_every_input_has_term` (parses index.html: every `<input>`/`<select>` inside a `.field` has an ancestor or sibling `data-term`; 7 fail today). | M | D29 PARTIAL -> DONE. |
| G040 (B4-2) | `engine/quality_lists.py:345` (`select_snapshot`; 18.1: `:327-341`, stale), `.github/workflows/market_data.yml` (PR step with GITHUB_TOKEN, no new secret), `engine/ops/health_report.py`. | `engine/tests/test_quality_lists_refresh.py::test_store_snapshot_needs_review` (newer store snapshot -> selected location stays "config", note present). | M | S3; new ST7-10 (the UNREVIEWED fallback). Note: closes the 9 Dec audit item CODE-17b |

* **Order:** B4-1, then B4-2 (both edit the contract file: B4-1 adds rule `D22e` and G031's `hit_rate_note`, so no run can
  emit a rule the validator does not know - `engine/validate_latest_json.py:197-207` checks the rule list at
  `website/data/contract_latest_2_1.json:455-465`), then B4-3 after B4-1 and B4-2 (it reads the new fields). G071 / G123 before G070
  (the planner names the funds). G073's staircase skips flagged series (G001). Before B4-2: one bulk-quote probe
  through `probe_sources.yml` records a real NSE MCP reply for `test_live_quotes.py` (never invented).
* **Acceptance:** section 4; the CI website job (node vectors + 9 pages at 390 / 1440 px) green; `latest.json` stays under
  the validator's size cap with the new optional blocks.
* **Size:** M-L.
* **G040 review step (ST8-4):** the market-data job does NOT open the review PR with `GITHUB_TOKEN` (such a PR starts no
  workflow, so it could never show green checks, and it would need a PR-write token). The job keeps the new snapshot on
  `market-data`, shows `NEW_QUALITY_SNAPSHOT_PENDING_REVIEW` (note + health amber) and Claude's next session opens the
  copy PR with the member-change summary - a normal PR with checks; its merge is the review.
* **Risks / rollback:** G070 changes what the planner tells Jay to do with new money (0% DIY stocks until switch-on) -
  this is D39 / D66 as decided, not a new rule; the page says why. G074 adds a market-hours quote call to the morning
  run: if the bulk call fails, tickets print "price not checked" (fail visible, never silent).
* **Register rows to update:** Dec10, D24, PLAN-4, ST7-3, R9, D18, ST7-4, D22e, ST7-8, PLAN-MF, D66, D39, P1, Dec2, AB2-5, D22d,
  AB2-7, D22b, PLAN-V057, D29, S3, ST7-10, ST8-4.
* **Skills:** india-quant-engine (B4-1, B4-2); india-wealth-dashboard (B4-3); superpowers:test-driven-development.
* **PR split:**
  * **B4-1 `fix/b4-scorecard-profit-mf`** (G030, G031 engine, G037, G035 engine, G071 NAV list, G123):
    `engine/decision/scorecard.py`, `engine/config/model.json`, `engine/decision/rules.py` (D22e branch),
    `engine/decision/pipeline.py` (`published_ist`), `engine/config/mf_watchlist.csv`, `engine/sources/mf_nav.py`,
    `engine/run_daily.py` (loader), `website/data/contract_latest_2_1.json` + `engine/validate_latest_json.py` (rule
    `D22e`, `hit_rate_note`, `mf_navs[].tracks`); tests `test_decision_rules.py`, `test_mf_nav.py`.
  * **B4-2 `fix/b4-publish-blocks`** (G073 builder, G074 engine, G070 `switch_on` block, G040) - after B4-1:
    `engine/decision/latest21.py`, `engine/decision/prices.py`, `engine/decision/live_quotes.py` (extend - the file exists, Step 12),
    `engine/decision/todays_list.py`, `engine/config/live_guard.json`, `website/data/contract_latest_2_1.json`,
    `engine/validate_latest_json.py`, `engine/quality_lists.py`, `.github/workflows/market_data.yml` (pending-snapshot
    note, no PR from the job), `engine/ops/health_report.py`; tests new `test_latest21.py`, new `test_live_quotes.py`,
    `test_quality_lists_refresh.py`.
  * **B4-3 `fix/b4-browser`** (G070, G072, G073, G074 browser parts, G075, G031 note, G035 prompt, G030 glossary):
    `website/assets/wealth_core.js`, `website/assets/app.js`, `website/index.html`, `website/data/glossary.json`,
    `website/data/test_vectors.json`, `website/tests/make_glossary.py`, `website/tests/playwright_check.py`; tests
    `website/tests/test_wealth_core.mjs`, `engine/tests/test_website_v4.py`.
* **Minutes:** 3 x 14 + 3 fix pushes x 12 + market-data verify 5 + fundamentals-probe 2 + probe 2 = about 90.

**Step 12 changes (13 Dec 2026, review decided in `plan/Gaps_list.md` 18.7; they replace the text above where the two differ):**
* **G030 (B4-1, ST7-3):** VWAP = traded value / raw volume x the bar's `adj_factor` (stays right when G044 leaves demerger volume unscaled); volume 0 or no traded value -> typical price (H+L+C)/3 with a note; no `published_ist` -> next session; tests `::test_scorecard_vwap_uses_adj_factor`, `::test_scorecard_vwap_zero_volume`.
* **G037 (B4-1):** step = direction x round(5 x min(1, (shrunk hit rate - 50) / 10)); the test adds one eligible SELL source at 56% -> -3 and two at 60% -> -5 (cap).
* **G035 (B4-1, ST7-8):** the WATCH D22e row is emitted only at the weekly check (once per holding per week); the threshold stays Jay's D7 goal after costs and tax; test adds "no D22e row on a non-weekly day". The review's "90 days AND 15%" is REJECTED (not Jay's rule).
* **G071 (B4-1):** `daily_run` keeps the one NAVAll fetch; `tracking_diff_1y` is computed once a week by `benchmarks_weekly.yml` (13 MFapi history calls after the TRI refresh) and cached in `engine/config/benchmarks/mf_tracking.json`; a fund with under a year of NAVs shows `NEW_FUND_LT_1Y`, never a number. B4-1's files gain `.github/workflows/benchmarks_weekly.yml`.
* **G074 (B4-2):** `engine/decision/live_quotes.py` already exists (`fetch` at `:57`) - B4-2 extends it (bulk fetch + parser); bulk calls are capped inside `live_guard.json` `timeout_s`; on time-out the list publishes with LIVE_PRICE NOT_CHECKED (never blocks).
* **G082 part (2) moves into B4-2 / B4-3 (with G073):** `engine/decision/latest21.py` writes `website/data/price_history.json` (contract + validator + `playwright_check.py` serve it) in B4-2; `app.js` fetches it on My Portfolio and Stock detail only in B4-3. `latest.json` is already 2,121,104 bytes (price_history 1,016,955 of it). B6-4 keeps G082's path pattern, cache header and size cap.
* **B4-3 adds the Today-page rendering of `expert_called[]` (G016)**, test in `engine/tests/test_website_v4.py`.
* **G075:** the review point is REJECTED - D29 asks for an "i" on every option; the plan already allows "No formula - rule: ..." for non-numeric controls.

### A2 - independent audit after B3 + B4 (D46)

As A1, over everything built in B1-B4, with extra weight on the website (rendered numbers on the SAMPLE holdings, the
new tickets and the planner) and the filings states on a real weekday's files. Minutes: about 25.

### B5 - money, backtest and data repair

**Goal:** complete and primary-sourced money constants (T-bill history, NSE transaction charge, IPFT, statutory sources,
index-fund costs); the paper ledger earns dividends and idle-cash yield; tax overdrafts pay T-bill interest; expired tax
rates flagged; out-of-date fills counted; ONE ranking function shared by the live engine and the backtest; review-by-
exception for flagged history (D15); the T+1 VWAP result and per-year rows shown; the after-tax model value and the
paper clock's test 2; repaired data (past members, PC backfill, long TRI history) before any re-run Jay reads; the
quality-score comparison run; the research variants registered.

| Gap | What changes (files / functions on `main`) | Test written FIRST (file::test - what it asserts; fails on `main` unless marked lock-in) | Size | Register rows to update |
|---|---|---|---|---|
| G061 (B5-1) | `engine/config/tbill_91d_history.json:11-14` + 2 entries + sources. | existing `test_b6c_money.py` price/yield check covers the new row; coverage list empty. | S | 6C-M6 note. |
| G059 (B5-1) | `engine/config/costs_tax.json:47-57`; `engine/costs_tax.py:164-172` / `rate_on`; remove duplicate in `engine/backtest.py:1345-1352`. | `test_audit_a_data_fixes.py::test_2024_rate_from_fa61137` (2024-06-03 -> 3.22e-05, no flag); `test_scoring_costs_tax.py::test_rate_on_flags_beyond_verified_until`. | S | AUD-A-12 note -> remainder done. |
| G060 (B5-1) | `engine/config/costs_tax.json` (new key + 2026 entry split), `engine/costs_tax.py` trade_cost line, contract `tax_constants` additive. | `test_scoring_costs_tax.py::test_ipft_in_cost` (buy Rs 10 lakh on 2025-06-02 -> exchange+IPFT = Rs 30.70). | S | P5 evidence; spec 16.1-a closed. |
| G058 (B5-1) | `engine/config/costs_tax.json:24, 35, 139, 231, 264, 322` (source, source_title, as_printed, checked_on; status SECONDARY -> VERIFIED where read). | `engine/tests/test_audit_b_f1_config_rules.py` gains "no broker/news domain in source for statutory keys" (fails on main: zerodha.com, freefincal.com, taxguru.in). | S | P5 evidence; AUD-B-11 with G052. |
| G050 (B5-1) | `engine/config/costs_tax.json:299-311` (values + effective_from + source + checked_on); nothing in code. | existing `index_fund_shadow` tests; record = Performance shows the shadow (not NOT_COMPUTED); `test_audit_b_f1_config_rules.py` source/date rule passes. | S | D38-8, 6A-8, B4-10, D25 -> DONE when filled. |
| G042 (B5-5) | new script `engine/universe/pc_backfill.py` (reads local zips, no network in CI); store verify report gains `PC_BACKFILL` provenance; no daily-job change (rule 3 unchanged). | `engine/tests/test_universe_store.py::test_pc_backfill_rows_pass_store_checks` (fixture bhavcopy -> bars equal to MCP format; NTPC collision row resolved); record = store verify report showing 0 gated. | L | PLAN-PC -> DONE with report; AB6-2 note; 6C-S3. |
| G045 (B5-2) | `engine/scoring.py`, `engine/backtest.py:456-482`, `:1680-1682` (C5), `MODEL_COVERAGE`. | `engine/tests/test_backtest.py::test_backtest_and_live_rank_identical` (same features -> same order from both paths) - passes only once shared; `test_c5_excludes_constant_news`. | M | B8 note. Current verdict FAIL on C1-C3 (C5 passed), so the verdict result does not change. |
| G055 (B5-2) | `engine/backtest.py:1026` (cash accrual sign), `:2062, 2087`. | `test_backtest.py::test_negative_cash_pays_tbill_interest` (cash -10,000 for 30 days at 6% -> -49.32 more). | S | BA-2 -> DONE; B7 note. new ST7-6 |
| G062 (B5-2) | `engine/backtest.py:725, 1016-1019, 1587-1592`; `engine/algo/algo_backtest.py:142-144`. | `test_audit_b_f3_money.py::test_backtest_carries_expired_tax_flag` (frozen constants with valid_until 2026-03-31, sell 2026-06-01 -> flag in report). | S | AUD-B-09 note. |
| G046 (B5-2) | `engine/universe/store.py:33` label, `engine/backtest.py:1991` (refuse/flag unreviewed flagged series), new `engine/config/series_review.json`. | `test_backtest.py::test_flagged_series_needs_review_row` (flagged symbol without row -> excluded + flag). | M | D15 (note: met by review-by-exception), new ST7-7 |
| G056 (B5-2) | `engine/backtest.py:1278, 1396-1397, 1700`. | `test_backtest.py::test_no_out_of_sample_key`. | S | BA-3 note. |
| G057 (B5-2) | `engine/backtest.py` (`curve_metrics`), `backtest_evidence.py`, Performance page. | `test_backtest.py::test_sortino_known_answer` (hand series). | S | PLAN-4 BT-10 -> done. |
| G065 (B5-2) | tests only (`engine/backtest.py:775-784`, `:677-679`, `:2062`). | `engine/tests/test_backtest.py::test_semi_annual_days_march_september`, `::test_bucket_ranks_201_500`, `::test_tax_exceeded_cash_flag` (pass on main once written - lock-in tests). | S | B3, B5, B7 -> DONE. |
| G036 (B5-2) | `engine/backtest.py`, `engine/quality_lists.py:482-501` (only after Jay's choice), `engine/scoring.py:12` text. | `engine/tests/test_backtest.py::test_pit_any_mode` (overlap stock 1 of 3 -> 1.0). | M | Dec11 evidence = report name; AD11 if changed. |
| G039 (B5-2) | `engine/scoring.py:1, 8-10` docstring; `website/data/glossary.json` momentum entry; nothing in maths. | `engine/tests/test_scoring_percentile.py::test_momentum_docstring_matches_method` (asserts the module doc mentions "own-window volatility") - low value; or a glossary text check in `test_website_v4.py`. | S | PLAN-4 CODE-16 -> done (wording); R3 stays NOT DONE. |
| G048 (B5-2) | `engine/research/backtest_evidence.py`, `engine/config/backtest_verdict.json` schema, `website/assets/app.js:1225-1250`, glossary. | `engine/tests/test_b2_rerun_stats.py::test_verdict_has_your_execution_block`. | S | D76 note; PLAN-4 BT-05 -> done. |
| G049 (B5-2) | `engine/research/backtest_evidence.py`, `website/data/performance_evidence.json`, `website/assets/app.js:1225-1250`. | `test_b2_rerun_stats.py::test_per_year_rows_compound_to_total`; `engine/tests/test_website_v4.py::test_performance_table_renders_years` (or playwright check). | M | B2-10 -> DONE. |
| G041 (B5-2 + B5-3) | move `dividend_amount` / `dividend_events` from `engine/backtest.py:116-158` to a shared module (e.g. `engine/universe/dividends.py`); `engine/decision/ledger.py:202-232` (`replay(..., income=...)`), `engine/decision/rules.py:68-77`, `engine/decision/paper_clock.py:99-112`; `costs_tax.cash_yield_on`. | `engine/tests/test_b4_paper_clock.py::test_nav_includes_dividend_and_cash_yield` (fill 2026-12-15, DIVIDEND Rs 10 ex 2026-12-20, 100 shares -> nav +1,000; cash 1 lakh at 6.1449% for 7 days -> +117.85). | M | S9 note "income derived in replay"; B4-4 evidence; D39 note. |
| G047 (B5-3) | `engine/decision/paper_clock.py:225-242`, `engine/config/paper_clock.json`, `latest.json performance.paper_clock` (additive), Performance page. | `engine/tests/test_b4_paper_clock.py::test_test2_computed_with_after_tax_value` (fails on main: status NOT_COMPUTED). | L | B4-6, BA-1 -> DONE when tested; D39 evidence. new ST7-9 (dividend slab default) |
| G053 (B5-3) | Step-8 part: `engine/config/paper_clock.json:12-13` - registration of the approved variants with `registered_on` (after Jay's #7); the stale 'at most 2' note fixed now. Marking each variant from its own replay = F2. | `test_b4_paper_clock.py::test_variants_registered_and_marked` (3-5 entries, each with registered_on). | M | D67, B4-5 notes. |
| G063 (B5-3) | `engine/decision/ledger.py:19`, `engine/decision/pipeline.py` status, `engine/ops/health_report.py`, contract additive. | `test_audit_b3_ledger.py::test_out_of_date_fill_counted`. | S | AUD-B-08 note. |
| G064 (B5-3) | none for (a); for (b) a dated table in `plan/` + optional test fixture. | `test_b6c_money.py::test_dividend_rows_equal_company_totals` (fixture of the 6 sourced totals). | S | 6C-M4 note with Jay's choice. |
| G043 (B5 (ops)) | none (operation). | `market-data:past_members/manifest.json` - today 169 OK, 15 PARTIAL (ABFRL, BASF, EPIGRAL, ERIS, HDFC, JSWDULUX, JUBLPHARMA, KENNAMET, KIRLFER, NIITLTD, PEL, RELINFRA, SAFARI, SHILPAMED, SUNDRMFAST), 0 entries with `walk_rev` (read 12 Dec 2026). Done when every entry carries walk_rev 2 and the backtest flag `SURVIVORSHIP_PARTIAL` drops or names the residue. | S | 6C-S4 -> DONE with run id. |
| G051 (B5-4) | `engine/config/benchmarks/manifest.json` + files; `engine/backtest.py:1519` blend reads long files; Performance page lines. | manifest lists the new files; `test_benchmarks.py::test_manifest_sha_matches` covers them. | M | PLAN-2 -> DONE. |

* **Order (18.3 money and ranking chains):** B5-1 (constants: G061 -> G055 uses it; G059 + G060 one PR) and B5-5 (PC
  backfill script) in parallel; then B5-2 (backtest: G045 shared ranking, G055, G062, G046, G056, G057, G065, G036 `pit_any`
  / `pit_count` modes, G051 blend reading, G059 duplicate removal, G039 words, G048 / G049 evidence, and the move of
  `dividend_amount` / `dividend_events` out of `engine/backtest.py:116-158` into a shared `engine/universe/dividends.py`
  for G041); then B5-3 (ledger and clock); then B5-4 (Performance page + the TRI history files).
* **Data operations (no engine code; outside 09:15-11:15 IST):** G043 `past_members.yml` dispatch on a Saturday or Sunday
  (inputs `dividends_only=false`, `allow_weekday=false`; about 20 minutes); G042 the one-time PC backfill on Jay's PC
  (Jay task #10; Claude drives Chrome, Jay signs in), committed to `market-data` as a reviewed append-only push; G051
  `benchmarks_probe.yml` dispatch for the long TRI files (about 2 minutes), committed with B5-4.
* **Re-runs Jay reads (after the repaired data and G045):** one verdict re-run on the fixed B8 basis (also the G001
  backtest-parity re-run) and the G036 comparison (a) vs (b) vs (c), both run in the Claude session against a
  `market-data` checkout (no Actions minutes) and checked by an independent india-backtest-auditor pass before Jay sees
  them. The verdict basis stays next-open (B8).
* **Choices:** #3 - the comparison is built and run; only the adoption waits (F2 / step 12). #6 - B5-3 adds
  `test_dividend_rows_equal_company_totals` only with (b'); the band stays either way. #7 - B5-3 writes the registration
  into `engine/config/paper_clock.json` only after Jay approves the list; the stale "at most 2" note is fixed either way.
* **Acceptance:** section 4; plus the verdict re-run report and the auditor's AUDIT_CONFIRMED (or the findings fixed);
  `test_backtest_and_live_rank_identical` green; every statutory cost key sourced to a primary page (no broker / news
  domain).
* **Size:** L.
* **Risks / rollback:** G045 touches the ranking used live: the shared function must give the same order as today on
  the same features (the identity test pins it); G041 changes the paper NAV (income derived in replay, nothing back-dated).
  G042 adds rebuilt bars: they pass the store's own checks or are not committed. Each PR reverts on its own.
* **Register rows to update:** 6C-M6, S9, B4-4, D39, BA-2, B7, ST7-6, AUD-A-12, P5, AUD-B-11, AUD-B-09, AUD-B-08, B8, D15, ST7-7,
  D76, PLAN-4, B2-10, D38-8, 6A-8, B4-10, D25, BA-3, 6C-M4 (+ #6), B3, B5, CODE-16 / PLAN-4, 6C-S4, PLAN-PC, AB6-2, 6C-S3, B4-6,
  BA-1, ST7-9, PLAN-2, Dec11, D67, B4-5 (+ #7).
* **Skills:** india-quant-engine; india-backtest-auditor (the re-runs); india-wealth-dashboard (B5-4);
  superpowers:test-driven-development.
* **PR split:**
  * **B5-1 `fix/b5-costs-config`** (G061, G059, G060, G058, G050): `engine/config/tbill_91d_history.json`,
    `engine/config/costs_tax.json`, `engine/costs_tax.py`; tests `test_b6c_money.py`, `test_audit_a_data_fixes.py`,
    `test_scoring_costs_tax.py`, `test_audit_b_f1_config_rules.py`.
  * **B5-5 `feat/b5-pc-backfill`** (G042 script): new `engine/universe/pc_backfill.py`, `engine/universe/backfill.py`
    (verify report `PC_BACKFILL` provenance), `engine/tests/test_universe_store.py`.
    Parallel with B5-1.
  * **B5-2 `fix/b5-backtest-parity`** (G045, G055, G062, G046, G056, G057, G065, G036 modes, G051 reading, G059 duplicate,
    G039, G048, G049, G041 helper move): `engine/backtest.py`, `engine/scoring.py`, `engine/algo/algo_backtest.py`,
    `engine/research/backtest_evidence.py`, `engine/universe/store.py` (label), new `engine/config/series_review.json`,
    new `engine/universe/dividends.py`; tests `test_backtest.py`, `test_audit_b_f3_money.py`, `test_b2_rerun_stats.py`,
    `test_scoring_percentile.py`. After B5-1.
  * **B5-3 `fix/b5-ledger-clock`** (G041 replay income, G047, G053 registration, G063, G064 fixture): `engine/decision/ledger.py`,
    `rules.py` (`nav`), `paper_clock.py`, `engine/config/paper_clock.json`, `pipeline.py` (status), `latest21.py`
    (`performance.paper_clock`), `engine/ops/health_report.py`; tests `test_b4_paper_clock.py`, `test_audit_b3_ledger.py`,
    `test_b6c_money.py`. After B5-2.
  * **B5-4 `fix/b5-performance-page`** (G048, G049, G057, G047 page, G051 TRI files): `website/assets/app.js`,
    `website/data/glossary.json`, `website/data/performance_evidence.json`, `engine/config/benchmarks/` (files + manifest);
    tests `test_website_v4.py`, `test_benchmarks.py`. After B5-3.
* **Minutes:** 5 x 14 + 5 fix pushes x 12 + market-data verify (B5-2, B5-5) 10 + past-members 20 + benchmarks-probe 2 =
  about 160.

**Step 12 changes (13 Dec 2026, review decided in `plan/Gaps_list.md` 18.7; they replace the text above where the two differ):**
* **G041 (B5):** credit every DIVIDEND row with buy_fill < ex_date <= exit_fill (as-of date for open positions), raw shares x the store's split / bonus factor between entry and ex-date (the backtest's 6C-M1 rule, `factor_on`); the test adds a position sold at the ex-date open (credited) and a 1:1 bonus between fill and ex-date (2x shares). Income already flows into `ledger.replay` cash (read by `nav()` and `decide()`).
* **G042 (B5-5):** `pc_backfill.py` reads the legacy CM bhavcopy (before 8 Jul 2024) and the UDiFF CM bhavcopy (from 8 Jul 2024), one fixture test per format; checked by `backfill.py --verify`, then pushed append-only to `market-data` (previous head kept as a backup ref) - not a PR.
* **G045 (B5-2):** `test_backtest_features_equal_scoring_price_features` pins the backtest's prefix-sum features to `scoring.price_features` (same closes incl. short history and zero volatility -> same mom_6m, mom_12m, ema200, vol_12m to 1e-9); the O(1) design stays.
* **G046 (B5-2, ST7-7):** PC_BACKFILL bars are cleared by one reviewed batch row in `series_review.json` (the G042 verify report + store manifest sha); per-symbol rows only for residual, demerger, unverified corporate action and series collision.
* **G047 (B5-3, ST7-9):** FY taxes chained with carry-forward (`fy_tax` `carried_stcl` / `carried_ltcl`) through the redemption at the mark; dividend tax = slab rate + surcharge (dated field, default 0, Jay may set; at most 15% on dividend income) + 4% cess. The review's "double taxation" is REJECTED (the ledger pays no tax from cash).
* **G050 (B5-1):** shadow funds = the Momentum 30 and Quality 30 index funds from G071's verified list with the lowest direct-plan TER (AMFI TER page) and 1-year tracking difference; exit load from the SID.
* **G053 (B5-3):** depends only on Jay's #7; registration stays here. If Jay approves the Step 12 proposal, variant 5 = D44 family 5 (Alpha + Low-Vol 30 price-only), so no variant depends on #3; if he keeps "quality any-list" and later adopts #3 (b), variant 5 is closed ADOPTED_AS_MODEL with its marks kept.
* **G057 (B5):** Sortino on the same daily basis as the Sharpe in `curve_metrics` (target = in-force T-bill, sqrt(252)); null when downside deviation is 0.
* **G036 (B5-2 run):** the comparison is a no-harm check for Jay's #3 (method first), not a CAGR race.
* **New G142 (B5-1, with G059 / G060):** dated GST base - SEBI turnover fee outside it before 18 Jul 2022 (SEBI circular read and cited at build); test `engine/tests/test_scoring_costs_tax.py::test_sebi_fee_gst_only_from_2022_07_18`.
* **New G140 factor rows (B5, with G042 / G044 data):** reviewed price-factor rows for the special-dividend / rights ex-dates the B2-3 gate flags.
* **G052:** the review point (expired PPF breaks the run) is REJECTED; the timing is made concrete in B0a above.

### B6 - operations, CI and hygiene

**Goal:** the workflow-YAML tests really run in CI; every action pinned to a full SHA; direct pushes to `main` detected;
the outside timer as a tested file in the repo with the 10:30 reader alert and a proven weekday trigger; a review record
for every OPERATIONAL problem; the legacy 2.0 builder removed after its live helpers move; no runner paths in published
files and a smaller `latest.json`; plausibility bounds on live constants; an accessibility check; the R1 evidence bar
per algo strategy; the Saturday jobs chained to the weekly run.

| Gap | What changes (files / functions on `main`) | Test written FIRST (file::test - what it asserts; fails on `main` unless marked lock-in) | Size | Register rows to update |
|---|---|---|---|---|
| G117 (B6-1) | `.github/workflows/ci.yml:79` (18.1: `:38`, stale); `engine/tests/test_workflows_parse.py:8`; CLAUDE.md rule 9 | ci-log shows 2160 collected and the 14 workflow tests run | S | AD16 (note), P7 |
| G101 (B6-1) | `.github/workflows/ci.yml` install line + `-rs`; `engine/tests/test_workflows_parse.py:8`; CLAUDE.md rule 9 text "CI installs `pytest pypdf`" -> add pyyaml (rule wording change, register AD16 note). | ci-log shows 2160 collected, skips listed with reasons; `test_workflows_parse` counted. | S | P7 evidence; AD16 note (CI install list). |
| G102 (B6-1) | `.github/workflows/ci.yml` (job `pr-check`, `ubuntu-slim`, `pull-requests: read`). | `test_workflows_parse.py::test_ci_has_pr_check_on_push` (fails on main); record = first red on a planted direct push (optional). | S | AD16 evidence (detection, not prevention). |
| G097 (B6-1) | the 14 workflow files in `.github/workflows/`; new `.github/dependabot.yml` (not .md). | `test_workflows_pinned.py::test_every_uses_is_a_full_sha_with_tag_comment` (fails on main: 45 `@v7`/`@v4` refs in 14 workflow files; 18.1 said 44). | S | PLAN-6 (OPS-20 part) -> DONE. |
| G076 (B6-1) | `website/tests/playwright_check.py` (axe pass inside the page loop, ~line 707), `.github/workflows/ci.yml` website job install line; nothing deployed (`website/.vercelignore` excludes tests). | the axe step itself; it may fail on main today (9D WEB-18 lists small accessibility gaps) - unknown until the first run; fix findings in the same PR. | S | PLAN-3 NOT DONE -> DONE (evidence: CI run id with "axe: 0 serious/critical on 18 page-views" + A6 record). |
| G108 (B6-2) | new `.github/scripts/outside_timer.gs`; `engine/tests/test_batch_o_timer.py:19, 192-239`, `test_audit_b_f2_ops.py:312-325` re-pointed; `.github/workflows/daily_run.yml:14`, `market_data.yml:48` comments re-pointed. ; `.github/workflows/health_check.yml:11` comment re-pointed | `test_batch_o_timer.py::test_apps_script_file_matches_rules` reads the .gs file (fails on main: file absent); and no test reads PROJECT_MASTER.md (grep test). | S | D49 evidence (PM section 5 moved); O-1 evidence path. |
| G118 (B6-2) | Apps Script text (moves to `.github/scripts/outside_timer.gs`, G108) and its test | `test_batch_o_timer.py::test_dispatch_accepts_200_and_204` (fails on main) | S | O-1 (note) |
| G085 (B6-2) | `.github/workflows/market_data.yml` (run-name), `health_check.yml` (input), `engine/ops/health_report.py` (timer check via Actions API, `actions: read`), Apps Script text (healthCheck sends `{trigger:'timer'}`; dispatch_ log comment "200/204 = accepted" - REST docs now return 200 with run details, G118). One re-paste by Jay at the end of the ops batch (task 5), Triggers page screenshot via Claude in Chrome (D69). | `test_batch_o_timer.py::test_market_data_run_name_shows_trigger` (fails on main: no run-name); live record = Mon 14 Dec run titles. | S | D41, O-1, Dec7, R12, AUD-B-03 -> DONE when a weekday timer run of each slot is seen (run ids). |
| G008 (B6-2) | `engine/ops/health_report.py` (`READER_ALERT_DUE = 10:30`, slot mode); `.github/workflows/health_check.yml` (input `slot`); timer script text in PROJECT_MASTER s.5 (moves to `plan/` per G108) + its test | `test_b3_health_report.py::test_reader_slot_1030_red_when_no_line` (fails on main: no slot); `test_batch_o_timer.py` asserts `readerAlert` + 6 triggers | M | D64 item 7, PLAN-MON evidence |
| G089 (B6-2) | `engine/ops/health_report.py` (append/open issues), `.github/workflows/health_check.yml` (writes the file in the same daily-log commit). | `test_health_review.py::test_operational_problem_opens_issue_and_fix_closes_it` (new file; fails on main - function absent). | M | PLAN-MON -> PARTIAL then DONE after 10 live days; D46 workstream B evidence. |
| G082 (B6-4) | `engine/quality_lists.py:487`; `engine/validate_latest_json.py` (absolute-path pattern); `engine/decision/latest21.py` (price_history split); `website/vercel.json` (`/data/(.*)` header value); `website/assets/app.js:1573-1574, 206-209, 1660`; contract + `playwright_check.py` (serves the new file). | `engine/tests/test_validate_latest.py (new file)::test_no_absolute_paths` (real `website/data/latest.json` contains `/home/runner/...` -> fails); `test_website_v4.py::test_data_cache_header_not_no_store` (vercel.json `/data/` value lacks `no-store`); `::test_latest_json_under_size_cap` (e.g. <= 1.2 MB on the dry-run file). | M | PLAN-6 PARTIAL (WEB-20 part) -> DONE; OPS-20 part stays with its own gap. |
| G100 (B6-4) | `engine/tests/frozen_config.py:8`, `engine/tests/test_audit_b_f1_config_rules.py:38-72, 133-141`, new `engine/config/plausibility.json`. | `test_audit_b_f1_config_rules.py::test_live_costs_inside_plausibility_bounds` with a planted x10 value (fails on main - no bounds); `::test_frozen_fixture_sha256`. | S | AUD-B-01 note. |
| G098 (B6-3) | `engine/run_daily.py:59-62`, `engine/decision/pipeline.py:31`, `engine/news/feeds.py:111`, `engine/scoring.py:63`, `engine/ops/health_report.py:386`, `engine/ops/schedule_guard.py:104, 392`; new `engine/loaders.py`; the 13 test modules that import it (decision_helpers, frozen_config, test_audit_b3_misc, test_audit_b_f1_config_rules, test_audit_b_f2_ops, test_batch_o_sessions, test_build_latest, test_decision_news_redflags, test_phase1_review, test_redflags_news_adapter, test_redflags_output, test_step4a_pipeline, test_wp17_pipeline); `engine/build_latest.py` (delete last); `engine/config/watchlist.csv` (retired 6-stock list, delete in the same PR: `engine/fundamentals.py:337, 341` default becomes `none`, `test_build_latest.py:138` and `test_wp17_pipeline.py:53` use `engine/samples/SYNTHETIC_ONLY_watchlist.csv`; step 13 clean-up, D57) | `test_no_legacy_imports.py` (new file) - AST scan: no non-test module imports `build_latest` (fails on main: 5 modules); `::test_retired_watchlist_absent` (`git ls-files engine/config/watchlist.csv` empty and no code reads it; fails on main) | M | D57 evidence (legacy builder and retired watchlist removed) -> DONE with G024. |
| G067 (B6-5) | `engine/algo/algo_backtest.py` (`run()` keeps the post-tax curve; new `strategy_evidence()`; `--placebos N --workers 2`); `engine/research/backtest_evidence.py` (`EARLIER_TRIALS` row reads the 28 series instead of a flat 17); `engine/algo/live.py` STAT_KEYS_BUY + evidence block into latest.json `algo.strategies[]`; `website/assets/app.js` `renderAlgo` / `algoStrategyRows`; glossary terms reuse `t_stat`, `deflated_sharpe`, `placebo_percentile`. | `engine/tests/test_algo.py::test_stats_carry_r1_evidence` - on a SYNTHETIC store, every BUY strategy record has `evidence.t_stat`, `evidence.dsr`, `evidence.placebo_percentile`, `evidence.label`; a strategy whose entries are replaced by its own placebo scores ~50 percentile (known-answer); `test_research_kit.py` known answers stay green. | M | R1 PARTIAL -> DONE (evidence: stats file fields + Algo Lab columns); Dec24 NOT DONE -> DONE; spec 13.5 text moves to the register note. |
| G086 (B6-5) | `.github/workflows/benchmarks_weekly.yml`, `algo_stats.yml` (workflow_run trigger), `engine/decision/latest21.py:36,136,160,172`. | `test_m2_benchmarks_weekly.py::test_chained_after_weekly_run` (fails on main) + `assert "no refresh job yet" not in latest21.py` (fails); record = first benchmarks-weekly run id + manifest last_date >= 2026-12-11. | S | B4-9 -> DONE (run id); B2-10 evidence. |
| G127 (B6-5) | `engine/algo/live.py:88-104` (the derived post-tax excess fallback uses the post-tax curve's first value, or is dropped now that the stats files carry the field). | `engine/tests/test_b6a_review_fixes.py::test_post_tax_excess_fallback_matches_stats_comparison_g127` - on a pinned copy of the 13 Dec stats file the fallback for ma_cross_20_50 equals the file's own -3.6947 (4 dp), or no fallback is used (fails on main: -2.5223). | S | 6A-5, P5 (notes); AR-A07 |
| G129 (B6-5) | `engine/algo/algo_backtest.py:590` (write `benchmarks.dir` relative to the repo root; refuse a path outside the repo). | `engine/tests/test_b2_rerun_stats.py::test_benchmarks_dir_written_repo_relative_from_an_absolute_path_g129` - the writer given an absolute benchmarks path inside the repo writes `engine/config/benchmarks` (fails on main: writes the absolute path). | S | PLAN-6 (note); AR-A08 |

* **Order:** B6-1 first (it edits every workflow file: the SHA pins); then B6-2 and B6-4 in parallel; B6-3 after B6-2 and B6-4
  (it shares `engine/ops/health_report.py` with B6-2 and `engine/tests/frozen_config.py`,
  `test_audit_b_f1_config_rules.py` with B6-4); B6-5 after B6-4 (both edit `engine/decision/latest21.py` and
  `website/assets/app.js`). G108 -> G085 -> G008 in one PR, then ONE re-paste of the timer by Jay (Jay task #5; Claude can
  drive Chrome, D69) covering AUD-B-03, G085, G008, G118 - and `filingsLate` (G013) if Jay has answered #1 (a) by then.
* **G097 and minutes:** `.github/dependabot.yml` with a monthly schedule, grouped updates and at most one open PR (ST8-2),
  so dependency PRs add about 25 minutes a month, not one CI run per action.
* **Closed rows, nothing to build:** G066 (fresh algo statistics 13 Dec 2026) and G122 (`benchmarks.dir` repo-relative in
  the file). The code line `engine/algo/algo_backtest.py:590` still writes whatever path it is given (`str(bdir)`), so a
  hand run with an absolute path would bring the fault back (`:590`) - new gap G129, fixed in B6-5.
* **Acceptance:** section 4; plus ci-log shows 2160 + new tests collected with the 14 workflow tests run (not one skip);
  the axe step reports 0 serious / critical on 18 page-views (or its findings fixed in B6-4); a weekday timer run of each
  slot seen after the re-paste (run titles "trigger timer"); the first 10:30 reader alert seen on a test day.
* **Size:** M-L.
* **Risks / rollback:** G098 deletes `engine/build_latest.py` only after the AST test shows no live importer; restorable
  from history. A wrong SHA pin breaks a workflow at once (visible): the pins are taken from GitHub's own runner logs. The
  timer re-paste is Jay's action; the old script keeps working until he pastes.
* **Register rows to update:** AD16, P7, O-1, PLAN-6, AUD-B-01, D57, PLAN-3, D49, D41, Dec7, R12, AUD-B-03, D64 (item 7),
  PLAN-MON, D46 (workstream B), R1, Dec24, B4-9, B2-10, 6A-5, P5, PLAN-6 (G129); ST8-2.
* **Skills:** india-quant-engine (ops, algo); india-wealth-dashboard (B6-4 website, axe); superpowers:test-driven-development.
* **PR split:**
  * **B6-1 `ci/b6-hygiene`** (G117, G101, G102, G097, G076 install line): `.github/workflows/*.yml` (pins; `ci.yml` pyyaml,
    `-rs`, `pr-check` job), new `.github/dependabot.yml`, `engine/tests/test_workflows_parse.py`, new
    `engine/tests/test_workflows_pinned.py`, CLAUDE.md rule 9 install-list text.
  * **B6-2 `ops/b6-timer-health`** (G108, G118, G085, G008, G089): new `.github/scripts/outside_timer.gs`,
    `engine/ops/health_report.py`, `.github/workflows/health_check.yml`, `market_data.yml` (run-name), `daily_run.yml`
    (comment pointer); tests `test_batch_o_timer.py`, `test_audit_b_f2_ops.py`, `test_b3_health_report.py`, new
    `test_health_review.py`.
  * **B6-4 `fix/b6-contract-size-a11y`** (G082, G100, G076 axe pass): `engine/quality_lists.py`, `engine/validate_latest_json.py`,
    `engine/decision/latest21.py` (price_history split), `website/vercel.json`, `website/assets/app.js`,
    `website/data/contract_latest_2_1.json`, `website/tests/playwright_check.py`, `engine/tests/frozen_config.py`,
    `engine/tests/test_audit_b_f1_config_rules.py`, new `engine/config/plausibility.json`; tests new `test_validate_latest.py`,
    `test_website_v4.py`.
  * **B6-3 `refactor/b6-legacy-builder`** (G098): new `engine/loaders.py`, `engine/run_daily.py`, `engine/decision/pipeline.py`,
    `engine/news/feeds.py`, `engine/scoring.py`, `engine/ops/health_report.py`, `engine/ops/schedule_guard.py`, the 13 test
    modules that import it, then delete `engine/build_latest.py`; new `test_no_legacy_imports.py`.
  * **B6-5 `feat/b6-algo-evidence`** (G067, G086 chaining + texts, G127, G129): `engine/algo/algo_backtest.py`,
    `engine/research/backtest_evidence.py`, `engine/algo/live.py`, `.github/workflows/benchmarks_weekly.yml`,
    `.github/workflows/algo_stats.yml`, `engine/decision/latest21.py` (texts), `website/assets/app.js` (Algo Lab columns);
    tests `test_algo.py`, `test_m2_benchmarks_weekly.py`, `test_b6a_review_fixes.py`, `test_b2_rerun_stats.py`.
* **Minutes:** 5 x 14 + 5 fix pushes x 12 + market-data verify (B6-1, B6-2, B6-4) 15 + fundamentals-probe (B6-1, B6-4) 4
  + news-reader 1 + redflag-probe 2 = about 155.

**Step 12 changes (13 Dec 2026, review decided in `plan/Gaps_list.md` 18.7; they replace the text above where the two differ):**
* **G117 + G101 leave B6-1 for B2-1** (see B2); B6-1 keeps G102, G097, G076.
* **G097 (B6-1):** SHAs resolved on 13 Dec 2026 by `git ls-remote` (checkout v7 `3d3c42e5...`, setup-python v7 `6d4fd22b...`, upload-artifact v4 `ea165f8d65b6e75b540449e92b4886f43607fa02`, download-artifact v4 `d3f86a106a0bac45b974a628896c90dbdf5c8093`); no wait on G086's run log; re-check at build.
* **G102 (B6-1):** the direct-push check runs as a step of job `changes` (no extra job, no extra minute); no Dependabot allow-list is needed (its changes reach main only through merged PRs).
* **G082 rest (B6-4):** header for `/data/*` = `private, no-cache` (not `public`), test `test_data_cache_header_is_private_no_cache`; the price_history split is already done in B4-2 / B4-3.
* **G085 (B6-2):** the live record = run titles of the first 2 weekdays after B6-2 merges and Jay's re-paste (not "Mon 14 Dec"; the current triggers are observed in B0b).
* **New G135 (B6-2, same re-paste):** on any dispatch reply other than 200 / 204 the timer e-mails Jay once a day (`MailApp`) naming the workflow and the code (401 = token expired); test `engine/tests/test_batch_o_timer.py::test_non_2xx_dispatch_emails_sir_once_a_day`.
* **G008 (B6-2):** the review's switch to a single daily trigger is REJECTED (`nearMinute` is +/-15 min; 10:30 is D64's own time); the alert text adds "if papers were uploaded after 10:00 the reader may still be reading (wait ladder to 10:20)".
* **G108 (B6-2):** the runbook prose (PM 5, 5.1, 5.2) moves into a new section "Operations runbook" of `README.md` (not `plan/Development_Report.md`, which is a dated snapshot of 12 Dec); `outside_timer.gs` still moves to `.github/scripts/`.
* **G089 (B6-2):** no Today-page footer (the site reads only latest.json from main); open issues older than 1 day appear as a note in every health record (a red record = GitHub e-mail to Jay).
* **G067 (B6-5):** R1 evidence for all 17 strategies (EXIT strategies: forward return after the exit signal vs the universe); placebos re-run only when `algo.json`, the window's end month or the store manifest changes (cached by that hash on `algo_stats.json`); N chosen so the weekly job stays under 15 minutes on 2 cores, measured in the PR and written in the minutes line. Placebos stay in CI (the core must run without Claude after 6 Jan, D36 / D37).
* **G127 (B6-5):** fix the fallback to start from the post-tax curve's first value (test pins -3.6947 on the 13 Dec copy); "or drop" removed.
* **G096 (B6):** the review point is REJECTED (the evidence is already the Nifty 50 index snapshot); test wording names "no NIFTY 50 index bar dated D".

### A3 - independent audit after B5 + B6 (D46)

As A1, over B1-B6, with the backtest re-run numbers re-computed independently (india-backtest-auditor) and the
workflow files checked line by line (pins, permissions, no PR write token). Minutes: about 25.

### B7 - PDF splitter, OCR and the one-time reader change

**Goal:** every big paper read from PDF parts (the Apps Script splitter in Jay's Drive), page counts proven against the
splitter's sidecar, Mint by the PDF route; OCR inside the reader session so scanned pages can be grounded; reasons for a
missing reader run named; with Jay's #1 (a) the GitHub runner fetches and publishes NSE filings itself (evening, ~23:40,
morning); the ASM / GSM list probe; the 6 project skills updated; and LAST the final reader prompt, pasted once (D53).

| Gap | What changes (files / functions on `main`) | Test written FIRST (file::test - what it asserts; fails on `main` unless marked lock-in) | Size | Register rows to update |
|---|---|---|---|---|
| G004 (B7-1) | new `engine/apps_script/splitter.gs` (non-.md, text kept in repo and tested); `engine/news/papers.py` + `session_mode.py prepare` (a file with parts -> read the parts as PDFs, ignore the original and its `.pdf.txt`); `engine/config/news_reader.json` (part name pattern, `max_part_mb: 9`) | `test_news_papers.py::test_parts_replace_original` (original + 3 parts -> only parts read, pages 1..N continuous, paper READ); `test_apps_script_splitter.py` (script text: everyMinutes(5), IST window, 9 MB, pinned pdf-lib, no UrlFetchApp/GitHub). Proof live: a weekday with ET, Mint, BS READ from PDF parts. | L | Dec8 NOT DONE -> PARTIAL on build, DONE after the live weekday; D8, D33 notes; Jay task s.14 #7 (approve script once) |
| G003 (B7-1) | Sidecar part: `engine/news/session_mode.py prepare` + `engine/news/output.py` - parts must cover 1..N of the splitter's `<name>.pages.json`; text route checked against the same N. | `engine/tests/test_news_session_mode.py::test_text_route_short_markers_is_pages_missing` - text file with markers 1..14 + sidecar pages=20 -> paper PARTIAL, reason `PAGES_MISSING 15-20` (fails on main: no such reason exists) | M | D64 note (item 1), D8 evidence when live; D33 note "completeness check added" |
| G007 (B7-1) | Mint by the PDF route through splitter parts (pages counted by pypdf); `engine/news/papers.py`. | Reuses G004's `test_news_papers.py::test_parts_replace_original`, with a Mint fixture (pages 1..N continuous, paper READ). | S | D64 item 2; D33 note |
| G002 (B7-1) | Phase 2: `engine/news/session_mode.py` (`prepare`, `ground_pages` 730-742), `engine/news/copycheck.py:83-87` (`OCR_PASS`), `engine/config/news_reader.json` (`ocr` block); OCR function injectable so CI tests need no tesseract. | `test_news_session_mode.py::test_scanned_page_ocr_text_grounds_fact` with a recorded OCR text fixture (an item that does not ground stays UNVERIFIABLE_SCANNED -> SUSPECTED). | M | D64 (note: OCR in the reader session), D20 (note), AB4-2, D31, D79; new ST7-2 |
| G005 (B7-1) | `engine/apps_script/splitter.gs` (reminder); `engine/ops/health_report.py` (cause text per reader state); no new Claude task (D53) | ops proof - 5 consecutive weekdays with a `news-facts/runs.log` READ/PARTIAL line before 10:40; unit: `test_b3_health_report.py::test_reader_missing_names_cause` (NO_PAPERS vs no line vs FAILED) | M | D55, AD14, D17 evidence when proven |
| G013 (B7-2) | new `engine/news/filings_build.py` (deterministic builder); `.github/workflows/daily_run.yml` (fetch+publish step before branch checkout at :238); timer `filingsLate` trigger; `engine/redflags/filings.py` (`MODE` "runner_rss"); CLAUDE.md rule 3; G012 switch | `test_filings_build.py` (fixture feeds -> exact facts file, pledge title -> SUSPECTED, "auditor resignation" title -> CONFIRMED per filing_evidence); live: 5 weekdays of runner-published filings files | M | R.1b INVESTIGATE -> decided; AD10/AD13 rewritten; D30, D37 notes |
| G133 (B7-2, added in steps 9-10) | Claude reads the terms of NSE's RSS feeds page before step 12 (so Jay decides #1 with them; they bear on the reader's D30 fetch too); B7-2 then records them in `engine/config/nse_filings_feeds.json` (url, date read, verdict). NSE's website terms forbid systematic automated collection on or in relation to the website (read 13 Dec 2026); if the feed terms forbid automated fetching, #1 option (a) is withdrawn and B7-2 is not built. | `test_filings_build.py::test_feed_terms_recorded_g133` (config carries the terms record with a date) | S | R.1b, AD13 (notes) |
| G119 (B7-2) | `.github/workflows/daily_run.yml` evening fetch + timer `filingsLate` (~23:40), merged by B3-1's seen-set - only after Jay's #1 (a). | With B7-2's `test_filings_build.py`; live: a filing made after the close is in the next morning's file. | S | D30, R.1b (notes) |
| G022 (B7-3) | Probe part: `engine/config/redflag_sources.json` (probe entry), `.github/workflows/probe_sources.yml`; one probe run. The series-change rule = F1. | Probe log on `probe-results` with the URL's HTTP result (if only `www.nseindia.com/api/` serves it: recorded 'dropped - forbidden source', rule 3). | S | PLAN-C2-2 NOT DONE -> DONE with the probe record |
| G025 (B7-3) | `engine/news/reader_prompt.txt` (G021) | `test_reader_prompt.py::test_dispatch_sends_trigger_reader`; live: next reader-started run titled trigger reader | S | O-4 note; D52 |
| G026 (B7-3) | `engine/news/reader_prompt.txt`; task connector list (one-time); PROJECT_MASTER.md text | `test_reader_prompt.py::test_connectors_match_dec6` and `::test_pypdf_pinned`; task record shows 5 connectors | S | Dec6 PARTIAL -> DONE; D52, D53 |
| G093 (B7 (cards)) | none in the repo. | record = 6 cards delivered; each card's text greps clean of "07:00", "07:45", "7:45 digest". | S | D63 -> DONE with delivery date. |
| G021 (B7-3) | new `engine/news/reader_prompt.txt`; `engine/tests/test_reader_prompt.py` | `test_reader_prompt.py` asserts each required line (fails on main: file absent) | S | D52 NOT DONE -> DONE when pasted; D53 PARTIAL -> DONE |

* **Steps 9-10 additions (13 Dec 2026):** G133's feed-terms record comes first in B7-2; G113 (printed page numbers) joins
  B7-3 if Jay answers #10 by step 12, so its prompt line rides the one paste (ST9-4, `plan/Future_development.md` section 9).
* **Order:** B7-1, then B7-2 (only after Jay's #1 (a); with (b) B7-2 is not built and filings go MISSING after 6 Jan, as
  B3's dated switch already says), then B7-3 LAST - the prompt names only things that exist (D53). G093 skill cards right
  after B6 (the engine fixes) - delivered as skill cards, not committed (rule 10).
* **Jay's tasks:** approve the splitter script once at his Google sign-in (task #7); paste the final prompt once and set the
  task's five connectors (Google Drive, GitHub, NSE cm-market, nse-bhavcopy, Claude Code Remote), or let Claude in Chrome
  do it (task #8).
* **Acceptance:** section 4; plus a live weekday with ET, Mint and BS READ from PDF parts and an FE item grounded by OCR
  (`OCR_PASS`) or kept SUSPECTED; with #1 (a), 5 weekdays of runner-published filings files; the next reader-started run
  titled "trigger reader"; the 6 skill cards grep clean of "07:00", "07:45", "7:45 digest".
* **Size:** L.
* **Risks / rollback:** the splitter runs in Jay's Drive (scope Drive only, no GitHub token); if it fails, the text route
  stays the fallback (D33). OCR text never leaves `/tmp` and is deleted with the PDFs; CI tests inject a recorded OCR
  text (no tesseract in CI). B7-2 changes the allowed-source list (CLAUDE.md rule 3, AD10, AD13) in the same PR, only
  with Jay's yes. Prompt rollback = paste the previous prompt (kept in git history).
* **Register rows to update:** Dec8, D8, D33, D64 (item 1, FE OCR), ST7-2, D55, AD14, D17, R.1b, AD10, AD13, D30, D37,
  PLAN-C2-2, O-4, D52, Dec6, D53, D63.
* **Skills:** india-quant-engine (reader, filings); india-745-morning-digest (red-flag rules the reader uses);
  skill-creator / propose_skills (G093 cards); superpowers:test-driven-development.
* **PR split:**
  * **B7-1 `feat/b7-splitter-ocr`** (G004, G003 sidecar check, G007 PDF route, G002 phase 2, G005): new
    `engine/apps_script/splitter.gs`, `engine/news/papers.py`, `engine/news/session_mode.py`, `engine/news/copycheck.py`
    (`OCR_PASS`), `engine/news/output.py`, `engine/config/news_reader.json` (parts, `ocr` block),
    `engine/ops/health_report.py` (cause text); tests `test_news_papers.py`, new `test_apps_script_splitter.py`,
    `test_news_session_mode.py`, `test_b3_health_report.py`.
  * **B7-2 `feat/b7-filings-runner`** (G013, G119 evening and 23:40 fetch) - waits for #1 (a): new
    `engine/news/filings_build.py`, `.github/workflows/daily_run.yml`, `engine/redflags/filings.py` (`MODE`),
    `.github/scripts/outside_timer.gs` (`filingsLate`, unless it already rode in B6-2), `engine/config/nse_filings_feeds.json`
    (G133 terms record), CLAUDE.md rule 3; tests new `test_filings_build.py` (incl. `test_feed_terms_recorded_g133`); register
    AD10 / AD13 rewritten in the same PR.
  * **B7-3 `feat/b7-reader-prompt`** (G021, G025, G026, G009 prompt part, G010 prompt part, G022 probe entry): new
    `engine/news/reader_prompt.txt`, new `engine/tests/test_reader_prompt.py`, `engine/config/redflag_sources.json`,
    `.github/workflows/probe_sources.yml`; with G113 (only if Jay answers #10 by step 12, ST9-4) also `engine/news/schema.json`,
    `engine/news/session_mode.py` and `test_news_session_mode.py::test_printed_page_optional_and_validated` (same PR, no
    extra minutes). Last.
* **Minutes:** 3 x 14 + 3 fix pushes x 12 + news-reader 2 + redflag-probe 2 + probe 2 = about 85 (about 60 without B7-2);
  with #1 (a) the runner route adds about 1 minute per fetch, 3 fetches a weekday (about 65 a month).

**Step 12 changes (13 Dec 2026, review decided in `plan/Gaps_list.md` 18.7; they replace the text above where the two differ):**
* **G004 (B7-1):** each splitter run splits unsplit PDFs one after another while elapsed time < 4 minutes (state in PropertiesService), then stops; `test_apps_script_splitter.py` asserts the elapsed-time guard.
* **G002 phase 2 (B7-1, ST7-2):** OCR page by page (one call per page or a background job) within `news_reader.json` `ocr.max_seconds_per_paper` (pages over the budget stay UNVERIFIABLE_SCANNED); digits normalised (O -> 0, I / l -> 1) before grounding; test "no page or OCR text on stdout" (counts and statuses only). The review's "OCR only flagged pages" is REJECTED (every fact must be grounded, D31).
* **G005:** B7-1 keeps the 09:15 missing-paper reminder and its unit test; the 5-weekday live proof moves to B8.
* **G013 (B7-2):** the ~23:40 fetch runs a new light workflow `filings_fetch.yml` (`ubuntu-slim`, fetch + merge + publish to `filings-facts` only, timeout 5 min), dispatched by the timer's `filingsLate`; `test_workflows_parse.py` covers it (daily_run has only morning / evening / weekly modes).
* **G021 (B7-3):** the one terminal node - depends on G002, G003, G004, G009 (prompt), G010, G025, G026, G113 (if #10 answered); G025 / G026 are built inside it. Test added: `engine/tests/test_reader_prompt.py::test_weekend_exit_unless_hand_started` (G009's prompt part).
* **G093:** the 6 skill cards are delivered right after B7-3 merges (prompt and timeline final), not right after B6 (D63 note).
* **G022 probe (B7):** checks whether BZ rows come at all - the cm-market tool lists EQ, BE, BL, BT, IL, IQ; if not, BZ is recorded NOT_AVAILABLE, never guessed.

### B8 - proof and records

**Goal:** prove B1-B7 on two consecutive real sessions with no hand-started run (Z.1, D46 "operational"); the A2-A5 audits;
the live-price guard and the failure banner seen live; 40 facts spot-checked against the PDFs; the broker import; the 19
lender rows confirmed; the old-record texts, the requirements CSV and Jay's REQ answers recorded; the coverage table
re-run (G110).

| Gap | What changes (files / functions on `main`) | Test written FIRST (file::test - what it asserts; fails on `main` unless marked lock-in) | Size | Register rows to update |
|---|---|---|---|---|
| G091 (B8-1) | `.github/workflows/daily_run.yml` (input + guard), `engine/ops/run_status.py` none. | `test_batch_o_runstatus.py::test_simulate_failure_refused_for_timer_reader_schedule` (fails on main: input absent); live record = run ids in the Z.1 record. | S | B3-3, Dec18, O-5 evidence "seen live <run id>". |
| G011 (B8-1) | `engine/news/output.py` (per-paper start/end time from add-chunk timestamps); a spot-check record format in `engine/ops/` (JSON, no text) | Z.1 record on `daily-log` with >= 40 facts checked and the error rate; unit `test_news_session_mode.py::test_run_report_has_read_times` | S | PLAN-Z1, D31 evidence |
| G103 (B8-1) | `engine/config/universe/classification_overrides.csv` (reviewed_by / reviewed_on of 19 rows). | `test_universe_lists.py::test_no_verify_rows_left` (no "VERIFY" in reviewed_by; fails on main: 19). | S | PLAN-C3-11 -> DONE. |
| G084 (B8 (Z.1)) | no engine code; a rehearsal record file `rehearsal/Z1_<date>.json` on branch `daily-log` (run ids, list time, news state, spot-check results, verdict); plan/Development_SoFar.md gets the Z.1 checklist as its last ops batch. | the record - 2 consecutive `health/<date>.json` with `ok: true`, morning run `trigger reader`/`timer` (not manual), `todays_list.published_ist` <= 10:40, news READ/PARTIAL. | M | PLAN-Z1 -> DONE with run ids; D68, D46, G1 evidence lines updated. |
| G090 (B8 (Z.1)) | none in code; Audit_report.md section per audit; PM section 8 table status moves into plan/. | the audit record (pass lines per audit); A5 also asserted by the existing playwright network check. | M | DL-01..22 (D-19 A2-A5 part), PLAN-Z1. |
| G080 (B8-2) | `website/assets/wealth_core.js:168-200` (`HOLDINGS_ALIASES`, ISIN lookup), latest.json `isin_map` (~12 kB), `website/data/sample_holdings_GROWW_SYNTHETIC.csv` (synthetic rows only), Learn page "Import from broker" steps. | `test_wealth_core.mjs` vector `groww_header_import` - the synthetic broker-header file parses to the same holdings as `sample_holdings_SYNTHETIC.csv`; unknown header -> clear error naming the missing column. | S | PLAN-O001 PARTIAL -> DONE once the real header passes; D6 note. |
| G107 (B8-3) | `PROJECT_MASTER.md:35-38, 47-48, 51, 1000, 2254` (or their new plan/ home) | doc grep in the PR (`"first real run 9 Dec"` absent). | S | P7 evidence. |
| G109 (B8-3) | `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv` (Triage_B4, reason, date). | `test_requirements_csv.py (new file)::test_no_false_nse_blocks_text` (fails on main: rows 7, 15). | S | REQ-4 -> DONE. |
| G111 (B8-3) | `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv`. | CSV test: the 13 rows start with "Superseded" and Full_wording unchanged vs git (fails on main). | S | D10 -> DONE. |
| G115 (B8-3) | `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv`. | CSV test: no "Keep" row without a register ID in the reason; O051 lacks "still to come" (fails on main). | S | none (requirements only). |
| G104 (B8-3) | Step-8 part: `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv` rows V019, V022, V028, V029, V071 after Jay's #8 / #9 answers. Builds = F3. | CSV test 'no Cut row without a register ID of Jay's yes' (fails on main: 5 rows) | S | REQ-2, REQ-3, register row B4-2 |
| G106 (B8-3) | `plan/Audit_report.md` (AR-G01 closed with that text). | record (grep finds the note). | S | none (P7 note). |

* **Order:** B8-1 first (the rehearsal tools); then Z.1 on two consecutive sessions with G090, G011 and G091 on those days;
  B8-2 when Jay has loaded a broker export in his own browser (task #11; the file never leaves his device); B8-3 last, after
  Jay's #8 and #9 answers and the step-12 register.
* **Acceptance:** section 4; plus the Z.1 record on `daily-log` (`rehearsal/Z1_<date>.json`: run ids, list time <= 10:40,
  news READ / PARTIAL, health ok, trigger timer / reader, spot-check >= 40 facts with the error rate); A2-A5 pass lines in
  `plan/Audit_report.md`; the G110 coverage script shows every step-8 row DONE or decided by Jay.
* **Size:** M.
* **Risks / rollback:** the planted failure (G091) runs only with `trigger=manual` and `attempt 1`, before the reader's
  dispatch (~09:20), and fails before any write - 09:20 is inside the quiet window (D74), so how it is started is choice
  #17 (recommended: Jay presses "Run workflow" himself). Z.1 uses the normal daily chain (about 15 minutes a day).
* **Register rows to update:** PLAN-Z1, D68, D46, G1, D31, DL-01..22, B3-3, Dec18, O-5, PLAN-O001, D6, PLAN-C3-11, P7, REQ-4,
  D10, REQ-2, REQ-3, B4-2, D50 (only at the end of step 14).
* **Skills:** superpowers:verification-before-completion; independent audit agent (G090); india-wealth-dashboard (B8-2);
  india-quant-engine (B8-1).
* **PR split:**
  * **B8-1 `ops/b8-rehearsal-tools`** (G091, G011 read times, G103): `.github/workflows/daily_run.yml` (`simulate_failure`
    input + guard), `engine/news/output.py`, `engine/config/universe/classification_overrides.csv` (after Jay confirms the
    19 rows, task #6); tests `test_batch_o_runstatus.py`, `test_news_session_mode.py`, `test_universe_lists.py`.
  * **B8-2 `feat/b8-groww-import`** (G080): `website/assets/wealth_core.js`, `engine/decision/latest21.py` (`isin_map`) +
    contract,
    `website/data/sample_holdings_GROWW_SYNTHETIC.csv` (synthetic rows only), `website/assets/app.js` (Learn steps); test
    vector `groww_header_import`.
  * **B8-3 `docs/b8-records`** (G107, G109, G111, G115, G104 CSV, G106, G090 results): `PROJECT_MASTER.md` texts (or their
    new `plan/` home), `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv`, `plan/Audit_report.md`; new
    `engine/tests/test_requirements_csv.py` (so the PR runs the full CI).
* **Minutes:** 3 x 14 + 3 fix pushes x 12 + market-data verify (B8-1) 5 + news-reader 1 + the planted-failure run 3 = about
  85.

**Step 12 changes (13 Dec 2026, review decided in `plan/Gaps_list.md` 18.7; they replace the text above where the two differ):**
* **G005:** the 5-weekday live proof runs here (the Z.1 days + the next weekdays), recorded in the Z.1 record.
* **G011 (B8-1):** the independent spot-check session runs between 11:15 and 23:59 IST (outside the quiet window, D74); it stays independent of the reader (the review's "check inside finalize" is REJECTED - it would grade itself).
* **G107 + new G136 (B8-3):** instead of patching `PROJECT_MASTER.md` texts, move every still-live part of `PROJECT_MASTER.md` and `RESEARCH_UPGRADE_SPEC.md` into its `plan/` / README home (the G107 corrections applied on the way), then trim both to a pointer header or remove them (CLAUDE.md rule 10, D49); test `engine/tests/test_docs_records.py (new file)::test_no_code_or_workflow_reads_old_records`.
* **G110 + new G137 (B8-3):** the coverage script also cross-checks every CSV `Done` row against open register rows and gap rows; O021, O026 -> Keep (G070); O044 -> Keep (G002, G003); V040 -> Keep (G035); O022 checked against G072; O034, V057, O015 wording corrected; test `engine/tests/test_requirements_csv.py::test_no_done_row_cites_an_open_register_row`.
* **G115 (B8-3):** the CSV test is "every `Keep` row names a register ID or a gap row (Gnnn) in its reason; the 25 standing-rule rows read 'Done (standing rule)' with the rule; O051 lacks 'still to come'" (the first wording would fail on 26 open Keep rows).
* **G091 (B8):** test adds `::test_simulate_failure_ignored_on_retry_attempt_2` (the retry already passes `trigger=retry attempt=2` with no simulate input, `.github/workflows/daily_run.yml:196`).
* **G080 (B8):** Jay types the column names of his export only - never a data row.

### A4 - final independent audit (D46; closes step 13)

As A1, over everything, plus the G110 coverage re-run. Step 13 is complete only when 0 critical / high findings are open,
AR-E01 and AR-N01 are closed with their reproducing tests (D79), and Z.1 passed. Minutes: about 25.

## 8. Order changes against `plan/Gaps_list.md` 18.2 (and why) - 18.2 is corrected in the same PR

The batch order B0a, B0b, B1 ... B8 is kept. Research found no dependency conflict in it: every dependency that points to
a later batch is a planned split - a phase 2 (G001, G002), the IIMA download (G054), a prompt part (G009), a sidecar or
PDF-route part (G003, G007), an after-6-Jan part that waits for G013 (G012, G027), or a recall check (G016; G105 waits for
the G020 recall). Three rows move,
for cost, not order:

1. **G116 (rest) and the new G128 -> first PR of B2 (B2-1).** D80 allowed only the docs-only part before step 13, and D79
   makes B1 the first batch. Every code PR after B2-1 then costs about 14 minutes instead of 23 (D81). (ST8-1)
2. **G092 code part (month-to-date minutes line) -> B2-2 (from B6).** It edits `engine/ops/health_report.py` like G087 / G088
   and makes the minutes visible before the big batches; Jay's billing check is done (D81). (ST8-1)
3. **G127 (found 13 Dec 2026) and G129 (new) -> B6-5;** G128 (new) -> B2-1.

One design adjustment (not an order change): **G040's review PR is opened by Claude's session, not by the market-data job
with `GITHUB_TOKEN`** - a PR opened with that token starts no workflow, so it could never meet the green-checks merge rule
(ST8-4). Stale 18.1 line cites found by the verifier are corrected in this plan's tables (marked "18.1: ..., stale").

**Step 12 (13 Dec 2026):** G117 + G101 from B6-1 to B2-1; G082's price_history split from B6-4 to B4-2 / B4-3; G005's 5-weekday proof from B7-1 to B8; G093's skill cards to right after B7-3; the G021 dependency cycle removed and G053's dependency cut to Jay's #7 (`plan/Gaps_list.md` 18.2 "Step 12").

## 9. New gaps found in step 8 (rows added to `plan/Gaps_list.md` in this PR)

| ID | Gap | Severity | Audit ID | Register | Batch |
|---|---|---|---|---|---|
| G128 | The four verify-only workflows that also run on matching pull requests (market-data, redflag-probe, fundamentals-probe, news-reader) used 248 job-minutes since 5 Dec (14% of all use, re-runs included) and are not in G116's minutes plan; redflag-probe and fundamentals-probe never cancel a superseded PR run (`cancel-in-progress: false`), news-reader has no concurrency group. | low | AR-O25 | D81, D37 (notes) | B2-1 |
| G129 | `engine/algo/algo_backtest.py:590` writes `benchmarks.dir` as whatever path it is given (`str(bdir)`); G122 was closed by the 13 Dec data only, so a hand run with an absolute `--benchmarks` path writes a sandbox path into the committed `algo_stats.json` again (PLAN-6: no runner or sandbox paths in published files). | low | AR-A08 | PLAN-6 (note) | B6-5 |

**Step 12 (13 Dec 2026) - new gaps from the review (rows in `plan/Gaps_list.md`, audit IDs in `plan/Audit_report.md`):**

| ID | Gap | Severity | Audit ID | Batch |
|---|---|---|---|---|
| G134 | Browser stop-loss / trim across a demerger after the factor row clears the flag (broker cost vs adjusted price) | high | AR-W16 | B2-3 |
| G135 | Outside-timer token expiry (HTTP 401) is silent | medium | AR-O26 | B6-2 |
| G136 | `PROJECT_MASTER.md` / `RESEARCH_UPGRADE_SPEC.md` never moved and trimmed | low | AR-G07 | B8-3 |
| G137 | Requirements CSV Done rows against open register rows (O021, O026, O044, V040; O034, V057, O015 wording) | low | AR-G08 | B8-3 |
| G138 | NSE filings fetch truncates a feed silently at 2,000 items | medium | AR-N34 | B3-1 |
| G140 | Special-dividend / rights ex-date drops move stop-losses and the peak | medium | AR-D27 | B2-3 (gate) / B5 (factor rows) |
| G141 | Stocks removed from the Nifty 500 stay buyable while the universe status is only a warning | medium | AR-E15 | B2-3 |
| G142 | SEBI fee in the GST base before 18 Jul 2022 | low | AR-D28 | B5-1 |

G139 (official government feeds, AR-N35) goes to steps 9-10 (F1-1).

## 10. Jay's manual tasks in step 13 (from `plan/Gaps_list.md` section 14)

| When | Task | Gap |
|---|---|---|
| After each merge | Delete the listed merged branches in his laptop Chrome (task #1) | - |
| After B6-2 | Re-paste the outside timer once and run `install()`; confirm on the Triggers page (task #5) | G108, G085, G008, G118 (+ G013) |
| B5 | Allow the one-time PC backfill; sign in where a page asks (task #10) | G042 |
| B6-1 | Tick Settings -> Actions -> General -> "require actions to be pinned to a full-length commit SHA" after the pins merge (G097) | G097 |
| B8 | If choice #17 (b): press "Run workflow" once at about 09:20 on a Z.1 day (daily-run, `simulate_failure`) | G091 |
| B7 | Approve the splitter script once (task #7); paste the final reader prompt once and set the five connectors (task #8) | G004, G021, G025, G026 |
| B8 | Confirm the 19 lender rows in the RBI NBFC XLSX (task #6); load a broker export in his browser (task #11) | G103, G080 |
| Every weekday | Upload FE, ET, Mint, BS by about 09:10 (task #9) | G005 |

## 11. Coverage table (G110) - every step-8 gap row and where it is built

Mechanical check (the same script as step 6): every row whose 18.1 "Goes to" contains 8 is listed once with its batch and
PR; at the end of step 13 each row must be DONE (tests + evidence) or decided by Jay (step 12).

| Gap | Batch / PR | Goes to (18.1) | Status 13 Dec 2026 |
|---|---|---|---|
| G001 | B1-1 | 8 | phase 1 merged 14 Dec 2026 (#92, D86); open - store run of the factor rows, cost split; browser path = G157 |
| G002 | B1-2, B7-1 | 8 | phase 1 merged 14 Dec 2026 (#91, D86); open - OCR (B7-1) |
| G003 | B3-2, B7-1 | 8 | NF-2 part built 16 Dec 2026 (D102); open - sidecar part (RU-1) |
| G004 | B7-1 | 8 | open |
| G005 | B7-1 (reminder) / B8 (5-weekday proof) | 8 | open |
| G006 | B3-1 | 8 | done (NF-1 #103, 16 Dec 2026) |
| G007 | B3-2, B7-1 | 8 | NF-2 part built 16 Dec 2026 (D102); open - PDF route (RU-1) |
| G008 | B6-2 | 8 | open |
| G009 | B2-4, B7-3 | 8 | merged 14 Dec 2026 (#96, D86); open - prompt part rides B7-3 |
| G010 | B3-2, B7-3 | 8 | NF-2 part built 16 Dec 2026 (D102); open - prompt part (RU-3) |
| G011 | B8-1 | 8 | open |
| G012 | B3-1 | 8 | done (NF-1 #103, 16 Dec 2026) |
| G013 | B7-2 | 8 (after Jay's yes) | RU-2 built 16 Dec 2026 (#113, D108), proof mode; open - gate P4 live proof, switch to source (RU-3), optional `filingsLate` timer dispatch (OH-2) |
| G016 | B3-3, B4-3 (rendering) | 8 | NF-3 part built 16 Dec 2026 (D103, `expert_called[]`); open - rendering (SW-3) and the recall count (G011) |
| G017 | B3-3 | 8 | NF-3 built 16 Dec 2026 (D103; industry 143 -> 195 measured); open - committed Nifty 500 snapshot refresh after the first market-data publish run |
| G018 | B3-2, B3-3 | 8 | NF-2 part built 16 Dec 2026 (D102); NF-3 symbol master built 16 Dec 2026 (D103); open - live proof: first market-data publish run |
| G020 | B0b, B3 (ops) | 8 | open |
| G021 | B7-3 | 8 | open |
| G022 | B7-3 | 8 (probe) / 9-10 (series rule) | open |
| G023 | B3-3 | 8 | done (NF-3 PR #108, 16 Dec 2026; probe run 49745143629) |
| G024 | B2-4 | 8 | done (#96, closed in audit A1 14 Dec 2026) |
| G025 | B7-3 | 8 | open |
| G026 | B7-3 | 8 | open |
| G027 | B3-1 | 8 | done (NF-1 #103, 16 Dec 2026) |
| G028 | B2-4 | 8 | done (#96, closed in audit A1 14 Dec 2026) |
| G029 | B2-2 | 8 | merged 14 Dec 2026 (#94, D86); open - needs a real weekend (D62) |
| G030 | B4-1 | 8 | SW-1 built 16 Dec 2026 (#114, D109); open - glossary (SW-3) |
| G031 | B4-1 | 8 | SW-1 engine part built 16 Dec 2026 (#114, D109); open - page note and SAMPLE rows (SW-3) |
| G032 | B2-3 | 8 | done (#95, closed in audit A1 14 Dec 2026) |
| G033 | B2-3 | 8 | done (#95, closed in audit A1 14 Dec 2026) |
| G034 | B2-3 | 8 | done (#95, closed in audit A1 14 Dec 2026) |
| G035 | B4-1 | 8 | SW-1 engine part built 16 Dec 2026 (#114, D109); open - page prompt, node vector, glossary (SW-3) |
| G036 | B5-2 | 8 (run) / 12 (choice) | done (comparison MB-2 #115, 16 Dec 2026; (b) not adopted by D82 #3, RN-1 closed as a record) |
| G037 | B4-1 | 8 | done (SW-1 #114, 16 Dec 2026) |
| G038 | B2-4 | 8 | done (#96, closed in audit A1 14 Dec 2026) |
| G039 | B5-2 | 8 | open - moved to SW-3 (16 Dec 2026, D105 re-plan check; no plan item had it) |
| G040 | B4-2 | 8 | done (SW-2 #123, 16 Dec 2026, D115) |
| G041 | B5-2, B5-3 | 8 | done (MB-3 #118, 16 Dec 2026) |
| G042 | B5-5 | 8 | open |
| G043 | B5 (ops) | 8 | open |
| G044 | B2-3 | 8 | merged 14 Dec 2026 (#95, D86); open - no store run has applied the rows yet; TMPV not stitched |
| G045 | B5-2 | 8 | done (MB-2 #115, 16 Dec 2026) |
| G046 | B5-2 | 8 | MB-2 built 16 Dec 2026 (#115, D110); open - PC_BACKFILL batch row (MB-5) |
| G047 | B5-3 | 8 | MB-3 built 16 Dec 2026 (#118, D112); page lines MB-4 (#122, D114); open - real test 2 waits for G050 (MB-1) |
| G048 | B5-2 | 8 | done (MB-4 #122, 16 Dec 2026, D114) |
| G049 | B5-2 | 8 | done (MB-4 #122, 16 Dec 2026, D114) |
| G050 | B5-1 | 8 | open |
| G051 | B5-4 | 8 | MB-2 reading (#115), MB-4 page line (#122), MB-4b long-fetch code (#125) and the long files (#127, D117) on main 16 Dec 2026; open - the MQVLv 50 file (MB-1) |
| G052 | B0a | 8 (dated: by 31 Dec) | open |
| G053 | B5-3 | 8 (register) / 9-10 (variant engines) | MB-3 registration (#118) and RN-2 replays (#124, D116) built 16 Dec 2026; open - the live marks |
| G054 | B0a | 9-10 (IIMA download: before 6 Jan) | IIMA download done (#93 `8739e39`, D45 DONE); families, walk-forward, 6.12 list built (RN-2 #124, D116); open - the independent audit of the report (Check 2), then R3 / R4 / R8 |
| G055 | B5-2 | 8 | done (MB-2 #115, 16 Dec 2026) |
| G056 | B5-2 | 8 | done (MB-2 #115, 16 Dec 2026) |
| G057 | B5-2 | 8 | MB-2 engine part (#115) and MB-4 page line (#122) built 16 Dec 2026; open - rolling 3-year view and index-fund comparison (MB-1) |
| G058 | B5-1 | 8 | open |
| G059 | B5-1 | 8 | open |
| G060 | B5-1 | 8 | open |
| G061 | B5-1 | 8 | open |
| G062 | B5-2 | 8 | done (MB-2 #115, 16 Dec 2026) |
| G063 | B5-3 | 8 | done (MB-3 #118, 16 Dec 2026; page count with MB-4) |
| G064 | B5-3 | 8 | done (MB-6 #121, 16 Dec 2026, D113: 6 of 6 stock-years equal) |
| G065 | B5-2 | 8 | done (MB-2 #115, 16 Dec 2026) |
| G066 | B0b, B6 (closed) | 8 | closed (nothing to build) |
| G067 | B6-5 | 8 | open |
| G070 | B4-2, B4-3 | 8 | SW-2 block built 16 Dec 2026 (#123, D115); open - planner (SW-3) |
| G071 | B4-1 | 8 / 9-10 (review page) | SW-1 NAV list built 16 Dec 2026 (#114, D109; live proof: first daily run, benchmarks-weekly 19 Dec); open - review page (RN-5), planner (SW-2 / SW-3) |
| G072 | B4-3 | 8 | open |
| G073 | B4-2, B4-3 | 8 | SW-2 engine part built 16 Dec 2026 (#123, D115); open - browser (SW-3) |
| G074 | B4-2, B4-3 | 8 | SW-2 engine built 16 Dec 2026 (#123, D115); open - first market-hours run (gate P7) and browser ticket limit (SW-3) |
| G075 | B4-3 | 8 | open |
| G076 | B6-1 | 8 | open |
| G080 | B8-2 | 8 | open |
| G082 | B4-2 / B4-3 (split) / B6-4 (rest) | 8 | SW-2 part (2) file built 16 Dec 2026 (#123, D115); open - SW-3 switch and copy drop; parts (1), (3) OH-4 |
| G084 | B8 (Z.1) | 8 | open |
| G085 | B6-2 | 8 | open |
| G086 | B0b, B6-5 | 8 | open |
| G087 | B2-2 | 8 | done (#94, closed in audit A1 14 Dec 2026) |
| G088 | B2-2 | 8 | done (#94, closed in audit A1 14 Dec 2026) |
| G089 | B6-2 | 8 | open |
| G090 | B8 (Z.1) | 8 | open |
| G091 | B8-1 | 8 | open |
| G092 | B0b, B2-2 | 8 | merged 14 Dec 2026 (#94, D86); open - first health record with the minutes line still to come; AR-O28 |
| G093 | B7 (cards, right after B7-3) | 8 | open |
| G095 | B2-2 | 8 | done (#94, closed in audit A1 14 Dec 2026) |
| G096 | B2-2 | 8 | done (#94, closed in audit A1 14 Dec 2026) |
| G097 | B6-1 | 8 | open |
| G098 | B6-3 | 8 | open |
| G099 | B2-2 | 8 | done (#94, closed in audit A1 14 Dec 2026) |
| G100 | B6-4 | 8 | open |
| G101 | B2-1 | 8 | done (#90, closed in audit A1 14 Dec 2026) |
| G102 | B6-1 | 8 | open |
| G103 | B8-1 | 8 | open |
| G104 | B8-3 | 8 (CSV) / 9-10 (builds) | open |
| G105 | B0b | 8 | open |
| G106 | B8-3 | 8 | open |
| G107 | B8-3 | 8 | open |
| G108 | B6-2 | 8 | open |
| G109 | B8-3 | 8 | open |
| G110 | all | 8 and 9-10 | open |
| G111 | B8-3 | 8 | open |
| G115 | B8-3 | 8 | open |
| G116 | B2-1 | 8 | done (#90, closed in audit A1 14 Dec 2026) |
| G117 | B2-1 | 8 | done (#90, closed in audit A1 14 Dec 2026) |
| G118 | B6-2 | 8 | open |
| G119 | B3-1, B7-2 | 8 | B3-1 part done (NF-1 #103); 21:30, 23:15 IST and morning fetches (three a weekday, D159) built in RU-2 (#113, D108); open - live proof (gate P4) |
| G120 | B3-1 | 8 | done (NF-1 #103, 16 Dec 2026) |
| G121 | B3-1 | 8 | done (NF-1 #103, 16 Dec 2026) |
| G122 | B6 (closed) | 8 | closed (nothing to build) |
| G123 | B4-1 | 8 | done (SW-1 #114, 16 Dec 2026) |
| G124 | B3-1 | 8 | done (D80) |
| G125 | B1-1 | 8 | done (#92, closed in audit A1 14 Dec 2026) |
| G126 | B2-3 | 8 | done (#95, closed in audit A1 14 Dec 2026) |
| G127 | B6-5 | 8 | open |
| G128 | B2-1 | 8 | done (#90, closed in audit A1 14 Dec 2026) |
| G129 | B6-5 | 8 | open |
| G133 | B7-2 (precondition) | 8 (added in steps 9-10) | done (RU-2 #113, 16 Dec 2026; no feed terms, site ToS only) |
| G134 | B2-3 | 8 (added in step 12) | merged 14 Dec 2026 (#95, D86); open - AR-W17 / G159 |
| G135 | B6-2 | 8 (added in step 12) | open |
| G136 | B8-3 | 8 (added in step 12) | open |
| G137 | B8-3 | 8 (added in step 12) | open |
| G138 | B3-1 | 8 (added in step 12) | fetcher part done (NF-1 #103: note + WARN, `feed_notes`); open - filings pill WARN (SW-3) |
| G140 | B2-3 / B5 | 8 (added in step 12) | merged 14 Dec 2026 (#95, D86); open - AR-E17 / G158; factor rows B5 |
| G141 | B2-3 | 8 (added in step 12) | done (#95, closed in audit A1 14 Dec 2026) |
| G142 | B5-1 | 8 (added in step 12) | open |
| G156 | B5 | 8 (added in step 13 B2) | done (MB-3 #118, 16 Dec 2026) |
| G157 | A1 fixes (D86 step 2) | 8 (added in audit A1) | done (#100, 14 Dec 2026) |
| G158 | A1 fixes (D86 step 2) | 8 (added in audit A1) | done (#100, 14 Dec 2026) |
| G159 | A1 fixes (D86 step 2) | 8 (added in audit A1) | done (#100, 14 Dec 2026) |
| G160 | A1 fixes (D86 step 2) | 8 (added in audit A1) | done (#100, 14 Dec 2026) |
| G161 | A1 fixes (D86 step 2) | 8 (added in audit A1) | done (#100, 14 Dec 2026) |
| G162 | A1 fixes (D86 step 2) | 8 (added in audit A1) | done (#100, 14 Dec 2026) |
| G163 | A1 fixes (D86 step 2) | 8 (added in audit A1) | done (D87, repo public 14 Dec 2026) |

Rows listed: 124 after step 12 (116 + G134-G138, G140-G142; G139 goes to steps 9-10). Before step 12: 116 (106 step-8 rows + the 5 split rows + G054's B0a part + G127, G128, G129 = 115, + G133 added in steps 9-10; G110 itself is the table). Rows going only to steps 9-10 (G014, G015, G019, G068, G069, G077, G079, G081, G112, G113, G114) are in `plan/Future_development.md` (steps 9-10).

## 12. Verification

One independent verifier agent (it wrote none of this file; read-only; skill superpowers:verification-before-completion)
checked the plan on 13 Dec 2026 against `plan/Gaps_list.md` 18.1-18.4, the code on `main` `f095e35` (file:line, parsed with
Python), the register and the GitHub runs API.

* **Passed:** coverage - all 115 rows (106 step-8 rows + 5 split rows + G054's B0a part + G127-G129) are in the batch tables
  and in section 11, each in its 18.2 batch or a move explained in section 8 and mirrored in 18.2; the G001, G002 and G125
  test cells equal the 18.1 Test column string for string; the B1 "Code on main" line numbers; about 50 further file:line
  cites; every 18.3 ordering (G002 phase 1 before G018, G006 before G012 / G119 / G120 / G121, G044 before G126,
  G108 -> G085 -> G008, G045 before the re-runs, G071 before G070, G073 before G082, G117 before G097 / G102); register
  rows exist and the counts table matches a recount; the gaps list and audit report counts match a recount; the minutes
  facts (runs 49032203235 = 12, 49033168399 = 11, 49036092867 = 1; verify-only 248 incl. re-runs); the G044 factors
  0.3742 and 0.9837; no register rule broken; IST only; no new `.md` file besides this allowed one.
* **Must-fix found and fixed:** (1) G129 / AR-A08 cited `algo_backtest.py:589` - the `benchmarks.dir` line is `:590`
  (plan, gaps list, audit report corrected); (2) B4-1 and B4-2 could merge separately while B4-1 emits rule D22e that only
  B4-2 added to the contract (the validator would FAIL the morning list) - D22e and G031's field moved into B4-1, B4-2
  now runs after B4-1, and section 4 item 5 makes this a rule for every additive field; (3) B6-3 could overlap B6-4 on
  `frozen_config.py` / `test_audit_b_f1_config_rules.py` - B6-3 now runs after B6-2 AND B6-4; the 13 importing test
  modules are named.
* **Should-fix found and fixed:** B2-1 would have left ci-log without the pytest tail (the push-run log) - B2-1 now copies
  the PR run's tail (needs `actions: read`); stale 18.1 cites corrected in the plan tables (`ci.yml:79`,
  `redflags/filings.py:58-59`, `quality_lists.py:345`, 45 unpinned refs, `live.py:207-238` for G125 - also in the gap row
  and AR-A06, G099 without `:302`, G124 at `filings.py:49`); the 18.1 text restored for G006, G070, G085, G067; G086 labelled
  B6-5; the G116 test marked new and the 18.1 cell noted; 18.1 batch cells of G116 / G092 and 18.2 B0a / B0b updated; B4-3
  after B4-1 and B4-2; minutes per batch now include every verify-only workflow the paths trigger (total about 1,050);
  18.4 #9 and #15 marked "updated"; G040's review PR moved from `GITHUB_TOKEN` to Claude's session (ST8-4); G091's planted
  failure inside the quiet window listed once as choice #17 (also in `plan/Gaps_list.md` section 13); G018's B3-2 tests on a
  fixture list; register ID `6A-5` (not 6A.5); section 8 lists every planned split.
* **Nits fixed:** docs-only PR cost wording; 248 / about 1,780 minutes (re-runs included); the G124 test file; new-file
  mark for `test_universe_classify.py`; G007's B7 test reuse said; coverage shows G009 / G010 prompt parts in B7-3; the G027
  grep note; `engine/universe/backfill.py` in B5-5; contract file named for additive fields; the G097 settings tick in
  section 10; G128 test wording "never a run on main"; AR-O25 links PLAN-C3-1; "register row B4-2" in G104; the D74
  stricter reading said in section 0.
* **Not re-checked by the verifier:** pytest and the dry run (the lead ran them on a fresh clone of `f095e35`, header of
  this file); HEGAM's factor (read in the build session); outside sources not re-read in step 8 (18.5 dates stand).

