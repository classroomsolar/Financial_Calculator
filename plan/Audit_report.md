# MarketMind - Audit report (every unresolved audit issue, with its proposed fix)

**Workflow step 5 (Jay, 12 Dec 2026).** Read `plan/Decision_Register.md` first. This file lists every audit issue that is
still OPEN on `main` (`4058743`, 12 Dec 2026), one row per issue, with a short proposed fix. Deep research on each fix
is step 7; the gaps list (step 6) builds on this file. All times IST.

> **28 Dec 2026:** of the 14 points (register D213-D228, `plan/Plan.md` 3y, 3z) points 2 and 9 to 14 are live since 28 Dec 2026, point 8 for the 500; points 1 and 3 to 7 are decided, not built. Audits from now on (D229): Audit 0 (= AI Studio audit #4) has read `main` with everything live since 28 Dec: section 17, fixed on 29 Dec 2026; Audit 1 came after Batch 3, Audit 3 comes after Batch 9; Audit 2 is dropped (Jay, 31 Dec 2026, D258). Every audit reads everything built from the start to that day (D231). **Audit 1 (from 30 Dec 2026): section 18.**

## 0. How this report was made and how to read it

**Sources (all re-checked against the code, config, workflows and data branches on `main` 4058743):**

| Code | Source | Items checked |
|---|---|---|
| 9D | 9 Dec 2026 audit, 91 findings (BT-01..10, CODE-01..18, DATA-01..18, OPS-01..24, WEB-01..21); Claude doc "MarketMind audit report and build plan, 9 Dec 2026"; `PROJECT_MASTER.md` 7.1 | 91 (19 split into a fixed part "a" and an open part "b") |
| AA | Audit A (12 Dec, main cec357d): `PROJECT_MASTER.md` 10.17, `RESEARCH_UPGRADE_SPEC.md` 16.1, PRs #53-#55 | 14 IDs + remainders |
| AB | Audit B (12 Dec, main c4f9587): `PROJECT_MASTER.md` 10.20, PRs #64-#66 | 12 |
| BA | 6D.2 backtest audit BA-1..BA-3: `PROJECT_MASTER.md` 10.19, `RESEARCH_UPGRADE_SPEC.md` 16.3 | 3 |
| SPEC | Open items in `RESEARCH_UPGRADE_SPEC.md` sections 14, 15, 16 | all |
| HO-C | 12 Dec read-only audit, 49 rows (Project doc `claude/HANDOVER_2026-12-12.md` section C) | 49 (C30, C40, C44 split) |
| HO-D | 12 Dec reader failures, 9 rows (handover section D) | 9 |
| OBS / 3A15 | `plan/Development_Report.md` section 5 observations 1-43 and 3A.15 defects 1-13 | 56 |
| REG | Register rows (PARTIAL / NOT DONE / INVESTIGATE) whose notes describe a bug or a wrong build | 23 |
| NEW | Fresh read-only audit of everything changed since Audit B: PRs #63-#71 (`298ca24..4058743`) and the three 12 Dec `latest.json` commits | whole diff |

**Rules applied.**
* **D78:** items CUT with Jay's own yes are left out (REQ-1: O002, O005, O037, O039, O040, V060, V061, V026; Dec12;
  D38-4; D38-5; D9; R16). Every item cut WITHOUT Jay's own yes is included (splitter, theme expansion, per-strategy
  evidence and sub-ledgers, variants 3-5, PC backfill, batch 7, axe, MQVL, V022/V028/V029, V019/V071, R9 ...).
* One issue = one row. Where several sources found the same problem, they share one row and all source IDs are named.
* **Kind:** BUG (code does the wrong thing), WRONG_BUILD (built against a decision), GAP (decided but not built),
  OPS (an operation or Jay's manual task not done or not proven), DOC (documents or wording).
* **Severity:** critical = can give a wrong BUY / SELL / EXIT or a wrong published number today, or leak private data;
  high = breaks or silently weakens the daily chain, or live output goes against a decision Jay made; medium = wrong or
  missing behaviour with limited effect, or a decided feature only partly built; low = docs, wording, hygiene, a missing
  test for code that works.
* Evidence = `file:line` on `main` 4058743, a commit, a run id or a data-branch file. "DevRep obs N" = `plan/Development_Report.md` section 5.
* "Jay's task" = only Jay can do it (his Google, Vercel or GitHub billing login). Choices only Jay can make are marked
  "Jay decides" and go to him as options in steps 7-8 (D78 notes).

## 1. Summary

| Severity | Open rows |
|---|---|
| critical | 0 |
| high | 4 |
| medium | 13 |
| low | 2 |
| **Total open** | **19** |

**"Old records" (29 Dec 2026, #282, D234):** 27 rows moved to section 9 because their gap is closed: 19 = 46 - 27, counted by script. `PROJECT_MASTER.md:n` and "spec n" in this file mean the last full texts (`git show c107f56:<file>`).

**Job 5 (24 Dec 2026, #255):** AR-N34 and AR-D28 closed and moved to section 9: 46 = 48 - 2.

**AI Studio audit #1 (register D170): section 14** - 104 findings: 16 already fixed, 13 wrong, 18 Jay's decision, 57 new (43 to fix, 14 closed without a fix).

**Full audit of 21-22 Dec 2026 (register D149): section 13** - 147 findings, 141 fixed, 1 open (10-11, the final clean-up), 5 decided by Jay on 22 Dec 2026 (13.3, register D159-D167). The table above counts only the older rows of sections 2-8: 23 of them were closed long ago or by this work and moved to section 9 (71 - 23 = 48); AR-N26 stays open with G136.

**Check 3 (19 Dec 2026, register D145):** four independent read-only auditors (website, engine, operations / news, research / records), each in its own fresh clone of main `1c77e0f`, plus the lead's gate reads: 20 new rows - high AR-D39, AR-O30; medium AR-O31, AR-N45, AR-A09; low AR-N46, AR-E21, AR-D40, AR-D41, AR-A10, AR-W23, AR-W24, AR-W25, AR-O32, AR-O33, AR-O34, AR-O35, AR-G13, AR-G14, AR-G15. No critical issue. AR-G13 named about 20 rows that were really closed; Batch H recounted (below).

**Batch H - Check 3 fixes (20 Dec 2026, register D146):** 19 of the 20 Check 3 rows closed with their PRs (#213-#223 and this records PR; AR-O31's fix #216 is built, its live proof is the chained weekly run of Sat 26 Dec 2026); AR-N45 stays open (G273, inside GR-4 on Wed 23 Dec). AR-G13's list: 18 rows moved to section 9 with the closing PRs named in their gap rows (AR-W01, AR-W03, AR-W04, AR-W05, AR-W06, AR-W08, AR-W10, AR-W11, AR-W20, AR-E04, AR-E09, AR-D14, AR-D17, AR-D18, AR-D19, AR-A02, AR-A04, AR-N18); AR-D11 cut to its index-fund part (stays open); AR-W07 split - the axe part closed as AR-W07a, the A6 hand check stays open, because its gap G076 is still part-built (AR-G13 had listed it as closed) [High - G076 row read]. Open: 108 - 19 - 18 = **71** (high 9, medium 35, low 27), recounted from the tables of sections 2-8.

Closed since the audits (fixed, with evidence): section 9 (38 rows added at the top 20 Dec 2026 by Batch H, D146: 19 Check 3 rows, the 18 AR-G13 rows and AR-W07a; AR-N13 added 18 Dec 2026 by records batch E, D143; 196 rows after the Check 2 fix batch, 17 Dec 2026: 27 of the 28 Check 2 issues closed by #134-#141 and the Check 2 fix records PR (AR-G10, AR-G12), plus AR-W01a, the ticket part of AR-W01 (#139) - AR-W20 stays open (DH-5), AR-W01 stays open for the planner (SW-3); 168 rows after Check 2, 16 Dec 2026: AR-E04a and AR-E09a, the engine parts SW-1 #114 had fixed, found closed by Check 2 - AR-E04 and AR-E09 stay open for their website parts; 166 rows after batch 2 part 1, 16 Dec 2026 - recounted from the table, which held 160 before it, not the 159 recorded after DH-1 and MB-3: AR-D24 closed by #121 (MB-6), AR-D10, AR-D12 by #122 (MB-4), AR-E14 by #123 (SW-2), AR-D22 by #118 + #124 (MB-3, RN-2), and AR-N18 split - its engine part AR-N18a closed by #126 (NR-2), the display part stays open; 159 rows after DH-1 and MB-3, 16 Dec 2026: AR-D01, AR-D21, AR-D29 closed by #118; 156 rows after RU-2, SW-1, MB-2, 16 Dec 2026: AR-N33, AR-E10, AR-E11, AR-D05, AR-D08, AR-D09, AR-D20, AR-D25, AR-W14 closed by #113-#115, and AR-N21, closed by NF-3 #108 but left open in its records; 146 rows after NF-1, 16 Dec 2026: AR-N10, AR-N11, AR-N28, AR-N29 closed by #103; 142 rows after the A1 fixes, 14 Dec 2026: AR-E16, AR-E17, AR-W17, AR-E18, AR-O28, AR-O29 closed by #100; before that 136 after audit A1 and D87: AR-G09 and AR-O22 closed when the repo went public; AR-E01, AR-N01 and 18 more closed on evidence; AR-N30, AR-A01, AR-A05 closed 13 Dec 2026; AR-W12 and AR-W13 closed in step 7 PART A, 12 Dec 2026). Out of scope by D78: section 10.

**No critical issue is open** since the A1 fixes (14 Dec 2026, #100: AR-E16 closed). The record of the two critical issues below is kept. **The two critical issues** - Jay, 12 Dec 2026 (register D79): named in the step 6 gaps list, researched in step 7,
put in the FIRST batch of `plan/Development_SoFar.md` (step 8) and built first in step 13, each with a test that
reproduces it; no plan or build is complete while either is open:
* **AR-E01** A held stock with an unadjusted demerger is still ranked on the false price drop, so the weekly rank exit
  can give a false SELL (live file: HINDUNILVR, HEGAM, VEDL flagged and ranked 116 / 342 / 399). [Medium - the false
  drop is shown by the flag; whether it alone pushed each rank below 40 was not re-computed]
* **AR-N01** A newspaper red flag read only from a scanned page (no text layer) skips the grounding and copy checks, yet
  can still become CONFIRMED and give SELL / EXIT (12 Dec: 81 of 82 FE items scanned; FE gave 11 of the 20 red flags, all
  unresolved to a symbol that day, so no live false SELL yet). [High - no red-flag code reads UNVERIFIABLE_SCANNED]

## 2. News engine, reader, NSE filings, red flags (AR-N)

| ID | Issue (plain words) | Kind | Severity | Evidence | Proposed fix | Register row | Source |
|---|---|---|---|---|---|---|---|
| AR-N05 | The reader does not deliver facts every weekday: facts on 1 of 3 weekdays 9-11 Dec (10 Dec NO_PAPERS, 11 Dec no run - shared usage limit). | OPS | high | `origin/news-facts:runs.log` (no 11 Dec line; 10 Dec NO_PAPERS); register D55, AD14 (DevRep 3B.4) | Find each failure's cause and fix it for the next run (WR3); keep heavy work out of the quiet window (AR-G02); alert (AR-N06) | D55, AD14, D17, D72 | 9D OPS-07b, HO-C1 |
| AR-N06 | No alert by 10:30 when a weekday has no news-facts: the health check's due time is 10:45 and its runs are 11:41 / 11:45, after the list. | GAP | medium | `engine/ops/health_report.py:46` (`READER_DUE` 10:45); `.github/workflows/health_check.yml:20` (11:41 cron; ~11:45 timer; neither slot has run yet - first Mon 14 Dec) | A 10:30 check (outside timer) that alerts when `news-facts/runs.log` has no line for today | D64, PLAN-MON | HO-D7 |
| AR-N09 | Full read of 95 pages / sections with four verifiers finished in about 14 minutes - to be checked against "full read, no time box". | OPS | medium | DevRep obs 17 | Spot-check facts against the PDFs in the Z.1 rehearsal (AR-O01) | D31, PLAN-Z1 | OBS-17 |
| AR-N12 | Free NSE-filings route after 6 Jan not built: a GitHub runner got HTTP 200 on all 6 feeds (11 Dec, and 12 Dec 11:17 IST, run 48938092591), `filings_fetch.py` exists, but the daily job reads only branch `filings-facts`; after 6 Jan only SEBI / RBI / IBBI can CONFIRM a flag (emergency SELL weak). Jay decides R.1b (new daily source). | GAP | medium | `.github/workflows/daily_run.yml:238-245`; `RESEARCH_UPGRADE_SPEC.md:688-701` (14.1); `engine/news/filings_fetch.py` | Jay decides R.1b; then a GitHub fetch step + deterministic input builder + publish to `filings-facts` | R.1b, D30, D37, D20 | HO-C8, HO-C7, SPEC-14.1-a |
| AR-N14 | Website full articles not built (D51): headline feeds give titles and links only. | GAP | medium | `engine/news/feeds.py:12-15`; `engine/config/news_feeds.json` | Daily runner job reading every line of every free article (paywalled = headline, PAYWALLED), facts only; allowed-source list updated in the same PR | D51 | HO-C9 |
| AR-N27 | NSE Announcements feed holds only the current day (179 items at 11:17 on 12 Dec, all from 00:03 that day); the 09:30 fetch misses filings made after the close. | BUG | high | `origin/probe-results:filings_headline_probe/2026-12-12_48938092591.json` | Fetch also in the evening and 19:40, 21:30, 23:15 IST (was ~23:40); merge by seen-set (with R.1b) | D30, R.1b | step 7 research |
| AR-N35 | No official government news source (PIB, CCI, MCA) is probed or used, though AD10 allows probed official sources and they keep lawful full-text news alive after 6 Jan. | GAP | medium | `engine/config/redflag_sources.json`; pib.gov.in/ViewRss.aspx (13 Dec 2026) | Probe and add with a terms record (gap G139, F1-1). | D51, AD10 | AI Studio review, step 12 (13 Dec 2026) |

## 3. Decision engine, sell rules, Today's list, expert scorecard (AR-E)

| ID | Issue (plain words) | Kind | Severity | Evidence | Proposed fix | Register row | Source |
|---|---|---|---|---|---|---|---|

## 4. Data store, backtest, paper ledger, costs and tax (AR-D)

| ID | Issue (plain words) | Kind | Severity | Evidence | Proposed fix | Register row | Source |
|---|---|---|---|---|---|---|---|
| AR-D04 | Demerger ratio row type missing (TATAMOTORS -> TMPV unresolved, the letter not found in a primary copy) and two renames not joined (SAMMAANCAP; TMPV). | GAP | medium | `engine/universe/ca_overrides.py:22, 35` (no ratio type); `engine/config/corporate_action_overrides.json` (1 row); register AB6-1 note | Find the company / NSE letter; add the reviewed ratio row type with its first row; join the renames once read in a primary source | Dec16, AB6-1 | HO-C23, 9D DATA-02b, SPEC-16-c |
| AR-D07 | Switch-on tests 2 and 3, the sunset rule and the 12-month warning not built; the model's after-tax value (realised lots by FY, tax on redeeming open positions, investor dividend slab tax - BA-1) is missing, so test 2 is NOT_COMPUTED. At the 30% slab the backtest lead over NIFTY 50 TRI falls from 0.52 to about 0.1 point. | GAP | medium | `engine/decision/paper_clock.py:235-238` (test2 NOT_COMPUTED); `engine/backtest.py:1759` (flag only); `website/data/performance_evidence.json:90` | Build the model after-tax value (slab as a dated assumption), tests 2-3, sunset and the 12-month warning before the 12-month mark | D39, B4-6, BA-1 | HO-C25, BA-1 |
| AR-D13 | Index-fund tax shadow not computed: TER and exit load null and no fund chosen yet (AMC web pages read 11 Dec; factsheet PDFs never tried), so the "Nifty 50 index fund after costs and tax" comparison is NOT_COMPUTED. Batch H note (20 Dec 2026, #221 `8f6485b`, G267, D146 (13)): exit loads for 11 of 14 funds read from each scheme's SID, and `index_fund_shadow()` now computes for all three indices; the published evidence shows it only after the next hand re-run of `backtest_evidence.py`, so the row stays open until then. | GAP | medium | `engine/config/costs_tax.json:293-313` (TO_FILL, null); `PROJECT_MASTER.md:2075` | Dated TER / exit load from AMC factsheet PDFs (primary pages) | D38-8, 6A-8, B4-10, D25 | HO-C24, SPEC-16-a |
| AR-D15 | 2027 NSE holiday list and the Jan-Mar 2027 PPF rate not added (due 31 Dec): every 2027 weekday counts as a session (stale data after each holiday from 26 Jan); the PPF rate expires on the first run whose data date is after 2026-12-31 (2027-01-01 if that is a session) and the health check goes red (`engine/ops/expiry.py:54`; `engine/ops/health_report.py:332-334`). | OPS | medium | `engine/config/nse_holidays.json` (2026 only); `engine/decision/calendar.py:67-73`; `engine/config/costs_tax.json:316-322` (valid_until 2026-12-31); live note HOLIDAY_LIST_MISSING_2027 | Add both from official sources (NSE circular; Finance Ministry notification) as dated, sourced entries before 31 Dec | PLAN-REN, AUD-B-11 | 9D CODE-11b, 9D DATA-15, AB AUD-B-11, HO-C40a, SPEC-15 |
| AR-D16 | Statutory rates sourced to a broker or news page (STT, GST: zerodha.com; LTCG exemption: freefincal; 87A: taxguru; PPF: Business Standard, SECONDARY); stamp-duty notification S.O. number not read. | DOC | low | `engine/config/costs_tax.json:24, 35, 139, 231, 264, 322`; spec 15 stamp duty | Re-source each to the Act / CBDT / gazette / Finance Ministry notification | P5, AUD-B-11 | 9D DATA-16, HO-C40b, SPEC-15-c |

## 5. Algo engine (AR-A)

| ID | Issue (plain words) | Kind | Severity | Evidence | Proposed fix | Register row | Source |
|---|---|---|---|---|---|---|---|

## 6. Website (AR-W)

| ID | Issue (plain words) | Kind | Severity | Evidence | Proposed fix | Register row | Source |
|---|---|---|---|---|---|---|---|
| AR-W07 | The A6 UX / accessibility check by hand (keyboard, focus, phone) has not been done; the axe part is closed (AR-W07a in section 9: #163 `0a6aa36`, axe 0 serious / critical in the CI browser check). Jay's task (Plan section 4). | GAP | medium | Plan section 4 (A6 hand check row, Jay's task); gap G076 (part-built: axe pass done); `PROJECT_MASTER.md` section 8, A6 | Jay runs the A6 hand check | PLAN-3 | HO-C28 |
| AR-W09 | broker statement -> holdings.csv mapping never tested on a real export. | GAP | low | register PLAN-O001 PARTIAL | Mapping guide + test on an anonymised export | PLAN-O001, D6 | HO-C42 |

## 7. Operations, workflows, schedules, security (AR-O)

| ID | Issue (plain words) | Kind | Severity | Evidence | Proposed fix | Register row | Source |
|---|---|---|---|---|---|---|---|
| AR-O01 | No weekday has run the full automatic chain (0 of 3: 9, 10, 11 Dec; 10 Dec news MISSING - no papers; 11 Dec no reader run and no morning list; Saturday 12 Dec also news MISSING); the Z.1 real-weekday rehearsal has never run. | OPS | high | DevRep 4.3, obs 31; `origin/daily-log:health/2026-12-11.json` ("morning list ... not published"); register PLAN-Z1 NOT DONE | Fix AR-E02, AR-N05; run Z.1 on a real weekday with no hand-started run | G1, D68, PLAN-Z1, D46 | OBS-31, HO-C19, HO-C27 |
| AR-O02 | Outside timer only half proven: the only timer run is the Saturday weekly (run 48926632365); no weekday 19:05 / 22:05 / 10:45 run shows trigger "timer"; Jay's re-paste of the script and the 5-trigger `install` (AUD-B-03) not verified; GitHub's own crons ran 10-17 hours late. | OPS | high | `gh api .../daily_run.yml/runs` (one "weekly trigger timer"); `.github/workflows/market_data.yml:82-83`; `daily_run.yml:60-61`; DevRep obs 32, 33 | Check the Apps Script triggers page (5 triggers) and the next weekday run titles; record | D41, O-1, Dec7, R12, AUD-B-03 | 9D OPS-05, OBS-32, AB AUD-B-03 |
| AR-O09 | Daily monitoring workstream: no review record; the 11 Dec failures have no investigate / fix entry. | GAP | medium | `origin/daily-log` (only `daily_log.txt`, `health/`, `logs/`); `origin/daily-log:health/2026-12-11.json` | Review record file on `daily-log` with investigate -> fix -> verify entries (no new scheduled task, D53) | PLAN-MON, D46 | HO-C14 |
| AR-O10 | Audits A2-A5 never run end to end (Audit B checked code only); A8 (first 10 live days) and A9 (W11) of DL-01..22 not done either. | GAP | medium | register DL-01..22 (D-19), PLAN-Z1 | Run A2-A5 by an independent agent during Z.1 | DL-01..22, PLAN-Z1, D46 | HO-C49 |
| AR-O26 | An expired outside-timer token (HTTP 401) is only logged inside Apps Script; nobody is told, and the daily chain falls back to hours-late crons. | OPS | medium | `PROJECT_MASTER.md:385-399, 479` | E-mail Jay once a day on any non-200/204 dispatch (gap G135, B6-2). | D41, Dec18 | AI Studio review, step 12 (13 Dec 2026) |

## 8. Documents and records (AR-G)

| ID | Issue (plain words) | Kind | Severity | Evidence | Proposed fix | Register row | Source |
|---|---|---|---|---|---|---|---|
## 9. Closed - fixed since the audits (with evidence)

Every row was re-checked on `main` 4058743. "a" = the fixed part of a split finding (its open part is named).

| Source ID | Issue (short) | Evidence it is fixed |
|---|---|---|
| AR-N02 | Pages go missing with no alarm: 12 Dec BS text ends at printed page 14 (the run report still counts 31 of 31 text sections read and records no PDF page count for a text-route file; the 20-page total is in the handover only) and the paper was only PARTIAL; ET shows 14 page markers for a paper of about 26 pages (possible same cut, not proven). No check compares the last page read with the paper's page count. | G003 closed before 29 Dec 2026, the row had stayed here (D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-N03 | PDF splitter not built (decision 8; cut inside D43 without Jay's own yes, reversed 12 Dec). Every file over 10 MB goes by the text route and is PARTIAL at best: ET, Mint and BS were PARTIAL on 12 Dec. | G004 closed before 29 Dec 2026, the row had stayed here (D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-N04 | Mint completeness cannot be proven: no page markers in its text; 10 of 16 sections were Lounge. | G007 closed before 29 Dec 2026, the row had stayed here (D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-N07 | Reader run record and the work disagree (12 Dec). Corrected 13 Dec 2026 (step 13 B0b; read in Jay's Chrome from the task's run page and its session `session_01QmBocdNMHrhLkCFK8Duk2i`): the Saturday 09:49 run is listed **Completed** and IS the session that did the work (filings 09:52, facts 10:03, dispatch 10:04). Its own report says its first attempt was stopped mid-command by Jay and restarted from step 1 in the same session (published once); `list_triggers` keeps only that first attempt's end (FAILED, RUN_ERRORED, 09:50:12). Agents cannot start this task (`fire_trigger` refused: created via http_api) and the cron is Mon-Fri, so the Saturday run was most likely started by Jay with "Run now" [Medium]. The real reader loss was Fri 11 Dec 09:36: run page error "You've hit your 5-hour limit" (reset 14:20 IST). | G009 closed before 29 Dec 2026, the row had stayed here (D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-N08 | A reader run stopped mid-way once (restart was clean); the cause is not recorded and no stage is tested as restart-safe. | G010 closed before 29 Dec 2026, the row had stayed here (D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-N17 | SpiceJet (9 flags on 12 Dec) was not matched to a symbol: the resolver knows only the Nifty 500 names and aliases (34 items, 24 distinct names unresolved on 12 Dec; SpiceJet 11 items). | G018 closed 29 Dec 2026 with "Old records" (#282, D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-N23 | Morning runs started by the reader are logged as "trigger manual" (the dispatch sends only `mode`), so reader starts cannot be told from hand starts. | G025 closed before 29 Dec 2026, the row had stayed here (D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-N24 | Reader task vs docs: the task has 4 connectors (GitHub, Drive, NSE cm-market, nse-bhavcopy), its prompt allows 3, PM 6 lists 2, the register (Dec6) names 5 incl. Claude Code Remote; the prompt installs `pypdf` unpinned (CI pins 7.3.0); the handover said the task is not agent-editable, the live record shows Jay's account owns it with an updatable prompt; on 12 Dec the reader wrongly said no website check exists. | G026 closed before 29 Dec 2026, the row had stayed here (D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-N25 | Reader prompt v2 ("read every line, not headings"; splitter parts; web facts) not yet pasted into the 09:30 task. | G021 closed before 29 Dec 2026, the row had stayed here (D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-N26 | Code and config still say NSE blocks GitHub (filings modules, feeds config), though a runner got HTTP 200 on all six feeds on 11 Dec. | G027 closed before 29 Dec 2026, the row had stayed here (D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-D02 | 106 symbols still miss 7,913 sessions (mostly 2022-24 PSU winners), recorded as gated, not repaired; 102 of 500 live rows carry `SOURCE_SERIES_COLLISION` (gaps within the S4 limit), incl. NTPC, PFC, IRFC and 4 of the 20 BUY rows (PETRONET, MAHABANK, COFORGE, PERSISTENT). | G042 closed 29 Dec 2026 with "Old records" (#282, D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-D03 | The fixed past-member walker was never run: 15 past members (incl. HDFC, PEL) still PARTIAL; the audited report flags SURVIVORSHIP_PARTIAL. | G043 closed before 29 Dec 2026, the row had stayed here (D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-D06 | The store labels its series "daily-use adjusted, not backtest-approved", yet the backtest reads it (D15: backtest history is human-reviewed). | G046 closed 29 Dec 2026 with "Old records" (#282, D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-D23 | 6E research families (D44), R3, R4, R8 and the one-time IIMA factor-data download not scheduled (IIMA window closes 6 Jan); walk-forward validation (O034) not applied to the rank model. | G054 closed before 29 Dec 2026, the row had stayed here (D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-A03 | R2 (demote about 12 strategies, drop gap-up continuation and squeeze) waits for the per-strategy numbers. | G069 closed before 29 Dec 2026, the row had stayed here (D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-W02 | Mutual-fund coverage thin: one NAV published; MF review (O024, O025, V037) not planned. | G071 closed 29 Dec 2026 with "Old records" (#282, D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-O04 | The weekly benchmarks refresh has never run (not even 12 Dec): TRI files end 2026-12-08, so the paper clock's index lines will be MISSING; published texts still say "no refresh job yet" and the survivorship text in the live manifest is out of date. | G086 closed before 29 Dec 2026, the row had stayed here (D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-O11 | The live-price guard has never run in market hours; the failed-run banner and automatic retry (O-5) have never run live (`run_status.json` NONE). | G091 closed 29 Dec 2026 with "Old records" (#282, D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-O13 | Project skills out of date: at least two descriptions describe the old timeline (india-quant-engine: 07:00 reader; india-745-morning-digest: 10:30 digest publishing filings); DevRep obs 27 names four; skill bodies are outside the repo. | G093 closed before 29 Dec 2026, the row had stayed here (D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-O20 | 19 VERIFY lender rows (12 nbfc, 7 other_financial) not confirmed. Jay's task. | G103 closed before 29 Dec 2026, the row had stayed here (D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-O21 | Requirements cut by Claude without Jay's yes: V022 hourly refresh, V028 / V029 studies of other sites and calculators (REQ-2); V019 / V071 called moot (REQ-3). **Part fixed 18 Dec 2026 (MG-4, D143):** Jay's yes D82 #8 / #9 recorded, V028 / V029 desk study in `plan/Future_development.md` section 14; left: the CSV wording (PF-3, G104). | G104 closed 29 Dec 2026 with "Old records" (#282, D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-G01 | Audit A finding AUD-A-11 is recorded nowhere (PM 10.17 lists 01-10, 12, 13, 02b; not in the register, spec 16.1, PR bodies #53-#55, comments or commit messages): it may be an unfixed finding. | G106 closed before 29 Dec 2026, the row had stayed here (D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-G03 | Status texts still wrong: "first real run 9 Dec" (a real 2.0 run was committed 7 Dec, 2.1 since 8 Dec); PM section 1 cites `caf51a4` and branch `samples`; PM section 13 says the old key is "still in git history"; D36-D45 dated "10 Dec evening" though PR #41 merged 10 Dec 11:33; PM 1 still asks Jay to upload papers in parts under 10 MB (against Dec8); PM 9 calls the W8 order tickets "Planned" (built in PR #50). | G107 closed 29 Dec 2026 with "Old records" (#282, D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-G04 | Tests and workflows depend on PROJECT_MASTER section 5 (the Apps Script source of truth and the runbook), which CLAUDE.md rule 10 says will be trimmed or removed. | G108 closed 29 Dec 2026 with "Old records" (#282, D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-G06 | Requirements rows still to re-class: REQ-4 blocked rows (O006 / O014 "blocked" is false; O012 now D51). (REQ-3 is in AR-O21.) | G109 closed 29 Dec 2026 with "Old records" (#282, D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-G07 | `PROJECT_MASTER.md` and `RESEARCH_UPGRADE_SPEC.md` are never moved into `plan/` and trimmed by any batch, though CLAUDE.md and D49 require it. | G136 closed 29 Dec 2026 with "Old records" (#282, D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-G08 | The requirements CSV marks O021, O026, O044 and V040 Done against open register rows, and O034 / V057 / O015 carry wrong wording. | G137 closed 29 Dec 2026 with "Old records" (#282, D234): proof in the gap row of `plan/Gaps_list.md` |
| AR-N34 | The NSE filings fetch cuts a feed at 2,000 items without any note (`raw[:max_items]`); the 11 Dec peak had 1,871. | G138 closed: note since NF-1 #103, the WARN on the page #255 (D185, 24 Dec 2026) |
| AR-D28 | The SEBI turnover fee sits in the 18% GST base from 2017, but GST on SEBI fees applies only from 18 Jul 2022. | G142 closed: #255 (D184, 24 Dec 2026), SEBI circular of 18 Jul 2022 cited |
| AR-D11 | Docs promise an index-fund comparison that the report does not give (Sortino and the rolling 3-year view are given: Sortino since MB-2 #115 / MB-4 #122; the rolling 3-year gap since #210 `245be75` regenerated `performance_evidence.json` - Batch H records, D146 | G057 closed: the index-fund lines are in the evidence and on the page (`115bf20`, `e3450ed`; 22 Dec 2026) |
| AR-N15 | Not every expert-called stock is analysed: calls are shown only beside rank rows, list rows come from the rank band only; 12 Dec only 3 calls (all Blue Star), 0 from ET / FE / Mint; no recall check against the PDFs. | G016 closed: NF-3 (D103) and SW-3c #169 show and analyse every called stock (moved here 22 Dec 2026, finding 10-8) |
| AR-N16 | Theme expansion not built (decision 23; cut by D43 without Jay's own yes), and 357 of 500 universe rows have no industry, so theme and sector routing miss companies. | G017 closed: #143, industry 195 of 500 (moved here 22 Dec 2026, finding 10-8) |
| AR-N19 | ASM / GSM / ESM surveillance lists never probed (no URL configured). | G022 closed: NR-3 #192, D137 (4) (moved here 22 Dec 2026, finding 10-8) |
| AR-N31 | D51's full-article web reading conflicts with the sites' own terms: Business Standard forbids robots / scripts that scrape content and requires obeying robots.txt; HT Digital (Mint) bans robots and scrapers except search engines. The planned design checked rob | G130 closed: NR-1 #187, terms gate (moved here 22 Dec 2026, finding 10-8) |
| AR-N32 | The D32 headline feeds carry no terms record (`news_feeds.json` proves HTTP 200 only); HT's terms put its RSS feeds in scope and say separate feed terms may apply. | G131 closed: NR-1 #187, terms records (moved here 22 Dec 2026, finding 10-8) |
| AR-E05 | Expert hit rates are shown with no 20-call gate (R9). | G031 closed: SW-1 #114 and the page note (moved here 22 Dec 2026, finding 10-8) |
| AR-E13 | Momentum divides each window's return by that window's own volatility while the code calls it "NSE-index style" (NSE uses one 1-year volatility). | G039 closed: SW-3c #169 (moved here 22 Dec 2026, finding 10-8) |
| AR-A07 | Derived post-tax excess fallback disagrees with the stats file's own post-tax comparison by about 1.2 points (ma_cross_20_50: -2.52 derived vs -3.69 file). | G127 closed: OH-5 #185 (moved here 22 Dec 2026, finding 10-8) |
| AR-A08 | `algo_backtest.py:590` writes `benchmarks.dir` as whatever path it is given; G122 was closed only by the 13 Dec data, so a hand run with an absolute path brings a sandbox path back into the committed stats file. | G129 closed: OH-5 #185 (moved here 22 Dec 2026, finding 10-8) |
| AR-W15 | MF overlap (O024) for active funds has no allowed source (rule 3: AMFI NAVAll and MFapi give NAVs only); only index-fund overlap is possible (niftyindices lists). | G132 closed: RN-5 #157 (moved here 22 Dec 2026, finding 10-8) |
| AR-O14 | Workflow actions pinned by tag (`actions/checkout@v7`, `setup-python@v7`, artifact `@v4`), not by commit SHA. | G097 closed: OH-1 #144 (moved here 22 Dec 2026, finding 10-8) |
| AR-O15 | Live paths still import legacy modules (`build_latest.py` for holidays, NAVs, sessions; `market_engine.ema`). | G098 closed: OH-3 #184 (moved here 22 Dec 2026, finding 10-8) |
| AR-O17 | Frozen-fixture tests: the helper claims an "entries never overlap" rule that does not exist; the "frozen copy unedited" test checks 4 fields, not a hash; live cost values have no plausibility range (0.2 typed as 2.0 passes CI). | G100 closed: OH-4 A #160 (moved here 22 Dec 2026, finding 10-8) |
| AR-O19 | Some work went straight to `main` without a PR (e.g. `9b7cdb6`); branch protection is not available on this private plan. | G102 closed: OH-1 #144, G279 #217 (moved here 22 Dec 2026, finding 10-8) |
| AR-O24 | Apps Script text expects HTTP 204 from a workflow dispatch; GitHub now returns 200 with the run ID. | G118 closed: OH-2 #156 (moved here 22 Dec 2026, finding 10-8) |
| AR-E03 | Weekend runs replace Friday's list (D62): on Sat 12 Dec the weekly (09:13), manual morning (10:05, FINAL) and catch-up evening (12:23, PROVISIONAL) runs each committed `latest.json`; the last put a PROVISIONAL list over the FINAL one for the same close. The ev | G029 closed: #94; no list commit on the weekend 19-20 Dec 2026 (moved here 22 Dec 2026, finding 10-8) |
| AR-W16 | After a reviewed demerger price-factor row clears the flag (G044), the browser compares the broker's average cost with the adjusted price and peak, so a false or late stop-loss alert is possible on a lot bought before the ex-date. | G134 closed: #95; DEMERGER_ADJUSTED live on 4 stocks (moved here 22 Dec 2026, finding 10-8) |
| AR-D27 | Special dividends and rights issues are not back-adjusted (only SPLIT / BONUS) and drops under 12% are not flagged, so stop-losses and the peak can move toward a SELL on a fall the holder did not suffer. | G140 closed: #95, #100; rights = G211 (moved here 22 Dec 2026, finding 10-8) |
| AR-N45 | After GR-4 the Gemini import will start the morning run on Saturdays and Sundays too: `morning_dispatch()` checks only `mode == gemini_script`, weekend reading is on by default (D142 (1)), and a reader-started morning run has no skip check, so a weekend run wi | G273 closed: `9d4344e` (05-12) (moved here 22 Dec 2026, finding 10-8) |
| AR-O12 | GitHub Actions minutes of the private repo unknown (billing API shows 0); the $0 spending limit unconfirmed. Jay's task (Billing page). | G092 closed: D81, D87, minutes line live (#213) (moved here 22 Dec 2026, finding 10-8) |
| AR-G05 | Batch R report due to Jay by 24 Dec not finished (R.1b, R.4 open). | G105 closed: R.1b and R.4 answered 13 Dec 2026 (D82) (moved here 22 Dec 2026, finding 10-8) |
| AR-N20 | R.3 filings-headline probe has 2 runs of the 5 weekday runs it needs before it stops on 24 Dec (one hand dispatch; one Friday cron delivered on Saturday, so only one on a weekday). | G020 closed as a record: 5 weekdays collected; source forbidden (D144) (moved here 22 Dec 2026, finding 10-8) |
| AR-D39 | Market-data spot check failed the whole store on an old bar NSE's lookup no longer serves (all four Fri 18 Dec slots). | Fixed by #214 (`6824a74`, Batch H, D146 (1); gap G271): draws only bars inside the lookup window (target session minus 54 months); a None / unreadable answer = UNVERIFIABLE + a seeded replacement draw (at most 10); fail when more than 20% of the checks end unverifiable (SPOT_CHECK_UNVERIFIABLE, exit 4); a real price difference still fails. Fresh clone of the branch `3383 passed, 2 skipped in 1112.99s`, dry run PASS schema 2.1. |
| AR-O30 | Morning, weekly and algo-stats runs used a VERIFY-FAILED market-data store with no marker. | Fixed by #222 (`62bb883`, Batch H, D146 (2); gap G272): morning and weekly runs read `market-data-prev` (the last verified store) with the note STORE_FALLBACK_PREV naming the rejected head; no verified store -> `no_new_buys` STORE_NOT_VERIFIED; algo-stats skips; checked on the live heads (prev `9850781` VERIFIED-OK chosen over `7ee4c3e` VERIFY-FAILED). Fresh clone of main `6824a74` + #222 `3412 passed, 2 skipped in 996.60s`. Plain-words text of the two codes = new gap G284. |
| AR-O31 | Gate P9: benchmarks-weekly ran three times on Sat 19 Dec; the same-day gate key did not move on a no-new-rows run and `mf_tracking.json` changed every run. | Fix BUILT by #216 (`5de166a`, Batch H, D146 (10); gap G086): every completed run writes manifest `last_checked_ist`, the gate keys on the newer of it and `retrieved_at_ist`; a `computed_at_ist`-only change of `mf_tracking.json` is dropped; a NO_CHANGE run commits the one stamp line at most once per IST day. **Live proof = the chained weekly run of Sat 26 Dec 2026 (gate P9 re-read)**; G086 stays BUILT (open) until then. |
| AR-N46 | The Google News guard could be got round (trailing dot, www., country domains, a re-added dropped feed, a redirect). | Fixed by #215 (`3362f5e`, Batch H, D146 (5); gap G278): host normalised (percent-decode, IDNA, lower case, trailing dot); news.google.<any TLD> and every subdomain refused; a `dropped_feeds` id cannot be re-added; the host is checked before any redirect is followed. Not covered: an https -> http redirect (not asked by AR-N46) [Medium]. |
| AR-E21 | Two code comments still named the retired `build_latest`. | Fixed by #219 (`324eed8`, Batch H, D146 (9); gap G283). |
| AR-D40 | The model's trial count left out the 16 RN-3 'half at 1R' comparison runs. | Fixed by #220 (`f31213e`, Batch H, D146 (3); gap G275): `algo_runs` 56, trials by the rule 1,385 (published 1,369 until the next evidence run regenerates the two files); comparison runs count in n_trials only. |
| AR-D41 | The verdict / page equality test checked only part of the two files. | Fixed by #220 (`f31213e`, Batch H, D146 (3); gap G276): it also compares `benchmark_return_pct_per_year`, `window_*` and the reading line; 10 planted drifts caught. |
| AR-A09 | The losing-streak alarm showed RED too early and AMBER never, when the worst streak is below p95. | Fixed by #220 (`f31213e`, Batch H, D146 (3); gap G274): AMBER above p95, RED only above max(worst, p95); the validator recomputes `streak_level` with the same rule (lead fix `1055a98`). |
| AR-A10 | Two parts of G153's spec were not built: the model backtest's own losing streak and the health-report amber. | Fixed by #220 (`f31213e`, model part: `model_losing_streak` block, written by the next evidence run, MISSING until then) and #213 (`f3fcf0b`, health check `strategy_streaks` AMBER, watch only) - Batch H, D146 (3), (7); G153 closed. |
| AR-W23 | With free cash as the limit, the BUY tickets filled it to the rupee with no room for buy charges. | Fixed by #218 (`864db47`, Batch H, D146 (4); gap G277): each ticket fits quantity x limit + buy charges in the cash left; audit case A 60, B 39, Rs 99,117.55 <= Rs 1,00,000. |
| AR-W24 | The `setup_grade_split` help gave the wrong start date of the sector-index history. | Fixed by #218 (`864db47`, Batch H, D146 (9); gap G283): glossary date corrected through the generator. |
| AR-W25 | Two `wealth_core.js` comments contradicted the code (tick rounding, SELL rounding). | Fixed by #218 (`864db47`, Batch H, D146 (9); gap G283). |
| AR-O32 | The direct-push check never ran on a cancelled push run and checked only the head sha. | Fixed by #217 (`31b88af`, Batch H, D146 (6); gap G279): its own workflow `direct_push_check.yml` (no concurrency group), every commit in before..after must belong to a MERGED PR; live runs 50545723126, 50545733022, 50545742394, 50545753312, 50545762574 all success. |
| AR-O33 | The health check priced Actions minutes as a private repo (false warning). | Fixed by #213 (`f3fcf0b`, Batch H, D146 (7); gap G280): public repo = one line 'standard runners are free (D87)', no price, no hold. |
| AR-O34 | A MISSING timer slot blamed the outside timer when an older script is installed. | Fixed by #213 (`f3fcf0b`, Batch H, D146 (7); gap G281): the note names an older timer script and the re-paste. The re-paste itself stays Jay's task (G085). |
| AR-O35 | The Saturday weekly list was never kept as a dated copy. | Fixed by #223 (`663f1cf`, Batch H, D146 (8); gap G282): `history/<date>_weekly.json.gz` on `history-log`, never published (D62 unchanged), never deploys. |
| AR-G13 | The audit report listed as open about 20 rows whose gap rows were closed. | Fixed by the Batch H records PR (D146 (9); gap G283): the 18 rows below moved here with their closing PRs (AR-D11 cut to its index-fund part; AR-W07 split - axe part AR-W07a closed, the A6 hand check stays open because G076 is still part-built); summary recounted. |
| AR-G14 | Records behind the code: G057's rolling part, Plan's DH-6 row, #203 and #204 unrecorded. | Fixed by the Batch H records PR (D146 (9); gap G283): G057's rolling 3-year part closed; DH-6 CLOSED in Plan 3b (G148, D136 (4)); #203 `f5dcd6c` and #204 `013cc4b` recorded in Development_Report 3A.43. |
| AR-G15 | The engine commit of the audited G252 report (`84e73b6`) is not on GitHub. | Fixed by the Batch H records PR (D146 (9); gap G283): `245be75` (merged #210) recorded beside `84e73b6` as the commit that reproduces the report exactly (Development_Report 3A.40, register D144 note). |
| AR-W01 | Planner suggested 25% in the stock model with no switch-on check (planner part). | Fixed by SW-3b #166 (`01fe9b9`, D129 (1); gap G070 CLOSED): the satellite share goes to the stock model only when `switch_on` is MET; the ticket part was AR-W01a (#139). Moved here by the Batch H records PR (AR-G13). |
| AR-W03 | Weight and trim alert per holdings row, not per stock. | Fixed by SW-3 tail #174 (`0e8df8a`, D132 (d); gap G072 CLOSED). Moved here by the Batch H records PR (AR-G13). |
| AR-W04 | Trailing stop on holdings saw only about 260 sessions. | Fixed by SW-3b #166 (`01fe9b9`, D129 (2); gap G073 CLOSED): `highestCloseSince` reads `peak_staircase` first. Moved here by the Batch H records PR (AR-G13). |
| AR-W05 | Holdings never got a live price for SELL / TRIM tickets. | Fixed by SW-3b #166 (`01fe9b9`, D129 (3); gap G074 CLOSED). Moved here by the Batch H records PR (AR-G13). |
| AR-W06 | 'i' help missing on planner and XIRR inputs; most glossary terms had no formula. | Fixed by SW-3 tail #174 (`0e8df8a`, D132 (e); gap G075 CLOSED). Moved here by the Batch H records PR (AR-G13). |
| AR-W07a | (axe part) No axe accessibility check in CI. | Fixed by OH-4 part B #163 (`0a6aa36`; gap G076, axe pass): axe-core in the CI browser check, 0 serious / critical. The A6 hand check stays open as AR-W07 (section 6). Split here by the Batch H records PR (AR-G13). |
| AR-W08 | Batch T tax features not built. | Fixed by RN-6 #186 (`dd0e436`, D136; gap G077 CLOSED). Moved here by the Batch H records PR (AR-G13). |
| AR-W10 | Morning guide and dated latest.json history not built. | Fixed by MG-1 #202 (`f7a287d`) + WEB-1 #200 (`495cde6`), D141 (gap G081 CLOSED). Moved here by the Batch H records PR (AR-G13). |
| AR-W11 | latest.json fetched with no-store and carried the runner's absolute path. | Fixed by OH-4 part A #160 (`d70918b`, parts 1 and 3) and SW-3d #170 (`11747df`, part 2), D128 (8), D130 (gap G082 CLOSED). Moved here by the Batch H records PR (AR-G13). |
| AR-W20 | Risk-sized tickets could add up to about 111% of the stock-model capital. | Fixed by DH-5 #161 (`36f8393`, D128 (9); gap G205 CLOSED). Moved here by the Batch H records PR (AR-G13). |
| AR-E04 | Scorecard glossary text still described the open price (website part). | Fixed by SW-3 tail #174 (`0e8df8a`, D132; gap G030 CLOSED); engine part AR-E04a. Moved here by the Batch H records PR (AR-G13). |
| AR-E09 | D22e sell-review prompt, vector and glossary term missing on the page (website part). | Fixed by SW-3 tail #174 (`0e8df8a`, D132 (a)-(c); gap G035 CLOSED); engine part AR-E09a. Moved here by the Batch H records PR (AR-G13). |
| AR-D14 | No Nifty500 Multifactor MQVLv 50 TRI file. | Fixed by MB-1 #197 (`a16cc37`, D139; gap G051 CLOSED). Moved here by the Batch H records PR (AR-G13). |
| AR-D17 | No own NSE exchange charge for 1 Apr - 30 Sep 2024. | Fixed by MB-1 #197 (`a16cc37`, D139; gap G059 CLOSED). Moved here by the Batch H records PR (AR-G13). |
| AR-D18 | IPFT contribution not modelled. | Fixed by MB-1 #197 (`a16cc37`, D139; gap G060 CLOSED); the browser side by #225 (G263, Batch H). Moved here by the Batch H records PR (AR-G13). |
| AR-D19 | Two weekly T-bill results not entered. | Fixed by MB-1 #197 (`a16cc37`, D139; gap G061 CLOSED). Moved here by the Batch H records PR (AR-G13). |
| AR-A02 | Per-strategy evidence (R1 bar) not computed or shown. | Fixed by OH-5 #185 (`648539a`, D136; gap G067 CLOSED). Moved here by the Batch H records PR (AR-G13). |
| AR-A04 | Per-strategy algo paper sub-ledgers not built. | Fixed by RN-3 #195 (`a426899`, D139) + WEB-1 #200 (`495cde6`, D141) (gap G068 CLOSED). Moved here by the Batch H records PR (AR-G13). |
| AR-N18 | Stock detail did not show the news vs filings agreement (website part). | Fixed by SW-3c #169 (`7b8a765`; gap G019 CLOSED): `filing_match` / `filing_ref` / reason on Today red flags and Stock detail; engine part AR-N18a. Moved here by the Batch H records PR (AR-G13). |
| AR-D30 | Look-ahead in the backtest's series-review exclusion: an unreviewed `CA_RESIDUAL_ABOVE_12PCT` date reused the demerger window, so a holding was sold 20 sessions before a price jump the run could not yet know; this rule alone decided criterion 2. | Fixed by #140 (`4f23730`, D122): `engine/backtest.py` `Engine._init_series_review` - excluded from the residual date T on, never before (unranked from T's close while T is in the lookback, a stock held at T's close sold at T+1's open, no buy T+1..T+20); the unadjusted-demerger rule unchanged; the 12 rows reviewed under D15 in `engine/config/series_review.json` (10 CLEARED; PNBHOUSING and MAHLOG EXCLUDE, unadjusted rights, flag SERIES_REVIEW_EXCLUDED:2); tests `test_backtest.py::test_series_review_exclusion_starts_at_the_residual_date_never_before`, `::test_series_review_change_leaves_the_demerger_rule_unchanged`, `::test_reviewed_exclude_row_is_excluded_and_labelled_not_pending`, `::test_walk_forward_real_engine_never_uses_bars_after_train_end`. Re-run (engine `4f23730`, market-data `bbf7a36`, `--end 2026-12-11`; `backtest-log` `1d292a0`): basis post-tax CAGR 11.55%, max drawdown -24.90%, Sharpe 0.400, Sortino 0.529, FAIL [1] (C2 passes); RN-1 mode (b) still below (a) (10.47% vs 11.55%), so (a) stays. The Performance page block (`website/data/performance_evidence.json` `latest_rerun`) names the audited re-run since #141 `03035f8` (AR-D36, gap G200). Re-audit (india-backtest-auditor, fresh session, 17 Dec 2026 about 03:10 IST): AUDIT_CONFIRMED for both re-run reports (`..._mb2.json` `88b87a1c...`, `..._rn2_families.json` `5abb5db1...`, `backtest-log` `1d292a0`, engine `4f23730`) - re-runs byte-identical, CAGR, drawdown, Sharpe, Sortino, costs (Rs 59,045.42) and tax (Rs 36,633.38) recomputed; verdict FAIL [C1] only (C1 needs 12.41%, misses by 0.86 points; C2 passes by 0.41); manual check M4 passes (no change before any T: all 12 rows set pending, and 6 planted flags on real holdings signalled at T and sold at T+1's open); findings low only. (gap G194). |
| AR-E19 | A display-only field could stop the whole list: the sector-trend state was decided on unrounded closes but re-derived by the validator from the rounded numbers, and any validator error meant no latest.json. | Fixed by #136 (`6b0ad6e`, D123 (2)): `engine/decision/sector_trend.py` `rounded()` + `state_of()` decide on the published 2-decimal numbers and the validator calls the same `state_of`; `engine/run_daily.py` `publish_gate` (`OPTIONAL_DISPLAY_FIELDS`, `display_field_of`, `_drop_display_field`) - an error naming only an optional display field (sector_trend, case_against, filing_match, live_prices) drops that field on every row with its rules line and a WARNING, recomputes the list hash and validates again (at most one round per field); a core error still writes nothing; tests `test_sector_trend.py::test_rounding_tie_engine_and_validator_agree`, `::test_one_state_helper_used_by_engine_and_validator`, `test_run_daily_publish.py::test_only_a_display_error_drops_the_field_and_publishes`, `::test_a_core_error_still_writes_nothing`, `::test_a_core_error_mixed_with_a_display_error_still_fails`, `::test_drop_display_fields_cascades_and_recomputes_the_hash`, `::test_live_prices_and_filing_match_are_droppable` (gap G192). |
| AR-N36 | Check 2 of the case against (RESULTS_SOON) counted a day as 'read' when the Board Meetings feed was `stale_source` or the runner file had no `events` list, so after 30 such days 'no notice' would be published as checked and clear. | Fixed by #135 (`72cfba3`, Check 2 fix batch; D118 (9) note): `engine/decision/redfeed.py` `load_events` - a day counts only when the file is valid and not FAILED, the Board Meetings state is in `COVER_STATES` (ok / quiet) and `events` is a list; the skip note names the reason; tests `test_redfeed_events_coverage.py::test_stale_source_days_are_never_read_as_checked_and_clear`, `::test_failed_missing_or_unknown_board_meetings_state_is_not_a_read_day`, `::test_a_pre_nr2_file_without_events_is_not_counted`, `::test_ok_and_quiet_days_with_an_events_list_still_count`. Effect: the earliest 'checked and clear' moves to about 18 Jan 2027 [Medium - depends on the live runner files] (gap G183). |
| AR-N37 | The Gemini facts files were shared by link straight from Gemini's output; the 12-word quoted-run rule and the schema length limits ran only on the runner, after sharing. | Fixed by #138 (`740f2b0`, D123 (5); D99 (6), D100 (4) notes): `tools/apps_script/gemini_reader.gs` `cleanItem_` inside `normaliseChunk_` - a quoted run over 12 words drops the summary or cuts a short field to 12 words, every text field is cut to the `engine/news/schema.json` maxLength (table `TEXT_MAX`), fields outside the schema are not written, `trimSummary_` 40 words; the import's copy check stays (defence in depth); tests `test_gemini_reader_script.py::test_ar_n37_text_limits_equal_the_engine_schema`, `::test_ar_n37_copy_rule_numbers_equal_the_import`, `::test_ar_n37_normalised_chunk_is_within_every_limit`, `::test_ar_n37_facts_file_in_drive_holds_no_long_quote`. Live only once Jay re-pastes the script (`plan/Plan.md` section 4) (gap G184). |
| AR-N38 | The GR-3 comparison counted a weekday with no upload (both readers NO_PAPERS) toward `weekdays_compared` and `ready_for_gr4_review`. | Fixed by #134 (`f925099`, D123 (1)): `engine/research/reader_compare.py` `compare_day` sets `counted` only when the same paper is READ or PARTIAL on both sides; `days_compared`, `weekdays_compared` and `ready_for_gr4_review` count counted days only (`days_both_published` keeps the old count); tests `test_reader_compare.py::test_no_upload_weekdays_do_not_count`, `::test_a_day_counts_only_when_one_paper_is_read_on_both_sides` (gap G185). |
| AR-N39 | GR-3 agreement was too loose: one shared number made a pair agree, a side with no numbers agreed, and stock-call action / red-flag type were never compared. | Fixed by #134 (`f925099`, D123 (1); D101 (4) note): `field_numbers`, `field_states`, `pair_state` - entry / target / stop (value; levels) compared field by field, exact set equality after the module's normalisation; new buckets `numbers_one_sided` and `action_type_differs` (stock-call action, red-flag type, judged only when both sides have a value); only `matched` counts toward `number_agree_pct`; tests `test_reader_compare.py::test_target_differs_with_same_entry_is_not_agree`, `::test_gemini_with_no_numbers_is_one_sided_not_agree`, `::test_buy_vs_sell_is_action_differs`, `::test_red_flag_type_differs_is_counted`, `::test_every_item_lands_in_exactly_one_bucket_with_the_new_buckets` (gap G186). |
| AR-D31 | The trial count of the RN-2 report (133) left out the same-window full-grid runs and used a floor of 54 where the Step 4 report had 111, so the deflated Sharpe used too few trials. | Fixed by #140 (`4f23730`, D123 (7); D116 (14) note): `engine/research/backtest_evidence.py` `load_trial_history`, `trial_inventory` cumulative over every report given with `--trial-history` (identical monthly series OR identical window + CAGR + Sharpe count once), `STEP4_FLOOR` 111, flag TRIAL_HISTORY_NOT_GIVEN without history; `backtest.py --trial-history`; tests `test_b2_rerun_stats.py::test_trials_without_history_use_the_step4_floor_and_are_flagged`, `::test_trial_history_is_cumulative_and_identical_series_count_once`, `::test_evidence_uses_the_trial_inventory_recorded_in_the_report`, `::test_same_run_with_and_without_its_series_counts_once`, `test_backtest.py::test_report_records_trial_inventory_with_and_without_history`. Re-run: 943 trials with the 4 earlier reports on `backtest-log` (the MB-2 report records 920), quoted for both reports as a cautious upper bound - the 17-trial difference is the 17 W5 algo strategies counted as a constant (`backtest_evidence.py:57`), and the same setup run again on newer data counts again (re-audit note; D123 (7)); deflated Sharpe 0.1825 at 920 / 0.1856 at 943 - fails at any count. Re-audit 17 Dec 2026 (fresh india-backtest-auditor session): AUDIT_CONFIRMED for both re-run reports. (gap G195). |
| AR-D32 | The live ledger replay put an unreadable dividend row of a held stock into `income.unparsed` with no flag, so the model NAV left it out silently. | Fixed by #137 (`6c15e9a`): `engine/decision/ledger.py` `_income_step` flags `DIVIDEND_AMOUNT_UNPARSED:<sym>` (one per symbol; kept once per symbol and ex-date in `income.unparsed`); `engine/decision/pipeline.py` `model_cash_income.unparsed_count`; tests `test_b4_paper_clock.py::test_unparsed_dividend_of_a_held_stock_is_flagged_never_silent`, `test_check2_ledger_guards.py::test_unparsed_dividend_of_a_held_stock_is_counted_in_model_cash_income`. Not yet shown on the website (gap G213) (gap G196). |
| AR-W18 | When `price_history.json` could not be written, the old file stayed and a new latest.json was committed beside it (different `data_asof`). | Fixed by #136 (`6b0ad6e`, D123 (3)): `engine/run_daily.py` `_remove_price_history`, `write_price_history` (old file removed before the write and on any fault), `check_price_history_asof` (its `data_asof` must equal latest.json's, else removed with a WARNING); `.github/workflows/daily_run.yml` stages the deletion (`git rm -q --cached --ignore-unmatch`); a validator FAIL leaves the old consistent pair untouched; tests `test_run_daily_publish.py::test_a_bad_doc_removes_the_old_price_history_file`, `::test_publish_check_removes_a_price_history_of_another_data_date`, `::test_run_daily_never_publishes_beside_a_stale_price_history`, `::test_a_good_doc_replaces_the_old_price_history_file`, `test_decision_workflows.py::test_a_removed_price_history_is_removed_on_main_too` (gap G203). |
| AR-W01a | (ticket part) Since DH-2 the risk-sized BUY quantity and the model ticket took the full stock-model amount as capital while the engine's `switch_on` block was NOT_MET, and nothing on the row said so. | Fixed by #139 (`0e982d8`, D123 (6); D39, D115 (5)): `website/assets/wealth_core.js` `switchOnGate` inside `orderTicket` - MET only when `status` is MET and tests 1-3 are each MET (the validator's rule); anything else fails closed: BUY quantity null with the text 'model only, 0% real money until switch-on (D39)', GTT numbers still shown, SELL / TRIM never gated; `app.js` passes the block; vectors `switch_on_gate` SW1-SW8, `order_ticket` OT6; test `test_website_v4.py::test_buy_quantity_shows_only_while_switch_on_is_met`. The planner part stays open as AR-W01 (SW-3; gap G070). |
| AR-N40 | The D106 (3) pass mark was computed nowhere, and rates were rounded to 0.1 before Jay compared them with the bar. | Fixed by #134 (`f925099`, D123 (1); D106 (3) note): `gr4_pass(days)` over the last 5 counted weekdays, unrounded ratios compared in whole numbers; criteria `red_flags_only_claude_zero`, `red_flags_type_differs_zero` (added, D123 (1)), `stock_calls_gemini_found_ge_0_90`, `stock_calls_number_agree_ge_0_95`, `papers_fully_read_on_4_of_5_days` (Gemini side), plus `enough_days` and `met`; 'every miss has a known cause' cannot be computed and is listed in `not_computed`; tests `test_reader_compare.py::test_gr4_pass_ratios_are_not_rounded_before_comparison`, `::test_gr4_pass_uses_only_the_last_five_counted_weekdays`, `::test_gr4_pass_red_flag_missed_or_type_differs_fails`, `::test_gr4_pass_fully_read_on_four_of_five_days`, `::test_gr4_pass_not_met_with_fewer_than_five_counted_weekdays`, `::test_gemini_fully_read_flag_per_day`, `::test_report_carries_the_gr4_pass_block` (gap G187). |
| AR-N41 | The GR-1 budget, block and quota tests checked only constant text; nothing ran `readerTick` / `readBlock_`. | Fixed by #138 (`740f2b0`): node-vm behaviour tests on a synthetic Apps Script harness (`engine/tests/gs_harness/apps_script_env.js`): `test_gemini_reader_script.py::test_ar_n41_one_tick_sends_two_blocks_and_counts_each_before_sending`, `::test_ar_n41_read_block_counts_the_request_first`, `::test_ar_n41_daily_budget_is_never_passed`, `::test_ar_n41_per_day_429_stops_the_day_at_once`, `::test_ar_n41_per_minute_429_does_not_stop_the_day`; each of the audit's four planted breaks fails at least one of them (builder's mutation run, not kept) (gap G188). |
| AR-N42 | GR-1 split path: an early failure in `splitInTwo_` lost its real cause, and `stopTimer_` never trashed the halves of a split paper still PENDING. | Fixed by #138 (`740f2b0`, D123 (5); D99 (7)): `splitInTwo_` starts with `Promise.resolve().then(...)`; `trashHalves_` called from `finishPaperIfDone_` and `stopTimer_`; `restartToday` takes the halves of a re-opened paper back out of the trash; tests `test_gemini_reader_script.py::test_ar_n42_early_split_failure_records_the_real_cause`, `::test_ar_n42_drive_download_error_records_the_real_cause`, `::test_ar_n42_stop_timer_trashes_the_halves_of_a_pending_split`, `::test_ar_n42_restart_today_takes_the_halves_back_from_the_trash` (gap G189). |
| AR-N43 | A malformed day manifest crashed the Gemini import or exhausted its memory. | Fixed by #138 (`740f2b0`): `engine/news/gemini_import.py` `GS_MAX_PAGES` 1000, `MAX_TOTAL_PAGES` 2000, `MAX_FILE_INDEX` 99, `_entry_problem`, `_block_problem`, `_doc_problem` - a bad entry or unread block makes that paper FAILED ('manifest entry rejected: ...'), the other papers go on; tests `test_gemini_import.py::test_ar_n43_huge_total_pages_fails_that_paper_fast`, `::test_ar_n43_string_file_index_fails_that_paper`, `::test_ar_n43_unread_block_without_last_fails_that_paper`, `::test_ar_n43_bad_entry_types_fail_that_paper`, `::test_ar_n43_bad_unread_blocks_fail_that_paper`, `::test_ar_n43_unread_block_of_no_known_paper_is_dropped_and_named`, `::test_ar_n43_page_cap_is_twice_the_script_max_pages` (gap G190). |
| AR-N44 | The runner counted identical raw items inside one feed as separate items in the P4 proof record. | Fixed by #135 (`72cfba3`): `engine/news/filings_fetch.py` `parse_feed` drops identical raw items (same `item_id`) before the 2,000 cap, note 'duplicates dropped: N'; `engine/news/filings_build.py` `feed_counts` adds `duplicates_dropped` to the proof record (the D108 (8) judge rule unchanged); tests `test_filings_fetch.py::test_identical_raw_items_are_dropped_inside_parse_feed_and_counted`, `test_filings_build.py::test_proof_record_counts_distinct_items_and_the_duplicates_dropped`, `::test_proof_check_on_a_sample_log_is_locked_in` (synthetic log). The same PR pins the clock of `test_filings_fetch.py::test_window_flags_stale_failed_and_empty`, which failed on main from 17 Dec 2026 because it read the real clock (sweep: gap G214) (gap G191). |
| AR-E20 | The `build` docstring still called sector against case-against check 9 (check 7 since DH-3b). | Fixed by #136 (`6b0ad6e`): `engine/decision/todays_list.py` `build` docstring says check 7 (D121 (1)); test `test_sector_trend.py::test_build_docstring_names_sector_against_check_7` (gap G193). |
| AR-D33 | RN-2 family 5 hard-coded its comparator as MISSING although the Alpha Low-Vol 30 TRI is in the manifest since #127; `paper_clock.json` V5 said it was compared with that TRI. | Fixed by #140 (`4f23730`; D116 (8) note): `backtest.tri_comparator` (same coverage rule as the benchmark section) in `families_study`, MISSING only when the file is absent or does not cover the window; `engine/config/paper_clock.json` V5 text (the clock mark compares with the model replay only, the report with the model and the TRI); tests `test_backtest.py::test_family5_compared_with_alpha_lowvol_tri_when_present`, `::test_family5_tri_missing_only_when_absent`. Re-run: TRI 13.01%, family 5 9.20% (post-tax family vs pre-tax index). Re-audit 17 Dec 2026 (fresh india-backtest-auditor session): AUDIT_CONFIRMED for both re-run reports. (gap G197). |
| AR-D34 | `test_backtest_and_live_rank_identical` could not fail (it compares a wrapper with itself), and no test ran `live_engine_agreement`. | Fixed by #140 (`4f23730`; D110 (1) note): the existing `test_backtest.py::test_rank_order_matches_rank_universe` already feeds `scoring.rank_universe` (6 of 8 cases fail with the audit's alphabetical mutation); new `::test_live_engine_agreement_identical_on_fixture_store` (3 dates identical, fails with the same mutation); no production change. Re-audit 17 Dec 2026 (fresh india-backtest-auditor session): AUDIT_CONFIRMED for both re-run reports. (gap G198). |
| AR-D35 | The pipeline guards around the MB-3 income source and the paper clock had no pipeline-level fault test. | Fixed by #137 (`6c15e9a`, D123 (4)): `test_check2_ledger_guards.py::test_income_source_and_paper_clock_faults_never_stop_the_list` (list built, validator PASS, notes PAPER_CLOCK_FAILED and MODEL_INCOME_FAILED, `performance.paper_clock` FAILED, `model_cash_income.flags` [INCOME_ERROR]); the income guard in `engine/decision/pipeline.py` now writes the run note MODEL_INCOME_FAILED and the flag (before: a `::warning::` only) (gap G199). |
| AR-D36 | The MB-2 report file was never pushed to `backtest-log`, its inputs could not be rebuilt, and the Performance page block named that run. | Fixed after #140 and by #141 (`03035f8`, 17 Dec 2026): the re-run reports are on `backtest-log` commit `1d292a0` - `backtest_2026-12-11_758aced727_4f237304_mb2.json` (report_sha256 `88b87a1c...`, inputs_sha256 `758aced7...`) and `..._rn2_families.json` (`5abb5db1...`), with their run logs; re-audit AUDIT_CONFIRMED 17 Dec 2026; D110, D116 and D122 point at them; #141 makes `website/data/performance_evidence.json` `latest_rerun` name the MB-2 re-run (status AUDIT_CONFIRMED, FAIL [C1]), the glossary `latest_rerun` entry and the pill colour follow the audit state; tests `test_b2_rerun_stats.py::test_committed_performance_evidence_is_honest` and `test_website_v4.py` updated; fresh clone `2825 passed, 2 skipped in 531.21s`, dry run PASS 2.1, GitHub checks green (gap G200). |
| AR-D37 | A report run with `--end 2026-12-11` carried benchmark long-history and regime closes up to 2026-12-16. | Fixed by #140 (`4f23730`): `long_history_benchmarks(..., end=)` and `Engine.regime_detail(..., end=)` clip to `--end`; test `test_backtest.py::test_long_history_and_regime_detail_clipped_to_end`; in the re-run every long-history line and the regime last close are 2026-12-11. Re-audit 17 Dec 2026 (fresh india-backtest-auditor session): AUDIT_CONFIRMED for both re-run reports. (gap G201). |
| AR-D38 | `test_walk_forward_never_uses_future_data` ran on a stub engine, so the real `simulate()` window was never tested. | Fixed by #140 (`4f23730`): `test_backtest.py::test_walk_forward_real_engine_never_uses_bars_after_train_end` (real `simulate()`, 20 stocks x 800 sessions; bars after fold 1's `train_end` poisoned plus a residual date after it: fold 1's training scores and choice unchanged; it fails with the old T-20 window put back, so it also guards AR-D30). Re-audit 17 Dec 2026 (fresh india-backtest-auditor session): AUDIT_CONFIRMED for both re-run reports. (gap G202). |
| AR-W19 | `tlCaseAgainst` had no guard in the browser: a malformed `case_against` stopped the rest of the Today page. | Fixed by #139 (`0e982d8`): `website/assets/app.js` `tlCaseAgainst` inside `safeCall(..., 'Case against')`; a non-list value counts as malformed; test `test_website_v4.py::test_a_malformed_case_against_never_breaks_the_today_row` (string, nulls, number; the row's reason and evidence still render) (gap G204). |
| AR-W21 | `caps.max_stock_pct: 0` (or text) was treated as 'not set' and the D22d 10% used without a word. | Fixed by #139 (`0e982d8`, D123 (6)): `website/assets/wealth_core.js` `riskQuantity` - a present cap that is 0, negative or not a number gives no quantity with MAX_STOCK_PCT_INVALID and its reason; `profileMaxStockPct` passes the raw profile value; null = not set; numeric strings accepted; vectors `risk_sizing_max_stock_pct_*`; test `test_website_v4.py::test_a_present_but_invalid_max_stock_pct_gives_no_quantity_with_the_reason` (gap G206). |
| AR-W22 | In SAMPLE mode the BUY rows and Stock detail built NSE quote links for the invented `SMPL_` symbols. | Fixed by #139 (`0e982d8`): `wealth_core.js` `nseQuoteUrl` returns null for `SMPL_` symbols (callers draw a link only for a URL); test `test_website_v4.py::test_no_nse_quote_link_for_the_invented_sample_symbols` and its JS test (gap G207). |
| AR-G10 | The G057 spec text said the Sortino downside deviation is measured 'vs the in-force T-bill rate'; the code and D110 (7) use a target of 0 a day. | Fixed by the Check 2 fix records PR (branch `docs/check2-fix-records`, 17 Dec 2026): `plan/Gaps_list.md` G057 (18.1) now says D110 (7)'s rule - downside deviation against 0 a day, the T-bill rate in the numerator only (gap G208). |
| AR-G11 | Glossary after DH-2: the `position_size_hint` Formula line showed the old D21 rule and `nse_quote_link` said the format was not re-checked. | Fixed by #139 (`0e982d8`): `website/tests/make_glossary.py` - Formula 'shares = floor(capital x risk% / 100 / (buy limit - stop trigger)), capped by the smaller of your per-stock cap and the D22d {rule:trim_above_weight_pct}% cap; no quantity until switch-on (D39)' (the 10 from latest.json), the invalid-cap line; `nse_quote_link` format checked 16 Dec 2026 (D119 (9)), no link for `SMPL_`; `website/data/glossary.json` regenerated; test `test_website_v4.py::test_glossary_size_by_risk_and_quote_link_match_dh2` (gap G209). |
| AR-G12 | D116 (13) said one dust buy was left out of the grade split; there are two A+ dust buys. | Fixed by the Check 2 fix records PR (branch `docs/check2-fix-records`, 17 Dec 2026): D116 (13) names both - PRAJIND Rs 0.41 and ZENTEC Rs 0.38 on 9 Nov 2026 (gap G210). |
| AR-D10 | The published verdict fills at the next open, which Jay cannot get from a ~10:40 list; the T+1 VWAP result exists but is not labelled "your execution" or shown. | Fixed by #122 (MB-4, gap G048, D114 (4)): `your_execution` (T+1 VWAP) in the verdict and page files, shown beside the next-open verdict on the Performance page; test `test_b2_rerun_stats.py::test_verdict_has_your_execution_block` |
| AR-D12 | The Performance page shows the error band but no per-year table, and nothing tests the Performance-page table. | Fixed by #122 (MB-4, gap G049, D114 (5)): `year_rows` per calendar year (PARTIAL first / last year, AUD-A-10) and the page table; tests `test_b2_rerun_stats.py::test_per_year_rows_compound_to_total`, `test_website_v4.py::test_performance_table_renders_years` |
| AR-D24 | Dividend reconciliation built as a plausibility band, not the planned 3 stocks x 2 years equality check (changed without Jay's yes). Jay decides. | Fixed by #121 (MB-6, gap G064, D113): Jay's choice D82 #6 (b') built - the band stays on every run and a one-time exact check found the store equal to each company's declared totals in all 6 stock-years; test `test_b6c_money.py::test_dividend_rows_equal_company_totals` |
| AR-E14 | A newer quality-list snapshot in the store is adopted automatically (integrity checks, no human review). | Fixed by #123 (SW-2, gap G040, D115 (8)): only reviewed snapshots are used; a newer store snapshot is NEW_QUALITY_SNAPSHOT_PENDING_REVIEW with health amber until its copy PR is merged; tests `test_quality_lists_refresh.py::test_store_snapshot_needs_review`, `::test_health_check_is_amber_for_a_pending_snapshot` |
| AR-D22 | Research variants: 3-5 pre-registered variants (D67) not registered; `paper_clock.json` still says "D43 allows at most 2". | Fixed by #118 (MB-3, D112 (10): five variants registered, the stale note removed) and #124 (RN-2, gap G053, D116 (1)-(3): each marked from its own replay); tests `test_b4_paper_clock.py::test_variants_registered_and_marked`, `::test_variant_settings_match_the_backtest_families` |
| AR-N18a | No cross-check of news against NSE filings by symbol and date (O014): the two are only pooled per symbol for red-flag levels and listed together per stock; nothing checks agreement or conflict. (engine part) | Fixed by #126 (NR-2, gap G019, D118 (1)-(5)): `engine/news/link_filings.py` sets `filing_match` MATCH / RELATED / NONE on newspaper red flags and company news, evidence only; tests `test_link_filings.py` (incl. `::test_linker_never_changes_level`); open part (display): AR-N18 |
| AR-E04a | Expert scorecard priced each call at the OPEN of the edition date, before the reader had published it; Jay decided the day's average traded price after publication. (engine part) | Fixed by #114 (SW-1, gap G030, D109): `engine/decision/scorecard.py:1-12, 74-83` prices at the VWAP of the first session that starts after the facts were published. Found closed in Check 2 (16 Dec 2026, main `586f063`); the glossary text stays open as AR-E04. |
| AR-E09a | Profit-taking (D22e): the engine emitted nothing for a model holding ahead of its goal. (engine part) | Fixed by #114 (SW-1, gap G035, D109): `engine/decision/rules.py:312-318` `profit_review` gives a WATCH D22e 'profit sell-review (no forced sale)' row at the weekly check. Found closed in Check 2 (16 Dec 2026, main `586f063`); the page prompt stays open as AR-E09. |
| AR-D01 | Paper ledger and paper clock credit no dividends and no T-bill interest on idle cash, while the TRIs they are compared with include dividends: the D39 switch-on marks (12 / 24 months, from 14 Dec) will understate the model. | Fixed by #118 (MB-3, gap G041, D112 (1)-(2)): the ledger replay derives dividends and idle-cash T-bill interest into the NAV and the clock; tests `test_b4_paper_clock.py::test_nav_includes_dividend_and_cash_yield`, `::test_income_without_data_is_flagged_never_guessed` |
| AR-D21 | An exit filled at an out-of-date cost is marked `cost_status` OUT_OF_DATE in the ledger, but nothing reads it (not in latest.json, Performance or the clock). | Fixed by #118 (MB-3, gap G063, D112 (9)): out-of-date fills counted in `pipeline_status.sources.paper_ledger` and `performance.paper_clock.ledger_fills`, health AMBER; tests `test_audit_b3_ledger.py::test_out_of_date_fill_counted`, `test_b3_health_report.py::test_out_of_date_paper_fills_are_an_amber_note` |
| AR-D29 | A paper SELL fill of a holding gated by an unadjusted demerger is valued at the post-ex open against the pre-ex entry, so the paper ledger books the false fall as a realised loss (G126 fixed only NAV / paper clock). | Fixed by #118 (MB-3, gap G156, D112 (8)): the SELL fill is valued at the last pre-ex close, `value_status` ESTIMATED_DEMERGER; test `test_audit_b3_ledger.py::test_sell_fill_across_unadjusted_demerger_not_a_false_loss` |
| AR-N33 | R.1b's runner fetch of NSE's RSS feeds was planned without reading the feeds' terms; NSE's website terms forbid systematic automated collection on or in relation to the website. | Fixed by #113 (RU-2, gap G133, D108): feed terms read 16 Dec 2026 - the RSS page lists the six feeds with no terms of their own (site ToS only); recorded in `engine/config/nse_filings_feeds.json` `feed_terms`; test `test_filings_build.py::test_feed_terms_recorded_g133` |
| AR-E10 | Quality score for overlapping index lists: a stock in both Nifty 200 and Midcap 150 lists scores 0.333 vs 0.5 (about 35 momentum places); the comparison Jay asked for before deciding was never run. Jay decides after it. | Comparison run by #115 (MB-2, gap G036, D110 (8)) on the real store (end 2026-12-11): "any list = 1" post-tax CAGR 9.71% vs 11.10%, deeper drawdown, worse Sharpe; by D82 #3 not adopted, RN-1 closed as a record (register Dec11) |
| AR-E11 | Every qualifying expert source moves a rank by the full +/-5 places; D18 says "at most". | Fixed by #114 (SW-1, gap G037, D109 (3)): step = direction x round half-up(5 x min(1, (shrunk - 50) / 10)), capped +/-5; test `test_decision_rules.py::test_tilt_scales_with_evidence` |
| AR-D05 | The backtest keeps its own copy of the ranking maths and its news variant uses a constant news score, so criterion C5 compares only two weightings. | Fixed by #115 (MB-2, gap G045, D110 (1)-(2)): one formula `scoring.composite_order`; C5 without the news variant; tests `test_backtest.py::test_backtest_and_live_rank_identical`, `::test_c5_excludes_constant_news` |
| AR-D08 | Backtest pays FY tax from cash even when cash goes negative (interest-free overdraft, FY2023-24: Rs 20,390.90 paid from Rs 293.04); flag only, untested. | Fixed by #115 (MB-2, gap G055, D110 (3)): overdraft pays the in-force 91-day T-bill rate, no buy while cash <= 0; tests `test_backtest.py::test_negative_cash_pays_tbill_interest`, `::test_overdraft_after_tax_is_charged_and_blocks_buys` |
| AR-D09 | The backtest report still names its last year "out_of_sample", although the audit found it is not unseen (BA-3). | Fixed by #115 (MB-2, gap G056, D110 (6)): field `last_12_months_in_sample` with its caveat; test `test_backtest.py::test_no_out_of_sample_key` |
| AR-D20 | Backtest, algo backtest and index-fund shadow call `fy_tax` / `is_long_term` and drop the new out-of-date tax flags (AUD-B-09 says callers must show them). No effect until 31 Mar 2027. | Fixed by #115 (MB-2, gap G062, D110 (4)): EXPIRED_RATE flags carried into the backtest report, shadow and algo labels; tests `test_audit_b_f3_money.py::test_backtest_carries_expired_tax_flag`, `::test_algo_backtest_carries_expired_tax_flag` |
| AR-D25 | Tests missing for working backtest choices: semi-annual check days (March / September), ranks 201-500 slippage mapping, TAX_EXCEEDED_CASH. | Fixed by #115 (MB-2, gap G065): tests `test_backtest.py::test_semi_annual_days_march_september`, `::test_bucket_ranks_201_500`, `::test_tax_exceeded_cash_flag` |
| AR-W14 | MF NAV step does not check the NAVAll scheme name / plan / option of a listed code: a wrong code publishes another fund's NAV silently. | Fixed by #114 (SW-1, gap G123, D109 (5)-(6)): name guard on NAVAll name / plan / option, NAME_MISMATCH -> MISSING; test `test_mf_nav.py::test_name_mismatch_is_missing` |
| AR-N21 | Both Moneycontrol headline feeds empty on all four days 9-12 Dec. | Fixed by #108 (NF-3, gap G023, D103): both direct feeds dropped on record (`dropped_feeds`), Moneycontrol via Google News site search (probe run 49745143629); moved here 16 Dec 2026 (missed in the NF-3 records) |
| AR-N13 | Newspaper layer after 6 Jan at Rs 0 (R.4) not chosen: without a choice news is MISSING after 6 Jan. | Recorded by the records batch E PR (NR-4, gap G014, D143), 18 Dec 2026: Jay chose (c) on 13 Dec 2026 (D82 #2); D93 (16 Dec 2026) replaced it - after 6 Jan 2027 the Gemini reader in Jay's Apps Script reads the papers (GR-4 on Wed 23 Dec 2026, D142); register R.4 DONE with the note |
| AR-N10 | NSE filing feeds counted FAILED when quiet or undated; reason never published | Fixed by #103 (NF-1, gap G006): feed states ok / quiet / undated / stale_source / failed; only `failed` makes the file PARTIAL; reasons published in `feed_notes`; tests `test_filings_fetch.py::test_valid_rss_all_old_is_quiet_not_failed`, `test_redflags_output.py::test_quiet_feed_status_ok` |
| AR-N11 | `FILINGS_ROUTE_LIVE = False`: a filings fault was never red | Fixed by #103 (NF-1, gap G012): dated `route_expected` block in `engine/config/nse_filings_feeds.json` replaces `FILINGS_ROUTE_LIVE`; red from 17 Dec 2026 to 5 Jan 2027; test `test_b3_health_report.py::test_filings_partial_is_operational_when_expected` |
| AR-N28 | Link-less / undated filings (Encumbrance) could never pass `check_item` | Fixed by #103 (NF-1, gap G120): `link_kind: feed` / `date_kind: fetched` accepted, SUSPECTED only; test `test_redflags_output.py::test_undated_feed_item_is_suspected_not_rejected` |
| AR-N29 | Frozen Financial Results feed counted failed, not stale | Fixed by #103 (NF-1, gap G121): `stale_source` on a weekday when the newest item is over 7 days old; test `test_filings_fetch.py::test_frozen_feed_is_stale_source` |
| AR-E16 | Jay's holdings verdict could still give a false SELL on an unadjusted demerger when an earlier gate dropped the flag (liquidity, STALE_PRICES, PRICE_GAPS) | Fixed by #100 (gap G157, D88): the flags are built before any early return in `symbol_prices` and every excluded row carries them; planted engine cases (liquidity AVOID, PRICE_GAPS, STALE) keep `DEMERGER_UNADJUSTED_REVIEW` (`test_decision_prices.py::test_demerger_flag_survives_price_gaps_gate`, `::test_demerger_flag_survives_stale_prices_gate`, `test_a1_fixes.py::test_liquidity_avoid_row_keeps_the_demerger_flag`, both failed on `main` ada11fe); the browser and the Python mirror give WATCH on those rows (vectors `holding_rows`, JS + Python). No critical issue is open. |
| AR-E17 | The 2% cash-event gate switched the stop-loss and trim off for good after ordinary dividends | Fixed by #100 (gap G158; ST13-B2-6 re-decided under D83): a read amount is adjusted (entry and peak x F), only an unread amount gates, for 20 sessions; engine and browser the same (`test_decision_rules.py::test_ordinary_dividend_does_not_switch_off_stop_loss` - failed on `main` with WATCH DATA - `::test_dividend_drop_alone_is_not_a_stop_loss`, `::test_unread_cash_amount_watch_is_time_limited`; vectors `cash_factor_stops`). |
| AR-W17 | Browser demerger guards lapsed after the 253-session lookback | Fixed by #100 (gap G159, D88): `DEMERGER_ADJUSTED` published with no window, `DEMERGER_UNADJUSTED_REVIEW` for the whole 260-session price_history span (`test_decision_prices.py::test_adjusted_demerger_flag_has_no_window`, `::test_unadjusted_demerger_flag_covers_the_price_history_span`; vector `holding_verdict_demerger_old_lot_unchecked`). |
| AR-E18 | One holding could get two WATCH DATA rows (G033 gap row and the demerger row); no validator duplicate check | Fixed by #100 (gap G160, D90): one row; the validator fails a duplicated actions row (`test_decision_rules.py::test_one_watch_row_per_holding_gap_and_demerger`, `test_a1_fixes.py::test_validator_fails_a_duplicated_action_row`). |
| AR-O28 | The Actions minutes cache never re-counted a re-run attempt | Fixed by #100 (gap G161, D90): cache keyed by run id + run_attempt (`test_health_minutes.py::test_rerun_attempt_counted`, failed on `main`). |
| AR-O29 | A failed fetch of the live copy let an evening list replace a live FINAL list on the same close | Fixed by #100 (gap G162, D90): a missing or unreadable live copy counts as FINAL on the same close for evening / weekly runs (`test_audit_b_f2_ops.py::test_unreadable_live_copy_blocks_evening_publish`, failed on `main`). |
| AR-G09 | Jay's decision of 13 Dec 2026 to make the GitHub repo public so Actions minutes are free (Project memory: 'decided to make it public'; 'nothing in the project ... | register row D87 added in audit A1 (#98) and done: GitHub API 14 Dec 2026 04:13 IST: `private=false`, `visibility=public`, forks 0; Jay switched it himself in GitHub Settings (the session's API may not write settings; Claude in Chrome was not connected). (gap G163) |
| AR-O22 | GitHub Actions free allowance mostly used (about 1,335 wall-clock / 1,708 billed job-minutes since 1 Dec of about 2,000; CI the largest share); without a ... | the CI cut is done (G116, #90) and the repo is public since 14 Dec 2026 (D87), so standard-runner Actions minutes are free and the allowance can no longer pause the daily list: GitHub API 14 Dec 2026 04:13 IST: `private=false`, `visibility=public`, forks 0; Jay switched it himself in GitHub Settings (the session's API may not write settings; Claude in Chrome was not connected). (gap G163) |
| AR-N01 | Scanned pages skip the grounding and copy checks (only the keyword test on the reader's own summary runs), and nothing downgrades a red flag whose only ... | Fixed by #91 `dd9d301` (gap G002), merged 14 Dec 2026 (D86); scanned / no-copy-check items stay SUSPECTED, never hard, never "two papers" (A1 planted case: 1, 2 and 3 papers, end to end through `news_adapter.from_news_facts`); mostly-scanned paper PARTIAL SCANNED_NO_TEXT_LAYER. Fixed part only: reading scanned pages (OCR) stays open under G002 / B7. Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-E01 | A stock with an unadjusted demerger is still RANKED on the series with the false drop; only its BUY is blocked and the stop-loss / trim are switched off across ... | Fixed by #92 `c10066d`, #95 `caa2f2e` (gap G001), merged 14 Dec 2026 (D86); engine, backtest and algo parts: a flagged demerger is not ranked while the ex-date is in the lookback and a held one gets WATCH DATA, never SELL D22a / D22b or an algo stop (A1 planted case: 12 engine variants incl. 399/AVOID and a -60% false fall, Python mirror, `test_algo.py::test_open_signal_across_unadjusted_demerger_not_stopped`); factor rows VEDL, HINDUNILVR, HEGAM match NSE raw bars within 0.5% (#95). The browser path for rows that lose the flag is NOT fixed: new row AR-E16 (critical, G157). Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-N22 | Branch `news-facts` still holds the retired 7 Dec SECRETS_MISSING files, and the news layer counts 2026-12-07 as an edition. | Fixed by #96 `feb16d9` (gap G024), merged 14 Dec 2026 (D86); folder `2026-12-07/` removed from `news-facts` (commit `20f3ca1`); SECRETS_MISSING day never an edition (A1 planted case 3b). Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-E02 | Weekend edition rule: `edition_date` maps Saturday / Sunday to Friday, so the Saturday 12 Dec runs ignored that day's facts (published 10:03) and so all 20 of ... | Fixed by #96 `feb16d9` (gap G028), merged 14 Dec 2026 (D86); non-session edition = newest published edition from the last session day to today (A1 planted case 3a: Saturday after a failed Friday reader gives news MISSING, never Thursday). Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-E06 | When one held position cannot be valued, TRIM and all weekly BUYs are skipped with no row or note saying why. | Fixed by #95 `caa2f2e` (gap G032), merged 14 Dec 2026 (D86); `test_unvalued_holding_does_not_silently_skip_buys`, `test_two_unvalued_holdings_skip_buys_with_a_watch_data_note`. Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-E07 | A held stock that is INSUFFICIENT_DATA is never rank-exited at the weekly check and gets no WATCH row. | Fixed by #95 `caa2f2e` (gap G033), merged 14 Dec 2026 (D86); WATCH DATA row + weekly counter (`test_data_gap_counter_reads_the_weekly_files`); one duplicate-row edge case is new row AR-E18. Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-E08 | The store writes `CA_RESIDUAL_ABOVE_12PCT` (15 symbols) but nothing reads it, so a possibly mis-adjusted series feeds ranks and stops unchecked. | Fixed by #95 `caa2f2e` (gap G034), merged 14 Dec 2026 (D86); CA residual above 12% gates stop-loss / peak / trim (`CA_RESIDUAL_REVIEW`). Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-E12 | The evening note says "no rule fired" when the orders were already recorded by an earlier run on the same close. | Fixed by #96 `feb16d9` (gap G038), merged 14 Dec 2026 (D86); re-run note names the earlier run. Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-E15 | A stock NSE has removed from the Nifty 500 stays rankable and buyable while the universe status is only a warning (`changed`). | Fixed by #95 `caa2f2e` (gap G141), merged 14 Dec 2026 (D86); no new BUY while universe_status is changed. Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-D26 | Paper ledger / clock value a holding across an unadjusted demerger on the unadjusted series: false NAV loss. | Fixed by #95 `caa2f2e` (gap G126), merged 14 Dec 2026 (D86); `test_nav_not_hit_by_unadjusted_demerger`. Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-A06 | An open algo signal across an unadjusted demerger is closed STOPPED by the false fall; a holding Jay marked as an algo position then shows SELL. | Fixed by #92 `c10066d` (gap G125), merged 14 Dec 2026 (D86); `test_algo.py::test_open_signal_across_unadjusted_demerger_not_stopped`. Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-O05 | Health check fails open: when the holiday file is not VERIFIED or cannot be read, `list_years` becomes an empty set (not None), so every missing reader or ... | Fixed by #94 `7019680` (gap G087), merged 14 Dec 2026 (D86); health check fails closed (A1 planted case 3c: no readable inputs / garbage manifest -> ok False, exit non-zero). Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-O06 | In a year the holiday list does not cover (all of 2027 until AR-D15), a missing reader or morning run is only a note on EVERY weekday; nothing turns it red ... | Fixed by #94 `7019680` (gap G088), merged 14 Dec 2026 (D86); missing reader / morning run in an unlisted year is red. Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-O07 | A morning list publishes at any hour, so a hand-run or re-run morning job after the evening list replaces it with a list built after the close. | Fixed by #94 `7019680` (gap G095), merged 14 Dec 2026 (D86); morning list commits only 09:00-15:30 on a session day (A1 planted case 4). Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-O08 | In a year without a holiday list, a slow NSE MCP at 22:05 on a real session is read as a holiday (22:27 cron skips, evening runs on the old close, health stays ... | Fixed by #94 `7019680` (gap G096), merged 14 Dec 2026 (D86); `test_same_evening_mcp_lag_is_not_a_holiday`, `test_unlisted_holiday_confirmed_next_evening`. Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-O16 | Stale workflow comments after AUD-B-07 / AUD-B-04 (weekly "skips if a weekly run succeeded today"; notice always says "evening run"; commit-time check not ... | Fixed by #94 `7019680` (gap G099), merged 14 Dec 2026 (D86); workflow comments corrected. Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-O18 | CI says 2144 passed, 3 skipped; 2160 tests are collected locally - not reconciled. | Fixed by #90 `acc3d06` (gap G101), merged 14 Dec 2026 (D86); `test_workflows_parse.py` fails instead of skipping under CI; `pytest -rs`. Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-O23 | CI never runs `test_workflows_parse.py` (no PyYAML): 14 tests collapse to one skip. | Fixed by #90 `acc3d06` (gap G117), merged 14 Dec 2026 (D86); CI installs pinned pyyaml; the 14 workflow-file tests run. Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-O25 | Verify-only workflows that also run on pull requests used 248 job-minutes since 5 Dec (14%, re-runs included), not in the G116 plan; redflag-probe and ... | Fixed by #90 `acc3d06` (gap G128), merged 14 Dec 2026 (D86); superseded PR probe runs cancelled. Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| AR-O27 | benchmarks-weekly crashes on its optional series: `fetch_series` reads `SERIES[key]` only, so `nifty_alpha_lowvol30_tri` raises a KeyError that escapes `except ... | Fixed by #87 `5005f48` (gap G143), merged 14 Dec 2026 (D86); benchmarks-weekly run 49089630081 green, commit `20da745` (TRIs to 2026-12-11). Re-checked in audit A1 (14 Dec 2026, main `bd27eb3`). |
| 9D OPS-01 | CONFIRMED flag from a non-promoter sale | `engine/redflags/rules.py:135, 205-207`; `test_audit_b1_redflags.py`; PR #32 |
| 9D OPS-02 | One paper forced CONFIRMED (small action, no summary, negation) | `engine/redflags/rules.py:47-55, 232, 371-412`; `test_audit_b1_redflags.py`; PR #32 |
| 9D CODE-01 | Half-updated store ranked as complete | `engine/config/model.json:33`; `engine/decision/prices.py:307`; `test_audit_b1_engine.py` |
| 9D WEB-01 | Split/bonus: raw cost vs cost x factor | `website/assets/wealth_core.js:184-191, 491-566`; `test_wealth_core.mjs`; PR #33 |
| 9D CODE-02 | Regime RISK_ON on a stale / holed NIFTY 50 | `engine/decision/pipeline.py:44, 87`; `test_audit_b1_engine.py` |
| 9D CODE-03a | Demerger day false stop-loss SELL (rank exit: AR-E01) | `engine/decision/rules.py:252-259, 296-307`; `test_audit_b1_engine.py` |
| 9D OPS-04 | Wrong headline red flags | `test_audit_b1_headlines.py` |
| 9D OPS-03 | Unreadable paper reported READ | `engine/news/session_mode.py:61, 480`; `test_audit_b4_reader.py`; PR #35 |
| 9D OPS-08a | Text-route "p.N" a slice (scanned pages: AR-N01) | `engine/config/news_reader.json` `session.page_headers`; `test_audit_b4_reader.py` |
| 9D OPS-06a | Reader task had 22 connectors; no "text is data" rule (docs mismatch: AR-N24) | DevRep obs 23 (4 connectors); `engine/news/session_mode.py:651` |
| 9D OPS-07a | Papers after the wait ladder; upload times unknown (reliability: AR-N05) | `PROJECT_MASTER.md:835-839`; `engine/news/output.py:64-65` |
| 9D DATA-01 | Nightly job loops on a no-bar symbol | `engine/universe/backfill.py:20, 153, 592, 620`; `test_audit_b3_store.py`; PR #34 |
| 9D DATA-02a | Renamed stocks kept only post-rename history (2 left: AR-D04) | `engine/universe/renames.py:111`; `engine/config/symbol_renames.json`; `test_b6_renames.py` |
| 9D BT-01a | Backtest model got no dividends (paper ledger: AR-D01) | `test_b6c_money.py`; `test_b2_rerun_stats.py`; `engine/config/backtest_verdict.json` |
| 9D BT-02a | Algo ACTIVE read as proven (evidence: AR-A02) | `website/assets/app.js:1329-1330`; Dec4 |
| 9D BT-03a | No error band (per-year table: AR-D12) | `engine/research/backtest_evidence.py`; `website/assets/app.js:1243-1247`; `test_b2_rerun_stats.py` |
| 9D WEB-02 | Stale banner wrong in normal use | `website/assets/wealth_core.js:775`; `test_wealth_core.mjs`; `playwright_check.py` |
| 9D WEB-03 | Data/log-branch pushes made failed Vercel builds | `engine/ops/nodeploy.py:21-33`; `website/vercel.json`; `test_audit_b3_workflows.py` |
| 9D WEB-04 | Website tests not in CI | `.github/workflows/ci.yml:75-133` |
| 9D WEB-05 | SAMPLE text in a missing real section | `website/assets/app.js:5-8, 131, 177-192`; `playwright_check.py`; `test_website_v4.py` |
| 9D WEB-06 | No buy list on Today | `engine/decision/todays_list.py`; PR #36 |
| 9D CODE-04 | BUY loop relied on a second red-flag loader | `test_audit_b1_engine.py`; `test_audit_b1_headlines.py` |
| 9D CODE-05 | Unsanitised flag text failed the validator | `test_audit_b1_engine.py` |
| 9D CODE-06 | Validator gaps | `test_audit_b1_engine.py` |
| 9D CODE-07 | Missed Friday run lost the week's orders | `engine/config/model.json:34`; `test_audit_b3_ledger.py` |
| 9D CODE-08 | Ledger tail deletion undetected | ledger anchor + tag (O-11); `test_audit_b3_ledger.py` |
| 9D CODE-09 | Dry run wrote a real ledger | `test_audit_b3_ledger.py`; `test_b6_hygiene.py` |
| 9D CODE-10 | Crash paths | `test_audit_b3_faults.py` |
| 9D CODE-11a | No reminder for the missing 2027 holiday list (list itself: AR-D15) | `engine/decision/calendar.py:48, 67-73`; `test_audit_b3_misc.py` |
| 9D CODE-13 | Look-ahead guards untested | `test_audit_b1_engine.py` |
| 9D CODE-14 | Pending TRIM ordered again | `engine/decision/rules.py:313-318`; `test_audit_b3_ledger.py` |
| 9D CODE-15 | PPF expiry dropped from the site file | `engine/decision/latest21.py:56`; `test_audit_b3_misc.py` |
| 9D CODE-17a | No age gate on the universe file (snapshot review: AR-E14) | `engine/universe/constituents.py:193-278`; `test_audit_b3_misc.py` |
| 9D CODE-18 | Hygiene (digest wording, temp folders, tax date) | `engine/build_latest.py:40`; `engine/costs_tax.py:276`; `test_audit_b3_misc.py` |
| 9D BT-04 | Idle cash earned nothing before 30 Sep 2026 | `engine/config/tbill_91d_history.json`; `test_b6c_money.py` |
| 9D BT-06a | Algo stats had no age check (job run: AR-A01) | `.github/workflows/algo_stats.yml`; `engine/algo/live.py:32-48`; `test_b2_rerun_stats.py` |
| 9D BT-07 | Tested model coverage not stated | `engine/backtest.py:1653, 2144`; `test_b2_rerun_stats.py` |
| 9D BT-08 | STT in the tax cost basis | `engine/config/costs_tax.json:279`; `test_b6a_review_fixes.py` |
| 9D BT-09a | Report commit not recorded (negative cash: AR-D08) | `engine/config/backtest_verdict.json` (report, location) |
| 9D DATA-04a | 7 missing sessions made false gaps (stats re-run: AR-A01) | `engine/decision/prices.py:189, 210`; `test_b6c_store.py`; `test_b2_rerun_stats.py` |
| 9D DATA-05a | Past-member walker stopped early (re-walk run: AR-D03) | `engine/universe/past_members.py:191, 255-260`; `test_b6c_store.py`; `test_past_members.py` |
| 9D DATA-06 | Universe list never compared | `engine/universe/constituents.py:193, 244`; `test_audit_b3_misc.py` |
| 9D DATA-07 | TVSMOTOR excluded | `engine/config/corporate_action_overrides.json`; `test_b6c_store.py` |
| 9D DATA-08a | Big residuals unflagged (nobody reads the flag: AR-E08) | `engine/universe/backfill.py:406`; `test_b6c_store.py` |
| 9D DATA-09 | Verify runs shared the real job's queue | `.github/workflows/market_data.yml:92`; `test_audit_b3_misc.py` |
| 9D DATA-10 | Weekly quality-list refresh unproven | live `latest.json` `quality_lists.verified_on` 2026-12-09; `.github/workflows/market_data.yml:233-238` [Medium - market-data branch not read] |
| 9D DATA-11a | Performance block looked in the wrong folder (job run: AR-O04) | `engine/decision/latest21.py:79-92`; `test_audit_b3_benchmarks.py` |
| 9D DATA-12 | One T-bill point only | `engine/config/tbill_91d_history.json`; `test_b6c_money.py` |
| 9D DATA-13 | NSE dividend rows thrown away | `engine/universe/backfill.py:188, 227`; `test_b2_rerun_stats.py` |
| 9D DATA-14 | Membership history wrong | `engine/config/index_membership_history.json`; `test_b6c_store.py`; `test_b2_rerun_stats.py` |
| 9D DATA-17 | Full refetch would lose the oldest bars | `test_b6c_store.py`; `test_audit_b3_store.py` |
| 9D DATA-18 | Benchmark probe committed on failure | `test_audit_b3_benchmarks.py` |
| 9D OPS-09 | Log push rejected, never retried | `.github/scripts/push_log.sh`; `test_audit_b3_workflows.py` |
| 9D OPS-10 | Official flags lasted 2-4 days | `engine/redflags/archive.py`; `test_audit_b3_redflag_archive.py` |
| 9D OPS-11 | Headline archive overwritten | `engine/news/feeds.py:648`; `test_audit_b3_headline_archive.py` |
| 9D OPS-12 | Flags outside the Nifty 500 vanished (symbol lookup: AR-N17) | `engine/decision/redfeed.py:198`; `engine/redflags/output.py:122`; `test_audit_b4_reader.py` |
| 9D OPS-13 | Resolver recall | `engine/news/resolver.py:15, 84`; `test_audit_b4_reader.py` |
| 9D OPS-14a | Sector views dead; theme map missed leaders (industry fill: AR-N16) | `engine/news/sector_map.json`; `engine/config/theme_map.json`; `test_audit_b4_reader.py` |
| 9D OPS-15 | Filing symbol accepted without the name | `engine/redflags/filings.py:116`; `test_audit_b4_reader.py` |
| 9D OPS-16 | No verify record | `engine/news/facts.py:47`; `engine/news/schema.json`; `test_audit_b4_reader.py` |
| 9D OPS-17a | Website CI on every push (minutes watch: AR-O12) | `.github/workflows/ci.yml:92-111` |
| 9D OPS-19 | "PDFs deleted: True" when nothing was deleted | `engine/news/session_mode.py:929-941, 1096-1100`; `test_audit_b4_reader.py` |
| 9D OPS-21 | Headline symbol and type from different copies | `engine/news/feeds.py:561`; `test_audit_b4_reader.py` |
| 9D OPS-22 | Stale "digest" wording | `engine/build_latest.py:40`; `test_audit_b3_misc.py` |
| 9D OPS-23 | Reader "stale" every day on the text route | `engine/decision/newsfeed.py:234`; `test_audit_b4_reader.py` |
| 9D OPS-24 | Sub-agent held a whole paper | `engine/news/session_mode.py:48, 776-804`; `test_audit_b4_reader.py` |
| 9D WEB-07 | Rank-exit SELL every day | `website/assets/wealth_core.js:629`; `test_website_v4.py` |
| 9D WEB-08a | Trim divided by priced holdings only (two lots: AR-W03) | `website/assets/wealth_core.js:726-730`; `test_website_v4.py` |
| 9D WEB-10 | Algo sizing on full capital | `website/assets/wealth_core.js:882`; `test_website_v4.py` |
| 9D WEB-11 | Experts page grouping | `website/assets/app.js:668, 1128-1214` |
| 9D WEB-12 | Stale wording | `test_website_v4.py`; `test_wealth_core.mjs` |
| 9D WEB-13 | Full LTCG exemption on every holding | `website/assets/app.js:803-806`; `website/assets/wealth_core.js:23, 185-192` |
| 9D WEB-14 | "4 of 4 read" while PARTIAL | `website/assets/wealth_core.js:804, 817`; `test_wealth_core.mjs` |
| 9D WEB-15 | `?today=` hook in production | `website/assets/app.js:116-120`; `test_website_v4.py` |
| 9D WEB-17 | Invalid dates accepted | `website/assets/wealth_core.js:41`; `test_wealth_core.mjs` |
| 9D WEB-18 | Small phone / accessibility gaps (axe: AR-W07) | `website/assets/app.css:194, 254`; `test_website_v4.py` |
| 9D WEB-19 | Raw codes in the planner | `website/assets/app.js:86, 947`; `test_website_v4.py` |
| 9D WEB-21 | Two crash paths | `website/assets/app.js:678, 1506`; `test_website_v4.py` |
| AA AUD-A-01 | Filings with a failed feed published OK | `engine/redflags/filings.py:179-190`; `test_audit_a_fixes_live.py`; live `filings-facts/runs.log` PARTIAL with `failed=` |
| AA AUD-A-02 / 02b | Repeat evening run broke the ledger tag; evening skip vs store head | `engine/ops/ledger_tag.py`; `engine/ops/schedule_guard.py:261, 277`; PRs #54, #55 |
| AA AUD-A-03 | Runs in market hours | `engine/ops/schedule_guard.py:96`; `test_audit_a_fixes_live.py` |
| AA AUD-A-04 | SELL limit above the market after a gap-down (holdings quote: AR-W05) | `engine/config/live_guard.json:25`; `website/assets/wealth_core.js:1155, 1163` |
| AA AUD-A-05 | Past members had no dividend rows | `.github/workflows/past_members.yml`; `test_audit_a_data_fixes.py` |
| AA AUD-A-06 | Deflated Sharpe on mixed bases | `engine/research/backtest_evidence.py:175, 205`; `test_audit_a_data_fixes.py` |
| AA AUD-A-07 | Health filings state read from latest.json (route switch: AR-N11) | `engine/ops/health_report.py:102, 274-289`; `test_audit_a_fixes_live.py` |
| AA AUD-A-08 | Past-members push / weekday cost | `.github/workflows/past_members.yml`; `test_audit_a_data_fixes.py` |
| AA AUD-A-09 | Dividend short forms unread | `engine/backtest.py:118-127`; `test_audit_a_data_fixes.py` |
| AA AUD-A-10 | Partial years counted as full | `engine/research/evidence.py:171, 204-206`; `test_audit_a_data_fixes.py` |
| AA AUD-A-12 | Pre-Oct-2024 exchange charge (remainders: AR-D17) | `engine/config/costs_tax.json:39-57`; `test_audit_a_data_fixes.py` |
| AA AUD-A-13 | CI job timed out | `.github/workflows/ci.yml:22` |
| AB AUD-B-01 / 02 | Renewals turned CI red; benchmark tests not append-safe (test gaps: AR-O17) | `engine/tests/fixtures/frozen_config_2026-12-11/`; `test_audit_b_f1_config_rules.py`; PR #64 |
| AB AUD-B-04 | Evening / weekly commit in market hours replaced the morning list (weekends: AR-E03) | `.github/workflows/daily_run.yml:304-311`; `engine/ops/schedule_guard.py:332`; `test_audit_b_f2_ops.py`; PR #65 |
| AB AUD-B-05 | Year without a holiday list made false reds (new edges: AR-O05, AR-O06, AR-O08) | `engine/ops/schedule_guard.py:386`; `test_audit_b_f2_ops.py`; PR #65 |
| AB AUD-B-06 | Paper clock carried the last close forward | `engine/decision/paper_clock.py:99-112`; `test_audit_b_f3_money.py`; PR #66 |
| AB AUD-B-07 | Weekly slot ran on weekdays | `engine/ops/schedule_guard.py:223-256`; `test_audit_b_f2_ops.py`; PR #65 |
| AB AUD-B-08 | Out-of-date cost cancelled exits (marker unread: AR-D21) | `engine/decision/rules.py:136-149`; `test_audit_b_f3_money.py` |
| AB AUD-B-09 | Tax helpers silent on out-of-date constants (backtest callers: AR-D20) | `engine/costs_tax.py:233`; `engine/decision/rules.py:164-168`; `test_audit_b_f3_money.py` |
| AB AUD-B-10 | Runbook benchmark PR step | `PROJECT_MASTER.md:696` |
| AB AUD-B-12 | Runbook T-bill end date | `PROJECT_MASTER.md:526, 692` |
| BA-3 | Backtest is in-sample; paper clock is the real test (label: AR-D09) | Decision recorded (`PROJECT_MASTER.md:2107`; register BA-3 DONE) |
| OBS-4c | Scorecard benchmark Nifty 500 price index | Decided: register S8; `engine/decision/scorecard.py:6-9` |
| OBS-34 | 11 Dec repeat evening runs red at the ledger tag | Fixed by AUD-A-02 (PR #54) |
| SPEC-14.1-e | 11 Dec filings day with 2 failed feeds published OK | Fixed by AUD-A-01 (`engine/redflags/filings.py:184-190`) |
| 3A15-13d | Paper clock not started | By design: first close on/after 14 Dec (`engine/config/paper_clock.json:4-5`) |
| HO-C44a | PM section 1 stale (relabelled as old record) | `PROJECT_MASTER.md:5-9, 31` (PR #69) |
| REG-PLAN-S0 | Empty filings publish never seen live | `filings-facts` commits `e6b468c` (11 Dec, OK, 0 items) and `0f7ffe5` (12 Dec, PARTIAL, 0 items) |
| REG-S3 | December quality-list refresh to check | Weekly refresh built: `.github/workflows/market_data.yml:8-16`; `engine/quality_lists.py:412` (pick-up of NSE's end-December change: re-check early January) |
| AR-A01 (DevRep obs 8, 33) | Weekly algo-statistics job never ran | Ran on its schedule 13 Dec 2026 02:11 IST (run 49023761492, success; algo_stats.json run_date 2026-12-12); register B2-12 DONE |
| AR-A05 (step 7, G122) | Absolute sandbox path in `algo_stats.json` | The weekly run wrote `benchmarks.dir` = `engine/config/benchmarks` (commit 5f3b591) |
| AR-N30 (step 7 verifier, G124) | NSE filing links on `nsearchives.nseindia.in` rejected by `ALLOWED_HOSTS` | Fixed 13 Dec 2026 (D80, Jay's yes before step 13): both `.in` hosts allowed; test `test_filings_check_accepts_nse_in_hosts_g124` |
| AR-W12 (OBS-41b, REG-AD3, REG-D4) | Vercel SSO on the production address not confirmed | Vercel API `get_project` 12 Dec 2026 (step 7 PART A): Vercel Authentication on, deployment type "all" (incl. production domains); password protection off; register D4, AD3, PLAN-C3-2 DONE |
| AR-W13 (9D WEB-16, HO-C39) | 29 old Vercel previews and the placeholder not deleted | Vercel API `list_projects` / `list_deployments` 12 Dec 2026: one project, 28 deployments, oldest = #57 merge of 11 Dec 23:18 IST; register Dec5, D71 DONE |
| AR-O03 (REG-PR4, REG-AD15, OBS-37, OBS-38) | Leaked service-account key of 8 Dec; unused service account against AD15 | Google Cloud console 12 Dec 2026: key already deleted ("No keys", so GitHub's cached commit cannot be used; risk of the old commit accepted, D75); service account `newspaper-reader` deleted with Jay's yes; register AD15 DONE |
| AR-G02 (REG-D74) | Two weekday quiet windows in the docs | Jay chose 09:15-11:15 IST (12 Dec 2026); register D74 DONE; `PROJECT_MASTER.md:44, 2259` and the requirements V079 triage text aligned |
| NEW (checked, no issue) | AUD-B-04 commit-time recheck fails closed; AUD-B-07 weekly window; AUD-B-06 clock MISSING; AUD-B-08 exits fill; every `is_long_term_info` caller handles the new return; Apps Script text matches its test; new code IST throughout; 123 tests of the four Audit B files pass; only allowed `.md` files tracked; no stray branches; 86 register evidence cells and 36 Development_Report references resolve on 4058743 (the fresh audit's one doubt, D22a `rules.py:277`, was checked by the verifier: the line is right) | fresh audit of `298ca24..4058743` |

## 10. Out of scope (D78: cut with Jay's own yes - kept only as a record)

REQ-1 (O002, O005, O037, O039, O040, V060, V061, V026), Dec12 (offline shell), D38-4 (algo rows out of Today's list),
D38-5 (old confidence label replaced by pills), D9 (Google AI Studio), R16 (old 50/25/25 formula). None of these is
listed above.

## 11. Register changes made with this report (same PR)

* D22a note points to audit issue AR-E07 (line `engine/decision/rules.py:277` unchanged).
* D74 note points to audit issue AR-G02 (Jay picks the wording).
* PLAN-S0 PARTIAL -> DONE (live empty publishes on `filings-facts`, 11 and 12 Dec).
* D62 evidence adds the code that locks the weekend publishing in (`schedule_guard.py:332-347`, `test_audit_b_f2_ops.py:95`).
* New row PLAN-6 (PARTIAL): the 9 Dec audit's batch 2 / 3 hygiene items Jay accepted with the plan that are still open
  (OPS-20 action pins by commit SHA; WEB-20 latest.json size, `no-store`, runner path) - they had no row.
* D48 note: steps 1-5 done. Counts table updated.
* `RESEARCH_UPGRADE_SPEC.md` header now names `plan/Audit_report.md` among the `plan/` files.
* Step 8 (13 Dec 2026, `plan/Development_SoFar.md`): new issues AR-O25 and AR-A08 (gap rows G128, G129); counts updated.
* Steps 9-10 (13 Dec 2026, `plan/Future_development.md`): new issues AR-N31, AR-N32, AR-N33 and AR-W15 (gap rows G130, G131, G133, G132); counts updated.
* Step 13 B0b (13 Dec 2026): AR-N07 cause found and corrected; new issue AR-O27 (gap G143).
* Step 13 B2 (13 Dec 2026): new issue AR-D29 (gap G156).
* Step 13 audit A1 (14 Dec 2026, `main` `bd27eb3`): 20 rows closed on evidence and moved to section 9 (AR-N01 and AR-E01 - their open remainders are G002 OCR and the new AR-E16 - plus AR-N22, AR-E02, AR-E06, AR-E07, AR-E08, AR-E12, AR-E15, AR-D26, AR-A06, AR-O05, AR-O06, AR-O07, AR-O08, AR-O16, AR-O18, AR-O23, AR-O25, AR-O27); new issues AR-E16 (critical), AR-E17 (high), AR-W17, AR-G09 (medium), AR-E18, AR-O28, AR-O29 (low) with gap rows G157-G163; AR-O22 updated (minutes 98.8%, stays open). Later the same day (04:13 IST) Jay made the repo public (D87): AR-G09 and AR-O22 closed, gap G163 closed. Register: D87 new; ten statuses moved to DONE on evidence. Summary recomputed from the live rows (the old table had not counted AR-D29).
* D86 step 2 - A1 fixes (14 Dec 2026, #100): AR-E16 (critical), AR-E17 (high), AR-W17 (medium), AR-E18, AR-O28, AR-O29 (low) closed on evidence and moved to section 9 (gaps G157-G162); register: ST13-B2-6 re-decided under D83, new rows D88-D90. Summary recomputed from the live rows: 110 open, 0 critical.
* Batch 2 part 1 (16 Dec 2026, #121-#126; register D113-D118): AR-D24, AR-D10, AR-D12, AR-E14, AR-D22 closed on evidence and moved to section 9 (gaps G064, G048, G049, G040, G053); AR-N18 split - AR-N18a (engine cross-check, G019) closed, AR-N18 stays open for the Stock-detail display (SW-3); AR-D11 evidence updated (Sortino built; rolling 3-year view and index-fund comparison still open, G057 in MB-1). No new audit issue: the five new gap rows G174-G178 carry no audit ID until an audit names them. Summary recomputed from the live rows: 88 open (high 11, medium 45, low 32).
* Batch 2 part 2 (16 Dec 2026, #128 DH-2, #127 long TRI files; register D119, D117): no audit issue closed; AR-D14 narrowed to the MQVLv 50 file (the long-history blend and the Alpha Low-Vol 30 TRI are on main). Summary unchanged: 88 open.
* DH-3 (16 Dec 2026, #129 `6818a05`; register D120): no audit issue closed or added (its new gaps G181, G182 carry no audit ID). Summary unchanged: 88 open.
* **Check 2** (D46, 16 Dec 2026, `main` `586f063`; five independent read-only auditors, each in its own clone with no web access - (a) engine and list, (b) money and backtest code, (c) Gemini path, (d) website, (e) the two backtest reports with the india-backtest-auditor skill; findings re-checked by the lead before recording): 28 new issues - high AR-E19, AR-D30; medium AR-N36, AR-N37, AR-N38, AR-N39, AR-D31, AR-D32, AR-W18; low AR-N40-AR-N44, AR-E20, AR-D33-AR-D38, AR-W19-AR-W22, AR-G10-AR-G12. AR-W01 evidence widened (DH-2 tickets size on the full stock-model amount while `switch_on` is NOT_MET). AR-E04 and AR-E09 split: their engine parts AR-E04a / AR-E09a closed by SW-1 #114 (section 9); AR-E04 drops from high to low (glossary text only). Backtest reports: RN-2 (`backtest-log` `35ca36d`) AUDIT_NOT_CONFIRMED; MB-2 re-run on main from market-data `ca2eb870` reproduces every D110 number to the paisa but is AUDIT_NOT_CONFIRMED - both because of AR-D30 (manual check M4, look-ahead). Gap rows for the new issues come with the fix plan. Summary recomputed from the live rows: 116 open (high 12, medium 52, low 52); closed 168.
* **Check 2 fixes** (17 Dec 2026; one batch of seven PRs, each fresh-clone checked and merged on green GitHub checks: #135 `72cfba3`, #134 `f925099`, #136 `6b0ad6e`, #137 `6c15e9a`, #138 `740f2b0`, #139 `0e982d8`, #140 `4f23730`, then #141 `03035f8` (page block); records on branch `docs/check2-fix-records`; register D122, D123): 27 rows closed on evidence and moved to section 9 - high AR-E19, AR-D30; medium AR-N36, AR-N37, AR-N38, AR-N39, AR-D31, AR-D32, AR-W18; low AR-N40-AR-N44, AR-E20, AR-D33, AR-D34, AR-D35, AR-D36, AR-D37, AR-D38, AR-W19, AR-W21, AR-W22, AR-G10, AR-G11, AR-G12 (AR-G10 and AR-G12 by the records PR). AR-W01 split like AR-E04 / AR-E09: its ticket part AR-W01a closed by #139, the planner part stays open (SW-3). AR-W20 stays open (with G180 in DH-5). AR-D36 closed by the re-run reports on `backtest-log` `1d292a0` and #141 (page block). Re-audit of both re-run reports (india-backtest-auditor, fresh session, 17 Dec 2026 about 03:10 IST): AUDIT_CONFIRMED, verdict FAIL [C1] only, M4 passes, findings low only (the D110 / D116 / D44 wording and D122 - done in the records PR; the page block - AR-D36, #141; the trial count quoted as an upper bound - D123 (7) note; rights issues - gap G211). Gap rows G183-G210 (one per Check 2 issue) and the follow-ups G211-G214. No new audit issue. Summary recomputed from the live rows: 89 open (high 10, medium 45, low 34); closed 196.
* Step 12 (13 Dec 2026, the AI Studio review decided in `plan/Gaps_list.md` 18.7): new issues AR-W16, AR-O26, AR-G07, AR-G08, AR-N34, AR-N35, AR-D27, AR-E15, AR-D28 (gap rows G134-G142); counts updated (129 open). AR-E01 / AR-N01 fixes extended: an end-to-end `pipeline.run` demerger test, a post-ex-entry stop lock-in test, `SCANNED_NO_TEXT_LAYER` for papers with no text layer and no OCR, and a test for unresolved scanned items (B1).
* Records batch E (18 Dec 2026; register D143): AR-N13 closed (NR-4, gap G014) and moved to section 9; AR-O21 part fixed (MG-4 desk study; the CSV wording stays with PF-3, G104). Open: 89 - 1 = 88 (medium 45 -> 44).

**Follow-up the same day (Jay's reply to the step 5 report):** D74 = 09:15-11:15 IST (DONE; AR-G02 closed, docs
aligned); new D79 - the two critical issues go into batch 1 of the build; AR-O03 re-checked in Google Cloud: the leaked
key is deleted ("No keys"); then, with Jay's yes, the unused service account was deleted (AD15 DONE; AR-O03 closed).

## 12. Verification

**Batch Q1 wave-2 audit (17 Dec 2026, Jay's request).** One independent read-only auditor (Opus, a fresh session that built none of it, no sub-agents, no web) in its own clone at `main` `d70918b` (base `6d22aa7`): #154 records, #155 test, #156 OH-2, #157 RN-5, #158 TR-1, #159 MB-5, #160 OH-4 A (data commits ignored). Single test files only (`test_decision_rules.py` 61 passed, `test_validate_latest.py` 16, `test_run_daily_publish.py` 13, `test_b3_health_report.py` 39, `test_batch_o_timer.py` 35, `test_pc_backfill.py` 16, `test_fund_check.py` 27, `test_health_review.py` 13; `node --test website/tests/test_wealth_core.mjs` 329 pass, 0 fail), a probe of `publish_gate` on the SAMPLE file with one path inside a Today's-list row, and a recount of the register (DONE 345, PARTIAL 80, NOT DONE 40, INVESTIGATE 1, CUT 3 = 469; History 75 rows - matched). Not run: the full suite, the dry run, Playwright (no Chromium); not checked: Apps Script behaviour on Google's side and the Actions run history. **Result: 0 Critical, 1 Important, 10 Minor.** Per PR: #160 issue (I1, M1, M2), #158 PASS with minors (M3, M4, M5), #156 PASS with minors (M6, M7, M8, M9), #157 PASS, #159 PASS with a minor (M10), #154 / #155 PASS.

| ID | Finding | Result |
|---|---|---|
| I1 | OH-4 A: the publish gate's path scrub rewrote a string inside a Today's-list row but did not recompute `todays_list.list_hash`, so the validator returned a core FAIL and NO list would be published that day (reproduced: one path appended to `watch[0].name`; before OH-4 A the same file published with a path leak). Exposure on 17 Dec: low (paths only in `watchlist[]` and `pipeline_status`) | Fixed in #164 `f3c74ee` (the hash and its copy in `sources.todays_list` are recomputed after a scrub that changed anything; test: a path in a row string with a correct hash returns no error and the published hash equals `recompute_hash`) |
| M1 | The path regex rewrote a URL whose query held a path (`?u=/home/x`) or a news text with `A:/` | Fixed in #164 (`=`, `?`, `&` join the look-behind; test: a news link with `?u=/home/x` survives) |
| M2 | `--strict-size` was used by no workflow, so the 5.0 MB ceiling was enforced only in tests while the code comment said 'CI and tests' | Fixed in #164 (added to the CI live-check validate line; it still never blocks the daily publish) |
| M3 | Records lag after TR-1: register D22d / D125 still NOT DONE, `PROJECT_MASTER.md` D22(d) and B2 old text, `model.json` `sell_rules.source` citing the 5% rule | D22d and D125 DONE in this records PR (register D128 (6)); the other two are G244 (a code PR for `model.json`; `PROJECT_MASTER.md` is an old record, plan files win) |
| M4 | TR-1: the backtest has no sub-one-share guard (a holding just above 10% is trimmed by a sliver each session, paying the DP charge), so live and backtest disagree | Fixed in #164 (same guard: trim value under the close places no order; test at 10.01%) |
| M5 | TR-1: `todays_list.PRICE_RULE_CODES` lacked `TRIM_BELOW_ONE_SHARE` while `wealth_core.js` has it (not applied across a demerger) | Fixed in #164 (code added to the Python mirror) |
| M6 | OH-2: `dispatch_` did not catch an exception from `UrlFetchApp.fetch`, so no mail and, for the reader alert, no flag and no retry | Fixed in #162 `503c7c2` (try / catch -> `mailOnce_(workflow, 'exception', e)`; the reader-alert flag stays unset) |
| M7 | OH-2: a stale comment in `health_report.py` (readerAlert 'ticks every 5 minutes') and the squash message | Comment fixed in #162 (one one-off trigger at 10:31); the merged squash message cannot be edited |
| M8 | OH-2: after GR-4 the 10:31 red check sits about 10 minutes after the Gemini reader's last wait step (10:20) plus the import's publish, so a queued import could mail a red alert on a normal day; the time is Jay's (D64 item 7) | Note on gate GR-4 in `plan/Plan.md`; gap G243 (Jay's call at GR-4) |
| M9 | OH-2: `collect_timer_runs` read one page of 100 `workflow_dispatch` runs, so older runs could drop out and give false MISSING notes (never red) | Fixed in #162 (up to 5 pages of 100, stops on a short page; fake 2-page and endless-cap tests) |
| M10 | MB-5: `pc_backfill apply` moved files symbol by symbol, then saved the manifest once - a crash in between left a store newer than its manifest | Fixed in #162 (backup of every replaced file and the manifest; any exception restores them, prints 'DO NOT PUSH', exit 7; a test injects an `OSError` on the second move and the store bytes are identical afterwards) |

* Checked OK by the auditor: OH-2's trigger count (7 daily + 1 one-off, under Google's 20), weekday in IST, 200 / 204 accepted, one mail a day, the `filings_fetch` gate (fail open) and no false red before Jay re-pastes (MISSING is amber); RN-5's formulas, strict CSV weights, validator messages all starting 'FAIL mf_review' (the gate drops only that block) and no SAMPLE data on a real file; MB-5 flag-only changes nothing in the adjusted series (the RIGHTS_UNADJUSTED flag has no reader) and `pc_backfill` fails closed; size budget, `/data/` header `private, no-cache`, plausibility bounds (lowest / 3 .. highest x 3) and the frozen sha256 pins; the register recount and D22d's History row; #155's guard (a new, unpinned or local action still fails).
* **Task reviews of the wave (lead's reviewers, read-only, before each merge):** **RN-5** (`2dfb826`): spec OK; Important I1 (the young-fund 'index itself' line was built on the index's whole joined history, 2005 on, with no dates) and I2 (the browser CSV loader dropped a holding whose weight cell was unreadable and still called the file complete) - both fixed (`8117f8d`, rulings in D128 (5)); after the fix the GitHub `website` check failed on 3 SAMPLE badges with the real file (no `mf_review` block) and was fixed (`6d575dc`: the card reads one file); re-review clean, minors N1 (wording about back-calculated history) fixed, N2 (`.5` read as unreadable) left strict. **MB-5** (`540bc82`): spec OK; 5 Important - I-1 a rights factor with no price-direction check and any text with the word 'right' (OTHER), I-2 a store-adjusted rights date no longer reaches the browser's cost basis, I-3 the 'wrong header map fails loudly' check compared only the close, I-4 a dividend on the same ex-date as an adjusted rights silently dropped, I-5 the PC_BACKFILL batch row (ST7-7) not enforced; ruling: G211 became FLAG-ONLY (which removes I-1, I-2, I-4), I-3 every bar field compared, I-5 enforced in the backtest, minors M-2, M-4, M-6 fixed, M-3 / M-5 / M-7 parked with reasons; re-review clean. **DH-5** (`1cfe8c2`): spec OK; Important I1 (two bases for `caps.max_stock_pct`: the size cell sized a ticket TO Jay's cap and the card then said it broke the same cap - reproduced in node) and I2 (an ISIN-only fund file was reported as 'none of today's picks is in a fund you hold'); both fixed (`5ecf456`, rulings in D128 (9)); minors M1-M4, M6-M9 fixed, M5 (engine texts naming DH-5) fixed in #164, M10 process notes. The lead's own review of **OH-2** (`ebb7aab`) replaced the every-5-minutes reader alert with one daily trigger plus a one-off (D128 (1)).
* Records items of the auditor: the D22d / D125 status after TR-1 (M3, done); the OH-4 A x `todays_list` hash interaction is I1, not a separate finding. Cross-PR: no conflict found in `OPTIONAL_DISPLAY_FIELDS`, the glossary (424 terms, no trim '5%' text), the test vectors or the publish-gate order (scrub -> validate -> drop display fields -> validate).
* Not checked by the auditor: DH-5 (#161, merged after the audit started, reviewed by the lead) and OH-4 part B (#163 `0a6aa36` (axe: 0 serious/critical on 18 page-views, axe-core 4.14.1; fresh clone q17 3043 passed, 2 skipped in 722.24s)); they are read by Check 3. The A6 manual accessibility checklist (keyboard, screen reader, phone) is not done: it is Jay's task in `plan/Plan.md` section 4, and its result is recorded here when he has run it.

**Batch Q1 batch audit (17 Dec 2026, Jay's request).** One independent read-only auditor (Opus, started 07:58 IST, written about 08:10 IST) that built none of it, in its own clone at `main` `7afa3ae` plus the G212 diff: NF-3 #143, OH-1 #144, G214 #146, PF-1 #148, DH-2b #147, G212 #149. Single test files only (`test_clock_guard.py` 2 passed, `test_pf1_spotcheck.py` 11 passed, `test_workflows_pinned.py` 2 passed, `node --test website/tests/test_wealth_core.mjs` 303 pass, 0 fail), direct probes of the tick, basis, ATR and month-end code, the NF-3 snapshot rebuilt with the repo's own `classify.py` (byte-identical csv, coverage file and manifest), the four action SHAs re-read with `git ls-remote` (all match). **Result: 0 Critical, 3 Important, 11 Minor, 5 records items.** Per PR: #147 issues (I1, I2, M1-M5), #144 issue (I3, M6), #148 OK (M7, M8), #143 OK (M11, information), #146 OK (M9), #149 OK (M10).

| ID | Finding | Result |
|---|---|---|
| I1 | DH-2b: `lows_10` / `atr14` ignored the unadjusted-demerger / CA-residual cut that `month_end_closes` and `peak_staircases` already respect (probe: a demerger 5 sessions back gave ATR 38.45 for about 12, a chart stop about 4.5% too wide) | Fixed in #152 (`series_cut` shared by the three readers; short-history reason until enough bars exist after the cut); the same cut and window for the case-against ATR (check 4); check 3 and the replay: G225 |
| I2 | DH-2b website: the row tick was used without checking `nse_tick.for_month` against the month the page is used in | Fixed in #151 (`rowTickTable(nt, todayIst)` null otherwise, `rowTickNote`, paise with a note) |
| I3 | OH-1: two tests hard-coded the action SHAs, so every Dependabot bump (including #145) would go red | Fixed in #150 (shape-only asserts; proved on a scratch branch with #145's pins: red before, green after) |
| M1 | `atr14` skipped for ever when any bar of the whole 5-year store was bad | Fixed in #152 (`ATR_WINDOW` 250 bars) |
| M2 | `month_end_series`: a missing month is silently absent; earlier months not flagged when short | Gap G216 |
| M3 | `nse_holidays.json` lists 2026 only: from the 31 Dec evening run no order day, so no `nse_tick` (fail closed) | Gap G218 (joins gate D-1) |
| M4 | The published tick table was never validated by itself | Fixed in #152 (dropped alone by the gate) |
| M5 | Only 2 vectors for the row tick | Fixed in #151 (1.0 and 5.0 ticks, the month case) |
| M6 | A fresh squash commit not yet linked to its PR could turn the direct-push check red once | Fixed in #150 (second look after 30 s) |
| M7 | The planted failure left no `daily-log` record | Fixed in #150 (step-summary line); the record is the run id in the Z.1 record |
| M8 | `checked_by "claude-session\n"` passed the spot-check pattern | Fixed in #150 (`fullmatch`) |
| M9 | The clock guard covers only `ff.run(`; other clock defaults unguarded | Gap G220 |
| M10 | G212 writes no skip reason in the doc (log line only) | Gap G221 (Jay's call) |
| M11 | The G017 refresh makes the news theme map match more retail and cement names EXACT (information, no rank effect) | Gap G223 |

* Records items: R1 the order-helper and month-end code has never run on the real store or with real BUY rows (every fresh dry run is the synthetic one with 0 BUY): say "built and unit-tested", the first real exercise is the first live list with BUY rows; R2 the NSE tick circular and the note on NSE/CMTR/76441 could not be re-read (NSE hosts refused by the proxy): label [Medium-High] kept, not upgraded; R3 the NF-3 note's "440 passed" was a hand-picked file set that excluded `test_w6_news_engine` (fresh run before the lead fix: 1 failed, 2826 passed, 2 skipped), the quoted figure is the fresh run after the fix, 2832 passed; R4 times in the records are IST only (a builder note carried another zone; converted); R5 the fresh lines q1-q7 are in `plan/Development_Report.md` 3A.27 and the PR bodies must match them.
* Not checked by the auditor: GitHub check status of the merged heads and PR bodies (GitHub refused for that session), the NSE circular PDFs, a real 390 px browser render, the full suite. The lead's fresh clones and GitHub's `website` job cover the last two.
* Also found by the Fix A builder, not by the audit: the case-against ATR (check 4) had the same two faults (whole-store bad-bar check, no demerger cut): fixed in #152; check 3 and the research grade replay still read across a cut (G225). Other points from the DH-2b review parked as gaps: G217.


**Check 2 fixes (17 Dec 2026, `main` `4f23730`).** Each of the seven fix PRs was built test-first on its own branch (the reproducing test failed before the fix), reviewed by the lead and checked in a fresh clone on the exact tree that went to `main`, stacked in merge order (`python -m pytest -q`: #135 `2738 passed, 2 skipped`, #134 `2752`, #136 `2768`, #137 `2771`, #138 `2807`, #139 `2812`, #140 `2825 passed, 2 skipped in 538.19s (0:08:58)`; `python engine/run_daily.py --dry-run` PASS, schema 2.1, every time); GitHub checks green before each merge. The two backtest reports were re-run after the merge (engine `4f23730`, market-data `bbf7a36`) and pushed to `backtest-log` `1d292a0`; the builder's own runs on the same tree gave identical numbers. Re-audit of the two re-run reports (india-backtest-auditor, fresh session, 17 Dec 2026 about 03:10 IST): AUDIT_CONFIRMED for both - re-runs byte-identical (71 s / 100 s); CAGR 0.11549912, max drawdown -0.24897911, Sharpe 0.400416, Sortino 0.529241, costs Rs 59,045.42, tax Rs 36,633.38 recomputed; verdict FAIL [C1] only (C1 needs 12.41%, misses by 0.86 points; C2 passes by 0.41, C3 by 0.54, C4 0.549, C5 gap 1.15); M4 passes; all 12 series-review rows supported (PNBHOUSING theoretical ex-rights 448.00, MAHLOG 372.02); deflated Sharpe 0.1825 at 920 / 0.1856 at 943 trials - fails at any count; findings low only.

**Check 2 (16 Dec 2026, `main` `586f063`, D46).** Scope: every item merged since A1 - NF-1, NF-2, NF-3, GR-1, GR-2, GR-3,
RU-2, SW-1, SW-2, MB-2, MB-3, MB-4 (+ MB-4b and the long TRI files #127), MB-6, RN-2, NR-2, DH-1, DH-2, DH-3, DH-3b - and
the two backtest reports. Five auditors that built none of it, read-only, each in its own clone, no web access; each checked
spec vs D-row, hard rules 1-5, the review rule (guard AND fault test), test quality, fixture sources and records vs code. The
lead re-ran the decisive reproductions (AR-E19, AR-N36, AR-N38, AR-N39, AR-D30 code path) before recording. No critical
issue; no breach of hard rules 1 (orders), 3 (sources) or 4 (Rs 0) found; rule 5 issue AR-N37 (Drive copy) and rule 2
issue AR-D32 (missing shown as nothing). Backtest reports (india-backtest-auditor): every metric, cost, FY tax and criterion
recomputes exactly (differences under 1e-6); both AUDIT_NOT_CONFIRMED on manual check M4 (AR-D30); independent verdict FAIL
either way (criterion 1 fails with or without the look-ahead). Not checkable offline: live Apps Script quotas, NSE index
names accepted by the MCP (gate P8), NSE's real Board Meetings wording (gate P6, G175).

**Step 7 (12 Dec 2026):** eight new issues found while researching how each gap is solved were added with the next
free IDs (AR-N27, AR-N28, AR-N29, AR-A05, AR-W14, AR-O22, AR-O23, AR-O24; gap rows G116-G123), plus three found by
the step 7 verifiers (AR-N30, AR-A06, AR-D26; gap rows G124-G126) and AR-D18 was
corrected (IPFT dates). How each issue is solved: `plan/Gaps_list.md` section 18.

**Step 7 PART A (12 Dec 2026, `main` 85519af):** two independent verifier agents (they wrote neither this report nor the
gaps list) checked every item of handover section C (49 rows) and section D (9 items) against code, data branches,
GitHub runs and the Vercel API. Result: no handover item lacks a row; wording / evidence corrected in AR-N01, N02, N06,
N08, N10, N12, N14, N17, N18, N20, N26, E02, E04, D02, D13, D15, W06, O01, O10, O13, G03; AR-W12 and AR-W13 found fixed
(Vercel API) and moved to section 9. Details: `plan/Gaps_list.md` section 16.


An independent verifier agent that did not write this report re-checked all 109 open rows (evidence opens on `main`
4058743 and says what the row claims; still open; severity follows section 0; register row exists; no D78 item;
no duplicates; summary counts) and 69 of the 108 closed rows (all Audit A and Audit B rows, 44 rows of the 9 Dec audit,
the REG / SPEC / 3A15 rows), the register edits and the counts table, and coverage of every helper finding and all 91
9 Dec IDs. It found 13 problems (a wrong line-number "fix" for D22a - line 277 was right; four weak evidence cells in
AR-N05, AR-N15, AR-N17, AR-N24 and one in AR-O14; four partial duplicates AR-D08/D25, AR-N26/G06, AR-O21/G06,
AR-W01/W02; a wrong REG count; two edits missing from section 11) and 3 minor notes. All were fixed before the merge.

## 13. Full audit of 21-22 Dec 2026 (register D149)

Jay ordered this audit himself (exception to D148 (2)). Twelve read-only auditors read the code, workflows, data branches, website, scripts and all records of `main` `079a0e4`; each finding was reproduced before it was kept. Fixes were written test-first on separate branches, reviewed by the lead and collected on `fix/audit-22dec`; `#229` and `a093d73` went first. Evidence, fix idea and test of every finding: the auditors' files (not in the repo). "Fixed" means: in code with a test. It works for Jay from the merge, and where said, from his paste or from the next run.

### 13.1 Counts

| Severity | Found | Closed (fixed, or decided by Jay) | Open |
|---|---|---|---|
| critical | 6 | 6 | 0 |
| high | 23 | 23 | 0 |
| medium | 72 | 72 | 0 |
| low | 46 | 45 | 1 (10-11, the clean-up) |
| **Total** | **147** | **146** | **1** |

(22 Dec 2026, after Jay's answers and #230-#233. When the table was written: 141 fixed, 1 open, 5 waiting for Jay.)

Seven faults were known before the audit started: F1 misread Gemini call prices (05-1), F2 no filings source after 23 Dec (10-1 fixed the fetch; 13.3 no 1: GitHub from Wed 23 Dec, D160), F3 a failed Friday loses the week's BUY list (07-1, 01-3), F4 false privacy alarm on hashes (`e5059bf`, `22a747d`), F5 the fund review dropped by a false alarm (`e5059bf`), F6 weak ACTIVE BUY strategies (13.3 no 3), F7 false headline flags on PAYTM and GLAND (06-8).

### 13.2 Every finding

| ID | Severity | What was wrong | Status |
|---|---|---|---|
| 01-1 | high | A held model stock that leaves nifty500.csv (index change or symbol rename) loses every sell rule except the red flag | fixed: `bef17f9`, `12deb71`, `46bbfb5` |
| 01-2 | medium | A second evening run on the same close with changed ranks records extra BUYs: over 20 positions and over the sector cap | fixed: `7f4a24c`, `643748e` |
| 01-3 | medium | New facts on F3: a missed weekly check also drops the rank exits, and the catch-up cannot fire when the morning falls back to the older store | fixed: `eb978a6` |
| 01-4 | medium | Dividend text with two amounts and one 'Per Share' is read as the smaller part | fixed: `0007623` |
| 01-5 | medium | A red-flag SELL recorded by the morning run disappears from the next lists, and its slot is not refilled that week | fixed: `1a26d30` |
| 01-6 | low | A SUSPECTED red flag on a held stock is hidden when the stock has no close today, is trimmed, or waits for LTCG; the weekly gap counter also skips stale stocks | fixed: `55a15b8` |
| 01-7 | low | Paper BUY with no bar on its fill day is carried up to 5 sessions; the backtest cancels it | decided 2a and fixed: `e55bcc1` (D161) |
| 01-8 | low | When cash is short, the alphabet decides which BUY is cut, not the rank | fixed: `1eec956`, `f920d7c` |
| 01-9 | low | 21 positions when a SELL cannot fill but the BUY for its slot does | fixed: `1eec956`, `bfc2026`, `80ab587` |
| 02-1 | high | The last safety check lets BUY rows through that break Jay's hard rules | fixed: `c5ac070` |
| 02-2 | medium | 'Sector against' is wrong for six sectors: the home-made sector line sinks 25-33% a year by construction | fixed: `2c6a2aa`, `f44f08d` |
| 02-3 | medium | Wrong prices, ranks and even NaN pass the validator; a NaN blanks the website | fixed: `eb23d25` |
| 02-4 | medium | Live-price guard passes a stock whose price scale changed overnight (split, bonus) | fixed: `e2131a9` |
| 02-5 | medium | SEBI and RBI can both be down and the list still says official feeds 'READ' and 'Red flags: clear' | fixed: `82d9653`, `48412e2`, `2063155` |
| 02-6 | medium | An expert call whose target or stop was already passed before the entry is scored as finished on day one | fixed: `ec96b66` |
| 02-7 | medium | The comparison with index funds is MISSING on almost every published list | fixed: `db3dad5`, `04b52db`, `2063155` |
| 02-8 | medium | Several forms of private data pass the privacy check | fixed: `72e09f8`, `04b52db`, `67f1c67`, `26fe148`, `a20f86c` |
| 02-9 | medium | Rules, tax rates and the backtest verdict in the file are never compared with their source files | fixed: `0683f42`, `5c32f2a`, `f25f4cd` |
| 02-10 | low | Quarter 1 of switch-on test 2 gives the model a 0.28-point head start | fixed: `40a617e` |
| 02-11 | low | An expert's 'AVOID' counts as negative in the scorecard but as neutral on the list | fixed: `6ddd155`, `31ba210` |
| 02-12 | low | Further wrong values the validator accepts | fixed: `0683f42`, `c0f651d`, `04b52db`, `46bbfb5`, `26fe148` |
| 02-13 | low | Two reasons for 'no new buys' have no plain words | fixed: `09795cb`, `920fd9b` |
| 03-1 | medium | "After costs and tax" return leaves out slab tax on dividends and idle-cash interest; "beats NIFTY 50" is shown as met only because of that | fixed: `e9bf58a`; on the page since the re-run of 22 Dec (`e3450ed`) |
| 03-2 | medium | Index-fund comparison on the Performance page is out of date and gives a reason that is no longer true | fixed: `115bf20`; on the page since the re-run of 22 Dec (`e3450ed`) |
| 03-3 | medium | After the 31 Dec quality-list review the ranking can stay on old lists until late July 2027 if no Claude session opens the copy PR | decided 4a and fixed: `e55bcc1` (D163) |
| 03-4 | medium | Backtest and weekly algo statistics silently use the 7-8 Dec 2026 index lists for every later date | fixed: `297340c`; used in the re-run of 22 Dec (`e3450ed`) |
| 03-5 | medium | A stock the review has CLEARED (CUPID) is still blocked in the live list, with no way to clear it | fixed: `3e2f180` |
| 03-6 | medium | The report's "live engine agreement: identical" check cannot see a real difference between live and backtest | fixed: `f686858`; in the report of 22 Dec (`e3450ed`) |
| 03-7 | low | The report understates how many member-days have no price | fixed: `791f107`; in the report of 22 Dec (`e3450ed`) |
| 03-8 | low | For the first 13 weekly checks only about 225 of 500 stocks could be ranked, and the report does not say so | fixed: `df60dd3`; in the report of 22 Dec (`e3450ed`) |
| 03-9 | low | The 3-year gap table counts an unfinished month as a full 3-year window | fixed: `db9982e`; in the report of 22 Dec (`e3450ed`) |
| 03-10 | low | Two part-months are counted as full months in the yearly excess and t-statistic | fixed: `5c8a15b`, `a81afc1`; in the report of 22 Dec (`e3450ed`) |
| 03-11 | low | Circuit-hit share is too low when a price band is known for only some days | fixed: `0f38554`; in the report of 22 Dec (`e3450ed`) |
| 04-1 | critical | Tracked algo signals and paper sub-ledgers are not rescaled on a split or bonus: false STOPPED, false SELL, false 50% loss | fixed: `7a35450` |
| 04-2 | high | A special dividend (or rights) ex-date is read as a stop-loss by the algo tracker, sub-ledger and backtest | fixed: `812c3a6`, `a81afc1`, `82f76cc` |
| 04-3 | medium | sector_rotation passed its screen on survivors only: no past Nifty 500 member has a sector | fixed: `07a71c8`; Information only since the re-run of 22 Dec (4.23% of stock-days still have no sector) |
| 04-4 | medium | Signals of an evening that did not run are lost for good from the tracker and all 17 sub-ledgers, with no note | fixed: `d382834` |
| 04-5 | medium | A stock can be an actionable BUY and an ACTIVE EXIT / avoid on the same day | fixed: `1167ede` |
| 04-6 | medium | EXIT signals are silently not computed for stocks outside the liquidity / gap screen | fixed: `20f1447` |
| 04-7 | medium | An EXIT strategy becomes ACTIVE on any negative average: low52_breakdown passes with -0.08% over 20 sessions (t 0.67) | decided 3b: stays as it is (D162) |
| 04-8 | low | Post-tax backtest pays tax with money it does not have (cash below zero, no interest) | fixed: `467bf37` |
| 04-9 | low | The 6-month liquidity window starts on the 28th for month days 29-31 | fixed: `80ab587` |
| 04-10 | low | --end does not stop the EXIT event study from reading prices after the end date | fixed: `a826e46` |
| 05-1 | critical | Nothing marks Gemini stock-call prices as unverified, and nothing keeps them out of the expert scorecard | fixed: `ed5c25a`, `63554bd`, `25e26b6`; the script part works after Jay's paste |
| 05-2 | high | A 12-page block can come back with no facts at all and the paper is still READ in full | fixed: `603e7f2`, `3c87e65`; the script part works after Jay's paste |
| 05-3 | high | Yesterday's paper uploaded or touched today is read as today's edition | fixed: `603e7f2`, `a92fb0e`; the script part works after Jay's paste |
| 05-4 | high | One network error on one facts file kills the whole import | fixed: `3839c47` |
| 05-5 | high | A single Drive error while the reader stops loses the day | fixed: `9519b05`; the script part works after Jay's paste |
| 05-6 | high | If GitHub refuses the start three times in 10 seconds the facts are never sent | fixed: `9519b05`; the script part works after Jay's paste |
| 05-7 | high | One PDF that Drive cannot open blocks every other paper until 12:30 IST | fixed: `7994695`; the script part works after Jay's paste |
| 05-8 | high | Gemini red flags on Eastern Coalfields never reach Coal India | fixed: `4367c17` |
| 05-9 | high | A printed ticker overrides the company name | fixed: `7410282` |
| 05-10 | medium | The switch cannot be made by changing the mode: load_config refuses gemini_script | fixed: `9c5d215`, `3b7df67`, `baeb600` |
| 05-11 | medium | On a busy day ET Wealth is read and a main paper is not; the budget of 18 leaves only 5 or 6 spare requests on a full Monday | fixed: `c717ea3`; the script part works after Jay's paste |
| 05-12 | medium | New facts on G273: the evening too, not only weekends | fixed: `9d4344e`, `747582e` |
| 05-13 | medium | The same paper uploaded twice is read twice and its news counts twice | fixed: `603e7f2`, `a92fb0e`; the script part works after Jay's paste |
| 05-14 | medium | The page count is taken from Gemini's first answer and never checked | fixed: `603e7f2`, `3c87e65`; the script part works after Jay's paste |
| 05-15 | medium | A block whose facts could not be saved is marked READ and never read again | fixed: `946e013`; the script part works after Jay's paste |
| 05-16 | medium | A paper uploaded after 10:20 IST is never read and nobody is told | fixed: `9519b05`; the script part works after Jay's paste |
| 05-17 | medium | The per-paper page log always says 0 pages read | fixed: `ac090da`, `603e7f2`; the script part works after Jay's paste |
| 05-18 | medium | Numbers outside stock calls are misread too, and no check looks at them | fixed: `63554bd` |
| 05-19 | medium | The lender or complainant gets the red flag: LICI and LICHSGFIN are flagged in today's file | fixed: `da99749` |
| 05-20 | medium | Headlines mapped to the wrong company | fixed: `f345067` |
| 05-21 | medium | A real adverse FDA result is missed while a good one is flagged | fixed: `d0a0b75`, `fa801c6` |
| 05-22 | low | parse_number drops a minus sign before a currency sign and reads two figures as a range | fixed: `18d0331` |
| 05-23 | low | Broken JSON text from Gemini is published as part of a fact | fixed: `3e66878` |
| 05-24 | low | Views on two sectors are mapped to one, and some theme words hit other subjects | fixed: `25654fa` |
| 06-1 | critical | Once the NSE runner is the source, routine filings become CONFIRMED red flags = forced SELL (17 harmless test filings did) | fixed: `5f95791`, `1b682f0` |
| 06-2 | critical | LIVE NOW: a SEBI order about other people trading in a stock, or front-running a big client, is CONFIRMED against that stock | fixed: `5f95791` |
| 06-3 | critical | The 200-character title cut removes 'clarification sought' / 'denies', so an unproven news report becomes CONFIRMED | fixed: `5f95791` |
| 06-4 | high | NSE filings made between the morning fetch (~09:45) and 15:30 IST are in no file, on any day | fixed: `ed627c8` |
| 06-5 | high | A missed or failed evening fetch is shown as 'NSE filings checked today' (status OK) | fixed: `aa2421e` |
| 06-6 | high | True hard events are missed or cancelled as "negated" (11 of 11 tested), so buys stay open | fixed: `fa801c6` |
| 06-7 | high | Flipping runner_route to 'source' on Wed 23 Dec evening loses that evening's filings and every dated board meeting | fixed: `d413b31`; no switch was made |
| 06-8 | medium | False SUSPECTED flags beyond PAYTM / GLAND block buys for days (22 of 103 test cases) | fixed: `da99749` |
| 06-9 | medium | Financial-year tax uses a brought-forward short-term loss before the same year's long-term loss | fixed: `85ef5b2` |
| 06-10 | low | 91-day T-bill yield is one auction behind (6.1449% of 9 Dec; 16 Dec was 6.1342%) and nothing refreshes it | fixed: `96e32d8` |
| 06-11 | low | NPS text says 'locked until 60'; since Dec 2025 a normal exit is also allowed after 15 years | fixed: `913ad27`, `12cccf5` |
| 07-1 | high | One bad symbol out of 500, or one old-price mismatch, stops the whole evening; every slot repeats the same draw (F3 root cause and fix design) | fixed: `79688bc`, `611d67f` |
| 07-2 | high | A split or bonus that NSE's list leaves out passes as a real crash: false stop-loss SELL, no gate | fixed: `9a77d41`, `7069da3`, `8d3751d`, `d5b154e`; Jay is asked whether he wants it (13.3 no 5) |
| 07-3 | medium | After Jay's one-time PC price backfill (G042) the evening will fail about 1 night in 6 | fixed: `ba5d1c4` |
| 07-4 | medium | A placeholder row in the Nifty 500 list turns the price job red every night, although the output is only a log | fixed: `2ba2c4e` |
| 07-5 | medium | Live now: 230 company names missing from the NSE name list because of one placeholder row | fixed: `2ba2c4e` |
| 07-6 | medium | Rollback copy: five failed pushes are silent, the log says it worked, and the only verified store is then overwritten | fixed: `a20242f` |
| 07-7 | medium | INFIBEAM history in the backtest store holds an unadjusted 1:1 bonus | fixed: `69151e3`; acts after the next past-members run |
| 07-8 | low | A bar NSE adds late inside the stored span is never picked up | fixed: `1ea8a4a` |
| 07-9 | low | If NSE's snapshot answers an older session, newer stored bars are cut off | fixed: `1ea8a4a` |
| 07-10 | low | A small real bonus is refused when the stock rises on the ex-date | fixed: `fc3452b` |
| 07-11 | low | The Monday 'engine tests run in the cloud' line has been empty in every run | fixed: `e186b28` |
| 08-1 | high | The 11:07 IST GitHub fallback for the morning list has never arrived in time (0 of 7); one GitHub token is the only thing that starts the morning list | fixed: `9c248f4`, `64402af`, `d90f3bd` |
| 08-2 | high | The late NSE filings fetch runs after midnight every time, so filings made between about 19:21 and 24:00 are never read, and gate P4 counts it as a pass | fixed: `d66279a`, `d90f3bd`; the timer part works after Jay's paste |
| 08-3 | medium | The first real failed morning run (or the PF-1 rehearsal) turns CI red for every later pull request | fixed: `999c469` |
| 08-4 | medium | F4, new facts and exact fix: 54% of evenings will fail the scan; FT article links (UUIDs) are a second source | fixed: `22a747d` |
| 08-5 | medium | A private number at the end of a sentence passes the redaction, the validator and the secret scan | fixed: `cf95501`, `72e09f8` |
| 08-6 | medium | In 2027 without the holiday list, a missing morning list is reported green the same day, even when the price store already proves the day was a session | fixed: `c1cf67c` |
| 08-7 | medium | The same known problem mails Jay red about 10 times a day, which hides new faults | fixed: `ae5587a` |
| 08-8 | medium | After GR-4 the morning run is started by GitHub's bot, so its failure mail does not go to Jay | fixed: `9dde929`; the timer part works after Jay's paste |
| 08-9 | medium | The health check says OK while the price job is failing | fixed: `c4d7e87` |
| 08-10 | medium | Timer: one short GitHub error loses the slot, and a failed mail silences the whole day | fixed: `9dde929`; the timer part works after Jay's paste |
| 08-11 | medium | The daily list depends on an unpinned pytest download | fixed: `17fc976`, `e7f185d` |
| 08-12 | medium | No warning before a hand-kept constant runs out; after 6 Jan nobody is told in advance | fixed: `2ae583e` |
| 08-13 | low | A short GitHub read error makes a false red and a permanent review issue | fixed: `3128f6d`, `5e573e8` |
| 08-14 | low | The retry can cancel the timer's waiting run, and then a second failure ends the day | fixed: `b2f10be` |
| 08-15 | low | Repository growth about 230 MB a year; two branches are missing from the size and rotation lists | fixed: `198fd92` |
| 08-16 | low | Small personal facts in the public repository | fixed: `bcb9c1b` |
| 08-17 | low | The Gemini reader accepts only HTTP 204 from GitHub, the timer accepts 200 and 204 | fixed: `d57fea0`; the script part works after Jay's paste |
| 09-1 | high | A tab left open keeps showing an old list as "Fresh ... (today)" | fixed: `87787a9`, `6af9e12` |
| 09-2 | high | Stale data does not block the BUY rows, GTT numbers or order tickets of Today's list | fixed: `af495ac` |
| 09-3 | high | A holdings file older than a split gives a false SELL and a SELL ticket | fixed: `ce71db7` |
| 09-4 | medium | BUY limit uses the list's live quote on any later day and never shows its time | fixed: `33a8025` |
| 09-5 | medium | The fictional SAMPLE profile stays in use as 'your profile' after Jay loads his own holdings | fixed: `f0213ac` |
| 09-6 | medium | Daily price chart draws a missing close as a fall to zero | fixed: `27e43b6` |
| 09-7 | medium | TRIM sells too few shares: the holding is still above 10% afterwards and TRIM repeats for days | fixed: `b03ee45` |
| 09-8 | medium | Harvest preview tells Jay to 'use the unused exemption' while carried-forward losses would be eaten instead | fixed: `0d3fa4f` |
| 09-9 | medium | SELL ticket for one of several lots shows the tax of the wrong lot | fixed: `3c61068` |
| 09-10 | medium | Triage 'harvest value' ignores how much gain there is to offset | fixed: `4594bf8` |
| 09-11 | medium | All day long a missing morning run is only a calm 'not published yet' note | fixed: `0678ba4` |
| 09-12 | low | A buy date in the future is accepted | fixed: `48776b7` |
| 09-13 | low | A net loss written as a negative booked gain is silently read as 0 | fixed: `018b322` |
| 09-14 | low | Python and browser use a different loss set-off order, so carried-forward losses differ | fixed: `f1846dd` |
| 09-15 | low | paper_clock lines[].glossary goes into HTML without escaping | fixed: `69218cd` |
| 09-16 | low | The backup file leaves out the demat label of each lot | fixed: `2791766` |
| 09-17 | low | Outdated or untrue help text | fixed: `9d15ccb` |
| 10-1 | high | Filings made from about 19:22 to midnight are never read, and gate P4 counts such a day as passed | fixed: `d66279a`; the timer part works after Jay's paste |
| 10-2 | medium | P4's fail rule and D142 contradict each other; health turns red every session from Thu 24 Dec | decided: GitHub from Wed 23 Dec evening (D160); the texts now say the same everywhere (records, this branch) |
| 10-3 | medium | Adding the 2027 NSE holiday list, as gate D-1 and the runbook say, turns CI red | fixed: `e347cf4`; the script part works after Jay's paste |
| 10-4 | medium | Plan dates that can no longer be met after P4 and the 18 Dec price-job loss | fixed: plan dates re-checked (records, this branch) |
| 10-5 | medium | After 6 Jan nobody can accept changed NSE quality lists, so half the rank can run on old lists for months | decided 4a and fixed: `e55bcc1` (D163) |
| 10-6 | medium | The site tells Jay that BUY rows appear on Friday evening and Saturday; they are only ever published on the next session's morning list | fixed: `a0c90f4`, `33ef0ff` |
| 10-7 | medium | 25 open gaps and 4 open decisions stand in no plan item | fixed: plan item LE-1 and 13.3 (records, this branch) |
| 10-8 | medium | The records no longer say truly what is open | fixed: statuses, counts and rows corrected by script (records, this branch) |
| 10-9 | low | The 10:31 'no newspaper facts' alarm can mail a false red after GR-4 | fixed: `9dde929`, `9519b05`; the alert time stays Jay's (13.3 no 7); the timer part works after Jay's paste |
| 10-10 | low | The 'Sir' to 'Jay' replacement destroyed the meaning of D107 and similar lines | fixed: three lines reworded (records, this branch) |
| 10-11 | low | Files and jobs nothing needs any more | **open**: the compare job now stops by itself after the switch (`3b7df67`); the files were deleted on 24 Dec 2026; ten old branches are left for Jay (G295) |
| 11-1 | medium | One index file a day behind makes every later pull request red | fixed: `8e417b8` |
| 11-2 | medium | Adding the 2027-28 tax rates (needed by 31 Mar 2027) turns the checks red | fixed: `00b5e21` |
| 11-3 | low | 28 number limits of the data contract are never checked | fixed: `67f1c67` |
| 11-4 | low | Help text: wrong tick example, and two entries say data is missing that is published | fixed: `562a8f8` |
| 11-5 | medium | Seven rules that protect the list or the backtest can be broken without any test noticing | fixed: `cf49d3c` |
| 11-6 | medium | Money rules on the website that no test protects | fixed: `2055404` |
| 11-7 | medium | Mutual-fund price and index-file guards have no test | fixed: `cf49d3c` |
| 11-8 | low | Three tests promise more than they check | fixed: `cf49d3c` |
| 11-9 | low | Smaller guards with no test | fixed: `cf49d3c` |
| 12-1 | critical | LIVE NOW: Jay's answers of 10 Dec 2026 on 'two papers' (Dec3, Dec13, Dec15) are not in the code; any two papers make a flag CONFIRMED = forced SELL. COALINDIA is on the site that way today | fixed: `c9a15b3` |
| 12-2 | low | One magazine can count as 'two papers', and two magazines as one, because the count uses the day's code (MAG1, MAG2) and not the name | fixed: `bd01e77` |
| 12-3 | low | Help text says the live price check fails 'within 1% of the upper band'; that check has never run | fixed: `dbfd6d4` |
| 12-4 | low | Documents and settings still argue from 'the repo is private' and 'Claude reads the papers permanently' | fixed: old record, spec and two code comments (records, this branch); the `news_reader.json` note changes with the GR-4 switch |

### 13.3 Decisions for Jay - all answered on 22 Dec 2026 (register D159-D167)

**Answers:** 1 = GitHub from Wed 23 Dec evening, without gate P4 (D160); 2 = a (D161); 3 = b (D162); 4 = a (D163); 5 = a (D164); 6 = R3 no, R4 weekly, R8 information (D165); 7 = b, 10:31 stays (D166); 8 = a (D166); 9 = see D167; 10 = b (D159). The table below is the question as it was put.

"Suggested" is the auditor's or the lead's view.

| No | Question | Choices | When | From |
|---|---|---|---|---|
| 1 | **What reads the NSE filings after the 09:30 task is deleted on Wed 23 Dec?** Gate P4 (three sessions of proof for the GitHub route) stands at 0 of 3: the late fetch always came after midnight. With the new evening slots the first possible sessions are Wed 23, Thu 24 and Mon 28 Dec (25 Dec is a holiday), so P4 passes on Mon 28 Dec at the earliest. | (a) keep the 09:30 task for its filings step only (no papers) until P4 passes; (b) switch GitHub to source on Wed 23 Dec evening without the proof (patch ready); (c) neither: no NSE filings on the lists of 24 and 28 Dec, shown as not checked | Before Wed 23 Dec evening. With (a) or (c) the switch comes on Mon 28 Dec, so gate P5 becomes 29, 30, 31 Dec; with (b) it stays 28, 29, 30 Dec | 10-2, G294, D142 |
| 2 | **Paper BUY whose stock has no price on its fill day:** the live ledger waits up to 5 sessions, the backtest cancels it. | (a) cancel it, as the backtest does (auditor's suggestion: the signal is old by then); (b) keep waiting, and make the backtest do the same | Any time | 01-7, G292, W3a-1 |
| 3 | **How strong must an algo strategy be to count as "Passed screen"?** Today a BUY strategy passes with a small profit per trade even when it lost against simply holding the NIFTY 50, and an EXIT strategy passes on any negative average. Run of 21 Dec 2026: four BUY strategies pass (donchian_55 t 0.47, ema200_rising 0.08, gap_up_hold -0.20, ma_cross_20_50 -0.44) and three EXIT ones (trend_break t 3.76, gap_down_hold 2.38, low52_breakdown 0.89). R2 (demote about 12, drop gap-up and squeeze) waits for the same answer. | (a) stricter (recommended by the lead): BUY only if it beats the NIFTY 50 TRI after all costs and tax with t of 2 or more; EXIT only if the 20 sessions after the signal are at least 0.30 points worse than the market with t of 2 or more. Then no BUY strategy passes and low52_breakdown stops keeping stocks out of BUY; the rank model, its list and your holdings rules do not change. (b) as today, the page keeps saying "not proven" | Any time; one letter | 04-7, F6, G291, G069, R2 |
| 4 | **NSE quality lists after 6 Jan** (half of every rank). NSE changes them on the last session of December. A changed list waits for a Claude session to accept it; after 6 Jan there is none, and the old list would stay until late July 2027. | (a) a changed list that passes every check is used by itself after 7 days, marked UNREVIEWED, health amber (recommended by the lead); (b) somebody accepts it by hand in the first days of January and July | Before Mon 4 Jan | 03-3, 10-5, G290, S3, ST7-10, ST8-4 |
| 5 | **A jump of about 30% or more with no split, bonus or demerger in NSE's list** switches both stop-losses, trim, algo exits, gain and loss off for that lot and says "check by hand" (built: paper portfolio, page, algo, backtest). This stops a false SELL when NSE forgets an event. The cost: after a real crash of that size the stop-loss is silent until somebody checks. On the site you can end it yourself for a jump more than 400 days old (cost_basis_checked=yes in that holdings row); a newer one needs a reviewed row, and after 6 Jan that is yours. | (a) keep it; (b) show the SELL and the warning together; (c) end the silence by itself after N sessions | Before Mon 4 Jan | 07-2, G293, D22b |
| 6 | **R3, R4, R8.** Newest report (22 Dec, one 4-year path, after capital-gains tax; manual audit still pending): the model 11.78% a year. R3: NSE's exact momentum score 10.34%, below the model (in the audited report of 19 Dec it was above: 11.85% against 10.68%). R4 with a 15 / 45 buffer: monthly 12.66%, quarterly 12.94%, half-yearly 8.75%; largest fall 19.7% monthly and 16.5% quarterly against 24.8% for the model. The order moves from report to report, so none of these gaps is proof. R8: 80 of 500 stocks hit a circuit in 126 sessions. | R3: adopt / no (your rule: only if it beats the model; in the newest report it does not). R4: change / keep weekly. R8: exclude such stocks / keep as information | After the manual audit of the report | 10-7, G054, G297 |
| 7 | **Time of the "no newspaper facts" alarm.** It checks at 10:31 IST; on two of three weekdays the facts were ready only 8 and 22 seconds before. | (a) 10:50 (suggested): add the Script Property READER_ALERT_AT = 10:50 in "MarketMind timer"; (b) leave 10:31 | With the paste of the timer script | 10-9, G243 |
| 8 | **The planned-failure rehearsal PF-1** (you press Run once at about 09:20). It must come before gate P5. | (a) Thu 24 Dec 09:20 (also Gemini's first day alone); (b) drop it: 08-3 and the retry have tests; (c) after P5 | Before Thu 24 Dec | 10-4, G091 |
| 9 | **Small "do or cut" items:** hold / reduce rule for funds (G228); fund sectors inside the sector cap - no source yet (G242); research replay with past sector members (G247); where the spot-check record is kept (G219). | do / cut, one word each | Before the final clean-up | 10-7, G228, G242, G247, G219 |
| 10 | **NSE filings are now fetched five times a weekday instead of three** (and at the weekend), so that filings made at night are not lost. Same six feeds, same plain request. NSE's feed page gives no number of fetches; but the choice you accepted on 13 Dec (D82 no 1) and our own note of 16 Dec say three, and NSE's general website terms forbid systematic collection (known risk, already recorded). | (a) five fetches are fine; (b) back to three: evening 21:30, night 23:15, morning. **ANSWERED 22 Dec 2026: (b), built as D159** | Before gate P4 passes | 08-2, AD10, G133 |

### 13.4 Not checked, or proven only by a live day

* The scripts in Jay's Google account: tested in a copy of the Google environment, not run there. Pasted by Jay on 22 Dec 2026 about 12:55 IST; the first real evening and morning prove them.
* The new morning slots, weekend price tries, one-mail-a-day rule and the 11:20 check: tested; the first real days prove them (gate P5, G298).
* The new backtest report (22 Dec 2026, D158) passed the numeric recompute of the backtest auditor (AUDIT_CONFIRMED, own verdict FAIL like the report). Its manual checks M1 to M13 were done the same day: 13.5 (G297 closed).
* 05-18: only stock-call prices and index, Brent, rupee and gold figures are checked against other sources. IPO sizes are not compared, on purpose: no decision asks for it.
* Pull request #230 (branch `fix/audit-22dec`; the `main` commit is its merge commit). Fresh copy of `80ab587`: `4742 passed, 2 skipped, 2 warnings in 785.87s (0:13:05)`; website core 540 passed, 0 failed; dry run `PASS ... schema 2.1: 7 actions, 5 red flags, contract OK, todays_list FINAL: 0 BUY, 20 WATCH`; secret scan 530 files, 0 findings. Only these records and the list of 22 Dec were added after it.
* Tax and cost rates were compared with the records and the sources named there; Vercel and Google settings were not opened.

### 13.5 Manual checks M1 to M13 of the backtest report (22 Dec 2026; G297, D158, D169)

Report `backtest_2026-12-11_4c5cdaa57e_e090e0cb.json` (branch `backtest-log`), checked with the india-backtest-auditor skill in a session that had not touched the backtest. Own scripts read the raw price files, the lists and the report; they do not use engine code (only M2, M4 and M11 run the engine, on purpose). **Result: AUDIT_CONFIRMED; own verdict FAIL [C1], as the report says. Real money for the stock model: no.** No critical finding.

| # | Check | Result | Evidence |
|---|---|---|---|
| M1 | Same program | PASS | Code `e090e0c` and all inputs have the hashes named in the report (price store `f987c9b`). `main` has moved since (04-9, 01-9), so the whole backtest was run on `main` `0d43240` too: same verdict and the same curve for all three weightings; in the default run only a rank number printed on 3 sells differs by 1 or 2 |
| M2 | A re-run gives the same | PASS | Full re-run: every result equal, 11.784717% a year. Only the trial-count note, one spread figure and the file's own hash differ, because an older algo statistics file was used. The 1,000 random portfolios again: file identical, percentile 31.5, t 0.175 |
| M3 | Members of that day | PASS | Own rebuild of the Nifty 500: 500 or 501 names on 4 dates (146, 128, 102 and 65 of them no longer members today); 0 of 205 buys in a stock that was not a member that day; 12 buys in 11 stocks that left later. NSE's own releases of 28 Feb 2024 (with 19 Mar 2024), 23 Aug 2024 (with 25 Sep 2024) and 23 Feb 2026 equal the file name by name. Known limit: a missed interim swap would not show |
| M4 | No look into the future | PASS | All 390 fills are on the next session at that day's raw open. Every price after 9 Jun 2023, 18 Oct 2024, 25 Jul 2025 and 13 Mar 2026 was replaced by nonsense: trades and curve up to that day did not change |
| M5 | Lists known before use | PASS | Quality lists count from their effective date, and not before the index existed (20 Dec 2024 read in NSE's release). Ranks worked out separately on 5 dates (1,928 rank numbers): 0 differences |
| M6 | Splits and bonuses | PASS | 157 events: no false jump in any stock that was held; only CGCL and EASEMYTRIP (up 20% on the ex-date, not held) and PFC moved more than 12%. By hand: BSE 2:1 on 23 May 2025 (6,996.50 / 3 = 2,332, opened at 2,358) and PFC 1:4 on 21 Sep 2023, both against NSE. PFC has no price rows around its date (known source gap) and was never bought |
| M7 | Benchmarks with dividends | PASS | The TRI files have the hashes of the manifest; NIFTY 50 with dividends 10.41%, price only 9.17%, gap 1.24 points a year; close of 11 Dec 2026 equal to NSE (25,921.80) |
| M8 | Costs and tax on | PASS | Slippage x1, dated `costs_tax.json`; every trade cost and every year's tax worked out again by the auditor script |
| M9 | No cherry-picking | PASS, with a note | Three weightings; all 54 grid cells reported for each fill rule and regime setting. Default 40 / 18% / 20 / weekly set before the first run (8 Dec 2026) and unchanged; it is not the best cell (13 of 54, itself included, reach 11.78% or more; best 13.94%). Note: rules around it changed after results were seen (D125, G174, 01-8); 1,941 trials are counted for that |
| M10 | Unseen data | **FAIL (major, known, BA-3)** | None: every choice was made in December 2026, after the whole window. The report and the page call it in-sample. No fix is possible in a backtest; the paper clock is the test |
| M11 | Double slippage | FAIL stays FAIL | 10.93% a year; then C1, C2 and C3 fail (C1 alone today) |
| M12 | No test data inside | PASS | No synthetic marker in store, config or report |
| M13 | Sell rules as set | PASS | All 185 sells, not only 10: 100 rank, 69 trailing, 16 entry stop - each right on own closes, none late. Never more than 20 positions or 5 a sector. Stocks kept past rank 40: EXIDEIND (no quality list for 11 weeks) and NESTLEIND (no price that day), both as the live rule. No trim and no red-flag sell happened in this window, so those two rules are not proven here |

Two more checks: demerged stocks are left out from 20 sessions before their ex-date; starting only on the ex-date gives the same 11.78%, so this is no hidden help. The report's note "live ranks different on 4 of 4 dates" comes from later repairs (VEDL, IEX); the top 40 are the same names on 4 and 11 Dec.

What the checks changed: two tests turned every pull request red as soon as an audit result was written, until the next list; they now write that line again as the daily run does. The audit line on the site and in the verdict file.

## 14. AI Studio audit #1 of 21 Dec 2026, checked by Claude on 22 Dec 2026 (register D169 (2), D170)

Jay's Google AI Studio audit (file "Audit #3" in his Drive) has 113 entries = 104 different findings, numbered AS-1 to AS-104 here. The report read the code of 20 Dec 2026 (`07c2b93`), before the full audit of section 13 was merged; Claude checked every finding against `main` `e1d9239`. Each "to fix" finding is reproduced again on the day's `main` before its fix; one that no longer reproduces is closed with that reason.

### 14.1 Counts

| Result | Findings |
|---|---|
| already fixed | 16 |
| wrong | 13 |
| Jay's decision | 18 |
| really new, to fix | 43 (high 2, medium 12, low 29) - all fixed and merged 23 Dec 2026 |
| really new, closed without a fix (low) | 14 |
| **Total** | **104** |

Critical: 0.

### 14.2 Every finding

| ID | Severity (new ones) | What the report says | Result on `main` `e1d9239` |
|---|---|---|---|
| AS-1 | - | The page log shows 0 pages | already fixed: 05-17 |
| AS-2 | medium | `uploadPdf_` parses JSON before it checks the HTTP code (`tools/apps_script/gemini_reader.gs:786`) | new, to fix: batch B5, G313 |
| AS-3 | - | Three imports on one HTTP 200 | already fixed: 08-17 |
| AS-4 | - | A Drive glitch wipes the facts | already fixed: 05-15 |
| AS-5 | low | Wrong order and one extra request when a block is split (`tools/apps_script/gemini_reader.gs:1238`) | new, to fix: batch B5, G314 |
| AS-6 | - | The PDF split is not awaited | wrong: live proof 22 Dec 2026 10:23 IST: ET split into 13 + 13 pages |
| AS-7 | low | A budget of 0 becomes 18 (`tools/apps_script/gemini_reader.gs:648`) | new, to fix: batch B5, G315 |
| AS-8 | low | The store check is missing in "Record the failed step" (`.github/workflows/daily_run.yml`) | new, to fix: batch B7, G323 |
| AS-9 | - | The old store is pushed when NSE is down | wrong: the run is red and the list uses the last verified store |
| AS-10 | low | The web-facts branch is not refused (`benchmarks_probe.yml`) | new, closed without a fix (D170); G345 |
| AS-11 | - | G148 code that nothing uses | **deleted** 24 Dec 2026 (G295) |
| AS-12 | - | A failed push of the probe log is silent | already fixed: 07-6 |
| AS-13 | - | The temp folder is not deleted | wrong: the GitHub machine is thrown away after the run |
| AS-14 | - | The mail flag is set before the mail is sent | already fixed: 08-10; on purpose in the reader, so that no second mail goes out |
| AS-15 | - | The CSV has a BOM | wrong: no code breaks on it |
| AS-16 | medium | A newspaper's "found no fraud" makes a minor penalty CONFIRMED (the filing part was fixed by 06-1) (`engine/redflags/rules.py`) | new, to fix: batch B1, G302 |
| AS-17 | medium | "not downgraded to D" is CONFIRMED; "revokes credit line after default" is ignored (the licence part was fixed by 06-6) (`engine/redflags/rules.py:177`) | new, to fix: batch B1, G303 |
| AS-18 | high | The word "reaffirmed" or "release of pledge" cancels a real default or pledge in the same text (`engine/redflags/rules.py:202`, `:426` `_type_cue`) | new, to fix: batch B1, G304 |
| AS-19 | low | Dividend rows dropped in the offline upgrade (`backfill.py:240`) | new, closed without a fix (D170): 500 of 500 stocks are fine; G345 |
| AS-20 | low | A health line swallows "run=123" (`engine/ops/health_report.py:127`) | new, to fix: batch B7, G324 |
| AS-21 | low | `algo_stats` ignored (`backtest_evidence.py:753`) | new, closed without a fix (D170): today's numbers are right; G345 |
| AS-22 | - | Symbol rules differ | wrong: 0 of 3,182 NSE symbols has "." or "_" |
| AS-23 | - | Rights factor and volume | Jay's decision: D128 (7) |
| AS-24 | low | "Rs 5 including Rs 2" is read as 7 (`store.py:521`) | new, closed without a fix (D170): 0 of 3,671 dividends; G345 |
| AS-25 | medium | Items on pages marked UNREADABLE are kept (`engine/news/gemini_import.py`, about line 480) | new, to fix: batch B4, G311 |
| AS-26 | medium | "GDP -1.2%" becomes +1.2 (`engine/news/facts.py` `parse_number`) | new, to fix: batch B4, G312 |
| AS-27 | low | The compare tool ignores the sign | new, closed without a fix (D170): it stops after Wed 23 Dec; G345 |
| AS-28 | - | A loose VERIFIED-OK check | wrong: no job writes such a commit subject |
| AS-29 | low | Two list folders of the same date are mixed (`engine/sources/mf_tracking.py` `_expire_lists`) | new, to fix: batch B7, G325 |
| AS-30 | medium | An order "in the scrip of ABC" flags ABC (`engine/redflags/rules.py:688`) | new, to fix: batch B1, G305 |
| AS-31 | low | A third duplicate override row (`classify.py`) | new, closed without a fix (D170); G345 |
| AS-32 | low | A bad CSV is read without a fetch log (`symbol_master.py`) | new, closed without a fix (D170); G345 |
| AS-33 | - | "OIL" in capitals means Oil India | Jay's decision: D102 |
| AS-34 | low | A number of 19 or more digits passes the privacy check (`engine/validate_latest_json.py:85`) | new, to fix: batch B2, G306 |
| AS-35 | low | Five store edge cases (`store.py:86`) | new, closed without a fix (D170); G345 |
| AS-36 | low | XML entities stay in loose XML (`engine/news/filings_fetch.py:124`) | new, to fix: batch B7, G326 |
| AS-37 | low | The TER date is compared as text (`amfi_ter.py:230`) | new, closed without a fix (D170); G345 |
| AS-38 | low | 16 hygiene points | new, closed without a fix (D170); G345 |
| AS-39 | medium | A false -38.8% loss on a demerger ex-date; a BUY of that day closes as a 0-day trade (`engine/algo/subledger.py` `_session`) | new, to fix: batch B6, G318 |
| AS-40 | low | The Turtle stop is null in the live file (`engine/algo/live.py:182`) | new, to fix: batch B6, G319 |
| AS-41 | low | An algo BUY stays actionable for a stock that has left the index (`engine/decision/pipeline.py` `_algo_section`) | new, to fix: batch B6, G320 |
| AS-42 | low | The paper clock drops the EXPIRED flag (`paper_clock.py:449`) | new, closed without a fix (D170); G345 |
| AS-43 | low | The key of the placebo cache does not hold the costs (the overdraft part was fixed by 04-8) (`engine/algo/algo_backtest.py:876`) | new, to fix: batch B6, G321 |
| AS-44 | - | A quote with a time in the future | already fixed: 02-12 |
| AS-45 | medium | E-mail or PAN-like text in one news link blocks the whole list (0 of 7,947 old links had it) (`engine/decision/latest21.py:281`) | new, to fix: batch B2, G307 |
| AS-46 | low | A signal that opens below its stop is tracked (`engine/algo/live.py:266`) | new, to fix: batch B6, G322 |
| AS-47 | low | Call target scaling on a suspension plus a split (`scorecard.py:123`) | new, closed without a fix (D170); G345 |
| AS-48 | - | - | wrong: the report itself says it is safe |
| AS-49 | - | A return 100 times too big | wrong: `app.js:2246` only rounds; the same at `07c2b93` and `079a0e4` |
| AS-50 | high | The alert cards on Today and My Portfolio print the raw alerts while Today's list shows WATCH (HEGAM, HINDUNILVR, VEDL, TMPV) (`website/assets/app.js:1214` `alertsHtml`) | new, to fix: batch B3, G308 |
| AS-51 | medium | A lot without a buy date has its loss treated as short-term (part fixed by 09-10) (`website/assets/wealth_core.js:626`) | new, to fix: batch B3, G309 |
| AS-52 | - | The stop-loss runs on an unexplained jump | already fixed: 07-2 |
| AS-53 | - | A buy date in the future gives NaN | already fixed: 09-12 |
| AS-54 | medium | The "i" popup shows expired rates as valid (the PPF rate is valid until 31 Dec 2026) (`website/assets/help.js:20`) | new, to fix: batch B8, G329 |
| AS-55 | low | The size cell ignores HELD_NOT_VALUED (`website/assets/app.js:608`) | new, to fix: batch B8, G330 |
| AS-56 | medium | EXIT or HARVEST is shown on DEMERGER_ADJUSTED or UNADJUSTED_CASH_EVENT (`website/assets/wealth_core.js:626`) | new, to fix: batch B3, G310 |
| AS-57 | - | [object Object] in the sample | wrong: the generated sample has text |
| AS-58 | low | The backup reminder shows without tags (`website/assets/wealth_core.js:2608`) | new, to fix: batch B8, G331 |
| AS-59 | medium | The Planner gives two answers for arbitrage, 7.00% and 6.09% at 13 months (`website/assets/wealth_core.js:453`, `:1470`) | new, to fix: batch B8, G332 |
| AS-60 | low | A TRIM over two demats counts the DP charge once (`website/assets/app.js:846`) | new, to fix: batch B8, G333 |
| AS-61 | low | A loss typed as "-10000" is read as 0 (`website/assets/wealth_core.js:1291`) | new, to fix: batch B8, G334 |
| AS-62 | low | Next month's tick is missing on the last evening (`wealth_core.js:2343`) | new, closed without a fix (D170); G345 |
| AS-63 | low | The old % stays on a ticket that was cut (`website/assets/wealth_core.js:2182`) | new, to fix: batch B8, G335 |
| AS-64 | low | A "not checked" pill on a BE / BZ stock (`website/assets/wealth_core.js` `checkInputs`) | new, to fix: batch B8, G336 |
| AS-65 | low | "Tata" matches any Tata holding (`website/assets/app.js:1082`) | new, to fix: batch B8, G337 |
| AS-66 | low | The performance chart can cut off the 100 line (`website/assets/app.js:2297`) | new, to fix: batch B8, G338 |
| AS-67 | low | The profile file accepts null (`website/assets/app.js:2687`) | new, to fix: batch B8, G339 |
| AS-68 | low | 14 calculator edge cases, e.g. two quantity columns (list: A68 of the report) (`website/assets/wealth_core.js`, `website/assets/tools.js`) | new, to fix: batch B8, G340 |
| AS-69 | low | RSI, XIRR and date edges (`tools.js:41`, `:78`) | new, closed without a fix (D170); G345 |
| AS-70 | low | 18 small page points, e.g. P&L "Rs 0" when there is no price (list: A70 of the report) (`website/assets/app.js`) | new, to fix: batch B8, G341 |
| AS-71 | low | `.dot` and `.dot.partial` have no CSS (`website/assets/app.css`) | new, to fix: batch B8, G342 |
| AS-72 | low | The browser test skips 43 of 70 vector groups (`website/tests/`) | new, to fix: batch B8, G343 |
| AS-73 | - | The PDF parts stay 30 days in the Drive Bin | Jay's decision: O046; Jay, 22 Dec 2026: leave it (D170) |
| AS-74 | low | "weekdays" in comments; the reader runs at weekends too (D142) (`tools/apps_script/gemini_reader.gs:3`, `:35`, `:46`, `:54`) | new, to fix: batch B5, G316 |
| AS-75 | - | The weekly job uses an unverified store | wrong: it is only a cross-check |
| AS-76 | low | A paper uploaded before midnight for the next day is missed (`tools/apps_script/gemini_reader.gs:720`) | new, to fix: batch B5, G317 |
| AS-77 | - | No mail when the token fails | already fixed: 05-6 |
| AS-78 | - | The Monday probe runs without pyyaml | already fixed: 07-11 |
| AS-79 | low | Stale CSV rows and comments (`.github/dependabot.yml:3` and others) | new, to fix: batch B7, G327 |
| AS-80 | - | A false OK for a past member | wrong: 0 of 184 |
| AS-81 | low | A PAN in lower case passes two scanners (`engine/redflags/sources.py:42`, `engine/ops/secret_scan.py:47`) | new, to fix: batch B7, G328 |
| AS-82 | - | "Sir" in the engine | already fixed: D147 |
| AS-83 | - | "Sir" on the website | already fixed: D147 |
| AS-84 | - | "The verdict is not a lock" | Jay's decision: D13, D39 |
| AS-85 | low | A few stale help texts, e.g. "unknown pledge" (`website/data/glossary.json`) | new, to fix: batch B8, G344 |
| AS-86 | - | The 10:45 timer comes before Gemini has finished | Jay's decision: D166 |
| AS-87 | - | Gemini is not done by 10:40 | Jay's decision: D166, D142; it happened on 22 Dec, facts at 12:32 IST |
| AS-88 | - | The filings cron has a 3-hour window | already fixed: 08-2 |
| AS-89 | - | The retry displaces the reader's run | already fixed: 08-14 |
| AS-90 | - | The Monday probe takes over 15 minutes | already fixed: 07-11 |
| AS-91 | - | The morning run takes 5-6 minutes | wrong: really 2-3 minutes |
| AS-92 | - | Config and tests were not audited | already fixed: the full audit covers them, D149 |
| AS-93 | - | The ASM probe block | **deleted** 24 Dec 2026 (G295) |
| AS-94 | - | Two timer probe functions | **deleted** 24 Dec 2026 (G295) |
| AS-95 | - | `filings_headline_probe` and `reader_compare` | **deleted** 24 Dec 2026 (G295) |
| AS-96 | - | Delete the gemini-helium file | wrong: helium is the right model, D147 |
| AS-97 | - | `copies_body` | kept: a test uses it |
| AS-98 | - | `prior` | kept: the Experts page shows it |
| AS-99 | - | `pos_total` | **deleted** 24 Dec 2026 (G295) |
| AS-100 | - | `circuit_hit_share` | **deleted** 24 Dec 2026 (G295) |
| AS-101 | - | `bar_on_or_after` | **deleted** 24 Dec 2026 (G295) |
| AS-102 | - | `engine/inputs/red_flags.json` | **deleted** 24 Dec 2026 (G295) |
| AS-103 | - | `buildPrompt` and `tickTableOf` | **deleted** 24 Dec 2026 (G295) |
| AS-104 | - | The `MMTools.xirr` export | kept: Batch I needs it (G268); since #253 it is the same function as `WealthCore.xirr` |

### 14.3 The fix plan (Jay's "go", 22 Dec 2026)

One branch and one pull request per batch, test first; Jay merges. Fixes merge only after Wed 23 Dec 2026 11:15 IST. (*) = files the GR-4 / RU-3 chat also works on: merged only after gate P3 is read (Wed 23 Dec about 13:00 IST), and `main` is fetched again before.

| Batch | Findings | Files | Risk to watch | Merge | Built (22 Dec 2026) |
|---|---|---|---|---|---|
| B1 | AS-16, 17, 18, 30 | `engine/redflags/rules.py` | more flags = fewer buys, so every old flag is compared before and after | before Thu 24 Dec morning | #236 |
| B2 | AS-34, 45 | `latest21.py`, `validate_latest_json.py`, `run_daily.py` | the privacy check must not get looser | before Thu 24 Dec morning | #240 |
| B3 | AS-50, 51, 56 | `app.js`, `wealth_core.js`, browser test | a real SELL must never be hidden | before Thu 24 Dec morning | #239 |
| B4 (*) | AS-25, 26 | `gemini_import.py`, `facts.py` | "target - 500" must stay 500 | before Thu 24 Dec morning; after gate P3 is read | #237 |
| B5 (*) | AS-2, 5, 7, 74, 76 | `gemini_reader.gs` | one paste by Jay, together with GR-4 on Wed evening | before GR-4; after gate P3 is read | #238 |
| B6 | AS-39, 40, 41, 43, 46 | `engine/algo/`, `pipeline.py` | later paper-book numbers | by Sun 27 Dec | #242 |
| B7 (*) | AS-8, 20, 29, 36, 79, 81 | `daily_run.yml`, `health_report.py`, `filings_fetch.py`, small files | - | by Sun 27 Dec, before gate P5; after gate P3 is read | #241 |
| B8 | AS-54, 55, 58, 59, 60, 61, 63, 64, 65, 66, 67, 68, 70, 71, 72, 85 | website | display, plus one small engine helper (AS-64) | always after B3; by Sun 27 Dec, not during P5 | #243 |

B1 to B4 can run side by side; B8 always comes after B3 (its branch holds B3's commits) and, because of one small engine helper (AS-64), also merges by Sun 27 Dec, not during P5; B6 and B7 use separate files. The numbers of the gaps are in `plan/Gaps_list.md` (G302-G345).

All 43 were reproduced on `main` `e1d9239` before the fix; none had gone away. Four were a little different from the report's words: AS-29 (no file is mixed; a list was judged by the date rule of the other folder), AS-40 (the stop *numbers* were there; the rule text of two Turtle settings was empty), AS-58 (the reminder came although there was nothing to back up), AS-59 (7.00% and 6.09% are both right for different exemptions; the real fault was that the planner left out exit load, STT and surcharge). Red flags: 3,995 checks on every archived text gave the same answer before and after B1. **All eight are merged (23 Dec 2026): B1 #236, B2 #240, B3 #239, B4 #237, B5 #238, B6 #242, B7 #241, B8 #243; the gap rows G302-G344 were closed on 24 Dec 2026.**

### 14.4 Seen while fixing - not in the report, not fixed, for the ONE list of remaining items

In the gaps list since 24 Dec 2026: number 1 = G351 ... number 11 = G361, in this order (`plan/Plan.md` step 4b). **All eleven are built since 24 Dec 2026:** job 1 = 7, 8 (#251, in force when script R7 is pasted), job 2 = 1, 2, 3, 5, 6, 9, 10, 11 (#252), 4 = #250.

| # | What | Where | Weight |
|---|---|---|---|
| 1 | **DONE 24 Dec 2026 (#252, G351).** ".5%" without a zero in front is read as 5.0 | `engine/news/facts.py` `parse_number` | medium |
| 2 | **DONE 24 Dec 2026 (#252, G352).** The tax-lots card and the harvest preview do not know the demerger flags: an old VEDL lot can show a false loss there | `website/assets/app.js` `taxLotsInputs` | medium |
| 3 | **DONE 24 Dec 2026 (#252, G353).** P&L % and "room to entry stop" of such a lot are still raw numbers in the holdings table | `website/assets/app.js` | low |
| 4 | **DONE 24 Dec 2026: removed, files and history (D174, G354, #250).** Some SEBI links contain a private person's PAN in small letters; they were kept as links on the public branch `redflag-archive` (not in `latest.json`, as first written here). SEBI publishes them itself; without that part the link does not open | `engine/redflags/archive.py` | medium |
| 5 | **DONE 24 Dec 2026 (#252, G355).** A holdings row that is skipped as invalid is missing in the held cost, so the BUY budget can be too high | `website/assets/app.js` | medium |
| 6 | **DONE 24 Dec 2026 (#252, G356).** A sale more than 12 months away uses this year's tax-free amount (Rs 1.25 lakh), although it falls into a later year | Planner | low |
| 7 | **Built 24 Dec 2026 (#251, script R7, G357).** Gemini reader: when the first half of a cut first question fails for good, the pages after the second half are not named as unread | `tools/apps_script/gemini_reader.gs` | low |
| 8 | **Built 24 Dec 2026 (#251, script R7, G358).** Gemini reader: a weekly paper named "21-27 Dec" that is uploaded the evening before is still missed | same | low |
| 9 | **DONE 24 Dec 2026 (#252, G359).** The page does not say that a paper position is frozen (demerger or unexplained jump) | algo section | low |
| 10 | **DONE 24 Dec 2026 (#252, G360).** The key of the placebo cache leaves out the benchmark files | `engine/algo/algo_backtest.py` | low |
| 11 | **DONE 24 Dec 2026 (#252, G361).** An e-mail address written with `%40` inside a link is not seen by the privacy check | `engine/validate_latest_json.py` | low |

## 15. AI Studio audit #2 of 25 Dec 2026, checked and fixed by Claude the same day (register D188)

Jay ran it in four Google AI Studio chats (files "Audit 2A" to "Audit 2D" in his Drive; the code of `main` `b5cc7bf`). Claude checked every finding on the real code, fixed the real ones in one pull request (#256) and wrote a test for each: `engine/tests/test_audit2_findings.py`, `test_gemini_backup_model.py` (audit2) and the browser scenario `audit2_scenario` in `website/tests/playwright_check.py`. The new tests fail on the old code and pass on the new.

### 15.1 Counts

| Result | Part A | Part B | Part C | Part D | Total |
|---|---|---|---|---|---|
| real, fixed | 15 | 12 | 13 | 23 | 63 (high 10, medium 27, low 26) |
| no fault | 1 | 1 | 1 | 3 | 6 |
| **Total** | **16** | **13** | **14** | **26** | **69** |

Critical: 0. A-F5 = B2 and A-F7 = C5, so 61 different faults. The old and the new red-flag rules give the same answer on all 11,963 stored texts of `redflag-archive`, `filings-facts`, `news-feeds` and `news-facts`: no flag of these days was wrong, the faults wait for such a text.

### 15.2 Every finding

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| A-F1 | high | The old grade in "revised from CARE BB+ to CARE A-" counts as a hard downgrade (`redflags/rules.py`) | fixed: the grade after "from" is left out |
| A-F2 | high | "Final Order in the matter of X" + "against Mr. John Doe" became CONFIRMED (`redflags/rules.py`) | fixed: an order against somebody else stays SUSPECTED (D20) |
| A-F3 | high | "(Issuer Not Cooperating)" was read as a "not": a real CARE D was not confirmed (`redflags/rules.py`) | fixed: the agencies' label is left out |
| A-F4 | high | Another firm written without "Limited" ("ABC Finance") was not seen as another firm (`redflags/rules.py`) | fixed: D188 (1) |
| A-F5 | high | A SELL cancelled in an earlier run let a sixth stock into a full sector (`decision/rules.py`) | fixed: a full sector is full; same as B2 |
| A-F6 | high | A newspaper flag had no test for an order against a person (`redflags/rules.py`) | fixed: the same test as for an official item |
| A-F7 | medium | A live SEBI link with a PAN in small letters could be published (`decision/redfeed.py`, `validate_latest_json.py`) | fixed: D188 (2); same as C5 |
| A-F8 | medium | "SEBI order restraining X from ..." was not seen (`redflags/rules.py`) | fixed: only a regulator's restraint counts |
| A-F9 | medium | A filings feed that is empty once forgot its ids: old filings came back as new (`news/filings_build.py`) | fixed |
| A-F10 | medium | The algo backtest leaves out BUY signals with an exit rule that was screened on the whole window (`algo/algo_backtest.py`) | fixed as a label: D188 (3) |
| A-F11 | medium | A backup model that refuses the answer schema was closed for the day (`gemini_reader.gs`) | fixed: asked without the schema (script R9) |
| A-F12 | medium | A day limit during the second price reading did not close that model (`gemini_reader.gs`) | fixed (script R9) |
| A-F13 | medium | The last-resort step can drop a page number or a rank field (`run_daily.py`) | no fault: without the rank field the gate stays closed; without the page number only the page is not shown |
| A-F14 | low | "X moves NCLT seeking liquidation of vendor ABC" was a red flag on X (`redflags/subject.py`) | fixed |
| A-F15 | low | The 100-minute gate also stopped the spare late filings run (`filings_fetch.yml`) | fixed: 60 minutes, D188 (4) |
| A-F16 | low | The health mail said "no failure banner" while the website showed one (`ops/health_report.py`) | fixed: the website's own rule |
| B1 | high | After the 20-session window an unadjusted demerger stayed in the algo averages (`algo/data.py`) | fixed: out for 253 sessions, as in the rank model |
| B2 | medium | The same as A-F5 in the backtest (`backtest.py`) | fixed |
| B3 | medium | Index-fund charges past their review date were still used (`backtest.py`, `sources/mf_tracking.py`) | fixed: missing with the reason; new row in the expiry mail (31 Jan 2027) |
| B4 | medium | The wait for the lower tax rate used a fixed 12 months, also past the date of the rule (`backtest.py`) | fixed: read from `costs_tax.json`; no wait when it is out of date |
| B5 | medium | A missing model value on the start session stopped the paper clock (`decision/paper_clock.py`) | fixed: NOT_COMPUTED with a reason |
| B6 | low | A waiting BUY takes the first open with a free place, not the best rank (`backtest.py`) | no fault: Jay's rule D152 (1) |
| B7 | low | The quantity in the tax row of a sale was not in that day's shares (`backtest.py`) | fixed; the money was right before too |
| B8 | low | The benchmark job used the merge code of an older branch (`benchmarks_probe.yml`) | fixed |
| B9 | low | A tracking difference from old index values was not marked old (`sources/mf_tracking.py`) | fixed: old after 21 days; files past their date are refused |
| B10 | low | The run id left out the T-bill history file (`backtest.py`) | fixed: its sha256 is an input |
| B11 | low | "Lowest width in 126 sessions" also counted empty bars (`algo/strategies.py`) | fixed |
| B12 | low | A run without a number crashed the verdict (`backtest.py`) | fixed: no number = not passed |
| B13 | low | The sector-map check wrote the UTC day (`research/sector_map_check.py`) | fixed: the IST day |
| C1 | high | A block-deal or bond row of the same date could replace the share price (`universe/store.py`) | fixed; 0 such bars in the store of 24 Dec |
| C2 | high | Without the raw bar the split factor counted twice in the entry price of a call (`decision/scorecard.py`) | fixed: the typical price is used |
| C3 | medium | "@ Rs 10/- + Premium Rs 190/-" was read as an issue price of Rs 10 (`universe/store.py`) | fixed: not read, so the row waits for a review; 0 cases in the store |
| C4 | medium | A payout as large as the price divided by 0 and stopped the job (`universe/store.py`) | fixed |
| C5 | medium | The secret scan skipped every link (`ops/secret_scan.py`) | fixed: SEBI, RBI and IBBI links are read, D188 (2) |
| C6 | medium | A wrong price from before a rename was asked under the new symbol only (`universe/backfill.py`) | fixed; 0 cases in the store |
| C7 | medium | A past member without adjusted prices was called OK (`universe/past_members.py`) | fixed: PARTIAL and asked again; 0 cases in the store |
| C8 | medium | A spare spot check did not make up for the one it replaced (`universe/backfill.py`) | fixed |
| C9 | medium | The repair from NSE's daily files wrote "no dividends" for a lookup that never worked (`universe/pc_backfill.py`) | fixed; 0 cases in the store |
| C10 | low | A failed second walk wiped the manifest row of a past member (`universe/past_members.py`) | fixed |
| C11 | low | A missing SELL factor was written as 0 (`decision/live_quotes.py`) | fixed: empty |
| C12 | low | The price of a SELL outside the watch list was asked and thrown away (`decision/live_quotes.py`) | fixed: published and counted |
| C13 | low | The help text of the setup grade can be read in two ways (`decision/setup_grade.py`) | no fault: the code does what its definition says |
| C14 | low | A changed ISIN was shown without its old and new value (`ops/weekly_chain.py`) | fixed |
| D1 | high | "HDFC Bank faces RBI penalty" and "ICICI Bank faces RBI penalty" became one story without a flag (`news_dedupe.py`) | fixed: two companies are two stories |
| D2 | medium | A merged story could show the old title with the new flag (`news/feeds.py`) | fixed: the title that carries the flag is shown |
| D3 | medium | A web article joined a company with another firm's penalty (`news/web_articles.py`; not scheduled) | fixed: only in one sentence |
| D4 | medium | On an old list the Algo Lab still showed actionable BUYs with a quantity (`app.js`) | fixed: the rule of Today's list |
| D5 | medium | "No red flags today" in green although the check had failed (`app.js`) | fixed: "not complete today" |
| D6 | medium | 8 of 9 failed headline feeds showed no note (`app.js`) | fixed |
| D7 | medium | A target or stop of 0 passed the number check (`news/number_checks.py`) | fixed: refused |
| D8 | medium | A SELL call with the target above the entry passed (`news/number_checks.py`) | fixed: refused |
| D9 | medium | Only the lower end of a price range was checked (`news/number_checks.py`) | fixed: both ends |
| D10 | medium | "Coal India / Eastern Coalfields" with ticker TCS still gave COALINDIA (`news/resolver.py`) | fixed: not resolved |
| D11 | medium | A failed day would have been skipped for ever by the web-article job (`web_articles.yml`; not scheduled) | fixed |
| D12 | low | Missing algo counts showed as 0 (`app.js`) | fixed: n/a |
| D13 | low | Two checks of one headline had different skip lists (`news/feeds.py`) | fixed |
| D14 | low | "ET 12 Market 2026" was read as 12 March (`news/papers.py`, `gemini_reader.gs`) | fixed: real month names only (script R9) |
| D15 | low | "Subsidiary of Infosys (Infosys)" gave INFY (`news/resolver.py`) | fixed: not resolved |
| D16 | low | A quarter's oil price could clash with the day's price (`news/number_checks.py`) | fixed |
| D17 | low | "Reliance Enterprises" matched a RELIANCE holding (`app.js`, `redflags/subject.py`) | fixed; "Reliance" alone still is RELIANCE (AS-65) |
| D18 | low | The difference to the index could be worked out without Jay's own rate (`app.js`) | no fault: the index rate is only there after his own rate is ok |
| D19 | low | "fund younger than undefined years" (`app.js`) | no fault: the engine never writes that status |
| D20 | low | A score without its number of calls was shown (`app.js`) | fixed: no result shown |
| D21 | low | A damaged headline file crashed the check (`news/feeds.py`) | fixed: refused with a reason |
| D22 | low | The same story of two runs under two links stays twice (`news/feeds.py`) | no fault: the rule OPS-11, one item per link |
| D23 | low | "2026-12-22 10:00:00 IST" was not read as a date (`news/feeds.py`) | fixed |
| D24 | low | An unrelated facts file counted as "no red flags" (`redflags/run.py`) | fixed: refused |
| D25 | low | "profit < Rs 100 cr & debt > Rs 50 cr" lost its middle (`news/feeds.py`) | fixed |
| D26 | low | A pull request could overwrite the probe log branch (`redflag_probe.yml`) | fixed |

## 16. AI Studio audit #3 of 27 Dec 2026, checked and fixed by Claude the same day (register D211)

Jay ran it in Google AI Studio (files 3A to 3D in his Drive). It read `main` together with the finished changes #260, #263, #264, #265 (D208). Claude checked every finding on that code and fixed the real ones; they are on `main` since 28 Dec 2026 (#269). Left: the paste of script R10, with Batch 1. Tests: `engine/tests/test_audit3_findings.py`, `test_gemini_reader_r7.py` (audit3) and two browser cases in `daily_buy_scenario` of `website/tests/playwright_check.py`. Of the 95 tests in the new file 70 fail on the old code; the other 25 fix what must stay as it is.

### 16.1 Counts

| Result | Part A | Part B | Part C | Part D | Total |
|---|---|---|---|---|---|
| real, fixed | 14 | 14 | 12 | 12 | 52 (critical 1, high 7, medium 19, low 25) |
| no fault | 0 | 1 | 1 | 0 | 2 |
| **Total** | **14** | **15** | **13** | **12** | **54** |

C1, C2 and C6 are one fault in several workflows. Old and new code compared on real data of 27 Dec: the red-flag rules give the same answer on all 12,395 stored texts, the news checks on all 1,390 stored items; the member-based sector trends of five dates move slightly in their numbers, no sector changes its state.

**Numbers that move with it:** three algo strategies held one trade with an unexplained jump (B3); their backtest numbers change a little at the next algo run. No live number changes for the surcharge (0 today).

### 16.2 Every finding

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| A1 | high | "X moves NCLT seeking its own liquidation" was taken for a case about somebody else, so the flag on X was lost (`redflags/subject.py`) | fixed: the test for "its own" now also works after a company name |
| A2 | high | "Debarring Mr. X", "restraining Mr. X" and "directions against Mr. X" were not seen as orders on a person: the company got the CONFIRMED flag (`redflags/rules.py`) | fixed: D211 (1) |
| A3 | high | "Director at X", "disclosure by X" next to an order on a person confirmed a flag on X (`redflags/rules.py`) | fixed: who sent the filing is not whom the order is on |
| A4 | high | After a missed day, a BUY of Monday could be paid with the money of Tuesday's sale (`decision/rules.py`) | fixed: only fills and income up to that day count |
| A5 | high | With more than 6 news lines a NEGATIVE one could be cut off, and the warning point with it (`decision/todays_list.py`) | fixed: the bad news that counts stays inside the 6 |
| A6 | medium | One unadjusted demerger or unexplained jump could make a whole sector "falling" (`decision/sector_trend.py`) | fixed: that stock counts not across its jump. Stocks without a verified adjustment were left out before too |
| A7 | medium | A day with too few members repeated the value of the day before (`decision/sector_trend.py`) | fixed: such a day has no value |
| A8 | medium | A morning run that did no weekly check was noted as one, so a missed check stayed hidden (`decision/pipeline.py`) | fixed |
| A9 | medium | The search for a PAN in small letters ran on every link, not only on the regulators' links; a good NSE or news link could be dropped (`decision/redfeed.py`) | fixed: as D188 (2) says |
| A10 | medium | A waiting BUY whose stock had no row that day was not counted in its sector (`decision/rules.py`) | fixed: the order carries its sector |
| A11 | low | A coded PAN inside a normal text passed the check of the published file (`validate_latest_json.py`) | fixed: refused |
| A12 | low | The archive kept a coded PAN of a regulator's link (`redflags/archive.py`) | fixed: taken out |
| A13 | low | One tax sum of the paper clock left out the surcharge setting (`decision/paper_clock.py`) | fixed; the setting is 0 today, so no number changes |
| A14 | low | "Revised from BB+ / A4+ to A-": the second old grade counted as a hard downgrade (`redflags/rules.py`) | fixed |
| B1 | high | A block-deal or trade-to-trade row of the same day could replace the share price (`sources/nse_mcp.py` `stock_history`) | fixed. Only tests call this function; the price store has its own rule (audit #2 C1) |
| B2 | medium | Index files past their review date were refused in one place and used in another (`sources/mf_tracking.py`) | fixed: refused everywhere |
| B3 | medium | A stock with an unexplained jump was sold at the close before the jump and without costs (`algo/algo_backtest.py`) | fixed: D211 (2) |
| B4 | medium | A jump that was reviewed and cleared still cut the price history in the replay (`research/grade_replay.py`) | fixed; 10 such rows exist |
| B5 | medium | A year with only carried losses read today's tax rates (`costs_tax.py`) | fixed: no sale, no rate |
| B6 | low | The memory of the random-list test did not follow every input file (`algo/algo_backtest.py`) | fixed: the contents of all inputs are in the key |
| B7 | low | A waiting trim blocked the full exit of a stock in a demerger window (`backtest.py`) | fixed |
| B8 | low | Two kinds of membership shared one sector replay (`backtest.py`) | fixed |
| B9 | low | Half-size BUYs were counted when ordered, not when bought (`backtest.py`) | fixed |
| B10 | low | A waiting BUY goes on waiting over a day without a price (`backtest.py`) | no fault: D152 (1), it takes the first open with a free place; the live paper portfolio does the same |
| B11 | low | The interest and dividend tax gave no warning for an old cess and left out the surcharge setting (`backtest.py`) | fixed; the setting is 0 today |
| B12 | low | The fund review looked only at the day of the sum, not at the age of the index values (`sources/mf_tracking.py`) | fixed: old after 21 days |
| B13 | low | Exit rules carried the name of the wrong test number (`algo/algo_backtest.py`) | fixed: each names its own |
| B14 | low | An index file with only its header passed the check (`benchmarks.py`) | fixed: a problem |
| B15 | low | A newer algo file was silently ignored in the evidence report (`research/backtest_evidence.py`) | fixed |
| C1 | critical | A network error was read as "the branch does not exist": the price job would have started an empty store and pushed it over the real one (`market_data.yml`) | fixed: `.github/scripts/branch_state.sh`; five tries, then the job stops. It has not happened; the copy `market-data-prev` exists |
| C2 | high | The same in the daily run: old prices or no news, and the run still green (`daily_run.yml`) | fixed the same way |
| C3 | medium | With an older target branch the benchmark job used that branch's code (`benchmarks_probe.yml`) | fixed: the run keeps its own code |
| C4 | medium | A failed fetch of the fund index lists was silent (`benchmarks_weekly.yml`, `ops/weekly_chain.py`) | fixed: D211 (3) |
| C5 | medium | The secret scan missed capital letters, a dot at the end or escaped slashes in a regulator's host name (`ops/secret_scan.py`) | fixed |
| C6 | medium | The same as C1 for the history of the red-flag probe (`redflag_probe.yml`) | fixed the same way; also in `web_articles.yml` and `benchmarks_probe.yml` |
| C7 | medium | A past member with unchecked corporate actions could turn from PARTIAL to OK (`universe/past_members.py`) | fixed in both functions |
| C8 | low | A changed ISIN was shown only when nothing else changed (`ops/weekly_chain.py`) | fixed |
| C9 | low | A failed constituents step left the benchmark job green (`benchmarks_probe.yml`) | fixed: red |
| C10 | low | `web-facts` was missing in the list of branches this job must not write (`benchmarks_probe.yml`) | fixed; `index-lists-refresh` too |
| C11 | low | A lost price row from before a rename was asked under the new name only (`universe/backfill.py`) | fixed |
| C12 | low | The Muhurat session of Fri 29 Oct 2027 would count as a missing day (`universe/past_members.py`) | fixed |
| C13 | low | The review-week check gives the whole holiday file to a function that wants the dates (`quality_lists.py`) | no fault: that function takes both forms; Mon 30 Mar 2026 comes out right (test added) |
| D1 | medium | A new, harder red flag on the same page of the same company was dropped by the second look (`gemini_reader.gs`) | fixed: D211 (4); script R10 |
| D2 | medium | A headline file with a number or "false" where a list belongs crashed the check or passed it (`news/feeds.py`) | fixed: refused with a reason |
| D3 | medium | A cancelled or moved board meeting kept its old date (`news/filings_build.py`) | fixed: cancelled = no date; moved = only the new date |
| D4 | medium | Only one end of a stop-loss range was compared with the entry (`news/number_checks.py`) | fixed: both ends |
| D5 | medium | The site said a holding passed the sell rule although its highest price was known only in part (`app.js`) | fixed: "Keep", with "your own sell rule could not be checked"; never "Buy" |
| D6 | low | "Q2FY27" was not seen as a quarter, so its number could clash with the day's price (`news/number_checks.py`) | fixed |
| D7 | low | "(... fell 2.9 per cent)." with a bracket or comma before the full stop stayed bad news (`news/stock_layer.py`) | fixed |
| D8 | low | A filings feed without dates could forget its ids and bring old filings back as new (`news/filings_build.py`) | fixed |
| D9 | low | A model that refuses the answer form was asked without it only in the first reading (`gemini_reader.gs`) | fixed in the price look and the flag look too; script R10 |
| D10 | low | A ticket cut to 0 shares for want of room was not named (`app.js`) | fixed: named with its reason |
| D11 | low | The dot of "Rs." was taken for a decimal point (`news/number_checks.py`) | fixed |
| D12 | low | A story without a known company could show the title without its flag (`news/feeds.py`) | fixed |

## 17. Audit 0 (= AI Studio audit #4) of 29 Dec 2026, checked and fixed by Claude the same night (register D233)

Jay ran it in Google AI Studio (files 4A to 4D). It read `main` of 29 Dec 2026, 01:05 IST (`d48aea7`), with the daily Buy list, the simpler pages and "My money" with Groww's files. Claude checked every finding on the code, wrote the failing test first and fixed the real ones (#281). Tests: `engine/tests/test_audit4_part_a.py` to `test_audit4_part_d.py`, `website/tests/test_groww.mjs`, `test_wealth_core.mjs` and the case "Groww files one after the other" of `playwright_check.py`. Nothing has to be pasted for it.

### 17.1 Counts

| Result | Part A | Part B | Part C | Part D | Total |
|---|---|---|---|---|---|
| real, fixed | 15 | 11 | 11 | 17 | 54 (high 9, medium 18, low 27) |
| no fault | 1 | 2 | 0 | 0 | 3 |
| **Total** | **16** | **13** | **11** | **17** | **57** |

There is no B6 in the report. The severity is Claude's; the auditor's was the same or one step away.

**Old and new code compared on real data:** red flags on 17,348 stored texts: 3 texts change (three mine accidents are now read as accidents), no flag changes its level. Board meetings of 18 to 29 Dec, stored stock calls, headline files, sector trends, the paper portfolio's fills and the choice of the quality lists: the same. The model backtest moves a little: post-tax 11.40% to 11.38% a year, largest fall 25.37% to 25.44%; the Performance page gets its new numbers once, in Batch 8.

### 17.2 Every finding

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| A1 | high | Every text that spoke of insider trading or front running was dropped whole, also an order on the company itself (`redflags/rules.py`; the same in `news/filings_build.py`, `news/feeds.py`) | fixed: judged for each event, as for a newspaper. An order on others who only traded the share still gives no flag |
| A2 | high | The dot in "Ltd.", "M/s.", "Mr." hid the words behind it: "restraining Acme Ltd. from ..." gave no flag (`redflags/rules.py`) | fixed: such a dot ends no sentence; a real one still does |
| A3 | high | Orders on a named person, a former officer, the auditor or a subsidiary, and a fraud against the company, gave the company a CONFIRMED flag, so a sale (`redflags/rules.py`) | fixed: D233 (1); one helper cuts the list of targets into its parties, in place of a growing list of exceptions |
| A4 | high | A joint order ("Mr. X and Acme Limited") was only SUSPECTED (`redflags/rules.py`) | fixed: CONFIRMED |
| A5 | medium | "From CARE A- / CARE D to CARE BBB+": the old D counted as today's grade (`redflags/rules.py`) | fixed: the whole list after "from" is old |
| A6 | medium | A BUY filled on Tuesday already took a place on Monday, so another BUY came a day late (`decision/rules.py`) | fixed: Monday's place is free; the place and the money of Tuesday stay kept |
| A7 | medium | A board meeting cancelled or moved on a later day kept its old date and blocked the stock (`decision/redfeed.py`) | fixed with D6: D233 (6) |
| A8 | medium | One halted stock with a later dividend took the highest prices of all stocks off the file (`validate_latest_json.py`) | fixed: for a halted stock the last point may be lower than the close, never higher |
| A9 | low | A title cut with the one sign "…" was not treated like "..." (`redflags/rules.py`) | fixed; our own builder writes only "..." |
| A10 | low | A second morning run that did make the weekly check was not noted (`decision/pipeline.py`) | fixed |
| A11 | low | In a sector of three, one price break lost the day's return of the other two (`decision/sector_trend.py`) | fixed: the next step starts from the day before the break |
| A12 | low | An impossible date in a filings file stopped the whole daily run (`redflags/filings.py`) | fixed: that file is marked bad |
| A13 | low | A PAN in a regulator's link passed the check when the host name was written in codes (`validate_latest_json.py`, `decision/redfeed.py`) | fixed |
| A14 | low | The usual daily move (ATR) was worked out across a missing close (`decision/case_against.py`) | fixed: skipped. The other half is no fault: the cut-off counts every stock with a price, as D111 (4) says |
| A15 | low | The scorecard used index files past their review date (`decision/scorecard.py`) | fixed: refused, with the reason |
| A16 | low | An optional number outside its limits is left out and the list still goes out (`run_daily.py`) | no fault: wanted (audits 02-8 and 11-3); all 27 such limits are counts, page numbers or check numbers. A test now names them |
| B1 | medium | The evidence report crashed on a stored backtest report (`research/backtest_evidence.py`) | fixed: the report keeps what is needed; an older one gives a clear message |
| B2 | high | After a split two highest prices could become equal, and then the file of all 2,987 share prices was refused every night (`sources/own_prices.py`) | fixed: not rounded, equal ones joined; one bad row becomes "check by hand". Replayed over 500 sessions: the old code stopped for good at session 316 |
| B3 | medium | The model backtest took a dividend for a loss in its stop-loss; the live rule does not (`backtest.py`) | fixed: D233 (3) |
| B4 | medium | A share dropped after 45 days came back the same night without its highest price (`sources/own_prices.py`) | fixed |
| B5 | high | When NSE did not answer the split question, a split could count as a fall (`sources/own_prices.py`) | fixed: D233 (4) |
| B7 | medium | One fresh index hid old fund prices (`sources/mf_tracking.py`) | fixed: the oldest series decides, and the fund is named |
| B8 | low | The field name of the previous close could be wrong (`sources/own_prices.py`) | no fault: the recorded and a live answer both say `prev_close`; a test pins it |
| B9 | medium | A damaged price file was replaced by a new one without a word (`sources/own_prices.py`) | fixed: red, the file stays, the message says how to repair it |
| B10 | low | A gold-mining share fund counted as gold (`sources/own_prices.py`) | fixed; gold and silver funds of funds in AMFI's newer category now count as commodity |
| B11 | medium | Bonuses of 1:19 and smaller were never looked up (`sources/own_prices.py`) | fixed: down to about 1:33, measured against the whole market's opening |
| B12 | low | The memory of the random-list test missed some inputs (`algo/algo_backtest.py`) | fixed: the ones that change the result |
| B13 | low | A waiting half sale blocked the full exit before a demerger (`algo/algo_backtest.py`) | fixed |
| B14 | low | A tax helper takes the computer's own date when none is given (`costs_tax.py`) | no fault: nobody calls it without a date, and `test_clock_guard` forbids it |
| C1 | high | `own-prices` started by hand on another branch would have pushed that branch to `main` (`own_prices.yml`) | fixed: runs only on `main`. `daily_run.yml` had the same hole: closed too |
| C2 | low | A weekly run that only skipped counted as one that had worked (`ops/schedule_guard.py`) | fixed; in doubt one weekly run too many, which changes nothing |
| C3 | medium | New index lists fetched on the evening of the same day as the reviewed ones were never seen (`quality_lists.py`) | fixed before the lists of Thu 31 Dec; tested for 31 Dec to 15 Jan |
| C4 | low | A fault of the liquidity file, which nothing reads, turned the price job red and held the evening run back (`market_data.yml`) | fixed: a warning. **Not done as proposed:** with the tag VERIFY-FAILED the list would have gone back to the prices of the day before |
| C5 | medium | Nobody saw when both timers of `own-prices` did not come; a late one could store a price of an open market | fixed: a note in the daily health check; prices of today count only from 18:00 IST |
| C6 | low | The code of a pull request ran with the right to write (`own_prices.yml`) | fixed: one job reads, another writes. `market_data.yml` and `redflag_probe.yml` stay as they are (17.3) |
| C7 | low | A pull request from a fork's own `main` counted as a failed price job (`health_check.yml`) | fixed |
| C8 | low | The secret scan missed a regulator's link written with "@", "%2e" or behind ";" (`ops/secret_scan.py`) | fixed |
| C9 | low | Commits could be counted twice and the note "not all checked" be missing (`direct_push_check.py`) | fixed: each commit once |
| C10 | low | "Rs 10 (incl. face value) + Premium Rs 190" was read as Rs 10 (`universe/store.py`) | fixed; all 5,271 real texts give the same answer as before |
| C11 | low | The third row of a repeated symbol was accepted (`universe/classify.py`) | fixed: every row of it is refused |
| D1 | high | A new Groww stocks file with only open questions put its date on the old stocks: a false Sell after a split (`app.js`) | fixed: the date changes only with the stocks |
| D2 | high | Loading the funds file wiped the list of shares not read, so "Money left" was too high (`app.js`) | fixed: open shares and open funds are kept apart |
| D3 | low | An older browser hung without a message at an xlsx file (`groww.js`, `app.js`) | fixed: it says why |
| D4 | medium | A "Total" row or a bad fund row hid "Money left" (`groww.js`, `app.js`) | fixed |
| D5 | medium | A fund was matched without its plan or its price (`groww.js`) | fixed: named as not loaded, with the reason |
| D6 | medium | Cancelled and moved board meetings were misread in three ways (`news/filings_build.py`) | fixed; in doubt the date stays |
| D7 | medium | A share with an unknown ISIN was taken by its name alone (`groww.js`) | fixed: D233 (5) |
| D8 | medium | A column "Realised P&L" dropped every holding (`groww.js`) | fixed: the row decides: sold, still held, or named as not clear |
| D9 | low | A buying date after today vanished without a word (`groww.js`) | fixed: named |
| D10 | low | A price file that did not load was never asked for again (`app.js`) | fixed |
| D11 | low | The date in a title was lost when words stood behind it (`groww.js`) | fixed |
| D12 | low | A fund with an old price loaded without a word (`groww.js`) | fixed: it loads, and a line gives the date of its last price |
| D13 | low | A number in place of a title crashed the headline check (`news/feeds.py`) | fixed: refused with a reason |
| D14 | low | Only the lower end of a price range was checked; ".50" was read as 50 (`news/number_checks.py`) | fixed |
| D15 | medium | A network fault was read as "the branch does not exist" when the newspaper facts are published (`news/gemini_import.py`) | fixed, also for the filings: `news/branch_fetch.py`, five tries |
| D16 | low | One way of naming the sheet inside an xlsx file failed (`groww.js`) | fixed |
| D17 | low | His own answer "Yes, it is X" was taken for a new file and asked about the money again (`app.js`) | fixed |

### 17.3 Seen while fixing, not in the report

| What | Result |
|---|---|
| While shares of his file were not loaded yet, the weight of the others was too high and "Sell some" could come (`wealth_core.js`) | fixed: "Wait", check by hand, until every row is loaded (D233 (5)) |
| "Interim ex-parte order" was not read as an order (`redflags/rules.py`) | fixed |
| One odd name in NSE's symbol list stopped all share prices (`sources/own_prices.py`) | fixed: left out and named |
| A fund whose kind neither Groww nor AMFI gives counts as an equity fund, also for tax (`groww.js`) | open: G404 |
| `market_data.yml` and `redflag_probe.yml` run a pull request's code with the right to write | left: neither writes to `main`, and only someone who can already write to the repo could use it |
| The real Groww files were never seen by any test (they hold private data and stay with Jay) | his first load is the real check (4.2 item 9) |

## 18. Audit 1 (from 30 Dec 2026), checked and fixed by Claude part by part (register D241, D242)

Twelve files, each read in six rounds. AI Studio did not work on 30 Dec 2026, so the rounds are answered in Claude chats of their own that only read (D242). Claude runs every example of a report on the code before it is believed. This section grows with each report.

### 18.1 Part 01: red flags and filings, rounds 1 to 3 (read: branch `all-companies` `9df02f6a`; the files are the same on `main`)

| Result | Round 1 (`rules.py`, `subject.py`) | Round 2 (the other red-flag files, `redfeed.py`) | Round 3 (`filings_build.py`, `filings_fetch.py`) | Total |
|---|---|---|---|---|
| real, fixed | 29 | 25 | 12 | 66 |
| no change, with the reason | 5 | 6 | 4 | 15 |
| goes to Batch 9 | 1 | 1 | 0 | 2 |

Tests: `engine/tests/test_audit_1_red_flags.py`: every example of the report, and beside it the true event that must go on counting.

**Old and new code compared on real data (30 Dec 2026):** 13,113 stored texts (headlines, papers, SEBI, RBI, IBBI, NSE filings of 9 to 30 Dec): the level of no listed company changes; 15 texts about raids and searches of the Enforcement Directorate are now read as such. All 597 stored red-flag inputs give the same answer. The comparison also found two faults in the first version of these fixes, both corrected. **The night fetch (round 3, number 6) had really happened:** on 17, 18, 21 and 22 Dec 2026 the late fetch ran after midnight and the file still said that nothing was missing.

**Round 1**

| No | Severity | What was wrong | Result |
|---|---|---|---|
| 1 | high | A small RBI penalty that names "fraud risk management", "without any fraud" or a cyber fraud on customers became CONFIRMED, so a sale | fixed: only a fraud the text reports about the company is a strong cue |
| 2 | high | "Acme's MD and CEO, John Doe", "Rajesh Kumar, Acme's CFO": without "Mr." the order counted as one on the company | fixed: SUSPECTED, as D211 (1) says |
| 3 | high | "Acme reports that Mr. X is debarred": who tells it was taken for the one it is about | fixed |
| 4 | high | "Order against Mr. X, director on Acme's board", "based on Acme's disclosure" | fixed |
| 5 | high | "Fraud of Rs 50 crore against Acme": the victim was read as the culprit | fixed |
| 6 | high | An old grade D behind "(Issuer Not Cooperating)" or ";" counted as today's | fixed |
| 7 | high | A filing about "ABC Developers", "ABC Ventures" or a vendor confirmed on the company | fixed: more firm words; in doubt SUSPECTED |
| 8 | high | Two listed companies in one title were judged with one list of names: the complainant got the sale | fixed: each by its own names |
| 9 | medium | A paper's text that names only Mr. X was CONFIRMED | fixed. Not reachable today: what Gemini reads never confirms (D96) |
| 10 | medium | "Mint" and an extra file named "Mint" were two papers | fixed: one. Not reachable today either |
| 11 | high | "Torrent" or "Gujarat" alone stood for the company, so Torrent Power's order fell on Torrent Pharmaceuticals | fixed: 68 first words that two listed companies share never count alone |
| 12 | medium | A bank that names somebody's loan a fraud got the fraud itself | fixed |
| 13 | medium | "is not debarred" was CONFIRMED | fixed: small step |
| 14 | medium | No event: "non-fraudulent", "un-qualified opinion", "Non–promoter", "it surveys customers", a cost auditor who leaves | fixed |
| 15 | medium | "Fraud by Acme against investors" was only SUSPECTED | fixed |
| 16 | medium | "Order against the promoters", not named: only SUSPECTED | fixed (AS-30) |
| 17 | medium | The marks IVR, BWR, IND-RA, CARE Edge and Moody's Ba1 were not known | fixed |
| 18 | medium | "ED raids", and a registration that is revoked, gave no flag | fixed; "ED" in capitals only |
| 19 | medium | A penalty for a breach of repo norms was dropped as a market operation | fixed |
| 20 | low | The sentence end after "Ltd." and after "Mr. X. A." was not seen | fixed. An event of a subsidiary never forces a sale of the company |
| 21 | medium | "(no default on bank loans)" wiped out a real default beside it | fixed: SUSPECTED |
| 22 | medium | "has not paid", "no funds", "no stay granted" stopped a true CONFIRMED | fixed |
| 23 | medium | A penalty in the same text made the auditor's exit small | fixed: judged for each event |
| 24 | medium | "banking licence revoked" was read as good news | fixed |
| 25 | medium | The word "acquired" wiped out an insolvency of the company itself | fixed |
| 26 | low | "RBI uncovers the bank's loan fraud" was dropped | fixed: SUSPECTED |
| 27 | low | A list in place of a text, "2026-W53-2" as a date, a line break in a code | fixed: refused, no crash |
| 28 | medium | One item with an unreadable time stopped all red flags of the day | fixed: that item is set aside with its reason |
| 29 | low | The reason named an unverified item | fixed |
| - | - | Short-term grade A4 is not taken for "below investment grade" | no change: D20 speaks of long-term grades; it blocks a Buy |
| - | - | "Disclosure of default ..." is only SUSPECTED | no change: it is NSE's fixed subject line, used for "nil" too |
| - | - | "SFIO probe into fraud at Acme" is only SUSPECTED | no change: a probe is no finding |
| - | - | A blank date sorts first; the 30 days begin at the hour of the run | no fault (two rows) |
| - | - | The names come from the Nifty 500 file | Batch 9 |

**Round 2**

| No | Severity | What was wrong | Result |
|---|---|---|---|
| 1 | medium | `//content/rss/` passed as a filing's own link | fixed, also in `filings_fetch.py` (round 3) |
| 2 | low | A line break behind a symbol, a time or a source name passed | fixed |
| 3 | medium | "Torrent", "Adani" and "HDFC Bank Financial Services" passed as the listed company | fixed |
| 4 | medium | A runner file that names no feed, or an unknown state, was OK | fixed: refused |
| 5 | low | Of two equal items the plain one hid the denied one | fixed: the more careful one stays |
| 6 | medium | "02:30 PM" was read as 02:30 in the night | fixed in both readers |
| 7 | low | A user name in a link stayed | fixed |
| 8, 9 | medium | A title with a tag inside was cut; an enclosure was taken for the page | fixed |
| 10 | low | IBBI's relative links dropped the row | fixed |
| 11 | medium | An empty list of SEBI, RBI or IBBI counted as read | fixed: failed, and the page says so. In 31 runs the lists never had fewer than 30, 10 and 20 items |
| 12, 13 | medium | "M/s.", "Co.", "Restraining" and "Upon" hid the company | fixed |
| 14 | low | An old symbol was not known after a rename | fixed: `symbol_renames.json` |
| 15, 16 | low | A list in `items` crashed the run; "GEMINI" in capitals lost its mark | fixed |
| 17, 18, 20 | low | An e-mail address or a PAN coded four times could reach the public archive; an old file kept its PAN link | fixed |
| 19 | medium | 29 unreadable archive days of 30 still said OK | fixed: a fault, with the number of days |
| 21 | low | The NSE link of M&M was broken | fixed |
| 22, 23 | low | A time without a zone on the command line; a left-over temporary file | fixed |
| 24 | medium | A day whose Board Meetings feed was lost counted as read | fixed: the row says that results cannot be ruled out. It never let a Buy through or stopped one: a skipped check does neither |
| 25 | low | The page named the old 09:30 reader when no file was there | fixed |
| - | - | Escaped tags are taken out of titles; a table inside IBBI's table; "its subsidiary" stays unresolved; the newest item leads a flag; names of extra files are passed on; one of three sources is enough (S7) | no change: wanted, or closed by round 1 number 10 and round 2 number 11 (six rows) |
| - | - | "Nifty 500" in two places | Batch 9 |

**Round 3**

| No | Severity | What was wrong | Result |
|---|---|---|---|
| 1 | medium | A notice that also carries the date of the company's letter did not take the cancelled date away | fixed |
| 2 | medium | "on 12-Jan instead of 05-Jan" left the old date | fixed |
| 3 | medium | A cancelled meeting counted 30 days as a meeting without a date | fixed: an earlier date that the notice does not name stays |
| 4 | medium | "quarter ending on Tuesday, 31-Dec-2026" was read as the day of the meeting | fixed |
| 5 | medium | "Date of Board Meeting is ...", "on the 15th ...", long sentences | fixed |
| 6 | high | A late fetch after midnight covered an evening that NSE had already dropped | fixed: the file says "late fetch" is missing |
| 7 | medium | No answer of GitHub was taken for an empty branch: old undated pledges would come back as new | fixed: nothing is published, the run is red |
| 8 to 12 | low | "PM", the double slash, `<item id=...>`, a namespace on `<rss>`, an impossible date in `events_off` | fixed |
| - | - | The retired `filings_mode.py` asks only once more; no own PAN search in NSE's titles (D188 (2)); names without the symbol while building; a cancelled event stays in the file | no change: retired, decided, or put right in the next step (four rows) |

### 18.2 Part 01, rounds 4 to 6 (the same files; report and proof: Project docs `claude/audit1_part01_findings.md`, `audit1_part01_proof.py`)

17 findings, all real: 16 fixed here, P1-12 is open. Tests: `engine/tests/test_audit_1_part_01.py`; most run the whole way from NSE's feed to the level.

**Compared again on the 13,113 stored texts:** three companies change, each rightly. MAHABANK (**CONFIRMED on the site since 22 Dec 2026**) and a text on BANKBARODA are SUSPECTED now, because hackers robbed the bank; POLYMED loses a flag about a small subsidiary that was closed.

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| P1-1 | critical | "SEBI has debarred Mr. X" in a filing was read as "the company is debarred"; new since Audit 0 | fixed: the party on the left counts only in the passive form |
| P1-2 | critical | A fraud done to the company confirmed a sale (live: MAHABANK) | fixed: "by somebody against the company", hackers, cyber fraud, money siphoned from accounts = SUSPECTED at most |
| P1-3 | high | The name of SEBI's quarterly statement on defaults was read as a default | fixed before the statements of January |
| P1-4 | high | "Resignation of M/s. A B C & CO LLP as Statutory Auditors" gave no flag | fixed, CONFIRMED |
| P1-5 | high | 11 companies of the 500 were not found by their own name (JK Cement lost its board meeting on 29 Dec) | fixed: initials, "Co." and "Corp.", official names in `news/aliases.csv`, and the symbol in NSE's own file name when the name agrees |
| P1-6 | high | The end of a restriction, or a licence given back by choice, counted as the punishment | fixed |
| P1-7 | high | A stay, a withdrawal or a payment in the next sentence was not seen | fixed: SUSPECTED at most |
| P1-8 | high | RBI taking a bank over (supersession, administrator, moratorium) did not confirm | fixed |
| P1-9 | high | "revised to CARE D" gave nothing; an ESG rating counted as a credit rating | fixed |
| P1-10 | medium | Saturday's fetch hid a missing Friday evening | fixed: the evening of the last session, and one fetch for every day after it |
| P1-11 | high | A listed name without "Ltd" was not found with it | fixed |
| P1-12 | medium | RBI's list holds 10 items and is read twice a day; on 28 and 29 Dec five releases were never read | **open**: goes with the job files (P3-2) |
| P1-13 | medium | "Nil", "Not Applicable", "no instances of default" blocked a Buy for 30 days | fixed: no flag; an amount in the statement keeps it |
| P1-14 | medium | NSE's words went to the public branch without the privacy check | fixed |
| P1-15 | medium | The cap of 2,000 filings was passed on 28 Dec (2,236) | fixed: 6,000 (D185 (4)) |
| P1-16 | low | The closing of a subsidiary blocked the parent | fixed |
| P1-17 | low | Four ways to move a meeting were not read | fixed |

### 18.3 Part 03: daily run, latest.json, validator, paper portfolio (report and proof: Project docs `claude/audit1_part03_findings.md`, `audit1_part03_proof.py`)

11 findings, all real. 10 are fixed on `main`; P3-3 came with Batch 6 (1 Jan 2027, D259), on `main` since 1 Jan 2027 (#319), switch off; live when all companies are (Last Batch 6). Tests: `engine/tests/test_audit_1_part_03.py`; the publish step runs there on a real throw-away repository.

**Old and new code compared on real data (30 Dec 2026):** 13,382 stored texts and the red flags of all 17 stored days. Only two flags change, each rightly: CYIENT (guidance cut) and INDUSINDBK (fraud) are gone. Of 8,759 stored headlines the company changes in 7, all about Cyient DLM.

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| P3-1 | high | "Cyient DLM" counted as Cyient (live from 24 to 30 Dec 2026) | fixed: a word in capitals behind a name belongs to the name unless it is on a fixed list; a stored headline is read again by today's rules. All 2,125 other companies tried in three headlines each: 11 names were taken for one of the 500, now none |
| P3-2 | high | A run that waited behind another one could not publish, and its retry was skipped | fixed: it starts from the newest `main` and puts its files on top (`publish_main.sh`); only a success after the failure stops the retry. Of the other jobs that write to `main`, each writes files of its own and starts from the newest `main`: no change |
| P3-3 | medium | The block for the stop "20% below the highest close" is left out when all companies are in | **Fixed 1 Jan 2027**, on `main` since 1 Jan 2027 (#319), switch off (Batch 6, G400, D259): the block goes into `latest_part2.json`, no size leaves it out; `test_batch_6.py` |
| P3-4 | medium | A missed weekly check did not say that the rank sells were not checked | fixed: in the text and on the holding, with the date |
| P3-5 | medium | "Banks may ...: IndusInd Bank" gave the bank a fraud flag | fixed: no flag when the company speaks about all banks. Not as proposed (every name behind a colon): "Received SEBI notice: Yes Bank" is about the bank itself and keeps its flag |
| P3-6 | medium | A damaged or lost paper clock started again without a word | fixed: it stops with the reason |
| P3-7 | low | A refused paper portfolio still gave a weekly file, as if it were empty | fixed: no file |
| P3-8 | low | Rank sells and the sector limit were not checked a second time | fixed. A sell that is missing cannot be seen from the file (it does not hold the paper positions): no change |
| P3-9 | low | Ranks moved by a refused scorecard stayed | fixed: the list is built again without it |
| P3-10 | low | "Validate again before commit" could never fail | fixed |
| P3-11 | low | A list that should come without buys did not come at all | fixed: the list is built again without today's papers |
| P1-12 (Part 01) | medium | RBI's list of 10 is read twice a day; six releases were never read (64164, 64258 to 64261, 64273) | fixed: every start of `filings-fetch` reads it too, and a number no read has seen is named on the page |

### 18.4 Part 02: ranking, sell rules, case against, Today's list (report and proof: Project docs `claude/audit1_part02_findings.md`, `audit1_part02_proof.py`)

8 findings, all real. All are fixed on `main`, 2 of them for all companies only (on `main` since 1 Jan 2027 (#319), switch off). Tests: `engine/tests/test_audit_1_part_02.py`, `test_open_check.py`.

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| P2-1 | high | A results meeting on a Saturday, Sunday or holiday never counted (HDFCBANK, ICICIBANK, AXISBANK on 16 Jan 2027) | fixed: every day up to the last session of the window; the number is the first session on which the price can answer |
| P2-2 | high | A notice was dropped after 30 days although its meeting was still to come | fixed: kept until the meeting. "No notice" is clear only after 60 days of record (30 before), because companies file up to 52 days ahead |
| P2-3 | medium | When the algo engine failed, its exit signals vanished without a word | fixed: named on every Buy row as not checked |
| P2-4 | high | The line for high volatility moves when all companies come in | **fixed**, on `main` since 1 Jan 2027 (#319), switch off (live with Batch 9), Jay's choice (D244): the line comes from the stocks above Rs 5 crore a day. 4.54%, against 3.65% over the 500 and 5.48% over all (own count, close of 29 Dec 2026) |
| P2-5 | medium | A paper marked PARTIAL counted as read without a facts file | fixed |
| P2-6 | medium | A list from before 09:15 has no live-price check | fixed, Jay's choice (D244): `open-check` takes the live prices at 09:20 |
| P2-7 | low | The tax delay also held back the trim | fixed |
| P2-8 | medium | A stock below the trading limit of D240 was called "data missing" | **fixed**, on `main` since 1 Jan 2027 (#319), switch off, 30 Dec 2026 (live with Batch 9): its own reason `BELOW_TRADING_LIMIT` in the list, on the website and in the glossary |

### 18.5 Part 06, step 1: share prices of My money (report and proof: Project docs `claude/audit1_part06_findings.md`, `audit1_part06_proof.py`)

The findings of Parts 04 to 07 are fixed in the order Jay gave on 30 Dec 2026 (`plan/Plan.md` 4.2, item 44; since that evening it holds Parts 04 to 12 in twelve steps). Step 1 is these three, all real, fixed on `main` (#297, D245). They touch only `own-prices` and My money: no rank, no Buy list, no `latest.json`. Tests: `engine/tests/test_audit_1_part_06.py`; its Sell checks run the site's own rules.

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| P6-1 | high | NSE keeps one row per share and day. On some days it is a preference share or a block deal, and that price counted as the share's close (AARTISURF 29 Jun 2026: 244.35, the share stood at 373.75), so the site said Sell | fixed: before a large move is believed, and when the quote's previous close is not the file's last close, NSE's history is asked, which names the series. Another paper = no close that day. No answer = check by hand, asked again by the next run |
| P6-3 | high | A failed lookup of splits with an empty list counted as "no split" | fixed: an answer with `error`, or without a list, is no answer |
| P6-5 | medium | For a share outside the 500 a dividend counted as a loss (FMGOETZE, Rs 94 on 4 Sep 2026: Sell twice) | fixed: a dividend whose amount NSE names is taken off the old closes and the buying price, as for the 500. More than the report asked: the 7,305 dividends that the two price stores hold (1,515 shares, up to 29 Dec 2026) were put into the file once, because a share bought before 28 Dec 2026 had none of them |

**Old and new code compared on real data (30 Dec 2026):** the job replayed for 164 nights, 4 May to 29 Dec 2026, 2,626 shares.

| | Old | New |
|---|---|---|
| shares set to "check by hand" because of another paper | 8 | 0 |
| highest close wrong by more than 5% | 11 | 2 |
| highest close wrong by more than 3% | 38 | 6 |
| last close wrong at the end | 0 | 0 |
| questions to NSE a night, middle and most | 55, 141 | 213, 486 |

**Asked for real (30 Dec 2026, a trial on the pull request that wrote nothing):** the step from 28 to 29 Dec with NSE's own service: 131 shares asked, none without an answer, no other paper, no jump, 160 seconds for both files.

The 2 that are left are TVSHLTD and SIYSIL (bonus of preference shares; they need a reviewed row before Batch 9). AVG, BONLON, CENTEXT and RELTD are "check by hand" now, rightly: each had a rights issue that the old limit did not notice. **Limit:** a dividend of about 2% to 3.5% can still be missed when the share opens hardly lower; of the 59 of 3% or more in the last year 53 are found (43 before).

### 18.6 Parts 05, 06 and 07, step 2: tracked algo signals, price answers, renamed quality members (reports and proofs: Project docs `claude/audit1_part05_findings.md`, `part06`, `part07`)

Step 2 of `plan/Plan.md` 4.2, item 44: seven findings, all real, fixed on `main` (#298, D246). Tests: `engine/tests/test_audit_1_part_05.py`, `test_audit_1_part_06.py`, `test_audit_1_part_07.py`.

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| P7-1 | high | The quality lists were matched by symbol only: after a new NSE symbol the quality score fell to 0 | fixed: a company is on a list under its symbol, its old or new symbol of a reviewed rename, or its ISIN; also when the list has the new name first. Members that no row stands for are named in the status and the run |
| P5-1 | high | A share that only the algo tracker or a paper book holds got no more prices once it left the company file, and nobody said so; a renamed one was frozen for good | fixed: the price job fetches them too, both files follow the new symbol (event RENAME; old lines stay as they were), and a day without a price shows DATA_CHECK. A holding marked with that strategy is Watch then |
| P5-2 | medium | The Sell of a closed signal was gone after 10 sessions | fixed: 250 sessions, in the new short list `algo.closed_signals`. Not as proposed (gone when the strategy signals the share again): the exit belongs to the shares bought, and it would never have come back |
| P5-3 | medium | A damaged tracker or paper-book file counted as "no file yet" and was written over | fixed: named (`ALGO_FILE_DAMAGED`, Algo engine: failed), never written over; the healthy one of the two goes on; how to put it back: `README.md` section 5 |
| P5-5 | low | From the review day of the index lists the weekly test makes every algo BUY strategy Information only, the daily run did not | fixed: the same rule in the daily run, first on the list of 31 Dec 2026. Lists that cannot be read count as old |
| P5-7 | low | The tracker rounded stop and target to 2 places | fixed: kept in full, rounded on the page only. Signals that were open on the day of the merge keep their rounded stop |
| P6-6 | medium | An error or a short answer of NSE was stored as "no price that day" | fixed: only NSE's own "Symbol not found" and "No data" mean that there is nothing. Every other error fails the share, twice an evening, then the 22:05 slot asks again. Before a share counts as not traded, NSE's quote is asked once; if it has a price of the day, the share stays open (`short_answers`). The same when the share's own row behind a debenture or block deal could not be asked |

**Old and new code compared on real data (30 Dec 2026):**

| Run | Result |
|---|---|
| evening of 29 Dec 2026, all of `latest.json` | the same but for three new fields; Today's list has the same hash, the 17 paper books are the same |
| 145 evenings, 1 Jun to 29 Dec 2026, tracker and paper books | 757 signals, no state differs; 17 books, no difference; 482 closed signals would have lost their Sell |
| the same evening, ANANDRATHI with a made-up new symbol | old: rank 1 -> 62, Avoid, its tracked signal frozen under the old name. New: rank 1, Buy, tracked under the new name |
| NSE's quote of 30 Dec for the 14 companies without a price of 29 Dec | MANCREDIT traded on 29 Dec (269.95, 89,694 shares), the other 13 did not |

**Limits.** (1) Eight signals closed from 10 to 14 Dec 2026 had left the file before the fix and do not come back: TMCV, TBOTEK, HFCL, CARTRADE, TATACAP, GMRAIRPORT (`ema200_rising`), TATAELXSI, KPITTECH (`donchian_55`). It matters only for a holding marked with that strategy. (2) `algo.closed_signals` grows to about 100 KB of `latest.json` in a year: counts in G400. (3) The first load of past members (`past_members.walk_history`) still takes an error for an empty window: with P6-7, before the test of Batch 8.

### 18.7 Parts 08, 11 and 12, step 3: the price check after the open (reports and proofs: Project docs `claude/audit1_part08_findings.md`, `part11`, `part12`)

Step 3 of `plan/Plan.md` 4.2, item 44: three findings, all real, fixed on `main` (#299). They all come from the price check of 09:20 (P2-6, D244), merged the same day (#296). No decision changes. Tests: `engine/tests/test_open_check.py`, `test_b3_health_report.py`; in a real browser `prices_after_the_open_scenario` of `website/tests/playwright_check.py`.

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| P11-1 | high | A tab open since before 09:20 went on showing the list without its live prices, so a Buy that had moved too far stayed Buy on the screen; a price chart that failed once stayed "not available" | fixed: the page is drawn again when the list's hash, the time of the live prices or the state of the price history changes. It reads the files every 10 minutes, as before |
| P8-8 | low | A failed or cancelled morning run ended the waiting price check and was then skipped itself | fixed: only a start that has work to do joins the group. Not as proposed (group in the job): GitHub's documents name the values that a group may use, but not whether a skipped job counts for its group |
| P12-5 | low | A list of 08:40 on an older close counted as "made in market hours", so its sells got no live price and the health check said nothing | fixed: engine, validator and health check ask whether the list was finished before 09:15 of its day, not for the reason word. The step that asks NSE and the validator had the same limit and use the same question now; with `open_check.py` alone no price would have been asked |

**Old and new code on real data (30 Dec 2026):**

| Run | Old | New |
|---|---|---|
| Today open since 08:50, list of 30 Dec, first Buy opens 5% higher | 09:35: 14 Buys, ANANDRATHI among them | 13 Buys, ANANDRATHI under Watch |
| the same, nobody moved too far | the rows stay without prices | drawn with the prices |
| the same file read again | not drawn again | not drawn again |
| list of 31 Dec 08:40 on the close of 29 Dec (engine on the real price store; made-up quotes) | nothing to do | 500 prices, no Buy, only `todays_list`, `live_prices` and `pipeline_status` change; validator PASS |
| list of 30 Dec 08:40 on the close of 29 Dec | checked | the same |

**Limit.** The group rule of P8-8 was worked out from the file for eight kinds of start; a failed morning run while a check waits has not been seen on GitHub yet.

### 18.8 Parts 10 and 11, step 4: the sell rules and the files on the site (reports and proofs: Project docs `claude/audit1_part10_findings.md`, `part11`)

Step 4 of `plan/Plan.md` 4.2, item 44: ten findings, all real, fixed on `main` (#300, D247). Website only: no rank, no Buy list, no `latest.json` changes. Tests: `website/tests/test_wealth_core.mjs`, `test_groww.mjs`; in a real browser `audit1_step4_scenario` and `old_holdings_file_scenario` of `website/tests/playwright_check.py`. The new tests fail on the old code for each finding.

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| P10-1 | high | A holdings file from the ex-date of a split or bonus on counted as already adjusted; brokers show the new shares some days later, so the site said Sell | fixed: Wait for a file up to 5 calendar days after the ex-date, with the day from which a new file helps |
| P11-2 | high | For a share outside the list Check a stock said "No bad news found", also when the file names the company under a red flag | fixed: "Not checked for bad news", or "Possible bad news" with the words of the flag; a holding with that name says Wait on Today too. No Sell |
| P11-3 | medium | A stock he owns whose row could not be read stood under "New stocks to buy", and Check a stock said "You do not own it" | fixed: the symbol stays with the unread row; no new Buy, and both pages say why. With unread rows or the SAMPLE file the site no longer says "You do not own it" |
| P11-4 | medium | A typed symbol was compared with nothing | fixed: another company is refused, a price that differs is asked once more. Not as proposed (any other ISIN refused): after a split a company has a new ISIN, and the list of ISINs on the site can be older; so the company part of the ISIN is compared |
| P11-5 | medium | His notes on a lot were gone after a part sale, without a word | fixed: they stay on what is left; notes that find no lot are named |
| P11-7 | medium | A holding on a second sheet, or a damaged row without an ISIN, was lost without a word | fixed: both are named as not read, so "Money left" no longer looks complete. A note under the table (a name and nothing else) is still no row. The same for a damaged fund row (more than asked) |
| P10-2 | medium | A share quantity in the Algo Lab while the switch-on rule is not met | fixed: "model only" (Jay, 30 Dec 2026, 13:41 IST; D198 (2)) |
| P10-3 | medium | "1,00,000" in the profile was read as Rs 0 and the plan moved the money | fixed: the plan stops at that step and names the field. More than asked: with a warning alone the money needed soon would still go into equity funds |
| P10-4 | medium | The page compared a price that is older than the list; the engine does not | fixed: no stop-loss, trim or rank exit; Wait |
| P10-5 | medium | The tax delay counted from the day the page is opened | fixed: from the day of the sale (`actions_valid_from.session_date`), as the engine |

**Old and new code on real data (30 Dec 2026):**

| Run | Result |
|---|---|
| the list of 30 Dec, 19:30: all 500 stocks x 1,296 made-up lots (buying price, buying day, day of the file, weekly check, weight) = 648,000 cases | 3 stocks differ: BOSCHLTD (split and bonus 23 Dec) and CHOICEIN (bonus 18 Dec) for files up to 5 days after the ex-date, DIVISLAB (no close of 30 Dec in the list). 864 Sells are gone, no new Sell |
| the auditor's two proofs, the ten findings | old: FAULT in each; new: OK in each |
| Elitecon International, named by the papers of 30 Dec | old: "No bad news found", Keep; new: "Possible bad news, not proven: order from SEBI or another regulator", Wait |
| the list of 30 Dec, 10:00, with a file whose MARICO row cannot be read | old: 14 new stocks to buy; new: 13, and MARICO is named as his own |

**Limits.** (1) How many days Groww needs to show the new shares is not known; 5 calendar days hold a weekend and one holiday. A broker that is slower would bring the false Sell back, one that is faster only means a new file after the 6th day. (2) An ISIN from a merger or a demerger can have another company part: then the symbol is refused, unless the price is the same to the paisa and the name fits. (3) The tax line of a sell ticket still counts from the day the page is opened.

### 18.9 Parts 08, 09 and 12, step 5: a morning on which something breaks (reports and proofs: Project docs `claude/audit1_part08_findings.md`, `part09`, `part12`)

Step 5 of `plan/Plan.md` 4.2, item 44: six findings, all real, fixed on `main` (#301, D248). No rank, no rule of the list and no field of `latest.json` changes. Tests: `engine/tests/test_audit_1_step_5.py`; 64 of its cases fail on the old code.

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| P8-2 | high, rare | When the copy of `market-data`, `news-facts` or `filings-facts` broke off, the run went on in green without it: without the papers' or the filings' red flags, or on the prices of the day before | fixed: three tries for every data branch, then the run is red and its second try follows |
| P9-3 | high, rare | A second import of a morning that brought less replaced the good edition, a red flag with it | fixed: paper by paper the better reading stays, with the note "kept from the import of HH:MM IST"; an import that can read nothing changes nothing and is red. Two limits to the proposal: a paper read in full wins also with fewer pages (another file), and facts that prove to be of another day are not kept |
| P8-3 | medium | The health check said nothing when a fault had closed Buy, or when the papers were read and the list was made without them; a run that died in its first job got no banner and no second try | fixed: checks `buy_closed` and `papers_in_list`, red from 09:30 to 15:30; the market brake is no fault. The failed first job now gets the banner and the second try too (named in the report, not in its proposal) |
| P8-5 | low | `past-members`, `filings-fetch` and `gemini-import`, started by hand on another branch, wrote live data with that branch's code | fixed: each of their jobs starts with the main guard. It works on `all-companies` only when that branch has this commit |
| P8-6 | low | A red evening run was "not due yet" until the next morning | fixed: red at once, as a failed price job; also when the run was killed before it could write its log |
| P12-4 | low | A failed morning run held the queue for 5 minutes while another run waited in it | fixed: the pause ends when a run of the reader, the timer or Jay waits; that run is the second try. Without one, 5 minutes as before |

**Old and new code on real data (30 Dec 2026):**

| Run | Result |
|---|---|
| all 222 health records of 11 to 30 Dec 2026, judged again on the lists, run logs and reader lines of their hour | 9 differ. 28 Dec: the 7 records from 19:23 to 22:05 name the red evening run at once. 21 Dec, 18:58 and 19:21: a note that Buy was closed by old prices. No other record changes, no problem is gone |
| the real second imports of 24 Dec (two) and 25 Dec (one) | nothing kept, the files are the same: each brought as much or more |
| each of the 15 papers read from 17 to 29 Dec, with a second import in which Drive refuses it | old: its red flags are gone (up to 30, BS of 28 Dec); new: every item stays, the file passes the schema |

**Limits.** (1) The queue of P12-4 and the failed first job of P8-3 were tested with made-up answers of GitHub, not seen on GitHub yet. (2) When Drive refuses the main file of a paper while a supplement of it is new (ET on a Monday), the earlier reading stays and the supplement's facts are not used that day. (3) Until `health_summary.gs` (HS5) is pasted, the e-mail shows the two new checks with a general "What to do"; the line itself says what is wrong.

### 18.10 Parts 04, 05 and 08, step 6: renewals, the broker's charges, the algo test (reports and proofs: Project docs `claude/audit1_part04_findings.md`, `part05`, `part08`)

Step 6 of `plan/Plan.md` 4.2, item 44: four findings, all real, fixed on `main` (#302, D249). No rank and no rule of the list changes. Tests: `engine/tests/test_audit_1_step_6.py`, `runbook_renewals.py`; shared vectors for the browser.

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| P8-1 | high | A renewal typed in from the runbook turned `ci` red (T-bill, tax and STT, live-price check, trading charges, both answers to a price jump), and from 1 Feb 2027 `ci` was red with nothing changed. "Red check = do not merge", so the yield and the tax could never have been renewed | fixed: tests of what an entry says read the entries of 30 Dec 2026 or the frozen copy; the public file is judged by the settings of its own day, any other number is still refused; the sample is built with the settings of 30 Dec 2026. One test now types in every renewal of the runbook, word for word from `README.md`, quarter by quarter, and runs these tests on that day |
| P4-3 | medium | The charges were Zerodha's (no brokerage, DP Rs 15.34); Jay's broker is Groww | fixed: new dated entries from groww.in/pricing: 0.1% of the order, at least Rs 5, at most Rs 20, DP Rs 20 a sale, all + 18% GST. They count in every test, both paper portfolios and on the website. For the years before 30 Dec 2026 they are marked as an assumption |
| P5-4 | medium | The algo test bought shares in series BE and BZ, the live list never does | fixed: no entry when the bar of the signal day is in BE or BZ, the same in the random runs (made again: version 5) |
| P5-6 | low | The exit rules counted part months | fixed: full months whose events are all measured |

**Old and new code on real data (30 Dec 2026, prices to 29 Dec):**

| Run | Old | New |
|---|---|---|
| Rs 50,000 bought and sold, without price loss | Rs 126.58 | Rs 182.04 |
| Rs 5,000 bought and sold, without price loss | Rs 26.46 | Rs 46.52 |
| model, 16 Dec 2022 to 11 Dec 2026, after tax | 11.52% a year, costs Rs 60,849 | 11.32% a year, costs Rs 71,463; the same criteria fail (1 and 3) |
| `ma_cross_20_50` (passed) | 201 trades, profit factor 1.26 | 206 trades, 1.23; the mark is 1.20 |
| `gap_up_hold` (passed) | 377 trades, 1.27 | 374 trades, 1.29; 11 signals in BE or BZ left out |
| all 20 strategies | 2 Buy and 3 exit rules passed | the same five |
| `trend_break`, t-value | 3.88 over 49 months | 3.72 over 47 months; no test of the evidence bar changes for it |
| the whole suite on a copy with every renewal typed in, clock of 3 Jan 2028 | 13 red (the auditor's count) | none red from a renewal |
| the whole suite with nothing renewed, clock of 1 Feb 2027 | red | green |

**Limits.** (1) Groww's page names no start date; its charges of past years were not checked. (2) The page `performance` and the verdict line still show the run of 22 Dec with the old charges: with P4-1 (step 12) they say so, the new figures come with Batch 8. (3) A paper buy or sale booked before the merge keeps its old cost. (4) The order ticket on Today still takes the DP charge only from Jay's profile (R10); without it the ticket says "DP charge not set".

### 18.11 Part 12, step 7: a lost evening run, and the rank sells of the week (report and proof: Project docs `claude/audit1_part12_findings.md`, `audit1_part12_proof.py`)

Step 7 of `plan/Plan.md` 4.2, item 44: two findings, both real, both run first on `main` `424c4b81` (three times FAULT), fixed on `main` (#303, D250). No rank, no Buy and no sell rule changes. Tests: `engine/tests/test_audit_1_step_7.py`, `test_wealth_core.mjs`, browser scenario "audit 1, step 7".

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| P12-1 | medium | When the evening run of a weekday was lost, the paper portfolio never made that day's stop-loss sale, and nobody was told | fixed: the morning run records the sells and trims of that close; the next evening or morning run checks the stop-loss of every close since the last recorded run and sells at the next open; the page says that an evening run was lost, also when nothing was hit |
| P12-2 | medium, rare | The rank sells of a week stood on Monday's morning list only. From Monday evening on they were "Watch"; without that one list the owner never saw them | fixed after Jay's decision of 30 Dec 2026: every list until the next weekly check carries the ranks of the last one, and the sell stays with its date. The evening run of the week's last close stores the ranks, so nothing hangs on Monday's list |

**The report agreed with, but for two points.** (1) The report names the evening run for the older closes; the morning run does it too, because after two lost evenings in a row it is the first one that can. (2) A trim of an older close is not made up for: the weight of today decides, and it is checked today.

**Old and new code on real data:**

| Run | Old | New |
|---|---|---|
| IKS, stop hit on 28 Dec, evening of 28 Dec lost | no order | morning of 29 Dec: sold at the open of 29 Dec, as the evening run would have done |
| the same, prices of 28 Dec only on the evening of 29 Dec | no order, no word | sold at the open of 30 Dec, the order names the close of 28 Dec |
| FINCABLES, rank 45 at the check of 24 Dec, list of Monday evening, no list on Monday morning | Watch | Sell, "at the weekly check of 24 Dec 2026"; a lot bought on 28 Dec: Watch |
| all 32 real runs of the paper portfolio from 11 to 30 Dec, each from its own book | - | the same ranks, Buy lists, actions and orders in all 32. New are only the texts: the lost evening of 18 Dec is named on 21 Dec (no stop was hit) |
| the list of Thu 31 Dec, made in advance from the branches of 30 Dec | - | passes its own check; `weekly_ranks` of 24 Dec, 439 ranks, 7 KB of 2.8 MB |

**Limits.** (1) The rank file of 24 Dec is from before this fix and has no list of the stocks without a rank: such a holding stays on Watch until the check of Fri 1 Jan. (2) The auditor's proof prints FAULT for its second case of P12-1 (book `c`) and for P12-2 also after the fix, because its input has no run list and no rank file; with both, as in the real job, the three cases are right. (3) Whether an evening run was lost is read from the run list of the paper portfolio (the newest 60 runs, about five weeks). (4) Jay's own holdings: a stop-loss that was hit only on a day whose list never came out is not made up for on his page; the page always looks at the last close.

### 18.12 Part 09, step 8: company names in headlines and papers, futures ideas, gold-loan lenders (report and proof: Project docs `claude/audit1_part09_findings.md`, `audit1_part09_proof.py`)

Step 8 of `plan/Plan.md` 4.2, item 44: four findings, all real, all run first on `main` `ef617bf0`, fixed on `main` (#304, D251). No rank and no sell rule changes. Tests: `engine/tests/test_audit_1_step_8.py`.

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| P9-4 | medium | A headline knew only full names and aliases, not the short names the papers are read with: the penalty notices of Bharat Petroleum (18 Dec) raised no flag, and a title on Polycab and UPL counted for UPL alone | fixed: the headlines use the same short names and the same block list |
| P9-8 | medium | 19 names as the papers print them gave no company (Max Healthcare, Sona Comstar, Glenmark Pharma ...) | fixed but one: 64 sourced names in `aliases.csv`, each checked against all 2,625 companies; and the listed name without its last word only ("Dixon Technologies", "Solar Industries") counts by rule |
| P9-12 | low | A futures idea counted as a call on the share in the expert's record | fixed: left out of the scorecard, shown with the words "futures or options" wherever the call stands |
| P9-13 | low | "Gold-loan lenders" stood under Banks | fixed: finance companies (NBFC) |

**Where the report was not followed.** (1) **"Colgate-Palmolive" stays open:** the bare name is the American parent's too (OPS-13, D242 (4)); "Colgate-Palmolive India" is found, as before. (2) **The short names alone would have brought new faults into headlines:** "Nuvama" and "Motilal Oswal" are there nearly always the research house that speaks, so they count only when the headline says that something was done to them and names no other company; a bare "Nestle" may be the Swiss parent; in a Title Case headline "Oil and Natural Gas Prices Rise" is no company; "TITAN" in capitals is a firm abroad (Infosys, 2 titles). (3) For P9-13 a phrase "gold loan" alone is not enough, because "lenders" stands beside it: "gold loan lenders" is a phrase of its own, and a hyphen counts as a space.

**Old and new code on all stored real texts (data branches as of 31 Dec 2026, 01:15 IST):**

| What | Old and new compared |
|---|---|
| 9,176 different headlines (every version on branch `news-feeds`) | 180 find their company for the first time, 48 now name two companies and count for none, none changes from one company to another |
| red flags of these headlines | 27 before, all stay; 1 new: Bharat Petroleum, SUSPECTED |
| 1,490 paper facts with a company name (24 files) | 18 find their company for the first time, none changes |
| 144 company names of the NSE filings | no change |
| 387 pairs of a text (of 13,894 headlines, papers, SEBI, RBI, IBBI, NSE filings) and a company with new names in it | the same event, the same negation, the same level in all |
| 1,121 subjects of views | 5 change: three on gold-loan lenders; two on "public-sector banks", now Public Sector Bank in place of Banks |
| all 2,625 company names in seven headlines each, and as printed names | no new wrong company |
| calls the scorecard may price | 60 before, 58 now: two futures ideas left out; the call on Tata Motors PV of 14 Dec has its company now |
| the lists of Wed 30 and Thu 31 Dec, made again | the same ranks, Buy lists, Watch lists, actions and red flags |

**Why it matters now:** Solar Industries, Sona Comstar and Motilal Oswal stand on the Buy list of these days; bad news under those names reached nobody.

**Limits.** (1) A bad headline about two companies counts for none (rule of OPS-04, unchanged). (2) Six older tests expected "SBI Life", "SBI Cards" and "Dixon Tech" to be nobody; they now expect the right company. (3) An expert's futures SELL still counts as an expert's sell call in the news score and in the case against, with the word beside it; it is no blocker of a Buy. (4) **Found beside it, not built here:** a headline that names a company only by its NSE symbol (HAL, SAIL, ONGC, BHEL, TCS, HUDCO ...) finds nothing; 149 titles of December, none with a red-flag word. It is P9-15 in step 10 (4.2, item 44): fixed, 18.14.

### 18.13 Parts 08, 09 and 12, step 9: the reader and the timer, one paste (reports and proofs: Project docs `claude/audit1_part08_findings.md`, `part09`, `part12`)

Step 9 of `plan/Plan.md` 4.2, item 44: ten findings, all real, all run first on `main` `f7cba91e` (37 of the 57 new tests fail there), fixed on `main` (#305, D252). They live in `gemini_reader.gs` (R13) and `outside_timer.gs`, so they work since Jay's paste of 31 Dec 2026, about 04:08 IST (`plan/Plan.md` section 4, first row). No rank, no Buy, no sell rule and no field of `latest.json` changes. Tests: `engine/tests/test_audit_1_step_9.py`.

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| P9-1 | high, rare | A Drive fault of a few seconds used all three tries of a paper in one run; the paper was lost for the day, and neither a new upload nor `restartToday` brought it back | fixed: one try a run (07:30, 07:35, 07:40); a new upload of a paper that FAILED or was TOO_BIG takes its place; `restartToday` takes up FAILED blocks and a PDF that could not be cut |
| P9-2 | high, rare | Google's "free requests of the day are used up" was not recognised, so the second model was never asked; a limit per minute burned the three tries | fixed: the name of the limit is read (`quotaId`); every other 429 costs no try and goes to the other model, else to the next run |
| P9-5 | medium | An answer in which no page was noted counted as read; after an empty first block without a page count the rest was never asked | fixed: asked once more, then EMPTY and named; the rest is asked |
| P9-6 | medium, rare | "8 pages", with pages 1 to 12 noted, was believed: pages 13 to 30 were never asked and a fraud flag on page 11 was dropped | fixed: a page that was read exists, so the count is at least that page, and the next pages are asked as proof |
| P9-7 | medium | On Saturday, Sunday and NSE holidays reading ended as soon as BS and FE were read | fixed: every day until 09:00 (D213, D236 (5)); still no e-mail on such a day |
| P9-9 | medium | "Delhi-December-29-2026.pdf" was taken for a magazine and FE called missing | fixed: a name of only a city of FE and a date is FE; any other word in it ends the rule |
| P9-10 | low | The facts were sent a second time with nothing new in them, against D236 (3) | fixed: not sent again |
| P9-11 | low | A weekly paper put in Drive between 09:00 and 13:00 the day before was never read | fixed: counted from 09:00, when reading ends |
| P12-3 | low, rare | After an evening on which all four tries failed nothing tried again before the list | fixed: one more try at 06:30, Monday to Friday, through the same gate |
| P8-4 | medium | The look at 09:06 counted a run that GitHub had skipped as a list: no list, no mail | fixed: GitHub is asked whether the job `run` worked; else mail and a new start. Runbook: turn the switch only after 15:30 |

**Where the reports were not followed, or more was done.** (1) **P8-4 as proposed would have sent a false alarm on every NSE holiday:** on Fri 25 Dec 2026 the timer's run was green and skipped too. So the timer reads the holiday list first. (2) **P12-3 runs on Monday too** (the report: Tuesday to Friday): the weekend has only GitHub's own late clocks; the gate skips it in seconds. (3) **P9-1, beside it:** a BS of 66.8 MB (29 Dec) must be cut; one HTTP 503 while cutting lost it for the day. Such a passing fault is now tried three times. (4) **P9-6:** only pages noted as read prove a page; one noted as UNREADABLE can be a page that does not exist. (5) **P9-10:** a paper that came after a "no papers" message is sent once even when it could not be read, because "no PDF today" would be wrong on the site.

**Old and new code compared:**

| What | Result |
|---|---|
| 3,000 made-up mornings (two models, busy answers from 0 to 75%, papers at different times, 18 to 34 pages) | the same requests, the same facts, the same mails in all 3,000; 400 have one sending less, and there the last sending held every fact |
| real runs of 25 and 30 Dec 2026 on GitHub | jobs `gate`, `run`, `on-failure`: 08:37 `run` success (the list), 08:46 and 09:04 `run` skipped |
| time of a real price job | 17 minutes (30 Dec, 19:11 to 19:28): started at 06:45 at the latest it ends before the first papers |

**Older tests that expected the fault itself were changed:** the second sending (four in `test_day_times.py`), a 429 per minute (two), no watching on a holiday, 13:00 for the evening before (two), and three page-count cases, of which "always says 12, has 30" now reads all 30 pages (24 before).

**Limits.** (1) Google's answer for a used-up day comes from its developer forum, not from Jay's own key; a 429 without details counts as passing. (2) That the file of 29 Dec was FE is very likely, not proven: it came beside BS on the morning after D213, and no other paper ever came without its name. (3) Until the paste the health check notes a missing timer slot `market_data_early`: right, and never red. (4) When nothing new is sent at 09:00, the note of the first sending stays ("reading goes on"); the e-mail about unread papers comes as before. (5) A weekly paper put in Drive before 09:00 on the day before, after all four papers of that day were read, is still not read.

### 18.14 Parts 06, 07, 08, 10 and 11, step 10: the small faults of the website and the engine (reports and proofs: Project docs `claude/audit1_part06_findings.md`, `part07`, `part08`, `part10`, `part11`)

Step 10 of `plan/Plan.md` 4.2, item 44: sixteen findings, all real, all run first on `main` `5e348b78` (32 of the 54 new tests fail there; the other 22 say what must stay), fixed on `main` (#307, D253). No rank, no Buy and no sell rule changes; `latest.json` has one new number (`sell_rules.min_order_value_inr`). Tests: `engine/tests/test_audit_1_step_10.py`, new cases in `test_wealth_core.mjs`, `test_groww.mjs` and `test_vectors.json`, one new browser scenario.

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| P11-6 | medium, rare | One small file that never answers held up the whole site: "Loading today's data" for ever, or a Groww file that loads nothing without a word | fixed: 20 seconds without a new piece = failed; "Reading your file ..." while a file of his is read |
| P11-8 | low | Two choices of files, one after the other: the one that was ready last won | fixed: one choice after the other, in his order |
| P11-9 | low | Groww's CSV saved again by an Excel with US settings: 5 January was loaded as 1 May | fixed: such rows are named and not loaded |
| P11-10 | low | Enter in the search opened the first similar name ("ELITECON" -> Elecon Engineering) | fixed: only an exact symbol or a single hit |
| P11-11 | low | After "Clear both" an open question stayed on the page, and one tap loaded the holding again | fixed: also after "Forget loaded files" |
| P11-12 | low | Two lines of Learn were out of date since Batch 1 | corrected |
| P10-6 | low | The page asked for a trim of Rs 402; the engine's minimum order is Rs 1,000 | fixed: Wait, "too small: no order", no ticket |
| P10-7 | low | "Losses you could book" listed a sale that raises the tax ("down by about -2078.02") | fixed: the oldest shares that save the most, or nothing |
| P10-8 | low | NSE's factor 0.3333 made 5,002 shares of 5,001 | fixed: read as 1/3 |
| P10-9 | low | The FD rate a bank prints was used as a yearly yield, so the FD looked weaker than it is | fixed: interest added every quarter from 6 months on |
| P10-10 | low, rare | Two lots bought after a demerger lost the trim check, one lot kept it | fixed |
| P7-5 | low | A tracking difference marked old still said "no new money" for a fund | fixed: no number, no verdict |
| P7-6 | low | A NAV dated a year ahead counted as fresh | fixed: no NAV; the second source is asked |
| P6-8 | low | NSE's "Interim Divdend" (typing mistake, type OTHER) was neither read nor named | fixed: AEGISLOG and MOIL, 17 Feb 2022, are read |
| P8-7 | low | Two dated settings had no reminder, one pull request was missing in the runbook, one line was wrong | fixed: `expiry.py`, `README.md` 5.2 part C |
| P9-15 | found in step 8 | A headline that names a company only by its NSE symbol (HAL, SAIL, ONGC) found nobody | fixed: 38 symbols |

**Where the reports were not followed, or more was done.** (1) **P11-6:** not 20 seconds in all but 20 seconds without a new piece; a slow phone needs longer than 20 seconds for the 2 MB list and would have lost it. (2) **P11-8:** the report drops the older choice; then shares first and funds after it would lose the shares. (3) **P11-9:** a note beside a wrong date is not enough, because tax term and highest price hang on it; the rows are not loaded. (4) **P10-9:** the page works it out itself, he types the printed rate. (5) **P9-15:** PNB got its own rule: in the first try a headline on the fraud of 2018 (Choksi) would have been bad news on the bank of today.

**Old and new code compared:**

| What | Result |
|---|---|
| 9,176 stored headlines | 94 find their company for the first time; none lost, none changed, no new red flag |
| today's list made again from the data branches (close of 30 Dec) | the same but for the new number and one note on AEGISLOG (its dividend of 2022) |
| 200,000 made-up holdings on the list of 30 Dec, without the new number | no verdict changes |
| the same with the new number | 3,202 trims are now Wait (too small); 608 share counts are now exact (157.49 -> 157.5) |
| dividends with the typing mistake in both price stores | two, AEGISLOG and MOIL; no other row changes |

**Older tests that expected the old way were changed:** three counts (two `fetch` calls are now one, the block `sell_rules` has one number more), the four FD values of `test_vectors.json`, and one factor there (0.3333 is 1/3).

**Limits.** (1) Until the first list made with the new code the page has no minimum order and shows small trims as before. (2) A small file that hangs still costs up to 20 seconds at the first opening. (3) P10-7 looks only at a demat that stands at a loss as a whole, as before. (4) The step "emergency fund" of the plan still compares printed rates. (5) The list of today was made again without the news websites (this place has no access to them); the news part is covered by the 9,176 headlines.

### 18.15 Parts 06 and 07, step 11: mergers of shares, renamed companies, groups that lend (reports and proofs: Project docs `claude/audit1_part06_findings.md`, `part07`)

Step 11 of `plan/Plan.md` 4.2, item 44: seven findings, all real, all run first on the code. P6-2 is fixed on `main` (#308, D254); the other six are fixed for all companies (on `main` since 1 Jan 2027 (#319), switch off), together with the merge of `main` (steps 3 to 11). No rank, no Buy and no sell rule of today's 500 changes. Tests: `engine/tests/test_audit_1_step_11.py` (`main`), `test_audit_1_step_11_all.py` (branch).

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| P6-2 | high | A merger of shares (10 old = 1 new) was adjusted by nothing and flagged by nothing: trading stops for some days, NSE sets a new previous close, and exactly then both checks stepped aside. CCAVENUE 13.83 -> 135.65 stood about place 35 of 1,627, truly about 1,300 | fixed: the check also looks over days without trade and at NSE's own previous close; five reviewed rows (CCAVENUE, MITTAL, VERTOZ, SHEKHAWATI x10, KAUSHALYA x100), each with the company's or NSE's own paper |
| P6-4 | medium | No rename row for any of the 2,125 companies: the years under the old symbol were missing | fixed: 89 rows, not only the 11 of the report. 27 of them waited for 253 sessions although they had traded for years (the report: 8). A reviewed event of the old symbol counts for the new one (INFIBEAM's bonus of 2022 for CCAVENUE) |
| P7-2 | high | The list of all companies knew no renames: a company with a new symbol fell off, a holding would have got SELL "no longer in the ranked universe" | fixed: a reviewed row carries everything over. Without a row the pair is named with a warning and the company stays under its old symbol, without a series, until a person has looked |
| P7-3 | medium | Eight groups that lend were marked "no", so the quality score would have asked them about debt | fixed: `lending_groups.csv`, one row each with reason and source; the type of the parent stays. The four brokers left open were looked at on 1 Jan 2027 (Batch 7, D260 (5)): their loans are 22% to 41% of their assets, they stay "no" |
| P7-4 | low | Only the industry above known ("Insurance"): marked "no lender" | fixed: Banks and Insurance = yes; Finance and Capital Markets = not known |
| P7-7 | low | A member of the 500 moved to BZ or suspended kept its old series EQ | fixed: it stays for the sell rules, series empty, named in the manifest |
| P6-7 | low | The first load stopped after two empty quarters (KENNAMET and KIRLFER: 451 sessions lost) | fixed: every quarter is asked; the late starters of the first load are walked once more by the job `all-prices` |

**Where the reports were not followed, or more was done.** (1) **P6-2: of the 13 dates the proposed check finds, five are no fault:** a split NSE lists lies inside the days without trade (DRCSYSTEMS, NDRAUTO, UEL twice) or a dividend whose amount is known (SETCO). They are not flagged. (2) **"Unless another series explains the gap" was too wide:** a company whose bond trades on while its share stands still would have hidden a merger of shares. Each such day only widens the limit by one 20% band. (3) **P6-4:** which company had which symbol was read once by Claude in NSE's public list of symbol changes, as a hint only; what counts are the two prices and the two days, from NSE's price service, and the join checks both again on the bars it gets. Holidays before 2026 are now proven by NSE Indices' own trading days. Six more pairs are named under `not_joined`, because days without a price lie between (IBULLSLTD, GATECH, UNIVAFOODS, ESSENTIA, SPLPETRO) or no price of the old share exists (TVSHLTD). (4) **P7-3, the four brokers the report names (JMFINANCIL, MOTILALOFS, NUVAMA, 360ONE) stay "no":** borrowings are 28% to 56% of their assets, and how much of that is lent on was not found. As lenders MOTILALOFS would go from place 68 to 97 and 360ONE from 60 to 92, so this is not guessed: Batch 7 looked at the loans (1 Jan 2027: 22% to 41%, they stay "no", D260 (5)) in their accounts.

**Old and new code on real data (stores of 29 and 30 Dec 2026):**

| What | Result |
|---|---|
| all 2,808 stored companies with an adjusted series (500, 2,124, 184 past members) put through the adjustment again | 500: nothing changes. 2,124: five series are whole now, three have a new flag (BCG 2025-07-14, TCIFINANCE 2022-07-18, TVVISION 2023-10-12); no flag is lost. Past members: BCG, more than a year after it left the index |
| CCAVENUE joined with INFIBEAM, 1,243 sessions | 6 and 12 months: -28% and -37%; before: far up |
| six of the 89 whose old prices are stored (BAJAJNIV, GUJENERGY, CCAVENUE, ALIVUS, LMW, EMBDL) | all six join; the new search finds exactly these six by itself, no wrong pair |
| the list of all companies, made again from the same sources | 2,625 rows, eight marks changed, nothing else |
| the same with NSE's list of 30 Dec | 2,622 companies, four new symbols wait (KBUILD, SDE, SUPREET, TCIEXG), none looks like a rename |

**Limits.** (1) The stored prices of branch `market-data-all` get the 83 other joins and the older quarters from a new run of the job `all-prices` (started with the push of 31 Dec 2026; it asks NSE only outside the morning and the evening chain). Its result stands in `verify.txt` of that branch; Batch 5 reads it first. (2) The search for renames sees only symbols whose prices are in a store. For the waiting ones the evening job of Batch 5 must hand in NSE's first quote (`--first-quotes`). (3) A long stop that ends far from the old price is flagged also when nothing was merged (BCG): a person looks. (4) The filings behind five of the eight lending rows were read in mcapital.in's summary, not in the original. (5) For KISSHT, FIBE and MONEYVIEW the source is an article, not the prospectus.

### 18.16 Part 04, step 12: the backtest and its evidence page (report and proof: Project docs `claude/audit1_part04_findings.md`, `audit1_part04_proof.py`)

Step 12 of `plan/Plan.md` 4.2, item 44: eight findings, all real, all run first on the code of 31 Dec 2026, fixed on `main` (#309, D255). No rank, no Buy and no sell rule of the list changes; the model's own curve is the same to the last rupee. P4-3 was step 6. The published figures stay those of 22 Dec 2026 until Batch 8. Tests: `engine/tests/test_audit_1_step_12.py` (24; 23 of them fail on the old code, the other one guards an unchanged case).

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| P4-1 | medium | The page and the verdict line showed the run of 22 Dec as confirmed, although the stop rule (D233), the charges (D249) and the prices have changed since. A run now: 11.32% a year in place of 11.78%, FAIL [C1, C3] in place of FAIL [C1] | fixed: both say "Made with the rules and charges of 22 Dec 2026. They have changed since ...". The tool writes the sentence by itself from the commit of the report; a test is red when the program changes later and the sentence is missing |
| P4-2 | medium | A held stock that stopped trading was never sold and kept its place to the end | fixed: after 20 sessions without a price it is closed at its last price less the sale costs, listed and flagged |
| P4-4 | medium | Walk-forward took the tax of the unfinished financial year off at the end of each test year, and the next year paid it again | fixed: the test years are read from one curve over the whole window |
| P4-5 | low | "After all tax" left out the tax on shares still held; the index-fund line beside it is sold and taxed | fixed: a line of its own, "every share sold on the last day", with sale costs and tax; switch-on test 1 reads it |
| P4-6 | low | The dividend check of D82 #6 was called by nothing | fixed: runs in every report for every stock and year the model held; rows outside the band in the report and in the flags |
| P4-7 | low | Random lists of any report were accepted; the audit mark went only with the t-value | fixed: the file names its report, price store and commit, another one is refused; the audit line compares every published statistic and names the changed ones |
| P4-8 | low | "Less than one share" was measured on the price adjusted for later splits | fixed: the price of that day |
| P4-9 | low | Part-years in the yearly cost line were not marked | fixed, also in the published file: 2022 and 2026 "(part of the year)" |

**Where the report was not followed, or more was done.** (1) **P4-2, no table of exchange ratios for mergers:** the last price before a merger already holds the ratio, and a new symbol is joined by the rename table (D254). The sale books the gains tax at once, a real merger only later; the difference is small. (2) **P4-2, 20 sessions:** the longest hole in a held stock that ended by itself was 18 sessions (HDFCBANK from 17 Jul 2023, a hole of the source). The rule never looks ahead; a stock that trades again later is named with the day. (3) **P4-5:** the sale costs of the last day count too, not only the tax. (4) **P4-6:** real years lie above the band (HINDZINC 2023: 16% of the price), so a count alone would hide a wrong amount; a year above 25% of the price is flagged by name. (5) **P4-1:** the charges file does not turn the test red, because a renewal by the runbook must never do that (D249); the tool itself does look at it.

**Old and new code on real prices (store of 30 Dec 2026, window 16 Dec 2022 to 11 Dec 2026):**

| What | Old | New |
|---|---|---|
| model, after costs and capital-gains tax | 11.32% a year, largest fall 25.50%, FAIL [C1, C3] | the same, curve identical |
| walk-forward, model, three test years chained | 8.05% | 10.22%, the model's own curve |
| model after all tax / every share sold on the last day | 10.64% / not shown | 10.64% / 10.56% |
| the same for a window to 13 Dec 2024 (gains, no old losses) | 28.88% / not shown | 28.88% / 27.23%; tax Rs 37,799 |
| KEI without a price after 1 Jun 2023 (made up) | held 869 sessions at the old price | closed 30 Jun 2023 |
| 60 random lists | IDFC or PEL held to the end in five of them | closed 6 Nov 2024 and 21 Oct 2025; these five change by 0.09 to 0.45 points a year, the others by at most 0.02 (P4-8) |
| dividends, 232 stock-years of the model | not checked | 195 inside, 13 above, 24 below or none; no amount suspect |

**Limits.** (1) The random-list percentile on the page (31.5) was made with the old rule; it comes new with Batch 8. (2) The random-list files made before 31 Dec 2026 name no report and are refused; Batch 8 makes new ones. (3) A share that is suspended and later opens far lower is closed too high; it is named (`traded_again_on`), not corrected.

## 19. Last Audit 1 (1 Jan 2027), checked and fixed by Claude part by part (register D262, D265)

Fourteen files of `main` `788cd7cf`, each read in six rounds in a Claude chat of its own that changed nothing. Reports and proofs: Project docs `claude/last_audit1_partNN_findings.md` and `_proof.py`. As in Audit 1 every example is run on the code before it is believed. This section grows with each part.

### 19.1 Part 01: red flags and NSE filings (fixed 2 Jan 2027)

16 findings (9 high, 6 medium, 1 low), all real. 15 were run on the code of 2 Jan 2027 and failed there; LA01-5 follows from the fetch times of 15 nights and from NSE's feed starting again at midnight. 15 are fixed on `main`; LA01-5 works when Jay has pasted the timer script. Design choices: D265. Tests: `engine/tests/test_last_audit_1_part_01.py` (92; 63 fail on the old code, the others guard the cases that must stay).

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| LA01-1 | high | A small RBI penalty under the rules on fraud **reporting** forced a sale (IDBI, Indian Bank, SBI) | fixed: SUSPECTED |
| LA01-2 | high | "Removal of Supervisory Restrictions" counted as the restriction (Kotak, 12 Feb 2025) | fixed: no flag, also when the text tells the history ("RBI had imposed ...") |
| LA01-3 | high | RBI stopping a business gave no flag (Kotak 24 Apr 2024, IIFL 4 Mar 2024) | fixed: CONFIRMED by the release or the filing, SUSPECTED by a headline; not when RBI speaks to all banks |
| LA01-4 | high | An event of "L&T Halol ... Limited" or "SBI Capital Markets Limited" sold the parent | fixed: SUSPECTED; tried for all 500 with long and short name, and none of the 500 is taken for another firm under its own name |
| LA01-5 | high | Filings between the last fetch (23:09 to 23:18) and midnight were read by nobody, and nothing said so | the last fetch at 23:45 (**timer script, Jay pastes it**); the page says until when the evening was read, from now on |
| LA01-6 | high | An event that the company took back on a later day stayed CONFIRMED for 30 days | fixed: SUSPECTED, both filings shown; "suspended by NCLAT" and "was paid" in the same text too |
| LA01-7 | high | The runner's filings of 17 to 23 Dec 2026 were never read | fixed: GABRIEL and BPCL are flagged from the next list on, IIFL has all its items |
| LA01-8 | high | The bank that its staff robbed was sold | fixed: SUSPECTED |
| LA01-9 | medium | "admitted the application for initiation of CIRP" was only SUSPECTED | fixed: CONFIRMED |
| LA01-10 | medium | A default with an amount in a quarterly text was only SUSPECTED; "not able to pay the interest" gave nothing | fixed: CONFIRMED; "delay in payment of interest" SUSPECTED |
| LA01-11 | medium | 11 usual headlines gave no flag | fixed, all 11 |
| LA01-12 | medium | An order on Deepak Builders & Engineers India landed on Engineers India | fixed; 2,125 other names of the main market tried, none lands on one of the 500 |
| LA01-13 | medium | An order on a listed and an unlisted firm gave nothing | fixed: SUSPECTED |
| LA01-14 | low | An undated pledge began its 30 days again with each file; two items with the feed's link were taken for one | fixed: VEDL ends on 15 Jan, not on 22 Jan 2027 |
| LA01-15 | medium | Lists of SEBI, RBI and IBBI that stand still counted as read | fixed: a note with the date after 7 days |
| LA01-16 | high | "Order in the matter of X" forced a sale of X, whoever the order was on (ZEEL, Aug 2023) | fixed: SUSPECTED |

**Where the report was not followed, or more was done.** (1) **LA01-5:** the time of the last fetch moves, no fourth fetch is added: Jay decided on three (D159). (2) **LA01-6:** an order is lowered only by a filing that speaks of the same authority; the first version of this fix let a fallen GST penalty weaken a ban by SEBI, found in Claude's own review. (3) **R1-16, "against X's promoters" CONFIRMED and "against the promoters of X" SUSPECTED:** left as it is. The first is decided (AS-30, D211 (1), D242 (4)) and held by tests of three audits; the report names it in its table of old fixes, not as a finding. (4) **LA01-8:** old cases ("the PNB fraud of Nirav Modi") are never CONFIRMED any more, but still block a Buy for their 30 days, as the report proposes. (5) The licence wording of R1-24 ("Banking licence of Yes Bank Limited revoked") gives a flag now.

**Earlier tests changed with LA01-16 and LA01-13 (12 places):** they held "in the matter of X" alone for CONFIRMED, and an order on two firms for unresolved.

**Old and new code on all stored real texts (9 Dec 2026 to 1 Jan 2027: SEBI, RBI, IBBI items, filings, paper flags, headlines; 16,015 different texts, 20,569 results with the company names tried on them):** four differ, and each is a wording of LA01-11 or an auditor who left: two headlines on the tax search at Anand Rathi, "Kalyaniwalla & Mistry resigned as SpiceJet auditor", and "CBI books suspended SEBI official" (no listed company in it, so no flag). No level of a stored official item, filing or paper flag changes.

**The red flags of 1 Jan 2027, 08:39, built again from the stored data, without the headlines:** old 13, new 15: GABRIEL and BPCL come in, both SUSPECTED. Nothing is CONFIRMED, before or after.

**Limits.** (1) After the paste about 15 minutes before midnight stay unread. (2) Whether NSE's feed drops the day at midnight is taken from the record of the fetches, not from a statement of NSE. (3) Suspicions of the report without a finding, not touched: a PAN written with spaces, six rare wordings of a moved board meeting, the cut at 500 meetings (to be looked at before all companies are live).

### 19.2 Part 02: ranking, sell rules, the case against a Buy, Today's list (fixed 2 Jan 2027)

9 findings (4 high, 3 medium, 2 low), all real: the report's proof gives nine faults on the code of 2 Jan 2027 and none after the fixes. The same faults seen from other parts are closed with them: **LA12-2** (= LA02-1), **LA12-3** (= LA02-2), **LA12-9** (= LA02-3), **LA11-1** (= LA02-7); and **LA10-8**, because without it no change of the website gets a green check. Design choices: D266. Nothing to paste. Tests: `engine/tests/test_open_check.py`, `test_last_audit_1_part_02.py`, `website/tests/test_wealth_core.mjs`, `playwright_check.py`.

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| LA02-1, LA12-2 | high | The price check of 09:20 was "done" when one of 500 prices came, also when no Buy had one | fixed: done when every Buy, SELL and TRIM of the list has a price; asked every 5 minutes until 10:00, what came is published at once |
| LA02-2, LA12-3 | high | A list finished after 09:15 without prices was never asked again, and a Buy taken away at 09:20 came back with it | fixed: the newest list counts, whenever it was made; a price of an earlier check of the same morning on the same close stands until a newer one comes |
| LA02-3, LA12-9 | high | On the price store of the day before no list came out | fixed: a shortened signal never stands among the full ones and keeps its SELL; a fault in the algo part now costs the algo part, not the list |
| LA02-4 | high | Results on the day of the close were not counted | fixed: they take the Buy away, number 0; the validator and the help texts follow |
| LA02-5 | medium | With a main paper not read a Buy did not say that bad news was checked only in part | fixed: the paper is named in the row's own sentence |
| LA02-6 | medium | "4 of today's BUY rows" still counted the Buy taken away at 09:20 | fixed: counted again after every check; below 3 the sentence goes |
| LA02-7, LA11-1 | medium, high | The highest price to buy froze at 09:20 and lay below the last close for 6 of 14 Buys of 1 Jan | fixed: last close less 5% to plus 2.5%, the whole day; the order's own limit keeps the live price |
| LA02-8 | low | The tax delay hid that stop-loss and trim were not checked (paper portfolio) | fixed: the row says so |
| LA02-9 | low | With all companies the sentences spoke of "the universe" and the Nifty 500 | fixed |
| LA10-8 | medium | The browser check held the end date of the PPF rate as plain text and was red since 1 Jan | fixed: rate and date come from the file |

**Where the report was not followed, or more was done.** (1) **LA02-5:** Economic Times, Mint and a magazine are named only when they were uploaded and not read in full. Jay uploads Business Standard and Financial Express (D213); else the sentence would stand on every Buy of every day and say nothing. An edition missing earlier in the 5-day window is still not named on the row. (2) **LA11-1** asked for a Buy above its own range to go under Watch. Jay's line for that is +3.5% (D244), so it stays a Buy, and the row says: wait until the price is back in the range. (3) The sentence on the stop-loss now says that what counts later is 18% below the price he pays (LA11-1). (4) **LA02-4** counts a board meeting too, as the point always did.

**Old and new code on the same stored data** (official sources "nothing new", no live prices): the list for Mon 4 Jan 2027 with the 500 (close of 1 Jan: 441 ranked, 15 Buys, 5 Watch) and the list of all companies with the own score (close of 31 Dec: 2,623 companies, 1,179 ranked, 8 Buys, 12 Watch): no rank, no decision, no Buy, no action and no algo row differs, only the texts of LA02-9. The old code could not make the second list at all with the newer books (LA02-3); for the comparison it got that one line.

**What LA02-4 changes, from the real notices stored so far:** from 4 Jan to 26 Feb 2027 45 ranked stocks are stopped one list longer; of the first 20 of today ANANDRATHI (results 7 Jan), LTTS (19 Jan), NAVINFLUOR (28 Jan) and LALPATHLAB (2 Feb).

**Limits.** (1) NSE's price service cannot be reached from the build chat: the check was run with the real prices of 1 Jan 2027 and made-up gaps, and the workflow by its tests; the first morning is Mon 4 Jan. (2) The other prices of the 500 are not waited for: a share of his own that is not on the list may have no live price at 10:00; its ticket says so. (3) When the morning run starts before the check of 09:20 is on `main`, finishes after it and NSE is silent, a Buy taken away at 09:20 is back until the next price. (4) Found on the way, not touched: the last step of the browser scenario "prices after the open in an open tab" never gets its newest file, so it proves nothing (the same on the old code); for the fixes of Part 11. (5) The five suspicions of the report's section 7 are not worked on here.

### 19.3 Part 12: the whole chain from end to end (fixed 2 Jan 2027)

9 findings (3 high, 4 medium, 2 low), all real. The report's proof on `main` `a0a554f2`, after the fixes of Part 02, gives six faults (LA12-2, LA12-3 and LA12-9 were closed there, 19.2), and none after the fixes of this part. **LA11-2** (= LA12-1) is closed with them. Design choices: D267. One paste that can wait: `health_summary.gs` (`plan/Plan.md` section 4). Tests: `engine/tests/test_last_audit_1_part_12.py` (14; 7 fail on the old code, the others guard the cases that must stay), `website/tests/test_wealth_core.mjs`, `playwright_check.py`.

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| LA12-1, LA11-2 | high | A share without a buying date was called Sell from the rank of the last weekly check, also when it is number 1 on today's Buy list | fixed: good again today = Wait, "When did you buy it?" |
| LA12-2 | high | One live price of 500 counted as all | fixed with Part 02 (19.2), run again here |
| LA12-3 | high | A list finished after 09:15 without prices was not asked again | fixed with Part 02 (19.2), run again here |
| LA12-9 | medium | Prices one day older than the books = no list | fixed with Part 02 (19.2), run again here |
| LA12-4 | medium | "The algo rule you bought it on has hit its stop price" on shares never bought on an algo signal (42 stocks on 1 Jan) | fixed: its own words, and last behind every data reason |
| LA12-5 | medium | The paper portfolio bought a stock whose red flag was known before the open | fixed: the morning run cancels the waiting BUY, before 09:15 only; the pause does the same |
| LA12-8 | medium | Branch `paper-ledger` gone = a new, empty book in green, and the rank sells of the week vanish | fixed: red, with the tag to make it again from; the list and the health check name missing ranks |
| LA12-6 | low | "Checked only in part" was not said for a stock with "Sell some" | fixed |
| LA12-7 | low | My money had a NAV for a fund, the Planner said there is none | fixed: one look-up for both |

**Where the report was not followed, or more was done.** (1) **LA11-2** asked for Wait on every row without a date. A share that is still worse than 40 today stays Sell, as LA12-1 says: nobody buys it from the list after the check. (2) **LA12-5:** the suspicion of the report's section 7, that the pause is ignored in the same way, was right (the fill never asked for it) and is fixed with it. (3) **LA12-8:** the message on the list and in the health check comes for every list without the ranks, not only for a lost branch.

**Old and new code on the same stored data.** The list for Mon 4 Jan 2027, 08:40 (close of 1 Jan, 15 Buys, 5 Watch): not one field differs, and the paper book is the same. 5,988 made-up holdings on the real list of 1 Jan (499 stocks, without a date, bought long ago, bought after the check; two buying prices, two weights): the answer changes only without a date, from Sell to Wait or to "Sell some", for 8 stocks (MCX, NAVINFLUOR, GLENMARK, NEULANDLAB, GABRIEL among them); all other changes are the words of LA12-4.

**Limits.** (1) A flag found after 09:15, or on a morning without a run, does not cancel the paper BUY: it is filled, and the sell rule of a CONFIRMED flag follows. (2) Other reasons for no new buys on that morning (old prices, red-flag check not complete) do not cancel a waiting BUY: it was decided at a complete check. (3) Branches `redflag-archive` and `news-feeds` have no tags: when one is gone the run still starts a new one with a warning only. Losing `redflag-archive` loses SEBI, RBI and IBBI items that their own lists no longer show, so the big clean-up never touches these branches. (4) The workflow step was run with a local copy of GitHub, not on GitHub.

### 19.4 Block 1: news and red flags (fixed 2 Jan 2027)

From here on the fixes go by subject, not part by part (Project doc `claude/last_audit1_fix_order.md`). 9 findings of Parts 03, 09 and 14 (4 high, 4 medium, 1 low), all real: the examples of the reports were run on `main` `2abd7bf9` first. The tenth of the block, LA12-5, was fixed with Part 12 (19.3). Design choices: D268. Nothing to paste. Tests: `engine/tests/test_last_audit_1_block_1.py` (73; 43 fail on the old code, the others guard the cases that must stay), `website/tests/test_wealth_core.mjs`, two shared vectors (CP32, CI17).

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| LA09-3 | high | Nobody read the headline feeds from Friday evening to Monday morning, and a feed holds only its newest entries: up to 69 hours never read, state "ok" | fixed: read at every start of `filings-fetch`, seven days a week; hours that no read reached are named; Monday shows the headlines of the weekend |
| LA09-4 | medium | GDELT drops every "'s": "Paytm's insolvency plea against WinZO" became an insolvency flag on Paytm | fixed: put back from the address of the page; "Dr. Reddy Laboratories" and "Divi Laboratories" are found |
| LA09-5 | medium | A later GDELT copy replaced the newsroom's headline and took its flag away | fixed: the newsroom's own stays, with its own time |
| LA09-14 | low | "eClerx" and "Sansera Engineering Block Deal" found no company | fixed; "SEBI raids" and "SEBI searches" are words of an order now |
| LA14-6 | high | The tax search at the Anand Rathi group was never shown | fixed: SUSPECTED on every listed company whose name begins with the group's |
| LA03-1 | high | A stored day that cannot be read took its red flags with it, and the page said "clear" | fixed for papers, headlines, filings and the official lists: the day is named, the check is "not checked" |
| LA03-2 | high | "Revised from CARE D to CARE BB-", a better grade, forced a sale | fixed: no event; from BB to D still CONFIRMED |
| LA03-4 | medium | "Cyber frauds to rise in 2027, warns Yes Bank MD" gave Yes Bank a fraud flag | fixed |
| LA03-5 | medium | "SEBI has prohibited the Company from accessing the securities market" was only SUSPECTED ("barred" was mended with Part 01) | fixed: CONFIRMED |

**Where the reports were not followed, or more was done.** (1) **LA09-3** asked for a read on Saturday and Sunday. The feeds are read at every start of the job on weekdays too, because 20 smaller holes lay in the evenings. Two jobs can now write one day file: a refused push joins both (`feeds.py merge`); before, the rebase of the same file would have failed and that run's headlines were lost. (2) **LA09-4** proposed no flag when the address has an "-s-". Putting the "'s" back keeps true flags too. Tried on the 1,968 stored headlines of the other feeds that have one: 807 come back exactly; the rest mostly stand on pages whose address is worded differently. In 7,898 headlines without one, 6 get one wrongly, none on a red flag. (3) **LA14-6:** "Reliance Group" gives RPOWER only. (4) **LA03-1** had asked for a PARTIAL in each of the sources; one line for all four says the same in one place.

**Old and new code on all stored real texts (9 Dec 2026 to 2 Jan 2027: 9,911 headlines, 537 official items, filings and paper flags, 13,180 different texts; 23,605 results):** six differ, all headlines, each a wording of LA09-14 or LA14-6: eClerx, MPHASIS, HONASA and SANSERA are found (only SANSERA with a flag, SUSPECTED), and two headlines on the search at Anand Rathi give ANANDRATHI a SUSPECTED flag. No level of an official item, a filing or a paper flag changes.

**The lists of Fri 1 Jan, evening, and Mon 4 Jan 2027, 08:40, built with the old and the new code on the same stored data:** same ranks, same 15 Buys and 5 Watch, same red flags. New are only the three fields of the register row; ten of 557 headlines show the newsroom's own title and time in place of GDELT's.

**Limits.** (1) The hours between Friday 19:19 and the first read of Saturday 2 Jan 2027 may have a hole in short feeds; Monday's list names it. (2) The feeds cannot be reached from the build chat: what a feed holds was taken from the stored files of 19 days. (3) `et_default` and GDELT are no lists by time, so nothing is said about their hours. (4) Of GDELT's titles whose page address is worded differently the "'s" stays lost; such a flag is SUSPECTED at most. (5) A group is found only when the headline writes "X Group".

### 19.5 Block 2: prices, dividends, highest close (fixed 2 Jan 2027)

9 findings of Parts 06 and 14 (3 high, 3 medium, 3 low), all real, looked at on `main` `a01d6ee7` and on the stores of 31 Dec 2026 and 1 Jan 2027 first; NSE's own answers were read again on 2 Jan 2027, 14:08 IST, with its connector. Design choices: D269. Nothing to paste. Tests: `engine/tests/test_last_audit_1_block_2.py` (39; 36 fail on the old code, the other 3 guard what must stay), and the change of symbol in the browser scenario "Groww's own xlsx files".

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| LA06-1 | high | NSE's tool gives an empty list of splits and dividends for a symbol with "&", and the program took it as "none": M&M, M&MFIN, ARE&M, J&KBANK, GVT&D, outside the 500 GMRP&UI, SURANAT&P, S&SPOWER | fixed: asked as "M%26M". A stored share of this kind is read once more at the next price run: 26 dividends and one rights issue for the five of the 500; the other three have paid none |
| LA06-4 | medium | An empty list wiped the splits and dividends the store had (TCIEXP: 12 dividends gone) | fixed: known events stay, are named and asked again |
| LA06-2 | high | 169 dividends of 63 companies were missing on My money: a false Sell | fixed: taken from the two stores every night |
| LA06-5 | medium | My money did not follow TCIEXP to TCIEXG: old price, then none, no stop-loss | fixed for every reviewed change of symbol, also for the notes he wrote on a lot |
| LA14-7 | high | The highest close missed the days without a row (special sessions on weekends, block-deal days) | fixed in the list, the paper portfolio and My money |
| LA06-3 | medium | An evening without a single share price passed the check | fixed: more than 15 shares without a price = not trusted, also when none has "failed" |
| LA06-6 | low | A quote that did not answer counted as "did not trade" | fixed: the share stays open for the next slot |
| LA06-9 | low | After a missed night a block deal could become the highest close and stay | fixed: a single price of the day is looked up, a wrong last close goes |
| LA06-10 | low | An old run started again could put older prices over newer ones | fixed: the older file is not copied |

**Where the reports were not followed, or more was done.** (1) **LA06-4** asked for a failed lookup when an event is missing. That would have taken the share off the list for as long as NSE's list stays short; its known events are kept instead and it is asked again. A list that only lacks one event is believed after 7 days, or a mistake that NSE corrected would stay for ever. A night on which the lookup fails does not wipe the memory any more either. (2) **LA06-2** also put three closes right: IRCON, IRCTC and RVNL had small dividends on 31 Dec and 1 Jan that nobody had asked about, so their highest closes stood too high. (3) **LA06-1:** ARE&M and GVT&D were renamed; for their old symbols NSE gives nothing any more.

**Old and new code on the stored data.** (1) **Highest closes, 2,626 companies, every buying day (2,322,131 answers):** 18,624 are higher, of 448 companies (47 of the 500), none is lower. On the close of 31 Dec the stop is now reached where the list said keep for 15 companies, none of the 500: ELECTHERM 709.90 in place of 669.20, close 544.70. (2) **My money, every buying day of every company outside the 500 (1.85 million), close of 1 Jan:** 119 days of 15 companies change from Sell to Hold (BAJAJNIV, BOSCH-HCIL, GOODYEAR, JSWDULUX ...), nothing else changes. (3) **The lists of Fri 1 Jan evening, Sat 2 Jan and Mon 4 Jan 08:40:** same ranks, same Buys, same Sells, same red flags; new are only the dividends in the rows of the five symbols with "&". The list of all companies (31 Dec): no difference but the highest closes.

**On the way:** the job `test` of `ci.yml` was cut off after 30 minutes (Block 1 had taken 27:53): its limit is 60 minutes now, the tests are the same.

**Limits.** (1) The store of all companies stands still at 31 Dec 2026 until they are live, so a dividend below about 2% of a share outside the 500 after that day is not on My money until then; larger ones are asked for every night. (2) The trailing stop of the algo signals, the test and the "highest close in 5 years" of a Buy row still miss the lost days: the strategies were measured so; the test is Block 8. (3) In a gap of several lost days only the close of the last one is known. (4) The price of the rights issue of M&MFIN of May 2025 is not given by NSE in full, so an older purchase is not adjusted for it (G158).

### 19.6 Block 3: wrong Sell and wrong words on his own shares (fixed 2 Jan 2027)

8 findings of Parts 10 and 11 (4 high, 2 medium, 2 low), all real: the examples of the reports were run on `main` `d674ba2d` first, as tests that fail there. The other five of the block (LA11-2 = LA12-1, LA12-4, LA12-6, LA12-7) were fixed with Part 12 (19.3). Design choices: D270. Nothing to paste. Tests: `engine/tests/test_last_audit_1_block_3.py` (19; 13 fail on the old code, the others guard what must stay), "Block 3" in `test_wealth_core.mjs` and `test_groww.mjs`, five shared vectors (`holding_verdict_old_unadjusted_demerger...`), browser scenario "last audit 1, Block 3" (7 of its cases fail on the old page).

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| LA10-7 | high | A demerger older than 260 sessions lost its mark: ITC bought before 6 Jan 2025 got a wrong Sell | fixed: a mark without a time limit; Wait until the buying price is checked |
| LA10-6 | high | A demerger of a share outside the list: from the 6th day after it the false fall was a Sell (INDIAGLYCO) | fixed: a jump without a number never ends by the calendar |
| LA10-2 | high | Merger of shares (10 old = 1 new): the 5 days of waiting counted from the ex-date, but trading stops for longer. Value ten times too high, wrong "Sell some" (MITTAL, CCAVENUE) | fixed: they count from the first day of trading |
| LA10-3 | high | "None of your stocks needs you." although the stop 20% below the highest price was not checked | fixed: "..., but 1 was checked only in part." |
| LA11-3 | medium | The first sentence spoke well of stocks nobody looked at, with the date of the made-up sample | fixed: "None of your 3 stocks could be checked." |
| LA11-4 | medium | A share outside the list was called a fault of his file | fixed: "still needs its NSE symbol", with what to do, also after a reload |
| LA11-11 | low | After 15:30 Today still said "14 stocks to buy" | fixed, also in a tab left open over the close |
| LA10-4 | low | The trim alert used the rounded weight, the order ticket the exact one | fixed: both the exact one |

**Where the reports were not followed, or more was done.** (1) **LA10-7** also proposed a reviewed price factor for ITC. It would not change his page (a lot from before an adjusted demerger waits for the same check, G134), but the price history behind the ranks, so it belongs to Last Batch 3. (2) For demergers with a fall above 12% (SIEMENS, NMDC, BEML, MOTHERSON, SCI, STLTECH) the page said "Its price jumped without a known reason". The reason is known: now it says that the company was split up, and the check can be ended at once, not only after 400 days. (3) **LA11-3:** a file of which not one row came in was not named on Today at all; it is now, with its rows, and the money left is then "not known", not "no holdings file is loaded". (4) **LA11-4:** holdings that are missing because a list of this site did not load were called unreadable too. (5) The words "list of 500" went (D225).

**Old and new code on the stored data.** (1) **The list for Mon 4 Jan 2027, 08:40 (close of 1 Jan, 15 Buys, 5 Watch):** same ranks, Buys, Sells and red flags; 12 differences, all in the marks of the rows: 10 demergers (ITC, RELIANCE, AARTIIND and GMRAIRPORT had none, six said "jump") and `traded_from` beside an old bonus of PFC and RECLTD (the store has a gap there; no effect today). **All companies with the own score:** 57 differences of the same two kinds: 46 marks of 44 companies, 13 `traded_from`, among them the mergers of shares of CCAVENUE, MITTAL, KAUSHALYA, SHEKHAWATI and VERTOZ. The files of the highest closes and of the price history: no difference. (2) **His own lots: one for each buying day of each company at that day's close, the rank exit left out.** The 500, 550,046 lots: 637 go from Sell to Wait (ITC 418, AARTIIND 217), 768 from Keep to Wait (RELIANCE 402, ITC 344, GMRAIRPORT 22). All companies, 2,395,055 lots: 3,101 and 3,318, of 14 companies (MITTAL 1,085, BAJAJELEC, JHS, VAKRANGEE, GHCL, DALMIASUG, AJMERA, SAREGAMA ...). No other change, and none towards Sell. (3) **My money, every share outside the 500, 72,024 made-up lots on the price file of 1 Jan:** no difference, because no share has a jump without a number since 28 Dec 2026.

**Limits.** (1) The stop-losses of a lot from before a demerger are off until he writes `cost_basis_checked=yes` into its row (My money, "Download as holdings.csv"); on a phone that is a hassle. A button for it is proposed for Block 7. (2) Not known: whether Groww lowers the average price after a demerger. Where it does, the old answer was right, and the Wait asks for a check that ends well. (3) How NSE names a merger of shares in its list is not known; without a factor the share waits for the check by hand. (4) A second jump in a file dated after it is covered by an older "yes" when the note was carried over to that file. (5) The website has no list of holidays, so after the close it says "before the next market day", not which day.

### 19.7 Block 4: what must run without Claude (fixed 2 Jan 2027)

10 findings of Parts 04, 07 and 08 (4 high, 4 medium, 2 low), all real: run on `main` `88717650` first, as tests that fail there; and one fault that came from outside on 1 Jan 2027. LA12-8 of the block was fixed with Part 12 (19.3). Design choices: D271. Tests: `engine/tests/test_last_audit_1_block_4.py` (26; all fail on the old code).

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| RBI's list | high (new, not from the audit) | RBI's new website: no press release read since 1 Jan 2027, 03:27 IST, and no mail said so | fixed: the new list is read, back to the last stored release |
| LA08-1 | high | The way back to the old times: 4 start tests red, so no list at all | fixed |
| LA08-2 | high | The pause switch stopped the whole chain; the last list stayed with its Buys | fixed; the switch stands in the runbook now |
| LA08-3 | high | SEBI, RBI and IBBI without an answer: "Nothing is broken today" | fixed: one = an amber line, all three = red |
| LA07-1 | high | A stock NSE removed was a Buy again after one evening without a download | fixed |
| LA04-2 | medium | The hand route of the index files dropped the nine long files and ended at a red check | fixed |
| LA08-4 | medium | The quality lists had no end date, so no mail could come | fixed, and a line after five weeks without a download |
| LA08-6 | medium (behind the switch) | The own score turned 4 start tests red | fixed |
| LA08-7 | low | A change of the times looked like an old timer script | fixed |
| LA08-8 | low | An optional renewal would have made every day red from 1 Feb 2027 on | fixed: amber, four weeks |
| LA08-10 | low | The health check could write another branch's view into the live record | fixed; the same guard for `probe-sources`, `web-articles` and `redflag-probe` |

**Where the reports were not followed, or more was done.** (1) **LA08-1** proposed that the tests load a set by its name one by one. 45 tests were red in the whole suite, so the name is given once for all of them, in `engine/tests/conftest.py`; the same for the pause and the own score in `decision_helpers.py`. What the old set does is still tested under its own name. (2) **LA07-1** asked to keep the names; they are also compared with the committed file, so a stock that the reviewed file has taken out is not blocked for ever. (3) **LA04-2**: a corrected old number can make a long file disagree with the new 5-year file. Every reader then leaves the long file out (D110 (9)); the run says which one. (4) **RBI**: the links of the new website end in numbers without an order, so the check for numbers never read is gone; reading back to the last stored release takes its place. The first read goes back 30 days and fills the six releases of 28 and 29 Dec that no run had seen. Three of the 50 rows of 2 Jan had no page of their own (two no link at all, one a PDF only): they are read too, with the address of the list, and every row of the page is counted, so a row that cannot be read shows in the status.

**Old and new code.** (1) **List of Mon 4 Jan 2027, 08:40, on the stored data, for the 500 and for all companies with the own score:** the same ranks, Buys, Sells, Watch rows and red flags. Different: RBI is read ("not checked today at RBI" is gone), its 154 releases of the last 30 days count, RBI rows have no link and no time of day. KTKBANK (not one of the 500) has RBI's penalty of 1 Jan as a second proof; NSE's filing of 2 Jan had it already. (2) **All 157 stored RBI releases with and without their text:** the same companies, events and levels; the title is enough. (3) **Switches:** the start step of the daily run (421 tests) with the old times, the pause, the own score and all companies: 4, 4, 4 and 0 red before, none now. (4) **The whole suite with the old times and with the pause:** 3 tests asked for the early set and 10 for a model that is not paused, all outside the start step. They name what they mean now as well (`conftest.py` reads the live `model.json` as not paused), and were run again with each switch: all pass.

**Limits.** (1) RBI's page was read from GitHub on 2 Jan 2027 (HTTP 200, 2 to 7 seconds a page), and the program's own reader was run on what came; the first real read by the program is the first start of `filings-fetch` after the merge. If RBI changes the page, the read fails and the amber line says so the same day. (2) A release that RBI dates more than one day back is not seen. (3) The whole suite was not run with the own score or with all companies; those two switches belong to Last Batch 6. (4) That the site on Vercel shows what is on `main` is still looked at by nobody (Part 08, question d (3)).

### 19.8 Block 5: newspaper reader and importer (fixed 2 Jan 2027)

12 findings (2 high, 3 medium, 7 low), 11 of Part 09 and one of Part 08, all real: their examples were run on `main` `e3fcd688` first, as tests that fail there. Design choices: D272. Tests: `engine/tests/test_last_audit_1_block_5.py` (53; 48 fail on the old code, the others guard what must stay).

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| LA09-1 | high | The five models helped only when the first one was busy; an answer nobody could use was asked again from the same model, and the paper was lost | fixed: the next model is asked; only the page that all refuse is lost, and named |
| LA09-2 | high | The end of the first model stopped all reading, and the mail did not say why | fixed: left out like any other; one mail names the model and the setting |
| LA09-6 | medium | A later import without the price store brought refused prices back | fixed: what was checked stays; unchecked prices are named |
| LA09-7 | medium | Nine SWIGGY calls of July to December stood in the experts' record as calls of 22 Dec | fixed: they are out, and the question to Gemini leaves such calls out |
| LA09-8 | medium | The second look for red flags fell out without a word | fixed: a turn for it while a paper waits; what is missing is named |
| LA09-9 | low | A paper sent as PARTIAL that turned out complete was not sent again | fixed |
| LA09-10 | low | Unread pages of a second file had the page numbers of the first; empty pages of an older paper made today's PARTIAL | fixed |
| LA09-11 | low | Two editions of a paper were both read and counted twice | fixed: one edition a day |
| LA09-12 | low | "facts file not downloaded" for a paper that was not read yet | fixed: "not read yet" |
| LA09-13 | low | All papers in Drive at 07:30: the facts came at 07:47 and started no list | fixed: from 07:30 on |
| LA09-16 | low | The mail told him to run `restartToday` when that could ask nothing | fixed |
| LA08-9 | low | In the health e-mail the step for "maybe an unlisted holiday" could never be reached | fixed, for both wordings of the note |

**Where the reports were not followed, or more was done.** (1) **LA09-1** asked to cut a block for "RECITATION / blocked". A PDF that is blocked as a whole is not cut: every question carries the whole file, so the halves are refused too, and the requests would be gone. (2) Every model gets a second try for a block, and the later pages do not wait for a stuck one; without both, made-up mornings read fewer pages than they could. (3) A general HTTP 400 no longer switches a model off for the day: one damaged PDF would have switched off all five. (4) **LA09-7** proposed to take the nine calls out of the stored file. The file is left as it is; the code reads the date from the words of any call, old or new. (5) **LA09-11** proposed only the biggest file. A small first piece and the whole paper later would then lose pages, so a much bigger file is read as well. (6) **LA09-13** proposed `morning_from` 07:40. That time also keeps the price jobs away (one of them starts at 07:33 on Mondays), and a list of 07:47 would have been the last one before the papers' end, without the filings of 08:00 to 09:00. So only the reader's run may come earlier, and the timer still makes its list at 08:50. The price check after the open waits longer for it (170 minutes, was 150). (7) **LA08-9:** the line of the slot 08:55 says "maybe an unlisted holiday" and met the wrong step as well.

**Old and new code.** (1) **Reader, made-up mornings in node, the same faults for both:** 1,500 with a busy Gemini only: the same 69,174 of 77,450 pages in both, not one morning different. 4,000 with models that are gone, used up or answer nonsense and with refused pages, each fault fixed: 106,465 -> 156,826 of 205,892 pages; 1,873 mornings better, 42 worse, by the luck of which model is asked when. 4,000 with faults at random: 129,344 -> 169,997 of 205,943 pages (1,619 better, 234 worse). In all 9,500: no model asked more than 18 times, no request from 09:05 on, no page that is neither read nor named, no timer left. (2) **Importer:** the 15 stored Gemini editions, with and without the price store, 4,894 items: the same items, prices and states; 12 notes say "not read" in place of "facts file not downloaded". (3) **Lists on the stored data:** Mon 4 Jan 2027, 08:40, for the 500 and for all companies with the own score: same ranks, Buys, Sells and red flags; the only difference is the experts' record, 29 -> 22 rows (the nine calls). Thu 24 Dec 2026: the same, and SWIGGY has no expert call any more. (4) **The rule for old calls** on all 98 stored calls: the nine, no other.

**Limits.** (1) The reader and the e-mail work with these fixes only from Jay's paste on (R15 and HS6, in one sitting after Block 4); nothing was tried against the real Gemini. (2) What a real answer without text looks like is taken from Google's documentation and the audit, not from a case of our own. (3) An old call is known only when Gemini writes its date into the summary. (4) Two halves of one paper need "part 1" and "part 2" in their names when they are about equal in size; else the second one is taken for another edition, and the record of the day says so.

### 19.9 Block 6: algo signals and paper portfolio (fixed 2 Jan 2027)

16 findings (2 high, 4 medium, 10 low), 11 of Part 05 and five of Part 03, all real: run on `main` `b23cb27f` first, as tests that fail there. LA05-5 waits for Block 9 (it exists only with all companies switched on). Design choices and Jay's answer to LA05-4: D273. Tests: `engine/tests/test_last_audit_1_block_6.py` (57; 46 fail on the old code, the others guard what must stay), AP15 to AP19 in `website/data/test_vectors.json`.

| ID | Severity | What was wrong | Result |
|---|---|---|---|
| LA05-1 | high | A second signal of a strategy on a stock was shown as actionable and never tracked; the holding was judged by the older stop | fixed: every signal has its own row and stop |
| LA05-2 | high | The SELL of an exit rule on a marked holding stood on one list only | fixed: kept for 250 sessions |
| LA05-3 | medium | A signal that became actionable only on the morning list was never tracked; a marked row without a signal got no word | fixed: the evening run takes it up; the row says that nothing watches it |
| LA05-4 | medium | The 12-month mark of a strategy counted the bank interest on idle cash | fixed (Jay, 2 Jan 2027: interest does not count): `ma_cross_20_50` is Information only |
| LA03-3 | medium | A stop-loss that fired on a price that came late was on the page, never in the paper portfolio | fixed: made up for, with the day and the reason |
| LA03-7 | medium | A weekly check that could rank nothing wiped out the rank sells of the week before | fixed: it is no check; the older sells stay and the text names it |
| LA03-6 | low | A Saturday run without Friday's closes wrote a weekly file all the same and started the count of data gaps again | fixed |
| LA03-8 | low | The final check let two different copies of one number pass | fixed: seven comparisons more |
| LA03-9 | low | Buys of the paper portfolio lost to a block on the week's last evening: nobody said so | fixed: one sentence with the reason |
| LA05-6 | low | After a lost evening the trade-for-trade series of today was used for the missed day | fixed |
| LA05-7 | low | The random runs could buy a stock with an active exit signal, the real ones not | fixed, new draw |
| LA05-8 | low | One of the two algo files gone, or one book in it, counted as a first run | fixed: damaged, nothing is written over it |
| LA05-9 | low | Statistics without an end date, or with one in the future, counted as fresh | fixed: old |
| LA05-10 | low | The list of circuit days counted days that were none | fixed: one real price step, not 0.05% of the price |
| LA05-11 | low | A text said "month" where the key holds the day | fixed |
| LA05-12 | low | "Random entries pass the same screen 15-55% of the time" was a fixed figure of 9 Dec 2026 | fixed: the share comes from the weekly test |

**Where the reports were not followed, or more was done.** (1) **LA05-1** wanted the newest signal on or before the buying day. A signal of the buying day's own close came after the purchase, so the newest from before that day counts, and the one of that close only when there is no other; a signal that had ended before the purchase never counts. (2) **LA05-3:** when a price basis changed between the list and the evening (split, bonus), the list's own stop is taken, not one worked out again. (3) **LA03-3** proposed two lines for D250; the morning run now also records a late sell or trim, of that one stock only. Without it the price that comes in the night would have waited one more day. The new tests showed that the final check would have refused a real list with such a sell ("without its reason"); it knows the reason now. (4) **LA03-7:** the Monday morning run makes the check itself when the ranks are there again (CODE-07). (5) **LA05-8:** both files gone together still counts as a first run, because nothing is left to compare with; `README.md` 5 says so. (6) **LA05-10:** the report named Rs 250 as the limit for a step of one paisa; the code reads the step off the stored prices around the day.

**Old and new code on the stored data.** (1) **Lists** of Fri 1 Jan 2027, 19:20, Sat 2 Jan, 09:06 (weekly check) and Mon 4 Jan, 08:40, for the 500, and the close of 31 Dec for all companies with the own score: the same ranks, Buys (15, 15, 15 and 8), Sells, Watch rows, red flags and the same paper ledger, byte by byte. Different: CROMPTON's signal of `ma_cross_20_50` is Information only (4 strategies pass, not 5); `exit_signals` is new; the texts of the pass mark and of the random entries. (2) **Tracker over 260 real evenings** (11 Dec 2025 to 1 Jan 2027): all 803 signals of the old code are the same in every field, 10 second signals are new, the 17 paper books are equal; 442 stocks have a kept exit signal (one each). (3) **Weekly statistics, old and new code on the same data:** one label changes, `ma_cross_20_50` ACTIVE to INFORMATION_ONLY (12 months +0.01% with interest, -1.81% without; 40 trades, on average -Rs 56.68). `gap_up_hold` stays (13.09% and 9.08%), the three exit rules too. No trade, return or drawdown differs; the other new figures are the random runs. Against the file stored before, the place of the real result among them moves for `sector_rotation` 87 to 95, `ma_cross_20_50` 46 to 55, `gap_up_hold` 97 to 100, `donchian_55` stays at 94 (information only). Random runs that pass: `gap_up_hold` 1%, `ma_cross_20_50` 6%, the others 0 to 37%. (4) **Circuit days of the last 126 sessions:** 234 to 163, 57 stocks, only removals (RELIANCE, INFY, HDFCBANK among them). (5) **The stricter final check on the last 57 versions of the list that were published** (7 Dec 2026 to 1 Jan 2027): not one of the new comparisons refuses any of them.

**Limits.** (1) Second signals of December 2026 and exit signals from before the merge are not put in afterwards. (2) After a lost evening the exits of stocks outside the liquidity screen are kept only from the next evening on. (3) Whether a position is an algo position is known only from Jay's mark in his browser; without it nothing changes on his page. (4) The mark without interest takes the interest off the yearly result; a test that never had the interest would buy a little less, -1.88% in place of -1.81% for `ma_cross_20_50`.
